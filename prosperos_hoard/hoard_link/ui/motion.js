// motion.js — how things move in the family (docs/commons/motion.md). Plain browser JavaScript, no dependencies and no
// build. gestures.js loads it; a page of an app imports it from /api/family/motion.js or takes hoardGestures.motion.
// hoard_link/ui/motion.js is canonical; js/hoard-commons/motion.js is its copy (scripts/sync_vendored.py).
//
//   flip(find, change)      what stays on the page travels from where it was to where it is
//   fly(source, a, b)       a copy of what `source` shows goes from one box to another, over everything
//   leave(node, how)        a row that has been decided: 'keep' sinks into the page, 'discard' is withdrawn
//   enter(node)             it comes back, or arrives, by the same way
//   fuse(piece, how)        a change in a text: kept, it melts into it; discarded, it closes; 'undo' opens it again
//   working(key, promise)   the key stays down, with its lamp on, for as long as the work takes
//   sink(key)               a key that was not pressed with the pointer goes down all the same
//   view(change)            one view for another, with the browser's own transition where it has one
//   patch(node, html)       writes only what is different, so what stays can be seen to change
//
// None of them delays anything: the page is changed first and drawn moving later, focus and keys are never held, and a
// second call takes over from wherever the first one was. With less motion asked for, or a hidden page, they only change it.

const doc = document;
export const CURVE = 'cubic-bezier(.2,.8,.2,1)';
export const LIGHT = 90; export const CLOSE = 150; export const MOVE = 200; export const COOL = 500;
const quiet = matchMedia('(prefers-reduced-motion: reduce)');
/** Nobody asked for motion, or nobody is looking. */
export const still = () => quiet.matches || doc.hidden;

const box = (node) => { const r = node && node.isConnected ? node.getBoundingClientRect() : null; return r && r.width > 1 && r.height > 1 ? r : null; };
const seen = (r) => Boolean(r && r.right > 0 && r.bottom > 0 && r.left < innerWidth && r.top < innerHeight);
/** Seen, or so close that it is seen arriving. */
const near = (r) => Boolean(r && r.right > -innerWidth && r.bottom > -innerHeight && r.left < innerWidth * 2 && r.top < innerHeight * 2);
/** The box of a node when it can be seen, and nothing otherwise. */
export const boxOf = (node) => { const r = box(node); return seen(r) ? r : null; };
const ours = (node, id) => node.getAnimations().filter((a) => a.id === id);
/** How a box laid out as `b` is drawn where `a` is, without touching the transform the page may have on it. */
const pose = (a, b, size) => ({ translate: `${(a.left + a.width / 2 - b.left - b.width / 2).toFixed(2)}px ${(a.top + a.height / 2 - b.top - b.height / 2).toFixed(2)}px`, ...(size ? { scale: `${(a.width / b.width).toFixed(4)} ${(a.height / b.height).toFixed(4)}` } : {}) });

// ------------------------------------------------------------------------------------------------------------ what stays travels

/** flip(() => list.children, () => { change the page }, {key, size, ms, born, was}). `find` is asked before and after; what is in
 *  both goes from one place to the other, what is new appears, what is gone is gone. `key` names a node when the page makes new ones;
 *  `was` gives the name of what a new one takes over from, and it starts there. With `cross: false`, for rows of text, what would go
 *  across the others (from one column to the other, a line up) comes out in its new place instead. */
export function flip(find, change, { key = (n) => n, size = false, ms = MOVE, born = false, was = null, cross = true } = {}) {
  if (still()) return change();
  const before = new Map(); for (const n of find()) { const r = box(n); if (near(r)) before.set(key(n), r); }
  const play = () => {
    const now = [...find()]; for (const n of now) for (const a of ours(n, 'hoard-flip')) a.cancel();
    const after = now.map((n) => [n, box(n)]);
    for (const [n, b] of after) {
      if (!b) continue; const a = before.get(key(n)) || (was && before.get(was(n)));
      if (!a) { if (born && seen(b)) n.animate([{ opacity: 0 }, { opacity: 1 }], { duration: LIGHT * 1.5, easing: 'linear', id: 'hoard-flip' }); continue; }
      if (!seen(b) && !seen(a)) continue;
      if (Math.abs(a.left - b.left) < 0.5 && Math.abs(a.top - b.top) < 0.5 && (!size || (Math.abs(a.width - b.width) < 0.5 && Math.abs(a.height - b.height) < 0.5))) continue;
      if (!cross && Math.abs(a.left - b.left) > 4 && Math.abs(a.top - b.top) > 4) { n.animate([{ opacity: 0 }, { opacity: 1 }], { duration: LIGHT, delay: LIGHT, easing: 'linear', fill: 'backwards', id: 'hoard-flip' }); continue; }
      n.animate([pose(a, b, size), { translate: '0px 0px', ...(size ? { scale: '1 1' } : {}) }], { duration: ms, easing: CURVE, id: 'hoard-flip' });
    }
  };
  const out = change(); if (out && typeof out.then === 'function') return out.then((v) => { play(); return v; });
  play(); return out;
}

