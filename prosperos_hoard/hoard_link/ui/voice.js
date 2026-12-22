// voice.js — hold and talk, in every page of the family (docs/commons/talk.md). Plain browser JavaScript, no build.
//
//   Hold Ctrl K, the microphone of the palette, the button of Faustus on a phone, or anything with data-hoard-talk: talk, let
//   go, and what was understood is on the screen. What only looks is done at once; what changes something waits for a yes.
//   A tap instead of a hold listens until you stop talking. Hands free goes on by itself and answers aloud.
//
//   talk({ hold, things })                          the window; returns { release(), cancel() }
//   dictate(input | null, { onText, signal, vocabulary })   text only; returns { stop(), cancel(), done }
//   canDictate(), handsFree(on), speak(text)
//
// gestures.js loads this file the first time it is needed. The sound goes to the Hub in pieces while the person talks and
// from there to Boltagon, on the person's own machines; nothing is sent anywhere else. Without a connection the turn is
// recorded whole, waits with offline.js and is understood when the connection is back (POST /api/talk/later).
import { kit, styled, toast, askFaustus, asThing, openThing, preview, selected } from './gestures.js';

const { el, icon, lang, both } = kit;
const offline = import('./offline.js').then(() => window.hoardOffline).catch(() => null);
// The worker of a page without a connection keeps what the modules import, and this one runs in the audio thread: import './voice-mic.js'
const RATE = 16000; const PIECE = RATE * 0.4; const QUIET_MS = 950; const TAP_MS = 260; const KEEP_MIC_MS = 8000;
const FAMILY = new URL('.', import.meta.url).pathname;
// «sí,» ends in a letter that \b does not count as one.
const TEXT = {
  es: {
    talk: 'Hablar', hold: 'Mantén pulsado y habla', holdFaustus: 'Mantén pulsado para hablar', listening: 'Escuchando', opening: 'Abriendo el micrófono', thinking: 'Entendiendo', doing: 'Haciendo', letGo: 'Suelta para verlo', orType: 'O escríbelo aquí', yesOrNo: '¿Sí o no?', letGoCancel: 'Suelta para cancelar',
    said: 'Lo que has dicho', cancel: 'Cancelar', close: 'Cerrar', doIt: 'Hacerlo', doAll: (n) => `Hacer las ${n}`, undo: 'Deshacer', undone: 'Deshecho', free: 'Manos libres', aloud: 'Responder en voz alta', or: 'o', again: 'Reintentar',
    denied: 'El navegador no deja usar el micrófono. Se cambia en el candado de la dirección', none: 'No hay ningún micrófono conectado', insecure: 'El micrófono solo funciona en la dirección segura (https) o en este equipo',
    busy: 'Otro programa está usando el micrófono', off: 'No puedo escuchar ahora', yes: /^(?:s[iíì]|see|sim|vale|valeu|dale|hazlo|adelante|venga|ok(?:ay)?|claro|de acuerdo|perfecto|conf[ií]rmalo|eso es)(?![\p{L}\p{N}])/iu, no: /^(?:no|cancela|d[ée]jalo|para|olv[ií]dalo|nada)(?![\p{L}\p{N}])/iu,
    stop: /^(?:termina(?:r)?|para de escuchar|deja de escuchar|adi[óo]s|cierra)(?![\p{L}\p{N}])/iu, dropped: 'Cancelado', alone: 'Sin conexión: se guarda', kept: 'Guardado. Se mira al volver la conexión', saying: 'Respondiendo', ended: 'Fin de manos libres',
  },
  en: {
    talk: 'Talk', hold: 'Hold and talk', holdFaustus: 'Hold to talk', listening: 'Listening', opening: 'Opening the microphone', thinking: 'Understanding', doing: 'Doing it', letGo: 'Let go to see it', orType: 'Or type it here', yesOrNo: 'Yes or no?', letGoCancel: 'Let go to cancel',
    said: 'What you said', cancel: 'Cancel', close: 'Close', doIt: 'Do it', doAll: (n) => `Do all ${n}`, undo: 'Undo', undone: 'Undone', free: 'Hands free', aloud: 'Answer aloud', or: 'or', again: 'Try again',
    denied: 'The browser does not allow the microphone. Change it at the padlock of the address', none: 'No microphone is connected', insecure: 'The microphone only works at the secure address (https) or on this computer',
    busy: 'Another program is using the microphone', off: 'I cannot listen now', yes: /^(?:yes|yeah|yep|do it|go ahead|ok(?:ay)?|sure|fine|please do|confirm)(?![\p{L}\p{N}])/iu, no: /^(?:no|cancel|leave it|stop|forget it|nothing)(?![\p{L}\p{N}])/iu,
    stop: /^(?:stop listening|that is all|that's all|goodbye|close)(?![\p{L}\p{N}])/iu, dropped: 'Cancelled', alone: 'No connection: it is being kept', kept: 'Kept. It will be looked at when the connection is back', saying: 'Answering', ended: 'Hands free is over',
  },
};
const t = (key, ...args) => { const v = TEXT[lang()][key]; return typeof v === 'function' ? v(...args) : v; };
const keep = {
  get(k) { try { return localStorage.getItem('hoard-voice.' + k) === '1'; } catch { return false; } },
  set(k, v) { try { v ? localStorage.setItem('hoard-voice.' + k, '1') : localStorage.removeItem('hoard-voice.' + k); } catch { /* private mode */ } },
};
const hub = (path, body, signal) => kit.ask('/api/talk' + path, body === undefined ? { signal } : { method: 'POST', body, signal });
const sleep = (ms) => new Promise((r) => { setTimeout(r, ms); });

// ------------------------------------------------------------------------------------------------------------ the microphone

let audio = null; let worklet = null; let mic = null;
/** Called inside a tap or a key: browsers only let sound start there. */
function sound() {
  if (!audio) audio = new (window.AudioContext || window.webkitAudioContext)();
  if (audio.state !== 'running') audio.resume().catch(() => {});
  return audio;
}
class NoMic extends Error {}
function why(error) {
  if (error instanceof NoMic) return error;
  const name = error && error.name;
  if (name === 'NotAllowedError' || name === 'SecurityError') return new NoMic(t('denied'));
  if (name === 'NotFoundError' || name === 'OverconstrainedError') return new NoMic(t('none'));
  if (name === 'NotReadableError' || name === 'AbortError') return new NoMic(t('busy'));
  return error instanceof Error ? error : new Error(t('off'));
}
async function openMic() {
  if (mic && mic.stream.getTracks().every((x) => x.readyState === 'live')) { clearTimeout(mic.rest); return mic; }
  if (!navigator.mediaDevices?.getUserMedia) throw new NoMic(t(window.isSecureContext ? 'none' : 'insecure'));
  const context = sound();
  worklet ||= context.audioWorklet.addModule(FAMILY + 'voice-mic.js').catch(() => { worklet = null; throw new NoMic(t('off')); });
  const [stream] = await Promise.all([navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } }).catch((error) => { throw why(error); }), worklet]);
  const node = new AudioWorkletNode(context, 'hoard-mic'); const mute = context.createGain(); mute.gain.value = 0;
  const source = context.createMediaStreamSource(stream); source.connect(node); node.connect(mute); mute.connect(context.destination);
  const made = { stream, node, source, mute, listener: null, before: [], rest: 0 };
  node.port.onmessage = ({ data }) => {
    if (made.listener) { made.listener(data.pcm, data.level); return; }
    made.before.push(data.pcm); if (made.before.length > 15) made.before.shift();          // the last 300 ms: the first syllable, when the microphone was already open
  };
  mic = made; return made;
}
function closeMic(now = false) {
  const held = mic; if (!held) return; held.listener = null; held.before = []; clearTimeout(held.rest);
  const end = () => { if (mic === held) mic = null; held.node.port.postMessage('end'); held.source.disconnect(); held.node.disconnect(); held.mute.disconnect(); held.stream.getTracks().forEach((x) => x.stop()); };
  if (now) end(); else held.rest = setTimeout(end, KEEP_MIC_MS);
}
addEventListener('pagehide', () => closeMic(true));

