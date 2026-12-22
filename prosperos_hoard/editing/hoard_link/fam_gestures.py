"""The look and the three gestures of the family, in every page an app serves (``docs/commons/gestures.md``).

``install_spa`` calls :func:`install_fastapi` on its own, so an app normally writes no code. It adds, ahead of any
catch-all:

* ``GET /api/family/gestures.js``: Space (a large look at what is selected), Ctrl K (do something with it) and the
  tray, plus ``<hoard-preview>``; its text is ``ui/gestures.js``,
* ``GET /api/family/fast.js``: long lists and repeated work (``docs/commons/speed.md``),
* ``GET /api/family/motion.js``: how things move (``docs/commons/motion.md``); the module above loads it,
* ``GET /api/family/player.js``: ``<hoard-player>``, long listening with its text, chapters and lock screen (``docs/commons/player.md``),
* ``GET /api/family/place.js``: where the person left each thing (``docs/commons/coming-back.md``); the gestures load it,
* ``GET /api/family/theme.css``: ``ui/hoard-theme.css``, and ``GET /api/family/fonts/<file>`` with its fonts,
* ``GET /api/family/gestures/info``: who the app is and how the addresses of its things look in its own pages
  (``x-family.open`` of the manifest), so the module knows what the page is about,
* ``/api/family/hub/<path>``: the few routes of the Hub the gestures need (:data:`GET_ALLOWED`, :data:`POST_ALLOWED`),
  asked with the app's own token, which never reaches the page,

and, with ``inject``, the script in every HTML page. ``HOARD_GESTURES=0`` or ``install_spa(..., gestures=False)`` leaves
it out; a page turns parts off with ``window.hoardGestures = {off: [...]}``. An app that serves its pages without
``install_spa`` calls ``install_fastapi(app)`` itself.

The standard library only; Starlette is imported inside :func:`install_fastapi`.
"""

from __future__ import annotations

import asyncio
import functools
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from . import fam_faults as _faults
from . import family as _family
from . import modelq as _modelq
from ._hubclient import _opener

UI_DIR = Path(__file__).resolve().parent / "ui"
SCRIPT_PATH = "/api/family/gestures.js"
WORLD_PATH = "/api/family/world.js"
FAST_PATH = "/api/family/fast.js"
MOTION_PATH = "/api/family/motion.js"
PLAYER_PATH = "/api/family/player.js"
THEME_PATH = "/api/family/theme.css"
PLACE_PATH = "/api/family/place.js"
INFO_PATH = "/api/family/gestures/info"
#: Two versions of a thing, one against the other: what changed and ``<hoard-compare>`` (``docs/commons/compare.md``).
COMPARE_PATHS = {"/api/family/" + name: name for name in (
    "compare.js", "compare-view.js", "compare-mesh.js", "compare-solid.js", "compare-slides.js", "compare-sound.js", "compare-wave.js", "compare-pages.js", "compare-film.js",
    "embed.js")}                                      # <hoard-embed> and <hoard-embedded>, for the pages that ask for them
#: Hold and talk (``docs/commons/talk.md``): the window and the part that runs in the audio thread.
VOICE_PATHS = {"/api/family/voice.js": "voice.js", "/api/family/voice-mic.js": "voice-mic.js", "/api/family/offline.js": "offline.js"}
FONTS_PATH = "/api/family/fonts/"
HUB_PATH = "/api/family/hub"
FONTS = ("radio-canada.woff2", "literata.woff2", "literata-italic.woff2")
#: What a session guard may let through before the page has its cookie: files that say nothing about the person.
GESTURES_PUBLIC_PATHS = (SCRIPT_PATH, MOTION_PATH, FAST_PATH, PLAYER_PATH, WORLD_PATH, PLACE_PATH, *COMPARE_PATHS, *VOICE_PATHS, THEME_PATH, INFO_PATH, _modelq.SCRIPT_PATH, *(FONTS_PATH + name for name in FONTS), *_faults.FAULTS_PUBLIC_PATHS)
#: The Hub's routes the page may reach through the app.
GET_ALLOWED = re.compile(r"/api/(apps|open|arrival|find|(can|compare|things|materials|embeds|tray|night|proposals|world|places|matters|capture|listen|shortcuts|talk|prose)(/.*)?)")
POST_ALLOWED = re.compile(r"/api/(can|can/.*|search|find|find/(picked|which)|open|arrival/back|compare|apps/[^/]+/open|things/refresh|materials/(convert|convert/resume|redo)|shortcuts/(run|decide|write)|tray/.*|night/.*|proposals/.*|capture/.*|prose/.*|world/.*|listen(/.*)?|talk/.*|places(/open)?)")
#: Routes that answer bytes (an image, a sound), where only the status can say that there are none.
FILES = re.compile(r"/(asset|thumb|material|file|preview\.png|later)(/|$)")
MAX_BODY = 90 * 1024 * 1024
TAG = b'<script type="module" src="/api/family/gestures.js"></script>'
_PASS = ("content-type", "content-length", "content-range", "accept-ranges", "content-disposition", "cache-control", "etag", "last-modified")


