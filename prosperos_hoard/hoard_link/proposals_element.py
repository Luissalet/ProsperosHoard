"""The proposals browser script as one string: ``PROPOSALS_JS`` (``<hoard-proposal>``, ``<hoard-proposal-text>`` and the marks).

Served by :func:`hoard_link.fam_proposals.install_fastapi` at ``/api/family/proposals.js``. This text is canonical;
``js/hoard-commons/proposals.js`` is its byte-identical copy for the Node apps (``scripts/sync_vendored.py`` writes it, and
``tests/commons/test_fam_proposals.py`` checks that both are equal). The header of the script says how to use it; the
contract is ``docs/commons/proposals.md``.
"""

#: The common ``proposal_*`` tools (``js/hoard-commons/proposal-tools.json`` is this text).
PROPOSAL_TOOLS_JSON = r"""{
 "proposal_open": {
  "description": "Start a proposal: from here on the writes of this session are kept apart as changes and the person keeps or discards each one. uri is {kinds}. Finish with proposal_ready.\nAbrir una propuesta de cambios sin tocar los datos.",
  "readOnly": false,
  "inputSchema": {
   "type": "object",
   "required": [
    "uri",
    "request"
   ],
   "properties": {
    "uri": {
     "type": "string",
     "description": "What the proposal is about."
    },
    "request": {
     "type": "string",
     "description": "What the person asked for, in their words."
    },
    "title": {
     "type": "string"
    },
    "changes": {
     "type": "array",
     "minItems": 1,
     "maxItems": 200,
     "description": "The changes, all stored or none.",
     "items": {
      "type": "object",
      "required": [
       "path"
      ],
      "properties": {
       "path": {
        "type": "string",
        "description": "The place, by ids: title, slides/<id>/notes."
       },
       "after": {
        "description": "The new value; for a quoted passage, the text that replaces it."
       },
       "quote": {
        "type": "string",
        "description": "Only this passage of the text, copied exactly."
       },
       "op": {
        "type": "string",
        "enum": [
         "set",
         "insert",
         "delete"
        ]
       },
       "position": {
        "type": "object",
        "description": "For a new item: {\"after\": <id of the item before it> | null}."
       },
       "reason": {
        "type": "string",
        "description": "Why, in one sentence for the person."
       },
       "depends_on": {
        "type": "array",
        "items": {},
        "description": "Changes that have to be kept first (id, number or ref)."
       },
       "ref": {
        "type": "string",
        "description": "A name for this change, for depends_on in the same call."
       },
       "uri": {
        "type": "string",
        "description": "Another thing of this app, when it is not the proposal's."
       },
       "split": {
        "type": "boolean",
        "description": "false keeps a long text as one change instead of one per sentence."
       }
      }
     }
    }
   }
  }
 },
 "proposal_add": {
  "description": "Add changes to a proposal: a value, a quoted passage of a text, a new item or one to take out.\nAñadir cambios a una propuesta.",
  "readOnly": false,
  "inputSchema": {
   "type": "object",
   "required": [
    "proposal",
    "changes"
   ],
   "properties": {
    "proposal": {
     "type": "string",
     "description": "The proposal's id."
    },
    "changes": {
     "type": "array",
     "minItems": 1,
     "maxItems": 200,
     "description": "The changes, all stored or none.",
     "items": {
      "type": "object",
      "required": [
       "path"
      ],
      "properties": {
       "path": {
        "type": "string",
        "description": "The place, by ids: title, slides/<id>/notes."
       },
       "after": {
        "description": "The new value; for a quoted passage, the text that replaces it."
       },
       "quote": {
        "type": "string",
        "description": "Only this passage of the text, copied exactly."
       },
       "op": {
        "type": "string",
        "enum": [
         "set",
         "insert",
         "delete"
        ]
       },
       "position": {
        "type": "object",
        "description": "For a new item: {\"after\": <id of the item before it> | null}."
       },
       "reason": {
        "type": "string",
        "description": "Why, in one sentence for the person."
       },
       "depends_on": {
        "type": "array",
        "items": {},
        "description": "Changes that have to be kept first (id, number or ref)."
       },
       "ref": {
        "type": "string",
        "description": "A name for this change, for depends_on in the same call."
       },
       "uri": {
        "type": "string",
        "description": "Another thing of this app, when it is not the proposal's."
       },
       "split": {
        "type": "boolean",
        "description": "false keeps a long text as one change instead of one per sentence."
       }
      }
     }
    }
   }
  }
 },
 "proposal_ready": {
  "description": "Hand the proposal to the person, with one sentence on what it does.\nEntregar la propuesta para que se decida.",
  "readOnly": false,
  "inputSchema": {
   "type": "object",
   "required": [
    "proposal"
   ],
   "properties": {
    "proposal": {
     "type": "string",
     "description": "The proposal's id."
    },
    "summary": {
     "type": "string"
    }
   }
  }
 },
 "proposal_list": {
  "description": "List the proposals waiting for a decision, or those of one thing.\nVer las propuestas pendientes.",
  "readOnly": true,
  "inputSchema": {
   "type": "object",
   "properties": {
    "uri": {
     "type": "string"
    },
    "status": {
     "type": "string",
     "description": "open, ready, closed, withdrawn (several with commas)."
    },
    "limit": {
     "type": "integer",
     "minimum": 1,
     "maximum": 500
    }
   }
  }
 },
 "proposal_get": {
  "description": "Read a proposal with its changes, checked against the data as it is now.\nLeer una propuesta con sus cambios.",
  "readOnly": true,
  "inputSchema": {
   "type": "object",
   "required": [
    "proposal"
   ],
   "properties": {
    "proposal": {
     "type": "string",
     "description": "The proposal's id."
    }
   }
  }
 },
 "proposal_decide": {
  "description": "Keep or discard changes when the person says which ones. Keeping writes them.\nConservar o descartar cambios.",
  "readOnly": false,
  "inputSchema": {
   "type": "object",
   "required": [
    "proposal"
   ],
   "properties": {
    "proposal": {
     "type": "string",
     "description": "The proposal's id."
    },
    "keep": {
     "description": "Change ids or their numbers, or \"all\".",
     "anyOf": [
      {
       "type": "array",
       "items": {
        "anyOf": [
         {
          "type": "string"
         },
         {
          "type": "integer"
         }
        ]
       }
      },
      {
       "type": "string",
       "enum": [
        "all"
       ]
      }
     ]
    },
    "discard": {
     "description": "Change ids or their numbers, or \"all\".",
     "anyOf": [
      {
       "type": "array",
       "items": {
        "anyOf": [
         {
          "type": "string"
         },
         {
          "type": "integer"
         }
        ]
       }
      },
      {
       "type": "string",
       "enum": [
        "all"
       ]
      }
     ]
    }
   }
  }
 },
 "proposal_undo": {
  "description": "Take back a decision: the last one, or that of the given changes.\nDeshacer una decisión.",
  "readOnly": false,
  "inputSchema": {
   "type": "object",
   "required": [
    "proposal"
   ],
   "properties": {
    "proposal": {
     "type": "string",
     "description": "The proposal's id."
    },
    "changes": {
     "description": "Change ids or their numbers, or \"all\".",
     "anyOf": [
      {
       "type": "array",
       "items": {
        "anyOf": [
         {
          "type": "string"
         },
         {
          "type": "integer"
         }
        ]
       }
      },
      {
       "type": "string",
       "enum": [
        "all"
       ]
      }
     ]
    }
   }
  }
 }
}
"""

