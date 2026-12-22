// place.js — where the person left each thing, the same in every app (docs/commons/coming-back.md).
// Plain browser JavaScript, no dependencies and no build. gestures.js loads it in every page of the family, and
// hoard_link/fam_gestures.py and js/hoard-commons/fam-gestures.js serve it. hoard_link/ui/place.js is canonical;
// js/hoard-commons/place.js is its copy (scripts/sync_vendored.py).
//
// With no code at all, the thing a page is about (its address against x-family.open, or <meta name="hoard-thing">) is
// noted: when it was open and for how long. An app that says more gets more back:
//
//   import { track } from '/api/family/place.js';                                 // or window.hoardPlace.track
//   const stop = track('hoard://writer/chapter/7', {
//     title: 'El desván',
//     text: () => editor.getText(),            // from here come «the last thing you wrote» and what was left half done
//     where: () => 'La cocina',                // the part of it one is in, in words
//     view: () => ({ line: 212 }),             // whatever the app needs to go back there (JSON, 8 KB)
//     restore: (view, found, asked) => editor.goTo(view),   // on opening it again, before anything is touched; asked: «Go back there»
//     left: () => ['Revisar la fecha'],        // what is still to do, if the app knows it better
//   });
//   stop();                                    // on leaving the thing; hiding or closing the page saves it too
//
// <hoard-place uri="hoard://…"></hoard-place> says in a line, only when it has been two days or more (after="2"), what was
// done last and what was left, with «Go back there» and what was open beside it. In a page without the element the same
// is said once, as a notice.

const FAMILY = new URL('.', import.meta.url).pathname;                  // /api/family/
const HEADERS = { 'X-Hoard-Request': '1' };
const root = document.documentElement;
const es = () => (root.lang || navigator.language || 'es').toLowerCase().startsWith('es');
const tr = (a, b) => (es() ? a : b);
const both = (v) => (v && typeof v === 'object' ? v[es() ? 'es' : 'en'] ?? v.es ?? '' : String(v ?? ''));
const q = encodeURIComponent;
const MIN_S = 5;                       // less than this on a thing, without changing it, is passing by
const PAUSE_S = 60;                    // a longer silence is not being on it
const NEW_STAY_S = 1800;               // and after this one, what follows is another visit
const LONG = 600000;                   // a text longer than this is not compared
let info = null;
const known = () => (info ||= fetch(FAMILY + 'gestures/info', { credentials: 'same-origin', headers: HEADERS }).then((r) => (r.ok ? r.json() : {})).catch(() => ({})));
async function hub(path, body) {
  const base = (await known()).hub ?? FAMILY + 'hub';
  try {
    const r = await fetch(base + path, { credentials: 'same-origin', keepalive: Boolean(body), ...(body ? { method: 'POST', body: JSON.stringify(body) } : {}), headers: { ...HEADERS, ...(body ? { 'Content-Type': 'application/json' } : {}) } });
    const data = await r.json(); return data && typeof data === 'object' ? data : {};
  } catch { return {}; }
}

// ------------------------------------------------------------------------------------------------------------ what was done