def script() -> str:
    """The browser module, or ``""`` when this copy of the package came without it."""
    return _read("gestures.js")


def theme() -> str:
    return _read("hoard-theme.css")


def fast() -> str:
    """Long lists that paint what is on screen, and work that repeats only while somebody looks (``docs/commons/speed.md``)."""
    return _read("fast.js")


def motion() -> str:
    """How things move: what travels, what melts, what is pressed (``docs/commons/motion.md``)."""
    return _read("motion.js")


def _read(name: str) -> str:
    try:
        return (UI_DIR / name).read_text(encoding="utf-8")
    except OSError:
        return ""


def etag(body: bytes) -> str:
    return f'"{hashlib.sha1(body).hexdigest()[:20]}"'      # noqa: S324 - tells two versions apart, nothing else


def font(name: str) -> Optional[bytes]:
    """The bytes of a packaged font, or None."""
    if name not in FONTS:
        return None
    try:
        return (UI_DIR / "fonts" / name).read_bytes()
    except OSError:
        return None


def manifest_folder(start: Union[str, "os.PathLike[str]", None]) -> Path:
    """The folder of :func:`find_manifest`; ``start`` itself without one."""
    here = Path(start or ".").resolve()
    return next((folder for folder in (here, *list(here.parents)[:5]) if (folder / "faustus-plugin.json").is_file()), here)


def find_manifest(start: Union[str, "os.PathLike[str]", None]) -> dict[str, Any]:
    """The ``faustus-plugin.json`` in ``start`` or one of the five folders above it; ``{}`` without one."""
    here = Path(start or ".").resolve()
    for folder in (here, *list(here.parents)[:5]):
        try:
            data = json.loads((folder / "faustus-plugin.json").read_text(encoding="utf-8-sig"))
        except OSError:
            continue
        except ValueError:
            return {}
        return data if isinstance(data, dict) else {}
    return {}


def describe(manifest: Mapping[str, Any], app_id: str = "", name: str = "", *, things: bool = False, hub: str = HUB_PATH) -> dict[str, Any]:
    """The answer of ``/api/family/gestures/info``."""
    own = manifest.get("x-family") if isinstance(manifest.get("x-family"), Mapping) else {}
    opens = [{"uri": str(row["uri"]), "path": str(row["path"])} for row in own.get("open") or []
             if isinstance(row, Mapping) and row.get("uri") and row.get("path") and not row.get("locator")]
    return {"ok": True, "app": app_id or str(manifest.get("id") or ""), "name": str(manifest.get("name") or name or app_id),
            "hub": hub, "things": things, "open": opens}


def inject_script(html: bytes) -> bytes:
    """``html`` with the watcher of faults first in its head and the module before ``</body>`` (or at the end); a page
    that already loads one of them keeps it where it is."""
    if _faults.enabled():
        html = _faults.inject_watch(html)
    if b"/api/family/gestures.js" in html:
        return html
    at = html.lower().rfind(b"</body>")
    return html + TAG if at < 0 else html[:at] + TAG + html[at:]


class InjectMiddleware:
    """Pure ASGI: the module's tag in every HTML page the app serves outside ``/api/``."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or scope.get("method") not in ("GET", "HEAD") or str(scope.get("path", "")).startswith("/api/"):
            await self.app(scope, receive, send)
            return
        start: Any = None
        chunks: list[bytes] = []

        async def wrapped(message: Any) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                headers = {k.lower(): v for k, v in message.get("headers", [])}
                if headers.get(b"content-type", b"").lower().startswith(b"text/html") and not headers.get(b"content-encoding"):
                    start = message
                    return
            elif message["type"] == "http.response.body" and start is not None:
                chunks.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                page = inject_script(b"".join(chunks))
                headers2 = [(k, v) for k, v in start.get("headers", []) if k.lower() not in (b"content-length", b"etag")]
                await send({**start, "headers": [*headers2, (b"content-length", str(len(page)).encode())]})
                await send({"type": "http.response.body", "body": page if scope.get("method") == "GET" else b""})
                return
            await send(message)

        await self.app(scope, receive, wrapped)


def ask_hub(method: str, path: str, *, body: Optional[bytes] = None, headers: Optional[Mapping[str, str]] = None,
            timeout: float = 30.0) -> tuple[int, dict[str, str], Any]:
    """``(status, headers, open response)`` of the Hub, asked with the app's token; status 0 when it does not answer."""
    request = urllib.request.Request(_family._hub() + path, data=body, method=method,
                                     headers={"User-Agent": "hoard-link", **(headers or {}), **_family._headers()})
    try:
        answer = _opener(request).open(request, timeout=timeout)
    except urllib.error.HTTPError as exc:
        answer = exc
    except Exception:  # noqa: BLE001 - down, slow or half-way: the page says that the Hub does not answer
        return 0, {}, None
    return answer.status, {k.lower(): v for k, v in answer.headers.items()}, answer


