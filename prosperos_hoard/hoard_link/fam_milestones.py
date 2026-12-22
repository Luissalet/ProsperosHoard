"""Milestones: what the person did with an app between two dates, told by the app that has it.

One short function of the app answers one question, «what happened here between these two dates that its owner would
remember?», with rows of two kinds::

    from .hoard_link import fam_milestones as ms

    def milestones(q):                                   # q.start, q.end (dates in UTC), q.about, q.has(when)
        for b in books():                                # what goes on for weeks: its rhythm, month by month
            yield ms.thread("book", b.id, b.title, unit="words", months=ms.by_month((d, n) for d, n in words_per_day(b)),
                            started=b.created, total=b.words, where=("capítulo 14 de 22", "chapter 14 of 22"),
                            first=ms.version(b.created, text=opening_then), latest=ms.version(b.updated, text=opening_now))
        for c in finished_chapters(q.start, q.end):      # what happened one day
            yield ms.milestone("finished", "chapter", c.id, c.title, at=c.finished, of=("book", c.book), quote=c.last_lines, rank=4)

    ms.install_fastapi(app, "writer", milestones)

which serves ``GET /api/family/milestones?from=&to=&about=``. The contract is ``docs/commons/milestones.md``; the Node twin
is ``js/hoard-commons/milestones.js``. The Hub's yearbook (``hoard_link/hub/yearbook.py``) is who asks.

Three rules: only what the person would call theirs (no autosaves, crawls, tests or jobs of a machine); no invented dates
(what has none is left out); and money, health and mail only when ``q.about`` names them.

``python -m hoard_link.fam_milestones probe http://127.0.0.1:5188 --token data/mcp-token --year 2026`` asks a running app
and says what is wrong. Standard library only; ``starlette`` is imported by :func:`install_fastapi`.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import sys
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Iterable, Optional

from . import fam_materials as fm

VERSION = 1
PATH = "/api/family/milestones"
PICTURE_PATH = PATH + "/picture"
MAX_MILESTONES = 600
MAX_THREADS = 80
MAX_QUOTE = 700
MAX_NOTE = 160

#: What can happen to a thing (closed): the Hub writes the sentence, in the person's language.
WHAT = ("started", "finished", "made", "arrived", "went", "read", "played", "learned", "published", "resumed", "dropped")
#: What stays out unless the person lets it in.
ABOUT = ("money", "health", "mail")
STATES = ("open", "finished", "dropped")
#: What a thread is measured in: ``(Spanish singular, plural, English singular, plural)``. Any other unit: a
#: ``{"es": [one, many], "en": [one, many]}``.
UNITS: dict[str, tuple[str, str, str, str]] = {
    "words": ("palabra", "palabras", "word", "words"),
    "pages": ("página", "páginas", "page", "pages"),
    "hours": ("hora", "horas", "hour", "hours"),
    "minutes": ("minuto", "minutos", "minute", "minutes"),
    "days": ("día", "días", "day", "days"),
    "prints": ("impresión", "impresiones", "print", "prints"),
    "photos": ("foto", "fotos", "photo", "photos"),
    "recipes": ("receta", "recetas", "recipe", "recipes"),
    "meals": ("plato", "platos", "dish", "dishes"),
    "links": ("lectura", "lecturas", "read", "reads"),
    "cards": ("tarjeta", "tarjetas", "card", "cards"),
    "exercises": ("ejercicio", "ejercicios", "exercise", "exercises"),
    "sessions": ("sesión", "sesiones", "session", "sessions"),
    "versions": ("versión", "versiones", "version", "versions"),
    "commits": ("cambio", "cambios", "change", "changes"),
    "things": ("cosa", "cosas", "thing", "things"),
}


# ---------------------------------------------------------------------------------------------------------------------
# dates
# ---------------------------------------------------------------------------------------------------------------------
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def when_of(value: Any) -> Optional[str]:
    """A date as the contract writes it: ``2026-03-14`` when only the day is known, else ISO in UTC."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    text = str(value).strip() if value not in (None, "") else ""
    if _DAY.match(text):
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return None
    return fm.iso(value)


