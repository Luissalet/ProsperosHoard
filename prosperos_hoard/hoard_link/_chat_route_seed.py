"""A short-lived, previously verified default chat route for Hub restarts."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

from ._faustus import is_local_item
from .types import Resolution

_MAX_AGE_S = 120
_log = logging.getLogger(__name__)


class StartupRoute:
    def __init__(self, path: Path, scope: str, origin: str):
        self.path = path
        self.scope = scope
        self.origin = origin

    @staticmethod
    def _safe_endpoint(url: str) -> bool:
        try:
            parts = urlsplit(url)
            return (parts.scheme in ("http", "https") and parts.hostname and parts.port != 0 and parts.username is None
                    and not parts.query and not parts.fragment
                    and is_local_item({"url": url}))
        except ValueError:
            return False

    def read(self) -> tuple[float, Resolution] | None:
        try:
            with self.path.open(encoding="utf-8") as file:
                content = file.read(4097)
            if len(content) > 4096:
                return None
            saved = json.loads(content)
        except (OSError, ValueError):
            return None
        if not isinstance(saved, dict) or saved.get("scope") != self.scope:
            return None
        created = saved.get("verified_at")
        now = time.time()
        if type(created) not in (float, int) or not now - _MAX_AGE_S < created <= now:
            return None
        provider, url, model = (saved.get(key) for key in ("provider", "url", "model"))
        if any(not isinstance(value, str) or not value for value in (provider, url, model)):
            return None
        if not self._safe_endpoint(url):
            return None
        return time.monotonic() + _MAX_AGE_S - (now - created), Resolution(
            "llm", provider, url, model, "openai", "resolved", "Recently verified Faustus route",
            {"source": "faustus_registry", "resident": True},
        )

    def write(self, route: Resolution | None) -> None:
        if (route is None or route.api != "openai" or not route.url or not route.model
                or not route.provider or route.details.get("resident") is not True
                or route.details.get("verified_registry_origin") != self.origin
                or not self._safe_endpoint(route.url)):
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                _log.warning("Could not discard the saved Link Chat route")
            return

        temporary = self.path.with_suffix(".tmp")
        try:
            temporary.write_text(json.dumps({
                "scope": self.scope,
                "verified_at": time.time(),
                "provider": route.provider,
                "url": route.url,
                "model": route.model,
            }), encoding="utf-8")
            os.replace(temporary, self.path)
        except OSError:
            _log.warning("Could not save the verified Link Chat route")