def _has_route(app: Any, wanted: str) -> bool:
    def walk(routes: Any, prefix: str = "") -> bool:
        for route in routes or []:
            path = getattr(route, "path", None)
            if path is not None and prefix + path == wanted:
                return True
            inner = getattr(route, "original_router", None) or getattr(route, "router", None)
            if inner is not None and inner is not route and walk(getattr(inner, "routes", None), prefix + (getattr(getattr(route, "include_context", None), "prefix", "") or "")):
                return True
        return False
    return walk(getattr(getattr(app, "router", None), "routes", None))


def install_fastapi(app: Any, *, app_id: str = "", name: str = "", root: Union[str, "os.PathLike[str]", None] = None,
                    inject: bool = True) -> dict[str, Any]:
    """Serve the module, the theme, its fonts and the way to the Hub from ``app`` (FastAPI or Starlette). ``root`` is a
    folder at or below the app's ``faustus-plugin.json``. Installing twice changes nothing."""
    from starlette.responses import JSONResponse, Response, StreamingResponse

    if getattr(app.state, "hoard_gestures", None):
        return app.state.hoard_gestures
    if not script():
        return {"installed": False, "reason": "ui/gestures.js is not in this copy of hoard_link"}
    manifest = find_manifest(root)

    def text(read: Any, kind: str) -> Any:
        async def route(request: Any) -> Any:
            body = read().encode("utf-8")
            mark = etag(body)
            headers = {"Cache-Control": "no-cache", "ETag": mark}
            return Response(status_code=304, headers=headers) if request.headers.get("if-none-match") == mark else Response(body, media_type=kind, headers=headers)
        return route

    async def info(request: Any) -> Any:
        who = app_id or str(_family.status().get("app") or "")
        return JSONResponse(describe(manifest, who, name or getattr(app, "title", ""), things=_has_route(app, "/api/family/things/preview")),
                            headers={"Cache-Control": "no-store"})

    async def fonts(request: Any) -> Any:
        body = font(request.path_params["name"])
        if body is None:
            return JSONResponse({"error": "Not found.", "code": "not_found"}, status_code=404)
        return Response(body, media_type="font/woff2", headers={"Cache-Control": "public, max-age=2592000"})

    async def hub(request: Any) -> Any:
        path = "/" + request.path_params["path"].lstrip("/")
        allowed = POST_ALLOWED if request.method == "POST" else GET_ALLOWED
        if not allowed.fullmatch(path) or ".." in path:
            return JSONResponse({"ok": False, "error": "Not found.", "code": "not_found"}, status_code=404)
        raw = str(request.scope.get("raw_path", b"").decode("latin-1") or request.url.path)
        at = raw.find(HUB_PATH + "/")
        target = (raw[at + len(HUB_PATH):] if at >= 0 else path).split("?")[0]
        query = request.scope.get("query_string", b"").decode("latin-1")
        headers = {k: v for k, v in (("Range", request.headers.get("range")), ("If-None-Match", request.headers.get("if-none-match")),
                                     ("Accept-Language", request.headers.get("accept-language"))) if v}
        headers.update(_modelq.passing())
        body = None
        if request.method == "POST":
            if int(request.headers.get("content-length") or 0) > MAX_BODY:
                return JSONResponse({"ok": False, "code": "too_large"}, status_code=413)
            body = await request.body()
            headers["Content-Type"] = request.headers.get("content-type") or "application/json"
        slow = path.endswith("/open") or path == "/api/search" or path.startswith("/api/talk/")
        status, got, answer = await asyncio.to_thread(ask_hub, request.method, target + ("?" + query if query else ""), body=body,
                                                      headers=headers, timeout=90.0 if slow else 30.0)
        if answer is None:
            # An answer the page reads, not a failure: a Hub that is off must not fill the console of every app. A file is.
            return JSONResponse({"ok": False, "reason": "hub_unavailable"}, status_code=503 if FILES.search(path) else 200, headers={"Cache-Control": "no-store"})

        def chunks() -> Any:
            with answer:
                while piece := answer.read(256 * 1024):
                    yield piece

        return StreamingResponse(chunks(), status_code=status, headers={k: v for k, v in got.items() if k in _PASS})

    routes = getattr(app.router, "routes", None)
    before = len(routes) if isinstance(routes, list) else 0
    app.add_route(SCRIPT_PATH, text(script, "application/javascript"), methods=["GET"], include_in_schema=False)
    app.add_route(WORLD_PATH, text(lambda: _read("world.js"), "application/javascript"), methods=["GET"], include_in_schema=False)
    app.add_route(FAST_PATH, text(fast, "application/javascript"), methods=["GET"], include_in_schema=False)
    app.add_route(MOTION_PATH, text(motion, "application/javascript"), methods=["GET"], include_in_schema=False)
    app.add_route(PLAYER_PATH, text(functools.partial(_read, "player.js"), "application/javascript"), methods=["GET"], include_in_schema=False)
    app.add_route(PLACE_PATH, text(lambda: _read("place.js"), "application/javascript"), methods=["GET"], include_in_schema=False)
    app.add_route(THEME_PATH, text(theme, "text/css"), methods=["GET"], include_in_schema=False)
    for path in _faults.FAULTS_PUBLIC_PATHS:
        app.add_route(path, text(functools.partial(_read, path.rsplit("/", 1)[1]), "application/javascript"), methods=["GET"], include_in_schema=False)
    for path, name in {**COMPARE_PATHS, **VOICE_PATHS}.items():
        app.add_route(path, text(functools.partial(_read, name), "application/javascript"), methods=["GET"], include_in_schema=False)
    app.add_route(INFO_PATH, info, methods=["GET"], include_in_schema=False)
    app.add_route(FONTS_PATH + "{name}", fonts, methods=["GET"], include_in_schema=False)
    app.add_route(HUB_PATH + "/{path:path}", hub, methods=["GET", "POST"], include_in_schema=False)
    app.add_route(_modelq.SCRIPT_PATH, text(functools.partial(_read, "modelq.js"), "application/javascript"), methods=["GET"], include_in_schema=False)
    if isinstance(routes, list) and len(routes) > before:
        ours = routes[before:]
        del routes[before:]
        routes[0:0] = ours
    _modelq.install(app)
    _faults.install_fastapi(app, app_id=app_id, folder=manifest_folder(root), manifest=manifest)
    if inject:
        app.add_middleware(InjectMiddleware)
        app.user_middleware.append(app.user_middleware.pop(0))      # inside compression: it must see the HTML itself
    app.state.hoard_gestures = {"installed": True, "script": SCRIPT_PATH, "inject": inject}
    return app.state.hoard_gestures


