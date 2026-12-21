import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useApp } from "../App.jsx";
import { Icon } from "../components/ui.jsx";
import { useEd } from "./EditorContext.js";
import { fmtMs } from "./time.js";
import "./review.css";

// What an agent proposes for this montage, in its place: takes that go in or out, cuts, titles. Nothing of it is in the
// montage until it is kept. The decisions go through the family's common proposals; this file only knows how to draw them.

const WAITING = new Set(["pending", "stale"]);
const LETTERS = new Set(["j", "k", "a", "x", "z"]);
const typing = (el) => !!el?.closest?.("input,textarea,select,[contenteditable]:not([contenteditable='false'])");

const TEXT = {
  es: {
    by: (a) => `Propuesta de ${a}`, someone: "un agente", left: (n) => (n === 1 ? "queda 1 cambio" : `quedan ${n} cambios`), done: "Todo decidido",
    now: "Como está", then: "Con los cambios", keepAll: "Conservar todo", discardAll: "Descartar todo", keep: "Conservar", discard: "Descartar", undo: "Deshacer",
    prev: "Cambio anterior", next: "Cambio siguiente", close: "Cerrar", only: "Solo este", all: (n) => `Los ${n} juntos`,
    does: { insert: "Entra", delete: "Sale", cut: "Corte", extend: "Más largo", take: "Otra toma", text: "Texto", move: "Cambia de sitio", set: "Ajuste" },
    stale: "Ya no encaja: lo cambiaste después", runs: "Se hará al conservarlo", offline: "No responde. No se ha cambiado nada.", locked: "Decide los cambios o vuelve a «Como está» para editar",
    more: "Sigue añadiendo cambios", what: "Cambios del agente",
  },
  en: {
    by: (a) => `Proposed by ${a}`, someone: "an agent", left: (n) => (n === 1 ? "1 change left" : `${n} changes left`), done: "All decided",
    now: "As it is", then: "With the changes", keepAll: "Keep all", discardAll: "Discard all", keep: "Keep", discard: "Discard", undo: "Undo",
    prev: "Previous change", next: "Next change", close: "Close", only: "Only this one", all: (n) => `All ${n} together`,
    does: { insert: "Goes in", delete: "Goes out", cut: "Cut", extend: "Longer", take: "Another take", text: "Text", move: "Moves", set: "Setting" },
    stale: "It no longer fits: you changed it afterwards", runs: "Runs when you keep it", offline: "No answer. Nothing was changed.", locked: "Decide the changes or go back to “As it is” to edit",
    more: "Still adding changes", what: "Changes from the agent",
  },
};

const cap = (s) => (s ? s[0].toUpperCase() + s.slice(1) : s);

