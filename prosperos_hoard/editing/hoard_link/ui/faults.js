// faults.js — «this is wrong»: point at it, say it in three words, and go on (docs/commons/faults.md).
// Loaded by faults-watch.js the first time it is needed (F8, Ctrl K, two fingers held). hoard_link/ui/faults.js is
// canonical; js/hoard-commons/faults.js is its copy (scripts/sync_vendored.py).
//
//   start({at, el})     point with the pointer (arrows widen or narrow, drag marks an area), then a small panel shows what
//                       goes inside the report; anything can be taken out before it is kept
//   describe(el)        what an element is: how to find it again, what it says, which rules draw it, what looks off
//   measure(el, box)    what can be told to be wrong without asking anybody
//   find(place)         the element a report talks about, in another copy of the page
//   shoot()             the page as a picture, drawn by the page itself: no permission, no extension

import { kit, toast } from './gestures.js';

const { el, icon, shade, lang } = kit;
const W = window.__hoardWatch || { steps: [], console: [], requests: [], errors: [], asked: new Map(), route: '/api/family/faults/', start: location.href, selector: () => '', nameOf: (n) => n.textContent.slice(0, 60), roleOf: (n) => n.localName };
const doc = document;
const root = doc.documentElement;
const realFetch = W.fetch || window.fetch;
const OURS = 'hoard-faults,hoard-gestures';

const TEXT = {
  es: {
    wrong: 'Esto está mal', words: 'Qué está mal', send: 'Apuntar', cancel: 'Cancelar', inside: 'Ver y quitar', fold: 'Plegar', widen: 'más o menos', kept: 'Apuntado', undo: 'Deshacer', undone: 'Quitado',
    later: 'Apuntado. El Hub está apagado: le llegará al abrirlo', failed: 'No se pudo apuntar', again: 'Reintentar', talk: 'Mantén pulsado y habla', picture: 'Captura', whole: 'Toda la ventana', place: 'Sitio', steps: 'Pasos', console: 'Consola',
    requests: 'Peticiones fallidas', version: 'Versión', window: 'Ventana', state: 'Estado de la página', answers: 'Datos de la pantalla', off: 'A la vista', remove: 'Quitar', drawing: 'Haciendo la captura', none: 'no se pudo hacer', area: 'zona', light: 'claro', dark: 'oscuro',
    fixed: (w) => `Arreglado: ${w}`, fixedMany: (n) => `${n} cosas arregladas aquí`, before: 'Antes y después', still: 'Sigue mal',
  },
  en: {
    wrong: 'This is wrong', words: 'What is wrong', send: 'Note it', cancel: 'Cancel', inside: 'See and remove', fold: 'Fold', widen: 'wider or narrower', kept: 'Noted', undo: 'Undo', undone: 'Removed',
    later: 'Noted. The Hub is off: it will get it when it opens', failed: 'It could not be noted', again: 'Try again', talk: 'Hold and speak', picture: 'Picture', whole: 'The whole window', place: 'Place', steps: 'Steps', console: 'Console',
    requests: 'Failed requests', version: 'Version', window: 'Window', state: 'State of the page', answers: 'Data on screen', off: 'In sight', remove: 'Remove', drawing: 'Taking the picture', none: 'not possible', area: 'area', light: 'light', dark: 'dark',
    fixed: (w) => `Fixed: ${w}`, fixedMany: (n) => `${n} things fixed here`, before: 'Before and after', still: 'Still wrong',
  },
};
const t = (key, ...args) => { const v = TEXT[lang()][key]; return typeof v === 'function' ? v(...args) : v; };
const ROLES = { button: ['botón', 'button'], link: ['enlace', 'link'], field: ['campo', 'field'], list: ['lista', 'list'], image: ['imagen', 'image'], checkbox: ['casilla', 'checkbox'], tab: ['pestaña', 'tab'], dialog: ['ventana', 'dialog'], tr: ['fila', 'row'], td: ['celda', 'cell'], th: ['cabecera', 'header'], li: ['fila', 'row'], table: ['tabla', 'table'], h1: ['título', 'title'], h2: ['título', 'title'], h3: ['título', 'title'], p: ['texto', 'text'], span: ['texto', 'text'], svg: ['icono', 'icon'], canvas: ['dibujo', 'drawing'], nav: ['menú', 'menu'], menuitem: ['opción', 'option'] };
/** What wrong looks like, said to a person. */
const WRONG = {
  cut: ['el texto sale cortado', 'the text is cut off'], leak: ['sale un valor en crudo', 'a raw value shows'], covered: ['algo lo tapa', 'something covers it'], overflow: ['se sale de la ventana', 'it runs off the window'],
  contrast: ['se lee mal', 'hard to read'], image: ['la imagen no carga', 'the image does not load'], stretched: ['la imagen está deformada', 'the image is distorted'], overlap: ['los textos se pisan', 'the texts overlap'],
  odd: ['no va como los demás', 'not like the others'], language: ['está en otro idioma', 'in another language'], format: ['el formato no es el de aquí', 'the format is not the local one'], dead: ['al pulsarlo no pasó nada', 'pressing it did nothing'],
  empty: ['no hay nada', 'there is nothing'], unnamed: ['no dice qué es', 'it does not say what it is'],
};
const say = (pair) => (pair || ['', ''])[lang() === 'es' ? 0 : 1];
const squash = (s, n = 200) => { const v = String(s || '').replace(/\s+/g, ' ').trim(); return v.length > n ? v.slice(0, n) + '…' : v; };
const cs = (node, pseudo) => getComputedStyle(node, pseudo);
const boxOf = (node) => { const r = node.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map((v) => Math.round(v)); };
const up = (node) => node.parentElement || (node.getRootNode() instanceof ShadowRoot ? node.getRootNode().host : null);
const within = (outer, node) => { for (let n = node; n; n = up(n)) if (n === outer) return true; return false; };
const seen = (node) => { const r = node.getBoundingClientRect(); return r.width > 0.5 && r.height > 0.5 && (!node.checkVisibility || node.checkVisibility({ opacityProperty: true, visibilityProperty: true })); };
const under = (x, y) => { let hit = doc.elementFromPoint(x, y); while (hit?.shadowRoot && !hit.matches(OURS)) { const inner = hit.shadowRoot.elementFromPoint(x, y); if (!inner || inner === hit) break; hit = inner; } return hit; };

// ------------------------------------------------------------------------------------------------------------ what it is

/** Every element at or below `node`, shadow roots included, up to `max`. */
function below(node, max = 600) {
  const out = [];
  const walk = (n) => { if (out.length >= max || n.matches('script,style,template,' + OURS)) return; out.push(n); for (const c of n.children) walk(c); if (n.shadowRoot) for (const c of n.shadowRoot.children) walk(c); };
  walk(node); return out;
}
/** Names of the components that drew it, where the build kept them. */
function components(node) {
  const key = Object.keys(node).find((k) => k.startsWith('__reactFiber$')); const out = [];
  for (let f = key && node[key]; f && out.length < 8; f = f.return) { const kind = f.type; const name = typeof kind === 'function' ? kind.displayName || kind.name : kind?.displayName || kind?.render?.name; if (name && name.length > 2 && out[out.length - 1] !== name) out.push(name); }
  if (!out.length && node.__vueParentComponent) for (let c = node.__vueParentComponent; c && out.length < 8; c = c.parent) if (c.type?.__name || c.type?.name) out.push(c.type.__name || c.type.name);
  return out;
}
function* rulesOf(sheet) {
  let rules; try { rules = sheet.cssRules; } catch { return; }
  for (const rule of rules || []) {
    if (rule.styleSheet) yield* rulesOf(rule.styleSheet);
    else if (rule.selectorText) yield rule;
    else if (rule.cssRules && (!(rule instanceof CSSMediaRule) || matchMedia(rule.conditionText).matches)) yield* rulesOf(rule);
  }
}
const file = (url) => { try { const u = new URL(url, location.href); return u.origin === location.origin ? u.pathname : u.href; } catch { return ''; } };
/** The rules of the page that draw it: what somebody would look for in its styles. */
function drawnBy(node) {
  const own = rulesFor(node); const paints = (r) => /(^|;)\s*color:/.test(r.css);
  if (!own.some(paints)) for (let n = up(node); n && n !== doc.body && n !== root; n = up(n)) { const above = rulesFor(n).filter(paints).pop(); if (above) { own.unshift({ ...above, above: true }); break; } }      // its colour comes from around it
  return own;
}
function rulesFor(node) {
  const scope = node.getRootNode(); const sheets = [...(scope.styleSheets || []), ...(scope.adoptedStyleSheets || [])]; const out = [];
  for (const sheet of sheets) {
    const where = sheet.href ? file(sheet.href) : sheet.ownerNode ? '<style>' : '(script)'; if (/family\/theme\.css/.test(where)) continue;
    for (const rule of rulesOf(sheet)) {
      let hit = false; try { hit = rule.selectorText.length < 400 && !/^(\*|html|body|:root)\s*$/.test(rule.selectorText) && node.matches(rule.selectorText.replace(/::[\w-]+(\([^)]*\))?/g, '')); } catch { hit = false; }
      if (hit) out.push({ selector: rule.selectorText, sheet: where, css: squash(rule.style?.cssText || rule.cssText, 400) });
    }
  }
  return out.slice(-14);
}
const LOOK = ['display', 'position', 'font-size', 'font-weight', 'line-height', 'color', 'background-color', 'padding', 'margin', 'border-radius', 'overflow-x', 'overflow-y', 'text-overflow', 'white-space', 'text-align', 'z-index', 'opacity', 'gap', 'flex', 'width', 'height'];
const looks = (node) => { const c = cs(node); return Object.fromEntries(LOOK.map((k) => [k, c.getPropertyValue(k)]).filter(([, v]) => v && !/^(auto|none|normal|visible|static|0px|1)$/.test(v))); };
const attrs = (node) => Object.fromEntries([...node.attributes].filter((a) => /^(id|class|href|src|alt|title|type|name|placeholder|role|value|for|aria-[\w-]+|data-[\w-]+)$/.test(a.name) && a.value && !(a.name === 'value' && node.type === 'password')).slice(0, 24).map((a) => [a.name, squash(a.value, 200)]));

