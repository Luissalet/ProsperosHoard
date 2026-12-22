// compare-view.js — <hoard-compare>: two versions of a thing, one against the other (docs/commons/compare.md).
// gestures.js, which every page of the family already has, defines the element and loads this file the first time one
// appears. compare.js next to it says what changed; here it is painted, walked with the keyboard and chosen piece by piece.
// hoard_link/ui/compare-view.js is canonical; js/hoard-commons/compare-view.js is its copy (scripts/sync_vendored.py).
//
// Adding a kind of thing: loaders[kind] reads its file into the block (pixels, points, samples), compare.js or a reader
// says what changed, and painters[kind] draws it: {views: [[id, word]], paint(ctx) → {go(change), key(event), stop()}}.

import { asView, both, compare, merge, num, plain, showValue, whatIs, words } from './compare.js';
import { kit, paint, parse, previewOf, styled } from './gestures.js';

const { el, icon, lang, reduced, shade, windowed } = kit;

const TEXT = {
  es: { before: 'Antes', after: 'Después', together: 'Juntos', sides: 'Lado a lado', page: 'Una página', one: 'Uno a uno', text: 'Solo el texto', curtain: 'Cortina', blink: 'Parpadeo', difference: 'Diferencia', distance: 'Distancia', of: (a, b) => `${a} de ${b}`, next: 'Siguiente cambio', previous: 'Cambio anterior',
    all: 'Ver todo', only: 'Solo los cambios', loading: 'Comparando', down: 'pasa más abajo', up: 'pasa más arriba', above: 'estaba más arriba', below: 'estaba más abajo', was: (n) => `estaba en la fila ${n}`, field: 'Dato', keep: 'Conservar', discard: 'Descartar',
    keepAll: 'Conservar todo', discardAll: 'Descartar todo', apply: 'Conservar lo elegido', staying: (a, b) => `Se conservan ${a} de ${b}`, lost: 'Esa versión ya no está guardada', gone: 'Ya no existe', failed: 'No se pudo abrir', empty: 'vacío', change: 'Cambio', compare: 'Comparar',
    close: 'Cerrar', split: 'Aquí se parte', joined: 'Aquí se unía', dont: 'No sé comparar esto por dentro. Estas son las dos.', partial: 'Solo está comparado el principio.', none: 'No había nada', now: 'Ya no está', unkept: 'El fichero de entonces no se guardó',
    same: { paragraph: (n) => (n === 1 ? '1 párrafo igual' : `${n} párrafos iguales`), row: (n) => (n === 1 ? '1 fila igual' : `${n} filas iguales`), line: (n) => (n === 1 ? '1 línea igual' : `${n} líneas iguales`), page: (n) => (n === 1 ? '1 página igual' : `${n} páginas iguales`) } },
  en: { before: 'Before', after: 'After', together: 'Together', sides: 'Side by side', page: 'One page', one: 'One by one', text: 'Text only', curtain: 'Curtain', blink: 'Blink', difference: 'Difference', distance: 'Distance', of: (a, b) => `${a} of ${b}`, next: 'Next change', previous: 'Previous change',
    all: 'Show all', only: 'Changes only', loading: 'Comparing', down: 'moves further down', up: 'moves further up', above: 'was further up', below: 'was further down', was: (n) => `was in row ${n}`, field: 'Field', keep: 'Keep', discard: 'Discard',
    keepAll: 'Keep all', discardAll: 'Discard all', apply: 'Keep what I chose', staying: (a, b) => `Keeping ${a} of ${b}`, lost: 'That version is no longer kept', gone: 'It no longer exists', failed: 'It could not be opened', empty: 'empty', change: 'Change', compare: 'Compare',
    close: 'Close', split: 'Split here', joined: 'Joined here', dont: 'I cannot compare the inside of this. These are the two.', partial: 'Only the beginning is compared.', none: 'There was nothing', now: 'It is not there any more', unkept: 'Its file from back then was not kept',
    same: { paragraph: (n) => (n === 1 ? '1 paragraph the same' : `${n} paragraphs the same`), row: (n) => (n === 1 ? '1 row the same' : `${n} rows the same`), line: (n) => (n === 1 ? '1 line the same' : `${n} lines the same`), page: (n) => (n === 1 ? '1 page the same' : `${n} pages the same`) } },
};
const PART = { text: ['Texto', 'Text'], code: ['Código', 'Code'], table: ['Tabla', 'Table'], image: ['Imagen', 'Picture'], gallery: ['Imágenes', 'Pictures'], audio: ['Audio', 'Audio'], video: ['Vídeo', 'Video'], mesh: ['Pieza', 'Model'], document: ['Documento', 'Document'],
  facts: ['Datos', 'Facts'], colors: ['Colores', 'Colours'], json: ['Datos', 'Data'] };
