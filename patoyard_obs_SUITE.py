"""
Patoyard OBS Suite - Herramientas de procesamiento de video y audio.

Este módulo provee una suite de herramientas para normalización, corte,
unión y adaptación de videos utilizando FFmpeg. Incluye funcionalidades
para censura/enmascarado, normalización de loudness (LUFS) y gestión
de cortes.
"""

import subprocess
import os
import re
import datetime
import json
import time
import shutil
import logging
import sys

VERSION = "8.10"
FECHA = "2025a12m26"
AUTOR = "Rubén Pina con Google Antigravity"

# =============================================================================
#  Patoyard <> OBS
#  ---------------------------------------------------------------------------
#  Cambios:
#  - v8.10: Nuevo Cronómetro de ejecución para cada herramienta.
#  - v8.09: Mejora de UX: Avisos sobre uso de máscaras y detalle de filtro aplicado.
#  - v8.08: Nuevo método de censura "Acuarela" (Filtro Median).
#           Configurable via CENSURA_METHOD ('blur' o 'median').
#  - v8.07: Soporte para censura/máscara de video (Step 1).
#           Configuración centralizada para intensidad de Blur (V_BLUR_SIGMA).
#  - v8.06: Mejora de UX en persistencia de nombre de archivo.
#           Paso 1 sugiere último nombre como default.
#           Paso 3 actualiza contexto automáticamente.
#  - v8.05: Corrección crítica en normalización (infinito).
#           Soporte para flag '-debug' (preserva temporales).
#  - v8.04: Cambio automático al directorio PADRE para ejecución.
#  - v8.03: Corrección crítica en ruta de lista de unión (fuera de temp).
#  - v8.02: Limpieza automática de archivos temporales (shutil).
#           Implementación de módulo standard logging.
#           Modularización de funciones monolíticas.
#           Manejo de excepciones más robusto (try/finally).
#           Eliminación de variables globales de estado.
# =============================================================================


# =============================================================================
#  CONFIGURACIÓN Y LOG
# =============================================================================

# Configuración de Logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%H:%M:%S',
    handlers=[
        logging.StreamHandler()
    ]
)
logger = logging.getLogger("PatoyardSuite")

