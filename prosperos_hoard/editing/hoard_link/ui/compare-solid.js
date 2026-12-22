// compare-solid.js — how <hoard-compare> paints two solids: both in the same camera, how far apart they are in millimetres and
// the sizes that change (docs/commons/compare.md). compare-view.js loads it the first time a mesh is compared; the arithmetic
// is in compare-mesh.js, in a worker. hoard_link/ui/compare-solid.js is canonical; js/hoard-commons/compare-solid.js is its copy.

import { both, num } from './compare.js';
import { t } from './compare-view.js';
import { kit } from './gestures.js';

const { el, lang, loadMesh, reduced, Scene } = kit;
const WORDS = { es: { perspective: 'Perspectiva', front: 'Alzado', top: 'Planta', side: 'Perfil', gone: 'Ya no está', scale: 'Distancia a la de antes', measuring: 'Midiendo la distancia' }, en: { perspective: 'Perspective', front: 'Front', top: 'Top', side: 'Side', gone: 'No longer there', scale: 'Distance to the one before', measuring: 'Measuring the distance' } };
const w = (key) => WORDS[lang()][key];

const sheet = new CSSStyleSheet();
sheet.replaceSync(`
.so{position:relative;height:100%;min-height:300px;overflow:hidden;background:var(--hoard-base);touch-action:none;user-select:none}:host(:not([data-alto])) .so{height:min(70vh,560px)}
.so canvas{position:absolute;top:0;height:100%;width:100%;left:0;cursor:grab}.so canvas:active{cursor:grabbing}.so.par2 canvas{width:50%}.so.par2 canvas+canvas{left:50%}.so.par2::after{content:"";position:absolute;left:50%;top:0;bottom:0;width:1px;background:var(--hoard-linea)}
.so svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;font:500 12.5px var(--hoard-sans)}.so svg path{fill:none;stroke-width:1.5}.so svg text{paint-order:stroke;stroke:var(--hoard-base);stroke-width:4px;stroke-linejoin:round;text-anchor:middle;dominant-baseline:middle}
.so .vi{position:absolute;right:12px;bottom:12px}.so .ley{position:absolute;left:12px;bottom:12px;font-size:var(--hoard-f1);color:var(--hoard-tinta-2);line-height:17px}.so .ley div{display:flex}.so .ley i{width:26px;height:9px}.so .ley .nu{justify-content:space-between;margin-top:3px}
.so .di{position:absolute;pointer-events:none;padding:2px 7px;border-radius:3px;background:rgba(18,18,18,.82);color:#f1f0ec;font-size:var(--hoard-f1);line-height:18px;transform:translate(-50%,-170%);white-space:nowrap}
.so .mi{position:absolute;left:12px;bottom:12px;padding:2px 8px;border-radius:3px;background:var(--hoard-base)}.es .so .mi{bottom:62px}
.es .so .vi button{padding:0 7px}.es .so .ley{bottom:62px}
`);

let worker = null; let count = 0; const waiting = new Map();
/** compareMeshes in a worker; here when the page does not allow one. */
async function against(a, b) {
  try {
    if (!worker) { worker = new Worker(new URL('compare-mesh.js', import.meta.url), { type: 'module' }); worker.onmessage = ({ data }) => { const job = waiting.get(data.id); waiting.delete(data.id); if (data.error) job?.no(new Error(data.error)); else job?.yes(data.result); }; worker.onerror = () => { for (const job of waiting.values()) job.no(new Error('worker')); waiting.clear(); worker = null; }; }
    return await new Promise((yes, no) => { const id = ++count; waiting.set(id, { yes, no }); worker.postMessage({ id, a, b }); });
  } catch { const { compareMeshes } = await import(new URL('compare-mesh.js', import.meta.url).href); return compareMeshes(a, b); }
}

/** The corners of a loaded mesh in millimetres, three by three. */
function soup(mesh, k) { let n = 0; for (const part of mesh.parts) n += part.data.length / 11; const out = new Float32Array(n * 3); let o = 0; for (const { data } of mesh.parts) for (let i = 0; i < data.length; i += 11) { out[o] = data[i] * k; out[o + 1] = data[i + 1] * k; out[o + 2] = data[i + 2] * k; o += 3; } return out; }