def serve_file(path: str) -> Optional[tuple[bytes, str, str]]:
    """``(body, content type, cache control)`` for a server that is not Starlette (the Hub), or None."""
    if path == SCRIPT_PATH:
        return script().encode("utf-8"), "application/javascript; charset=utf-8", "no-cache"
    if path == WORLD_PATH:
        return _read("world.js").encode("utf-8"), "application/javascript; charset=utf-8", "no-cache"
    if (name := {**COMPARE_PATHS, **VOICE_PATHS}.get(path)) and (body := _read(name)):
        return body.encode("utf-8"), "application/javascript; charset=utf-8", "no-cache"
    if path == PLAYER_PATH:
        return _read("player.js").encode("utf-8"), "application/javascript; charset=utf-8", "no-cache"
    if path == FAST_PATH:
        return fast().encode("utf-8"), "application/javascript; charset=utf-8", "no-cache"
    if path == MOTION_PATH:
        return motion().encode("utf-8"), "application/javascript; charset=utf-8", "no-cache"
    if path == PLACE_PATH:
        return _read("place.js").encode("utf-8"), "application/javascript; charset=utf-8", "no-cache"
    if path == THEME_PATH:
        return theme().encode("utf-8"), "text/css; charset=utf-8", "no-cache"
    if path == _modelq.SCRIPT_PATH:
        return _read("modelq.js").encode("utf-8"), "application/javascript; charset=utf-8", "no-cache"
    if path in _faults.FAULTS_PUBLIC_PATHS:
        return _read(path.rsplit("/", 1)[1]).encode("utf-8"), "application/javascript; charset=utf-8", "no-cache"
    if path.startswith(FONTS_PATH) and (body := font(path[len(FONTS_PATH):])) is not None:
        return body, "font/woff2", "public, max-age=2592000"
    return None


__all__ = ["SCRIPT_PATH", "PLACE_PATH", "THEME_PATH", "INFO_PATH", "FONTS_PATH", "HUB_PATH", "GESTURES_PUBLIC_PATHS", "install_fastapi",
           "inject_script", "describe", "find_manifest", "serve_file", "script", "theme", "font", "ask_hub"]
