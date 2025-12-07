import subprocess
import os
import re
import datetime
import json
import time

# --- LOGGING GLOBAL ---
LOG_MESSAGES = []

def log_message(message, is_error=False):
    """Captura mensajes para el resumen final e imprime."""
    prefix = "❌ ERROR: " if is_error else "✅ LOG: "
    LOG_MESSAGES.append(prefix + message)
    print(message)


# =================================================================
# 1. CONFIGURACIÓN HARDCODEADA Y OBJETIVOS LUFS
# =================================================================
CONFIG = {
    # Video
    "V_CODEC": "libx264",
    "V_BITRATE": "3000k",
    "V_RES": "1280x720",
    "V_FPS": "30",
    "V_CRF": "23", 
    "V_PRESET": "medium",
    # Audio
    "A_CODEC": "aac",
    "A_BITRATE": "128k",
    "A_SAMPLERATE": "48000",
    # Sonoridad (Loudness)
    "TARGET_VOZ_LUFS": "-18",    
    "TARGET_MUSICA_LUFS": "-33", 
    "TARGET_TP": "-2",           
    # Índices de Stream (Confirmados)
    "IDX_VIDEO_MP4": "0:v:0",
    "IDX_VOZ_MP4": "0:a:0",
    "IDX_MUSICA1_MKV": "0:a:1",
    "IDX_MUSICA2_MKV": "0:a:2",
}

# =================================================================
# FUNCIÓN DE NORMALIZACIÓN LOUDNORM (GLOBAL)
# =================================================================
def normalize_audio(input_file, output_file, target_i):
    """Normaliza audio en dos pasadas. Maneja el silencio total (-inf) con reemplazo."""
    log_message(f"  > 🔊 Normalizando {os.path.basename(input_file)} a {target_i} LUFS...")
    
    # P1: Medición (Usamos check=False para no detener Python en caso de -inf)
    command_p1 = [
        "ffmpeg", "-i", input_file,
        "-af", f"loudnorm=I={target_i}:TP={CONFIG['TARGET_TP']}:LRA=11:print_format=json",
        "-f", "null", "-"
    ]
    
    result = subprocess.run(command_p1, stderr=subprocess.PIPE, text=True, check=False)
    
    # --- Detección y Manejo de Silencio Total ---
    # La pista es silenciosa si FFmpeg devuelve error Y menciona -inf/Result too large.
    if result.returncode != 0 and ("measured_I" in result.stderr and ("-inf" in result.stderr or "Result too large" in result.stderr)):
        
        log_message(f"    ⚠️ DETECTADO SILENCIO TOTAL (-inf) en {os.path.basename(input_file)}. Creando archivo silencioso de reemplazo.", is_error=False)
        
        # Obtener Duración del Archivo de Entrada para crear el silencio
        duration_cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", input_file]
        duration_output = subprocess.run(duration_cmd, capture_output=True, text=True, check=False).stdout.strip()
        
        try:
            duration_sec = float(duration_output)
        except ValueError:
            log_message(f"❌ Falló la obtención de la duración para el archivo silencioso.", is_error=True)
            return False

        # Comando para crear un archivo WAV silencioso con la duración exacta
        command_silence = [
            "ffmpeg", "-y", 
            "-f", "lavfi", 
            "-i", f"anullsrc=channel_layout=stereo:sample_rate={CONFIG['A_SAMPLERATE']}",
            "-t", str(duration_sec), 
            "-c:a", "pcm_s16le", 
            "-ar", CONFIG['A_SAMPLERATE'],
            output_file
        ]
        
        if subprocess.run(command_silence, check=False).returncode != 0:
            log_message(f"❌ Falló la creación del archivo silencioso de reemplazo.", is_error=True)
            return False
        
        return True # Éxito: Silencio reemplazado

    # --- Manejo de Otros Errores de Medición ---
    if result.returncode != 0:
        log_message(f"❌ Falló la medición (P1) en {os.path.basename(input_file)}.", is_error=True)
        log_message(result.stderr, is_error=True)
        return False
        
    # --- P2: Aplicación (Solo si la medición fue exitosa) ---
    try:
        stats_line = re.search(r"\{.*?\}", result.stderr, re.DOTALL).group(0)
        stats = json.loads(stats_line)
    except (AttributeError, json.JSONDecodeError):
        log_message(f"❌ No se pudo obtener el JSON de estadísticas de {os.path.basename(input_file)}.", is_error=True)
        return False
        
    offset = stats.get('target_offset')
    
    command_p2 = [
        "ffmpeg", "-y", "-i", input_file,
        "-af", (
            f"loudnorm=I={target_i}:TP={CONFIG['TARGET_TP']}:LRA=11:"
            f"measured_I={stats.get('input_i')}:measured_TP={stats.get('input_tp')}:"
            f"measured_LRA={stats.get('input_lra')}:measured_thresh={stats.get('input_thresh')}:"
            f"offset={offset}:linear=true"
        ),
        "-c:a", "pcm_s16le", "-ar", "44100", output_file
    ]

    log_message(f"    > Offset calculado: {offset} dB")
    
    if subprocess.run(command_p2, check=False).returncode != 0:
        log_message(f"❌ Falló la aplicación (P2) en {os.path.basename(input_file)}.", is_error=True)
        return False

    return True

