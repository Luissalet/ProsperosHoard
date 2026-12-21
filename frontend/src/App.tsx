import { createPortal } from "react-dom";
import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import "./styles.css";
import "./views/videos.css";
import "./studio.css";
import "./project-studio.css";
import { api, type ApiError, type Job, type Paged, type Project } from "./api";
import { I18nContext, detectLang, makeT, type Lang } from "./i18n";
import { AppContext, ErrorBoundary, type Route, useToasts } from "./components/ui";
import { Lightbox } from "./components/Lightbox";
import FaustusCopilot from "./components/FaustusCopilot";
import { MissingFamilyItem } from "./components/family";
import { ProjectsView } from "./views/Projects";
import { OverviewView } from "./views/Overview";
import { CastView } from "./views/Cast";
import { StudioView } from "./views/Studio";
import { VideoWorkspaceView } from "./views/VideoWorkspace";
import { LibraryView } from "./views/Library";
import { DesignerView } from "./views/Designer";
import { AudioView } from "./views/Audio";
import { TimelineView } from "./views/Timeline";
import { BoardsView } from "./views/Boards";
import { JobsView } from "./views/Jobs";
import { BackendsView } from "./views/Backends";
import { ActivityView } from "./views/Activity";
import { SettingsView } from "./views/Settings";
import { VoiceView } from "./views/Voice";
import { ProductionsView } from "./views/Productions";
import { VideosView } from "./views/Videos";
import { CinemaView } from "./views/Cinema";
import { EditPlansView } from "./views/EditPlans";
import { ManimScenesView } from "./views/ManimScenes";
import { PromoFromWebView } from "./views/PromoFromWeb";
import { ContinuityView } from "./views/Continuity";
import { QrVideoView } from "./views/QrVideo";
import { Vitals } from "./components/Vitals";

// the node canvas pulls in its graph library: loaded when first opened
// After an update the old page asks for chunks that no longer exist: load
// the new version once instead of showing a blank screen.
function reloadOnStale<T>(load: () => Promise<T>): () => Promise<T> {
  return () => load().catch((err) => {
    let reloaded = false;
    try { reloaded = sessionStorage.getItem("prospero.chunk-reload") === "1"; sessionStorage.setItem("prospero.chunk-reload", "1"); }
    catch { /* no storage: try once anyway */ }
    if (!reloaded) { window.location.reload(); return new Promise<T>(() => undefined); }
    throw err;
  });
}
try { window.addEventListener("load", () => setTimeout(() => sessionStorage.removeItem("prospero.chunk-reload"), 5000)); }
catch { /* ignore */ }
const SpacesView = lazy(reloadOnStale(() => import("./views/Spaces").then((m) => ({ default: m.SpacesView }))));

const PROJECT_IDS = new Set(["overview", "video", "spaces", "cast", "generate", "library", "designer", "audio", "timeline", "boards", "delivery", "manim", "qr", "promo", "continuity"]);
const ACTIVE_STATES: string[] = ["queued", "waiting_gpu", "running"];

function parseHash(): Route {
  const parts = window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(part => {
    try { return decodeURIComponent(part); } catch { return part; }
  });
  if (parts[0] === "p" && parts[1]) return { projectId: parts[1], section: parts[2] === "generate" && parts[3] && parts[3] !== "clip" ? "create" : parts[2] || "overview", arg: parts[3] };
  return { projectId: null, section: parts[0] || "videos", arg: parts[1] };
}

