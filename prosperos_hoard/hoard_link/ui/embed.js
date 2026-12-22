// embed.js — things of one app shown inside the documents of another (docs/commons/embeds.md).
// Plain browser JavaScript, no build. Python apps serve it at /api/family/embed.js (hoard_link/fam_inlays.py), Node ones too
// (js/hoard-commons/fam-inlays.js); js/hoard-commons/embed.js is the copy of hoard_link/ui/embed.js. It uses gestures.js.
//
//   <script type="module" src="/api/family/embed.js"></script>
//   <hoard-embed uri="hoard://nightingale/table/12" part="rows=1-12" mode="live" revision="…" seen="…">Ventas por mes</hoard-embed>
//
// The element paints the snapshot named by `seen`, kept by this app: at once when it was painted before, only near the
// screen when it was not, and never asking the other app. One question per document says whether the originals have changed;
// what has changed is shown in its place, before and after, to keep or discard.
//
//   hoardEmbeds.attach(editor, {
//     host: 'hoard://atlas/file/9' | () => uri,      the document
//     insert(mark, { x, y, snapshot }) {},           put this text in it (x, y: where it was dropped; none: at the cursor)
//     change({ from, to }) {},                       the text `from` is now `to` ('' takes it out); without it the embeds are read only
//   }) → stop()
//   hoardEmbeds.choose({ uri, host, part, mode })    the window that picks a thing and its part → { mark, embed, snapshot } or null
//   hoardEmbeds.make(uri, { part, mode, host })      the same without asking
//   hoardEmbeds.check(host)                          ask again now
//   <hoard-embed brief …>                           only the line under it, for an app that draws the thing in a block of its own
//   <hoard-embedded uri="hoard://…"></hoard-embedded>   the documents that show a thing, and what it has inside
//
// Events: `hoard-embed-change` { from, to, host } on the element (cancelable, for an app that does not use attach) and
// `hoard-embed-state` { host, items } on document.

import gestures, { paint, parse, asThing, provide, palette, openThing, preview, toast, dragData, DRAG_TYPE,
  el, icon, windowed, ask, both, lang, appName, toneOf, when, typeName, markdown, loadNames, previewOf } from './gestures.js';

const FAMILY = new URL('.', import.meta.url).pathname;
const HERE = FAMILY + 'embeds';
const HUB = FAMILY + 'hub';
const doc = document;
const TEXT = {
  es: { rows: (a, b) => (a === b ? `fila ${a}` : `filas ${a} a ${b}`), columns: (n) => `${n} columnas`, page: (n) => `página ${n}`, cropped: 'recorte', to: 'a',
    open: 'Abrir el original', part: 'Elegir otra parte', live: 'Al día', fixed: 'Fijo', toFixed: 'Dejarlo fijo como está', toLive: 'Que siga al original', remove: 'Quitar', turn: 'Girar', still: 'Dejar de girar',
    stopped: (a, d) => `${a} está apagado. Así estaba el ${d}`, missing: (a) => `${a} no está instalado`, hub: 'El Hub no responde', gone: 'El original ya no existe', lost: 'Esta parte ya no está en el original',
    changed: 'El original ha cambiado', kept: 'El original ha cambiado y te quedaste con la de antes', see: 'Ver', hide: 'Ocultar', bring: 'Traer lo de ahora', keep: 'Conservar', discard: 'Descartar', before: 'Antes', after: 'Ahora',
    none: 'No se ha podido traer', empty: 'Sin contenido', of: (a, b) => `${a} de ${b} filas`, day: (d) => `${d}`, loop: 'Este documento ya está dentro de esa cosa',
    embed: 'Incrustar', embedThing: 'Incrustar una cosa', embedNamed: (n) => `Incrustar ${n}`, search: 'Buscar una cosa', recent: 'Lo último', nothing: 'Nada con esas palabras', whole: 'Entera', which: 'Qué parte', how: 'Al cambiar el original', follow: 'Avisarme', stay: 'Dejarlo fijo',
    cancel: 'Cancelar', back: 'Volver', show: 'Como', table: 'Tabla', bars: 'Barras', line: 'Línea', area: 'Áreas', pie: 'Tarta', pickRows: 'Arrastra sobre las filas. Pulsa una columna para quitarla.', pickText: 'Selecciona el pasaje.', pickArea: 'Arrastra para recortar.', pickView: 'Gira la pieza hasta el ángulo que quieras.',
    section: 'Apartado', passage: 'Pasaje', from: 'Desde', until: 'Hasta', pageN: 'Página', done: (n) => `Incrustado: ${n}`, link: 'Dejar la dirección', choosePart: 'Elegir parte', loading: 'Cargando', reset: 'Entera otra vez', noFigures: 'No hay cifras que dibujar en esa parte', update: 'Cambiar' },
  en: { rows: (a, b) => (a === b ? `row ${a}` : `rows ${a} to ${b}`), columns: (n) => `${n} columns`, page: (n) => `page ${n}`, cropped: 'cropped', to: 'to',
    open: 'Open the original', part: 'Choose another part', live: 'Up to date', fixed: 'Fixed', toFixed: 'Fix it as it is', toLive: 'Follow the original', remove: 'Take out', turn: 'Turn', still: 'Stop turning',
    stopped: (a, d) => `${a} is off. This is how it was on ${d}`, missing: (a) => `${a} is not installed`, hub: 'The Hub is not answering', gone: 'The original no longer exists', lost: 'This part is no longer in the original',
    changed: 'The original has changed', kept: 'The original has changed and you kept the one before', see: 'See', hide: 'Hide', bring: 'Bring what it is now', keep: 'Keep', discard: 'Discard', before: 'Before', after: 'Now',
    none: 'It could not be brought', empty: 'No content', of: (a, b) => `${a} of ${b} rows`, day: (d) => `${d}`, loop: 'This document is already inside that thing',
    embed: 'Embed', embedThing: 'Embed a thing', embedNamed: (n) => `Embed ${n}`, search: 'Find a thing', recent: 'Latest', nothing: 'Nothing with those words', whole: 'Whole', which: 'Which part', how: 'When the original changes', follow: 'Tell me', stay: 'Keep it fixed',
    cancel: 'Cancel', back: 'Back', show: 'As', table: 'Table', bars: 'Bars', line: 'Line', area: 'Areas', pie: 'Pie', pickRows: 'Drag over the rows. Press a column to leave it out.', pickText: 'Select the passage.', pickArea: 'Drag to crop.', pickView: 'Turn the piece to the angle you want.',
    section: 'Section', passage: 'Passage', from: 'From', until: 'To', pageN: 'Page', done: (n) => `Embedded: ${n}`, link: 'Leave the address', choosePart: 'Choose a part', loading: 'Loading', reset: 'Whole again', noFigures: 'There are no figures to draw in that part', update: 'Change' },
};
const t = (key, ...args) => { const v = TEXT[lang()][key]; return typeof v === 'function' ? v(...args) : v ?? key; };
const q = encodeURIComponent;
const day = (iso) => { const d = new Date(iso || 0); return Number.isNaN(d.getTime()) || !iso ? '' : d.toLocaleDateString(lang(), { day: 'numeric', month: 'short', ...(d.getFullYear() !== new Date().getFullYear() ? { year: 'numeric' } : {}) }); };

// ------------------------------------------------------------------------------------------------------------ marks and parts (as fam_inlays.py)