export function describe(node, area = null) {
  const line = []; for (let n = up(node); n && n !== doc.body && n !== root && line.length < 7; n = up(n)) line.push({ tag: n.localName, ...(n.id ? { id: n.id } : {}), ...(n.getAttribute('class') ? { class: squash(n.getAttribute('class'), 160) } : {}), ...(n.getAttribute('data-testid') ? { testid: n.getAttribute('data-testid') } : {}), ...(n.getAttribute('aria-label') ? { label: squash(n.getAttribute('aria-label'), 80) } : {}) });
  const heading = (() => { for (let n = node; n && n !== doc.body; n = up(n)) { const h = n.matches?.('h1,h2,h3,legend') ? n : n.querySelector?.(':scope > h1,:scope > h2,:scope > h3,:scope > header h1,:scope > header h2,:scope > legend'); if (h && seen(h)) return squash(h.textContent, 80); } return squash(doc.querySelector('h1')?.textContent, 80); })();
  const thing = node.closest?.('[data-hoard-thing]')?.getAttribute('data-hoard-thing') || doc.querySelector('meta[name="hoard-thing"]')?.content || '';
  const texts = []; for (const n of below(node, 250)) for (const c of n.childNodes) if (c.nodeType === 3 && c.data.trim() && texts.length < 14) texts.push(squash(c.data, 120));
  return { sel: W.selector(node), tag: node.localName, role: W.roleOf(node), name: squash(W.nameOf(node), 80), text: squash(node.innerText ?? node.textContent, 240), texts, attrs: attrs(node), box: boxOf(node), ...(area ? { area } : {}), line, ...(heading ? { heading } : {}), ...(thing ? { thing } : {}), components: components(node), rules: drawnBy(node), look: looks(node), wrong: measure(node, area) };
}

/** The element a report talks about, here: by its place, and if that moved, by what it says. */
export function find(place) {
  const deep = (sel) => { let scope = doc; let hit = null; for (const part of String(sel || '').split(' >>> ')) { try { hit = scope.querySelector(part); } catch { hit = null; } if (!hit) return null; scope = hit.shadowRoot || hit; } return hit; };
  const same = (n) => { const name = squash(W.nameOf(n), 80); return !place.name || name === place.name || (name && (place.name.startsWith(name.slice(0, 24)) || name.startsWith(place.name.slice(0, 24)))); };
  const first = deep(place.sel); if (first && same(first) && (!place.tag || first.localName === place.tag)) return first;
  const all = below(doc.body, 9000).filter((n) => (!place.tag || n.localName === place.tag) && seen(n));
  const id = place.attrs && (place.attrs['data-testid'] || place.attrs.id); const marked = id && all.filter((n) => n.getAttribute('data-testid') === id || n.id === id);
  if (marked && marked.length === 1) return marked[0];
  const cls = place.attrs?.class; const named = all.filter((n) => place.name && squash(W.nameOf(n), 80) === place.name && (!place.role || W.roleOf(n) === place.role));
  return named.find((n) => cls && n.getAttribute('class') === cls) || named[0] || (first && (!place.tag || first.localName === place.tag) && (!cls || first.getAttribute('class') === cls) ? first : null) || null;
}

// ------------------------------------------------------------------------------------------------------------ what looks off

