// compare-mesh.js — two solids, one against the other: sizes, volume, and how far each point of one is from the other
// (docs/commons/compare.md). Pure arithmetic over triangles (nine numbers each, millimetres, z up): the browser runs it in a
// worker, Node imports it. hoard_link/ui/compare-mesh.js is canonical; js/hoard-commons/compare-mesh.js is its copy.

/** Size, area, volume, and whether it is closed, of a list of triangles. */
export function measure(p) {
  const min = [Infinity, Infinity, Infinity]; const max = [-Infinity, -Infinity, -Infinity]; let area = 0; let volume = 0; const middle = [0, 0, 0]; const ox = p[0] || 0; const oy = p[1] || 0; const oz = p[2] || 0; let sx = 0; let sy = 0; let sz = 0;
  for (let i = 0; i < p.length; i += 9) {
    for (let k = 0; k < 9; k += 1) { const v = p[i + k]; const a = k % 3; if (v < min[a]) min[a] = v; if (v > max[a]) max[a] = v; }
    const ax = p[i] - ox, ay = p[i + 1] - oy, az = p[i + 2] - oz, bx = p[i + 3] - ox, by = p[i + 4] - oy, bz = p[i + 5] - oz, cx = p[i + 6] - ox, cy = p[i + 7] - oy, cz = p[i + 8] - oz;
    const v = (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)) / 6; volume += v; middle[0] += v * (ax + bx + cx) / 4; middle[1] += v * (ay + by + cy) / 4; middle[2] += v * (az + bz + cz) / 4;
    const ux = bx - ax, uy = by - ay, uz = bz - az, wx = cx - ax, wy = cy - ay, wz = cz - az; const nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx; area += Math.hypot(nx, ny, nz) / 2; sx += nx; sy += ny; sz += nz;
  }
  if (!p.length) return { triangles: 0, min: [0, 0, 0], max: [0, 0, 0], size: [0, 0, 0], area: 0, volume: 0, closed: false, middle: [0, 0, 0] };
  const closed = Math.hypot(sx, sy, sz) / 2 < area * 1e-3 && Math.abs(volume) > 0;       // the faces of a closed solid look everywhere the same amount
  const size = max.map((v, k) => v - min[k]); return { triangles: p.length / 9, min, max, size, area, volume: Math.abs(volume), closed, middle: closed ? [middle[0] / volume + ox, middle[1] / volume + oy, middle[2] / volume + oz] : min.map((v, k) => (v + max[k]) / 2) };
}

/** The same corners only once: {points, of} with `of` the point of each corner. */
function weld(p) {
  const n = p.length / 3; let cap = 16; while (cap < n * 2) cap *= 2; const table = new Int32Array(cap).fill(-1); const of = new Uint32Array(n); const points = new Float32Array(p.length); let m = 0;
  const bits = new Uint32Array(p.buffer, p.byteOffset, p.length);
  for (let i = 0; i < n; i += 1) {
    const a = bits[i * 3] === 0x80000000 ? 0 : bits[i * 3], b = bits[i * 3 + 1] === 0x80000000 ? 0 : bits[i * 3 + 1], c = bits[i * 3 + 2] === 0x80000000 ? 0 : bits[i * 3 + 2]; let h = (Math.imul(a, 73856093) ^ Math.imul(b, 19349663) ^ Math.imul(c, 83492791)); h = (h ^ (h >>> 15)) & (cap - 1);
    for (;;) { const at = table[h]; if (at < 0) { table[h] = m; points[m * 3] = p[i * 3]; points[m * 3 + 1] = p[i * 3 + 1]; points[m * 3 + 2] = p[i * 3 + 2]; of[i] = m; m += 1; break; } if (points[at * 3] === p[i * 3] && points[at * 3 + 1] === p[i * 3 + 1] && points[at * 3 + 2] === p[i * 3 + 2]) { of[i] = at; break; } h = (h + 1) & (cap - 1); }
  }
  return { points: points.slice(0, m * 3), of };
}
/** Which points are exactly on a corner of the other solid: an edited piece keeps most of its corners. */
function shared(points, others) {
  const all = new Float32Array(others.length + points.length); all.set(others); all.set(points, others.length); const { of } = weld(all); const from = others.length / 3; const seen = new Uint8Array(of.length); const out = new Uint8Array(points.length / 3);
  for (let i = 0; i < from; i += 1) seen[of[i]] = 1; for (let i = 0; i < out.length; i += 1) out[i] = seen[of[from + i]]; return out;
}

