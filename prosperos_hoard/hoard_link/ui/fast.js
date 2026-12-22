// Long lists that paint only what is on screen, and work that repeats only while somebody is looking.
// docs/commons/speed.md of the Hub says when to use each one. No dependencies; the same file in every app:
//
//   React     import { rowsHook, every } from '<package>/hoard_link/ui/fast.js';  const useRows = rowsHook(React);
//             const list = useRows(papers, { as: 'tr' });
//             <tbody ref={list.ref}>{list.before}{list.rows.map((p) => <Row key={p.id} {...p} />)}{list.after}</tbody>
//   no build  import { rowsInto, every } from '/api/family/fast.js';
//             const list = rowsInto(box, papers, (p) => rowElement(p));  list.update(filtered);
//
// A list shorter than `from` (120) is painted whole and costs nothing. Rows may have different heights and may sit in
// a grid of several columns: heights are measured as rows appear, and the space of the rest is reserved, so the scroll
// bar has its real size from the start and nothing jumps.

const doc = typeof document === 'undefined' ? null : document;
const frame = typeof requestAnimationFrame === 'undefined' ? (f) => setTimeout(f, 16) : requestAnimationFrame;

export class Rows {
  constructor({ size = 34, over = 10, from = 120, as = 'div' } = {}) {
    this.over = over; this.from = from; this.as = as; this.size = size; this.per = 1; this.known = []; this.n = 0; this.a = 0; this.b = 0;
    this.box = null; this.queued = false; this.changed = () => {}; this.attach = (el) => { this.watch(el); }; this.show = (i, where = 'nearest') => this.reveal(i, where);
    this.onScroll = () => { if (this.queued) return; this.queued = true; frame(() => { this.queued = false; if (this.plan()) this.changed(); }); };
  }

  /** How many rows there are now. Heights already seen are kept: a refresh brings the same rows most of the time. */
  count(n) {
    if (n === this.n && this.b) return;
    const first = !this.b, whole = n <= this.from; this.n = n; this.known.length = Math.min(this.known.length, Math.ceil(n / this.per));
    if (whole) { this.a = 0; this.b = n; return; }
    if (first || this.a >= n || this.b - this.a < 20) { this.a = 0; this.b = 0; }
    const screen = Math.ceil(((typeof innerHeight === 'undefined' ? 900 : innerHeight) / this.size) + this.over) * this.per;
    if (this.b < this.a + screen) this.b = this.a + screen;
    this.b = Math.min(n, this.b);
    if (this.box && this.box.isConnected) this.plan();
  }

  line(i) { return this.known[i] || this.size; }
  sum(from, to) { let s = 0; for (let i = from; i < to; i += 1) s += this.known[i] || this.size; return s; }
  get top() { return this.a ? this.sum(0, Math.floor(this.a / this.per)) : 0; }
  get bottom() { return this.b < this.n ? this.sum(Math.ceil(this.b / this.per), Math.ceil(this.n / this.per)) : 0; }

  /** Works out which rows must exist. True when what is painted has to change. */
  plan() {
    const { box, n, per } = this; if (!box || n <= this.from || !box.isConnected) return false;
    const rect = box.getBoundingClientRect(); if (!rect.width) return false;                    // not on show
    const lines = Math.ceil(n / per), high = innerHeight, y0 = -rect.top, y1 = high - rect.top;
    let i = 0, y = 0; while (i < lines - 1 && y + this.line(i) <= y0) { y += this.line(i); i += 1; }
    let j = i, z = y; while (j < lines && z < y1) { z += this.line(j); j += 1; }
    const lo = Math.floor(this.a / per), hi = Math.ceil(this.b / per), slack = Math.ceil(this.over / 2);
    if (lo <= Math.max(0, i - slack) && hi >= Math.min(lines, j + slack) && hi - lo <= (j - i) + this.over * 6) return false;
    const a = Math.max(0, i - this.over) * per, b = Math.min(n, (Math.max(j, i + 1) + this.over) * per);
    if (a === this.a && b === this.b) return false;
    this.a = a; this.b = b; return true;
  }