/** The picture inside a node: what is recognised of a thing, and what travels. */
export function pictureIn(node) {
  if (!node) return null; const is = (n) => /^(IMG|CANVAS|VIDEO)$/.test(n.tagName) || n.hasAttribute('data-hoard-painted');
  if (is(node)) return node; for (const n of node.querySelectorAll('[data-hoard-painted],img,canvas,video')) if (boxOf(n) && n.getBoundingClientRect().width >= 14) return n;
  return null;
}
/** A copy of a node that shows the same and does nothing: with its shadow, without its names. */
function copy(node) {
  if (node.nodeType !== 1) return node.cloneNode(true);
  const out = node.localName.includes('-') ? doc.createElement('div') : node.cloneNode(false);
  if (out.localName !== node.localName) { out.className = node.className; out.style.cssText = node.style.cssText; }
  for (const name of ['id', 'data-hoard-thing', 'data-uri', 'tabindex', 'name', 'draggable']) out.removeAttribute(name);
  if (node.localName === 'img') { out.loading = 'eager'; out.decoding = 'sync'; }
  if (node.localName === 'canvas') { try { node.shot?.(); out.getContext('2d').drawImage(node, 0, 0); } catch { /* it cannot be read: an empty box */ } }
  if (node.localName === 'video') { const shot = doc.createElement('canvas'); shot.width = node.videoWidth || 2; shot.height = node.videoHeight || 2; shot.style.cssText = 'width:100%;height:100%;object-fit:cover'; try { shot.getContext('2d').drawImage(node, 0, 0); } catch { /* same */ } return shot; }
  if (node.shadowRoot && !out.shadowRoot) { try { const s = out.attachShadow({ mode: 'open' }); s.adoptedStyleSheets = node.shadowRoot.adoptedStyleSheets; s.append(...[...node.shadowRoot.childNodes].map(copy)); } catch { /* this tag takes none */ } }
  out.append(...[...node.childNodes].map(copy));
  return out;
}

/** fly(source, a, b, {layer, ms, plain, back, bare}): a copy of `source`, seen in box `a`, that will go to box `b`. It is given back
 *  as {node, box, to(box, {ms, fade, then}), end()}: `to` sends it somewhere from wherever it is, `end` takes it away. */
