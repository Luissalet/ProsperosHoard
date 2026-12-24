// Thin typed client for the Prospero's Hoard HTTP API (see docs/API.md).
import { detectLang } from "./i18n";
import { errorText } from "./messages";

export type Kind = "image" | "video" | "audio" | "lyrics" | "font" | "layout";

export interface ImageComparison {
  width: number; height: number; changed_pixels: number; changed_box: number[] | null;
  inside_pixels: number; inside_changed_pixels: number; outside_pixels: number; outside_changed_pixels: number;
  _image: { data: string; mime: string };
}

export interface QrScene { payload: string; duration_s: number; caption: string }
export interface QrReport {
  verified: boolean; checked_frames: number; expected_frames: number; undecodable_frames: number;
  mismatched_frames: number; payloads: string[]; video_sha256: string; asset_id: string;
}

export interface ClipReview {
  asset_id: string;
  vision: string;
  notice: string;
  item: { verdict: string; reasons: string[]; score?: number;
    model?: { skipped?: string; reason?: string; [key: string]: string | number | null | undefined };
    visual_review?: { status: string; sample_count?: number; full_playback_reviewed: false } };
}

export interface SpatialItem { id: string; kind: "object" | "text"; caption: string; text?: string; box: [number, number, number, number]; reference_asset_id?: string; fill?: string; colour?: string }
export interface SpatialDocument { format: "prospero.composition/1"; width: number; height: number; caption: string; items: SpatialItem[] }
export interface SpatialSource { id: string; project_id: string; name: string; parent_id: string | null; document: SpatialDocument }

export interface PixelEffectParams {
  effect: "rift" | "flame" | "bloom";
  palette: "tide" | "sunset" | "iris";
  size: number; frames: number; fps: number; seed: number;
}

export interface PixelEffectResult {
  _image?: { data: string };
  asset_id?: string;
  pack_url?: string;
  meta: { columns: number; duration_ms: number; size: { w: number; h: number } };
}

export interface Recipe {
  operation?: string;
  backend?: string;
  template?: string;
  template_hash?: string;
  checkpoint?: string;
  params?: Record<string, unknown>;
  input_asset_ids?: string[];
  elapsed_s?: number;
  prompt?: string;
  style?: string;
  fields?: Record<string, unknown>;
  variant?: string;
  derived_from?: string;
  rerun?: string;
  text?: string;
  provider?: string;
  timeline_id?: string;
  quality?: string;
  created_at?: string;
  [key: string]: unknown;
}

export interface Section {
  label: string;
  start_s: number;
  end_s: number;
  energy: "low" | "mid" | "high";
}

export interface Analysis {
  duration_s: number;
  tempo_bpm: number | null;
  beat_times: number[];
  downbeats: number[];
  sections: Section[];
  notes?: string;
}

export interface RetakeWord { start_s: number; end_s: number; word: string; estimated?: boolean }

export interface RetakeReport {
  cut_start_s: number; cut_end_s: number; timing_cut_s: [number, number]; snapped: boolean;
  cut_by?: ("pause" | "valley" | "timing")[]; replacement_s: number; duration_before_s: number; duration_after_s: number;
  shift_after_cut_s: number; replaced: string; new_text: string; first_word: number; last_word: number;
  auk?: { instruction: string; variant: string; chosen_seed: number;
    final_check?: {status: "match" | "review" | "unavailable"; expected: string; heard: string};
    candidates: { seed: number; heard: string; matched: boolean }[] };
}

export interface AukStatus { installed: boolean; reason?: string; variant?: string; home?: string }

export interface Asset {
  id: string;
  project_id: string;
  kind: Kind;
  name: string | null;
  file_path: string;
  mime: string | null;
  width: number | null;
  height: number | null;
  duration_s: number | null;
  thumb_path: string | null;
  tags: string[];
  rating: number;
  favourite: boolean;
  notes: string | null;
  source: "import" | "generated" | "derived" | "rendered";
  recipe: Recipe | null;
  created_at: string;
  waveform?: number[] | null;
  analysis?: Analysis | null;
}

export interface ManimStatus {
  installed: boolean; version: string | null; pin: string; python_required: string; environment: string;
  python_found: string | null; env: Record<string, string>; hint: string | null;
}
export interface ManimExample { id: string; kind: "2d" | "3d"; title: string; description: string; code: string }
export interface ManimCheck {
  ok: boolean; scene: string; code: string; duration_s: number; plays: number; layout: string | null; layout_problems: string[];
  timeline: { n: number; start_s: number; end_s: number; line: number; what: string }[];
  storyboard_asset_id?: string; written_by_model?: boolean; attempts?: number;
}

export interface PromoKit {
  id: string; url: string; host: string; site_name: string; headline: string; value_prop: string; phrases: string[]; language: string;
  colors: { hex: string; role: string; derived: boolean }[]; palette: Record<string, string>;
  fonts: { display: { family: string; source: string }; body: { family: string; source: string } };
  logo: { width: number; height: number; luminance: number } | null; assets?: Record<string, string>;
}
export interface PromoOptions {
  vibes: Record<string, { label: string; bpm: number; about: string; sound?: string; transition?: string }>; formats: Record<string, { width: number; height: number }>;
  fps: number[]; length_s: { min: number; max: number; default: number }; min_hold_s?: number; custom_script?: string[];
}

export interface Paged<T> {
  items: T[];
  has_more: boolean;
  next_offset: number | null;
}

export interface Project {
  id: string;
  name: string;
  brief: string | null;
  cover_asset_id: string | null;
  auto_cover_asset_id?: string | null;   // the newest favourite / image when no cover was chosen
  /** one of IMAGE_ENGINES ("auto" by default): what Generate and productions use unless a run overrides it */
  image_engine?: ImageEngine | null;
  created_at: string;
  updated_at: string;
  counts: Record<string, number>;
  deleted_at?: string | null;
}

export interface TrashedProject extends Pick<Project, "id" | "name" | "brief" | "cover_asset_id" | "counts"> {
  deleted_at: string;
  productions: string[];
}

export type ImageEngine = "auto" | "moss_turbo" | "moss" | "qwen21" | "qwen21_turbo" | "klein" | "flux" | "sdxl";
export const IMAGE_ENGINES: ImageEngine[] = ["auto", "moss_turbo", "moss", "qwen21", "qwen21_turbo", "klein", "flux", "sdxl"];
/** Model names are not translated; "auto" is (see i18n engineAuto). */
export const ENGINE_NAMES: Record<Exclude<ImageEngine, "auto">, string> = {
  moss_turbo: "MOSS-Image Turbo", moss: "MOSS-Image", qwen21: "Qwen-Image 2.1", qwen21_turbo: "Qwen-Image 2.1 Turbo", klein: "FLUX.2 klein", flux: "Flux", sdxl: "SDXL",
};

export interface Voice {
  backend?: string;
  voice_id?: string;
  speed?: number;
}

export type CastElement = "character" | "location" | "prop";

export interface Character {
  id: string;
  project_id: string;
  name: string;
  element?: CastElement;
  role: string | null;
  bio: string | null;
  prompt: string | null;
  negative: string | null;
  palette: string[];
  reference_asset_ids: string[];
  canonical_asset_id: string | null;
  voice: Voice | null;
  notes: string | null;
  /** Raw stored kit (as `store.get_character` returns it, not the summarized `/kit` view): `{}` until the
   * character's first kit action. Adapters here match `Adapter`; use for badges (e.g. "LoRA · qwen_image"). */
  kit?: {
    trigger?: string;
    use_adapters?: boolean;
    adapters?: Adapter[];
    dataset?: unknown[];
    sheet?: { asset_ids?: string[]; contact_sheet_id?: string; views?: string[] };
    identity?: { threshold?: number };
    library?: { id: string; version: number };
  };
}

// ------------------------------------------------------------ character kit

export interface AdapterTrained {
  steps: number;
  rank: number;
  images: number;
  resolution: number;
  trainer: string | null;
}

export interface Adapter {
  id: string;
  arch: string;
  lora_name: string;
  strength: number;
  trigger: string;
  enabled: boolean;
  installed: boolean;
  source: "trained" | "imported" | "pack";
  created_at: string;
  trained?: AdapterTrained;
  eval?: { identity: number; samples: string[] };
}

export interface KitSummary {
  trigger: string;
  use_adapters: boolean;
  adapters: Adapter[];
  dataset: { items: number; included: number };
  sheet: { views: number; contact_sheet_id: string | null };
  references: number;
  identity_threshold: number;
  library: { id: string; version: number } | null;
  last_change: { at?: string; event?: string; detail?: string };
}

export interface CharKitView extends KitSummary {
  character_id: string;
  name: string;
  history: { at: string; event: string; detail?: string }[];
  sheet_asset_ids: string[];
  views: string[];
  default_views: string[];
}

export interface DatasetItem {
  asset_id: string;
  caption: string;
  include: boolean;
  view?: string;
  source: "canonical" | "reference" | "sheet" | "take" | "import" | "pack";
  width?: number | null;
  height?: number | null;
  thumb?: string | null;
  identity?: number | null;
  identity_method?: string | null;
}

export interface DatasetReport {
  images: number;
  excluded: number;
  small: string[];
  blurry: string[];
  duplicates: string[][];
  captions_without_trigger: string[];
  warnings: string[];
  ready: boolean;
}

export interface DatasetView {
  character_id: string;
  trigger: string;
  items: DatasetItem[];
  report: DatasetReport;
}

export interface TrainPlan {
  arch: string;
  plan: {
    steps: number; rank: number; lr: number; resolution: number; batch_size: number;
    save_every: number; sample_every: number; est_vram_mb: number; est_minutes: number; warnings: string[];
  };
  dataset: DatasetReport;
  trainer: string | null;
  trainer_problem: string | null;
  base_model: string | null;
  base_hint: string | null;
  lora_dir: string | null;
  ready: boolean;
}

export interface TrainerStatus {
  name: string;
  kind: "ai_toolkit" | "musubi" | "custom" | "fake";
  ok: boolean;
  reason: string;
  archs: string[];
  dir: string;
}

export interface TrainerEntry {
  kind: "ai_toolkit" | "musubi" | "custom" | "fake";
  name: string;
  dir: string;
  python?: string;
  command?: string[];
}

export interface TrainingSettings {
  lora_dir?: string;
  gpu?: string | number;
  trainers?: TrainerEntry[];
  base_models?: Record<string, string>;
}

export interface TrainersInfo {
  trainers: TrainerStatus[];
  lora_dir: string | null;
  lora_dir_ok: boolean;
  gpu: string | number;
  base_models: Record<string, string>;
  archs: Record<string, { label: string; est_vram_mb: number; sec_per_step: number; base_hint: string; trainers: string[] }>;
}

export interface TrainStatus {
  character_id: string;
  runs: (Job & { run_id?: string | null; arch?: string | null })[];
  adapters: Adapter[];
}

export interface Take {
  asset_id: string;
  kind: "image" | "video";
  name: string | null;
  created_at: string;
  take: number;
  takes_in_shot: number;
  take_key: string;
  seed?: number;
  prompt?: string | null;
  adapters: string[];
  identity: number | null;
  identity_method: string | null;
  is_reference: boolean;
  is_canonical: boolean;
  in_dataset: boolean;
  rejected: boolean;
  is_sheet: boolean;
  rating: number;
  favourite?: boolean;
}

export interface TakesList {
  character_id: string;
  name: string;
  total: number;
  shots: number;
  items: Take[];
}

export interface PackExport {
  file: string;
  bytes: number;
  download: string;
  name: string;
  images: number;
  dataset: number;
  adapters: number;
  adapters_without_weights: string[];
}

export interface PackInspect {
  name: string;
  role: string | null;
  look: string | null;
  exported_at?: string;
  app?: string;
  trigger?: string;
  canonical: boolean;
  references: number;
  sheet_views: string[];
  dataset: number;
  adapters: { arch: string; lora_name: string; strength: number; weights: boolean }[];
  bytes: number;
}

export interface PackImportResult {
  character_id: string;
  name: string;
  canonical_asset_id: string | null;
  references: number;
  sheet: number;
  dataset: number;
  adapters: number;
  adapters_installed: number;
  notes: string[];
}

export interface LibraryEntry {
  id: string;
  name: string;
  role: string | null;
  look: string | null;
  version: number;
  versions: number;
  updated_at: string;
  adapters: string[];
  has_preview: boolean;
  origin?: { project_id: string; character_id: string };
}

export interface LibraryVersion {
  v: number;
  at: string;
  note: string;
  bytes: number;
  adapters: string[];
  look: string | null;
  canonical: boolean;
  dataset: number;
  changes: string[];
}

export interface LibraryHistory {
  id: string;
  name: string;
  versions: LibraryVersion[];
  origin?: { project_id: string; character_id: string };
}

