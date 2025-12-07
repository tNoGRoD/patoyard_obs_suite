# =================================================================
#  Patoyard <> OBS
#  ---------------------------------------------------------------
#  Versión: 8.01
#  Fecha:   2025a12m03
#  Autor:   Rubén Pina con Gemini3PRO 
#  Cambios: Añadida Opción 3 (Adaptación Video Externo) con
#           detección de resolución coincidente.
# =================================================================

import subprocess
import os
import re
import datetime
import json
import time

# =================================================================
#  CONFIGURACIÓN Y LOG
# =================================================================

# - LOGGING GLOBAL -
LOG_MESSAGES = []
def log_message(message, is_error=False):
    """Captura mensajes para el resumen final e imprime."""
    prefix = "❌ ERROR: " if is_error else "✅ LOG: "
    LOG_MESSAGES.append(prefix + message)
    print(message)

# - CONFIGURACIÓN HARDCODEADA Y OBJETIVOS LUFS -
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
    # Índices de Streams
    "IDX_VIDEO_MP4": "0:v:0",
    "IDX_VOZ_MP4": "0:a:0",
    "IDX_MUSICA1_MKV": "0:a:1",
    "IDX_MUSICA2_MKV": "0:a:2",
}

# =================================================================
#  FUNCIONES COMPLEMENTARIAS (UTILITY)
# =================================================================

# FUNCIÓN. NORMALIZACIÓN LOUDNORM
def normalize_audio(input_file, output_file, target_i):
    """Normaliza audio en dos pasadas. Maneja el silencio total (-inf) con reemplazo."""
    log_message(f"  > 🔊 Normalizando {os.path.basename(input_file)} a {target_i} LUFS...")
    
    # P1: Medición
    command_p1 = [
        "ffmpeg", "-i", input_file,
        "-af", f"loudnorm=I={target_i}:TP={CONFIG['TARGET_TP']}:LRA=11:print_format=json",
        "-f", "null", "-"
    ]
    
    result = subprocess.run(command_p1, stderr=subprocess.PIPE, text=True, check=False)
    
    # --- Detección y Manejo de Silencio Total ---
    if result.returncode != 0 and ("measured_I" in result.stderr and ("-inf" in result.stderr or "Result too large" in result.stderr)):
        
        log_message(f"    ⚠️ DETECTADO SILENCIO TOTAL (-inf) en {os.path.basename(input_file)}. Creando archivo silencioso de reemplazo.", is_error=False)
        
        duration_cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", input_file]
        duration_output = subprocess.run(duration_cmd, capture_output=True, text=True, check=False).stdout.strip()
        
        try:
            duration_sec = float(duration_output)
        except ValueError:
            log_message(f"❌ Falló la obtención de la duración para el archivo silencioso.", is_error=True)
            return False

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
        
        return True

    # --- Manejo de Otros Errores de Medición ---
    if result.returncode != 0:
        log_message(f"❌ Falló la medición (P1) en {os.path.basename(input_file)}.", is_error=True)
        log_message(result.stderr, is_error=True)
        return False
        
    # --- P2: Aplicación ---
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
        "-c:a", "pcm_s16le", "-ar", CONFIG['A_SAMPLERATE'], 
        output_file
    ]

    log_message(f"    > Offset calculado: {offset} dB")
    
    if subprocess.run(command_p2, check=False).returncode != 0:
        log_message(f"❌ Falló la aplicación (P2) en {os.path.basename(input_file)}.", is_error=True)
        return False

    return True

