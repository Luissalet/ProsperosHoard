import { useEffect, useRef, useState } from "react";
import { api, fileUrl, type ReferenceImpact, type Asset, type ProductionState, type ShotComment, type StyleProfile } from "../api";
import { useApp, useAsync } from "./ui";
import { useT } from "../i18n";

export function ShotReviewsCard({ state, onChanged }: { state: ProductionState; onChanged: () => void }) {
  const { lang } = useT();
  const es = lang === "es";
  const app = useApp();
  const comments = useAsync(() => api.shotComments(state.slug), [state.slug, state.lineage.length]);
  const profiles = useAsync(() => api.styleProfiles(), [state.slug]);
  const assets = useAsync(() => state.project_id ? api.assets(state.project_id, { kind: "video", limit: 200 }) : Promise.resolve({ items: [] as Asset[] }), [state.project_id]);
  const [selected, setSelected] = useState(state.style_profile?.id || "");
  const [profile, setProfile] = useState<StyleProfile | null>(null);
  const [video, setVideo] = useState("");
  const [targetDuration, setTargetDuration] = useState(state.style_profile?.target_duration_s || 15);
  const [shot, setShot] = useState(state.spec.shots?.[0]?.key || "");
  const [time, setTime] = useState(state.spec.shots?.[0]?.start_s || 0);
  const comment = useRef<HTMLTextAreaElement>(null);
  const [content, setContent] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const shots = state.spec.shots || [];

  useEffect(() => {
    setSelected(state.style_profile?.id || "");
    setTargetDuration(state.style_profile?.target_duration_s || 15);
    setShot(state.spec.shots?.[0]?.key || "");
    setTime(state.spec.shots?.[0]?.start_s || 0);
  }, [state.slug]);

  useEffect(() => {
    let alive = true;
    setProfile(null);
    if (selected) api.styleProfile(selected).then(p => { if (alive) setProfile(p); }).catch(e => { if (alive) setError(e.message); });
    return () => { alive = false; };
  }, [selected]);

  async function act(fn: () => Promise<void>) {
    setBusy(true); setError(""); setNotice("");
    try { await fn(); } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function extract(assetId: string) {
    const p = await api.extractStyleProfile({ asset_id: assetId });
    profiles.reload(); setSelected(p.id); setProfile(p);
    setNotice(es ? "Perfil extraído. Revisa las medidas y edita las decisiones de cámara antes de aplicarlo." : "Profile extracted. Review measurements and edit camera choices before applying it.");
  }
  function editShot(index: number, patch: Partial<StyleProfile["shots"][number]>) {
    if (profile) setProfile({ ...profile, shots: profile.shots.map((s, i) => i === index ? { ...s, ...patch } : s) });
  }
  async function regenerate(key: string) {
    const r = await api.regenerateDependent(state.slug, { keys: [key], stage: "clips", run: true });
    setNotice(es ? `Planos a regenerar: ${r.regenerated_shots.join(", ")}. Conservados: ${r.preserved_shots.join(", ")}.` : `Shots queued: ${r.regenerated_shots.join(", ")}. Preserved: ${r.preserved_shots.join(", ")}.`);
    comments.reload(); onChanged(); app.refreshJobs();
  }
  const label = (a: string, b: string) => es ? a : b;
  return <div className="stack" aria-busy={busy}>
    {error && <p role="alert" className="small bad">{error}</p>}
    {notice && <p role="status" className="small">{notice}</p>}
    <section className="card stack">
      <h2>{label("Estilo de referencia", "Reference style")}</h2>
      <p className="small muted">{label("Extrae ritmo y colores de un vídeo local. La cámara se decide al editar; el análisis de cortes no observa sus movimientos.", "Extract rhythm and colors from a local video. Camera choices are editable; cut analysis does not observe camera movement.")}</p>
      <div className="row wrap">
        <label className="field grow">{label("Vídeo del proyecto", "Project video")}
          <select value={video} onChange={e => setVideo(e.target.value)} disabled={busy || assets.loading}>
            <option value="">{label("Selecciona un vídeo", "Choose a video")}</option>
            {(assets.data?.items || []).map(a => <option key={a.id} value={a.id}>{a.name || a.id}</option>)}
          </select>
        </label>
        <button className="btn" disabled={busy || !video} onClick={() => act(() => extract(video))}>{label("Extraer perfil", "Extract profile")}</button>
        <label className="btn">{label("Importar vídeo", "Import video")}<input type="file" accept="video/*" disabled={busy || !state.project_id} onChange={e => {
          const file = e.target.files?.[0];
          if (file && state.project_id) act(async () => { const a = await api.upload(state.project_id!, file); assets.reload(); setVideo(a.id); await extract(a.id); });
          e.target.value = "";
        }} /></label>
      </div>
      {assets.error && <p role="alert">{assets.error}</p>}
      {!assets.loading && !assets.data?.items.length && <p className="small muted">{label("No hay vídeos en este proyecto. Importa una referencia para analizarla localmente.", "This project has no videos. Import a reference to analyze it locally.")}</p>}
      <label className="field">{label("Perfil reutilizable", "Reusable profile")}
        <select value={selected} onChange={e => setSelected(e.target.value)} disabled={busy || profiles.loading}>
          <option value="">{label("Selecciona un perfil", "Choose a profile")}</option>
          {(profiles.data?.profiles || []).map(p => <option key={p.id} value={p.id}>{p.name} · {p.shot_count} {label("planos", "shots")}</option>)}
        </select>
      </label>
      {profiles.error && <p role="alert">{profiles.error}</p>}
      {profile && <>
        <label className="field">{label("Nombre del perfil", "Profile name")}<input value={profile.name} onChange={e => setProfile({ ...profile, name: e.target.value })} disabled={busy} /></label>
        <p className="small muted">{label("Cortes estimados por cambio de imagen; paleta tomada en el centro de cada plano. Los campos editados son decisiones creativas.", "Cuts are estimated from image changes; palettes are sampled at each shot midpoint. Edited fields are creative decisions.")}</p>
        <div className="row wrap">{profile.palette.map((color, i) => <label className="field" key={i}>{label("Color para todos los planos", "Color for all shots")} {i + 1}<input type="color" value={color} disabled={busy} onChange={e => {
          const palette = profile.palette.map((c, j) => j === i ? e.target.value : c);
          setProfile({ ...profile, palette, shots: profile.shots.map(s => ({ ...s, palette })) });
        }} /></label>)}</div>
        {profile.shots.map((s, i) => <details key={s.key}>
          <summary>{label("Plano", "Shot")} {i + 1} · {s.span.duration_s.toFixed(2)} s {label("en la referencia", "in the reference")}</summary>
          <div className="row wrap">
            <label className="field">{label("Peso de duración", "Duration weight")}<input type="number" min="0.01" step="0.01" value={s.relative_duration} disabled={busy} onChange={e => editShot(i, { relative_duration: Number(e.target.value) })} /></label>
            {(["shot_type", "angle", "movement"] as const).map((key, j) => <label className="field" key={key}>{[label("Encuadre", "Framing"), label("Ángulo", "Angle"), label("Movimiento de cámara", "Camera movement")][j]}
              <input value={s.camera[key] === "unknown" ? "" : s.camera[key]} placeholder={label("Sin observar", "Unobserved")} disabled={busy} onChange={e => editShot(i, { camera: { ...s.camera, [key]: e.target.value || "unknown", observed: false } })} />
            </label>)}
            <label className="field">{label("Transición de entrada", "Incoming transition")}<select value={s.transition_in.type === "none" ? "cut" : s.transition_in.type} disabled={busy} onChange={e => editShot(i, { transition_in: { ...s.transition_in, type: e.target.value, observed: false, measured: false } })}>
              <option value="cut">{label("Corte", "Cut")}</option><option value="crossfade">{label("Encadenado", "Crossfade")}</option><option value="dip_black">{label("Fundido a negro", "Dip to black")}</option><option value="flash_white">{label("Destello blanco", "White flash")}</option>
            </select></label>
          </div>
        </details>)}
        <div className="row wrap">
          <button className="btn" disabled={busy} onClick={() => act(async () => { setProfile(await api.updateStyleProfile(profile.id, profile)); profiles.reload(); setNotice(label("Perfil guardado.", "Profile saved.")); })}>{label("Guardar perfil", "Save profile")}</button>
          <label className="field">{label("Duración de destino (s)", "Target duration (s)")}<input type="number" min="0.5" step="0.5" value={targetDuration} disabled={busy} onChange={e => setTargetDuration(Number(e.target.value))} /></label>
          <button className="btn primary" disabled={busy || !Number.isFinite(targetDuration) || targetDuration <= 0} onClick={() => act(async () => { await api.updateStyleProfile(profile.id, profile); await api.applyStyleProfile(state.slug, { profile_id: profile.id, target_duration_s: targetDuration }); onChanged(); setNotice(label("Perfil aplicado. Se conservan los planos aprobados y las tomas anteriores.", "Profile applied. Approved shots and previous takes are retained.")); })}>{label("Aplicar a esta producción", "Apply to this production")}</button>
        </div>
      </>}
    </section>
    <section className="card stack">
      {state.style_profile?.reference && <ReferenceRange key={`${state.slug}:${state.style_profile.applied_at}:${state.lineage.length}`}
        slug={state.slug} name={state.style_profile.name} duration={state.style_profile.reference.duration_s} disabled={busy}
        onPick={(key, instant) => {
          setShot(key); setTime(instant);
          comment.current?.focus();
        }} />}
      <h2>{label("Revisión por plano", "Shot review")}</h2>
      <p className="small muted">{label("Cada comentario conserva el instante y la identidad de la toma. Una corrección puede regenerar el plano y sus continuaciones; las tomas anteriores siguen disponibles.", "Comments retain their timestamp and take identity. A correction can regenerate a shot and its continuations; previous takes remain available.")}</p>
      <div className="row wrap">
        <label className="field">{label("Plano", "Shot")}<select value={shot} disabled={busy} onChange={e => {
          setShot(e.target.value);
          setTime(shots.find(s => s.key === e.target.value)?.start_s || 0);
        }}>{shots.map(s => <option key={s.key} value={s.key}>{s.key}{s.locked ? label(" · aprobado", " · approved") : ""}</option>)}</select></label>
        <label className="field">{label("Instante en la producción (s)", "Production timestamp (s)")}<input type="number" min="0" step="0.001" value={time} disabled={busy} onChange={e => setTime(Number(e.target.value))} /></label>
      </div>
      <label className="field">{label("Comentario", "Comment")}<textarea ref={comment} value={content} disabled={busy} onChange={e => setContent(e.target.value)} /></label>
      <button className="btn" disabled={busy || !shot || !content.trim() || !Number.isFinite(time)} onClick={() => act(async () => { await api.addShotComment(state.slug, { shot_key: shot, time_s: time, content }); setContent(""); comments.reload(); })}>{label("Guardar comentario", "Save comment")}</button>
      {comments.loading && <p role="status">{label("Cargando comentarios…", "Loading comments…")}</p>}
      {comments.error && <p role="alert">{comments.error}</p>}
      {!comments.loading && !comments.data?.comments.length && <p className="small muted">{label("Todavía no hay comentarios sobre esta producción.", "This production has no comments yet.")}</p>}
      {(comments.data?.comments || []).map((c: ShotComment) => <article key={c.id}>
        <p><strong>{label("Plano", "Shot")} {c.shot_key} · {c.time_s.toFixed(1)} s</strong>{c.resolved ? label(" · resuelto", " · resolved") : ""}{c.is_stale ? label(" · la toma ha cambiado", " · take has changed") : ""}</p>
        <p>{c.content}</p><p className="small muted">{c.author} · {new Date(c.created_at).toLocaleString(lang)}</p>
        <div className="row wrap">
          {!c.resolved && <button className="btn sm" disabled={busy} onClick={() => act(async () => { await api.resolveShotComment(state.slug, c.id); comments.reload(); })}>{label("Marcar como resuelto", "Mark resolved")}</button>}
          {!c.resolved && <button className="btn sm" disabled={busy || !!shots.find(s => s.key === c.shot_key)?.locked} onClick={() => act(() => regenerate(c.shot_key))}>{label("Regenerar plano y dependientes", "Regenerate shot and dependents")}</button>}
        </div>
      </article>)}
    </section>
  </div>;
}

function ReferenceRange({ slug, name, duration, disabled, onPick }: {
  slug: string; name: string; duration: number; disabled: boolean; onPick: (key: string, instant: number) => void;
}) {
  const { lang } = useT();
  const label = (es: string, en: string) => lang === "es" ? es : en;
  const [start, setStart] = useState("0");
  const [end, setEnd] = useState(String(duration));
  const [impact, setImpact] = useState<ReferenceImpact>();
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const valid = start !== "" && end !== "" && +start >= 0 && +start < +end && +end <= duration;
  async function preview() {
    setLoading(true); setError(""); setImpact(undefined);
    try { setImpact(await api.referenceImpact(slug, +start, +end)); }
    catch (e) { setError((e as Error).message); }
    finally { setLoading(false); }
  }
  return <div className="stack">
    <h2>{label("Localizar en el montaje", "Locate in cut")}</h2>
    <p className="small muted">{name} · {duration} s · {label("Marca un tramo de la referencia para ver qué tomas cambiarían al repetir esos planos.", "Select a reference interval to see the takes affected by a retake.")}</p>
    <div className="row wrap">
      <label className="field">{label("Desde (s)", "From (s)")}<input type="number" step="0.001" min="0" max={duration} disabled={loading} value={start}
        onChange={e => { setStart(e.target.value); setImpact(undefined); }} /></label>
      <label className="field">{label("Hasta (s)", "Until (s)")}<input type="number" step="0.001" min="0" max={duration} disabled={loading} value={end}
        onChange={e => { setEnd(e.target.value); setImpact(undefined); }} /></label>
      <button className="btn" disabled={disabled || loading || !valid} onClick={preview}>{label("Ver planos afectados", "Show affected shots")}</button>
    </div>
    {!valid && <p className="small bad">{label("Elige un inicio anterior al final dentro del vídeo.", "Choose an increasing interval within the video.")}</p>}
    {error && <p role="alert" className="small bad">{error}</p>}
    {impact && <div className="stack" aria-live="polite">
      {!impact.targets.length && <p>{label("Este tramo no tiene planos vinculados.", "No shots are linked to this interval.")}</p>}
      {impact.affected.map(({ key, locked, match, clip_ids, continue_from }) => <article className="row wrap" key={key}>
        <strong>{label("Plano", "Shot")} {key}</strong>
        <span className="small">{!match ? label("Continúa al plano ", "Continues shot ") + continue_from :
          match.production_start_s == null ? label("Sin tiempo asignado", "No time assigned") :
          `${match.start_s}–${match.end_s} s → ${match.production_start_s}–${match.production_end_s} s`}</span>
        {locked && <span className="small">{label("Aprobado · bloquea la retoma", "Approved · blocks retake")}</span>}
        {clip_ids.map((id, i) => <a className="btn sm ghost" key={id + i} href={fileUrl(id)} target="_blank" rel="noreferrer">{label("Toma", "Take")} {i+1}</a>)}
        {match?.production_start_s != null && <button className="btn sm" disabled={disabled} onClick={() => onPick(key, match.production_start_s!)}>
          {label("Comentar en", "Comment at")} {match.production_start_s} s</button>}
      </article>)}
      {!!impact.preserved_shots.length && <p className="small muted">{label("Se conservan los planos ", "Preserved shots ")}{impact.preserved_shots.join(", ")}</p>}
    </div>}
  </div>;
}
