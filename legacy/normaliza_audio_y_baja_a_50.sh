#!/bin/bash
# normaliza_audio_y_baja_a_50.sh
# Uso: ./normaliza_audio_y_baja_a_50.sh "archivo entrada.aac"
# Genera: archivo_normalizado50.aac (por defecto)

#volume=0.5 ≈ -6 dB (suena como “un poco más bajo”)
#volume=0.25 ≈ -12 dB (ya mucho más discreto para fondo)
#volume=0.125 ≈ -18 dB (fondo casi imperceptible, típico en podcasts)

set -u

if [ $# -lt 1 ]; then
  echo "Uso: $0 archivo_entrada"
  exit 1
fi

INPUT="$1"
if [ ! -f "$INPUT" ]; then
  echo "Error: no existe '$INPUT'"
  exit 1
fi

INPUT_base=$(basename "$INPUT" | sed 's/\.[^.]*$//')
OUTPUT="${INPUT_base}_normalizado.aac"

STATS=$(mktemp)
trap 'rm -f "$STATS"' EXIT

echo "🔍 Primera pasada (analizando loudnorm, intento JSON)..."
# Primera pasada intentando JSON (no falla el script si ffmpeg devuelve non-zero)
ffmpeg -hide_banner -y -i "$INPUT" -af loudnorm=I=-23:TP=-2:LRA=11:print_format=json -f null - 2> "$STATS" || true

# Función para extraer número desde json o summary usando awk (portable)
# Busca primero la clave json (input_i), si no, busca la etiqueta en summary (Input Integrated).
# Devuelve la primera coincidencia numérica de la línea.
extract_value() {
  key_json="$1"     # ejemplo: input_i
  key_summary="$2"  # ejemplo: Input Integrated
  awk -v k1="$key_json" -v k2="$key_summary" '
    $0 ~ k1 || $0 ~ k2 {
      if (match($0, /-?[0-9]+(\.[0-9]+)?/)) {
        print substr($0, RSTART, RLENGTH)
        exit
      }
    }
  ' "$STATS"
}

input_i=$(extract_value "input_i" "Input Integrated")
input_tp=$(extract_value "input_tp" "Input True Peak")
input_lra=$(extract_value "input_lra" "Input LRA")
input_thresh=$(extract_value "input_thresh" "Input Threshold")
target_offset=$(extract_value "target_offset" "Target Offset")

# Si no encontramos valores suficiente con JSON, reintentar con summary explícito
if [ -z "$input_i" ] || [ -z "$input_tp" ] || [ -z "$input_lra" ] || [ -z "$input_thresh" ] || [ -z "$target_offset" ]; then
  echo "⚠️ No se obtuvieron todos los valores desde JSON. Intentando formato summary..."
  ffmpeg -hide_banner -y -i "$INPUT" -af loudnorm=I=-23:TP=-2:LRA=11:print_format=summary -f null - 2> "$STATS" || true
  input_i=$(extract_value "input_i" "Input Integrated")
  input_tp=$(extract_value "input_tp" "Input True Peak")
  input_lra=$(extract_value "input_lra" "Input LRA")
  input_thresh=$(extract_value "input_thresh" "Input Threshold")
  target_offset=$(extract_value "target_offset" "Target Offset")
fi

echo "📊 Valores leídos (vacío = no extraído):"
printf "  measured_I   = '%s'\n" "$input_i"
printf "  measured_TP  = '%s'\n" "$input_tp"
printf "  measured_LRA = '%s'\n" "$input_lra"
printf "  measured_thr = '%s'\n" "$input_thresh"
printf "  offset       = '%s'\n" "$target_offset"

# Si tenemos todos los valores numéricos, hacemos la segunda pasada con ellos
if [ -n "$input_i" ] && [ -n "$input_tp" ] && [ -n "$input_lra" ] && [ -n "$input_thresh" ] && [ -n "$target_offset" ]; then
  echo "🎧 Segunda pasada (aplicando loudnorm con valores medidos + volume=0.5)..."
  ffmpeg -hide_banner -y -i "$INPUT" \
#   -af "loudnorm=I=-23:TP=-2:LRA=11:measured_I=${input_i}:measured_TP=${input_tp}:measured_LRA=${input_lra}:measured_thresh=${input_thresh}:offset=${target_offset}:linear=true,volume=0.5" \
    -af "loudnorm=I=-23:TP=-2:LRA=11:measured_I=${input_i}:measured_TP=${input_tp}:measured_LRA=${input_lra}:measured_thresh=${input_thresh}:offset=${target_offset}:linear=true" \
    -c:a aac -b:a 192k -ar 48000 "$OUTPUT"
  rc=$?
  if [ $rc -ne 0 ]; then
    echo "⚠️ La segunda pasada con valores medidos falló (rc=$rc). Haciendo pasada única fallback..."
    ffmpeg -hide_banner -y -i "$INPUT" -af "loudnorm,volume=0.125" -c:a aac -b:a 192k -ar 48000 "$OUTPUT"
  fi
else
  echo "⚠️ No se pudieron extraer parámetros medidos. Ejecutando pasada única (loudnorm + volume=0.5)..."
  ffmpeg -hide_banner -y -i "$INPUT" -af "loudnorm,volume=0.125" -c:a aac -b:a 192k -ar 48000 "$OUTPUT"
fi

echo "✅ Salida: $OUTPUT"