# FUNCIÓN. OBTENER RESUMEN DE STREAMS
def obtener_resumen_streams(file_path):
    """
    Inspecciona un archivo y devuelve un DICCIONARIO con datos formateados y crudos.
    Retorna None en caso de error.
    Claves: 'v_str', 'a_str', 'width', 'height', 'fps', 'duration'
    """
    
    # 1. Video Probe
    video_command = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=codec_name,width,height,r_frame_rate,duration",
        "-of", "default=noprint_wrappers=1:nokey=1", file_path
    ]
    
    # 2. Audio Probe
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
        
        result_data = {
            "v_str": "N/A", "a_str": "N/A",
            "width": 0, "height": 0, "fps": 0.0, "duration": 0.0
        }

        # Procesar Video
        if len(video_specs) >= 3: 
            v_codec = video_specs[0]
            v_w = int(video_specs[1])
            v_h = int(video_specs[2])
            
            fps_str = video_specs[3] if len(video_specs) > 3 else "0/0"
            try:
                num, den = map(int, fps_str.split('/'))
                v_fps = num / den if den != 0 else 0
            except:
                v_fps = 0.0

            result_data['width'] = v_w
            result_data['height'] = v_h
            result_data['fps'] = v_fps
            result_data['v_str'] = f"{v_codec} ({v_w}x{v_h}, {v_fps:.2f} FPS)"
        
        # Procesar Audio
        if len(audio_specs) >= 3:
            a_codec, a_sr, a_br = audio_specs[0], audio_specs[1], audio_specs[2]
            a_bitrate_kbps = f"{int(a_br)/1000:.2f}" if a_br.isdigit() else 'N/A'
            result_data['a_str'] = f"{a_codec} ({a_sr} Hz, {a_bitrate_kbps} kb/s)"
        else:
            result_data['a_str'] = "Sin Audio / Desconocido"

        return result_data
        
    except subprocess.CalledProcessError:
        return None
    except Exception:
        return None

# FUNCIÓN. VALIDACIÓN DE CONCATENACIÓN
def validar_concatenacion(video_files):
    """
    Comprueba que el video de todos los archivos sea consistente con el primero.
    """
    if not video_files:
        return False, "La lista de videos está vacía."

    base_specs = None
    inconsistent_files = []
    
    for i, file_path in enumerate(video_files):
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
                inconsistent_files.append((file_path, current_specs))

        except subprocess.CalledProcessError as e:
            log_message(f"❌ Error al inspeccionar '{os.path.basename(file_path)}'.", is_error=True)
            log_message(f"Detalle del error: {e.stderr.strip()}", is_error=True)
            return False, "Fallo en la inspección de FFprobe."
        
    if inconsistent_files:
        return False, f"Se detectaron {len(inconsistent_files)} archivos con especificaciones de video inconsistentes."
    else:
        return True, None


# =================================================================
#  FUNCIONES PRINCIPALES DE LA SUITE
# =================================================================