const COLD = [0.27, 0.52, 0.82]; const STONE = [0.8, 0.79, 0.76]; const WARM = [0.93, 0.52, 0.16];
const tint = (d, most, tolerance) => { const v = Math.abs(d); if (!(v > tolerance)) return STONE; const f = 0.3 + 0.7 * Math.min(1, v / most); const to = d > 0 ? WARM : COLD; return STONE.map((c, k) => c + (to[k] - c) * f); };
const css = (c) => `rgb(${c.map((v) => Math.round(v * 255)).join(',')})`;

const GHOST_V = 'attribute vec3 p,n;uniform mat4 m;varying vec3 vn;void main(){vn=n;gl_Position=m*vec4(p,1.);}';
const GHOST_F = 'precision mediump float;varying vec3 vn;uniform vec3 D;void main(){float e=1.-abs(dot(normalize(vn),D));gl_FragColor=vec4(.27,.52,.82,.2+.45*e);}';
/** What is no longer there, see-through, over a drawn scene. */
class Ghost {
  constructor(gl, points) {
    this.gl = gl; this.back = gl.getParameter(gl.CURRENT_PROGRAM); const make = (type, code) => { const s = gl.createShader(type); gl.shaderSource(s, code); gl.compileShader(s); return s; }; const p = gl.createProgram(); gl.attachShader(p, make(gl.VERTEX_SHADER, GHOST_V)); gl.attachShader(p, make(gl.FRAGMENT_SHADER, GHOST_F)); gl.bindAttribLocation(p, 0, 'p'); gl.bindAttribLocation(p, 1, 'n'); gl.linkProgram(p); this.program = p; this.m = gl.getUniformLocation(p, 'm'); this.D = gl.getUniformLocation(p, 'D');
    this.count = points.length / 3; const data = new Float32Array(this.count * 6); flat(points, (i, x, y, z, nx, ny, nz) => { const o = i * 6; data[o] = x; data[o + 1] = y; data[o + 2] = z; data[o + 3] = nx; data[o + 4] = ny; data[o + 5] = nz; }); this.buffer = gl.createBuffer(); gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer); gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
  }
  draw(scene) { const { gl } = this; if (!this.count) return; gl.useProgram(this.program); gl.uniformMatrix4fv(this.m, false, new Float32Array(scene.m)); gl.uniform3f(this.D, ...scene.camera().D); gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer); for (const [i, o] of [[0, 0], [1, 12]]) { gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, 3, gl.FLOAT, false, 24, o); } gl.enable(gl.BLEND); gl.depthMask(false); gl.drawArrays(gl.TRIANGLES, 0, this.count); gl.depthMask(true); gl.disable(gl.BLEND); gl.useProgram(this.back); }
}
function flat(p, put) { for (let i = 0; i < p.length; i += 9) { const ux = p[i + 3] - p[i], uy = p[i + 4] - p[i + 1], uz = p[i + 5] - p[i + 2], vx = p[i + 6] - p[i], vy = p[i + 7] - p[i + 1], vz = p[i + 8] - p[i + 2]; let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx; const l = Math.hypot(nx, ny, nz) || 1; nx /= l; ny /= l; nz /= l; for (let k = 0; k < 3; k += 1) put(i / 3 + k, p[i + k * 3], p[i + k * 3 + 1], p[i + k * 3 + 2], nx, ny, nz); } }

/** A loaded mesh in millimetres and laid where the comparison put it. */
function placed(mesh, k, laid) {
  const m = laid && laid.as !== 'same' ? laid.turn : null; const s = m ? laid.shift : [0, 0, 0]; if (k === 1 && !m) return mesh;
  const min = [Infinity, Infinity, Infinity]; const max = [-Infinity, -Infinity, -Infinity]; const parts = mesh.parts.map((part) => { const data = part.data.slice(); for (let i = 0; i < data.length; i += 11) { for (const [at, scale, shift] of [[0, k, s], [3, 1, [0, 0, 0]]]) { const v = [data[i + at] * scale, data[i + at + 1] * scale, data[i + at + 2] * scale]; for (let q = 0; q < 3; q += 1) data[i + at + q] = (m ? m[q][0] * v[0] + m[q][1] * v[1] + m[q][2] * v[2] : v[q]) + shift[q]; } for (let q = 0; q < 3; q += 1) { min[q] = Math.min(min[q], data[i + q]); max[q] = Math.max(max[q], data[i + q]); } } return { ...part, data }; }); return { parts, min, max, format: mesh.format };
}

