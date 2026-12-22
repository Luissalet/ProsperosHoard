"""What the agents changed in an app, place by place, and the way back.

The record is the write journal the app already keeps (:mod:`hoard_link.agent_journal`). A write of an agent is read
twice with the app's own ``load`` (the one it gives for proposals), before and after, and its line keeps the difference:
``changes``, a list of steps with their place, their value before and their value after. Undoing takes those steps back
with the app's own ``apply``, so a part can be undone, what somebody edited later is seen and left alone, and nothing
depends on a hand-written handler per tool. The contract is ``docs/commons/undo.md``.

* :class:`Changes` is the engine of one app (``proposals.changes``): :meth:`~Changes.begin` / :meth:`~Changes.end` around
  a write, :meth:`~Changes.plan` (a preview: nothing changes) and :meth:`~Changes.apply`.
* :func:`fold` turns journal rows and kept proposals into *lines* with their state. It needs no app: the Hub reads the
  files of a stopped app with it (:func:`read_folder`).

**Undoing twice, or half way.** An undo is a line of the journal too, with its own steps, so undoing *that* is redoing.
Before touching a thing the engine writes down what it is about to do (``undoing``) and afterwards what it did (``undo``).
If the app dies in between, the next call compares each place with both values and writes down what really happened; the
same ``op`` called again finishes the rest and never repeats what was done.

Standard library only.
"""

from __future__ import annotations

import contextlib
import difflib
import gzip
import json
import logging
import re
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Sequence
from urllib.parse import parse_qsl
from urllib.parse import quote as _quote

from . import agent_journal, family
from .agentkit import AppError
from .atomic import write_bytes_atomic
from .fam_proposals import (AFTER, DISCARDED, KEPT, MISSING, STORE_FILE, _around, _dump, _index_of, _load, _parse, _plain, _set_steps, _splice, _stays, diff, join_path, locate, make_anchor, place_in, same, sentences, split_path, text_steps, walk)
from .ids import id_time, is_ulid, new_ulid

log = logging.getLogger("hoard_link.undo")

ROUTE = "/api/agent/changes"
FOLDER = "agent_changes"           # the steps of a line that is too long for the journal
MAX_INLINE = 96 * 1024
MAX_STEPS = 4000
SHOWN = 400                        # characters of a value in a list
ORDER = "@order"                   # the place of a list's own order: ``slides/@order``
LONG_MS = 5000                     # a call that took longer may hold something the person did meanwhile
CLOCK_SLACK_S = 2.0
UNDONE_BY = "undo"                 # ``decided_by`` of a kept change that was taken back from here

WRITE, UNDO, UNDOING, OP = "write", "undo", "undoing", "op"      # kinds of journal line


# ---------------------------------------------------------------------------------------------------------------------
# steps
# ---------------------------------------------------------------------------------------------------------------------

def steps_between(before: Any, after: Any, uri: str, kind: Any = None) -> list[dict[str, Any]]:
    """What turned one reading of a thing into another. A long text gives one step per passage, with the passage found from
    both sides: ``anchor`` in the old text and ``back`` in the new one. A key that is not in a step means «nothing there»."""
    if before is MISSING or after is MISSING:
        if before is after:
            return []
        made = {"uri": uri, "op": "insert" if before is MISSING else "delete", "path": "", "whole": bool(getattr(kind, "whole", False))}
        made["after" if before is MISSING else "before"] = after if before is MISSING else before
        return [made]
    out: list[dict[str, Any]] = []
    for step in _tidy(before, after):
        old, new, path = step["before"], step["after"], join_path(step["parts"])
        base = {"uri": uri, "op": step["op"], "path": path}
        if step["op"] == "set" and isinstance(old, str) and isinstance(new, str):
            passages = _passages(old, new, path, getattr(kind, "split", None))
            if passages:
                out += [{**base, **p} for p in passages]
                continue
        if old is not MISSING:
            base["before"] = old
        if new is not MISSING:
            base["after"] = new
        for key in ("position", "names"):
            if step.get(key):
                base[key] = step[key]
        out.append(base)
    return out


def _tidy(before: Any, after: Any) -> list[dict[str, Any]]:
    """:func:`fam_proposals.diff` with every move inside one list told as one change, its order."""
    out: list[dict[str, Any]] = []
    seen: set[tuple[str, ...]] = set()
    for step in diff(before, after):
        if step["parts"][-1:] != (AFTER,):
            out.append(step)
            continue
        where = tuple(step["parts"][:-2])
        if where not in seen:
            seen.add(where)
            old, new = walk(before, where) if where else before, walk(after, where) if where else after
            names = {str(i["id"]): str(i.get("title") or i.get("name") or i.get("text") or i["id"])[:60] for i in [*old, *new]}
            out.append({"op": "order", "parts": (*where, ORDER), "before": _ids(old), "after": _ids(new), "names": names})
    return out


def _ids(items: Any) -> list[str]:
    return [str(i.get("id")) for i in items if isinstance(i, Mapping)] if isinstance(items, list) else []


def _sorted(items: list[Any], wanted: Sequence[str]) -> list[Any]:
    """``items`` in the order of ``wanted``; one that is not in it stays behind the one it follows now."""
    by_id, now = {str(i["id"]): i for i in items}, _ids(items)
    out = [i for i in wanted if i in by_id]
    for at, one in enumerate(now):
        if one not in out:
            out.insert(out.index(now[at - 1]) + 1 if at else 0, one)
    return [by_id[i] for i in out]


def way_back(steps: Sequence[tuple[Any, Mapping[str, Any]]]) -> list[tuple[Any, Mapping[str, Any]]]:
    """The steps of one write (``(key, step)``, in their order) in the order they are taken back: values, orders, what came in goes
    out, and what was taken out comes back from the first to the last, so that each finds the one it followed."""
    def of(*ops: str) -> list[tuple[Any, Mapping[str, Any]]]:
        return [p for p in steps if p[1].get("op") in ops]

    return [*reversed(of("set")), *reversed(of("order")), *reversed(of("insert")), *of("delete")]


def _passages(old: str, new: str, path: str, split: Any = None) -> list[dict[str, Any]]:
    try:
        found = _set_steps(old, new, True, split, path)
    except Exception:  # noqa: BLE001 - an app's own cut never stops the record
        log.debug("could not cut %s", path, exc_info=True)
        return []
    if found and not any(c.get("anchor") for c in found) and len(sentences(old)) > 1 and new.strip():
        found = [{"anchor": make_anchor(old, a, b), "before": old[a:b], "after": text} for a, b, text in text_steps(old, new)]
    if not found or not all(c.get("anchor") for c in found):       # a short text is one change for a person to read, not to take back
        return []
    spots = [((c["anchor"]["start"], c["anchor"]["start"] + len(c["before"])), c["after"]) for c in found]
    text, moved = _splice(old, spots)
    if text != new:
        return []
    return [{"before": c["before"], "after": c["after"], "anchor": c["anchor"], "back": make_anchor(new, *m), **({"label": c["label"]} if c.get("label") else {})}
            for c, m in zip(found, moved)]


def overlap(left: str, right: str) -> bool:
    """Two places touch: the same one, or one inside the other. The order of a list is a place of its own."""
    a, b = (parts if parts[-1:] != (AFTER,) else (*parts[:-2], ORDER) for parts in (split_path(left), split_path(right)))
    n = min(len(a), len(b))
    return a[:n] == b[:n]


_WORD = re.compile(r"\w+|\s+|[^\w\s]", re.U)


def merge_words(base: str, mine: str, other: str) -> Optional[str]:
    """``mine`` with what turns ``base`` into ``other`` on top, word by word; None when both touch the same words."""
    if mine == base:
        return other
    if other == base or mine == other:
        return mine
    a, b, c = _WORD.findall(base), _WORD.findall(mine), _WORD.findall(other)

    def hunks(new: list[str]) -> list[tuple[int, int, list[str]]]:
        return [(i1, i2, new[j1:j2]) for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, new, autojunk=False).get_opcodes() if tag != "equal"]

    left, right = hunks(b), hunks(c)
    for s1, e1, _x in left:
        for s2, e2, _y in right:
            if s1 <= e2 and s2 <= e1:
                return None
    out, at = [], 0
    for start, end, words in sorted([*left, *right], key=lambda h: (h[0], h[1])):
        out += a[at:start]
        out += words
        at = end
    return "".join(out + a[at:])


def _region(text: str, anchor: Mapping[str, Any]) -> Optional[tuple[int, int]]:
    """Where a passage was, by what surrounded it, when its own words are no longer there."""
    prefix, suffix, was = str(anchor.get("prefix") or ""), str(anchor.get("suffix") or ""), str(anchor.get("quote") or "")
    if not prefix and not suffix:
        return (0, len(text))
    head, tail = prefix[-24:], suffix[:24]
    starts = [m.end() for m in re.finditer(re.escape(head), text)] if head else [0]
    if not starts:
        return None
    start = min(starts, key=lambda s: abs(s - int(anchor.get("start") or 0)))
    if not tail:
        return (start, len(text))
    ends = [m.start() for m in re.finditer(re.escape(tail), text) if m.start() >= start]
    if not ends or ends[0] - start > max(400, 4 * len(was) + 200):
        return None
    return (start, ends[0])


def _slot(items: Any, position: Optional[Mapping[str, Any]]) -> Any:
    """The id an item that comes back goes behind: the one it followed or, when that is gone, the one now in its place."""
    if not isinstance(items, list) or not items or not position:
        return None
    wanted = position.get("after")
    if wanted is None:
        return None
    if _index_of(items, str(wanted)) >= 0:
        return wanted
    at = max(0, min(int(position.get("index") or 0), len(items)))
    return items[at - 1].get("id") if at else None


class Verdict:
    """What taking one step back means for a document: ``back`` (``doc`` is the new one), ``already`` (it is as before),
    ``gone`` (what it touched is no longer there), ``conflict`` (somebody changed it since)."""

    __slots__ = ("state", "doc", "reason", "now", "merged", "options")

    def __init__(self, state: str, doc: Any, reason: str = "", now: Any = MISSING, merged: Any = None, options: Sequence[str] = ()) -> None:
        self.state, self.doc, self.reason, self.now, self.merged, self.options = state, doc, reason, now, merged, tuple(options)


