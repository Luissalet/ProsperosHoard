import React, { useCallback, useEffect, useState } from "react";
import DeliveryTour from "../components/DeliveryTour.jsx";
import { api } from "../api.js";
import { go, useApp, videos } from "../App.jsx";
import { ConfirmButton, Field, Icon, Modal, Spinner } from "../components/ui.jsx";
import VideoCompress from "../components/VideoCompress.jsx";
import ImportDialog from "../components/ImportDialog.jsx";
import TimelineImportDialog from "../components/TimelineImportDialog.jsx";
import CompositionsSection from "../components/CompositionsSection.jsx";
import { DropUpload, MediaThumb, useMediaLibrary, useUploadPicker } from "../components/Media.jsx";
import { SaveTemplateDialog, TemplatesSection } from "../components/Templates.jsx";
import { fmtBytes, fmtDate, fmtMs } from "../editor/time.js";
import { useCopilotForm, useCopilotRefresh } from "../copilot-hooks.js";

const NEW_PROJECT_DEFAULTS = { name: "", preset: "youtube", media: [] };
const PRESET_ORDER = ["youtube", "reels", "square", "portrait_4_5", "youtube_60", "hd720", "cinema", "youtube_4k", "shorts", "tiktok"];

export function PresetShape({ w, h }) {
  const max = 30;
  const k = max / Math.max(w, h);
  return <span style={{ display: "inline-block", width: Math.max(8, w * k), height: Math.max(8, h * k), border: "1.5px solid currentColor", borderRadius: 2 }} />;
}

function NewProject({ onClose }) {
  const { t, presets, fail } = useApp();
  const { media } = useMediaLibrary();
  const [name, setName] = useState("");
  const [preset, setPreset] = useState("youtube");
  const [picked, setPicked] = useState([]);
  const [busy, setBusy] = useState(false);
  const list = presets ? PRESET_ORDER.filter((k) => presets.canvas_presets[k]) : [];
  useCopilotForm("project-draft", { initial: NEW_PROJECT_DEFAULTS, current: { name: name.trim(), preset, media: picked } });

  const create = async () => {
    setBusy(true);
    try {
      const p = await api.projectCreate({ name: name.trim() || t("project_default_name"), preset, media: picked });
      go(`p/${p.id}`);
    } catch (e) {
      fail(e);
      setBusy(false);
    }
  };
  const toggle = (id) => setPicked((l) => (l.includes(id) ? l.filter((x) => x !== id) : [...l, id]));

  return (
    <Modal
      title={t("new_project")}
      onClose={onClose}
      width={780}
      footer={(
        <>
          <button type="button" className="btn" onClick={onClose}>{t("cancel")}</button>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={create}>{busy ? <Spinner /> : null}{t("create")}</button>
        </>
      )}
    >
      <Field label={t("name")}>
        <input className="field" autoFocus value={name} placeholder={t("project_default_name")} onChange={(e) => setName(e.target.value)} onKeyDown={(e) => e.key === "Enter" && create()} />
      </Field>
      <span className="label">{t("canvas")}</span>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(170px, 1fr))", gap: 8, marginBottom: 14 }}>
        {list.map((k) => {
          const p = presets.canvas_presets[k];
          return (
            <button key={k} type="button" className="tile" aria-pressed={preset === k} onClick={() => setPreset(k)} style={{ display: "flex", alignItems: "center", gap: 10 }}>
              <span style={{ width: 34, display: "flex", justifyContent: "center", color: preset === k ? "var(--accent)" : "var(--muted)" }}><PresetShape w={p.width} h={p.height} /></span>
              <span style={{ minWidth: 0 }}>
                <span style={{ display: "block", fontSize: 12.5, fontWeight: 600 }} className="ellipsis">{p.label}</span>
                <span className="muted num" style={{ fontSize: 11 }}>{p.width}×{p.height} · {p.fps} fps</span>
              </span>
            </button>
          );
        })}
      </div>
      <span className="label">{t("new_project_media")}</span>
      {!media ? <Spinner /> : media.length === 0 ? <div className="muted" style={{ fontSize: 12 }}>{t("media_empty_short")}</div> : (
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(110px, 1fr))", gap: 8, maxHeight: 200, overflow: "auto" }}>
          {media.map((m) => (
            <MediaThumb key={m.id} m={m} draggable={false} selected={picked.includes(m.id)} onClick={() => toggle(m.id)}>
              {picked.includes(m.id) ? <span className="chip chip-ok" style={{ position: "absolute", left: 4, top: 4 }}>{picked.indexOf(m.id) + 1}</span> : null}
            </MediaThumb>
          ))}
        </div>
      )}
    </Modal>
  );
}

