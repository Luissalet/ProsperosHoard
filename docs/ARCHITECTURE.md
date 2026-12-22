# Architecture

## Modules

```
prosperos_hoard/
  __main__.py      CLI: --port, --data-dir, --demo, --no-browser; uvicorn on 127.0.0.1
  api.py           FastAPI app: shared guard (hoard_link.guard), JSON errors, /api/agent/* (compact,
                   logged) and the richer UI routes, SPA serving
  engine.py        the business logic behind every route (no FastAPI imports)
  store.py, db.py  SQLite (WAL, per-thread connections, schema v2 with in-place upgrade)
  jobs.py          JobQueue: GPU worker(s), one CPU worker, one orchestrator worker
                   (production jobs), cancel, VRAM waits
  productions.py   a whole production as one resumable pipeline: spec, stages,
                   per-item checkpoints and lineage in data/productions/<slug>/,
                   "change shots", REPORT.md, and reading the production
                   script's own state.json
  recipes.py       recipe export (lead -> {lead} casting slot), list/get, and
                   filling the slot to start a new production
  animatic.py      the animatic: the final cut's cut points from the stills only,
                   Ken Burns + crossfades, 720p renders per aspect, plan.json
  motion_graphics.py  code-rendered graphics: grammars (kinetic_lyrics, title_card, lower_third,
                   outro_card), look/motion resolution, exact text boxes, Pillow frames
                   piped to ffmpeg (H.264 clips, alpha overlays); deterministic, no GPU
  graphic_shots.py glue between productions and the renderer: look resolution (shot > card >
                   production > lead), poster stills, lines from the lyrics, QA input
  qa.py            the QA director: model-free checks (numpy/Pillow/ffmpeg), vision
                   scores through Hoard Link, the retry policy with targeted fixes
  shorts.py        narrated shorts: a production kind of its own (script by the LLM or
                   given, narration with word times, music, stock/generated pictures,
                   optional Wan clips, mix, captions, renders, publish text)
  director.py      directed films: the shot list, the direction, edits shot by shot, the run
  wordless.py      what a film without a narrator adds to it: seconds, sounds, motion per shot,
                   the brief for the language model, the title card
  sound_kit.py     sound effects and ambiences written in code (numpy/scipy), found by name or by
                   words, and the mix of a film's cues, ambience, music and silences
  layer_shots.py   shots animated from stills on the CPU: layers, keys, swings, shakes, dust,
                   camera, iris, held drawings; deterministic
  stock.py         Pexels/Pixabay search, file choice, download and import with credits
  soundtrack.py    voice + music bed with sidechain ducking, -14 LUFS (ffmpeg)
  comfy_driver.py  workflow templates, custom workflow import/validation, parameter map,
                   /object_info pre-flight, checkpoint resolution, template hash
  workflows/       API-format *.json + *.params.json per built-in template, plus
    convert.py     UI-format -> API-format converter (see "Workflow conversion") and
                   validate_values(): the checks ComfyUI's /prompt runs
  backend.py       wrapper around the vendored Hoard Link: ComfyUI client on Hoard
                   Link's loop, free VRAM, "free ComfyUI memory", import folders,
                   overrides in data/backend.json, MusicBackend adapters
  family_api.py    the one module besides api.py that knows FastAPI for the family: the shared catalogue and call routes
                   (built from the per-tool routes, placed before the catch-alls), the four family tool routes, settings
  family_tools.py  export to Lumiere, cast import, storyboard to production draft, TTS (pure logic)
  family_settings.py  notify.via / notify.language in data/family.json
  jobevents.py     prospero.job.* events (throttled progress) and the production notifier (through the hub only)
  gpu_lease.py     the hub's GPU lease around GPU-lane jobs, PROSPERO_GPU_LEASE=0 to opt out
  hoard_link/      vendored shared model-backend resolver (see VENDORED.txt, never edited)
  design.py        Pillow layout renderer (rect/gradient, image with blur, text with
                   columns, holo, grain, vignette, frame, badge, qr placeholder),
                   blends, bleed
  templates.py     the 7 named layouts, their variants ("night" = horror look) and
                   their field contract
  fonts/           5 bundled OFL families + Special Elite (Apache 2.0)
  audio.py         ffmpeg decode/probe, waveform, onset envelope, tempo, beat tracker,
                   downbeats, sections, LRC, lyric timing from [Section] tags + bars
  voices.py        Piper (curated voices, atomic download) and Faustus TTS via Hoard Link
                   for character narration (studio_voice) - unrelated to the voice studio below
  voice_engines.py registry of pluggable TTS/STT engines (optional-import, install hints,
                   never downloads a model on its own); see VOICE.md
  voice_lab.py     voice library: sample processing (trim, loudnorm), quality check, storage
  voice_pipelines.py long-form narration: chapters/sentences, per-chapter synthesis job,
                   ffmpeg assembly (mp3/m4b), SRT/LRC export
  dubbing.py       dub pipeline: extract, transcribe, translate (Hoard Link; literal/reflect/adapt),
                   plan, synthesize, time-fit (audio, or smart with video retime), QC, mix/mux;
                   per-segment re-run
  video_retime.py  slow stretches of a video (and its audio) down: chunk timeline, time mapping,
                   batched ffmpeg trim/setpts + concat; used by dubbing's smart fit
  dub_plan.py      dubbing plan and QC, pure functions: spoken-length estimate per language,
                   slot/class per line, LLM shortening of lines that cannot fit, WER/CER check,
                   fit_strategy (gap, audio, picture split)
  timeline.py      auto-cut, edit validation, clip updates, compact view (pure Python)
  video.py         ffmpeg command builders, ASS subtitles and escaping, renderer,
                   animated WebP -> mp4
  procutil.py      subprocess helpers (over hoard_link.proc): CREATE_NO_WINDOW on Windows, UTF-8, tree kill
  mcp_server.py    standalone stdio MCP adapter (stdlib + httpx + mcp only)
  devtools/        fake_comfy.py (procedural ComfyUI stand-in), demo_seed.py (--demo data)
frontend/          React 19 + Vite + TypeScript UI, built to frontend/dist
```

