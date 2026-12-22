"""What the person keeps and discards, for whoever is about to propose changes.

The Hub learns it from the changes they decide (facet ``taste``). An app does not call this by hand: the shared proposals code
does it, so that the answer to ``proposal_open`` carries the few lines that apply to that place, and the answer to the first
changes says which of them go against it while they can still be redone.

    fam_taste.brief("hoard://writer/chapter/7", proposal="01K…")     # {"text": "…", "preferences": […]} or None
    fam_taste.look("hoard://writer/chapter/7", changes, proposal="01K…")   # [{"changes": [2, 5], "text": "…"}]
    fam_taste.tell("faustus", "piece-7", cases)                       # decisions taken outside fam_proposals

Never raises and never waits long: without a Hub there is simply nothing to say. Standard library only.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Iterable, Mapping, Optional

from . import family

log = logging.getLogger("hoard_link.taste")

ROUTE = "/api/taste"
QUIET_S = 60.0                # after a Hub that does not answer, nobody asks again for a while
_lock = threading.Lock()
_quiet_until = 0.0


def _ask(what: str, body: Mapping[str, Any], timeout: float) -> Optional[dict[str, Any]]:
    global _quiet_until
    if not family._state.get("app") or not family._state.get("enabled", True) or family._muted.get():
        return None                                              # an app that never joined the family, or a rehearsal
    with _lock:
        if time.monotonic() < _quiet_until:
            return None
    try:
        status, answer = family._post(f"{ROUTE}/{what}", dict(body), timeout)
    except Exception as exc:  # noqa: BLE001 - never into somebody's change
        status, answer = 0, {"error": f"{type(exc).__name__}: {exc}"}
    if status != 200 or not isinstance(answer, dict) or not answer.get("ok"):
        if not status or status in (401, 404, 502, 503):
            with _lock:
                _quiet_until = time.monotonic() + QUIET_S
        log.debug("preferences not read (%s): %s", status, answer)
        return None
    return answer


def brief(uri: str, *, proposal: str = "", lang: str = "es", timeout: float = 1.5) -> Optional[dict[str, Any]]:
    """The lines an agent should read before it changes ``uri``; None when there is nothing to say."""
    found = _ask("brief", {"uri": uri, "proposal": proposal, "lang": lang}, timeout)
    return {"text": found["text"], "preferences": found.get("preferences") or []} if found and found.get("text") else None


def look(uri: str, changes: Iterable[Mapping[str, Any]], *, proposal: str = "", lang: str = "es", timeout: float = 2.0) -> list[dict[str, Any]]:
    """Which of these changes go against what the person keeps, by number and with the reason."""
    fields = ("n", "uri", "op", "path", "before", "after", "anchor", "tool")
    sent = [{k: c[k] for k in fields if c.get(k) is not None} for c in changes]
    found = _ask("look", {"uri": uri, "proposal": proposal, "lang": lang, "changes": sent}, timeout) if sent else None
    return list(found.get("notes") or []) if found else []


def tell(app: str, group: str, cases: Iterable[Mapping[str, Any]], *, title: str = "", agent: str = "", timeout: float = 5.0) -> bool:
    """Decisions taken outside :mod:`fam_proposals` (``verdict``: kept, discarded, undone, corrected). Sending the same group
    again replaces it; with no cases it is forgotten."""
    return _ask("cases", {"app": app, "proposal": group, "title": title, "agent": agent, "cases": [dict(c) for c in cases]}, timeout) is not None


__all__ = ["brief", "look", "tell", "ROUTE"]
