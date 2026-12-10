"""Use family items as creative references for a project."""

from . import engine
from .family_items import SCOPE
from .hoard_link import fam_know, fam_open
from .store import Store


def search(query: str) -> dict:
    if not query.strip():
        return {"ok": True, "items": []}
    answer = fam_know.recall(query.strip(), scope=SCOPE, limit=8, granularity="document", timeout_s=5)
    if not answer.get("ok"):
        return {"ok": False, "items": [], "reason": answer.get("kind")}

    items = {}
    for hit in (answer.get("result") or {}).get("hits", []):
        parsed = fam_open.parse(hit.get("uri"))
        if parsed and parsed["id"] and hit.get("title"):
            items.setdefault(hit["uri"], {"uri": hit["uri"], "title": hit["title"], "app": parsed["app"]})
    return {"ok": True, "items": list(items.values())}


def create(store: Store, name: str, brief: str, source_uri: str) -> dict:
    source_uri = source_uri.strip()
    source = fam_open.parse(source_uri)
    if not source or not source["id"]:
        raise engine.EngineError("bad_uri", "Choose a family item with an address.")
    project_brief = "\n\n".join(filter(None, (brief.strip(), source_uri)))
    return store.create_project(name, project_brief)
