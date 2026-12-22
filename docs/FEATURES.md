# What Prospero does, in detail

Each function with its limits and its settings. The [README](../README.md) has the short version.

## What it does

**One studio**
- **Videos** lists every video, whether it was made on the timeline or by a production, with its preview, its state and what waits for a decision. The same list of places, the same search (Ctrl K) and the same status line are on every page. Generation and Editing start on their own when you open one of their pages.
- **New video > From something in another app** turns a presentation, an article, a recording, a set of pictures or a table into an editable edit: one shot per slide, sentence or picture, with its caption, and the sound of a recording under its words. It takes seconds and uses no model.
- That video remembers its source. When the source changes, the edit says so and **See what changes** puts the difference on the timeline. Cuts and texts made by hand stay, and what you discard does not come back.
- When an agent edits a montage or a script under a proposal, its changes appear in place: what goes is hatched over the clip, what comes stands on its spot, and texts show before and after. **With the changes** plays the video as it would be. Keep or discard each change with the mouse or with J, K, A, X and Z.

**Projects and cast**
- In Editing, switch between the preview, tools and inspector on narrow screens.
- Select an original and one or two edited images in the library. **Compare images** shows a split view and a map of changes inside and outside the same selection.
- Choose somebody, a place or an object of a world written in another app of the family instead of describing them again: **Cast > Choose from the world** brings their look, clothes and age as they are at the chapter you pick, with their portrait. Each one says which moment it is of, warns when a later chapter leaves it behind, and is made again beside the one there was.
- Find projects by name or brief and open their overview. The project card opens a Markdown brief with the cast, boards and cuts. Reuse its brief in a new project or open a cut directly in Editing.
- Receive production dossiers as drafts with the original context, approved references and details to preserve.
- Projects, characters (look prompt, negative, palette, canonical reference, voice), places and objects, ordered groups and style presets.
- `@Name` mentions match multi-word names and report unknown ones; a mentioned place or object with an image goes into the render as a numbered reference on Qwen-Image 2.1.
- Character kit: a model sheet redrawn from up to 12 set views, with retries resuming the missing views, a captioned training dataset with a readiness report, local LoRA training through a configurable trainer, identity-scored takes, portable `.hoardchar` packs and a global casting library with versions.

**Images**
- MOSS-Image for anime, illustration and painted backgrounds: text to image in 25 steps or in 8 with **MOSS-Image Turbo**. With references the render goes to Qwen-Image 2.1 Turbo. It reads the whole scene described in sentences. The **Anime épico** style (the look) and **Siluetas colosales** (also the composition: someone small from behind before giant backlit figures) pick it on their own when the engine is on Auto.
- **Style from a picture**: the vision model reads the framing, scale, light, palette and technique of a picture and writes the prompt for a new one with your subject. **Improve** turns a short idea into the full description the chosen engine reads best.
- 1, 1.5 or 2 megapixel sizes on the engines that support them.
- Workflows for Qwen-Image 2.1 (txt2img, edits with 1–10 references and draft keys guided by depth and identity), Qwen-Image 2.1 Turbo (text to image and reference edits in 8 steps), FLUX.1 schnell, FLUX.1 Kontext edits, SDXL (img2img, inpaint and two-pass hires fix) and SD 1.5. For automatic engine selection, `auto` uses the engine of the chosen style when it has one, then checks for Qwen-Image 2.1, then the FLUX workflow for the operation, and falls back to the SDXL workflow. Results identify the engine used.
- Regional image edits use Qwen references or project existing artwork in perspective. The mask and receipt let you verify every exterior pixel. [Regional editing guide](regional-edit.md).
- Depth-guided draft keys preserve prop silhouettes with transparent layers and repaint declared hand contacts. A paper layer can use a reference drawing lit to match the scene. Identity review compares each draft with the character sheet and retries below-threshold results within a set limit.
- Model upscale (x2 or x4), background removal to a transparent PNG, pose and depth maps, outpainting onto a larger canvas, reframing any picture or clip to 9:16, 16:9, 1:1, 4:5, 2:3, 3:2 or 21:9 without regenerating.
- Import your own ComfyUI workflows with preflight: node classes and model files are checked and missing ones are listed with the folder they belong in.
- Import workflow apps: an `app.json` that binds named inputs (text, number, select, switch, image, video, audio) to nodes of an API workflow becomes a generator with its own form in **Generate**. A zip may hold a whole collection; each app reports whether ComfyUI has its nodes and models (**Settings > Import workflow apps**, MCP `studio_import_app`).

