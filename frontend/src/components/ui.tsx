import { Component, createContext, useCallback, useContext, useEffect, useRef, useState, type ErrorInfo, type ReactNode, type RefObject } from "react";
import { AudioLines, FileText, Film, Heart, Loader2, RefreshCw, Star, Type, Upload, X } from "lucide-react";
import { api, thumbUrl, type Asset, type Job } from "../api";
import { closeOpenSlashMenus, dialogOwnsEscape } from "../escapePriority";
import { useT, type MessageKey } from "../i18n";
import { assetName, kindName } from "../messages";

// ------------------------------------------------------------ app context

export type Route = { section: string; projectId: string | null; arg?: string };

export interface AppCtx {
  route: Route;
  go: (section: string, arg?: string) => void;
  projectId: string | null;
  setProject: (id: string | null) => void;
  toast: (text: string, tone?: "ok" | "bad" | "info") => void;
  openAsset: (assetId: string, list?: string[]) => void;
  jobs: Job[];
  refreshJobs: () => void;
  /** Keep these jobs in `jobs` even once they fall out of the recent/active window. */
  trackJobs: (ids: (string | null | undefined)[]) => void;
  demo: boolean;
  dataVersion: number;
  bump: () => void;
}

export const AppContext = createContext<AppCtx>(null as unknown as AppCtx);
export const useApp = () => useContext(AppContext);

