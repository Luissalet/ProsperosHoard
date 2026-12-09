"""Faustus copilot transport for BaseHTTPRequestHandler hosts (no framework)."""
from __future__ import annotations

import base64
import json
import os
from threading import Lock
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import NamedTuple
from urllib.parse import parse_qs, urlsplit

from . import where
from .config import LinkConfig
from .copilot import allowed_route, family_links, inject_launcher, multipart_context, recheck_value


class _Publication(NamedTuple):
    url: str
    until: float
    destination: str = "remote"


def relay_destination(base, hub=None):
    """How the panel names the Faustus at ``base``: ``pc`` (loopback), ``spark:N`` / ``spark`` (a Spark, from the Hub's
    placement or the host name), else ``remote``; the same names as the FastAPI and Node relays."""
    from .copilot import endpoint_destination

    named = endpoint_destination(base)
    if named not in ("pc", "unknown"):
        try:
            named = where.faustus_destination(base, where.current(hub))
        except Exception:  # noqa: BLE001 - a placement the Hub cannot give leaves the plain name
            pass
    return named


SETTINGS_ROUTE = "/api/copilot/settings"


def recheck_requested(query: str) -> bool:
    """True when the query string asks for a recheck, by the shared rule in ``copilot.recheck_value``."""
    values = parse_qs(query, keep_blank_values=True).get("recheck", [""])
    return recheck_value(values[-1])


