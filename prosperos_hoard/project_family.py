"""Use family items as creative references for a project."""

from hashlib import sha256
import json
from urllib.parse import quote

from . import engine
from .family_items import SCOPE
from .hoard_link import fam_know, fam_open
from .store import NotFound, Store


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


def publish(store: Store, project_id: str) -> dict:
    project = store.get_project(project_id)
    if project.get("deleted_at"):
        raise NotFound("project", project_id)
    uri = f"hoard://prospero/project/{quote(project_id, safe='')}"
    item = {
        "uri": uri,
        "kind": "project",
        "title": project["name"],
        "text": project["name"],
        "scope": SCOPE,
        "source": {"uri": uri},
        "meta": {"counts": project["counts"]},
        "by_app": "prospero",
    }
    digest = sha256(json.dumps(item, sort_keys=True).encode("utf-8")).hexdigest()
    answer = fam_know.remember(item, idempotency_key=f"project:{project_id}:{digest}", timeout_s=5)
    return {"ok": bool(answer.get("ok")), "uri": uri, "queued": bool(answer.get("queued")),
            "reason": answer.get("kind")}
