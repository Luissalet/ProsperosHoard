import { Fragment, useEffect, useRef, useState } from "react";
import {
  BookOpen, CheckCircle2, Download, Languages, Loader2, Mic, Mic2, Plus, RefreshCw, Save, Sparkles,
  Square, Trash2, UploadCloud, Video, Volume2, Wand2, XCircle,
} from "lucide-react";
import { api, ApiError, fileUrl, type Asset, type WordPage, type DubSegment, type DubSummary, type EngineStatus, type RetakeReport, type RetakeWord, type StudioVoice, type VoiceSpec } from "../api";
import { useT } from "../i18n";
import { jobMessage, voiceEngineLabel, voiceEngineText, voiceWarning } from "../messages";
import { AssetPicker, ConfirmButton, Empty, JobState, Progress, useApp, useAsync, useSessionState, useTrackedJob } from "../components/ui";

type Tab = "engines" | "library" | "speak" | "transcribe" | "retake" | "audiobook" | "dub";

function EngineRow({ e, onInstalled }: { e: EngineStatus; onInstalled: () => void }) {
  const { t, lang } = useT();
  const app = useApp();
  // kept per engine for the session, so leaving the tab does not lose a running install
  const [jobId, setJobId] = useSessionState(`prospero.voice.install.${e.kind}.${e.id}`);
  const job = useTrackedJob(jobId);
  useEffect(() => {
    if (job && job.state === "done") { app.toast(`${voiceEngineLabel(e.label, lang)}: ${t("installed")}`, "ok"); onInstalled(); setJobId(null); }
    if (job && job.state === "failed") { app.toast(jobMessage(job.message, lang) || t("installFailed"), "bad"); setJobId(null); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [job?.state]);

  const install = async () => {
    try {
      const j = await api.installVoiceEngine(e.id, e.kind);
      setJobId(j.id);
      app.refreshJobs();
    } catch (err) {
      app.toast((err as Error).message, "bad");
    }
  };

  return (
    <div className="row" style={{ background: "var(--surface-2)", borderRadius: 8, padding: "8px 12px" }}>
      <span className={`dot ${e.installed ? "ok" : "bad"}`} />
      <span className="grow">
        <strong className="small">{voiceEngineLabel(e.label, lang)}</strong>{" "}
        {e.capabilities.cloning && <span className="pill">{t("cloningCapable")}</span>}
        {e.capabilities.needs_gpu && <span className="pill">{t("needsGpu")}</span>}
        <div className="muted small">{voiceEngineText(e.installed ? e.reason : e.install_hint || e.reason, lang)}</div>
      </span>
      {e.installed ? (
        <span className="pill ok"><CheckCircle2 size={13} /> {t("installed")}</span>
      ) : jobId ? (
        <span className="pill"><Loader2 size={13} className="spin" /> {t("installing")}</span>
      ) : e.install_hint && !e.manual_setup ? (
        <button className="btn sm" onClick={install}><Download size={13} /> {t("installEngine")}</button>
      ) : null}
    </div>
  );
}

function EnginesTab() {
  const { t } = useT();
  const engines = useAsync(() => api.voiceEngines(), []);
  return (
    <div className="stack">
      {engines.error && <p role="alert" className="err-text">{engines.error}</p>}
      <div className="card stack engine-list">
        <h2><Volume2 size={16} /> {t("ttsEngines")}<div className="card-actions"><button className="btn sm ghost" onClick={engines.reload}><RefreshCw size={13} /> {t("refresh")}</button></div></h2>
        {engines.loading && !engines.data && <span className="h-carga" role="status">{t("loading")}</span>}
        {(engines.data?.tts || []).map((e) => <EngineRow key={e.id} e={e} onInstalled={engines.reload} />)}
      </div>
      <div className="card stack engine-list">
        <h2><Mic size={16} /> {t("sttEngines")}</h2>
        {(engines.data?.stt || []).map((e) => <EngineRow key={e.id} e={e} onInstalled={engines.reload} />)}
      </div>
    </div>
  );
}

function VoiceSpecPicker({ spec, setSpec, engines, voices, line = false }: {
  line?: boolean;
  spec: VoiceSpec; setSpec: (s: VoiceSpec) => void; engines: EngineStatus[]; voices: StudioVoice[];
}) {
  const { t, lang } = useT();
  const selected = engines.find((e) => e.id === spec.engine_id);
  const engineVoices = selected?.installed ? selected.voices || [] : [];
  const es = lang.startsWith("es");
  const names = new Intl.DisplayNames([lang], { type: "language" });
  const reset = spec.engine_id === "qwen_tts" ? { voice_ref: null, style: null, language: null } : {};
  return (
    <div className="row wrap">
      <select value={spec.voice_id || ""} onChange={(e) => setSpec({ ...spec, ...reset, voice_id: e.target.value || null, engine_id: e.target.value ? undefined : spec.engine_id })}>
        <option value="">{t("useEngineDirect")}</option>
        {voices.map((v) => <option key={v.id} value={v.id}>{v.name} ({v.engine_id})</option>)}
      </select>
      {!spec.voice_id && (
        <select aria-label={es ? "Motor de voz" : "Voice engine"} value={spec.engine_id || ""} onChange={(e) => {
          const id = e.target.value || null;
          setSpec(id === "qwen_tts" ? { engine_id: id, language: es ? "es" : "en" }
            : { ...spec, ...reset, engine_id: id, voice_ref: null });
        }}>
          <option value="">{t("chooseVoice")}</option>
          {engines.filter((e) => e.installed && (line || !e.short_lines_only)).map((e) => <option key={e.id} value={e.id}>{voiceEngineLabel(e.label, lang)}</option>)}
        </select>
      )}
      {!spec.voice_id && engineVoices.length > 0 && (
        <select data-testid="engine-voice" aria-label={lang.startsWith("es") ? "Voz del motor" : "Engine voice"} value={spec.voice_ref || ""}
          onChange={(e) => setSpec({ ...spec, voice_ref: e.target.value || null })}>
          <option value="">{(lang.startsWith("es") ? "Voz por defecto" : "Default voice") + (selected?.default_voice ? ` (${selected.default_voice})` : "")}</option>
          {engineVoices.map((v) => <option key={v} value={v}>{v}</option>)}
        </select>
      )}
      {!spec.voice_id && spec.engine_id === "voxcpm" && selected?.installed && (
        <input data-testid="voice-design" style={{ width: 260 }} value={spec.voice_ref || ""}
          aria-label={lang.startsWith("es") ? "Diseño de voz" : "Voice design"}
          placeholder={lang.startsWith("es") ? "(una mujer joven, voz suave) o ruta a un WAV" : "(a young woman, gentle voice) or a WAV path"}
          onChange={(e) => setSpec({ ...spec, voice_ref: e.target.value || null })} />
      )}
      {selected?.id === "qwen_tts" && selected.installed ? (
        <>
          <select aria-label={es ? "Idioma de la frase" : "Speech language"} value={spec.language || ""}
            onChange={(e) => setSpec({ ...spec, language: e.target.value || null })}>
            <option value="">{es ? "Detectar idioma" : "Detect language"}</option>
            {selected.capabilities.languages.map((code) => <option key={code} value={code}>{names.of(code)}</option>)}
          </select>
          <div className="stack" style={{ width: "100%" }}>
            <label className="field">{es ? "Estilo de lectura" : "Reading style"}
              <textarea rows={2} data-testid="voice-style" maxLength={selected.style?.max_chars} value={spec.style || ""}
                placeholder={es ? "Describe el tono, el ritmo y las pausas" : "Describe the tone, pace and pauses"}
                onChange={(e) => setSpec({ ...spec, style: e.target.value || null })} />
            </label>
            <div className="row wrap">
              <button className="btn sm" onClick={() => setSpec({ ...spec, style: es
                ? "Habla con voz serena y grave, despacio y con pequeñas pausas."
                : "Speak in a low, calm voice, slowly and with short pauses." })}>{es ? "Con calma" : "Calm"}</button>
              <button className="btn sm" onClick={() => setSpec({ ...spec, style: es
                ? "Habla con alegría y ritmo ágil, con pausas breves."
                : "Speak briskly with a clear, lively and cheerful voice. Short pauses only." })}>{es ? "Con energía" : "Bright"}</button>
              <span className="muted small">{es ? "Voces de serie · Requiere una GPU libre en el Hub" : "Stock voices · Requires a free GPU in the Hub"}</span>
            </div>
          </div>
        </>
      ) : (
        <label className="field" style={{ width: 110 }}>{t("speedLabel")}
          <input type="number" step={0.1} min={0.5} max={2} placeholder="1.0" value={spec.speed ?? ""}
            onChange={(e) => setSpec({ ...spec, speed: e.target.value ? Number(e.target.value) : null })} />
        </label>
      )}
    </div>
  );
}

function LibraryTab() {
  const { t, lang } = useT();
  const app = useApp();
  const voices = useAsync(() => api.studioVoices(), []);
  const engines = useAsync(() => api.voiceEngines(), []);
  const [name, setName] = useState("");
  const [engineId, setEngineId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [presetName, setPresetName] = useState<Record<string, string>>({});

  const cloningEngines = (engines.data?.tts || []).filter((e) => e.installed && e.capabilities.cloning);

  const upload = async () => {
    if (!file || !name.trim() || !engineId) return;
    setUploading(true);
    try {
      await api.uploadStudioVoice(file, name.trim(), engineId);
      app.toast(t("saved"), "ok");
      setName(""); setFile(null);
      voices.reload();
    } catch (e) {
      app.toast((e as Error).message, "bad");
    } finally {
      setUploading(false);
    }
  };

  const addPreset = async (id: string) => {
    const pname = (presetName[id] || "").trim();
    if (!pname) return;
    try {
      await api.addVoicePreset(id, { name: pname });
      setPresetName({ ...presetName, [id]: "" });
      voices.reload();
      app.toast(t("saved"), "ok");
    } catch (e) {
      app.toast((e as Error).message, "bad");
    }
  };

  return (
    <div className="stack">
      <div className="card stack">
        <h2><Plus size={16} /> {t("newVoice")}</h2>
        {cloningEngines.length === 0 && <p className="muted small">{t("noCloningEngines")}</p>}
        <div className="row wrap">
          <input placeholder={t("voiceName")} value={name} onChange={(e) => setName(e.target.value)} style={{ minWidth: 200 }} />
          <select value={engineId} onChange={(e) => setEngineId(e.target.value)}>
            <option value="">{t("voiceEngine")}</option>
            {cloningEngines.map((e) => <option key={e.id} value={e.id}>{voiceEngineLabel(e.label, lang)}</option>)}
          </select>
          <label className="btn sm">
            <UploadCloud size={13} /> {file ? file.name : t("chooseFile")}
            <input type="file" accept="audio/*" hidden onChange={(e) => setFile(e.target.files?.[0] || null)} />
          </label>
          <button className="btn primary sm" onClick={upload} disabled={uploading || !file || !name.trim() || !engineId}>
            {uploading ? <Loader2 size={13} className="spin" /> : <Save size={13} />} {t("create")}
          </button>
        </div>
      </div>

      {(voices.data?.items.length || 0) === 0 ? <Empty icon={<Mic2 size={34} />} text={t("noVoicesYet")} /> : (
        <div className="stack">
          {(voices.data?.items || []).map((v) => (
            <div key={v.id} className="card stack">
              <div className="row">
                <strong className="grow">{v.name}</strong>
                <span className="pill mono">{v.engine_id}</span>
                <span className={`pill ${v.quality.ok ? "ok" : "warn"}`}>{v.quality.ok ? t("qualityOk") : t("qualityWarn")}</span>
                <ConfirmButton label={t("deleteVoice")} onConfirm={async () => {
                  try { await api.deleteStudioVoice(v.id); voices.reload(); } catch (err) { app.toast((err as Error).message, "bad"); }
                }}><Trash2 size={13} /></ConfirmButton>
              </div>
              <div className="row small muted wrap">
                <span>{t("duration")}: {v.quality.duration_s}s</span>
                <span>{t("snr")}: {v.quality.snr_db} dB</span>
                <span>{t("clipping")}: {v.quality.clipping_pct}%</span>
                {v.has_sample && <audio src={api.voiceSampleUrl(v.id)} controls preload="none" style={{ height: 28, width: 200 }} />}
              </div>
              {v.quality.warnings.length > 0 && <div className="muted small">{v.quality.warnings.map((w) => voiceWarning(w, lang)).join(" · ")}</div>}
              <div className="row wrap small">
                {v.presets.map((p) => <span key={p} className="pill">{p}</span>)}
                <input placeholder={t("presetName")} value={presetName[v.id] || ""} style={{ width: 130 }}
                  onChange={(e) => setPresetName({ ...presetName, [v.id]: e.target.value })} />
                <button className="btn sm" onClick={() => addPreset(v.id)}><Plus size={12} /> {t("addPreset")}</button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function SpeakTab() {
  const { t } = useT();
  const app = useApp();
  const engines = useAsync(() => api.voiceEngines(), []);
  const voices = useAsync(() => api.studioVoices(), []);
  const [text, setText] = useState("");
  const [spec, setSpec] = useState<VoiceSpec>({});
  const [speaking, setSpeaking] = useState(false);
  const limit = engines.data?.tts.find((e) => e.id === spec.engine_id)?.max_text_chars;
  const overLimit = !!limit && text.trim().length > limit;
  const [audioUrl, setAudioUrl] = useState<string | null>(null);
  // each take replaces the last one: free the old blob (and the last one on unmount)
  const urlRef = useRef<string | null>(null);
  const showAudio = (url: string | null) => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
    urlRef.current = url;
    setAudioUrl(url);
  };
  useEffect(() => () => { if (urlRef.current) URL.revokeObjectURL(urlRef.current); }, []);

  const speak = async () => {
    if (!text.trim() || (!spec.engine_id && !spec.voice_id)) return;
    setSpeaking(true);
    try {
      const result = await api.speak(text.trim(), spec, app.projectId || undefined);
      if (result instanceof Blob) showAudio(URL.createObjectURL(result));
      else {
        if (spec.engine_id === "qwen_tts") showAudio(fileUrl(result.id));
        else showAudio(null);
        app.toast(t("saved"), "ok");
      }
      app.bump();
    } catch (e) {
      app.toast((e as Error).message, "bad");
    } finally {
      setSpeaking(false);
    }
  };

  return (
    <div className="card stack">
      <textarea rows={4} placeholder={t("speakPlaceholder")} value={text} onChange={(e) => setText(e.target.value)} />
      {limit && <span className={overLimit ? "bad small" : "muted small"}>{text.trim().length} / {limit}</span>}
      <VoiceSpecPicker line spec={spec} setSpec={setSpec} engines={engines.data?.tts || []} voices={voices.data?.items || []} />
      <div className="row">
        <button className="btn primary" onClick={speak} disabled={speaking || overLimit || !text.trim() || (!spec.engine_id && !spec.voice_id)}>
          {speaking ? <Loader2 size={14} className="spin" /> : <Wand2 size={14} />} {t("voiceSpeakBtn")}
        </button>
        {app.projectId && <span className="muted small">{t("savesToProject")}</span>}
      </div>
      {audioUrl && <audio src={audioUrl} controls autoPlay={audioUrl.startsWith("blob:")} style={{ width: "100%" }} />}
    </div>
  );
}

function TranscribeTab() {
  const { t } = useT();
  const app = useApp();
  const [result, setResult] = useState<{ text: string; srt: string; vtt: string; txt: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [dictated, setDictated] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const chunks = useRef<Blob[]>([]);
  const mounted = useRef(true);
  // leaving the tab mid-recording turns the microphone off (and sends nothing)
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      const rec = recorder.current;
      if (rec && rec.state !== "inactive") { rec.onstop = null; rec.ondataavailable = null; rec.stop(); }
      stream.current?.getTracks().forEach((tr) => tr.stop());
      recorder.current = null;
      stream.current = null;
    };
  }, []);

  const upload = async (file: File) => {
    setBusy(true);
    try {
      const r = await api.transcribeUpload(file);
      setResult(r);
    } catch (e) {
      app.toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const download = (name: string, content: string) => {
    const a = document.createElement("a");
    a.href = `data:text/plain;charset=utf-8,${encodeURIComponent(content)}`;
    a.download = name;
    a.click();
  };

  const recordingSupported = typeof window !== "undefined" && typeof window.MediaRecorder !== "undefined"
    && !!navigator.mediaDevices?.getUserMedia;

  const startRecording = async () => {
    if (!recordingSupported) { app.toast(t("recordingUnsupported"), "bad"); return; }
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) { media.getTracks().forEach((tr) => tr.stop()); return; }
      stream.current = media;
      chunks.current = [];
      const rec = new MediaRecorder(media);
      rec.ondataavailable = (e) => { if (e.data.size) chunks.current.push(e.data); };
      rec.onstop = async () => {
        media.getTracks().forEach((tr) => tr.stop());
        stream.current = null;
        const blob = new Blob(chunks.current, { type: "audio/webm" });
        setBusy(true);
        try {
          const r = await api.dictate(blob);
          setDictated(r.text);
        } catch (e) {
          app.toast((e as Error).message, "bad");
        } finally {
          setBusy(false);
        }
      };
      recorder.current = rec;
      rec.start();
      setRecording(true);
    } catch {
      app.toast(t("micDenied"), "bad");
    }
  };
  const stopRecording = () => { recorder.current?.stop(); setRecording(false); };

  return (
    <div className="stack">
      <div className="card stack">
        <h2><UploadCloud size={16} /> {t("transcribeUpload")}</h2>
        <label className="btn sm" style={{ width: "fit-content" }}>
          <UploadCloud size={13} /> {t("chooseFile")}
          <input type="file" accept="audio/*,video/*" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) upload(f); }} />
        </label>
        {busy && <Loader2 size={14} className="spin" />}
        {result && (
          <div className="stack">
            <textarea readOnly rows={4} value={result.text} />
            <div className="row">
              <button className="btn sm" onClick={() => download("transcript.srt", result.srt)}><Download size={13} /> SRT</button>
              <button className="btn sm" onClick={() => download("transcript.vtt", result.vtt)}><Download size={13} /> VTT</button>
              <button className="btn sm" onClick={() => download("transcript.txt", result.txt)}><Download size={13} /> TXT</button>
            </div>
          </div>
        )}
      </div>
      <div className="card stack">
        <h2><Mic size={16} /> {t("dictateTitle")}</h2>
        {recordingSupported ? (
          <div className="row">
            {!recording ? (
              <button className="btn primary" onClick={startRecording}><Mic size={14} /> {t("recordButton")}</button>
            ) : (
              <button className="btn danger" onClick={stopRecording}><Square size={14} /> {t("stopRecording")}</button>
            )}
          </div>
        ) : (
          <p className="muted small">{t("recordingUnsupported")}</p>
        )}
        {dictated && <textarea readOnly rows={3} value={dictated} />}
      </div>
    </div>
  );
}

function AudiobookTab() {
  const { t, lang } = useT();
  const app = useApp();
  const es = lang === "es";
  const stock = useAsync(() => api.voices(), []);
  const available = (stock.data?.items || []).filter((v) => v.downloaded);
  const [dialogue, setDialogue] = useState(false);
  const [narrator, setNarrator] = useState("");
  const [parts, setParts] = useState<Record<string, string>>({});
  const [pronunciation, setPronunciation] = useState("");
  const [baseId, setBaseId] = useState("");
  const [reuseId, setReuseId] = useState("");
  const [speed, setSpeed] = useState("");
  const engines = useAsync(() => api.voiceEngines(), []);
  const voices = useAsync(() => api.studioVoices(), []);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [format, setFormat] = useState<"mp3" | "m4b">("mp3");
  const [spec, setSpec] = useState<VoiceSpec>({});
  // kept for the session: switching tabs or sections does not lose a running audiobook
  const [jobId, setJobId] = useSessionState("prospero.voice.audiobookJob");
  const [busy, setBusy] = useState(false);
  const tracked = useTrackedJob(jobId);
  const job = tracked?.params.cast && tracked.project_id !== app.projectId ? null : tracked;
  const outputs = (job?.outputs || {}) as {
    chapters?: { index: number; title: string; duration_s: number }[]; srt_file?: string; lrc_file?: string;
    narration?: { reused: number; synthesized: number };
  };
  const roles = dialogue ? Array.from(new Set(Array.from(text.matchAll(/^[ \t]*\[([^\[\]\n]{1,48})\]/gm), (m) => m[1]))) : [];
  const editions = app.jobs.filter((item) => item.type === "audiobook" && item.state === "done" &&
    item.project_id === app.projectId && item.outputs?.narration && item.params.text);
  const previous = editions.find((item) => item.id === baseId) || editions[0];
  const running = job && ["queued", "waiting_gpu", "running"].includes(job.state);
  const ready = dialogue ? !running && app.projectId && stock.data?.piper_installed && narrator && roles.length <= 16
    && (!speed || (Number(speed) >= 0.5 && Number(speed) <= 2))
    && roles.every((name) => Object.hasOwn(parts, name) && parts[name]) : spec.engine_id || spec.voice_id;

  const restore = () => {
    if (!previous || text.trim()) return;
    const voice = previous.params.voice as VoiceSpec;
    setDialogue(true);
    setText(String(previous.params.text || ""));
    setTitle(String(previous.params.title || ""));
    setFormat(previous.params.format === "m4b" ? "m4b" : "mp3");
    setNarrator(voice.voice_ref || "");
    setParts((previous.params.cast || {}) as Record<string, string>);
    setPronunciation(Object.entries(voice.lexicon || {}).map(([key, value]) => `${key}=${value}`).join("\n"));
    setSpeed(String(voice.speed ?? ""));
    setBaseId(previous.id);
    setReuseId(previous.id);
  };

  const loadFile = (file: File) => {
    if (!/\.(txt|md)$/i.test(file.name)) { app.toast(t("audiobookFileHint"), "info"); return; }
    file.text().then(setText);
  };

  const submit = async () => {
    if (!text.trim() || !ready) return;
    setBusy(true);
    try {
      const lexicon = Object.create(null) as Record<string, string>;
      if (dialogue) for (const line of pronunciation.split("\n").filter((s) => s.trim())) {
        const pos = line.indexOf("=");
        const term = line.slice(0, pos).trim(), spoken = line.slice(pos + 1).trim();
        if (pos < 1 || !term || !spoken || term in lexicon)
          throw new Error(es ? "Usa una línea por término, por ejemplo IA=inteligencia artificial." : "Use one term per line, e.g. AI=artificial intelligence.");
        lexicon[term] = spoken;
      }
      const r = await api.audiobook({ text: text.trim(), title: title || undefined, format, project: app.projectId || undefined, wait_s: 0,
        voice: dialogue ? { engine_id: "piper", voice_ref: narrator, lexicon, speed: speed ? Number(speed) : undefined } : spec,
        cast: dialogue ? Object.fromEntries(roles.map((name) => [name, parts[name]])) : undefined,
        reuse_job: dialogue && previous && reuseId === previous.id ? previous.id : undefined });
      setReuseId("");
      setBaseId("");
      setJobId(r.job.id);
      app.refreshJobs();
    } catch (e) {
      app.toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const pickVoice = (label: string, value: string, change: (id: string) => void) => (
    <label className="field">{label}
      <select value={value} aria-label={label} onChange={(e) => change(e.target.value)}>
        <option value="">{t("chooseVoice")}</option>
        {available.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
      </select>
    </label>
  );

  return (
    <div className="card stack">
      <div className="row wrap">
        <input placeholder={t("name")} value={title} onChange={(e) => setTitle(e.target.value)} style={{ minWidth: 200 }} />
        <select value={format} onChange={(e) => setFormat(e.target.value as "mp3" | "m4b")}>
          <option value="mp3">MP3</option>
          <option value="m4b">M4B ({t("audiobookChapters")})</option>
        </select>
        <label className="btn sm">
          <UploadCloud size={13} /> {t("audiobookFile")}
          <input type="file" accept=".txt,.md" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) loadFile(f); }} />
        </label>
      </div>
      <div className="row wrap">
        <label className="check"><input type="checkbox" checked={dialogue} onChange={(e) => setDialogue(e.target.checked)} />
          {es ? "Reparto y corrección por frases con Piper" : "Cast and sentence revisions with Piper"}</label>
        {previous && editions.length > 1 && (dialogue || !text.trim()) && <label className="field">{es ? "Edición de referencia" : "Reference edition"}
          <select value={previous.id} onChange={(e) => { setBaseId(e.target.value); setReuseId(""); }}>
            {editions.map((item) => <option key={item.id} value={item.id}>
              {String(item.outputs?.title || item.id)} · {new Date(item.created_at).toLocaleString(lang)} · {item.id.slice(-5)}
            </option>)}
          </select>
        </label>}
        {previous && !text.trim() && !running && <button className="btn sm" onClick={restore}>
          {es ? "Recuperar el manuscrito" : "Restore manuscript"}</button>}
      </div>
      {dialogue && <div className="muted small">{es
        ? "Escribe [Ana] al principio de cada párrafo de Ana. Las etiquetas se omiten en la lectura. Los párrafos sin etiqueta los lee el narrador."
        : "Begin each of Ana’s paragraphs with [Ana]. Labels are silent. Unlabelled paragraphs use the narrator."}</div>}
      <textarea rows={6} placeholder={t("audiobookText")} value={text} onChange={(e) => setText(e.target.value)} />
      {dialogue ? <div className="stack" data-testid="book-cast">
        {!app.projectId && <span className="muted small">{es ? "Abre un proyecto para guardar cada edición." : "Open a project to save each edition."}</span>}
        {stock.data && (!stock.data.piper_installed || !available.length) && <span className="muted small">
          {es ? "Necesitas Piper y al menos una voz instalada." : "Install Piper and at least one local voice."}</span>}
        <div className="row wrap">
          {pickVoice(es ? "Narrador" : "Narrator", narrator, setNarrator)}
          <label className="field">{es ? "Velocidad" : "Speed"}
            <input type="number" min={0.5} max={2} step={0.05} value={speed} placeholder="1" style={{ maxWidth: 96 }}
              onChange={(e) => setSpeed(e.target.value)} />
          </label>
          {roles.slice(0, 16).map((role) => <Fragment key={role}>
            {pickVoice(`[${role}]`, Object.hasOwn(parts, role) ? parts[role] : "", (id) => setParts({ ...parts, [role]: id }))}
          </Fragment>)}
        </div>
        {roles.length > 16 && <span>{es ? "Admite hasta 16 personajes." : "Up to 16 roles."}</span>}
        <label className="field">{es ? "Pronunciación · una equivalencia por línea" : "Pronunciation · one mapping per line"}
          <textarea rows={2} placeholder={es ? "IA=inteligencia artificial" : "AI=artificial intelligence"}
            value={pronunciation} onChange={(e) => setPronunciation(e.target.value)} />
        </label>
        {previous && <label className="check"><input type="checkbox" checked={reuseId === previous.id} onChange={(e) => {
            setBaseId(previous.id);
            setReuseId(e.target.checked ? previous.id : "");
          }} />
          {es ? "Reutilizar frases idénticas de" : "Reuse matching sentences from"} «{String(previous.outputs?.title || previous.id)}»</label>}
      </div> : <VoiceSpecPicker spec={spec} setSpec={setSpec} engines={engines.data?.tts || []} voices={voices.data?.items || []} />}
      <div className="row">
        <button className="btn primary" onClick={submit} disabled={busy || !text.trim() || !ready}>
          {busy ? <Loader2 size={14} className="spin" /> : <BookOpen size={14} />} {t("create")}
        </button>
      </div>
      {job && (
        <div className="stack">
          <div className="row"><JobState state={job.state} /><span className="small muted">{jobMessage(job.message, lang)}</span></div>
          {["queued", "waiting_gpu", "running"].includes(job.state) && <Progress value={job.progress} />}
          {job.state === "done" && (
            <div className="stack">
              <div className="row wrap">
                {(outputs.chapters || []).map((c) => <span key={c.index} className="pill">{c.title} · {c.duration_s.toFixed(0)}s</span>)}
              </div>
              <div className="row">
                <a className="btn sm" href={api.audiobookDownloadUrl(job.id, "final")}><Download size={13} /> {t("download")}</a>
                {outputs.srt_file && <a className="btn sm" href={api.audiobookDownloadUrl(job.id, "srt")}><Download size={13} /> SRT</a>}
                {outputs.lrc_file && <a className="btn sm" href={api.audiobookDownloadUrl(job.id, "lrc")}><Download size={13} /> LRC</a>}
              </div>
              {outputs.narration && <>
                <div className="small" role="status" data-testid="book-counts">
                  {es ? "Frases reutilizadas" : "Reused sentences"} · {outputs.narration.reused}
                  {" · "}{es ? "Sintetizadas" : "Synthesized"} · {outputs.narration.synthesized}
                </div>
                <audio controls style={{ width: "100%" }} src={api.audiobookDownloadUrl(job.id, "final")} />
              </>}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

type DubEdits = { jobId: string | null; v: number; segments: Record<number, DubSegment> };

function parseDubEdits(raw: string | null, jobId: string | null): DubEdits {
  try {
    const parsed = raw ? (JSON.parse(raw) as DubEdits) : null;
    if (parsed && parsed.jobId === jobId && parsed.segments) return parsed;
  } catch { /* a corrupt entry is just ignored */ }
  return { jobId, v: 0, segments: {} };
}

function DubTab() {
  const { t, lang } = useT();
  const app = useApp();
  const engines = useAsync(() => api.voiceEngines(), []);
  const voices = useAsync(() => api.studioVoices(), []);
  const projects = useAsync(() => api.projects(), []);
  const [dubProjectId, setDubProjectId] = useState<string>(app.projectId || "");
  const [videoAsset, setVideoAsset] = useState<{ id: string; name: string | null } | null>(null);
  const [picking, setPicking] = useState(false);
  const [targetLanguage, setTargetLanguage] = useState("en");
  const [sourceLanguage, setSourceLanguage] = useState("");
  const [spec, setSpec] = useState<VoiceSpec>({});
  const [translationMode, setTranslationMode] = useState<"direct" | "adapt">("adapt");
  const [fitMode, setFitMode] = useState<"audio" | "smart">("audio");
  const [stepsOpen, setStepsOpen] = useState<number | null>(null);
  // kept for the session: switching tabs or sections does not lose a running dub
  const [jobId, setJobIdRaw] = useSessionState("prospero.voice.dubJob");
  const [busy, setBusy] = useState(false);
  const job = useTrackedJob(jobId);
  const [fixIndex, setFixIndex] = useState<number | null>(null);
  const [fixText, setFixText] = useState("");
  // Re-synthesized segments: the job's outputs keep the first run's text, so the
  // server's answer is kept here (per job), and `v` busts the cached video.
  const [editsRaw, setEditsRaw] = useSessionState("prospero.voice.dubEdits");
  const edits = parseDubEdits(editsRaw, jobId);
  const setJobId = (id: string | null) => { setJobIdRaw(id); setEditsRaw(null); };

  const submit = async () => {
    if (!videoAsset || !targetLanguage.trim() || (!spec.engine_id && !spec.voice_id)) return;
    setBusy(true);
    try {
      const r = await api.dub({
        video_asset_id: videoAsset.id, target_language: targetLanguage.trim(), source_language: sourceLanguage || undefined,
        voice: spec, translation_mode: translationMode, fit_mode: fitMode, project: dubProjectId || undefined, wait_s: 0,
      });
      setJobId(r.job.id);
      app.refreshJobs();
    } catch (e) {
      app.toast((e as Error).message, "bad");
    } finally {
      setBusy(false);
    }
  };

  const outputs = (job?.outputs || {}) as { final_video?: string; subtitles?: string; segments?: DubSegment[]; summary?: DubSummary };

  const planTip = (s: DubSegment) => {
    const p = s.plan;
    if (!p) return "";
    const parts = [t("dubPlanTip", { est: p.est_s.toFixed(1), slot: p.slot_s.toFixed(1), factor: p.factor.toFixed(2) })];
    if (p.shortened_from) parts.push(t("dubShortened", { text: p.shortened_from }));
    if (p.shorten === "no_llm") parts.push(t("dubShortenNoLlm"));
    const st = s.fit?.strategy;
    if (st && st.kind !== "fits") {
      parts.push(t("dubFitTip", { gap: st.borrow_gap_s.toFixed(2), audio: st.audio_factor.toFixed(2), video: st.video_factor.toFixed(2), trim: st.trim_s.toFixed(2) }));
    }
    return parts.join("\n");
  };
  const planLabel = (c: "fits" | "tight" | "impossible") =>
    c === "fits" ? t("dubPlanFits") : c === "tight" ? t("dubPlanTight") : t("dubPlanImpossible");
  const qcRate = (s: DubSegment) => (s.qc?.status === "ok" ? (s.qc.metric === "cer" ? s.qc.cer : s.qc.wer) : undefined);

  const resynth = async (index: number) => {
    if (!job) return;
    try {
      const r = await api.resynthesizeDubSegment(job.id, index, { text: fixText || undefined });
      const next: DubEdits = { jobId: job.id, v: Date.now(), segments: { ...edits.segments, [index]: r.segment } };
      setEditsRaw(JSON.stringify(next));
      app.toast(t("saved"), "ok");
      setFixIndex(null);
      setFixText("");
      app.refreshJobs();
    } catch (e) {
      app.toast((e as Error).message, "bad");
    }
  };
  const segments = (outputs.segments || []).map((s) => edits.segments[s.index] || s);
  const bust = edits.v ? `&v=${edits.v}` : "";

  return (
    <div className="card stack">
      <div className="row wrap">
        <select value={dubProjectId} onChange={(e) => setDubProjectId(e.target.value)}>
          <option value="">{t("noProject")}</option>
          {(projects.data?.items || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <button className="btn sm" onClick={() => setPicking(true)} disabled={!dubProjectId}>
          <Video size={13} /> {videoAsset ? videoAsset.name || videoAsset.id : t("dubVideoAsset")}
        </button>
        <input placeholder={t("targetLanguage")} value={targetLanguage} onChange={(e) => setTargetLanguage(e.target.value)} style={{ width: 90 }} />
        <input placeholder={t("sourceLanguage")} value={sourceLanguage} onChange={(e) => setSourceLanguage(e.target.value)} style={{ width: 90 }} />
        <select value={translationMode} onChange={(e) => setTranslationMode(e.target.value as "direct" | "adapt")}
                title={t("dubTranslationModeTip")} aria-label={t("dubTranslationMode")} data-testid="dub-translation-mode">
          <option value="adapt">{t("dubModeAdapt")}</option>
          <option value="direct">{t("dubModeDirect")}</option>
        </select>
        <select value={fitMode} onChange={(e) => setFitMode(e.target.value as "audio" | "smart")}
                title={t("dubFitModeTip")} aria-label={t("dubFitMode")} data-testid="dub-fit-mode">
          <option value="audio">{t("dubFitAudio")}</option>
          <option value="smart">{t("dubFitSmart")}</option>
        </select>
      </div>
      <VoiceSpecPicker spec={spec} setSpec={setSpec} engines={engines.data?.tts || []} voices={voices.data?.items || []} />
      <div className="row">
        <button className="btn primary" onClick={submit} disabled={busy || !videoAsset || !targetLanguage.trim() || (!spec.engine_id && !spec.voice_id)}>
          {busy ? <Loader2 size={14} className="spin" /> : <Languages size={14} />} {t("create")}
        </button>
      </div>
      {job && (
        <div className="stack">
          <div className="row"><JobState state={job.state} /><span className="small muted">{jobMessage(job.message, lang)}</span></div>
          {["queued", "waiting_gpu", "running"].includes(job.state) && <Progress value={job.progress} />}
          {job.state === "failed" && <div className="row"><XCircle size={14} className="err-text" /><span className="small err-text">{jobMessage(job.message, lang)}</span></div>}
          {(outputs.segments?.length || 0) > 0 && (
            <div className="card" style={{ padding: 6 }}>
              {outputs.summary && (
                <div className="small muted" style={{ padding: "2px 6px 6px" }} data-testid="dub-summary">{t("dubSummary", {
                  fits: outputs.summary.fits, tight: outputs.summary.tight, impossible: outputs.summary.impossible,
                  shortened: outputs.summary.shortened, flagged: outputs.summary.flagged })}
                  {(outputs.summary.untranslated || 0) > 0 && (
                    <span className="err-text"> · {t("dubSummaryUntranslated", { n: outputs.summary.untranslated || 0 })}</span>
                  )}
                  {(outputs.summary.retimed || 0) > 0 && (
                    <span data-testid="dub-retimed"> · {t("dubSummaryRetimed", { n: outputs.summary.retimed || 0, s: (outputs.summary.added_s || 0).toFixed(1) })}</span>
                  )}</div>
              )}
              <div className="table-scroll" tabIndex={0} role="region" aria-label={t("tableScroll")}><table className="list">
                <thead><tr><th>#</th><th>{t("sourceText")}</th><th>{t("translatedText")}</th><th>{t("dubPlan")}</th><th>{t("dubQc")}</th><th /></tr></thead>
                <tbody>
                  {segments.map((s) => (
                    <Fragment key={s.index}>
                    <tr data-flagged={s.qc?.flagged ? "true" : undefined}
                        style={s.qc?.flagged ? { background: "color-mix(in srgb, var(--bad) 10%, transparent)" } : undefined}>
                      <td className="mono small">{s.index}</td>
                      <td className="small">{s.source_text}</td>
                      <td className="small">
                        {fixIndex === s.index
                          ? <input value={fixText} onChange={(e) => setFixText(e.target.value)} style={{ width: "100%" }} />
                          : s.translated_text}
                        {s.translation === "untranslated" && (
                          <span className="pill bad" style={{ marginLeft: 6 }} data-testid="dub-untranslated"
                                title={t("dubUntranslatedTip")}>{t("dubUntranslated")}</span>
                        )}
                        {s.translation_steps && (
                          <button className="btn sm ghost" style={{ marginLeft: 6 }} data-testid="dub-steps-toggle"
                                  aria-expanded={stepsOpen === s.index} title={t("dubSteps")}
                                  onClick={() => setStepsOpen(stepsOpen === s.index ? null : s.index)}>
                            {t("dubSteps")}{s.translation_steps.issues.length > 0
                              ? ` · ${t(s.translation_steps.issues.length === 1 ? "dubStepsIssue" : "dubStepsIssues", { n: s.translation_steps.issues.length })}` : ""}
                          </button>
                        )}
                        {(s.fit?.strategy?.video_factor ?? 1) > 1 && s.fit?.strategy && (
                          <span className="pill warn mono" style={{ marginLeft: 6 }} data-testid="dub-retime" title={planTip(s)}>
                            {t("dubPicture", { x: s.fit.strategy.video_factor.toFixed(2) })}
                          </span>
                        )}
                      </td>
                      <td>
                        {s.plan && (
                          <span className={`pill ${s.plan.class === "fits" ? "ok" : s.plan.class === "tight" ? "warn" : "bad"}`}
                                title={planTip(s)} data-testid="dub-plan">
                            {planLabel(s.plan.class)}{s.plan.shortened_from ? " *" : ""}
                          </span>
                        )}
                      </td>
                      <td>
                        {s.qc?.status === "ok" && (
                          <span className={`pill mono ${s.qc.flagged ? "bad" : "ok"}`} data-testid="dub-qc"
                                title={t("dubQcHeard", { text: s.qc.hyp || "" })}>
                            {s.qc.metric === "cer" ? "CER" : "WER"} {Math.round((qcRate(s) ?? 0) * 100)}%{s.qc.flagged ? ` · ${t("dubQcFlagged")}` : ""}
                          </span>
                        )}
                        {s.qc?.status === "skipped" && <span className="pill" title={s.qc.reason}>{t("dubQcSkipped")}</span>}
                      </td>
                      <td>
                        {fixIndex === s.index
                          ? <button className="btn sm" onClick={() => resynth(s.index)} aria-label={t("saveSegment")} title={t("saveSegment")}><Save size={12} /></button>
                          : <button className="btn sm ghost" onClick={() => { setFixIndex(s.index); setFixText(s.translated_text); }}><Sparkles size={12} /> {t("dubResynth")}</button>}
                      </td>
                    </tr>
                    {s.translation_steps && stepsOpen === s.index && (
                      <tr data-testid="dub-steps">
                        <td />
                        <td colSpan={5} className="small">
                          <div><b>{t("dubStepLiteral")}:</b> {s.translation_steps.literal || "-"}</div>
                          <div><b>{t("dubStepIssues")}:</b> {s.translation_steps.issues.length ? s.translation_steps.issues.join(" · ") : t("dubStepNoIssues")}</div>
                          <div><b>{t("dubStepAdapted")}:</b> {s.translation_steps.adapted || "-"}
                            {s.translation_steps.fallback && <span className="muted"> ({t("dubStepFallback", { step: s.translation_steps.fallback })})</span>}</div>
                        </td>
                      </tr>
                    )}
                    </Fragment>
                  ))}
                </tbody>
              </table></div>
            </div>
          )}
          {job.state === "done" && outputs.final_video && (
            <div className="stack">
              <video key={bust} src={`${api.dubDownloadUrl(job.id, "video")}${bust}`} controls style={{ width: "100%", maxHeight: 360 }} />
              <div className="row">
                <a className="btn sm" href={`${api.dubDownloadUrl(job.id, "video")}${bust}`}><Download size={13} /> {t("dubFinalVideo")}</a>
                {outputs.subtitles && <a className="btn sm" href={`${api.dubDownloadUrl(job.id, "subtitles")}${bust}`}><Download size={13} /> {t("dubSubtitles")}</a>}
              </div>
            </div>
          )}
        </div>
      )}
      {picking && dubProjectId && (
        <AssetPicker projectId={dubProjectId} kind="video" title={t("dubVideoAsset")}
          onPick={(a) => { setVideoAsset({ id: a.id, name: a.name }); setPicking(false); }} onClose={() => setPicking(false)} />
      )}
    </div>
  );
}

const wordsPerPage = 24;

function RetakeTab() {
  const { t, lang } = useT();
  const app = useApp();
  const engines = useAsync(() => api.voiceEngines(), []);
  const voices = useAsync(() => api.studioVoices(), []);
  const projects = useAsync(() => api.projects(), []);
  const [projectId, setProjectId] = useState<string>(app.projectId || "");
  const [picking, setPicking] = useState(false);
  const [line, setLine] = useState<Asset | null>(null);
  const [words, setWords] = useState<RetakeWord[]>([]);
  const [page, setPage] = useState<WordPage | null>(null);
  const [script, setScript] = useState("");
  const [review, setReview] = useState<WordPage["review"]>();
  type Difference = NonNullable<WordPage["review"]>["items"][number];
  const audio = useRef<HTMLAudioElement>(null);
  const stopAt = useRef<number | null>(null);
  const editBox = useRef<HTMLInputElement>(null);
  const [recipeOffset, setRecipeOffset] = useState(0);
  const offset = page?.word_offset ?? recipeOffset;
  const total = page?.word_count ?? words.length;
  const visible = page?.words ?? words.slice(offset, offset + wordsPerPage).map((w, i) => ({ ...w, index: offset + i }));
  type IndexedWord = WordPage["words"][number];
  const [range, setRange] = useState<[IndexedWord, IndexedWord] | null>(null);
  const [text, setText] = useState("");
  const [spec, setSpec] = useState<VoiceSpec>({});
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ asset: Asset; retake: RetakeReport; words_from: string } | null>(null);
  const auk = useAsync(() => api.aukStatus(), []);
  const [mode, setMode] = useState<"voice" | "context" | null>(null);
  const aukReady = !!auk.data?.installed;
  const inContext = (mode ?? (aukReady ? "context" : "voice")) === "context" && aukReady;

  const open = async (a: Asset) => {
    setBusy(true);
    setReview(undefined); setScript(""); stopAt.current = null;
    setLine(a); setResult(null); setRange(null); setText(""); setWords([]); setPage(null); setRecipeOffset(0);
    // list views and retake results can carry a trimmed asset: read the full one for its recipe's word timings
    let full = a;
    try { full = await api.asset(a.id); } catch { /* keep what we have */ }
    setLine(full);
    const recipeWords = (full.recipe?.words as RetakeWord[] | undefined) || [];
    setWords(recipeWords); setBusy(false);
  };

  const reportError = (e: unknown) => {
    if (e instanceof ApiError && e.code === "stale_transcript") {
      setReview(undefined); setPage(null); setWords([]); setRecipeOffset(0); setRange(null); setText("");
      app.toast(lang === "es" ? "Los tiempos han caducado o cambiado. Vuelve a obtenerlos y elige las palabras."
        : "Timings expired or changed. Get word timings again and reselect the words.", "bad");
    } else app.toast((e as Error).message, "bad");
  };

  const loadWords = async (target?: number) => {
    if (!line) return;
    if (target !== undefined && !page) { setRecipeOffset(target); return; }
    setBusy(true);
    try {
      const r = await api.transcribeWords({ asset_id: line.id, word_limit: wordsPerPage, word_offset: target ?? 0,
        transcript_id: target === undefined ? undefined : page?.transcript_id });
      setPage(r);
      if (target === undefined) { setReview(undefined); setRange(null); setText(""); }
    } catch (e) {
      reportError(e);
    } finally {
      setBusy(false);
    }
  };

  const compareScript = async (review_offset = 0) => {
    if (!page || !line || !script.trim()) return;
    setBusy(true);
    try {
      const r = await api.transcribeWords({ asset_id: line.id, word_limit: wordsPerPage, word_offset: offset,
        transcript_id: page.transcript_id, reference_text: script, review_offset });
      setReview(r.review);
    } catch (e) {
      reportError(e);
    } finally { setBusy(false); }
  };

  const listen = (diff: Difference) => {
    const player = audio.current;
    if (!player) return;
    player.currentTime = Math.max(0, diff.start_s - 0.65);
    stopAt.current = diff.end_s + 0.65;
    player.play().catch(() => { stopAt.current = null; });
  };

  const prepare = async (diff: Difference) => {
    const { first_word: first, last_word: last } = diff;
    if (!page || !line || first == null || last == null || !diff.expected || diff.truncated) return;
    setBusy(true);
    try {
      const fetchPage = (index: number) => api.transcribeWords({ asset_id: line.id, word_limit: wordsPerPage,
        word_offset: index - index % wordsPerPage, transcript_id: page.transcript_id });
      const start = await fetchPage(first);
      const end = last < start.word_offset + wordsPerPage ? start : await fetchPage(last);
      setPage(start);
      setRange([start.words[first - start.word_offset], end.words[last - end.word_offset]]);
      setText(diff.expected); setResult(null);
      requestAnimationFrame(() => { editBox.current?.focus(); });
    } catch (e) {
      reportError(e);
    } finally { setBusy(false); }
  };

  const pick = (word: IndexedWord, extend: boolean) => {
    if (range && (extend || range[0].index === range[1].index)) {
      const [a, b] = range;
      setRange([word.index < a.index ? word : a, word.index > b.index ? word : b]);
    } else {
      setRange([word, word]);
      setText(word.word);
    }
  };

  const run = async () => {
    if (!line || !range || !text.trim()) return;
    setBusy(true);
    try {
      const voice = !inContext && (spec.engine_id || spec.voice_id) ? spec : undefined;
      const r = await api.retakeWords({ asset_id: line.id, first_word: range[0].index, last_word: range[1].index, text: text.trim(), voice,
        ...(page ? { transcript_id: page.transcript_id } : { words }),
        context_engine: inContext ? "auk" : undefined });
      setResult(r);
      app.toast(t("saved"), "ok");
      app.bump();
    } catch (e) {
      reportError(e);
    } finally {
      setBusy(false);
    }
  };

  const mix = result?.retake.auk?.final_check;
  const continueOnResult = () => { if (result) open(result.asset); };
  const selected = (i: number) => !!range && i >= range[0].index && i <= range[1].index;

  return (
    <div className="card stack">
      <p className="muted small">{t("retakeLead")}</p>
      <div className="row wrap">
        <select value={projectId} disabled={busy} onChange={(e) => {
          setProjectId(e.target.value); setLine(null); setPage(null); setWords([]); setRange(null); setResult(null);
        }} aria-label={t("noProject")}>
          <option value="">{t("noProject")}</option>
          {(projects.data?.items || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <button className="btn sm" style={{ maxWidth: "100%" }} onClick={() => setPicking(true)} disabled={busy || !projectId}>
          <Volume2 size={13} /> <span className="ellipsis">{line ? line.name || line.id : t("retakePickLine")}</span>
        </button>
        {line && (
          <button className="btn sm" onClick={() => loadWords()} disabled={busy}>
            {busy ? <Loader2 size={13} className="spin" /> : <Languages size={13} />} {t("retakeLoadWords")}
          </button>
        )}
      </div>
      {line && <audio key={line.id} ref={audio} onTimeUpdate={(e) => {
        if (stopAt.current !== null && e.currentTarget.currentTime >= stopAt.current) {
          stopAt.current = null; e.currentTarget.pause();
        }
      }} onPause={() => { stopAt.current = null; }} src={fileUrl(line.id)} controls style={{ width: "100%" }} data-testid="retake-before-audio" />}
      {page && total > 0 && <details data-testid="retake-review">
        <summary>{lang === "es" ? "Comparar con el guion" : "Compare with script"}</summary>
        <div className="stack">
          <label className="stack small">
            {lang === "es" ? "Guion completo · hasta 1200 palabras" : "Full script · up to 1200 words"}
            <textarea rows={3} maxLength={12000} value={script} disabled={busy}
              onChange={(e) => { setScript(e.target.value); setReview(undefined); }} />
          </label>
          <div className="row wrap">
            <button className="btn sm" disabled={busy || !script.trim()} onClick={() => compareScript()}>
              {lang === "es" ? "Comparar" : "Compare"}
            </button>
            {review && <span className="small" role="status">{review.total} {lang === "es" ? "diferencias" : "differences"}</span>}
          </div>
          {review && <span className="muted small">{lang === "es"
            ? "Escucha antes de corregir. La transcripción puede fallar. Se omiten mayúsculas y puntuación exterior."
            : "Listen before correcting. Recognition can be wrong. Case and surrounding punctuation are ignored."}</span>}
          {review?.items.map((diff, i) => <div key={i} className="row wrap" data-testid="retake-difference">
            <button className="btn sm" onClick={() => listen(diff)}><Volume2 size={13} />
              {lang === "es" ? "Escuchar" : "Listen"} · {diff.start_s.toFixed(2)} s
            </button>
            <div className="small grow" style={{ flexBasis: 230, minWidth: 0, overflowWrap: "anywhere" }}>
              <div>{lang === "es" ? "Guion" : "Script"} · <strong>{diff.expected || "—"}</strong></div>
              <div>{lang === "es" ? "Transcripción" : "Transcript"} · {diff.recognized || "—"}</div>
              {diff.truncated && <small>{lang === "es" ? "Texto abreviado" : "Shortened preview"}</small>}
            </div>
            {diff.first_word !== null && diff.expected && !diff.truncated &&
              <button className="btn sm" disabled={busy} onClick={() => prepare(diff)}>
                {lang === "es" ? "Preparar retoma" : "Prepare retake"}
              </button>}
          </div>)}
          {review && (review.offset > 0 || review.next_offset !== null) && <div className="row wrap">
            <button className="btn sm" disabled={busy || !review.offset} onClick={() => compareScript(Math.max(0, review.offset - 10))}>{t("previous")}</button>
            <span className="small">{review.offset + 1}–{review.offset + review.items.length} / {review.total}</span>
            <button className="btn sm" disabled={busy || review.next_offset === null} onClick={() => compareScript(review.next_offset ?? 0)}>{t("next")}</button>
          </div>}
        </div>
      </details>}
      {line && !total && <p className="muted small">{t("retakeNoWords")}</p>}
      {total > 0 && (
        <div className="stack">
          <div className="row wrap">
            <div className="muted small grow" style={{ flexBasis: 280 }}>{t("retakeWordsFrom")}: {page ? (lang === "es" ? "transcripción" : "transcription")
              : (lang === "es" ? "receta" : "recipe")} · {t("retakeSelectHint")}</div>
            {total > wordsPerPage && <div className="row wrap">
              <button className="btn sm" disabled={busy || offset === 0} onClick={() => loadWords(offset - wordsPerPage)}>{t("previous")}</button>
              <span className="small" aria-live="polite">#{offset}–{offset + visible.length - 1} · {total} {lang === "es" ? "palabras" : "words"}</span>
              <button className="btn sm" disabled={busy || offset + visible.length >= total}
                onClick={() => loadWords(page?.next_offset ?? offset + wordsPerPage)}>{t("next")}</button>
            </div>}
          </div>
          <div className="row wrap" role="group" aria-label={t("retakeSelectHint")} data-testid="retake-words">
            {visible.map((w) => {
              const i = w.index;
              return <button key={`${i}-${w.start_s}`} disabled={busy} className={`btn sm${selected(i) ? " primary" : ""}`} aria-pressed={selected(i)}
                title={`${w.start_s.toFixed(2)}–${w.end_s.toFixed(2)} s`}
                aria-label={`#${i} ${w.word} (${w.start_s.toFixed(2)}–${w.end_s.toFixed(2)} s)`} onClick={(e) => pick(w, e.shiftKey)}>
                <small>#{i}</small> {w.word}
              </button>;
            })}
          </div>
          {range && (
            <div className="stack">
              <div className="row wrap small">
                <span aria-live="polite" data-testid="retake-selection">
                  #{range[0].index} {range[0].word}
                  {range[1].index !== range[0].index && ` → #${range[1].index} ${range[1].word}`}
                  {" · "}{range[0].start_s.toFixed(2)}–{range[1].end_s.toFixed(2)} s
                </span>
                <button className="btn sm ghost" disabled={busy} onClick={() => { setRange(null); setText(""); }}>{t("clear")}</button>
              </div>
              <input ref={editBox} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("retakeNewText")} aria-label={t("retakeNewText")} />
              <div className="segmented" role="group" aria-label={t("retakeModeContext")} data-testid="retake-mode">
                <button className={!inContext ? "on" : ""} aria-pressed={!inContext} onClick={() => setMode("voice")}>{t("retakeModeVoice")}</button>
                <button className={inContext ? "on" : ""} aria-pressed={inContext} disabled={!aukReady}
                  title={aukReady ? t("retakeContextHint") : `${t("retakeAukMissing")}: ${auk.data?.reason || ""}`}
                  onClick={() => setMode("context")}>{t("retakeModeContext")}</button>
              </div>
              {inContext ? <div className="muted small">{t("retakeContextHint")}</div> : (
                <>
                  <div className="muted small">{t("retakeVoiceDefault")}</div>
                  <VoiceSpecPicker spec={spec} setSpec={setSpec} engines={engines.data?.tts || []} voices={voices.data?.items || []} />
                </>
              )}
              <div className="row">
                <button className="btn primary" onClick={run} disabled={busy || !text.trim()}>
                  {busy ? <Loader2 size={14} className="spin" /> : <Wand2 size={14} />} {t("retakeRun")}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
      {result && line && (
        <div className="stack" data-testid="retake-result">
          <div className="row wrap">
            <div className="grow"><div className="small">{t("retakeBefore")}</div><audio src={fileUrl(line.id)} controls style={{ width: "100%" }} /></div>
            <div className="grow"><div className="small">{t("retakeAfter")}</div><audio src={fileUrl(result.asset.id)} controls style={{ width: "100%" }} /></div>
          </div>
          <div className="muted small">
            {t("retakeCut")}: {result.retake.cut_start_s.toFixed(3)}–{result.retake.cut_end_s.toFixed(3)} s
            {result.retake.cut_by && <> · {t("retakeCutBy")}: {result.retake.cut_by.join(" / ")}</>}
            {" "}· «{result.retake.replaced}» → «{result.retake.new_text}»
          </div>
          {mix && (
            <div className="small" role="status" data-testid="retake-final-check" style={{ overflowWrap: "anywhere" }}>
              <strong>{t(mix.status === "match" ? "retakeMixMatch" : mix.status === "review" ? "retakeMixReview" : "retakeMixUnknown")}</strong>
              {mix.status === "review" && <>
                <div><span className="muted">{t("retakeExpectedLine")}</span> · {mix.expected}</div>
                <div><span className="muted">{t("retakeHeardLine")}</span> · {mix.heard}</div>
              </>}
            </div>
          )}
          {result.retake.auk && (
            <div className="muted small" data-testid="retake-auk-takes">
              {t("retakeAukTakes")} ({result.retake.auk.variant}):{" "}
              {result.retake.auk.candidates.map((c) => (
                <span key={c.seed} style={{ fontWeight: c.seed === result.retake.auk!.chosen_seed ? 600 : 400 }}>
                  {c.seed}. «{c.heard}»{c.matched ? " ✓" : ""}{"  "}
                </span>
              ))}
            </div>
          )}
          <button className="btn sm" style={{ width: "fit-content" }} disabled={busy} onClick={continueOnResult}><RefreshCw size={13} /> {t("retakeUseResult")}</button>
        </div>
      )}
      {picking && projectId && (
        <AssetPicker projectId={projectId} kind="audio" title={t("retakePickLine")}
          onPick={(a) => { open(a); setPicking(false); }} onClose={() => setPicking(false)} />
      )}
    </div>
  );
}

export function VoiceView() {
  const { t } = useT();
  const [tab, setTab] = useState<Tab>("engines");
  return (
    <>
      <div className="page-head">
        <div><h1><Mic2 size={20} /> {t("voiceTitle")}</h1></div>
        <div className="actions">
          <div className="segmented">
            <button className={tab === "engines" ? "on" : ""} onClick={() => setTab("engines")}>{t("voiceTabEngines")}</button>
            <button className={tab === "library" ? "on" : ""} onClick={() => setTab("library")}>{t("voiceTabLibrary")}</button>
            <button className={tab === "speak" ? "on" : ""} onClick={() => setTab("speak")}>{t("voiceTabSpeak")}</button>
            <button className={tab === "transcribe" ? "on" : ""} onClick={() => setTab("transcribe")}>{t("voiceTabTranscribe")}</button>
            <button className={tab === "retake" ? "on" : ""} onClick={() => setTab("retake")}>{t("voiceTabRetake")}</button>
            <button className={tab === "audiobook" ? "on" : ""} onClick={() => setTab("audiobook")}>{t("voiceTabAudiobook")}</button>
            <button className={tab === "dub" ? "on" : ""} onClick={() => setTab("dub")}>{t("voiceTabDub")}</button>
          </div>
        </div>
      </div>
      {tab === "engines" && <EnginesTab />}
      {tab === "library" && <LibraryTab />}
      {tab === "speak" && <SpeakTab />}
      {tab === "transcribe" && <TranscribeTab />}
      {tab === "retake" && <RetakeTab />}
      {tab === "audiobook" && <AudiobookTab />}
      {tab === "dub" && <DubTab />}
    </>
  );
}
