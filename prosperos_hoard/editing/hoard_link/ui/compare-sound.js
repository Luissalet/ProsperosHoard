// compare-sound.js: two sounds, one against the other (docs/commons/compare.md). They are aligned by what is heard in them,
// so what comes after a cut is still compared with itself: what is new, what is out, the pauses, and what sounds different.
// Only arithmetic: the page runs it in a worker (compare-wave.js draws it), Node as it is. hoard_link/fam_compare.py is its twin.
// hoard_link/ui/compare-sound.js is canonical; js/hoard-commons/compare-sound.js is its copy.

const say = (es, en) => ({ es, en });
const each = (fn) => ({ es: fn('es'), en: fn('en') });
const num = (v, l, d = 1) => { const s = String(Math.round(v * 10 ** d) / 10 ** d); return l === 'es' ? s.replace('.', ',') : s; };
const clock = (s, fine = false) => { const t = Math.max(0, s); const m = Math.floor(t / 60); const r = fine ? Math.round((t - m * 60) * 10) / 10 : Math.floor(t - m * 60); const h = Math.floor(m / 60); const two = (v) => String(v).padStart(2, '0'); const sec = fine ? String(r).replace(/^(\d)(\.|$)/, '0$1$2') : two(r); return h ? `${h}:${two(m % 60)}:${sec}` : `${m}:${sec}`; };

export const RATE = 8000;
const BANDS = 12; const SIZE = 512; const FLOOR = -70;

function fft(re, im) {
  const n = re.length; for (let i = 1, j = 0; i < n; i += 1) { let b = n >> 1; for (; j & b; b >>= 1) j ^= b; j ^= b; if (i < j) { [re[i], re[j]] = [re[j], re[i]]; [im[i], im[j]] = [im[j], im[i]]; } }
  for (let len = 2; len <= n; len <<= 1) {
    const a = (-2 * Math.PI) / len; const [wr, wi] = [Math.cos(a), Math.sin(a)];
    for (let i = 0; i < n; i += len) { let [cr, ci] = [1, 0]; for (let k = 0; k < len / 2; k += 1) { const p = i + k; const q = p + len / 2; const xr = re[q] * cr - im[q] * ci; const xi = re[q] * ci + im[q] * cr; re[q] = re[p] - xr; im[q] = im[p] - xi; re[p] += xr; im[p] += xi; [cr, ci] = [cr * wr - ci * wi, cr * wi + ci * wr]; } }
  }
}
const mel = (f) => 2595 * Math.log10(1 + f / 700); const hertz = (m) => 700 * (10 ** (m / 2595) - 1);

/** What is heard in a sound (one channel at 8 kHz), every `hop` seconds: how loud (dB) and in which of twelve bands. */
export function hear(samples, { hop = 0.04, rate = RATE } = {}) {
  const step = Math.round(hop * rate); const n = Math.max(1, Math.ceil(samples.length / step)); const loud = new Float32Array(n); const bands = new Float32Array(n * BANDS); const peak = new Float32Array(n);
  const edges = Array.from({ length: BANDS + 2 }, (_, k) => Math.round((hertz(mel(90) + ((mel(rate / 2 - 50) - mel(90)) * k) / (BANDS + 1)) * SIZE) / rate)); const win = Float32Array.from({ length: SIZE }, (_, k) => 0.5 - 0.5 * Math.cos((2 * Math.PI * k) / SIZE));
  const re = new Float32Array(SIZE); const im = new Float32Array(SIZE);
  for (let i = 0; i < n; i += 1) {
    const from = i * step + (step >> 1) - (SIZE >> 1); let sum = 0; let top = 0; for (let k = 0; k < SIZE; k += 1) { const v = samples[from + k] || 0; re[k] = v * win[k]; im[k] = 0; sum += v * v; } for (let k = i * step; k < Math.min(samples.length, (i + 1) * step); k += 1) { const v = Math.abs(samples[k]); if (v > top) top = v; } peak[i] = top;
    loud[i] = Math.max(FLOOR, 10 * Math.log10(sum / SIZE + 1e-12)); if (loud[i] <= FLOOR) { bands.fill(0, i * BANDS, (i + 1) * BANDS); continue; } fft(re, im); let mean = 0; let best = -200;
    for (let b = 0; b < BANDS; b += 1) { let e = 0; const [lo, hi] = [edges[b], Math.max(edges[b] + 1, edges[b + 2])]; for (let k = lo; k < hi; k += 1) e += re[k] * re[k] + im[k] * im[k]; const v = 10 * Math.log10(e / (hi - lo) + 1e-9); bands[i * BANDS + b] = v; if (v > best) best = v; } for (let b = 0; b < BANDS; b += 1) { const v = Math.max(bands[i * BANDS + b], best - 26); bands[i * BANDS + b] = v; mean += v / BANDS; } for (let b = 0; b < BANDS; b += 1) bands[i * BANDS + b] -= mean;
  }
  const sorted = Float32Array.from(loud).sort(); const high = sorted[Math.floor(n * 0.9)]; const low = sorted[Math.floor(n * 0.05)];
  return { hop: step / rate, n, loud, bands, peak, seconds: samples.length / rate, level: high, quiet: Math.max(FLOOR + 2, Math.min(high - 28, Math.max(low + 6, high - 45))) };
}

