import { createElement, useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { MoreHorizontal, Plus, Search } from "lucide-react";
import { api } from "../api";
import { useT } from "../i18n";
import { Modal, timeAgo, useApp } from "../components/ui";
import { DirectorModal } from "./Director";
import { FromThingModal, studioPost, type Source } from "./FromThing";
import { RecipesCard } from "./Productions";
import { ShortModal } from "./Shorts";
import { VideoModal } from "./VideoModal";

/** A video of the studio, made on the timeline or by a production. */
export interface Thing {
  uri: string; title: string; summary: string; updated: string | null; project: { uri: string; title: string } | null; formats: string[];
  form?: "montage" | "video" | "short" | "film" | "explainer"; seconds?: number | null; shots?: number; status?: string | null; cover?: boolean;
}
type Pending = Record<string, number>;

const FORMS: Record<string, [string, string]> = {
  montage: ["Montaje", "Edit"], video: ["Videoclip", "Music video"], short: ["Corto narrado", "Narrated short"],
  film: ["Película", "Film"], explainer: ["Explicativo", "Explainer"],
};
const STATES: Record<string, [string, string, string]> = {
  running: ["En marcha", "Running", "h-ins-on"], queued: ["Por continuar", "To continue", ""], awaiting_review: ["Espera tu revisión", "Waits for you", "h-ins-on"],
  failed: ["Con un fallo", "Failed", "h-ins-x"], cancelled: ["Parado", "Stopped", ""], draft: ["Borrador", "Draft", ""],
};
const idOf = (thing: Thing) => decodeURIComponent(thing.uri.split("/").pop()!);
const clock = (seconds?: number | null) => seconds ? `${Math.floor(seconds / 60)}:${String(Math.round(seconds % 60)).padStart(2, "0")}` : "";

async function montage(path: string, method: string, body?: unknown) {
  const call = () => fetch("/editing/api" + path, { method, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  let answer = await call();
  if (answer.status === 409) {                                        // the editor was asleep
    await fetch("/api/studio/modules/editing", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ enabled: true }) });
    answer = await call();
  }
  const result = await answer.json();
  if (!answer.ok) throw new Error(result.error || answer.statusText);
  return result;
}

export function Menu({ label, icon, primary, children }: { label: string; icon?: ReactNode; primary?: boolean; children: (close: () => void) => ReactNode }) {
  const [at, setAt] = useState<{ right: number; top: number } | null>(null);
  const button = useRef<HTMLButtonElement>(null), menu = useRef<HTMLDivElement>(null);
  const close = useCallback(() => { setAt(null); button.current?.focus(); }, []);
  useEffect(() => {
    if (!at) return;
    menu.current?.querySelector<HTMLElement>("button")?.focus();
    const down = (event: MouseEvent) => { if (!menu.current?.contains(event.target as Node) && !button.current?.contains(event.target as Node)) setAt(null); };
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.stopPropagation(); close(); }
      if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
      event.preventDefault();
      const rows = [...menu.current!.querySelectorAll<HTMLElement>("button")], here = rows.indexOf(document.activeElement as HTMLElement);
      rows[(here + (event.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length]?.focus();
    };
    document.addEventListener("mousedown", down);
    document.addEventListener("keydown", key, true);
    return () => { document.removeEventListener("mousedown", down); document.removeEventListener("keydown", key, true); };
  }, [at, close]);
  return <>
    <button ref={button} className={primary ? "h-btn h-btn-1" : icon ? "h-btn h-btn-0 h-btn-i" : "h-btn"} aria-haspopup="menu" aria-expanded={!!at} aria-label={label} title={icon && !primary ? label : undefined}
      onClick={() => { const box = button.current!.getBoundingClientRect(); setAt(at ? null : { right: Math.max(8, innerWidth - box.right), top: box.bottom + 4 }); }}>{icon}{(primary || !icon) && label}</button>
    {at && <div ref={menu} className="h-menu h-suelto" role="menu" style={at}>{children(close)}</div>}
  </>;
}
export const Item = ({ run, danger, note, children }: { run: () => void; danger?: boolean; note?: string; children: ReactNode }) =>
  <button className="h-fila" role="menuitem" style={danger ? { color: "var(--hoard-peligro-tinta)" } : undefined} onClick={run}><span className="h-crece">{children}</span>{note && <small>{note}</small>}</button>;

