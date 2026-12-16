"""Numbered versions of a project: what every export was made from.

The undo history is a working trail (it drops redo branches and old steps). A version is kept: it stores the whole
document, it gets the next number the first time a document is exported or a production changes, and every export names
the version it shows. Two identical documents are the same version, so going back to an older one does not add a number.
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import TYPE_CHECKING, Any, Optional

from . import projects as project_store
from .errors import Conflict, NotFound
from .timeline import Project, load
from .util import clip, dumps

if TYPE_CHECKING:
    from .services import Services


def revision_of(p: Project) -> str:
    """The fingerprint of a document: the same timeline always answers the same revision."""
    return hashlib.sha256(json.dumps(p.dump(), sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:24]


def production_uri(project_id: str) -> str:
    return f"hoard://prospero/production/{project_id}"


def ref(project_id: str, row: Any) -> dict[str, str]:
    return {"uri": production_uri(project_id), "locator": f"version:{row['version']}", "revision": row["revision"]}


def view(project_id: str, row: Any) -> dict[str, Any]:
    return {"version": row["version"], "revision": row["revision"], "label": row["label"], "actor": row["actor"],
            "duration_ms": row["duration_ms"], "created_ts": row["created_ts"], "ref": ref(project_id, row)}


def record(svc: "Services", project_id: str, p: Project, label: str, actor: str = "ui", *, conn: Any = None) -> dict[str, Any]:
    """The version that holds this document: the existing one, or a new one with the next number."""
    revision = revision_of(p)
    if conn is None:
        with svc.db.transaction() as own:
            return record(svc, project_id, p, label, actor, conn=own)
    row = conn.execute("SELECT * FROM project_versions WHERE project_id = ? AND revision = ?", (project_id, revision)).fetchone()
    if row is None:
        last = conn.execute("SELECT MAX(version) AS v FROM project_versions WHERE project_id = ?", (project_id,)).fetchone()["v"] or 0
        conn.execute("INSERT INTO project_versions(project_id, version, revision, label, actor, doc, duration_ms, created_ts) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                     (project_id, last + 1, revision, clip(label, 200), actor, dumps(p.dump()), p.duration, time.time()))
        row = conn.execute("SELECT * FROM project_versions WHERE project_id = ? AND version = ?", (project_id, last + 1)).fetchone()
    return view(project_id, row)


def _row(svc: "Services", project_id: str, version: int):
    row = svc.db.one("SELECT * FROM project_versions WHERE project_id = ? AND version = ?", (project_id, int(version)))
    if row is None:
        raise NotFound(f"Project {project_id} has no version {version}.")
    return row


def get(svc: "Services", project_id: str, version: int) -> dict[str, Any]:
    return view(project_id, _row(svc, project_id, version))


def doc(svc: "Services", project_id: str, version: int) -> Project:
    return load(json.loads(_row(svc, project_id, version)["doc"]))


def current(svc: "Services", project_id: str) -> Optional[dict[str, Any]]:
    """The version the open timeline shows, or None when it has changes no version holds yet."""
    row = svc.db.one("SELECT * FROM project_versions WHERE project_id = ? AND revision = ?",
                     (project_id, revision_of(project_store.doc(svc, project_id))))
    return view(project_id, row) if row else None


def pin(svc: "Services", project_id: str, version: Optional[int] = None, *, label: str = "Exportación", actor: str = "ui") -> dict[str, Any]:
    """The version an export is made from: the one asked for, or the timeline as it is now."""
    if version:
        return get(svc, project_id, version)
    return record(svc, project_id, project_store.doc(svc, project_id), label, actor)


def listing(svc: "Services", project_id: str) -> dict[str, Any]:
    """Every version, newest first, with the exports made from it."""
    project_store._row(svc, project_id)
    from .render import runner

    made: dict[int, list[dict[str, Any]]] = {}
    unknown = []
    for r in runner.renders_list(svc, project_id, 500):
        entry = {k: r[k] for k in ("id", "preset", "mode", "path", "bytes", "duration_ms", "width", "height", "exists", "created_ts", "url", "variant", "sha256", "ref")}
        entry["ok"] = r["qc"].get("ok")
        (made.setdefault(r["version"], []) if r["version"] else unknown).append(entry)
    now = current(svc, project_id)
    rows = svc.db.query("SELECT * FROM project_versions WHERE project_id = ? ORDER BY version DESC", (project_id,))
    return {"project": project_id, "current": now["version"] if now else None, "changed": now is None,
            "versions": [{**view(project_id, r), "renders": made.get(r["version"], [])} for r in rows], "older_renders": unknown}


def restore(svc: "Services", project_id: str, version: int, *, actor: str = "ui", expected_revision: Optional[int] = None) -> dict[str, Any]:
    """Open an older version as the current timeline. One undo step; no version is lost."""
    row = _row(svc, project_id, version)
    rev = project_store.save(svc, project_id, load(json.loads(row["doc"])), f"Volver a la versión {version}", actor, expected_revision)
    return {"project": project_id, "rev": rev, **view(project_id, row)}


def compare(svc: "Services", project_id: str, left: int, right: Optional[int] = None) -> dict[str, Any]:
    """What changed from one version to another (or to the open timeline): clips by id, with picture, text and times."""
    a = doc(svc, project_id, left)
    b = doc(svc, project_id, right) if right else project_store.doc(svc, project_id)
    look = project_store.media_lookup(svc)

    def name(mid: Optional[str]) -> Optional[str]:
        info = look(mid) if mid else None
        return info["name"] if info else mid

    before = {c.id: (t, c) for t, c in a.all_clips()}
    after = {c.id: (t, c) for t, c in b.all_clips()}
    changes = []
    for cid in [*before, *(x for x in after if x not in before)]:
        old, new = before.get(cid), after.get(cid)
        track, c = new or old
        item: dict[str, Any] = {"clip": cid, "track": track.name or track.kind, "start_ms": c.start, "label": c.label or clip(c.text, 60)}
        if old is None or new is None:
            changes.append({**item, "change": "added" if old is None else "removed"})
            continue
        was, now = old[1], new[1]
        fields: dict[str, Any] = {}
        if was.media != now.media:
            fields["media"] = {"from": name(was.media), "to": name(now.media), "from_id": was.media, "to_id": now.media}
        if was.text != now.text:
            fields["text"] = {"from": was.text, "to": now.text}
        if (was.start, was.duration) != (now.start, now.duration):
            fields["time"] = {"from": [was.start, was.end], "to": [now.start, now.end]}
        rest = {k: v for k, v in now.model_dump().items() if k not in ("media", "text", "start", "src_in", "src_out", "length", "label")}
        if rest != {k: v for k, v in was.model_dump().items() if k in rest}:
            fields["look"] = True
        if fields:
            changes.append({**item, "change": "edited", **fields})
    same = sum(1 for cid in before if cid in after) - sum(1 for c in changes if c["change"] == "edited")
    return {"project": project_id, "from": left, "to": right, "changes": changes, "unchanged": same,
            "duration_ms": {"from": a.duration, "to": b.duration}, "canvas_changed": a.canvas != b.canvas}


def check_open(svc: "Services", project_id: str, revision: str) -> None:
    """Refuse a change that was prepared from a revision the timeline no longer shows."""
    if revision_of(project_store.doc(svc, project_id)) != revision:
        raise Conflict("The montage has changed since that revision.", code="revision_unavailable")
