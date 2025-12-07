#!/bin/bash

# Este script toma dos argumentos: 
# $1: Archivo de video a recodificar (DESTINO)
# $2: Archivo de video de referencia (PLANTILLA)

if [ -z "$2" ]; then
    echo "Uso: $0 \"archivo_destino.mp4\" \"archivo_plantilla.mp4\""
    echo "Ejemplo: $0 video_a_corregir.avi video_con_buenos_settings.mp4"
    exit 1
fi

# --- 1. Configuración de Variables ---
INPUT_DESTINO="$1"
INPUT_PLANTILLA="$2"
TARGET_VOZ_LUFS="-18"
TARGET_TP="-2"

# Archivos temporales
TEMP_RECODED="temp_recoded_${INPUT_DESTINO}"
OUTPUT_FINAL="${INPUT_DESTINO}_NORMALIZADO.mp4"

echo "================================================="
echo "  🛠️  INSPECCIÓN, RECODIFICACIÓN Y NORMALIZACIÓN"
echo "================================================="
echo "Destino a procesar: $INPUT_DESTINO"
echo "Plantilla de referencia: $INPUT_PLANTILLA"
echo "Objetivo LUFS: ${TARGET_VOZ_LUFS}"
echo "-------------------------------------------------"

# =================================================================
# FUNCIÓN DE NORMALIZACIÓN LOUDNORM (Doble pasada)
# =================================================================
# Esta función toma un archivo de entrada con video y audio, y aplica loudnorm al audio, 
# copiando el video y guardándolo en la salida.
normalize_and_combine() {
    local INPUT_FILE="$1"
    local OUTPUT_FILE="$2"
    local TARGET_I="$3"
    
    echo "  > Iniciando loudnorm (2-pass) de la pista de audio..."

    # P1: Medición (Calcula los estadísticos)
    STATS=$(ffmpeg -i "$INPUT_FILE" -af "loudnorm=I=${TARGET_I}:TP=${TARGET_TP}:LRA=11:print_format=json" -f null - 2>&1)
    if [ $? -ne 0 ]; then echo "¡ERROR! FFmpeg falló en la medición."; exit 1; fi

    # Extracción de variables JSON
    input_i=$(echo "$STATS" | grep '\"input_i\"' | sed 's/.*: \"\([^\"]*\).*/\1/')
    input_tp=$(echo "$STATS" | grep '\"input_tp\"' | sed 's/.*: \"\([^\"]*\).*/\1/')
    input_lra=$(echo "$STATS" | grep '\"input_lra\"' | sed 's/.*: \"\([^\"]*\).*/\1/')
    input_thresh=$(echo "$STATS" | grep '\"input_thresh\"' | sed 's/.*: \"\([^\"]*\).*/\1/')
    target_offset=$(echo "$STATS" | grep '\"target_offset\"' | sed 's/.*: \"\([^\"]*\).*/\1/')

    echo "    > Offset calculado: ${target_offset} dB"

    # P2: Aplicación (Aplica la ganancia, COPIA el vídeo)
    ffmpeg -y -i "$INPUT_FILE" \
        -af "loudnorm=I=${TARGET_I}:TP=${TARGET_TP}:LRA=11:measured_I=${input_i}:measured_TP=${input_tp}:measured_LRA=${input_lra}:measured_thresh=${input_thresh}:offset=${target_offset}:linear=true" \
        -c:v copy \
        -c:a aac -b:a 192k \
        "$OUTPUT_FILE"
    
    echo "  > ✅ Audio normalizado y vídeo copiado. Guardado en $OUTPUT_FILE"
}

# =================================================================
# 2. INSPECCIÓN: Extraer Parámetros de la Plantilla (ffprobe)
# =================================================================
echo "🔎 1. Extrayendo parámetros del archivo plantilla..."

# --- Parámetros de VIDEO ---
VIDEO_INFO=$(ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,bit_rate,width,height -of default=noprint_wrappers=1:nokey=1 "$INPUT_PLANTILLA")
read -r V_CODEC V_BITRATE V_WIDTH V_HEIGHT <<< "$VIDEO_INFO"
V_BITRATE_FFMPEG=$(awk '{print int($1/1000)"k"}' <<< "$V_BITRATE")

# --- Parámetros de AUDIO ---
AUDIO_INFO=$(ffprobe -v error -select_streams a:0 -show_entries stream=codec_name,bit_rate,sample_rate -of default=noprint_wrappers=1:nokey=1 "$INPUT_PLANTILLA")
read -r A_CODEC A_BITRATE A_SAMPLERATE <<< "$AUDIO_INFO"
A_BITRATE_FFMPEG=$(awk '{print int($1/1000)"k"}' <<< "$A_BITRATE")

echo "   > Video: Codec=${V_CODEC}, Bitrate=${V_BITRATE_FFMPEG}, FPS=${V_FRAMERATE_FFMPEG}, Res=${V_WIDTH}x${V_HEIGHT}"
echo "   > Audio: Codec=${A_CODEC}, Bitrate=${A_BITRATE_FFMPEG}, SampleRate=${A_SAMPLERATE} Hz"
echo "-------------------------------------------------"

# =================================================================
# 3. RECODIFICACIÓN: Aplicar Parámetros al Archivo Destino (ffmpeg)
# =================================================================
echo "🎬 2. Recodificando $INPUT_DESTINO a $TEMP_RECODED con parámetros de plantilla..."

ffmpeg -y -i "$INPUT_DESTINO" \
    -c:v "$V_CODEC" \
    -b:v "$V_BITRATE_FFMPEG" \
    -c:a "$A_CODEC" \
    -b:a "$A_BITRATE_FFMPEG" \
    -ar "$A_SAMPLERATE" \
    -vf "scale='trunc(iw/2)*2:trunc(ih/2)*2'" \
    -pix_fmt yuv420p \
    -strict -2 \
    "$TEMP_RECODED"

# Captura el código de retorno
if [ $? -ne 0 ]; then
    echo "================================================="
    echo "❌ ERROR: La recodificación inicial falló. Abortando."
    echo "================================================="
    rm -f "$TEMP_RECODED"
    exit 1
fi
echo "  > ✅ Recodificación inicial completada."

# =================================================================
# 4. NORMALIZACIÓN: Aplicar LOUDNORM y Finalizar
# =================================================================
echo "🔊 3. Aplicando Normalización LUFS (${TARGET_VOZ_LUFS}) y creando el archivo final."

normalize_and_combine "$TEMP_RECODED" "$OUTPUT_FINAL" "$TARGET_VOZ_LUFS"

# =================================================================
# 5. LIMPIEZA FINAL
# =================================================================
echo "--- Limpieza ---"
rm -f "$TEMP_RECODED"
echo "Archivo temporal eliminado."

echo "================================================="
echo "✨ PROCESO FINALIZADO ✨"
echo "Archivo de salida: $OUTPUT_FINAL"
echo "================================================="