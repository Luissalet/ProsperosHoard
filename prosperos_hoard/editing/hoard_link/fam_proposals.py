"""Proposals: what an agent wants to change, kept apart as differences until the person keeps or discards each change.

An agent works on a *branch* of the app's data: it reads the real thing, but what it changes is stored here
(``<data>/proposals.db``) as a list of changes, each with its place, its value before and after, one sentence of
reason and a status (``pending``, ``kept``, ``discarded``, ``stale``). Nothing is copied and nothing is applied until
the person keeps a change. The contract is ``docs/commons/proposals.md``.

An app gives two functions per type of thing and gets the store, the routes, the common tools and the web element::

    proposals = fam_proposals.Proposals(data_dir, app="cicero", ctx=lambda: app.state.services,
                                        sandbox=lambda svc: svc.db.tx())
    proposals.kind("deck", load=load_deck, apply=apply_deck, url=lambda id, path: f"/decks/{id}")
    proposals.tools(TOOLS, call=run_tool, rehearse={"slide_update", "slide_add"}, covers={"decks", "slides"})
    fam_proposals.install_fastapi(app, proposals)
    router = make_agent_router(..., proposals=proposals)

* ``load(ctx, id)`` returns the thing as a JSON document (dicts, lists of dicts with ``id``, values) or None.
* ``apply(ctx, ref, value)`` puts a value in a place (``ref.parts``); ``value`` is :data:`MISSING` to take it out.

Places are paths of ids, never positions: ``slides/<id>/title``; ``<list>/<id>/@after`` is the id of the item before
it (how an order is proposed). A change inside a long text carries an *anchor* (the quoted text and its context), so
it is found again when the rest of the text changed.

**Rehearsal.** A normal write tool can run «as a proposal» without being rewritten: inside the app's transaction the
pending changes of the proposal are put in place, the tool runs for real, the document is compared and everything is
rolled back; the difference becomes the changes. Only the app's database is rolled back, so an app lists the tools
that write nothing else; any other tool is stored whole as one ``call`` change that runs when it is kept.

Standard library only; starlette is imported by :func:`install_fastapi`.
"""

from __future__ import annotations

import contextlib
import contextvars
import difflib
import fnmatch
import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Sequence, Union
from urllib.parse import quote as _quote, unquote as _unquote

from . import agent_journal, family
from .agentkit import AppError
from .atomic import write_bytes_atomic
from .ids import new_ulid
from .proposals_element import PROPOSAL_TOOLS_JSON
from .sqlkit import Database

log = logging.getLogger("hoard_link.proposals")

STORE_FILE = "proposals.db"
BLOBS = "proposals"
PATH = "/api/family/proposals"
SCRIPT_PATH = "/api/family/proposals.js"
CONTEXT = 48                 # characters of context kept on each side of a quoted passage
SPLIT_FROM = 160             # a text shorter than this (and of one line) is one change
IDLE_READY_S = 15 * 60       # an open proposal nobody touches for this long is shown to the person
MAX_CHANGES = 2000
NAMED_ID = 8                 # an id this long inside a value is a reference and not a coincidence
AFTER = "@after"

OPEN, READY, CLOSED, WITHDRAWN = "open", "ready", "closed", "withdrawn"
PENDING, KEPT, DISCARDED, STALE = "pending", "kept", "discarded", "stale"

MIGRATIONS = ["""
CREATE TABLE proposals (
  id TEXT PRIMARY KEY, uri TEXT NOT NULL, title TEXT NOT NULL DEFAULT '', revision TEXT NOT NULL DEFAULT '',
  request TEXT NOT NULL DEFAULT '', summary TEXT NOT NULL DEFAULT '', agent TEXT NOT NULL DEFAULT '',
  session TEXT NOT NULL DEFAULT '', bound INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'open',
  url TEXT NOT NULL DEFAULT '', created_ts REAL NOT NULL, updated_ts REAL NOT NULL, ready_ts REAL
);
CREATE INDEX proposals_status ON proposals(status, updated_ts);
CREATE INDEX proposals_uri ON proposals(uri);
CREATE TABLE changes (
  id TEXT PRIMARY KEY, proposal_id TEXT NOT NULL REFERENCES proposals(id) ON DELETE CASCADE, n INTEGER NOT NULL,
  uri TEXT NOT NULL, op TEXT NOT NULL, path TEXT NOT NULL DEFAULT '', label TEXT NOT NULL DEFAULT '', anchor TEXT,
  before TEXT, after TEXT, position TEXT, reason TEXT NOT NULL DEFAULT '', depends_on TEXT NOT NULL DEFAULT '[]',
  status TEXT NOT NULL DEFAULT 'pending', stale_reason TEXT, current TEXT, tool TEXT, arguments TEXT, applied TEXT,
  decided_ts REAL, decided_by TEXT, created_ts REAL NOT NULL, UNIQUE(proposal_id, n)
);
CREATE INDEX changes_proposal ON changes(proposal_id, n);
CREATE TABLE decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, proposal_id TEXT NOT NULL REFERENCES proposals(id) ON DELETE CASCADE,
  ts REAL NOT NULL, by TEXT NOT NULL DEFAULT '', kept TEXT NOT NULL DEFAULT '[]', discarded TEXT NOT NULL DEFAULT '[]',
  undone INTEGER NOT NULL DEFAULT 0
);
"""]


class _Missing:
    """The absence of a value: what :func:`apply` receives to take something out."""

    def __repr__(self) -> str:
        return "MISSING"

    def __bool__(self) -> bool:
        return False


MISSING: Any = _Missing()


class _Rollback(Exception):
    """Leaves the sandbox: whatever the rehearsal wrote is undone."""


_rehearsing: contextvars.ContextVar[bool] = contextvars.ContextVar("hoard_proposal_rehearsal", default=False)


def rehearsing() -> bool:
    """True while a tool runs inside a rehearsal (its database writes will be rolled back)."""
    return _rehearsing.get()


def _dump(value: Any) -> Optional[str]:
    return None if value is MISSING else json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)


def _load(text: Any, default: Any = None) -> Any:
    if text is None:
        return default
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return default


def _iso(ts: Any) -> Optional[str]:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts)) if ts else None


def _plain(value: Any) -> Any:
    """``value`` as JSON would give it back (tuples become lists, keys text), so two readings compare equal."""
    return value if value is MISSING else json.loads(json.dumps(value, ensure_ascii=False, default=str))


def same(left: Any, right: Any) -> bool:
    """Equal values; no value and ``null`` are the same thing."""
    left = None if left is MISSING else left
    right = None if right is MISSING else right
    return left == right


# ---------------------------------------------------------------------------------------------------------------------
# paths and documents
# ---------------------------------------------------------------------------------------------------------------------

def split_path(path: str) -> tuple[str, ...]:
    return tuple(_unquote(p) for p in str(path or "").split("/") if p != "")


def join_path(parts: Iterable[Any]) -> str:
    return "/".join(str(p).replace("%", "%25").replace("/", "%2F") for p in parts)


def is_items(value: Any) -> bool:
    """A list addressed by id: every element is a dict with its own ``id``."""
    if not isinstance(value, list) or not value:
        return False
    ids = [v.get("id") if isinstance(v, dict) else None for v in value]
    return all(i is not None for i in ids) and len({str(i) for i in ids}) == len(ids)


def _index_of(items: list[Any], key: str) -> int:
    for i, item in enumerate(items):
        if isinstance(item, dict) and str(item.get("id")) == key:
            return i
    return -1


def walk(doc: Any, parts: Sequence[str]) -> Any:
    """The value at ``parts`` or :data:`MISSING`."""
    here = doc
    for i, part in enumerate(parts):
        if here is MISSING or here is None:
            return MISSING
        if isinstance(here, dict):
            if part not in here:
                return MISSING
            here = here[part]
            continue
        if isinstance(here, list):
            at = _index_of(here, part)
            if at < 0:
                return MISSING
            if i + 2 == len(parts) and parts[i + 1] == AFTER:
                return here[at - 1]["id"] if at else None
            here = here[at]
            continue
        return MISSING
    return MISSING if here is None and not parts else here


def _stays(before: list[str], after: list[str]) -> set[str]:
    """The ids that keep their relative order (longest common run): the rest were moved."""
    match = difflib.SequenceMatcher(None, before, after, autojunk=False)
    return {before[b.a + k] for b in match.get_matching_blocks() for k in range(b.size)}