# HERRAMIENTA 01: NORMALIZACIÓN Y CORTE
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
    union_list_path = os.path.join(temp_dir, f"{base_name}_union.txt") 
    
    os.makedirs(temp_dir, exist_ok=True)
    log_message(f"Carpeta temporal de trabajo: {temp_dir}")

    # --- CREACIÓN DEL ARCHIVO DE PLANTILLA (cortes.txt) ---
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
    # FASE 3: Normalización Global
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
    # FASE 4: Bucle de Cortes y Masterización
    # =================================================================
    processed_count = 0
    mastered_files = [] # ⚠️ Lista para generar el archivo de unión
    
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

        processed_count += 1
        segment_suffix = f"_corte{processed_count:02d}"
        
        # Rutas
        final_output_path = f"{base_name}{segment_suffix}_MASTER.{ext}" 
        mastered_files.append(final_output_path)
        
        temp_cut_video = os.path.join(temp_dir, f"{base_name}{segment_suffix}_video_cut_temp.{ext}")
        norm_voz = os.path.join(temp_dir, f"norm_voz_{processed_count}.wav")
        norm_mus1 = os.path.join(temp_dir, f"norm_mus1_{processed_count}.wav")
        norm_mus2 = os.path.join(temp_dir, f"norm_mus2_{processed_count}.wav")
        final_audio = os.path.join(temp_dir, f"audio_mix_{processed_count}.aac")
        temp_master_mux = os.path.join(temp_dir, f"{base_name}_corte{processed_count:02d}_muxing_temp.{ext}")
        
        log_message("  > ✂️ Cortando video y audio ya normalizado (Rápido)...")
        
        # Corte Video
        command_cut_video = [
            "ffmpeg", "-y", "-i", input_mp4, "-ss", time_start, "-to", time_end,
            "-c:v", CONFIG['V_CODEC'], "-b:v", CONFIG['V_BITRATE'], "-r", CONFIG['V_FPS'], 
            "-s", CONFIG['V_RES'], "-crf", CONFIG['V_CRF'], "-preset", CONFIG['V_PRESET'],
            "-pix_fmt", "yuv420p", "-vf", "scale='trunc(iw/2)*2:trunc(ih/2)*2'",
            "-map", CONFIG['IDX_VIDEO_MP4'], temp_cut_video 
        ]
        if subprocess.run(command_cut_video, check=False).returncode != 0: return
        
        # Corte Audio (Copy)
        command_cut_voz = ["ffmpeg", "-y", "-i", NORM_VOZ_FULL, "-ss", time_start, "-to", time_end, "-c", "copy", norm_voz]
        command_cut_mus1 = ["ffmpeg", "-y", "-i", NORM_MUS1_FULL, "-ss", time_start, "-to", time_end, "-c", "copy", norm_mus1]
        command_cut_mus2 = ["ffmpeg", "-y", "-i", NORM_MUS2_FULL, "-ss", time_start, "-to", time_end, "-c", "copy", norm_mus2]

        if subprocess.run(command_cut_voz, check=False).returncode != 0: return
        if subprocess.run(command_cut_mus1, check=False).returncode != 0: return
        if subprocess.run(command_cut_mus2, check=False).returncode != 0: return

        # Mezcla Audio
        log_message("  > 🎧 Mezclando y uniendo al video...")
        command_mix = [
            "ffmpeg", "-y", "-i", norm_voz, "-i", norm_mus1, "-i", norm_mus2,
            "-filter_complex", "[1:a][2:a]amix=inputs=2:normalize=0[musica_sum]; [0:a][musica_sum]amix=inputs=2:normalize=0",
            "-c:a", "aac", "-b:a", "192k", final_audio
        ]
        if subprocess.run(command_mix, check=False).returncode != 0: return

        # Muxing Final
        command_master = [
            "ffmpeg", "-y", "-i", temp_cut_video, "-i", final_audio, 
            "-c:v", "copy",
            "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1",
            temp_master_mux
        ]
        
        if subprocess.run(command_master, check=False).returncode != 0: return
        
        os.replace(temp_master_mux, final_output_path)
        log_message(f"  ✅ Segmento MASTER creado: {final_output_path}")
        
    # =================================================================
    # FASE 5: Resumen y Archivo de Unión
    # =================================================================
    
    # ⚠️ CREACIÓN AUTOMÁTICA DEL ARCHIVO DE UNIÓN ⚠️
    try:
        with open(union_list_path, 'w') as f:
            for file_path in mastered_files:
                f.write(f"file '{file_path}'\n")
        log_message(f"Archivo de unión '{os.path.basename(union_list_path)}' creado en {temp_dir}. ¡Agregue videos externos!", is_error=False)
    except IOError:
        log_message(f"❌ Error al crear el archivo de unión: {union_list_path}", is_error=True)

    print("\n\n================================================")
    print("        ✨ RESUMEN DE PROCESAMIENTO ✨")
    print("================================================")
    for msg in LOG_MESSAGES: print(msg)
    print("------------------------------------------------")
    print(f"✨ PROCESO MASTER COMPLETO: {processed_count} archivos procesados.")
    print("================================================")
    print(f"\n🚨 IMPORTANTE: La carpeta de archivos temporales\n    {temp_dir}\n    NO ha sido eliminada. Por favor, bórrela manualmente.")