// ------------------------------------------------------------------------------------------------------------ a quarter of the bytes (IMA ADPCM)

const STEPS = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086, 29794, 32767];
const MOVES = [-1, -1, -1, -1, 2, 4, 6, 8];
/** `state` goes on from one piece to the next, so the joins are not heard. */
export function pack(samples, state = { value: 0, index: 0 }) {
  const even = samples.length - (samples.length % 2); const out = new Uint8Array(4 + even / 2); let { value, index } = state;
  new DataView(out.buffer).setInt16(0, value, true); out[2] = index;
  for (let i = 0; i < even; i += 1) {
    const step = STEPS[index]; let delta = samples[i] - value; let code = 0; if (delta < 0) { code = 8; delta = -delta; }
    let move = step >> 3; if (delta >= step) { code |= 4; delta -= step; move += step; } if (delta >= step >> 1) { code |= 2; delta -= step >> 1; move += step >> 1; } if (delta >= step >> 2) { code |= 1; move += step >> 2; }
    value = Math.max(-32768, Math.min(32767, code & 8 ? value - move : value + move)); index = Math.max(0, Math.min(88, index + MOVES[code & 7]));
    out[4 + (i >> 1)] |= i % 2 ? code << 4 : code;
  }
  state.value = value; state.index = index; return out;
}
function base64(bytes) { let s = ''; for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode(...bytes.subarray(i, i + 0x8000)); return btoa(s); }

// ------------------------------------------------------------------------------------------------------------ one spoken turn