/** Triangles kept in boxes, to find the nearest one to a point. */
class Boxes {
  constructor(p, info, cells) {
    this.p = p; const pad = Math.max(...info.size) * 1e-3 + 1e-6; this.min = info.min.map((v) => v - pad); const size = info.size.map((v) => v + pad * 2); const n = p.length / 9;
    this.step = Math.max(Math.cbrt((size[0] * size[1] * size[2]) / cells), Math.max(...size) / 160); this.dim = size.map((s) => Math.max(1, Math.ceil(s / this.step))); const [X, Y, Z] = this.dim; const count = new Uint32Array(X * Y * Z + 1);
    const [mx, my, mz] = this.min; const { step } = this; const low = Math.min; const high = Math.max;
    const visit = (fn) => { for (let t = 0, i = 0; t < n; t += 1, i += 9) {
      const x0 = high(0, low(X - 1, Math.floor((low(p[i], p[i + 3], p[i + 6]) - mx) / step))), x1 = high(0, low(X - 1, Math.floor((high(p[i], p[i + 3], p[i + 6]) - mx) / step))), y0 = high(0, low(Y - 1, Math.floor((low(p[i + 1], p[i + 4], p[i + 7]) - my) / step)));
      const y1 = high(0, low(Y - 1, Math.floor((high(p[i + 1], p[i + 4], p[i + 7]) - my) / step))), z0 = high(0, low(Z - 1, Math.floor((low(p[i + 2], p[i + 5], p[i + 8]) - mz) / step))), z1 = high(0, low(Z - 1, Math.floor((high(p[i + 2], p[i + 5], p[i + 8]) - mz) / step)));
      const many = (x1 - x0 + 1) * (y1 - y0 + 1) * (z1 - z0 + 1) > 8; for (let z = z0; z <= z1; z += 1) for (let y = y0; y <= y1; y += 1) for (let x = x0; x <= x1; x += 1) if (!many || this.touches(i, x, y, z)) fn((z * Y + y) * X + x, t); } };
    visit((c) => { count[c + 1] += 1; }); for (let c = 0; c < X * Y * Z; c += 1) count[c + 1] += count[c]; this.start = count; this.list = new Uint32Array(count[X * Y * Z]); const at = count.slice(); visit((c, t) => { this.list[at[c]++] = t; }); this.seen = new Uint32Array(n); this.turn = 0; this.out = new Float64Array(5);
  }
  /** Whether the plane of a big triangle passes through a box (its corners are not all on one side). */
  touches(i, x, y, z) {
    const { p, step, min } = this; const ax = p[i], ay = p[i + 1], az = p[i + 2]; const ux = p[i + 3] - ax, uy = p[i + 4] - ay, uz = p[i + 5] - az, wx = p[i + 6] - ax, wy = p[i + 7] - ay, wz = p[i + 8] - az; const nx = uy * wz - uz * wy, ny = uz * wx - ux * wz, nz = ux * wy - uy * wx;
    const d = nx * (min[0] + (x + 0.5) * step - ax) + ny * (min[1] + (y + 0.5) * step - ay) + nz * (min[2] + (z + 0.5) * step - az); return Math.abs(d) <= (Math.abs(nx) + Math.abs(ny) + Math.abs(nz)) * step * 0.5 * 1.0001;
  }
  /** Distance to the nearest triangle, with sign: outside is more than zero. Infinity when nothing is nearer than `far`. */
  nearest(x, y, z, far) {
    const { min, step, dim, start, list, seen, p } = this; const [X, Y, Z] = dim; const turn = ++this.turn; const c = [Math.floor((x - min[0]) / step), Math.floor((y - min[1]) / step), Math.floor((z - min[2]) / step)]; const off = Math.max(0, -c[0], -c[1], -c[2], c[0] - X + 1, c[1] - Y + 1, c[2] - Z + 1);
    let best = far * far; let face = -1; let sign = 0; const last = Math.max(X, Y, Z) + off;
    const box = (u, v, w) => {
      const k = (w * Y + v) * X + u; for (let q = start[k]; q < start[k + 1]; q += 1) {
        const t = list[q]; if (seen[t] === turn) continue; seen[t] = turn; const i = t * 9;
        // the nearest point of a triangle (Ericson)
        const ax = p[i], ay = p[i + 1], az = p[i + 2], bx = p[i + 3], by = p[i + 4], bz = p[i + 5], cx = p[i + 6], cy = p[i + 7], cz = p[i + 8]; const abx = bx - ax, aby = by - ay, abz = bz - az, acx = cx - ax, acy = cy - ay, acz = cz - az, apx = x - ax, apy = y - ay, apz = z - az;
        const d1 = abx * apx + aby * apy + abz * apz, d2 = acx * apx + acy * apy + acz * apz; let nx, ny, nz;
        if (d1 <= 0 && d2 <= 0) { nx = ax; ny = ay; nz = az; } else {
          const bpx = x - bx, bpy = y - by, bpz = z - bz, d3 = abx * bpx + aby * bpy + abz * bpz, d4 = acx * bpx + acy * bpy + acz * bpz;
          if (d3 >= 0 && d4 <= d3) { nx = bx; ny = by; nz = bz; } else {
            const vc = d1 * d4 - d3 * d2; if (vc <= 0 && d1 >= 0 && d3 <= 0) { const s = d1 / (d1 - d3 || 1); nx = ax + s * abx; ny = ay + s * aby; nz = az + s * abz; } else {
              const cpx = x - cx, cpy = y - cy, cpz = z - cz, d5 = abx * cpx + aby * cpy + abz * cpz, d6 = acx * cpx + acy * cpy + acz * cpz;
              if (d6 >= 0 && d5 <= d6) { nx = cx; ny = cy; nz = cz; } else {
                const vb = d5 * d2 - d1 * d6; if (vb <= 0 && d2 >= 0 && d6 <= 0) { const s = d2 / (d2 - d6 || 1); nx = ax + s * acx; ny = ay + s * acy; nz = az + s * acz; } else {
                  const va = d3 * d6 - d5 * d4; if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) { const s = (d4 - d3) / (d4 - d3 + (d5 - d6) || 1); nx = bx + s * (cx - bx); ny = by + s * (cy - by); nz = bz + s * (cz - bz); }
                  else { const s = 1 / (va + vb + vc || 1); nx = ax + abx * vb * s + acx * vc * s; ny = ay + aby * vb * s + acy * vc * s; nz = az + abz * vb * s + acz * vc * s; } } } } } }
        const rx = x - nx, ry = y - ny, rz = z - nz; const d = rx * rx + ry * ry + rz * rz; if (d > best * 1.000001 + 1e-12) continue;
        const fx = aby * acz - abz * acy, fy = abz * acx - abx * acz, fz = abx * acy - aby * acx; const f = Math.hypot(fx, fy, fz) || 1; const s = (rx * fx + ry * fy + rz * fz) / f / (Math.sqrt(d) || 1);      // on an edge, the face that looks at the point says which side
        if (d < best * 0.999999 - 1e-12 || Math.abs(s) > Math.abs(sign)) { sign = s; face = t; } if (d < best) best = d;
      }
    };
    for (let r = off; r <= last; r += 1) {
      if (face >= 0 && best <= ((r - 1) * step) ** 2) break; if ((r - 1) * step > far) break;
      const x0 = c[0] - r, x1 = c[0] + r, y0 = c[1] - r, y1 = c[1] + r, z0 = c[2] - r, z1 = c[2] + r;
      for (let w = Math.max(0, z0); w <= Math.min(Z - 1, z1); w += 1) for (let v = Math.max(0, y0); v <= Math.min(Y - 1, y1); v += 1) { const edge = w === z0 || w === z1 || v === y0 || v === y1; if (edge) { for (let u = Math.max(0, x0); u <= Math.min(X - 1, x1); u += 1) box(u, v, w); } else { if (x0 >= 0 && x0 < X) box(x0, v, w); if (x1 !== x0 && x1 >= 0 && x1 < X) box(x1, v, w); } }
    }
    return face < 0 ? Infinity : Math.sqrt(best) * (sign < 0 ? -1 : 1);
  }
}

