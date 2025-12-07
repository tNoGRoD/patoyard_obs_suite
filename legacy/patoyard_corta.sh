#!/bin/bash

# --- 1. CONFIGURACIÓN HARDCODEADA ---
# Estos valores garantizan que los segmentos de video sean uniformes y estén sincronizados.
V_CODEC="libx264"
V_BITRATE="3000k"
V_RES="1280x720"
V_FPS="30"
V_CRF="23" 
V_PRESET="medium"
A_CODEC="aac"
A_BITRATE="128k"
A_SAMPLERATE="48000"

# --- 2. SOLICITUD INTERACTIVA Y COLECCIÓN DE PUNTOS DE CORTE ---
echo "================================================="
echo " ✂️  CORTE MÚLTIPLE SEGURO (Recodificación)"
echo "================================================="

read -p "Nombre del archivo de video a dividir (ej. video.mp4): " INPUT_FILE

if [ ! -f "$INPUT_FILE" ]; then
    echo "❌ Error: Archivo $INPUT_FILE no encontrado."
    exit 1
fi

# Array para almacenar los tiempos de corte intermedios (HH:MM:SS)
declare -a CUT_TIMES

echo ""
echo "Ingrese los tiempos de corte intermedios (HH:MM:SS) y 'corta' para procesar."
echo "-------------------------------------------------"

while true; do
    read -p "Punto de corte #$((${#CUT_TIMES[@]} + 1)) (o 'corta'): " TIME_INPUT
    
    if [ "$TIME_INPUT" == "corta" ]; then
        break
    elif [[ "$TIME_INPUT" =~ ^[0-9]{2}:[0-9]{2}:[0-9]{2}$ ]]; then
        CUT_TIMES+=("$TIME_INPUT")
        echo "  ✅ Tiempo '$TIME_INPUT' añadido."
    else
        echo "❌ Formato inválido. Use HH:MM:SS (ej. 00:05:30) o 'corta'."
    fi
done

# Verificar si se introdujo algún tiempo de corte
if [ ${#CUT_TIMES[@]} -eq 0 ]; then
    echo "⚠️ No se introdujo ningún punto de corte. Finalizando."
    exit 0
fi

# =================================================================
# 3. PREPARACIÓN Y CONTEO DE SEGMENTOS
# =================================================================

# Añadir el inicio y el fin del video a la lista de tiempos para definir los segmentos
# El tiempo de inicio es siempre 00:00:00
# El tiempo final será capturado del video para el último segmento
PUNTOS_DE_SEGMENTO=("00:00:00")

# Añadir todos los tiempos de corte intermedios
for T in "${CUT_TIMES[@]}"; do
    PUNTOS_DE_SEGMENTO+=("$T")
done

# Capturar la duración total (tiempo final) del video para el último segmento
DURATION=$(ffprobe -v error -show_entries format=duration -of default=noprint_wrappers=1:nokey=1 "$INPUT_FILE")
# Convertir la duración total a formato HH:MM:SS
FINAL_TIME=$(date -u -d @"$DURATION" +%H:%M:%S)

PUNTOS_DE_SEGMENTO+=("$FINAL_TIME")

BASE_NAME=$(basename "$INPUT_FILE" | sed 's/\(.*\)\..*/\1/')
EXT="${INPUT_FILE##*.}" 
SEGMENT_COUNT=0

echo "-------------------------------------------------"
echo "Procesando $((${#PUNTOS_DE_SEGMENTO[@]} - 1)) segmentos..."
echo "-------------------------------------------------"

# =================================================================
# 4. PROCESAMIENTO DE CADA SEGMENTO
# =================================================================

# Recorre la lista de puntos de segmento (00:00:00, Corte1, Corte2, ..., Final)
# El bucle va de 0 hasta el penúltimo elemento
for (( i=0; i < ${#PUNTOS_DE_SEGMENTO[@]} - 1; i++ )); do
    SEGMENT_COUNT=$((SEGMENT_COUNT + 1))
    
    TIME_START="${PUNTOS_DE_SEGMENTO[i]}"
    TIME_END="${PUNTOS_DE_SEGMENTO[i+1]}"
    
    # Formato de sufijo (ej. _corte01)
    SEGMENT_SUFFIX=$(printf "_corte%02d" $SEGMENT_COUNT)
    OUTPUT_FILE="${BASE_NAME}${SEGMENT_SUFFIX}.${EXT}"

    echo "🎬 Segmento #$SEGMENT_COUNT: $TIME_START a $TIME_END -> $OUTPUT_FILE"

    # Comando de Corte Seguro (Recodificación forzada)
    ffmpeg -y -i "$INPUT_FILE" \
        -ss "$TIME_START" \
        -to "$TIME_END" \
        \
        -c:v "$V_CODEC" \
        -b:v "$V_BITRATE" \
        -r "$V_FPS" \
        -s "$V_RES" \
        -crf "$V_CRF" \
        -preset "$V_PRESET" \
        -pix_fmt yuv420p \
        -vf "scale='trunc(iw/2)*2:trunc(ih/2)*2'" \
        \
        -c:a "$A_CODEC" \
        -b:a "$A_BITRATE" \
        -ar "$A_SAMPLERATE" \
        \
        "$OUTPUT_FILE"
        
    if [ $? -ne 0 ]; then
        echo "❌ ERROR: Falló el procesamiento del segmento $SEGMENT_COUNT. Terminando."
        exit 1
    fi
    echo "  ✅ Segmento creado."
done

# =================================================================
# 5. CONTROL DE ÉXITO
# =================================================================
echo ""
echo "================================================"
echo "✨ PROCESO COMPLETADO ✨"
echo "Se crearon $SEGMENT_COUNT archivos."
echo "================================================"