# Configuración (Hardcodeada)
CONFIG = {
    # Video
    "V_CODEC": "libx264",
    "V_BITRATE": "3000k",
    "V_RES": "1280x720",
    "V_FPS": "30",
    "V_CRF": "23",
    "V_PRESET": "medium",
    # Censura
    "CENSURA_METHOD": "median", # Opciones: 'blur', 'median' (acuarela)
    "V_BLUR_SIGMA": "33",
    "V_MEDIAN_RADIUS": "20",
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


# =============================================================================
#  ESTADO DE SESIÓN
# =============================================================================
SESSION_CONTEXT = {
    "last_base_name": None
}


# =============================================================================
#  WRAPPER FFmpeg Y UTILIDADES
# =============================================================================

def run_ffmpeg(command, check=True, capture=False):
    """
    Wrapper para subprocess.run que maneja errores y logs de forma centralizada.
    """
    try:
        if capture:
            return subprocess.run(command, capture_output=True, text=True, check=check)
        else:
            return subprocess.run(command, check=check)
    except subprocess.CalledProcessError as e:
        logger.error("❌ Error ejecutando comando: %s...", ' '.join(command[:5]))
        if capture and e.stderr:
            logger.error("Detalle: %s", e.stderr.strip())
        raise

def obtener_resumen_streams(file_path):
    """Obtiene metadatos básicos de video/audio."""
    try:
        cmd_v = ["ffprobe", "-v", "error", "-select_streams", "v:0",
                 "-show_entries", "stream=codec_name,width,height,r_frame_rate,duration",
                 "-of", "default=noprint_wrappers=1:nokey=1", file_path]
        cmd_a = ["ffprobe", "-v", "error", "-select_streams", "a:0",
                 "-show_entries", "stream=codec_name,sample_rate,bit_rate",
                 "-of", "default=noprint_wrappers=1:nokey=1", file_path]

        res_v = run_ffmpeg(cmd_v, capture=True)
        res_a = run_ffmpeg(cmd_a, capture=True)

        v_lines = res_v.stdout.strip().split('\n')
        a_lines = res_a.stdout.strip().split('\n')

        data = {"v_str": "N/A", "a_str": "N/A", "width": 0, "height": 0, "fps": 0.0}

        if len(v_lines) >= 3:
            v_w, v_h = int(v_lines[1]), int(v_lines[2])
            fps = 0.0
            try:
                n, d = map(int, v_lines[3].split('/'))
                fps = n/d if d else 0
            except (ValueError, IndexError):
                pass
            data.update({"width": v_w, "height": v_h, "fps": fps, "v_codec": v_lines[0],
                         "v_str": f"{v_lines[0]} ({v_w}x{v_h}, {fps:.2f}fps)"})

        if len(a_lines) >= 2: # At least codec and sample_rate
            a_codec = a_lines[0]
            a_sr = a_lines[1]
            data["a_str"] = f"{a_codec} ({a_sr}Hz)"

        return data
    except (subprocess.CalledProcessError, ValueError, IndexError) as e:
        logger.warning("No se pudieron leer metadatos de %s: %s", os.path.basename(file_path), e)
        return None

# =============================================================================
#  NORMALIZACIÓN DE AUDIO
# =============================================================================

def normalize_audio(input_file, output_file, target_i):
    """
    Normaliza audio usando loudnorm (2 pasadas).
    Maneja excepciones y silencios infinitos.
    """
    logger.info("🔊 Normalizando %s a %s LUFS...", os.path.basename(input_file), target_i)

    # Pasada 1: Análisis
    cmd_p1 = [
        "ffmpeg", "-i", input_file,
        "-af", f"loudnorm=I={target_i}:TP={CONFIG['TARGET_TP']}:LRA=11:print_format=json",
        "-f", "null", "-"
    ]

    # Usamos subprocess directamente para capturar stderr sin lanzar error inmediato
    res = subprocess.run(cmd_p1, stderr=subprocess.PIPE, text=True, check=False)

    # Manejo de Silencio Total
    if res.returncode != 0 and ("-inf" in res.stderr or "Result too large" in res.stderr):
        logger.warning(
            "⚠️ Silencio total detectado en %s. Generando reemplazo silencioso.",
            os.path.basename(input_file)
        )
        return _generar_silencio(input_file, output_file)

    if res.returncode != 0:
        logger.error("❌ Error en análisis loudnorm de %s", input_file)
        return False

    try:
        stats = json.loads(re.search(r"\{.*?\}", res.stderr, re.DOTALL).group(0))

        # Detección de Silencio/Infinito (Correción v8.05)
        input_i = stats.get('input_i')
        offset = stats.get('target_offset')
        is_inf = False

        # Comprobar si hay valores infinitos
        for val in [input_i, offset]:
            if str(val).lower().strip().replace('"', '') in ['-inf', 'inf', 'nan']:
                is_inf = True
                break

        if is_inf:
            logger.warning("⚠️  SILENCIO ABSOLUTO DETECTADO: %s", os.path.basename(input_file))
            print(f"\n[ATENCIÓN] La pista '{os.path.basename(input_file)}' "
                  "no tiene audio detectado (Silencio/Infinito).")
            print("Se generará una pista de silencio sintético para evitar errores.")
            input(">>> Presione [ENTER] para confirmar y continuar...")
            return _generar_silencio(input_file, output_file)

        logger.info("   > Offset calculado: %s dB", offset)

        cmd_p2 = [
            "ffmpeg", "-y", "-i", input_file,
            "-af", (
                f"loudnorm=I={target_i}:TP={CONFIG['TARGET_TP']}:LRA=11:"
                f"measured_I={stats.get('input_i')}:measured_TP={stats.get('input_tp')}:"
                f"measured_LRA={stats.get('input_lra')}:"
                f"measured_thresh={stats.get('input_thresh')}:"
                f"offset={offset}:linear=true"
            ),
            "-c:a", "pcm_s16le", "-ar", CONFIG['A_SAMPLERATE'], output_file
        ]
        run_ffmpeg(cmd_p2)
        return True
    except (subprocess.CalledProcessError, AttributeError, ValueError) as e:
        logger.error("❌ Error aplicando normalización: %s", e)
        return False

def _generar_silencio(ref_file, out_file):
    try:
        cmd_dur = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", ref_file
        ]
        dur_str = run_ffmpeg(cmd_dur, capture=True).stdout.strip()
        run_ffmpeg([
            "ffmpeg", "-y", "-f", "lavfi",
            "-i", f"anullsrc=channel_layout=stereo:sample_rate={CONFIG['A_SAMPLERATE']}",
            "-t", dur_str, "-c:a", "pcm_s16le", "-ar", CONFIG['A_SAMPLERATE'], out_file
        ])
        return True
    except Exception:
        return False