/** Big faces cut in smaller ones, so that a colour per corner shows what happens in the middle of them. */
function refine(p, edge, limit) {
  const n = p.length / 9; const cuts = new Uint16Array(n); let total = 0; let e = edge;
  for (let turn = 0; turn < 12; turn += 1) { total = 0; for (let t = 0; t < n; t += 1) { const i = t * 9; const long = Math.max(Math.hypot(p[i + 3] - p[i], p[i + 4] - p[i + 1], p[i + 5] - p[i + 2]), Math.hypot(p[i + 6] - p[i], p[i + 7] - p[i + 1], p[i + 8] - p[i + 2]), Math.hypot(p[i + 6] - p[i + 3], p[i + 7] - p[i + 4], p[i + 8] - p[i + 5])); cuts[t] = Math.min(64, Math.max(1, Math.ceil(long / e))); total += cuts[t] ** 2; } if (total <= Math.max(limit, n)) break; e *= 1.5; }
  if (total === n || total > Math.max(limit, n * 1.0001 + 1)) return p; const out = new Float32Array(total * 9); let o = 0;
  for (let t = 0; t < n; t += 1) {
    const i = t * 9; const k = cuts[t]; if (k === 1) { out.set(p.subarray(i, i + 9), o); o += 9; continue; } const at = (u, v) => { const a = 1 - (u + v) / k, b = u / k, c = v / k; for (let q = 0; q < 3; q += 1) out[o++] = p[i + q] * a + p[i + 3 + q] * b + p[i + 6 + q] * c; };
    for (let u = 0; u < k; u += 1) for (let v = 0; v < k - u; v += 1) { at(u, v); at(u + 1, v); at(u, v + 1); if (u + v < k - 1) { at(u + 1, v); at(u + 1, v + 1); at(u, v + 1); } }
  }
  return out;
}

