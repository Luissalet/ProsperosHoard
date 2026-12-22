"""Smaller answers for a phone (``docs/commons/speed.md``).

``install_spa`` puts :class:`Shrink` around every app on its own. It compresses text (pages, scripts, styles, JSON) when
the request comes from another machine: on this one the copy in memory is faster than any compression. Streams
(``text/event-stream``, NDJSON), ranges, images and what already comes compressed pass untouched. ``HOARD_SHRINK=0``
turns it off. The standard library only.
"""

from __future__ import annotations

import os
import re
import zlib
from typing import Any

#: What is worth it: text. Woff2, images, audio and archives are compressed already.
TEXT = re.compile(rb"^(text/(?!event-stream)|application/(json|javascript|xml|manifest\+json|wasm|x-javascript)|image/svg)|\+(json|xml)\b", re.I)
SMALL = 1200
#: Written in the request by the outermost app: a page of another app inside it is often completed on its way, so it comes plain.
DONE = "hoard.shrink"
_HERE = re.compile(rb"^(127\.|localhost|\[?::1)")


def from_outside(headers: dict[bytes, bytes], client: Any) -> bool:
    """A request of another machine: straight, or through the proxy that publishes the app to the phone."""
    if any(name in headers for name in (b"x-forwarded-for", b"tailscale-user-login", b"forwarded")):
        return True
    host = str((client or ("127.0.0.1",))[0]).encode("latin-1", "replace")
    return not _HERE.match(host.removeprefix(b"::ffff:"))


class Shrink:
    """Pure ASGI: gzip for the text a phone asks for, piece by piece, without holding the answer in memory."""

    def __init__(self, app: Any):
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or scope.get(DONE) or "router" in scope:      # inside another app: that one compresses
            await self.app(scope, receive, send)
            return
        scope[DONE] = True
        asked = {k.lower(): v for k, v in scope.get("headers", [])}
        if b"gzip" not in asked.get(b"accept-encoding", b"") or b"range" in asked or not from_outside(asked, scope.get("client")):
            await self.app(scope, receive, send)
            return
        start: Any = None
        press: Any = None

        async def wrapped(message: Any) -> None:
            nonlocal start, press
            if message["type"] == "http.response.start":
                got = {k.lower(): v for k, v in message.get("headers", [])}
                long_enough = int(got.get(b"content-length", b"999999") or 0) >= SMALL
                if message["status"] == 200 and TEXT.search(got.get(b"content-type", b"")) and b"content-encoding" not in got and long_enough:
                    start = message
                    return
            elif message["type"] == "http.response.body" and start is not None:
                more, piece = bool(message.get("more_body")), message.get("body", b"")
                if press is None:
                    press = zlib.compressobj(6, zlib.DEFLATED, 31)
                    headers = [(k, v) for k, v in start.get("headers", []) if k.lower() not in (b"content-length", b"accept-ranges")]
                    out = press.compress(piece) + (b"" if more else press.flush())
                    if not more:
                        headers.append((b"content-length", str(len(out)).encode()))
                    await send({**start, "headers": [*headers, (b"content-encoding", b"gzip"), (b"vary", b"Accept-Encoding")]})
                else:
                    out = press.compress(piece) + (b"" if more else press.flush())
                if out or not more:
                    await send({"type": "http.response.body", "body": b"" if scope.get("method") == "HEAD" else out, "more_body": more})
                return
            await send(message)

        await self.app(scope, receive, wrapped)


def install(app: Any) -> bool:
    """Put :class:`Shrink` around ``app`` (Starlette or FastAPI), once and outside everything else."""
    if os.environ.get("HOARD_SHRINK", "1").strip().lower() in ("0", "false", "no", "off") or getattr(app.state, "hoard_shrink", False):
        return False
    if any("gzip" in str(getattr(row, "cls", "")).lower() for row in getattr(app, "user_middleware", [])):
        return False
    app.add_middleware(Shrink)
    app.state.hoard_shrink = True
    return True


__all__ = ["DONE", "Shrink", "install", "from_outside"]
