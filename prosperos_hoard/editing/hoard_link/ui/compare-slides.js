// compare-slides.js: decks and albums, one against the other (docs/commons/compare.md). A strip with every slide, what is
// new, what is out and what moved; under it, the slide in front with the curtain, the blink and the difference of a picture.
import { kit } from './gestures.js';

const { el, lang } = kit;
const say = (es, en) => (lang() === 'es' ? es : en);

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
.di{display:flex;flex-direction:column;height:100%}.di>.pl{flex:1;min-height:0;position:relative}:host(:not([data-alto])) .di{height:auto}
.di>.tira{display:flex;gap:8px;flex:none;overflow-x:auto;padding:10px 12px 8px;border-bottom:1px solid var(--hoard-linea);scrollbar-width:thin;scrollbar-color:var(--hoard-tecla-alta) transparent;overscroll-behavior-x:contain}
.di .pz{flex:none;height:58px;width:min-content;position:relative;border-radius:2px;background:var(--hoard-pozo);cursor:pointer;padding:0 0 18px;box-sizing:content-box;outline-offset:3px}
.di .pz img{height:58px;width:auto;min-width:30px;max-width:140px;object-fit:contain;display:block;border-radius:2px;box-shadow:0 0 0 1px var(--hoard-linea)}
.di .pz span{position:absolute;left:0;right:0;bottom:0;font-size:var(--hoard-f0);line-height:16px;color:var(--hoard-tinta-3);text-align:center;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.di .pz.igual img{opacity:.42}.di .pz:not(.igual) span{color:var(--hoard-tinta)}.di .pz.igual:hover img{opacity:.8}
.di .pz.entra img{box-shadow:0 0 0 2px var(--hoard-acento)}.di .pz.cambia img,.di .pz.mueve img{box-shadow:0 0 0 1px var(--hoard-acento-bajo)}.di .pz.fuera img{box-shadow:0 0 0 2px var(--hoard-quitado);opacity:.5}.di .pz.fuera span{text-decoration:line-through;color:var(--hoard-quitado)}
.di .pz.no img{filter:grayscale(1)}.di .pz[aria-current=true]{outline:2px solid var(--hoard-acento)}.di .pz.aqui{outline:2px solid var(--hoard-acento);outline-offset:3px;border-radius:2px}
.di .sola{position:relative;height:100%;min-height:260px;background:var(--hoard-pozo);display:grid;place-items:center}:host(:not([data-alto])) .di .sola{height:min(68vh,520px)}.di .sola img{max-width:100%;max-height:100%;position:absolute;inset:0;margin:auto}
.es .di .pz,.es .di .pz img{height:44px}
`);

export function install({ loaders, painters, sheets }) {
  if (painters.gallery) return; sheets.push(sheet);
  loaders.gallery = async (block) => {
    const images = [...(block.images || [])]; let next = 0;                    // six at a time: an album can have hundreds
    await Promise.all(Array.from({ length: 6 }, async () => { while (next < images.length) { const k = next; next += 1; images[k] = await loaders.image({ side: 560, ...images[k], as: 'image' }).catch(() => images[k]); } })); return { ...block, images };
  };
  painters.gallery = {
    views: painters.image.views,
    paint(ctx) {
      const { pairs } = ctx.part.plan; const A = ctx.x.images || [ctx.x]; const B = ctx.y.images || [ctx.y]; let inner = {}; let now = null; const slot = el('div.pl'); const cells = new Map();
      const kindOf = (p) => (!p.c ? '.igual' : { add: '.entra', remove: '.fuera', move: '.mueve', change: '.cambia' }[p.c.op]); const number = (p) => (p.j < 0 ? String(p.i + 1) : p.c && p.c.op === 'move' ? `${p.i + 1} → ${p.j + 1}` : String(p.j + 1));
      const show = (p) => {
        if (now === p) return; now = p; inner.stop?.(); slot.replaceChildren(); for (const [q, node] of cells) node.setAttribute('aria-current', String(q === p)); const [x, y] = [p.i < 0 ? null : A[p.i], p.j < 0 ? null : B[p.j]];
        if (x && y) inner = painters.image.paint({ ...ctx, box: slot, x, y, part: { plan: { pixels: p.pixels || (x.pixels && y.pixels ? { size: [1, 1], map: new Uint8Array(1), sizes: [x.pixels.full, y.pixels.full], shape: null } : null) } } }) || {};
        else { inner = {}; slot.append(el('div.sola', null, el('img', { src: (x || y).src, alt: (x || y).alt || '' }), el('span.et', { style: 'left:10px' }, x ? say('Ya no está', 'It is out') : say('Nueva', 'New')))); }
        const node = cells.get(p); const strip = node.parentElement; if (strip) strip.scrollTo({ left: node.offsetLeft - strip.clientWidth / 2 + node.clientWidth / 2, behavior: 'auto' });
      };
      const strip = el('div.tira', { role: 'group', 'aria-label': say('Todas', 'All of them') }, pairs.map((p) => {
        const it = p.j < 0 ? A[p.i] : B[p.j]; const node = el('div.pz' + kindOf(p), { tabindex: '0', role: 'button', title: (it.alt && String(it.alt)) || null, ...(p.c ? { 'data-c': p.c.id } : {}), onclick: () => show(p), onkeydown: (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); node.click(); } } }, el('img', { src: it.src, alt: it.alt || '', loading: 'lazy', draggable: false }), el('span', null, number(p)));
        cells.set(p, node); return node;
      }));
      ctx.box.append(el('div.di', null, strip, slot)); show(pairs.find((p) => p.c) || pairs[0]);
      return { go(c) { const p = c && pairs.find((q) => q.c === c); if (p) show(p); }, key: (e) => (e.key === ' ' && e.target?.closest?.('.pz') ? false : Boolean(inner.key?.(e))), stop: () => inner.stop?.() };
    },
  };
}