def day_of(value: Any) -> Optional[date]:
    """The day something happened where the person is (a moment in UTC falls on the day of this computer's clock)."""
    text = when_of(value)
    if not text:
        return None
    if len(text) == 10:
        return date.fromisoformat(text)
    return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone().date()


def month_of(value: Any) -> Optional[str]:
    day = day_of(value)
    return f"{day.year:04d}-{day.month:02d}" if day else None


def by_month(rows: Iterable[Any]) -> dict[str, float]:
    """``{"2026-03": 21450}`` of ``(when, amount)`` pairs, or of plain dates (one each)."""
    out: dict[str, float] = {}
    for row in rows:
        when, amount = row if isinstance(row, (tuple, list)) and len(row) == 2 else (row, 1)
        month = month_of(when)
        try:
            number = float(amount)
        except (TypeError, ValueError):
            continue
        if month and number > 0:
            out[month] = out.get(month, 0) + number
    return {k: round(v, 2) if v % 1 else int(v) for k, v in sorted(out.items())}


@dataclass
class Span:
    """What is asked: from ``start`` (included) to ``end`` (excluded), as moments in UTC, and the private matters the
    person let in."""

    start: datetime
    end: datetime
    about: frozenset[str] = frozenset()
    limit: int = MAX_MILESTONES

    @classmethod
    def of(cls, first: Any, last: Any, about: Iterable[str] = ()) -> "Span":
        """From the first to the last day, both included, on this computer's clock."""
        a, b = day_of(first), day_of(last)
        if a is None or b is None or b < a:
            raise ValueError("from and to are dates, in order")

        def moment(d: date) -> datetime:
            return datetime(d.year, d.month, d.day).astimezone().astimezone(timezone.utc)
        return cls(moment(a), moment(b + timedelta(days=1)), frozenset(x for x in about if x in ABOUT))

    @property
    def first_day(self) -> date:
        return self.start.astimezone().date()

    @property
    def last_day(self) -> date:
        return (self.end.astimezone() - timedelta(seconds=1)).date()

    @property
    def start_iso(self) -> str:
        return fm.iso(self.start) or ""

    @property
    def end_iso(self) -> str:
        return fm.iso(self.end) or ""

    @property
    def start_ts(self) -> float:
        return self.start.timestamp()

    @property
    def end_ts(self) -> float:
        return self.end.timestamp()

    def has(self, value: Any) -> bool:
        day = day_of(value)
        return day is not None and self.first_day <= day <= self.last_day


# ---------------------------------------------------------------------------------------------------------------------
# rows
# ---------------------------------------------------------------------------------------------------------------------
def _both(value: Any) -> Any:
    """``("es", "en")``, ``{"es", "en"}`` or one text for both."""
    if isinstance(value, dict):
        es, en = value.get("es"), value.get("en")
    elif isinstance(value, (tuple, list)):
        es, en = (list(value) + [None, None])[:2]
    else:
        es = en = value
    clean = [" ".join(str(v or "").split())[:MAX_NOTE] for v in (es or en, en or es)]
    return {"es": clean[0], "en": clean[1]} if clean[0] else None


def version(at: Any, *, text: Any = None, picture: Any = None, uri: str = "") -> dict[str, Any]:
    """How something was one day: a short text (its opening lines, its first paragraph) or a picture file."""
    return {"at": at, "text": text, "picture": picture, "uri": uri}


def milestone(what: str, kind: str, id: Any, title: Any, *, at: Any, until: Any = None, of: Any = None, note: Any = None, quote: Any = None,
              rank: int = 3, first: bool = False, picture: Any = None, about: str = "", type: str = "", uri: str = "") -> dict[str, Any]:
    """Something that happened to a thing one day (or ``at``–``until``). ``of``: the thread it belongs to, ``(kind, id)`` or
    its address. ``note``: a detail in a few words, ``(Spanish, English)``: «a la tercera», «43 horas». ``quote``: a passage of the
    thing itself. ``rank`` 1 (one of many) to 5 (what would be told to a friend). ``first``: the first of its kind the app has
    ever had, not the first of the year."""
    return {"row": "milestone", "what": what, "kind": kind, "id": id, "title": title, "at": at, "until": until, "of": of, "note": note, "quote": quote,
            "rank": rank, "first": first, "picture": picture, "about": about, "type": type, "uri": uri}