# =================================================================
# FUNCIÓN 1: NORMALIZACIÓN Y CORTE (ANTIGUO main)
# =================================================================
def normalizacion_y_corte():
    
    global LOG_MESSAGES
    LOG_MESSAGES = [] # Reiniciar logs para esta ejecución
    
    print("\n=================================================")
    print(" ✂️ FUNCIÓN SELECCIONADA: NORMALIZACIÓN Y CORTE")
    print("=================================================")

    read_input = input("Ingrese el nombre BASE del archivo (sin extensión): ")
    
    # --- Construcción de las rutas y validación ---
    input_mp4 = f"{read_input}.mp4"
    input_mkv = f"{read_input}.mkv"

    if not os.path.exists(input_mp4):
        print(f"❌ Error: Archivo de video/voz ({input_mp4}) no encontrado.")
        return
    if not os.path.exists(input_mkv):
        print(f"❌ Error: Archivo de música ({input_mkv}) no encontrado.")
        return

    # --- Variables Globales y Carpeta Temporal ---
    base_name = read_input
    ext = "mp4" 
    temp_dir = f"{base_name}_master_temp"
    cuts_file = os.path.join(temp_dir, "cortes.txt")

    os.makedirs(temp_dir, exist_ok=True)
    log_message(f"Carpeta temporal de trabajo: {temp_dir}")

    # --- CREACIÓN DEL ARCHIVO DE PLANTILLA ---
    try:
        with open(cuts_file, 'w') as f:
            f.write("v\n")
            f.write("00:00:00\n")
            f.write("x\n")
            f.write("00:00:00\n")
            f.write("v\n")
        print("\n=================================================")
        print("1. ¡ARCHIVO CREADO! 📝")
        print(f"   La plantilla cortes.txt fue creada en:\n   {cuts_file}")
        print("2. Edite el archivo con sus tiempos de corte (HH:MM:SS) y guárdelo.")
        print("=================================================")
    except IOError:
        print(f"❌ Error: No se pudo crear la plantilla en {temp_dir}. Terminando.")
        return

    # --- Espera y Lectura del Archivo de Cortes ---
    input("Presione [Enter] una vez que haya editado y guardado cortes.txt...")

    # Leer el archivo con manejo de errores de formato
    segment_types = []
    cut_times = []
    
    try:
        with open(cuts_file, 'r') as f:
            for line in f:
                line = line.strip()
                if line in ("v", "x"):
                    segment_types.append(line)
                elif re.match(r"^\d{2}:\d{2}:\d{2}$", line):
                    cut_times.append(line)
                elif line:
                    log_message(f"❌ Advertencia: Línea ignorada en cortes.txt: '{line}' (Formato inválido).", is_error=True)
    except IOError:
        print(f"❌ Error: El archivo de cortes {cuts_file} no pudo ser leído. Terminando.")
        return

    # Validaciones de la estructura
    total_cut_times = len(cut_times)
    total_segments = len(segment_types)

    if total_segments != (total_cut_times + 1) or total_segments == 0:
        print(f"\n❌ ERROR FATAL DE ESTRUCTURA. Segmentos ({total_segments}) no coinciden con Tiempos ({total_cut_times} + 1).")
        print("   Por favor, verifique que la estructura sea tipo-tiempo-tipo-tiempo-tipo.")
        return

    # --- Preparación de los puntos de inicio/fin del segmento ---
    puntos_de_segmento = ["00:00:00"] + cut_times
    
    # Obtener la duración total del video (para el último segmento)
    ffprobe_command = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", input_mp4]
    duration_str = subprocess.run(ffprobe_command, capture_output=True, text=True, check=True).stdout.strip()
    
    try:
        duration_seconds = float(duration_str)
        final_time = str(datetime.timedelta(seconds=round(duration_seconds)))
    except ValueError:
        print("❌ Error: No se pudo obtener la duración del video. Asegúrese de que el archivo no esté corrupto.")
        return

    puntos_de_segmento.append(final_time)
    
    # Archivos para las pistas NORMALIZADAS COMPLETAS
    NORM_VOZ_FULL = os.path.join(temp_dir, "norm_voz_full.wav")
    NORM_MUS1_FULL = os.path.join(temp_dir, "norm_mus1_full.wav")
    NORM_MUS2_FULL = os.path.join(temp_dir, "norm_mus2_full.wav")
    
    TEMP_VOZ_FULL = os.path.join(temp_dir, "temp_voz_full.wav")
    TEMP_MUS1_FULL = os.path.join(temp_dir, "temp_mus1_full.wav")
    TEMP_MUS2_FULL = os.path.join(temp_dir, "temp_mus2_full.wav")


    # =================================================================
    # 3. FASE PREVIA: NORMALIZACIÓN GLOBAL DE PISTAS COMPLETAS
    # =================================================================
    log_message("\n--- 3. FASE PREVIA: Normalización GLOBAL de Pistas Completas ---")

    # 3.1. Extracción de Pistas RAW Completas
    log_message("  > Extrayendo pistas RAW completas (para normalización)...")
    
    command_ext_voz = ["ffmpeg", "-y", "-i", input_mp4, "-map", CONFIG['IDX_VOZ_MP4'], "-c:a", "pcm_s16le", TEMP_VOZ_FULL]
    command_ext_mus1 = ["ffmpeg", "-y", "-i", input_mkv, "-map", CONFIG['IDX_MUSICA1_MKV'], "-c:a", "pcm_s16le", TEMP_MUS1_FULL]
    command_ext_mus2 = ["ffmpeg", "-y", "-i", input_mkv, "-map", CONFIG['IDX_MUSICA2_MKV'], "-c:a", "pcm_s16le", TEMP_MUS2_FULL]

    if subprocess.run(command_ext_voz, check=False).returncode != 0: return
    if subprocess.run(command_ext_mus1, check=False).returncode != 0: return
    if subprocess.run(command_ext_mus2, check=False).returncode != 0: return

    # 3.2. Normalización de Pistas RAW Completas
    log_message("  > Normalizando pistas COMPLETAS (Voz: -18 LUFS, Música: -33 LUFS)...")
    if not normalize_audio(TEMP_VOZ_FULL, NORM_VOZ_FULL, CONFIG['TARGET_VOZ_LUFS']): return
    if not normalize_audio(TEMP_MUS1_FULL, NORM_MUS1_FULL, CONFIG['TARGET_MUSICA_LUFS']): return
    if not normalize_audio(TEMP_MUS2_FULL, NORM_MUS2_FULL, CONFIG['TARGET_MUSICA_LUFS']): return

    log_message("✅ Normalización Global de las pistas completas finalizada.")
    
    
    # =================================================================
    # 4. BUCLE DE PROCESAMIENTO: CORTE RÁPIDO Y MASTERIZACIÓN
    # =================================================================
    processed_count = 0
    
    print("\n-------------------------------------------------")
    log_message("--- 4. Ejecutando Cortes Rápidos y Masterización ---")
    print("-------------------------------------------------")
    
    for i in range(total_segments):
        segment_type = segment_types[i]
        time_start = puntos_de_segmento[i]
        time_end = puntos_de_segmento[i+1]
        
        log_message(f"\n🎬 --- SEGMENTO #{i+1} [Tipo: {segment_type}]: {time_start} a {time_end} ---")

        if segment_type == "x":
            log_message("  > ⏩ Segmento marcado como 'x' (externo/salto). Se omite el procesamiento.")
            continue

        # --- INICIO DEL PROCESAMIENTO DE SEGMENTO 'V' ---
        processed_count += 1
        
        segment_suffix = f"_corte{processed_count:02d}"
        
        # 1. Definir la RUTA FINAL (en el directorio principal)
        final_output_path = f"{base_name}{segment_suffix}_MASTER.{ext}" 
        
        # 2. Definir rutas temporales para el segmento (TODAS en temp_dir)
        temp_cut_video = os.path.join(temp_dir, f"{base_name}{segment_suffix}_video_cut_temp.{ext}") # Video cortado (temporal)
        norm_voz = os.path.join(temp_dir, f"norm_voz_{processed_count}.wav")
        norm_mus1 = os.path.join(temp_dir, f"norm_mus1_{processed_count}.wav")
        norm_mus2 = os.path.join(temp_dir, f"norm_mus2_{processed_count}.wav")
        final_audio = os.path.join(temp_dir, f"audio_mix_{processed_count}.aac")
        temp_master_mux = os.path.join(temp_dir, f"{base_name}_corte{processed_count:02d}_muxing_temp.{ext}") # Segmento masterizado final temporal
        
        # --- 4.1. CORTE DE VIDEO Y AUDIO NORMALIZADO ---
        log_message("  > ✂️ Cortando video y audio ya normalizado (Rápido)...")
        
        # 4.1.1. Cortar y Recodificar el Video (SALE a temp_cut_video DENTRO de temp_dir)
        command_cut_video = [
            "ffmpeg", "-y", "-i", input_mp4, "-ss", time_start, "-to", time_end,
            "-c:v", CONFIG['V_CODEC'], "-b:v", CONFIG['V_BITRATE'], "-r", CONFIG['V_FPS'], 
            "-s", CONFIG['V_RES'], "-crf", CONFIG['V_CRF'], "-preset", CONFIG['V_PRESET'],
            "-pix_fmt", "yuv420p", "-vf", "scale='trunc(iw/2)*2:trunc(ih/2)*2'",
            "-map", CONFIG['IDX_VIDEO_MP4'], temp_cut_video 
        ]
        if subprocess.run(command_cut_video, check=False).returncode != 0: return
        
        # 4.1.2. Cortar el Audio Normalizado (Rápido con -c copy)
        command_cut_voz = ["ffmpeg", "-y", "-i", NORM_VOZ_FULL, "-ss", time_start, "-to", time_end, "-c", "copy", norm_voz]
        command_cut_mus1 = ["ffmpeg", "-y", "-i", NORM_MUS1_FULL, "-ss", time_start, "-to", time_end, "-c", "copy", norm_mus1]
        command_cut_mus2 = ["ffmpeg", "-y", "-i", NORM_MUS2_FULL, "-ss", time_start, "-to", time_end, "-c", "copy", norm_mus2]

        if subprocess.run(command_cut_voz, check=False).returncode != 0: return
        if subprocess.run(command_cut_mus1, check=False).returncode != 0: return
        if subprocess.run(command_cut_mus2, check=False).returncode != 0: return

        # --- 4.2. MEZCLA DE AUDIO Y MASTERIZACIÓN FINAL ---
        log_message("  > 🎧 Mezclando y uniendo al video...")
        
        # 4.2.1. Mezcla de Audio (Creación de $FINAL_AUDIO)
        command_mix = [
            "ffmpeg", "-y", "-i", norm_voz, "-i", norm_mus1, "-i", norm_mus2,
            "-filter_complex", "[1:a][2:a]amix=inputs=2:normalize=0[musica_sum]; [0:a][musica_sum]amix=inputs=2:normalize=0",
            "-c:a", "aac", "-b:a", "192k", final_audio
        ]
        if subprocess.run(command_mix, check=False).returncode != 0: return

        # 4.2.2. Reemplazo del audio en el archivo cortado
        
        command_master = [
            "ffmpeg", "-y", "-i", temp_cut_video, "-i", final_audio, 
            "-c:v", "copy",
            "-map", "0:v:0", # Video del archivo cortado (Input 0)
            "-map", "1:a:0", # Audio mezclado (Input 1)
            "-map_metadata", "-1",
            temp_master_mux
        ]
        
        if subprocess.run(command_master, check=False).returncode != 0: return
        
        # Renombrar el archivo final masterizado del temporal (temp_master_mux) al nombre final (final_output_path)
        os.replace(temp_master_mux, final_output_path)
        
        log_message(f"  ✅ Segmento MASTER creado: {final_output_path}")
        
    # =posición 5. CONTROL DE ÉXITO FINAL Y REVISIÓN DE TEMPORALES
    print("\n\n================================================")
    print("        ✨ RESUMEN DE PROCESAMIENTO ✨")
    print("================================================")
    
    # Imprimir todos los mensajes capturados
    for msg in LOG_MESSAGES:
        print(msg)
        
    print("------------------------------------------------")
    print(f"✨ PROCESO MASTER COMPLETO: {processed_count} archivos procesados.")
    print("================================================")
    print(f"\n🚨 IMPORTANTE: La carpeta de archivos temporales\n    {temp_dir}\n    NO ha sido eliminada. Por favor, bórrela manualmente.")