// ------------------------------------------------------------------ hooks

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): { data: T | null; error: string | null; status: number | null; loading: boolean; reload: () => void } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    fn()
      .then((d) => { if (alive) { setData(d); setError(null); setStatus(null); } })
      .catch((e) => { if (alive) { setError(e?.message || String(e)); setStatus(e?.status ?? null); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  // a stable identity, so effects and intervals that depend on it are not reset every render
  const reload = useCallback(() => setTick((x) => x + 1), []);
  return { data, error, status, loading, reload };
}

/** A job by id from the app-wide poll; the id is tracked so it stays there. */
export function useTrackedJob(jobId: string | null | undefined): Job | null {
  const app = useApp();
  const { trackJobs, refreshJobs } = app;
  useEffect(() => {
    if (!jobId) return;
    trackJobs([jobId]);
    refreshJobs();
  }, [jobId, trackJobs, refreshJobs]);
  return (jobId && app.jobs.find((j) => j.id === jobId)) || null;
}

function readSession(key: string): string | null {
  try { return sessionStorage.getItem(key); } catch { return null; }
}
function writeSession(key: string, value: string | null) {
  try {
    if (value === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, value);
  } catch { /* storage disabled */ }
}

/** useState mirrored to sessionStorage (survives tab switches and navigation; storage errors are ignored). */
export function useSessionState(key: string, initial: string | null = null): [string | null, (v: string | null) => void] {
  const [value, setValue] = useState<string | null>(() => readSession(key) ?? initial);
  const set = useCallback((v: string | null) => { setValue(v); writeSession(key, v); }, [key]);
  return [value, set];
}

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), video[controls], audio[controls], [tabindex]:not([tabindex="-1"])';

// open dialogs, innermost last: only the top one traps Tab and answers Escape
const dialogStack: RefObject<HTMLElement | null>[] = [];
export const isTopDialog = (el: HTMLElement | null) => !dialogStack.length || dialogStack[dialogStack.length - 1].current === el;

/** Dialog focus handling: move focus in on open, keep Tab inside, give it back on close. */
export function useDialogFocus(ref: RefObject<HTMLElement | null>) {
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialogStack.push(ref);
    const root = ref.current;
    if (root && !root.contains(document.activeElement)) root.focus({ preventScroll: true });
    const onKey = (e: KeyboardEvent) => {
      const el = ref.current;
      if (e.key !== "Tab" || !el || dialogStack[dialogStack.length - 1] !== ref) return;
      const items = Array.from(el.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((x) => x.offsetParent !== null || x === document.activeElement);
      if (!items.length) { e.preventDefault(); el.focus(); return; }
      const first = items[0];
      const last = items[items.length - 1];
      const active = document.activeElement;
      if (e.shiftKey && (active === first || !el.contains(active) || active === el)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && (active === last || !el.contains(active))) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      const at = dialogStack.indexOf(ref);
      if (at >= 0) dialogStack.splice(at, 1);
      if (previous && document.contains(previous)) previous.focus({ preventScroll: true });
    };
    // mount/unmount only: the dialog keeps its focus while its content changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
}

export function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

// ------------------------------------------------------------- primitives

export function Empty({ icon, text, children }: { icon: ReactNode; text: string; children?: ReactNode }) {
  return (
    <div className="empty">
      {icon}
      <p>{text}</p>
      {children}
    </div>
  );
}

/** A failed load with a way to try again (instead of "Loading..." forever). */
export function ErrorNote({ error, onRetry }: { error: string; onRetry?: () => void }) {
  const { t } = useT();
  return (
    <div className="row wrap" role="alert">
      <span className="err-text">{t("loadError", { error })}</span>
      {onRetry && <button className="btn sm" onClick={onRetry}><RefreshCw size={13} /> {t("retry")}</button>}
    </div>
  );
}

/** Loading / error / content for one useAsync result. */
export function Loadable<T>({ state, children }: {
  state: { data: T | null; error: string | null; reload: () => void }; children: (data: T) => ReactNode;
}) {
  const { t } = useT();
  if (state.data !== null) return <>{children(state.data)}</>;
  if (state.error) return <ErrorNote error={state.error} onRetry={state.reload} />;
  return <p className="muted">{t("loading")}</p>;
}

function CrashNote({ error, onReset }: { error: Error; onReset: () => void }) {
  const { t } = useT();
  return (
    <div className="card stack" role="alert">
      <h2>{t("viewCrashed")}</h2>
      <p className="err-text mono">{error.message}</p>
      <div className="row">
        <button className="btn primary sm" onClick={onReset}><RefreshCw size={13} /> {t("reloadView")}</button>
      </div>
    </div>
  );
}

/** Keeps one broken view from blanking the whole app. */
export class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state: { error: Error | null } = { error: null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: ErrorInfo) { console.error(error, info.componentStack); }
  render() {
    if (this.state.error) return <CrashNote error={this.state.error} onReset={() => this.setState({ error: null })} />;
    return this.props.children;
  }
}

/** Two-step confirmation: first click arms, second click acts (no window.confirm). */
export function ConfirmButton({ onConfirm, children, className = "btn sm danger", armedLabel, label }: {
  onConfirm: () => void; children: ReactNode; className?: string; armedLabel?: string;
  /** accessible name, for icon-only buttons */
  label?: string;
}) {
  const { t } = useT();
  const [armed, setArmed] = useState(false);
  useEffect(() => {
    if (!armed) return;
    const id = setTimeout(() => setArmed(false), 3500);
    return () => clearTimeout(id);
  }, [armed]);
  return (
    <button
      className={`${className}${armed ? " armed" : ""}`}
      aria-label={armed ? undefined : label}
      title={label}
      onClick={() => { if (armed) { setArmed(false); onConfirm(); } else setArmed(true); }}
    >
      {armed ? armedLabel || t("confirm") : children}
    </button>
  );
}

export function Stars({ value, onChange }: { value: number; onChange?: (v: number) => void }) {
  return (
    <span className="stars">
      {[1, 2, 3, 4, 5].map((n) => (
        <button key={n} className={n <= value ? "on" : ""} onClick={() => onChange?.(n === value ? 0 : n)} aria-label={`${n}`}>
          <Star size={15} fill={n <= value ? "currentColor" : "none"} />
        </button>
      ))}
    </span>
  );
}

const STATE_KEY: Record<string, MessageKey> = {
  queued: "stateQueued", waiting_gpu: "stateWaiting", running: "stateRunning", done: "stateDone",
  failed: "stateFailed", cancelled: "stateCancelled",
};
const STATE_TONE: Record<string, string> = {
  queued: "info", waiting_gpu: "warn", running: "accent", done: "ok", failed: "bad", cancelled: "",
};

export function JobState({ state }: { state: string }) {
  const { t } = useT();
  return <span className={`pill ${STATE_TONE[state] || ""}`}>{t(STATE_KEY[state] || "stateQueued")}</span>;
}

export function Progress({ value, waiting }: { value: number; waiting?: boolean }) {
  return (
    <div className={`bar${waiting ? " waiting" : ""}`}>
      <span style={{ width: `${Math.max(3, Math.round((waiting ? 1 : value) * 100))}%` }} />
    </div>
  );
}

// open modals, newest last: Escape closes only the one on top
const modalStack: symbol[] = [];
let dialogLayer = 110;

function dialogControls(root: ParentNode): HTMLElement[] {
  const controls: HTMLElement[] = [];
  for (const element of root.querySelectorAll<HTMLElement>('*')) {
    if (element.tabIndex >= 0 && !element.matches(':disabled') &&
        element.getClientRects().length > 0 && getComputedStyle(element).visibility === 'visible') controls.push(element);
    if (element.shadowRoot) controls.push(...dialogControls(element.shadowRoot));
  }
  return controls;
}

/** One keyboard owner for nested previews and editors; restore the opener's focus. */
export function useDialog(ref: { current: HTMLElement | null }, onClose: () => void,
  options: { trapFocus?: boolean; ignoreSelector?: string; companionSelector?: string } = {}) {
  const [me] = useState(() => Symbol("dialog"));
  // Leave a layer for a companion panel between a viewer and its nested dialogs.
  const [layer] = useState(() => dialogLayer += 2);
  const [previous] = useState(() => {
    let element = document.activeElement;
    while (element?.shadowRoot?.activeElement) element = element.shadowRoot.activeElement;
    return element as HTMLElement | null;
  });
  const close = useRef(onClose);
  close.current = onClose;
  const behavior = useRef(options);
  behavior.current = options;
  useEffect(() => {
    modalStack.push(me);
    const root = ref.current;
    root?.focus();
    const key = (event: KeyboardEvent) => {
      if (modalStack.at(-1) !== me) return;
      const ignore = behavior.current.ignoreSelector;
      if (event.key !== 'Tab' && ignore && event.composedPath().some(node => node instanceof HTMLElement && node.closest(ignore))) return;
      if (event.key === "Escape") {
        // Slash owns Escape while open, even if focus left the textarea.
        if (!dialogOwnsEscape(ref.current)) {
          event.preventDefault();
          event.stopImmediatePropagation();
          closeOpenSlashMenus();
          return;
        }
        event.preventDefault(); event.stopImmediatePropagation(); close.current();
      }
      if (behavior.current.trapFocus === false) return;
      if (event.key !== "Tab" || !ref.current) return;
      const companions = behavior.current.companionSelector;
      const roots = [ref.current, ...(companions ? document.querySelectorAll<HTMLElement>(companions) : [])];
      const controls = [...new Set(roots.flatMap(root => {
        const children = dialogControls(root);
        return root.tabIndex >= 0 ? [root, ...children] : children;
      }))].filter(element => element !== ref.current);
      const first = controls[0], last = controls.at(-1);
      if (!first) { event.preventDefault(); ref.current.focus(); return; }
      let active = document.activeElement;
      while (active?.shadowRoot?.activeElement) active = active.shadowRoot.activeElement;
      if (!controls.includes(active as HTMLElement)) { event.preventDefault(); (event.shiftKey ? last : first)?.focus(); }
      else if (event.shiftKey && active === first) { event.preventDefault(); last?.focus(); }
      else if (!event.shiftKey && active === last) { event.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", key, true);
    return () => {
      const index = modalStack.indexOf(me);
      if (index >= 0) modalStack.splice(index, 1);
      document.removeEventListener("keydown", key, true);
      if (previous?.isConnected) previous.focus();
    };
  }, [me, ref]);
  return { isTop: () => modalStack.at(-1) === me, layer };
}

export function Modal({ title, onClose, children, footer, wide }: {
  title: string; onClose: () => void; children: ReactNode; footer?: ReactNode; wide?: boolean;
}) {
  const { t } = useT();
  const dialogRef = useRef<HTMLDivElement>(null);
  const { layer } = useDialog(dialogRef, onClose);
  return (
    <div className="modal-back" style={{ zIndex: layer }} onMouseDown={(e) => { if (e.target === e.currentTarget) { e.preventDefault(); onClose(); } }}>
      <div ref={dialogRef} tabIndex={-1} className="modal" style={wide ? { width: "min(980px, 100%)" } : undefined} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head">
          <h2>{title}</h2>
          <button className="btn ghost icon" style={{ marginLeft: "auto" }} onClick={onClose} aria-label={t("close")} title={t("close")}><X size={17} /></button>
        </div>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function KindIcon({ kind, size = 28 }: { kind: string; size?: number }) {
  if (kind === "audio") return <AudioLines size={size} />;
  if (kind === "video") return <Film size={size} />;
  if (kind === "font") return <Type size={size} />;
  return <FileText size={size} />;
}

export function AssetTile({ asset, onClick, selected, focused, square, draggable = true, selecting }: {
  asset: Asset; onClick?: () => void; selected?: boolean; focused?: boolean; square?: boolean; draggable?: boolean; selecting?: boolean;
}) {
  const src = thumbUrl(asset);
  const { lang } = useT();
  return (
    <button
      className={`tile${selected ? " selected" : ""}${focused ? " focused" : ""}`}
      onClick={onClick}
      draggable={draggable}
      data-hoard-thing={`hoard://prospero/asset/${asset.id}`} data-hoard-type={asset.kind} data-hoard-title={assetName(asset.name, lang) || asset.id}
      onDragStart={(e) => { e.dataTransfer.setData("text/prospero-asset", asset.id);
        e.dataTransfer.setData("application/x-hoard-thing", JSON.stringify([{ uri: `hoard://prospero/asset/${asset.id}`, title: assetName(asset.name, lang) || asset.id, type: asset.kind }])); e.dataTransfer.effectAllowed = "copy"; }}
      title={assetName(asset.name, lang) || asset.id}
    >
      {src ? (
        <img src={src} alt="" loading="lazy" style={square ? { aspectRatio: "1 / 1", objectFit: "cover" } : undefined}
          onError={(e) => {
            // a missing thumbnail: the picture itself for an image, the kind's icon otherwise
            const img = e.currentTarget;
            if (asset.kind === "image" && !img.dataset.fallback) { img.dataset.fallback = "1"; img.src = `/generation/api/assets/${asset.id}/file`; }
            else img.style.visibility = "hidden";
          }} />
      ) : (
        <div className="media-icon"><KindIcon kind={asset.kind} /></div>
      )}
      <div className="tile-badges">
        {asset.kind !== "image" && <span className="pill badge-dark">{kindName(asset.kind, lang)}</span>}
        {asset.source === "rendered" && asset.kind === "image" && <span className="pill badge-dark">{kindName("design", lang)}</span>}
      </div>
      {selecting && <span className="tile-select">{selected ? "✓" : ""}</span>}
      {asset.favourite && <Heart className="fav" size={16} fill="currentColor" />}
      <div className="tile-meta">
        <span className="ellipsis grow">{assetName(asset.name, lang) || asset.id}</span>
        {asset.rating > 0 && <span className="nowrap">{"★".repeat(asset.rating)}</span>}
      </div>
    </button>
  );
}

/** A searchable library menu: type to filter, click a tile to see it in the
 * preview (image, video playing, song playing), "Use" or a double click to
 * take it. `allProjects` adds the "all projects" scope. */
export function AssetPicker({ projectId, kind = "image", onPick, onClose, title, allProjects = false, upload = false }: {
  projectId: string; kind?: string; onPick: (a: Asset) => void; onClose: () => void; title?: string; allProjects?: boolean;
  /** offer a file from this computer too: it joins the project and is picked at once */
  upload?: boolean;
}) {
  const { t, lang } = useT();
  const app = useApp();
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState<"project" | "all">("project");
  const [items, setItems] = useState<(Asset & { project_name?: string })[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [focus, setFocus] = useState<(Asset & { project_name?: string }) | null>(null);
  const [loadError, setLoadError] = useState("");
  const request = useRef(0);
  const grid = useRef<HTMLDivElement>(null);
  const dq = useDebounced(query, 220);
  const load = useCallback(async (offset: number) => {
    const id = ++request.current;
    setLoading(true); setLoadError("");
    if (!offset) { setFocus(null); setItems([]); setNext(null); }
    try {
      const params = { kind, query: dq || undefined, limit: 60, offset };
      const res = scope === "all" ? await api.allAssets(params) : await api.assets(projectId, params);
      if (request.current !== id) return;
      // an empty project opens on every project's library instead
      if (!offset && !dq && scope === "project" && allProjects && !res.items.length) { setScope("all"); return; }
      setItems((prev) => (offset ? [...prev, ...res.items] : res.items));
      setNext(res.has_more ? res.next_offset : null);
      if (!offset) setFocus((f) => (f && res.items.some((a) => a.id === f.id) ? f : res.items[0] || null));
    } catch (e) { if (request.current === id) setLoadError((e as Error).message); }
    finally { if (request.current === id) setLoading(false); }
  }, [projectId, kind, dq, scope, allProjects]);
  useEffect(() => { load(0); return () => { request.current++; }; }, [load]);
  const selectionReady = !!focus && !loading && query === dq && !loadError && items.some((a) => a.id === focus.id);
  const columns = () => grid.current ? getComputedStyle(grid.current).gridTemplateColumns.split(" ").length : 1;
  const move = (step: number, focusTile = false) => {
    if (!items.length) return;
    const i = Math.max(0, items.findIndex((a) => a.id === focus?.id));
    const nextIndex = Math.min(items.length - 1, Math.max(0, i + step));
    setFocus(items[nextIndex]);
    if (focusTile) (grid.current?.children[nextIndex] as HTMLElement | undefined)?.focus();
  };
  return (
    <Modal title={title || t("pickImage")} onClose={onClose} wide footer={(
      <>
        <span className="hint grow">{t("pickerHint")}</span>
        {upload && <label className="btn upload-label">{uploading ? <Loader2 size={14} className="spin" /> : <Upload size={14} />} {t("pickerUpload")}
          <input hidden type="file" accept={`${kind}/*`} disabled={uploading} onChange={async (e) => {
            const file = e.target.files?.[0]; e.target.value = "";
            if (!file) return;
            setUploading(true);
            try { const asset = await api.upload(projectId, file); app.bump(); onPick(asset); }
            catch (err) { app.toast((err as Error).message, "bad"); setUploading(false); }
          }} /></label>}
        <button className="btn" onClick={onClose}>{t("cancel")}</button>
        <button className="btn primary" disabled={!selectionReady} onClick={() => selectionReady && focus && onPick(focus)}>{t("pickerUse")}</button>
      </>
    )}>
      <div className="picker2">
        <div className="picker2-list">
          <div className="row" style={{ gap: 6, marginBottom: 10 }}>
            <input className="grow" aria-label={t("search")} placeholder={t("search")} value={query} autoFocus
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); move((e.key === "ArrowDown" ? 1 : -1) * columns()); }
                if (e.key === "Enter" && selectionReady && focus) onPick(focus);
              }} />
            {allProjects && (
              <div className="seg">
                <button className={scope === "project" ? "on" : ""} onClick={() => setScope("project")}>{t("pickerThisProject")}</button>
                <button className={scope === "all" ? "on" : ""} onClick={() => setScope("all")}>{t("pickerAllProjects")}</button>
              </div>
            )}
          </div>
          <div className="picker-grid picker2-grid" ref={grid}>
            {items.map((a) => (
              <button key={a.id} className={focus?.id === a.id ? "on" : ""} title={assetName(a.name, lang) || a.id}
                aria-pressed={focus?.id === a.id} onFocus={() => setFocus(a)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !loading && query === dq && !loadError) { e.preventDefault(); onPick(a); return; }
                  const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : e.key === "ArrowDown" ? columns() : e.key === "ArrowUp" ? -columns() : 0;
                  if (step) { e.preventDefault(); move(step, true); }
                }}
                onClick={() => setFocus(a)} onDoubleClick={() => { if (!loading && query === dq && !loadError) onPick(a); }}>
                {thumbUrl(a) ? <img src={thumbUrl(a)} alt="" loading="lazy" /> : <div className="media-icon"><KindIcon kind={a.kind} /></div>}
                <span className="picker2-name ellipsis">{assetName(a.name, lang) || a.id}</span>
                {scope === "all" && a.project_name && <span className="picker2-proj ellipsis">{a.project_name}</span>}
              </button>
            ))}
          </div>
          {loading && <p className="small muted" role="status">{t("loading")}</p>}
          {loadError && <div role="alert"><p>{loadError}</p><button className="btn" onClick={() => load(0)}>{t("recheck")}</button></div>}
          {!loading && !loadError && items.length === 0 && <p className="small muted">{t("pickerEmpty")}</p>}
          {next != null && <button className="btn sm ghost" style={{ marginTop: 8 }} disabled={loading} onClick={() => load(next)}>{t("pickerMore")}</button>}
        </div>
        <div className="picker2-preview">
          {focus ? (
            <>
              {focus.kind === "video" ? <video key={focus.id} src={`/generation/api/assets/${focus.id}/file`} controls autoPlay muted loop playsInline />
                : focus.kind === "audio" ? (
                  <div className="stack" style={{ gap: 8, width: "100%" }}>
                    <div className="media-icon" style={{ height: 120 }}><KindIcon kind="audio" size={40} /></div>
                    <audio key={focus.id} src={`/generation/api/assets/${focus.id}/file`} controls autoPlay style={{ width: "100%" }} />
                  </div>
                ) : <button className="reference-preview" onClick={() => app.openAsset(focus.id)} aria-label={lang === "es" ? "Ampliar referencia" : "Enlarge reference"}><img src={focus.kind === "image" ? `/generation/api/assets/${focus.id}/file` : thumbUrl(focus)} alt={focus.name || ""} /></button>}
              <strong className="ellipsis" style={{ maxWidth: "100%" }}>{assetName(focus.name, lang) || focus.id}</strong>
              <span className="small muted">
                {[focus.project_name, focus.width && focus.height ? `${focus.width}×${focus.height}` : "",
                  focus.duration_s ? `${Math.floor(focus.duration_s / 60)}:${String(Math.round(focus.duration_s % 60)).padStart(2, "0")}` : "",
                  focus.created_at?.slice(0, 10)].filter(Boolean).join(" · ")}
              </span>
              {focus.tags?.length > 0 && <span className="small muted ellipsis">{focus.tags.join(", ")}</span>}
              <button className="btn primary" disabled={!selectionReady} onClick={() => selectionReady && onPick(focus)}>{t("pickerUse")}</button>
            </>
          ) : <span className="small muted">{t("pickerNothing")}</span>}
        </div>
      </div>
    </Modal>
  );
}

