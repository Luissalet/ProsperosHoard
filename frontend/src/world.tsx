/** Somebody of a world of the family, in the cast without describing them again. */
import { useEffect, useState } from "react";
import { api, type CastElement } from "./api";
import { Modal, useApp } from "./components/ui";
import { useT } from "./i18n";

interface Found { uri: string; title: string; type: string; summary?: string; project?: { title: string } | null; values?: Record<string, unknown> }
const KIND: Record<CastElement, string> = { character: "character", location: "place", prop: "item" };
const HUB = "/api/family/hub";

/** The picture they have in their own app; null when there is none or the Hub is not open. */
async function portrait(uri: string): Promise<File | null> {
  const answer = await fetch(`${HUB}/api/things/preview?uri=${encodeURIComponent(uri)}`).then((r) => r.json()).catch(() => null);
  const pictures = (answer?.blocks ?? []).flatMap((block: { as: string; src?: string; url?: string; items?: unknown[] }) => (block.as === "gallery" ? block.items ?? [] : [block]))
    .filter((block: { as: string }) => block.as === "image") as Array<{ src?: string; url?: string }>;
  const src = pictures[0]?.src ?? pictures[0]?.url;
  if (!src) return null;
  const blob = await fetch(src.startsWith("/api/") && !src.startsWith("/api/family/") ? HUB + src : src).then((r) => (r.ok ? r.blob() : null)).catch(() => null);
  return blob && blob.type.startsWith("image/") ? new File([blob], `retrato.${blob.type.split("/")[1]}`, { type: blob.type }) : null;
}

/** Their card as their own app writes it; with that app closed, what the Hub remembers of them. */
async function card(found: Found): Promise<Record<string, unknown>> {
  const type = found.type === "item" ? "data/json" : `${found.type}/json,data/json`;
  const answer = await fetch(`${HUB}/api/things/material?uri=${encodeURIComponent(found.uri)}&type=${type}`).catch(() => null);
  const data = answer?.ok ? await answer.json().catch(() => null) : null;
  if (data?.json) return data.json;
  if (!found.values) throw new Error(data?.error || answer?.statusText || found.title);
  return { name: found.title, uri: found.uri, project: found.project?.title, traits: Object.fromEntries(Object.entries(found.values).map(([part, values]) => [part, { values }])) };
}

const READS: Record<CastElement, string[]> = { character: ["look", "clothes", "age"], prop: ["look", "clothes", "age"], location: ["look", "mood", "layout"] };
interface Shared { made(result: { uri: string; type: string; title: string }, from: string, more: { reads: string[] }): Promise<unknown> }

/** The family's module that knows who a member of the cast is and says when they have changed since. */
export function loadWorld() {
  const src = "/api/family/world.js";
  if (document.querySelector(`script[src="${src}"]`)) return;
  const script = document.createElement("script");
  script.type = "module";
  script.src = src;
  document.head.append(script);
}

export function WorldPicker({ project, element, onClose }: { project: string; element: CastElement; onClose: () => void }) {
  const { lang } = useT();
  const app = useApp();
  const es = lang === "es", say = (a: string, b: string) => (es ? a : b);
  const [query, setQuery] = useState(""), [found, setFound] = useState<Found[] | null>(null), [error, setError] = useState("");
  const [chosen, setChosen] = useState<Found | null>(null), [busy, setBusy] = useState(false);
  useEffect(() => {
    const stop = new AbortController();
    const wait = setTimeout(() => {
      fetch(`${HUB}/api/world/things?type=${KIND[element]}&q=${encodeURIComponent(query)}&limit=200`, { signal: stop.signal }).then(async (r) => {
        if (!r.ok) throw new Error(r.status === 503 || r.status === 502 ? say("El Hub no responde. Ábrelo para ver lo que hay en las otras apps.", "The Hub does not answer. Open it to see what the other apps have.") : r.statusText);
        const rows = (await r.json()).things as Found[];
        setFound(rows); setError(""); setChosen((old) => rows.find((x) => x.uri === old?.uri) || rows[0] || null);
      }).catch((e) => { if (e.name !== "AbortError") { setFound([]); setChosen(null); setError(e.message); } });
    }, query ? 160 : 0);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [query, element, lang]); // eslint-disable-line react-hooks/exhaustive-deps
  const take = async () => {
    if (!chosen || busy) return;
    setBusy(true);
    try {
      const made = await api.castImport({ card: await card(chosen), source_ref: chosen.uri, project, element });
      if (!made.existing && !made.canonical_asset_id && element === "character") {
        const file = await portrait(chosen.uri);
        if (file) {
          const asset = await api.upload(project, file);
          await api.updateCharacter(made.character_id, { canonical_asset_id: asset.id });
        }
      }
      if (!made.existing) await (window as unknown as { hoardWorld?: Shared }).hoardWorld?.made({ uri: `hoard://prospero/character/${made.character_id}`, type: "character", title: made.name }, chosen.uri, { reads: READS[element] }).catch(() => undefined);
      app.toast(made.existing ? say(`${made.name} ya estaba en el reparto`, `${made.name} was already in the cast`) : say(`${made.name} está en el reparto`, `${made.name} is in the cast`), "ok");
      app.bump();
      onClose();
    } catch (e) { app.toast((e as Error).message, "bad"); setBusy(false); }
  };
  return (
    <Modal title={say("Elegir del mundo", "Choose from the world")} onClose={onClose}
      footer={<button className="btn primary" disabled={!chosen || busy} onClick={take}>{say("Añadir al reparto", "Add to the cast")}</button>}>
      <div className="stack">
        <label className="field">{say("Buscar", "Search")}<input autoFocus value={query} onChange={(e) => setQuery(e.target.value)} /></label>
        {error && <p role="alert" className="err-text">{error}</p>}
        <div className="stack" style={{ gap: 4, maxHeight: 320, overflow: "auto" }} role="listbox" aria-label={say("Personas del mundo", "People of the world")}>
          {found?.map((x) => (
            <button type="button" role="option" key={x.uri} aria-selected={chosen === x} className={`btn${chosen === x ? " primary" : " ghost"}`} style={{ justifyContent: "space-between" }} onClick={() => setChosen(x)}>
              <span className="ellipsis">{x.title}</span><span className="small">{x.project?.title || ""}</span>
            </button>
          ))}
          {found && !found.length && !error && <p className="muted">{query ? say(`Nada con «${query}»`, `Nothing with “${query}”`) : say("Las otras apps aún no tienen a nadie", "The other apps have nobody yet")}</p>}
        </div>
        {chosen?.summary && <p className="small muted">{chosen.summary}</p>}
      </div>
    </Modal>
  );
}
