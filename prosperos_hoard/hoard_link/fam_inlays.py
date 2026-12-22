"""Things of one app shown inside the documents of another: a table in a presentation, a model in a report, a character
beside a chapter. (``fam_embed.py`` is something else: vectors of texts.)

What a document keeps is a **mark**, one line of text that any reader can understand::

    <hoard-embed uri="hoard://nightingale/table/12" part="rows=1-12;cols=Mes,Ventas" mode="live" revision="r-1f" seen="5d1c…">Ventas por mes</hoard-embed>

``seen`` names a **snapshot**: what the thing looked like, with its files, kept for good in the host's own data
(``<data>/embeds/``) under a name made from its content. So the document opens with the other app stopped, gone or on
another machine; undoing the document undoes the embed; and nothing has to be asked to paint it.

Whether the original has changed is asked to the Hub (``POST /api/embeds/check``), one question for the whole document. A
``live`` embed whose part is no longer the same becomes a proposal of the host (``docs/commons/proposals.md``): the mark
with the old ``seen`` before, the mark with the new one after. A ``fixed`` one only says so.

An app writes one line (``inlays = fam_inlays.install_fastapi(app, data_dir, "atlas", proposals=proposals)``) and shows its
texts with the ``<hoard-embed>`` element of ``/api/family/embed.js``. On the way out, :meth:`Inlays.bake` turns the marks of a
text into plain HTML or Markdown, and :meth:`Inlays.pieces` gives an exporter the best form of each: a table as a table, a
chart as a vector, a model as a picture with its name. The contract is ``docs/commons/embeds.md``; the Node twin,
``js/hoard-commons/fam-inlays.js``. Standard library only (Starlette inside :func:`install_fastapi`).
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import logging
import os
import queue
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator, Mapping, Optional, Sequence, Union
from urllib.parse import quote, unquote

from . import fam_materials as fm
from .atomic import write_bytes_atomic
from .embed_tools import EMBED_TOOLS_JSON

log = logging.getLogger("hoard_link.inlays")

VERSION = 1
FOLDER = "embeds"
PATH = "/api/family/embeds"
SCRIPT_PATH = "/api/family/embed.js"
ROUTE_ID = "embed"                       # how the Hub's lineage calls these rows
SESSION = "embeds"                       # the session of the proposals this module opens
MODES = ("live", "fixed")
MAX_ROWS, MAX_COLUMNS, MAX_TEXT = 500, 60, 20_000
CHARTS = ("bars", "line", "area", "pie")
UI_DIR = Path(__file__).resolve().parent / "ui"


# ---------------------------------------------------------------------------------------------------------------------
# the mark
# ---------------------------------------------------------------------------------------------------------------------
MARK = re.compile(r"<hoard-embed\b((?:[^<>\"]|\"[^\"]*\")*)>(.*?)</hoard-embed\s*>", re.S | re.I)
_ATTR = re.compile(r"([a-zA-Z][a-zA-Z0-9_-]*)\s*=\s*\"([^\"]*)\"")
_SEEN = re.compile(r"[0-9a-f]{16,64}")


@dataclass(frozen=True)
class Mark:
    """One embedded thing, as the document keeps it."""
    uri: str
    part: str = ""
    mode: str = "live"
    revision: str = ""
    seen: str = ""
    title: str = ""
    width: str = ""
    source: str = field(default="", compare=False)          # the text it was read from

    @property
    def key(self) -> str:
        """What tells two embeds of one document apart: the same part of the same thing is the same embed."""
        return f"{self.uri}|{self.part}"

    @property
    def live(self) -> bool:
        return self.mode != "fixed"

    def text(self) -> str:
        """The canonical text of the mark."""
        out = [f'uri="{html.escape(self.uri)}"']
        for name, value in (("part", self.part), ("mode", self.mode), ("revision", self.revision), ("seen", self.seen), ("width", self.width)):
            if value:
                out.append(f'{name}="{html.escape(value)}"')
        return f"<hoard-embed {' '.join(out)}>{html.escape(' '.join(self.title.split()), quote=False)}</hoard-embed>"

    def data(self) -> dict[str, str]:
        """The mark as an object, for an app whose documents are not text (``{"embed": {...}}`` on a block)."""
        return {k: v for k, v in (("uri", self.uri), ("part", self.part), ("mode", self.mode), ("revision", self.revision), ("seen", self.seen),
                                  ("title", self.title), ("width", self.width)) if v}


def mark_of(value: Any) -> Optional[Mark]:
    """A :class:`Mark` from its text, from its object, or from a bare address (``hoard://app/kind/id#rows=1-5``)."""
    if isinstance(value, Mark):
        return value
    if isinstance(value, Mapping):
        ref = fm.parse_uri(value.get("uri"))
        if ref is None:
            return None
        return Mark(ref.uri, normal_part(value.get("part") or part_of_locator(ref.locator)), "fixed" if value.get("mode") == "fixed" else "live",
                    str(value.get("revision") or ""), _seen(value.get("seen")), str(value.get("title") or ""), str(value.get("width") or ""))
    text = str(value or "").strip()
    found = MARK.search(text)
    if found:
        return _mark(found)
    ref = fm.parse_uri(text)
    return Mark(ref.uri, part_of_locator(ref.locator)) if ref else None


def _seen(value: Any) -> str:
    text = str(value or "").lower()
    return text if _SEEN.fullmatch(text) else ""


def _mark(found: "re.Match[str]") -> Optional[Mark]:
    values = {k.lower(): html.unescape(v) for k, v in _ATTR.findall(found.group(1))}
    title = html.unescape(re.sub(r"<[^>]*>", "", found.group(2)))
    made = mark_of({**values, "title": " ".join(title.split())})
    return replace(made, source=found.group(0)) if made else None


def marks_in(text: Any) -> list[Mark]:
    """The marks of a text, in order."""
    if "<hoard-embed" not in str(text or "").lower():
        return []
    return [m for m in (_mark(f) for f in MARK.finditer(str(text))) if m]


@dataclass(frozen=True)
class Spot:
    """Where a document has a mark: the ``path`` of the value that holds it (ids, as in proposals), and whether it is in a
    text (``value`` is the text) or is the object of a block (``value`` is the block)."""
    path: tuple[str, ...]
    mark: Mark
    value: Any
    in_text: bool


def spots_in(doc: Any, path: tuple[str, ...] = ()) -> Iterator[Spot]:
    """Every mark of a document of any shape: inside its texts and on the blocks that carry ``embed: {uri, ...}``."""
    if isinstance(doc, str):
        for mark in marks_in(doc):
            yield Spot(path, mark, doc, True)
    elif isinstance(doc, Mapping):
        own = doc.get("embed")
        mark = mark_of(own) if isinstance(own, Mapping) else None
        if mark:
            yield Spot(path, mark, dict(doc), False)
        for key, value in doc.items():
            if key != "embed" and isinstance(value, (str, Mapping, list, tuple)):
                yield from spots_in(value, (*path, str(key)))
    elif isinstance(doc, (list, tuple)):
        for at, value in enumerate(doc):
            if isinstance(value, (str, Mapping, list, tuple)):
                yield from spots_in(value, (*path, str(value["id"]) if isinstance(value, Mapping) and value.get("id") is not None else str(at)))


# ---------------------------------------------------------------------------------------------------------------------
# the part: which piece of the thing
# ---------------------------------------------------------------------------------------------------------------------
PARTS = {
    "rows": ("Filas", "Rows"), "cols": ("Columnas", "Columns"), "show": ("Como", "As"), "page": ("Página", "Page"), "area": ("Recorte", "Area"),
    "quote": ("Pasaje", "Passage"), "before": ("Antes", "Before"), "after": ("Después", "After"), "section": ("Apartado", "Section"),
    "view": ("Ángulo", "Angle"), "t": ("Tramo", "Time"), "block": ("Vista", "View"),
}
_UNSAFE = re.compile(r"[%;=<>\"&#\x00-\x1f]")


def _pack(value: str) -> str:
    return _UNSAFE.sub(lambda m: "".join(f"%{b:02X}" for b in m.group(0).encode()), value)


def read_part(part: Any) -> dict[str, Any]:
    """``rows=1-12;cols=Mes,Ventas`` as values: ``rows`` (first, last), ``cols`` names, ``page`` a number, ``area`` and
    ``view`` numbers, ``t`` (from, to). What cannot be read is left out."""
    out: dict[str, Any] = {}
    for piece in str(part or "").split(";"):
        key, eq, raw = piece.partition("=")
        key = key.strip()
        if key not in PARTS or not eq or not raw.strip():
            continue
        try:
            if key in ("rows", "t"):
                first, dash, last = raw.partition("-")
                kind = int if key == "rows" else float
                a, b = kind(first or (1 if key == "rows" else 0)), kind(last) if last else (None if dash else kind(first))
                if b is None or b >= a >= 0:
                    out[key] = (a, b)
            elif key in ("page", "block"):
                out[key] = max(1 if key == "page" else 0, int(raw))
            elif key in ("area", "view"):
                numbers = [float(n) for n in raw.split(",")]
                if key == "area" and len(numbers) == 4 and numbers[2] > 0 and numbers[3] > 0:
                    out[key] = [min(1.0, max(0.0, n)) for n in numbers]
                elif key == "view" and len(numbers) >= 2:
                    out[key] = (numbers + [1.0, 0.0, 0.0][len(numbers) - 2:])[:5]
            elif key == "cols":
                names = [unquote(c).strip() for c in raw.split(",")]
                out[key] = [n for n in names if n]
            else:
                out[key] = unquote(raw)
        except ValueError:
            continue
    return out


def write_part(values: Mapping[str, Any]) -> str:
    """The canonical text of a part (keys in a fixed order, numbers short)."""
    def number(n: Any) -> str:
        return f"{float(n):.3f}".rstrip("0").rstrip(".") or "0"
    out = []
    for key in PARTS:
        value = values.get(key)
        if value in (None, "", [], ()):
            continue
        if key == "rows":
            text = f"{int(value[0])}-{'' if value[1] is None else int(value[1])}"
        elif key == "t":
            text = f"{number(value[0])}-{'' if value[1] is None else number(value[1])}"
        elif key in ("area", "view"):
            numbers = [number(n) for n in value]
            while key == "view" and len(numbers) > 2 and numbers[-1] == ("1" if len(numbers) == 3 else "0"):
                numbers.pop()                                        # as it is without saying it
            text = ",".join(numbers)
        elif key == "cols":
            text = ",".join(_pack(str(c)).replace(",", "%2C") for c in value)
        else:
            text = _pack(str(value))
        out.append(f"{key}={text}")
    return ";".join(out)


def normal_part(part: Any) -> str:
    return write_part(read_part(part)) if part else ""


def part_of_locator(locator: Any) -> str:
    """The part an address already says after its ``#`` (``#rows=1-5``, ``#page=3``, ``#t=10-20``); anything else is a
    locator of the app and not a part."""
    return normal_part(str(locator or "").replace("&", ";")) if "=" in str(locator or "") else ""


def part_label(part: Any, lang: str = "es", *, columns: bool = False) -> str:
    """The part in words, short: ``filas 1 a 12``; with ``columns``, also which (a table already shows their names)."""
    es, p, out = lang != "en", read_part(part), []
    if "rows" in p:
        a, b = p["rows"]
        out.append(((f"filas {a} a {b}" if es else f"rows {a} to {b}") if b is not None else (f"desde la fila {a}" if es else f"from row {a}"))
                   if a != b else (f"fila {a}" if es else f"row {a}"))
    if p.get("cols") and columns:
        out.append(", ".join(p["cols"]) if len(p["cols"]) < 4 else f"{len(p['cols'])} {'columnas' if es else 'columns'}")
    if "page" in p:
        out.append(f"{'página' if es else 'page'} {p['page']}")
    if "section" in p:
        out.append(str(p["section"]))
    if "t" in p:
        def clock(s: float) -> str:
            return f"{int(s // 60)}:{int(s % 60):02d}"
        a, b = p["t"]
        out.append(clock(a) + (f" {'a' if es else 'to'} {clock(b)}" if b is not None else ""))
    if "area" in p:
        out.append("recorte" if es else "cropped")
    return ", ".join(out)


# ---------------------------------------------------------------------------------------------------------------------
# snapshots
# ---------------------------------------------------------------------------------------------------------------------
_TOLD = ("alt", "src")                   # said by the app and not part of what is seen


def digest(blocks: Any, part: str = "") -> str:
    """The name of what is seen: the same content gives the same name, whatever its revision, title or date say."""
    def plain(node: Any) -> Any:
        if isinstance(node, Mapping):
            return {k: plain(v) for k, v in node.items() if k not in _TOLD and v is not None}
        if isinstance(node, (list, tuple)):
            return [plain(v) for v in node]
        return round(node, 6) if isinstance(node, float) else node
    return hashlib.sha256(json.dumps([VERSION, part, plain(blocks)], ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()[:24]


def file_name(meta: Mapping[str, Any]) -> str:
    return f"{meta['sha']}.{re.sub(r'[^a-z0-9]', '', str(meta.get('ext') or 'bin').lower())[:8] or 'bin'}"


_FILE = re.compile(r"[0-9a-f]{64}\.[a-z0-9]{1,8}")


class Failed(RuntimeError):
    """Something that could not be embedded or checked, with a short code (``hub_down``, ``not_found``, ``loop``...)."""

    def __init__(self, code: str, message: str = "", status: int = 409, **more: Any):
        super().__init__(message or code)
        self.code, self.status, self.more = code, status, more


class Inlays:
    """The embeds of an app: its snapshots, what is known of their originals and how they leave with a document.

    ``proposals`` (a :class:`fam_proposals.Proposals`, or a function that gives it) is where a changed original arrives.
    ``refit(block, snapshot, mark, host)`` is for an app whose documents are blocks and not text: the block again, with what the
    thing holds now. ``ask(method, path, body)`` replaces the way to the Hub (tests)."""

    def __init__(self, data_dir: Union[str, "os.PathLike[str]"], app: str, *, proposals: Any = None,
                 refit: Optional[Callable[[dict[str, Any], dict[str, Any], Mark, str], Any]] = None, title: Optional[Callable[[str], str]] = None,
                 ask: Optional[Callable[..., tuple[int, Any]]] = None):
        self.app, self.folder = app, Path(data_dir) / FOLDER
        self._proposals, self.refit, self.title = proposals, refit, title
        self._ask = ask or ask_hub
        self._lock = threading.RLock()
        self._kept: dict[str, dict[str, Any]] = {}
        self._telling: Optional["queue.SimpleQueue[dict[str, Any]]"] = None
        if hasattr(proposals, "extra"):                          # its tools go in the same catalogue, with no line of the app
            proposals.extra.append(self)

    @property
    def proposals(self) -> Any:
        return self._proposals() if callable(self._proposals) and not hasattr(self._proposals, "decide") else self._proposals

    def catalog(self) -> list[dict[str, Any]]:
        return catalog()

    def has_tool(self, name: str) -> bool:
        return name in ("embed_make", "embed_check")

    def call_tool(self, name: str, args: Mapping[str, Any]) -> dict[str, Any]:
        return call_tool(self, name, args)

    # ---- the store
    def _place(self, seen: str) -> Path:
        return self.folder / "seen" / seen[:2] / f"{seen}.json"

    def snapshot(self, seen: Any) -> Optional[dict[str, Any]]:
        """A kept snapshot, as it was stored, or None."""
        seen = _seen(seen)
        if not seen:
            return None
        with self._lock:
            if seen in self._kept:
                return self._kept[seen]
        try:
            found = json.loads(self._place(seen).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        with self._lock:
            self._kept[seen] = found
            while len(self._kept) > 400:
                self._kept.pop(next(iter(self._kept)))
        return found

    def file(self, name: str) -> Optional[Path]:
        path = self.folder / "files" / str(name)
        return path if _FILE.fullmatch(str(name)) and path.is_file() else None

    def keep(self, snapshot: Mapping[str, Any], fetch: Optional[Callable[[str], bytes]] = None) -> dict[str, Any]:
        """Store a snapshot and its files for good. ``fetch(src)`` brings a file that is not here yet; ``files`` may carry
        its bytes instead (``data``, base64)."""
        seen = _seen(snapshot.get("seen"))
        if not seen or not isinstance(snapshot.get("blocks"), list):
            raise Failed("bad_snapshot", "That is not a snapshot.", 400)
        files = {}
        for sha, meta in dict(snapshot.get("files") or {}).items():
            meta = {**meta, "sha": sha}
            target = self.folder / "files" / file_name(meta)
            if not _FILE.fullmatch(target.name):
                raise Failed("bad_snapshot", "That is not a snapshot.", 400)
            if not target.is_file():
                data = base64.b64decode(meta["data"]) if meta.get("data") else fetch(str(meta.get("src") or "")) if fetch else b""
                if hashlib.sha256(data).hexdigest() != sha:
                    raise Failed("bad_file", "A file of the thing did not arrive whole.", 502)
                target.parent.mkdir(parents=True, exist_ok=True)
                write_bytes_atomic(target, data)
            files[sha] = {k: v for k, v in meta.items() if k not in ("data", "src", "sha")}
        kept = {**{k: v for k, v in snapshot.items() if k not in ("ok", "files")}, "files": files}
        place = self._place(seen)
        if not place.is_file():
            place.parent.mkdir(parents=True, exist_ok=True)
            write_bytes_atomic(place, json.dumps(kept, ensure_ascii=False).encode("utf-8"))
        with self._lock:
            self._kept[seen] = kept
        return kept

    def shown(self, seen: Any) -> Optional[dict[str, Any]]:
        """A snapshot as a page paints it: the blocks of ``materials.md`` with their files served from here."""
        snap = self.snapshot(seen)
        return None if snap is None else {"ok": True, **{k: v for k, v in snap.items() if k not in ("files", "blocks")},
                                          "blocks": place_files(snap, lambda name: f"{PATH}/file/{name}")}

    # ---- the Hub
    def _hub(self, method: str, path: str, body: Any = None, timeout: float = 60.0) -> dict[str, Any]:
        status, answer = self._ask(method, path, body, timeout)
        if status == 200 and isinstance(answer, dict) and answer.get("ok"):
            return answer
        said = answer if isinstance(answer, dict) else {}
        code = str(said.get("reason") or said.get("code") or ("hub_down" if not status or status in (502, 503) else "old_hub" if status == 404 else "failed"))
        raise Failed(code, str(said.get("error") or ("The Hub does not answer." if code == "hub_down" else code)), status or 503)

    def _bytes(self, src: str) -> bytes:
        status, body = self._ask("GET", src, None, 120.0, True)
        if status != 200 or not isinstance(body, bytes):
            raise Failed("no_file", "A file of the thing could not be fetched.", status or 503)
        return body

    def take(self, uri: str, part: str = "", host: str = "") -> dict[str, Any]:
        """What a part of a thing looks like now, kept here."""
        query = f"uri={quote(uri, safe='')}&part={quote(normal_part(part), safe='')}&host={quote(host, safe='')}"
        return self.keep(self._hub("GET", f"/api/embeds/take?{query}", timeout=180.0), self._bytes)

    def make(self, uri: Any, part: str = "", *, mode: str = "live", host: str = "", title: str = "", width: str = "") -> dict[str, Any]:
        """Embed a thing: ``{mark, embed, snapshot}``. The mark goes in the document of ``host``; ``embed`` is the same as an object."""
        asked = mark_of(uri)
        if asked is None:
            raise Failed("bad_uri", "The address of a thing is hoard://<app>/<kind>/<id>.", 400)
        if host and fm.same_thing(asked.uri, host):
            raise Failed("loop", "A document cannot hold itself.")
        part = normal_part(part) or asked.part
        snap = self.take(asked.uri, part, host)
        mark = Mark(snap["uri"], part, "fixed" if mode == "fixed" else "live", str(snap.get("revision") or ""), snap["seen"], title or str(snap.get("title") or ""), width)
        if host:
            self._tell(host, [mark], complete=False)
        return {"ok": True, "mark": mark.text(), "embed": mark.data(), "snapshot": self.shown(mark.seen)}

    def _tell(self, host: str, marks: Sequence[Mark], *, complete: bool, gone: Sequence[str] = ()) -> None:
        """Say in the Hub what a document holds, behind the answer: it is what the original's side shows."""
        title = ""
        try:
            title = str(self.title(host) or "") if self.title else ""
        except Exception:  # noqa: BLE001 - a title never stops the rest
            pass
        body = {"host": host, "title": title, "complete": complete, "gone": list(gone),
                "items": [{**m.data(), "title": m.title} for m in marks]}

        with self._lock:                                          # one after another: the last thing said is the one that stays
            if self._telling is None:
                self._telling = queue.SimpleQueue()
                threading.Thread(target=self._teller, args=(self._telling,), name="embeds-placed", daemon=True).start()
            self._telling.put(body)

    def tell(self, host: str) -> None:
        """Say in the Hub what one of the app's documents holds now, after it was written."""
        self._tell(host, [s.mark for s in self.spots(host)], complete=True)

    def _teller(self, waiting: "queue.SimpleQueue[dict[str, Any]]") -> None:
        while True:
            body = waiting.get()
            try:
                self._hub("POST", "/api/embeds/placed", body, 15.0)
            except Failed as error:
                log.debug("the Hub was not told what %s holds: %s", body["host"], error)
            except Exception:  # noqa: BLE001 - the next one still goes
                log.debug("the Hub was not told what %s holds", body["host"], exc_info=True)

    # ---- whether the originals have changed
    def spots(self, host: str) -> list[Spot]:
        """The marks of one of the app's documents, read through its proposals adapter."""
        shelf = self.proposals
        if shelf is None:
            return []
        from .fam_proposals import MISSING
        try:
            doc = shelf.document(host)
        except Exception:  # noqa: BLE001 - a kind of thing without proposals: the page says what it holds
            return []
        return [] if doc is MISSING else list(spots_in(doc))

    def check(self, host: str = "", marks: Iterable[Any] = (), *, complete: bool = False, propose: bool = True, lang: str = "es") -> dict[str, Any]:
        """How the originals of a document are now: ``{items: [{uri, part, seen, state, now?, mark?, proposal?, change?}]}``.

        ``state``: ``same``, ``changed`` (``now`` is the snapshot there is now and ``mark`` the mark with it), ``lost`` (the part is no
        longer in the original), ``gone`` (the original no longer exists), ``unknown`` (its app or the Hub does not answer). What
        the document holds is read from the app when it can be; ``marks`` are those the page has."""
        own = self.spots(host) if host else []
        found: dict[tuple[str, str], Mark] = {(m.key, m.seen): m for m in [s.mark for s in own] + [m for m in map(mark_of, marks) if m]}
        items = list(found.values())
        if host:
            self._tell(host, items, complete=complete or bool(own))
        if not items:
            return {"ok": True, "host": host, "items": []}
        try:
            answers = self._hub("POST", "/api/embeds/check", {"host": host, "items": [m.data() for m in items]}, 120.0)["items"]
        except Failed as error:
            return {"ok": True, "host": host, "reason": error.code, "items": [{**m.data(), "state": "unknown", "why": error.code} for m in items]}
        with ThreadPoolExecutor(max_workers=4) as pool:
            out = list(pool.map(self._look, items, answers))
        for mark, row in zip(items, out):
            if row["state"] == "changed":
                row["reason"] = what_changed(self.snapshot(mark.seen), self.snapshot(row["now"]), lang)
        if host and propose:
            self._propose(host, own, items, out, lang)
        return {"ok": True, "host": host, "items": out}

    def _look(self, mark: Mark, answer: Mapping[str, Any]) -> dict[str, Any]:
        row = {**mark.data(), **{k: answer[k] for k in ("state", "why", "running", "can_start", "app_name", "updated", "title_now") if answer.get(k) is not None}}
        if answer.get("state") != "changed":
            return row
        try:
            snap = self.keep(answer["snapshot"], self._bytes)
        except (Failed, KeyError) as error:
            return {**row, "state": "unknown", "why": getattr(error, "code", "failed")}
        if not mark.seen or snap["seen"] == mark.seen:
            return {**row, "state": "same"}
        return {**row, "now": snap["seen"], "mark": replace(mark, seen=snap["seen"], revision=str(snap.get("revision") or "")).text()}

    # ---- a changed original arrives as a proposal
    def _state(self) -> dict[str, Any]:
        try:
            return json.loads((self.folder / "proposed.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _propose(self, host: str, own: Sequence[Spot], items: Sequence[Mark], out: Sequence[dict[str, Any]], lang: str) -> None:
        """One proposal per document with what has changed in it, once per version: what the person discards does not come back
        until the original changes again."""
        shelf = self.proposals
        changed = {(m.key, m.seen): row for m, row in zip(items, out) if row["state"] == "changed"}
        if shelf is None or not changed:
            return
        with self._lock:
            known, fresh, dirty = self._state(), [], False
            for spot in own:
                row = changed.get((spot.mark.key, spot.mark.seen))
                if row is None:
                    continue
                key = f"{host}|{'/'.join(spot.path)}|{spot.mark.key}"
                last = known.get(key) or {}
                if last.get("seen") == row["now"]:
                    status = self._change_status(shelf, last)
                    if status in ("pending", "discarded", "stale", "kept"):
                        row.update(proposal=last["proposal"], change=last["change"], decided=status)
                        continue
                if spot.mark.live:
                    fresh.append((spot, row, key))
            if not fresh:
                return
            titles = list(dict.fromkeys(s.mark.title or row.get("title_now") or s.mark.uri for s, row, _ in fresh))
            names = ", ".join(titles[:3]) + ("…" if len(titles) > 3 else "")
            asked = f"{names}: the original has changed" if lang == "en" else f"{names}: ha cambiado el original"
            pid = ""
            try:
                for spot, row, key in fresh:
                    change = self._change(spot, row, host)
                    if change is None:
                        continue
                    if not pid:
                        pid = self._open_one(shelf, host) or shelf.open(host, asked, agent=str(fm.parse_uri(spot.mark.uri).app), session=SESSION, bind=False)["id"]
                    got = shelf.add(pid, [change])
                    if got["changes"]:
                        known[key] = {"seen": row["now"], "proposal": pid, "change": got["changes"][0]["id"]}
                        row.update(proposal=pid, change=known[key]["change"], decided="pending")
                        dirty = True
                if pid:
                    shelf.ready(pid, asked)
            except Exception:  # noqa: BLE001 - the page still shows what changed, with its own buttons
                log.exception("what changed in %s could not be proposed", host)
            if dirty:
                while len(known) > 5000:
                    known.pop(next(iter(known)))
                self.folder.mkdir(parents=True, exist_ok=True)
                write_bytes_atomic(self.folder / "proposed.json", json.dumps(known, ensure_ascii=False).encode("utf-8"))

    @staticmethod
    def _change_status(shelf: Any, last: Mapping[str, Any]) -> str:
        try:
            found = shelf.get(str(last.get("proposal")))
            if found.get("status") == "withdrawn":
                return ""
            return next((c["status"] for c in found["changes"] if c["id"] == last.get("change")), "")
        except Exception:  # noqa: BLE001 - that proposal is no longer there
            return ""

    @staticmethod
    def _open_one(shelf: Any, host: str) -> str:
        rows = shelf.list(uri=host, limit=50)["proposals"]
        return next((r["id"] for r in rows if r["session"] == SESSION and r["uri"] == host), "")

    def _change(self, spot: Spot, row: Mapping[str, Any], host: str) -> Optional[dict[str, Any]]:
        from .fam_proposals import join_path
        now = replace(spot.mark, seen=row["now"], revision=str((self.snapshot(row["now"]) or {}).get("revision") or ""), source="")
        base = {"path": join_path(spot.path), "reason": row["reason"], "split": False}
        if spot.in_text:
            old = spot.mark.source
            at = spot.value.find(old)
            return {**base, "quote": old, "prefix": spot.value[max(0, at - 48):at], "suffix": spot.value[at + len(old):at + len(old) + 48], "after": now.text()}
        block = self.refit(dict(spot.value), self.snapshot(row["now"]) or {}, now, host) if self.refit else {**spot.value, "embed": now.data()}
        return None if block is None else {**base, "after": block}

    def update(self, mark: Any) -> dict[str, Any]:
        """The mark with what the original holds now, for a page that changes its own document."""
        old = mark_of(mark)
        if old is None:
            raise Failed("bad_mark", "That is not an embedded thing.", 400)
        snap = self.take(old.uri, old.part)
        now = replace(old, seen=snap["seen"], revision=str(snap.get("revision") or ""), source="")
        return {"ok": True, "mark": now.text(), "embed": now.data(), "changed": now.seen != old.seen, "snapshot": self.shown(now.seen)}

    # ---- out with the document
    def pieces(self, mark: Any, *, lang: str = "es") -> list[dict[str, Any]]:
        """The best form of an embed for a document that leaves: ``table`` {columns, rows}, ``image`` {path, vector?, width, height, alt},
        ``text`` {text, format, quote} and, last, ``caption`` {text}. Never empty: with nothing kept, its name and address."""
        mark = mark_of(mark)
        if mark is None:
            return []
        snap = self.snapshot(mark.seen)
        if snap is None:
            return [{"as": "caption", "text": f"{mark.title or mark.uri} ({mark.uri})"}]
        out: list[dict[str, Any]] = []
        for block in place_files(snap, lambda name: str(self.folder / "files" / name)):
            out += _piece(block, mark, lang)
        return out + [{"as": "caption", "text": caption(snap, mark, lang)}]

    def bake(self, text: str, to: str = "html", *, lang: str = "es", assets: Any = None) -> str:
        """``text`` with its marks as plain content. ``html``: a figure with everything inside. ``markdown``: tables, quotes and pictures;
        the pictures are copied to the folder ``assets`` and named from it, or stay inside the text without one. ``text``: words."""
        def one(found: "re.Match[str]") -> str:
            mark = _mark(found)
            if mark is None:
                return found.group(2)
            done = self.pieces(mark, lang=lang)
            if to == "html":
                return _as_html(done, mark)
            if to == "markdown":
                return _as_markdown(done, assets)
            return _as_text(done)
        return MARK.sub(one, str(text or ""))


# ---------------------------------------------------------------------------------------------------------------------
# forms
# ---------------------------------------------------------------------------------------------------------------------
def place_files(snap: Mapping[str, Any], where: Callable[[str], str]) -> list[dict[str, Any]]:
    """The blocks of a snapshot with each ``{"file": sha}`` as an address or a path."""
    files = {sha: file_name({**meta, "sha": sha}) for sha, meta in dict(snap.get("files") or {}).items()}

    def walk(node: Any) -> Any:
        if isinstance(node, Mapping):
            if set(node) == {"file"}:
                return where(files[node["file"]]) if node["file"] in files else None
            return {k: walk(v) for k, v in node.items()}
        return [walk(v) for v in node] if isinstance(node, list) else node
    return [walk(b) for b in snap.get("blocks") or []]


def caption(snap: Mapping[str, Any], mark: Optional[Mark] = None, lang: str = "es") -> str:
    """``Ventas por mes, filas 1 a 12. Nightingale, 21 dic 2026``."""
    title = (mark.title if mark else "") or str(snap.get("title") or "")
    part = part_label(mark.part if mark else snap.get("part"), lang)
    app = re.sub(r"(['’]s? Hoard| Hoard)$", "", str(snap.get("app_name") or snap.get("app") or ""))
    when = str(snap.get("taken") or "")[:10]
    if re.fullmatch(r"\d{4}-\d\d-\d\d", when):
        months = "ene feb mar abr may jun jul ago sep oct nov dic" if lang != "en" else "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec"
        when = f"{int(when[8:])} {months.split()[int(when[5:7]) - 1]} {when[:4]}"
    return f"{title}{', ' + part if part else ''}. {', '.join(x for x in (app, when) if x)}".strip()


def cell(value: Any, lang: str = "es") -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return ("Sí" if value else "No") if lang != "en" else ("Yes" if value else "No")
    if isinstance(value, float):
        text = f"{value:.10g}"
        return text.replace(".", ",") if lang != "en" and "e" not in text else text
    return str(value)


def both(value: Any, lang: str = "es") -> str:
    return str(value.get(lang) or value.get("es") or value.get("en") or "") if isinstance(value, Mapping) else str(value if value is not None else "")


def _piece(block: Mapping[str, Any], mark: Mark, lang: str) -> list[dict[str, Any]]:
    kind = block.get("as")

    def picture(path: Any, **more: Any) -> list[dict[str, Any]]:
        return [{"as": "image", "path": path, "alt": str(block.get("alt") or mark.title), **{k: block[k] for k in ("width", "height") if block.get(k)}, **more}] if path else []
    if kind == "table":
        return [{"as": "table", "columns": [both(c, lang) for c in block.get("columns") or []], "rows": [[cell(c, lang) for c in r] for r in block.get("rows") or []],
                 "numeric": numeric_columns(block)}]
    if kind == "chart":
        return picture(block.get("image"), vector=block.get("vector"), columns=block.get("columns"), rows=block.get("rows"), chart=block.get("chart"))
    if kind == "image":
        return picture(block.get("src"), vector=block.get("vector"))
    if kind == "mesh":
        size = block.get("size_mm")
        words = " × ".join(cell(round(float(v), 1), lang).removesuffix(",0").removesuffix(".0") for v in size) + " mm" if size else ""
        return picture(block.get("image")) + ([{"as": "text", "text": words, "format": "plain", "small": True}] if words else [])
    if kind in ("text", "code"):
        return [{"as": "text", "text": str(block.get("text") or ""), "format": "plain" if kind == "code" else block.get("format") or "plain", "quote": bool(block.get("quote")), "code": kind == "code"}]
    if kind == "facts":
        return [{"as": "table", "columns": [], "rows": [[both(f.get("label"), lang), both(f.get("value"), lang)] for f in block.get("items") or []], "numeric": []}]
    if kind == "colors":
        return [{"as": "table", "columns": [], "rows": [[both(c.get("name"), lang), str(c.get("value") or "")] for c in block.get("items") or []], "numeric": []}]
    if kind in ("audio", "video"):
        said = [str(line.get("text") or "") for line in block.get("lines") or []]
        long = f"{int(block['seconds'] // 60)}:{int(block['seconds'] % 60):02d}" if block.get("seconds") else ""
        name = {"audio": ("Audio", "Audio"), "video": ("Vídeo", "Video")}[kind][lang == "en"]
        return picture(block.get("poster") or block.get("image")) + [{"as": "text", "text": "\n".join([f"{name}{', ' + long if long else ''}", *said]), "format": "plain", "small": True}]
    if kind == "document":
        return picture(block.get("image"))
    if kind in ("link", "place"):
        words = str(block.get("url") or "") or f"{block.get('lat')}, {block.get('lon')}"
        return picture(block.get("image")) + [{"as": "text", "text": words, "format": "plain", "small": True}]
    return []


_NUMBER = re.compile(r"[\s€$£]*[-+−]?[\d.,\s]*\d[\s%€$£a-zA-Z°²³]{0,5}")


def numeric_columns(block: Mapping[str, Any]) -> list[int]:
    """The columns that read as figures, to align them to the right."""
    rows, out = block.get("rows") or [], []
    for at in range(len(block.get("columns") or (rows[0] if rows else []))):
        values = [r[at] for r in rows if at < len(r) and r[at] not in (None, "")]
        fine = [v for v in values if isinstance(v, (int, float)) and not isinstance(v, bool) or isinstance(v, str) and _NUMBER.fullmatch(v) and not re.match(r"\d{4}-\d\d", v)]
        if values and len(fine) >= len(values) * 0.6:
            out.append(at)
    return out


_IMAGE_MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif", "svg": "image/svg+xml", "avif": "image/avif"}


def _inside(path: Any) -> str:
    path = Path(str(path))
    try:
        return f"data:{_IMAGE_MIME.get(path.suffix.lstrip('.').lower(), 'application/octet-stream')};base64,{base64.b64encode(path.read_bytes()).decode()}"
    except OSError:
        return ""


def _as_html(pieces: Sequence[Mapping[str, Any]], mark: Mark) -> str:
    out = []
    for p in pieces:
        if p["as"] == "table":
            right = set(p.get("numeric") or ())

            def row(cells: Sequence[Any], tag: str) -> str:
                aligned = [' style="text-align:right"' if i in right else "" for i in range(len(cells))]
                return "<tr>" + "".join(f"<{tag}{aligned[i]}>{html.escape(str(c))}</{tag}>" for i, c in enumerate(cells)) + "</tr>"
            head = f"<thead>{row(p['columns'], 'th')}</thead>" if p["columns"] else ""
            out.append(f"<table>{head}<tbody>{''.join(row(r, 'td') for r in p['rows'])}</tbody></table>")
        elif p["as"] == "image":
            src = _inside(p.get("vector") or p["path"]) or _inside(p["path"])
            if src:
                out.append(f'<img src="{src}" alt="{html.escape(str(p.get("alt") or ""))}">')
        elif p["as"] == "text":
            body = html.escape(str(p["text"]))
            if p.get("code"):
                out.append(f"<pre>{body}</pre>")
            else:
                paragraphs = "".join(f"<p>{_inline(q)}</p>" if p.get("format") == "markdown" else f"<p>{q.replace(chr(10), '<br>')}</p>" for q in re.split(r"\n\s*\n", body) if q.strip())
                out.append(f'<blockquote cite="{html.escape(mark.uri)}">{paragraphs}</blockquote>' if p.get("quote") else f"<div>{paragraphs}</div>")
        else:
            out.append(f"<figcaption>{html.escape(p['text'])}</figcaption>")
    return f'<figure class="hoard-embed" data-uri="{html.escape(mark.uri)}">{"".join(out)}</figure>'


def _inline(escaped: str) -> str:
    """The little Markdown a passage carries (headings, emphasis, lists as lines), over text that is already escaped."""
    text = re.sub(r"^#{1,6}\s+(.*)$", r"<b>\1</b>", escaped, flags=re.M)
    text = re.sub(r"\*\*(?=\S)(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"(?<![\w*])[*_](?=\S)([^*_\n]+?)[*_](?![\w*])", r"<i>\1</i>", text)
    text = re.sub(r"\[([^\]]+)\]\((https?:[^)\s]+)\)", r'<a href="\2">\1</a>', text)
    return text.replace("\n", "<br>")


def _as_markdown(pieces: Sequence[Mapping[str, Any]], assets: Any) -> str:
    out = []
    for p in pieces:
        if p["as"] == "table":
            def line(cells: Sequence[Any]) -> str:
                return "| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in cells) + " |"
            columns = p["columns"] or [""] * max((len(r) for r in p["rows"]), default=1)
            right = set(p.get("numeric") or ())
            out.append("\n".join([line(columns), "| " + " | ".join("---:" if i in right else "---" for i in range(len(columns))) + " |", *map(line, p["rows"])]))
        elif p["as"] == "image":
            source = Path(str(p.get("vector") or p["path"]))
            if assets is not None:
                folder = Path(assets)
                folder.mkdir(parents=True, exist_ok=True)
                name = source.name[:16] + source.suffix
                if not (folder / name).is_file() and source.is_file():
                    (folder / name).write_bytes(source.read_bytes())
                address = f"{folder.name}/{name}"
            else:
                address = _inside(source)
            out.append(f"![{str(p.get('alt') or '').replace(']', ' ')}]({address})")
        elif p["as"] == "text":
            body = f"```\n{p['text']}\n```" if p.get("code") else str(p["text"])
            out.append("\n".join("> " + l if l else ">" for l in body.splitlines()) if p.get("quote") else body)
        else:
            out.append(f"*{p['text']}*")
    return "\n\n" + "\n\n".join(out) + "\n\n"


def _as_text(pieces: Sequence[Mapping[str, Any]]) -> str:
    out = []
    for p in pieces:
        if p["as"] == "table":
            out += ["\t".join(map(str, r)) for r in ([p["columns"]] if p["columns"] else []) + list(p["rows"])]
        elif p["as"] in ("text", "caption"):
            out.append(str(p["text"]))
    return "\n".join(out)


def what_changed(before: Optional[Mapping[str, Any]], after: Optional[Mapping[str, Any]], lang: str = "es") -> str:
    """The difference between two snapshots in one short sentence."""
    a, b = (next(iter((snap or {}).get("blocks") or []), {}) for snap in (before, after))
    es = lang != "en"
    if a.get("as") == b.get("as") and a.get("as") in ("table", "chart"):
        old, new = a.get("rows") or [], b.get("rows") or []
        cells = sum(1 for r, s in zip(old, new) for x, y in zip(r, s) if x != y)
        n, out = abs(len(new) - len(old)), []
        if a.get("columns") != b.get("columns"):
            out.append("otras columnas" if es else "other columns")
        if n:
            more = len(new) > len(old)
            out.append(f"{n} {'fila' if n == 1 else 'filas'} {'más' if more else 'menos'}" if es else f"{n} {'row' if n == 1 else 'rows'} {'more' if more else 'fewer'}")
        if cells:
            out.append(f"{cells} {'celda distinta' if cells == 1 else 'celdas distintas'}" if es else f"{cells} different {'cell' if cells == 1 else 'cells'}")
        if out:
            return ("El original tiene " if es else "The original has ") + (" y " if es else " and ").join(out)
    if a.get("as") == b.get("as") == "mesh" and a.get("size_mm") and b.get("size_mm") and a["size_mm"] != b["size_mm"]:
        return ("La pieza ahora mide " if es else "The piece now measures ") + " × ".join(cell(round(float(v), 1), lang).removesuffix(",0").removesuffix(".0") for v in b["size_mm"]) + " mm"
    said = {"text": ("El pasaje dice otra cosa", "The passage says something else"), "image": ("La imagen es otra", "The picture is another one"),
            "mesh": ("La pieza ha cambiado", "The piece has changed")}.get(str(b.get("as")), ("El original ha cambiado", "The original has changed"))
    return said[0 if es else 1]


# ---------------------------------------------------------------------------------------------------------------------
# the way to the Hub, the tools and the routes
# ---------------------------------------------------------------------------------------------------------------------
def ask_hub(method: str, path: str, body: Any = None, timeout: float = 30.0, raw: bool = False) -> tuple[int, Any]:
    """``(status, json or bytes)`` of the Hub, with the app's token; status 0 when it does not answer."""
    from .fam_gestures import ask_hub as ask
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    status, _headers, answer = ask(method, path, body=data, headers={"Content-Type": "application/json"} if data else {}, timeout=timeout)
    if answer is None:
        return 0, None
    try:
        with answer:
            got = answer.read()
    except OSError:
        return 0, None
    if raw and status == 200:
        return status, got
    try:
        return status, json.loads(got)
    except ValueError:
        return status, None


def script() -> str:
    try:
        return (UI_DIR / "embed.js").read_text(encoding="utf-8")
    except OSError:
        return ""


def catalog() -> list[dict[str, Any]]:
    return [{"name": name, "x-common": "embeds", **{k: v for k, v in tool.items() if k != "readOnly"}, "annotations": {"readOnlyHint": bool(tool["readOnly"])}}
            for name, tool in json.loads(EMBED_TOOLS_JSON).items()]


def call_tool(inlays: Inlays, name: str, args: Mapping[str, Any]) -> dict[str, Any]:
    """Run ``embed_make`` or ``embed_check``; a failure is ``{"ok": False, "code", "error"}``."""
    try:
        if name == "embed_make":
            got = inlays.make(args.get("uri"), str(args.get("part") or ""), mode=str(args.get("mode") or "live"), host=str(args.get("host") or ""), title=str(args.get("title") or ""))
            snap = inlays.snapshot(got["embed"]["seen"]) or {}
            return {"ok": True, "mark": got["mark"], "embed": got["embed"], "shows": [b.get("as") for b in snap.get("blocks") or []], "as_text": inlays.bake(got["mark"], "text")[:1500]}
        if name == "embed_check":
            return inlays.check(str(args.get("host") or ""), args.get("marks") or [])
    except Failed as error:
        return {"ok": False, "code": error.code, "error": str(error)}
    return {"ok": False, "code": "unknown_tool", "error": f"There is no tool {name}."}


def answer(inlays: Inlays, method: str, path: str, query: Mapping[str, str], body: Mapping[str, Any]) -> tuple[int, Any]:
    """The routes for any web framework: ``(status, json)``, or ``(200, {"file": path, "type": mime})``."""
    rest = path[len(PATH):].strip("/")
    try:
        if method == "GET" and rest.startswith("file/"):
            found = inlays.file(rest[5:])
            return (200, {"file": str(found), "type": fm.mime_of(fm.type_of_file(found))}) if found else (404, {"ok": False, "reason": "not_found"})
        if method == "GET" and rest:
            shown = inlays.shown(rest)
            return (200, shown) if shown else (404, {"ok": False, "reason": "not_found"})
        if method == "POST" and not rest:
            return 200, inlays.make(body.get("uri"), str(body.get("part") or ""), mode=str(body.get("mode") or "live"), host=str(body.get("host") or ""),
                                    title=str(body.get("title") or ""), width=str(body.get("width") or ""))
        if method == "POST" and rest == "check":
            return 200, inlays.check(str(body.get("host") or ""), body.get("marks") or [], complete=body.get("complete") is True, propose=body.get("propose") is not False,
                                     lang=str(body.get("lang") or "es"))
        if method == "POST" and rest == "update":
            return 200, inlays.update(body.get("mark"))
        if method == "POST" and rest == "bake":
            return 200, {"ok": True, "text": inlays.bake(str(body.get("text") or ""), str(body.get("to") or "html"), lang=str(body.get("lang") or "es"))}
        if method == "POST" and rest == "removed":
            gone = [m.key for m in map(mark_of, body.get("marks") or []) if m]
            inlays._tell(str(body.get("host") or ""), [], complete=False, gone=gone)
            return 200, {"ok": True}
    except Failed as error:
        return error.status, {"ok": False, "reason": error.code, "error": str(error), **error.more}
    return 404, {"ok": False, "reason": "not_found"}


IMMUTABLE = "private, max-age=31536000, immutable"
#: A file of another app is shown, never run.
FILE_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"


def install_fastapi(app: Any, data_dir: Union[str, "os.PathLike[str]", Inlays, Callable[[], Inlays]], app_id: str = "", *, proposals: Any = None,
                    refit: Any = None, title: Optional[Callable[[str], str]] = None) -> Any:
    """Add the routes and the element to a FastAPI/Starlette app, ahead of any catch-all. Returns the :class:`Inlays`.
    Instead of the data folder it takes an :class:`Inlays`, or a function that gives it (an app that builds it when it starts)."""
    import asyncio

    from starlette.responses import FileResponse, JSONResponse, Response
    if not app_id:
        from . import family
        app_id = str(family.status().get("app") or "")
    inlays = data_dir if isinstance(data_dir, Inlays) or callable(data_dir) else Inlays(data_dir, app_id, proposals=proposals, refit=refit, title=title)

    async def route(request: Any) -> Any:
        body: Any = {}
        if request.method == "POST":
            try:
                body = await request.json()
            except Exception:  # noqa: BLE001
                body = {}
        status, got = await asyncio.to_thread(answer, inlays if isinstance(inlays, Inlays) else inlays(), request.method, request.url.path, dict(request.query_params), body if isinstance(body, dict) else {})
        if status == 200 and set(got) == {"file", "type"}:
            return FileResponse(got["file"], media_type=got["type"], headers={"Cache-Control": IMMUTABLE, "Content-Security-Policy": FILE_POLICY, "X-Content-Type-Options": "nosniff"})
        fixed = request.method == "GET" and status == 200
        return JSONResponse(got, status_code=status, headers={"Cache-Control": IMMUTABLE if fixed else "no-store"})

    async def element(_request: Any) -> Any:
        return Response(script(), media_type="application/javascript", headers={"Cache-Control": "no-cache"})

    routes = getattr(getattr(app, "router", None), "routes", None)
    count = len(routes) if isinstance(routes, list) else 0
    app.add_route(SCRIPT_PATH, element, methods=["GET"], include_in_schema=False)
    app.add_route(PATH, route, methods=["POST"], include_in_schema=False)
    app.add_route(PATH + "/{rest:path}", route, methods=["GET", "POST"], include_in_schema=False)
    if isinstance(routes, list) and len(routes) > count:
        ours = routes[count:]
        del routes[count:]
        routes[0:0] = ours
    return inlays


__all__ = ["Inlays", "Mark", "Spot", "Failed", "mark_of", "marks_in", "spots_in", "read_part", "write_part", "normal_part", "part_label", "digest", "place_files",
           "caption", "what_changed", "catalog", "call_tool", "answer", "install_fastapi", "script", "PATH", "SCRIPT_PATH", "CHARTS"]
