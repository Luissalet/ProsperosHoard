// modelq.js — the page's side of the model's queue (docs/commons/model-queue.md).
// Plain browser JavaScript, no dependencies and no build. gestures.js loads it in every page of the family;
// hoard_link/fam_gestures.py and js/hoard-commons/fam-gestures.js serve it. hoard_link/ui/modelq.js is canonical;
// js/hoard-commons/modelq.js is its copy (scripts/sync_vendored.py).
//
// Two things, with no code in the app:
//
// 1. What the page asks its own server just after a click, a key or something said out loud goes with a turn (X-Hoard-Turn): somebody asked for it
//    and is waiting. What it asks on its own goes without one. The queue lets the first ones in ahead of everything else.
// 2. When one of those has to wait, the page says so in a line: «Tercero, 40 s», with a way to stop it.
//
// An app that has a better place for the line puts it there: <hoard-wait></hoard-wait> for whatever this page waits for, or
// <hoard-wait task="chapter-summary"></hoard-wait> for one function, also when it runs in the background. The element is empty
// and takes no room while nothing waits. window.hoardModel = {turn, waits, cancel}.

const FAMILY = new URL('.', import.meta.url).pathname;                  // /api/family/
const WAITS = FAMILY + 'model/waits'; const CANCEL = FAMILY + 'model/cancel';
const GESTURE_MS = 8000;               // what is asked later than this after touching the page was not asked by touching it
const TURN_MS = 60000;                 // the same turn while the person goes on; then another one
const LOOK_MS = 1000;                  // how often the line is looked at while there is something in it
const QUIET_MS = 900;                  // what is answered before this has not waited
const root = document.documentElement;
const es = () => (root.lang || navigator.language || 'es').toLowerCase().startsWith('es');
const tr = (a, b) => (es() ? a : b);

// ------------------------------------------------------------------------------------------------------------ the turn

let app = ''; let touched = 0; let turn = { id: '', at: 0 };
const mine = new Set();
fetch(FAMILY + 'gestures/info', { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : {})).then((d) => { app = String(d.app || '').toLowerCase().replace(/[^a-z0-9_-]+/g, '-').slice(0, 40); }).catch(() => {});
for (const type of ['pointerdown', 'keydown', 'drop', 'paste']) addEventListener(type, (e) => { if (e.isTrusted && !(type === 'keydown' && /^(Shift|Control|Alt|Meta|Tab|Escape)$/.test(e.key))) touched = Date.now(); }, { capture: true, passive: true });
addEventListener('hoard-heard', () => { touched = Date.now(); });      // voice.js: with the hands free there is no click, and somebody has just spoken
/** The turn of the person in front, or '' when what is happening is not theirs. */
export function current() {
  const now = Date.now(); if (now - touched > GESTURE_MS) return '';
  if (!turn.id || now - turn.at > TURN_MS) {
    const rand = Array.from(crypto.getRandomValues(new Uint8Array(4)), (b) => b.toString(16).padStart(2, '0')).join('');
    turn = { id: `page.${app || 'app'}.${Math.floor(now / 1000)}.${rand}`, at: now }; mine.add(turn.id); if (mine.size > 40) mine.delete(mine.values().next().value);
  }
  return turn.id;
}

// ------------------------------------------------------------------------------------------------------------ what the page asks

const ours = (url) => { try { const u = new URL(url, location.href); return u.origin === location.origin && u.pathname.startsWith('/api/') && (!u.pathname.startsWith(FAMILY) || u.pathname.startsWith(FAMILY + 'hub/')) && !/\/(events|stream|health)$/.test(u.pathname); } catch { return false; } };
const pending = new Map(); let n = 0;
function begin(id) { const key = ++n; pending.set(key, Date.now()); setTimeout(look, QUIET_MS, id); return key; }
function end(key, method) { pending.delete(key); if (method !== 'GET') { after = Date.now() + 6000; setTimeout(look, 1200); } }      // a job it left running may be the one that waits
const plain = window.fetch;
if (!plain.hoardTurn) {
  const marked = function (input, init) {
    let id = ''; let method = 'GET'; let key = 0;
    try {
      const asked = typeof input === 'object' && input !== null && 'url' in input; method = String(init?.method || (asked && input.method) || 'GET').toUpperCase();
      if (ours(asked ? input.url : input) && (id = current())) {
        const headers = new Headers(init?.headers || (asked ? input.headers : undefined)); if (!headers.has('X-Hoard-Turn')) headers.set('X-Hoard-Turn', id);
        init = { ...init, headers }; key = begin(id);
      }
    } catch { /* it goes as it was */ }
    const answer = plain.call(this === undefined ? window : this, input, init);
    // An answer that comes in pieces goes on being waited for until its first piece.
    if (key) answer.then((r) => { if (/event-stream|ndjson/.test(r.headers.get('content-type') || '')) { after = Date.now() + 120000; } end(key, method); }, () => end(key, method));
    return answer;
  };
  marked.hoardTurn = true; window.fetch = marked;
  const X = window.XMLHttpRequest?.prototype;
  if (X) {
    const { open, send } = X;
    X.open = function (method, url, ...rest) { this.__turn = { method: String(method).toUpperCase(), ours: ours(url) }; return open.call(this, method, url, ...rest); };
    X.send = function (data) {
      const id = this.__turn?.ours && current();
      if (id) { try { this.setRequestHeader('X-Hoard-Turn', id); const key = begin(id); const { method } = this.__turn; this.addEventListener('loadend', () => end(key, method)); } catch { /* it goes as it was */ } }
      return send.call(this, data);
    };
  }
}

