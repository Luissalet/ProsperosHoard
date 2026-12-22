<img src="app-icon.png" width="96" alt="">

# Prospero's Hoard

En **Espacios**, conecta una imagen de rostro centrado y un audio al nodo de vídeo. Elige [FlashHead Lite](docs/portrait.md) para animar el retrato con un tramo de voz de 1 a 90 segundos. El resultado queda en el proyecto con su receta y se puede montar como cualquier otro vídeo.

Un estudio de medios local que maneja tu ComfyUI, ffmpeg y un motor de voz local para crear personajes coherentes, photocards, portadas, videoclips y cortos narrados, a mano o enteramente por MCP.

[English](README.md) · [Inicio rápido](#inicio-rápido) · [Conectarlo a Faustus](#conectarlo-a-faustus) · [Referencia MCP](docs/MCP.md) · [Estudio de voz](docs/VOICE.md)

![Pantalla Generar: dos miembros del reparto mencionados con @, el prompt final con su aspecto incluido, el panel de parámetros y resultados anteriores](docs/media/01-generate.png)
*Aplicación real, datos de demostración sintéticos. Todas las imágenes salen del backend de demostración incluido, un sustituto procedural de ComfyUI que dibuja escenas con etiquetas; con tu ComfyUI conectado las mismas pantallas muestran resultados reales del modelo.*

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

**Un solo estudio**
- **Vídeos** reúne todos los vídeos, hechos en la línea de tiempo o por una producción, con su vista previa, su estado y lo que espera una decisión. La misma lista de sitios, la misma búsqueda (Ctrl K) y la misma línea de estado están en todas las páginas. Generación y Montaje arrancan solos al abrir una de sus páginas.
- **Nuevo vídeo > Desde algo de otra app** convierte una presentación, un artículo, una grabación, unas fotos o una tabla en un montaje editable: un plano por diapositiva, frase o imagen, con su rótulo, y el sonido de la grabación bajo sus palabras. Tarda segundos y no usa ningún modelo.
- Ese vídeo recuerda su origen. Cuando el origen cambia, el montaje lo dice y **Ver qué cambia** pone la diferencia en la línea de tiempo. Los cortes y textos hechos a mano se quedan, y lo que descartas no vuelve.
- Cuando un agente edita un montaje o un guion como propuesta, sus cambios se ven en su sitio: lo que sale va rayado sobre el clip, lo que entra se apoya en su punto y los textos enseñan el antes y el después. **Con los cambios** reproduce el vídeo como quedaría. Conserva o descarta cada cambio con el ratón o con J, K, A, X y Z.

**Proyectos y reparto**
- En Montaje, los paneles de vista previa, herramientas e inspector se alternan en pantallas estrechas.
- Elige a alguien, un lugar o un objeto de un mundo escrito en otra app de la familia en lugar de describirlo otra vez: **Reparto > Elegir del mundo** trae su aspecto, su ropa y su edad tal como son en el capítulo que elijas, con su retrato. Cada uno dice de qué momento es, avisa cuando un capítulo posterior lo deja atrás y se rehace al lado del que había.
- Busca proyectos por nombre o encargo y abre su resumen. La tarjeta del proyecto abre una ficha descargable en Markdown con el reparto, los tableros y los cortes. Puedes reutilizar el encargo en un proyecto nuevo o abrir un corte directamente en Montaje.
- Recepción de expedientes de producción como borradores, con el contexto original, las referencias aprobadas y los detalles que deben conservarse.
- Proyectos, personajes (prompt de aspecto, negativo, paleta, referencia canónica, voz), lugares y objetos, grupos ordenados y estilos predefinidos.
- Las menciones `@Nombre` reconocen nombres de varias palabras y avisan de los desconocidos; un lugar u objeto mencionado con imagen entra en el render como referencia numerada en Qwen-Image 2.1.
- Kit de personaje: hoja de modelo redibujada desde hasta 12 vistas con reanudación de las vistas pendientes, dataset con pies de foto e informe de preparación, entrenamiento local de LoRA con un entrenador configurable, tomas con puntuación de identidad, paquetes `.hoardchar` portables y biblioteca global de reparto con versiones.

**Imágenes**
- MOSS-Image para anime, ilustración y fondos pintados: texto a imagen en 25 pasos o en 8 con **MOSS-Image Turbo**. Con referencias, el render pasa a Qwen-Image 2.1 Turbo. Lee la escena entera descrita con frases. Los estilos **Anime épico** (el aspecto) y **Siluetas colosales** (también la composición: alguien pequeño de espaldas ante figuras gigantes a contraluz) lo eligen solos cuando el motor está en Auto.
- **Estilo de una imagen**: el modelo de visión lee el encuadre, la escala, la luz, la paleta y la técnica de una imagen y escribe el prompt de una nueva con tu tema. **Mejorar** convierte una idea corta en la descripción completa que pide el motor elegido.
- Tamaño de 1, 1,5 o 2 megapíxeles en los motores que lo admiten.
- Flujos de Qwen-Image 2.1 (texto a imagen, edición con entre 1 y 10 referencias y claves de borrador guiadas por profundidad e identidad), Qwen-Image 2.1 Turbo (texto a imagen y edición con referencias en 8 pasos), FLUX.1 schnell, edición FLUX.1 Kontext, SDXL (imagen a imagen, inpainting y ampliación en dos pasadas) y SD 1.5. En la selección automática, `auto` usa el motor del estilo elegido si lo tiene; si no, busca Qwen-Image 2.1 y luego el flujo FLUX adecuado a la operación. Si no están disponibles, elige el flujo SDXL. El resultado identifica el motor utilizado.
- La edición regional usa referencias de Qwen o proyecta un dibujo existente en perspectiva. La máscara y el recibo permiten comprobar cada píxel del exterior. [Guía de edición regional](docs/regional-edit.md).
- Las claves guiadas por profundidad conservan la silueta de los objetos mediante capas transparentes y repintan los agarres declarados. El papel puede llevar un dibujo de referencia adaptado a la luz de la escena. La revisión de identidad compara cada clave con la hoja del personaje y repite las tomas que quedan por debajo del umbral, hasta un límite.
- Ampliación con modelo (x2 o x4), eliminación de fondo a PNG transparente, mapas de pose y profundidad, outpainting sobre un lienzo mayor, y reencuadre de cualquier imagen o clip a 9:16, 16:9, 1:1, 4:5, 2:3, 3:2 o 21:9 sin regenerar.
- Importación de tus flujos de ComfyUI con comprobación previa: se verifican clases de nodo y archivos de modelo, y los que faltan se listan con su carpeta.
- Importación de apps de workflow: un `app.json` que une entradas con nombre (texto, número, lista, interruptor, imagen, vídeo, audio) a nodos de un workflow en formato API se convierte en un generador con su propio formulario en **Generar**. Un zip puede traer una colección entera; cada app dice si ComfyUI tiene sus nodos y modelos (**Ajustes > Importar apps de workflow**, MCP `studio_import_app`).

**Vídeo**
- Imagen a vídeo con Wan 2.2 (TI2V 5B, I2V 14B), SVD y LTX 2.3 (con refinado 2x opcional y control de estructura); transferencia de movimiento, sincronía labial (voz y canto largo) y clips de primer a último fotograma.
- Rehacer un tramo de un clip (Wan VACE), editar un clip entero desde una instrucción, suavizar clips a más fps, subirlos a 1080p o más con Real-ESRGAN y revisar el movimiento con comprobaciones técnicas y un modelo de visión opcional.
- Con audio conectado a un nodo de vídeo, **Por pausas** busca tramos en el equipo. Escucha uno y aplica su inicio y duración a la sincronía labial. Un asterisco indica cortes fuera de una pausa.
- Selecciona en la biblioteca un original y una o dos variantes. **Comparar imágenes** permite deslizar la división y localizar qué píxeles cambian dentro y fuera de la misma zona.
- Lienzos de nodos (Spaces) con conexiones tipadas y coloreadas para imágenes, clips, canciones, reparto, capas y asistentes, con deshacer y biblioteca de nodos acoplada. Marca entradas y salidas para ejecutar un grafo como formulario o expórtalo como técnica reutilizable.
- Planos gráficos dibujados por código (rótulo de título, letra cinética, tercio inferior, cierre), escenas Manim, animaciones HTML exportadas a H.264 con sonido generado, películas QR, vídeos promocionales de una página web y grabaciones de recorrido de un sitio.
- Antes de exportar una animación HTML, guárdala y pulsa **Revisar encuadre, tiempos y curvas**. Ajusta el margen seguro y abre el fotograma de cada aviso para inspeccionarlo. Consulta la [guía de animación HTML](docs/HTML_MOTION.md).
- El tráiler de un capítulo o de un libro y su cartel, solo con el texto: las frases que merece la pena enseñar en su orden, sin contar el final, con narrador, música y el título compuesto con tipografía. Sin motor de voz, las frases se leen en pantalla.
- Vídeos explicativos con escenas, narración y diagramas importados; composición de imagen con cajas de objetos y texto.

**Audio y voz**
- Importación de mp3, wav, flac, ogg y m4a, forma de onda, detector de pulso propio con estimación de tiempos fuertes y secciones, letras LRC con herramientas de sincronización y separación de pistas (voz, batería, bajo, otros, instrumental).
- Composición de canciones con ACE-Step 1.5 en ComfyUI, o con otro servidor local mediante una pequeña API HTTP.
- Estudio de voz con registro de motores (Piper, Coqui XTTS-v2, F5-TTS, Kokoro, Chatterbox, KittenTTS, VoxCPM2, Qwen3-TTS CustomVoice, Yovoice, un flujo TTS de ComfyUI), clonado de voz desde una muestra tuya, voz a texto, audiolibros, doblaje con plan de tiempos y control de calidad, y repeticiones de palabras sueltas de una línea de voz. Ver [docs/VOICE.md](docs/VOICE.md).

**Diseño**
- Renderizador Pillow sin navegador: anverso y reverso de photocards, portadas (cuatro composiciones), pósters teaser, tarjetas de letra, reversos de tracklist y miniaturas, con variante nocturna, foil, degradados y texto que se ajusta; sets de photocards para un grupo entero o un solista.
- Tarjetas de estilo (aspecto, técnica, paleta, movimiento, transición de firma, trampas) con direcciones integradas e importadas.

**Producciones**
- [Revisión y estilo](docs/style-profiles.md) localiza un tramo del vídeo de referencia en el montaje. Muestra tomas y continuaciones afectadas, planos aprobados y planos que se conservan. Se puede abrir un comentario en el instante correspondiente.
- Vídeo de escena a partir de un expediente y una hoja de personaje, con fotogramas de referencia, revisión al principio, en medio y al final de cada plano, tomas que se pueden rehacer por separado y montaje con procedencia por plano. Al registrar una toma o un fotograma extraído, se enlazan los materiales de su receta que ya estén registrados en la orden.
- Un videoclip entero como una producción reanudable con puntos de control: protagonista y hoja de referencia, canción, imágenes, sincronía de letra, clips, photocards, portada, el corte y sus renders, más un informe. Cambiar planos rehace solo lo que depende de ellos.
- Modo con tratamiento previo (logline, estructuras, lista de planos, hoja de pulsos) antes de renderizar nada; animatic con las imágenes cortadas como el montaje final antes de los clips caros; director de QA que revisa imágenes planas o ruidosas, bandas en los bordes, saltos de exposición, clips congelados y cobertura de la letra; biblia de continuidad con reparación de segmentos.
- Recetas: convierte una producción terminada en plantilla con un hueco `{lead}` y recréala con otro personaje.
- Cortos narrados desde un tema o un guion, con material de archivo de Pexels y Pixabay (clave de API gratuita por proveedor) importado con su crédito.
- Director: una idea se convierte en una película narrada con lista de planos editable. Cada plano guarda la narración, la descripción del primer fotograma, la acción, el encuadre y el movimiento de cámara. La dirección común incluye género, lente, iluminación, tipo de película, aspecto y etalonaje, con estética de época de 1960 a 2020 y 28 ajustes predefinidos de movimiento y efectos. Genera uno o varios fotogramas por plano y anima los planos con LTX 2.3 o Wan 2.2. Los flujos compatibles pueden terminar un clip en el fotograma del siguiente plano. El montaje combina la narración con música cuando hay pista, subtítulos sincronizados con la voz si están activados y un barrido sonoro opcional en cada corte. Cada plano modificado puede renderizarse por separado.
- Películas sin narrador: cada plano tiene su duración y sus sonidos (31 efectos y 8 ambientes hechos en código, que suenan aquí, en el piso de arriba, tras la pared o lejos), cadencia de stop-motion y cartel con el título. El lugar y los personajes se dibujan primero, solos, y cada plano sale de esas imágenes. Un plano se anima con un modelo de vídeo, como imagen fija, con poses que cambian en cada golpe o por capas.

**Línea de tiempo y edición**
- Corte automático al compás en una línea de tiempo editable, renderizador ffmpeg con movimientos Ken Burns, transiciones que mantienen los cortes en el pulso, subtítulos de letra, etalonaje y efectos de acabado, y bucle para Spotify Canvas.
- Mejora de vídeo de clips guardados en una GPU libre (`media_enhance`, `clip_enhance`, `enhance_benchmark`): reducción de ruido, superresolución, nitidez, más fotogramas e HDR10, con el coste por fotograma medido.
- En **Generación → Biblioteca → Efecto pixel art**, elige Portal, Llama o Flor astral. Ajusta paleta, tamaño, cuadros, velocidad y semilla. Pausa el bucle y pulsa una miniatura para inspeccionar ese cuadro. Cambia el fondo para comprobar la transparencia. **Guardar atlas** añade una imagen PNG al proyecto. **Descargar ZIP** incluye el atlas, tiempos y coordenadas en JSON, un APNG animado y los fotogramas individuales. Para crear una variante, pulsa **Seleccionar**, marca solo el atlas y abre **Editar efecto**. El original se conserva.
- En **Montaje**, importa imágenes y pulsa **Recorrido de entrega** desde Proyectos o Medios. Añade solo las vistas que quieres enseñar, ordénalas y asigna segundos y un rótulo opcional a cada una. **Revisar vistas** muestra la selección sin guardarla. **Crear montaje** abre un proyecto independiente con las imágenes completas y los textos en una pista editable. Comprueba los detalles visibles en las capturas, reproduce y exporta el MP4 localmente.
- Un tablero de fotos, diapositivas o poses enviado desde otra aplicación se abre en **Montaje** como un montaje editable con sus subtítulos y su voz. La pestaña **Planos** lista los planos, cambia una imagen o un subtítulo sin mover el resto, dice los subtítulos con la aplicación de voz de la familia y abre cada original. Al enviar otra vez el tablero con una foto sustituida solo cambia ese plano.
- Cada exportación conserva la versión numerada de la que sale. **Versiones**, en la misma pestaña, abre una anterior, dice qué cambió entre dos, la vuelve a exportar y envía un vídeo a Mercator como borrador de publicación o un fotograma por plano a Daguerre como álbum, siempre con su versión.
- En **Montaje → Medios**, pulsa **Montar por capas** bajo un vídeo. Elige un SRT en UTF-8, una transcripción ya guardada o ningún texto. **Analizar y revisar** muestra los cortes detectados en el vídeo y el intervalo de destino. En **Plano de referencia**, compara cada intervalo con una imagen o un vídeo de la biblioteca. Puedes cambiar varios planos y ajustar la entrada de cada vídeo en milisegundos. Pulsa **Revisar tomas**. Se conserva el ritmo y el audio de la referencia. **Añadir al final** crea planos silenciados, una pista continua si hay audio y un clip de texto por subtítulo, incluso si cruza un corte. Puedes cambiar un plano sin cortar el sonido y deshacer la inserción en un paso. Los textos deben estar dentro del vídeo y sin solaparse. Los objetos y rótulos incrustados en la imagen siguen formando parte de ella.
- Selecciona un clip de texto en **Montaje** y pulsa **Cambiar toma de frase** en el inspector. Elige una imagen o vídeo y revisa el intervalo antes de aplicar. La toma cubre solo esa frase. Para conservar la escena de fondo, elige un círculo en una esquina y ajusta su diámetro. **Revisar cambio** muestra el fotograma central con espacio para el título. Puedes retocar la posición y la máscara en la nueva capa. Puedes mantener el sonido o sustituir ese tramo de un clip de audio independiente por el del vídeo elegido. Corrige el texto a la vez y deshaz el conjunto en un paso.
- Planes de edición declarativos compilados a pasos de ffmpeg, comprobaciones de entrega y hojas de contacto. Exporta el corte como FCP7 XML y EDL o transfiérelo al módulo Montaje de Prospero. Montaje también ofrece líneas de tiempo multipista, multicámara, subtítulos, cortes a partir de la transcripción y edición de línea de tiempo como texto con control de revisión.
- El espacio de trabajo común transfiere un corte generado a un proyecto de montaje y conserva las revisiones de origen y destino. Consulta [docs/STUDIO.md](docs/STUDIO.md).

**Control y seguridad**
- El linaje conserva los ajustes y las entradas de los recursos generados. «Reutilizar receta» vuelve a ejecutar los ajustes guardados y «Variar semilla» cambia la semilla.
- Las estimaciones de VRAM y los pools de render usan la GPU física de cada motor. Un trabajo que no puede empezar puede quedar en `waiting_gpu` con el motivo. La cabecera muestra GPU, VRAM, temperatura, RAM y CPU.
- La papelera permite restaurar recursos y proyectos. Backends muestra qué servicios se han localizado y Actividad del asistente muestra las llamadas de agente registradas por Generación.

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
| Producciones | `studio_text_trailer` (el tráiler de un capítulo), `studio_text_picture` (su cartel o su ilustración), `studio_production*`, `studio_scene*`, `studio_video_plan`, `studio_video_from_plan`, `studio_animatic`, `studio_qa_run`, `studio_qa_report`, `studio_recipe_*`, `studio_recipes_list`, `production_from_storyboard`, `production_treatment_draft`, `production_storyboard_sheet`, `studio_short_create`, `studio_director`, `studio_director_catalog`, `studio_stock_search` |
| Producciones | `studio_production*`, `studio_scene*`, `studio_video_plan`, `studio_video_from_plan`, `studio_animatic`, `studio_layer_shot`, `studio_sound_effect`, `studio_qa_run`, `studio_qa_report`, `studio_recipe_*`, `studio_recipes_list`, `production_from_storyboard`, `production_treatment_draft`, `production_storyboard_sheet`, `studio_short_create`, `studio_director`, `studio_director_catalog`, `studio_stock_search` |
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

## Pantallas

![Línea de tiempo: planos cortados al compás de la canción de demo, los subtítulos de letra, la forma de onda, la vista previa renderizada y el editor de clips](docs/media/02-timeline.png)
*Aplicación real, datos de demostración sintéticos: el corte automático de la canción de demo de 30 s y la vista previa renderizada con ffmpeg.*

![Visor de la biblioteca con el set de photocards: diez cartas y el panel de receta con reutilizar, variar, ampliar y animar](docs/media/03-photocards.png)
*Aplicación real, datos de demostración sintéticos: el set de photocards abierto en el visor con su receta y sus entradas.*

![Pantalla de audio: la canción de demo a 120 BPM con sus marcas de pulso y secciones A/B/A, la herramienta de sincronía de letra y líneas de voz](docs/media/04-audio.png)
*Aplicación real, datos de demostración sintéticos: la canción de demo analizada por el detector de pulso integrado, con estimación de secciones y letra LRC sincronizada.*

![Spaces: un lienzo de nodos](docs/media/05-spaces.png)
*Aplicación real, datos de demostración sintéticos: un espacio donde tres hojas alimentan un fotograma mediante sus referencias y el fotograma inicia un clip borrador.*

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
