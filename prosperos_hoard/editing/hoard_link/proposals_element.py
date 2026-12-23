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
  "description": "Keep or discard changes when the person says which ones. Keeping writes them. why: their own words, if they gave a reason; alone it is the reason of the last decision.\nConservar o descartar cambios.",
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
    "why": {
     "type": "string",
     "maxLength": 400,
     "description": "The reason they gave, in their words."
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
 },
 "proposal_document": {
  "description": "Read a thing as its changes address it: its tables (lists whose rows have an id, with path and columns) and, if it is short, the whole document. With path, the rows of that table or the value there. Call it before proposal_add to know the places. uri is {kinds}.\nLeer una cosa con sus sitios y sus tablas.",
  "readOnly": true,
  "inputSchema": {
   "type": "object",
   "required": [
    "uri"
   ],
   "properties": {
    "uri": {
     "type": "string",
     "description": "The thing."
    },
    "path": {
     "type": "string",
     "description": "A table (\"rows\") or any place (\"slides/01KB/title\"). Empty: the outline."
    },
    "offset": {
     "type": "integer",
     "minimum": 0,
     "description": "First row."
    },
    "limit": {
     "type": "integer",
     "minimum": 1,
     "maximum": 1000,
     "description": "Rows, 200 by default."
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
// its place, those of other things folded, and a button goes through the others. <hoard-proposal-text>: a text with what goes struck through and what comes beside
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
    keep: 'Conservar', discard: 'Descartar', keepAll: 'Conservar todo', discardAll: 'Descartar todo', undo: 'Deshacer', elsewhere: (n) => `En otros sitios: ${n}`,
    sayWhy: 'Decir por qué', because: 'Por qué no', save: 'Guardar',
    kept: 'Conservado', discarded: 'Descartado', stale: 'Caducado', now: 'Ahora', newItem: 'Se añade', gone: 'Se quita', empty: 'vacío', first: 'al principio',
    behind: 'detrás de', moves: 'Cambia de sitio', runs: 'Se hará al conservarlo', next: 'Siguiente', previous: 'Anterior', close: 'Cerrar', and: (n) => `y ${n} más`, compare: 'Comparar', proposed: 'Propuesto',
    why: { changed: 'Lo cambiaste después de la propuesta', gone: 'Ya no existe', ambiguous: 'El texto aparece en varios sitios', already: 'Ya está así',
      dependency: 'Depende de un cambio que ya no encaja' },
    failed: 'No se pudo aplicar', notKept: 'La app no ha guardado este cambio: esa parte no la guarda.', offline: 'La app no responde. No se ha cambiado nada.', yes: 'sí', no: 'no',
  },
  en: {
    title: 'Proposed changes', by: (a) => `Proposed by ${a}`, left: (n, t) => `${n} of ${t} left`,
    none: (t) => (t === 1 ? 'The change is decided' : `All ${t} changes are decided`), working: 'Still adding changes',
    keep: 'Keep', discard: 'Discard', keepAll: 'Keep all', discardAll: 'Discard all', undo: 'Undo', elsewhere: (n) => `Elsewhere: ${n}`,
    sayWhy: 'Say why', because: 'Why not', save: 'Save',
    kept: 'Kept', discarded: 'Discarded', stale: 'Out of date', now: 'Now', newItem: 'Added', gone: 'Removed', empty: 'empty', first: 'first',
    behind: 'after', moves: 'Moves', runs: 'Runs when you keep it', next: 'Next', previous: 'Previous', close: 'Close', and: (n) => `and ${n} more`, compare: 'Compare', proposed: 'Proposed',
    why: { changed: 'You changed it after the proposal', gone: 'It no longer exists', ambiguous: 'The text is in several places', already: 'It is already so',
      dependency: 'It depends on a change that no longer fits' },
    failed: 'It could not be applied', notKept: 'The app did not keep this change: it does not store that part.', offline: 'The app is not answering. Nothing was changed.', yes: 'yes', no: 'no',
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
/** How things move (motion.js), asked for with the first change there is to show. Without it the page changes all the same. */
let M = null; let moving = null;
const motion = () => (moving ??= import(new URL('motion.js', import.meta.url).href).then((m) => { M = m; }, () => {}));
/** How long what has just been decided is still told: the text it leaves cools down in half a second. */
const TOLD = 520;

class Store {
  constructor(key, { uri = '', proposal = '', endpoint = DEFAULT_ENDPOINT } = {}) {
    this.key = key; this.uri = uri; this.proposal = proposal; this.endpoint = endpoint;
    this.proposals = []; this.current = ''; this.error = ''; this.busy = false; this.loaded = false;
    this.listeners = new Set(); this.timer = 0; this.seen = '';
    this.just = new Map(); this.waiting = 0; this.turn = 0; this.line = Promise.resolve(); this.batches = [];      // what was decided a moment ago, and what is still on its way to the app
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
    if (this.waiting) return;                       // the app is behind what the page already shows
    const turn = this.turn;
    try {
      const ids = this.proposal ? [this.proposal] : (await this.ask(`?uri=${encodeURIComponent(this.uri)}`)).proposals.map((p) => p.id);
      for (const p of this.proposals) if (p.fresh && !ids.includes(p.id)) ids.push(p.id);        // just closed here: still shown, with its undo
      const found = await Promise.all(ids.map((id) => this.ask(`/${encodeURIComponent(id)}`).catch((e) => (e.code === 'not_found' ? null : Promise.reject(e)))));
      if (turn !== this.turn) return;               // decided something meanwhile: that answer is old
      const fresh = new Set(this.proposals.filter((p) => p.fresh).map((p) => p.id));
      const next = found.filter(Boolean).map((p) => ({ ...p, fresh: fresh.has(p.id) }));
      const seen = JSON.stringify(next);
      this.loaded = true;
      if (seen === this.seen && !this.error) return;
      this.seen = seen; this.proposals = next; this.error = '';
      if (this.pending.length) { motion(); if (!active) active = this; }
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
    const by = new Map(); const hopes = [];
    const put = (list, key) => {
      const status = key === 'keep' ? 'kept' : 'discarded';
      if (list === 'all') { for (const p of this.proposals) { by.set(p.id, { ...(by.get(p.id) ?? {}), [key]: 'all' }); hopes.push(...p.changes.filter((c) => c.status === PENDING).map((c) => [c.id, status])); } } else
        for (const id of [].concat(list)) { const p = this.proposalOf(id); if (p) { const e = by.get(p.id) ?? {}; (e[key] ??= []).push(id); by.set(p.id, e); hopes.push([id, status]); } }
    };
    put(keep, 'keep'); put(discard, 'discard');
    if (hopes.length) this.batches.push(hopes.map(([id]) => id));
    return this.act([...by].map(([id, body]) => [`/${id}/decide`, body, id]), hopes);
  }

  /** Only some of a change: `value`, the mix of what was chosen inside it, takes its place and is kept. */
  async part(change, value) {
    const p = this.proposalOf(change.id);
    if (!p || this.busy) return null;
    const item = { uri: change.uri, path: change.path, label: change.label, after: value, reason: change.reason, split: false, ...(change.anchor ? { anchor: change.anchor } : {}) };
    try {
      const out = await this.ask(`/${p.id}/changes`, { changes: [item] });
      const made = (out.changes ?? []).map((c) => c.id);
      if (!made.length) return this.decide({ discard: [change.id] });
      return await this.act([[`/${p.id}/decide`, { keep: made }, p.id]]);
    } catch (error) { this.error = error.code ? error.message : 'offline'; this.tell(); return null; }
  }

  /** The last decision, or that of one change. */
  async undo(change = '', of = null) {
    const p = of ?? (change ? this.proposalOf(change) : null) ?? this.proposals.find((x) => x.id === this.last) ?? this.proposals.find((x) => x.counts.kept + x.counts.discarded);
    const back = change ? [change] : this.batches.pop() ?? [];
    if (back.length && this.current) this.current = back[0];            // on to what has just come back
    return p ? this.act([[`/${p.id}/undo`, change ? { changes: [change] } : {}, p.id]], back.map((id) => [id, PENDING])) : null;
  }

  /** Why something was discarded, in the person's words: the next agent reads it. */
  async explain(id, why) {
    const p = this.proposalOf(id);
    this.explaining = ''; this.draft = '';
    if (p && why.trim()) {
      try { await this.ask(`/${p.id}/why`, { why, changes: [id] }); const c = this.changes.find((x) => x.id === id); if (c) c.why = why; } catch (error) { this.error = error.code ? error.message : 'offline'; }
    }
    this.tell();
  }

  /** A decision shows on the page at once and is sent in its turn, so A, A, A decides three without waiting for anybody. What
   *  the app does not take comes back with its reason. A call is different: it is done when the app says so. */
  act(calls, hopes = []) {
    if (!calls.length) return Promise.resolve(null);
    active = this; this.error = ''; const at = Date.now(); const before = [];
    for (const [id, status] of hopes) {
      const c = this.changes.find((x) => x.id === id); if (!c || c.status === status) continue;
      if (c.op === 'call' && status !== PENDING) { c.running = true; continue; }
      const p = this.proposalOf(id); this.last = p.id; p.fresh = true; before.push([c, p, c.status]); this.just.set(id, { how: { kept: 'keep', discarded: 'discard' }[status] ?? 'undo', was: c.status, at });
      p.counts[c.status] = Math.max(0, (p.counts[c.status] ?? 0) - 1); p.counts[status] = (p.counts[status] ?? 0) + 1; c.status = status; c.undoable = status !== PENDING;
    }
    this.waiting += 1; this.turn += 1; this.busy = true; this.tell();
    const out = this.line.then(() => this.send(calls, before)); this.line = out.catch(() => {});
    return out;
  }

  async send(calls, before = []) {
    const done = { kept: [], undone: [], failed: [], stale: [] }; let wrong = '';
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
      if (done.failed.length) wrong = done.failed[0].code === 'not_kept' ? 'not_kept' : done.failed[0].error || 'failed';
    } catch (error) { wrong = error.code ? error.message : 'offline'; }
    this.waiting -= 1; this.seen = '';
    if (wrong) for (const [c, p, was] of before) { this.just.delete(c.id); if (c.status !== was) { p.counts[c.status] -= 1; p.counts[was] = (p.counts[was] ?? 0) + 1; c.status = was; } }      // it did not go through: it is as it was
    for (const p of this.proposals) for (const c of p.changes) delete c.running;
    if (!this.waiting) { this.busy = false; await this.refresh(); }
    if (wrong) this.error = wrong;
    if (wrong || this.waiting) this.tell();
    if (done.kept.length || done.undone.length) document.dispatchEvent(new CustomEvent('hoard-proposal-applied', { detail: { uri: this.uri, ...done } }));
    return done;
  }

  /** What is still being told of a change: how it was decided, for the half second it lasts; and that it was kept, until the app has written it. */
  told(id) { const x = this.just.get(id); const age = x ? Date.now() - x.at : Infinity; return age < TOLD || (age < 20000 && x.how === 'keep' && !x.written) ? x : null; }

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
    const done = this.decide({ [verb]: [change.id] });
    if (next) this.select(next.id);                 // on to the next one now: the answer comes later
    await done;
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
  return Object.entries(value).filter(([k, v]) => !/^(id|.*_id|kind|type|layout|status)$/.test(k) && typeof v !== 'boolean').flatMap(([, v]) => lines(v, t, depth + 1));
}

/** What two columns of words tell badly: pictures and solids in files, items and tables, long texts. The page's comparer takes them (docs/commons/compare.md). */
function weighty(change) {
  const { before, after } = change;
  if (change.op !== 'set' || before === null || after === null || before === undefined || after === undefined || change.path.endsWith('/@after')) return '';
  if (before.$blob || after.$blob) return before.$blob && after.$blob && fileKind(before) && fileKind(before) === fileKind(after) ? 'file' : '';
  if (typeof before === 'object' && typeof after === 'object') return 'data';
  return typeof before === 'string' && typeof after === 'string' && before.length + after.length > 700 ? 'text' : '';
}
const SOLID = /\.(stl|obj|glb|3mf)$/i;
const fileKind = (value) => (/^image\//.test(value.mime || '') ? 'image' : SOLID.test(value.name || '') ? 'mesh' : '');
const fileBlock = (value, s) => ({ as: fileKind(value), src: `${s.endpoint}/blob/${value.$blob}?mime=${encodeURIComponent(value.mime || '')}`, alt: value.name || '', ...(fileKind(value) === 'mesh' ? { format: SOLID.exec(value.name)[1].toLowerCase() } : {}) });
const comparer = () => window.hoardGestures?.compare;
const sideOf = (value, change, s) => (weighty(change) === 'file' ? fileBlock(value, s) : value);

/** The two versions of a change in a window; of what still waits, only some of it can be kept. */
function openCompare(s, change, t, from) {
  const mixes = change.status === PENDING && weighty(change) !== 'file';
  comparer()(sideOf(change.before, change, s), sideOf(change.after, change, s), { title: change.label || change.path, labels: [t.now, t.proposed], from,
    ...(mixes ? { apply: (merged, chosen) => (chosen.discarded.length ? s.part(change, merged) : s.decide({ keep: [change.id] })) } : {}) });
}

const glances = new Map();       // change id → what the comparer said of it, once
/** The changes inside a weighty one, one per line, or nothing while they are being told. */
function glanced(s, change, t, lang) {
  const kind = weighty(change);
  if (!kind || !comparer()?.glance) return null;
  if (kind === 'file') {
    if (!glances.has(change.id)) {
      const node = document.createElement('hoard-compare');
      node.setAttribute('bare', ''); node.setAttribute('lang', lang); node.data = { before: fileBlock(change.before, s), after: fileBlock(change.after, s) };
      glances.set(change.id, node);
    }
    return h('div', { class: 'value file' }, glances.get(change.id));
  }
  const known = glances.get(change.id);
  if (!known) {
    glances.set(change.id, 'asked');
    comparer().glance(change.before, change.after, { most: kind === 'text' ? 8 : 6 }).then((told) => { glances.set(change.id, told); s.tell(); }, () => glances.set(change.id, 'none'));
    return null;
  }
  if (typeof known === 'string' || !known.lines.length) return null;
  const say = (v) => (v && typeof v === 'object' ? v[lang] ?? v.es : v);
  const put = ([k, text]) => (k === '=' ? say(text) : k === '>' ? h('span', { class: 'moved' }, say(text)) : h(k === '-' ? 'del' : 'ins', {}, say(text)));
  return h('div', { class: 'value' }, ...known.lines.map((l) => h('div', { class: l.label ? 'line' : '' }, l.label ? h('span', { class: 'tag' }, `${say(l.label)}: `) : null, ...l.parts.map(put))),
    known.more ? h('div', { class: 'tag' }, t.and(known.more)) : null);
}

/** The before and after of a change as nodes. */
function body(change, t, s = null, lang = 'es') {
  const custom = api.describe;
  const show = (value) => {
    const own = custom ? custom(value, change) : null;
    if (own instanceof Node) return [own];
    const text = own ?? lines(value, t).join('\n');
    return [text || h('i', {}, t.empty)];
  };
  if (change.op === 'call') {                                      // what it would run with, without the ids nobody reads
    const given = lines(change.arguments, t).filter((v) => !/^[0-9a-z]{8}-[0-9a-f-]{27}$|^[0-9A-Z]{26}$/i.test(v)).join(', ');
    return h('div', { class: 'value' }, given ? h('div', {}, given.length > 300 ? `${given.slice(0, 300)}…` : given) : null, h('span', { class: 'tag' }, t.runs));
  }
  if (change.op === 'insert') return h('div', { class: 'value' }, h('ins', {}, ...show(change.after)));
  if (change.op === 'delete') return h('div', { class: 'value' }, h('del', {}, ...show(change.before)));
  if (change.path.endsWith('/@after')) return h('div', { class: 'value' }, h('span', { class: 'tag' }, t.moves));
  const own = custom && [change.before, change.after].some((v) => (custom(v, change) ?? null) !== null);
  const short = own || !s ? null : glanced(s, change, t, lang);
  if (short) return short;
  const before = own ? null : lines(change.before, t).join('\n');
  const after = own ? null : lines(change.after, t).join('\n');
  if (before !== null && before && after) return h('div', { class: 'value' }, ...pieces(words(before, after)));
  return h('div', { class: 'value' }, h('del', {}, ...show(change.before)), ' ', h('ins', {}, ...show(change.after)));
}

// The theme's names first, then those of its previous edition, then the system's.
const NAMES = `
--ink:var(--hoard-tinta,var(--hoard-text,CanvasText));--ink-2:var(--hoard-tinta-2,var(--hoard-text-muted,GrayText));
--ink-3:var(--hoard-tinta-3,var(--hoard-text-dim,GrayText));--lit:var(--hoard-acento,var(--hoard-accent,Highlight));
--lit-ink:var(--hoard-sobre-acento,var(--hoard-accent-ink,HighlightText));--lit-soft:var(--hoard-acento-velo,color-mix(in srgb,var(--lit) 16%,transparent));
--lit-low:var(--hoard-acento-bajo,var(--lit));--out:var(--hoard-quitado,var(--hoard-text-muted,GrayText));--line:var(--hoard-linea-suave,var(--hoard-border,rgba(128,128,128,.28)));
--edge:var(--hoard-borde,var(--hoard-border,rgba(128,128,128,.5)));--key:var(--hoard-tecla,transparent);--pass:var(--hoard-pasar,rgba(128,128,128,.12));
--bad:var(--hoard-peligro-tinta,var(--hoard-danger,#c4463a));--sans:var(--hoard-sans,var(--hoard-font-sans,system-ui,sans-serif));--r:var(--hoard-r2,var(--hoard-radius-sm,5px));`;
const BASE = `
:host{all:initial;${NAMES}font:400 var(--hoard-f2,13px)/1.5 var(--sans);color:var(--ink)}
:host([hidden]){display:none}
*{box-sizing:border-box}
ins{text-decoration:none;background:var(--lit-soft);box-shadow:0 1px 0 var(--lit-low);box-decoration-break:clone;-webkit-box-decoration-break:clone}
del{color:var(--out);text-decoration:line-through;text-decoration-thickness:1px}
del+ins{margin-left:.3em}
button{display:inline-flex;align-items:center;gap:6px;height:24px;margin:0;padding:0 8px;border:0;border-radius:4px;font:500 var(--hoard-f1,12.5px)/1 var(--sans);
  color:var(--ink);background:var(--key);box-shadow:0 0 0 1px var(--edge);cursor:pointer;white-space:nowrap}
button{transition:box-shadow .15s,background-color .09s}
button:hover:not(:disabled){box-shadow:inset 0 0 0 1px var(--line),0 0 0 1px var(--edge);transition-duration:0s}
button.main{color:var(--lit-ink);background:var(--lit);font-weight:600}
button:not(.plain):not(:disabled):is(:active,[data-hundida],[aria-busy=true]){translate:0 1px;box-shadow:inset 0 1px 2px rgba(0,0,0,.42),0 -1px 0 1px var(--edge);transition-duration:0s}
button.main:not(:disabled):is(:active,[data-hundida],[aria-busy=true]){background:var(--lit-low)}
button[aria-busy=true]{cursor:progress;pointer-events:none}
button.plain{color:var(--ink-2);background:none;box-shadow:none}
button.plain:hover:not(:disabled){color:var(--ink);background:var(--pass)}
button:disabled{color:var(--ink-3);background:none;box-shadow:0 0 0 1px var(--line);cursor:default}
button.plain:disabled{box-shadow:none}
button:focus-visible{outline:2px solid var(--lit);outline-offset:2px}
kbd{font:inherit;font-weight:400;opacity:.75}
.value{white-space:pre-wrap;overflow-wrap:anywhere}
.value i{font-style:normal;color:var(--ink-3)}
.tag,.why,.meta,.state{color:var(--ink-2)}
.row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.error{color:var(--bad);margin:4px 0}
@media (max-width:640px),(pointer:coarse){button{height:40px;padding:0 12px}kbd{display:none}}
`;

const PANEL = `${BASE}
:host{display:block}
section{padding:0 0 8px}
header{display:flex;gap:8px 12px;align-items:center;justify-content:space-between;flex-wrap:wrap;min-height:40px}
h2{font:600 var(--hoard-f2,13px)/1.4 var(--sans);margin:0}
.asked{margin:0 0 8px;max-width:72ch;color:var(--ink-2)}
ol{list-style:none;margin:0;padding:0}
li{border-top:1px solid var(--line);border-left:2px solid transparent;padding:8px 4px 8px 10px}
li[aria-current="true"]{border-left-color:var(--lit);background:var(--pass)}
li .where{display:flex;gap:8px;justify-content:space-between;align-items:center;min-height:24px}
li .where .go{padding:0;height:auto;min-height:24px;background:none;box-shadow:none;font-weight:500;text-align:left;white-space:normal;line-height:1.4}
li .where .go:hover{text-decoration:underline}
@media (max-width:640px),(pointer:coarse){li .where .go{min-height:40px}}
li .value{max-height:16em;overflow:auto;margin:4px 0;max-width:80ch}
li .value.file{max-height:none;max-width:none;white-space:normal}
.value .moved{box-shadow:inset 0 -1px 0 var(--ink-3)}
li .why{margin:0 0 6px;max-width:72ch}
li>.row>button.plain:first-child,li>.row>.row:first-child>button.plain:first-child{margin-left:-8px}
li.done{padding-top:3px;padding-bottom:3px}
.because{gap:6px;margin:2px 0 4px}
.because input{flex:1;min-width:0;height:28px;padding:0 8px;border:1px solid var(--line);border-radius:5px;background:transparent;color:inherit;font:inherit}
li.done .where .go{font-weight:400;color:var(--ink-2)}
summary{cursor:pointer;min-height:26px;display:flex;align-items:center;gap:7px;color:var(--ink-2);list-style:none}
summary::before{content:"";width:5px;height:5px;margin:0 2px;border:solid currentColor;border-width:0 1.5px 1.5px 0;transform:rotate(-45deg)}
details[open]>summary::before{transform:rotate(45deg)}
summary:focus-visible{outline:2px solid var(--lit);outline-offset:1px}
:host([brief]){container-type:inline-size}
:host([brief]) section{padding:0 0 4px}
:host([brief]) .asked{margin:0 0 4px}
:host([brief]) ol{max-height:min(38vh,360px);overflow:auto}
:host([brief]) li{display:grid;grid-template-columns:minmax(120px,24%) minmax(0,1fr) auto;gap:2px 12px;align-items:baseline;padding:4px 0 4px 8px}
:host([brief]) li .value{margin:0;max-height:6.2em}
:host([brief]) li .why,:host([brief]) li .because{grid-column:2/-1;margin:0}
@container (max-width:560px){:host([brief]) li{grid-template-columns:minmax(0,1fr) auto}:host([brief]) li .value,:host([brief]) li .why{grid-column:1/-1}:host([brief]) li>.row{grid-column:2;grid-row:1}}
`;

/** Keep and discard (the chosen change has the lit one, with its keys), or undo once it is decided. `how`: the one just pressed, still down. */
function buttons(s, change, t, how = '') {
  const stop = (fn) => (event) => { event.stopPropagation(); fn(); };
  if (!WAITING.has(change.status) && !how) {
    if (change.status === 'discarded' && !change.why && s.explaining !== change.id) {
      return h('span', { class: 'row' },
        h('button', { type: 'button', class: 'plain', 'data-key': `${change.id}why`, onclick: stop(() => { s.explaining = change.id; s.draft = ''; s.tell(); }) }, t.sayWhy),
        h('button', { type: 'button', class: 'plain', disabled: !change.undoable, 'data-key': `${change.id}undo`, onclick: stop(() => s.undo(change.id)) }, t.undo));
    }
    return h('button', { type: 'button', class: 'plain', disabled: !change.undoable, 'data-key': `${change.id}undo`, onclick: stop(() => s.undo(change.id)) }, t.undo);
  }
  const chosen = s.current === change.id;
  const key = (letter) => (chosen ? h('kbd', {}, letter) : null);
  return h('span', { class: 'row' },
    change.status === PENDING || how ? h('button', { type: 'button', class: chosen || how === 'keep' ? 'main' : 'plain', 'data-hundida': how === 'keep', 'aria-busy': change.running ? 'true' : null, 'data-key': `${change.id}keep`, onclick: stop(() => s.decide({ keep: [change.id] })) }, t.keep, key('A')) : null,
    h('button', { type: 'button', class: chosen || how === 'discard' ? '' : 'plain', 'data-hundida': how === 'discard', 'data-key': `${change.id}discard`, onclick: stop(() => s.decide({ discard: [change.id] })) }, t.discard, key('X')));
}

/** The field for the reason, under a discarded change. */
function reason(s, change, t) {
  if (s.explaining !== change.id) return null;
  const input = h('input', { type: 'text', maxlength: 400, 'aria-label': t.because, placeholder: t.because, 'data-key': `${change.id}because`, value: s.draft || '',
    oninput: (e) => { s.draft = e.target.value; }, onkeydown: (e) => { e.stopPropagation(); if (e.key === 'Escape') s.explain(change.id, ''); } });
  queueMicrotask(() => { if (input.isConnected && input.getRootNode().activeElement !== input) { input.focus(); input.setSelectionRange(input.value.length, input.value.length); } });
  return h('form', { class: 'row because', onclick: (e) => e.stopPropagation(), onsubmit: (e) => { e.preventDefault(); s.explain(change.id, input.value); } },
    input, h('button', { type: 'submit', class: 'plain' }, t.save));
}

function problem(s, t) {
  return s.error ? h('p', { class: 'error', role: 'alert' }, s.error === 'offline' ? t.offline : s.error === 'not_kept' ? t.notKept : `${t.failed}: ${s.error}`) : null;
}

const Base = globalThis.HTMLElement ?? class {};

/** The brief panels, painted again when what the page marks in place changes. */
const marksChanged = new Set();
const texts = new Set();      // the texts on the page that show their own changes
const inPlace = (s, change) => [...watches.values()].some((w) => w.store === s && [...w.marked].some((el) => w.of(el).includes(change)))
  || [...texts].some((el) => el.store === s && el.shows?.includes(change.id));
const repaintBrief = (s) => { for (const panel of [...marksChanged]) if (panel.store === s) panel.paint(); };

/** What a proposal says when nobody said what it was for: the places it changes. The list below already tells them. */
const named = (changes) => {
  const labels = [...new Set(changes.map((x) => x.label).filter(Boolean))];
  return labels.slice(0, 3).join(', ') + (labels.length > 3 ? ` (+${labels.length - 3})` : '');
};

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
    const asked = p.summary || p.request;
    const ids = p.changes.filter((x) => x.status === PENDING).map((x) => x.id);
    const brief = this.hasAttribute('brief');
    const placed = brief ? p.changes.filter((x) => WAITING.has(x.status) && inPlace(s, x)) : [];
    const listed = brief ? p.changes.filter((x) => WAITING.has(x.status) && !placed.includes(x)) : p.changes;
    return h('section', { 'aria-label': t.title },
      h('header', {},
        h('h2', {}, p.agent ? t.by(p.agent[0].toUpperCase() + p.agent.slice(1)) : t.title),
        h('span', { class: 'row' },
          h('span', { class: 'meta', role: 'status' }, p.status === 'open' ? `${t.working}. ` : '', c.pending ? t.left(c.pending, c.total) : t.none(c.total)),
          placed.length ? h('button', { type: 'button', 'data-key': `${p.id}next`, class: 'plain', onclick: () => s.step(1) }, t.next, h('kbd', {}, 'J')) : null,
          c.kept + c.discarded ? h('button', { type: 'button', 'data-key': `${p.id}undo`, class: 'plain', onclick: () => s.undo('', p) }, t.undo, h('kbd', {}, 'Z')) : null,
          ids.length > 1 ? h('button', { type: 'button', 'data-key': `${p.id}discard`, class: 'plain', onclick: () => s.decide({ discard: ids }) }, t.discardAll) : null,
          ids.length > 1 ? h('button', { type: 'button', 'data-key': `${p.id}keep`, onclick: () => s.decide({ keep: ids }) }, t.keepAll) : null)),
      asked && asked !== named(p.changes) ? h('p', { class: 'asked' }, asked) : null,
      problem(s, t),
      ...this.lists(s, p, listed, placed, t));
  }

  /** What the page does not show in place. Changes of other things than this page's stay folded while there is something to look at here. */
  lists(s, p, listed, placed, t) {
    const all = (rows) => h('ol', {}, ...rows.map((x, i) => this.item(s, x, t, [rows[i - 1]?.reason, p.summary || p.request].includes(x.reason))));
    if (!listed.length) return [];
    const uri = this.getAttribute('uri');
    const other = this.hasAttribute('brief') && uri ? listed.filter((x) => (x.uri || p.uri) !== uri) : [];
    const here = listed.filter((x) => !other.includes(x));
    if (!other.length || !(placed.length || here.length)) return [all(listed)];
    this.unfolded ??= new Set();
    const more = h('details', { ontoggle: () => (more.open ? this.unfolded.add(p.id) : this.unfolded.delete(p.id)) }, h('summary', { 'data-key': `${p.id}more` }, t.elsewhere(other.length)), all(other));
    more.open = this.unfolded.has(p.id) || other.some((x) => x.id === s.current);
    return [here.length ? all(here) : null, more];
  }

  item(s, change, t, sameReason = false) {
    const waits = WAITING.has(change.status);
    const state = { kept: t.kept, discarded: t.discarded, stale: t.stale }[change.status];
    const tag = change.op === 'insert' ? t.newItem : change.op === 'delete' ? t.gone : '';
    return h('li', { class: waits ? '' : 'done', 'aria-current': String(s.current === change.id), 'data-change': change.id, onclick: () => s.select(change.id) },
      h('div', { class: 'where' },
        h('button', { type: 'button', class: 'go', 'data-key': change.id, onclick: (e) => { e.stopPropagation(); s.current = ''; s.select(change.id); } }, change.label || change.path, tag ? `. ${tag}` : ''),
        waits && change.status !== 'stale' ? null : h('span', { class: 'row' }, h('span', { class: 'state' }, state), waits ? null : buttons(s, change, t))),
      waits ? body(change, t, s, langOf(this)) : null,
      change.status === 'stale' ? h('p', { class: 'why' }, t.why[change.stale_reason] ?? t.stale,
        change.current !== null && change.stale_reason === 'changed' ? `. ${t.now}: ${lines(change.current, t).join(' ').slice(0, 200)}` : '') : null,
      waits ? h('span', { class: 'row' }, buttons(s, change, t), weighty(change) && comparer() ? h('button', { type: 'button', class: 'plain', 'data-key': `${change.id}compare`, onclick: (e) => { e.stopPropagation(); s.select(change.id); openCompare(s, change, t, e.currentTarget); } }, t.compare) : null) : null,
      waits && change.reason && !sameReason ? h('p', { class: 'why' }, change.reason) : null,
      waits ? null : reason(s, change, t));
  }
}

const INLINE = `${BASE}
:host{display:inline;font:inherit;color:inherit;line-height:inherit}
.text{white-space:pre-wrap}
.change{cursor:pointer}
.change[aria-current="true"] ins{background:color-mix(in srgb,var(--lit) 48%,transparent)}
.acts{display:inline-flex;margin:0 4px;vertical-align:baseline}
.cool{animation:cool .5s cubic-bezier(.3,0,.5,1) both}
@keyframes cool{from{background:color-mix(in srgb,var(--lit) 46%,transparent);box-shadow:0 1px 0 var(--lit)}16%{background:color-mix(in srgb,var(--lit) 40%,transparent)}to{background:transparent;box-shadow:0 1px 0 transparent}}
@media (prefers-reduced-motion:reduce){.cool{animation:none;background:none;box-shadow:none}}
`;

class Inline extends Base {
  static get observedAttributes() { return ['uri', 'path', 'text', 'endpoint', 'lang']; }

  played = new Set(); fusing = null; again = false;

  /** The changes to paint in this text: those that wait and, for half a second, those just decided. A kept one is found by what
   *  it says now if the app has already written it, and by what it said before if it has not. */
  changes(s, path, text) {
    const told = s.changes.filter((c) => c.path === path && c.op !== 'call' && s.told(c.id));
    if (told.length) { clearTimeout(this.later); this.later = setTimeout(() => this.paint(), TOLD + 20); }
    const more = told.filter((c) => !WAITING.has(c.status)).map((c) => {
      const now = s.told(c.id); const there = c.status === 'kept' && c.after && c.anchor && locate(text, c.anchor).why && !locate(text, { ...c.anchor, quote: c.after }).why;
      if (there || (c.status === 'kept' && !c.after && locate(text, c.anchor ?? { quote: c.before }).why)) now.written = true;
      return there ? { ...c, status: PENDING, before: c.after, after: '', anchor: { ...c.anchor, quote: c.after }, written: true, now } : { ...c, status: PENDING, now };
    });
    return [...s.at(path).map((c) => { const now = s.told(c.id); return now ? { ...c, now } : c; }), ...more];
  }

  connectedCallback() {
    if (!this.shadowRoot) this.attachShadow({ mode: 'open' });
    this.watcher ??= new MutationObserver(() => this.paint());
    texts.add(this);
    this.watcher.observe(this, { childList: true, characterData: true, subtree: true });
    this.bind();
  }

  disconnectedCallback() {
    this.off?.(); this.off = null; this.watcher?.disconnect(); clearTimeout(this.later); this.fusing = null;
    texts.delete(this); this.shows = [];
    if (this.store) repaintBrief(this.store);
  }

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
    if (this.fusing) { this.again = true; return; }              // it is being seen to melt: what comes meanwhile is painted right after
    const t = TEXT[langOf(this)];
    const text = this.getAttribute('text') ?? this.textContent;
    const path = this.getAttribute('path') || '';
    const list = segments(text, this.changes(s, path, text));
    const out = []; const moves = [];
    const cooling = (now, words2) => (M && !M.still() ? h('ins', { class: 'cool', style: `animation-delay:${now.at - Date.now()}ms` }, words2) : words2);
    for (let i = 0; i < list.length; i += 1) {
      const p = list[i];
      if (!p.change) { out.push(p.text); continue; }
      const { now, written, ...change } = p.change;              // `now`: decided a moment ago; `written`: the app has already put it in the text
      const pair = p.type === 'del' && list[i + 1]?.change === p.change;
      if (pair) i += 1;
      const how = now?.how ?? '';
      if (written) { out.push(cooling(now, p.text)); continue; }
      if (how && how !== 'undo' && (!M || M.still() || this.played.has(now))) { out.push(how === 'keep' ? cooling(now, change.after ?? '') : change.before ?? ''); continue; }
      const shown = pair ? pieces(words(p.text, list[i].text)) : [h(p.type, {}, p.text)];
      const acts = h('span', { class: 'acts' }, buttons(s, change, t, how === 'undo' ? '' : how));
      if (how && !this.played.has(now) && M && !M.still()) {
        this.played.add(now); const gone = how === 'keep' ? 'DEL' : how === 'discard' ? 'INS' : now.was === 'kept' ? 'DEL' : 'INS';
        moves.push([{ out: shown.filter((n) => n.nodeName === gone), stay: shown.filter((n) => n.nodeType === 1 && n.nodeName !== gone), rest: [acts] }, how]);
      }
      out.push(h('span', { class: 'change', 'aria-current': String(s.current === change.id), 'data-change': change.id, title: change.reason || null, onclick: () => s.select(change.id) }, ...shown), acts);
    }
    const shows = [...new Set(list.filter((p) => p.change && WAITING.has(s.changes.find((c) => c.id === p.change.id)?.status)).map((p) => p.change.id))];
    this.toggleAttribute('data-marked', shows.length > 0);
    if (shows.join() !== (this.shows ?? []).join()) { this.shows = shows; repaintBrief(s); }
    dress(this.shadowRoot, INLINE);
    this.shadowRoot.replaceChildren(h('span', { class: 'text' }, ...out));
    if (moves.length) {
      const mine = this.fusing = {}; const end = () => { if (this.fusing !== mine) return; this.fusing = null; this.again = false; this.paint(); };
      Promise.all(moves.map(([piece, how]) => M.fuse(piece, how))).then(end, end); setTimeout(end, 400);
    }
    if (this.was !== s.current) this.shadowRoot.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'nearest' });
    this.was = s.current;
  }
}

