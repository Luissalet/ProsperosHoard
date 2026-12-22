import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../../api.js";
import { useApp } from "../../App.jsx";
import { Bar, Field, Icon, Modal, Spinner, Toggle } from "../../components/ui.jsx";
import { useMediaLibrary, useUploadPicker } from "../../components/Media.jsx";
import { useCopilotRefresh } from "../../copilot-hooks.js";
import { useEd } from "../EditorContext.js";
import { fmtDate, fmtMs } from "../time.js";
import { Hint, PanelHead } from "./Shared.jsx";

const appOf = (uri) => {
  const id = /^hoard:\/\/([^/]+)/.exec(uri || "")?.[1] || "";
  return id.charAt(0).toUpperCase() + id.slice(1);
};
const short = (ms) => fmtMs(ms).replace(/\.(\d)\d+$/, ".$1");

// Opens the item in the app that owns it (the hub knows where it lives and starts the app when it is off).
function FamilyLink({ item, children, className = "btn btn-ghost btn-sm" }) {
  const { t, fail } = useApp();
  const [busy, setBusy] = useState(false);
  if (!item?.uri) return null;
  const open = async () => {
    setBusy(true);
    try {
      const r = await fetch("/api/family/open", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ uri: item.uri, locator: item.locator || null, start: true, mode: window.hoardGestures?.openMode?.() }) });
      const found = await r.json();
      if (!found.ok && found.url) window.open(found.url, "_blank", "noopener");
      else if (!found.ok) throw new Error(t("sh_no_open"));
      else if (!found.opened && found.url) window.hoardGestures?.arrive?.(found);      // A phone, or a computer that is not the Hub's, has no window to bring: the page goes there itself (hoardGestures.arrive).
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  return <button type="button" className={className} disabled={busy} onClick={open} title={item.uri}>{busy ? <Spinner /> : <Icon name="external" size={13} />}{children}</button>;
}

function PicturePicker({ shot, onPick, onClose }) {
  const { t } = useApp();
  const { media, refresh } = useMediaLibrary();
  const upload = useUploadPicker(refresh);
  const [path, setPath] = useState("");
  const [q, setQ] = useState("");
  const list = useMemo(() => (media || []).filter((m) => m.kind !== "audio" && !m.missing && m.name.toLowerCase().includes(q.trim().toLowerCase())), [media, q]);
  return (
    <Modal title={t("sh_replace_title", { n: shot.position })} onClose={onClose} width={680}>
      <Hint>{t("sh_replace_help")}</Hint>
      <div className="sh-row" style={{ marginBottom: 10 }}>
        <input className="field" style={{ flex: 1, minWidth: 140 }} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("search")} aria-label={t("search")} autoFocus />
        <button type="button" className="btn" onClick={upload}><Icon name="upload" size={14} />{t("upload")}</button>
      </div>
      {!media ? <Spinner /> : (
        <div className="sh-grid" data-testid="shot-pictures">
          {list.map((m) => (
            <button key={m.id} type="button" className="tile sh-pick" aria-pressed={m.id === shot.media} disabled={m.id === shot.media} onClick={() => onPick({ media: m.id })} title={m.name}>
              {m.urls?.poster ? <img src={m.urls.poster} alt="" loading="lazy" /> : <Icon name="image" size={22} />}
              <span className="ellipsis">{m.name}</span>
            </button>
          ))}
          {!list.length ? <span className="muted">{t("sh_no_pictures")}</span> : null}
        </div>
      )}
      <form className="sh-row" style={{ marginTop: 14 }} onSubmit={(e) => { e.preventDefault(); if (path.trim()) onPick({ path: path.trim() }); }}>
        <input className="field" style={{ flex: 1, minWidth: 140 }} value={path} onChange={(e) => setPath(e.target.value)} placeholder={t("sh_path")} aria-label={t("sh_path")} />
        <button type="submit" className="btn" disabled={!path.trim()}>{t("sh_use_file")}</button>
      </form>
    </Modal>
  );
}

