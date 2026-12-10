"""Compare visible project search results with the central index in the background."""

import logging
import os
import threading
from urllib.parse import quote

from .family_items import SCOPE
from .hoard_link import fam_know

_log = logging.getLogger(__name__)
_slot = threading.BoundedSemaphore(1)
_TIMEOUT_S = 2.5


def compare_projects(items):
    if os.environ.get("PROSPERO_KNOWLEDGE_BACKEND") != "shadow":
        return
    uris = tuple("hoard://prospero/project/" + quote(row["id"], safe="")
                 for row in items[:50] if not row.get("private") and not row.get("archived"))
    if not uris or not _slot.acquire(blocking=False):
        return

    def compare():
        try:
            answer = fam_know.get(uris, scope=SCOPE, timeout_s=_TIMEOUT_S)
            if answer.get("ok"):
                matched = {row.get("uri") for row in answer["result"].get("items", [])}
                _log.info("Central memory project coverage: %d/%d", len(matched.intersection(uris)), len(uris))
            else:
                _log.info("Central memory project coverage unavailable")
        except Exception:
            _log.info("Central memory project coverage unavailable")
        finally:
            _slot.release()

    try:
        threading.Thread(target=compare, name="prospero-memory-shadow", daemon=True).start()
    except RuntimeError:
        _slot.release()
