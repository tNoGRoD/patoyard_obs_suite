#!/bin/bash

# Normaliza el audio de todos los archivos .MKV que se encuentren en el mismo directorio que este script.

for input in *.mkv; do
    echo "Processing $input"

    # Analyze the file and capture the loudnorm parameters
    loudnorm_params=$(ffmpeg -hide_banner -i "$input" -af loudnorm=print_format=json -f null /dev/null 2>&1 | awk '/^{/{flag=1} flag; /}/{flag=0}' | jq '.')

    # Verify if we got the parameters correctly
    if [ -z "$loudnorm_params" ]; then
        echo "Error: Could not extract loudnorm parameters for $input"
        continue
    fi
    
    input_i=$(echo "$loudnorm_params" | jq -r .input_i)
    input_tp=$(echo "$loudnorm_params" | jq -r .input_tp)
    input_lra=$(echo "$loudnorm_params" | jq -r .input_lra)
    input_thresh=$(echo "$loudnorm_params" | jq -r .input_thresh)
    offset=$(echo "$loudnorm_params" | jq -r .target_offset)

    # Normalize the audio
    ffmpeg -i "$input" -af "loudnorm=I=-23:TP=-2:LRA=11:measured_I=$input_i:measured_TP=$input_tp:measured_LRA=$input_lra:measured_thresh=$input_thresh:offset=$offset:linear=true:print_format=summary" -c:v copy -c:a aac -b:a 192k -ar 48000 "${input%.*}_normalized.mkv"
done
