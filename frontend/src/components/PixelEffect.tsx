import { useEffect, useState } from "react";
import { Dices, Download, Flame, Flower2, Orbit, Pause, Play, Save } from "lucide-react";
import { api, fileUrl, type Asset, type PixelEffectParams } from "../api";
import { useT } from "../i18n";
import { Modal, useApp, useAsync, useDebounced } from "./ui";
import "./pixel-effect.css";

const presets = [
  ["rift", "tide", Orbit, "Portal", "Portal"],
  ["flame", "sunset", Flame, "Llama", "Flame"],
  ["bloom", "iris", Flower2, "Flor astral", "Starbloom"],
] as const;
const palettes = [
  ["tide", "Marea", "Tide", "#342888", "#3055cb", "#16dcdb", "#90ffd4"],
  ["sunset", "Ascua", "Ember", "#78214b", "#ca3350", "#ff9b27", "#ffdf63"],
  ["iris", "Iris", "Iris", "#4f2384", "#8133cb", "#ff77d7", "#ffbdb4"],
] as const;
const initial: PixelEffectParams = { effect: "rift", palette: "tide", size: 64, frames: 16, fps: 12, seed: 42 };

export function PixelEffect({ source, onClose }: { source?: Asset; onClose: () => void }) {
  const { lang } = useT();
  const app = useApp();
  const pid = app.projectId!;
  const L = (es: string, en: string) => lang === "es" ? es : en;
  const [params, setParams] = useState<PixelEffectParams>(() => ({ ...initial, ...source?.recipe?.params }));
  const [saved, setSaved] = useState(source?.id);
  const [saving, setSaving] = useState(false);
  const [playing, setPlaying] = useState(() => !window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  const [frame, setFrame] = useState(0);
  const [light, setLight] = useState(false);
  const settings = useDebounced(params, 120);
  const { data, loading, error } = useAsync(() => api.pixelEffect(pid, settings), [pid, settings]);
  const ready = settings === params && !loading && !error && !!data?._image;

  useEffect(() => {
    if (!playing || !ready) return;
    const timer = window.setInterval(() => setFrame(f => (f + 1) % params.frames), 1000 / params.fps);
    return () => window.clearInterval(timer);
  }, [playing, ready, params]);

  function change(patch: Partial<PixelEffectParams>) {
    setSaved(undefined);
    setFrame(0);
    setParams({ ...params, ...patch });
  }
  async function save() {
    setSaving(true);
    try {
      const result = await api.pixelEffect(pid, params, true);
      setSaved(result.asset_id);
      app.bump();
      app.toast(L("Atlas guardado en la biblioteca", "Atlas saved to library"), "ok");
    } catch (e) { app.toast((e as Error).message, "bad"); }
    finally { setSaving(false); }
  }
  const cols = data?.meta.columns || 4;
  const rows = settings.frames / cols;
  const label = L("Fotograma", "Frame");
  const src = data?._image ? "data:image/png;base64," + data._image.data : "";
  const position = (i: number) => ({
    backgroundImage: src ? "url(" + src + ")" : undefined,
    backgroundSize: cols * 100 + "% " + rows * 100 + "%",
    backgroundPosition: (i % cols * 100 / (cols - 1)) + "% " + (Math.floor(i / cols) * 100 / (rows - 1)) + "%",
  });
  return <Modal title={L("Efecto pixel art", "Pixel art effect")} onClose={onClose} footer={saved ? <>
    <a className="btn" href={fileUrl(saved) + "?download=true"} download>PNG</a>
    <a className="btn primary" href={fileUrl(saved).replace(/file$/, "pixel-pack")} download>
      <Download size={15} />{L("Descargar ZIP", "Download ZIP")}</a>
  </> : <button className="btn primary" disabled={!ready || saving} onClick={save}>
    <Save size={15} />{source ? L("Guardar variante", "Save variant") : L("Guardar atlas", "Save atlas")}</button>}>
    <div className="pxfx">
      <div>
        <div className={"pxfx-stage" + (light ? " light" : "")}>
          {src && <div role="img" aria-label={label + " " + (frame + 1)} style={position(frame)} />}
          <button type="button" className="btn sm" onClick={() => setLight(!light)}>{light ? L("Fondo oscuro", "Dark background") : L("Fondo claro", "Light background")}</button>
        </div>
        <div className="pxfx-play row">
          <button className="btn sm icon" aria-label={playing ? L("Pausar", "Pause") : L("Reproducir", "Play")}
            onClick={() => setPlaying(!playing)}>{playing ? <Pause size={15} /> : <Play size={15} />}</button>
          <input type="range" min={0} max={params.frames - 1} aria-label={label} value={frame}
            onChange={e => { setPlaying(false); setFrame(+e.target.value); }} />
          <span>{frame + 1} / {params.frames}</span>
        </div>
      </div>
      <fieldset disabled={saving} className="pxfx-controls">
        <div className="pxfx-group">
          {presets.map(([effect, palette, Icon, es, en]) =>
            <button type="button" key={effect} aria-pressed={params.effect === effect} onClick={() => change({ effect, palette })}>
              <Icon size={20} />{L(es, en)}</button>)}
        </div>
        <div className="pxfx-group">
          {palettes.map(([palette, es, en, ...colors]) =>
            <button type="button" key={palette} aria-pressed={params.palette === palette} onClick={() => change({ palette })}>
              <span>{colors.map(color => <i key={color} style={{ background: color }} />)}</span>{L(es, en)}</button>)}
        </div>
        <div className="pxfx-group">
          <label className="field">{L("Tamaño", "Tile")}
            <select value={params.size} onChange={e => change({ size: +e.target.value })}>
              {[32, 48, 64, 96, 128].map(s => <option key={s} value={s}>{s} px</option>)}</select></label>
          <label className="field">{L("Cuadros", "Frames")}
            <select value={params.frames} onChange={e => change({ frames: +e.target.value })}>
              {[8, 12, 16, 24, 32].map(n => <option key={n}>{n}</option>)}</select></label>
          <label className="field">FPS
            <select value={params.fps} onChange={e => change({ fps: +e.target.value })}>
              {Array.from({ length: 27 }, (_, i) => <option key={i}>{i + 4}</option>)}</select></label>
        </div>
        <label className="field">{L("Semilla", "Seed")}
          <div className="row">
            <input type="number" min={0} max={4294967295} value={params.seed}
              onChange={e => change({ seed: Math.max(0, Math.min(4294967295, Math.floor(+e.target.value))) })} />
            <button className="btn icon" type="button" aria-label={L("Otra semilla", "Random seed")}
              onClick={() => change({ seed: crypto.getRandomValues(new Uint32Array(1))[0] })}><Dices size={16} /></button>
          </div>
        </label>
        <div className="muted">{L("El ZIP contiene el atlas, tiempos en JSON, animación APNG y cada cuadro en PNG.", "The ZIP includes the atlas, JSON timing, an animated PNG and individual PNG frames.")}</div>
      </fieldset>
    </div>
    {error && <div role="alert">{error}</div>}
    {data && <div className="pxfx-strip">
      <div>PNG · RGBA · {data.meta.size.w} × {data.meta.size.h} px · {data.meta.duration_ms} ms</div>
      <div>{Array.from({ length: settings.frames }, (_, i) => <button key={i} style={position(i)} disabled={!ready}
        aria-label={label + " " + (i + 1)} aria-pressed={i === frame} onClick={() => { setPlaying(false); setFrame(i); }} />)}</div>
    </div>}
  </Modal>;
}