def thread(kind: str, id: Any, title: Any, *, months: Optional[dict[str, float]] = None, unit: Any = "things", started: Any = None, last: Any = None,
           ended: Any = None, state: str = "open", total: Any = None, where: Any = None, first: Any = None, latest: Any = None, picture: Any = None,
           about: str = "", type: str = "", uri: str = "") -> dict[str, Any]:
    """Something that goes on for weeks: a novel, a course, a game, a project. ``months`` says its rhythm (:func:`by_month`) in
    ``unit``, inside and outside the dates asked; ``where``: where it stands now, ``("capítulo 14 de 22", "chapter 14 of 22")``;
    ``first`` and ``latest``: two :func:`version` of it."""
    return {"row": "thread", "kind": kind, "id": id, "title": title, "months": months or {}, "unit": unit, "started": started, "last": last, "ended": ended,
            "state": state, "total": total, "where": where, "first": first, "latest": latest, "picture": picture, "about": about, "type": type, "uri": uri}


def unit_of(value: Any) -> dict[str, list[str]]:
    if isinstance(value, dict) and isinstance(value.get("es"), (list, tuple)) and isinstance(value.get("en"), (list, tuple)):
        return {k: [str(x) for x in list(value[k])[:2]] for k in ("es", "en")}
    es1, es2, en1, en2 = UNITS.get(str(value), UNITS["things"])
    return {"es": [es1, es2], "en": [en1, en2]}