class Turn {
  constructor({ context = {}, dictate: only = false, auto = false, onText = null, onLevel = null, onAlone = null } = {}) {
    Object.assign(this, { context, only, auto, heard: false, lived: 0, onText, onLevel, onAlone, whole: [], alone: false, at: Date.now(), parts: [], total: 0, sent: 0, seq: 0, id: null, over: false, dead: false, busy: false, state: { value: 0, index: 0 }, text: '', loud: 0, quiet: 0, floor: 0.004, began: 0 });
    this.done = new Promise((resolve, reject) => { this.resolve = resolve; this.reject = reject; }); this.done.catch(() => {});
  }
  async start() {
    try {
      const held = await openMic(); if (this.dead || this.over && !this.total) { if (!this.dead) this.finish(); closeMic(); return this; }
      this.began = performance.now(); for (const block of held.before.splice(0)) this.feed(block, 0);
      held.listener = (pcm, level) => this.feed(pcm, level);
    } catch (error) { this.fail(why(error)); }
    return this;
  }
  feed(pcm, level) {
    if (this.over || this.dead) return; this.parts.push(pcm); this.total += pcm.length; this.lived += pcm.length; if (!this.only && this.whole.length < 9000) this.whole.push(pcm); this.onLevel?.(level);
    // Speech is what stands out from the room: the floor follows the quiet slowly.
    this.floor = level < this.floor ? level * 0.3 + this.floor * 0.7 : Math.min(0.03, this.floor * 1.004); const speaking = level > Math.max(0.008, this.floor * 3.2);
    if (speaking) { this.loud += 20; this.quiet = 0; } else this.quiet += 20;
    if (this.ending && this.quiet >= 160) { this.finish(true); return; }
    // Nobody has said anything yet: only the last moment is kept, so a word after a long silence is heard as soon and as well as any other.
    if (this.auto && !this.heard) {
      if (this.quiet >= 600) this.loud = 0;
      if (this.loud >= 60) this.heard = true;
      else { while (this.total - this.parts[0].length > RATE * 0.4) this.total -= this.parts.shift().length; this.whole = this.parts.slice(); if (!this.id && this.lived >= PIECE) this.pump(); return; }
    }
    if (this.total - this.sent >= PIECE) this.pump();
  }
  take() {
    const all = new Int16Array(this.total - this.sent); let at = 0; for (const p of this.parts) { all.set(p, at); at += p.length; }
    this.parts = []; return all;
  }
  async post(path, body) {
    for (let tries = 0; ; tries += 1) {
      try { return await hub(path, body); } catch (error) { if (this.dead || error.status || tries >= 3 || navigator.onLine === false) throw error; await sleep(250 * 2 ** tries); }       // no answer: the same piece again
    }
  }
  /** One piece at a time: the next one leaves when the last has been answered, with everything said meanwhile. */
  async pump() {
    if (this.busy || this.dead) return; if (this.alone) { if (this.over) this.later(); return; } this.busy = true;
    try {
      if (!this.id) this.id = (await this.post('/turn', { ...this.context, encoding: 'adpcm', lang: lang(), ...(this.only ? { dictate: true } : {}) })).turn;
      while (!this.dead) {
        const last = this.over; if (!last && ((this.auto && !this.heard) || this.total - this.sent < PIECE)) break;
        const samples = this.take(); const data = base64(pack(samples, this.state)); this.sent += samples.length;
        const got = await this.post(`/turn/${this.id}/audio`, { seq: this.seq, data_base64: samples.length ? data : '', final: last }); this.seq += 1;
        if (this.dead) return; if (got.text) dispatchEvent(new Event('hoard-heard')); if (got.text || last) { this.text = got.text; this.onText?.(got.text, last); }
        if (last) { this.settled = true; this.resolve(got); return; }
      }
    } catch (error) { if (this.only || !away(error)) this.fail(error); else if (!this.dead) { this.alone = true; this.onAlone?.(); } } finally { this.busy = false; if (this.over && !this.dead && !this.settled) this.pump(); }
  }
  /** Nobody answered: the turn whole, for when somebody does. */
  async later() {
    if (this.settled) return; this.settled = true;
    try {
      const all = new Int16Array(this.whole.reduce((n, p) => n + p.length, 0)); let at = 0; for (const p of this.whole) { all.set(p, at); at += p.length; } this.whole = [];
      const pieces = []; const state = { value: 0, index: 0 }; for (let i = 0; i < all.length; i += RATE * 20) pieces.push(base64(pack(all.subarray(i, i + RATE * 20), state)));
      const off = await offline; if (!off || this.loud < 240) throw new Error(t('off'));
      const got = await off.send(kit.hub() + '/api/talk/later', { title: t('said'), body: { pieces, encoding: 'adpcm', lang: lang(), app: this.context.app, selected: this.context.selected, said_at: new Date(this.at).toISOString() } });
      if (got.ok && got.data?.plan) { dispatchEvent(new Event('hoard-heard')); this.onText?.(got.data.text, true); this.resolve(got.data); } else if (got.ok) this.resolve({ kept: true, text: '' }); else throw new Error(both(got.data?.error) || t('off'));
    } catch (error) { this.reject(error); }
  }
  /** People let go with the last syllable still in the air: it listens until it is quiet, a third of a second at most. */
  finish(now = false) {
    if (this.over || this.dead) return this.done; this.stopped ||= performance.now();
    if (!now && this.total && this.quiet < 160) { this.ending ||= setTimeout(() => this.finish(true), 340); return this.done; }
    clearTimeout(this.ending); this.over = true; closeMic(); this.pump(); return this.done;
  }
  fail(error) { if (this.dead) return; this.dead = true; this.settled = true; closeMic(); this.reject(error); }
  cancel() { clearTimeout(this.ending); if (this.dead || this.settled) return; const id = this.id; this.dead = true; this.settled = true; closeMic(); if (id) hub(`/turn/${id}/cancel`, {}).catch(() => {}); this.reject(Object.assign(new Error('cancelled'), { name: 'AbortError' })); }
}

/** No answer at all, or an app that could not reach the Hub. */
const away = (error) => !error.status || error.data?.reason === 'hub_unavailable' || error.status >= 502 && !error.data?.code;

/** Whether a microphone button would work here. */
export const canDictate = () => kit.canListen();