export interface LibrarySaveResult {
  id: string;
  version: number;
  bytes: number;
  changes: string[];
  adapters_without_weights: string[];
}

export interface Group {
  id: string;
  project_id: string;
  name: string;
  concept: string | null;
  member_ids: string[];
  logo_asset_id: string | null;
  colours: string[];
}

export interface StylePreset {
  id: string;
  name: string;
  prompt_prefix: string;
  prompt_suffix: string;
  negative: string;
  defaults: Record<string, string | number>;
  is_builtin: number;
  // how the style draws titles and lyrics (motion graphics)
  technique?: string | null;
  palette?: string[];            // #hex: background, ink, accent, accent 2, muted
  motion?: GraphicMotion;
  signature_transition?: string | null;
  quality?: number;              // 0-3 stars
  pitfalls?: string | null;
  typography?: GraphicTypography;
  project_id?: string | null;
}

export interface GraphicMotion { easing?: string; bezier?: number[] | null; stagger_s?: number; stepped_fps?: number; pop?: number }
export interface GraphicTypography {
  fonts?: { display?: string; body?: string };
  weight?: { display?: number; body?: number };
  case?: string; tracking?: number; align?: string;
  background?: { kind?: string; grain?: number };
  fx?: { glow?: number; shadow?: string; shadow_px?: number; rgb_split?: number; jitter_deg?: number; scanlines?: number; rule?: boolean };
}
export interface GraphicLook extends GraphicTypography { palette?: string[]; motion?: GraphicMotion; transition?: string }
export interface GraphicSpec {
  grammar: "kinetic_lyrics" | "title_card" | "lower_third" | "outro_card";
  mode?: "clip" | "overlay";
  style?: string;
  look?: GraphicLook;
  data?: Record<string, unknown>;
  cues?: { at: number; kind: string }[];
  safe?: { top?: number; bottom?: number; side?: number };
  seed?: number;
  suppress_captions?: boolean;
}
export interface GraphicOptions {
  grammars: string[]; modes: string[]; default_mode: Record<string, string>; transitions: string[]; easings: string[]; layouts: string[];
  backgrounds: string[]; shadows: string[]; cases: string[]; aligns: string[]; cue_kinds: string[]; fonts: string[]; palette_roles: string[];
  default_look: GraphicLook & { palette: string[] }; aspects: string[];
}
export interface StyleCardInput {
  name?: string; from_card?: string; technique?: string; palette?: string[]; motion?: GraphicMotion; signature_transition?: string | null;
  quality?: number; pitfalls?: string; typography?: GraphicTypography; prompt_prefix?: string; prompt_suffix?: string; negative?: string;
}
export interface StyleCard {
  id: string; name: string; builtin: boolean; quality: number; palette: string[]; signature_transition: string | null; motion: GraphicMotion;
  technique: string; pitfalls: string; typography: GraphicTypography; prompt_prefix: string; prompt_suffix: string; negative: string;
}

export type JobState = "queued" | "waiting_gpu" | "running" | "done" | "failed" | "cancelled";

export interface Job {
  id: string;
  project_id: string | null;
  type: string;
  lane: "gpu" | "cpu";
  state: JobState;
  progress: number;
  message: string | null;
  params: Record<string, unknown>;
  outputs: { asset_ids?: string[]; asset_id?: string; [k: string]: unknown } | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  log_excerpt: string | null;
  cancel_requested: boolean;
}

export interface Clip {
  asset_id: string;
  kind: "image" | "video";
  start_s: number;
  duration_s: number;
  trim_start_s?: number;
  source_fit?: "stretch" | "hold" | "error";
  synced?: boolean;
  ken_burns?: { zoom_start: number; zoom_end: number; pan: string };
  transition_in?: { type: string; duration_s: number };
}

export interface LyricClip {
  text: string;
  start_s: number;
  end_s: number;
  karaoke: boolean;
}

export type BeatSource = "kick" | "beats" | "downbeats" | "drums" | "bass" | "vocals" | "other";
export interface Finishing {
  color_grade?: "teal_orange" | "sodium_night" | "bleach_bypass";
  grain?: number;
  vignette?: boolean;
  drawings?: number;
  letterbox?: boolean;
  glitch_on_downbeats?: boolean;
  lyric_style?: "default" | "horror" | "bold" | "pop" | "pulse" | "typewriter" | "handwritten" | "cinema";
  framing?: "fill" | "blur" | "fit";
  beat_fx?: { source?: BeatSource; zoom?: number; flash?: number; shake?: number };
}

export interface Timeline {
  finishing?: Finishing;
  id: string;
  project_id: string;
  name: string;
  aspect: string;
  fps: number;
  width: number;
  height: number;
  audio_asset_id: string | null;
  tracks: ({ type: "visual"; clips: Clip[] } | { type: "lyrics"; clips: LyricClip[] })[];
  created_at: string;
  updated_at: string;
}

export interface Board {
  id: string;
  project_id: string;
  name: string;
  kind: string;
  items: { asset_id: string; note: string }[];
}

export interface TemplateField {
  name: string;
  type: "text" | "image" | "colour";
  required: boolean;
  description: string;
}

export interface DesignTemplate {
  template: string;
  width: number;
  height: number;
  variants: string[];
  fields: TemplateField[];
}

export interface Composed {
  positive_prompt: string;
  negative_prompt: string;
  matched_characters: string[];
  matched_elements?: string[];
  element_references?: { name: string; element: CastElement; asset_id: string }[];
  added_references?: { name: string; element: CastElement; asset_id: string; index: number }[];
  unknown_mentions: string[];
  reference_asset_id: string | null;
  style: string | null;
  style_defaults: Record<string, string | number>;
}

export interface Resolution {
  capability: string;
  provider: string | null;
  url: string | null;
  model: string | null;
  state: string;
  reason: string;
  details: Record<string, unknown>;
}

export interface BackendStatus {
  demo: boolean;
  hoard_link: Record<string, Resolution>;
  comfy: {
    reachable: boolean;
    url?: string | null;
    reason?: string | null;
    checkpoints?: string[];
    vram_free_mb?: number | null;
    devices?: { name: string; vram_total_mb: number; vram_free_mb: number }[];
    version?: string;
    /** built-in template -> "ready" or what this ComfyUI lacks to run it */
    templates?: Record<string, "ready" | { missing?: string[]; invalid?: string[] }>;
  };
  ffmpeg: { found: boolean; path: string | null; version: string | null };
  piper: { installed: boolean };
  fonts_bundled: string[];
  comfy_dedicated?: boolean;
  vram_estimates_mb: Record<string, number>;
  music: { name: string; available: boolean; reason: string }[];
  overrides: {
    faustus_url?: string | null; comfy_url?: string | null;
    /** every folder imports may read from: the built-in ones first, then the configured ones (resolved, deduplicated) */
    import_roots: string[];
    /** only the folders configured in Settings, as saved (older servers omit it) */
    import_roots_user?: string[];
  };
  token_set: boolean;
  services?: ServicesStatus;
}

export interface ImageEngines {
  krea2?: { template: string; ready: boolean; missing: string[] };
  engines: string[];
  auto_resolves_to: string;
  installed: Record<string, boolean>;
  /** what each file-checked engine still lacks ("UNETLoader.unet_name=x") */
  missing?: Record<string, string[]>;
  project_default: string;
  live: boolean;
  models: Record<string, string[]>;
  vram_mb: Record<string, number | null>;
}

export interface VideoShot {
  prompt: string;
  lead: boolean;
  motion: "move" | "still";
  motion_prompt: string;
  section: string;
}

export interface VideoDraft {
  title: string;
  world_look: string;
  world_negative: string;
  song?: { tags: string; lyrics: string; bpm: number; key: string; language: string; duration: number };
  shots: VideoShot[];
  warnings?: string[];
  critique?: { issues: string[]; revised: boolean };
  first_shots?: VideoShot[];   // the shot list before the critic's rewrite
}

export interface TrashItem {
  id: string;
  project_id: string;
  kind: string;
  name: string | null;
  deleted_at: string;
  thumb: string | null;
  detached: number;
}

export interface GpuMemory {
  gpus: { index: number; name: string; used_mb: number; free_mb: number; total_mb: number; services: string[]; others: number;
    util?: number | null; temp?: number | null; power?: number | null; power_limit?: number | null }[];
  host?: { cpu_count?: number; cpu_pct?: number; ram?: { total_mb: number; used_mb: number; free_mb: number };
    commit?: { total_mb: number; used_mb: number }; swap?: { total_mb: number; used_mb: number } };
  services: { id: string; label: string; kind: string; state: string; url: string; gpus: number[]; stoppable: boolean;
    started_by: string | null; held_mb: number | null; models: { name: string; vram_mb?: number }[] }[];
  vram_estimates_mb: Record<string, number>;
  main_comfy: string | null;
}

export interface LocalService {
  id: string;
  kind: "comfyui" | "ollama" | "command";
  label: string;
  capabilities: string[];
  url: string;
  install: string | null;
  problem: string | null;
  command: string | null;
  state: "running" | "starting" | "down" | "unavailable";
  // running but slow to answer its health page (in the middle of a render)
  busy?: boolean;
  pid: number | null;
  started_by: string | null;
  stoppable: boolean;
  startable: boolean;
  gpu: number | null;
  log: string | null;
  role?: "main" | "render_pool" | "other";
}

export interface ServicesStatus {
  items: LocalService[];
  gpus: { index: number; name: string; free_mb: number; total_mb: number }[];
  demo: boolean;
  autostart_comfy: boolean;
  main_comfy: string | null;
  comfyui: { dir: string | null; python: string | null; problem: string | null; gpu: number | "auto"; args: string[] };
  ollama: { exe: string | null };
  config_path: string;
  logs_dir: string;
}

export interface ServiceStart {
  ok: boolean;
  service?: string;
  already?: boolean;
  ready?: boolean;
  state?: string;
  error?: string;
  detail?: string;
  results?: ServiceStart[];
}

export interface AgentCall {
  id: string;
  tool: string;
  args_summary: string;
  duration_ms: number;
  ok: boolean;
  error: string | null;
  created_at: string;
}

export interface WorkflowSpec {
  template: string;
  name?: string;
  kind: string;
  vram_class: string;
  map: Record<string, string>;
  builtin: boolean;
  requires_reference?: boolean;
  auto_detected?: boolean;
  output_node?: string;
  extra_image_nodes?: string[];
  app?: WorkflowApp;
}

// An imported workflow app: its form, each input bound to a node field.
export interface AppInput {
  key: string;
  label: string;
  type: string;
  bind: string;
  help?: string;
  required?: boolean;
  options?: (string | number | { value: string | number; label: string })[];
  min?: number;
  max?: number;
  step?: number;
  default?: string | number | boolean;
  slot?: number;
}

export interface WorkflowApp {
  id: string;
  name: string;
  section: string;
  description: string;
  inputs: AppInput[];
}

export interface AppImportResult {
  imported: { template: string; name: string; kind?: string; section: string; inputs: string[]; folder?: string | null;
    ready?: boolean | null; missing_nodes?: number; missing_models?: number; copy_text?: string }[];
  failed: { folder?: string | null; error: string }[];
  ready: number;
  summary: string;
}

export interface CuratedVoice {
  id: string;
  lang: string;
  label: string;
  size_mb: number;
  downloaded: boolean;
}

// ------------------------------------------------------------ voice studio

export interface EngineCapabilities {
  languages: string[];
  cloning: boolean;
  streaming: boolean;
  needs_gpu: boolean;
  multi_speaker: boolean;
}

export interface EngineStatus {
  id: string;
  label: string;
  kind: "tts" | "stt";
  installed: boolean;
  capabilities: EngineCapabilities;
  install_hint: string | null;
  reason: string;
  voices?: string[];
  default_voice?: string;
  manual_setup?: boolean;
  short_lines_only?: boolean;
  max_text_chars?: number;
  style?: { field: string; type: string; max_chars: number };
}

export interface VoiceSpec {
  lexicon?: Record<string, string>;
  engine_id?: string | null;
  voice_id?: string | null;
  voice_ref?: string | null;
  preset?: string | null;
  speed?: number | null;
  pitch?: number | null;
  style?: string | null;
  language?: string | null;
}

export interface VoiceQuality {
  duration_s: number;
  snr_db: number;
  clipping_pct: number;
  warnings: string[];
  ok: boolean;
}

export interface StudioVoice {
  id: string;
  name: string;
  engine_id: string;
  language: string | null;
  cloned: boolean;
  has_sample: boolean;
  quality: VoiceQuality;
  presets: string[];
  tags: string[];
  project_id: string | null;
  created_at: string;
}

