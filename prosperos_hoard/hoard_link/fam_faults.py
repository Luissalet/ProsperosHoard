"""«This is wrong»: what somebody points at, and what fails without anybody saying it (``docs/commons/faults.md``).

``fam_gestures.install_fastapi`` (and so ``install_spa``) calls :func:`install_fastapi`, so an app writes no code. It adds:

* ``GET /api/family/faults-watch.js``, a small classic script at the start of every page: the last steps, console errors
  and failed requests stay in that page's memory; F8 loads ``GET /api/family/faults.js``, which points and reports,
* ``/api/family/faults/…``: ``report``, ``seen`` (errors of the page), ``here`` (what is fixed or watched on this
  screen), ``told``, ``still``, ``forget`` and ``version``, passed on to the Hub with the app's own token,
* the errors of the server itself: exceptions that reach the server or are logged with their traceback, and answers with
  a 5xx, with the request that was being answered, the frames that are the app's and the values they had.

The Hub joins them by cause (``hub/faults.py``). While it is off they wait in ``<data>/faults-outbox.jsonl``. Nothing
leaves this computer. ``HOARD_FAULTS=0`` leaves all of it out. The standard library only.
"""

from __future__ import annotations

import contextvars
import json
import logging
import os
import re
import threading
import time
import traceback
import uuid
from pathlib import Path
from typing import Any, Mapping, Optional, Union
from urllib.parse import parse_qs, urlencode

from . import family as _family

ROUTE = "/api/family/faults"
WATCH_PATH = "/api/family/faults-watch.js"
SCRIPT_PATH = "/api/family/faults.js"
#: What a session guard may let through before the page has its cookie: two scripts that say nothing about the person.
FAULTS_PUBLIC_PATHS = (WATCH_PATH, SCRIPT_PATH)
TAG = b'<script src="/api/family/faults-watch.js"></script>'
OUTBOX = "faults-outbox.jsonl"
MAX_OUTBOX = 24 * 1024 * 1024
MAX_REPORT = 24 * 1024 * 1024
KEEP_BODY = 16 * 1024
#: An answer that says that something is switched off is an answer, not a fault of the app.
AWAY = re.compile(r"unavailable|not_running|not_built|app_away|offline|no_model|not_configured|hub_|faustus_", re.I)
_SECRET = re.compile(r"token|secret|password|passwd|api_?key|authorization|cookie", re.I)
_QUIET = ("CancelledError", "ClientDisconnect", "ConnectionResetError", "BrokenPipeError", "KeyboardInterrupt", "SystemExit", "Unavailable",
          "EndOfStream", "ClosedResourceError")
_SKIP = re.compile(r"(^|/)(\.venv|venv|node_modules|site-packages|hoard_link)/")
_request: contextvars.ContextVar[Optional[dict[str, Any]]] = contextvars.ContextVar("hoard_faults_request", default=None)
_sites: list["Site"] = []
_log = logging.getLogger("hoard_link.faults")


def _cut(value: Any, limit: int) -> str:
    text = str(value)
    return text if len(text) <= limit else text[:limit] + "…"


def _repr(value: Any) -> str:
    try:
        return _cut(re.sub(r"\s+", " ", repr(value)), 160)
    except Exception:  # noqa: BLE001 - somebody's __repr__
        return f"<{type(value).__name__}>"


def frames(tb: Any, root: Path) -> list[dict[str, Any]]:
    """The frames of a traceback that are in ``root``, the deepest last, with the values the last two had."""
    out: list[dict[str, Any]] = []
    live = []
    while tb is not None:
        frame, line = tb.tb_frame, tb.tb_lineno
        tb = tb.tb_next
        try:
            name = Path(frame.f_code.co_filename).resolve().relative_to(root).as_posix()
        except (ValueError, OSError):
            continue
        if not _SKIP.search(name):
            out.append({"file": name, "line": line, "func": frame.f_code.co_name})
            live.append(frame)
    for row, frame in list(zip(out, live))[-2:]:
        row["values"] = {key: _repr(value) for key, value in list(frame.f_locals.items())[:14]
                         if not key.startswith("__") and not _SECRET.search(key) and not callable(value)}
    return out[-12:]


def commit_of(folder: Union[str, "os.PathLike[str]"]) -> str:
    """The commit a checkout is on, without running git; ``""`` when it is not one."""
    base = Path(folder)
    try:
        git = base / ".git"
        if git.is_file():
            git = (base / git.read_text(encoding="utf-8").split(":", 1)[1].strip()).resolve()
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref:"):
            return head
        name = head[4:].strip()
        common = (git / (git / "commondir").read_text(encoding="utf-8").strip()).resolve() if (git / "commondir").is_file() else git
        for place in (git, common):
            if (place / name).is_file():
                return (place / name).read_text(encoding="utf-8").strip()
        for row in (common / "packed-refs").read_text(encoding="utf-8").splitlines():
            if row.endswith(" " + name):
                return row.split(" ", 1)[0]
    except (OSError, IndexError, ValueError):
        pass
    return ""


