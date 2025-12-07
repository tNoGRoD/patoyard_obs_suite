#!/bin/bash

# Haz que el script sea ejecutable con el siguiente comando:
# chmod +x get_duration.sh

# El tipo de codificación debe ser:
#  Unicode (UTF-8)
# El tipo de salto de línea debe ser:
#  Unix (LF)

# Ask for the prefix of the filenames
read -p "Enter the beginning of the filenames: " prefix
echo ""

# Process all files in the current directory that start with the given prefix
for file in "${prefix}"*; do
    if [ -f "$file" ]; then
        duration=$(ffmpeg -i "$file" 2>&1 | grep "Duration" | awk '{print $2}' | tr -d ,)
        duration_clean=${duration%.*}
        #echo "$file:"
        echo "$duration_clean"
        echo ""
    fi
done
