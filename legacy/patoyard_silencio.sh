#!/bin/bash

# Verificar que se hayan proporcionado los parámetros correctos
if [ $# -lt 3 ]; then
  echo "Uso: $0 video.mkv inicio_silencio fin_silencio"
  echo "video.mkv: El archivo de video a procesar"
  echo "inicio_silencio: Tiempo de inicio del silencio (formato 00:00:00)"
  echo "fin_silencio: Tiempo de fin del silencio (formato 00:00:00)"
  exit 1
fi

# Obtener los parámetros
video="$1"
inicio_silencio="$2"
fin_silencio="$3"

# Convertir tiempos de hh:mm:ss a segundos
inicio_s=$(echo "$inicio_silencio" | awk -F: '{ print ($1 * 3600) + ($2 * 60) + $3 }')
fin_s=$(echo "$fin_silencio" | awk -F: '{ print ($1 * 3600) + ($2 * 60) + $3 }')

# Verificar que los tiempos sean válidos
if [ "$inicio_s" -ge "$fin_s" ]; then
  echo "Error: El tiempo de inicio del silencio debe ser menor que el tiempo de fin."
  exit 1
fi

# Generar el nombre del archivo de salida
video_base=$(basename "$video" | sed 's/\.[^.]*$//')
output_video="${video_base}_silenciado.mkv"

# Ejecutar ffmpeg para silenciar la segunda pista de audio
ffmpeg -i "$video" -filter_complex "[0:a:1]volume=enable='between(t,$inicio_s,$fin_s)':volume=0[aout]" -map 0:v -map 0:a:0 -map "[aout]" -map 0:a:2 -c:v copy -c:a aac -b:a 192k "$output_video"

echo "Proceso completado. Archivo generado: $output_video"