/** Text into a field, or just the text. Call it when the button goes down and stop() when it comes up. */
export function dictate(input = null, { onText = null, signal = null, vocabulary = [] } = {}) {
  const field = input && 'value' in input ? input : null; const from = field ? field.selectionStart ?? field.value.length : 0; const to = field ? field.selectionEnd ?? from : 0;
  const before = field ? field.value.slice(0, from) : ''; const after = field ? field.value.slice(to) : '';
  const put = (text, final) => {
    if (field) {
      const gap = before && !/[\s(«"'¿¡-]$/.test(before) && text ? ' ' : ''; const tail = after && !/^[\s.,;:)»"!?]/.test(after) && text ? ' ' : ''; const value = before + gap + text + tail + after;
      const proto = field instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype; Object.getOwnPropertyDescriptor(proto, 'value').set.call(field, value);     // the way React notices
      const caret = (before + gap + text).length; try { field.setSelectionRange(caret, caret); } catch { /* a field without a caret */ }
      field.dispatchEvent(new Event('input', { bubbles: true }));
    }
    onText?.(text, final);
  };
  const turn = new Turn({ dictate: true, context: { selected: vocabulary.map((title) => ({ uri: 'hoard://name/said/1', title: String(title) })) }, onText: put }); turn.start();
  const done = turn.done.then((got) => got.text); done.catch(() => { if (field && turn.text) put('', true); });
  signal?.addEventListener('abort', () => turn.cancel(), { once: true });
  return { stop: () => { turn.finish(); return done; }, cancel: () => turn.cancel(), done };
}

// ------------------------------------------------------------------------------------------------------------ answering aloud

let playing = null;
export async function speak(text) {
  hush(); if (!text) return; const context = sound();
  let response = null; try { response = await fetch(kit.hub() + '/api/talk/speech', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Hoard-Request': '1' }, body: JSON.stringify({ text, lang: lang() }) }); } catch { /* no connection */ }
  if (!response?.ok || !(response.headers.get('content-type') || '').startsWith('audio/')) { await deviceVoice(text); return; }
  const data = await context.decodeAudioData(await response.arrayBuffer()); const node = context.createBufferSource(); node.buffer = data; node.connect(context.destination);
  await new Promise((resolve) => { playing = { node, resolve }; node.onended = resolve; node.start(); }); playing = null;
}
/** The voice of the phone itself, when Boltagon cannot be asked. Only one that works without the network. */
function deviceVoice(text) {
  const voice = window.speechSynthesis?.getVoices().find((v) => v.localService && v.lang.toLowerCase().startsWith(lang())); if (!voice) return Promise.resolve();
  return new Promise((resolve) => { const said = new SpeechSynthesisUtterance(text); said.voice = voice; said.lang = voice.lang; said.onend = said.onerror = () => { playing = null; resolve(); }; playing = { node: { stop: () => speechSynthesis.cancel() }, resolve }; speechSynthesis.speak(said); });
}
export function hush() { if (!playing) return; const { node, resolve } = playing; playing = null; try { node.stop(); } catch { /* it had ended */ } resolve(); }

// ------------------------------------------------------------------------------------------------------------ the window

const look = new CSSStyleSheet();
look.replaceSync(`
.voz .onda-v{height:34px;margin:10px 14px 0;display:block;width:calc(100% - 28px);flex:none}
.voz textarea{all:unset;display:block;box-sizing:border-box;width:100%;padding:8px 14px 12px;font:400 var(--hoard-f3,15px)/22px var(--hoard-sans);color:var(--hoard-tinta);white-space:pre-wrap;overflow-wrap:anywhere;field-sizing:content;min-height:42px;max-height:132px;overflow:auto;cursor:text}
.voz textarea::placeholder{color:var(--hoard-tinta-3)}.voz textarea[readonly]{cursor:default}
.voz .cosas-v{border-top:1px solid var(--hoard-linea);overflow:auto;padding:4px 6px 6px;scrollbar-width:thin}.voz .cosas-v:empty{display:none}
.voz .paso{display:grid;grid-template-columns:16px minmax(0,1fr);gap:9px;align-items:start;padding:7px 8px;border-radius:5px}.voz .paso .h-ic{margin-top:2px;color:var(--hoard-tinta-2)}.voz .paso .h-cas{width:15px;height:15px;min-height:0;margin:3px 0 0;padding:0;border:0}
.voz .paso b{font-weight:500;color:var(--hoard-tinta);overflow-wrap:anywhere}.voz .paso p{margin:0;color:var(--hoard-tinta-2);font-size:var(--hoard-f1);overflow-wrap:anywhere}.voz .paso[data-mal] b{color:var(--hoard-peligro-tinta)}
.voz .paso[data-fuera] b,.voz .paso[data-fuera] p{color:var(--hoard-tinta-off)}
.voz .otras{display:flex;flex-wrap:wrap;gap:5px;align-items:center;margin-top:5px;color:var(--hoard-tinta-3);font-size:var(--hoard-f1)}
.voz .resp{padding:8px 8px 4px;font-size:var(--hoard-f3,15px);line-height:22px;color:var(--hoard-tinta)}.voz .cosas-v .h-fila{height:auto;min-height:32px}.voz .cosas-v .h-fila b{font-weight:500;color:var(--hoard-tinta);white-space:normal;text-align:left}.voz .cosas-v .h-fila small{white-space:nowrap;color:var(--hoard-tinta-3)}
.voz .pie-v{display:flex;align-items:center;gap:6px;padding:8px 10px;border-top:1px solid var(--hoard-linea);flex:none}.voz .dice{color:var(--hoard-tinta-3);font-size:var(--hoard-f1)}.voz .h-btn[aria-pressed=true]{color:var(--hoard-acento-tinta)}
.pista-voz{position:fixed;z-index:86;height:34px;padding:0 12px;border-radius:7px;display:flex;align-items:center;gap:7px;color:var(--hoard-tinta);font:500 var(--hoard-f1)/1 var(--hoard-sans);pointer-events:none;white-space:nowrap}.pista-voz .h-ic{width:15px;height:15px}
@media (max-width:760px),(pointer:coarse){.voz .h-btn{min-height:40px}.voz .paso{padding:9px 8px}.voz .cosas-v .h-fila{min-height:44px}.voz .paso{grid-template-columns:20px minmax(0,1fr)}.voz .paso .h-cas{width:20px;height:20px;margin-top:0}.voz .h-tecl{display:none}}
`);
const MIC = 'M8 2a2 2 0 0 0-2 2v4a2 2 0 0 0 4 0V4a2 2 0 0 0-2-2M3.800 7.500a4.200 4.200 0 0 0 8.400 0M8 11.700V14M5.800 14h4.400';

/** The last seconds of the voice as bars, right to left: it says that it hears you, and how loud. */
class Wave {
  constructor(canvas) { this.canvas = canvas; this.levels = []; this.frame = 0; }
  add(level) { this.levels.push(level); if (this.levels.length > 400) this.levels.splice(0, 200); this.frame ||= requestAnimationFrame(() => { this.frame = 0; this.draw(); }); }
  draw() {
    const { canvas } = this; const ratio = devicePixelRatio || 1; const w = canvas.clientWidth; const h = canvas.clientHeight; if (!w) return; if (canvas.width !== Math.round(w * ratio)) { canvas.width = Math.round(w * ratio); canvas.height = Math.round(h * ratio); }
    const pen = canvas.getContext('2d'); pen.setTransform(ratio, 0, 0, ratio, 0, 0); pen.clearRect(0, 0, w, h); const style = getComputedStyle(canvas); pen.fillStyle = style.getPropertyValue('--hoard-acento').trim() || '#d9a13b';
    const n = Math.floor(w / 4); const shown = this.levels.slice(-n);
    for (let i = 0; i < n; i += 1) { const level = shown[shown.length - n + i]; const size = level === undefined ? 1 : Math.max(1, Math.min(h, Math.sqrt(level) * h * 1.7)); pen.globalAlpha = level === undefined ? 0.25 : 1; pen.fillRect(i * 4, (h - size) / 2, 2, size); }
  }
}

let open = null;
/** Rows of the page's own palette, as the Hub needs them to understand «márcalo como pagado». */
function pageRows(things) { try { return kit.actionRows(things).slice(0, 80).map((r) => ({ id: r.id, title: typeof r.title === 'object' ? r.title : { es: String(r.title), en: String(r.title) }, keywords: typeof r.keywords === 'object' ? Object.values(r.keywords || {}).join(' ') : String(r.keywords || ''), run: r.run })); } catch { return []; } }

export function talk({ hold = true, things = null, free = false, text = '' } = {}) {
  sound(); if (open) { open.listen({ hold }); return open; }
  const on = (things || selected()).map(asThing).filter((x) => x && x.uri); const rows = pageRows(on);
  const context = { selected: on.map(({ uri, title, type }) => ({ uri, title, type })), rows: rows.map(({ run, ...r }) => r), app: kit.info().app };
  let turn = null; let holding = false; let plan = null; let state = 'idle'; let chosen = {}; let left = new Set(); let leaving = false; let lamp = null; let idle = 0;
  const box = kit.windowed('h-paleta voz', t('talk'), { onclose: () => { open = null; turn?.cancel(); hush(); lamp?.release?.().catch(() => {}); if (free) closeMic(true); } }); kit.dress(look);
  const { panel } = box; const canvas = el('canvas.onda-v', { 'aria-hidden': 'true' }); const wave = new Wave(canvas);
  const words = el('textarea', { rows: '1', spellcheck: 'false', 'aria-label': t('said'), placeholder: t('listening') }); const list = el('div.cosas-v', { 'aria-live': 'polite' });
  const says = el('span.dice', { role: 'status' }); const again = el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': t('hold'), title: t('hold') }, icon(MIC));
  const aloud = el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': t('aloud'), title: t('aloud'), 'aria-pressed': String(keep.get('aloud')), onclick: () => { const v = !keep.get('aloud'); keep.set('aloud', v); aloud.setAttribute('aria-pressed', String(v)); if (!v) hush(); } }, icon('audio'));
  const freeKey = el('button.h-btn.h-btn-0', { type: 'button', 'aria-pressed': String(free), onclick: () => (free ? endFree() : startFree()) }, t('free'));
  const no = el('button.h-btn.h-btn-0', { type: 'button', onclick: () => box.close() }, t('cancel')); const yes = el('button.h-btn.h-btn-1', { type: 'button', hidden: true, onclick: () => run() }, t('doIt'));
  panel.append(canvas, words, list, el('div.pie-v', null, again, aloud, freeKey, el('span.crece', null, says), no, yes));
  const show = (name, line = '') => {
    state = name; canvas.hidden = name !== 'listening' && name !== 'opening'; words.readOnly = !['plan', 'error', 'idle'].includes(name); words.placeholder = words.readOnly ? (name === 'listening' ? t('listening') : '…') : t('orType'); says.textContent = line; yes.hidden = name !== 'plan' || !plan?.confirm;
    no.textContent = t(plan && !plan.confirm && name === 'plan' ? 'close' : 'cancel');
  };
  const useful = () => (plan?.steps || []).filter((s) => s.ok && s.waits && !left.has(s.n));

  function listen({ hold: held = true } = {}) {
    if (state === 'doing') return; holding = held;
    if (!held && turn && !turn.over && !turn.dead) { if (state === 'listening') says.textContent = t('listening'); return; }        // the short press of a button that had begun as a long one
    hush(); turn?.cancel(); plan = null; list.replaceChildren(); words.value = ''; chosen = {}; left = new Set(); wave.levels = []; leaving = false; show('opening', t('opening'));
    const mine = new Turn({ context: pending ? { ...context, answer: true } : context, auto: !held, onAlone: () => { if (turn === mine && state === 'listening') says.textContent = t('alone'); }, onText: (heard) => { if (turn === mine) { words.value = heard; } }, onLevel: (level) => {
      if (turn !== mine) return; if (state === 'opening') { show('listening', holding ? t('letGo') : t('listening')); navigator.vibrate?.(12); } wave.add(level);
      // A tap, or hands free: the person has finished when they have been quiet for a while after saying something.
      if (holding) return; const enough = mine.loud > (pending ? 100 : 240);         // a yes is very short
      if (enough && mine.quiet > QUIET_MS) release(); else if (!free && !enough && mine.quiet > 7000) box.close();
      else if (free && !enough && mine.heard && mine.quiet > 1500) { mine.cancel(); again_(); }                                              // a knock, a cough
      else if (free && !mine.heard && mine.lived > RATE * 45) { mine.cancel(); idle += 1; if (idle > 5) endFree(true); else again_(); }
    } });
    turn = mine; mine.start(); mine.done.then((got) => { if (turn !== mine) return; idle = 0; if (got.kept) { kept(); return; } words.value = got.text; api.last = { waited_ms: Math.round(performance.now() - mine.stopped), heard_ms: got.heard_ms, read_ms: got.plan?.ms, text: got.text }; heard(got.plan, got.text); }, (error) => { if (turn === mine && error.name !== 'AbortError') wrong(error); });
  }
  /** Goes on listening with what was asked still on the screen. */
  function again_() { const asked = plan; listen({ hold: false }); if (asked) { plan = asked; draw(); } }
  /** No connection: it is on its way, and it will be seen among what waits. */
  async function kept() { toast(t('kept')); if (!free) { box.close(); return; } show('idle', t('kept')); await deviceVoice(t('kept')); if (open === api && free) listen({ hold: false }); }
  function release() { if (!turn || turn.over || turn.dead) return; if (leaving) { box.close(); return; } show('thinking', t('thinking')); turn.finish(); }
  function wrong(error) { show('error', ''); list.replaceChildren(el('div.paso', { 'data-mal': '' }, icon('x'), el('div', null, el('b', null, (error && error.message) || t('off'))))); if (free) endFree(true); }

  /** One word alone is the hardest thing to hear: a yes in Spanish is often written as if it were another language. It only counts after a question.
   *  A yes or a no is a word or two: «vale lo del seguro y la portada no» is another order. */
  const short = (key, text) => t(key).test(text) && text.trim().split(/\s+/).length <= (key === 'stop' ? 4 : 3);
  async function heard(got, text) {
    if (free && !String(text || '').trim()) { if (pending) plan = pending; again_(); return; }
    if (free && short('stop', text)) { endFree(); return; }
    if (free && pending && short('yes', text)) { plan = pending; pending = null; await run(); return; }
    if (free && pending && short('no', text)) { pending = null; show('idle', t('dropped')); listen({ hold: false }); return; }
    if (free && pending && text.trim().split(/\s+/).length < 3 && !got.steps.some((s) => s.ok && s.do !== 'ask')) { plan = pending; draw(); show('plan', t('yesOrNo')); await speak(t('yesOrNo')).catch(() => {}); if (open === api && free) again_(); return; }
    pending = null; plan = got; draw(); show('plan'); const steps = plan.steps;
    if (!plan.confirm) {
      const page = steps.filter((s) => s.ok && ['open', 'look', 'row', 'ask'].includes(s.do)); const here = steps.filter((s) => ['answer', 'missing'].includes(s.do) || !s.ok);
      if (!here.length && steps.length) { await run(); return; }
      if (page.length) await run({ stay: true });
    } else if (!free) yes.focus({ preventScroll: true });
    if (plan.say && (free || keep.get('aloud'))) { says.textContent = t('saying'); const mine = plan; await speak(plan.say).catch(() => {}); if (plan !== mine || open !== api) return; says.textContent = ''; }
    if (free) { if (plan.confirm && plan.ready) pending = plan; again_(); }
  }
  let pending = null;

  /** `at`: the step that was touched, to leave the keyboard where it was. */
  function draw(at = 0) {
    const many = plan.steps.filter((s) => s.ok && s.waits).length > 1;
    list.replaceChildren(...plan.steps.flatMap((s) => {
      if (s.do === 'answer') return [el('div.resp', null, both(s.title)), ...(s.lines || []).map((line) => el('button.h-fila', { type: 'button', onclick: () => { if (line.try) { const said = both(line.titles); words.value = said; read(said); } else if (line.uri || line.url) { box.close(); openThing(line.uri ? { uri: line.uri, title: line.title } : { url: line.url }); } } },
        el('b.h-crece', { ...(line.late ? { style: 'color:var(--hoard-peligro-tinta)' } : {}) }, line.titles ? both(line.titles) : line.title), el('small', null, both(line.detail))))];
      const pick = chosen[s.n]; const thing = pick === undefined ? s.with : s.others[pick]; const other = (s.others || []).map((x, i) => [x, i]).filter(([, i]) => i !== pick); const title = pick === undefined ? both(s.title) : both(s.title).replace(s.with?.title || '\u0000', thing.title);
      return [el('div.paso', { ...(s.ok ? {} : { 'data-mal': '' }), ...(left.has(s.n) ? { 'data-fuera': '' } : {}) },
        many && s.ok && s.waits ? el('input.h-cas', { type: 'checkbox', checked: !left.has(s.n), 'aria-label': title, 'data-n': String(s.n), onchange: (e) => { e.target.checked ? left.delete(s.n) : left.add(s.n); draw(s.n); } }) : icon(s.icon),
        el('div', null, el('b', null, title), both(s.detail) ? el('p', null, both(s.detail)) : null, other.length && s.ok ? el('div.otras', null, t('or'), other.slice(0, 3).map(([x, i]) => el('button.h-btn.h-btn-s', { type: 'button', title: x.app_name || '', onclick: () => { chosen[s.n] = i; draw(s.n); } }, x.title)), pick !== undefined ? el('button.h-btn.h-btn-s', { type: 'button', onclick: () => { delete chosen[s.n]; draw(s.n); } }, s.with.title) : null) : null))];
    }));
    const n = useful().length; yes.textContent = n > 1 ? t('doAll', n) : t('doIt'); yes.disabled = !n; yes.append(' ', el('kbd.h-tecl', null, lang() === 'es' ? 'Intro' : 'Enter'));
    if (at) (list.querySelector(`[data-n="${at}"]`) || yes).focus({ preventScroll: true });
  }

  /** What was typed or corrected by hand. */
  async function read(said) { if (!said.trim()) return; show('thinking', t('thinking')); try { const got = await hub('/read', { text: said, ...context, lang: lang() }); await heard(got.plan, said); } catch (error) { wrong(error); } }

  async function run({ stay = false } = {}) {
    const mine = plan; if (!mine) return; const changes = mine.steps.filter((s) => s.ok && !['open', 'look', 'row', 'ask', 'answer'].includes(s.do) && !left.has(s.n)); const page = mine.steps.filter((s) => s.ok && !left.has(s.n) && ['open', 'look', 'row', 'ask'].includes(s.do));
    let done = null;
    if (changes.length) { show('doing', t('doing')); try { done = await hub('/do', { plan: mine.id, steps: changes.map((s) => s.n), choose: chosen }); } catch (error) { wrong(error); return; } }
    if (!stay && !free) box.close();
    if (done) {
      for (const r of done.results) { if (r.job) kit.follow(r.job, r.title || ''); if (r.ask) toFaustus(context.selected, r.ask); }
      const said = both(done.said); if (said) toast(said, { bad: !done.ok, ms: 9000, actions: done.undo ? [{ title: t('undo'), run: () => hub('/undo', { plan: mine.id }).then((r) => { toast(both(r.said) || t('undone')); told(); }, (error) => toast(error.message, { bad: true })) }] : [] });
      told(); if (free) { show('idle', said); await speak(said).catch(() => {}); if (open === api) listen({ hold: false }); }
    }
    for (const s of page) {
      if (free && s.do === 'ask') {                                      // nobody is going to look at a panel: Faustus gets it and its answer waits with the rest
        const got = await hub('/ask', { text: s.text || mine.text, selected: context.selected }).catch((error) => ({ said: error.message })); const said = both(got.said); show('idle', said); await speak(said).catch(() => {}); continue;
      }
      const pick = chosen[s.n]; const thing = pick === undefined ? s.with : s.others[pick];
      if (s.do === 'row') rows.find((r) => r.id === (s.row || thing?.id || s.id))?.run?.();
      else if (s.do === 'ask') toFaustus((s.things || context.selected), s.text || mine.text);
      else if (s.do === 'look' && thing?.uri) preview({ uri: thing.uri, title: thing.title, type: thing.type });
      else if (thing?.uri) openThing(thing); else if (thing?.app || s.app) kit.openApp(thing?.app || s.app); else if (s.url || thing?.url) kit.goTo(kit.hub() + (s.url || thing.url));
    }
    if (free && !done && open === api) listen({ hold: false });
  }
  /** The pages that show what changed ask again. */
  function told() { window.hoardGestures?.tray?.refresh?.(); document.dispatchEvent(new CustomEvent('hoard-proposal-applied', { detail: { by: 'voice' } })); document.dispatchEvent(new CustomEvent('hoard-talk-done', { detail: { plan } })); }

  async function startFree() { free = true; freeKey.setAttribute('aria-pressed', 'true'); no.textContent = t('close'); try { lamp = await navigator.wakeLock?.request('screen'); } catch { lamp = null; } if (state === 'plan' && plan?.confirm) pending = plan; if (!turn || turn.settled) listen({ hold: false }); }
  function endFree(quiet = false) { free = false; pending = null; freeKey.setAttribute('aria-pressed', 'false'); turn?.cancel(); closeMic(true); lamp?.release?.().catch(() => {}); show(plan ? 'plan' : 'idle', quiet ? t('ended') : ''); if (!quiet) box.close(); }

  let typed = 0;
  words.addEventListener('focus', () => { if (state === 'listening' && !turn.over) return; if (state === 'plan') { yes.hidden = !plan?.confirm; } });
  words.addEventListener('input', () => { clearTimeout(typed); yes.disabled = true; typed = setTimeout(() => read(words.value), 650); });
  box.key = (e) => {
    const key = e.key.toLowerCase(); if ((e.ctrlKey || e.metaKey) && key === 'k') { e.preventDefault(); if (!e.repeat && state !== 'listening' && state !== 'opening') listen({ hold: true }); return; }
    if (key === 'enter' && !e.shiftKey && !e.isComposing) { const node = e.composedPath()[0]; if (node === words && state !== 'plan') { e.preventDefault(); clearTimeout(typed); read(words.value); } else if (state === 'plan' && plan?.confirm && !yes.disabled && !(node instanceof HTMLButtonElement && node !== yes)) { e.preventDefault(); run(); } else if (state === 'listening') { e.preventDefault(); release(); } }
  };
  holds(again, { start: (held) => listen({ hold: held }), end: () => release(), cancel: () => { turn?.cancel(); show('idle'); } });
  const api = { listen, release, get holding() { return holding; }, cancel: () => box.close(), leaving: (v) => { leaving = v; if (state === 'listening') says.textContent = t(v ? 'letGoCancel' : 'letGo'); }, read, get state() { return state; }, get plan() { return plan; }, last: null };
  open = api; if (text) { words.value = text; read(text); } else if (free) startFree(); else listen({ hold }); return api;
}
/** A page that has its own way to Faustus says so with `hoardGestures.ask`. */
const toFaustus = (things, text) => (window.hoardGestures?.ask || askFaustus)(things, text);
/** The window that is open, if there is one. */
export const talking = () => open;
/** Hands free: in the car or cooking. Talk, hear the answer, say yes or no. */
export function handsFree(on = true) { if (!on) { open?.cancel(); return null; } return talk({ free: true, hold: false }); }

// ------------------------------------------------------------------------------------------------------------ keys and buttons that talk

/** A button to hold: a short press starts too, and then it stops by itself when the person does. */
export function holds(button, { start, end, cancel }) {
  let from = null; let at = 0; let away = false;
  button.addEventListener('pointerdown', (e) => {
    if (e.button) return; e.preventDefault(); sound(); from = [e.clientX, e.clientY]; at = performance.now(); away = false; button.dataset.pulsada = ''; try { button.setPointerCapture(e.pointerId); } catch { /* a pointer that is gone */ } start(true);
  });
  button.addEventListener('pointermove', (e) => { if (!from) return; const far = Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 90; if (far !== away) { away = far; open?.leaving(far); } });
  const up = (e) => { if (!from) return; from = null; delete button.dataset.pulsada; if (e.type === 'pointercancel' || away) cancel(); else if (performance.now() - at < TAP_MS) start(false); else end(); };
  button.addEventListener('pointerup', up); button.addEventListener('pointercancel', up); button.addEventListener('contextmenu', (e) => e.preventDefault());
  button.addEventListener('keydown', (e) => { if ((e.key === 'Enter' || e.key === ' ') && !e.repeat) { e.preventDefault(); sound(); start(false); } });
}
const wired = new WeakSet();
/** Wire a button of a page: <button data-hoard-talk>. */
export function wire(button) { if (wired.has(button)) return; wired.add(button); button.style.touchAction = 'none'; if (!button.getAttribute('aria-label') && !button.textContent.trim()) button.setAttribute('aria-label', t('hold')); holds(button, { start: (hold) => talk({ hold }), end: () => open?.release(), cancel: () => open?.cancel() }); }

/** A button with a tap of its own that, held, talks: the tap goes on doing what it did. */
export function holdToTalk(button) {
  if (wired.has(button)) return; wired.add(button); button.setAttribute('aria-description', t('hold'));
  Object.assign(button.style, { touchAction: 'none', webkitUserSelect: 'none', userSelect: 'none', webkitTouchCallout: 'none' });
  let from = null; let wait = 0; let held = false; let out = false; let ended = -1e9;
  const move = (e) => {
    const far = Math.hypot(e.clientX - from[0], e.clientY - from[1]); if (!held) { if (far > 14) clearTimeout(wait); return; }
    if (far > 90 !== out) { out = far > 90; open?.leaving(out); }
  };
  const up = (e) => {
    clearTimeout(wait); removeEventListener('pointermove', move, true); removeEventListener('pointerup', up, true); removeEventListener('pointercancel', up, true); from = null; if (!held) return;
    held = false; ended = performance.now(); delete button.dataset.pulsada; if (e.type === 'pointercancel' || out) open?.cancel(); else open?.release();
  };
  button.addEventListener('pointerdown', (e) => {
    if (e.button || from) return; from = [e.clientX, e.clientY]; held = out = false;
    wait = setTimeout(() => { held = true; button.dataset.pulsada = ''; learnt(); talk({ hold: true }); }, 330);
    addEventListener('pointermove', move, true); addEventListener('pointerup', up, true); addEventListener('pointercancel', up, true);
  });
  button.addEventListener('click', (e) => { if (performance.now() - ended < 700) { e.preventDefault(); e.stopImmediatePropagation(); } }, true); button.addEventListener('contextmenu', (e) => e.preventDefault());
}
/** Whether it has been said is kept by the Hub (`told` of /api/talk): once for the person, not once per app or per browser. The cookie only saves asking again. */
const learnt = () => { if (document.cookie.includes('hoard-told=1')) return; document.cookie = 'hoard-told=1; path=/; max-age=31536000; SameSite=Lax'; hub('/told', {}).catch(() => {}); };
const CONTROL = 'a,button,input,select,textarea,label,summary,img,video,canvas,iframe,[role=button],[role=tab],[role=link],[role=option],[role=menuitem],[contenteditable=true]';
/** Whether nothing that is read or pressed is under that box. */
function clear(box) {
  if (box.left < 6 || box.top < 6 || box.right > innerWidth - 6 || box.bottom > innerHeight - 6) return false;
  const under = new Set(); const last = (from, to, step) => { const out = []; for (let v = from; v < to; v += step) out.push(v); return [...out, to]; };
  for (const y of last(box.top, box.bottom, 8)) for (const x of last(box.left, box.right, 10)) for (const node of document.elementsFromPoint(x, y)) under.add(node);
  for (const node of under) {
    if (node.localName === 'hoard-gestures' || node === document.documentElement) continue; if (node.closest(CONTROL) || (node.localName.includes('-') && node !== document.body)) return false;
    for (const text of node.childNodes) {
      if (text.nodeType !== 3 || !text.data.trim()) continue; const range = document.createRange(); range.selectNodeContents(text);
      if ([...range.getClientRects()].some((q) => q.width && q.left < box.right && q.right > box.left && q.top < box.bottom && q.bottom > box.top)) return false;
    }
  }
  return true;
}
/** Said once in a lifetime, for two seconds, and only where it covers nothing; if there is no such place, another page says it. */
async function hint(button) {
  if (document.hidden || open || document.cookie.includes('hoard-told=1')) return; const s = await hub('').catch(() => null); if (s?.told) learnt(); if (s?.told !== false || open || !button.getClientRects().length) return;
  const note = el('div.pista-voz.h-suelto', { role: 'status' }, icon(MIC), t('holdFaustus')); note.style.visibility = 'hidden'; kit.layer().append(note);
  const at = button.getBoundingClientRect(); const { width, height } = note.getBoundingClientRect(); const right = Math.min(at.right, innerWidth - 8);
  const place = [[right - width, at.top - height - 8], [at.left - width - 8, at.top + (at.height - height) / 2], [right - width, at.bottom + 8]].find(([x, y]) => clear({ left: x, top: y, right: x + width, bottom: y + height }));
  if (!place) { note.remove(); return; } Object.assign(note.style, { left: `${place[0]}px`, top: `${place[1]}px`, visibility: '' }); learnt();
  const end = () => { note.remove(); removeEventListener('pointerdown', end, true); removeEventListener('scroll', end, true); }; setTimeout(end, 2000); addEventListener('pointerdown', end, true); addEventListener('scroll', end, true);
}
/** On a phone there is no Ctrl K, and one thing floats at most: the button of Faustus. Held, it talks. A page with its own button for Faustus marks it with
 *  data-hoard-hold. */
export async function edge() {
  await styled; if (!(await canDictate())) return null; kit.dress(look);
  document.addEventListener('pointerdown', (e) => { const b = e.target.closest?.('[data-hoard-hold],.hoard-copilot-toggle'); if (b) holdToTalk(b); }, true);       // a page may draw its button again
  for (const b of document.querySelectorAll('[data-hoard-talk]')) if (b.dataset.hoardTalk !== 'on') { b.dataset.hoardTalk = 'on'; wire(b); }                 // from the first press, sliding away cancels
  const find = () => [...document.querySelectorAll('[data-hoard-hold],.hoard-copilot-toggle')].find((b) => b.getClientRects().length);
  let button = find(); for (let n = 0; !button && n < 20; n += 1) { await sleep(500); button = find(); } if (!button) return null;
  holdToTalk(button); if (![...document.querySelectorAll('[data-hoard-talk]')].some((b) => b.offsetParent)) setTimeout(() => hint(button), 900);
  return button;
}
addEventListener('keyup', (e) => { if (open?.holding && ['k', 'control', 'meta'].includes(e.key?.toLowerCase())) open.release(); }, true);
