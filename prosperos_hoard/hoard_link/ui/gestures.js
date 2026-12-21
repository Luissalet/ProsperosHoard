// gestures.js — three gestures, the same in every app of the family (docs/commons/gestures.md).
// Plain browser JavaScript, no dependencies and no build. install_spa / installSpa put it in every page they serve
// (hoard_link/fam_gestures.py, js/hoard-commons/fam-gestures.js); the Hub serves it too. hoard_link/ui/gestures.js is
// canonical; js/hoard-commons/gestures.js is its copy (scripts/sync_vendored.py).
//
//   Space    a large look at what is selected, with arrows to the next thing. Escape or Space closes it.
//   Ctrl K   do something with what is selected: turn it into something else, the app's own actions, ask Faustus, have
//            it done tonight, go to another app, find anything in the family.
//   Tray     the bottom edge: things left there are the same in every window, because the Hub keeps them. Drag to it,
//            from it, and onto anything that can take what you drag.
//
// The least an app does: data-hoard-thing="hoard://kafka/document/41" on each row or card. More, all optional, on
// window.hoardGestures (an object set before or after this file loads):
//
//   selection: () => ['hoard://…']            what is selected, when the page marks it some other way
//   actions: [{ id, title: {es, en}, keywords, icon, keys, when(things), run(things) }]     rows of the app in Ctrl K
//   onDrop: (things, target) => true          the app takes the drop itself
//   off: ['space', 'palette', 'tray', 'trayUI', 'drag', 'touch']   or  true  for all of them
//
// and it gives back: preview(), palette(), tray, convert(), ask(), tonight(), provide(), toast(), paint(), ratio().
// <hoard-preview uri="hoard://…" small></hoard-preview> paints a thing anywhere; .data = {blocks} paints without asking.

