// compare-film.js: how <hoard-compare> shows two videos: their shots paired in a strip, the one of before over the one of now, and the two
// playing at the same moment of the same shot, side by side, with a curtain or one in place of the other (B). The Hub says which shot is which
// (hoard_link/hub/compare_film.py). hoard_link/ui/compare-film.js is canonical; js/hoard-commons/compare-film.js is its copy.
import { kit } from './gestures.js';

const { ask, clock, el, icon, lang } = kit;
const say = (es, en) => (lang() === 'es' ? es : en);

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
.fl{display:flex;flex-direction:column;height:100%;min-height:420px}:host(:not([data-alto])) .fl{height:min(80vh,640px)}
.fl .es2{flex:1;min-height:160px;position:relative;background:var(--hoard-pozo);display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:1px;overflow:hidden}.fl .es2>div{position:relative;min-width:0;min-height:0}.fl .es2 video{position:absolute;inset:0;width:100%;height:100%;object-fit:contain;display:block}
.fl .es2.uno{grid-template-columns:minmax(0,1fr)}.fl .es2.uno>div{grid-area:1/1}.fl .es2.uno>div:last-of-type{z-index:1}.fl .es2 .falta video{opacity:.14}.fl .es2 .aviso{position:absolute;inset:0;display:none;place-items:center;color:var(--hoard-tinta-3)}.fl .es2 .falta .aviso{display:grid}
.fl .es2.salta>div{visibility:hidden}.fl .es2.salta>div[data-suena]{visibility:visible}
.fl .mano{position:absolute;top:0;bottom:0;z-index:2;width:44px;margin-left:-22px;cursor:ew-resize;border:0;background:none;padding:0;touch-action:none}.fl .mano::before{content:"";position:absolute;left:21px;top:0;bottom:0;width:2px;background:var(--hoard-acento)}
.fl .et[data-suena]{background:var(--hoard-acento);color:var(--hoard-sobre-acento)}
.fl .ti{height:18px;flex:none;position:relative;cursor:pointer;background:var(--hoard-base);border-top:1px solid var(--hoard-linea);touch-action:none}.fl .ti i{position:absolute;top:6px;height:6px;background:var(--hoard-tecla);border-radius:1px}.fl .ti i.entra,.fl .ti i.cambia,.fl .ti i.mueve{background:var(--hoard-acento-bajo)}.fl .ti i.fuera{background:var(--hoard-quitado)}.fl .ti b{position:absolute;top:0;bottom:0;width:2px;margin-left:-1px;background:var(--hoard-acento)}
.fl .ma{display:flex;align-items:center;gap:10px;padding:6px 12px;flex:none;flex-wrap:wrap}.fl .ma .t{color:var(--hoard-tinta-2);font-variant-numeric:tabular-nums}
.fl .tira{display:grid;grid-auto-flow:column;grid-auto-columns:max-content;grid-template-rows:auto auto 18px;gap:4px 6px;overflow-x:auto;flex:none;padding:8px 12px;border-top:1px solid var(--hoard-linea);scrollbar-width:thin;scrollbar-color:var(--hoard-tecla-alta) transparent}
.fl .pz{grid-row:1/4;display:grid;grid-template-rows:subgrid;cursor:pointer;border-radius:3px;outline-offset:3px;justify-items:center}.fl .pz>div{width:80px;height:45px;border-radius:2px;background:var(--hoard-pozo) center/contain no-repeat;box-shadow:0 0 0 1px var(--hoard-linea)}.fl .pz>div.nada{background:none;box-shadow:inset 0 0 0 1px var(--hoard-linea-suave)}
.fl .pz span{font-size:var(--hoard-f0);line-height:16px;color:var(--hoard-tinta-3);max-width:84px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.fl .pz:not(.igual) span{color:var(--hoard-tinta)}.fl .pz.igual>div{opacity:.5}.fl .pz.entra>div:last-of-type,.fl .pz.cambia>div:last-of-type,.fl .pz.mueve>div:last-of-type{box-shadow:0 0 0 2px var(--hoard-acento)}.fl .pz.fuera>div:first-of-type{box-shadow:0 0 0 2px var(--hoard-quitado)}
.fl .pz.no>div{filter:grayscale(1)}.fl .pz[aria-current=true],.fl .pz.aqui{outline:2px solid var(--hoard-acento)}.es .fl .pz>div{width:64px;height:36px}.es .fl .kbd-no{display:none}.es .fl .es2:not(.uno){grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr) minmax(0,1fr)}
`);
const fileOf = (src) => { const at = String(src || '').indexOf('/api/things/asset'); return at < 0 ? '' : String(src).slice(at); };

export function install({ pairers, painters, sheets }) {
  if (painters.video) return; sheets.push(sheet);
  pairers.video = async (x, y) => {
    if (x.lost || y.lost || y.against || !fileOf(x.src) || !fileOf(y.src)) return y; const got = await ask(`/api/compare/film?before=${encodeURIComponent(fileOf(x.src))}&after=${encodeURIComponent(fileOf(y.src))}`);
    return { ...y, against: { changes: got.changes, clauses: got.clauses, measures: got.measures, plan: { pairs: got.pairs, shots: got.shots, seconds: got.seconds } } };
  };
  painters.video = { views: [['sides', 'sides'], ['curtain', 'curtain'], ['one', 'one']], paint };
}

function paint(ctx) {
  const { pairs, shots, seconds } = ctx.part.plan; const { view } = ctx; const films = [ctx.x, ctx.y].map((b) => el('video', { src: b.src, preload: 'auto', playsinline: true, muted: true, ...(b.poster ? { poster: b.poster } : {}) })); films.forEach((v) => { v.muted = true; });
  const seats = films.map((v, k) => el('div', null, v, el('div.aviso', null, k ? say('Este plano ya no está', 'This shot is out') : say('Este plano no estaba', 'This shot was not there')))); const tags = ctx.names.map((name, k) => el('span.et', { style: `${k && view !== 'one' ? 'right' : 'left'}:10px;z-index:3` }, name));
  const stage = el('div.es2' + (view === 'sides' ? '' : '.uno') + (view === 'one' ? '.salta' : ''), null, ...seats, ...tags); if (view === 'sides') { seats[0].append(tags[0]); seats[1].append(tags[1]); } const hand = el('button.mano', { type: 'button', role: 'slider', 'aria-label': say('Cortina', 'Curtain') }); let curtain = 0.5; if (view === 'curtain') stage.append(hand);
  let on = 1; let frame = 0; let now = null; const shotOf = (k, n) => (n >= 0 ? shots[k][n].at : null); const side = (p, k) => (k ? p.j : p.i);
  const pairAt = (k, t) => pairs.find((p) => { const s = shotOf(k, side(p, k)); return s && t >= s[0] - 0.001 && t < s[1]; }) || [...pairs].reverse().find((p) => side(p, k) >= 0 && shotOf(k, side(p, k))[0] <= t) || pairs[0];
  /** The same moment of the same shot in the other one; null when that shot is only in one. */
  const other = (k, t) => { const p = pairAt(k, t); const [mine, its] = [shotOf(k, side(p, k)), shotOf(1 - k, side(p, 1 - k))]; if (!mine || !its) return null; const at = its[0] + (t - mine[0]) + (k ? p.off : -p.off); return Math.max(its[0], Math.min(its[1] - 0.05, at)); };
  const kind = (p) => (!p.changes.length ? 'igual' : p.i < 0 ? 'entra' : p.j < 0 ? 'fuera' : p.changes.some((c) => c.op === 'move') ? 'mueve' : 'cambia'); const said = (p) => { const long = p.changes.find((c) => c.how === 'length'); if (p.i < 0 || p.j < 0) return String(Math.max(p.i, p.j) + 1); if (long) return `${p.j + 1}, ${long.delta > 0 ? '+' : '−'}${String(Math.abs(long.delta)).replace('.', lang() === 'es' ? ',' : '.')} s`; return p.changes.some((c) => c.op === 'move') ? `${p.i + 1} → ${p.j + 1}` : String(p.j + 1); };
  const idOf = (p) => (ctx.changes.find((c) => c.pair && c.pair[0] === p.i && c.pair[1] === p.j) || {}).id; const cells = new Map(); const thumb = (k, n) => el('div' + (n < 0 ? '.nada' : ''), { style: n < 0 ? null : `background-image:url(${shots[k][n].picture})` });
  const strip = el('div.tira', null, pairs.map((p) => { const id = idOf(p); const node = el('div.pz.' + kind(p), { role: 'button', tabindex: '0', ...(id ? { 'data-c': id } : {}), onclick: () => jump(p), onkeydown: (e) => { if (e.key === 'Enter') node.click(); } }, thumb(0, p.i), thumb(1, p.j), el('span', null, said(p))); cells.set(p, node); return node; }));
  const head = el('b'); const line = el('div.ti', { role: 'slider', tabindex: '0', 'aria-label': say('Dónde va', 'Where it is'), 'aria-valuemin': '0' }); const lay = () => { const total = seconds[on] || 1; line.replaceChildren(...pairs.filter((p) => side(p, on) >= 0).map((p) => { const s = shotOf(on, side(p, on)); return el('i.' + kind(p), { style: `left:${(s[0] / total) * 100}%;width:calc(${((s[1] - s[0]) / total) * 100}% - 1px)` }); }), head); line.setAttribute('aria-valuemax', String(Math.round(total))); };
  const play = el('button.h-btn.h-btn-i', { type: 'button', onclick: () => toggle() }); const time = el('span.t'); const which = el('div.h-seg', { role: 'group' }, ctx.names.map((name, k) => el('button', { type: 'button', onclick: () => listen(k) }, name)));
  const place = () => { if (view !== 'curtain') return; const w = stage.clientWidth; seats[1].style.clipPath = `inset(0 0 0 ${curtain * w}px)`; hand.style.left = curtain * w + 'px'; };
  const tell = () => {
    const t = films[on].currentTime; head.style.left = `${(t / (seconds[on] || 1)) * 100}%`; time.textContent = `${clock(t)} / ${clock(seconds[on])}`; line.setAttribute('aria-valuetext', clock(t)); const p = pairAt(on, t); if (p !== now) { now = p; for (const [q, node] of cells) node.setAttribute('aria-current', String(q === p)); const node = cells.get(p); strip.scrollTo({ left: node.offsetLeft - strip.clientWidth / 2 + node.clientWidth / 2 }); }
    const to = other(on, t); const them = films[1 - on]; seats[1 - on].classList.toggle('falta', to === null); if (to === null) { if (!them.paused) them.pause(); return; } const playing = !films[on].paused; if (Math.abs(them.currentTime - to) > (playing ? 0.18 : 0.02) && !them.seeking) them.currentTime = to; if (playing && them.paused) them.play().catch(() => {}); else if (!playing && !them.paused) them.pause();
  };
  const loop = () => { tell(); if (!films[on].paused) frame = requestAnimationFrame(loop); }; const state = () => { const going = !films[on].paused; play.replaceChildren(icon(going ? 'pause' : 'play')); play.setAttribute('aria-label', going ? say('Parar', 'Pause') : say('Ver', 'Play')); play.title = say('Espacio', 'Space'); cancelAnimationFrame(frame); if (going) loop(); else tell(); };
  const dress = () => { films.forEach((v, k) => { v.muted = k !== on; }); seats.forEach((n, k) => n.toggleAttribute('data-suena', k === on)); tags.forEach((n, k) => { n.toggleAttribute('data-suena', k === on); if (view === 'one') n.hidden = k !== on; }); [...which.children].forEach((n, k) => n.setAttribute('aria-pressed', String(k === on))); lay(); };
  const seek = (t) => { films[on].currentTime = Math.max(0, Math.min((seconds[on] || 1) - 0.05, t)); }; const toggle = () => { if (films[on].paused) films[on].play().catch(() => {}); else films[on].pause(); };
  const listen = (k) => { if (k === on) return; const going = !films[on].paused; const to = other(on, films[on].currentTime); films[on].pause(); on = k; if (to !== null) films[k].currentTime = to; seats[k].classList.remove('falta'); dress(); if (going) films[k].play().catch(() => {}); state(); };
  function jump(p) { if (side(p, on) < 0) listen(1 - on); const s = shotOf(on, side(p, on)); if (s) seek(s[0] + 0.05); }
  for (const v of films) { for (const type of ['play', 'pause', 'ended', 'loadedmetadata']) v.addEventListener(type, () => state()); v.addEventListener('seeked', () => { if (v === films[on]) tell(); }); }
  const pull = (e) => { const r = line.getBoundingClientRect(); seek(((e.clientX - r.left) / r.width) * seconds[on]); }; line.addEventListener('pointerdown', (e) => { line.setPointerCapture(e.pointerId); pull(e); line.onpointermove = pull; }); line.addEventListener('pointerup', () => { line.onpointermove = null; });
  hand.addEventListener('pointerdown', (e) => { hand.setPointerCapture(e.pointerId); hand.onpointermove = (m) => { const r = stage.getBoundingClientRect(); curtain = Math.max(0, Math.min(1, (m.clientX - r.left) / r.width)); place(); }; }); hand.addEventListener('pointerup', () => { hand.onpointermove = null; }); stage.addEventListener('click', (e) => { if (e.target !== hand) toggle(); });
  ctx.box.append(el('div.fl', null, stage, line, el('div.ma', null, play, which, el('kbd.h-tecl.kbd-no', { title: say('Pasar de uno a otro', 'From one to the other') }, 'B'), time), strip)); const size = new ResizeObserver(place); size.observe(stage); dress(); place(); state(); const first = pairs.find((p) => p.changes.length); if (first) films[on].addEventListener('loadedmetadata', () => jump(first), { once: true });
  return {
    go(c) { const p = c && c.pair && pairs.find((q) => q.i === c.pair[0] && q.j === c.pair[1]); if (p) jump(p); else if (c && c.at) { const r = c.at[on]; if (r) seek(Math.max(0, r[0] - 1)); } },
    key(e) {
      if (e.key === ' ') { toggle(); return true; } if (e.key.toLowerCase() === 'b') { listen(1 - on); return true; } if (/^Arrow(Left|Right)$/.test(e.key)) { const s = e.key === 'ArrowLeft' ? -1 : 1; if (view === 'curtain' && e.target === hand) { curtain = Math.max(0, Math.min(1, curtain + s * 0.03)); place(); } else seek(films[on].currentTime + s * (e.shiftKey ? 5 : 1)); return true; } return false;
    },
    stop() { cancelAnimationFrame(frame); size.disconnect(); for (const v of films) { v.pause(); v.removeAttribute('src'); v.load(); } },
  };
}