`api.py` stays thin: each operation (`op_generate`, `op_timeline`, ...) is a
small function used by both the agent route (compact result, logged in
`agent_calls`) and the UI route (full rows). `mcp_server.py` never imports the
package; the MCP protocol test spawns it over stdio against a live server, so
it proves the HTTP surface alone is enough.

## Data model

One SQLite file, `<data>/prosperos.sqlite3`, WAL mode:

- `projects` (name, brief, cover asset)
- `assets` (kind image|video|audio|lyrics|font, name, file path relative to
  the data folder, mime, size, duration, thumbnail, waveform, cached audio
  analysis, tags, rating, favourite, notes, source
  import|generated|derived|rendered, `recipe_json`)
- `characters` (role, bio, prompt, negative, palette, references, canonical
  reference, voice), `groups` (ordered member ids, logo, colours)
- `style_presets` (6 built-in, refreshed on start-up; project presets possible)
- `boards` (ordered `{asset_id, note}` items), `timelines` (aspect, fps, size,
  song, `tracks_json`, `finishing_json` - colour grade/grain/vignette/
  letterbox/glitch/lyric style, added in schema v3 with an in-place `ALTER
  TABLE` on older databases)
- `jobs` (type, lane gpu|cpu, params, state, progress, message, outputs, log
  excerpt, cancel flag, timestamps), `agent_calls` (tool, arguments summary,
  duration, ok, error)
- `studio_voices` (schema v5): a saved voice-studio voice - engine, an
  optional processed sample path, language, whether it was cloned from a
  sample, a reference transcript, a quality report, named presets, tags

A **recipe** for a ComfyUI asset holds `operation, backend, template,
template_hash, checkpoint, params` (every friendly parameter written into the
workflow, including the seed), `input_asset_ids, elapsed_s, job_id,
created_at` and for re-runs `derived_from, rerun`. Re-running it builds the
same workflow graph, so the same backend returns the same image (the test uses
the deterministic demo backend and compares pixel hashes).

Files under `<data>/`: `assets/`, `thumbs/` (WebP 512), `voices/` (Piper),
`voice_studio/voices/<voice>/sample.wav` (processed voice-library samples),
`voice_studio/audiobooks/<job>/` and `voice_studio/dub/<job>/` (per-job
work directories: chapter/segment files, the manifest a dub job's
per-segment re-run reads back), `workflows/` (imported workflows), `inbox/`
(always-allowed import folder), `tmp/` (render and upload scratch),
`logs/app.log` (rotating), `backend.json` (overrides and the Faustus
token), `fake_comfy/` in demo mode.

## Productions and recipes

A **production** is `data/productions/<slug>/state.json`: a `spec` (the
lead - a character id or a name and look -, an optional reference sheet,
the world look and negative, the song, every shot with its prompt, seed,
variants, `clips` and `motion`, photocard looks, album designs, and the cut:
aspects, qualities, auto-cut options, a storyboard of shot keys per section,
finishing), `settings`, and the progress: `done[stage]`, the sub-jobs in
flight (`partial[stage].pending`), `timings` and a `lineage` log. Shot keys
are `"3"` (shot 3's chosen still) and `"3v2"` (its second variant, used for
a second clip).

`productions.Run` walks `STAGES` (character, song, frames, lyrics,
animatic, clips, photocards, album, timeline, report) and skips what is done, so the same
job resumes after a failure, a cancel or a restart. It never talks to
ComfyUI or ffmpeg itself: GPU/CPU work goes through a `Studio` (in `api.py`
the same `op_generate`/`op_compose`/`op_render` the routes use; in the tests
a fake), queued as ordinary jobs, and the runner polls them - so frames and
clips spread over a render pool, show up in Jobs with their own progress,
and cancelling the production cancels what it queued. Synchronous steps
(cast, lyric timing, the auto-cut, designs) call `engine` directly. A shot
with the lead in frame is an edit from the lead's canonical reference
(`consistent=true`); the others are txt2img in the world look with the world
negative; a clip whose subject must stay still (`motion: "still"`) uses
Wan's stock negative without its stillness terms plus walking (the real
run's "FAROL walked" lesson).

