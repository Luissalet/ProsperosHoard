"""Thin family transport for the Faustus copilot HTTP/stream contract."""
import json
import logging
import urllib.request

from . import modelq
from .fam_gestures import GESTURES_PUBLIC_PATHS

_log = logging.getLogger(__name__)


def multipart_context(body, content_type, origin, *, fields=None):
    """Replace only a context field; keep uploaded bytes and MIME framing exact.

    ``fields`` (a dict), when given, receives the parsed ``context`` / ``hoard_context`` and the ``session`` text, so
    the relay can tell which conversation and project a turn belongs to."""
    import re
    from email.message import Message
    from email.parser import BytesHeaderParser
    header = Message()
    header['Content-Type'] = content_type
    boundary = header.get_param('boundary')
    if header.get_content_type() != 'multipart/form-data' or not boundary:
        return body
    separators = list(re.finditer(rb'(?:^|\r\n)--' + re.escape(boundary.encode()) + rb'(?:--)?(?:\r\n|$)', body))
    replacements = []
    for start, end in zip(separators, separators[1:]):
        part = body[start.end():end.start()]
        split = part.find(b'\r\n\r\n')
        if split < 0:
            continue
        headers = BytesHeaderParser().parsebytes(part[:split] + b'\r\n\r\n')
        name = headers.get_param('name', header='Content-Disposition')
        if name == 'session' and fields is not None:
            fields[name] = part[split + 4:].decode('utf-8', errors='replace')
        if name not in ('context', 'hoard_context'):
            continue
        context = json.loads(part[split + 4:].decode('utf-8'))
        if isinstance(context, dict):
            if fields is not None:
                fields[name] = context
            context['origin'] = {**context.get('origin', {}), **origin}
            replacements.append((start.end() + split + 4, end.start(), json.dumps(context, ensure_ascii=False).encode('utf-8')))
    for start, end, replacement in reversed(replacements):
        body = body[:start] + replacement + body[end:]
    return body


RECHECK_VALUES = frozenset({"1", "true", "yes", "on"})


def recheck_value(raw):
    """The one ``recheck`` rule of every copilot relay (FastAPI, standard library, Node and the Hub's own host).

    ``1``, ``true``, ``yes`` and ``on``, in any letter case, ask for a recheck; anything else (absent, empty, ``0``,
    ``false`` or an unknown word) is a plain read answered from memory with 200, never a validation error. When the
    parameter is repeated, the last value decides."""
    return isinstance(raw, str) and raw.lower() in RECHECK_VALUES


ALLOWED_PREFIXES = ("/api/hoard-copilot/", "/api/chat/", "/api/session/", "/api/sessions/")
ALLOWED_EXACT = ("/api/chat_stream", "/api/session", "/api/sessions", "/api/upload")


def allowed_route(path):
    """True when ``path`` (what the browser asks the relay to forward) is one of the copilot operations.

    Dot segments are refused, plain or percent-encoded (``/api/chat/../settings``, ``/api/chat/%2e%2e/settings``): an
    upstream that resolves them would otherwise be reached outside the list with the server's token."""
    from urllib.parse import unquote, urlsplit
    if not isinstance(path, str) or not path.startswith("/") or path.startswith("//") or "\\" in path:
        return False
    parts = urlsplit(path)
    if parts.scheme or parts.netloc:
        return False
    decoded = unquote(unquote(parts.path))
    if "\\" in decoded or any(segment in (".", "..") for segment in decoded.split("/")):
        return False
    return parts.path.startswith(ALLOWED_PREFIXES) or parts.path in ALLOWED_EXACT


