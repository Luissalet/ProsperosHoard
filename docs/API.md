# HTTP API

The shared copilot exposes `GET /api/copilot/info`, `GET /api/copilot/panel.js`
and `POST /api/copilot/proxy`. The host uses the shared HoardLink relay for native
JSON, binary multipart and streaming Faustus requests, injecting its app/data-space
identity on the server. Conversation, history, draft and turn storage belong to
Faustus; the common `hub_copilot_request` MCP tool controls the same service.
The [native MCP catalogue](../prosperos_hoard/studio_mcp_catalog.json) lists
Generation, Editing and studio controls. Use the HTTP catalogue to check
routes and request schemas.

Spaces starter templates now include `character_outfit_motion`. Asset/cast
nodes accept optional `title` and `ref_role`; video node `seconds` controls real
workflow duration. Conflicting guides and excess image references return clear
validation errors. The existing `/api/agent/studio_spaces` and MCP tool expose
the same graph data and operations. See [MCP.md](MCP.md).

Base URL `http://127.0.0.1:8815`. The studio hosts the common home at `/`,
Generation at `/generation/` and Editing at `/editing/`. Generation routes
shown below also work at their original paths while the module is active.
Editing's native routes are below `/editing/api/`. Both modules start off.
Generation API errors are usually shaped as
`{"error": "<code>", "message": "<what to do>"}` with a 4xx or 5xx status (404
`not_found`, 400 for validation, 409 `<capability>_unavailable` when no
backend resolves, 413 `too_large` for an oversized body, 422
`invalid_arguments` for malformed bodies, 502 `backend_error` when
ComfyUI/Faustus failed a call, 503 `database_busy` when SQLite stayed locked,
504 `subprocess_timeout`). A write whose `Content-Length` is over the cap (the
media cap for the upload routes, 64 MB for everything else) is refused before
its body is read. Character-kit routes
raise `charkit.KitError`, `charpack.PackError` or `trainers.TrainingError`,
which all answer 400 with their own `code` the same way (e.g. `no_canonical`,
`bad_pack`, `trainer_unavailable`).

**Guard (every route, websockets too; `hoard_link.guard`):** the `Host` header must be `127.0.0.1`,
`localhost` or `[::1]` on this app's port (DNS rebinding), or a name in `PROSPERO_ALLOWED_HOSTS`; an `Origin` must pass the same rule (or be a Vite
dev origin); a cross-site request is refused unless it is a top-level navigation, and a form post is never accepted. A refused request
answers `403 {"error": "<message>"}`. Generation serves its own client with an SPA fallback.

## Editable subtitle tracks