Production jobs (`production`, and later `production_qa`) are stored on the
cpu lane but claimed by a dedicated **orchestrator** worker
(`jobs.ORCHESTRATOR_TYPES`): they only wait for sub-jobs, and waiting on the
cpu lane itself would deadlock behind the renders they queue.

A **recipe** (`data/recipes/<name>.json`, `prospero.recipe/1`) is a spec
with the lead abstracted: every string outside ids has the lead's name
replaced by `{lead}` (word-bounded, case-sensitive), its look by
`{lead.look}`, its negative by `{lead.negative}`, each palette colour by
`{lead.palette[i]}`, its bio by `{lead.bio}` and the title by `{title}`; the
`cast` block says what a slot needs and where it is used; `reusable` keeps
the source song and the stills/clips of the shots without the lead; and
`warnings` list prompts that still repeat words of the old lead's look.
`spec_from_legacy` reads a production script's `state.json` (numbered
steps, ids only) by taking each asset's own recipe: the shared suffix of
the shot prompts becomes the world look, `@Name` marks a lead shot, a
clip's input still tells which shot and variant it animates, and the cut's
storyboard is read back from the timeline's clips per lyric section.
`recipes.run_recipe` fills the slot (a character id from any project - its
canonical reference is copied into the new project - or an inline
description) and creates the production; reused assets are copied into the
new project with `copied_from` in their recipe.

## Animatic

`engine.auto_cut` is the auto-cut without storing a timeline;
`engine.timeline_auto` (the final cut) and `animatic.build` both call it
with the same song, lyrics and options (`spec.timeline.options`), so the
cut points are identical by construction - only the assignment differs:
each storyboard entry resolves to its clip for the final cut and to its
still for the animatic (a test checks the start times match). The animatic
then sets a crossfade into every shot (at most a third of either shot,
0.35 s) and keeps the Ken Burns move the auto-cut gives each still, and
`video.render_timeline` renders it with the `animatic` quality preset
(720p short side, `veryfast`, CRF 26) with the captions and the finishing
pass, one video asset per aspect (`recipe.operation = "animatic"`).
`animatic/plan.json` lists every cut (start, duration, shot key, still,
section), every shot (screen time, cuts, still, `will_be_clip`, the clips
still to render), unused shots, and the estimate: clips to render x 9.5
GPU minutes (and 1.75 CPU minutes per final render), from the real run's
timings, overridable with `settings.gpu_minutes`.

As a stage it runs after frames and lyrics; unless
`settings.animatic_autocontinue` or an earlier approval
(`review.animatic_approved`, set by `studio_production_continue`), the run
returns `awaiting_review` and the job ends - nothing holds a worker while
you watch. "Change shots" drops the animatic (and the approval), so the
next run remakes it and pauses again. `studio_animatic` (an `animatic` job
on the cpu lane) remakes it on demand, also for a scripted production.

## QA director

`qa.QA` checks one stage's outputs; `run_stage_with_policy` adds the
policy; `inline_hook` runs it after each stage of a production with
`settings.qa.enabled`; `run_qa` (`studio_qa_run`, a `production_qa`
orchestrator job) runs it on demand, for one stage, all of them, or some
shot keys.

| Check | How | Default threshold (`settings.qa.thresholds`, flat or per stage) |
| --- | --- | --- |
| flat | luminance standard deviation on a 384 px grey copy | `flat_std` 6 |
| noise | spread of neighbour differences / (sqrt 2 x spread): ~1 for white noise, far lower for shapes and gradients | `noise_ratio` 0.62 |
| edge band | an 8 px strip along each edge vs the strip next to it, per row/column; flagged when the median difference is high on almost every row (a natural edge differs only in places) | `band_delta` 38, `band_rows` 0.9 |
| exposure jump | mean luminance of every frame (160x90 grey via ffmpeg), largest change between consecutive frames | `exposure_jump` 30 |
| motion vs plan | mean absolute frame difference against the shot's `motion` (`still`/`move`) | `still_motion_max` 10, `move_motion_min` 0.4 |
| head cropped | photocard photos: background = median of the side borders, saliency = colour distance from it plus edges, the subject's top = the first row whose central band is salient | `headroom_min` 0.02 |
| lyric coverage | written lines (section tags and parenthesised ad-libs left out) matched to an imported/aligned LRC with difflib | `lyric_coverage` 0.85 |
| duration | song vs its plan, animatic and renders vs the song | `duration_tolerance` 6 % (at least 1 s) |
| vision scores | `Link.chat(images=[output, reference], capability="vision")`, JSON `{bible, prompt, reference, reason}` | `model_min` 6 |