  /** After painting: the real heights and how many fit in a line. True when the reserved space was wrong. */
  measure() {
    const { box } = this; if (!box || this.n <= this.from) return false;
    const rows = []; for (const el of box.children) if (!el.hasAttribute('data-hoard-gap')) rows.push(el);
    if (rows.length < 2) return false;
    const tops = rows.map((el) => el.offsetTop); let per = 1; while (per < tops.length && tops[per] === tops[0]) per += 1;
    if (!rows[0].offsetHeight) return false;
    if (per !== this.per && tops.length > per) { this.per = per; this.known = []; this.a = Math.floor(this.a / per) * per; this.b = 0; this.count0(); return true; }
    const before = this.top + this.bottom, at = Math.floor(this.a / per); let sum = 0, seen = 0;
    for (let k = 0; k + per < tops.length; k += per) { const h = tops[k + per] - tops[k]; if (h > 0) { this.known[at + k / per] = h; sum += h; seen += 1; } }
    if (seen && !this.sized) { this.sized = true; this.size = sum / seen; }
    return Math.abs(before - (this.top + this.bottom)) > 1;
  }

  count0() { const n = this.n; this.n = -1; const { a } = this; this.b = Math.min(n, a + this.per); this.count(n); }

  watch(el) {
    if (el === this.box) return; this.stop(); this.box = el; if (!el || !doc) return;
    doc.addEventListener('scroll', this.onScroll, { capture: true, passive: true }); addEventListener('resize', this.onScroll, { passive: true });
    if (typeof ResizeObserver !== 'undefined') { let wide = 0; this.eye = new ResizeObserver(([entry]) => { const w = Math.round(entry.contentRect.width); if (wide && w !== wide) { this.known = []; this.sized = false; } if (w !== wide) { wide = w; this.onScroll(); } }); this.eye.observe(el); }
  }

  stop() { if (!this.box || !doc) return; doc.removeEventListener('scroll', this.onScroll, { capture: true }); removeEventListener('resize', this.onScroll); this.eye?.disconnect(); this.box = null; }

  /** Brings row `i` into view, painting it first if it was not there. */
  reveal(i, where = 'nearest') {
    if (!this.box || i < 0 || i >= this.n) return;
    const el = () => { let k = this.a; for (const row of this.box.children) if (!row.hasAttribute('data-hoard-gap')) { if (k === i) return row; k += 1; } return null; };
    if (i >= this.a && i < this.b) { el()?.scrollIntoView({ block: where }); return; }
    let port = this.box.parentElement; while (port && !(port.scrollHeight > port.clientHeight + 1 && /auto|scroll|overlay/.test(getComputedStyle(port).overflowY))) port = port.parentElement;
    const at = this.box.getBoundingClientRect().top + this.sum(0, Math.floor(i / this.per)), page = port || doc.scrollingElement, seen = port ? port.getBoundingClientRect() : { top: 0, height: innerHeight };
    page.scrollTop += at - seen.top - seen.height / 2; if (this.plan()) this.changed(); frame(() => el()?.scrollIntoView({ block: where === 'nearest' ? 'center' : where }));
  }
}

/** `const useRows = rowsHook(React)`. `useRows(items, {as, size, over, from})` gives `{ref, before, rows, after, first, show}`. */
export function rowsHook({ useState, useRef, useLayoutEffect, createElement }) {
  return function useRows(items, options) {
    const keep = useRef(null), [, paint] = useState(0); if (!keep.current) keep.current = new Rows(options);
    const list = keep.current; list.count(items.length); const { a, b, top, bottom } = list;
    useLayoutEffect(() => { list.changed = () => paint((x) => x + 1); return () => { list.changed = () => {}; list.stop(); }; }, []);
    useLayoutEffect(() => { const wrong = list.measure(); if (list.plan() || wrong) paint((x) => x + 1); }, [a, b, items]);
    const gap = (height, key) => (height > 0 ? createElement(list.as, { key, 'aria-hidden': true, 'data-hoard-gap': '', style: { ...GAP, height } }) : null);
    return { ref: list.attach, rows: a === 0 && b >= items.length ? items : items.slice(a, b), first: a, before: gap(top, 'gap-before'), after: gap(bottom, 'gap-after'), show: list.show };
  };
}