/** The same sound heard more coarsely: `by` moments as one. */
function coarse(s, by) {
  const n = Math.ceil(s.n / by); const loud = new Float32Array(n); const bands = new Float32Array(n * BANDS);
  for (let i = 0; i < n; i += 1) { const to = Math.min(s.n, (i + 1) * by); const c = to - i * by; for (let k = i * by; k < to; k += 1) { loud[i] += s.loud[k] / c; for (let q = 0; q < BANDS; q += 1) bands[i * BANDS + q] += s.bands[k * BANDS + q] / c; } }
  return { ...s, n, loud, bands };
}
const GAP = 0.34;
/** The cheapest way through both, looking only between `lo[i]` and `hi[i]` for each moment `i` of the first. */
function walk(a, b, lo, hi) {
  const [n, m] = [a.n, b.n]; const gain = b.level - a.level; const steps = []; const costs = []; let prev = null; let was = 0;
  const far = (i, j) => {
    const [p, q] = [a.loud[i] > a.quiet, b.loud[j] > b.quiet]; if (!p && !q) return 0.02; if (p !== q) return 0.9; let s = 0; const [u, v] = [i * BANDS, j * BANDS]; for (let k = 0; k < BANDS; k += 1) s += Math.abs(a.bands[u + k] - b.bands[v + k]); return Math.min(1, (s / BANDS) * 0.075 + Math.abs(b.loud[j] - a.loud[i] - gain) * 0.02);
  };
  for (let i = 0; i <= n; i += 1) {
    const [l, h] = [lo[i], hi[i]]; const row = new Float32Array(h - l + 1).fill(1e9); const how = new Uint8Array(h - l + 1); const cost = new Float32Array(h - l + 1); const top = prev ? prev.length : 0;
    for (let j = l; j <= h; j += 1) {
      const c = j - l; if (!i && !j) { row[c] = 0; continue; } let best = 1e9; let way = 0; const up = j - was;
      if (i && j && up - 1 >= 0 && up - 1 < top && prev[up - 1] < 1e8) { const d = far(i - 1, j - 1); cost[c] = d; best = prev[up - 1] + d; way = 1; } if (i && up >= 0 && up < top && prev[up] + GAP < best) { best = prev[up] + GAP; way = 2; } if (c && row[c - 1] + GAP < best) { best = row[c - 1] + GAP; way = 3; } row[c] = best; how[c] = way;
    }
    steps.push(how); costs.push(cost); prev = row; was = l;
  }
  const path = []; const gone = []; const come = [];
  for (let i = n, j = m; i > 0 || j > 0;) {
    const c = j - lo[i]; const way = steps[i][c]; if (way === 1) { path.push([i - 1, j - 1, costs[i][c]]); i -= 1; j -= 1; } else if ((way === 2 || !j) && i) { i -= 1; const g = gone[gone.length - 1]; if (g && g[0] === i + 1 && g[2] === j) g[0] = i; else gone.push([i, i + 1, j]); } else { j -= 1; const g = come[come.length - 1]; if (g && g[1] === j + 1 && g[0] === i) g[1] = j; else come.push([i, j, j + 1]); }
  }
  return { path: path.reverse(), gone: gone.reverse(), come: come.reverse(), gain };
}
/** Which moment of one is which of the other: from afar first, then closely around that. → {path: [[i, j, d]…], gone: [[i0, i1, j]…], come: [[i, j0, j1]…]}. */
export function alignSounds(a, b) {
  const free = (n, m, wide) => { const lo = new Int32Array(n + 1); const hi = new Int32Array(n + 1); for (let i = 0; i <= n; i += 1) { const at = Math.round((i * m) / Math.max(1, n)); lo[i] = i === 0 ? 0 : Math.max(0, at - wide); hi[i] = i === n ? m : Math.min(m, at + wide); } return [lo, hi]; };
  const by = Math.max(a.n, b.n) > 700 ? 5 : 1; const [A, B] = by > 1 ? [coarse(a, by), coarse(b, by)] : [a, b]; const first = walk(A, B, ...free(A.n, B.n, Math.abs(A.n - B.n) + Math.max(140, Math.round(0.12 * Math.max(A.n, B.n))))); if (by === 1) return first;
  const [n, m] = [a.n, b.n]; const low = new Int32Array(n + 1).fill(m); const high = new Int32Array(n + 1).fill(0); const reach = 8 * by; const mark = (i, j) => { const f = Math.min(n, i * by); if (Math.max(0, j * by - reach) < low[f]) low[f] = Math.max(0, j * by - reach); if (Math.min(m, (j + 1) * by + reach) > high[f]) high[f] = Math.min(m, (j + 1) * by + reach); };
  for (const [i, j] of first.path) mark(i, j); for (const [i, k, j] of first.gone) for (let q = i; q < k; q += 1) mark(q, j); for (const [i, j, k] of first.come) { mark(i, j); mark(i, k); } mark(0, 0); mark(A.n, B.n);
  const lo = new Int32Array(n + 1); const hi = new Int32Array(n + 1); for (let i = 0; i <= n; i += 1) { let l = m; let h = 0; for (let q = Math.max(0, Math.floor(i / by) - 8); q <= Math.min(A.n, Math.ceil(i / by) + 8); q += 1) { const f = Math.min(n, q * by); if (low[f] < l) l = low[f]; if (high[f] > h) h = high[f]; } lo[i] = l; hi[i] = Math.max(l, h); }
  lo[0] = 0; hi[n] = m; for (let i = 1; i <= n; i += 1) hi[i] = Math.max(hi[i], hi[i - 1]); for (let i = n - 1; i >= 0; i -= 1) lo[i] = Math.min(lo[i], lo[i + 1]); return walk(a, b, lo, hi);
}