A failing still first tries its other variants (the first that passes
becomes the shot's best, no GPU time); otherwise, and for clips and
photocard photos, it is regenerated through the stage's own function with
`seed + 7919 x attempt` and a targeted fix (`qa.fix_for`): noise on a lead
edit -> `strength` 1 (denoise 1, the "Qwen edits came out as noise" lesson);
an exposure jump -> another sampler and cfg - 1; motion where stillness was
asked -> the stillness negative and "stays perfectly still"; a frozen clip
-> "clearly visible motion" and the stock negative; a cropped head -> the
headroom framing. Up to `max_retries` (default 2); each attempt is a
`qa_retry` lineage entry with the reason and the fix, each give-up a
`qa_gave_up`, both in `REPORT.md`. On demand (`dry_run=false`) a change
invalidates what depends on it and re-queues the production. Without a
vision model (`Link.resolve("vision")` unresolved) every item's model check
says `"no vision model"`; a failing vision call is a skipped check, never a
failed production. A scripted production is checked read-only
(`productions.state_from_legacy`), its scorecard saved in its own
`state.json`.

## Graphic shots

A shot with `kind: "graphic"` is drawn by `motion_graphics.Renderer` (Pillow,
numpy, FreeType BASIC layout, one seeded `random.Random` per render) instead of
generated, so the same spec gives the same pixels. Spec time is seconds from the
window start; the duration is the shot's span, frame exact (`frame_count`).
The spec is `{grammar, mode, duration, seed, style, look, data, cues, safe}`.
The look resolves in this order: the shot's `look`, the shot's style card, the
production default (`spec.graphics` `{style, look}`), the lead's palette
(`look_from_palette`), the defaults.

- **Clip mode** (title card, kinetic lyrics, outro card): the shot goes through
  the normal machinery with a poster still as its picture (`asset_id`), so
  auto-cut, pinned spans and the animatic need no special case; then
  `timeline.inject_graphics` (called from `engine.auto_cut` with
  `options["graphic_shots"]`) turns those clips into `kind: "graphic"` clips with
  the spec and a `graphic_offset_s` (how far into the window the cut starts).
  `video._render_graphic_clip` draws them at the timeline's size and fps so the
  concat copy stays compatible.
- **Overlay mode** (lower third by default): the graphic goes to a `graphics`
  timeline track; `video._render_overlay_track` renders the whole track as ONE
  alpha video (qtrle, PNG-in-MOV as a fallback) laid over the cut in the mux
  (finishing, then overlay, then the ASS captions). Captions under a graphic that
  suppresses them (kinetic lyrics by default) are dropped
  (`video.drop_covered_captions`).
- **Style cards** are `style_presets` rows (schema v12 adds `technique`,
  `palette_json`, `motion_json`, `signature_transition`, `quality`, `pitfalls`,
  `typography_json`); the four built-in music-video cards are re-seeded on
  every start and read-only; custom cards are plain CRUD in `Store`.
- **QA** (`qa.py`, stage `graphics`, not retryable because nothing is
  regenerated) measures the exact text boxes of each frame the renderer would
  draw: `text_clipped`, `outside_safe`, `text_in_subtitle_band`,
  `text_truncated`, `no_lines`, `unknown_style`, `not_deterministic` (a second
  render hashed against the first), `bad_graphic`. No OCR.
- A render is a CPU job (`graphic_render`) with progress; `studio_graphic_render`
  / `POST /api/productions/{slug}/graphic-render` returns the asset.

Known limits: no complex-script shaping; a graphic clip is exported to NLE XML/EDL
as its poster still; the finishing's beat effects do not apply to graphic clips;
the alpha overlay is a working file.

## Narrated shorts

A short is a production with `kind: "short"` and its own stage list
(`state["stages"]`: script, narration, music, visuals, animatic, clips,
mix, timeline, report); `productions.run_production` hands it to
`shorts.ShortRun`, a `Run` subclass, so resuming, sub-jobs, cancelling,
lineage and the review pause are the same code. Everything outside the
app goes through the `Studio` facade, which for shorts adds `chat`
(Hoard Link's LLM), `synthesize` (a voice-studio spec through
`voice_lab`, or Piper/Faustus TTS through `voices`), `transcribe` (the
best installed STT with word timestamps, or `None`), `stock_keys` and
`stock_client`; `app.state.short_hooks` swaps any of them in tests.

- **Script**: the LLM is asked for one JSON object (title, description,
  hashtags, 5-9 segments of `{text, visual, query}` with the image prompt
  and stock keywords in English, the narration in the chosen language,
  about `duration_s` x 2.5-2.7 words); `parse_script_reply` tolerates code
  fences, `<think>` blocks and trailing commas. A given script is plain
  text (split with the audiobook sentence splitter into segments of one or
  two sentences, at most 28 words) or segments; missing prompts fall back
  to the narration and its longest words. `settings.script_review` pauses
  after this stage; `studio_production_continue` sets
  `review.script_approved`.
- **Narration**: one TTS call per sentence, resampled to 24 kHz and laid
  on one clock: 0.15 s lead-in, 0.22 s between sentences, 0.38 s between
  segments. Sentence and segment times are exact (where the audio went);
  word times start as a syllable-weighted estimate inside each sentence
  (`video.estimate_word_times`) and, when speech-to-text is installed, are
  replaced by `align_words`: `difflib` over accent- and punctuation-free
  words maps the heard timestamps onto the script's words (so the captions
  keep the script's spelling), and unmatched runs are spread between their
  matched neighbours; used when at least half the words matched.
- **Pictures**: `plan_shots` splits each segment's screen time (from its
  narration start to the next segment's, the first from 0 and the last to
  the end plus a 0.6 s tail) into shots of about `visuals.shot_s` (3 s, at
  least 1 s each). `shot_source` decides stock or generated per shot
  (`auto` = stock when a key is set; `mix` alternates; a segment may force
  one); stock searches once per segment (the variant seed rotates the
  results, a ref is never used twice, videos at least as long as the shot
  are preferred) and falls back to generating when nothing is found or a
  download fails. Generated stills are txt2img in the spec's look and
  negative with a framing that changes shot to shot (wide, medium,
  close-up...). `visuals.clips` animates the longest generated stills with
  Wan; only then is there an animatic (the stills on the same plan, 720p)
  and a review pause.