import subprocess
import os
import re
# (Asegúrate de que estas importaciones ya estén en la parte superior de tu script)


# =================================================================
# FUNCIÓN DE UTILIDAD: OBTENER RESUMEN DE STREAMS
# =================================================================
def obtener_resumen_streams(file_path):
    """
    Inspecciona un archivo y devuelve un resumen de sus streams de video y audio.
    Devuelve (video_summary, audio_summary) o None en caso de error.
    """
    
    # Comando ffprobe para obtener codec_name, width, height, r_frame_rate
    video_command = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height,r_frame_rate",
        "-of", "default=noprint_wrappers=1:nokey=1", file_path
    ]
    
    # Comando ffprobe para obtener codec_name, sample_rate, bit_rate
    audio_command = [
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=codec_name,sample_rate,bit_rate",
        "-of", "default=noprint_wrappers=1:nokey=1", file_path
    ]

    try:
        video_result = subprocess.run(video_command, capture_output=True, text=True, check=True)
        audio_result = subprocess.run(audio_command, capture_output=True, text=True, check=True)
        
        video_specs = video_result.stdout.strip().split('\n')
        audio_specs = audio_result.stdout.strip().split('\n')
        
        # Resumen de Video
        if len(video_specs) >= 4:
            v_codec, v_w, v_h, v_fps = video_specs[0], video_specs[1], video_specs[2], video_specs[3]
            video_summary = f"{v_codec} ({v_w}x{v_h}, {v_fps} FPS)"
        else:
            video_summary = "N/A o Incompleto"
        
        # Resumen de Audio
        if len(audio_specs) >= 3:
            a_codec, a_sr, a_br = audio_specs[0], audio_specs[1], audio_specs[2]
            # Convertir bps a kb/s y redondear a dos decimales
            a_bitrate_kbps = f"{int(a_br)/1000:.2f}" if a_br.isdigit() else 'N/A'
            audio_summary = f"{a_codec} ({a_sr} Hz, {a_bitrate_kbps} kb/s)"
        else:
            audio_summary = "N/A o Incompleto"

        return video_summary, audio_summary
        
    except subprocess.CalledProcessError:
        return f"Error al inspeccionar: {os.path.basename(file_path)}", "Error al inspeccionar"
    except Exception:
        return "Error Desconocido", "Error Desconocido"