export function fly(source, a, b, { layer = doc.body, ms = MOVE, plain = false, back = false, bare = false, over = 0, z = 2147483000 } = {}) {
  const grown = /^(IMG|CANVAS|VIDEO)$/.test(source.tagName) && b && b.width > a.width ? b : null;      // a picture is laid out as large as it will be seen; the rest, as the page has it, which may show it scaled
  const w = Math.max(2, grown?.width || source.offsetWidth || a.width); const h = Math.max(2, grown?.height || source.offsetHeight || a.height);
  const node = doc.createElement('div'); node.inert = true; node.setAttribute('aria-hidden', 'true'); node.dataset.hoardVuela = '';
  node.style.cssText = `position:fixed;left:0;top:0;width:${w}px;height:${h}px;margin:0;z-index:${z};pointer-events:none;transform-origin:0 0;overflow:hidden;border-radius:2px;contain:strict${bare ? '' : ';box-shadow:0 1px 2px rgba(0,0,0,.45),0 0 0 1px rgba(0,0,0,.35)'}`;
  const css = getComputedStyle(source); const ink = copy(source); Object.assign(ink.style, { width: '100%', height: '100%', margin: '0', position: 'absolute', inset: '0', display: css.display.startsWith('inline') ? 'block' : css.display, transform: 'none', objectFit: css.objectFit }); node.append(ink); layer.append(node); if (bare) { const frame = ink.shadowRoot?.querySelector('.pq'); if (frame) frame.style.background = 'none'; }      // the piece on its own, without its box
  const at = (q) => `translate(${q.left.toFixed(2)}px,${q.top.toFixed(2)}px) scale(${(q.width / w).toFixed(4)},${(q.height / h).toFixed(4)})`;
  let gone = false; const end = () => { if (gone) return; gone = true; node.remove(); };
  // With `plain` the sheet changes its proportions on the way and what is written on it does not: it grows evenly, wherever it is sent.
  let even = null; const evenly = (p, q, time) => {
    const [sx, sy, tx, ty] = [p.width / w, p.height / h, q.width / w, q.height / h]; const was = even;
    even = ink.animate(Array.from({ length: 9 }, (_, i) => { const x = sx + (tx - sx) * i / 8, y = sy + (ty - sy) * i / 8, u = Math.min(x, y); return { scale: `${(u / x).toFixed(4)} ${(u / y).toFixed(4)}` }; }), { duration: time, easing: CURVE, fill: 'both' }); was?.cancel();
  };
  const flight = {
    node, get box() { return node.getBoundingClientRect(); }, end,
    to(q, { ms: time = ms, fade = 0, then = end } = {}) {
      if (plain) evenly(flight.last ? flight.box : a, q, time);
      const go = node.animate({ transform: at(q) }, { duration: time, easing: CURVE, fill: 'forwards' });
      if (fade) node.animate({ opacity: 0 }, { duration: Math.max(1, time - time * (1 - fade)) + over, delay: time * (1 - fade), easing: 'linear', fill: 'forwards' });
      let told = false; const done = () => { if (told || flight.last !== go) return; told = true; then(); }; flight.last = go; go.addEventListener('finish', done); go.addEventListener('cancel', done); setTimeout(done, time + over + 120);
      return go;
    },
  };
  node.style.transform = at(a);
  if (plain) { ink.style.transformOrigin = '0 0'; node.style.background = plain === true ? 'var(--hoard-alza,#2a2a29)' : plain; if (back) ink.animate([{ opacity: 0 }, { opacity: 1 }], { duration: ms * 0.6, easing: 'linear', fill: 'both' }); }      // going back it takes over from the real one
  return flight;
}

// ------------------------------------------------------------------------------------------------------------ deciding

/** leave(row, 'keep' | 'discard' | 'gone', {to, below, remove, z}): the row is out of the page when this returns; what is seen of
 *  it is covered by what comes up from below, at the same pace, so one text is never drawn over another. `to`: the node (or a
 *  function that gives it) where a kept thing now lives; its picture goes there. */
export function leave(row, how = 'gone', { to = null, below = null, remove = () => row.remove(), z = 60 } = {}) {
  const r = boxOf(row); if (still() || !r) { remove(); return; }
  const ghost = fly(row, r, r, { layer: row.parentElement?.closest('dialog,[popover]') || row.ownerDocument.body, z }); ghost.node.style.boxShadow = 'none'; ghost.node.style.borderRadius = '0';
  const where = () => (typeof to === 'function' ? to() : to) || null; const aim = how === 'keep' && where(); const picture = aim && boxOf(aim) && pictureIn(row); const from = picture && boxOf(picture);
  const flight = from && fly(picture, from, boxOf(aim), { ms: 220, bare: !/[1-9]/.test(getComputedStyle(aim).backgroundColor) });      // a thing without a box of its own flies without one
  const after = []; if (!below) for (let n = row.nextElementSibling; n; n = n.nextElementSibling) after.push(n); const rest = below || (() => after);      // told before it goes: once out, it has nobody below
  const next = rest().map(box).find(Boolean); const by = !next ? '' : Math.abs(next.top - r.bottom) < 4 && Math.abs(next.left - r.left) < 4 ? 'inset(0 0 100% 0)' : Math.abs(next.left - r.right) < 4 && Math.abs(next.top - r.top) < 4 ? 'inset(0 100% 0 0)' : '';      // from below or from its side; if nothing comes to cover it, it goes out
  let place = null, target = null;      // where it lives is asked for once the page is as it will be
  flip(rest, () => { remove(); for (const n of rest()) for (const a of ours(n, 'hoard-flip')) a.cancel(); place = flight && where(); target = boxOf(place); }, { cross: false });
  let held = null; if (flight) { if (target) land(flight, target, place, (h) => { held = h; }); else flight.end(); }
  const g = ghost.node; const shutting = g.animate(by ? { clipPath: ['inset(0)', by] } : { opacity: [1, 0] }, { duration: by ? MOVE : LIGHT, easing: by ? CURVE : 'linear', fill: 'forwards' });
  if (how === 'keep') { const lit = getComputedStyle(place || doc.body).getPropertyValue('--hoard-acento').trim() || '#ecb84f'; g.animate({ backgroundColor: [`color-mix(in srgb,${lit} 26%,transparent)`, 'transparent'] }, { duration: MOVE, easing: 'linear' }); }      // the same light as when it lands
  if (how === 'discard') g.animate({ translate: ['0px 0px', '-24px 0px'], opacity: [1, 0] }, { duration: 130, easing: 'cubic-bezier(.3,0,.8,.5)', fill: 'forwards' });
  shutting.onfinish = shutting.oncancel = ghost.end; setTimeout(ghost.end, MOVE + 160);
  return () => { ghost.end(); flight?.end(); held?.remove(); };      // it could not be: nothing of it is left in sight
}
/** A kept thing reaches its place, which lights up and cools down. The place still shows what there was: what has landed stays on it
 *  until its new picture is drawn, or a moment. */
