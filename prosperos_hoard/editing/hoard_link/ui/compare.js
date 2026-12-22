// compare.js — what changed between two versions of a thing, as data (docs/commons/compare.md).
// Plain JavaScript without DOM or dependencies: the browser and Node run this same file, and hoard_link/fam_compare.py is
// its Python twin (both run tests/vectors/compare.json). hoard_link/ui/compare.js is canonical; js/hoard-commons/compare.js
// is its copy (scripts/sync_vendored.py).
//
//   const result = compare(before, after);      // texts, blocks of a preview, whole preview answers, or plain objects
//   result.summary.es                           // «3 frases más cortas, fuera el segundo párrafo»
//   result.changes                              // [{id, op: change|add|remove|move, path, label, before, after, parts}]
//   merge(before, after, ['c1', 'c4'])          // before with only those changes
//
// Nothing here calls a model: the summary is counted.

export const VERSION = 1;

// ------------------------------------------------------------------------------------------------------------ small things

const say = (es, en) => ({ es, en });
export const both = (v, lang = 'es') => { const said = v && typeof v === 'object' && !Array.isArray(v) ? v[lang] ?? v.es ?? v.en : v; return said === null || said === undefined ? '' : typeof said === 'object' ? showValue(said, lang) : String(said); };
const LANGS = ['es', 'en'];
const each = (fn) => ({ es: fn('es'), en: fn('en') });

/** 1284.5 → «1.284,5» or "1,284.5". `digits` is the most decimals; zeros at the end go. */
export function num(value, lang = 'es', digits = 2) {
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  let [whole, part = ''] = roundTo(Math.abs(n), digits).split('.');
  part = part.replace(/0+$/, '');
  whole = whole.replace(/\B(?=(\d{3})+$)/g, lang === 'es' ? '.' : ',');
  const text = whole + (part ? (lang === 'es' ? ',' : '.') + part : '');
  return (n < 0 && text !== '0' ? '−' : '') + text;
}
/** Half away from zero, the same digits in both languages. */
function roundTo(n, digits) {
  const k = 10 ** digits; const whole = Math.floor(n * k + 0.5 + 1e-9);
  const text = String(whole).padStart(digits + 1, '0');
  return digits ? text.slice(0, -digits) + '.' + text.slice(-digits) : text;
}
const signed = (value, lang, digits) => (value > 0 ? '+' : '') + num(value, lang, digits);