# =============================================================================
#  UTILIDADES EXTRA
# =============================================================================

class Cronometro:
    def __init__(self, nombre):
        self.nombre = nombre
        self.inicio = 0

    def __enter__(self):
        self.inicio = time.time()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type is None: # Solo mostrar si terminó bien
            fin = time.time()
            total = fin - self.inicio
            mins, segs = divmod(int(total), 60)
            logger.info("⏱️  [%s] Completado en %02d:%02d", self.nombre, mins, segs)

def _hhmmss_a_segundos(hhmmss_str):
    """Convierte cadena HHMMSS o HH:MM:SS a segundos (float)."""
    # Eliminar posibles separadores si vienen sucios (aunque regex filtra, seguridad)
    clean = hhmmss_str.replace(':', '')
    if len(clean) != 6:
        return 0.0
    h = int(clean[0:2])
    m = int(clean[2:4])
    s = int(clean[4:6])
    return h * 3600 + m * 60 + s

def _buscar_mascaras(base_name):
    """
    Busca archivos de máscara asociados al base_name.
    Retorna: (modo, lista_mascaras)
    modo: 'none', 'static', 'dynamic'
    lista_mascaras: [(tiempo_seg, ruta_archivo), ...] ordenado por tiempo.
                    Para 'static', tiempo es 0.
    """
    # 1. Caso Estático (Legacy)
    static_mask = f"{base_name}_mascara.png"
    if os.path.exists(static_mask):
        return 'static', [(0.0, static_mask)]

    # 2. Caso Dinámico
    # Buscar patrones: [base]_mascara[diff].png
    # donde diff puede ser 6 digitos o "fin"
    cwd = os.getcwd()
    candidates = []
    
    # Listar archivos que empiecen por base_name + "_mascara"
    prefix = f"{base_name}_mascara"
    for f in os.listdir(cwd):
        if f.startswith(prefix) and f.endswith(".png"):
            # Extraer sufijo
            suffix = f[len(prefix):-4] # remover prefix y .png
            
            # Verificar formato
            if suffix == "fin":
                # Usamos un valor muy alto para ordenar al final
                candidates.append((float('inf'), os.path.abspath(f)))
            elif re.match(r"^\d{6}$", suffix):
                t = _hhmmss_a_segundos(suffix)
                candidates.append((float(t), os.path.abspath(f)))
    
    if candidates:
        # Ordenar por tiempo
        candidates.sort(key=lambda x: x[0])
        return 'dynamic', candidates

    return 'none', []

# =============================================================================
#  LÓGICA PRINCIPAL: NORMALIZACIÓN Y CORTE
# =============================================================================

def _setup_workspace(base_name):
    temp_dir = f"{base_name}_master_temp"
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir)
    os.makedirs(temp_dir)
    return temp_dir

def _crear_plantilla(base_name):
    path = f"{base_name}_cortes.txt"
    if os.path.exists(path):
        logger.info("Usando plantilla existente: %s", path)
        return path

    with open(path, 'w') as f:
        f.write("v\n00:00:00\nx\n00:00:00\nv\n")
    return path

def _parsear_cortes(cortes_file):
    tipos, tiempos = [], []
    with open(cortes_file, 'r') as f:
        for i, line in enumerate(f, 1):
            l = line.strip()
            if not l: continue # Saltar líneas vacías
            if l.startswith("#"): continue # Permitir comentarios

            if l in ('v', 'x'): 
                tipos.append(l)
            elif re.match(r"^\d{2}:\d{2}:\d{2}$", l): 
                tiempos.append(l)
            else:
                raise ValueError(f"Error en línea {i} de '{os.path.basename(cortes_file)}':\n"
                                 f"   '{l}' no es válido.\n"
                                 f"   Se espera 'v', 'x' o marca de tiempo 'HH:MM:SS'.")

    # Validación extra: la estructura debe ser Tipo, Tiempo, Tipo, Tiempo... Tipo.
    if len(tipos) != len(tiempos) + 1:
        raise ValueError("Estructura de cortes inválida.\n"
                         f"   Se detectaron {len(tipos)} segmentos ('v'/'x') y {len(tiempos)} cortes de tiempo.\n"
                         "   La regla es: Tipos = Tiempos + 1 (ej: v, t1, x, t2, v)")
    return tipos, tiempos

