// compare-wave.js: how <hoard-compare> shows two sounds. The two waves are laid one over the other moment by moment (what one of
// them does not have leaves a gap), and the ear jumps from one to the other at the same point. What is told of them is worked out in
// compare-sound.js, in a worker. hoard_link/ui/compare-wave.js is canonical; js/hoard-commons/compare-wave.js is its copy.
import { kit } from './gestures.js';

const { clock, el, icon, lang } = kit;
const say = (es, en) => (lang() === 'es' ? es : en);
const RATE = 8000;

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
.so{display:flex;flex-direction:column;height:100%;min-height:250px;user-select:none}
.so .on{flex:1;min-height:170px;position:relative;overflow:hidden;cursor:text;touch-action:pan-y;outline-offset:-2px}.so .on canvas{position:absolute;inset:0;width:100%;height:100%}
.so .zz{position:absolute;top:0;bottom:0;min-width:5px;border-radius:2px;background:var(--hoard-acento-velo);cursor:pointer}.so .zz.fuera{background:var(--hoard-peligro-velo)}.so .zz.no{background:var(--hoard-pasar)}.so .zz.aqui{outline:2px solid var(--hoard-acento);outline-offset:-1px}
.so .cz{position:absolute;top:0;bottom:0;width:2px;margin-left:-1px;background:var(--hoard-acento);pointer-events:none}
.so .et{top:8px}.so .et.b{top:auto;bottom:8px}.so .et[data-suena]{background:var(--hoard-acento);color:var(--hoard-sobre-acento)}
.so .ma{display:flex;align-items:center;gap:10px;padding:8px 12px;flex:none;flex-wrap:wrap;border-top:1px solid var(--hoard-linea)}.so .ma .t{color:var(--hoard-tinta-2);font-variant-numeric:tabular-nums}.so .ma label{display:flex;gap:6px;align-items:center;color:var(--hoard-tinta-2);cursor:pointer}
:host(:not([data-alto])) .so{height:320px}.es .so .kbd-no{display:none}
`);

let worker = null; let tickets = 0; const waiting = new Map();
/** The arithmetic apart from the page, or here when workers are not to be had. */
async function measured(a, b) {
  if (worker !== false) try {
    if (!worker) { worker = new Worker(new URL('compare-sound.js', import.meta.url), { type: 'module' }); worker.onmessage = ({ data }) => { const job = waiting.get(data.id); waiting.delete(data.id); if (data.error) job?.no(new Error(data.error)); else job?.yes(data.result); }; worker.onerror = () => { for (const job of waiting.values()) job.no(new Error('worker')); waiting.clear(); worker = false; }; }
    return await new Promise((yes, no) => { const id = (tickets += 1); waiting.set(id, { yes, no }); worker.postMessage({ id, a, b }); });
  } catch { /* below */ }
  return (await import(new URL('compare-sound.js', import.meta.url).href)).compareSamples(a, b);
}

/** One channel at 8 kHz of a sound file, and the file in the hand, to jump about in it. */
export async function samplesOf(src) {
  const got = await fetch(src, { credentials: 'same-origin' }); if (!got.ok) throw new Error('HTTP ' + got.status); const Offline = window.OfflineAudioContext || window.webkitOfflineAudioContext; const file = await got.blob();
  const sound = await new Offline(1, 1, RATE).decodeAudioData(await file.arrayBuffer()); const out = new Float32Array(sound.length); for (let c = 0; c < sound.numberOfChannels; c += 1) { const one = sound.getChannelData(c); for (let i = 0; i < one.length; i += 1) out[i] += one[i] / sound.numberOfChannels; } return { samples: out, url: URL.createObjectURL(file) };
}

export function install({ loaders, pairers, painters, sheets }) {
  if (painters.audio) return; sheets.push(sheet);
  loaders.audio = async (block) => (block.samples || !block.src || block.lost ? block : { ...block, ...(await samplesOf(block.src)) });
  pairers.audio = async (x, y) => (x.samples && y.samples ? { ...y, against: await measured(x.samples, y.samples) } : y);
  painters.audio = { views: [], paint };
}

function paint(ctx) {
  const { hop, A, B, peaks, seconds, gain } = ctx.part.plan; const cols = A.length; const players = [ctx.x, ctx.y].map((b) => { const a = new Audio(); a.preload = 'auto'; a.src = b.url || b.src; return a; });
  // every column of the drawing is a moment of each; where one has nothing it stays where it was
  const at = [A, B].map((list) => { const out = new Int32Array(cols); let last = 0; for (let k = 0; k < cols; k += 1) { if (list[k] >= 0) last = list[k]; out[k] = last; } return out; });
  const colOf = (side, t) => { const f = t / hop; const list = at[side]; let [lo, hi] = [0, cols - 1]; while (lo < hi) { const m = (lo + hi) >> 1; if (list[m] >= Math.floor(f)) hi = m; else lo = m + 1; } while (lo < cols - 1 && (side ? B : A)[lo] < 0) lo += 1; return Math.min(cols, lo + (f - Math.floor(f))); };
  const timeAt = (side, c) => Math.min(seconds[side], (at[side][Math.max(0, Math.min(cols - 1, Math.floor(c)))] + (c - Math.floor(c))) * hop); let on = 1; let head = 0; let view = [0, cols]; let frame = 0; let level = Math.abs(gain) >= 1.5;
  const canvas = el('canvas'); const line = el('div.cz'); const tags = [el('span.et', { style: 'left:10px' }, ctx.names[0]), el('span.et.b', { style: 'left:10px' }, ctx.names[1])]; const box = el('div.on', { tabindex: '0', role: 'slider', 'aria-label': say('Dónde suena', 'Where it plays'), 'aria-valuemin': '0', 'aria-valuemax': String(Math.round(seconds[1])) }, canvas, line, ...tags);
  const zones = ctx.changes.filter((c) => c.at).map((c) => { const from = Math.min(c.at[0][1] > c.at[0][0] ? colOf(0, c.at[0][0]) : Infinity, c.at[1][1] > c.at[1][0] ? colOf(1, c.at[1][0]) : Infinity); const to = Math.max(c.at[0][1] > c.at[0][0] ? colOf(0, c.at[0][1]) : 0, c.at[1][1] > c.at[1][0] ? colOf(1, c.at[1][1]) : 0); const node = el('div.zz' + (c.op === 'remove' ? '.fuera' : ''), { 'data-c': c.id }); box.insertBefore(node, line); return { c, from, to: Math.max(to, from + 1), node }; });
  const play = el('button.h-btn.h-btn-i', { type: 'button', onclick: () => toggle() }, icon('play')); const time = el('span.t', null, ''); const which = el('div.h-seg', { role: 'group' }, ctx.names.map((name, k) => el('button', { type: 'button', onclick: () => listen(k) }, name)));
  const even = Math.abs(gain) >= 1.5 ? el('label', null, el('input', { type: 'checkbox', checked: true, onchange: (e) => { level = e.target.checked; volume(); } }), say('Mismo volumen', 'Same volume')) : null;
  const volume = () => players.forEach((p, k) => { p.volume = level && (gain > 0) === (k === 1) ? 10 ** (-Math.abs(gain) / 20) : 1; });
  const draw = () => {
    const w = box.clientWidth; const h = box.clientHeight; if (!w || !h) return; const k = Math.min(2, devicePixelRatio || 1); canvas.width = Math.round(w * k); canvas.height = Math.round(h * k); const g = canvas.getContext('2d'); g.scale(k, k); const css = getComputedStyle(box); const ink = (n) => css.getPropertyValue('--hoard-' + n).trim();
    const half = h / 2; const step = 3; const span = (view[1] - view[0]) / w; const top = Math.max(0.02, ...peaks.map((p) => p.reduce((m, v) => Math.max(m, v), 0))); g.fillStyle = ink('linea'); g.fillRect(0, half, w, 1);
    for (const side of [0, 1]) { const list = side ? B : A; const mid = side ? half + half / 2 : half / 2; g.fillStyle = ink(side === on ? 'tinta-2' : 'tinta-off'); for (let x = 0; x < w; x += step) { const from = Math.max(0, Math.floor(view[0] + x * span)); const to = Math.min(cols, Math.max(from + 1, Math.ceil(view[0] + (x + step) * span))); let v = -1; for (let c = from; c < to; c += 1) if (list[c] >= 0) v = Math.max(v, peaks[side][list[c]] || 0); if (v < 0) { g.globalAlpha = 0.5; g.fillRect(x, mid, step, 1); g.globalAlpha = 1; continue; } const y = Math.max(1, (v / top) * (half - 34)); g.fillRect(x, mid - y / 2, step - 1, y); } }
    g.font = `11px ${css.fontFamily}`; g.fillStyle = ink('tinta-3'); const long = (view[1] - view[0]) * hop; const tick = [0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300, 600, 1200].find((s) => long / s < w / 74) || 3600; for (const side of [0, 1]) for (let s = tick; s < seconds[side]; s += tick) { const x = (colOf(side, s) - view[0]) / span; if (x > 74 && x < w - 20) { g.fillRect(x, side ? h - 5 : 0, 1, 5); g.fillText(clock(s), x + 4, side ? h - 6 : 13); } }
    for (const z of zones) { const [l, r] = [(z.from - view[0]) / span, (z.to - view[0]) / span]; z.node.hidden = r < 0 || l > w; z.node.style.left = l + 'px'; z.node.style.width = Math.max(5, r - l) + 'px'; } tell();
  };
  const tell = () => {
    const x = ((head - view[0]) / (view[1] - view[0])) * box.clientWidth; line.style.left = x + 'px'; line.hidden = x < -1 || x > box.clientWidth + 1; const t = timeAt(on, head); time.textContent = `${clock(t)} / ${clock(seconds[on])}`; box.setAttribute('aria-valuenow', String(Math.round(t))); box.setAttribute('aria-valuetext', clock(t));
    tags.forEach((n, k) => n.toggleAttribute('data-suena', k === on)); [...which.children].forEach((n, k) => n.setAttribute('aria-pressed', String(k === on)));
  };
  const loop = () => { head = colOf(on, players[on].currentTime); if (head > view[1] || head < view[0]) { const w = view[1] - view[0]; view = [Math.max(0, Math.min(cols - w, head - w * 0.1)), 0]; view[1] = view[0] + w; draw(); } tell(); if (!players[on].paused) frame = requestAnimationFrame(loop); };
  const state = () => { const going = !players[on].paused; play.replaceChildren(icon(going ? 'pause' : 'play')); play.setAttribute('aria-label', going ? say('Parar', 'Pause') : say('Escuchar', 'Play')); play.title = say('Espacio', 'Space'); cancelAnimationFrame(frame); if (going) loop(); };
  const seek = (c) => { head = Math.max(0, Math.min(cols, c)); players[on].currentTime = timeAt(on, head); tell(); }; const toggle = () => { if (players[on].paused) players[on].play().catch(() => {}); else players[on].pause(); };
  /** The other one from the same moment, without a stop. */
  const listen = (k) => { if (k === on) return; const going = !players[on].paused; const old = players[on]; on = k; players[k].currentTime = timeAt(k, head); if (going) players[k].play().then(() => old.pause(), () => {}); else old.pause(); draw(); state(); };
  for (const p of players) for (const type of ['play', 'pause', 'ended']) p.addEventListener(type, state);
  const pointed = (e) => { const r = box.getBoundingClientRect(); return view[0] + ((e.clientX - r.left) / r.width) * (view[1] - view[0]); }; let pulling = false; box.addEventListener('pointerdown', (e) => { if (e.button) return; pulling = true; seek(pointed(e)); }); box.addEventListener('pointermove', (e) => { if (pulling && e.buttons) seek(pointed(e)); else pulling = false; }); box.addEventListener('pointerup', () => { pulling = false; });
  const zoom = (by, c) => { const w = Math.max(3 / hop, Math.min(cols, (view[1] - view[0]) * by)); const f = (c - view[0]) / (view[1] - view[0]); const from = Math.max(0, Math.min(cols - w, c - f * w)); view = [from, from + w]; draw(); };
  box.addEventListener('wheel', (e) => { if (!e.ctrlKey && view[1] - view[0] >= cols && e.deltaY > 0) return; e.preventDefault(); if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) { const w = view[1] - view[0]; const from = Math.max(0, Math.min(cols - w, view[0] + (e.deltaX / box.clientWidth) * w)); view = [from, from + w]; draw(); } else zoom(Math.exp(e.deltaY * 0.0016), pointed(e)); }, { passive: false });
  ctx.box.append(el('div.so', null, box, el('div.ma', null, play, which, el('kbd.h-tecl.kbd-no', { title: say('Pasar de una a otra', 'From one to the other') }, 'B'), time, el('span', { style: 'flex:1' }), even))); const size = new ResizeObserver(draw); size.observe(box); volume(); state(); draw();
  return {
    go(c) {
      const z = c && zones.find((q) => q.c === c); if (!z) return; const w = view[1] - view[0]; if (z.from < view[0] || z.to > view[1] || (z.to - z.from) / w < 0.05) { const wide = Math.min(cols, Math.max((z.to - z.from) * 5, 8 / hop)); const from = Math.max(0, Math.min(cols - wide, (z.from + z.to) / 2 - wide / 2)); view = [from, from + wide]; draw(); }
      if (head < z.from - 2 / hop || head > z.to) { if (c.op === 'remove') listen(0); else if (c.op === 'add') listen(1); seek(Math.max(0, z.from - 1 / hop)); }
    },
    key(e) {
      if (e.key === ' ') { toggle(); return true; } if (e.key.toLowerCase() === 'b') { listen(1 - on); return true; } if (/^Arrow(Left|Right)$/.test(e.key)) { seek(head + ((e.key === 'ArrowLeft' ? -1 : 1) * (e.shiftKey ? 10 : 2)) / hop); return true; }
      if (e.key === '+' || e.key === '-') { zoom(e.key === '+' ? 0.6 : 1.6, head); return true; } if (e.key === '0') { view = [0, cols]; draw(); return true; } return false;
    },
    stop() { cancelAnimationFrame(frame); size.disconnect(); for (const p of players) { p.pause(); p.removeAttribute('src'); } },
  };
}