const pen = doc.createElement('canvas').getContext('2d', { willReadFrequently: true });
const rgba = (css) => { const m = /^rgba?\(([^)]+)\)$/.exec(css); if (m) { const v = m[1].split(/[,\s/]+/).map(parseFloat); return [v[0], v[1], v[2], v[3] ?? 1]; } pen.clearRect(0, 0, 1, 1); pen.fillStyle = '#000'; pen.fillStyle = css; pen.fillRect(0, 0, 1, 1); const d = pen.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
const over = (a, b) => [0, 1, 2].map((i) => a[i] * a[3] + b[i] * (1 - a[3])).concat(1);
const lum = (c) => { const f = c.slice(0, 3).map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; }); return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]; };
function contrast(node) {
  let ground = null; const layers = [];
  for (let n = node; n; n = up(n)) { const c = cs(n); if (/url\(/.test(c.backgroundImage) || (n !== node && n.matches('canvas,video,img'))) return null; const b = rgba(c.backgroundColor); if (b[3] > 0) layers.push(b); if (b[3] > 0.99) { ground = b; break; } }
  if (!ground) layers.push(/dark/.test(cs(root).colorScheme) ? [18, 18, 18, 1] : [255, 255, 255, 1]);
  const back = layers.reverse().reduce((acc, c) => over(c, acc)); let opacity = 1; for (let n = node; n; n = up(n)) opacity *= parseFloat(cs(n).opacity);
  const c = cs(node); const ink = rgba(c.color); ink[3] *= opacity; const [a, b] = [lum(over(ink, back)), lum(back)].sort((x, y) => y - x); const size = parseFloat(c.fontSize);
  return { ratio: Math.round(((a + 0.05) / (b + 0.05)) * 100) / 100, need: size >= 24 || (size >= 18.6 && +c.fontWeight >= 700) ? 3 : 4.5 };
}
const EN = /\b(the|and|mark|paid|save|saved|cancel|delete|close|search|loading|settings|edit|remove|next|back|done|failed|retry|today|yesterday|your|with|not found|new|add|open|all|select|copy|send|upload|download|unknown|name|date|amount|items?)\b/i;
const ES = /\b(el|la|los|las|de|del|y|en|con|guardar|cancelar|borrar|eliminar|cerrar|abrir|buscar|cargando|ajustes|editar|quitar|siguiente|volver|hecho|hoy|ayer|tu|nuevo|nueva|añadir|todo|todos|ninguno|copiar|enviar|nombre|fecha|importe)\b/i;
const GROUP = ['font-size', 'font-weight', 'color', 'background-color', 'padding-left', 'padding-right', 'padding-top', 'padding-bottom', 'margin-left', 'margin-top', 'border-radius', 'text-align', 'text-transform', 'line-height', 'font-family', 'letter-spacing', 'opacity', 'height'];
const CHOSEN = '[aria-selected=true],[aria-current]:not([aria-current=false]),[aria-pressed=true],[aria-checked=true],[aria-expanded=true],[disabled],[aria-disabled=true],:hover,:focus,:focus-within,.active,.selected';
/** A thing that is not like the ones of its kind: the same class or the same row of brothers, and one value of its own. */
function odd(node) {
  if (node.matches(CHOSEN.replace(',:hover,:focus,:focus-within', '')) || !seen(node)) return null;
  const cls = node.getAttribute('class') || ''; const free = (n) => n !== node && seen(n) && !n.matches(CHOSEN);
  const cells = /^t[hd]$/.test(node.localName) && node.closest('table'); const near = cells ? [...cells.rows].filter((r) => r.parentElement === node.parentElement.parentElement).slice(0, 60).map((r) => r.cells[node.cellIndex]) : [...(node.parentElement?.children || [])];   // a cell goes with its column
  const brothers = near.filter((n) => n && n.localName === node.localName && free(n));
  const alike = cls.trim() ? [...node.getRootNode().querySelectorAll(node.localName + '.' + CSS.escape(cls.trim().split(/\s+/)[0]))].filter((n) => n.getAttribute('class') === cls && free(n)).slice(0, 40) : [];
  const text = (n) => Boolean(n.textContent.trim()); const others = (alike.length >= 3 ? alike : brothers).filter((n) => text(n) === text(node)); const out = {};
  if (others.length >= 2) {
    const mine = cs(node); const theirs = others.map((n) => cs(n));
    const lit = /color/; const inside = node.closest(CHOSEN);                // a chosen row paints its cells
    for (const key of GROUP) {
      if (inside && lit.test(key)) continue; const value = mine.getPropertyValue(key); if (key === 'height' && !(node.matches('button,a,input,select,tr,th,td') || others.length >= 4)) continue; if (/color/.test(key) && node.matches(':hover')) continue;
      const count = new Map(); for (const c of theirs) { const v = c.getPropertyValue(key); count.set(v, (count.get(v) || 0) + 1); }
      const [usual, times] = [...count].sort((a, b) => b[1] - a[1])[0]; const near = !/color|family/.test(key) && Math.abs(parseFloat(value) - parseFloat(usual)) < 1.5;
      if (value !== usual && !near && times >= Math.max(2, others.length * 0.75)) out[key] = [value, usual];
    }
  }
  if (brothers.length >= 2) {
    const r = node.getBoundingClientRect(); const rects = brothers.map((n) => n.getBoundingClientRect());
    for (const [edge, line] of [['left', 'top'], ['top', 'left']]) {
      const lined = rects.every((o) => Math.abs(o[edge] - rects[0][edge]) < 1); const spread = rects.some((o) => Math.abs(o[line] - rects[0][line]) > 4);
      if (lined && spread && Math.abs(r[edge] - rects[0][edge]) >= 2 && Math.abs(r[edge] - rects[0][edge]) < 60) out[edge] = [Math.round(r[edge]) + 'px', Math.round(rects[0][edge]) + 'px'];
    }
  }
  return Object.keys(out).length ? out : null;
}
export function measure(node, area = null) {
  const found = []; const add = (kind, on, more = {}) => { const sel = W.selector(on); if (found.length < 24 && !found.some((f) => f.kind === kind && f.sel === sel)) found.push({ kind, sel, text: squash(on.innerText ?? on.textContent, 90), ...more }); };
  const inArea = (r) => !area || (r.right > area[0] && r.left < area[0] + area[2] && r.bottom > area[1] && r.top < area[1] + area[3]);
  const all = below(node, 500).filter((n) => seen(n) && inArea(n.getBoundingClientRect())); const leaves = []; const es = lang() === 'es';
  for (const n of all) {
    const c = cs(n); const r = n.getBoundingClientRect(); const own = squash([...n.childNodes].filter((x) => x.nodeType === 3).map((x) => x.data).join(' '), 300); const mono = /mono/i.test(c.fontFamily);
    if (n.localName === 'img') {
      if (n.complete && !n.naturalWidth && (n.currentSrc || n.src)) add('image', n, { src: file(n.currentSrc || n.src) });
      else if (n.naturalWidth && c.objectFit === 'fill' && r.width > 16 && Math.abs(Math.log((r.width / r.height) / (n.naturalWidth / n.naturalHeight))) > 0.09) add('stretched', n, { shown: [Math.round(r.width), Math.round(r.height)], real: [n.naturalWidth, n.naturalHeight] });
    }
    if (r.right > innerWidth + 3 && c.position !== 'fixed' && r.left < innerWidth) { let scrolls = false; for (let p = up(n); p; p = up(p)) if (/(auto|scroll|hidden)/.test(cs(p).overflowX) && p !== doc.body && p !== root) scrolls = true; if (!scrolls) add('overflow', n, { by: Math.round(r.right - innerWidth) }); }
    if (n.matches('button,a[href],input,select,textarea,[role=button],[role=tab]')) {
      const x = r.left + r.width / 2; const y = r.top + r.height / 2;
      if (x > 0 && y > 0 && x < innerWidth && y < innerHeight && c.pointerEvents !== 'none') { const top = under(x, y); if (top && !within(n, top) && !within(top, n) && !top.closest?.(OURS) && ![...(n.labels || [])].some((l) => within(l, top))) add('covered', n, { by: W.selector(top) }); }
      if (!W.nameOf(n) && !n.querySelector('img[alt],svg title,[aria-label]')) add('unnamed', n);
    }
    if (!own || n.closest('pre,code,textarea,option')) continue;
    const range = doc.createRange(); range.selectNodeContents(n); const mine = range.getBoundingClientRect(); leaves.push([n, mine, own]);
    if (c.overflowX !== 'visible' && !/(auto|scroll)/.test(c.overflowX) && n.scrollWidth > n.clientWidth + 1 && n.clientWidth) add('cut', n, { shown: Math.round((100 * n.clientWidth) / n.scrollWidth), dots: c.textOverflow === 'ellipsis' });
    else if (/(hidden|clip)/.test(c.overflowY) && n.clientHeight && n.scrollHeight > n.clientHeight + 3) add('cut', n, { shown: Math.round((100 * n.clientHeight) / n.scrollHeight), dots: /\d/.test(c.webkitLineClamp) });
    else for (let p = up(n), i = 0; p && i < 3 && p !== doc.body && p !== root; p = up(p), i += 1) { const pc = cs(p); if (!/(hidden|clip)/.test(pc.overflowX + pc.overflowY)) continue; const box = p.getBoundingClientRect(); if ((mine.right > box.right + 2 && mine.left < box.right && /(hidden|clip)/.test(pc.overflowX)) || (mine.bottom > box.bottom + 3 && mine.top < box.bottom - 2 && /(hidden|clip)/.test(pc.overflowY))) add('cut', n, { by: W.selector(p) }); break; }
    if (/\[object \w+\]|\{\{\s*\w|\$\{\w|%[sd]\b/.test(own) || (own.length < 80 && /\b(undefined|NaN|Invalid Date)\b/.test(own)) || /^null$/.test(own) || (/^[a-z][a-zA-Z0-9]*([._][a-zA-Z0-9]+)+$/.test(own) && !mono && !/\.(com|es|org|net|io|py|js|json|md|pdf|png|jpg|csv|txt|app|dev|db|html|css|xlsx|docx|zip|mp3|mp4|stl)$/i.test(own))) add('leak', n, { value: squash(own, 80) });
    if ((/\b\d{4}-\d\d-\d\d(T\d|\b)/.test(own) && !mono) || (es && /\d\.\d{1,2}\s?(€|%|kg|cm)/.test(own))) add('format', n, { value: squash(own, 80) });
    if (own.length < 90 && (es ? EN.test(own) && !ES.test(own) : ES.test(own) && !EN.test(own) && /[áéíóúñ]|\b(guardar|cancelar|buscar|cerrar|abrir)\b/i.test(own)) && !n.closest('[translate=no],[lang]:not(html)')) add('language', n, { value: squash(own, 80) });
    const legible = !n.closest('[disabled],[aria-disabled=true]') && contrast(n); if (legible && legible.ratio < legible.need - 0.05) add('contrast', n, legible);
  }
  for (let i = 0; i < Math.min(leaves.length, 140); i += 1) for (let j = i + 1; j < Math.min(leaves.length, 140); j += 1) {
    const [a, ra] = leaves[i]; const [b, rb] = leaves[j]; if (a.contains(b) || b.contains(a)) continue;
    const w = Math.min(ra.right, rb.right) - Math.max(ra.left, rb.left); const h = Math.min(ra.bottom, rb.bottom) - Math.max(ra.top, rb.top);
    if (w <= 3 || h <= 4 || w * h < 0.12 * Math.min(ra.width * ra.height, rb.width * rb.height)) continue;
    const top = under(Math.max(ra.left, rb.left) + w / 2, Math.max(ra.top, rb.top) + h / 2); let opaque = false;
    for (let n = top; n && !(n.contains(a) && n.contains(b)); n = up(n)) if (rgba(cs(n).backgroundColor)[3] > 0.9) opaque = true;
    if (!opaque) add('overlap', a, { with: W.selector(b), other: squash(b.textContent, 60) });
  }
  if (!area) {
    for (const n of [node, ...(up(node) && up(node) !== doc.body && up(node) !== root ? [up(node)] : []), ...[...node.children].slice(0, 30)]) { const differs = odd(n); if (differs) { add('odd', n, { differs }); break; } }
    const target = W.selector(node.closest('button,a,[role=button],summary,label') || node); const last = [...W.steps].reverse().find((s) => /click|double/.test(s.do) && s.effect && s.on.sel === target);
    if (last && !last.effect.changes && !last.effect.requests && !last.effect.moved && !last.effect.field) add('dead', node);
    const r = node.getBoundingClientRect(); const FULL = 'img,svg,canvas,video,input,iframe,textarea,hoard-preview'; if (r.width > 40 && r.height > 40 && !squash(node.textContent) && !node.querySelector(FULL) && !node.matches(FULL) && cs(node).backgroundImage === 'none') add('empty', node);
  }
  return found;
}

// ------------------------------------------------------------------------------------------------------------ the picture

const urls = new Map();
const dataUrl = (blob) => new Promise((done, fail) => { const r = new FileReader(); r.onload = () => done(r.result); r.onerror = fail; r.readAsDataURL(blob); });
const inline = (url) => { if (!urls.has(url)) urls.set(url, realFetch.call(window, url, { credentials: 'same-origin', signal: AbortSignal.timeout(2500) }).then((r) => (r.ok ? r.blob() : null)).then((b) => (b && b.size < 1500000 ? dataUrl(b) : '')).catch(() => '')); return urls.get(url); };
const absolute = (css, at) => css.replace(/url\(\s*(?:"([^"]*)"|'([^']*)'|([^'")\s]+))\s*\)/g, (m, a, b, c) => { const u = a ?? b ?? c; if (/^(data:|#|blob:)/.test(u)) return m; try { return `url("${new URL(u, at)}")`; } catch { return m; } });
/** The text of a sheet as its author wrote it: what the browser gives back of a rule loses shorthands that hold variables. */
async function cssOf(sheet, base = location.href, depth = 0) {
  const at = sheet.href || base; let rules = []; let raw = '';
  if (sheet.href) { if (sheet.href.startsWith(location.origin)) { if (!urls.has(sheet.href)) urls.set(sheet.href, realFetch.call(window, sheet.href, { credentials: 'same-origin', signal: AbortSignal.timeout(2500) }).then((r) => (r.ok ? r.text() : '')).catch(() => '')); raw = await urls.get(sheet.href); } } else if (sheet.ownerNode) raw = sheet.ownerNode.textContent;
  try { rules = [...sheet.cssRules]; } catch { if (!raw) return ''; }
  if (!raw.trim()) return absolute(rules.filter((r) => !(r instanceof CSSKeyframesRule)).map((r) => r.cssText).join('\n'), at);
  const others = depth < 5 ? await Promise.all(rules.filter((r) => r instanceof CSSImportRule && r.styleSheet && (!r.media?.length || matchMedia(r.media.mediaText).matches)).map((r) => cssOf(r.styleSheet, at, depth + 1))) : [];
  return [...others, absolute(raw.replace(/@charset[^;]*;|@import\s+(?:url\([^)]*\)|"[^"]*"|'[^']*')[^;]*;/g, ''), at)].join('\n');
}
const sheetsNow = () => [...doc.styleSheets, ...(doc.adoptedStyleSheets || [])].filter((s) => !s.disabled && (!s.media?.length || matchMedia(s.media.mediaText).matches));
const STILL = '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}';
const NAME_OK = /^[a-zA-Z_][\w.-]*$/;
const clean = (s) => s.replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/g, '');
const XH = 'http://www.w3.org/1999/xhtml';
const FLAT = ['display', 'position', 'top', 'right', 'bottom', 'left', 'width', 'height', 'min-width', 'min-height', 'max-width', 'max-height', 'margin', 'padding', 'box-sizing', 'border', 'border-top', 'border-bottom', 'border-left', 'border-right', 'border-radius', 'background-color', 'background-image', 'background-size', 'background-position', 'box-shadow', 'color', 'font', 'letter-spacing', 'text-align', 'text-transform', 'text-overflow', 'white-space', 'overflow', 'opacity', 'visibility', 'z-index', 'flex', 'flex-direction', 'flex-wrap', 'align-items', 'align-self', 'justify-content', 'gap', 'grid-template-columns', 'grid-template-rows', 'grid-column', 'grid-row', 'object-fit', 'fill', 'stroke', 'stroke-width', 'transform', 'translate', 'vertical-align', 'line-height'];

/** The page as it is now, in an element that can be drawn apart. Runs at once; what has to be fetched goes to `later`. */
function copyPage(later) {
  const view = { left: -40, top: -40, right: innerWidth + 40, bottom: innerHeight + 40 }; const front = [];
  const raster = (source, w, h) => { const c = doc.createElement('canvas'); const k = Math.min(1, 1600 / Math.max(w, h, 1)); c.width = Math.max(1, Math.round(w * k)); c.height = Math.max(1, Math.round(h * k)); c.getContext('2d').drawImage(source, 0, 0, c.width, c.height); return c.toDataURL('image/webp', 0.86); };
  const GAP = ';background:repeating-linear-gradient(45deg,#8883 0 6px,transparent 6px 12px);outline:1px solid #8886';
  const picture = (node, src) => { const out = doc.createElementNS(XH, src ? 'img' : 'span'); const c = cs(node); if (src) out.setAttribute('src', src); out.setAttribute('class', node.getAttribute('class') || ''); out.setAttribute('style', `${node.getAttribute('style') || ''};width:${c.width};height:${c.height};box-sizing:${c.boxSizing};object-fit:${c.objectFit};display:${c.display === 'inline' && !src ? 'inline-block' : c.display}${src ? '' : GAP}`); if (!src && node.alt) out.textContent = clean(node.alt); return out; };
  const put = (parent, node, child, flat, slid) => {
    const k = copy(child, flat, parent); if (!k) return;
    if (slid && k.nodeType === 1) { const had = /translate:\s*([-\d.]+)(?:px)?\s+([-\d.]+)px/.exec(k.getAttribute('style') || ''); k.setAttribute('style', `${(k.getAttribute('style') || '').replace(/;?translate:[^;]*/, '')};translate:${-node.scrollLeft + (had ? +had[1] : 0)}px ${-node.scrollTop + (had ? +had[2] : 0)}px`); }
    parent.append(k);
  };
  function copy(node, flat, parent) {
    if (node.nodeType === 3) return doc.createTextNode(clean(node.data));
    if (node.nodeType !== 1 || node.matches('script,noscript,template,style,link,meta,title,head,' + OURS)) return null;
    const c = cs(node); const svg = node.namespaceURI !== XH; const sprite = node.localName === 'svg' && node.querySelector('symbol'); if (c.display === 'none' && !sprite) return null;
    const r = node.getBoundingClientRect(); let style = node.getAttribute('style') || ''; const add = (s) => { style += ';' + s; };
    if (node.localName === 'img') {
      let src = ''; const vector = /\.svg(\?|$)|^data:image\/svg/.test(node.currentSrc);
      if (node.complete && node.naturalWidth && !vector) { try { const w = Math.max(r.width * devicePixelRatio, 8); src = raster(node, w, Math.max(8, w * (node.naturalHeight / node.naturalWidth))); } catch { src = ''; } }
      if (src || !node.naturalWidth) return picture(node, src);
      const hole = picture(node, 'data:,'); later.push(inline(node.currentSrc).then((d) => { hole.setAttribute('src', d || 'data:,'); })); return hole;
    }
    if (node.localName === 'canvas' || node.localName === 'video') { let src = ''; try { src = raster(node, node.videoWidth || node.width, node.videoHeight || node.height); } catch { src = ''; } return picture(node, src); }
    if (node.localName === 'iframe') return picture(node, '');
    const out = doc.createElementNS(node.namespaceURI, node.localName);
    for (const a of node.attributes) if (NAME_OK.test(a.name) && !/^on|^popover$|^open$/i.test(a.name)) out.setAttribute(a.name, clean(a.value)); else if (a.name === 'xlink:href') out.setAttribute('href', a.value);
    if (svg) { for (const child of node.childNodes) put(out, node, child, false, false); if (sprite && c.display === 'none') add('display:block!important;position:absolute;width:0;height:0'); else if (node.localName === 'svg') add(`width:${c.width};height:${c.height}`); if (style) out.setAttribute('style', style); return out; }
    if (flat) add(FLAT.map((k) => `${k}:${c.getPropertyValue(k)}`).join(';'));
    const top = node.matches(':modal,:popover-open');
    if (top) {
      add(`display:${c.display};position:fixed;margin:0;inset:auto;left:${r.left}px;top:${r.top}px;width:${r.width}px;height:${r.height}px;box-sizing:border-box;z-index:2147483000`); out.setAttribute('open', '');
      if (node.matches(':modal')) { const veil = doc.createElementNS(XH, 'div'); veil.setAttribute('style', `position:fixed;inset:0;z-index:2147482999;background:${cs(node, '::backdrop').backgroundColor}`); front.push(veil); }
    } else if ((node.localName === 'details' || node.localName === 'dialog') && node.open) out.setAttribute('open', '');
    // Out of sight: the hole it takes is enough.
    const away = r.bottom < view.top || r.top > view.bottom || r.right < view.left || r.left > view.right;
    if (away && r.width && r.height && !top && node !== doc.body && c.position !== 'fixed' && !['contents', 'inline', 'table-cell'].includes(c.display) && !node.querySelector('dialog[open],[popover],[class*=fixed],[class*=toast],[class*=modal]')) { add(`height:${r.height}px;min-height:${r.height}px;width:${r.width}px;box-sizing:border-box;padding:0;flex:none`); out.setAttribute('style', style); return out; }
    if (node.localName === 'input') { if (/checkbox|radio/.test(node.type)) { if (node.checked) out.setAttribute('checked', ''); else out.removeAttribute('checked'); } else if (node.type !== 'password' && node.type !== 'file') out.setAttribute('value', clean(node.value)); }
    if (node.localName === 'textarea') { out.textContent = clean(node.value); add(`width:${c.width};height:${c.height}`); out.setAttribute('style', style); return out; }
    if (node.localName === 'select') { out.append(...[...node.options].map((o) => { const k = doc.createElementNS(XH, 'option'); k.textContent = clean(o.textContent); if (o.selected) k.setAttribute('selected', ''); return k; })); add(`width:${c.width}`); out.setAttribute('style', style); return out; }
    if (node.localName === 'table') add(`width:${r.width}px;table-layout:fixed`); else if (/^t[hd]$/.test(node.localName) && !node.parentElement?.previousElementSibling) add(`width:${r.width}px;box-sizing:border-box`);
    if (c.position === 'sticky' && parent) {
      const table = /^t[hd]$|^thead$/.test(node.localName) && node.closest('table'); const before = node.previousElementSibling; const box = node.parentElement;
      const natural = table ? table.getBoundingClientRect().top : before ? before.getBoundingClientRect().bottom : box ? box.getBoundingClientRect().top + parseFloat(cs(box).paddingTop || 0) - (box === doc.body ? 0 : box.scrollTop) : r.top; const gap = r.top - natural;
      add('position:relative;top:0;bottom:auto' + (Math.abs(gap) > 1 ? `;translate:0px ${gap}px` : ''));
    }
    const given = node.localName === 'slot' ? node.assignedNodes() : []; const kids = node.shadowRoot ? node.shadowRoot.childNodes : given.length ? given : node.childNodes; const deep = given.length ? false : flat || Boolean(node.shadowRoot);
    const slid = Boolean(node.scrollLeft || node.scrollTop) && node !== doc.body && node !== root;
    for (const child of [...kids]) put(out, node, child, deep, slid);
    if (slid) add('overflow:hidden');
    if (style) out.setAttribute('style', style);
    if (top) { front.push(out); return null; }
    return out;
  }
  const page = doc.createElementNS(XH, 'html'); for (const a of root.attributes) if (NAME_OK.test(a.name) && !/^on/.test(a.name)) page.setAttribute(a.name, a.value);
  page.setAttribute('style', `${root.getAttribute('style') || ''};position:absolute;left:${-scrollX}px;top:${-scrollY}px;width:${root.clientWidth}px;height:${Math.max(root.scrollHeight, innerHeight)}px;overflow:visible;margin:0`);
  const body = copy(doc.body, false, page); body.append(...front); page.append(body); return page;
}
/** `{url, width, height}` of the window as it is now. The copy is made before the first wait, so the page can go on. */
export async function shoot({ scale = Math.min(devicePixelRatio || 1, 1.5), limit = 7000 } = {}) {
  const later = []; const page = copyPage(later); const w = innerWidth; const h = innerHeight; const ground = [cs(root).backgroundColor, cs(doc.body).backgroundColor].find((c) => rgba(c)[3] > 0) || (/dark/.test(cs(root).colorScheme) ? '#121212' : '#fff'); const font = cs(root).fontSize; const scheme = cs(root).colorScheme; const sheets = sheetsNow();
  const fonts = new Set([...doc.fonts].filter((f) => f.status === 'loaded').map((f) => f.family.replace(/["']/g, '')));
  // A picture has no pointer and no preferences: what they decide is decided here.
  let css = (await Promise.all(sheets.map((s) => cssOf(s)))).join('\n').replace(/\((?:prefers-[\w-]+|any-pointer|pointer|any-hover|hover)\s*(?::\s*[\w-]+)?\)/g, (m) => (matchMedia(m).matches ? '(min-width:0px)' : '(max-width:0px)'));
  css = css.replace(/@font-face\s*\{[^}]*\}/g, (m) => { const name = /font-family:\s*["']?([^;"']+)/.exec(m)?.[1]?.trim(); return fonts.has(name) ? m : ''; }).replace(/:root\b/g, 'html:not(._)');
  const wanted = [...new Set([...css.matchAll(/url\("([^"]+)"\)/g)].map((m) => m[1]).filter((u) => u.startsWith(location.origin)))].slice(0, 60);
  const got = await Promise.race([Promise.all(wanted.map(async (u) => [u, await inline(u)])), new Promise((r) => setTimeout(() => r([]), 3000))]);
  for (const [u, d] of got) css = css.split(`url("${u}")`).join(d ? `url("${d}")` : 'none');
  await Promise.race([Promise.all(later), new Promise((r) => setTimeout(r, 2500))]);
  const style = doc.createElementNS(XH, 'style'); style.textContent = clean(css) + STILL; page.prepend(style);
  const text = new XMLSerializer().serializeToString(page);
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="font-size:${font};color-scheme:${scheme}"><foreignObject x="0" y="0" width="${w}" height="${h}">${text}</foreignObject></svg>`;
  const image = new Image(); image.width = w; image.height = h;
  await new Promise((done, fail) => { image.onload = done; image.onerror = () => fail(new Error('picture')); setTimeout(() => fail(new Error('timeout')), limit); image.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg); });
  await image.decode?.().catch(() => {});
  const c = doc.createElement('canvas'); c.width = Math.round(w * scale); c.height = Math.round(h * scale); const g = c.getContext('2d'); g.fillStyle = ground; g.fillRect(0, 0, c.width, c.height); g.drawImage(image, 0, 0, c.width, c.height);
  return { url: c.toDataURL('image/webp', 0.84), width: w, height: h, canvas: c, scale };
}
function crop(shot, [x, y, w, h], margin = 28) {
  const left = Math.max(0, x - margin); const top = Math.max(0, y - margin); const right = Math.min(shot.width, x + w + margin); const bottom = Math.min(shot.height, y + h + margin); const s = shot.scale;
  const c = doc.createElement('canvas'); c.width = Math.max(1, (right - left) * s); c.height = Math.max(1, (bottom - top) * s); c.getContext('2d').drawImage(shot.canvas, left * s, top * s, c.width, c.height, 0, 0, c.width, c.height);
  return { url: c.toDataURL('image/webp', 0.88), box: [left, top, right - left, bottom - top].map(Math.round) };
}

// ------------------------------------------------------------------------------------------------------------ everything else it takes

const SECRET = /token|secret|password|api.?key|session.?id/i;
const storage = (area) => { const out = {}; try { for (let i = 0; i < area.length; i += 1) { const k = area.key(i); const v = area.getItem(k); if (!SECRET.test(k) && v.length < 60000) out[k] = v; } } catch { /* off */ } return out; };
function stateNow() {
  const all = below(doc.body, 9000); const ticks = (n) => n.matches('[type=checkbox],[type=radio]');
  const fields = all.filter((n) => n.matches('input,textarea,select') && n.type !== 'password' && n.type !== 'file' && (ticks(n) ? n.checked !== n.defaultChecked : n.localName === 'select' ? n.selectedIndex > 0 : Boolean(n.value))).slice(0, 60).map((n) => ({ sel: W.selector(n), value: ticks(n) ? n.checked : squash(n.value, 2000) }));
  const scroll = [root, ...all].filter((n) => n.scrollTop > 0 || n.scrollLeft > 0).slice(0, 12).map((n) => ({ sel: n === root ? '' : W.selector(n), top: Math.round(n.scrollTop), left: Math.round(n.scrollLeft) }));
  let first = null; try { first = W.stored ? JSON.parse(W.stored) : null; } catch { first = null; } const strip = (o) => Object.fromEntries(Object.entries(o || {}).filter(([k]) => !SECRET.test(k)));
  return { url: location.href, start: W.start, stored: first && { local: strip(first.local), session: strip(first.session) }, local: storage(localStorage), session: storage(sessionStorage), fields, scroll, focus: doc.activeElement && doc.activeElement !== doc.body ? W.selector(doc.activeElement) : '' };
}
/** What the app answered to draw this screen, asked again now: enough to draw it the same in another copy of the app. */
async function answersNow() {
  const went = W.steps.filter((s) => s.do === 'go').map((s) => s.t - 2500); const from = Math.max(0, ...went); const all = [...W.asked]; const paths = all.filter(([, at]) => all.length < 25 || at >= from).map(([p]) => p).filter((p) => !/^\/api\/(family|copilot)\//.test(p)).slice(-45);
  const out = {}; let room = 3000000; for (const [key, body] of [...(W.replies || [])].reverse()) if (body.length < room) { room -= body.length; out[key] = { status: 200, body }; }
  await Promise.all(paths.map(async (path) => { try { const r = await realFetch.call(window, path, { credentials: 'same-origin', headers: { Accept: 'application/json', 'X-Hoard-Request': '1' }, signal: AbortSignal.timeout(5000) }); const body = await r.text(); if (body.length < 500000 && body.length < room) { room -= body.length; out[path] = { status: r.status, body }; } } catch { /* one less */ } }));
  return out;
}
const ago = (ms) => { const s = Math.max(0, Math.round(ms / 1000)); return s < 90 ? `${s} s` : `${Math.round(s / 60)} min`; };
const DOES = { click: ['pulsar', 'press'], double: ['doble clic en', 'double click on'], type: ['escribir en', 'type in'], key: ['tecla', 'key'], choose: ['elegir en', 'choose in'], go: ['ir a', 'go to'], drop: ['soltar en', 'drop on'], menu: ['menú de', 'menu of'], file: ['fichero en', 'file in'] };
export const stepText = (s) => `${say(DOES[s.do] || [s.do, s.do])} ${s.do === 'go' ? s.url.replace(location.origin, '') : s.do === 'key' ? s.key : s.on?.name ? `«${s.on.name}»` : s.on?.sel || ''}${s.do === 'type' || s.do === 'choose' ? `: ${squash(s.value, 60)}` : ''}`;

// ------------------------------------------------------------------------------------------------------------ pointing

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
:host{all:initial;position:fixed;inset:0;width:100%;height:100%;margin:0;padding:0;border:0;background:none;overflow:visible;pointer-events:none;display:block}
.marca{position:fixed;box-shadow:0 0 0 2px var(--hoard-acento),0 0 0 3px rgba(0,0,0,.45);border-radius:2px;pointer-events:none}
.marca.zona{box-shadow:0 0 0 2px var(--hoard-acento),0 0 0 3px rgba(0,0,0,.45),0 0 0 200vmax rgba(0,0,0,.28)}
.que{position:fixed;height:24px;padding:0 8px;display:flex;align-items:center;gap:8px;border-radius:var(--hoard-r2);font-size:var(--hoard-f1);color:var(--hoard-tinta);pointer-events:none;max-width:min(420px,calc(100vw - 16px))}
.que b{font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.que span{color:var(--hoard-tinta-3);white-space:nowrap}
.ayuda{position:fixed;left:50%;top:14px;transform:translateX(-50%);height:34px;padding:0 5px 0 12px;display:flex;align-items:center;gap:12px;border-radius:var(--hoard-r3);pointer-events:auto;white-space:nowrap}
.ayuda b{font-weight:600}.ayuda span{display:flex;align-items:center;gap:5px;color:var(--hoard-tinta-2);font-size:var(--hoard-f1)}
.parte{position:fixed;width:348px;max-width:calc(100vw - 16px);max-height:calc(100vh - 16px);display:flex;flex-direction:column;pointer-events:auto;border-radius:var(--hoard-r3);overflow:hidden}
.parte form{display:flex;flex-direction:column;min-height:0}
.parte .foto{height:112px;flex:none;background:var(--hoard-pozo);display:grid;place-items:center;border-bottom:1px solid var(--hoard-linea);color:var(--hoard-tinta-3);overflow:hidden}
.parte .foto img{max-width:100%;max-height:112px;display:block}
.parte .dice{display:flex;align-items:center;gap:6px;padding:10px 10px 6px}.parte .dice .h-campo{flex:1;min-width:0;height:32px;font-size:var(--hoard-f2)}
.parte .off{padding:0 12px 6px;font-size:var(--hoard-f1);color:var(--hoard-tinta-2)}
.parte .lleva{display:flex;align-items:center;gap:6px;padding:0 4px 4px 12px;min-height:30px;font-size:var(--hoard-f1);color:var(--hoard-tinta-3)}.parte .lleva span{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.piezas{overflow:auto;border-top:1px solid var(--hoard-linea);padding:4px 0;scrollbar-width:thin;scrollbar-color:var(--hoard-tecla-alta) transparent}
.pieza>div{display:flex;align-items:center;gap:8px;min-height:28px;padding:0 12px;font-size:var(--hoard-f1)}.pieza label{display:flex;align-items:center;gap:8px;color:var(--hoard-tinta);white-space:nowrap}
.pieza .val{flex:1;min-width:0;text-align:right;color:var(--hoard-tinta-3);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;border:0;background:none;font:inherit;padding:0}.pieza button.val{cursor:pointer;text-decoration:underline;text-decoration-color:var(--hoard-linea);text-underline-offset:3px}.pieza button.val:hover{color:var(--hoard-tinta)}
.pieza ol{list-style:none;margin:0 0 6px;padding:0 12px 0 34px;font-size:var(--hoard-f0);line-height:17px;color:var(--hoard-tinta-2)}.pieza li{display:flex;gap:6px;align-items:flex-start;padding:2px 0;border-top:1px solid var(--hoard-linea-suave)}.pieza li>span{flex:1;min-width:0;overflow-wrap:anywhere;max-height:102px;overflow:auto;white-space:pre-wrap;scrollbar-width:thin}
.pieza li button{border:0;background:none;color:var(--hoard-tinta-3);cursor:pointer;padding:0;width:18px;height:18px;flex:none}.pieza li button:hover{color:var(--hoard-tinta)}.pieza li .h-ic{width:12px;height:12px}
.pieza[data-off] label,.pieza[data-off] .val{color:var(--hoard-tinta-off)}
.parte .h-pie{display:flex;justify-content:flex-end;gap:8px;padding:8px 10px 10px;border-top:1px solid var(--hoard-linea);flex:none;margin:0}
.hablando{color:var(--hoard-acento-tinta)}
@media (max-width:760px),(pointer:coarse){.parte{left:8px!important;right:8px;width:auto;top:auto!important;bottom:8px;max-height:70vh}.parte .dice .h-campo{height:42px;font-size:16px}.parte .h-btn{height:40px}.ayuda{height:44px}.ayuda .no-m,.que span{display:none}.pieza>div{min-height:40px}}
`);
let busy = null;
const roleWord = (role, tag) => say(ROLES[role] || ROLES[tag]) || t('area');
const MIC = 'M8 2.500a1.800 1.800 0 0 1 1.800 1.800v3.400a1.800 1.800 0 0 1-3.600 0V4.300A1.800 1.800 0 0 1 8 2.500zM4 7.500a4 4 0 0 0 8 0M8 11.500v2';

/** Point at something. `at` starts where the finger was; `el` skips the pointing. */
export function start({ at = null, el: given = null } = {}) {
  if (busy) { busy.close(); return null; }
  const before = doc.activeElement; const host = el('hoard-faults', { popover: 'manual' }); (doc.body || root).append(host);
  const raiz = shade(host); host.shadowRoot.adoptedStyleSheets = [...host.shadowRoot.adoptedStyleSheets, sheet];
  try { host.showPopover(); } catch { host.style.zIndex = '2147483600'; }
  W.paused = true;                                                        // what happens from here on is ours, not a step
  const clock = performance.now(); const dated = (list) => list.map((s) => ({ ...s, when: ago(clock - s.t), ago: Math.round(clock - s.t) }));
  const now = { steps: dated(W.steps).map((s) => ({ ...s, text: stepText(s) })), console: dated(W.console), requests: dated(W.requests), errors: dated(W.errors) };
  const frame = el('div.marca', { hidden: true }); const tag = el('div.que.h-suelto', { hidden: true }, el('b'), el('span'));
  const help = el('div.ayuda.h-suelto', null, el('b', null, t('wrong')), el('span.no-m', null, el('kbd.h-tecl', null, '↑'), el('kbd.h-tecl', null, '↓'), t('widen')), el('button.h-btn.h-btn-0.h-btn-s', { type: 'button', onclick: () => close() }, t('cancel'), el('kbd.h-tecl.no-m', null, 'Esc')));
  raiz.append(frame, tag, help);
  const cursor = new CSSStyleSheet(); cursor.replaceSync('*{cursor:crosshair!important}'); doc.adoptedStyleSheets = [...doc.adoptedStyleSheets, cursor];
  let node = null; let trail = []; let from = null; let area = null; let picking = true; let was = [innerWidth / 2, innerHeight / 2];
  const draw = ([x, y, w, h]) => { frame.hidden = tag.hidden = false; frame.style.cssText = `left:${x}px;top:${y}px;width:${w}px;height:${h}px`; tag.style.left = `${Math.max(8, Math.min(x, innerWidth - 240))}px`; tag.style.top = `${y > 34 ? y - 29 : Math.min(innerHeight - 30, y + h + 6)}px`; };
  const words = (a, b) => { tag.firstChild.textContent = a; tag.lastChild.textContent = b; };
  const show = (n) => { node = n; const r = boxOf(n); draw(r); const name = squash(W.nameOf(n), 44); const role = roleWord(W.roleOf(n), n.localName); words(name ? `${role} «${name}»` : role, `${r[2]}×${r[3]}`); };
  const useful = (n) => { let x = n; while (up(x) && x !== doc.body && (x.matches('path,g,use,circle,rect,line,polyline,polygon,tspan,b,strong,em,i,span:only-child') || x.getBoundingClientRect().width < 6)) x = up(x); return x; };
  const aim = (x, y) => { was = [x, y]; const hit = under(x, y); if (!hit || hit.closest(OURS)) return; const n = useful(hit); if (n !== trail[0]) { trail = [n]; show(n); } };
  const stop = (e) => { if (e.cancelable) e.preventDefault(); e.stopImmediatePropagation(); };
  const gate = {
    pointermove(e) {
      e.stopImmediatePropagation(); if (!picking) return;
      if (from && Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 6) { area = [Math.min(from[0], e.clientX), Math.min(from[1], e.clientY), Math.abs(e.clientX - from[0]), Math.abs(e.clientY - from[1])].map(Math.round); draw(area); frame.classList.add('zona'); words(t('area'), `${area[2]}×${area[3]}`); } else if (!from) aim(e.clientX, e.clientY);
    },
    pointerdown(e) { stop(e); if (picking) { from = [e.clientX, e.clientY]; if (e.pointerType === 'touch') aim(...from); } },
    pointerup(e) { stop(e); if (!picking || !from) return; from = null; if (area && area[2] > 8 && area[3] > 8) choose(); else { area = null; frame.classList.remove('zona'); if (node) choose(); } },
    keydown(e) {
      if (e.key === 'Escape' || e.key === 'F8') { stop(e); close(); return; }
      if (!picking) return; if (/^(Shift|Control|Alt|Meta|Tab)$/.test(e.key)) return; stop(e);
      if (e.key === 'ArrowUp' && node) { const p = up(node); if (p && p !== root) { trail.push(p); show(p); } } else if (e.key === 'ArrowDown') { if (trail.length > 1) { trail.pop(); show(trail[trail.length - 1]); } else aim(...was); } else if ((e.key === 'Enter' || e.key === ' ') && node) choose();
    },
  };
  // The watcher listens before the page does, so while pointing the page sees nothing and stays as it is: menus open, rows lit.
  const TOUCH = ['touchstart', 'touchmove', 'touchend', 'pointerover', 'pointerout', 'mouseover', 'mouseout', 'pointercancel'];
  const handle = (e) => {
    const inside = e.composedPath().includes(host); if (inside && !/^key/.test(e.type)) return;
    if (gate[e.type]) gate[e.type](e); else if (/over|out|move|start/.test(e.type)) e.stopImmediatePropagation(); else if (!/^key/.test(e.type)) stop(e);
    if (inside) e.stopImmediatePropagation();                             // what is typed here is not a shortcut of the app
  };
  W.gate = handle; for (const type of TOUCH) window.addEventListener(type, handle, { capture: true, passive: false });
  const settled = () => { picking = false; doc.adoptedStyleSheets = doc.adoptedStyleSheets.filter((s) => s !== cursor); setTimeout(() => { for (const type of TOUCH) window.removeEventListener(type, handle, { capture: true }); if (W.gate === handle) W.gate = busy ? (e) => { if (e.composedPath().includes(host) || e.key === 'Escape') handle(e); } : null; }, 350); };
  function close() { const typed = host.matches(':focus-within') || doc.activeElement === host; busy = null; settled(); W.paused = false; host.remove(); if (typed && before?.isConnected) before.focus?.({ preventScroll: true }); }
  function choose() {
    if (area) { let n = under(area[0] + area[2] / 2, area[1] + area[3] / 2) || doc.body; while (up(n) && up(n) !== root) { const r = n.getBoundingClientRect(); if (r.left <= area[0] + 4 && r.top <= area[1] + 4 && r.right >= area[0] + area[2] - 4 && r.bottom >= area[1] + area[3] - 4) break; n = up(n); } node = n; }
    const report = gather(node, area, now); settled(); help.remove(); tag.hidden = true; if (!area) draw(boxOf(node)); tag.hidden = true;
    const panel = parte(report, close); raiz.append(panel.node); panel.ready();
  }
  busy = { close, host };
  if (given) { node = given; choose(); } else if (at) aim(...at);
  return busy;
}

/** Everything a report takes. The page is copied here, before the panel is drawn. */
function gather(node, area, now) {
  const ground = [doc.body, root].map((n) => rgba(cs(n).backgroundColor)).find((c) => c[3] > 0.5); const theme = root.dataset.theme || root.dataset.hubTheme || (ground ? (lum(ground) < 0.35 ? 'dark' : 'light') : /dark/.test(cs(root).colorScheme) ? 'dark' : 'light');
  return {
    ...now, place: describe(node, area), zone: area || boxOf(node), title: doc.title, screen: location.pathname + location.search + location.hash,
    window: { width: innerWidth, height: innerHeight, dpr: devicePixelRatio, theme, lang: root.lang || navigator.language, touch: matchMedia('(pointer: coarse)').matches, scheme: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light', engine: (/(Electron|Chrome|Firefox|Version)\/[\d.]+/.exec(navigator.userAgent) || [''])[0], framed: window.top !== window },
    build: [...doc.scripts].map((s) => s.src && file(s.src)).filter((s) => s && !s.startsWith('/api/family/')).slice(0, 12), state: stateNow(), shot: shoot().catch(() => null), answers: answersNow().catch(() => ({})),
  };
}
const post = (path, body) => realFetch.call(window, W.route + path, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Hoard-Request': '1' }, credentials: 'same-origin', body: JSON.stringify(body) });
/** Hand it over. The app keeps it when the Hub is off. */
async function keepIt(body) {
  try {
    const r = await post('report', body); const d = await r.json().catch(() => ({})); if (!r.ok || d.ok === false) throw new Error(d.error || t('failed'));
    doc.dispatchEvent(new CustomEvent('hoard-fault', { detail: d }));
    toast(d.waiting ? t('later') : t('kept'), { iconName: 'ok', actions: d.id ? [{ title: t('undo'), run: () => post('forget', { id: d.id }).then(() => toast(t('undone')), () => toast(t('failed'), { bad: true })) }] : [] });
  } catch (error) { toast(error.message || t('failed'), { bad: true, ms: 12000, actions: [{ title: t('again'), run: () => keepIt(body) }] }); }
}

function parte(report, close) {
  const { zone, place } = report; const off = new Set(); let whole = true; let shot = null; let answers = null; let open = false; let version = null; const drop = { steps: new Set(), console: new Set(), requests: new Set(), answers: new Set() };
  const input = el('input.h-campo', { type: 'text', name: 'words', 'aria-label': t('words'), placeholder: t('words'), autocomplete: 'off' });
  const photo = el('div.foto', null, el('span.h-carga', null, t('drawing'))); const line = el('span'); const list = el('div.piezas', { hidden: true });
  const more = el('button.h-btn.h-btn-0.h-btn-s', { type: 'button', 'aria-expanded': 'false', onclick: () => { open = !open; more.textContent = t(open ? 'fold' : 'inside'); more.setAttribute('aria-expanded', String(open)); list.hidden = !open; draw(); fit(); } }, t('inside'));
  const wrong = [...new Set(place.wrong.map((w) => w.kind))].slice(0, 3).map((k) => say(WRONG[k])).filter(Boolean);
  let ear = null; const quiet = () => { const e = ear; ear = null; e?.stop?.(); };
  const mic = el('button.h-btn.h-btn-i', { type: 'button', hidden: true, 'aria-label': t('talk'), title: t('talk'), onpointerdown: (e) => { e.preventDefault(); try { ear = window.hoardGestures.dictate(input, {}); } catch (error) { toast(error.message, { bad: true }); return; } mic.setPointerCapture?.(e.pointerId); mic.classList.add('hablando'); ear.done.catch((error) => toast(error.message, { bad: true })).finally(() => { mic.classList.remove('hablando'); input.focus(); }); }, onpointerup: quiet, onpointercancel: quiet }, icon(MIC));
  if (typeof window.hoardGestures?.dictate === 'function') Promise.resolve(window.hoardGestures.canDictate?.() ?? true).then((can) => { mic.hidden = !can; }, () => {});
  const kept = (key) => report[key].filter((_, i) => !drop[key].has(i)); const kb = (n) => (n < 1024 ? `${n} B` : `${Math.round(n / 1024)} KB`);
  const what = `${roleWord(place.role, place.tag)}${place.name ? ` «${squash(place.name, 30)}»` : ''}`; const mine = () => Object.entries(answers || {}).filter((_, i) => !drop.answers.has(i));
  const pieces = () => [
    ['picture', shot ? `${shot.width}×${shot.height}` : shot === null ? '…' : t('none'), null],
    ['place', what, [report.screen, place.sel, place.heading, place.components.join(' › '), ...place.rules.slice(-4).map((r) => `${r.selector} { ${r.css} }`)].filter(Boolean)],
    ['steps', String(kept('steps').length), report.steps.map((s) => `${s.when}  ${s.text}`)], ['console', String(kept('console').length), report.console.map((c) => c.text)],
    ['requests', String(kept('requests').length), report.requests.map((r) => [`${r.method} ${r.path}`, r.status || r.error, r.answer].filter(Boolean).join('  '))],
    ['version', version ? [version.version, version.commit?.slice(0, 7)].filter(Boolean).join(', ') || '…' : '…', report.build], ['window', `${report.window.width}×${report.window.height}, ${t(report.window.theme === 'light' ? 'light' : 'dark')}`, null],
    ['state', String(Object.keys(report.state.local).length + Object.keys(report.state.session).length + report.state.fields.length), [...Object.entries(report.state.local), ...Object.entries(report.state.session)].map(([k, v]) => `${k}: ${squash(v, 160)}`).concat(report.state.fields.map((f) => `${f.sel}: ${f.value}`))],
    ['answers', answers ? (mine().length ? `${mine().length}, ${kb(mine().reduce((n, [, a]) => n + a.body.length, 0))}` : '0') : '…', answers && Object.entries(answers).map(([p, a]) => `${squash(p, 140)}  ${kb(a.body.length)}`)],
  ];
  const opened = new Set();
  function draw() {
    const rows = pieces().filter(([, v]) => v !== '0'); line.textContent = rows.filter(([k]) => !off.has(k)).map(([k]) => t(k).toLowerCase()).join(', ').replace(/^./, (c) => c.toUpperCase()); line.title = line.textContent; if (!open) return; const at = list.scrollTop;
    list.replaceChildren(...rows.map(([key, value, items]) => el('div.pieza', off.has(key) ? { 'data-off': '' } : null,
      el('div', null, el('label', null, el('input.h-cas', { type: 'checkbox', checked: !off.has(key), onchange: () => { if (!off.delete(key)) off.add(key); draw(); paint(); } }), t(key)), items && items.length ? el('button.val', { type: 'button', title: value, onclick: () => { if (!opened.delete(key)) opened.add(key); draw(); fit(); } }, value) : el('span.val', null, value)),
      key === 'picture' && !off.has(key) ? el('div', { style: 'padding-left:34px' }, el('label', null, el('input.h-cas', { type: 'checkbox', checked: whole, onchange: () => { whole = !whole; paint(); } }), t('whole'))) : null,
      opened.has(key) && items ? el('ol', null, items.map((text, i) => (drop[key]?.has(i) ? null : el('li', null, el('span', null, text), drop[key] ? el('button', { type: 'button', 'aria-label': t('remove'), title: t('remove'), onclick: () => { drop[key].add(i); draw(); } }, icon('x')) : null)))) : null)));
    list.scrollTop = at;
  }
  function paint() { photo.hidden = off.has('picture'); if (shot) photo.replaceChildren(el('img', { src: crop(shot, zone, whole ? 70 : 28).url, alt: '' })); else if (shot === undefined) photo.replaceChildren(el('span', null, `${t('picture')}: ${t('none')}`)); fit(); }
  async function send() {
    const words = input.value.trim(); quiet(); close(); const get = (key, value) => (off.has(key) ? undefined : value); shot = await report.shot; answers = await report.answers; const cut = shot && !off.has('picture') ? crop(shot, zone) : null;
    keepIt({ v: 1, words, lang: lang(), at: Date.now() / 1000, title: report.title, zone, screen: get('place', report.screen), place: get('place', place), picture: cut ? (whole ? { whole: shot.url, size: [shot.width, shot.height] } : { crop: cut.url, box: cut.box }) : undefined,
      steps: get('steps', kept('steps')), console: get('console', kept('console')), requests: get('requests', kept('requests')), errors: get('console', report.errors), window: get('window', report.window), build: get('version', report.build), state: get('state', report.state), answers: get('answers', Object.fromEntries(mine())) });
  }
  const node = el('div.parte.h-suelto', { role: 'dialog', 'aria-label': t('wrong') }, el('form', { onsubmit: (e) => { e.preventDefault(); send(); } }, photo, el('div.dice', null, input, mic), wrong.length ? el('div.off', null, `${t('off')}: ${wrong.join(', ')}`) : null, el('div.lleva', null, line, more), list, el('div.h-pie', null, el('button.h-btn', { type: 'button', onclick: close }, t('cancel')), el('button.h-btn.h-btn-1', { type: 'submit' }, t('send')))));
  function fit() {
    const [x, y, w, h] = zone; const wide = node.offsetWidth; const high = node.offsetHeight; const gap = 12; let left; let top = Math.max(8, Math.min(y, innerHeight - high - 8));
    if (x + w + gap + wide < innerWidth) left = x + w + gap; else if (x - gap - wide > 0) left = x - gap - wide; else { left = Math.max(8, Math.min(x, innerWidth - wide - 8)); top = y + h + gap + high < innerHeight ? y + h + gap : y - gap - high > 0 ? y - gap - high : Math.max(8, innerHeight - high - 8); }
    node.style.left = `${left}px`; node.style.top = `${top}px`;
  }
  report.shot.then((s) => { shot = s || undefined; if (node.isConnected) { paint(); draw(); } }); report.answers.then((a) => { answers = a; if (node.isConnected) draw(); });
  realFetch.call(window, W.route + 'version', { credentials: 'same-origin', headers: { 'X-Hoard-Request': '1' } }).then((r) => (r.ok ? r.json() : null)).then((v) => { version = v || {}; draw(); }).catch(() => { version = {}; });
  return { node, ready: () => { draw(); fit(); input.focus({ preventScroll: true }); } };
}

// ------------------------------------------------------------------------------------------------------------ it is fixed

/** Said once, where it happened. */
export function fixed(rows) {
  post('told', { ids: rows.map((r) => r.id) }).catch(() => {}); const one = rows.length === 1 ? rows[0] : null; const both = (v) => (v && typeof v === 'object' ? v[lang()] || v.es || v.en : String(v || ''));
  toast(one ? t('fixed', squash(both(one.text), 90)) : t('fixedMany', rows.length), { iconName: 'ok', ms: 14000, actions: one ? [...(one.url ? [{ title: t('before'), run: () => window.open(one.url, '_blank', 'noopener') }] : []), { title: t('still'), quiet: true, run: () => { post('still', { id: one.id }).catch(() => {}); start(); } }] : [] });
}

const api = { start, describe, measure, find, shoot, fixed, stepText, answers: answersNow, watch: W };
window.hoardFaults = Object.assign(window.hoardFaults || {}, api);
export default api;