// ------------------------------------------------------------------------------------------------------------ what waits

let rows = []; let timer = 0; let after = 0; let none = false; const spots = new Set(); const hushed = new Set();
const waiting = (r) => r.state !== 'running' && (r.es || r.en);
const text = (r) => (es() ? r.es || r.en : r.en || r.es);
const longest = () => Math.max(0, ...[...pending.values()].map((t) => Date.now() - t));
let asking = false;                   // on a slow line every answer is late: one question about it at a time, or they are all of the line
async function look() {
  clearTimeout(timer); if (none || asking) return;
  const due = longest() >= QUIET_MS || Date.now() < after || rows.length || spots.size;
  if (!due) return;
  if (!document.hidden) {
    asking = true;
    try {
      const r = await plain.call(window, WAITS, { credentials: 'same-origin', headers: { 'X-Hoard-Request': '1', 'X-Hoard-Passive': '1' } });
      if (r.status === 404) { none = true; rows = []; } else if (r.ok) rows = ((await r.json()).waits || []).filter(waiting);
    } catch { rows = []; } finally { asking = false; }
    draw();
  }
  clearTimeout(timer); const busy = rows.length || pending.size || Date.now() < after;
  if (busy || spots.size) timer = setTimeout(look, busy ? LOOK_MS : 5000);
}
document.addEventListener('visibilitychange', () => { if (!document.hidden) look(); });
/** The calls of this app that are waiting now. */
export const waits = () => rows.map((r) => ({ ...r }));
/** Stops one of them, also in the server. */
export async function cancel(ticket) {
  rows = rows.filter((r) => r.ticket !== ticket); draw();
  const r = await plain.call(window, CANCEL, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Hoard-Request': '1' }, body: JSON.stringify({ ticket }) }).catch(() => null); look(); return Boolean(r?.ok);
}

// ------------------------------------------------------------------------------------------------------------ where it is said

let note = null; let shown = '';
function draw() {
  const placed = new Set(); for (const spot of spots) for (const t of spot.show(rows)) placed.add(t);
  // With no place of its own, a notice, and only for what somebody in this page asked for.
  const row = rows.find((r) => mine.has(r.turn) && !placed.has(r.ticket) && !hushed.has(r.ticket)); const g = window.hoardGestures;
  if (!row || typeof g?.toast !== 'function') { if (note) { note.close(); note = null; shown = ''; } return; }
  const said = (row.title ? row.title + '. ' : '') + text(row); const actions = [{ title: { es: 'Cancelar', en: 'Cancel' }, run: () => cancel(row.ticket) }];
  if (note && !note.node.isConnected && shown) { hushed.add(shown.split('\n')[0]); note = null; shown = ''; return; }          // the person closed it
  const key = `${row.ticket}\n${said}`; if (key === shown) return; shown = key;
  if (note) note.update({ text: said, actions, ms: 0 }); else note = g.toast(said, { actions, ms: 0 });
}

const sheet = new CSSStyleSheet();
sheet.replaceSync(`:host{display:inline-flex;align-items:center;gap:8px;font:400 var(--hoard-f1,12.5px)/1.5 var(--hoard-font,system-ui,sans-serif);color:var(--hoard-tinta-2,inherit);font-variant-numeric:tabular-nums}:host([hidden]){display:none}
button{font:inherit;font-weight:500;height:24px;padding:0 9px;border:0;border-radius:var(--hoard-r2,5px);cursor:pointer;color:var(--hoard-tinta,#ececee);background:var(--hoard-tecla,#3a3a3d);box-shadow:inset 0 1px 0 var(--hoard-filo,rgba(255,255,255,.12)),0 0 0 1px var(--hoard-borde,rgba(0,0,0,.4))}
button:hover{background:var(--hoard-tecla-alta,#46464a)}button:focus-visible{outline:2px solid var(--hoard-acento,#8a8a90);outline-offset:1px}@media(max-width:600px){button{height:40px}}`);
class HoardWait extends HTMLElement {
  #said = document.createElement('span'); #stop = document.createElement('button'); #ticket = '';
  constructor() {
    super(); const shadow = this.attachShadow({ mode: 'open' }); shadow.adoptedStyleSheets = [sheet]; shadow.append(this.#said, this.#stop); this.#stop.type = 'button';
    this.#said.setAttribute('role', 'status'); this.#stop.addEventListener('click', () => cancel(this.#ticket)); 
  }
  connectedCallback() { this.hidden = true; spots.add(this); look(); }
  disconnectedCallback() { spots.delete(this); }
  /** The tickets it is telling of. */
  show(list) {
    const task = this.getAttribute('task'); const own = list.filter((r) => (task ? r.task === task : mine.has(r.turn))); const r = own[0];
    this.hidden = !r; if (!r) { this.#ticket = ''; return []; }
    this.#ticket = r.ticket; const said = text(r) + (own.length > 1 ? tr(` y ${own.length - 1} más`, ` and ${own.length - 1} more`) : ''); if (this.#said.textContent !== said) this.#said.textContent = said;
    this.#stop.textContent = tr('Cancelar', 'Cancel'); return own.map((x) => x.ticket);
  }
}
if (!customElements.get('hoard-wait')) customElements.define('hoard-wait', HoardWait);

const api = { turn: current, waits, cancel };
window.hoardModel = Object.assign(window.hoardModel || {}, api);
export default api;