function land(flight, target, place, tell) {
  flight.to(target, { then: () => {
    glow(place); const ink = flight.node.firstChild; if (!ink || !place.isConnected || getComputedStyle(place).position === 'static') return flight.end();
    const held = doc.createElement('div'); held.dataset.queda = ''; held.inert = true; held.setAttribute('aria-hidden', 'true'); held.style.cssText = `position:absolute;inset:0;z-index:1;overflow:hidden;border-radius:inherit;pointer-events:none;background:${getComputedStyle(place).backgroundColor}`;
    held.append(ink); const under = [...place.children]; const veil = under.map((n) => n.animate({ opacity: 0 }, { duration: 1, fill: 'forwards' })); place.append(held); tell(held); flight.end();
    let off = false; const away = () => { if (off) return; off = true; watch.disconnect(); clearTimeout(late); veil.forEach((v) => v.cancel()); held.animate({ opacity: [1, 0] }, { duration: CLOSE, easing: 'linear', fill: 'forwards' }).onfinish = () => held.remove(); };
    const watch = new MutationObserver(away); for (const n of [place, ...[...place.querySelectorAll('*')].map((x) => !held.contains(x) && x.shadowRoot).filter(Boolean)]) watch.observe(n, { childList: true, subtree: true }); const late = setTimeout(away, 1600);
  } });
}
/** The light of something that has just been done: at once, and out in half a second. */
export function glow(node, { ms = COOL } = {}) {
  if (still() || !node) return; const c = getComputedStyle(node).getPropertyValue('--hoard-acento').trim() || '#ecb84f';
  node.animate([{ boxShadow: `0 0 0 1.5px ${c},0 0 6px color-mix(in srgb,${c} 32%,transparent)` }, { boxShadow: `0 0 0 1.5px color-mix(in srgb,${c} 0%,transparent),0 0 6px transparent` }], { duration: ms, easing: 'cubic-bezier(.3,0,.6,1)', id: 'hoard-glow' });
}
/** enter(row): a row that comes back opens the gap it left, and what is below makes room. Call it with the row already in the page. */
export function enter(row, { below = null } = {}) {
  const r = boxOf(row); if (still() || !r) return; const next = []; for (let n = row.nextElementSibling; n; n = n.nextElementSibling) next.push(n);
  for (const n of below ? below() : next) n.animate([{ translate: `0px ${-r.height}px` }, { translate: '0px 0px' }], { duration: MOVE, easing: CURVE, id: 'hoard-flip' });
  row.animate([{ opacity: 0, clipPath: 'inset(0 0 100% 0)' }, { opacity: 1, clipPath: 'inset(0)' }], { duration: MOVE, easing: CURVE });
}

const SHUT = 'cubic-bezier(.25,.65,.35,1)';
/** Closes (or opens) a run of text word by word, so the rest of the paragraph comes to it as if somebody had erased it: it works the
 *  same in one line or in five. A long one (more than 60 words) just fades. Controls close as one piece. */