# HERRAMIENTA 02: UNIÓN DE CORTES
def union_de_cortes():
    global LOG_MESSAGES
    LOG_MESSAGES = []

    print("\n=================================================")
    print(" 🔗 FUNCIÓN SELECCIONADA: UNIÓN DE SEGMENTOS")
    print("=================================================")

    base_name = input("Ingrese el nombre BASE del proyecto: ")
    suggested_temp_dir = f"{base_name}_master_temp"
    suggested_list_path = os.path.join(suggested_temp_dir, f"{base_name}_union.txt")
    
    list_file_name = None

    if os.path.exists(suggested_list_path):
        print(f"\nSe encontró el archivo de unión en el proyecto '{base_name}'.")
        choice = input(f"¿Desea usar el archivo '{os.path.basename(suggested_list_path)}' (S/N)? ").strip().lower()
        
        if choice == 's':
            list_file_name = suggested_list_path
            log_message(f"✅ Usando archivo de unión sugerido: {list_file_name}")
        else:
            list_file_name = input("Ingrese la RUTA/NOMBRE del archivo de unión alternativo: ")
    else:
        list_file_name = input("Ingrese la RUTA/NOMBRE del archivo de unión (ej: proyecto_union.txt): ")
    
    if not os.path.exists(list_file_name):
        log_message(f"❌ Error: Archivo de lista '{list_file_name}' no encontrado.", is_error=True)
        return

    output_file_name = f"{base_name}_UNION_MASTER.mp4"
    video_files_to_join = []
    
    # Lectura
    try:
        with open(list_file_name, 'r') as f:
            for line in f:
                match = re.search(r"file\s+'(.+?)'", line)
                if match:
                    path = match.group(1)
                    if os.path.exists(path):
                        video_files_to_join.append(path)
                    elif os.path.exists(os.path.join(os.path.dirname(list_file_name), path)):
                        video_files_to_join.append(os.path.join(os.path.dirname(list_file_name), path))
    except IOError:
        return

    if len(video_files_to_join) < 2:
        log_message("❌ La lista debe contener al menos dos archivos.", is_error=True)
        return

    # Validación
    log_message("\n--- 2. Validando Streams ---")
    summary_data = []
    inconsistent_count = 0
    base_v_str = None
    
    for i, file_path in enumerate(video_files_to_join):
        info = obtener_resumen_streams(file_path)
        if not info: continue
        
        # Extraemos el string formateado del nuevo diccionario
        v_summary = info['v_str']
        a_summary = info['a_str']
        
        current_v_clean = v_summary.split('(')[0].strip() if '(' in v_summary else v_summary
        if i == 0: base_v_str = current_v_clean
        
        is_consistent = (current_v_clean == base_v_str)
        if not is_consistent: inconsistent_count += 1
        
        summary_data.append((os.path.basename(file_path), v_summary, a_summary, is_consistent))

    # Tabla
    CW_V, CW_A, TW = 35, 25, 105
    print("\n" + "="*TW)
    print(f"| {'#':<3} | {'ARCHIVO':<40} | {'VIDEO':<{CW_V}} | {'AUDIO':<{CW_A}} |")
    print("|" + "-"*TW)
    for i, (name, v_s, a_s, cons) in enumerate(summary_data):
        print(f"| {i+1:<3} | {name:<40} | {'':<{CW_V}} | {'':<{CW_A}} |")
        warn = "" if cons else "⚠️"
        print(f"| {'':<3} | {'Datos':<40} | {warn} {v_s:<{CW_V-2}} | {a_s:<{CW_A}} |")
        print("|" + "-"*TW)
    print("="*TW + "\n")

    if inconsistent_count > 0:
        log_message(f"⚠️ ADVERTENCIA: {inconsistent_count} archivos inconsistentes.", is_error=True)
        if input("¿Continuar? (S/N): ").strip().lower() != 's': return

    # Concatenación
    log_message("\n--- Ejecutando Concatenación ---")
    temp_list = os.path.join(os.path.dirname(list_file_name) or '.', "temp_concat.txt")
    
    try:
        with open(temp_list, 'w') as f:
            for p in video_files_to_join: f.write(f"file '{p}'\n")
        
        subprocess.run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", temp_list, 
                        "-c", "copy", output_file_name], check=True)
        log_message(f"✅ UNIÓN COMPLETADA: {output_file_name}")
    except:
        log_message("❌ Falló la concatenación.", True)
    finally:
        if os.path.exists(temp_list): os.remove(temp_list)

    print("\n================================================")
    for msg in LOG_MESSAGES: print(msg)
    print("================================================")


