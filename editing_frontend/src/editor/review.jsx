import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useApp } from "../App.jsx";
import { useEd } from "./EditorContext.js";

// What an agent, or the thing this video was made from, proposes for this montage. Nothing of it is in the montage until
// it is kept. The decisions go through the family's common proposals.

const WAITING = new Set(["pending", "stale"]);

const TEXT = {
  es: {
    by: (a) => `Propuesta de ${a}`, someone: "un agente", left: (n) => (n === 1 ? "queda 1 cambio" : `quedan ${n} cambios`), done: "Todo decidido",
    now: "Como está", then: "Con los cambios", keepAll: "Conservar todo", discardAll: "Descartar todo", keep: "Conservar", discard: "Descartar", undo: "Deshacer",
    does: { insert: "Entra", delete: "Sale", cut: "Corte", extend: "Más largo", take: "Otra toma", text: "Texto", move: "Cambia de sitio", set: "Ajuste" },
    stale: "Ya no encaja: lo cambiaste después", runs: "Se hará al conservarlo", offline: "No responde. No se ha cambiado nada.", locked: "Decide los cambios o vuelve a «Como está» para editar",
    more: "Sigue añadiendo cambios", what: "Cambios del agente",
    changed: (app) => `ha cambiado en ${app} desde que se hizo el vídeo`, see: "Ver qué cambia", comparing: "Comparando", upToDate: "El vídeo ya está al día",
  },
  en: {
    by: (a) => `Proposed by ${a}`, someone: "an agent", left: (n) => (n === 1 ? "1 change left" : `${n} changes left`), done: "All decided",
    now: "As it is", then: "With the changes", keepAll: "Keep all", discardAll: "Discard all", keep: "Keep", discard: "Discard", undo: "Undo",
    does: { insert: "Goes in", delete: "Goes out", cut: "Cut", extend: "Longer", take: "Another take", text: "Text", move: "Moves", set: "Setting" },
    stale: "It no longer fits: you changed it afterwards", runs: "Runs when you keep it", offline: "No answer. Nothing was changed.", locked: "Decide the changes or go back to “As it is” to edit",
    more: "Still adding changes", what: "Changes from the agent",
    changed: (app) => `has changed in ${app} since the video was made`, see: "See what changes", comparing: "Comparing", upToDate: "The video is up to date",
  },
};

const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);
export const reviewText = (lang) => TEXT[lang === "es" ? "es" : "en"];

/** The waiting changes of a montage and the montage as it would be with all of them. */
export function useReview(projectId, rev, reload) {
  const [store, setStore] = useState(null);
  const [, repaint] = useState(0);
  const [data, setData] = useState(null);
  const [on, setOn] = useState(false);
  const uri = `hoard://prospero/production/${projectId}`;

  useEffect(() => {
    let off = null;
    let live = true;
    const src = "/api/family/proposals.js";
    import(/* @vite-ignore */ src).then((m) => {
      if (!live) return;
      const s = m.default.store(uri);
      setStore(s);
      off = s.subscribe(() => repaint((n) => n + 1));
    }).catch(() => { /* an older host without proposals: the montage opens as always */ });
    return () => { live = false; off?.(); };
  }, [uri]);

  const waiting = store ? store.changes.filter((c) => WAITING.has(c.status)) : [];
  const key = waiting.map((c) => `${c.id}${c.status}`).join();
  useEffect(() => {
    if (!key) { setData(null); setOn(false); return undefined; }
    const stop = new AbortController();
    fetch(`/api/family/montage-proposals?project=${encodeURIComponent(projectId)}`, { signal: stop.signal })
      .then((r) => (r.ok ? r.json() : null)).then((d) => d && setData(d)).catch(() => {});
    return () => stop.abort();
  }, [key, rev, projectId]);

  useEffect(() => {
    const done = (e) => { if (e.detail?.uri === uri) reload(); };
    document.addEventListener("hoard-proposal-applied", done);
    return () => document.removeEventListener("hoard-proposal-applied", done);
  }, [uri, reload]);

  const byId = useMemo(() => new Map((data?.marks || []).map((m) => [m.change, m])), [data]);
  // One shot with its words is a change in every track it goes through: decided together.
  const groups = [];
  const spans = (m) => m.spans || [[m.start, m.end]];
  const meet = (a, b) => spans(a).some(([s, e]) => spans(b).some(([x, y]) => s < y && x < e));
  for (const c of waiting) {
    const m = byId.get(c.id);
    const found = m && c.reason ? groups.find((g) => g.some((other) => {
      const o = byId.get(other.id);
      return o && o.proposal === m.proposal && o.reason === m.reason && o.track !== m.track && other.status === c.status && meet(o, m);
    })) : null;
    if (found) found.push(c); else groups.push([c]);
  }

  return {
    store, waiting, byId, groups, data: key ? data : null, on: on && !!data && !!key, setOn,
    shown: !!store && store.proposals.some((p) => p.changes.length && (p.status === "open" || p.status === "ready" || p.fresh)),
  };
}