_UNKNOWN = {"error": "Not found.", "code": "not_found"}


class Site:
    """The faults of one app: what it saw, and its way to the Hub."""

    def __init__(self, app_id: str, folder: Path, manifest: Mapping[str, Any]):
        self.app_id, self.folder, self.manifest = app_id, folder, manifest
        self.commit = commit_of(folder)
        self.started = time.time()
        self._pending: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self._box = threading.Lock()
        self._timer: Optional[threading.Timer] = None

    # -- who and where -----------------------------------------------------------
    def who(self) -> str:
        return self.app_id or str(_family.status().get("app") or "") or str(self.manifest.get("id") or "")

    def version(self) -> dict[str, Any]:
        return {"version": str(self.manifest.get("version") or ""), "commit": self.commit, "started": self.started}

    def outbox(self) -> Path:
        token = str(_family.status().get("token_file") or "")
        return (Path(token).parent if token else Path.home() / ".hoard-link" / (self.who() or "app")) / OUTBOX

    # -- the Hub -----------------------------------------------------------------
    def ask(self, method: str, path: str, body: Any = None, timeout: float = 12.0) -> tuple[int, Any]:
        from .fam_gestures import ask_hub
        raw = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        status, _headers, answer = ask_hub(method, "/api/faults" + path, body=raw, headers={"Content-Type": "application/json"}, timeout=timeout)
        if answer is None:
            return 0, None
        with answer:
            try:
                return status, json.loads(answer.read().decode("utf-8"))
            except (ValueError, OSError):
                return status, None

    def deliver(self, path: str, body: dict[str, Any], timeout: float = 12.0) -> Optional[dict[str, Any]]:
        """Give it to the Hub, or leave it in the outbox: None says that it waits there."""
        body = {**body, "app": self.who(), "app_name": str(self.manifest.get("name") or ""), "version": self.version()}
        status, answer = self.ask("POST", path, body, timeout)
        if status and status < 500 and isinstance(answer, dict):
            self.flush_outbox()
            return answer
        box = self.outbox()
        line = json.dumps({"path": path, "body": body}, ensure_ascii=False) + "\n"
        try:
            with self._box:
                box.parent.mkdir(parents=True, exist_ok=True)
                if (box.stat().st_size if box.is_file() else 0) + len(line) < MAX_OUTBOX:
                    with box.open("a", encoding="utf-8") as fh:
                        fh.write(line)
        except OSError:
            _log.debug("the outbox of faults cannot be written", exc_info=True)
        return None

    def flush_outbox(self) -> None:
        box = self.outbox()
        if not box.is_file() or not self._box.acquire(blocking=False):
            return
        try:
            rows = box.read_text(encoding="utf-8").splitlines()
            left: list[str] = []
            for number, line in enumerate(rows):
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                status, _answer = self.ask("POST", row["path"], row["body"])
                if not status or status >= 500:
                    left = rows[number:]
                    break
            if left:
                box.write_text("\n".join(left) + "\n", encoding="utf-8")
            else:
                box.unlink()
        except OSError:
            _log.debug("the outbox of faults cannot be read", exc_info=True)
        finally:
            self._box.release()

    # -- the errors of the server --------------------------------------------------
    def saw(self, error: Optional[BaseException], message: str = "", asked: Optional[dict[str, Any]] = None) -> None:
        """An error of the server; the same one is told once, with how many times."""
        if error is not None:
            if type(error).__name__ in _QUIET or getattr(error, "_hoard_fault", None):
                return
            try:
                error._hoard_fault = True      # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001 - an exception with slots
                pass
        asked = asked if asked is not None else _request.get()
        found = frames(error.__traceback__, self.folder) if error is not None else []
        if error is not None and not found and not asked:
            return                                                    # somebody else's error in the same process
        name = type(error).__name__ if error is not None else f"HTTP {(asked or {}).get('status', 500)}"
        event: dict[str, Any] = {"kind": "server", "name": name, "message": _cut(error if error is not None else message, 600), "frames": found,
                                 "at": time.time(), "times": 1}
        if error is not None:
            cause = error.__cause__ or error.__context__
            if cause is not None and not found:
                event["frames"] = frames(cause.__traceback__, self.folder)
            event["trace"] = _cut("".join(traceback.format_exception(type(error), error, error.__traceback__)[-14:]), 6000)
        if asked:
            asked["told"] = True
            if callable(asked.get("complete")):
                asked["complete"]()
            event["request"] = {key: asked[key] for key in ("method", "path", "query", "route", "body", "status") if asked.get(key)}
        key = f"{name}|{event['message'][:200]}|{(found or [{}])[-1].get('func')}|{(asked or {}).get('route')}"
        with self._lock:
            same = self._pending.get(key)
            if same:
                same["times"] += 1
            elif len(self._pending) < 40:
                self._pending[key] = event
            if self._timer is None:
                self._timer = threading.Timer(0.8, self._flush)
                self._timer.daemon = True
                self._timer.start()

    # -- the routes ----------------------------------------------------------------
    def get(self, what: str, screen: str = "") -> tuple[int, dict[str, Any]]:
        if what == "version":
            return 200, self.version()
        if what != "here":
            return 404, dict(_UNKNOWN)
        query = urlencode({"app": self.who(), "commit": self.commit, "screen": screen[:300]})
        status, answer = self.ask("GET", "/here?" + query, None, 5.0)
        if status and isinstance(answer, dict):
            self.flush_outbox()
        return 200, answer if isinstance(answer, dict) and status == 200 else {"ok": False, "fixed": [], "watching": []}

    def post(self, what: str, raw: bytes) -> tuple[int, dict[str, Any]]:
        if what not in ("report", "seen", "told", "still", "forget"):
            return 404, dict(_UNKNOWN)
        if len(raw) > MAX_REPORT:
            return 413, {"ok": False, "code": "too_large", "error": "The report is too large."}
        try:
            body = json.loads(raw.decode("utf-8"))
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return 400, {"ok": False, "code": "invalid_json", "error": "Invalid JSON."}
        if what == "report":
            body.setdefault("id", "f_" + uuid.uuid4().hex[:12])       # the same one if it has to wait and be sent again
        answer = self.deliver("/" + what, body, 25.0 if what == "report" else 8.0)
        if answer is None:
            return 202, {"ok": True, "waiting": True, "id": body.get("id")}
        return int(answer.get("status") or 400) if answer.get("ok") is False else 200, answer

    def _flush(self) -> None:
        with self._lock:
            events, self._pending, self._timer = list(self._pending.values()), {}, None
        if events:
            try:
                self.deliver("/seen", {"events": events})
            except Exception:  # noqa: BLE001 - never an error about an error
                _log.debug("faults not delivered", exc_info=True)