def take_back(doc: Any, step: Mapping[str, Any], choice: str = "") -> Verdict:
    """``doc`` without one step. ``choice``: ``force`` (the value of before whatever is there now) or ``merge`` (only what the
    step did, keeping the later words)."""
    parts, op = split_path(step.get("path") or ""), step["op"]
    before, after = step.get("before", MISSING), step.get("after", MISSING)
    if not parts:
        if op == "insert":
            if doc is MISSING:
                return Verdict("already", doc)
            if same(doc, after) or choice == "force":
                return Verdict("back", MISSING)
            return Verdict("conflict", doc, "changed", doc, options=("leave", "force"))
        if doc is MISSING:
            return Verdict("back", before)
        return Verdict("already", doc) if same(doc, before) else Verdict("conflict", doc, "occupied", doc, options=("leave",))
    if doc is MISSING:
        return Verdict("gone", doc)
    if op == "order":
        items = walk(doc, parts[:-1]) if len(parts) > 1 else doc
        if not isinstance(items, list):
            return Verdict("gone", doc)
        now = _ids(items)
        if [i for i in now if i in before] == [i for i in before if i in now]:
            return Verdict("already", doc)
        if [i for i in now if i in after] == [i for i in after if i in now] or choice == "force":
            return Verdict("back", place_in(doc, parts[:-1], _sorted(items, before)))
        return Verdict("conflict", doc, "changed", now, options=("leave", "force"))
    now = walk(doc, parts)
    if op == "insert":
        if now is MISSING:
            return Verdict("already", doc)
        if same(now, after) or choice == "force":
            return Verdict("back", place_in(doc, parts, MISSING))
        return Verdict("conflict", doc, "changed", now, options=("leave", "force"))
    parent = walk(doc, parts[:-1]) if len(parts) > 1 else doc
    if op == "delete":
        if now is not MISSING:
            return Verdict("already", doc) if same(now, before) else Verdict("conflict", doc, "occupied", now, options=("leave",))
        if parent is MISSING:
            return Verdict("gone", doc)
        return Verdict("back", place_in(doc, parts, before, _slot(parent, step.get("position"))))
    if parts[-1] == AFTER:
        if now is MISSING:
            return Verdict("gone", doc)
        if same(now, before):
            return Verdict("already", doc)
        items = walk(doc, parts[:-2]) if len(parts) > 2 else doc
        if before is not None and before is not MISSING and _index_of(items, str(before)) < 0:
            return Verdict("gone", doc)
        if same(now, after) or choice == "force":
            return Verdict("back", place_in(doc, parts, None if before is MISSING else before))
        return Verdict("conflict", doc, "changed", now, options=("leave", "force"))
    if step.get("back"):
        return _passage_back(doc, parts, now, step, choice)
    if now is MISSING and parent is MISSING:
        return Verdict("gone", doc)
    if same(now, after):
        return Verdict("already", doc) if same(before, after) else Verdict("back", place_in(doc, parts, before))
    if same(now, before):
        return Verdict("already", doc)
    if choice == "force":
        return Verdict("back", place_in(doc, parts, before))
    merged = merge_words(after, now, before) if all(isinstance(v, str) for v in (after, now, before)) else None
    if choice == "merge" and merged is not None:
        return Verdict("back", place_in(doc, parts, merged))
    return Verdict("conflict", doc, "changed", now, merged, ("leave", *(("merge",) if merged is not None else ()), "force"))


def _passage_back(doc: Any, parts: Sequence[str], text: Any, step: Mapping[str, Any], choice: str) -> Verdict:
    before, after = str(step.get("before") or ""), str(step.get("after") or "")
    if not isinstance(text, str):
        return Verdict("gone", doc)

    def put(spot: tuple[int, int], new: str) -> Verdict:
        return Verdict("back", place_in(doc, parts, _splice(text, [(spot, new)])[0]))

    spot, why = locate(text, step["back"])
    if spot is not None and (after or not before or locate(text, {**step["back"], "quote": before})[0] is None):
        return put(spot, before)
    old = locate(text, {**step["back"], "quote": before})[0] if before else spot
    if old is not None:
        return Verdict("already", doc)
    where = _region(text, step["back"])
    if where is None:
        return Verdict("conflict", doc, why, _around(text, step["back"]), options=("leave",)) if why == "ambiguous" else Verdict("gone", doc)
    now = text[slice(*where)]
    if not now.strip() and after.strip():                          # the passage was taken out later
        return Verdict("conflict", doc, "removed", now, options=("leave", "force")) if choice != "force" else put(where, before)
    if choice == "force":
        return put(where, before)
    merged = merge_words(after, now, before)
    if choice == "merge" and merged is not None:
        return put(where, merged)
    return Verdict("conflict", doc, "changed", now, merged, ("leave", *(("merge",) if merged is not None else ()), "force"))


# ---------------------------------------------------------------------------------------------------------------------
# lines: what the files say
# ---------------------------------------------------------------------------------------------------------------------

def kept_rows(query: Callable[[str], Iterable[Any]]) -> list[dict[str, Any]]:
    """The changes of agents that the person kept, one row per decision, from an app's ``proposals.db``."""
    asked = {r["id"]: r for r in query("SELECT * FROM proposals")}
    changes = {r["id"]: r for r in query("SELECT * FROM changes WHERE applied IS NOT NULL")}
    out = []
    for one in query("SELECT * FROM decisions WHERE undone = 0 ORDER BY id"):
        mine = [changes[i] for i in _load(one["kept"], []) if i in changes]
        whose = asked.get(one["proposal_id"])
        if not mine or whose is None:
            continue
        calls = [c for c in mine if c["op"] == "call"]
        base = {"kind": KEPT, "ts": one["ts"], "agent": whose["agent"], "session": whose["session"], "reason": whose["request"], "ok": True,
                "proposal": whose["id"], "tool": "", "titles": {whose["uri"]: whose["title"]}, "seen": "all"}
        steps, idle = [], set()
        for c in mine:
            if c["op"] == "call":
                continue
            applied, anchor = _load(c["applied"], {}) or {}, _load(c["anchor"])
            step = {"uri": c["uri"], "op": c["op"], "path": applied.get("path") or c["path"], "label": c["label"], "change": c["id"],
                    "reason": c["reason"], "whole": True}
            if c["before"] is not None and not applied.get("created"):
                step["before"] = _load(c["before"])
            if c["op"] != "delete":
                step["after"] = applied["value"] if "value" in applied else _load(c["after"])
            if c["op"] == "insert":
                step.pop("before", None)
            if anchor and applied.get("anchor"):
                step.update(anchor=anchor, back=applied["anchor"])
            if c["position"]:
                step["position"] = _load(c["position"])
            if c["status"] != KEPT:
                idle.add(len(steps))
            steps.append(step)
        if steps:
            out.append({**base, "id": f"p{one['id']}.{whose['id']}", "changes": steps, "idle": sorted(idle)})
        for c in calls:
            applied = _load(c["applied"], {}) or {}
            out.append({**base, "id": f"c.{c['id']}", "tool": c["tool"], "reason": c["reason"] or whose["request"], "changes": [], "change": c["id"],
                        "seen": "none", "args_summary": c["after"] or "", "idle_whole": c["status"] != KEPT,
                        **({"undoable": True, "record": applied["undo"], "objects": applied["undo"].get("objects") or []} if applied.get("undo") else {"undoable": False})})
    return out


def _uris_of(row: Mapping[str, Any], app: str) -> list[str]:
    """The things a row is about: those of its steps, or what its object paths (``deck:7/slide:3``) name."""
    found = [str(s.get("uri")) for s in row.get("changes") or () if s.get("uri")] + [u for u in (row.get("titles") or {}) if u]
    if not found:
        for path in row.get("objects") or ():
            kind, _, ident = str(path).split("/")[0].partition(":")
            if kind and ident and re.fullmatch(r"[A-Za-z][\w-]*", kind):
                found.append(f"hoard://{app}/{_quote(kind, safe='')}/{_quote(ident, safe='')}")
    return list(dict.fromkeys(found))


def undoable(row: Mapping[str, Any]) -> tuple[str, Optional[str]]:
    """``(yes | partly | no, why)`` as far as the row says: whether it can be taken back is known before trying."""
    steps, outside = row.get("changes") or (), bool(row.get("outside"))
    handler = bool(row.get("undoable"))
    if row.get("lost") or row.get("not_undoable_reason") == "snapshot_too_large" and not steps:
        return "no", "too_large"
    if handler:
        return ("partly", "sent") if outside else ("yes", None)
    if not steps:
        return "no", "sent" if outside else "no_record"
    fixed = [s for s in steps if not s.get("path") and not s.get("whole")]
    if len(fixed) == len(steps):
        return "no", "cannot_delete" if fixed[0]["op"] == "insert" else "cannot_restore"
    if outside:
        return "partly", "sent"
    if fixed:
        return "partly", "cannot_delete"
    return ("yes", None) if row.get("seen") == "all" or row.get("kind") == UNDO else ("partly", "seen_only")


def fold(rows: Sequence[Mapping[str, Any]], kept: Sequence[Mapping[str, Any]] = (), app: str = "") -> list[dict[str, Any]]:
    """Every line, oldest first, with its state. ``rows`` are the journal's, ``kept`` those of :func:`kept_rows`."""
    whole, some = agent_journal.undone_steps(rows)
    out = []
    for row in [*kept, *rows]:
        kind = row.get("kind", WRITE)
        if kind not in (WRITE, UNDO, KEPT) or not row.get("ok", True) and not (kind == WRITE and row.get("changes")):
            continue                                               # a call that failed half way still counts for what it changed
        steps, ident = row.get("changes") or [], str(row.get("id"))
        count = int(row.get("count") or len(steps))
        if not count and (kind == UNDO and row.get("links") is not None or kind == WRITE and row.get("seen") == "all" and not row.get("outside")):
            continue                                               # it changed nothing: there is nothing to tell
        gone = set(range(count)) if ident in whole else set(some.get(ident, ())) | set(row.get("idle") or ())
        every = ident in whole or bool(row.get("idle_whole")) or (count > 0 and len(gone) >= count)
        can, why = undoable(row)
        out.append({**row, "id": ident, "kind": kind, "steps": steps, "count": count, "undone_steps": gone, "can": can, "why": why,
                    "state": "undone" if every else "partly" if gone else "active", "uris": _uris_of(row, str(row.get("app") or app))})
    out.sort(key=lambda r: (float(r.get("ts") or 0), r["id"]))
    return out


def read_folder(data_dir: Any, app: str = "", rows: Optional[Sequence[Mapping[str, Any]]] = None) -> list[dict[str, Any]]:
    """The lines of an app from its files, without the app."""
    folder = Path(data_dir)
    if rows is None:
        rows = list(agent_journal.Journal(folder).entries())
    kept: list[dict[str, Any]] = []
    store = folder / STORE_FILE
    if store.is_file():
        try:
            conn = sqlite3.connect(f"{store.resolve().as_uri()}?mode=ro", uri=True, timeout=3.0)
            try:
                conn.row_factory = sqlite3.Row
                kept = kept_rows(lambda sql: conn.execute(sql).fetchall())
            finally:
                conn.close()
        except sqlite3.Error:
            log.debug("the proposals of %s could not be read", folder, exc_info=True)
    return fold(rows, kept, app)