function Shot({ shot, onChange, busy }) {
  const { t } = useApp();
  const ed = useEd();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(shot.caption);
  useEffect(() => { if (!editing) setText(shot.caption); }, [shot.caption, editing]);
  const select = () => { ed.pb.seek(shot.start_ms + 1); ed.setSelection({ ids: [shot.clip], track: null }); };
  const on = ed.selection.ids.includes(shot.clip);
  const save = async () => { if (text.trim() !== shot.caption) await onChange({ caption: text.trim() }); setEditing(false); };
  return (
    <li className={`sh-shot${on ? " on" : ""}`} data-shot={shot.key}>
      <button type="button" className="sh-thumb" onClick={select} disabled={!shot.present} aria-label={t("sh_go", { n: shot.position })}>
        {shot.thumb ? <img src={shot.thumb} alt="" loading="lazy" /> : <Icon name="image" size={20} />}
        <b>{shot.position}</b>
      </button>
      <div style={{ minWidth: 0, flex: 1 }}>
        {shot.present ? <div className="mono muted" style={{ fontSize: 11 }}>{short(shot.start_ms)} · {(shot.duration_ms / 1000).toFixed(1)} s{shot.voice ? ` · ${t(shot.voice.cut ? "sh_voice_cut" : "sh_voice")}` : ""}</div> : <span className="chip chip-warn">{t("sh_gone")}</span>}
        {editing ? (
          <form onSubmit={(e) => { e.preventDefault(); save(); }}>
            <textarea className="field" rows={2} value={text} onChange={(e) => setText(e.target.value)} aria-label={t("sh_caption")} autoFocus
              onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); setEditing(false); } if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); save(); } }} />
            <div className="sh-row"><button type="submit" className="btn btn-sm btn-primary" disabled={busy}>{t("save")}</button><button type="button" className="btn btn-sm" onClick={() => setEditing(false)}>{t("cancel")}</button></div>
          </form>
        ) : <button type="button" className="sh-caption" disabled={!shot.present} onClick={() => setEditing(true)} title={t("sh_caption_edit")}>{shot.caption || <span className="muted">{t("sh_caption_add")}</span>}</button>}
        {!editing ? (
          <div className="sh-row">
            <button type="button" className="btn btn-sm" disabled={busy || !shot.present} onClick={() => onChange("pick")}><Icon name="image" size={13} />{t("sh_replace")}</button>
            <FamilyLink item={shot.source}>{appOf(shot.source?.uri)}</FamilyLink>
            {shot.replaced_here ? <span className="chip chip-info">{t("sh_changed_here")}</span> : null}
          </div>
        ) : null}
      </div>
    </li>
  );
}

function Changes({ data }) {
  const { t } = useApp();
  if (!data.changes.length) return <p className="muted" style={{ fontSize: 12 }}>{t("ver_same")}</p>;
  return (
    <ul className="sh-diff" data-testid="version-changes">
      {data.changes.map((c) => (
        <li key={c.clip}>
          <span className="mono muted">{short(c.start_ms)}</span> <b>{c.label || c.track}</b>{": "}
          {c.change === "added" ? t("ver_added") : c.change === "removed" ? t("ver_removed") : [
            c.media && t("ver_media", { a: c.media.from, b: c.media.to }),
            c.text && t("ver_text", { a: c.text.from.replace(/\n/g, " "), b: c.text.to.replace(/\n/g, " ") }),
            c.time && t("ver_time", { a: `${short(c.time.from[0])}–${short(c.time.from[1])}`, b: `${short(c.time.to[0])}–${short(c.time.to[1])}` }),
            c.look && t("ver_look"),
          ].filter(Boolean).join(" · ")}
        </li>
      ))}
      <li className="muted">{t("ver_unchanged", { n: data.unchanged })}</li>
    </ul>
  );
}

