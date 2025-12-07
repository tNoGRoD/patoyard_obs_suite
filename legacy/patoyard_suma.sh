#!/bin/bash

# Verificar que se hayan proporcionado dos archivos de entrada
if [ $# -ne 2 ]; then
  echo "Uso: $0 video1.mp4 video2.mkv"
  exit 1
fi

# Obtener los nombres de los archivos de entrada
video1="$1"
video2="$2"

# Combinar las pistas de audio y ajustar la duración
ffmpeg -i "$video1" -i "$video2" -filter_complex "[0:a][1:a:1]amix=inputs=2:duration=first" -c:v copy -c:a aac -b:a 192k -ar 48000 video_final.mp4

# Explicación paso a paso:
# ffmpeg: La herramienta principal para manipular videos y audio.
# -i "$video1": Toma el archivo de video $video1 como entrada.
# -i "$video2": Toma el archivo de video $video2 como entrada.
# -filter_complex: Aplica filtros complejos a los streams de entrada.
# [0:a][1:a:1]: Selecciona los streams de audio:
# [0:a]: El stream de audio principal de $video1.
# [1:a:1]: La pista2 de audio de $video2 (Roll20 Música y efectos).
# amix=inputs=4:duration=$duration: Combina los streams de audio seleccionados:
# inputs=4: Combina 4 streams.
# duration=first: Ajusta la duración a la del primer INPUT ($video1).
# -map 0:v: Mapea el video de $video1 al stream de salida.
# -map 0:a: Mapea el audio de $video1 al stream de salida.
# -c:v copy: Copia el códec de video sin re-codificar.
# -ac 2: Establece el número de canales de audio en 2.
# video_final.mp4: Especifica el nombre del archivo de salida.

echo "El video final se ha creado: video_final.mp4"

