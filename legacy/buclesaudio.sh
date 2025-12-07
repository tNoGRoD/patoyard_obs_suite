#!/bin/bash

# Verificar si lista.txt existe
if [[ ! -f lista.txt ]]; then
    echo "❌ Error: lista.txt no encontrado."
    exit 1
fi

# Limpiar archivos previos
TEMP_LIST="lista_wav.txt"
rm -f "$TEMP_LIST" audio_final.aac audio_concatenado.wav

# Procesar archivos de la lista
while IFS= read -r line || [[ -n "$line" ]]; do
    # Eliminar prefijos y comillas
    file=$(echo "$line" | sed -E "s/^file '(.+)'$/\1/")

    if [[ ! -f "$file" ]]; then
        echo "⚠️ Advertencia: No se encontró $file. Se saltará."
        continue
    fi

    # Convertir cada archivo a WAV
    temp_file="$(basename "$file" .aac).wav"
    echo "🔄 Convirtiendo: $file -> $temp_file"
    
    # Conversión a WAV
    ffmpeg -y -i "$file" -af "aresample=async=1" -ar 48000 -ac 2 -c:a pcm_s16le "$temp_file"

    if [[ -f "$temp_file" ]]; then
        # Añadir archivo WAV a la lista
        echo "file '$temp_file'" >> "$TEMP_LIST"
    else
        echo "❌ Error: No se generó $temp_file"
    fi
done < lista.txt

# Verificar que la lista no esté vacía
if [[ ! -s "$TEMP_LIST" ]]; then
    echo "❌ Error: La lista de archivos WAV está vacía. Abortando."
    exit 1
fi

# Mostrar el contenido de la lista generada
echo "📄 Contenido de $TEMP_LIST:"
cat "$TEMP_LIST"

# Concatenar los archivos WAV
echo "🔗 Concatenando archivos WAV..."
ffmpeg -y -f concat -safe 0 -i "$TEMP_LIST" -af "aresample=async=1" -c:a pcm_s16le audio_concatenado.wav

if [[ ! -f "audio_concatenado.wav" ]]; then
    echo "❌ Error: No se generó el archivo concatenado."
    exit 1
fi

# Convertir a AAC final sin pérdidas
echo "🎵 Generando archivo final AAC..."
ffmpeg -y -i audio_concatenado.wav -c:a aac -b:a 192k -ar 48000 audio_final.aac

# Limpiar archivos temporales
rm -f lista_wav.txt audio_concatenado.wav *.wav

echo "✅ Archivo final creado correctamente: audio_final.aac"
