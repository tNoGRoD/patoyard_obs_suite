#!/bin/bash

# Este script requiere el nombre base del archivo como argumento.
if [ -z "$1" ]; then
    echo "Uso: $0 \"Nombre Base del Archivo\""
    echo "Ejemplo: $0 \"2025a09m10d22h13m29 Frecuencia 02\""
    exit 1
fi

# --- 1. Configuración y Variables ---
NOMBRE_BASE="$1"

# Archivos de entrada
INPUT_MP4="${NOMBRE_BASE}.mp4" # Contiene Video y Voz
INPUT_MKV="${NOMBRE_BASE}.mkv" # Contiene Músicas

# Índices de Stream para FFmpeg (CORREGIDOS y basados en el TIPO de stream):
# El formato es: [Entrada]:[Tipo]:[Índice Cero-Basado]
# Voz (del MP4, Stream #0:1) se convierte en 0:a:0
# Música 1 (del MKV, Stream #0:2) se convierte en 0:a:0
# Música 2 (del MKV, Stream #0:3) se convierte en 0:a:1
# --------------------------------------------------------------------------------------
IDX_VIDEO_MP4="0:v:0"   # Pista de Video: Entrada 0, Video, Índice 0
IDX_VOZ_MP4="0:a:0"     # Pista de Voz:   Entrada 0 (MP4), Audio, Índice 0
IDX_MUSICA1_MKV="0:a:1" # Pista de Música 1: Entrada 0 (MKV), Audio, Índice 0
IDX_MUSICA2_MKV="0:a:2" # Pista de Música 2: Entrada 0 (MKV), Audio, Índice 1

#   ffmpeg -i "$video1" -i output_v2.mka -filter_complex "[0:a][1:a]amix=inputs=2:duration=first" -c:v copy -c:a aac -b:a 192k -ar 48000 "$output_video"


# Objetivos de Sonoridad
TARGET_VOZ_LUFS="-18"    # Estándar de Pódcast.
TARGET_MUSICA_LUFS="-33" # 15 LU por debajo de la voz.
TARGET_TP="-2"           # Máximo pico para evitar distorsión.

# Archivos temporales (RAW y Normalizados)
TEMP_VOZ="${NOMBRE_BASE}_voz_TEMP.wav"
TEMP_MUSICA1="${NOMBRE_BASE}_musica1_TEMP.wav"
TEMP_MUSICA2="${NOMBRE_BASE}_musica2_TEMP.wav"
NORM_VOZ="${NOMBRE_BASE}_voz_NORM.wav"
NORM_MUSICA1="${NOMBRE_BASE}_musica1_NORM.wav"
NORM_MUSICA2="${NOMBRE_BASE}_musica2_NORM.wav"
OUTPUT_FINAL="${NOMBRE_BASE}_FINAL.mp4"
FINAL_AUDIO="{NOMBRE_BASE}_Final_audio_mix.aac"

# =================================================================
# FUNCIÓN DE NORMALIZACIÓN LOUDNORM (Doble pasada)
# =================================================================
# $1=INPUT_FILE, $2=OUTPUT_FILE, $3=TARGET_I
normalize_audio() {
    local INPUT_FILE="$1"
    local OUTPUT_FILE="$2"
    local TARGET_I="$3"
    
    echo "  > Procesando: $INPUT_FILE a ${TARGET_I} LUFS"

    # P1: Medición (Calcula los estadísticos)
    STATS=$(ffmpeg -i "$INPUT_FILE" -af "loudnorm=I=${TARGET_I}:TP=${TARGET_TP}:LRA=11:print_format=json" -f null - 2>&1)
    if [ $? -ne 0 ]; then echo "¡ERROR! FFmpeg falló en la medición de $INPUT_FILE."; exit 1; fi

    # Extracción de variables JSON (Usando grep y sed para robustez)
    input_i=$(echo "$STATS" | grep '\"input_i\"' | sed 's/.*: \"\([^\"]*\).*/\1/')
    input_tp=$(echo "$STATS" | grep '\"input_tp\"' | sed 's/.*: \"\([^\"]*\).*/\1/')
    input_lra=$(echo "$STATS" | grep '\"input_lra\"' | sed 's/.*: \"\([^\"]*\).*/\1/')
    input_thresh=$(echo "$STATS" | grep '\"input_thresh\"' | sed 's/.*: \"\([^\"]*\).*/\1/')
    target_offset=$(echo "$STATS" | grep '\"target_offset\"' | sed 's/.*: \"\([^\"]*\).*/\1/')

    echo "    > Offset calculado: ${target_offset} dB"

    # P2: Aplicación (Aplica la ganancia y codifica a WAV)
    ffmpeg -y -i "$INPUT_FILE" \
        -af "loudnorm=I=${TARGET_I}:TP=${TARGET_TP}:LRA=11:measured_I=${input_i}:measured_TP=${input_tp}:measured_LRA=${input_lra}:measured_thresh=${input_thresh}:offset=${target_offset}:linear=true" \
        -c:a pcm_s16le -ar 44100 "$OUTPUT_FILE"
    
    echo "  > ✅ Guardado en $OUTPUT_FILE"
}