class CopilotRelay:
    """Call ``handle(self)`` before an HTTP handler's ordinary routes.

    Returns False for other paths. Chats, drafts, model calls and tools remain
    in Faustus; only the data-space identifier is stored by this transport.
    """

    def __init__(self, app_id, data_dir, *, app_name=None, faustus_urls=None,
                 token=None, config_path=None, env=None, timeout=900,
                 candidates=None, local_probe_timeout=3):
        env = os.environ if env is None else env
        config = LinkConfig.load(path=config_path, env=env, app=app_id)
        app_url = env.get(app_id.upper().replace("-", "_") + "_FAUSTUS_URL", "").strip()
        self.urls = tuple(str(url).strip().rstrip("/") for url in (
            faustus_urls if faustus_urls is not None else
            [app_url] if app_url else config.faustus_urls))
        self.app_id = app_id
        self.app_name = app_name or app_id
        self.token = config.faustus_token if token is None else token
        self.timeout = timeout
        self._selected = None
        self._selection_lock = Lock()
        self._probe_generation = 0
        self._completed_probe = 0
        self._hub_url = config.hub_url
        self._candidates = candidates
        self._local_probe_timeout = local_probe_timeout
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        space_file = Path(data_dir) / "copilot-space-id"
        space_file.parent.mkdir(parents=True, exist_ok=True)
        try:
            with space_file.open("x", encoding="utf-8") as file:
                file.write(str(uuid.uuid4()))
        except FileExistsError:
            pass
        self.space_id = space_file.read_text(encoding="utf-8").strip()

    @property
    def origin(self):
        return {"app_id": self.app_id, "data_space_id": self.space_id}

    def _auth(self):
        return {"Authorization": "Bearer " + self.token} if self.token else {}

    def _publication(self):
        with self._selection_lock:
            return self._selected

    def _clear_if_current(self, observed):
        with self._selection_lock:
            if self._selected is observed:
                self._selected = None

    def _locate(self, *, recheck=False):
        with self._selection_lock:
            observed = self._selected
            if not recheck and observed and time.monotonic() < observed.until:
                return observed
            self._probe_generation += 1
            generation = self._probe_generation
        published = None
        # The configured addresses precede any address published by the Hub's placement.
        candidates = self._candidates() if self._candidates is not None else where.faustus_urls(self.urls, hub=self._hub_url)
        for base in candidates:
            try:
                request = urllib.request.Request(base + "/api/hoard-copilot/capabilities", headers=self._auth())
                timeout = self._local_probe_timeout if base.startswith("http://127.") else 8
                with self._opener.open(request, timeout=timeout) as response:
                    if response.status == 200 and json.load(response).get("contract_version"):
                        published = _Publication(base, time.monotonic() + 20, relay_destination(base, self._hub_url))
                        break
            except urllib.error.HTTPError as error:
                error.close()
            except (OSError, ValueError, AttributeError):
                continue
        with self._selection_lock:
            # An out-of-order result cannot replace a later completed check.
            if generation > self._completed_probe:
                self._completed_probe = generation
                self._selected = published
            if published and self._selected:
                return self._selected
        raise ConnectionError("Faustus copilot is unavailable on the configured endpoints")

    def info(self, *, recheck=False):
        """Read the last publication or explicitly refresh it before responding."""
        published = self._locate(recheck=True) if recheck else self._publication()
        base = published.url if published else None
        destination = published.destination if published else "unknown"
        return {**self.origin, "app_name": self.app_name, "panel_url": "/api/copilot/panel.js",
                "server": "/", "tool_server_id": self.app_id,
                "settings_url": base + "/studio/settings" if base else None, "destination": destination,
                **family_links()}

    @staticmethod
    def inject_html(html):
        """Inject the shared launcher into uncompressed HTML bytes, idempotently."""
        return inject_launcher(html)

    @staticmethod
    def _reply(handler, status, body, content_type="application/json", headers=None):
        handler.send_response(status)
        handler.send_header("Content-Type", content_type)
        handler.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            handler.send_header(name, value)
        handler.end_headers()
        if handler.command != "HEAD":
            handler.wfile.write(body)

    def _relay(self, handler, target, *, method="GET", body=None,
               content_type="application/json", headers=None):
        published = self._locate()
        request = urllib.request.Request(published.url + target, data=body, method=method,
            headers={**self._auth(), **(headers or {}), "Content-Type": content_type})
        try:
            upstream = self._opener.open(request, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            upstream = error  # Preserve Faustus's status and body, including 4xx/5xx.
        except OSError as error:
            self._clear_if_current(published)
            where.forget()
            raise ConnectionError("Faustus copilot connection failed") from error
        with upstream:
            handler.send_response(upstream.status)
            for name in ("Content-Type", "X-Odysseus-Run-Id", "X-Faustus-Idempotent-Replay", "X-Faustus-Api-Version"):
                value = upstream.headers.get(name)
                if value:
                    handler.send_header(name, value)
            handler.send_header("Cache-Control", "no-cache")
            handler.send_header("Connection", "close")
            if "text/event-stream" in upstream.headers.get("Content-Type", ""):
                handler.send_header("X-Accel-Buffering", "no")
            handler.end_headers()
            handler.close_connection = True
            if handler.command == "HEAD":
                return
            try:
                while chunk := upstream.read1(65536):
                    handler.wfile.write(chunk)
                    handler.wfile.flush()
            except (OSError, ValueError):
                # The headers already travelled. Close the stream; never retry a turn.
                handler.close_connection = True

    def _proxy(self, handler):
        length = int(handler.headers.get("Content-Length", "0"))
        if length < 0:
            raise ValueError("Invalid request length")
        envelope = json.loads(handler.rfile.read(length))
        target = envelope.get("path", "")
        route = urlsplit(target)
        if not allowed_route(target) or route.fragment:
            raise ValueError("Unknown copilot operation")
        body = None
        content_type = envelope.get("content_type", "application/json")
        if "raw_body" in envelope:
            body = multipart_context(base64.b64decode(envelope["raw_body"], validate=True), content_type, self.origin)
        elif "body" in envelope:
            payload = envelope["body"]
            if isinstance(payload, dict):
                for field in ("context", "hoard_context"):
                    if isinstance(payload.get(field), dict):
                        existing = payload[field].get("origin")
                        payload[field]["origin"] = {**(existing if isinstance(existing, dict) else {}), **self.origin}
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            content_type = "application/json"
        headers = {name: value for name, value in (envelope.get("headers") or {}).items()
                   if name.lower() in ("x-faustus-client-version", "x-odysseus-run-id") and isinstance(value, str)}
        self._relay(handler, target, method=str(envelope.get("method", "GET")).upper(),
                    body=body, content_type=content_type, headers=headers)

    def handle(self, handler):
        """Serve GET/HEAD info, panel, launcher and settings, and POST proxy; otherwise False."""
        url = urlsplit(handler.path)
        route = url.path
        if route not in ("/api/copilot/info", "/api/copilot/panel.js", "/api/copilot/launcher.js",
                         SETTINGS_ROUTE, "/api/copilot/proxy"):
            return False
        expected = ("POST",) if route.endswith("/proxy") else ("GET", "HEAD")
        if handler.command not in expected:
            self._reply(handler, 405, b'{"error":"Method not allowed"}', headers={"Allow": ", ".join(expected)})
            return True
        try:
            if route.endswith("/info"):
                info = self.info(recheck=recheck_requested(url.query))
                self._reply(handler, 200, json.dumps(info, ensure_ascii=False).encode("utf-8"))
            elif route.endswith("/launcher.js"):
                from .copilot_launcher import LAUNCHER_JS
                from .app_bridge import BRIDGE_JS
                self._reply(handler, 200, (LAUNCHER_JS + "\n" + BRIDGE_JS).encode("utf-8"), "application/javascript", {"Cache-Control": "no-cache"})
            elif route == SETTINGS_ROUTE:
                self._reply(handler, 302, b"", headers={
                    "Location": self._locate().url + "/studio/settings",
                    "Cache-Control": "no-store",
                })
            elif route.endswith("/panel.js"):
                self._relay(handler, "/api/hoard-copilot/panel.js", method=handler.command)
            else:
                self._proxy(handler)
        except ConnectionError as error:
            self._reply(handler, 503, json.dumps({"error": str(error), "code": "copilot_unavailable"}).encode())
        except (ValueError, TypeError, AttributeError):
            self._reply(handler, 400, b'{"error":"Invalid copilot transport request","code":"bad_request"}')
        return True
