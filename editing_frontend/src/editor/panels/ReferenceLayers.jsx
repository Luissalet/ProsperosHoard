import React, { useState } from "react";
import { useApp } from "../../App.jsx";
import { useMediaLibrary } from "../../components/Media.jsx";
import { Modal, Spinner } from "../../components/ui.jsx";
import { useEd } from "../EditorContext.js";
import { fmtMs } from "../time.js";

function Picture({ media, start, duration }) {
  const style = { width: "100%", aspectRatio: "16 / 9", objectFit: "contain", background: "#111", borderRadius: 4 };
  if (media.kind === "image") return <img alt={media.name} src={media.urls.file} style={style} />;
  return <video key={media.id + ":" + start} muted controls playsInline style={style}
    src={media.urls.play + "#t=" + start / 1000 + "," + (start + duration) / 1000} />;
}

export default function ReferenceLayers({ media, onClose }) {
  const { t, notify } = useApp();
  const ed = useEd();
  const { media: library } = useMediaLibrary();
  const options = (library || []).filter((m) => !m.missing && ["video", "image"].includes(m.kind));
  const byId = new Map(options.map((m) => [m.id, m]));
  const [source, setSource] = useState("none");
  const [file, setFile] = useState(null);
  const [plan, setPlan] = useState(null);
  const [shot, setShot] = useState(1);
  const [takes, setTakes] = useState({});
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const bounds = plan ? [0, ...plan.cuts_ms, plan.duration_ms] : [];
  const duration = bounds[shot] - bounds[shot - 1];
  const chosen = takes[shot];
  const take = byId.get(chosen?.media);
  const from = Number(chosen?.src_in_ms || 0);
  const invalid = Object.values(takes).find((item) => {
    const m = byId.get(item.media);
    const at = Number(item.src_in_ms);
    return !m || item.src_in_ms === "" || !Number.isInteger(at) || at < 0 ||
      (m.kind === "video" && at + bounds[item.shot] - bounds[item.shot - 1] > m.duration_ms);
  });
  const preview = !plan || dirty;

  function choose(id, offset = "0") {
    const next = { ...takes };
    if (id) next[shot] = { shot, media: id, src_in_ms: offset };
    else delete next[shot];
    setTakes(next);
    setError("");
    setDirty(true);
  }

  function reset() {
    setPlan(null);
    setShot(1);
    setTakes({});
    setDirty(false);
    setError("");
  }

  async function run() {
    if (busy || invalid) return;
    setBusy(true);
    setError("");
    try {
      const args = { media: media.id };
      if (source === "srt") {
        if (file.size > 4000000) throw new Error(t("layers_file_size"));
        args.srt = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      }
      if (source === "transcript") args.transcript = true;
      args.takes = Object.values(takes).map((item) => ({ ...item, src_in_ms: Number(item.src_in_ms) }));
      if (!preview) args.expected = plan.token;
      const { summary } = await ed.runCommand("reference_layers", args, { preview });
      if (preview) {
        if (plan && (plan.duration_ms !== summary.duration_ms || String(plan.cuts_ms) !== String(summary.cuts_ms))) {
          reset();
          setError(t("layers_changed"));
        }
        setPlan(summary);
        setDirty(false);
      } else {
        ed.pb.seek(summary.start_ms);
        ed.setSelection({ ids: [], track: null });
        notify(t("layers_added"), "ok");
        onClose();
      }
    } catch (e) {
      setError(e.message);
      if (plan) setDirty(true);
    } finally { setBusy(false); }
  }

  return (
    <Modal title={t("layers_title")} width={600} onClose={busy ? undefined : onClose} footer={
      <button className="btn btn-primary" type="button" style={{ marginRight: "clamp(0px, 680px - 100vw, 48px)" }}
        disabled={busy || !!invalid || (source === "srt" && !file)} onClick={run}>
        {busy && <Spinner />}{t(!plan ? "layers_preview" : dirty ? "layers_check" : "layers_apply")}
      </button>
    }>
      <div style={{ display: "grid", gap: 12, minWidth: 0 }}>
        <strong className="ellipsis" title={media.name}>{media.name}</strong>
        <div className="muted">{t("layers_help")}</div>
        <label>{t("layers_source")}
          <select className="field" disabled={busy} style={{ marginTop: 6, width: "100%" }} value={source}
            onChange={(e) => { setSource(e.target.value); setFile(null); reset(); }}>
            <option value="none">{t("layers_none")}</option>
            <option value="srt">{t("layers_srt")}</option>
            <option value="transcript">{t("layers_transcript")}</option>
          </select>
        </label>
        {source === "srt" && <input aria-label={t("layers_srt")} type="file" accept=".srt" disabled={busy}
          onChange={(e) => { setFile(e.target.files[0]); reset(); }} style={{ maxWidth: "100%" }} />}
        {error && <div role="alert">{error}</div>}
        {plan && <div role="status" style={{ display: "grid", gap: 8, padding: 12, border: "1px solid var(--line)", borderRadius: 8 }}>
          <strong>{fmtMs(plan.start_ms)} – {fmtMs(plan.start_ms + plan.duration_ms)}</strong>
          <div style={{ display: "flex", gap: 2, overflow: "hidden", borderRadius: 3 }} aria-hidden="true">
            {[...plan.cuts_ms, plan.duration_ms].map((end, i) => <div key={end} style={{
              flex: end - (plan.cuts_ms[i - 1] || 0), height: 12, background: takes[i + 1] ? "#55b789" : i % 2 ? "#50a5be" : "#6b89e8",
              opacity: shot === i + 1 ? 1 : .55,
            }} />)}
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: "4px 16px" }}>
            <span>{t("layers_shots", { n: plan.shots })}</span>
            <span>{t(plan.audio ? "layers_sound" : "layers_silent")}</span>
            <span>{t("layers_texts", { n: plan.texts })}</span>
          </div>
          {plan.cuts_ms.length > 0 && <span className="mono muted">
            {plan.cuts_ms.slice(0, 8).map(fmtMs).join(" · ")}{plan.cuts_ms.length > 8 && " …"}
          </span>}
        </div>}
        {plan && <>
          <label>{t("layers_pick", { n: Object.keys(takes).length })}
            <select className="field" disabled={busy} style={{ marginTop: 6, width: "100%" }} value={shot}
              onChange={(e) => setShot(Number(e.target.value))}>
              {bounds.slice(1).map((end, i) => <option key={end} value={i + 1}>
                {i + 1} · {fmtMs(bounds[i])} – {fmtMs(end)} · {byId.get(takes[i + 1]?.media)?.name || t("layers_original")}
              </option>)}
            </select>
          </label>
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
            <label style={{ flex: "2 1 200px", minWidth: 0 }}>{t("take_source")}
              <select className="field" disabled={busy} style={{ marginTop: 6, width: "100%" }} value={chosen?.media || ""}
                onChange={(e) => choose(e.target.value)}>
                <option value="">{t("layers_original")}</option>
                {options.map((m) => <option key={m.id} value={m.id}>
                  {m.name}{m.kind === "video" ? " · " + fmtMs(m.duration_ms) : ""}
                </option>)}
              </select>
            </label>
            {take?.kind === "video" && <label style={{ flex: "1 1 180px" }}>{t("take_offset")}
              <input className="field" style={{ width: "100%", marginTop: 6 }} disabled={busy} type="number" min="0"
                max={Math.max(0, take.duration_ms - duration)} value={chosen.src_in_ms} onChange={(e) => choose(take.id, e.target.value)} />
            </label>}
          </div>
          {invalid && <div role="alert">{t("layers_short", { n: invalid.shot })}</div>}
          <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
            <div style={{ minWidth: 0 }}>{t("layers_original")} · {fmtMs(duration)}
              <Picture media={media} start={bounds[shot - 1]} duration={duration} />
            </div>
            {take && invalid?.shot !== shot && <div style={{ minWidth: 0 }}>
              <div className="ellipsis" title={take.name}>{take.name}</div>
              <Picture media={take} start={from} duration={duration} />
            </div>}
          </div>
        </>}
      </div>
    </Modal>
  );
}