function shut(n, { ms = 150, open = false } = {}) {
  const o = { duration: ms, easing: SHUT, fill: 'both' }; const way = (full, none) => (open ? [none, full] : [full, none]);
  const plain = n.childNodes.length === 1 && n.firstChild.nodeType === 3; const parts = plain ? n.textContent.split(/(\s+)/).filter(Boolean) : [];
  if (plain && parts.length > 120) return [n.animate(way({ opacity: 1 }, { opacity: 0 }), { ...o, duration: LIGHT, easing: 'linear' })];
  const css = getComputedStyle(n); const margins = { marginLeft: css.marginLeft, marginRight: css.marginRight }; const gone = { marginLeft: '0px', marginRight: '0px' };
  if (!plain) {
    const w = n.getBoundingClientRect().width; Object.assign(n.style, { display: css.display.replace(/^inline$/, 'inline-block'), overflow: 'clip', whiteSpace: 'nowrap' }); for (const c of n.children) c.style.flexWrap = 'nowrap';
    return [n.animate(way({ maxWidth: `${w + 0.5}px`, opacity: 1, ...margins }, { maxWidth: '0px', opacity: 0, ...gone }), o)];
  }
  const words = []; n.replaceChildren(...parts.map((w) => { if (!w.trim()) return doc.createTextNode(w); const x = doc.createElement('span'); x.textContent = w; words.push(x); return x; }));
  const gap = doc.createElement('span'); gap.textContent = '\u00a0'; n.append(gap); const space = gap.getBoundingClientRect().width; gap.remove();      // the spaces between the words close too
  const wide = words.map((x) => x.getBoundingClientRect().width); for (const x of words) Object.assign(x.style, { display: 'inline-block', overflow: 'clip', whiteSpace: 'pre', textDecoration: 'inherit' });
  return [n.animate(way({ wordSpacing: '0px', opacity: 1, ...margins }, { wordSpacing: `${-space}px`, opacity: 0, ...gone }), o), ...words.map((x, i) => x.animate(way({ maxWidth: `${wide[i] + 0.5}px` }, { maxWidth: '0px' }), o))];
}
/** Words that have just become part of a text, losing their light. `gone`: how long ago it was. */
export function cool(n, gone = 0) {
  if (still() || !n) return; const s = getComputedStyle(n); const lit = s.getPropertyValue('--lit').trim() || s.getPropertyValue('--hoard-acento').trim() || '#ecb84f'; const mix = (p) => `color-mix(in srgb,${lit} ${p}%,transparent)`;
  n.animate([{ background: mix(46), boxShadow: `0 1px 0 ${lit}` }, { background: mix(40), boxShadow: `0 1px 0 ${mix(80)}`, offset: 0.16 }, { background: mix(0), boxShadow: `0 1px 0 ${mix(0)}` }], { duration: COOL, delay: -gone, easing: 'cubic-bezier(.3,0,.5,1)', fill: 'both' });
}
/** fuse({out: [nodes that go], stay: [nodes that remain], rest: [controls that go]}, 'keep' | 'discard' | 'undo').
 *  Resolves when it has been seen. `keep`: what goes is what there was, what stays is the new text, which cools down into
 *  the page. `discard`: what goes is the new text and what there was gets its ink back. `undo`: the same way, backwards. */
export function fuse({ out = [], stay = [], rest = [] }, how = 'keep') {
  if (still()) return Promise.resolve();
  const all = []; const back = how === 'undo';
  for (const n of rest) all.push(...shut(n, { ms: 130, open: back }));
  for (const n of out) all.push(...shut(n, { ms: how === 'discard' ? 130 : CLOSE, open: back }));
  for (const n of stay) {
    const s = getComputedStyle(n); if (parseFloat(s.marginLeft)) all.push(n.animate(back ? [{ marginLeft: '0px' }, { marginLeft: s.marginLeft }] : [{ marginLeft: s.marginLeft }, { marginLeft: '0px' }], { duration: 130, easing: SHUT, fill: 'both' }));
    if (how === 'keep') cool(n);
    else if (how === 'discard') all.push(n.animate([{ color: 'var(--out,var(--hoard-quitado))', textDecorationColor: 'currentColor' }, { color: 'inherit', textDecorationColor: 'transparent' }], { duration: CLOSE, easing: 'linear', fill: 'both' }));
  }
  return Promise.all(all.map((a) => a.finished.catch(() => {}))).then(() => {});
}

// ------------------------------------------------------------------------------------------------------------ keys