export interface WordDifference {
  expected: string;
  recognized: string;
  truncated: boolean;
  first_word: number | null;
  last_word: number | null;
  start_s: number;
  end_s: number;
}

export interface WordPage {
  review?: { total: number; items: WordDifference[]; offset: number; next_offset: number | null };
  words: (RetakeWord & { index: number })[];
  word_count: number;
  word_offset: number;
  next_offset: number | null;
  transcript_id: string;
}

export interface TranscriptSegment {
  start_s: number;
  end_s: number;
  text: string;
  words: { start_s: number; end_s: number; word: string }[];
}

export interface Transcript {
  engine_id: string;
  language: string | null;
  text: string;
  segments: TranscriptSegment[];
  srt: string;
  vtt: string;
  txt: string;
}

export interface DubSegment {
  index: number;
  start_s: number;
  end_s: number;
  source_text: string;
  translated_text: string;
  /** "untranslated": the model never gave a translation and the source line was kept. */
  translation?: "ok" | "retried" | "untranslated";
  engine_id?: string;
  fit?: { source_duration_s: number; target_duration_s: number; applied_factor: number; clamped: boolean; borrowed_gap_s?: number; strategy?: DubFitStrategy };
  /** The three translation steps ("adapt" mode): the faithful line, what the critique found, the line that was voiced. */
  translation_steps?: { literal: string; issues: string[]; adapted: string; fallback?: "reflect" | "adapt" };
  /** Smart fit: where the line sits in the retimed video (the source times are start_s / end_s). */
  timeline?: { start_s: number; end_s: number };
  plan?: DubPlan;
  qc?: DubQc;
}

/** How the smart fit made a clip fit: gap borrowed, audio speed-up, picture slow-down (a duration multiplier), tail cut. */
export interface DubFitStrategy {
  kind: "fits" | "gap" | "audio" | "audio+video" | "trimmed";
  borrow_gap_s: number;
  window_s: number;
  audio_factor: number;
  video_factor: number;
  trim_s: number;
}

/** How a translated line's estimated speech time compares with the slot the original leaves for it. */
export interface DubPlan {
  est_s: number;
  slot_s: number;
  own_s?: number;
  gap_s?: number;
  factor: number;
  class: "fits" | "tight" | "impossible";
  beyond_hard?: boolean;
  shortened_from?: string;
  shorten?: "shortened" | "unchanged" | "no_llm" | "error";
}

/** What a transcription of the synthetic clip heard against the requested text (wer, or cer for ja/zh/ko/th). */
export interface DubQc {
  status: "ok" | "skipped";
  metric?: "wer" | "cer";
  wer?: number;
  cer?: number;
  hyp?: string;
  threshold?: number;
  flagged: boolean;
  reason?: string;
}

export interface DubSummary {
  fits: number;
  tight: number;
  impossible: number;
  shortened: number;
  flagged: number;
  qc_skipped: number;
  untranslated?: number;
  calibrated_cps?: number | null;
  /** Smart fit only: lines whose picture was slowed down, and the seconds that added to the video. */
  retimed?: number;
  added_s?: number;
}

export interface AudiobookOutputs {
  title: string;
  chapters: { index: number; title: string; start_s: number; end_s: number; duration_s: number }[];
  sentence_count: number;
  format: string;
  duration_s: number;
  final_file?: string;
  srt_file?: string;
  lrc_file?: string;
  asset_ids?: string[];
}

export interface DubOutputs {
  title: string;
  final_video?: string;
  subtitles?: string;
  background_separated?: boolean;
  work_dir?: string;
  segments?: DubSegment[];
  summary?: DubSummary;
  asset_ids?: string[];
}

// ---------------------------------------------------------------- productions

export type ProductionStatus = "queued" | "running" | "awaiting_review" | "done" | "failed" | "cancelled" | "partial";

export interface ProductionSummary {
  slug: string;
  name: string;
  status: ProductionStatus;
  stage?: string | null;
  project_id?: string | null;
  updated_at?: string;
  recipe?: string | null;
  message?: string | null;
  legacy?: boolean;
  animatic?: boolean;
  kind?: "music_video" | "short" | "scene";
  cover?: { asset_id: string; kind: "image" | "video" } | null;
  progress?: { done: number; total: number };
  shot_count?: number;
}

export interface ProductionShot {
  key: string;
  lead: boolean;
  prompt: string;
  seed: number;
  variants: number;
  best: number;
  clips: number[];
  motion: "still" | "move";
  motion_prompt?: string;
  section?: string;
  refs?: ShotRef[];
  motion_ref?: MotionRef;
  crowd?: boolean;   // part of the background cast stands behind it
  sing?: boolean;    // lip sync: its clip sings the stretch it is placed on
  cast?: string[];   // exactly these cast members (by name)
  start_s?: number;  // placed on exactly this stretch of the song
  end_s?: number;
  kind?: "graphic";  // drawn by code (titles, lyrics, lower thirds) instead of generated
  graphic?: GraphicSpec;
  locked?: boolean;  // approved: kept when the rest is regenerated
  continue_from?: string; // its clip starts on the last frame of this shot's clip
}

export interface ShotRef { asset_id: string; use: string }
export interface ShotTakes {
  key: string;
  stills: { variants: string[]; seed?: number; at?: string; current: boolean; best?: string | null }[];
  clips: Record<string, { asset_id: string; quality?: string; seed?: number; at?: string; current: boolean; retake?: boolean; edit?: boolean }[]>;
}
export interface CastMember { asset_id: string; name: string; note?: string }
export interface MotionRef { asset_id: string; start_s: number; prompt: string }

export interface TimedLine { time_s: number; end_s: number | null; text: string; section: string | null }
export interface TextTimingResult {
  lines: { text: string; time_s: number | null; end_s: number | null; section?: string | null; needs_review?: boolean }[];
  timed_lines: number; total_lines: number; complete: boolean; method: string; note?: string;
}

export interface ProductionTiming {
  text_timing?: TextTimingResult;
  shots: Record<string, { start_s: number; duration_s: number; section: string | null }[]>;
  sections: { label: string; kind: string | null; start_s?: number; end_s?: number | null; lines: string[] }[];
  duration_s?: number;
  song_asset_id?: string | null;
  lines?: TimedLine[];
  spans?: Record<string, { start_s: number; end_s: number }>;
  timed?: boolean;
}

export interface SongChange {
  asset_id?: string;
  take?: number;
  compose?: { tags?: string; bpm?: number; duration?: number; key?: string; language?: string; lyrics?: string; count?: number };
  lyrics?: string;
  time_lyrics?: boolean;
  run?: boolean;
}

/** `view.animatic` of a production that has one (compact_view); `false` otherwise. */
export interface ProductionAnimaticView {
  renders: Record<string, string>;
  gpu_minutes_estimate?: number | null;
  clips_planned?: number | null;
  contact_sheet_id?: string | null;
  approved?: boolean;
}

export type ScenePosition = "first" | "middle" | "last";
export type SceneVerdict = "pass" | "defect" | "unclear";
export interface SceneReview {
  status: SceneVerdict;
  sample_window_s?: number;
  samples: { position: ScenePosition; checks: { verdict: SceneVerdict; note: string }[] }[];
}
export interface SceneShot {
  key: string;
  framing: string;
  action: string;
  duration_s: number;
  first_frame_asset_id: string;
  last_frame_asset_id?: string;
  control_asset_id?: string;
  rendered_clip_asset_id?: string;
  clip_asset_id: string | null;
  review: SceneReview | null;
}
export interface ProductionScene {
  character_sheet_asset_id: string;
  preserve_details: string[];
  shots: SceneShot[];
  piece?: { review_status?: "checked" | "provisional" } | null;
}

export interface ProductionView extends Omit<ProductionSummary, "animatic"> {
  scene?: ProductionScene;
  explainer?: ExplainerProject;
  stages?: Record<string, "done" | "partial" | "pending">;
  title?: string;
  topic?: string | null;
  segments?: number;
  publish?: string;
  shots?: number | Record<string, number>;
  narration?: { asset_id: string; duration_s: number; timing: string };
  soundtrack_asset_id?: string;
  lead?: string;
  character_id?: string;
  song_asset_id?: string;
  renders?: Record<string, Record<string, string>>;
  animatic?: ProductionAnimaticView | boolean;
  qa?: { stage: string; passed: number; failed: number; skipped: number; at: string };
  qa_retries?: number;
  next?: string;
  note?: string;
}

export interface ShortSegment {
  text: string;
  visual?: string;
  query?: string;
  source?: "stock" | "generate";
  start_s?: number;
  end_s?: number;
}

export interface ShortScript {
  title?: string;
  description?: string;
  hashtags?: string[];
  source?: string;
  segments: ShortSegment[];
}

export interface ExplainerSource { id: string; title: string; text: string; reference: string }
export interface PortableFigure { format: "vitruvius.figure/1"; document_id: string; revision: number; title?: string; page_id?: string | null; state_id?: string | null; content: Record<string, unknown>; origin?: Record<string, string>; preview: { mime: "image/png"; data: string } }
export interface ExplainerScene { id: string; title: string; narration: string; body: string; source_ids: string[]; source_reviewed?: boolean; asset_id?: string; graphic?: Record<string, unknown>; figure?: PortableFigure | null }
export interface ExplainerProject { production: string; revision: number; sources: ExplainerSource[]; scenes: ExplainerScene[]; review_needed?: string[] }
export interface DirectorOption { id: string; name: string; prompt: string; sets?: Record<string, string> }
export interface DirectorCatalog {
  presets: { id: string; category: "camera" | "epic" | "vfx" | "mood"; name: string; prompt: string }[];
  categories: Record<string, string>;
  moves: string[];
  effects: string[];
  axes: { id: string; name: string; options: DirectorOption[] }[];
  eras: { year: number; prompt: string }[];
  engines: { id: string; name: string }[];
  wordless: {
    kinds: { id: string; name: string }[]; motions: { id: string; name: string }[]; drawings: { id: number; name: string }[]; titles: { id: string; name: string }[];
    sounds: { effects: { id: string; name: string; db: number }[]; ambiences: { id: string; name: string }[]; places: { id: string; name: string }[] };
  };
}
/** The place or a character of a film without a narrator: drawn alone first, then in every shot that names it. */
export interface FilmPerson { name: string; kind: string; look: string }
/** One sound of a shot, `at` seconds from its start. */
export interface ShotSound { sound: string; at: number; place?: string; db?: number; pan?: number; seconds?: number; seed?: number }
export interface DirectorShot {
  id: string; text: string; visual: string; action: string; framing: string; move: string; effects: string[];
  cast: string[]; animate: boolean; still?: string | null; takes?: string[]; clip?: string | null;
  start_s?: number | null; duration_s?: number | null;
  seconds?: number; sounds?: ShotSound[]; motion?: string; quiet?: boolean; layers?: Record<string, unknown>;
}
export interface DirectorDirection {
  picks: Record<string, string>; era: number | null; move: string; effects: string[]; engine: string; takes: number;
  end_frames: boolean; sharp?: boolean; upscale?: boolean; sfx: boolean; cast: string[]; wordless?: boolean; drawings?: number; ambience?: string; title_card?: string; people?: FilmPerson[];
}
export interface DirectorFilm {
  production: string; name: string; status: string; stage?: string | null; title?: string | null; idea?: string;
  direction: DirectorDirection; shots: DirectorShot[]; renders: Record<string, Record<string, string> | undefined>; message?: string | null;
}

export interface ShortShot { key: string; segment: number; index: number; start_s: number; duration_s: number }

export interface StockStatus {
  providers: Record<string, { configured: boolean; key_hint: string | null; get_key: string }>;
}

/** `animatic/plan.json` (GET /api/productions/{slug}/animatic). */
export interface AnimaticPlan {
  production: string;
  made_at: string;
  duration_s: number;
  fps: number;
  cuts_total: number;
  shots: { key: string; lead: boolean; prompt: string | null; motion?: string | null; still: string | null;
           screen_time_s: number; cuts: number; will_be_clip: boolean; clip_keys: string[]; clips_to_render: string[] }[];
  unused_shots: string[];
  clips_planned: number;
  clips_to_render: string[];
  gpu_minutes: number;
  cpu_minutes_renders?: number;
  renders?: Record<string, string>;
  note?: string;
}

export interface ReferenceImpact {
  targets: string[];
  preserved_shots: string[];
  affected: {
    key: string; locked: boolean; continue_from: string | null; clip_ids: string[]; revision_id: string;
    match: { reference_key: string; start_s: number; end_s: number; production_start_s?: number; production_end_s?: number } | null;
  }[];
}

