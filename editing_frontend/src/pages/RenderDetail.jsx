import React, { useEffect, useState } from "react";
import { useApp } from "../App.jsx";
import { api } from "../api.js";

export default function RenderDetail({ id }) {
  const { lang, t } = useApp();
  const es = lang === "es";
  const [record, setRecord] = useState(null);
  const [failure, setFailure] = useState(null);
  const [retry, setRetry] = useState(0);
  const [mediaError, setMediaError] = useState(false);
  const [info, setInfo] = useState(null);
  const key = encodeURIComponent(id);
  const uri = `hoard://lumiere/render/${key}`;
  const file = `/editing/api/renders/${key}/file`;

  useEffect(() => {
    const controller = new AbortController();
    fetch("/api/family/item?" + new URLSearchParams({ uri }), { signal: controller.signal }).then(async response => {
      if (!response.ok) throw Object.assign(new Error(), { status: response.status });
      const value = await response.json();
      if (!controller.signal.aborted) setRecord(value);
    }).catch(error => {
      if (!controller.signal.aborted) setFailure(error.status === 404 ? "missing" : "error");
    });
    return () => controller.abort();
  }, [uri, retry]);

  useEffect(() => { let live = true; api.renderInfo(id).then(r => { if (live) setInfo(r); }).catch(() => {}); return () => { live = false; }; }, [id]);

  if (failure) {
    const message = failure === "missing"
      ? (es ? "Este elemento ya no está" : "This item is no longer available")
      : (es ? "No se ha podido abrir el render" : "The render could not be opened");
    return <section className="family-render" data-family-title={message}>
      <h1>{message}</h1>
      <a className="btn" href="#/">{es ? "Volver a la lista" : "Back to the list"}</a>
      {failure === "error" && <button className="btn btn-ghost" onClick={() => { setFailure(null); setRetry(retry + 1); }}>{es ? "Reintentar" : "Retry"}</button>}
    </section>;
  }
  if (!record) return <p className="family-render" role="status">{t("loading")}</p>;
  const title = record.title || (es ? "Render de montaje" : "Editing render");
  return <section className="family-render" data-family-detail>
    <h1 data-family-title={title}>{title}</h1>
    {info?.version && <p className="family-render-version">
      <b>{t("ver_of", { n: info.version.version, total: info.latest })}</b> <span className="muted">{info.version.label}</span>
    </p>}
    <div className="row wrap">
      <a className="btn" href={record.project ? `#/p/${encodeURIComponent(record.project)}${info?.version ? `?version=${info.version.version}` : ""}` : "#/"}>
        {record.project ? (es ? "Abrir el montaje" : "Open the edit") : t("back")}
      </a>
      <a className="btn" href={file + "?download=true"} download>{es ? "Descargar vídeo" : "Download video"}</a>
      {record.title && <button type="button" className="btn" data-family-related-jump hidden>{es ? "Relacionado" : "Related"}</button>}
    </div>
    <video src={file} controls preload="metadata" playsInline onError={() => setMediaError(true)} />
    {mediaError && <p role="alert">{es ? "No se ha podido reproducir el archivo." : "The file could not be played."}</p>}
    {record.title && <prospero-related uri={uri} lang={lang} />}
  </section>;
}