export const t = (key, ...args) => { const v = TEXT[lang()][key]; return typeof v === 'function' ? v(...args) : v; };

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
.cmp{display:flex;flex-direction:column;min-height:0;color:var(--hoard-tinta);background:var(--hoard-base);outline:none}
:host([data-alto]) .cmp{height:100%}
.cb{display:flex;align-items:center;gap:8px;padding:8px 12px;min-height:44px;flex:none;border-bottom:1px solid var(--hoard-linea);flex-wrap:wrap}
.cb .res{flex:1 1 220px;min-width:0;font-weight:500;line-height:19px}.cb .h-seg{flex:none}
.cu{flex:1;min-height:0;position:relative}
:host([data-alto]) .cu{display:flex;flex-direction:column}:host([data-alto]) .cu>*{flex:none}:host([data-alto]) .cu>.escena{flex:1 1 0;min-height:min-content}
:host([data-alto]) .cu{overflow:auto;scrollbar-width:thin;scrollbar-color:var(--hoard-tecla-alta) transparent;overscroll-behavior:contain}
.pi{display:flex;align-items:center;gap:6px;min-height:40px;padding:4px 8px;flex:none;border-top:1px solid var(--hoard-linea);background:var(--hoard-alza);position:sticky;bottom:0;z-index:3}
.pi .que{flex:1;min-width:0;padding-left:6px;color:var(--hoard-tinta-2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.pi .cuantos{color:var(--hoard-tinta-3);white-space:nowrap;min-width:46px;text-align:center}
ins{text-decoration:none;color:inherit;background:var(--hoard-acento-velo);box-shadow:0 1px 0 var(--hoard-acento-bajo);box-decoration-break:clone;-webkit-box-decoration-break:clone;border-radius:1px}
del{color:var(--hoard-quitado);text-decoration:line-through;text-decoration-thickness:1px}
del+ins{margin-left:3px}
[data-c]{cursor:pointer;scroll-margin:96px}
.aqui{outline:2px solid var(--hoard-acento);outline-offset:2px;border-radius:2px}
.tx .aqui,.dos .aqui{outline:none;background:var(--hoard-elegido);box-decoration-break:clone;-webkit-box-decoration-break:clone}.aqui ins{background:color-mix(in srgb,var(--hoard-acento) 34%,transparent)}.aqui del{background:var(--hoard-peligro-velo)}
.tb .aqui,.dice.aqui{outline-offset:-2px}.tb td.aqui:is(.entra,.fuera){outline:none}.cd .aqui{outline-offset:0}
.no ins,ins.no{background:none;box-shadow:none;color:var(--hoard-tinta-3);text-decoration:line-through}.no del,del.no{color:inherit;text-decoration:none}
.tx{max-width:700px;margin:0 auto;padding:22px 24px 40px;font:400 15.5px/26px var(--hoard-serif);text-wrap:pretty}.tx.pl{font:400 14px/22px var(--hoard-sans)}
.tx p,.dos>div{margin:0 0 14px;white-space:pre-wrap;overflow-wrap:break-word;content-visibility:auto;contain-intrinsic-size:auto 78px}
.tx p.tt,.dos .tt{font-weight:600;font-size:1.12em;margin-top:18px}.tx p.rg,.dos .rg{text-align:center;color:var(--hoard-tinta-3)}
.tx p.fuera{padding-left:12px;border-left:2px solid var(--hoard-quitado)}.tx p.entra{padding-left:12px;border-left:2px solid var(--hoard-acento-bajo)}
.mv{background:var(--hoard-pasar);box-shadow:inset 0 -1px 0 var(--hoard-tinta-3)}.nota{font:400 var(--hoard-f0)/16px var(--hoard-sans);color:var(--hoard-tinta-3);white-space:nowrap;padding:0 4px}
.pliega{display:flex;align-items:center;gap:10px;width:100%;height:28px;margin:0 0 14px;padding:0;border:0;background:none;color:var(--hoard-tinta-3);font:400 var(--hoard-f1)/1 var(--hoard-sans);cursor:pointer}
.pliega::before,.pliega::after{content:"";flex:1;height:1px;background:var(--hoard-linea-suave)}.pliega:hover{color:var(--hoard-tinta)}
.dos{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:32px;max-width:1240px;margin:0 auto;padding:4px 24px 40px;font:400 15px/25px var(--hoard-serif)}.dos.pl{font:400 13.5px/21px var(--hoard-sans)}
.dos>.cl{position:sticky;top:0;z-index:2;margin:0;padding:8px 0;font:500 var(--hoard-f1)/18px var(--hoard-sans);color:var(--hoard-tinta-3);background:var(--hoard-base);content-visibility:visible}.dos>.pliega{grid-column:1/-1}
.tb{padding:0 0 20px;overflow-x:auto;overflow-y:hidden}:host([data-alto]) .tb{overflow:visible}
.tb .h-tabla{font-size:var(--hoard-f2);width:max-content;min-width:100%}.tb :is(td,th){max-width:360px}.tb .r{text-align:right}.tb :is(td,th).g{width:1%;padding-right:4px;color:var(--hoard-tinta-3);font-size:var(--hoard-f0);white-space:nowrap}
.tb td del{margin-right:7px;font-size:.92em}.tb td.ca{background:var(--hoard-acento-velo)}.tb td.ca ins{background:none;box-shadow:none;font-weight:500}
.tb :is(tr.fuera td,th.fuera,td.fuera){color:var(--hoard-quitado);text-decoration:line-through}.tb :is(tr.entra td,th.entra,td.entra){background:var(--hoard-acento-velo)}
.tb :is(tr.no td,td.no,th.no){background:none}.tb :is(tr.fuera.no td,.fuera.no){color:inherit;text-decoration:none}.tb :is(tr.entra.no td,.entra.no){color:var(--hoard-tinta-3);text-decoration:line-through}
.tb td.pl{padding:0;max-width:none}.tb td.pl .pliega{margin:0;height:30px;position:sticky;left:0;max-width:var(--ancho,100%)}
.fx{display:block;font:400 var(--hoard-f0)/15px var(--hoard-mono,ui-monospace,Consolas,monospace);color:var(--hoard-tinta-3)}
.fi{max-width:900px;margin:0 auto;padding:4px 20px 24px}
.fi>div{display:grid;grid-template-columns:minmax(110px,26%) minmax(0,1fr) minmax(0,1fr);gap:4px 20px;padding:9px 6px;border-bottom:1px solid var(--hoard-linea-suave);align-items:baseline;overflow-wrap:anywhere}
.fi>.cl{color:var(--hoard-tinta-3);font-weight:500;padding:6px;position:sticky;top:0;background:var(--hoard-base);z-index:1}.fi>div>:first-child{color:var(--hoard-tinta-2)}
.fi .v{white-space:pre-wrap;line-height:20px}.fi i.mu{display:inline-block;width:14px;height:14px;border-radius:3px;margin-right:7px;vertical-align:-2px;box-shadow:inset 0 0 0 1px rgba(128,128,128,.35)}
.cd{padding:8px 0 20px;font:400 12.5px/19px var(--hoard-mono,ui-monospace,Consolas,monospace);tab-size:2}
.cd .l{display:grid;grid-template-columns:44px 44px minmax(0,1fr);white-space:pre-wrap;overflow-wrap:anywhere}.cd .l>span{color:var(--hoard-tinta-3);text-align:right;padding-right:10px;user-select:none}
.cd .l.mas{background:var(--hoard-acento-velo)}.cd .l.menos{color:var(--hoard-quitado);background:var(--hoard-peligro-velo)}.cd .l.cambia{background:var(--hoard-pasar)}.cd .pliega{margin:4px 0}
.cd .no .l.mas{background:none;color:var(--hoard-tinta-3);text-decoration:line-through}.cd .no .l.menos{background:none;color:inherit}
.im{position:relative;height:100%;min-height:260px;background:var(--hoard-pozo);overflow:hidden;touch-action:none;user-select:none}
:host(:not([data-alto])) .im{height:min(68vh,var(--alto,520px))}
.im .capa{position:absolute;inset:0;overflow:hidden}.im .lz{position:absolute;left:0;top:0;transform-origin:0 0}.im .lz :is(img,canvas){position:absolute;inset:0;width:100%;height:100%;display:block}.im .lz.gris img{filter:grayscale(1) brightness(.55)}
.im .mano{position:absolute;top:0;bottom:0;width:44px;margin-left:-22px;cursor:ew-resize;border:0;background:none;padding:0}.im .mano::before{content:"";position:absolute;left:21px;top:0;bottom:0;width:2px;background:var(--hoard-acento)}
.im .mano::after{content:"";position:absolute;left:14px;top:50%;width:16px;height:30px;margin-top:-15px;border-radius:4px;background:linear-gradient(90deg,transparent 5px,rgba(0,0,0,.45) 5px 6px,transparent 6px 10px,rgba(0,0,0,.45) 10px 11px,transparent 11px),var(--hoard-acento)}
.et{position:absolute;top:10px;z-index:1;padding:2px 7px;border-radius:3px;font-size:var(--hoard-f1);line-height:18px;background:rgba(18,18,18,.74);color:#f1f0ec;pointer-events:none}
.im .zona{position:absolute;border:2px solid var(--hoard-acento);border-radius:3px;pointer-events:none;box-shadow:0 0 0 1px rgba(0,0,0,.5)}
.par{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:1px;height:100%;min-height:300px;background:var(--hoard-linea)}.par>div{position:relative;background:var(--hoard-base);min-height:0;overflow:auto;display:flex;flex-direction:column}
.par .cl{padding:6px 12px;color:var(--hoard-tinta-3);font-weight:500;font-size:var(--hoard-f1);flex:none}.par .ver{flex:1;min-height:240px;position:relative;overflow:auto}.par .nada{display:grid;place-items:center;flex:1;min-height:200px;color:var(--hoard-tinta-3)}
.dice{padding:10px 14px;color:var(--hoard-tinta-2);border-bottom:1px solid var(--hoard-linea-suave)}
.espera{display:grid;place-items:center;min-height:160px;height:100%;color:var(--hoard-tinta-3)}.vacio{padding:36px 20px;text-align:center;color:var(--hoard-tinta-3)}
.es .cb{padding:8px 10px}.es .cb .res{flex-basis:100%}.es .tx{padding:16px 16px 32px;font-size:16px}.es .tx.pl{font-size:14.5px}.es .dos{column-gap:14px;padding:4px 12px 32px;font-size:13.5px;line-height:21px}
.es .fi{padding:0 12px 20px}.es .fi>.cl{display:none}.es .fi>div{grid-template-columns:minmax(0,1fr)}.es .fi>div>:first-child{color:var(--hoard-tinta-3);font-size:var(--hoard-f1)}.es .cd .l{grid-template-columns:0 34px minmax(0,1fr)}.es .cd .l>span:first-child{visibility:hidden}
`);
/** For the painters that live in other modules: their style, in the same shadow root. */
export const sheets = [sheet];

// ------------------------------------------------------------------------------------------------------------ the two versions

/** `hoard://app/kind/id?revision=…` → {uri, revision, at}. */
export function versionOf(address) {
  const text = String(address || '').trim(); const cut = text.indexOf('?'); if (cut < 0) return { uri: text, revision: '', at: '' };
  const query = new URLSearchParams(text.slice(cut + 1).replace(/#.*$/, '')); return { uri: text.slice(0, cut), revision: query.get('revision') || '', at: query.get('at') || '' };
}
async function read(value) {
  if (typeof value !== 'string' || !/^hoard:\/\//i.test(value.trim())) return value;
  const { uri, revision, at } = versionOf(value); if (!parse(uri)) throw new Error(t('failed'));
  const data = await previewOf(uri, { revision, at, full: true });
  if ((revision && String(data.revision || '') !== revision && !data.asked) || (at && !data.asked)) throw new Error(t('lost'));      // an app that does not keep versions answers with today's
  return data;
}

/** kind → async (block) => the block with its file read. A file that cannot be read leaves the block as it came. */
export const loaders = {
  async image(block) {
    if (block.pixels || !block.src || block.lost) return block; const img = new Image(); img.decoding = 'async'; img.src = block.src; await img.decode();
    const [w, h] = [img.naturalWidth || block.width || 1024, img.naturalHeight || block.height || 1024]; const k = Math.min(1, (block.side || 1100) / Math.max(w, h)); const canvas = document.createElement('canvas'); canvas.width = Math.max(1, Math.round(w * k)); canvas.height = Math.max(1, Math.round(h * k));
    const pen = canvas.getContext('2d', { willReadFrequently: true }); pen.drawImage(img, 0, 0, canvas.width, canvas.height); const got = pen.getImageData(0, 0, canvas.width, canvas.height); return { ...block, pixels: { width: got.width, height: got.height, data: got.data, full: [w, h] } };
  },
};
/** kind → async (x, y) => y with what comes of measuring one against the other (`against`), when both were read. */
export const pairers = {};
/** kind → (x, y) => null or a paint(ctx) for the two as they are, while a measuring that takes seconds goes on. */
export const peeks = {};
/** Kinds whose reading and painting live in their own file, loaded the first time one is compared. */
const APART = { mesh: 'compare-solid.js', gallery: 'compare-slides.js', audio: 'compare-wave.js', document: 'compare-pages.js', video: 'compare-film.js' };
async function withFiles(X, Y, peek) {
  const kinds = new Set((X.blocks || []).map((b) => b.as).filter((as) => (Y.blocks || []).some((b) => b.as === as || (GROUP.has(as) && GROUP.has(b.as)))));
  if ([...X.blocks || [], ...Y.blocks || []].some((b) => b.as === 'gallery') && kinds.has('image')) kinds.add('gallery'); if (kinds.has('gallery')) kinds.add('image');
  await Promise.all([...kinds].filter((as) => APART[as] && !painters[as]).map((as) => import(new URL(APART[as], import.meta.url).href).then((m) => m.install?.({ loaders, pairers, peeks, painters, sheets, foldRuns }), () => {})));
  const [P, Q] = await Promise.all([X, Y].map(async (view) => ({ ...view, blocks: await Promise.all((view.blocks || []).map((b) => (loaders[b.as] && kinds.has(b.as) ? loaders[b.as](b).catch(() => b) : b))) })));
  for (const as of kinds) if (pairers[as]) { const mine = P.blocks.filter((b) => b.as === as); let n = 0; for (let j = 0; j < Q.blocks.length; j += 1) if (Q.blocks[j].as === as && mine[n]) { const x = mine[n]; n += 1; const first = peeks[as]?.(x, Q.blocks[j]); if (first) peek(first); Q.blocks[j] = await pairers[as](x, Q.blocks[j]).catch(() => Q.blocks[j]); } }
  return [P, Q];
}
const GROUP = new Set(['image', 'gallery']);

// ------------------------------------------------------------------------------------------------------------ painters: text and code

export const painters = {};
export const mark = (c, node) => { node.dataset.c = c.id; return node; };
export const bits = (parts) => (parts || []).map(([k, s]) => (k === '=' ? s : el(k === '-' ? 'del' : 'ins', null, s)));
const folded = (n, kind, open) => el('button.pliega', { type: 'button', onclick: (e) => e.currentTarget.replaceWith(...open()) }, t('same')[kind](n));
/** Long runs without changes shrink to a line that opens. `list`: {same, node() → a node or several}. */
function foldRuns(list, kind, { all, around = 1, least = 4 }) {
  const out = []; const draw = (items) => items.flatMap((x) => x.node());
  for (let i = 0; i < list.length;) {
    if (!list[i].same || all) { out.push(...draw([list[i]])); i += 1; continue; }
    let j = i; while (j < list.length && list[j].same) j += 1; const lead = i === 0 ? 0 : around; const tail = j === list.length ? 0 : around;
    if (j - i - lead - tail < least) out.push(...draw(list.slice(i, j)));
    else { const hidden = list.slice(i + lead, j - tail); out.push(...draw(list.slice(i, i + lead)), folded(hidden.length, kind, () => draw(hidden)), ...draw(list.slice(j - tail, j))); }
    i = j;
  }
  return out;
}
const headless = (s) => s.replace(/^#{1,6}\s+/, '');
const cls = (kind) => (kind === 'title' ? '.tt' : kind === 'rule' ? '.rg' : '');
const range = (units, r) => { let s = ''; for (let k = r[0]; k <= r[1]; k += 1) s += units[k].t + (k < r[1] ? units[k].tail : ''); return units[r[0]].start && units[r[0]].kind === 'title' ? headless(s) : s; };
const gapOf = (u) => (u.end ? '' : u.tail.includes('\n') ? '\n' : ' ');
const letters = (ctx) => ctx.literary || (ctx.y && ctx.y.format !== 'markdown' && String(ctx.y.text || '').length > 400);
/** Of what moved, the end that comes first in the text: it went down or up. */
const firstSide = (flow) => { const seen = new Map(); for (const f of flow) if (f.c && f.c.op === 'move' && !seen.has(f.c)) seen.set(f.c, f.side); return seen; };
const note = (...said) => el('span.nota', null, t(...said));

painters.text = { views: [['together', 'together'], ['sides', 'sides']], paint: (ctx) => (ctx.view === 'sides' ? textSides(ctx) : textTogether(ctx)) };
function textTogether(ctx) {
  const { flow, A, B } = ctx.part.plan; const order = firstSide(flow); const list = []; let cur = null; let ended = false;
  const open = (kind, side = '') => { cur = { kind, side, items: [], same: true }; list.push(cur); ended = false; };
  const put = (kind, same, ...nodes) => { if (!cur || ended) open(kind); cur.items.push(...nodes); if (!same) cur.same = false; };
  const alone = (kind, side, node) => { open(kind, side); cur.items.push(node); cur.same = false; ended = true; };
  for (const f of flow) {
    if (f.brk) { if (!cur) open('text'); cur.items.push(mark(f.brk, el(f.brk.how === 'split' ? 'ins' : 'del', { title: t(f.brk.how) }, '¶')), f.brk.how === 'split' ? '' : ' '); cur.same = false; continue; }
    if (f.same) { const u = B[f.gb[0]]; put(u.kind, true, range(B, f.gb), gapOf(u)); ended = u.end; continue; }
    const { c } = f; const whole = c.how === 'paragraph'; const kindOf = (units, r) => units[r[0]].kind;
    if (f.side === 'from' || c.op === 'remove') {
      let text = range(A, f.ga); if (f.side === 'from' && text.length > 160) text = text.slice(0, 150).replace(/\s+\S*$/, '') + '…';
      const node = mark(c, el('span', null, el('del', null, text), f.side === 'from' ? note(order.get(c) === 'from' ? 'down' : 'up') : null));
      if (whole) alone(kindOf(A, f.ga), '.fuera', node); else { const was = ended; ended = false; put('text', false, was ? ' ' : '', node, was ? '' : ' '); ended = was; }      // the end of a paragraph that lost its last sentence
      continue;
    }
    const last = B[f.gb[1]]; const title = B[f.gb[0]].start && kindOf(B, f.gb) === 'title'; let nodes;
    if (f.side === 'to') nodes = [el('span.mv', null, ...(c.parts ? bits(c.parts) : [range(B, f.gb)])), note(order.get(c) === 'from' ? 'above' : 'below')];
    else if (c.op === 'add') nodes = [el('ins', null, range(B, f.gb))];
    else if (c.how === 'rewritten') nodes = [el('del', null, range(A, f.ga)), ' ', el('ins', null, range(B, f.gb))];
    else nodes = bits(title ? c.parts.map(([k, s], i) => [k, i ? s : headless(s)]) : c.parts);
    const node = mark(c, el('span', null, ...nodes)); if (whole) alone(kindOf(B, f.gb), '.entra', node); else { put(kindOf(B, f.gb), false, node, gapOf(last)); ended = last.end; }
  }
  ctx.box.append(el('div.tx' + (letters(ctx) ? '' : '.pl'), { 'data-look': 'content' }, foldRuns(list.map((p) => ({ same: p.same, node: () => el('p' + p.side + cls(p.kind), null, ...p.items) })), 'paragraph', ctx))); return {};
}
function textSides(ctx) {
  const { flow, A, B } = ctx.part.plan; const order = firstSide(flow); const rows = []; let row = null;
  const put = (left, right, ga, gb, same = false) => {
    if (!row || (left && row.le) || (right && row.re)) { row = { l: [], r: [], le: false, re: false, same: true, kl: 'text', kr: 'text' }; rows.push(row); }
    if (left) { if (A[ga[0]].start) row.kl = A[ga[0]].kind; row.l.push(left, gapOf(A[ga[1]])); row.le = A[ga[1]].end; }
    if (right) { if (B[gb[0]].start) row.kr = B[gb[0]].kind; row.r.push(right, gapOf(B[gb[1]])); row.re = B[gb[1]].end; } if (!same) row.same = false;
  };
  for (const f of flow) {
    if (f.brk) continue; if (f.same) { put(range(A, f.ga), range(B, f.gb), f.ga, f.gb, true); continue; }
    const { c } = f; const inner = (side) => (c.parts && c.how !== 'rewritten' ? bits(c.parts.filter((p) => p[0] !== (side === 'a' ? '+' : '-')).map((p, i) => (i ? p : [p[0], headless(p[1])]))) : null);
    if (f.side === 'from') put(mark(c, el('span', null, ...(inner('a') || [el('del', null, range(A, f.ga))]), note(order.get(c) === 'from' ? 'down' : 'up'))), null, f.ga, null);
    else if (f.side === 'to') put(null, mark(c, el('span', null, el('span.mv', null, ...(inner('b') || [range(B, f.gb)])), note(order.get(c) === 'from' ? 'above' : 'below'))), null, f.gb);
    else put(f.ga ? mark(c, el('span', null, ...(inner('a') || [el('del', null, range(A, f.ga))]))) : null, f.gb ? mark(c, el('span', null, ...(inner('b') || [el('ins', null, range(B, f.gb))]))) : null, f.ga, f.gb);
  }
  ctx.box.append(el('div.dos' + (letters(ctx) ? '' : '.pl'), { 'data-look': 'content' }, el('div.cl', null, ctx.names[0]), el('div.cl', null, ctx.names[1]),
    foldRuns(rows.map((r) => ({ same: r.same, node: () => [el('div' + cls(r.kl), null, ...r.l), el('div' + cls(r.kr), null, ...r.r)] })), 'paragraph', ctx))); return {};
}

painters.code = {
  views: [],
  paint(ctx) {
    const { flow, X, Y } = ctx.part.plan; const out = []; const line = (kind, a, b, ...text) => el('div.l' + kind, null, el('span', null, a < 0 ? '' : String(a + 1)), el('span', null, b < 0 ? '' : String(b + 1)), el('div', null, ...text));
    flow.forEach((f, n) => {
      if (f.same) {
        const list = []; for (let k = 0; k <= f.gb[1] - f.gb[0]; k += 1) list.push(() => line('', f.ga[0] + k, f.gb[0] + k, Y[f.gb[0] + k] || ' ')); const lead = n === 0 ? 0 : 3; const tail = n === flow.length - 1 ? 0 : 3; const draw = (l) => l.map((make) => make());
        if (ctx.all || list.length - lead - tail < 4) out.push(...draw(list)); else out.push(...draw(list.slice(0, lead)), folded(list.length - lead - tail, 'line', () => draw(list.slice(lead, list.length - tail))), ...draw(list.slice(list.length - tail))); return;
      }
      const { c } = f; const box = mark(c, el('div')); const later = [];
      for (const [a, b] of c.rows) {
        if (a < 0) { later.push(line('.mas', -1, b, Y[b] || ' ')); continue; } if (b < 0) { box.append(line('.menos', a, -1, X[a] || ' ')); continue; }
        box.append(...later.splice(0)); const parts = words(X[a], Y[b]); if (parts.some((p) => p[0] === '=')) box.append(line('.cambia', a, b, ...bits(parts))); else box.append(line('.menos', a, -1, X[a] || ' '), line('.mas', -1, b, Y[b] || ' '));
      }
      box.append(...later); out.push(box);
    });
    ctx.box.append(el('div.cd', { 'data-look': 'content' }, out)); return {};
  },
};

// ------------------------------------------------------------------------------------------------------------ painters: tables and fields

const cellOf = (c) => (c && typeof c === 'object' && !Array.isArray(c) && ('v' in c || 'f' in c) ? c.v : c);
const shown = (c) => { const v = cellOf(c); return v === null || v === undefined ? '' : typeof v === 'number' ? num(v, lang(), 4) : typeof v === 'boolean' ? showValue(v, lang()) : typeof v === 'object' ? both(v, lang()) : String(v); };
const LIKE_NUMBER = /^[\s€$£]*[-+−]?[\d.,\s]*\d[\s%€$£a-zA-Z°²³]{0,5}$/;
painters.table = {
  views: [],
  paint(ctx) {
    const { CA, CB, RA, RB, colB, toA, toB } = ctx.part.plan; const l = lang(); const by = new Map(); const at = (op, how, row, col) => `${op} ${how} ${row} ${col}`;
    for (const c of ctx.changes) by.set(at(c.op, ['formula', 'recalculated'].includes(c.how) ? 'cell' : c.how, c.row || '', c.col || ''), c);
    const cols = CB.map((name, j) => ({ i: colB[j], j, name })); CA.forEach((name, i) => { if (colB.includes(i)) return; let to = -1; for (let k = i - 1; k >= 0 && to < 0; k -= 1) to = cols.findIndex((c) => c.i === k); cols.splice(to + 1, 0, { i, j: -1, name }); });
    const right = cols.map((c) => { const all = [...RB.slice(0, 120).map((r) => (c.j < 0 ? '' : r[c.j])), ...RA.slice(0, 60).map((r) => (c.i < 0 ? '' : r[c.i]))].map(shown).filter(Boolean); return all.length > 0 && all.filter((v) => LIKE_NUMBER.test(v) && !/^\d{4}-\d\d/.test(v)).length >= all.length * 0.6; });
    const colMark = (c) => by.get(at(c.j < 0 ? 'remove' : c.i < 0 ? 'add' : 'change', 'column', '', [c.i, c.j])); const side = (c) => (c.j < 0 ? '.fuera' : c.i < 0 ? '.entra' : '');
    const head = el('tr', null, el('th.g', { 'aria-label': t('change') }), cols.map((c, k) => { const m = colMark(c); const th = el('th' + side(c) + (right[k] ? '.r' : ''), null, ...(m && m.op === 'change' ? [el('del', null, m.before), ' ', el('ins', null, m.after)] : [both(c.name, l)])); return m ? mark(m, th) : th; }));
    const rowNode = (i, j) => {
      const fresh = i < 0; const gone = j < 0; const change = by.get(at(fresh ? 'add' : 'remove', 'row', [i, j], '')); const moved = by.get(at('move', 'row', [i, j], ''));
      const gutter = el('td.g', moved ? { title: t('was', i + 1) } : null, fresh ? '+' : gone ? '−' : moved ? `↕ ${i + 1}` : ''); if (moved) mark(moved, gutter);
      const tr = el('tr' + (fresh ? '.entra' : gone ? '.fuera' : ''), null, gutter, cols.map((c, k) => {
        const r = right[k] ? '.r' : ''; const x = i >= 0 && c.i >= 0 ? RA[i][c.i] : null; const y = j >= 0 && c.j >= 0 ? RB[j][c.j] : null;
        if (fresh || gone || c.i < 0 || c.j < 0) { const td = el('td' + r + (fresh || gone ? '' : side(c)), null, shown(gone || c.j < 0 ? x : y)); const m = !fresh && !gone && colMark(c); return m ? mark(m, td) : td; }
        const m = by.get(at('change', 'cell', [i, j], [c.i, c.j])); const text = shown(y); if (!m) return el('td' + r, { title: text.length > 42 ? text : null }, text);
        const inside = m.parts && m.parts.some((p) => p[0] === '=') ? bits(m.parts) : [el('del', null, shown(m.before) || t('empty')), el('ins', null, shown(m.after) || t('empty'))]; const [fa, fb] = m.formula || [];
        return mark(m, el('td.ca' + r, { title: m.delta ? (m.delta > 0 ? '+' : '') + num(m.delta, l, 2) : null }, ...inside, fa !== fb && fb !== shown(y) && fa !== shown(x) ? el('span.fx', null, el('del', null, fa || ''), ' ', el('ins', null, fb || '')) : null));
      }));
      return change ? mark(change, tr) : tr;
    };
    const lost = new Map(); RA.forEach((_, i) => { if (toB[i] >= 0) return; let k = i - 1; while (k >= 0 && toB[k] < 0) k -= 1; const to = k < 0 ? -1 : toB[k]; if (lost.has(to)) lost.get(to).push(i); else lost.set(to, [i]); });
    const busy = new Set(ctx.changes.filter((c) => c.row && c.row[1] >= 0).map((c) => c.row[1])); const rows = []; const drop = (to) => (lost.get(to) || []).forEach((i) => rows.push([i, -1])); drop(-1); RB.forEach((_, j) => { rows.push([toA[j], j, !busy.has(j)]); drop(j); });
    const out = []; const draw = (list) => list.map(([i, j]) => rowNode(i, j));
    const fold = (hidden) => {                                                                      // opened a few hundred at a time: a sheet may have a hundred thousand
      const button = el('button.pliega', { type: 'button', onclick: () => { tr.before(...draw(hidden.splice(0, 300))); if (hidden.length) button.textContent = t('same').row(hidden.length); else tr.remove(); } }, t('same').row(hidden.length));
      const tr = el('tr', null, el('td.pl', { colspan: String(cols.length + 1) }, button)); return tr;
    };
    for (let i = 0; i < rows.length;) {
      let j = i; while (j < rows.length && rows[j][2]) j += 1; if (j === i) { out.push(...draw([rows[i]])); i += 1; continue; }
      const lead = i === 0 ? 0 : 1; const tail = j === rows.length ? 0 : 1; if (j - i - lead - tail < 4 || (ctx.all && j - i < 400)) out.push(...draw(rows.slice(i, j))); else out.push(...draw(rows.slice(i, i + lead)), fold(rows.slice(i + lead, j - tail)), ...draw(rows.slice(j - tail, j))); i = j;
    }
    const sorted = ctx.changes.find((c) => c.how === 'sorted'); if (sorted) ctx.box.append(mark(sorted, el('div.dice', null, `${both(sorted.label, l)}: ${both(sorted.after, l)}`)));
    ctx.box.append(el('div.tb', { 'data-look': 'content', style: `--ancho:${Math.max(280, ctx.host.clientWidth - 24)}px` }, el('table.h-tabla', null, el('thead', null, head), el('tbody', null, out)))); return {};
  },
};

const fields = {
  views: [],
  paint(ctx) {
    const l = lang(); const swatch = (v) => (typeof v === 'string' && /^#[0-9a-f]{3,8}$/i.test(v) ? el('i.mu', { style: `background:${v}` }) : null);
    const inside = (v) => (v && typeof v === 'object' && !Array.isArray(v) && !('es' in v || 'en' in v) ? Object.entries(v).filter(([, x]) => x !== null && typeof x !== 'object').map(([k, x]) => `${k}: ${showValue(x, l)}`).join('\n') : showValue(v, l));
    const side = (c, k) => { if (c.op === 'move') return [String(k === '-' ? c.before : c.after)]; if (c.op === (k === '-' ? 'add' : 'remove')) return ['']; if (c.parts && c.parts.some((p) => p[0] === '=')) return bits(c.parts.filter((p) => p[0] === '=' || p[0] === k)); const v = k === '-' ? c.before : c.after; return [el(k === '-' ? 'del' : 'ins', null, swatch(v), inside(v))]; };
    ctx.box.append(el('div.fi', { 'data-look': 'content' }, el('div.cl', null, el('span', null, t('field')), el('span', null, ctx.names[0]), el('span', null, ctx.names[1])),
      [...ctx.changes].sort((x, y) => (x.minor ? 1 : 0) - (y.minor ? 1 : 0)).map((c) => mark(c, el('div', null, el('span', null, both(c.label, l)), el('span.v', null, ...side(c, '-')), el('span.v', null, ...side(c, '+'))))))); return {};
  },
};
painters.json = fields; painters.facts = fields; painters.colors = fields;

// ------------------------------------------------------------------------------------------------------------ painters: pictures

painters.image = {
  views: [['curtain', 'curtain'], ['blink', 'blink'], ['difference', 'difference'], ['sides', 'sides']],
  paint(ctx) {
    const { x, y, view } = ctx; const px = ctx.part.plan.pixels; const [wa, ha] = px ? px.sizes[0] : [x.width || 4, x.height || 3]; const [wb, hb] = px ? px.sizes[1] : [y.width || wa, y.height || ha]; const same = !px || !px.shape; const W = same ? wb : Math.max(wa, wb); const H = same ? hb : Math.max(ha, hb);
    const box = el('div.im', { style: `--alto:${Math.round((H / W) * Math.max(300, ctx.host.clientWidth))}px` }); ctx.box.append(box); const twin = view === 'sides';
    const layer = (block, w, h, kind = '') => { const img = el('img', { src: block.src, alt: block.alt || '', draggable: false }); if (!same) img.style.cssText = `inset:auto;left:0;top:0;width:${(w / W) * 100}%;height:${(h / H) * 100}%`; const lz = el('div.lz' + kind, null, img); return { node: el('div.capa', null, lz), lz }; };
    const under = layer(x, wa, ha); const over = layer(y, wb, hb, view === 'difference' ? '.gris' : ''); const cam = { k: 1, x: 0, y: 0 }; let zone = null; const main = px && px.regions && px.regions[0]; let curtain = main ? Math.max(0.1, Math.min(0.9, (main.box[0] + main.box[2]) / 2)) : 0.5; let timer = 0; let showing = true;
    const names = [el('span.et', { style: 'left:10px' }, ctx.names[0]), el('span.et', { style: 'right:10px' }, ctx.names[1])]; const hand = el('button.mano', { type: 'button', role: 'slider', 'aria-label': t('curtain'), 'aria-valuemin': '0', 'aria-valuemax': '100' });
    if (view === 'difference') {
      box.append(over.node); if (px) { const canvas = el('canvas'); [canvas.width, canvas.height] = px.size; const pen = canvas.getContext('2d'); const picture = pen.createImageData(...px.size); px.map.forEach((v, i) => { if (v) picture.data.set([236, Math.max(60, 190 - v * 0.5), 60, Math.min(235, 60 + v)], i * 4); }); pen.putImageData(picture, 0, 0); over.lz.append(canvas); }
    } else box.append(under.node, over.node, ...names, ...(view === 'curtain' ? [hand] : []));
    const frame = () => { const w = box.clientWidth / (twin ? 2 : 1); const h = box.clientHeight; const s = (Math.min(w / W, h / H, 4) || 1) * cam.k; return { w, h, s, x: (w - W * s) / 2 + cam.x, y: (h - H * s) / 2 + cam.y }; };
    const draw = () => {
      const f = frame(); for (const { lz } of [under, over]) lz.style.cssText = `width:${W * f.s}px;height:${H * f.s}px;transform:translate(${f.x}px,${f.y}px);image-rendering:${f.s > 3 ? 'pixelated' : 'auto'}`;
      if (view === 'curtain') { const to = Math.max(0, Math.min(f.w, f.x + curtain * W * f.s)); over.node.style.clipPath = `inset(0 0 0 ${to}px)`; hand.style.left = to + 'px'; hand.setAttribute('aria-valuenow', String(Math.round(curtain * 100))); }
      if (view === 'blink') { over.node.style.visibility = showing ? 'visible' : 'hidden'; names[0].hidden = showing; names[1].hidden = !showing; } if (twin) { under.node.style.right = '50%'; over.node.style.left = '50%'; names[1].style.cssText = 'left:calc(50% + 10px)'; }
      box.querySelectorAll('.zona').forEach((z) => z.remove()); if (zone) for (const off of twin ? [0, f.w] : [0]) box.append(el('div.zona', { style: `left:${off + f.x + zone[0] * W * f.s - 3}px;top:${f.y + zone[1] * H * f.s - 3}px;width:${(zone[2] - zone[0]) * W * f.s + 6}px;height:${(zone[3] - zone[1]) * H * f.s + 6}px` }));
    };
    const hold = () => { const f = frame(); const mx = Math.max(0, (W * f.s - f.w) / 2 + 40); const my = Math.max(0, (H * f.s - f.h) / 2 + 40); cam.x = cam.k > 1.001 ? Math.max(-mx, Math.min(mx, cam.x)) : 0; cam.y = cam.k > 1.001 ? Math.max(-my, Math.min(my, cam.y)) : 0; };
    const zoom = (by, cx, cy) => { const f = frame(); const k = Math.max(1, Math.min(24, cam.k * by)); const q = k / cam.k - 1; cam.x -= (cx - f.w / 2 - cam.x) * q; cam.y -= (cy - f.h / 2 - cam.y) * q; cam.k = k; hold(); draw(); };
    const local = (e) => { const r = box.getBoundingClientRect(); return [(e.clientX - r.left) % (r.width / (twin ? 2 : 1)), e.clientY - r.top]; }; const pull = (to) => { const f = frame(); curtain = Math.max(0, Math.min(1, (to - f.x) / (W * f.s))); draw(); };
    box.addEventListener('wheel', (e) => { if (!e.ctrlKey && cam.k <= 1 && e.deltaY > 0) return; e.preventDefault(); zoom(Math.exp(-e.deltaY * 0.0016), ...local(e)); }, { passive: false }); box.addEventListener('dblclick', (e) => { if (cam.k > 1) { cam.k = 1; hold(); draw(); } else zoom(3, ...local(e)); });
    const points = new Map(); let pinch = 0; let pulling = false; let far = 0;
    box.addEventListener('pointerdown', (e) => { if (e.button) return; box.setPointerCapture(e.pointerId); points.set(e.pointerId, [e.clientX, e.clientY]); far = 0; pulling = view === 'curtain' && points.size === 1 && (e.target === hand || cam.k <= 1); if (pulling) pull(local(e)[0]); });
    box.addEventListener('pointermove', (e) => {
      const last = points.get(e.pointerId); if (!last) return; points.set(e.pointerId, [e.clientX, e.clientY]); far += Math.abs(e.clientX - last[0]) + Math.abs(e.clientY - last[1]);
      if (points.size === 2) { const [p, q] = [...points.values()]; const d = Math.hypot(p[0] - q[0], p[1] - q[1]); if (pinch) zoom(d / pinch, ...local({ clientX: (p[0] + q[0]) / 2, clientY: (p[1] + q[1]) / 2 })); pinch = d; pulling = false; return; }
      if (pulling) { pull(local(e)[0]); return; } cam.x += e.clientX - last[0]; cam.y += e.clientY - last[1]; hold(); draw();
    });
    const turn = () => { showing = !showing; draw(); }; const up = (e) => { points.delete(e.pointerId); pinch = 0; if (points.size) return; pulling = false; if (e.type === 'pointerup' && view === 'blink' && far < 6) { clearInterval(timer); turn(); } }; box.addEventListener('pointerup', up); box.addEventListener('pointercancel', up);
    if (view === 'blink' && !reduced()) timer = setInterval(turn, 650); const watch = new ResizeObserver(() => { hold(); draw(); }); watch.observe(box);
    return {
      go(c) {
        zone = (c && c.box) || null; cam.k = 1; hold();
        if (zone) { const f = frame(); const k = Math.min(6, 0.6 / Math.max(((zone[2] - zone[0]) * W * f.s) / f.w, ((zone[3] - zone[1]) * H * f.s) / f.h)); if (k > 1.6) { cam.k = k; cam.x = (0.5 - (zone[0] + zone[2]) / 2) * W * f.s * k; cam.y = (0.5 - (zone[1] + zone[3]) / 2) * H * f.s * k; hold(); } curtain = (zone[0] + zone[2]) / 2; }
        draw();
      },
      key(e) {
        const step = e.shiftKey ? 0.1 : 0.02; if (view === 'curtain' && /^Arrow(Left|Right)$/.test(e.key)) { curtain = Math.max(0, Math.min(1, curtain + (e.key === 'ArrowLeft' ? -step : step))); draw(); return true; }
        if (view === 'blink' && e.key === ' ') { clearInterval(timer); turn(); return true; } if (e.key === '+' || e.key === '-') { zoom(e.key === '+' ? 1.4 : 1 / 1.4, box.clientWidth / 2, box.clientHeight / 2); return true; } if (e.key === '0') { cam.k = 1; hold(); draw(); return true; } return false;
      },
      stop() { clearInterval(timer); watch.disconnect(); },
    };
  },
};

/** What nobody knows how to compare inside: the two, one beside the other. */
const pair = {
  views: [],
  paint(ctx) {
    const stops = []; const side = (block, view, name, said) => { if (!block || block.lost) return el('div', null, el('div.cl', null, name), el('div.nada', null, block ? t('unkept') : said)); const hold = el('div', { style: 'position:absolute;inset:0' }); stops.push(paint(hold, { ...view, blocks: [block] }, { block: 0 })); return el('div', null, el('div.cl', null, name), el('div.ver', null, hold)); };
    if (ctx.part.unknown) ctx.box.append(el('div.dice', null, t('dont'))); ctx.box.append(el('div.par', null, side(ctx.x, ctx.X, ctx.names[0], t('none')), side(ctx.y, ctx.Y, ctx.names[1], t('now')))); return { stop: () => stops.forEach((f) => f()) };
  },
};

// ------------------------------------------------------------------------------------------------------------ the element's inside

export class CompareView {
  constructor(host) { this.host = host; this.turn = 0; this.result = null; this.at = -1; this.part = 0; this.view = ''; this.all = false; this.off = new Set(); this.inside = null; this.raiz = null; this.onKey = (e) => this.key(e); host.addEventListener('keydown', this.onKey); }

  stop() { this.turn += 1; this.inside?.stop?.(); this.inside = null; this.size?.disconnect(); this.host.removeEventListener('keydown', this.onKey); }

  get choosing() { return this.host.hasAttribute('choose'); }

  get bare() { return this.host.hasAttribute('bare'); }

  get names() { return [this.host.getAttribute('before-label') || t('before'), this.host.getAttribute('after-label') || t('after')]; }

  tell(name, detail) { this.host.dispatchEvent(new CustomEvent(name, { bubbles: true, composed: true, detail })); }

  async show(before, after) {
    const turn = ++this.turn; await styled; if (turn !== this.turn) return; const { host } = this; this.inside?.stop?.(); this.inside = null;
    if (!this.raiz) { this.raiz = shade(host); host.shadowRoot.adoptedStyleSheets = [...host.shadowRoot.adoptedStyleSheets, ...sheets]; this.raiz.style.display = 'block'; this.raiz.style.height = '100%'; }
    host.toggleAttribute('data-alto', Boolean(host.style.height || host.style.flex || host.hasAttribute('fill')));
    this.bar = el('div.cb', { hidden: true }); this.body = el('div.cu', null, el('div.escena', null, el('div.espera', null, el('span.h-carga', null, t('loading'))))); this.foot = el('div.pi', { hidden: true }); this.box = el('div.cmp', { tabindex: '-1' }, this.bar, this.body, this.foot); this.raiz.replaceChildren(this.box);
    const measure = () => { const small = host.clientWidth < 620; if (small === this.small) return; this.small = small; this.box.classList.toggle('es', small); if (this.result) { const { at } = this; this.draw(); this.at = at; this.point(false); this.feet(); } }; this.small = undefined; this.result = null; measure(); this.size?.disconnect(); this.size = new ResizeObserver(measure); this.size.observe(host);
    try {
      const got = await Promise.all([before, after].map(read)); if (turn !== this.turn) return;
      const dress = () => { if (sheets.some((x) => !host.shadowRoot.adoptedStyleSheets.includes(x))) host.shadowRoot.adoptedStyleSheets = [...new Set([...host.shadowRoot.adoptedStyleSheets, ...sheets])]; };
      const peek = (paint) => { if (turn !== this.turn) return; dress(); this.inside?.stop?.(); const place = el('div.escena'); this.body.replaceChildren(place); this.inside = paint({ box: place, names: this.names, small: this.small, host }) || null; };
      const [X, Y] = await withFiles(asView(got[0], got[1]), asView(got[1], got[0]), peek); if (turn !== this.turn) return; dress();
      this.given = got; this.X = X; this.Y = Y; this.result = compare(X, Y); this.off = new Set(); this.at = -1; this.part = Math.max(0, this.result.parts.findIndex((p) => !p.same)); this.draw(); this.tell('hoard-compare', { result: plain(this.result) });
    } catch (error) { if (turn !== this.turn) return; this.result = null; this.inside?.stop?.(); this.inside = null; const said = error && error.status === 404 ? t('gone') : (error && error.message) || t('failed'); this.body.replaceChildren(el('div.vacio', { role: 'alert' }, said)); this.tell('hoard-compare', { result: null, error: said }); }
  }

  draw() {
    const { result } = this; const part = result.parts[this.part]; const l = lang(); this.inside?.stop?.(); this.inside = null; const painter = (part && part.a >= 0 && part.b >= 0 && !part.unknown && painters[part.as]) || pair;
    const views = this.small && painter.small ? painter.views.filter((v) => painter.small.includes(v[0])) : painter.views; const wanted = this.view || this.host.getAttribute('view') || ''; const view = (views.find((v) => v[0] === wanted) || views[0] || [''])[0];
    const seg = (items, on, pick) => el('div.h-seg', { role: 'group' }, items.map(([id, text]) => el('button', { type: 'button', 'aria-pressed': String(id === on), onclick: () => pick(id) }, text))); const again = () => { const { at } = this; this.draw(); this.at = at; this.point(true); this.feet(); };
    this.bar.hidden = this.bare; const long = part && !part.same && painter !== pair && ['text', 'code', 'table', 'document'].includes(part.as);
    this.bar.replaceChildren(...[el('div.res', { role: 'status' }, both(result.summary, l)), result.parts.length > 1 ? seg(result.parts.map((p, i) => [i, PART[p.as][l === 'es' ? 0 : 1]]), this.part, (i) => { this.part = i; this.at = -1; this.draw(); }) : null,
      views.length > 1 ? seg(views.map(([id, name]) => [id, t(name)]), view, (id) => { this.view = id; again(); }) : null, long ? el('button.h-btn.h-btn-0', { type: 'button', onclick: () => { this.all = !this.all; again(); } }, this.all ? t('only') : t('all')) : null].filter(Boolean));
    this.body.replaceChildren(); if (!part) { this.body.append(el('div.vacio', null, both(result.summary, l))); this.feet(); return; }
    const title = result.changes.find((c) => c.how === 'title'); if (title) this.body.append(mark(title, el('div.dice', null, `${both(title.label, l)}: `, ...bits(title.parts))));
    if (part.partial) this.body.append(el('div.dice', null, t('partial')));
    const place = el('div.escena'); this.body.append(place); this.inside = painter.paint({ box: place, part, x: part.a < 0 ? null : this.X.blocks[part.a], y: part.b < 0 ? null : this.Y.blocks[part.b], X: this.X, Y: this.Y, view, names: this.names, all: this.all, small: this.small, literary: /^(writer|babel|scheherazade)$/.test((parse(this.Y.uri || this.X.uri || '') || {}).app || ''),
      changes: result.changes.filter((c) => c.part === this.part), host: this.host, go: (id) => this.go(id, { scroll: false }) }) || {};
    for (const id of this.off) this.dim(id); this.feet();
    this.body.onclick = (e) => { const path = e.composedPath(); const node = path.find((n) => n instanceof HTMLElement && n.dataset.c); if (node && !path.some((n) => n instanceof HTMLButtonElement)) this.go(node.dataset.c, { scroll: false }); };
  }

  /** The bar at the foot: which change is in front, the way to the others, and what stays. */
  feet() {
    const list = this.result.changes; this.foot.hidden = !list.length || (this.bare && !this.choosing); if (!list.length) return; const c = list[this.at]; const l = lang(); const told = c ? [both(c.label, l), both(whatIs(c), l)].filter(Boolean).join(': ') : ''; const on = c && !this.off.has(c.id);
    const step = (dir, label, ic) => el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': label, title: `${label} (${dir > 0 ? 'J' : 'K'})`, onclick: () => this.step(dir) }, icon(ic));
    const act = (word, key, run, pressed) => el('button.h-btn.h-btn-s' + (c ? '' : '.h-btn-0'), { type: 'button', ...(c ? { 'aria-pressed': String(pressed) } : {}), onclick: run }, word, key && !this.small ? el('kbd.h-tecl', null, key) : null);
    this.foot.replaceChildren(...[step(-1, t('previous'), 'previous'), el('span.cuantos', null, c ? t('of', this.at + 1, list.length) : String(list.length)), step(1, t('next'), 'next'), el('span.que', { 'aria-live': 'polite', title: c ? told : null }, c ? told : this.choosing ? t('staying', list.length - this.off.size, list.length) : ''),
      ...(!this.choosing ? [] : c ? [act(t('keep'), 'A', () => this.keep([c.id]), on), act(t('discard'), 'X', () => this.discard([c.id]), !on)] : [act(t('keepAll'), '', () => this.keep('all')), act(t('discardAll'), '', () => this.discard('all'))])]);
  }

  step(dir) { const n = this.result ? this.result.changes.length : 0; if (!n) return null; return this.go(this.result.changes[this.at < 0 ? (dir > 0 ? 0 : n - 1) : (this.at + dir + n) % n].id); }
  next() { return this.step(1); }
  previous() { return this.step(-1); }

  go(id, { scroll = true } = {}) {
    const { result } = this; const at = result ? result.changes.findIndex((c) => c.id === id) : -1; if (at < 0) return null; const c = result.changes[at]; if (c.part >= 0 && c.part !== this.part) { this.part = c.part; this.draw(); }
    this.at = at; this.point(scroll); this.feet(); this.tell('hoard-compare-go', { change: plain({ ...result, changes: [c] }).changes[0] }); return c;
  }

  point(scroll) {
    const c = this.result && this.result.changes[this.at]; this.body.querySelectorAll('.aqui').forEach((n) => n.classList.remove('aqui')); this.inside?.go?.(c || null); if (!c) return; const nodes = [...this.body.querySelectorAll(`[data-c="${c.id}"]`)]; nodes.forEach((n) => n.classList.add('aqui'));
    if (scroll && nodes.length) nodes[nodes.length - 1].scrollIntoView({ block: 'center', inline: 'nearest', behavior: reduced() || this.result.changes.length > 200 ? 'auto' : 'smooth' });
  }

  dim(id) { this.body.querySelectorAll(`[data-c="${id}"]`).forEach((n) => n.classList.toggle('no', this.off.has(id))); }

  choose(ids, no) {
    if (!this.result) return null; const every = this.result.changes.map((c) => c.id); for (const id of ids === 'all' ? every : [].concat(ids)) { if (no) this.off.add(id); else this.off.delete(id); this.dim(id); }
    this.feet(); const view = this; const detail = { kept: every.filter((id) => !this.off.has(id)), discarded: [...this.off], get merged() { return view.merged; } }; this.tell('hoard-compare-choose', detail); return detail;
  }
  keep(ids = 'all') { return this.choose(ids, false); }
  discard(ids = 'all') { return this.choose(ids, true); }

  /** The mix of what was chosen, the same kind of value that was given. */
  get merged() { return this.result ? merge(this.given[0], this.given[1], this.result.changes.map((c) => c.id).filter((id) => !this.off.has(id))) : null; }

  key(e) {
    if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey || !this.result) return; const node = e.composedPath()[0]; if (node instanceof Element && node.matches('input,textarea,select,[contenteditable]')) return; const key = e.key.toLowerCase(); const c = this.result.changes[this.at]; let did = true;
    if (key === 'j') this.next(); else if (key === 'k') this.previous(); else if (this.choosing && c && key === 'a') { this.keep([c.id]); this.next(); } else if (this.choosing && c && key === 'x') { this.discard([c.id]); this.next(); } else did = Boolean(this.inside?.key?.(e)); if (did) { e.preventDefault(); e.stopPropagation(); }
  }
}

/** The comparison in a window over the page, like the look of Space. With `apply(merged, {kept, discarded})` a button hands over the mix of what was chosen and the window closes. */
export function openWindow(before, after, { title = '', choose = false, onChoose = null, apply = null, applyLabel = '', labels = null, from = null, view = '' } = {}) {
  const box = windowed('h-vistazo', title || t('compare'), {}); const node = document.createElement('hoard-compare'); node.style.height = '100%'; if (choose || apply) node.setAttribute('choose', ''); if (view) node.setAttribute('view', view); if (labels) { node.setAttribute('before-label', labels[0]); node.setAttribute('after-label', labels[1]); }
  let chosen = null; const take = () => { if (!node.result) return; const every = node.result.changes.map((c) => c.id); const detail = chosen || { kept: every, discarded: [] }; if (!detail.kept.length) return; const { merged } = node; box.close(); apply(merged, detail); };
  const hand = apply ? el('button.h-btn.h-btn-1', { type: 'button', disabled: true, title: 'Ctrl Enter', onclick: take }, applyLabel || t('apply')) : '';
  if (apply) node.addEventListener('hoard-compare', () => { hand.disabled = !node.result || node.result.same; });
  node.addEventListener('hoard-compare-choose', (e) => { chosen = e.detail; if (apply) hand.disabled = !chosen.kept.length; onChoose?.(e.detail); }); node.data = { before, after };
  box.panel.replaceChildren(el('div.cab', null, el('b.corta', null, title || t('compare')), el('span.crece'), hand, el('button.h-btn.h-btn-0.h-btn-i', { type: 'button', 'aria-label': t('close'), title: 'Esc', onclick: () => box.close() }, icon('x'))), el('div', { style: 'flex:1;min-height:0' }, node)); box.panel.style.display = 'flex'; box.panel.style.flexDirection = 'column'; box.panel.focus({ preventScroll: true });
  box.key = (e) => { if (apply && e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); take(); } else if (!e.composedPath().includes(node)) node.key(e); }; box.after = () => { if (from && from.isConnected && from.focus) from.focus({ preventScroll: true }); }; return { close: box.close, element: node };
}