const MANY = 60000;                // from this many triangles on, measuring takes long enough to look at the two meanwhile
/** Where each solid was being looked from: it stays when the view changes, and when the measuring ends. */
const seen = new WeakMap();

const painter = {
  views: [['distance', 'distance'], ['blink', 'blink'], ['sides', 'sides']],
  paint(ctx) {
    const { x, y, view } = ctx; const m = ctx.part.plan.mesh; const l = lang(); const twin = view === 'sides'; const box = el('div.so' + (twin ? '.par2' : '')); ctx.box.append(box); const lines = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); const min = m.a.min.map((v, k) => Math.min(v, m.b.min[k])); const max = m.a.max.map((v, k) => Math.max(v, m.b.max[k]));
    const most = Math.max(m.tolerance * 4, m.most || 0); const canvases = view === 'distance' ? [el('canvas')] : [el('canvas'), el('canvas')]; box.append(...canvases, lines); let scenes = []; let ghost = null; let frame = 0; let moving = false; let gone = false; let still = 0; let anim = 0; let current = null; let timer = 0; let showing = 1; let slow = 0;
    const names = view === 'distance' ? [] : [el('span.et', { style: 'left:10px' }, ctx.names[0]), el('span.et', { style: twin ? 'left:calc(50% + 10px)' : 'left:10px' }, ctx.names[1])]; box.append(...names); const said = el('span.di', { hidden: true }); box.append(said);
    try {
      if (view === 'distance') {
        const { points, far } = m.painted; const data = new Float32Array((points.length / 3) * 11); flat(points, (i, px, py, pz, nx, ny, nz) => { const c = tint(far[i], most, m.tolerance); const o = i * 11; data[o] = px; data[o + 1] = py; data[o + 2] = pz; data[o + 3] = nx; data[o + 4] = ny; data[o + 5] = nz; data[o + 6] = c[0]; data[o + 7] = c[1]; data[o + 8] = c[2]; });
        const scene = new Scene(canvases[0]); scene.load({ parts: [{ data, image: null }], min: m.b.min, max: m.b.max, format: 'stl' }); ghost = new Ghost(scene.gl, m.lost.points); scenes = [scene];
      } else scenes = canvases.map((c, i) => { const scene = new Scene(c); scene.load(i ? placed(y.mesh, y.factor, m.laid) : placed(x.mesh, x.factor, null)); return scene; });
    } catch { box.replaceChildren(el('div.espera', null, t('failed'))); return {}; }
    const center = min.map((v, k) => (v + max[k]) / 2); const radius = Math.max(1e-6, Math.hypot(...max.map((v, k) => v - min[k])) / 2); for (const s of scenes) { s.center = center; s.radius = radius; }
    const lead = scenes[0]; const last = y && y.mesh ? seen.get(y.mesh) : null; if (last) Object.assign(lead, last); const at = (p, i = 0) => { const [u, v] = scenes[i].project(p); const wide = canvases[i].clientWidth; return [u * wide + (twin && i ? wide : 0), v * canvases[i].clientHeight]; };
    const cotas = () => {                                                            // the size in front, before and after
      let d = ''; let text = ''; const c = current; const line = (a, b, colour, value, dash, i) => { const [p, q] = [at(a, i), at(b, i)]; if (Math.hypot(p[0] - q[0], p[1] - q[1]) < 14) return; d += `<path d="M${p}L${q}" stroke="${colour}"${dash ? ' stroke-dasharray="5 4"' : ''}/><circle cx="${p[0]}" cy="${p[1]}" r="2.5" fill="${colour}"/><circle cx="${q[0]}" cy="${q[1]}" r="2.5" fill="${colour}"/>`; text += `<text x="${(p[0] + q[0]) / 2}" y="${(p[1] + q[1]) / 2}" fill="${colour}">${value}</text>`; };
      if (c && c.axis !== undefined) { const off = radius * 0.13; [[m.a, 'var(--hoard-quitado)', c.before, 1, 0], [m.b, 'var(--hoard-acento-tinta)', c.after, 0, twin ? 1 : 0]].forEach(([s, colour, value, dash, i], n) => { const near = [Math.cos(lead.yaw) >= 0 ? max[0] : min[0], Math.sin(lead.yaw) >= 0 ? max[1] : min[1]]; const push = [Math.cos(lead.yaw) >= 0 ? 1 : -1, Math.sin(lead.yaw) >= 0 ? 1 : -1]; const o = off * (twin ? 1 : 1 + n * 0.9); const a = [near[0] + push[0] * o, near[1] + push[1] * o, min[2]]; const b = [...a]; if (c.axis === 2) { a[0] = near[0] + push[0] * o; a[1] = push[1] > 0 ? min[1] : max[1]; b[0] = a[0]; b[1] = a[1]; } else a[1 - c.axis] = b[1 - c.axis] = near[1 - c.axis] + push[1 - c.axis] * o; a[c.axis] = s.min[c.axis]; b[c.axis] = s.max[c.axis]; line(a, b, colour, `${num(value, l, 1)}${m.unit === '' ? '' : ' mm'}`, dash, i); }); }
      if (c && c.box) { const [lo, hi] = c.box; const corners = [0, 1, 2, 3, 4, 5, 6, 7].map((n) => [n & 1 ? hi[0] : lo[0], n & 2 ? hi[1] : lo[1], n & 4 ? hi[2] : lo[2]]); (twin ? [0, 1] : [0]).forEach((i) => { const p = corners.map((q) => at(q, i)); d += `<path stroke="var(--hoard-acento)" d="${[[0, 1], [1, 3], [3, 2], [2, 0], [4, 5], [5, 7], [7, 6], [6, 4], [0, 4], [1, 5], [2, 6], [3, 7]].map(([a, b]) => `M${p[a]}L${p[b]}`).join('')}"/>`; }); }
      lines.innerHTML = d + text;
    };
    // how long this machine takes with these solids says how much shadow they get: a big piece without a graphics card still turns
    const passes = () => { if (scenes.reduce((n, s) => n + s.parts.reduce((k, part) => k + part.count / 3, 0), 0) < MANY) return moving ? 4 : 12; if (!slow) { const { gl } = lead; const one = new Uint8Array(4); const round = () => { lead.draw(0); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, one); }; round(); const start = performance.now(); round(); slow = Math.max(0.05, performance.now() - start) * (twin ? 2 : 1); } return moving ? Math.min(4, Math.floor(24 / slow)) : Math.max(1, Math.min(12, Math.floor(400 / slow))); };
    const draw = () => { cancelAnimationFrame(frame); frame = requestAnimationFrame(() => { if (gone) return; if (y && y.mesh) seen.set(y.mesh, { yaw: lead.yaw, pitch: lead.pitch, zoom: lead.zoom, pan: lead.pan }); const many = passes(); scenes.forEach((s, i) => { if (i) { s.yaw = lead.yaw; s.pitch = lead.pitch; s.zoom = lead.zoom; s.pan = lead.pan; } if (view !== 'blink' || i === showing) s.draw(many); }); if (!lead.m) lead.draw(1); ghost?.draw(lead); if (view === 'blink') { canvases.forEach((c, i) => { c.style.visibility = i === showing ? 'visible' : 'hidden'; }); names.forEach((n, i) => { n.hidden = i !== showing; }); if (showing) lead.m = scenes[1].m; } cotas(); }); };
    const fit = () => { const k = Math.min(2, devicePixelRatio || 1); canvases.forEach((c) => { c.width = Math.max(2, Math.round(c.clientWidth * k)); c.height = Math.max(2, Math.round(c.clientHeight * k)); }); draw(); };
    const turn = (yaw, pitch, zoom = 1, pan = [0, 0]) => { cancelAnimationFrame(anim); const from = [lead.yaw, lead.pitch, lead.zoom, ...lead.pan]; const to = [from[0] + Math.atan2(Math.sin(yaw - from[0]), Math.cos(yaw - from[0])), pitch, zoom, ...pan]; const start = performance.now(); const ms = reduced() ? 1 : 260; const step = (now) => { const k = Math.min(1, (now - start) / ms); const e = 1 - (1 - k) ** 3; const v = from.map((q, i) => q + (to[i] - q) * e); [lead.yaw, lead.pitch, lead.zoom] = v; lead.pan = [v[3], v[4]]; moving = k < 1; draw(); if (k < 1) anim = requestAnimationFrame(step); }; anim = requestAnimationFrame(step); };
    const rest = () => { clearTimeout(still); still = setTimeout(() => { moving = false; draw(); }, 160); }; const pointers = new Map(); let pinch = 0;
    const slide = (dx, dy) => { const k = 2.4 / box.clientHeight / lead.zoom; lead.pan = [lead.pan[0] + dx * k, lead.pan[1] - dy * k]; }; const over = (e) => e.target.tagName === 'CANVAS' || e.target === box;
    box.addEventListener('pointerdown', (e) => { if (!over(e)) return; box.setPointerCapture(e.pointerId); pointers.set(e.pointerId, [e.clientX, e.clientY]); pinch = 0; said.hidden = true; });
    box.addEventListener('pointermove', (e) => {
      const from = pointers.get(e.pointerId); if (!from) { if (over(e) && view === 'distance') read(e); return; } const dx = e.clientX - from[0], dy = e.clientY - from[1]; pointers.set(e.pointerId, [e.clientX, e.clientY]); moving = true;
      if (pointers.size === 2) { const [a, c] = [...pointers.values()]; const d = Math.hypot(a[0] - c[0], a[1] - c[1]); if (pinch) lead.zoom = Math.max(0.3, Math.min(14, lead.zoom * (d / pinch))); pinch = d; slide(dx / 2, dy / 2); } else if (e.shiftKey || e.buttons & 6) slide(dx, dy); else { lead.yaw -= dx * 0.0085; lead.pitch = Math.max(-1.55, Math.min(1.55, lead.pitch + dy * 0.0085)); } draw(); rest();
    });
    const up = (e) => { pointers.delete(e.pointerId); pinch = 0; rest(); }; box.addEventListener('pointerup', up); box.addEventListener('pointercancel', up); box.addEventListener('pointerleave', () => { said.hidden = true; }); box.addEventListener('contextmenu', (e) => e.preventDefault());
    box.addEventListener('wheel', (e) => { e.preventDefault(); lead.zoom = Math.max(0.3, Math.min(14, lead.zoom * Math.exp(-e.deltaY * 0.0012))); moving = true; draw(); rest(); }, { passive: false });
    // how far it is under the pointer: the nearest painted corner that faces us
    let reading = 0; const read = (e) => { const now = performance.now(); if (now - reading < 60 || !lead.m) return; reading = now; const r = box.getBoundingClientRect(); const px = (e.clientX - r.left) / r.width, py = (e.clientY - r.top) / r.height; const { points, far } = m.painted; const q = lead.m; let best = -1; let deep = Infinity; const reach = 9 / r.width, tall = 9 / r.height;
      for (let i = 0; i < far.length; i += 1) { const a = points[i * 3], b = points[i * 3 + 1], c = points[i * 3 + 2]; const ww = q[3] * a + q[7] * b + q[11] * c + q[15]; if (ww >= deep) continue; const u = ((q[0] * a + q[4] * b + q[8] * c + q[12]) / ww + 1) / 2; if (Math.abs(u - px) > reach) continue; const v = (1 - (q[1] * a + q[5] * b + q[9] * c + q[13]) / ww) / 2; if (Math.abs(v - py) > tall) continue; best = i; deep = ww; }
      said.hidden = best < 0; if (best >= 0) { const d = far[best]; said.textContent = Math.abs(d) <= m.tolerance ? '0 mm' : `${d > 0 ? '+' : ''}${num(d, l, 2)} mm`; said.style.left = e.clientX - r.left + 'px'; said.style.top = e.clientY - r.top + 'px'; } };
    if (view === 'distance' && m.most > m.tolerance) box.append(el('div.ley', { 'data-look': 'data' }, el('span', null, w('scale')), el('div', { style: 'margin-top:4px' }, [-1, -0.66, -0.33, 0, 0.33, 0.66, 1].map((f) => el('i', { style: `background:${css(tint(f * most, most, m.tolerance))}` }))), el('div.nu', null, el('span', null, num(-most, l, 1)), el('span', null, '0'), el('span', null, `+${num(most, l, 1)} mm`))));
    box.append(el('div.vi.h-seg', { role: 'group' }, [['perspective', 0, 0], ['front', -Math.PI / 2, 0], ['top', -Math.PI / 2, 1.5533], ['side', 0, 0]].map(([key, a, b]) => el('button', { type: 'button', onclick: () => (key === 'perspective' ? turn(-0.95, 0.5) : turn(a, b)) }, w(key)))));
    const flip = () => { showing = showing ? 0 : 1; draw(); }; if (view === 'blink') { if (!reduced()) timer = setInterval(flip, 750); let down = null; box.addEventListener('pointerdown', (e) => { down = [e.clientX, e.clientY]; }); box.addEventListener('pointerup', (e) => { if (down && over(e) && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 5) { clearInterval(timer); flip(); } }); }
    const watch = new ResizeObserver(fit); watch.observe(box); fit();
    return {
      go(c) { current = c; if (c && c.box) { const mid = c.box[0].map((v, k) => (v + c.box[1][k]) / 2 - center[k]); const flatWay = Math.hypot(mid[0], mid[1]); const yaw = flatWay > radius * 0.12 ? Math.atan2(mid[1], mid[0]) : lead.yaw; turn(yaw, Math.max(-1.1, Math.min(1.2, 0.35 + (mid[2] / radius) * 0.6)), 1.25); } else draw(); },
      key(e) { if (view === 'blink' && e.key === ' ') { clearInterval(timer); flip(); return true; } const by = { ArrowLeft: [-0.15, 0], ArrowRight: [0.15, 0], ArrowUp: [0, 0.12], ArrowDown: [0, -0.12] }[e.key]; if (by) { lead.yaw += by[0]; lead.pitch = Math.max(-1.55, Math.min(1.55, lead.pitch + by[1])); draw(); return true; } if (e.key === '+' || e.key === '-') { lead.zoom = Math.max(0.3, Math.min(14, lead.zoom * (e.key === '+' ? 1.25 : 0.8))); draw(); return true; } if (e.key === '0') { turn(-0.95, 0.5); return true; } return false; },
      stop() { gone = true; clearInterval(timer); clearTimeout(still); cancelAnimationFrame(frame); cancelAnimationFrame(anim); watch.disconnect(); for (const s of scenes) s.gl.getExtension('WEBGL_lose_context')?.loseContext(); },
    };
  },
};