class CopilotClient:
    def __init__(self, hub_url, token):
        self.url = hub_url.rstrip("/") + "/api/link/copilot"
        self.token = token
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def open(self, path, *, method="GET", body=None, raw_body=None, content_type=None, headers=None):
        envelope = {"path": path, "method": method, "headers": headers or {}}
        if isinstance(body, (bytes, bytearray)) and raw_body is None:
            raw_body, body = body, None
        if body is not None:
            envelope["body"] = body
        if raw_body is not None:
            import base64
            envelope['raw_body'] = base64.b64encode(raw_body).decode('ascii')
            envelope['content_type'] = content_type or 'application/octet-stream'
        request = urllib.request.Request(self.url, data=json.dumps(envelope, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json", **modelq.passing()}, method="POST")
        return self.opener.open(request, timeout=900)

    def request(self, path, *, method="GET", body=None):
        with self.open(path, method=method, body=body) as response:
            return json.load(response)

    def events(self, session_id, *, cursor=None):
        from urllib.parse import quote
        path = "/api/chat/resume/" + quote(session_id, safe="")
        if cursor is not None:
            path += "?cursor=" + str(cursor)
        with self.open(path) as response:
            for line in response:
                yield line.decode("utf-8")


DESTINATION_HEADER = "X-Hoard-Copilot-Destination"
SETTINGS_PATH = "/api/copilot/settings"
PANEL_PATH = "/api/hoard-copilot/panel.js"
RUN_HEADER = "x-odysseus-run-id"
RESUME_PATH = "/api/chat/resume/"
STOP_PATH = "/api/chat/stop/"
# A panel turn is admitted, builds its context and connects the origin app before Faustus sends headers.
RELAY_HEADER_TIMEOUT = 300
PANEL_LOAD_TIMEOUT = 10


def copilot_data_space_id(data_dir, *, create=False):
    """The data space identity of this app profile (``copilot-space-id``). Only the relay setup creates it."""
    from pathlib import Path
    from uuid import uuid4

    space_file = Path(data_dir) / "copilot-space-id"
    if create:
        space_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            with space_file.open("x", encoding="utf-8") as file:
                file.write(str(uuid4()))
        except FileExistsError:
            pass
    return space_file.read_text(encoding="utf-8").strip()


def endpoint_destination(base):
    """``pc`` for a loopback endpoint, ``remote`` for any other one, ``unknown`` before any publication."""
    from ipaddress import ip_address
    from urllib.parse import urlsplit

    if not base:
        return "unknown"
    host = urlsplit(base).hostname
    try:
        return "pc" if ip_address(host).is_loopback else "remote"
    except ValueError:
        return "pc" if host in ("localhost", "localhost.") else "remote"


def family_links():
    """``{"family_links": "/api/family/uri-links.js"}`` when this app serves the «family links» script
    (``fam_open.install_fastapi``), else ``{}``: the launcher only asks for the script when the info names it.
    ``fam_open`` is looked up among the modules already loaded: an app that never installed it is not made to."""
    import sys

    module = sys.modules.get((__package__ + "." if __package__ else "") + "fam_open")
    try:
        script = module.installed_script() if module is not None else None
    except Exception:  # noqa: BLE001 - an older fam_open beside a newer copilot
        script = None
    return {"family_links": script} if script else {}


def copilot_info(app_id, app_name, space_id, base, destination=None):
    """Describe the published endpoint for either HTTP transport."""
    return {"app_id": app_id, "app_name": app_name or app_id, "data_space_id": space_id,
            "panel_url": "/api/copilot/panel.js", "server": "/", "tool_server_id": app_id,
            "settings_url": base + "/studio/settings" if base else None,
            "destination": destination or endpoint_destination(base), **family_links()}


def panel_turn(fields):
    """``(session, project)`` of a turn the panel starts, from its body or multipart fields; ``None`` without a session.

    ``project`` is the context's ``project.external_project_id`` when it is a short id, else ``None``."""
    import re

    if not isinstance(fields, dict):
        return None
    context = fields.get("hoard_context") or fields.get("context")
    project = context.get("project") if isinstance(context, dict) else None
    ident = project.get("external_project_id") if isinstance(project, dict) else None
    session = fields.get("session")
    if not isinstance(session, str) or not 0 < len(session) <= 160:
        return None
    project = ident if isinstance(ident, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,160}", ident) else None
    return session, project


class RelayTurn:
    """What a ``stream_hook`` learns about one streamed answer of the relay."""

    __slots__ = ("request", "app_id", "route", "method", "resume", "replay", "session", "project", "status")

    def __init__(self, **values):
        for name in self.__slots__:
            setattr(self, name, values.get(name))


async def relay_response(client, request, receive, *, stream, timeout):
    """Wait for a complete module or for the headers that open a proxied stream; ``None`` when the browser left first."""
    import asyncio

    async def wait():
        if receive is None:
            return await client.send(request, stream=stream)

        async def watch_disconnect():
            while (await receive())["type"] != "http.disconnect":
                pass

        sending = asyncio.create_task(client.send(request, stream=stream))
        watching = asyncio.create_task(watch_disconnect())
        try:
            done, _ = await asyncio.wait((sending, watching), return_when=asyncio.FIRST_COMPLETED)
            if sending in done:
                return sending.result()
            watching.result()
            return None
        finally:
            watching.cancel()
            if not sending.done():
                sending.cancel()
            await asyncio.gather(sending, watching, return_exceptions=True)

    if timeout is None:
        return await wait()
    try:
        return await asyncio.wait_for(wait(), timeout)
    except asyncio.TimeoutError as exc:  # a distinct class before Python 3.11
        raise TimeoutError(str(exc)) from exc


def make_copilot_router(app_id, data_dir, *, faustus_urls=None, token=None, app_name=None, stream_hook=None,
                        probe_head_start=None, header_timeout=None, panel_timeout=None):
    """Mount a thin local relay; all panel/chat/agent behavior stays in Faustus.

    FastAPI is optional for the library; only hosting apps import this factory.

    ``stream_hook(chunks, turn)``, when given, wraps every ``text/event-stream`` answer: it receives the async byte
    iterator and a ``RelayTurn`` (the request, route, method, whether it resumes a run or replays one, the session and
    the project the run was started for) and returns the async iterator the browser gets. Apps observe or filter their
    own stream events there without changing this package.

    ``probe_head_start`` (seconds): ``None`` checks the endpoints one after the other (the configured ones first, then
    the Hub's placement). A number checks them together, the preferred one (the last that answered, else the first
    configured) that long ahead of the rest, and keeps the first that answers.

    ``header_timeout`` bounds the wait for an upstream answer's headers (a turn waits its admission before them) and
    ``panel_timeout`` the load of the panel module; both answer 504 when they run out. ``None`` (the default) waits
    without a bound; ``RELAY_HEADER_TIMEOUT`` and ``PANEL_LOAD_TIMEOUT`` are the values a panel host can pass.
    Either way a browser that leaves before the headers cancels the upstream request."""
    import asyncio
    import base64
    import time
    from urllib.parse import unquote, urlsplit
    from anyio import CancelScope
    from fastapi import APIRouter, HTTPException, Request
    from fastapi.responses import RedirectResponse, Response, StreamingResponse
    import httpx
    from .config import LinkConfig

    config = LinkConfig.load()
    urls = faustus_urls or config.faustus_urls
    token = token if token is not None else config.faustus_token
    headers = {"Authorization": "Bearer " + token} if token else {}
    router = APIRouter(prefix="/api/copilot")
    router.hoard_copilot = app_id  # lets install_spa see that this app already has its relay
    space_id = copilot_data_space_id(data_dir, create=True)
    selected = None
    last_good = None
    started_check = completed_check = 0
    runs = {}

    class RelayStream(StreamingResponse):
        """Close the upstream answer and its client even when the browser leaves mid-stream."""

        def __init__(self, source, upstream, client, forwarded):
            super().__init__(source, status_code=upstream.status_code, headers=forwarded)
            self.upstream = upstream
            self.client = client

        async def __call__(self, scope, receive, send):
            try:
                await super().__call__(scope, receive, send)
            finally:
                with CancelScope(shield=True):
                    try:
                        await self.upstream.aclose()
                    finally:
                        await self.client.aclose()

    async def probe(client, base, delay):
        if delay:
            await asyncio.sleep(delay)
        try:
            response = await client.get(base + "/api/hoard-copilot/capabilities", headers=headers,
                                        timeout=3 if base.startswith("http://127.") else 8)
            if response.status_code == 200:
                capabilities = response.json()
                if isinstance(capabilities, dict) and capabilities.get("contract_version"):
                    return base
        except (httpx.HTTPError, ValueError):
            pass
        return None

    async def locate(*, recheck=False):
        from . import where

        nonlocal selected, last_good, started_check, completed_check
        if not recheck and selected and time.monotonic() < selected["until"]:
            return selected
        started_check += 1
        check = started_check
        # Faustus may have been moved to a Spark by the Hub's "Run on": the placed address is tried after the
        # configured ones (they refuse at once when it is off here). The choice is re-checked every few seconds.
        candidates = await asyncio.to_thread(where.faustus_urls, urls, None, hub=config.hub_url)
        candidates = list(dict.fromkeys(base.rstrip("/") for base in candidates))
        found = None
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            if probe_head_start is None:
                for base in candidates:
                    found = await probe(client, base, 0)
                    if found:
                        break
            else:
                if last_good in candidates:
                    candidates.remove(last_good)
                    candidates.insert(0, last_good)
                probes = [asyncio.create_task(probe(client, base, 0 if index == 0 else probe_head_start))
                          for index, base in enumerate(candidates)]
                try:
                    for completed in asyncio.as_completed(probes):
                        found = await completed
                        if found:
                            break
                finally:
                    for task in probes:
                        task.cancel()
                    await asyncio.gather(*probes, return_exceptions=True)
        target = None
        if found:
            last_good = found
            destination = endpoint_destination(found)
            if destination != "pc":
                # Name the Spark the Hub placed Faustus on (``spark:3``) from the same short-lived placement cache.
                destination = where.faustus_destination(found, await asyncio.to_thread(where.current, config.hub_url))
            target = {"url": found, "destination": destination, "until": time.monotonic() + 20}
        # Checks can finish out of order. Only the newest started one publishes; an older success reports the current
        # publication, which a newer failure may already have cleared. An older failure still fails its own request.
        if check > completed_check:
            completed_check = check
            selected = target
        if target is not None and selected is not None:
            return selected
        raise HTTPException(503, "Faustus copilot is unavailable on the configured endpoints",
                            headers={DESTINATION_HEADER: "unavailable"})

    def find_run(session, run=None):
        now = time.monotonic()
        if run:
            saved = runs.get((session, run))
            return saved if saved and saved["until"] > now else None
        return next((saved for (sid, _), saved in reversed(runs.items())
                     if sid == session and saved["until"] > now), None)

    def observe_run(target, upstream, media_type, turn, resume_session):
        """Remember which Faustus runs a streamed turn, so its resume and stop reach the same one."""
        if not upstream.is_success or media_type != "text/event-stream":
            return None
        run = upstream.headers.get(RUN_HEADER)
        session, project = turn or (resume_session, None)
        if not session or not run or len(run) > 160:
            return None
        saved = find_run(session, run)
        if saved:
            return saved["project"] if saved["target"]["url"] == target["url"] else None
        if upstream.headers.get("x-faustus-idempotent-replay"):
            project = None
        runs[session, run] = {"target": target, "project": project, "until": time.monotonic() + 1800}
        if len(runs) > 128:
            del runs[next(iter(runs))]
        return project

    async def relay(path, method="GET", body=None, content_type="application/json", extra_headers=None, *,
                    turn=None, request=None):
        nonlocal selected
        extra_headers = extra_headers or {}
        route = urlsplit(path).path
        resume = method == "GET" and route.startswith(RESUME_PATH)
        stop = method == "POST" and route.startswith(STOP_PATH)
        session = unquote(route.removeprefix(RESUME_PATH if resume else STOP_PATH)) if resume or stop else None
        run_header = next((value for name, value in extra_headers.items() if name.lower() == RUN_HEADER), None)
        saved = find_run(session, run_header) if session else None
        target = saved["target"] if saved else await locate()

        client = httpx.AsyncClient(timeout=None, trust_env=False)
        upstream = None
        panel_asset = route == PANEL_PATH
        receive = request.receive if request is not None else None
        try:
            outgoing = client.build_request(method, target["url"] + path, content=body,
                                            headers={**headers, **modelq.passing(), **extra_headers, "Content-Type": content_type})
            upstream = await relay_response(client, outgoing, receive, stream=not panel_asset,
                                            timeout=panel_timeout if panel_asset else header_timeout)
        except (httpx.HTTPError, TimeoutError) as exc:
            if selected is target:
                selected = None
            from . import where
            where.forget()
            if isinstance(exc, TimeoutError):
                detail = ("Faustus copilot did not load the conversation panel in time" if panel_asset
                          else "Faustus copilot did not send response headers in time")
                raise HTTPException(504, detail, headers={DESTINATION_HEADER: "connection_lost"}) from exc
            raise HTTPException(503, "Faustus copilot connection failed",
                                headers={DESTINATION_HEADER: "connection_lost"}) from exc
        finally:
            if upstream is None:
                await client.aclose()
        if upstream is None:
            return Response(status_code=499)  # the browser left before Faustus answered

        try:
            media_type = upstream.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            project = observe_run(target, upstream, media_type, turn, session if resume else None)
            stream = upstream.aiter_bytes()
            if stream_hook is not None and media_type == "text/event-stream":
                try:
                    stream = stream_hook(stream, RelayTurn(
                        request=request, app_id=app_id, route=route, method=method, resume=resume,
                        replay=bool(upstream.headers.get("x-faustus-idempotent-replay")),
                        session=(turn[0] if turn else session), project=project, status=upstream.status_code))
                except Exception:  # noqa: BLE001 - the app's hook must not cost the person their turn
                    _log.exception("copilot stream_hook of %s failed; relaying the answer without it", app_id)
            forwarded = {key: value for key, value in upstream.headers.items() if key.lower() in (
                "content-type", RUN_HEADER, "x-faustus-idempotent-replay", "x-faustus-api-version")}
            forwarded[DESTINATION_HEADER] = target["destination"]
            return RelayStream(stream, upstream, client, forwarded)
        except BaseException:
            # Nothing owns the open answer yet: close it and its client here, then report the failure.
            with CancelScope(shield=True):
                try:
                    await upstream.aclose()
                finally:
                    await client.aclose()
            raise

    @router.get("/info")
    async def info(recheck: str = ""):
        """Identify this app. A plain read answers from memory with the destination last published by the relay or a
        recheck ("unknown" before any) and starts no check, so an agent reading the data space is never held by the
        network. The panel asks with ``recheck=1`` to see which Faustus answers now; see ``recheck_value`` for the
        values that ask (an empty or unknown value is a plain read, not a 422)."""
        target = await locate(recheck=True) if recheck_value(recheck) else selected
        return copilot_info(app_id, app_name, space_id, target["url"] if target else None,
                            target["destination"] if target else None)

    @router.get("/settings")
    async def settings():
        """Open Faustus's settings wherever it answers now (usable from metadata served before any check)."""
        target = await locate()
        return RedirectResponse(target["url"] + "/studio/settings", status_code=302, headers={"Cache-Control": "no-store"})

    @router.get("/panel.js")
    async def panel(request: Request):
        return await relay(PANEL_PATH, request=request)

    @router.post("/proxy")
    async def proxy(request: Request):
        try:
            envelope = await request.json()
            path = envelope.get("path", "")
            route = urlsplit(path).path
            if not allowed_route(path):
                raise ValueError("Unknown copilot operation")
            body = None
            fields = {}
            method = str(envelope.get("method", "GET")).upper()
            is_start = route == "/api/chat_stream" and method == "POST"
            if "raw_body" in envelope:
                body = base64.b64decode(envelope["raw_body"], validate=True)
                body = multipart_context(body, envelope.get('content_type', ''), {'app_id': app_id, 'data_space_id': space_id},
                                         fields=fields if is_start else None)
            elif "body" in envelope:
                payload = envelope["body"]
                if isinstance(payload, dict):
                    for field in ("context", "hoard_context"):
                        if isinstance(payload.get(field), dict):
                            payload[field]["origin"] = {**payload[field].get("origin", {}), "app_id": app_id, "data_space_id": space_id}
                    fields = payload
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            forwarded_headers = {name: value for name, value in (envelope.get("headers") or {}).items()
                                 if name.lower() in ("x-faustus-client-version", RUN_HEADER)}
            return await relay(path, method, body, envelope.get("content_type", "application/json"), forwarded_headers,
                               turn=panel_turn(fields) if is_start else None, request=request)
        except (ValueError, TypeError, AttributeError) as exc:
            raise HTTPException(400, "Invalid copilot transport request") from exc

    return router


def has_copilot(app):
    """True when ``app`` already serves ``/api/copilot/info`` (its own relay, or ``install_copilot`` ran), looking through
    included routers too (FastAPI keeps them as one route object)."""
    def walk(routes, prefix=""):
        for route in routes or []:
            path = getattr(route, "path", None)
            if path and prefix + path == "/api/copilot/info":
                return True
            inner = getattr(route, "original_router", None) or getattr(route, "router", None)
            if inner is not None and inner is not route:
                if getattr(inner, "hoard_copilot", None):
                    return True
                context = getattr(route, "include_context", None)
                extra = getattr(context, "prefix", "") or ""
                if walk(getattr(inner, "routes", None), prefix + extra):
                    return True
        return False
    return bool(getattr(getattr(app, "state", None), "hoard_copilot", None)) or walk(getattr(getattr(app, "router", None), "routes", None))


LAUNCHER_PATH = "/api/copilot/launcher.js"
# What an app's own session guard must let through for the copilot to start: the page loads the launcher before the
# session cookie exists. ``/info``, ``panel.js`` and ``/proxy`` stay behind the guard.
# The gestures, the theme and its fonts are there too: they arrive with the page and say nothing about the person.
COPILOT_PUBLIC_PATHS = (LAUNCHER_PATH, *GESTURES_PUBLIC_PATHS)
# The anti-CSRF header the launcher sends with its own requests (``/info`` and ``/proxy``): an app that refuses
# state-changing requests without it needs no exception for the relay.
COPILOT_REQUEST_HEADER = ("X-Hoard-Request", "1")
_LAUNCHER_TAG = b'<script type="module" src="/api/copilot/launcher.js"></script>'


def inject_launcher(html):
    """``html`` (bytes) with the launcher script before ``</body>`` (or at the end); unchanged when already there."""
    if b"/api/copilot/launcher.js" in html:
        return html
    lower = html.lower()
    at = lower.rfind(b"</body>")
    if at < 0:
        return html + _LAUNCHER_TAG
    return html[:at] + _LAUNCHER_TAG + html[at:]


class CopilotInjectMiddleware:
    """Pure ASGI: add the launcher script to every HTML page the app serves (its SPA shell, server-rendered pages).

    Only GET/HEAD answers with ``Content-Type: text/html`` outside ``/api/`` are touched; the body is buffered (pages are
    small), ``Content-Length`` is fixed. Install it inside compression middleware
    so it receives HTML before encoding."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") not in ("GET", "HEAD") or str(scope.get("path", "")).startswith("/api/"):
            await self.app(scope, receive, send)
            return
        state = {"start": None, "html": False, "chunks": []}

        async def wrapped(message):
            if message["type"] == "http.response.start":
                headers = {k.lower(): v for k, v in message.get("headers", [])}
                kind = headers.get(b"content-type", b"").lower()
                state["html"] = kind.startswith(b"text/html") and not headers.get(b"content-encoding")
                if not state["html"]:
                    await send(message)
                    return
                state["start"] = message
                return
            if message["type"] == "http.response.body" and state["html"]:
                state["chunks"].append(message.get("body", b""))
                if message.get("more_body"):
                    return
                body = inject_launcher(b"".join(state["chunks"]))
                start = state["start"]
                headers = [(k, v) for k, v in start.get("headers", []) if k.lower() not in (b"content-length", b"etag")]
                headers.append((b"content-length", str(len(body)).encode()))
                await send({**start, "headers": headers})
                await send({"type": "http.response.body", "body": body if scope.get("method") == "GET" else b""})
                return
            await send(message)

        await self.app(scope, receive, wrapped)


def install_copilot(app, app_id, data_dir, *, app_name=None, faustus_urls=None, token=None, inject=True, config_path=None,
                    launcher_js=None, **relay_options):
    """Give a FastAPI Hoard the Faustus copilot: the relay (``/api/copilot/info``, ``panel.js``, ``proxy``), the launcher
    (``/api/copilot/launcher.js``) and, with ``inject``, the launcher added to every HTML page the app serves. Apps that
    already mount their own panel component pass ``inject=False``. Routes go before any SPA catch-all.

    The panel's conversation, model and tools live in Faustus; the app keeps no loop and no history. Faustus is found
    through ``faustus_urls`` (or ``HOARD_FAUSTUS_URL`` / the link config) and the token stays on the server.

    ``relay_options`` go to ``make_copilot_router`` (``stream_hook``, ``probe_head_start``, ``header_timeout``,
    ``panel_timeout``): an app tunes or observes its relay there instead of editing this package. ``launcher_js``
    replaces the shared launcher script with the app's own (kept in the app, outside this package); the page bridge
    is still appended to it."""
    import os
    from starlette.responses import Response
    from .config import LinkConfig
    from .copilot_launcher import LAUNCHER_JS
    from .app_bridge import BRIDGE_JS

    if faustus_urls is None or token is None:
        link = LinkConfig.load(path=config_path, app=app_id)
        env_url = os.environ.get(app_id.upper().replace("-", "_") + "_FAUSTUS_URL") or os.environ.get("HOARD_FAUSTUS_URL")
        if faustus_urls is None:
            faustus_urls = [env_url] if env_url else list(link.faustus_urls)
        if token is None:
            token = link.faustus_token
    router = make_copilot_router(app_id, data_dir, faustus_urls=faustus_urls, token=token, app_name=app_name,
                                 **relay_options)

    async def launcher():
        return Response((LAUNCHER_JS if launcher_js is None else launcher_js) + "\n" + BRIDGE_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})

    router.add_api_route("/launcher.js", launcher, methods=["GET"], include_in_schema=False)
    before = len(getattr(app.router, "routes", []))
    app.include_router(router)
    routes = getattr(app.router, "routes", None)
    if isinstance(routes, list) and len(routes) > before:
        ours = routes[before:]
        del routes[before:]
        routes[0:0] = ours
    app.state.hoard_copilot = app_id
    if inject:
        app.add_middleware(CopilotInjectMiddleware)
        # ASGI responses travel from the innermost middleware outward. Inject
        # before a previously registered compressor sees and encodes the HTML.
        app.user_middleware.append(app.user_middleware.pop(0))
    return {"app_id": app_id, "launcher": LAUNCHER_PATH, "inject": bool(inject)}