class _Logged(logging.Handler):
    """Errors an app catches, logs with their traceback and answers in its own way."""

    def __init__(self, sites: Optional[list["Site"]] = None):
        super().__init__(logging.ERROR)
        self.sites = _sites if sites is None else sites

    def emit(self, record: logging.LogRecord) -> None:
        if record.levelno < logging.ERROR or record.name.startswith("hoard_link.faults") or not record.exc_info or not record.exc_info[1]:
            return
        asked = _request.get()
        for site in list(self.sites):
            if asked is not None and asked.get("site") is not site:
                continue
            try:
                site.saw(record.exc_info[1])
            except Exception:  # noqa: BLE001 - logging never fails
                pass


class FaultsMiddleware:
    """Pure ASGI, outside the rest: knows which request is being answered and sees how it ends."""

    def __init__(self, app: Any, site: Site):
        self.app, self.site = app, site

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        path = str(scope.get("path", ""))
        family = path.startswith("/api/family/")                      # shared code or the app's own: only when it breaks
        if scope.get("type") != "http" or family and (path.startswith((ROUTE, WATCH_PATH)) or path.endswith((".js", ".css", ".woff2"))):
            await self.app(scope, receive, send)
            return
        asked: dict[str, Any] = {"site": self.site, "method": scope.get("method"), "path": path, "query": scope.get("query_string", b"").decode("latin-1")[:600]}
        kept = bytearray()
        answer = bytearray()

        async def listen() -> Any:
            message = await receive()
            if message.get("type") == "http.request" and len(kept) < KEEP_BODY:
                kept.extend(message.get("body", b"")[:KEEP_BODY - len(kept)])
            return message

        async def tell(message: Any) -> None:
            if message["type"] == "http.response.start":
                asked["status"] = message["status"]
            elif asked.get("status", 0) >= 500 and len(answer) < 600:
                answer.extend(message.get("body", b"")[:600])
            await send(message)

        def complete() -> None:
            asked["route"] = getattr(scope.get("route"), "path", "") or ""
            kind = next((v for k, v in scope.get("headers") or [] if k == b"content-type"), b"").decode("latin-1")
            if kept and re.search(r"json|urlencoded|text", kind):
                asked["body"] = _hide(kept.decode("utf-8", "replace"))

        asked["complete"] = complete
        mark = _request.set(asked)
        try:
            await self.app(scope, listen, tell)
        except Exception as exc:
            self.site.saw(exc, asked=asked)
            raise
        finally:
            _request.reset(mark)
        if asked.get("status", 0) >= 500 and not asked.get("told"):
            text = answer.decode("utf-8", "replace")
            if asked["status"] == 500 or not family and not AWAY.search(text):
                self.site.saw(None, _said(text), asked)