/** The project as the page has to draw it: the saved one, or the one with the changes (which is only looked at). */
export function reviewed(proj, review, refuse) {
  if (!review.on) return proj;
  const media = { ...review.data.media, ...proj.view.media };
  const no = async () => { refuse(); return null; };
  return { ...proj, doc: review.data.doc, view: { ...proj.view, media }, edit: no, commitClipProps: refuse, runCommand: no, undo: no, redo: no };
}

function Value({ mark, lang }) {
  if (!mark) return null;
  const s = (ms) => `${(Math.abs(ms) / 1000).toLocaleString(lang, { maximumFractionDigits: 1 })} s`;
  if (mark.does === "text") return <span><del className="muted">{mark.before}</del> <ins>{mark.after}</ins></span>;
  if (mark.does === "cut" || mark.does === "extend") return <span className="num">{mark.ms < 0 ? "−" : "+"}{s(mark.ms)}</span>;
  if (mark.does === "insert" || mark.does === "delete") return <span className="num">{s(mark.end - mark.start)}</span>;
  if (["string", "number"].includes(typeof mark.before) && ["string", "number"].includes(typeof mark.after)) {
    const time = /length|fade|gap/.test(mark.field || "");
    return <span><del className="muted">{time ? s(mark.before) : mark.before}</del> <ins>{time ? s(mark.after) : mark.after}</ins></span>;
  }
  return null;
}

const BAR = { display: "flex", alignItems: "center", flexWrap: "wrap", gap: 8, padding: "6px 14px", borderBottom: "1px solid var(--line)", fontSize: 12.5, flex: "none" };

/** What this montage was made from, when that has changed since. */
export function SourceBar() {
  const { lang, notify } = useApp();
  const { review, projectId } = useEd();
  const t = reviewText(lang);
  const [source, setSource] = useState(null);
  const [busy, setBusy] = useState(false);
  const ask = useCallback(() => fetch(`/api/studio/source?project=${encodeURIComponent(projectId)}`).then((r) => (r.ok ? r.json() : null)).then((r) => setSource(r?.source || null)).catch(() => {}), [projectId]);
  useEffect(() => { ask(); window.addEventListener("focus", ask); return () => window.removeEventListener("focus", ask); }, [ask]);
  if (!source?.changed || review.waiting.length) return null;
  const update = async () => {
    setBusy(true);
    try {
      const answer = await fetch("/api/studio/video-update", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ production: projectId }) });
      const made = await answer.json();
      if (!answer.ok) throw new Error(made.error || answer.statusText);
      if (made.changes) await review.store?.refresh(); else notify(t.upToDate, "ok");
      await ask();
    } catch (e) { notify(e.message, "error"); }
    setBusy(false);
  };
  return (
    <div style={BAR} role="status" data-testid="source-bar">
      <span style={{ flex: "1 1 200px", minWidth: 0 }}><b>{source.title}</b> <span className="muted">{t.changed(source.app_name)}</span></span>
      <button type="button" className="btn btn-sm" disabled={busy} onClick={update}>{busy ? t.comparing : t.see}</button>
    </div>
  );
}