const VERSION = '1';
const FAMILY = new URL('.', import.meta.url).pathname;                  // /api/family/
export const DRAG_TYPE = 'application/x-hoard-thing';
const HEADERS = { 'X-Hoard-Request': '1' };
const URI_RE = /^hoard:\/\/([a-z0-9][a-z0-9_-]*)\/([^/?#]+)\/([^?#]+)/i;
const doc = document;
const root = doc.documentElement;

// ------------------------------------------------------------------------------------------------------------ words

const TEXT = {
  es: {
    look: 'Vistazo', close: 'Cerrar', previous: 'Anterior', next: 'Siguiente', ask: 'Preguntar a Faustus', open: 'Abrir', openIn: (a) => `Abrir en ${a}`,
    convert: 'Convertir en', add: 'Añadir a', tray: 'Bandeja', toTray: 'Dejar en la bandeja', tonight: 'Que lo haga esta noche', tonightQ: (q) => `Esta noche: ${q}`,
    askQ: (q) => `Preguntar a Faustus: ${q}`, copy: 'Copiar la dirección', save: (f) => `Guardar como ${f}`, actions: 'Hacer', goto: 'Ir a', found: 'Encontrado', recent: 'Lo último',
    placeholder: 'Convertir, mover, preguntar…', placeholderAll: 'Buscar o hacer', things: (n) => `${n} cosas`, none: 'Nada con esas palabras', space: 'Espacio', enter: 'Intro',
    what: 'Qué es', app: 'App', changed: 'Cambiada', project: 'Proyecto', from: 'Viene de', loading: 'Cargando', noPreview: 'Sin vista previa',
    offline: 'El Hub no responde', gone: 'Ya no existe', failed: 'No se pudo', drop: 'Suelta aquí', clear: 'Vaciar', remove: 'Quitar de la bandeja', fold: 'Plegar',
    left: 'En la bandeja', dropHere: (a) => `Soltar en ${a}`, noRoute: (a) => `${a} no puede recibir esto`, choose: 'Qué hago con esto', working: 'En marcha', done: 'Hecho', undo: 'Deshacer',
    copied: 'Dirección copiada', queued: 'Se hará esta noche', confirm: 'Falta tu respuesta', answer: 'Continuar', back: 'Volver', own: (a) => `Comandos de ${a}`, yes: 'Sí', cancel: 'Cancelar',
    seconds: 'segundos', minutes: 'minutos', hours: 'horas', perspective: 'Perspectiva', front: 'Alzado', top: 'Planta', side: 'Perfil', dims: 'Cotas', play: 'Escuchar', pause: 'Pausa',
    rows: (n) => `${n} filas`, pages: (n) => (n === 1 ? '1 página' : `${n} páginas`), of: (a, b) => `${a} de ${b}`, visit: 'Abrir la página', unselect: 'Sin selección',
  },
  en: {
    look: 'Quick look', close: 'Close', previous: 'Previous', next: 'Next', ask: 'Ask Faustus', open: 'Open', openIn: (a) => `Open in ${a}`,
    convert: 'Turn into', add: 'Add to', tray: 'Tray', toTray: 'Leave in the tray', tonight: 'Have it done tonight', tonightQ: (q) => `Tonight: ${q}`,
    askQ: (q) => `Ask Faustus: ${q}`, copy: 'Copy the address', save: (f) => `Save as ${f}`, actions: 'Do', goto: 'Go to', found: 'Found', recent: 'Latest',
    placeholder: 'Turn into, move, ask…', placeholderAll: 'Search or do', things: (n) => `${n} things`, none: 'Nothing with those words', space: 'Space', enter: 'Enter',
    what: 'What it is', app: 'App', changed: 'Changed', project: 'Project', from: 'Comes from', loading: 'Loading', noPreview: 'No preview',
    offline: 'The Hub is not answering', gone: 'It no longer exists', failed: 'It could not be done', drop: 'Drop here', clear: 'Empty', remove: 'Take out of the tray', fold: 'Fold',
    left: 'In the tray', dropHere: (a) => `Drop in ${a}`, noRoute: (a) => `${a} cannot take this`, choose: 'What to do with this', working: 'Working', done: 'Done', undo: 'Undo',
    copied: 'Address copied', queued: 'It will be done tonight', confirm: 'Your answer is needed', answer: 'Continue', back: 'Back', own: (a) => `${a} commands`, yes: 'Yes', cancel: 'Cancel',
    seconds: 'seconds', minutes: 'minutes', hours: 'hours', perspective: 'Perspective', front: 'Front', top: 'Top', side: 'Side', dims: 'Sizes', play: 'Play', pause: 'Pause',
    rows: (n) => `${n} rows`, pages: (n) => (n === 1 ? '1 page' : `${n} pages`), of: (a, b) => `${a} of ${b}`, visit: 'Open the page', unselect: 'Nothing selected',
  },
};
const TYPES = {
  text: ['Texto', 'Text'], quote: ['Cita', 'Quote'], document: ['Documento', 'Document'], deck: ['Presentación', 'Presentation'], table: ['Tabla', 'Table'], image: ['Imagen', 'Image'],
  audio: ['Audio', 'Audio'], video: ['Vídeo', 'Video'], voice: ['Voz', 'Voice'], mesh: ['Pieza 3D', '3D model'], print: ['Impresión', 'Print job'], page: ['Página', 'Page'], link: ['Enlace', 'Link'],
  code: ['Código', 'Code'], design: ['Diseño', 'Design'], style: ['Estilo', 'Style'], character: ['Personaje', 'Character'], place: ['Lugar', 'Place'], task: ['Tarea', 'Task'],
  deadline: ['Plazo', 'Deadline'], contact: ['Persona', 'Contact'], expense: ['Gasto', 'Expense'], product: ['Producto', 'Product'], item: ['Objeto', 'Item'], recipe: ['Receta', 'Recipe'],
  game: ['Juego', 'Game'], card: ['Tarjeta', 'Card'], model: ['Modelo', 'Model'], data: ['Datos', 'Data'],
};
// Other words people use for the same thing, in both languages: the palette finds a row by any of them.
const ALSO = {
  text: 'escrito nota parrafo markdown write', document: 'pdf word docx papel informe carta report paper', deck: 'diapositivas powerpoint pptx slides charla', table: 'hoja excel csv datos spreadsheet cifras',
  image: 'foto dibujo ilustracion picture photo render retrato', audio: 'sonido grabacion mp3 leer voz alta escuchar podcast sound read aloud', video: 'pelicula clip mp4 movie animacion', voice: 'hablar locutor narrator',
  mesh: 'modelo figura pieza stl 3d malla escultura imprimir print figure', print: 'imprimir laminar gcode slice impresora printer', page: 'web articulo article', link: 'url web marcador bookmark',
  code: 'programa script', design: 'pantalla interfaz mockup ui', style: 'paleta colores palette', character: 'protagonista hero persona', place: 'mapa map sitio', task: 'tareas pendiente todo hacer',
  deadline: 'plazos fecha calendario cita calendar date vencimiento', contact: 'contacto persona gente people', expense: 'factura recibo gasto pago invoice bill', product: 'envio pedido compra order parcel',
  item: 'cosa casa inventario stock', recipe: 'cocina comida cook', game: 'partida combate play', card: 'estudiar flashcard repaso study', model: 'ia entrenar training', data: 'json zip',
};
const lang = () => ((root.lang || navigator.language || 'es').toLowerCase().startsWith('es') ? 'es' : 'en');
const t = (key, ...args) => { const v = TEXT[lang()][key]; return typeof v === 'function' ? v(...args) : v ?? key; };
const both = (value) => (value && typeof value === 'object' && !Array.isArray(value) ? value[lang()] ?? value.es ?? value.en ?? '' : String(value ?? ''));
const allWords = (value) => (value && typeof value === 'object' ? Object.values(value).join(' ') : String(value ?? ''));
const bare = (type) => String(type || '').split('/')[0];
const typeName = (type) => (TYPES[bare(type)] || [type || '', type || ''])[lang() === 'es' ? 0 : 1];
const plain = (s) => String(s || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

function when(iso) {
  const d = typeof iso === 'number' ? new Date(iso * 1000) : new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5);
  const hour = d.toLocaleTimeString(lang(), { hour: '2-digit', minute: '2-digit' });
  if (days === 0) return (lang() === 'es' ? 'hoy, ' : 'today, ') + hour;
  if (days === 1) return (lang() === 'es' ? 'ayer, ' : 'yesterday, ') + hour;
  return d.toLocaleDateString(lang(), { day: 'numeric', month: 'short', ...(Math.abs(days) > 300 ? { year: 'numeric' } : {}) });
}
const clock = (s) => { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600); return (h ? h + ':' + String(Math.floor(s / 60) % 60).padStart(2, '0') : Math.floor(s / 60)) + ':' + String(s % 60).padStart(2, '0'); };

// ------------------------------------------------------------------------------------------------------------ small tools

/** el('div.h-fila', {onclick, title}, ...children) */
function el(spec, props, ...children) {
  const [tag, ...classes] = spec.split('.');
  const node = doc.createElement(tag || 'div');
  if (classes.length) node.className = classes.join(' ');
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else if (k === 'style') node.style.cssText = v;
    else if (k in node && typeof v !== 'string') node[k] = v;
    else node.setAttribute(k, v === true ? '' : v);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}
const ICONS = {
  text: 'M3 3.5h10M3 6.5h10M3 9.5h10M3 12.5h6', document: 'M4 2h5.5L12 4.5V14H4zM9.5 2v2.5H12M6 8h4M6 10.5h4', audio: 'M2 8h1.5M5 5v6M7.5 3v10M10 5.5v5M12.5 7v2M14 8h.1',
  mesh: 'M8 1.8 13.5 5v6L8 14.2 2.5 11V5zM2.5 5 8 8.2 13.5 5M8 8.2v6', table: 'M2.5 3h11v10h-11zM2.5 6.3h11M2.5 9.6h11M6.5 3v10', image: 'M2.5 3h11v10h-11zM2.8 11.5 6.2 8l2.3 2.3L10.3 8.5l3 3M10.5 5.7h.1',
  video: 'M2.5 3.5h11v9h-11zM6.8 6v4l3.2-2z', link: 'M6.8 9.2a2.6 2.6 0 0 0 3.7 0l2-2a2.6 2.6 0 0 0-3.7-3.7l-.8.8M9.2 6.8a2.6 2.6 0 0 0-3.7 0l-2 2a2.6 2.6 0 0 0 3.7 3.7l.8-.8',
  deck: 'M2 3h12v7.5H2zM8 10.5V13M5.5 13.5h5', task: 'M2.5 4.5 3.7 5.7 6 3.3M2.5 11l1.2 1.2L6 9.8M8.5 4.5h5M8.5 11h5', design: 'M2 2.5h5v3.5H2zM9 10h5v3.5H9zM4.5 6v5.8H9M11.5 10V4.2H7',
  product: 'M2 5l6-3 6 3v6l-6 3-6-3zM2 5l6 3 6-3M8 8v6M5 3.5l6 3', deadline: 'M2.5 3.5h11v10h-11zM2.5 6.5h11M5.5 2v2.5M10.5 2v2.5M8 8.5v2l1.5 1', print: 'M2.5 13.5h11M4 11h8M5 8.5h6M8 2v3.5M6.5 5.5h3L8 7z',
  chart: 'M2.5 2.5v11h11M5.5 11V8M8.5 11V5M11.5 11V6.5', person: 'M8 2.5a2.7 2.7 0 1 0 0 5.4 2.7 2.7 0 0 0 0-5.4M2.8 13.5c.4-2.7 2.4-4.2 5.2-4.2s4.8 1.5 5.2 4.2', place: 'M8 14s4.5-4.2 4.5-7.5a4.5 4.5 0 0 0-9 0C3.5 9.8 8 14 8 14zM8 5v3',
  code: 'M5.5 4.5 2 8l3.5 3.5M10.5 4.5 14 8l-3.5 3.5', note: 'M10.5 2.5l3 3-7.5 7.5H3v-3z', search: 'M7 2.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9M10.3 10.3l3.2 3.2', x: 'M4 4l8 8M12 4l-8 8', next: 'M6 3.5 10.5 8 6 12.5', previous: 'M10 3.5 5.5 8 10 12.5',
  down: 'M3.5 6 8 10.5 12.5 6', play: 'M5 3v10l8-5z', pause: 'M5.5 3v10M10.5 3v10', eye: 'M1.5 8S4 3.8 8 3.8 14.5 8 14.5 8 12 12.2 8 12.2 1.5 8 1.5 8zM8 6.2a1.8 1.8 0 1 0 0 3.6 1.8 1.8 0 0 0 0-3.6', faustus: 'M8 1.8 13.5 13 8 10.4 2.5 13z',
  moon: 'M12.8 9.6A5.3 5.3 0 0 1 6.4 3.2a5.3 5.3 0 1 0 6.4 6.4z', tray: 'M2.5 9.5h3l1 2h3l1-2h3v4h-11zM8 2.5v5M5.800 5.500 8 7.700l2.200-2.200', copy: 'M5.500 5.500h8v8h-8zM10.500 5.500v-3h-8v8h3', save: 'M8 2.500v7M5 6.700l3 3 3-3M3 13h10', open: 'M9 3h4v4M13 3 7.500 8.500M11 9.500V13H3V5h3.500',
  app: 'M2.500 2.500H7V7H2.500zM9 2.500h4.500V7H9zM2.500 9H7v4.500H2.500zM9 9h4.500v4.500H9z', plus: 'M8 3v10M3 8h10', color: 'M8 2.500c2.500 2.800 3.800 4.800 3.800 6.700a3.800 3.800 0 0 1-7.600 0C4.200 7.300 5.500 5.300 8 2.500z', go: 'M3 8h10M9 4l4 4-4 4', ok: 'M3.500 8.500l3 3 6-7', trash: 'M3 4.500h10M6 4.500V3h4v1.500M4.500 4.500l.6 9h5.800l.6-9',
};
Object.assign(ICONS, { quote: ICONS.text, voice: ICONS.audio, page: ICONS.link, style: ICONS.color, character: ICONS.person, contact: ICONS.person, expense: ICONS.table, item: ICONS.product, recipe: ICONS.note, game: ICONS.app, card: ICONS.note, model: ICONS.chart, data: ICONS.table });
function icon(name) {
  const svg = doc.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 16 16'); svg.setAttribute('class', 'h-ic'); svg.setAttribute('aria-hidden', 'true');
  const p = doc.createElementNS('http://www.w3.org/2000/svg', 'path'); p.setAttribute('d', ICONS[name] || ICONS[bare(name)] || (/^M[\d. ]/.test(name || '') ? name : ICONS.document)); svg.append(p);
  return svg;
}
const mark = (app) => el('i.h-canal', { style: `--hoard-tono:${toneOf(app)}` });
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const coarse = () => matchMedia('(pointer: coarse)').matches || innerWidth <= 760;
const store = {
  get(k) { try { return JSON.parse(localStorage.getItem('hoard-gestures.' + k)); } catch { return null; } },
  set(k, v) { try { v == null ? localStorage.removeItem('hoard-gestures.' + k) : localStorage.setItem('hoard-gestures.' + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
export function parse(uri) {
  const m = URI_RE.exec(String(uri || '').trim());
  if (!m) return null;
  let kind = m[2];
  try { kind = decodeURIComponent(m[2]); } catch { /* as it came */ }
  return { uri: String(uri).trim(), app: m[1].toLowerCase(), kind, id: m[3] };
}

// ------------------------------------------------------------------------------------------------------------ the server

/** Who this page is: {app, name, hub, things, open: {kind: pattern}}. */
let info = { app: root.dataset.hoardApp || '', name: doc.title, hub: FAMILY + 'hub', things: false, open: {} };
const asked = (tries = 0) => fetch(FAMILY + 'gestures/info', { credentials: 'same-origin', headers: HEADERS }).then((r) => (r.ok ? r.json()
  : r.status === 401 && tries < 4 ? new Promise((next) => { setTimeout(next, 400 * 2 ** tries); }).then(() => asked(tries + 1)) : null));   // the page may still be getting its session
export const ready = asked()
  .then((data) => { if (data && typeof data.app === 'string') info = { ...info, ...data }; return info; }).catch(() => info);

class Failure extends Error { constructor(message, status, body) { super(message); this.status = status; this.body = body; } }
async function ask(path, { method = 'GET', body, base, raw, type, signal } = {}) {
  await ready;
  let r;
  try {
    r = await fetch((base ?? info.hub) + path, { method, signal, credentials: 'same-origin',
      headers: { ...HEADERS, ...(body !== undefined ? { 'Content-Type': raw ? type || 'application/octet-stream' : 'application/json' } : {}) },
      ...(body !== undefined ? { body: raw ? body : JSON.stringify(body) } : {}) });
  } catch (error) { if (error && error.name === 'AbortError') throw error; throw new Failure(t('offline'), 0, null); }
  let data = null;
  try { data = await r.json(); } catch { data = null; }
  if (!r.ok || !data || data.ok === false) {
    const said = data && (data.error || data.detail);
    throw new Failure(typeof said === 'string' && said ? said : r.status === 404 ? t('gone') : r.status >= 502 || !data ? t('offline') : t('failed'), r.status, data);
  }
  return data;
}
const q = encodeURIComponent;
const cache = new Map();
function cached(key, ms, make) {
  const hit = cache.get(key);
  if (hit && Date.now() - hit.at < ms) return hit.value;
  const value = make().catch((error) => { cache.delete(key); throw error; });
  cache.set(key, { at: Date.now(), value });
  if (cache.size > 300) cache.delete(cache.keys().next().value);
  return value;
}
const forget = (part) => { for (const key of [...cache.keys()]) if (key.includes(part)) cache.delete(key); };

/** The preview of a thing with every address ready for this page. Its own app answers first; else the Hub. */
export function previewOf(uri) {
  return cached('preview ' + uri, 20000, async () => {
    await ready;
    const parsed = parse(uri);
    if (parsed && parsed.app === info.app && info.things) {
      try { return await ask('things/preview?uri=' + q(uri), { base: FAMILY }); } catch (error) { if (error.status === 404) throw error; }
    }
    return prefixed(await ask('/api/things/preview?uri=' + q(uri)));
  });
}
function prefixed(data) {
  if (!info.hub) return data;
  const fix = (v) => (typeof v === 'string' && v.startsWith('/') && !v.startsWith('//') && !v.startsWith(info.hub + '/') ? info.hub + v : v);
  const walk = (b) => { const out = { ...b }; for (const k of ['src', 'poster', 'image']) if (out[k]) out[k] = typeof out[k] === 'string' ? fix(out[k]) : walk(out[k]); if (Array.isArray(out.images)) out.images = out.images.map(walk); return out; };
  return { ...data, blocks: (data.blocks || []).map(walk) };
}
const thingOf = (uri) => cached('thing ' + uri, 20000, () => ask('/api/things/one?uri=' + q(uri)).then((d) => d.thing || d));
const routesOf = (uri, more = '') => cached('routes ' + uri + more, 30000, () => ask('/api/materials/routes?uri=' + q(uri) + more).then((d) => d.routes || []));
const appsOf = () => cached('apps', 60000, () => ask('/api/apps').then((d) => (d.apps || []).filter((a) => !a.alias_of && a.id !== 'hub')));
const tones = {};
const names = {};
const toneOf = (app) => tones[app] || 'var(--hoard-tinta-3)';
/** "Kafka's Hoard" is called Kafka in a list. */
const shortName = (name) => String(name || '').replace(/['’]s? Hoard$/i, '').replace(/ Hoard$/i, '');
const appName = (app) => names[app] || (app === info.app && info.name ? shortName(info.name) : '') || String(app || '').replace(/^./, (c) => c.toUpperCase());
const loadNames = () => appsOf().then((apps) => { for (const a of apps) names[a.id] = shortName(a.name); return apps; }).catch(() => []);

// ------------------------------------------------------------------------------------------------------------ the look

const sheet = new CSSStyleSheet();
const own = new CSSStyleSheet();
/** The shared theme, scoped to our shadow roots: the page's own CSS neither reaches in nor changes. */
export const styled = fetch(FAMILY + 'theme.css', { credentials: 'same-origin' }).then((r) => (r.ok ? r.text() : '')).then((css) => {
  css = css.replace(/\/\*[\s\S]*?\*\//g, '');
  for (const m of css.matchAll(/html\[data-hoard-app="([^"]+)"\]\{--hoard-tono:([^;}]+)/g)) tones[m[1]] = m[2];
  sheet.replaceSync(css.replace(/@font-face\{[^}]*\}/g, '').replace(/(^|\n)html\[data-hoard-app[^\n]*/g, '').replace(/(^|\n)(html|body|\*)\{[^}]*\}/g, '')
    .replace(/:root\[data-theme=light\],\s*:root\[data-hub-theme=light\]/g, '.raiz[data-theme=light]').replace(/:root/g, '.raiz'));
  if (![...doc.fonts].some((f) => /Radio Canada/.test(f.family))) {
    for (const m of css.matchAll(/@font-face\{([^}]*)\}/g)) {
      const get = (name) => (new RegExp(name + ':([^;]+)').exec(m[1]) || [])[1];
      try { doc.fonts.add(new FontFace(get('font-family').replace(/"/g, ''), get('src'), { weight: get('font-weight'), style: get('font-style') || 'normal', display: 'swap' })); } catch { /* the system's font */ }
    }
  }
}).catch(() => {});

own.replaceSync(`
:host{all:initial}
.raiz{display:contents;font:400 var(--hoard-f2,13px)/20px var(--hoard-sans,system-ui);color:var(--hoard-tinta,#ecebe8)}
[hidden]{display:none!important}
.h-ic{width:16px;height:16px;flex:none;fill:none;stroke:currentColor;stroke-width:1.35;stroke-linecap:round;stroke-linejoin:round}
.t3{color:var(--hoard-tinta-3)}.t2{color:var(--hoard-tinta-2)}.crece{flex:1;min-width:0}.corta{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
dialog.capa{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;margin:0;border:0;padding:0;background:none;color:var(--hoard-tinta);overflow:hidden}
dialog.capa:not([open]){display:none}
dialog.capa::backdrop{background:none}
.velo{position:fixed;inset:0;background:var(--hoard-velo)}
dialog.capa>.h-suelto:focus{outline:none}
.cab{display:flex;align-items:center;gap:10px;height:42px;padding:0 7px 0 14px;border-bottom:1px solid var(--hoard-linea);flex:none}
.cab b{font-weight:600}
.cuerpo{flex:1;min-height:0;display:grid;grid-template-columns:minmax(0,1fr) auto}
.ver{min-height:0;min-width:0;position:relative;overflow:auto;background:var(--hoard-base);scrollbar-width:thin;scrollbar-color:var(--hoard-tecla-alta) transparent}
.ver.aire{background:none}
.ficha{width:248px;border-left:1px solid var(--hoard-linea);box-shadow:inset 1px 0 0 var(--hoard-linea-suave);padding:10px 6px;overflow:auto;scrollbar-width:none}
.d{display:grid;grid-template-columns:72px minmax(0,1fr);gap:8px;padding:0 8px;min-height:24px;align-items:center;font-size:var(--hoard-f1)}
.d>span:first-child{color:var(--hoard-tinta-3)}.d>span:last-child{text-align:right;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ficha p{margin:2px 8px 10px;font-size:var(--hoard-f1);line-height:18px;color:var(--hoard-tinta-2)}
.ficha h3{margin:12px 8px 4px;font-size:var(--hoard-f1);font-weight:600}
.ficha .h-fila{height:28px;font-size:var(--hoard-f1);color:var(--hoard-tinta)}.ficha .h-fila .h-ic{color:var(--hoard-tinta-3)}
.espera{display:grid;place-items:center;min-height:160px;height:100%;color:var(--hoard-tinta-3)}
.pal-s{display:flex;align-items:center;gap:7px;min-height:30px;padding:8px 8px 0 14px;font-size:var(--hoard-f1);color:var(--hoard-tinta-2);flex:none}
.pal-s .h-btn-0{height:22px;width:22px;padding:0;margin-left:auto}
.h-paleta input{color:var(--hoard-tinta);outline:none;flex:none}
.h-paleta input::placeholder{color:var(--hoard-tinta-3)}
.pal-l{overflow:auto;padding:4px 6px 8px;border-top:1px solid var(--hoard-linea);scrollbar-width:thin;scrollbar-color:var(--hoard-tecla-alta) transparent}
.pal-l h4{margin:0;padding:6px 8px 2px;font-size:var(--hoard-f0);line-height:18px;font-weight:500;color:var(--hoard-tinta-3)}
.pal-l .h-fila{height:32px;box-sizing:border-box}.pal-l .h-fila b{font-weight:500;color:var(--hoard-tinta);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:0 1 auto}
.pal-l .h-fila small{white-space:nowrap;flex:none}
.pal-l .h-fila .tras{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1 1 0;min-width:0;color:var(--hoard-tinta-3)}
.pal-l .h-fila[data-peligro] b{color:var(--hoard-peligro-tinta)}
.pal-l .nada{padding:10px 8px;color:var(--hoard-tinta-3)}
.pide{padding:12px 14px 14px;border-top:1px solid var(--hoard-linea);display:flex;flex-direction:column;gap:8px}
.avisos{position:fixed;z-index:85;left:50%;transform:translateX(-50%);bottom:calc(18px + var(--sube,0px));display:flex;flex-direction:column;gap:6px;align-items:center;width:max-content;max-width:calc(100vw - 24px)}
.h-toast{max-width:min(640px,calc(100vw - 24px));color:var(--hoard-tinta);animation:entra var(--hoard-t3) var(--hoard-curva)}
.h-toast .h-prog{width:96px;flex:none}.h-toast .corta{max-width:380px}
@keyframes entra{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
.bandeja{position:fixed;z-index:70;left:50%;bottom:var(--hoard-tray-bottom,0px);transform:translateX(-50%);max-width:calc(100vw - 16px);color:var(--hoard-tinta);display:flex;align-items:stretch;border-radius:9px 9px 0 0;overflow:hidden}
.bandeja .asa{display:flex;align-items:center;gap:7px;height:24px;padding:0 10px;border:0;background:none;color:var(--hoard-tinta-2);font:500 var(--hoard-f0)/1 var(--hoard-sans);cursor:pointer}
.bandeja .asa:hover{color:var(--hoard-tinta)}
.bandeja .asa .h-ic{width:14px;height:14px}
.bandeja.abierta{height:92px}
.bandeja .cosas{display:flex;align-items:center;gap:8px;padding:8px 8px 8px 10px;overflow-x:auto;scrollbar-width:none;min-width:120px}
.bandeja .lado{display:flex;flex-direction:column;justify-content:center;gap:2px;padding:0 6px;border-left:1px solid var(--hoard-linea-suave)}
.bandeja.recibe{box-shadow:inset 0 0 0 1.5px var(--hoard-acento),var(--hoard-s3)}
.pz{position:relative;width:104px;flex:none;border-radius:4px;cursor:grab}
.pz:focus-visible{outline:2px solid var(--hoard-acento);outline-offset:3px}
.pz .mm{height:52px;border-radius:3px;overflow:hidden;background:var(--hoard-pozo);box-shadow:0 0 0 1px rgba(0,0,0,.35);display:grid;place-items:center;color:var(--hoard-tinta-3)}
.pz .nm{display:flex;align-items:center;gap:5px;margin-top:4px;font-size:var(--hoard-f0);line-height:15px}
.pz .qt{position:absolute;right:2px;top:2px;width:20px;height:20px;border:0;border-radius:3px;padding:2px;background:rgba(20,20,20,.72);color:#efeeea;cursor:pointer;opacity:0;transition:opacity var(--hoard-t1)}
.pz:hover .qt,.pz:focus-within .qt{opacity:1}
.pz:hover .mm{box-shadow:0 0 0 1px var(--hoard-tinta-off)}
.suelta{padding:0 22px;display:flex;align-items:center;gap:8px;height:100%;color:var(--hoard-tinta-2);white-space:nowrap}
.pista{position:fixed;z-index:72;left:50%;top:14px;transform:translateX(-50%);height:34px;padding:0 14px;display:flex;align-items:center;gap:8px;border-radius:var(--hoard-r3);color:var(--hoard-tinta);pointer-events:none}
.marco{position:fixed;inset:0;z-index:69;pointer-events:none;box-shadow:inset 0 0 0 2px var(--hoard-acento)}
.fantasma{position:fixed;left:-900px;top:0;display:flex;align-items:center;gap:8px;height:32px;padding:0 12px;border-radius:6px;background:var(--hoard-alza);color:var(--hoard-tinta);box-shadow:0 0 0 1.5px var(--hoard-acento);max-width:280px;font-weight:500}
.acc{display:none}
@media (max-width:760px),(pointer:coarse){
  .h-vistazo{inset:0;width:100%;height:100%;border-radius:0}.cab{height:52px}.cuerpo{grid-template-columns:minmax(0,1fr)}.ficha{display:none}
  .acc{display:flex;gap:6px;padding:8px 10px calc(8px + env(safe-area-inset-bottom));border-top:1px solid var(--hoard-linea);overflow-x:auto;scrollbar-width:none;flex:none}.acc .h-btn{flex:1 0 auto}
  .cab .no-m{display:none}
  .h-paleta{top:8px;max-height:calc(100dvh - 16px)}.pal-l .h-fila{height:44px}.pal-l .h-tecl{display:none}.h-paleta input{height:52px;font-size:16px}
  .bandeja .asa{height:32px;padding:0 14px}.bandeja:not(.abierta){left:12px;transform:none}.pz .qt{opacity:1;width:26px;height:26px}
}
`);

const lightNow = () => {
  const named = root.dataset.theme || root.dataset.hubTheme;
  if (named === 'light') return true;
  if (named) return false;
  const c = /rgba?\((\d+), ?(\d+), ?(\d+)(?:, ?([\d.]+))?/.exec(getComputedStyle(doc.body || root).backgroundColor);
  return Boolean(c && c[4] !== '0' && 0.299 * c[1] + 0.587 * c[2] + 0.114 * c[3] > 150);
};
const roots = new Set();
function shade(host) {
  const shadow = host.shadowRoot || host.attachShadow({ mode: 'open' });
  shadow.adoptedStyleSheets = [sheet, own, blockSheet];
  const raiz = el('div.raiz.h');
  raiz.dataset.theme = lightNow() ? 'light' : 'dark';
  shadow.replaceChildren(raiz);
  roots.add(new WeakRef(raiz));
  return raiz;
}
function reshade() {
  const theme = lightNow() ? 'light' : 'dark';
  for (const ref of roots) { const node = ref.deref(); if (node) node.dataset.theme = theme; else roots.delete(ref); }
}
new MutationObserver(reshade).observe(root, { attributes: true, attributeFilter: ['data-theme', 'data-hub-theme', 'class'] });

// ------------------------------------------------------------------------------------------------------------ blocks: what a thing looks like

const blockSheet = new CSSStyleSheet();
blockSheet.replaceSync(`
.pq{position:relative;width:100%;height:100%;overflow:hidden;container-type:inline-size;background:var(--hoard-alza);color:var(--hoard-tinta)}
.pq img,.gr img{display:block}
.pq>img{width:100%;height:100%;object-fit:cover}.pq>img.cabe{object-fit:contain}
.pq.papel{background:var(--hoard-papel);color:var(--hoard-papel-tinta)}
.pq .hoja{padding:8cqw 8cqw 0;font:400 clamp(6.5px,5.4cqw,11.5px)/1.4 var(--hoard-sans);hyphens:auto}
.pq .hoja.letras{font-family:var(--hoard-serif)}
.pq .hoja>*{margin:0 0 .55em}.pq .hoja :is(h1,h2,h3,h4){font-size:1.22em;line-height:1.22;font-weight:600}.pq .hoja :is(ul,ol){padding-left:1.3em}.pq .hoja :is(table,pre){font-size:.86em}
.pq pre{margin:0;padding:7cqw;font:400 clamp(6px,4.4cqw,10.5px)/1.45 var(--hoard-mono);white-space:pre;color:var(--hoard-tinta-2)}
.pq table{width:100%;border-collapse:collapse;font-size:clamp(6.5px,4cqw,10.5px);line-height:1.2}
.pq :is(td,th){height:1.75em;padding:0 .6em;border-bottom:1px solid var(--hoard-linea-suave);white-space:nowrap;text-align:left;font-weight:400;color:var(--hoard-tinta-2);max-width:12em;overflow:hidden;text-overflow:ellipsis}
.pq th{color:var(--hoard-tinta-3);background:var(--hoard-pasar)}.pq td:first-child{color:var(--hoard-tinta)}
.r{text-align:right!important}
.pq .on{position:absolute;inset:0;width:100%;height:100%;color:var(--hoard-tinta-2)}
.pq .tc{position:absolute;right:5px;bottom:5px;font-size:11px;line-height:16px;padding:0 5px;border-radius:2px;background:rgba(0,0,0,.66);color:#f1f0ec}
.pq .ico{position:absolute;inset:0;display:grid;place-items:center;color:var(--hoard-tinta-3)}.pq .ico .h-ic{width:22px;height:22px}
.pq .col{display:flex;height:100%}.pq .col i{flex:1}
.pq dl{margin:0;padding:6cqw 7cqw;font-size:clamp(7px,4.6cqw,11.5px);line-height:1.35;display:grid;gap:.55em}.pq dt{color:var(--hoard-tinta-3)}.pq dd{margin:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pq .url{padding:6cqw 7cqw;font-size:clamp(8px,4.8cqw,12px);line-height:1.3}.pq .url b{display:block;font-weight:600}.pq .url span{color:var(--hoard-tinta-3)}
.pq .conimg{height:58%}.pq .conimg img{width:100%;height:100%;object-fit:cover}
.gr{min-height:100%;position:relative}
.gr.fija{position:absolute;inset:0;display:flex;flex-direction:column}
.gr .foto{flex:1;min-height:0;display:grid;place-items:center;padding:16px;overflow:hidden}
.gr .foto img{max-width:100%;max-height:100%;object-fit:contain;border-radius:2px;box-shadow:0 1px 3px rgba(0,0,0,.4)}
.gr .foto.cerca{overflow:auto;place-items:start;cursor:zoom-out}.gr .foto.cerca img{max-width:none;max-height:none}.gr .foto:not(.cerca) img{cursor:zoom-in}
.gr .minis{display:flex;gap:8px;padding:2px 14px 12px;overflow-x:auto;flex:none;scrollbar-width:none}
.gr .minis button{flex:none;height:66px;padding:0;border:0;border-radius:3px;background:none;cursor:pointer;overflow:hidden}.gr .minis img{height:100%;width:auto}
.gr .minis button[aria-current=true]{box-shadow:0 0 0 2px var(--hoard-acento)}
.gr .hoja{max-width:660px;margin:24px auto;min-height:calc(100% - 48px);padding:52px 60px 64px;font:400 14.5px/22px var(--hoard-sans);background:var(--hoard-papel);color:var(--hoard-papel-tinta);border-radius:2px;box-shadow:var(--hoard-s2)}
.gr .hoja>*{margin:0 0 12px}.gr .hoja h1{font-size:22px;line-height:28px;font-weight:600;margin-bottom:16px}.gr .hoja h2{font-size:17px;line-height:23px;font-weight:600;margin-top:22px}.gr .hoja :is(h3,h4,h5){font-size:14.5px;font-weight:600;margin-top:16px}
.gr .hoja.letras{max-width:680px;margin:0 auto;padding:44px 32px 80px;font:400 17px/28px var(--hoard-serif);background:none;color:var(--hoard-tinta);box-shadow:none;text-wrap:pretty}
.hoja a{color:inherit;text-underline-offset:2px}.hoja code{font-family:var(--hoard-mono);font-size:.9em}.hoja pre{overflow:auto;font-family:var(--hoard-mono);font-size:.88em}.hoja blockquote{padding-left:14px;border-left:2px solid currentColor;opacity:.8}
.hoja table{border-collapse:collapse;width:100%}.hoja :is(td,th){padding:5px 10px 5px 0;border-bottom:1px solid rgba(128,128,120,.35);text-align:left;font-weight:400}.hoja th{font-weight:600}
.hoja hr{border:0;border-top:1px solid rgba(128,128,120,.45)}
.gr>pre{margin:0;padding:18px 20px;font:400 12.5px/20px var(--hoard-mono);white-space:pre;color:var(--hoard-tinta);tab-size:2}
.gr .h-tabla{font-size:13.5px}.gr .h-tabla td{max-width:420px}
.pie{padding:8px 14px;color:var(--hoard-tinta-3);font-size:var(--hoard-f1)}
.onda{flex:1;min-height:120px;position:relative;margin:24px 20px 8px;cursor:pointer;touch-action:none}
.onda svg{position:absolute;inset:0;width:100%;height:100%}
.onda .cab-l{position:absolute;top:0;bottom:0;width:1px;background:var(--hoard-tinta)}
.mandos{display:flex;align-items:center;gap:12px;padding:0 20px 18px;flex:none}
.gr video{width:100%;height:100%;background:#0c0c0c;outline:none}
.gr iframe{position:absolute;inset:0;width:100%;height:100%;border:0;background:#525252}
.v3d{position:absolute;inset:0;width:100%;height:100%;display:block;cursor:grab;touch-action:none}.v3d:active{cursor:grabbing}
.cot{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;font:500 12.5px var(--hoard-sans)}
.cot path{stroke:var(--hoard-tinta-2);fill:none;stroke-width:1}.cot text{fill:var(--hoard-tinta);paint-order:stroke;stroke:rgba(30,30,29,.75);stroke-width:4px;stroke-linejoin:round;text-anchor:middle;dominant-baseline:middle}
[data-theme=light] .cot text{stroke:rgba(240,240,238,.85)}
.vistas{position:absolute;right:12px;bottom:12px}.cotas{position:absolute;left:12px;bottom:12px}
.muestras{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:10px;padding:20px}.muestras i{display:block;height:96px;border-radius:3px;box-shadow:inset 0 0 0 1px rgba(128,128,128,.25);margin-bottom:6px}
.datos{max-width:560px;margin:0 auto;padding:28px 20px}.datos>div{display:grid;grid-template-columns:minmax(90px,34%) 1fr;gap:12px;padding:10px 0;border-bottom:1px solid var(--hoard-linea-suave);font-size:14px}.datos span:first-child{color:var(--hoard-tinta-3)}
.sitio{max-width:620px;margin:0 auto;padding:32px 24px}.sitio img{width:100%;max-height:340px;object-fit:cover;border-radius:3px;margin-bottom:18px}.sitio h2{margin:0 0 4px;font-size:19px;line-height:25px;font-weight:600}.sitio p{margin:0 0 16px;color:var(--hoard-tinta-3);overflow-wrap:anywhere}
@media (max-width:760px){.gr .hoja{margin:0;padding:28px 22px 60px}.gr .hoja.letras{padding:28px 20px 60px}.cotas{display:none}}
`);

const imageOf = (b) => (typeof b === 'string' ? { src: b } : b || {});
const isNumber = (v) => typeof v === 'number' || (/^[\s€$£]*[-+−]?[\d.,\s]*\d[\s%€$£a-zA-Z°²³]{0,5}$/.test(String(v)) && !/^\d{4}-\d\d/.test(String(v)));
const cell = (v) => (v === null || v === undefined ? '' : typeof v === 'number' ? v.toLocaleString(lang(), { maximumFractionDigits: 4 }) : typeof v === 'boolean' ? (v ? '✓' : '') : typeof v === 'object' ? both(v) : String(v));
const mainOf = (data) => { const blocks = (data && data.blocks) || []; return blocks.find((b) => b.as !== 'facts') || blocks[0] || null; };
const literary = (data) => /^(writer|babel|scheherazade)$/.test((parse(data.uri) || {}).app || data.app || '') && /^(text|quote|character)$/.test(bare(data.type));

/** Width divided by height a thing asks for, before anything has loaded. */
export function ratio(data) {
  const b = mainOf(data);
  if (!b) return 1.4;
  const from = (i) => (i && i.width && i.height ? Math.min(3.2, Math.max(0.45, i.width / i.height)) : 0);
  switch (b.as) {
    case 'image': return from(b) || 1.4;
    case 'gallery': return from((b.images || [])[0]) || (bare(data.type) === 'deck' ? 16 / 9 : 1.4);
    case 'text': return 0.76;
    case 'code': return 1.15;
    case 'document': return from(imageOf(b.image)) || 0.71;
    case 'table': return Math.min(2.1, Math.max(0.8, ((b.columns || []).length * 66) / ((Math.min(12, (b.rows || []).length) + 1) * 19)));
    case 'audio': return 2.5;
    case 'video': return from(b) || 16 / 9;
    case 'mesh': return 1.3;
    case 'colors': return 2.2;
    case 'facts': return Math.min(1.9, Math.max(1.1, 6 / Math.max(3, (b.items || []).length)));
    default: return 1.35;
  }
}

/** Markdown to nodes: headings, lists, quotes, code, tables, emphasis and links. Never HTML from the text. */
function markdown(text) {
  const out = doc.createDocumentFragment();
  const inline = (node, s) => {
    const re = /(`[^`]+`)|(\*\*|__)(?=\S)([\s\S]+?)\2|(\*|_)(?=\S)([\s\S]+?)\4(?![\w*])|!?\[([^\]]*)\]\(([^)\s]+)[^)]*\)|~~([^~]+)~~/g;
    let at = 0;
    for (const m of s.matchAll(re)) {
      if (m.index > at) node.append(s.slice(at, m.index));
      at = m.index + m[0].length;
      if (m[1]) node.append(el('code', null, m[1].slice(1, -1)));
      else if (m[3]) inline(node.appendChild(el('b')), m[3]);
      else if (m[5]) inline(node.appendChild(el('i')), m[5]);
      else if (m[7]) node.append(/^https?:/i.test(m[7]) && !m[0].startsWith('!') ? el('a', { href: m[7], target: '_blank', rel: 'noopener' }, m[6] || m[7]) : m[6] || '');
      else if (m[8]) node.append(el('s', null, m[8]));
    }
    if (at < s.length) node.append(s.slice(at));
    return node;
  };
  const lines = String(text || '').replace(/\r/g, '').split('\n');
  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    if (!line.trim()) { i += 1; continue; }
    let m;
    if ((m = /^\s*(```|~~~)/.exec(line))) {
      const body = []; i += 1;
      while (i < lines.length && !lines[i].trim().startsWith(m[1])) body.push(lines[i++]);
      i += 1; out.append(el('pre', null, body.join('\n'))); continue;
    }
    if ((m = /^(#{1,6})\s+(.*?)\s*#*$/.exec(line))) { out.append(inline(el('h' + Math.min(5, m[1].length)), m[2])); i += 1; continue; }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/.test(line)) { out.append(el('hr')); i += 1; continue; }
    if (/^\s*\|.*\|/.test(line) && /^\s*\|?[\s:|-]+\|[\s:|-]*$/.test(lines[i + 1] || '')) {
      const cells = (l) => l.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
      const table = el('table', null, el('tr', null, cells(line).map((c) => inline(el('th'), c)))); i += 2;
      while (i < lines.length && lines[i].includes('|')) table.append(el('tr', null, cells(lines[i++]).map((c) => inline(el('td' + (isNumber(c) ? '.r' : '')), c))));
      out.append(table); continue;
    }
    if (/^\s*>/.test(line)) {
      const body = []; while (i < lines.length && /^\s*>/.test(lines[i])) body.push(lines[i++].replace(/^\s*>\s?/, ''));
      const quote = el('blockquote'); quote.append(markdown(body.join('\n'))); out.append(quote); continue;
    }
    if ((m = /^\s*(?:[-*+]|(\d+)[.)])\s+/.exec(line))) {
      const list = el(m[1] ? 'ol' : 'ul');
      while (i < lines.length && (/^\s*(?:[-*+]|\d+[.)])\s+/.test(lines[i]) || (/^\s{2,}\S/.test(lines[i]) && list.lastChild))) {
        if (/^\s*(?:[-*+]|\d+[.)])\s+/.test(lines[i])) list.append(inline(el('li'), lines[i].replace(/^\s*(?:[-*+]|\d+[.)])\s+/, '').replace(/^\[[ xX]\]\s/, (x) => (/x/i.test(x) ? '☑ ' : '☐ '))));
        else inline(list.lastChild, ' ' + lines[i].trim());
        i += 1;
      }
      out.append(list); continue;
    }
    const body = [];
    while (i < lines.length && lines[i].trim() && !/^(#{1,6}\s|\s*(```|~~~|>)|\s*(?:[-*+]|\d+[.)])\s)/.test(lines[i])) body.push(lines[i++]);
    if (!body.length) body.push(lines[i++]);
    out.append(inline(el('p'), body.join('\n')));
  }
  return out;
}
function prose(b, letters, limit) {
  const text = limit ? String(b.text || '').slice(0, limit) : String(b.text || '');
  const page = el('div.hoja' + (letters ? '.letras' : ''));
  if (b.format === 'markdown') page.append(markdown(text));
  else for (const p of text.split(/\n\s*\n/)) if (p.trim()) page.append(el('p', { style: 'white-space:pre-line' }, p.trim()));
  return page;
}
function bars(peaks, count, { height = 100, gap = 0.45 } = {}) {
  const n = Math.max(8, Math.min(count, 600));
  const svg = doc.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', `0 0 ${n} ${height}`); svg.setAttribute('preserveAspectRatio', 'none');
  const path = doc.createElementNS('http://www.w3.org/2000/svg', 'path');
  let d = '';
  for (let i = 0; i < n; i += 1) {
    let v = 0;
    for (let j = Math.floor((i * peaks.length) / n); j <= Math.min(peaks.length - 1, Math.floor(((i + 1) * peaks.length) / n)); j += 1) v = Math.max(v, Math.abs(Number(peaks[j]) || 0));
    const h = Math.max(1.5, Math.min(1, v) * height * 0.94);
    d += `M${i + gap / 2} ${(height - h) / 2}h${1 - gap}v${h}h${gap - 1}z`;
  }
  path.setAttribute('d', d); path.setAttribute('fill', 'currentColor'); svg.append(path);
  return svg;
}
function tableNode(b, { small = false } = {}) {
  const rows = (b.rows || []).slice(0, small ? 14 : 500);
  const columns = b.columns || (rows[0] || []).map(() => '');
  const right = columns.map((_, i) => { const values = rows.map((r) => r[i]).filter((v) => v !== null && v !== '' && v !== undefined); return values.length > 0 && values.filter(isNumber).length >= values.length * 0.6; });
  return el('table' + (small ? '' : '.h-tabla'), null,
    el('thead', null, el('tr', null, columns.slice(0, small ? 6 : 60).map((c, i) => el('th' + (right[i] ? '.r' : ''), null, both(c))))),
    el('tbody', null, rows.map((r) => el('tr', null, columns.slice(0, small ? 6 : 60).map((_, i) => el('td' + (right[i] ? '.r' : ''), { title: small ? null : cell(r[i]).length > 40 ? cell(r[i]) : null }, cell(r[i])))))));
}

function paintSmall(raiz, data, b, done) {
  const box = el('div.pq');
  raiz.append(box);
  const nothing = () => box.append(el('div.ico', null, icon(data.type)));
  const picture = (img, cls) => {
    const node = el('img' + (cls ? '.' + cls : ''), { src: img.src, alt: img.alt || '', loading: 'lazy', decoding: 'async', draggable: false, onerror: () => { node.remove(); if (!box.querySelector('.ico')) nothing(); }, onload: () => done.ratio?.(node.naturalWidth / node.naturalHeight || 1.4) });
    return node;
  };
  const clean = [];
  switch (b && b.as) {
    case 'image': box.append(picture(b)); break;
    case 'gallery': (b.images || [])[0] ? box.append(picture(b.images[0])) : nothing(); break;
    case 'text': box.classList.add('papel'); box.append(prose(b, literary(data), 1400)); break;
    case 'code': box.append(el('pre', null, String(b.text || '').slice(0, 1200))); break;
    case 'table': box.append(tableNode(b, { small: true })); break;
    case 'audio': {
      const draw = () => { const w = box.clientWidth || 240; box.querySelector('svg.on')?.remove(); const svg = bars(b.peaks && b.peaks.length ? b.peaks : [0.02], w / 3.2); svg.setAttribute('class', 'on'); svg.style.padding = '10% 4%'; svg.style.boxSizing = 'border-box'; box.prepend(svg); };
      draw(); if (!box.clientWidth) requestAnimationFrame(draw);
      if (b.seconds) box.append(el('span.tc', null, clock(b.seconds)));
      break;
    }
    case 'video':
      if (b.poster) box.append(picture(imageOf(b.poster))); else if (b.src) box.append(el('video', { src: b.src + '#t=1', preload: 'metadata', muted: true, style: 'width:100%;height:100%;object-fit:cover;background:#0c0c0c' })); else nothing();
      if (b.seconds) box.append(el('span.tc', null, clock(b.seconds)));
      break;
    case 'mesh': {
      if (b.image) { box.append(picture(imageOf(b.image), 'cabe')); break; }
      nothing();
      const watch = new IntersectionObserver((entries) => {
        if (!entries.some((e) => e.isIntersecting)) return;
        watch.disconnect();
        meshPicture(b, data.revision).then((src) => { if (box.isConnected) box.replaceChildren(el('img.cabe', { src, alt: '', draggable: false })); }).catch(() => {});
      }, { rootMargin: '200px' });
      watch.observe(box); clean.push(() => watch.disconnect());
      break;
    }
    case 'document': if (b.image) { box.classList.add('papel'); box.append(picture(imageOf(b.image))); } else nothing(); break;
    case 'colors': box.append(el('div.col', null, (b.items || []).slice(0, 12).map((c) => el('i', { style: `background:${/^#[0-9a-f]{3,8}$/i.test(c.value) ? c.value : 'transparent'}` })))); break;
    case 'facts': box.append(el('dl', null, (b.items || []).slice(0, 5).map((f) => el('div', null, el('dt', null, both(f.label)), el('dd', null, both(f.value)))))); break;
    case 'link': case 'place':
      if (b.image) box.append(el('div.conimg', null, picture(imageOf(b.image))));
      box.append(el('div.url', null, el('b', null, b.title || b.label || b.url || ''), el('span', null, b.site || (b.url ? hostOf(b.url) : b.lat !== undefined ? `${(+b.lat).toFixed(4)}, ${(+b.lon).toFixed(4)}` : ''))));
      break;
    default: nothing();
  }
  return () => clean.forEach((f) => f());
}
const hostOf = (url) => { try { return new URL(url).hostname.replace(/^www\./, ''); } catch { return ''; } };

function paintLarge(raiz, data, b) {
  const box = el('div.gr');
  raiz.append(box);
  const clean = [];
  switch (b && b.as) {
    case 'image': case 'gallery': {
      box.classList.add('fija');
      const images = b.as === 'image' ? [b] : b.images || [];
      const frame = el('div.foto', { onclick: () => frame.classList.toggle('cerca') });
      const strip = images.length > 1 ? el('div.minis') : null;
      const show = (i) => { frame.classList.remove('cerca'); frame.replaceChildren(el('img', { src: images[i].src, alt: images[i].alt || '', draggable: false })); if (strip) [...strip.children].forEach((x, j) => { x.setAttribute('aria-current', String(i === j)); if (i === j) x.scrollIntoView({ block: 'nearest', inline: 'nearest' }); }); };
      if (strip) strip.append(...images.map((img, i) => el('button', { type: 'button', title: img.alt || '', onclick: () => show(i) }, el('img', { src: img.src, alt: img.alt || String(i + 1), loading: 'lazy', draggable: false }))));
      box.append(...[frame, strip].filter(Boolean));
      if (images.length) show(0);
      break;
    }
    case 'text': box.append(prose(b, literary(data))); if (b.truncated) box.append(el('p.pie', { style: 'text-align:center' }, '…')); break;
    case 'code': box.append(el('pre', null, String(b.text || ''))); break;
    case 'table': box.append(tableNode(b)); if (b.total > (b.rows || []).length) box.append(el('p.pie', null, t('of', (b.rows || []).length, t('rows', b.total.toLocaleString(lang()))))); break;
    case 'audio': {
      box.classList.add('fija');
      const audio = new Audio(); audio.preload = 'metadata'; audio.src = b.src;
      const total = () => (Number.isFinite(audio.duration) && audio.duration) || b.seconds || 0;
      const wave = el('div.onda', { tabindex: '0', role: 'slider', 'aria-label': data.title || 'Audio' });
      const back = el('div', { style: 'color:var(--hoard-tinta-off)' }); const lit = el('div', { style: 'color:var(--hoard-acento)' }); const head = el('div.cab-l', { style: 'left:0' });
      const peaks = b.peaks && b.peaks.length ? b.peaks : [0.03];
      const draw = () => { const n = (wave.clientWidth || 900) / 4; back.replaceChildren(bars(peaks, n)); lit.replaceChildren(bars(peaks, n)); };
      const button = el('button.h-btn.h-btn-i', { type: 'button', 'aria-label': t('play'), onclick: () => (audio.paused ? audio.play() : audio.pause()) }, icon('play'));
      const time = el('span', null, '0:00'); const end = el('span.t3', null, clock(b.seconds));
      const tick = () => { const f = total() ? audio.currentTime / total() : 0; head.style.left = f * 100 + '%'; lit.firstChild && (lit.firstChild.style.clipPath = `inset(0 ${100 - f * 100}% 0 0)`); time.textContent = clock(audio.currentTime); end.textContent = clock(total()); };
      const seek = (e) => { const r = wave.getBoundingClientRect(); if (total()) audio.currentTime = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * total(); tick(); };
      wave.addEventListener('pointerdown', (e) => { wave.setPointerCapture(e.pointerId); seek(e); wave.onpointermove = seek; });
      wave.addEventListener('pointerup', () => { wave.onpointermove = null; });
      let frame = 0; const loop = () => { tick(); if (!audio.paused) frame = requestAnimationFrame(loop); };
      audio.addEventListener('play', () => { button.replaceChildren(icon('pause')); button.setAttribute('aria-label', t('pause')); loop(); });
      audio.addEventListener('pause', () => { button.replaceChildren(icon('play')); button.setAttribute('aria-label', t('play')); tick(); });
      audio.addEventListener('loadedmetadata', tick);
      wave.append(back, lit, head); box.append(wave, el('div.mandos', null, button, time, el('span.crece'), end));
      const size = new ResizeObserver(() => { draw(); tick(); }); size.observe(wave); draw(); tick();
      box.play = () => button.click();
      clean.push(() => { cancelAnimationFrame(frame); audio.pause(); audio.removeAttribute('src'); size.disconnect(); });
      break;
    }
    case 'video': {
      box.classList.add('fija');
      const video = el('video', { src: b.src, controls: true, preload: 'metadata', playsinline: true, ...(b.poster ? { poster: imageOf(b.poster).src } : {}) });
      box.append(video); box.play = () => (video.paused ? video.play() : video.pause()); clean.push(() => { video.pause(); video.removeAttribute('src'); video.load(); });
      break;
    }
    case 'mesh': box.classList.add('fija'); clean.push(meshView(box, b)); break;
    case 'document':
      box.classList.add('fija');
      if (b.src && navigator.pdfViewerEnabled !== false) box.append(el('iframe', { src: b.src + '#toolbar=0&navpanes=0&view=FitH', title: data.title || '' }));
      else if (b.image) box.append(el('div.foto', null, el('img', { src: imageOf(b.image).src, alt: '' })));
      else box.append(el('div.espera', null, el('a.h-btn', { href: b.src, target: '_blank', rel: 'noopener' }, icon('open'), t('open'))));
      break;
    case 'colors': box.append(el('div.muestras', null, (b.items || []).map((c) => el('div', null, el('i', { style: `background:${/^#[0-9a-f]{3,8}$/i.test(c.value) ? c.value : 'transparent'}` }), el('div', null, both(c.name)), el('span.t3', null, c.value))))); break;
    case 'facts': box.append(el('div.datos', null, (b.items || []).map((f) => el('div', null, el('span', null, both(f.label)), el('span', null, both(f.value)))))); break;
    case 'link': case 'place':
      box.append(el('div.sitio', null, b.image ? el('img', { src: imageOf(b.image).src, alt: '' }) : null, el('h2', null, b.title || b.label || data.title || ''), el('p', null, b.url || (b.lat !== undefined ? `${b.lat}, ${b.lon}` : '')),
        b.url && /^https?:/i.test(b.url) ? el('a.h-btn', { href: b.url, target: '_blank', rel: 'noopener' }, icon('open'), t('visit')) : b.lat !== undefined ? el('a.h-btn', { href: `geo:${b.lat},${b.lon}` }, icon('place'), t('open')) : null));
      break;
    default: box.append(el('div.espera', null, t('noPreview')));
  }
  clean.play = () => box.play && (box.play(), true);
  return clean;
}

/** Paint a preview answer ({uri, type, title, blocks}) inside `container`, at the size the container has. Returns the
 *  function that cleans it up. {small} paints its first block to be recognised at a glance; {block} picks another. */
export function paint(container, data, { small = false, block = null, onratio = null } = {}) {
  const raiz = shade(container);
  raiz.style.display = 'block'; raiz.style.width = '100%'; raiz.style.height = '100%'; raiz.style.position = 'relative';
  const b = block === null ? mainOf(data) : (data.blocks || [])[block];
  const clean = small ? paintSmall(raiz, data || {}, b, { ratio: onratio }) : paintLarge(raiz, data || {}, b);
  const stop = () => { (typeof clean === 'function' ? [clean] : clean).forEach((f) => f()); raiz.replaceChildren(); };
  stop.play = clean.play;
  return stop;
}

// ------------------------------------------------------------------------------------------------------------ 3D

const VERT = `attribute vec3 p,n,c;attribute vec2 u;uniform mat4 m;uniform vec4 sh;varying vec3 vn,vc,vp;varying vec2 vu;
void main(){vec3 q=p;if(sh.w>.5){float h=q.z-sh.z;q.xy+=sh.xy*h;q.z=sh.z;}vn=n;vc=c;vu=u;vp=q;gl_Position=m*vec4(q,1.);}`;
const FRAG = `precision mediump float;varying vec3 vn,vc,vp;varying vec2 vu;uniform vec3 L,E;uniform float a,tx;uniform sampler2D s;
void main(){if(a<.99){gl_FragColor=vec4(0.,0.,0.,a);return;}vec3 N=normalize(vn),V=normalize(E-vp);if(dot(N,V)<0.)N=-N;
vec3 b=vc;if(tx>.5){vec4 k=texture2D(s,vu);if(k.a<.3)discard;b*=k.rgb;}b=pow(b,vec3(2.2));
float d=max(dot(N,L),0.),h=.5+.5*N.z,r=pow(1.-max(dot(N,V),0.),3.),sp=pow(max(dot(N,normalize(L+V)),0.),40.);
vec3 k=b*(.10+.24*h+.78*d)+.05*sp+.05*r*h;gl_FragColor=vec4(pow(k,vec3(.4545)),1.);}`;

/** Bytes of an STL or GLB to {data: [x y z nx ny nz r g b u v]…, groups, min, max}. Up is always z. */
async function readMesh(buffer, format) {
  const view = new DataView(buffer);
  const glb = buffer.byteLength > 12 && view.getUint32(0, true) === 0x46546c67;
  const parts = [];
  const flat = (pos, color) => {
    const out = new Float32Array((pos.length / 3) * 11);
    for (let i = 0; i < pos.length; i += 9) {
      const ax = pos[i + 3] - pos[i], ay = pos[i + 4] - pos[i + 1], az = pos[i + 5] - pos[i + 2], bx = pos[i + 6] - pos[i], by = pos[i + 7] - pos[i + 1], bz = pos[i + 8] - pos[i + 2];
      let nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx; const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l;
      for (let k = 0; k < 3; k += 1) out.set([pos[i + k * 3], pos[i + k * 3 + 1], pos[i + k * 3 + 2], nx, ny, nz, ...color, 0, 0], ((i / 3) + k) * 11);
    }
    return out;
  };
  const STONE = [0.86, 0.85, 0.82];
  if (!glb) {
    const count = buffer.byteLength >= 84 ? view.getUint32(80, true) : 0;
    let pos;
    if (count && 84 + count * 50 <= buffer.byteLength + 2) {
      pos = new Float32Array(count * 9);
      for (let i = 0, at = 84; i < count; i += 1, at += 50) for (let k = 0; k < 9; k += 1) pos[i * 9 + k] = view.getFloat32(at + 12 + k * 4, true);
    } else {
      const values = []; for (const m of new TextDecoder().decode(buffer).matchAll(/vertex\s+(\S+)\s+(\S+)\s+(\S+)/g)) values.push(+m[1], +m[2], +m[3]);
      pos = new Float32Array(values.slice(0, values.length - (values.length % 9)));
    }
    if (!pos.length) throw new Error('empty mesh');
    parts.push({ data: flat(pos, STONE), image: null });
  } else {
    let json = null; let bin = null;
    for (let at = 12; at + 8 <= buffer.byteLength;) { const size = view.getUint32(at, true); const kind = view.getUint32(at + 4, true); if (kind === 0x4e4f534a) json = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, at + 8, size))); else if (kind === 0x004e4942) bin = at + 8; at += 8 + size; }
    if (!json || bin === null || (json.extensionsRequired || []).some((x) => /draco|meshopt/i.test(x))) throw new Error('unsupported glb');
    const READ = { 5120: ['getInt8', 1, 127], 5121: ['getUint8', 1, 255], 5122: ['getInt16', 2, 32767], 5123: ['getUint16', 2, 65535], 5125: ['getUint32', 4, 1], 5126: ['getFloat32', 4, 1] };
    const accessor = (index) => {
      const a = json.accessors[index]; const n = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4, MAT4: 16 }[a.type]; const [fn, bytes, top] = READ[a.componentType]; const out = new Float32Array(a.count * n);
      if (a.bufferView === undefined) return { v: out, n };
      const bv = json.bufferViews[a.bufferView]; const start = bin + (bv.byteOffset || 0) + (a.byteOffset || 0); const stride = bv.byteStride || n * bytes;
      for (let i = 0; i < a.count; i += 1) for (let k = 0; k < n; k += 1) { const x = view[fn](start + i * stride + k * bytes, true); out[i * n + k] = a.normalized ? Math.max(-1, x / top) : x; }
      return { v: out, n };
    };
    const mul = (a, b) => { const o = new Array(16).fill(0); for (let c = 0; c < 4; c += 1) for (let r = 0; r < 4; r += 1) for (let k = 0; k < 4; k += 1) o[c * 4 + r] += a[k * 4 + r] * b[c * 4 + k]; return o; };
    const local = (n) => {
      if (n.matrix) return n.matrix;
      const [x, y, z, w] = n.rotation || [0, 0, 0, 1]; const [a, b, c] = n.scale || [1, 1, 1]; const [i, j, k] = n.translation || [0, 0, 0];
      return [(1 - 2 * (y * y + z * z)) * a, 2 * (x * y + z * w) * a, 2 * (x * z - y * w) * a, 0, 2 * (x * y - z * w) * b, (1 - 2 * (x * x + z * z)) * b, 2 * (y * z + x * w) * b, 0, 2 * (x * z + y * w) * c, 2 * (y * z - x * w) * c, (1 - 2 * (x * x + y * y)) * c, 0, i, j, k, 1];
    };
    const images = new Map();
    const texture = async (index) => {
      const source = json.textures?.[index]?.source; const img = json.images?.[source];
      if (!img || img.bufferView === undefined) return null;
      if (!images.has(source)) { const bv = json.bufferViews[img.bufferView]; images.set(source, createImageBitmap(new Blob([new Uint8Array(buffer, bin + (bv.byteOffset || 0), bv.byteLength)], { type: img.mimeType })).catch(() => null)); }
      return images.get(source);
    };
    const walk = async (index, matrix) => {
      const node = json.nodes[index]; const m = mul(matrix, local(node));
      if (node.mesh !== undefined) for (const prim of json.meshes[node.mesh].primitives) {
        if ((prim.mode ?? 4) !== 4 || prim.attributes.POSITION === undefined) continue;
        const pos = accessor(prim.attributes.POSITION).v; const nor = prim.attributes.NORMAL !== undefined ? accessor(prim.attributes.NORMAL).v : null;
        const uv = prim.attributes.TEXCOORD_0 !== undefined ? accessor(prim.attributes.TEXCOORD_0).v : null; const col = prim.attributes.COLOR_0 !== undefined ? accessor(prim.attributes.COLOR_0) : null;
        const idx = prim.indices !== undefined ? accessor(prim.indices).v : null; const total = idx ? idx.length : pos.length / 3;
        const material = json.materials?.[prim.material] || {}; const pbr = material.pbrMetallicRoughness || {}; const f = pbr.baseColorFactor || [1, 1, 1, 1]; const image = uv && pbr.baseColorTexture ? await texture(pbr.baseColorTexture.index) : null;
        const own = image || col || pbr.baseColorFactor; const base = own ? [f[0] ** 0.4545, f[1] ** 0.4545, f[2] ** 0.4545] : STONE;
        const out = new Float32Array(total * 11);
        for (let i = 0; i < total; i += 1) {
          const v = idx ? idx[i] : i; const x = pos[v * 3], y = pos[v * 3 + 1], z = pos[v * 3 + 2];
          const X = m[0] * x + m[4] * y + m[8] * z + m[12], Y = m[1] * x + m[5] * y + m[9] * z + m[13], Z = m[2] * x + m[6] * y + m[10] * z + m[14];
          out[i * 11] = X; out[i * 11 + 1] = -Z; out[i * 11 + 2] = Y;
          if (nor) { const a = nor[v * 3], b = nor[v * 3 + 1], c = nor[v * 3 + 2]; out[i * 11 + 3] = m[0] * a + m[4] * b + m[8] * c; out[i * 11 + 4] = -(m[2] * a + m[6] * b + m[10] * c); out[i * 11 + 5] = m[1] * a + m[5] * b + m[9] * c; }
          const c = col ? [col.v[v * col.n], col.v[v * col.n + 1], col.v[v * col.n + 2]] : [1, 1, 1];
          out[i * 11 + 6] = base[0] * c[0]; out[i * 11 + 7] = base[1] * c[1]; out[i * 11 + 8] = base[2] * c[2];
          if (uv) { out[i * 11 + 9] = uv[v * 2]; out[i * 11 + 10] = uv[v * 2 + 1]; }
        }
        if (!nor) { const p = new Float32Array(total * 3); for (let i = 0; i < total; i += 1) p.set(out.subarray(i * 11, i * 11 + 3), i * 3); const f2 = flat(p, base); for (let i = 0; i < total; i += 1) out.set(f2.subarray(i * 11 + 3, i * 11 + 6), i * 11 + 3); }
        parts.push({ data: out, image });
      }
      for (const child of node.children || []) await walk(child, m);
    };
    for (const index of json.scenes?.[json.scene || 0]?.nodes || json.nodes.map((_, i) => i)) await walk(index, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]);
    if (!parts.length) throw new Error('empty mesh');
  }
  const min = [Infinity, Infinity, Infinity], max = [-Infinity, -Infinity, -Infinity];
  for (const part of parts) for (let i = 0; i < part.data.length; i += 11) for (let k = 0; k < 3; k += 1) { const v = part.data[i + k]; if (v < min[k]) min[k] = v; if (v > max[k]) max[k] = v; }
  return { parts, min, max, format };
}
const meshes = new Map();
const loadMesh = (b) => {
  if (!meshes.has(b.src)) {
    meshes.set(b.src, fetch(b.src, { credentials: 'same-origin' }).then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.arrayBuffer(); }).then((bytes) => readMesh(bytes, b.format)).catch((e) => { meshes.delete(b.src); throw e; }));
    if (meshes.size > 6) meshes.delete(meshes.keys().next().value);
  }
  return meshes.get(b.src);
};

/** One mesh on one canvas, drawn on demand. */
class Scene {
  constructor(canvas) {
    this.canvas = canvas;
    const gl = canvas.getContext('webgl', { antialias: true, stencil: true, alpha: true, premultipliedAlpha: true, preserveDrawingBuffer: true });
    if (!gl) throw new Error('no webgl');
    this.gl = gl;
    const make = (type, code) => { const s = gl.createShader(type); gl.shaderSource(s, code); gl.compileShader(s); return s; };
    const p = gl.createProgram(); gl.attachShader(p, make(gl.VERTEX_SHADER, VERT)); gl.attachShader(p, make(gl.FRAGMENT_SHADER, FRAG));
    ['p', 'n', 'c', 'u'].forEach((name, i) => gl.bindAttribLocation(p, i, name)); gl.linkProgram(p); gl.useProgram(p);
    this.at = Object.fromEntries(['m', 'sh', 'L', 'E', 'a', 'tx', 's'].map((n) => [n, gl.getUniformLocation(p, n)]));
    this.parts = []; this.yaw = -0.95; this.pitch = 0.5; this.zoom = 1; this.pan = [0, 0];
    gl.enable(gl.DEPTH_TEST); gl.blendFuncSeparate(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA, gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }
  load(mesh) {
    const { gl } = this;
    for (const part of this.parts) { gl.deleteBuffer(part.buffer); if (part.texture) gl.deleteTexture(part.texture); }
    this.mesh = mesh;
    this.parts = mesh.parts.map((part) => {
      const buffer = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, buffer); gl.bufferData(gl.ARRAY_BUFFER, part.data, gl.STATIC_DRAW);
      let texture = null;
      if (part.image) {
        texture = gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D, texture); gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, part.image);
        const pow2 = (n) => (n & (n - 1)) === 0; const wrap = pow2(part.image.width) && pow2(part.image.height);
        if (wrap) gl.generateMipmap(gl.TEXTURE_2D);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, wrap ? gl.LINEAR_MIPMAP_LINEAR : gl.LINEAR);
        if (!wrap) { gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE); gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE); }
      }
      return { buffer, texture, count: part.data.length / 11 };
    });
    this.center = mesh.min.map((v, i) => (v + mesh.max[i]) / 2);
    this.radius = Math.max(1e-6, Math.hypot(...mesh.max.map((v, i) => v - mesh.min[i])) / 2);
  }
  camera() {
    const cy = Math.cos(this.yaw), sy = Math.sin(this.yaw), cp = Math.cos(this.pitch), sp = Math.sin(this.pitch);
    const D = [cp * cy, cp * sy, sp], R = [-sy, cy, 0], U = [-sp * cy, -sp * sy, cp];
    const aspect = this.canvas.width / this.canvas.height || 1; const tan = Math.tan(0.24);
    const dist = (this.radius / Math.sin(0.24) / Math.min(1, aspect) / this.zoom) * 1.04;
    const T = this.center.map((c, i) => c - (R[i] * this.pan[0] + U[i] * this.pan[1]) * this.radius);
    return { D, R, U, T, aspect, tan, dist };
  }
  matrix({ D, R, U, T, aspect, tan, dist }) {
    const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; const near = Math.max(dist - this.radius * 4, dist * 0.02), far = dist + this.radius * 4;
    const fx = 1 / (tan * aspect), fy = 1 / tan, A = (far + near) / (near - far), B = (2 * far * near) / (near - far); const tx = -dot(R, T), ty = -dot(U, T), tz = -dot(D, T) - dist;
    return [fx * R[0], fy * U[0], A * D[0], -D[0], fx * R[1], fy * U[1], A * D[1], -D[1], fx * R[2], fy * U[2], A * D[2], -D[2], fx * tx, fy * ty, A * tz + B, -tz];
  }
  project(point) {
    const m = this.m; const x = m[0] * point[0] + m[4] * point[1] + m[8] * point[2] + m[12], y = m[1] * point[0] + m[5] * point[1] + m[9] * point[2] + m[13], w = m[3] * point[0] + m[7] * point[1] + m[11] * point[2] + m[15];
    return [(x / w + 1) / 2, (1 - y / w) / 2];
  }
  draw(passes = 12) {
    const { gl, at } = this; if (!this.mesh) return;
    const cam = this.camera(); this.m = this.matrix(cam); const { D, R, U, T, dist } = cam;
    const L = [0, 1, 2].map((i) => -0.55 * R[i] + 0.7 * U[i] + 0.62 * D[i] + (i === 2 ? 0.35 : 0)); const l = Math.hypot(...L);
    gl.viewport(0, 0, this.canvas.width, this.canvas.height); gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT | gl.STENCIL_BUFFER_BIT);
    gl.uniformMatrix4fv(at.m, false, new Float32Array(this.m)); gl.uniform3f(at.L, L[0] / l, L[1] / l, L[2] / l); gl.uniform3f(at.E, T[0] + D[0] * dist, T[1] + D[1] * dist, T[2] + D[2] * dist); gl.uniform1i(at.s, 0);
    const all = () => { for (const part of this.parts) {
      gl.bindBuffer(gl.ARRAY_BUFFER, part.buffer);
      [[0, 3, 0], [1, 3, 12], [2, 3, 24], [3, 2, 36]].forEach(([i, n, o]) => { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, n, gl.FLOAT, false, 44, o); });
      if (part.texture) gl.bindTexture(gl.TEXTURE_2D, part.texture); gl.uniform1f(at.tx, part.texture ? 1 : 0); gl.drawArrays(gl.TRIANGLES, 0, part.count);
    } };
    gl.uniform4f(at.sh, 0, 0, 0, 0); gl.uniform1f(at.a, 1); gl.disable(gl.BLEND); all();
    if (this.pitch > 0.03) {           // the shadow it drops: the piece laid flat from a few nearby lights, each counted once
      const floor = this.mesh.min[2] - this.radius * 0.002;
      gl.enable(gl.BLEND); gl.enable(gl.STENCIL_TEST); gl.depthMask(false); gl.uniform1f(at.a, 0.5 / passes);
      for (let i = 0; i < passes; i += 1) {
        const w = (i / passes) * 6.283, s = 0.16 * Math.sqrt((i + 0.5) / passes); gl.clear(gl.STENCIL_BUFFER_BIT); gl.stencilFunc(gl.EQUAL, 0, 255); gl.stencilOp(gl.KEEP, gl.KEEP, gl.INCR);
        gl.uniform4f(at.sh, R[0] * 0.32 - D[0] * 0.18 + Math.cos(w) * s, R[1] * 0.32 - D[1] * 0.18 + Math.sin(w) * s, floor, 1); all();
      }
      gl.depthMask(true); gl.disable(gl.STENCIL_TEST); gl.disable(gl.BLEND);
    }
  }
}
let shared = null; let line = Promise.resolve();
const pictures = new Map();
/** A picture of a mesh for small places: one canvas for all of them, one at a time, kept once made. */
function meshPicture(b, revision = '') {
  const key = b.src + '|' + revision;
  if (!pictures.has(key)) {
    const made = line.then(async () => {
      const mesh = await loadMesh(b);
      if (!shared) { const canvas = doc.createElement('canvas'); canvas.width = 640; canvas.height = 480; shared = new Scene(canvas); }
      shared.load(mesh); shared.draw(14);
      const blob = await new Promise((resolve) => shared.canvas.toBlob(resolve, 'image/webp', 0.9));
      return URL.createObjectURL(blob);
    });
    line = made.catch(() => {});
    pictures.set(key, made.catch((e) => { pictures.delete(key); throw e; }));
  }
  return pictures.get(key);
}