# =================================================================
# FUNCIÓN DE UTILIDAD: OBTENER RESUMEN DE STREAMS
# =================================================================
def obtener_resumen_streams(file_path):
    """
    Inspecciona un archivo y devuelve un resumen de sus streams de video y audio.
    Devuelve (video_summary, audio_summary) o None en caso de error.
    """
    
    # Comando ffprobe para obtener codec_name, width, height, r_frame_rate
    video_command = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height,r_frame_rate",
        "-of", "default=noprint_wrappers=1:nokey=1", file_path
    ]
    
    # Comando ffprobe para obtener codec_name, sample_rate, bit_rate
    audio_command = [
        "ffprobe", "-v", "error", "-select_streams", "a:0",
        "-show_entries", "stream=codec_name,sample_rate,bit_rate",
        "-of", "default=noprint_wrappers=1:nokey=1", file_path
    ]

    try:
        video_result = subprocess.run(video_command, capture_output=True, text=True, check=True)
        audio_result = subprocess.run(audio_command, capture_output=True, text=True, check=True)
        
        video_specs = video_result.stdout.strip().split('\n')
        audio_specs = audio_result.stdout.strip().split('\n')
        
        # Resumen de Video
        if len(video_specs) >= 4:
            v_codec, v_w, v_h, v_fps = video_specs[0], video_specs[1], video_specs[2], video_specs[3]
            video_summary = f"{v_codec} ({v_w}x{v_h}, {v_fps} FPS)"
        else:
            video_summary = "N/A o Incompleto"
        
        # Resumen de Audio
        if len(audio_specs) >= 3:
            a_codec, a_sr, a_br = audio_specs[0], audio_specs[1], audio_specs[2]
            # Convertir bps a kb/s y redondear
            a_bitrate_kbps = f"{int(a_br)/1000:.2f}" if a_br.isdigit() else 'N/A'
            audio_summary = f"{a_codec} ({a_sr} Hz, {a_bitrate_kbps} kb/s)"
        else:
            audio_summary = "N/A o Incompleto"

        return video_summary, audio_summary
        
    except subprocess.CalledProcessError:
        return f"Error al inspeccionar: {os.path.basename(file_path)}", "Error al inspeccionar"
    except Exception:
        return "Error Desconocido", "Error Desconocido"