@dataclass
class Provider:
    """The app's function behind the contract. :meth:`answer` gives ``(status, body)`` for any web framework."""

    app: str
    fn: Callable[[Span], Any]
    manifest: Optional[str] = None
    _pictures: "OrderedDict[str, str]" = field(default_factory=OrderedDict)
    _types: dict[str, str] = field(default_factory=dict)
    _read_at: float = 0.0

    def _type(self, kind: str) -> str:
        path = self.manifest = self.manifest or fm.find_manifest()
        try:
            when = os.stat(path).st_mtime if path else 0.0
            if when != self._read_at:
                with open(path, encoding="utf-8-sig") as fh:
                    self._types = {t["kind"]: t["type"] for t in fm.read_declaration(json.load(fh))["things"]}
                self._read_at = when
        except (OSError, ValueError, TypeError):
            pass
        return self._types.get(kind, "")

    def _picture(self, value: Any) -> Optional[str]:
        """The address that serves a picture file of the app; None when it is not there."""
        path = str(value or "")
        if not path or not os.path.isfile(path):
            return None
        key = hashlib.sha1(os.path.abspath(path).encode("utf-8", "replace")).hexdigest()[:24]
        self._pictures[key] = path
        self._pictures.move_to_end(key)
        while len(self._pictures) > 4000:
            self._pictures.popitem(last=False)
        return f"{PICTURE_PATH}?k={key}"

    def picture(self, key: str) -> Optional[str]:
        path = self._pictures.get(str(key or ""))
        return path if path and os.path.isfile(path) else None

    def _version(self, raw: Any) -> Optional[dict[str, Any]]:
        if not isinstance(raw, dict) or not when_of(raw.get("at")):
            return None
        text = " ".join(str(raw.get("text") or "").split())[:MAX_QUOTE]
        picture = self._picture(raw.get("picture"))
        if not text and not picture:
            return None
        return {"at": when_of(raw["at"]), "text": text or None, "picture": picture, "uri": raw.get("uri") or None}

    def _row(self, raw: Any, span: Span) -> Optional[dict[str, Any]]:
        if not isinstance(raw, dict) or not raw.get("kind") or raw.get("id") in (None, ""):
            return None
        about = str(raw.get("about") or "")
        if about and about not in span.about:
            return None
        title = " ".join(str(raw.get("title") or "").split())[:300]
        if not title:
            return None                                       # what has no name cannot be told
        out = {"uri": raw.get("uri") or fm.uri_of(self.app, raw["kind"], raw["id"]), "kind": raw["kind"], "title": title,
               "type": raw.get("type") or self._type(raw["kind"]) or "data", "picture": self._picture(raw.get("picture")), "about": about or None}
        if raw.get("row") == "thread":
            months = {k: v for k, v in (raw.get("months") or {}).items() if re.fullmatch(r"\d{4}-\d{2}", str(k)) and isinstance(v, (int, float)) and v > 0}
            started, last = when_of(raw.get("started")), when_of(raw.get("last"))
            low, high = f"{span.first_day:%Y-%m}", f"{span.last_day:%Y-%m}"
            if not any(low <= m <= high for m in months) and not any(span.has(v) for v in (started, last, raw.get("ended"))):
                return None
            state = raw.get("state") if raw.get("state") in STATES else "open"
            return {**out, "months": dict(sorted(months.items())), "unit": unit_of(raw.get("unit")), "started": started, "last": last,
                    "ended": when_of(raw.get("ended")), "state": state, "total": raw.get("total"), "where": _both(raw.get("where")),
                    "first": self._version(raw.get("first")), "latest": self._version(raw.get("latest"))}
        at, until = when_of(raw.get("at")), when_of(raw.get("until"))
        if not at or raw.get("what") not in WHAT or not (span.has(at) or (until and span.has(until))):
            return None
        of = raw.get("of")
        if isinstance(of, (tuple, list)) and len(of) == 2:
            of = fm.uri_of(self.app, str(of[0]), of[1])
        try:
            rank = max(1, min(5, int(raw.get("rank") or 3)))
        except (TypeError, ValueError):
            rank = 3
        return {**out, "what": raw["what"], "at": at, "until": until, "of": of or None, "note": _both(raw.get("note")),
                "quote": str(raw.get("quote") or "").strip()[:MAX_QUOTE] or None, "rank": rank, "first": bool(raw.get("first"))}

    async def answer(self, params: Any) -> tuple[int, dict[str, Any]]:
        try:
            span = Span.of(params.get("from"), params.get("to"), str(params.get("about") or "").split(","))
        except ValueError as exc:
            return 400, {"ok": False, "reason": "bad_dates", "error": str(exc)}
        rows = await _run(self.fn, span)
        threads, marks = [], []
        for raw in rows or []:
            row = self._row(raw, span)
            if row is not None:
                (threads if raw.get("row") == "thread" else marks).append(row)
        threads.sort(key=lambda t: -sum(t["months"].values()))
        # Too many: what matters most stays, and the rest is said, not hidden.
        kept = sorted(sorted(marks, key=lambda m: (-m["rank"], not m["first"]))[:MAX_MILESTONES], key=lambda m: m["at"])
        return 200, {"ok": True, "v": VERSION, "app": self.app, "from": span.first_day.isoformat(), "to": span.last_day.isoformat(),
                     "threads": threads[:MAX_THREADS], "milestones": kept, "left": len(marks) - len(kept) + max(0, len(threads) - MAX_THREADS)}


async def _run(fn: Callable[..., Any], *args: Any) -> Any:
    import asyncio
    if inspect.iscoroutinefunction(fn):
        return await fn(*args)

    def plain() -> Any:
        got = fn(*args)
        return got if inspect.isawaitable(got) else list(got or [])
    got = await asyncio.to_thread(plain)
    return await got if inspect.isawaitable(got) else got


def install_fastapi(app: Any, app_id: str = "", milestones: Optional[Callable[[Span], Any]] = None, *, manifest: Optional[str] = None) -> Provider:
    """Add the route to a FastAPI/Starlette app, ahead of any catch-all it registered and behind its guard."""
    import logging
    from starlette.responses import FileResponse, JSONResponse
    if not app_id:
        from . import family
        app_id = str(family.status().get("app") or "")
    if not app_id or milestones is None:
        raise ValueError("install_fastapi(app, app_id, milestones): both are required")
    provider = Provider(app_id, milestones, manifest)
    log = logging.getLogger("hoard_link.fam_milestones")
    headers = {"Cache-Control": "no-store"}

    async def milestones_route(request: Any) -> Any:
        try:
            status, body = await provider.answer(request.query_params)
        except Exception as exc:  # noqa: BLE001 - one answer for any failure of the app's function
            log.exception("%s failed", PATH)
            status, body = 500, {"ok": False, "reason": "error", "error": f"{type(exc).__name__}: {exc}"[:300]}
        return JSONResponse(body, status_code=status, headers=headers)

    async def picture_route(request: Any) -> Any:
        path = provider.picture(request.query_params.get("k") or "")
        if not path:
            return JSONResponse({"ok": False, "reason": "not_found"}, status_code=404, headers=headers)
        return FileResponse(path, media_type=fm.mime_of(fm.type_of_file(path)), headers={"Cache-Control": "private, max-age=60"})

    routes = getattr(getattr(app, "router", None), "routes", None)
    before = len(routes) if isinstance(routes, list) else 0
    app.add_route(PATH, milestones_route, methods=["GET"], include_in_schema=False)
    app.add_route(PICTURE_PATH, picture_route, methods=["GET"], include_in_schema=False)
    if isinstance(routes, list) and len(routes) > before:
        ours = routes[before:]
        del routes[before:]
        routes[0:0] = ours
    return provider