const TURNS = (() => { const out = []; const base = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]; for (const x of base) for (const y of base) { if (x[0] * y[0] + x[1] * y[1] + x[2] * y[2]) continue; out.push([x, y, [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]]]); } return out.sort((a, b) => b[0][0] + b[1][1] + b[2][2] - (a[0][0] + a[1][1] + a[2][2])); })();
const turned = (p, m, shift = [0, 0, 0]) => { const out = new Float32Array(p.length); for (let i = 0; i < p.length; i += 3) for (let k = 0; k < 3; k += 1) out[i + k] = m[k][0] * p[i] + m[k][1] * p[i + 1] + m[k][2] * p[i + 2] + shift[k]; return out; };

/** How to lay `b` on `a`: as it is when that fits; else by a side, a centre or a quarter turn. {turn, shift, off} */
function lay(a, b, ia, ib, boxes) {
  const pick = (count) => { const n = b.length / 3; const step = Math.max(1, Math.floor(n / count)); const out = []; for (let i = 0; i < n; i += step) out.push(b[i * 3], b[i * 3 + 1], b[i * 3 + 2]); return new Float32Array(out); };
  const few = pick(260); const far = Math.hypot(...ia.size) * 0.5; const unit = Math.hypot(...ia.size) || 1;
  const cost = (m, s) => { const d = []; for (let i = 0; i < few.length; i += 3) { const q = [0, 1, 2].map((k) => m[k][0] * few[i] + m[k][1] * few[i + 1] + m[k][2] * few[i + 2] + s[k]); d.push(Math.min(far, Math.abs(boxes.nearest(q[0], q[1], q[2], far)))); } d.sort((x, y) => x - y); let sum = 0; for (let i = 0; i < d.length; i += 1) sum += d[i] * (i < d.length * 0.7 ? 1 : 0.25); return sum / d.length / unit; };
  const straight = TURNS[0]; let best = { turn: straight, shift: [0, 0, 0], cost: cost(straight, [0, 0, 0]), as: 'same' }; if (best.cost < 0.004) return best;
  const corners = (m) => { const c = ib.min.map((_, k) => { const ends = [0, 1].map(() => 0); ends[0] = 0; ends[1] = 0; for (let q = 0; q < 3; q += 1) { const lo = m[k][q] * ib.min[q]; const hi = m[k][q] * ib.max[q]; ends[0] += Math.min(lo, hi); ends[1] += Math.max(lo, hi); } return ends; }); return c; };
  const tryTurn = (m, spots, as) => { const c = corners(m); for (const [i, j, k] of spots) { const s = [i, j, k].map((w, q) => (w === 0 ? ia.min[q] - c[q][0] : w === 2 ? ia.max[q] - c[q][1] : (ia.min[q] + ia.max[q] - c[q][0] - c[q][1]) / 2)); const v = cost(m, s); if (v < best.cost * 0.85 - 1e-6) best = { turn: m, shift: s, cost: v, as }; } };
  const all = []; for (const i of [1, 0, 2]) for (const j of [1, 0, 2]) for (const k of [0, 1, 2]) all.push([i, j, k]); tryTurn(straight, all, 'moved'); if (best.cost < 0.012) return best;
  for (const m of TURNS.slice(1)) tryTurn(m, [[1, 1, 0], [1, 1, 1], [0, 0, 0]], 'turned'); if (best.as === 'turned') tryTurn(best.turn, all, 'turned'); return best;
}