const span = (r, l) => (r[1] - r[0] < 1 ? (l === 'es' ? `en ${clock(r[0], true).replace('.', ',')}` : `at ${clock(r[0], true)}`) : l === 'es' ? `de ${clock(r[0])} a ${clock(r[1])}` : `from ${clock(r[0])} to ${clock(r[1])}`);
/** Two sounds already heard ({hear}) as the changes between them. */
export function compareSounds(a, b) {
  const { path, gone, come, gain } = alignSounds(a, b); const hop = a.hop; const S = (f) => Math.round(f * hop * 100) / 100; const silent = (s, from, to) => { let q = 0; for (let k = from; k < to; k += 1) if (s.loud[k] <= s.quiet) q += 1; return q >= (to - from) * 0.8; };
  const found = []; const least = 0.3 / hop;
  const near = (list, reach) => list.reduce((out, g) => { const last = out[out.length - 1]; if (last && last.op === g.op && g.a[0] - last.a[1] <= reach && g.b[0] - last.b[1] <= reach) { last.a[1] = g.a[1]; last.b[1] = g.b[1]; last.size += g.size; } else out.push(g); return out; }, []);
  // skips of a frame or two are the pulse of another take, not a cut: they count only when there are many together
  for (const g of near(gone.map(([i, j, k]) => ({ op: '-', a: [i, j], b: [k, k], size: j - i })), 3)) if (g.size >= least) found.push(g);
  for (const g of near(come.map(([k, i, j]) => ({ op: '+', a: [k, k], b: [i, j], size: j - i })), 3)) if (g.size >= least) found.push(g);
  const smooth = path.map((_, k) => { let s = 0; let c = 0; for (let q = Math.max(0, k - 4); q <= Math.min(path.length - 1, k + 4); q += 1) { s += path[q][2]; c += 1; } return s / c; }); const other = [];
  for (let k = 0; k < path.length; k += 1) if (smooth[k] > 0.2) { const last = other[other.length - 1]; if (last && k - last.k <= 10) { last.k = k; last.a[1] = path[k][0] + 1; last.b[1] = path[k][1] + 1; } else other.push({ op: '~', k, a: [path[k][0], path[k][0] + 1], b: [path[k][1], path[k][1] + 1] }); }
  for (const g of other) { const cut = (r, o) => { const h = 2; return r[1] - r[0] > 2 * h + 2 ? [r[0] + h, r[1] - h] : r; }; if (g.b[1] - g.b[0] >= least || g.a[1] - g.a[0] >= least) found.push({ ...g, a: cut(g.a), b: cut(g.b) }); }
  found.sort((x, y) => x.b[0] - y.b[0] || x.a[0] - y.a[0]);
  // what goes and what comes at the same point is one thing in place of another
  const list = []; for (const g of found) { const last = list[list.length - 1]; const close = last && g.a[0] - last.a[1] < 0.5 / hop && g.b[0] - last.b[1] < 0.5 / hop; if (close && !(g.op === last.op && g.op !== '~')) { const quiet = silent(a, ...last.a) && silent(b, ...last.b) && silent(a, ...g.a) && silent(b, ...g.b); last.op = quiet ? last.op : '~'; last.a = [Math.min(last.a[0], g.a[0]), Math.max(last.a[1], g.a[1])]; last.b = [Math.min(last.b[0], g.b[0]), Math.max(last.b[1], g.b[1])]; } else list.push({ ...g }); }
  const changes = []; const put = (op, how, g, more = {}) => { const at = op === 'remove' ? g.a : g.b; const r = at.map(S); changes.push({ op, how, path: `time/${r[0]}`, label: each((l) => { const s = span(r, l); return s[0].toUpperCase() + s.slice(1); }), before: g.a[1] > g.a[0] ? S(g.a[1] - g.a[0]) : null, after: g.b[1] > g.b[0] ? S(g.b[1] - g.b[0]) : null, at: [g.a.map(S), g.b.map(S)], ...more }); };
  for (const g of list) {
    const [x, y] = [g.a[1] - g.a[0], g.b[1] - g.b[0]]; const hush = (x >= least || y >= least) && (x < least || silent(a, ...g.a)) && (y < least || silent(b, ...g.b)); if (hush) {
      const whole = (s, r) => { let [p, q] = r; while (p > 0 && s.loud[p - 1] <= s.quiet) p -= 1; while (q < s.n && s.loud[q] <= s.quiet) q += 1; return [p, q]; }; const w = { a: whole(a, g.a), b: whole(b, g.b) }; const d = w.b[1] - w.b[0] - w.a[1] + w.a[0]; if (Math.abs(d) >= least) put('change', 'pause', w, { delta: S(d) }); continue;
    }
    if (g.op === '-') { g.b[1] = g.b[0]; put('remove', 'stretch', g); } else if (g.op === '+') { g.a[1] = g.a[0]; put('add', 'stretch', g); } else put('change', 'stretch', g);
  }
  const db = Math.round(gain * 10) / 10; if (Math.abs(db) >= 1.5) changes.push({ op: 'change', how: 'level', path: 'level', label: say('Volumen', 'Volume'), before: Math.round(a.level * 10) / 10, after: Math.round(b.level * 10) / 10, delta: db });
  const longer = b.seconds - a.seconds; const clauses = []; const add = (weight, es, en) => clauses.push({ weight, es, en }); const of = (op, how) => changes.filter((c) => c.op === op && c.how === how); const total = (cs, k) => cs.reduce((s, c) => s + (c[k] || 0), 0);
  if (Math.abs(longer) >= 0.3 && !changes.some((c) => c.how !== 'level')) changes.push({ op: 'change', how: 'length', path: 'length', label: say('Duración', 'Length'), before: Math.round(a.seconds * 10) / 10, after: Math.round(b.seconds * 10) / 10, delta: Math.round(longer * 10) / 10 });
  if (Math.abs(longer) >= 0.3) add(8, `${num(Math.abs(longer), 'es')} s más ${longer > 0 ? 'largo' : 'corto'}`, `${num(Math.abs(longer), 'en')} s ${longer > 0 ? 'longer' : 'shorter'}`);
  const other2 = of('change', 'stretch'); const share = total(other2, 'after') / Math.max(0.1, b.seconds); const s = (c, l) => span(c.op === 'remove' ? c.at[0] : c.at[1], l);
  if (other2.length) { if (share > 0.7) add(9, 'suena distinto casi todo', 'nearly all of it sounds different'); else add(9, other2.length === 1 ? `suena distinto ${s(other2[0], 'es')}` : `${other2.length} tramos suenan distinto`, other2.length === 1 ? `sounds different ${s(other2[0], 'en')}` : `${other2.length} stretches sound different`); }
  const [out, neu, rest] = [of('remove', 'stretch'), of('add', 'stretch'), of('change', 'pause')];
  if (out.length) add(7, out.length === 1 ? `fuera lo que iba ${s(out[0], 'es')}` : `${out.length} tramos fuera`, out.length === 1 ? `what went ${s(out[0], 'en')} is out` : `${out.length} stretches are out`); if (neu.length) add(6, neu.length === 1 ? `nuevo ${s(neu[0], 'es')}` : `${neu.length} tramos nuevos`, neu.length === 1 ? `new ${s(neu[0], 'en')}` : `${neu.length} new stretches`);
  if (rest.length) { const t = total(rest, 'delta'); add(5, rest.length === 1 ? `una pausa ${num(Math.abs(t), 'es')} s más ${t > 0 ? 'larga' : 'corta'}` : `cambian ${rest.length} pausas`, rest.length === 1 ? `a pause ${num(Math.abs(t), 'en')} s ${t > 0 ? 'longer' : 'shorter'}` : `${rest.length} pauses change`); }
  if (Math.abs(db) >= 1.5) add(4, `${num(Math.abs(db), 'es', 0)} dB más ${db > 0 ? 'alto' : 'bajo'}`, `${num(Math.abs(db), 'en', 0)} dB ${db > 0 ? 'louder' : 'quieter'}`);
  return { changes, clauses, plan: { steps: { path, gone, come }, gain: db }, measures: { seconds: [Math.round(a.seconds * 10) / 10, Math.round(b.seconds * 10) / 10] } };
}
/** How finely to listen: an hour does not need the detail of a minute. */
export const hopFor = (seconds) => (seconds <= 480 ? 0.04 : seconds <= 1200 ? 0.08 : seconds <= 3600 ? 0.2 : 0.4);