# =================================================================
# 2. EXTRACCIÓN Y NORMALIZACIÓN DE PISTAS
# =================================================================
echo ""
echo "--- 2. EXTRACCIÓN DE PISTAS RAW Y NORMALIZACIÓN ---"

# 2.1. VOZ (MP4)
echo "--- Procesando VOZ (Target ${TARGET_VOZ_LUFS} LUFS) ---"
ffmpeg -y -i "$INPUT_MP4" -map $IDX_VOZ_MP4 -c:a pcm_s16le "$TEMP_VOZ"
normalize_audio "$TEMP_VOZ" "$NORM_VOZ" "$TARGET_VOZ_LUFS"

# 2.2. MÚSICA 1 (MKV)
echo "--- Procesando MÚSICA 1 (Target ${TARGET_MUSICA_LUFS} LUFS) ---"
ffmpeg -y -i "$INPUT_MKV" -map $IDX_MUSICA1_MKV -c:a pcm_s16le "$TEMP_MUSICA1"
normalize_audio "$TEMP_MUSICA1" "$NORM_MUSICA1" "$TARGET_MUSICA_LUFS"

# 2.3. MÚSICA 2 (MKV)
echo "--- Procesando MÚSICA 2 (Target ${TARGET_MUSICA_LUFS} LUFS) ---"
ffmpeg -y -i "$INPUT_MKV" -map $IDX_MUSICA2_MKV -c:a pcm_s16le "$TEMP_MUSICA2"
normalize_audio "$TEMP_MUSICA2" "$NORM_MUSICA2" "$TARGET_MUSICA_LUFS"


# =================================================================
# 3. MEZCLA DE AUDIO Y MASTERIZACIÓN FINAL
# =================================================================
echo ""
echo "--- 3. REMEZCLA DE AUDIO Y MASTERIZACIÓN FINAL ---"

# 3.1. Mezcla de las 3 pistas normalizadas:
# 0: Voz, 1: Música 1, 2: Música 2
ffmpeg -y -i "$NORM_VOZ" -i "$NORM_MUSICA1" -i "$NORM_MUSICA2" \
    -filter_complex "[1:a][2:a]amix=inputs=2:normalize=0[musica_sum]; [0:a][musica_sum]amix=inputs=2:normalize=0" \
    -c:a aac -b:a 192k "$FINAL_AUDIO"

echo "  > ✅ Mezcla de audio finalizada: $FINAL_AUDIO"

# 3.2. Reemplazo de audio y masterización final:
# Clave: El uso estricto de -map para EVITAR que el audio original del MP4 se cuele.
ffmpeg -y -i "$INPUT_MP4" -i "$FINAL_AUDIO" \
    -c:v copy \
    -map $IDX_VIDEO_MP4 \
    -map 1:a:0 \
    -map_metadata -1 \
    "$OUTPUT_FINAL"

echo ""
echo "================================================"
echo "✨ PROCESO COMPLETADO ✨"
echo "Archivo Master: $OUTPUT_FINAL"
echo "================================================"

# =================================================================
# 4. LIMPIEZA
# =================================================================
echo ""
echo "--- 4. Limpiando archivos temporales ---"
rm "$TEMP_VOZ" "$TEMP_MUSICA1" "$TEMP_MUSICA2" "$NORM_VOZ" "$NORM_MUSICA1" "$NORM_MUSICA2" "$FINAL_AUDIO"
echo "Archivos temporales eliminados."