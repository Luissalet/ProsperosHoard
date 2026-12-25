<img src="app-icon.png" width="96" alt="">

# Prospero's Hoard

Un estudio de medios local que maneja tu ComfyUI, ffmpeg y un motor de voz local para crear personajes coherentes, photocards, portadas, videoclips y cortos narrados, a mano o enteramente por MCP.

[English](README.md) · [Inicio rápido](#inicio-rápido) · [Conectarlo a Faustus](#conectarlo-a-faustus) · [Referencia MCP](docs/MCP.md) · [Estudio de voz](docs/VOICE.md)

## Qué es

Prospero reúne la producción de imagen, audio y vídeo en un espacio de trabajo. Conserva el reparto, los recursos, los trabajos y las ediciones para que una persona o un agente pueda retomar una producción donde la dejó.

La generación y el renderizado se encolan y guardan sus recetas. `@Nombre` incorpora la descripción de un miembro del reparto al prompt, los recursos generados conservan sus ajustes y entradas y las canciones se pueden analizar y cortar al compás con ffmpeg.

El estudio usa FastAPI, React, SQLite y procesos de CPU y GPU. Hoard Link localiza servicios de medios como ComfyUI, Faustus TTS y Piper. Las funciones que requieren un modelo de texto o visión usan el modelo global configurado en [Faustus](https://github.com/Luissalet/Faustus). Todas las pantallas están en castellano e inglés.

Usos típicos:

- Una música independiente importa un single terminado, deja que el detector de pulso encuentre tempo y secciones, sincroniza la letra y obtiene una portada, una tarjeta de letra y un vídeo 9:16 cortado al compás.
- Quien escribe o diseña juegos da a cada personaje un prompt de aspecto y una referencia canónica, y usa `@Iris` y `@Mika` para orientar su parecido entre planos.
- Un modelo local en Faustus al que se pide «un teaser del single» llama a las herramientas del estudio, recibe ids cortos y solo mira una imagen cuando la pide.
- Quien explica cosas escribe un tema y obtiene un corto vertical narrado: guion, voz en off, subtítulos palabra a palabra, imágenes de archivo o generadas y música que baja bajo la voz.
- Un usuario de ComfyUI importa su flujo en formato UI, lo ve convertido y comprobado contra la lista de nodos en vivo, y genera con él desde entonces con linaje.

## Qué hace

- **Un solo estudio.** Generación y Montaje comparten el proyecto, la lista de trabajos (también exportaciones y transcripciones) y el reparto. En Montaje, **Desde otra app** convierte una presentación, un artículo, una grabación, unas fotos o una tabla en un montaje editable; cuando el origen cambia, la tarjeta y el editor lo dicen y enseñan qué cambiaría.
- **Proyectos y reparto.** Personajes, lugares, objetos y estilos con sus imágenes de referencia. `@Nombre` mete a alguien en un prompt, **Elegir del mundo** trae un personaje, lugar u objeto guardado en otra app y su ficha avisa si allí ha cambiado, y el kit de personaje dibuja la hoja de modelo, prepara el dataset y entrena un adaptador.
- **Imágenes.** Texto a imagen, edición con referencias, edición por zonas, ampliación, eliminación de fondo, reencuadre y mapas de pose o profundidad, con los modelos que tengas en ComfyUI. También puedes importar y comprobar tus propios flujos de ComfyUI.
- **Vídeo.** Imagen a vídeo, subir un clip a 1080p, sincronía labial, rehacer un tramo, editar desde una instrucción, planos gráficos dibujados por código, animación HTML, recorridos de un sitio web y el tráiler de un capítulo.
- **Audio y voz.** Detección del pulso, letras sincronizadas, separación de pistas, canciones, voces de varios motores, audiolibros y doblaje.
- **Diseño.** Photocards, portadas, pósters, tarjetas de letra y miniaturas, sin navegador.
- **Producciones.** Un videoclip entero, un corto narrado o una película a partir de una idea (también sin narrador, contada con imágenes y sonidos), con puntos de control, planos que se rehacen uno a uno y una revisión automática.
- **Montaje.** Línea de tiempo multipista, cortes al compás, subtítulos, multicámara, cortes desde la transcripción, versiones numeradas de cada exportación e intercambio en FCP7 XML y EDL.
- **Propuestas.** Lo que propone un agente espera encima de la línea de tiempo, o en los planos y frases de un corto o una película, hasta que lo conservas o lo descartas, uno a uno o todo a la vez, con deshacer. En un montaje, con un cambio enfocado en esa lista, A lo conserva, X lo descarta, J y K pasan al siguiente y al anterior y Z deshace.

Cada función, con sus pasos, sus ajustes y sus límites, está en [docs/FEATURES.es.md](docs/FEATURES.es.md).

## Modelos

**Krea 2 Turbo** se elige en Clips → Imagen para crear a partir de texto positivo en ocho pasos con Euler y CFG 1. Conserva Auto y el motor predeterminado del proyecto. Para usar referencias o texto negativo, elige otro motor. Requiere un CLIPLoader de ComfyUI compatible con `krea2` y los archivos `krea2_turbo_int8_convrot.safetensors`, `qwen3vl_4b_bf16.safetensors`, `qwen_image_vae.safetensors`. La lista de motores indica qué falta. Usa dimensiones múltiplos de 16 entre 256 y 2048 píxeles por lado.

No se incluye ninguno. Prospero usa lo que tengas instalado en tu ComfyUI e informa de lo que falta.

| Familia | Uso |
| --- | --- |
| MOSS-Image SFT (int8) y LoRA de 8 pasos | Anime, ilustración y fondos pintados. Necesita ComfyUI 0.42 o posterior. [Archivos](docs/MCP.md#moss-image) |
| Qwen-Image 2.1 Turbo (int8) | Texto a imagen y ediciones con referencias en 8 pasos |
| Qwen-Image 2.1 (int8) | Imágenes guiadas por el prompt, texto dentro de la imagen, identidad multirreferencia |
| FLUX.2 klein 4B | El mismo decorado y los mismos personajes de una imagen a otra: de 1 a 4 referencias, 4 pasos. [Archivos](docs/MCP.md#flux2-klein) |
| FLUX.1 schnell / Kontext dev | Borradores rápidos / ediciones con una referencia |
| SDXL, SD 1.5 | Flujos de imagen con checkpoints instalados, incluidos borradores con poca VRAM |
| Wan 2.2 (TI2V 5B, I2V 14B, S2V, Animate, Fun VACE, Bernini-R), Wan 2.1 InfiniteTalk, SVD, LTX 2.3 | Imagen a vídeo, sincronía labial, transferencia de movimiento, repeticiones, edición de clips |
| ACE-Step 1.5 | Composición de canciones con voz |
| Real-ESRGAN x4, Text2HD x2, NomosWebPhoto x4, BiRefNet | Ampliación general, texto y escaneos, fotos web y eliminación de fondo. [Modelos opcionales](docs/MCP.md#upscale-models) |
| SDPose whole body, Depth Anything 3 | Mapas de pose y profundidad |

La comprobación previa de flujos indica dónde va cada archivo dentro de `models/` en ComfyUI. Consulta [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). La VRAM necesaria depende del flujo, el hardware y los ajustes.

## Inicio rápido

Para arrancar desde el código fuente se necesita Python 3.11+ (recomendado 3.13) y Node.js 22.13+ para ambas interfaces. Instala ffmpeg y ffprobe para las funciones de medios. `imageio-ffmpeg` ofrece un binario alternativo de ffmpeg. La generación con modelos usa un motor configurado como ComfyUI. `--demo` usa un sustituto procedural de ComfyUI. Consulta [docs/STUDIO.md](docs/STUDIO.md) para los motores de edición, el análisis y el renderizado en navegador opcionales.

```
git clone https://github.com/Luissalet/ProsperosHoard.git
cd ProsperosHoard
```

**Windows.** Haz doble clic en **`Iniciar Prospero's Hoard.cmd`** o ejecuta `scripts\start.ps1`. El lanzador prepara `.venv`, instala las dependencias fijadas y el paquete en modo editable, compila ambas interfaces cuando hace falta y abre http://127.0.0.1:8815. **`Detener Prospero's Hoard.cmd`** detiene la aplicación. Estos son los pasos manuales.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.venv\Scripts\python.exe -m pip install -e . --no-deps
.venv\Scripts\python.exe scripts/build_studio_assets.py
.venv\Scripts\python.exe -m prosperos_hoard            # datos reales en .\data
.venv\Scripts\python.exe -m prosperos_hoard --demo     # datos de demo en .\data-demo
```

**Linux / macOS.**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python -m pip install -e . --no-deps
.venv/bin/python scripts/build_studio_assets.py
.venv/bin/python -m prosperos_hoard --demo --no-browser
```

Usa `--port` para cambiar el puerto por defecto (8815), `--data-dir` o `PROSPERO_DATA_DIR` para elegir la carpeta de datos y `--no-browser` para omitir la apertura de una pestaña. Desde el código fuente, la carpeta por defecto es `data/` y con `--demo` es `data-demo/`. Si indicas `--data-dir`, tiene prioridad. `/api/health` devuelve `"service": "prosperos-hoard"` y el estado de los módulos. `PROSPERO_ALLOWED_HOSTS` añade nombres de Host admitidos por el servidor local.

Generación (`/generation/`) y Montaje (`/editing/`) duermen hasta que los usas: abrir su página o llamar a una de sus herramientas los enciende. Los trabajos que quedaron a medias no se reanudan solos. **Módulos** los apaga para liberar memoria. La primera vez que se abre Generación en un espacio de demostración vacío crea un grupo de cinco miembros, retratos, escenas de escenario, una portada, photocards, una canción sintética de 30 s con letra sincronizada y una línea de tiempo con corte automático. Para usar ComfyUI, indica su URL en Ajustes o usa la dirección local predeterminada `127.0.0.1:8188`. `PROSPERO_COMFY_TIMEOUT_S` cambia el tiempo máximo de los trabajos de ComfyUI.

## Conectarlo a Faustus

Prospero declara su [conector de Faustus](faustus-plugin.json) en el puerto 8815. Con Prospero en marcha, abre **Conectores > Apps cercanas > Añadir** en Faustus. El manifiesto arranca `python -I -m prosperos_hoard.mcp_server` por stdio con el Python configurado. El botón de Faustus abre el copiloto compartido con el contexto del proyecto activo. Configura Faustus en Ajustes o en `<data-dir>/backend.json`. `HOARD_FAUSTUS_URL` cambia el endpoint compartido y `PROSPERO_FAUSTUS_URL` cambia el del copiloto.

### Herramientas MCP

El catálogo se puede consultar antes de activar los módulos. Las respuestas suelen devolver identificadores y resúmenes. Usa `studio_show` para inspeccionar recursos o `include_image=true` en las llamadas que admiten una vista previa. La tabla recoge las herramientas más habituales. Consulta el [catálogo MCP nativo](prosperos_hoard/studio_mcp_catalog.json) para ver los nombres registrados y [docs/MCP.md](docs/MCP.md) para los detalles de las llamadas.

| Grupo | Herramientas |
| --- | --- |
| Estado y servicios | `studio_status`, `studio_services`, `studio_service_start`, `studio_service_stop`, `studio_gpu_memory` |
| Proyectos y reparto | `studio_projects`, `studio_create_project`, `studio_project_update`, `studio_delete_project`, `studio_cast`, `cast_import_character`, `studio_project_brief` (la ficha del proyecto en Markdown), `studio_family_references`, `studio_project_from_reference`, `studio_project_publish` |
| Módulos y proyectos audiovisuales | `studio_modules`, `studio_module_set`, `audiovisual_objects`, `audiovisual_projects`, `studio_project_create`, `studio_project_transfer`, `video_export` (el MP4 terminado de cualquier vídeo), `clip_from_image`, `video_from_thing` (un vídeo con algo de otra app), `video_update`, `video_sources` |
| Propuestas | `proposal_open`, `proposal_add`, `proposal_ready`, `proposal_list`, `proposal_get`, `proposal_decide`, `proposal_undo`; lo que escribe una sesión con una propuesta abierta queda aparte |
| Imágenes | `studio_generate_image`, `studio_edit_image`, `studio_image_compare`, `studio_regional_edit`, `studio_review_character_key`, `studio_outpaint`, `studio_reframe`, `studio_prompt_enhance`, `studio_cinema`, `workflow_preflight`, `studio_import_app` |
| Vídeo y clips | `studio_video_engines`, `studio_animate`, `studio_retake`, `studio_clip_edit`, `studio_interpolate`, `studio_upscale_clip`, `studio_review_clip`, `studio_video_frames`, `studio_spaces`, `studio_graphic_shot`, `studio_graphic_render`, `manim_*` |
| Audio y voz | `studio_compose`, `studio_analyze_audio`, `studio_time_lyrics`, `studio_stems`, `studio_voice`, `voice_*` (motores, crear, listar, hablar, transcribir, audiolibro, doblaje, repetir palabras) |
| Diseño | `studio_design`, `studio_photocard_set`, `studio_board`, `studio_style_cards` |
| Línea de tiempo y render | `studio_timeline`, `studio_render`, `studio_export_timeline`, `studio_canvas`, `studio_style_profile_*`, `studio_production_reference_impact`, `studio_production_finishing`, `production_export_lumiere` |
| Producciones | `studio_text_trailer` (el tráiler de un capítulo), `studio_text_picture` (su cartel o su ilustración), `studio_production*`, `studio_scene*`, `studio_video_plan`, `studio_video_from_plan`, `studio_animatic`, `studio_layer_shot`, `studio_sound_effect`, `studio_qa_run`, `studio_qa_report`, `studio_recipe_*`, `studio_recipes_list`, `production_from_storyboard`, `production_treatment_draft`, `production_storyboard_sheet`, `studio_short_create`, `studio_director`, `studio_director_catalog`, `studio_stock_search` |
| Relevo de expedientes | `production_receive_dossier`, `production_discard_dossier`, `studio_register_piece` |
| Planes y continuidad | `edit_plan`, `edit_run_plan`, `edit_plan_delete`, `edit_verify`, `edit_contact_sheet`, `continuity_*` |
| Módulo Montaje | `timeline_edit`, `timeline_text`, `timeline_apply_text`, `text_cut`, `multicam_*`, `subtitles_*`, `html_motion_*`, `media_enhance`, `clip_enhance`, `enhance_benchmark` |
| Kit de personaje | `studio_character_art` (el retrato de cuerpo entero, con lo que le pidas), `studio_character_sheet`, `_dataset`, `_train`, `_adapters`, `_takes`, `_pack`, `_library` |
| Vídeo web | `brand_scan`, `promo_from_url`, `contact_sheet`, `website_walkthrough`, `studio_qr_video`, `studio_qr_verify`, `studio_qr_report`, `studio_explainer`, `studio_spatial` |
| Recursos y trabajos | `studio_assets`, `studio_show`, `studio_lineage`, `studio_asset_update`, `studio_import`, `studio_download_media`, `studio_delete_assets`, `studio_trash`, `studio_jobs`, `studio_job`, `studio_cancel_job`, `studio_retry_job` |

Para un cliente stdio independiente, usa rutas absolutas a tu copia y a su entorno de Python (`.venv/Scripts/python.exe` en Windows). `PROSPERO_URL` admite una URL de bucle local y por defecto es `http://127.0.0.1:8815`.

```json
{"mcpServers": {"prosperos-hoard": {
  "command": "/path/to/ProsperosHoard/.venv/bin/python",
  "args": ["/path/to/ProsperosHoard/prosperos_hoard/mcp_server.py"],
  "env": {"PROSPERO_URL": "http://127.0.0.1:8815"}}}}
```

El procedimiento completo que sigue el agente está en [skills/idol-production/SKILL.md](skills/idol-production/SKILL.md). La app también lleva skills de la biblioteca de la familia para los agentes que se conectan.

### La familia Hoard

**Direcciones de familia.** El Hub abre proyectos, producciones, recursos, personajes, espacios, líneas de tiempo, tableros, montajes y vistas previas de renders en su ficha. Al llegar, se resalta el elemento abierto. La ficha de proyecto ofrece **Copiar dirección**.

**Materiales.** Prospero enseña al Hub sus vídeos, proyectos, recursos, personajes, cortes, lienzos y tableros con su vista previa, también con los módulos apagados. Un vídeo sale como MP4, SRT o guion en Markdown; un personaje, con su aspecto y su retrato. Recibe texto (corto narrado o encargo de un proyecto), imágenes, audio y vídeo (montaje nuevo o biblioteca de un proyecto), direcciones web (recorrido grabado) y personajes de otras aplicaciones. Las presentaciones, artículos, documentos, grabaciones, tablas y recetas también se convierten en un montaje que sigue a su origen.

**Memoria central.** Al crear un proyecto, usa **Añadir referencia de la familia** para buscar en el índice y guardar en el encargo la dirección de la fuente elegida. Los detalles de proyectos y producciones terminadas muestran **Relacionado en la familia**. La ficha permite publicar el título, la dirección y los recuentos del proyecto en la memoria central. El bloque `x-knowledge` del manifiesto dice a la memoria central qué sabe esta app: escribe `project`, emite `prospero.job.done`, `prospero.job.failed` y `lumiere.job.done`, y su catálogo puede leer las tablas `assets`, `characters`, `projects` y `style_presets` sin sus columnas de texto libre (ver docs/KNOWLEDGE.md del Hub).

- **Contrato de agente compartido.** `GET /api/agent/tools` muestra el catálogo HTTP. `POST /api/agent/call` acepta `{name, arguments, reason}` con un token de portador de Prospero. Configura `PROSPERO_TOKEN` o `PROSPERO_TOKEN_FILE` para el adaptador MCP si hace falta, y `HOARD_AGENT_ID` y `HOARD_AGENT_SESSION` para identificar las escrituras. Para deshacer por sesión las escrituras de Generación que lo admiten, consulta primero `POST /api/agent/undo` con `dry_run: true`. Consulta [las llamadas de agente](docs/MCP.md#accountable-agents) para ver los permisos y las excepciones.
- **Backends compartidos.** Hoard Link localiza ComfyUI y los motores de voz. Las descargas por enlace usan Links Hoard, con yt-dlp como alternativa. La voz a texto es un servicio compartido de la familia: el Hub elige quién la da (primero Boltagon's Hoard; Funes's Hoard sigue aceptado como proveedor anterior) y cada transcripción dice en `via` quién la hizo; sin Hub se hace aquí. Generación puede arrancar un servicio ComfyUI configurado bajo demanda si está activado el inicio automático.
- **Eventos de trabajo y avisos.** Renders, canciones, clips y producciones emiten eventos `prospero.job.*`; las producciones que necesitan una toma, el animatic o una revisión avisan por el hub de la familia (**Ajustes > Avisos de producción**: `auto`, `hub` u `off`).
- **Cesión de GPU.** Los trabajos de GPU usan la cesión del Hub cuando está disponible, además de la comprobación local de VRAM. `PROSPERO_GPU_LEASE=0` desactiva la cesión del Hub.
- **Transferencia del corte.** `production_export_lumiere` escribe FCP7 XML y EDL. Si el módulo Montaje de Prospero está activo, la herramienta importa el corte como proyecto local de montaje y devuelve su URL para que el cliente lo abra. Los archivos de exportación se conservan si falla la importación.

## Personajes que no cambian

1. **Canónica**: una buena imagen del personaje.
2. **Hoja de modelo**: la canónica redibujada desde vistas fijas; cada vista entra en el dataset con su pie de foto.
3. **Dataset**: añade las mejores tomas, corrige los pies de foto y vigila el informe de preparación.
4. **Entrenamiento**. Elige un entrenador configurado para el motor de renderizado. Prospero asocia el adaptador obtenido y lo carga con una mención `@Nombre` cuando está habilitado, instalado y coincide con el flujo.
5. **Tomas**: puntúa la identidad, conserva las buenas, rechaza las desviadas y promueve una canónica mejor.
6. **Paquete / biblioteca**: exporta un `.hoardchar` o guarda una versión en la biblioteca y úsala en cualquier proyecto o como protagonista de una receta.

El entrenamiento corre en un programa entrenador aparte, configurado en `training` de `data/backend.json` (`--demo` configura uno falso). Detalles: [docs/CHARACTERS.md](docs/CHARACTERS.md).

## Una producción real

<details>
<summary>Una producción real: un single inventado, de la portada a los cortes 9:16 y 16:9</summary>

El single de ejemplo se compuso con ACE-Step, con un protagonista coherente, y se produjo como un videoclip de doce planos con clips Wan, un set de photocards, una portada y dos cortes.

![Portada del álbum: primer plano de la cabeza-farol con el título en la capa tipográfica de Prospero](docs/media/farol/cover.jpg)

<p><img src="docs/media/farol/clip-over-shoulder.gif" width="32%" alt="Clip Wan: por encima del hombro, quieto bajo la lámpara más cercana, travelling lento hacia delante">
<img src="docs/media/farol/clip-lantern.gif" width="32%" alt="Clip Wan: la llama de la vela parpadeando dentro del farol, gotas de lluvia sobre el papel">
<img src="docs/media/farol/clip-fingers.gif" width="32%" alt="Clip Wan: largos dedos de papel enroscándose en la barandilla de la escalera"></p>

![La mejor imagen de cada uno de los doce planos: el protagonista es la misma criatura en todos](docs/media/farol/stills.jpg)

![El set de photocards: cinco looks de idol, anversos y reversos](docs/media/farol/photocards.jpg)

![Fotogramas del corte 9:16 con subtítulos de karaoke de terror](docs/media/farol/cut-9x16.jpg)

![Fotogramas del corte 16:9: la historia sigue la letra, sección por sección](docs/media/farol/cut-16x9.jpg)

</details>

## Privacidad y seguridad

La aplicación escucha en `127.0.0.1` y comprueba `Host` y `Origin`. Contacta con los servicios configurados para funciones como texto y visión, generación y voz. Puede descargar bajo demanda voces, dependencias de separación de pistas, recursos enlazados y material de archivo. La importación por ruta se limita a la carpeta personal, la bandeja de entrada del estudio y las carpetas autorizadas en Ajustes, con comprobación del tipo de archivo. Los recursos de la biblioteca se sirven por identificador. Ajustes oculta el token de Faustus guardado en `<data-dir>/backend.json`. El clonado de voz usa una referencia aportada y un motor configurado.

## Límites conocidos

- Las comprobaciones del director de QA son heurísticas; sus puntuaciones de biblia, prompt y referencias necesitan un modelo de visión, y elegir la toma final de oído sigue siendo cosa tuya.
- Una receta abstrae el nombre, el aspecto y la paleta del protagonista; los prompts de plano que describen los accesorios del protagonista anterior se listan como avisos, no se reescriben.
- La sincronía automática de la letra es una estimación a partir de la estructura de la canción; resincroniza de oído en **Audio > Sincronizar letra** o importa un LRC alineado. Las secciones se etiquetan «sección A/B» con un nivel de energía; las canciones muy rápidas se reportan a mitad de tempo.
- Al repetir una receta se usan los ajustes, modelos y entradas guardados que estén disponibles. El resultado puede variar con el motor, la versión de los modelos y los ajustes de ejecución.
- La línea de tiempo de Generación se edita por clips. Su etalonaje usa filtros. Los planos gráficos usan Pillow y las tipografías incluidas, sin soporte para escrituras complejas.
- Escribir el guion de un corto a partir de un tema requiere el modelo global de texto configurado en Faustus. Revisa el guion antes de usarlo. Los cortos exportan un archivo renderizado y metadatos de publicación.

## Estructura del proyecto

| Ruta | Contenido |
| --- | --- |
| `prosperos_hoard/` | Backend: API, workers de trabajos, driver de ComfyUI, diseño, audio, línea de tiempo, vídeo, voces, producciones, recetas, adaptador MCP, `hoard_link` incluido y módulos nativos de edición |
| `frontend/` | Interfaz React del estudio |
| `editing_frontend/` | Cliente de edición |
| `native/` | Código nativo de edición incorporado |
| `skills/` | Procedimientos para los agentes conectados |
| `docs/` | Arquitectura, API, MCP, voz, personajes, estudio, línea de tiempo como texto, perfiles de estilo y más |
| `scripts/` | Lanzadores, captura de pantallas, compilación de recursos |
| `tests/`, `editing_tests/` | Suites de pruebas |
| `data/` | Tus datos (base de datos, recursos, ajustes, token); ignorado por git |

Consulta [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) para la arquitectura y el modelo de datos, y [docs/API.md](docs/API.md) para la referencia HTTP.

## Desarrollo

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pytest editing_tests
.venv\Scripts\python.exe scripts/build_studio_assets.py
```

En Linux/macOS usa `.venv/bin/python`. Las pruebas usan servicios de medios simulados y motores de voz falsos para ejecuciones aisladas. La integración continua prueba el backend en Ubuntu y Windows con Python 3.11–3.13 y compila la interfaz de Generación en Ubuntu con Node.js 22.

## Licencia

MIT, ver [LICENSE](LICENSE). Las tipografías incluidas conservan sus propias licencias: SIL Open Font License (`prosperos_hoard/fonts/*/OFL.txt`), salvo Special Elite (Apache License 2.0). Los avisos de terceros están en [NOTICE](NOTICE).
