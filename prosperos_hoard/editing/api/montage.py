"""/api/projects/<id>/shots, /versions, /narrate, /send: the montage panel. The tools of the same name run the same code."""

from __future__ import annotations

from typing import Any, Literal, Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel

from .. import board_montage, versions
from .. import projects as store
from ..errors import LumiereError, NotFound
from .deps import services

router = APIRouter(prefix="/api")


class ShotBody(BaseModel):
    shot: str
    media: str = ""
    path: str = ""
    caption: Optional[str] = None
    base_rev: Optional[int] = None


class VersionBody(BaseModel):
    label: str = ""


class NarrateBody(BaseModel):
    voice: str = ""
    lang: str = ""
    shots: list[str] = []
    fit: bool = True


class SendBody(BaseModel):
    target: Literal["mercator", "daguerre"]
    render: str = ""
    channel: str = ""
    caption: str = ""
    title: str = ""
    project: Optional[dict[str, Any]] = None


@router.get("/projects/{project_id}/montage")
def montage(request: Request, project_id: str):
    return board_montage.view(services(request), project_id)


@router.post("/projects/{project_id}/montage/shot")
def replace(request: Request, project_id: str, body: ShotBody):
    svc = services(request)
    result = board_montage.replace_shot(svc, project_id, body.shot, media=body.media, path=body.path, caption=body.caption, expected_revision=body.base_rev)
    return {**result, "view": store.view(svc, project_id)}


@router.post("/projects/{project_id}/montage/narrate")
def narrate(request: Request, project_id: str, body: NarrateBody):
    return board_montage.narrate(services(request), project_id, voice=body.voice, lang=body.lang, shots=body.shots or None, fit=body.fit)


@router.post("/projects/{project_id}/montage/send")
def send(request: Request, project_id: str, body: SendBody):
    return board_montage.send(services(request), project_id, body.target, render=body.render, channel=body.channel, caption=body.caption, title=body.title,
                              project=body.project)


@router.post("/projects/{project_id}/montage/sends/{request_id}")
def refresh(request: Request, project_id: str, request_id: str):
    return board_montage.refresh_send(services(request), project_id, request_id)


@router.get("/atlas-projects")
def atlas_projects(request: Request):
    try:
        return {"projects": board_montage.atlas_projects(services(request))}
    except board_montage.DeliveryError as error:
        raise LumiereError("Atlas does not answer: start it from the Hub and try again.", code=error.code) from error


@router.get("/voices")
def voices(request: Request):
    """The voices of the family's voice app; none when it is off."""
    answer = services(request).family_call("boltagon", "voice_profile_list", {}, timeout=6)
    result = answer.get("result") if answer.get("ok") else None
    found = (result or {}).get("profiles") or (result or {}).get("items") or []
    return {"available": bool(answer.get("ok")), "voices": [{"id": str(v.get("id") or v.get("name")), "name": str(v.get("name") or v.get("id"))} for v in found if isinstance(v, dict)]}


@router.get("/projects/{project_id}/versions")
def listing(request: Request, project_id: str):
    return versions.listing(services(request), project_id)


@router.post("/projects/{project_id}/versions")
def save(request: Request, project_id: str, body: VersionBody):
    return versions.pin(services(request), project_id, label=body.label.strip() or "Versión guardada")


@router.post("/projects/{project_id}/versions/{version}")
def open_version(request: Request, project_id: str, version: int):
    svc = services(request)
    versions.restore(svc, project_id, version)
    return store.view(svc, project_id)


@router.get("/projects/{project_id}/versions/{version}/compare")
def compare(request: Request, project_id: str, version: int, other: Optional[int] = None):
    return versions.compare(services(request), project_id, version, other)


@router.get("/renders/{render_id}")
def render_info(request: Request, render_id: str):
    """An export with the version it shows, for its own page."""
    svc = services(request)
    row = svc.db.one("SELECT * FROM renders WHERE id = ?", (render_id,))
    if row is None:
        raise NotFound("No such export.")
    version = svc.db.one("SELECT * FROM project_versions WHERE project_id = ? AND version = ?", (row["project_id"], row["version"] or 0))
    current = versions.current(svc, row["project_id"]) if version else None
    last = svc.db.one("SELECT MAX(version) AS v FROM project_versions WHERE project_id = ?", (row["project_id"],))
    return {"id": render_id, "project": row["project_id"] if version or svc.db.one("SELECT 1 FROM projects WHERE id = ?", (row["project_id"],)) else None,
            "preset": row["preset"], "duration_ms": row["duration_ms"], "created_ts": row["created_ts"], "sha256": row["sha256"],
            "version": versions.view(row["project_id"], version) if version else None, "is_open": bool(version and current and current["version"] == version["version"]),
            "latest": last["v"] if last else None}