const words = (s) => (s.match(/[\p{L}\p{N}]+/gu) || []).length;
/** What changed between two texts: how many words more or fewer, and the last sentence that was written or touched. */
export function changed(before, after) {
  if (before === after || typeof before !== 'string' || typeof after !== 'string') return null;
  if (before.length > LONG || after.length > LONG) return { words: words(after) - words(before) };
  let a = 0; const most = Math.min(before.length, after.length);
  while (a < most && before[a] === after[a]) a += 1;
  let z = 0; while (z < most - a && before[before.length - 1 - z] === after[after.length - 1 - z]) z += 1;
  const end = after.length - z; const written = after.slice(a, end);
  let from = end; const stop = /[.!?…\n]/;
  while (from > 0 && /\s|["»”)\]]/.test(after[from - 1])) from -= 1;      // to the last letter of what changed
  const last = from; if (from > 0) from -= 1;
  while (from > 0 && !stop.test(after[from - 1]) && last - from < 260) from -= 1;
  let to = last; while (to < after.length && !stop.test(after[to - 1] || '') && to - from < 260) to += 1;
  const quote = after.slice(from, to).replace(/^#+\s*/, '').replace(/\s+/g, ' ').trim();
  return { words: words(after) - words(before), quote: written.trim() || z ? quote : '' };
}
const MARKS = [/^\s*[-*]\s*\[ \]\s+(.{3,140})/, /\b(?:TODO|FIXME|PENDIENTE|FALTA|POR HACER)\b[:.\s-]+(.{3,140})/, /\[(?:…|\.\.\.|pendiente|completar|falta|to do|tbd)[:\s]*([^\]]{0,120})\]/i];
/** What a text says about itself that is still to do: open boxes, notes to oneself, headings with nothing under them. */
export function unfinished(text, most = 5) {
  if (typeof text !== 'string' || text.length > LONG) return [];
  const out = []; const lines = text.split('\n'); let heading = '';
  for (const raw of lines) {
    const line = raw.trim(); if (!line) continue;
    const title = /^#{1,4}\s+(.+)/.exec(line);
    if (title) { if (heading) out.push(tr(`Sin escribir: ${heading}`, `Not written yet: ${heading}`)); heading = title[1]; continue; }
    heading = '';
    for (const mark of MARKS) { const hit = mark.exec(line); if (hit) { out.push((hit[1] || line).replace(/[\]\s]+$/, '').slice(0, 140)); break; } }
    if (out.length >= most) break;
  }
  if (heading && out.length < most && lines.filter((l) => /^#{1,4}\s/.test(l.trim())).length > 1) out.push(tr(`Sin escribir: ${heading}`, `Not written yet: ${heading}`));
  return [...new Set(out)].slice(0, most);
}

// ------------------------------------------------------------------------------------------------------------ being on a thing

const open = new Map();                                                    // uri → the visit under way
let auto = null;                                                           // the one nobody declared
const read = (fn) => { try { return typeof fn === 'function' ? fn() : undefined; } catch { return undefined; } };

/** Start being on a thing. Returns the function that ends it. */
export function track(uri, options = {}) {
  if (!/^hoard:\/\/[^/]+\/[^/]+\/.+/.test(uri || '')) return () => {};
  open.get(uri)?.end();
  const visit = { uri, options, start: Date.now(), last: Date.now(), active: 0, before: null, said: '', timer: 0 };
  const text = () => { const v = read(options.text); return typeof v === 'string' ? v : null; };
  const settle = setTimeout(() => { if (visit.before === null) visit.before = text(); }, options.settle ?? 1200);   // once the app has painted it
  const body = () => {
    const after = text(); const did = options.did ? read(options.did) : visit.before !== null && after !== null ? changed(visit.before, after) : null;
    const left = options.left ? read(options.left) : after !== null ? unfinished(after) : [];
    return { uri, title: both(read(options.title) ?? options.title) || document.title, start: visit.start / 1000, end: visit.last / 1000, spent_s: Math.round(visit.active),
      ...(did ? { did: { ...did, ...(read(options.where) ? { where: String(read(options.where)).slice(0, 80) } : {}) } } : {}), left: Array.isArray(left) ? left : [], view: read(options.view), line: read(options.line) };
  };
  visit.save = () => {
    const now = body(); if (now.spent_s < MIN_S && !now.did) return;
    const said = JSON.stringify([now.did, now.left, now.view, Math.round(now.spent_s / 30)]); if (said === visit.said) return;
    visit.said = said; hub('/api/places', now);
  };
  visit.on = () => {
    const now = Date.now(); const gap = (now - visit.last) / 1000;
    if (gap > NEW_STAY_S) { visit.save(); Object.assign(visit, { start: now, active: 0, before: text(), said: '' }); } else visit.active += Math.min(gap, PAUSE_S);
    visit.last = now; visit.used = true;
  };
  visit.end = () => { clearTimeout(settle); clearInterval(visit.timer); visit.save(); if (open.get(uri) === visit) open.delete(uri); };
  visit.timer = setInterval(() => { if (!document.hidden) visit.save(); }, 45000);
  open.set(uri, visit); if (auto && auto !== visit && !options.auto) { auto.end(); auto = null; }
  card(uri).then((found) => {
    if (open.get(uri) !== visit) return; visit.card = found;
    let went = false;
    if (found.place?.view != null && typeof options.restore === 'function' && !visit.used && !options.stay) { try { options.restore(found.place.view, found); went = true; } catch (error) { console.warn('place', error); } }
    // Once the page has gone there: what is on screen then decides how it is said.
    if (options.tell !== false) setTimeout(() => { if (open.get(uri) === visit) tell(visit, found, went && alike(read(options.view), found.place.view)); }, options.settle ?? 700);
  });
  return visit.end;
}
for (const type of ['pointerdown', 'keydown', 'wheel', 'touchstart']) addEventListener(type, () => { for (const v of open.values()) v.on(); }, { passive: true, capture: true });
const saveAll = () => { for (const v of open.values()) v.save(); };
addEventListener('pagehide', saveAll); document.addEventListener('visibilitychange', () => { if (document.hidden) saveAll(); else for (const v of open.values()) v.last = Date.now(); });

/** Where a thing was left: what the Hub knows. */
const cards = new Map();
export function card(uri, fresh = false) {
  const kept = cards.get(uri); if (kept && !fresh && Date.now() - kept.at < 15000) return kept.value;
  const value = hub('/api/places?uri=' + q(uri)); cards.set(uri, { at: Date.now(), value }); return value;
}
/** Open it as it was, or only some of what was beside it. A phone has one page: it goes to the last one. */
const reopen = (uri, only) => { const g = window.hoardGestures; return hub('/api/places/open', { uri, ...(only ? { only } : {}), mode: g?.openMode?.() }).then((got) => { if (got?.url) g?.arrive?.(got); return got; }); };
/** Open what was beside it (and its conversation), not the thing itself: one is already on it. */
export async function beside(found) {
  const only = [...(found.beside || []).map((b) => b.uri), ...(found.chat ? [found.chat.uri] : [])];
  return reopen(found.uri, only);
}
/** Go back to where it was left, in the page that tracks it. */
export function back(uri, found) {
  const visit = open.get(uri); const view = (found || visit?.card)?.place?.view;
  document.dispatchEvent(new CustomEvent('hoard-place-back', { detail: { uri, view } }));
  if (view != null && visit?.options.restore) { visit.options.restore(view, found, true); return true; }
  return false;
}

// ------------------------------------------------------------------------------------------------------------ saying it

const ago = (days) => { const n = Math.round(days); return n < 14 ? tr(`Hace ${n} días`, `${n} days ago`) : n < 60 ? tr(`Hace ${Math.round(n / 7)} semanas`, `${Math.round(n / 7)} weeks ago`) : tr(`Hace ${Math.round(n / 30)} meses`, `${Math.round(n / 30)} months ago`); };
const lower = (s) => s.charAt(0).toLowerCase() + s.slice(1);
/** The sentences: what was last, what was left, what others changed since. Empty when there is nothing worth saying. */
export function sentences(found) {
  if (!found?.ok || !found.last) return null;
  const last = found.last.idle ? tr(`Estuviste aquí ${lower(ago(found.days))}.`, `You were here ${lower(ago(found.days))}.`) : `${ago(found.days)}: ${lower(both(found.last.text))}.`;
  const left = (found.left || []).slice(0, 3).map((x) => both(x.text)); const since = (found.since || []).slice(0, 2).map((x) => (x.by ? `${x.by}, ${lower(both(x.text))}` : both(x.text)));
  if (!left.length && !since.length && !found.last.quote && !(found.beside || []).length) return null;
  return { last, quote: found.last.quote || '', left: left.length ? tr('Te quedaba: ', 'Still to do: ') + left.join('; ') + '.' : '', since: since.length ? tr('Desde entonces: ', 'Since then: ') + since.join('; ') + '.' : '' };
}
const spoken = new Set();
/** The margin of the thing (`<hoard-related>`) is in view: it says it there. */
const inMargin = (uri) => [...document.querySelectorAll('hoard-related')].some((n) => { const r = n.getBoundingClientRect(); return (n.getAttribute('uri') || '').split('#')[0] === uri && r.height > 0 && r.width > 0 && r.top < innerHeight && r.bottom > 0; });
const alike = (a, b) => { const plain = (v) => JSON.stringify(v, (_k, x) => (typeof x === 'number' ? Math.round(x * 50) / 50 : x)); return plain(a) === plain(b); };
function tell(visit, found, there = false) {
  const said = sentences(found); const g = window.hoardGestures;
  if (!said || found.days < 2 || spoken.has(visit.uri) || document.querySelector(`hoard-place[uri="${CSS.escape(visit.uri)}"]`) || inMargin(visit.uri) || !g?.toast || g.off === true) return;
  const key = 'hoard-place.' + visit.uri; try { if (localStorage.getItem(key) === String(found.last.at)) return; localStorage.setItem(key, String(found.last.at)); } catch { /* once per page then */ }
  spoken.add(visit.uri);
  const actions = []; if (!there && found.place?.view != null && visit.options.restore) actions.push({ title: tr('Volver ahí', 'Go back there'), run: () => back(visit.uri, found) });
  if ((found.beside || []).length || found.chat) actions.push({ title: tr('Abrir lo de al lado', 'Open what was beside it'), run: () => beside(found) });
  g.toast([said.last, said.left || said.since].filter(Boolean).join(' '), { actions, ms: 14000, whole: true });
}

const STYLE = `:host{display:block;font:400 var(--hoard-f1,12.5px)/1.5 var(--hoard-font,"Radio Canada","Segoe UI",sans-serif);color:var(--hoard-tinta-2,#a9a69e)}:host([hidden]){display:none}
.c{display:flex;gap:4px 12px;align-items:baseline;flex-wrap:wrap;padding:8px 0}p{margin:0;flex:1 1 260px;min-width:0}b{font-weight:500;color:var(--hoard-tinta,#e9e6de)}q{display:block;quotes:none;font:italic 400 14px/1.5 var(--hoard-serif,Literata,Georgia,serif);color:var(--hoard-tinta,#e9e6de);margin:2px 0}
.b{display:flex;gap:4px;flex-wrap:wrap}button{font:inherit;font-weight:500;height:24px;padding:0 9px;border:0;border-radius:var(--hoard-r2,5px);cursor:pointer;color:var(--hoard-tinta,#e9e6de);background:var(--hoard-tecla,#3a3937);box-shadow:inset 0 1px 0 var(--hoard-filo,rgba(255,255,255,.12)),0 0 0 1px var(--hoard-borde,rgba(0,0,0,.4))}
button.x{background:none;box-shadow:none;color:var(--hoard-tinta-3,#85827a)}button:hover{background:var(--hoard-tecla-alta,#454441)}button:focus-visible{outline:2px solid var(--hoard-acento,#ecb84f);outline-offset:1px}ul{margin:0;padding:0;list-style:none;flex-basis:100%;display:flex;gap:2px 12px;flex-wrap:wrap}
li button{height:auto;padding:1px 0;background:none;box-shadow:none;color:var(--hoard-tinta-2,#a9a69e);text-align:left}li button:hover{background:none;color:var(--hoard-tinta,#e9e6de);text-decoration:underline}@media(max-width:600px){button{height:40px}}`;
class HoardPlace extends HTMLElement {
  static observedAttributes = ['uri', 'after'];
  connectedCallback() { this.draw(); }
  attributeChangedCallback() { if (this.isConnected) this.draw(); }
  async draw() {
    const uri = this.getAttribute('uri'); const shadow = this.shadowRoot || this.attachShadow({ mode: 'open' }); const turn = this.turn = (this.turn || 0) + 1; this.hidden = true; if (!uri || this.closedFor === uri) { shadow.replaceChildren(); return; }
    const found = await card(uri); const said = sentences(found); if (turn !== this.turn) return; shadow.replaceChildren(); const after = Number(this.getAttribute('after') ?? 2); if (!said || found.days < after) return;
    const make = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids.filter(Boolean)); return n; };
    const away = [...(found.beside || []), ...(found.chat ? [{ uri: found.chat.uri, title: found.chat.title || tr('La conversación', 'The conversation') }] : [])];
    const go = (list) => reopen(uri, list.map((x) => x.uri));
    const text = make('p', {}, make('b', { textContent: said.last }), said.quote && make('q', { textContent: said.quote }), [said.left, said.since].filter(Boolean).join(' ') && document.createTextNode(' ' + [said.left, said.since].filter(Boolean).join(' ')));
    const buttons = make('div', { className: 'b' }, open.has(uri) ? found.place?.view != null && make('button', { type: 'button', textContent: tr('Volver ahí', 'Go back there'), onclick: () => back(uri, found) }) : make('button', { type: 'button', textContent: away.length ? tr('Abrirlo como estaba', 'Open it as it was') : tr('Abrir', 'Open'), onclick: () => reopen(uri) }),
      away.length > 1 && open.has(uri) && make('button', { type: 'button', textContent: tr('Abrir lo de al lado', 'Open what was beside it'), onclick: () => go(away) }), after > 0 && make('button', { type: 'button', className: 'x', textContent: tr('Cerrar', 'Close'), onclick: () => { this.closedFor = uri; this.hidden = true; } }));
    const list = away.length && make('ul', { ariaLabel: tr('Lo que tenías al lado', 'What was beside it') }, ...away.map((x) => make('li', {}, make('button', { type: 'button', textContent: x.title, onclick: () => go([x]) }))));
    shadow.append(make('style', { textContent: STYLE }), make('div', { className: 'c' }, text, buttons, list)); this.hidden = false;
  }
}
if (!customElements.get('hoard-place')) customElements.define('hoard-place', HoardPlace);

// ------------------------------------------------------------------------------------------------------------ pages that say nothing

function follow() {
  const g = window.hoardGestures; const page = typeof g?.page === 'function' ? g.page() : null; const uri = page?.uri || '';
  if ([...open.values()].some((v) => !v.options.auto)) return;                                   // the app tells it itself
  if (auto?.uri === uri) return; auto?.end(); auto = null;
  if (uri) { track(uri, { auto: true, title: () => page.title || document.title, view: () => ({ href: location.pathname + location.search + location.hash, scroll: Math.round(scrollY) }) }); auto = open.get(uri) || null; }
}
const api = { track, card, back, beside, changed, unfinished, sentences };
window.hoardPlace = Object.assign(window.hoardPlace || {}, api);
export default api;
known().then((who) => { if (!who.app || who.app === 'hub' || root.dataset.hoardPlace === 'off') return; follow(); setInterval(follow, 2000); });