def diff(before: Any, after: Any, parts: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    """The steps from one document to another: ``{"op", "parts", "before", "after"[, "position"]}``."""
    if same(before, after):
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        steps: list[dict[str, Any]] = []
        for key in list(after) + [k for k in before if k not in after]:
            left, right = before.get(key, MISSING), after.get(key, MISSING)
            if right is MISSING:
                steps.append({"op": "delete", "parts": parts + (str(key),), "before": left, "after": MISSING})
            else:
                steps += diff(left, right, parts + (str(key),))
        return steps
    if isinstance(before, list) and isinstance(after, list) and (is_items(before) or is_items(after)) \
            and (is_items(before) or not before) and (is_items(after) or not after):
        steps = []
        old, new = [str(i["id"]) for i in before], [str(i["id"]) for i in after]
        for at, key in enumerate(old):
            if key not in new:
                steps.append({"op": "delete", "parts": parts + (key,), "before": before[at], "after": MISSING,
                              "position": _position(before, at)})
        for at, key in enumerate(new):
            if key not in old:
                steps.append({"op": "insert", "parts": parts + (key,), "before": MISSING, "after": after[at],
                              "position": _position(after, at)})
        common_old, common_new = [k for k in old if k in new], [k for k in new if k in old]
        if common_old != common_new:
            fixed = _stays(common_old, common_new)
            for key in common_new:
                if key not in fixed:
                    a, b = _index_of(before, key), _index_of(after, key)
                    steps.append({"op": "set", "parts": parts + (key, AFTER), "before": _position(before, a)["after"],
                                  "after": _position(after, b)["after"]})
        for key in common_new:
            steps += diff(before[_index_of(before, key)], after[_index_of(after, key)], parts + (key,))
        return steps
    return [{"op": "set", "parts": parts, "before": before, "after": after}]


def _position(items: list[Any], at: int) -> dict[str, Any]:
    return {"after": items[at - 1]["id"] if at else None, "index": at}


# ---------------------------------------------------------------------------------------------------------------------
# passages of a text
# ---------------------------------------------------------------------------------------------------------------------

_SENTENCE = re.compile(r".+?(?:[.!?…]+[\"»”’')\]]*(?=\s|$)[^\S\n]*\n*|\n+|$)", re.S)


def sentences(text: str) -> list[str]:
    """``text`` cut after each sentence or line; joined again it is the same text."""
    return [m.group(0) for m in _SENTENCE.finditer(text) if m.group(0)]


def text_steps(before: str, after: str) -> list[tuple[int, int, str]]:
    """What turns ``before`` into ``after``, sentence by sentence: ``(start, end, new)`` over ``before``."""
    old, new = sentences(before), sentences(after)
    starts = [0]
    for s in old:
        starts.append(starts[-1] + len(s))
    out: list[tuple[int, int, str]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if i2 - i1 == j2 - j1 > 1 and all(_alike(old[i1 + k], new[j1 + k]) for k in range(i2 - i1)):
            pairs = [(i1 + k, i1 + k + 1, new[j1 + k]) for k in range(i2 - i1)]
        else:
            pairs = [(i1, i2, "".join(new[j1:j2]))]
        for a, b, text in pairs:
            start, end = starts[a], starts[b]
            while end > start and text and before[end - 1] == text[-1] and text[-1].isspace():   # the blank between
                end, text = end - 1, text[:-1]                                                   # sentences stays out
            if before[start:end] != text:
                out.append((start, end, text))
    return out


def _alike(left: str, right: str) -> bool:
    return difflib.SequenceMatcher(None, left, right, autojunk=False).ratio() >= 0.4


def make_anchor(text: str, start: int, end: int) -> dict[str, Any]:
    return {"quote": text[start:end], "prefix": text[max(0, start - CONTEXT):start], "suffix": text[end:end + CONTEXT],
            "start": start}


def _common_end(left: str, right: str) -> int:
    n = 0
    while n < len(left) and n < len(right) and left[-1 - n] == right[-1 - n]:
        n += 1
    return n


def _common_start(left: str, right: str) -> int:
    n = 0
    while n < len(left) and n < len(right) and left[n] == right[n]:
        n += 1
    return n


def _find_all(text: str, needle: str) -> list[int]:
    out, at = [], text.find(needle)
    while at >= 0:
        out.append(at)
        at = text.find(needle, at + 1)
    return out


def locate(text: str, anchor: Mapping[str, Any]) -> tuple[Optional[tuple[int, int]], Optional[str]]:
    """Where the anchored passage is now: ``((start, end), None)`` or ``(None, "changed" | "ambiguous")``.

    The quoted text must still be there; among several, the one whose context matches best. A short quote alone is not
    proof, so it also needs some of its context. An empty quote is a point between its prefix and its suffix."""
    quote, prefix, suffix = str(anchor.get("quote") or ""), str(anchor.get("prefix") or ""), str(anchor.get("suffix") or "")
    if quote:
        spots = _find_all(text, quote)
    else:
        tail, head = prefix[-16:], suffix[:16]
        spots = sorted({p + len(tail) for p in _find_all(text, tail)} if tail else {0})
        spots = sorted(set(spots) | (set(_find_all(text, head)) if head else {len(text)}))
    if not spots:
        return None, "changed"
    room = len(prefix) + len(suffix)
    scored = sorted(((_common_end(text[:s], prefix) + _common_start(text[s + len(quote):], suffix), s) for s in spots), reverse=True)
    best, at = scored[0]
    ratio = best / room if room else 1.0
    if not quote:
        if ratio < 0.4 and not (not room and not text):
            return None, "changed"
    elif ratio < 0.15 and len(quote) < 20:
        return None, "changed"
    tied = [s for score, s in scored if score == best]
    if len(tied) > 1:
        if anchor.get("start") not in tied:
            return None, "ambiguous"
        at = int(anchor["start"])
    return (at, at + len(quote)), None


# ---------------------------------------------------------------------------------------------------------------------
# what an app gives
# ---------------------------------------------------------------------------------------------------------------------

@dataclass
class Ref:
    """The place ``apply`` writes to. ``id`` is the thing's id, ``parts`` the path inside it (ids decoded; empty for the
    whole thing), ``op`` what is being done (``set``, ``insert``, ``delete``) and ``after`` the id of the item before
    it (inserting; None is the first place)."""

    uri: str
    kind: str
    id: str
    path: str
    op: str
    after: Any = None
    change: dict[str, Any] = field(default_factory=dict)

    @property
    def parts(self) -> tuple[str, ...]:
        return split_path(self.path)


@dataclass
class Kind:
    name: str
    load: Callable[[Any, str], Any]
    apply: Callable[[Any, Ref, Any], Any]
    read: Optional[Callable[[Any, Ref], Any]] = None
    title: Optional[Callable[[Any, str], str]] = None
    label: Optional[Callable[[Any, str], str]] = None
    url: Optional[Callable[[str, str], str]] = None
    whole: bool = False
    split: Optional[Callable[[str, str, str], Optional[Iterable[Mapping[str, Any]]]]] = None
    needs: Optional[Callable[[Mapping[str, Any], Sequence[Mapping[str, Any]]], Iterable[str]]] = None


def _uri(app: str, kind: str, ident: Any) -> str:
    return f"hoard://{app}/{_quote(str(kind), safe='')}/{_quote(str(ident), safe='')}"


def _parse(uri: Any) -> tuple[str, str, str]:
    match = re.match(r"^hoard://([a-z0-9][a-z0-9_-]{0,63})/([^/#]+)/([^#]+)", str(uri or "").strip())
    if not match:
        raise AppError("invalid_arguments", f"Not a family address: {uri!r}.", hint="Use hoard://<app>/<type>/<id>.")
    return match.group(1), _unquote(match.group(2)), _unquote(match.group(3))


class Proposals:
    """The proposals of one app: its store, its types of thing and the tools that can be rehearsed.

    ``ctx`` is a callable giving the object the app's functions receive first. ``sandbox(ctx)`` is a context manager of
    one database transaction that rolls back when the block raises (``sqlkit.Database.tx()`` is one); without it no
    tool is rehearsed. ``emit(type, data)`` replaces :func:`family.emit` (tests)."""

    def __init__(self, data_dir: Union[str, "os.PathLike[str]"], *, app: str, ctx: Optional[Callable[[], Any]] = None,
                 sandbox: Optional[Callable[[Any], Any]] = None, emit: Optional[Callable[[str, dict], Any]] = None,
                 clock: Callable[[], float] = time.time) -> None:
        self.data_dir, self.app = Path(data_dir), app
        self._ctx, self._sandbox, self._emit_fn, self.clock = ctx, sandbox, emit, clock
        self.kinds: dict[str, Kind] = {}
        self._lock = threading.RLock()
        self._db: Optional[Database] = None
        self._timer: Optional[threading.Timer] = None
        self._listed: dict[str, Any] = {}
        self._found: Optional[Callable[[], dict[str, Any]]] = None
        self._call: Optional[Callable[[Any, str, dict], Any]] = None
        self._rehearse: Callable[[str], bool] = lambda name: False
        self._covers: Optional[tuple[str, ...]] = None
        self._things: Optional[Callable[..., Iterable[str]]] = None
        self._translate: Optional[Callable[[Any, str, dict], Any]] = None

    # ------------------------------------------------------------------ wiring
    @property
    def db(self) -> Database:
        """Opened on first use, with a rollback journal so that the Hub can read it while the app is stopped."""
        with self._lock:
            if self._db is None or self._db.closed:
                self._db = Database(self.data_dir / STORE_FILE, migrations=MIGRATIONS, journal_mode="DELETE")
            return self._db

    def close(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            if self._db is not None:
                self._db.close()

    def kind(self, name: str, *, load: Callable[[Any, str], Any], apply: Callable[[Any, Ref, Any], Any],
             read: Optional[Callable[[Any, Ref], Any]] = None, title: Optional[Callable[[Any, str], str]] = None,
             label: Optional[Callable[[Any, str], str]] = None, url: Optional[Callable[[str, str], str]] = None,
             whole: bool = False, split: Optional[Callable[[str, str, str], Optional[Iterable[Mapping[str, Any]]]]] = None,
             needs: Optional[Callable[[Mapping[str, Any], Sequence[Mapping[str, Any]]], Iterable[str]]] = None) -> None:
        """Declare a type of thing. ``whole=True``: ``apply`` also creates and deletes the thing itself (empty path).

        ``split(path, before, after)`` cuts a changed text its own way (by element in a page, by paragraph in a chapter): it
        yields ``{"start", "end", "after"[, "label", "reason"]}`` over ``before``, in order and without overlaps, or None to
        leave it to the usual cut by sentences. ``needs(change, waiting)`` names the ids of other waiting changes this one
        cannot do without (a style that a new element uses): keeping it keeps them too."""
        self.kinds[name] = Kind(name, load, apply, read, title, label, url, whole, split, needs)

    def tools(self, tools: Union[Sequence[Any], Mapping[str, Any]] = (), *, call: Optional[Callable[[Any, str, dict], Any]] = None,
              rehearse: Union[Iterable[str], Callable[[str], bool]] = (), covers: Optional[Iterable[str]] = None,
              things: Optional[Callable[..., Iterable[str]]] = None, propose: Optional[Callable[[Any, str, dict], Any]] = None) -> None:
        """The app's tools for the interceptor. ``call(ctx, name, arguments)`` runs one (uncapped). ``rehearse`` names those
        that write nothing but the app's database. ``covers``: the tables ``load`` reflects (``*`` allowed); a rehearsal that
        writes elsewhere is stored as a whole call instead of losing it. ``things(name, arguments, result)`` lists the
        addresses a call touches (``result`` is None before it runs). ``propose(ctx, name, arguments)`` may say itself which
        changes a call means, for an app that cannot rehearse: a list as for :meth:`add`, or ``{"uri", "changes"}``; None
        leaves the call to the rest. An app wired with ``family.install_fastapi(proposals=...)`` leaves ``tools`` and
        ``call`` out: they are its ``/api/agent/<tool>`` routes."""
        self._listed = dict(tools) if isinstance(tools, Mapping) else {t.name: t for t in tools}
        self._call = call if call is not None else self._call
        names = rehearse if callable(rehearse) else frozenset(rehearse)
        self._rehearse = names if callable(names) else (lambda name: name in names)
        self._covers = tuple(covers) if covers is not None else None
        self._things, self._translate = things, propose

    def wire(self, found: Callable[[], dict[str, Any]], call: Callable[[Any, str, dict], Any]) -> None:
        """The tools and the way to run them when the app did not give its own (``family.install_fastapi``)."""
        self._found = found
        if self._call is None:
            self._call = call

    @property
    def _tools(self) -> dict[str, Any]:
        return self._listed or (self._found() if self._found is not None else {})

    def context(self) -> Any:
        return self._ctx() if self._ctx is not None else None

    def emit(self, type_: str, data: dict[str, Any]) -> None:
        try:
            (self._emit_fn or family.emit)(type_, data)
        except Exception:  # noqa: BLE001 - an event never breaks a decision
            log.debug("event %s not sent", type_, exc_info=True)

    # ------------------------------------------------------------------ files
    def add_blob(self, data: bytes, *, name: str = "", mime: str = "") -> dict[str, Any]:
        """Keep the content of a proposed file and return the value that names it."""
        sha = hashlib.sha256(data).hexdigest()
        path = self.data_dir / BLOBS / sha
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            write_bytes_atomic(path, data)
        return {"$blob": sha, "name": name, "bytes": len(data), "mime": mime}

    def blob_path(self, value: Any) -> Path:
        sha = str((value or {}).get("$blob") or "") if isinstance(value, Mapping) else str(value or "")
        if not re.fullmatch(r"[0-9a-f]{64}", sha) or not (self.data_dir / BLOBS / sha).is_file():
            raise AppError("not_found", "The proposed file is not there any more.")
        return self.data_dir / BLOBS / sha

    # ------------------------------------------------------------------ reading the app
    def _kind_of(self, uri: str) -> tuple[Kind, str]:
        app, kind, ident = _parse(uri)
        if app != self.app:
            raise AppError("invalid_arguments", f"{uri} belongs to {app}, not to {self.app}.")
        found = self.kinds.get(kind)
        if found is None:
            raise AppError("invalid_arguments", f"{self.app} has no proposals for «{kind}».",
                           hint="Types: " + ", ".join(sorted(self.kinds)) + ".")
        return found, ident

    def document(self, uri: str) -> Any:
        """The thing as its app reads it now (:data:`MISSING` when it does not exist)."""
        kind, ident = self._kind_of(uri)
        try:
            doc = kind.load(self.context(), ident)
        except (KeyError, LookupError):
            return MISSING
        except AppError as error:
            if error.code == "not_found":
                return MISSING
            raise
        return MISSING if doc is None else _plain(doc)

    def _value(self, uri: str, path: str, docs: dict[str, Any]) -> Any:
        if uri not in docs:
            kind, ident = self._kind_of(uri)
            if kind.read is not None and path:
                value = kind.read(self.context(), Ref(uri, kind.name, ident, path, "read"))
                return _plain(value)
            docs[uri] = self.document(uri)
        return walk(docs[uri], split_path(path))

    def _label(self, uri: str, path: str, docs: dict[str, Any]) -> str:
        kind, _ident = self._kind_of(uri)
        if kind.label is not None:
            try:
                if uri not in docs:
                    docs[uri] = self.document(uri)
                found = str(kind.label(docs[uri], path) or "")[:200]
                if found:
                    return found
            except Exception:  # noqa: BLE001 - a label never stops a change
                log.debug("label failed for %s %s", uri, path, exc_info=True)
        return " · ".join(split_path(path))[:200]

    # ------------------------------------------------------------------ rows
    def _row(self, pid: str) -> Any:
        row = self.db.one("SELECT * FROM proposals WHERE id = ?", (str(pid),))
        if row is None:
            raise AppError("not_found", f"There is no proposal {pid}.", hint="List them with proposal_list.")
        return row

    @staticmethod
    def _change(row: Any) -> dict[str, Any]:
        applied = _load(row["applied"])
        return {"id": row["id"], "n": row["n"], "uri": row["uri"], "op": row["op"], "path": row["path"], "label": row["label"],
                "anchor": _load(row["anchor"]), "before": _load(row["before"]), "after": _load(row["after"]),
                "position": _load(row["position"]), "reason": row["reason"], "depends_on": _load(row["depends_on"], []),
                "status": row["status"], "stale_reason": row["stale_reason"], "current": _load(row["current"]),
                "tool": row["tool"], "arguments": _load(row["arguments"]), "applied": applied,
                "decided_at": _iso(row["decided_ts"]), "decided_by": row["decided_by"],
                "undoable": row["op"] != "call" or not applied or bool(applied.get("undo"))}

    def _changes(self, pid: str) -> list[dict[str, Any]]:
        return [self._change(r) for r in self.db.query("SELECT * FROM changes WHERE proposal_id = ? ORDER BY n", (pid,))]

    def _save(self, change: dict[str, Any], **values: Any) -> None:
        """Write the given columns of a change and keep the dict equal to its row."""
        change.update(values)
        columns = {"path", "uri", "label", "reason", "status", "stale_reason", "tool", "decided_by", "decided_ts"}
        packed = {k: (v if k in columns else _dump(v)) for k, v in values.items()}
        self.db.execute(f"UPDATE changes SET {', '.join(k + ' = ?' for k in packed)} WHERE id = ?", (*packed.values(), change["id"]))

    def _insert(self, pid: str, change: dict[str, Any]) -> dict[str, Any]:
        n = int(self.db.scalar("SELECT MAX(n) FROM changes WHERE proposal_id = ?", (pid,), 0)) + 1
        if n > MAX_CHANGES:
            raise AppError("too_large", f"A proposal holds {MAX_CHANGES} changes.", hint="Open another one for the rest.")
        ident = f"{pid}-{n}"
        self.db.insert("changes", {
            "id": ident, "proposal_id": pid, "n": n, "uri": change["uri"], "op": change["op"], "path": change.get("path", ""),
            "label": change.get("label", ""), "anchor": _dump(change["anchor"]) if change.get("anchor") else None,
            "before": _dump(change.get("before", MISSING)), "after": _dump(change.get("after", MISSING)),
            "position": _dump(change["position"]) if change.get("position") else None, "reason": str(change.get("reason") or "")[:500],
            "depends_on": _dump(change.get("depends_on") or []), "tool": change.get("tool"),
            "arguments": _dump(change["arguments"]) if change.get("arguments") is not None else None, "created_ts": self.clock()})
        return self._change(self.db.one("SELECT * FROM changes WHERE id = ?", (ident,)))

    def _drop(self, change: dict[str, Any]) -> None:
        self.db.execute("DELETE FROM changes WHERE id = ?", (change["id"],))

    def _counts(self, pid: str) -> dict[str, int]:
        found = {r["status"]: r["c"] for r in self.db.query("SELECT status, COUNT(*) AS c FROM changes WHERE proposal_id = ? GROUP BY status", (pid,))}
        out = {name: int(found.get(name, 0)) for name in (PENDING, KEPT, DISCARDED, STALE)}
        return {"total": sum(out.values()), **out}

    def _summary(self, row: Any) -> dict[str, Any]:
        return {"id": row["id"], "app": self.app, "uri": row["uri"], "title": row["title"], "revision": row["revision"],
                "request": row["request"], "summary": row["summary"], "agent": row["agent"], "session": row["session"],
                "status": row["status"], "counts": self._counts(row["id"]), "created_at": _iso(row["created_ts"]),
                "updated_at": _iso(row["updated_ts"]), "ready_at": _iso(row["ready_ts"]), "url": row["url"]}

    def _touch(self, pid: str, **values: Any) -> None:
        values = {"updated_ts": self.clock(), **values}
        self.db.execute(f"UPDATE proposals SET {', '.join(k + ' = ?' for k in values)} WHERE id = ?", (*values.values(), pid))

    # ------------------------------------------------------------------ opening and adding
    def open(self, uri: str, request: str, *, title: str = "", agent: str = "", session: str = "", bind: bool = True,
             changes: Optional[Sequence[Mapping[str, Any]]] = None) -> dict[str, Any]:
        """Open a proposal about ``uri``. With ``bind`` and a ``session``, the write calls of that session go into it."""
        kind, ident = self._kind_of(uri)
        doc = self.document(uri)
        if doc is MISSING:
            raise AppError("not_found", f"{uri} does not exist.")
        if not title and kind.title is not None:
            title = str(kind.title(self.context(), ident) or "")
        if not title and isinstance(doc, dict):
            title = str(doc.get("title") or doc.get("name") or "")
        now, pid = self.clock(), new_ulid()
        with self._lock, self.db.tx():
            if bind and session:
                self.db.execute("UPDATE proposals SET bound = 0 WHERE session = ? AND bound = 1", (session,))
            self.db.insert("proposals", {
                "id": pid, "uri": _uri(self.app, kind.name, ident), "title": title[:200], "revision": _digest(doc),
                "request": str(request or "").strip()[:2000], "agent": agent[:80], "session": session[:120],
                "bound": int(bool(bind and session)), "url": str(kind.url(ident, "") if kind.url else "")[:500],
                "created_ts": now, "updated_ts": now})
            if changes:
                self._add(pid, changes)
        return self.get(pid, check=False)

    def add(self, pid: str, changes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Add changes written by hand: ``{path, after | op: "delete" | op: "insert", quote?, reason, depends_on?, ref?}``.
        All of them or none."""
        with self._lock:
            row = self._row(pid)
            if row["status"] == WITHDRAWN:
                raise AppError("conflict", "This proposal was withdrawn.", hint="Open another one.")
            with self.db.tx():
                added, skipped = self._add(pid, changes)
                self._touch(pid, **({"status": OPEN} if row["status"] == CLOSED else {}))
            self._schedule()
            return {"ok": True, "proposal": self._summary(self._row(pid)), "changes": [_brief(c) for c in added], "unchanged": skipped}

    def _add(self, pid: str, items: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
        row, docs, refs = self._row(pid), {}, {}
        added: list[dict[str, Any]] = []
        skipped: list[str] = []
        if not isinstance(items, (list, tuple)) or not items:
            raise AppError("invalid_arguments", "changes must be a list with at least one change.")
        for at, item in enumerate(items):
            if not isinstance(item, Mapping):
                raise AppError("invalid_arguments", f"Change {at + 1} is not an object.")
            uri = str(item.get("uri") or row["uri"])
            try:
                made = self._prepare(uri, item, docs)
            except AppError as error:
                raise AppError(error.code, f"Change {at + 1} ({item.get('path') or '?'}): {error.message}", hint=error.hint,
                               status=error.status, details={**error.details, "index": at}) from None
            if not made:
                skipped.append(str(item.get("path") or ""))
                continue
            current = self._changes(pid)
            depends = [self._resolve_dep(d, refs, current) for d in item.get("depends_on") or []]
            stored = []
            for change in made:
                change["depends_on"] = [*depends, *(d for d in self._needed(change, [*current, *stored]) if d not in depends)]
                change["reason"] = str(item.get("reason") or change.get("reason") or "")
                self._replace_same(change, current, docs)
                stored.append(self._insert(pid, change))
            if item.get("ref"):
                refs[str(item["ref"])] = [c["id"] for c in stored]
            added += stored
        return added, skipped

    def _needed(self, change: Mapping[str, Any], current: Sequence[dict[str, Any]]) -> list[str]:
        """What a new change cannot do without: what its place says and what its app adds."""
        out = _implied(change, current)
        extra = self._kind_of(str(change["uri"]))[0].needs
        if extra is not None:
            waiting = [c for c in current if c["status"] in (PENDING, STALE) and c["uri"] == change["uri"]]
            known = {c["id"] for c in waiting}
            out += [i for i in extra(change, waiting) or () if i in known and i not in out]
        return out

    @staticmethod
    def _resolve_dep(dep: Any, refs: Mapping[str, list[str]], current: Sequence[dict[str, Any]]) -> str:
        if str(dep) in refs:
            return refs[str(dep)][0]
        for change in current:
            if dep in (change["id"], change["n"]) or str(dep) == str(change["n"]):
                return change["id"]
        raise AppError("invalid_arguments", f"depends_on names {dep!r}, which is not in this proposal.")

    def _replace_same(self, change: dict[str, Any], current: Sequence[dict[str, Any]], docs: dict[str, Any]) -> None:
        """A second pending change over the same place takes the place of the first."""
        for other in current:
            if other["status"] not in (PENDING, STALE) or other["uri"] != change["uri"] or other["path"] != change["path"]:
                continue
            if change["op"] == "call" or other["op"] == "call":
                continue
            if change.get("anchor") and other["anchor"]:
                text = self._value(change["uri"], change["path"], docs)
                spot = locate(text, other["anchor"])[0] if isinstance(text, str) else None
                start = change["anchor"]["start"]
                end = start + len(change["anchor"]["quote"])
                if spot is not None and (spot[1] < start or spot[0] > end or (spot[1] == start or spot[0] == end) and spot[0] != start):
                    continue
            self._drop(other)

    def _prepare(self, uri: str, item: Mapping[str, Any], docs: dict[str, Any]) -> list[dict[str, Any]]:
        """The stored form of one change written by hand (several when a long text is split)."""
        path = join_path(split_path(str(item.get("path") or "")))
        parts = split_path(path)
        uri = _uri(self.app, *self._names(uri))
        if uri not in docs:
            docs[uri] = self.document(uri)
        doc = docs[uri]
        if doc is MISSING:
            raise AppError("not_found", f"{uri} does not exist.")
        if not parts:
            raise AppError("invalid_arguments", "Say the place with path.", hint="Places: " + ", ".join(_places(doc)))
        now, op = walk(doc, parts), str(item.get("op") or "")
        if op not in ("", "set", "insert", "delete"):
            raise AppError("invalid_arguments", f"op is set, insert or delete, not {op!r}.")
        base = {"uri": uri, "path": path, "label": str(item.get("label") or "") or self._label(uri, path, docs)}
        parent = walk(doc, parts[:-1]) if parts[-1] != AFTER else None
        if op == "delete":
            if now is MISSING:
                raise AppError("not_found", "There is nothing there to take out.")
            at = _index_of(parent, parts[-1]) if isinstance(parent, list) else -1
            return [{**base, "op": "delete", "before": now, "position": _position(parent, at) if at >= 0 else None}]
        if "after" not in item:
            raise AppError("invalid_arguments", "The change needs after (the new value).")
        after = _plain(item["after"])
        if now is MISSING:
            if isinstance(parent, list) and isinstance(after, dict) and op != "set":
                position = item.get("position") if isinstance(item.get("position"), Mapping) else \
                    {"after": parent[-1]["id"] if parent else None}
                after = {"id": parts[-1], **after}
                return [{**base, "op": "insert", "after": after, "position": {"after": position.get("after"), "index": len(parent)}}]
            if not isinstance(parent, dict):
                raise AppError("not_found", "That place does not exist.", hint="Places: " + ", ".join(_places(doc)))
        elif op == "insert":
            raise AppError("conflict", "There is already something in that place.")
        if item.get("quote") is not None or isinstance(item.get("anchor"), Mapping):
            return self._passage(base, now, after, item)
        if same(now, after):
            return []
        return [{**base, **step} for step in _set_steps(now, after, item.get("split") is not False, self._kind_of(uri)[0].split, path)]

    def _names(self, uri: str) -> tuple[str, str]:
        kind, ident = self._kind_of(uri)
        return kind.name, ident

    @staticmethod
    def _passage(base: dict[str, Any], now: Any, after: Any, item: Mapping[str, Any]) -> list[dict[str, Any]]:
        if not isinstance(now, str) or not isinstance(after, str):
            raise AppError("invalid_arguments", "quote only works on a text, with a text in after.")
        given = dict(item.get("anchor") or {})
        quote = str(item.get("quote") if item.get("quote") is not None else given.get("quote") or "")
        anchor = {"quote": quote, "prefix": str(item.get("prefix") or given.get("prefix") or ""),
                  "suffix": str(item.get("suffix") or given.get("suffix") or ""), "start": given.get("start")}
        if quote and not anchor["prefix"] and not anchor["suffix"]:
            spots = _find_all(now, quote)
            if len(spots) > 1 and anchor["start"] not in spots:
                raise AppError("invalid_arguments", f"The quoted text appears {len(spots)} times.",
                               hint="Quote more words, or add prefix with the words before it.")
            spot = ((spots[0] if anchor["start"] not in spots else anchor["start"]),) if spots else None
            spot = (spot[0], spot[0] + len(quote)) if spot else None
        else:
            spot, _why = locate(now, anchor)
        if spot is None:
            raise AppError("not_found", "The quoted text is not there.", hint="Copy it exactly as it is now.")
        if now[spot[0]:spot[1]] == after:
            return []
        return [{**base, "op": "set", "anchor": make_anchor(now, *spot), "before": now[spot[0]:spot[1]], "after": after}]

    # ------------------------------------------------------------------ checking against what is there now
    def _check(self, change: dict[str, Any], docs: dict[str, Any], by_id: Mapping[str, dict[str, Any]]) -> tuple[Optional[str], Any]:
        """``(None, _)`` when the change still fits, or the reason it does not and the value there is now."""
        for dep in change["depends_on"]:
            if dep in by_id and by_id[dep]["status"] in (STALE,):
                return "dependency", None
        if change["op"] == "call":
            return (None, None) if change["tool"] in self._tools or not self._tools else ("gone", None)
        parts = split_path(change["path"])
        try:
            now = self._value(change["uri"], change["path"], docs)
        except AppError:
            return "gone", None
        waits = any(by_id[d]["status"] == PENDING and by_id[d]["op"] == "insert" for d in change["depends_on"] if d in by_id)
        if change["op"] == "insert":
            if now is not MISSING:
                return "already", now
            if not parts:
                return None, None
            return (None, None) if waits or self._value(change["uri"], join_path(parts[:-1]), docs) is not MISSING else ("gone", None)
        if waits:
            return None, None
        if change["op"] == "delete":
            if now is MISSING:
                return "already", None
            return (None, None) if same(now, change["before"]) else ("changed", now)
        if parts and parts[-1] == AFTER:
            if now is MISSING:
                return "gone", None
            if same(now, change["after"]):
                return "already", now
            target = change["after"]
            if target is not None and self._value(change["uri"], join_path((*parts[:-2], target)), docs) is MISSING \
                    and not any(by_id[d]["op"] == "insert" for d in change["depends_on"] if d in by_id):
                return "gone", now
            return None, None
        if change["anchor"]:
            if not isinstance(now, str):
                return "gone", None
            spot, why = locate(now, change["anchor"])
            if spot is not None:
                return None, None
            return ("already" if _already_there(now, change) else why), _around(now, change["anchor"])
        if now is MISSING and change["before"] is not None:
            return "gone", None
        if same(now, change["before"]):
            return None, None
        return ("already" if same(now, change["after"]) else "changed"), now

    def _refresh(self, pid: str, changes: Optional[list[dict[str, Any]]] = None, docs: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
        """Compare the waiting changes with the app and mark those that no longer fit (or fit again)."""
        changes = self._changes(pid) if changes is None else changes
        docs = {} if docs is None else docs
        by_id = {c["id"]: c for c in changes}
        with self.db.tx():
            for change in changes:
                if change["status"] not in (PENDING, STALE):
                    continue
                why, now = self._check(change, docs, by_id)
                status = STALE if why else PENDING
                if (status, why) != (change["status"], change["stale_reason"]) or not same(now, change["current"]):
                    self._save(change, status=status, stale_reason=why, current=None if now is MISSING else now)
        return changes

    # ------------------------------------------------------------------ reading
    def get(self, pid: str, *, check: bool = True) -> dict[str, Any]:
        with self._lock:
            row = self._row(pid)
            changes = self._changes(pid)
            if check and row["status"] in (OPEN, READY):
                with self.db.tx():
                    self._refresh(pid, changes)
            return {"ok": True, **self._summary(row), "changes": [_public(c) for c in changes]}

    def list(self, *, uri: str = "", status: Union[str, Sequence[str]] = "", limit: int = 50, check: bool = False) -> dict[str, Any]:
        wanted = [s for s in (status.split(",") if isinstance(status, str) else status) if s] or [OPEN, READY]
        self._show_idle()
        sql = f"SELECT * FROM proposals WHERE status IN ({','.join('?' for _ in wanted)})"
        values: list[Any] = list(wanted)
        if uri:
            sql, values = sql + " AND (uri = ? OR id IN (SELECT proposal_id FROM changes WHERE uri = ?))", [*values, uri, uri]
        rows = self.db.query(sql + " ORDER BY COALESCE(ready_ts, updated_ts) DESC LIMIT ?", (*values, max(1, min(int(limit), 500))))
        if check:
            for row in rows:
                with self._lock, self.db.tx():
                    self._refresh(row["id"])
        items = [self._summary(r) for r in rows]
        return {"ok": True, "app": self.app, "proposals": items,
                "counts": {"proposals": len(items), "pending": sum(i["counts"][PENDING] for i in items)}}

    # ------------------------------------------------------------------ showing it
    def ready(self, pid: str, summary: str = "") -> dict[str, Any]:
        """The agent is done: show the proposal. One without changes is withdrawn."""
        with self._lock:
            row = self._row(pid)
            counts = self._counts(pid)
            if not counts["total"]:
                self._touch(pid, status=WITHDRAWN, bound=0)
                return {"ok": True, "empty": True, "proposal": self._summary(self._row(pid))}
            first = row["status"] != READY
            self._touch(pid, status=READY, bound=0, ready_ts=self.clock(), **({"summary": str(summary).strip()[:1000]} if summary else {}))
            row = self._row(pid)
        if first:
            self.emit("proposal.ready", {"proposal": pid, "uri": row["uri"], "title": row["title"][:120], "request": row["request"][:200],
                                         "agent": row["agent"], "pending": counts[PENDING]})
        return {"ok": True, "proposal": self._summary(row)}

    def withdraw(self, pid: str) -> dict[str, Any]:
        with self._lock:
            self._row(pid)
            self._touch(pid, status=WITHDRAWN, bound=0)
            row = self._row(pid)
        self.emit("proposal.closed", {"proposal": pid, "uri": row["uri"], "status": WITHDRAWN})
        return {"ok": True, "proposal": self._summary(row)}

    def _show_idle(self) -> None:
        for row in self.db.query("SELECT id FROM proposals WHERE status = ? AND updated_ts < ?", (OPEN, self.clock() - IDLE_READY_S)):
            if self._counts(row["id"])[PENDING]:
                self.ready(row["id"])

    def _schedule(self) -> None:
        """An agent that never says it is done: its proposal is shown after :data:`IDLE_READY_S` without changes."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(IDLE_READY_S + 5, self._idle)
            self._timer.daemon = True
            self._timer.start()

    def _idle(self) -> None:
        try:
            self._show_idle()
        except Exception:  # noqa: BLE001 - the next list tries again
            log.debug("idle proposals not shown", exc_info=True)

    # ------------------------------------------------------------------ deciding
    def _pick(self, changes: Sequence[dict[str, Any]], wanted: Any, statuses: Sequence[str]) -> list[dict[str, Any]]:
        if wanted in (None, "", []):
            return []
        if wanted == "all":
            return [c for c in changes if c["status"] == PENDING]
        out = []
        for one in wanted if isinstance(wanted, (list, tuple)) else [wanted]:
            found = next((c for c in changes if c["id"] == str(one) or str(c["n"]) == str(one)), None)
            if found is None:
                raise AppError("not_found", f"There is no change {one} in this proposal.")
            if found["status"] in statuses and found not in out:
                out.append(found)
        return out

    def decide(self, pid: str, *, keep: Any = None, discard: Any = None, by: str = "person") -> dict[str, Any]:
        """Keep and discard changes. A kept change is written with the app's own function; a discarded one touches
        nothing. What a kept change depends on is kept too; what depends on a discarded one is discarded too."""
        with self._lock:
            self._row(pid)
            docs: dict[str, Any] = {}
            changes = self._refresh(pid, docs=docs)
            by_id = {c["id"]: c for c in changes}
            chosen = self._pick(changes, keep, (PENDING, STALE))
            refused = self._pick(changes, discard, (PENDING, STALE))
            if {c["id"] for c in chosen} & {c["id"] for c in refused}:
                raise AppError("invalid_arguments", "A change cannot be kept and discarded at once.")
            result: dict[str, Any] = {"ok": True, "kept": [], "also_kept": [], "discarded": [], "also_discarded": [], "stale": [], "failed": []}
            also = self._closure(refused, changes, down=True)
            for change in [*refused, *also]:
                self._save(change, status=DISCARDED, decided_ts=self.clock(), decided_by=by, stale_reason=None)
            result["discarded"], result["also_discarded"] = [c["id"] for c in refused], [c["id"] for c in also]
            picked = {c["id"] for c in chosen}
            needed = [c for c in self._closure(chosen, changes, down=False) if c["id"] not in picked]
            for group in self._groups(_ordered([*needed, *chosen], by_id)):
                self._keep(pid, group, changes, by_id, by, result)
            result["also_kept"] = [i for i in result["kept"] if i not in picked]
            result["kept"] = [i for i in result["kept"] if i in picked]
            kept = [*result["kept"], *result["also_kept"]]
            dropped = [*result["discarded"], *result["also_discarded"]]
            if kept or dropped:
                self.db.insert("decisions", {"proposal_id": pid, "ts": self.clock(), "by": by, "kept": _dump(kept), "discarded": _dump(dropped)})
            self._refresh(pid)
            row = self._settle(pid)
            result["proposal"] = self._summary(row)
        self._told(row, result["proposal"]["counts"])
        return result

    @staticmethod
    def _closure(start: Sequence[dict[str, Any]], changes: Sequence[dict[str, Any]], *, down: bool) -> list[dict[str, Any]]:
        """Down: the waiting changes that depend on ``start``. Up: the waiting ones it depends on."""
        by_id = {c["id"]: c for c in changes}
        seen, todo, out = {c["id"] for c in start}, list(start), []
        while todo:
            one = todo.pop()
            near = [c for c in changes if one["id"] in c["depends_on"]] if down else [by_id[d] for d in one["depends_on"] if d in by_id]
            for c in near:
                if c["id"] not in seen and c["status"] in (PENDING, STALE):
                    seen.add(c["id"])
                    out.append(c)
                    todo.append(c)
        return out

    @staticmethod
    def _groups(changes: Sequence[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        """Passages of one text are written together, so that the app keeps one revision and not ten."""
        groups: list[list[dict[str, Any]]] = []
        where: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for change in changes:
            key = (change["uri"], change["path"])
            if change["op"] == "set" and change["anchor"] and not change["depends_on"]:
                if key in where:
                    where[key].append(change)
                    continue
                where[key] = [change]
                groups.append(where[key])
            else:
                groups.append([change])
        return groups

    def _keep(self, pid: str, group: list[dict[str, Any]], changes: list[dict[str, Any]], by_id: dict[str, dict[str, Any]],
              by: str, result: dict[str, Any]) -> None:
        docs: dict[str, Any] = {}
        ready = []
        for change in group:
            blocked = [d for d in change["depends_on"] if d in by_id and by_id[d]["status"] != KEPT]
            if blocked:
                result["failed"].append({"id": change["id"], "code": "dependency", "error": "It depends on a change that is not kept.", "needs": blocked})
                continue
            why, now = self._check(change, docs, by_id)
            if why:
                self._save(change, status=STALE, stale_reason=why, current=None if now is MISSING else now)
                result["stale"].append({"id": change["id"], "stale_reason": why, "current": None if now is MISSING else now})
                continue
            ready.append(change)
        if not ready:
            return
        try:
            applied = self._write(pid, ready, changes, docs)
        except Exception as error:  # noqa: BLE001 - one change that the app refuses does not stop the others
            if not isinstance(error, (AppError, ValueError, LookupError)):
                log.exception("could not apply %s", ready[0]["id"])
            result["failed"] += [{"id": c["id"], "code": getattr(error, "code", "failed"), "error": str(getattr(error, "message", error))[:300]} for c in ready]
            return
        for change, record in zip(ready, applied):
            self._save(change, status=KEPT, stale_reason=None, current=None, applied=record, decided_ts=self.clock(), decided_by=by)
            result["kept"].append(change["id"])

    # ------------------------------------------------------------------ writing with the app's functions
    def _put(self, uri: str, path: str, op: str, value: Any, after: Any = None, change: Optional[dict[str, Any]] = None) -> Any:
        kind, ident = self._kind_of(uri)
        if not path and not kind.whole:
            raise AppError("unsupported", f"{self.app} cannot create or delete a {kind.name} from a proposal.")
        return kind.apply(self.context(), Ref(uri, kind.name, ident, path, op, after, change or {}), value)

    def _place(self, change: Mapping[str, Any], docs: dict[str, Any]) -> Any:
        """The id a new item goes after: the proposed one or, when it is gone, the one now in its place."""
        position = change.get("position") or {}
        parts = split_path(change["path"])
        items = self._value(change["uri"], join_path(parts[:-1]), docs) if parts else None
        if not isinstance(items, list) or not items:
            return None
        wanted = position.get("after")
        if wanted is None:
            return None
        if _index_of(items, str(wanted)) >= 0:
            return wanted
        at = max(0, min(int(position.get("index") or len(items)), len(items)))
        return items[at - 1].get("id") if at else None

    def _write(self, pid: str, group: list[dict[str, Any]], changes: list[dict[str, Any]], docs: dict[str, Any]) -> list[dict[str, Any]]:
        """Write a group of changes that fit and say, for each, what is needed to take it back."""
        first = group[0]
        uri, path = first["uri"], first["path"]
        if first["op"] == "call":
            return [self._run_call(first)]
        if first["op"] == "set" and first["anchor"]:
            text = self._value(uri, path, docs)
            spots = [(locate(text, c["anchor"])[0], c["after"]) for c in group]
            new, moved = _splice(text, spots)
            self._put(uri, path, "set", new, change=first)
            fresh = self._value(uri, path, {})
            if isinstance(fresh, str) and fresh != new:            # the app tidied the text: find each passage again
                moved = [locate(fresh, make_anchor(new, *m))[0] or m for m in moved]
                new = fresh
            self._shift(uri, path, text, new, spots, {c["id"] for c in group}, changes)
            return [{"anchor": make_anchor(new, *m)} for m in moved]
        value = MISSING if first["op"] == "delete" else first["after"]
        after = self._place(first, docs) if first["op"] == "insert" else None
        record: dict[str, Any] = {}
        if first["op"] == "set" and self._value(uri, path, docs) is MISSING:
            record["created"] = True
        made = self._put(uri, path, first["op"], value, after, first)
        if first["op"] == "insert" and made and str(made) != path:
            record["path"] = str(made)
            self._rename(changes, first, str(made))
            path = str(made)
        if first["op"] != "delete":
            now = self._value(uri, path, {})
            if now is not MISSING and not same(now, first["after"]):
                record["value"] = now                              # the app stored it its own way
        return [record]

    def _shift(self, uri: str, path: str, old: str, new: str, spots: list[tuple[tuple[int, int], str]], own: set[str],
               live: Sequence[dict[str, Any]] = ()) -> None:
        """The other passages of this text (in any proposal) get the context they have now."""
        rows = self.db.query("SELECT * FROM changes WHERE uri = ? AND path = ? AND anchor IS NOT NULL AND status IN (?, ?)",
                             (uri, path, PENDING, KEPT))
        for row in rows:
            change = self._change(row)
            if change["id"] in own:
                continue
            anchor = (change["applied"] or {}).get("anchor") if change["status"] == KEPT else change["anchor"]
            spot = locate(old, anchor)[0] if anchor else None
            if spot is None or any(s[0] < spot[1] and spot[0] < s[1] for s, _new in spots):
                continue
            by = sum(len(text) - (s[1] - s[0]) for s, text in spots if s[1] <= spot[0])
            fresh = make_anchor(new, spot[0] + by, spot[1] + by)
            if fresh["quote"] != anchor["quote"]:
                continue
            moved = {"applied": {**change["applied"], "anchor": fresh}} if change["status"] == KEPT else {"anchor": fresh}
            self._save(change, **moved)
            for one in live:
                if one["id"] == change["id"]:
                    one.update(moved)

    def _rename(self, changes: list[dict[str, Any]], source: dict[str, Any], path: str) -> None:
        """The app gave a new item another id: what pointed at the proposed one points at it."""
        old, new = split_path(source["path"]), split_path(path)
        if not old or not new:
            return
        was, now = old[-1], new[-1]

        def swap(value: Any) -> Any:
            if isinstance(value, dict):
                return {k: swap(v) for k, v in value.items()}
            if isinstance(value, list):
                return [swap(v) for v in value]
            return now if isinstance(value, str) and value == was else value

        for change in changes:
            if change["id"] == source["id"] or change["status"] not in (PENDING, STALE) \
                    or (source["id"] not in change["depends_on"] and change["uri"] != source["uri"]):
                continue
            parts = split_path(change["path"])
            values: dict[str, Any] = {}
            if parts[:len(old)] == old:
                values["path"] = join_path((*new, *parts[len(old):]))
            if change["position"]:
                values["position"] = swap(change["position"])
            if parts and parts[-1] == AFTER or change["op"] in ("insert", "set") and source["id"] in change["depends_on"]:
                values["after"] = swap(change["after"])
            if change["arguments"] and source["id"] in change["depends_on"]:
                values["arguments"] = swap(change["arguments"])
            if values:
                self._save(change, **values)

    def _run_call(self, change: dict[str, Any]) -> dict[str, Any]:
        """Run a stored call; with the tool's accountability hooks it can be taken back."""
        if self._call is None:
            raise AppError("unsupported", "This app cannot run stored calls.")
        ctx, tool, args = self.context(), self._tools.get(change["tool"]), dict(change["arguments"] or {})
        record: dict[str, Any] = {}
        validated = before = None
        if tool is not None and getattr(tool, "undo", None) is not None:
            from .agentkit import validate_arguments
            validated = validate_arguments(tool, args)
            if tool.capture is not None:
                before = tool.capture(ctx, validated)
        result = self._call(ctx, change["tool"], args)
        if hasattr(result, "__await__"):                           # an asynchronous tool; this runs in a worker thread
            import asyncio

            async def whole(pending: Any = result) -> Any:
                return await pending

            result = asyncio.run(whole())
        if tool is not None and getattr(tool, "undo", None) is not None:
            tracked: dict[str, Any] = {}
            if tool.track is not None:
                import inspect
                wants = "ctx" in inspect.signature(tool.track).parameters
                tracked = dict((tool.track(validated, result, ctx=ctx) if wants else tool.track(validated, result)) or {})
            ids = agent_journal.result_ids(result) + [str(i) for i in tracked.get("ids") or []]
            record["undo"] = {"kind": "write", "tool": change["tool"], "before": before, "ids": list(dict.fromkeys(ids)),
                              "objects": list(tracked.get("objects") or agent_journal.default_objects(args, result)),
                              "etag": str(tracked.get("etag") or "")}
        record["result"] = agent_journal.summarize_args(result)
        return record

    # ------------------------------------------------------------------ undoing a decision
    def undo(self, pid: str, changes: Any = None, *, by: str = "person") -> dict[str, Any]:
        """Take back decisions: a kept change is written back, a discarded one waits again. Without ``changes``, the last
        decision that still stands."""
        with self._lock:
            self._row(pid)
            rows = self._changes(pid)
            by_id = {c["id"]: c for c in rows}
            last = None
            if changes in (None, "", []):
                last = self.db.one("SELECT * FROM decisions WHERE proposal_id = ? AND undone = 0 ORDER BY id DESC LIMIT 1", (pid,))
                if last is None:
                    raise AppError("not_found", "There is no decision to undo.")
                chosen = [by_id[i] for i in [*_load(last["kept"], []), *_load(last["discarded"], [])]
                          if i in by_id and by_id[i]["status"] in (KEPT, DISCARDED)]
            else:
                chosen = [c for c in self._pick(rows, changes, (KEPT, DISCARDED))]
            more = []
            for change in chosen:                                  # what rests on a kept change goes with it
                if change["status"] == KEPT:
                    more += [c for c in rows if change["id"] in c["depends_on"] and c["status"] == KEPT and c not in chosen and c not in more]
            result: dict[str, Any] = {"ok": True, "undone": [], "also_undone": [], "conflicts": []}
            for change in reversed(_ordered([*chosen, *more], by_id)):
                if change["status"] == KEPT:
                    try:
                        self._take_back(change, rows)
                    except AppError as error:
                        result["conflicts"].append({"id": change["id"], "code": error.code, "error": error.message})
                        continue
                self._save(change, status=PENDING, stale_reason=None, current=None, applied=None, decided_ts=None, decided_by=None)
                result["also_undone" if change in more else "undone"].append(change["id"])
            if last is not None and not result["conflicts"]:
                self.db.execute("UPDATE decisions SET undone = 1 WHERE id = ?", (last["id"],))
            self._refresh(pid)
            row = self._settle(pid)
            result["proposal"] = self._summary(row)
            if result["conflicts"] and not result["undone"]:
                raise AppError("conflict", result["conflicts"][0]["error"], details={"conflicts": result["conflicts"]},
                               hint="Look at it as it is now: undoing would lose a later edit.")
        self._told(row, result["proposal"]["counts"])
        return result

    def _take_back(self, change: dict[str, Any], rows: list[dict[str, Any]]) -> None:
        applied, docs = change["applied"] or {}, {}
        edited = AppError("conflict", f"«{change['label'] or change['path']}» was edited after it was kept.")
        if change["op"] == "call":
            tool = self._tools.get(change["tool"])
            if not applied.get("undo") or tool is None or tool.undo is None:
                raise AppError("unsupported", f"{change['tool']} cannot be undone.")
            tool.undo(self.context(), applied["undo"])
            return
        uri, path = change["uri"], applied.get("path") or change["path"]
        now = self._value(uri, path, docs)
        if change["op"] == "set" and change["anchor"]:
            spot = locate(now, applied["anchor"])[0] if isinstance(now, str) else None
            if spot is None:
                raise edited
            text, _moved = _splice(now, [(spot, change["before"] or "")])
            self._put(uri, path, "set", text, change=change)
            self._shift(uri, path, now, text, [(spot, change["before"] or "")], {change["id"]}, rows)
            self._save(change, anchor=make_anchor(text, spot[0], spot[0] + len(change["before"] or "")))
            return
        expected = applied["value"] if "value" in applied else change["after"]
        if change["op"] == "delete":
            if now is not MISSING:
                raise AppError("conflict", "There is something in its place again.")
            position = change["position"]
            made = self._put(uri, path, "insert" if position else "set", change["before"], self._place(change, docs) if position else None, change)
            if made and str(made) != path:
                self._save(change, path=str(made), before={**change["before"], "id": split_path(str(made))[-1]})
            return
        if split_path(path)[-1:] == (AFTER,):
            if now is MISSING:
                raise edited
            items = self._value(uri, join_path(split_path(path)[:-2]), docs)
            back = change["before"]
            if back is not None and (not isinstance(items, list) or _index_of(items, str(back)) < 0):
                raise AppError("conflict", "The item it followed is gone.")
            self._put(uri, path, "set", back, change=change)
            return
        if not same(now, expected):
            raise edited
        if change["op"] == "insert" or applied.get("created"):
            self._put(uri, path, "delete", MISSING, change=change)
        else:
            self._put(uri, path, "set", change["before"], change=change)

    def _settle(self, pid: str) -> Any:
        row, counts = self._row(pid), self._counts(pid)
        if row["status"] in (READY, CLOSED):
            self._touch(pid, status=READY if counts[PENDING] else CLOSED)
        else:
            self._touch(pid)
        return self._row(pid)

    def _told(self, row: Any, counts: dict[str, int]) -> None:
        self.emit("proposal.changed", {"proposal": row["id"], "uri": row["uri"], "counts": counts})
        if row["status"] == CLOSED:
            self.emit("proposal.closed", {"proposal": row["id"], "uri": row["uri"], "status": CLOSED})

    # ------------------------------------------------------------------ a normal call, as a proposal
    def plan(self, name: str, arguments: dict[str, Any], *, write: bool, agent: str = "", session: str = "", mode: str = "",
             proposal: str = "", reason: str = "") -> Optional[Callable[[], dict[str, Any]]]:
        """How to answer a tool call that belongs to a proposal, or None to run it as always. Takes the reserved
        arguments ``_mode`` and ``_proposal`` out of ``arguments``."""
        mode = str(arguments.pop("_mode", "") or mode or "").strip().lower()
        proposal = str(arguments.pop("_proposal", "") or proposal or "").strip()
        if mode in ("apply", "direct"):
            return None
        bound = None
        if proposal:
            bound = self._row(proposal)
        elif session:
            bound = self.db.one("SELECT * FROM proposals WHERE session = ? AND bound = 1 AND status IN (?, ?, ?) ORDER BY created_ts DESC LIMIT 1",
                                (session, OPEN, READY, CLOSED))
        if not write:
            waits = bound is not None and self._sandbox is not None and self._rehearse(name) and self._counts(bound["id"])[PENDING]
            return (lambda: self._branch_read(bound["id"], name, arguments)) if waits else None
        if bound is None and mode != "propose":
            return None
        return lambda: self._propose(bound, name, arguments, agent, session, reason)

    def _touched(self, name: str, arguments: Mapping[str, Any], result: Any, extra: Iterable[str] = ()) -> list[str]:
        found = list(extra)
        if self._things is not None:
            found += [str(u) for u in self._things(name, dict(arguments), result) or []]
        else:
            for source in (arguments, result if isinstance(result, Mapping) else {}):
                for kind in self.kinds:
                    value = source.get(f"{kind}_id")
                    if isinstance(value, (str, int)) and str(value):
                        found.append(_uri(self.app, kind, value))
        return list(dict.fromkeys(_uri(self.app, *self._names(u)) for u in found if u))

    def _target(self, bound: Any, name: str, arguments: Mapping[str, Any], agent: str, session: str, reason: str, about: str = "") -> Any:
        """The proposal a call goes to: the given one, the one of this session or agent, or a new one."""
        if bound is not None:
            if bound["status"] == WITHDRAWN:
                raise AppError("conflict", "That proposal was withdrawn.", hint="Open another one with proposal_open.")
            return bound
        uris = [_uri(self.app, *self._names(about))] if about else self._touched(name, arguments, None)
        for uri in uris:
            row = self.db.one("SELECT * FROM proposals WHERE uri = ? AND status = ? AND agent = ? AND session = ? ORDER BY created_ts DESC LIMIT 1",
                              (uri, OPEN, agent, session))
            if row is not None:
                return row
        if session:
            row = self.db.one("SELECT * FROM proposals WHERE session = ? AND status = ? ORDER BY created_ts DESC LIMIT 1", (session, OPEN))
            if row is not None:
                return row
        if not uris:
            raise AppError("invalid_arguments", f"{name} does not say what it changes.",
                           hint="Open a proposal first with proposal_open and pass its id.")
        return self._row(self.open(uris[0], reason or name.replace("_", " "), agent=agent, session=session)["id"])

    def _propose(self, bound: Any, name: str, arguments: dict[str, Any], agent: str, session: str, reason: str) -> dict[str, Any]:
        with self._lock:
            said, about = self._translate(self.context(), name, dict(arguments)) if self._translate is not None else None, ""
            if isinstance(said, Mapping):
                about, said = str(said.get("uri") or ""), said.get("changes") or []
            row = self._target(bound, name, arguments, agent, session, reason, about)
            pid = row["id"]
            rehearsed = None
            if said is None and self._sandbox is not None and self._call is not None and self._rehearse(name):
                rehearsed = self._rehearsal(pid, name, arguments)
            with self.db.tx():
                if said is not None:
                    result: Any = {"ok": True, "proposed": True}
                    given = [{"reason": reason, **({"uri": about} if about else {}), **c} for c in said]
                    touched = self._add(pid, given)[0] if given else []
                elif rehearsed is None:
                    result = {"ok": True, "proposed": True}
                    touched = [self._store_call(pid, row, name, arguments, reason)]
                else:
                    result, steps, base, after = rehearsed
                    touched = self._fold(pid, steps, base, after, reason)
                self._touch(pid, **({"status": OPEN, "ready_ts": None} if row["status"] == CLOSED else {}))
            self._schedule()
            counts = self._counts(pid)
        result = dict(result) if isinstance(result, dict) else {"result": result}
        result["proposal"] = {"id": pid, "changes": [c["n"] for c in touched], "pending": counts[PENDING], "applied": False}
        return result

    def _store_call(self, pid: str, row: Any, name: str, arguments: dict[str, Any], reason: str) -> dict[str, Any]:
        uris = [u for u in self._touched(name, arguments, None)] or [row["uri"]]
        tool = self._tools.get(name)
        label = str(getattr(tool, "description", "") or name).strip().splitlines()[0]
        current = self._changes(pid)
        inside = json.dumps(arguments, ensure_ascii=False, default=str)
        needs = [c["id"] for c in current if c["op"] == "insert" and c["status"] in (PENDING, STALE)
                 and split_path(c["path"]) and json.dumps(split_path(c["path"])[-1], ensure_ascii=False) in inside]
        return self._insert(pid, {"uri": uris[0], "op": "call", "path": "", "label": label[:200], "reason": reason, "tool": name,
                                  "arguments": arguments, "after": agent_journal.summarize_args(arguments), "depends_on": needs})

    @contextlib.contextmanager
    def _inside(self) -> Iterator[Any]:
        """The app's transaction, always rolled back, with the family silent."""
        token = _rehearsing.set(True)
        try:
            with family.muted():
                try:
                    with self._sandbox(self.context()) as conn:  # type: ignore[misc]
                        yield conn
                        raise _Rollback()
                except _Rollback:
                    pass
        finally:
            _rehearsing.reset(token)

    def _materialise(self, pid: str) -> None:
        """Put the waiting changes of a proposal in place (only inside :meth:`_inside`)."""
        changes = self._changes(pid)
        by_id = {c["id"]: c for c in changes}
        waiting = [c for c in changes if c["status"] == PENDING and c["op"] != "call"]
        for group in self._groups(_ordered(waiting, by_id)):
            docs: dict[str, Any] = {}
            uri, path, first = group[0]["uri"], group[0]["path"], group[0]
            if first["op"] == "set" and first["anchor"]:
                text = self._value(uri, path, docs)
                spots = [(locate(text, c["anchor"])[0], c["after"]) for c in group] if isinstance(text, str) else []
                spots = [s for s in spots if s[0] is not None]
                if spots:
                    self._put(uri, path, "set", _splice(text, spots)[0], change=first)
                continue
            if self._check({**first, "depends_on": []}, docs, by_id)[0]:
                continue
            self._put(uri, path, first["op"], MISSING if first["op"] == "delete" else first["after"],
                      self._place(first, docs) if first["op"] == "insert" else None, first)

    def _branch_read(self, pid: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """A read that sees the proposal's own waiting changes."""
        with self._lock:
            result: Any = None
            with self._inside():
                self._materialise(pid)
                result = self._call(self.context(), name, arguments)  # type: ignore[misc]
        result = dict(result) if isinstance(result, dict) else {"result": result}
        return {**result, "proposal": {"id": pid, "applied": False}}

    def _rehearsal(self, pid: str, name: str, arguments: dict[str, Any]) -> Optional[tuple[Any, dict[str, list], dict, dict]]:
        """Run the tool in the sandbox: ``(result, steps, base, after)`` or None when it reaches outside it."""
        known = [c["uri"] for c in self._changes(pid) if c["status"] == PENDING and c["op"] != "call"]
        uris = self._touched(name, arguments, None, [self._row(pid)["uri"], *known])
        start: dict[str, Any] = {}
        after: dict[str, Any] = {}
        outside: set[str] = set()
        result: Any = None
        try:
            with self._inside() as conn:
                self._materialise(pid)
                start = {u: self.document(u) for u in uris}
                with self._watching(conn, outside):
                    result = self._call(self.context(), name, dict(arguments))  # type: ignore[misc]
                    if hasattr(result, "__await__"):
                        if hasattr(result, "close"):
                            result.close()
                        return None
                if not outside:
                    after = {u: self.document(u) for u in self._touched(name, arguments, result, uris)}
        except family.Muted as reach:
            log.info("%s is stored whole: it calls %s", name, reach)
            return None
        if outside:
            log.info("%s is stored whole: it writes %s", name, ", ".join(sorted(outside)))
            return None
        base = {u: self.document(u) for u in after}
        steps = {}
        for uri, doc in after.items():
            before = start.get(uri, base[uri])
            if before is MISSING or doc is MISSING:
                if before is doc:
                    continue
                if not self._kind_of(uri)[0].whole:
                    return None
                steps[uri] = [{"op": "insert" if before is MISSING else "delete", "parts": (), "before": before, "after": doc}]
            else:
                steps[uri] = diff(before, doc)
        return result, steps, base, after

    @contextlib.contextmanager
    def _watching(self, conn: Any, outside: set[str]) -> Iterator[None]:
        """Note the tables written that ``load`` does not reflect (only when the app declared ``covers``)."""
        if self._covers is None or not isinstance(conn, sqlite3.Connection):
            yield
            return
        covers = self._covers
        writes = (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE)

        def seen(action: int, table: Any, _column: Any, _db: Any, trigger: Any) -> int:
            if action in writes and trigger is None and table and not str(table).startswith("sqlite_") \
                    and not any(fnmatch.fnmatchcase(str(table), pattern) for pattern in covers):
                outside.add(str(table))
            return sqlite3.SQLITE_OK

        conn.set_authorizer(seen)
        try:
            yield
        finally:
            conn.set_authorizer(None)

    def _fold(self, pid: str, steps: dict[str, list], base: dict, after: dict, reason: str) -> list[dict[str, Any]]:
        """Turn what a rehearsed tool did into changes of the proposal, joined with those it already had."""
        touched: list[dict[str, Any]] = []
        for uri, found in steps.items():
            labels = {uri: after[uri] if after[uri] is not MISSING else base[uri]}
            for step in found:
                parts, path = tuple(step["parts"]), join_path(step["parts"])
                waiting = [c for c in self._changes(pid) if c["uri"] == uri and c["status"] in (PENDING, STALE) and c["op"] != "call"]
                above = next((c for c in waiting if c["op"] in ("insert", "set") and not c["anchor"] and _under(parts, split_path(c["path"]))
                              and (c["path"] != path or c["op"] == "insert")), None)
                if above is not None:                              # inside something already proposed: that value grows
                    value = walk(after[uri], split_path(above["path"]))
                    if value is MISSING:
                        self._drop(above)
                        for c in waiting:
                            if above["id"] in c["depends_on"]:
                                self._drop(c)
                    else:
                        above_parts = split_path(above["path"])
                        items = walk(after[uri], above_parts[:-1]) if above["op"] == "insert" and above_parts else None
                        place = {"position": _position(items, _index_of(items, above_parts[-1]))} if isinstance(items, list) else {}
                        self._save(above, after=value, **place)
                        touched.append(above)
                    continue
                same_place = [c for c in waiting if _under(split_path(c["path"]), parts)]
                before, value = walk(base[uri], parts), walk(after[uri], parts)
                if same(before, value) and (before is MISSING) == (value is MISSING):
                    for c in same_place:                           # back to how it was: nothing to propose
                        self._drop(c)
                    continue
                new: list[dict[str, Any]]
                if value is MISSING:
                    new = [{"op": "delete", "before": before, "position": step.get("position")}]
                elif before is MISSING and (step["op"] == "insert" or not parts):
                    new = [{"op": "insert", "after": value, "position": step.get("position")}]
                else:
                    new = _set_steps(before, value, True, self._kind_of(uri)[0].split, path)
                for c in same_place:
                    twin = next((s for s in new if c["path"] == path and c["op"] == s["op"] and same(c["after"], s.get("after"))
                                 and same(c["before"], s.get("before")) and _quote_of(c) == _quote_of(s)), None)
                    if twin is not None:
                        new.remove(twin)
                    else:
                        self._drop(c)
                label = self._label(uri, path, labels)
                current = self._changes(pid)
                for one in new:
                    change = {"uri": uri, "path": path, "label": label, "reason": reason, **one}
                    change["depends_on"] = self._needed(change, current)
                    touched.append(self._insert(pid, change))
                    current.append(touched[-1])
        return list({c["id"]: c for c in touched}.values())

    # ------------------------------------------------------------------ the common tools
    def catalog(self) -> list[dict[str, Any]]:
        """The catalogue entries of the common tools, marked ``x-common: proposals`` so that whoever joins the
        catalogues of several apps shows them once."""
        kinds = ", ".join(f"hoard://{self.app}/{k}/<id>" for k in self.kinds)
        return [{"name": name, "description": text.replace("{kinds}", kinds), "inputSchema": schema, "x-common": "proposals",
                 "annotations": {"readOnlyHint": read, "destructiveHint": False, "idempotentHint": read, "openWorldHint": False}}
                for name, (text, read, schema) in COMMON_TOOLS.items()]

    def has_tool(self, name: str) -> bool:
        return name in COMMON_TOOLS

    def call_tool(self, name: str, arguments: Mapping[str, Any], *, agent: str = "", session: str = "") -> dict[str, Any]:
        a = dict(arguments or {})
        pid = str(a.get("proposal") or "")
        if name != "proposal_open" and name != "proposal_list" and not pid:
            raise AppError("invalid_arguments", "Say which proposal.", hint="proposal_list gives the ids.")
        if name == "proposal_open":
            return self.open(str(a.get("uri") or ""), str(a.get("request") or ""), title=str(a.get("title") or ""), agent=agent,
                             session=session, changes=a.get("changes"))
        if name == "proposal_add":
            return self.add(pid, a.get("changes") or [])
        if name == "proposal_ready":
            return self.ready(pid, str(a.get("summary") or ""))
        if name == "proposal_list":
            return self.list(uri=str(a.get("uri") or ""), status=a.get("status") or "", limit=int(a.get("limit") or 50))
        if name == "proposal_get":
            return self.get(pid)
        if name == "proposal_decide":
            return self.decide(pid, keep=a.get("keep"), discard=a.get("discard"), by=agent or "agent")
        if name == "proposal_undo":
            return self.undo(pid, a.get("changes"), by=agent or "agent")
        raise AppError("not_found", f"Unknown tool: {name}")


def _mime(value: Any) -> str:
    """Only pictures, sound, video and plain text are served as themselves."""
    text = str(value or "")
    return text if re.fullmatch(r"(image/(png|jpeg|webp|gif|svg\+xml|avif)|audio/[\w.+-]+|video/[\w.+-]+|text/plain)", text) else "application/octet-stream"


def _digest(doc: Any) -> str:
    return hashlib.sha256((_dump(doc) or "").encode("utf-8")).hexdigest()[:12]


def _public(change: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in change.items() if k != "applied"}


def _brief(change: dict[str, Any]) -> dict[str, Any]:
    return {k: change[k] for k in ("id", "n", "op", "path", "label", "before", "after", "status") if change.get(k) is not None}


def _under(parts: Sequence[str], root: Sequence[str]) -> bool:
    return tuple(parts[:len(root)]) == tuple(root)


def _quote_of(change: Mapping[str, Any]) -> Any:
    anchor = change.get("anchor")
    return (anchor.get("quote"), anchor.get("prefix")) if anchor else None


def _set_steps(before: Any, after: Any, split: bool, cut: Optional[Callable[..., Any]] = None, path: str = "") -> list[dict[str, Any]]:
    """One change for a value, or one per passage for a long text (cut by the app when it knows better)."""
    if split and cut is not None and isinstance(before, str) and isinstance(after, str):
        found = cut(path, before, after)
        if found is not None:
            return [{"op": "set", "anchor": make_anchor(before, int(s["start"]), int(s["end"])), "before": before[int(s["start"]):int(s["end"])],
                     "after": str(s["after"]), **{k: str(s[k]) for k in ("label", "reason") if s.get(k)}} for s in found]
    if split and isinstance(before, str) and isinstance(after, str) and before.strip() and after.strip() \
            and (len(before) >= SPLIT_FROM or "\n" in before.strip()):
        steps = text_steps(before, after)
        if steps and sum(e - s for s, e, _t in steps) < len(before):
            return [{"op": "set", "anchor": make_anchor(before, s, e), "before": before[s:e], "after": text} for s, e, text in steps]
    return [{"op": "set", "before": None if before is MISSING else before, "after": after}]


def _splice(text: str, spots: Sequence[tuple[tuple[int, int], str]]) -> tuple[str, list[tuple[int, int]]]:
    """``text`` with each passage replaced, and where each replacement ended up (in the given order)."""
    order = sorted(range(len(spots)), key=lambda i: spots[i][0])
    out, at, moved = [], 0, {}
    length = 0
    for i in order:
        (start, end), new = spots[i]
        start = max(start, at)
        out.append(text[at:start])
        length += start - at
        moved[i] = (length, length + len(new))
        out.append(new)
        length += len(new)
        at = max(at, end)
    out.append(text[at:])
    return "".join(out), [moved[i] for i in range(len(spots))]


def _already_there(text: str, change: Mapping[str, Any]) -> bool:
    after = change.get("after")
    if not isinstance(after, str) or not after:
        return False
    return locate(text, {**change["anchor"], "quote": after})[0] is not None


def _around(text: str, anchor: Mapping[str, Any]) -> str:
    """What is now where the passage was (its line), for the person to compare."""
    at = max(0, min(int(anchor.get("start") or 0), len(text)))
    start = text.rfind("\n", 0, at) + 1
    end = text.find("\n", at + len(str(anchor.get("quote") or "")))
    return text[start:end if end >= 0 else len(text)][:400]


def _implied(change: Mapping[str, Any], current: Sequence[dict[str, Any]]) -> list[str]:
    """The waiting inserts this change needs: it lives inside one, an item is moved behind one, or its new value names one
    (a question of a new topic). A new item proposed behind another new one does not need it (without it, it goes where
    that one would have been)."""
    parts = split_path(change.get("path") or "")
    value = json.dumps(change.get("after"), ensure_ascii=False, default=str) if change["op"] in ("insert", "set") else ""
    beside = change.get("after") if parts[-1:] == (AFTER,) else None
    siblings = parts[:-2]
    out = []
    for other in current:
        if other["op"] != "insert" or other["status"] not in (PENDING, STALE) or other["uri"] != change["uri"]:
            continue
        there = split_path(other["path"])
        if parts == there:
            continue
        if _under(parts, there) or (beside is not None and there == (*siblings, str(beside))) \
                or (there and len(there[-1]) >= NAMED_ID and json.dumps(there[-1], ensure_ascii=False) in value):
            out.append(other["id"])
    return out


def _ordered(changes: Sequence[dict[str, Any]], by_id: Mapping[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """What others depend on first, then in the order they were proposed."""
    wanted = {c["id"]: c for c in sorted(changes, key=lambda c: c["n"])}
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    def visit(change: dict[str, Any]) -> None:
        if change["id"] in seen:
            return
        seen.add(change["id"])
        for dep in change["depends_on"]:
            if dep in wanted:
                visit(wanted[dep])
        out.append(change)

    for change in wanted.values():
        visit(change)
    return out


def _places(doc: Any, limit: int = 12) -> list[str]:
    """A few paths of a document, to help an agent that got one wrong."""
    out: list[str] = []

    def visit(value: Any, parts: tuple[str, ...]) -> None:
        if len(out) >= limit:
            return
        if isinstance(value, dict) and value:
            for key, inner in value.items():
                if key != "id":
                    visit(inner, (*parts, str(key)))
        elif is_items(value):
            visit(value[0], (*parts, str(value[0]["id"])))
        elif parts:
            out.append(join_path(parts))

    visit(doc, ())
    return out


#: name -> (description, read only, input schema); the text is shared with the Node apps (``proposal-tools.json``)
COMMON_TOOLS: dict[str, tuple[str, bool, dict[str, Any]]] = {
    name: (tool["description"], tool["readOnly"], tool["inputSchema"]) for name, tool in json.loads(PROPOSAL_TOOLS_JSON).items()}


def install_fastapi(app: Any, proposals: Proposals, *, path: str = PATH, script: bool = True) -> dict[str, Any]:
    """Add the routes of the contract to a FastAPI/Starlette app, ahead of any catch-all, and the web element."""
    import asyncio

    from starlette.responses import JSONResponse, Response

    def answer(work: Callable[[], dict[str, Any]]) -> Any:
        try:
            body, status = work(), 200
        except AppError as error:
            body, status = {"ok": False, **error.to_dict()}, error.status
        return JSONResponse(body, status_code=status, headers={"Cache-Control": "no-store"})

    async def body_of(request: Any) -> dict[str, Any]:
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            body = {}
        return body if isinstance(body, dict) else {}

    async def index(request: Any) -> Any:
        q = request.query_params
        if request.method == "GET":
            limit = q.get("limit") or "50"
            return await asyncio.to_thread(answer, lambda: proposals.list(
                uri=q.get("uri") or "", status=q.get("status") or "", limit=int(limit) if limit.isdigit() else 50, check=bool(q.get("uri"))))
        body = await body_of(request)
        return await asyncio.to_thread(answer, lambda: proposals.open(
            str(body.get("uri") or ""), str(body.get("request") or ""), title=str(body.get("title") or ""),
            agent=str(body.get("agent") or ""), session=str(body.get("session") or ""), changes=body.get("changes")))

    async def one(request: Any) -> Any:
        return await asyncio.to_thread(answer, lambda: proposals.get(request.path_params["pid"]))

    async def act(request: Any) -> Any:
        pid, verb, body = request.path_params["pid"], request.path_params["verb"], await body_of(request)
        work = {"changes": lambda: proposals.add(pid, body.get("changes") or []),
                "ready": lambda: proposals.ready(pid, str(body.get("summary") or "")),
                "decide": lambda: proposals.decide(pid, keep=body.get("keep"), discard=body.get("discard")),
                "undo": lambda: proposals.undo(pid, body.get("changes")),
                "withdraw": lambda: proposals.withdraw(pid)}.get(verb)
        if work is None:
            return JSONResponse({"ok": False, "error": "Not found.", "code": "not_found"}, status_code=404)
        return await asyncio.to_thread(answer, work)

    async def blob(request: Any) -> Any:
        try:
            file = proposals.blob_path(request.path_params["sha"])
        except AppError as error:
            return JSONResponse({"ok": False, **error.to_dict()}, status_code=error.status)
        return Response(await asyncio.to_thread(file.read_bytes), media_type=_mime(request.query_params.get("mime")),
                        headers={"Cache-Control": "private, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff",
                                 "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox"})

    async def script_route(_request: Any) -> Any:
        from .proposals_element import PROPOSALS_JS
        return Response(PROPOSALS_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})

    routes = getattr(getattr(app, "router", None), "routes", None)
    count = len(routes) if isinstance(routes, list) else 0
    app.add_route(path, index, methods=["GET", "POST"], include_in_schema=False)
    app.add_route(path + "/blob/{sha}", blob, methods=["GET"], include_in_schema=False)
    app.add_route(path + "/{pid}", one, methods=["GET"], include_in_schema=False)
    app.add_route(path + "/{pid}/{verb}", act, methods=["POST"], include_in_schema=False)
    if script:
        app.add_route(SCRIPT_PATH, script_route, methods=["GET"], include_in_schema=False)
    if isinstance(routes, list) and len(routes) > count:
        ours = routes[count:]
        del routes[count:]
        routes[0:0] = ours
    return {"installed": True, "path": path, "script": SCRIPT_PATH if script else None}


__all__ = ["Proposals", "Ref", "MISSING", "rehearsing", "install_fastapi", "diff", "walk", "text_steps", "sentences", "locate",
           "make_anchor", "split_path", "join_path", "same", "COMMON_TOOLS", "PATH", "SCRIPT_PATH", "STORE_FILE", "AFTER"]
