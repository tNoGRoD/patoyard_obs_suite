#!/bin/bash

# Verificar que se hayan proporcionado al menos dos archivos de entrada (2 parámetros)
if [ $# -lt 2 ]; then
  echo "Uso: $0 video1.mp4 video2.mkv [amplificacion_volumen]"
  echo "video1.mp4 es el archivo del que se usará el VÍDEO (StreamYard)"
  echo "video2.mkv es el archivo del que se usará el AUDIO (música) para sumarlo a el AUDIO (voz) del video1.mp4"
  exit 1
fi

# Obtener los nombres de los archivos de entrada
video1="$1"
video2="$2"

# Obtener el nombre base de video1 sin la extensión
video1_base=$(basename "$video1" | sed 's/\.[^.]*$//')

# Definir el nombre del archivo de salida
output_video="${video1_base}_sumav2.mp4"

# Obtener el valor de amplificación (si está presente)
amplificacion=${3:-0} # Si no se pasa el tercer parámetro, será 0 (sin amplificación)

# Construir el filtro para el audio de video2 dependiendo de si se necesita amplificación
if [ "$amplificacion" -ne 0 ]; then
  # Calcular la ganancia como factor (porcentaje dividido entre 100)
  ffmpeg -i "$video2" -filter_complex "[0:a:1] loudnorm" output_v2.mka

  ffmpeg -i "$video1" -i output_v2.mka -filter_complex "[0:a][1:a]amix=inputs=2:duration=first" -c:v copy -c:a aac -b:a 192k -ar 48000 "$output_video"
#  ganancia=$(echo "scale=2; $amplificacion / 100" | bc)
#  audio_filter="[1:a:1]volume=$ganancia"
else
  # Si no hay amplificación, el filtro no cambia el volumen
  ffmpeg -i "$video1" -i "$video2" -filter_complex "[0:a][1:a:1]amix=inputs=2:duration=first" -c:v copy -c:a aac -b:a 192k -ar 48000 "$output_video"
fi


# Explicación:
# - Si se especifica un tercer parámetro, se utiliza el filtro "volume" para amplificar el audio de video2.
# - Si no se especifica, se aplica un filtro "anull" (no hace nada al audio).
# - El filtro `amix` sigue combinando los audios de ambos videos, y la duración de salida se ajusta a la del primer video.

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

echo "El video final se ha creado: $output_video"
