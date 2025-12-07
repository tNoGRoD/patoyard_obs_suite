#!/bin/bash

# --- 1. Variables Globales y Funciones ---
echo "================================================="
echo " 🔗 CONCATENACIÓN INTERACTIVA DE MÚLTIPLES ARCHIVOS"
echo "================================================="

# Array para guardar la lista de archivos a concatenar
declare -a INPUT_FILES
# Directorio temporal para los archivos .ts y la lista
TEMP_DIR="concat_temp_$(date +%s)"
LIST_FILE="${TEMP_DIR}/lista.txt"

# Función de limpieza (se llama al final o en caso de error)
cleanup() {
    echo ""
    echo "--- Limpieza de archivos temporales ---"
    if [ -d "$TEMP_DIR" ]; then
        rm -rf "$TEMP_DIR"
        echo "Directorio temporal $TEMP_DIR eliminado."
    fi
}

# Trampa para limpiar si el script es interrumpido
trap cleanup EXIT

# Crear directorio temporal
mkdir -p "$TEMP_DIR"
echo "Directorio temporal creado: $TEMP_DIR"

# =================================================================
# 2. INGRESO INTERACTIVO DE ARCHIVOS
# =================================================================
echo ""
echo "--- 2. Ingreso de Archivos a Concatenar ---"
COUNT=1

while true; do
    read -p "Ingrese Archivo #$COUNT (o escriba 'procesar' para continuar): " FILE_INPUT
    
    # 2.1. Condición de Salida
    if [ "$FILE_INPUT" == "procesar" ]; then
        if [ ${#INPUT_FILES[@]} -lt 2 ]; then
            echo "⚠️ Debe ingresar al menos dos archivos para concatenar."
            continue
        fi
        break
    fi
    
    # 2.2. Validación del Archivo
    if [ -f "$FILE_INPUT" ]; then
        INPUT_FILES+=("$FILE_INPUT")
        echo "  ✅ Archivo '$FILE_INPUT' añadido a la lista."
        COUNT=$((COUNT + 1))
    else
        echo "❌ Error: Archivo '$FILE_INPUT' no encontrado o nombre inválido."
    fi
done

# Asignar nombre al archivo de salida
BASE_NAME=$(basename "${INPUT_FILES[0]}")
EXT="${BASE_NAME##*.}" # Extrae la extensión del primer archivo
OUTPUT_FILE="CONCATENADO_FINAL.${EXT}"

# =================================================================
# 3. PRE-PROCESAMIENTO: Convertir a MPEG-TS (para uniones robustas)
# =================================================================
echo ""
echo "--- 3. Pre-procesando archivos a formato MPEG-TS ---"
echo "" > "$LIST_FILE" # Asegura que la lista inicie vacía

COUNT_TS=0 # Contador simple para nombrar los archivos temporales de forma segura

for INPUT_FILE in "${INPUT_FILES[@]}"; do
    # Generar un nombre de archivo TS temporal simple y único
    TS_FILE="${TEMP_DIR}/file_${COUNT_TS}.ts"
    
    echo "🔄 Procesando: $(basename "$INPUT_FILE") -> $TS_FILE"
    
    # Comando crucial para corregir timestamps
    ffmpeg -y -i "$INPUT_FILE" -c copy -bsf:v h264_mp4toannexb -f mpegts "$TS_FILE"
    
    if [ $? -ne 0 ]; then
        echo "❌ Error en el pre-procesamiento de $(basename "$INPUT_FILE"). Abortando."
        exit 1
    fi
    
    # Añadir el archivo TS a la lista con la RUTA COMPLETA
    echo "file '$TS_FILE'" >> "$LIST_FILE"
    
    COUNT_TS=$((COUNT_TS + 1))
done

echo "  ✅ Archivos TS listos en el directorio temporal."

# =================================================================
# 4. CONCATENACIÓN: Crear la lista y unir los archivos TS (CORREGIDO)
# =================================================================
echo "🔗 4. Concatenando archivos TS..."

# 4.1. Moverse al directorio temporal
CURRENT_DIR=$(pwd)
cd "$TEMP_DIR"

# 4.2. Crear la lista.txt (usando solo los nombres de archivo)
echo "" > "lista.txt" # Asegura que la lista inicie vacía

COUNT_TS=0
for INPUT_FILE in "${INPUT_FILES[@]}"; do
    TS_NAME="file_${COUNT_TS}.ts"
    
    # ¡Clave! Escribir solo el nombre del archivo (no la ruta) en la lista, 
    # ya que FFmpeg se ejecutará en este directorio.
    echo "file '$TS_NAME'" >> "lista.txt" 
    COUNT_TS=$((COUNT_TS + 1))
done

# 4.3. Concatenación final (rápida con -c copy)
# Ejecución dentro de $TEMP_DIR
ffmpeg -y -f concat -safe 0 -i "lista.txt" -c copy -map 0 "$OUTPUT_FILE"

if [ $? -ne 0 ]; then 
    echo "❌ Error en la Concatenación Final (en $TEMP_DIR)."
    cd "$CURRENT_DIR" # Volver al directorio original antes de salir
    exit 1
fi

# 4.4. Mover el archivo de salida y volver al directorio original
mv "$OUTPUT_FILE" "$CURRENT_DIR/"
cd "$CURRENT_DIR"

echo "  ✅ Concatenación exitosa: $OUTPUT_FILE"

# La función cleanup() se llama automáticamente al final (gracias a 'trap EXIT')