function readStore(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function writeStore(key: string, value: string) {
  try { localStorage.setItem(key, value); } catch { /* ignore */ }
}

export default function App() {
  const [lang, setLang] = useState<Lang>(detectLang());
  // dark by default (a creative tool); the toggle remembers the choice
  const [theme, setTheme] = useState<"dark" | "light">((readStore("prospero.theme") as "dark" | "light") || "dark");
  useEffect(() => {
    const follow = (event: Event) => { const { lang: l, theme: th } = (event as CustomEvent).detail; setLang(l); setTheme(th); };
    document.addEventListener("prospero-prefer", follow);
    return () => document.removeEventListener("prospero-prefer", follow);
  }, []);
  const [route, setRoute] = useState<Route>(parseHash());
  const [lastProject, setLastProject] = useState<string | null>(readStore("prospero.project"));
  const [projects, setProjects] = useState<Project[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [demo, setDemo] = useState(false);
  const [lightbox, setLightbox] = useState<{ id: string; list: string[] } | null>(null);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [viewerLayer, setViewerLayer] = useState(40);
  useEffect(() => { if (!lightbox) setViewerLayer(40); }, [lightbox]);
  const [dataVersion, setDataVersion] = useState(0);
  const [statusEnd] = useState(() => document.getElementById("pr-status-end"));
  const { toast, host } = useToasts();
  const t = useMemo(() => makeT(lang), [lang]);
  const i18n = useMemo(() => ({ t, lang }), [t, lang]);

  useEffect(() => {
    const onHash = () => { setRoute(parseHash()); setLightbox(null); };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);

  const projectId = route.projectId || lastProject;
  useEffect(() => { if (route.projectId) { setLastProject(route.projectId); writeStore("prospero.project", route.projectId); } }, [route.projectId]);

  const [projectLoad, setProjectLoad] = useState<"loading" | "ready" | "error">("loading");
  const [projectsComplete, setProjectsComplete] = useState(false);
  const projectRequest = useRef<AbortController | null>(null);
  const loadProjects = useCallback(() => {
    projectRequest.current?.abort();
    const controller = new AbortController();
    projectRequest.current = controller;
    setProjectLoad("loading");
    api.projects(undefined, controller.signal).then((result) => {
      if (controller.signal.aborted) return;
      setProjects(result.items);
      setProjectsComplete(!result.has_more);
      setProjectLoad("ready");
    }).catch(() => { if (!controller.signal.aborted) setProjectLoad("error"); });
  }, []);
  useEffect(() => {
    loadProjects();
    return () => projectRequest.current?.abort();
  }, [loadProjects, dataVersion]);
  // A remembered project can be older than the first page.
  useEffect(() => {
    if (lastProject && projectsComplete && !projects.some((p) => p.id === lastProject)) setLastProject(null);
  }, [projects, projectsComplete, lastProject]);
  useEffect(() => { api.health().then((h) => setDemo(h.demo)).catch(() => undefined); }, []);

  // Jobs: every active job (paged), the most recent ones, and any job a view
  // tracks (a render, an audiobook...) even once it is older than both.
  const tracked = useRef<Set<string>>(new Set());
  const trackedCache = useRef<Map<string, Job>>(new Map());
  const pollSeq = useRef(0);
  const jobsSig = useRef("");
  const refreshJobs = useCallback(() => {
    const seq = ++pollSeq.current;
    (async () => {
      const activeItems: Job[] = [];
      let offset: number | null = 0;
      for (let page = 0; page < 4 && offset !== null; page++) {
        const r: Paged<Job> = await api.jobs({ state: "active", limit: 50, offset });
        activeItems.push(...r.items);
        offset = r.next_offset;
      }
      const recent = await api.jobs({ limit: 50 });
      const byId = new Map<string, Job>();
      for (const j of [...recent.items, ...activeItems]) byId.set(j.id, j);
      const missing = [...tracked.current].filter((id) => {
        if (byId.has(id)) return false;
        const cached = trackedCache.current.get(id);
        return !cached || ACTIVE_STATES.includes(cached.state);
      });
      const fetched = await Promise.all(missing.map((id) => api.job(id).catch((e) => {
        if ((e as ApiError).status === 404) tracked.current.delete(id);
        return null;
      })));
      for (const j of fetched) if (j) trackedCache.current.set(j.id, j);
      for (const id of tracked.current) {
        const cached = trackedCache.current.get(id);
        if (byId.has(id)) trackedCache.current.set(id, byId.get(id)!);
        else if (cached) byId.set(id, cached);
      }
      if (seq !== pollSeq.current) return;  // a newer poll already answered
      const list = [...byId.values()].sort((a, b) => b.created_at.localeCompare(a.created_at) || b.id.localeCompare(a.id));
      const sig = list.map((j) => `${j.id}:${j.state}:${j.progress}:${j.message}:${j.finished_at}`).join("|");
      if (sig !== jobsSig.current) { jobsSig.current = sig; setJobs(list); }
    })().catch(() => undefined);
  }, []);
  const trackJobs = useCallback((ids: (string | null | undefined)[]) => {
    for (const id of ids) if (id) tracked.current.add(id);
    // keep the set bounded: the oldest tracked ids go first
    while (tracked.current.size > 200) {
      const first = tracked.current.values().next().value as string;
      tracked.current.delete(first);
      trackedCache.current.delete(first);
    }
  }, []);
  const active = useMemo(() => jobs.filter((j) => ACTIVE_STATES.includes(j.state)), [jobs]);
  useEffect(() => {
    refreshJobs();
    const id = setInterval(refreshJobs, active.length ? 1200 : 5000);
    return () => clearInterval(id);
  }, [refreshJobs, active.length]);
  // when a job finishes, views that list assets reload
  const doneKey = jobs.filter((j) => j.state === "done").map((j) => j.id).slice(0, 5).join(",");
  useEffect(() => { if (doneKey) setDataVersion((v) => v + 1); }, [doneKey]);

  const go = useCallback((section: string, arg?: string) => {
    let hash: string;
    if (PROJECT_IDS.has(section)) {
      const pid = projectId || projects[0]?.id;
      if (!pid) { window.location.hash = "#/projects"; return; }
      const target = section === "generate" && arg && arg !== "clip" ? "create" : section;
      hash = `#/p/${pid}/${target}${arg ? `/${arg}` : ""}`;
    } else hash = `#/${section}${arg ? `/${arg}` : ""}`;
    if (window.location.hash !== hash) window.location.hash = hash;
    else setRoute(parseHash());
  }, [projectId, projects]);

  const setProject = useCallback((id: string | null) => {
    if (!id) { window.location.hash = "#/projects"; return; }
    window.location.hash = `#/p/${id}/create`;
  }, []);

  // global shortcuts: G generate, / search (Library handles focus), Esc handled by overlays
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.composedPath().some(node => node instanceof HTMLElement &&
        (node.tagName === "INPUT" || node.tagName === "TEXTAREA" || node.tagName === "SELECT" || node.isContentEditable))) return;
      if (e.ctrlKey || e.metaKey || e.altKey || lightbox) return;
      if (e.key === "g" || e.key === "G") { e.preventDefault(); go("generate"); }
      if (e.key === "/") {
        e.preventDefault();
        if (route.section !== "library") go("library");
        setTimeout(() => document.getElementById("library-search")?.focus(), 60);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [go, route.section, lightbox]);

  useEffect(() => {
    if (route.section === "asset" && route.arg) setLightbox({ id: route.arg, list: [route.arg] });
  }, [route.section, route.arg]);

  const openAsset = useCallback((id: string, list?: string[]) => setLightbox({ id, list: list || [id] }), []);
  const bump = useCallback(() => setDataVersion((v) => v + 1), []);
  // one object per real change, so consumers' effects are not re-run on every render
  const ctx = useMemo(() => ({
    route: { ...route, projectId }, go, projectId, setProject, toast, openAsset,
    jobs, refreshJobs, trackJobs, demo, dataVersion, bump,
  }), [route, projectId, go, setProject, toast, openAsset, jobs, refreshJobs, trackJobs, demo, dataVersion, bump]);

  // a new section starts at the top (and the narrow-screen menu closes)
  useEffect(() => {
    document.querySelector(".content")?.scrollTo({ top: 0 });
  }, [route.section, route.projectId]);

  // a file dropped outside a drop zone must not make the browser navigate away
  useEffect(() => {
    const hasFiles = (e: DragEvent) => Array.from(e.dataTransfer?.types || []).includes("Files");
    const onOver = (e: DragEvent) => {
      if (!hasFiles(e) || e.defaultPrevented) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "none";
    };
    const onDrop = (e: DragEvent) => { if (hasFiles(e)) e.preventDefault(); };
    window.addEventListener("dragover", onOver);
    window.addEventListener("drop", onDrop);
    return () => { window.removeEventListener("dragover", onOver); window.removeEventListener("drop", onDrop); };
  }, []);

  const section = route.section;

  let view;
  const needsProject = PROJECT_IDS.has(section);
  if (section === "missing") view = <MissingFamilyItem back={() => go("projects")} />;
  else if (section === "asset") view = null;
  else if (section === "create") view = <VideoWorkspaceView />;
  else if (needsProject && !projectId) view = <ProjectsView projects={projects} loadState={projectLoad} reload={loadProjects} />;
  else if (section === "videos" || section === "productions" && !route.arg) view = <VideosView />;
  else if (section === "video" && !route.arg) view = <VideosView key={projectId} projectId={projectId!} />;
  else if (section === "overview") view = <OverviewView key={projectId} />;
  else if (section === "video") view = <ProductionsView key={`${projectId}/${route.arg || ""}`} projectId={projectId!} />;
  else if (section === "spaces") view = <Suspense fallback={null}><SpacesView key={projectId} /></Suspense>;
  else if (section === "cast") view = <CastView key={projectId} />;
  else if (section === "generate") view = <StudioView key={`${projectId}/${route.arg || ""}`} />;
  else if (section === "library") view = <LibraryView key={projectId} />;
  else if (section === "designer") view = <DesignerView key={projectId} />;
  else if (section === "audio") view = <AudioView key={projectId} />;
  else if (section === "timeline") view = <TimelineView key={projectId} />;
  else if (section === "boards") view = <BoardsView key={projectId} />;
  else if (section === "delivery") view = <EditPlansView key={projectId} />;
  else if (section === "manim") view = <ManimScenesView key={projectId} />;
  else if (section === "qr") view = <QrVideoView key={projectId} />;
  else if (section === "promo") view = <PromoFromWebView key={projectId} />;
  else if (section === "continuity") view = <ContinuityView key={projectId} />;
  else if (section === "voice") view = <VoiceView />;
  else if (section === "cinema") view = <CinemaView />;
  else if (section === "productions") view = <ProductionsView key={route.arg || ""} />;
  else if (section === "jobs") view = <JobsView projects={projects} />;
  else if (section === "backends") view = <BackendsView />;
  else if (section === "activity") view = <ActivityView />;
  else if (section === "settings") view = <SettingsView />;
  else view = <ProjectsView projects={projects} loadState={projectLoad} reload={loadProjects} />;

  return (
    <I18nContext.Provider value={i18n}>
      <AppContext.Provider value={ctx}>
        <div className={`app${section === "spaces" && route.arg || section === "create" ? " workspace-mode" : ""}`} inert={Boolean(lightbox)}>
          <main className="main">
            <div className={`content studio-content section-${section}`} ><ErrorBoundary key={`${section}/${projectId || ""}/${route.arg || ""}`}>{view}</ErrorBoundary></div>
          </main>
        </div>
        {lightbox && <Lightbox assetId={lightbox.id} list={lightbox.list} onClose={() => { setLightbox(null); if (section === "asset") go("projects"); }}
          onNavigate={(id) => setLightbox({ ...lightbox, id })} copilotOpen={copilotOpen} onLayerChanged={setViewerLayer} />}
        {host}
        {statusEnd && createPortal(<>{demo && <span className="h-ins" title={t("demoHint")}>{t("demoBadge")}</span>}<Vitals /></>, statusEnd)}
        <FaustusCopilot projectId={projectId} route={route} assetId={lightbox?.id}
          overlayLayer={viewerLayer + 1} onOpenChanged={setCopilotOpen}
          lang={lang} theme={theme} onChanged={() => { setDataVersion(v => v + 1); refreshJobs(); }} />
      </AppContext.Provider>
    </I18nContext.Provider>
  );
}
