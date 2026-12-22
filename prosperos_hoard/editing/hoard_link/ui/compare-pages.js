// compare-pages.js: how <hoard-compare> shows two documents: their pages as they are, one beside the other, with each change
// marked where it is; one page at a time on a phone, and B to see the one of before in its place; or only the text. The pages come
// from the Hub (hoard_link/hub/compare_pages.py). hoard_link/ui/compare-pages.js is canonical; js/hoard-commons/compare-pages.js is its copy.
import { kit } from './gestures.js';

const { ask, el, lang } = kit;
const say = (es, en) => (lang() === 'es' ? es : en);

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
.ho{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px 14px;max-width:1500px;margin:0 auto;padding:4px 16px 40px}.ho.una{grid-template-columns:minmax(0,1fr);max-width:900px}
.ho>.cl{position:sticky;top:0;z-index:2;padding:8px 0;font:500 var(--hoard-f1)/18px var(--hoard-sans);color:var(--hoard-tinta-3);background:var(--hoard-base)}.ho>.pliega{grid-column:1/-1;margin:0}
.hj{position:relative;background:#fff;box-shadow:0 0 0 1px var(--hoard-linea);border-radius:2px;overflow:hidden}.hj img{position:absolute;inset:0;width:100%;height:100%;display:block}.hj .pn{position:absolute;right:6px;bottom:4px;font:400 var(--hoard-f0)/16px var(--hoard-sans);color:#6b6b68;pointer-events:none}
.hj.falta{background:none;box-shadow:inset 0 0 0 1px var(--hoard-linea-suave);display:grid;place-items:center;color:var(--hoard-tinta-3)}
.hj i{position:absolute;mix-blend-mode:multiply;border-radius:1px;cursor:pointer;scroll-margin:110px}.hj i.mas{background:rgba(236,178,50,.42)}.hj i.menos{background:rgba(224,92,72,.30)}.hj i.foto{mix-blend-mode:normal;background:none;outline:3px solid rgb(236,178,50);outline-offset:-1px}.hj i.foto.menos{outline-color:rgb(224,92,72)}
.hj i.fino{width:3px;margin-left:-1px;background:rgb(224,92,72);mix-blend-mode:normal}
.hj i.mas.aqui{background:rgba(236,170,30,.82)}.hj i.menos.aqui{background:rgba(224,92,72,.58)}.hj i.foto.aqui{background:none;outline-width:5px}.hj i.aqui:not(.foto){outline:none}.hj i.fino.aqui{background:rgb(176,40,20);width:5px}.hj i.no{background:rgba(120,120,120,.16);outline-color:rgb(150,150,150)}
.ho.antes .hj .nu,.ho .hj .vi{visibility:hidden}.ho.antes .hj .vi{visibility:visible}
.avisa{position:sticky;top:0;z-index:2;display:flex;gap:8px;align-items:center;padding:8px 0;background:var(--hoard-base)}
`);

const DRAWN = 1100;
/** Where the Hub reads the file from: its own address, whatever door the page goes through. */
const fileOf = (src) => { const at = String(src || '').indexOf('/api/things/asset'); return at < 0 ? '' : String(src).slice(at); };
const doorOf = (src) => String(src).slice(0, String(src).indexOf('/api/things/asset'));

export function install({ loaders, pairers, painters, sheets, foldRuns }) {
  if (painters.document) return; sheets.push(sheet);
  loaders.document = async (block) => { const src = fileOf(block.src); if (block.sheets || block.lost || !src) return block; const got = await ask('/api/compare/sheets?src=' + encodeURIComponent(src)); return { ...block, sheets: got }; };
  // of two documents, when one has no pages (Word against its PDF), the words are compared
  pairers.document = async (x, y) => { if (!x.sheets || !y.sheets || (x.sheets.pages.length && y.sheets.pages.length)) return y; for (const b of [x, y]) Object.assign(b, { as: 'text', format: 'plain', text: b.sheets.text }); return y; };
  painters.document = { views: [['sides', 'sides'], ['page', 'page'], ['text', 'text']], small: ['page', 'text'], paint: (ctx) => (ctx.view === 'text' ? painters.text.paint({ ...ctx, view: 'together', y: { ...ctx.y, as: 'text', text: ctx.y.sheets.text } }) : paint(ctx, foldRuns)) };
}

function paint(ctx, foldRuns) {
  const sides = [ctx.x, ctx.y]; const one = ctx.view === 'page'; const { sheets } = ctx.part.plan; const pageOf = (k, n) => (n >= 0 ? sides[k].sheets.pages[n] : null); const marks = [new Map(), new Map()];
  const put = (k, box, c, kind) => { const list = marks[k].get(box[0]) || []; list.push([box, c, kind]); marks[k].set(box[0], list); };
  for (const c of ctx.changes) {
    const picture = c.how === 'picture' ? '.foto' : ''; for (const b of c.boxes[0]) put(0, b, c, '.menos' + picture); for (const b of c.boxes[1]) put(1, b, c, '.mas' + picture);
    if (c.op === 'change' && !picture && c.boxes[0].length && !c.boxes[1].length && c.after) { const at = ctx.part.plan.after?.(c); if (at) put(1, at, c, '.fino'); }                       // something went from inside a sentence: a hair where it was
  }
  const foto = (kind) => kind.endsWith('.foto'); const drawn = (k, n) => el('img', { src: `${doorOf(sides[k].src)}/api/compare/page?src=${encodeURIComponent(fileOf(sides[k].src))}&n=${n}&w=${DRAWN}`, alt: say(`Página ${n + 1}`, `Page ${n + 1}`), loading: 'lazy', decoding: 'async', draggable: false });
  const over = (k, n) => (marks[k].get(n) || []).map(([b, c, kind]) => el('i' + kind, { 'data-c': c.id, title: c.before || c.after ? String(c.op === 'remove' ? c.before : c.after || '').slice(0, 200) || null : null, style: `left:${b[1] * 100}%;top:${(b[2] + (foto(kind) ? 0 : (b[4] - b[2]) * 0.1)) * 100}%;${kind === '.fino' ? '' : `width:${(b[3] - b[1]) * 100}%;`}height:${(b[4] - b[2]) * (foto(kind) ? 100 : 82)}%` }));
  const leaf = (k, n) => { const size = pageOf(k, n); if (!size) return el('div.hj.falta', { style: 'min-height:120px' }, k ? say('Esta página ya no está', 'This page is out') : say('No estaba', 'It was not there')); return el('div.hj', { style: `aspect-ratio:${size[0]}/${size[1]}` }, drawn(k, n), ...over(k, n), el('span.pn', null, String(n + 1))); };
  const both = ([i, j]) => { const size = pageOf(1, j) || pageOf(0, i); return el('div.hj', { style: `aspect-ratio:${size[0]}/${size[1]}` }, j >= 0 ? el('div.nu', { style: 'position:absolute;inset:0' }, drawn(1, j), ...over(1, j)) : null, i >= 0 ? el(j >= 0 ? 'div.vi' : 'div', { style: 'position:absolute;inset:0' }, drawn(0, i), ...over(0, i)) : null, el('span.pn', null, j >= 0 ? String(j + 1) : say(`${i + 1}, ya no está`, `${i + 1}, out`))); };
  const list = sheets.map(([i, j]) => ({ same: !(marks[0].get(i)?.length || marks[1].get(j)?.length || i < 0 || j < 0), node: () => (one ? [both([i, j])] : [leaf(0, i), leaf(1, j)]) })); if (list.every((r) => r.same)) list.forEach((r) => { r.same = false; });
  const hold = el('div.ho' + (one ? '.una' : ''), { 'data-look': 'content' });
  if (one) { const press = el('div.h-seg', { role: 'group' }, ctx.names.map((name, k) => el('button', { type: 'button', 'aria-pressed': String(k === 1), onclick: () => turn(k === 0) }, name))); hold.append(el('div.avisa', null, press, ctx.small ? null : el('kbd.h-tecl', null, 'B'))); hold.press = press; } else hold.append(el('div.cl', null, ctx.names[0]), el('div.cl', null, ctx.names[1]));
  const turn = (old) => { hold.classList.toggle('antes', old); [...hold.press.children].forEach((b, k) => b.setAttribute('aria-pressed', String((k === 0) === old))); };
  hold.append(...foldRuns(list, 'page', { all: ctx.all, around: 0, least: 2 })); ctx.box.append(hold);
  return { go(c) { if (one && c) turn(c.op === 'remove'); }, key(e) { if (one && e.key.toLowerCase() === 'b') { turn(!hold.classList.contains('antes')); return true; } return false; } };
}