/**
 * `a` and `b`: Float32Array of triangles in millimetres. → {a, b (measures), laid, tolerance, spots, painted: {points, far}, lost: {points, far}}
 * `painted`: the faces of b, cut fine, with how far each corner is from a (more than zero: there is more). `lost`: the faces of a that b no longer has.
 */
export function compareMeshes(a, b, { limit = 160000, detail = true } = {}) {
  const ia = measure(a); const ib = measure(b); if (!ia.triangles || !ib.triangles) return { a: ia, b: ib, spots: [] };
  const n = (t) => Math.max(200, Math.min(1.2e6, t * 1.5)); const boxesA = new Boxes(a, ia, n(ia.triangles)); const laid = lay(a, b, ia, ib, boxesA); const still = laid.as === 'same'; const B = still ? b : turned(b, laid.turn, laid.shift); const jb = still ? ib : measure(B);
  const diagonal = Math.max(Math.hypot(...ia.size), Math.hypot(...jb.size)); const tolerance = Math.max(0.02, diagonal * 0.0012); const far = diagonal; const out = { a: ia, b: { ...jb, asGiven: still ? null : ib.size }, laid: { as: laid.as, shift: laid.shift, turn: laid.turn }, tolerance, spots: [] }; if (!detail) return out;
  const boxesB = new Boxes(B, jb, n(jb.triangles));
  const cornersOf = (boxes) => (boxes.corners ||= weld(boxes.p).points);
  const side = (soup, boxes) => { const fine = refine(soup, diagonal / 48, limit); const { points, of } = weld(fine); const m = points.length / 3; const d = new Float32Array(m); const known = m > 5000 ? shared(points, cornersOf(boxes)) : new Uint8Array(m); let left = m; for (let i = 0; i < m; i += 1) left -= known[i];
    const near = left > 300000 ? new Map() : null; const q = 1500 / diagonal;                                       // a very dense mesh: one answer for each speck of it
    for (let i = 0; i < m; i += 1) { if (known[i]) continue; const x = points[i * 3], y = points[i * 3 + 1], z = points[i * 3 + 2]; if (!near) { d[i] = boxes.nearest(x, y, z, far); continue; } const key = (Math.round(x * q) + 4096) * 67108864 + (Math.round(y * q) + 4096) * 8192 + Math.round(z * q) + 4096; let v = near.get(key); if (v === undefined) { v = boxes.nearest(x, y, z, far); near.set(key, v); } d[i] = v; }
    const each = new Float32Array(of.length); for (let i = 0; i < of.length; i += 1) each[i] = d[of[i]]; return { points: fine, far: each }; };
  const painted = side(B, boxesA); const gone = side(a, boxesB); const keep = []; for (let t = 0; t < gone.far.length; t += 3) if (Math.max(Math.abs(gone.far[t]), Math.abs(gone.far[t + 1]), Math.abs(gone.far[t + 2])) > tolerance) keep.push(t);
  const lost = { points: new Float32Array(keep.length * 9), far: new Float32Array(keep.length * 3) }; keep.forEach((t, k) => { lost.points.set(gone.points.subarray(t * 3, t * 3 + 9), k * 9); lost.far.set(gone.far.subarray(t, t + 3), k * 3); }); out.painted = painted; out.lost = lost;
  // the places that change: faces beyond the tolerance, gathered when they are near
  const min = ia.min.map((v, k) => Math.min(v, jb.min[k])); const max = ia.max.map((v, k) => Math.max(v, jb.max[k])); const cell = diagonal / 26; const D = max.map((v, k) => Math.max(1, Math.ceil((v - min[k]) / cell))); const heat = new Map(); let total = 0; let changed = 0;
  const gather = ({ points, far: f }, lostSide) => { for (let t = 0; t < f.length; t += 3) {
    const i = t * 3; const ux = points[i + 3] - points[i], uy = points[i + 4] - points[i + 1], uz = points[i + 5] - points[i + 2], wx = points[i + 6] - points[i], wy = points[i + 7] - points[i + 1], wz = points[i + 8] - points[i + 2]; const area = Math.hypot(uy * wz - uz * wy, uz * wx - ux * wz, ux * wy - uy * wx) / 2; if (!lostSide) total += area;
    const v = Math.abs(f[t]) > Math.abs(f[t + 1]) ? (Math.abs(f[t]) > Math.abs(f[t + 2]) ? f[t] : f[t + 2]) : Math.abs(f[t + 1]) > Math.abs(f[t + 2]) ? f[t + 1] : f[t + 2]; if (Math.abs(v) <= tolerance) continue; if (!lostSide) changed += area;
    const q = [0, 1, 2].map((k) => Math.max(0, Math.min(D[k] - 1, Math.floor(((points[i + k] + points[i + 3 + k] + points[i + 6 + k]) / 3 - min[k]) / cell)))); const key = (q[2] * D[1] + q[1]) * D[0] + q[0]; let h = heat.get(key); if (!h) { h = { q, area: 0, top: 0, plus: 0, minus: 0, lo: [Infinity, Infinity, Infinity], hi: [-Infinity, -Infinity, -Infinity] }; heat.set(key, h); }
    h.area += area; const more = lostSide ? -v : v; if (more > 0) h.plus += area; else h.minus += area; if (Math.abs(v) > Math.abs(h.top)) h.top = more; for (let c = 0; c < 3; c += 1) for (let k = 0; k < 3; k += 1) { const w = points[i + c * 3 + k]; if (w < h.lo[k]) h.lo[k] = w; if (w > h.hi[k]) h.hi[k] = w; } } };
  gather(painted, false); gather(lost, true); const done = new Set();
  for (const [key, first] of heat) {
    if (done.has(key)) continue; const spot = { area: 0, top: 0, plus: 0, minus: 0, min: [Infinity, Infinity, Infinity], max: [-Infinity, -Infinity, -Infinity] }; const stack = [first]; done.add(key);
    while (stack.length) { const h = stack.pop(); spot.area += h.area; spot.plus += h.plus; spot.minus += h.minus; if (Math.abs(h.top) > Math.abs(spot.top)) spot.top = h.top; for (let k = 0; k < 3; k += 1) { spot.min[k] = Math.min(spot.min[k], h.lo[k]); spot.max[k] = Math.max(spot.max[k], h.hi[k]); }
      for (let dz = -1; dz <= 1; dz += 1) for (let dy = -1; dy <= 1; dy += 1) for (let dx = -1; dx <= 1; dx += 1) { const x = h.q[0] + dx, y = h.q[1] + dy, z = h.q[2] + dz; if (x < 0 || y < 0 || z < 0 || x >= D[0] || y >= D[1] || z >= D[2]) continue; const next = (z * D[1] + y) * D[0] + x; if (heat.has(next) && !done.has(next)) { done.add(next); stack.push(heat.get(next)); } } }
    out.spots.push(spot);
  }
  out.spots.sort((x, y) => Math.abs(y.top) * Math.sqrt(y.area) - Math.abs(x.top) * Math.sqrt(x.area)); out.spots = out.spots.slice(0, 24); out.changed = total ? changed / total : 0; let most = 0; for (const f of [painted.far, lost.far]) for (let i = 0; i < f.length; i += 1) if (Number.isFinite(f[i]) && Math.abs(f[i]) > most) most = Math.abs(f[i]); out.most = most; return out;
}