export interface ProductionState {
  style_profile?: { id: string; name: string; target_duration_s: number; applied_at: string; reference?: { duration_s: number } };
  kind?: "short" | "scene";
  slug: string;
  name: string;
  status: ProductionStatus;
  stage: string | null;
  project_id: string | null;
  message: string | null;
  job_id: string | null;
  recipe: { name: string; reuse: string[]; cast: { lead: string } } | null;
  spec: { title?: string; lead?: { name: string; look: string; palette?: string[] }; shots?: ProductionShot[];
          timeline?: { aspects?: string[]; finishing?: Finishing }; cast?: CastMember[]; cast_per_shot?: number } & Record<string, unknown>;
  settings: { animatic: boolean; animatic_autocontinue: boolean; qa: { enabled: boolean; max_retries: number }; clip_quality?: "draft" | "final" };
  done: Record<string, any>;
  lineage: { at: string; stage: string; event: string; [k: string]: unknown }[];
  qa?: { last?: QaScorecard };
  view: ProductionView;
  done_keys?: string[];
  partial?: Record<string, any>;
  timing?: ProductionTiming | null;
}

export interface ScriptSegment {
  id: string; text: string; start_s: number | null; end_s: number | null; shot_key: string | null;
}

export interface QaItem {
  stage: string;
  key: string;
  asset_id: string | null;
  verdict: "pass" | "fail" | "skip";
  score?: number | null;
  reasons: string[];
  checks: Record<string, unknown>;
  model?: { bible?: number; prompt?: number; reference?: number; reason?: string; skipped?: string } | null;
}

export interface QaScorecard {
  production: string;
  stage: string;
  at: string;
  passed: number;
  failed: number;
  skipped: number;
  vision: string;
  items: QaItem[];
}

export interface RecipeSummary {
  name: string;
  title: string;
  created_at: string;
  from_production: string;
  original_lead: string;
  shots: number;
  lead_shots: number;
  clips: number;
  reusable: { song: boolean; frames: number; clips: number };
  warnings: number;
}

export interface StyleProfileShot {
  key: string;
  relative_duration: number;
  span: { start_s: number; end_s: number; duration_s: number };
  palette: string[];
  camera: { observed: boolean; shot_type: string; angle: string; movement: string; note: string };
  transition_in: { type: string; observed: boolean; measured: boolean };
  motion_energy: string;
  notes: string;
}

export interface StyleProfile {
  format: string;
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
  source_reference?: {
    source_path: string;
    filename: string;
    duration_s: number;
    width: number;
    height: number;
    aspect: string;
    fps: number;
    codec: string;
  };
  measured_facts?: {
    duration_s: number;
    shot_count: number;
    cuts_s: number[];
    shot_durations_s: number[];
    dominant_palette: string[];
    shots: any[];
  };
  pacing?: {
    shot_count: number;
    average_shot_duration_s: number;
    pacing_bpm: number;
    rhythm_durations_s: number[];
  };
  shots: StyleProfileShot[];
  palette: string[];
  provenance?: Record<string, unknown>;
}

export interface StyleProfileSummary {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
  shot_count: number;
  duration_s: number;
  pacing_bpm: number;
  palette: string[];
}

export interface ShotComment {
  id: string;
  shot_key: string;
  time_s: number;
  shot_revision: number;
  revision_id?: string;
  current_revision_id?: string | null;
  current_shot_revision?: number;
  is_stale?: boolean;
  author: string;
  content: string;
  kind: "request_change" | "critique" | "note" | "approved";
  resolved: boolean;
  resolution_note?: string | null;
  created_at: string;
  resolved_at?: string | null;
}

export class ApiError extends Error {
  code: string;
  status: number;
  /** The message exactly as the backend sent it (`message` is translated when the UI is in Spanish). */
  original: string;
  constructor(code: string, message: string, status: number, original?: string) {
    super(message);
    this.code = code;
    this.status = status;
    this.original = original ?? message;
  }
}

async function request<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const init: RequestInit = { method, headers: {}, signal };
  if (body instanceof FormData) {
    init.body = body;
  } else if (body !== undefined) {
    init.body = JSON.stringify(body);
    (init.headers as Record<string, string>)["Content-Type"] = "application/json";
  }
  const res = await fetch(path, init);
  const type = res.headers.get("content-type") || "";
  if (!res.ok) {
    let code = `http_${res.status}`;
    let message = res.statusText;
    if (type.includes("json")) {
      const data = await res.json();
      code = data.error || code;
      message = data.message || message;
    }
    // every toast reads the error message: in Spanish it is translated here, once
    throw new ApiError(code, errorText(code, message, detectLang()), res.status, message);
  }
  if (type.includes("json")) return (await res.json()) as T;
  return (await res.blob()) as unknown as T;
}

const q = (params: Record<string, string | number | boolean | undefined | null>) => {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  const text = s.toString();
  return text ? `?${text}` : "";
};


// ------------------------------------------------------------- spaces

export type SpaceNodeType = "text" | "asset" | "cast" | "image" | "video" | "music" | "list" | "note" | "assistant" | "edit" | "combine"
  | "variations" | "group" | "composite" | "clip_edit" | "frame";

export interface SpaceNode {
  id: string;
  type: SpaceNodeType;
  x: number;
  y: number;
  w?: number;
  h?: number;
  data: Record<string, any>;
}

export interface SpaceEdge {
  id: string;
  source: string;
  source_handle?: string | null;
  target: string;
  target_handle: string;
}

export interface SpaceGraph {
  nodes: SpaceNode[];
  edges: SpaceEdge[];
  viewport?: { x: number; y: number; zoom: number };
}

export interface SpaceNodeState {
  status?: "queued" | "running" | "done" | "failed" | "partial";
  outputs?: string[];
  texts?: string[];
  last_frames?: Record<string, string>;
  excluded?: string[];
  error?: string | null;
  jobs?: string[];
  job_states?: { id: string; state: string; progress: number }[];
  runs?: { at: string; outputs: string[]; jobs: string[]; hash: string }[];
  hash?: string;
  ok_hash?: string | null;
  started_at?: string;
  finished_at?: string;
}

export interface Space {
  id: string;
  project_id: string;
  name: string;
  version: number;
  updated_at: string;
  graph: SpaceGraph;
  state: Record<string, SpaceNodeState>;
  deleted_at?: string;
}

export interface SpaceSummary {
  id: string;
  name: string;
  updated_at: string;
  version: number;
  nodes: number;
  cover: string | null;
  app?: boolean;
  deleted_at?: string;
}

export interface SpaceEstimate {
  nodes: { node: string; renders?: number; seconds?: number; templates?: string[]; measured?: boolean; skipped?: boolean; error?: string }[];
  renders: number;
  seconds: number;
  minutes: number;
  vram_mb: number | null;
}

export interface SpaceApp {
  id: string;
  name: string;
  description: string;
  inputs: { node: string; type: "text" | "asset" | "cast"; label: string; kind?: string; value: any }[];
  outputs: { node: string; label: string; kind: string; status?: string; outputs: string[]; texts?: string[]; error?: string | null }[];
}


// ------------------------------------------------------- film language

export type CinemaCategory = "shot" | "angle" | "move" | "lens" | "light" | "composition";
export interface CinemaEntry {
  id: string;
  category: CinemaCategory;
  name: { en: string; es: string };
  what: { en: string; es: string };
  when: { en: string; es: string };
  prompt: string;
  aliases: string[];
  video_only: boolean;
}
export interface CinemaGuide {
  categories: { id: CinemaCategory; name: { en: string; es: string }; aliases: string[] }[];
  items: CinemaEntry[];
}

export const fileUrl = (id: string) => `/generation/api/assets/${id}/file`;
export interface WorkflowCheck {
  workflow: string | null; template?: string; source: string; ok: boolean | null; missing_nodes: number; missing_models: number;
  nodes: { class_type: string; node_ids: string[]; ok: boolean | null; pack?: { name: string; url: string } | null }[];
  models: { node_id: string; class_type: string; input: string; file: string; folder: string; ok: boolean | null; fallback?: string; note?: string }[];
}
export interface WorkflowPreflight {
  ok: boolean | null; source: "live" | "cache" | "none"; workflows: WorkflowCheck[]; missing_nodes: number; missing_models: number;
  copy_text: string; note?: string; production?: string;
}
export interface TreatmentShot { key: string; framing: string; camera: string; duration_s: number; why: string; text?: string }
export interface Treatment {
  logline: string; structures: { name: string; summary: string; beats: string[] }[]; pick: { index: number; why: string };
  benchmark: { learn: string[]; avoid: string[] }; shot_list: TreatmentShot[]; beat_sheet: { t_s: number; section: string; cue: string }[];
  status?: "draft" | "approved"; source?: "model" | "rules"; note?: string; drafted_at?: string; approved_at?: string;
  storyboard?: { asset_id?: string; stills?: number; placeholders?: number; jobs?: Record<string, string> };
}
export interface VerifyCheck { id: string; label: string; status: "pass" | "warn" | "fail"; expected: unknown; actual: unknown }
export interface VerifyReport {
  asset_id: string; platform: string; label: string; ok: boolean; warnings: number; checks: VerifyCheck[];
  media: Record<string, number | string | null>; contact_sheet_asset_id?: string; contact_sheet_error?: string; verified_at: string;
}
export interface ContinuityEntry { kind: string; revision: number; name?: string; descriptor?: string; reference_asset_ids?: string[]; palette?: string[]; voice_id?: string; style?: string }
export interface StaleReason { entry_id: string | null; name?: string; why: string; used_revision: number | null; current_revision: number | null;
  ranges_s?: [number, number][]; repaired_ranges_s?: [number, number][] }
export interface ClipSegment { start_s: number; end_s: number; asset_id: string; entries: Record<string, number>; shot_revision?: number }
export interface ContinuityShot { id: string; start_s?: number; end_s?: number; description?: string; camera?: string; prompt?: string; uses: string[]; references: string[];
  clip: { asset_id: string; operation: string; entries: Record<string, number>; segments?: ClipSegment[] } | null; stale: boolean; stale_reasons: StaleReason[]; revision: number }
export interface ContinuityBible { bible_id: string; name: string; project_id: string; production?: string | null; revision: number; entries: Record<string, ContinuityEntry>;
  shots: Record<string, ContinuityShot>; stale_shots: string[]; accepted_shots: string[]; must_regenerate: { shot_id: string; reasons: StaleReason[]; stale_ranges_s?: [number, number][]; repaired_ranges_s?: [number, number][] }[];
  corrections: { id: string; text: string; status: string; shot_id?: string | null; start_s?: number | null; end_s?: number | null; region?: number[] | null }[];
  provenance: { at: string; asset_id: string; operation: string; shot_id?: string; entries?: Record<string, number>; references?: string[] }[] }
export interface ContinuityBibleBrief { bible_id: string; name: string; revision: number; entries: number; shots: number; stale_shots: string[]; open_corrections: number }
export interface JoinCheck { id: string; label: string; status: "pass" | "warn" | "fail"; expected: unknown; actual: unknown }
export interface JoinReview { asset_id: string; ok: boolean; status: string; warnings: number; failures: number; note: string;
  seams: { t_s: number; frame: number; status: string; checks: JoinCheck[]; strip_asset_id?: string | null }[]; overall: JoinCheck[] }
export interface RegenerateItem { shot_id: string; ranges_s?: [number, number][]; kept_ranges_s?: [number, number][]; prompt?: string;
  references?: string[]; start_image?: string | null; seconds?: number; entries?: Record<string, number>; error?: string }
export interface RegeneratePlan { bible_id: string; items: RegenerateItem[]; count: number; note: string }
export interface RegionReview { rect_px: number[]; frames_checked: number; checks: JoinCheck[]; ok: boolean; failures: number; warnings: number;
  preview_asset_id?: string | null; note: string }
export interface RepairVoice { entry_id: string; revision: number; name: string; engine_id: string; text: string; spoken_s: number; speed: number;
  at_s: number; range_s: number; cut: boolean }
export interface RepairResult { asset_id: string; range_s: number[]; exact_outside: boolean; notes: string[]; join_review?: JoinReview;
  region?: { px: number[]; fraction: number[]; feather_px: number }; region_review?: RegionReview; voice?: RepairVoice;
  untouched?: { identical: boolean | null; frames_compared: number; frames_identical: number; reencoded_range_s: number[] } | null }
export interface ConsistencyReport { warnings: { shot_id: string; entry_id: string; check: string; message: string }[]; note: string }
export interface EditPlan {
  plan_id: string; name: string; project_id: string; status: string; platform: string | null; width: number; height: number;
  fps: number; duration_s: number; clips: number; captions: number; overlays: number; music: boolean;
  loudness: { target_lufs: number; true_peak: number }; steps: string[]; inputs: { asset_id: string; kind: string; name: string }[];
  created_at: string; last_run?: { at: string; asset_id: string; elapsed_s?: number; verify_ok?: boolean };
  last_verify?: VerifyReport; commands?: string[];
}