# HERRAMIENTA 03: ADAPTACIÓN DE VIDEO EXTERNO
def adaptar_video_externo():
    global LOG_MESSAGES
    LOG_MESSAGES = []
    
    print("\n=================================================")
    print(" 🛠️ FUNCIÓN SELECCIONADA: ADAPTAR VIDEO EXTERNO")
    print("=================================================")
    print(f"Objetivo: {CONFIG['V_RES']} {CONFIG['V_FPS']}fps | Audio: {CONFIG['A_SAMPLERATE']}Hz")
    
    input_file = input("Ruta/Nombre del archivo de video: ").strip()
    if not os.path.exists(input_file):
        print("❌ Archivo no encontrado.")
        return

    # 1. Análisis usando la función refactorizada
    info = obtener_resumen_streams(input_file)
    if not info:
        print("❌ No se pudieron leer los metadatos.")
        return
        
    w_in, h_in = info['width'], info['height']
    # Parseamos la resolución objetivo del CONFIG (1280x720)
    try:
        target_w, target_h = map(int, CONFIG['V_RES'].split('x'))
    except:
        target_w, target_h = 1280, 720
    
    print(f"\nOrigen: {w_in}x{h_in} | Destino: {target_w}x{target_h}")
    
    # 2. Cálculos de Geometría
    vf_filter = [] # Lista de filtros
    geo_tag = "NATIVE"

    # COMPROBACIÓN: Si la resolución coincide exactamente, omitimos geometría
    if w_in == target_w and h_in == target_h:
        print("\n✅ La resolución coincide con el objetivo. No se aplicará recorte ni relleno.")
        geo_tag = "DIRECT"
    else:
        aspect_in = w_in / h_in if h_in else 0
        aspect_target = target_w / target_h
        
        # Calcular píxeles perdidos/rellenados para informar
        msg_crop = ""
        if aspect_in < aspect_target: # Ej: 4:3 en 16:9
            new_h_crop = int(target_w / aspect_in) if aspect_in else 0
            pixels_lost = new_h_crop - target_h
            msg_crop = f"Perderás ~{pixels_lost}px de altura (arriba/abajo)."
        else: 
            new_w_crop = int(target_h * aspect_in)
            pixels_lost = new_w_crop - target_w
            msg_crop = f"Perderás ~{pixels_lost}px de ancho (lados)."

        print("\nOpciones de Geometría:")
        print("  1. AJUSTAR (FIT): Añadir bandas negras. No se pierde imagen.")
        print(f"  2. RECORTAR (FILL): Llenar pantalla. {msg_crop}")
        
        geo_choice = input("Seleccione geometría (1/2): ").strip()
        
        if geo_choice == '2': # Crop
            vf_filter.append(f"scale='max({target_w},iw*{target_h}/ih):max({target_h},ih*{target_w}/iw)'")
            vf_filter.append(f"crop={target_w}:{target_h}")
            geo_tag = "CROP"
        else: # Fit (Default)
            vf_filter.append(f"scale='min({target_w},iw*{target_h}/ih):min({target_h},ih*{target_w}/iw)'")
            vf_filter.append(f"pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2")
            geo_tag = "FIT"

    # 3. Audio
    print("\nOpciones de Audio (Normalización):")
    print(f"  1. VOZ ({CONFIG['TARGET_VOZ_LUFS']} LUFS)")
    print(f"  2. MÚSICA ({CONFIG['TARGET_MUSICA_LUFS']} LUFS)")
    print("  3. SIN PROCESAR (Solo convertir a AAC/48k)")
    
    aud_choice = input("Seleccione tipo audio (1-3): ").strip()
    
    base_fn = os.path.splitext(os.path.basename(input_file))[0]
    temp_dir = f"temp_adapt_{base_fn}"
    os.makedirs(temp_dir, exist_ok=True)
    
    temp_wav = os.path.join(temp_dir, "temp_audio.wav")
    temp_norm_wav = os.path.join(temp_dir, "temp_norm.wav")
    final_output = f"{base_fn}_ADAPTADO_{geo_tag}.mp4"

    # Extracción WAV
    log_message("Procesando Audio...")
    subprocess.run(["ffmpeg", "-y", "-i", input_file, "-vn", "-c:a", "pcm_s16le", temp_wav], 
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    
    audio_source = temp_wav
    
    if aud_choice == '1':
        if normalize_audio(temp_wav, temp_norm_wav, CONFIG['TARGET_VOZ_LUFS']):
            audio_source = temp_norm_wav
    elif aud_choice == '2':
        if normalize_audio(temp_wav, temp_norm_wav, CONFIG['TARGET_MUSICA_LUFS']):
            audio_source = temp_norm_wav
    
    # 4. Procesamiento Final
    log_message("Recodificando Video y Uniendo...")
    
    cmd_final = [
        "ffmpeg", "-y",
        "-i", input_file,
        "-i", audio_source,
        "-map", "0:v:0",
        "-map", "1:a:0",
        # Config Video
        "-c:v", CONFIG['V_CODEC'], "-b:v", CONFIG['V_BITRATE'], "-r", CONFIG['V_FPS'],
        "-s", CONFIG['V_RES'], "-crf", CONFIG['V_CRF'], "-preset", CONFIG['V_PRESET'],
        "-pix_fmt", "yuv420p"
    ]
    
    # Añadir filtros si existen
    if vf_filter:
        cmd_final.extend(["-vf", ",".join(vf_filter)])
        
    cmd_final.extend([
        # Config Audio
        "-c:a", CONFIG['A_CODEC'], "-b:a", CONFIG['A_BITRATE'], 
        "-ar", CONFIG['A_SAMPLERATE'], 
        final_output
    ])
    
    try:
        subprocess.run(cmd_final, check=True)
        log_message(f"✅ VIDEO ADAPTADO CREADO: {final_output}")
    except subprocess.CalledProcessError:
        log_message("❌ Error en la recodificación final.", True)
    finally:
        # Limpieza simple
        if os.path.exists(temp_dir):
            for f in os.listdir(temp_dir): os.remove(os.path.join(temp_dir, f))
            os.rmdir(temp_dir)


# =================================================================
#  MENÚ PRINCIPAL
# =================================================================
def main():
    while True:
        print("\n=================================================")
        print("         🛠️ SUITE MASTER DE POST-PRODUCCIÓN 🛠️")
        print("=================================================")
        print("Seleccione la función a ejecutar:")
        print("  1. ✂️ Normalización y Corte de Video/Audio")
        print("  2. 🔗 Unión de Segmentos Masterizados")
        print("  3. 🛠️ Adaptar Video Externo (Fit/Fill + Norm)")
        print("  0. 🚪 Salir")
        print("-------------------------------------------------")
        
        choice = input("Ingrese su opción (0-3): ").strip()
        
        if choice == '1': normalizacion_y_corte()
        elif choice == '2': union_de_cortes()
        elif choice == '3': adaptar_video_externo()
        elif choice == '0':
            print("Saliendo de la suite. ¡Hasta pronto!")
            break
        else:
            print("Opción inválida. Intente de nuevo.")

if __name__ == "__main__":
    main()