- **Mix**: `soundtrack.build_mix_filter` - the voice padded to the end, the
  music looped (`-stream_loop -1`), trimmed, `volume_db` down, faded in
  and out, then `sidechaincompress` keyed on the voice (`duck`
  light/normal/strong, or off), `amix`, `loudnorm` to -14 LUFS / -1.5 dBTP,
  44.1 kHz stereo AAC.
- **Cut**: the visual track follows the plan (cuts, or a 0.3 s crossfade at
  segment changes with `timeline.transitions: "crossfade"`), a stock video
  starts at a seeded offset, a Wan clip skips its still-frame opening, a
  still gets a Ken Burns move; `caption_clips` groups the words into
  captions of `captions.max_words` (3) and at most 22 characters, breaking
  after sentence punctuation and at pauses over 0.3 s, each with its
  `words`. The **`bold`** caption style (`video.build_ass`) writes one
  Dialogue per spoken word: the whole caption, the current word in yellow
  and 12 % bigger, Inter bold with a thick outline in the middle of the
  lower half. Lyric clips may now carry `words` (validated by
  `timeline.normalise_tracks`); without them, a karaoke `bold` caption
  estimates them.
- **Report**: `REPORT.md` (script with times, shots with their source and
  ref, sound, renders, stock credits, timings) and `publish.txt` (title,
  description, hashtags, `Footage:` credits), also in the compact view as
  `publish`.

`shorts.replace_script` (`studio_production_script`) swaps the script and
drops every stage after it except the music. `create_batch` makes
`count` productions of one brief with seeds `seed + 101 k`. Recipes, the QA
director, "change shots" and `studio_animatic` refuse a short with
`not_for_shorts`.

**Stock footage** (`stock.py`): `search` asks each configured provider
(Pexels `videos/search` / `v1/search` with the key as `Authorization`;
Pixabay `api/videos` / `api` with `key`), drops results whose shape does not
match the orientation, and reports a failing provider in `errors` while the
other still answers. `pick_file` takes the smallest file whose short side
reaches the render's (720 for previews, 1080 with a final), `fetch` streams
it (400 MB cap) into `data/tmp` and imports it with `recipe.operation =
"stock"` (provider, id, author and page, licence, query). The HTTP client is
injectable; the tests use `httpx.MockTransport`.

## Threads and processes

- uvicorn's event loop serves HTTP; sync route handlers run in its thread pool.
  Every thread gets its own SQLite connection (a single shared connection
  interleaved transactions between the pool and the workers).
- `JobQueue` runs two daemon threads, `job-worker-gpu` and `job-worker-cpu`,
  each taking the oldest `queued` job of its lane. A GPU handler that finds too
  little free VRAM raises `WaitingForResources`: the job shows `waiting_gpu`
  with the reason and keeps its place in the lane, retrying every 15 s for up
  to 30 minutes. Cancelling a queued or waiting job is immediate; a running
  handler stops at its next progress call (ComfyUI polling asks ComfyUI to
  interrupt, ffmpeg is killed).
- Hoard Link's sync facade owns a private event-loop thread; ComfyUI calls run
  there through `Backend.run_async()`.