PROPOSALS_JS = r"""// proposals.js — an agent's changes shown in their place, to keep or discard one by one (docs/commons/proposals.md).
// Plain browser JavaScript, no dependencies and no build. Served by Python apps at /api/family/proposals.js
// (hoard_link.fam_proposals.install_fastapi; the canonical text is hoard_link/proposals_element.py PROPOSALS_JS, this
// file is its byte-identical copy) and by Node apps from server/hoard-commons/ (fam-proposals.js installProposals).
//
//   <script type="module" src="/api/family/proposals.js"></script>
//   <hoard-proposal uri="hoard://cicero/deck/01KA"></hoard-proposal>
//   <hoard-proposal-text uri="hoard://cicero/deck/01KA" path="slides/01KB/notes" text="..."></hoard-proposal-text>
//   hoardProposals.watch(element, { uri })     // marks every [data-proposal-path] under element, without changing it
//                                              // (data-proposal-uri on a row: the thing that row is, when it is not `uri`;
//                                              // data-proposal-path="*": every change of that thing)
//
// <hoard-proposal uri|proposal>: who, what was asked, how many are left and each change with its before and after. It
// takes no room when there is nothing; with the attribute `brief` it lists only the changes no element of the page shows in
// its place, and a button goes through the others. <hoard-proposal-text>: a text with what goes struck through and what comes beside
// it, each passage with its buttons; it owns its content, so a framework only sets its attributes. watch(): for editors,
// fields, cards and tables; the change shows in a note beside the element. All of them share one store per address
// (hoardProposals.store(uri)), so a decision in one place shows everywhere.
//
// Events on document: "hoard-proposal-select" {change} (open that slide or chapter) and "hoard-proposal-applied"
// {uri, kept, undone} (read the thing again). Keyboard, when the focus is not in a field: J / K next and previous,
// A keep, X discard, Z undo. hoardProposals.describe = (value, change) => string | Node shows an app's own values.

const VERSION = '1';
const DEFAULT_ENDPOINT = '/api/family/proposals';
const POLL_MS = 20000;
const PENDING = 'pending';
const WAITING = new Set(['pending', 'stale']);

const TEXT = {
  es: {
    title: 'Cambios propuestos', by: (a) => `Propuesta de ${a}`, left: (n, t) => (n === 1 ? `Queda 1 de ${t}` : `Quedan ${n} de ${t}`),
    none: (t) => (t === 1 ? 'El cambio está decidido' : `Los ${t} cambios están decididos`), working: 'Sigue añadiendo cambios',
    keep: 'Conservar', discard: 'Descartar', keepAll: 'Conservar todo', discardAll: 'Descartar todo', undo: 'Deshacer',
    kept: 'Conservado', discarded: 'Descartado', stale: 'Caducado', now: 'Ahora', newItem: 'Nuevo', gone: 'Se quita', empty: 'vacío', first: 'al principio',
    behind: 'detrás de', moves: 'Cambia de sitio', runs: 'Se hará al conservarlo', next: 'Siguiente', previous: 'Anterior', close: 'Cerrar', and: (n) => `y ${n} más`,
    why: { changed: 'Lo cambiaste después de la propuesta', gone: 'Ya no existe', ambiguous: 'El texto aparece en varios sitios', already: 'Ya está así',
      dependency: 'Depende de un cambio que ya no encaja' },
    failed: 'No se pudo aplicar', offline: 'La app no responde. No se ha cambiado nada.', yes: 'sí', no: 'no',
  },
  en: {
    title: 'Proposed changes', by: (a) => `Proposed by ${a}`, left: (n, t) => `${n} of ${t} left`,
    none: (t) => (t === 1 ? 'The change is decided' : `All ${t} changes are decided`), working: 'Still adding changes',
    keep: 'Keep', discard: 'Discard', keepAll: 'Keep all', discardAll: 'Discard all', undo: 'Undo',
    kept: 'Kept', discarded: 'Discarded', stale: 'Out of date', now: 'Now', newItem: 'New', gone: 'Removed', empty: 'empty', first: 'first',
    behind: 'after', moves: 'Moves', runs: 'Runs when you keep it', next: 'Next', previous: 'Previous', close: 'Close', and: (n) => `and ${n} more`,
    why: { changed: 'You changed it after the proposal', gone: 'It no longer exists', ambiguous: 'The text is in several places', already: 'It is already so',
      dependency: 'It depends on a change that no longer fits' },
    failed: 'It could not be applied', offline: 'The app is not answering. Nothing was changed.', yes: 'yes', no: 'no',
  },
};

// ---------------------------------------------------------------------------------------------------------------------
// text (the same rules as hoard_link/fam_proposals.py; both run tests/vectors/proposals.json)
// ---------------------------------------------------------------------------------------------------------------------

function commonEnd(left, right) {
  let n = 0;
  while (n < left.length && n < right.length && left[left.length - 1 - n] === right[right.length - 1 - n]) n += 1;
  return n;
}

function commonStart(left, right) {
  let n = 0;
  while (n < left.length && n < right.length && left[n] === right[n]) n += 1;
  return n;
}

function findAll(text, needle) {
  const out = [];
  for (let at = text.indexOf(needle); at >= 0; at = text.indexOf(needle, at + 1)) { out.push(at); if (at >= text.length) break; }
  return out;
}

/** Where an anchored passage is now: `{ start, end }` or `{ why: 'changed' | 'ambiguous' }`. */
export function locate(text, anchor) {
  const quote = String(anchor?.quote ?? '');
  const prefix = String(anchor?.prefix ?? '');
  const suffix = String(anchor?.suffix ?? '');
  let spots;
  if (quote) spots = findAll(text, quote);
  else {
    const tail = prefix.slice(-16);
    const head = suffix.slice(0, 16);
    spots = tail ? findAll(text, tail).map((p) => p + tail.length) : [0];
    spots = [...new Set([...spots, ...(head ? findAll(text, head) : [text.length])])];
  }
  if (!spots.length) return { why: 'changed' };
  const room = prefix.length + suffix.length;
  const scored = spots.map((s) => [commonEnd(text.slice(0, s), prefix) + commonStart(text.slice(s + quote.length), suffix), s])
    .sort((a, b) => b[0] - a[0] || b[1] - a[1]);
  const best = scored[0][0];
  let at = scored[0][1];
  const ratio = room ? best / room : 1;
  if (!quote) { if (ratio < 0.4 && !(!room && !text)) return { why: 'changed' }; } else if (ratio < 0.15 && quote.length < 20) return { why: 'changed' };
  const tied = scored.filter(([score]) => score === best).map(([, s]) => s);
  if (tied.length > 1) {
    if (!tied.includes(anchor.start)) return { why: 'ambiguous' };
    at = anchor.start;
  }
  return { start: at, end: at + quote.length };
}

/** A text and its pending changes as pieces to paint: `{ type: 'same' | 'del' | 'ins', text, change? }`. */
export function segments(text, changes = []) {
  const value = String(text ?? '');
  const spots = [];
  for (const change of changes) {
    if (change.status !== PENDING || change.op === 'call' || (change.after !== null && typeof change.after !== 'string')) continue;
    if (change.anchor) {
      const spot = locate(value, change.anchor);
      if (!spot.why) spots.push({ ...spot, change });
    } else if (String(change.before ?? '') === value) spots.push({ start: 0, end: value.length, change });
  }
  spots.sort((a, b) => a.start - b.start || a.end - b.end);
  const out = [];
  let at = 0;
  for (const { start, end, change } of spots) {
    if (start < at) continue;
    if (start > at) out.push({ type: 'same', text: value.slice(at, start) });
    if (end > start) out.push({ type: 'del', text: value.slice(start, end), change });
    if (change.after) out.push({ type: 'ins', text: change.after, change });
    at = end;
  }
  if (at < value.length) out.push({ type: 'same', text: value.slice(at) });
  return out;
}

/** The words that differ between two texts: `{ type, text }` pieces; two unlike texts come back whole. */
export function words(before, after) {
  const cut = (t) => String(t ?? '').match(/\s+|[\p{L}\p{N}_]+|[^\s\p{L}\p{N}_]/gu) ?? [];
  const a = cut(before);
  const b = cut(after);
  const whole = [{ type: 'del', text: String(before ?? '') }, { type: 'ins', text: String(after ?? '') }].filter((p) => p.text);
  if (!a.length || !b.length || a.length * b.length > 400000) return whole;
  const width = b.length + 1;
  const table = new Uint32Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i -= 1) {
    for (let j = b.length - 1; j >= 0; j -= 1) {
      table[i * width + j] = a[i] === b[j] ? table[(i + 1) * width + j + 1] + 1 : Math.max(table[(i + 1) * width + j], table[i * width + j + 1]);
    }
  }
  const out = [];
  const push = (type, text) => { const last = out[out.length - 1]; if (last && last.type === type) last.text += text; else out.push({ type, text }); };
  let i = 0; let j = 0; let shared = 0;
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) { push('same', a[i]); if (a[i].trim()) shared += 1; i += 1; j += 1; }
    else if (j >= b.length || (i < a.length && table[(i + 1) * width + j] >= table[i * width + j + 1])) { push('del', a[i]); i += 1; }
    else { push('ins', b[j]); j += 1; }
  }
  const solid = (list) => list.filter((t) => t.trim()).length;
  return shared * 2 < Math.max(solid(a), solid(b)) * 0.8 ? whole : out;
}

// ---------------------------------------------------------------------------------------------------------------------
// one store per address
// ---------------------------------------------------------------------------------------------------------------------

const stores = new Map();
let active = null;

class Store {
  constructor(key, { uri = '', proposal = '', endpoint = DEFAULT_ENDPOINT } = {}) {
    this.key = key; this.uri = uri; this.proposal = proposal; this.endpoint = endpoint;
    this.proposals = []; this.current = ''; this.error = ''; this.busy = false; this.loaded = false;
    this.listeners = new Set(); this.timer = 0; this.seen = '';
  }

  /** Every change of the proposals shown, in order. */
  get changes() { return this.proposals.flatMap((p) => p.changes ?? []); }

  get pending() { return this.changes.filter((c) => c.status === PENDING); }

  /** Pending and stale changes over one place (and, with `inside`, under it). */
  at(path, { inside = false } = {}) {
    return this.changes.filter((c) => WAITING.has(c.status) && c.op !== 'call' && (c.path === path || (inside && c.path.startsWith(`${path}/`))));
  }

  subscribe(fn) {
    this.listeners.add(fn);
    if (this.listeners.size === 1) { this.refresh(); this.poll(); }
    return () => { this.listeners.delete(fn); if (!this.listeners.size) { clearTimeout(this.timer); this.timer = 0; if (active === this) active = null; } };
  }

  poll() {
    clearTimeout(this.timer);
    this.timer = setTimeout(async () => { if (!this.listeners.size) return; if (!document.hidden) await this.refresh(); this.poll(); }, POLL_MS);
  }

  tell() { for (const fn of [...this.listeners]) fn(this); }

  async ask(path, body) {
    const res = await fetch(this.endpoint + path, { credentials: 'same-origin', method: body ? 'POST' : 'GET',
      headers: { Accept: 'application/json', 'X-Hoard-Request': '1', ...(body ? { 'Content-Type': 'application/json' } : {}) }, ...(body ? { body: JSON.stringify(body) } : {}) });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.error || `HTTP ${res.status}`), { code: data.code, data });
    return data;
  }

  async refresh() {
    try {
      const ids = this.proposal ? [this.proposal] : (await this.ask(`?uri=${encodeURIComponent(this.uri)}`)).proposals.map((p) => p.id);
      for (const p of this.proposals) if (p.fresh && !ids.includes(p.id)) ids.push(p.id);        // just closed here: still shown, with its undo
      const found = await Promise.all(ids.map((id) => this.ask(`/${encodeURIComponent(id)}`).catch((e) => (e.code === 'not_found' ? null : Promise.reject(e)))));
      const fresh = new Set(this.proposals.filter((p) => p.fresh).map((p) => p.id));
      const next = found.filter(Boolean).map((p) => ({ ...p, fresh: fresh.has(p.id) }));
      const seen = JSON.stringify(next);
      this.loaded = true;
      if (seen === this.seen && !this.error) return;
      this.seen = seen; this.proposals = next; this.error = '';
      if (this.pending.length && !active) active = this;
      if (this.current && !this.changes.some((c) => c.id === this.current)) this.current = '';
      this.tell();
    } catch (error) {
      if (!this.loaded) return;                     // an app without proposals, or closed: nothing to show
      if (!error.code) { this.error = 'offline'; this.tell(); }
    }
  }

  proposalOf(id) { return this.proposals.find((p) => (p.changes ?? []).some((c) => c.id === id)); }

  /** `keep` / `discard`: change ids, or 'all'. */
  async decide({ keep = [], discard = [] } = {}) {
    const by = new Map();
    const put = (list, key) => {
      if (list === 'all') for (const p of this.proposals) by.set(p.id, { ...(by.get(p.id) ?? {}), [key]: 'all' });
      else for (const id of [].concat(list)) { const p = this.proposalOf(id); if (p) { const e = by.get(p.id) ?? {}; (e[key] ??= []).push(id); by.set(p.id, e); } }
    };
    put(keep, 'keep'); put(discard, 'discard');
    return this.act([...by].map(([id, body]) => [`/${id}/decide`, body, id]));
  }

  /** The last decision, or that of one change. */
  async undo(change = '') {
    const p = change ? this.proposalOf(change) : this.proposals.find((x) => x.id === this.last) ?? this.proposals.find((x) => x.counts.kept + x.counts.discarded);
    return p ? this.act([[`/${p.id}/undo`, change ? { changes: [change] } : {}, p.id]]) : null;
  }

  async act(calls) {
    if (this.busy || !calls.length) return null;
    this.busy = true; this.error = ''; active = this; this.tell();
    const done = { kept: [], undone: [], failed: [], stale: [] };
    try {
      for (const [path, body, id] of calls) {
        const out = await this.ask(path, body);
        this.last = id;
        for (const p of this.proposals) if (p.id === id) p.fresh = true;
        done.kept.push(...(out.kept ?? []), ...(out.also_kept ?? []));
        done.undone.push(...(out.undone ?? []), ...(out.also_undone ?? []));
        done.failed.push(...(out.failed ?? []), ...(out.conflicts ?? []));
        done.stale.push(...(out.stale ?? []));
      }
      if (done.failed.length) this.error = done.failed[0].error || 'failed';
    } catch (error) { this.error = error.code ? error.message : 'offline'; }
    this.busy = false; this.seen = '';
    const shown = this.error;
    await this.refresh();
    if (shown) { this.error = shown; this.tell(); }
    if (done.kept.length || done.undone.length) document.dispatchEvent(new CustomEvent('hoard-proposal-applied', { detail: { uri: this.uri, ...done } }));
    return done;
  }

  select(id, { quiet = false } = {}) {
    active = this;
    if (this.current === id && !quiet) return;
    this.current = id;
    this.tell();
    const change = this.changes.find((c) => c.id === id);
    if (change && !quiet) document.dispatchEvent(new CustomEvent('hoard-proposal-select', { detail: { change, uri: change.uri } }));
  }

  /** The next (or previous) change that waits, starting from the current one. */
  step(by = 1) {
    const all = this.changes;
    const at = all.findIndex((c) => c.id === this.current);
    for (let k = 1; k <= all.length; k += 1) {
      const c = all[(((at < 0 && by < 0 ? 0 : at) + by * k) % all.length + all.length) % all.length];
      if (WAITING.has(c.status)) { this.select(c.id); return c; }
    }
    return null;
  }

  async settle(verb) {
    const change = this.changes.find((c) => c.id === this.current && WAITING.has(c.status));
    if (!change) { this.step(1); return; }
    const all = this.changes;
    const from = all.indexOf(change);
    const next = [...all.slice(from + 1), ...all.slice(0, from)].find((c) => c.status === PENDING);
    await this.decide({ [verb]: [change.id] });
    if (next && this.changes.some((c) => c.id === next.id && WAITING.has(c.status))) this.select(next.id);
  }
}

/** The shared store of an address (or of one proposal: `store('', { proposal })`). */
export function store(uri, { proposal = '', endpoint = DEFAULT_ENDPOINT } = {}) {
  const key = `${endpoint} ${proposal || uri}`;
  if (!stores.has(key)) stores.set(key, new Store(key, { uri, proposal, endpoint }));
  return stores.get(key);
}

function typing(event) {
  const el = event.composedPath?.()[0] ?? event.target;
  return el instanceof Element && (el.isContentEditable || !!el.closest('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"]'));
}

function onKey(event) {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.repeat || typing(event)) return;
  const s = active && active.listeners.size ? active : [...stores.values()].find((x) => x.listeners.size && x.pending.length);
  if (!s || !s.changes.length) return;
  const key = event.key.toLowerCase();
  const act = { j: () => s.step(1), k: () => s.step(-1), a: () => s.settle('keep'), x: () => s.settle('discard'), z: () => s.undo() }[key];
  if (!act || (key !== 'z' && !s.changes.some((c) => WAITING.has(c.status)))) return;
  event.preventDefault();
  act();
}

// ---------------------------------------------------------------------------------------------------------------------
// painting
// ---------------------------------------------------------------------------------------------------------------------

const h = (tag, props = {}, ...children) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v); else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== ''));
  return el;
};

function langOf(node) {
  const value = String(node?.getAttribute?.('lang') || node?.closest?.('[lang]')?.getAttribute('lang') || document.documentElement.lang || navigator.language || 'en');
  return value.toLowerCase().startsWith('es') ? 'es' : 'en';
}

const sheets = new Map();
/** The style of a root, once and as a constructed sheet: a page whose policy takes no inline styles shows it too. */
function dress(root, css) {
  if (!sheets.has(css)) { const made = new CSSStyleSheet(); made.replaceSync(css); sheets.set(css, made); }
  if (!root.adoptedStyleSheets.includes(sheets.get(css))) root.adoptedStyleSheets = [...root.adoptedStyleSheets, sheets.get(css)];
}

const pieces = (list) => list.map((p) => (p.type === 'same' ? p.text : h(p.type, {}, p.text)));

/** A value as short lines of text: what a person recognises of an item, not its JSON. */
function lines(value, t, depth = 0) {
  if (value === null || value === undefined || value === '') return [];
  if (typeof value === 'boolean') return [value ? t.yes : t.no];
  if (typeof value !== 'object') return [String(value)];
  if (value.$blob) return [value.name || value.mime || String(value.$blob).slice(0, 12)];
  if (Array.isArray(value)) return value.flatMap((v) => lines(v, t, depth + 1));
  return Object.entries(value).filter(([k]) => !/^(id|.*_id|kind|type|layout|status)$/.test(k)).flatMap(([, v]) => lines(v, t, depth + 1));
}

/** The before and after of a change as nodes. */
function body(change, t) {
  const custom = api.describe;
  const show = (value) => {
    const own = custom ? custom(value, change) : null;
    if (own instanceof Node) return [own];
    const text = own ?? lines(value, t).join('\n');
    return [text || h('i', {}, t.empty)];
  };
  if (change.op === 'call') return h('div', { class: 'value' }, h('span', { class: 'tag' }, t.runs));
  if (change.op === 'insert') return h('div', { class: 'value' }, h('ins', {}, ...show(change.after)));
  if (change.op === 'delete') return h('div', { class: 'value' }, h('del', {}, ...show(change.before)));
  if (change.path.endsWith('/@after')) return h('div', { class: 'value' }, h('span', { class: 'tag' }, t.moves));
  const own = custom && [change.before, change.after].some((v) => (custom(v, change) ?? null) !== null);
  const before = own ? null : lines(change.before, t).join('\n');
  const after = own ? null : lines(change.after, t).join('\n');
  if (before !== null && before && after) return h('div', { class: 'value' }, ...pieces(words(before, after)));
  return h('div', { class: 'value' }, h('del', {}, ...show(change.before)), ' ', h('ins', {}, ...show(change.after)));
}

const BASE = `
:host{all:initial;font:13px/1.5 var(--hoard-font-sans,system-ui,sans-serif);color:var(--hoard-text,CanvasText)}
:host([hidden]){display:none}
*{box-sizing:border-box}
ins{text-decoration:none;background:color-mix(in srgb,var(--hoard-success,#4a9e6d) 24%,transparent);box-decoration-break:clone;-webkit-box-decoration-break:clone}
del{color:var(--hoard-text-muted,var(--hoard-muted,GrayText));text-decoration:line-through;text-decoration-thickness:1px}
button{font:inherit;color:inherit;background:none;border:1px solid var(--hoard-border,color-mix(in srgb,currentColor 28%,transparent));
  border-radius:var(--hoard-radius-sm,4px);padding:2px 9px;margin:0;cursor:pointer;min-height:26px}
button:hover:not(:disabled){border-color:currentColor}
button:disabled{opacity:.5;cursor:default}
button.main{border-color:var(--hoard-accent,currentColor)}
button.plain{border-color:transparent;padding:2px 6px}
button:focus-visible{outline:2px solid var(--hoard-accent,Highlight);outline-offset:1px}
.value{white-space:pre-wrap;overflow-wrap:anywhere}
.value i,.tag,.why,.meta,.state{color:var(--hoard-text-muted,var(--hoard-muted,GrayText))}
.value i{font-style:normal}
.row{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
.error{color:var(--hoard-danger,#c4463a)}
`;

const PANEL = `${BASE}
:host{display:block}
section{border-top:1px solid var(--hoard-border,color-mix(in srgb,currentColor 24%,transparent));padding:10px 0}
header{display:flex;gap:12px;align-items:baseline;justify-content:space-between;flex-wrap:wrap}
h2{font:inherit;font-weight:600;margin:0}
.asked{margin:2px 0 8px;max-width:72ch}
ol{list-style:none;margin:0;padding:0}
li{border-top:1px solid var(--hoard-border,color-mix(in srgb,currentColor 16%,transparent));padding:8px 0 8px 10px;border-left:2px solid transparent}
li[aria-current="true"]{border-left-color:var(--hoard-accent,currentColor)}
li .where{display:flex;gap:10px;justify-content:space-between;align-items:baseline}
li .where button{border:0;padding:0;min-height:0;text-align:left;font-weight:600}
li .value{max-height:16em;overflow:auto;margin:3px 0;max-width:80ch}
li .why{margin:0 0 6px;max-width:72ch}
li.done{padding-top:4px;padding-bottom:4px}
li.done .where button{font-weight:400}
`;

function buttons(s, change, t, { small = false } = {}) {
  const stop = (fn) => (event) => { event.stopPropagation(); fn(); };
  if (!WAITING.has(change.status)) {
    return h('button', { type: 'button', class: 'plain', disabled: s.busy || !change.undoable, onclick: stop(() => s.undo(change.id)) }, t.undo);
  }
  return h('span', { class: 'row' },
    change.status === PENDING ? h('button', { type: 'button', class: 'main', disabled: s.busy, title: small ? 'A' : null, onclick: stop(() => s.decide({ keep: [change.id] })) }, t.keep) : null,
    h('button', { type: 'button', disabled: s.busy, title: small ? 'X' : null, onclick: stop(() => s.decide({ discard: [change.id] })) }, t.discard));
}

function problem(s, t) {
  return s.error ? h('p', { class: 'error', role: 'alert' }, s.error === 'offline' ? t.offline : `${t.failed}: ${s.error}`) : null;
}

const Base = globalThis.HTMLElement ?? class {};

/** The brief panels, painted again when what the page marks in place changes. */
const marksChanged = new Set();
const inPlace = (s, change) => [...watches.values()].some((w) => w.store === s && [...w.marked].some((el) => w.of(el).includes(change)));

class Panel extends Base {
  static get observedAttributes() { return ['uri', 'proposal', 'endpoint', 'lang', 'brief']; }

  connectedCallback() { if (!this.shadowRoot) this.attachShadow({ mode: 'open' }); this.bind(); }

  disconnectedCallback() { this.off?.(); this.off = null; marksChanged.delete(this); }

  attributeChangedCallback() { if (this.isConnected && this.shadowRoot) this.bind(); }

  bind() {
    this.off?.();
    const uri = this.getAttribute('uri') || '';
    const proposal = this.getAttribute('proposal') || '';
    this.off = null; this.shadowRoot.replaceChildren();
    if (!uri && !proposal) return;
    this.store = store(uri, { proposal, endpoint: this.getAttribute('endpoint') || DEFAULT_ENDPOINT });
    this.off = this.store.subscribe(() => this.paint());
    if (this.hasAttribute('brief')) marksChanged.add(this); else marksChanged.delete(this);
    this.paint();
  }

  paint() {
    const s = this.store;
    const t = TEXT[langOf(this)];
    const root = this.shadowRoot;
    const focus = root.activeElement?.dataset?.key;
    const scroll = root.querySelector('ol')?.scrollTop ?? 0;
    const shown = s.proposals.filter((p) => p.changes.length && (p.status === 'open' || p.status === 'ready' || p.fresh));
    this.toggleAttribute('data-empty', !shown.length);
    dress(root, PANEL);
    root.replaceChildren(...shown.map((p) => this.one(s, p, t)));
    if (scroll) root.querySelector('ol').scrollTop = scroll;
    if (focus) root.querySelector(`[data-key="${CSS.escape(focus)}"]`)?.focus();
    if (this.was !== s.current && s.current) root.querySelector('li[aria-current="true"]')?.scrollIntoView({ block: 'nearest' });
    this.was = s.current;
  }

  one(s, p, t) {
    const c = p.counts;
    const ids = p.changes.filter((x) => x.status === PENDING).map((x) => x.id);
    const brief = this.hasAttribute('brief');
    const placed = brief ? p.changes.filter((x) => WAITING.has(x.status) && inPlace(s, x)) : [];
    const listed = brief ? p.changes.filter((x) => WAITING.has(x.status) && !placed.includes(x)) : p.changes;
    return h('section', { 'aria-label': t.title },
      h('header', {},
        h('h2', {}, p.agent ? t.by(p.agent) : t.title),
        h('span', { class: 'row' },
          h('span', { class: 'meta', role: 'status' }, p.status === 'open' ? `${t.working}. ` : '', c.pending ? t.left(c.pending, c.total) : t.none(c.total)),
          placed.length ? h('button', { type: 'button', 'data-key': `${p.id}next`, class: 'plain', title: 'J', onclick: () => s.step(1) }, t.next) : null,
          ids.length > 1 ? h('button', { type: 'button', 'data-key': `${p.id}keep`, class: 'main', disabled: s.busy, onclick: () => s.decide({ keep: ids }) }, t.keepAll) : null,
          ids.length > 1 ? h('button', { type: 'button', 'data-key': `${p.id}discard`, disabled: s.busy, onclick: () => s.decide({ discard: ids }) }, t.discardAll) : null,
          c.kept + c.discarded ? h('button', { type: 'button', 'data-key': `${p.id}undo`, class: 'plain', disabled: s.busy, onclick: () => s.act([[`/${p.id}/undo`, {}, p.id]]) }, t.undo) : null)),
      p.summary || p.request ? h('p', { class: 'asked' }, p.summary || p.request) : null,
      problem(s, t),
      listed.length ? h('ol', {}, ...listed.map((x) => this.item(s, x, t))) : null);
  }

  item(s, change, t) {
    const waits = WAITING.has(change.status);
    const state = { kept: t.kept, discarded: t.discarded, stale: t.stale }[change.status];
    const tag = change.op === 'insert' ? t.newItem : change.op === 'delete' ? t.gone : '';
    return h('li', { class: waits ? '' : 'done', 'aria-current': String(s.current === change.id), 'data-change': change.id, onclick: () => s.select(change.id) },
      h('div', { class: 'where' },
        h('button', { type: 'button', 'data-key': change.id, onclick: (e) => { e.stopPropagation(); s.current = ''; s.select(change.id); } }, change.label || change.path, tag ? `. ${tag}` : ''),
        waits && change.status !== 'stale' ? null : h('span', { class: 'row' }, h('span', { class: 'state' }, state), waits ? null : buttons(s, change, t))),
      waits ? body(change, t) : null,
      change.status === 'stale' ? h('p', { class: 'why' }, t.why[change.stale_reason] ?? t.stale,
        change.current !== null && change.stale_reason === 'changed' ? `. ${t.now}: ${lines(change.current, t).join(' ').slice(0, 200)}` : '') : null,
      waits && change.reason ? h('p', { class: 'why' }, change.reason) : null,
      waits ? buttons(s, change, t) : null);
  }
}

const INLINE = `${BASE}
:host{display:inline;font:inherit;color:inherit;line-height:inherit}
.text{white-space:pre-wrap}
.change{border-radius:2px;cursor:pointer}
.change[aria-current="true"]{outline:1px solid var(--hoard-accent,currentColor);outline-offset:1px}
.acts{display:inline-flex;gap:3px;margin:0 4px;vertical-align:baseline;font:12px/1.2 var(--hoard-font-sans,system-ui,sans-serif)}
.acts button{min-height:22px;padding:1px 7px;font-size:12px}
`;

class Inline extends Base {
  static get observedAttributes() { return ['uri', 'path', 'text', 'endpoint', 'lang']; }

  connectedCallback() {
    if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
    this.watcher ??= new MutationObserver(() => this.paint());
    this.watcher.observe(this, { childList: true, characterData: true, subtree: true });
    this.bind();
  }

  disconnectedCallback() { this.off?.(); this.off = null; this.watcher?.disconnect(); }

  attributeChangedCallback(name) { if (this.isConnected && this.shadowRoot) { if (name === 'text' || name === 'path') this.paint(); else this.bind(); } }

  bind() {
    this.off?.();
    this.store = store(this.getAttribute('uri') || '', { endpoint: this.getAttribute('endpoint') || DEFAULT_ENDPOINT });
    this.off = this.store.subscribe(() => this.paint());
    this.paint();
  }

  paint() {
    const s = this.store;
    if (!s) return;
    const t = TEXT[langOf(this)];
    const text = this.getAttribute('text') ?? this.textContent;
    const list = segments(text, s.at(this.getAttribute('path') || ''));
    const out = [];
    for (let i = 0; i < list.length; i += 1) {
      const p = list[i];
      if (!p.change) { out.push(p.text); continue; }
      const change = p.change;
      const pair = p.type === 'del' && list[i + 1]?.change === change;
      if (pair) i += 1;
      const shown = pair ? pieces(words(p.text, list[i].text)) : [h(p.type, {}, p.text)];
      out.push(h('span', { class: 'change', 'aria-current': String(s.current === change.id), 'data-change': change.id, title: change.reason || null, onclick: () => s.select(change.id) }, ...shown),
        h('span', { class: 'acts' }, buttons(s, change, t, { small: true })));
    }
    this.toggleAttribute('data-marked', list.some((p) => p.change));
    dress(this.shadowRoot, INLINE);
    this.shadowRoot.replaceChildren(h('span', { class: 'text' }, ...out));
    if (this.was !== s.current) this.shadowRoot.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'nearest' });
    this.was = s.current;
  }
}

// ---------------------------------------------------------------------------------------------------------------------
// marks beside elements that are not ours
// ---------------------------------------------------------------------------------------------------------------------

const MARKS = `
[data-proposal-mark]{outline:1px dashed var(--hoard-accent,currentColor)!important;outline-offset:2px}
[data-proposal-mark="stale"]{outline-style:dotted!important}
[data-proposal-mark][data-proposal-current]{outline-style:solid!important}
::highlight(hoard-proposal-del){text-decoration:line-through;background-color:color-mix(in srgb,var(--hoard-warning,#d4a843) 30%,transparent)}
`;
const NOTE = `${BASE}
:host{position:absolute;z-index:2147482000;top:0;left:0;width:0;height:0}
.note{position:absolute;width:max-content;max-width:min(420px,calc(100vw - 24px));padding:8px 10px;color:var(--hoard-text,CanvasText);
  background:var(--hoard-elevated,var(--hoard-surface,Canvas));border:1px solid var(--hoard-accent,currentColor);border-radius:var(--hoard-radius-sm,4px)}
.note .value{max-height:11em;overflow:auto}
.note .why{margin:4px 0}
.note .row{margin-top:6px}
.where{font-weight:600}
`;

/** The whole path of an element: `data-proposal-path`, or its own piece under the nearest marked parent when it starts with "./". */
function pathOf(el) {
  const own = el.getAttribute('data-proposal-path') || '';
  if (!own.startsWith('./')) return own;
  const parent = el.parentElement?.closest('[data-proposal-path]');
  return `${parent ? pathOf(parent) : ''}/${own.slice(2)}`;
}

/** The thing an element is part of: `data-proposal-uri` on it or above it (a list of things in one page), or the watched one. */
const thingOf = (el, uri) => el.closest('[data-proposal-uri]')?.getAttribute('data-proposal-uri') || uri;

class Watch {
  constructor(root, { uri, endpoint = DEFAULT_ENDPOINT, lang = '' }) {
    this.root = root; this.lang = lang; this.store = store(uri, { endpoint }); this.marked = new Set();
    dress(document, MARKS);
    this.host = h('div', { 'data-hoard-links': 'off' });
    this.host.attachShadow({ mode: 'open' });
    document.body.append(this.host);
    this.move = () => { cancelAnimationFrame(this.frame); this.frame = requestAnimationFrame(() => this.place()); };
    this.enter = (e) => { const el = e.target.closest?.('[data-proposal-mark]'); if (el && root.contains(el)) { const c = this.of(el)[0]; if (c && !this.of(el).some((x) => x.id === this.store.current)) this.store.select(c.id, { quiet: true }); } };
    root.addEventListener('focusin', this.enter); root.addEventListener('click', this.enter);
    addEventListener('scroll', this.move, true); addEventListener('resize', this.move);
    this.observer = new MutationObserver(() => { clearTimeout(this.soon); this.soon = setTimeout(() => this.paint(), 60); });
    this.observer.observe(root, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['data-proposal-path', 'data-proposal-uri'] });
    this.off = this.store.subscribe(() => this.paint());
    this.paint();
  }

  disconnect() {
    this.off(); this.observer.disconnect(); this.host.remove(); clearTimeout(this.soon);
    removeEventListener('scroll', this.move, true); removeEventListener('resize', this.move);
    this.root.removeEventListener('focusin', this.enter); this.root.removeEventListener('click', this.enter);
    for (const el of this.marked) { el.removeAttribute('data-proposal-mark'); el.removeAttribute('data-proposal-current'); }
    watches.delete(this.root); drawRanges();
  }

  /** The changes an element shows: those of its place, the item that goes in behind it, and those inside it that no element of its own shows. */
  of(el) {
    const path = pathOf(el);
    if (!path) return [];
    const thing = thingOf(el, this.store.uri);
    const inner = new Set([...el.querySelectorAll('[data-proposal-path]')].map(pathOf));
    const covered = (p) => [...inner].some((i) => p === i || p.startsWith(`${i}/`));
    return this.store.changes.filter((c) => {
      if (!WAITING.has(c.status) || c.op === 'call' || (thing && c.uri !== thing)) return false;
      if (path === '*') return !covered(c.path);
      if (c.path === path || c.path === `${path}/@after`) return true;
      if (c.op === 'insert') {
        const list = c.path.slice(0, c.path.lastIndexOf('/'));
        const after = c.position?.after;
        if (after !== null && after !== undefined && path === `${list}/${String(after).replaceAll('%', '%25').replaceAll('/', '%2F')}`) return true;
        return path === list && !covered(`${list}/${after}`);
      }
      return c.path.startsWith(`${path}/`) && !covered(c.path);
    });
  }

  paint() {
    const now = new Set();
    this.ranges = [];
    for (const el of this.root.querySelectorAll('[data-proposal-path]')) {
      const found = this.of(el);
      if (!found.length) continue;
      now.add(el);
      const state = found.some((c) => c.status === PENDING) ? 'pending' : 'stale';
      if (el.getAttribute('data-proposal-mark') !== state) el.setAttribute('data-proposal-mark', state);
      el.toggleAttribute('data-proposal-current', found.some((c) => c.id === this.store.current));
      for (const c of found) if (c.anchor && c.status === PENDING && !('value' in el)) this.range(el, c);
    }
    for (const el of this.marked) if (!now.has(el)) { el.removeAttribute('data-proposal-mark'); el.removeAttribute('data-proposal-current'); }
    this.marked = now;
    const shows = [...now].map(pathOf).join('\n');
    if (shows !== this.shows) { this.shows = shows; for (const panel of [...marksChanged]) if (panel.store === this.store) panel.paint(); }
    drawRanges();
    this.note();
  }

  /** Underline the quoted words in rendered text (CSS highlights: the page's nodes are not touched). */
  range(el, change) {
    if (!globalThis.CSS?.highlights || !change.anchor.quote) return;
    const nodes = [];
    let text = '';
    const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) { nodes.push([text.length, walker.currentNode]); text += walker.currentNode.data; }
    const spot = locate(text, change.anchor);
    if (spot.why) return;
    const at = (pos, end) => { let hit = nodes[0]; for (const n of nodes) if (n[0] < pos || (n[0] === pos && !end)) hit = n; return [hit[1], pos - hit[0]]; };
    const range = new Range();
    try { range.setStart(...at(spot.start, false)); range.setEnd(...at(spot.end, true)); this.ranges.push(range); } catch { /* the text moved meanwhile */ }
  }

  note() {
    const s = this.store;
    const change = s.changes.find((c) => c.id === s.current && WAITING.has(c.status));
    this.at = change ? [...this.marked].filter((el) => this.of(el).includes(change)).sort((a, b) => pathOf(b).length - pathOf(a).length)[0] : null;
    if (!this.at) { this.host.shadowRoot.replaceChildren(); return; }
    const t = TEXT[this.lang || langOf(this.at)];
    const more = this.of(this.at).filter((c) => c.id !== change.id).length;
    dress(this.host.shadowRoot, NOTE);
    this.host.shadowRoot.replaceChildren(h('div', { class: 'note', role: 'group', 'aria-label': t.title },
      h('div', { class: 'where' }, change.label || change.path, change.op === 'insert' ? `. ${t.newItem}` : change.op === 'delete' ? `. ${t.gone}` : ''),
      body(change, t),
      change.status === 'stale' ? h('p', { class: 'why' }, t.why[change.stale_reason] ?? t.stale) : null,
      change.reason ? h('p', { class: 'why' }, change.reason) : null, problem(s, t),
      h('div', { class: 'row' }, buttons(s, change, t, { small: true }), more ? h('button', { type: 'button', class: 'plain', onclick: () => s.step(1) }, t.and(more)) : null)));
    if (this.was !== change.id) this.at.scrollIntoView({ block: 'nearest' });
    this.was = change.id;
    this.place();
  }

  place() {
    const note = this.host.shadowRoot.querySelector('.note');
    if (!note || !this.at?.isConnected) return;
    const r = this.at.getBoundingClientRect();
    const w = note.offsetWidth; const tall = note.offsetHeight;
    const beside = r.right + 8 + w <= innerWidth - 8;
    const left = beside ? r.right + 8 : Math.max(8, Math.min(r.left, innerWidth - w - 8));
    let top = beside ? r.top : r.bottom + 6;
    if (top + tall > innerHeight - 8) top = beside ? Math.max(8, innerHeight - tall - 8) : Math.max(8, r.top - tall - 6);
    note.style.left = `${left + scrollX}px`; note.style.top = `${top + scrollY}px`;
    note.style.visibility = r.bottom < 0 || r.top > innerHeight ? 'hidden' : '';
  }
}

const watches = new Map();

function drawRanges() {
  if (!globalThis.CSS?.highlights || typeof Highlight === 'undefined') return;
  const all = [...watches.values()].flatMap((w) => w.ranges ?? []);
  if (all.length) CSS.highlights.set('hoard-proposal-del', new Highlight(...all)); else CSS.highlights.delete('hoard-proposal-del');
}

/** Mark the changes of `uri` on every `[data-proposal-path]` under `root`. The same root gives back the same handle; `disconnect()` stops it. */
export function watch(root, options = {}) {
  const had = watches.get(root);
  if (had && had.store === store(options.uri, options)) return had;
  had?.disconnect();
  const made = new Watch(root, options);
  watches.set(root, made);
  return made;
}

const api = { version: VERSION, store, watch, segments, words, locate, describe: null };
export default api;

if (typeof window !== 'undefined' && typeof customElements !== 'undefined') {
  if (!window.hoardProposals) {
    window.hoardProposals = api;
    document.addEventListener('keydown', onKey);
    addEventListener('focus', () => { for (const s of stores.values()) if (s.listeners.size) s.refresh(); });
  }
  if (!customElements.get('hoard-proposal')) customElements.define('hoard-proposal', Panel);
  if (!customElements.get('hoard-proposal-text')) customElements.define('hoard-proposal-text', Inline);
}
"""