/** Who asks for what, each change with its two answers, and the montage as it is or with the changes. */
export function ReviewBar() {
  const { lang } = useApp();
  const { review, pb } = useEd();
  const t = reviewText(lang);
  if (!review.shown) return null;
  const { store, waiting, data, byId, groups } = review;
  const p = store.proposals.find((x) => x.changes.some((c) => WAITING.has(c.status))) || store.proposals.at(-1);
  const pending = waiting.filter((c) => c.status === "pending").map((c) => c.id);
  const secs = (ms) => `${(ms / 1000).toLocaleString(lang, { maximumFractionDigits: 1 })} s`;
  // With the focus on a change: A keeps it, X discards it, J and K go to the next and the one before, Z undoes. The
  // montage's own keys never see these.
  const onKey = (e, i, ids, keepable) => {
    const k = e.key.toLowerCase();
    if (!["a", "x", "j", "k", "z"].includes(k) || e.ctrlKey || e.metaKey || e.altKey) return;
    e.preventDefault();
    e.stopPropagation();
    const list = e.currentTarget.closest("ul");
    const focus = (n) => requestAnimationFrame(() => { const rows = list?.querySelectorAll("li[data-change]"); rows?.[Math.max(0, Math.min(rows.length - 1, n))]?.focus(); });
    if (k === "j" || k === "k") focus(i + (k === "j" ? 1 : -1));
    else if (store.busy) return;
    else if (k === "z") { if (p.counts.kept + p.counts.discarded) store.undo(); }
    else if (k === "x") store.decide({ discard: ids }).then(() => focus(i));
    else if (keepable) store.decide({ keep: ids }).then(() => focus(i));
  };
  return (
    <section aria-label={t.what} data-testid="review" style={{ flex: "none" }}>
      <div style={BAR}>
        <span style={{ flex: "1 1 220px", minWidth: 0 }}><b>{t.by(p.agent ? cap(p.agent) : t.someone)}</b> <span className="muted" title={p.request}>{p.summary || p.request}</span></span>
        {store.error ? <span role="alert" className="chip chip-err">{store.error === "offline" ? t.offline : store.error}</span> : null}
        {data && data.was_ms !== data.duration_ms ? <span className="num muted">{secs(data.was_ms)} → {secs(data.duration_ms)}</span> : null}
        <span role="status" className="chip chip-info">{waiting.length ? t.left(waiting.length) : t.done}{p.status === "open" ? `. ${t.more}` : ""}</span>
        {waiting.length ? <>
          <span className="seg">
            <button type="button" aria-pressed={!review.on} onClick={() => review.setOn(false)}>{t.now}</button>
            <button type="button" aria-pressed={review.on} disabled={!data} onClick={() => review.setOn(true)}>{t.then}</button>
          </span>
          <button type="button" className="btn btn-sm btn-ghost" disabled={store.busy} onClick={() => store.decide({ discard: waiting.map((c) => c.id) })}>{t.discardAll}</button>
          <button type="button" className="btn btn-sm btn-primary" disabled={store.busy || !pending.length} onClick={() => store.decide({ keep: pending })}>{t.keepAll}</button>
        </> : null}
        {p.counts.kept + p.counts.discarded ? <button type="button" className="btn btn-sm" disabled={store.busy} onClick={() => store.undo()}>{t.undo}</button> : null}
      </div>
      {waiting.length ? <ul style={{ listStyle: "none", margin: 0, padding: 0, maxHeight: 120, overflow: "auto", borderBottom: "1px solid var(--line)" }}>
        {groups.map((group, i) => {
          const c = group[0], ids = group.map((x) => x.id);
          const mark = byId.get(c.id);
          const at = mark && (mark.spans?.[0]?.[0] ?? mark.start);
          return (
            <li key={c.id} data-change={c.id} tabIndex={0} aria-keyshortcuts="A X J K Z" onKeyDown={(e) => onKey(e, i, ids, c.status === "pending")} style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: 8, padding: "4px 14px", fontSize: 12.5 }}>
              <span className="chip">{mark?.does ? t.does[mark.does] : c.op === "call" ? t.runs : t.does[c.op] || t.does.set}</span>
              <button type="button" className="btn btn-sm btn-ghost ellipsis" style={{ maxWidth: 320 }} title={c.reason || c.label} onClick={() => at != null && pb.seek(Math.max(0, at))}>{(c.label || c.path).replace(/^«(.*)»$/, "$1")}</button>
              <Value mark={mark} lang={lang} />
              <span className="muted" style={{ flex: "1 1 80px", minWidth: 0 }}>{c.status === "stale" ? t.stale : c.reason}</span>
              {c.status === "pending" ? <button type="button" className="btn btn-sm" disabled={store.busy} onClick={() => store.decide({ keep: ids })}>{t.keep}</button> : null}
              <button type="button" className="btn btn-sm btn-ghost" disabled={store.busy} onClick={() => store.decide({ discard: ids })}>{t.discard}</button>
            </li>
          );
        })}
      </ul> : null}
    </section>
  );
}