const KEYS = ['uri', 'part', 'mode', 'revision', 'seen', 'width'];
const PARTS = ['rows', 'cols', 'show', 'page', 'area', 'quote', 'before', 'after', 'section', 'view', 't', 'block'];
const MARK = /<hoard-embed\b((?:[^<>"]|"[^"]*")*)>([\s\S]*?)<\/hoard-embed\s*>/gi;
const escapeText = (s) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const escapeAttr = (s) => escapeText(s).replace(/"/g, '&quot;').replace(/'/g, '&#x27;');
const plainOf = (s) => { const box = doc.createElement('textarea'); box.innerHTML = String(s); return box.value; };
/** The canonical text of a mark {uri, part, mode, revision, seen, width, title}. */
export function markText(m) {
  return `<hoard-embed ${KEYS.filter((k) => m[k]).map((k) => `${k}="${escapeAttr(m[k])}"`).join(' ')}>${escapeText(String(m.title || '').replace(/\s+/g, ' ').trim())}</hoard-embed>`;
}
/** The marks of a text: [{uri, part, …, title, source, at}]. */
export function marksIn(text) {
  const out = [];
  for (const m of String(text ?? '').matchAll(MARK)) {
    const values = Object.fromEntries([...m[1].matchAll(/([a-zA-Z][\w-]*)\s*=\s*"([^"]*)"/g)].map((a) => [a[1].toLowerCase(), plainOf(a[2])]));
    if (parse(values.uri)) out.push({ part: '', mode: 'live', revision: '', seen: '', width: '', ...values, title: plainOf(m[2].replace(/<[^>]*>/g, '')).trim(), source: m[0], at: m.index });
  }
  return out;
}
const pack = (v) => String(v).replace(/[%;=<>"&#\x00-\x1f]/g, (c) => encodeURIComponent(c).replace(/[^%0-9A-F]/g, (x) => '%' + x.charCodeAt(0).toString(16).toUpperCase().padStart(2, '0')));
const short = (n) => String(Math.round(n * 1000) / 1000);
export function writePart(values) {
  return PARTS.filter((k) => values[k] !== undefined && values[k] !== null && values[k] !== '' && !(Array.isArray(values[k]) && !values[k].length)).map((k) => {
    const v = values[k];
    if (k === 'rows' || k === 't') return `${k}=${short(v[0])}-${v[1] === null || v[1] === undefined ? '' : short(v[1])}`;
    if (k === 'area' || k === 'view') { const n = v.map(short); while (k === 'view' && n.length > 2 && n[n.length - 1] === (n.length === 3 ? '1' : '0')) n.pop(); return `${k}=${n.join(',')}`; }
    if (k === 'cols') return `cols=${v.map((c) => pack(c).replace(/,/g, '%2C')).join(',')}`;
    return `${k}=${pack(v)}`;
  }).join(';');
}
export function readPart(part) {
  const out = {};
  for (const piece of String(part || '').split(';')) {
    const at = piece.indexOf('='); if (at < 1) continue; const k = piece.slice(0, at).trim(); const raw = piece.slice(at + 1); if (!PARTS.includes(k) || !raw) continue;
    let plain = raw; try { plain = decodeURIComponent(raw); } catch { /* as it came */ }
    if (k === 'rows' || k === 't') { const m = /^([\d.]*)(-?)([\d.]*)$/.exec(raw); if (m) out[k] = [+(m[1] || (k === 'rows' ? 1 : 0)), m[3] ? +m[3] : m[2] ? null : +m[1]]; }
    else if (k === 'page' || k === 'block') out[k] = parseInt(raw, 10) || 0;
    else if (k === 'area' || k === 'view') out[k] = raw.split(',').map(Number);
    else if (k === 'cols') out[k] = raw.split(',').map((c) => { try { return decodeURIComponent(c); } catch { return c; } });
    else out[k] = plain;
  }
  return out;
}
const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
export function partLabel(part) {
  const p = readPart(part); const out = [];
  if (p.rows) out.push(t('rows', p.rows[0], p.rows[1] ?? '…'));
  if (p.page) out.push(t('page', p.page));
  if (p.section) out.push(p.section);
  if (p.t) out.push(`${clock(p.t[0])}${p.t[1] ? ` ${t('to')} ${clock(p.t[1])}` : ''}`);
  if (p.area) out.push(t('cropped'));
  return out.join(', ');
}

// ------------------------------------------------------------------------------------------------------------ this app's snapshots

const kept = new Map();          // seen → snapshot, painted without waiting
const asked = new Map();
const heights = new Map();       // seen → height it took, so that nothing jumps while it loads
async function call(path, body) {
  let r; let data = null;
  try { r = await fetch(HERE + path, { method: body ? 'POST' : 'GET', credentials: 'same-origin', headers: { 'X-Hoard-Request': '1', ...(body ? { 'Content-Type': 'application/json' } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) }); } catch { r = null; }
  try { data = r && await r.json(); } catch { data = null; }
  if (!r || !r.ok || !data || data.ok === false) throw Object.assign(new Error(data?.reason === 'hub_down' || !r ? t('hub') : data?.reason === 'loop' ? t('loop') : data?.reason === 'no_figures' ? t('noFigures') : data?.error || t('none')), { reason: data?.reason || '', status: r?.status || 0 });
  return data;
}
const keepSnapshot = (s) => { if (s?.seen) { kept.set(s.seen, s); while (kept.size > 400) kept.delete(kept.keys().next().value); } return s; };
function snapshotOf(seen) {
  if (kept.has(seen)) return Promise.resolve(kept.get(seen));
  if (!asked.has(seen)) asked.set(seen, call('/' + q(seen)).then(keepSnapshot).finally(() => asked.delete(seen)));
  return asked.get(seen);
}
/** Embed a thing without asking anything: {mark, embed, snapshot}. */
export async function make(uri, { part = '', mode = 'live', host = '', title = '' } = {}) {
  const got = await call('', { uri, part, mode, host, title }); keepSnapshot(got.snapshot); return got;
}

// ------------------------------------------------------------------------------------------------------------ painting a snapshot in the flow of a document

const LOOK = `
:host{display:block;position:relative;margin:1em 0;text-indent:0;--hilo:color-mix(in srgb,currentColor 18%,transparent);--flojo:color-mix(in srgb,currentColor 62%,transparent);--roce:color-mix(in srgb,currentColor 6%,transparent);
  --luz:var(--hoard-acento,#c98a12);--velo:var(--hoard-acento-velo,color-mix(in srgb,var(--luz) 16%,transparent));font-family:var(--hoard-sans,system-ui,sans-serif);font-size:13px;line-height:20px;font-style:normal;font-weight:400;text-align:left;user-select:none;-webkit-user-select:none}
:host([hidden]){display:none}
:host(:focus-visible){outline:2px solid var(--luz);outline-offset:4px;border-radius:2px}
*{box-sizing:border-box}
figure{margin:0}
.v>*+*{margin-top:10px}
.v img{display:block;max-width:100%;max-height:min(70vh,620px);width:auto;height:auto;border-radius:2px}.v img[data-pieza]{max-height:min(56vh,420px)}
.v .chart svg{display:block;width:100%;height:auto;max-height:440px;font-family:inherit}
.v .chart .eje{stroke:var(--hilo)}.v .chart .txt{fill:var(--flojo)}.v .chart .fuerte{fill:currentColor}.v .chart :is(.punto,.porcion){stroke:var(--fondo,transparent)}
.tabla{overflow:auto;max-height:min(60vh,460px);scrollbar-width:thin;scrollbar-color:var(--hilo) transparent}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:4px 14px 4px 0;border-bottom:1px solid var(--hilo);text-align:left;vertical-align:top;font-weight:400;max-width:34em;overflow-wrap:anywhere}
th{font-weight:600;white-space:nowrap}
th:last-child,td:last-child{padding-right:2px}
.n{text-align:right;white-space:nowrap;overflow-wrap:normal}
.txt-b{font-family:inherit;max-width:72ch;font-size:14px;line-height:22px}
.txt-b>*{margin:0 0 .6em}.txt-b>:last-child{margin-bottom:0}.txt-b :is(h1,h2,h3,h4,h5){font-size:1.08em;font-weight:600}.txt-b :is(ul,ol){padding-left:1.4em}
.txt-b.cita{border-left:2px solid var(--hilo);padding-left:14px;font-family:var(--hoard-serif,Georgia,serif);font-size:15.5px;line-height:25px}
pre{margin:0;overflow:auto;max-height:420px;font:12.5px/19px var(--hoard-mono,ui-monospace,monospace);white-space:pre}
dl{margin:0;display:grid;grid-template-columns:max-content 1fr;gap:3px 16px}dt{color:var(--flojo)}dd{margin:0}
.ficha{display:grid;grid-template-columns:minmax(0,1fr);gap:12px 18px;align-items:start}
.ficha.foto{grid-template-columns:minmax(90px,30%) minmax(0,1fr)}.ficha.foto>:first-child{grid-row:1/span 4}.ficha>*+*{margin-top:0}
.colores{display:flex;flex-wrap:wrap;gap:10px}.colores span{display:block;font-size:12px}.colores i{display:block;width:64px;height:36px;border-radius:2px;box-shadow:inset 0 0 0 1px var(--hilo)}
.son{position:relative;height:132px}.giro{position:relative;aspect-ratio:4/3;max-height:min(70vh,620px)}
video{display:block;max-width:100%;max-height:min(70vh,560px);background:#0c0c0c;border-radius:2px}
.pie{display:flex;align-items:center;gap:0 8px;min-height:28px;margin-top:4px;color:var(--flojo);font-size:12px;line-height:16px;flex-wrap:wrap}
.pie .nombre{color:inherit;filter:contrast(1.4)}
.pie .de{display:inline-flex;align-items:center;gap:5px}
.pie .de i{width:3px;height:10px;border-radius:1px;background:var(--tono,currentColor)}
.pie .aviso{color:inherit}
.pie .hueco{flex:1 1 0}
.ac{display:inline-flex;gap:1px;opacity:0;transition:opacity .09s}
:host(:hover) .ac,:host(:focus-within) .ac,:host(:focus) .ac{opacity:1}
button{display:inline-flex;align-items:center;gap:6px;height:24px;padding:0 8px;margin:0;border:0;border-radius:4px;background:none;color:inherit;font:500 12px/1 var(--hoard-sans,system-ui);cursor:pointer;white-space:nowrap}
button:hover{background:var(--roce)}
button:focus-visible{outline:2px solid var(--luz);outline-offset:1px}
button.i{width:26px;padding:0;justify-content:center}
button.si{background:var(--luz);color:var(--hoard-sobre-acento,#201500);font-weight:600}
button.si:hover{filter:brightness(1.06)}
button svg{width:15px;height:15px;fill:none;stroke:currentColor;stroke-width:1.35;stroke-linecap:round;stroke-linejoin:round;flex:none}
:host([against]){contain:inline-size;margin:0}
.cambio{margin-top:8px;padding:8px 0 2px;border-top:1px solid var(--luz)}
.cambio .fila{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-top:8px;font-size:12.5px}
.cambio .fila span{flex:1 1 200px}
.dos{display:grid;grid-template-columns:1fr 1fr;gap:16px}.dos small{display:block;margin-bottom:4px;color:var(--flojo);font-size:12px}
ins{text-decoration:none;background:var(--velo);box-shadow:0 1px 0 var(--luz)}del{color:var(--flojo);text-decoration:line-through;text-decoration-thickness:1px}
tr.mas td{background:var(--velo)}tr.menos td{color:var(--flojo);text-decoration:line-through}
.falta{color:var(--flojo);padding:10px 0}
.espera{min-height:40px}
@media (hover:none),(pointer:coarse){.ac{opacity:1}button{height:36px}button.i{width:36px}.dos{grid-template-columns:1fr}}
@media print{.ac,.cambio .fila{display:none}}
`;
let lookSheet = null;
const isNumber = (v) => typeof v === 'number' || (/^[\s€$£]*[-+−]?[\d.,\s]*\d[\s%€$£a-zA-Z°²³]{0,5}$/.test(String(v)) && !/^\d{4}-\d\d/.test(String(v)));
const cell = (v) => (v === null || v === undefined ? '' : typeof v === 'number' ? v.toLocaleString(lang(), { maximumFractionDigits: 6, useGrouping: Math.abs(v) >= 10000 }) : typeof v === 'boolean' ? (v ? '✓' : '') : String(v));
const rightOf = (b) => (b.columns || (b.rows?.[0] || []).map(() => '')).map((_, i) => { const values = (b.rows || []).map((r) => r[i]).filter((v) => v !== null && v !== '' && v !== undefined); return values.length > 0 && values.filter(isNumber).length >= values.length * 0.6; });
const row = (cells, right, cls) => el('tr' + (cls ? '.' + cls : ''), null, cells.map((c, i) => el('td' + (right[i] ? '.n' : ''), null, c)));
const head = (b, right) => (b.columns?.length ? el('thead', null, el('tr', null, b.columns.map((c, i) => el('th' + (right[i] ? '.n' : ''), { scope: 'col' }, both(c))))) : null);
function tableOf(b) {
  const right = rightOf(b); const rows = b.rows || [];
  const more = b.total > rows.length ? el('p.falta', null, t('of', rows.length, b.total.toLocaleString(lang()))) : null;
  return [el('div.tabla', null, el('table', null, head(b, right), el('tbody', null, rows.map((r) => row(r.map(cell), right))))), more];
}
const prose = (b) => { const box = el('div.txt-b' + (b.quote ? '.cita' : '')); if (b.format === 'markdown') box.append(markdown(b.text)); else for (const p of String(b.text || '').split(/\n\s*\n/)) if (p.trim()) box.append(el('p', { style: 'white-space:pre-line' }, p.trim())); return box; };
/** One block of a snapshot as nodes; `later` collects what has to be undone. */
function blockNodes(b, data, later) {
  switch (b.as) {
    case 'table': return tableOf(b);
    case 'chart': {
      const box = el('div.chart'); const fall = () => { if (b.image) box.replaceChildren(el('img', { src: b.image, alt: '' })); };
      if (b.vector) fetch(b.vector, { credentials: 'same-origin' }).then((r) => (r.ok ? r.text() : Promise.reject())).then((text) => { const svg = new DOMParser().parseFromString(text, 'image/svg+xml').documentElement; if (svg.nodeName !== 'svg') throw 0; for (const bad of svg.querySelectorAll('script,foreignObject')) bad.remove(); svg.removeAttribute('width'); svg.removeAttribute('height'); svg.removeAttribute('font-family'); box.replaceChildren(doc.importNode(svg, true)); }).catch(fall); else fall();
      box.style.aspectRatio = `${b.width || 720}/${b.height || 400}`; box.style.maxHeight = '440px'; return [box];
    }
    case 'image': return [el('img', { src: b.src, alt: b.alt || data.title || '', loading: 'lazy', decoding: 'async', draggable: false, ...(b.width && b.height ? { width: String(b.width), height: String(b.height) } : {}) })];
    case 'mesh': return b.image ? [el('img', { src: b.image, alt: data.title || '', loading: 'lazy', decoding: 'async', draggable: false, 'data-pieza': '', ...(b.width && b.height ? { width: String(b.width), height: String(b.height) } : {}) })] : live(b, data, later, 'giro');
    case 'audio': return b.src ? live(b, data, later, 'son') : [el('img', { src: b.poster, alt: data.title || '' })];
    case 'video': {
      const v = el('video', { controls: true, preload: 'metadata', playsinline: true, ...(b.poster ? { poster: b.poster } : {}) });
      if (!b.src) return b.poster ? [el('img', { src: b.poster, alt: data.title || '' })] : [];
      v.src = b.src + (b.from ? `#t=${b.from}${b.to ? ',' + b.to : ''}` : ''); later.push(() => { v.pause(); v.removeAttribute('src'); v.load(); }); return [v];
    }
    case 'text': return [prose(b)];
    case 'code': return [el('pre', null, String(b.text || ''))];
    case 'facts': return [el('dl', null, (b.items || []).flatMap((f) => [el('dt', null, both(f.label)), el('dd', null, both(f.value))]))];
    case 'colors': return [el('div.colores', null, (b.items || []).map((c) => el('div', null, el('i', { style: `background:${/^#[0-9a-f]{3,8}$/i.test(c.value) ? c.value : 'transparent'}` }), el('span', null, both(c.name) || c.value))))];
    case 'link': case 'place': return [b.image ? el('img', { src: b.image, alt: '' }) : null, el('div', null, el('div', { style: 'font-weight:600' }, b.title || b.label || data.title || ''), b.url && /^https?:/i.test(b.url) ? el('a', { href: b.url, target: '_blank', rel: 'noopener', style: 'color:inherit' }, b.site || b.url) : b.lat !== undefined ? `${b.lat}, ${b.lon}` : '')].filter(Boolean);
    default: return [];
  }
}
/** Sound and models that turn are painted by gestures.js, in a box of their own. */
function live(b, data, later, cls) {
  const box = el('div.' + cls); const inner = el('div', { style: 'position:absolute;inset:0' }); box.append(inner);
  requestAnimationFrame(() => { if (box.isConnected) { const stop = paint(inner, { ...data, blocks: [b] }, { block: 0 }); box.angle = stop.angle; later.push(stop); } });
  return [box];
}
function painted(data, later) {
  const blocks = data.blocks || []; const nodes = blocks.map((b) => blockNodes(b, data, later).filter(Boolean)).filter((n) => n.length);
  if (!nodes.length) return el('div.v', null, el('div.falta', null, t('empty')));
  if (blocks.length < 2) return el('div.v', null, nodes.flat());
  return el('div.v', null, el('div.ficha' + (/^(image|mesh)$/.test(blocks[0].as) ? '.foto' : ''), null, nodes.map((n) => el('div', null, n))));
}

/** The longest run of rows both have, to pair the rows that stay. */
function paired(a, b, same) {
  const n = a.length, m = b.length; if (n * m > 250000) return [];
  const w = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i -= 1) for (let j = m - 1; j >= 0; j -= 1) w[i][j] = same(a[i], b[j]) ? w[i + 1][j + 1] + 1 : Math.max(w[i + 1][j], w[i][j + 1]);
  const out = []; for (let i = 0, j = 0; i < n && j < m;) if (same(a[i], b[j])) { out.push([i, j]); i += 1; j += 1; } else if (w[i + 1][j] >= w[i][j + 1]) i += 1; else j += 1;
  return out;
}
/** Before and after in one table: what a cell said struck beside what it says, new rows lit and those that go struck. */
function tableDiff(a, b) {
  const right = rightOf(b); const old = a.rows || [], now = b.rows || []; const key = (r) => JSON.stringify(r[0] ?? null);
  const pairs = paired(old, now, (x, y) => key(x) === key(y)); const body = []; let i = 0, j = 0; const at = (b.columns || []).map((c) => (a.columns || []).findIndex((x) => both(x) === both(c)));
  const column = (k) => (at.length ? at[k] : k);
  const gone = (r) => row((b.columns?.length ? b.columns : r).map((_, k) => cell(r[column(k)])), right, 'menos'); const fresh = (r) => row(r.map(cell), right, 'mas');
  let quiet = 0; const still = [];
  const settle = (last) => { if (!still.length) return; const show = still.length > 6 ? [...(body.length ? still.slice(0, 2) : []), el('tr', null, el('td', { colspan: String(Math.max(1, right.length)), style: 'color:var(--flojo)' }, '…')), ...(last ? [] : still.slice(-2))] : still.slice(); body.push(...show); still.length = 0; quiet += 1; };
  const step = (pi, pj) => { while (i < pi) { settle(); body.push(gone(old[i])); i += 1; } while (j < pj) { settle(); body.push(fresh(now[j])); j += 1; } };
  for (const [pi, pj] of pairs) {
    step(pi, pj); const x = old[pi], y = now[pj]; const differs = y.some((v, k) => column(k) < 0 || cell(v) !== cell(x[column(k)]));
    const node = row(y.map((v, k) => { const was = column(k) < 0 ? '' : cell(x[column(k)]); const is = cell(v); return was === is ? is : [was ? el('del', null, was) : null, was ? ' ' : null, el('ins', null, is || '–')]; }), right);
    if (differs) { settle(); body.push(node); } else still.push(node);
    i = pi + 1; j = pj + 1;
  }
  step(old.length, now.length); settle(true);
  return el('div.tabla', null, el('table', null, head(b, right), el('tbody', null, body)));
}
function wordDiff(a, b) {
  const cut = (s) => String(s || '').match(/\s+|[\p{L}\p{N}_]+|[^\s\p{L}\p{N}_]/gu) || []; const x = cut(a), y = cut(b); const box = el('div.txt-b.cita', { style: 'white-space:pre-line' }); let i = 0, j = 0; const pairs = paired(x, y, (u, v) => u === v);
  if (!pairs.length && x.length) { box.append(el('del', null, a), ' ', el('ins', null, b)); return box; }
  for (const [pi, pj] of [...pairs, [x.length, y.length]]) { const out = x.slice(i, pi).join(''), add = y.slice(j, pj).join(''); if (out) box.append(el('del', null, out)); if (out && add) box.append(' '); if (add) box.append(el('ins', null, add)); if (pi < x.length) box.append(x[pi]); i = pi + 1; j = pj + 1; }
  return box;
}
/** What each kind gives to <hoard-compare>: only what is seen, never the numbers and files behind a drawing. */
const only = (...keys) => (block) => ({ blocks: [Object.fromEntries(['as', ...keys].filter((k) => block[k] !== undefined).map((k) => [k, block[k]]))] });
const COMPARED = { text: only('text', 'format'), table: only('columns', 'rows'), mesh: only('src', 'size_mm', 'image') };
function difference(before, after, later) {
  const a = before?.blocks || [], b = after.blocks || []; const alone = a.length === 1 && b.length === 1 && a[0].as === b[0].as ? a[0].as : '';
  if (COMPARED[alone] && customElements.get('hoard-compare')) {       // the family's own before and after, when the page has it
    const view = el('hoard-compare', { bare: true, 'before-label': t('before'), 'after-label': t('after') }); view.data = { before: COMPARED[alone](a[0]), after: COMPARED[alone](b[0]) }; const box = el('div', null, view); box.dataset.compara = ''; return box;
  }
  if (a.length === 1 && b.length === 1 && a[0].as === 'table' && b[0].as === 'table') return tableDiff(a[0], b[0]);
  if (a.length === 1 && b.length === 1 && a[0].as === 'text' && b[0].as === 'text' && a[0].text.length + b[0].text.length < 9000) return wordDiff(a[0].text, b[0].text);
  return el('div.dos', null, before ? el('div', null, el('small', null, t('before')), painted(before, later)) : null, el('div', null, el('small', null, t('after')), painted(after, later)));
}

// ------------------------------------------------------------------------------------------------------------ <hoard-embed>

const alive = new Set();
class HoardEmbed extends HTMLElement {
  static get observedAttributes() { return ['uri', 'part', 'mode', 'seen', 'host', 'title', 'against']; }
  #later = []; #near = null; #turn = 0; #open = false; #turning = false; #shown = ''; #words = null;
  connectedCallback() {
    if (!this.shadowRoot) {
      this.attachShadow({ mode: 'open' });
      if (!lookSheet) { lookSheet = new CSSStyleSheet(); lookSheet.replaceSync(LOOK); }
      this.shadowRoot.adoptedStyleSheets = [lookSheet];
    }
    if (!this.hasAttribute('tabindex')) this.tabIndex = 0;
    this.setAttribute('contenteditable', 'false');
    alive.add(this); this.#start(); if (!this.hasAttribute('still')) later(this.host);
  }
  disconnectedCallback() { alive.delete(this); this.#near?.disconnect(); this.#near = null; this.#clear(); this.#shown = ''; }
  attributeChangedCallback(name, a, b) { if (a !== b && this.isConnected && this.shadowRoot) { this.#open = false; if (name === 'seen' || name === 'uri' || name === 'part') { this.state = null; if (!this.hasAttribute('still')) later(this.host); } this.#start(); } }
  /** The mark this element shows. */
  get mark() { const at = (k) => this.getAttribute(k) || ''; return { uri: at('uri'), part: at('part'), mode: at('mode') === 'fixed' ? 'fixed' : 'live', revision: at('revision'), seen: at('seen'), width: at('width'), title: this.textContent.trim() }; }
  get host() { return hostOf(this); }
  set host(value) { if (value) this.setAttribute('host', value); else this.removeAttribute('host'); }   // a framework writes attributes as properties
  get key() { return `${this.getAttribute('uri')}|${this.getAttribute('part') || ''}|${this.getAttribute('seen') || ''}`; }
  #clear() { this.#later.forEach((f) => { try { f(); } catch { /* it was already gone */ } }); this.#later = []; }
  #start() {
    const seen = this.getAttribute('seen') || ''; if (this.getAttribute('width')) this.style.width = /^\d+%?$/.test(this.getAttribute('width')) ? this.getAttribute('width').replace(/^(\d+)$/, '$1px') : '';
    if (seen && kept.has(seen)) { this.#paint(kept.get(seen)); return; }
    if (seen && heights.has(seen)) this.style.minHeight = heights.get(seen) + 'px';
    if (!this.shadowRoot.firstChild) this.shadowRoot.replaceChildren(el('div.espera'));
    this.#near?.disconnect(); this.#near = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { this.#near.disconnect(); this.#load(); } }, { rootMargin: '700px' }); this.#near.observe(this);
  }
  async #load() {
    const turn = ++this.#turn; const m = this.mark;
    try {
      let data = null;
      if (m.seen) data = await snapshotOf(m.seen).catch((e) => { if (e.status !== 404) throw e; return null; });
      if (!data) {                                    // a mark written by hand, or pasted from another app: it is brought now
        const got = await make(m.uri, { part: m.part, mode: m.mode, host: this.host, title: m.title }); data = got.snapshot;
        if (turn === this.#turn && this.isConnected) this.#say({ ...m, seen: got.embed.seen, revision: got.embed.revision || '', title: got.embed.title });
      }
      if (turn === this.#turn && this.isConnected) this.#paint(data);
    } catch (error) { if (turn === this.#turn && this.isConnected) this.#fail(error); }
  }
  #fail(error) {
    const m = this.mark; const p = parse(m.uri);
    this.shadowRoot.replaceChildren(el('figure', null, el('div.falta', null, `${m.title || m.uri}. ${error.message}`), el('figcaption.pie', null, p ? el('span.de', null, appName(p.app)) : null, el('span.hueco'), el('button', { type: 'button', onclick: () => this.#load() }, lang() === 'es' ? 'Reintentar' : 'Retry'), this.#can() ? el('button', { type: 'button', onclick: () => this.#say(null) }, t('remove')) : null)));
  }
  #can() { return Boolean(targetOf(this)?.change) || this.hasAttribute('editable'); }
  /** Tell the document that this mark is now another one (or none). */
  #say(to) {
    const from = this.mark; const target = targetOf(this); const detail = { host: this.host, from: this.source || markText(from), to: to ? markText(to) : '', mark: to, element: this };
    const event = new CustomEvent('hoard-embed-change', { bubbles: true, composed: true, cancelable: true, detail });
    const done = !this.dispatchEvent(event) || (target?.change ? target.change(detail) !== false : false);
    if (done && !to) call('/removed', { host: this.host, marks: [markText(from)] }).catch(() => {});
    if (done && to && this.isConnected) { this.source = undefined; for (const k of KEYS) if (to[k]) this.setAttribute(k, to[k]); else this.removeAttribute(k); if (to.title && this.textContent.trim() !== to.title) this.textContent = to.title; }
    return done;
  }
  paint() { const s = kept.get(this.getAttribute('seen')); if (s && this.shadowRoot) this.#paint(s); }
  async #paint(data) {
    this.#near?.disconnect(); const st = this.state || {}; const m = this.mark; const p = parse(m.uri) || {}; const name = appName(p.app) || data.app_name;
    const pending = st.state === 'changed' && st.decided !== 'discarded' && m.mode === 'live'; const other = st.state === 'changed' && !pending; const brief = this.hasAttribute('brief'); const showing = (pending && !brief) || ((other || pending) && this.#open);
    const print = JSON.stringify([m, data.seen, st.state, st.now, st.decided, st.why, showing, this.#can(), this.#turning, this.#open, brief, lang()]); if (print === this.#shown) return; this.#shown = print;
    let after = null; if (showing && st.now) { after = kept.get(st.now); if (!after) { this.#shown = ''; snapshotOf(st.now).then(() => this.isConnected && this.paint(), () => {}); } }
    const against = this.getAttribute('against');
    if (against) {                                      // in a proposal: only what changes from the version there was
      const before = kept.get(against) || await snapshotOf(against).catch(() => null); if (!this.isConnected || print !== this.#shown) return;
      this.#clear(); this.shadowRoot.replaceChildren(el('figure', null, before ? difference(before, data, this.#later) : painted(data, this.#later))); this.style.minHeight = ''; return;
    }
    this.#clear(); const view = painted(data, this.#later);
    if (this.#turning) { const b = data.blocks.find((x) => x.as === 'mesh'); view.querySelector('[data-pieza]')?.replaceWith(...live(b, data, this.#later, 'giro')); }
    const words = st.state === 'gone' ? t('gone') : st.state === 'lost' ? t('lost') : st.why === 'stopped' || st.why === 'never_seen' ? t('stopped', name, day(data.taken)) : st.why === 'not_installed' ? t('missing', name) + '. ' + day(data.taken) : st.why === 'hub_down' ? '' : pending && brief ? t('changed') : other ? (st.decided === 'discarded' ? t('kept') : t('changed')) : m.mode === 'fixed' ? `${t('fixed')}, ${day(data.taken)}` : '';
    const tool = (ic, label, run) => el('button.i', { type: 'button', title: label, 'aria-label': label, onclick: (e) => { e.stopPropagation(); run(); } }, icon(ic));
    const mesh = data.blocks?.find((b) => b.as === 'mesh' && b.src && b.image); const can = this.#can();
    const pie = el('figcaption.pie', null, el('span.nombre', null, [m.title || data.title, partLabel(m.part)].filter(Boolean).join(', ')), el('span.de', { style: `--tono:${toneOf(p.app)}` }, el('i'), name), words ? el('span.aviso', null, words) : null,
      (other || (pending && brief)) && !this.#open ? el('button', { type: 'button', onclick: () => { this.#open = true; this.paint(); } }, t('see')) : null, el('span.hueco'),
      el('span.ac', null, mesh ? tool('mesh', t(this.#turning ? 'still' : 'turn'), () => { this.#turning = !this.#turning; this.paint(); }) : null, tool('open', t('open'), () => openThing({ uri: m.uri, title: m.title, app: p.app })),
        can ? tool('design', t('part'), () => this.edit()) : null, can ? tool(m.mode === 'fixed' ? 'play' : 'pause', t(m.mode === 'fixed' ? 'toLive' : 'toFixed'), () => this.#say({ ...m, mode: m.mode === 'fixed' ? 'live' : 'fixed' })) : null, can ? tool('trash', t('remove'), () => this.#say(null)) : null));
    let change = null;
    if (showing && after) {
      const reason = this.#words || t('changed'); const act = (keep) => () => this.decide(keep);
      change = el('div.cambio', { role: 'group', 'aria-label': t('changed') }, difference(data, after, this.#later), el('div.fila', null, el('span', null, both(reason)),
        pending ? el('button', { type: 'button', onclick: act(false) }, t('discard')) : el('button', { type: 'button', onclick: () => { this.#open = false; this.paint(); } }, t('hide')),
        pending && !st.change && !can ? null : other && !can && !st.change ? null : el('button.si', { type: 'button', onclick: act(true) }, t(pending ? 'keep' : 'bring'))));
    }
    // With the difference on screen the one before is already in it: a table or a passage is not shown twice.
    const twice = change && data.blocks?.length === 1 && /^(table|text)$/.test(data.blocks[0].as);
    this.shadowRoot.replaceChildren(el('figure', null, brief || twice || (change && change.querySelector('.dos,[data-compara]')) ? null : view, change, pie));
    this.style.minHeight = ''; this.setAttribute('aria-label', [m.title || data.title, name].join(', ')); if (data.seen) requestAnimationFrame(() => { if (this.isConnected && this.offsetHeight) heights.set(data.seen, this.offsetHeight); });
  }
  /** Keep what the original is now, or stay with the one before. */
  async decide(keep) {
    const st = this.state || {}; const m = this.mark;
    try {
      if (st.proposal && st.change && st.decided === 'pending') {
        const s = window.hoardProposals?.store?.(this.host);
        if (s?.changes?.some((c) => c.id === st.change)) await s.decide({ [keep ? 'keep' : 'discard']: [st.change] });
        else {
          const r = await fetch(`${FAMILY}proposals/${q(st.proposal)}/decide`, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', 'X-Hoard-Request': '1' }, body: JSON.stringify({ [keep ? 'keep' : 'discard']: [st.change] }) });
          const got = await r.json(); if (!r.ok || !got.ok || got.failed?.length) throw new Error(got.error || t('none'));
          doc.dispatchEvent(new CustomEvent('hoard-proposal-applied', { detail: { uri: this.host, kept: got.kept || [], undone: [] } }));
        }
        this.state = { ...st, decided: keep ? 'kept' : 'discarded' }; this.paint(); if (keep) setTimeout(() => this.isConnected && later(this.host), 1200); return;
      }
      if (!keep) { this.state = { ...st, decided: 'discarded' }; refused.add(`${this.key}|${st.now}`); this.paint(); return; }
      const now = marksIn(st.mark || '')[0]; if (now) this.#say({ ...m, seen: now.seen, revision: now.revision }); else { const got = await call('/update', { mark: markText(m) }); keepSnapshot(got.snapshot); this.#say({ ...m, ...got.embed }); }
    } catch (error) { toast(error.message || t('none'), { bad: true, ms: 7000 }); }
  }
  async edit() { const m = this.mark; const got = await choose({ uri: m.uri, part: m.part, mode: m.mode, host: this.host, title: m.title, editing: true }); if (got) this.#say({ ...m, ...got.embed }); }
  set state(value) { this._state = value; this.#words = value?.reason || null; } get state() { return this._state || null; }
}

// ------------------------------------------------------------------------------------------------------------ is it still as the original?

const targets = new Map();        // attached editors: root → options
const refused = new Set();
const targetOf = (node) => { for (let n = node; n; n = n.parentElement || n.getRootNode()?.host) if (targets.has(n)) return targets.get(n); return null; };
const said = (v) => String(typeof v === 'function' ? v() || '' : v || '');
const hostOf = (node) => said(targetOf(node)?.host) || node.closest('[data-hoard-host]')?.dataset.hoardHost || node.closest('[host]')?.getAttribute('host') || said(api.host) || doc.querySelector('meta[name="hoard-thing"]')?.content || '';
const waiting = new Map(); const last = new Map();
function later(host, ms = 500) { if (waiting.has(host)) return; waiting.set(host, setTimeout(() => { waiting.delete(host); (window.requestIdleCallback || setTimeout)(() => check(host)); }, ms)); }
/** Ask once for every embed of a document on this page. */
export async function check(host = said(api.host)) {
  if (!host) return []; const own = [...alive].filter((x) => !x.hasAttribute('still') && x.host === host && x.getAttribute('seen')); if (!own.length) return [];
  last.set(host, Date.now()); let items = [];
  try { items = (await call('/check', { host, lang: lang(), marks: [...new Set(own.map((x) => markText(x.mark)))] })).items || []; } catch { return []; }
  const by = new Map(items.map((i) => [`${i.uri}|${i.part || ''}|${i.seen || ''}`, i]));
  for (const x of alive) { if (x.host !== host) continue; const found = by.get(x.key); if (found) { if (refused.has(`${x.key}|${found.now}`)) found.decided = 'discarded'; x.state = found; x.paint(); } }
  doc.dispatchEvent(new CustomEvent('hoard-embed-state', { detail: { host, items } }));
  return items;
}
const again = (age) => { for (const host of new Set([...alive].filter((x) => !x.hasAttribute('still')).map((x) => x.host))) if (Date.now() - (last.get(host) || 0) > age) later(host, 200); };
addEventListener('focus', () => again(15000)); doc.addEventListener('visibilitychange', () => { if (!doc.hidden) again(15000); });
setInterval(() => { if (!doc.hidden && alive.size) again(60000); }, 20000);
doc.addEventListener('hoard-proposal-applied', () => setTimeout(() => again(0), 900));

// ------------------------------------------------------------------------------------------------------------ putting one in: drop, paste, Ctrl K

let current = null;               // the editor the person was last in
export function attach(root, options = {}) {
  targets.set(root, options); const own = root.hasAttribute('data-hoard-own-drop'); root.setAttribute('data-hoard-own-drop', '');
  const enter = () => { current = root; }; const ours = (e) => [...(e.dataTransfer?.types || [])].includes(DRAG_TYPE);
  const over = (e) => { if (!ours(e)) return; e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; root.style.setProperty('outline', '2px solid var(--hoard-acento,#ecb84f)'); };
  const leave = () => root.style.removeProperty('outline');
  const drop = (e) => { leave(); if (!ours(e)) return; const things = dragData(e).filter((x) => x.uri); if (!things.length) return; e.preventDefault(); e.stopPropagation(); current = root; const at = { x: e.clientX, y: e.clientY }; (async () => { for (const thing of things) await place(root, thing, at); })(); };
  const paste = (e) => {
    const text = (e.clipboardData?.getData('text/plain') || '').trim(); if (!/^hoard:\/\/\S+$/.test(text) || !parse(text)) return;
    e.preventDefault(); e.stopPropagation(); place(root, asThing(text) || { uri: text }, null, text);
  };
  root.addEventListener('focusin', enter); root.addEventListener('pointerdown', enter, true); root.addEventListener('dragover', over); root.addEventListener('dragleave', leave); root.addEventListener('drop', drop, true); root.addEventListener('paste', paste, true);
  if (!current) current = root; const inside = [...alive].filter((x) => root.contains(x)); for (const x of inside) x.paint();
  if (inside.some((x) => !x.hasAttribute('still') && !x.state)) later(said(options.host));      // they were on the page before it said which document it is
  return () => { targets.delete(root); if (current === root) current = null; if (!own) root.removeAttribute('data-hoard-own-drop'); root.removeEventListener('focusin', enter); root.removeEventListener('pointerdown', enter, true); root.removeEventListener('dragover', over); root.removeEventListener('dragleave', leave); root.removeEventListener('drop', drop, true); root.removeEventListener('paste', paste, true); };
}
const target = () => { if (current && current.isConnected && targets.has(current)) return current; return [...targets.keys()].reverse().find((r) => r.isConnected && r.getClientRects().length) || null; };
/** Bring a thing whole and put it in, with a way to choose a part or to leave the bare address. */
async function place(root, thing, at, address = '') {
  const o = targets.get(root); if (!o) return; const host = said(o.host); const part = partOf(address || thing.uri);
  const note = toast(t('loading'), { ms: 0 });
  try {
    const got = await make(thing.uri, { part, host }); await o.insert(got.mark, { ...(at || {}), snapshot: got.snapshot, embed: got.embed });
    note.update({ text: t('done', got.embed.title || thing.title || ''), ms: 9000, actions: [
      { title: t('choosePart'), quiet: true, run: async () => { const other = await choose({ uri: thing.uri, host, part: got.embed.part || '', mode: 'live', editing: true }); if (other) o.change?.({ host, from: got.mark, to: other.mark, mark: other.embed }); } },
      address && o.change && o.links !== false && { title: t('link'), quiet: true, run: () => o.change({ host, from: got.mark, to: address, mark: null }) }].filter(Boolean) });
  } catch (error) { note.update({ text: error.message, bad: true, ms: 8000 }); if (address) o.insert(address, at || {}); }
}
const partOf = (uri) => { const at = String(uri).indexOf('#'); const hash = at < 0 ? '' : String(uri).slice(at + 1).replace(/&/g, ';'); return hash.includes('=') ? writePart(readPart(hash)) : ''; };
async function insertChosen(uri = '') { const root = target(); if (!root) return; const o = targets.get(root); const host = said(o.host); const got = await choose({ uri, host }); if (got) await o.insert(got.mark, { snapshot: got.snapshot, embed: got.embed }); }

provide('embeds', async (text, things, signal) => {
  const root = target(); if (!root) return []; const host = said(targets.get(root).host); const rows = [];
  const chosen = things.filter((x) => x.uri && x.uri !== host && !x.page);
  for (const x of chosen.slice(0, 3)) rows.push({ group: t('embed'), title: t('embedNamed', x.title || typeName(x.type)), icon: x.type || 'document', weight: 9, keywords: 'incrustar insertar embed insert', run: () => insertChosen(x.uri) });
  if (!chosen.length) rows.push({ group: t('embed'), title: t('embedThing'), icon: 'plus', weight: 9, keywords: 'incrustar insertar tabla imagen cita pieza embed insert', run: () => insertChosen() });
  const words = text.replace(/^\s*(incrustar|insertar|embed|insert)\s*/i, '').trim();
  if (words.length > 1) for (const x of (await ask(`/api/things?limit=5&q=${q(words)}`, { signal })).things || []) if (x.uri !== host) rows.push({ group: t('embed'), title: t('embedNamed', x.title), detail: `${appName(x.app)}, ${both(x.type_label).toLowerCase()}`, icon: x.type, always: true, weight: 5, run: () => insertChosen(x.uri) });
  return rows;
});

// ------------------------------------------------------------------------------------------------------------ the window that picks a thing and its part

const PICK = `
.inc{position:fixed;left:50%;top:6vh;transform:translateX(-50%);width:min(1080px,calc(100vw - 32px));height:min(760px,88vh);display:flex;flex-direction:column;overflow:hidden}
.inc .cuerpo{grid-template-columns:minmax(0,1fr) 292px}
.inc .buscar{display:flex;flex-direction:column;min-height:0;flex:1}
.inc .buscar input{height:44px;border:0;border-bottom:1px solid var(--hoard-linea);background:none;padding:0 16px;font:400 15px var(--hoard-sans);color:var(--hoard-tinta);outline:none}
.inc .buscar input::placeholder{color:var(--hoard-tinta-3)}
.inc .cosas-i{flex:1;overflow:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(168px,1fr));gap:18px 14px;padding:16px;align-content:start;grid-auto-rows:max-content;scrollbar-width:thin}
.inc .una{display:flex;flex-direction:column;justify-content:flex-end;gap:5px;padding:0;border:0;background:none;color:inherit;font:inherit;text-align:left;cursor:pointer;min-width:0}
.inc .una .mm{height:112px;border-radius:2px;overflow:hidden;background:var(--hoard-pozo);box-shadow:0 0 0 1px rgba(0,0,0,.3)}
.inc .una:hover .mm{box-shadow:0 0 0 1px var(--hoard-tinta-3)}.inc .una:focus-visible{outline:2px solid var(--hoard-acento);outline-offset:4px;border-radius:2px}
.inc .una b{font-weight:500;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.inc .una small{color:var(--hoard-tinta-3);font-size:var(--hoard-f1);display:flex;align-items:center;gap:5px;white-space:nowrap;overflow:hidden}
.inc .lado-i{border-left:1px solid var(--hoard-linea);padding:14px;display:flex;flex-direction:column;gap:14px;overflow:auto}
.inc .lado-i h3{margin:0 0 6px;font-size:var(--hoard-f1);font-weight:600}.inc .lado-i p{margin:0;color:var(--hoard-tinta-3);font-size:var(--hoard-f1);line-height:18px}
.inc .lado-i .h-seg button{padding:0 9px}.inc .lado-i .fin{margin-top:auto;display:flex;gap:8px;justify-content:flex-end}
.inc .ver{padding:0}.inc .elige{padding:16px;min-height:100%;user-select:none}
.inc .elige table{border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:13px}.inc .elige :is(th,td){padding:4px 12px;border-bottom:1px solid var(--hoard-linea-suave);text-align:left;white-space:nowrap;max-width:320px;overflow:hidden;text-overflow:ellipsis}
.inc .elige th{position:sticky;top:0;background:var(--hoard-alza);cursor:pointer;font-weight:600}.inc .elige th[aria-pressed=false],.inc .elige td.fuera{color:var(--hoard-tinta-off)}.inc .elige th[aria-pressed=false]{text-decoration:line-through}
.inc .elige tr.den td{background:var(--hoard-elegido,var(--hoard-pasar))}.inc .elige .n{text-align:right}.inc .elige td:first-child{box-shadow:inset 2px 0 0 transparent}.inc .elige tr.den td:first-child{box-shadow:inset 2px 0 0 var(--hoard-acento)}
.inc .leer{user-select:text;max-width:68ch;margin:0 auto;padding:28px 24px 60px;font:400 15px/25px var(--hoard-serif)}.inc .leer ::selection{background:var(--hoard-acento-velo);color:var(--hoard-tinta)}
.inc .hojas{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:14px;padding:16px}.inc .hojas button{padding:0;border:0;background:none;cursor:pointer;color:inherit;font:inherit}.inc .hojas img{width:100%;display:block;border-radius:2px;box-shadow:0 0 0 1px rgba(0,0,0,.3)}
.inc .hojas button[aria-pressed=true] img{box-shadow:0 0 0 2px var(--hoard-acento)}
.inc .foto-i{position:relative;margin:16px;display:inline-block;cursor:crosshair;line-height:0}.inc .foto-i img{max-width:100%;max-height:calc(88vh - 130px);display:block}.inc .foto-i i{position:absolute;box-shadow:0 0 0 1.5px var(--hoard-acento),0 0 0 4000px rgba(0,0,0,.45);pointer-events:none}.inc .foto-i{overflow:hidden}
.inc .giro-i{position:absolute;inset:0}.inc .muestra{padding:20px;color:var(--hoard-tinta)}
@media (max-width:760px){.inc{inset:0;transform:none;width:100%;height:100%;top:0;left:0;border-radius:0}.inc .cuerpo{grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr) auto}.inc .lado-i{border-left:0;border-top:1px solid var(--hoard-linea);max-height:44vh}}
`;
let pickSheet = null;
const viaHub = (v) => (typeof v === 'string' && v.startsWith('/api/embeds/') ? HUB + v : v);
/** What a part looks like now, straight from the Hub: nothing is stored until the person says so. */
async function look(uri, part, host) {
  const got = await ask(`/api/embeds/take?uri=${q(uri)}&part=${q(part || '')}&host=${q(host || '')}`).catch((e) => { throw new Error(e.body?.reason === 'no_figures' ? t('noFigures') : e.body?.reason === 'loop' ? t('loop') : e.message); });
  const files = Object.fromEntries(Object.entries(got.files || {}).map(([sha, m]) => [sha, viaHub(m.src)]));
  const walk = (n) => (Array.isArray(n) ? n.map(walk) : n && typeof n === 'object' ? (Object.keys(n).length === 1 && n.file ? files[n.file] : Object.fromEntries(Object.entries(n).map(([k, v]) => [k, walk(v)]))) : n);
  return { ...got, blocks: walk(got.blocks) };
}
/** Pick a thing (unless `uri` says it) and the part of it → {mark, embed, snapshot}, or null when it is closed. */
export function choose({ uri = '', host = '', part = '', mode = 'live', title = '', editing = false } = {}) {
  return new Promise((resolve) => {
    let result = null; let clean = []; const undo = () => { clean.forEach((f) => { try { f(); } catch { /* gone */ } }); clean = []; };
    const box = windowed('inc', t('embed'), { onclose: () => { undo(); resolve(result); } }); const { panel } = box;
    const shadow = panel.getRootNode(); if (!pickSheet) { pickSheet = new CSSStyleSheet(); pickSheet.replaceSync(PICK); } if (!shadow.adoptedStyleSheets.includes(pickSheet)) shadow.adoptedStyleSheets = [...shadow.adoptedStyleSheets, pickSheet];
    const close = () => el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': t('cancel'), onclick: () => box.close() }, icon('x'));
    loadNames();
    if (uri) second(asThing(uri) || { uri }); else first();

    function first() {
      undo(); const input = el('input', { type: 'text', placeholder: t('search'), 'aria-label': t('search'), autocomplete: 'off', spellcheck: 'false' }); const list = el('div.cosas-i'); let timer = 0; let turn = 0;
      const fill = async () => {
        const mine = ++turn; let found = []; try { found = (await ask(`/api/things?limit=36&q=${q(input.value.trim())}`)).things || []; } catch (error) { list.replaceChildren(el('div.espera', null, error.message)); return; }
        if (mine !== turn) return; const rows = found.filter((x) => x.uri !== host);
        list.replaceChildren(...(rows.length ? rows.map((x) => el('button.una', { type: 'button', onclick: () => second(x) }, el('div.mm', null, el('hoard-preview', { uri: x.uri, type: x.type, small: true, fill: true, style: 'height:100%' })), el('b', { title: x.title }, x.title), el('small', null, el('i.h-canal', { style: `--hoard-tono:${toneOf(x.app)}` }), `${appName(x.app)}, ${both(x.type_label).toLowerCase()}`))) : [el('div.espera', null, t('nothing'))]));
      };
      input.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(fill, 140); });
      input.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === 'ArrowDown') { const one = list.querySelector('.una'); if (one) { e.preventDefault(); if (e.key === 'Enter') one.click(); else one.focus(); } } });
      list.addEventListener('keydown', (e) => { const all = [...list.querySelectorAll('.una')]; const i = all.indexOf(shadow.activeElement); if (i < 0) return; const across = Math.max(1, Math.round(list.clientWidth / (all[0].offsetWidth + 14))); const step = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: across, ArrowUp: -across }[e.key]; if (!step) return; e.preventDefault(); (all[i + step] || (step < 0 ? input : all[all.length - 1])).focus(); });
      panel.replaceChildren(el('div.cab', null, el('b', null, t('embedThing')), el('span.crece'), close()), el('div.buscar', null, input, list)); input.focus(); fill();
    }

    async function second(thing) {
      undo(); const values = readPart(part || partOf(thing.uri)); const clean0 = { ...values }; let way = mode; let shown = null;
      const name = el('b.corta', null, title || thing.title || ''); const view = el('div.ver', null, el('div.espera', null, el('span.h-carga', null, t('loading')))); const side = el('div.lado-i'); const options = el('div'); const trouble = el('p', { role: 'alert', style: 'color:var(--hoard-peligro-tinta)' });
      const done = el('button.h-btn.h-btn-1', { type: 'button', onclick: async () => {
        done.disabled = true; trouble.textContent = '';
        try { result = await make(thing.uri, { part: writePart(values), mode: way, host, title }); box.close(); } catch (error) { trouble.textContent = error.message; done.disabled = false; }
      } }, t(editing ? 'update' : 'embed'));
      const follow = el('div.h-seg', { role: 'group', 'aria-label': t('how') }, [['live', 'follow'], ['fixed', 'stay']].map(([k, label]) => el('button', { type: 'button', 'aria-pressed': String(way === k), onclick: (e) => { way = k; [...e.currentTarget.parentElement.children].forEach((b) => b.setAttribute('aria-pressed', String(b === e.currentTarget))); } }, t(label))));
      side.append(options, el('div', null, el('h3', null, t('how')), follow), trouble, el('div.fin', null, el('button.h-btn.h-btn-0', { type: 'button', onclick: () => (editing || uri ? box.close() : first()) }, t(editing || uri ? 'cancel' : 'back')), done));
      panel.replaceChildren(el('div.cab', null, icon(thing.type || 'document'), name, el('span.t2.corta', { style: 'flex:0 1 auto' }, appName((parse(thing.uri) || {}).app)), el('span.crece'), close()), el('div.cuerpo', null, view, side)); done.focus();
      const whole = () => { for (const k of PARTS) delete values[k]; second({ ...thing, uri: thing.uri.split('#')[0] }); part = ''; };
      const heading = (help) => [el('h3', null, t('which')), help ? el('p', null, help) : null].filter(Boolean);
      const wait = (promise) => promise.catch((error) => { view.replaceChildren(el('div.espera', null, error.message)); done.disabled = true; return null; });
      const bare = thing.uri.split('#')[0]; let info = null;
      try { info = await previewOf(bare); } catch { info = null; }
      if (!name.textContent && info?.title) name.textContent = info.title; if (info?.type) panel.querySelector('.cab .h-ic')?.replaceWith(icon(info.type));
      const kinds = (info?.blocks || []).map((b) => b.as); const kind = String(info?.type || thing.type || '').split('/')[0]; const main = values.block !== undefined ? '' : /^(character|place|contact|item|product|recipe|task|deadline|expense|game|card|voice|model|style)$/.test(kind) ? '' : kinds.find((k) => k !== 'facts');
      if (main === 'table') {
        const all = await wait(look(bare, '', host)); if (!all) return; const b = all.blocks[0] || { columns: [], rows: [] }; const names = b.columns; const right = rightOf(b);
        let cols = new Set(values.cols || names); let range = values.rows ? [values.rows[0], values.rows[1] ?? b.rows.length] : [1, b.rows.length]; let from = 0;
        const body = el('tbody', null, b.rows.map((r) => row(r.map(cell), right))); const heads = names.map((n, i) => el('th' + (right[i] ? '.n' : ''), { tabindex: '0', role: 'button', onclick: () => { if (cols.has(n) && cols.size > 1) cols.delete(n); else cols.add(n); draw(); } }, n));
        const table = el('div.elige', null, el('table', null, el('thead', null, el('tr', null, heads)), body)); const seg = el('div.h-seg', { role: 'group', 'aria-label': t('show') }); const count = el('p');
        const draw = async () => {
          if (cols.size === names.length) delete values.cols; else values.cols = names.filter((n) => cols.has(n)); if (range[0] <= 1 && range[1] >= b.rows.length) delete values.rows; else values.rows = range;
          heads.forEach((h, i) => h.setAttribute('aria-pressed', String(cols.has(names[i])))); [...body.children].forEach((tr, i) => { tr.classList.toggle('den', i + 1 >= range[0] && i + 1 <= range[1]); [...tr.children].forEach((td, k) => td.classList.toggle('fuera', !cols.has(names[k]) || i + 1 < range[0] || i + 1 > range[1])); });
          count.textContent = `${t('rows', range[0], range[1])}, ${cols.size === 1 ? [...cols][0] : t('columns', cols.size)}`; [...seg.children].forEach((x) => x.setAttribute('aria-pressed', String((values.show || 'table') === x.dataset.k))); done.disabled = false; trouble.textContent = '';
          if (values.show) { try { const drawn = await look(bare, writePart(values), host); undo(); const frame = el('div.muestra'); const root2 = frame.attachShadow({ mode: 'open' }); root2.adoptedStyleSheets = [sheetOf()]; root2.append(painted(drawn, clean)); chart.replaceChildren(frame); } catch (error) { chart.replaceChildren(); trouble.textContent = error.message; done.disabled = true; } } else chart.replaceChildren();
        };
        const chart = el('div'); const at = (e) => { const tr = e.composedPath()[0].closest?.('tbody tr'); return tr ? [...body.children].indexOf(tr) + 1 : 0; };
        body.addEventListener('pointerdown', (e) => { from = at(e); if (from) { if (e.shiftKey) range = [Math.min(range[0], from), Math.max(range[0], from)]; else range = [from, from]; draw0(); } }); body.addEventListener('pointerover', (e) => { if (!from || !(e.buttons & 1)) return; const n = at(e); if (n) { range = [Math.min(from, n), Math.max(from, n)]; draw0(); } }); const up = () => { if (from) { from = 0; draw(); } }; addEventListener('pointerup', up); clean.push(() => removeEventListener('pointerup', up));
        const draw0 = () => { const show = values.show; delete values.show; draw(); if (show) values.show = show; };
        seg.append(...['table', 'bars', 'line', 'area', 'pie'].map((k) => el('button', { type: 'button', 'data-k': k, onclick: () => { if (k === 'table') delete values.show; else values.show = k; draw(); } }, t(k))));
        view.replaceChildren(chart, table); options.replaceChildren(...heading(t('pickRows')), el('div', { style: 'height:8px' }), count, el('button.h-btn.h-btn-s', { type: 'button', style: 'margin:8px 0 14px', onclick: () => { cols = new Set(names); range = [1, b.rows.length]; draw(); } }, t('reset')), el('h3', null, t('show')), seg); draw(); return;
      }
      if (main === 'text') {
        const all = await wait(look(bare, '', host)); if (!all) return; const b = all.blocks[0]; const page = el('div.leer'); if (b.format === 'markdown') page.append(markdown(b.text)); else page.append(...String(b.text).split(/\n\s*\n/).map((p) => el('p', { style: 'white-space:pre-line' }, p)));
        const said2 = el('p'); const heads = b.format === 'markdown' ? [...String(b.text).matchAll(/^#{1,6}\s+(.*?)\s*#*$/gm)].map((m) => m[1].replace(/[*_`]/g, '')) : [];
        const tell = () => { said2.textContent = values.quote ? `«${values.quote.slice(0, 160)}${values.quote.length > 160 ? '…' : ''}»` : values.section || t('whole'); if (select) select.value = values.section || ''; };
        const select = heads.length > 1 ? el('select.h-sel', { 'aria-label': t('section'), style: 'width:100%', onchange: () => { delete values.quote; delete values.before; delete values.after; if (select.value) values.section = select.value; else delete values.section; tell(); [...page.children].find((n) => /^H\d$/.test(n.tagName) && n.textContent === select.value)?.scrollIntoView({ block: 'start', behavior: 'smooth' }); } }, el('option', { value: '' }, t('whole')), heads.map((h) => el('option', { value: h }, h))) : null;
        const grab = () => { const s = shadow.getSelection ? shadow.getSelection() : getSelection(); if (!s || s.isCollapsed || !s.rangeCount) return; let text = s.toString().replace(/\s+/g, ' ').trim(); if (text.length < 3) return; const full = [...page.children].map((n) => n.innerText.trim()).join(' ').replace(/\s+/g, ' '); let i = full.indexOf(text); if (i >= 0) { let end = i + text.length; const word = /[\p{L}\p{N}]/u; while (i > 0 && word.test(full[i - 1]) && word.test(full[i])) i -= 1; while (end < full.length && word.test(full[end]) && word.test(full[end - 1])) end += 1; if (/[.!?…]/.test(full[end] || '')) end += 1; text = full.slice(i, end); } delete values.section; values.quote = text; values.before = i > 0 ? full.slice(Math.max(0, i - 40), i).trim() : ''; values.after = i >= 0 ? full.slice(i + text.length, i + text.length + 40).trim() : ''; tell(); };
        page.addEventListener('pointerup', () => setTimeout(grab)); page.addEventListener('keyup', grab); view.replaceChildren(page); options.replaceChildren(...heading(t('pickText')), el('div', { style: 'height:8px' }), said2, el('button.h-btn.h-btn-s', { type: 'button', style: 'margin:8px 0', onclick: whole }, t('reset')), ...(select ? [el('h3', { style: 'margin-top:10px' }, t('section')), select] : [])); tell(); return;
      }
      if (main === 'gallery' || main === 'document') {
        const b = info.blocks.find((x) => x.as === main); values.page = values.page || 1; const total = main === 'gallery' ? b.total || b.images.length : b.pages || 1;
        const number = el('input.h-campo', { type: 'number', min: '1', max: String(total), value: String(values.page), 'aria-label': t('pageN'), style: 'width:76px' }); const shot = el('div.muestra'); let turn = 0; const sheets = main === 'gallery' && b.images.length > 1 ? el('div.hojas', null, b.images.map((im, i) => el('button', { type: 'button', 'data-n': String(i + 1), title: im.alt || String(i + 1), onclick: () => { values.page = i + 1; draw(); } }, el('img', { src: im.src, alt: im.alt || String(i + 1), loading: 'lazy' })))) : null;
        const draw = async () => { number.value = values.page; if (sheets) { [...sheets.children].forEach((x) => x.setAttribute('aria-pressed', String(+x.dataset.n === values.page))); return; } const mine = ++turn; const got = await wait(look(bare, writePart(values), host)); if (got && mine === turn) { done.disabled = false; shot.replaceChildren(el('img', { src: got.blocks[0].src || got.blocks[0].image, alt: '', style: 'max-width:100%;background:#fff;border-radius:2px;box-shadow:var(--hoard-s2)' })); view.replaceChildren(shot); } };
        number.addEventListener('change', () => { values.page = Math.max(1, Math.min(total, parseInt(number.value, 10) || 1)); draw(); }); if (sheets) view.replaceChildren(sheets); options.replaceChildren(...heading(), el('label.h-dato', null, el('span', null, t('pageN')), el('span', { style: 'display:flex;gap:8px;align-items:center' }, number, el('span.t3', null, `/ ${total}`)))); draw(); return;
      }
      if (main === 'mesh') {
        const b = info.blocks.find((x) => x.as === 'mesh'); const frame = el('div.giro-i'); view.replaceChildren(frame); const stop = paint(frame, { ...info, blocks: [{ ...b, view: values.view }] }, { block: 0 }); clean.push(stop);
        const read = () => { const a = stop.angle?.(); if (a) values.view = a.map((n) => Math.round(n * 1000) / 1000); }; done.addEventListener('pointerdown', read, true); done.addEventListener('click', read, true); done.addEventListener('keydown', read, true); options.replaceChildren(...heading(t('pickView'))); return;
      }
      if (main === 'image') {
        const got = await wait(look(bare, '', host)); if (!got) return; const img = el('img', { src: got.blocks[0].src, alt: '', draggable: false }); const cut = el('i', { hidden: true }); const frame = el('div.foto-i', null, img, cut); let start = null;
        const draw = () => { const a = values.area; cut.hidden = !a; if (a) cut.style.cssText = `left:${a[0] * 100}%;top:${a[1] * 100}%;width:${a[2] * 100}%;height:${a[3] * 100}%`; }; const spot = (e) => { const r = frame.getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]; };
        frame.addEventListener('pointerdown', (e) => { frame.setPointerCapture(e.pointerId); start = spot(e); }); frame.addEventListener('pointermove', (e) => { if (!start) return; const n = spot(e); values.area = [Math.min(start[0], n[0]), Math.min(start[1], n[1]), Math.abs(n[0] - start[0]), Math.abs(n[1] - start[1])]; draw(); }); frame.addEventListener('pointerup', () => { start = null; if (values.area && (values.area[2] < 0.02 || values.area[3] < 0.02)) { delete values.area; draw(); } });
        view.replaceChildren(frame); options.replaceChildren(...heading(t('pickArea')), el('button.h-btn.h-btn-s', { type: 'button', style: 'margin:8px 0', onclick: () => { delete values.area; draw(); } }, t('reset'))); draw(); return;
      }
      if (main === 'audio' || main === 'video') {
        const b = info.blocks.find((x) => x.as === main); const frame = el('div.giro-i'); view.replaceChildren(frame); clean.push(paint(frame, info, { block: info.blocks.indexOf(b) })); const long = b.seconds || 0;
        const field = (label, key, fallback) => { const input = el('input.h-campo', { type: 'text', inputmode: 'numeric', value: clock(values.t ? values.t[key] ?? long : fallback), 'aria-label': label, style: 'width:76px' }); input.addEventListener('change', () => { const m = /^(?:(\d+):)?(\d+(?:[.,]\d+)?)$/.exec(input.value.trim()); const now = values.t ? [...values.t] : [0, long]; now[key] = m ? Math.min(long || 1e9, (+m[1] || 0) * 60 + +m[2].replace(',', '.')) : fallback; if (now[0] >= (now[1] ?? 1e9)) now[1] = long; values.t = now; if (now[0] <= 0 && now[1] >= long) delete values.t; input.value = clock(now[key]); }); return el('label.h-dato', null, el('span', null, label), input); };
        options.replaceChildren(...heading(), field(t('from'), 0, 0), field(t('until'), 1, long)); return;
      }
      const got = await wait(look(bare, writePart(clean0), host)); if (!got) return; const frame = el('div.muestra'); const inner = frame.attachShadow({ mode: 'open' }); inner.adoptedStyleSheets = [sheetOf()]; inner.append(painted(got, clean)); view.replaceChildren(frame); options.replaceChildren(...heading(), el('p', null, t('whole')));
    }
  });
}
function sheetOf() { if (!lookSheet) { lookSheet = new CSSStyleSheet(); lookSheet.replaceSync(LOOK); } return lookSheet; }

// ------------------------------------------------------------------------------------------------------------ where a thing is shown

const WHERE = `:host{display:block;font:400 var(--hoard-f2,13px)/20px var(--hoard-sans,system-ui);color:var(--hoard-tinta,inherit)}:host([hidden]){display:none}
h3{margin:0 0 2px;font-size:var(--hoard-f1,12.5px);font-weight:500;color:var(--hoard-tinta-3,GrayText)}h3:not(:first-child){margin-top:10px}
a{display:flex;align-items:center;gap:8px;min-height:27px;padding:2px 6px;margin:0 -6px;border-radius:5px;color:inherit;text-decoration:none;cursor:pointer}a:hover{background:var(--hoard-pasar,rgba(128,128,128,.12))}a:focus-visible{outline:2px solid var(--hoard-acento,Highlight)}
i{width:3px;height:11px;border-radius:1px;flex:none;background:var(--t,currentColor)}b{font-weight:400;flex:0 1 auto;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}small{margin-left:auto;font-size:var(--hoard-f1,12.5px);color:var(--hoard-tinta-3,GrayText);white-space:nowrap}@media (pointer:coarse){a{min-height:40px}}`;
let whereSheet = null;
/** <hoard-embedded uri>: the documents that show a thing and what it has inside. It takes no room when there is nothing. */
class HoardEmbedded extends HTMLElement {
  static get observedAttributes() { return ['uri']; }
  connectedCallback() { if (!this.shadowRoot) { this.attachShadow({ mode: 'open' }); if (!whereSheet) { whereSheet = new CSSStyleSheet(); whereSheet.replaceSync(WHERE); } this.shadowRoot.adoptedStyleSheets = [whereSheet]; } this.fill(); }
  attributeChangedCallback() { if (this.isConnected && this.shadowRoot) this.fill(); }
  async fill() {
    const uri = this.getAttribute('uri') || ''; let got = null; if (parse(uri)) try { got = await ask('/api/embeds?uri=' + q(uri)); await loadNames(); } catch { got = null; }
    if (uri !== (this.getAttribute('uri') || '')) return; const es = lang() === 'es'; const lists = [[es ? 'Incrustado en' : 'Embedded in', got?.in || []], [es ? 'Dentro tiene' : 'It has inside', got?.holds || []]].filter(([, l]) => l.length);
    this.hidden = !lists.length; const one = (x) => { const go = (e) => { if (e.type === 'keydown' && e.key !== 'Enter') return; e.preventDefault(); openThing({ uri: x.uri, title: x.title, app: x.app }); }; return el('a', { href: x.uri, tabindex: '0', title: [x.title, both(x.part_label)].filter(Boolean).join(', '), onclick: go, onkeydown: go }, el('i', { style: `--t:${toneOf(x.app)}` }), el('b', null, x.title), el('small', null, x.behind ? (es ? 'Se ha quedado atrás' : 'Left behind') : x.mode === 'fixed' ? t('fixed') : both(x.part_label))); };
    this.shadowRoot.replaceChildren(...lists.flatMap(([title, rows]) => [el('h3', null, title), ...rows.map(one)])); this.dispatchEvent(new CustomEvent('hoard-embedded', { detail: { count: lists.reduce((n, [, l]) => n + l.length, 0) } }));
  }
}

// ------------------------------------------------------------------------------------------------------------ start

const api = { host: '', attach, choose, make, check, insert: insertChosen, marksIn, markText, readPart, writePart, partLabel, snapshotOf };
if (window.hoardEmbeds?.host) api.host = window.hoardEmbeds.host;
window.hoardEmbeds = api;
if (!customElements.get('hoard-embed')) customElements.define('hoard-embed', HoardEmbed);
if (!customElements.get('hoard-embedded')) customElements.define('hoard-embedded', HoardEmbedded);
// A proposed change that is an embed is shown as what it is, and not as the text of its mark.
const embedOf = (value) => typeof value === 'string' && /^\s*<hoard-embed\b[^]*<\/hoard-embed\s*>\s*$/i.test(value) ? marksIn(value)[0] : value && typeof value === 'object' && value.embed && parse(value.embed.uri) ? value.embed : null;
const describe = (value, change) => {
  const m = embedOf(value);
  if (!m) return null; const other = change && value !== change.before && change.before ? embedOf(change.before) : null;
  if (change && value === change.before && change.op !== 'delete' && embedOf(change.after)) return el('span', { hidden: true });     // it is told once, with what comes
  const node = el('hoard-embed'); if (other?.seen) node.setAttribute('against', other.seen); for (const k of KEYS) if (m[k]) node.setAttribute(k, m[k]); node.setAttribute('still', ''); node.textContent = m.title || ''; return node;
};
const joinProposals = () => { const p = window.hoardProposals; if (!p || p.describesEmbeds) return; const before = p.describe; p.describesEmbeds = true; p.describe = (value, change) => describe(value, change) ?? (before ? before(value, change) : null); };
joinProposals(); doc.addEventListener('hoard-proposals', joinProposals); addEventListener('load', joinProposals);
doc.dispatchEvent(new CustomEvent('hoard-embeds', { detail: api }));
export { snapshotOf, gestures, palette, preview, when };
export default api;
