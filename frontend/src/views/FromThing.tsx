import { createElement, useEffect, useRef, useState } from "react";
import { Modal, timeAgo, useApp } from "../components/ui";
import { useT } from "../i18n";

/** A thing of any app of the family, as the Hub lists it. */
interface Found { uri: string; app: string; app_name: string; type: string; type_label?: { es: string; en: string }; title: string; summary?: string; updated?: string }

/** A video that comes from another thing, and whether that thing has moved on. */
export interface Source { production: string; uri: string; title: string; app_name: string; changed: boolean; gone: boolean }

const TYPES = new Set(["deck", "page", "document", "text", "audio", "video", "image", "table", "recipe", "quote", "product", "place", "game", "design"]);

export async function studioPost(path: string, body: unknown) {
  const answer = await fetch("/api/studio/" + path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const result = await answer.json().catch(() => ({}));
  if (!answer.ok) throw new Error(result.error || answer.statusText);
  return result;
}

/** Choose a presentation, an article, a recording or a set of pictures of any app: it opens as an edit. */
export function FromThingModal({ onClose }: { onClose: () => void }) {
  const { lang } = useT();
  const es = lang === "es", app = useApp(), say = (a: string, b: string) => es ? a : b;
  const [query, setQuery] = useState(""), [found, setFound] = useState<Found[] | null>(null), [error, setError] = useState("");
  const [chosen, setChosen] = useState<Found | null>(null), [shape, setShape] = useState(""), [busy, setBusy] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const stop = new AbortController();
    const wait = setTimeout(() => {
      fetch(`/api/family/hub/api/things?limit=200&q=${encodeURIComponent(query)}`, { signal: stop.signal }).then(async (r) => {
        if (!r.ok) throw new Error(r.status === 503 ? say("El Hub no responde. Ábrelo para ver lo que hay en las otras apps.", "The Hub does not answer. Open it to see what the other apps have.") : r.statusText);
        const rows = ((await r.json()).things as Found[]).filter((x) => x.app !== "prospero" && TYPES.has(x.type));
        setFound(rows); setError(""); setChosen((old) => rows.find((x) => x.uri === old?.uri) || rows[0] || null);
      }).catch((e) => { if (e.name !== "AbortError") { setFound([]); setError(e.message); } });
    }, query ? 160 : 0);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [query, lang]); // eslint-disable-line react-hooks/exhaustive-deps
  const make = async (thing = chosen) => {
    if (!thing || busy) return;
    setBusy(true);
    try {
      const made = await studioPost("video-from-thing", { uri: thing.uri, shape });
      if (made.left_out) app.toast(say(`Faltan ${made.left_out} imágenes que su app no enseña de una vez`, `${made.left_out} pictures its app does not show at once are missing`), "info");
      location.href = made.url;
    } catch (e) { app.toast((e as Error).message, "bad"); setBusy(false); }
  };
  const keys = (event: React.KeyboardEvent) => {
    if (!found?.length || !["ArrowDown", "ArrowUp", "Enter"].includes(event.key)) return;
    event.preventDefault();
    if (event.key === "Enter") { make(); return; }
    const at = found.findIndex((x) => x === chosen), next = Math.max(0, Math.min(found.length - 1, at + (event.key === "ArrowDown" ? 1 : -1)));
    setChosen(found[next]);
    list.current?.children[next]?.scrollIntoView({ block: "nearest" });
  };
  return <Modal title={say("Un vídeo desde otra app", "A video from another app")} onClose={onClose} wide footer={<>
    <span className="h-seg" role="group" aria-label={say("Formato", "Shape")}>{[["", say("El suyo", "Its own")], ["16:9", "16:9"], ["9:16", "9:16"], ["1:1", "1:1"]].map(([id, text]) =>
      <button type="button" key={id} aria-pressed={shape === id} onClick={() => setShape(id)}>{text}</button>)}</span>
    <button className="btn primary" disabled={!chosen || busy} onClick={() => make()}>{busy ? say("Montando los planos", "Laying out the shots") : say("Hacer el vídeo", "Make the video")}</button></>}>
    <div className="from-thing" onKeyDown={keys}>
      <input autoFocus type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={say("Buscar en todas las apps", "Search every app")} aria-label={say("Buscar en todas las apps", "Search every app")} />
      {error && <div className="h-aviso" role="alert">{error}</div>}
      <div className="from-body">
        <div className="from-list" role="listbox" aria-label={say("Cosas de otras apps", "Things of other apps")} ref={list}>
          {found?.map((x) => <button type="button" role="option" key={x.uri} aria-selected={chosen === x} className="h-fila" onClick={() => setChosen(x)} onDoubleClick={() => make(x)}>
            <span className="h-crece">{x.title}</span><small>{x.type_label?.[es ? "es" : "en"] || x.type}, {x.app_name}</small><small className="when">{x.updated ? timeAgo(x.updated, lang) : ""}</small></button>)}
          {found && !found.length && !error && <p className="muted">{query ? say(`Nada con «${query}»`, `Nothing with “${query}”`) : say("Las otras apps aún no tienen nada que enseñar", "The other apps have nothing to show yet")}</p>}
        </div>
        {chosen && createElement("hoard-preview", { key: chosen.uri, uri: chosen.uri })}
      </div>
    </div>
  </Modal>;
}
