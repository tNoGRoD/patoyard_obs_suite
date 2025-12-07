#!/bin/bash

# Este script toma dos argumentos: 
# $1: Archivo de video a recodificar (DESTINO)
# $2: Archivo de video de referencia (PLANTILLA)

if [ -z "$2" ]; then
    echo "Uso: $0 \"archivo_destino.mp4\" \"archivo_plantilla.mp4\""
    echo "Ejemplo: $0 video_a_corregir.avi video_con_buenos_settings.mp4"
    exit 1
fi

INPUT_DESTINO="$1"
INPUT_PLANTILLA="$2"
OUTPUT_FINAL="${INPUT_DESTINO}_RECODIFICADO.mp4"

echo "================================================="
echo "  🛠️  INSPECCIÓN Y RECODIFICACIÓN POR PLANTILLA"
echo "================================================="
echo "Destino a recodificar: $INPUT_DESTINO"
echo "Plantilla de referencia: $INPUT_PLANTILLA"
echo "-------------------------------------------------"

# =================================================================
# 1. INSPECCIÓN: Extraer Parámetros de la Plantilla (ffprobe)
# =================================================================
echo "🔎 1. Extrayendo parámetros del archivo plantilla..."

# Usamos ffprobe para obtener los parámetros clave del video y audio.
# El formato de salida es compacto para facilitar el parseo.

# --- Parámetros de VIDEO ---
# Extrae el códec de video (ej: h264), bitrate (ej: 500k), frame rate (ej: 25) y resolución.
VIDEO_INFO=$(ffprobe -v error -select_streams v:0 -show_entries stream=codec_name,bit_rate,r_frame_rate,width,height -of default=noprint_wrappers=1:nokey=1 "$INPUT_PLANTILLA")

# Dividimos la información en variables separadas
read -r V_CODEC V_BITRATE V_FRAMERATE V_WIDTH V_HEIGHT <<< "$VIDEO_INFO"

# Convertimos la tasa de bits a formato FFmpeg (ej: 500000 -> 500k) si es necesario, y ajustamos el frame rate.
V_BITRATE_FFMPEG=$(awk '{print int($1/1000)"k"}' <<< "$V_BITRATE")
V_FRAMERATE_FFMPEG=$(echo "$V_FRAMERATE" | awk -F'/' '{if ($2 != 0) printf "%.0f", $1/$2; else print $1}' | awk '{printf "%.0f", $1}') # Convierte 25/1 a 25

# --- Parámetros de AUDIO ---
# Extrae el códec de audio (ej: aac), bitrate (ej: 192k) y sample rate (ej: 48000).
AUDIO_INFO=$(ffprobe -v error -select_streams a:0 -show_entries stream=codec_name,bit_rate,sample_rate -of default=noprint_wrappers=1:nokey=1 "$INPUT_PLANTILLA")

# Dividimos la información
read -r A_CODEC A_BITRATE A_SAMPLERATE <<< "$AUDIO_INFO"

A_BITRATE_FFMPEG=$(awk '{print int($1/1000)"k"}' <<< "$A_BITRATE")

echo "   > Video: Codec=${V_CODEC}, Bitrate=${V_BITRATE_FFMPEG}, FPS=${V_FRAMERATE_FFMPEG}, Res=${V_WIDTH}x${V_HEIGHT}"
echo "   > Audio: Codec=${A_CODEC}, Bitrate=${A_BITRATE_FFMPEG}, SampleRate=${A_SAMPLERATE} Hz"
echo "-------------------------------------------------"

# =================================================================
# 2. RECODIFICACIÓN: Aplicar Parámetros al Archivo Destino (ffmpeg)
# =================================================================
echo "🎬 2. Recodificando $INPUT_DESTINO con los parámetros extraídos..."

# Usamos la sintaxis de variables de Bash para aplicar los parámetros.
ffmpeg -y -i "$INPUT_DESTINO" \
    \
    # Opciones de VIDEO
    -c:v "$V_CODEC" \
    -b:v "$V_BITRATE_FFMPEG" \
    -r "$V_FRAMERATE_FFMPEG" \
    -s "${V_WIDTH}x${V_HEIGHT}" \
    \
    # Opciones de AUDIO
    -c:a "$A_CODEC" \
    -b:a "$A_BITRATE_FFMPEG" \
    -ar "$A_SAMPLERATE" \
    \
    -pix_fmt yuv420p \
    "$OUTPUT_FINAL"

# Captura el código de retorno
rc=$?

if [ $rc -eq 0 ]; then
    echo "================================================="
    echo "✅ ÉXITO: Recodificación finalizada."
    echo "Archivo de salida: $OUTPUT_FINAL"
    echo "================================================="
else
    echo "================================================="
    echo "❌ ERROR: FFmpeg falló con el código $rc."
    echo "================================================="
fi