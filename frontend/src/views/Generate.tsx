import { useEffect, useMemo, useRef, useState } from "react";
import { Box, Columns2, Dices, ImagePlus, Loader2, Lock, LockOpen, MapPin, Palette, Upload, Wand2, X } from "lucide-react";
import { api, ENGINE_NAMES, fileUrl, thumbUrl, type AppInput, type Asset, type Character, type Composed, type Job, type WorkflowSpec } from "../api";
import { useT } from "../i18n";
import { AssetPicker, AssetTile, Empty, JobState, Progress, useApp, useAsync, useDebounced } from "../components/ui";
import { EngineBar } from "./EngineBar";
import { useSlashMenu } from "../components/Slash";
import { Enhance } from "../components/Enhance";
import { useDeleteAssets } from "../components/useDeleteAssets";
import { Trash2 } from "lucide-react";

const ASPECTS: Record<string, [number, number]> = {
  "1:1": [1024, 1024], "4:5": [896, 1120], "2:3": [832, 1216], "9:16": [768, 1344], "3:2": [1216, 832], "16:9": [1344, 768],
};
const nearestAspect = (ratio: number) => Object.keys(ASPECTS).reduce((best, k) =>
  Math.abs(Math.log(ASPECTS[k][0] / ASPECTS[k][1] / ratio)) < Math.abs(Math.log(ASPECTS[best][0] / ASPECTS[best][1] / ratio)) ? k : best, "1:1");
// Engines that draw well above one megapixel, and the sizes offered for them.
const BIG_ENGINES = new Set(["moss", "moss_turbo", "qwen21", "qwen21_turbo", "klein", "krea2"]);
const MEGAPIXELS = [1, 1.5, 2];
function sized([w, h]: [number, number], megapixels: number): [number, number] {
  if (megapixels <= 1) return [w, h];
  const k = Math.sqrt((megapixels * 1024 * 1024) / (w * h));
  return [Math.min(2048, Math.round((w * k) / 16) * 16), Math.min(2048, Math.round((h * k) / 16) * 16)];
}
// What each engine's own template uses when a field is left empty (shown as
// placeholders; nothing is sent unless you type a value).
const ENGINE_DEFAULTS: Record<string, { steps: number; cfg: number; sampler: string; scheduler: string }> = {
  moss: { steps: 25, cfg: 2.5, sampler: "er_sde", scheduler: "simple" },
  moss_turbo: { steps: 8, cfg: 1, sampler: "euler", scheduler: "simple" },
  qwen21: { steps: 25, cfg: 1, sampler: "euler", scheduler: "simple" },
  qwen21_turbo: { steps: 8, cfg: 1, sampler: "euler", scheduler: "simple" },
  klein: { steps: 4, cfg: 1, sampler: "euler", scheduler: "flux2" },
  flux: { steps: 4, cfg: 1, sampler: "euler", scheduler: "simple" },
  sdxl: { steps: 30, cfg: 6.5, sampler: "dpmpp_2m", scheduler: "karras" },
  krea2: { steps: 8, cfg: 1, sampler: "euler", scheduler: "simple" },
  sd15: { steps: 30, cfg: 6.5, sampler: "dpmpp_2m", scheduler: "karras" },
};
const ENGINE_LABELS: Record<string, string> = { ...ENGINE_NAMES, flux: "FLUX.1", sd15: "SD 1.5", krea2: "Krea 2 Turbo" };
const MAX_REFS: Record<string, number> = { moss: 10, moss_turbo: 10, qwen21: 10, qwen21_turbo: 10, klein: 4, flux: 1, sdxl: 1, sd15: 0, krea2: 0, custom: 1 };
// an app's inputs the page already has its own control for (prompt, negative,
// seed, size, pictures and clips), so the app form leaves them out
const APP_SKIP_KEYS = new Set(["positive_prompt", "negative_prompt", "seed", "width", "height", "reference_asset_id",
  "driving_asset_id", "audio_asset_id"]);

function AppFieldInput({ field, value, onChange }: { field: AppInput; value: string; onChange: (v: string) => void }) {
  const kind = field.type.toLowerCase();
  const options = field.options || [];
  if (options.length) {
    return (
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{field.default !== undefined ? String(field.default) : "—"}</option>
        {options.map((o) => {
          const v = typeof o === "object" ? String(o.value) : String(o);
          return <option key={v} value={v}>{typeof o === "object" ? o.label : v}</option>;
        })}
      </select>
    );
  }
  if (["boolean", "bool", "toggle", "checkbox", "switch"].includes(kind)) {
    return <input type="checkbox" checked={value === "true" || (value === "" && field.default === true)}
      onChange={(e) => onChange(e.target.checked ? "true" : "false")} />;
  }
  if (["number", "int", "integer", "float", "slider", "range"].includes(kind)) {
    return <input type="number" value={value} min={field.min} max={field.max} step={field.step ?? "any"}
      placeholder={field.default !== undefined ? String(field.default) : ""} onChange={(e) => onChange(e.target.value)} />;
  }
  if (kind === "textarea" || kind === "prompt") {
    return <textarea rows={2} value={value} placeholder={field.default !== undefined ? String(field.default) : ""}
      onChange={(e) => onChange(e.target.value)} />;
  }
  return <input value={value} placeholder={field.default !== undefined ? String(field.default) : ""} onChange={(e) => onChange(e.target.value)} />;
}