function SendDialog({ render, target, context, onClose, onSent }) {
  const { t, fail } = useApp();
  const ed = useEd();
  const [projects, setProjects] = useState(null);
  const [project, setProject] = useState("");
  const [channel, setChannel] = useState("instagram");
  const [caption, setCaption] = useState("");
  const [title, setTitle] = useState(ed.view.name);
  const [busy, setBusy] = useState(false);
  const own = context?.project?.uri || "";
  useEffect(() => {
    let live = true;
    api.atlasProjects().then((r) => {
      if (!live) return;
      setProjects(r.projects);
      setProject(r.projects.some((p) => p.ref.uri === own) ? own : r.projects[0]?.ref.uri || "");
    }).catch((e) => { if (live) { setProjects([]); fail(e); } });
    return () => { live = false; };
  }, [own]); // eslint-disable-line react-hooks/exhaustive-deps
  const send = async () => {
    setBusy(true);
    try {
      onSent(await api.montageSend(ed.projectId, { target, render: render?.id || "", channel, caption, title, project: projects.find((p) => p.ref.uri === project)?.ref }));
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  return (
    <Modal title={t(target === "mercator" ? "send_mercator" : "send_daguerre")} onClose={onClose}
      footer={<><button type="button" className="btn" onClick={onClose}>{t("cancel")}</button><button type="button" className="btn btn-primary" disabled={busy || !project} onClick={send} data-testid="send-go">{busy ? <Spinner /> : <Icon name="external" size={14} />}{t("send_go")}</button></>}>
      <Hint>{t(target === "mercator" ? "send_mercator_help" : "send_daguerre_help")}</Hint>
      <Field label={t("send_title")}><input className="field" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
      {target === "mercator" ? <>
        <Field label={t("send_channel")}>
          <select className="field" value={channel} onChange={(e) => setChannel(e.target.value)}>
            {["instagram", "youtube", "tiktok", "x", "linkedin", "other"].map((c) => <option key={c} value={c}>{c === "other" ? t("send_other") : c}</option>)}
          </select>
        </Field>
        <Field label={t("send_caption")}><textarea className="field" rows={3} value={caption} onChange={(e) => setCaption(e.target.value)} /></Field>
      </> : null}
      <Field label={t("send_project")} help={t("send_project_help")}>
        {!projects ? <Spinner /> : <select className="field" value={project} onChange={(e) => setProject(e.target.value)} data-testid="send-project">
          {projects.map((p) => <option key={p.ref.uri} value={p.ref.uri}>{p.name}</option>)}
        </select>}
      </Field>
    </Modal>
  );
}

function Version({ v, data, shots, onOpen, onSend, busy }) {
  const { t, fail, jobs, notify } = useApp();
  const ed = useEd();
  const [diff, setDiff] = useState(null);
  const [open, setOpen] = useState(false);
  const current = data.current === v.version;
  const toggle = async () => {
    if (open) { setOpen(false); return; }
    setOpen(true);
    try {
      const older = data.versions.find((x) => x.version < v.version);
      setDiff(older ? await api.versionCompare(ed.projectId, older.version, v.version) : null);
    } catch (e) { fail(e); }
  };
  const render = async () => {
    try { await api.render(ed.projectId, { preset: "final", version: v.version, subtitles: shots }); jobs.poke(); notify(t("ver_exporting", { n: v.version })); } catch (e) { fail(e); }
  };
  const sent = data.sends.filter((s) => s.version === v.version);
  return (
    <li className={`sh-version${current ? " on" : ""}`} data-version={v.version}>
      <div className="sh-row" style={{ justifyContent: "space-between" }}>
        <b>{t("ver_n", { n: v.version })}</b>
        {current ? <span className="chip chip-ok">{t("ver_current")}</span> : null}
        <span className="muted" style={{ fontSize: 11 }}>{fmtDate(v.created_ts)}</span>
      </div>
      <div style={{ fontSize: 12, overflowWrap: "anywhere" }}>{v.label} <span className="mono muted">{short(v.duration_ms)}</span></div>
      <div className="sh-row">
        {!current ? <button type="button" className="btn btn-sm" disabled={busy} onClick={() => onOpen(v.version)}>{t("ver_open")}</button> : null}
        <button type="button" className="btn btn-sm" onClick={render}><Icon name="download" size={13} />{t("export")}</button>
        {v.version > 1 ? <button type="button" className="btn btn-sm btn-ghost" aria-expanded={open} onClick={toggle}>{t("ver_changes")}</button> : null}
      </div>
      {open ? (diff ? <Changes data={diff} /> : <Spinner />) : null}
      {v.renders.map((r) => (
        <div key={r.id} className="sh-render" data-render={r.id}>
          <Icon name="film" size={14} />
          <a className="ellipsis" style={{ flex: 1, minWidth: 0 }} href={`#/render/${encodeURIComponent(r.id)}`} title={r.path}>{r.path.split(/[\\/]/).pop()}</a>
          {r.exists ? <button type="button" className="btn btn-sm btn-ghost" onClick={() => onSend(r, "mercator")}>Mercator</button> : <span className="chip chip-warn">{t("export_gone")}</span>}
        </div>
      ))}
      {sent.map((s) => (
        <div key={s.request_id} className="sh-render">
          <span className={`chip ${s.receipt.status === "done" ? "chip-ok" : s.receipt.status === "failed" ? "chip-err" : "chip-info"}`}>{t(`send_${s.receipt.status}`)}</span>
          {s.receipt.result ? <FamilyLink item={s.receipt.result}>{appOf(s.receipt.result.uri)}</FamilyLink> : <span className="muted">{s.target}{s.receipt.code ? ` · ${s.receipt.code}` : ""}</span>}
        </div>
      ))}
    </li>
  );
}

// The shots of a production (from a board of another app) and the numbered versions of any project, with what was exported from each.
export default function ShotsPanel() {
  const { t, fail, notify, jobs } = useApp();
  const ed = useEd();
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [picking, setPicking] = useState(null);
  const [sending, setSending] = useState(null);
  const [voices, setVoices] = useState(null);
  const [voice, setVoice] = useState("");
  const [fit, setFit] = useState(true);
  const [voiceOpen, setVoiceOpen] = useState(false);
  const landed = useRef(false);

  const load = useCallback(async () => { try { setData(await api.montage(ed.projectId)); } catch (e) { fail(e); } }, [ed.projectId, fail]);
  useEffect(() => { load(); }, [load, ed.view.rev]);
  useCopilotRefresh(load);
  useEffect(() => jobs.onDone((job) => { if (["render", "copy_cut", "montage_narrate", "family_delivery"].includes(job.kind)) load(); }), [jobs, load]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (voiceOpen && !voices) api.voices().then(setVoices).catch(() => setVoices({ available: false, voices: [] })); }, [voiceOpen, voices]);

  // arriving from a link to one shot or one version
  useEffect(() => {
    if (!data || landed.current) return;
    landed.current = true;
    const want = new URLSearchParams(window.location.hash.split("?")[1] || "");
    const shot = data.shots.find((s) => s.key === want.get("shot"));
    if (shot?.present) { ed.pb.seek(shot.start_ms + 1); ed.setSelection({ ids: [shot.clip], track: null }); }
    const at = shot ? `[data-shot="${CSS.escape(shot.key)}"]` : want.get("version") ? `[data-version="${CSS.escape(want.get("version"))}"]` : "";
    if (at) requestAnimationFrame(() => document.querySelector(at)?.scrollIntoView({ block: "center" }));
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps

  const change = async (shot, what) => {
    if (what === "pick") { setPicking(shot); return; }
    setPicking(null);
    setBusy(true);
    try {
      const res = await api.montageShot(ed.projectId, { shot: shot.key, ...what });
      if (res.unchanged) return;
      await ed.reload();
      notify(t("sh_replaced", { n: shot.position, v: res.version }), "ok");
    } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const openVersion = async (n) => {
    setBusy(true);
    try { await api.versionOpen(ed.projectId, n); await ed.reload(); notify(t("ver_opened", { n }), "ok"); } catch (e) { fail(e); } finally { setBusy(false); }
  };
  const save = async () => { try { await api.versionSave(ed.projectId, ""); await load(); } catch (e) { fail(e); } };
  const narrate = async () => { try { await api.montageNarrate(ed.projectId, { voice, fit }); jobs.poke(); } catch (e) { fail(e); } };
  const talking = jobs.active.find((j) => j.kind === "montage_narrate" && j.project_id === ed.projectId);

  return (
    <div className="ed-panel" data-testid="shots-panel">
      <PanelHead title={t("tab_shots")}>
        {data?.context?.origin ? <FamilyLink item={data.context.origin}>{appOf(data.context.origin.uri)}</FamilyLink> : null}
      </PanelHead>
      <div className="ed-panel-body">
        {!data ? <Spinner /> : <>
          {data.received ? <>
            <ol className="sh-list">{data.shots.map((s) => <Shot key={s.key} shot={s} busy={busy} onChange={(w) => change(s, w)} />)}</ol>
            <div className="sh-voice">
              <button type="button" className="btn btn-sm" aria-expanded={voiceOpen} onClick={() => setVoiceOpen((v) => !v)}><Icon name="waveform" size={13} />{t("nar_title")}</button>
              {voiceOpen ? <div style={{ marginTop: 8 }}>
                <Hint>{t("nar_help")}</Hint>
                {voices?.voices?.length ? <Field label={t("nar_voice")}><select className="field" value={voice} onChange={(e) => setVoice(e.target.value)}><option value="">{t("nar_default")}</option>{voices.voices.map((v) => <option key={v.id} value={v.id}>{v.name}</option>)}</select></Field> : null}
                <Toggle checked={fit} onChange={setFit} label={t("nar_fit")} />
                {talking ? <Bar value={talking.progress} /> : <button type="button" className="btn btn-primary btn-sm" style={{ marginTop: 8 }} onClick={narrate}>{t("nar_go")}</button>}
                {voices && !voices.available ? <div className="muted" style={{ fontSize: 11.5, marginTop: 6 }}>{t("nar_off")}</div> : null}
              </div> : null}
            </div>
          </> : <Hint>{t("sh_none")}</Hint>}
          <div className="sh-row" style={{ justifyContent: "space-between", margin: "16px 0 8px" }}>
            <h4 style={{ fontSize: 13 }}>{t("ver_title")}</h4>
            {data.changed ? <button type="button" className="btn btn-sm" onClick={save}>{t("ver_save")}</button> : null}
          </div>
          {data.changed && data.versions.length ? <Hint>{t("ver_changed")}</Hint> : null}
          {!data.versions.length ? <Hint>{t("ver_none")}</Hint> : null}
          <ol className="sh-list" data-testid="versions">{data.versions.map((v) => <Version key={v.version} v={v} data={data} shots={data.received} busy={busy} onOpen={openVersion} onSend={(render, target) => setSending({ render, target })} />)}</ol>
          {ed.duration > 0 ? <button type="button" className="btn btn-sm" onClick={() => setSending({ target: "daguerre" })}><Icon name="image" size={13} />{t("send_daguerre")}</button> : null}
        </>}
      </div>
      {picking ? <PicturePicker shot={picking} onClose={() => setPicking(null)} onPick={(what) => change(picking, what)} /> : null}
      {sending ? <SendDialog {...sending} context={data?.context} onClose={() => setSending(null)} onSent={(r) => { setSending(null); load(); if (r.status === "failed") notify(t("send_failed_why", { code: r.code }), "error"); else notify(t("send_sent"), "ok"); }} /> : null}
    </div>
  );
}