/** Two lists of samples (one channel at 8 kHz) against each other, ready for `y.against` of a sound block. */
export function compareSamples(a, b) {
  const hop = hopFor(Math.max(a.length, b.length) / RATE); const [x, y] = [hear(a, { hop }), hear(b, { hop })]; const got = compareSounds(x, y); const { path, gone, come } = got.plan.steps;
  const all = [...path.map((p) => [p[0], p[1]]), ...gone.flatMap(([i, k, j]) => Array.from({ length: k - i }, (_, q) => [i + q, j, 1])), ...come.flatMap(([i, j, k]) => Array.from({ length: k - j }, (_, q) => [i, j + q, 2]))].sort((p, q) => p[0] + p[1] - q[0] - q[1] || p[0] - q[0]);
  const A = new Int32Array(all.length); const B = new Int32Array(all.length); all.forEach(([i, j, only], k) => { A[k] = only === 2 ? -1 : i; B[k] = only === 1 ? -1 : j; });
  return { ...got, plan: { hop: x.hop, gain: got.plan.gain, A, B, peaks: [x.peak, y.peak], seconds: [x.seconds, y.seconds] } };
}
if (typeof WorkerGlobalScope !== 'undefined' && globalThis instanceof WorkerGlobalScope) {
  globalThis.onmessage = ({ data }) => { try { globalThis.postMessage({ id: data.id, result: compareSamples(data.a, data.b) }); } catch (error) { globalThis.postMessage({ id: data.id, error: String(error && error.message) }); } };
}