function meshView(box, b) {
  const canvas = el('canvas.v3d'); const lines = doc.createElementNS('http://www.w3.org/2000/svg', 'svg'); lines.setAttribute('class', 'cot');
  const wait = el('div.espera', { style: 'position:absolute;inset:0' }, el('span.h-carga', null, t('loading')));
  box.append(canvas, wait);
  let scene = null; let frame = 0; let showDims = store.get('dims') !== false; let moving = false; let gone = false; let anim = 0;
  const dims = () => {
    const { min, max } = scene.mesh; const size = max.map((v, i) => v - min[i]); const longest = Math.max(...size);
    const unit = b.size_mm ? Math.max(...b.size_mm) / longest : (b.format || scene.mesh.format) === 'stl' ? 1 : 0;
    lines.style.opacity = showDims && unit && !moving ? '1' : showDims && unit ? '.35' : '0'; if (!unit || !showDims) return;
    const w = canvas.clientWidth, h = canvas.clientHeight; const px = (p) => { const [x, y] = scene.project(p); return [x * w, y * h]; };
    const nx = Math.cos(scene.yaw) >= 0 ? 1 : 0, ny = Math.sin(scene.yaw) >= 0 ? 1 : 0; const X = [min[0], max[0]], Y = [min[1], max[1]]; const off = longest * 0.09;
    const ox = X[nx] + (nx ? off : -off), oy = Y[ny] + (ny ? off : -off); const z0 = min[2];
    const left = px([X[nx], Y[1 - ny], z0])[0] < px([X[1 - nx], Y[ny], z0])[0] ? [X[nx], Y[1 - ny]] : [X[1 - nx], Y[ny]];
    const side = [left[0] + (left[0] === X[nx] ? 0 : nx ? -off : off), left[1] + (left[1] === Y[ny] ? 0 : ny ? -off : off)];
    const flat = scene.pitch > 1.45; const level = scene.pitch < 0.05; let d = ''; let texts = '';
    const measure = (a, c, a0, c0, value) => {
      const [p, r, p0, r0] = [a, c, a0, c0].map(px); if (Math.hypot(p[0] - r[0], p[1] - r[1]) < 26) return;
      d += `M${p0}L${p}L${r}L${r0}`; texts += `<text x="${(p[0] + r[0]) / 2}" y="${(p[1] + r[1]) / 2}">${(value * unit).toLocaleString(lang(), { maximumFractionDigits: value * unit < 10 ? 1 : 0 })} mm</text>`;
    };
    const front = level ? 0 : off;
    if (!(level && Math.abs(Math.sin(scene.yaw)) < 0.05)) measure([X[0], level ? Y[ny] : oy, z0 - (level ? off : 0)], [X[1], level ? Y[ny] : oy, z0 - (level ? off : 0)], [X[0], Y[ny], z0], [X[1], Y[ny], z0], size[0]);
    if (!(level && Math.abs(Math.cos(scene.yaw)) < 0.05)) measure([level ? X[nx] : ox, Y[0], z0 - (off - front)], [level ? X[nx] : ox, Y[1], z0 - (off - front)], [X[nx], Y[0], z0], [X[nx], Y[1], z0], size[1]);
    if (!flat) measure([side[0], side[1], z0], [side[0], side[1], max[2]], [left[0], left[1], z0], [left[0], left[1], max[2]], size[2]);
    lines.innerHTML = `<path d="${d}"/>${texts}`;
  };
  const render = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => { if (!scene || gone) return; scene.draw(moving ? 5 : 14); dims(); }); };
  const fit = () => { const k = Math.min(2, devicePixelRatio || 1); canvas.width = Math.max(2, Math.round(canvas.clientWidth * k)); canvas.height = Math.max(2, Math.round(canvas.clientHeight * k)); render(); };
  const turn = (yaw, pitch) => {
    cancelAnimationFrame(anim); const from = [scene.yaw, scene.pitch, scene.zoom, ...scene.pan]; const to = [from[0] + Math.atan2(Math.sin(yaw - from[0]), Math.cos(yaw - from[0])), pitch, 1, 0, 0]; const start = performance.now(); const ms = reduced() ? 1 : 260;
    const step = (now) => { const k = Math.min(1, (now - start) / ms), e = 1 - (1 - k) ** 3; const v = from.map((x, i) => x + (to[i] - x) * e); [scene.yaw, scene.pitch, scene.zoom] = v; scene.pan = [v[3], v[4]]; render(); if (k < 1) anim = requestAnimationFrame(step); }; anim = requestAnimationFrame(step);
  };
  const pointers = new Map(); let pinch = 0; let still = 0;
  const rest = () => { clearTimeout(still); still = setTimeout(() => { moving = false; render(); }, 160); };
  canvas.addEventListener('pointerdown', (e) => { canvas.setPointerCapture(e.pointerId); pointers.set(e.pointerId, [e.clientX, e.clientY]); pinch = 0; });
  canvas.addEventListener('pointermove', (e) => {
    const last = pointers.get(e.pointerId); if (!last || !scene) return; const dx = e.clientX - last[0], dy = e.clientY - last[1]; pointers.set(e.pointerId, [e.clientX, e.clientY]); moving = true;
    const slide = () => { const k = 2.4 / canvas.clientHeight / scene.zoom; scene.pan = [scene.pan[0] + dx * k, scene.pan[1] - dy * k]; };
    if (pointers.size === 2) { const [a, c] = [...pointers.values()]; const d = Math.hypot(a[0] - c[0], a[1] - c[1]); if (pinch) scene.zoom = Math.max(0.3, Math.min(12, scene.zoom * (d / pinch))); pinch = d; slide(); }
    else if (e.shiftKey || e.buttons & 6) slide(); else { scene.yaw -= dx * 0.0085; scene.pitch = Math.max(-1.55, Math.min(1.55, scene.pitch + dy * 0.0085)); }
    render(); rest();
  });
  const up = (e) => { pointers.delete(e.pointerId); pinch = 0; rest(); };
  canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up); canvas.addEventListener('contextmenu', (e) => e.preventDefault());
  canvas.addEventListener('wheel', (e) => { e.preventDefault(); if (!scene) return; moving = true; scene.zoom = Math.max(0.3, Math.min(12, scene.zoom * Math.exp(-e.deltaY * 0.0012))); render(); rest(); }, { passive: false });
  const size = new ResizeObserver(fit); size.observe(canvas);
  loadMesh(b).then((mesh) => {
    if (gone) return; scene = new Scene(canvas); scene.load(mesh); wait.remove(); box.append(lines);
    const button = el('button.h-btn.cotas', { type: 'button', 'aria-pressed': String(showDims), onclick: () => { showDims = !showDims; store.set('dims', showDims); button.setAttribute('aria-pressed', String(showDims)); render(); } }, t('dims'));
    if (b.size_mm || (b.format || '') === 'stl') box.append(button);
    box.append(el('div.h-seg.vistas', null, [['perspective', -0.95, 0.5], ['front', -Math.PI / 2, 0], ['top', -Math.PI / 2, 1.5607], ['side', 0, 0]].map(([key, y, p]) => el('button', { type: 'button', onclick: () => turn(y, p) }, t(key)))));
    fit();
  }).catch(() => { if (gone) return; wait.replaceChildren(b.image ? el('img', { src: imageOf(b.image).src, alt: '', style: 'max-width:100%;max-height:100%' }) : el('span', null, t('noPreview'))); });
  return () => { gone = true; cancelAnimationFrame(frame); cancelAnimationFrame(anim); size.disconnect(); if (scene) scene.gl.getExtension('WEBGL_lose_context')?.loseContext(); };
}