def _hide(text: str) -> str:
    return re.sub(r'("[^"]*(?:token|secret|password|api_?key)[^"]*"\s*:\s*)"[^"]*"', r'\1"…"', text, flags=re.I)


def _said(text: str) -> str:
    try:
        data = json.loads(text)
    except ValueError:
        return _cut(text, 300)
    found = next((data[key] for key in ("error", "detail", "message") if isinstance(data, dict) and data.get(key)), text)
    return _cut(found.get("message", found) if isinstance(found, dict) else found, 300)


def inject_watch(html: bytes) -> bytes:
    """``html`` with the watcher first in ``<head>``: it has to be there before the page's own scripts."""
    if b"/api/family/faults-watch.js" in html:
        return html
    found = re.search(rb"<head(\s[^>]*)?>", html, re.I)
    return html[:found.end()] + TAG + html[found.end():] if found else html


def enabled() -> bool:
    return os.environ.get("HOARD_FAULTS", "1").strip().lower() not in ("0", "false", "no", "off")


def site_of(app_id: str, folder: Union[str, "os.PathLike[str]"]) -> Optional[Site]:
    """The faults of an app whose server is not Starlette; ``folder`` is at or below its ``faustus-plugin.json``."""
    if not enabled():
        return None
    from .fam_gestures import find_manifest, manifest_folder
    return Site(app_id, manifest_folder(folder), find_manifest(folder) or {})


def serve(site: Optional[Site], method: str, path: str, query: str = "", raw: bytes = b"") -> Optional[tuple[int, dict[str, Any]]]:
    """Its routes, for that server: ``(status, body)``, or None when ``path`` is not one of them. The body of a POST has at
    most :data:`MAX_REPORT` bytes, and only the app's own page may ask."""
    if site is None or not path.startswith(ROUTE + "/"):
        return None
    what = path[len(ROUTE) + 1:]
    return site.post(what, raw) if method == "POST" else site.get(what, parse_qs(query).get("screen", [""])[0])


def install_fastapi(app: Any, *, app_id: str = "", folder: Union[str, "os.PathLike[str]", None] = None, manifest: Optional[Mapping[str, Any]] = None) -> Optional[Site]:
    """The routes and the errors of ``app`` (FastAPI or Starlette). ``folder`` is where its ``faustus-plugin.json`` is."""
    import asyncio

    from starlette.responses import JSONResponse

    if getattr(app.state, "hoard_faults", None) or not enabled():
        return getattr(app.state, "hoard_faults", None)
    site = Site(app_id, Path(folder or ".").resolve(), manifest or {})
    fresh = {"Cache-Control": "no-store"}

    async def read(request: Any) -> Any:
        status, body = await asyncio.to_thread(site.get, request.path_params["what"], request.query_params.get("screen", ""))
        return JSONResponse(body, status_code=status, headers=fresh)

    async def write(request: Any) -> Any:
        raw = bytearray()
        async for piece in request.stream():
            raw.extend(piece)
            if len(raw) > MAX_REPORT:
                break
        status, body = await asyncio.to_thread(site.post, request.path_params["what"], bytes(raw))
        return JSONResponse(body, status_code=status, headers=fresh)

    routes = getattr(app.router, "routes", None)
    before = len(routes) if isinstance(routes, list) else 0
    app.add_route(ROUTE + "/{what}", read, methods=["GET"], include_in_schema=False)
    app.add_route(ROUTE + "/{what}", write, methods=["POST"], include_in_schema=False)
    if isinstance(routes, list) and len(routes) > before:
        ours = routes[before:]
        del routes[before:]
        routes[0:0] = ours
    app.add_middleware(FaultsMiddleware, site=site)
    if not _sites:
        for name in ("", "uvicorn", "uvicorn.error"):                 # uvicorn's own do not always reach the root logger
            logger = logging.getLogger(name)
            if not name or not logger.propagate:
                logger.addHandler(_Logged())
    _sites.append(site)
    app.state.hoard_faults = site
    return site


__all__ = ["ROUTE", "WATCH_PATH", "SCRIPT_PATH", "FAULTS_PUBLIC_PATHS", "Site", "site_of", "serve", "MAX_REPORT", "install_fastapi", "inject_watch", "commit_of", "frames"]