# ---------------------------------------------------------------------------------------------------------------------
# the checker
# ---------------------------------------------------------------------------------------------------------------------
def check_answer(body: Any) -> list[str]:
    """What is wrong in an answer of the route, one line each."""
    if not isinstance(body, dict) or not body.get("ok"):
        return [f"not an answer: {str(body)[:200]}"]
    bad = []
    for row in [*(body.get("threads") or []), *(body.get("milestones") or [])]:
        name = f"{row.get('uri')} ({row.get('title')})"
        if fm.parse_uri(row.get("uri")) is None:
            bad.append(f"{name}: the address is not hoard://<app>/<kind>/<id>")
        if row.get("type") == "data":
            bad.append(f"{name}: no type; declare the kind {row.get('kind')!r} in x-family.materials.things or pass type=")
        if re.fullmatch(r"[\W\d_]+|[0-9a-f-]{16,}|untitled.*|sin t[ií]tulo.*", str(row.get("title") or "").strip().lower()):
            bad.append(f"{name}: a title nobody wrote")
    return bad


def probe(base: str, token: str, first: str, last: str, about: str = "", say: Callable[[str], None] = print) -> list[str]:
    from urllib.parse import urlencode
    status, body, took = fm._fetch(base, f"{PATH}?{urlencode({'from': first, 'to': last, 'about': about})}", token)
    if status != 200:
        return [f"{PATH} answered {status}: {str(body)[:200]}"]
    say(f"{len(body.get('threads') or [])} threads and {len(body.get('milestones') or [])} milestones in {took * 1000:.0f} ms")
    for t in body.get("threads") or []:
        say(f"  ~ {t['title'][:60]}: {t['months']} {t['unit']['en'][1]}, {t['state']}")
    for m in (body.get("milestones") or [])[:60]:
        say(f"  {m['at'][:10]} {m['what']:9} {m['rank']}{'*' if m['first'] else ' '} {m['title'][:60]}" + (f" ({m['note']['es']})" if m.get("note") else ""))
    bad = check_answer(body)
    if took > 5:
        bad.append(f"it took {took:.1f} s (5 at most)")
    for picture in [r.get("picture") for r in [*(body.get("threads") or []), *(body.get("milestones") or [])] if r.get("picture")][:3]:
        got, raw, _ = fm._fetch(base, picture, token, raw=True)
        if got != 200 or not raw:
            bad.append(f"the picture {picture} answered {got}")
    return bad


def main(argv: Optional[list[str]] = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="fam_milestones", description="Ask a running app for its milestones and check the answer.")
    parser.add_argument("command", choices=["probe"])
    parser.add_argument("url")
    parser.add_argument("--token", default="", help="the token, or the file that holds it")
    parser.add_argument("--year", type=int, default=time.localtime().tm_year)
    parser.add_argument("--from", dest="first")
    parser.add_argument("--to", dest="last")
    parser.add_argument("--about", default="", help="money,health,mail")
    args = parser.parse_args(argv)
    token = args.token
    if token and os.path.isfile(token):
        with open(token, encoding="utf-8") as fh:
            token = fh.read().strip()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    bad = probe(args.url, token, args.first or f"{args.year}-01-01", args.last or f"{args.year}-12-31", args.about)
    for line in bad:
        print("  !", line)
    print("ok" if not bad else f"{len(bad)} problems")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