export function VideosView({ projectId }: { projectId?: string }) {
  const { lang } = useT();
  const es = lang === "es", app = useApp(), say = (a: string, b: string) => es ? a : b;
  const [things, setThings] = useState<Thing[] | null>(null), [error, setError] = useState("");
  const [pending, setPending] = useState<Pending>({});
  const [sources, setSources] = useState<Record<string, Source>>({});
  const [query, setQuery] = useState(""), [form, setForm] = useState<"all" | "montage" | "made">("all");
  const [chosen, setChosen] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"" | "video" | "short" | "explainer" | "film" | "thing" | "recipes" | "rename" | "delete">("");
  const [name, setName] = useState("");
  const table = useRef<HTMLTableElement>(null);

  const load = useCallback(async () => {
    try {
      const [rows, waiting] = await Promise.all([
        fetch("/api/family/things?kind=production&limit=500").then(r => r.json()),
        fetch("/api/family/proposals?status=ready,open&limit=200").then(r => r.json()).catch(() => ({ proposals: [] })),
      ]);
      setThings(rows.things || []);
      const counts: Pending = {};
      for (const proposal of waiting.proposals || []) counts[proposal.uri] = (counts[proposal.uri] || 0) + (proposal.counts?.pending || 0);
      setPending(counts);
      setError(rows.ok ? "" : rows.error || rows.reason);
      fetch("/api/studio/sources").then(r => r.json()).then(r => setSources(Object.fromEntries((r.videos || []).map((s: Source) => [s.production, s])))).catch(() => undefined);
    } catch (e) { setError((e as Error).message); }
  }, []);
  useEffect(() => { load(); }, [load, app.dataVersion]);
  useEffect(() => { const again = () => load(); document.addEventListener("hoard-converted", again); return () => document.removeEventListener("hoard-converted", again); }, [load]);

  const shown = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return (things || []).filter(thing => (!projectId || thing.project?.uri.endsWith("/" + projectId))
      && (form === "all" || (form === "montage") === (thing.form === "montage"))
      && words.every(word => `${thing.title} ${thing.project?.title || ""} ${(FORMS[thing.form || ""] || []).join(" ")}`.toLowerCase().includes(word)));
  }, [things, query, form, projectId]);
  const current = shown.find(thing => thing.uri === chosen) || shown[0] || null;

  const origin = current ? sources[idOf(current)] : undefined;
  const [busy, setBusy] = useState(false);
  const follow = async (thing: Thing) => {
    setBusy(true);
    try {
      const made = await studioPost("video-update", { production: idOf(thing) });
      if (made.changes) location.href = made.url;
      else { app.toast(say("El vídeo ya está al día", "The video is up to date"), "ok"); await load(); }
    } catch (e) { app.toast((e as Error).message, "bad"); }
    setBusy(false);
  };

  const open = (thing: Thing) => {
    const id = idOf(thing);
    if (thing.form === "montage") location.href = `/editing/#/p/${encodeURIComponent(id)}`;
    else if (thing.project) location.hash = `#/p/${thing.project.uri.split("/").pop()}/video/${encodeURIComponent(id)}`;
    else app.go("productions", id);
  };
  const started = (slug: string) => {
    setDialog("");
    api.production(slug).then(s => { location.hash = s.project_id ? `#/p/${s.project_id}/video/${slug}` : `#/productions/${slug}`; }).catch(() => app.go("productions", slug));
  };
  const move = (event: React.KeyboardEvent, at: number) => {
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: shown.length - 1 }[event.key];
    if (event.key === "Enter") { event.preventDefault(); open(shown[at]); }
    if (to === undefined || !shown[to]) return;
    event.preventDefault();
    setChosen(shown[to].uri);
    table.current?.querySelectorAll<HTMLElement>("tbody tr")[to]?.focus();
  };
  const act = async (work: () => Promise<unknown>, said: string) => {
    try { await work(); setDialog(""); app.toast(said, "ok"); await load(); } catch (e) { app.toast((e as Error).message, "bad"); }
  };

  return <div className="videos">
    <div className="h-herr">
      <label className="find"><Search size={14} /><input className="h-campo" type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder={say("Buscar vídeo", "Find a video")} aria-label={say("Buscar vídeo", "Find a video")} /></label>
      <div className="h-seg" role="group" aria-label={say("Tipo", "Type")}>
        {([["all", say("Todos", "All")], ["montage", say("Montajes", "Edits")], ["made", say("Producciones", "Productions")]] as const).map(([id, text]) =>
          <button key={id} aria-pressed={form === id} onClick={() => setForm(id)}>{text}</button>)}
      </div>
      <span className="h-crece" />
      <Menu label={say("Nuevo vídeo", "New video")} icon={<Plus size={15} />} primary>{close => <>
        <Item run={() => { location.href = "/editing/#/new"; }}>{say("Montaje", "Edit")}</Item>
        <Item run={() => { close(); setDialog("video"); }}>{say("Videoclip", "Music video")}</Item>
        <Item run={() => { close(); setDialog("short"); }}>{say("Corto narrado", "Narrated short")}</Item>
        <Item run={() => { close(); setDialog("explainer"); }}>{say("Explicativo", "Explainer")}</Item>
        <Item run={() => { close(); setDialog("film"); }}>{say("Película dirigida", "Directed film")}</Item>
        <Item run={() => { close(); setDialog("recipes"); }}>{say("Repetir una receta", "Repeat a recipe")}</Item>
        <hr />
        <Item run={() => { close(); setDialog("thing"); }}>{say("Desde algo de otra app", "From something in another app")}</Item>
        <Item run={() => { location.href = "/editing/#/import"; }}>{say("Importar un montaje", "Import an edit")}</Item>
        <Item run={() => { location.href = "/editing/#/tour"; }}>{say("Recorrido de imágenes", "Walk through pictures")}</Item>
        <Item run={() => { location.href = "/editing/#/templates"; }}>{say("Desde una plantilla", "From a template")}</Item>
      </>}</Menu>
    </div>
    <div className="videos-body">
      <div className="h-rueda">
        {error && <div className="h-aviso" role="alert"><span className="h-crece">{error}</span><button className="h-btn h-btn-s" onClick={load}>{say("Reintentar", "Retry")}</button></div>}
        {things && !shown.length && !error && <div className="h-vacio">
          <b>{query ? say(`Ningún vídeo con «${query}»`, `No video with “${query}”`) : say("Ningún vídeo todavía", "No videos yet")}</b>
          {query ? <button className="h-btn" onClick={() => setQuery("")}>{say("Borrar la búsqueda", "Clear the search")}</button>
            : <button className="h-btn" onClick={() => { location.href = "/editing/#/new"; }}>{say("Empezar un montaje", "Start an edit")}</button>}
        </div>}
        {!!shown.length && <table className="h-tabla" ref={table}><thead><tr>
          <th style={{ width: 76 }} /><th>{say("Vídeo", "Video")}</th><th>{say("Tipo", "Type")}</th>{!projectId && <th>{say("Proyecto", "Project")}</th>}
          <th className="h-num">{say("Planos", "Shots")}</th><th className="h-num">{say("Duración", "Length")}</th><th>{say("Estado", "State")}</th><th className="h-num">{say("Cambiado", "Changed")}</th>
        </tr></thead><tbody>{shown.map((thing, at) => {
          const state = STATES[thing.status || ""], waiting = pending[thing.uri];
          return <tr key={thing.uri} tabIndex={current === thing ? 0 : -1} aria-selected={current === thing} data-hoard-thing={thing.uri} data-hoard-type="video" data-hoard-title={thing.title}
            onClick={() => setChosen(thing.uri)} onDoubleClick={() => open(thing)} onKeyDown={event => move(event, at)}>
            <td><span className="frame">{thing.cover && <img src={`/api/family/thumb?uri=${encodeURIComponent(thing.uri)}`} alt="" loading="lazy" onError={event => { event.currentTarget.style.display = "none"; }} />}</span></td>
            <td><b>{thing.title}</b></td><td>{(FORMS[thing.form || "video"] || FORMS.video)[es ? 0 : 1]}</td>
            {!projectId && <td>{thing.project?.title}</td>}<td className="h-num">{thing.shots || ""}</td><td className="h-num">{clock(thing.seconds)}</td>
            <td>{waiting ? <span className="h-ins h-ins-on">{say(`${waiting} por decidir`, `${waiting} to decide`)}</span> : sources[idOf(thing)]?.changed ? <span className="h-ins h-ins-on">{say("Su origen cambió", "Source changed")}</span> : state && <span className={`h-ins ${state[2]}`}>{state[es ? 0 : 1]}</span>}</td>
            <td className="h-num">{timeAgo(thing.updated, lang)}</td>
          </tr>;
        })}</tbody></table>}
      </div>
      {current && <aside className="h-panel videos-side" aria-label={current.title}>
        <div className="h-panel-cab"><span className="h-crece">{current.title}</span>
          {current.form === "montage" && <Menu label={say("Más", "More")} icon={<MoreHorizontal size={16} />}>{close => <>
            <Item run={() => { close(); setName(current.title); setDialog("rename"); }}>{say("Cambiar el nombre", "Rename")}</Item>
            <Item run={() => { location.href = `/editing/#/templates/${encodeURIComponent(idOf(current))}`; }}>{say("Guardar como plantilla", "Save as template")}</Item>
            <hr /><Item danger run={() => { close(); setDialog("delete"); }}>{say("Eliminar", "Delete")}</Item>
          </>}</Menu>}</div>
        <div className="h-rueda">{origin && <div className="videos-origin"><span>{say("Hecho con", "Made from")}</span>
            <button className="h-btn h-btn-0" onClick={() => (window as any).hoardGestures?.openThing?.({ uri: origin.uri, title: origin.title })} disabled={origin.gone}>{origin.title}</button><small>{origin.gone ? say("ya no está", "gone") : origin.app_name}</small></div>}
          {createElement("hoard-preview", { key: current.uri + current.updated, uri: current.uri })}
          {current.form !== "montage" && createElement("prospero-related", { key: "r" + current.uri, uri: current.uri, lang })}</div>
        <div className="videos-foot">
          {current.formats.includes("video/mp4") && <a className="h-btn" href={`/api/family/material?uri=${encodeURIComponent(current.uri)}&type=video%2Fmp4&raw=1`} download>{say("Descargar", "Download")}</a>}
          {origin?.changed && !pending[current.uri] && <button className="h-btn" disabled={busy} onClick={() => follow(current)}>{say("Ver qué cambia", "See what changes")}</button>}
          <button className="h-btn" onClick={() => open(current)}>{pending[current.uri] ? say("Revisar los cambios", "Review the changes") : say("Abrir", "Open")}</button>
        </div>
      </aside>}
    </div>
    {dialog === "video" && <VideoModal projectId={projectId} onClose={() => setDialog("")} onStarted={started} />}
    {(dialog === "short" || dialog === "explainer") && <ShortModal initialExplanatory={dialog === "explainer"} onClose={() => setDialog("")} onStarted={started} />}
    {dialog === "film" && <DirectorModal onClose={() => setDialog("")} onStarted={started} />}
    {dialog === "thing" && <FromThingModal onClose={() => setDialog("")} />}
    {dialog === "recipes" && <Modal title={say("Repetir una receta", "Repeat a recipe")} onClose={() => setDialog("")}><RecipesCard onStarted={started} /></Modal>}
    {dialog === "rename" && current && <Modal title={say("Cambiar el nombre", "Rename")} onClose={() => setDialog("")}
      footer={<button className="btn primary" disabled={!name.trim()} onClick={() => act(() => montage(`/projects/${idOf(current)}`, "PATCH", { name: name.trim() }), say("Nombre cambiado", "Renamed"))}>{say("Cambiar", "Rename")}</button>}>
      <input autoFocus value={name} onChange={e => setName(e.target.value)} aria-label={say("Nombre", "Name")} style={{ width: "100%" }} /></Modal>}
    {dialog === "delete" && current && <Modal title={say(`¿Eliminar «${current.title}»?`, `Delete “${current.title}”?`)} onClose={() => setDialog("")}
      footer={<><button className="btn" onClick={() => setDialog("")}>{say("Cancelar", "Cancel")}</button><button className="btn armed" onClick={() => act(() => montage(`/projects/${idOf(current)}`, "DELETE"), say("Eliminado", "Deleted"))}>{say("Eliminar", "Delete")}</button></>}>
      <p>{say("Se borra el montaje con su historial. Los archivos originales y los vídeos ya exportados se quedan.", "The edit goes with its history. The original files and the videos already exported stay.")}</p></Modal>}
  </div>;
}