// what the app form sends: only the fields that were filled, typed as the app says
function appParams(fields: AppInput[], values: Record<string, string>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const f of fields) {
    const raw = values[f.key];
    if (raw === undefined || raw === "") continue;
    const kind = f.type.toLowerCase();
    if (["boolean", "bool", "toggle", "checkbox", "switch"].includes(kind)) out[f.key] = raw === "true";
    else if (["number", "int", "integer", "float", "slider", "range"].includes(kind) && raw.trim() !== "" && !Number.isNaN(Number(raw))) {
      out[f.key] = ["int", "integer"].includes(kind) ? Math.round(Number(raw)) : Number(raw);
    } else {
      const opt = (f.options || []).find((o) => typeof o === "object" ? String(o.value) === raw : String(o) === raw);
      out[f.key] = opt === undefined ? raw : typeof opt === "object" ? opt.value : opt;
    }
  }
  return out;
}
function readSession(key: string): string {
  try { return sessionStorage.getItem(key) || ""; } catch { return ""; }
}
function writeSession(key: string, value: string) {
  try { sessionStorage.setItem(key, value); } catch { /* storage disabled */ }
}

const SAMPLERS = ["euler", "er_sde", "dpmpp_2m", "dpmpp_2m_sde", "euler_ancestral", "dpmpp_sde", "heun", "uni_pc", "ddim"];
const SCHEDULERS = ["simple", "karras", "normal", "exponential", "sgm_uniform"];

function highlight(text: string, names: string[], fragments: string[]) {
  // mark the inlined character fragments inside the final prompt
  const parts: (string | { m: string })[] = [text];
  for (const f of [...fragments, ...names].filter(Boolean)) {
    for (let i = 0; i < parts.length; i++) {
      const p = parts[i];
      if (typeof p !== "string") continue;
      const at = p.indexOf(f);
      if (at >= 0) {
        parts.splice(i, 1, p.slice(0, at), { m: f }, p.slice(at + f.length));
        i++;
      }
    }
  }
  return parts.map((p, i) => (typeof p === "string" ? <span key={i}>{p}</span> : <mark key={i}>{p.m}</mark>));
}

