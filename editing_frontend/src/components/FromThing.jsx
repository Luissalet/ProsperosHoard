import React, { useEffect, useState } from "react";
import { useApp, go } from "../App.jsx";
import { Modal, Spinner } from "./ui.jsx";

/** Things of any app of the family that a video can be made of. */
const TYPES = new Set(["deck", "page", "document", "text", "audio", "video", "image", "table", "recipe", "quote", "product", "place", "game", "design"]);

export default function FromThing({ onClose }) {
  const { lang, notify, fail } = useApp();
  const es = lang === "es", say = (a, b) => (es ? a : b);
  const [query, setQuery] = useState(""), [found, setFound] = useState(null), [error, setError] = useState("");
  const [chosen, setChosen] = useState(null), [shape, setShape] = useState(""), [busy, setBusy] = useState(false);
  useEffect(() => {
    const stop = new AbortController();
    const wait = setTimeout(() => {
      fetch(`/api/family/hub/api/things?limit=200&q=${encodeURIComponent(query)}`, { signal: stop.signal }).then(async (r) => {
        if (!r.ok) throw new Error(r.status === 503 || r.status === 502 ? say("El Hub no responde. Ábrelo para ver lo que hay en las otras apps.", "The Hub does not answer. Open it to see what the other apps have.") : r.statusText);
        const rows = (await r.json()).things.filter((x) => x.app !== "prospero" && TYPES.has(x.type));
        setFound(rows); setError(""); setChosen((old) => rows.find((x) => x.uri === old?.uri) || rows[0] || null);
      }).catch((e) => { if (e.name !== "AbortError") { setFound([]); setChosen(null); setError(e.message); } });
    }, query ? 160 : 0);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [query, lang]); // eslint-disable-line react-hooks/exhaustive-deps
  const make = async () => {
    if (!chosen || busy) return;
    setBusy(true);
    try {
      const answer = await fetch("/api/studio/video-from-thing", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ uri: chosen.uri, shape }) });
      const made = await answer.json().catch(() => ({}));
      if (!answer.ok) throw new Error(made.error || answer.statusText);
      if (made.left_out) notify(say(`Faltan ${made.left_out} imágenes que su app no enseña de una vez`, `${made.left_out} pictures its app does not show at once are missing`), "info");
      go(`p/${made.production}`);
    } catch (e) { fail(e); setBusy(false); }
  };
  const footer = <>
    <span className="seg" role="group" aria-label={say("Formato", "Shape")} style={{ marginRight: "auto" }}>{[["", say("El suyo", "Its own")], ["16:9", "16:9"], ["9:16", "9:16"], ["1:1", "1:1"]].map(([id, text]) =>
      <button type="button" key={id} aria-pressed={shape === id} onClick={() => setShape(id)}>{text}</button>)}</span>
    <button type="button" className="btn btn-primary" disabled={!chosen || busy} onClick={make}>{busy ? say("Montando los planos", "Laying out the shots") : say("Hacer el vídeo", "Make the video")}</button>
  </>;
  return (
    <Modal title={say("Un vídeo desde otra app", "A video from another app")} onClose={onClose} footer={footer} width={640}>
      <input className="field" autoFocus type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={say("Buscar en todas las apps", "Search every app")} aria-label={say("Buscar en todas las apps", "Search every app")} />
      {error ? <p role="alert" className="chip chip-err" style={{ height: "auto", whiteSpace: "normal", marginTop: 10, padding: "4px 10px" }}>{error}</p> : null}
      {!found ? <Spinner /> : null}
      <div role="listbox" aria-label={say("Cosas de otras apps", "Things of other apps")} style={{ maxHeight: 220, overflow: "auto", marginTop: 10 }}>
        {(found || []).map((x) => (
          <button type="button" role="option" key={x.uri} aria-selected={chosen === x} className={`btn ${chosen === x ? "btn-on" : "btn-ghost"}`} style={{ display: "flex", width: "100%", justifyContent: "space-between", gap: 10, marginBottom: 2 }} onClick={() => setChosen(x)}>
            <span className="ellipsis" style={{ minWidth: 0 }}>{x.title}</span><span className="muted" style={{ flex: "none" }}>{x.type_label?.[es ? "es" : "en"] || x.type} · {x.app_name}</span>
          </button>
        ))}
        {found && !found.length && !error ? <p className="muted">{query ? say(`Nada con «${query}»`, `Nothing with “${query}”`) : say("Las otras apps aún no tienen nada que enseñar", "The other apps have nothing to show yet")}</p> : null}
      </div>
    </Modal>
  );
}
