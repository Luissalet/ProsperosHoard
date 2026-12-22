"""Where the person left a thing, said from an app's own code (``docs/commons/coming-back.md``).

A page of the family says it by itself (``ui/place.js``). This is for an app without a page, or that knows something the page
does not::

    from .hoard_link import fam_place
    fam_place.left("hoard://vulcan/model/12", title="Carcasa", did={"es": "Le hiciste dos agujeros", "en": "You made two holes in it"},
                   left=["Falta la tapa"], view={"camera": [1, 2, 3]})
    fam_place.where("hoard://vulcan/model/12")      # what the Hub knows: last, left, since, beside, chat, matter

:func:`left` returns at once and never raises; without a Hub nothing is kept. Standard library only. The Node twin is
``js/hoard-commons/fam-place.js``.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Mapping, Optional, Sequence, Union
from urllib.parse import quote

from . import family as _family
from ._hubclient import fetch as _fetch

PLACES = "/api/places"


def left(uri: str, *, title: str = "", did: Union[str, Mapping[str, Any], None] = None, left: Sequence[str] = (), view: Any = None, line: str = "",
         start: Optional[float] = None, end: Optional[float] = None, spent_s: float = 0.0, wait: bool = False) -> bool:
    """The person left ``uri`` (or stopped a moment). ``did``: a sentence (a text or ``{es, en}``) or ``{words, quote,
    where}``; ``left``: what is still to do; ``view``: whatever the app needs to go back there. Times are epoch seconds.
    True when it was sent (with ``wait``, when the Hub took it)."""
    try:
        now = time.time()
        said = did if isinstance(did, Mapping) and not {"es", "en"} & set(did) else {"text": did} if did else None
        body = {"uri": str(uri), "title": str(title)[:200], "end": end or now, "start": start or end or now, "spent_s": float(spent_s), "left": [str(x)[:160] for x in left][:8], "line": str(line)[:120],
                **({"did": dict(said)} if said else {}), **({"view": view} if view is not None else {})}

        def send() -> bool:
            try:
                status, answer = _fetch(_family._hub() + PLACES, body, method="POST", timeout=4.0, headers=_family._headers())
                return status == 200 and isinstance(answer, dict) and answer.get("ok") is True
            except Exception:  # noqa: BLE001 - the app goes on
                return False

        if wait:
            return send()
        threading.Thread(target=send, name="fam-place", daemon=True).start()
        return True
    except Exception:  # noqa: BLE001 - the contract: never raise
        return False


def where(uri: str, *, timeout_s: float = 2.0) -> dict[str, Any]:
    """Where ``uri`` was left, or ``{"ok": False, "reason"}``. Never raises."""
    try:
        status, answer = _fetch(f"{_family._hub()}{PLACES}?uri={quote(str(uri), safe='')}", timeout=timeout_s, headers=_family._headers())
        return answer if status == 200 and isinstance(answer, dict) else {"ok": False, "reason": "hub_unavailable" if status is None else "refused"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": "error", "error": str(exc)[:200]}


__all__ = ["left", "where", "PLACES"]