`GET /editing/api/projects/{id}/subtitles.{fmt}` accepts `srt`, `vtt` or `ass`.
Use `title_track` with a text track ID and `expected_revision` with the current
project revision to [export the edited titles](TIMELINE_TEXT.md#exporting-one-text-track).
A stale revision returns 409. Omit `language` and `dual` for a title track.
Omitting `title_track` retains the normal transcript and translation exports.

## Agent routes (what the MCP tools call)

Compact, id-first results; every call is logged in `agent_calls`.

| Method | Path | Body / query |
| --- | --- | --- |
| GET | `/api/agent/studio_status` | - |
| GET | `/api/agent/studio_projects` | `?query&limit&offset` |
| POST | `/api/agent/studio_create_project` | `{name, brief?, image_engine?}` |
| POST | `/api/agent/studio_cast?project=` | `{action, kind, id?, name?, fields, force?}`; `action` is `list`, `create`, `update`, `delete`, `restore` or `deleted`; `kind` is `character`, `location`, `prop` or `group` (a place or an object is a cast entry with `element` set) |
| POST | `/api/agent/studio_generate_image?project=` | `{prompt, style?, negative?, aspect?, width?, height?, steps?, cfg?, sampler?, scheduler?, seed?, count, reference_asset_id?, reference_asset_ids?, strength?, template?, engine?, checkpoint?, use_character_reference, use_element_references (true), consistent, characters?, use_adapters, prefer_adapter, wait_s}` -> adds `matched_elements` (places/objects mentioned; on Qwen-Image 2.1 their images go in as numbered references after the call's own), `adapters`/`adapter_notes` (only when non-empty) and `route: "adapter"` (only when `prefer_adapter` took that path) to the usual result |
| POST | `/api/agent/studio_video_plan` | `{concept, character_id?, lead_name?, lead_look?, shots=10, language="en", song_asset_id?, lyrics?, genre?, duration_s=120, project?, critic=true}` -> `{draft{..., shots[], critique{issues[], revised}, first_shots[]}, lead}`; with `critic` the shot list gets a rubric check that needs no model and a director's review pass that rewrites weak shots (`first_shots` keeps the list before the review); UI twin `POST /api/productions/plan` |
| POST | `/api/productions/plan/critique` | `{concept, draft{shots[]...}, lead_name?, lead_look?, character_id?, notes_language?}` -> `{shots[], issues[], revised}`: the director's review of a shot list on its own request (the dialog shows the first list at once and offers this as a proposal); `notes_language` `es` writes the notes in Spanish, the prompts stay in English |
| POST | `/api/agent/studio_reframe` | `{asset_id, aspect="9:16", framing="fill"\|"blur"\|"fit", focus_x?, focus_y?, quality="final"\|"preview", project?, wait_s=0}` -> `{job}`; `aspect` is 9:16, 16:9, 1:1, 4:5, 2:3, 3:2 or 21:9; `focus_x`/`focus_y` (0-1) default to the sharpest detail of the picture; a new asset (job type `reframe`, cpu lane) |
| POST | `/api/agent/studio_retake` | `{asset_id, start_s, end_s, prompt?, quality="draft"\|"final", seed?, negative?, wait_s=0}` -> `{job}`; redoes a stretch of a clip (0.25 s to ~4 s) with Wan VACE (`draft` = Wan 2.1 VACE 1.3B, `final` = Wan 2.2 Fun VACE 14B + 4-step LoRAs) and splices it back into a new clip at the clip's own fps and sound (job type `retake`, gpu lane); `no_vace` when the models are missing, `retake_too_short` / `retake_too_long`; not yet run on a real GPU |
| POST | `/api/agent/studio_clip_edit?preview=` | `{asset_id, prompt, mode="auto", quality="draft"\|"final", reference_asset_ids=[], first_frame_asset_id?, start_s=0, enhance=true, exact=false, seed?, negative?, wait_s=0}` -> `{job, plan}` (`preview=true`: the plan only, nothing rendered); redraws a whole clip from an instruction with Bernini-R (`draft` = Bernini-R 1.3B, `final` = Wan 2.2 A14B Bernini-R experts + lightx2v step-distill LoRA): up to 5 s (81 frames at 16 fps on a 480p canvas), a longer clip is edited a window at a time from `start_s` and the window is spliced back, into a new clip at the source's own size, fps and sound (`recipe.operation = "clip_edit"`, `recipe.edit_of`, `task`, `instruction`, `prompt`, `enhanced`, `start_s`, `end_s`, `quality`; job type `clip_edit`, gpu lane); `mode` `auto` (propagate when `first_frame_asset_id` is given, reference when there are pictures, else edit), `edit` (replace, add, remove, recolour), `restyle` (a new look, light, colours or pose), `reference` (up to 4 pictures `image0`.. named in the text; `reference_asset_ids` plus `@Name` of cast members with a picture) or `propagate` (the window's first frame edited as a picture; the text is fixed); unless `exact`, the instruction is rewritten (`enhance`) into the "what changes / what stays the same" paragraph the model was trained on; errors `first_frame_required`, `reference_required`, `bad_mode`, `empty_prompt`, `clip_too_short`, `bad_range`, `bad_quality`, `no_bernini` (models missing), `not_video`; not yet run on a real GPU |
| POST | `/api/agent/studio_stems` | `{asset_id, force=false, device?, wait_s=0}` -> `{job, stems{vocals, drums, bass, other, instrumental}}` or `{stems, reused: true}`; `device` is `cpu` or `cuda:N` (default the card with most free memory, at least 3 GB, else the CPU) |
| POST | `/api/agent/studio_edit_image` | `{asset_id, operation, prompt?, strength?, mask_asset_id?, count, seed?, width?, height?, scale?, model?, wait_s}`; `operation` is `img2img`, `inpaint`, `hires`, `upscale` (`scale` 2 or 4, default 2, at most 8192 px on a side; `model`), `remove_background`, `reuse` or `vary` |
| POST | `/api/agent/studio_animate` | `{asset_id, prompt?, engine (auto\|wan14b\|wan\|animate\|svd), driving_asset_id?, driving_start_s?, pose_prompt?, seconds?, frames, fps, motion, seed?, wait_s}`: with `driving_asset_id` the image's character performs that video's motion (Wan Animate 2) |
| POST | `/api/agent/studio_compose?project=` | `{tags, lyrics, bpm, duration, key, language, time_signature, seed?, count, wait_s}` -> job (ACE-Step 1.5; an mp3/wav audio asset) |
| POST | `/api/agent/studio_voice?project=` | `{text, character_id?, voice?, speed?}` |
| POST | `/api/agent/studio_import?project=` | `{path, kind?}` |
| POST | `/api/agent/studio_analyze_audio?asset_id=` | - |
| POST | `/api/agent/studio_time_lyrics?project=` | `{song_asset_id, lyrics, name?}` -> `{id, lines, sections, note}`: a lyrics asset timed from the `[Section]` tags and the song's bars |
| POST | `/api/agent/studio_design?project=` | `{template, fields, image_asset_id?, variant?, options}` |
| POST | `/api/agent/studio_photocard_set?project=` | group `{group_id, template_front, template_back, image_asset_ids?}` or solo `{character_id, cards:[{image_asset_id, role?, message?, accent?}], set_name?}` |
| POST | `/api/agent/studio_timeline?project=` | `{action, song_asset_id?, asset_ids?, board_id?, aspect, lyrics_asset_id?, options, timeline_id?, patch}` |
| POST | `/api/agent/studio_render` | `{timeline_id, quality, range?: [start_s, end_s], wait_s}` |
| GET | `/api/agent/studio_jobs` | `?state&limit&offset` |
| GET | `/api/agent/studio_job` | `?job_id&wait_s` |
| POST | `/api/agent/studio_cancel_job?job_id=` | - |
| POST | `/api/agent/studio_retry_job?job_id=&new_seed=false` | - -> the new job (copy of a failed/cancelled one, `params.retry_of`) |
| GET | `/api/agent/studio_assets` | `?project&kind&query&tag&favourite&limit&offset` |
| GET | `/api/agent/studio_show` | `?asset_ids=a,b,c&size=768` -> `{items:[{asset_id, kind, mime, base64, order?}]}` |
| GET | `/api/agent/studio_lineage` | `?asset_id` |
| POST | `/api/agent/studio_asset_update?asset_id=` | `{tags?, rating?, favourite?, notes?, name?}` |
| POST | `/api/agent/studio_board?project=` | `{action: list\|get\|create\|add\|set, board_id?, name?, kind?, asset_ids?, notes?: {asset_id: note}}` |
| POST | `/api/agent/studio_project_update?project=` | `{name?, brief?, cover_asset_id?, image_engine?}` |
| GET | `/api/agent/studio_productions` | - -> `{items:[{slug, name, status, stage, project_id, recipe, legacy?}]}` |
| GET | `/api/agent/studio_production` | `?production=<slug>` -> compact view: `{slug, status, stages{stage: done\|partial\|pending}, character_id, song_asset_id, renders, animatic?, qa?, next}` |
| POST | `/api/agent/studio_production_create` | `{name, spec, settings?, project?}` -> `{production, job}` |
| POST | `/api/agent/studio_production_continue?production=` | - -> `{production, job}` (approves a paused production, resumes a failed/cancelled one) |
| POST | `/api/agent/studio_production_shots?production=` | `{changes:[{key, best?, clip?, prompt?, motion_prompt?, motion?, seed?, regenerate?, continue_from?, locked?, take?}], run}` -> `{changed, status, job?, production}`; `continue_from` (an earlier shot's key; null cuts again) makes the clip start on the last frame of that shot's clip and end on its own still, `locked: true` approves the shot, `take` (an asset id from the takes route) puts an earlier still set or clip back |
| POST | `/api/agent/studio_production_takes?production=&key=` | `-` -> `{production, shots[{key, stills[{variants[], seed, best?, current}], clips{clip key: [{asset_id, quality, current, retake?, edit?}]}}], hint}`: every still set and clip each shot has had (up to 12 per shot, kept in the state's `done.<stage>.history`), the one in use marked `current`, retakes (`retake?`) and clip edits (`edit?`) of a clip included; `key` limits it to one shot (twin of `GET /api/productions/{slug}/takes?key=`) |
| POST | `/api/agent/studio_production_regenerate?production=` | `{stage="clips"\|"frames", keys?, run=true}` -> `{slug, stage, regenerated[], kept[], chained[], status, production, job?}`: redoes only the shots not locked, with new seeds |
| POST | `/api/agent/studio_production_promote?production=` | `{keys?, run=true}` -> `{slug, promoted[], chained[], status, production, job?}`: draft clips re-rendered as final (14B, same seeds) |
| POST | `/api/agent/studio_production_reframe?production=` | `{aspects[], framing?="fill"\|"blur"\|"fit", run=true}` -> `{aspects, new[], rerender[], production, job?}` |
| POST | `/api/agent/studio_recipe_export` | `{production, name?}` -> recipe summary + `cast`, `warnings`, `notes` |
| GET | `/api/agent/studio_recipes_list` | - -> `{items:[recipe summary]}` |
| GET | `/api/agent/studio_recipe_get` | `?recipe=<name>` -> summary, `cast`, `placeholders`, song, world, `shot_list`, timeline, settings, warnings |
| POST | `/api/agent/studio_recipe_run` | `{recipe, cast:{lead: <character id, "lib_..." library id, {library: "lib_...", version?}, or {name, look, negative?, palette?, bio?}>}, name?, options:{reuse?, title?, project?, settings?, engine?}}` -> `{production, job, notes}` |
| POST | `/api/agent/studio_animatic` | `{production, aspects?, wait_s=0}` -> `{job, animatic?: {renders{aspect: asset_id}, plan{cuts_total, clips_planned, gpu_minutes, cpu_minutes_renders, unused_shots, duration_s}}}` |
| POST | `/api/agent/studio_graphic_shot` | `{production, key?, after?, grammar?, data?, mode?, start_s?, end_s?, style?, look?, cues?, safe?, seed?, suppress_captions?, section?, run=true}` -> `{shot, changed, production, job?}`; no `key` adds a shot, a key changes it (`data` and `look` are merged, a new grammar replaces the graphic; `look: {}` clears the overrides) |
| POST | `/api/agent/studio_graphic_render` | `{production?, shot?, project?, graphic?, duration_s?, what="video"\|"still"\|"alpha", aspect?, fps=30, wait_s=0}` -> `{job, asset_id?}` (a CPU `graphic_render` job; `still` is a PNG) |
| GET | `/api/sound-kit?lang=es` | effects, ambiences and places of the sound kit |
| GET | `/api/sound-kit/{sound}?place=&seconds=&seed=` | one sound as WAV, to listen to it |
| POST | `/api/agent/studio_sound_effect` | `{sound, project, seconds?, place?, seed=0, lang="es"}` -> the audio asset; with an empty `sound`, the list |
| POST | `/api/layer-shots`, `/api/agent/studio_layer_shot` | `{project, shot, name?, wait_s=0}` -> `{job}` (a CPU `layer_shot` job) |
| POST | `/api/agent/manim_render` | `{project, code?, description?, scene?, name?, quality="draft"\|"standard"\|"high", width?, height?, fps?, language?, wait_s=0}` -> `{job}` (a CPU `manim_render` job; the video asset is tagged `manim`) |
| POST | `/api/agent/manim_check` | `{code?, description?, scene?, project?, times?, language?}` -> `{ok, scene, duration_s, plays, timeline, layout_problems, storyboard_asset_id?}` |
| GET | `/api/agent/manim_examples` | -> `{examples, notes}` |
| POST | `/api/agent/manim_engine` | `{action="status"\|"install", wait_s=0}` -> engine status, or `{job}` for an install |
| GET | `/api/manim/status` | engine status |
| GET | `/api/manim/examples` | example scenes |
| POST | `/api/manim/engine` | `{action}` as above (UI) |
| POST | `/api/manim/check` | as `manim_check` (UI) |
| POST | `/api/projects/{project_id}/manim/render` | as `manim_render` (UI) |
| POST | `/api/agent/brand_scan` | `{url, project?}` -> the kit `{id, host, site_name, headline, value_prop, phrases, colors, palette, logo, fonts, assets?}`; with a project the logo and a brand board become image assets tagged `brand` |
| POST | `/api/agent/promo_from_url` | `{project, url? \| kit_id?, length_s=30 (6-120), formats=["16:9","9:16"], vibe="keynote"\|"launch"\|"minimal"\|"editorial"\|"energetic", fps=60, language?, music_asset_id?, wait_s=0, headlines?[] \| script? (one headline per line), hook?, hook_sub?, value?, cta? (small line of the last shot), cta_text? (its big line, the address by default)}` -> `{job}` (a CPU `promo_render` job; what the own script leaves out comes from the site; every text is checked to be complete 1.5 s before its cut; result `videos` and `contact_sheets` {format: asset_id}, `checks` {rounds, fixes, remaining[], min_hold_s, required_hold_s}, `loudness`, `script`) |
| POST | `/api/agent/contact_sheet` | `{asset_id, fps=4, columns?}` -> `{asset_id, width, height, ...}` contact sheet of a video asset, saved as an image asset |
| GET | `/api/promo/options` | vibes (label, tempo, about, sound profile, transition), formats, frame rates, length limits, the required hold (`min_hold_s`) and the own-script fields (UI) |
| GET | `/api/promo/kits`, `/api/promo/kits/{kit_id}` | saved brand kits (UI) |
| POST | `/api/brand/scan` | as `brand_scan` (UI) |
| POST | `/api/projects/{project_id}/promo` | as `promo_from_url` (UI) |
| POST | `/api/contact-sheet` | as the agent `contact_sheet` (UI); the edit plan contact sheet stays at `/api/assets/{asset_id}/contact-sheet` |
| POST | `/api/agent/studio_style_cards` | `{action="list"\|"get"\|"create"\|"update"\|"delete", id?, name?, from_card?, technique?, palette?, motion?, signature_transition?, quality?, pitfalls?, typography?, prompt_prefix?, prompt_suffix?, negative?, notes?}` -> a card or `{items}`; built-in cards are read-only (400) |
| POST | `/api/agent/studio_qa_run` | `{production, stage="all", dry_run=true, keys?, wait_s=120}` -> `{job, scorecard?, requeued?}`; scorecard `{stage, vision, passed, failed, skipped, items:[{stage, key, asset_id, verdict, score?, why}]}` |
| GET | `/api/agent/studio_qa_report` | `?production=` -> the last scorecard (failures first) + `retries[{at, stage, key, attempt, reason, fix}]` |
| POST | `/api/agent/studio_short_create` | `{topic?, script?, name?, options{language, duration_s, tone, seed, engine, voice, visuals, music, captions, timeline}, settings?{script_review}, count=1, project?}` -> `{production, job}` (or `{items:[...]}` for count > 1) |
| POST | `/api/agent/studio_production_script` | `{production, script?, run=true}` -> without `script` `{production, script}`; with it `{production, job?}` (narration, pictures, mix and render redone) |
| POST | `/api/agent/studio_stock_search` | `{query, kind="video"\|"image", aspect?\|orientation?, providers?, per_page=12, page=1, min_duration_s=0, project?, take=0, refs?}` -> `{query, providers, errors?, items:[{ref, kind, width, height, duration_s, author, page_url, preview_url, tags}], imported?:[asset]}` |
| POST | `/api/agent/studio_character_art` | `{character_id, direction?, seed?}` -> `{job}`; done job `asset_ids` holds the full-length portrait |
| POST | `/api/agent/studio_text_picture` | `{text, title?, direction?, poster?, project?, seed?}` -> `{job}`; done job `asset_ids[0]` is the poster or the illustration |
| POST | `/api/agent/studio_text_trailer` | `{text, title?, direction?, seconds?, language?, project?}` -> `{production, job}`; a 16:9 narrated short with the lines worth showing |
| POST | `/api/agent/studio_character_sheet` | `{character_id, views?, engine?, seed?, wait_s}` -> `{job, views}`; done job outputs `{asset_ids, contact_sheet_id, views, engine}` |
| POST | `/api/agent/studio_character_dataset` | `{character_id, action="get"\|"report"\|"build"\|"update"\|"caption", sources?, min_identity?, replace, items?, only_missing, wait_s}` -> get/build/update: `{character_id, trigger, items[], report}`; report: the report alone; caption: `{job}` (done outputs add `captioned, method, model`) |
| POST | `/api/agent/studio_character_train` | `{action="plan"\|"trainers"\|"settings"\|"start"\|"status"\|"log", character_id?, arch?, trainer?, overrides, run_id?, training?, wait_s}` -> action-dependent, see [MCP.md](MCP.md#character-kit-tools) |
| POST | `/api/agent/studio_character_adapters` | `{character_id, action="list"\|"available"\|"attach"\|"update"\|"remove"\|"settings", adapter_id?, lora_name?, arch?, strength?, trigger?, enabled?, settings}` -> action-dependent |
| POST | `/api/agent/studio_character_takes` | `{character_id, action="list"\|"score"\|"act", sort="recent"\|"identity", kind?, limit, asset_ids?, asset_id?, take_action?, force, wait_s}` -> list: `{character_id, name, total, shots, items[]}`; score: `{job}` (done outputs `results[], below_threshold[], method`); act: `{asset_id, action}` |
| POST | `/api/agent/studio_character_pack?project=` | `{action="export"\|"import"\|"inspect", character_id?, path?, rename?, include_dataset, include_adapters}` -> export: pack summary + `download`; inspect: pack contents; import: `{character_id, name, ..., notes}` |
| POST | `/api/agent/studio_character_library?project=` | `{action="list"\|"save"\|"use"\|"history"\|"delete", character_id?, id?, version?, note?, query?, rename?}` -> action-dependent, see [MCP.md](MCP.md#character-kit-tools) |
| GET | `/api/agent/voice_engines` | - -> `{tts:[...], stt:[...]}` engine status |
| POST | `/api/agent/voice_create` | `{name, engine_id, source_path, language?, project?}` |
| GET | `/api/agent/voice_list` | `?project` |
| POST | `/api/agent/voice_speak` | `{text, voice: {engine_id?, voice_id?, voice_ref?, preset?, speed?, pitch?, language?, lexicon?, style?}, project?}` |
| POST | `/api/agent/voice_transcribe` | `{path?, asset_id?, language?, engine_id?, word_limit?, word_offset?, transcript_id?, reference_text?, review_offset?}` → summary plus optional [indexed words](VOICE.md#fix-words-with-indexed-timings) |
| POST | `/api/agent/voice_retake_words` | Same request as `/api/voice/retake_words` |
| POST | `/api/agent/voice_audiobook` | `{text?, source_path?, title?, voice, format, project?, wait_s, cast?, reuse_job?}`. [Piper cast editions](VOICE.md#cast-editions-with-piper) |
| POST | `/api/agent/voice_dub` | `{source_path?, video_asset_id?, target_language, source_language?, glossary?, voice, stt_engine_id?, plan?, qc?, qc_threshold?, translation_mode?: adapt\|direct, fit_mode?: audio\|smart, title?, project?, wait_s}` |
| POST | `/api/agent/voice_resynthesize_segment?job_id=&index=` | `{text?, voice?, remix}` -> `{segment, remixed, asset_id?}` |
| GET | `/api/agent/voice_dub_segments` | `?job_id&offset&limit` -> a page of a finished dub's lines |
| GET | `/api/agent/voice_job` | `?job_id&wait_s` (done: compact `outputs`, no file paths) |

Shapes and limits: see [MCP.md](MCP.md).

Example:

```http
POST /api/agent/studio_generate_image?project=proj_01M35C...
{"prompt": "@Iris Volt studio portrait", "style": "Studio portrait", "seed": 11, "wait_s": 30}

200 {"job": {"id": "job_01M35D...", "type": "generate_image", "state": "done", "progress": 1.0,
             "message": "done", "asset_ids": ["a_01M35D..."], "assets": [{"id": "a_01M35D...", "kind": "image",
             "name": "studio portrait photography, ...", "source": "generated", "width": 1024, "height": 1024,
             "recipe": {"operation": "generate_image", "template": "sdxl_txt2img", "seed": 11, "prompt": "..."}}]},
     "final_prompt": "studio portrait photography, softbox lighting, shallow depth of field, a confident young pop idol ...",
     "negative_prompt": "extra limbs, blurry face, blurry, deformed, extra fingers, watermark, text",
     "matched_characters": ["Iris Volt"], "unknown_mentions": [], "template": "sdxl_txt2img", "seed": 11}
```

### Family routes

| Method | Path | Body / query |
| --- | --- | --- |
| GET | `/api/agent/tools`, `/api/studio/catalog` | HTTP tool catalogue, available with both modules off |
| GET | `/api/studio/modules` | Module status |
| PUT | `/api/studio/modules/{module}` | `module` is `generation` or `editing`. Body is `{enabled, automatic?}`, with `automatic` defaulting to `false` |
| GET / POST | `/api/studio/projects` | List or create audiovisual projects |
| GET | `/api/studio/objects`, `/api/studio/projects/{project}` | Available native objects or a project with its recorded revisions and transfers |
| POST | `/api/studio/projects/{project}/transfer` | Transfer a generated timeline to Editing with `{timeline_id, production?}`. Both modules must be enabled |
| POST | `/api/agent/call` | `{name, arguments, reason?}` with `Authorization: Bearer <data/mcp-token>` (or an agent token) and optional `X-Agent-Id` / `X-Agent-Session`; 401 without it, 404 for an unknown tool, 400 for a wrong argument (`missing_argument`, `unknown_argument`, `invalid_arguments`) or a write without a `reason` (`reason_required`), 403 `profile_forbidden` when an agent token's profile does not allow the tool |
| GET | `/api/agent/journal` | Generation journal. `?session=&agent=&kind=&since=&limit=&full=` (bearer token): the write journal, oldest first, each write with `undone` and `has_snapshot`; `undo_tools` lists the tools that can be undone |
| POST | `/api/agent/undo` | Generation undo. `{session, agent?, dry_run?, confirm?, reason?}` (main token or an `all` agent token): takes back the writes of one session, newest first; answers `undone` / `would_undo`, `conflicts`, `not_undoable`, `complete` |
| GET / POST / DELETE | `/api/agent/tokens`, `/api/agent/tokens/{id}` | list, mint (`{agent, profile: read_only\|drafts\|all, label?}`; the token is shown once) and revoke per-agent tokens (main token only) |
| POST | `/api/agent/production_export_lumiere` | `{production, aspect?, timeline_id?}` |
| POST | `/api/agent/cast_import_character` | `{name, description?, look?, images?, source_ref?, project?, element?}` or `{card, source_ref?, project?, element?}` |
| POST | `/api/agent/production_from_storyboard` | `{title, shots[{text, duration_s?, image?}], source_ref?, project?, character_id?, lead_name?, lead_look?, song_asset_id?}` |
| POST | `/api/agent/voice_tts` | `{text, voice?, lang?, engine?, speed?}` (`engine`: an installed engine id, else 400 `unknown_engine`; a saved voice's own engine wins; `speed` 0.5-2.0, else 400 `bad_speed`) |
| GET / PUT | `/api/family/settings` | `{"notify.via": auto\|hub\|off, "notify.language": es\|en}` |

The studio's `GET /api/health` shows `service` and module states. When
Generation is enabled, `GET /generation/api/health` also reports its
`hoard_link` block.

## UI routes

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/health` | `{service: "prosperos-hoard", name, version, status: "ok", demo, projects, active_jobs}` |
| GET / POST | `/api/backend` | status: Hoard Link per capability, ComfyUI (checkpoints, devices, VRAM), ffmpeg, Piper, fonts, music adapters, VRAM estimates, overrides, `token_set`; POST `{faustus_url?, faustus_token?, comfy_url?, vram_estimates_mb?, import_roots?, render_pool?, comfy_dedicated?}` (empty string clears; `comfy_dedicated: true` lets an idle server swap its own models instead of a job waiting for free VRAM) |
| POST | `/api/backend/comfy/free` | ask ComfyUI to unload models and drop the voice studio's cached models (only on user request) |
| GET | `/api/agent-calls?limit=` | the audit log |
| GET / POST | `/api/projects` | list (with counts; a project without `cover_asset_id` gets `auto_cover_asset_id`, its newest favourite picture or else its newest picture) / create `{name, brief?}` |
| GET / PATCH | `/api/projects/{id}` | `{name?, brief?, cover_asset_id?, image_engine?}` (`image_engine`: `auto` \| `qwen21` \| `qwen21_turbo` \| `klein` \| `moss` \| `moss_turbo` \| `flux` \| `sdxl`, default `auto`) |
| GET / POST | `/api/projects/{id}/characters` | list (each with its `kit` summary) / create `{name, fields}` |
| GET | `/api/characters/{id}` | the full character row + `kit` (trigger, adapters, dataset, sheet, identity threshold, library, history) |
| PATCH | `/api/characters/{id}` | `{name?, fields}` |
| GET | `/api/characters/{id}/kit` | kit summary + `history` (last 30), `sheet_asset_ids`, `views`, `default_views` |
| POST | `/api/characters/{id}/sheet` | body: `studio_character_sheet` without `character_id` -> `{job, views}` |
| POST | `/api/characters/{id}/dataset` | body: `studio_character_dataset` without `character_id` |
| POST | `/api/characters/{id}/train` | body: `studio_character_train` without `character_id` |
| POST | `/api/training` | `{action: "trainers"\|"settings"\|"log", ...}` - the trainer-only actions of `studio_character_train`, with no character |
| POST | `/api/characters/{id}/adapters` | body: `studio_character_adapters` without `character_id` |
| POST | `/api/characters/{id}/takes` | body: `studio_character_takes` without `character_id` |
| POST | `/api/characters/{id}/pack` | export this character -> `{..., download: "/api/character-packs/{file}"}` |
| GET | `/api/character-packs/{file}` | the exported `.hoardchar` file |
| POST | `/api/projects/{id}/character-packs` | multipart `file` (a `.hoardchar`, up to 2 GB) + `?rename=` -> import into this project |
| POST | `/api/character-packs/inspect` | multipart `file` -> pack contents without importing |
| POST | `/api/library/characters?project=` | body: `studio_character_library`; `use` without `project` casts into the "Casting" project |
| GET | `/api/library/characters/{lib_id}/preview` | the library entry's contact-sheet preview, `image/png` |
| GET / POST | `/api/projects/{id}/groups` | create `{name, fields: {concept, member_ids, colours, logo_asset_id}}` |
| PATCH | `/api/groups/{id}` | `{name?, fields}` |
| GET | `/api/style-presets?project=` | presets with defaults |
| DELETE | `/api/characters/{id}?force=` | take a character, place or object out of the cast (recoverable); `in_use` while an unfinished production has it as its lead |
| POST | `/api/characters/{id}/restore` | back into the cast (refused when another entry took its name) |
| GET | `/api/projects/{id}/characters/deleted` | the deleted cast entries that can come back |
| DELETE | `/api/groups/{id}` | delete a group (its members stay) |
| PATCH | `/api/productions/{slug}/finishing` | `{finishing, render=true}` -> `{finishing, rerender, job?}`; agent twin `POST /api/agent/studio_production_finishing?production=` |
| POST | `/api/productions/{slug}/canvas` | `{seconds=8, start_s?, lyrics=false}` -> `{asset_id, start_s, start_from, seconds, lyrics, download}`; agent twin `POST /api/agent/studio_canvas?production=` |
| GET / POST | `/api/projects/{id}/spaces?deleted=` | list `{items[{id, name, nodes, cover, version, updated_at}]}` / create `{name, template: blank|reference_film|singing_shot|short_film}` -> space |
| GET / PUT / DELETE | `/api/spaces/{id}` | a space `{id, project_id, name, version, graph{nodes, edges, viewport}, state{node: {status, outputs, excluded, runs, error, job_states}}}` / save `{graph, version, name?}` (a save over a newer version -> 409 `stale`) / delete (recoverable) |
| POST | `/api/spaces/{id}/restore` | back from the deleted spaces |
| POST | `/api/spaces/{id}/stop` | cancel the space's run (its queued renders too); waiting nodes go back to idle -> `{stopped, space}` |
| GET | `/api/cinema?q=&category=` | the film-language guide: `{categories[{id, name{en, es}, aliases}], items[{id, category, name, what, when, prompt, aliases, video_only}]}`; agent twin `GET /api/agent/studio_cinema` |
| POST | `/api/spaces/{id}/run` | `{mode: node|downstream|upto|all, node_ids, force}` -> `{job, nodes}`: one `space_run` job runs the generators in order, each waiting for its inputs; `upto` (run to here) runs the node and the stale nodes feeding it |
| GET | `/api/spaces/{id}/export` | `?group=` -> a technique `{format: "prospero-technique/1", name, description, graph{nodes, edges}, models[], cast[{name, kind}], inputs[], exported_at}`: the space (or only that group and the nodes inside it) without this project's media: asset nodes emptied, cast nodes kept by name |
| POST | `/api/projects/{id}/spaces/import` | `{bundle, name?, space?}` -> `{added[], cast_bound[], cast_missing[], to_fill[], models[], space}`: makes a new space from a technique, or adds it into `space` (node ids made unique, laid out to the right, cast bound by name); `bad_technique` when the bundle is not one |
| GET | `/api/spaces/{id}/estimate` | `?mode=all&node_ids=a,b&force=false` -> `{nodes[{node, renders, seconds, templates, measured, rough?, skipped?}], renders, seconds, minutes, vram_mb}`: the toolbar's "≈ N min · M renders", from the median past render time of each template on this computer |
| GET | `/api/spaces/{id}/app` | the space as a form `{id, name, inputs[{node, type, label, value}], outputs[{node, label, kind, status, outputs, texts?, error}]}`: nodes with `data.app_input` (text, asset, cast; label `data.app_label`) and generators with `data.app_output` |
| POST | `/api/spaces/{id}/app/run` | `{values: {input node id: text \| asset id(s) \| character id}}` -> the run (`{job, nodes, version, app}`): the values go into the input nodes and the whole space runs |
| POST | `/api/spaces/{id}/build` | `{request}`: the local model adds nodes and wires from one sentence (laid out next to what is there, validated, saved; an `@Name` nobody in the cast answers to is written as plain words); `empty_request`, `build_failed` |
| PATCH | `/api/spaces/{id}/nodes/{node}` | `{excluded?}` (outputs that stop flowing downstream) or `{outputs?}` (pick an earlier run's outputs back) -> the space |
| POST | `/api/prompt/enhance` | `{text, kind: image|video|music, project?}` -> `{text}`; agent twin `POST /api/agent/studio_prompt_enhance` |
| POST | `/api/agent/studio_spaces?project=` | body: `studio_spaces` (list/get/create/import/edit ops/run/stop/estimate/build/app/app_run/export/delete/restore); node types in [MCP.md](MCP.md): text, asset, cast, image (inputs prompt, refs, `pose`, `layout`), video (inputs start, `end`, prompt, motion, audio; `sing_engine` auto\|s2v\|infinitetalk), music, assistant, edit (`upscale`, `remove_background`, `pose_map`, `depth_map`), clip_edit (inputs `clip`, `prompt`, `refs`, `first`; `prompt`, `mode`, `quality`, `start_s`, `seed`, `enhance`), variations, combine, composite (inputs `background`, `layers`; settings per layer: `blend`, `opacity`, `scale`, `x`, `y`, `key`), list, group, note |
| POST | `/api/projects/{id}/compose-prompt` | `{prompt, negative?, style?, engine?, references?}` -> final prompt preview (`positive_prompt, negative_prompt, matched_characters, matched_elements, element_references, added_references[{name, element, asset_id, index}], unknown_mentions, reference_asset_id, style_defaults`); with `engine: "qwen21"` the mentioned places/objects with an image are numbered after the call's `references` exactly as the render will |
| POST | `/api/projects/{id}/generate` | same body as the agent route (`camera: {shot, angle, move, lens, light, composition}` adds those terms to the prompt); returns the full job |
| POST | `/api/assets/{id}/edit` | `{asset_id, operation, ...}` |
| POST | `/api/assets/{id}/reframe` | the body of `studio_reframe` without `asset_id` -> `{job}` |
| POST | `/api/assets/{id}/retake` | the body of `studio_retake` without `asset_id` -> `{job}` (job type `retake`) |
| POST | `/api/assets/{id}/clip-edit` | the body of `studio_clip_edit` without `asset_id` -> `{job, plan}` (job type `clip_edit`) |
| POST | `/api/assets/{id}/clip-edit/prompt` | the same body -> the plan without rendering: `{asset_id, task, prompt, enhanced, how ("written"\|"propagation"\|"language"\|"vision"\|"no_model"), how_detail, reference_asset_ids, cast, unknown_mentions, first_frame_asset_id}` (what the model would receive; the lightbox's "See the instruction") |
| GET / POST | `/api/assets/{id}/stems` | the stems found so far `{stems{vocals, drums, bass, other, instrumental: asset_id}}` / split the song (body of `studio_stems` without `asset_id`; Demucs `htdemucs` in ComfyUI's own Python, installed once into `tools/demucs-lib` in the data folder) -> `{job, stems}`; lip sync (S2V, InfiniteTalk) feeds the vocals to the audio encoder, `kick` beat effects read the drums and the stem sources (`drums`, `bass`, `vocals`, `other`) read their own stem when the stems exist; the split also mixes an `instrumental` asset |
| POST | `/api/assets/{id}/animate` | same body as `studio_animate` |
| PUT | `/api/productions/{slug}/segments` | `{text}` imports optional TXT/LRC/SRT/VTT; `{segments}` saves the complete edited list of `{id, text, start_s?, end_s?, shot_key?}`. Returns `{slug, segments, timed, retimed}`. Does not enqueue generation. |
| POST | `/api/agent/studio_production_segments?production={slug}` | same input; compact `{production, count, timed, retimed}` result |
| GET | `/api/workflows` | `{builtin: [spec], custom: [spec]}` (built-ins now include `flux_schnell_txt2img`, `flux_kontext_edit`, `wan22_ti2v`, `ace15_song` alongside SDXL/SD1.5/SVD) |
| POST | `/api/workflows/import` | `{name, workflow}` (UI **or** API format - a UI export with `nodes`/`links`/subgraphs is converted first, against the live `/object_info` or, with ComfyUI off, the copy cached in `data/comfy/object_info.json`) -> proposed spec with `map` (and `converted_from: "ui"`) |
| POST | `/api/workflows/import-file` | multipart `file` (.json, at most 2 MB) |
| POST | `/api/workflows/import-app` | `{path}` (an `app.json` or a `.zip` of apps in an import folder) or `{app, workflow}`; optional `name`. Returns `{imported, failed, ready, summary}` |
| POST | `/api/workflows/import-app-file` | multipart `file` (.zip with one or many apps, at most 64 MB) |
| PATCH | `/api/workflows/{wf_id}` | `{name?, map?, vram_class?, kind?, output_node?, reference_node?}` (validated against the graph) |
| POST | `/api/projects/{id}/compose` | same body as the agent route; returns the full job |
| POST | `/api/projects/{id}/voice` | `{text, character_id?, voice?, speed?}` -> audio asset |
| GET | `/api/voices` | curated voices with `downloaded`, `piper_installed` |
| POST | `/api/voices/{voice_id}/download` | job `download_voice` |
| POST | `/api/projects/{id}/import-upload` | multipart `file` (images 50 MB, audio/video 2 GB), `?kind=` |
| POST | `/api/projects/{id}/import-path` | `{path, kind?}` (same rules as `studio_import`) |
| POST | `/api/assets/{id}/analyze?force=` | full analysis (all beats); a song with timed lyrics gets the lyrics' sections (`[Verse]`, `[Chorus]`...) with `sections_source: "lyrics"` |
| GET / PUT | `/api/assets/{id}/lyrics` | read `{text, lines, sections, all_lines}` (`lines` = sung lines; `sections` from timed `[Section]` marker lines; `all_lines` includes the markers, for the editor) / write `{text}` or `{lines:[{time_s, text}]}`; lyrics assets only |
| POST | `/api/projects/{id}/lyrics` | create a lyrics asset `{text, name?}` |
| GET | `/api/design/templates` | templates with dimensions, variants and fields |
| POST | `/api/design/preview` | `{template, fields, variant?}` -> `image/jpeg` (max side 720, nothing stored) |
| POST | `/api/projects/{id}/design` | `{template, fields, image_asset_id?, variant?, options: {print?}}` -> asset |
| POST | `/api/projects/{id}/photocard-set` | `{group_id}` |
| GET | `/api/projects/{id}/timelines` | full timelines |
| POST | `/api/projects/{id}/timelines/auto` | auto-cut body (as `studio_timeline` auto) |
| GET / PATCH | `/api/timelines/{id}` | PATCH body = `patch` of `studio_timeline` (also accepts `finishing`, see below) |
| POST | `/api/timelines/{id}/render` | `{timeline_id, quality}` -> job |
| GET | `/api/jobs?state&project&limit&offset` | full jobs (`state=active` for queued+waiting+running) |
| GET | `/api/jobs/{id}` | one job |
| POST | `/api/jobs/{id}/cancel` | cancel |
| POST | `/api/jobs/{id}/retry?new_seed=false` | queue a copy of a failed or cancelled job |
| POST | `/api/projects/{id}/lyrics/time` | `{song_asset_id, lyrics, name?, method?, ...}` - the UI twin of `studio_time_lyrics` (not logged as assistant activity) |
| GET | `/api/projects/{id}/assets` | `?kind&query&tag&favourite&source&min_rating&limit&offset` |
| GET / PATCH | `/api/assets/{id}` | full asset (waveform, analysis, recipe) / `{tags?, rating?, favourite?, notes?, name?}` |
| GET | `/api/assets/{id}/file?download=` | the file, resolved by id only |
| GET | `/api/assets/{id}/thumb` | WebP thumbnail |
| GET | `/api/assets/{id}/lineage` | as `studio_lineage` |
| GET / POST | `/api/projects/{id}/boards` | create `{name, kind: moodboard|storyboard|shotlist}` |
| PATCH / DELETE | `/api/boards/{id}` | rename / delete a board (assets are not touched) |
| PUT | `/api/boards/{id}/items` | `{items: [{asset_id, note}]}` (same project only) |
| GET | `/api/voice/engines` | full engine status (same shape `voice_engines` compacts) |
| POST | `/api/voice/engines/{engine_id}/install` | `{kind: "tts"\|"stt"}` -> job `install_voice_engine` (a `pip install`, explicit and user-triggered) |
| GET / POST | `/api/voice/voices` | list `?project&engine_id` / create `{name, engine_id, source_path, language?, project?, tags?}` |
| POST | `/api/voice/voices/upload` | multipart `file` + query `name, engine_id, language?, project?` |
| GET / PATCH / DELETE | `/api/voice/voices/{id}` | full voice / `{name?, tags?, notes?, lexicon?}` / delete (also removes its sample folder) |
| POST | `/api/voice/voices/{id}/presets` | `{name, speed?, pitch?, style?, lexicon?}` (a name may not start with `_`) |
| GET | `/api/voice/voices/{id}/sample` | the processed sample, `audio/wav` |
| POST | `/api/voice/voices/{id}/preview` | `{text, voice}` -> `audio/wav` (does not save an asset) |
| POST | `/api/voice/speak` | `{text, voice, project?}` -> `audio/wav`, or the asset when `project` is given |
| POST | `/api/voice/transcribe` | `{path?, asset_id?, language?, engine_id?, word_timestamps?, word_limit?, word_offset?, transcript_id?, reference_text?, review_offset?}` → transcript + `srt, vtt, txt` by default. With `word_limit` 1–100, returns a [page of indexed words](VOICE.md#fix-words-with-indexed-timings) and summary |
| POST | `/api/voice/retake_words` | `{asset_id, first_word, last_word, text, transcript_id?, words?, voice?, project?, language?, context_engine?, seeds?}` → new audio asset and cut report. Use `transcript_id` for a checked zero-based inclusive range, or `words` for manual timings |
| POST | `/api/voice/transcribe/upload` | multipart `file` + query `language?, engine_id?` |
| POST | `/api/voice/dictate` | multipart `file` (<=30 MB, for a short mic clip) + query `language?` -> `{text, language, engine_id}` fast, no timestamps |
| POST | `/api/voice/audiobook` | `{text?, source_path?, title?, voice, format, project?, wait_s, cast?, reuse_job?}` → `{job}`. [Piper cast editions](VOICE.md#cast-editions-with-piper) add `outputs.narration` with `reused` and `synthesized` sentence counts |
| GET | `/api/voice/audiobook/{job_id}` | the job |
| GET | `/api/voice/audiobook/{job_id}/download?file=final\|srt\|lrc` | the file |
| POST | `/api/voice/dub` | `{source_path?, video_asset_id?, target_language, source_language?, glossary?, voice, stt_engine_id?, plan?, qc?, qc_threshold?, translation_mode?: adapt\|direct, fit_mode?: audio\|smart, title?, project?, wait_s}` -> `{job}`. `translation_mode` (default `adapt`: literal, critique, adapted line; `direct`: one call per line) and `fit_mode` (default `audio`; `smart` also slows the picture, re-encoding the video) only enter the job params when they differ from the default |
| GET | `/api/voice/dub/{job_id}` | the job (a finished dub also carries `result`: the first lines of the table with `plan` and `qc`, `segments_total` when there are more - `voice_dub_segments` pages through them) |
| GET | `/api/voice/dub/{job_id}/download?file=video\|subtitles` | the file |
| POST | `/api/voice/dub/{job_id}/segments/{index}/resynthesize` | `{text?, voice?, remix}` -> `{segment, summary, final_video?, asset_id?}` |

Full pipeline details, engines and install commands: [VOICE.md](VOICE.md).

## Productions and recipes (UI routes)

| Method | Path | Notes |
| --- | --- | --- |
| GET | `/api/productions` | every production folder under `data/productions/` (app-made and scripted, `legacy: true`); each with `cover {asset_id, kind}` (final cut, animatic or first still), `progress {done, total}` stages and `shot_count` |
| POST | `/api/productions` | `{name, spec, settings?, project?}`: create and queue |
| GET | `/api/productions/{slug}` | the full `state.json` plus `view` (the compact agent view) |
| POST | `/api/productions/{slug}/continue` | approve / resume |
| PATCH | `/api/productions/{slug}/shots` | `{changes, run}`; a change may set `span {start_s, end_s}` (null frees it; no overlaps), `continue_from` (an earlier shot's key; null cuts again), `locked` (approves the shot; a locked shot refuses other changes), `refs`, `motion_ref {asset_id, start_s, prompt}`, `crowd`, `cast [names]`, `section`, `lead`, `after`, `delete`, or `insert` a shot |
| PUT | `/api/productions/{slug}/song` | `{asset_id? \| take? \| compose?, lyrics?, time_lyrics=true, run}`: change the song (also `POST /api/agent/studio_production_song?production=`) |
| POST | `/api/productions/{slug}/time-lyrics` | time the lyrics to the current song now (the lyrics stage without a run) |
| GET | `/api/agent/studio_production_timing?production=` | timed lines, sections, spans, animatic positions |
| GET | `/api/projects/{id}/delete-preview` | counts, the productions that go with it, live jobs |
| DELETE | `/api/projects/{id}` | to the trash (with its productions); 409 `project_busy` with live jobs (also `POST /api/agent/studio_delete_project {project}`) |
| GET | `/api/trash/projects` | deleted projects |
| POST | `/api/projects/{id}/restore` / `/purge` | bring it back / delete it for good (only from the trash); `studio_trash` takes `projects=[...]` for both |
| PATCH | `/api/productions/{slug}/settings` | `{autopilot?, animatic?, animatic_autocontinue?, song_review?, qa?, clip_quality?="draft"\|"final"}` (also `POST /api/agent/studio_production_settings?production=`) |
| POST | `/api/productions/{slug}/regenerate` | `{stage="clips"\|"frames", keys?, run=true}`: redo only the unapproved (not `locked`) shots with new seeds (agent twin `POST /api/agent/studio_production_regenerate?production=`) |
| POST | `/api/productions/{slug}/promote` | `{keys?, run=true}`: draft clips (`clip_quality: draft`, fast on the 5B model, no end frames) re-rendered as final on the 14B model with the same seeds (agent twin `studio_production_promote`) |
| GET | `/api/productions/{slug}/takes` | `?key=` -> the takes of one shot or of every shot (see `studio_production_takes`); put one back with `POST /api/agent/studio_production_shots` `changes:[{key, take}]` |
| POST | `/api/productions/{slug}/reframe` | `{aspects[], framing?, run=true}`: adds cut shapes (9:16, 16:9, 1:1) and sets `finishing.framing`; only the cut renders again (agent twin `studio_production_reframe`) |
| GET | `/api/productions/{slug}/preflight` | `{ok, items:[{level: error\|warn\|info, code: comfy_down\|comfy_autostart\|no_music_model\|no_ffmpeg\|gpu_busy, message, startable?}]}` |
| GET | `/api/timelines/{id}/export?format=zip\|xml\|edl&name=` | the cut for Premiere / Resolve: FCP7 XML (lyrics as markers), CMX 3600 EDL, or a zip with both and a README (also `POST /api/agent/studio_export_timeline {production, aspect} \| {timeline_id}`) |
| GET | `/api/assets` | `kind?, query?, limit, offset, project?`: assets across every project, each with `project_name` (the pickers' "all projects") |
| PUT | `/api/productions/{slug}/lyrics` | `{lyrics, run}`: the song's lyrics with section tags |
| PUT | `/api/productions/{slug}/cast` | `{cast [{asset_id, name, note}], per_shot?, run}` -> `{cast, cast_per_shot, redraw, status}`: the background cast; crowd shots take only these |
| POST | `/api/projects/{id}/download` | `{url, audio_only?, start_s?, end_s?}` -> `{job}` (`download_media`: Links Hoard first, yt-dlp here without it; 400 `bad_url` for a non-public address) |
| POST | `/api/assets/{id}/frames?count=&at_s=` | stills taken out of a video or GIF; with `at_s` just the frame at that time (0 = the first frame) as an image asset (`recipe.operation = "frame"`), the picture to edit before `clip-edit` with `mode="propagate"` |
| GET | `/api/productions/{slug}/report` | `REPORT.md` (written on demand when missing) |
| POST | `/api/productions/{slug}/recipe` | `{name?}` -> recipe summary |
| GET | `/api/recipes` / `/api/recipes/{name}` | list / the whole recipe JSON |
| POST | `/api/recipes/{name}/run` | `{cast, name?, options}` -> `{production, job, notes}` |
| POST | `/api/productions/{slug}/animatic` | `{aspects?}` -> `{job}` (an `animatic` job on the cpu lane) |
| GET | `/api/productions/{slug}/animatic` | `plan.json`: `{cuts[{index, start_s, duration_s, shot, still, section}], shots[{key, lead, still, screen_time_s, cuts, will_be_clip, clip_keys, clips_to_render}], unused_shots, clips_planned, gpu_minutes, minutes_per, renders}` |
| GET | `/api/graphics/options` | grammars, modes, transitions, easings, layouts, backgrounds, shadows, cases, aligns, fonts, palette roles, default look, aspects |
| POST | `/api/graphics/preview` | `{production?, project?, graphic, start_s?, end_s?, duration_s?, aspect?, at_s?, max_side=960}` -> a PNG of the unsaved graphic (no store writes) |
| POST | `/api/productions/{slug}/graphic` | the `studio_graphic_shot` body without `production` |
| POST | `/api/productions/{slug}/graphic-render` | `{shot, what, aspect?}` -> `{job}` |
| GET / POST | `/api/style-presets` | list (built-in and custom) / create a custom card |
| PATCH / DELETE | `/api/style-presets/{id}` | change / delete a custom card |
| POST | `/api/productions/{slug}/qa` | `{stage, dry_run, keys?}` -> `{job, scorecard?}` |
| POST | `/api/shorts` | the same body as `studio_short_create` |
| PUT | `/api/productions/{slug}/script` | `{script?, run}`: read (no script) or replace a short's script |
| GET | `/api/productions/{slug}/publish` | a short's `publish.txt` (title, description, hashtags, footage credits) |
| POST | `/api/stock/search` | the same body as `studio_stock_search` |
| GET / PUT | `/api/backend/stock` | `{providers{pexels, pixabay: {configured, key_hint, get_key}}}` / `{pexels?, pixabay?}` ("" removes a key) |
| GET | `/api/productions/{slug}/qa` | `{last: <full scorecard with every check's measurements>, history}` |

A production's settings: `{"animatic": true, "animatic_autocontinue": false,
"qa": {"enabled": false, "thresholds": {}, "max_retries": 2},
"gpu_minutes": {"clip": 9.5, "still": 1.19, "final_render": 1.75}}`.

A production's spec (all optional except `lead`):

```json
{"title": "DON'T LOOK BACK", "engine": "auto", "lead_route": "auto",
 "lead": {"name": "FAROL", "look": "...", "negative": "...", "palette": ["#F28C28"], "bio": "..."},
 "reference": {"prompt": "{look}, character turnaround reference sheet...", "seed": 1001, "count": 4, "pick": 3, "crop": "left_third"},
 "world": {"look": "cinematic 35mm film still, night...", "negative": "cartoon, cute, ..."},
 "song": {"tags": "...", "lyrics": "[Verse 1]...", "bpm": 130, "key": "D minor", "language": "en", "duration": 150, "seed": 2001, "count": 4, "take": 4},
 "shots": [{"key": "1", "lead": true, "prompt": "standing perfectly still under a far lamp...", "seed": 3010, "variants": 3,
            "width": 1344, "height": 768, "clips": [0, 1], "motion": "still", "motion_prompt": "light rain falling...", "clip_seed": 5001}],
 "photocards": {"looks": [{"prompt": "...", "seed": 4001, "role": "Visual", "message": "thanks for coming", "accent": "#F4A7C0"}]},
 "album": [{"template": "album_cover", "variant": "night", "image_shot": "3", "fields": {"title": "DON'T LOOK BACK", "artist": "FAROL"}}],
 "timeline": {"aspects": ["9:16", "16:9"], "qualities": ["preview", "final"], "options": {"fps": 24, "cut_on_lyrics": true, "karaoke": true},
              "storyboard": {"Chorus": ["3", "2", "11", "10v2"]}, "finishing": {"color_grade": "sodium_night", "grain": 0.3}}}
```

`lead_route` (default `"auto"`) picks how the lead stays consistent across
the production's shots: `"auto"` renders through the lead's LoRA adapter
when it has one for the resolved engine (free poses, no drift toward a
reference's framing), else falls back to an edit of the lead's canonical
reference image; `"reference"` always uses the canonical-image edit, even
when an adapter is available. `lead` also accepts a casting-library id in
place of an inline description - see `studio_recipe_run`'s `cast.lead` in
[MCP.md](MCP.md#character-kit-tools).

## Timeline finishing

`PATCH /api/timelines/{id}` (and `studio_timeline` action `update`) accepts
a `finishing` object, applied once over the whole joined cut at render
time, before the lyric captions are burned on top. Every key is optional;
`{}` (the default for a new timeline) renders exactly as before this
feature existed:

```json
{"color_grade": "teal_orange", "grain": 0.3, "vignette": true,
 "letterbox": true, "glitch_on_downbeats": true, "lyric_style": "horror", "framing": "blur"}
```

`color_grade` is one of `teal_orange`, `sodium_night`, `bleach_bypass`
(single-pass `eq`/`colorbalance`/`curves` approximations, not a 3D LUT).
`grain` is 0-1 (ffmpeg `noise`). `glitch_on_downbeats` times a colour-split
flash (`chromashift`) to the clips the auto-cut already marks as strong
downbeats. `lyric_style: "horror"` swaps the caption font for a condensed
uppercase face with a small per-line rotation/shear jitter, seeded from
each line's own text so a re-render is byte-identical. The other
styles are `bold`, `pop` (one big word at a time, popping in), `pulse` (the
whole line in caps, swelling on every beat), `typewriter` (letters typed
out), `handwritten` (hand lettering) and `cinema` (film-title serif, slow
fades); `default` is the plain caption. `framing` is how a clip of another
shape fills the frame: `fill` (crop, the default), `blur` (the whole clip over
a blurred copy of itself) or `fit` (bars). `beat_fx` with `source: "kick"` reads
the drums stem when the song has been split (`/api/assets/{id}/stems`); `source`
can also be `drums`, `bass`, `vocals` or `other` (that stem's own attacks; before
the split they fall back to the kick).

## Configuration file

`data/backend.json` (written by Settings; can be edited by hand):

```json
{
  "comfy": {"url": "http://127.0.0.1:8188"},
  "faustus": {"url": "http://127.0.0.1:8000", "token": "..."},
  "capabilities": {"music": {"url": "http://127.0.0.1:9000"}},
  "vram_estimates_mb": {"sdxl": 7000, "sd15": 3500, "svd": 10000,
                        "flux": 13000, "kontext": 13000, "wan": 12000, "ace": 8000,
                        "esrgan": 2500, "birefnet": 3500},
  "bg_removal_model": "birefnet.safetensors",
  "import_roots": ["D:\\Music", "E:\\Photos"],
  "render_pool": ["http://127.0.0.1:8189", "http://127.0.0.1:8190"],
  "stock": {"pexels": "<api key>", "pixabay": "<api key>"}
}
```

`stock` holds the free Pexels / Pixabay API keys narrated shorts and
`studio_stock_search` use (also read from `PEXELS_API_KEY` /
`PIXABAY_API_KEY`); the API only ever shows their last four characters.

`render_pool` lists extra ComfyUI servers, one per GPU (the same ComfyUI
install started again with `--cuda-device N --port P`). Each gets its own
GPU worker, and all of them take jobs from the one GPU queue, so a batch of
clips renders on every card at once. A pool server that is not answering
takes no jobs. The VRAM check for a job runs against the card of the
server that takes it, and a template can name the card it needs
(`min_card_mb`): that job waits for a server whose card holds it while the
other workers take the rest (when no card is big enough, any worker takes
it). `POST /api/backend` accepts `render_pool` too, and a restart applies a
changed list.

Environment: `PROSPERO_DATA_DIR`, `PROSPERO_ALLOWED_HOSTS`,
`PROSPERO_COMFY_TIMEOUT_S` (ComfyUI timeout. Defaults are 3600 s for video,
1800 s for audio and 1200 s for images), `PROSPERO_GPU_LEASE`, and the shared
Hoard Link overrides such as `HOARD_COMFY_URL`, `HOARD_MUSIC_URL` and
`HOARD_FAUSTUS_URL`. `PROSPERO_FAUSTUS_URL` overrides the copilot endpoint.
A source checkout loads settings from `.env` at the repository root. Variables set
in the process environment take precedence.

## Music generation

Two adapters implement `MusicBackend`: `ComfyMusic` resolves automatically
once ComfyUI's `/object_info` has `TextEncodeAceStepAudio1.5` and a
checkpoint named `ace_step*` (the `ace15_song` template), and `HttpMusic`
below is the fallback for anything else.

### Music backend API (HttpMusic)

Any local server implementing `POST {url}/generate` with
`{"prompt", "lyrics", "duration_s", "seed"}` and answering audio bytes (wav or
mp3) can be configured as `capabilities.music.url`. `studio_status`'s
`music_generation` list says which adapter (if any) is available.
