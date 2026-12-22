# Audiovisual studio

Prospero owns two complete native modules: generation and editing. Both start asleep on each process start. Connecting MCP, listing tools or listing what the studio holds does not construct a native app or resume jobs. Opening a module's page or calling one of its tools starts it; the requests an open tab keeps sending to a module that was stopped do not. `studio_module_set` and the module controls start or stop one by hand. `automatic=false` is the default; previous queued/running work is held until the person explicitly chooses to resume it. Switching a module off disconnects its owned responses, joins its work and closes its services before reporting OFF. Another module does not share that transition lock.

`/` opens the list of videos. The generation client is `/generation/` and the editing client is `/editing/`; both, and the modules page at `/?manage=1` (**Settings > Modules**), are drawn inside one frame (`prosperos_hoard/studio_ui/shell.js`) with the list of places, the search, the language, the theme and the jobs of both modules. `/api/studio/now` feeds that frame without starting a module. There are no iframes, retired-server proxies or executable dependencies on a second repository. `video_export` answers with the finished MP4 of any video, whichever module made it, and `clip_from_image` brings a picture in and animates it in one call.

`video_from_thing` makes an edit from anything the Hub can preview and `video_update` compares it later with its source (`prosperos_hoard/living.py`). The montage keeps, per shot, the picture digest and the words it came from; an update lays the source out on a copy of the timeline as it is now, and the difference is stored as a proposal. Shots taken out or discarded are remembered and do not return. An update nobody decided on is replaced by the next one.

Proposals (`prosperos_hoard/studio_proposals.py`) cover montages and scripts. A tool called under one runs in a database transaction that is rolled back, and what it would have changed is kept as takes, cuts and lines. `/api/family/montage-proposals` gives the timeline its marks and the edit as it would be.

 The existing generation API paths remain available while that module is ON. Voice HTTP and MCP routes also work with Generation OFF. They start a voice runtime on demand and share the persisted voice jobs without starting the generation workers. Editing retains its native API under `/editing/api/`, including project/media/preview/render/history/creative-engine tools. Model, codec, hardware and external generation-service prerequisites remain necessary for the corresponding functions.

## Setup from source

Use Python 3.13 and Node 22.13 or later. Install `requirements-lock.txt` into a local virtual environment, then run `python scripts/build_studio_assets.py` to build both clients. Fonts come with the common family theme. `scripts/start.ps1` does these steps when needed; it does not compile Rust or install models. Native editing engines can be built explicitly with `python native/editing/build.py` (Cargo is required, new builds use two jobs). Install the Playwright Chromium runtime explicitly for HTML motion rendering with `python -m playwright install chromium`. Optional speech recognition and optical-flow analysis are in `pip install -e ".[editing-analysis]"`; these do not download model weights. ffmpeg/ffprobe are needed by media operations. No engine or model is installed by opening a catalogue.

Run `python -m prosperos_hoard --no-browser` or the normal launcher. `--data-dir <isolated-directory>` is suitable for QA. The owner port remains 8815 by default. Source installation is the supported delivery here; a standalone wheel, installer or desktop redistribution has not been certified.

## Projects, scenes and results

With the local Hub available, Prospero routes ComfyUI start and stop requests through it. A local service and its
generation jobs share one GPU reservation. `studio_service_start` accepts a numeric GPU index or `"auto"`.
Pass a granted `lease_id` to attach a manual reservation to a new local CUDA service. The response to a newly
started Hub service includes an undo for that process. Standalone
installations use their local launcher when the Hub is unavailable.

The common project selector lists native generation projects/cuts only from enabled modules. Create/select an audiovisual project and choose an existing generated timeline; activate editing before transferring. The transfer calls the owned timeline importer directly and produces a real editing project, not a link-only placeholder. Production export uses that same internal handoff. Native project and timeline identifiers, exact source snapshots, target document revisions and transfer receipts are persisted in `studio-projects.sqlite3`. Existing revisions are retained; transferring a changed cut records a further revision. Editing can then use the complete native timeline, effects, subtitles, text editing, plans, preview/export and creative engines.