def tool_normalizacion_corte():
    print(f"\n=== ✂️ NORMALIZACIÓN Y CORTE (v{VERSION}) ===")
    print("💡 TIP: Para censurar zonas, coloque un archivo '[nombre]_mascara.png' (Blanco=Censura)")

    with Cronometro("Normalización y Corte"):
        # Contexto previo como default
        last_base = SESSION_CONTEXT.get("last_base_name")
        prompt = "Nombre BASE del archivo (sin extensión)"
        if last_base:
            prompt += f" [{last_base}]"
        prompt += ": "

        base_name = input(prompt).strip()

        # Si el usuario da Enter vacío y hay contexto, usar contexto
        if not base_name and last_base:
            base_name = last_base
            print(f"   -> Usando: {base_name}")

        if base_name:
            SESSION_CONTEXT["last_base_name"] = base_name

        mp4_in = f"{base_name}.mp4"
        mkv_in = f"{base_name}.mkv"

        if not os.path.exists(mp4_in) or not os.path.exists(mkv_in):
            logger.error("❌ Faltan archivos fuente (.mp4 o .mkv).")
            return

        # 1. SETUP
        temp_dir = _setup_workspace(base_name)
        logger.info("Carpeta de trabajo creada: %s", temp_dir)

        try:
            # 2. DEFINICIÓN DE CORTES
            cortes_path = _crear_plantilla(base_name)
            print(f"\n📝 Plantilla gestionada en: {cortes_path}")
            print(f"   -> Edite el archivo '{os.path.basename(cortes_path)}' con los tiempos.")
            input("   -> Presione [ENTER] cuando haya guardado los cambios...")

            seg_types, cuts = _parsear_cortes(cortes_path)

            # Calcular final
            dur_out = run_ffmpeg(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                  "-of", "default=noprint_wrappers=1:nokey=1", mp4_in], capture=True).stdout.strip()
            final_time = str(datetime.timedelta(seconds=round(float(dur_out))))
            puntos = ["00:00:00"] + cuts + [final_time]

            # 3. EXTRACCIÓN Y NORMALIZACIÓN GLOBAL (Optimización)
            logger.info("--- Fase 1: Normalización Global ---")
            stems = {
                'voz': (CONFIG['IDX_VOZ_MP4'], mp4_in, CONFIG['TARGET_VOZ_LUFS']),
                'm1':  (CONFIG['IDX_MUSICA1_MKV'], mkv_in, CONFIG['TARGET_MUSICA_LUFS']),
                'm2':  (CONFIG['IDX_MUSICA2_MKV'], mkv_in, CONFIG['TARGET_MUSICA_LUFS'])
            }

            norm_paths = {}

            for key, (idx, src, lufs) in stems.items():
                raw_path = os.path.join(temp_dir, f"raw_{key}.wav")
                norm_path = os.path.join(temp_dir, f"norm_{key}.wav")

                # Extraer
                run_ffmpeg(["ffmpeg", "-y", "-i", src, "-map", idx, "-c:a", "pcm_s16le", raw_path])
                # Normalizar
                if normalize_audio(raw_path, norm_path, lufs):
                    norm_paths[key] = norm_path
                else:
                    raise Exception(f"Fallo normalización track {key}")

            # 4. BUCLE DE PROCESAMIENTO
            logger.info("--- Fase 2: Masterización de Segmentos ---")
            master_files = []
            count = 0

            for i, tipo in enumerate(seg_types):
                t_start, t_end = puntos[i], puntos[i+1]

                if tipo == 'x':
                    logger.info("⏩ Saltando segmento %s (%s-%s)", i+1, t_start, t_end)
                    continue

                count += 1
                logger.info("🎬 Procesando Clip %s (%s-%s)", count, t_start, t_end)

                # Rutas temporales segmento
                s_out = f"{base_name}_corte{count:02d}_MASTER.mp4"
                s_vid = os.path.join(temp_dir, f"vid_{count}.mp4")
                s_aud = os.path.join(temp_dir, f"mix_{count}.aac")

                # A. Cortar Video (Re-encode para quemar frames exactos)
                mask_mode, masks_found = _buscar_mascaras(base_name)
                
                # Prepara input de máscara
                mask_input = None
                
                if mask_mode == 'static':
                    mask_input = masks_found[0][1] # Ruta archivo
                    
                elif mask_mode == 'dynamic':
                    # Generar white.png si no existe
                    white_png = os.path.join(temp_dir, "white_transition.png")
                    if not os.path.exists(white_png):
                        run_ffmpeg([
                            "ffmpeg", "-y", "-f", "lavfi", "-i", "color=white:s=640x360",
                            "-frames:v", "1", white_png
                        ], check=False)
                    
                    # Generar playlist ffconcat
                    concat_file = os.path.join(temp_dir, f"masks_playlist_{count}.txt")
                    with open(concat_file, 'w', encoding='utf-8') as f:
                        f.write("ffconcat version 1.0\n")
                        
                        current_t = 0.0
                        
                        for i, (m_time, m_path) in enumerate(masks_found):
                            # m_time es el momento donde TERMINA la máscara
                            # Transición: empieza en m_time - 0.25
                            # Duración máscara: (m_time - 0.25) - current_t
                            
                            is_last = (m_time == float('inf'))
                            
                            if is_last:
                                # Caso fin: dura "para siempre" (hasta fin de video)
                                f.write(f"file '{m_path}'\n")
                                # No ponemos duration para la última, o ponemos algo muy largo
                                f.write("duration 999999.0\n")
                                break
                            
                            start_trans = max(0.0, m_time - 0.25)
                            dur_mask = max(0.0, start_trans - current_t)
                            
                            if dur_mask > 0:
                                f.write(f"file '{m_path}'\n")
                                f.write(f"duration {dur_mask:.4f}\n")
                            
                            # Transición Blanca (1.0s)
                            f.write(f"file '{white_png}'\n")
                            f.write("duration 1.0\n")
                            
                            current_t = start_trans + 1.0

                    mask_input = concat_file

                has_mask = (mask_input is not None)

                cmd_vid = ["ffmpeg", "-y", "-i", mp4_in]

                if has_mask:
                    if mask_mode == 'dynamic':
                        cmd_vid.extend(["-f", "concat", "-safe", "0", "-i", mask_input])
                    else:
                        cmd_vid.extend(["-i", mask_input])
                        
                    method = CONFIG['CENSURA_METHOD']
                    param = CONFIG['V_MEDIAN_RADIUS'] if method == 'median' else CONFIG['V_BLUR_SIGMA']
                    
                    m_info = "Dinámica" if mask_mode == 'dynamic' else os.path.basename(mask_input)
                    logger.info("   🎭 Aplicando máscara (%s): %s | Filtro: %s (%s)", 
                               mask_mode, m_info, method.upper(), param)


                cmd_vid.extend(["-ss", t_start, "-to", t_end])

                # Parametros de video comunes
                cmd_vid.extend([
                    "-c:v", CONFIG['V_CODEC'], "-b:v", CONFIG['V_BITRATE'], "-r", CONFIG['V_FPS'],
                    "-s", CONFIG['V_RES'], "-crf", CONFIG['V_CRF'], "-preset", CONFIG['V_PRESET'],
                    "-pix_fmt", "yuv420p"
                ])

                # Filtro
                if has_mask:
                    # Lógica Compleja: Escalar ambos -> Blur -> Enmascarar -> Overlay
                    # Nota: Usamos scale=... en ambos para asegurar que coincidan antes del overlay
                    # aunque '-s' ya fuerza la salida, esto es para el procesamiento interno.
                    # v8.11: Usamos scale2ref para asegurar que la máscara (input 1) coincida con video (input 0)
                    vf_scale = "scale='trunc(iw/2)*2:trunc(ih/2)*2'"
                    f_complex = (
                        f"[1:v][0:v]scale2ref[mask_scaled][base_ref];"
                        f"[base_ref]{vf_scale}[base];"
                        f"[mask_scaled]{vf_scale},format=gray[mask];"
                    )

                    # Selección de efecto
                    effect_filter = ""
                    if CONFIG['CENSURA_METHOD'] == 'median':
                        effect_filter = f"median=radius={CONFIG['V_MEDIAN_RADIUS']}"
                    else:
                        effect_filter = f"gblur=sigma={CONFIG['V_BLUR_SIGMA']}"

                    f_complex += (
                        f"[base]{effect_filter}[filtered];"
                        f"[filtered][mask]alphamerge[cutout];"
                        f"[base][cutout]overlay"
                    )
                    cmd_vid.extend(["-filter_complex", f_complex])
                    # Mapeamos explícitamente la salida del filtro?
                    # FFmpeg suele mapear la primera salida de video libre, que es el overlay.
                else:
                    vf_scale = "scale='trunc(iw/2)*2:trunc(ih/2)*2'"
                    cmd_vid.extend(["-vf", vf_scale, "-map", CONFIG['IDX_VIDEO_MP4']])

                cmd_vid.append(s_vid)
                run_ffmpeg(cmd_vid)

                # VALIDACIÓN VIDEO
                if not os.path.exists(s_vid) or os.path.getsize(s_vid) < 1000:
                    raise Exception(f"❌ Error crítico: No se generó video válido para clip {count} ({s_vid})")


                # B. Cortar y Mezclar Audio
                # Cortamos los .wav normalizados (copy es frame-perfect en wav pcm)
                ins_mix = []
                for k in ['voz', 'm1', 'm2']:
                    s_wav = os.path.join(temp_dir, f"cut_{count}_{k}.wav")
                    run_ffmpeg(["ffmpeg", "-y", "-i", norm_paths[k], "-ss", t_start, "-to", t_end, "-c", "copy", s_wav])
                    ins_mix.extend(["-i", s_wav])

                # Mezcla final
                run_ffmpeg(["ffmpeg", "-y"] + ins_mix + [
                    "-filter_complex", "[1:a][2:a]amix=inputs=2:normalize=0[mus];[0:a][mus]amix=inputs=2:normalize=0",
                    "-c:a", "aac", "-b:a", "192k", s_aud
                ])

                # VALIDACIÓN AUDIO
                if not os.path.exists(s_aud) or os.path.getsize(s_aud) < 1000:
                    raise Exception(f"❌ Error crítico: No se generó audio válido para clip {count} ({s_aud})")


            # C. Muxing
            run_ffmpeg([
                "ffmpeg", "-y", "-i", s_vid, "-i", s_aud,
                "-c", "copy", "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1",
                s_out
            ])
            
            # VALIDACIÓN FINAL
            if not os.path.exists(s_out) or os.path.getsize(s_out) < 1000:
                raise Exception(f"❌ Error crítico: Falló muxing del clip {count} ({s_out})")


            master_files.append(s_out)

            # 5. GENERAR LISTA DE UNIÓN
            # CORRECCIÓN V8.03: La lista se crea en la raíz, no en temp_dir
            union_file = f"{base_name}_union.txt"
            with open(union_file, 'w', encoding='utf-8') as f:
                for mf in master_files:
                    f.write(f"file '{mf}'\n")

            if not master_files:
                logger.warning("⚠️ No se generaron cortes finales (Lista vacía).")
            elif len(master_files) != count:
                logger.warning("⚠️ Mismatch: Se procesaron %s cortes pero solo hay %s archivos finales.", 
                             count, len(master_files))

            logger.info("✅ FINALIZADO. Archivos Master creados: %d", len(master_files))
            logger.info("📄 Lista de unión generada: %s", union_file)

        except Exception as e:
            logger.error("❌ ERROR CRÍTICO: %s", e)
            import traceback
            traceback.print_exc()

        finally:
            # 6. LIMPIEZA AUTOMÁTICA
            if "-debug" in sys.argv:
                logger.info("🐛 MODO DEBUG: Preservando directorio temporal %s", temp_dir)
            elif os.path.exists(temp_dir):
                logger.info("🧹 Limpiando directorio temporal: %s", temp_dir)
                try:
                    shutil.rmtree(temp_dir)
                except Exception as e:
                    logger.error("No se pudo borrar temp_dir: %s", e)

