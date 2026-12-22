"""Working without a connection, from the app's side (``docs/commons/offline.md``).

* ``GET /api/family/offline.js``: the browser part (``ui/offline.js``), for the page and for its service worker: the last good
  answer, what is sent when the connection is back, in order, and the files kept to use meanwhile,
* ``GET /sw.js``: the service worker, told by the app which addresses it answers from what was kept (``reads``) and which
  requests may leave later (``sends``),
* ``GET /manifest.webmanifest``: what the phone needs to install the app, with ``share`` to receive what other apps share,
* a request that is sent again with the same ``X-Hoard-Once`` gets the answer of the first time and is not done twice.

``service.install_pwa`` is this same function without ``reads`` or ``sends``. Standard library only; Starlette is imported
inside :func:`install_fastapi`.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence, Union

from . import family as _family
from .fam_gestures import _read, etag

SCRIPT_PATH = "/api/family/offline.js"
WORKER_PATH = "/sw.js"
MANIFEST_PATH = "/manifest.webmanifest"
SHARE_PATH = "/share-in"
#: What a session guard may let through before the page has its cookie: files that say nothing about the person.
OFFLINE_PUBLIC_PATHS = (SCRIPT_PATH, WORKER_PATH, MANIFEST_PATH)
ONCE_HEADER = "X-Hoard-Once"
DID_AT_HEADER = "X-Hoard-Did-At"
KEEP_ANSWERS = 2000
KEEP_S = 30 * 86400.0
MAX_ANSWER = 256 * 1024

_WORKER = """// Service worker of {name}. What it keeps and what may leave later is said by the app; how, in /api/family/offline.js.
importScripts("/api/family/offline.js?v={version}");
hoardOffline.serve({config});
"""

DEFAULT_ICONS = (
    {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
    {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"},
)


def script() -> str:
    """The browser part, or ``""`` when this copy of the package came without it."""
    return _read("offline.js")


def build_mark(static_dir: Union[str, "os.PathLike[str]", None], version: str = "0") -> str:
    """What names the cache of a build: the hash of its ``index.html``, or ``version`` without one."""
    if static_dir:
        try:
            return hashlib.sha256((Path(static_dir) / "index.html").read_bytes()).hexdigest()[:12]
        except OSError:
            pass
    return version


def worker(*, name: str, prefix: str, mark: str, reads: Sequence[str] = (), sends: Sequence[str] = (),
           share: Optional[Mapping[str, str]] = None, shell: Sequence[str] = ("/",)) -> str:
    """The text of ``/sw.js``. ``reads`` and ``sends`` are regular expressions of whole paths, without the query."""
    own = hashlib.sha1(script().encode("utf-8")).hexdigest()[:10]      # noqa: S324 - tells two versions apart, nothing else
    config: dict[str, Any] = {"mark": f"{mark}-{own[:6]}", "prefix": prefix, "shell": list(shell), "reads": list(reads), "sends": list(sends)}
    if share:
        config["share"] = {"at": share.get("at") or SHARE_PATH, "to": share["to"], "then": share.get("then") or "/"}
    return (_WORKER.replace("{name}", name.replace("\n", " ")).replace("{version}", own)
            .replace("{config}", json.dumps(config, ensure_ascii=False, indent=1)))


def manifest(*, name: str, short_name: str = "", theme: str = "#1b1c1e", background: str = "#1b1c1e", icons: Sequence[Mapping[str, Any]] = (),
             start_url: str = "/", lang: str = "es", share: Optional[Mapping[str, Any]] = None, shortcuts: Sequence[Mapping[str, Any]] = ()) -> dict[str, Any]:
    out: dict[str, Any] = {"name": name, "short_name": short_name or name, "id": start_url, "start_url": start_url, "scope": "/", "display": "standalone",
                           "background_color": background, "theme_color": theme, "lang": lang, "icons": [dict(i) for i in (icons or DEFAULT_ICONS)]}
    if share:
        out["share_target"] = {"action": share.get("at") or SHARE_PATH, "method": "POST", "enctype": "multipart/form-data",
                               "params": {"title": "title", "text": "text", "url": "url",
                                          "files": [{"name": "files", "accept": list(share.get("accept") or ("image/*", "audio/*", "video/*", "application/pdf", "text/*", "*/*"))}]}}
    if shortcuts:
        out["shortcuts"] = [dict(s) for s in shortcuts]
    return out


def did_at(headers: Mapping[str, str]) -> Optional[datetime]:
    """When the person did it, for a request that may have waited hours for a connection; None when it says nothing."""
    said = headers.get(DID_AT_HEADER) or headers.get(DID_AT_HEADER.lower()) or ""
    try:
        when = datetime.fromisoformat(said.replace("Z", "+00:00"))
    except ValueError:
        return None
    when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
    return min(when, datetime.now(timezone.utc))


class Once:
    """The answers already given to requests with an id, so one that is sent again is not done twice.

    ``begin(id)`` -> None (do it), ``"busy"`` (the first one is still running) or the kept ``(status, content type, body)``.
    ``finish(id, …)`` keeps a good answer; anything else is forgotten, so it can be tried again. With ``path`` the ids survive
    a restart (one JSON line each; the file is rewritten when it doubles)."""

    def __init__(self, path: Union[str, "os.PathLike[str]", None] = None, *, keep: int = KEEP_ANSWERS):
        self.path, self.keep = Path(path) if path else None, keep
        self._lock = threading.Lock()
        self._busy: set[str] = set()
        self._answers: Optional[OrderedDict[str, tuple[float, int, str, str]]] = None
        self._lines = 0

    def _load(self) -> OrderedDict[str, tuple[float, int, str, str]]:
        if self._answers is None:
            self._answers = OrderedDict()
            try:
                lines = self.path.read_text(encoding="utf-8").splitlines() if self.path else []
            except OSError:
                lines = []
            for line in lines:
                try:
                    key, at, status, kind, body = json.loads(line)
                except ValueError:
                    continue                                       # cut short by a power loss
                self._answers[key] = (at, status, kind, body)
            self._lines = len(lines)
            self._trim()
        return self._answers

    def _trim(self) -> None:
        rows, oldest = self._answers, time.time() - KEEP_S
        assert rows is not None
        while rows and (len(rows) > self.keep or next(iter(rows.values()))[0] < oldest):
            rows.popitem(last=False)

    def begin(self, key: str) -> Union[None, str, tuple[int, str, bytes]]:
        with self._lock:
            row = self._load().get(key)
            if row is not None:
                return row[1], row[2], row[3].encode("utf-8")
            if key in self._busy:
                return "busy"
            self._busy.add(key)
            return None

    def finish(self, key: str, status: int = 0, kind: str = "application/json", body: bytes = b"") -> None:
        with self._lock:
            self._busy.discard(key)
            if not 200 <= status < 300:
                return
            try:
                text = body.decode("utf-8") if len(body) <= MAX_ANSWER else '{"ok": true}'
            except UnicodeDecodeError:
                text = '{"ok": true}'
            rows = self._load()
            rows[key] = (time.time(), status, kind, text)
            self._trim()
            if not self.path:
                return
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self._lines > 2 * self.keep:
                    from .atomic import write_text_atomic
                    write_text_atomic(self.path, "".join(json.dumps([k, *v], ensure_ascii=False) + "\n" for k, v in rows.items()))
                    self._lines = len(rows)
                else:
                    with open(self.path, "a", encoding="utf-8", newline="\n") as fh:
                        fh.write(json.dumps([key, *rows[key]], ensure_ascii=False) + "\n")
                    self._lines += 1
            except OSError:
                pass                                               # the answer is still known until this process ends


def valid_id(value: Any) -> str:
    """The id of a request, or ``""``: 8 to 64 letters, digits, dots or dashes."""
    text = str(value or "").strip()
    return text if 8 <= len(text) <= 64 and all(c.isalnum() or c in "-_." for c in text) and text.isascii() else ""


class OnceMiddleware:
    """Pure ASGI: a write that comes again with the same ``X-Hoard-Once`` gets the first answer."""

    def __init__(self, app: Any, once: Once):
        self.app, self.once = app, once

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        key = ""
        if scope.get("type") == "http" and scope.get("method") not in ("GET", "HEAD", "OPTIONS"):
            key = next((valid_id(v.decode("latin-1")) for k, v in scope.get("headers") or [] if k.lower() == ONCE_HEADER.lower().encode()), "")
        if not key:
            await self.app(scope, receive, send)
            return
        key = f"{key} {scope.get('path', '')}"
        known = self.once.begin(key)
        if known is not None:
            status, kind, body = (425, "application/json", b'{"ok": false, "error": "still working on it", "code": "busy"}') if known == "busy" else known
            await send({"type": "http.response.start", "status": status,
                        "headers": [(b"content-type", kind.encode("latin-1")), (b"content-length", str(len(body)).encode()), (b"x-hoard-again", b"1")]})
            await send({"type": "http.response.body", "body": body})
            return
        status, kind, chunks, size, ended = 0, "application/json", [], 0, False

        async def watched(message: Any) -> None:
            nonlocal status, kind, size, ended
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = {k.lower(): v for k, v in message.get("headers", [])}
                kind = headers.get(b"content-type", b"application/json").decode("latin-1")
                if headers.get(b"content-encoding"):
                    size = MAX_ANSWER + 1                          # packed: it is remembered as done, without its text
            elif message["type"] == "http.response.body":
                size += len(message.get("body", b""))
                if size <= MAX_ANSWER:
                    chunks.append(message.get("body", b""))
                if not message.get("more_body"):
                    ended = True
                    self.once.finish(key, status, kind, b"".join(chunks) if size <= MAX_ANSWER else b'{"ok": true}')
            await send(message)

        try:
            await self.app(scope, receive, watched)
        finally:
            if not ended:
                self.once.finish(key)


def install_fastapi(app: Any, *, name: str, short_name: str = "", prefix: str = "", theme: str = "#1b1c1e", background: str = "#1b1c1e",
                    icons: Sequence[Mapping[str, Any]] = (), start_url: str = "/", lang: str = "es",
                    static_dir: Union[str, "os.PathLike[str]", None] = None, version: str = "0", reads: Sequence[str] = (), sends: Sequence[str] = (),
                    share: Optional[Mapping[str, Any]] = None, shell: Sequence[str] = ("/",), shortcuts: Sequence[Mapping[str, Any]] = (),
                    data_dir: Union[str, "os.PathLike[str]", None] = None) -> Once:
    """Serve the browser part, the service worker and the manifest from ``app``, ahead of any catch-all, and answer only once
    to a repeated send. ``prefix`` names the app's caches (the app id by default). Returns the :class:`Once` in use."""
    from starlette.requests import Request
    from starlette.responses import Response

    cache = prefix or str(_family.status().get("app") or "") or "".join(c if c.isalnum() else "-" for c in name.lower()).strip("-") or "hoard"
    shown = json.dumps(manifest(name=name, short_name=short_name, theme=theme, background=background, icons=icons, start_url=start_url, lang=lang,
                                share=share, shortcuts=shortcuts), ensure_ascii=False)

    async def script_route(request: Request) -> Response:
        body = script().encode("utf-8")
        mark = etag(body)
        headers = {"Cache-Control": "no-cache", "ETag": mark}
        return Response(status_code=304, headers=headers) if request.headers.get("if-none-match") == mark else Response(body, media_type="application/javascript", headers=headers)

    async def worker_route(request: Request) -> Response:
        text = worker(name=name, prefix=cache, mark=build_mark(static_dir, version), reads=reads, sends=sends, share=share, shell=shell)
        return Response(text, media_type="application/javascript", headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})

    async def manifest_route(request: Request) -> Response:
        return Response(shown, media_type="application/manifest+json", headers={"Cache-Control": "no-cache"})

    routes = getattr(app.router, "routes", None)
    before = len(routes) if isinstance(routes, list) else 0
    for path, handler in ((SCRIPT_PATH, script_route), (WORKER_PATH, worker_route), (MANIFEST_PATH, manifest_route)):
        app.add_route(path, handler, methods=["GET", "HEAD"], include_in_schema=False)
    if isinstance(routes, list) and len(routes) > before:
        ours = routes[before:]
        del routes[before:]
        routes[0:0] = ours
    folder = data_dir or _family.status().get("data_dir")
    once = Once(Path(folder) / "sent-once.jsonl" if folder else None)
    app.add_middleware(OnceMiddleware, once=once)
    app.user_middleware.append(app.user_middleware.pop(0))         # inside the session guard and the compression
    return once


def serve_file(path: str) -> Optional[tuple[bytes, str, str]]:
    """``(body, content type, cache control)`` of the browser part for a server that is not Starlette (the Hub), or None."""
    return (script().encode("utf-8"), "application/javascript; charset=utf-8", "no-cache") if path == SCRIPT_PATH else None


__all__ = ["SCRIPT_PATH", "WORKER_PATH", "MANIFEST_PATH", "SHARE_PATH", "OFFLINE_PUBLIC_PATHS", "ONCE_HEADER", "DID_AT_HEADER", "Once", "OnceMiddleware",
           "install_fastapi", "worker", "manifest", "build_mark", "did_at", "valid_id", "script", "serve_file"]
