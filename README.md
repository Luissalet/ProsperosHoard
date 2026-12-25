<img src="app-icon.png" width="96" alt="">

# Prospero's Hoard

A local media studio that drives your ComfyUI, ffmpeg and a local text-to-speech engine to make consistent characters, photocards, album art, music videos and narrated shorts, by hand or entirely over MCP.

[Español](README.es.md) · [Quick start](#quick-start) · [Connect to Faustus](#connect-it-to-faustus) · [MCP reference](docs/MCP.md) · [Voice studio](docs/VOICE.md)

## What it is

Prospero brings image, audio and video production into one workspace. It keeps the cast, media, jobs and edits together so a person or an agent can pick up a production where it left off.

Generation and rendering run as queued operations with recorded recipes. `@Name` inserts a cast member's description into a prompt, generated assets retain their settings and inputs, and songs can be analysed and cut on the beat with ffmpeg.

The studio uses FastAPI, React, SQLite, and CPU and GPU workers. Hoard Link resolves media backends such as ComfyUI, Faustus TTS and Piper. Features that need a language or vision model use the global model configured in [Faustus](https://github.com/Luissalet/Faustus). Every screen is in English and Spanish.

Typical uses:

- An independent musician imports a finished single, lets the beat tracker find tempo and sections, times the lyrics, and gets a cover, a lyric card and a 9:16 video cut on the beat.
- A writer or game designer sets a look prompt and a canonical reference for each character, then uses `@Iris` and `@Mika` to guide their likeness across shots.
- A local model in Faustus asked for "a teaser for the single" calls the studio tools, gets short ids back and looks at a picture only when it asks for one.
- Someone who explains things types a topic and gets a narrated vertical short: script, voice-over, word-by-word captions, stock or generated pictures and a music bed that ducks under the voice.
- A ComfyUI user imports their own UI-format workflow, gets it converted and checked against the live node list, and generates with it from then on with lineage.

## What it does

- **One studio.** Generation and Editing share the project, the jobs list (including exports and transcripts) and the cast. In Editing, **From another app** turns a presentation, an article, a recording, photos or a table into an editable cut; when the source changes, the card and the editor say so and show what would change.
- **Projects and cast.** Characters, places, objects and styles with their reference images. `@Name` puts someone in a prompt, **Choose from the world** brings a character, place or object kept in another app and its card says when it has changed there, and the character kit draws a model sheet, prepares a dataset and trains an adapter.
- **Images.** Text to image, edits with references, regional edits, enlarging, background removal, reframing and pose or depth maps, with the models you have in ComfyUI. Your own ComfyUI workflows can be imported and checked.
- **Video.** Image to video, enlarging a clip to 1080p, lip sync, retakes of a stretch, edits from an instruction, graphic shots drawn by code, HTML animation, website walkthroughs and the trailer of a chapter.
- **Audio and voice.** Beat detection, timed lyrics, stem separation, songs, voices from several engines, audiobooks and dubbing.
- **Design.** Photocards, covers, posters, lyric cards and thumbnails, rendered without a browser.
- **Productions.** A whole music video, a narrated short or a film from an idea (also with no narrator, told by pictures and sounds), with checkpoints, shots that can be redone one by one and an automatic review.
- **Editing.** Multitrack timeline, cuts on the beat, subtitles, multicam, cuts from the transcript, numbered versions of each export and interchange as FCP7 XML and EDL.
- **Proposals.** What an agent proposes waits above the timeline, or on the shots and lines of a short or film, until you keep or discard it, one by one or all at once, with undo. On a montage, with a change focused in that list, A keeps it, X discards it, J and K move to the next and previous one and Z undoes.

Every function, with its steps, settings and limits, is in [docs/FEATURES.md](docs/FEATURES.md).

## Models

**Krea 2 Turbo** is an optional text-to-image preset in Clips → Image. Choose it for an eight-step render with Euler, CFG 1 and a positive prompt. The preset leaves Auto and the project default unchanged. Select a different engine for references or negative prompts. It requires a ComfyUI CLIPLoader with `krea2` support and these files — `krea2_turbo_int8_convrot.safetensors`, `qwen3vl_4b_bf16.safetensors`, `qwen_image_vae.safetensors`. The image engine list reports missing dependencies. Use dimensions divisible by 16, between 256 and 2048 pixels per side.

Nothing is bundled. Prospero uses whatever is installed in your ComfyUI and reports what is missing.

| Family | Used for |
| --- | --- |
| MOSS-Image SFT (int8) and 8-step LoRA | Anime, illustration and painted backgrounds. Needs ComfyUI 0.42 or later. [Files](docs/MCP.md#moss-image) |
| Qwen-Image 2.1 Turbo (int8) | Text to image and reference edits in 8 steps |
| Qwen-Image 2.1 (int8) | Prompt-guided images, in-image text, multi-reference identity |
| FLUX.2 klein 4B | The same set and characters from one picture to the next: 1 to 4 references, 4 steps. [Files](docs/MCP.md#flux2-klein) |
| FLUX.1 schnell / Kontext dev | Fast drafts / single-reference edits |
| SDXL, SD 1.5 | Image workflows using installed checkpoints, including low-VRAM drafts |
| Wan 2.2 (TI2V 5B, I2V 14B, S2V, Animate, Fun VACE, Bernini-R), Wan 2.1 InfiniteTalk, SVD, LTX 2.3 | Image-to-video, lip sync, motion transfer, retakes, clip edits |
| ACE-Step 1.5 | Song composition with vocals |
| Real-ESRGAN x4, Text2HD x2, NomosWebPhoto x4, BiRefNet | Default upscale, text and scans, web photos, background removal. [Optional model files](docs/MCP.md#upscale-models) |
| SDPose whole body, Depth Anything 3 | Pose and depth maps |

Workflow preflight shows where each file goes under ComfyUI's `models/` folder. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). VRAM requirements depend on the workflow, hardware and settings.

## Quick start

Requirements for a source checkout include Python 3.11+ (3.13 recommended) and Node.js 22.13+ for both clients. Install ffmpeg and ffprobe for media features. `imageio-ffmpeg` provides a fallback for ffmpeg. Model-backed generation uses a configured backend such as ComfyUI. `--demo` uses a procedural substitute for ComfyUI. See [docs/STUDIO.md](docs/STUDIO.md) for optional editing engines, analysis and browser rendering.

```
git clone https://github.com/Luissalet/ProsperosHoard.git
cd ProsperosHoard
```

**Windows.** Double-click **`Iniciar Prospero's Hoard.cmd`** or run `scripts\start.ps1`. The launcher sets up `.venv`, installs the pinned dependencies and the package in editable mode, builds both clients when needed and opens http://127.0.0.1:8815. **`Detener Prospero's Hoard.cmd`** stops the app. Manual steps follow.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.venv\Scripts\python.exe -m pip install -e . --no-deps
.venv\Scripts\python.exe scripts/build_studio_assets.py
.venv\Scripts\python.exe -m prosperos_hoard            # real data in .\data
.venv\Scripts\python.exe -m prosperos_hoard --demo     # demo data in .\data-demo
```

**Linux / macOS.**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-lock.txt
.venv/bin/python -m pip install -e . --no-deps
.venv/bin/python scripts/build_studio_assets.py
.venv/bin/python -m prosperos_hoard --demo --no-browser
```

Use `--port` to change the default port (8815), `--data-dir` or `PROSPERO_DATA_DIR` to select a data directory, and `--no-browser` to skip opening a tab. A source checkout defaults to `data/` and `--demo` defaults to `data-demo/`. An explicit `--data-dir` takes precedence. `/api/health` reports `"service": "prosperos-hoard"` and module status. `PROSPERO_ALLOWED_HOSTS` adds accepted Host names to the loopback listener.

Generation (`/generation/`) and Editing (`/editing/`) sleep until you use them: opening their page or calling one of their tools starts them. Work left unfinished does not resume by itself. **Modules** stops them to free memory. Opening Generation for the first time with an empty demo workspace seeds a five-member group, portraits, stage shots, a cover, photocards, a synthetic 30 s song with timed lyrics and an auto-cut timeline. To use ComfyUI, set its URL in Settings or use the resolver's loopback default at `127.0.0.1:8188`. `PROSPERO_COMFY_TIMEOUT_S` overrides the ComfyUI job timeout.

## Connect it to Faustus

Prospero declares its [Faustus connector](faustus-plugin.json) at port 8815. In Faustus, open **Connectors > Nearby apps > Add** with Prospero running. The manifest starts `python -I -m prosperos_hoard.mcp_server` over stdio using the configured Python. The Faustus button opens the shared copilot with the current project context. Configure Faustus in Settings or `<data-dir>/backend.json`. `HOARD_FAUSTUS_URL` overrides the shared endpoint and `PROSPERO_FAUSTUS_URL` overrides the copilot endpoint.

### MCP tools

Tool discovery works before either module is enabled. Results generally return IDs and summaries. Use `studio_show` to inspect media or `include_image=true` on calls that support image previews. The table highlights common tools. See the [native MCP catalogue](prosperos_hoard/studio_mcp_catalog.json) for registered names and [docs/MCP.md](docs/MCP.md) for call details.

| Group | Tools |
| --- | --- |
| Status and services | `studio_status`, `studio_services`, `studio_service_start`, `studio_service_stop`, `studio_gpu_memory` |
| Projects and cast | `studio_projects`, `studio_create_project`, `studio_project_update`, `studio_delete_project`, `studio_cast`, `cast_import_character`, `studio_project_brief` (the project card as Markdown), `studio_family_references`, `studio_project_from_reference`, `studio_project_publish` |
| Modules and audiovisual projects | `studio_modules`, `studio_module_set`, `audiovisual_objects`, `audiovisual_projects`, `studio_project_create`, `studio_project_transfer`, `video_export` (the finished MP4 of any video), `clip_from_image`, `video_from_thing` (a video from anything of another app), `video_update`, `video_sources` |
| Proposals | `proposal_open`, `proposal_add`, `proposal_ready`, `proposal_list`, `proposal_get`, `proposal_decide`, `proposal_undo`; the writes of a session with an open proposal are kept apart |
| Images | `studio_generate_image`, `studio_edit_image`, `studio_image_compare`, `studio_regional_edit`, `studio_review_character_key`, `studio_outpaint`, `studio_reframe`, `studio_prompt_enhance`, `studio_cinema`, `workflow_preflight`, `studio_import_app` |
| Video and clips | `studio_video_engines`, `studio_animate`, `studio_retake`, `studio_clip_edit`, `studio_interpolate`, `studio_upscale_clip`, `studio_review_clip`, `studio_video_frames`, `studio_spaces`, `studio_graphic_shot`, `studio_graphic_render`, `manim_*` |
| Audio and voice | `studio_compose`, `studio_analyze_audio`, `studio_time_lyrics`, `studio_stems`, `studio_voice`, `voice_*` (engines, create, list, speak, transcribe, audiobook, dub, retake words) |
| Design | `studio_design`, `studio_photocard_set`, `studio_board`, `studio_style_cards` |
| Timeline and render | `studio_timeline`, `studio_render`, `studio_export_timeline`, `studio_canvas`, `studio_style_profile_*`, `studio_production_reference_impact`, `studio_production_finishing`, `production_export_lumiere` |
| Productions | `studio_text_trailer` (the trailer of a chapter), `studio_text_picture` (its poster or its illustration), `studio_production*`, `studio_scene*`, `studio_video_plan`, `studio_video_from_plan`, `studio_animatic`, `studio_layer_shot`, `studio_sound_effect`, `studio_qa_run`, `studio_qa_report`, `studio_recipe_*`, `studio_recipes_list`, `production_from_storyboard`, `production_treatment_draft`, `production_storyboard_sheet`, `studio_short_create`, `studio_director`, `studio_director_catalog`, `studio_stock_search` |
| Dossier handoff | `production_receive_dossier`, `production_discard_dossier`, `studio_register_piece` |
| Plans and continuity | `edit_plan`, `edit_run_plan`, `edit_plan_delete`, `edit_verify`, `edit_contact_sheet`, `continuity_*` |
| Editing module | `timeline_edit`, `timeline_text`, `timeline_apply_text`, `text_cut`, `multicam_*`, `subtitles_*`, `html_motion_*`, `media_enhance`, `clip_enhance`, `enhance_benchmark` |
| Character kit | `studio_character_art` (the full-length portrait, with what you ask of it), `studio_character_sheet`, `_dataset`, `_train`, `_adapters`, `_takes`, `_pack`, `_library` |
| Web video | `brand_scan`, `promo_from_url`, `contact_sheet`, `website_walkthrough`, `studio_qr_video`, `studio_qr_verify`, `studio_qr_report`, `studio_explainer`, `studio_spatial` |
| Assets and jobs | `studio_assets`, `studio_show`, `studio_lineage`, `studio_asset_update`, `studio_import`, `studio_download_media`, `studio_delete_assets`, `studio_trash`, `studio_jobs`, `studio_job`, `studio_cancel_job`, `studio_retry_job` |

For a standalone stdio client, use absolute paths to the checkout and its Python environment (`.venv/Scripts/python.exe` on Windows). `PROSPERO_URL` must be a loopback URL and defaults to `http://127.0.0.1:8815`.

```json
{"mcpServers": {"prosperos-hoard": {
  "command": "/path/to/ProsperosHoard/.venv/bin/python",
  "args": ["/path/to/ProsperosHoard/prosperos_hoard/mcp_server.py"],
  "env": {"PROSPERO_URL": "http://127.0.0.1:8815"}}}}
```

The end-to-end procedure an agent follows is in [skills/idol-production/SKILL.md](skills/idol-production/SKILL.md). The app also carries skills from the family library for agents that connect to it.

### The Hoard family

**Family addresses.** The Hub opens projects, productions, assets, cast members, spaces, timelines, boards, editing projects and render previews at their detail views. The entry view highlights the item opened. The project brief provides **Copy address**.

**Materials.** Prospero shows the Hub its videos, projects, assets, characters, cuts, canvases and boards with a preview, also while its modules sleep. A video leaves as MP4, SRT or a Markdown script; a character, with its look and portrait. It takes text (a narrated short or a project brief), pictures, sound and video (a new edit or a project library), web addresses (a recorded walkthrough) and characters from other apps. Presentations, articles, documents, recordings, tables and recipes also become an edit that follows its source.

**Central memory.** Add a family reference when creating a project to search the index and keep the selected source's address in the brief. Project and completed production details have **Related across the family**. The project brief can publish the project's title, address and counts to the index. The manifest's `x-knowledge` block tells the central memory what this app knows: it writes `project`, emits `prospero.job.done`, `prospero.job.failed` and `lumiere.job.done`, and its catalog may read the `assets`, `characters`, `projects` and `style_presets` tables without their free-text columns (see the Hub's docs/KNOWLEDGE.md).

- **Shared agent contract.** `GET /api/agent/tools` lists the HTTP tool catalogue. `POST /api/agent/call` accepts `{name, arguments, reason}` with a Prospero bearer token. Set `PROSPERO_TOKEN` or `PROSPERO_TOKEN_FILE` for the MCP adapter when needed, and `HOARD_AGENT_ID` and `HOARD_AGENT_SESSION` to identify writes. To undo supported Generation writes by session, preview with `POST /api/agent/undo` and `dry_run: true` before confirming. See [accountable agents](docs/MCP.md#accountable-agents) for scopes and exceptions.
- **Shared backends.** Hoard Link resolves ComfyUI and speech backends. Link downloads use Links Hoard with yt-dlp as a fallback. Speech-to-text is a shared family service: the Hub picks its provider (Boltagon's Hoard first, Funes's Hoard still accepted as the older provider) and each transcript says in `via` who made it; without the Hub it runs here. Generation can start a configured ComfyUI service on demand when autostart is enabled.
- **Job events and notices.** Renders, songs, clips and productions emit `prospero.job.*` events; productions that need a take, the animatic or a review notify through the family hub (**Settings > Production notices**: `auto`, `hub` or `off`).
- **GPU lease.** GPU jobs use the Hub lease when available, alongside local VRAM checks. `PROSPERO_GPU_LEASE=0` disables the Hub lease.
- **Cut handoff.** `production_export_lumiere` writes FCP7 XML and EDL. When Prospero's Editing module is enabled, the tool imports the cut as a local editing project and returns its URL for the client to open. The export files remain available if the import fails.

## Characters that stay the same

1. **Canonical**: one good image of the character.
2. **Model sheet**: the canonical redrawn from set views, each landing in the dataset with a caption.
3. **Dataset**: add the best takes, fix captions, watch the readiness report.
4. **Training**. Pick a configured trainer for the rendering engine. Prospero attaches the resulting adapter and loads it for an `@Name` mention when the adapter is enabled, installed and matches the workflow.
5. **Takes**: score identity, keep the good ones, reject drifted ones, promote a better canonical.
6. **Pack / library**: export a `.hoardchar` or save a version to the library and cast it into any project or use it as a recipe's lead.

Training runs a separate trainer program, configured under `training` in `data/backend.json` (`--demo` configures a fake one). Details: [docs/CHARACTERS.md](docs/CHARACTERS.md).

## A real production

<details>
<summary>A real production: an invented single, from cover to 9:16 and 16:9 cuts</summary>

The example single was composed with ACE-Step, cast with a consistent lead, and produced as a twelve-shot music video with Wan clips, a photocard set, a cover and two cuts.

![Album cover: the lantern head close-up with the title set in Prospero's typographic layer](docs/media/farol/cover.jpg)

<p><img src="docs/media/farol/clip-over-shoulder.gif" width="32%" alt="Wan clip: over the shoulder, standing still under the closer lamp, slow push-in">
<img src="docs/media/farol/clip-lantern.gif" width="32%" alt="Wan clip: the candle flame flickering inside the lantern, raindrops on the paper">
<img src="docs/media/farol/clip-fingers.gif" width="32%" alt="Wan clip: long paper fingers curling over the stairwell rail"></p>

![The best still of each of the twelve shots: the lead is the same creature in every one](docs/media/farol/stills.jpg)

![The photocard set: five idol looks, fronts and backs](docs/media/farol/photocards.jpg)

![Frames of the 9:16 cut with the horror karaoke captions](docs/media/farol/cut-9x16.jpg)

![Frames of the 16:9 cut: the story follows the lyric, section by section](docs/media/farol/cut-16x9.jpg)

</details>

## Privacy and security

The app listens on `127.0.0.1` and checks `Host` and `Origin`. It contacts configured services for features such as text and vision, generation and speech. On-demand downloads include voices, stem separation dependencies, linked media and stock footage. File imports by path are limited to the home folder, the studio inbox and configured import roots, with media type checks. Library media is served by asset ID. Settings redact the Faustus token stored in `<data-dir>/backend.json`. Voice cloning uses a supplied reference and a configured engine.

## Known limits

- The QA director's checks are heuristics; its bible, prompt and reference scores need a vision model, and picking the final take by ear is still yours.
- A recipe abstracts the lead's name, look and palette; shot prompts that describe the old lead's props are listed as warnings, not rewritten.
- Lyric auto-timing is an estimate from the song's structure; re-time by ear in **Audio > Lyrics timing** or import an aligned LRC. Section labels are "section A/B" with an energy level; very fast songs are reported at half time.
- Replay reuses the recorded settings, models and inputs where available. Output can vary with the backend, model versions and execution settings.
- Generation's timeline is edited at clip level. Its colour grades use filters. Graphic shots use Pillow and bundled fonts without complex-script shaping.
- Drafting a short from a topic requires Faustus's configured global text model. Review the script before using it. Shorts export a rendered file and publication metadata.

## Project layout

| Path | Contents |
| --- | --- |
| `prosperos_hoard/` | Backend: API, job workers, ComfyUI driver, design, audio, timeline, video, voices, productions, recipes, MCP adapter, vendored `hoard_link`, native editing modules |
| `frontend/` | React studio interface |
| `editing_frontend/` | Editing client |
| `native/` | Incorporated native editing code |
| `skills/` | Procedures for connected agents |
| `docs/` | Architecture, API, MCP, voice, characters, studio, timeline text, style profiles and more |
| `scripts/` | Launchers, screenshot capture, asset build |
| `tests/`, `editing_tests/` | Test suites |
| `data/` | Your data (database, assets, settings, token); git-ignored |

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the architecture and data model, and [docs/API.md](docs/API.md) for the HTTP reference.

## Development

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m pytest editing_tests
.venv\Scripts\python.exe scripts/build_studio_assets.py
```

On Linux/macOS use `.venv/bin/python`. Tests use fake media backends and voice engines for isolated runs. CI runs backend tests on Ubuntu and Windows with Python 3.11–3.13 and builds the Generation frontend on Ubuntu with Node.js 22.

## License

MIT, see [LICENSE](LICENSE). Bundled fonts keep their own licences: SIL Open Font License (`prosperos_hoard/fonts/*/OFL.txt`), except Special Elite (Apache License 2.0). Third-party notices are in [NOTICE](NOTICE).
