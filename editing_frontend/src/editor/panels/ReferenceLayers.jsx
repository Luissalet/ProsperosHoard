import React, { useState } from "react";
import { useApp } from "../../App.jsx";
import { Modal, Spinner } from "../../components/ui.jsx";
import { useEd } from "../EditorContext.js";
import { fmtMs } from "../time.js";

export default function ReferenceLayers({ media, onClose }) {
  const { t, notify } = useApp();
  const ed = useEd();
  const [source, setSource] = useState("none");
  const [file, setFile] = useState(null);
  const [plan, setPlan] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  function reset() {
    setPlan(null);
    setError("");
  }

  async function run() {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const args = { media: media.id };
      if (source === "srt") {
        if (file.size > 4000000) throw new Error(t("layers_file_size"));
        args.srt = new TextDecoder("utf-8", { fatal: true }).decode(await file.arrayBuffer());
      }
      if (source === "transcript") args.transcript = true;
      if (plan) args.expected = plan.token;
      const { summary } = await ed.runCommand("reference_layers", args, { preview: !plan });
      if (!plan) setPlan(summary);
      else {
        ed.pb.seek(summary.start_ms);
        ed.setSelection({ ids: [], track: null });
        notify(t("layers_added"), "ok");
        onClose();
      }
    } catch (e) {
      setError(e.message);
      setPlan(null);
    } finally { setBusy(false); }
  }

  return (
    <Modal title={t("layers_title")} onClose={busy ? undefined : onClose} footer={
      <button className="btn btn-primary" type="button" disabled={busy || (source === "srt" && !file)} onClick={run}>
        {busy && <Spinner />}{t(plan ? "layers_apply" : "layers_preview")}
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
              flex: end - (plan.cuts_ms[i - 1] || 0), height: 12, background: i % 2 ? "#50a5be" : "#6b89e8",
            }} />)}
          </div>
          <span>{t("layers_shots", { n: plan.shots })}</span>
          {plan.cuts_ms.length > 0 && <span className="mono muted">
            {plan.cuts_ms.slice(0, 8).map(fmtMs).join(" · ")}{plan.cuts_ms.length > 8 && " …"}
          </span>}
          <span>{t(plan.audio ? "layers_sound" : "layers_silent")}</span>
          <span>{t("layers_texts", { n: plan.texts })}</span>
        </div>}
      </div>
    </Modal>
  );
}