def whole_steps(data_dir: Any, row: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The steps of a line with their whole values (they live beside the journal when they are long)."""
    name = str(row.get("changes_file") or "")
    if not re.fullmatch(r"[0-9A-Za-z._-]{1,80}\.json\.gz", name):
        return list(row.get("changes") or row.get("steps") or [])
    try:
        return json.loads(gzip.decompress((Path(data_dir) / FOLDER / name).read_bytes()))
    except (OSError, ValueError, EOFError):
        return []


# ---------------------------------------------------------------------------------------------------------------------
# showing a value
# ---------------------------------------------------------------------------------------------------------------------

def shown(value: Any, limit: Optional[int] = SHOWN) -> Any:
    """A value for a person: a text or a number as it is, an item by its name and its text."""
    if value is MISSING or value is None or isinstance(value, (bool, int, float)):
        return None if value is MISSING else value
    if isinstance(value, Mapping):
        if value.get("$blob"):
            value = str(value.get("name") or "")
        else:
            texts = [str(v) for k, v in value.items() if k != "id" and isinstance(v, (str, int, float)) and not isinstance(v, bool) and str(v).strip()]
            value = "\n".join(texts) or json.dumps(value, ensure_ascii=False, default=str)
    elif isinstance(value, (list, tuple)):
        value = ", ".join(str(shown(v, 80)) for v in value) if all(not isinstance(v, (Mapping, list)) for v in value) else \
            "\n".join(str(shown(v, 200)).split("\n")[0] for v in value)
    text = str(value)
    return text if limit is None or len(text) <= limit else text[:limit - 1] + "…"


def _value(step: Mapping[str, Any], key: str) -> Any:
    """The value of a step on one side; an order, by the names of its items."""
    value = step.get(key, MISSING)
    return "\n".join((step.get("names") or {}).get(i, i) for i in value) if step.get("op") == "order" and isinstance(value, list) else value


def public_step(n: int, step: Mapping[str, Any], undone: bool = False, limit: Optional[int] = SHOWN) -> dict[str, Any]:
    out = {"n": n, "uri": step.get("uri"), "op": step.get("op"), "path": step.get("path") or "", "label": step.get("label") or "",
           "before": shown(_value(step, "before"), limit), "after": shown(_value(step, "after"), limit), "undone": undone}
    if step.get("reason"):
        out["reason"] = step["reason"]
    if step.get("anchor"):
        out["context"] = [str(step["anchor"].get("prefix") or "")[-48:], str(step["anchor"].get("suffix") or "")[:48]]
    return out


def public_line(line: Mapping[str, Any], *, limit: Optional[int] = SHOWN, steps: int = 40) -> dict[str, Any]:
    titles = line.get("titles") or {}
    out = {"id": line["id"], "at": float(line.get("ts") or 0), "agent": line.get("agent") or "", "session": line.get("session") or "",
           "tool": line.get("tool") or "", "reason": line.get("reason") or "", "what": line["kind"], "state": line["state"],
           "undo": line["can"], "why": line["why"], "count": line["count"], "summary": line.get("args_summary") or "",
           "things": [{"uri": u, "title": titles.get(u) or ""} for u in line["uris"]],
           "steps": [public_step(n, s, n in line["undone_steps"], limit) for n, s in enumerate(line["steps"][:steps])]}
    for key in ("by", "op", "proposal"):
        if line.get(key):
            out[key] = line[key]
    if line.get("outside"):
        out["outside"] = True
    if float(line.get("ms") or 0) >= LONG_MS and line["count"]:
        out["took_s"] = round(float(line["ms"]) / 1000)
    return out


# ---------------------------------------------------------------------------------------------------------------------
# the engine
# ---------------------------------------------------------------------------------------------------------------------

class Watch:
    """One write under way: the things it may touch, as they were."""

    __slots__ = ("docs", "started", "session")

    def __init__(self, docs: dict[str, Any], started: float, session: str) -> None:
        self.docs, self.started, self.session = docs, started, session


class _Item:
    __slots__ = ("line", "n", "step", "state", "verdict", "clash", "choice", "by")

    def __init__(self, line: dict[str, Any], n: Optional[int], step: Optional[dict[str, Any]]) -> None:
        self.line, self.n, self.step = line, n, step
        self.state, self.verdict, self.clash, self.choice, self.by = "", None, None, "", None

    @property
    def key(self) -> str:
        return self.line["id"] if self.n is None else f"{self.line['id']}#{self.n}"


class Changes:
    """The record of what agents changed in one app, and undoing it.

    ``proposals`` gives how to read and write each type of thing (without it only the tools' own ``undo`` handlers work).
    ``tools`` are the app's :class:`~hoard_link.agentkit.Tool` by name; ``ctx()`` the object they receive."""

    def __init__(self, data_dir: Any, *, app: str, proposals: Any = None, tools: Optional[Mapping[str, Any]] = None,
                 ctx: Optional[Callable[[], Any]] = None, journal: Optional[agent_journal.Journal] = None, clock: Callable[[], float] = time.time) -> None:
        self.data_dir, self.app, self.proposals, self.clock = Path(data_dir), app, proposals, clock
        self.journal = journal or agent_journal.Journal(self.data_dir, app=app)
        self._tools, self._ctx = tools, ctx
        self.lock = proposals._lock if proposals is not None else threading.RLock()
        self._watches: list[Watch] = []
        self._guard = threading.Lock()
        self._recent: dict[str, list[str]] = {}
        self._busy: set[str] = set()
        self._written = 0

    # ------------------------------------------------------------------ the app
    @property
    def tools(self) -> Mapping[str, Any]:
        return self._tools if self._tools else (self.proposals._tools if self.proposals is not None else {})

    def attach(self, *, tools: Optional[Mapping[str, Any]] = None, ctx: Optional[Callable[[], Any]] = None,
               journal: Optional[agent_journal.Journal] = None) -> "Changes":
        """What the router knows and the proposals do not: the tools with their hooks, their context, the journal."""
        if tools:
            self._tools = tools
        self._ctx, self.journal = ctx or self._ctx, journal or self.journal
        return self

    def context(self) -> Any:
        return self._ctx() if self._ctx is not None else self.proposals.context() if self.proposals is not None else None

    def _kind(self, uri: str) -> Any:
        try:
            return self.proposals._kind_of(uri)[0] if self.proposals is not None else None
        except AppError:
            return None

    def _read(self, uri: str) -> Any:
        return self.proposals.document(uri) if self._kind(uri) is not None else MISSING

    def _title(self, uri: str, *docs: Any) -> str:
        kind = self._kind(uri)
        if kind is not None and kind.title is not None:
            try:
                found = str(kind.title(self.proposals.context(), _parse(uri)[2]) or "")
                if found:
                    return found[:200]
            except Exception:  # noqa: BLE001 - it may be gone
                pass
        for doc in docs:
            if isinstance(doc, Mapping) and (doc.get("title") or doc.get("name")):
                return str(doc.get("title") or doc.get("name"))[:200]
        return ""

    def _label(self, uri: str, step: Mapping[str, Any], old: Any, new: Any) -> str:
        if step.get("label"):
            return str(step["label"])
        try:
            return self.proposals._label(uri, step["path"], {uri: old if step["op"] == "delete" or new is MISSING else new})
        except Exception:  # noqa: BLE001
            return str(step.get("path") or "")

    def _trusted(self, tool: str) -> bool:
        """The app said this tool writes nothing but what ``load`` shows."""
        try:
            return bool(self.proposals is not None and tool not in getattr(self.proposals, "_own_undo", ()) and self.proposals._rehearse(tool))
        except Exception:  # noqa: BLE001
            return False

    def promise(self, tool: str, annotations: Optional[Mapping[str, Any]] = None) -> str:
        """``yes``, ``partly`` or ``no``: whether what a tool does can be taken back, known before it is called."""
        spec = self.tools.get(tool)
        if spec is not None and getattr(spec, "undo", None) is not None or self._trusted(tool):
            return "yes"
        notes = annotations or getattr(spec, "annotations", None) or {}
        if notes.get("openWorldHint") or self.proposals is None or not self.proposals.kinds:
            return "no"
        return "partly"

    # ------------------------------------------------------------------ recording
    def _touched(self, name: str, arguments: Mapping[str, Any], result: Any = None) -> list[str]:
        if self.proposals is None:
            return []
        try:
            return self.proposals._touched(name, arguments, result)
        except Exception:  # noqa: BLE001 - a call that names nothing we know is still a call
            log.debug("things of %s not known", name, exc_info=True)
            return []

    def _nearby(self, name: str, arguments: Mapping[str, Any]) -> list[str]:
        near = getattr(self.proposals, "_near", None)
        try:
            return [str(uri) for uri in near(name, dict(arguments)) or []] if near is not None else []
        except Exception:  # noqa: BLE001 - as with what it touches: the call goes on
            log.debug("what %s may touch is not known", name, exc_info=True)
            return []

    def looked(self, name: str, arguments: Mapping[str, Any], session: str) -> None:
        """An agent read something: the next write of its session that names only a part is probably about it."""
        if session:
            self._remember(session, self._touched(name, arguments))

    def _remember(self, session: str, uris: Sequence[str]) -> None:
        if not uris:
            return
        with self._guard:
            self._recent[session] = list(dict.fromkeys([*uris, *self._recent.pop(session, ())]))[:4]
            while len(self._recent) > 200:
                self._recent.pop(next(iter(self._recent)))

    def begin(self, name: str, arguments: Mapping[str, Any], *, session: str = "", uris: Iterable[str] = ()) -> Optional[Watch]:
        """Read the things a write may touch, just before it runs. ``session`` (or the agent) is who writes."""
        if self.proposals is None or not self.proposals.kinds:
            return None
        wanted = list(dict.fromkeys([*uris, *self._touched(name, arguments), *self._nearby(name, arguments)]))
        if not wanted and session:                                 # it names a part and not the thing: try the last ones of this session
            wanted = list(self._recent.get(session, ()))
        docs = {}
        for uri in wanted[:12]:
            try:
                docs[uri] = self._read(uri)
            except Exception:  # noqa: BLE001 - the write goes on; its line will say it was not seen
                log.warning("%s could not be read before %s", uri, name, exc_info=True)
        watch = Watch(docs, self.clock(), session)
        with self._guard:
            self._watches.append(watch)
        return watch

    def drop(self, watch: Optional[Watch]) -> None:
        with self._guard:
            if watch in self._watches:
                self._watches.remove(watch)

    def _makes(self, name: str, arguments: Mapping[str, Any], result: Any) -> Optional[str]:
        """The type of thing a call made, as the app says it (``""``: the call wrote nothing)."""
        says = getattr(self.proposals, "_creates", {}).get(name) if self.proposals is not None else None
        return says(result if isinstance(result, Mapping) else {}, arguments) if callable(says) else says

    def _born(self, uri: str, name: str, started: float, arguments: Mapping[str, Any], result: Any) -> bool:
        """The call made this thing: the app says so, or its id carries a time after the call began."""
        kind, ident = _parse(uri)[1:]
        if self._makes(name, arguments, result) == kind:
            return True
        made = getattr(self._kind(uri), "made", None)
        if made is not None:
            when = made(self.proposals.context(), ident)
            return when is not None and float(when) >= started - CLOCK_SLACK_S
        if callable(getattr(self.proposals, "_creates", {}).get(name)):        # the app looked at the answer: that thing was there
            return False
        return is_ulid(ident) and (id_time(ident) or 0) >= started - CLOCK_SLACK_S

    def end(self, watch: Optional[Watch], name: str, arguments: Mapping[str, Any], result: Any) -> dict[str, Any]:
        """What the write changed, ready for its journal line (``changes``, ``titles``, ``seen``, ``outside``)."""
        spec = self.tools.get(name)
        out: dict[str, Any] = {}
        if (getattr(spec, "annotations", None) or {}).get("openWorldHint"):
            out["outside"] = True
        if watch is None:
            return {**out, "seen": "none"}
        try:
            steps: list[dict[str, Any]] = []
            titles: dict[str, str] = {}
            after: dict[str, Any] = {}
            missed = False
            for uri in list(dict.fromkeys([*watch.docs, *self._touched(name, arguments, result)])):
                old = watch.docs.get(uri)
                if uri not in watch.docs:
                    if not self._born(uri, name, watch.started, arguments, result):
                        missed = missed or self._makes(name, arguments, result) != ""
                        continue
                    old = MISSING
                new = after[uri] = self._read(uri)
                found = steps_between(old, new, uri, self._kind(uri))
                for step in found:
                    step["label"] = self._label(uri, step, old, new)
                if found:
                    titles[uri] = self._title(uri, new, old)
                    steps += found
            with self._guard:                                      # another call on the same thing: this is not its doing
                for other in self._watches:
                    if other is not watch:
                        for step in steps:
                            if step["uri"] in other.docs:
                                other.docs[step["uri"]] = _forward(other.docs[step["uri"]], step)
        finally:
            self.drop(watch)
        if watch.session:
            self._remember(watch.session, [*titles, *(u for u in watch.docs if u not in titles)])
        return {**out, **self._packed(steps, most=MAX_STEPS), "titles": titles, "seen": "all" if self._trusted(name) and not missed else "part" if steps else "none"}

    def _packed(self, steps: list[dict[str, Any]], *, most: int = 0) -> dict[str, Any]:
        """The steps as a journal line keeps them; long ones go to a file and the line keeps how they begin."""
        if not steps:
            return {}
        if most and len(steps) > most:
            return {"changes": [_short(s) for s in steps[:20]], "count": len(steps), "lost": True}
        text = json.dumps(steps, ensure_ascii=False, separators=(",", ":"), default=str)
        if len(text) <= MAX_INLINE:
            return {"changes": steps}
        name = f"{new_ulid()}.json.gz"
        path = self.data_dir / FOLDER / name
        path.parent.mkdir(parents=True, exist_ok=True)
        write_bytes_atomic(path, gzip.compress(text.encode("utf-8"), 5))
        return {"changes": [_short(s) for s in steps[:200]], "count": len(steps), "changes_file": name}

    def record(self, *, tool: str, agent: str = "", session: str = "", reason: str = "", before: Mapping[str, Any], after: Optional[Mapping[str, Any]] = None,
               ms: int = 0) -> Optional[dict[str, Any]]:
        """Write a line for changes made outside a call (a background job): ``before`` maps each address to its document."""
        steps: list[dict[str, Any]] = []
        titles: dict[str, str] = {}
        for uri, old in before.items():
            new = after[uri] if after is not None and uri in after else self._read(uri)
            found = steps_between(old, new, uri, self._kind(uri))
            for step in found:
                step["label"] = self._label(uri, step, old, new)
            if found:
                titles[uri] = self._title(uri, new, old)
                steps += found
        if not steps:
            return None
        row = self.append({"kind": WRITE, "tool": tool, "agent": agent, "session": session, "reason": agent_journal.mask_text(reason)[:300], "ok": True,
                           "ms": ms, "objects": [], "undoable": False, **self._packed(steps, most=MAX_STEPS), "titles": titles, "seen": "all"})
        family.record_write(row)
        return row

    @contextlib.contextmanager
    def recording(self, *, tool: str, uris: Iterable[str], agent: str = "", session: str = "", reason: str = "") -> Iterator[None]:
        """Around the moment a background job writes: what changes in ``uris`` is recorded as that agent's."""
        wanted, t0 = list(dict.fromkeys(uris)), time.monotonic()
        before = {}
        for uri in wanted:
            with contextlib.suppress(Exception):
                before[uri] = self._read(uri)
        try:
            yield
        finally:
            try:
                self.record(tool=tool, agent=agent, session=session, reason=reason, before=before, ms=int((time.monotonic() - t0) * 1000))
            except Exception:  # noqa: BLE001 - the record never breaks the job
                log.exception("the changes of %s could not be recorded", tool)

    def note(self, watch: Optional[Watch], name: str, arguments: Mapping[str, Any], result: Any, *, agent: str = "", session: str = "", reason: str = "",
             ok: bool = True, error: str = "", ms: int = 0) -> dict[str, Any]:
        """The journal line of a call that :meth:`begin` was watching, for an app whose calls do not go through
        ``agentkit.make_agent_router``."""
        seen = self.end(watch, name, arguments, result if ok else None)
        row = self.append({
            "kind": WRITE, "tool": name, "agent": agent, "session": session, "reason": agent_journal.mask_text(reason)[:300], "ok": ok,
            "args_digest": agent_journal.digest_args(arguments), "args_summary": agent_journal.summarize_args(arguments), "ids": agent_journal.result_ids(result),
            "objects": agent_journal.default_objects(arguments, result), "error": agent_journal.mask_text(error)[:300], "ms": ms, "undoable": False, **seen})
        family.record_write(row)
        return row

    def around(self, name: str, arguments: Mapping[str, Any], run: Callable[[], Any], *, agent: str = "", session: str = "", reason: str = "",
               read_only: bool = False, uris: Iterable[str] = ()) -> Any:
        """What an agent's call goes through in an app with its own server: ``run()``, with its line written afterwards. The
        record never fails a call."""
        given = _plain(dict(arguments or {}))
        if read_only:
            self.looked(name, given, session or agent)
            return run()
        t0, watch, result, problem = time.monotonic(), None, None, None
        try:
            watch = self.begin(name, given, session=session or agent, uris=uris)
        except Exception:  # noqa: BLE001 - its line will say that it was not seen
            log.warning("what %s may touch could not be read", name, exc_info=True)
        try:
            result = run()
            return result
        except Exception as error:
            problem = error
            raise
        finally:
            try:
                self.note(watch, name, given, result, agent=agent, session=session, reason=reason, ok=problem is None, error=str(problem or ""),
                          ms=int((time.monotonic() - t0) * 1000))
            except Exception:  # noqa: BLE001
                self.drop(watch)
                log.exception("the changes of %s could not be recorded", name)

    def append(self, row: Mapping[str, Any]) -> dict[str, Any]:
        stored = self.journal.append({"ts": round(self.clock(), 3), **row})
        self._written += 1
        if self._written % 200 == 0:
            self._sweep()
        return stored

    def _sweep(self) -> None:
        """Forget the files of lines the journal no longer holds."""
        folder = self.data_dir / FOLDER
        if not folder.is_dir():
            return
        used = {str(r.get("changes_file")) for r in self.journal.entries() if r.get("changes_file")}
        for path in folder.glob("*.json.gz"):
            with contextlib.suppress(OSError):
                if path.name not in used and path.stat().st_mtime < time.time() - 86400:
                    path.unlink()

    # ------------------------------------------------------------------ reading
    def rows(self) -> list[dict[str, Any]]:
        return list(self.journal.entries())

    def lines(self, rows: Optional[Sequence[dict[str, Any]]] = None) -> list[dict[str, Any]]:
        kept: list[dict[str, Any]] = []
        if self.proposals is not None and (self.proposals.data_dir / STORE_FILE).is_file():
            kept = kept_rows(self.proposals.db.query)
        return fold(self.rows() if rows is None else rows, kept, self.app)

    def list(self, select: Optional[Mapping[str, Any]] = None, *, limit: int = 100) -> dict[str, Any]:
        with self.lock:
            self.recover()
            found = [line for line in self.lines() if matches(line, select or {})]
        return {"ok": True, "app": self.app, "changes": [public_line(line) for line in reversed(found[-max(1, min(limit, 1000)):])], "total": len(found)}

    def one(self, ident: str) -> dict[str, Any]:
        with self.lock:
            line = next((x for x in self.lines() if x["id"] == ident), None)
        if line is None:
            raise AppError("not_found", f"There is no change {ident}.")
        return {"ok": True, "change": public_line({**line, "steps": whole_steps(self.data_dir, line)}, limit=None, steps=MAX_STEPS)}

    # ------------------------------------------------------------------ what would happen
    def _chosen(self, select: Mapping[str, Any], lines: Sequence[dict[str, Any]], renames: Sequence[tuple[int, str, str, str]]) -> list[_Item]:
        """The steps to take back, the newest first."""
        exact: dict[str, Optional[set[int]]] = {}
        for one in select.get("ids") or ():
            ident, _, n = str(one).partition("#")
            if n == "":
                exact[ident] = None
            elif n.isdigit() and exact.get(ident, set()) is not None:
                exact.setdefault(ident, set()).add(int(n))         # type: ignore[union-attr]
        unknown = set(exact) - {line["id"] for line in lines}
        if unknown:
            raise AppError("not_found", f"There is no change {sorted(unknown)[0]}.", hint="It may be too old: the journal keeps the last ones.")
        if not exact and not any(select.get(k) for k in ("uri", "since", "to", "agent", "session", "op")):
            raise AppError("invalid_arguments", "Say what to undo.", hint="ids, uri, session, agent, since or to.")
        rest = {k: v for k, v in select.items() if k != "ids"}
        again = _since_hour(lines, float(rest["to"])) if rest.get("to") else None
        out: list[_Item] = []
        for at in range(len(lines) - 1, -1, -1):
            line = lines[at]
            brought = again.get(line["id"], set()) if again is not None else set()
            if exact and line["id"] not in exact or line["state"] == "undone" and not brought:
                continue
            if not exact and (line["kind"] == UNDO and not rest.get("op") and not brought or not matches(line, rest)):
                continue
            only = exact.get(line["id"])
            if line["kind"] == UNDO and again is not None:
                only = brought
            if not line["count"] or (line.get("undoable") and line.get("seen") != "all" and not only and not line["undone_steps"]):
                out.append(_Item(line, None, None))
                continue
            steps = [_renamed(s, at, renames) for s in whole_steps(self.data_dir, line)]
            for n, _step in way_back(list(enumerate(steps))):
                if (n not in line["undone_steps"] or n in brought) and (only is None or n in only):
                    out.append(_Item(line, n, steps[n]))
        return out

    def _simulate(self, items: Sequence[_Item], choices: Mapping[str, str], docs: dict[str, Any], lines: Sequence[dict[str, Any]],
                  whole: Sequence[_Item] = ()) -> None:
        """Say what each item means against ``docs`` (which end up as they would be)."""
        picked = {(i.line["id"], i.n) for i in items}
        chosen = {i.line["id"] for i in whole or items}
        for item in items:
            line, step = item.line, item.step
            if step is None:
                self._handler_check(item, picked, lines, docs)
                continue
            choice, uri = choices.get(item.key, ""), str(step["uri"])
            kind = self._kind(uri)
            if kind is None:
                item.state, item.verdict = "cannot", Verdict("cannot", None, "no_kind")
                continue
            if not step.get("path") and not kind.whole:
                item.state, item.verdict = "cannot", Verdict("cannot", None, "cannot_delete" if step["op"] == "insert" else "cannot_restore")
                continue
            if uri not in docs:
                docs[uri] = self._read(uri)
            verdict = take_back(docs[uri], step)
            if choice in ("leave", "skip") and verdict.state != "conflict":
                item.state = "left"
                continue
            if choice in ("merge", "force") and verdict.state == "conflict":
                item.clash, item.choice = verdict, choice
                verdict = take_back(docs[uri], step, choice)
            item.state, item.verdict = verdict.state, verdict
            docs[uri] = verdict.doc
            if verdict.state in ("already", "gone") and self._who(item, lines, chosen)["who"] == "agent":
                item.state = "covered"                             # another agent hides it: undoing that one would bring it back

    def _handler_check(self, item: _Item, picked: set[tuple[str, Optional[int]]], lines: Sequence[dict[str, Any]], docs: dict[str, Any]) -> None:
        line = item.line
        spec = self.tools.get(str(line.get("tool")))
        if not line.get("undoable") or spec is None or getattr(spec, "undo", None) is None:
            item.state, item.verdict = "cannot", Verdict("cannot", None, line["why"] or "no_record")
            return
        going, newer = {p[0] for p in picked}, False
        for later in lines:
            if (float(later.get("ts") or 0), later["id"]) <= (float(line.get("ts") or 0), line["id"]) or later["state"] == "undone" or later["kind"] == UNDO:
                continue
            if agent_journal.objects_overlap(line.get("objects") or [], later.get("objects") or []) \
                    or any(a.get("uri") == b.get("uri") and overlap(a.get("path") or "", b.get("path") or "") for a in line["steps"] for b in later["steps"]):
                if later["id"] not in going:
                    item.state, item.verdict = "conflict", Verdict("conflict", None, "changed", options=("leave", "also"))
                    return
                newer = True                                       # that one goes back first: only the real run can tell
        try:
            if not newer:
                agent_journal._call_undo(spec.undo, self.context(), self._record_of(line), True)
        except Exception as error:  # noqa: BLE001 - the handler says why it would not
            if getattr(error, "code", "") == "conflict":
                item.state, item.verdict = "conflict", Verdict("conflict", None, "changed", options=("leave",))
            else:
                item.state, item.verdict = "cannot", Verdict("cannot", None, "failed", now=str(getattr(error, "message", error))[:200])
            return
        item.state = "back"
        for n in range(len(line["steps"]) - 1, -1, -1):             # what it will look like, when the line also kept its steps
            step = line["steps"][n]
            uri = str(step.get("uri"))
            if self._kind(uri) is not None and not step.get("cut"):
                docs.setdefault(uri, self._read(uri))
                docs[uri] = take_back(docs[uri], step).doc

    def _record_of(self, line: Mapping[str, Any]) -> dict[str, Any]:
        if line.get("record"):
            return dict(line["record"])
        return {k: v for k, v in line.items() if k not in ("steps", "undone_steps", "can", "why", "state", "uris", "count")}

    def _outline(self, items: Sequence[_Item], live: Mapping[str, Any], docs: Mapping[str, Any], lines: Sequence[dict[str, Any]]) -> dict[str, Any]:
        """The preview: per thing, what really changes, what clashes and what cannot be done."""
        things: dict[str, dict[str, Any]] = {}
        cannot: list[dict[str, Any]] = []
        counts = {"things": 0, "changes": 0, "back": 0, "conflicts": 0, "cannot": 0, "already": 0}
        goes: set[str] = set()

        def thing(uri: str, line: Mapping[str, Any]) -> dict[str, Any]:
            if uri not in things:
                title = (line.get("titles") or {}).get(uri) or self._title(uri, live.get(uri), docs.get(uri))
                things[uri] = {"uri": uri, "app": self.app, "title": title, "lines": [], "result": [], "conflicts": [], "settled": [], "gone": []}
            if line["id"] not in things[uri]["lines"]:
                things[uri]["lines"].append(line["id"])
            return things[uri]

        chosen = {i.line["id"] for i in items}

        def clash_of(item: _Item, verdict: Verdict) -> dict[str, Any]:
            line, step = item.line, item.step or {}
            clash = {"id": item.key, "label": step.get("label") or "", "tool": line.get("tool") or "", "path": step.get("path") or "",
                     "op": step.get("op") or "", "before": shown(_value(step, "before"), None), "after": shown(_value(step, "after"), None),
                     "now": shown(_value({**step, "now": verdict.now}, "now"), None), "reason": verdict.reason, "by": item.by or self._who(item, lines, chosen), "options": list(verdict.options)}
            if verdict.merged is not None:
                clash["merged"] = verdict.merged
            if clash["by"]["who"] == "agent" and "also" not in clash["options"]:
                clash["options"].append("also")
            return clash

        for item in items:
            line, step = item.line, item.step
            uris = [str(step["uri"])] if step is not None else line["uris"]
            if item.state == "cannot":
                counts["cannot"] += 1
                cannot.append({"id": item.key, "why": item.verdict.reason, "tool": line.get("tool") or "", "reason": line.get("reason") or "", "agent": line.get("agent") or "",
                               "at": line.get("ts"), "things": [{"uri": u, "title": (line.get("titles") or {}).get(u) or ""} for u in uris],
                               **({"detail": item.verdict.now} if isinstance(item.verdict.now, str) else {})})
                continue
            if item.state == "left":
                continue
            if item.state in ("already", "gone", "covered"):
                counts["already"] += 1
                if item.state != "already":
                    missing = {"id": item.key, "label": (step or {}).get("label") or "", "after": shown(_value(step or {}, "after")), "by": self._who(item, lines, chosen)}
                    for uri in uris:
                        thing(uri, line)["gone"].append(missing)
                continue
            if item.state == "conflict":
                counts["conflicts"] += 1
                clash = clash_of(item, item.verdict)
                for uri in uris or [""]:
                    thing(uri, line)["conflicts"].append(clash)
                continue
            counts["back"] += 1
            goes.add(line["id"])
            for uri in uris:
                thing(uri, line)
            if item.clash is not None:                             # settled, and still there to be chosen otherwise
                for uri in uris or [""]:
                    thing(uri, line)["settled"].append({**clash_of(item, item.clash), "choice": item.choice})
        for uri, entry in things.items():
            if uri in docs:
                entry["result"] = [self._net_public(uri, s, live.get(uri, MISSING), docs[uri]) for s in steps_between(live.get(uri, MISSING), docs[uri], uri, self._kind(uri))]
        counts["changes"] = len(goes)
        counts["things"] = sum(1 for t in things.values() if t["result"] or t["conflicts"])
        return {"counts": counts, "things": list(things.values()), "cannot": cannot}

    def _net_public(self, uri: str, step: dict[str, Any], old: Any, new: Any) -> dict[str, Any]:
        made = {"op": step["op"], "path": step["path"], "label": self._label(uri, step, old, new), "now": shown(_value(step, "before"), 4000),
                "then": shown(_value(step, "after"), 4000)}
        if step.get("anchor"):
            made["context"] = [step["anchor"]["prefix"], step["anchor"]["suffix"]]
        return made

    @staticmethod
    def _who(item: _Item, lines: Sequence[dict[str, Any]], chosen: set[str]) -> dict[str, Any]:
        """Who changed it later: the last agent whose line touches that place or, when none did, the person."""
        mine, found = (float(item.line.get("ts") or 0), item.line["id"]), {"who": "person"}
        for later in reversed(lines):
            if (float(later.get("ts") or 0), later["id"]) <= mine:
                break
            if later["state"] == "undone" or later["id"] in chosen:
                continue
            hit = item.step is not None and any(s.get("uri") == item.step["uri"] and n not in later["undone_steps"] and overlap(s.get("path") or "", item.step["path"])
                                                for n, s in enumerate(later["steps"]))
            if hit or item.step is None and agent_journal.objects_overlap(item.line.get("objects") or [], later.get("objects") or []):
                if later["kind"] == UNDO:                          # an undo is on top, but somebody's change may still be under it
                    found = {"who": "undo", "id": later["id"], "at": later.get("ts")} if found["who"] == "person" else found
                    continue
                return {"who": "agent", "agent": later.get("agent") or "", "id": later["id"], "at": later.get("ts")}
        return found

    def _prepare(self, select: Mapping[str, Any], choices: Mapping[str, str]) -> tuple[list[_Item], dict[str, Any], dict[str, Any], list[dict[str, Any]], str]:
        """The steps chosen, the things as they are and as they would be, every line, and a digest of what was looked at (the
        same whatever is chosen for each clash)."""
        rows, digest = self.rows(), ""
        lines = self.lines(rows)
        select, met = dict(select), {}
        for _ in range(20):
            items = self._chosen(select, lines, _renames(rows, lines))
            live: dict[str, Any] = {}
            docs: dict[str, Any] = _Reading(self._read, live)
            self._simulate(items, choices, docs, lines)
            digest = digest or _digest_of(items, live)
            more = []
            for i in items:
                if choices.get(i.key) != "also":
                    continue
                if i.state == "conflict":
                    who = self._who(i, lines, {x.line["id"] for x in items})
                    met.setdefault(i.key, (i.verdict, who))
                    if who["who"] == "agent":
                        more.append(who["id"])
                elif i.key in met:
                    i.clash, i.by, i.choice = *met[i.key], "also"
            if not more:
                break
            select["ids"] = [*dict.fromkeys([*(i.key for i in items), *more])]
        return items, live, docs, lines, digest

    def plan(self, select: Mapping[str, Any], choices: Optional[Mapping[str, str]] = None) -> dict[str, Any]:
        """What undoing ``select`` would do. Nothing changes. ``choices`` says what to do with each clash (``leave``,
        ``merge``, ``force``, ``also``)."""
        with self.lock:
            self.recover()
            items, live, docs, lines, digest = self._prepare(select, _choices(choices))
            return {"ok": True, "app": self.app, "digest": digest, **self._outline(items, live, docs, lines), **({} if items else {"nothing": True})}

    # ------------------------------------------------------------------ doing it
    def apply(self, op: str, select: Mapping[str, Any], choices: Optional[Mapping[str, str]] = None, *, digest: str = "", by: str = "person",
              agent: str = "", session: str = "", reason: str = "") -> dict[str, Any]:
        """Undo. ``op`` names this undo: calling again with the same one answers what it did, or finishes it if it was cut.
        ``digest`` is the preview's: when something changed since, nothing is touched and the answer is the new preview."""
        op = agent_journal.clean_identity(op, 60) or new_ulid()
        choices = _choices(choices)
        with self.lock:
            rows = self.rows()
            done = next((r for r in reversed(rows) if r.get("kind") == OP and r.get("op") == op), None)
            if done is not None:
                return {**done["result"], "repeated": True}
            cut = any(r.get("op") == op for r in rows)
            who = {"op": op, "by": by, "agent": agent, "session": session, "reason": agent_journal.mask_text(str(reason or ""))[:300]}
            report: dict[str, list] = {"undone": [], "left": [], "failed": [], "nothing": []}
            self.recover()
            if cut:
                report["undone"] += [{"id": f"{k[0]}#{k[1]}" if k[1] is not None else str(k[0]), "state": "back", "uri": (r.get("changes") or [{}])[0].get("uri", "")}
                                     for r in self.rows() if r.get("op") == op and r.get("kind") == UNDO and r.get("ok") for k in r.get("links") or ()]
                self._go_on(op, who, report)
            items, live, docs, lines, seen = self._prepare(select, choices)
            if digest and not cut and seen != digest:
                fresh = {"ok": True, "app": self.app, "digest": seen, **self._outline(items, live, docs, lines)}
                raise AppError("changed", "Something changed since the preview, so nothing was undone.", status=409, details={"plan": fresh})
            for i in items:
                if i.state in ("conflict", "cannot", "left"):
                    report["left"].append({"id": i.key, "why": i.verdict.reason if i.verdict is not None else "left", "state": i.state})
                elif i.state in ("gone", "covered"):               # nothing of it is there now: it keeps standing in the list
                    report["nothing"].append({"id": i.key, "state": i.state})
            for part in _segments(items):
                if part[0].step is None:
                    self._run_handler(part[0], who, report)
                else:
                    self._run_steps(part, choices, who, report, lines, items)
            result = {"ok": True, "app": self.app, "op": op, **report, "complete": not report["left"] and not report["failed"],
                      "redo": any(r.get("kind") == UNDO and r.get("op") == op and r.get("ok") and r.get("changes") for r in self.rows())}
            self.append({"kind": OP, "op": op, "ok": True, "result": result})
        family.record_undo(self.app, {"session": session, "undone": report["undone"], "conflicts": report["left"]}, reason=reason)
        return result

    def _run_steps(self, items: Sequence[_Item], choices: Mapping[str, str], who: Mapping[str, Any], report: dict[str, list], lines: Sequence[dict[str, Any]],
                   whole: Sequence[_Item]) -> None:
        """Take back consecutive steps, thing by thing: each thing gets the sum of what goes back, in as few writes as possible."""
        order = list(dict.fromkeys(str(i.step["uri"]) for i in items if i.state in ("back", "already")))   # type: ignore[index]
        for uri in order:
            mine = [i for i in items if str(i.step["uri"]) == uri and i.state in ("back", "already")]       # type: ignore[index]
            docs: dict[str, Any] = {uri: self._read(uri)}
            start = docs[uri]
            self._simulate(mine, choices, docs, lines, whole)              # against the thing as it is at this instant
            for i in mine:
                if i.state == "conflict":
                    report["left"].append({"id": i.key, "why": "changed", "state": "conflict"})
            mine = [i for i in mine if i.state in ("back", "already")]
            if not mine:
                continue
            net = _net(start, docs[uri])
            links = [[i.line["id"], i.n, i.step["path"]] for i in mine]                                            # type: ignore[index]
            title = next((t for t in ((i.line.get("titles") or {}).get(uri) for i in mine) if t), "") or self._title(uri, start, docs[uri])
            if not net:
                self._close({**who, "titles": {uri: title}}, links, [], [], None)
                report["undone"] += [{"id": i.key, "state": i.state, "uri": uri} for i in mine]
                continue
            self._carry(uri, start, net, links, {**who, "titles": {uri: title}}, report, [{"id": i.key, "path": i.step["path"]} for i in mine])   # type: ignore[index]

    def _carry(self, uri: str, start: Any, net: Sequence[dict[str, Any]], links: Sequence[Any], who: Mapping[str, Any], report: dict[str, list],
               items: Sequence[Mapping[str, Any]]) -> None:
        """Say what is about to be written, write it and say what came of it."""
        intent = new_ulid()
        self._busy.add(intent)
        try:
            self.append({"kind": UNDOING, "id": intent, **who, "uri": uri, "net": self._packed(list(net)), "links": list(links)})
            fate, names = self._put_net(uri, net)
            self._finish(uri, start, fate, names, links, who, intent)
        finally:
            self._busy.discard(intent)
        for item in items:
            bad = next((f for f in fate if f["state"] == "failed" and overlap(f["path"], item["path"])), None)
            if bad is not None:
                report["failed"].append({"id": item["id"], "uri": uri, "error": bad["error"], "code": bad["code"]})
            else:
                report["undone"].append({"id": item["id"], "state": "back", "uri": uri})

    def _put_net(self, uri: str, net: Sequence[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
        """Write each step with the app's function, if its place still holds what the preview saw."""
        fate, names = [], {}
        for step in net:
            path = _swap_path(step["path"], names)
            entry = {"path": step["path"], "state": "done"}
            fate.append(entry)
            try:
                if step["op"] == "order":
                    self._put_order(uri, split_path(path)[:-1], [names.get(i, i) for i in step["after"]])
                    continue
                now = walk(self._read(uri), split_path(path)) if path else self._read(uri)
                was, will = step.get("before", MISSING), step.get("after", MISSING)
                if same(now, will) and (now is MISSING) == (will is MISSING):
                    continue
                if not same(now, was):
                    raise AppError("conflict", "It changed at this very moment.")
                place = step.get("position") or {}
                behind = names.get(str(place.get("after")), place.get("after"))
                made = self.proposals._put(uri, path, step["op"], will, behind if step["op"] == "insert" else None, {**step, "undo": True})
                if step["op"] == "insert" and path and made and str(made) != path:
                    names[split_path(path)[-1]] = split_path(str(made))[-1]
                    entry["renamed"] = str(made)
                elif step["op"] == "insert" and not path and made and str(made) != _parse(uri)[2]:
                    entry["renamed_thing"] = f"hoard://{self.app}/{_quote(_parse(uri)[1], safe='')}/{_quote(str(made), safe='')}"
            except Exception as error:  # noqa: BLE001 - one place the app refuses does not stop the rest
                if not isinstance(error, (AppError, ValueError, LookupError)):
                    log.exception("could not take back %s %s", uri, path)
                entry.update(state="failed", code=str(getattr(error, "code", "") or "failed"), error=str(getattr(error, "message", "") or error)[:300])
        return fate, names

    def _put_order(self, uri: str, where: Sequence[str], wanted: Sequence[str]) -> None:
        """Move the items that are out of place, each behind the one it follows."""
        doc = self._read(uri)
        items = walk(doc, where) if where else doc
        have, goal = _ids(items), _ids(_sorted(items, wanted)) if isinstance(items, list) and items else []
        stay = _stays(have, goal)
        for at, one in enumerate(goal):
            if one not in stay:
                self.proposals._put(uri, join_path((*where, one, AFTER)), "set", goal[at - 1] if at else None, change={"op": "set", "undo": True})

    def _finish(self, uri: str, start: Any, fate: Sequence[dict[str, Any]], names: Mapping[str, str], links: Sequence[Any],
                who: Mapping[str, Any], intent: Optional[str], cut: bool = False) -> None:
        """Write down what an undo really did to a thing, with its own steps, so that it can be undone too."""
        good = [f["path"] for f in fate if f["state"] == "done"]
        bad = [f["path"] for f in fate if f["state"] == "failed"]
        moved = next((f["renamed_thing"] for f in fate if f.get("renamed_thing")), None)
        now = self._read(moved or uri)
        places = [_swap_path(p, names) for p in good]
        steps = [s for s in steps_between(start, now, moved or uri, self._kind(uri)) if any(overlap(s["path"], p) for p in places)]
        for step in steps:
            step["label"] = self._label(uri, step, start, now)
        more = {"renamed": {uri: {f["path"]: f["renamed"] for f in fate if f.get("renamed")}}} if any(f.get("renamed") for f in fate) else {}
        if moved:
            more["renamed_things"] = {uri: moved}
        self._close({**who, **more, **({"cut": True} if cut else {}), **({"titles": {moved: (who.get("titles") or {}).get(uri, "")}} if moved else {})},
                    [k for k in links if not any(overlap(k[2], p) for p in bad)], steps, places, intent, names)

    def _close(self, who: Mapping[str, Any], links: Sequence[Any], steps: list[dict[str, Any]], places: Sequence[str], intent: Optional[str],
               names: Mapping[str, str] = {}) -> None:
        tied = [[line, n, [k for k, s in enumerate(steps) if overlap(s["path"], _swap_path(path, names))]] for line, n, path in links]
        self.append({"kind": UNDO, "ok": bool(links), **who, "links": tied, **self._packed(steps), "seen": "all", **({"closes": intent} if intent else {})})
        self._sync({str(line) for line, _n, _p in links})

    def _run_handler(self, item: _Item, who: Mapping[str, Any], report: dict[str, list]) -> None:
        """Take back a whole write with the tool's own handler."""
        line = item.line
        if item.state != "back":
            return
        spec = self.tools[str(line["tool"])]
        uris = [u for u in line["uris"] if self._kind(u) is not None]
        before = {u: self._read(u) for u in uris}
        intent = new_ulid()
        self._busy.add(intent)
        try:
            self.append({"kind": UNDOING, "id": intent, **who, "handler": line["id"]})
            try:
                agent_journal._call_undo(spec.undo, self.context(), self._record_of(line), False)
            except Exception as error:  # noqa: BLE001
                code = str(getattr(error, "code", "") or "")
                message = str(getattr(error, "message", "") or error)[:300]
                self.append({"kind": UNDO, "ok": False, **who, "undoes": line["id"], "error": message, "closes": intent})
                if code == "conflict":
                    report["left"].append({"id": item.key, "why": "changed", "state": "conflict", "error": message})
                else:
                    log.warning("%s could not be undone: %s", line["tool"], message)
                    report["failed"].append({"id": item.key, "code": code or "failed", "error": message})
                return
            steps, titles = [], dict(line.get("titles") or {})
            for uri, old in before.items():
                new = self._read(uri)
                found = steps_between(old, new, uri, self._kind(uri))
                for step in found:
                    step["label"] = self._label(uri, step, old, new)
                titles.setdefault(uri, self._title(uri, new, old))
                steps += found
            self.append({"kind": UNDO, "ok": True, **who, "undoes": line["id"], "links": [[line["id"], None, list(range(len(steps)))]], **self._packed(steps), "titles": titles,
                         "objects": line.get("objects") or [], "tool": line["tool"], "closes": intent, "seen": "all"})
            self._sync({line["id"]})
            report["undone"].append({"id": item.key, "state": "back", "uri": (uris or line["uris"] or [""])[0]})
        finally:
            self._busy.discard(intent)

    def _sync(self, ids: set[str]) -> None:
        """A kept proposal that is taken back (or put back, when that undo is undone) says so in its own list."""
        rows = self.rows()
        links = {str(r["id"]): [str(k[0]) for k in r.get("links") or ()] for r in rows if r.get("kind") == UNDO and r.get("ok")}
        reach, todo = set(ids), list(ids)
        while todo:
            for one in links.get(todo.pop(), ()):
                if one not in reach:
                    reach.add(one)
                    todo.append(one)
        reach = {i for i in reach if i.startswith(("p", "c."))}
        if self.proposals is None or not reach or not (self.proposals.data_dir / STORE_FILE).is_file():
            return
        whole, some = agent_journal.undone_steps(rows)
        db = self.proposals.db
        for line in kept_rows(db.query):
            if line["id"] not in reach:
                continue
            for n, step in enumerate(line["changes"]) if line["changes"] else [(None, {"change": line["change"]})]:
                back = line["id"] in whole or n is not None and n in some.get(line["id"], ())
                found = db.one("SELECT * FROM changes WHERE id = ?", (step["change"],))
                if found is None:
                    continue
                if back and found["status"] == KEPT:
                    db.execute("UPDATE changes SET status = ?, decided_by = ?, decided_ts = ? WHERE id = ?", (DISCARDED, UNDONE_BY, self.clock(), step["change"]))
                elif not back and found["status"] == DISCARDED and found["decided_by"] == UNDONE_BY:
                    applied = _load(found["applied"], {}) or {}
                    if step.get("back"):
                        text = walk(self._read(step["uri"]), split_path(step["path"]))
                        spot = locate(text, step["back"])[0] if isinstance(text, str) else None
                        if spot is not None:
                            applied["anchor"] = make_anchor(text, *spot)
                    db.execute("UPDATE changes SET status = ?, decided_by = 'person', applied = ? WHERE id = ?", (KEPT, _dump(applied), step["change"]))

    def undo_session(self, session: str, *, agent: str = "", dry_run: bool = False, reason: str = "", by: str = "") -> dict[str, Any]:
        """``POST /api/agent/undo`` (:func:`agent_journal.undo_session`) answered by the steps."""
        select = {"session": session, **({"agent": agent} if agent else {})}
        with self.lock:
            rows = {line["id"]: line for line in self.lines()}
            already = [i for i, line in rows.items() if line["kind"] == WRITE and matches(line, select) and line["state"] == "undone"]
            total = sum(1 for line in rows.values() if line["kind"] == WRITE and matches(line, select))
            report = self.plan(select)
            done = None if dry_run else self.apply(new_ulid(), select, digest=report["digest"], by=by or "person", reason=reason, session=session)
        left = {str(c["id"]).partition("#")[0]: c for t in report["things"] for c in t["conflicts"]}
        never = {str(c["id"]).partition("#")[0]: c for c in report["cannot"]}
        if done is not None:                                       # what only the real run could tell: a handler that would not
            for item in (*done["left"], *done["failed"]):
                line = str(item["id"]).partition("#")[0]
                if line not in left and line not in never and line in rows:
                    if item.get("state") == "conflict":
                        left[line] = {"id": item["id"], "by": {"who": "person"}, "label": "", "message": item.get("error") or ""}
                    else:
                        never[line] = {"id": item["id"], "why": item.get("why") or item.get("code") or "failed"}
        went = {str(i["id"]).partition("#")[0] for i in done["undone"]} if done is not None else {i for t in report["things"] for i in t["lines"]} - set(left)
        items = [{**agent_journal._brief(rows[i]), "detail": {}} for i in went if i in rows and i not in left]
        result = {"session": session, "agent": agent or None, "dry_run": bool(dry_run), "undone": [], "would_undo": [],
                  "conflicts": [{**agent_journal._brief(rows[i]), "reason": "changed_since", "message": c.get("message") or "It was changed afterwards.", "with": c["by"], "step": c["label"]}
                                for i, c in left.items() if i in rows],
                  "not_undoable": [{**agent_journal._brief(rows[i]), "reason": c["why"]} for i, c in never.items() if i in rows],
                  "already_undone": already, "ignored_failed": []}
        result["would_undo" if dry_run else "undone"] = items
        result["complete"] = not result["conflicts"] and not result["not_undoable"]
        result["counts"] = {"writes": total, "would_undo" if dry_run else "undone": len(items), "conflicts": len(result["conflicts"]),
                            "not_undoable": len(result["not_undoable"]), "already_undone": len(already)}
        return result

    # ------------------------------------------------------------------ an undo that was cut
    def recover(self) -> list[dict[str, Any]]:
        """Close what the app was undoing when it stopped, with what each place says now. Returns what it closed."""
        rows = self.rows()
        closed = {str(r.get("closes")) for r in rows if r.get("kind") == UNDO and r.get("closes")}
        found = [r for r in rows if r.get("kind") == UNDOING and str(r["id"]) not in closed and str(r["id"]) not in self._busy]
        for row in found:
            who = {k: row.get(k) for k in ("op", "by", "agent", "session", "reason", "titles") if row.get(k)}
            try:
                if row.get("handler"):
                    self._recover_handler(row, who, rows)
                    continue
                uri, net = str(row["uri"]), whole_steps(self.data_dir, row["net"])
                now = self._read(uri)
                fate, start, names = [], now, {}
                for _n, step in way_back(list(enumerate(net))):    # what the thing was: the present minus what was done
                    done, name = _was_done(now, step)
                    fate.append({"path": step["path"], "state": "done" if done else "waiting", **({"renamed": name} if name else {})})
                    if name:
                        names[split_path(step["path"])[-1]] = split_path(name)[-1]
                    if done:
                        there = {**step, "path": name or step["path"], **({"after": walk(now, split_path(name))} if name else {})}
                        start = take_back(start, there, "force").doc
                pending = [f["path"] for f in fate if f["state"] == "waiting"]
                links = [k for k in row["links"] if not any(overlap(k[2], p) for p in pending)]
                rest = {}
                if pending:                                        # kept for whoever asks to go on with it
                    left = [_moved(step, names) for step in net if step["path"] in pending]
                    rest = {"rest": {"uri": uri, "net": self._packed(left), "links": [k for k in row["links"] if k not in links]}}
                if any(f["state"] == "done" for f in fate) and links:
                    self._finish(uri, start, fate, names, links, {**who, **rest}, str(row["id"]), cut=True)
                else:
                    self.append({"kind": UNDO, "ok": False, **who, **rest, "closes": str(row["id"]), "error": "cut"})
            except Exception:  # noqa: BLE001 - asked again next time
                log.exception("an undo that was cut could not be closed")
        return found

    def _go_on(self, op: str, who: Mapping[str, Any], report: dict[str, list]) -> None:
        """The writes an undo had left when it was cut, exactly as they were going to be."""
        rows = self.rows()
        taken = {str(r.get("resumes")) for r in rows if r.get("resumes")}
        for row in rows:
            rest = row.get("rest")
            if not rest or row.get("op") != op or str(row["id"]) in taken:
                continue
            uri, net = str(rest["uri"]), whole_steps(self.data_dir, rest["net"])
            start = self._read(uri)
            for step in net:                                       # a list left half ordered was in another order before all this
                if step["op"] == "order" and start is not MISSING:
                    start = take_back(start, step, "force").doc
            self._carry(uri, start, net, rest["links"], {**who, "titles": row.get("titles") or {}, "resumes": str(row["id"])}, report,
                        [{"id": f"{line}#{n}", "path": path} for line, n, path in rest["links"]])

    def _recover_handler(self, row: Mapping[str, Any], who: Mapping[str, Any], rows: Sequence[dict[str, Any]]) -> None:
        """Did the handler run before the cut? The line's own steps tell; without them it is tried again (it checks by itself)."""
        line = next((r for r in rows if str(r.get("id")) == str(row["handler"])), None)
        steps = whole_steps(self.data_dir, line) if line is not None else []
        states = []
        for step in steps:
            if self._kind(str(step.get("uri"))) is not None:
                states.append(take_back(self._read(str(step["uri"])), step).state)
        done = bool(states) and all(s in ("already", "gone") for s in states)
        self.append({"kind": UNDO, "ok": done, **who, "undoes": row["handler"], "closes": str(row["id"]), **({"links": [[row["handler"], None, []]]} if done else {"error": "cut"})})


def answer(engine: Changes, verb: str, asked: Mapping[str, Any]) -> tuple[dict[str, Any], int]:
    """The three routes of an app (``list``, ``plan``, ``apply``) as ``(body, status)``, for whatever serves them."""
    try:
        if verb == "list":
            if asked.get("id"):
                return engine.one(str(asked["id"])), 200
            select = {k: str(asked[k]) for k in ("uri", "agent", "session", "op") if asked.get(k)}
            select.update({k: float(asked[k]) for k in ("since", "until") if asked.get(k)})
            return engine.list(select, limit=int(asked.get("limit") or 100)), 200
        select = asked.get("select") if isinstance(asked.get("select"), Mapping) else {}
        if verb == "plan":
            return engine.plan(select, asked.get("choices")), 200
        return engine.apply(str(asked.get("op") or ""), select, asked.get("choices"), digest=str(asked.get("digest") or ""), by=str(asked.get("by") or "person"),
                            agent=str(asked.get("agent") or ""), session=str(asked.get("session") or ""), reason=str(asked.get("reason") or "")), 200
    except AppError as error:
        return {"ok": False, **error.to_dict()}, error.status
    except (TypeError, ValueError) as error:
        return {"ok": False, "error": str(error), "code": "invalid_arguments"}, 400


def serve(engine: Changes, method: str, path: str, query: str = "", raw: bytes = b"") -> Optional[tuple[dict[str, Any], int]]:
    """Those routes for an app with its own server: ``(body, status)``, or None when the path is not one of them. The app looks
    at its token before it answers."""
    verb = path[len(ROUTE):].strip("/") if path == ROUTE or path.startswith(ROUTE + "/") else None
    if verb is None or (method, verb) not in (("GET", ""), ("POST", "plan"), ("POST", "apply")):
        return None
    if not verb:
        return answer(engine, "list", dict(parse_qsl(query)))
    try:
        asked = json.loads(raw or b"{}")
    except ValueError:
        asked = None
    return answer(engine, verb, asked) if isinstance(asked, Mapping) else ({"ok": False, "error": "Not JSON.", "code": "invalid_arguments"}, 400)


# ---------------------------------------------------------------------------------------------------------------------
# small pieces
# ---------------------------------------------------------------------------------------------------------------------

class _Reading(dict):
    """The documents of a plan: read once, remembered as they are now in ``live``."""

    def __init__(self, read: Callable[[str], Any], live: dict[str, Any]) -> None:
        super().__init__()
        self._read, self._live = read, live

    def __contains__(self, uri: object) -> bool:
        if not super().__contains__(uri):
            self[uri] = self._live[uri] = self._read(str(uri))     # type: ignore[index]
        return True

    def setdefault(self, uri: Any, _default: Any = None) -> Any:
        return self[uri] if uri in self else None


def _choices(value: Any) -> dict[str, str]:
    return {str(k): str(v) for k, v in value.items() if str(v) in ("leave", "skip", "merge", "force", "also")} if isinstance(value, Mapping) else {}


def matches(line: Mapping[str, Any], select: Mapping[str, Any]) -> bool:
    """Whether a line falls inside a selection (``uri``, ``since``, ``to``, ``until``, ``agent``, ``session``, ``op``)."""
    ts = float(line.get("ts") or 0)
    since = select.get("to") or select.get("since")
    if since and ts < float(since) or select.get("until") and ts >= float(select["until"]):
        return False
    if select.get("agent") and line.get("agent") != select["agent"] or select.get("session") and line.get("session") != select["session"]:
        return False
    if select.get("op") and line.get("op") != select["op"]:
        return False
    wanted = select.get("uri") or select.get("uris")
    if wanted:
        wanted = {wanted} if isinstance(wanted, str) else set(wanted)
        if not wanted & set(line["uris"]):
            return False
    return True


def _forward(doc: Any, step: Mapping[str, Any]) -> Any:
    """``doc`` with a step done: how another call's change is kept out of the one being watched."""
    parts = split_path(step.get("path") or "")
    after = step.get("after", MISSING)
    if not parts:
        return after
    if doc is MISSING:
        return doc
    if step["op"] == "order":
        return take_back(doc, {**step, "before": after, "after": step["before"]}, "force").doc
    try:
        if step.get("anchor"):
            text = walk(doc, parts)
            spot = locate(text, step["anchor"])[0] if isinstance(text, str) else None
            return place_in(doc, parts, _splice(text, [(spot, str(after or ""))])[0]) if spot is not None else doc
        return place_in(doc, parts, after, (step.get("position") or {}).get("after"))
    except AppError:
        return doc


def _net(start: Any, target: Any) -> list[dict[str, Any]]:
    """The writes that take a thing from one reading to another; a text goes whole."""
    if start is MISSING or target is MISSING:
        return [] if start is target else [{"op": "insert" if start is MISSING else "delete", "path": "", **({"after": target} if start is MISSING else {"before": start})}]
    out, lists = [], {}
    for step in _tidy(start, target):
        made = {"op": step["op"], "path": join_path(step["parts"])}
        if step["before"] is not MISSING:
            made["before"] = step["before"]
        if step["after"] is not MISSING:
            made["after"] = step["after"]
        if step.get("position"):
            made["position"] = step["position"]
        if step["op"] == "insert":
            lists.setdefault(tuple(step["parts"][:-1]), None)
        elif step["op"] == "order":
            lists[tuple(step["parts"][:-1])] = made
            continue
        out.append(made)
    values = [s for s in out if s["op"] == "set"]                   # the order is set once everything that comes and goes is in place
    for where, made in lists.items():
        old, new = (walk(d, where) if where else d for d in (start, target))
        out.append(made or {"op": "order", "path": join_path((*where, ORDER)), "before": _ids(old), "after": _ids(new)})
    return [*(s for s in out if s["op"] != "set"), *values]


def _moved(step: Mapping[str, Any], names: Mapping[str, str]) -> dict[str, Any]:
    """A pending write, pointing at the ids that the items written before it got."""
    out = {**step, "path": _swap_path(step["path"], names)}
    if step["op"] == "order":
        out.update({k: [names.get(i, i) for i in step[k]] for k in ("before", "after")})
    if step.get("position"):
        out["position"] = {**step["position"], "after": names.get(str(step["position"].get("after")), step["position"].get("after"))}
    return out


def _was_done(now: Any, step: Mapping[str, Any]) -> tuple[bool, Optional[str]]:
    """Whether a write of a cut undo reached the app: its place holds the new value. An item that came back with another id is
    recognised by its content."""
    parts = split_path(step["path"])
    if step["op"] == "order":
        have = _ids(walk(now, parts[:-1]) if len(parts) > 1 else now)
        return [i for i in have if i in step["after"]] == [i for i in step["after"] if i in have], None
    there = walk(now, parts) if parts else now
    will = step.get("after", MISSING)
    if same(there, will) and (there is MISSING) == (will is MISSING):
        return True, None
    if step["op"] == "insert" and there is MISSING and len(parts) > 1 and isinstance(will, Mapping):
        content = {k: v for k, v in will.items() if k != "id"}
        for item in walk(now, parts[:-1]) or ():
            if isinstance(item, Mapping) and {k: v for k, v in item.items() if k != "id"} == content:
                return True, join_path((*parts[:-1], item.get("id")))
    return False, None


def _swap_path(path: str, names: Mapping[str, str]) -> str:
    return join_path(names.get(p, p) for p in split_path(path)) if names else path


def _renames(rows: Sequence[Mapping[str, Any]], lines: Sequence[Mapping[str, Any]]) -> list[tuple[int, str, str, str]]:
    """``(index of the first line after it, address, old place, new place)``: items that came back with another id."""
    out = []
    where = {line["id"]: at for at, line in enumerate(lines)}
    for row in rows:
        if row.get("kind") != UNDO or not row.get("ok"):
            continue
        at = where.get(str(row.get("id")), 0)
        for uri, pairs in (row.get("renamed") or {}).items():
            out += [(at, uri, old, new) for old, new in pairs.items()]
        for old, new in (row.get("renamed_things") or {}).items():
            out.append((at, old, "", new))
    return out


def _renamed(step: Mapping[str, Any], at: int, renames: Sequence[tuple[int, str, str, str]]) -> dict[str, Any]:
    """A step of an older line, pointing at the ids things have now."""
    out = dict(step)
    for when, uri, old, new in renames:
        if when <= at or out.get("uri") != uri:
            continue
        if not old:
            out["uri"] = new
            continue
        a, b, parts = split_path(old), split_path(new), split_path(out.get("path") or "")
        if parts[:len(a)] == a:
            out["path"] = join_path((*b, *parts[len(a):]))
        if out["op"] == "order" and parts[:-1] == a[:-1]:
            out.update({k: [b[-1] if i == a[-1] else i for i in out[k]] for k in ("before", "after")})
        for key in ("before", "after"):
            if parts[-1:] == (AFTER,) and out.get(key) == a[-1]:
                out[key] = b[-1]
            elif isinstance(out.get(key), Mapping) and str(out[key].get("id")) == a[-1] and parts[:len(a)] == a and len(parts) == len(a):
                out[key] = {**out[key], "id": b[-1]}
        if out.get("position") and str(out["position"].get("after")) == a[-1]:
            out["position"] = {**out["position"], "after": b[-1]}
    return out


def _since_hour(lines: Sequence[Mapping[str, Any]], hour: float) -> dict[str, set[int]]:
    """Going back to ``hour`` over undos made after it: which of their steps have to be taken back (those that undid something
    older than the hour) and which steps, already undone, come back with them and have to go too."""
    when = {line["id"]: float(line.get("ts") or 0) for line in lines}
    out: dict[str, set[int]] = {}
    for line in lines:
        if line["kind"] != UNDO or line["state"] == "undone" or float(line.get("ts") or 0) < hour:
            continue
        links = [k for k in line.get("links") or () if str(k[0]) in when]
        mine = {p for k in links if when[str(k[0])] < hour for p in k[2]}
        if not mine:
            continue
        out.setdefault(line["id"], set()).update(mine)
        for target, step, places in links:
            if when[str(target)] >= hour and step is not None and mine & set(places):
                out.setdefault(str(target), set()).add(int(step))
    return out


def _segments(items: Sequence[_Item]) -> list[list[_Item]]:
    """Consecutive steps go together; a handler goes alone, in its turn."""
    out: list[list[_Item]] = []
    for item in items:
        if item.step is not None and out and out[-1][0].step is not None:
            out[-1].append(item)
        else:
            out.append([item])
    return out


def _short(step: Mapping[str, Any]) -> dict[str, Any]:
    keep = {k: step[k] for k in ("uri", "op", "path", "label", "whole") if k in step}
    return {**keep, "cut": True, **{k: shown(step[k]) for k in ("before", "after") if k in step}}


def _digest_of(items: Sequence[_Item], live: Mapping[str, Any]) -> str:
    import hashlib

    text = json.dumps([[i.key for i in items], sorted((u, _dump(d)) for u, d in live.items())], ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


__all__ = ["Changes", "answer", "serve", "ROUTE", "FOLDER", "fold", "kept_rows", "read_folder", "whole_steps", "steps_between", "take_back", "merge_words", "overlap", "matches",
           "public_line", "public_step", "shown", "undoable"]