// -------------------------------------------------------------- toasts

export function useToasts() {
  const [toasts, setToasts] = useState<{ id: number; text: string; tone: string }[]>([]);
  const counter = useRef(0);
  const toast = useCallback((text: string, tone: "ok" | "bad" | "info" = "info") => {
    const id = ++counter.current;
    setToasts((ts) => [...ts, { id, text, tone }]);
    setTimeout(() => setToasts((ts) => ts.filter((x) => x.id !== id)), tone === "bad" ? 7000 : 3800);
  }, []);
  const host = (
    <div className="toast-host" aria-live="polite">
      {toasts.map((x) => <div key={x.id} className={`toast ${x.tone}`}>{x.text}</div>)}
    </div>
  );
  return { toast, host };
}

export function timeAgo(iso: string | null | undefined, lang: string): string {
  if (!iso) return "";
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  const rtf = new Intl.RelativeTimeFormat(lang, { numeric: "auto" });
  if (s < 60) return rtf.format(-Math.round(s), "second");
  if (s < 3600) return rtf.format(-Math.round(s / 60), "minute");
  if (s < 86400) return rtf.format(-Math.round(s / 3600), "hour");
  return rtf.format(-Math.round(s / 86400), "day");
}

export const fmtTime = (s: number) => {
  const m = Math.floor(s / 60);
  const sec = s - m * 60;
  return `${m}:${sec.toFixed(1).padStart(4, "0")}`;
};
