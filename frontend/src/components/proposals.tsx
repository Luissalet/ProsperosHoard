/** What an agent proposes for a production, shown on its own lines: the words that change, the shots that come and go, the other take. */
import { createElement, useEffect, useState, type ReactNode } from "react";
import { useT } from "../i18n";
import "./proposals.css";

export interface Change {
  id: string; n: number; path: string; op: "set" | "insert" | "delete" | "call"; status: string; label?: string; reason?: string;
  before?: any; after?: any; position?: { after?: string | null }; stale_reason?: string;
}
interface Proposal { id: string; status: string; agent?: string; request?: string; summary?: string; fresh?: boolean; changes: Change[]; counts: Record<string, number> }
interface Store {
  proposals: Proposal[]; changes: Change[]; current: string; error: string; busy: boolean;
  subscribe(fn: () => void): () => void; select(id: string): void; step(by: number): void; undo(id?: string): Promise<unknown>;
  decide(what: { keep?: string[]; discard?: string[] }): Promise<unknown>;
}

const waits = (c: Change) => c.status === "pending" || c.status === "stale";
export const productionUri = (slug: string) => `hoard://prospero/production/${encodeURIComponent(slug)}`;

export function useProposals(uri: string, onApplied: () => void) {
  const [store, setStore] = useState<Store | null>(null);
  const [, repaint] = useState(0);
  useEffect(() => {
    let off: (() => void) | undefined;
    let live = true;
    const src = "/api/family/proposals.js";
    import(/* @vite-ignore */ src).then((m) => {
      if (!live) return;
      const found = m.default.store(uri) as Store;
      setStore(found);
      off = found.subscribe(() => repaint((n) => n + 1));
    }).catch(() => undefined);
    const applied = (e: Event) => { if ((e as CustomEvent).detail?.uri === uri) onApplied(); };
    document.addEventListener("hoard-proposal-applied", applied);
    return () => { live = false; off?.(); document.removeEventListener("hoard-proposal-applied", applied); };
  }, [uri]); // eslint-disable-line react-hooks/exhaustive-deps
  const changes = (store?.changes ?? []).filter(waits);
  return {
    store, changes,
    of: (path: string) => changes.find((c) => c.path === path && c.op !== "insert"),
    /** New lines that go right behind one (or first, with null). */
    behind: (id: string | null) => changes.filter((c) => c.op === "insert" && c.path.startsWith("lines/") && (c.position?.after ?? null) === id),
  };
}
export type Proposals = ReturnType<typeof useProposals>;

export function Decide({ p, change }: { p: Proposals; change: Change }) {
  const { lang } = useT();
  const es = lang === "es";
  return (
    <span className="pp-acts">
      {change.status === "pending" && <button type="button" className="btn sm" disabled={p.store?.busy} onClick={(e) => { e.stopPropagation(); p.store?.decide({ keep: [change.id] }); }}>{es ? "Conservar" : "Keep"}</button>}
      <button type="button" className="btn sm ghost" disabled={p.store?.busy} onClick={(e) => { e.stopPropagation(); p.store?.decide({ discard: [change.id] }); }}>{es ? "Descartar" : "Discard"}</button>
    </span>
  );
}

/** A text of the production with the proposed words in it. */
export function Proposed({ p, uri, path, text }: { p: Proposals; uri: string; path: string; text: string }) {
  if (!p.changes.some((c) => c.path === path)) return <>{text}</>;
  return createElement("hoard-proposal-text", { uri, path, text });
}

function shown(value: any, path: string): ReactNode {
  if (value === null || value === undefined || value === "") return null;
  if (path.endsWith("/take") && typeof value === "string") return <img className="pp-take" src={`/generation/api/assets/${encodeURIComponent(value)}/thumb`} alt="" />;
  if (Array.isArray(value)) return value.join(", ");
  if (typeof value === "object") return [value.text, value.visual || value.prompt].filter(Boolean).join(". ");
  return String(value);
}

export function BeforeAfter({ change, name = (v) => v }: { change: Change; name?: (value: any) => any }) {
  const { lang } = useT();
  if (change.op === "call") return <span className="muted">{lang === "es" ? "Se hará al conservarlo" : "Runs when you keep it"}</span>;
  if (change.path.endsWith("/@after")) return <span className="muted">{lang === "es" ? "Cambia de sitio" : "Moves"}</span>;
  const before = change.op === "insert" ? null : shown(name(change.before), change.path);
  const after = change.op === "delete" ? null : shown(name(change.after), change.path);
  return <span className="pp-diff">{before && <del>{before}</del>}{after && <ins>{after}</ins>}</span>;
}

/** Who proposes what, how many are left, and the changes the page has no line of its own for. */
export function ProposalStrip({ p, inPlace }: { p: Proposals; inPlace: (c: Change) => boolean }) {
  const { lang } = useT();
  const es = lang === "es";
  const { store, changes } = p;
  const open = store?.proposals.filter((x) => x.changes.length && (x.status === "open" || x.status === "ready" || x.fresh)) ?? [];
  if (!store || !open.length) return null;
  const now = open.find((x) => x.changes.some(waits)) ?? open[open.length - 1];
  const who = now.agent ? now.agent[0].toUpperCase() + now.agent.slice(1) : es ? "un agente" : "an agent";
  const pending = changes.filter((c) => c.status === "pending").map((c) => c.id);
  const rest = changes.filter((c) => !inPlace(c));
  return (
    <section className="card pp" aria-label={es ? "Cambios del agente" : "Changes from the agent"}>
      <header>
        <span className="pp-ask"><b>{es ? `Propuesta de ${who}` : `Proposed by ${who}`}</b> <span title={now.request}>{now.summary || now.request}</span></span>
        <span role="status" className="pp-left">{changes.length ? (es ? (changes.length === 1 ? "queda 1 cambio" : `quedan ${changes.length} cambios`) : `${changes.length} left`) : (es ? "Todo decidido" : "All decided")}</span>
        {changes.length > 1 && <button type="button" className="btn sm ghost" disabled={store.busy} onClick={() => store.decide({ discard: changes.map((c) => c.id) })}>{es ? "Descartar todo" : "Discard all"}</button>}
        {pending.length > 1 && <button type="button" className="btn sm" disabled={store.busy} onClick={() => store.decide({ keep: pending })}>{es ? "Conservar todo" : "Keep all"}</button>}
        {now.counts.kept + now.counts.discarded > 0 && <button type="button" className="btn sm ghost" disabled={store.busy} onClick={() => store.undo()}>{es ? "Deshacer" : "Undo"}</button>}
      </header>
      {store.error && <p role="alert" className="pp-err">{store.error === "offline" ? (es ? "No responde. No se ha cambiado nada." : "No answer. Nothing was changed.") : store.error}</p>}
      {rest.length > 0 && <ul>
        {rest.map((c) => (
          <li key={c.id} aria-current={store.current === c.id} onClick={() => store.select(c.id)}>
            <b>{c.label || c.path}</b><BeforeAfter change={c} />{c.reason && <span className="muted">{c.reason}</span>}
            {c.status === "stale" && <span className="muted">{es ? "Ya no encaja: lo cambiaste después" : "It no longer fits: you changed it afterwards"}</span>}<Decide p={p} change={c} />
          </li>
        ))}
      </ul>}
    </section>
  );
}
