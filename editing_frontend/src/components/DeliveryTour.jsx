import React, { useState } from "react";
import { go, useApp } from "../App.jsx";
import { api } from "../api.js";
import { Field, Icon, Modal, Spinner } from "./ui.jsx";
import { fmtMs } from "../editor/time.js";

/** A video that walks through still pictures of the library. */
export default function DeliveryTour({ media, onClose }) {
  const { t, lang } = useApp();
  const images = (media || []).filter((item) => item.kind === "image" && !item.missing);
  const title = lang === "es" ? "Recorrido de imágenes" : "Walk through pictures";
  if (!media) return <Spinner />;
  if (!images.length) return <div className="h-vacio"><b>{lang === "es" ? "No hay imágenes en Medios" : "There are no pictures in Media"}</b>
    <button className="btn" type="button" onClick={() => go("media")}>{t("import_media")}</button></div>;
  return <TourDialog title={title} images={images} onClose={onClose} />;
}

function TourDialog({ title, images, onClose }) {
  const { t, lang, presets } = useApp();
  const es = lang === "es";
  const [name, setName] = useState(title);
  const [preset, setPreset] = useState("youtube");
  const [views, setViews] = useState([]);
  const [plan, setPlan] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const byId = new Map(images.map((item) => [item.id, item]));
  const valid = views.length && views.every((v) => byId.has(v.media) && v.duration_ms >= 500 && v.duration_ms <= 60000);
  const row = { display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 };
  const submit = async () => {
    setBusy(true);
    setError("");
    try {
      // Earlier servers accept unknown creation fields and would save a blank project even on preview.
      if (!(await api.presets()).delivery_tour) {
        setError(es ? "La versión activa de Montaje aún no admite recorridos. No se ha creado ningún proyecto. Vuelve a intentarlo cuando se actualice el servidor."
          : "The running editor does not support walkthroughs yet. No project was created. Try again after the server updates.");
        return;
      }
      const result = await api.projectCreate({ name: name.trim() || title, preset,
        tour: { views, preview: !plan, expected: plan?.token } });
      if (!plan) setPlan(result.tour);
      else {
        go("p/" + result.id);
      }
    } catch (e) {
      setError(e.message);
      setPlan(null);
    } finally {
      setBusy(false);
    }
  };
  const move = (i, offset) => {
    const next = [...views];
    const [item] = next.splice(i, 1);
    next.splice(i + offset, 0, item);
    setViews(next);
  };
  const update = (i, patch) => setViews(views.map((v, j) => i === j ? { ...v, ...patch } : v));
  const seconds = views.reduce((sum, view) => sum + view.duration_ms, 0) / 1000;
  return (
    <Modal title={title} width={760} onClose={busy ? undefined : onClose} footer={<div style={{ ...row, justifyContent: "flex-end" }}>
      {error && <div role="alert" style={{ flexBasis: "100%", fontSize: 13 }}>{error}</div>}
      <button className="btn" type="button" disabled={busy} onClick={plan ? () => setPlan(null) : onClose}>
        {plan ? (es ? "Ajustar" : "Adjust") : t("cancel")}
      </button>
      <button className="btn btn-primary" type="button" style={{ marginRight: "clamp(0px, 30vw - 72px, 40px)" }} disabled={!valid || busy} onClick={submit}>
        {busy && <Spinner />}{plan ? (es ? "Crear montaje" : "Create edit") : (es ? "Revisar vistas" : "Review views")}
      </button>
    </div>}>
      <div className="muted" style={{ marginBottom: 12 }}>
        {es ? "Crea un proyecto aparte solo con las imágenes elegidas y tus rótulos. Revisa lo que se ve en cada captura antes de exportar."
          : "Start a separate project with only your chosen images and titles. Check what is visible in each image before exporting."}
      </div>

      {!plan && <fieldset disabled={busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
        <div style={row}>
          <div style={{ flex: "1 1 200px", minWidth: 0 }}><Field label={t("name")}>
            <input className="field" maxLength={120} value={name} onChange={(e) => setName(e.target.value)} />
          </Field></div>
          <Field label={t("canvas")}>
            <select className="field" value={preset} onChange={(e) => setPreset(e.target.value)}>
              {Object.entries(presets?.canvas_presets || {}).map(([key, p]) =>
                <option key={key} value={key}>{p.width} × {p.height} · {p.fps} fps</option>)}
            </select>
          </Field>
        </div>
        <div className="label">{es ? "Pulsa para añadir una vista" : "Click to add a view"}</div>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(112px, 1fr))", gap: 8, maxHeight: 208, overflow: "auto" }}>
          {images.map((m) =>
            <button type="button" className="tile" key={m.id} disabled={views.length >= 200} title={m.name}
              style={{ display: "block", padding: 5, minWidth: 0 }}
              onClick={() => setViews([...views, { media: m.id, duration_ms: 3000, title: "" }])}>
              <img src={m.urls.poster || m.urls.file} alt="" loading="lazy" style={{ width: "100%", height: 62, objectFit: "contain" }} />
              <span className="ellipsis" style={{ display: "block", fontSize: 11 }}>{m.name}</span>
            </button>)}
        </div>
        <div style={{ margin: "14px 0 6px" }}>{views.length} {es ? "vistas" : "views"} · {seconds.toFixed(2)} s</div>
        {views.map((view, i) => <div key={i} style={{ ...row, padding: "8px 0", borderTop: "1px solid var(--line)" }}>
          <span className="num">{i + 1}</span>
          {byId.has(view.media) ? <img alt={byId.get(view.media).name} src={byId.get(view.media).urls.poster || byId.get(view.media).urls.file}
            style={{ width: 60, height: 38, objectFit: "contain" }} /> : t("media_missing")}
          <input className="field" style={{ flex: "1 1 140px", minWidth: 0 }} placeholder={es ? "Rótulo opcional" : "Optional title"}
            aria-label={(es ? "Rótulo " : "Title ") + (i + 1)} maxLength={72} value={view.title} onChange={(e) => update(i, { title: e.target.value })} />
          <input className="field num" type="number" min={0.5} max={60} step={0.1} style={{ width: 76 }}
            aria-label={(es ? "Segundos " : "Seconds ") + (i + 1)} value={view.duration_ms / 1000 || ""}
            onChange={(e) => update(i, { duration_ms: Math.round(Number(e.target.value) * 1000) })} /> s
          <button type="button" className="btn btn-sm" aria-label={(es ? "Subir " : "Up ") + (i + 1)} disabled={!i} onClick={() => move(i, -1)}>↑</button>
          <button type="button" className="btn btn-sm" aria-label={(es ? "Bajar " : "Down ") + (i + 1)} disabled={i === views.length - 1} onClick={() => move(i, 1)}>↓</button>
          <button type="button" className="btn btn-sm" aria-label={(es ? "Quitar " : "Remove ") + (i + 1)} onClick={() => setViews(views.filter((_, j) => j !== i))}>×</button>
        </div>)}
      </fieldset>}
      {plan && <>
        <strong style={{ overflowWrap: "anywhere" }}>{name.trim() || title} · {plan.canvas.width} × {plan.canvas.height} · {fmtMs(plan.duration_ms)}</strong>
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(min(240px,100%),1fr))", gap: 12, marginTop: 12 }}>
          {plan.views.map((v, i) => <div key={i} style={{ minWidth: 0 }}>
            <div className="muted num" style={{ marginBottom: 5 }}>{i + 1} · {fmtMs(v.start_ms)} · {v.duration_ms / 1000} s</div>
            {byId.has(v.media) ? <img src={byId.get(v.media).urls.file} alt={v.title}
              style={{ width: "100%", height: 180, objectFit: "contain", background: "#111" }} /> : t("media_missing")}
            <div style={{ overflowWrap: "anywhere" }}>{v.title}</div>
          </div>)}
        </div>
      </>}
    </Modal>
  );
}