/** The triangles of an STL or an OBJ (ArrayBuffer, Uint8Array or text), for a caller without a page. GLB and 3MF: null. */
export function trianglesOf(file) {
  const bytes = typeof file === 'string' ? new TextEncoder().encode(file) : file instanceof Uint8Array ? file : new Uint8Array(file); const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength); const count = bytes.length >= 84 ? view.getUint32(80, true) : 0;
  if (count && 84 + count * 50 <= bytes.length + 2) { const out = new Float32Array(count * 9); for (let i = 0, at = 84; i < count; i += 1, at += 50) for (let k = 0; k < 9; k += 1) out[i * 9 + k] = view.getFloat32(at + 12 + k * 4, true); return out; }
  const text = new TextDecoder().decode(bytes); const values = [];
  if (/^\s*solid[\s\S]*?facet/.test(text.slice(0, 2000))) { for (const m of text.matchAll(/vertex\s+(\S+)\s+(\S+)\s+(\S+)/g)) values.push(+m[1], +m[2], +m[3]); return new Float32Array(values.slice(0, values.length - (values.length % 9))); }
  if (/^(v|f)\s/m.test(text.slice(0, 20000))) { const v = []; for (const line of text.split('\n')) { const w = line.trim().split(/\s+/); if (w[0] === 'v') v.push([+w[1], +w[2], +w[3]]); else if (w[0] === 'f') { const f = w.slice(1).map((x) => { const i = parseInt(x, 10); return v[i < 0 ? v.length + i : i - 1]; }); for (let k = 2; k < f.length; k += 1) if (f[0] && f[k - 1] && f[k]) values.push(...f[0], ...f[k - 1], ...f[k]); } } return values.length ? new Float32Array(values) : null; }
  return null;
}

// As a worker: {id, a, b, options} in, {id, result} or {id, error} out.
if (typeof WorkerGlobalScope !== 'undefined' && globalThis instanceof WorkerGlobalScope) {
  globalThis.onmessage = ({ data }) => { try { const result = compareMeshes(data.a, data.b, data.options); globalThis.postMessage({ id: data.id, result }, [result.painted, result.lost].filter(Boolean).flatMap((x) => [x.points.buffer, x.far.buffer])); } catch (error) { globalThis.postMessage({ id: data.id, error: String((error && error.message) || error) }); } };
}