**Video**
- In **Spaces**, connect a centered face and audio to a video node. Select [FlashHead Lite](portrait.md) to animate the portrait from 1–90 seconds of speech. The project keeps the video and its recipe for editing.
- Image-to-video with Wan 2.2 (TI2V 5B, I2V 14B), SVD and LTX 2.3 (with optional 2x refinement and structure control); motion transfer, lip sync (speech and long singing), first-last-frame clips.
- Retake a stretch of a clip (Wan VACE), edit a whole clip from an instruction, smooth clips to a higher frame rate, enlarge them to 1080p or more with Real-ESRGAN, review motion with technical checks and an optional vision model.
- With audio connected to a video node, **By pauses** finds takes locally. Listen to a take and set its start and duration for lip sync. An asterisk marks cuts outside a pause.
- Node canvases (Spaces) with typed, coloured connections for pictures, clips, songs, cast, layers and assistants, undo and a docked node library. Mark inputs and outputs to run a graph as a form, or export the graph as a reusable technique.
- Graphic shots drawn by code (title card, kinetic lyrics, lower third, outro card), Manim scenes, HTML animations exported to H.264 with generated sound, QR films, promo videos from a web page, and website walkthrough recordings.
- Before exporting an HTML animation, save it and choose **Check framing, timing and easing**. Set a safe margin and open the frame of a warning to inspect it. See [HTML motion](HTML_MOTION.md).
- The trailer of a chapter or a book and its poster from the text alone: the lines worth showing in their order, never the ending, with narrator, music and the title set in type. Without a voice engine the lines are read on the screen.
- Explanatory videos with scenes, narration and imported diagrams; image composition with object and text boxes.

**Audio and voice**
- Import of mp3, wav, flac, ogg and m4a, waveform, own beat tracker with downbeat and section estimates, LRC lyrics with timing tools, stem separation (vocals, drums, bass, other, instrumental).
- Song composition with ACE-Step 1.5 on ComfyUI, or another local server through a small HTTP API.
- Voice studio with a pluggable engine registry (Piper, Coqui XTTS-v2, F5-TTS, Kokoro, Chatterbox, KittenTTS, VoxCPM2, Qwen3-TTS CustomVoice, Yovoice, a ComfyUI TTS workflow), voice cloning from a sample you provide, speech-to-text, audiobooks, dubbing with timing plan and quality check, and word-level retakes of a voice line. See [docs/VOICE.md](VOICE.md).

**Design**
- Pillow renderer without a browser: photocard fronts and backs, album covers (four layouts), teaser posters, lyric cards, tracklist backs and thumbnails, with a night variant, foil, gradients and shrink-to-fit text; photocard sets for a whole group or a solo artist.
- Style cards (look, technique, palette, motion, signature transition, pitfalls) with built-in and imported directions.

**Productions**
- [Review & style](style-profiles.md) locates a reference video interval in the cut. Inspect takes, continuations, locked shots and preserved shots, then start a review comment at the projected time.
- Scene video from a dossier and character sheet, with generated or supplied shots, first/middle/last continuity review, individual retakes and an assembled cut with per-shot provenance. Registering a take or an extracted frame on an order carries over its registered recipe inputs as material.
- A whole music video as one resumable, checkpointed production: lead and reference sheet, song, stills, lyric timing, clips, photocards, album art, the cut and its renders, plus a report. Changing shots redoes only what depends on them.
- Treatment-first mode (logline, structures, shot list, beat sheet) before anything renders; an animatic of the stills cut like the final before expensive clips; a QA director that checks flat or noisy stills, edge bands, exposure jumps, frozen clips and lyric coverage; a continuity bible with segment repair.
- Recipes: turn a finished production into a template with a `{lead}` slot and recreate it with another character.
- Narrated shorts from a topic or a script, with Pexels and Pixabay stock footage (free API key per provider) imported with its credit.
- Director: an idea becomes a narrated film with an editable shot list. Each shot records its narration, first-frame description, action, framing and camera move. Shared direction covers genre, lens, lighting, film stock, look and colour grade, with period looks from 1960 to 2020 and 28 motion and effect presets. Generate one or more stills per shot and animate shots with LTX 2.3 or Wan 2.2. Supported workflows can end a clip on the next shot's still. The cut combines narration with music when there is a track, captions timed to the voice when they are enabled, and an optional whoosh on each cut. Shot edits can be rendered individually.
- Films without a narrator: each shot has its own length and its sounds (31 effects and 8 ambiences written in code, heard here, upstairs, behind the wall or far away), a stop-motion cadence and a title card. The place and the characters are drawn first, on their own, and every shot is drawn from them. A shot can move with a video model, as a still, as poses that change on every blow, or layer by layer.