/** A key pressed with Enter, with its letter or for less than an instant goes down where it can be seen. */
export function sink(key, ms = LIGHT) {
  if (!key || key.disabled || key.hasAttribute('data-hundida')) return; key.setAttribute('data-hundida', ''); setTimeout(() => key.removeAttribute('data-hundida'), ms);
}
/** working(key, promise, {part}): down and lit until it ends. Gives back the promise. `part` (0 to 1), if anybody knows it. */
export function working(key, promise) {
  if (!key) return promise; const n = (working.n ||= new WeakMap()); n.set(key, (n.get(key) || 0) + 1); key.setAttribute('aria-busy', 'true');
  const done = () => { n.set(key, n.get(key) - 1); if (!n.get(key)) { key.removeAttribute('aria-busy'); key.style.removeProperty('--v'); } };
  return Promise.resolve(promise).finally(done);
}

// ------------------------------------------------------------------------------------------------------------ one view for another

let current = null;
/** view(change, {ms, name}): `change` alters the page at once; the browser draws the passage, and what is under it can be pressed
 *  meanwhile. A second one takes the place of the first. Without View Transitions, or with something open over the page, it is just
 *  the change. `name` is said in `data-hoard-vista`, for a page that names its own parts (`view-transition-name`). */
export function view(change, { ms = CLOSE, name = '' } = {}) {
  if (still() || typeof doc.startViewTransition !== 'function' || doc.querySelector('dialog:modal')) return Promise.resolve(change());
  current?.skipTransition(); let value; const t = doc.startViewTransition(() => { value = change(); return value; }); current = t;
  if (name) doc.documentElement.dataset.hoardVista = name; doc.documentElement.style.setProperty('--hoard-vista', `${ms}ms`);
  t.finished.catch(() => {}).finally(() => { if (current === t) { current = null; delete doc.documentElement.dataset.hoardVista; } });
  t.ready.catch(() => {}); return t.updateCallbackDone.then(() => value);
}
// ------------------------------------------------------------------------------------------------------------ writing only what changes

/** patch(node, html): leaves `node` as `html` says touching only what is different, so a key that was there slides, a bar grows and
 *  the focus stays. Children with `data-key` or `id` are matched by it; the others, by place and tag. */
export function patch(node, html) {
  const made = doc.createElement('template'); if (typeof html === 'string') made.innerHTML = html; else made.content.append(html);
  const name = (n) => (n.nodeType === 1 ? n.getAttribute('data-key') || n.id || '' : ''); const own = (n) => n.nodeType === 1 && n.hasAttribute('data-queda');      // put there by the page itself: it stays
  const alike = (a, b) => a.nodeType === b.nodeType && a.nodeName === b.nodeName && name(a) === name(b);
  const same = (a, b) => {
    if (a.nodeType !== 1) { if (a.data !== b.data) a.data = b.data; return; }
    for (const { name: k } of [...a.attributes]) if (!b.hasAttribute(k) && !(k === 'aria-busy' && working.n?.get(a)) && !(k === 'hidden' && a.shadowRoot)) a.removeAttribute(k);      // what draws itself knows when it has nothing to say
    for (const { name: k, value } of b.attributes) if (a.getAttribute(k) !== value) a.setAttribute(k, value);
    if (a.nodeName === 'INPUT' && a !== doc.activeElement && a.type !== 'checkbox' && a.value !== (b.getAttribute('value') || '')) a.value = b.getAttribute('value') || '';
    children(a, b);
    if (a.nodeName === 'SELECT' && a !== doc.activeElement) { const said = [...b.options].find((o) => o.hasAttribute('selected')); if (said && a.value !== said.value) a.value = said.value; }
  };
  const children = (a, b) => {
    let at = a.firstChild;
    for (const want of [...b.childNodes]) {
      let have = at; while (have && (own(have) || !alike(have, want))) have = have.nextSibling;
      if (have) { while (at !== have) { const gone = at; at = at.nextSibling; if (!own(gone)) gone.remove(); } same(have, want); at = have.nextSibling; } else a.insertBefore(want, at);
    }
    while (at) { const gone = at; at = at.nextSibling; if (!own(gone)) gone.remove(); }
  };
  children(node, made.content);
}
export default { patch, CURVE, LIGHT, CLOSE, MOVE, COOL, still, boxOf, flip, pictureIn, fly, leave, enter, glow, cool, fuse, sink, working, view };