# =================================================================
# FUNCIÓN DE UTILIDAD: VALIDACIÓN DE CONCATENACIÓN
# =================================================================
def validar_concatenacion(video_files):
    """
    Comprueba que todos los archivos de video en la lista tengan la misma
    resolución, códec, y tasa de fotogramas (FPS). Devuelve (is_valid, error_msg).
    """
    if not video_files:
        return False, "La lista de videos está vacía."

    base_specs = None
    inconsistent_files = []
    
    for i, file_path in enumerate(video_files):
        # Comando ffprobe para obtener codec_name, width, height, r_frame_rate, codec_type
        command = [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=codec_name,width,height,r_frame_rate",
            "-of", "default=noprint_wrappers=1:nokey=1", file_path
        ]
        
        try:
            result = subprocess.run(command, capture_output=True, text=True, check=True)
            specs = result.stdout.strip().split('\n')
            
            if len(specs) < 4:
                 return False, f"El archivo '{os.path.basename(file_path)}' tiene metadatos incompletos o no tiene stream de video."
            
            current_specs = (specs[0], specs[1], specs[2], specs[3])

            if i == 0:
                base_specs = current_specs
            elif current_specs != base_specs:
                # Si hay inconsistencia, lo registramos.
                inconsistent_files.append((file_path, current_specs))

        except subprocess.CalledProcessError as e:
            log_message(f"❌ Error al inspeccionar '{os.path.basename(file_path)}'.", is_error=True)
            log_message(f"Detalle del error: {e.stderr.strip()}", is_error=True)
            return False, "Fallo en la inspección de FFprobe."
        
    if inconsistent_files:
        # Devolvemos False para indicar inconsistencia, pero el mensaje es una ADVERTENCIA
        return False, f"Se detectaron {len(inconsistent_files)} archivos inconsistentes con las especificaciones base ({base_specs})."
    else:
        return True, None