// ---------------------------------------------------------------------------------------------------------------------
// marks beside elements that are not ours
// ---------------------------------------------------------------------------------------------------------------------

const MARKS = `
[data-proposal-mark]{outline:1px solid var(--hoard-acento-bajo,var(--hoard-accent,currentColor))!important;outline-offset:2px}
[data-proposal-mark="stale"]{outline-style:dashed!important}
[data-proposal-mark][data-proposal-current]{outline:2px solid var(--hoard-acento,var(--hoard-accent,currentColor))!important}
::highlight(hoard-proposal-del){text-decoration:line-through;background-color:var(--hoard-peligro-velo,rgba(224,112,95,.15))}
`;
const NOTE = `${BASE}
:host{position:absolute;z-index:2147482000;top:0;left:0;width:0;height:0}
.note{position:absolute;width:max-content;max-width:min(420px,calc(100vw - 24px));padding:10px 12px;color:var(--ink);
  background:var(--hoard-alza,var(--hoard-elevated,var(--hoard-surface,Canvas)));border-radius:var(--hoard-r3,var(--hoard-radius-sm,6px));
  box-shadow:var(--hoard-s2,0 2px 6px rgba(0,0,0,.38),0 0 0 1px rgba(0,0,0,.55))}
.note .value{max-height:11em;overflow:auto;margin:4px 0}
.note .why{margin:4px 0}
.note .row{margin-top:6px}
.where{font-weight:500}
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
        if (this.root.querySelector(`[data-proposal-path="${CSS.escape(c.path)}"]`)) return false;   // the app draws the new item itself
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
    if (shows !== this.shows) { this.shows = shows; repaintBrief(this.store); }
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
      body(change, t, this.store, this.lang || langOf(this.at)),
      change.status === 'stale' ? h('p', { class: 'why' }, t.why[change.stale_reason] ?? t.stale) : null,
      change.reason ? h('p', { class: 'why' }, change.reason) : null, problem(s, t),
      h('div', { class: 'row' }, buttons(s, change, t), more ? h('button', { type: 'button', class: 'plain', onclick: () => s.step(1) }, t.and(more)) : null)));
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