const fold = (s) => String(s ?? '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const squash = (s) => String(s ?? '').replace(/\s+/g, ' ').trim();
const TOKENS = /\s+|[\p{L}\p{N}_]+|[^\s\p{L}\p{N}_]/gu;
const WORDS = /[\p{L}\p{N}_]+/gu;
const tokensOf = (s) => String(s).match(TOKENS) || [];
const wordsOf = (s) => String(s).match(WORDS) || [];
const isSpace = (t) => /^\s+$/.test(t);
const isWord = (t) => /^[\p{L}\p{N}_]/u.test(t);
const LITTLE = new Set(('a al ante con de del e el en ese esa eso esta este esto la las le les lo los me mi mis muy ni no o para pero por que se si sin su sus te tu un una unas unos y ya '
  + 'an and as at be but by for from he her his i in is it its my not of on or she so that the their them they this to was we were with you your').split(' '));
const cut = (s, n = 60) => { const t = squash(s); return [...t].length <= n ? t : [...t].slice(0, n - 1).join('').replace(/\s+\S*$/, '') + '…'; };
const listed = (items, lang) => (items.length < 2 ? items.join('') : items.slice(0, -1).join(', ') + (lang === 'es' ? (/^h?i(?!e)/i.test(items[items.length - 1]) ? ' e ' : ' y ') : ' and ') + items[items.length - 1]);
const ORDINAL = { es: ['', 'primer', 'segundo', 'tercer', 'cuarto', 'quinto', 'sexto', 'séptimo', 'octavo', 'noveno', 'décimo'], en: ['', 'first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'] };

/** Indices of the heaviest rising subsequence of `values` (all different). */
function rising(values, weights = null) {
  const n = values.length; const order = [...new Set(values)].sort((a, b) => a - b); const rank = new Map(order.map((v, i) => [v, i + 1]));
  const best = new Float64Array(order.length + 1); const who = new Int32Array(order.length + 1).fill(-1); const back = new Int32Array(n).fill(-1); const total = new Float64Array(n);
  for (let i = 0; i < n; i += 1) {
    const r = rank.get(values[i]); let top = 0; let from = -1;
    for (let k = r - 1; k > 0; k -= k & -k) if (best[k] > top) { top = best[k]; from = who[k]; }
    total[i] = top + (weights ? weights[i] : 1); back[i] = from;
    for (let k = r; k <= order.length; k += k & -k) if (total[i] > best[k]) { best[k] = total[i]; who[k] = i; }
  }
  let at = -1; for (let i = 0; i < n; i += 1) if (at < 0 || total[i] > total[at]) at = i;
  const out = []; for (; at >= 0; at = back[at]) out.push(at);
  return out.reverse();
}

/** Longest common subsequence of two lists of strings: [[i, j]…]. Common ends are cut first. */
function common(a, b, limit = 4e6) {
  const out = []; let s = 0; let ea = a.length; let eb = b.length;
  while (s < ea && s < eb && a[s] === b[s]) { out.push([s, s]); s += 1; }
  const tail = []; while (ea > s && eb > s && a[ea - 1] === b[eb - 1]) { ea -= 1; eb -= 1; tail.push([ea, eb]); }
  const n = ea - s; const m = eb - s;
  if (n && m && n * m <= limit) {
    const w = m + 1; const T = new Uint32Array((n + 1) * w);
    for (let i = n - 1; i >= 0; i -= 1) for (let j = m - 1; j >= 0; j -= 1) T[i * w + j] = a[s + i] === b[s + j] ? T[(i + 1) * w + j + 1] + 1 : Math.max(T[(i + 1) * w + j], T[i * w + j + 1]);
    for (let i = 0, j = 0; i < n && j < m;) { if (a[s + i] === b[s + j]) { out.push([s + i, s + j]); i += 1; j += 1; } else if (T[(i + 1) * w + j] >= T[i * w + j + 1]) i += 1; else j += 1; }
  }
  return out.concat(tail.reverse());
}

// ------------------------------------------------------------------------------------------------------------ words of two sentences

/** What differs between two short texts, in pieces a person reads: [['=', …], ['-', …], ['+', …]]. */
export function pieces(before, after) {
  const a = tokensOf(before ?? ''); const b = tokensOf(after ?? '');
  const whole = [['-', String(before ?? '')], ['+', String(after ?? '')]].filter((p) => p[1]);
  if (!a.length || !b.length) return whole;
  const pairs = common(a, b, 3e6);
  const solid = (list) => list.reduce((n, t) => n + (isWord(t) ? (LITTLE.has(fold(t)) ? 0.35 : 1) : 0), 0);
  const kept = solid(pairs.map(([i]) => a[i])); const least = Math.min(solid(a), solid(b)); const most = Math.max(solid(a), solid(b));
  if (most > 2 && kept < Math.max(least * 0.34, most * 0.12)) return whole;
  // runs of [same | gone+new]
  let runs = []; let i = 0; let j = 0;
  const gap = (i1, j1) => { if (i1 > i || j1 > j) runs.push({ del: a.slice(i, i1), ins: b.slice(j, j1) }); };
  for (const [x, y] of pairs) { gap(x, y); const last = runs[runs.length - 1]; if (last && last.same) last.same.push(a[x]); else runs.push({ same: [a[x]] }); i = x + 1; j = y + 1; }
  gap(a.length, b.length);
  // a stray «de la» between two changes is noise: they read as one
  for (let again = true; again;) {
    again = false;
    for (let k = 1; k + 1 < runs.length; k += 1) {
      const [l, m, r] = [runs[k - 1], runs[k], runs[k + 1]];
      if (!m.same || l.same || r.same) continue;
      const weight = solid(m.same); const around = Math.max(solid(l.del) + solid(r.del), solid(l.ins) + solid(r.ins));
      const words = m.same.filter(isWord).length;
      const lone = !words && l.del.length + l.ins.length > 0 && !(m.same.some((t) => !isSpace(t)) && around < 3);
      if ((lone && around > 0 && (solid(l.del) + solid(r.del) > 0) && (solid(l.ins) + solid(r.ins) > 0)) || (words && weight < 1 && around >= 2) || (words === 1 && weight === 1 && around >= 6)) {
        runs.splice(k - 1, 3, { del: [...l.del, ...m.same, ...r.del], ins: [...l.ins, ...m.same, ...r.ins] }); again = true; break;
      }
    }
  }
  const out = []; const push = (k, t) => { if (!t) return; const last = out[out.length - 1]; if (last && last[0] === k) last[1] += t; else out.push([k, t]); };
  for (const run of runs) {
    if (run.same) { push('=', run.same.join('')); continue; }
    let { del, ins } = run; let lead = ''; let tail = '';
    while (del.length && ins.length && isSpace(del[0]) && isSpace(ins[0])) { lead += ins[0]; del = del.slice(1); ins = ins.slice(1); }
    while (del.length && ins.length && isSpace(del[del.length - 1]) && isSpace(ins[ins.length - 1])) { tail = ins[ins.length - 1] + tail; del = del.slice(0, -1); ins = ins.slice(0, -1); }
    push('=', lead); push('-', del.join('')); push('+', ins.join('')); push('=', tail);
  }
  return out;
}

// ------------------------------------------------------------------------------------------------------------ text: sentences

const ABBREVIATION = /(?:^|[\s(«"“¿¡—–-])(?:Sr|Sra|Srta|Sres|Dr|Dra|D|Dña|Ud|Uds|Vd|Vds|Mr|Mrs|Ms|St|Sto|Sta|Prof|Lic|Ing|Arq|Gral|Cap|Cía|Av|Avda|C|pág|págs|núm|p|pp|vs|cf|ca|ej|Ej|fig|Fig|cap|vol|ed|EE|UU|\p{Lu})\.$/u;
const OPENERS = /^[«“"'‘(¿¡—–\-[*_\s]+/u;
const upper = (c) => Boolean(c) && (c.toLowerCase() !== c || /^\p{N}$/u.test(c));
const SENTENCE = /.+?(?:[.!?…]+["»”’')\]]*(?=\s|$)[^\S\n]*\n*|\n+|$)/gs;
/** The cut proposals use (`sentences` of fam-proposals.js): what is chosen here falls on the same passages there. */
export const passages = (text) => String(text).match(SENTENCE) ?? [];

/** A text in sentences that put together again give the same text: {head, units: [{t, tail, p, s, n, start, end, kind}]}. They are the
 *  passages of a proposal, joined where the sentence goes on («El Sr. Ortiz», «—¿Quién? —dijo»). `wide`: paragraphs need a blank line. */
export function sentences(text, wide = null) {
  const src = String(text ?? '').replace(/\r\n?/g, '\n'); const blank = wide ?? /\S[^\S\n]*\n[^\S\n]*\n/.test(src); const units = []; let head = '';
  for (const atom of passages(src)) {
    const t = atom.trim(); const lead = t ? atom.slice(0, atom.indexOf(t)) : ''; const tail = t ? atom.slice(lead.length + t.length) : atom; const last = units[units.length - 1];
    if (last) last.tail += t ? lead : tail; else head += t ? lead : tail; if (!t) continue;
    if (last) {
      const ends = blank ? /\n[^\S\n]*\n/.test(last.tail) : last.tail.includes('\n'); const first = [...t.slice(0, 40).replace(OPENERS, '')][0]; let goes = false;
      if (!ends) goes = last.tail.includes('\n') ? !/[.!?…:;»”"|]$/.test(last.t) && [...t][0].toUpperCase() !== [...t][0] : !upper(first) || (/[^.]\.$/.test(last.t) && ABBREVIATION.test(last.t.slice(-13)));
      if (goes) { last.t += last.tail + t; last.tail = tail; continue; }
      if (ends) last.end = true;
    }
    units.push({ t, tail, p: 0, s: 0, n: 0, kind: 'text', start: !last || last.end, end: false });
  }
  let p = -1; let s = 0; let shown = 0; let kind = 'text';
  units.forEach((u, i) => { if (u.start) { p += 1; s = 0; let whole = u.t; for (let k = i + 1; k < units.length && !units[k].start; k += 1) whole += units[k].t; kind = /^#{1,6}\s/.test(u.t) ? 'title' : /^[\s*_~=·.\-—–#]+$/.test(whole) ? 'rule' : 'text'; if (kind === 'text') shown += 1; } u.p = p; u.s = s; u.n = shown; u.kind = kind; s += 1; });
  if (units.length) units[units.length - 1].end = true;
  return { head, units, paragraphs: p + 1 };
}

const weigh = (w) => (LITTLE.has(w) ? 3 : 10);                         // whole numbers: the same sum in any order
function bagOf(text) { const bag = new Map(); let total = 0; let solid = 0; for (const word of wordsOf(fold(text))) { bag.set(word, (bag.get(word) || 0) + 1); total += weigh(word); if (weigh(word) === 10) solid += 1; } return { bag, total, solid }; }
function alike(a, b, near = false) {
  if (!a.total || !b.total) return 0;
  const [x, y] = a.bag.size <= b.bag.size ? [a, b] : [b, a]; let shared = 0;
  for (const [w, n] of x.bag) { const k = y.bag.get(w); if (k) shared += weigh(w) * Math.min(n, k); }
  const dice = (2 * shared) / (a.total + b.total);
  return near && Math.min(a.solid, b.solid) >= 3 ? Math.max(dice, (0.8 * shared) / Math.min(a.total, b.total)) : dice;
}
const joined = (bags) => { const bag = new Map(); let total = 0; let solid = 0; for (const b of bags) { for (const [w, n] of b.bag) bag.set(w, (bag.get(w) || 0) + n); total += b.total; solid += b.solid; } return { bag, total, solid }; };

/** Pairs two lists of units ({key, bag, words}) in order, and then what changed places. Returns [{a: [i, i2], b: [j, j2], moved}]. */
function align(A, B, { floor = 0.42, moveWords = 4, moveLike = 0.7 } = {}) {
  const toB = new Int32Array(A.length).fill(-1); const toA = new Int32Array(B.length).fill(-1); const pair = (i, j) => { toB[i] = j; toA[j] = i; };
  const stack = [[0, A.length, 0, B.length]];
  while (stack.length) {
    let [a0, a1, b0, b1] = stack.pop();
    while (a0 < a1 && b0 < b1 && A[a0].key === B[b0].key) pair(a0++, b0++);
    while (a0 < a1 && b0 < b1 && A[a1 - 1].key === B[b1 - 1].key) pair(--a1, --b1);
    if (a0 >= a1 || b0 >= b1) continue;
    const seen = new Map();
    for (let i = a0; i < a1; i += 1) { const e = seen.get(A[i].key) || [0, 0, 0, 0]; e[0] += 1; e[1] = i; seen.set(A[i].key, e); }
    for (let j = b0; j < b1; j += 1) { const e = seen.get(B[j].key); if (e) { e[2] += 1; e[3] = j; } }
    let marks = [...seen.values()].filter((e) => e[0] === 1 && e[2] === 1).map((e) => [e[1], e[3]]);
    if (!marks.length && (a1 - a0) * (b1 - b0) > 200000) marks = likely(A, B, a0, a1, b0, b1);
    if (marks.length) {
      marks.sort((x, y) => x[0] - y[0]);
      const kept = rising(marks.map((m) => m[1]), marks.map((m) => 1 + A[m[0]].words + 0.1 / (1 + Math.abs(m[0] - a0 - m[1] + b0)))).map((k) => marks[k]);
      let [i, j] = [a0, b0]; for (const [x, y] of kept) { pair(x, y); stack.push([i, x, j, y]); i = x + 1; j = y + 1; } stack.push([i, a1, j, b1]);
      continue;
    }
    if ((a1 - a0) * (b1 - b0) > 4e6) continue;
    // the best way through the gap, by likeness
    const n = a1 - a0; const m = b1 - b0; const w = m + 1; const T = new Float64Array((n + 1) * w); const S = new Float32Array(n * m);
    for (let i = n - 1; i >= 0; i -= 1) for (let j = m - 1; j >= 0; j -= 1) {
      const x = A[a0 + i]; const y = B[b0 + j]; const s = x.key === y.key ? 1.3 : alike(x.bag, y.bag, true); S[i * m + j] = s;
      const skip = Math.max(T[(i + 1) * w + j], T[i * w + j + 1]); T[i * w + j] = s >= floor ? Math.max(skip, T[(i + 1) * w + j + 1] + s) : skip;
    }
    for (let i = 0, j = 0; i < n && j < m;) {
      const here = T[i * w + j]; const s = S[i * m + j];
      if (s >= floor && Math.abs(here - (T[(i + 1) * w + j + 1] + s)) < 1e-6 && here > Math.max(T[(i + 1) * w + j], T[i * w + j + 1]) - 1e-9) { pair(a0 + i, b0 + j); i += 1; j += 1; }
      else if (T[(i + 1) * w + j] >= T[i * w + j + 1]) i += 1; else j += 1;
    }
  }
  // one that became several, or several that became one
  const groups = [];
  const free = (list, k) => k >= 0 && k < list.length && list[k] === -1;
  for (let i = 0; i < A.length; i += 1) {
    if (toB[i] < 0) continue; const g = { a: [i, i], b: [toB[i], toB[i]], moved: false };
    if (A[i].key !== B[toB[i]].key) {
      for (let again = true; again;) {
        again = false; const bagA = joined(A.slice(g.a[0], g.a[1] + 1).map((u) => u.bag)); const bagB = joined(B.slice(g.b[0], g.b[1] + 1).map((u) => u.bag)); const now = alike(bagA, bagB);
        const tries = [];
        if (g.a[0] === g.a[1]) { if (free(toA, g.b[1] + 1)) tries.push([alike(bagA, joined([bagB, B[g.b[1] + 1].bag])), 'b', 1]); if (free(toA, g.b[0] - 1)) tries.push([alike(bagA, joined([bagB, B[g.b[0] - 1].bag])), 'b', 0]); }
        if (g.b[0] === g.b[1]) { if (free(toB, g.a[1] + 1)) tries.push([alike(bagB, joined([bagA, A[g.a[1] + 1].bag])), 'a', 1]); if (free(toB, g.a[0] - 1)) tries.push([alike(bagB, joined([bagA, A[g.a[0] - 1].bag])), 'a', 0]); }
        tries.sort((x, y) => y[0] - x[0]);
        if (tries.length && tries[0][0] > now + 0.06) { const [, side, end] = tries[0]; g[side][end] += end ? 1 : -1; if (side === 'b') toA[g.b[end]] = i; else toB[g.a[end]] = g.b[0]; again = true; }
      }
    }
    groups.push(g); i = Math.max(i, g.a[1]);
  }
  // what changed places: the same words, or nearly, somewhere else
  const loose = new Map(); for (let j = 0; j < B.length; j += 1) if (toA[j] < 0) { const l = loose.get(B[j].key); if (l) l.push(j); else loose.set(B[j].key, [j]); }
  const jump = (i, j) => { pair(i, j); const run = groups[groups.length - 1]; if (run && run.moved && run.a[1] === i - 1 && run.b[1] === j - 1) { run.a[1] = i; run.b[1] = j; run.same &&= A[i].key === B[j].key; } else groups.push({ a: [i, i], b: [j, j], moved: true, same: A[i].key === B[j].key }); };
  if (loose.size) {
    for (let i = 0; i < A.length; i += 1) {
      if (toB[i] >= 0) continue; const run = groups[groups.length - 1]; const next = run && run.moved && run.a[1] === i - 1 ? run.b[1] + 1 : -1;
      if (next > 0 && next < B.length && toA[next] < 0 && (A[i].key === B[next].key || alike(A[i].bag, B[next].bag) >= moveLike)) { jump(i, next); continue; }
      if (A[i].words < moveWords) continue;
      const j = (loose.get(A[i].key) || []).find((k) => toA[k] < 0); if (j === undefined) continue;
      jump(i, j);
      for (let k = 1; i - k >= 0 && j - k >= 0 && toB[i - k] < 0 && toA[j - k] < 0 && A[i - k].key === B[j - k].key; k += 1) { pair(i - k, j - k); const g = groups[groups.length - 1]; g.a[0] = i - k; g.b[0] = j - k; }
    }
    const index = new Map(); for (let j = 0; j < B.length; j += 1) if (toA[j] < 0) for (const w of B[j].bag.bag.keys()) if (!LITTLE.has(w)) { const l = index.get(w); if (l) l.push(j); else index.set(w, [j]); }
    for (let i = 0; i < A.length; i += 1) {
      if (toB[i] >= 0 || A[i].bag.solid < 4) continue; const tally = new Map();
      for (const w of A[i].bag.bag.keys()) { const l = index.get(w); if (l && l.length < 40) for (const j of l) tally.set(j, (tally.get(j) || 0) + 1); }
      let best = -1; let top = moveLike; for (const [j] of [...tally].sort((x, y) => y[1] - x[1] || x[0] - y[0]).slice(0, 8)) if (toA[j] < 0) { const s = alike(A[i].bag, B[j].bag); if (s > top) { top = s; best = j; } }
      if (best >= 0) jump(i, best);
    }
  }
  return { groups, toA, toB };
}
/** Anchors for a big gap without exact ones: pairs that share their rarest words. */
function likely(A, B, a0, a1, b0, b1) {
  const index = new Map(); for (let j = b0; j < b1; j += 1) for (const w of B[j].bag.bag.keys()) { const l = index.get(w); if (l) l.push(j); else index.set(w, [j]); }
  const out = []; const used = new Set();
  for (let i = a0; i < a1; i += 1) {
    const tally = new Map(); for (const w of A[i].bag.bag.keys()) { const l = index.get(w); if (l && l.length <= 12) for (const j of l) tally.set(j, (tally.get(j) || 0) + 1); }
    let best = -1; let top = 0.5; for (const j of tally.keys()) { const s = alike(A[i].bag, B[j].bag); if (s > top && !used.has(j)) { top = s; best = j; } }
    if (best >= 0) { used.add(best); out.push([i, best]); }
  }
  return out;
}

/** A unit whose words are counted only if someone asks: in a long text nearly all of it is the same. */
const lazily = (u) => { let bag = null; Object.defineProperty(u, 'bag', { get: () => (bag ??= bagOf(u.t)), enumerable: false }); return u; };
const unitsFor = (list) => list.map((u) => lazily({ ...u, key: squash(u.t), words: wordsOf(u.t).length }));
const textOf = (units, from, to) => { let out = ''; for (let i = from; i <= to; i += 1) out += units[i].t + (i < to ? units[i].tail : ''); return out; };

/** The plan of a comparison of two texts: what stays, and each change in its place. `merge` and the page both walk it. */
function planText(a, b) {
  const wide = [a, b].some((x) => /\S[^\S\n]*\n[^\S\n]*\n\s*\S/.test(x.replace(/\r\n?/g, '\n')));
  const X = sentences(a, wide); const Y = sentences(b, wide); const A = unitsFor(X.units); const B = unitsFor(Y.units);
  const brief = [...A, ...B].reduce((n, u) => n + u.words, 0) < (A.length + B.length) * 4;      // a list: what moves in it are short lines
  const { groups, toA, toB } = align(A, B, brief ? { moveWords: 1 } : {});
  const fixed = groups.filter((g) => !g.moved).sort((x, y) => x.b[0] - y.b[0]); const moved = groups.filter((g) => g.moved);
  const flow = []; const changes = [];
  const place = (units, i) => ({ p: units[i].p, s: units[i].s, n: units[i].n });
  const make = (op, how, ga, gb, more = {}) => {
    const c = { op, how, ...(gb ? { to: place(B, gb[0]) } : {}), ...(ga ? { from: place(A, ga[0]) } : {}), before: ga ? textOf(A, ...ga) : null, after: gb ? textOf(B, ...gb) : null, ga, gb, ...more };
    changes.push(c); return c;
  };
  const whole = (units, i, j) => units[i].start && units[j].end;
  const runs = (list, units) => { const out = []; for (const i of list) { const last = out[out.length - 1]; if (last && last[1] === i - 1 && !units[i - 1].end) last[1] = i; else out.push([i, i]); } return out; };
  const leaving = new Map(moved.map((g) => [g.a[0], g])); const arriving = new Map(moved.map((g) => [g.b[0], g]));
  const ends = [...fixed, { a: [A.length, A.length], b: [B.length, B.length], last: true }]; let i = 0; let j = 0; let prev = null;
  for (const g of ends) {
    const goneAll = []; const newAll = []; const exits = []; const entries = [];
    for (let k = i; k < g.a[0]; k += 1) if (toB[k] < 0) goneAll.push(k); else if (leaving.has(k)) exits.push(leaving.get(k));
    for (let k = j; k < g.b[0]; k += 1) if (toA[k] < 0) newAll.push(k); else if (arriving.has(k)) entries.push(arriving.get(k));
    const goneRuns = runs(goneAll, A); const newRuns = runs(newAll, B); const items = [];
    const inside = prev && !g.last ? !A[prev.a[1]].end || !A[g.a[0]].start : prev ? !A[prev.a[1]].end : !g.last && !A[g.a[0]].start;
    const lone = goneRuns.length === 1 && newRuns.length === 1;
    if (lone && (inside || whole(A, ...goneRuns[0]) === whole(B, ...newRuns[0])) && !(whole(A, ...goneRuns[0]) && goneRuns[0][1] > goneRuns[0][0] + 1)) items.push({ at: goneRuns[0][0], bt: newRuns[0][0], c: make('change', 'rewritten', goneRuns[0], newRuns[0]) });
    else {
      for (const r of goneRuns) items.push({ at: r[0], bt: -1, c: make('remove', whole(A, ...r) ? 'paragraph' : 'sentence', r, null, { size: r[1] - r[0] + 1 }) });
      for (const r of newRuns) items.push({ at: Infinity, bt: r[0], c: make('add', whole(B, ...r) ? 'paragraph' : 'sentence', null, r, { size: r[1] - r[0] + 1 }) });
    }
    for (const m of exits) { m.c ||= make('move', whole(A, ...m.a) || whole(B, ...m.b) ? 'paragraph' : 'sentence', m.a, m.b, { size: m.a[1] - m.a[0] + 1, edited: !m.same }); items.push({ at: m.a[0], bt: -1, c: m.c, side: 'from' }); }
    for (const m of entries) { m.c ||= make('move', whole(A, ...m.a) || whole(B, ...m.b) ? 'paragraph' : 'sentence', m.a, m.b, { size: m.a[1] - m.a[0] + 1, edited: !m.same }); items.push({ at: Infinity, bt: m.b[0], c: m.c, side: 'to' }); }
    items.sort((x, y) => (x.at === Infinity ? 1 : 0) - (y.at === Infinity ? 1 : 0) || (x.at !== Infinity ? x.at - y.at : x.bt - y.bt));
    for (const it of items) flow.push({ c: it.c, side: it.side || 'whole', ga: it.side === 'to' ? null : it.c.ga, gb: it.side === 'from' ? null : it.c.gb });
    if (g.last) break;
    if (prev && prev.a[1] === g.a[0] - 1 && prev.b[1] === g.b[0] - 1 && A[prev.a[1]].end !== B[prev.b[1]].end) {
      const cut2 = B[prev.b[1]].end; const c = make('change', cut2 ? 'split' : 'joined', prev.a, g.b);
      c.before = textOf(A, prev.a[1], prev.a[1]) + A[prev.a[1]].tail + textOf(A, g.a[0], g.a[0]); c.after = textOf(B, prev.b[1], prev.b[1]) + B[prev.b[1]].tail + textOf(B, g.b[0], g.b[0]);
      flow.push({ brk: c, bi: prev.b[1] });
    }
    const same = g.a[0] === g.a[1] && g.b[0] === g.b[1] && A[g.a[0]].key === B[g.b[0]].key;
    if (same) flow.push({ same: true, ga: g.a, gb: g.b });
    else { const c = make('change', howText(textOf(A, ...g.a), textOf(B, ...g.b), g), g.a, g.b); flow.push({ c, side: 'whole', ga: g.a, gb: g.b }); }
    prev = g; i = g.a[1] + 1; j = g.b[1] + 1;
  }
  return { flow, changes: flow.filter((f) => (f.c && f.side !== 'from') || f.brk).map((f) => f.c || f.brk), A, B, head: [X.head, Y.head], paragraphs: [X.paragraphs, Y.paragraphs] };
}
function howText(before, after, g) {
  const plain = (s) => wordsOf(fold(s)).join(' '); const x = wordsOf(before); const y = wordsOf(after);
  if (plain(before) === plain(after)) return x.join(' ') === y.join(' ') ? 'punctuation' : 'spelling';
  if (g.a[1] === g.a[0] && g.b[1] > g.b[0]) return 'divided';
  if (g.b[1] === g.b[0] && g.a[1] > g.a[0]) return 'fused';
  return y.length < x.length ? 'shorter' : y.length > x.length ? 'longer' : 'words';
}

/** When a side is only the beginning of the thing (`truncated`), what comes after the cut is not a change: it leaves the plan. */
function upToTheCut(plan, cutA, cutB) {
  const last = plan.flow.reduce((n, f, i) => (f.same || (f.ga && f.gb) ? i : n), -1); const over = (f, i) => { if (f.same) return false; const c = f.c || f.brk; if (c.op === 'move') return false; return (cutA && ((c.ga && c.ga[1] === plan.A.length - 1) || (i > last && !c.ga))) || (cutB && ((c.gb && c.gb[1] === plan.B.length - 1) || (i > last && !c.gb))); };
  const out = new Set(plan.flow.filter(over).map((f) => f.c || f.brk)); plan.flow = plan.flow.filter((f) => !out.has(f.c || f.brk)); plan.changes = plan.changes.filter((c) => !out.has(c));
}
function compareText(a, b, cutA = false, cutB = false) {
  const plan = planText(a, b); if (cutA || cutB) upToTheCut(plan, cutA, cutB); const { changes } = plan;
  for (const c of changes) {
    if (c.op === 'change' && !['rewritten', 'split', 'joined'].includes(c.how)) c.parts = pieces(c.before, c.after);
    else if (c.op === 'change' && c.how === 'rewritten') c.parts = [['-', c.before], ['+', c.after]];
    else if (c.op === 'move' && c.edited) c.parts = pieces(c.before, c.after);
    const at = c.to || c.from; c.path = `p${at.p + 1}/s${at.s + 1}`;
    c.label = c.how === 'paragraph' || c.how === 'split' || c.how === 'joined' ? say(`Párrafo ${at.n || at.p + 1}`, `Paragraph ${at.n || at.p + 1}`) : say(`Párrafo ${at.n || at.p + 1}, frase ${at.s + 1}`, `Paragraph ${at.n || at.p + 1}, sentence ${at.s + 1}`);
  }
  const words = [plan.A.reduce((n, u) => n + u.words, 0), plan.B.reduce((n, u) => n + u.words, 0)];
  return { changes, clauses: textClauses(plan, cutA || cutB ? [0, 0] : words), plan, partial: cutA || cutB, measures: { words, paragraphs: plan.paragraphs, sentences: [plan.A.length, plan.B.length] } };
}

/** The same word put in place of another again and again. */
function replaced(changes) {
  const tally = new Map();
  for (const c of changes) for (let k = 0; k + 1 < (c.parts || []).length; k += 1) { const [x, y] = [c.parts[k], c.parts[k + 1]]; if (x[0] === '-' && y[0] === '+' && x[1].length < 40 && y[1].length < 40 && isWord(x[1])) { const key = x[1].trim() + '\u0000' + y[1].trim(); const e = tally.get(key) || [0, new Set()]; e[0] += 1; e[1].add(c); tally.set(key, e); } }
  const top = [...tally].sort((x, y) => y[1][0] - x[1][0])[0];
  if (!top || top[1][0] < 3) return null; const [from, to] = top[0].split('\u0000');
  const only = [...top[1][1]].filter((c) => c.parts.filter((p) => p[0] === '-').every((p) => p[1].trim() === from) && c.parts.filter((p) => p[0] === '+').every((p) => p[1].trim() === to));
  return { from, to, times: top[1][0], only };
}

function textClauses(plan, words) {
  const { changes, A, B, paragraphs } = plan; const out = []; const add = (weight, es, en) => out.push({ weight, es, en });
  if (A.length <= 1 && B.length <= 1 && changes.length === 1 && changes[0].before && changes[0].after) { const { before, after } = changes[0]; add(9, `«${cut(before, 40)}» pasa a «${cut(after, 40)}»`, `“${cut(before, 40)}” becomes “${cut(after, 40)}”`); return out; }
  let list = changes; const swap = replaced(changes);
  if (swap) { add(10, `«${swap.from}» pasa a «${swap.to}» en ${swap.times} sitios`, `“${swap.from}” becomes “${swap.to}” in ${swap.times} places`); list = changes.filter((c) => !swap.only.includes(c)); }
  const of = (op, ...how) => list.filter((c) => c.op === op && (!how.length || how.includes(c.how)));
  const frases = (n) => (n === 1 ? ['una frase', 'one sentence'] : [`${n} frases`, `${n} sentences`]);
  const edits = of('change', 'shorter', 'longer', 'words', 'divided', 'fused', 'rewritten');
  const kinds = [['shorter', 'más corta', 'más cortas', 'shorter'], ['longer', 'más larga', 'más largas', 'longer'], ['words', 'cambiada', 'cambiadas', 'changed'], ['rewritten', 'reescrita', 'reescritas', 'rewritten'],
    ['divided', 'partida', 'partidas', 'divided'], ['fused', 'unida a la de al lado', 'unidas a la de al lado', 'merged']].map((k) => [edits.filter((c) => c.how === k[0]).length, k]).filter((k) => k[0]);
  if (kinds.length > 2) { const [es, en] = frases(edits.length); add(8, `${es} cambiadas`, `${en} changed`); }
  else kinds.sort((x, y) => y[0] - x[0]).forEach(([n, k], i) => { const [es, en] = frases(n); add(8 - i / 10, `${i ? (n === 1 ? 'una' : n) : es} ${n === 1 ? k[1] : k[2]}`, i ? `${n === 1 ? 'one' : n} ${k[3]}` : n === 1 ? `one ${k[3]} sentence` : `${n} ${k[3]} sentences`); });
  const gone = of('remove', 'paragraph'); const fresh = of('add', 'paragraph'); const last = [Math.max(0, ...A.map((u) => u.n)), Math.max(0, ...B.map((u) => u.n))];
  const nth = (n) => (n > 0 && n <= 10 ? [`el ${ORDINAL.es[n]} párrafo`, `the ${ORDINAL.en[n]} paragraph`] : [`el párrafo ${n}`, `paragraph ${n}`]);
  const titled = (c) => (c.from || c.to) && (c.before || c.after || '').startsWith('#');
  if (gone.length === 1) { const c = gone[0]; if (titled(c)) add(7, `fuera el título «${cut(c.before.replace(/^#+\s*/, ''), 30)}»`, `the heading “${cut(c.before.replace(/^#+\s*/, ''), 30)}” is out`); else { const [es, en] = last[0] > 1 && c.from.n === last[0] ? ['el último párrafo', 'the last paragraph'] : nth(c.from.n || c.from.p + 1); add(7, `fuera ${es}`, `${en} is out`); } }
  else if (gone.length > 1) { const ns = gone.map((c) => String(c.from.n || c.from.p + 1)); if (gone.length <= 3) add(7, `fuera los párrafos ${listed(ns, 'es')}`, `paragraphs ${listed(ns, 'en')} are out`); else add(7, `fuera ${gone.length} párrafos`, `${gone.length} paragraphs are out`); }
  if (fresh.length === 1) {
    const c = fresh[0]; const n = c.to.n || c.to.p + 1;
    if (titled(c)) add(6, `título nuevo, «${cut(c.after.replace(/^#+\s*/, ''), 30)}»`, `new heading, “${cut(c.after.replace(/^#+\s*/, ''), 30)}”`);
    else add(6, `un párrafo nuevo ${n === 1 ? 'al principio' : n === last[1] ? 'al final' : `tras el ${n - 1}`}`, `a new paragraph ${n === 1 ? 'at the start' : n === last[1] ? 'at the end' : `after ${n - 1}`}`);
  } else if (fresh.length > 1) add(6, `${fresh.length} párrafos nuevos`, `${fresh.length} new paragraphs`);
  const jumps = of('move', 'paragraph'); const hops = of('move', 'sentence');
  if (jumps.length === 1) { const c = jumps[0]; const n = c.to.n; const many = plan.A[c.ga[1]].n - plan.A[c.ga[0]].n + 1; const who = many > 1 ? [`los párrafos ${c.from.n} a ${plan.A[c.ga[1]].n} pasan`, `paragraphs ${c.from.n} to ${plan.A[c.ga[1]].n} move`] : [`el párrafo ${c.from.n} pasa`, `paragraph ${c.from.n} moves`]; const end = plan.B[c.gb[1]].n === last[1]; add(5, `${who[0]} ${n === 1 ? 'al principio' : end ? 'al final' : `al ${n}`}`, `${who[1]} ${n === 1 ? 'to the start' : end ? 'to the end' : `to ${n}`}`); }
  else if (jumps.length > 1) add(5, `${jumps.length} párrafos cambian de sitio`, `${jumps.length} paragraphs move`);
  if (hops.length) add(5, hops.length === 1 ? 'una frase cambia de sitio' : `${hops.length} frases cambian de sitio`, hops.length === 1 ? 'one sentence moves' : `${hops.length} sentences move`);
  const sum = (l) => l.reduce((n, c) => n + (c.size || 1), 0); const lost = sum(of('remove', 'sentence')); const won = sum(of('add', 'sentence'));
  if (lost) { const [es, en] = frases(lost); add(6.5, `${es} menos`, `${en} fewer`); }
  if (won) { const [es, en] = frases(won); add(6.4, won === 1 ? 'una frase nueva' : `${es} nuevas`, won === 1 ? 'a new sentence' : `${won} new sentences`); }
  const splits = of('change', 'split').length; const joins = of('change', 'joined').length;
  if (splits) add(3, splits === 1 ? 'un párrafo partido en dos' : `${splits} párrafos partidos`, splits === 1 ? 'one paragraph split in two' : `${splits} paragraphs split`);
  if (joins) add(3, joins === 1 ? 'dos párrafos juntos' : `${joins} párrafos unidos al siguiente`, joins === 1 ? 'two paragraphs joined' : `${joins} paragraphs joined to the next`);
  const marks = of('change', 'punctuation').length; const spell = of('change', 'spelling').length;
  if (marks) add(2, `puntuación en ${frases(marks)[0]}`, `punctuation in ${frases(marks)[1]}`);
  if (spell) add(2.5, `ortografía o mayúsculas en ${frases(spell)[0]}`, `spelling or capitals in ${frases(spell)[1]}`);
  const delta = words[1] - words[0];
  if (Math.abs(delta) >= 30 && Math.abs(delta) >= words[0] * 0.02 && words[0] && words[1]) add(4, `${num(Math.abs(delta), 'es')} palabras ${delta < 0 ? 'menos' : 'más'}`, `${num(Math.abs(delta), 'en')} words ${delta < 0 ? 'fewer' : 'more'}`);
  return out;
}

function mergeText(a, b, plan, keep) {
  if (plan.changes.every((c) => keep.has(c.id))) return b; if (!plan.changes.some((c) => keep.has(c.id))) return a;
  const { A, B } = plan; const out = []; const breaks = new Map();
  const take = (units, range, side) => { for (let k = range[0]; k <= range[1]; k += 1) out.push({ t: units[k].t, a: side === 'a' ? k : null, b: side === 'b' ? k : null }); };
  for (const f of plan.flow) {
    if (f.brk) { breaks.set(f.bi, keep.has(f.brk.id)); continue; }
    if (f.same) { out.push({ t: B[f.gb[0]].t, a: f.ga[0], b: f.gb[0] }); continue; }
    const yes = keep.has(f.c.id);
    if (f.side === 'from') { if (!yes) take(A, f.ga, 'a'); } else if (f.side === 'to') { if (yes) take(B, f.gb, 'b'); }
    else if (yes) { if (f.gb) { take(B, f.gb, 'b'); if (f.ga) out[out.length - 1].a = f.ga[1]; if (f.ga) out[out.length - (f.gb[1] - f.gb[0] + 1)].a ??= f.ga[0]; } }
    else if (f.ga) { take(A, f.ga, 'a'); if (f.gb) { out[out.length - 1].b = f.gb[1]; out[out.length - (f.ga[1] - f.ga[0] + 1)].b ??= f.gb[0]; } }
  }
  const wide = [...A, ...B].find((u) => u.end && /\n/.test(u.tail))?.tail || '\n\n'; let text = plan.head[0];
  out.forEach((u, k) => {
    text += u.t; const n = out[k + 1]; if (!n) return;
    const nextB = u.b !== null && n.b !== null && firstOf(n, 'b') === u.b + 1; const nextA = u.a !== null && n.a !== null && firstOf(n, 'a') === u.a + 1;
    if (nextB && nextA) text += (breaks.has(u.b) && !breaks.get(u.b) ? A[u.a] : B[u.b]).tail;
    else if (nextB) text += B[u.b].tail; else if (nextA) text += A[u.a].tail;
    else { const ended = u.b !== null ? B[u.b].end : A[u.a].end; const starts = n.b !== null ? B[n.b].start : A[n.a].start; text += ended || starts ? wide : ' '; }
  });
  const tail = (units) => (units.length ? units[units.length - 1].tail : ''); return text + (tail(A) || tail(B));
}
const firstOf = (u, side) => u[side];

// ------------------------------------------------------------------------------------------------------------ code: lines

const FUNCTION = /^\s*(?:export\s+|default\s+|async\s+|public\s+|private\s+|protected\s+|static\s+)*(?:def|class|function\*?|func|fn|interface|struct|enum|impl|sub)\s+([\p{L}\p{N}_$.]+)|^\s*(?:export\s+)?(?:const|let|var)\s+([\p{L}\p{N}_$]+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[\p{L}_$][\p{L}\p{N}_$]*)\s*=>/u;
const linesOf = (s) => { const l = String(s ?? '').replace(/\r\n?/g, '\n').split('\n'); if (l.length > 1 && l[l.length - 1] === '') l.pop(); return l; };

function planCode(a, b) {
  const units = (lines) => lines.map((t) => lazily({ t, key: t.trimEnd(), words: t.trim().length > 2 ? 4 : 0 }));
  const X = linesOf(a); const Y = linesOf(b); const A = units(X); const B = units(Y); const { groups, toA } = align(A, B, { floor: 0.5, moveWords: 9, moveLike: 9 });
  const flow = []; const changes = []; const fixed = groups.filter((g) => !g.moved).sort((x, y) => x.b[0] - y.b[0]);
  const same = (g) => g.a[0] === g.a[1] && g.b[0] === g.b[1] && A[g.a[0]].key === B[g.b[0]].key;
  let i = 0; let j = 0; let hunk = null; const open = () => { if (!hunk) { hunk = { a: [i, i - 1], b: [j, j - 1], rows: [] }; } return hunk; };
  const shut = () => { if (!hunk) return; const { a: x, b: y } = hunk; const op = x[1] < x[0] ? 'add' : y[1] < y[0] ? 'remove' : 'change'; const before = X.slice(x[0], x[1] + 1); const after = Y.slice(y[0], y[1] + 1);
    const c = { op, how: op === 'change' && before.map((l) => l.trim()).join('\n') === after.map((l) => l.trim()).join('\n') ? 'indent' : 'lines', before: op === 'add' ? null : before.join('\n'), after: op === 'remove' ? null : after.join('\n'), lines: { a: [x[0] + 1, x[1] + 1], b: [y[0] + 1, y[1] + 1] }, rows: hunk.rows, ga: x, gb: y };
    changes.push(c); flow.push({ c }); hunk = null; };
  for (const g of [...fixed, null]) {
    const [ai, bj] = g ? [g.a[0], g.b[0]] : [A.length, B.length];
    if (ai > i || bj > j) { const h = open(); for (let k = i; k < ai; k += 1) h.rows.push([k, -1]); for (let k = j; k < bj; k += 1) h.rows.push([-1, k]); h.a[1] = ai - 1; h.b[1] = bj - 1; i = ai; j = bj; }
    if (!g) break;
    if (same(g)) { shut(); const last = flow[flow.length - 1]; if (last && last.same) { last.ga[1] = i; last.gb[1] = j; } else flow.push({ same: true, ga: [i, i], gb: [j, j] }); }
    else { const h = open(); for (let k = 0; k <= Math.max(g.a[1] - g.a[0], g.b[1] - g.b[0]); k += 1) h.rows.push([g.a[0] + k <= g.a[1] ? g.a[0] + k : -1, g.b[0] + k <= g.b[1] ? g.b[0] + k : -1]); h.a[1] = g.a[1]; h.b[1] = g.b[1]; }
    i = g.a[1] + 1; j = g.b[1] + 1;
  }
  shut(); void toA;
  return { flow, changes, X, Y };
}
function compareCode(a, b) {
  const plan = planCode(a, b); const { changes, X, Y } = plan; const where = new Set(); let more = 0; let less = 0; let edited = 0;
  for (const c of changes) {
    const at = c.op === 'remove' ? c.ga[0] : c.gb[0]; const lines = c.op === 'remove' ? X : Y; let name = '';
    for (let k = Math.min(at, lines.length - 1); k >= 0 && k > at - 400; k -= 1) { const m = FUNCTION.exec(lines[k]); if (m) { name = m[1] || m[2]; break; } }
    if (name) where.add(name); c.path = `l${at + 1}`; c.label = name ? say(`Línea ${at + 1}, en ${name}`, `Line ${at + 1}, in ${name}`) : say(`Línea ${at + 1}`, `Line ${at + 1}`);
    for (const [x, y] of c.rows) if (x < 0) more += 1; else if (y < 0) less += 1; else if (X[x] !== Y[y]) edited += 1;
    if (c.op === 'change') c.parts = c.rows.length <= 400 ? c.rows.flatMap(([x, y], k) => { const end = k < c.rows.length - 1 ? '\n' : ''; return x < 0 ? [['+', Y[y] + end]] : y < 0 ? [['-', X[x] + end]] : [...pieces(X[x], Y[y]), ['=', end]].filter((p) => p[1]); }) : [['-', c.before], ['+', c.after]];
  }
  const out = []; const add = (weight, es, en) => out.push({ weight, es, en }); const l = (n) => (n === 1 ? ['una línea', 'one line'] : [`${num(n, 'es')} líneas`, `${num(n, 'en')} lines`]);
  if (changes.length && changes.every((c) => c.how === 'indent')) add(8, 'solo cambia el sangrado', 'only the indentation changes');
  else { if (edited) add(8, `${l(edited)[0]} cambiada${edited === 1 ? '' : 's'}`, `${l(edited)[1]} changed`); if (more) add(7, `${l(more)[0]} nueva${more === 1 ? '' : 's'}`, `${more === 1 ? 'a new line' : `${num(more, 'en')} new lines`}`); if (less) add(6, `${l(less)[0]} menos`, `${l(less)[1]} fewer`); }
  if (changes.length && where.size && where.size <= 3) add(5, `en ${listed([...where], 'es')}`, `in ${listed([...where], 'en')}`); else if (changes.length > 1) add(5, `en ${changes.length} sitios`, `in ${changes.length} places`);
  return { changes, clauses: out, plan, measures: { lines: [X.length, Y.length] } };
}
function mergeCode(a, b, plan, keep) {
  if (plan.changes.every((c) => keep.has(c.id))) return b; if (!plan.changes.some((c) => keep.has(c.id))) return a; const out = [];
  for (const f of plan.flow) if (f.same) out.push(...plan.Y.slice(f.gb[0], f.gb[1] + 1)); else if (keep.has(f.c.id)) out.push(...plan.Y.slice(f.c.gb[0], f.c.gb[1] + 1)); else out.push(...plan.X.slice(f.c.ga[0], f.c.ga[1] + 1));
  return out.join('\n') + (/\n$/.test(b) ? '\n' : '');
}

// ------------------------------------------------------------------------------------------------------------ tables

const formula = (c) => (c && typeof c === 'object' && !Array.isArray(c) ? (c.f ? String(c.f).replace(/^=?/, '=') : null) : typeof c === 'string' && /^=[^=\s]/.test(c) ? c : null);
const valueOf = (c) => (c && typeof c === 'object' && !Array.isArray(c) && ('v' in c || 'f' in c) ? c.v ?? null : c);
const cellText = (c) => { const v = valueOf(c); return v === null || v === undefined ? '' : typeof v === 'string' ? (/^\s|\s$|\s\s|[^\S ]/.test(v) ? squash(v) : v) : typeof v === 'object' ? JSON.stringify(v) : squash(v); };
const cellKey = (c) => { if (typeof c === 'number') return '#' + c; const v = valueOf(c); const n = typeof v === 'number' ? v : null; return (n !== null ? '#' + n : cellText(c)) + (formula(c) ? '\u0001' + formula(c) : ''); };
const showCell = (c, lang) => { const v = valueOf(c); return typeof v === 'number' ? num(v, lang, 4) : typeof v === 'boolean' ? (v ? (lang === 'es' ? 'sí' : 'yes') : 'no') : cellText(c); };

/** A number written by a person: «1.284,50 €», "3,5 %", "1,234.5". null when it is not one. */
export function parseNumber(value) {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  const m = /^([≈~]?\s*[€$£]?\s*[-+−]?\s*[€$£]?\s*)(\d[\d.,\s\u00a0]*)([^\d]{0,8})$/u.exec(squash(value)); if (!m || /[/:]/.test(m[3])) return null;
  let s = m[2].replace(/[\s\u00a0]/g, '').replace(/[.,]$/, ''); const dot = s.lastIndexOf('.'); const comma = s.lastIndexOf(',');
  if (dot >= 0 && comma >= 0) s = dot > comma ? s.replaceAll(',', '') : s.replaceAll('.', '').replace(',', '.');
  else if (/^\d{1,3}([.,]\d{3})+$/.test(s) && !/^0/.test(s)) s = s.replace(/[.,]/g, ''); else s = s.replace(',', '.');
  if (!/^\d+(\.\d+)?$/.test(s)) return null; const n = Number(s); return /[-−]/.test(m[1]) ? -n : n;
}

function planTable(a, b) {
  const cols = (t) => { const width = Math.max(0, ...(t.rows || []).map((r) => r.length)); const names = [...(t.columns || [])]; while (names.length < width) names.push(''); return names; };
  const CA = cols(a); const CB = cols(b); const RA = a.rows || []; const RB = b.rows || []; const nameKey = (c) => fold(squash(both(c)));
  const colB = new Array(CB.length).fill(-1); const usedA = new Set();
  CB.forEach((c, j) => { const k = nameKey(c); if (!k) return; const i = CA.findIndex((x, n) => !usedA.has(n) && nameKey(x) === k); if (i >= 0) { colB[j] = i; usedA.add(i); } });
  const freeB = CB.map((_, j) => j).filter((j) => colB[j] < 0); const freeA = CA.map((_, i) => i).filter((i) => !usedA.has(i));
  if (freeB.length === CB.length && CB.length === CA.length && !CA.some(nameKey)) CB.forEach((_, j) => { colB[j] = j; usedA.add(j); });
  else if (freeA.length && freeB.length) {                                    // a column with another name and the same things
    const share = (i, j) => { const x = new Map(); let filled = 0; for (const r of RA) { const k = cellKey(r[i]); if (k) { x.set(k, (x.get(k) || 0) + 1); filled += 1; } } let hit = 0; let n = 0; for (const r of RB) { const k = cellKey(r[j]); if (!k) continue; n += 1; if (x.get(k) > 0) { x.set(k, x.get(k) - 1); hit += 1; } } return hit / Math.max(1, filled, n); };
    const pairs = freeA.flatMap((i) => freeB.map((j) => [share(i, j), i, j])).filter((p) => p[0] >= (p[1] === p[2] && CA.length === CB.length ? 0.3 : 0.6)).sort((x, y) => y[0] - x[0] || x[1] - y[1]);
    for (const [, i, j] of pairs) if (colB[j] < 0 && !usedA.has(i)) { colB[j] = i; usedA.add(i); }
  }
  const linked = colB.map((i, j) => [i, j]).filter(([i]) => i >= 0);
  const keysA = RA.map((r) => linked.map(([i]) => cellKey(r[i]))); const keysB = RB.map((r) => linked.map(([, j]) => cellKey(r[j])));
  const toA = new Int32Array(RB.length).fill(-1); const toB = new Int32Array(RA.length).fill(-1); const pair = (i, j) => { toB[i] = j; toA[j] = i; };
  const full = new Map(); keysA.forEach((k, i) => { const s = k.join('\u0002'); const l = full.get(s); if (l) l.push(i); else full.set(s, [i]); });
  keysB.forEach((k, j) => { const l = full.get(k.join('\u0002')); if (l && l.length) pair(l.shift(), j); });
  // the column that names each row
  let key = -1; let best = 0.5;
  linked.forEach(([i, j], n) => {
    const x = keysA.map((k) => k[n]).filter(Boolean); const y = keysB.map((k) => k[n]).filter(Boolean); if (!x.length || !y.length || x.length < RA.length * 0.98 || y.length < RB.length * 0.98) return;
    const sx = new Set(x); const sy = new Set(y); if (sx.size < x.length * 0.98 || sy.size < y.length * 0.98) return; let hit = 0; for (const v of sx) if (sy.has(v)) hit += 1;
    const named = /^(id|uid|uuid|codigo|code|sku|ref|referencia|clave|key|isbn|nif|dni|n[.º]?)$/.test(nameKey(CB[j]) || nameKey(CA[i])); const score = hit / Math.min(sx.size, sy.size) + (named ? 0.6 : 0);
    if (score > best + 1e-9) { best = score; key = n; }
  });
  if (key >= 0) { const where = new Map(); keysA.forEach((k, i) => { if (toB[i] < 0) where.set(k[key], i); }); keysB.forEach((k, j) => { if (toA[j] < 0 && where.has(k[key])) { const i = where.get(k[key]); if (toB[i] < 0) pair(i, j); } }); }
  // the rest by how much they share, rare values counting more
  const weights = linked.map((_, n) => { const all = [...keysA, ...keysB].map((k) => k[n]).filter(Boolean); return all.length ? 0.15 + new Set(all).size / all.length : 0; });
  const index = new Map(); keysA.forEach((k, i) => { if (toB[i] < 0) k.forEach((v, n) => { if (!v) return; const s = n + '\u0002' + v; const l = index.get(s); if (l) l.push(i); else index.set(s, [i]); }); });
  const wanted = [];
  keysB.forEach((k, j) => { if (toA[j] >= 0) return; const tally = new Map(); k.forEach((v, n) => { const l = v && index.get(n + '\u0002' + v); if (l && l.length <= 60) for (const i of l) tally.set(i, (tally.get(i) || 0) + weights[n]); });
    const top = k.reduce((s, v, n) => s + (v ? weights[n] : 0), 0) || 1; for (const [i, s] of tally) { const other = keysA[i].reduce((q, v, n) => q + (v ? weights[n] : 0), 0) || 1; const like = s / Math.max(top, other); if (like >= (key >= 0 ? 0.6 : 0.34)) wanted.push([like, -Math.abs(i - j), i, j]); } });
  wanted.sort((x, y) => y[0] - x[0] || y[1] - x[1]); for (const [, , i, j] of wanted) if (toB[i] < 0 && toA[j] < 0) pair(i, j);
  if (key < 0) { for (let j = 0; j < RB.length; j += 1) if (toA[j] < 0) { const i = j === 0 ? 0 : toA[j - 1] + 1; const after = j + 1 < RB.length ? toA[j + 1] : RA.length; if (i < RA.length && toB[i] < 0 && (j === 0 || toA[j - 1] >= 0) && after === i + 1) pair(i, j); } }
  const matched = []; for (let j = 0; j < RB.length; j += 1) if (toA[j] >= 0) matched.push(j);
  const still = new Set(rising(matched.map((j) => toA[j])).map((k) => matched[k])); const jumped = matched.filter((j) => !still.has(j));
  const colsMatched = colB.map((i, j) => j).filter((j) => colB[j] >= 0); const firm = new Set(rising(colsMatched.map((j) => colB[j])).map((k) => colsMatched[k])); const colsMoved = colsMatched.filter((j) => !firm.has(j));
  return { CA, CB, RA, RB, colB, toA, toB, jumped, colsMoved, keyCol: key >= 0 ? linked[key] : null, linked, keysA, keysB };
}

function compareTable(a, b) {
  const plan = planTable(a, b); const { CA, CB, colB, toA, toB, jumped, colsMoved, keyCol } = plan; const changes = []; const cutA = a.total > (a.rows || []).length; const cutB = b.total > (b.rows || []).length;
  if (cutA || cutB) {                                                               // only the first rows came: what is beyond them is neither new nor gone
    const lastA = toB.reduce((n, j, i) => (j >= 0 ? i : n), -1); const lastB = toA.reduce((n, i, j) => (i >= 0 ? j : n), -1); if (cutB) plan.RA = plan.RA.slice(0, lastA + 1); if (cutA) plan.RB = plan.RB.slice(0, lastB + 1);
  }
  const { RA, RB } = plan;
  const colName = (c, k) => each((l) => squash(both(c, l)) || (l === 'es' ? `columna ${k + 1}` : `column ${k + 1}`));
  const wordy = (rows, width) => { for (let k = 0; k < width; k += 1) { const seen = rows.slice(0, 200).map((r) => cellText(r[k])).filter(Boolean); if (seen.length && seen.filter((v) => parseNumber(v) === null).length > seen.length * 0.7) return k; } return -1; };
  const called = (k) => fold(squash(both(CB[k]))); const said = keyCol && /^(id|uid|uuid|key|clave)$/.test(called(keyCol[1])) ? plan.linked.find(([, j]) => /^(name|nombre|title|titulo|label|etiqueta)$/.test(called(j))) : null; const named = said || keyCol;      // followed by its id, called by its name
  const nameA = named ? named[0] : wordy(RA, CA.length); const nameB = named ? named[1] : wordy(RB, CB.length);
  const rowName = (r, k, n) => { const v = k >= 0 ? r[k] : null; const t = v === null || v === undefined ? '' : cut(cellText(v), 40); return each((l) => (t && !(keyCol && /^#?\d+$/.test(t) && t.length < 7) ? (typeof valueOf(v) === 'number' ? showCell(v, l) : t) : l === 'es' ? `fila ${n + 1}` : `row ${n + 1}`)); };
  const recordA = (r) => Object.fromEntries(CA.map((c, k) => [both(c) || String(k + 1), valueOf(r[k]) ?? null])); const recordB = (r) => Object.fromEntries(CB.map((c, k) => [both(c) || String(k + 1), valueOf(r[k]) ?? null]));
  const usedA = new Set(colB.filter((i) => i >= 0));
  CA.forEach((c, i) => { if (!usedA.has(i)) changes.push({ op: 'remove', how: 'column', path: `columns/${i + 1}`, label: colName(c, i), before: both(c) || String(i + 1), after: null, col: [i, -1] }); });
  CB.forEach((c, j) => {
    const i = colB[j];
    if (i < 0) changes.push({ op: 'add', how: 'column', path: `columns/${j + 1}`, label: colName(c, j), before: null, after: both(c) || String(j + 1), col: [-1, j] });
    else if (squash(both(CA[i])) !== squash(both(c))) changes.push({ op: 'change', how: 'column', path: `columns/${j + 1}`, label: colName(c, j), before: both(CA[i]), after: both(c), col: [i, j] });
    if (i >= 0 && colsMoved.includes(j)) changes.push({ op: 'move', how: 'column', path: `columns/${j + 1}`, label: colName(c, j), before: i + 1, after: j + 1, col: [i, j] });
  });
  // sorted again, rather than row by row
  let sorted = null;
  if (jumped.length > Math.max(2, RB.length * 0.12)) {
    for (const [i, j] of plan.linked) for (const dir of [1, -1]) {
      if (sorted) break; const rank = (r, k) => { const n = parseNumber(valueOf(r[k])); return n !== null ? n : fold(cellText(r[k])); };
      const ok = (rows, k) => { let bad = 0; const seen = new Set(); for (let n = 1; n < rows.length; n += 1) { const [x, y] = [rank(rows[n - 1], k), rank(rows[n], k)]; seen.add(x); if (typeof x === typeof y && (x > y ? 1 : x < y ? -1 : 0) * dir > 0) bad += 1; else if (typeof x !== typeof y) bad += 1; } return seen.size > 1 && bad <= rows.length * 0.02; };
      if (ok(RB, j) && !ok(RA, i)) sorted = { col: [i, j], dir };
    }
  }
  if (sorted) { const c = CB[sorted.col[1]]; changes.push({ op: 'move', how: 'sorted', path: 'rows', label: each((l) => (l === 'es' ? 'Orden de las filas' : 'Row order')), before: null, after: each((l) => (l === 'es' ? `por ${both(c, l)}${sorted.dir < 0 ? ', de mayor a menor' : ''}` : `by ${both(c, l)}${sorted.dir < 0 ? ', descending' : ''}`)), col: sorted.col, rows: jumped.length }); }
  const goneAt = new Map(); RA.forEach((r, i) => { if (toB[i] < 0) { let k = i - 1; while (k >= 0 && toB[k] < 0) k -= 1; const at = k < 0 ? -1 : toB[k]; const l = goneAt.get(at); if (l) l.push(i); else goneAt.set(at, [i]); } });
  const drop = (at) => { for (const i of goneAt.get(at) || []) changes.push({ op: 'remove', how: 'row', path: `rows/${i + 1}`, label: rowName(RA[i], nameA, i), before: recordA(RA[i]), after: null, row: [i, -1] }); };
  const cellChanges = []; const jumps = new Set(sorted ? [] : jumped); drop(-1);
  RB.forEach((r, j) => {
    const i = toA[j];
    if (i < 0) changes.push({ op: 'add', how: 'row', path: `rows/${j + 1}`, label: rowName(r, nameB, j), before: null, after: recordB(r), row: [-1, j] });
    else {
      if (jumps.has(j)) changes.push({ op: 'move', how: 'row', path: `rows/${j + 1}`, label: rowName(r, nameB, j), before: i + 1, after: j + 1, row: [i, j] });
      let who = null;
      for (let n = 0; n < plan.linked.length; n += 1) {
        if (plan.keysA[i][n] === plan.keysB[j][n]) continue; const [ci, cj] = plan.linked[n]; const x = RA[i][ci]; const y = r[cj]; who ??= rowName(r, nameB, j); const nx = parseNumber(valueOf(x)); const ny = parseNumber(valueOf(y)); if (!formula(x) && !formula(y) && typeof valueOf(x) !== typeof valueOf(y) && nx !== null && nx === ny) continue;
        const fx = formula(x); const fy = formula(y); const column = colName(CB[cj], cj);
        const c = { op: 'change', how: fx !== fy ? 'formula' : fy ? 'recalculated' : 'cell', path: `rows/${j + 1}/${both(CB[cj]) || cj + 1}`, label: each((l) => `${who[l]}, ${column[l]}`), before: valueOf(x) ?? null, after: valueOf(y) ?? null, ...(fx || fy ? { formula: [fx, fy] } : {}), row: [i, j], col: [ci, cj] };
        if (nx !== null && ny !== null) { c.delta = Math.round((ny - nx) * 1e6) / 1e6; } else if (typeof c.before === 'string' && typeof c.after === 'string') c.parts = pieces(c.before, c.after);
        changes.push(c); cellChanges.push(c);
      }
    }
    drop(j);
  });
  // in one line
  const out = []; const add = (weight, es, en) => out.push({ weight, es, en }); const of = (op, how) => changes.filter((c) => c.op === op && c.how === how); const q = (c, l) => (l === 'es' ? `«${both(c.label, l)}»` : `“${both(c.label, l)}”`);
  if (sorted) { const c = CB[sorted.col[1]]; add(6.2, `ordenada por ${both(c)}`, `sorted by ${both(c, 'en')}`); }
  const values = cellChanges.filter((c) => c.how !== 'recalculated'); const redone = cellChanges.length - values.length; const shown = (c, side, l) => showCell(side, l) || (l === 'es' ? 'vacío' : 'empty');
  if (values.length === 1) { const c = values[0]; add(8, `${both(c.label, 'es')}: ${c.how === 'formula' ? c.formula.map((f, k) => f || shown(c, [c.before, c.after][k], 'es')).join(' → ') : `${cut(shown(c, c.before, 'es'), 30)} → ${cut(shown(c, c.after, 'es'), 30)}`}`, `${both(c.label, 'en')}: ${c.how === 'formula' ? c.formula.map((f, k) => f || shown(c, [c.before, c.after][k], 'en')).join(' → ') : `${cut(shown(c, c.before, 'en'), 30)} → ${cut(shown(c, c.after, 'en'), 30)}`}`); }
  else if (values.length) { const cs = new Set(values.map((c) => c.col[1])); const rs = new Set(values.map((c) => c.row[1])); const f = values.filter((c) => c.how === 'formula').length;
    if (cs.size === 1) { const name = colName(CB[values[0].col[1]], values[0].col[1]); add(8, f === values.length ? `la fórmula de ${name.es} cambia en ${f} filas` : `${name.es} cambia en ${rs.size} filas`, f === values.length ? `the formula of ${name.en} changes in ${f} rows` : `${name.en} changes in ${rs.size} rows`); }
    else if (rs.size === 1) add(8, `${values.length} datos cambiados en ${rowName(RB[values[0].row[1]], nameB, values[0].row[1]).es}`, `${values.length} values changed in ${rowName(RB[values[0].row[1]], nameB, values[0].row[1]).en}`);
    else add(8, `${num(values.length, 'es')} celdas cambiadas${f ? `, ${f === 1 ? 'una' : f} con otra fórmula` : ''}`, `${num(values.length, 'en')} cells changed${f ? `, ${f === 1 ? 'one' : f} with another formula` : ''}`); }
  if (redone) add(3, redone === 1 ? 'un resultado recalculado' : `${redone} resultados recalculados`, redone === 1 ? 'one result worked out again' : `${redone} results worked out again`);
  const rowsNew = of('add', 'row'); const rowsGone = of('remove', 'row'); const rowsMoved = of('move', 'row');
  if (rowsNew.length === 1) add(7, `fila nueva, ${q(rowsNew[0], 'es')}`, `new row, ${q(rowsNew[0], 'en')}`); else if (rowsNew.length) add(7, `${num(rowsNew.length, 'es')} filas nuevas`, `${num(rowsNew.length, 'en')} new rows`);
  if (rowsGone.length === 1) add(6.9, `fuera ${q(rowsGone[0], 'es')}`, `${q(rowsGone[0], 'en')} is out`); else if (rowsGone.length) add(6.9, `fuera ${num(rowsGone.length, 'es')} filas`, `${num(rowsGone.length, 'en')} rows are out`);
  if (rowsMoved.length) add(4, rowsMoved.length === 1 ? `${q(rowsMoved[0], 'es')} cambia de sitio` : `${rowsMoved.length} filas cambian de sitio`, rowsMoved.length === 1 ? `${q(rowsMoved[0], 'en')} moves` : `${rowsMoved.length} rows move`);
  const names = (l, lang) => listed(l.map((c) => both(c.label, lang)), lang);
  const cn = of('add', 'column'); const cg = of('remove', 'column'); const cr = of('change', 'column'); const cm = of('move', 'column');
  if (cn.length) add(7.5, cn.length <= 3 ? `columna${cn.length > 1 ? 's' : ''} nueva${cn.length > 1 ? 's' : ''}: ${names(cn, 'es')}` : `${cn.length} columnas nuevas`, cn.length <= 3 ? `new column${cn.length > 1 ? 's' : ''}: ${names(cn, 'en')}` : `${cn.length} new columns`);
  if (cg.length) add(7.4, cg.length <= 3 ? `fuera la${cg.length > 1 ? 's' : ''} columna${cg.length > 1 ? 's' : ''} ${names(cg, 'es')}` : `fuera ${cg.length} columnas`, cg.length <= 3 ? `column${cg.length > 1 ? 's' : ''} ${names(cg, 'en')} out` : `${cg.length} columns out`);
  for (const c of cr.slice(0, 1)) add(5, `«${c.before}» se llama ahora «${c.after}»`, `“${c.before}” is now called “${c.after}”`);
  if (cm.length) add(2, cm.length === 1 ? `la columna ${both(cm[0].label)} cambia de sitio` : `${cm.length} columnas cambian de sitio`, cm.length === 1 ? `the column ${both(cm[0].label, 'en')} moves` : `${cm.length} columns move`);
  // what a column adds up to
  let top = null; const through = rowsNew.length + rowsGone.length > 0; const touched = new Set(cellChanges.map((c) => c.col[1]));
  for (const [i, j] of plan.linked) {
    if (!through && !touched.has(j)) continue;
    if (/^(id|n[º.]?|año|ano|year|mes|month|dia|day|fecha|date|codigo|code|cp|telefono|phone|edad|age|orden|order|puesto|posicion|rank)$|%|porcentaje|percent|media|average|ratio/.test(fold(both(CB[j])))) continue;
    const sum = (rows, k) => { let s = 0; let n = 0; let filled = 0; for (const r of rows) { const t = cellText(r[k]); if (!t) continue; filled += 1; if (t.endsWith('%')) return null; const v = parseNumber(valueOf(r[k])); if (v !== null) { s += v; n += 1; } } return filled > 1 && n >= filled * 0.9 ? s : null; };
    const x = sum(RA, i); const y = x === null ? null : sum(RB, j); if (y === null) continue; const d = Math.round((y - x) * 1e6) / 1e6; if (d && changes.length > 1 && (!top || Math.abs(d / (Math.abs(x) + 1)) > Math.abs(top.d / (Math.abs(top.x) + 1)))) top = { d, x, name: colName(CB[j], j) };
  }
  if (top && !cutA && !cutB) add(4.5, `${top.name.es} suma ${num(Math.abs(top.d), 'es')} ${top.d > 0 ? 'más' : 'menos'}`, `${top.name.en} adds up to ${num(Math.abs(top.d), 'en')} ${top.d > 0 ? 'more' : 'less'}`);
  return { changes, clauses: out, plan, partial: cutA || cutB, measures: { rows: [a.total ?? RA.length, b.total ?? RB.length], columns: [CA.length, CB.length] } };
}

function mergeTable(a, b, plan, changes, keep) {
  const { CA, CB, RA, RB, colB, toA, toB } = plan; const find = (test) => changes.find(test); const yes = (c) => Boolean(c) && keep.has(c.id);
  if (changes.every((c) => keep.has(c.id))) return b; if (!changes.some((c) => keep.has(c.id))) return a;
  // columns: B's order, with the ones that stay from A behind their neighbour
  const order = (mine, theirs, inB, moved, lost, fresh) => {
    const out = []; const anyMove = moved.length && moved.every(yes);
    const base = anyMove || !moved.length ? theirs : null;
    if (base) { base.forEach((i, j) => { if (i >= 0) out.push([i, j]); else if (yes(fresh(j))) out.push([-1, j]); }); mine.forEach((j, i) => { if (j < 0 && !yes(lost(i))) { let k = i - 1; let at = -1; for (; k >= 0; k -= 1) { at = out.findIndex((e) => e[0] === k); if (at >= 0) break; } out.splice(at + 1, 0, [i, -1]); } }); }
    else { mine.forEach((j, i) => { if (j >= 0) out.push([i, j]); else if (!yes(lost(i))) out.push([i, -1]); }); theirs.forEach((i, j) => { if (i < 0 && yes(fresh(j))) { let at = -1; for (let k = j - 1; k >= 0; k -= 1) { at = out.findIndex((e) => e[1] === k); if (at >= 0) break; } out.splice(at + 1, 0, [-1, j]); } });
      for (const c of moved) if (yes(c)) { const pos = inB(c); const at = out.findIndex((e) => e[1] === pos); if (at < 0) continue; const [e] = out.splice(at, 1); let to = -1; for (let k = pos - 1; k >= 0; k -= 1) { to = out.findIndex((x) => x[1] === k); if (to >= 0) break; } out.splice(to + 1, 0, e); } }
    return out;
  };
  const colA = CA.map((_, i) => colB.indexOf(i));
  const cols = order(colA, colB, (c) => c.col[1], changes.filter((c) => c.op === 'move' && c.how === 'column'), (i) => find((c) => c.op === 'remove' && c.how === 'column' && c.col[0] === i), (j) => find((c) => c.op === 'add' && c.how === 'column' && c.col[1] === j));
  const byRow = new Map(); const byCell = new Map(); for (const c of changes) { if (c.how === 'row') byRow.set(c.op + c.row[0] + ',' + c.row[1], c); else if (c.op === 'change' && c.row) byCell.set(c.row[1] + ',' + c.col[1], c); }
  const rowsMoved = changes.filter((c) => c.op === 'move' && c.how === 'row'); const resort = changes.filter((c) => c.how === 'sorted');
  const rows = order([...toB], [...toA], (c) => c.row[1], resort.length ? resort.map((c) => ({ ...c, row: [-1, -1] })) : rowsMoved, (i) => byRow.get('remove' + i + ',-1'), (j) => byRow.get('add-1,' + j));
  const renamed = new Map(changes.filter((c) => c.op === 'change' && c.how === 'column').map((c) => [c.col[1], c]));
  return { ...b, columns: cols.map(([i, j]) => (j < 0 ? CA[i] : i < 0 ? CB[j] : renamed.has(j) && !yes(renamed.get(j)) ? CA[i] : CB[j])),
    rows: rows.map(([i, j]) => cols.map(([ci, cj]) => { if (i < 0) return cj >= 0 ? RB[j][cj] ?? null : null; if (j < 0 || cj < 0) return ci >= 0 ? RA[i][ci] ?? null : null; if (ci < 0) return RB[j][cj] ?? null; const c = byCell.get(j + ',' + cj); return c && !yes(c) ? RA[i][ci] ?? null : RB[j][cj] ?? null; })) };
}

// ------------------------------------------------------------------------------------------------------------ fields: objects, facts, cards

const MINOR = /^(updated|updated_at|modified|modified_at|updatedat|modifiedat|revision|rev|version|etag|seen|last_seen|hash|sha256|mtime|ts|timestamp|saved_at)$/;
/** The names people give to the fields apps use most: key → [es, en]. */
export const FIELD_NAMES = Object.fromEntries(`name|Nombre|Name;nombre|Nombre|Name;title|Título|Title;titulo|Título|Title;summary|Resumen|Summary;resumen|Resumen|Summary;description|Descripción|Description;descripcion|Descripción|Description;notes|Notas|Notes;notas|Notas|Notes;text|Texto|Text;content|Contenido|Content
age|Edad|Age;edad|Edad|Age;role|Papel|Role;sex|Sexo|Sex;appearance|Aspecto|Appearance;look|Aspecto|Look;clothes|Ropa|Clothes;ropa|Ropa|Clothes;voice|Voz|Voice;personality|Carácter|Personality;temper|Carácter|Temper;speech|Forma de hablar|Speech;quotes|Frases|Quotes;eyes|Ojos|Eyes;hair|Pelo|Hair;scar|Cicatriz|Scar;portrait|Retrato|Portrait;traits|Rasgos|Traits;values|Valores|Values
address|Dirección|Address;direccion|Dirección|Address;city|Ciudad|City;ciudad|Ciudad|City;country|País|Country;pais|País|Country;phone|Teléfono|Phone;telefono|Teléfono|Phone;email|Correo|Email;correo|Correo|Email;company|Empresa|Company;url|Enlace|Link;website|Web|Website
date|Fecha|Date;fecha|Fecha|Date;due|Vence|Due;deadline|Plazo|Deadline;start|Empieza|Starts;end|Acaba|Ends;status|Estado|Status;state|Estado|State;estado|Estado|Status;priority|Prioridad|Priority;tags|Etiquetas|Tags;etiquetas|Etiquetas|Tags;category|Categoría|Category;categoria|Categoría|Category;type|Tipo|Type;kind|Clase|Kind
amount|Importe|Amount;importe|Importe|Amount;price|Precio|Price;precio|Precio|Price;total|Total|Total;quantity|Cantidad|Quantity;cantidad|Cantidad|Quantity;currency|Moneda|Currency;width|Ancho|Width;height|Alto|Height;depth|Fondo|Depth;size|Tamaño|Size;weight|Peso|Weight;peso|Peso|Weight;colour|Color|Colour;color|Color|Colour;material|Material|Material;language|Idioma|Language;author|Autor|Author
items|Elementos|Items;steps|Pasos|Steps;ingredients|Ingredientes|Ingredients;slides|Diapositivas|Slides;chapters|Capítulos|Chapters;rows|Filas|Rows;columns|Columnas|Columns;codigo|Código|Code;code|Código|Code;numero|Número|Number;number|Número|Number;pagina|Página|Page;updated_at|Modificado|Updated;updated|Modificado|Updated;created_at|Creado|Created;created|Creado|Created;revision|Revisión|Revision;version|Versión|Version`
  .split(/[;\n]/).map((row) => { const [key, es, en] = row.split('|'); return [key, { es, en }]; }));
let given = {};
const human = (key) => {
  const own = given[key] ?? FIELD_NAMES[String(key).toLowerCase()]; if (own) return typeof own === 'string' ? own : { es: own.es ?? own.en, en: own.en ?? own.es };
  const s = String(key).replace(/([\p{Ll}\p{N}])(\p{Lu})/gu, '$1 $2').replace(/[_-]+/g, ' ').trim(); return s ? s[0].toUpperCase() + s.slice(1).toLowerCase() : s;
};
const QUOTED = /^«.*»$/;
/** The name of a place in an object: «Edad», «Dirección (ciudad)», «Ana (edad)». */
const placed = (label) => each((l) => {
  const names = label.map((p) => both(p, l)); let k = names.length - 1; while (k > 0 && !QUOTED.test(names[k])) k -= 1;
  const item = QUOTED.test(names[k]); const lead = item ? names[k].slice(1, -1) : names[0]; const rest = (item && k === names.length - 1 ? names.slice(Math.max(0, k - 1), k) : names.slice(k + 1)).filter((n) => !/^\d+$/.test(n) || names.length < 3);
  const s = lead + (rest.length ? ` (${rest.map((x) => (/^\p{Lu}\p{Ll}/u.test(x) ? x[0].toLowerCase() + x.slice(1) : x)).join(', ')})` : ''); return s ? s[0].toUpperCase() + s.slice(1) : s;
});
const isObject = (v) => Boolean(v) && typeof v === 'object' && !Array.isArray(v);
const nameOf = (v) => { if (!isObject(v)) return ''; for (const k of ['name', 'nombre', 'title', 'titulo', 'título', 'label', 'id']) if (v[k] !== undefined && v[k] !== null && typeof v[k] !== 'object') return cut(v[k], 40); return ''; };
const idOf = (v) => { if (!isObject(v)) return null; for (const k of ['id', 'uri', 'key', 'uuid', 'name', 'nombre', 'title', 'titulo']) if (v[k] !== undefined && v[k] !== null && typeof v[k] !== 'object') return k + ':' + v[k]; return null; };
const stable = (v) => (Array.isArray(v) ? '[' + v.map(stable).join(',') + ']' : isObject(v) ? '{' + Object.keys(v).sort().map((k) => JSON.stringify(k) + ':' + stable(v[k])).join(',') + '}' : JSON.stringify(v ?? null));
export const showValue = (v, lang = 'es') => (v === null || v === undefined || v === '' ? (lang === 'es' ? 'vacío' : 'empty') : typeof v === 'number' ? num(v, lang, 4) : typeof v === 'boolean' ? (v ? (lang === 'es' ? 'sí' : 'yes') : 'no') : Array.isArray(v) ? (v.every((x) => !isObject(x) && !Array.isArray(x)) ? cut(v.map((x) => showValue(x, lang)).join(', '), 80) : lang === 'es' ? `${v.length} elementos` : `${v.length} items`)
  : isObject(v) ? (('es' in v || 'en' in v) && typeof (v[lang] ?? v.es ?? v.en) !== 'object' ? both(v, lang) : nameOf(v) || (lang === 'es' ? `${Object.keys(v).length} campos` : `${Object.keys(v).length} fields`)) : String(v));

function fieldChanges(a, b, path = [], label = [], out = []) {
  const push = (op, x, y, more = {}) => { const c = { op, how: 'field', path: path.join('/'), keys: [...path], label: label.length ? placed(label) : say('Contenido', 'Content'), before: x ?? null, after: y ?? null, ...more };
    if (path.length && MINOR.test(String(path[path.length - 1]).toLowerCase())) c.minor = true;
    if (op === 'change') { const nx = parseNumber(x); const ny = parseNumber(y); if (nx !== null && ny !== null) c.delta = Math.round((ny - nx) * 1e6) / 1e6; else if (typeof x === 'string' && typeof y === 'string') c.parts = pieces(x, y); } out.push(c); };
  if (stable(a) === stable(b)) return out;
  const step = (k, name) => [[...path, k], [...label, name ?? human(k)]];
  if (isObject(a) && isObject(b)) {
    if (('es' in a || 'en' in a) && ('es' in b || 'en' in b) && Object.keys({ ...a, ...b }).every((k) => k === 'es' || k === 'en')) { push('change', a, b, { parts: pieces(both(a), both(b)) }); return out; }
    for (const k of [...new Set([...Object.keys(a), ...Object.keys(b)])]) { const [p, l] = step(k); if (!(k in a)) fieldOne('add', undefined, b[k], p, l, out); else if (!(k in b)) fieldOne('remove', a[k], undefined, p, l, out); else fieldChanges(a[k], b[k], p, l, out); }
    return out;
  }
  if (Array.isArray(a) && Array.isArray(b)) {
    const ids = [a, b].map((l) => l.map(idOf)); const named = ids.every((l) => l.every(Boolean) && new Set(l).size === l.length) && a.length + b.length > 0;
    const calls = (v, i) => (nameOf(v) ? `«${nameOf(v)}»` : isObject(v) || Array.isArray(v) || v === null || v === '' ? String(i + 1) : `«${cut(v, 40)}»`);
    if (named) {
      const at = new Map(ids[0].map((k, i) => [k, i])); const order = []; b.forEach((v, j) => { const i = at.get(ids[1][j]); if (i === undefined) { const [p, l] = step(j, calls(v, j)); fieldOne('add', undefined, v, p, l, out, ids[1][j]); } else { order.push([i, j]); const n = out.length; const [p, l] = step(j, calls(v, j)); fieldChanges(a[i], v, p, l, out); for (const c of out.slice(n)) (c.items ||= []).unshift([path.length, i, j]); } });
      a.forEach((v, i) => { if (!ids[1].includes(ids[0][i])) { const [p, l] = step(i, calls(v, i)); fieldOne('remove', v, undefined, p, l, out, ids[0][i]); } });
      const still = new Set(rising(order.map((o) => o[0]))); order.forEach(([i, j], n) => { if (!still.has(n)) { const [p, l] = step(j, calls(b[j], j)); out.push({ op: 'move', how: 'item', path: p.join('/'), keys: p, label: placed(l), before: i + 1, after: j + 1 }); } });
      return out;
    }
    const pairs = common(a.map(stable), b.map(stable)); let [i, j] = [0, 0];
    for (const [x, y] of [...pairs, [a.length, b.length]]) {
      const n = Math.min(x - i, y - j); for (let k = 0; k < n; k += 1) { const [p, l] = step(j + k, calls(b[j + k], j + k)); const m = out.length; fieldChanges(a[i + k], b[j + k], p, l, out); for (const c of out.slice(m)) (c.items ||= []).unshift([path.length, i + k, j + k]); }
      for (let k = i + n; k < x; k += 1) { const [p, l] = step(k, calls(a[k], k)); fieldOne('remove', a[k], undefined, p, l, out); } for (let k = j + n; k < y; k += 1) { const [p, l] = step(k, calls(b[k], k)); fieldOne('add', undefined, b[k], p, l, out); }
      i = x + 1; j = y + 1;
    }
    return out;
  }
  push(a === undefined || a === null || a === '' ? 'add' : b === undefined || b === null || b === '' ? 'remove' : 'change', a, b); if (out[out.length - 1].op !== 'change') out[out.length - 1].kept = true;
  return out;
}
function fieldOne(op, a, b, path, label, out, item = null) {
  const c = { op, how: item ? 'item' : 'field', path: path.join('/'), keys: path, label: placed(label), before: a ?? null, after: b ?? null };
  if (MINOR.test(String(path[path.length - 1]).toLowerCase())) c.minor = true; out.push(c);
}
function fieldClauses(changes, noun = null) {
  const out = []; const add = (weight, es, en) => out.push({ weight, es, en }); const list = changes.filter((c) => !c.minor); const use = list.length ? list : changes;
  const of = (op) => use.filter((c) => c.op === op); const edits = of('change'); const fresh = of('add'); const gone = of('remove'); const moved = of('move');
  const names = (l, lang) => (l.length <= 3 ? listed(l.map((c) => both(c.label, lang)), lang) : lang === 'es' ? `${l.slice(0, 2).map((c) => both(c.label, lang)).join(', ')} y ${l.length - 2} más` : `${l.slice(0, 2).map((c) => both(c.label, lang)).join(', ')} and ${l.length - 2} more`);
  if (edits.length && edits.length <= 2) edits.forEach((c, k) => { const long = String(both(c.before)).length > 34 || String(both(c.after)).length > 34; const line = (l) => (long && c.parts ? null : `${both(c.label, l)}: ${cut(showValue(c.before, l), 34)} → ${cut(showValue(c.after, l), 34)}`); add(8 - k / 10, line('es') || `${both(c.label, 'es')} cambia`, line('en') || `${both(c.label, 'en')} changes`); });
  else if (edits.length) add(8, `${edits.length} ${noun ? noun[0] : 'campos'} cambiados: ${names(edits, 'es')}`, `${edits.length} ${noun ? noun[1] : 'fields'} changed: ${names(edits, 'en')}`);
  if (fresh.length) { const one = fresh.length === 1 && !isObject(fresh[0].after) && !Array.isArray(fresh[0].after); add(7, one ? `${both(fresh[0].label)}: ${cut(showValue(fresh[0].after, 'es'), 34)}, nuevo` : `nuevo: ${names(fresh, 'es')}`, one ? `${both(fresh[0].label, 'en')}: ${cut(showValue(fresh[0].after, 'en'), 34)}, new` : `new: ${names(fresh, 'en')}`); }
  if (gone.length) add(6, `fuera ${names(gone, 'es')}`, `${names(gone, 'en')} out`);
  if (moved.length) add(4, moved.length === 1 ? `${both(moved[0].label)} cambia de sitio` : `${moved.length} cambian de sitio`, moved.length === 1 ? `${both(moved[0].label, 'en')} moves` : `${moved.length} change places`);
  return out;
}
function compareFields(a, b) { const changes = fieldChanges(a, b); return { changes, clauses: fieldClauses(changes), plan: {}, measures: {} }; }
function mergeFields(a, b, changes, keep) {
  if (changes.every((c) => keep.has(c.id))) return b; if (!changes.some((c) => keep.has(c.id))) return a;
  const undo = new Map(changes.filter((c) => !keep.has(c.id)).map((c) => [c.op + ' ' + c.path, c])); const list = new Map();
  for (const c of undo.values()) if ((c.op === 'remove' || c.op === 'move') && c.keys.length) { const k = c.keys.slice(0, -1).join('/'); const l = list.get(k); if (l) l.push(c); else list.set(k, [c]); }
  const walk = (y, path) => {
    const here = path.join('/'); const c = undo.get('change ' + here); if (c) return c.before;
    if (undo.has('add ' + here) && undo.get('add ' + here).kept) return undo.get('add ' + here).before; if (undo.has('remove ' + here) && undo.get('remove ' + here).kept) return undo.get('remove ' + here).before;
    if (Array.isArray(y)) {
      let out = y.map((v, j) => [v, j]).filter(([, j]) => !(undo.has('add ' + [...path, j].join('/')) && !undo.get('add ' + [...path, j].join('/')).kept)).map(([v, j]) => walk(v, [...path, j]));
      for (const m of (list.get(here) || []).filter((x) => x.op === 'move')) { const at = out.findIndex((v) => stable(v) === stable(walk(y[m.after - 1], [...path, m.after - 1]))); if (at >= 0) { const [v] = out.splice(at, 1); out.splice(Math.min(m.before - 1, out.length), 0, v); } }
      for (const r of (list.get(here) || []).filter((x) => x.op === 'remove' && !x.kept)) out.splice(Math.min(Number(r.keys[r.keys.length - 1]), out.length), 0, r.before);
      return out;
    }
    if (isObject(y)) { const out = {}; for (const k of Object.keys(y)) { const p = [...path, k].join('/'); if (undo.has('add ' + p) && !undo.get('add ' + p).kept) continue; out[k] = walk(y[k], [...path, k]); } for (const r of (list.get(here) || [])) if (r.op === 'remove' && !r.kept) out[r.keys[r.keys.length - 1]] = r.before; return out; }
    return y;
  };
  return walk(b, []);
}

// ------------------------------------------------------------------------------------------------------------ pictures

/** `{width, height, data}` (RGBA bytes) made `width` × `height` by averaging. */
export function shrink(pic, width, height) {
  if (pic.width === width && pic.height === height) return pic; const out = new Uint8ClampedArray(width * height * 4); const { data } = pic; const fx = pic.width / width; const fy = pic.height / height;
  for (let y = 0; y < height; y += 1) for (let x = 0; x < width; x += 1) {
    const x0 = Math.floor(x * fx); const x1 = Math.max(x0 + 1, Math.min(pic.width, Math.floor((x + 1) * fx))); const y0 = Math.floor(y * fy); const y1 = Math.max(y0 + 1, Math.min(pic.height, Math.floor((y + 1) * fy))); let r = 0; let g = 0; let b = 0; let al = 0; let n = 0;
    for (let v = y0; v < y1; v += 1) for (let u = x0; u < x1; u += 1) { const k = (v * pic.width + u) * 4; r += data[k]; g += data[k + 1]; b += data[k + 2]; al += data[k + 3]; n += 1; }
    const k = (y * width + x) * 4; out[k] = r / n; out[k + 1] = g / n; out[k + 2] = b / n; out[k + 3] = al / n;
  }
  return { width, height, data: out };
}
const WHERE = { es: [['arriba a la izquierda', 'arriba', 'arriba a la derecha'], ['a la izquierda', 'en el centro', 'a la derecha'], ['abajo a la izquierda', 'abajo', 'abajo a la derecha']],
  en: [['top left', 'at the top', 'top right'], ['on the left', 'in the centre', 'on the right'], ['bottom left', 'at the bottom', 'bottom right']] };
const third = (v) => (v < 0.36 ? 0 : v > 0.64 ? 2 : 1);

/** Two pictures ({width, height, data, full?: [w, h]}): how much changes, where, and how strongly each point does (`map`, 0-255 on `size`).
 *  The grain of a photo, what saving again does to it and a point of drift are not changes. */
export function comparePixels(a, b, { side = 512 } = {}) {
  const fullA = a.full || [a.width, a.height]; const fullB = b.full || [b.width, b.height]; const ra = fullA[0] / fullA[1]; const rb = fullB[0] / fullB[1]; const shape = Math.abs(ra / rb - 1) > 0.012;
  const k = Math.min(1, side / Math.max(a.width, a.height, b.width, b.height)); const W = Math.max(8, Math.round(Math.max(shape ? Math.max(a.width, b.width) : b.width) * k)); const H = Math.max(8, Math.round((shape ? Math.max(a.height, b.height) : b.height) * k));
  const fit = (p) => {                                        // the whole picture on the common canvas, at the same scale when the shapes differ
    const out = new Float32Array(W * H * 3); const mask = new Uint8Array(W * H); const w = shape ? Math.min(W, Math.round(p.width * k)) : W; const h = shape ? Math.min(H, Math.round(p.height * k)) : H; const s = shrink(p, Math.max(1, w), Math.max(1, h));
    for (let y = 0; y < s.height; y += 1) for (let x = 0; x < s.width; x += 1) { const i = (y * s.width + x) * 4; const o = y * W + x; const al = s.data[i + 3] / 255; const R = s.data[i] * al + 128 * (1 - al); const G = s.data[i + 1] * al + 128 * (1 - al); const B = s.data[i + 2] * al + 128 * (1 - al); mask[o] = 1; out[o * 3] = 0.299 * R + 0.587 * G + 0.114 * B; out[o * 3 + 1] = (B - out[o * 3]) * 0.56; out[o * 3 + 2] = (R - out[o * 3]) * 0.71; }
    return { v: out, mask };
  };
  const A = fit(a); const B = fit(b); const n = W * H;
  // light and colour of the whole picture, apart from what changes inside it: medians of the differences
  const base = [0, 0, 0]; for (let c = 0; c < 3; c += 1) { const h = new Uint32Array(1024); let t = 0; for (let i = 0; i < n; i += 1) if (A.mask[i] && B.mask[i]) { h[Math.max(0, Math.min(1023, Math.round(B.v[i * 3 + c] - A.v[i * 3 + c] + 512)))] += 1; t += 1; } let s = 0; for (let i = 0; i < 1024; i += 1) { s += h[i]; if (s * 2 >= t) { base[c] = i - 512; break; } } }
  const tone = Math.abs(base[0]) >= 4 || Math.abs(base[1]) >= 4 || Math.abs(base[2]) >= 4; const off = tone ? base : [0, 0, 0];
  const raw = new Float32Array(n);
  for (let y = 0; y < H; y += 1) for (let x = 0; x < W; x += 1) {
    const i = y * W + x; if (!A.mask[i] || !B.mask[i]) { raw[i] = A.mask[i] || B.mask[i] ? 255 : 0; continue; } let least = Infinity;
    for (let dy = -1; dy <= 1; dy += 1) for (let dx = -1; dx <= 1; dx += 1) { const u = x + dx; const v = y + dy; if (u < 0 || v < 0 || u >= W || v >= H) continue; const j = v * W + u; if (!A.mask[j]) continue; const d0 = B.v[i * 3] - A.v[j * 3] - off[0]; const d1 = B.v[i * 3 + 1] - A.v[j * 3 + 1] - off[1]; const d2 = B.v[i * 3 + 2] - A.v[j * 3 + 2] - off[2]; const d = Math.sqrt(d0 * d0 + 1.4 * d1 * d1 + 1.4 * d2 * d2) + (dx || dy ? 1.5 : 0); if (d < least) least = d; }
    raw[i] = least;
  }
  const map = new Uint8Array(n); const soft = new Float32Array(n);
  for (let y = 0; y < H; y += 1) for (let x = 0; x < W; x += 1) { let s = 0; let t = 0; for (let dy = -1; dy <= 1; dy += 1) for (let dx = -1; dx <= 1; dx += 1) { const u = x + dx; const v = y + dy; if (u >= 0 && v >= 0 && u < W && v < H) { s += raw[v * W + u]; t += 1; } } soft[y * W + x] = s / t; }
  const sorted = Float32Array.from(soft).sort(); const grain = sorted[Math.floor(n * 0.5)]; const limit = Math.max(9, Math.min(26, grain * 3 + 4));
  // spots of change, in cells, so that a scattered change is one place
  const cell = Math.max(4, Math.round(Math.max(W, H) / 64)); const cw = Math.ceil(W / cell); const ch = Math.ceil(H / cell); const heat = new Float32Array(cw * ch); let changed = 0;
  for (let y = 0; y < H; y += 1) for (let x = 0; x < W; x += 1) { const i = y * W + x; if (soft[i] > limit) { changed += 1; map[i] = Math.min(255, Math.round(40 + (soft[i] - limit) * 2.4)); heat[Math.floor(y / cell) * cw + Math.floor(x / cell)] += 1; } }
  const on = heat.map((v) => (v >= Math.max(2, cell * cell * 0.12) ? 1 : 0)); const label = new Int32Array(cw * ch).fill(-1); const regions = [];
  for (let s = 0; s < on.length; s += 1) {
    if (!on[s] || label[s] >= 0) continue; const id = regions.length; const box = [cw, ch, 0, 0]; let count = 0; const stack = [s]; label[s] = id;
    while (stack.length) { const c = stack.pop(); const x = c % cw; const y = (c - x) / cw; box[0] = Math.min(box[0], x); box[1] = Math.min(box[1], y); box[2] = Math.max(box[2], x); box[3] = Math.max(box[3], y); count += heat[c]; for (let dy = -2; dy <= 2; dy += 1) for (let dx = -2; dx <= 2; dx += 1) { const u = x + dx; const v = y + dy; if (u >= 0 && v >= 0 && u < cw && v < ch && on[v * cw + u] && label[v * cw + u] < 0) { label[v * cw + u] = id; stack.push(v * cw + u); } } }
    regions.push({ box: [box[0] * cell / W, box[1] * cell / H, Math.min(1, (box[2] + 1) * cell / W), Math.min(1, (box[3] + 1) * cell / H)], share: count / n });
  }
  regions.sort((x, y) => y.share - x.share);
  return { size: [W, H], map, share: changed / n, regions: regions.filter((r) => r.share > 0.0004).slice(0, 40), tone: tone ? { light: base[0], blue: base[1], red: base[2] } : null, grain, sizes: [fullA, fullB], shape };
}
function compareImage(a, b) {
  const changes = []; const out = []; const add = (weight, es, en) => out.push({ weight, es, en }); const px = (p) => p && (p.full || (p.width && [p.width, p.height])); const sa = px(a.pixels) || px(a); const sb = px(b.pixels) || px(b);
  const by = (s) => `${s[0]} × ${s[1]}`;
  if (sa && sb && (sa[0] !== sb[0] || sa[1] !== sb[1])) { changes.push({ op: 'change', how: 'size', path: 'size', label: say('Tamaño', 'Size'), before: by(sa), after: by(sb) }); add(5, `de ${by(sa)} a ${by(sb)}`, `from ${by(sa)} to ${by(sb)}`); }
  if (!a.pixels || !b.pixels || a.lost || b.lost) return { changes, clauses: out, plan: {}, measures: {}, unknown: !changes.length && Boolean(a.src !== b.src || a.lost || b.lost) };
  const r = comparePixels(a.pixels, b.pixels);
  if (r.tone) { const t = r.tone; const es = []; const en = []; if (Math.abs(t.light) >= 4) { es.push(t.light > 0 ? 'más clara' : 'más oscura'); en.push(t.light > 0 ? 'lighter' : 'darker'); } const warm = t.red - t.blue; if (Math.abs(warm) >= 5) { es.push(warm > 0 ? 'más cálida' : 'más fría'); en.push(warm > 0 ? 'warmer' : 'cooler'); } if (!es.length) { es.push('con otro color'); en.push('in another colour'); }
    changes.push({ op: 'change', how: 'tone', path: 'tone', label: say('Luz y color', 'Light and colour'), before: null, after: say(listed(es, 'es'), listed(en, 'en')), amount: t }); out.push({ weight: 7, es: listed(es, 'es'), en: listed(en, 'en'), lone: ['imagen ', 'picture '] }); }
  for (const g of r.regions) { const [x0, y0, x1, y1] = g.box; const w = [third((y0 + y1) / 2), third((x0 + x1) / 2)]; const wide = x1 - x0 > 0.7 && y1 - y0 > 0.7; changes.push({ op: 'change', how: 'region', path: `region/${changes.length + 1}`, label: each((l) => { const s = wide ? (l === 'es' ? 'casi toda la imagen' : 'nearly the whole picture') : WHERE[l][w[0]][w[1]]; return s[0].toUpperCase() + s.slice(1); }), before: null, after: null, box: g.box.map((v) => Math.round(v * 1e4) / 1e4), share: Math.round(g.share * 1e4) / 1e4 }); }
  const spots = r.regions; const pct = r.share * 100; const amount = (l) => (pct < 1 ? (l === 'es' ? 'menos de un 1 %' : 'less than 1%') : l === 'es' ? `un ${num(pct, l, 0)} %` : `${num(pct, l, 0)}%`);
  if (spots.length) { const c = changes.find((x) => x.how === 'region'); const place = (l) => { const s = both(c.label, l); return s[0].toLowerCase() + s.slice(1); }; const wide = /toda/.test(c.label.es); const main = spots.length === 1 || spots[0].share > r.share * 0.6;
    add(8, wide ? 'cambia casi toda la imagen' : `cambia ${amount('es')} de la imagen, ${spots.length === 1 ? '' : main ? 'sobre todo ' : `en ${spots.length} sitios`}${main ? place('es') : ''}`, wide ? 'nearly the whole picture changes' : `${amount('en')} of the picture changes, ${spots.length === 1 ? '' : main ? 'mostly ' : `in ${spots.length} places`}${main ? place('en') : ''}`); }
  return { changes, clauses: out, plan: { pixels: r }, measures: { share: r.share, size: [sa, sb] } };
}

// ------------------------------------------------------------------------------------------------------------ slides and albums

const LOOK = [32, 24];
/** What a picture looks like from afar: 32 × 24 points of light and colour. */
function lookOf(p) {
  const s = shrink(p, ...LOOK); const out = new Float32Array(LOOK[0] * LOOK[1] * 3); for (let i = 0; i < out.length / 3; i += 1) { const al = s.data[i * 4 + 3] / 255; for (let c = 0; c < 3; c += 1) out[i * 3 + c] = s.data[i * 4 + c] * al + 128 * (1 - al); } return out;
}
/** A list of pictures against another: which is which, what is new, what is out, what moved, and what changes inside each pair. */
function compareGallery(x, y, deck) {
  const A = x.images || []; const B = y.images || []; const word = deck ? ['diapositiva', 'slide'] : ['imagen', 'picture']; const plural = deck ? ['diapositivas', 'slides'] : ['imágenes', 'pictures'];
  const looks = [A, B].map((list) => list.map((b) => (b.pixels ? lookOf(b.pixels) : null))); const all = looks.flat().filter(Boolean);
  const blind = A.some((p) => p.lost) || B.some((p) => p.lost) || (all.length < A.length + B.length && stable(A.map((p) => p.src)) !== stable(B.map((p) => p.src)));
  if (blind) return { changes: [], clauses: [], plan: {}, measures: {}, unknown: true };
  // what every slide shares, the template, says nothing of which is which
  const rest = new Float32Array(LOOK[0] * LOOK[1] * 3); if (all.length > 3) for (let k = 0; k < rest.length; k += 1) { const v = all.map((l) => l[k]).sort((p, q) => p - q); rest[k] = v[v.length >> 1]; }
  const alikeness = (i, j) => {
    const [a, b] = [looks[0][i], looks[1][j]]; if (!a || !b) return A[i].src === B[j].src ? 1 : 0; let far = 0; let [ma, mb] = [0, 0]; for (let k = 0; k < rest.length; k += 1) { far += Math.abs(a[k] - b[k]); ma += a[k] - rest[k]; mb += b[k] - rest[k]; } ma /= rest.length; mb /= rest.length;
    let [ab, aa, bb] = [0, 0, 0]; for (let k = 0; k < rest.length; k += 1) { const p = a[k] - rest[k] - ma; const q = b[k] - rest[k] - mb; ab += p * q; aa += p * p; bb += q * q; } const s = far < rest.length * 0.6 ? 1 : Math.max(0, ab / Math.sqrt(aa * bb || 1)); const named = both(A[i].alt); return named && named === both(B[j].alt) && !/^\D*\d*$/.test(named) ? Math.min(1, s + 0.25) : s;
  };
  const n = A.length; const m = B.length; const S = new Float32Array(n * m); for (let i = 0; i < n; i += 1) for (let j = 0; j < m; j += 1) S[i * m + j] = alikeness(i, j);
  const toB = new Int32Array(n).fill(-1); const toA = new Int32Array(m).fill(-1); const T = new Float64Array((n + 1) * (m + 1)); const w = m + 1;
  for (let i = n - 1; i >= 0; i -= 1) for (let j = m - 1; j >= 0; j -= 1) { const s = S[i * m + j]; const skip = Math.max(T[(i + 1) * w + j], T[i * w + j + 1]); T[i * w + j] = s >= 0.5 ? Math.max(skip, T[(i + 1) * w + j + 1] + s * s) : skip; }
  for (let i = 0, j = 0; i < n && j < m;) { const s = S[i * m + j]; if (s >= 0.5 && Math.abs(T[i * w + j] - (T[(i + 1) * w + j + 1] + s * s)) < 1e-9) { toB[i] = j; toA[j] = i; i += 1; j += 1; } else if (T[(i + 1) * w + j] >= T[i * w + j + 1]) i += 1; else j += 1; }
  const moved = new Set(); const jumps = []; for (let i = 0; i < n; i += 1) if (toB[i] < 0) for (let j = 0; j < m; j += 1) if (toA[j] < 0 && S[i * m + j] >= 0.8) jumps.push([S[i * m + j], i, j]);
  for (const [, i, j] of jumps.sort((p, q) => q[0] - p[0] || p[1] - q[1] || p[2] - q[2])) if (toB[i] < 0 && toA[j] < 0) { toB[i] = j; toA[j] = i; moved.add(j); }
  // one out and one in at the same place: it was made again
  for (let i = 0, j = 0; i <= n && j <= m;) {
    let u = i; while (u < n && (toB[u] < 0 || moved.has(toB[u]))) u += 1; let v = j; while (v < m && (toA[v] < 0 || moved.has(v))) v += 1;
    const gone = []; for (let k = i; k < u; k += 1) if (toB[k] < 0) gone.push(k); const come = []; for (let k = j; k < v; k += 1) if (toA[k] < 0) come.push(k); if (gone.length === come.length) gone.forEach((k, q) => { toB[k] = come[q]; toA[come[q]] = k; }); i = u + 1; j = v + 1;
  }
  const changes = []; const label = (k, list) => { const said = both(list[k].alt); const name = said && !new RegExp(`^(${word[0]}|${word[1]}|p[áa]gina|page)?\\s*\\d*$`, 'i').test(said) ? `, ${cut(said, 40)}` : ''; return say(`${word[0][0].toUpperCase()}${word[0].slice(1)} ${k + 1}${name}`, `${word[1][0].toUpperCase()}${word[1].slice(1)} ${k + 1}${name}`); };
  const pairs = []; const drop = (at) => { for (let i = 0; i < n; i += 1) if (toB[i] < 0 && after[i] === at) { const c = { op: 'remove', how: 'picture', path: `images/${i + 1}`, label: label(i, A), before: both(A[i].alt) || String(i + 1), after: null, pair: [i, -1] }; changes.push(c); pairs.push({ i, j: -1, c }); } };
  const after = []; let seat = -1; for (let i = 0; i < n; i += 1) { if (toB[i] >= 0 && !moved.has(toB[i])) seat = toB[i]; after[i] = seat; } drop(-1);
  for (let j = 0; j < m; j += 1) {
    const i = toA[j]; let c = null; let pixels = null; if (i < 0) c = { op: 'add', how: 'picture', path: `images/${j + 1}`, label: label(j, B), before: null, after: both(B[j].alt) || String(j + 1), pair: [-1, j] };
    else {
      if (A[i].pixels && B[j].pixels && (A[i].src !== B[j].src || !B[j].src)) { pixels = comparePixels(A[i].pixels, B[j].pixels); if (!pixels.regions.length && !pixels.tone && !pixels.shape) pixels = null; }
      const inside = pixels ? { share: Math.round(pixels.share * 1e4) / 1e4, ...(pixels.regions[0] ? { box: pixels.regions[0].box.map((v) => Math.round(v * 1e4) / 1e4) } : {}) } : {};
      if (moved.has(j)) c = { op: 'move', how: 'picture', path: `images/${j + 1}`, label: label(j, B), before: i + 1, after: j + 1, pair: [i, j], ...inside }; else if (pixels) c = { op: 'change', how: 'picture', path: `images/${j + 1}`, label: label(j, B), before: both(A[i].alt) || String(i + 1), after: both(B[j].alt) || String(j + 1), pair: [i, j], ...inside };
    }
    if (c) changes.push(c); pairs.push({ i, j, c, pixels }); drop(j);
  }
  const clauses = []; const of = (op) => changes.filter((c) => c.op === op); const num1 = (c) => (c.pair[1] < 0 ? c.pair[0] : c.pair[1]) + 1; const tell = (weight, list, es, en) => { if (list.length) clauses.push({ weight, es: list.length === 1 ? es[0](list[0]) : es[1](list.length), en: list.length === 1 ? en[0](list[0]) : en[1](list.length) }); };
  tell(8, of('change'), [(c) => `cambia la ${word[0]} ${num1(c)}`, (k) => `${k} ${plural[0]} cambiadas`], [(c) => `${word[1]} ${num1(c)} changes`, (k) => `${k} ${plural[1]} changed`]); tell(7, of('add'), [(c) => `nueva la ${num1(c)}`, (k) => `${k} nuevas`], [(c) => `${num1(c)} is new`, (k) => `${k} new`]);
  tell(6, of('remove'), [(c) => `fuera la ${num1(c)}`, (k) => `${k} fuera`], [(c) => `${num1(c)} is out`, (k) => `${k} out`]); tell(5, of('move'), [(c) => `la ${c.before} pasa a la ${c.after}`, (k) => `${k} cambian de sitio`], [(c) => `${c.before} moves to ${c.after}`, (k) => `${k} move`]);
  if (clauses.length && !of('change').length) { clauses[0].es = clauses[0].es.replace(/^(\d+) (nuevas|fuera)/, `$1 ${plural[0]} $2`).replace(/^(nueva|fuera) la /, `$1 la ${word[0]} `).replace(/^la (\d)/, `la ${word[0]} $1`).replace(/^(\d+) cambian/, `$1 ${plural[0]} cambian`); clauses[0].en = clauses[0].en.replace(/^(\d+) (new|out|move)$/, `$1 ${plural[1]} $2`).replace(/^(\d+) (is|moves)/, `${word[1]} $1 $2`); }
  return { changes, clauses, plan: { pairs, moved }, partial: (x.total || n) > n || (y.total || m) > m, measures: { pictures: [x.total || n, y.total || m] } };
}
function mergeGallery(x, y, plan, keep) {
  const { pairs } = plan; const A = x.images || []; const B = y.images || []; const on = (p) => !p.c || keep.has(p.c.id); const out = [];
  for (const p of pairs) { if (p.j < 0 || (p.c && p.c.op === 'move' && !on(p)) || (p.i < 0 && !on(p))) continue; out.push({ i: p.i, v: p.i >= 0 && !on(p) ? A[p.i] : B[p.j] }); }
  const back = pairs.filter((p) => p.i >= 0 && !on(p) && (p.j < 0 || p.c.op === 'move')).sort((p, q) => p.i - q.i); for (const p of back) { let at = -1; let near = -1; out.forEach((o, k) => { if (o.i >= 0 && o.i < p.i && o.i > near) { near = o.i; at = k; } }); out.splice(at + 1, 0, { i: p.i, v: A[p.i] }); }
  return { ...y, images: out.map((o) => o.v), total: out.length };
}

// ------------------------------------------------------------------------------------------------------------ documents with their pages

/** Two documents read page by page (`sheets`, from hoard_link/hub/compare_pages.py): their text compared as a text, and each change with its boxes on
 *  the page; the pictures by their content; which page is which. Where the lines happened to break is not a change. */
function compareDocument(x, y) {
  const [P, Q] = [x.sheets, y.sheets]; if (!P || !Q || x.lost || y.lost) return { changes: [], clauses: [], plan: {}, measures: {}, unknown: x.src !== y.src || Boolean(x.lost || y.lost) };
  const r = compareText(P.text, Q.text); const { plan } = r; plan.flow = plan.flow.filter((f) => !f.brk); const changes = r.changes.filter((c) => c.how !== 'split' && c.how !== 'joined');
  const starts = [plan.A, plan.B].map((units, k) => { let at = plan.head[k].length; return units.map((u) => { const s = at; at += u.t.length + u.tail.length; return s; }); });
  const from = (W, at) => { let [lo, hi] = [0, W.length]; while (lo < hi) { const m = (lo + hi) >> 1; if (W[m][1] > at) hi = m; else lo = m + 1; } return lo; };
  const boxes = (sheet, spans) => { const out = []; for (const [a, b] of spans) { let last = null; for (let k = from(sheet.words, a); k < sheet.words.length && sheet.words[k][0] < b; k += 1) { const [s, e, p, l, y0, r, y1] = sheet.words[k]; const wide = (r - l) / Math.max(1, e - s); const x0 = l + Math.max(0, a - s) * wide; const x1 = r - Math.max(0, e - b) * wide; if (last && last[0] === p && Math.abs(y0 - last[2]) < 0.004 && x0 > last[1] && x0 - last[3] < 0.04) { last[3] = Math.max(last[3], x1); last[4] = Math.max(last[4], y1); } else { last = [p, x0, y0, x1, y1]; out.push(last); } } } return out; };
  const page = (sheet, at) => { const w = sheet.words[Math.min(sheet.words.length - 1, from(sheet.words, at))]; return w ? w[2] : 0; }; const named = (n) => [`Página ${n + 1}`, `Page ${n + 1}`];
  for (const c of changes) {
    const whole = [c.ga, c.gb].map((g, k) => { if (!g) return null; const units = k ? plan.B : plan.A; return [starts[k][g[0]], starts[k][g[1]] + units[g[1]].t.length]; }); const spans = [[], []];
    [0, 1].forEach((k) => { if (!whole[k]) return; if (!c.parts || c.how === 'rewritten') { spans[k].push(whole[k]); return; } let at = whole[k][0]; for (const [op, s] of c.parts) { if (op === (k ? '-' : '+')) continue; if (op !== '=') spans[k].push([at, at + s.length]); at += s.length; } });
    c.boxes = [whole[0] ? boxes(P, spans[0]) : [], whole[1] ? boxes(Q, spans[1]) : []]; c.pages = [whole[0] ? page(P, whole[0][0]) + 1 : 0, whole[1] ? page(Q, whole[1][0]) + 1 : 0];
    const [es, en] = named((c.pages[1] || c.pages[0]) - 1); c.label = c.op === 'move' && c.pages[0] !== c.pages[1] ? say(`${es}, antes en la ${c.pages[0]}`, `${en}, before on ${c.pages[0]}`) : say(es, en);
  }
  // which page is which: the ones that share the most sentences, in order
  const [n, m] = [P.pages.length, Q.pages.length]; const share = new Map(); for (const f of plan.flow) if (f.same || (f.ga && f.gb && f.side === 'whole')) { const a = page(P, starts[0][f.ga[0]]); const b = page(Q, starts[1][f.gb[0]]); share.set(a * m + b, (share.get(a * m + b) || 0) + (f.gb[1] - f.gb[0] + 1)); }
  const T = new Float64Array((n + 1) * (m + 1)); for (let i = n - 1; i >= 0; i -= 1) for (let j = m - 1; j >= 0; j -= 1) { const s = (share.get(i * m + j) || 0) + (i === j ? 0.01 : 0); T[i * (m + 1) + j] = Math.max(T[(i + 1) * (m + 1) + j], T[i * (m + 1) + j + 1], s > 0 ? T[(i + 1) * (m + 1) + j + 1] + s : 0); }
  const sheets = []; let i = 0; let j = 0; while (i < n || j < m) { const s = i < n && j < m ? (share.get(i * m + j) || 0) + (i === j ? 0.01 : 0) : 0; const here = T[i * (m + 1) + j]; if (s > 0 && Math.abs(here - T[(i + 1) * (m + 1) + j + 1] - s) < 1e-9) { sheets.push([i, j]); i += 1; j += 1; } else if (j >= m || (i < n && T[(i + 1) * (m + 1) + j] >= here - 1e-9)) { sheets.push([i, -1]); i += 1; } else { sheets.push([-1, j]); j += 1; } }
  const mate = new Map(sheets.filter((s) => s[0] >= 0 && s[1] >= 0).map((s) => [s[1], s[0]]));
  // pictures by what they hold: one in the place of another is a change
  const left = P.pictures.slice(); const fresh = []; for (const q of Q.pictures) { const k = left.findIndex((p) => p[1] === q[1]); if (k >= 0) left.splice(k, 1); else fresh.push(q); }
  const over = (p, q) => { const w = Math.min(p[4], q[4]) - Math.max(p[2], q[2]); const h = Math.min(p[5], q[5]) - Math.max(p[3], q[3]); if (w <= 0 || h <= 0) return 0; const s = w * h; return s / ((p[4] - p[2]) * (p[5] - p[3]) + (q[4] - q[2]) * (q[5] - q[3]) - s); }; const spot = (p) => [p[0], ...p.slice(2)]; const pics = [];
  for (const q of fresh) { const k = left.findIndex((p) => mate.get(q[0]) === p[0] && over(p, q) > 0.4); const p = k >= 0 ? left.splice(k, 1)[0] : null; pics.push({ op: p ? 'change' : 'add', how: 'picture', path: `pages/${q[0] + 1}`, label: say(`Imagen de la página ${q[0] + 1}`, `Picture on page ${q[0] + 1}`), before: null, after: null, pages: [p ? p[0] + 1 : 0, q[0] + 1], boxes: [p ? [spot(p)] : [], [spot(q)]] }); }
  for (const p of left) pics.push({ op: 'remove', how: 'picture', path: `pages/${p[0] + 1}`, label: say(`Imagen de la página ${p[0] + 1}`, `Picture on page ${p[0] + 1}`), before: null, after: null, pages: [p[0] + 1, 0], boxes: [[spot(p)], []] }); changes.push(...pics);
  const clauses = r.clauses.filter((c) => !/párrafo|título/.test(c.es)); const of = (list, op, how) => list.filter((c) => c.op === op && c.how === how); const add = (weight, es, en) => clauses.push({ weight, es, en }); const at = (c, k) => c.pages[k];
  const tell = (weight, list, k, one, many) => { if (list.length === 1) add(weight, one[0].replace('#', at(list[0], k)), one[1].replace('#', at(list[0], k))); else if (list.length) add(weight, many[0].replace('#', list.length), many[1].replace('#', list.length)); };
  tell(7, of(changes, 'remove', 'paragraph'), 0, ['fuera un párrafo de la página #', 'a paragraph of page # is out'], ['fuera # párrafos', '# paragraphs are out']); tell(6, of(changes, 'add', 'paragraph'), 1, ['un párrafo nuevo en la página #', 'a new paragraph on page #'], ['# párrafos nuevos', '# new paragraphs']); tell(5, of(changes, 'move', 'paragraph'), 1, ['un párrafo cambia de sitio', 'a paragraph moves'], ['# párrafos cambian de sitio', '# paragraphs move']);
  tell(6.5, of(pics, 'change', 'picture'), 1, ['otra imagen en la página #', 'another picture on page #'], ['# imágenes distintas', '# different pictures']); tell(6.4, of(pics, 'add', 'picture'), 1, ['una imagen nueva en la página #', 'a new picture on page #'], ['# imágenes nuevas', '# new pictures']); tell(6.3, of(pics, 'remove', 'picture'), 0, ['fuera la imagen de la página #', 'the picture of page # is out'], ['fuera # imágenes', '# pictures are out']);
  if (n !== m) { const d = Math.abs(n - m); add(4.5, `${d} ${d === 1 ? 'página' : 'páginas'} ${m > n ? 'más' : 'menos'}`, `${d} ${d === 1 ? 'page' : 'pages'} ${m > n ? 'more' : 'fewer'}`); }
  if (!changes.length) { let off = P.words.length === Q.words.length ? 0 : Infinity; if (!off) P.words.forEach((w, k) => { const v = Q.words[k]; if (w[2] !== v[2] || Math.abs(w[3] - v[3]) > 0.006 || Math.abs(w[4] - v[4]) > 0.006) off += 1; }); if (n !== m || off > Math.max(3, P.words.length * 0.02)) { changes.push({ op: 'change', how: 'layout', path: 'layout', label: say('Maquetación', 'Layout'), before: n, after: m, pages: [1, 1], boxes: [[], []] }); add(9, 'el mismo texto con otra maquetación', 'the same text laid out in another way'); } }
  // where something went from inside a sentence that stays: the point, on the page of now
  const after = (c) => { if (!c.gb || !c.parts) return null; let at = starts[1][c.gb[0]]; for (const [op, s] of c.parts) { if (op === '-') { const w = Q.words[Math.min(Q.words.length - 1, from(Q.words, at))]; return w ? [w[2], w[3], w[4], w[3], w[6]] : null; } at += s.length; } return null; };
  return { changes, clauses, plan: { ...plan, sheets, after }, measures: { pages: [n, m], words: r.measures.words } };
}

// ------------------------------------------------------------------------------------------------------------ solids

const AXES = [['width', 'Ancho', 'Width', ['más ancha', 'más estrecha'], ['wider', 'narrower']], ['depth', 'Fondo', 'Depth', ['más de fondo', 'menos de fondo'], ['deeper', 'shallower']], ['height', 'Alto', 'Height', ['más alta', 'más baja'], ['taller', 'shorter']]];
const mm = (v, l) => `${num(v, l, Math.abs(v) < 1 ? 2 : Math.abs(v) < 100 ? 1 : 0)} mm`;
/** Where something is in a solid: «Arriba, a la izquierda, detrás». */
function corner(at) {
  const near = at.map((v) => (v < 0.34 ? 0 : v > 0.66 ? 2 : 1));
  return each((l) => { const es = l === 'es'; const said = [near[2] === 2 ? (es ? 'arriba' : 'top') : near[2] === 0 ? (es ? 'abajo' : 'bottom') : '', near[0] === 0 ? (es ? 'a la izquierda' : 'left') : near[0] === 2 ? (es ? 'a la derecha' : 'right') : '', near[1] === 0 ? (es ? 'delante' : 'front') : near[1] === 2 ? (es ? 'detrás' : 'back') : ''].filter(Boolean).join(', ') || (es ? 'en el centro' : 'in the middle'); return said[0].toUpperCase() + said.slice(1); });
}
/** Two solids by what was measured of them: `y.against` is what `compareMeshes` (compare-mesh.js) said; without it, their `size_mm`. */
function compareMesh(x, y) {
  const m = y.against; const changes = []; const out = []; const add = (weight, es, en) => out.push({ weight, es, en }); const sa = m ? m.a.size : x.size_mm; const sb = m ? m.b.size : y.size_mm; const unit = m ? m.unit !== '' : true;
  if (!sa || !sb) return { changes, clauses: out, plan: {}, measures: {}, unknown: x.src !== y.src };
  const least = Math.max(0.05, Math.max(...sa, ...sb) * 4e-4); const deltas = sb.map((v, k) => v - sa[k]); const ratios = sb.map((v, k) => v / (sa[k] || 1)); const scaled = deltas.every((d) => Math.abs(d) > least) && Math.max(...ratios) - Math.min(...ratios) < 0.004;
  AXES.forEach(([how, es, en, more, less], k) => {
    const d = deltas[k]; if (Math.abs(d) <= least) return; changes.push({ op: 'change', how, path: `size/${'xyz'[k]}`, label: say(es, en), before: Math.round(sa[k] * 100) / 100, after: Math.round(sb[k] * 100) / 100, delta: Math.round(d * 100) / 100, axis: k }); const i = d > 0 ? 0 : 1;
    if (!scaled) add(8 - k * 0.1, unit ? `${mm(Math.abs(d), 'es')} ${more[i]}` : `un ${num(Math.abs(d / sa[k]) * 100, 'es', 0)} % ${more[i]}`, unit ? `${mm(Math.abs(d), 'en')} ${less[i]}` : `${num(Math.abs(d / sa[k]) * 100, 'en', 0)}% ${less[i]}`);
  });
  if (scaled) { const pct = (ratios[0] - 1) * 100; add(8.2, `un ${num(Math.abs(pct), 'es', 1)} % más ${pct > 0 ? 'grande' : 'pequeña'}`, `${num(Math.abs(pct), 'en', 1)}% ${pct > 0 ? 'bigger' : 'smaller'}`); }
  const grams = [x, y].map((b) => (typeof b.grams === 'number' ? b.grams : null)); if (grams[0] !== null && grams[1] !== null && Math.abs(grams[1] - grams[0]) >= 0.1) { const d = grams[1] - grams[0]; changes.push({ op: 'change', how: 'weight', path: 'weight', label: say('Peso', 'Weight'), before: grams[0], after: grams[1], delta: Math.round(d * 10) / 10 }); add(7.4, `${num(Math.abs(d), 'es', Math.abs(d) < 10 ? 1 : 0)} g ${d > 0 ? 'más' : 'menos'}`, `${num(Math.abs(d), 'en', Math.abs(d) < 10 ? 1 : 0)} g ${d > 0 ? 'more' : 'less'}`); }
  if (m) {
    const va = m.a.volume / 1000; const vb = m.b.volume / 1000; const dv = vb - va; const solid = m.a.closed && m.b.closed && unit;
    if (solid && Math.abs(dv) > Math.max(0.005, va * 0.002)) { const digits = Math.abs(dv) < 1 ? 2 : 1; changes.push({ op: 'change', how: 'volume', path: 'volume', label: say('Volumen', 'Volume'), before: Math.round(va * 100) / 100, after: Math.round(vb * 100) / 100, delta: Math.round(dv * 100) / 100 }); if (!changes.some((c) => c.how === 'weight')) add(6, `${num(Math.abs(dv), 'es', digits)} cm³ ${dv > 0 ? 'más' : 'menos'}`, `${num(Math.abs(dv), 'en', digits)} cm³ ${dv > 0 ? 'more' : 'less'}`); }
    if (m.a.closed !== m.b.closed) { changes.push({ op: 'change', how: 'closed', path: 'closed', label: say('Malla', 'Mesh'), before: say(m.a.closed ? 'cerrada' : 'abierta', m.a.closed ? 'closed' : 'open'), after: say(m.b.closed ? 'cerrada' : 'abierta', m.b.closed ? 'closed' : 'open') }); add(7.8, m.b.closed ? 'ya está cerrada' : 'ya no está cerrada', m.b.closed ? 'closed now' : 'no longer closed'); }
    if (m.laid && m.laid.as === 'turned') { changes.push({ op: 'change', how: 'turned', path: 'turned', label: say('Posición', 'Position'), before: null, after: say('girada', 'turned') }); add(5, 'girada', 'turned'); }
    const min = m.a.min.map((v, k) => Math.min(v, m.b.min[k])); const span = m.a.max.map((v, k) => Math.max(v, m.b.max[k]) - min[k] || 1); const spots = m.spots || [];
    for (const s of spots) { const more = s.minus < s.area * 0.12; const less = s.plus < s.area * 0.12; changes.push({ op: more ? 'add' : less ? 'remove' : 'change', how: 'place', path: `place/${changes.length + 1}`, label: corner(s.min.map((v, k) => ((v + s.max[k]) / 2 - min[k]) / span[k])), before: null, after: null, delta: Math.round(s.top * 100) / 100, box: [s.min, s.max].map((p) => p.map((v) => Math.round(v * 100) / 100)) }); }
    const top = changes.find((c) => c.how === 'place'); const low = (v, l) => { const s = both(v, l); return s[0].toLowerCase() + s.slice(1); }; const far = (l) => (unit ? mm(Math.abs(top.delta), l) : `${num((Math.abs(top.delta) / Math.max(...sa)) * 100, l, 1)} %`);
    if (top && deltas.every((d) => Math.abs(d) <= least)) { const verb = top.op === 'add' ? ['sobresale', 'sticks out'] : top.op === 'remove' ? ['entra', 'goes in'] : ['cambia', 'changes']; add(7.6, spots.length === 1 ? `${verb[0]} ${far('es')} ${low(top.label, 'es')}` : `cambia en ${spots.length} sitios, hasta ${far('es')}`, spots.length === 1 ? `${verb[1]} ${far('en')}, ${low(top.label, 'en')}` : `changes in ${spots.length} places, up to ${far('en')}`); }
    else if (spots.length > 1) add(4, `cambia en ${spots.length} sitios`, `changes in ${spots.length} places`);
    if (!changes.length && m.laid && m.laid.as === 'moved') { changes.push({ op: 'move', how: 'origin', path: 'origin', label: say('Origen', 'Origin'), before: null, after: null, minor: true }); add(1, 'la misma pieza, en otro sitio', 'the same piece, somewhere else'); }
  }
  return { changes, clauses: out, plan: { mesh: m || null }, measures: m ? { size: [sa, sb], volume: [m.a.volume / 1000, m.b.volume / 1000], area: [m.a.area / 100, m.b.area / 100], triangles: [m.a.triangles, m.b.triangles], closed: [m.a.closed, m.b.closed], most: m.most ?? null } : { size: [sa, sb] }, unknown: !m && !changes.length && x.src !== y.src };
}

// ------------------------------------------------------------------------------------------------------------ whole things

const TABLE = (v) => isObject(v) && Array.isArray(v.rows);
const flatRows = (v) => Array.isArray(v) && v.length > 0 && v.every((r) => isObject(r) && Object.values(r).every((x) => !isObject(x) && !Array.isArray(x)));
function fromRecords(rows, other = []) { const columns = []; for (const r of [...rows, ...other]) for (const k of Object.keys(r)) if (!columns.includes(k)) columns.push(k); const mine = columns.filter((k) => rows.some((r) => k in r)); return { as: 'table', columns: mine, rows: rows.map((r) => mine.map((k) => r[k] ?? null)), records: true }; }

/** Anything a caller has in hand as {type, title, blocks}. */
export function asView(x, other = undefined) {
  if (x === null || x === undefined) return { type: '', blocks: [], none: true };
  if (typeof x === 'string') return { type: 'text', blocks: [{ as: 'text', text: x, format: 'plain' }], bare: 'text' };
  if (isObject(x) && Array.isArray(x.blocks)) return x;
  if (isObject(x) && typeof x.as === 'string') return { type: x.type || x.as, blocks: [x], bare: 'block' };
  if (TABLE(x)) return { type: 'table', blocks: [{ as: 'table', ...x }], bare: 'table' };
  if (flatRows(x) && (other === undefined || other === null || flatRows(other) || (Array.isArray(other) && !other.length))) return { type: 'table', blocks: [fromRecords(x)], bare: 'records' };
  return { type: 'data', blocks: [{ as: 'json', value: x }], bare: 'value' };
}
const KIND = { text: 'text', code: 'code', table: 'table', image: 'image', gallery: 'gallery', audio: 'audio', video: 'video', mesh: 'mesh', document: 'document', facts: 'facts', colors: 'colors', json: 'json', link: 'json', place: 'json' };
const factsOf = (b) => Object.fromEntries((b.items || []).map((f) => [both(f.label ?? f.name), f]));
const NEW = { text: ['texto', 'text'], code: ['código', 'code'], table: ['tabla', 'table'], image: ['imagen', 'picture'], gallery: ['imágenes', 'pictures'], audio: ['audio', 'audio'], video: ['vídeo', 'video'], mesh: ['pieza', 'model'], document: ['documento', 'document'], facts: ['datos', 'facts'], colors: ['colores', 'colours'], json: ['datos', 'data'] };

/** Kinds that need their file read first (a page and Python know how) are added here: kind → (blockA, blockB) => {changes, clauses, plan, measures}. */
export const readers = {};

function compareBlocks(x, y, deck = false) {
  const kind = KIND[y ? y.as : x.as] || 'json';
  if (!x || !y) { const c = { op: x ? 'remove' : 'add', how: 'block', path: kind, label: say(NEW[kind][0], NEW[kind][1]), before: x ? x.text ?? null : null, after: y ? y.text ?? null : null }; c.label = each((l) => c.label[l][0].toUpperCase() + c.label[l].slice(1)); const n = x || y;
    const size = (l) => (kind === 'table' ? ` (${(n.rows || []).length} ${l === 'es' ? 'filas' : 'rows'})` : kind === 'text' ? ` (${num(wordsOf(n.text || '').length, l)} ${l === 'es' ? 'palabras' : 'words'})` : '');
    return { kind, changes: [c], clauses: [{ weight: 6, es: x ? `fuera: ${NEW[kind][0]}${size('es')}` : `nuevo: ${NEW[kind][0]}${size('es')}`, en: x ? `out: ${NEW[kind][1]}${size('en')}` : `new: ${NEW[kind][1]}${size('en')}` }], plan: {}, measures: {} }; }
  if (readers[kind]) { const r = readers[kind](x, y); if (r) return { kind, ...r }; }
  switch (kind) {
    case 'text': return { kind, ...compareText(String(x.text ?? ''), String(y.text ?? ''), Boolean(x.truncated), Boolean(y.truncated)) };
    case 'code': return { kind, ...compareCode(x.text, y.text) };
    case 'table': return { kind, ...compareTable(x, y) };
    case 'image': return { kind, ...compareImage(x, y) };
    case 'gallery': return { kind, ...compareGallery(x, y, deck) };
    case 'mesh': return { kind, ...compareMesh(x, y) };
    case 'json': return { kind, ...compareFields(x.as === 'json' ? x.value : without(x), y.as === 'json' ? y.value : without(y)) };
    case 'facts': case 'colors': {
      const [fa, fb] = [factsOf(x), factsOf(y)]; const changes = [];
      for (const k of [...new Set([...Object.keys(fa), ...Object.keys(fb)])]) { const [p, q] = [fa[k], fb[k]]; const name = (q || p).label ?? (q || p).name; const l = each((lang) => both(name, lang)); const [v, w] = [p ? p.value ?? null : null, q ? q.value ?? null : null]; if (stable(v) === stable(w) && p && q) continue; const c = { op: !p ? 'add' : !q ? 'remove' : 'change', how: kind === 'colors' ? 'colour' : 'field', path: k, keys: [k], label: l, before: v, after: w }; if (p && q) { const [m, n] = [parseNumber(both(v)), parseNumber(both(w))]; if (m !== null && n !== null) c.delta = Math.round((n - m) * 1e6) / 1e6; else if (kind === 'facts') c.parts = pieces(both(v), both(w)); } changes.push(c); }
      const clauses = fieldClauses(changes, kind === 'colors' ? ['colores', 'colours'] : null); const heavy = changes.find((c) => c.op === 'change' && typeof c.delta === 'number' && /^(peso|weight)/i.test(c.label.es) && /\d\s*k?g\b/.test(both(c.after)));      // «8 g menos» says more than two numbers
      if (heavy && Math.abs(heavy.delta) >= 0.1) { const u = /\d\s*kg\b/.test(both(heavy.after)) ? 'kg' : 'g'; clauses.push({ weight: 12, es: `${num(Math.abs(heavy.delta), 'es', 1)} ${u} ${heavy.delta > 0 ? 'más' : 'menos'}`, en: `${num(Math.abs(heavy.delta), 'en', 1)} ${u} ${heavy.delta > 0 ? 'more' : 'less'}` }); }
      return { kind, changes, clauses, plan: {}, measures: {} };
    }
    case 'document': return { kind, ...compareDocument(x, y) };
    case 'audio': case 'video': if (y.against) return { kind, ...y.against };                        // measured apart: compare-sound.js, compare-film.js
    // falls through
    default: return { kind, changes: [], clauses: [], plan: {}, measures: {}, unknown: stable({ ...x, src: 0 }) !== stable({ ...y, src: 0 }) || x.src !== y.src };
  }
}
const without = (b) => Object.fromEntries(Object.entries(b).filter(([k]) => k !== 'as' && k !== 'image'));

/** «8 frases más cortas, fuera el segundo párrafo»: the heaviest clauses, at most `most`. */
function inOneLine(clauses, most = 3) {
  const top = clauses.map((c, i) => [c, i]).sort((x, y) => y[0].weight - x[0].weight || x[1] - y[1]).slice(0, most).map((x) => x[0]);
  const list = []; for (const c of top) if (!list.includes(c)) list.push(c, ...top.filter((d) => d !== c && d.from !== undefined && d.from === c.from));       // what is of one part goes together
  return each((l) => { const s = list.map((c) => c[l]).join(', '); return s ? s[0].toUpperCase() + s.slice(1) : s; });
}

/**
 * What changed from `a` to `b`: texts, blocks, whole previews ({type, title, blocks}), tables ({columns, rows}), lists of
 * records or any object. → {v, type, same, unknown, summary, counts, changes, parts, measures}. `names` says how the fields
 * of an object are called: {eyes: 'Ojos'} or {eyes: {es, en}}.
 */
export function compare(a, b, { names = {} } = {}) {
  given = names || {};
  const X = asView(a, b); const Y = asView(b, a); const [ba, bb] = [X.blocks || [], Y.blocks || []]; const used = new Set(); const parts = []; const changes = [];
  const pairs = bb.map((y, j) => { const kind = KIND[y.as] || 'json'; let i = ba.findIndex((x, n) => !used.has(n) && (KIND[x.as] || 'json') === kind && (x.name || '') === (y.name || '')); if (i < 0) i = ba.findIndex((x, n) => !used.has(n) && ['image', 'gallery'].includes(x.as) && ['image', 'gallery'].includes(y.as)); if (i >= 0) used.add(i); return [i, j]; });
  ba.forEach((_, i) => { if (!used.has(i)) pairs.push([i, -1]); });
  const clauses = []; const paper = pairs.find(([i, j]) => i >= 0 && j >= 0 && ba[i].sheets && bb[j].sheets && !ba[i].lost && !bb[j].lost); const echoes = []; let sheet = -1;
  // the text that an app takes out of a document says the same as its pages: it would tell every change twice
  const echo = ([i, j]) => Boolean(paper) && i >= 0 && j >= 0 && bb[j].as === 'text' && !bb[j].sheets && [[ba[i], ba[paper[0]]], [bb[j], bb[paper[1]]]].every(([s, whole]) => within(s.text, whole.sheets.text));
  if (X.title && Y.title && both(X.title) !== both(Y.title)) { const c = { op: 'change', how: 'title', path: 'title', label: say('Título', 'Title'), before: both(X.title), after: both(Y.title), parts: pieces(both(X.title), both(Y.title)), part: -1 }; changes.push(c); clauses.push({ weight: 7.6, es: `se llama ahora «${cut(Y.title, 40)}»`, en: `now called “${cut(Y.title, 40)}”` }); }
  for (const [i, j] of pairs) {
    if (echo([i, j])) { echoes.push({ at: parts.length, a: i, b: j }); continue; } if (paper && j === paper[1]) sheet = parts.length;
    let [x, y] = [i < 0 ? null : ba[i], j < 0 ? null : bb[j]]; if (x && y && x.as !== y.as && [x.as, y.as].includes('gallery')) { x = x.as === 'image' ? { as: 'gallery', images: [x], total: 1 } : x; y = y.as === 'image' ? { as: 'gallery', images: [y], total: 1 } : y; }
    const r = compareBlocks(x, y, String(Y.type || X.type || '').startsWith('deck')); const n = parts.length; r.changes.forEach((c) => { c.part = n; changes.push(c); }); const main = parts.length === 0 || r.kind !== 'facts';
    clauses.push(...r.clauses.map((c) => ({ ...c, ...(c.lone && pairs.length > 1 ? { es: c.lone[0] + c.es, en: c.lone[1] + c.en } : {}), from: n, weight: main ? c.weight - n * 0.01 : c.weight * (paper ? 1.4 : 0.6) })));
    parts.push({ as: r.kind, a: i, b: j, same: !r.changes.length && !r.unknown, unknown: Boolean(r.unknown), ...(r.partial ? { partial: true } : {}), count: r.changes.length, summary: inOneLine(r.clauses), measures: r.measures, plan: r.plan });
  }
  changes.forEach((c, k) => { c.id = 'c' + (k + 1); });
  const counts = { total: changes.length, change: 0, add: 0, remove: 0, move: 0 }; for (const c of changes) counts[c.op] += 1;
  const unknown = parts.some((p) => p.unknown); let summary = inOneLine(clauses);
  if (!changes.length) summary = unknown ? say('No sé comparar esto por dentro', 'I cannot compare the inside of this') : isBlankChange(ba, bb) ? say('Solo cambian los espacios', 'Only the spacing changes') : say('Sin cambios', 'No changes');
  const result = { v: VERSION, type: String(Y.type || X.type || (parts[0] || {}).as || '').split('/')[0], same: !changes.length && !unknown, unknown, summary, counts, changes, parts, measures: (parts[0] || {}).measures || {} };
  Object.defineProperty(result, 'input', { value: { a, b, X, Y, echoes, sheet }, enumerable: false });
  return result;
}
/** Whether nearly every word of a text is also in a longer one. */
function within(text, whole) { const mine = fold(text).match(WORDS) || []; const all = new Set(fold(whole).match(WORDS) || []); return mine.length > 0 && mine.filter((word) => all.has(word)).length >= mine.length * 0.9; }
const isBlankChange = (x, y) => x.some((b, i) => y[i] && (b.text ?? '') !== (y[i].text ?? ''));

const HIDDEN = new Set(['ga', 'gb', 'rows', 'kept', 'items', 'keys', 'edited', 'size', 'boxes']);
/** The result as JSON for another program: without the plans the page draws with. `limit` keeps the first changes (counts stay whole). */
export function plain(result, { limit = 0 } = {}) {
  const list = limit > 0 ? result.changes.slice(0, limit) : result.changes;
  return { ...result, changes: list.map((c) => Object.fromEntries(Object.entries(c).filter(([k]) => !HIDDEN.has(k)))), parts: result.parts.map(({ plan, ...rest }) => { void plan; return rest; }), ...(list.length < result.changes.length ? { more: result.changes.length - list.length } : {}) };
}

/** `a` with only the changes in `keep` (ids, or 'all'): the same kind of value that was given. Texts, code, tables, records,
 *  objects and facts can be mixed; for the rest it is one or the other. */
export function merge(a, b, keep = 'all', result = null) {
  const r = result || compare(a, b); const ids = new Set(keep === 'all' ? r.changes.map((c) => c.id) : keep); const { X, Y } = r.input || { X: asView(a, b), Y: asView(b, a) };
  const all = r.changes.every((c) => ids.has(c.id)); if (all) return b; if (!r.changes.some((c) => ids.has(c.id))) return a;
  const blocks = []; const later = Boolean(r.input) && r.changes.some((c) => c.part === r.input.sheet && ids.has(c.id));
  const echoed = (n) => { for (const e of (r.input && r.input.echoes) || []) if (e.at === n) blocks.push(later ? Y.blocks[e.b] : X.blocks[e.a]); };
  r.parts.forEach((p, n) => {
    echoed(n);
    const x = p.a < 0 ? null : X.blocks[p.a]; const y = p.b < 0 ? null : Y.blocks[p.b]; const mine = r.changes.filter((c) => c.part === n); const some = mine.some((c) => ids.has(c.id));
    if (!x || !y) { const chosen = some ? y : x; if (chosen) blocks.push(chosen); return; }
    if (p.as === 'text') blocks.push({ ...y, text: mergeText(String(x.text ?? ''), String(y.text ?? ''), { ...p.plan, changes: mine }, ids) });
    else if (p.as === 'code') blocks.push({ ...y, text: mergeCode(String(x.text ?? ''), String(y.text ?? ''), { ...p.plan, changes: mine }, ids) });
    else if (p.as === 'table') blocks.push(mergeTable(x, y, p.plan, mine, ids));
    else if (p.as === 'gallery' && p.plan.pairs) blocks.push(mergeGallery(x, y, p.plan, ids));
    else if (p.as === 'json' && y.as === 'json') blocks.push({ ...y, value: mergeFields(x.value, y.value, mine, ids) });
    else if (p.as === 'facts' || p.as === 'colors') { const by = new Map(mine.map((c) => [c.path, c])); const was = factsOf(x); const items = (y.items || []).filter((f) => { const c = by.get(both(f.label ?? f.name)); return !(c && c.op === 'add' && !ids.has(c.id)); }).map((f) => { const c = by.get(both(f.label ?? f.name)); return c && c.op === 'change' && !ids.has(c.id) ? was[c.path] : f; }); for (const c of mine) if (c.op === 'remove' && !ids.has(c.id)) items.push(was[c.path]); blocks.push({ ...y, items }); }
    else blocks.push(some ? y : x);
  });
  echoed(r.parts.length);
  if (Y.bare === 'text' && X.bare === 'text') return blocks[0].text; if (Y.bare === 'value' || X.bare === 'value') return blocks[0].value; if (Y.bare === 'block') return blocks[0];
  if (Y.bare === 'table') { const { as, ...rest } = blocks[0]; void as; return rest; } if (Y.bare === 'records' || X.bare === 'records') { const t = blocks[0]; return t.rows.map((row) => Object.fromEntries(t.columns.map((c, k) => [c, row[k]]))); }
  const title = r.changes.find((c) => c.how === 'title'); return { ...Y, title: title && !ids.has(title.id) ? X.title : Y.title, blocks };
}

/** What a change is, beside its place: «Plano 2: 1,4 s menos». Of what is read in its place, nothing ({es: '', en: ''}). */
export function whatIs(c) {
  const more = c.delta > 0; const n = (l) => num(Math.abs(c.delta || 0), l, 1); if (c.op === 'add') return say('se añade', 'added'); if (c.op === 'remove') return say('se quita', 'out'); if (c.op === 'move') return c.pair ? say(`antes, ${c.before}`, `before, ${c.before}`) : say('cambia de sitio', 'moves');
  switch (c.how) {
    case 'pause': return say(`la pausa dura ${n('es')} s ${more ? 'más' : 'menos'}`, `the pause lasts ${n('en')} s ${more ? 'more' : 'less'}`); case 'length': return say(`${n('es')} s ${more ? 'más' : 'menos'}`, `${n('en')} s ${more ? 'more' : 'less'}`); case 'level': return say(`${n('es')} dB ${more ? 'más' : 'menos'}`, `${n('en')} dB ${more ? 'more' : 'less'}`);
    case 'stretch': return say('suena distinto', 'sounds different'); case 'tone': return c.after || say('', ''); case 'picture': return c.pages ? say('es otra', 'another one') : say('cambia la imagen', 'the picture changes'); default: return say('', '');
  }
}
/** Long stretches that did not change, cut at a word: `side` -1 keeps the end, 1 the beginning, 0 both. */
function around(text, side, room) {
  const chars = [...text]; if (chars.length <= room * (side ? 1 : 2) + 12) return text;
  const head = () => chars.slice(0, room).join('').replace(/\s+\S*$/, ''); const tail = () => chars.slice(-room).join('').replace(/^\S*\s+/, '');
  return side < 0 ? '…' + tail() : side > 0 ? head() + '…' : head() + ' … ' + tail();
}
/** The changes short, for a card or a row: {summary, unknown, lines: [{id, label, parts}], more}. A text is one line, with what did not change
 *  cut when it is long; `parts` as in a change, and '>' for what came from another place. `result` spares comparing again. */
export function glance(a, b, { result = null, most = 6, chars = 420, room = 60, names = {} } = {}) {
  const r = result || compare(a, b, { names }); const out = { summary: r.summary, unknown: r.unknown, same: r.same, lines: [], more: 0 }; const one = r.parts.length === 1 ? r.parts[0] : null;
  if (one && one.as === 'text' && one.plan && one.plan.flow) {
    const { flow, A, B } = one.plan; const full = (units, g) => textOf(units, ...g) + units[g[1]].tail; const parts = []; const seen = new Set(); let last = false;
    const put = (k, s) => { const end = parts[parts.length - 1]; if (end && end[0] === k) end[1] += s; else if (s) parts.push([k, s]); };
    for (const f of flow) {
      if (f.same) { put('=', full(B, f.gb)); continue; } if (f.brk || f.side === 'from') continue; const { c } = f; if (!seen.has(c) && seen.size >= most) { last = true; break; } seen.add(c);
      if (f.side === 'to') put('>', full(B, f.gb)); else if (c.op === 'remove') { const end = parts[parts.length - 1]; if (end && !/\s$/.test(end[1])) put('=', ' '); put('-', full(A, f.ga)); } else if (c.op === 'add') put('+', full(B, f.gb)); else { c.parts.forEach(([k, t]) => put(k, t)); put('=', B[f.gb[1]].tail); }
    }
    const size = parts.reduce((n, p) => n + p[1].length, 0); const cutting = size > chars;
    out.lines = seen.size ? [{ id: '', label: null, parts: parts.map(([k, t], i) => [k, k === '=' && (cutting || last) ? around(t, i === 0 ? -1 : i === parts.length - 1 ? 1 : 0, room) : k === '=' ? t : around(t, 0, 200)]) }] : [];
    out.more = r.changes.length - seen.size; return out;
  }
  const real = r.changes.filter((c) => !c.minor); const list = real.length ? real : r.changes;
  const show = (v, called = '') => each((l) => cut(isObject(v) ? Object.entries(v).filter(([k, x]) => x !== null && x !== '' && !isObject(x) && !Array.isArray(x) && k !== 'id' && String(x) !== called).map(([, x]) => showValue(x, l)).join(', ') || called : showValue(v, l), 160));
  out.lines = list.slice(0, most).map((c) => ({ id: c.id, label: c.label, parts: c.op === 'move' || ((c.at || c.pair || c.how === 'level' || (c.pages && c.how === 'picture')) && !c.parts) ? [['>', whatIs(c)]] : c.formula ? c.formula.map((f, k) => [k ? '+' : '-', f || show([c.before, c.after][k])])
    : c.parts ? c.parts.map(([k, t]) => [k, around(t, 0, k === '=' ? room : 160)]) : [...(c.before !== null && c.before !== undefined ? [['-', show(c.before, both(c.label))]] : []), ...(c.after !== null && c.after !== undefined ? [['+', show(c.after, both(c.label))]] : [])] }));
  out.more = r.changes.length - out.lines.length; return out;
}

export { LANGS, pieces as words };
export default { compare, merge, plain, glance, pieces, comparePixels };