export const thumbUrl = (a: Pick<Asset, "id" | "thumb_path" | "kind">) =>
  a.thumb_path ? `/generation/api/assets/${a.id}/thumb` : a.kind === "image" ? fileUrl(a.id) : "";

export const api = {
  qrVideo: (body: { project: string; scenes: QrScene[]; aspect: string; fps: number; motion: string; name: string }) =>
    request<{ job: Job }>("POST", "/generation/api/qr/video", body),
  qrVerify: (asset_id: string) => request<{ job: Job }>("POST", "/generation/api/qr/verify", { asset_id }),
  qrReport: (job_id: string) => request<QrReport>("GET", `/generation/api/agent/studio_qr_report?job_id=${encodeURIComponent(job_id)}&limit=0`),
  health: () => request<{ service: string; version: string; demo: boolean; active_jobs: number }>("GET", "/generation/api/health"),
  projects: (query?: string, signal?: AbortSignal) =>
    request<Paged<Project>>("GET", "/generation/api/projects" + (query ? "?" + new URLSearchParams({ query }) : ""), undefined, signal),
  createProject: (name: string, brief?: string) => request<Project>("POST", "/generation/api/projects", { name, brief }),
  project: (id: string) => request<Project>("GET", `/generation/api/projects/${encodeURIComponent(id)}`),
  projectDeletePreview: (id: string) => request<{ id: string; name: string; counts: Record<string, number>;
    productions: { slug: string; name: string | null; status: string }[]; live_jobs: { id: string; type: string; state: string }[] }>(
    "GET", `/generation/api/projects/${id}/delete-preview`),
  deleteProject: (id: string) => request<{ id: string; productions: string[] }>("DELETE", `/generation/api/projects/${id}`),
  restoreProject: (id: string) => request<{ id: string; productions: string[] }>("POST", `/generation/api/projects/${id}/restore`),
  purgeProject: (id: string) => request<{ id: string; assets: number; files_deleted: number; productions_deleted: number }>(
    "POST", `/generation/api/projects/${id}/purge`),
  projectTrash: () => request<{ items: TrashedProject[] }>("GET", "/generation/api/trash/projects"),
  updateProject: (id: string, patch: Partial<Pick<Project, "name" | "brief" | "cover_asset_id" | "image_engine">>) =>
    request<Project>("PATCH", `/generation/api/projects/${id}`, patch),

  characters: (pid: string) => request<{ items: Character[] }>("GET", `/generation/api/projects/${pid}/characters`),
  createCharacter: (pid: string, name: string, fields: Partial<Character>) =>
    request<Character>("POST", `/generation/api/projects/${pid}/characters`, { name, fields }),
  castImport: (body: { card: Record<string, unknown>; source_ref: string; project: string; element: CastElement }) =>
    request<{ character_id: string; name: string; existing: boolean; canonical_asset_id: string | null }>("POST", "/generation/api/agent/cast_import_character", body),
  updateCharacter: (id: string, fields: Partial<Character>) => request<Character>("PATCH", `/generation/api/characters/${id}`, { fields }),
  deleteCharacter: (id: string, force = false) =>
    request<{ deleted: string; name: string }>("DELETE", `/generation/api/characters/${id}${force ? "?force=true" : ""}`),
  restoreCharacter: (id: string) => request<Character>("POST", `/generation/api/characters/${id}/restore`),
  deletedCharacters: (pid: string) => request<{ items: Character[] }>("GET", `/generation/api/projects/${pid}/characters/deleted`),
  deleteGroup: (id: string) => request<{ deleted: string; name: string }>("DELETE", `/generation/api/groups/${id}`),
  groups: (pid: string) => request<{ items: Group[] }>("GET", `/generation/api/projects/${pid}/groups`),
  createGroup: (pid: string, name: string, fields: Partial<Group>) =>
    request<Group>("POST", `/generation/api/projects/${pid}/groups`, { name, fields }),
  updateGroup: (id: string, fields: Partial<Group>) => request<Group>("PATCH", `/generation/api/groups/${id}`, { fields }),

  styles: (pid?: string) => request<{ items: StylePreset[] }>("GET", `/generation/api/style-presets${q({ project: pid })}`),
  compose: (pid: string, prompt: string, negative: string, style: string | null, opts: { engine?: string; references?: number } = {}) =>
    request<Composed>("POST", `/generation/api/projects/${pid}/compose-prompt`, { prompt, negative: negative || null, style, ...opts }),
  imageEngines: (pid?: string) => request<ImageEngines>("GET", `/generation/api/image-engines${pid ? `?project=${encodeURIComponent(pid)}` : ""}`),
  videoEngines: () => request<{ live: boolean; problem: string | null; auto_resolves_to: string | null; engines: { id: string; label: string; template: string; mode: string; installed: boolean; available: boolean; missing: string[]; models: string[]; vram_mb: number }[] }>("GET", "/generation/api/video-engines"),
  reviewClip: (assetId: string) => request<ClipReview>("POST", `/generation/api/assets/${assetId}/review`, { asset_id: assetId }),
  generate: (pid: string, body: Record<string, unknown>) =>
    request<{ job: Job; final_prompt: string; seed: number; unknown_mentions: string[] }>("POST", `/generation/api/projects/${pid}/generate`, body),
  edit: (assetId: string, body: Record<string, unknown>) =>
      request<{ job: Job }>("POST", `/generation/api/assets/${assetId}/edit`, { asset_id: assetId, ...body }),
  outpaint: (assetId: string, body: Record<string, unknown>) =>
      request<{ job: Job }>("POST", `/generation/api/assets/${assetId}/outpaint`, { asset_id: assetId, ...body }),
  animate: (assetId: string, body: Record<string, unknown>) =>
    request<{ job: Job }>("POST", `/generation/api/assets/${assetId}/animate`, { asset_id: assetId, ...body }),
  workflows: () => request<{ builtin: WorkflowSpec[]; custom: WorkflowSpec[] }>("GET", "/generation/api/workflows"),
  importWorkflow: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<WorkflowSpec>("POST", `/generation/api/workflows/import-file`, fd);
  },
  importApps: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<AppImportResult>("POST", `/generation/api/workflows/import-app-file`, fd);
  },
  updateWorkflow: (id: string, patch: Partial<WorkflowSpec>) => request<WorkflowSpec>("PATCH", `/generation/api/workflows/${id}`, patch),

  voice: (pid: string, text: string, character_id?: string, voice?: string) =>
    request<Asset>("POST", `/generation/api/projects/${pid}/voice`, { text, character_id, voice }),
  voices: () => request<{ items: CuratedVoice[]; piper_installed: boolean }>("GET", "/generation/api/voices"),
  downloadVoice: (id: string) => request<Job>("POST", `/generation/api/voices/${id}/download`),

  upload: (pid: string, file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<Asset>("POST", `/generation/api/projects/${pid}/import-upload`, fd);
  },
  importPath: (pid: string, path: string) => request<Asset>("POST", `/generation/api/projects/${pid}/import-path`, { path }),

  analyze: (assetId: string, force = false) => request<Analysis>("POST", `/generation/api/assets/${assetId}/analyze${q({ force })}`),
  lyrics: (assetId: string) => request<{ text: string; lines: { time_s: number; text: string }[]; all_lines?: { time_s: number; text: string }[] }>("GET", `/generation/api/assets/${assetId}/lyrics`),
  timeLyrics: (pid: string, songAssetId: string, lyrics: string, name?: string) =>
    request<{ id: string; lines: number; sections: { label: string; energy: string; start_s: number; end_s: number }[]; note: string }>(
      "POST", `/generation/api/projects/${pid}/lyrics/time`, { song_asset_id: songAssetId, lyrics, name }),
  saveLyrics: (assetId: string, text: string) => request<{ lines: { time_s: number; text: string }[] }>("PUT", `/generation/api/assets/${assetId}/lyrics`, { text }),
  createLyrics: (pid: string, text: string, name: string) => request<Asset>("POST", `/generation/api/projects/${pid}/lyrics`, { text, name }),

  templates: () => request<{ items: DesignTemplate[] }>("GET", "/generation/api/design/templates"),
  spatialList: (project: string, offset = 0) => request<Paged<Asset>>("POST", "/generation/api/spatial", { action: "list", project, offset }),
  spatialGet: (asset_id: string) => request<SpatialSource>("POST", "/generation/api/spatial", { action: "get", asset_id }),
  spatialSave: (project: string, name: string, document: SpatialDocument, parent_id: string | null) =>
    request<SpatialSource>("POST", "/generation/api/spatial", { action: "save", project, name, document, parent_id }),
  spatialCompile: (document: SpatialDocument, target: string) => request<{ prompt: string; notes: string[] }>("POST", "/generation/api/spatial", { action: "compile", document, target }),
  spatialPreview: (asset_id: string) => request<{ source_id: string; asset: Asset }>("POST", "/generation/api/spatial", { action: "preview", asset_id }),
  preview: (template: string, fields: Record<string, string>, variant: string | null) =>
    request<Blob>("POST", "/generation/api/design/preview", { template, fields, variant }),
  design: (pid: string, template: string, fields: Record<string, string>, variant: string | null, print: boolean) =>
    request<Asset>("POST", `/generation/api/projects/${pid}/design`, { template, fields, variant, options: { print } }),
  photocardSet: (pid: string, group_id: string) =>
    request<{ front_ids: string[]; back_ids: string[]; contact_sheet_id: string; skipped_members?: string[] }>(
      "POST", `/generation/api/projects/${pid}/photocard-set`, { group_id }),

  timelines: (pid: string) => request<{ items: Timeline[] }>("GET", `/generation/api/projects/${pid}/timelines`),
  timeline: (id: string) => request<Timeline>("GET", `/generation/api/timelines/${encodeURIComponent(id)}`),
  autoCut: (pid: string, body: Record<string, unknown>) => request<Timeline>("POST", `/generation/api/projects/${pid}/timelines/auto`, body),
  patchTimeline: (id: string, patch: Record<string, unknown>) => request<Timeline>("PATCH", `/generation/api/timelines/${id}`, patch),
  render: (id: string, quality: "preview" | "final") =>
    request<{ job: Job }>("POST", `/generation/api/timelines/${id}/render`, { timeline_id: id, quality }),

  jobs: (params: { state?: string; project?: string; limit?: number; offset?: number } = {}) => request<Paged<Job>>("GET", `/generation/api/jobs${q(params)}`),
  job: (id: string) => request<Job>("GET", `/generation/api/jobs/${id}`),
  cancelJob: (id: string) => request<Job>("POST", `/generation/api/jobs/${id}/cancel`),
  retryJob: (id: string, newSeed = false) => request<Job>("POST", `/generation/api/jobs/${id}/retry${newSeed ? "?new_seed=true" : ""}`),

  assets: (pid: string, params: Record<string, string | number | boolean | undefined> = {}) =>
    request<Paged<Asset>>("GET", `/generation/api/projects/${pid}/assets${q(params)}`),
  pixelEffect: (project: string, params: PixelEffectParams, save = false) =>
    request<PixelEffectResult>("POST", "/generation/api/pixel-effects", { project, ...params, save, include_image: !save }),
  compareImages: (id: string, candidate: string, box: string, mask: string) =>
    request<ImageComparison>("GET", `/generation/api/assets/${encodeURIComponent(id)}/image-comparison${q({
      candidate_id: candidate, box: box || undefined, mask_id: mask || undefined, preview: true,
    })}`),
  asset: (id: string) => request<Asset>("GET", `/generation/api/assets/${encodeURIComponent(id)}`),
  updateAsset: (id: string, patch: Partial<Pick<Asset, "tags" | "rating" | "favourite" | "notes" | "name">>) =>
    request<Asset>("PATCH", `/generation/api/assets/${id}`, patch),
  lineage: (id: string) => request<{ recipe: Recipe | null; inputs?: { asset_id: string; operation?: string; seed?: number }[] }>(
    "GET", `/generation/api/assets/${id}/lineage`),

  boards: (pid: string) => request<{ items: Board[] }>("GET", `/generation/api/projects/${pid}/boards`),
  createBoard: (pid: string, name: string, kind: string) => request<Board>("POST", `/generation/api/projects/${pid}/boards`, { name, kind }),
  updateBoard: (id: string, patch: { name?: string; kind?: string }) => request<Board>("PATCH", `/generation/api/boards/${id}`, patch),
  deleteBoard: (id: string) => request<{ ok: boolean }>("DELETE", `/generation/api/boards/${id}`),
  setBoardItems: (id: string, items: Board["items"]) => request<Board>("PUT", `/generation/api/boards/${id}/items`, { items }),

  backend: () => request<BackendStatus>("GET", "/generation/api/backend"),
  setBackend: (patch: Record<string, unknown>) => request<BackendStatus>("POST", "/generation/api/backend", patch),
  freeComfy: () => request<{ message: string }>("POST", "/generation/api/backend/comfy/free"),
  services: () => request<ServicesStatus>("GET", "/generation/api/backend/services"),
  memory: () => request<GpuMemory>("GET", "/generation/api/backend/memory"),
  deleteAssets: (ids: string[], force = false) =>
    request<{ deleted: string[]; failed: { id: string; error: string; message: string }[] }>("POST", "/generation/api/assets/delete", { ids, force }),
  restoreAsset: (id: string) => request<Asset>("POST", `/generation/api/assets/${id}/restore`),
  trash: (project?: string) => request<{ items: TrashItem[] }>("GET", `/generation/api/trash${project ? `?project=${encodeURIComponent(project)}` : ""}`),
  emptyTrash: (project?: string, ids?: string[]) => request<{ purged: string[] }>("POST", "/generation/api/trash/empty", { project: project || null, ids: ids || null }),
  startService: (id: string, gpu?: string) => request<ServiceStart>("POST", "/generation/api/backend/services/start", { id, gpu: gpu || null }),
  stopService: (id: string) => request<ServiceStart>("POST", "/generation/api/backend/services/stop", { id }),
  setLaunch: (patch: Record<string, unknown>) => request<ServicesStatus>("PUT", "/generation/api/backend/launch", patch),
  agentCalls: (limit = 100) => request<{ items: AgentCall[] }>("GET", `/generation/api/agent-calls${q({ limit })}`),

  // -------------------------------------------------------------- voice studio
  voiceEngines: () => request<{ tts: EngineStatus[]; stt: EngineStatus[] }>("GET", "/generation/api/voice/engines"),
  installVoiceEngine: (engineId: string, kind: "tts" | "stt") =>
    request<Job>("POST", `/generation/api/voice/engines/${engineId}/install`, { kind }),

  studioVoices: (project?: string, engineId?: string) =>
    request<{ items: StudioVoice[] }>("GET", `/generation/api/voice/voices${q({ project, engine_id: engineId })}`),
  studioVoice: (id: string) => request<StudioVoice>("GET", `/generation/api/voice/voices/${id}`),
  createStudioVoice: (name: string, engineId: string, sourcePath: string, opts: { language?: string; project?: string; tags?: string[] } = {}) =>
    request<StudioVoice>("POST", "/generation/api/voice/voices", { name, engine_id: engineId, source_path: sourcePath, ...opts }),
  uploadStudioVoice: (file: File, name: string, engineId: string, opts: { language?: string; project?: string } = {}) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<StudioVoice>("POST", `/generation/api/voice/voices/upload${q({ name, engine_id: engineId, ...opts })}`, fd);
  },
  updateStudioVoice: (id: string, patch: { name?: string; tags?: string[]; notes?: string }) =>
    request<StudioVoice>("PATCH", `/generation/api/voice/voices/${id}`, patch),
  deleteStudioVoice: (id: string) => request<{ ok: boolean }>("DELETE", `/generation/api/voice/voices/${id}`),
  addVoicePreset: (id: string, preset: { name: string; speed?: number; pitch?: number; style?: string }) =>
    request<StudioVoice>("POST", `/generation/api/voice/voices/${id}/presets`, preset),
  voiceSampleUrl: (id: string) => `/generation/api/voice/voices/${id}/sample`,
  previewStudioVoice: (id: string, text: string, spec: VoiceSpec = {}) =>
    request<Blob>("POST", `/generation/api/voice/voices/${id}/preview`, { text, voice: spec }),

  speak: (text: string, voice: VoiceSpec, project?: string) =>
    request<Blob | Asset>("POST", "/generation/api/voice/speak", { text, voice, project }),

  retakeWords: (body: { asset_id: string; first_word: number; last_word: number; text: string; words?: RetakeWord[]; transcript_id?: string; voice?: VoiceSpec; project?: string; language?: string; context_engine?: "auk"; seeds?: number }) =>
    request<{ engine_id: string | null; words_from: string; retake: RetakeReport; asset: Asset }>("POST", "/generation/api/voice/retake_words", body),
  aukStatus: () => request<AukStatus>("GET", "/generation/api/voice/auk"),

  voicePauseCues: (id: string, limit: number) =>
    request<{ duration_s: number; cues: { start_s: number; end_s: number; seconds: number; forced_start: boolean; forced_end: boolean }[] }>(
      "GET", `/generation/api/voice/pause-cues${q({ asset_id: id, max_seconds: limit })}`),
  transcribeWords: (body: { asset_id: string; word_limit: number; word_offset: number; transcript_id?: string; reference_text?: string; review_offset?: number }) =>
    request<WordPage>("POST", "/generation/api/voice/transcribe", body),
  transcribe: (body: { path?: string; asset_id?: string; language?: string; engine_id?: string; word_timestamps?: boolean }) =>
    request<Transcript & { text: string; language: string | null }>("POST", "/generation/api/voice/transcribe", body),
  transcribeUpload: (file: File, opts: { language?: string; engineId?: string } = {}) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<Transcript & { text: string; language: string | null }>(
      "POST", `/generation/api/voice/transcribe/upload${q({ language: opts.language, engine_id: opts.engineId })}`, fd);
  },
  dictate: (file: File | Blob, language?: string) => {
    const fd = new FormData();
    fd.append("file", file, "clip.wav");
    return request<{ text: string; language: string | null; engine_id: string }>(
      "POST", `/generation/api/voice/dictate${q({ language })}`, fd);
  },

  audiobook: (body: { text?: string; source_path?: string; title?: string; voice: VoiceSpec; format?: "mp3" | "m4b"; project?: string; wait_s?: number;
    cast?: Record<string, string>; reuse_job?: string }) =>
    request<{ job: Job }>("POST", "/generation/api/voice/audiobook", body),
  audiobookStatus: (jobId: string) => request<Job>("GET", `/generation/api/voice/audiobook/${jobId}`),
  audiobookDownloadUrl: (jobId: string, file: "final" | "srt" | "lrc" = "final") =>
    `/generation/api/voice/audiobook/${jobId}/download${q({ file })}`,

  dub: (body: { source_path?: string; video_asset_id?: string; target_language: string; source_language?: string;
                glossary?: Record<string, string>; voice: VoiceSpec; stt_engine_id?: string; title?: string;
                plan?: boolean; qc?: boolean; qc_threshold?: number; translation_mode?: "direct" | "adapt";
                fit_mode?: "audio" | "smart"; project?: string; wait_s?: number }) =>
    request<{ job: Job }>("POST", "/generation/api/voice/dub", body),
  dubStatus: (jobId: string) => request<Job>("GET", `/generation/api/voice/dub/${jobId}`),
  dubDownloadUrl: (jobId: string, file: "video" | "subtitles" = "video") => `/generation/api/voice/dub/${jobId}/download${q({ file })}`,
  // ------------------------------------------------------------- productions
  productions: () => request<{ items: ProductionSummary[] }>("GET", "/generation/api/productions"),
  production: (slug: string) => request<ProductionState>("GET", `/generation/api/productions/${encodeURIComponent(slug)}`),
  continueProduction: (slug: string, take?: number) =>
    request<{ production: ProductionView; job: Job }>("POST", `/generation/api/productions/${slug}/continue${take ? `?take=${take}` : ""}`),
  setProductionLyrics: (slug: string, lyrics: string, run = false) =>
      request<{ status: string }>("PUT", `/generation/api/productions/${slug}/lyrics`, { lyrics, run }),
  setProductionSegments: (slug: string, body: { text?: string; segments?: ScriptSegment[]; source_song_asset_id?: string }) =>
    request<{ slug: string; segments: ScriptSegment[]; retimed: string[]; timed: number }>("PUT", `/generation/api/productions/${slug}/segments`, body),
  setProductionSong: (slug: string, body: SongChange) =>
    request<{ status: string; song_asset_id: string | null; lyrics_source: string; composes_on_run: boolean; timing_note?: string }>(
      "PUT", `/generation/api/productions/${slug}/song`, body),
  productionPreflight: (slug: string) =>
    request<{ ok: boolean; items: { level: "error" | "warn" | "info"; code: string; message: string; startable?: boolean }[];
      workflows?: WorkflowPreflight | null }>(
      "GET", `/generation/api/productions/${slug}/preflight`),
  workflowPreflight: (body: { production?: string; template?: string; workflow?: Record<string, unknown> }) =>
    request<WorkflowPreflight>("POST", "/generation/api/workflows/preflight", body),
  treatment: (slug: string, body: { action: "draft" | "get" | "update" | "approve"; treatment?: Treatment; language?: string;
    notes?: string; run?: boolean }) =>
    request<{ production: string; treatment: Treatment | null; status: string; job?: Job }>("POST", `/generation/api/productions/${slug}/treatment`, body),
  storyboardSheet: (slug: string, generate = false) =>
    request<{ asset_id: string; shots: number; stills: number; placeholders: number; queued_jobs: string[]; note?: string }>(
      "POST", `/generation/api/productions/${slug}/storyboard-sheet`, { generate }),
  continuityList: (project?: string) => request<{ items: ContinuityBibleBrief[] }>("GET", `/generation/api/continuity${q({ project })}`),
  continuity: (id: string) => request<ContinuityBible>("GET", `/generation/api/continuity/${id}`),
  deleteContinuity: (id: string) => request<{ deleted: string }>("DELETE", `/generation/api/continuity/${id}`),
  createContinuity: (project: string, name: string, production?: string) =>
    request<ContinuityBibleBrief>("POST", "/generation/api/continuity", { project, name, production }),
  continuityEntry: (id: string, entryId: string, fields: Record<string, unknown>, note = "") =>
    request<{ revision: number; changed: string[]; newly_stale: string[] }>("PUT", `/generation/api/continuity/${id}/entries/${entryId}`, { bible_id: id, entry_id: entryId, fields, note }),
  continuityShot: (id: string, shotId: string, fields: Record<string, unknown>) =>
    request<{ newly_stale: string[] }>("PUT", `/generation/api/continuity/${id}/shots/${shotId}`, { bible_id: id, fields }),
  continuityAcceptClip: (id: string, shotId: string, assetId: string) =>
    request<unknown>("POST", `/generation/api/continuity/${id}/shots/${shotId}/clip`, { bible_id: id, asset_id: assetId }),
  continuityRepair: (body: Record<string, unknown>) => request<{ asset_id: string; job: Job }>("POST", "/generation/api/continuity/repair", body),
  continuityReview: (assetId: string, seams: number[]) =>
    request<JoinReview>("POST", "/generation/api/continuity/review-join", { asset_id: assetId, seams_s: seams }),
  continuityConsistency: (id: string) => request<ConsistencyReport>("POST", "/generation/api/continuity/consistency", { bible_id: id }),
  continuityRegenerate: (id: string, body: Record<string, unknown>) =>
    request<RegeneratePlan & { job?: Job }>("POST", `/generation/api/continuity/${id}/regenerate`, { bible_id: id, ...body }),
  editPlans: (project?: string) => request<{ items: EditPlan[] }>("GET", `/generation/api/edit-plans${q({ project })}`),
  editPlan: (id: string) => request<EditPlan>("GET", `/generation/api/edit-plans/${id}`),
  createEditPlan: (project: string, edit: Record<string, unknown>, name?: string) =>
    request<EditPlan>("POST", "/generation/api/edit-plans", { project, edit, name }),
  runEditPlan: (id: string) => request<{ plan_id: string; job: Job }>("POST", `/generation/api/edit-plans/${id}/run`),
  deleteEditPlan: (id: string, outputs = true) =>
    request<{ deleted: string; name: string; files_removed: string[]; outputs_trashed: string[]; outputs_kept?: { asset_id: string; message: string }[] }>(
      "DELETE", `/generation/api/edit-plans/${id}${q({ outputs })}`),
  verifyVideo: (body: { asset_id?: string; plan_id?: string; platform: string; contact_sheet?: boolean }) =>
    request<VerifyReport>("POST", "/generation/api/edit-plans/verify", body),
  contactSheet: (assetId: string, body: { every_n?: number; count?: number; columns?: number; width?: number } = {}) =>
    request<{ asset_id: string; every_n: number; frames: number }>("POST", `/generation/api/assets/${assetId}/contact-sheet`, { asset_id: assetId, ...body }),
  makeCanvas: (slug: string, seconds = 8, start_s?: number) =>
    request<{ asset_id: string; start_s: number; start_from: string; seconds: number }>("POST", `/generation/api/productions/${slug}/canvas`, { seconds, start_s }),
  setProductionFinishing: (slug: string, finishing: Finishing, render = true) =>
    request<{ finishing: Finishing; rerender: string[]; job?: Job }>("PATCH", `/generation/api/productions/${slug}/finishing`, { finishing, render }),
  setProductionSettings: (slug: string, body: { autopilot?: boolean; animatic?: boolean; song_review?: boolean; qa?: Record<string, unknown>; clip_quality?: "draft" | "final" }) =>
    request<{ settings: Record<string, unknown>; autopilot: boolean }>("PATCH", `/generation/api/productions/${slug}/settings`, body),
  exportToLumiere: (production: string, timelineId?: string, aspect?: string) =>
    request<{ ok: boolean; project_id?: string; url?: string; imported_clips?: number; error?: string; hint?: string; files: { xml: string; edl: string } }>(
      "POST", "/generation/api/agent/production_export_lumiere", { production, timeline_id: timelineId, aspect }),
  familySettings: () => request<{ "notify.via": string; "notify.language": string; choices: Record<string, string[]> }>("GET", "/generation/api/family/settings"),
  setFamilySettings: (body: Record<string, string>) =>
    request<{ "notify.via": string; "notify.language": string; choices: Record<string, string[]> }>("PUT", "/generation/api/family/settings", body),
  timelineExportUrl: (timelineId: string, format: "zip" | "xml" | "edl" = "zip", name?: string) =>
    `/generation/api/timelines/${timelineId}/export${q({ format, name })}`,
  composeSong: (pid: string, body: { tags: string; lyrics: string; bpm?: number; duration?: number; key?: string; language?: string; count?: number }) =>
    request<{ job: Job }>("POST", `/generation/api/projects/${pid}/compose`, body),
  timeProductionLyrics: (slug: string) =>
    request<{ lyrics_asset_id: string | null; lines: number }>("POST", `/generation/api/productions/${slug}/time-lyrics`),
  linkProductionLyrics: (slug: string, body: { song_asset_id: string; lyrics: string; method: 'align' | 'manual'; preview?: boolean;
    lines?: { text: string; time_s: number | null; end_s: number | null; needs_review?: boolean }[] }) =>
    request<TextTimingResult>("POST", `/generation/api/productions/${slug}/lyrics-timing`, body),
  allAssets: (params: Record<string, string | number | boolean | undefined> = {}) =>
    request<Paged<Asset & { project_name?: string }>>("GET", `/generation/api/assets${q(params)}`),
  setProductionCast: (slug: string, cast: CastMember[], perShot?: number, run = false) =>
    request<{ status: string; redraw: string[] }>("PUT", `/generation/api/productions/${slug}/cast`, { cast, per_shot: perShot, run }),
  promoOptions: () => request<PromoOptions>("GET", "/generation/api/promo/options"),
  promoKits: () => request<{ items: { id: string; host: string; site_name: string }[] }>("GET", "/generation/api/promo/kits"),
  promoKit: (id: string) => request<PromoKit>("GET", `/generation/api/promo/kits/${id}`),
  brandScan: (url: string, project?: string) => request<PromoKit>("POST", "/generation/api/brand/scan", { url, project }),
  promoRender: (pid: string, body: { url?: string; kit_id?: string; length_s: number; formats: string[]; vibe: string; fps: number; language: string; music_asset_id?: string;
    script?: string; hook?: string; value?: string; cta?: string; cta_text?: string }) =>
    request<{ job: Job }>("POST", `/generation/api/projects/${pid}/promo`, body),
  promoContactSheet: (assetId: string, fps = 4) => request<{ asset_id: string }>("POST", "/generation/api/contact-sheet", { asset_id: assetId, fps }),
  manimStatus: () => request<ManimStatus>("GET", "/generation/api/manim/status"),
  manimExamples: () => request<{ examples: ManimExample[]; notes: string[] }>("GET", "/generation/api/manim/examples"),
  manimEngine: (action: "status" | "install") => request<{ job?: Job } & Partial<ManimStatus>>("POST", "/generation/api/manim/engine", { action }),
  manimCheck: (body: { code?: string; description?: string; project?: string; language?: string; scene?: string }) =>
    request<ManimCheck>("POST", "/generation/api/manim/check", body),
  manimRender: (pid: string, body: { code?: string; description?: string; name?: string; quality?: string; language?: string; scene?: string }) =>
    request<{ job: Job }>("POST", `/generation/api/projects/${pid}/manim/render`, body),
  downloadMedia: (pid: string, body: { url: string; audio_only?: boolean; start_s?: number | null; end_s?: number | null }) =>
    request<{ job: Job }>("POST", `/generation/api/projects/${pid}/download`, body),
  videoFrames: (assetId: string, count = 6, atS?: number) =>
    request<{ items: Asset[] }>("POST", `/generation/api/assets/${assetId}/frames?count=${count}${atS != null ? `&at_s=${atS}` : ""}`),
  clipEditPreview: (assetId: string, body: ClipEditRequest) =>
    request<ClipEditPlan>("POST", `/generation/api/assets/${assetId}/clip-edit/prompt`, { asset_id: assetId, ...body }),
  clipEdit: (assetId: string, body: ClipEditRequest) =>
    request<{ job: Job; plan: ClipEditPlan }>("POST", `/generation/api/assets/${assetId}/clip-edit`, { asset_id: assetId, ...body }),
  reframeProduction: (slug: string, aspects: string[], framing?: string, run = true) =>
    request<{ aspects: string[]; new: string[]; rerender: string[]; job?: Job }>("POST", `/generation/api/productions/${slug}/reframe`, { aspects, framing, run }),
  upscaleClip: (assetId: string, height = 1080) =>
    request<{ job: Job; width: number; height: number }>("POST", `/generation/api/assets/${assetId}/upscale-clip`, { asset_id: assetId, height }),
  retake: (assetId: string, body: { start_s: number; end_s: number; prompt?: string; quality?: "draft" | "final" }) =>
    request<{ job: Job }>("POST", `/generation/api/assets/${assetId}/retake`, { asset_id: assetId, ...body }),
  assetStems: (assetId: string) => request<{ stems: Record<string, string> }>("GET", `/generation/api/assets/${assetId}/stems`),
  makeStems: (assetId: string, force = false) =>
    request<{ job?: Job; stems: Record<string, string>; reused?: boolean }>("POST", `/generation/api/assets/${assetId}/stems`, { asset_id: assetId, force }),
  reframeAsset: (assetId: string, aspect: string, framing = "fill", quality = "final") =>
    request<{ job: Job }>("POST", `/generation/api/assets/${assetId}/reframe`, { asset_id: assetId, aspect, framing, quality }),
  productionTakes: (slug: string, key?: string) =>
    request<{ shots: ShotTakes[] }>("GET", `/generation/api/productions/${slug}/takes${q({ key })}`),
  regenerateUnlocked: (slug: string, stage: "frames" | "clips", keys?: string[], run = true) =>
    request<{ regenerated: string[]; kept: string[]; chained: string[]; job?: Job }>("POST", `/generation/api/productions/${slug}/regenerate`, { stage, keys, run }),
  promoteClips: (slug: string, keys?: string[], run = true) =>
    request<{ promoted: string[]; chained: string[]; job?: Job }>("POST", `/generation/api/productions/${slug}/promote`, { keys, run }),
  extractStyleProfile: (body: { video_path?: string; asset_id?: string; name?: string; scene_threshold?: number }) =>
    request<StyleProfile>("POST", "/generation/api/style-profiles/extract", body),
  styleProfiles: () => request<{ profiles: StyleProfileSummary[] }>("GET", "/generation/api/style-profiles"),
  styleProfile: (id: string) => request<StyleProfile>("GET", `/generation/api/style-profiles/${id}`),
  updateStyleProfile: (id: string, patch: Partial<StyleProfile>) =>
    request<StyleProfile>("PUT", `/generation/api/style-profiles/${id}`, patch),
  deleteStyleProfile: (id: string) => request<{ ok: boolean; profile_id: string }>("DELETE", `/generation/api/style-profiles/${id}`),
  applyStyleProfile: (slug: string, body: { profile_id?: string; profile?: Partial<StyleProfile>; target_duration_s?: number }) =>
    request<{ slug: string; style_profile_id: string; shot_count: number; target_duration_s: number; production: ProductionView }>(
      "POST", `/generation/api/productions/${slug}/apply-style-profile`, body),
  referenceImpact: (slug: string, start: number, end: number) =>
    request<ReferenceImpact>("GET", `/generation/api/productions/${slug}/reference-impact?start_s=${start}&end_s=${end}`),
  shotComments: (slug: string, shotKey?: string) =>
    request<{ slug: string; comments: ShotComment[] }>("GET", `/generation/api/productions/${slug}/shot-comments${shotKey ? `?shot_key=${shotKey}` : ""}`),
  addShotComment: (slug: string, body: { shot_key: string; time_s: number; content: string; author?: string; kind?: string }) =>
    request<{ slug: string; comment: ShotComment }>("POST", `/generation/api/productions/${slug}/shot-comments`, body),
  resolveShotComment: (slug: string, commentId: string, note?: string) =>
    request<{ slug: string; comment: ShotComment }>("POST", `/generation/api/productions/${slug}/shot-comments/${commentId}/resolve`, { note }),
  regenerateDependent: (slug: string, body: { keys: string[]; reason?: string; stage?: "frames" | "clips"; force?: boolean; run?: boolean }) =>
    request<{ slug: string; stage: string; targets: string[]; regenerated_shots: string[]; preserved_shots: string[]; shot_revisions: Record<string, number>; status: string; production: ProductionView }>(
      "POST", `/generation/api/productions/${slug}/regenerate-dependent`, body),
  graphicOptions: () => request<GraphicOptions>("GET", "/generation/api/graphics/options"),
  graphicPreview: (body: { production?: string; project?: string; graphic: GraphicSpec; start_s?: number; end_s?: number; duration_s?: number;
                           aspect?: string; at_s?: number; max_side?: number }, signal?: AbortSignal) =>
    request<Blob>("POST", "/generation/api/graphics/preview", body, signal),
  setGraphicShot: (slug: string, body: Record<string, unknown>) =>
    request<{ shot: { key: string }; changed: string[]; production: ProductionView; job?: Job }>("POST", `/generation/api/productions/${slug}/graphic`, { production: slug, ...body }),
  renderGraphic: (slug: string, shot: string, what: "video" | "still" | "alpha", aspect?: string) =>
    request<{ job: Job }>("POST", `/generation/api/productions/${slug}/graphic-render`, { production: slug, shot, what, aspect }),
  styleCards: (project?: string) => request<{ items: StylePreset[] }>("GET", `/generation/api/style-presets${q({ project })}`),
  createStyleCard: (body: StyleCardInput & { project?: string }) => request<StyleCard>("POST", "/generation/api/style-presets", { action: "create", ...body }),
  updateStyleCard: (id: string, body: StyleCardInput) => request<StyleCard>("PATCH", `/generation/api/style-presets/${id}`, { action: "update", ...body }),
  deleteStyleCard: (id: string) => request<{ deleted: string }>("DELETE", `/generation/api/style-presets/${id}`),
  changeShots: (slug: string, changes: Record<string, unknown>[], run = true) =>
    request<{ changed: string[]; production: ProductionView; job?: Job }>("PATCH", `/generation/api/productions/${slug}/shots`, { changes, run }),
  exportRecipe: (slug: string, name?: string) => request<RecipeSummary>("POST", `/generation/api/productions/${slug}/recipe`, { production: slug, name }),
  runQa: (slug: string, body: { stage?: string; dry_run?: boolean; keys?: string[] }) =>
    request<{ job: Job; scorecard?: QaScorecard }>("POST", `/generation/api/productions/${slug}/qa`, { production: slug, ...body }),
  makeAnimatic: (slug: string, aspects?: string[]) =>
    request<{ job: Job }>("POST", `/generation/api/productions/${slug}/animatic`, { production: slug, aspects }),
  animaticPlan: (slug: string) => request<AnimaticPlan>("GET", `/generation/api/productions/${slug}/animatic`),
  productionReport: async (slug: string) => {
    const body = await request<Blob>("GET", `/generation/api/productions/${slug}/report`);
    return typeof body === "string" ? body : await body.text();
  },
  critiquePlan: (body: Record<string, unknown>, signal?: AbortSignal) =>
    request<{ issues: string[]; revised: boolean; shots?: VideoShot[] }>("POST", "/generation/api/productions/plan/critique", body, signal),
  planVideo: (body: Record<string, unknown>, signal?: AbortSignal) => request<{ draft: VideoDraft; lead: { name: string; look?: string; character_id?: string } }>("POST", "/generation/api/productions/plan", body, signal),
  videoFromPlan: (body: Record<string, unknown>) => request<{ production: ProductionView; job: Job }>("POST", "/generation/api/productions/from-plan", body),
  createShort: (body: { name?: string; topic?: string; script?: unknown; options?: Record<string, unknown>;
                        settings?: Record<string, unknown>; count?: number; project?: string }) =>
    request<{ production: ProductionView; job: Job } | { items: { production: ProductionView; job: Job }[] }>("POST", "/generation/api/shorts", body),
  explainer: (body: Record<string, unknown>) => request<{ production: ProductionView; explainer: ExplainerProject; job?: Job }>("POST", "/generation/api/explainers", body),
  directorCatalog: (lang: string) => request<DirectorCatalog>("GET", `/generation/api/director/catalog?lang=${lang}`),
  directorPlan: (body: Record<string, unknown>) =>
    request<{ idea: string; shots: DirectorShot[]; source: "llm" | "split"; note?: string; title?: string; ambience?: string; people?: FilmPerson[] }>("POST", "/generation/api/director", { ...body, action: "plan" }),
  directorCreate: (body: Record<string, unknown>) =>
    request<{ director: DirectorFilm; production: ProductionView; job?: Job }>("POST", "/generation/api/director", { ...body, action: "create" }),
  directorFilm: (production: string) => request<{ director: DirectorFilm }>("POST", "/generation/api/director", { action: "get", production }),
  directorEdit: (production: string, changes: Record<string, unknown>[], director?: Record<string, unknown>) =>
    request<{ director: DirectorFilm; job?: Job }>("POST", "/generation/api/director", { action: "edit", production, changes, director, run: true }),
  shortScript: (slug: string, script?: unknown, run = true) =>
    request<{ production?: ProductionView; job?: Job; script?: ShortScript }>("PUT", `/generation/api/productions/${slug}/script`, { production: slug, script, run }),
  stockStatus: () => request<StockStatus>("GET", "/generation/api/backend/stock"),
  setStockKeys: (keys: { pexels?: string; pixabay?: string }) => request<StockStatus>("PUT", "/generation/api/backend/stock", keys),
  recipes: () => request<{ items: RecipeSummary[] }>("GET", "/generation/api/recipes"),
  runRecipe: (name: string, body: { cast: Record<string, unknown>; name?: string; options?: Record<string, unknown> }) =>
    request<{ production: ProductionView; job: Job; notes: string[] }>("POST", `/generation/api/recipes/${name}/run`, body),
  resynthesizeDubSegment: (jobId: string, index: number, opts: { text?: string; voice?: VoiceSpec; remix?: boolean } = {}) =>
    request<{ segment: DubSegment }>("POST", `/generation/api/voice/dub/${jobId}/segments/${index}/resynthesize`, opts),

  // -------------------------------------------------------------- character kit
  charKit: (charId: string) => request<CharKitView>("GET", `/generation/api/characters/${charId}/kit`),
  charSettings: (charId: string, settings: { trigger?: string; use_adapters?: boolean; identity_threshold?: number }) =>
    request<CharKitView>("POST", `/generation/api/characters/${charId}/adapters`, { action: "settings", settings }),

  charSheet: (charId: string, body: { views?: string[]; engine?: string; seed?: number; width?: number; height?: number }) =>
    request<{ job: Job; views: string[] }>("POST", `/generation/api/characters/${charId}/sheet`, body),

  datasetGet: (charId: string) => request<DatasetView>("POST", `/generation/api/characters/${charId}/dataset`, { action: "get" }),
  datasetReport: (charId: string) => request<{ character_id: string; trigger: string; items: DatasetItem[]; report: DatasetReport }>(
    "POST", `/generation/api/characters/${charId}/dataset`, { action: "report" }),
  datasetBuild: (charId: string, sources: string[], minIdentity?: number, replace = false) =>
    request<DatasetView>("POST", `/generation/api/characters/${charId}/dataset`, { action: "build", sources, min_identity: minIdentity, replace }),
  datasetUpdate: (charId: string, items: { asset_id: string; caption?: string; include?: boolean; remove?: boolean }[]) =>
    request<DatasetView>("POST", `/generation/api/characters/${charId}/dataset`, { action: "update", items }),
  datasetCaption: (charId: string, onlyMissing = false) =>
    request<{ job: Job }>("POST", `/generation/api/characters/${charId}/dataset`, { action: "caption", only_missing: onlyMissing }),

  trainers: () => request<TrainersInfo>("POST", "/generation/api/training", { action: "trainers" }),
  trainingSettings: (settings: TrainingSettings) => request<TrainingSettings>("POST", "/generation/api/training", { action: "settings", training: settings }),
  trainingLog: (runId: string) => request<{ run_id: string; lines: string[] }>("POST", "/generation/api/training", { action: "log", run_id: runId }),

  trainPlan: (charId: string, arch: string, overrides: Record<string, unknown> = {}, trainer?: string) =>
    request<TrainPlan>("POST", `/generation/api/characters/${charId}/train`, { action: "plan", arch, overrides, trainer }),
  trainStart: (charId: string, arch: string, overrides: Record<string, unknown> = {}, trainer?: string) =>
    request<{ job: Job; plan: TrainPlan["plan"]; trainer: string | null }>(
      "POST", `/generation/api/characters/${charId}/train`, { action: "start", arch, overrides, trainer }),
  trainStatus: (charId: string) => request<TrainStatus>("POST", `/generation/api/characters/${charId}/train`, { action: "status" }),

  adaptersList: (charId: string) => request<CharKitView>("POST", `/generation/api/characters/${charId}/adapters`, { action: "list" }),
  adaptersAvailable: (charId: string) => request<{ loras: string[]; comfy: boolean }>(
    "POST", `/generation/api/characters/${charId}/adapters`, { action: "available" }),
  adapterAttach: (charId: string, loraName: string, arch: string, strength = 1, trigger?: string) =>
    request<{ adapter: Adapter; note?: string }>("POST", `/generation/api/characters/${charId}/adapters`,
      { action: "attach", lora_name: loraName, arch, strength, trigger }),
  adapterUpdate: (charId: string, adapterId: string, patch: { strength?: number; trigger?: string; enabled?: boolean }) =>
    request<{ adapter: Adapter }>("POST", `/generation/api/characters/${charId}/adapters`, { action: "update", adapter_id: adapterId, ...patch }),
  adapterRemove: (charId: string, adapterId: string) =>
    request<{ removed: string }>("POST", `/generation/api/characters/${charId}/adapters`, { action: "remove", adapter_id: adapterId }),

  takesList: (charId: string, sort: "recent" | "identity" = "recent", limit = 60) =>
    request<TakesList>("POST", `/generation/api/characters/${charId}/takes`, { action: "list", sort, limit }),
  takesScore: (charId: string, force = false, limit = 24) =>
    request<{ job: Job }>("POST", `/generation/api/characters/${charId}/takes`, { action: "score", force, limit }),
  takeAction: (charId: string, assetId: string, takeAction: "reference" | "unreference" | "canonical" | "dataset" | "reject" | "unreject") =>
    request<{ asset_id: string; action: string }>("POST", `/generation/api/characters/${charId}/takes`, { action: "act", asset_id: assetId, take_action: takeAction }),

  charPackExport: (charId: string, includeDataset = true, includeAdapters = true) =>
    request<PackExport>("POST", `/generation/api/characters/${charId}/pack`, { include_dataset: includeDataset, include_adapters: includeAdapters }),
  charPackDownloadUrl: (file: string) => `/generation/api/character-packs/${file}`,
  charPackInspect: (file: File) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<PackInspect>("POST", "/generation/api/character-packs/inspect", fd);
  },
  charPackImport: (projectId: string, file: File, rename?: string) => {
    const fd = new FormData();
    fd.append("file", file);
    return request<PackImportResult>("POST", `/generation/api/projects/${projectId}/character-packs${q({ rename })}`, fd);
  },

  libraryList: (projectId: string, query?: string) =>
    request<{ items: LibraryEntry[] }>("POST", `/generation/api/library/characters${q({ project: projectId })}`, { action: "list", query }),
  librarySave: (projectId: string, charId: string, note?: string, includeAdapters = true) =>
    request<LibrarySaveResult>("POST", `/generation/api/library/characters${q({ project: projectId })}`,
      { action: "save", character_id: charId, note, include_adapters: includeAdapters }),
  libraryUse: (projectId: string, libId: string, version?: number, rename?: string) =>
    request<PackImportResult>("POST", `/generation/api/library/characters${q({ project: projectId })}`,
      { action: "use", id: libId, version, rename }),
  libraryHistory: (projectId: string, libId: string) =>
    request<LibraryHistory>("POST", `/generation/api/library/characters${q({ project: projectId })}`, { action: "history", id: libId }),
  libraryDelete: (projectId: string, libId: string) =>
    request<{ deleted: string }>("POST", `/generation/api/library/characters${q({ project: projectId })}`, { action: "delete", id: libId }),
  spaces: (pid: string, deleted = false) => request<{ items: SpaceSummary[] }>("GET", `/generation/api/projects/${pid}/spaces${deleted ? "?deleted=true" : ""}`),
  createSpace: (pid: string, name: string, template: string) => request<Space>("POST", `/generation/api/projects/${pid}/spaces`, { name, template }),
  space: (id: string) => request<Space>("GET", `/generation/api/spaces/${encodeURIComponent(id)}`),
  saveSpace: (id: string, graph: SpaceGraph, version: number | null, name?: string) =>
    request<Space>("PUT", `/generation/api/spaces/${id}`, { graph, version, name }),
  deleteSpace: (id: string) => request<Space>("DELETE", `/generation/api/spaces/${id}`),
  restoreSpace: (id: string) => request<Space>("POST", `/generation/api/spaces/${id}/restore`),
  exportSpace: (id: string, group?: string) => request<Record<string, any>>("GET", `/generation/api/spaces/${id}/export${q({ group })}`),
  importSpace: (pid: string, bundle: unknown, name?: string, space?: string) =>
    request<{ space: { id: string }; added: string[]; cast_bound: string[]; cast_missing: string[]; to_fill: string[]; models: string[] }>(
      "POST", `/generation/api/projects/${pid}/spaces/import`, { bundle, name, space }),
  runSpace: (id: string, mode: "node" | "downstream" | "upto" | "all", nodeIds: string[] = [], force = false) =>
    request<{ job: Job; nodes: string[] }>("POST", `/generation/api/spaces/${id}/run`, { mode, node_ids: nodeIds, force }),
  spaceEstimate: (id: string, mode = "all", nodeIds: string[] = []) =>
    request<SpaceEstimate>("GET", `/generation/api/spaces/${id}/estimate${q({ mode, node_ids: nodeIds.join(",") || undefined })}`),
  spaceApp: (id: string) => request<SpaceApp>("GET", `/generation/api/spaces/${id}/app`),
  runSpaceApp: (id: string, values: Record<string, unknown>) =>
    request<{ job: Job; nodes: string[]; app: SpaceApp }>("POST", `/generation/api/spaces/${id}/app/run`, { values }),
  buildSpace: (id: string, requestText: string) =>
    request<{ note: string; added: string[]; wires: number }>("POST", `/generation/api/spaces/${id}/build`, { request: requestText }),
  stopSpace: (id: string) => request<{ stopped: string[] }>("POST", `/generation/api/spaces/${id}/stop`),
  spaceNode: (id: string, nodeId: string, patch: { excluded?: string[]; outputs?: string[] }) =>
    request<Space>("PATCH", `/generation/api/spaces/${id}/nodes/${nodeId}`, patch),
  enhancePrompt: (text: string, kind: "image" | "video" | "music", project?: string, opts: { engine?: string; style?: string; aspect?: string } = {}) =>
    request<{ text: string }>("POST", "/generation/api/prompt/enhance", { text, kind, project, ...opts }),
  promptFromImage: (assetId: string, subject?: string) =>
    request<{ text: string; vision: string }>("POST", "/generation/api/prompt/from-image", { asset_id: assetId, subject: subject || null }),
  cinema: () => request<CinemaGuide>("GET", "/generation/api/cinema"),
  libraryPreviewUrl: (libId: string) => `/generation/api/library/characters/${libId}/preview`,
};

export type ClipEditMode = "auto" | "edit" | "restyle" | "reference" | "propagate";
export interface ClipEditRequest {
  prompt: string;
  mode?: ClipEditMode;
  quality?: "draft" | "final";
  reference_asset_ids?: string[];
  first_frame_asset_id?: string | null;
  start_s?: number;
  enhance?: boolean;
  exact?: boolean;
  seed?: number;
}
export interface ClipEditPlan {
  asset_id: string;
  task: "v2v" | "mv2v" | "rv2v" | "vi2v";
  prompt: string;
  enhanced: boolean;
  how: "written" | "propagation" | "language" | "vision" | "no_model";
  how_detail?: string | null;
  reference_asset_ids: string[];
  cast: string[];
  unknown_mentions: string[];
  first_frame_asset_id: string | null;
}