/** The same as a component, which also serves a list inside another one (a group by day, a section by state):
 *  `const Long = longList(React)`, `<Long as="tbody" items={papers} list={ref}>{(p, i) => <tr key={p.id}>...</tr>}</Long>`.
 *  `list` is a ref that receives `{show(i), first}`; `box`, a ref to the element; the rest goes to the element. */
export function longList(React) {
  const useRows = rowsHook(React);
  return function Long({ items, as = 'div', children, list, box, size, over, from, ...rest }) {
    const own = useRows(items, { as: ROW[as] || 'div', ...(size && { size }), ...(over && { over }), ...(from && { from }) });
    const ref = React.useCallback((el) => { own.ref(el); if (box) box.current = el; }, [own.ref, box]);
    if (list) list.current = own;
    return React.createElement(as, { ...rest, ref }, own.before, own.rows.map((item, i) => children(item, own.first + i)), own.after);
  };
}
const ROW = { tbody: 'tr', table: 'tr', ul: 'li', ol: 'li' };
const GAP = { padding: 0, margin: 0, border: 0, background: 'none', boxShadow: 'none', listStyle: 'none', gridColumn: '1 / -1', pointerEvents: 'none', minHeight: 0 };

/** The same without a framework. `render(item, index)` gives an element or HTML. `{update(items), show(i), stop()}`. */
export function rowsInto(box, items, render, options) {
  const list = new Rows({ as: /^t(body|able)$/i.test(box.tagName) ? 'tr' : /^[uo]l$/i.test(box.tagName) ? 'li' : 'div', ...options }); let now = items, made = new Map();
  const gap = () => { const el = doc.createElement(list.as); el.setAttribute('aria-hidden', 'true'); el.setAttribute('data-hoard-gap', ''); Object.assign(el.style, GAP); return el; }; const above = gap(), below = gap();
  const make = (item, i) => { const got = render(item, i); if (typeof got !== 'string') return got; const t = doc.createElement('template'); t.innerHTML = got.trim(); return t.content.firstElementChild; };
  const draw = () => {
    const had = box.contains(doc.activeElement) ? doc.activeElement : null, next = new Map(); for (let i = list.a; i < list.b; i += 1) next.set(i, made.get(i) || make(now[i], i)); made = next;
    above.style.height = list.top + 'px'; below.style.height = list.bottom + 'px'; const want = [...(list.a ? [above] : []), ...made.values(), ...(list.b < now.length ? [below] : [])];
    let at = box.firstChild; for (const el of want) { if (el === at) at = at.nextSibling; else box.insertBefore(el, at); } while (at) { const gone = at; at = at.nextSibling; gone.remove(); }
    if (had && had.isConnected && doc.activeElement !== had) had.focus({ preventScroll: true });
  };
  const settle = () => { draw(); for (let k = 0; k < 3; k += 1) { const wrong = list.measure(); if (!list.plan() && !wrong) break; draw(); } };
  list.changed = settle; list.watch(box); list.count(now.length); settle();
  return { update(more) { now = more; made = new Map(); list.count(now.length); settle(); }, show: list.show, stop: () => list.stop(), get items() { return now; } };
}

/** Repeats `job` every `ms` only while the window is on show, and at once when it comes back. A job that gives `false`
 *  (nothing new) or fails is asked less and less, up to `slowest` (8 times `ms`). Gives `stop()`; `stop.now()` asks now. */
export function every(ms, job, { slowest = ms * 8, first = true } = {}) {
  let wait = ms, timer = 0, busy = false, over = false, last = first ? 0 : Date.now();
  const plan = (t) => { clearTimeout(timer); if (!over && !doc?.hidden) timer = setTimeout(run, t); };
  const run = async () => { if (busy || over) return; busy = true; clearTimeout(timer); last = Date.now(); let same = false; try { same = (await job()) === false; } catch { same = true; } busy = false; wait = same ? Math.min(slowest, wait * 1.5) : ms; plan(wait); };
  const back = () => { if (doc.hidden) clearTimeout(timer); else { wait = ms; plan(Math.max(0, last + ms - Date.now())); } };
  doc?.addEventListener('visibilitychange', back); plan(first ? 0 : ms);
  const stop = () => { over = true; clearTimeout(timer); doc?.removeEventListener('visibilitychange', back); }; stop.now = () => { wait = ms; return run(); }; return stop;
}
