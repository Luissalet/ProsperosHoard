// gestures.js — three gestures, the same in every app of the family (docs/commons/gestures.md).
// Plain browser JavaScript, no dependencies and no build. install_spa / installSpa put it in every page they serve
// (hoard_link/fam_gestures.py, js/hoard-commons/fam-gestures.js); the Hub serves it too. hoard_link/ui/gestures.js is
// canonical; js/hoard-commons/gestures.js is its copy (scripts/sync_vendored.py).
//
//   Space    a large look at what is selected, with arrows to the next thing. Escape or Space closes it.
//   Ctrl K   do something with what is selected: turn it into something else, the app's own actions, ask Faustus, have
//            it done tonight, go to another app, find anything in the family.
//   Back     what was opened from somewhere else says where from, and Alt+Shift+V (or one press) goes back to that window,
//            with the row, the scroll and the filters as they were.
//   Tray     the bottom edge: things left there are the same in every window, because the Hub keeps them. Drag to it,
//            from it, and onto anything that can take what you drag.
//
// The least an app does: data-hoard-thing="hoard://kafka/document/41" on each row or card. More, all optional, on
// window.hoardGestures (an object set before or after this file loads):
//
//   selection: () => ['hoard://…']            what is selected, when the page marks it some other way
//   actions: [{ id, title: {es, en}, keywords, icon, keys, when(things), run(things) }]     rows of the app in Ctrl K
//   onDrop: (things, target) => true          the app takes the drop itself
//   place: () => ({title, uri})               where the person is, when the page's title does not say it
//   pathsOf: (files) => ['C:\\…']           where dropped files are on this computer, when the window can tell
//   calm: () => true                          nothing opens by itself now: a detail that is missing waits in its notice
//   off: ['space', 'palette', 'search', 'tray', 'trayUI', 'drag', 'touch', 'back', 'model']   or  true  for all of them
//
// and it gives back: preview(), palette(), tray, convert(), ask(), tonight(), listen(), provide(), shortcut(), toast(), paint(), ratio(), here(), goBack().
// <hoard-preview uri="hoard://…" small></hoard-preview> paints a thing anywhere; .data = {blocks} paints without asking.

