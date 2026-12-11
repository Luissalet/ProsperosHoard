import { useState } from "react";
import { api, fileUrl, type Asset } from "../api";
import { useT } from "../i18n";
import { assetName } from "../messages";
import { Modal, useApp, useAsync } from "./ui";

/** Pick the original first, and compare both variants against one shared region. */
export function CompareImages({ images, onClose }: { images: Asset[]; onClose: () => void }) {
  const { lang } = useT();
  const app = useApp();
  const words = (es: string, en: string) => lang === "es" ? es : en;
  const [original, setOriginal] = useState(images[0]);
  const alternatives = images.filter(a => a.id !== original.id);
  const [which, setWhich] = useState(0);
  const candidate = alternatives[which];
  const [divider, setDivider] = useState(50);
  const [heat, setHeat] = useState(false);
  const [mask, setMask] = useState("");
  const [box, setBox] = useState("");
  const [draft, setDraft] = useState("");
  const { data, error, loading } = useAsync(() => api.compareImages(original.id, candidate.id, box, mask),
    [original.id, candidate.id, box, mask]);
  const name = (a: Asset) => assetName(a.name, lang) || a.id;
  const count = (value: number) => value.toLocaleString(lang);
  const edges = box.split(",").map(Number);
  return <Modal title={words("Comparar imágenes", "Compare images")} wide onClose={onClose}
    footer={<button className="btn primary" onClick={() => { onClose(); app.openAsset(candidate.id); }}>
      {words("Abrir variante", "Open variant")} {which + 1}</button>}>
    <div className="stack">
      <div className="row wrap">
        <label className="field grow">Original
          <select value={original.id} onChange={e => {
            setOriginal(images.find(a => a.id === e.target.value)!);
            setWhich(0); setBox(""); setDraft(""); setMask("");
          }}>{images.map((a, i) => <option key={a.id} value={a.id}>{i + 1} · {name(a)}</option>)}</select>
        </label>
        <label className="field grow">{words("Variante", "Variant")}
          <select value={which} onChange={e => setWhich(Number(e.target.value))}>
            {alternatives.map((a, i) => <option key={a.id} value={i}>{i + 1} · {name(a)}</option>)}
          </select>
        </label>
      </div>
      <div className="row wrap">
        <label className="field grow">{words("Izquierda, arriba, derecha, abajo (px)", "Left, top, right, bottom (px)")}
          <input value={draft} placeholder="20,30,120,150" onChange={e => setDraft(e.target.value)} />
        </label>
        <button className="btn sm" disabled={!draft.trim()} onClick={() => { setBox(draft.trim()); setMask(""); }}>
          {words("Medir recuadro", "Measure box")}</button>
        {alternatives.map((a, i) => a.recipe?.regional_edit && a.recipe.input_asset_ids?.[0] === original.id ?
          <button key={a.id} className="btn sm" aria-pressed={a.id === mask}
            onClick={() => { setMask(a.id); setBox(""); setDraft(""); }}>
            {words("Máscara", "Mask")} {i+1}</button> : null)}
        <button className="btn sm" onClick={() => { setDraft(""); setBox(""); setMask(""); }}>
          {words("Imagen completa", "Whole image")}</button>
      </div>
      {loading ? <p role="status">{words("Midiendo cambios…", "Measuring changes…")}</p> :
        error ? <p role="alert" className="bad">{error}</p> :
        data && <>
          <div style={{ position: "relative", margin: "auto", width: `min(100%, ${45 * data.width / data.height}vh)`,
            aspectRatio: `${data.width}/${data.height}`, background: "#15151a" }}>
            {heat ? <img style={{ width: "100%", height: "100%" }} src={`data:image/png;base64,${data._image.data}`}
              alt={words("Píxeles cambiados", "Changed pixels")} /> : <>
              <img src={fileUrl(original.id)} alt={name(original)} style={{ width: "100%", height: "100%" }} />
              <img src={fileUrl(candidate.id)} alt={name(candidate)} style={{ position: "absolute", inset: 0, width: "100%",
                height: "100%", clipPath: `inset(0 0 0 ${divider}%)`, background: "#15151a" }} />
              <div style={{ position: "absolute", top: 0, bottom: 0, left: divider + "%", borderLeft: "2px solid white" }} />
            </>}
            {box && <div style={{ position: "absolute", inset: `${100*edges[1]/data.height}% ${100-100*edges[2]/data.width}% ${100-100*edges[3]/data.height}% ${100*edges[0]/data.width}%`, outline: "1px dashed white" }} />}
          </div>
          <div className="row wrap">
            {!heat && <><span className="small">Original</span>
              <input aria-label={words("Divisor", "Divider")} className="grow" type="range" min="0" max="100"
                value={divider} onChange={e => setDivider(Number(e.target.value))} />
              <span className="small">{words("Variante", "Variant")} {which+1}</span></>}
            <label className="check"><input type="checkbox" checked={heat} onChange={e => setHeat(e.target.checked)} />
              {words("Ver cambios", "Show changes")}</label>
          </div>
          <div className="row wrap small" aria-live="polite">
            <span>{data.width} × {data.height} · {mask ? words("Máscara", "Mask") + " " + (alternatives.findIndex(a => a.id === mask) + 1) :
              box || words("Imagen completa", "Whole image")}</span>
            <span style={{ color: "#53c8f4" }}>{words("Dentro", "Inside")} · {count(data.inside_changed_pixels)} / {count(data.inside_pixels)}</span>
            {data.outside_pixels > 0 && <span style={{ color: "#ff906c" }}>{words("Fuera", "Outside")} · {count(data.outside_changed_pixels)} / {count(data.outside_pixels)}</span>}
          </div>
        </>}
    </div>
  </Modal>;
}