- Shutdown: `app.state.shutdown()` stops the job workers (`JobQueue.stop()`), then
  `Backend.close()` closes the pooled ComfyUI clients and stops the link's loop
  thread. The server's lifespan runs it when uvicorn (or a `TestClient` context)
  exits, `python -m prosperos_hoard` calls it in `finally`, and it is idempotent.
  A daemon thread left alive at interpreter exit that logs or prints can abort the
  process on Windows (`_enter_buffered_busy`), so the tests check that no app
  thread survives (`tests/test_shutdown.py`) and `tests/conftest.py` stops every
  queue and backend a test built and warns about threads still alive at the end.
- On start-up, jobs left `running` or `waiting_gpu` by a crash go back to
  `queued` (restart recovery, tested).
- No `multiprocessing` anywhere; uvicorn runs the app object in-process with no
  reload or workers, so Windows' spawn start method is never involved.
- Child processes (ffmpeg, ffprobe) are started through `procutil` with
  `CREATE_NO_WINDOW` on Windows and UTF-8 decoding; `nvidia-smi` goes through
  Hoard Link, which does the same.

## Workflow conversion

ComfyUI saves what its editor shows (UI format: `nodes`, `links`,
`definitions.subgraphs`, widgets as positional `widgets_values`); `/prompt`
wants API format (`{id: {class_type, inputs}}`, every input a literal or a
`[node_id, slot]` link). `workflows/convert.py` walks the UI graph against an
`/object_info` (live, or the cached `data/comfy/object_info.json`):

- inputs are taken in schema order (required, then optional); a widget-typed
  input consumes the next `widgets_values` slot even when a link feeds it
  (the link wins), plus the UI-only `control_after_generate` slot after a
  seed; missing trailing "advanced" widgets fall back to their defaults
- a **dynamic combo** (`COMFY_DYNAMICCOMBO_V3`, e.g. `SaveVideo.format`)
  consumes its chosen option's own inputs next, emitted flattened as
  `format.codec` (recursively) - the server requires them
- **autogrow** sockets (`COMFY_AUTOGROW_V3`) are emitted under their own
  flattened names (`images.image_1`) when linked
- `PrimitiveNode` and `Reroute` resolve to the value or link they carry;
  bypassed nodes pass a same-typed input through, muted ones drop out;
  notes are skipped, and so are socketless UI widgets except the few the
  frontend still sends (`ImageCompare.compare_view` as `["", ""]`)
- a list-valued literal is sent as `{"__value__": [...]}` (the frontend's
  wrapping, so it is never read as a link); a combo with no saved slot and
  no schema default (the hidden legacy `SaveVideo.codec`) takes its first
  option, as the frontend's widget does
- **subgraph** instances are expanded in place (inner ids become
  `<instance>:<inner>`); a subgraph input is matched to the instance's socket
  by name, and an unlinked promoted widget takes its value from the
  instance's `widgets_values` (one per widget-typed subgraph input, in order)

`tests/fixtures/comfy/` holds the official templates of a real ComfyUI install
(comfyui-workflow-templates 0.11.68, ComfyUI 0.37) and, for each, the API
prompt the real frontend produced (`graphToPrompt()` in a headless browser);
`test_convert.py` requires the converter to match it input for input (only
seed values, which the frontend randomises, are not compared). The pre-0.37
ACE-Step export (`v0.34/`, saved with `SaveAudioMP3`) is kept as a
regression fixture.
`validate_values()` then runs what `/prompt` checks - required inputs
(dynamic-combo children included), links to existing output slots, combo
choices, number ranges - and `run_template` calls it on every workflow
before queueing; the fake ComfyUI rejects the same prompts the real server
would. Its catalog includes the Qwen-Image depth template's Union ControlNet
patch in `ModelPatchLoader.name` alongside the diffusion model, encoder and
VAE. A combo mismatch on a **model-file input** (`MODEL_FILE_INPUTS`:
`CheckpointLoaderSimple.ckpt_name`, `UNETLoader.unet_name`,
`CLIPLoader.clip_name`, `DualCLIPLoader.clip_name1`/`clip_name2`,
`VAELoader.vae_name`) gets its own `"model not installed: ... download it,
or choose one of: ..."` wording instead of the generic "is not available"
one, since that is a download away, not a broken workflow;
`comfy_driver.validate_against_object_info`'s `checkpoint_node` cross-check
(a single `CheckpointLoaderSimple`) gives the same friendly, pre-flight
version for SDXL/SD1.5/ACE-Step's checkpoints, with the installed list in
the message.