/** The waiting changes of a montage, where each falls, and the montage as it would be with all of them. */
export function useReview(projectId, rev, reload) {
  const [store, setStore] = useState(null);
  const [, repaint] = useState(0);
  const [data, setData] = useState(null);
  const [on, setOn] = useState(false);
  const [wide, setWide] = useState(true);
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

  const waiting = useMemo(() => (store ? store.changes.filter((c) => WAITING.has(c.status)) : []), [store, store?.seen]); // eslint-disable-line react-hooks/exhaustive-deps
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
  // One cut, or one shot with its words, is a change in every track it goes through: decided together unless asked otherwise.
  const groupOf = useCallback((id) => {
    const own = byId.get(id);
    if (!own?.reason) return [id];
    const spans = (m) => m.spans || [[m.start, m.end]];
    const meet = (a, b) => spans(a).some(([s, e]) => spans(b).some(([x, y]) => s < y && x < e));
    return (data?.marks || []).filter((m) => m === own || (m.proposal === own.proposal && m.reason === own.reason && (m.track !== own.track || m.clip === own.clip) && meet(m, own))).map((m) => m.change);
  }, [byId, data]);

  const current = store?.current && waiting.some((c) => c.id === store.current) ? store.current : "";
  const decide = useCallback(async (verb, ids) => {
    const rest = store.changes.filter((c) => c.status === "pending" && !ids.includes(c.id));
    await store.decide({ [verb]: ids });
    const next = rest.find((c) => store.changes.some((x) => x.id === c.id && x.status === "pending"));
    if (next) store.select(next.id); else store.select("");
  }, [store]);

  // J, K, A, X and Z belong to the review only while a change is chosen; otherwise they keep their meaning in the montage.
  useEffect(() => {
    const onKey = (e) => {
      const k = e.key.toLowerCase();
      if (!LETTERS.has(k) || e.ctrlKey || e.metaKey || e.altKey || typing(e.target)) return;
      if (!current) { e.preventDefault(); return; }       // the common script leaves keys that are already taken
      e.preventDefault();
      e.stopImmediatePropagation();
      if (k === "j") store.step(1); else if (k === "k") store.step(-1); else if (k === "z") store.undo();
      else decide(k === "a" ? "keep" : "discard", wide ? groupOf(current) : [current]);
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [current, store, decide, groupOf, wide]);

  return {
    store, waiting, current, decide, groupOf, wide, setWide, byId,
    data: key ? data : null, on: on && !!data && !!key, setOn,
    marks: key && data ? data.marks : [], shown: !!store && store.proposals.some((p) => p.changes.length && (p.status === "open" || p.status === "ready" || p.fresh)),
  };
}

/** The marks of one track, over its clips as they are now. */
export function ReviewLane({ track, ppm, h }) {
  const { review, view, pb } = useEd();
  const marks = review.marks.filter((m) => m.track === track.id);
  if (!marks.length || review.on) return null;
  const pick = (m) => (e) => { e.stopPropagation(); review.store.select(m.change); pb.seek(Math.max(0, (m.spans?.[0]?.[0] ?? m.start) - 1000)); };
  const props = (m, kind) => ({
    className: `rv rv-${kind}`, "data-change": m.change, "aria-current": review.current === m.change || (review.wide && review.groupOf(review.current).includes(m.change)),
    onPointerDown: (e) => e.stopPropagation(), onClick: pick(m), type: "button", title: m.reason || m.label,
  });
  return marks.flatMap((m) => {
    if (m.does === "insert") {
      const media = review.data.media[m.media] || view.media[m.media];
      const poster = media?.urls?.poster;
      const w = Math.max(18, (m.end - m.start) * ppm);
      return [<button key={m.change} {...props(m, "in")} style={{ left: m.start * ppm, width: w, top: h * 0.42, backgroundImage: poster ? `url(${poster})` : undefined }}>
        <span>{m.text || (m.label || "").replace(/^«(.*)».*$/, "$1") || media?.name}</span>
      </button>];
    }
    if (m.does === "cut") return m.spans.map(([a, b], i) => <button key={`${m.change}${i}`} {...props(m, "out")} aria-label={m.label} style={{ left: a * ppm, width: Math.max(6, (b - a) * ppm) }} />);
    if (m.does === "delete") return [<button key={m.change} {...props(m, "out")} aria-label={m.label} style={{ left: m.start * ppm, width: Math.max(6, (m.end - m.start) * ppm) }} />];
    if (m.does === "extend") return [<button key={m.change} {...props(m, "in")} aria-label={m.label} style={{ left: m.end * ppm, width: Math.max(8, m.ms * ppm), top: h * 0.42 }} />];
    const box = { left: m.start * ppm, width: Math.max(10, (m.end - m.start) * ppm) };
    if (m.does === "text") return [<button key={m.change} {...props(m, "text")} style={box}><del>{m.before}</del> <ins>{m.after}</ins></button>];
    const take = m.does === "take" ? review.data.media[m.media] || view.media[m.media] : null;
    return [<button key={m.change} {...props(m, "set")} aria-label={m.label} style={box}>
      {take ? <span className="rv-take" style={{ backgroundImage: take.urls?.poster ? `url(${take.urls.poster})` : undefined }}>{take.name}</span>
        : m.does === "set" && typeof m.after === "number" && ["length", "fade_in", "fade_out"].includes(m.field) ? <span className="rv-tag">{fmtMs(m.after)}</span> : null}
    </button>];
  });
}

/** The clips that change, when the montage is shown with the changes in it. */
export function useChanged(review) {
  return useMemo(() => {
    const out = new Map();
    if (review.on) for (const m of review.marks) out.set(m.clip, m);
    return out;
  }, [review.on, review.marks]);
}

function value(m, lang) {
  if (!m) return null;
  if (m.does === "text") return <p><del>{m.before}</del> <ins>{m.after}</ins></p>;
  const s = (ms) => `${(Math.abs(ms) / 1000).toLocaleString(lang, { maximumFractionDigits: 1 })} s`;
  if (m.does === "cut" || m.does === "extend") return <p>{m.ms < 0 ? "−" : "+"}{s(m.ms)}</p>;
  if (m.does === "insert" || m.does === "delete") return <p>{s(m.end - m.start)}</p>;
  if (["string", "number"].includes(typeof m.before) && ["string", "number"].includes(typeof m.after)) {
    const time = /length|fade|gap/.test(m.field || "");
    return <p><del>{time ? s(m.before) : m.before}</del> <ins>{time ? s(m.after) : m.after}</ins></p>;
  }
  return null;
}

/** The chosen change, beside its place. */
function Note({ review, t }) {
  const { lang } = useApp();
  const box = useRef(null);
  const change = review.waiting.find((c) => c.id === review.current);
  const mark = review.byId.get(review.current);
  const group = review.groupOf(review.current);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return undefined;
    let raf = 0;
    const place = () => {
      const at = document.querySelector(`.rv[data-change="${CSS.escape(review.current)}"]`) || document.querySelector(".rv-changed[data-current]") || document.querySelector(".rv-bar");
      const lane = document.querySelector(".tl-scroll")?.getBoundingClientRect();
      if (at) {
        const r = at.getBoundingClientRect();
        const w = el.offsetWidth;
        const x = Math.max(8, Math.min(Math.max(r.left, (lane?.left ?? 0) + 8), innerWidth - w - 8));
        const top = Math.min(r.top, lane && !at.classList.contains("rv-bar") ? Math.max(lane.top, r.top) : r.top);
        el.style.left = `${x}px`;
        el.style.top = `${Math.max(56, top - el.offsetHeight - 8)}px`;
      }
      raf = requestAnimationFrame(place);
    };
    place();
    return () => cancelAnimationFrame(raf);
  }, [review.current, review.on]);
  if (!change) return null;
  const ids = review.wide ? group : [change.id];
  const name = mark?.before?.label || mark?.before?.text;
  return createPortal(
    <div className="rv-note" ref={box} role="dialog" aria-label={t.what}>
      <header>
        <b>{mark?.does ? t.does[mark.does] : change.op === "call" ? t.runs : t.does.set}</b>
        <span>{mark?.does === "delete" && name ? name : (change.label || "").replace(/^«(.*)».*$/, "$1")}</span>
        <button type="button" className="h-btn h-btn-0 h-btn-i" aria-label={t.close} onClick={() => review.store.select("")}><Icon name="x" size={14} /></button>
      </header>
      {value(mark, lang)}
      {change.reason ? <p className="rv-why">{change.reason}</p> : null}
      {change.status === "stale" ? <p className="rv-why">{t.stale}</p> : null}
      <footer>
        {change.status === "pending" ? <button type="button" className="h-btn" disabled={review.store.busy} onClick={() => review.decide("keep", ids)}>{t.keep}<kbd className="h-tecl">A</kbd></button> : null}
        <button type="button" className="h-btn h-btn-0" disabled={review.store.busy} onClick={() => review.decide("discard", ids)}>{t.discard}<kbd className="h-tecl">X</kbd></button>
        {group.length > 1 ? <button type="button" className="h-btn h-btn-0" aria-pressed={!review.wide} onClick={() => review.setWide((v) => !v)}>{review.wide ? t.all(group.length) : t.only}</button> : null}
      </footer>
    </div>, document.body);
}