const triangles = (mesh) => mesh.parts.reduce((n, part) => n + part.data.length / 33, 0);
const ends = (mesh, k) => ({ min: mesh.min.map((v) => v * k), max: mesh.max.map((v) => v * k) });

export function install({ loaders, pairers, peeks, painters, sheets }) {
  if (!sheets.includes(sheet)) sheets.push(sheet); painters.mesh = painter;
  loaders.mesh = async (block) => { if (!block.src) return block; const mesh = await loadMesh(block); const long = Math.max(...mesh.max.map((v, k) => v - mesh.min[k])) || 1; const known = block.size_mm ? Math.max(...block.size_mm) / long : (block.format || mesh.format) === 'stl' || /\.stl(\?|$)/i.test(block.src) ? 1 : 0; return { ...block, mesh, factor: known || 1, known: Boolean(known) }; };
  pairers.mesh = async (x, y) => { if (!x.mesh || !y.mesh) return y; const got = await against(soup(x.mesh, x.factor), soup(y.mesh, y.factor)); return { ...y, against: { ...got, unit: x.known && y.known ? 'mm' : '' } }; };
  if (peeks) peeks.mesh = (x, y) => (!x.mesh || !y.mesh || triangles(x.mesh) + triangles(y.mesh) < MANY ? null : (ctx) => {
    const mesh = { a: ends(x.mesh, x.factor), b: ends(y.mesh, y.factor), laid: null, most: 0, tolerance: 0, unit: '' };
    const inside = painter.paint({ ...ctx, x, y, view: 'sides', part: { plan: { mesh } } }); ctx.box.querySelector('.so')?.append(el('div.mi', null, el('span.h-carga', { role: 'status' }, w('measuring')))); return inside;
  });
}
void both;