# =================================================================
# FUNCIÓN 2: UNIÓN DE CORTES
# =================================================================
def union_de_cortes():
    global LOG_MESSAGES
    LOG_MESSAGES = [] # Reiniciar logs

    print("\n=================================================")
    print(" 🔗 FUNCIÓN SELECCIONADA: UNIÓN DE SEGMENTOS")
    print("=================================================")

    # Solicitar el nombre base
    base_name_input = input("Ingrese el nombre BASE del archivo (ej: 2025a09m10d22h13m29 Frecuencia 02): ")
    
    # Construir el nombre del archivo de lista y la ruta de salida
    list_file_name = f"{base_name_input}_union.txt"
    output_file_name = f"{base_name_input}_UNION_MASTER.mp4"
    
    if not os.path.exists(list_file_name):
        log_message(f"❌ Error: Archivo de lista '{list_file_name}' no encontrado en el directorio actual.", is_error=True)
        return

    # 1. Leer la lista de archivos a concatenar
    video_files_to_join = []
    try:
        with open(list_file_name, 'r') as f:
            for line in f:
                line = line.strip()
                if line.lower().startswith("file "):
                    match = re.search(r"file\s+'(.+?)'", line)
                    if match:
                        file_path = match.group(1)
                        if os.path.exists(file_path):
                            video_files_to_join.append(file_path)
                        else:
                            log_message(f"❌ Advertencia: Archivo '{file_path}' listado pero no encontrado. Saltando.", is_error=True)
    except IOError:
        log_message(f"❌ Error al leer el archivo de lista '{list_file_name}'.", is_error=True)
        return

    if len(video_files_to_join) < 2:
        log_message("❌ La lista debe contener al menos dos archivos de video válidos para la unión.", is_error=True)
        return

    # 2. Generación del Resumen de Streams y Validación
    log_message("\n--- 2. Generando Resumen de Streams y Comprobación de Consistencia ---")
    summary_data = []
    inconsistent_count = 0
    base_v_specs = None
    
    for i, file_path in enumerate(video_files_to_join):
        v_summary, a_summary = obtener_resumen_streams(file_path)
        
        # Comprobar la consistencia del VIDEO con el primer archivo (para validación)
        current_v_specs = v_summary.split('(')[0].strip() if '(' in v_summary else v_summary
        if i == 0:
            base_v_specs = current_v_specs
        elif current_v_specs != base_v_specs:
            inconsistent_count += 1
        
        # Añadir todos los datos al resumen (incluyendo el estado de consistencia)
        is_consistent = (current_v_specs == base_v_specs)
        summary_data.append((os.path.basename(file_path), v_summary, a_summary, is_consistent))

    # --- Imprimir la tabla de Resumen Tabular (Doble Línea) ---
    
    COL_WIDTH_VIDEO = 30 # Ancho fijo para las columnas de datos
    COL_WIDTH_AUDIO = 25

    print("\n" + "="*95)
    print(f"| {'#':<3} | {'ARCHIVO':<30} | {'VIDEO (Base)':<{COL_WIDTH_VIDEO}} | {'AUDIO':<{COL_WIDTH_AUDIO}} |")
    print("|" + "-"*95)
    
    for i, (name, v_sum, a_sum, is_consistent) in enumerate(summary_data):
        
        # LÍNEA 1: Nombre del Archivo
        print(f"| {i+1:<3} | {name:<30} | {'':<{COL_WIDTH_VIDEO}} | {'':<{COL_WIDTH_AUDIO}} |")
        
        # LÍNEA 2: Especificaciones de Video y Audio (Alineadas)
        v_warn = "" if is_consistent else "⚠️"
        v_display = f"{v_warn} {v_sum}"
        a_display = f"{a_sum}"
        
        print(f"| {'':<3} | {'Datos':<30} | {v_display:<{COL_WIDTH_VIDEO}} | {a_display:<{COL_WIDTH_AUDIO}} |")
        print("|" + "-"*95)

    print("="*95 + "\n")

    # 3. Decisión del Usuario
    if inconsistent_count > 0:
        log_message(f"⚠️ ADVERTENCIA: Se detectaron {inconsistent_count} archivos con especificaciones de video inconsistentes.", is_error=True)
        log_message("La concatenación con '-c copy' puede fallar o corromper el video.", is_error=True)
    else:
        log_message("✅ Validación de consistencia de video exitosa. Los archivos parecen compatibles.")
        
    while True:
        decision = input("¿Desea CONTINUAR con la concatenación de la lista mostrada? (S/N): ").strip().lower()
        if decision == 's':
            log_message("✅ Decisión del usuario: Continuar con la concatenación.", is_error=False)
            break
        elif decision == 'n':
            log_message("❌ Decisión del usuario: Cancelar la concatenación.", is_error=False)
            return
        else:
            print("Opción no válida. Ingrese 'S' para continuar o 'N' para cancelar.")

    # 4. Concatenación Final Rápida
    log_message("\n--- 4. Ejecutando Concatenación Rápida (-f concat -c copy) ---")
    
    # Crear un archivo de lista temporal seguro para FFmpeg
    temp_list_file = "temp_concat_list.txt"
    try:
        with open(temp_list_file, 'w') as f:
            for file_path in video_files_to_join:
                f.write(f"file '{file_path}'\n") 
    except IOError:
        log_message("❌ Error: No se pudo crear el archivo de lista temporal.", is_error=True)
        return

    # Comando de concatenación
    command_concat = [
        "ffmpeg", "-y", 
        "-f", "concat", 
        "-safe", "0", 
        "-i", temp_list_file, 
        "-c", "copy",
        "-map", "0", 
        output_file_name
    ]

    try:
        subprocess.run(command_concat, check=True)
        log_message(f"\n✨ Unión COMPLETADA. Archivo: {output_file_name}")
    except subprocess.CalledProcessError:
        log_message("❌ Falló el proceso de concatenación de FFmpeg.", is_error=True)
    finally:
        # Limpieza
        if os.path.exists(temp_list_file):
            os.remove(temp_list_file)

    # 5. Resumen Final
    print("\n================================================")
    print("        ✨ RESUMEN DE PROCESAMIENTO ✨")
    print("================================================")
    for msg in LOG_MESSAGES:
        print(msg)
    print("------------------------------------------------")
    print("Proceso de Unión finalizado. Volviendo al menú.")
# NOTA: Asegúrate de que los archivos listados en el archivo _union.txt
# (ej. "file 'video_corte01_MASTER.mp4'") existan en el mismo directorio que el script.

# =================================================================
# FUNCIÓN PRINCIPAL: MENÚ DE INICIO
# =================================================================
def main():
    while True:
        print("\n=================================================")
        print("         🛠️ SUITE MASTER DE POST-PRODUCCIÓN 🛠️")
        print("=================================================")
        print("Seleccione la función a ejecutar:")
        print("  1. ✂️ Normalización y Corte de Video/Audio")
        print("  2. 🔗 Unión de Segmentos Masterizados (Función no disponible)")
        print("  0. 🚪 Salir")
        print("-------------------------------------------------")
        
        choice = input("Ingrese su opción (0-2): ").strip()
        
        if choice == '1':
            normalizacion_y_corte()
        elif choice == '2':
            union_de_cortes()
        elif choice == '0':
            print("Saliendo de la suite. ¡Hasta pronto!")
            break
        else:
            print("Opción inválida. Intente de nuevo.")

if __name__ == "__main__":
    main()