/** What this montage was made from, when that has changed since. */
export function SourceBar() {
  const { lang, notify } = useApp();
  const { review, projectId } = useEd();
  const es = lang === "es";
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
      if (made.changes) await review.store?.refresh(); else notify(es ? "El vídeo ya está al día" : "The video is up to date", "ok");
      await ask();
    } catch (e) { notify(e.message, "error"); }
    setBusy(false);
  };
  return (
    <div className="rv-bar" role="status">
      <span className="rv-ask"><b>{source.title}</b> <span>{es ? `ha cambiado en ${source.app_name} desde que se hizo el vídeo` : `has changed in ${source.app_name} since the video was made`}</span></span>
      <button type="button" className="h-btn h-btn-0" onClick={() => window.hoardGestures?.openThing?.({ uri: source.uri, title: source.title })}>{es ? "Abrirlo" : "Open it"}</button>
      <button type="button" className="h-btn" disabled={busy} onClick={update}>{busy ? (es ? "Comparando" : "Comparing") : (es ? "Ver qué cambia" : "See what changes")}</button>
    </div>
  );
}

/** Who asks for what, how many are left, and the montage as it is or with the changes. */
export function ReviewBar() {
  const { lang } = useApp();
  const { review } = useEd();
  const t = TEXT[lang === "es" ? "es" : "en"];
  if (!review.shown) return null;
  const { store, waiting, data } = review;
  const p = store.proposals.find((x) => x.changes.some((c) => WAITING.has(c.status))) || store.proposals.at(-1);
  const pending = waiting.filter((c) => c.status === "pending").map((c) => c.id);
  const secs = (ms) => `${(ms / 1000).toLocaleString(lang, { maximumFractionDigits: 1 })} s`;
  return (
    <div className="rv-bar" role="group" aria-label={t.what}>
      <span className="rv-ask"><b>{t.by(p.agent ? cap(p.agent) : t.someone)}</b> <span title={p.request}>{p.summary || p.request}</span></span>
      {store.error ? <span role="alert" className="rv-err">{store.error === "offline" ? t.offline : store.error}</span> : null}
      {data && data.was_ms !== data.duration_ms ? <span className="num rv-len">{secs(data.was_ms)} → {secs(data.duration_ms)}</span> : null}
      <span role="status" className="rv-left">{waiting.length ? t.left(waiting.length) : t.done}{p.status === "open" ? `. ${t.more}` : ""}</span>
      {waiting.length ? <>
        <button type="button" className="h-btn h-btn-0 h-btn-i" title={`${t.prev} (K)`} aria-label={t.prev} onClick={() => store.step(-1)}><Icon name="back" size={15} /></button>
        <button type="button" className="h-btn h-btn-0 h-btn-i" title={`${t.next} (J)`} aria-label={t.next} onClick={() => store.step(1)}><Icon name="back" size={15} style={{ transform: "scaleX(-1)" }} /></button>
        <span className="h-seg">
          <button type="button" aria-pressed={!review.on} onClick={() => review.setOn(false)}>{t.now}</button>
          <button type="button" aria-pressed={review.on} disabled={!data} onClick={() => review.setOn(true)}>{t.then}</button>
        </span>
        <button type="button" className="h-btn h-btn-0" disabled={store.busy} onClick={() => store.decide({ discard: waiting.map((c) => c.id) })}>{t.discardAll}</button>
        <button type="button" className="h-btn" disabled={store.busy || !pending.length} onClick={() => store.decide({ keep: pending })}>{t.keepAll}</button>
      </> : null}
      {p.counts.kept + p.counts.discarded ? <button type="button" className="h-btn h-btn-0" disabled={store.busy} onClick={() => store.undo()}>{t.undo}</button> : null}
      {review.current ? <Note review={review} t={t} /> : null}
    </div>
  );
}

export const reviewText = (lang) => TEXT[lang === "es" ? "es" : "en"];

/** The project as the page has to draw it: the saved one, or the one with the changes (which is only looked at). */
export function reviewed(proj, review, refuse) {
  if (!review.on) return proj;
  const media = { ...review.data.media, ...proj.view.media };
  const no = async () => { refuse(); return null; };
  return { ...proj, doc: review.data.doc, view: { ...proj.view, media }, edit: no, commitClipProps: refuse, runCommand: no, undo: no, redo: no };
}