# ==============================================================================
#  OTRAS HERRAMIENTAS
# ==============================================================================

def tool_union_cortes():
    print("\n=== 🔗 UNIÓN DE CORTES ===")

    with Cronometro("Unión de Cortes"):
        list_file = ""
        last_base = SESSION_CONTEXT.get("last_base_name")

        if last_base:
            default_file = f"{last_base}_union.txt"
            print(f"Contexto previo detectado: '{last_base}'")
            resp = input(f"¿Usar lista '{default_file}'? [S/n]: ").strip().lower()
            if resp in ('', 's', 'si', 'y'):
                list_file = default_file
                print(f"   -> Usando: {list_file}")

        if not list_file:
            list_file = input("Archivo de lista (.txt): ").strip()
        if not os.path.exists(list_file):
            logger.error("Archivo no encontrado")
            return

        out_name = list_file.replace(".txt", "_FINAL.mp4")

        try:
            run_ffmpeg(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", list_file, "-c", "copy", out_name])
            logger.info("✅ Video Final Generado: %s", out_name)
        except Exception as e:
            logger.error("Fallo en unión: %s", e)

def tool_adaptar_externo():
    print("\n=== 🛠️ ADAPTAR VIDEO EXTERNO ===")
    with Cronometro("Adaptar Video"):
        f_in = input("Archivo de video: ").strip()
        if not os.path.exists(f_in): return

        info = obtener_resumen_streams(f_in)
        if not info: return

        w, h = info['width'], info['height']
        target_w, target_h = map(int, CONFIG['V_RES'].split('x'))

        logger.info("Origen: %sx%s -> Objetivo: %s", w, h, CONFIG['V_RES'])
        logger.info("Audio detectado: %s", info.get('a_str', 'N/A'))

        # Auto-detect fit if resolution matches
        compatible_video = False

        # Tolerancia FPS
        target_fps = float(CONFIG['V_FPS'])
        src_fps = info.get('fps', 0.0)
        fps_ok = abs(src_fps - target_fps) < 0.1

        # Codec 'h264' usually appears as 'h264' in ffprobe
        codec_ok = 'h264' in info.get('v_codec', '').lower()

        if w == target_w and h == target_h:
            msg = f"✅ La resolución coincide ({CONFIG['V_RES']})."
            if fps_ok and codec_ok:
                msg += " FPS y Codec (h264) también coinciden."
                compatible_video = True
            else:
                msg += f" Pero FPS({src_fps:.2f}) o Codec({info.get('v_codec')}) difieren."

            print(msg)
            if compatible_video:
                print("🚀 SE COPIARÁ EL VIDEO SIN RECODIFICAR (Más rápido, misma calidad).")
            else:
                print("⚠️  Se recodificará para estandarizar (3000k, 30fps).")

            input(">>> Presione [ENTER] para confirmar y continuar...")
            op = '1'
        else:
            # Selección de geometría simple
            print("\n--- Audio Normalization ---")
            print(f"1. Voz ({CONFIG['TARGET_VOZ_LUFS']} LUFS) [Default]")
            print(f"2. Música ({CONFIG['TARGET_MUSICA_LUFS']} LUFS)")
            op_audio = input("Opción Audio (1/2): ").strip()
            target_lufs = CONFIG['TARGET_MUSICA_LUFS'] if op_audio == '2' else CONFIG['TARGET_VOZ_LUFS']

            print("\n--- Geometría ---")
            print("1. Fit (Bandas negras) [Default]")
            print("2. Fill (Recortar)")
            op = input("Opción Video (1/2): ").strip()

        vf = None
        c_v_args = []

        if compatible_video:
            c_v_args = ["-c:v", "copy"]
        else:
            c_v_args = [
                "-c:v", CONFIG['V_CODEC'], "-b:v", CONFIG['V_BITRATE'], "-r", CONFIG['V_FPS']
            ]
            if op == '2':
                vf = f"scale='max({target_w},iw*{target_h}/ih):max({target_h},ih*{target_w}/iw)',crop={target_w}:{target_h}"
            else:
                # Modo 1 (Fit) o default
                if w == target_w and h == target_h:
                    # Si coincide exacto, no escalamos ni ponemos padding (o padding 0)
                    # Pero para seguridad de formato de pixel/codec, podemos dejarlo pasar o usar null
                    # Usaremos escala simple para asegurar
                    vf = f"scale={target_w}:{target_h}"
                else:
                    vf = f"scale='min({target_w},iw*{target_h}/ih):min({target_h},ih*{target_w}/iw)',pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2"

        base_in = os.path.splitext(os.path.basename(f_in))[0]
        f_out = f"{base_in}_NORMALIZADO.mp4"

        try:
            # Si ya definimos target_lufs arriba (caso manual), lo usamos.
            # Si fue caso automático (compatible_video=True), por defecto usamos VOZ
            # o podríamos haber preguntado también.
            # Para ser consistentes: preguntemos siempre si no se ha definido.
            if 'target_lufs' not in locals():
                print("\n--- Audio Normalization (Auto-Mode) ---")
                print(f"1. Voz ({CONFIG['TARGET_VOZ_LUFS']} LUFS) [Default]")
                print(f"2. Música ({CONFIG['TARGET_MUSICA_LUFS']} LUFS)")
                # Usar input con timeout sería ideal pero complejo aquí, pausamos.
                op_audio = input("Opción Audio (1/2): ").strip()
                target_lufs = CONFIG['TARGET_MUSICA_LUFS'] if op_audio == '2' else CONFIG['TARGET_VOZ_LUFS']

            # Extraemos audio y normalizamos si se pide...
            temp_wav = "temp_adapt_audio.wav"
            temp_norm = "temp_adapt_norm.wav"

            run_ffmpeg(["ffmpeg", "-y", "-i", f_in, "-vn", "-c:a", "pcm_s16le", temp_wav])
            normalize_audio(temp_wav, temp_norm, target_lufs)

            cmd_final = ["ffmpeg", "-y", "-i", f_in, "-i", temp_norm, "-map", "0:v:0", "-map", "1:a:0"]

            if vf:
                cmd_final.extend(["-vf", vf])

            cmd_final.extend(c_v_args)

            # Audio args
            cmd_final.extend(["-c:a", CONFIG['A_CODEC'], "-ar", CONFIG['A_SAMPLERATE'], f_out])

            run_ffmpeg(cmd_final)
            logger.info("✅ Video adaptado: %s", f_out)

            # ACTUALIZACIÓN DE CONTEXTO
            new_base = f"{base_in}_NORMALIZADO"
            SESSION_CONTEXT["last_base_name"] = new_base
            logger.info("🔄 Contexto actualizado a: %s", new_base)


        except Exception as e:
            logger.error("Error: %s", e)
        finally:
            for f in [temp_wav, temp_norm]:
                if os.path.exists(f): os.remove(f)

# ======================================================================================
#  MAIN
# ======================================================================================

def main():
    # -------------------------------------------------------------
    # v8.04: CONFIGURACIÓN DE ENTORNO
    # Detectar el directorio donde está el script y subir un nivel
    # para trabajar en la carpeta "padre" (workspace del usuario).
    # -------------------------------------------------------------
    script_path = os.path.abspath(__file__)
    script_dir = os.path.dirname(script_path)
    parent_dir = os.path.dirname(script_dir)

    try:
        os.chdir(parent_dir)
        # Hack visual: imprimir solo si no hay ruido previo
        print(f"\n📂 WORKSPACE: {parent_dir}")
        logger.info("Directorio de trabajo establecido en: %s", parent_dir)
    except Exception as e:
        logger.error("❌ No se pudo cambiar al directorio de trabajo: %s", e)
        return

    while True:
        print("\n========================================")
        print(f"   PATOYARD OBS SUITE v{VERSION}")
        print("========================================")
        print("1. Normalización y Corte")
        print("2. Unión de Partes")
        print("3. Adaptar Video Externo")
        print("0. Salir")

        op = input("\n> Opción: ").strip()

        if op == '1': tool_normalizacion_corte()
        elif op == '2': tool_union_cortes()
        elif op == '3': tool_adaptar_externo()
        elif op == '0': break
        else: print("Opción inválida.")

if __name__ == "__main__":
    main()