**Timeline and editing**
- Beat-synced auto-cut into an editable timeline, ffmpeg renderer with Ken Burns moves, transitions that keep cuts on the beat, lyric captions, colour grade and finishing effects, and a Spotify Canvas loop.
- Video enhancement of saved clips on a spare GPU (`media_enhance`, `clip_enhance`, `enhance_benchmark`): noise reduction, upscaling, sharpening, frame-rate interpolation and HDR10, with the cost per frame measured.
- In **Library > Pixel art effect**, choose Portal, Flame or Starbloom. Set the palette, tile size, frame count, frame rate and seed. Pause the loop and click a thumbnail to inspect that frame. Toggle the background to check transparency. **Save atlas** adds a PNG to the project. **Download ZIP** includes the atlas, JSON timing and coordinates, an animated PNG and individual frames. To make a variant, click **Select**, mark just the atlas and choose **Edit effect**. The original stays in the library.
- In **Editing**, import images and choose **Videos > New video > Walk through pictures**. Pick the views to show, reorder them and set the duration and optional title for each. **Review views** shows the selection without saving. **Create edit** opens a separate project with the full images and editable titles on their own track. Check the details visible in each view, play the result and export a local MP4.
- A board of photos, slides or sprite poses sent from another app opens in **Editing** as an editable montage with its captions and voice. The **Shots** tab lists the shots, changes one picture or caption without moving the rest, speaks the captions with the family's voice app and opens each original. Sending the board again after replacing a photo changes only that shot.
- Every export keeps the numbered version it was made from. **Versions** in the same tab opens an older one, says what changed between two, exports it again and sends an export to Mercator as a post draft or one still per shot to Daguerre as an album, always with its version.
- In **Editing → Media**, choose **Build layers** under a video. Pick a UTF-8 SRT file, a saved transcript or no text. **Analyse and review** shows source cuts and the destination interval. Under **Reference shot**, compare each interval with an image or video from the library. Replace several shots, set a start time in milliseconds for each video and select **Review takes**. The cut preserves the source timing and audio. **Append to timeline** creates muted shots, a continuous track if sound is present and one text clip per cue, even across picture cuts. Change a shot without cutting the sound, or undo the entire insertion in one step. Cues must not overlap or extend past the video. Objects and burnt-in titles remain part of the picture.
- Select a timed text clip in **Editing** and click **Change shot for this line** in the inspector. Choose an image or video and review the exact range before applying. The shot covers just that line. To keep the scene behind a presenter, choose a circle in a corner and set its diameter. **Review change** renders the middle frame with space for the title. Position and mask remain editable on the new layer. Keep the existing audio or replace part of an independent audio clip with the new video's sound. Edit the wording at the same time and undo the whole change in one step.
- Declarative edit plans compiled to ffmpeg steps, delivery checks and contact sheets. Export a cut as FCP7 XML and EDL or transfer it to Prospero's Editing module. Editing also provides multitrack timelines, multicam, subtitles, transcript-based cuts and revision-checked timeline text.
- The common workspace transfers a generated cut into an editing project and records the source and destination revisions. See [docs/STUDIO.md](STUDIO.md).

**Control and safety**
- Lineage records settings and inputs for generated assets. “Reuse recipe” runs the recorded settings again and “Vary seed” changes the seed.
- Workflow VRAM estimates and render pools use the physical GPU for each backend. Jobs that cannot be admitted can wait in `waiting_gpu` with a reason. The header shows GPU, VRAM, temperature, RAM and CPU.
- Trash can restore deleted assets and projects. Backends shows which backends were resolved, and Assistant activity shows logged Generation agent calls.