// ------------------------------------------------------------------------------------------------------------ <hoard-preview>

/** <hoard-preview uri="hoard://…" small></hoard-preview>, or .data = the preview answer. As a block it takes the
 *  width it is given and the height its content asks for; give it a height and it fills it. */
class HoardPreview extends HTMLElement {
  static get observedAttributes() { return ['uri', 'small']; }
  connectedCallback() { this.#go(); }
  disconnectedCallback() { this.#stop?.(); this.#stop = null; this.#seen?.disconnect(); }
  attributeChangedCallback(name, before, after) { if (before !== after && this.isConnected) { if (name === 'uri') this.#data = null; this.#go(); } }
  set data(value) { this.#data = value; if (this.isConnected) this.#go(); }
  get data() { return this.#data; }
  play() { return this.#stop?.play?.(); }
  #data = null; #stop = null; #seen = null; #turn = 0;
  #go() {
    const turn = ++this.#turn; const small = this.hasAttribute('small');
    if (!this.style.display) this.style.display = 'block';
    const show = (data) => {
      if (turn !== this.#turn || !this.isConnected) return;
      this.#stop?.();
      if (small && !this.style.height && !this.style.aspectRatio && !this.hasAttribute('fill')) this.style.aspectRatio = String(ratio(data));
      this.#stop = paint(this, data, { small, onratio: (r) => { if (small && !this.style.height && !this.hasAttribute('fill') && !(mainOf(data) || {}).width && r) this.style.aspectRatio = String(Math.min(3.2, Math.max(0.45, r))); } });
      this.dispatchEvent(new CustomEvent('hoard-preview', { detail: data }));
    };
    if (this.#data) { show(this.#data); return; }
    const uri = this.getAttribute('uri'); if (!parse(uri)) return;
    const load = () => previewOf(uri).then((data) => { this.#data = data; show(data); }, () => show({ uri, type: this.getAttribute('type') || '', blocks: [] }));
    if (!small) { load(); return; }
    this.#seen?.disconnect();
    this.#seen = new IntersectionObserver((entries) => { if (entries.some((e) => e.isIntersecting)) { this.#seen.disconnect(); load(); } }, { rootMargin: '300px' });
    this.#seen.observe(this);
  }
}
if (!customElements.get('hoard-preview')) customElements.define('hoard-preview', HoardPreview);

// ------------------------------------------------------------------------------------------------------------ what is selected

const g = window.hoardGestures && typeof window.hoardGestures === 'object' ? window.hoardGestures : {};
window.hoardGestures = g;
/** A page inside another page of ours: the outer one draws the tray. */
const nested = (() => { try { return window.parent !== window && Boolean(window.parent.document.querySelector('hoard-gestures,script[src$="/gestures.js"]')); } catch { return false; } })();
const isOff = (name) => (nested && name === 'trayUI') || root.dataset.hoardGestures === 'off' || g.off === true || (Array.isArray(g.off) && g.off.includes(name));
const THING = '[data-hoard-thing]';
const MARKED = '[aria-selected="true"],[aria-current]:not([aria-current="false"]),[aria-pressed="true"],[data-selected="true"],[data-state="selected"],.is-selected,.selected';
const shown = (node) => node.isConnected && node.getClientRects().length > 0;
const visibleThings = () => [...doc.querySelectorAll(THING)].filter((node) => parse(node.dataset.hoardThing) && shown(node));
function titleIn(node) {
  if (node.dataset.hoardTitle) return node.dataset.hoardTitle;
  const named = node.querySelector('[data-hoard-title],h1,h2,h3,h4,b,strong,.title');
  return ((named && (named.dataset.hoardTitle || named.textContent)) || node.getAttribute('aria-label') || node.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 120);
}
/** An address, an element or an object to {uri, app, kind, id, title, type, el}. What is not a thing gives null. */
export function asThing(value) {
  if (!value) return null;
  if (value instanceof Element) {
    const node = value.closest(THING); const p = node && parse(node.dataset.hoardThing);
    return p ? { ...p, title: titleIn(node), type: node.dataset.hoardType || '', el: node } : null;
  }
  if (typeof value === 'string') {
    const p = parse(value); if (!p) return null;
    const node = doc.querySelector(`[data-hoard-thing="${CSS.escape(p.uri)}"]`);
    return { ...p, title: node ? titleIn(node) : '', type: node ? node.dataset.hoardType || '' : '', el: node || null };
  }
  if (typeof value === 'object') {
    const p = parse(value.uri); const kept = Object.fromEntries(Object.entries(value).filter(([, v]) => v !== undefined && v !== null && v !== ''));
    if (!p) return kept.path || kept.text || kept.url || kept.tray ? { title: '', type: '', app: '', ...kept } : null;
    return { ...asThing(p.uri), ...kept, ...p };
  }
  return null;
}
let pressed = null; let hovered = null;
const deepActive = () => { let node = doc.activeElement; while (node && node.shadowRoot && node.shadowRoot.activeElement) node = node.shadowRoot.activeElement; return node; };
/** The thing the page itself is about: <meta name="hoard-thing">, or the page's address against the app's own patterns. */
function pageThing() {
  const said = doc.querySelector('meta[name="hoard-thing"]')?.content; if (parse(said)) return asThing(said);
  let here = location.pathname + location.search + location.hash; try { here = decodeURI(here); } catch { /* as it came */ }
  for (const { uri, path } of Array.isArray(info.open) ? info.open : []) {
    const holes = []; const rx = (s) => s.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace(/\{(\w+)\}/g, (_, n) => { holes.push(n); return '([^/?#&]+)'; });
    const cut = path.lastIndexOf('?'); const base = cut < 0 ? path : path.slice(0, cut); const part = cut < 0 ? '' : path.slice(cut + 1).split('&').find((x) => x.includes('{id}'));
    if (!base.includes('{id}') && !part) continue;
    let m = null; try { m = new RegExp('^' + rx(base) + (part && !base.includes('{id}') ? '\\?(?:[^#]*&)?' + rx(part) : '') + '(?=$|[?#&/])').exec(here); } catch { continue; }
    const found = m && asThing(uri.replace(/\{(\w+)\}/g, (_, n) => m[holes.indexOf(n) + 1] ?? ''));
    if (found) return { ...found, title: found.title || (doc.querySelector('main h1,h1')?.textContent || '').trim().slice(0, 120), page: true };
  }
  return null;
}
/** What the gestures act on, best guess first: what the app says, the focus, what is marked, what was pressed last, the page, the pointer. */
export function selected() {
  if (typeof g.selection === 'function') {
    let list = null; try { list = g.selection(); } catch { list = null; }
    list = (Array.isArray(list) ? list : list ? [list] : []).map(asThing).filter(Boolean);
    if (list.length) return list;
  }
  const active = deepActive(); const focus = active && active !== doc.body && active.closest && active.closest(THING);
  const marked = visibleThings().filter((node) => node.matches(MARKED));
  if (marked.length > 1) return marked.map(asThing);
  if (focus && active === focus) return [asThing(focus)];
  if (marked.length) return [asThing(marked[0])];
  if (focus) return [asThing(focus)];
  if (pressed && shown(pressed)) return [asThing(pressed)];
  const page = pageThing(); if (page) return [page];
  return hovered && shown(hovered) ? [asThing(hovered)] : [];
}

// ------------------------------------------------------------------------------------------------------------ the layer everything is drawn in

const host = el('hoard-gestures', { 'data-hoard-dock-layer': '' });
let raiz = null; let toasts = null;
function layer() {
  if (!raiz) { raiz = shade(host); toasts = el('div.avisos', { role: 'status', 'aria-live': 'polite' }); raiz.append(toasts); }
  if (!host.isConnected) (doc.body || root).append(host);
  return raiz;
}
const windows = [];
/** A modal window of ours. Keys pressed inside stay inside: the page's shortcuts never see them. */
function windowed(className, label, { onclose } = {}) {
  layer();
  const panel = el('div.h-suelto.' + className, { tabindex: '-1' });
  const veil = el('div.velo', { onclick: () => close() });
  const dialog = el('dialog.capa', { 'aria-label': label }, veil, panel);
  let closed = false;
  const place = () => { const top = windows[windows.length - 1]; (top ? top.dialog : raiz).append(toasts); };
  const close = () => {
    if (closed) return; closed = true; windows.splice(windows.indexOf(handle), 1); place();
    let ended = false; const finish = () => { if (ended) return; ended = true; if (dialog.open) dialog.close(); dialog.remove(); };
    const leaving = handle.leave && !reduced() ? handle.leave() : null;
    if (leaving) { dialog.style.pointerEvents = 'none'; leaving.onfinish = finish; setTimeout(finish, 240); } else finish();
    onclose?.();
  };
  for (const type of ['keydown', 'keyup', 'keypress']) dialog.addEventListener(type, (e) => { e.stopPropagation(); if (type === 'keydown') handle.key?.(e); });
  dialog.addEventListener('cancel', (e) => { e.preventDefault(); if (!handle.escape?.()) close(); });
  const handle = { dialog, panel, veil, close, key: null, escape: null, leave: null };
  raiz.append(dialog); dialog.showModal(); windows.push(handle); place();
  return handle;
}

/** toast('Hecho', {actions: [{title, run}], progress: 0..1, ms: 0}) → {update, close} */
export function toast(text, { actions = [], progress = null, ms = 5200, bad = false, iconName = null } = {}) {
  layer();
  const node = el('div.h-toast.h-suelto', bad ? { role: 'alert' } : null); let timer = 0;
  const handle = {
    update({ text: words = text, actions: list = [], progress: value = null, ms: wait = 5200, bad: wrong = false }) {
      text = words;
      node.replaceChildren(...[iconName ? icon(iconName) : null, el('span.corta', { title: words, ...(wrong ? { style: 'color:var(--hoard-peligro-tinta)' } : {}) }, words), value !== null ? el('div.h-prog', { style: `--v:${value}` }) : null,
        ...list.map((a) => el('button.h-btn' + (a.quiet ? '.h-btn-0' : '') + '.h-btn-s', { type: 'button', onclick: () => { if (a.stay !== true) handle.close(); a.run(); } }, both(a.title))),
        el('button.h-btn.h-btn-0.h-btn-i.h-btn-s', { type: 'button', 'aria-label': t('close'), style: 'width:24px', onclick: () => handle.close() }, icon('x'))].filter(Boolean));
      clearTimeout(timer); if (wait) timer = setTimeout(handle.close, wait);
    },
    close() { clearTimeout(timer); node.remove(); },
  };
  handle.update({ text, actions, progress, ms, bad });
  toasts.append(node);
  while (toasts.children.length > 4) toasts.firstChild.remove();
  return handle;
}
const complain = (error) => { if (error?.name !== 'AbortError') toast((error && error.message) || t('failed'), { bad: true, ms: 7000 }); };

// ------------------------------------------------------------------------------------------------------------ opening, converting, asking

export async function openThing(thing) {
  thing = asThing(thing); if (!thing) return;
  if (thing.url && !thing.uri) { window.open(thing.url, '_blank', 'noopener'); return; }
  if (!thing.uri) return;
  if (typeof g.open === 'function' && thing.app === info.app && g.open(thing) !== false) return;
  try {
    const got = await ask('/api/open', { method: 'POST', body: { uri: thing.uri, start: true } }).catch((error) => { if (error.body && error.body.url) return error.body; throw error; });
    if (!got.opened && got.url) window.open(got.url, '_blank', 'noopener');
  } catch (error) { complain(error); }
}
const openApp = (app) => ask(`/api/apps/${q(app)}/open`, { method: 'POST', body: { mode: 'window' } }).catch(complain);

/** How the Hub is told what to convert: a thing by its address, or what the tray holds that is no app's yet. */
const sourceOf = (thing) => (thing.uri ? { uri: thing.uri } : thing.path ? { path: thing.path } : thing.url ? { url: thing.url } : { text: thing.text });
const jobs = new Map();
const running = () => store.get('jobs') || [];
const dispatch = (name, detail) => doc.dispatchEvent(new CustomEvent(name, { detail }));
function follow(id, title) {
  if (jobs.has(id)) return jobs.get(id);
  const note = toast(title || t('working'), { progress: 0.04, ms: 0 }); let wait = 900;
  const forgetJob = () => { store.set('jobs', running().filter((x) => x.id !== id)); jobs.delete(id); };
  const done = new Promise((resolve) => {
    const failed = (error, name) => {
      forgetJob(); resolve(null);
      note.update({ text: [name || title, error.message].filter(Boolean).join(': '), bad: true, ms: 9000, actions: error.status === 404 ? [] : [{ title: { es: 'Seguir', en: 'Resume' }, run: () => ask('/api/materials/convert/resume', { method: 'POST', body: { id } }).then(() => remember(id, title), complain) }] });
    };
    const look = async () => {
      let job;
      try { job = await ask('/api/materials/convert?id=' + q(id)); } catch (error) { if (error.status === 404) failed(error); else { wait = Math.min(8000, wait * 1.5); setTimeout(look, wait); } return; }
      const name = job.title || title || t('working'); const steps = job.steps || []; const step = steps.find((s) => s.state === 'running');
      if (job.state === 'running') {
        note.update({ text: step ? `${name}. ${both(step.does)}` : name, progress: Math.max(0.04, Math.min(0.97, ((job.done || 0) + (step?.progress || 0.35)) / Math.max(1, job.total || 1))), ms: 0 });
        wait = Math.min(4000, wait * 1.15); setTimeout(look, wait); return;
      }
      if (job.state === 'needs_confirm' || job.state === 'needs_input') { forgetJob(); note.update({ text: `${name}. ${t('confirm')}`, ms: 0, actions: [{ title: t('open'), run: () => openApp('hub') }] }); resolve(job); return; }
      if (job.state !== 'done') { failed(new Failure(both(job.error) || both(steps.find((s) => s.state === 'failed')?.error) || t('failed')), name); return; }
      forgetJob(); const result = job.result || {}; const thing = result.uri ? asThing({ uri: result.uri, title: result.title, type: result.type }) : null;
      forget('/things'); forget('preview '); dispatch('hoard-converted', { job, result });
      note.update({ text: job.title || t('done'), ms: 12000, actions: [thing && { title: t('look'), stay: true, quiet: true, run: () => preview(thing) }, (thing || result.open) && { title: t('open'), run: () => (thing ? openThing(thing) : window.open(info.hub + result.open, '_blank', 'noopener')) }].filter(Boolean) });
      resolve(job);
    };
    look();
  });
  jobs.set(id, done);
  return done;
}
const remember = (id, title) => { store.set('jobs', [...running().filter((x) => x.id !== id), { id, title, at: Date.now() }].slice(-8)); return follow(id, title); };

/** convert('hoard://…' | things, {to: 'deck', route, into, args, title}). Resolves with the finished job of each. */
export async function convert(things, { to, route, into, args, title } = {}) {
  const list = (Array.isArray(things) ? things : [things]).map(asThing).filter(Boolean); const out = [];
  for (const thing of list) {
    try {
      const job = await ask('/api/materials/convert', { method: 'POST', body: { ...sourceOf(thing), ...(to ? { to } : {}), ...(route ? { route } : {}), ...(into ? { into } : {}), ...(args ? { args } : {}), ...(title ? { title } : {}), lang: lang() } });
      out.push(remember(job.id, job.title || thing.title));
    } catch (error) { complain(error); out.push(null); }
  }
  return Promise.all(out);
}
/** tonight(things, 'what to do'): the night shift takes it. */
export async function tonight(things, instruction = '') {
  const list = (Array.isArray(things) ? things : [things]).map(asThing).filter((x) => x && x.uri);
  try {
    for (const thing of list) await ask('/api/night/queue', { method: 'POST', body: { uri: thing.uri, ...(thing.title ? { title: thing.title } : {}), ...(instruction ? { instruction } : {}) } });
    toast(t('queued') + (list.length === 1 && list[0].title ? ': ' + list[0].title : ''), { iconName: 'moon' });
  } catch (error) { complain(error); }
}
/** askFaustus(things, 'the question'): Faustus's panel, with those things in front. */
export function askFaustus(things = [], text = '') {
  const list = (Array.isArray(things) ? things : [things]).map(asThing).filter(Boolean);
  const event = new CustomEvent('hoard:copilot-ask', { cancelable: true, detail: { text, things: list.map(({ uri, kind, id, title, type, app, url, text: words }) => ({ uri, kind, object_id: id, title, type, app, url, text: words })) } });
  window.dispatchEvent(event);
  if (!event.defaultPrevented) openApp('faustus');
}
const copy = (text) => navigator.clipboard?.writeText(text).then(() => toast(t('copied')), complain);
/** The best way to each kind of result: a person picks what they want, not which app makes it. */
function destinations(routes) {
  const best = new Map();
  for (const r of routes) { const key = `${bare(r.to)}|${r.into || ''}|${r.to_label ? plain(allWords(r.to_label)) : ''}`; const known = best.get(key); if (!known || (r.score ?? 0) > (known.score ?? 0)) best.set(key, r); }
  return [...best.values()].sort((a, b) => (b.score ?? 0) - (a.score ?? 0));
}
const pathOf = (r) => { const seen = []; for (const s of r.steps || []) { const n = names[s.app] || shortName(s.app_name) || appName(s.app); if (seen[seen.length - 1] !== n) seen.push(n); } return seen.join(', '); };
const timeOf = (r) => (r.seconds ? (r.seconds < 90 ? `${Math.max(1, Math.round(r.seconds))} s` : `${Math.round(r.seconds / 60)} min`) : r.time ? t(r.time) : '');
const labelOf = (r) => both(r.to_label) || typeName(r.to);

// ------------------------------------------------------------------------------------------------------------ Space: the look

let look = null;
/** preview('hoard://…' | thing | preview answer, {from: element, list: [...], step: (±1) => {uri, from} | null, onClose}) */
export function preview(what, options = {}) {
  const answer = what && Array.isArray(what.blocks) ? what : null;
  let thing = answer ? { title: answer.title || '', type: answer.type || '', app: '', ...(asThing(answer.uri) || {}) } : asThing(what);
  if (!thing) return null;
  if (answer && answer.title) thing.title = answer.title;
  if (look) { look.show(thing, answer, options.from); return look; }
  const list = (options.list || []).map(asThing).filter(Boolean);
  let at = options.from || thing.el || null; let stop = null; let turn = 0;
  const box = windowed('h-vistazo', t('look'), { onclose: () => { setTimeout(() => stop?.(), 200); look = null; options.onClose?.(thing.uri); const back = thing.el; if (back && shown(back) && back.tabIndex >= 0) back.focus({ preventScroll: true }); } });
  const { panel } = box;
  const noFocus = (e) => e.preventDefault();
  const rect = (node) => { const r = node && shown(node) && node.getBoundingClientRect(); return r && r.width > 8 && r.bottom > 0 && r.top < innerHeight ? r : null; };
  const grow = (node, back) => {
    if (!node || reduced()) return null; const a = rect(node.querySelector('hoard-preview,img,canvas,video')) || rect(node); const b = panel.getBoundingClientRect(); if (!a) return null;
    const small = { transform: `translate(${a.left - b.left}px,${a.top - b.top}px) scale(${a.width / b.width},${a.height / b.height})`, opacity: 0.35 };
    return panel.animate(back ? [{ transform: 'none', opacity: 1 }, { ...small, opacity: 0 }] : [small, { transform: 'none', opacity: 1 }], { duration: back ? 150 : 200, easing: 'cubic-bezier(.2,.8,.2,1)', fill: back ? 'forwards' : 'none' });
  };
  panel.style.transformOrigin = '0 0';
  box.leave = () => { const going = grow(at, true); box.veil.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 150, fill: 'forwards' }); return going || panel.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 110, fill: 'forwards' }); };
  const near = (dir) => {
    if (options.step) return options.step(dir);
    const all = list.length > 1 ? list : visibleThings().map(asThing); const i = all.findIndex((x) => x.uri === thing.uri);
    return i < 0 ? null : all[i + dir] || null;
  };
  const go = (dir) => {
    const next = near(dir); const to = next && asThing(next); if (!to) return;
    at = next.from || to.el || at; if (to.el) { to.el.scrollIntoView({ block: 'nearest' }); pressed = to.el; }
    dispatch('hoard-look', { uri: to.uri, el: to.el || null }); draw(to, null);
  };
  const leaveTo = (run) => () => { box.close(); run(); };
  const row = (label, value) => (value ? el('div.d', null, el('span', null, label), el('span', { title: typeof value === 'string' ? value : null }, value)) : null);
  async function draw(next, data) {
    const mine = ++turn; stop?.(); stop = null; thing = next;
    const name = el('b.corta', null, thing.title || ''); const sub = el('span.t2.corta', { style: 'flex:0 1 auto' }); const kind = el('span', { style: 'display:contents' }, icon(thing.type || thing.kind)); const seg = el('div.h-seg.no-m', { hidden: true });
    const nav = (dir, label, ic) => el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': label, title: label, onpointerdown: noFocus, onclick: () => go(dir) }, icon(ic));
    const view = el('div.ver', null, el('div.espera', null, el('span.h-carga', null, t('loading')))); const card = el('aside.ficha');
    const button = (title, ic, run) => el('button.h-btn', { type: 'button', onclick: run }, icon(ic), title);
    const acts = el('div.acc', null, button(t('convert'), 'go', () => palette({ things: [thing] })), button('Faustus', 'faustus', leaveTo(() => askFaustus([thing]))), isOff('tray') ? null : button(t('tray'), 'tray', () => tray.add([thing])), button(t('open'), 'open', leaveTo(() => openThing(thing))));
    panel.replaceChildren(el('div.cab', null, kind, name, sub, el('span.crece'), seg, nav(-1, t('previous'), 'previous'), nav(1, t('next'), 'next'),
      el('button.h-btn.no-m', { type: 'button', onpointerdown: noFocus, onclick: leaveTo(() => askFaustus([thing])) }, t('ask')), el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': t('close'), title: 'Esc', onpointerdown: noFocus, onclick: () => box.close() }, icon('x'))), el('div.cuerpo', null, view, card), acts);
    panel.focus({ preventScroll: true });
    let one = null; let routes = []; let facts = []; let type = thing.type;
    const paintCard = () => {
      if (mine !== turn) return;
      if (one && one.title && !thing.title) { thing.title = one.title; name.textContent = one.title; }
      if (one && one.summary && !sub.textContent) sub.textContent = one.summary;
      const from = one && one.made_from;
      card.replaceChildren(...[
        row(t('what'), both(one?.type_label) || typeName(type)), ...facts.map((f) => row(both(f.label), both(f.value))),
        row(t('app'), thing.app ? el('span', { style: 'display:inline-flex;align-items:center;gap:6px' }, mark(thing.app), appName(thing.app)) : ''), row(t('changed'), one?.updated ? when(one.updated) : ''),
        row(t('project'), one?.project?.title), row(t('from'), from ? from.title || appName((parse(from.uri) || {}).app) : ''),
        ...(routes.length ? [el('h3', null, t('convert')), ...destinations(routes).slice(0, 9).map((r) => el('button.h-fila', { type: 'button', title: [both(r.does), pathOf(r)].filter(Boolean).join('. '), onclick: () => take(r, [thing]) }, icon(r.to), el('span.h-crece', null, labelOf(r)), el('small', null, timeOf(r))))] : [])].filter(Boolean));
    };
    paintCard();
    if (thing.uri) { thingOf(thing.uri).then((x) => { one = x; paintCard(); }, () => {}); routesOf(thing.uri).then((r) => { routes = r; paintCard(); }, () => {}); }
    try {
      data = data || thing.preview || await previewOf(thing.uri); if (mine !== turn) return;
      if (data.title) { thing.title = thing.title || data.title; name.textContent = thing.title; } type = data.type || type; kind.replaceChildren(icon(type || thing.kind));
      const blocks = data.blocks || []; const main = blocks.map((b, i) => [b, i]).filter(([b]) => b.as !== 'facts'); if (main.length) facts = blocks.filter((b) => b.as === 'facts').flatMap((b) => b.items || []);
      const show = (index) => {
        stop?.(); view.className = blocks[index]?.as === 'mesh' ? 'ver aire' : 'ver'; const frame = el('div', { style: 'position:relative;height:100%' }); view.replaceChildren(frame); view.scrollTop = 0; stop = paint(frame, { ...data, uri: thing.uri || data.uri }, { block: index });
        [...seg.children].forEach((x) => x.setAttribute('aria-pressed', String(Number(x.dataset.i) === index)));
      };
      if (main.length > 1) { seg.hidden = false; seg.replaceChildren(...main.map(([b, i]) => el('button', { type: 'button', 'data-i': String(i), onpointerdown: noFocus, onclick: () => show(i) }, blockName(b)))); }
      show(main.length ? main[0][1] : 0); paintCard();
    } catch (error) { if (mine === turn) view.replaceChildren(el('div.espera', null, el('span', null, error.message || t('noPreview')))); }
  }
  box.key = (e) => {
    const node = e.composedPath()[0]; const is = (s) => node instanceof Element && node.matches(s); const key = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && key === 'k') { e.preventDefault(); palette({ things: [thing] }); }
    else if (e.ctrlKey || e.metaKey || e.altKey) return;
    else if (key === ' ' && !is('button,a,input,textarea,select,video')) { e.preventDefault(); if (!e.repeat) box.close(); }
    else if (is('input,textarea,select,video,[role=slider]')) return;
    else if (key === 'arrowright' || key === 'arrowleft') { e.preventDefault(); go(key === 'arrowright' ? 1 : -1); }
    else if (key === 'arrowdown' || key === 'arrowup') { const v = panel.querySelector('.ver'); e.preventDefault(); if (v && v.scrollHeight > v.clientHeight + 4) v.scrollBy({ top: key === 'arrowdown' ? 90 : -90 }); else go(key === 'arrowdown' ? 1 : -1); }
    else if (key === 'pagedown' || key === 'pageup') { const v = panel.querySelector('.ver'); v?.scrollBy({ top: (key === 'pagedown' ? 0.85 : -0.85) * v.clientHeight }); }
    else if (key === 'enter' && !is('button,a')) { e.preventDefault(); if (!stop?.play?.()) leaveTo(() => openThing(thing))(); }
  };
  look = { close: box.close, show: (next, data, node) => { at = node || next.el || at; draw(next, data); }, get uri() { return thing.uri; }, next: () => go(1), previous: () => go(-1) };
  loadNames(); draw(thing, answer); styled.then(() => { if (look) grow(at, false); });
  return look;
}
const blockName = (b) => ({ image: ['Imagen', 'Image'], gallery: ['Imágenes', 'Images'], text: ['Texto', 'Text'], code: ['Código', 'Code'], table: ['Tabla', 'Table'], audio: ['Audio', 'Audio'], video: ['Vídeo', 'Video'], mesh: ['3D', '3D'], document: ['PDF', 'PDF'], colors: ['Colores', 'Colours'], link: ['Enlace', 'Link'], place: ['Lugar', 'Place'] }[b.as] || [b.as, b.as])[lang() === 'es' ? 0 : 1];
/** Take a route: at once, or after the data only the person knows. */
function take(route, things, into) {
  if ((route.asks || []).some((a) => a.required)) { pal?.close(); palette({ things, form: route, into }); return; }
  convert(things, { route: route.id, to: route.to, ...(into ? { into } : {}) });
}

// ------------------------------------------------------------------------------------------------------------ Ctrl K: the palette

const providers = new Map();
/** provide('mine', async (text, things, signal) => [rows]) adds a source of rows; call what it returns to take it out. */
export function provide(id, source) { providers.set(id, source); return () => providers.delete(id); }
let pal = null;
const pageName = () => shortName(info.name || '') || t('actions');
function actionRows(things) {
  let list = g.actions; try { if (typeof list === 'function') list = list(things); } catch { list = []; }
  return (Array.isArray(list) ? list : []).filter((a) => { try { return a && (!a.when || a.when(things)); } catch { return false; } })
    .map((a) => ({ weight: 10, ...a, id: 'app:' + (a.id || allWords(a.title)), group: a.group || pageName(), run: () => a.run(things) }));
}
/** palette({things, query, form}) opens it; pressing Ctrl K again closes it. */
export function palette({ things = null, query = '', form = null, into = null } = {}) {
  if (pal) { pal.close(); return null; }
  let on = things ? (Array.isArray(things) ? things : [things]).map(asThing).filter(Boolean) : selected();
  const before = deepActive(); let controller = null; let timer = 0; let rows = []; let active = 0; let moved = false; let asking = null; let routes = []; let apps = []; let formats = []; let found = []; const fromProviders = new Map();
  const box = windowed('h-paleta', t('actions'), { onclose: () => { pal = null; controller?.abort(); clearTimeout(timer); if (before && before.isConnected && !look) before.focus?.({ preventScroll: true }); } });
  const { panel } = box;
  const input = el('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', role: 'combobox', 'aria-expanded': 'true', 'aria-controls': 'lista' }); input.value = query;
  const head = el('div.pal-s'); const listing = el('div.pal-l', { id: 'lista', role: 'listbox' });
  const lead = () => on.find((x) => x.uri || x.path || x.url || x.text);
  const header = () => {
    input.placeholder = on.length ? t('placeholder') : t('placeholderAll'); input.setAttribute('aria-label', input.placeholder); head.hidden = !on.length; if (!on.length) return;
    head.replaceChildren(icon(on[0].type || on[0].kind), el('span.corta', { style: 'color:var(--hoard-tinta)' }, on.length === 1 ? on[0].title || appName(on[0].app) : t('things', on.length)), on.length === 1 && on[0].app ? el('span', null, appName(on[0].app)) : '',
      el('button.h-btn.h-btn-0', { type: 'button', title: t('unselect'), 'aria-label': t('unselect'), onclick: () => drop() }, icon('x')));
  };
  const drop = () => { on = []; routes = []; formats = []; header(); later(); render(); input.focus(); };
  const collect = () => {
    const text = input.value.trim(); const out = []; const one = on.length === 1 ? on[0] : null; const movable = on.filter((x) => x.uri || x.path || x.text || x.url);
    for (const r of on.length ? destinations(routes) : []) out.push({ id: 'to:' + r.id, group: t('convert'), title: labelOf(r), detail: pathOf(r), after: timeOf(r), icon: r.to, hint: both(r.does), weight: 8, keywords: [allWords(r.to_label), ALSO[bare(r.to)], allWords(r.does), 'convertir convert turn into pasar'].join(' '),
      run: () => take(r, on), alt: { run: () => tonight(on, `${t('convert')}: ${labelOf(r)}. ${both(r.does)}`) } });
    out.push(...actionRows(on));
    if (on.length) out.push(
      one && { id: 'look', title: t('look'), icon: 'eye', keys: t('space'), keywords: 'ver vista previa mirar preview look view', run: () => preview(one) },
      one && one.uri && { id: 'open', title: one.app && one.app !== info.app ? t('openIn', appName(one.app)) : t('open'), icon: 'open', keywords: 'abrir ir open go', run: () => openThing(one) },
      { id: 'ask', title: t('ask'), icon: 'faustus', keywords: 'preguntar chat ayuda ask help agente', run: () => askFaustus(on, '') },
      movable.some((x) => x.uri) && { id: 'night', title: t('tonight'), icon: 'moon', keywords: 'noche turno terminar acabar night later finish luego', run: () => tonight(on) },
      movable.length > 0 && !isOff('tray') && !on[0].tray && { id: 'tray', title: t('toTray'), icon: 'tray', keywords: 'bandeja guardar llevar mover tray keep carry move', run: () => tray.add(on) },
      one && one.uri && { id: 'copy', title: t('copy'), icon: 'copy', keywords: 'copiar enlace direccion copy link address', run: () => copy(one.uri) },
      ...(one ? formats.map((f) => ({ id: 'save:' + f, title: t('save', nameOf(f)), icon: 'save', keywords: `guardar descargar exportar bajar save download export ${f} ${ALSO[bare(f)] || ''}`, weight: -4, quiet: true, run: () => saveAs(one, f) })) : []));
    for (const list of fromProviders.values()) out.push(...list);
    for (const a of apps) if (a.id !== info.app) out.push({ id: 'app-' + a.id, group: t('goto'), title: shortName(a.name), icon: mark(a.id), detail: both(a.tagline || a.short || ''), keywords: `${a.id} ${allWords(a.description || '')} app`, weight: -2, quiet: on.length > 0, run: () => openApp(a.id) });
    out.push(...found);
    if (text) out.push({ id: 'ask-text', title: t('askQ', text), icon: 'faustus', always: true, weight: -90, run: () => askFaustus(on, text) }, on.some((x) => x.uri) && { id: 'night-text', title: t('tonightQ', text), icon: 'moon', always: true, weight: -91, run: () => tonight(on, text) });
    return out.filter(Boolean);
  };
  const rank = (row, words, whole) => {
    if (row.always) return 100 + (row.weight || 0) - (row.weight < -50 ? 9 : 80);
    const title = plain(allWords(row.title)); const more = ' ' + plain([title, allWords(row.detail), allWords(row.keywords), allWords(row.group)].join(' ')); let score = 0;
    for (const w of words) { const hit = title.startsWith(w) ? 60 : (' ' + title).includes(' ' + w) ? 42 : more.includes(' ' + w) ? 22 : w.length > 2 && more.includes(w) ? 8 : 0; if (!hit) return 0; score += hit; }
    return score / words.length + (title === whole ? 40 : 0) + (row.weight || 0) + 20;
  };
  const groupOf = (r) => both(r.group) || t('actions');
  function render() {
    if (asking) return;
    const whole = plain(input.value.trim()); const words = whole.split(/\s+/).filter(Boolean); const keep = moved && rows[active] ? rows[active].id : null;
    let list = collect(); if (words.length) list = list.map((r) => [rank(r, words, whole), r]).filter(([s]) => s > 0).sort((a, b) => b[0] - a[0]).map(([, r]) => r); else list = list.filter((r) => !r.quiet);
    const groups = new Map(); for (const r of list) { const name = groupOf(r); if (!groups.has(name)) groups.set(name, []); if (groups.get(name).length < (words.length ? 10 : 45)) groups.get(name).push(r); }
    rows = [...groups.values()].flat(); active = keep ? Math.max(0, rows.findIndex((r) => r.id === keep)) : 0; let i = 0;
    const nodes = []; for (const [name, items] of groups) { nodes.push(el('h4', null, name)); for (const r of items) nodes.push(line2(r, i++)); }
    if (!rows.length) nodes.push(el('div.nada', null, controller ? el('span.h-carga', null, t('loading')) : t('none'))); listing.replaceChildren(...nodes); marker(!keep);
  }
  const line2 = (r, i) => el('div.h-fila', { role: 'option', id: 'o' + i, title: r.hint || null, 'data-peligro': r.danger ? '' : null, onpointermove: () => { if (active !== i) { active = i; moved = true; marker(true); } }, onclick: () => pick(i) },
    r.icon instanceof Element ? r.icon.cloneNode(true) : icon(r.icon || 'go'), el('b', null, both(r.title)), el('span.tras', null, both(r.detail || '')), r.after ? el('small', null, r.after) : null, r.badge ? el('span.h-ins', null, both(r.badge)) : null, r.keys ? el('span.h-tecl', null, r.keys) : null);
  function marker(quiet) { [...listing.querySelectorAll('.h-fila')].forEach((x, i) => { x.setAttribute('aria-selected', String(i === active)); if (i === active && !quiet) x.scrollIntoView({ block: 'nearest' }); }); input.setAttribute('aria-activedescendant', rows.length ? 'o' + active : ''); }
  const act = (run) => { box.close(); try { Promise.resolve(run()).catch(complain); } catch (error) { complain(error); } };
  const back = () => { if (asking) { asking.replaceWith(listing); asking = null; } input.hidden = false; input.focus(); render(); };
  const pick = (i, other = false) => {
    const r = rows[i]; if (!r) return; const run = other && r.alt ? r.alt.run : r.run; if (!r.confirm) { act(run); return; }
    asking = el('div.pide', null, el('b', null, both(r.confirm)), el('div.h-pie', null, el('button.h-btn', { type: 'button', onclick: back }, t('cancel')), el('button.h-btn' + (r.danger ? '.h-btn-x.h-lleno' : '.h-btn-1'), { type: 'button', onclick: () => act(run) }, both(r.confirmLabel || r.title)))); listing.replaceWith(asking); asking.querySelector('.h-pie').lastChild.focus();
  };
  const showForm = (route) => {
    const fields = (route.asks || []).map((a) => el('label.h-dato', null, el('span', null, both(a.label) || a.arg), a.options ? el('select.h-sel', { name: a.arg }, a.options.map((o) => el('option', { value: String(o.value ?? o) }, both(o.label ?? o)))) : el('input.h-campo', { name: a.arg, type: a.type === 'number' ? 'number' : 'text', required: Boolean(a.required) })));
    const f = el('form.pide', { onsubmit: (e) => { e.preventDefault(); const args = Object.fromEntries([...new FormData(f)].filter(([, v]) => v !== '')); act(() => convert(on, { route: route.id, to: route.to, args, ...(into ? { into } : {}) })); } }, el('b', null, labelOf(route)), el('span.t2', null, both(route.does)), ...fields, el('div.h-pie', null, el('button.h-btn', { type: 'button', onclick: () => (form ? box.close() : back()) }, form ? t('cancel') : t('back')), el('button.h-btn.h-btn-1', { type: 'submit' }, t('answer'))));
    input.hidden = true; listing.replaceWith(f); asking = f; f.querySelector('.h-campo,.h-sel')?.focus();
  };
  const nameOf = (f) => { const [a, b] = f.split('/'); return b ? b.toUpperCase() : typeName(a); };
  const foundRow = (x, detail, updated) => ({ id: 'thing:' + x.uri, uri: x.uri, group: t('found'), title: x.title || x.uri, detail: [appName(x.app), String(detail || '').replace(/\s+/g, ' ')].filter(Boolean).join(', '), after: updated ? when(updated) : '', icon: x.type || x.kind, always: true, weight: 0, run: () => openThing(x), alt: { run: () => preview(x) }, thing: x });
  /** What has to be asked for: the page's providers, the family's things and, a little later, everything else it holds. */
  function later() {
    controller?.abort(); const mine = new AbortController(); controller = mine; const text = input.value.trim(); let open = 1;
    const settle = () => { open -= 1; if (!open && controller === mine) { controller = null; render(); } };
    const load = (promise, put) => { open += 1; Promise.resolve(promise).then((v) => { if (controller === mine) { put(v); render(); } }).catch(() => {}).finally(settle); };
    for (const [id, source] of providers) load((async () => source(text, on, mine.signal))(), (v) => fromProviders.set(id, (v || []).map((r, i) => ({ weight: 4, id: `${id}:${i}`, ...r }))));
    if (text.length >= 2) {
      load(ask(`/api/things?limit=8&q=${q(text)}`, { signal: mine.signal }), (d) => { const list = (d.things || []).map((x) => foundRow(asThing(x), x.summary, x.updated)); found = [...list, ...found.filter((r) => r.deep && !list.some((x) => x.uri === r.uri))]; });
      load(new Promise((resolve) => { setTimeout(resolve, 220); }).then(() => (mine.signal.aborted ? { groups: [] } : ask('/api/search', { method: 'POST', body: { q: text, limit: 6 }, signal: mine.signal }))), (d) => {
        const seen = new Set(found.map((r) => r.uri)); const hits = (d.groups || []).flatMap((x) => (x.hits || x.results || []).slice(0, 5)).filter((h) => h.uri && parse(h.uri) && !seen.has(h.uri) && seen.add(h.uri));
        found = [...found, ...hits.slice(0, 12).map((h) => ({ ...foundRow(asThing({ uri: h.uri, title: h.title }), h.snippet), deep: true }))];
      });
    } else found = [];
    settle();
  }
  input.addEventListener('input', () => { moved = false; found = found.filter(() => false); render(); clearTimeout(timer); timer = setTimeout(later, 150); });
  box.key = (e) => {
    const key = e.key.toLowerCase(); if ((e.ctrlKey || e.metaKey) && key === 'k') { e.preventDefault(); box.close(); return; } if (asking || e.isComposing) return;
    if (key === 'arrowdown' || key === 'arrowup') { e.preventDefault(); moved = true; if (rows.length) active = (active + (key === 'arrowdown' ? 1 : -1) + rows.length) % rows.length; marker(); }
    else if (key === 'tab') { e.preventDefault(); const starts = rows.map((r, i) => (i === 0 || groupOf(rows[i - 1]) !== groupOf(r) ? i : -1)).filter((i) => i >= 0); if (!starts.length) return; const now = starts.filter((i) => i <= active).length - 1; active = starts[(now + (e.shiftKey ? -1 : 1) + starts.length) % starts.length]; moved = true; marker(); }
    else if (key === 'enter') { e.preventDefault(); pick(active, e.shiftKey); }
    else if (key === ' ' && e.altKey && rows[active]?.thing) { e.preventDefault(); preview(rows[active].thing); }
    else if (key === 'backspace' && !input.value && on.length) drop();
    else if (e.target !== input && key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) input.focus();
  };
  box.escape = () => { if (asking && !form) { back(); return true; } return false; };
  panel.append(head, input, listing); header(); render(); input.focus(); input.select();
  pal = { close: box.close, input };
  if (form) { showForm(form); return pal; }
  loadNames().then((list) => { apps = list; if (pal) { header(); render(); } });
  const one = lead();
  if (one && one.uri) {
    routesOf(one.uri).then((r) => { routes = r; render(); }, () => {});
    if (on.length === 1) thingOf(one.uri).then((x) => { formats = x.formats || []; one.title = one.title || x.title; one.type = one.type || x.type; header(); render(); }, () => {});
  } else if (one) ask('/api/materials/routes?from=' + q(one.type || (one.url ? 'link/url' : 'text/plain'))).then((d) => { routes = d.routes || []; render(); }, () => {});
  later();
  return pal;
}
async function saveAs(thing, type) { await ready; const a = el('a', { href: `${info.hub}/api/things/material?raw=1&uri=${q(thing.uri)}&type=${q(type)}`, download: '' }); layer().append(a); a.click(); a.remove(); }

// ------------------------------------------------------------------------------------------------------------ the tray

let held = []; let trayBox = null; let trayOpen = false; let dragging = null; let trayFailed = false; let glow = 0;
const trayPost = (what, body = {}) => ask('/api/tray/' + what, { method: 'POST', body }).then((d) => { setTray(d.items || []); return d; });
export const tray = {
  items: () => held.map((x) => ({ ...x })),
  async refresh() { try { const d = await ask('/api/tray'); trayFailed = false; setTray(d.items || []); } catch { trayFailed = true; } return tray.items(); },
  async add(things) {
    const list = (Array.isArray(things) ? things : [things]).map(asThing).filter((x) => x && !(x.tray && !x.uri));
    if (list.length) try { await trayPost('add', { items: list.map(({ uri, title, type, text, url, path }) => ({ uri, title, type, text, url, path })) }); flash(); } catch (error) { complain(error); }
    return tray.items();
  },
  async addFiles(files) {
    for (const file of files) try { const data = await new Promise((resolve, reject) => { const r = new FileReader(); r.onload = () => resolve(String(r.result).split(',')[1] || ''); r.onerror = () => reject(r.error); r.readAsDataURL(file); }); await trayPost('file', { name: file.name, type: file.type, data }); } catch (error) { complain(error); }
    flash(); return tray.items();
  },
  remove: (id) => trayPost('remove', { id }).catch(complain),
  async clear() { const n = held.length; try { await trayPost('clear'); toast(`${t('tray')}: ${t('things', n)}`, { iconName: 'trash', actions: [{ title: t('undo'), run: () => trayPost('undo').catch(complain) }] }); } catch (error) { complain(error); } },
  open() { trayOpen = true; drawTray(); }, close() { trayOpen = false; drawTray(); },
};
let channel = null; try { channel = new BroadcastChannel('hoard-tray'); channel.onmessage = () => tray.refresh(); } catch { /* one window */ }
function setTray(items) { const same = JSON.stringify(items) === JSON.stringify(held); held = items; if (same) return; channel?.postMessage(1); dispatch('hoard-tray', { items: tray.items() }); drawTray(); }
function flash() { trayOpen = true; drawTray(); clearTimeout(glow); glow = setTimeout(() => { if (!trayBox?.matches(':hover,:focus-within') && !dragging) tray.close(); }, 2600); }
const heldThing = (item) => ({ ...(item.uri ? asThing({ uri: item.uri, title: item.title, type: item.type }) : { title: item.title || '', type: item.type || '', app: '', text: item.text, url: item.url, path: item.path }), tray: item.id, ...(item.preview ? { preview: prefixed(item.preview) } : {}) });
function drawTray() {
  const wanted = !isOff('tray') && !isOff('trayUI') && (held.length > 0 || dragging);
  if (!wanted) { trayBox?.remove(); trayBox = null; toasts?.style.removeProperty('--sube'); return; }
  layer(); if (!trayBox) { trayBox = el('div.bandeja.h-suelto', { role: 'region', 'aria-label': t('tray') }); raiz.append(trayBox); wireTray(trayBox); }
  const open = trayOpen || Boolean(dragging); trayBox.classList.toggle('abierta', open); toasts.style.setProperty('--sube', open ? '92px' : '26px');
  if (!open) { trayBox.replaceChildren(el('button.asa', { type: 'button', 'aria-expanded': 'false', onclick: () => tray.open() }, icon('tray'), t('tray'), el('span.t3', null, String(held.length)))); return; }
  const had = new Map([...trayBox.querySelectorAll('.pz')].map((n) => [n.dataset.id, n])); const pieces = held.map((item) => had.get(item.id) || piece(item));
  trayBox.replaceChildren(el('div.cosas', null, pieces.length ? pieces : el('div.suelta', null, icon('tray'), t('drop'))), el('div.lado', null, el('button.h-btn.h-btn-0.h-btn-i.h-btn-s', { type: 'button', title: t('fold'), 'aria-label': t('fold'), onclick: () => tray.close() }, icon('down')), held.length ? el('button.h-btn.h-btn-0.h-btn-i.h-btn-s', { type: 'button', title: t('clear'), 'aria-label': t('clear'), onclick: () => tray.clear() }, icon('trash')) : null));
}
function piece(item) {
  const thing = heldThing(item); const mini = el('hoard-preview', { small: true, fill: true, style: 'display:block;width:100%;height:100%' });
  if (thing.preview) mini.data = thing.preview; else mini.setAttribute('uri', thing.uri || '');
  const at = (id) => trayBox?.querySelector(`[data-id="${CSS.escape(id)}"]`) || null;
  const view = () => preview(thing, { from: node, step: (() => { let i = held.findIndex((x) => x.id === item.id); return (dir) => { const next = held[i + dir]; if (!next) return null; i += dir; return { ...heldThing(next), from: at(next.id) }; }; })() });
  const node = el('div.pz', { tabindex: '0', role: 'button', 'data-id': item.id, title: item.title || '', draggable: 'true', ondblclick: () => openThing(thing), onclick: (e) => { if (e.target.closest('.qt')) return; if (coarse()) view(); else node.focus(); },
    oncontextmenu: (e) => { e.preventDefault(); palette({ things: [thing] }); },
    onkeydown: (e) => {
      const key = e.key.toLowerCase(); if (e.target.closest('.qt')) return; let took = true;
      if (key === ' ') view(); else if (key === 'delete' || key === 'backspace') tray.remove(item.id); else if (key === 'enter') openThing(thing); else if ((e.ctrlKey || e.metaKey) && key === 'k') palette({ things: [thing] });
      else if (key === 'arrowright' || key === 'arrowleft') (key === 'arrowright' ? node.nextElementSibling : node.previousElementSibling)?.focus(); else if (key === 'escape') tray.close(); else took = false;
      if (took) { e.preventDefault(); e.stopPropagation(); }
    } }, el('div.mm', null, mini), el('div.nm', null, thing.app ? mark(thing.app) : null, el('span.corta', null, item.title || typeName(item.type))), el('button.qt', { type: 'button', 'aria-label': t('remove'), title: t('remove'), onclick: () => tray.remove(item.id) }, icon('x')));
  node.addEventListener('dragstart', (e) => { e.stopPropagation(); startDrag(e, [thing]); });
  return node;
}
function wireTray(node) {
  const takes = (e) => !dragging?.tray && [...(e.dataTransfer?.types || [])].some((x) => x === DRAG_TYPE || x === 'Files' || x === 'text/plain' || x === 'text/uri-list');
  node.addEventListener('dragover', (e) => { if (!takes(e)) return; e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'copy'; node.classList.add('recibe'); over = null; light(null); hint(null); });
  node.addEventListener('dragleave', () => node.classList.remove('recibe'));
  node.addEventListener('drop', (e) => {
    if (!takes(e)) return; e.preventDefault(); e.stopPropagation(); node.classList.remove('recibe'); const things = dragging?.things || dragData(e); const files = [...(e.dataTransfer.files || [])]; const words = e.dataTransfer.getData('text/plain'); const web = e.dataTransfer.getData('text/uri-list').split('\n').find((x) => /^https?:/i.test(x)); endDrag();
    if (things.length) tray.add(things); else if (files.length) tray.addFiles(files); else if (web) tray.add([{ url: web.trim(), title: words && words !== web ? words.slice(0, 120) : hostOf(web), type: 'link/url' }]); else if (words.trim()) tray.add([{ text: words, title: words.trim().slice(0, 60), type: 'text/plain' }]);
  });
}

// ------------------------------------------------------------------------------------------------------------ drag and drop

/** The things a drop brings: [{uri, title, type}]. */
export function dragData(event) {
  const data = event.dataTransfer; if (!data) return [];
  try { const list = JSON.parse(data.getData(DRAG_TYPE) || '[]'); if (Array.isArray(list) && list.length) return list.map(asThing).filter(Boolean); } catch { /* not ours */ }
  return String(data.getData('text/uri-list') || '').split('\n').map((x) => asThing(x.trim())).filter((x) => x && x.uri);
}
function startDrag(e, things) {
  const list = things.map(({ uri, title, type, text, url, path }) => ({ uri, title, type, text, url, path }));
  e.dataTransfer.effectAllowed = 'copyLink'; e.dataTransfer.setData(DRAG_TYPE, JSON.stringify(list)); const links = list.map((x) => x.uri || x.url).filter(Boolean).join('\n'); if (links) e.dataTransfer.setData('text/uri-list', links);
  e.dataTransfer.setData('text/plain', list.map((x) => x.text || x.title || x.uri || x.url).join('\n'));
  layer(); const ghost = el('div.fantasma', null, icon(things[0].type || things[0].kind), el('span.corta', null, things.length > 1 ? t('things', things.length) : things[0].title || typeName(things[0].type))); raiz.append(ghost); e.dataTransfer.setDragImage(ghost, 14, 16);
  setTimeout(() => { ghost.remove(); if (dragging) drawTray(); }, 0); dragging = { things, tray: Boolean(things[0].tray) };
}
let hinted = null; let frameEl = null; let lit = null; let over = null; let outside = 0;
function hint(text, whole = false) {
  if (!text) { hinted?.remove(); hinted = null; frameEl?.remove(); frameEl = null; return; }
  layer(); if (!hinted) { hinted = el('div.pista.h-suelto'); raiz.append(hinted); } if (hinted.textContent !== text) hinted.textContent = text;
  if (whole && !frameEl) { frameEl = el('div.marco'); raiz.append(frameEl); } if (!whole) { frameEl?.remove(); frameEl = null; }
}
let litBefore = '';
function light(node) { if (lit === node) return; if (lit) { lit.style.outline = litBefore; lit.classList.remove('h-suelta'); } lit = node; if (node) { litBefore = node.style.outline; node.style.outline = '2px solid var(--hoard-acento, #ecb84f)'; node.classList.add('h-suelta'); } }
function endDrag() { dragging = null; over = null; outside = 0; hint(null); light(null); drawTray(); }
/** What a drop here means: a thing that takes it, a place of the app, or the app itself. */
function targetOf(node) {
  if (node.closest('[data-hoard-own-drop]')) return { own: true };
  const zone = node.closest('[data-hoard-drop]'); if (zone) { const uri = parse(zone.dataset.hoardDrop) ? zone.dataset.hoardDrop : null; return { node: zone, uri, to: uri ? null : zone.dataset.hoardDrop || info.app }; }
  const thing = node.closest(THING); if (thing && parse(thing.dataset.hoardThing)) return { node: thing, uri: thing.dataset.hoardThing, row: true };
  return { node: null, to: info.app };
}
const routesFor = (thing, target) => { const where = target.uri ? '&into=' + q(target.uri) : '&to=' + q(target.to); return thing.uri ? routesOf(thing.uri, where) : ask(`/api/materials/routes?from=${q(thing.type || (thing.url ? 'link/url' : 'text/plain'))}${where}`).then((d) => d.routes || []); };
const mineAlready = (thing, target) => (target.uri ? thing.uri === target.uri : thing.app === info.app && !(target.to && target.to !== info.app));
const oursOnly = (e) => [...(e.dataTransfer?.types || [])].includes(DRAG_TYPE) && !isOff('drag') && e.target !== host && info.app !== 'hub';
function onDragOver(e) {
  if (!oursOnly(e)) return; let target = targetOf(e.target instanceof Element ? e.target : root); if (target.own) { light(null); hint(null); over = null; return; }
  const thing = dragging?.things[0]; if (thing && mineAlready(thing, target)) { light(null); hint(null); over = null; return; }
  const key = target.uri || target.to; if (over?.key === key) { if (over.none) return; e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'copy'; return; }
  e.preventDefault(); e.stopPropagation(); e.dataTransfer.dropEffect = 'copy'; const now = { key, target }; over = now; light(target.node); const name = target.uri ? titleIn(target.node) : appName(info.app); hint(t('dropHere', name), !target.node); if (!thing) return;
  const settle = (routes, where) => { if (over !== now) return true; if (!routes.length) return false; now.target = where; light(where.node); hint(routes.length === 1 ? both(routes[0].does) || t('dropHere', name) : t('dropHere', where.uri ? name : appName(info.app)), !where.node); return true; };
  routesFor(thing, target).then(async (routes) => { if (settle(routes, target)) return; const whole = { node: null, to: info.app }; if (target.row && !mineAlready(thing, whole) && settle(await routesFor(thing, whole), whole)) return; if (over === now) { now.none = true; light(null); hint(thing.app === info.app ? null : t('noRoute', name)); } }, () => {});
}
async function onDrop(e) {
  if (!oursOnly(e)) return; let target = targetOf(e.target instanceof Element ? e.target : root); if (target.own) { endDrag(); return; } if (over) target = over.target;
  e.preventDefault(); e.stopPropagation(); const [x, y] = [e.clientX, e.clientY]; const things = dragging?.things || dragData(e); endDrag(); if (!things.length) return;
  try {
    if (typeof g.onDrop === 'function' && (await g.onDrop(things, target)) === true) return;
    if (things.every((thing) => mineAlready(thing, target))) return;
    let routes = await routesFor(things[0], target); if (!routes.length && target.row && things[0].app !== info.app) { target = { to: info.app }; routes = await routesFor(things[0], target); }
    if (!routes.length) { toast(t('noRoute', appName(info.app)), { ms: 6000, actions: [{ title: t('convert'), run: () => palette({ things }) }] }); return; }
    if (routes.length === 1) take(routes[0], things, target.uri); else choose(routes, (r) => take(r, things, target.uri), x, y);
  } catch (error) { complain(error); }
}
function choose(routes, send, x, y) {
  const box = windowed('h-menu', t('choose')); const { panel } = box; const list = routes.slice(0, 9); panel.style.cssText = `left:${Math.max(8, Math.min(x, innerWidth - 330))}px;top:${Math.max(8, Math.min(y, innerHeight - 24 - list.length * 30))}px;width:max-content;max-width:min(420px,calc(100vw - 16px))`; box.veil.style.background = 'none';
  panel.append(...list.map((r) => el('button.h-fila', { type: 'button', onclick: () => { box.close(); send(r); } }, icon(r.to), el('span.h-crece', null, both(r.does) || labelOf(r)), el('small', null, timeOf(r))))); panel.firstChild?.focus();
  box.key = (e) => { if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return; e.preventDefault(); const all = [...panel.children]; const i = all.indexOf(box.dialog.getRootNode().activeElement); all[(i + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length].focus(); };
}

// ------------------------------------------------------------------------------------------------------------ keys, pointer and touch

const TYPING = 'input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=range]),textarea,select,[contenteditable=""],[contenteditable=true],[contenteditable=plaintext-only],[role=textbox],[role=combobox]';
const HOLDS_SPACE = `${TYPING},input,button,summary,video,audio,canvas[tabindex],iframe,[role=button],[role=checkbox],[role=switch],[role=slider],[role=radio],[role=menuitem],[role=tab],.cm-editor,.monaco-editor,.ProseMirror,[data-hoard-own-keys]`;
const isK = (e) => (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key?.toLowerCase() === 'k';
let swallow = false; let passing = false; let hasOwn = false;
window.addEventListener('keydown', (e) => {
  if (e.isComposing || e.target === host) return; const node = e.composedPath()[0]; const at = node instanceof Element ? node : doc.body;
  if (isK(e)) { if (passing) return; if (e.defaultPrevented) { hasOwn = true; return; } if (isOff('palette')) return; e.preventDefault(); palette(); return; }
  if (e.key !== ' ' || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || e.repeat || e.defaultPrevented || isOff('space') || doc.querySelector('dialog:modal')) return;
  const itself = at.matches(THING); if (itself ? at.matches(TYPING) : at.closest(HOLDS_SPACE)) return;
  const list = selected(); if (!list.length || (list[0].page && !parse(doc.querySelector('meta[name="hoard-thing"]')?.content) && at !== doc.body && at !== root && !itself && doc.documentElement.scrollHeight > innerHeight + 40)) return;
  e.preventDefault(); swallow = true; preview(list[0], { from: list[0].el, list: list.length > 1 ? list : [] });
});
window.addEventListener('keyup', (e) => { if (e.key === ' ' && swallow) { swallow = false; e.preventDefault(); } }, true);
// With something selected our palette answers Ctrl K before the page's own, and the page's own is one row inside it;
// with nothing selected the page keeps its shortcut. An app that hands over its rows (actions, provide) sets
// hoardGestures.ctrlK = true and has one palette for everything.
window.addEventListener('keydown', (e) => {
  if (passing || e.isComposing || !isK(e) || isOff('palette') || e.target === host || doc.querySelector('dialog:modal')) return;
  const node = e.composedPath()[0]; if (node instanceof Element && node.closest('.cm-editor,.monaco-editor,.ProseMirror,[data-hoard-own-keys]') && !g.ctrlK) return;
  if (!g.ctrlK && !selected().length) return; e.preventDefault(); e.stopImmediatePropagation(); palette();
}, true);
provide('page-palette', () => (g.ctrlK || !(hasOwn || g.ownPalette) ? [] : [{ id: 'own', group: pageName(), title: t('own', pageName()), icon: 'search', keywords: 'buscar comandos search commands', weight: 6, run: () => {
  if (typeof g.ownPalette === 'function') { g.ownPalette(); return; } passing = true;
  try { (doc.activeElement || doc.body).dispatchEvent(new KeyboardEvent('keydown', { key: 'k', code: 'KeyK', ctrlKey: true, bubbles: true, cancelable: true, composed: true })); } finally { passing = false; }
} }]));

doc.addEventListener('pointerdown', (e) => {
  if (!(e.target instanceof Element) || e.target === host) return; const node = e.target.closest(THING); if (node) pressed = node; else if (!e.target.closest('button,a,input,select,textarea,[role=button]')) pressed = null;
  if (!node || isOff('drag') || e.pointerType === 'touch' || node.dataset.hoardDrag === 'off' || node.draggable || !parse(node.dataset.hoardThing)) return;
  const inner = e.target.closest('[draggable=true],input,textarea,select,[contenteditable=true],canvas,video,audio,[role=slider],[data-hoard-drag=off]'); if (inner && inner !== node) return;
  node.draggable = true; const undo = () => { node.removeAttribute('draggable'); removeEventListener('pointerup', undo, true); removeEventListener('dragend', undo, true); }; addEventListener('pointerup', undo, true); addEventListener('dragend', undo, true);
}, true);
doc.addEventListener('pointerover', (e) => { if (e.pointerType !== 'touch') hovered = e.target instanceof Element ? e.target.closest(THING) : null; }, { passive: true });
// The edge of a key lights up where the pointer is.
doc.addEventListener('pointermove', (e) => { const b = e.composedPath()[0]; const key = b instanceof Element && b.closest('.h-btn'); if (key) key.style.setProperty('--x', e.clientX - key.getBoundingClientRect().x + 'px'); }, { passive: true });
doc.addEventListener('dragstart', (e) => {
  if (isOff('drag') || !(e.target instanceof Element) || e.target === host || (e.dataTransfer && [...e.dataTransfer.types].includes(DRAG_TYPE))) return;
  const node = e.target.closest(THING); const thing = node && e.target === node && asThing(node); if (!thing) return; const all = selected();
  startDrag(e, all.length > 1 && all.some((x) => x.uri === thing.uri) ? all : [thing]);
});
doc.addEventListener('dragenter', (e) => { outside += 1; if (outside === 1 && !dragging && !isOff('drag') && [...(e.dataTransfer?.types || [])].includes(DRAG_TYPE)) { dragging = { things: null, foreign: true }; drawTray(); tray.refresh(); } });
doc.addEventListener('dragleave', (e) => { outside = Math.max(0, outside - 1); if (outside && e.relatedTarget) return; outside = 0; over = null; light(null); hint(null); if (dragging?.foreign) { dragging = null; drawTray(); } });
doc.addEventListener('dragover', onDragOver, true); doc.addEventListener('drop', (e) => { onDrop(e); }, true); doc.addEventListener('dragend', endDrag, true);

// A long press on touch: the same look, with what can be done below it.
let press = 0; let origin = null; let long = false;
const letGo = () => { clearTimeout(press); press = 0; };
doc.addEventListener('touchstart', (e) => {
  letGo(); long = false; if (isOff('touch') || e.touches.length !== 1 || !(e.target instanceof Element) || e.target === host) return; const node = e.target.closest(THING); if (!node || e.target.closest(TYPING + ',video,audio,canvas')) return;
  origin = [e.touches[0].clientX, e.touches[0].clientY]; press = setTimeout(() => { press = 0; long = true; pressed = node; navigator.vibrate?.(8); preview(node, { from: node }); }, 460);
}, { passive: true });
doc.addEventListener('touchmove', (e) => { if (press && Math.hypot(e.touches[0].clientX - origin[0], e.touches[0].clientY - origin[1]) > 9) letGo(); }, { passive: true });
doc.addEventListener('touchend', (e) => { letGo(); if (long) { e.preventDefault(); long = false; } }, { passive: false }); doc.addEventListener('touchcancel', letGo, { passive: true });
doc.addEventListener('contextmenu', (e) => { if (long || press) e.preventDefault(); }, true);

// ------------------------------------------------------------------------------------------------------------ start

const api = { version: VERSION, preview, palette, tray, convert, ask: askFaustus, tonight, provide, toast, paint, ratio, selected, openThing, dragData, previewOf, ready, info: () => ({ ...info }), close: () => [...windows].reverse().forEach((w) => w.close()) };
for (const [key, value] of Object.entries(api)) if (!(key in g)) g[key] = value;
export default g;
async function start() {
  await Promise.all([ready, styled]); if (g.off === true || root.dataset.hoardGestures === 'off') return;
  layer(); dispatch('hoard-gestures', { version: VERSION });
  for (const job of running()) if (Date.now() - job.at < 6 * 36e5) follow(job.id, job.title); else store.set('jobs', running().filter((x) => x.id !== job.id));
  if (isOff('tray')) return; tray.refresh();
  addEventListener('focus', () => tray.refresh()); doc.addEventListener('visibilitychange', () => { if (!doc.hidden) tray.refresh(); });
  setInterval(() => { if (!doc.hidden && !trayFailed) tray.refresh(); }, 30000);
}
if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', start, { once: true }); else start();