Original assets are referenced by their existing paths. They are not copied, moved or deleted. An unavailable source is reported in the transfer result's `skipped` entries. The XML artifact is identified by its SHA-256 and served through the registered project receipt, including range requests. Common projects, revision snapshots and exported XML remain readable while both modules are OFF. Native editing/export formats remain available: `.lumotion`, `.lumedit`, `.lumiere-edit.project`, OTIO, FCP7 XML, EDL and the original subtitle/text formats. Generation's existing project, production, cast, recipe, graphics, voice and media features remain in its native client and tools.

## API and MCP

The [native MCP catalogue](../prosperos_hoard/studio_mcp_catalog.json) contains
Generation, Editing and the common control, project, video and proposal tools. Generation
MCP schemas keep the original wrapper arguments and image results. The HTTP
catalogue is maintained separately. The common tools are `audiovisual_objects`,
`studio_modules`, `studio_module_set`, `audiovisual_projects`,
`studio_project_create` and `studio_project_transfer`. `studio_projects` lists
Generation projects. Authenticated writes require a reason and record the
agent session. Activating a module with `studio_module_set` requires the owner
token or an agent token with the `all` profile. A `drafts` token returns
`profile_forbidden` even with a valid reason. A lost response from an Editing
or common write reports an uncertain outcome. Read the current object state
before repeating the write.

The owner MCP token continues to live at `<owner-data>/mcp-token`. The common dispatcher substitutes the editing master token internally for calls authenticated with that owner master token. Existing per-agent token registries are preserved separately; native editing tokens are used through `/editing/api/agent/*`. Automatic migration or equivalence of old per-agent token registries is not implemented. Do not overwrite either token file during a data transition.

## Global text and vision model

Prospero uses only Faustus's configured global model for text and vision inference.
A job pins `endpoint_id`, `model` and `connection_revision` and sends the
expected values with each request. Each new job resolves the selection again.
Prospero reports errors for a stale selection, an unavailable service, a missing
vision capability or an incomplete reply. Semantic JSON repair stays within
the same selection. Image, audio and video services use their own configuration.

The model connection uses `/api/global-model` and
`/api/global-model/v1/chat/completions` in Faustus. Configure the Faustus
endpoint in Settings or through `HOARD_FAUSTUS_URL`.

## Data transition (operator step, not performed here)

Keep the existing Prospero data root and configuration unchanged. The editor's owned default is `<owner-data>/editing`. Stop and quiesce both old and new owners before moving any real data, and inventory open jobs, database WAL/SHM sidecars, externally referenced files, native project paths and identity/token/configuration files. The machine-readable inventory in `editing-origin/MIGRATION.json` records what must be preserved. Existing editing IDs, database contents, uploads, creative source/history files and exports must move together; do not create symlinks or duplicate production data. Absolute external media paths and historical links need operator verification rather than rewriting them blindly. No actual data migration, old-app retirement, alias installation or real-profile validation was performed in this task.

## Verification boundaries

The task receipt records synthetic API and real stdio MCP transfer/reopen/OFF checks, native tests and the two native Rust binary hashes. Headless HTML worker tests exercise their rendering runtime, but do not constitute visual approval of either client. Coordinator CUA, real-data continuity, deployment of the global-model contract, live models and optional hardware/model paths remain separate acceptance steps. Theseus is incomplete and paused and is outside this merger.

Every screen offers English and Spanish.

CAS2 correction: repeated caller cancellation now retains owned cleanup until its task finishes before publishing OFF. Response URL scoping applies only to known derived link fields and native media URL maps; native documents, snapshots, manifests, text and disk paths remain exact.


### Sonda HTTP de Lumiere / Lumiere HTTP link probe

`GET /compat/editing/api/agent/tools` anuncia `lumiere_link_health`.
La llamada a `POST /compat/editing/api/agent/call` pide token del puente y un
objeto de argumentos vacío. El propietario responde con el módulo apagado,
sin delegar en el motor ni registrar una operación.

The compatibility HTTP catalogue advertises the probe. The owner answers
the authenticated call with empty arguments even while the module is off,
without dispatching to the engine or logging a workload.