export function GenerateView({ onAnimate }: { onAnimate?: (asset: Asset) => void } = {}) {
  const { t, lang } = useT();
  const app = useApp();
  const pid = app.projectId!;
  const chars = useAsync(() => api.characters(pid), [pid]);
  const styles = useAsync(() => api.styles(pid), [pid]);
  const backend = useAsync(() => api.backend(), []);
  const workflows = useAsync(() => api.workflows(), []);
  const recent = useAsync(() => api.assets(pid, { source: "generated", kind: "image", limit: 24 }), [pid, app.dataVersion]);
  const engines = useAsync(() => api.imageEngines(pid), [pid]);

  const [prompt, setPrompt] = useState(() => readSession(`prospero.prompt.${pid}`));
  const [negative, setNegative] = useState("");
  const [style, setStyle] = useState<string>("");
  // "auto" | "qwen21" | "flux" | "sdxl" | "tmpl:<template>" (SD 1.5, imported workflows)
  const [engineSel, setEngineSel] = useState<string | null>(null);
  const [checkpoint, setCheckpoint] = useState("");
  const [model, setModel] = useState("");
  // "ref" = an edit keeps the canvas of <image1> (nothing sent, the template
  // sizes it from the first reference); any ratio forces that exact size
  const [aspect, setAspect] = useState("1:1");
  const [megapixels, setMegapixels] = useState(1);
  // reading a picture's look: choosing it, then waiting for the vision model
  const [lookPicking, setLookPicking] = useState(false);
  const [lookBusy, setLookBusy] = useState(false);
  // empty = the engine template's own value
  const [steps, setSteps] = useState("");
  const [cfg, setCfg] = useState("");
  const [sampler, setSampler] = useState("");
  const [scheduler, setScheduler] = useState("");
  const [seed, setSeed] = useState<number>(() => Math.floor(Math.random() * 2 ** 31));
  const [seedLocked, setSeedLocked] = useState(false);
  const [count, setCount] = useState(2);
  const [refs, setRefs] = useState<Asset[]>([]);
  const [appValues, setAppValues] = useState<Record<string, string>>({});
  const [refRoles, setRefRoles] = useState<Record<string, string>>({});
  const [refsHydrated, setRefsHydrated] = useState(false);
  useEffect(() => {
    let alive = true;
    let draft: { ids?: string[]; roles?: Record<string, string> } = {};
    try { draft = JSON.parse(sessionStorage.getItem(`prospero.image-refs.${pid}`) || "{}"); } catch { /* fresh draft */ }
    Promise.all((Array.isArray(draft.ids) ? draft.ids.slice(0, 10) : []).map((id) => api.asset(id).catch(() => null))).then((assets) => {
      if (!alive) return;
      setRefs(assets.filter((a): a is Asset => !!a && a.kind === "image")); setRefRoles(draft.roles || {}); setRefsHydrated(true);
    });
    return () => { alive = false; };
  }, [pid]);
  useEffect(() => {
    if (refsHydrated) try { sessionStorage.setItem(`prospero.image-refs.${pid}`, JSON.stringify({ ids: refs.map((a) => a.id), roles: refRoles })); } catch { /* storage unavailable */ }
  }, [pid, refs, refRoles, refsHydrated]);
  const [preview, setPreview] = useState<string | null>(null);
  const [useCharRef, setUseCharRef] = useState(false);
  const [strength, setStrength] = useState(0.6);
  const [picking, setPicking] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [composed, setComposed] = useState<Composed | null>(null);
  const [queuedIds, setQueuedIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  // "@" suggests cast members, "<" the reference images as <image1>, <image2>...
  const [menu, setMenu] = useState<{ kind: "@" | "<"; query: string; start: number; index: number } | null>(null);
  const [compare, setCompare] = useState<string[] | null>(null);
  const [picked, setPicked] = useState<string[] | null>(null);
  const del = useDeleteAssets();
  const textRef = useRef<HTMLTextAreaElement>(null);
  const slash = useSlashMenu(prompt, setPrompt, textRef);

  useEffect(() => { writeSession(`prospero.prompt.${pid}`, prompt); }, [prompt, pid]);

  // live final-prompt preview
  const roleInstructions: Record<string, string> = {
    identity: "Use this reference for the subject's identity, face and proportions. Preserve these features.",
    outfit: "Use only the clothing, outfit and accessories from this reference, not its person's identity.",
    setting: "Use this reference for the location and background, not its people.",
    style: "Use this reference for lighting, colour palette and visual style, not its subject identity.",
    pose: "Use this reference for pose and body position, keeping the selected subject's identity.",
  };
  const referenceDirection = refs.map((asset, i) => refRoles[asset.id] && roleInstructions[refRoles[asset.id]]
    ? `<image${i + 1}>: ${roleInstructions[refRoles[asset.id]]}` : "").filter(Boolean).join("\n");
  const effectivePrompt = [prompt, referenceDirection].filter(Boolean).join("\n");
  const dPrompt = useDebounced(effectivePrompt, 300);
  const dNegative = useDebounced(negative, 300);

  useEffect(() => { setEngineSel(null); }, [pid]);
  useEffect(() => {
    if (engineSel === null && engines.data) setEngineSel(engines.data.project_default || "auto");
  }, [engines.data, engineSel]);
  const sel = engineSel || "auto";
  const customTemplate = sel.startsWith("tmpl:") ? sel.slice(5) : null;
  // on "auto" a style can bring the engine it was made for (the server does the same)
  const styleEngine = String(styles.data?.items.find((s) => s.id === style)?.defaults.engine || "");
  const autoEngine = styleEngine && !refs.length && !useCharRef && engines.data?.installed[styleEngine]
    ? styleEngine : engines.data?.auto_resolves_to || "qwen21";
  // the engine this render really gets ("custom" = an imported workflow)
  const krea = customTemplate === "krea2_turbo_txt2img";
  const kreaUnavailable = krea && !engines.data?.krea2?.ready;
  const resolved = krea ? "krea2" : customTemplate ? (customTemplate === "sd15_txt2img" ? "sd15" : "custom")
    : sel === "auto" ? autoEngine
    // MOSS-Image draws from text: with references the server edits with Qwen-Image 2.1
    : (sel === "moss" || sel === "moss_turbo") && (refs.length > 0 || useCharRef) ? (engines.data?.installed.qwen21_turbo ? "qwen21_turbo" : "qwen21")
    : sel;
  const sdLike = resolved === "sdxl" || resolved === "sd15" || resolved === "custom";
  // an imported workflow app: its own form, and as many pictures as it has image inputs
  const customApp = customTemplate ? (workflows.data?.custom || []).find((w) => w.template === customTemplate) : undefined;
  const appFields = (customApp?.app?.inputs || []).filter((i) => !APP_SKIP_KEYS.has(i.key) && !/^image_\d+$/.test(i.key));
  const maxRefs = customApp?.app ? (customApp.requires_reference ? 1 + (customApp.extra_image_nodes?.length || 0) : 0)
    : MAX_REFS[resolved] ?? 1;
  const defaults = ENGINE_DEFAULTS[resolved] || ENGINE_DEFAULTS.sdxl;
  const referencesOverflow = refs.length > maxRefs;
  const refSized = !sdLike && refs.length > 0;
  const bigEngine = BIG_ENGINES.has(resolved);
  const [outW, outH] = sized(ASPECTS[aspect] || ASPECTS["1:1"], bigEngine ? megapixels : 1);
  useEffect(() => {
    if (!dPrompt.trim()) { setComposed(null); return; }
    api.compose(pid, dPrompt, krea ? "" : dNegative, krea ? null : style || null, { engine: resolved, references: refs.length })
      .then(setComposed).catch(() => setComposed(null));
  }, [dPrompt, dNegative, style, pid, resolved, refs.length, krea]);
  const autoRefs = useCharRef ? [] : composed?.added_references || [];
  // a multi-reference edit only uses the references its instruction names
  const unnamedRefs = refs.map((_, i) => `<image${i + 1}>`).filter((tag) => !effectivePrompt.includes(tag));
  const hadRefs = useRef(false);
  useEffect(() => {
    // first reference in: follow its size; last one out: back to a ratio
    if (refSized && !hadRefs.current) setAspect("ref");
    if (!refSized && aspect === "ref") setAspect("1:1");
    hadRefs.current = refSized;
  }, [refSized]);

  // a style preset is tuned for SDXL: its sampler settings only fill the panel there
  useEffect(() => {
    const preset = styles.data?.items.find((s) => s.id === style);
    if (!preset) return;
    const d = preset.defaults;
    // a style composed for one shape (a vertical poster) brings it along
    if (d.engine && d.width && d.height && !refs.length) setAspect(nearestAspect(Number(d.width) / Number(d.height)));
    if (!sdLike) return;
    if (d.steps) setSteps(String(d.steps));
    if (d.cfg) setCfg(String(d.cfg));
    if (d.sampler) setSampler(String(d.sampler));
    if (d.scheduler) setScheduler(String(d.scheduler));
  }, [style, styles.data, sdLike]);

  const characters = chars.data?.items || [];
  const suggestions = useMemo(() => {
    if (!menu || menu.kind !== "@") return [] as Character[];
    const q = menu.query.toLowerCase();
    return characters.filter((c) => c.name.toLowerCase().startsWith(q) || c.name.toLowerCase().replace(/\s+/g, "").startsWith(q)).slice(0, 6);
  }, [menu, characters]);
  const refSuggestions = useMemo(() => {
    if (!menu || menu.kind !== "<") return [] as { tag: string; asset: Asset }[];
    const q = menu.query.toLowerCase();
    return refs.map((asset, i) => ({ tag: `<image${i + 1}>`, asset, n: String(i + 1) }))
      .filter((r) => r.tag.slice(1).startsWith(q) || r.n.startsWith(q));
  }, [menu, refs]);
  const menuSize = menu?.kind === "<" ? refSuggestions.length : suggestions.length;

  const onPromptChange = (value: string, caret: number) => {
    setPrompt(value);
    slash.update(value, caret);
    const before = value.slice(0, caret);
    const m = before.match(/(^|[^\w])@([\w\- ]{0,24})$/u);
    const r = refs.length ? before.match(/<(\w{0,6})$/u) : null;
    if (m && !m[2].includes("  ")) setMenu({ kind: "@", query: m[2], start: caret - m[2].length - 1, index: 0 });
    else if (r) setMenu({ kind: "<", query: r[1], start: caret - r[1].length - 1, index: 0 });
    else setMenu(null);
  };

  const insertMention = (c: Character) => {
    if (!menu) return;
    const caret = textRef.current?.selectionStart ?? prompt.length;
    const next = `${prompt.slice(0, menu.start)}@${c.name} ${prompt.slice(caret)}`;
    setPrompt(next);
    setMenu(null);
    setTimeout(() => {
      const pos = menu.start + c.name.length + 2;
      textRef.current?.focus();
      textRef.current?.setSelectionRange(pos, pos);
    }, 0);
  };

  const insertRefTag = (tag: string) => {
    if (!menu) return;
    const caret = textRef.current?.selectionStart ?? prompt.length;
    let rest = prompt.slice(caret);
    // typing "<image1" and completing must not leave a stray ">"
    if (rest.startsWith(">")) rest = rest.slice(1);
    const glue = rest.startsWith(" ") || rest.startsWith(",") || rest.startsWith(".") ? "" : " ";
    setPrompt(`${prompt.slice(0, menu.start)}${tag}${glue}${rest}`);
    setMenu(null);
    setTimeout(() => {
      const pos = menu.start + tag.length + glue.length;
      textRef.current?.focus();
      textRef.current?.setSelectionRange(pos, pos);
    }, 0);
  };
  const pickMenu = (index: number) => {
    if (!menu) return;
    if (menu.kind === "<") insertRefTag(refSuggestions[index].tag);
    else insertMention(suggestions[index]);
  };

  const myJobs: Job[] = queuedIds.map((id) => app.jobs.find((j) => j.id === id)).filter(Boolean) as Job[];
  // a job this view started stays in the app-wide poll even once it is older than its window
  const { trackJobs } = app;
  useEffect(() => { trackJobs(queuedIds); }, [queuedIds, trackJobs]);
  const comfy = backend.data?.comfy;
  const checkpoints = comfy?.checkpoints || [];
  const customs: WorkflowSpec[] = workflows.data?.custom || [];

  const queue = async () => {
    if (referencesOverflow || kreaUnavailable) return;
    setBusy(true);
    const body: Record<string, unknown> = {
      prompt: effectivePrompt, negative: krea ? null : negative || null, style: krea ? null : style || null, seed, count,
    };
    if (aspect !== "ref" || !refSized) {
      const [w, h] = sized(ASPECTS[aspect] || ASPECTS["1:1"], bigEngine ? megapixels : 1);
      body.width = w;
      body.height = h;
    }
    if (customTemplate) body.template = customTemplate;
    else body.engine = sel;
    if (appFields.length) {
      const params = appParams(appFields, appValues);
      if (Object.keys(params).length) body.template_params = params;
    }
    if (model && !customTemplate) body.model = model;
    if (refs.length) {
      body.reference_asset_id = refs[0].id;
      body.reference_asset_ids = refs.map((r) => r.id);
    }
    if (!krea) {
      if (steps.trim()) body.steps = Number(steps);
      if (cfg.trim()) body.cfg = Number(cfg);
      if (sampler) body.sampler = sampler;
      if (scheduler) body.scheduler = scheduler;
    }
    if (sdLike) {
      if (checkpoint) body.checkpoint = checkpoint;
      if (refs.length || useCharRef) body.strength = strength;
      body.use_character_reference = useCharRef;
    } else {
      // Qwen-Image / Kontext: the character's canonical image goes in as the
      // edit's first reference and the prompt becomes the instruction
      body.consistent = !krea && useCharRef;
    }
    try {
      const r = await api.generate(pid, body);
      setQueuedIds((ids) => [r.job.id, ...ids].slice(0, 12));
      app.refreshJobs();
      if (!seedLocked) setSeed(Math.floor(Math.random() * 2 ** 31));
      if (r.unknown_mentions.length) app.toast(t("unknownMentions", { names: r.unknown_mentions.join(", ") }), "bad");
    } catch (e) {
      app.toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const onDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    if (maxRefs === 0) return;
    const id = e.dataTransfer.getData("text/prospero-asset");
    if (id) { addRef(await api.asset(id)); return; }
    const file = e.dataTransfer.files?.[0];
    if (file) {
      try { addRef(await api.upload(pid, file)); app.bump(); } catch (err) { app.toast((err as Error).message, "bad"); }
    }
  };
  const addRef = (a: Asset) => {
    if (a.kind !== "image") { app.toast(lang === "es" ? "Usa una imagen como referencia." : "Use an image as a reference.", "bad"); return; }
    if (refs.length >= maxRefs && maxRefs > 1) { app.toast(lang === "es" ? "Has llegado al límite de referencias de este motor." : "This engine's reference limit is reached.", "bad"); return; }
    setRefs((cur) => cur.some((x) => x.id === a.id) ? cur : maxRefs <= 1 ? [a] : [...cur, a].slice(0, maxRefs));
  };
  const copyLook = async (a: Asset) => {
    if (a.kind !== "image") return;
    setLookBusy(true);
    try {
      const r = await api.promptFromImage(a.id, prompt.trim() || undefined);
      setPrompt(r.text);
      // the prompt already carries the look: a preset on top would fight it
      setStyle("");
      const now = await api.imageEngines(pid);  // the list may still have been loading when the picture was chosen
      if (now.installed.moss_turbo) setEngineSel((cur) => (!cur || cur === "auto" ? "moss_turbo" : cur));
      const ratio = a.width && a.height ? a.width / a.height : 0;
      if (ratio) setAspect(nearestAspect(ratio));
      app.toast(t("lookDone"), "ok");
    } catch (e) { app.toast((e as Error).message, "bad"); } finally { setLookBusy(false); }
  };
  const engineLine = [
    ENGINE_LABELS[resolved] || customTemplate || resolved,
    refs.length ? (sdLike ? t("genModeImg2img") : t("genModeEdit", { n: refs.length })) : useCharRef && !krea && !sdLike ? t("genModeConsistent") : t("genModeTxt2img"),
  ].join(" · ");

  const recentItems = recent.data?.items || [];
  const previewAsset = recentItems.find((a) => a.id === preview) || recentItems[0];
  const toggleCompare = (id: string) => {
    if (!compare) return;
    setCompare(compare.includes(id) ? compare.filter((x) => x !== id) : [...compare, id].slice(-4));
  };

  const fragments = characters.filter((c) => composed?.matched_characters.includes(c.name)).map((c) => c.prompt || "");

  return (
    <>
      <div className="page-head">
        <div>
          <h1>{t("generateTitle")}</h1>
          {comfy && !comfy.reachable && <p className="err-text">{t("comfyDown", { reason: comfy.reason || "" })}</p>}
        </div>
      </div>
      <div style={{ marginBottom: 14 }}>
        <EngineBar sel={sel} setSel={setEngineSel} model={model} setModel={setModel} resolved={resolved} autoEngine={autoEngine}
          customs={customs} engines={engines.data} />
      </div>
      <div className="gen-layout">
        <div className="stack">
          {customApp?.app && (
            <div className="card stack" aria-label={t("appForm")}>
              <div className="panel-title" style={{ margin: 0 }}>{customApp.app.name || customApp.name}{customApp.app.section ? ` · ${customApp.app.section}` : ""}</div>
              {customApp.app.description && <span className="hint">{customApp.app.description}</span>}
              {customApp.app.inputs.filter((i) => i.slot).length > 0 && (
                <span className="hint">{customApp.app.inputs.filter((i) => i.slot).map((i) => `<image${i.slot}> ${i.label}`).join(" · ")}</span>
              )}
              {appFields.map((f) => (
                <label key={f.key} className="field">{f.label}
                  <AppFieldInput field={f} value={appValues[f.key] ?? ""} onChange={(v) => setAppValues((cur) => ({ ...cur, [f.key]: v }))} />
                  {f.help && <span className="hint">{f.help}</span>}
                </label>
              ))}
            </div>
          )}
          <div className="card stack">
            <div className="prompt-wrap">
              <textarea ref={textRef} value={prompt} placeholder={t("promptPlaceholder")} aria-label={t("prompt")} className={prompt.length > 320 ? "long" : undefined}
                onChange={(e) => onPromptChange(e.target.value, e.target.selectionStart)}
                onKeyDown={(e) => {
                  if (slash.onKeyDown(e)) return;
                  if (menu && menuSize) {
                    if (e.key === "ArrowDown") { e.preventDefault(); setMenu({ ...menu, index: (menu.index + 1) % menuSize }); }
                    if (e.key === "ArrowUp") { e.preventDefault(); setMenu({ ...menu, index: (menu.index - 1 + menuSize) % menuSize }); }
                    if (e.key === "Enter" || e.key === "Tab") { e.preventDefault(); pickMenu(Math.min(menu.index, menuSize - 1)); }
                    if (e.key === "Escape") setMenu(null);
                  } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); queue(); }
                }} />
              {slash.menu}
              {menu?.kind === "<" && refSuggestions.length > 0 && (
                <div className="mention-menu">
                  {refSuggestions.map((r, i) => (
                    <button key={r.tag} className={i === menu.index ? "on" : ""} onMouseDown={(e) => { e.preventDefault(); insertRefTag(r.tag); }}>
                      <img src={thumbUrl(r.asset)} alt="" style={{ borderRadius: 6 }} />
                      <span><strong className="mono">{r.tag}</strong> <span className="muted small" style={{ display: "inline-block", maxWidth: 300, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", verticalAlign: "bottom" }}>{r.asset.name || ""}</span></span>
                    </button>
                  ))}
                  <div className="muted small" style={{ padding: "4px 9px" }}>{t("refTagHint")}</div>
                </div>
              )}
              {menu?.kind === "@" && suggestions.length > 0 && (
                <div className="mention-menu">
                  {suggestions.map((c, i) => (
                    <button key={c.id} className={i === menu.index ? "on" : ""} onMouseDown={(e) => { e.preventDefault(); insertMention(c); }}>
                      {c.canonical_asset_id ? <img src={thumbUrl({ id: c.canonical_asset_id, thumb_path: "x", kind: "image" })} alt="" />
                        : <span className="chip" style={{ background: c.palette[0], borderRadius: "50%" }} />}
                      <span><strong>{c.name}</strong> <span className="muted small">{c.element === "location" ? t("elementLocation") : c.element === "prop" ? t("elementProp") : c.role}</span></span>
                    </button>
                  ))}
                </div>
              )}
            </div>
            <div className="prompt-tools"><Enhance text={prompt} kind="image" engine={resolved} style={style} aspect={ASPECTS[aspect] ? aspect : undefined} onDone={(v) => setPrompt(v)} className="btn xs" />
                <button className="btn xs" disabled={lookBusy} title={t("lookFromImageHint")} onClick={() => setLookPicking(true)}>
                  {lookBusy ? <Loader2 size={12} className="spin" /> : <Palette size={12} />} {t("lookFromImage")}</button></div>
            {characters.length > 0 && <div className="row wrap">
              <span className="muted small">{t("mention")}:</span>
              {characters.map((c) => (
                <button key={c.id} className="btn sm ghost" title={c.element === "location" ? t("elementLocation") : c.element === "prop" ? t("elementProp") : c.role || ""}
                  onClick={() => setPrompt((p) => `${p}${p && !p.endsWith(" ") ? " " : ""}@${c.name} `)}>
                  {c.element === "location" ? <MapPin size={12} /> : c.element === "prop" ? <Box size={12} /> : null}@{c.name}</button>
              ))}
            </div>}
            {krea ? <p className="hint" role="status">
              {lang === "es"
                ? "Solo texto positivo · 8 pasos · Euler · CFG 1. Los estilos, negativos y ajustes avanzados se conservan para los demás motores."
                : "Positive text only · 8 steps · Euler · CFG 1. Styles, negatives and advanced settings are kept for other engines."}
              {kreaUnavailable && <span className="warn-text"> {t("notInstalled")} · {engines.data?.krea2?.missing.join(", ")}</span>}
            </p> : <div className="grid-2">
              <label className="field">{t("style")}
                <select value={style} onChange={(e) => setStyle(e.target.value)}>
                  <option value="">{t("noStyle")}</option>
                  {(styles.data?.items || []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </label>
              <label className="field">{t("negative")}
                <input value={negative} onChange={(e) => setNegative(e.target.value)} placeholder="blurry, extra fingers" />
              </label>
            </div>}
            {composed && (
              <div className="stack" style={{ gap: 6 }}>
                <div className="row small">
                  <span className="muted">{t("finalPrompt")}</span>
                  {composed.matched_characters.length > 0 && <span className="pill accent">{t("matched", { names: composed.matched_characters.join(", ") })}</span>}
                  {(composed.matched_elements || []).length > 0 && (
                    <span className="pill accent" title={t("elementRefNote")}>
                      {t("matchedElements", { names: composed.matched_elements!.map((n) => (composed.element_references || []).some((r) => r.name === n) ? `${n} ▣` : n).join(", ") })}
                    </span>
                  )}
                  {composed.unknown_mentions.length > 0 && <span className="pill bad">{t("unknownMentions", { names: composed.unknown_mentions.join(", ") })}</span>}
                </div>
                <div className="final-prompt">{highlight(composed.positive_prompt, [], fragments)}</div>
                {composed.negative_prompt && <div className="final-prompt" style={{ opacity: 0.75 }}>- {composed.negative_prompt}</div>}
              </div>
            )}
          </div>

          <div className="card">
            <h2>{t("results")}
              <div className="card-actions">
                {picked && picked.length > 0 && (
                  <button className="btn sm danger" onClick={async () => { await del.remove(picked); setPicked([]); }}>
                    <Trash2 size={14} /> {t("deleteSelected", { n: picked.length })}</button>
                )}
                <button className={`btn sm${picked ? " primary" : ""}`} onClick={() => { setPicked(picked ? null : []); setCompare(null); }}>
                  {picked ? t("selectDone") : t("selectMode")}</button>
                <button className={`btn sm${compare ? " primary" : ""}`} onClick={() => { setCompare(compare ? null : []); setPicked(null); }}><Columns2 size={14} /> {t("compare")}</button>
              </div>
            </h2>
            {del.bar}
            {previewAsset && <div className="image-result-monitor">
              <div className="monitor-toolbar"><span className="ellipsis grow">{previewAsset.name || t("results")}</span>
                {onAnimate && <button className="btn sm primary" onClick={() => onAnimate(previewAsset)}>{t("animate")}</button>}
                <button className="btn sm" onClick={() => app.openAsset(previewAsset.id, recentItems.map((a) => a.id))}>{lang === "es" ? "Ampliar" : "Enlarge"}</button>
              </div>
              <button className="monitor-image" onClick={() => app.openAsset(previewAsset.id, recentItems.map((a) => a.id))}><img src={fileUrl(previewAsset.id)} alt={previewAsset.name || ""} /></button>
            </div>}
            {compare && compare.length < 2 && <p className="muted small">{t("compareHint")}</p>}
            {compare && compare.length >= 2 && (
              <div className="compare" style={{ gridTemplateColumns: `repeat(${compare.length}, 1fr)`, marginBottom: 14 }}>
                {compare.map((id) => <img key={id} src={fileUrl(id)} alt="" onClick={() => app.openAsset(id, compare)} />)}
              </div>
            )}
            {myJobs.length === 0 && recentItems.length === 0 ? <Empty icon={<Wand2 size={30} />} text={t("noResults")} /> : (
              <div className="results-grid">
                {myJobs.filter((j) => j.state !== "done").map((j) => (
                  <div key={j.id} className="job-tile">
                    {j.state === "running" && <Loader2 size={22} className="spin" />}
                    <JobState state={j.state} />
                    <div style={{ width: "80%" }}><Progress value={j.progress} waiting={j.state === "waiting_gpu"} /></div>
                    <span>{j.message}</span>
                  </div>
                ))}
                {recentItems.map((a) => (
                  <AssetTile key={a.id} asset={a} selected={compare?.includes(a.id) || picked?.includes(a.id)} selecting={!!picked}
                    onClick={() => (picked ? setPicked(picked.includes(a.id) ? picked.filter((x) => x !== a.id) : [...picked, a.id])
                      : compare ? toggleCompare(a.id) : (setPreview(a.id), app.openAsset(a.id, recentItems.map((x) => x.id))))} />
                ))}
              </div>
            )}
          </div>
        </div>

        <aside className="card stack" style={{ position: "sticky", top: 0 }}>
          <div className="params">
            <div className="field" style={{ gridColumn: "1 / -1" }}><span className="hint">{engineLine}</span></div>
            <div className="field" style={{ gridColumn: "1 / -1" }}>{t("aspect")}
              <div className="segmented" style={{ flexWrap: "wrap" }}>
                {refSized && <button className={aspect === "ref" ? "on" : ""} onClick={() => setAspect("ref")} title={t("aspectRefHint")}>{t("aspectRef")}</button>}
                {Object.keys(ASPECTS).map((a) => <button key={a} className={aspect === a ? "on" : ""} onClick={() => setAspect(a)}>{a}</button>)}
              </div>
              <span className="hint mono block">{aspect === "ref" && refSized
                ? (refs[0].width && refs[0].height ? t("aspectRefSize", { w: refs[0].width, h: refs[0].height }) : t("aspectRefHint"))
                : `${outW} x ${outH}`}</span>
            </div>
            {bigEngine && !(aspect === "ref" && refSized) && <div className="field" style={{ gridColumn: "1 / -1" }}>{t("imageSize")}
              <div className="segmented">
                {MEGAPIXELS.map((m) => <button key={m} className={megapixels === m ? "on" : ""} aria-pressed={megapixels === m} title={t("imageSizeHint")}
                  onClick={() => setMegapixels(m)}>{m.toLocaleString(lang === "es" ? "es-ES" : "en")} MP</button>)}
              </div>
            </div>}
            <div className="field" style={{ gridColumn: "1 / -1" }}>{t("seed")}
              <div className="seed-row">
                <input type="number" value={seed} onChange={(e) => setSeed(Number(e.target.value))} className="mono" />
                <button className={`btn icon${seedLocked ? " primary" : ""}`} onClick={() => setSeedLocked(!seedLocked)} title={t("seedLock")}>
                  {seedLocked ? <Lock size={15} /> : <LockOpen size={15} />}</button>
                <button className="btn icon" onClick={() => setSeed(Math.floor(Math.random() * 2 ** 31))} title={t("seedDice")}><Dices size={15} /></button>
              </div>
            </div>
            <label className="field" style={{ gridColumn: "1 / -1" }}>{t("count")} <span className="mono">{count}</span>
              <input type="range" min={1} max={8} value={count} onChange={(e) => setCount(Number(e.target.value))} /></label>
          </div>
          {(maxRefs > 0 || refs.length > 0) && (
            <div className="field">{maxRefs > 1 ? t("referencesSlot", { n: maxRefs }) : sdLike ? t("referenceSlot") : t("referenceEditSlot")}
              <div className={`drop-slot${dragOver ? " over" : ""}`} onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
                onDragLeave={() => setDragOver(false)} onDrop={onDrop}>
                {refs.length === 0 && <ImagePlus size={22} />}
                <span className="grow row wrap" style={{ gap: 6 }}>
                  {refs.length === 0 && t("referenceDrop")}
                  {refs.map((r, i) => (
                    <span key={r.id} className="ref-chip" title={r.name || undefined}>
                      <button className="reference-mini" onClick={() => app.openAsset(r.id, refs.map((a) => a.id))} aria-label={lang === "es" ? "Ampliar referencia" : "Enlarge reference"}><img src={thumbUrl(r)} alt={r.name || ""} /></button>
                      {maxRefs > 1 && <span className="mono small">{`<image${i + 1}>`}</span>}
                      {maxRefs > 1 && <select aria-label={lang === "es" ? "Uso de la referencia · opcional" : "Reference use · optional"} value={refRoles[r.id] || ""} onChange={(e) => setRefRoles({ ...refRoles, [r.id]: e.target.value })}>
                        <option value="">{lang === "es" ? "Uso libre" : "Free use"}</option><option value="identity">{lang === "es" ? "Personaje" : "Identity"}</option>
                        <option value="outfit">{lang === "es" ? "Vestuario" : "Outfit"}</option><option value="setting">{lang === "es" ? "Entorno" : "Setting"}</option>
                        <option value="style">{lang === "es" ? "Estilo" : "Style"}</option><option value="pose">{lang === "es" ? "Pose" : "Pose"}</option></select>}
                      <button className="btn sm icon ghost" aria-label={lang === "es" ? "Quitar referencia" : "Remove reference"} onClick={() => {
                        setPrompt((value) => value.replace(/<image(\d+)>/g, (tag, number: string) => Number(number) === i + 1 ? "" : Number(number) > i + 1 ? `<image${Number(number) - 1}>` : tag));
                        setRefs(refs.filter((x) => x.id !== r.id));
                      }}><X size={12} /></button>
                    </span>
                  ))}
                </span>
                {refs.length < maxRefs && <button className="btn sm" onClick={() => setPicking(true)} aria-label={lang === "es" ? "Elegir referencia de la biblioteca" : "Choose reference from library"}><ImagePlus size={14} /></button>}
              </div>
              {refs.length < maxRefs && <label className="btn sm upload-label" style={{ alignSelf: "start" }}><Upload size={14} />{lang === "es" ? "Subir referencia" : "Upload reference"}<input hidden type="file" accept="image/*" onChange={async (e) => {
                const file = e.target.files?.[0]; e.target.value = "";
                if (!file) return;
                try { addRef(await api.upload(pid, file)); app.bump(); } catch (err) { app.toast((err as Error).message, "bad"); }
              }} /></label>}
              {autoRefs.length > 0 && (
                <div className="row wrap small" style={{ gap: 6, marginTop: 6 }}>
                  <span className="muted">{t("autoRefs")}</span>
                  {autoRefs.map((r) => (
                    <span key={r.asset_id} className="ref-chip" title={t("elementRefNote")}>
                      <button className="reference-mini" onClick={() => app.openAsset(r.asset_id)} aria-label={lang === "es" ? "Ampliar referencia" : "Enlarge reference"}><img src={thumbUrl({ id: r.asset_id, thumb_path: "x", kind: "image" })} alt={r.name} /></button>
                      <span className="mono small">{`<image${r.index}>`}</span> {r.name}
                    </span>
                  ))}
                </div>
              )}
              {!sdLike && refs.length > 0 && <span className="hint">{maxRefs > 1 ? t("referenceEditHintMulti") : t("referenceEditHint")}</span>}
              {!sdLike && refs.length > 1 && unnamedRefs.length > 0 && (
                <span className="hint warn-text">{t("referenceUnnamed", { tags: unnamedRefs.join(", ") })}</span>
              )}
            </div>
          )}
          {!krea && <><label className="check"><input type="checkbox" checked={useCharRef} onChange={(e) => setUseCharRef(e.target.checked)} /> {sdLike ? t("useCharacterRef") : t("keepCharacter")}</label>
          {sdLike && (refs.length > 0 || useCharRef) && (
            <label className="field">{t("strength")} <span className="mono">{strength.toFixed(2)}</span>
              <input type="range" min={0.1} max={1} step={0.05} value={strength} onChange={(e) => setStrength(Number(e.target.value))} /></label>
          )}
          <details>
            <summary className="panel-title" style={{ cursor: "pointer" }}>{t("advanced")}</summary>
            <div className="params" style={{ marginTop: 8 }}>
              {sdLike && (
                <label className="field" style={{ gridColumn: "1 / -1" }}>{t("checkpoint")}
                  <select value={checkpoint} onChange={(e) => setCheckpoint(e.target.value)}>
                    <option value="">{t("checkpointDefault")}</option>
                    {checkpoints.map((c) => <option key={c} value={c}>{c}</option>)}
                  </select>
                </label>
              )}
              <label className="field">{t("steps")}<input type="number" min={1} max={150} value={steps} placeholder={String(defaults.steps)} onChange={(e) => setSteps(e.target.value)} /></label>
              <label className="field">{t("cfg")}<input type="number" min={0} max={30} step={0.5} value={cfg} placeholder={String(defaults.cfg)} onChange={(e) => setCfg(e.target.value)} /></label>
              <label className="field">{t("sampler")}
                <select value={sampler} onChange={(e) => setSampler(e.target.value)}>
                  <option value="">{defaults.sampler} ({t("engineDefault")})</option>
                  {SAMPLERS.map((x) => <option key={x}>{x}</option>)}</select></label>
              <label className="field">{t("scheduler")}
                <select value={scheduler} onChange={(e) => setScheduler(e.target.value)}>
                  <option value="">{defaults.scheduler} ({t("engineDefault")})</option>
                  {SCHEDULERS.map((x) => <option key={x}>{x}</option>)}</select></label>
            </div>
            <span className="hint">{t("advancedHint")}</span>
          </details></>}
          {referencesOverflow && <p role="alert" className="hint warn-text">{lang === "es" ? `Este motor admite ${maxRefs} referencias. Cambia de motor o quita referencias para continuar.` : `This engine supports ${maxRefs} references. Change engine or remove references to continue.`}</p>}
          <button className="btn primary lg" onClick={queue} disabled={busy || !prompt.trim() || referencesOverflow || kreaUnavailable}>
            {busy ? <Loader2 size={17} className="spin" /> : <Wand2 size={17} />} {t("queue")} <span className="kbd" style={{ color: "#fff", borderColor: "#fff6" }}>Ctrl+Enter</span>
          </button>
        </aside>
      </div>
      {lookPicking && <AssetPicker projectId={pid} upload title={t("lookFromImage")} onClose={() => setLookPicking(false)} onPick={(a) => { setLookPicking(false); copyLook(a); }} />}
      {picking && <AssetPicker projectId={pid} onClose={() => setPicking(false)} onPick={(a) => { addRef(a); setPicking(false); }} />}
    </>
  );
}