The built-in Flux/Kontext/Wan/ACE/Qwen-Image 2.1 templates were converted
this way and then hand-checked node by node; each `*.params.json` carries
its `defaults` (sampler, steps, cfg, size, fps, length) so no SDXL fallback
ever reaches a Flux, Wan or Qwen graph, and Kontext samples into an
`EmptySD3LatentImage` of the requested size (the reference still conditions
through `ReferenceLatent`). Qwen-Image 2.1's official templates additionally
use a `ResolutionSelector` (aspect-ratio preset + megapixel budget) that the
built-in templates replace with a literal, editable `width`/`height` on
`EmptyLatentImage`, and, for the edit template, a `ComfySwitchNode` whose
`switch` (the `custom_size` parameter) picks that canvas when `true` or
`TextEncodeQwenImage21`'s own reference-sized latent when `false` (the
default). Its `images.image_1..N` autogrow socket (1-10 references, the
first the edit target/main identity) is not fixed at build time: only
`image_1`/`image_2` ship in the template file, and
`comfy_driver.wire_reference_group()` adds or drops `LoadImage` nodes 3-10
and their `images.image_N` links at run time to match how many references
a call actually gives (`engine.run_template`'s `reference_group` spec key),
so the graph queued never carries an unused reference socket.

## Image engine choice

`engine.resolve_image_engine(object_info, requested)` turns a name of
`engine.IMAGE_ENGINES` into the engine a call actually gets: `auto` (the default,
everywhere) picks Qwen-Image 2.1 when both its node class
(`TextEncodeQwenImage21`) and a model file containing "qwen" are in
`/object_info`'s `UNETLoader.unet_name` list, else FLUX.2 klein when its
three files are there, else Flux schnell when a
"flux" checkpoint is installed, else SDXL, which - like Flux schnell -
always works, since both ship as built-in checkpoints/templates. An engine
requested by name that turns out not to be installed falls back the same
way, so a project already set to `qwen21` keeps rendering before the model
finishes downloading, instead of failing. `moss`, `moss_turbo`, `klein` and
`qwen21_turbo` are ready only when every file their template names is
listed (`engine.engine_missing`); a turbo falls back to its family and then
to `auto`. `engine.engine_family` is what the prompt, reference and adapter
code asks, so a turbo reads `<image1>` and loads LoRAs like the model it
was distilled from. On `auto`, `engine.preferred_engine` first looks at the
style preset: `defaults.engine` is the engine it was written for, used for
text-to-image when installed. MOSS-Image only draws from text, so
`engine.EDIT_ENGINE` sends its calls with references to the Qwen edit. `engine.ENGINE_TEMPLATES` maps
each engine to its `txt2img`/`edit` built-in template name;
`engine.generate_image` resolves this once per call (skipped entirely when
the caller names an exact `template`) and records which engine was used in
the asset's recipe (`image_engine`). The choice has two levels: a
project's own `image_engine` column (`auto` by default, set at
`studio_create_project` or `PATCH /api/projects/{id}`) and a per-call
`engine` parameter on `studio_generate_image`, which wins when given.
`consistent=true` character-consistency generation routes through the
resolved engine's `edit` template too (`engine.build_kontext_instruction`'s
`engine=` parameter phrases the instruction Qwen-Image 2.1's way,
addressing references as `<image1>`, `<image2>`..., or Flux Kontext's
"the reference image" otherwise).

## Rendering pipeline

1. Each visual clip is rendered to `clip_NNN.mp4` at the target size: images
   with a `zoompan` Ken Burns move on a 2x-scaled cover crop, videos trimmed,
   cover-cropped and padded with their last frame if shorter than the clip.
2. All-cut timelines are joined with the concat demuxer, listing clips by
   relative name. With any real transition, everything moves to the frame
   grid: each clip starts on the frame nearest its beat, is rendered a whole
   number of frames (`-frames:v`) plus the next overlap and one spare frame,
   and the clips are chained with `xfade` (each input pinned to the
   timeline's fps) at those exact starts - so cuts stay on the beat and the
   video keeps the song's length (float offsets drifting past frame-rounded
   clips used to end the chain early, silently).
3. If the timeline has a `finishing` config, its filters (colour grade
   `eq`/`colorbalance`/`curves`, `noise` grain, `vignette`, letterbox
   `drawbox` bars, downbeat `chromashift` glitches timed to the clips the
   auto-cut already marked as strong downbeats) are built into one `-vf`
   chain that runs on the whole joined cut, before the captions.