function MediaCard({ m, onChanged }) {
  const { t, fail } = useApp();
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(m.name);
  const save = async () => {
    setEditing(false);
    if (name.trim() && name !== m.name) {
      try { await api.mediaPatch(m.id, { name: name.trim() }); onChanged(); } catch (e) { fail(e); }
    }
  };
  const remove = async () => {
    try {
      await api.mediaDelete(m.id, false);
      onChanged();
    } catch (e) {
      if (e.code === "media_in_use" && window.confirm(`${e.message}\n\n${t("media_force_delete")}`)) {
        try { await api.mediaDelete(m.id, true); onChanged(); } catch (e2) { fail(e2); }
      } else if (e.code !== "media_in_use") fail(e);
    }
  };
  return (
    <div>
      <MediaThumb m={m} draggable={false} />
      {editing ? (
        <input className="field" style={{ marginTop: 5 }} autoFocus value={name} onChange={(e) => setName(e.target.value)} onBlur={save} onKeyDown={(e) => e.key === "Enter" && e.target.blur()} />
      ) : (
        <div className="ellipsis" style={{ marginTop: 5, fontSize: 12.5, fontWeight: 600 }} title={m.path}>{m.name}</div>
      )}
      <div className="muted num" style={{ fontSize: 11 }}>
        {m.kind === "image" ? `${m.width}×${m.height}` : m.kind === "audio" ? t("kind_audio") : `${m.width}×${m.height}`} · {fmtBytes(m.bytes)}
      </div>
      <div style={{ display: "flex", gap: 5, marginTop: 5 }}>
        <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>{t("rename")}</button>
        <ConfirmButton label={t("delete")} confirmLabel={t("confirm_delete")} cancelLabel={t("cancel")} onConfirm={remove} />
      </div>
    </div>
  );
}

/** What the editor has besides its timelines: media, templates and HTML animations; and the ways to start an edit. */
export default function Home({ section, id }) {
  const { t, fail, jobs } = useApp();
  const [projects, setProjects] = useState(null);
  const [importing, setImporting] = useState(false);
  const [compressing, setCompressing] = useState(false);
  const [creativeMediaId, setCreativeMediaId] = useState("");
  const [savingTemplate, setSavingTemplate] = useState(null);
  const [tplKey, setTplKey] = useState(0);
  const { media, refresh: refreshMedia } = useMediaLibrary();
  const pickUpload = useUploadPicker(refreshMedia);

  const load = useCallback(async () => {
    try { setProjects((await api.projects()).projects.filter((p) => !p.is_template)); } catch (e) { fail(e); }
  }, [fail]);
  useEffect(() => { load(); }, [load, jobs.doneTick]);
  useCopilotRefresh(load);
  useEffect(() => { if (section === "templates" && id && projects) setSavingTemplate(projects.find((p) => p.id === id) || null); }, [section, id, projects]);

  if (section === "new") return <NewProject onClose={videos} />;
  if (section === "import") return <TimelineImportDialog onClose={videos} />;
  if (section === "tour") return <DeliveryTour media={media} onClose={videos} />;
  return (
    <div className="page">
      {section === "templates" ? (
        <div className="page-inner">
          <div className="h-herr">
            <select className="h-sel" style={{ width: 280 }} value="" aria-label={t("template_save")} onChange={(e) => setSavingTemplate(projects.find((p) => p.id === e.target.value))}>
              <option value="">{t("template_save")}…</option>
              {(projects || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </div>
          <TemplatesSection media={media} refreshKey={tplKey} />
        </div>
      ) : null}
      {section === "media" ? (
        <div className="page-inner">
          <div className="h-herr">
            <span className="h-sub h-crece">{media ? t("n_media", { n: media.length }) : ""}</span>
            <button type="button" className="btn btn-ghost" onClick={() => setCompressing(true)}>{t("compress_title")}</button>
            <button type="button" className="btn" onClick={() => setImporting(true)}><Icon name="folder" size={14} />{t("import_media")}</button>
            <button type="button" className="btn btn-primary" onClick={pickUpload}><Icon name="upload" size={14} />{t("upload_files")}</button>
          </div>
          <DropUpload onUploaded={refreshMedia} style={{ minHeight: 120 }}>
            {!media ? <Spinner /> : media.length === 0 ? <div className="h-vacio"><b>{t("media_empty_short")}</b><button type="button" className="btn" onClick={pickUpload}>{t("upload_files")}</button></div> : (
              <div className="media-grid">{media.map((m) => <MediaCard key={m.id} m={m} onChanged={refreshMedia} />)}</div>
            )}
          </DropUpload>
        </div>
      ) : null}
      {section === "motion" ? (
        <div className="page-inner">
          <div className="h-herr">
            <select className="h-sel" style={{ width: 280 }} aria-label={t("creative_video_source")} value={creativeMediaId} onChange={(e) => setCreativeMediaId(e.target.value)}>
              <option value="">{t("creative_video_pick")}</option>
              {(media || []).filter((item) => item.kind === "video").map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          </div>
          <CompositionsSection mediaId={creativeMediaId || null} onReceived={load} />
        </div>
      ) : null}
      {savingTemplate ? <SaveTemplateDialog project={savingTemplate} onClose={() => { setSavingTemplate(null); if (id) go("templates"); }} onSaved={() => { setTplKey((k) => k + 1); load(); }} /> : null}
      {compressing ? <VideoCompress media={media || []} onClose={() => setCompressing(false)} /> : null}
      {importing ? <ImportDialog onClose={() => setImporting(false)} onImported={refreshMedia} /> : null}
    </div>
  );
}
