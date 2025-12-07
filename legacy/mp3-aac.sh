#!/bin/bash

for file in *.mp3; do
    if [[ -f "$file" ]]; then
        output="${file%.mp3}.aac"
        echo "Convirtiendo: $file → $output"
        ffmpeg -i "$file" -c:a aac -b:a 192k "$output"
    fi
done

echo "Conversión completada."