4. Lyrics become an ASS file (escaped: braces, backslash codes and newlines
   cannot inject tags or events; karaoke `\k` per word; the `horror` lyric
   style swaps in a condensed uppercase face that lights each word from
   fog grey to bone white as it is sung - weighted by syllables, within two
   bars - with a soft dark outline, a short fade and a per-line
   rotation/shear jitter seeded from the line text, sized from the short
   side and kept above the bottom fifth on vertical video). ffmpeg runs the final pass with the
   work folder as its cwd and `ass=lyrics.ass:fontsdir=fonts`, because the
   filter-graph parser treats the drive colon and the apostrophe of
   `C:\...\Prospero's Hoard\` specially.
5. The song is muxed with `-shortest`; progress comes from `-progress pipe:1`;
   stderr goes to a temporary file so it can never block the pipe.

## Audio analysis

Centred STFT frames, onset strength = positive log-flux summed over 40
log-spaced bands (so a kick counts as much as a broadband snare), minus a local
mean. Tempo = autocorrelation peak weighted by a one-octave log-normal prior
around 120 BPM, refined parabolically; beats = Ellis-style dynamic programming,
extended to the first and last onsets; BPM = regression slope of the beat grid.
Downbeat phase = the beat phase with the most low-frequency onset energy.
Sections: per-bar loudness and three band levels, boundaries at novelty peaks
(loudness change plus a quarter of the timbre change, at least 4 dB, two bars
apart), segments that sound alike share a letter, energy relative to the song.

## Decisions and deviations

- **Ken Burns** is `{zoom_start, zoom_end, pan}` rather than free start/end
  rectangles: it maps onto one `zoompan` filter.
- **No librosa**: a numpy/scipy tracker instead, because librosa's native
  chain is a risk on cp313 Windows; the tracker above is tested on click tracks,
  kick-and-snare patterns (90, 100 with hats, 120, 140 BPM) and the demo song.
- **Synchronous operations**: voice, import, analysis, design, photocard sets and
  timeline building return directly (each takes seconds at most); generation,
  edits, animation, renders and voice downloads are jobs. So are the voice
  studio's `audiobook` and `dub` pipelines and `install_voice_engine` (a
  `pip install` in the app's own interpreter, never run without the user
  asking); an audiobook or dub job re-run with the same inputs resumes from
  whatever chapters/segments already rendered instead of redoing them.
- **Voice engines are optional imports**: `voice_engines.py` checks
  installability with `importlib.util.find_spec` (cheap, no import) and only
  imports the real library inside a synthesis/transcription call, so a
  machine with none of them installed still starts instantly and reports
  clear install hints. See [VOICE.md](VOICE.md) for the pipelines themselves.
- **Default auto-cut pool** is the project's generated and imported pictures and
  clips; rendered designs (cards, covers, contact sheets) are used only when
  passed explicitly or through a board.
- **QR layer** renders a placeholder (no QR library pinned).
- **Polling, no SSE**: the UI polls `/api/jobs` (1.2 s while something runs, 5 s
  otherwise); agents use `studio_job(wait_s=...)`.
- **Hoard Link** is vendored byte for byte at the version in
  `hoard_link/VENDORED.txt`; only `backend.py` wraps it.
- **Import folders**: agents may pass paths, so imports are limited to the home
  folder, `data/inbox` and folders added in Settings, with symlinks and `..`
  resolved first and content checked against the extension.
- **Lyric timing is an estimate** (`studio_time_lyrics`): it reads the
  structure from the lyrics' `[Section]` tags and the song's bars, not from
  the vocals (no source separation or alignment model is in the dependency
  set); re-time it by ear in Audio > Lyrics timing.
- **`flux_kontext_edit` is single-reference only**: the official template's
  multi-reference image-stitching path is not exposed; `wan22_ti2v` is
  image-to-video only (a still becomes the start frame) - its pure
  text-to-video path (bypassing `LoadImage`) is not exposed either. Both are
  scope cuts, not converter limitations (the converter itself expands
  either path correctly).
- **Checkpoint resolution** (a style preset saying `sd_xl_base_1.0` finds
  `sd_xl_base_1.0.safetensors`) runs for `CheckpointLoaderSimple`-based
  templates; for every template, `validate_values()` checks every model file
  (UNet, text encoders, VAE included) against `/object_info` before queueing.
- **Finishing colour grades** are single-pass `eq`/`colorbalance`/`curves`
  approximations named for their look (teal-orange, sodium-night, bleach
  bypass), not a calibrated 3D LUT.
- **`include_image` defaults to false** on every MCP tool that can attach a
  picture: a text-only local model (e.g. behind llama.cpp) handed an
  `ImageContent` block mid-turn breaks; call `studio_show` explicitly, or
  pass `include_image=true`, once a picture is actually wanted.
- **Model edits** (`upscale`, `remove_background`) share the edit route but
  not the SDXL templates: `engine._edit_with_model` checks the model file
  against `/object_info` before anything is queued or waits for VRAM
  (`model_missing`, with the ComfyUI folder and the installed files), then
  runs `esrgan_upscale` or `birefnet_remove_background` through `run_template`.
  The graphs have no sampler, so the seed `run_template` injects is not mapped
  to any node; it is still recorded in the recipe. The upscale model works at
  4x and `ImageScaleBy` (lanczos) brings it to the asked factor
  (`scale_by = scale / 4`). When the source has any pixel that is not fully
  opaque, `esrgan_upscale_alpha` runs instead: LoadImage's MASK output
  (1 - alpha) goes into `JoinImageWithAlpha`, which resizes it to the upscaled
  image and computes alpha = 1 - mask, so a cut-out keeps its transparency
  rather than showing the background colours hidden under it. The cutout PNG is stored as ComfyUI wrote it, alpha
  included; only its library thumbnail and the `studio_show` picture are
  flattened onto the app's dark background, like every other transparent asset.
  The combo readers accept both schema shapes ComfyUI reports for a combo
  (`[[...]]` and `["COMBO", {"options": [...]}]`), since these two loaders use
  the newer one.
