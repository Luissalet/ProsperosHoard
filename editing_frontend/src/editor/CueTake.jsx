import React, { useState } from "react";
import { useApp } from "../App.jsx";
import { useMediaLibrary } from "../components/Media.jsx";
import { Modal, Spinner } from "../components/ui.jsx";
import { useEd } from "./EditorContext.js";
import { clipEnd, fmtMs } from "./time.js";

export default function CueTake({ clip, onClose }) {
  const { t, notify } = useApp();
  const ed = useEd();
  const { media } = useMediaLibrary();
  const [id, setId] = useState("");
  const [audio, setAudio] = useState("");
  const [text, setText] = useState(clip.text);
  const [offset, setOffset] = useState("0");
  const [corner, setCorner] = useState("");
  const [diameter, setDiameter] = useState(30);
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const options = (media || []).filter((m) => !m.missing && ["video", "image"].includes(m.kind));
  const take = options.find((m) => m.id === id);
  const tracks = ed.doc.tracks.filter((track) => track.kind === "audio" && !track.locked && !track.muted && !track.hidden);
  const sources = tracks.flatMap((track) => track.clips.filter((c) => c.type === "media" && !c.mute &&
    c.start <= clip.start && clipEnd(c) >= clipEnd(clip)).map((c) => ({ track, c })));
  const from = Number(offset);
  const to = from + clip.length;
  const short = take?.kind === "video" && to > take.duration_ms;
  const invalid = !take || short || offset === "" || from < 0 || !Number.isInteger(from) || !text.trim();

  function reset() {
    setPlan(null);
    setError("");
  }

  async function run() {
    if (busy || invalid) return;
    setBusy(true);
    setError("");
    try {
      const args = { cue: clip.id, media: id, src_in_ms: from, text };
      if (audio) args.audio_clip = audio;
      if (corner) Object.assign(args, { corner, diameter_pct: diameter });
      if (plan) args.expected = plan.token;
      const { summary, frame } = await ed.runCommand("cue_take", args, { preview: !plan });
      if (!plan) setPlan({ ...summary, frame });
      else {
        ed.pb.seek(summary.start_ms);
        notify(t("take_saved"), "ok");
        onClose();
      }
    } catch (e) {
      setError(e.message);
      setPlan(null);
    } finally { setBusy(false); }
  }

  const field = { display: "grid", gap: 5, minWidth: 0 };
  const picture = { display: "block", width: "100%", height: "100%", objectFit: "cover" };
  return (
    <Modal title={t("take_title")} width={560} onClose={busy ? undefined : onClose} footer={
      <button className="btn btn-primary" type="button" disabled={busy || invalid} onClick={run}>
        {busy && <Spinner />}{t(plan ? "take_apply" : "take_preview")}
      </button>
    }>
      <div style={{ display: "grid", gap: 12, minWidth: 0 }}>
        <strong className="mono">{fmtMs(clip.start)} – {fmtMs(clipEnd(clip))} · {fmtMs(clip.length)}</strong>
        <label style={field}>{t("take_source")}
          <select className="field" data-testid="take-source" value={id} disabled={busy} style={{ maxWidth: "100%" }}
            onChange={(e) => { setId(e.target.value); setAudio(""); setOffset("0"); reset(); }}>
            <option value="">{t("take_choose")}</option>
            {options.map((m) => <option key={m.id} value={m.id}>{m.name}{m.kind === "video" && " · " + fmtMs(m.duration_ms)}</option>)}
          </select>
        </label>
        {take && <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 12 }}>
          <label style={{ ...field, flex: "1 1 190px" }}>{t("take_framing")}
            <select className="field" data-testid="take-corner" value={corner} disabled={busy}
              onChange={(e) => { setCorner(e.target.value); reset(); }}>
              <option value="">{t("take_full")}</option>
              {["top_left", "top_right", "bottom_left", "bottom_right"].map((key) =>
                <option key={key} value={key}>{t("take_" + key)}</option>)}
            </select>
          </label>
          {corner && <label style={{ ...field, flex: "1 1 128px" }}>{t("take_diameter")} · {diameter} %
            <input type="range" min={16} max={48} step={1} value={diameter} disabled={busy} data-testid="take-size"
              onChange={(e) => { setDiameter(Number(e.target.value)); reset(); }} />
          </label>}
        </div>}
        {plan?.frame ? (
          <img data-testid="take-frame" src={plan.frame} alt={t("take_frame")}
            style={{ maxWidth: "100%", maxHeight: 272, margin: "auto", borderRadius: 8 }} />
        ) : take && !invalid && (
          <div style={{ width: "min(100%, 340px)", aspectRatio: ed.doc.canvas.width / ed.doc.canvas.height,
            maxHeight: 208, margin: "auto", background: "#111", overflow: "hidden", borderRadius: 8 }}>
            {take.kind === "image" ? <img alt={take.name} src={take.urls.file} style={picture} /> :
              <video key={id + ":" + from + ":" + audio} controls preload="metadata" playsInline muted={!audio}
                style={picture} src={take.urls.play + "#t=" + from / 1000 + "," + to / 1000} />}
          </div>
        )}
        {take?.kind === "video" && <>
          <label style={field}>{t("take_offset")}
            <input className="field" type="number" min={0} step={1} value={offset} disabled={busy}
              onChange={(e) => { setOffset(e.target.value); reset(); }} />
          </label>
          {short && <div role="alert">{t("take_short")}</div>}
          <label style={field}>{t("take_sound")}
            <select className="field" data-testid="take-sound" value={audio} disabled={busy || !take.has_audio || !sources.length}
              onChange={(e) => { setAudio(e.target.value); reset(); }}>
              <option value="">{t("take_keep")}</option>
              {sources.map(({ track, c }) => <option key={c.id} value={c.id}>{t("take_replace")} · {track.name} · {c.label || c.id}</option>)}
            </select>
          </label>
        </>}
        <label style={field}>{t("insp_text")}
          <textarea data-testid="take-caption" className="field" rows={2} maxLength={4000} value={text} disabled={busy}
            onChange={(e) => { setText(e.target.value); reset(); }} />
        </label>
        <div className="muted">{t(corner ? "take_presenter" : "take_help")}</div>
        {error && <div role="alert">{error}</div>}
        {plan && <div role="status" style={{ display: "grid", gap: 6, padding: 12, border: "1px solid var(--line)", borderRadius: 8 }}>
          <strong>{t("take_count", { n: plan.shots })}</strong>
          {plan.presenter && <span>{t("take_frame")} · Ø {plan.presenter.diameter_px} px
            {plan.presenter.shift_px !== 0 && " · " + t("take_shift", { n: Math.abs(plan.presenter.shift_px) })}</span>}
          {take.kind === "video" && <span>{t("take_range")} · {fmtMs(plan.src_in_ms)} – {fmtMs(plan.src_out_ms)}</span>}
          <span>{t(plan.audio_clip ? "take_audio_change" : "take_keep")}</span>
        </div>}
      </div>
    </Modal>
  );
}