const VERSION = '1';
const FAMILY = new URL('.', import.meta.url).pathname;                  // /api/family/
export const DRAG_TYPE = 'application/x-hoard-thing';
const HEADERS = { 'X-Hoard-Request': '1' };
const URI_RE = /^hoard:\/\/([a-z0-9][a-z0-9_-]*)\/([^/?#]+)\/([^?#]+)/i;
const doc = document;
const root = doc.documentElement;
/** How things move (motion.js). Without it everything works the same and nothing travels. */
let M = null;
const moving = import(new URL('motion.js', import.meta.url).href).then((m) => { M = m; g.motion ||= m.default; return m; }).catch(() => null);

// ------------------------------------------------------------------------------------------------------------ words

const TEXT = {
  es: {
    look: 'Vistazo', opening: (n) => (n ? `Abriendo «${n}»` : 'Abriendo'), close: 'Cerrar', previous: 'Anterior', next: 'Siguiente', ask: 'Preguntar a Faustus', open: 'Abrir', openIn: (a) => `Abrir en ${a}`, onlyThere: 'Solo se abre en su ordenador: no está abierto al móvil',
    convert: 'Convertir en', add: 'Añadir a', tray: 'Bandeja', toTray: 'Dejar en la bandeja', tonight: 'Que lo haga esta noche', hear: 'Escuchar luego', heard: (n) => `En la lista para escuchar: ${n}`, tonightQ: (q) => `Esta noche: ${q}`,
    askQ: (q) => `Preguntar a Faustus: ${q}`, copy: 'Copiar la dirección', save: (f) => `Guardar como ${f}`, actions: 'Hacer', goto: 'Ir a', found: 'Encontrado', recent: 'Lo último',
    placeholder: 'Convertir, mover, preguntar…', placeholderAll: 'Buscar o hacer', things: (n) => `${n} cosas`, none: 'Nada con esas palabras', space: 'Espacio', enter: 'Intro',
    what: 'Qué es', app: 'App', changed: 'Cambiada', project: 'Proyecto', from: 'Viene de', within: 'Incrustado en', compare: 'Comparar', compareWith: (x) => `Comparar con ${x}`, changedIn: 'Qué ha cambiado', since: (x) => (/^\d/.test(x) ? `desde el ${x}` : `desde ${x}`), earlier: 'Versiones anteriores', now: 'Ahora', loading: 'Cargando', noPreview: 'Sin vista previa',
    offline: 'El Hub no responde', gone: 'Ya no existe', failed: 'No se pudo', drop: 'Suelta aquí', clear: 'Vaciar', remove: 'Quitar de la bandeja', fold: 'Plegar',
    left: 'En la bandeja', dropHere: (a) => `Soltar en ${a}`, noRoute: (a) => `${a} no puede recibir esto`, choose: 'Qué hago con esto', working: 'En marcha', done: 'Hecho', undo: 'Deshacer',
    copied: 'Dirección copiada', queued: 'Se hará esta noche', notKept: (x) => `No se hará esta noche, porque no se ha podido guardar${x ? ': ' + x : ''}`, confirm: 'Falta un dato', lost: 'No se sabe si se hizo', repeat: 'Repetir', answer: 'Continuar', back: 'Volver', own: (a) => `Comandos de ${a}`, yes: 'Sí', cancel: 'Cancelar',
    seconds: 'segundos', minutes: 'minutos', hours: 'horas', perspective: 'Perspectiva', front: 'Alzado', top: 'Planta', side: 'Perfil', dims: 'Cotas', play: 'Escuchar', pause: 'Pausa',
    talk: 'Hablar: mantén pulsado', rows: (n) => `${n} filas`, pages: (n) => (n === 1 ? '1 página' : `${n} páginas`), of: (a, b) => `${a} de ${b}`, visit: 'Abrir la página', unselect: 'Sin selección',
    backTo: (a) => `Volver a ${a}`, backSearch: (a) => (a ? `Volver a la búsqueda «${a}»` : 'Volver a la búsqueda'), backTitle: (a) => `Volver a «${a}»`, backHide: 'No volver', desk: 'la Mesa',
  },
  en: {
    look: 'Quick look', opening: (n) => (n ? `Opening “${n}”` : 'Opening'), close: 'Close', previous: 'Previous', next: 'Next', ask: 'Ask Faustus', open: 'Open', openIn: (a) => `Open in ${a}`, onlyThere: 'It only opens on its own computer, which is not open to the phone',
    convert: 'Turn into', add: 'Add to', tray: 'Tray', toTray: 'Leave in the tray', tonight: 'Have it done tonight', hear: 'Listen later', heard: (n) => `In the list to listen to: ${n}`, tonightQ: (q) => `Tonight: ${q}`,
    askQ: (q) => `Ask Faustus: ${q}`, copy: 'Copy the address', save: (f) => `Save as ${f}`, actions: 'Do', goto: 'Go to', found: 'Found', recent: 'Latest',
    placeholder: 'Turn into, move, ask…', placeholderAll: 'Search or do', things: (n) => `${n} things`, none: 'Nothing with those words', space: 'Space', enter: 'Enter',
    what: 'What it is', app: 'App', changed: 'Changed', project: 'Project', from: 'Comes from', within: 'Embedded in', compare: 'Compare', compareWith: (x) => `Compare with ${x}`, changedIn: 'What changed', since: (x) => `since ${x}`, earlier: 'Earlier versions', now: 'Now', loading: 'Loading', noPreview: 'No preview',
    offline: 'The Hub is not answering', gone: 'It no longer exists', failed: 'It could not be done', drop: 'Drop here', clear: 'Empty', remove: 'Take out of the tray', fold: 'Fold',
    left: 'In the tray', dropHere: (a) => `Drop in ${a}`, noRoute: (a) => `${a} cannot take this`, choose: 'What to do with this', working: 'Working', done: 'Done', undo: 'Undo',
    copied: 'Address copied', queued: 'It will be done tonight', notKept: (x) => `It will not be done tonight, because it could not be saved${x ? ': ' + x : ''}`, confirm: 'One detail is missing', lost: 'Nobody knows whether it was done', repeat: 'Repeat', answer: 'Continue', back: 'Back', own: (a) => `${a} commands`, yes: 'Yes', cancel: 'Cancel',
    seconds: 'seconds', minutes: 'minutes', hours: 'hours', perspective: 'Perspective', front: 'Front', top: 'Top', side: 'Side', dims: 'Sizes', play: 'Play', pause: 'Pause',
    talk: 'Talk: hold it down', rows: (n) => `${n} rows`, pages: (n) => (n === 1 ? '1 page' : `${n} pages`), of: (a, b) => `${a} of ${b}`, visit: 'Open the page', unselect: 'Nothing selected',
    backTo: (a) => `Back to ${a}`, backSearch: (a) => (a ? `Back to the search “${a}”` : 'Back to the search'), backTitle: (a) => `Back to “${a}”`, backHide: 'Stay here', desk: 'the Desk',
  },
};
const TYPES = {
  text: ['Texto', 'Text'], quote: ['Cita', 'Quote'], document: ['Documento', 'Document'], deck: ['Presentación', 'Presentation'], table: ['Tabla', 'Table'], image: ['Imagen', 'Image'],
  audio: ['Audio', 'Audio'], video: ['Vídeo', 'Video'], voice: ['Voz', 'Voice'], mesh: ['Pieza 3D', '3D model'], print: ['Impresión', 'Print job'], page: ['Página', 'Page'], link: ['Enlace', 'Link'],
  code: ['Código', 'Code'], design: ['Diseño', 'Design'], miniapp: ['Miniapp', 'Mini app'], style: ['Estilo', 'Style'], character: ['Personaje', 'Character'], place: ['Lugar', 'Place'], task: ['Tarea', 'Task'],
  deadline: ['Plazo', 'Deadline'], contact: ['Persona', 'Contact'], expense: ['Gasto', 'Expense'], product: ['Producto', 'Product'], item: ['Objeto', 'Item'], recipe: ['Receta', 'Recipe'],
  game: ['Juego', 'Game'], card: ['Tarjeta', 'Card'], model: ['Modelo', 'Model'], data: ['Datos', 'Data'],
};
// Other words people use for the same thing, in both languages: the palette finds a row by any of them.
const ALSO = {
  text: 'escrito nota parrafo markdown write', document: 'pdf word docx papel informe carta report paper', deck: 'diapositivas powerpoint pptx slides charla', table: 'hoja excel csv datos spreadsheet cifras',
  image: 'foto dibujo ilustracion picture photo render retrato', audio: 'sonido grabacion mp3 leer voz alta escuchar podcast sound read aloud', video: 'pelicula clip mp4 movie animacion', voice: 'hablar locutor narrator',
  mesh: 'modelo figura pieza stl 3d malla escultura imprimir print figure', print: 'imprimir laminar gcode slice impresora printer', page: 'web articulo article', link: 'url web marcador bookmark',
  code: 'programa script', design: 'pantalla interfaz mockup ui', miniapp: 'app aplicacion herramienta contador tool counter', style: 'paleta colores palette', character: 'protagonista hero persona', place: 'mapa map sitio', task: 'tareas pendiente todo hacer',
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
/** What an app says of a thing, as it is read: its parts with commas and its days as days. */
const inWords = (text) => String(text || '').replace(/\s+/g, ' ').trim().split(' · ').map((x) => (/^\d{4}-\d\d-\d\d$/.test(x)
  ? new Date(x + 'T12:00').toLocaleDateString(lang(), { day: 'numeric', month: 'short', ...(x.slice(0, 4) === String(new Date().getFullYear()) ? {} : { year: 'numeric' }) }) : x)).join(', ');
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
  deck: 'M2 3h12v7.5H2zM8 10.5V13M5.5 13.5h5', task: 'M2.5 4.5 3.7 5.7 6 3.3M2.5 11l1.2 1.2L6 9.8M8.5 4.5h5M8.5 11h5', design: 'M2 2.5h5v3.5H2zM9 10h5v3.5H9zM4.5 6v5.8H9M11.5 10V4.2H7', miniapp: 'M2.5 2.5h11v11h-11zM2.5 5.5h11M5 8.5h2.5M5 11h2.5M10 8.5h1.5V11H10z',
  product: 'M2 5l6-3 6 3v6l-6 3-6-3zM2 5l6 3 6-3M8 8v6M5 3.5l6 3', deadline: 'M2.5 3.5h11v10h-11zM2.5 6.5h11M5.5 2v2.5M10.5 2v2.5M8 8.5v2l1.5 1', print: 'M2.5 13.5h11M4 11h8M5 8.5h6M8 2v3.5M6.5 5.5h3L8 7z',
  chart: 'M2.5 2.5v11h11M5.5 11V8M8.5 11V5M11.5 11V6.5', person: 'M8 2.5a2.7 2.7 0 1 0 0 5.4 2.7 2.7 0 0 0 0-5.4M2.8 13.5c.4-2.7 2.4-4.2 5.2-4.2s4.8 1.5 5.2 4.2', place: 'M8 14s4.5-4.2 4.5-7.5a4.5 4.5 0 0 0-9 0C3.5 9.8 8 14 8 14zM8 5v3',
  code: 'M5.5 4.5 2 8l3.5 3.5M10.5 4.5 14 8l-3.5 3.5', note: 'M10.5 2.5l3 3-7.5 7.5H3v-3z', search: 'M7 2.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9M10.3 10.3l3.2 3.2', x: 'M4 4l8 8M12 4l-8 8', next: 'M6 3.5 10.5 8 6 12.5', previous: 'M10 3.5 5.5 8 10 12.5',
  down: 'M3.5 6 8 10.5 12.5 6', play: 'M5 3v10l8-5z', pause: 'M5.5 3v10M10.5 3v10', eye: 'M1.5 8S4 3.8 8 3.8 14.5 8 14.5 8 12 12.2 8 12.2 1.5 8 1.5 8zM8 6.2a1.8 1.8 0 1 0 0 3.6 1.8 1.8 0 0 0 0-3.6', faustus: 'M8 1.8 13.5 13 8 10.4 2.5 13z',
  compare: 'M2.500 3h4.500v10H2.500zM9 3h4.500v10H9M10.500 6.500h1.500M10.500 9.500h1.500',
  moon: 'M12.8 9.6A5.3 5.3 0 0 1 6.4 3.2a5.3 5.3 0 1 0 6.4 6.4z', tray: 'M2.5 9.5h3l1 2h3l1-2h3v4h-11zM8 2.5v5M5.800 5.500 8 7.700l2.200-2.200', copy: 'M5.500 5.500h8v8h-8zM10.500 5.500v-3h-8v8h3', save: 'M8 2.500v7M5 6.700l3 3 3-3M3 13h10', mic: 'M8 2a2 2 0 0 0-2 2v4a2 2 0 0 0 4 0V4a2 2 0 0 0-2-2M3.800 7.500a4.200 4.200 0 0 0 8.400 0M8 11.700V14M5.800 14h4.400', open: 'M9 3h4v4M13 3 7.500 8.500M11 9.500V13H3V5h3.500',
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
const coarse = () => matchMedia('(pointer: coarse)').matches || (innerWidth <= 760 && !root.dataset.outside);      // a small window on the desk is no phone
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
  : r.status === 401 && tries < 4 ? new Promise((next) => { setTimeout(next, 400 * 2 ** tries); }).then(() => asked(tries + 1)) : null), () => null);   // the page may still be getting its session
export const ready = asked()
  .then((data) => {
    // Without an answer (no connection), the last one: where the Hub is does not change from one day to the next.
    try { if (data && typeof data.app === 'string') localStorage.setItem('hoard-gestures.info', JSON.stringify(data)); else data = JSON.parse(localStorage.getItem('hoard-gestures.info')); } catch { /* private mode */ }
    if (data && typeof data.app === 'string') info = { ...info, ...data }; return info;
  }).catch(() => info);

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
    let said = data && data.reason !== 'not_found' && (data.error || data.detail);
    if (said && typeof said === 'object') said = both(said);
    if (typeof said === 'string' && said.split(' / ').length === 2) said = said.split(' / ')[lang() === 'es' ? 0 : 1];      // the family writes some errors in both languages
    throw new Failure(typeof said === 'string' && said ? said : r.status === 404 ? t('gone') : r.status >= 502 || !data || data.reason === 'hub_unavailable' ? t('offline') : t('failed'), r.status, data);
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
export function previewOf(uri, { revision = '', at = '', full = false } = {}) {
  const old = (revision ? '&revision=' + q(revision) : '') + (at ? '&at=' + q(at) : '');      // an earlier version: the app's own, or the one the Hub kept
  const whole = full ? '&full=1' : '';
  return cached('preview ' + uri + old + whole, 20000, async () => {
    await ready;
    const parsed = parse(uri);
    if (parsed && parsed.app === info.app && info.things) {
      try {
        const data = await ask('things/preview?uri=' + q(uri) + old + whole, { base: FAMILY });
        if (!old || data.asked || (revision && String(data.revision || '') === revision)) return data;
      } catch (error) { if (error.status === 404 && !old) throw error; }
    }
    return prefixed(await ask('/api/things/preview?uri=' + q(uri) + old + whole));
  });
}
function prefixed(data) {
  if (!info.hub) return data;
  const fix = (v) => (typeof v === 'string' && v.startsWith('/') && !v.startsWith('//') && !v.startsWith(info.hub + '/') ? info.hub + v : v);
  const walk = (b) => { const out = { ...b }; for (const k of ['src', 'poster', 'image']) if (out[k]) out[k] = typeof out[k] === 'string' ? fix(out[k]) : walk(out[k]); if (Array.isArray(out.images)) out.images = out.images.map(walk); return out; };
  return { ...data, blocks: (data.blocks || []).map(walk) };
}
const thingOf = (uri) => cached('thing ' + uri, 20000, () => ask('/api/things/one?uri=' + q(uri)).then((d) => d.thing || d));
/** What a thing was like before, newest first: what the Hub kept of it (none when it has not changed since it was first seen). */
const earlierOf = (uri) => cached('versions ' + uri, 15000, () => ask('/api/things/versions?uri=' + q(uri)).then((d) => (d.versions || []).filter((v) => !v.now && v.revision)).catch(() => []));
const routesOf = (uri, more = '') => cached('routes ' + uri + more, 30000, () => ask('/api/materials/routes?uri=' + q(uri) + more).then((d) => d.routes || []));
const appsOf = () => cached('apps', 60000, () => ask('/api/apps').then((d) => (d.apps || []).filter((a) => !a.alias_of && a.id !== 'hub')));
const tones = {};
const names = {};
const toneOf = (app) => tones[app] || 'var(--hoard-tinta-3)';
/** "Kafka's Hoard" is called Kafka in a list. */
const shortName = (name) => String(name || '').replace(/(['’]s?)?\s?Hoard$/i, '') || String(name || '');
const appName = (app) => names[app] || (app === info.app && info.name ? shortName(info.name) : '') || String(app || '').replace(/^./, (c) => c.toUpperCase());
const loadNames = () => appsOf().then((apps) => { for (const a of apps) names[a.id] = shortName(a.name); return apps; }).catch(() => []);

// ------------------------------------------------------------------------------------------------------------ the look

const sheet = new CSSStyleSheet();
const own = new CSSStyleSheet();
const worn = new CSSStyleSheet();       // what the page looks like, for our shadow roots
const lent = new CSSStyleSheet();       // the same for the small pieces that live among the page's own (`<hoard-place>`, the player...)

// The windows of the family take the look of the page they come out in: its ground, text, lines, accent, corners and letter, read as they are
// painted. Nothing is asked of the app. A page that says nothing (an empty one, a picture) gets a plain grey.
const RGB = (() => {
  let pen = null;
  return (css) => {
    if (!css || css === 'none') return null;
    const quick = /^rgba?\((\d+(?:\.\d+)?), (\d+(?:\.\d+)?), (\d+(?:\.\d+)?)(?:, ([\d.]+))?\)$/.exec(css);
    if (quick) return [+quick[1], +quick[2], +quick[3], quick[4] === undefined ? 1 : +quick[4]];
    if (!CSS.supports('color', css)) return null;
    pen ||= Object.assign(doc.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
    pen.clearRect(0, 0, 1, 1); pen.fillStyle = css; pen.fillRect(0, 0, 1, 1); const d = pen.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255];
  };
})();
const laid = (top, under) => [0, 1, 2].map((i) => top[i] * top[3] + under[i] * (1 - top[3])).concat(1);
const blend = (a, b, share) => [0, 1, 2].map((i) => a[i] + (b[i] - a[i]) * share).concat(1);
const inkOf = (c, a = 1) => (a < 1 ? `rgba(${c.slice(0, 3).map(Math.round)},${a})` : `rgb(${c.slice(0, 3).map(Math.round)})`);
const lum = (c) => { const [r, g2, b] = c.map((v) => { const s = v / 255; return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; }); return 0.2126 * r + 0.7152 * g2 + 0.0722 * b; };
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((m, n) => n - m); return (x + 0.05) / (y + 0.05); };
const vivid = (c) => Math.max(...c.slice(0, 3)) - Math.min(...c.slice(0, 3));
/** `c`, taken towards `ink` until it reads on `ground`. */
const legible = (c, ground, ink, least = 4.5) => { let out = c; for (let i = 0; i < 10 && contrast(out, ground) < least; i++) out = blend(out, ink, 0.18); return out; };
const most = (list) => { const n = new Map(); let best = null; for (const v of list) { const k = String(v); n.set(k, (n.get(k) || 0) + 1); if (!best || n.get(k) > n.get(String(best))) best = v; } return best; };
const ACCENTS = ['--hoard-accent', '--accent', '--color-accent', '--primary', '--color-primary', '--brand'];

function pageLook() {
  const light = lightNow(); const style = getComputedStyle(doc.body || root); const top = getComputedStyle(root);
  const mine = (n) => n.closest?.('hoard-gestures,[class*=hoard-copilot],hoard-place,hoard-player,hoard-embed,hoard-proposal'); const W = innerWidth; const H = innerHeight;
  const bare = laid(RGB(style.backgroundColor) || [0, 0, 0, 0], laid(RGB(top.backgroundColor) || [0, 0, 0, 0], light ? [250, 250, 250, 1] : [24, 24, 25, 1]));
  const grounds = [];
  for (const [x, y] of [[0.5, 0.12], [0.4, 0.35], [0.7, 0.35], [0.5, 0.6], [0.35, 0.85], [0.75, 0.85], [0.6, 0.97]]) {
    const pile = (doc.elementsFromPoint(W * x, H * y) || []).filter((n) => !mine(n)); const wide = pile.filter((n) => n.offsetWidth > W * 0.5 && n.offsetHeight > H * 0.5);
    const c = wide.map((n) => RGB(getComputedStyle(n).backgroundColor)).find((v) => v && v[3] > 0.9); if (c) grounds.push(c);
  }
  const ground = most(grounds) || bare;
  const nodes = [...(doc.body?.querySelectorAll('button,[role=button],a,input,select,textarea,h1,h2,article,section,li,div,aside,header') || [])];
  const step = Math.max(1, Math.ceil(nodes.length / 700)); const buttons = []; const cards = []; const lines = []; const corners = []; const round = []; const chosen = []; const links = []; const fields = []; const sizes = [];
  for (let i = 0; i < nodes.length; i += nodes[i].matches('button,input,select,textarea') ? 1 : step) {
    const n = nodes[i]; if (mine(n)) continue; const box = n.getBoundingClientRect(); if (box.width < 12 || box.height < 12 || box.bottom < 0 || box.top > H * 2) continue;
    const s = getComputedStyle(n); if (s.visibility !== 'visible' || +s.opacity < 0.5) continue;
    const back = RGB(s.backgroundColor); const edge = parseFloat(s.borderBottomWidth) >= 1 && s.borderBottomStyle === 'solid' ? RGB(s.borderBottomColor) : null; const r = parseFloat(s.borderTopLeftRadius) || 0; const pill = r > box.height / 2 - 1 && r > 12;
    if (edge && edge[3] > 0.05 && vivid(laid(edge, ground)) < 60) lines.push(laid(edge, ground));
    if (n.matches('button,[role=button],a[class*=btn],a[class*=button]')) {
      if (box.height < 60) { if (!pill && (r || back?.[3] || edge)) round.push(Math.min(14, r)); if (s.color) sizes.push(parseFloat(s.fontSize)); }
      if (back && back[3] > 0.6 && n.offsetWidth < W * 0.6) buttons.push([laid(back, ground), RGB(s.color)]);
    } else if (n.matches('input:not([type=checkbox],[type=radio],[type=range],[type=color],[type=file]),select,textarea')) { if (back && back[3] > 0.6) fields.push(laid(back, ground)); if (!pill && (r || edge)) round.push(Math.min(14, r)); }
    else if (n.matches('article,section,li,div,aside') && back && back[3] > 0.9 && r > 0 && !pill && box.width > 140 && box.height > 40) { cards.push(back); corners.push(Math.min(18, r)); }
    if (n.matches('[aria-current]:not([aria-current=false]),[aria-selected=true],.active,.is-active')) { const c = RGB(s.color); if (c) chosen.push(c); }
    if (n.matches('a[href]')) { const c = RGB(s.color); if (c) links.push(c); }
  }
  let ink = RGB(getComputedStyle(doc.querySelector('main,[role=main]') || doc.body || root).color) || (light ? [28, 28, 30, 1] : [236, 236, 238, 1]);
  ink = laid(ink, ground); if (contrast(ink, ground) < 5) ink = lum(ground) > 0.35 ? [28, 28, 30, 1] : [236, 236, 238, 1];
  const calm = cards.filter((c) => vivid(c) < 60 && contrast(c, ground) < 2 && contrast(ink, c) >= 5); const panel = most(calm) || blend(ground, ink, 0.05);
  const line = most(lines.filter((c) => contrast(c, panel) < 6)) || blend(panel, ink, 0.17);
  let accent = null; let onAccent = null; const strong = buttons.filter(([c]) => vivid(c) > 60 || contrast(c, ground) > 6);
  for (const name of ACCENTS) { const said = (top.getPropertyValue(name) || style.getPropertyValue(name)).trim(); const c = said && (RGB(said) || RGB(`rgb(${said})`) || RGB(`hsl(${said})`)); if (c && c[3] > 0.9) { accent = c; break; } }
  if (!accent && strong.length) accent = most(strong.map(([c]) => c));
  accent ||= [...chosen, ...links].find((c) => vivid(c) > 50) || RGB(style.accentColor === 'auto' ? '' : style.accentColor) || ink;
  const like = strong.find(([c, on]) => on && contrast(c, accent) < 1.15 && contrast(on, accent) >= 3); onAccent = like ? like[1] : contrast([255, 255, 255], accent) >= 4 ? [255, 255, 255, 1] : [20, 20, 22, 1];
  const plainKey = most(buttons.map(([c]) => c).filter((c) => vivid(c) < 50 && contrast(c, panel) < 2.2 && contrast(c, panel) > 1.01));
  const corner = round.length ? most(round) : 6; const heading = doc.querySelector('h1,h2'); const sans = style.fontFamily || 'system-ui,sans-serif';
  return { dark: lum(ground) < 0.35, ground, panel, ink, line, accent, onAccent, key: plainKey || blend(panel, ink, 0.07), field: most(fields.filter((c) => contrast(ink, c) >= 4.5)) || blend(panel, ground, 0.6), corner, card: Math.max(corner, Math.min(14, most(corners) ?? corner + 2)),
    sans, serif: heading ? getComputedStyle(heading).fontFamily : sans, size: Math.max(13, Math.min(14.5, most(sizes) || 13)) };
}

let wornAt = 0; let wornAs = '';
/** Take the page's look again (at most once a second, unless `now`). */
function wear(now = false) {
  if (!now && performance.now() - wornAt < 1000) return; wornAt = performance.now();
  let p; try { p = pageLook(); } catch { return; }
  for (const ref of roots) { const node = ref.deref(); if (node) node.dataset.theme = p.dark ? 'dark' : 'light'; }
  const { panel, ink, ground, line, accent, key } = p; const deep = p.dark ? [0, 0, 0, 1] : [255, 255, 255, 1]; const soft = (share) => inkOf(legible(blend(ink, panel, share), panel, ink));
  const bad = RGB(p.dark ? '#ef6a62' : '#c0342b'); const good = RGB(p.dark ? '#5fbf83' : '#2c7a48'); const r = p.corner; const f = p.size;
  const vars = {
    pozo: inkOf(blend(ground, p.dark ? deep : ink, p.dark ? 0.18 : 0.07)), campo: inkOf(p.field), base: inkOf(panel), alza: inkOf(blend(panel, ink, 0.05)), tecla: inkOf(key), 'tecla-alta': inkOf(blend(key, ink, 0.09)), 'tecla-baja': inkOf(blend(key, ink, 0.04)),
    pasar: inkOf(ink, 0.07), elegido: inkOf(ink, 0.12), papel: p.dark ? '#f3f3f4' : '#fff', 'papel-2': p.dark ? '#ececee' : '#fff', 'papel-tinta': '#222224', cristal: inkOf(panel), 'cristal-denso': inkOf(panel), canto: inkOf(panel), velo: 'rgba(0,0,0,.45)',
    fondo: inkOf(ground), panel: inkOf(panel), tinta: inkOf(ink), 'tinta-2': soft(0.2), 'tinta-3': soft(0.34), 'tinta-off': inkOf(blend(ink, panel, 0.6)), filo: 'transparent', 'filo-vivo': 'transparent', 'filo-alto': 'transparent',
    linea: inkOf(line), 'linea-suave': inkOf(blend(line, panel, 0.35)), borde: inkOf(line), acento: inkOf(accent), 'acento-alto': inkOf(blend(accent, ink, 0.14)), 'acento-bajo': inkOf(blend(accent, [0, 0, 0, 1], 0.14)), 'acento-tinta': inkOf(legible(accent, panel, ink)),
    'sobre-acento': inkOf(p.onAccent), 'acento-velo': inkOf(accent, 0.16), luz: '0 0 0 transparent', peligro: inkOf(bad), 'peligro-tinta': inkOf(legible(bad, panel, ink)), 'peligro-velo': inkOf(bad, 0.14), bien: inkOf(legible(good, panel, ink)), quitado: inkOf(legible(bad, panel, ink)),
    r1: `${Math.min(r, 4)}px`, r2: `${r}px`, r3: `${Math.max(r, Math.min(p.card, 10))}px`, r4: `${p.card}px`, s1: 'none', s2: `0 0 0 1px ${inkOf(line)}`, s3: `0 0 0 1px ${inkOf(line)},0 10px 30px rgba(0,0,0,${p.dark ? 0.45 : 0.18})`,
    sans: p.sans, serif: p.serif, font: p.sans, f0: `${f - 1.5}px`, f1: `${f - 0.5}px`, f2: `${f}px`, f3: `${f + 2}px`, f4: `${f + 6}px`,
  };
  const css = Object.entries(vars).map(([name, value]) => `--hoard-${name}:${value}`).join(';'); if (css === wornAs) return; wornAs = css;
  worn.replaceSync(`.raiz{color-scheme:${p.dark ? 'dark' : 'light'};${css}}`); lent.replaceSync(`:where(:root){--hoard-alto:30px;--hoard-fila:32px;--hoard-t1:90ms;--hoard-t2:150ms;--hoard-t3:200ms;--hoard-curva:cubic-bezier(.2,.8,.2,1);${css}}@media (pointer:coarse),(max-width:760px){:where(:root){--hoard-alto:40px;--hoard-fila:44px}}`);
  if (!doc.adoptedStyleSheets.includes(lent)) doc.adoptedStyleSheets = [...doc.adoptedStyleSheets, lent];
}
addEventListener('keydown', (e) => { if (e.key === ' ' || e.key === 'F8' || e.ctrlKey || e.metaKey) wear(); }, true);
addEventListener('pointerdown', () => { if (performance.now() - wornAt > 20000) wear(); }, { capture: true, passive: true });

sheet.replaceSync(`
.raiz{--hoard-1:4px;--hoard-2:8px;--hoard-3:12px;--hoard-4:16px;--hoard-5:20px;--hoard-6:24px;--hoard-8:32px;--hoard-alto:30px;--hoard-fila:32px;--hoard-t1:90ms;--hoard-t2:150ms;--hoard-t3:200ms;--hoard-curva:cubic-bezier(.2,.8,.2,1);--hoard-lumbre:0}
@media (pointer:coarse),(max-width:760px){.raiz{--hoard-alto:40px;--hoard-fila:44px}}
@media (prefers-reduced-motion:reduce){.raiz{--hoard-t1:1ms;--hoard-t2:1ms;--hoard-t3:1ms}}
.h{font:400 var(--hoard-f2)/20px var(--hoard-sans);color:var(--hoard-tinta);font-variant-numeric:tabular-nums}
:where(.h,.h *),:where(.h,.h *)::before,:where(.h,.h *)::after{box-sizing:border-box}
:where(.h,.h *):focus{outline:none}
:where(.h) :focus-visible{outline:2px solid var(--hoard-acento);outline-offset:1px}
:where(.h) :where(button,input,select,textarea,kbd){font:inherit;color:inherit;letter-spacing:inherit;font-variant-numeric:inherit}
.h ::selection{background:var(--hoard-acento);color:var(--hoard-sobre-acento)}
.h-suelto,.h-barra,.h-panel{background:var(--hoard-base)}
.h-suelto{border-radius:var(--hoard-r4);box-shadow:var(--hoard-s3)}
.h-btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;height:var(--hoard-alto);padding:0 11px;border:1px solid var(--hoard-borde);border-radius:var(--hoard-r2);cursor:pointer;white-space:nowrap;font-weight:500;color:var(--hoard-tinta);text-decoration:none;user-select:none;background:var(--hoard-tecla);transition:background-color var(--hoard-t1),color var(--hoard-t1),border-color var(--hoard-t1)}
.h-btn:hover{background:var(--hoard-tecla-alta)}.h-btn:active,.h-btn[data-hundida]{background:var(--hoard-tecla-baja)}
.h-btn[aria-pressed=true]{color:var(--hoard-acento-tinta);border-color:var(--hoard-acento)}
.h-btn[disabled],.h-btn[disabled]:hover{color:var(--hoard-tinta-off);cursor:default;background:none}
.h-btn svg{flex:none}
.h-btn-1,.h-btn-1:active{background:var(--hoard-acento);border-color:transparent;color:var(--hoard-sobre-acento);font-weight:600}.h-btn-1:hover{background:var(--hoard-acento-alto)}
.h-btn-x{color:var(--hoard-peligro-tinta)}.h-btn-x.h-lleno{background:var(--hoard-peligro);border-color:transparent;color:#fff}
.h-btn-0,.h-btn-0[aria-pressed=true]{background:none;border-color:transparent;padding:0 8px;color:var(--hoard-tinta-2)}
.h-btn-0:hover{background:var(--hoard-pasar);color:var(--hoard-tinta)}.h-btn-0:active,.h-btn-0[aria-pressed=true]{background:var(--hoard-elegido)}
.h-btn-i{width:var(--hoard-alto);padding:0}.h-btn-s{height:26px;padding:0 8px;font-size:var(--hoard-f1)}
.h-btn[aria-busy=true]{cursor:progress;pointer-events:none;opacity:.7}
.h-seg{display:inline-flex;height:var(--hoard-alto);border:1px solid var(--hoard-borde);border-radius:var(--hoard-r2);overflow:hidden}
.h-seg>button{border:0;border-left:1px solid var(--hoard-borde);background:none;padding:0 10px;color:var(--hoard-tinta-2);cursor:pointer;font-weight:500}.h-seg>button:first-child{border-left:0}
.h-seg>button:hover{color:var(--hoard-tinta);background:var(--hoard-pasar)}.h-seg>button:is([aria-pressed=true],[aria-selected=true]){color:var(--hoard-acento-tinta);background:var(--hoard-acento-velo)}
.h-campo,.h-sel{height:var(--hoard-alto);width:100%;border:1px solid var(--hoard-borde);border-radius:var(--hoard-r2);padding:0 9px;background:var(--hoard-campo)}
textarea.h-campo{height:auto;padding:6px 9px;resize:vertical;line-height:19px;display:block}
.h-campo:focus,.h-sel:focus{outline:none;border-color:var(--hoard-acento);box-shadow:0 0 0 1px var(--hoard-acento)}
.h-campo::placeholder{color:var(--hoard-tinta-3)}.h-campo[aria-invalid=true]{border-color:var(--hoard-peligro)}
.h-sel{appearance:none;cursor:pointer;padding-right:24px;background:linear-gradient(45deg,transparent 50%,var(--hoard-tinta-2) 50%) calc(100% - 13px) 55%/4px 4px no-repeat,linear-gradient(-45deg,transparent 50%,var(--hoard-tinta-2) 50%) calc(100% - 9px) 55%/4px 4px no-repeat,var(--hoard-campo)}
.h-sel option{background:var(--hoard-alza);color:var(--hoard-tinta)}
.h-dato{display:grid;grid-template-columns:104px 1fr;align-items:center;min-height:var(--hoard-fila);gap:var(--hoard-2)}.h-dato>:first-child{color:var(--hoard-tinta-3)}.h-dato+.h-error{padding-left:112px}.h-error{color:var(--hoard-peligro-tinta);font-size:var(--hoard-f1)}
.h-int{appearance:none;width:30px;height:18px;border-radius:9px;margin:0;flex:none;cursor:pointer;position:relative;background:var(--hoard-tinta-off)}.h-int::after{content:"";position:absolute;top:2px;left:2px;width:14px;height:14px;border-radius:50%;background:#fff;transition:transform var(--hoard-t2)}.h-int:checked{background:var(--hoard-acento)}.h-int:checked::after{transform:translateX(12px)}
.h-cas{appearance:auto;accent-color:var(--hoard-acento);width:15px;height:15px;margin:0;flex:none;cursor:pointer}.h-des{height:16px;margin:0;accent-color:var(--hoard-acento);cursor:pointer}
.h-tabs{display:flex;gap:2px;height:34px;padding:0 var(--hoard-2);border-bottom:1px solid var(--hoard-linea);flex:none}.h-tabs>button{border:0;border-bottom:2px solid transparent;background:none;padding:0 9px;cursor:pointer;color:var(--hoard-tinta-2);font-weight:500}.h-tabs>button:hover{color:var(--hoard-tinta)}.h-tabs>button[aria-selected=true]{color:var(--hoard-tinta);border-bottom-color:var(--hoard-acento)}
.h-fila{display:flex;align-items:center;gap:var(--hoard-2);width:100%;height:var(--hoard-fila);padding:0 var(--hoard-2);border:0;border-radius:var(--hoard-r2);background:none;text-align:left;cursor:pointer;color:var(--hoard-tinta-2)}
.h-fila:hover{background:var(--hoard-pasar);color:var(--hoard-tinta)}.h-fila:is([aria-selected=true],[aria-current=true],[aria-pressed=true]){background:var(--hoard-elegido);color:var(--hoard-tinta)}
.h-fila>.h-crece{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.h-fila>small,.h-sub{font-size:var(--hoard-f0);color:var(--hoard-tinta-3)}
.h-canal{display:inline-block;width:3px;height:11px;border-radius:1px;background:var(--hoard-tono,var(--hoard-tinta-3));flex:none}
.h-tabla{font:inherit;color:inherit;width:100%;border-collapse:separate;border-spacing:0}
.h-tabla th{position:sticky;top:0;z-index:1;height:30px;padding:0 10px;text-align:left;font-weight:500;font-size:var(--hoard-f1);color:var(--hoard-tinta-3);background:var(--hoard-alza);border-bottom:1px solid var(--hoard-linea);white-space:nowrap}
.h-tabla td{height:var(--hoard-fila);padding:0 10px;border-bottom:1px solid var(--hoard-linea-suave);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.h-tabla tbody tr:hover{background:var(--hoard-pasar)}.h-tabla tbody tr[aria-selected=true]{background:var(--hoard-elegido)}
.h-ins{display:inline-flex;align-items:center;height:18px;padding:0 6px;border-radius:var(--hoard-r1);font-size:var(--hoard-f0);line-height:1;font-weight:500;color:var(--hoard-tinta-2);background:var(--hoard-pasar)}.h-ins-on{color:var(--hoard-acento-tinta);background:var(--hoard-acento-velo)}.h-ins-x{color:var(--hoard-peligro-tinta);background:var(--hoard-peligro-velo)}.h-ins-ok{color:var(--hoard-bien)}
.h-tecl{display:inline-flex;align-items:center;justify-content:center;min-width:18px;height:18px;padding:0 5px;border:1px solid var(--hoard-linea);border-radius:var(--hoard-r1);font-size:var(--hoard-f0);line-height:1;color:var(--hoard-tinta-2)}.h-btn-1 .h-tecl{color:inherit;border-color:currentColor}
.h-prog{--v:0;height:5px;border-radius:3px;background:linear-gradient(var(--hoard-acento-velo),var(--hoard-acento-velo)) 0/calc(var(--hasta,0)*100%) 100% no-repeat var(--hoard-pozo);position:relative;overflow:hidden}.h-prog::before{content:"";position:absolute;inset:0;background:var(--hoard-acento);transform-origin:0 50%;transform:scaleX(var(--v));transition:transform var(--hoard-t3) linear}.h-prog.h-neutro::before{background:var(--hoard-tinta-3)}
.h-aviso{display:flex;align-items:center;gap:var(--hoard-2);min-height:38px;padding:4px 12px}.h-aviso>.h-crece{flex:1;min-width:0}.h-toast{display:flex;align-items:center;gap:var(--hoard-2);min-height:38px;padding:4px 6px 4px 14px;border-radius:var(--hoard-r3)}
.h-menu{position:fixed;z-index:80;min-width:196px;max-height:70vh;overflow:auto;padding:4px;border-radius:var(--hoard-r3)}.h-menu .h-fila{height:30px;color:var(--hoard-tinta)}.h-menu hr{border:0;height:1px;margin:4px 0;background:var(--hoard-linea-suave)}@media (pointer:coarse),(max-width:760px){.h-menu .h-fila{height:42px}}
.h-velo{position:fixed;inset:0;background:var(--hoard-velo)}
.h-dialogo{position:fixed;z-index:61;left:50%;top:50%;transform:translate(-50%,-50%);width:min(440px,calc(100vw - 24px));padding:var(--hoard-4)}.h-dialogo h2{margin:0 0 var(--hoard-3);font-size:var(--hoard-f3);line-height:22px;font-weight:600}.h-dialogo-ancho{width:min(720px,calc(100vw - 24px))}
.h-pie{display:flex;justify-content:flex-end;gap:var(--hoard-2);margin-top:var(--hoard-4)}
.h-vistazo{position:fixed;z-index:61;display:flex;flex-direction:column;overflow:hidden;inset:5vh 0;margin:0 auto;width:min(1240px,calc(100vw - 96px))}
.h-paleta{position:fixed;z-index:71;left:50%;top:13vh;transform:translateX(-50%);width:min(620px,calc(100vw - 16px));max-height:70vh;display:flex;flex-direction:column;overflow:hidden}.h-paleta input{height:46px;border:0;background:none;padding:0 14px;font-size:var(--hoard-f3);width:100%}
.h-vacio{display:flex;flex-direction:column;align-items:flex-start;gap:var(--hoard-2);padding:var(--hoard-6);color:var(--hoard-tinta-2)}.h-vacio b{color:var(--hoard-tinta);font-weight:600}
.h-crece{flex:1;min-width:0}.h-lee{font:400 17px/28px var(--hoard-serif);text-wrap:pretty}
.h-hoja{background:var(--hoard-papel);color:var(--hoard-papel-tinta);border-radius:2px;box-shadow:0 0 0 1px var(--hoard-linea);--hoard-tinta:var(--hoard-papel-tinta);--hoard-tinta-2:#505054;--hoard-tinta-3:#66666b;--hoard-tinta-off:#a2a2a6;--hoard-linea-suave:rgba(0,0,0,.12);--hoard-pasar:rgba(0,0,0,.06);--hoard-elegido:rgba(0,0,0,.1);--hoard-tecla:#fafafa;--hoard-tecla-alta:#fff;--hoard-tecla-baja:#e6e6e8;--hoard-borde:rgba(0,0,0,.24)}
[data-hoard-drop].h-suelta,[data-hoard-thing].h-suelta{background-color:var(--hoard-acento-velo);box-shadow:inset 0 0 0 1px var(--hoard-acento)}
.h-carga{display:inline-flex;align-items:center;gap:8px;color:var(--hoard-tinta-2)}.h-carga::before{content:"";width:12px;height:12px;flex:none;border:2px solid var(--hoard-linea);border-top-color:var(--hoard-acento);border-radius:50%;animation:h-gira .9s linear infinite}@keyframes h-gira{to{rotate:1turn}}
@media (pointer:coarse),(max-width:760px){.h-btn-s{height:40px}.h-tabs{height:44px}.h-vistazo{inset:0;width:100%;border-radius:0}.h-tecl{display:none}.h-dato{min-height:48px}}
@media (prefers-reduced-motion:reduce){.h-carga::before{animation:none}}
`);
export { sheet as look };                                                                                    // for a page that draws with them outside a window of ours
/** Resolved once the page can be read: every window of the family waits for it. */
export const styled = new Promise((ok) => { const go = () => { wear(true); ok(); }; if (doc.body) queueMicrotask(go); else addEventListener('DOMContentLoaded', go, { once: true }); });
addEventListener('load', () => setTimeout(() => wear(true), 600), { once: true }); setTimeout(() => wear(true), 2500);
/** The colour of each app, for its mark beside a thing, out of the family's theme. */
fetch(FAMILY + 'theme.css', { credentials: 'same-origin' }).then((r) => (r.ok ? r.text() : '')).then((css) => { for (const m of css.matchAll(/html\[data-hoard-app="([^"]+)"\]\s*\{[^}]*?--hoard-(?:tono|accent):\s*([^;}]+)/g)) tones[m[1]] ||= m[2].trim(); }).catch(() => {});

own.replaceSync(`
:host{all:initial}
.raiz{display:contents;font:400 var(--hoard-f2,13px)/20px var(--hoard-sans,system-ui);color:var(--hoard-tinta,#ececee)}
[hidden]{display:none!important}
.h-ic{width:16px;height:16px;flex:none;fill:none;stroke:currentColor;stroke-width:1.35;stroke-linecap:round;stroke-linejoin:round}
.t3{color:var(--hoard-tinta-3)}.t2{color:var(--hoard-tinta-2)}.crece{flex:1;min-width:0}.corta{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
dialog.capa{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;margin:0;border:0;padding:0;background:none;color:var(--hoard-tinta);overflow:hidden}
dialog.capa:not([open]):not(:popover-open){display:none}
dialog.capa::backdrop{background:none}
[data-hoard-vuela] [data-hoard-painted]{width:100%;height:100%}
.velo{position:fixed;inset:0;background:var(--hoard-velo)}
dialog.capa>.h-suelto:focus{outline:none}
.cab{display:flex;align-items:center;gap:10px;height:42px;padding:0 7px 0 14px;border-bottom:1px solid var(--hoard-linea);flex:none}
.cab b{font-weight:600}.cab .h-btn{flex:none}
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
.pal-e{position:relative;flex:none}.pal-e input{width:100%;box-sizing:border-box}.pal-e:has(.micro:not([hidden])) input{padding-right:44px}.pal-e .micro{position:absolute;right:8px;top:50%;transform:translateY(-50%);touch-action:none}
.h-paleta input::placeholder{color:var(--hoard-tinta-3)}
.pal-l{overflow:auto;padding:4px 6px 8px;border-top:1px solid var(--hoard-linea);scrollbar-width:thin;scrollbar-color:var(--hoard-tecla-alta) transparent}
.pal-l h4{margin:0;padding:6px 8px 2px;font-size:var(--hoard-f0);line-height:18px;font-weight:500;color:var(--hoard-tinta-3)}
.pal-l .h-fila{height:32px;box-sizing:border-box}.pal-l .h-fila b{font-weight:500;color:var(--hoard-tinta);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;flex:0 1 auto}
.pal-l .h-fila small{white-space:nowrap;flex:none}
.pal-l .h-fila .tras{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1 1 0;min-width:0;color:var(--hoard-tinta-3)}
.pal-l .otra,.pal-l .intro{display:none}.pal-l .h-fila[aria-selected=true]>.otra{display:inline-flex;height:22px;padding:0 7px;font-size:var(--hoard-f0);color:var(--hoard-tinta-2);background:var(--hoard-pasar)}.pal-l .h-fila[aria-selected=true]>.intro{display:inline-flex}.pal-l .otra:hover{color:var(--hoard-tinta)}
.pal-l .h-fila.dos{height:auto;min-height:44px;flex-wrap:wrap;align-content:center;row-gap:1px;padding-top:4px;padding-bottom:5px}
.pal-l .trozo{flex:0 0 100%;box-sizing:border-box;padding-left:23px;font-size:var(--hoard-f1);line-height:17px;color:var(--hoard-tinta-3);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.pal-l .trozo mark{background:none;color:var(--hoard-tinta);font-weight:500}
.pal-l .h-fila[data-peligro] b{color:var(--hoard-peligro-tinta)}
.pal-l .nada{padding:10px 8px;color:var(--hoard-tinta-3)}
.pide{padding:12px 14px 14px;border-top:1px solid var(--hoard-linea);display:flex;flex-direction:column;gap:8px}
.avisos{position:fixed;z-index:85;left:50%;transform:translateX(-50%);bottom:calc(18px + max(0px,var(--hoard-notice-bottom,var(--hoard-tray-bottom,0px))) + var(--sube,0px));display:flex;flex-direction:column;gap:6px;align-items:center;width:max-content;max-width:calc(100vw - 24px)}
.h-toast{max-width:min(640px,calc(100vw - 24px));color:var(--hoard-tinta)}.h-toast .reloj{font-size:var(--hoard-f0);min-width:26px;text-align:right}.h-toast .reloj:empty{display:none}
.h-toast .h-prog{width:96px;flex:none}.h-toast .corta{max-width:380px}.h-toast[role=alert] .corta,.h-toast .entera{white-space:normal;max-width:min(56ch,460px);line-height:1.4;padding:5px 0}.h-toast .entera small{display:block;color:var(--hoard-tinta-2);white-space:pre-wrap;overflow-wrap:anywhere;max-height:9em;overflow:auto}
.avisos.dentro{bottom:3px}.avisos.dentro>.h-toast:not(:last-child){display:none}
.bandeja{position:fixed;z-index:70;left:50%;bottom:var(--hoard-tray-bottom,var(--sobre,0px));transform:translateX(-50%);max-width:calc(100vw - 16px);color:var(--hoard-tinta);display:flex;align-items:stretch;border-radius:9px 9px 0 0;overflow:hidden}
.bandeja .asa{display:flex;align-items:center;gap:7px;height:24px;padding:0 10px;border:0;background:none;color:var(--hoard-tinta-2);font:500 var(--hoard-f0)/1 var(--hoard-sans);cursor:pointer}
.bandeja .asa:hover{color:var(--hoard-tinta)}
.bandeja .asa .h-ic{width:14px;height:14px}
.bandeja .asa.marcha .h-prog{width:44px;flex:none}.bandeja .asa+.asa{border-left:1px solid var(--hoard-linea-suave)}
.bandeja.abierta{height:92px}
.vuelta{position:fixed;z-index:70;left:12px;bottom:var(--hoard-back-bottom,var(--hoard-tray-bottom,0px));max-width:min(400px,calc(50vw - 90px));display:flex;align-items:stretch;height:24px;border-radius:9px 9px 0 0;overflow:hidden;color:var(--hoard-tinta)}
.vuelta button{display:flex;align-items:center;gap:7px;min-width:0;height:100%;padding:0 6px 0 9px;border:0;background:none;color:var(--hoard-tinta-2);font:500 var(--hoard-f0)/1 var(--hoard-sans);cursor:pointer}
.vuelta button:hover{color:var(--hoard-tinta)}.vuelta button:focus-visible{outline:2px solid var(--hoard-acento);outline-offset:-2px;border-radius:inherit}
.vuelta .h-ic{width:14px;height:14px}.vuelta .corta{line-height:18px}.vuelta .t3{white-space:nowrap}
.vuelta button+button{padding:0 8px 0 4px;flex:none;color:var(--hoard-tinta-3)}
.bandeja .cosas{display:flex;align-items:center;gap:8px;padding:8px 8px 8px 10px;overflow-x:auto;scrollbar-width:none;min-width:120px}
.bandeja .lado{display:flex;flex-direction:column;justify-content:center;gap:2px;padding:0 6px;border-left:1px solid var(--hoard-linea-suave)}
.bandeja.recibe{box-shadow:inset 0 0 0 1.5px var(--hoard-acento),var(--hoard-s3)}
.pz{position:relative;width:104px;flex:none;border-radius:4px;cursor:grab}
.pz:focus-visible{outline:2px solid var(--hoard-acento);outline-offset:3px}
.pz .mm{height:52px;border-radius:3px;overflow:hidden;background:var(--hoard-pozo);box-shadow:0 0 0 1px rgba(0,0,0,.35);display:grid;place-items:center;color:var(--hoard-tinta-3)}
.pz .nm{display:flex;align-items:center;gap:5px;margin-top:4px;font-size:var(--hoard-f0);line-height:15px}
.pz .qt{position:absolute;right:2px;top:2px;width:20px;height:20px;border:0;border-radius:3px;padding:2px;background:var(--hoard-tecla);color:var(--hoard-tinta);cursor:pointer;opacity:0;transition:opacity var(--hoard-t1)}
.pz:hover .qt,.pz:focus-within .qt{opacity:1}
.pz .va{position:absolute;left:3px;bottom:22px;max-width:98px;height:20px;display:flex;align-items:center;gap:5px;padding:0 7px 0 5px;border:0;border-radius:3px;background:var(--hoard-tecla);color:var(--hoard-tinta);font:500 var(--hoard-f0)/1 var(--hoard-sans);cursor:pointer}
.pz .va:hover{background:var(--hoard-acento);color:var(--hoard-sobre-acento,#fff)}.pz .va[disabled]{opacity:.6;cursor:default}
.pz:hover .mm{box-shadow:0 0 0 1px var(--hoard-tinta-off)}
.suelta{padding:0 22px;display:flex;align-items:center;gap:8px;height:100%;color:var(--hoard-tinta-2);white-space:nowrap}
.pista{position:fixed;z-index:72;left:50%;top:14px;transform:translateX(-50%);height:34px;padding:0 14px;display:flex;align-items:center;gap:8px;border-radius:var(--hoard-r3);color:var(--hoard-tinta);pointer-events:none}
.marco{position:fixed;inset:0;z-index:69;pointer-events:none;box-shadow:inset 0 0 0 2px var(--hoard-acento)}
.fantasma{position:fixed;left:-900px;top:0;display:flex;align-items:center;gap:8px;height:32px;padding:0 12px;border-radius:6px;background:var(--hoard-alza);color:var(--hoard-tinta);box-shadow:0 0 0 1.5px var(--hoard-acento);max-width:280px;font-weight:500}
.acc{display:none}
.h-vistazo[data-bajo]{top:14vh;bottom:auto;height:min(500px,72vh)}      /* little to see: a smaller window */
@media (max-width:760px),(pointer:coarse){
  .h-vistazo,.h-vistazo[data-bajo]{inset:0;width:100%;height:100%;border-radius:0}.cab{height:52px}.cuerpo{grid-template-columns:minmax(0,1fr)}.ficha{display:none}
  .acc{display:flex;gap:6px;padding:8px 10px calc(8px + env(safe-area-inset-bottom));border-top:1px solid var(--hoard-linea);overflow-x:auto;scrollbar-width:none;flex:none}.acc .h-btn{flex:1 0 auto}.acc .mal{flex:none;position:sticky;right:0;box-shadow:-10px 0 10px -4px var(--hoard-panel,var(--hoard-fondo))}
  .cab .no-m{display:none}
  .h-paleta{top:8px;max-height:calc(100dvh - 16px)}.pal-l .h-fila{height:44px}.pal-l .h-fila>.h-tecl{display:none}.pal-l .h-fila>.otra{display:none!important}.h-paleta input{height:52px;font-size:16px}
  .vuelta{left:12px;height:38px;max-width:calc(100vw - 80px);bottom:calc(var(--hoard-back-bottom,var(--hoard-tray-bottom,0px)) + var(--sube-vuelta,0px))}.vuelta button{padding-left:12px}.vuelta button+button{padding:0 12px 0 8px}
  .bandeja .asa{height:40px;padding:0 13px}.pal-s .h-btn-0{width:40px;height:40px}.pal-s{padding-top:2px}.bandeja:not(.abierta){left:auto;right:14px;transform:none;bottom:calc(var(--hoard-tray-bottom,var(--sobre,0px)) + 10px);border-radius:7px;max-width:calc(100vw - 80px)}.bandeja[data-junta]:not(.abierta){right:calc(var(--junta-x) + 8px);bottom:var(--junta-y)}.bandeja[data-junta]:not(.abierta) .asa{height:44px}.pz .qt{opacity:1;width:36px;height:36px;right:-2px;top:-2px;padding:10px;background:none;filter:drop-shadow(0 0 2px #000)}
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
  shadow.adoptedStyleSheets = [sheet, worn, own, blockSheet];
  const raiz = el('div.raiz.h');
  raiz.dataset.theme = lightNow() ? 'light' : 'dark';
  shadow.replaceChildren(raiz);
  roots.add(new WeakRef(raiz));
  return raiz;
}
function reshade() {
  const theme = lightNow() ? 'light' : 'dark';
  for (const ref of roots) { const node = ref.deref(); if (node) node.dataset.theme = theme; else roots.delete(ref); }
  wear(true); setTimeout(() => wear(true), 350);       // a page that fades from one theme to the other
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
.pq table.junta :is(td,th):not(.r){max-width:7.5em}.pq :is(td,th)[hidden]{display:none}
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
.gr .foto{flex:1;min-height:0;display:grid;grid-template:minmax(0,1fr)/minmax(0,1fr);place-items:center;padding:16px;overflow:hidden}
.gr .folio{width:min(780px,calc(100% - 32px));margin:16px auto}.gr .folio img{width:100%;border-radius:2px;box-shadow:var(--hoard-s2)}
.gr .foto img{max-width:100%;max-height:100%;object-fit:contain;border-radius:2px;box-shadow:0 1px 3px rgba(0,0,0,.4)}
.gr .foto.cerca{display:block;overflow:auto;cursor:zoom-out}.gr .foto.cerca img{max-width:none;max-height:none}.gr .foto:not(.cerca) img{cursor:zoom-in}
.gr .minis{display:flex;gap:8px;padding:2px 14px 12px;overflow-x:auto;flex:none;scrollbar-width:none}
.gr .minis button{flex:none;height:66px;padding:0;border:0;border-radius:3px;background:none;cursor:pointer;overflow:hidden}.gr .minis img{height:100%;width:auto}
.gr .minis button[aria-current=true]{box-shadow:0 0 0 2px var(--hoard-acento)}
::highlight(hoard-found){background-color:color-mix(in srgb,var(--hoard-acento) 42%,transparent)}.gr .hoja{max-width:660px;margin:24px auto;min-height:calc(100% - 48px);padding:52px 60px 64px;font:400 14.5px/22px var(--hoard-sans);background:var(--hoard-papel);color:var(--hoard-papel-tinta);border-radius:2px;box-shadow:var(--hoard-s2)}
.gr .hoja>*{margin:0 0 12px}.gr .hoja h1{font-size:22px;line-height:28px;font-weight:600;margin-bottom:16px}.gr .hoja h2{font-size:17px;line-height:23px;font-weight:600;margin-top:22px}.gr .hoja :is(h3,h4,h5){font-size:14.5px;font-weight:600;margin-top:16px}
.gr .hoja.letras{max-width:680px;margin:0 auto;padding:44px 32px 80px;font:400 17px/28px var(--hoard-serif);background:none;color:var(--hoard-tinta);box-shadow:none;text-wrap:pretty}
.hoja a{color:inherit;text-underline-offset:2px}.hoja code{font-family:var(--hoard-mono);font-size:.9em}.hoja pre{overflow:auto;font-family:var(--hoard-mono);font-size:.88em}.hoja blockquote{padding-left:14px;border-left:2px solid currentColor;opacity:.8}
.hoja table{border-collapse:collapse;width:100%}.hoja :is(td,th){padding:5px 10px 5px 0;border-bottom:1px solid rgba(128,128,120,.35);text-align:left;font-weight:400}.hoja th{font-weight:600}
.hoja hr{border:0;border-top:1px solid rgba(128,128,120,.45)}
.gr>pre{margin:0;padding:18px 20px;font:400 12.5px/20px var(--hoard-mono);white-space:pre;color:var(--hoard-tinta);tab-size:2}
.gr .h-tabla{font-size:13.5px}.gr .h-tabla td{max-width:420px}
.pie{padding:8px 14px;color:var(--hoard-tinta-3);font-size:var(--hoard-f1)}
.onda{flex:1;min-height:120px;max-height:340px;position:relative;margin:auto 20px 8px;cursor:pointer;touch-action:none}
.onda svg{position:absolute;inset:0;width:100%;height:100%}
.onda .cab-l{position:absolute;top:0;bottom:0;width:1px;background:var(--hoard-tinta)}
.mandos{display:flex;align-items:center;gap:12px;padding:0 20px 18px;margin-bottom:auto;flex:none}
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

/** Fewer columns, and whole ones: words are shortened first, and then what does not fit goes, from the right. */
function wholeColumns(table, box) {
  const fit = () => {
    const room = box.clientWidth; if (!room) return; const rows = [...table.rows]; let n = rows[0]?.cells.length || 0;
    table.classList.remove('junta'); for (const r of rows) for (const c of r.cells) c.hidden = false;
    if (table.offsetWidth > room + 1) table.classList.add('junta');
    while (n > 1 && table.offsetWidth > room + 1) { n -= 1; for (const r of rows) if (r.cells[n]) r.cells[n].hidden = true; }
  };
  fit(); let was = box.clientWidth; new ResizeObserver(() => { if (box.clientWidth !== was) { was = box.clientWidth; fit(); } }).observe(box);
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
    case 'table': { const table = tableNode(b, { small: true }); box.append(table); wholeColumns(table, box); break; }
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

/** Whether a page may show this file in a frame. */
const framed = (src) => fetch(src, { credentials: 'same-origin', headers: { Range: 'bytes=0-4' } }).then((r) => { r.body?.cancel(); return r.ok && !/deny/i.test(r.headers.get('x-frame-options') || '') && !/frame-ancestors\s+'none'|sandbox/i.test(r.headers.get('content-security-policy') || ''); }, () => false);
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
    case 'mesh': box.classList.add('fija'); box.ready = new Promise((ok) => { clean.push(meshView(box, b, ok)); }); break;
    case 'document':
      // The browser's own viewer when it has one and the app lets its files be framed; else the first page as a picture.
      if (b.image) box.append(el('div.folio', null, el('img', { src: imageOf(b.image).src, alt: data.title || '' })));
      else box.append(el('div.espera', null, el('a.h-btn', { href: b.src, target: '_blank', rel: 'noopener' }, icon('open'), t('open'))));
      if (b.src && navigator.pdfViewerEnabled !== false) framed(b.src).then((yes) => { if (!yes || !box.isConnected) return; const page = el('iframe', { src: b.src + '#toolbar=0&navpanes=0&view=FitH', title: data.title || '', style: 'visibility:hidden', onload: () => { box.classList.add('fija'); page.style.visibility = ''; box.replaceChildren(...[...box.childNodes].filter((n) => n === page)); } }); box.append(page); });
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
  const picture = box.querySelector('.foto img,.folio img'); clean.ready = box.ready || (picture && !(picture.complete && picture.naturalWidth) ? picture.decode().catch(() => {}) : null);
  clean.angle = () => box.angle?.();
  return clean;
}

/** What each container shows, by container: the look starts from it, before anybody answers. */
const painted = new WeakMap();
const paintedIn = (node, uri) => { if (!node) return null; for (const n of [node, ...node.querySelectorAll('[data-hoard-painted]')]) { const d = painted.get(n); if (d && d.blocks?.length && (!uri || !d.uri || d.uri === uri)) return d; } return null; };
/** Paint a preview answer ({uri, type, title, blocks}) inside `container`, at the size the container has. Returns the
 *  function that cleans it up. {small} paints its first block to be recognised at a glance; {block} picks another. */
export function paint(container, data, { small = false, block = null, onratio = null } = {}) {
  const raiz = shade(container); container.setAttribute('data-hoard-painted', ''); painted.set(container, data);
  raiz.style.display = 'block'; raiz.style.width = '100%'; raiz.style.height = '100%'; raiz.style.position = 'relative';
  const b = block === null ? mainOf(data) : (data.blocks || [])[block];
  const clean = small ? paintSmall(raiz, data || {}, b, { ratio: onratio }) : paintLarge(raiz, data || {}, b);
  const stop = () => { (typeof clean === 'function' ? [clean] : clean).forEach((f) => f()); raiz.replaceChildren(); };
  stop.play = clean.play; stop.angle = clean.angle; stop.ready = clean.ready || null;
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
    const out = new Float32Array((pos.length / 3) * 11); const [red, green, blue] = color;
    for (let i = 0, o = 0; i < pos.length; i += 9) {
      const ax = pos[i + 3] - pos[i], ay = pos[i + 4] - pos[i + 1], az = pos[i + 5] - pos[i + 2], bx = pos[i + 6] - pos[i], by = pos[i + 7] - pos[i + 1], bz = pos[i + 8] - pos[i + 2];
      let nx = ay * bz - az * by, ny = az * bx - ax * bz, nz = ax * by - ay * bx; const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l;
      for (let k = 0; k < 9; k += 3, o += 11) { out[o] = pos[i + k]; out[o + 1] = pos[i + k + 1]; out[o + 2] = pos[i + k + 2]; out[o + 3] = nx; out[o + 4] = ny; out[o + 5] = nz; out[o + 6] = red; out[o + 7] = green; out[o + 8] = blue; }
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
let landed = Promise.resolve();                                           // reading a model and drawing it for the first time takes a while: not during a journey
const loadMesh = (b) => {
  if (!meshes.has(b.src)) {
    meshes.set(b.src, fetch(b.src, { credentials: 'same-origin' }).then((r) => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.arrayBuffer(); }).then(async (bytes) => { await landed; return readMesh(bytes, b.format); }).catch((e) => { meshes.delete(b.src); throw e; }));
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

function meshView(box, b, ready = () => {}) {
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
  const size = new ResizeObserver(fit); size.observe(canvas); canvas.shot = () => scene?.draw(14);      // for whoever copies it: a canvas like this one is blank a moment after it is drawn
  loadMesh(b).then(async (mesh) => {
    await landed; if (gone) return; scene = new Scene(canvas); scene.load(mesh); wait.remove(); box.append(lines);
    if (Array.isArray(b.view)) { [scene.yaw, scene.pitch] = b.view; scene.zoom = b.view[2] || 1; scene.pan = [b.view[3] || 0, b.view[4] || 0]; }      // the angle someone chose
    box.angle = () => [scene.yaw, scene.pitch, scene.zoom, ...scene.pan];
    const button = el('button.h-btn.cotas', { type: 'button', 'aria-pressed': String(showDims), onclick: () => { showDims = !showDims; store.set('dims', showDims); button.setAttribute('aria-pressed', String(showDims)); render(); } }, t('dims'));
    if (b.size_mm || (b.format || '') === 'stl') box.append(button);
    box.append(el('div.h-seg.vistas', null, [['perspective', -0.95, 0.5], ['front', -Math.PI / 2, 0], ['top', -Math.PI / 2, 1.5607], ['side', 0, 0]].map(([key, y, p]) => el('button', { type: 'button', onclick: () => turn(y, p) }, t(key)))));
    fit(); requestAnimationFrame(() => requestAnimationFrame(ready));
  }).catch(() => { ready(); if (gone) return; wait.replaceChildren(b.image ? el('img', { src: imageOf(b.image).src, alt: '', style: 'width:100%;height:100%;object-fit:contain' }) : el('span', null, t('noPreview'))); });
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

/** <hoard-compare before="hoard://…?revision=…" after="hoard://…">: two versions, one against the other (docs/commons/compare.md).
 *  .data = {before, after} takes them in the hand: texts, blocks, previews or objects. What it does is in compare-view.js. */
class HoardCompare extends HTMLElement {
  static get observedAttributes() { return ['before', 'after', 'view', 'choose', 'bare', 'before-label', 'after-label']; }
  #data = null; #view = null; #due = 0;
  connectedCallback() { if (!this.style.display) this.style.display = 'block'; if (!this.#view) this.#go(); }
  disconnectedCallback() { setTimeout(() => { if (this.isConnected) return; this.#view?.stop(); this.#view = null; }); }                  // moved to another place of the page, it goes on as it was
  attributeChangedCallback(name, before, after) { if (before === after || !this.isConnected) return; if (name === 'before' || name === 'after') this.#data = null; this.#go(); }
  set data(value) { this.#data = value; if (this.isConnected) this.#go(); }
  get data() { return this.#data; }
  // every element has methods called `before` and `after`, so a framework that looks for a property of that name gives the two versions here
  set before(value) { this.#side('before', value); }
  get before() { return (...nodes) => Element.prototype.before.apply(this, nodes); }
  set after(value) { this.#side('after', value); }
  get after() { return (...nodes) => Element.prototype.after.apply(this, nodes); }
  #side(name, value) {
    if (value === undefined || typeof value === 'function') return; if (typeof value === 'string' && /^hoard:/i.test(value)) { this.setAttribute(name, value); return; }
    const other = name === 'before' ? 'after' : 'before'; this.#data = { [other]: this.getAttribute(other), ...this.#data, [name]: value }; if (this.isConnected) this.#go();
  }
  get result() { return this.#view?.result || null; }
  get merged() { return this.#view ? this.#view.merged : null; }
  next() { return this.#view?.next(); }
  previous() { return this.#view?.previous(); }
  go(id) { return this.#view?.go(id); }
  keep(ids) { return this.#view?.keep(ids); }
  discard(ids) { return this.#view?.discard(ids); }
  key(event) { return this.#view?.key(event); }
  #go() {
    clearTimeout(this.#due);
    this.#due = setTimeout(async () => {
      const [before, after] = [this.getAttribute('before'), this.getAttribute('after')]; const both2 = this.#data || (before || after ? { before, after } : null); if (!both2) return;
      const { CompareView } = await comparing(); if (!this.isConnected) return; this.#view ||= new CompareView(this); this.#view.show(both2.before, both2.after);
    });
  }
}
const comparing = () => import(new URL('compare-view.js', import.meta.url).href);
if (!customElements.get('hoard-compare')) customElements.define('hoard-compare', HoardCompare);
/** compare(before, after, {title, labels, choose, onChoose, from, view}): the two in a window over the page. */
const compareWindow = (before, after, options) => comparing().then((m) => m.openWindow(before, after, options)).catch(complain);
/** What changed, short, for a card or a row: {summary, lines: [{label, parts}], more} (`glance` of compare.js). */
compareWindow.glance = (before, after, options) => import(new URL('compare.js', import.meta.url).href).then((m) => m.glance(before, after, options));
/** Two things against each other, or one against how it was. */
const compareThings = (a, b) => compareWindow(a.uri || a.text, b.uri || b.text, { title: a.title === b.title ? a.title : t('compare'), labels: a.title === b.title ? [appName(a.app), appName(b.app)] : [a.title || appName(a.app), b.title || appName(b.app)] });
const compareSince = (thing, old) => compareWindow(`${thing.uri}?revision=${q(old.revision)}`, thing.uri, { title: thing.title || old.title, labels: [when(old.since), t('now')] });

// ------------------------------------------------------------------------------------------------------------ what is selected

const g = window.hoardGestures && typeof window.hoardGestures === 'object' ? window.hoardGestures : {};
// An app may assign its options at any time, before or after this file: they are added, never lost.
Object.defineProperty(window, 'hoardGestures', { configurable: true, enumerable: true, get: () => g, set: (options) => { if (options && options !== g) Object.assign(g, options); } });
/** A page inside another page of ours: the outer one draws the tray. */
const nested = (() => { try { return window.parent !== window && Boolean(window.parent.document.querySelector('hoard-gestures,script[src$="/gestures.js"]')); } catch { return false; } })();
const isOff = (name) => (nested && name === 'trayUI') || root.dataset.hoardGestures === 'off' || g.off === true || (Array.isArray(g.off) && g.off.includes(name));
/** The page is out of sight, or shows only its notices: nothing opens by itself. */
const calm = () => { try { return Boolean(typeof g.calm === 'function' ? g.calm() : g.calm); } catch { return false; } };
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
    return p ? { ...p, title: titleIn(node), type: node.dataset.hoardType || '', el: node, ...(node.hoardFound ? { found: node.hoardFound } : {}) } : null;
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
function windowed(className, label, { onclose, aside = false } = {}) {
  layer();
  const panel = el('div.h-suelto.' + className, { tabindex: '-1' });
  const veil = el('div.velo', { onclick: () => close() });
  const dialog = el('dialog.capa', { 'aria-label': label }, veil, panel);
  let closed = false;
  const place = () => { const top = windows[windows.length - 1]; if (!aside) { (top ? top.dialog : raiz).append(toasts); toasts.classList.toggle('dentro', Boolean(top)); } };
  const close = (how) => {
    if (closed) return; closed = true; windows.splice(windows.indexOf(handle), 1); place();
    // The keyboard goes back to the page now. What is still seen going is a picture over it: it holds neither focus nor pointer.
    const going = handle.leave && !reduced() && !doc.hidden; if (dialog.open) dialog.close();
    if (going && dialog.showPopover) { dialog.inert = true; dialog.popover = 'manual'; try { dialog.showPopover(); } catch { /* it just goes */ } }
    const leaving = going && dialog.matches(':popover-open') ? handle.leave(how) : null;
    let ended = false; const finish = () => { if (ended) return; ended = true; dialog.remove(); };
    if (leaving) { leaving.addEventListener('finish', finish); setTimeout(finish, 260); } else finish();
    handle.after?.(); onclose?.();
  };
  for (const type of ['keydown', 'keyup', 'keypress']) dialog.addEventListener(type, (e) => { e.stopPropagation(); if (type === 'keydown') handle.key?.(e); });
  dialog.addEventListener('cancel', (e) => { e.preventDefault(); if (!handle.escape?.()) close(); });
  const handle = { dialog, panel, veil, close, key: null, escape: null, leave: null, after: null };
  raiz.append(dialog); dialog.showModal(); windows.push(handle); place();
  return handle;
}

/** toast('Hecho', {actions: [{title, run}], progress: 0..1 | {n, v, to}, since, ms: 0}) → {update, close}. `progress` says what is
 *  known: of `n` steps, `v` done and `to` the end of the one being done (0 to 1). `since` shows how long it has been. `detail` is a
 *  second line; `whole`: a sentence to read, on as many lines as it takes. */
export function toast(text, { actions = [], progress = null, since = 0, ms = 5200, bad = false, iconName = null, from = null, fold = null, detail = '', whole = false } = {}) {
  layer();
  const node = el('div.h-toast.h-suelto', bad ? { role: 'alert' } : null); let timer = 0; let tick = 0; let resting = 0; let gone = false;
  const bar = el('div.h-prog', { role: 'progressbar', 'aria-valuemin': '0', 'aria-valuemax': '100' }); const time = el('small.t3.reloj');
  const clockwork = () => { clearTimeout(tick); if (gone || !since) return; const s = (Date.now() - since) / 1000; time.textContent = s < 3 ? '' : s < 60 ? `${Math.floor(s)} s` : clock(s); tick = setTimeout(clockwork, doc.hidden ? 5000 : 1000 - ((Date.now() - since) % 1000)); };
  const handle = {
    node, bar, time,
    update({ text: words = text, actions: list = [], progress: value = null, since: began = since, ms: wait = 5200, bad: wrong = false, detail: more = '' }) {
      text = words; since = value !== null ? began : 0; if (wrong) node.setAttribute('role', 'alert'); else node.removeAttribute('role'); if (value === null && handle.folded) handle.unfold();
      if (value !== null) { const { n = 1, v = 0, to = 0 } = typeof value === 'object' ? value : { v: value }; bar.toggleAttribute('data-pasos', n > 1); bar.style.cssText = `--n:${n};--v:${v.toFixed(3)};--hasta:${to.toFixed(3)}`; bar.setAttribute('aria-valuenow', String(Math.round(v * 100))); }
      node.replaceChildren(...[iconName ? icon(iconName) : null, el('span.corta' + (whole || more ? '.entera' : ''), { title: more ? null : words, ...(wrong ? { style: 'color:var(--hoard-peligro-tinta)' } : {}) }, words, more ? el('small', null, more) : null), value !== null ? bar : null, value !== null && since ? time : null,
        ...list.map((a) => el('button.h-btn' + (a.quiet ? '.h-btn-0' : '') + '.h-btn-s', { type: 'button', onclick: () => { if (a.stay !== true) handle.close(); a.run(); } }, both(a.title))),
        el('button.h-btn.h-btn-0.h-btn-i.h-btn-s', { type: 'button', 'aria-label': value !== null && fold ? t('fold') : t('close'), title: value !== null && fold ? t('fold') : null, style: 'width:24px', onclick: () => (value !== null && fold ? handle.fold() : handle.close()) }, icon(value !== null && fold ? 'down' : 'x'))].filter(Boolean));
      clearTimeout(timer); if (wait) timer = setTimeout(handle.close, wait); clockwork();
      clearTimeout(resting); if (value !== null && fold && !handle.folded) { const rest = () => { if (node.matches(':hover,:focus-within')) resting = setTimeout(rest, 2000); else handle.fold(); }; resting = setTimeout(rest, 7000); }
    },
    // What takes long is put away by itself: a small bar stays in the bottom edge, and the notice comes back when it ends.
    fold() { if (gone || handle.folded || !fold) return; clearTimeout(resting); handle.folded = true; const r = node.getBoundingClientRect(); const place = fold(handle); away(node, place && M?.boxOf(place), r); },
    unfold() { if (gone || !handle.folded) return; handle.folded = false; fold(handle); toasts.append(node); rise(node); },
    close() { if (gone) return; gone = true; clearTimeout(timer); clearTimeout(tick); clearTimeout(resting); if (handle.folded) { handle.folded = false; fold(handle); node.remove(); } else away(node); },
  };
  handle.update({ text, actions, progress, since, ms, bad, detail });
  toasts.append(node); rise(node, from);
  const shown2 = [...toasts.children].filter((n) => !n.dataset.va); while (shown2.length > 4) shown2.shift().remove();
  return handle;
}
/** A notice comes up from the edge, or from the key that asked for it. */
function rise(node, from = null) {
  if (!M || M.still()) return; const b = node.getBoundingClientRect(); const far = from && b.width ? { translate: `${(from.left + from.width / 2 - b.left - b.width / 2).toFixed(1)}px ${(from.top + from.height / 2 - b.top - b.height / 2).toFixed(1)}px`, scale: String(Math.max(0.3, Math.min(1, from.width / b.width)).toFixed(3)), opacity: 0.2 } : { translate: '0px 8px', scale: '1', opacity: 0 };
  node.animate([far, { translate: '0px 0px', scale: '1', opacity: 1 }], { duration: from ? 220 : M.CLOSE, easing: M.CURVE });
}
/** It goes: down to the edge, or into the place that keeps it. The others close up. */
function away(node, into = null) {
  if (!node.isConnected) return; if (!M || M.still()) { node.remove(); return; }
  const box = node.getBoundingClientRect(); const parent = node.parentElement; const up = parent.getBoundingClientRect(); const rest = [...parent.children].filter((n) => n !== node); node.dataset.va = ''; node.inert = true;
  M.flip(() => rest, () => { node.style.cssText += `;position:absolute;left:50%;margin-left:${-box.width / 2}px;bottom:${up.bottom - box.bottom}px;width:${box.width}px`; });
  const to = into ? { translate: `${(into.left + into.width / 2 - box.left - box.width / 2).toFixed(1)}px ${(into.top + into.height / 2 - box.top - box.height / 2).toFixed(1)}px`, scale: String(Math.max(0.12, into.width / box.width).toFixed(3)), opacity: 0 } : { translate: '0px 8px', scale: '1', opacity: 0 };
  const go = node.animate([{ translate: '0px 0px', scale: '1', opacity: 1 }, to], { duration: into ? M.MOVE : 120, easing: into ? 'cubic-bezier(.5,0,.3,1)' : 'cubic-bezier(.4,0,1,.6)', fill: 'forwards' });
  let done = false; const end = () => { if (done) return; done = true; if (node.dataset.va === undefined) return; delete node.dataset.va; node.inert = false; go.cancel(); node.style.cssText = ''; node.remove(); }; go.onfinish = end; setTimeout(end, 400);
}
const complain = (error) => { if (error?.name !== 'AbortError') toast((error && error.message) || t('failed'), { bad: true, ms: 7000 }); };

// ------------------------------------------------------------------------------------------------------------ opening, converting, asking

const loops = (host) => /^(localhost|127\.0\.0\.1|\[?::1\]?)$|\.localhost$/.test(host);
/** This page is seen from another machine: the Hub's by its address, an app's because the Hub opened it from there (away.js names its window). */
const afar = () => (info.app === 'hub' ? !loops(location.hostname) : /^hoard-/.test(window.name));
/** Who opens the window: the Hub, on its computer; or this page, on a phone or in a browser that looks at the Hub from another computer. */
export const openMode = () => (matchMedia('(pointer: coarse)').matches || afar() ? 'page' : 'window');      // a narrow window on the desk still has a desk
/** This page takes the person to an address the Hub named: on a trip inside the Hub, on a phone here (going back is its own gesture), else in another tab. */
export function goTo(url, { app = '', name = '', same = false } = {}) {
  const u = new URL(url, location.href); if (afar() && loops(u.hostname)) u.hostname = location.hostname;
  if (window.HubAway?.open) window.HubAway.open(u.href, { app, name });
  else if (window.name === 'hoard-away' && window.parent !== window) window.parent.postMessage({ type: 'hoard-open', url: u.href, app, name }, '*');
  else { const w = same || matchMedia('(pointer: coarse)').matches ? null : window.open(u.href, '_blank'); if (w) w.opener = null; else location.assign(u.href); }
}
/** What the Hub answered to «open»: without a window of its own, this page goes. */
export const arrive = (got, name = '') => {
  if (got.offline && got.mode === 'url' && got.app) { try { localStorage.setItem(KEPT_APPS, JSON.stringify({ ...keptApps(), [got.app]: { url: got.url, name: got.name || '' } })); } catch { /* a private window */ } }
  if (got.url && (!got.opened || got.mode === 'url')) goTo(got.url, { app: got.app, name: name || got.app_name || got.name }); return got;
};
const KEPT_APPS = 'hoard.offline.apps';
const keptApps = () => { try { return JSON.parse(localStorage.getItem(KEPT_APPS)) || {}; } catch { return {}; } };
/** With no connection to ask the Hub: go to an app that works without one (`x-family.offline`), where this device reached it last. False when it never did. */
export const openKept = (app) => { const at = keptApps()[app]; if (at) goTo(at.url, { app, name: at.name }); return Boolean(at); };
/** An address of the Hub's computer, seen from a phone in a page of another machine: the PC is not open to the phone. */
const nowhere = (got) => !got.opened && got.url && !afar() && loops(new URL(got.url, location.href).hostname) && !loops(location.hostname) && openMode() === 'page';
const why = (error) => (error?.body?.note ? new Error(both(error.body.note)) : error);

let lastFound = { q: '', uris: [], at: 0 };                             // what the last search gave: opening one of them says it was the good one
/** Open a thing in its app, whatever page asks. `outside`: the page that shows it here (hoardGestures.open) is the one that asks. */
export async function openThing(thing, { outside = false } = {}) {
  const uri = typeof thing === 'string' ? thing : thing?.uri; if (uri && lastFound.uris.includes(uri) && Date.now() - lastFound.at < 120000) ask('/api/find/picked', { method: 'POST', body: { q: lastFound.q, uri } }).catch(() => {});
  thing = asThing(thing); if (!thing) return;
  if (thing.url && !thing.uri) { window.open(thing.url, '_blank', 'noopener'); return; }
  if (!thing.uri) return;
  if (!outside && typeof g.open === 'function' && thing.app === info.app && g.open(thing) !== false) return;
  let note = null; const late = setTimeout(() => { note = toast(t('opening', thing.title), { iconName: 'open', ms: 0 }); }, 400);      // its app may have to start first
  try {
    const got = await ask('/api/open', { method: 'POST', body: { uri: thing.uri, locator: thing.locator || undefined, start: true, title: thing.title || undefined, origin: here(thing.el), mode: openMode() } }).catch((error) => { if (error.body?.url && error.body.code === 'open_failed') return error.body; throw error; });
    if (nowhere(got)) throw new Failure(t('onlyThere'), 0, { code: 'only_here' });
    arrive(got);
  } catch (error) { if (error?.body?.code === 'only_here') preview(thing); complain(why(error)); } finally { clearTimeout(late); note?.close(); }
}
export const openApp = (app) => ask(`/api/apps/${q(app)}/open`, { method: 'POST', body: { mode: openMode() } }).then((got) => (got.mode === 'url' ? arrive(got) : got),
  (error) => { if (error?.status || error?.name === 'AbortError' || !openKept(app)) complain(error); });

/** How the Hub is told what to convert: a thing by its address, or what is no app's yet, with its material and where it was. */
const sourceOf = (thing) => (thing.uri ? { uri: thing.uri } : { ...(thing.path ? { path: thing.path } : thing.url ? { url: thing.url } : { text: thing.text }),
  ...(thing.type ? { type: thing.type } : {}), ...(thing.title ? { title: thing.title } : {}), ...(thing.source ? { source: thing.source } : {}) });
/** What leaves for an app: a page may still have to make it (hoardGestures.prepare(thing, 'convert' | 'tray' | 'night') → thing). */
const prepared = async (things, purpose) => (typeof g.prepare === 'function' ? (await Promise.all(things.map((thing) => g.prepare(thing, purpose)))).map(asThing).filter(Boolean) : things);
/** The same way from what the thing has become: through the same tool, to the same kind of result. */
async function sameWay(route, thing, into) {
  const last = (r) => [...(r.steps || [])].reverse().find((s) => s.tool !== 'family_material')?.tool; const where = into ? '&into=' + q(into) : '&to=' + q(route.app);
  const list = thing.uri ? await routesOf(thing.uri, where) : (await ask(`/api/materials/routes?from=${q(thing.type)}${where}`)).routes || [];
  return (list.find((r) => last(r) === last(route) && r.to === route.to) || {}).id;
}
const jobs = new Map();
const running = () => store.get('jobs') || [];
const dispatch = (name, detail) => doc.dispatchEvent(new CustomEvent(name, { detail }));
function follow(id, title) {
  if (jobs.has(id)) return jobs.get(id);
  const began = running().find((x) => x.id === id)?.at || Date.now(); const lately = Date.now() - began < 1500;
  const note = toast(title || t('working'), { progress: { n: 1, v: 0, to: 1 }, since: began, ms: 0, from: lately ? lastKey() : null, fold: isOff('tray') || isOff('trayUI') ? null : foldJob }); let wait = 900;
  const forgetJob = () => { store.set('jobs', running().filter((x) => x.id !== id)); jobs.delete(id); };
  const done = new Promise((resolve) => {
    const failed = (error, name) => {
      forgetJob(); resolve(null);
      note.update({ text: [name || title, String(error.message || '').replace(/^HTTP \d+: /, '')].filter(Boolean).join(': '), bad: true, ms: 15000, actions: error.status === 404 ? [] : [{ title: { es: 'Seguir', en: 'Resume' }, run: () => ask('/api/materials/convert/resume', { method: 'POST', body: { id } }).then(() => remember(id, title), complain) }] });
    };
    const look = async () => {
      let job;
      try { job = await ask('/api/materials/convert?id=' + q(id)); } catch (error) { if (error.status === 404) failed(error); else { wait = Math.min(8000, wait * 1.5); setTimeout(look, wait); } return; }
      const name = job.title || title || t('working'); const steps = job.steps || []; const step = steps.find((s) => s.state === 'running');
      if (job.state === 'running' || job.state === 'waiting') {
        const n = Math.max(1, job.total || steps.length || 1); const over = Math.min(n, job.done || 0); const part = Math.max(0, Math.min(1, Number(step?.progress) || 0));      // only what the job says: the step in hand is dim until it tells how far it is
        note.update({ text: step ? `${name}. ${both(step.does)}` : name, progress: { n, v: (over + part) / n, to: Math.min(1, (over + 1) / n) }, ms: 0 });
        wait = Math.min(4000, wait * 1.15); setTimeout(look, wait); return;
      }
      const again = (body) => ask('/api/materials/convert/resume', { method: 'POST', body: { id, ...body } }).then(() => remember(id, title)).then(resolve, complain);
      if (job.state === 'needs_input') { forgetJob(); const form = () => { note.close(); answer(name, job, (args) => again({ args })); }; note.update({ text: `${name}. ${t('confirm')}`, ms: 0, actions: [{ title: t('answer'), run: form }] }); if (!windows.length && !doc.hidden && !calm()) form(); return; }
      if (job.state === 'needs_confirm') { forgetJob(); note.update({ text: `${name}. ${t('lost')}`, ms: 0, actions: [{ title: t('repeat'), run: () => again({ confirm: true }) }] }); return; }
      if (job.state !== 'done') { failed(new Failure(both(job.error) || both(steps.find((s) => s.state === 'failed')?.error) || t('failed')), name); return; }
      forgetJob(); const result = job.result || {}; const thing = result.uri ? asThing({ uri: result.uri, title: result.title, type: result.type }) : null;
      forget('/things'); forget('preview '); dispatch('hoard-converted', { job, result });
      note.update({ text: job.title || t('done'), ms: 12000, actions: [thing && { title: t('look'), stay: true, quiet: true, run: () => preview(thing) }, (thing || result.open) && { title: t('open'), run: () => (thing ? openThing(thing) : goTo(info.hub + result.open)) }].filter(Boolean) });
      resolve(job);
    };
    look();
  });
  jobs.set(id, done);
  return done;
}
const remember = (id, title) => { store.set('jobs', [...running().filter((x) => x.id !== id), { id, title, at: Date.now() }].slice(-8)); return follow(id, title); };

/** convert('hoard://…' | things, {to: 'deck', route, into, args, title}). Resolves with the finished job of each. */
export async function convert(things, { to, route, into, args, title, way } = {}) {
  const list = (Array.isArray(things) ? things : [things]).map(asThing).filter(Boolean); const out = [];
  for (const given of list) {
    try {
      const [thing] = await prepared([given], 'convert'); if (!thing) continue;
      if (way && (thing.uri !== given.uri || (!thing.uri && thing.type !== given.type))) route = await sameWay(way, thing, into);
      const job = await ask('/api/materials/convert', { method: 'POST', body: { ...sourceOf(thing), ...(to ? { to } : {}), ...(route ? { route } : {}), ...(into ? { into } : {}), ...(args ? { args } : {}), ...(title ? { title } : {}), lang: lang() } });
      if (job.state === 'needs_input' && !job.id) { answer(thing.title, job, (more) => convert([thing], { to, route: job.route || route, into, title, args: { ...(args || {}), ...more } })); out.push(null); continue; }
      out.push(remember(job.id, job.title || thing.title));
    } catch (error) { complain(error); out.push(null); }
  }
  return Promise.all(out);
}
/** What only the person knows: a short form, and on with it. */
const answer = (title, job, submit) => palette({ things: [], form: { to_label: title, does: job.steps?.find((s) => s.state === 'failed')?.does || '', asks: job.asks || [], submit } });
/** tonight(things, 'what to do', {convert?: {to, route, args}, way?}): the night shift takes it; with `convert`, it runs that conversion. */
export async function tonight(things, instruction = '', extra = {}) {
  const list = []; const lost = []; const { way, ...more } = extra;
  try {
    for (const given of (Array.isArray(things) ? things : [things]).map(asThing).filter(Boolean)) {
      const [thing] = await prepared([given], 'night'); if (!thing?.uri) { lost.push(thing?.title || given.title || ''); continue; } const asked = { ...more }; list.push(thing);
      if (asked.convert && way && thing.uri !== given.uri) { const route = await sameWay(way, thing); if (route) asked.convert = { ...asked.convert, route }; else delete asked.convert; }
      const what = [instruction, thing.instruction].filter(Boolean).join('\n');
      await ask('/api/night/queue', { method: 'POST', body: { uri: thing.uri, ...(thing.title ? { title: thing.title } : {}), ...(what ? { instruction: what } : {}), ...asked } });
    }
    if (lost.length) toast(t('notKept', lost.filter(Boolean).join(', ')), { bad: true, ms: 9000 });          // the night works on things that are kept somewhere
    if (!list.length) return;
    toast(t('queued') + (list.length === 1 && list[0].title ? ': ' + list[0].title : ''), { iconName: 'moon' });
  } catch (error) { complain(error); }
}
/** listen(things, {style: 'read' | 'talk', first}): the list to listen to takes them, with its sound ready before it is needed. */
export async function listen(things, { style, first, when } = {}) {
  const list = (Array.isArray(things) ? things : [things]).map(asThing).filter((x) => x && (x.uri || x.path || x.url || x.text)); if (!list.length) return null;
  try {
    const got = await ask('/api/listen', { method: 'POST', body: { things: list.map((x) => ({ ...sourceOf(x), ...(x.title ? { title: x.title } : {}) })), ...(style ? { style } : {}), ...(first ? { first } : {}), ...(when ? { when } : {}) } });
    const name = got.added.length === 1 ? got.added[0].title : t('things', got.added.length);
    toast(t('heard', name), { iconName: 'audio', ms: 7000, actions: [{ title: t('open'), run: () => openThing({ uri: got.added[0].uri, title: got.added[0].title }) }] });
    for (const x of got.failed || []) toast([x.title, x.error].filter(Boolean).join(': '), { bad: true, ms: 9000 });
    return got;
  } catch (error) { complain(error); return null; }
}
const HEARD = new Set(['text', 'page', 'document', 'audio', 'quote']);
const canHear = (x, formats = []) => Boolean(x && !['boltagon', 'cyrano'].includes(x.app) && (HEARD.has(bare(x.type)) || (!x.uri && (x.text || x.url)) || formats.some((f) => /^(text|page|audio)\//.test(f))));
/** askFaustus(things, 'the question'): Faustus's panel, with those things in front. */
export function askFaustus(things = [], text = '') {
  const list = (Array.isArray(things) ? things : [things]).map(asThing).filter(Boolean);
  const event = new CustomEvent('hoard:copilot-ask', { cancelable: true, detail: { text, things: list.map(({ uri, kind, id, title, type, app, url, text: words }) => ({ uri, kind, object_id: id, title, type, app, url, text: words })) } });
  window.dispatchEvent(event);
  if (!event.defaultPrevented) openApp('faustus');
}
const copy = (text) => navigator.clipboard?.writeText(text).then(() => toast(t('copied')), complain);
/** The best way to each kind of result: a person picks what they want, not which app makes it. */
function destinations(routes, things) {
  const best = new Map(); const more = (r) => { try { return typeof g.prefer === 'function' ? Number(g.prefer(r, things)) || 0 : 0; } catch { return 0; } };      // a page may know better what one wants of its things
  for (const r of routes) { const key = `${bare(r.to)}|${r.into || ''}|${r.to_label ? plain(allWords(r.to_label)) : ''}`; const known = best.get(key); if (!known || (r.score ?? 0) > (known.score ?? 0)) best.set(key, r); }
  return [...best.values()].sort((a, b) => (b.score ?? 0) + more(b) - (a.score ?? 0) - more(a));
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
  let at = options.from || thing.el || null; let stop = null; let turn = 0; let flight = null; let shownAt = 0;
  const box = windowed('h-vistazo', t('look'), { onclose: () => { const last = stop; setTimeout(() => last?.(), 280); stop = null; turn += 1; look = null; options.onClose?.(thing.uri); } });
  box.after = () => { const back = thing.el; if (back && shown(back) && back.tabIndex >= 0 && !windows.length) back.focus({ preventScroll: true }); };      // once closed: the browser gives the focus back to where it was before
  const { panel } = box;
  const noFocus = (e) => e.preventDefault();
  // -- the thing itself goes from its place to the window and back ------------------------------------------------
  const HERO = '.foto img,.folio img,.v3d,video,.hoja,.onda,.h-tabla,pre,.datos,.sitio,.muestras';
  /** What the window is about and the box where it is seen. */
  const hero = () => {
    const v = panel.querySelector('.ver'); const node = v?.firstElementChild?.shadowRoot?.querySelector(HERO); const r = node && node.getBoundingClientRect(); if (!r || r.width < 8 || r.height < 8) return null;
    const w = v.getBoundingClientRect(); const left = Math.max(r.left, w.left), top = Math.max(r.top, w.top); return { node, box: new DOMRect(left, top, Math.min(r.right, w.right) - left, Math.min(r.bottom, w.bottom) - top) };
  };
  const fitted = (r, w, h, air = 32) => { const k = Math.min((r.width - air) / w, (r.height - air) / h); return new DOMRect(r.left + (r.width - w * k) / 2, r.top + (r.height - h * k) / 2, w * k, h * k); };
  const centred = (r, w, h) => new DOMRect(r.left + (r.width - w) / 2, r.top + (r.height - h) / 2, w, h);
  /** A model is as tall as its view: this is how much bigger it is seen in `v` than in the picture of 4:3 drawn inside `a`. */
  const grown = (v, a) => Math.min(v.width, v.height) / Math.min(a.height, a.width * 0.75);
  /** The place of the thing on the page, only while it still shows that thing. */
  const home = () => { const picture = M?.pictureIn(at); const said = picture && painted.get(picture)?.uri; return picture && (!said || !thing.uri || said === thing.uri) && M.boxOf(picture) ? picture : null; };
  const paper = (picture) => { const inside = picture.shadowRoot?.querySelector('.pq'); const c = inside && getComputedStyle(inside).backgroundColor; return c && c !== 'rgba(0, 0, 0, 0)' ? c : ''; };
  const arrive = () => {
    if (!M || M.still() || !look) return; box.veil.animate([{ opacity: 0 }, { opacity: 1 }], { duration: M.CLOSE, easing: 'linear' });
    const picture = home(); const b = panel.getBoundingClientRect();
    if (!picture) {                        // a row with nothing to show: the window comes out of it
      const r = at && M.boxOf(at); if (r) panel.style.transformOrigin = `${r.left + r.width / 2 - b.left}px ${r.top + r.height / 2 - b.top}px`;
      panel.animate([{ opacity: 0, scale: 0.965 }, { opacity: 1, scale: 1 }], { duration: M.CLOSE, easing: M.CURVE }); return;
    }
    panel.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 120, easing: 'linear' });
    const a = M.boxOf(picture); const h = hero(); const mesh = h?.node.matches('.v3d'); const v = panel.querySelector('.ver').getBoundingClientRect(); const k = mesh ? grown(v, a) : 1;
    const to = mesh ? centred(v, a.width * k, a.height * k) : h ? h.box : fitted(v, a.width, a.height); const same = mesh || Math.abs(to.width / to.height / (a.width / a.height) - 1) < 0.14;
    const mine = flight = M.fly(picture, a, to, { layer: box.dialog, plain: same ? false : paper(picture) || true, bare: Boolean(mesh) }); mine.to(to, { then: () => {} });
    // The picture gives way to the real thing once it is nearly there and there is something to see. Never later than it takes to read this.
    const real = mesh ? panel.querySelector('.ver').firstElementChild : h?.node; if (real) real.style.opacity = '0'; let given = false; let wipe = null;
    const swap = () => { if (real) real.style.opacity = ''; if (flight === mine) mine.node.animate({ opacity: 0 }, { duration: 70, easing: 'linear', fill: 'forwards' }).onfinish = () => { mine.end(); if (flight === mine) flight = null; }; };
    const give = () => {
      if (given) return; given = true; const now = hero(); if (mesh) for (const n of real.shadowRoot.querySelectorAll('.cot,.cotas,.vistas')) n.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 180, easing: 'linear' });
      if (flight !== mine || !now || mesh) return swap();
      if (!same) wipe = mine.node.firstChild.animate({ opacity: 0 }, { duration: 45, easing: 'linear', fill: 'forwards' }); mine.to(now.box, { ms: 45, then: swap });      // one takes the place of the other when both are in the same box, and never one text over another
    };
    mine.stay = () => { given = true; wipe?.cancel(); }; setTimeout(async () => { while (flight === mine && !shownAt) await new Promise((ok) => { setTimeout(ok, 30); }); await Promise.race([stop?.ready, new Promise((ok) => { setTimeout(ok, 2500); })]); give(); }, 110); setTimeout(give, 3200);
  };
  box.leave = (how) => {
    flight?.stay?.(); const over = (ms) => ({ duration: ms, easing: 'linear', fill: 'forwards' }); box.veil.animate({ opacity: 0 }, over(150));
    if (how === 'open') { flight?.end(); return panel.animate({ opacity: 0, scale: 1.025 }, { duration: 140, easing: 'cubic-bezier(.3,0,.8,.6)', fill: 'forwards' }); }       // it goes on to its app: forwards, not back
    const picture = home(); const a = picture && M.boxOf(picture); const h = hero();
    if (!a || !(flight || h)) { flight?.end(); return panel.animate({ opacity: 0, scale: 0.975 }, { duration: 120, easing: 'cubic-bezier(.4,0,1,.6)', fill: 'forwards' }); }
    panel.animate({ opacity: 0 }, over(110)); const v = panel.querySelector('.ver').getBoundingClientRect(); const model = !flight && h.node.matches('.v3d') && h.node.width > 2; let back = flight; let to = a;
    if (model) { const k = 1 / grown(v, a); back = M.fly(h.node, v, v, { layer: box.dialog, bare: true }); to = centred(a, v.width * k, v.height * k); }      // as it was left, turned or not
    else if (!back) { const same = Math.abs(h.box.width / h.box.height / (a.width / a.height) - 1) < 0.14; back = M.fly(picture, h.box, a, { layer: box.dialog, plain: same ? false : paper(picture) || true, back: true }); }
    if (h) (model ? panel.querySelector('.ver').firstElementChild : h.node).style.opacity = '0';
    if (flight) back.node.animate({ opacity: 1 }, over(30)); return back.to(to, { ms: 165, fade: model ? 0.3 : 0, then: back.end });
  };
  const near = (dir) => {
    if (options.step) return options.step(dir);
    const all = list.length > 1 ? list : visibleThings().map(asThing); const i = all.findIndex((x) => x.uri === thing.uri);
    return i < 0 ? null : all[i + dir] || null;
  };
  const go = (dir) => {
    const next = near(dir); const to = next && asThing(next); if (!to) return;
    flight?.end(); flight = null; at = next.from || to.el || at; if (to.el) { to.el.scrollIntoView({ block: 'nearest' }); pressed = to.el; }
    dispatch('hoard-look', { uri: to.uri, el: to.el || null }); draw(to, null);
  };
  const leaveTo = (run, how) => () => { box.close(how); run(); };
  const row = (label, value) => (value ? el('div.d', null, el('span', null, label), el('span', { title: typeof value === 'string' ? value : null }, value)) : null);
  async function draw(next, data) {
    const mine = ++turn; const last = stop; stop = null; thing = next; shownAt = 0;
    // What the page already shows of it is painted at once, and what its app answers later only if it says something else.
    data = data || thing.preview || paintedIn(at, thing.uri) || null; const guess = data && data !== answer ? data : null; const old = panel.querySelector('.ver'); let slow = 0;
    const name = el('b.corta', null, thing.title || ''); const sub = el('span.t2.corta', { style: 'flex:0 1 auto' }); const kind = el('span', { style: 'display:contents' }, icon(thing.type || thing.kind)); const seg = el('div.h-seg.no-m', { hidden: true });
    const nav = (dir, label, ic) => el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': label, title: label, onpointerdown: noFocus, onclick: () => go(dir) }, icon(ic));
    const view = !data && old ? old : el('div.ver'); const card = el('aside.ficha');
    if (data) last?.(); else slow = setTimeout(() => { if (mine !== turn) return; last?.(); view.replaceChildren(el('div.espera', null, el('span.h-carga', null, t('loading')))); }, old ? 140 : 180);
    const button = (title, ic, run) => el('button.h-btn', { type: 'button', onclick: run }, icon(ic), title);
    const acts = el('div.acc', null, button(t('convert'), 'go', () => palette({ things: [thing] })), button('Faustus', 'faustus', leaveTo(() => askFaustus([thing]))), isOff('tray') ? null : button(t('tray'), 'tray', () => tray.add([thing])), canHear(thing) ? button(t('hear'), 'audio', () => listen([thing])) : null, button(t('open'), 'open', leaveTo(() => openThing(thing), 'open')), isOff('faults') || !window.__hoardWatch || !at?.isConnected ? null : el('button.h-btn.h-btn-i.mal', { type: 'button', 'aria-label': lang() === 'es' ? 'Está mal' : 'It is wrong', title: lang() === 'es' ? 'Está mal' : 'It is wrong', onclick: leaveTo(() => setTimeout(() => window.__hoardWatch.point({ el: at }), 260)) }, icon(WARN)));
    panel.replaceChildren(el('div.cab', null, kind, name, sub, el('span.crece'), seg, nav(-1, t('previous'), 'previous'), nav(1, t('next'), 'next'),
      el('button.h-btn.no-m', { type: 'button', onpointerdown: noFocus, onclick: leaveTo(() => askFaustus([thing])) }, t('ask')), el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': t('close'), title: 'Esc', onpointerdown: noFocus, onclick: () => box.close() }, icon('x'))), el('div.cuerpo', null, view, card), acts);
    panel.focus({ preventScroll: true });
    let one = null; let routes = []; let facts = []; let earlier = []; let type = thing.type;
    const paintCard = () => {
      if (mine !== turn) return;
      if (one && one.title && !thing.title) { thing.title = one.title; name.textContent = one.title; }
      if (one && one.summary && !sub.textContent) sub.textContent = inWords(one.summary);
      const from = one && one.made_from;
      card.replaceChildren(...[
        row(t('what'), both(one?.type_label) || typeName(type)), ...facts.map((f) => row(both(f.label), both(f.value))),
        row(t('app'), thing.app ? el('span', { style: 'display:inline-flex;align-items:center;gap:6px' }, mark(thing.app), appName(thing.app)) : ''), row(t('changed'), one?.updated ? when(one.updated) : ''),
        row(t('project'), one?.project?.title), row(t('from'), from ? from.title || appName((parse(from.uri) || {}).app) : ''),
        ...(one?.embedded_in?.length ? [el('h3', null, t('within')), ...one.embedded_in.slice(0, 6).map((x) => el('button.h-fila', { type: 'button', title: x.title, onclick: leaveTo(() => openThing({ uri: x.uri, title: x.title, app: x.app })) }, mark(x.app), el('span.h-crece', null, x.title), el('small', null, appName(x.app))))] : []),
        ...(earlier.length ? [el('h3', null, t('earlier')), ...earlier.slice(0, 5).map((v) => el('button.h-fila', { type: 'button', title: t('compare'), onclick: () => compareSince(thing, v) }, icon('compare'), el('span.h-crece', null, when(v.since)), v.title && v.title !== thing.title ? el('small', null, v.title) : null))] : []),
        ...(routes.length ? [el('h3', null, t('convert')), ...destinations(routes, [thing]).slice(0, 9).map((r) => el('button.h-fila', { type: 'button', title: [both(r.does), pathOf(r)].filter(Boolean).join('. '), onclick: () => take(r, [thing]) }, icon(r.to), el('span.h-crece', null, labelOf(r)), el('small', null, timeOf(r))))] : [])].filter(Boolean));
    };
    paintCard();
    if (thing.uri) { thingOf(thing.uri).then((x) => { one = x; paintCard(); }, () => {}); routesOf(thing.uri).then((r) => { routes = r; paintCard(); }, () => {}); earlierOf(thing.uri).then((v) => { earlier = v; if (v.length) paintCard(); }); }
    const put = (data) => {
      clearTimeout(slow); if (data.title) { thing.title = thing.title || data.title; name.textContent = thing.title; } type = data.type || type; kind.replaceChildren(icon(type || thing.kind));
      const blocks = data.blocks || []; const main = blocks.map((b, i) => [b, i]).filter(([b]) => b.as !== 'facts'); if (main.length) facts = blocks.filter((b) => b.as === 'facts').flatMap((b) => b.items || []);
      const show = (index) => {
        if (stop) stop(); else if (!guess) last?.(); panel.toggleAttribute('data-bajo', brief(blocks[index])); view.className = blocks[index]?.as === 'mesh' ? 'ver aire' : 'ver'; const frame = el('div', { style: 'position:relative;height:100%' }); view.replaceChildren(frame); view.scrollTop = 0; stop = paint(frame, { ...data, uri: thing.uri || data.uri }, { block: index });
        if (thing.found) { const { found } = thing; const now = stop; Promise.resolve(now.ready).then(() => { if (stop === now) lightFound(view, frame, found); }, () => {}); }
        [...seg.children].forEach((x) => x.setAttribute('aria-pressed', String(Number(x.dataset.i) === index)));
      };
      if (main.length > 1) { seg.hidden = false; seg.replaceChildren(...main.map(([b, i]) => el('button', { type: 'button', 'data-i': String(i), onpointerdown: noFocus, onclick: () => show(i) }, blockName(b)))); }
      show(main.length ? main[0][1] : 0); shownAt = performance.now(); paintCard();
    };
    try {
      if (data) put(data); if (data && !guess) return;
      const said = await previewOf(thing.uri); if (mine !== turn) return; if (!guess || JSON.stringify(said.blocks) !== JSON.stringify(guess.blocks)) put(said);
    } catch (error) { clearTimeout(slow); shownAt ||= performance.now(); if (mine === turn && !guess) view.replaceChildren(el('div.espera', null, el('span', null, error.status === 404 ? t('noPreview') : error.message || t('noPreview')))); }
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
    else if (key === 'enter' && !is('button,a')) { e.preventDefault(); if (!stop?.play?.()) leaveTo(() => openThing(thing), 'open')(); }
  };
  look = { close: box.close, show: (next, data, node) => { at = node || next.el || at; draw(next, data); }, get uri() { return thing.uri; }, next: () => go(1), previous: () => go(-1) };
  if (M && !M.still() && at) landed = new Promise((ok) => { setTimeout(ok, M.MOVE + 20); }); loadNames(); draw(thing, answer); const mine = look; Promise.all([styled, moving]).then(() => { if (look === mine) arrive(); });
  return look;
}
/** The words that found a thing, lit in what is seen of it, and the place that has most of them in sight. */
function lightFound(view, frame, found) {
  const words = new Set((found?.marks || []).map(([a, b]) => plain(found.text.slice(a, b)))); if (!words.size || !window.Highlight || !CSS.highlights || !frame.isConnected || !frame.shadowRoot) return;
  const hits = []; const walk = doc.createTreeWalker(frame.shadowRoot, NodeFilter.SHOW_TEXT); let length = 0;
  while (walk.nextNode() && hits.length < 400) {
    const node = walk.currentNode;
    for (const m of node.data.matchAll(/[\p{L}\p{N}]+/gu)) if (words.has(plain(m[0]))) { const range = doc.createRange(); range.setStart(node, m.index); range.setEnd(node, m.index + m[0].length); hits.push({ range, word: plain(m[0]), at: length + m.index }); }
    length += node.data.length;
  }
  if (!hits.length) return; CSS.highlights.set('hoard-found', new Highlight(...hits.map((h) => h.range)));
  let most = 0; let place = hits[0]; hits.forEach((h, i) => { const near = new Set(); for (let j = i; j < hits.length && hits[j].at < h.at + 260; j += 1) near.add(hits[j].word); if (near.size > most) { most = near.size; place = h; } });
  const v = view.getBoundingClientRect(); const r = place.range.getBoundingClientRect(); if (r.height && (r.top < v.top || r.bottom > v.bottom - 48)) view.scrollTop += r.top - v.top - view.clientHeight / 3;
}
/** Little to see: it gets a smaller window. */
const brief = (b) => !b || /^(audio|facts|link|place|colors)$/.test(b.as) || (b.as === 'text' && (b.text || '').length < 700 && (b.text || '').split('\n').length < 14) || (b.as === 'table' && (b.rows || []).length < 12);
const blockName = (b) => ({ image: ['Imagen', 'Image'], gallery: ['Imágenes', 'Images'], text: ['Texto', 'Text'], code: ['Código', 'Code'], table: ['Tabla', 'Table'], audio: ['Audio', 'Audio'], video: ['Vídeo', 'Video'], mesh: ['3D', '3D'], document: ['PDF', 'PDF'], colors: ['Colores', 'Colours'], link: ['Enlace', 'Link'], place: ['Lugar', 'Place'] }[b.as] || [b.as, b.as])[lang() === 'es' ? 0 : 1];
/** Take a route: at once, or after the data only the person knows. */
function take(route, things, into) {
  if ((route.asks || []).some((a) => a.required)) { pal?.close(); palette({ things, form: route, into }); return; }
  convert(things, { route: route.id, to: route.to, way: route, ...(into ? { into } : {}) });
}

// ------------------------------------------------------------------------------------------------------------ what can be done
// The Hub joins a sentence («imprimir el mapa de mi novela»), or a thing, with what every app declares, and answers with
// plans: what it does, with which thing of the person, through which apps (docs/commons/can.md).

const plansFor = (text, uri, signal, limit = 4) => ask('/api/can', { method: 'POST', body: { q: text, limit, ...(uri ? { uri } : {}) }, signal }).then((d) => (d.plans || []).filter((p) => p.sure).map((p) => ({ ...p, q: text })));
const appsIn = (p) => (p.apps || []).map((a) => names[a.id] || shortName(a.name) || appName(a.id)).join(', ');
/** Start a plan. Which thing, when it was not said, and what only the person knows are asked first. */
export async function begin(p, { things = null, into = p.into, args = null } = {}) {
  const list = things || (p.with ? [asThing(p.with)] : p.loose ? [asThing(p.loose)] : []); const asks = p.asks || [];
  if (p.q && p.key) { ask('/api/can/chose', { method: 'POST', body: { q: p.q, key: p.key } }).catch(() => {}); p = { ...p, q: '' }; }      // the next time it is said, this goes first
  if (p.act === 'convert') { const route = { id: p.id.replace(/^route:/, ''), to: p.gives, to_label: p.gives_label, does: p.does, asks }; take(route, list, into?.uri); return; }
  if (p.act === 'ask') { askFaustus(list, both(p.text || p.does)); return; }
  if (p.act === 'shortcut') { shortcut(p.id.replace(/^shortcuts:/, ''), list, p.does); return; }
  if (p.act === 'open') {
    const spot = p.places?.[list[0]?.uri] || p.path || p.uri || list[0]?.uri || '';                      // where it opens with that one
    if (!info.hub && spot.startsWith('#')) { location.hash = spot; return; }
    arrive(await ask('/api/can/start', { method: 'POST', body: { id: 'open', app: p.app, mode: openMode(), ...(spot.startsWith('hoard:') ? { uri: spot } : { path: spot }) } })); return;
  }
  args = args || p.args || null;                                              // what the sentence already said
  if (!args && asks.some((a) => a.required)) { palette({ things: list, form: { to_label: p.does, asks, submit: (more) => begin(p, { things: list, into, args: more }) } }); return; }
  const done = await ask('/api/can/start', { method: 'POST', body: { id: p.id, args: args || {}, ...(list[0]?.uri ? { uri: list[0].uri } : {}), ...(into ? { into: into.uri } : {}) } });
  if (done.url || done.open) goTo(done.url || done.open, { app: p.app });
  else toast(both(done.said || p.does), { iconName: 'ok', actions: done.undo?.path ? [{ title: t('undo'), run: () => ask(done.undo.path, { method: 'POST', body: done.undo.body }).catch(complain) }] : [] });
}
const whichOf = (p, list, put) => palette({ title: both(p.does), only: list.map((x) => ({ id: 'which:' + x.uri, title: x.title || x.uri, detail: x.app_name ? shortName(x.app_name) : appName(x.app), after: x.updated ? when(x.updated) : '', icon: x.type || x.kind, run: () => begin(p, put(x)) })) });
/** A plan as a row of the palette. {things}: it is for those; {group}: it goes under what one gets with it. */
function planRow(p, { things = null, group = null, dim = false } = {}) {
  const targets = p.targets && p.targets.length > 1 ? p.targets : null; const guess = !things && p.guessed && p.others?.length ? [p.with, ...p.others] : null;
  const run = targets ? () => whichOf(p, targets, (x) => ({ things, into: x })) : guess ? () => whichOf(p, guess, (x) => ({ things: [asThing(x)] })) : () => begin(p, { things });
  const words = lang() === 'es' ? { in: 'en', which: 'elegir cuál' } : { in: 'in', which: 'choose which' };
  const what = things ? '' : guess ? words.which : p.with?.title || p.loose?.url || p.loose?.text || ''; const where = targets ? '' : p.into?.title || '';
  const slow = p.act === 'convert' && p.time !== 'seconds' && !p.loose; const other = !things && !guess && p.others?.length ? [p.with, ...p.others] : null;
  const about = [[what, where && `${words.in} ${where}`].filter(Boolean).join(' '), p.act === 'mode' ? '' : p.act === 'ask' ? 'Faustus' : appsIn(p)].filter(Boolean).join(', ');
  return { id: `can:${p.id}:${p.into?.uri || ''}`, group: group || t('actions'), title: p.does, ...(what && !things ? { piece: { text: about } } : { detail: about }),      // with which thing, in sight under what it does
    after: p.act === 'convert' ? timeOf(p) : '', icon: p.act === 'ask' ? 'faustus' : p.into?.type || p.gives || p.with?.type || 'go', hint: (p.steps || []).map(both).join('. '), dim, plan: p,
    keywords: [allWords(p.gives_label), ALSO[bare(p.gives)], allWords(p.does), appsIn(p), 'convertir convert turn into pasar'].join(' '), run,
    ...(slow ? { alt: { title: { es: 'Esta noche', en: 'Tonight' }, run: () => tonight(things || [asThing(p.with)], both(p.does), { convert: { to: p.gives, route: p.id.replace(/^route:/, '') } }) } } : other ? { alt: { title: { es: 'Con otra', en: 'With another' }, run: () => whichOf(p, other, (x) => ({ things: [asThing(x)] })) } } : {}) };
}

// ------------------------------------------------------------------------------------------------------------ Ctrl K: the palette

const WARN = 'M8 2.500 14 13H2zM8 6.500v3M8 11.200v.1';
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
export function palette({ things = null, query = '', form = null, into = null, only = null, title = '' } = {}) {
  if (pal) { pal.close(); return null; }
  let on = only ? [] : things ? (Array.isArray(things) ? things : [things]).map(asThing).filter(Boolean) : selected();
  let plans = []; let goals = null; const spread = new Set();                     // what the sentence asks for, and what can be done with the thing
  const before = deepActive(); let controller = null; let timer = 0; let rows = []; let active = 0; let moved = false; let stepped = false; let asking = null; let routes = []; let apps = []; let formats = []; let earlier = []; let found = []; let spots = []; const fromProviders = new Map();
  const box = windowed('h-paleta', t('actions'), { onclose: () => { pal = null; controller?.abort(); clearTimeout(timer); if (before && before.isConnected && !look) before.focus?.({ preventScroll: true }); } });
  const { panel } = box;
  const input = el('input', { type: 'text', autocomplete: 'off', spellcheck: 'false', role: 'combobox', 'aria-expanded': 'true', 'aria-controls': 'lista' }); input.value = query;
  const head = el('div.pal-s'); const listing = el('div.pal-l', { id: 'lista', role: 'listbox' });
  // Hold Ctrl K, or the microphone, and talk: the same actions, said aloud (voice.js).
  let talking = false; const hold = async () => { if (talking || isOff('talk')) return; talking = true; let up = false; const lift = (e) => { if (['k', 'control', 'meta'].includes(e.key?.toLowerCase())) up = true; }; addEventListener('keyup', lift, true); const things = on; try { if (!(await canListen())) return; const v = await voice(); if (up) return; box.close(); v.talk({ hold: true, things }); } catch (error) { complain(error); } finally { talking = false; removeEventListener('keyup', lift, true); } };
  const micro = el('button.h-btn.h-btn-0.h-btn-i.micro', { type: 'button', hidden: true, 'data-hoard-talk': 'on', 'aria-label': t('talk'), title: t('talk') }, icon('mic')); const field = el('div.pal-e', null, input, micro);
  canListen().then(async (can) => { if (!can) return; const v = await voice(); micro.hidden = false; v.holds(micro, { start: (held) => { const things = on; if (pal) box.close(); v.talk({ hold: held, things }); }, end: () => v.talking()?.release(), cancel: () => v.talking()?.cancel() }); }).catch(() => {});
  const lead = () => on.find((x) => x.uri || x.path || x.url || x.text);
  const header = () => {
    input.placeholder = title || (on.length ? t('placeholder') : t('placeholderAll')); input.setAttribute('aria-label', input.placeholder); head.hidden = !on.length; if (!on.length) return;
    head.replaceChildren(icon(on[0].type || on[0].kind), el('span.corta', { style: 'color:var(--hoard-tinta)' }, on.length === 1 ? on[0].title || appName(on[0].app) : t('things', on.length)), on.length === 1 && on[0].app ? el('span', null, appName(on[0].app)) : on[0].from ? el('span.corta', null, both(on[0].from)) : '',
      el('button.h-btn.h-btn-0', { type: 'button', title: t('unselect'), 'aria-label': t('unselect'), onclick: () => drop() }, icon('x')));
  };
  const drop = () => { on = []; routes = []; formats = []; spots = []; earlier = []; goals = null; plans = []; header(); later(); render(); input.focus(); };
  const collect = () => {
    const text = input.value.trim(); const out = way ? [{ id: 'back', group: t('goto'), title: wayText(), detail: wayFrom(), icon: 'previous', keys: BACK_KEYS(), keywords: 'volver atras regresar anterior back return', weight: on.length ? -1 : 20, run: goBack }] : []; const one = on.length === 1 ? on[0] : null; const movable = on.filter((x) => x.uri || x.path || x.text || x.url);
    if (only) return only;
    const said = new Set(plans.map((p) => p.id + (p.into?.uri || '')));
    // Words that only name something («factura») ask for it: it goes first, and what can be done with it after.
    const asked = plain(text).split(/[^\p{L}\p{N}]+/u).filter((w) => w.length > 2); const first = !on.length && found[0] && !found[0].deep ? plain(allWords(found[0].title)) : '';
    const naming = asked.length > 0 && asked.every((w) => first.includes(w.replace(/e?s$/, '')));
    plans.forEach((p, i) => out.push({ ...planRow(p, { things: on.length && (!p.with || p.guessed || on.some((x) => x.uri === p.with.uri)) ? on : null }), always: true, weight: naming ? 6 - i : 62 - i * 3 }));
    // Two of the same kind are mostly there to be compared: it goes first.
    const pair = on.length === 2 && on.every((x) => x.uri || x.text) && { id: 'compare', title: t('compare'), detail: on.map((x) => x.title).filter(Boolean).join(', '), icon: 'compare', weight: 9, keywords: 'comparar diferencias cambios antes despues compare diff changes before after', run: () => compareThings(...on) };
    const sort = (x) => x.type || (x.kind ? `${x.app}/${x.kind}` : ''); const alike = pair && sort(on[0]) && sort(on[0]) === sort(on[1]); if (alike) out.push({ ...pair, group: lang() === 'es' ? 'Con las dos' : 'With both' });
    // Used first in each group; what was never tried behind it, in sight. The first few of each, and the rest at a press.
    for (const g of on.length && goals ? goals : []) {
      const used = g.plans.some((p) => p.used); const list = g.plans.filter((p) => !said.has(p.id + (p.into?.uri || ''))); const cut = text || spread.has(g.id) || list.length <= 5 ? list.length : 4;
      list.slice(0, cut).forEach((p) => out.push({ ...planRow(p, { things: on, group: g.name, dim: used && !p.used }), weight: 8 + Math.min(6, 2 * p.used) }));
      if (cut < list.length) out.push({ id: 'more:' + g.id, group: g.name, title: lang() === 'es' ? `${list.length - cut} más` : `${list.length - cut} more`, icon: 'down', dim: true, stay: true, run: () => spread.add(g.id) });
    }
    for (const r of on.length && !goals ? destinations(routes, on) : []) out.push({ id: 'to:' + r.id, group: t('convert'), title: labelOf(r), detail: pathOf(r), after: timeOf(r), icon: r.to, hint: both(r.does), weight: 8, keywords: [allWords(r.to_label), ALSO[bare(r.to)], allWords(r.does), 'convertir convert turn into pasar'].join(' '),
      run: () => take(r, on), alt: { title: { es: 'Esta noche', en: 'Tonight' }, run: () => tonight(on, `${t('convert')}: ${labelOf(r)}. ${both(r.does)}`, { convert: { to: r.to, route: r.id }, way: r }) } });
    out.push(...actionRows(on));
    for (const p of on.length ? spots : []) out.push({ id: 'into:' + p.uri, group: t('add'), title: p.title, detail: [appName(p.app), both(p.route.does)].filter(Boolean).join(', '), icon: p.type, hint: both(p.route.does), weight: 3, keywords: [allWords(p.route.does), ALSO[bare(p.type)], 'anadir meter add into'].join(' '), run: () => take(p.route, on, p.uri) });
    if (on.length) out.push(
      one && (one.uri || one.preview) && { id: 'look', title: t('look'), icon: 'eye', keys: t('space'), keywords: 'ver vista previa mirar preview look view', run: () => preview(one) },
      one && one.uri && !one.page && { id: 'open', title: one.app && one.app !== info.app ? t('openIn', appName(one.app)) : t('open'), icon: 'open', keywords: 'abrir ir open go', run: () => openThing(one) },
      !alike && pair,
      one && one.uri && earlier.length > 0 && { id: 'changed', title: t('changedIn'), detail: t('since', when(earlier[0].since)), icon: 'compare', keywords: 'comparar diferencias cambios antes version anterior historia compare diff changes before earlier history', run: () => compareSince(one, earlier[0]) },
      ...(one && (one.uri || one.text) ? held.map(heldThing).filter((x) => (x.uri || x.text) && x.uri !== one.uri).slice(0, 4).map((x) => ({ id: 'compare:' + x.tray, title: t('compareWith', x.title || appName(x.app)), icon: 'compare', keywords: 'comparar diferencias bandeja compare diff tray', quiet: true, run: () => compareThings(x, one) })) : []),
      { id: 'ask', title: t('ask'), icon: 'faustus', keywords: 'preguntar chat ayuda ask help agente', run: () => askFaustus(on, '') },
      movable.some((x) => x.uri || g.prepare) && { id: 'night', title: t('tonight'), icon: 'moon', keywords: 'noche turno terminar acabar night later finish luego', run: () => tonight(on) },
      movable.some((x) => canHear(x, one ? formats : [])) && { id: 'listen', title: t('hear'), icon: 'audio', keywords: 'escuchar oir audio podcast leer voz alta camino lista viaje luego listen later hear read aloud road', run: () => listen(movable) },
      movable.length > 0 && !isOff('tray') && !on[0].tray && { id: 'tray', title: t('toTray'), icon: 'tray', keywords: 'bandeja guardar llevar mover tray keep carry move', run: () => tray.add(on) },
      one && one.uri && { id: 'copy', title: t('copy'), icon: 'copy', keywords: 'copiar enlace direccion copy link address', run: () => copy(one.uri) },
      ...(one ? formats.map((f) => ({ id: 'save:' + f, title: t('save', nameOf(f)), icon: 'save', keywords: `guardar descargar exportar bajar save download export ${f} ${ALSO[bare(f)] || ''}`, weight: -4, quiet: true, run: () => saveAs(one, f) })) : []));
    const listed = new Set(found.map((r) => r.uri)); for (const list of fromProviders.values()) out.push(...list.filter((r) => !(r.thing?.uri && listed.has(r.thing.uri)) && !out.some((o) => o?.plan?.act === 'shortcut' && r.id === 'shortcut:' + o.plan.id.replace(/^shortcuts:/, ''))));
    for (const a of apps) if (a.id !== info.app) out.push({ id: 'app-' + a.id, group: t('goto'), title: shortName(a.name), icon: mark(a.id), detail: both(a.tagline || a.short || ''), keywords: `${a.id} ${allWords(a.description || '')} app`, weight: -2, quiet: on.length > 0, run: () => openApp(a.id) });
    out.push(...found);
    if (text && !text.startsWith('>')) out.push({ id: 'ask-text', title: t('askQ', text), icon: 'faustus', always: true, weight: /^¿|\?$/.test(text) ? 60 : -90, run: () => askFaustus(on, text) }, on.some((x) => x.uri || g.prepare) && { id: 'night-text', title: t('tonightQ', text), icon: 'moon', always: true, weight: -91, run: () => tonight(on, text) });
    return out.filter(Boolean);
  };
  const rank = (row, words, whole) => {
    if (row.always) return row.weight < -50 ? 1 + (100 + row.weight) / 100 : 20 + (row.weight || 0);
    const title = plain(allWords(row.title)); const more = ' ' + plain([title, allWords(row.detail), allWords(row.keywords), allWords(row.group)].join(' ')); let score = 0;
    for (const w of words) { const hit = title.startsWith(w) ? 60 : (' ' + title).includes(' ' + w) ? 42 : more.includes(' ' + w) ? 22 : w.length > 2 && more.includes(w) ? 8 : 0; if (!hit) return 0; score += hit; }
    const said = title === whole ? 40 : on.length && words.length > 1 && (' ' + title + ' ').includes(' ' + whole + ' ') ? 30 : 0;      // with a thing in front, what an action is called goes before what is only found
    return score / words.length + said + (row.weight || 0) + 20;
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
  const line2 = (r, i) => el('div.h-fila' + (r.piece ? '.dos' : ''), { role: 'option', id: 'o' + i, title: r.hint || null, 'data-peligro': r.danger ? '' : null, onpointermove: (e) => { if (active !== i && (e.movementX || e.movementY)) { active = i; moved = true; marker(true); } }, onclick: () => pick(i) },
    r.icon instanceof Element ? r.icon.cloneNode(true) : icon(r.icon || 'go'), el('b', { style: r.dim ? 'color:var(--hoard-tinta-2);font-weight:400' : null }, both(r.title)), el('span.tras', null, both(r.detail || '')), r.after ? el('small', null, r.after) : null, r.badge ? el('span.h-ins', null, both(r.badge)) : null, r.alt?.title ? el('button.h-btn.h-btn-0.otra', { type: 'button', tabindex: '-1', title: r.alt.keys || `${lang() === 'es' ? 'Mayús' : 'Shift'} ${t('enter')}`, onclick: (e) => { e.stopPropagation(); pick(i, true); } }, both(r.alt.title)) : null, r.keys ? el('span.h-tecl', null, r.keys) : el('span.h-tecl.intro', null, t('enter')), r.piece ? passage(r.piece) : null);
  function marker(quiet) { [...listing.querySelectorAll('.h-fila')].forEach((x, i) => { x.setAttribute('aria-selected', String(i === active)); if (i === active && !quiet) x.scrollIntoView({ block: 'nearest' }); }); input.setAttribute('aria-activedescendant', rows.length ? 'o' + active : ''); }
  const act = (run) => { box.close(); try { Promise.resolve(run()).catch(complain); } catch (error) { complain(error); } };
  const back = () => { if (asking) { asking.replaceWith(listing); asking = null; } input.hidden = false; input.focus(); render(); };
  const pick = (i, other = false) => {
    const r = rows[i]; if (!r) return; if (r.stay) { r.run(); render(); input.focus(); return; } const run = other && r.alt ? r.alt.run : r.run; if (!r.confirm) { act(run); return; }
    asking = el('div.pide', null, el('b', null, both(r.confirm)), el('div.h-pie', null, el('button.h-btn', { type: 'button', onclick: back }, t('cancel')), el('button.h-btn' + (r.danger ? '.h-btn-x.h-lleno' : '.h-btn-1'), { type: 'button', onclick: () => act(run) }, both(r.confirmLabel || r.title)))); listing.replaceWith(asking); asking.querySelector('.h-pie').lastChild.focus();
  };
  const showForm = (route) => {
    const fields = (route.asks || []).map((a) => el('label.h-dato', null, el('span', null, both(a.label) || a.arg), a.options ? el('select.h-sel', { name: a.arg }, a.options.map((o) => el('option', { value: String(o.value ?? o) }, both(o.label ?? o)))) : el('input.h-campo', { name: a.arg, type: a.type === 'number' ? 'number' : 'text', required: Boolean(a.required) })));
    const f = el('form.pide', { onsubmit: (e) => { e.preventDefault(); const args = Object.fromEntries([...new FormData(f)].filter(([, v]) => v !== '')); act(() => (route.submit ? route.submit(args) : convert(on, { route: route.id, to: route.to, args, ...(into ? { into } : {}) }))); } }, el('b', null, labelOf(route)), both(route.does) ? el('span.t2', null, both(route.does)) : null, ...fields, el('div.h-pie', null, el('button.h-btn', { type: 'button', onclick: () => (form ? box.close() : back()) }, form ? t('cancel') : t('back')), el('button.h-btn.h-btn-1', { type: 'submit' }, t('answer'))));
    input.hidden = true; listing.replaceWith(f); asking = f; f.querySelector('.h-campo,.h-sel')?.focus();
  };
  const nameOf = (f) => { const [a, b] = f.split('/'); return b ? b.toUpperCase() : typeName(a); };
  const foundRow = (x, detail, updated, more) => ({ id: 'thing:' + x.uri, uri: x.uri, group: t('found'), title: x.title || x.uri, detail: [appName(x.app), inWords(detail)].filter(Boolean).join(', '), after: updated ? when(updated) : '', icon: x.type || x.kind, always: true, weight: 0,
    run: () => openThing(x), alt: { title: t('look'), keys: t('space'), run: () => preview(x) }, thing: x, ...more });
  /** The passage that answers, on one line, its found words lit and in sight. */
  const passage = ({ text, marks = [], before, after }) => {
    let from = 0; if ((marks[0]?.[0] || 0) > 48) { from = text.lastIndexOf(' ', marks[0][0] - 28) + 1; }
    const out = [before || from ? '…' : '']; let at = from;
    for (const [a, b] of marks) if (a >= at) { out.push(text.slice(at, a), el('mark', null, text.slice(a, b))); at = b; }
    return el('span.trozo', null, ...out, text.slice(at) + (after ? '…' : ''));
  };
  /** What has to be asked for: the page's providers, the family's things and, a little later, everything else it holds. */
  function later() {
    if (only) return; controller?.abort(); const mine = new AbortController(); controller = mine; const text = input.value.trim(); let open = 1;
    const settle = () => { open -= 1; if (!open && controller === mine) { controller = null; render(); if (!timer) go(); } };
    const load = (promise, put) => { open += 1; Promise.resolve(promise).then((v) => { if (controller === mine) { put(v); render(); } }).catch(() => {}).finally(settle); };
    const from = lead(); const many = text.length >= 2;
    if (from) load(ask(`/api/materials/places?limit=${many ? 8 : 5}&${from.uri ? 'uri=' + q(from.uri) : 'from=' + q(from.type || (from.url ? 'link/url' : 'text/plain'))}${many ? '&q=' + q(text) : ''}`, { signal: mine.signal }), (d) => { const more = d.places || []; spots = many ? [...more, ...spots.filter((x) => !more.some((y) => y.uri === x.uri))] : more; });
    for (const [id, source] of providers) load((async () => source(text, on, mine.signal))(), (v) => fromProviders.set(id, (v || []).map((r, i) => ({ weight: 4, id: `${id}:${i}`, ...r }))));
    if (text.length >= 4) load(plansFor(text, on.length === 1 ? on[0].uri : '', mine.signal), (list) => { plans = list; }); else plans = [];
    if (text.length >= 2) {
      const find = () => ask('/api/find', { method: 'POST', body: { q: text, limit: 8 }, signal: mine.signal }).catch((error) => { if (error.status === 404) return ask(`/api/things?limit=8&q=${q(text)}`, { signal: mine.signal }); throw error; });
      const put = (d) => {
        lastFound = { q: text, uris: (d.things || []).map((x) => x.uri), at: Date.now() };
        const list = (d.things || []).map((x, i) => foundRow(asThing(x), x.summary, x.updated, { weight: d.named && !i ? 66 : Math.round((x.score || 0) * 20), ...(x.found?.text ? { piece: x.found } : {}) })); found = [...list, ...found.filter((r) => r.deep && !list.some((x) => x.uri === r.uri))];
        if (d.meaning === 'loading' && !put.again) { put.again = true; load(new Promise((resolve) => { setTimeout(resolve, 1000); }).then(() => (mine.signal.aborted ? d : find())), put); }
        // Little found: what no list has reached yet is asked to each app's own search.
        if (list.length < 3 && !put.deep && !isOff('search')) { put.deep = true; load(ask('/api/search', { method: 'POST', body: { q: text, limit: 6 }, signal: mine.signal }), (deep) => {
          const seen = new Set(found.map((r) => r.uri)); const hits = (deep.groups || []).flatMap((x) => (x.results || []).slice(0, 5)).map((h) => ({ ...h, uri: h.uri || h.ref })).filter((h) => h.uri && parse(h.uri) && !seen.has(h.uri) && seen.add(h.uri));
          found = [...found, ...hits.slice(0, 12).map((h) => ({ ...foundRow(asThing({ uri: h.uri, title: h.title }), h.snippet), deep: true, weight: -5 }))];
        }); }
      };
      load(find(), put);
    } else found = [];
    settle();
  }
  /** Enter came before the answer to what is written: it waits for it, a second at most. Still nothing then, it is left for the person to see: Enter again does the first row. */
  let hurry = 0; let waited = false; const lone = () => !rows[active] || (rows[active].always && !rows[active].thing);
  const go = (late) => { if (!hurry) return; clearTimeout(hurry); hurry = 0; if (late && lone()) { waited = true; return; } if (pal) pick(active); };
  input.addEventListener('input', () => { clearTimeout(hurry); hurry = 0; waited = moved = stepped = false; found = found.filter(() => false); plans = []; render(); clearTimeout(timer); timer = setTimeout(() => { timer = 0; later(); }, 80); });
  box.key = (e) => {
    const key = e.key.toLowerCase(); if ((e.ctrlKey || e.metaKey) && key === 'k') { e.preventDefault(); if (!e.repeat) box.close(); else if (!input.value && !asking) hold(); return; } if (asking || e.isComposing) return;
    if (key === 'arrowdown' || key === 'arrowup') { e.preventDefault(); moved = stepped = true; if (rows.length) active = (active + (key === 'arrowdown' ? 1 : -1) + rows.length) % rows.length; marker(); }
    else if ((key === 'home' || key === 'end') && (e.ctrlKey || e.metaKey)) { e.preventDefault(); moved = stepped = true; if (rows.length) active = key === 'home' ? 0 : rows.length - 1; marker(); }
    else if (key === 'tab') { e.preventDefault(); const starts = rows.map((r, i) => (i === 0 || groupOf(rows[i - 1]) !== groupOf(r) ? i : -1)).filter((i) => i >= 0); if (!starts.length) return; const now = starts.filter((i) => i <= active).length - 1; active = starts[(now + (e.shiftKey ? -1 : 1) + starts.length) % starts.length]; moved = true; marker(); }
    else if (key === 'enter') { e.preventDefault(); if (e.repeat || hurry) return; if (!moved && !e.shiftKey && input.value.trim().length >= 2 && !waited && (timer || controller) && lone()) hurry = setTimeout(() => go(true), 1000); else pick(active, e.shiftKey); }
    else if (key === ' ' && !input.value && !stepped && on.length === 1 && !e.altKey) { e.preventDefault(); if (!e.repeat) preview(on[0]); }                    // nothing written yet: Space looks at what is in front
    else if (key === ' ' && (e.altKey || stepped) && rows[active]?.thing) { e.preventDefault(); if (!e.repeat) preview(rows[active].thing); }              // the arrows left the text: Space looks
    else if (key === 'backspace' && !input.value && on.length) drop();
    else if (e.target !== input && key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) input.focus();
  };
  box.escape = () => { if (asking && !form) { back(); return true; } return false; };
  panel.append(head, field, listing); header(); render(); input.focus(); input.select();
  /** What can be done with what is in front, asked for once it is known. */
  const learn = () => {
    const one = lead(); const mine = on; const put = (does) => (v) => { if (on === mine) { does(v); header(); render(); } };
    if (one && one.uri) {
      routesOf(one.uri).then(put((r) => { routes = r; }), () => {});
      ask('/api/can?uri=' + q(one.uri)).then(put((d) => { if (d.groups?.length) goals = d.groups; }), () => {});     // an older Hub does not say: the routes stay
      if (on.length === 1) thingOf(one.uri).then(put((x) => { formats = x.formats || []; one.title = one.title || x.title; one.type = one.type || x.type; }), () => {});
      if (on.length === 1) earlierOf(one.uri).then(put((v) => { earlier = v; }), () => {});
    } else if (one) ask('/api/materials/routes?from=' + q(one.type || (one.url ? 'link/url' : 'text/plain'))).then(put((d) => { routes = d.routes || []; }), () => {});
  };
  /** Something else comes in front while it is open: what is written stays, and the first row is the first again. */
  const receive = (list) => { on = (list || []).map(asThing).filter(Boolean); routes = []; formats = []; earlier = []; goals = null; plans = []; if (!stepped) { active = 0; moved = false; } header(); render(); learn(); later(); };
  pal = { close: box.close, input, take: receive, things: () => on };
  if (form) { showForm(form); return pal; }
  if (only) return pal;
  loadNames().then((list) => { apps = list; if (pal) { header(); render(); } });
  learn();
  later(); ask('/api/find').catch(() => {});                              // the model of meaning is ready by the time there are words
  return pal;
}
async function saveAs(thing, type) { await ready; const a = el('a', { href: `${info.hub}/api/things/material?raw=1&uri=${q(thing.uri)}&type=${q(type)}`, download: '' }); layer().append(a); a.click(); a.remove(); }

// ------------------------------------------------------------------------------------------------------------ the tray

let held = []; let trayBox = null; let trayOpen = false; let dragging = null; let glow = 0; let rev = '';
const trayPost = (what, body = {}) => ask('/api/tray/' + what, { method: 'POST', body }).then((d) => { rev = d.rev || ''; setTray(d.items || []); return d; });
export const tray = {
  items: () => held.map((x) => ({ ...x })),
  async refresh() { try { const d = await ask('/api/tray' + (rev ? '?rev=' + q(rev) : '')); if (!d.same) { rev = d.rev || ''; setTray(d.items || []); } else soon(); } catch { /* the Hub is off: asked again when the pointer comes back */ } return tray.items(); },
  async add(things) {
    let list = (Array.isArray(things) ? things : [things]).map(asThing).filter((x) => x && !(x.tray && !x.uri));
    // What is seen of each thing sets off from where it is. It is not moved: a copy of its picture travels to the place it now has below.
    const setOff = M && !M.still() ? list.slice(0, 6).map((x) => { const picture = M.pictureIn(look && x.uri === look.uri ? null : x.el); const r = picture && M.boxOf(picture); if (x.uri && r) lately.set(x.uri, paintedIn(picture)); return r ? { uri: x.uri, flight: null, picture, r } : null; }).filter(Boolean) : [];
    if (list.length) try { list = await prepared(list, 'tray'); await trayPost('add', { items: list.map(({ uri, title, type, text, url, path }) => ({ uri, title, type, text, url, path })) }); flash(); setOff.forEach(carry); } catch (error) { complain(error); }
    return tray.items();
  },
  async addFiles(files) {
    files = [...files]; const paths = realPaths(files);              // what is on this computer's disk stays where it is: the Hub reads it there
    for (const [i, file] of files.entries()) try { if (paths[i]) { await trayPost('add', { items: [{ path: paths[i], title: file.name }] }); continue; } const data = await new Promise((resolve, reject) => { const r = new FileReader(); r.onload = () => resolve(String(r.result).split(',')[1] || ''); r.onerror = () => reject(r.error); r.readAsDataURL(file); }); await trayPost('file', { name: file.name, type: file.type, data }); } catch (error) { complain(error); }
    flash(); return tray.items();
  },
  remove: (id) => trayPost('remove', { id }).catch(complain),
  async clear() { const n = held.length; if (!n) return; try { await trayPost('clear'); toast(`${t('tray')}: ${t('things', n)}`, { iconName: 'trash', actions: [{ title: t('undo'), run: () => trayPost('undo').catch(complain) }] }); } catch (error) { complain(error); } },
  open() { clearTimeout(glow); trayOpen = true; drawTray(); },
  close() {
    clearTimeout(glow); trayOpen = false; if (!M || M.still() || dragging || !trayBox?.classList.contains('abierta')) { drawTray(); return; }
    const down = trayBox.animate({ translate: '0px 68px' }, { duration: M.CLOSE, easing: 'cubic-bezier(.4,0,.7,.4)', fill: 'forwards' }); down.onfinish = () => { down.cancel(); drawTray(); };
  },
};
/** The window tells where a dropped file is (`hoardWindow.pathsOf`); what a program only lent for the drop has no lasting place. */
function realPaths(files) { try { const list = (g.pathsOf || window.hoardWindow?.pathsOf)?.(files) || []; return list.map((p) => (p && !/[\\/](appdata[\\/]local[\\/]temp|temporary internet files|inetcache)[\\/]|^\/tmp\//i.test(p) ? p : '')); } catch { return []; } }
/** The previews of what has just been left, so its place below is painted when it lands. */
const lately = new Map();
/** Once the tray has its place for it, the picture goes there and becomes it. */
function carry({ uri, picture, r }) {
  const item = held.find((x) => x.uri === uri); const place = item && trayBox?.querySelector(`[data-id="${CSS.escape(item.id)}"] .mm`); const b = place && place.getBoundingClientRect(); if (!b || !b.width || !picture.isConnected) return;
  const sliding = parseFloat((getComputedStyle(trayBox).translate || '').split(' ')[1]) || 0; const to = new DOMRect(b.left, b.top - sliding, b.width, b.height);
  place.style.opacity = '0'; const flight = M.fly(picture, M.boxOf(picture) || r, to, { layer: raiz }); flight.to(to, { ms: 230, then: () => { place.style.opacity = ''; flight.node.animate({ opacity: 0 }, { duration: 60, fill: 'forwards' }).onfinish = flight.end; setTimeout(flight.end, 120); } });
}
/** The jobs put away in the bottom edge: {handle} by its bar. Pressing one brings its notice back. */
const folded = new Map();
function foldJob(handle) {
  if (handle.folded) folded.set(handle, el('button.asa.marcha', { type: 'button', title: handle.node.querySelector('.corta')?.textContent || t('working'), 'aria-label': handle.node.querySelector('.corta')?.textContent || t('working'), onclick: () => handle.unfold() }, handle.bar, handle.time)); else folded.delete(handle);
  drawTray(); return folded.get(handle) || null;
}
let channel = null; try { channel = new BroadcastChannel('hoard-tray'); channel.onmessage = () => tray.refresh(); } catch { /* one window */ }
// What has just been left is still being read: it is asked again until it says where it would go.
let reading = 0;
function soon() { clearTimeout(reading); if (!doc.hidden && held.some((x) => !x.uri && !x.goes && Date.now() / 1000 - x.added < 12)) reading = setTimeout(() => tray.refresh(), 800); }
function setTray(items) { const same = JSON.stringify(items) === JSON.stringify(held); held = items; soon(); if (same) return; channel?.postMessage(1); dispatch('hoard-tray', { items: tray.items() }); drawTray(); }
function flash() { trayOpen = true; drawTray(); clearTimeout(glow); glow = setTimeout(() => { if (!trayBox?.matches(':hover,:focus-within') && !dragging) tray.close(); }, 2600); }
const heldThing = (item) => ({ ...(item.uri ? asThing({ uri: item.uri, title: item.title, type: item.type }) : { title: item.title || '', type: item.type || '', app: '', text: item.text, url: item.url, path: item.path }), tray: item.id, ...(item.preview ? { preview: prefixed(item.preview) } : {}) });
/** On a phone the folded tray stands on the app's own bar of destinations, not over it. */
function above() {
  if (!coarse() || getComputedStyle(root).getPropertyValue('--hoard-tray-bottom').trim()) return ''; // a page may say where it stands
  for (const node of doc.elementsFromPoint(Math.min(60, innerWidth / 4), innerHeight - 6)) {
    if (node === host || !node.closest) continue; const bar = node.closest('nav,footer,[role=navigation],[role=toolbar],[role=tablist]'); const r = bar && bar.getBoundingClientRect();
    if (r && r.height < 120 && r.bottom >= innerHeight - 2 && r.width > innerWidth * 0.7) return Math.round(innerHeight - r.top) + 'px';
  }
  return '';
}
/** What floats keeps its room: the end of the list scrolls out from under the tray (the button of Faustus does the same in copilot_launcher.py). */
let resting = null; let room = null;
function reserve(r) {
  let n = r ? doc.elementsFromPoint(r.left + r.width / 2, r.top + r.height / 2).find((x) => x !== host) : null;
  while (n && n !== doc.body && n !== root && !/auto|scroll/.test(getComputedStyle(n).overflowY)) n = n.parentElement; if (n === root) n = doc.body;
  if (n && (n.localName === 'textarea' || (!n.hasAttribute('data-hoard-rest') && !/^(none|normal)$/.test(getComputedStyle(n, '::after').content)))) n = null;
  if (resting && resting !== n) { resting.removeAttribute('data-hoard-rest'); resting.style.removeProperty('--hoard-rest'); } resting = n; if (!n) return;
  if (!room) { room = new CSSStyleSheet(); room.replaceSync('[data-hoard-rest]::after{content:"";display:block;flex:none;grid-column:1/-1;width:1px;height:var(--hoard-rest,0px);pointer-events:none}'); doc.adoptedStyleSheets = [...doc.adoptedStyleSheets, room]; }
  n.style.setProperty('--hoard-rest', `${Math.max(0, Math.round((n === doc.body ? innerHeight : Math.min(innerHeight, n.getBoundingClientRect().bottom)) - r.top + 10))}px`); n.setAttribute('data-hoard-rest', '');
}
/** On a phone the folded tray goes with the button of Faustus, on the same line and beside it. */
function join(open) {
  const key = coarse() && !open ? [...doc.querySelectorAll('.hoard-copilot-toggle')].find((b) => b.getClientRects().length) : null; const at = key?.getBoundingClientRect(); const on = Boolean(at && trayBox);
  for (const b of doc.querySelectorAll('.hoard-copilot-toggle')) b.toggleAttribute('data-joined', on && b === key); if (!trayBox) { reserve(null); return; }
  trayBox.toggleAttribute('data-junta', on); trayBox.style.setProperty('--sobre', above() || '0px'); if (on) { trayBox.style.setProperty('--junta-x', `${Math.round(innerWidth - at.left)}px`); trayBox.style.setProperty('--junta-y', `${Math.round(innerHeight - at.bottom)}px`); }
  reserve(coarse() && !open && !on ? trayBox.getBoundingClientRect() : null);
}
const rejoin = () => { if (trayBox) join(trayBox.classList.contains('abierta')); }; addEventListener('hoard:copilot-rest', rejoin); for (const type of ['hashchange', 'popstate', 'resize']) addEventListener(type, () => setTimeout(rejoin, 500));
function drawTray() {
  const wanted = !isOff('tray') && !isOff('trayUI') && (held.length > 0 || dragging || folded.size > 0);
  raiz?.style.setProperty('--sube-vuelta', !wanted ? '0px' : trayOpen || dragging ? '100px' : '44px');
  if (!wanted) { trayBox?.remove(); trayBox = null; join(false); toasts?.style.removeProperty('--sube'); return; }
  layer(); if (!trayBox) { trayBox = el('div.bandeja.h-suelto', { role: 'region', 'aria-label': t('tray') }); raiz.append(trayBox); wireTray(trayBox); }
  const open = (trayOpen && (held.length > 0 || !folded.size)) || Boolean(dragging); const was = trayBox.classList.contains('abierta'); trayBox.classList.toggle('abierta', open); join(open); toasts.style.setProperty('--sube', open ? '92px' : '26px');
  if (open !== was && M && !M.still()) { for (const a of trayBox.getAnimations()) a.cancel(); if (open) trayBox.animate([{ translate: '0px 68px' }, { translate: '0px 0px' }], { duration: M.MOVE, easing: M.CURVE }); }
  if (!open) { trayBox.replaceChildren(...[held.length ? el('button.asa', { type: 'button', 'aria-expanded': 'false', onclick: () => tray.open() }, icon('tray'), t('tray'), el('span.t3', null, String(held.length))) : null, ...folded.values()].filter(Boolean)); return; }
  const had = new Map([...trayBox.querySelectorAll('.pz')].map((n) => [n.dataset.k, n])); const pieces = held.map((item) => had.get(faceOf(item)) || piece(item));
  const put = () => trayBox.replaceChildren(el('div.cosas', null, pieces.length ? pieces : el('div.suelta', null, icon('tray'), t('drop'))), el('div.lado', null, el('button.h-btn.h-btn-0.h-btn-i.h-btn-s', { type: 'button', title: t('fold'), 'aria-label': t('fold'), onclick: () => tray.close() }, icon('down')), held.length ? el('button.h-btn.h-btn-0.h-btn-i.h-btn-s', { type: 'button', title: t('clear'), 'aria-label': t('clear'), onclick: () => tray.clear() }, icon('trash')) : null));
  if (was && M) M.flip(() => [...trayBox.querySelectorAll('.pz')], put, { ms: M.CLOSE, born: true }); else put();
}
/** What a piece looks like: when it changes (it says where it goes, it has become a thing) it is drawn again. */
const faceOf = (item) => [item.id, item.uri, item.goes?.app, item.goes?.placing].join('|');
function piece(item) {
  const thing = heldThing(item); const mini = el('hoard-preview', { small: true, fill: true, style: 'display:block;width:100%;height:100%' });
  const known = thing.preview || lately.get(thing.uri); if (known) mini.data = known; else mini.setAttribute('uri', thing.uri || '');
  const at = (id) => trayBox?.querySelector(`[data-id="${CSS.escape(id)}"]`) || null;
  const view = () => preview(thing, { from: node, step: (() => { let i = held.findIndex((x) => x.id === item.id); return (dir) => { const next = held[i + dir]; if (!next) return null; i += dir; return { ...heldThing(next), from: at(next.id) }; }; })() });
  const node = el('div.pz', { tabindex: '0', role: 'button', 'data-id': item.id, 'data-k': faceOf(item), title: item.title || '', draggable: 'true', ondblclick: () => openThing(thing), onclick: (e) => { if (e.target.closest('.qt,.va')) return; if (coarse()) view(); else node.focus(); },
    oncontextmenu: (e) => { e.preventDefault(); palette({ things: [thing] }); },
    onkeydown: (e) => {
      const key = e.key.toLowerCase(); if (e.target.closest('.qt,.va')) return; let took = true;
      if (key === ' ') view(); else if (key === 'delete' || key === 'backspace') tray.remove(item.id); else if (key === 'enter') openThing(thing); else if ((e.ctrlKey || e.metaKey) && key === 'k') palette({ things: [thing] });
      else if (key === 'arrowright' || key === 'arrowleft') (key === 'arrowright' ? node.nextElementSibling : node.previousElementSibling)?.focus(); else if (key === 'escape') tray.close(); else took = false;
      if (took) { e.preventDefault(); e.stopPropagation(); }
    } }, el('div.mm', null, mini), el('div.nm', null, thing.app ? mark(thing.app) : null, el('span.corta', null, item.title || typeName(item.type))), goesTo(item), el('button.qt', { type: 'button', 'aria-label': t('remove'), title: t('remove'), onclick: () => tray.remove(item.id) }, icon('x')));
  node.addEventListener('pointerdown', () => learnFile(thing.uri)); node.addEventListener('dragstart', (e) => { e.stopPropagation(); startDrag(e, [thing]); });
  return node;
}
/** A loose piece says where it would go (`goes`, from the Hub's capture door): one touch takes it there. */
function goesTo(item) {
  const to = item.goes; if (!to?.app || item.uri) return null; const label = to.label?.[lang()] || to.app_name;
  const go = async (e) => {
    e.stopPropagation(); e.currentTarget.disabled = true;
    try {
      const { entry } = await ask('/api/capture/place', { method: 'POST', body: { id: to.entry, wait: 15 } }); const got = (entry?.placed || []).find((p) => p.state === 'done');
      if (got) toast(`${item.title || label}: ${got.app_name}`, { iconName: 'ok', actions: [...(got.uri ? [{ title: t('open'), run: () => openThing(asThing({ uri: got.uri, title: got.title })) }] : []), { title: t('undo'), run: () => ask('/api/capture/undo', { method: 'POST', body: { id: to.entry } }).then(() => tray.refresh()).catch(complain) }] });
      else if (entry?.error || entry?.ask) complain(new Error(entry.error || entry.ask.text[lang()]));
    } catch (error) { complain(error); }
    tray.refresh();
  };
  return el('button.va', { type: 'button', title: label, 'aria-label': label, disabled: to.placing ? '' : null, onclick: go, ondblclick: (e) => e.stopPropagation() }, mark(to.app), el('span.corta', null, to.app_name));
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

// ------------------------------------------------------------------------------------------------------------ the way back

const pageHere = () => location.pathname + location.search + location.hash;
/** A selector that finds the same box again after the page has been loaded once more. */
function pathTo(node) {
  const steps = [];
  for (let n = node; n && n !== doc.body && n !== root && steps.length < 12; n = n.parentElement) {
    if (n.id && !/\d{4}/.test(n.id)) { steps.unshift('#' + CSS.escape(n.id)); return steps.join('>'); }
    steps.unshift(`${n.localName}:nth-child(${[...(n.parentElement?.children || [])].indexOf(n) + 1})`);
  }
  return 'body>' + steps.join('>');
}
function headline() {
  const name = plain(pageName()); const own = (x) => { const w = plain(x); return !w || w === name || w === plain(info.name) || w === info.app; };
  return String(doc.title || '').split(/\s+[·|—–-]\s+/).filter((x) => !own(x))[0] || (doc.querySelector('main h1,h1')?.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 120);
}
/** Where the person is: what whoever opens something sends with it, so that there is a way back. `from` is what was pressed. */
export function here(from = null) {
  const at = from instanceof Element ? from : pressed && shown(pressed) ? pressed : deepActive();
  let said = null; try { said = typeof g.place === 'function' ? g.place() : null; } catch { said = null; }
  const thing = pageThing(); const scroll = [];
  for (let n = at instanceof Element ? at : null; n && scroll.length < 6; n = n.parentElement || n.getRootNode()?.host) if (n.scrollTop > 0 && n !== root && n !== doc.body) scroll.push([pathTo(n), Math.round(n.scrollTop)]);
  if (scrollY > 0) scroll.push(['', Math.round(scrollY)]);
  return { page: pageHere(), title: said?.title || thing?.title || headline() || undefined, uri: said?.uri || thing?.uri, view: said?.view, row: at instanceof Element ? asThing(at)?.uri : undefined, scroll: scroll.length ? scroll : undefined };
}
let way = null; let wayBox = null; let askedAt = 0; let askedPage = '';
const session = { get(k) { try { return JSON.parse(sessionStorage.getItem('hoard-back.' + k)); } catch { return null; } }, set(k, v) { try { if (v == null) sessionStorage.removeItem('hoard-back.' + k); else sessionStorage.setItem('hoard-back.' + k, JSON.stringify(v)); } catch { /* private mode */ } } };
const BACK_KEYS = () => (lang() === 'es' ? 'Alt+Mayús+V' : 'Alt+Shift+V');
const wayText = () => {
  const o = way?.origin || {}; if (o.view === 'search') return t('backSearch', o.title); if (o.title) return t('backTitle', o.title);
  if (o.app !== 'hub') return t('backTo', shortName(o.app_name || o.app));
  return t('backTo', /^\/#(?!mesa|hub\/home)/.test(o.page || '') ? 'Hub' : t('desk'));
};
const wayFrom = () => { const o = way?.origin || {}; return o.title && o.view !== 'search' ? (o.app === 'hub' ? 'Hub' : shortName(o.app_name || o.app)) : ''; };
function drawWay() {
  if (!way || isOff('back') || nested) { wayBox?.remove(); wayBox = null; return; }
  layer(); if (!wayBox) { wayBox = el('div.vuelta.h-suelto', { role: 'navigation' }); raiz.append(wayBox); }
  const words = wayText(); wayBox.setAttribute('aria-label', words);
  wayBox.replaceChildren(el('button', { type: 'button', title: `${words} · ${BACK_KEYS()}`, 'aria-keyshortcuts': 'Alt+Shift+V', onclick: goBack }, icon('previous'), el('span.corta', null, words), wayFrom() ? el('span.t3', null, wayFrom()) : null),
    el('button', { type: 'button', title: t('backHide'), 'aria-label': t('backHide'), onclick: () => forgetWay() }, icon('x')));
}
function forgetWay() { if (way) session.set('left', [...(session.get('left') || []), way.id].slice(-30)); way = null; session.set('way', null); drawWay(); }
/** Back to where this was opened from: its window comes forward; with no window to bring, this page follows. */
export async function goBack() {
  if (!way) return false; const { id } = way;
  try { const got = await ask('/api/arrival/back', { method: 'POST', body: { id, mode: openMode() } }); forgetWay(); if (got.url && (!got.opened || got.mode === 'url')) goTo(got.url, { app: got.origin?.app, name: got.origin?.app_name, same: true }); return true; } catch (error) { if (error.status === 404) forgetWay(); complain(error); return false; }
}
const later_ = (find, ms = 8000) => new Promise((resolve) => {
  const now = find(); if (now) { resolve(now); return; }
  const done = (value) => { eye.disconnect(); clearTimeout(end); resolve(value); };
  const eye = new MutationObserver(() => { const hit = find(); if (hit) done(hit); }); eye.observe(doc.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-hoard-thing'] }); const end = setTimeout(() => done(null), ms);
});
const nodeOf = (uri) => { const all = [...doc.querySelectorAll(`[data-hoard-thing="${CSS.escape(uri)}"]`)].filter(shown); return all.find((n) => n.matches('[tabindex],a,button')) || all[0] || null; };
const inSight = (node) => { const r = node.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight && r.height > 0; };
function glint(node) { if (reduced() || !node.animate) return; node.animate([{ boxShadow: 'inset 0 0 0 100vmax color-mix(in srgb,var(--hoard-acento,#8a8a90) 22%,transparent)' }, { boxShadow: 'inset 0 0 0 100vmax transparent' }], { duration: 900, easing: 'ease-out' }); }
/** The page as it was left: the scroll of its boxes, then the row in sight with the focus on it. */
async function putBack({ row, scroll }) {
  for (const [path, top] of scroll || []) if (path) later_(() => { const n = doc.querySelector(path); return n && n.scrollHeight >= top + n.clientHeight - 2 ? n : null; }, 4000).then((n) => { if (n) n.scrollTop = top; }); else later_(() => (root.scrollHeight >= top + innerHeight - 2 ? root : null), 4000).then((n) => { if (n) scrollTo(0, top); });
  const node = row && await later_(() => nodeOf(row)); if (!node) return;
  if (!inSight(node)) node.scrollIntoView({ block: 'center' }); if (!node.contains(deepActive())) node.focus?.({ preventScroll: true }); pressed = node; glint(node);
}
async function lookBack(force = false) {
  if (isOff('back') || nested || doc.hidden) return; const page = pageHere(); if (!force && page === askedPage && Date.now() - askedAt < 1500) return; askedPage = page; askedAt = Date.now();
  const got = await ask(`/api/arrival?app=${q(info.app)}&page=${q(page)}`).catch(() => null); if (!got) return;
  const back = got.returned; if (back && !(session.get('back') || []).includes(back.id)) { session.set('back', [...(session.get('back') || []), back.id].slice(-30)); putBack(back); }
  if (!got.found || got.id === way?.id || (session.get('left') || []).includes(got.id)) return;
  way = { id: got.id, uri: got.uri, ts: got.ts, origin: got.origin }; session.set('way', way); drawWay();
  // Arrived by an address in a page that does not mark what it opened: the row itself says it.
  if (got.exact && parse(got.uri)) later_(() => nodeOf(got.uri), 5000).then((node) => { if (!node || node.matches(MARKED) || pageThing()?.uri === got.uri) return; if (!inSight(node)) node.scrollIntoView({ block: 'center' }); pressed = node; glint(node); });
}
window.addEventListener('keydown', (e) => { if (e.altKey && e.shiftKey && !e.ctrlKey && !e.metaKey && e.code === 'KeyV' && way && !isOff('back')) { e.preventDefault(); e.stopPropagation(); goBack(); } }, true);

// ------------------------------------------------------------------------------------------------------------ drag and drop

/** The things a drop brings: [{uri, title, type}]. */
export function dragData(event) {
  const data = event.dataTransfer; if (!data) return [];
  try { const list = JSON.parse(data.getData(DRAG_TYPE) || '[]'); if (Array.isArray(list) && list.length) return list.map(asThing).filter(Boolean); } catch { /* not ours */ }
  return String(data.getData('text/uri-list') || '').split('\n').map((x) => asThing(x.trim())).filter((x) => x && x.uri);
}
/** What a thing is as a file, known before it is dragged (a drag cannot wait): uri → {name, src}. */
const asFiles = new Map(); const ENDS = { plain: 'txt', markdown: 'md', jpeg: 'jpg', mpeg: 'mp3', 'x-wav': 'wav', calendar: 'ics', quicktime: 'mov' };
const named = (title, end) => { const name = (title || 'hoard').replace(/[\\/:*?"<>|\x00-\x1f]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 90).replace(/[. ]+$/, '') || 'hoard'; return !end || name.toLowerCase().endsWith('.' + end) ? name : `${name}.${end}`; };
function learnFile(uri) {
  if (!uri || asFiles.has(uri)) return;
  thingOf(uri).then((x) => { const f = (x.formats || []).find((v) => v.includes('/')); if (f) asFiles.set(uri, { name: named(x.title, ENDS[f.split('/')[1]] || f.split('/')[1]), src: `/api/things/material?raw=1&uri=${q(uri)}&type=${q(f)}` }); }).catch(() => {});
}
const fileOf = (x) => (x.uri ? asFiles.get(x.uri) : x.tray ? { name: named(x.title, x.text ? 'txt' : x.url ? 'url' : ''), src: `/api/tray/file/${q(x.tray)}` } : null);
function startDrag(e, things) {
  // Out of the page it is a real file: the Explorer, a mail or a chat take it.
  const file = things.length === 1 ? fileOf(things[0]) : null; if (file) e.dataTransfer.setData('DownloadURL', `application/octet-stream:${file.name}:${new URL(info.hub + file.src, location.href).href}`);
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
function light(node) { if (lit === node) return; if (lit) { lit.style.outline = litBefore; lit.classList.remove('h-suelta'); } lit = node; if (node) { litBefore = node.style.outline; node.style.outline = '2px solid var(--hoard-acento, #8a8a90)'; node.classList.add('h-suelta'); } }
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
  const thing = dragging?.things?.[0]; if (thing && mineAlready(thing, target)) { light(null); hint(null); over = null; return; }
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
  const box = windowed('h-menu', t('choose'), { aside: true }); const { panel } = box; const list = routes.slice(0, 9); panel.style.cssText = `left:${Math.max(8, Math.min(x, innerWidth - 330))}px;top:${Math.max(8, Math.min(y, innerHeight - 24 - list.length * 30))}px;width:max-content;max-width:min(420px,calc(100vw - 16px))`; box.veil.style.background = 'none';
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
/** The shortcuts the person put in Ctrl K (docs/commons/shortcuts.md): those that take what is selected or, with nothing selected, those that need nothing. */
const kept = new Map();
async function shortcutsFor(things, signal) {
  if (things.length && !things.every((x) => x.uri)) return [];
  const one = things[0]; const key = one ? one.uri : ''; const had = kept.get(key); if (had && Date.now() - had.at < 20000) return had.list;
  const list = (await ask(`/api/shortcuts/buttons?place=palette${one ? `&uri=${q(one.uri)}&type=${q(one.type || '')}` : ''}`, { signal })).buttons || []; kept.set(key, { at: Date.now(), list }); return list;
}
const WHEN = /^(cuando|cada|si|todos los|todas las|(de|los) (lunes|martes|miércoles|jueves|viernes|sábados?|domingos?)|when(ever)?|every|each|if|on (mon|tues|wednes|thurs|fri|satur|sun)days?)\s/i;
/** «cuando guarde una receta, pásala al recetario»: it is put together, kept switched off and opened. */
async function build(text) {
  const note = toast({ es: 'Montando el atajo', en: 'Building the shortcut' }[lang()], { progress: 0.3, ms: 0 });
  try { const made = await ask('/api/shortcuts/write', { method: 'POST', body: { text, lang: lang(), save: true } }); note.close(); if (made.url) { if (new URL(made.url).origin === location.origin) location.href = made.url; else window.open(made.url, '_blank', 'noopener'); } } catch (error) { note.close(); complain(error); }
}
provide('shortcuts', async (text, things, signal) => [...(text.length > 14 && WHEN.test(text) ? [{ id: 'build', title: { es: 'Montar un atajo con eso', en: 'Build a shortcut from that' }, detail: '', icon: 'plus', always: true, weight: 90, run: () => build(text) }] : []), ...(await shortcutsFor(things, signal)).map((b) => ({ id: 'shortcut:' + b.id, group: { es: 'Atajos', en: 'Shortcuts' }, title: b.name, detail: b.does, icon: b.icon === 'play' ? 'go' : b.icon, weight: 7, keywords: 'atajo shortcut automatismo', run: () => shortcut(b.id, things, b.name) }))]);
/** shortcut('sc-1a2b', things) runs one now and follows it to its end. */
export async function shortcut(id, things = [], name = '') {
  const list = (Array.isArray(things) ? things : [things]).map(asThing).filter((x) => x && x.uri); const title = both(name) || t('working'); const note = toast(title, { progress: 0.05, ms: 0 });
  const failed = (error) => { note.update({ text: `${title}: ${error.message || t('failed')}`, bad: true, ms: 15000 }); return null; };
  try {
    let { run, nothing, says } = await ask('/api/shortcuts/run', { method: 'POST', body: { id, ...(list.length === 1 ? { uri: list[0].uri } : list.length ? { uris: list.map((x) => x.uri) } : { latest: true }) } });
    if (nothing || !run) { note.update({ text: both(says) || t('done') }); return null; }
    for (;;) {
      const steps = run.steps || []; const now = steps[run.at];
      if (run.state === 'queued' || run.state === 'running') {
        note.update({ text: now ? `${title}. ${both(now)}` : title, progress: Math.max(0.05, Math.min(0.97, (run.at + 0.4) / Math.max(1, steps.length))), ms: 0 });
        run = (await ask(`/api/shortcuts/run?id=${q(run.id)}&wait=5`)).run; continue;
      }
      const decide = (decision) => () => ask('/api/shortcuts/decide', { method: 'POST', body: { run: run.id, decision } }).then(() => note.close(), complain);
      if (run.state === 'waiting') { note.update({ text: `${title}. ${both(run.next)}`, ms: 0, actions: [{ title: { es: 'Conservar', en: 'Keep' }, stay: true, run: decide('keep') }, { title: { es: 'Descartar', en: 'Discard' }, quiet: true, stay: true, run: decide('discard') }] }); return run; }
      if (run.state !== 'done' && run.state !== 'skipped') return failed(new Error(both(run.error) || both(run.note) || t('confirm')));
      const thing = run.held && run.held.uri && run.held.uri !== (run.first || {}).uri ? asThing(run.held) : null; if (thing) { forget('/things'); forget('preview '); }
      note.update({ text: thing ? `${title}: ${thing.title}` : title, ms: 9000, actions: thing ? [{ title: t('look'), stay: true, quiet: true, run: () => preview(thing) }, { title: t('open'), run: () => openThing(thing) }] : [] }); return run;
    }
  } catch (error) { return failed(error); }
}
if (!('shortcut' in g)) g.shortcut = shortcut;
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
// A key pressed with Enter, by its letter or for less than an instant goes down all the same; a tick just made draws itself.
let downAt = 0; let last = null;
/** Where the key that was pressed a moment ago is, for what is born of it. */
function lastKey() { return last && performance.now() - last.at < 1600 ? last.box : null; }
doc.addEventListener('pointerdown', () => { downAt = performance.now(); }, { capture: true, passive: true });
doc.addEventListener('click', (e) => {
  const n = e.composedPath()[0]; const key = n instanceof Element && n.closest('.h-btn,button,[role=option],[role=menuitem]'); if (!key) return;
  const r = key.getBoundingClientRect(); if (r.width) last = { box: r, at: performance.now() }; if (M && key.matches('.h-btn') && (e.detail === 0 || performance.now() - downAt < 70)) M.sink(key);
}, { capture: true, passive: true });
doc.addEventListener('change', (e) => { const n = e.composedPath()[0]; if (n instanceof Element && n.matches('.h-cas') && n.checked) { n.dataset.recien = ''; setTimeout(() => { delete n.dataset.recien; }, 300); } }, true);
doc.addEventListener('pointerdown', (e) => { const node = !isOff('drag') && e.target instanceof Element && e.target.closest(THING); if (node?.draggable && parse(node.dataset.hoardThing)) learnFile(node.dataset.hoardThing); }, { capture: true, passive: true });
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
  letGo(); long = false; if (isOff('touch') || e.touches.length !== 1 || !(e.target instanceof Element) || e.target === host) return; const node = e.target.closest(THING); if (!node || e.target.closest(TYPING + ',video,audio,canvas,[data-hoard-own-press]')) return;
  origin = [e.touches[0].clientX, e.touches[0].clientY]; press = setTimeout(() => { press = 0; long = true; pressed = node; navigator.vibrate?.(8); preview(node, { from: node }); }, 460);
}, { passive: true });
doc.addEventListener('touchmove', (e) => { if (press && Math.hypot(e.touches[0].clientX - origin[0], e.touches[0].clientY - origin[1]) > 9) letGo(); }, { passive: true });
doc.addEventListener('touchend', (e) => { letGo(); if (long) { e.preventDefault(); long = false; } }, { passive: false }); doc.addEventListener('touchcancel', letGo, { passive: true });
doc.addEventListener('contextmenu', (e) => { if (long || press) e.preventDefault(); }, true);

// ------------------------------------------------------------------------------------------------------------ start

/** What another module of the family draws with (world.js, compare-view.js): the same nodes, look, windows, 3D and way to the Hub. */
/** Hold and talk (voice.js; the browser extension does not carry it), loaded the first time it is needed; on a phone, at the start: there is no Ctrl K there. */
const voice = () => import('./voice.js');
const canListen = async () => { if (!navigator.mediaDevices?.getUserMedia || isOff('talk') || !import.meta.url.startsWith('http')) return false; const s = await cached('talk', 60000, () => ask('/api/talk')).catch(() => null);
  try { if (s) localStorage.setItem('hoard-voice.can', s.listen?.ready ? '1' : '0'); else return localStorage.getItem('hoard-voice.can') === '1'; } catch { /* private mode */ } return Boolean(s?.listen?.ready); };   // without a connection, what it said last: the sound waits
const dictate = (input, options) => { const held = voice().then((v) => v.dictate(input, options)); const done = held.then((h) => h.done); done.catch(() => {}); return { stop: () => held.then((h) => h.stop()), cancel: () => { held.then((h) => h.cancel(), () => {}); }, done }; };
doc.addEventListener('pointerdown', (e) => {
  const key = e.target instanceof Element && !e.button && e.target.closest('[data-hoard-talk]'); if (!key || key.dataset.hoardTalk === 'on') return; e.preventDefault(); key.dataset.hoardTalk = 'on';
  let up = false; const lift = () => { up = true; }; addEventListener('pointerup', lift, { once: true });                 // the first press loads the code; from then on the button talks by itself
  voice().then((v) => { v.wire(key); removeEventListener('pointerup', lift); const now = v.talk({ hold: !up }); if (!up) addEventListener('pointerup', () => now.release(), { once: true }); }, complain);
}, true);
/** A style of its own for a module that draws in our layer. */
const dress = (css) => { layer(); const sheets = host.shadowRoot.adoptedStyleSheets; if (!sheets.includes(css)) host.shadowRoot.adoptedStyleSheets = [...sheets, css]; };
export const kit = { el, icon, ask, moving, lang, both, shade, windowed, reduced, clock, bars, loadMesh, readMesh, Scene, appName, loadNames, mark, openThing, here, convert, layer, dress, above, actionRows, openApp, goTo, follow: (id, title) => remember(id, title), canListen, info: () => info, hub: () => info.hub };
const api = { version: VERSION, page: pageThing, preview, palette, tray, talk: (options) => voice().then((v) => v.talk(options)), handsFree: (on) => voice().then((v) => v.handsFree(on)), dictate, canDictate: canListen, convert, begin, ask: askFaustus, tonight, listen, provide, toast, paint, ratio, compare: compareWindow, selected, openThing, openApp, openKept, openMode, arrive, goTo, here, goBack, dragData, previewOf, ready, info: () => ({ ...info }), close: () => [...windows].reverse().forEach((w) => w.close()) };
for (const [key, value] of Object.entries(api)) if (!(key in g)) g[key] = value;
export { el, icon, windowed, ask, both, lang, appName, toneOf, when, typeName, markdown, loadNames };      // for the other modules of the family (embed.js)
/** «This is wrong»: faults-watch.js listens to F8 and loads faults.js. */
const wrong = (options) => window.__hoardWatch?.point(options);
provide('faults', (text, things) => (isOff('faults') || !window.__hoardWatch ? [] : [{ id: 'wrong', title: { es: 'Esto está mal', en: 'This is wrong' }, icon: WARN, keys: 'F8', keywords: 'fallo error roto feo averia arreglar quejarse avisar bug broken ugly fix report wrong mal', weight: things.length ? -6 : -3, group: t('actions'), run: () => { setTimeout(() => wrong(things.length === 1 && things[0].el?.isConnected && !text ? { el: things[0].el } : {}), 60); } }]));
export default g;
async function start() {
  await Promise.all([ready, styled]); if (g.off === true || root.dataset.hoardGestures === 'off') return;
  layer(); dispatch('hoard-gestures', { version: VERSION });
  if (coarse() && !nested && !isOff('talk') && !isOff('talkKey')) setTimeout(() => voice().then((v) => v.edge()).catch(() => {}), 600);
  import(FAMILY + 'place.js').catch(() => {});                        // where each thing was left (place.js)
  if (!isOff('model')) import(FAMILY + 'modelq.js').catch(() => {});  // who is waiting for the model, and how long
  for (const job of running()) if (Date.now() - job.at < 6 * 36e5) follow(job.id, job.title); else store.set('jobs', running().filter((x) => x.id !== job.id));
  const kept = session.get('way'); if (kept && Date.now() / 1000 - kept.ts < 43200) { way = kept; drawWay(); }
  lookBack(true); for (const type of ['hashchange', 'popstate', 'focus', 'pageshow']) addEventListener(type, () => lookBack()); doc.addEventListener('visibilitychange', () => lookBack());
  if (isOff('tray')) return; tray.refresh();
  addEventListener('focus', () => tray.refresh()); doc.addEventListener('visibilitychange', () => { if (!doc.hidden) tray.refresh(); });
  // Another window may have left something: it is asked when the pointer comes in, which is before anybody can look for it here.
  let asked = Date.now(); root.addEventListener('mouseenter', () => { if (Date.now() - asked > 1500) { asked = Date.now(); tray.refresh(); } });
}
if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', start, { once: true }); else start();
