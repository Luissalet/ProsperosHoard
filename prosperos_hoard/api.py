"""FastAPI application: HTTP surface, browser-attack guard, `/api/agent/*`
(exactly what the MCP tools call, compact and id-first), `/api/backend`,
and the richer UI endpoints. See `docs/API.md` for every route.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import json
import logging
import mimetypes
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from pathlib import Path
from typing import Any, Callable, Literal, Optional, Union

import httpx
from fastapi import FastAPI, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from PIL import Image

from . import __version__
from . import mv_planner
from . import media_download, pixel_effects
from . import animatic as animatic_mod
from . import audio as audio_mod
from . import charkit
from . import charpack
from . import clip_edit as clip_edit_mod
from . import clip_upscale
from . import image_prompts
from . import interpolate as interpolate_mod
from . import character_keys, comfy_driver, engine, hub_piece, portrait, procutil, template_engines
from . import qr_video, regional_edit
from . import dubbing as dubbing_mod
from . import exporters, family_api, gpu_lease, graphic_shots, jobevents
from . import motion_graphics as mg
from . import productions as productions_mod
from . import cinema
from . import spaces as spaces_mod
from . import spatial
from . import qa as qa_mod
from . import recipes as recipes_mod
from . import shorts as shorts_mod
from . import stock as stock_mod
from . import templates as design_templates
from . import trainers as trainers_mod
from . import timeline as timeline_mod
from . import voice_engines as ve
from . import voice_lab
from . import voice_retake as retake_mod
from . import script_review, word_pages
from . import auk_retake
from . import voice_pipelines as vp
from . import voices as voices_mod
from . import style_profiles as style_profiles_mod
from . import style_cards
from . import shot_review as shot_review_mod, scene_shots
from . import edit_plans as edit_plans_mod
from . import manim_scene as manim_mod
from . import promo_web as promo_mod
from . import website_walkthrough as walkthrough_mod
from . import promo_brand as promo_brand_mod
from . import promo_compose as promo_compose_mod
from . import continuity as continuity_mod
from . import continuity_regen as regen_mod
from . import segment_repair as segment_repair_mod
from . import treatment as treatment_mod
from . import workflow_preflight as wf_preflight
from . import app_bundles, to_order
from .backend import Backend, ffmpeg_path
from .design import DesignError
from .hoard_link import family
from .hoard_link.guard import install_guard
from .mopple_shadow import compare_projects
from .hoard_link.waiting import MAX_WAIT_S
from .hoard_link.errors import BackendError, HoardLinkError, Unavailable
from .family_settings import FamilySettings
from .ids import new_id
from .jobs import ORCHESTRATOR_TYPES, VOICE_JOB_TYPES, JobQueue, WaitingForResources
from .store import AssetInUse, NotFound, ProjectBusy, Store, is_voice_asset
from .voice_lab import VoiceLabError
from .voice_provider import CALLER as VOICE_CALLER, VoiceProviderError, remote_arguments

logger = logging.getLogger("prosperos_hoard.api")

MAX_UPLOAD_MEDIA = engine.MAX_MEDIA_BYTES
MAX_UPLOAD_IMAGE = engine.MAX_IMAGE_BYTES
# request bodies: file uploads get the media cap, everything else (JSON) far less
MAX_JSON_BODY = 64 * 1024 * 1024
_MULTIPART_OVERHEAD = 16 * 1024 * 1024
_PACK_UPLOAD_PATH_RE = re.compile(r"^/api/(projects/[^/]+/character-packs|character-packs/inspect)/?$")
_UPLOAD_PATH_RE = re.compile(r"^/api/(projects/[^/]+/import-upload|workflows/import-file|workflows/import-app-file|voice/voices/upload|"
                             r"voice/transcribe/upload|voice/dictate)$")


class PackUploadTooLarge(engine.EngineError):
    """The character pack file exceeds its upload limit."""


class BodyLimitMiddleware:
    """Refuses a write whose Content-Length is over the cap before its body is
    read: a multipart body is spooled to the system temp folder before a route
    could check its size. Pure ASGI, so it never buffers the body itself."""

    def __init__(self, app, url_prefix: str = ""):
        self.app = app
        self.prefix = url_prefix.rstrip("/")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            path = scope.get("path", "")
            if self.prefix and path.startswith(self.prefix):
                path = path[len(self.prefix):]
            if _PACK_UPLOAD_PATH_RE.match(path):
                cap = charpack.MAX_PACK_BYTES + _MULTIPART_OVERHEAD
            elif _UPLOAD_PATH_RE.match(path):
                cap = MAX_UPLOAD_MEDIA + _MULTIPART_OVERHEAD
            else:
                cap = MAX_JSON_BODY
            length = dict(scope.get("headers") or []).get(b"content-length")
            if length is not None:
                try:
                    too_big = int(length) > cap
                except ValueError:
                    await JSONResponse({"error": "bad_request", "message": "invalid Content-Length"},
                                       status_code=400)(scope, receive, send)
                    return
                if too_big:
                    await JSONResponse({"error": "too_large", "message": f"request body exceeds {cap // (1024 * 1024)} MB"},
                                       status_code=413)(scope, receive, send)
                    return
        await self.app(scope, receive, send)


# ------------------------------------------------------------------ guard

# The request guard (Host, Origin and Fetch Metadata checks, HTTP and websockets) is `hoard_link.guard`, installed in create_app.


# ----------------------------------------------------------------- errors

def error_payload(exc: Exception) -> tuple[int, dict[str, str]]:
    if isinstance(exc, spaces_mod.SpaceError):
        return 400, {"error": exc.code, "message": exc.message}
    if isinstance(exc, mg.GraphicError):
        return 400, {"error": exc.code, "message": exc.message}
    if isinstance(exc, ValueError) and str(exc).startswith("stale:"):
        return 409, {"error": "stale", "message": str(exc)}
    if isinstance(exc, AssetInUse):
        return 409, {"error": "asset_in_use", "message": str(exc)}
    if isinstance(exc, ProjectBusy):
        return 409, {"error": "project_busy", "message": str(exc)}
    if isinstance(exc, NotFound):
        return 404, {"error": "not_found", "message": str(exc)}
    if isinstance(exc, VoiceProviderError):
        payload = {"error": exc.code, "message": str(exc)}
        if exc.job_id:
            payload["job_id"] = exc.job_id
        return (504 if exc.code == "voice_outcome_unknown" else 502), payload
    if isinstance(exc, engine.EngineError):
        status = 413 if isinstance(exc, PackUploadTooLarge) else 400
        return status, {"error": exc.code, "message": exc.message}
    if isinstance(exc, Unavailable):
        return 409, {"error": f"{exc.capability}_unavailable", "message": str(exc)}
    if isinstance(exc, BackendError):
        return 502, {"error": "backend_error", "message": str(exc)[:600]}
    if isinstance(exc, (comfy_driver.WorkflowError, comfy_driver.ValidationError)):
        return 400, {"error": "bad_workflow", "message": str(exc)}
    if isinstance(exc, timeline_mod.TimelineError):
        return 400, {"error": "bad_timeline", "message": str(exc)}
    if isinstance(exc, DesignError):
        return 400, {"error": "bad_design", "message": str(exc)}
    if isinstance(exc, voices_mod.VoiceError):
        return 400, {"error": exc.code, "message": str(exc)}
    if isinstance(exc, sqlite3.OperationalError) and "locked" in str(exc):
        return 503, {"error": "database_busy", "message": "the database is busy; retry in a moment"}
    if isinstance(exc, subprocess.TimeoutExpired):
        return 504, {"error": "subprocess_timeout",
                     "message": f"{Path(str(exc.cmd[0] if isinstance(exc.cmd, (list, tuple)) else exc.cmd)).name} timed out"}
    if isinstance(exc, (VoiceLabError, vp.AudiobookError, dubbing_mod.DubbingError, ve.EngineNotInstalled)):
        code = exc.code if hasattr(exc, "code") else "engine_not_installed"
        return 400, {"error": code, "message": str(exc)}
    if isinstance(exc, (charkit.KitError, charpack.PackError, trainers_mod.TrainingError)):
        return 400, {"error": exc.code, "message": exc.message}
    if isinstance(exc, style_profiles_mod.StyleProfileError):
        code_status = 404 if "not_found" in exc.code else 400
        return code_status, {"error": exc.code, "message": exc.message}
    if isinstance(exc, shot_review_mod.ShotReviewError):
        code_status = 404 if "not_found" in exc.code else 400
        return code_status, {"error": exc.code, "message": exc.message}
    if isinstance(exc, ValueError):
        return 400, {"error": "bad_request", "message": str(exc)}
    return 500, {"error": "internal_error", "message": f"{type(exc).__name__}: {str(exc)[:300]}"}


# ----------------------------------------------------------------- bodies

class BackendOverrides(BaseModel):
    faustus_url: Optional[str] = None
    faustus_token: Optional[str] = None
    comfy_url: Optional[str] = None
    vram_estimates_mb: Optional[dict[str, int]] = None
    import_roots: Optional[list[str]] = None
    render_pool: Optional[list[str]] = None  # extra ComfyUI servers, one per GPU; applied on restart
    comfy_dedicated: Optional[bool] = None  # the ComfyUI servers are Prospero's: an idle one may drop its models for the next job


class ServiceBody(BaseModel):
    id: str  # "comfyui" (the main one), "comfyui@8189", "render_pool", "ollama", "cmd:<id>"
    gpu: str | int | None = None  # "auto" or a GPU index, ComfyUI only
    wait_s: float = 0.0


class ServiceStartBody(ServiceBody):
    lease_id: Optional[str] = None


class LaunchBody(BaseModel):
    comfyui_dir: Optional[str] = None
    comfyui_python: Optional[str] = None
    comfyui_gpu: Optional[str] = None  # "auto" or a GPU index
    comfyui_args: Optional[list[str]] = None
    ollama_exe: Optional[str] = None
    autostart_comfy: Optional[bool] = None


def _gpu_arg(value: str | int | None) -> Any:
    if value is None or str(value).strip() in ("", "auto"):
        return None if value is None else "auto"
    try:
        return int(str(value).strip())
    except ValueError:
        raise ValueError(f"gpu must be \"auto\" or a GPU index, got {value!r}") from None


class DeleteAssetsBody(BaseModel):
    ids: list[str]
    force: bool = False  # detach it from covers, canonical/reference images, logos and boards first


class TrashBody(BaseModel):
    action: str = "list"  # list | restore | empty
    ids: Optional[list[str]] = None
    project: Optional[str] = None
    projects: Optional[list[str]] = None  # trashed projects to restore / delete for good


class SpaceCreateBody(BaseModel):
    name: str = "Space"
    template: str = "blank"   # blank | reference_film | singing_shot | short_film


class SpaceSaveBody(BaseModel):
    graph: dict[str, Any]
    version: Optional[int] = None  # the version it was loaded at: a newer save in between is refused (409 stale)
    name: Optional[str] = None


class SpaceRunBody(BaseModel):
    mode: str = "node"            # node | downstream | all
    node_ids: list[str] = Field(default_factory=list)
    force: bool = False           # "all": run even the nodes whose inputs did not change


class SpaceAppRunBody(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)  # {input node id: text | asset id(s) | character id}


class SpaceBuildBody(BaseModel):
    request: str


class SpaceNodeStateBody(BaseModel):
    excluded: Optional[list[str]] = None   # outputs unticked so they do not flow downstream
    outputs: Optional[list[str]] = None    # pick an earlier run's outputs back


class SpaceAgentBody(BaseModel):
    action: str = "list"          # list | get | create | edit | run | stop | delete | restore | estimate | build | app | app_run
    space: Optional[str] = None
    name: Optional[str] = None
    template: str = "blank"
    ops: list[dict[str, Any]] = Field(default_factory=list)  # edit: add_node / set / connect / disconnect / remove / move
    request: Optional[str] = None  # build: what to make, in words (the local model draws the graph)
    values: dict[str, Any] = Field(default_factory=dict)  # app_run: {input node id: text | asset id(s) | character id}
    group: Optional[str] = None    # export: only this group of the space
    bundle: Optional[dict[str, Any]] = None  # import: a technique from action=export
    mode: str = "node"
    node_ids: list[str] = Field(default_factory=list)
    force: bool = False


class SpaceImportBody(BaseModel):
    bundle: dict[str, Any]          # a technique (GET /api/spaces/{id}/export)
    name: Optional[str] = None
    space: Optional[str] = None     # add it to this space instead of making a new one


class EnhancePromptBody(BaseModel):
    text: str
    kind: str = "image"   # image | video | music
    project: Optional[str] = None  # its cast's looks keep the @Names as designed
    engine: Optional[str] = None   # the image engine it is for: MOSS-Image gets a whole-scene description
    style: Optional[str] = None    # the style preset chosen with it (needs project)
    aspect: Optional[str] = Field(default=None, pattern=r"^\d{1,4}:\d{1,4}$")  # the picture's shape, so the framing written fits it


class PromptFromImageBody(BaseModel):
    asset_id: str
    subject: Optional[str] = None  # what the new picture shows; original figures when empty


class CanvasBody(BaseModel):
    seconds: float = 8.0               # 3-8 s
    start_s: Optional[float] = None    # default: the first chorus
    lyrics: bool = False               # keep the burned-in lyric captions


class ProductionFinishingBody(BaseModel):
    finishing: dict[str, Any] = Field(default_factory=dict)  # see video.validate_finishing; {} = no look
    render: bool = True  # queue the run that re-renders the cut when one was already rendered


class ProductionSettingsBody(BaseModel):
    autopilot: Optional[bool] = None            # no pauses: the first take, no animatic review
    animatic: Optional[bool] = None
    animatic_autocontinue: Optional[bool] = None
    song_review: Optional[bool] = None
    qa: Optional[dict[str, Any]] = None
    clip_quality: Optional[str] = None          # draft (fast 5B clips) | final


class ExportTimelineBody(BaseModel):
    timeline_id: Optional[str] = None
    production: Optional[str] = None
    aspect: Optional[str] = None


class DeleteProjectBody(BaseModel):
    project: str


class CreateProjectBody(BaseModel):
    name: str
    brief: Optional[str] = None
    image_engine: Optional[str] = None  # "auto" (default) or another of engine.IMAGE_ENGINES


class UpdateProjectBody(BaseModel):
    name: Optional[str] = None
    brief: Optional[str] = None
    cover_asset_id: Optional[str] = None
    image_engine: Optional[str] = None  # one of engine.IMAGE_ENGINES


class CastBody(BaseModel):
    action: str = "list"     # list | create | update | delete | restore | deleted
    kind: str = "character"  # "character" | "location" | "prop" | "group"
    id: Optional[str] = None
    name: Optional[str] = None
    fields: dict[str, Any] = Field(default_factory=dict)
    force: bool = False      # delete: even when a production still to run uses it as its lead


class CharacterBody(BaseModel):
    name: Optional[str] = None
    fields: dict[str, Any] = Field(default_factory=dict)


class ComposePromptBody(BaseModel):
    prompt: str
    negative: Optional[str] = None
    style: Optional[str] = None
    engine: Optional[str] = None   # the engine the render will use: on "qwen21" places/props add their images
    references: int = 0            # how many reference images the call brings (they number first)


class PixelEffectBody(BaseModel, extra="forbid"):
    project: str
    effect: Literal["rift", "flame", "bloom"] = "rift"
    palette: Literal["tide", "sunset", "iris"] = "tide"
    size: Literal[32, 48, 64, 96, 128] = 64
    frames: Literal[8, 12, 16, 24, 32] = 16
    fps: int = Field(12, ge=4, le=30, strict=True)
    seed: int = Field(42, ge=0, le=4294967295, strict=True)
    save: bool = Field(False, strict=True)
    include_image: bool = False


class GenerateImageBody(BaseModel):
    prompt: str
    name: Optional[str] = Field(None, max_length=80)  # what the picture is called in the library; default, its prompt
    composition_asset_id: Optional[str] = None
    style: Optional[str] = None
    negative: Optional[str] = None
    aspect: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    steps: Optional[int] = None
    cfg: Optional[float] = None
    sampler: Optional[str] = None
    scheduler: Optional[str] = None
    seed: Optional[int] = None
    count: int = 1
    reference_asset_id: Optional[str] = None
    reference_asset_ids: Optional[list[str]] = None  # qwen21_edit: up to 10, image_1 first
    strength: Optional[float] = None
    template: Optional[str] = None
    checkpoint: Optional[str] = None
    # the model file for the chosen engine: a Qwen-Image diffusion model
    # (UNETLoader) for qwen21, else a checkpoint; see /api/image-engines
    model: Optional[str] = None
    # motion transfer (template wan_animate2): the video whose motion the
    # reference's character performs, from driving_start_s seconds in
    driving_asset_id: Optional[str] = None
    driving_start_s: Optional[float] = None
    template_params: Optional[dict[str, Any]] = None  # the template's own knobs (see its params.json map)
    engine: Optional[str] = None  # one of engine.IMAGE_ENGINES; defaults to the project's, and on "auto" to the style's
    use_character_reference: bool = False
    # mentioned locations/props with a reference image go in as numbered
    # references (an edit) on engines that read several (Qwen-Image 2.1)
    use_element_references: bool = True
    # lip sync (template wan22_s2v): the stretch of a song the character
    # sings - audio_seconds from audio_start_s
    audio_asset_id: Optional[str] = None
    audio_start_s: Optional[float] = None
    audio_seconds: Optional[float] = None
    # first and last frame (template wan22_flf2v): the image the clip ends on
    end_asset_id: Optional[str] = None
    end_optional: bool = False                  # drop the end frame (not fail) when that model is missing
    # film language (cinema.py): {shot, angle, move, lens, light, composition} ids whose terms join the prompt
    camera: Optional[dict[str, str]] = None
    consistent: bool = False
    # character adapters (LoRAs): injected for every @mentioned character
    # (and every id in `characters`) that has one for the render's
    # architecture, unless use_adapters=false
    characters: Optional[list[str]] = None
    use_adapters: bool = True
    # consistent=true + every mentioned character has an adapter: render
    # txt2img with the adapter instead of an edit of the canonical image
    # (free poses and framing, no drift toward the reference's pose)
    prefer_adapter: bool = False
    wait_s: float = 0


class CharPackBody(BaseModel):
    action: str = "export"  # export | import | inspect
    character_id: Optional[str] = None
    path: Optional[str] = None  # import/inspect: a .hoardchar on disk (inside the import roots)
    rename: Optional[str] = None
    include_dataset: bool = True
    include_adapters: bool = True


class CharLibraryBody(BaseModel):
    action: str = "list"  # list | save | use | history | delete
    character_id: Optional[str] = None
    id: Optional[str] = None
    version: Optional[int] = None
    note: Optional[str] = None
    query: Optional[str] = None
    rename: Optional[str] = None
    include_adapters: bool = True


class CharSheetBody(BaseModel):
    character_id: str = ""  # the UI routes take it from the path
    views: Optional[list[str]] = None
    engine: Optional[str] = None
    seed: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    wait_s: float = 0


class CharDatasetBody(BaseModel):
    character_id: str = ""  # the UI routes take it from the path
    action: str = "get"  # get | build | update | caption | report
    sources: Optional[list[str]] = None
    min_identity: Optional[float] = None
    replace: bool = False
    items: Optional[list[dict[str, Any]]] = None
    only_missing: bool = False
    wait_s: float = 0


class CharTrainBody(BaseModel):
    character_id: Optional[str] = None
    action: str = "plan"  # plan | start | status | log | trainers | settings
    arch: Optional[str] = None
    trainer: Optional[str] = None
    overrides: dict[str, Any] = Field(default_factory=dict)
    run_id: Optional[str] = None
    job_id: Optional[str] = None
    training: Optional[dict[str, Any]] = None
    wait_s: float = 0


class CharAdaptersBody(BaseModel):
    character_id: str = ""  # the UI routes take it from the path
    action: str = "list"  # list | attach | update | remove | settings | available
    adapter_id: Optional[str] = None
    lora_name: Optional[str] = None
    arch: Optional[str] = None
    strength: Optional[float] = None
    trigger: Optional[str] = None
    enabled: Optional[bool] = None
    settings: dict[str, Any] = Field(default_factory=dict)


class CharTakesBody(BaseModel):
    character_id: str = ""  # the UI routes take it from the path
    action: str = "list"  # list | score | act
    sort: str = "recent"
    kind: Optional[str] = None
    limit: int = 40
    asset_ids: Optional[list[str]] = None
    asset_id: Optional[str] = None
    take_action: Optional[str] = None
    force: bool = False
    wait_s: float = 0


class TimeLyricsBody(BaseModel):
    song_asset_id: str
    lyrics: str
    name: Optional[str] = None
    method: str = "estimate"
    lines: Optional[list[dict[str, Any]]] = None
    preview: bool = False
    production: Optional[str] = None
    language: Optional[str] = None
    model: str = "large-v3-turbo"


class ComposeSongBody(BaseModel):
    tags: str
    lyrics: str
    bpm: int = 120
    duration: float = 120.0
    key: str = "C major"
    language: str = "en"
    time_signature: int = 4
    seed: Optional[int] = None
    checkpoint: Optional[str] = None
    count: int = 1
    name: Optional[str] = None                  # the song's name (default: its sound tags)
    wait_s: float = 0


class OutpaintBody(BaseModel):
    asset_id: str
    width: int = Field(..., ge=64, le=4096, multiple_of=8)
    height: int = Field(..., ge=64, le=4096, multiple_of=8)
    anchor_x: float = Field(0.5, ge=0, le=1, allow_inf_nan=False)
    anchor_y: float = Field(0.5, ge=0, le=1, allow_inf_nan=False)
    prompt: str = Field(..., min_length=1, max_length=4000)
    seed: Optional[int] = None
    wait_s: float = Field(0, ge=0, le=60)


class EditImageBody(BaseModel):
    asset_id: str
    operation: str
    prompt: Optional[str] = None
    strength: Optional[float] = None
    mask_asset_id: Optional[str] = None
    count: int = 1
    seed: Optional[int] = None
    width: Optional[int] = None
    height: Optional[int] = None
    scale: Optional[int] = None
    model: Optional[str] = None
    wait_s: float = 0


class RegionalEditBody(BaseModel):
    asset_id: str
    mode: Literal["qwen", "paste"]
    box: Optional[tuple[float, float, float, float]] = None
    quad: Optional[tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]] = None
    clip_polygon: Optional[list[tuple[float, float]]] = Field(default=None, min_length=3, max_length=32)
    feather_px: float = Field(default=2, ge=0, le=128)
    prompt: Optional[str] = Field(default=None, max_length=4000)
    reference_asset_ids: Optional[list[str]] = Field(default=None, max_length=9)
    drawing_asset_id: Optional[str] = None
    rotation: Literal[0, 90, 180, 270] = 0
    contrast: float = Field(default=1, gt=0, le=2)
    saturation: float = Field(default=1, ge=0, le=2)
    seed: Optional[int] = Field(default=None, ge=0, lt=2**64)
    steps: int = Field(default=25, ge=1, le=100)
    wait_s: float = Field(default=0, ge=0)


class AnimateBody(BaseModel):
    asset_id: str
    project_id: Optional[str] = None  # save in the active project when reusing another project's reference
    # "auto": with a driving video, Wan Animate 2 (the motion of that video);
    # else Wan 2.2 14B (real motion and camera moves) when installed, else
    # the 5B; "wan14b" | "wan" (5B) | "animate" | "svd" force one
    engine: str = "auto"
    prompt: Optional[str] = None  # Wan: what moves (camera and subject); Animate: the background
    driving_asset_id: Optional[str] = None  # a video whose motion the image's character performs
    driving_start_s: float = 0
    pose_prompt: Optional[str] = None  # Animate: the motion in words ("a person dancing")
    seconds: Optional[float] = None  # 14B: clip length (default 5)
    frames: int = 14
    fps: int = 7
    motion: int = 127
    seed: Optional[int] = None
    wait_s: float = 0


class VoiceBody(BaseModel):
    text: str
    character_id: Optional[str] = None
    voice: Optional[str] = None
    speed: Optional[float] = None


class ImportBody(BaseModel):
    path: Optional[str] = None
    kind: Optional[str] = None
    piece_id: Optional[int] = Field(default=None, gt=0)
    preview: Optional[int] = Field(default=None, ge=0)


class RegisterPieceBody(BaseModel):
    asset_id: str
    space: str = Field(min_length=1, max_length=60)
    order_id: int = Field(gt=0)
    title: str = Field(min_length=1, max_length=200)
    kind: Optional[str] = None
    task_id: Optional[int] = Field(default=None, gt=0)
    derives_from: Optional[list[int | dict[str, Any]]] = None
    agent: str = "prospero"


class LyricsBody(BaseModel):
    text: Optional[str] = None
    lrc_text: Optional[str] = None
    lines: Optional[list[dict[str, Any]]] = None
    name: Optional[str] = None


class DesignBody(BaseModel):
    template: str
    fields: dict[str, Any] = Field(default_factory=dict)
    image_asset_id: Optional[str] = None
    variant: Optional[str] = None
    options: dict[str, Any] = Field(default_factory=dict)


class PhotocardSetBody(BaseModel):
    group_id: Optional[str] = None
    character_id: Optional[str] = None
    cards: Optional[list[dict[str, Any]]] = None
    set_name: Optional[str] = None
    template_front: str = "photocard_front"
    template_back: str = "photocard_back"
    image_asset_ids: Optional[dict[str, str]] = None


class TimelineBody(BaseModel):
    action: str = "auto"
    song_asset_id: Optional[str] = None
    asset_ids: Optional[list[str]] = None
    board_id: Optional[str] = None
    aspect: str = "9:16"
    lyrics_asset_id: Optional[str] = None
    options: dict[str, Any] = Field(default_factory=dict)
    timeline_id: Optional[str] = None
    patch: dict[str, Any] = Field(default_factory=dict)


class ProductionCreateBody(BaseModel):
    name: str
    spec: dict[str, Any]
    settings: Optional[dict[str, Any]] = None
    project: Optional[str] = None


class VideoPlanBody(BaseModel):
    concept: str
    character_id: Optional[str] = None  # the lead from the cast (its canonical image keeps the look)
    lead_name: Optional[str] = None     # ... or a new lead: name + look
    lead_look: Optional[str] = None
    shots: int = 10
    language: str = "en"               # the lyrics' language
    song_asset_id: Optional[str] = None  # an existing song; otherwise it is composed
    lyrics: Optional[str] = None       # the existing song's lyrics, for the shot plan
    genre: Optional[str] = None
    duration_s: float = 120
    project: Optional[str] = None  # its places and objects are offered to the planner as @Name
    critic: bool = True            # a second pass that reviews the shot list and rewrites the weak shots
    notes_language: Optional[str] = None  # the language of the critic's notes (the app's language; default English)


class VideoCritiqueBody(BaseModel):
    concept: str
    draft: dict[str, Any]                # the plan as the planner wrote it (or as the person edited it)
    character_id: Optional[str] = None
    lead_name: Optional[str] = None
    lead_look: Optional[str] = None
    notes_language: Optional[str] = None


class VideoFromPlanBody(BaseModel):
    name: str
    draft: dict[str, Any]
    character_id: Optional[str] = None
    lead_name: Optional[str] = None
    lead_look: Optional[str] = None
    song_asset_id: Optional[str] = None
    clips: str = "all"          # all | lead | none
    aspects: Optional[list[str]] = None
    song_takes: int = 2
    engine: str = "auto"
    project: Optional[str] = None
    brief: Optional[str] = None
    settings: Optional[dict[str, Any]] = None
    lyrics: Optional[str] = None  # an existing song's lyrics: timed, they tie the shots to their sections


class ShortCreateBody(BaseModel):
    name: Optional[str] = None
    topic: Optional[str] = None
    script: Optional[Any] = None
    options: dict[str, Any] = Field(default_factory=dict)
    settings: Optional[dict[str, Any]] = None
    count: int = 1
    project: Optional[str] = None


class ShortScriptBody(BaseModel):
    production: Optional[str] = None
    script: Optional[Any] = None
    run: bool = True


class SpatialBody(BaseModel):
    action: str = "get"
    project: str | None = None
    asset_id: str | None = None
    document: dict[str, Any] | None = None
    name: str = "Composición"
    target: str = "caption"
    parent_id: str | None = None
    offset: int = 0


class ExplainerBody(BaseModel):
    action: str = "get"
    production: str | None = None
    name: str = "Vídeo explicativo"
    topic: str = ""
    sources: list[dict[str, Any]] | None = None
    scenes: list[dict[str, Any]] | None = None
    options: dict[str, Any] = Field(default_factory=dict)
    voice: dict[str, Any] | None = None
    settings: dict[str, Any] | None = None
    project: str | None = None
    run: bool = False
    base_revision: int | None = None
    bundle: dict[str, Any] | None = None


class DirectorBody(BaseModel):
    action: str = "get"                         # catalog | plan | create | get | edit | run
    production: str | None = None
    name: str | None = None
    idea: str = ""
    director: dict[str, Any] = Field(default_factory=dict)   # picks, era, move, effects, engine, takes, end_frames, sfx, cast, shots
    shots: list[Any] | None = None              # create: the shot list (else written from the idea)
    changes: list[dict[str, Any]] | None = None  # edit: [{id, text?, visual?, action?, framing?, move?, effects?, take?, redo?}]
    options: dict[str, Any] = Field(default_factory=dict)    # the short's options: language, duration_s, voice, music, timeline...
    settings: dict[str, Any] | None = None
    project: str | None = None
    language: str = "es"
    duration_s: float = 30
    shots_wanted: int = 0
    run: bool = True
    lang: str = "es"


class SoundEffectBody(BaseModel):
    project: str | None = None
    sound: str = ""                             # an id of the kit, or what it is in words; empty lists them
    seconds: float | None = Field(default=None, gt=0, le=120)
    place: str | None = None                    # here | above | below | behind | far
    seed: int = Field(default=0, ge=0)
    lang: str = "es"


class LayerShotBody(BaseModel):
    project: str
    shot: dict[str, Any]
    name: str = ""
    wait_s: float = Field(default=0, ge=0, le=600)


class StockSearchBody(BaseModel):
    query: str
    kind: str = "video"
    aspect: Optional[str] = None
    orientation: Optional[str] = None
    providers: Optional[list[str]] = None
    per_page: int = 12
    page: int = 1
    min_duration_s: float = 0
    project: Optional[str] = None
    take: int = 0
    refs: Optional[list[str]] = None


class StockKeysBody(BaseModel):
    pexels: Optional[str] = None
    pixabay: Optional[str] = None


class ProductionSegmentsBody(BaseModel):
    text: Optional[str] = None
    segments: Optional[list[dict[str, Any]]] = None
    source_song_asset_id: Optional[str] = None


class ProductionLyricsBody(BaseModel):
    lyrics: str
    run: bool = False


class ProductionSongBody(BaseModel):
    asset_id: Optional[str] = None          # an audio asset of any project (library or uploaded)
    take: Optional[int] = None              # another of the takes already composed (1-based)
    compose: Optional[dict[str, Any]] = None  # {tags, bpm, duration, key, language, lyrics, count}
    lyrics: Optional[str] = None
    time_lyrics: bool = True                # time the lyrics to the new song right away
    run: bool = False


class ProductionCastBody(BaseModel):
    cast: list[dict[str, Any]] = Field(default_factory=list)  # [{asset_id, name, note}]
    per_shot: Optional[int] = None  # how many stand behind each crowd shot (1-6)
    run: bool = False


class DownloadMediaBody(BaseModel):
    url: str
    audio_only: bool = False
    start_s: Optional[float] = None
    end_s: Optional[float] = None


class ManimRenderBody(BaseModel):
    project: Optional[str] = None
    code: Optional[str] = None
    description: Optional[str] = None
    scene: Optional[str] = None
    name: Optional[str] = None
    quality: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    fps: Optional[int] = None
    preset: Optional[str] = None
    crf: Optional[float] = None
    language: Optional[str] = None
    wait_s: float = 0


class ManimCheckBody(BaseModel):
    project: Optional[str] = None
    code: Optional[str] = None
    description: Optional[str] = None
    scene: Optional[str] = None
    times: Optional[list[str]] = None
    language: Optional[str] = None


class ManimEngineBody(BaseModel):
    action: str = "status"
    wait_s: float = 0


class PromoBody(BaseModel):
    project: Optional[str] = None
    url: Optional[str] = None
    kit_id: Optional[str] = None
    length_s: float = 30
    formats: Optional[list[str]] = None
    vibe: str = "keynote"
    fps: int = 60
    language: Optional[str] = None
    music_asset_id: Optional[str] = None
    wait_s: float = 0
    headlines: Optional[list[str]] = None     # own lines for the middle shots (instead of the site's phrases)
    script: Optional[str] = None              # the same as a text, one line per shot
    hook: Optional[str] = None
    hook_sub: Optional[str] = None
    value: Optional[str] = None
    cta: Optional[str] = None                 # the small line of the last shot ("Discover it at")
    cta_text: Optional[str] = None            # its big line (the address of the site by default)


class WalkthroughBody(BaseModel):
    url: str
    project: Optional[str] = None
    title: str = ""
    steps: list[dict[str, Any]] = Field(default_factory=list)
    hold_s: float = 2
    wait_s: float = 0


class BrandScanBody(BaseModel):
    url: str
    project: Optional[str] = None


class PromoSheetBody(BaseModel):
    asset_id: str
    fps: float = 4.0
    columns: Optional[int] = None


class VideoFramesBody(BaseModel):
    asset_id: str
    count: int = 6
    at_s: Optional[float] = None                # one frame at this time (0 = the first) instead of `count` spread ones


class ClipReviewBody(BaseModel):
    asset_id: str
    prompt: str = ""
    reference_asset_ids: list[str] = Field(default_factory=list)
    check_supporting_cast: bool = False


class ProductionShotsBody(BaseModel):
    changes: list[dict[str, Any]]
    run: bool = True


class GraphicShotBody(BaseModel):
    """A shot drawn by code: set a new one (no `key`) or change one (its `graphic` fields are laid over the old ones)."""
    production: str
    key: Optional[str] = None                   # an existing shot; a new one is inserted when missing
    after: Optional[str] = None                 # where a new shot goes ("start" = first); default: at the end
    grammar: Optional[str] = None               # kinetic_lyrics | title_card | lower_third | outro_card
    data: Optional[dict[str, Any]] = None       # the grammar's texts: title/subtitle/kicker, name/caption, lines/layout..., credits
    mode: Optional[str] = None                  # clip (a shot of the cut) | overlay (over the cut; a lower third always)
    start_s: Optional[float] = None             # the stretch of the song it covers
    end_s: Optional[float] = None
    style: Optional[str] = None                 # a style card (name or id) for the palette, motion and typography
    look: Optional[dict[str, Any]] = None       # palette, fonts, case, tracking, align, motion, transition, background, fx
    cues: Optional[list[dict[str, Any]]] = None
    safe: Optional[dict[str, float]] = None
    seed: Optional[int] = None
    suppress_captions: Optional[bool] = None
    section: Optional[str] = None
    run: bool = True


class GraphicRenderBody(BaseModel):
    production: Optional[str] = None            # with `shot`: render that shot of the production
    shot: Optional[str] = None
    project: Optional[str] = None               # without a production: the project the asset goes to
    graphic: Optional[dict[str, Any]] = None    # ...and the inline graphic ({grammar, data, ...}); needs duration_s
    duration_s: Optional[float] = None
    what: str = "video"                         # video (H.264) | still (PNG at its best moment) | alpha (video with transparency)
    aspect: Optional[str] = None                # 9:16 | 16:9 | 1:1; default the production's first
    fps: int = 30
    wait_s: float = 0.0


class GraphicPreviewBody(BaseModel):
    production: Optional[str] = None
    project: Optional[str] = None
    graphic: dict[str, Any]
    start_s: Optional[float] = None
    end_s: Optional[float] = None
    duration_s: Optional[float] = None
    aspect: Optional[str] = None
    at_s: Optional[float] = None                # spec time of the frame; default the moment it reads best
    max_side: int = 960


class StyleCardBody(BaseModel):
    action: str = "list"                        # list | get | create | update | delete
    id: Optional[str] = None                    # a card's id or name (get, update, delete)
    project: Optional[str] = None               # create: the project the card belongs to (default all)
    name: Optional[str] = None
    from_card: Optional[str] = None             # create: start from this card (a built-in one is read-only)
    prompt_prefix: Optional[str] = None
    prompt_suffix: Optional[str] = None
    negative: Optional[str] = None
    notes: Optional[str] = None
    technique: Optional[str] = None
    palette: Optional[list[str]] = None
    motion: Optional[dict[str, Any]] = None
    signature_transition: Optional[str] = None
    quality: Optional[int] = None
    pitfalls: Optional[str] = None
    typography: Optional[dict[str, Any]] = None
    query: Optional[str] = None                 # search: words every result mentions
    source: Optional[str] = None                # list/search: only this library ("lemo-opuscar", "mg-styles-15")
    category: Optional[str] = None              # list/search: only this category
    library: Optional[bool] = None              # list: include the imported direction cards
    limit: Optional[int] = None
    section: Optional[str] = None               # get: only this section (essence, materials, color, type, motion, camera, sound, moves, ...)
    changes: Optional[dict[str, str]] = None    # create from_card: {section: new text}, checked against the card's safe / character / essence partition
    accept_character_change: Optional[bool] = None  # create: allow changes to sections that change the style's character
    allow_essence_change: Optional[bool] = None     # create: allow changes to the essence (then it is a different style)
    path: Optional[str] = None                  # import: a local checkout of a style library
    kind: Optional[str] = None                  # import: "lemo-opuscar" or "mg-styles-15"


class QrSceneBody(BaseModel):
    payload: str
    duration_s: float = 3
    caption: str = ""


class QrVideoBody(BaseModel):
    project: str
    scenes: list[QrSceneBody]
    aspect: str = "9:16"
    fps: int = 24
    motion: str = "pulse"
    name: str = "QR film"
    wait_s: float = Field(default=0, ge=0, le=150)


class QrVerifyBody(BaseModel):
    asset_id: str
    wait_s: float = Field(default=0, ge=0, le=150)


class ReframeBody(BaseModel):
    asset_id: str
    aspect: str = "9:16"                        # 9:16, 16:9, 1:1, 4:5, 2:3, 3:2, 21:9
    framing: str = "fill"                       # fill (crop around the subject) | blur | fit
    focus_x: Optional[float] = None             # 0-1, where the subject is (found on its own when missing)
    focus_y: Optional[float] = None
    quality: str = "final"                      # final | preview (720p, faster)
    project: Optional[str] = None
    wait_s: float = 0


class ClipUpscaleBody(BaseModel):
    asset_id: str
    height: int = 1080                          # the short side of the result: 720 | 1080 | 1440 | 2160
    model: Optional[str] = None                 # another file of ComfyUI/models/upscale_models
    wait_s: float = 0


class InterpolateBody(BaseModel):
    asset_id: str
    fps: float = 48
    wait_s: float = 0


class EditPlanBody(BaseModel):
    project: str
    edit: dict[str, Any]                        # clips (asset_id, in_s/out_s or duration_s, transition), captions, overlays,
    name: Optional[str] = None                  # music {asset_id, volume_db, duck}, loudness, platform, width/height/fps


class EditRunBody(BaseModel):
    plan_id: str
    wait_s: float = 0


class EditPlanDeleteBody(BaseModel):
    plan_id: str
    outputs: bool = True                        # also move the videos and contact sheets its runs made to the trash


class EditVerifyBody(BaseModel):
    asset_id: Optional[str] = None              # a video asset, or
    plan_id: Optional[str] = None               # the last render of an edit plan
    platform: str = "shorts"                    # shorts | reels | tiktok | youtube
    contact_sheet: bool = True


class ContactSheetBody(BaseModel):
    asset_id: str
    every_n: Optional[int] = None               # every Nth frame; default spreads `count` frames over the clip
    count: int = 12
    columns: int = 4
    width: int = 320


class ContinuityBibleBody(BaseModel):
    action: Literal["create", "get", "list", "update", "delete"] = "get"
    project: Optional[str] = None
    bible_id: Optional[str] = None
    name: Optional[str] = None
    production: Optional[str] = None
    identity: Optional[dict[str, Any]] = None   # palette (#rrggbb list), style, reference_asset_ids (style references)
    timing: Optional[dict[str, Any]] = None     # fps, width, height, sample_rate, channels


class ContinuityEntryBody(BaseModel):
    bible_id: str
    action: Literal["upsert", "remove", "history"] = "upsert"
    entry_id: str
    fields: dict[str, Any] = {}                 # kind, name, descriptor, reference_asset_ids, palette, voice_id, settings, ...
    note: str = ""


class ContinuityShotBody(BaseModel):
    bible_id: str
    action: Literal["upsert", "remove", "accept_clip", "correct"] = "upsert"
    shot_id: Optional[str] = None
    fields: dict[str, Any] = {}                 # start_s, end_s, description, camera, prompt, references, uses, regions
    asset_id: Optional[str] = None              # accept_clip: the clip
    operation: str = "generate"
    references: Optional[list[str]] = None
    entries: Optional[list[str]] = None
    note: str = ""
    text: Optional[str] = None                  # correct: what is wrong
    start_s: Optional[float] = None
    end_s: Optional[float] = None
    region: Optional[list[float]] = None


class RepairSegmentBody(BaseModel):
    asset_id: str
    replacement_asset_id: str
    start_s: Optional[float] = None
    end_s: Optional[float] = None
    shot_id: Optional[str] = None
    bible_id: Optional[str] = None
    transition: Literal["cut", "crossfade"] = "cut"
    crossfade_s: float = 0.3
    declick_ms: float = 5.0
    replacement_in_s: float = 0.0
    framing: Literal["fit", "fill"] = "fit"
    pad: bool = False
    entries: Optional[list[str]] = None
    references: Optional[list[str]] = None
    correction_id: Optional[str] = None
    verify_untouched: bool = True
    review: bool = True
    thresholds: Optional[dict[str, float]] = None
    region: Optional[Union[list[float], Literal["correction"]]] = None   # [x, y, w, h] fractions, or the correction's region
    feather_px: int = 0
    voice: Optional[dict[str, Any]] = None      # {entry_id, text, at_s?, max_speed?}: a line in a bible voice
    wait_s: float = 0


class RegenerateBody(BaseModel):
    bible_id: str
    action: Literal["plan", "run", "use_clip"] = "plan"
    shot_ids: Optional[list[str]] = None        # plan/run: these stale shots (default: every stale shot)
    shot_id: Optional[str] = None               # use_clip: the shot
    clip_asset_id: Optional[str] = None         # use_clip: the new take, made anywhere
    clip_in_s: float = 0.0                      # use_clip: where the first stale range starts inside the take
    ranges: Optional[list[list[float]]] = None  # use_clip: other ranges than the stale ones
    transition: Literal["cut", "crossfade"] = "cut"
    crossfade_s: float = 0.3
    wait_s: float = 0


class ReviewJoinBody(BaseModel):
    asset_id: str
    seams_s: list[float]
    thresholds: Optional[dict[str, float]] = None
    expected_duration_s: Optional[float] = None
    expected_frames: Optional[int] = None
    strips: bool = True


class ConsistencyBody(BaseModel):
    bible_id: str
    shot_ids: Optional[list[str]] = None
    delta_e_warn: float = 18.0
    hist_warn: float = 0.45


class WorkflowPreflightBody(BaseModel):
    production: Optional[str] = None            # the workflows a production's next run uses, or
    template: Optional[str] = None              # one built-in template / imported workflow (wf_...), or
    workflow: Optional[dict[str, Any]] = None   # a workflow JSON (API or UI format)


class TreatmentBody(BaseModel):
    action: Literal["draft", "get", "update", "approve"] = "draft"
    treatment: Optional[dict[str, Any]] = None  # update: the edited treatment
    language: str = "en"
    notes: Optional[str] = None                 # draft: what the person wants the treatment to consider
    run: bool = True                            # approve: also continue (render) the production


class StoryboardSheetBody(BaseModel):
    generate: bool = False                      # queue ComfyUI stills for shots without one (when ComfyUI is up)


class RetakeBody(BaseModel):
    asset_id: str
    start_s: float                              # the stretch to redo, in the clip's own seconds
    end_s: float
    prompt: Optional[str] = None                # what happens in it (default: the scene continues naturally)
    quality: str = "draft"                      # draft (Wan 2.1 VACE 1.3B, fast) | final (Wan 2.2 Fun VACE 14B)
    seed: Optional[int] = None
    negative: Optional[str] = None
    wait_s: float = 0


class ClipEditBody(BaseModel):
    asset_id: str
    prompt: str = ""                            # the instruction ("make it night, wet streets"); @Name for cast members
    mode: str = "auto"                          # auto | edit | restyle | reference | propagate
    quality: str = "draft"                      # draft (Bernini-R 1.3B) | final (Bernini-R Wan 2.2 A14B, 6 steps)
    reference_asset_ids: list[str] = []         # pictures the instruction calls image0, image1... (after the first frame)
    first_frame_asset_id: Optional[str] = None  # propagate: the window's first frame, edited as a picture
    start_s: float = 0.0                        # a clip longer than 5 s is edited 5 s at a time from here
    enhance: bool = True                        # rewrite the instruction in the detailed shape the model was trained on
    exact: bool = False                         # send `prompt` as it is (already rewritten, e.g. reviewed in the app)
    seed: Optional[int] = None
    negative: Optional[str] = None
    wait_s: float = 0


class StemsBody(BaseModel):
    asset_id: str
    force: bool = False                         # split again even if the stems exist
    device: Optional[str] = None                # "cpu" or "cuda:N" (default: the card with most free memory, else cpu)
    wait_s: float = 0


class ProductionReframeBody(BaseModel):
    aspects: list[str]
    framing: Optional[str] = None               # fill | blur | fit (for clips of another shape)
    run: bool = True


class ProductionRegenerateBody(BaseModel):
    stage: str = "clips"                        # frames (stills and their clips) | clips
    keys: Optional[list[str]] = None            # only these shots (locked ones are still kept)
    run: bool = True


class SceneSuggestBody(BaseModel):
    character_sheet_asset_id: str
    description: str = Field("", max_length=16000)
    duration_s: float = Field(12, ge=2, le=100)
    count: int = Field(3, ge=1, le=20)
    language: str = Field("es", pattern="^(es|en)$")


class ScenePlanBody(BaseModel):
    character_sheet_asset_id: str
    shots: list[dict[str, Any]] = Field(min_length=1, max_length=20)
    description: str = Field("", max_length=16000)
    preserve_details: list[str] = Field(default_factory=list, max_length=20)
    aspect: str = Field("16:9", pattern="^(16:9|9:16|1:1)$")


class SceneReviseBody(BaseModel):
    changes: dict[str, Any]


class SceneRecordBody(BaseModel):
    clip_asset_id: str
    samples: list[dict[str, Any]] = Field(min_length=3, max_length=3)
    reviewer: str = Field("agent", min_length=1, max_length=120)


class ProductionPromoteBody(BaseModel):
    keys: Optional[list[str]] = None            # only the drafts of these shots
    run: bool = True


class StyleProfileExtractBody(BaseModel):
    video_path: Optional[str] = None
    asset_id: Optional[str] = None
    name: Optional[str] = ""
    scene_threshold: Optional[float] = 0.3


class StyleProfileUpdateBody(BaseModel):
    name: Optional[str] = None
    palette: Optional[list[str]] = None
    shots: Optional[list[dict[str, Any]]] = None
    notes: Optional[str] = None


class ProductionApplyStyleProfileBody(BaseModel):
    profile_id: Optional[str] = None
    profile: Optional[dict[str, Any]] = None
    target_duration_s: Optional[float] = None


class ShotCommentBody(BaseModel):
    shot_key: str
    time_s: float
    content: str
    author: Optional[str] = "reviewer"
    kind: Optional[str] = "request_change"


class ShotCommentResolveBody(BaseModel):
    note: Optional[str] = ""


class RegenerateDependentBody(BaseModel):
    keys: list[str]
    reason: Optional[str] = ""
    stage: Optional[str] = "clips"
    force: Optional[bool] = False
    run: bool = False


class QaRunBody(BaseModel):
    production: Optional[str] = None
    stage: str = "all"
    dry_run: bool = True
    keys: Optional[list[str]] = None
    wait_s: float = 120


class AnimaticBody(BaseModel):
    production: Optional[str] = None
    aspects: Optional[list[str]] = None
    wait_s: float = 0


class RecipeExportBody(BaseModel):
    production: str
    name: Optional[str] = None
    overwrite: bool = False


class RecipeRunBody(BaseModel):
    recipe: Optional[str] = None
    cast: dict[str, Any]
    name: Optional[str] = None
    options: dict[str, Any] = Field(default_factory=dict)


class RenderBody(BaseModel):
    timeline_id: str
    quality: str = "preview"
    wait_s: float = 0
    range: Optional[list[float]] = None  # [start_s, end_s]: render only that part of the edit


class UpdateAssetBody(BaseModel):
    tags: Optional[list[str]] = None
    rating: Optional[int] = None
    favourite: Optional[bool] = None
    notes: Optional[str] = None
    name: Optional[str] = None


class BoardBody(BaseModel):
    name: str
    kind: str = "moodboard"


class BoardUpdateBody(BaseModel):
    name: Optional[str] = None
    kind: Optional[str] = None


class BoardItemsBody(BaseModel):
    items: list[dict[str, Any]]


class AgentBoardBody(BaseModel):
    action: str = "list"  # list | get | create | add | set
    board_id: Optional[str] = None
    name: Optional[str] = None
    kind: Optional[str] = None  # moodboard | storyboard | shotlist
    asset_ids: Optional[list[str]] = None
    notes: Optional[dict[str, str]] = None  # asset_id -> note


class WorkflowImportBody(BaseModel):
    name: str = "Imported workflow"
    workflow: dict[str, Any]


class WorkflowAppBody(BaseModel):
    path: Optional[str] = None  # an app.json (its workflow beside it) or a .zip of apps, in an import folder
    app: Optional[dict[str, Any]] = None  # or the app.json and its API workflow, given directly
    workflow: Optional[dict[str, Any]] = None
    name: Optional[str] = None


class WorkflowUpdateBody(BaseModel):
    name: Optional[str] = None
    map: Optional[dict[str, str]] = None
    vram_class: Optional[str] = None
    kind: Optional[str] = None
    output_node: Optional[str] = None
    reference_node: Optional[str] = None


class PreviewBody(BaseModel):
    template: str
    fields: dict[str, Any] = Field(default_factory=dict)
    variant: Optional[str] = None


# -------------------------------------------------------------- voice studio

class VoiceSpecBody(BaseModel):
    engine_id: Optional[str] = None
    voice_id: Optional[str] = None  # a saved library voice; supplies engine_id/sample when omitted
    voice_ref: Optional[str] = None  # an engine-native voice/speaker id (e.g. a Piper voice id)
    preset: Optional[str] = None  # a named preset on the library voice
    speed: Optional[float] = None
    pitch: Optional[float] = None
    style: Optional[str] = None
    language: Optional[str] = None
    lexicon: Optional[dict[str, str]] = None  # {"Prospero": "PROS-per-oh"}: said this way, whole words
    local_only: Optional[bool] = None


class VoiceCreateBody(BaseModel):
    name: str
    engine_id: str
    source_path: str  # an absolute path to a clean sample (see backend.import_roots)
    language: Optional[str] = None
    project: Optional[str] = None
    tags: Optional[list[str]] = None


class VoicePresetBody(BaseModel):
    name: str
    speed: Optional[float] = None
    pitch: Optional[float] = None  # semitones, -12..12
    style: Optional[str] = None
    lexicon: Optional[dict[str, str]] = None


class VoiceUpdateBody(BaseModel):
    name: Optional[str] = None
    tags: Optional[list[str]] = None
    notes: Optional[str] = None
    lexicon: Optional[dict[str, str]] = None  # replaces the voice's pronunciation lexicon; {} clears it


class VoiceSpeakBody(BaseModel):
    text: str
    voice: VoiceSpecBody = Field(default_factory=VoiceSpecBody)
    project: Optional[str] = None


class VoiceRetakeWordsBody(BaseModel):
    asset_id: str  # the voice line (an audio asset)
    transcript_id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    first_word: int  # index in the line's word timings, inclusive
    last_word: int
    text: str  # the replacement words
    voice: Optional[VoiceSpecBody] = None  # defaults to the voice that spoke the line, when its recipe says
    words: Optional[list[dict[str, Any]]] = None  # word timings; otherwise the asset's own or a fresh transcription
    language: Optional[str] = None
    project: Optional[str] = None  # defaults to the line's project
    # "auk": AuK edits the line in its own voice (no voice needed, also for recordings) and only the new words are spliced
    context_engine: Optional[str] = None
    seeds: Optional[int] = None  # AuK takes to try (1-6, default 3); the one that says the new words wins


class VoiceInstallBody(BaseModel):
    kind: str  # "tts" | "stt"


class VoiceTranscribeBody(BaseModel):
    path: Optional[str] = None  # an absolute path (see backend.import_roots)
    asset_id: Optional[str] = None
    language: Optional[str] = None
    engine_id: Optional[str] = None
    word_timestamps: bool = True
    word_limit: int = Field(default=0, ge=0, le=100)
    word_offset: int = Field(default=0, ge=0)
    reference_text: str | None = Field(default=None, min_length=1, max_length=12000)
    review_offset: int = Field(default=0, ge=0)
    transcript_id: Optional[str] = Field(default=None, min_length=1, max_length=128)


class VoiceAudiobookBody(BaseModel):
    cast: Optional[dict[str, str]] = None
    reuse_job: Optional[str] = Field(default=None, min_length=1, max_length=128)
    text: Optional[str] = None
    source_path: Optional[str] = None  # .txt/.md/.epub, an absolute path
    title: Optional[str] = None
    voice: VoiceSpecBody = Field(default_factory=VoiceSpecBody)
    format: str = "mp3"  # "mp3" | "m4b"
    project: Optional[str] = None
    wait_s: float = 0


class VoiceDubBody(BaseModel):
    source_path: Optional[str] = None  # an absolute path to a video file
    video_asset_id: Optional[str] = None
    target_language: str
    source_language: Optional[str] = None
    glossary: Optional[dict[str, str]] = None
    voice: VoiceSpecBody = Field(default_factory=VoiceSpecBody)
    stt_engine_id: Optional[str] = None
    plan: bool = True  # estimate each line against its slot and shorten the ones that cannot fit
    qc: bool = True  # transcribe each finished clip and compare it with the requested text
    qc_threshold: Optional[float] = Field(default=None, gt=0, le=2)  # error rate over which a line is flagged
    translation_mode: Literal["direct", "adapt"] = "adapt"  # adapt: literal -> reflect -> adapt; direct: one call per line
    fit_mode: Literal["audio", "smart"] = "audio"  # smart: borrow the gap, speed the audio up a little, slow the picture for the rest
    title: Optional[str] = None
    project: Optional[str] = None
    wait_s: float = 0


class VoiceResegmentBody(BaseModel):
    text: Optional[str] = None
    voice: Optional[VoiceSpecBody] = None
    remix: bool = True


# ------------------------------------------------------------------- app

def _install_voice_routes(app, store, backend, queue, agent, wait, job_result):
    """Register the same voice and job surfaces in the studio and its voice runtime."""
    # ------------------------------------------------------------------ voice
    @app.post("/api/agent/studio_voice")
    def agent_voice(project: str, body: VoiceBody):
        def run():
            asset = engine.voice_line(store, backend, project, body.text, body.character_id, body.voice, body.speed)
            return {**engine.asset_view(asset), "provider": (asset.get("recipe") or {}).get("provider")}
        return agent("studio_voice", body.text[:80], run)

    @app.post("/api/projects/{project_id}/voice")
    def ui_voice(project_id: str, body: VoiceBody):
        return engine.voice_line(store, backend, project_id, body.text, body.character_id, body.voice, body.speed)

    @app.get("/api/voices")
    def voices_list():
        return {"items": voices_mod.list_curated_voices(store.data_dir / "voices"), "piper_installed": voices_mod.piper_installed()}

    @app.post("/api/voices/{voice_id}/download")
    def voice_download(voice_id: str):
        if not any(v["id"] == voice_id for v in voices_mod.CURATED_VOICES):
            raise engine.EngineError("unknown_voice", f"unknown voice '{voice_id}'")
        return queue.enqueue("download_voice", "cpu", {"voice_id": voice_id})

    # ------------------------------------------------------------ voice studio
    # Cloning-capable TTS/STT engines, a reusable voice library, speak/
    # transcribe/dictate, and the audiobook and dubbing pipelines. Piper (the
    # character-narration TTS above) is untouched; a library voice made here
    # can also be used as a character's `voice` via {"backend": "studio",
    # "voice_id": "..."} - see `engine.voice_line`.

    def _tts_engines() -> list[Any]:
        object_info = None
        try:
            object_info = engine._object_info(backend)
        except Exception:  # ComfyUI unreachable - the ComfyTTS status entry just reports "not found"
            object_info = None
        return ve.default_tts_engines(voices_dir=store.data_dir / "voices", object_info=object_info)

    def _stt_engines() -> list[Any]:
        return ve.default_stt_engines()

    def _resolve_source_path(raw_path: str) -> Path:
        return engine.resolve_import_path(backend, store, raw_path)

    def _voice_studio_path(rel: str) -> Path:
        # only the voice studio's own work folder: never backend.json, the
        # database or another project's files, whatever a job output says
        root = (store.data_dir / "voice_studio").resolve()
        path = (store.data_dir / rel).resolve()
        if not _is_within(path, root) or not path.is_file():
            raise NotFound("file", rel)
        return path

    def _language_or_error(value: Optional[str], allow_auto: bool = True) -> Optional[str]:
        try:
            return ve.normalize_language(value, allow_auto=allow_auto)
        except ve.UnsupportedLanguage as exc:
            raise engine.EngineError("bad_language", str(exc)) from None

    def _voice_spec(body_voice: VoiceSpecBody) -> dict[str, Any]:
        spec = body_voice.model_dump(exclude_none=True)
        if "lexicon" in spec:
            spec["lexicon"] = voice_lab.normalize_lexicon(spec["lexicon"])
        return spec

    async def _save_upload(file: UploadFile, default_name: str, limit: int, too_large: str) -> Path:
        tmp_dir = store.data_dir / "tmp" / "uploads"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        ext = Path((file.filename or default_name).replace("\\", "/")).suffix.lower() or ".wav"
        tmp_path = tmp_dir / f"{new_id('up')}{ext if re.fullmatch(r'[.a-z0-9]{1,6}', ext) else '.wav'}"
        total = 0
        try:
            with tmp_path.open("wb") as fh:
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > limit:
                        raise engine.EngineError("too_large", too_large)
                    fh.write(chunk)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        return tmp_path

    def _voice_job_view(job: dict[str, Any]) -> dict[str, Any]:
        """job_result plus a compact, path-free view of a finished voice
        job's outputs (dub: the first segments; audiobook: its chapters)."""
        view = job_result(job)
        outputs = job.get("outputs") or {}
        if job.get("state") == "done" and outputs:
            if job.get("type") == "dub":
                view["outputs"] = dubbing_mod.dub_outputs_view(outputs)
                result = view.get("result")
                preview = len(view["outputs"].get("segments", {}).get("items") or [])
                if isinstance(result, dict) and len(result.get("segments") or []) > preview:
                    # the line table, first page only (voice_dub_segments pages through the rest)
                    result["segments_total"] = len(result["segments"])
                    result["segments"] = result["segments"][:preview]
            elif job.get("type") == "audiobook":
                view["outputs"] = vp.audiobook_outputs_view(outputs)
        return view

    @app.get("/api/agent/voice_engines")
    def agent_voice_engines():
        def run():
            status = ve.list_engine_status(_tts_engines(), _stt_engines())
            return {
                "tts": [{k: v for k, v in e.items() if k != "capabilities"} | {"languages": e["capabilities"]["languages"],
                        "cloning": e["capabilities"]["cloning"]} for e in status["tts"]],
                "stt": [{k: v for k, v in e.items() if k != "capabilities"} for e in status["stt"]],
                "piper_voices": voices_mod.list_curated_voices(store.data_dir / "voices"),
            }
        return agent("voice_engines", "", run)

    @app.get("/api/voice/engines")
    def voice_engines_full():
        return ve.list_engine_status(_tts_engines(), _stt_engines())

    def _engine_for_install(kind: str, engine_id: str) -> Any:
        engines = _tts_engines() if kind == "tts" else _stt_engines() if kind == "stt" else None
        if engines is None:
            raise engine.EngineError("bad_kind", "kind must be 'tts' or 'stt'")
        try:
            return ve.get_engine(engines, engine_id)
        except KeyError as exc:
            raise engine.EngineError("unknown_engine", str(exc)) from None

    @app.post("/api/voice/engines/{engine_id}/install")
    def voice_engine_install(engine_id: str, body: VoiceInstallBody):
        eng = _engine_for_install(body.kind, engine_id)
        if not eng.pip_packages:
            raise engine.EngineError("no_installer", f"'{engine_id}' has no known installer; see docs/VOICE.md")
        params = {"kind": body.kind, "engine_id": engine_id, "pip_packages": eng.pip_packages}
        if getattr(eng, "sidecar", False):  # installs into its own environment, not this app's venv
            params.update(sidecar=True, voices_dir=str(store.data_dir / "voices"))
        return queue.enqueue("install_voice_engine", "cpu", params)

    # -------------------------------------------------------------- library
    @app.get("/api/voice/voices")
    def voice_voices_list(project: Optional[str] = None, engine_id: Optional[str] = None):
        return {"items": [voice_lab.voice_view(v) for v in store.list_studio_voices(project, engine_id)]}

    @app.get("/api/agent/voice_list")
    def agent_voice_list(project: Optional[str] = None):
        return agent("voice_list", project or "",
                     lambda: {"items": [voice_lab.voice_view(v) for v in store.list_studio_voices(project)]})

    def op_voice_create(body: VoiceCreateBody) -> dict[str, Any]:
        if body.engine_id == "qwen_tts":
            raise engine.EngineError("qwen_stock_only", "CustomVoice uses built-in voices only")
        src = _resolve_source_path(body.source_path)
        return voice_lab.create_voice(store, body.name, src, body.engine_id, language=body.language,
                                      project_id=body.project, stt_engine=ve.best_installed_stt(_stt_engines()),
                                      tags=body.tags)

    @app.post("/api/voice/voices")
    def voice_voices_create(body: VoiceCreateBody):
        return voice_lab.voice_view(op_voice_create(body))

    @app.post("/api/agent/voice_create")
    def agent_voice_create(body: VoiceCreateBody):
        return agent("voice_create", body.name, lambda: voice_lab.voice_view(op_voice_create(body)))

    @app.post("/api/voice/voices/upload")
    async def voice_voices_upload(file: UploadFile, name: str, engine_id: str, language: Optional[str] = None,
                                  project: Optional[str] = None):
        tmp_path = await _save_upload(file, "sample.wav", engine.MAX_MEDIA_BYTES, "sample exceeds the upload size limit")
        try:
            # ffmpeg passes + an optional transcription: seconds to minutes
            # of blocking work, kept off the event loop so the rest of the
            # app keeps answering meanwhile
            row = await run_in_threadpool(voice_lab.create_voice, store, name, tmp_path, engine_id, language=language,
                                          project_id=project, stt_engine=ve.best_installed_stt(_stt_engines()))
            return voice_lab.voice_view(row)
        finally:
            tmp_path.unlink(missing_ok=True)

    @app.get("/api/voice/voices/{voice_id}")
    def voice_voice_get(voice_id: str):
        return store.get_studio_voice(voice_id)

    @app.patch("/api/voice/voices/{voice_id}")
    def voice_voice_update(voice_id: str, body: VoiceUpdateBody):
        fields = body.model_dump(exclude_none=True)
        lexicon = fields.pop("lexicon", None)
        row = store.update_studio_voice(voice_id, **fields)
        if lexicon is not None:
            row = voice_lab.set_voice_lexicon(store, voice_id, lexicon)
        return row

    @app.delete("/api/voice/voices/{voice_id}")
    def voice_voice_delete(voice_id: str):
        voice = store.get_studio_voice(voice_id)
        store.delete_studio_voice(voice_id)
        # the processed sample is a recording of someone's voice: it goes
        # with the voice, not left behind on disk
        files_removed = voice_lab.delete_voice_files(store, voice)
        return {"ok": True, "deleted": voice_id, "files_removed": files_removed}

    @app.post("/api/voice/voices/{voice_id}/presets")
    def voice_voice_add_preset(voice_id: str, body: VoicePresetBody):
        preset = body.model_dump(exclude_none=True)
        if not preset["name"].strip() or preset["name"].startswith("_"):
            raise engine.EngineError("bad_preset_name", "a preset name must not be empty or start with '_'")
        if "lexicon" in preset:
            preset["lexicon"] = voice_lab.normalize_lexicon(preset["lexicon"])
        return store.add_voice_preset(voice_id, preset)

    @app.get("/api/voice/voices/{voice_id}/sample")
    def voice_voice_sample(voice_id: str):
        voice = store.get_studio_voice(voice_id)
        path = voice_lab.sample_path(store, voice)
        if not path:
            raise NotFound("sample", voice_id)
        return FileResponse(path, media_type="audio/wav")

    @app.post("/api/voice/voices/{voice_id}/preview")
    def voice_voice_preview(voice_id: str, body: VoiceSpeakBody):
        spec = _voice_spec(body.voice)
        spec["voice_id"] = voice_id
        wav, engine_id = voice_lab.synthesize_with_spec(store, _tts_engines, spec, body.text[:500])
        return Response(wav, media_type="audio/wav", headers={"X-Engine": engine_id})

    # ------------------------------------------------------------------ speak
    def op_voice_speak(body: VoiceSpeakBody) -> dict[str, Any]:
        if not body.text.strip():
            raise engine.EngineError("empty_text", "give the text to speak")
        spec = _voice_spec(body.voice)
        wav, engine_id = voice_lab.synthesize_with_spec(store, _tts_engines, spec, body.text.strip())
        if body.project:
            asset_id = new_id("a")
            dest = store.path_for_asset_file(asset_id, ".wav")
            dest.write_bytes(wav)
            duration_s = audio_mod.probe_duration_s(dest)
            asset = store.create_asset(
                project_id=body.project, kind="audio", file_path=engine._rel(store, dest), mime="audio/wav",
                duration_s=duration_s, source="generated",
                recipe={"operation": "voice_speak", "engine": engine_id, "text": body.text, "voice": spec},
                asset_id=asset_id, name=engine._clip(body.text.strip(), 80), tags=["voice-studio"],
            )
            return {"engine_id": engine_id, "asset": engine.asset_view(asset)}
        return {"engine_id": engine_id, "wav": wav}

    @app.post("/api/agent/voice_speak")
    def agent_voice_speak(body: VoiceSpeakBody):
        def run():
            result = op_voice_speak(body)
            if "asset" in result:
                return {"engine_id": result["engine_id"], **result["asset"]}
            return {"engine_id": result["engine_id"], "bytes": len(result["wav"]), "note": "pass project to save this as an audio asset"}
        return agent("voice_speak", body.text[:80], run)

    @app.post("/api/voice/speak")
    def voice_speak(body: VoiceSpeakBody):
        result = op_voice_speak(body)
        if "asset" in result:
            return result["asset"]
        return Response(result["wav"], media_type="audio/wav", headers={"X-Engine": result["engine_id"]})

    # ----------------------------------------------------- word-level retake
    transcripts = word_pages.WordPages()

    def _line_words(asset: dict[str, Any], path: Path, body: VoiceRetakeWordsBody,
                    original: bytes) -> tuple[list[dict[str, Any]], str]:
        if body.transcript_id:
            if body.words is not None:
                raise engine.EngineError("ambiguous_words", "Pass transcript_id or manual word timings, never both.")
            snapshot = transcripts.get(asset["id"], path, body.transcript_id, audio=original)
            return [dict(w) for w in snapshot.words], f"transcribed:{snapshot.info['engine_id']}"
        if body.words:
            return [dict(w) for w in body.words], "given"
        recipe = asset.get("recipe") or {}
        if recipe.get("words"):
            return [dict(w) for w in recipe["words"]], "asset"
        result = _run_transcribe(path, body.language, None, True)
        return retake_mod.flatten_words(result), f"transcribed:{result.get('engine_id')}"

    def _auk_retake(data: bytes, words: list[dict[str, Any]], body: VoiceRetakeWordsBody) -> dict[str, Any]:
        setup, status = auk_retake.discover(store.data_dir)
        if setup is None:
            raise engine.EngineError("auk_not_installed", f"AuK is not set up: {status.get('reason')}")
        seeds = tuple(range(1, max(1, min(6, int(body.seeds or len(auk_retake.SEEDS)))) + 1))
        work = store.data_dir / "tmp" / "auk" / new_id("k")

        def heard(p: Path) -> list[dict[str, Any]]:
            return retake_mod.flatten_words(_run_transcribe(p, body.language, None, True))

        lease_cm: Any = None
        gpu: Optional[int] = None
        if gpu_lease.enabled():
            try:
                from .hoard_link import lease as hub_lease
                lease_cm = hub_lease(vram_mb=auk_retake.VRAM_MB, purpose=f"voice_retake_words auk {body.asset_id}"[:80],
                                     owner=gpu_lease.OWNER, timeout_s=gpu_lease.WAIT_S)
                lease_cm.__enter__()
                gpu = getattr(lease_cm, "gpu", None)
            except Exception:  # noqa: BLE001 - no lease: AuK still runs, on the card CUDA picks
                lease_cm = None
        try:
            result = auk_retake.retake_with_auk(data, words, body.first_word, body.last_word, body.text, setup=setup,
                                                transcribe=heard, work_dir=work, language=body.language, seeds=seeds, gpu=gpu)
        finally:
            if lease_cm is not None:
                try:
                    lease_cm.__exit__(None, None, None)
                except Exception:  # noqa: BLE001
                    pass
        shutil.rmtree(work, ignore_errors=True)
        return result

    @app.get("/api/voice/auk")
    def voice_auk_status():
        return auk_retake.discover(store.data_dir)[1]

    def op_voice_retake_words(body: VoiceRetakeWordsBody) -> dict[str, Any]:
        asset = store.get_asset(body.asset_id)
        if asset.get("kind") != "audio":
            raise engine.EngineError("not_audio", "a word retake redoes part of a voice line (an audio asset)")
        path = _asset_path(store, asset["file_path"])
        original = path.read_bytes()
        data = original
        if path.suffix.lower() != ".wav":
            exe = engine.ffmpeg_path()
            if not exe:
                raise engine.EngineError("no_ffmpeg", "ffmpeg is needed to read a non-WAV voice line")
            res = procutil.run([exe, "-nostdin", "-loglevel", "error", "-i", str(path), "-f", "wav", "-acodec", "pcm_s16le", "-"],
                               timeout=300)
            data = bytes(res.stdout or b"")
        words, words_from = _line_words(asset, path, body, original)
        recipe = asset.get("recipe") or {}
        spec = body.voice.model_dump(exclude_none=True) if body.voice else dict(recipe.get("voice") or {})
        context = (body.context_engine or "").strip().lower() or None
        if context not in (None, "auk"):
            raise engine.EngineError("bad_context_engine", "context_engine is 'auk' or empty")
        if not spec and context is None:
            raise engine.EngineError("voice_required", "say which voice speaks the new words (voice.engine_id or voice.voice_id), "
                                                       "or use context_engine='auk' to redo them in the line's own voice")
        used: dict[str, str] = {}

        def synth(text: str) -> bytes:
            wav, used["engine_id"] = voice_lab.synthesize_with_spec(store, _tts_engines, spec, text)
            return wav

        try:
            if context == "auk":
                result = _auk_retake(data, words, body)
                used["engine_id"] = "auk"
            else:
                result = retake_mod.retake_words(data, words, body.first_word, body.last_word, body.text, synth)
        except retake_mod.RetakeError as exc:
            raise engine.EngineError(exc.code, exc.message) from None
        asset_id = new_id("a")
        dest = store.path_for_asset_file(asset_id, ".wav")
        dest.write_bytes(result["wav"])
        report = result["report"]
        new = store.create_asset(
            project_id=body.project or asset.get("project_id"), kind="audio", file_path=engine._rel(store, dest),
            mime="audio/wav", duration_s=report["duration_after_s"], source="generated",
            recipe={"operation": "voice_retake_words", "engine": used.get("engine_id"), "voice": spec,
                    "derived_from": asset["id"], "input_asset_ids": [asset["id"]], "retake": report,
                    "words": result["words"], "words_from": words_from,
                    "text": " ".join(w["word"] for w in result["words"])},
            asset_id=asset_id, name=engine._clip(f"{engine._clip(asset.get('name') or asset['id'], 40)} - retake: {body.text.strip()}", 80),
            tags=["voice-studio", "retake"],
        )
        return {"engine_id": used.get("engine_id"), "words_from": words_from, "retake": report,
                "asset": engine.asset_view(new)}

    @app.post("/api/voice/retake_words")
    def voice_retake_words(body: VoiceRetakeWordsBody):
        return op_voice_retake_words(body)

    @app.post("/api/agent/voice_retake_words")
    def agent_voice_retake_words(body: VoiceRetakeWordsBody):
        return agent("voice_retake_words", f"{body.asset_id}:{body.first_word}-{body.last_word}",
                     lambda: op_voice_retake_words(body))

    # ----------------------------------------------------- transcribe/dictate
    def _run_transcribe(path: Path, language: Optional[str], engine_id: Optional[str], word_timestamps: bool) -> dict[str, Any]:
        stt = ve.best_installed_stt(_stt_engines(), prefer=engine_id)
        if stt is None:
            raise engine.EngineError("stt_not_installed", "no speech-to-text engine is installed; "
                                                          f"install faster-whisper ({ve.FasterWhisperEngine().install_hint()})")
        language = _language_or_error(language)  # "auto"/None -> detect
        return {"engine_id": stt.id, **stt.transcribe(path, language=language, word_timestamps=word_timestamps)}

    def op_voice_transcribe(body: VoiceTranscribeBody) -> dict[str, Any]:
        is_audio_asset = False
        if body.asset_id:
            asset = store.get_asset(body.asset_id)
            is_audio_asset = asset.get("kind") == "audio"
            path = _asset_path(store, asset["file_path"])
        elif body.path:
            path = _resolve_source_path(body.path)
        else:
            raise engine.EngineError("source_required", "give asset_id or path")
        if body.review_offset and (not body.reference_text or not body.transcript_id):
            raise engine.EngineError("bad_review_offset", "Repeat the reference_text and transcript_id to page differences.")
        if not (body.word_limit or body.word_offset or body.transcript_id or body.reference_text is not None):
            return _run_transcribe(path, body.language, body.engine_id, body.word_timestamps)
        if not body.word_limit or not body.word_timestamps or (body.word_offset and not body.transcript_id):
            raise engine.EngineError("bad_word_page", "Set word_limit to 1–100 with timestamps and pass transcript_id after page one.")
        if body.asset_id and body.path:
            raise engine.EngineError("ambiguous_source", "Use one asset_id or one path for indexed words.")
        if body.transcript_id:
            snapshot = transcripts.get(body.asset_id, path, body.transcript_id)
            language = _language_or_error(body.language)
            if ((body.engine_id and body.engine_id != snapshot.info["engine_id"])
                    or (language and language != snapshot.info["language"])):
                raise engine.EngineError("transcript_mismatch", "Omit engine and language when paging an existing transcript.")
        else:
            stamp = word_pages.file_stamp(path)
            result = _run_transcribe(path, body.language, body.engine_id, True)
            snapshot = transcripts.save(body.asset_id, path, stamp, result, audio=is_audio_asset)
        page = snapshot.page(body.word_offset, body.word_limit)
        if body.reference_text is not None:
            page["review"] = script_review.compare(snapshot.words, body.reference_text, body.review_offset)
        return page

    @app.get("/api/voice/pause-cues")
    @app.get("/api/agent/voice_pause_cues")
    def voice_pause_cues(asset_id: str, max_seconds: int = 19):
        """Find lip-sync takes between pauses, flagging forced cuts through continuous audio.

        Keywords: audio, lip sync, pauses, avatar, locución, pausas, sincronía labial.
        """
        asset = store.get_asset(asset_id)
        if asset.get("kind") != "audio":
            raise engine.EngineError("not_audio", "choose an audio asset for lip sync")
        return {"asset_id": asset_id, **audio_mod.voice_pause_cues(_asset_path(store, asset["file_path"]), max_seconds)}

    @app.post("/api/agent/voice_transcribe")
    def agent_voice_transcribe(body: VoiceTranscribeBody):
        def run():
            result = op_voice_transcribe(body)
            return result if body.word_limit else word_pages.summary(result)
        return agent("voice_transcribe", body.asset_id or body.path or "", run)

    @app.post("/api/voice/transcribe")
    def voice_transcribe(body: VoiceTranscribeBody):
        result = op_voice_transcribe(body)
        if body.word_limit:
            return result
        return {**result, "srt": ve.segments_to_srt(result["segments"]), "vtt": ve.segments_to_vtt(result["segments"]),
                "txt": ve.segments_to_txt(result["segments"])}

    @app.post("/api/voice/transcribe/upload")
    async def voice_transcribe_upload(file: UploadFile, language: Optional[str] = None, engine_id: Optional[str] = None):
        tmp_path = await _save_upload(file, "audio.wav", engine.MAX_MEDIA_BYTES, "file exceeds the upload size limit")
        try:
            # transcription blocks for seconds to minutes: off the event loop
            result = await run_in_threadpool(_run_transcribe, tmp_path, language, engine_id, True)
            return {**result, "srt": ve.segments_to_srt(result["segments"]), "vtt": ve.segments_to_vtt(result["segments"]),
                    "txt": ve.segments_to_txt(result["segments"])}
        finally:
            tmp_path.unlink(missing_ok=True)

    @app.post("/api/voice/dictate")
    async def voice_dictate(file: UploadFile, language: Optional[str] = None):
        tmp_path = await _save_upload(file, "clip.wav", 30 * 1024 * 1024, "dictation clips are limited to 30 MB")
        try:
            result = await run_in_threadpool(_run_transcribe, tmp_path, language, None, False)
            return {"text": result.get("text", ""), "language": result.get("language"), "engine_id": result["engine_id"]}
        finally:
            tmp_path.unlink(missing_ok=True)

    # -------------------------------------------------------------- audiobook
    def op_voice_audiobook(body: VoiceAudiobookBody) -> dict[str, Any]:
        if body.text and body.text.strip():
            text = body.text
        elif body.source_path:
            text = vp.extract_text_from_file(_resolve_source_path(body.source_path))
        else:
            raise engine.EngineError("text_required", "give text or source_path (.txt/.md/.epub)")
        if not text.strip():
            raise engine.EngineError("empty_text", "the source has no text to narrate")
        if body.format not in ("mp3", "m4b"):
            raise engine.EngineError("bad_format", "format must be 'mp3' or 'm4b'")
        spec = _voice_spec(body.voice)
        if VOICE_CALLER.get() == "links" and spec.get("engine_id") == "piper":
            compatible = {**spec, "legacy_links_default": True}
            if remote_arguments(compatible) is not None:
                spec = compatible
        # a bad voice fails this request, not the queued job an hour in
        voice_lab.validate_voice_spec(store, _tts_engines, spec)
        params = {"text": text, "title": body.title, "voice": spec, "format": body.format, "project_id": body.project}
        if body.cast is not None:
            if len(text) > vp.MAX_TEXT_CHARS:
                raise engine.EngineError("text_too_long", f"text exceeds {vp.MAX_TEXT_CHARS} characters")
            params.update(cast=body.cast, reuse_job=body.reuse_job)
            vp.audiobook_cast.plan(store, params, vp.split_into_chapters(text), vp.split_into_sentences)
        elif body.reuse_job is not None:
            raise engine.EngineError("cast_required", "Use cast with reuse_job, or cast={} for one local narrator.")
        job = queue.enqueue("audiobook", "cpu", params, project_id=body.project)
        return {"job": wait(job, body.wait_s)}

    @app.post("/api/agent/voice_audiobook")
    def agent_voice_audiobook(body: VoiceAudiobookBody):
        return agent("voice_audiobook", body.title or "", lambda: {"job": _voice_job_view(op_voice_audiobook(body)["job"])})

    @app.post("/api/voice/audiobook")
    def voice_audiobook(body: VoiceAudiobookBody):
        return op_voice_audiobook(body)

    def voice_job_record(job_id: str, expected: str | None = None):
        job = store.get_job(job_id)
        if job["type"] not in VOICE_JOB_TYPES or (expected is not None and job["type"] != expected):
            raise NotFound("voice job", job_id)
        return job

    @app.get("/api/voice/audiobook/{job_id}")
    def voice_audiobook_status(job_id: str):
        job = voice_job_record(job_id, "audiobook")
        result = job_result(job)
        if job.get("outputs") and "narration" in job["outputs"]:
            result["outputs"] = vp.audiobook_outputs_view(job["outputs"])
        return result

    @app.get("/api/voice/audiobook/{job_id}/download")
    def voice_audiobook_download(job_id: str, file: str = "final"):
        job = voice_job_record(job_id, "audiobook")
        outputs = job.get("outputs") or {}
        key = {"final": "final_file", "srt": "srt_file", "lrc": "lrc_file"}.get(file)
        if not key or not outputs.get(key):
            raise NotFound("file", file)
        path = _voice_studio_path(outputs[key])
        return FileResponse(path, filename=path.name)

    # ------------------------------------------------------------------- dub
    def op_voice_dub(body: VoiceDubBody) -> dict[str, Any]:
        if body.source_path:
            video_path = _resolve_source_path(body.source_path)
        elif body.video_asset_id:
            asset = store.get_asset(body.video_asset_id)
            if asset["kind"] != "video":
                raise engine.EngineError("not_video", f"asset {body.video_asset_id} is {asset['kind']}, not video")
            video_path = _asset_path(store, asset["file_path"])
        else:
            raise engine.EngineError("source_required", "give source_path or video_asset_id")
        target = _language_or_error(body.target_language, allow_auto=False)
        if not target:
            raise engine.EngineError("bad_language", "give target_language (e.g. 'es' or 'Spanish')")
        source = _language_or_error(body.source_language)
        # the dub's voice speaks the target language unless it says otherwise
        spec = dubbing_mod.voice_spec_for_language(_voice_spec(body.voice), target)
        voice_lab.validate_voice_spec(store, _tts_engines, spec)
        params = {
            "video_path": str(video_path), "target_language": target, "source_language": source,
            "glossary": body.glossary or {}, "voice": spec, "stt_engine_id": body.stt_engine_id,
            "title": body.title, "project_id": body.project,
        }
        # only a departure from the defaults goes into the params, which also key the job's work directory
        if not body.plan:
            params["plan"] = False
        if not body.qc:
            params["qc"] = False
        if body.qc_threshold is not None:
            params["qc_threshold"] = body.qc_threshold
        if body.translation_mode != "adapt":
            params["translation_mode"] = body.translation_mode
        if body.fit_mode != "audio":
            params["fit_mode"] = body.fit_mode
        job = queue.enqueue("dub", "cpu", params, project_id=body.project)
        return {"job": wait(job, body.wait_s)}

    @app.post("/api/agent/voice_dub")
    def agent_voice_dub(body: VoiceDubBody):
        return agent("voice_dub", f"{body.target_language}:{body.source_path or body.video_asset_id or ''}",
                     lambda: {"job": _voice_job_view(op_voice_dub(body)["job"])})

    @app.post("/api/voice/dub")
    def voice_dub(body: VoiceDubBody):
        return op_voice_dub(body)

    @app.get("/api/voice/dub/{job_id}")
    def voice_dub_status(job_id: str):
        return job_result(voice_job_record(job_id, "dub"))

    @app.get("/api/voice/dub/{job_id}/download")
    def voice_dub_download(job_id: str, file: str = "video"):
        job = voice_job_record(job_id, "dub")
        outputs = job.get("outputs") or {}
        key = {"video": "final_video", "subtitles": "subtitles"}.get(file)
        if not key or not outputs.get(key):
            raise NotFound("file", file)
        path = _voice_studio_path(outputs[key])
        return FileResponse(path, filename=path.name)

    def _dub_job(job_id: str) -> dict[str, Any]:
        job = voice_job_record(job_id)
        if job["type"] != "dub":
            raise engine.EngineError("not_dub_job", f"job {job_id} is a {job['type']} job, not a dub")
        return job

    def _dub_work_dir(job_id: str) -> Path:
        job = _dub_job(job_id)
        outputs = job.get("outputs") or {}
        if not outputs.get("work_dir"):
            raise engine.EngineError("job_not_done", "the dub job has not produced a work directory yet")
        return _voice_studio_path(outputs["work_dir"] + "/manifest.json").parent

    def op_voice_resegment(job_id: str, index: int, body: VoiceResegmentBody) -> dict[str, Any]:
        work_dir = _dub_work_dir(job_id)
        voice_spec = _voice_spec(body.voice) if body.voice else None
        if voice_spec:
            target = (dubbing_mod.load_manifest(work_dir).get("target_language") or None)
            voice_lab.validate_voice_spec(store, _tts_engines, dubbing_mod.voice_spec_for_language(voice_spec, target))
        return dubbing_mod.resynthesize_segment(store, backend, work_dir, index, new_text=body.text,
                                                voice_spec=voice_spec or None, remix=body.remix, job_id=job_id)

    @app.post("/api/voice/dub/{job_id}/segments/{index}/resynthesize")
    def voice_dub_resegment(job_id: str, index: int, body: VoiceResegmentBody):
        return op_voice_resegment(job_id, index, body)

    @app.post("/api/agent/voice_resynthesize_segment")
    def agent_voice_resegment(job_id: str, index: int, body: VoiceResegmentBody):
        def run():
            result = op_voice_resegment(job_id, index, body)
            seg = result["segment"]
            out = {"segment": {"index": seg.get("index"), "start_s": seg.get("start_s"), "end_s": seg.get("end_s"),
                               "source_text": engine._clip(seg.get("source_text"), 300),
                               "translated_text": engine._clip(seg.get("translated_text"), 300),
                               "engine_id": seg.get("engine_id")}}
            if result.get("asset_id"):
                out["asset_id"] = result["asset_id"]
            out["remixed"] = "final_video" in result
            return out
        return agent("voice_resynthesize_segment", f"{job_id}:{index}", run)

    @app.get("/api/agent/voice_dub_segments")
    def agent_voice_dub_segments(job_id: str, offset: int = 0, limit: int = 50):
        def run():
            job = _dub_job(job_id)
            if job["state"] != "done":
                raise engine.EngineError("job_not_done", f"the dub job is {job['state']}; poll voice_job first")
            return {"job_id": job_id, **dubbing_mod.dub_segments_view(job.get("outputs") or {}, offset, limit)}
        return agent("voice_dub_segments", f"{job_id}:{offset}", run)

    # ------------------------------------------------------------ voice jobs
    @app.get("/api/agent/voice_job")
    def agent_voice_job(job_id: str, wait_s: float = 0):
        def run():
            job = voice_job_record(job_id)
            if wait_s > 0:
                job = queue.wait_for(job_id, min(wait_s, MAX_WAIT_S))
            return _voice_job_view(job)
        return agent("voice_job", job_id, run)

    family_api.install_voice_tts(app, store, agent, _tts_engines)
    if queue.voice_only:
        def cancel_voice_job(job_id: str):
            voice_job_record(job_id)
            return queue.cancel(job_id)

        @app.post("/api/agent/studio_cancel_job")
        def agent_cancel_voice(job_id: str):
            return agent("studio_cancel_job", job_id, lambda: engine.job_view(cancel_voice_job(job_id)))

        @app.get("/api/jobs/{job_id}")
        def get_voice_job(job_id: str):
            return voice_job_record(job_id)

        app.post("/api/jobs/{job_id}/cancel")(cancel_voice_job)
    return _tts_engines, _stt_engines


def _sound_wav(sound: str, place: Optional[str], seconds: Optional[float], seed: int) -> tuple[bytes, str, str]:
    """A sound of the kit, by id or by what it is in words, as a file."""
    from . import sound_kit
    try:
        sid = sound if sound in sound_kit.KIT else sound_kit.find(sound) or sound_kit.find(sound, beds=True)
        if sid is None:
            raise sound_kit.SoundKitError("unknown_sound", f"no sound for '{sound}'; there are {', '.join(sound_kit.KIT)}")
        where = place or sound_kit.place_in(sound)
        return sound_kit.wav_bytes(sound_kit.render(sid, seconds, seed, where) * .9), sid, where
    except sound_kit.SoundKitError as exc:
        raise engine.EngineError(exc.code, exc.message) from None


def _layer_shot_job(store: Store, job: dict[str, Any], progress: Any) -> dict[str, Any]:
    """The `layer_shot` job: a shot drawn from pictures of the library, on the processor."""
    from . import layer_shots
    try:
        asset = layer_shots.make_asset(store, job["project_id"], job["params"]["shot"], (job["params"].get("name") or "Layer shot")[:100], ["clip", "layers"],
                                       on_progress=lambda f: progress(f, "drawing the shot"))
    except layer_shots.LayerShotError as exc:
        raise engine.EngineError(exc.code, exc.message) from None
    return {"asset_id": asset["id"], "asset_ids": [asset["id"]], "duration_s": asset["duration_s"]}


def create_app(data_dir: Path, static_dir: Optional[Path] = None, port: int = 8815, demo: bool = False,
               *, resume_pending: bool = True, start_workers: bool = True, url_prefix: str = '',
               voice_provider=None, voice_only: bool = False, external_voice_jobs: bool = False) -> FastAPI:
    data_dir = Path(data_dir)
    connection_owner = "voice" if voice_only else "generation" if external_voice_jobs else None
    store = Store(data_dir, connection_owner=connection_owner, voice_provider=voice_provider)
    backend = Backend(data_dir, demo=demo)
    # one GPU worker for the main ComfyUI plus one per render-pool server
    # the family: events for the hub, notices when a production needs the person, the hub's GPU lease (family_api.install below)
    family_settings = FamilySettings(data_dir)
    job_events = jobevents.JobEvents(store, family.emit, base_url=lambda: f"http://127.0.0.1:{port}{url_prefix}",
                                     notifier=jobevents.Notifier(store, family_settings))
    @contextlib.contextmanager
    def gpu_guard(job):
        if job["type"] == "generate_image" and job["params"].get("template") == portrait.TEMPLATE:
            # This worker acquires the assigned GPU directly. It never uses the render server.
            yield None
            return
        with contextlib.ExitStack() as stack:
            params = job["params"]
            template = params.get("template")
            if job["type"] == "edit_image" and params.get("operation") in ("reuse", "vary"):
                template = (store.get_asset(params["asset_id"]).get("recipe") or {}).get("template")
            profile = template_engines.template_profile(template) if template else None
            template_engines.require_character_profile(template, profile)
            cold_profile = profile and profile["state"] in ("down", "starting")
            if profile:
                if not cold_profile and profile["state"] != "ready":
                    raise template_engines.unavailable(template, profile)
                stack.enter_context(template_engines.bind_profile(backend, profile))
            card = backend.comfy_gpu()

            def take(lock):
                if not lock.acquire(blocking=False):
                    raise WaitingForResources("another render is using this GPU or render server")
                stack.callback(lock.release)

            take(backend.render_lock())
            if card is not None:
                take(backend.render_lock(card))
            try:
                held = None
                if cold_profile or card is not None or backend.cold_local_comfy():
                    service_port = backend.worker_comfy_port()
                    held = stack.enter_context(gpu_lease.hold(
                        job, backend.vram_estimates_mb, on_gpu=job_events.set_gpu, gpu=card,
                        service=profile["id"] if profile else (f"comfyui@{service_port}" if service_port is not None else None),
                        resident_mb=backend.comfy_resident_mb(card) if card is not None else 0,
                        resolve_template_class=lambda name: comfy_driver.load_template(
                            name, store.data_dir)[1].get("vram_class"),
                        resolve_image_engine=lambda: engine.resolve_image_engine(engine._object_info(backend), "auto"),
                    ))
                    granted = getattr(held, "gpu", None)
                    backend.bind_lease_gpu(granted, getattr(held, "lease_id", None))
                    if granted is not None and card is None:
                        take(backend.render_lock(granted))
                    if cold_profile:
                        current = template_engines.start_profile(template, profile, granted, getattr(held, "lease_id", None))
                        stack.enter_context(template_engines.bind_profile(backend, current))
                yield held
            finally:
                backend.bind_lease_gpu(None)
    queue = JobQueue(store, gpu_targets=[] if voice_only else [None, *backend.render_pool()], bind=backend.bind_comfy,
                     target_ready=backend.pool_server_ready, accepts=backend.accepts_job, events=job_events,
                     gpu_guard=None if demo or voice_only else gpu_guard,
                     voice_only=voice_only, external_voice_jobs=external_voice_jobs)
    def generate_job(job, progress):
        if job["params"].get("template") == portrait.TEMPLATE:
            return portrait.render(store, job, progress, _asset_path, job_events.set_gpu)
        return engine.generate_image(store, backend, job, progress, vision_provider=vision_for_qa)

    queue.register("download_voice", lambda job, p: _download_voice_job(store, job, p))
    queue.register("audiobook", lambda job, p: vp.audiobook_job(store, backend, job, p))
    queue.register("dub", lambda job, p: dubbing_mod.dub_job(store, backend, job, p))
    queue.register("install_voice_engine", lambda job, p: _install_voice_engine_job(job, p))
    if not voice_only:
        queue.register("generate_image", generate_job)
        queue.register("edit_image", lambda job, p: engine.edit_image(store, backend, job, p, vision_provider=vision_for_qa))
        queue.register("animate", lambda job, p: engine.animate_image(store, backend, job, p))
        queue.register("compose_song", lambda job, p: engine.compose_song(store, backend, job, p))
        queue.register("render_timeline", lambda job, p: engine.render_timeline_job(store, backend, job, p))
        queue.register("download_media", lambda job, p: media_download.download_job(store, job, p))
        queue.register("reframe", lambda job, p: engine.reframe_job(store, job, p))
        queue.register("qr_video", lambda job, p: qr_video.render_job(store, job, p))
        queue.register("qr_verify", lambda job, p: qr_video.verify_job(store, job, p))
        queue.register("interpolate", lambda job, p: interpolate_mod.run(store, job, p))
        queue.register("retake", lambda job, p: engine.retake_job(store, backend, job, p))
        queue.register("clip_upscale", lambda job, p: clip_upscale.run(store, backend, job, p))
        queue.register("clip_edit", lambda job, p: engine.clip_edit_job(store, backend, job, p))
        queue.register("graphic_render", lambda job, p: graphic_shots.render_job(store, job, p))
        queue.register("layer_shot", lambda job, p: _layer_shot_job(store, job, p))
        queue.register("manim_render", lambda job, p: manim_mod.render_job(store, job, p, chat=_manim_chat()))
        queue.register("install_manim_engine", lambda job, p: manim_mod.install_job(store, job, p))
        queue.register("promo_render", lambda job, p: promo_mod.render_job(store, job, p, chat=_manim_chat()))
        queue.register("website_walkthrough", lambda job, p: walkthrough_mod.render_job(store, job, p))

        def _stems_job(job: dict[str, Any], progress) -> dict[str, Any]:
            from . import stems as stems_mod
            p = job["params"]
            try:
                out = stems_mod.separate(store, p["asset_id"], backend.launcher.comfy_install()[1], progress,
                                         device=p.get("device"), force=bool(p.get("force")))
            except stems_mod.StemsError as exc:
                raise engine.EngineError(exc.code, exc.message) from None
            return {**out, "asset_ids": list(out["stems"].values())}

        queue.register("stems", _stems_job)
        # production/QA handlers are registered below, next to the operations
        # they queue sub-jobs through; the workers start at the end of create_app

    shutdown_steps = None

    def shutdown() -> None:
        """Stop what the app started: the job workers first (nothing may be mid-call on the link's loop), then Hoard Link's
        background event loop. Idempotent; called when the server shuts down and by whoever built the app without one."""
        nonlocal shutdown_steps
        if shutdown_steps is None:
            from .db import close_all
            shutdown_steps = [queue.stop, job_events.notifier.close, backend.close,
                              lambda: close_all(data_dir, owner=connection_owner)]
        while shutdown_steps:
            shutdown_steps[0]()
            shutdown_steps.pop(0)

    async def retry_shutdown():
        await asyncio.to_thread(shutdown)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        await asyncio.to_thread(shutdown)  # joins threads: keep it off the event loop

    app = FastAPI(title="Prospero's Hoard", version=__version__, lifespan=lifespan)
    # strict_ports keeps the old rule: a Host that names a port must be this app's; PROSPERO_ALLOWED_HOSTS adds LAN / tailnet names.
    install_guard(app, port_getter=lambda: port, allowed_env="PROSPERO_ALLOWED_HOSTS", strict_ports=True)
    app.add_middleware(BodyLimitMiddleware, url_prefix=url_prefix)
    app.state.store = store
    app.state.backend = backend
    app.state.queue = queue
    app.state.shutdown = shutdown
    app.state.retry_shutdown = retry_shutdown

    async def _any_error(request: Request, exc: Exception):
        status, payload = error_payload(exc)
        if status >= 500:
            logger.error("unhandled error on %s", request.url.path, exc_info=exc)
        return JSONResponse(payload, status_code=status)

    # Registered per class (not for bare Exception, which Starlette routes to
    # its server-error middleware and re-raises): every failure a handler can
    # hit becomes {"error", "message"} JSON.
    for exc_type in (shot_review_mod.ShotReviewError, style_profiles_mod.StyleProfileError,
                     HoardLinkError, ValueError, LookupError, RuntimeError, OSError, TypeError, AttributeError,
                     ArithmeticError, AssertionError, sqlite3.Error, subprocess.SubprocessError):
        app.add_exception_handler(exc_type, _any_error)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(request: Request, exc: RequestValidationError):  # noqa: ARG001
        parts = []
        for err in exc.errors()[:5]:
            loc = ".".join(str(x) for x in err.get("loc", []) if x not in ("body", "query"))
            parts.append(f"{loc}: {err.get('msg')}")
        return JSONResponse({"error": "invalid_arguments", "message": "; ".join(parts) or "invalid request"}, status_code=422)

    def agent(tool: str, args_summary: str, fn: Callable[[], Any]) -> Any:
        """Run an agent operation and record it in `agent_calls` (the
        'What the assistant did' view), including failures."""
        start = time.monotonic()
        try:
            result = fn()
        except Exception as exc:
            _, payload = error_payload(exc)
            store.record_agent_call(tool, args_summary, (time.monotonic() - start) * 1000, ok=False,
                                    error=f"{payload['error']}: {payload['message']}")
            raise
        store.record_agent_call(tool, args_summary, (time.monotonic() - start) * 1000, ok=True)
        return result

    def wait(job: dict[str, Any], wait_s: float) -> dict[str, Any]:
        if wait_s and wait_s > 0:
            return queue.wait_for(job["id"], min(float(wait_s), MAX_WAIT_S))
        return job

    def job_result(job: dict[str, Any]) -> dict[str, Any]:
        view = engine.job_view(job)
        if job["state"] == "done" and view.get("asset_ids"):
            receipt = (job.get("outputs") or {}).get("regional_receipt")
            if receipt:
                asset_id = view["asset_ids"][0]
                view["receipt"] = dict(receipt)
                try:
                    asset = store.get_asset(asset_id)
                except NotFound:
                    view["assets"] = []
                else:
                    view["assets"] = [engine.asset_view(asset)]
                    view["receipt"]["mask_url"] = f"{url_prefix}/api/assets/{asset_id}/regional-mask"
            else:
                view["assets"] = [engine.asset_view(store.get_asset(a)) for a in view["asset_ids"][:8]]
        if job["state"] == "done" and job["type"] == "dub" and (job.get("outputs") or {}).get("segments"):
            view["result"] = dubbing_mod.agent_result(job["outputs"])  # the line table with plan and QC
        return view

    _tts_engines, _stt_engines = _install_voice_routes(app, store, backend, queue, agent, wait, job_result)

    @app.get("/api/assets/{asset_id}/file")
    def asset_file(asset_id: str, download: bool = False):
        asset = store.get_asset(asset_id)
        if voice_only and not is_voice_asset(asset["kind"], asset["recipe"]):
            raise NotFound("voice asset", asset_id)
        path = _asset_path(store, asset["file_path"])
        filename = _download_name(asset, path) if download else None
        return FileResponse(path, media_type=asset.get("mime") or mimetypes.guess_type(path.name)[0], filename=filename)

    if voice_only:
        from types import SimpleNamespace

        app.state.resume_held_jobs = queue.resume_held

        family_api.install_agent_contract(app, SimpleNamespace(
            store=store, backend=backend, error_payload=error_payload, mcp_source=Path(__file__).with_name("mcp_server.py")))
        if start_workers:
            queue.start(resume_pending=resume_pending)
        return app

    # ---------------------------------------------------------- operations
    # shared by the agent endpoints (compact) and the UI endpoints (full)

    def op_generate(project: str, body: GenerateImageBody) -> dict[str, Any]:
        proj = store.get_project(project)
        if body.engine == "krea2":
            if body.template and body.template != engine.KREA_TEMPLATE:
                raise engine.EngineError("conflicting_engine", "Choose either Krea 2 Turbo or another template.")
            body = body.model_copy(update={"template": engine.KREA_TEMPLATE})
        if body.template == engine.KREA_TEMPLATE:
            if (body.consistent or body.use_character_reference or body.reference_asset_id or body.reference_asset_ids
                    or body.strength is not None or body.negative or body.model or body.checkpoint or body.template_params
                    or body.engine not in (None, "auto", "krea2")):
                raise engine.EngineError("krea_text_only", "Krea 2 Turbo uses text only and fixed weights. Remove "
                                         "references, negative prompt, model overrides and template parameters.")
        if body.template == portrait.TEMPLATE or (body.template == "auto_sing"
                and (body.template_params or {}).get("sing_engine") == "flashhead"):
            if demo:
                raise engine.EngineError("portrait_demo", "FlashHead Lite requires the generation module outside demo mode")
            params = portrait.params(store, project, body)
            job = queue.enqueue("generate_image", "gpu", params, project_id=project)
            return {"job": wait(job, body.wait_s), "final_prompt": "", "negative_prompt": "",
                    "matched_characters": [], "unknown_mentions": [], "template": portrait.TEMPLATE,
                    "engine": "flashhead", "seed": params["seed"]}
        composition = None
        if body.composition_asset_id:
            composition = spatial.load(store, body.composition_asset_id)
            compiled = spatial.compile_prompt(composition["document"])
            refs = list(dict.fromkeys(compiled["reference_asset_ids"] + (body.reference_asset_ids or []) + ([body.reference_asset_id] if body.reference_asset_id else [])))
            # Numbered references in the compiled caption must retain their order.
            body = body.model_copy(update={"prompt": "\n".join(x for x in (compiled["prompt"], body.prompt) if x),
                                           "width": composition["document"]["width"], "height": composition["document"]["height"],
                                           "reference_asset_ids": refs, "reference_asset_id": refs[0] if refs else None})
        if body.camera:
            is_clip = any(k in (body.template or "") for k in ("wan", "svd", "clip", "animate", "s2v", "ltx"))
            terms = cinema.camera_prompt(body.camera, video=is_clip)
            if terms:
                body = body.model_copy(update={"prompt": f"{body.prompt.rstrip(' .,')}, {terms}", "camera": None})
        if body.template == character_keys.TEMPLATE:
            character_keys.validate(store, project, body.template_params or {}, body.reference_asset_ids or [])
        profile = template_engines.template_profile(body.template) if body.template and not demo else None
        if not demo:
            template_engines.require_character_profile(body.template, profile)
        if profile:
            if profile["state"] not in ("ready", "down", "starting"):
                raise template_engines.unavailable(body.template, profile)
            object_info = _preflight_object_info(profile)[0]
        else:
            object_info = engine._object_info(backend, autostart=True)  # legacy backend autostart
        # an edit needs the engine's edit model (Kontext for Flux), not only its txt2img one
        is_edit_call = bool(body.consistent or body.reference_asset_id or any(body.reference_asset_ids or []))
        image_op = "edit" if is_edit_call else "txt2img"
        wanted_engine = engine.preferred_engine(store, project, None if body.template else body.style,
                                                body.engine or proj.get("image_engine"), object_info or {}, image_op)
        engine_name = engine.resolve_image_engine(object_info, wanted_engine, image_op)
        if body.template == "auto_clip":
            from .video_engines import catalog as video_catalog
            ready = video_catalog(backend, object_info)
            # a production's clip: the best video model installed (motion
            # transfer when the call brings a driving video)
            if body.driving_asset_id and not engine.animate2_installed(object_info or {}):
                raise engine.EngineError("animate_missing", "motion transfer needs Wan Animate 2; install it or disconnect the motion guide")
            selected = "animate" if body.driving_asset_id else ready["auto_resolves_to"]
            if not selected:
                raise engine.EngineError("video_model_missing", "No complete Wan video model is available. Check the video node's model list for missing files.")
            body = body.model_copy(update={"template": {"animate": "wan_animate2", "wan14b": "wan22_i2v_14b", "wan": "wan22_ti2v"}[selected]})
            if body.template != "wan_animate2":
                params = {k: v for k, v in (body.template_params or {}).items() if k in ("seconds", "length", "lightning")}
                if body.template == "wan22_ti2v":
                    params.pop("lightning", None)      # the small model has no 4-step version
                    if "seconds" in params:
                        params["length"] = int(round(float(params.pop("seconds")) * 24)) + 1
                body = body.model_copy(update={"driving_asset_id": None, "driving_start_s": None,
                                               "template_params": params or None})
                if body.template == "wan22_ti2v" and body.width and body.height:      # it works in steps of 32
                    body = body.model_copy(update={"width": body.width // 32 * 32, "height": body.height // 32 * 32})
        if body.template == "auto_sing":
            # lip sync: InfiniteTalk for long lines when installed, else S2V
            body = body.model_copy(update={"template": engine.sing_template(object_info or {}, float(body.audio_seconds or 0),
                                                                            (body.template_params or {}).get("sing_engine")),
                                           "template_params": None})
        if body.end_asset_id and body.template in ("auto_clip", "wan22_i2v_14b", "wan22_ti2v"):
            if engine.flf_installed(object_info or {}):
                body = body.model_copy(update={"template": "wan22_flf2v", "driving_asset_id": None, "driving_start_s": None})
            elif body.end_optional:
                body = body.model_copy(update={"end_asset_id": None})
            else:
                raise engine.EngineError("no_flf", "a clip that ends on a given frame needs Wan 2.2 14B image-to-video "
                                                   "(both experts and the 4-step LoRAs) in ComfyUI")
        extra_refs = [r for r in (body.reference_asset_ids or []) if r]
        available_loras = comfy_driver.lora_choices(object_info) if object_info else None
        adapter_route = False
        kontext: Optional[dict[str, Any]] = None
        if body.consistent:
            kontext = engine.build_kontext_instruction(store, project, body.prompt, engine=engine_name,
                                                       extra_count=len(extra_refs))
            if not (body.reference_asset_id or kontext["reference_asset_id"]) and kontext["reference_asset_ids"]:
                # only places/objects have images: no character to keep,
                # so it is an ordinary render that reads their references
                kontext = None
        if kontext is not None and body.prefer_adapter and body.use_adapters and not body.template \
                and not kontext["reference_asset_ids"]:
            txt_template = engine.ENGINE_TEMPLATES[engine_name]["txt2img"]
            names = kontext["matched_characters"]
            if names:
                probe = charkit.resolve_adapters(store, project, names, [], comfy_driver.template_arch(txt_template),
                                                 available_loras)
                adapter_route = len(probe["used"]) == len(names)
        if kontext is not None and not adapter_route:
            # "Cast -> Reference sheet": route through an edit template with
            # the canonical reference as input (image_1, for Qwen) and the
            # scene as the instruction, instead of a fresh txt2img; other
            # mentioned characters, places and props with an image follow
            # the caller's own references, numbered in the instruction.
            primary = body.reference_asset_id or kontext["reference_asset_id"]
            if not primary:
                raise engine.EngineError(
                    "consistent_needs_reference",
                    "consistent=true needs a canonical reference: mention a cast member with a canonical "
                    "reference image (studio_cast update canonical_asset_id), or pass reference_asset_id",
                )
            all_refs = [primary] + [r for r in extra_refs if r != primary]
            all_refs += [r for r in kontext["reference_asset_ids"] if r not in all_refs][:max(0, 10 - len(all_refs))]
            composed = {"positive_prompt": kontext["instruction"],
                        "negative_prompt": ", ".join(x for x in (body.negative, kontext.get("negative_extra")) if x),
                        "style": None,
                       "style_defaults": {}, "matched_characters": kontext["matched_characters"],
                       "matched_elements": kontext["matched_elements"],
                       "unknown_mentions": kontext["unknown_mentions"], "reference_asset_id": primary}
            template = body.template or engine.ENGINE_TEMPLATES[engine_name]["edit"]
        else:
            composed = engine.compose_prompt(store, project, body.prompt, body.negative, body.style)
            reference = body.reference_asset_id
            if not reference and body.use_character_reference:
                reference = composed["reference_asset_id"]
            all_refs = extra_refs or ([reference] if reference else [])
            if all_refs and not is_edit_call:
                # a cast member's own reference makes this an edit: it needs the edit model too
                engine_name = engine.resolve_image_engine(object_info, body.engine or proj.get("image_engine"), "edit")
            added = engine.add_element_references(composed, all_refs, engine_name, body.template,
                                                  body.use_element_references)
            all_refs = all_refs + [r["asset_id"] for r in added]
            template = body.template or engine.ENGINE_TEMPLATES[engine_name]["edit" if all_refs else "txt2img"]
        if template == character_keys.TEMPLATE:
            character_keys.validate(store, project, body.template_params or {}, all_refs)
        reference = all_refs[0] if all_refs else None
        strength = body.strength
        if template in ("qwen21_edit", "qwen21_turbo_edit", "klein_edit", "flux_kontext_edit"):
            # these edits read the references through the text encoder and
            # sample a fresh latent: a partial denoise only turns the empty
            # canvas into noise, so an img2img strength never applies here
            strength = None
        width, height = body.width, body.height
        if body.aspect and not (width and height):
            if body.aspect not in engine.ASPECT_SIZES:
                raise engine.EngineError("bad_aspect", f"aspect must be one of {', '.join(engine.ASPECT_SIZES)}")
            width, height = engine.ASPECT_SIZES[body.aspect]
        for name, value, lo, hi in (("width", width, 256, 2048), ("height", height, 256, 2048), ("steps", body.steps, 1, 150),
                                    ("count", body.count, 1, 8)):
            if value is not None and not lo <= value <= hi:
                raise engine.EngineError("bad_parameter", f"{name} must be between {lo} and {hi}")
        if body.cfg is not None and not 0 <= body.cfg <= 30:
            raise engine.EngineError("bad_parameter", "cfg must be between 0 and 30")
        if body.strength is not None and not 0 < body.strength <= 1:
            raise engine.EngineError("bad_parameter", "strength must be between 0 and 1")
        for ref_id in all_refs:
            ref = store.get_asset(ref_id)
            if ref["kind"] != "image":
                raise engine.EngineError("reference_not_image", f"reference {ref_id} is {ref['kind']}, not an image")
        try:
            comfy_driver.load_template(template, store.data_dir)
        except comfy_driver.WorkflowError as exc:
            raise engine.EngineError("unknown_template", str(exc)) from None
        adapters = {"loras": [], "triggers": [], "used": [], "notes": []}
        if body.use_adapters:
            try:
                _, tspec = comfy_driver.load_template(template, store.data_dir)
            except comfy_driver.WorkflowError:
                tspec = {}
            adapters = charkit.resolve_adapters(store, project, composed["matched_characters"], body.characters or [],
                                                comfy_driver.template_arch(template, tspec), available_loras)
            if adapters["triggers"]:
                composed["positive_prompt"] = charkit.with_triggers(composed["positive_prompt"], adapters["triggers"])
        seed = body.seed if body.seed is not None else engine.random_seed()
        template_family = engine.engine_family(engine.TEMPLATE_TO_ENGINE.get(template))
        params = {
            "prompt": body.prompt, "positive_prompt": composed["positive_prompt"], "negative_prompt": composed["negative_prompt"],
            "width": width, "height": height, "steps": body.steps, "cfg": body.cfg, "sampler": body.sampler,
            "scheduler": body.scheduler, "seed": seed, "count": body.count, "reference_asset_id": reference,
            "reference_asset_ids": all_refs or None,
            "strength": strength, "template": template,
            "checkpoint": body.checkpoint or (body.model if template_family not in ("qwen21", "moss") else None),
            **({"unet_name": body.model} if body.model and template_family in ("qwen21", "moss") else {}),
            "style": composed["style"], "style_defaults": composed["style_defaults"],
            "matched_characters": composed["matched_characters"],
            **({"matched_elements": composed["matched_elements"]} if composed.get("matched_elements") else {}),
            **({"loras": adapters["loras"]} if adapters["loras"] else {}),
            **({"composition_asset_id": body.composition_asset_id} if composition else {}),
            **({"name": body.name} if body.name else {}),
        }
        if body.audio_asset_id:
            if store.get_asset(body.audio_asset_id)["kind"] not in ("audio", "video"):
                raise engine.EngineError("audio_not_audio", "audio_asset_id must be a song or a sound")
            longest = 90 if template == "wan21_infinitetalk" else 20
            if body.audio_seconds is not None and not 0.5 <= float(body.audio_seconds) <= longest:
                raise engine.EngineError("bad_parameter", f"audio_seconds must be between 0.5 and {longest} for {template}")
            params["audio_asset_id"] = body.audio_asset_id
            params["audio_start_s"] = max(0.0, float(body.audio_start_s or 0))
            if body.audio_seconds:
                params["audio_seconds"] = float(body.audio_seconds)
        if body.end_asset_id:
            if store.get_asset(body.end_asset_id)["kind"] != "image":
                raise engine.EngineError("end_not_image", "end_asset_id must be an image (the frame the clip ends on)")
            params["end_asset_id"] = body.end_asset_id
        if body.driving_asset_id:
            if store.get_asset(body.driving_asset_id)["kind"] != "video":
                raise engine.EngineError("driving_not_video", "driving_asset_id must be a video (the motion to copy)")
            params["driving_asset_id"] = body.driving_asset_id
            params["driving_start_s"] = max(0.0, float(body.driving_start_s or 0))
        if body.template_params:
            # a template's own knobs (pose_prompt, seconds, lightning...): only
            # the ones its map names, never the core keys set above
            _, tspec = comfy_driver.load_template(template, store.data_dir)
            allowed = set(tspec.get("map") or {}) - {"positive_prompt", "negative_prompt", "seed", "width", "height"}
            if tspec.get("depth_image_node"):
                allowed.add("object_asset_ids")
            if template == "qwen21_depth":
                allowed.add("draft_grip")
            if tspec.get("character_sheet_anchor"):
                allowed.update(character_keys.PARAMS)
            unknown = sorted(set(body.template_params) - allowed)
            if unknown:
                raise engine.EngineError("bad_parameter", f"template '{template}' has no {', '.join(unknown)} "
                                                          f"(it takes {', '.join(sorted(allowed)) or 'nothing extra'})")
            params.update(body.template_params)
        if template == engine.KREA_TEMPLATE:
            engine_name = "krea2"
            engine.validate_krea(params, comfy_driver.load_template(template)[1])
            missing = engine.krea_missing(object_info or {})
            if missing:
                raise engine.EngineError("krea_missing", "Krea 2 Turbo requires " + ", ".join(missing))
        job = queue.enqueue("generate_image", "gpu", params, project_id=project)
        job = wait(job, body.wait_s)
        return {"job": job, "final_prompt": composed["positive_prompt"], "negative_prompt": composed["negative_prompt"],
                "matched_characters": composed["matched_characters"], "unknown_mentions": composed["unknown_mentions"],
                **({"matched_elements": composed["matched_elements"]} if composed.get("matched_elements") else {}),
                "template": template, "engine": engine_name, "seed": seed,
                **({"adapters": adapters["used"]} if adapters["used"] else {}),
                **({"adapter_notes": adapters["notes"]} if adapters["notes"] else {}),
                **({"route": "adapter"} if adapter_route else {})}

    def op_edit(body: EditImageBody) -> dict[str, Any]:
        asset = store.get_asset(body.asset_id)
        if asset["kind"] != "image":
            raise engine.EngineError("not_an_image", f"asset {body.asset_id} is {asset['kind']}; edits need an image")
        ops = ("img2img", "inpaint", "hires", "vary", "reuse", "upscale", "remove_background", "pose_map", "depth_map")
        if body.operation not in ops:
            raise engine.EngineError("bad_operation", f"operation must be one of {', '.join(ops)}")
        if body.operation == "inpaint" and not body.mask_asset_id:
            raise engine.EngineError("mask_required", "inpaint needs mask_asset_id (white = repaint)")
        if body.operation == "hires" and (asset.get("recipe") or {}).get("template") != "sdxl_txt2img":
            raise engine.EngineError("hires_needs_recipe", "upscale re-runs an SDXL txt2img recipe at a higher resolution; "
                                                           f"asset {asset['id']} was not made that way (use img2img instead)")
        if body.operation in ("vary", "reuse") and (asset.get("recipe") or {}).get("regional_edit"):
            raise engine.EngineError("regional_recipe", "Replay with studio_regional_edit / Repite con studio_regional_edit")
        if body.operation in ("vary", "reuse") and (asset.get("recipe") or {}).get("backend") != "comfyui":
            raise engine.EngineError("not_reproducible", f"asset {asset['id']} was not generated on ComfyUI, so it has no recipe to re-run; use img2img")
        if body.operation == "upscale":
            engine.check_upscale_request(store, asset, body.scale)
        if not 1 <= body.count <= 8:
            raise engine.EngineError("bad_parameter", "count must be between 1 and 8")
        job = queue.enqueue("edit_image", "gpu", body.model_dump(exclude={"wait_s"}), project_id=asset["project_id"])
        return {"job": wait(job, body.wait_s)}

    def op_compose(project: str, body: ComposeSongBody) -> dict[str, Any]:
        store.get_project(project)
        if not body.tags.strip():
            raise engine.EngineError("empty_tags", "tags describe the sound (genre, mood, instruments, vocal style)")
        if not body.lyrics.strip():
            raise engine.EngineError("empty_lyrics", "lyrics are required (use [Section] tags in English)")
        if not 40 <= body.bpm <= 220:
            raise engine.EngineError("bad_parameter", "bpm must be between 40 and 220")
        if not 4 <= body.duration <= 240:
            raise engine.EngineError("bad_parameter", "duration must be between 4 and 240 seconds")
        if not 1 <= body.count <= 4:
            raise engine.EngineError("bad_parameter", "count must be between 1 and 4")
        job = queue.enqueue("compose_song", "gpu", body.model_dump(exclude={"wait_s"}), project_id=project)
        return {"job": wait(job, body.wait_s)}

    def _wan_installed() -> bool:
        try:
            info = engine.object_info_live_or_cached(backend)
        except Exception:  # noqa: BLE001 - nothing known yet: let the render say what is missing
            return True
        return "Wan22ImageToVideoLatent" in info and engine._has_model_file(info, "UNETLoader", "unet_name", "wan")

    def op_animate(body: AnimateBody) -> dict[str, Any]:
        asset = store.get_asset(body.asset_id)
        project_id = body.project_id or asset["project_id"]
        store.get_project(project_id)
        if asset["kind"] != "image":
            raise engine.EngineError("not_an_image", f"asset {body.asset_id} is {asset['kind']}; animate needs an image")
        if body.engine not in ("auto", "wan", "wan14b", "animate", "svd"):
            raise ValueError("engine is auto, wan14b, wan, animate or svd")
        try:
            info = engine.object_info_live_or_cached(backend)
        except Exception:  # noqa: BLE001
            info = {}
        if body.engine == "auto" and not body.driving_asset_id and info:
            from .video_engines import catalog as video_catalog
            selected = video_catalog(backend, info)["auto_resolves_to"]
            if not selected:
                raise engine.EngineError("video_model_missing", "No complete Wan video model is available. Check the video node's model list for missing files.")
            body = body.model_copy(update={"engine": selected})
        if body.engine == "animate" or (body.engine == "auto" and body.driving_asset_id):
            if not body.driving_asset_id:
                raise engine.EngineError("driving_video_required", "animate copies the motion of a video: pass driving_asset_id")
            if info and not engine.animate2_installed(info):
                raise engine.EngineError("animate_missing", "Wan Animate 2 is not installed in ComfyUI "
                                                            "(wan_animate_2_distill_int8_convrot.safetensors + clip_vision_h)")
            prompt = (body.prompt or "").strip()
            if not prompt.lower().startswith("character appearance"):
                prompt = ("Character appearance description: the character in the reference image, same design and colours. "
                          f"Background description: {prompt or 'the same place as the reference image'}.")
            res = op_generate(project_id, GenerateImageBody(
                prompt=prompt, template="wan_animate2", reference_asset_id=asset["id"], seed=body.seed, count=1,
                driving_asset_id=body.driving_asset_id, driving_start_s=body.driving_start_s,
                template_params={"pose_prompt": body.pose_prompt or "a person dancing",
                                 # Animate runs at 24 fps: N seconds = 24N+1 frames (at most ~5 s)
                                 **({"length": min(121, int(round(body.seconds * 24)) + 1)} if body.seconds else {})},
                wait_s=body.wait_s))
            return {"job": res["job"], "engine": "animate"}
        if body.engine == "wan14b" or (body.engine == "auto" and info and engine.wan14b_installed(info)):
            res = op_generate(project_id, GenerateImageBody(
                prompt=(body.prompt or "natural motion, the camera slowly orbits around the subject").strip(),
                template="wan22_i2v_14b", reference_asset_id=asset["id"], seed=body.seed, count=1,
                template_params={"seconds": body.seconds} if body.seconds else None, wait_s=body.wait_s))
            return {"job": res["job"], "engine": "wan14b"}
        if body.engine == "wan" or (body.engine == "auto" and _wan_installed()):
            res = op_generate(project_id, GenerateImageBody(
                prompt=(body.prompt or "subtle natural motion, gentle camera push-in").strip(), template="wan22_ti2v",
                reference_asset_id=asset["id"], seed=body.seed, count=1,
                template_params={"length": int(round(body.seconds * 24)) + 1} if body.seconds else None,
                wait_s=body.wait_s))
            return {"job": res["job"], "engine": "wan"}
        job = queue.enqueue("animate", "gpu", body.model_dump(exclude={"wait_s", "engine", "prompt", "project_id"}), project_id=project_id)
        return {"job": wait(job, body.wait_s), "engine": "svd"}

    def op_render(body: RenderBody) -> dict[str, Any]:
        tl = store.get_timeline(body.timeline_id)
        if body.quality not in ("preview", "final"):
            raise engine.EngineError("bad_quality", "quality must be 'preview' or 'final'")
        params: dict[str, Any] = {"timeline_id": body.timeline_id, "quality": body.quality}
        window = engine.render_range(tl, body.range)
        if window:
            params["range"] = window
        job = queue.enqueue("render_timeline", "cpu", params, project_id=tl["project_id"])
        return {"job": wait(job, body.wait_s)}

    def op_timeline(project: str, body: TimelineBody) -> dict[str, Any]:
        if body.action == "auto":
            return engine.timeline_auto(store, project, body.song_asset_id, body.asset_ids, body.board_id,
                                        body.aspect, body.lyrics_asset_id, body.options)
        if not body.timeline_id:
            raise engine.EngineError("timeline_required", f"action '{body.action}' needs timeline_id")
        tl = store.get_timeline(body.timeline_id)
        if tl["project_id"] != project:
            raise engine.EngineError("wrong_project", f"timeline {body.timeline_id} belongs to another project")
        if body.action == "get":
            return tl
        if body.action == "update":
            return engine.update_timeline(store, body.timeline_id, body.patch)
        raise engine.EngineError("bad_action", f"unknown timeline action '{body.action}'; use auto, get or update")

    def op_design(project: str, body: DesignBody) -> dict[str, Any]:
        fields = dict(body.fields)
        if body.image_asset_id:
            main = "cover_image" if "cover_image" in design_templates.TEMPLATE_FIELDS.get(body.template, {}) else "image"
            fields.setdefault(main, body.image_asset_id)
        return engine.render_design(store, project, body.template, fields, body.variant,
                                    print_mode=bool(body.options.get("print")))

    def op_cast(project: str, body: CastBody) -> Any:
        store.get_project(project)
        if body.kind not in ("character", "location", "prop", "group"):
            raise engine.EngineError("bad_kind", "kind must be 'character', 'location', 'prop' or 'group'")
        if body.kind in ("location", "prop"):
            # places and objects are cast entries too (@mention, look,
            # reference image): a character row with its element set
            body = body.model_copy(update={"kind": "character",
                                           "fields": {**body.fields, **({"element": body.kind} if body.action == "create" else {})}})
        if body.action == "list":
            return {"characters": store.list_characters(project), "groups": store.list_groups(project)}
        if body.action == "deleted":
            return {"characters": store.list_characters(project, deleted=True), "groups": []}
        if body.action in ("delete", "restore"):
            if not body.id:
                raise engine.EngineError("id_required", f"{body.action} needs the {body.kind}'s id")
            target = store.get_group(body.id) if body.kind == "group" else store.get_character(body.id)
            if target["project_id"] != project:
                raise engine.EngineError("wrong_project", f"{body.kind} {body.id} belongs to another project")
            if body.kind == "group":
                if body.action == "restore":
                    raise engine.EngineError("bad_action", "a deleted group cannot be restored; make it again")
                store.delete_group(body.id)
                return {"deleted": body.id, "name": target["name"]}
            if body.action == "restore":
                return store.restore_character(body.id)
            users = productions_mod.productions_led_by(store.data_dir, body.id)
            if users and not body.force:
                raise engine.EngineError("in_use", f"{target['name']} is the lead of {', '.join(users)}, which has not "
                                                   "finished. Deleting it anyway is safe: the production keeps its look.")
            store.delete_character(body.id)
            return {"deleted": body.id, "name": target["name"], "restore": "studio_cast action=restore"}
        if body.action == "create":
            if not body.name:
                raise engine.EngineError("name_required", f"creating a {body.kind} needs a name")
            if body.kind == "group":
                return store.create_group(project, body.name, **body.fields)
            return store.create_character(project, body.name, **engine.apply_canonical_crop(store, project, body.fields))
        if body.action == "update":
            if not body.id:
                raise engine.EngineError("id_required", f"updating a {body.kind} needs its id")
            fields = dict(body.fields)
            if body.name:
                fields["name"] = body.name
            target = store.get_group(body.id) if body.kind == "group" else store.get_character(body.id)
            if target["project_id"] != project:
                raise engine.EngineError("wrong_project", f"{body.kind} {body.id} belongs to another project")
            if body.kind == "group":
                return store.update_group(body.id, **fields)
            if "canonical_crop" in fields:
                existing_refs = target.get("reference_asset_ids") or []
                fields.setdefault("reference_asset_ids", existing_refs)
                fields = engine.apply_canonical_crop(store, project, fields, target.get("canonical_asset_id"))
            return store.update_character(body.id, **fields)
        raise engine.EngineError("bad_action", f"unknown cast action '{body.action}'; use list, create, update, delete, "
                                               "restore or deleted")

    # ---------------------------------------------------------------- health
    health_counts: dict[str, int] = {"projects": 0, "active_jobs": 0}

    def _health_counts() -> dict[str, int]:
        return {"projects": store.count_projects(),
                "active_jobs": sum(store.count_jobs(("queued", "waiting_gpu", "running")).values())}

    @app.get("/api/health")
    async def health():
        # Answered on the event loop, not from the pool of request threads: when that pool is full
        # (long imports, renders) or the database is busy, the counts come from the last answer and
        # "busy" says so, instead of the hub and the watchdog seeing a dead app.
        busy = False
        try:
            health_counts.update(await asyncio.wait_for(asyncio.to_thread(_health_counts), timeout=2.0))
        except Exception:  # noqa: BLE001  (timeout or a locked database)
            busy = True
        return {
            "service": "prosperos-hoard", "name": "Prospero's Hoard", "version": __version__, "status": "ok",
            "demo": demo, **health_counts, "busy": busy, "hoard_link": family.health_block(),
        }

    @app.get("/api/backend")
    def get_backend():
        return backend.status()

    @app.post("/api/backend")
    def set_backend(body: BackendOverrides):
        if body.comfy_url:
            _check_loopback_or_lan_url(body.comfy_url)
        if body.faustus_url:
            _check_loopback_or_lan_url(body.faustus_url)
        backend.set_overrides(body.faustus_url, body.faustus_token, body.comfy_url, body.vram_estimates_mb, body.import_roots,
                              body.render_pool, body.comfy_dedicated)
        return backend.status()

    @app.post("/api/backend/comfy/free")
    def free_comfy():
        voice = ve.unload_models()  # the voice studio's cached TTS/STT models, even when ComfyUI is down
        return {**backend.free_comfy_memory(), "voice_models_unloaded": voice["unloaded"]}

    @app.get("/api/video-engines")
    def video_engines():
        from .video_engines import catalog
        return catalog(backend)

    @app.post("/api/agent/studio_video_engines")
    def agent_video_engines():
        return video_engines()

    @app.get("/api/image-engines")
    def image_engines(project: Optional[str] = None):
        """What the Generate screen offers: which engines are installed and
        what "auto" resolves to (from the live or last known node list; never
        starts ComfyUI), plus the project's own default."""
        live = True
        try:
            info = engine._object_info(backend)
        except Exception:  # noqa: BLE001 - ComfyUI off: the last known state
            live = False
            try:
                info = engine.object_info_live_or_cached(backend)
            except Exception:  # noqa: BLE001
                info = {}
        named = [name for name in engine.IMAGE_ENGINES if name != "auto"]
        installed = {name: engine.resolve_image_engine(info, name) == name for name in named} \
            if info else {name: name == "sdxl" for name in named}
        missing = {name: engine.engine_missing(info or {}, name) for name in engine.FILE_CHECKED_ENGINES}
        default = "auto"
        if project:
            default = (store.get_project(project).get("image_engine") or "auto")
        def files(cls: str, field: str) -> list[str]:
            try:
                entry = info[cls]["input"]["required"][field][0]
                return [str(x) for x in entry] if isinstance(entry, list) else []
            except (KeyError, IndexError, TypeError):
                return []
        ckpts = files("CheckpointLoaderSimple", "ckpt_name")
        not_image = ("svd", "ace_step", "ace-step", "wan", "ltx", "stable_audio")
        models = {
            "qwen21": [u for u in files("UNETLoader", "unet_name") if "qwen" in u.lower() and not any(k in u.lower() for k in ("edit", "turbo"))],
            "moss": [u for u in files("UNETLoader", "unet_name") if "moss" in u.lower()],
            "klein": [u for u in files("UNETLoader", "unet_name") if "klein" in u.lower()],
            "flux": [c for c in ckpts if "flux" in c.lower()],
            "sdxl": [c for c in ckpts if "flux" not in c.lower() and not any(k in c.lower() for k in not_image)
                     and "v1-5" not in c.lower() and "sd15" not in c.lower() and "sd_1" not in c.lower()],
        }
        est = backend.vram_estimates_mb()
        krea_missing = engine.krea_missing(info or {})
        return {"krea2": {"template": engine.KREA_TEMPLATE, "ready": not krea_missing, "missing": krea_missing},
                "engines": list(engine.IMAGE_ENGINES), "auto_resolves_to": engine.resolve_image_engine(info or {}, "auto"),
                "installed": installed, "missing": missing, "project_default": default, "live": live,
                "templates": engine.ENGINE_TEMPLATES, "models": models,
                "vram_mb": {"krea2": est.get("krea2"), "qwen21": est.get("qwen21"), "qwen21_turbo": est.get("qwen21"),
                            "moss": est.get("moss"), "moss_turbo": est.get("moss"), "flux": est.get("flux"), "sdxl": est.get("sdxl"),
                            "sd15": est.get("sd15"), "kontext": est.get("kontext"), "klein": est.get("klein")}}

    @app.get("/api/backend/memory")
    def get_memory():
        return backend.memory()

    @app.get("/api/backend/services")
    def get_services():
        return backend.services()

    @app.post("/api/backend/services/start")
    def start_service(body: ServiceStartBody):
        return backend.start_service(body.id, gpu=_gpu_arg(body.gpu), lease_id=body.lease_id,
                                     wait_s=min(max(body.wait_s, 0.0), MAX_WAIT_S))

    @app.post("/api/backend/services/stop")
    def stop_service(body: ServiceBody):
        return backend.stop_service(body.id)

    @app.put("/api/backend/launch")
    def set_launch(body: LaunchBody):
        gpu = body.comfyui_gpu
        if gpu is not None and gpu.strip() not in ("", "auto"):
            gpu = _gpu_arg(gpu)
        return backend.set_launch(body.comfyui_dir, body.comfyui_python, gpu, body.comfyui_args, body.ollama_exe,
                                  body.autostart_comfy)

    @app.get("/api/agent-calls")
    def agent_calls(limit: int = 50):
        return {"items": store.list_agent_calls(limit)}

    # ------------------------------------------------------------ projects
    @app.post("/api/agent/studio_create_project")
    def agent_create_project(body: CreateProjectBody):
        def run():
            p = store.create_project(body.name, body.brief)
            if body.image_engine:
                p = store.update_project(p["id"], image_engine=body.image_engine)
            return p
        p = agent("studio_create_project", body.name[:80], run)
        return {"id": p["id"], "name": p["name"], "brief": p.get("brief"), "image_engine": p.get("image_engine")}

    @app.get("/api/agent/studio_projects")
    def agent_projects(query: Optional[str] = None, limit: int = 10, offset: int = 0):
        def run():
            res = store.list_projects(query, limit, offset)
            if query and query.strip():
                compare_projects(res["items"])
            res["items"] = [{"id": p["id"], "name": p["name"], "brief": engine._clip(p.get("brief"), 160),
                             "counts": p["counts"], "updated_at": p["updated_at"]} for p in res["items"]]
            return res
        return agent("studio_projects", query or "", run)

    def _with_auto_cover(p: dict[str, Any]) -> dict[str, Any]:
        """A project without a chosen cover shows its best picture: the
        newest favourite, else the newest image (`auto_cover_asset_id`)."""
        if p.get("cover_asset_id"):
            return p
        try:
            pick = (store.list_assets(p["id"], kind="image", favourite=True, limit=1)["items"]
                    or store.list_assets(p["id"], kind="image", limit=1)["items"])
        except Exception:  # noqa: BLE001 - no cover is fine
            pick = []
        return {**p, "auto_cover_asset_id": pick[0]["id"] if pick else None}

    @app.get("/api/projects")
    def list_projects(query: Optional[str] = None, limit: int = 50, offset: int = 0):
        out = store.list_projects(query, limit, offset)
        if query and query.strip():
            compare_projects(out["items"])
        return {**out, "items": [_with_auto_cover(p) for p in out["items"]]}

    @app.post("/api/projects")
    def create_project(body: CreateProjectBody):
        return store.create_project(body.name, body.brief)

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str):
        return _with_auto_cover(store.get_project(project_id))

    # ------------------------------------------------- project trash
    def project_delete_preview(project_id: str) -> dict[str, Any]:
        p = store.get_project(project_id)
        prods = productions_mod.productions_of_project(store.data_dir, project_id)
        return {"id": p["id"], "name": p["name"], "counts": p["counts"], "deleted_at": p.get("deleted_at"),
                "productions": [{"slug": x["slug"], "name": x.get("name"), "status": x.get("status")} for x in prods],
                "live_jobs": store.project_live_jobs(project_id)}

    def op_delete_project(project_id: str) -> dict[str, Any]:
        preview = project_delete_preview(project_id)
        store.trash_project(project_id)  # refuses with live jobs, before anything moves
        moved = productions_mod.stash_productions(store.data_dir, project_id)
        return {"id": project_id, "name": preview["name"], "trashed": True, "counts": preview["counts"],
                "productions": moved,
                "note": "in the trash: studio_trash(action='restore', projects=[id]) brings it back until it is emptied"}

    def op_restore_project(project_id: str) -> dict[str, Any]:
        p = store.restore_project(project_id)
        back = productions_mod.unstash_productions(store.data_dir, project_id)
        return {"id": p["id"], "name": p["name"], "restored": True, "productions": back}

    def op_purge_project(project_id: str) -> dict[str, Any]:
        out = store.purge_project(project_id)
        out["productions_deleted"] = productions_mod.purge_stashed_productions(store.data_dir, project_id)
        return out

    def trashed_projects() -> list[dict[str, Any]]:
        out = []
        for p in store.list_trashed_projects():
            stash = productions_mod._stash_dir(store.data_dir, p["id"])
            out.append({"id": p["id"], "name": p["name"], "brief": p.get("brief"), "deleted_at": p["deleted_at"],
                        "counts": p["counts"], "cover_asset_id": p.get("cover_asset_id"),
                        "productions": sorted(f.name for f in stash.iterdir()) if stash.is_dir() else []})
        return out

    @app.get("/api/trash/projects")
    def list_project_trash():
        return {"items": trashed_projects()}

    @app.get("/api/projects/{project_id}/delete-preview")
    def project_delete_preview_route(project_id: str):
        return project_delete_preview(project_id)

    @app.delete("/api/projects/{project_id}")
    def delete_project(project_id: str):
        return op_delete_project(project_id)

    @app.post("/api/projects/{project_id}/restore")
    def restore_project(project_id: str):
        return op_restore_project(project_id)

    @app.post("/api/projects/{project_id}/purge")
    def purge_project(project_id: str):
        return op_purge_project(project_id)

    @app.post("/api/agent/studio_delete_project")
    def agent_delete_project(body: DeleteProjectBody):
        return agent("studio_delete_project", body.project, lambda: op_delete_project(body.project))

    @app.patch("/api/projects/{project_id}")
    def update_project(project_id: str, body: UpdateProjectBody):
        return store.update_project(project_id, body.name, body.brief, body.cover_asset_id, body.image_engine)

    # ------------------------------------------------------------------ cast
    @app.post("/api/agent/studio_cast")
    def agent_cast(project: str, body: CastBody):
        def run():
            result = op_cast(project, body)
            if body.action == "list":
                return {
                    "characters": [_character_view(c) for c in result["characters"]],
                    "groups": result["groups"],
                    "hint": "mention characters, places (element=location) and objects (element=prop) in prompts as @Name; "
                            "their reference images go in as numbered references on Qwen-Image 2.1",
                }
            if body.action == "deleted":
                return {"characters": [_character_view(c) for c in result["characters"]]}
            if body.action == "delete" or body.kind == "group":
                return result
            return _character_view(result)
        return agent("studio_cast", f"{body.action}:{body.kind}:{body.name or body.id or ''}", run)

    @app.get("/api/projects/{project_id}/characters")
    def list_characters(project_id: str):
        return {"items": [{**c, "kit": charkit.kit_of(c)} for c in store.list_characters(project_id)]}

    @app.get("/api/characters/{character_id}")
    def get_character(character_id: str):
        c = store.get_character(character_id)
        return {**c, "kit": charkit.kit_of(c)}

    @app.post("/api/projects/{project_id}/characters")
    def create_character(project_id: str, body: CharacterBody):
        return op_cast(project_id, CastBody(action="create", kind="character", name=body.name, fields=body.fields))

    @app.delete("/api/characters/{character_id}")
    def delete_character(character_id: str, force: bool = False):
        character = store.get_character(character_id)
        return op_cast(character["project_id"], CastBody(action="delete", id=character_id, force=force))

    @app.post("/api/characters/{character_id}/restore")
    def restore_character(character_id: str):
        character = store.get_character(character_id)
        return op_cast(character["project_id"], CastBody(action="restore", id=character_id))

    @app.get("/api/projects/{project_id}/characters/deleted")
    def deleted_characters(project_id: str):
        return {"items": store.list_characters(project_id, deleted=True)}

    @app.delete("/api/groups/{group_id}")
    def delete_group(group_id: str):
        group = store.get_group(group_id)
        return op_cast(group["project_id"], CastBody(action="delete", kind="group", id=group_id))

    @app.patch("/api/characters/{character_id}")
    def update_character(character_id: str, body: CharacterBody):
        character = store.get_character(character_id)
        return op_cast(character["project_id"], CastBody(action="update", kind="character", id=character_id,
                                                         name=body.name, fields=body.fields))

    # ------------------------------------------------------- character kit
    # The character kit (charkit.py / charpack.py / trainers.py): model
    # sheet, dataset, local LoRA training, adapters, takes, portable
    # .hoardchar packs and the global casting library.

    def _char(character_id: Optional[str]) -> dict[str, Any]:
        if not character_id:
            raise engine.EngineError("character_required", "pass character_id (studio_cast list shows them)")
        return store.get_character(character_id)

    def _kit_view(char: dict[str, Any]) -> dict[str, Any]:
        return {"character_id": char["id"], "name": char["name"], **charkit.summary(store, char)}

    def op_char_pack(project: Optional[str], body: CharPackBody) -> dict[str, Any]:
        if body.action == "export":
            char = _char(body.character_id)
            built = charpack.export_to(store, backend, char["id"], include_dataset=body.include_dataset,
                                       include_adapters=body.include_adapters)
            return {**built, "download": f"/api/character-packs/{built['file']}"}
        if body.action in ("import", "inspect"):
            if not body.path:
                raise engine.EngineError("path_required", "import/inspect need path (a .hoardchar file); the UI uploads instead")
            path = engine.resolve_import_path(backend, store, body.path)
            if body.action == "inspect":
                return charpack.inspect_pack(path)
            if not project:
                raise engine.EngineError("project_required", "import needs the project to cast the character into")
            return charpack.import_pack(store, backend, project, path, body.rename)
        raise engine.EngineError("bad_action", "pack actions: export, import, inspect")

    def _casting_project() -> str:
        for p in store.list_projects("Casting", 50)["items"]:
            if p["name"] == "Casting":
                return p["id"]
        return store.create_project("Casting", "Characters cast from the library for recipes and productions")["id"]

    def op_char_library(project: Optional[str], body: CharLibraryBody) -> dict[str, Any]:
        if body.action == "list":
            return {"items": charpack.library_list(store.data_dir, body.query)}
        if body.action == "save":
            char = _char(body.character_id)
            return charpack.library_save(store, backend, char["id"], body.note, body.include_adapters)
        if not body.id:
            raise engine.EngineError("id_required", f"library action '{body.action}' needs id (a lib_... id from list)")
        if body.action == "use":
            return charpack.library_use(store, backend, project or _casting_project(), body.id, body.version, body.rename)
        if body.action == "history":
            return charpack.library_history(store.data_dir, body.id)
        if body.action == "delete":
            return charpack.library_delete(store.data_dir, body.id)
        raise engine.EngineError("bad_action", "library actions: list, save, use, history, delete")

    def op_char_sheet(body: CharSheetBody) -> dict[str, Any]:
        char = _char(body.character_id)
        if not char.get("canonical_asset_id"):
            raise engine.EngineError("no_canonical", f"{char['name']} needs a canonical image first (Cast -> edit -> reference)")
        views = charkit.check_views(body.views)
        for name, value in (("width", body.width), ("height", body.height)):
            if value is not None and not 256 <= value <= 2048:
                raise engine.EngineError("bad_parameter", f"{name} must be between 256 and 2048")
        job = queue.enqueue("character_sheet", "gpu", {**body.model_dump(exclude={"wait_s"}), "views": views},
                            project_id=char["project_id"])
        return {"job": wait(job, body.wait_s), "views": views}

    def op_char_dataset(body: CharDatasetBody) -> dict[str, Any]:
        char = _char(body.character_id)
        if body.action == "get":
            return charkit.dataset_view(store, char)
        if body.action == "report":
            return charkit.dataset_report(store, char)
        if body.action == "build":
            return charkit.dataset_build(store, char["id"], body.sources, body.min_identity, body.replace)
        if body.action == "update":
            return charkit.dataset_update(store, char["id"], body.items or [])
        if body.action == "caption":
            job = queue.enqueue("character_caption", "cpu", {"character_id": char["id"], "only_missing": body.only_missing},
                                project_id=char["project_id"])
            return {"job": wait(job, body.wait_s)}
        raise engine.EngineError("bad_action", "dataset actions: get, report, build, update, caption")

    def op_char_train(body: CharTrainBody) -> dict[str, Any]:
        if body.action == "trainers":
            cfg = backend.training()
            return {"trainers": trainers_mod.trainer_status(cfg), "lora_dir": cfg.get("lora_dir"),
                    "lora_dir_ok": charkit.lora_dir(backend) is not None, "gpu": cfg.get("gpu", "auto"),
                    "base_models": cfg.get("base_models") or {},
                    "archs": {a: {k: p.get(k) for k in ("label", "est_vram_mb", "sec_per_step", "base_hint", "trainers")}
                              for a, p in trainers_mod.ARCH_PRESETS.items()}}
        if body.action == "settings":
            if body.training is None:
                return backend.training()
            return backend.set_training(body.training)
        if body.action == "log":
            if not body.run_id:
                raise engine.EngineError("run_required", "log needs run_id")
            return {"run_id": body.run_id, "lines": charkit.training_log_tail(store, body.run_id)}
        if body.action == "status":
            char = _char(body.character_id)
            jobs = [j for j in store.list_jobs(limit=50, project_id=char["project_id"])["items"]
                    if j["type"] == "train_lora" and (j.get("params") or {}).get("character_id") == char["id"]]
            return {"character_id": char["id"],
                    "runs": [{**engine.job_view(j), "run_id": (j.get("params") or {}).get("run_id"),
                              "arch": (j.get("params") or {}).get("arch")} for j in jobs[:10]],
                    "adapters": [charkit.adapter_view(a) for a in charkit.kit_of(char)["adapters"]]}
        char = _char(body.character_id)
        arch = body.arch or _default_arch(char["project_id"])
        if arch not in trainers_mod.ARCH_PRESETS:
            raise engine.EngineError("bad_arch", f"arch must be one of {', '.join(trainers_mod.ARCHS)}")
        plan = charkit.plan_for(store, backend, char["id"], arch, body.overrides, body.trainer)
        if body.action == "plan":
            return plan
        if body.action == "start":
            if plan["trainer_problem"]:
                raise engine.EngineError("trainer_unavailable", plan["trainer_problem"])
            if not plan["dataset"]["ready"]:
                raise engine.EngineError("dataset_not_ready", "; ".join(plan["dataset"]["warnings"]) or "the dataset is not ready")
            run_id = new_id("tr")  # known up front so the log can be tailed while it runs
            job = queue.enqueue("train_lora", "gpu", {"character_id": char["id"], "arch": arch, "trainer": body.trainer,
                                                      "overrides": body.overrides, "run_id": run_id},
                                project_id=char["project_id"])
            return {"job": wait(job, body.wait_s), "plan": plan["plan"], "trainer": plan["trainer"], "run_id": run_id}
        raise engine.EngineError("bad_action", "train actions: trainers, settings, plan, start, status, log")

    def _default_arch(project_id: str) -> str:
        proj = store.get_project(project_id)
        try:
            info = engine.object_info_live_or_cached(backend)
        except (Unavailable, RuntimeError):
            info = {}
        name = engine.resolve_image_engine(info or {}, proj.get("image_engine"))
        return charkit.ENGINE_ARCH.get(name, "qwen_image")

    def op_char_adapters(body: CharAdaptersBody) -> dict[str, Any]:
        char = _char(body.character_id)
        if body.action == "list":
            return _kit_view(char)
        if body.action == "available":
            try:
                info, live = engine._object_info(backend), True
            except Unavailable:
                try:
                    info = engine.object_info_live_or_cached(backend)
                except RuntimeError:
                    info = {}
                live = False
            return {"loras": comfy_driver.lora_choices(info) if info else [], "comfy": live,
                    **({} if live else {"note": "ComfyUI is off: this is the list from its last known state"})}
        if body.action == "settings":
            return _kit_view(charkit.update_settings(store, char["id"], body.settings))
        if body.action == "attach":
            if not body.lora_name or not body.arch:
                raise engine.EngineError("bad_adapter", "attach needs lora_name (as ComfyUI lists it) and arch")
            try:
                info = engine._object_info(backend)
            except Unavailable:
                info = None  # ComfyUI off: trust the name; renders check it again
            available = comfy_driver.lora_choices(info) if info else None
            a = charkit.attach_adapter(store, char["id"], lora_name=body.lora_name, arch=body.arch,
                                       strength=body.strength or 1.0, trigger=body.trigger,
                                       installed=available is None or body.lora_name in available)
            return {"adapter": charkit.adapter_view(a),
                    **({"note": "ComfyUI does not list this file yet"} if not a["installed"] else {})}
        if not body.adapter_id:
            raise engine.EngineError("adapter_required", f"'{body.action}' needs adapter_id")
        if body.action == "update":
            patch = {k: v for k, v in {"strength": body.strength, "trigger": body.trigger, "enabled": body.enabled}.items()
                     if v is not None}
            return {"adapter": charkit.adapter_view(charkit.update_adapter(store, char["id"], body.adapter_id, patch))}
        if body.action == "remove":
            return charkit.remove_adapter(store, char["id"], body.adapter_id)
        raise engine.EngineError("bad_action", "adapter actions: list, available, attach, update, remove, settings")

    def op_char_takes(body: CharTakesBody) -> dict[str, Any]:
        char = _char(body.character_id)
        if body.action == "list":
            if body.sort not in ("recent", "identity"):
                raise engine.EngineError("bad_sort", "sort is recent or identity")
            return charkit.list_takes(store, char["id"], body.limit, body.sort, body.kind)
        if body.action == "score":
            job = queue.enqueue("character_identity", "cpu", {"character_id": char["id"], "asset_ids": body.asset_ids,
                                                              "force": body.force, "limit": min(max(body.limit, 1), 60)},
                                project_id=char["project_id"])
            return {"job": wait(job, body.wait_s)}
        if body.action == "act":
            if not body.asset_id or not body.take_action:
                raise engine.EngineError("bad_take", "act needs asset_id and take_action")
            return charkit.take_action(store, char["id"], body.asset_id, body.take_action)
        raise engine.EngineError("bad_action", "take actions: list, score, act")

    def _caption_job(job: dict[str, Any], progress) -> dict[str, Any]:
        fn, name = vision_for_qa()
        out = charkit.auto_caption(store, job["params"]["character_id"], fn, bool(job["params"].get("only_missing")),
                                   progress)
        return {"captioned": out["captioned"], "method": out["method"] if fn else "recipes (no vision model)",
                "model": name}

    def _identity_job(job: dict[str, Any], progress) -> dict[str, Any]:
        fn, name = vision_for_qa()
        p = job["params"]
        progress(0.05, "scoring identity")
        out = charkit.score_takes(store, p["character_id"], p.get("asset_ids"), fn, name, bool(p.get("force")),
                                  int(p.get("limit") or 24))
        out["results"] = [{k: (engine._clip(v, 100) if k == "why" else v) for k, v in r.items() if k != "cached"}
                          for r in out["results"]]
        return {**out, "model": name if fn else None}

    queue.register("character_sheet", lambda job, p: charkit.sheet_job(store, backend, job, p))
    queue.register("train_lora", lambda job, p: charkit.train_job(store, backend, job, p))
    queue.register("character_caption", _caption_job)
    queue.register("character_identity", _identity_job)

    @app.post("/api/agent/studio_character_pack")
    def agent_char_pack(body: CharPackBody, project: Optional[str] = None):
        def run():
            out = op_char_pack(project, body)
            return {k: v for k, v in out.items() if k != "notes" or v}
        return agent("studio_character_pack", f"{body.action}:{body.character_id or body.path or ''}"[:120], run)

    @app.post("/api/agent/studio_character_library")
    def agent_char_library(body: CharLibraryBody, project: Optional[str] = None):
        return agent("studio_character_library", f"{body.action}:{body.id or body.character_id or body.query or ''}",
                     lambda: op_char_library(project, body))

    @app.post("/api/agent/studio_character_sheet")
    def agent_char_sheet(body: CharSheetBody):
        def run():
            res = op_char_sheet(body)
            return {"job": job_result(res["job"]), "views": res["views"]}
        return agent("studio_character_sheet", body.character_id, run)

    @app.post("/api/agent/studio_character_dataset")
    def agent_char_dataset(body: CharDatasetBody):
        def run():
            out = op_char_dataset(body)
            if "items" in out and isinstance(out["items"], list):
                out = {**out, "items": [{k: v for k, v in i.items() if k != "thumb"} for i in out["items"][:60]]}
            if "job" in out:
                out["job"] = job_result(out["job"])
            return out
        return agent("studio_character_dataset", f"{body.action}:{body.character_id}", run)

    @app.post("/api/agent/studio_character_train")
    def agent_char_train(body: CharTrainBody):
        def run():
            out = op_char_train(body)
            if "job" in out:
                out["job"] = job_result(out["job"])
            return out
        return agent("studio_character_train", f"{body.action}:{body.character_id or ''}:{body.arch or ''}", run)

    @app.post("/api/agent/studio_character_adapters")
    def agent_char_adapters(body: CharAdaptersBody):
        return agent("studio_character_adapters", f"{body.action}:{body.character_id}", lambda: op_char_adapters(body))

    @app.post("/api/agent/studio_character_takes")
    def agent_char_takes(body: CharTakesBody):
        def run():
            out = op_char_takes(body)
            if "job" in out:
                out["job"] = job_result(out["job"])
            return out
        return agent("studio_character_takes", f"{body.action}:{body.character_id}", run)

    # UI routes (same operations, full payloads)
    @app.get("/api/characters/{character_id}/kit")
    def ui_char_kit(character_id: str):
        char = store.get_character(character_id)
        kit = charkit.kit_of(char)
        return {**_kit_view(char), "history": kit["history"][-30:], "sheet_asset_ids": kit["sheet"].get("asset_ids") or [],
                "views": list(charkit.SHEET_VIEWS), "default_views": charkit.DEFAULT_SHEET}

    @app.post("/api/characters/{character_id}/sheet")
    def ui_char_sheet(character_id: str, body: CharSheetBody):
        body.character_id = character_id
        return op_char_sheet(body)

    @app.post("/api/characters/{character_id}/dataset")
    def ui_char_dataset(character_id: str, body: CharDatasetBody):
        body.character_id = character_id
        return op_char_dataset(body)

    @app.post("/api/characters/{character_id}/train")
    def ui_char_train(character_id: str, body: CharTrainBody):
        body.character_id = character_id
        return op_char_train(body)

    @app.post("/api/training")
    def ui_training(body: CharTrainBody):
        if body.action not in ("trainers", "settings", "log"):
            raise engine.EngineError("bad_action", "this route takes trainers, settings or log")
        return op_char_train(body)

    @app.post("/api/characters/{character_id}/adapters")
    def ui_char_adapters(character_id: str, body: CharAdaptersBody):
        body.character_id = character_id
        return op_char_adapters(body)

    @app.post("/api/characters/{character_id}/takes")
    def ui_char_takes(character_id: str, body: CharTakesBody):
        body.character_id = character_id
        return op_char_takes(body)

    @app.post("/api/characters/{character_id}/pack")
    def ui_char_pack_export(character_id: str, body: CharPackBody):
        body.character_id, body.action = character_id, "export"
        return op_char_pack(None, body)

    @app.get("/api/character-packs/{file_name}")
    def ui_char_pack_download(file_name: str):
        path = charpack.export_path(store.data_dir, file_name)
        return FileResponse(path, media_type="application/zip", filename=path.name)

    async def _read_pack_upload(file: UploadFile) -> Path:
        tmp_dir = store.data_dir / "tmp"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = tmp_dir / f"{new_id('up')}.hoardchar"
        total = 0
        try:
            with tmp_path.open("wb") as fh:
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > charpack.MAX_PACK_BYTES:
                        raise PackUploadTooLarge("too_large", "the pack is larger than 2 GB")
                    fh.write(chunk)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        return tmp_path

    @app.post("/api/projects/{project_id}/character-packs")
    async def ui_char_pack_import(project_id: str, file: UploadFile, rename: Optional[str] = None):
        store.get_project(project_id)
        tmp_path = await _read_pack_upload(file)
        try:
            return charpack.import_pack(store, backend, project_id, tmp_path, rename)
        finally:
            tmp_path.unlink(missing_ok=True)

    @app.post("/api/character-packs/inspect")
    async def ui_char_pack_inspect(file: UploadFile):
        tmp_path = await _read_pack_upload(file)
        try:
            return charpack.inspect_pack(tmp_path)
        finally:
            tmp_path.unlink(missing_ok=True)

    @app.post("/api/library/characters")
    def ui_library(body: CharLibraryBody, project: Optional[str] = None):
        return op_char_library(project, body)

    @app.get("/api/library/characters/{lib_id}/preview")
    def ui_library_preview(lib_id: str):
        charpack.library_history(store.data_dir, lib_id)  # validates the id
        path = charpack.library_root(store.data_dir) / lib_id / "preview.png"
        if not path.is_file():
            raise NotFound("preview", lib_id)
        return FileResponse(path, media_type="image/png")

    @app.get("/api/projects/{project_id}/groups")
    def list_groups(project_id: str):
        return {"items": store.list_groups(project_id)}

    @app.post("/api/projects/{project_id}/groups")
    def create_group(project_id: str, body: CharacterBody):
        return op_cast(project_id, CastBody(action="create", kind="group", name=body.name, fields=body.fields))

    @app.patch("/api/groups/{group_id}")
    def update_group(group_id: str, body: CharacterBody):
        fields = dict(body.fields)
        if body.name:
            fields["name"] = body.name
        return store.update_group(group_id, **fields)

    @app.get("/api/cinema")
    def cinema_guide(q: str = "", category: Optional[str] = None):
        return {"categories": [{"id": k, "name": {"en": v["en"], "es": v["es"]}, "aliases": v["aliases"]}
                               for k, v in cinema.CATEGORIES.items()],
                "items": cinema.search(q, category)}

    @app.get("/api/agent/studio_cinema")
    def agent_cinema(q: str = "", category: Optional[str] = None):
        def run():
            items = cinema.search(q, category)
            return {"items": [{"id": e["id"], "category": e["category"], "name": e["name"]["en"], "es": e["name"]["es"],
                               "use": e["when"]["en"], "prompt": e["prompt"], **({"clips_only": True} if e["video_only"] else {})}
                              for e in items],
                    "camera_keys": list(cinema.CAMERA_KEYS)}
        return agent("studio_cinema", f"{category or ''}:{q}"[:80], run)

    @app.get("/api/style-presets")
    def style_presets(project: Optional[str] = None, library: Optional[bool] = None, q: Optional[str] = None, source: Optional[str] = None,
                      category: Optional[str] = None, limit: Optional[int] = None):
        if library or q or source or category:  # the imported direction cards: a short view of each, searched by words
            return op_style_cards(StyleCardBody(action="search", query=q or "", source=source, category=category, project=project, limit=limit or 200))
        return {"items": store.list_style_presets(project)}

    @app.get("/api/style-presets/{card_id}")
    def style_preset_get(card_id: str, section: Optional[str] = None, project: Optional[str] = None):
        return op_style_cards(StyleCardBody(action="get", id=card_id, section=section, project=project))

    @app.post("/api/projects/{project_id}/compose-prompt")
    def compose(project_id: str, body: ComposePromptBody):
        composed = engine.compose_prompt(store, project_id, body.prompt, body.negative, body.style)
        added = engine.add_element_references(composed, ["_"] * max(0, min(body.references, 10)), body.engine or "")
        return {**composed, "added_references": [{**r, "index": max(0, min(body.references, 10)) + 1 + i}
                                                 for i, r in enumerate(added)]}

    # -------------------------------------------------------------- generate
    @app.post("/api/agent/studio_generate_image")
    def agent_generate_image(project: str, body: GenerateImageBody):
        def run():
            res = op_generate(project, body)
            res["job"] = job_result(res["job"])
            return res
        return agent("studio_generate_image", body.prompt[:120], run)

    @app.post("/api/projects/{project_id}/generate")
    def ui_generate(project_id: str, body: GenerateImageBody):
        return op_generate(project_id, body)

    def op_outpaint(body: OutpaintBody):
        from .outpaint import prepare
        prepared = prepare(store, body.asset_id, body.width, body.height, body.anchor_x, body.anchor_y)
        result = op_edit(EditImageBody(asset_id=prepared['canvas']['id'], operation='inpaint', prompt=body.prompt,
                                      mask_asset_id=prepared['mask']['id'], strength=1.0, seed=body.seed, wait_s=body.wait_s))
        return {**prepared, **result}

    @app.post("/api/agent/studio_outpaint")
    def agent_outpaint(body: OutpaintBody):
        def run():
            result=op_outpaint(body)
            result['job']=job_result(result['job'])
            return result
        return agent('studio_outpaint',body.asset_id,run)

    @app.post("/api/assets/{asset_id}/outpaint")
    def ui_outpaint(asset_id: str, body: OutpaintBody):
        return op_outpaint(body.model_copy(update={'asset_id':asset_id}))

    @app.post("/api/agent/studio_edit_image")
    def agent_edit_image(body: EditImageBody):
        return agent("studio_edit_image", f"{body.asset_id}:{body.operation}",
                     lambda: {"job": job_result(op_edit(body)["job"])})

    @app.post("/api/agent/studio_regional_edit")
    def agent_regional_edit(body: RegionalEditBody):
        def run():
            asset = store.get_asset(body.asset_id)
            params = body.model_dump(exclude={"wait_s"})
            engine.validate_regional_edit(store, asset, params)
            params["operation"] = "regional"
            if body.mode == "qwen":
                params["template"] = regional_edit.TEMPLATE
            job = queue.enqueue("edit_image", "gpu" if body.mode == "qwen" else "cpu", params,
                                project_id=asset["project_id"])
            return {"job": job_result(wait(job, body.wait_s))}
        return agent("studio_regional_edit", f"{body.asset_id}:{body.mode}", run)

    @app.post("/api/assets/{asset_id}/edit")
    def ui_edit(asset_id: str, body: EditImageBody):
        body.asset_id = asset_id
        return op_edit(body)

    @app.post("/api/agent/studio_animate")
    def agent_animate(body: AnimateBody):
        return agent("studio_animate", body.asset_id, lambda: {"job": job_result(op_animate(body)["job"])})

    @app.post("/api/agent/studio_compose")
    def agent_compose(project: str, body: ComposeSongBody):
        return agent("studio_compose", body.tags[:80], lambda: {"job": job_result(op_compose(project, body)["job"])})

    @app.post("/api/projects/{project_id}/compose")
    def ui_compose(project_id: str, body: ComposeSongBody):
        return op_compose(project_id, body)

    @app.post("/api/assets/{asset_id}/animate")
    def ui_animate(asset_id: str, body: AnimateBody):
        body.asset_id = asset_id
        return op_animate(body)

    @app.get("/api/workflows")
    def workflows():
        return {"builtin": comfy_driver.list_builtin_templates(), "custom": comfy_driver.list_custom_workflows(store.data_dir)}

    @app.post("/api/workflows/import")
    def import_workflow(body: WorkflowImportBody):
        return comfy_driver.import_custom_workflow(store.data_dir, body.name, body.workflow,
                                                   object_info=lambda: engine.object_info_live_or_cached(backend))

    @app.post("/api/workflows/import-file")
    async def import_workflow_file(file: UploadFile, name: Optional[str] = None):
        raw = await file.read(comfy_driver.MAX_WORKFLOW_BYTES + 1)
        return await run_in_threadpool(comfy_driver.import_custom_workflow, store.data_dir,
                                       name or Path(file.filename or "workflow").stem, raw,
                                       object_info=lambda: engine.object_info_live_or_cached(backend))

    def _import_apps(bundles: list[dict[str, Any]]) -> dict[str, Any]:
        def check(wf_id: str) -> dict[str, Any]:
            info, source = _preflight_object_info()
            return wf_preflight.check_template(wf_id, store.data_dir, info, source)
        return app_bundles.import_many(store.data_dir, bundles, lambda: engine.object_info_live_or_cached(backend), check)

    def op_import_app(body: WorkflowAppBody) -> dict[str, Any]:
        try:
            if body.path:
                if body.app is not None or body.workflow is not None:
                    raise engine.EngineError("ambiguous_source", "give path, or app and workflow, not both")
                path = engine.resolve_import_path(backend, store, body.path)
                if path.suffix.lower() == ".zip":
                    if path.stat().st_size > app_bundles.MAX_ZIP_BYTES:
                        raise app_bundles.AppError(f"the zip is larger than {app_bundles.MAX_ZIP_BYTES // (1024 * 1024)} MB")
                    bundles = app_bundles.bundles_in_zip(path.read_bytes())
                elif path.name.lower() == "app.json":
                    app_json, workflow = app_bundles.read_folder(path)
                    bundles = [{"folder": str(path.parent), "app": app_json, "workflow": workflow}]
                else:
                    raise app_bundles.AppError("give the app's app.json (its workflow beside it) or a .zip of apps")
            elif body.app is not None and body.workflow is not None:
                bundles = [{"folder": None, "app": body.app, "workflow": body.workflow}]
            else:
                raise engine.EngineError("missing_argument", "give path (an app.json or a .zip of apps), or app and workflow")
            if body.name and len(bundles) == 1:
                bundles[0]["name"] = body.name
            return _import_apps(bundles)
        except app_bundles.AppError as exc:
            raise engine.EngineError("bad_app", str(exc)) from None

    @app.post("/api/workflows/import-app")
    def import_workflow_app(body: WorkflowAppBody):
        return op_import_app(body)

    @app.post("/api/workflows/import-app-file")
    async def import_workflow_app_file(file: UploadFile, name: Optional[str] = None):
        raw = await file.read(app_bundles.MAX_ZIP_BYTES + 1)

        def run() -> dict[str, Any]:
            try:
                bundles = app_bundles.bundles_in_zip(raw)
            except app_bundles.AppError as exc:
                raise engine.EngineError("bad_app", str(exc)) from None
            if name and len(bundles) == 1:
                bundles[0]["name"] = name
            return _import_apps(bundles)
        return await run_in_threadpool(run)

    @app.post("/api/agent/studio_import_app")
    def agent_import_app(body: WorkflowAppBody):
        return agent("studio_import_app", body.path or body.name or "app", lambda: op_import_app(body))

    @app.patch("/api/workflows/{wf_id}")
    def update_workflow(wf_id: str, body: WorkflowUpdateBody):
        return comfy_driver.update_custom_workflow(store.data_dir, wf_id, body.model_dump(exclude_none=True))

    # ------------------------------------------------------------------ import
    def op_import(project: str, body: ImportBody):
        if (body.path is None) == (body.piece_id is None):
            raise engine.EngineError("import_source_required", "supply exactly one of path or piece_id")
        if body.piece_id is not None:
            return hub_piece.import_piece(store, project, body.piece_id, preview=body.preview, kind_hint=body.kind)
        if body.preview is not None:
            raise engine.EngineError("preview_requires_piece", "preview requires piece_id")
        path = engine.resolve_import_path(backend, store, body.path)
        return engine.import_asset(store, project, path, body.kind)

    @app.post("/api/agent/studio_import")
    def agent_import(project: str, body: ImportBody):
        target = (body.path or "")[:200] if body.piece_id is None else f"piece:{body.piece_id}"
        return agent("studio_import", target, lambda: engine.asset_view(op_import(project, body)))

    @app.post("/api/agent/studio_register_piece")
    def agent_register_piece(body: RegisterPieceBody):
        return agent("studio_register_piece", body.asset_id,
                     lambda: hub_piece.register_piece(store, **body.model_dump()))

    @app.post("/api/projects/{project_id}/import-path")
    def ui_import_path(project_id: str, body: ImportBody):
        return op_import(project_id, body)

    @app.post("/api/projects/{project_id}/import-upload")
    async def import_upload(project_id: str, file: UploadFile, kind: Optional[str] = None):
        store.get_project(project_id)
        original = Path((file.filename or "upload").replace("\\", "/")).name[:200] or "upload"
        ext = Path(original).suffix.lower()
        cap = MAX_UPLOAD_IMAGE if ext in engine.IMAGE_EXTS else MAX_UPLOAD_MEDIA
        tmp_dir = store.data_dir / "tmp" / "uploads"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_path = tmp_dir / f"{new_id('up')}{ext if re.fullmatch(r'[.a-z0-9]{1,6}', ext) else ''}"
        total = 0
        try:
            with tmp_path.open("wb") as fh:
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > cap:
                        raise engine.EngineError("too_large", f"file exceeds {cap // (1024 * 1024)} MB")
                    fh.write(chunk)
            # ffprobe, thumbnails and audio decoding off the event loop
            return await run_in_threadpool(engine.import_asset, store, project_id, tmp_path, kind, original_name=original)
        finally:
            tmp_path.unlink(missing_ok=True)

    # ------------------------------------------------------------------ audio
    def op_time_lyrics(project: str, body: TimeLyricsBody) -> Any:
        from . import lyrics_sync

        if body.production:
            state = productions_mod.load_state(store.data_dir, body.production)
            if state['project_id'] != project:
                raise engine.EngineError('wrong_project', 'The production belongs to a different project.')
            return lyrics_sync.production_timing(store, body.production, method=body.method, lines=body.lines,
                preview=body.preview, song_asset_id=body.song_asset_id, text=body.lyrics,
                language=body.language, model=body.model, capture_undo=True)
        if body.method == 'estimate':
            if body.preview:
                raise engine.EngineError('bad_timing_method', 'Preview supports align or manual timing.')
            return engine.time_lyrics(store, project, body.song_asset_id, body.lyrics, body.name)
        return lyrics_sync.time_asset(store, project, body.song_asset_id, body.lyrics, name=body.name,
            method=body.method, lines=body.lines, preview=body.preview, language=body.language, model=body.model)

    @app.post("/api/agent/studio_time_lyrics")
    def agent_time_lyrics(project: str, body: TimeLyricsBody):
        return agent("studio_time_lyrics", body.song_asset_id, lambda: op_time_lyrics(project, body))

    @app.post("/api/projects/{project_id}/lyrics/time")
    def ui_time_lyrics(project_id: str, body: TimeLyricsBody):
        # the UI's "Auto-time" button: same operation, not logged as assistant activity
        return op_time_lyrics(project_id, body)

    @app.post('/api/productions/{slug}/lyrics-timing')
    def production_lyrics_timing(slug: str, body: TimeLyricsBody):
        from . import lyrics_sync

        return lyrics_sync.production_timing(store, slug, method=body.method, lines=body.lines,
            preview=body.preview, song_asset_id=body.song_asset_id, text=body.lyrics,
            language=body.language, model=body.model)

    def _with_lyric_sections(asset_id: str, analysis: dict[str, Any]) -> dict[str, Any]:
        """The song's sections from its own timed lyrics ([Verse], [Chorus]...)
        when it has some: they are what the song really is, the audio-only
        sections are guesses from energy changes."""
        try:
            song = store.get_asset(asset_id)
            items = store.list_assets(song["project_id"], kind="lyrics", query=asset_id, limit=20)["items"]
        except Exception:  # noqa: BLE001 - no lyrics: the audio sections as they are
            return analysis
        for lyr in items:
            if (lyr.get("recipe") or {}).get("derived_from") != asset_id:
                continue
            try:
                lines = audio_mod.parse_lrc(engine.read_lyrics(store, lyr["id"])["text"])
            except Exception:  # noqa: BLE001
                continue
            _, sections = audio_mod.lrc_sections(lines, float(analysis.get("duration_s") or 0))
            if len(sections) >= 2:
                return {**analysis, "sections": sections, "sections_source": "lyrics", "lyrics_asset_id": lyr["id"],
                        "notes": "sections from the song's timed lyrics; downbeats are estimates"}
        return analysis

    @app.post("/api/agent/studio_analyze_audio")
    def agent_analyze_audio(asset_id: str):
        return agent("studio_analyze_audio", asset_id,
                     lambda: engine.analysis_view(asset_id, _with_lyric_sections(asset_id, engine.analyze_audio(store, asset_id))))

    @app.post("/api/assets/{asset_id}/analyze")
    def ui_analyze(asset_id: str, force: bool = False):
        return _with_lyric_sections(asset_id, engine.analyze_audio(store, asset_id, force=force))

    @app.get("/api/assets/{asset_id}/lyrics")
    def get_lyrics(asset_id: str):
        lyrics = engine.read_lyrics(store, asset_id)
        # the editor also shows the timed [Section] markers, so saving keeps them
        return {**lyrics, "all_lines": audio_mod.parse_lrc(lyrics["text"])}

    @app.put("/api/assets/{asset_id}/lyrics")
    def save_lyrics(asset_id: str, body: LyricsBody):
        text = _lyrics_text(body)
        return engine.save_lyrics(store, asset_id, text)

    @app.post("/api/projects/{project_id}/lyrics")
    def create_lyrics(project_id: str, body: LyricsBody):
        return engine.create_lyrics(store, project_id, _lyrics_text(body), body.name)

    # --------------------------------------------------------------- design
    @app.post("/api/agent/studio_spatial")
    def agent_spatial(body: SpatialBody):
        return agent("studio_spatial", body.asset_id or body.name,
                     lambda: spatial.dispatch(store, **body.model_dump()))

    @app.post("/api/spatial")
    def ui_spatial(body: SpatialBody):
        return spatial.dispatch(store, **body.model_dump())

    @app.post("/api/agent/studio_design")
    def agent_design(project: str, body: DesignBody):
        return agent("studio_design", body.template, lambda: engine.asset_view(op_design(project, body)))

    @app.post("/api/projects/{project_id}/design")
    def ui_design(project_id: str, body: DesignBody):
        return op_design(project_id, body)

    @app.post("/api/design/preview")
    def design_preview(body: PreviewBody):
        return Response(engine.preview_design(store, body.template, body.fields, body.variant), media_type="image/jpeg")

    def op_photocard_set(project: str, body: PhotocardSetBody) -> dict[str, Any]:
        if body.character_id or body.cards:
            if not (body.character_id and body.cards):
                raise engine.EngineError("bad_cards", "a solo set needs character_id and cards [{image_asset_id, role, message, accent}]")
            return engine.photocard_set_looks(store, project, body.character_id, body.cards, body.template_front,
                                              body.template_back, body.set_name)
        if not body.group_id:
            raise engine.EngineError("group_required", "pass group_id (one card per member) or character_id + cards (one per look)")
        return engine.photocard_set(store, project, body.group_id, body.template_front, body.template_back, body.image_asset_ids)

    @app.post("/api/agent/studio_photocard_set")
    def agent_photocard_set(project: str, body: PhotocardSetBody):
        return agent("studio_photocard_set", body.group_id or body.character_id or "", lambda: op_photocard_set(project, body))

    @app.post("/api/projects/{project_id}/photocard-set")
    def ui_photocard_set(project_id: str, body: PhotocardSetBody):
        return op_photocard_set(project_id, body)

    @app.get("/api/design/templates")
    def design_templates_list():
        return {"items": design_templates.describe_templates()}

    # ------------------------------------------------------------- timeline
    @app.post("/api/agent/studio_timeline")
    def agent_timeline(project: str, body: TimelineBody):
        def run():
            tl = op_timeline(project, body)
            opts = body.options or {}
            return timeline_mod.compact_view(tl, clip_offset=int(opts.get("clip_offset", 0)), clip_limit=int(opts.get("clip_limit", 16)))
        return agent("studio_timeline", f"{body.action}:{body.timeline_id or body.song_asset_id or ''}", run)

    @app.get("/api/projects/{project_id}/timelines")
    def list_timelines(project_id: str):
        return {"items": store.list_timelines(project_id)}

    @app.post("/api/projects/{project_id}/timelines/auto")
    def ui_timeline_auto(project_id: str, body: TimelineBody):
        body.action = "auto"
        return op_timeline(project_id, body)

    @app.get("/api/timelines/{timeline_id}")
    def get_timeline(timeline_id: str):
        return store.get_timeline(timeline_id)

    # ------------------------------------------------ export to editors
    def _export_lookup(asset_id: str) -> Optional[dict[str, Any]]:
        try:
            a = store.get_asset(asset_id)
            path = _asset_path(store, a["file_path"])
        except (NotFound, KeyError):
            return None
        return {"path": path, "name": a.get("name") or path.name, "kind": a["kind"], "duration_s": a.get("duration_s"),
                "width": a.get("width"), "height": a.get("height")}

    def _export_timeline_id(body: ExportTimelineBody) -> str:
        if body.timeline_id:
            return body.timeline_id
        if not body.production:
            raise engine.EngineError("timeline_required", "give timeline_id, or production (and aspect)")
        state = productions_mod.load_state(store.data_dir, body.production)
        timelines = ((state.get("done") or {}).get("timeline") or {}).get("timelines") or {}
        if not timelines:
            raise engine.EngineError("no_cut_yet", "this production has no cut yet: continue it to the cut stage")
        aspect = body.aspect if body.aspect in timelines else next(iter(timelines))
        return timelines[aspect]["timeline_id"]

    @app.get("/api/timelines/{timeline_id}/export")
    def export_timeline(timeline_id: str, format: str = "zip", name: Optional[str] = None):
        tl = store.get_timeline(timeline_id)
        name = (name or "").strip()[:100] or tl.get("name") or timeline_id
        base = re.sub(r"[^\w-]+", "_", name).strip("_")[:60] or "cut"
        if format == "xml":
            return Response(exporters.to_xmeml(tl, _export_lookup, name), media_type="application/xml",
                            headers={"Content-Disposition": exporters.download_disposition(f'{base}.xml')})
        if format == "edl":
            return Response(exporters.to_edl(tl, _export_lookup, name), media_type="text/plain; charset=utf-8",
                            headers={"Content-Disposition": exporters.download_disposition(f'{base}.edl')})
        if format in ("srt", "vtt"):
            return Response(exporters.to_subtitles(tl, format),
                            media_type="text/vtt" if format == "vtt" else "application/x-subrip",
                            headers={"Content-Disposition": exporters.download_disposition(f'{base}.{format}')})
        if format != "zip":
            raise engine.EngineError("bad_format", "format must be zip, xml, edl, srt or vtt")
        return Response(exporters.package(tl, _export_lookup, name), media_type="application/zip",
                        headers={"Content-Disposition": exporters.download_disposition(f'{base}_for_editors.zip')})

    @app.post("/api/agent/studio_export_timeline")
    def agent_export_timeline(body: ExportTimelineBody):
        def run():
            tid = _export_timeline_id(body)
            tl = store.get_timeline(tid)
            visual = next((t for t in tl["tracks"] if t.get("type") == "visual"), {"clips": []})
            return {"timeline_id": tid, "clips": len(visual["clips"]), "fps": tl.get("fps"),
                    "download": f"/api/timelines/{tid}/export?format=zip",
                    "xml": f"/api/timelines/{tid}/export?format=xml", "edl": f"/api/timelines/{tid}/export?format=edl",
                    "srt": f"/api/timelines/{tid}/export?format=srt", "vtt": f"/api/timelines/{tid}/export?format=vtt",
                    "captions": len(exporters.caption_cues(tl)),
                    "note": "Open the XML in Premiere or Resolve and import SRT/VTT separately for timed captions; media stay on this computer. Caption styling is not transferred."}
        return agent("studio_export_timeline", body.production or body.timeline_id or "", run)

    @app.patch("/api/timelines/{timeline_id}")
    def patch_timeline(timeline_id: str, body: dict[str, Any]):
        return engine.update_timeline(store, timeline_id, body)

    @app.post("/api/agent/studio_render")
    def agent_render(body: RenderBody):
        summary = f"{body.timeline_id}:{body.quality}" + (f":{body.range[0]:g}-{body.range[1]:g}" if body.range and len(body.range) == 2 else "")
        return agent("studio_render", summary, lambda: {"job": job_result(op_render(body)["job"])})

    @app.post("/api/timelines/{timeline_id}/render")
    def ui_render(timeline_id: str, body: RenderBody):
        body.timeline_id = timeline_id
        return op_render(body)

    # ----------------------------------------------------------------- jobs
    @app.get("/api/agent/studio_jobs")
    def agent_jobs(state: Optional[str] = None, limit: int = 10, offset: int = 0):
        def run():
            res = store.list_jobs(state, limit, offset)
            res["items"] = [engine.job_view(j) for j in res["items"]]
            return res
        return agent("studio_jobs", state or "", run)

    @app.get("/api/agent/studio_job")
    def agent_job(job_id: str, wait_s: float = 0):
        def run():
            job = queue.wait_for(job_id, min(wait_s, MAX_WAIT_S)) if wait_s > 0 else store.get_job(job_id)
            return job_result(job)
        return agent("studio_job", job_id, run)

    @app.post("/api/agent/studio_cancel_job")
    def agent_cancel(job_id: str):
        return agent("studio_cancel_job", job_id, lambda: engine.job_view(queue.cancel(job_id)))

    @app.get("/api/jobs")
    def list_jobs(state: Optional[str] = None, limit: int = 30, offset: int = 0, project: Optional[str] = None):
        return store.list_jobs(state, limit, offset, project_id=project)

    @app.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        return store.get_job(job_id)

    @app.post("/api/jobs/{job_id}/cancel")
    def cancel_job(job_id: str):
        return queue.cancel(job_id)

    def op_retry_job(job_id: str, new_seed: bool) -> dict[str, Any]:
        """Queue a copy of a failed or cancelled job (same type, parameters
        and inputs; optionally a new seed), linked by `params.retry_of`."""
        old = store.get_job(job_id)
        if old["state"] not in ("failed", "cancelled"):
            raise engine.EngineError("not_retryable", f"job is {old['state']}; only failed or cancelled jobs can be retried")
        if old["type"] in ORCHESTRATOR_TYPES:
            raise engine.EngineError("use_production_continue",
                                     "a production resumes with studio_production_continue, which keeps what is done")
        params = dict(old["params"] or {})
        if new_seed and "seed" in params:
            params["seed"] = engine.random_seed()
        params["retry_of"] = job_id
        params["retry_fresh"] = new_seed
        return queue.enqueue(old["type"], old["lane"], params, old.get("inputs"), old.get("project_id"))

    @app.post("/api/agent/studio_retry_job")
    def agent_retry_job(job_id: str, new_seed: bool = False):
        return agent("studio_retry_job", job_id, lambda: engine.job_view(op_retry_job(job_id, new_seed)))

    @app.post("/api/jobs/{job_id}/retry")
    def ui_retry_job(job_id: str, new_seed: bool = False):
        return op_retry_job(job_id, new_seed)

    # --------------------------------------------------------------- assets
    @app.get("/api/agent/studio_assets")
    def agent_assets(project: str, kind: Optional[str] = None, query: Optional[str] = None,
                     tag: Optional[str] = None, favourite: Optional[bool] = None, limit: int = 12, offset: int = 0):
        def run():
            store.get_project(project)
            res = store.list_assets(project, kind, query, tag, favourite, min(limit, 30), offset)
            res["items"] = [engine.asset_view(a) for a in res["items"]]
            return res
        return agent("studio_assets", f"{kind or ''}:{query or ''}:{tag or ''}", run)

    @app.get("/api/projects/{project_id}/assets")
    def list_assets(project_id: str, kind: Optional[str] = None, query: Optional[str] = None,
                    tag: Optional[str] = None, favourite: Optional[bool] = None, limit: int = 60, offset: int = 0,
                    source: Optional[str] = None, min_rating: Optional[int] = None):
        res = store.list_assets(project_id, kind, query, tag, favourite, limit, offset, source=source, min_rating=min_rating)
        for a in res["items"]:
            a.pop("analysis", None)
            a.pop("waveform", None)
        return res

    @app.get("/api/assets")
    def list_all_assets(kind: Optional[str] = None, query: Optional[str] = None, limit: int = 60, offset: int = 0,
                        project: Optional[str] = None):
        """Assets across every project (the pickers' "all projects" scope),
        each with its project's name."""
        res = store.list_assets(project or None, kind, query, None, None, limit, offset)
        names: dict[str, str] = {}
        for a in res["items"]:
            a.pop("analysis", None)
            a.pop("waveform", None)
            pid = a.get("project_id")
            if pid and pid not in names:
                try:
                    names[pid] = store.get_project(pid)["name"]
                except NotFound:
                    names[pid] = ""
            a["project_name"] = names.get(pid, "")
        return res

    @app.get("/api/assets/{asset_id}")
    def get_asset(asset_id: str):
        return store.get_asset(asset_id)

    @app.patch("/api/assets/{asset_id}")
    def update_asset(asset_id: str, body: UpdateAssetBody):
        return store.update_asset(asset_id, **body.model_dump(exclude_none=True))

    @app.post("/api/pixel-effects")
    def pixel_effect(body: PixelEffectBody):
        store.get_project(body.project)
        params = body.model_dump(exclude={"project", "save", "include_image"})
        data, recipe = pixel_effects.render(params)
        reply = {"recipe": recipe, **pixel_effects.layout(body.size, body.frames, body.fps)}
        if body.include_image:
            reply["_image"] = {"mime": "image/png", "data": base64.b64encode(data).decode("ascii")}
        if body.save:
            with TemporaryDirectory(prefix="pixel-effect-") as tmp:
                path = Path(tmp) / f"{body.effect}-{body.palette}-{body.seed}.png"
                path.write_bytes(data)
                asset = engine.import_asset(store, body.project, path, recipe=recipe, source="generated",
                                            tags=["pixel-art", body.effect])
            reply["asset_id"] = asset["id"]
            reply["pack_url"] = f"/generation/api/assets/{asset['id']}/pixel-pack"
        return reply

    @app.post("/api/agent/studio_pixel_effect")
    def agent_pixel_effect(body: PixelEffectBody):
        """Draw a pixel art loop and optionally save its transparent atlas. Efectos pixel art.

        Keywords: sprites, pixel art, atlas, transparencia, animación.
        """
        return agent("studio_pixel_effect", f"{body.project}:{body.effect}:{body.seed}", lambda: pixel_effect(body))

    @app.get("/api/assets/{asset_id}/pixel-pack")
    def pixel_pack(asset_id: str):
        asset = store.get_asset(asset_id)
        recipe = asset.get("recipe") or {}
        if recipe.get("operation") != "pixel_effect" or recipe.get("version") != 1:
            raise ValueError("Choose a pixel effect / Elige un efecto pixel art")
        data = _asset_path(store, asset["file_path"]).read_bytes()
        return Response(pixel_effects.pack(data, recipe), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="sprites-{asset_id}.zip"'})

    @app.get("/api/assets/{asset_id}/image-comparison")
    @app.get("/api/agent/studio_image_compare")
    def image_compare(asset_id: str, candidate_id: str, box: str = "", mask_id: str = "", preview: bool = False):
        """Compare two aligned images, inside and outside a region, without creating an asset.

        Keywords: image comparison, pixel delta, comparar imágenes, máscara, diferencias.
        """
        def source(key: str):
            item = store.get_asset(key)
            if item["kind"] != "image":
                raise ValueError("Choose images / Elige imágenes")
            return item, _asset_path(store, item["file_path"])

        original = source(asset_id)[1].read_bytes()
        candidate = source(candidate_id)[1].read_bytes()
        mask = None
        if mask_id:
            item, path = source(mask_id)
            receipt = (item.get("recipe") or {}).get("regional_edit") or {}
            inputs = receipt.get("inputs") or []
            if not inputs or inputs[0].get("asset_id") != asset_id or inputs[0].get("sha256") != regional_edit.sha256(original):
                raise ValueError("Mask belongs to a different source / La máscara no pertenece a este original")
            mask = regional_edit.extract_mask(path, receipt["mask_sha256"])
        return {"asset_id": asset_id, "candidate_id": candidate_id, "mask_id": mask_id or None, "box": box or None,
                **regional_edit.compare(original, candidate, box, mask, preview)}

    @app.get("/api/assets/{asset_id}/regional-mask")
    def asset_regional_mask(asset_id: str):
        asset = store.get_asset(asset_id)
        receipt = (asset.get("recipe") or {}).get("regional_edit")
        if not receipt:
            raise NotFound("regional mask", asset_id)
        path = _asset_path(store, asset["file_path"])
        return Response(regional_edit.extract_mask(path, receipt["mask_sha256"]), media_type="image/png")

    def op_delete_assets(ids: list[str], force: bool) -> dict[str, Any]:
        if not ids or len(ids) > 200:
            raise ValueError("ids: 1 to 200 asset ids")
        deleted, failed = [], []
        for aid in dict.fromkeys(ids):
            try:
                deleted.append(store.trash_asset(aid, force=force))
            except (AssetInUse, NotFound) as exc:
                failed.append({"id": aid, "error": "asset_in_use" if isinstance(exc, AssetInUse) else "not_found",
                               "message": str(exc), **({"references": exc.references} if isinstance(exc, AssetInUse) else {})})
        return {"deleted": [d["id"] for d in deleted], "detached": {d["id"]: d["detached"] for d in deleted if d["detached"]},
                "failed": failed, "note": "in the trash: restore with studio_trash(action='restore') until it is emptied"}

    def op_trash(body: TrashBody) -> dict[str, Any]:
        if body.action == "list":
            return {"items": store.list_trash(body.project), "projects": trashed_projects()}
        if body.action == "restore":
            if not body.ids and not body.projects:
                raise ValueError("restore needs ids (assets) or projects")
            out: dict[str, Any] = {}
            if body.projects:
                out["projects"] = [op_restore_project(p) for p in body.projects]
            if body.ids:
                out["restored"] = [store.restore_asset(i)["id"] for i in body.ids]
            return out
        if body.action == "empty":
            if body.projects:
                return {"projects": [op_purge_project(p) for p in body.projects]}
            return store.empty_trash(body.project, body.ids)
        raise ValueError("action must be list, restore or empty")

    @app.delete("/api/assets/{asset_id}")
    def delete_asset(asset_id: str, force: bool = False):
        return store.trash_asset(asset_id, force=force)

    @app.post("/api/assets/delete")
    def delete_assets(body: DeleteAssetsBody):
        return op_delete_assets(body.ids, body.force)

    @app.post("/api/assets/{asset_id}/restore")
    def restore_asset(asset_id: str):
        return store.restore_asset(asset_id)

    @app.get("/api/trash")
    def list_trash(project: Optional[str] = None):
        return {"items": store.list_trash(project)}

    @app.get("/api/trash/{asset_id}/thumb")
    def trash_thumb(asset_id: str):
        path = store.trash_file(asset_id)
        if not path or not path.is_file():
            return JSONResponse({"error": "no_thumb", "message": "no preview kept"}, status_code=404)
        return FileResponse(path)

    @app.post("/api/trash/empty")
    def empty_trash(body: TrashBody):
        return store.empty_trash(body.project, body.ids)

    @app.post("/api/agent/studio_delete_assets")
    def agent_delete_assets(body: DeleteAssetsBody):
        return agent("studio_delete_assets", ",".join(body.ids)[:200], lambda: op_delete_assets(body.ids, body.force))

    @app.post("/api/agent/studio_trash")
    def agent_trash(body: TrashBody):
        return agent("studio_trash", body.action, lambda: op_trash(body))

    @app.get("/api/assets/{asset_id}/thumb")
    def asset_thumb(asset_id: str):
        asset = store.get_asset(asset_id)
        thumb = asset.get("thumb_path") or engine.ensure_thumbnail(store, asset)
        if not thumb:
            return JSONResponse({"error": "no_thumb", "message": "asset has no thumbnail"}, status_code=404)
        return FileResponse(_asset_path(store, thumb), media_type="image/webp")

    @app.get("/api/agent/studio_show")
    def agent_show(asset_ids: str, size: int = 768):
        def run():
            images = engine.show_assets(store, asset_ids.split(","), size)
            return {"items": [{"asset_id": i["asset_id"], "kind": i["kind"], "mime": i["mime"],
                               "base64": base64.b64encode(i["bytes"]).decode("ascii"), **({"order": i["order"]} if "order" in i else {})}
                              for i in images]}
        return agent("studio_show", asset_ids[:200], run)

    @app.get("/api/agent/studio_lineage")
    def agent_lineage(asset_id: str):
        return agent("studio_lineage", asset_id, lambda: engine.get_lineage(store, asset_id))

    @app.get("/api/assets/{asset_id}/lineage")
    def ui_lineage(asset_id: str):
        return engine.get_lineage(store, asset_id)

    # ------------------------------------------------------ agent curation
    @app.post("/api/agent/studio_asset_update")
    def agent_asset_update(asset_id: str, body: UpdateAssetBody):
        def run():
            fields = body.model_dump(exclude_none=True)
            if not fields:
                raise engine.EngineError("nothing_to_update", "pass at least one of tags, rating, favourite, notes, name")
            asset = store.update_asset(asset_id, **fields)
            return {**engine.asset_view(asset), "tags": asset.get("tags"), "rating": asset.get("rating"),
                    "favourite": bool(asset.get("favourite"))}
        return agent("studio_asset_update", asset_id, run)

    @app.post("/api/agent/studio_project_update")
    def agent_project_update(project: str, body: UpdateProjectBody):
        def run():
            p = store.update_project(project, body.name, body.brief, body.cover_asset_id, body.image_engine)
            return {"id": p["id"], "name": p["name"], "brief": engine._clip(p.get("brief"), 160),
                    "cover_asset_id": p.get("cover_asset_id"), "image_engine": p.get("image_engine")}
        return agent("studio_project_update", project, run)

    def board_view(board: dict[str, Any]) -> dict[str, Any]:
        items = board.get("items") or []
        return {"id": board["id"], "name": board["name"], "kind": board["kind"], "count": len(items),
                "items": [{k: v for k, v in {"asset_id": i.get("asset_id"), "note": engine._clip(i.get("note"), 80)}.items() if v}
                          for i in items[:60]], "has_more": len(items) > 60}

    @app.post("/api/agent/studio_board")
    def agent_board(project: str, body: AgentBoardBody):
        def run():
            if body.action == "list":
                return {"items": [{"id": b["id"], "name": b["name"], "kind": b["kind"], "count": len(b.get("items") or [])}
                                  for b in store.list_boards(project)]}
            if body.action == "create":
                board = store.create_board(project, body.name or "", body.kind or "moodboard")
            elif body.action in ("add", "set"):
                if not body.board_id:
                    raise engine.EngineError("board_required", f"action '{body.action}' needs board_id")
                board = store.get_board(body.board_id)
            elif body.action == "get":
                board = store.get_board(body.board_id or "")
                if board["project_id"] != project:
                    raise engine.EngineError("wrong_project", "that board belongs to another project")
                return board_view(board)
            else:
                raise engine.EngineError("bad_action", f"unknown board action '{body.action}'; use list, get, create, add or set")
            if board["project_id"] != project:
                raise engine.EngineError("wrong_project", "that board belongs to another project")
            if body.asset_ids is not None or body.action == "set":
                notes = body.notes or {}
                new_items = []
                for aid in body.asset_ids or []:
                    store.get_asset(aid)
                    new_items.append({"asset_id": aid, **({"note": notes[aid]} if notes.get(aid) else {})})
                items = new_items if body.action in ("set", "create") else [*(board.get("items") or []), *new_items]
                board = store.update_board_items(board["id"], items)
            return board_view(board)
        return agent("studio_board", f"{body.action} {body.board_id or body.name or ''}".strip(), run)

    # ---------------------------------------------------------------- boards
    @app.post("/api/projects/{project_id}/boards")
    def create_board(project_id: str, body: BoardBody):
        return store.create_board(project_id, body.name, body.kind)

    @app.get("/api/projects/{project_id}/boards")
    def list_boards(project_id: str):
        return {"items": store.list_boards(project_id)}

    @app.patch("/api/boards/{board_id}")
    def update_board(board_id: str, body: BoardUpdateBody):
        return store.update_board(board_id, body.name, body.kind)

    @app.delete("/api/boards/{board_id}")
    def delete_board(board_id: str):
        store.delete_board(board_id)
        return {"ok": True, "deleted": board_id}

    @app.put("/api/boards/{board_id}/items")
    def update_board_items(board_id: str, body: BoardItemsBody):
        return store.update_board_items(board_id, body.items)

    # ------------------------------------------------------------ productions
    # A production runs as one orchestrator job that queues ordinary
    # generate/compose/render jobs through this studio facade (so a render
    # pool spreads its frames and clips) and checkpoints into
    # data/productions/<slug>/state.json - see productions.py.
    class AppStudio:
        def reads_references(self, project_id: str, requested: Optional[str] = None) -> bool:
            """Whether the image engine a film gets draws from several pictures at once."""
            try:
                info = engine.object_info_live_or_cached(backend)
            except Exception:  # noqa: BLE001 - no ComfyUI answering: its own error comes with the first picture
                return True
            name = requested if requested and requested != "auto" else store.get_project(project_id).get("image_engine")
            return engine.engine_family(engine.resolve_image_engine(info, name, "edit")) in engine.REFERENCE_TAGS

        def generate(self, project_id: str, body: dict[str, Any]) -> dict[str, Any]:
            return op_generate(project_id, GenerateImageBody(**{k: v for k, v in body.items() if v is not None}))["job"]

        def compose(self, project_id: str, body: dict[str, Any]) -> dict[str, Any]:
            return op_compose(project_id, ComposeSongBody(**{k: v for k, v in body.items() if v is not None}))["job"]

        def render(self, timeline_id: str, quality: str) -> dict[str, Any]:
            return op_render(RenderBody(timeline_id=timeline_id, quality=quality))["job"]

        def job(self, job_id: str) -> dict[str, Any]:
            return store.get_job(job_id)

        # -- spaces (spaces.py): edits queue jobs, the rest is local work
        def edit(self, body: dict[str, Any]) -> dict[str, Any]:
            return op_edit(EditImageBody(**{k: v for k, v in body.items() if v is not None}))["job"]

        def last_frame(self, asset_id: str, project_id: str) -> dict[str, Any]:
            return engine.last_frame(store, asset_id, project_id)

        def frame_at(self, asset_id: str, at_s: float, project_id: str) -> dict[str, Any]:
            return engine.frame_at(store, asset_id, at_s, project_id)

        def combine(self, project_id: str, body: dict[str, Any]) -> dict[str, Any]:
            return engine.combine_clips(store, project_id, body["clips"], body.get("audio_asset_id"),
                                        float(body.get("audio_start_s") or 0))

        def composite(self, project_id: str, body: dict[str, Any]) -> dict[str, Any]:
            return engine.composite_media(store, project_id, body["background"], body["layers"])

        def upscale_clip(self, body: dict[str, Any]) -> dict[str, Any]:
            return op_clip_upscale(ClipUpscaleBody(**body))["job"]

        def clip_edit(self, body: dict[str, Any]) -> dict[str, Any]:
            return op_clip_edit(ClipEditBody(**{k: v for k, v in body.items() if v is not None}))["job"]

        def cancel(self, job_id: str) -> None:
            queue.cancel(job_id)

        # -- narrated shorts (shorts.py); tests swap these through
        # app.state.short_hooks = {"chat", "synthesize", "transcribe", "stock_client", "stock_keys"}
        def _hook(self, name: str) -> Any:
            return (getattr(app.state, "short_hooks", None) or {}).get(name)

        def chat(self, messages: list[dict[str, Any]], max_tokens: int, temperature: float,
                 effort: Optional[str] = None) -> str:
            hook = self._hook("chat")
            if hook:
                return hook(messages, max_tokens, temperature)
            return backend.link.sync.chat(messages=messages, max_tokens=max_tokens, temperature=temperature,
                                          effort=effort).text

        def synthesize(self, voice: dict[str, Any], text: str) -> tuple[bytes, str]:
            hook = self._hook("synthesize")
            if hook:
                return hook(voice, text)
            if voice.get("engine_id") or str(voice.get("voice_id") or "").startswith("voice_"):  # a voice-studio voice
                try:
                    return voice_lab.synthesize_with_spec(store, _tts_engines, voice, text)
                except VoiceLabError as exc:
                    raise shorts_mod.ShortError(getattr(exc, "code", "tts_failed"), str(exc)) from None
            try:
                return voices_mod.synthesize(backend, store.data_dir / "voices", text,
                                             {k: voice[k] for k in ("backend", "voice_id", "speed", "language") if voice.get(k)},
                                             voice_provider=store.voice_provider)
            except voices_mod.VoiceError as exc:
                raise shorts_mod.ShortError(exc.code, str(exc)) from None

        def transcribe(self, path: Path, language: Optional[str]) -> Optional[list[dict[str, Any]]]:
            hook = self._hook("transcribe")
            if hook:
                return hook(path, language)
            stt = ve.best_installed_stt(_stt_engines())
            if stt is None:
                return None
            result = stt.transcribe(path, language=language, word_timestamps=True)
            return [{"text": w.get("word") or w.get("text") or "", "start_s": w["start_s"], "end_s": w["end_s"]}
                    for seg in result.get("segments") or [] for w in seg.get("words") or []]

        def stock_keys(self) -> dict[str, str]:
            hook = self._hook("stock_keys")
            return hook() if hook else backend.stock_keys()

        def stock_client(self) -> Any:
            hook = self._hook("stock_client")
            return hook() if hook else None

    studio = AppStudio()
    app.state.studio = studio
    production_hooks: dict[str, Any] = {"qa_hook": None, "stage_hooks": {}, "guide_hook": None}
    app.state.production_hooks = production_hooks

    def _log_workflow_preflight(slug: str) -> None:
        """Informational step of the run: what the workflows of this run miss in ComfyUI, kept in the production's
        lineage (and REPORT.md) and in state["workflow_preflight"]. It never stops the run."""
        try:
            summary = _production_workflow_preflight(productions_mod.load_fresh(store.data_dir, slug))
            source = summary["source"]
            with productions_mod.lock_for(slug):
                state = productions_mod.load_state(store.data_dir, slug)
                state["workflow_preflight"] = {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "ok": summary["ok"], "source": source,
                                               "missing_nodes": summary["missing_nodes"],
                                               "missing_models": summary["missing_models"],
                                               "copy_text": summary["copy_text"][:4000]}
                productions_mod.log(state, "preflight", "workflow_preflight", ok=summary["ok"], source=source,
                                    missing_nodes=summary["missing_nodes"], missing_models=summary["missing_models"])
                productions_mod.save_state(store.data_dir, state)
        except Exception:  # noqa: BLE001 - informational: a failing check never fails the run
            logger.debug("workflow preflight before the run failed", exc_info=True)

    def _production_job(job: dict[str, Any], progress) -> dict[str, Any]:
        slug = job["params"]["slug"]
        _log_workflow_preflight(slug)
        return productions_mod.run_production(store, studio, slug, progress, qa_hook=production_hooks["qa_hook"],
                                              stage_hooks=production_hooks["stage_hooks"],
                                              guide_hook=production_hooks["guide_hook"])

    queue.register("production", _production_job)

    # ---------------------------------------------------------------- spaces
    # The node canvas (spaces.py): graph saved by the UI or an agent, runs
    # as an orchestrator job that waits for the generate/compose jobs.

    def _space_job(job: dict[str, Any], progress) -> dict[str, Any]:
        p = job["params"]
        return spaces_mod.run_space(store, studio, p["space_id"], p.get("mode") or "node", p.get("node_ids") or [],
                                    progress=progress, force=bool(p.get("force")))

    queue.register("space_run", _space_job)

    def space_view(space: dict[str, Any], compact: bool = False) -> dict[str, Any]:
        state = space["state"]
        live = {}
        for nid, st in state.items():
            st = dict(st)
            if st.get("status") == "running":
                jobs = []
                for jid in st.get("jobs") or []:
                    try:
                        j = store.get_job(jid)
                        jobs.append({"id": jid, "state": j["state"], "progress": j.get("progress") or 0})
                    except NotFound:
                        continue
                st["job_states"] = jobs
            if compact:
                st = {k: v for k, v in st.items() if k in ("status", "outputs", "error", "excluded")}
            live[nid] = st
        out = {"id": space["id"], "project_id": space["project_id"], "name": space["name"], "version": space["version"],
               "updated_at": space["updated_at"], "graph": space["graph"], "state": live}
        if space.get("deleted_at"):
            out["deleted_at"] = space["deleted_at"]
        return out

    def _space_cover(space: dict[str, Any]) -> Optional[str]:
        for st in space["state"].values():
            for aid in reversed(st.get("outputs") or []):
                return aid
        return None

    @app.get("/api/projects/{project_id}/spaces")
    def list_spaces(project_id: str, deleted: bool = False):
        return {"items": [{"id": sp["id"], "name": sp["name"], "updated_at": sp["updated_at"], "version": sp["version"],
                           "nodes": len(sp["graph"].get("nodes") or []), "cover": _space_cover(sp),
                           "app": any((n.get("data") or {}).get("app_input") for n in sp["graph"].get("nodes") or []),
                           **({"deleted_at": sp["deleted_at"]} if sp.get("deleted_at") else {})}
                          for sp in store.list_spaces(project_id, deleted=deleted)]}

    def op_space_import(project_id: str, bundle: Any, name: Optional[str] = None, into: Optional[str] = None) -> dict[str, Any]:
        store.get_project(project_id)
        if into:
            space = store.get_space(into)
            if space["project_id"] != project_id:
                raise spaces_mod.SpaceError("wrong_project", "that space belongs to another project")
            graph, report = spaces_mod.import_technique(store, project_id, bundle, space["graph"])
            saved = store.save_space_graph(space["id"], graph, None, None)
        else:
            graph, report = spaces_mod.import_technique(store, project_id, bundle)
            saved = store.create_space(project_id, (name or str((bundle or {}).get("name") or "Technique"))[:120], graph)
        return {**report, "space": space_view(saved, compact=True)}

    @app.get("/api/spaces/{space_id}/export")
    def space_export(space_id: str, group: Optional[str] = None):
        return spaces_mod.export_technique(store, store.get_space(space_id), group)

    @app.post("/api/projects/{project_id}/spaces/import")
    def space_import(project_id: str, body: SpaceImportBody):
        return op_space_import(project_id, body.bundle, body.name, body.space)

    @app.post("/api/projects/{project_id}/spaces")
    def create_space(project_id: str, body: SpaceCreateBody):
        if body.template not in spaces_mod.TEMPLATES:
            raise spaces_mod.SpaceError("unknown_template", f"templates: {', '.join(spaces_mod.TEMPLATES)}")
        return space_view(store.create_space(project_id, body.name, spaces_mod.template_graph(body.template)))

    @app.get("/api/spaces/{space_id}")
    def get_space(space_id: str):
        return space_view(store.get_space(space_id))

    @app.put("/api/spaces/{space_id}")
    def save_space(space_id: str, body: SpaceSaveBody):
        graph = spaces_mod.validate_graph(body.graph)
        return space_view(store.save_space_graph(space_id, graph, body.version, body.name))

    @app.delete("/api/spaces/{space_id}")
    def delete_space(space_id: str):
        return space_view(store.delete_space(space_id), compact=True)

    @app.post("/api/spaces/{space_id}/restore")
    def restore_space(space_id: str):
        return space_view(store.restore_space(space_id), compact=True)

    def op_space_run(space_id: str, body: SpaceRunBody) -> dict[str, Any]:
        space = store.get_space(space_id)
        if body.mode not in ("node", "downstream", "upto", "all"):
            raise spaces_mod.SpaceError("bad_mode", "mode is node, downstream, upto or all")
        order = spaces_mod.run_order(space["graph"], body.mode, body.node_ids)
        if not order:
            raise spaces_mod.SpaceError("nothing_to_run", "no picture, clip or song node to run there")
        for nid in order:
            store.patch_space_state(space_id, nid, {"status": "queued", "error": None})
        job = queue.enqueue("space_run", "cpu", {"space_id": space_id, "mode": body.mode, "node_ids": body.node_ids,
                                                 "force": body.force, "name": space["name"]},
                            project_id=space["project_id"])
        return {"job": engine.job_view(job), "nodes": order}

    @app.post("/api/spaces/{space_id}/run")
    def run_space(space_id: str, body: SpaceRunBody):
        return op_space_run(space_id, body)

    def op_space_stop(space_id: str) -> dict[str, Any]:
        """Stop a space's run: its orchestrator job is cancelled (which cancels
        the renders it queued) and nodes still waiting go back to idle."""
        space = store.get_space(space_id)
        stopped = []
        for j in store.list_jobs(state="active", limit=50)["items"]:
            if j.get("type") == "space_run" and (j.get("params") or {}).get("space_id") == space_id:
                queue.cancel(j["id"])
                stopped.append(j["id"])
        for nid, st in space["state"].items():
            if st.get("status") == "queued":
                store.patch_space_state(space_id, nid, {"status": "done" if st.get("outputs") or st.get("texts") else None,
                                                        "error": None})
        return {"stopped": stopped, "space": space_view(store.get_space(space_id), compact=True)}

    @app.post("/api/spaces/{space_id}/stop")
    def stop_space(space_id: str):
        return op_space_stop(space_id)

    def op_space_estimate(space_id: str, mode: str = "all", node_ids: Optional[list[str]] = None,
                          force: bool = False) -> dict[str, Any]:
        return spaces_mod.estimate(store, space_id, mode, node_ids or [], force, backend.vram_estimates_mb())

    @app.get("/api/spaces/{space_id}/estimate")
    def space_estimate(space_id: str, mode: str = "all", node_ids: str = "", force: bool = False):
        return op_space_estimate(space_id, mode, [x for x in node_ids.split(",") if x], force)

    def op_space_app(space_id: str) -> dict[str, Any]:
        return spaces_mod.app_view(store, store.get_space(space_id))

    def op_space_app_run(space_id: str, values: dict[str, Any]) -> dict[str, Any]:
        space = store.get_space(space_id)
        view = spaces_mod.app_view(store, space)
        if not view["inputs"] and values:
            raise spaces_mod.SpaceError("no_inputs", "this space has no app inputs: mark text, media or cast nodes as inputs")
        graph = spaces_mod.validate_graph(spaces_mod.apply_app_values(store, space["graph"], values))
        saved = store.save_space_graph(space_id, graph, None, None)
        run = op_space_run(space_id, SpaceRunBody(mode="all"))
        return {**run, "version": saved["version"], "app": spaces_mod.app_view(store, store.get_space(space_id))}

    @app.get("/api/spaces/{space_id}/app")
    def space_app(space_id: str):
        return op_space_app(space_id)

    @app.post("/api/spaces/{space_id}/app/run")
    def space_app_run(space_id: str, body: SpaceAppRunBody):
        return op_space_app_run(space_id, body.values)

    def op_space_build(space_id: str, request: str) -> dict[str, Any]:
        """The local model draws (or extends) a space from a request in
        words: a compact plan turned into edit ops, laid out next to what
        is already there, validated, saved."""
        space = store.get_space(space_id)
        text = (request or "").strip()
        if not text:
            raise spaces_mod.SpaceError("empty_request", "say what to make")
        cast = [f"{c['name']} ({c.get('element') or 'character'})" for c in store.list_characters(space["project_id"])][:40]
        existing = [f"{n['id']} ({n['type']})" for n in space["graph"]["nodes"]][:60]
        songs = [f"{a['id']} \"{(a.get('name') or '')[:50]}\" ({round(float(a.get('duration_s') or 0))} s)"
                 for a in store.list_assets(space["project_id"], kind="audio", limit=8)["items"]
                 if (a.get("recipe") or {}).get("operation") not in ("stems",)][:5]
        ask = (f"Project cast: {', '.join(cast) or 'none'}.\nProject songs, newest first: {'; '.join(songs) or 'none'}.\n"
               f"Nodes already on the canvas (you may wire to them by id): "
               f"{', '.join(existing) or 'none'}.\n\nRequest: {text}")
        messages = [{"role": "system", "content": spaces_mod.BUILD_GUIDE}, {"role": "user", "content": ask}]
        last_error = ""
        for attempt in range(2):
            if last_error:
                messages = messages + [{"role": "user", "content": f"That was not valid ({last_error}). Answer with the JSON only."}]
            reply = studio.chat(messages, 1800, 0.2, effort="off")
            m = re.search(r"\{.*\}", reply or "", re.S)
            try:
                plan = json.loads(m.group(0)) if m else None
            except ValueError as exc:
                plan, last_error = None, f"bad JSON: {exc}"
            if not isinstance(plan, dict) or not plan.get("nodes"):
                last_error = last_error or "no nodes"
                continue
            existing_ids = {n["id"] for n in space["graph"]["nodes"]}
            ops = spaces_mod.plan_to_ops(store, space["project_id"], plan, existing_ids)
            if not any(o["op"] == "add_node" for o in ops):
                last_error = "no usable nodes"
                continue
            try:
                graph = _apply_space_ops(space["graph"], ops)
            except spaces_mod.SpaceError as exc:
                last_error = exc.message
                continue
            new_ids = {o["id"] for o in ops if o["op"] == "add_node"}
            right = max([n["x"] for n in space["graph"]["nodes"]] or [-460]) + 460
            spaces_mod.layout_new_nodes(graph, new_ids, right if space["graph"]["nodes"] else 0, 0)
            saved = store.save_space_graph(space_id, spaces_mod.validate_graph(graph), None, None)
            return {"note": str(plan.get("note") or "")[:300], "added": sorted(new_ids),
                    "wires": sum(1 for o in ops if o["op"] == "connect"), "space": space_view(saved, compact=True)}
        raise spaces_mod.SpaceError("build_failed", f"the local model did not give a usable graph ({last_error}); "
                                                    "try again with simpler words, or build it with edit ops")

    @app.post("/api/spaces/{space_id}/build")
    def space_build(space_id: str, body: SpaceBuildBody):
        return op_space_build(space_id, body.request)

    @app.patch("/api/spaces/{space_id}/nodes/{node_id}")
    def space_node_state(space_id: str, node_id: str, body: SpaceNodeStateBody):
        st = (store.get_space(space_id)["state"].get(node_id)) or {}
        patch: dict[str, Any] = {}
        if body.excluded is not None:
            mine = set(st.get("outputs") or []) | set(st.get("texts") or [])
            patch["excluded"] = [a for a in body.excluded if a in mine]
        if body.outputs is not None:
            known = {a for r in st.get("runs") or [] for a in r.get("outputs") or []} | set(st.get("outputs") or [])
            unknown = [a for a in body.outputs if a not in known]
            if unknown:
                raise spaces_mod.SpaceError("bad_outputs", "outputs must come from this node's runs")
            patch.update({"outputs": list(body.outputs), "excluded": [], "status": "done"})
        return space_view({**store.get_space(space_id), "state": store.patch_space_state(space_id, node_id, patch)})

    def op_enhance_prompt(body: EnhancePromptBody) -> dict[str, Any]:
        text = body.text.strip()
        if not text:
            raise engine.EngineError("empty_prompt", "write something to improve first")
        cast = ""
        if body.project:
            # the mentioned cast as designed, so the rewrite does not invent a face on a faceless design
            _, matched, _ = engine._scan_mentions(store, body.project, text)
            lines = []
            for m in matched:
                look = str(m.get("prompt") or "").strip()
                avoid = str(m.get("negative") or "").strip()
                if look or avoid:
                    lines.append(f"- @{m['name']}: {look or 'as in its reference'}" + (f" (it must NOT have: {avoid})" if avoid else ""))
            if lines:
                cast = ("\n\nThe @names are designed like this; describe them only with these traits and never add "
                        "features they lack:\n" + "\n".join(lines))
        look = ""
        if body.style and body.project:
            card = engine._find_style(store, body.project, body.style)
            look = " ".join(x.strip(" ,") for x in (card.get("prompt_prefix"), card.get("prompt_suffix")) if x and x.strip(" ,"))
        family = engine.engine_family(body.engine)
        messages = image_prompts.rewrite_messages(text, body.kind, cast, family, look, body.aspect)
        # a rewrite needs no reasoning: a thinking model would spend the budget thinking and answer nothing
        out = image_prompts.clean(studio.chat(messages, 900 if family == "moss" else 600, 0.6, effort="off"))
        if not out:
            raise engine.EngineError("empty_answer", "the local model gave no answer: try again or use another model")
        return {"text": out}

    def op_prompt_from_image(body: PromptFromImageBody) -> dict[str, Any]:
        """A prompt that draws something else the way a picture is drawn: its framing, light, palette and technique."""
        asset = store.get_asset(body.asset_id)
        if asset["kind"] != "image":
            raise engine.EngineError("reference_not_image", f"asset {asset['id']} is {asset['kind']}, not an image")
        ask, name = vision_for_qa(max_tokens=900)
        if ask is None:
            raise engine.EngineError("vision_unavailable", "reading a picture's look needs a vision model and none is running")
        with Image.open(store.data_dir / asset["file_path"]) as img:
            img = img.convert("RGB")
            img.thumbnail((1280, 1280))
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=90)
        text = image_prompts.clean(ask([buf.getvalue()], image_prompts.look_request(body.subject)))
        if not text:
            raise engine.EngineError("empty_answer", "the vision model gave no answer: try again or use another model")
        return {"text": text[:3900], "asset_id": asset["id"], "vision": name}

    @app.post("/api/prompt/from-image")
    def prompt_from_image(body: PromptFromImageBody):
        return op_prompt_from_image(body)

    @app.post("/api/agent/studio_prompt_from_image")
    def agent_prompt_from_image(body: PromptFromImageBody):
        return agent("studio_prompt_from_image", body.asset_id, lambda: op_prompt_from_image(body))

    @app.post("/api/prompt/enhance")
    def enhance_prompt(body: EnhancePromptBody):
        return op_enhance_prompt(body)

    def _apply_space_ops(graph: dict[str, Any], ops: list[dict[str, Any]]) -> dict[str, Any]:
        """Agent edits of a graph: add_node {id?, type, x?, y?, data?},
        set {id, data} (merged), move {id, x, y}, connect {source,
        source_handle?, target, target_handle}, disconnect {source, target,
        target_handle?}, remove {id}."""
        nodes = {n["id"]: n for n in graph.get("nodes") or []}
        edges = list(graph.get("edges") or [])
        for i, op in enumerate(ops):
            kind = op.get("op")
            if kind == "add_node":
                nid = str(op.get("id") or f"{op.get('type', 'node')}{len(nodes) + 1}")
                while nid in nodes:
                    nid += "x"
                nodes[nid] = {"id": nid, "type": op.get("type"), "x": float(op["x"] if op.get("x") is not None else 80 * len(nodes)),
                              "y": float(op.get("y") or 0), "data": dict(op.get("data") or {})}
            elif kind == "set":
                n = nodes.get(str(op.get("id")))
                if not n:
                    raise spaces_mod.SpaceError("no_node", f"op {i}: no node {op.get('id')}")
                n["data"] = {**(n.get("data") or {}), **dict(op.get("data") or {})}
            elif kind == "move":
                n = nodes.get(str(op.get("id")))
                if not n:
                    raise spaces_mod.SpaceError("no_node", f"op {i}: no node {op.get('id')}")
                n["x"], n["y"] = float(op.get("x") or 0), float(op.get("y") or 0)
            elif kind == "connect":
                edges.append({"id": f"e{len(edges)}-{op.get('source')}-{op.get('target')}", "source": op.get("source"),
                              "source_handle": op.get("source_handle"), "target": op.get("target"),
                              "target_handle": op.get("target_handle")})
            elif kind == "disconnect":
                edges = [e for e in edges if not (e["source"] == op.get("source") and e["target"] == op.get("target")
                                                  and (not op.get("target_handle") or e["target_handle"] == op.get("target_handle")))]
            elif kind == "remove":
                nid = str(op.get("id"))
                nodes.pop(nid, None)
                edges = [e for e in edges if nid not in (e["source"], e["target"])]
            else:
                raise spaces_mod.SpaceError("bad_op", f"op {i}: use add_node, set, move, connect, disconnect or remove")
        return spaces_mod.validate_graph({"nodes": list(nodes.values()), "edges": edges, "viewport": graph.get("viewport")})

    @app.post("/api/agent/studio_spaces")
    def agent_spaces(project: str, body: SpaceAgentBody):
        def run():
            if body.action == "list":
                return list_spaces(project)
            if body.action == "create":
                return space_view(store.create_space(project, body.name or "Space", spaces_mod.template_graph(body.template)),
                                  compact=True)
            if body.action == "import":
                return op_space_import(project, body.bundle, body.name, body.space)
            if not body.space:
                raise spaces_mod.SpaceError("space_required", "pass the space id (action=list shows them)")
            space = store.get_space(body.space)
            if space["project_id"] != project:
                raise spaces_mod.SpaceError("wrong_project", "that space belongs to another project")
            if body.action == "get":
                return space_view(space, compact=True)
            if body.action == "edit":
                graph = _apply_space_ops(space["graph"], body.ops)
                return space_view(store.save_space_graph(space["id"], graph, None, body.name), compact=True)
            if body.action == "run":
                return op_space_run(space["id"], SpaceRunBody(mode=body.mode, node_ids=body.node_ids, force=body.force))
            if body.action == "stop":
                return op_space_stop(space["id"])
            if body.action == "estimate":
                return op_space_estimate(space["id"], body.mode if body.mode != "node" or body.node_ids else "all",
                                         body.node_ids, body.force)
            if body.action == "build":
                return op_space_build(space["id"], body.request or "")
            if body.action == "app":
                return op_space_app(space["id"])
            if body.action == "app_run":
                return op_space_app_run(space["id"], body.values)
            if body.action == "export":
                return spaces_mod.export_technique(store, space, body.group)
            if body.action == "delete":
                return space_view(store.delete_space(space["id"]), compact=True)
            if body.action == "restore":
                return space_view(store.restore_space(space["id"]), compact=True)
            raise spaces_mod.SpaceError("bad_action", "actions: list, get, create, import, edit, run, stop, estimate, build, "
                                                      "app, app_run, export, delete, restore")
        return agent("studio_spaces", f"{body.action}:{body.space or body.name or ''}", run)

    @app.post("/api/agent/studio_prompt_enhance")
    def agent_prompt_enhance(body: EnhancePromptBody):
        return agent("studio_prompt_enhance", body.kind, lambda: op_enhance_prompt(body))

    def _job_state(job_id: str) -> Optional[str]:
        try:
            return store.get_job(job_id)["state"]
        except NotFound:
            return None

    # a production left "running" by a run that died (app closed, a failed
    # write) is shown and edited as failed instead of staying locked
    productions_mod.set_job_probe(_job_state)

    def queue_production(slug: str) -> dict[str, Any]:
        """Queue a production's run (or return the one already queued/running)."""
        with productions_mod.lock_for(slug):
            state = productions_mod.load_state(store.data_dir, slug)
            if productions_mod.is_legacy(state):
                raise engine.EngineError("legacy_production", f"'{slug}' was made by the production script; export it as a "
                                                              "recipe (studio_recipe_export) and run the recipe instead")
            if state.get("job_id"):
                try:
                    current = store.get_job(state["job_id"])
                    if current["state"] in ("queued", "waiting_gpu", "running"):
                        if current["id"] not in queue.held():
                            return current
                        # left halfway by a restart, and now asked for again: its pieces go on too. A picture that
                        # was on the card when it was cut is drawn again, not waited for
                        pending = [p.get("pending") or {} for p in (state.get("partial") or {}).values()]
                        queue.release([j for p in pending for j in p.values()])
                        for p in pending:
                            for key, job_id in list(p.items()):
                                try:
                                    lost = store.get_job(job_id)["state"] in ("failed", "cancelled")
                                except NotFound:
                                    lost = True
                                if lost:
                                    p.pop(key)
                        productions_mod.save_state(store.data_dir, state)
                        queue.release([current["id"]])
                        return store.get_job(current["id"])
                except NotFound:
                    pass
            job = queue.enqueue("production", "cpu", {"slug": slug, "name": state.get("name")},
                                project_id=state.get("project_id"))
            state["job_id"] = job["id"]
            if state.get("status") != "running":
                state["status"] = "queued"
            productions_mod.save_state(store.data_dir, state)
            return job

    def vision_for_qa(max_tokens: int = 512) -> tuple[Optional[Callable[[list[bytes], str], str]], str]:
        """The family's vision model through Hoard Link, or (None, "no vision
        model"): QA then runs its model-free checks only. Tests set
        app.state.qa_vision to a (fn, name) pair."""
        override = getattr(app.state, "qa_vision", None)
        if override is not None:
            return override
        try:
            res = backend.link.sync.resolve("vision")
        except Exception:  # noqa: BLE001 - no resolver, no model checks
            return None, "no vision model"
        if not res.resolved:
            return None, "no vision model"

        def ask(images: list[bytes], prompt: str) -> str:
            return backend.link.sync.chat(messages=[{"role": "user", "content": prompt}], images=images,
                                          capability="vision", max_tokens=max_tokens, temperature=0.0).text

        return ask, f"{res.provider or 'vision'}:{res.model or ''}".rstrip(":")

    production_hooks["qa_hook"] = lambda run, stage: qa_mod.inline_hook(run, stage, *vision_for_qa())

    def review_guided_takes(run: productions_mod.Run) -> None:
        from . import scene_control_review
        scene_control_review.record(run, lambda: vision_for_qa(max_tokens=1800))

    production_hooks["guide_hook"] = review_guided_takes

    def op_review_clip(body: ClipReviewBody) -> dict[str, Any]:
        asset = store.get_asset(body.asset_id)
        if asset["kind"] != "video":
            raise engine.EngineError("needs_video", "choose a video asset to review")
        for aid in body.reference_asset_ids:
            if store.get_asset(aid)["kind"] != "image":
                raise engine.EngineError("needs_image_reference", "review references must be images")
        recipe = asset.get("recipe") or {}
        params = recipe.get("params") or {}
        actual_prompt = "\n".join(dict.fromkeys(p for p in
            [recipe.get("prompt") or params.get("positive_prompt"), params.get("pose_prompt")] if p))
        shot = {"key": "1", "prompt": body.prompt or actual_prompt,
                "motion": "move", "lead": True, "crowd": body.check_supporting_cast}
        if body.reference_asset_ids:
            shot["review_reference_asset_ids"] = body.reference_asset_ids
        state = {"spec": {"lead": {"name": "reference character", "look": "as drawn in the supplied references"},
                          "shots": [shot]}}
        fn, name = vision_for_qa()
        item = qa_mod.QA(store, state, fn, name).check_clip("1", body.asset_id)
        return {"asset_id": body.asset_id, "vision": name, "item": item,
                "notice": "Technical checks and a sampled visual review; not full-playback approval."}

    @app.get("/api/agent/studio_review_character_key")
    def agent_review_character_key(asset_id: str):
        return agent("studio_review_character_key", asset_id,
                     lambda: character_keys.review_asset(store, asset_id, lambda: vision_for_qa(max_tokens=2000)))

    @app.post("/api/assets/{asset_id}/review")
    def review_clip(asset_id: str, body: ClipReviewBody):
        body.asset_id = asset_id
        return op_review_clip(body)

    @app.post("/api/agent/studio_review_clip")
    def agent_review_clip(body: ClipReviewBody):
        return agent("studio_review_clip", body.asset_id, lambda: op_review_clip(body))

    @app.get("/api/productions/{slug}/scene")
    def production_scene(slug: str):
        return scene_shots.view(productions_mod.load_state(store.data_dir, slug))

    @app.post("/api/agent/studio_scene")
    def agent_scene(production: str):
        return agent("studio_scene", production, lambda: production_scene(production))

    @app.post("/api/productions/{slug}/scene/suggest")
    def production_scene_suggest(slug: str, body: SceneSuggestBody):
        return scene_shots.suggest(store, slug, body.character_sheet_asset_id, body.description, body.duration_s,
                                   body.count, body.language, *vision_for_qa(max_tokens=3500))

    @app.post("/api/agent/studio_scene_suggest")
    def agent_scene_suggest(production: str, body: SceneSuggestBody):
        return agent("studio_scene_suggest", production, lambda: production_scene_suggest(production, body))

    @app.put("/api/productions/{slug}/scene")
    def production_scene_plan(slug: str, body: ScenePlanBody):
        return scene_shots.apply_plan(store, slug, body.character_sheet_asset_id, body.description,
                                      body.preserve_details, body.shots, body.aspect)

    @app.post("/api/agent/studio_scene_plan")
    def agent_scene_plan(production: str, body: ScenePlanBody):
        return agent("studio_scene_plan", production, lambda: production_scene_plan(production, body))

    @app.patch("/api/productions/{slug}/scene/{key}")
    def production_scene_revise(slug: str, key: str, body: SceneReviseBody):
        return scene_shots.revise(store, slug, key, body.changes)

    @app.post("/api/agent/studio_scene_revise_shot")
    def agent_scene_revise(production: str, key: str, body: SceneReviseBody):
        return agent("studio_scene_revise_shot", production, lambda: production_scene_revise(production, key, body))

    @app.post("/api/productions/{slug}/scene/{key}/review")
    def production_scene_review(slug: str, key: str):
        return scene_shots.review(store, slug, key, *vision_for_qa(max_tokens=5000))

    @app.post("/api/agent/studio_scene_review")
    def agent_scene_review(production: str, key: str):
        return agent("studio_scene_review", production, lambda: production_scene_review(production, key))

    @app.put("/api/productions/{slug}/scene/{key}/review")
    def production_scene_record(slug: str, key: str, body: SceneRecordBody):
        return scene_shots.record(store, slug, key, body.clip_asset_id, body.samples, body.reviewer)

    @app.post("/api/agent/studio_scene_record_review")
    def agent_scene_record(production: str, key: str, body: SceneRecordBody):
        return agent("studio_scene_record_review", production, lambda: production_scene_record(production, key, body))

    @app.get("/api/productions/{slug}/scene/{key}/sample/{asset_id}/{position}.jpg")
    def production_scene_sample(slug: str, key: str, asset_id: str, position: str):
        image = scene_shots.evidence(store, slug, key, asset_id, position)
        return Response(image, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})

    def job_or_none(job_id: str) -> Optional[dict[str, Any]]:
        try:
            return store.get_job(job_id)
        except NotFound:
            return None

    def production_state(slug: str) -> dict[str, Any]:
        """The state, with the status of a production whose job was
        cancelled or failed before its run could record it."""
        return productions_mod.reconcile(productions_mod.load_fresh(store.data_dir, slug), job_or_none)

    def production_view(slug: str) -> dict[str, Any]:
        return productions_mod.compact_view(production_state(slug))

    def op_production_create(body: ProductionCreateBody) -> dict[str, Any]:
        if body.project:
            store.get_project(body.project)
        state = productions_mod.create_production(store.data_dir, body.name, body.spec, body.settings, project_id=body.project)
        productions_mod.adopt_lead(store, state)
        job = queue_production(state["slug"])
        return {"production": production_view(state["slug"]), "job": engine.job_view(job)}

    def _plan_lead(character_id: Optional[str], name: Optional[str], look: Optional[str]) -> dict[str, Any]:
        if character_id:
            char = store.get_character(character_id)
            return {"character_id": char["id"], "name": char["name"], "look": char.get("prompt") or ""}
        if not (name or "").strip() or not (look or "").strip():
            raise ValueError("pick a lead from the cast (character_id) or give lead_name and lead_look")
        return {"name": name.strip(), "look": look.strip()}

    def _renders_on_llm_gpus() -> str:
        """Which ComfyUI servers are rendering on a GPU the language model
        also uses: the usual reason it stops answering on this machine."""
        mem = backend.memory()
        services = mem.get("services") or []
        llm_gpus = {g for s in services if s.get("kind") in ("command", "ollama") for g in (s.get("gpus") or [])}
        notes = []
        for s in services:
            sid = str(s.get("id") or "")
            if not sid.startswith("comfyui@"):
                continue
            try:
                q = httpx.get(f"http://127.0.0.1:{sid.split('@', 1)[1]}/queue", timeout=2.0).json()
            except (httpx.HTTPError, ValueError):
                continue
            if not q.get("queue_running"):
                continue
            shared = sorted(set(s.get("gpus") or []) & llm_gpus)
            notes.append(f"ComfyUI :{sid.split('@', 1)[1]} is rendering"
                         + (f" on GPU {', '.join(str(g) for g in shared)}, which the language model shares" if shared else ""))
        return ("; ".join(notes) + ".") if notes else ""

    def _keep_bad_plan_reply(text: str) -> None:
        """The last reply the planner could not read, to see what the model did."""
        try:
            path = store.data_dir / "logs" / "plan_last_bad_reply.txt"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(str(text or ""), encoding="utf-8")
        except OSError:
            pass

    def op_video_plan(body: VideoPlanBody) -> dict[str, Any]:
        lead = _plan_lead(body.character_id, body.lead_name, body.lead_look)
        chat = ((getattr(app.state, "short_hooks", None) or {}).get("chat")
                or mv_planner.writer_chat(backend, busy=_renders_on_llm_gpus))
        project = body.project or (store.get_character(body.character_id)["project_id"] if body.character_id else None)
        elements = [{"name": c["name"], "element": c["element"], "look": c.get("prompt") or ""}
                    for c in (store.list_characters(project) if project else []) if c["element"] != "character"]
        draft = mv_planner.plan(chat, concept=body.concept, lead_name=lead["name"], lead_look=lead.get("look") or "",
                                n_shots=body.shots, language=body.language, compose_song=not body.song_asset_id,
                                duration_s=body.duration_s, lyrics=body.lyrics, genre=body.genre,
                                on_bad_reply=_keep_bad_plan_reply, elements=elements)
        if body.critic:
            review = mv_planner.critique(chat, draft, concept=body.concept, lead_name=lead["name"],
                                         lead_look=lead.get("look") or "", notes_language=body.notes_language)
            if review.get("revised"):
                draft["first_shots"] = draft["shots"]
                draft["shots"] = review.pop("shots")
            draft["critique"] = review
        return {"draft": draft, "lead": lead, **({"elements": [e["name"] for e in elements]} if elements else {})}

    def op_video_from_plan(body: VideoFromPlanBody) -> dict[str, Any]:
        lead = _plan_lead(body.character_id, body.lead_name, body.lead_look)
        spec = mv_planner.spec_from_draft(body.draft, lead=lead, song_asset_id=body.song_asset_id, clips=body.clips,
                                          aspects=body.aspects, song_takes=body.song_takes, engine=body.engine,
                                          brief=body.brief, lyrics=body.lyrics)
        project = body.project
        if not project and body.character_id:
            project = store.get_character(body.character_id)["project_id"]
        settings = dict(body.settings or {})
        if not body.song_asset_id and body.song_takes > 1:
            settings.setdefault("song_review", False)  # review is an explicit choice, including multiple takes
        return op_production_create(ProductionCreateBody(name=body.name, spec=spec, settings=settings, project=project))

    def op_production_continue(slug: str, take: Optional[int] = None) -> dict[str, Any]:
        with productions_mod.lock_for(slug):
            state = productions_mod.load_state(store.data_dir, slug)
            if take is not None:
                song = (state.get("spec") or {}).get("song") or {}
                takes = ((state.get("partial") or {}).get("song") or {}).get("song_asset_ids") or []
                if not song or not 1 <= int(take) <= max(1, len(takes) or int(song.get("count") or 1)):
                    raise ValueError(f"take must be between 1 and {max(1, len(takes))}")
                song["take"] = int(take)
            if state.get("status") == "awaiting_review" and state.get("stage") == "treatment":
                if (state.get("treatment") or {}).get("status") != "approved":
                    treatment_mod.approve(state)  # continuing past the treatment is "Approve and render"
                productions_mod.log(state, "review", "approved", what="treatment_approved")
                productions_mod.save_state(store.data_dir, state)
            elif state.get("status") == "awaiting_review":
                if state.get("stage") in ("script", "song"):
                    what = "script_approved" if state.get("stage") == "script" else "song_approved"
                    state.setdefault("review", {})[what] = True
                    productions_mod.log(state, "review", "approved", what=what)
                else:
                    # the approval names the animatic reviewed: one made again
                    # later (shots changed, QA retries) is reviewed again
                    approved = productions_mod.approve_animatic(state)
                    productions_mod.log(state, "review", "approved", animatic=approved)
                productions_mod.save_state(store.data_dir, state)
        job = queue_production(slug)
        return {"production": production_view(slug), "job": engine.job_view(job)}

    def op_production_shots(slug: str, body: ProductionShotsBody) -> dict[str, Any]:
        for change in body.changes:
            refs = (change.get("refs") if isinstance(change, dict) else None) or []
            if isinstance(change, dict) and isinstance(change.get("insert"), dict):
                refs = list(refs) + list(change["insert"].get("refs") or [])
            for r in refs:
                aid = r.get("asset_id") if isinstance(r, dict) else r
                if store.get_asset(str(aid))["kind"] != "image":
                    raise engine.EngineError("bad_reference", f"reference {aid} is not an image (take frames out of a "
                                                              "video or GIF first)")
        for change in body.changes:
            if not isinstance(change, dict):
                continue
            motions = [change.get("motion_ref")] + ([change["insert"].get("motion_ref")] if isinstance(change.get("insert"), dict) else [])
            for m in motions:
                if isinstance(m, dict) and m.get("asset_id") and store.get_asset(str(m["asset_id"]))["kind"] != "video":
                    raise engine.EngineError("bad_motion_ref", f"motion reference {m['asset_id']} is not a video")
        for change in body.changes:
            # a retake chosen as a take joins its clip's history first
            if isinstance(change, dict) and change.get("take") and change.get("key") is not None:
                try:
                    a = store.get_asset(str(change["take"]))
                except NotFound:
                    continue
                r = a.get("recipe") or {}
                src = (r.get("retake_of") or r.get("edit_of")) if a["kind"] == "video" else None
                if src:
                    with productions_mod.lock_for(slug):
                        state = productions_mod.load_state(store.data_dir, slug)
                        for ck, takes in productions_mod.shot_takes(state, str(change["key"]))["clips"].items():
                            if any(t["asset_id"] == src for t in takes):
                                productions_mod.remember_take(state, "clips", ck, {"asset_id": a["id"], "retake_of": src,
                                                                                 "quality": (a.get("recipe") or {}).get("quality") or "final"})
                                productions_mod.save_state(store.data_dir, state)
                                break
        result = productions_mod.update_shots(store.data_dir, slug, body.changes, requeue=body.run)
        if body.run and result["changed"]:
            result["job"] = engine.job_view(queue_production(slug))
        return {**result, "production": production_view(slug)}

    def op_recipe_run(name: str, body: RecipeRunBody) -> dict[str, Any]:
        if (body.options or {}).get("dry_run"):
            return recipes_mod.preview_run(store, name, body.cast, body.options)
        cast = dict(body.cast)
        lead = cast.get("lead")
        lib_id = lead if isinstance(lead, str) and lead.startswith("lib_") else \
            (lead.get("library") if isinstance(lead, dict) else None)
        if lib_id:
            # a library character: cast it (with its adapters) into the
            # Casting project, then the production copies it as usual
            version = lead.get("version") if isinstance(lead, dict) else None
            cast["lead"] = charpack.library_use(store, backend, _casting_project(), lib_id, version)["character_id"]
        state = recipes_mod.run_recipe(store, name, cast, body.name, body.options)
        job = queue_production(state["slug"])
        return {"production": production_view(state["slug"]), "job": engine.job_view(job),
                "notes": (state.get("recipe") or {}).get("notes") or []}

    def _qa_job(job: dict[str, Any], progress) -> dict[str, Any]:
        params = job["params"]
        fn, name = vision_for_qa()
        out = qa_mod.run_qa(store, studio, params["slug"], params.get("stage") or "all", bool(params.get("dry_run", True)),
                            params.get("keys"), fn, name, progress)
        if out["requeue"]:
            queue_production(params["slug"])
        return {"scorecard": qa_mod.compact_scorecard(out["scorecard"]), "requeued": out["requeue"]}

    queue.register("production_qa", _qa_job)

    def _qa_check_job(job: dict[str, Any], progress) -> dict[str, Any]:
        # a dry run reads a snapshot and regenerates nothing: an ordinary
        # cpu-lane job, so it never waits behind a running production
        params = job["params"]
        fn, name = vision_for_qa()
        out = qa_mod.check_production(store, params["slug"], params.get("stage") or "all", params.get("keys"), fn, name,
                                      progress)
        return {"scorecard": qa_mod.compact_scorecard(out["scorecard"]), "requeued": False}

    queue.register("production_qa_check", _qa_check_job)

    def op_qa_run(slug: str, body: QaRunBody) -> dict[str, Any]:
        state = productions_mod.load_state(store.data_dir, slug)
        if body.stage != "all" and body.stage not in qa_mod.CHECKED_STAGES:
            raise engine.EngineError("bad_stage", f"stage must be 'all' or one of {', '.join(qa_mod.CHECKED_STAGES)}")
        project_id = state.get("project_id") or (state.get("done", {}).get("1") or {}).get("project_id")
        job = queue.enqueue("production_qa_check" if body.dry_run else "production_qa", "cpu",
                            {"slug": slug, "stage": body.stage, "dry_run": body.dry_run, "keys": body.keys},
                            project_id=project_id)
        job = wait(job, body.wait_s)
        out: dict[str, Any] = {"job": engine.job_view(job)}
        if job["state"] == "done":
            out.update((job.get("outputs") or {}))
        return out

    def qa_report(slug: str) -> dict[str, Any]:
        state = productions_mod.load_state(store.data_dir, slug)
        card = (state.get("qa") or {}).get("last")
        if not card:
            raise engine.EngineError("no_qa_yet", f"no QA pass has run on '{slug}' yet; run studio_qa_run first")
        retries = [{k: v for k, v in e.items() if k in ("at", "stage", "event", "key", "attempt", "reason", "fix", "asset_id")}
                   for e in state.get("lineage", []) if str(e.get("event", "")).startswith("qa_")]
        return {**qa_mod.compact_scorecard(card), "retries": retries[-30:]}

    @app.post("/api/agent/studio_qa_run")
    def agent_qa_run(body: QaRunBody):
        if not body.production:
            raise engine.EngineError("production_required", "give the production slug (studio_productions)")
        return agent("studio_qa_run", f"{body.production}:{body.stage}", lambda: op_qa_run(body.production, body))

    @app.get("/api/agent/studio_qa_report")
    def agent_qa_report(production: str):
        return agent("studio_qa_report", production, lambda: qa_report(production))

    @app.post("/api/productions/{slug}/qa")
    def production_qa_run(slug: str, body: QaRunBody):
        body.wait_s = min(body.wait_s, 5)
        return op_qa_run(slug, body)

    @app.get("/api/productions/{slug}/qa")
    def production_qa_get(slug: str):
        state = productions_mod.load_state(store.data_dir, slug)
        return {"last": (state.get("qa") or {}).get("last"), "history": (state.get("qa") or {}).get("history") or []}

    def _animatic_job(job: dict[str, Any], progress) -> dict[str, Any]:
        params = job["params"]
        entry = animatic_mod.make_for_production(store, params["slug"], params.get("aspects"), progress)
        return {**entry, "asset_ids": list(entry["renders"].values())}

    queue.register("animatic", _animatic_job)

    def op_animatic(slug: str, body: AnimaticBody) -> dict[str, Any]:
        state = productions_mod.load_state(store.data_dir, slug)
        for aspect in body.aspects or []:
            if aspect not in timeline_mod.ASPECTS:
                raise engine.EngineError("bad_aspect", f"aspect must be one of {', '.join(timeline_mod.ASPECTS)}")
        project_id = state.get("project_id") or (state.get("done", {}).get("1") or {}).get("project_id")
        job = queue.enqueue("animatic", "cpu", {"slug": slug, "aspects": body.aspects}, project_id=project_id)
        job = wait(job, body.wait_s)
        out: dict[str, Any] = {"job": engine.job_view(job)}
        if job["state"] == "done":
            outputs = job.get("outputs") or {}
            out["animatic"] = {k: outputs.get(k) for k in ("renders", "plan", "contact_sheet_id") if outputs.get(k) is not None}
            if outputs.get("preview"):
                out["animatic"]["preview"] = True
                out["animatic"]["note"] = ("not every shot has its still yet (or the production is running): kept as a "
                                           "preview; the production makes and pauses at its own animatic")
        return out

    @app.post("/api/agent/studio_animatic")
    def agent_animatic(body: AnimaticBody):
        if not body.production:
            raise engine.EngineError("production_required", "give the production slug (studio_productions)")
        return agent("studio_animatic", body.production, lambda: op_animatic(body.production, body))

    @app.post("/api/productions/{slug}/animatic")
    def production_animatic_make(slug: str, body: AnimaticBody):
        return op_animatic(slug, body)

    @app.get("/api/productions/{slug}/animatic")
    def production_animatic_plan(slug: str):
        return animatic_mod.read_plan(store.data_dir, slug)

    @app.get("/api/productions")
    def productions_list():
        return {"items": productions_mod.list_productions(store.data_dir, job_or_none)}

    @app.post("/api/productions")
    def production_create(body: ProductionCreateBody):
        return op_production_create(body)

    @app.post("/api/productions/plan")
    def production_plan(body: VideoPlanBody):
        return op_video_plan(body)

    @app.post("/api/productions/plan/critique")
    def production_plan_critique(body: VideoCritiqueBody):
        """The director's pass over a plan already shown to the person (the
        app asks for it after the plan, so the shot list is editable at once):
        {issues, revised, shots?} - shots only when it rewrote weak ones."""
        lead = _plan_lead(body.character_id, body.lead_name, body.lead_look)
        chat = ((getattr(app.state, "short_hooks", None) or {}).get("chat")
                or mv_planner.writer_chat(backend, busy=_renders_on_llm_gpus))
        return mv_planner.critique(chat, body.draft, concept=body.concept, lead_name=lead["name"],
                                   lead_look=lead.get("look") or "", notes_language=body.notes_language)

    @app.post("/api/productions/from-plan")
    def production_from_plan(body: VideoFromPlanBody):
        return op_video_from_plan(body)

    @app.post("/api/agent/studio_video_plan")
    def agent_video_plan(body: VideoPlanBody):
        return agent("studio_video_plan", body.concept[:120], lambda: op_video_plan(body))

    @app.post("/api/agent/studio_video_from_plan")
    def agent_video_from_plan(body: VideoFromPlanBody):
        return agent("studio_video_from_plan", body.name[:80], lambda: op_video_from_plan(body))

    @app.get("/api/productions/{slug}")
    def production_get(slug: str):
        state = production_state(slug)
        timing = None if productions_mod.is_legacy(state) else productions_mod.shot_timing(store.data_dir, store, state)
        return {**state, "view": productions_mod.compact_view(state), "timing": timing}

    @app.put("/api/productions/{slug}/segments")
    def production_segments(slug: str, body: ProductionSegmentsBody):
        return productions_mod.set_script_segments(store.data_dir, slug, text=body.text, segments=body.segments,
                                                  source_song_asset_id=body.source_song_asset_id)

    @app.post("/api/agent/studio_production_segments")
    def agent_production_segments(production: str, body: ProductionSegmentsBody):
        def run():
            result = productions_mod.set_script_segments(store.data_dir, production, text=body.text, segments=body.segments,
                                                         source_song_asset_id=body.source_song_asset_id)
            return {"production": result["slug"], "count": len(result["segments"]),
                    "timed": result["timed"], "retimed": result["retimed"]}
        return agent("studio_production_segments", production, run)

    @app.put("/api/productions/{slug}/lyrics")
    def production_lyrics(slug: str, body: ProductionLyricsBody):
        out = productions_mod.set_song_lyrics(store.data_dir, slug, body.lyrics)
        if body.run:
            out["job"] = engine.job_view(queue_production(slug))
        return {**out, "production": production_view(slug)}

    @app.post('/api/agent/studio_production_lyrics')
    def agent_production_lyrics(production: str, body: ProductionLyricsBody):
        return agent('studio_production_lyrics',production,lambda:production_lyrics(production,body))

    def op_production_song(slug: str, body: ProductionSongBody) -> dict[str, Any]:
        out = productions_mod.set_song(store, slug, asset_id=body.asset_id, take=body.take, compose=body.compose,
                                       lyrics=body.lyrics)
        if body.time_lyrics and out.get("song_asset_id"):
            try:
                out["timed"] = productions_mod.time_lyrics_now(store, slug)
            except (engine.EngineError, productions_mod.ProductionError) as exc:
                out["timing_note"] = getattr(exc, "message", None) or str(exc)
        if body.run:
            out["job"] = engine.job_view(queue_production(slug))
        return {**out, "production": production_view(slug)}

    def op_production_settings(slug: str, body: ProductionSettingsBody) -> dict[str, Any]:
        patch: dict[str, Any] = {k: v for k, v in body.model_dump().items() if v is not None and k != "autopilot"}
        if body.autopilot is not None:
            patch["animatic_autocontinue"] = bool(body.autopilot)
            patch["song_review"] = not body.autopilot
        settings = productions_mod.update_settings(store.data_dir, slug, patch)
        return {"production": slug, "settings": settings,
                "autopilot": bool(settings.get("animatic_autocontinue")) and not settings.get("song_review")}

    @app.patch("/api/productions/{slug}/settings")
    def production_settings(slug: str, body: ProductionSettingsBody):
        return op_production_settings(slug, body)

    def op_production_finishing(slug: str, body: ProductionFinishingBody) -> dict[str, Any]:
        out = productions_mod.set_finishing(store, slug, body.finishing)
        if body.render and out["rerender"]:
            out["job"] = engine.job_view(queue_production(slug))
        return {**out, "production": slug}

    def op_canvas(slug: str, body: CanvasBody) -> dict[str, Any]:
        from . import canvas as canvas_mod
        out = canvas_mod.make_canvas(store, slug, body.seconds, body.start_s, body.lyrics)
        return {**out, "production": slug, "download": f"/api/assets/{out['asset_id']}/file?download=true"}

    @app.post("/api/productions/{slug}/canvas")
    def production_canvas(slug: str, body: CanvasBody):
        return op_canvas(slug, body)

    @app.post("/api/agent/studio_canvas")
    def agent_canvas(production: str, body: CanvasBody):
        return agent("studio_canvas", production, lambda: op_canvas(production, body))

    @app.patch("/api/productions/{slug}/finishing")
    def production_finishing(slug: str, body: ProductionFinishingBody):
        return op_production_finishing(slug, body)

    @app.post("/api/agent/studio_production_finishing")
    def agent_production_finishing(production: str, body: ProductionFinishingBody):
        return agent("studio_production_finishing", production, lambda: op_production_finishing(production, body))

    @app.post("/api/agent/studio_production_settings")
    def agent_production_settings(production: str, body: ProductionSettingsBody):
        return agent("studio_production_settings", production, lambda: op_production_settings(production, body))

    def op_qr_video(body: QrVideoBody) -> dict[str, Any]:
        store.get_project(body.project)
        qr_video.plan([scene.model_dump() for scene in body.scenes], body.aspect, body.fps, body.motion)
        job = queue.enqueue("qr_video", "cpu", body.model_dump(exclude={"wait_s"}), project_id=body.project)
        if body.wait_s:
            job = queue.wait_for(job["id"], body.wait_s)
        return {"job": engine.job_view(job)}

    @app.post("/api/qr/video")
    def create_qr_video(body: QrVideoBody):
        return op_qr_video(body)

    @app.post("/api/agent/studio_qr_video")
    def agent_qr_video(body: QrVideoBody):
        return agent("studio_qr_video", body.project, lambda: op_qr_video(body))

    def op_qr_verify(body: QrVerifyBody) -> dict[str, Any]:
        asset = store.get_asset(body.asset_id)
        if asset["kind"] != "video":
            raise engine.EngineError("not_video", "QR verification needs a video asset")
        qr_video.dependencies()
        job = queue.enqueue("qr_verify", "cpu", {"asset_id": body.asset_id}, project_id=asset["project_id"])
        if body.wait_s:
            job = queue.wait_for(job["id"], body.wait_s)
        return {"job": engine.job_view(job)}

    @app.post("/api/qr/verify")
    def verify_qr_video(body: QrVerifyBody):
        return op_qr_verify(body)

    @app.post("/api/agent/studio_qr_verify")
    def agent_qr_verify(body: QrVerifyBody):
        return agent("studio_qr_verify", body.asset_id, lambda: op_qr_verify(body))

    @app.get("/api/agent/studio_qr_report")
    def agent_qr_report(job_id: str, offset: int = 0, limit: int = 50):
        return qr_video.read_report(store, job_id, offset, limit)

    @app.get("/api/qr/reports/{job_id}")
    def qr_report_download(job_id: str):
        path = qr_video.report_path(store, job_id)
        if not path.is_file():
            raise engine.EngineError("qr_report_pending", "The QR verification report is not ready")
        return FileResponse(path, media_type="application/json", filename=f"{job_id}-qr.json")

    def op_reframe(body: ReframeBody) -> dict[str, Any]:
        asset = store.get_asset(body.asset_id)
        if asset["kind"] not in ("image", "video"):
            raise engine.EngineError("not_visual", "only pictures and clips can be reframed")
        if body.aspect not in engine.REFRAME_ASPECTS:
            raise engine.EngineError("bad_aspect", f"aspect must be one of {', '.join(engine.REFRAME_ASPECTS)}")
        if body.framing not in engine.video_mod.FRAMINGS:
            raise engine.EngineError("bad_framing", f"framing must be one of {', '.join(engine.video_mod.FRAMINGS)}")
        for v in (body.focus_x, body.focus_y):
            if v is not None and not 0.0 <= v <= 1.0:
                raise engine.EngineError("bad_focus", "focus_x and focus_y go from 0 (left/top) to 1 (right/bottom)")
        pid = body.project or asset["project_id"]
        job = queue.enqueue("reframe", "cpu", {**body.model_dump(exclude={"wait_s", "project"}), "project_id": pid},
                            project_id=pid)
        if body.wait_s:
            job = queue.wait_for(job["id"], body.wait_s)
        return {"job": engine.job_view(job)}

    @app.post("/api/assets/{asset_id}/reframe")
    def asset_reframe(asset_id: str, body: ReframeBody):
        return op_reframe(body.model_copy(update={"asset_id": asset_id}))

    @app.post("/api/agent/studio_reframe")
    def agent_reframe(body: ReframeBody):
        return agent("studio_reframe", body.asset_id, lambda: op_reframe(body))

    def op_interpolate(body: InterpolateBody) -> dict[str, Any]:
        clip = store.get_asset(body.asset_id)
        interpolate_mod.source_plan(store, clip, body.fps)
        job = queue.enqueue("interpolate", "cpu", body.model_dump(exclude={"wait_s"}), project_id=clip["project_id"])
        if body.wait_s:
            job = queue.wait_for(job["id"], body.wait_s)
        return {"job": engine.job_view(job)}

    @app.post("/api/assets/{asset_id}/interpolate")
    def asset_interpolate(asset_id: str, body: InterpolateBody):
        return op_interpolate(body.model_copy(update={"asset_id": asset_id}))

    @app.post("/api/agent/studio_interpolate")
    def agent_interpolate(body: InterpolateBody):
        return agent("studio_interpolate", body.asset_id, lambda: op_interpolate(body))

    def op_clip_upscale(body: ClipUpscaleBody) -> dict[str, Any]:
        clip, _, size = clip_upscale.check(store, body.asset_id, body.height)
        clip_upscale.pick_model(backend, body.model)
        job = queue.enqueue("clip_upscale", "gpu", body.model_dump(exclude={"wait_s"}), project_id=clip["project_id"])
        if body.wait_s:
            job = queue.wait_for(job["id"], body.wait_s)
        return {"job": engine.job_view(job), "width": size[0], "height": size[1]}

    @app.post("/api/assets/{asset_id}/upscale-clip")
    def asset_clip_upscale(asset_id: str, body: ClipUpscaleBody):
        return op_clip_upscale(body.model_copy(update={"asset_id": asset_id}))

    @app.post("/api/agent/studio_upscale_clip")
    def agent_clip_upscale(body: ClipUpscaleBody):
        return agent("studio_upscale_clip", body.asset_id, lambda: op_clip_upscale(body))

    def op_retake(body: RetakeBody) -> dict[str, Any]:
        clip = store.get_asset(body.asset_id)
        if clip["kind"] != "video":
            raise engine.EngineError("not_video", "a retake redoes part of a clip")
        if body.quality not in ("draft", "final"):
            raise engine.EngineError("bad_quality", "quality is draft or final")
        if not 0 <= body.start_s < body.end_s:
            raise engine.EngineError("bad_range", "start_s must be before end_s")
        engine.retake_plan(float(clip.get("duration_s") or body.end_s), body.start_s, body.end_s)
        info = engine._object_info(backend) or {}
        if info and not engine.retake_installed(info)[body.quality]:
            raise engine.EngineError("no_vace", ("a draft retake needs wan2.1_vace_1.3B_fp16" if body.quality == "draft" else
                                                 "a final retake needs both wan2.2_fun_vace 14B experts and the t2v 4-step LoRAs")
                                     + " in ComfyUI/models")
        job = queue.enqueue("retake", "gpu", {**body.model_dump(exclude={"wait_s"})}, project_id=clip["project_id"])
        if body.wait_s:
            job = queue.wait_for(job["id"], body.wait_s)
        return {"job": engine.job_view(job)}

    @app.post("/api/assets/{asset_id}/retake")
    def asset_retake(asset_id: str, body: RetakeBody):
        return op_retake(body.model_copy(update={"asset_id": asset_id}))

    @app.post("/api/agent/studio_retake")
    def agent_retake(body: RetakeBody):
        return agent("studio_retake", body.asset_id, lambda: op_retake(body))

    def _edit_frames(clip: dict[str, Any], start_s: float, n: int = 3) -> list[bytes]:
        """JPEG frames of the window a clip edit will touch, for the vision model."""
        exe = ffmpeg_path()
        if not exe:
            return []
        src = store.data_dir / clip["file_path"]
        duration = float(clip.get("duration_s") or 0) or 5.0
        end = min(duration, start_s + 5.0)
        out: list[bytes] = []
        for i in range(n):
            t = start_s + (end - start_s) * (i + 0.5) / n
            res = procutil.run([exe, "-nostdin", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(src), "-frames:v", "1",
                                "-vf", "scale=512:-2", "-f", "image2", "-c:v", "mjpeg", "-"], timeout=60)
            if res.returncode == 0 and res.stdout:
                out.append(bytes(res.stdout))
        return out

    def _edit_vision():
        """(chat with images) through the family's vision model, or None.
        Tests set app.state.edit_vision to a callable(messages, images)."""
        override = getattr(app.state, "edit_vision", None)
        if override is not None:
            return override or None
        try:
            if not backend.link.sync.resolve("vision").resolved:
                return None
        except Exception:  # noqa: BLE001 - no resolver: text only
            return None
        return lambda messages, images: backend.link.sync.chat(messages=messages, images=images, capability="vision",
                                                               max_tokens=700, temperature=0.3, effort="off").text

    def op_clip_edit_prompt(body: ClipEditBody) -> dict[str, Any]:
        """What a clip edit will send: the task, the references in order and
        the renderer's text (the instruction rewritten unless `exact`)."""
        clip = store.get_asset(body.asset_id)
        if clip["kind"] != "video":
            raise engine.EngineError("not_video", "only a clip can be edited this way")
        explicit = [r for r in body.reference_asset_ids if r][:clip_edit_mod.MAX_REFERENCES]
        for rid in explicit + ([body.first_frame_asset_id] if body.first_frame_asset_id else []):
            if store.get_asset(rid)["kind"] != "image":
                raise engine.EngineError("reference_not_image", f"reference {rid} is not a picture")
        offset = len(explicit) + (1 if body.first_frame_asset_id else 0)
        pieces, _, unknown = engine._scan_mentions(store, clip["project_id"], body.prompt or "")
        text, cast = clip_edit_mod.name_references(pieces, offset)
        refs = explicit + [c["canonical_asset_id"] for c in cast]
        try:
            task = clip_edit_mod.resolve_mode(body.mode, len(refs), bool(body.first_frame_asset_id))
        except clip_edit_mod.ClipEditError as exc:
            raise engine.EngineError(exc.code, exc.message) from None
        enhanced, how, detail = False, "written", None   # how: written | propagation | language | vision | no_model
        if task == "vi2v":
            text, how = clip_edit_mod.PROPAGATE_PROMPT, "propagation"
        elif not text.strip():
            raise engine.EngineError("empty_prompt", "say what to change in the clip")
        elif body.enhance and not body.exact:
            recipe = clip.get("recipe") or {}
            scene = str((recipe.get("params") or {}).get("positive_prompt") or recipe.get("prompt") or "")
            vision = _edit_vision()
            images = _edit_frames(clip, body.start_s) if vision else []
            if vision and images:
                images += [(store.data_dir / store.get_asset(r)["file_path"]).read_bytes() for r in refs]
            msgs = clip_edit_mod.enhance_messages(task, text, scene, len(refs), with_frames=bool(vision and images))
            try:
                answer = vision(msgs, images) if (vision and images) else studio.chat(msgs, 700, 0.3, effort="off")
                new = clip_edit_mod.clean_rewrite(answer, text)
                if new != text:
                    text, enhanced, how = new, True, ("vision" if (vision and images) else "language")
            except Exception as exc:  # noqa: BLE001 - no model answered: the instruction as written
                how, detail = "no_model", str(exc)[:160]
        return {"asset_id": clip["id"], "task": task, "prompt": text, "enhanced": enhanced, "how": how, "how_detail": detail,
                "reference_asset_ids": refs, "cast": [c["name"] for c in cast], "unknown_mentions": unknown,
                "first_frame_asset_id": body.first_frame_asset_id}

    def op_clip_edit(body: ClipEditBody) -> dict[str, Any]:
        if body.quality not in ("draft", "final"):
            raise engine.EngineError("bad_quality", "quality is draft or final")
        clip = store.get_asset(body.asset_id)
        if clip["kind"] != "video":
            raise engine.EngineError("not_video", "only a clip can be edited this way")
        try:
            clip_edit_mod.window(float(clip.get("duration_s") or 5.0), body.start_s)
        except clip_edit_mod.ClipEditError as exc:
            raise engine.EngineError(exc.code, exc.message) from None
        info = engine._object_info(backend) or {}
        if info and not engine.clip_edit_installed(info)[body.quality]:
            raise engine.EngineError("no_bernini", ("a draft edit needs wan2.1_bernini_1.3B_fp16" if body.quality == "draft" else
                                                    "a final edit needs both wan2.2_bernini_r experts and the "
                                                    "lightx2v_T2V_14B_cfg_step_distill_v2 LoRA") + " in ComfyUI/models")
        plan = op_clip_edit_prompt(body)
        params = {"asset_id": clip["id"], "prompt": plan["prompt"], "task": plan["task"], "instruction": body.prompt,
                  "enhanced": plan["enhanced"], "reference_asset_ids": [r for r in plan["reference_asset_ids"]],
                  "first_frame_asset_id": body.first_frame_asset_id, "quality": body.quality, "start_s": body.start_s,
                  "seed": body.seed, "negative": body.negative}
        job = queue.enqueue("clip_edit", "gpu", params, project_id=clip["project_id"])
        if body.wait_s:
            job = queue.wait_for(job["id"], body.wait_s)
        return {"job": engine.job_view(job), "plan": plan}

    @app.post("/api/assets/{asset_id}/clip-edit/prompt")
    def asset_clip_edit_prompt(asset_id: str, body: ClipEditBody):
        return op_clip_edit_prompt(body.model_copy(update={"asset_id": asset_id}))

    @app.post("/api/assets/{asset_id}/clip-edit")
    def asset_clip_edit(asset_id: str, body: ClipEditBody):
        return op_clip_edit(body.model_copy(update={"asset_id": asset_id}))

    @app.post("/api/agent/studio_clip_edit")
    def agent_clip_edit(body: ClipEditBody, preview: bool = False):
        return agent("studio_clip_edit", body.asset_id,
                     lambda: op_clip_edit_prompt(body) if preview else op_clip_edit(body))

    def op_stems(body: StemsBody) -> dict[str, Any]:
        from . import stems as stems_mod
        asset = store.get_asset(body.asset_id)
        if asset["kind"] not in ("audio", "video"):
            raise engine.EngineError("not_audio", "stems come out of a song (or a video's sound)")
        have = stems_mod.existing(store, asset["id"])
        if not body.force and all(k in have for k in stems_mod.STEMS):
            if "instrumental" not in have:  # split before the instrumental existed
                try:
                    have["instrumental"] = stems_mod.mix_instrumental(store, asset, have)
                except stems_mod.StemsError as exc:
                    raise engine.EngineError(exc.code, exc.message) from None
            return {"stems": have, "reused": True}
        if body.device and not re.fullmatch(r"cpu|cuda:\d", body.device):
            raise engine.EngineError("bad_device", "device is cpu or cuda:N")
        job = queue.enqueue("stems", "cpu", {"asset_id": asset["id"], "force": body.force, "device": body.device},
                            project_id=asset["project_id"])
        if body.wait_s:
            job = queue.wait_for(job["id"], body.wait_s)
        return {"job": engine.job_view(job), "stems": have}

    @app.get("/api/assets/{asset_id}/stems")
    def asset_stems(asset_id: str):
        from . import stems as stems_mod
        store.get_asset(asset_id)
        return {"stems": stems_mod.existing(store, asset_id)}

    @app.post("/api/assets/{asset_id}/stems")
    def asset_stems_make(asset_id: str, body: StemsBody):
        return op_stems(body.model_copy(update={"asset_id": asset_id}))

    @app.post("/api/agent/studio_stems")
    def agent_stems(body: StemsBody):
        return agent("studio_stems", body.asset_id, lambda: op_stems(body))

    def op_production_reframe(slug: str, body: ProductionReframeBody) -> dict[str, Any]:
        out = productions_mod.reframe(store, slug, body.aspects, body.framing)
        if body.run and out["rerender"]:
            out["job"] = engine.job_view(queue_production(slug))
        return {**out, "production": production_view(slug)}

    @app.post("/api/productions/{slug}/reframe")
    def production_reframe(slug: str, body: ProductionReframeBody):
        return op_production_reframe(slug, body)

    @app.post("/api/agent/studio_production_reframe")
    def agent_production_reframe(production: str, body: ProductionReframeBody):
        return agent("studio_production_reframe", production, lambda: op_production_reframe(production, body))

    def op_production_takes(slug: str, key: Optional[str] = None) -> dict[str, Any]:
        state = productions_mod.load_state(store.data_dir, slug)
        keys = [key] if key else [s["key"] for s in (state.get("spec") or {}).get("shots") or []]
        known = {s["key"] for s in (state.get("spec") or {}).get("shots") or []}
        if key and key not in known:
            raise productions_mod.ProductionError("bad_changes", f"unknown shot key '{key}'")
        shots = [productions_mod.shot_takes(state, k) for k in keys]
        for sh in shots:
            # retakes of a clip (studio_retake) are takes of its shot too
            for ck, takes in sh["clips"].items():
                seen = {t["asset_id"] for t in takes}
                for t in list(takes):
                    for a in _retakes_of(state, t["asset_id"]):
                        if a["id"] not in seen:
                            seen.add(a["id"])
                            edit = (a.get("recipe") or {}).get("operation") == "clip_edit"
                            takes.append({"asset_id": a["id"], "quality": (a.get("recipe") or {}).get("quality"),
                                          ("edit" if edit else "retake"): True, "current": False})
        return {"production": slug, "shots": shots,
                "hint": "put one back with studio_production_shots([{\"key\": K, \"take\": asset_id}])"}

    def _retakes_of(state: dict[str, Any], clip_id: str) -> list[dict[str, Any]]:
        pid = state.get("project_id")
        if not pid:
            return []
        items = store.list_assets(pid, kind="video", query=clip_id, limit=20)["items"]
        return [a for a in items if ((a.get("recipe") or {}).get("operation") == "retake"
                                     and (a.get("recipe") or {}).get("retake_of") == clip_id)
                or ((a.get("recipe") or {}).get("operation") == "clip_edit"
                    and (a.get("recipe") or {}).get("edit_of") == clip_id)]

    @app.get("/api/productions/{slug}/takes")
    def production_takes(slug: str, key: Optional[str] = None):
        return op_production_takes(slug, key)

    @app.post("/api/agent/studio_production_takes")
    def agent_production_takes(production: str, key: Optional[str] = None):
        return agent("studio_production_takes", production, lambda: op_production_takes(production, key))

    def op_production_regenerate(slug: str, body: ProductionRegenerateBody) -> dict[str, Any]:
        out = productions_mod.regenerate_unlocked(store.data_dir, slug, body.stage, body.keys)
        if body.run and (out["regenerated"] or out["chained"]):
            out["job"] = engine.job_view(queue_production(slug))
        return {**out, "production": production_view(slug)}

    @app.post("/api/productions/{slug}/regenerate")
    def production_regenerate(slug: str, body: ProductionRegenerateBody):
        return op_production_regenerate(slug, body)

    @app.post("/api/agent/studio_production_regenerate")
    def agent_production_regenerate(production: str, body: ProductionRegenerateBody):
        return agent("studio_production_regenerate", production, lambda: op_production_regenerate(production, body))

    def op_production_promote(slug: str, body: ProductionPromoteBody) -> dict[str, Any]:
        out = productions_mod.promote_clips(store.data_dir, slug, body.keys)
        if body.run and (out["promoted"] or out["chained"]):
            out["job"] = engine.job_view(queue_production(slug))
        return {**out, "production": production_view(slug)}

    @app.post("/api/productions/{slug}/promote")
    def production_promote(slug: str, body: ProductionPromoteBody):
        return op_production_promote(slug, body)

    @app.post("/api/agent/studio_production_promote")
    def agent_production_promote(production: str, body: ProductionPromoteBody):
        return agent("studio_production_promote", production, lambda: op_production_promote(production, body))

    # --------------------------------------------- Style Profiles (ReelMimic/OpenDesign inspiration)
    def op_style_profile_extract(body: StyleProfileExtractBody) -> dict[str, Any]:
        video_path = None
        if body.video_path:
            video_path = engine.resolve_import_path(backend, store, body.video_path)
        elif body.asset_id:
            asset = store.get_asset(body.asset_id)
            video_path = _asset_path(store, asset["file_path"])
        if not video_path or not Path(video_path).is_file():
            raise style_profiles_mod.StyleProfileError("file_not_found", "Valid video_path or asset_id is required")
        profile = style_profiles_mod.extract_style_profile_from_video(
            video_path,
            name=body.name or "",
            scene_threshold=0.3 if body.scene_threshold is None else body.scene_threshold,
        )
        return style_profiles_mod.save_style_profile(store.data_dir, profile)

    @app.post("/api/style-profiles/extract")
    def api_style_profile_extract(body: StyleProfileExtractBody):
        return op_style_profile_extract(body)

    @app.post("/api/agent/studio_style_profile_extract")
    def agent_style_profile_extract(body: StyleProfileExtractBody):
        """Extract an editable style profile (rhythm, shot cuts, color palette, camera and transition grammar)
        from a local reference video using local deterministic engines (ffprobe/ffmpeg).

        Keywords: style profile, video reference, scene cuts, shot rhythm, color palette, camera grammar,
        perfil de estilo, referencia de video, cortes de plano, ritmo, paleta de colores.
        """
        ref_id = body.asset_id or (Path(body.video_path).name if body.video_path else "")
        return agent("studio_style_profile_extract", ref_id, lambda: op_style_profile_extract(body))

    @app.get("/api/style-profiles")
    def api_style_profile_list():
        return {"profiles": style_profiles_mod.list_style_profiles(store.data_dir)}

    @app.get("/api/agent/studio_style_profile_list")
    def agent_style_profile_list():
        """List all saved editable style profiles.

        Keywords: style profiles list, video templates, listar perfiles de estilo.
        """
        return {"profiles": style_profiles_mod.list_style_profiles(store.data_dir)}

    @app.get("/api/style-profiles/{profile_id}")
    def api_style_profile_get(profile_id: str):
        return style_profiles_mod.load_style_profile(store.data_dir, profile_id)

    @app.get("/api/agent/studio_style_profile_get")
    def agent_style_profile_get(profile_id: str):
        """Get the full details and editable grammar of a style profile.

        Keywords: style profile get, inspect style, ver perfil de estilo.
        """
        return style_profiles_mod.load_style_profile(store.data_dir, profile_id)

    @app.put("/api/style-profiles/{profile_id}")
    def api_style_profile_update(profile_id: str, body: StyleProfileUpdateBody):
        patch = body.model_dump(exclude_unset=True)
        return style_profiles_mod.update_style_profile(store.data_dir, profile_id, patch)

    @app.post("/api/agent/studio_style_profile_update")
    def agent_style_profile_update(profile_id: str, body: StyleProfileUpdateBody):
        """Update editable aspects of a style profile (name, palette, shot notes, camera hints).

        Keywords: edit style profile, update shots, editar perfil de estilo.
        """
        patch = body.model_dump(exclude_unset=True)
        return agent("studio_style_profile_update", profile_id, lambda: style_profiles_mod.update_style_profile(store.data_dir, profile_id, patch))

    @app.delete("/api/style-profiles/{profile_id}")
    def api_style_profile_delete(profile_id: str):
        ok = style_profiles_mod.delete_style_profile(store.data_dir, profile_id)
        return {"ok": ok, "profile_id": profile_id}

    @app.post("/api/agent/studio_style_profile_delete")
    def agent_style_profile_delete(profile_id: str):
        """Delete a saved template without deleting footage or applied productions.

        Keywords: delete style profile, remove template, borrar perfil de estilo.
        """
        return agent("studio_style_profile_delete", profile_id, lambda: api_style_profile_delete(profile_id))

    def op_production_apply_style_profile(slug: str, body: ProductionApplyStyleProfileBody) -> dict[str, Any]:
        target = body.profile_id or body.profile
        if not target:
            raise style_profiles_mod.StyleProfileError("profile_required", "profile_id or profile object required")
        opts = {}
        if body.target_duration_s is not None:
            opts["target_duration_s"] = body.target_duration_s
        out = style_profiles_mod.apply_style_profile_to_production(store.data_dir, slug, target, options=opts)
        return {**out, "production": production_view(slug)}

    @app.post("/api/productions/{slug}/apply-style-profile")
    def api_production_apply_style_profile(slug: str, body: ProductionApplyStyleProfileBody):
        return op_production_apply_style_profile(slug, body)

    @app.post("/api/agent/studio_production_apply_style_profile")
    def agent_production_apply_style_profile(production: str, body: ProductionApplyStyleProfileBody):
        """Apply a style profile (rhythm, shot structure, camera hints, palette) to a production
        without copying or reusing the reference's original video files.

        Keywords: apply style profile, video style transfer, grammar, aplicar perfil de estilo.
        """
        return agent("studio_production_apply_style_profile", production, lambda: op_production_apply_style_profile(production, body))

    # --------------------------------------------- Shot Review & Timecoded Comments
    @app.get("/api/productions/{slug}/reference-impact")
    def api_production_reference_impact(slug: str, start_s: float, end_s: float):
        return shot_review_mod.reference_impact(store.data_dir, slug, start_s, end_s)

    @app.get("/api/agent/studio_production_reference_impact")
    def agent_production_reference_impact(production: str, start_s: float, end_s: float):
        """Map a reference time range to shots, current clips, continuations and locks before a retake.

        Keywords: reference video, shot range, tramo de referencia, tomas afectadas.
        """
        return api_production_reference_impact(production, start_s, end_s)

    @app.get("/api/productions/{slug}/shot-comments")
    def api_production_shot_comments(slug: str, shot_key: Optional[str] = None):
        return {"slug": slug, "comments": shot_review_mod.list_shot_comments(store.data_dir, slug, shot_key=shot_key)}

    @app.get("/api/agent/studio_production_shot_comments")
    def agent_production_shot_comments(production: str, shot_key: Optional[str] = None):
        """List review comments for a production, showing timestamp, shot revision, and staleness.

        Keywords: shot comments, review feedback, comentarios de plano, revision.
        """
        return {"slug": production, "comments": shot_review_mod.list_shot_comments(store.data_dir, production, shot_key=shot_key)}

    def op_production_shot_comment(slug: str, body: ShotCommentBody) -> dict[str, Any]:
        comment = shot_review_mod.add_shot_comment(
            store.data_dir,
            slug,
            shot_key=body.shot_key,
            time_s=body.time_s,
            content=body.content,
            author=body.author or "reviewer",
            kind=body.kind or "request_change",
        )
        return {"slug": slug, "comment": comment}

    @app.post("/api/productions/{slug}/shot-comments")
    def api_production_shot_comment(slug: str, body: ShotCommentBody):
        return op_production_shot_comment(slug, body)

    @app.post("/api/agent/studio_production_shot_comment")
    def agent_production_shot_comment(production: str, body: ShotCommentBody):
        """Add a review comment anchored to an exact timestamp and current shot revision in a production.

        Keywords: add shot comment, timecoded feedback, comentario de plano, correccion temporal.
        """
        return agent("studio_production_shot_comment", f"{production}:{body.shot_key}", lambda: op_production_shot_comment(production, body))

    @app.post("/api/productions/{slug}/shot-comments/{comment_id}/resolve")
    def api_production_shot_comment_resolve(slug: str, comment_id: str, body: Optional[ShotCommentResolveBody] = None):
        note = body.note if body else ""
        resolved = shot_review_mod.resolve_shot_comment(store.data_dir, slug, comment_id, note=note or "")
        return {"slug": slug, "comment": resolved}

    @app.post("/api/agent/studio_production_shot_comment_resolve")
    def agent_production_shot_comment_resolve(production: str, comment_id: str, body: ShotCommentResolveBody):
        """Resolve a timecoded shot comment while keeping its historical take identity.

        Keywords: resolve shot comment, review resolution, resolver comentario de plano.
        """
        return agent("studio_production_shot_comment_resolve", comment_id,
                     lambda: api_production_shot_comment_resolve(production, comment_id, body))

    def op_production_regenerate_dependent(slug: str, body: RegenerateDependentBody) -> dict[str, Any]:
        out = shot_review_mod.regenerate_dependent_shots(
            store.data_dir,
            slug,
            target_keys=body.keys,
            reason=body.reason or "",
            stage=body.stage or "clips",
            force=bool(body.force),
        )
        if body.run and (out["regenerated_shots"] or out["chained_dropped"]):
            out["job"] = engine.job_view(queue_production(slug))
        return {**out, "production": production_view(slug)}

    @app.post("/api/productions/{slug}/regenerate-dependent")
    def api_production_regenerate_dependent(slug: str, body: RegenerateDependentBody):
        return op_production_regenerate_dependent(slug, body)

    @app.post("/api/agent/studio_production_regenerate_dependent")
    def agent_production_regenerate_dependent(production: str, body: RegenerateDependentBody):
        """Selectively regenerate target shots and their downstream dependent continuation chains
        while strictly preserving all other approved and unrelated shots.

        Keywords: selective retake, regenerate dependent, preserve approved shots, regeneracion dependiente.
        """
        return agent("studio_production_regenerate_dependent", f"{production}:{','.join(body.keys)}", lambda: op_production_regenerate_dependent(production, body))


    def production_preflight(slug: str) -> dict[str, Any]:
        """What would stop the production's next run, before it starts:
        ComfyUI down (and not started by itself), no music model for a song
        still to compose, no ffmpeg, the GPUs held by another model."""
        state = productions_mod.load_fresh(store.data_dir, slug)
        stages = productions_mod.stages_for(state)
        pending = [s for s in stages if productions_mod.stage_status(state, s) != "done"]
        items: list[dict[str, Any]] = []
        if not pending:
            return {"ok": True, "items": []}
        status = backend.status()
        comfy_needed = any(s in pending for s in ("character", "song", "frames", "clips", "photocards", "visuals", "music"))
        if comfy_needed and not status["comfy"].get("reachable"):
            svc = next((i for i in status["services"]["items"] if i.get("role") == "main" or i.get("kind") == "comfyui"), None)
            startable = bool(svc and svc.get("startable"))
            if status["services"].get("autostart_comfy") and startable:
                items.append({"level": "info", "code": "comfy_autostart",
                              "message": "ComfyUI is not running; it starts by itself when the run needs it (about a minute)"})
            else:
                items.append({"level": "error", "code": "comfy_down", "startable": startable,
                              "message": "ComfyUI is not running" + ("" if startable else
                                                                    f": {(svc or {}).get('problem') or 'set its folder in Backends'}")})
        song = (state.get("spec") or {}).get("song") or {}
        if "song" in pending and state.get("kind") != "short" and not song.get("asset_id") and status["comfy"].get("reachable"):
            if not any(m.get("available") for m in status.get("music") or []):
                items.append({"level": "error", "code": "no_music_model",
                              "message": "no music model is installed in ComfyUI to compose the song: pick a song of yours (Change song)"})
        singing = [sh["key"] for sh in (state.get("spec") or {}).get("shots") or [] if sh.get("sing")]
        if singing and "clips" in pending and status["comfy"].get("reachable"):
            if not engine.s2v_installed(engine._object_info(backend) or {}):
                items.append({"level": "error", "code": "no_s2v",
                              "message": f"shot {', '.join(singing)} sings, but the lip-sync model (Wan 2.2 S2V, its audio encoder "
                                         "and 4-step LoRA) is not installed in ComfyUI"})
            unplaced = [sh["key"] for sh in state["spec"]["shots"] if sh.get("sing") and not productions_mod.shot_span(sh)]
            if unplaced:
                items.append({"level": "error", "code": "sing_needs_span",
                              "message": f"shot {', '.join(unplaced)} sings but is not placed on its lines in the song track"})
        if not status["ffmpeg"]["found"]:
            items.append({"level": "error", "code": "no_ffmpeg", "message": "ffmpeg was not found: the animatic and the cut need it"})
        try:
            mem = backend.memory()
            need = int((mem.get("vram_estimates_mb") or {}).get("wan" if "clips" in pending and "frames" not in pending else "qwen21") or 0)
            gpus = mem.get("gpus") or []
            if gpus and need and max(int(g.get("free_mb") or 0) for g in gpus) < need:
                holders = sorted({str(x.get("label") or x.get("id")) for x in mem.get("services") or []
                                  if x.get("held_mb") and "comfy" not in str(x.get("id"))})
                items.append({"level": "warn", "code": "gpu_busy",
                              "message": f"no GPU has the ~{need // 1024} GB this needs free"
                                         + (f"; {', '.join(holders)} holds memory (stop it in the header's GPU panel)" if holders else ""),
                              "holders": holders})
        except Exception:  # noqa: BLE001 - the memory view is a hint, never a blocker
            pass
        workflows = None
        try:  # the workflow checklist: informational (a warning at most), never a new blocker
            workflows = _production_workflow_preflight(state)
            hard = sum(1 for r in workflows["workflows"] for m in r["models"] if m.get("ok") is False and not m.get("fallback"))
            if workflows["missing_nodes"] or hard:
                items.append({"level": "warn", "code": "workflow_missing",
                              "message": f"the workflows this run uses miss {workflows['missing_nodes']} node(s) and {hard} "
                                         "model file(s) in ComfyUI: see the workflow checklist"})
        except Exception:  # noqa: BLE001
            logger.debug("workflow preflight failed", exc_info=True)
        return {"ok": not any(i["level"] == "error" for i in items), "items": items, "workflows": workflows}

    @app.get("/api/productions/{slug}/preflight")
    def production_preflight_route(slug: str):
        return production_preflight(slug)

    # ------------------------------------------- workflow preflight (nodes and model files against /object_info)

    def _preflight_object_info(profile=None) -> tuple[dict[str, Any], str]:
        """Live /object_info without starting ComfyUI, else the last saved copy, else nothing (every item unknown)."""
        path = engine.object_info_cache_path(backend.data_dir, profile)
        try:
            if profile:
                if profile["state"] == "ready":
                    with template_engines.bind_profile(backend, profile):
                        info = engine._object_info(backend, autostart=False, use_cache=False)
                else:
                    info = {}
            else:
                info = engine._object_info(backend, autostart=False, use_cache=False)
            if info:
                return info, "live"
        except Exception:  # noqa: BLE001 - ComfyUI off: fall back to the cache, then to "unknown"
            pass
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached:
                return cached, "cache"
        except (OSError, ValueError):
            pass
        return {}, "none"

    def _check_template(name: str, default_info: dict[str, Any], default_source: str | None) -> dict[str, Any]:
        profile = template_engines.template_profile(name) if not demo else None
        info, source = _preflight_object_info(profile) if profile or default_source is None else (default_info, default_source)
        report = wf_preflight.check_template(name, store.data_dir, info, source)
        return {**report, "engine_service": profile} if profile else report

    def production_workflows(state: dict[str, Any], info: dict[str, Any]) -> list[str]:
        """The ComfyUI templates the production's pending stages will use, resolved like the run resolves them."""
        pending = [s for s in productions_mod.stages_for(state) if productions_mod.stage_status(state, s) != "done"]
        spec = state.get("spec") or {}
        names: list[Optional[str]] = []
        if any(s in pending for s in ("character", "frames", "photocards", "visuals")):
            tm = engine.ENGINE_TEMPLATES.get(engine.resolve_image_engine(info, spec.get("engine")), {})
            names += [tm.get("txt2img"), tm.get("edit")]
        song = spec.get("song") or {}
        if "song" in pending and state.get("kind") != "short" and song and not song.get("asset_id"):
            names.append("ace15_song")
        if "clips" in pending:
            scene_controls = [shot["scene_control"] for shot in spec.get("shots") or [] if shot.get("scene_control")]
            if scene_controls:
                names.extend(scene_shots.clip_template(control) for control in scene_controls)
            else:
                tmpl = (spec.get("clip_settings") or {}).get("template") or "auto_clip"
                names.append(engine.clip_template(info) if tmpl in ("auto_clip", "auto") else tmpl)
                if any(sh.get("sing") for sh in spec.get("shots") or []):
                    names.append(engine.sing_template(info, 5.0))
        return [n for n in dict.fromkeys(names) if n]

    def _production_workflow_preflight(state: dict[str, Any]) -> dict[str, Any]:
        # An anchored scene spells out its video templates without probing the legacy endpoint.
        info, source = ({}, None) if state.get("kind") == "scene" else _preflight_object_info()
        reports = [_check_template(name, info, source) for name in production_workflows(state, info)]
        return wf_preflight.summary(reports, wf_preflight.report_source(reports, source or "none"))

    def op_workflow_preflight(body: WorkflowPreflightBody) -> dict[str, Any]:
        if body.template and not body.production:
            profile = template_engines.template_profile(body.template) if not demo else None
            info, source = _preflight_object_info(profile)
            report = wf_preflight.check_template(body.template, store.data_dir, info, source)
            reports = [{**report, "engine_service": profile} if profile else report]
        elif body.production:
            state = productions_mod.load_fresh(store.data_dir, body.production)
            out = _production_workflow_preflight(state)
            return {**out, "production": body.production}
        elif body.workflow:
            info, source = _preflight_object_info()
            workflow = body.workflow
            if comfy_driver._looks_like_ui_format(workflow):
                if not info:
                    raise engine.EngineError("comfy_down", "a UI-format workflow needs ComfyUI's node list: start ComfyUI once "
                                                           "(or export the workflow in API format)")
                workflow = engine.convert_mod.ui_to_api(workflow, info)
            reports = [wf_preflight.check(workflow, info, source, label="workflow")]
        else:
            raise engine.EngineError("missing_argument", "give a production, a template or a workflow")
        out = wf_preflight.summary(reports, source)
        if source != "live":
            out["note"] = out["copy_text"] if source in ("none", "cache") else "See the source for each workflow."
        return out

    @app.post("/api/workflows/preflight")
    def workflow_preflight_route(body: WorkflowPreflightBody):
        return op_workflow_preflight(body)

    @app.post("/api/agent/workflow_preflight")
    def agent_workflow_preflight(body: WorkflowPreflightBody):
        return agent("workflow_preflight", body.production or body.template or "workflow", lambda: op_workflow_preflight(body))
    # -- end workflow preflight

    # ---------------------------------------------------- Manim scenes (manim_scene.py): ManimGX code -> a video clip of the project

    def _manim_chat() -> Optional[Callable[..., str]]:
        hook = (getattr(app.state, "short_hooks", None) or {}).get("chat")
        if hook:
            return hook
        try:
            return mv_planner.writer_chat(backend, busy=_renders_on_llm_gpus)
        except Exception:  # noqa: BLE001 - no model: only code is accepted, and the error says so
            return None

    def op_manim_render(body: ManimRenderBody) -> dict[str, Any]:
        if not body.project:
            raise engine.EngineError("project_required", "name the project the clip goes into (project)")
        store.get_project(body.project)
        has_code = bool((body.code or "").strip())
        if not has_code and not (body.description or "").strip():
            raise manim_mod.ManimError("empty_scene", "give the scene code or a description of what to draw")
        manim_mod.quality_settings(body.quality, body.width, body.height, body.fps, body.preset, body.crf)
        if has_code:
            manim_mod.static_check(body.code, body.scene)      # a broken scene is refused here, with its line, before it queues
        if not manim_mod.venv_python(store.data_dir).is_file():
            raise manim_mod.ManimError("manim_not_installed", "the ManimGX engine is not installed; install it with "
                                       "manim_engine(action='install') or the Install button on the Manim scenes panel")
        params = {"project_id": body.project, "code": body.code if has_code else None, "description": (body.description or "").strip(),
                  "scene": body.scene, "name": body.name, "quality": body.quality, "width": body.width, "height": body.height,
                  "fps": body.fps, "preset": body.preset, "crf": body.crf, "language": body.language or ""}
        job = queue.enqueue("manim_render", "cpu", params, project_id=body.project)
        return {"job": wait(job, body.wait_s)}

    def op_manim_check(body: ManimCheckBody) -> dict[str, Any]:
        has_code = bool((body.code or "").strip())
        return manim_mod.check_in_project(store, body.project, code=body.code, description=(body.description or ""), scene=body.scene,
                                          times=body.times, chat=None if has_code else _manim_chat(), language=body.language or "")

    def op_manim_engine(body: ManimEngineBody) -> dict[str, Any]:
        if body.action == "status":
            return manim_mod.status(store.data_dir)
        if body.action != "install":
            raise engine.EngineError("bad_action", "action is 'status' or 'install'")
        current = manim_mod.status(store.data_dir)
        if current["installed"]:
            return {**current, "already_installed": True}
        return {"job": wait(queue.enqueue("install_manim_engine", "cpu", {}), body.wait_s)}

    @app.get("/api/manim/status")
    def manim_status():
        return manim_mod.status(store.data_dir)

    @app.get("/api/manim/examples")
    def manim_examples_route():
        return manim_mod.examples()

    @app.post("/api/manim/engine")
    def manim_engine_route(body: ManimEngineBody):
        out = op_manim_engine(body)
        return {**out, "job": engine.job_view(out["job"])} if "job" in out else out

    @app.post("/api/manim/check")
    def manim_check_route(body: ManimCheckBody):
        return op_manim_check(body)

    @app.post("/api/projects/{project_id}/manim/render")
    def project_manim_render(project_id: str, body: ManimRenderBody):
        body.project = project_id
        return {"job": engine.job_view(op_manim_render(body)["job"])}

    @app.post("/api/agent/manim_render")
    def agent_manim_render(body: ManimRenderBody):
        return agent("manim_render", f"{body.project}:{(body.description or body.scene or 'code')[:80]}",
                     lambda: {"job": job_result(op_manim_render(body)["job"])})

    @app.post("/api/agent/manim_check")
    def agent_manim_check(body: ManimCheckBody):
        return agent("manim_check", (body.description or body.scene or "code")[:100], lambda: op_manim_check(body))

    @app.get("/api/agent/manim_examples")
    def agent_manim_examples():
        return agent("manim_examples", "", manim_mod.examples)

    @app.post("/api/agent/manim_engine")
    def agent_manim_engine(body: ManimEngineBody):
        def run() -> dict[str, Any]:
            out = op_manim_engine(body)
            return {**out, "job": job_result(out["job"])} if "job" in out else out
        return agent("manim_engine", body.action, run)
    # -- end Manim scenes

    # ---------------------------------------------------- promo from a web page (promo_web.py): brand scan, script, checks, render, sound

    @app.post("/api/agent/website_walkthrough")
    def agent_website_walkthrough(body: WalkthroughBody):
        def run():
            spec = walkthrough_mod.plan(body.url, body.steps, body.title, body.hold_s)
            project = store.get_project(body.project) if body.project else store.create_project(body.title or "Website walkthrough")
            job = queue.enqueue("website_walkthrough", "cpu", {**spec, "project_id": project["id"]}, project_id=project["id"])
            return {"project_id": project["id"], "job": job_result(wait(job, body.wait_s))}
        return agent("website_walkthrough", body.url[:100], run)

    def op_brand_scan(body: BrandScanBody) -> dict[str, Any]:
        return promo_mod.scan_for_project(store, body.url, body.project)

    def op_promo(body: PromoBody) -> dict[str, Any]:
        if not body.project:
            raise engine.EngineError("project_required", "name the project the promo goes into (project)")
        store.get_project(body.project)
        promo_compose_mod.check_request(body.length_s, body.formats, body.vibe, body.fps)
        if not (body.url or "").strip() and not body.kit_id:
            raise engine.EngineError("url_required", "give the address of the web page (url) or a saved brand kit (kit_id)")
        if body.url:
            promo_brand_mod.normalise_url(body.url)
        if body.kit_id:
            promo_brand_mod.load_kit(store.data_dir, body.kit_id)
        if body.music_asset_id and store.get_asset(body.music_asset_id)["kind"] != "audio":
            raise engine.EngineError("bad_music", "music_asset_id must be an audio asset of the project")
        custom = promo_compose_mod.check_custom({k: getattr(body, k) for k in ("headlines", "script", "hook", "hook_sub", "value", "cta", "cta_text")
                                                 if getattr(body, k) is not None})
        params = {"project_id": body.project, "url": body.url, "kit_id": body.kit_id, "length_s": body.length_s, "formats": body.formats or ["16:9", "9:16"],
                  "vibe": body.vibe, "fps": body.fps, "language": body.language or "auto", "music_asset_id": body.music_asset_id, "custom": custom}
        job = queue.enqueue("promo_render", "cpu", params, project_id=body.project)
        return {"job": wait(job, body.wait_s)}

    @app.get("/api/promo/options")
    def promo_options():
        return {"vibes": {k: {"label": v["label"], "bpm": v["bpm"], "about": v["about"], "sound": promo_compose_mod.look_of(k)["sound"],
                              "transition": promo_compose_mod.look_of(k)["transition"]} for k, v in promo_compose_mod.VIBES.items()},
                "min_hold_s": promo_compose_mod.MIN_HOLD_S, "custom_script": ["headlines", "script", "hook", "hook_sub", "value", "cta", "cta_text"],
                "formats": {k: {"width": w, "height": h} for k, (w, h) in promo_compose_mod.FORMATS.items()}, "fps": [24, 25, 30, 50, 60],
                "length_s": {"min": promo_compose_mod.MIN_LENGTH_S, "max": promo_compose_mod.MAX_LENGTH_S, "default": 30}}

    @app.get("/api/promo/kits")
    def promo_kits():
        return {"items": promo_brand_mod.list_kits(store.data_dir)}

    @app.get("/api/promo/kits/{kit_id}")
    def promo_kit(kit_id: str):
        return promo_brand_mod.load_kit(store.data_dir, kit_id)

    @app.post("/api/brand/scan")
    def brand_scan_route(body: BrandScanBody):
        return op_brand_scan(body)

    @app.post("/api/projects/{project_id}/promo")
    def project_promo(project_id: str, body: PromoBody):
        body.project = project_id
        return {"job": engine.job_view(op_promo(body)["job"])}

    @app.post("/api/contact-sheet")
    def contact_sheet_route(body: PromoSheetBody):
        return promo_mod.contact_sheet_for_asset(store, body.asset_id, fps=body.fps, columns=body.columns)

    @app.post("/api/agent/brand_scan")
    def agent_brand_scan(body: BrandScanBody):
        return agent("brand_scan", body.url[:100], lambda: op_brand_scan(body))

    @app.post("/api/agent/promo_from_url")
    def agent_promo_from_url(body: PromoBody):
        return agent("promo_from_url", f"{body.project}:{(body.url or body.kit_id or '')[:80]}", lambda: {"job": job_result(op_promo(body)["job"])})

    @app.post("/api/agent/contact_sheet")
    def agent_contact_sheet(body: PromoSheetBody):
        return agent("contact_sheet", body.asset_id, lambda: promo_mod.contact_sheet_for_asset(store, body.asset_id, fps=body.fps, columns=body.columns))
    # -- end promo from a web page

    # ---------------------------------------------------- edit plans: plan -> run -> verify (edit_plans.py)

    queue.register("edit_plan_run", lambda job, p: edit_plans_mod.run_job(store, job, p))

    def op_edit_plan(body: EditPlanBody, full: bool = True) -> dict[str, Any]:
        return edit_plans_mod.view(edit_plans_mod.create(store, body.project, body.edit, body.name), full=full)

    def op_edit_run(body: EditRunBody) -> dict[str, Any]:
        plan = edit_plans_mod.load(store.data_dir, body.plan_id)
        changed = edit_plans_mod.check_inputs(store, plan)
        if changed:
            raise engine.EngineError("inputs_changed", "the plan's inputs changed since it was planned ("
                                     + ", ".join(f"{c['name']}: {'/'.join(c['what'])}" for c in changed[:6])
                                     + "); plan again to review the new commands")
        job = wait(queue.enqueue("edit_plan_run", "cpu", {"plan_id": body.plan_id}, project_id=plan["project_id"]), body.wait_s)
        return {"plan_id": body.plan_id, "job": job_result(job)}

    def op_edit_verify(body: EditVerifyBody) -> dict[str, Any]:
        asset_id = body.asset_id
        if not asset_id and body.plan_id:
            runs = edit_plans_mod.load(store.data_dir, body.plan_id).get("runs") or []
            asset_id = runs[-1]["asset_id"] if runs else None
        if not asset_id:
            raise engine.EngineError("missing_argument", "give the video's asset_id, or a plan_id that has been run")
        return edit_plans_mod.verify(store, asset_id, body.platform, sheet=body.contact_sheet)

    def op_contact_sheet(body: ContactSheetBody) -> dict[str, Any]:
        return edit_plans_mod.contact_sheet(store, body.asset_id, every_n=body.every_n, count=body.count,
                                            columns=body.columns, width=body.width)

    @app.post("/api/edit-plans")
    def edit_plan_create(body: EditPlanBody):
        return op_edit_plan(body)

    @app.get("/api/edit-plans")
    def edit_plan_list(project: Optional[str] = None, limit: int = 30):
        return {"items": edit_plans_mod.list_plans(store.data_dir, project, max(1, min(100, limit)))}

    @app.get("/api/edit-plans/{plan_id}")
    def edit_plan_get(plan_id: str):
        return edit_plans_mod.view(edit_plans_mod.load(store.data_dir, plan_id), full=True)

    @app.post("/api/edit-plans/{plan_id}/run")
    def edit_plan_run(plan_id: str, wait_s: float = 0):
        return op_edit_run(EditRunBody(plan_id=plan_id, wait_s=wait_s))

    def op_edit_plan_delete(body: EditPlanDeleteBody) -> dict[str, Any]:
        return edit_plans_mod.delete(store, body.plan_id, outputs=body.outputs)

    @app.delete("/api/edit-plans/{plan_id}")
    def edit_plan_delete(plan_id: str, outputs: bool = True):
        return op_edit_plan_delete(EditPlanDeleteBody(plan_id=plan_id, outputs=outputs))

    @app.post("/api/edit-plans/verify")
    def edit_plan_verify(body: EditVerifyBody):
        return op_edit_verify(body)

    @app.post("/api/assets/{asset_id}/contact-sheet")
    def asset_contact_sheet(asset_id: str, body: ContactSheetBody):
        return op_contact_sheet(body.model_copy(update={"asset_id": asset_id}))

    @app.post("/api/agent/edit_plan")
    def agent_edit_plan(body: EditPlanBody):
        return agent("edit_plan", body.project, lambda: op_edit_plan(body, full=False))

    @app.post("/api/agent/edit_run_plan")
    def agent_edit_run_plan(body: EditRunBody):
        return agent("edit_run_plan", body.plan_id, lambda: op_edit_run(body))

    @app.post("/api/agent/edit_plan_delete")
    def agent_edit_plan_delete(body: EditPlanDeleteBody):
        return agent("edit_plan_delete", body.plan_id, lambda: op_edit_plan_delete(body))

    @app.post("/api/agent/edit_verify")
    def agent_edit_verify(body: EditVerifyBody):
        return agent("edit_verify", body.asset_id or body.plan_id or "", lambda: op_edit_verify(body))

    @app.post("/api/agent/edit_contact_sheet")
    def agent_edit_contact_sheet(body: ContactSheetBody):
        return agent("edit_contact_sheet", body.asset_id, lambda: op_contact_sheet(body))
    # -- end edit plans

    # ---------------------------------------------------- continuity bible, segment repair, join review (continuity.py, segment_repair.py)

    def _bible_speak(spec: dict[str, Any], text: str) -> tuple[bytes, str]:
        """A bible voice entry's voice_id is a library voice when there is one with that id, else the engine's own voice
        reference (its settings may name the engine)."""
        spec = dict(spec or {})
        vid = spec.get("voice_id")
        if vid:
            try:
                store.get_studio_voice(vid)
            except Exception:  # noqa: BLE001 - not a library voice
                spec.pop("voice_id", None)
                spec.setdefault("voice_ref", vid)
        try:
            return voice_lab.synthesize_with_spec(store, _tts_engines, spec, text)
        except voice_lab.VoiceLabError as exc:
            raise engine.EngineError("voice_unavailable", f"the bible's voice could not speak the line: {exc}") from None

    def _take_job(job: dict[str, Any]) -> dict[str, Any]:
        while True:
            job = queue.wait_for(job["id"], 600)
            if job["state"] == "done":
                return job
            if job["state"] in ("failed", "error", "cancelled"):
                raise engine.EngineError("take_failed", f"{job.get('type')} {job['id']}: {job.get('message') or job['state']}")

    def _first_asset(job: dict[str, Any], kind: str) -> str:
        for aid in job.get("asset_ids") or []:
            try:
                if store.get_asset(aid)["kind"] == kind:
                    return aid
            except NotFound:
                continue
        raise engine.EngineError("take_failed", f"job {job['id']} made no {kind}")

    def _regen_generate(item: dict[str, Any], progress: Callable[..., None]) -> dict[str, Any]:
        """A new take of a stale shot through the normal render queue: a start frame from the prompt and the references
        (unless the shot has a reference image to start from), then a clip of the stale span from that frame."""
        project, jobs = item["project_id"], []
        start = item.get("start_image")
        if not start:
            progress(0.05, "making a start frame")
            job = _take_job(op_generate(project, GenerateImageBody(prompt=item["prompt"], count=1))["job"])
            jobs.append(job["id"])
            start = _first_asset(job, "image")
        progress(0.2, "making the clip")
        job = _take_job(op_generate(project, GenerateImageBody(
            prompt=item["prompt"], template="auto_clip", reference_asset_id=start, count=1,
            template_params={"seconds": max(1.0, float(item["seconds"]))}))["job"])
        jobs.append(job["id"])
        return {"asset_id": _first_asset(job, "video"), "kind": "studio", "start_image": start, "jobs": jobs}

    queue.register(to_order.JOB, lambda job, p: to_order.picture_job(store, app.state.studio, job, job["params"], p))
    queue.register("segment_repair", lambda job, p: segment_repair_mod.run_job(store, job, p, speak=_bible_speak))
    queue.register("continuity_regenerate", lambda job, p: regen_mod.run_job(store, job, p, _regen_generate))
    queue.register("continuity_apply_clip", lambda job, p: regen_mod.run_apply_job(store, job, p))

    def op_regenerate(body: RegenerateBody) -> dict[str, Any]:
        if body.action == "plan":
            return regen_mod.plan(store, body.bible_id, body.shot_ids)
        bible = continuity_mod.load(store.data_dir, body.bible_id)
        if body.action == "use_clip":
            if not (body.shot_id and body.clip_asset_id):
                raise engine.EngineError("missing_argument", "use_clip needs shot_id and clip_asset_id (the new take)")
            store.get_asset(body.clip_asset_id)
            params = body.model_dump(include={"bible_id", "shot_id", "clip_asset_id", "clip_in_s", "ranges", "transition", "crossfade_s"})
            job = wait(queue.enqueue("continuity_apply_clip", "cpu", params, project_id=bible["project_id"]), body.wait_s)
            return {"bible_id": body.bible_id, "job": job_result(job)}
        planned = regen_mod.plan(store, body.bible_id, body.shot_ids)
        if not planned["items"]:
            raise engine.EngineError("not_stale", "no stale shot to regenerate")
        params = {"bible_id": body.bible_id, "shot_ids": body.shot_ids, "transition": body.transition}
        job = wait(queue.enqueue("continuity_regenerate", "cpu", params, project_id=bible["project_id"]), body.wait_s)
        return {"bible_id": body.bible_id, "plan": planned, "job": job_result(job)}

    @app.post("/api/continuity/{bible_id}/regenerate")
    def continuity_regenerate(bible_id: str, body: RegenerateBody):
        return op_regenerate(body.model_copy(update={"bible_id": bible_id}))

    @app.post("/api/agent/continuity_regenerate")
    def agent_continuity_regenerate(body: RegenerateBody):
        return agent("continuity_regenerate", f"{body.bible_id}:{body.action}", lambda: op_regenerate(body))

    def op_continuity_bible(body: ContinuityBibleBody) -> dict[str, Any]:
        if body.action == "list":
            return {"items": continuity_mod.list_bibles(store.data_dir, body.project)}
        if body.action == "create":
            if not body.project:
                raise engine.EngineError("missing_argument", "create needs a project")
            return continuity_mod.view(continuity_mod.create(store, body.project, body.name or "Continuity bible",
                                                             body.production, body.identity, body.timing))
        if not body.bible_id:
            raise engine.EngineError("missing_argument", f"{body.action} needs a bible_id")
        if body.action == "delete":
            return continuity_mod.delete_bible(store.data_dir, body.bible_id)
        if body.action == "update":
            out = {}
            for key, fields in (("identity", body.identity), ("timing", body.timing)):
                if fields:
                    out[key] = continuity_mod.upsert_entry(store, body.bible_id, key, fields)
            if out:
                return {**continuity_mod.view(continuity_mod.load(store.data_dir, body.bible_id)), "changes": out}
        return continuity_mod.view(continuity_mod.load(store.data_dir, body.bible_id))

    def op_continuity_entry(body: ContinuityEntryBody) -> dict[str, Any]:
        if body.action == "remove":
            return continuity_mod.remove_entry(store, body.bible_id, body.entry_id)
        if body.action == "history":
            return {"entry_id": body.entry_id, "history": continuity_mod.entry_history(
                continuity_mod.load(store.data_dir, body.bible_id), body.entry_id)}
        return continuity_mod.upsert_entry(store, body.bible_id, body.entry_id, body.fields, body.note)

    def op_continuity_shot(body: ContinuityShotBody) -> dict[str, Any]:
        if body.action == "correct":
            if not body.text:
                raise engine.EngineError("missing_argument", "correct needs text")
            return continuity_mod.add_correction(store, body.bible_id, body.text, body.shot_id, body.start_s, body.end_s, body.region)
        if not body.shot_id:
            raise engine.EngineError("missing_argument", f"{body.action} needs a shot_id")
        if body.action == "remove":
            return continuity_mod.remove_shot(store, body.bible_id, body.shot_id)
        if body.action == "accept_clip":
            if not body.asset_id:
                raise engine.EngineError("missing_argument", "accept_clip needs the clip's asset_id")
            return continuity_mod.accept_clip(store, body.bible_id, body.shot_id, body.asset_id, body.operation,
                                              body.references, body.entries, body.note)
        return continuity_mod.upsert_shot(store, body.bible_id, body.shot_id, body.fields)

    def op_repair_segment(body: RepairSegmentBody) -> dict[str, Any]:
        params = body.model_dump(exclude={"wait_s"})
        project_id = store.get_asset(body.asset_id)["project_id"]
        job = wait(queue.enqueue("segment_repair", "cpu", params, project_id=project_id), body.wait_s)
        return {"asset_id": body.asset_id, "job": job_result(job)}

    def op_review_join(body: ReviewJoinBody) -> dict[str, Any]:
        return segment_repair_mod.review_join(store, body.asset_id, body.seams_s, body.thresholds, body.expected_duration_s,
                                              body.expected_frames, body.strips)

    def op_consistency(body: ConsistencyBody) -> dict[str, Any]:
        return continuity_mod.check_consistency(store, body.bible_id, body.shot_ids, body.delta_e_warn, body.hist_warn)

    @app.post("/api/continuity/repair")
    def continuity_repair(body: RepairSegmentBody):
        return op_repair_segment(body)

    @app.post("/api/continuity/review-join")
    def continuity_review_join(body: ReviewJoinBody):
        return op_review_join(body)

    @app.post("/api/continuity/consistency")
    def continuity_consistency(body: ConsistencyBody):
        return op_consistency(body)

    @app.post("/api/continuity")
    def continuity_create(body: ContinuityBibleBody):
        return op_continuity_bible(body.model_copy(update={"action": "create"}))

    @app.get("/api/continuity")
    def continuity_list(project: Optional[str] = None):
        return op_continuity_bible(ContinuityBibleBody(action="list", project=project))

    @app.get("/api/continuity/{bible_id}")
    def continuity_get(bible_id: str):
        return op_continuity_bible(ContinuityBibleBody(action="get", bible_id=bible_id))

    @app.put("/api/continuity/{bible_id}")
    def continuity_update(bible_id: str, body: ContinuityBibleBody):
        return op_continuity_bible(body.model_copy(update={"action": "update", "bible_id": bible_id}))

    @app.delete("/api/continuity/{bible_id}")
    def continuity_delete(bible_id: str):
        return op_continuity_bible(ContinuityBibleBody(action="delete", bible_id=bible_id))

    @app.put("/api/continuity/{bible_id}/entries/{entry_id}")
    def continuity_entry_put(bible_id: str, entry_id: str, body: ContinuityEntryBody):
        return op_continuity_entry(body.model_copy(update={"bible_id": bible_id, "entry_id": entry_id, "action": "upsert"}))

    @app.delete("/api/continuity/{bible_id}/entries/{entry_id}")
    def continuity_entry_delete(bible_id: str, entry_id: str):
        return op_continuity_entry(ContinuityEntryBody(bible_id=bible_id, entry_id=entry_id, action="remove"))

    @app.get("/api/continuity/{bible_id}/entries/{entry_id}/history")
    def continuity_entry_history(bible_id: str, entry_id: str):
        return op_continuity_entry(ContinuityEntryBody(bible_id=bible_id, entry_id=entry_id, action="history"))

    @app.put("/api/continuity/{bible_id}/shots/{shot_id}")
    def continuity_shot_put(bible_id: str, shot_id: str, body: ContinuityShotBody):
        return op_continuity_shot(body.model_copy(update={"bible_id": bible_id, "shot_id": shot_id, "action": "upsert"}))

    @app.delete("/api/continuity/{bible_id}/shots/{shot_id}")
    def continuity_shot_delete(bible_id: str, shot_id: str):
        return op_continuity_shot(ContinuityShotBody(bible_id=bible_id, shot_id=shot_id, action="remove"))

    @app.post("/api/continuity/{bible_id}/shots/{shot_id}/clip")
    def continuity_shot_clip(bible_id: str, shot_id: str, body: ContinuityShotBody):
        return op_continuity_shot(body.model_copy(update={"bible_id": bible_id, "shot_id": shot_id, "action": "accept_clip"}))

    @app.post("/api/continuity/{bible_id}/corrections")
    def continuity_correction(bible_id: str, body: ContinuityShotBody):
        return op_continuity_shot(body.model_copy(update={"bible_id": bible_id, "action": "correct"}))

    @app.post("/api/agent/continuity_bible")
    def agent_continuity_bible(body: ContinuityBibleBody):
        return agent("continuity_bible", body.bible_id or body.project or "", lambda: op_continuity_bible(body))

    @app.post("/api/agent/continuity_entry")
    def agent_continuity_entry(body: ContinuityEntryBody):
        return agent("continuity_entry", f"{body.bible_id}/{body.entry_id}", lambda: op_continuity_entry(body))

    @app.post("/api/agent/continuity_shot")
    def agent_continuity_shot(body: ContinuityShotBody):
        return agent("continuity_shot", f"{body.bible_id}/{body.shot_id or ''}", lambda: op_continuity_shot(body))

    @app.post("/api/agent/continuity_repair_segment")
    def agent_continuity_repair(body: RepairSegmentBody):
        return agent("continuity_repair_segment", body.asset_id, lambda: op_repair_segment(body))

    @app.post("/api/agent/continuity_review_join")
    def agent_continuity_review(body: ReviewJoinBody):
        return agent("continuity_review_join", body.asset_id, lambda: op_review_join(body))

    @app.post("/api/agent/continuity_check_consistency")
    def agent_continuity_consistency(body: ConsistencyBody):
        return agent("continuity_check_consistency", body.bible_id, lambda: op_consistency(body))
    # -- end continuity

    # ---------------------------------------------------- treatment-first productions (treatment.py)

    def _treatment_chat() -> Optional[Callable[..., str]]:
        hook = (getattr(app.state, "short_hooks", None) or {}).get("chat")
        if hook:
            return hook
        try:
            return mv_planner.writer_chat(backend, busy=_renders_on_llm_gpus)
        except Exception:  # noqa: BLE001 - no model: the rule draft says why
            return None

    def op_treatment(slug: str, body: TreatmentBody) -> dict[str, Any]:
        out: dict[str, Any] = {"production": slug}
        if body.action == "draft":
            drafted = treatment_mod.draft(_treatment_chat(), productions_mod.load_fresh(store.data_dir, slug),
                                          body.language, body.notes)  # the model call happens outside the lock
        with productions_mod.lock_for(slug):
            state = productions_mod.load_state(store.data_dir, slug)
            if body.action == "draft":
                treatment_mod.replace_draft(state, drafted)
                productions_mod.log(state, "treatment", "drafted", source=drafted["source"])
            elif body.action == "update":
                if not isinstance(body.treatment, dict):
                    raise engine.EngineError("missing_argument", "update needs the edited treatment")
                treatment_mod.set_treatment(state, body.treatment)
                productions_mod.log(state, "treatment", "edited")
            elif body.action == "approve":
                treatment_mod.approve(state)
                productions_mod.log(state, "treatment", "approved")
            if body.action != "get":
                productions_mod.save_state(store.data_dir, state)
            out["treatment"] = state.get("treatment")
            status, stage = state.get("status"), state.get("stage")
        # continuing a production paused at another review (song, script, animatic) would approve that review too
        if (body.action == "approve" and body.run and status in ("awaiting_review", "queued", "failed", "cancelled")
                and (status != "awaiting_review" or stage == "treatment")):
            out["job"] = op_production_continue(slug)["job"]
        out["status"] = productions_mod.load_fresh(store.data_dir, slug).get("status")
        return out

    @app.post("/api/productions/{slug}/treatment")
    def production_treatment_route(slug: str, body: TreatmentBody):
        return op_treatment(slug, body)

    @app.get("/api/productions/{slug}/treatment")
    def production_treatment_get(slug: str):
        return op_treatment(slug, TreatmentBody(action="get"))

    @app.post("/api/agent/production_treatment_draft")
    def agent_production_treatment(production: str, body: TreatmentBody):
        return agent("production_treatment_draft", f"{production}:{body.action}", lambda: op_treatment(production, body))

    def _storyboard_still(state: dict[str, Any], key: str, jobs: dict[str, str]) -> Optional[str]:
        """A shot's still: the production's own chosen frame, else the one a storyboard job made for it."""
        best = ((((state.get("done") or {}).get("frames") or {}).get("items") or {}).get(key) or {}).get("best")
        if best:
            return best
        if jobs.get(key):
            try:
                job = store.get_job(jobs[key])
            except Exception:  # noqa: BLE001 - a forgotten job: draw the placeholder
                return None
            ids = (engine.job_view(job).get("asset_ids") or []) if job["state"] == "done" else []
            return ids[0] if ids else None
        return None

    def op_storyboard_sheet(slug: str, body: StoryboardSheetBody) -> dict[str, Any]:
        from PIL import Image as PILImage

        state = productions_mod.load_fresh(store.data_dir, slug)
        project = state.get("project_id")
        if not project:
            raise engine.EngineError("no_project", "the production has no project yet: create it with a project")
        t = state.get("treatment")
        note = None
        if not t:
            t, note = treatment_mod.rules_draft(state), "no treatment yet: the sheet follows the planned shots"
        board = dict(t.get("storyboard") or {})
        jobs = dict(board.get("jobs") or {})
        spec = state.get("spec") or {}
        prompts = {str(sh.get("key")): sh.get("prompt") for sh in spec.get("shots") or []}
        shots = treatment_mod.key_shots(t)
        queued: list[str] = []
        if body.generate:
            reachable = bool((backend.status().get("comfy") or {}).get("reachable"))
            missing = [s for s in shots if not _storyboard_still(state, str(s["key"]), jobs)]
            if missing and not reachable:
                note = "ComfyUI is not running: the shots without a still are drawn from their text"
            for s in missing if reachable else []:
                look = (spec.get("world") or {}).get("look") or ""
                prompt = prompts.get(str(s["key"])) or f"{s['framing']} shot, {s['camera']}, {s.get('why') or ''}"
                res = op_generate(project, GenerateImageBody(prompt=f"{prompt}, {look}".strip(", "), width=768, height=432))
                jobs[str(s["key"])] = res["job"]["id"]
                queued.append(res["job"]["id"])
        stills, used = {}, 0
        for s in shots:
            aid = _storyboard_still(state, str(s["key"]), jobs)
            if aid:
                try:
                    with PILImage.open(store.data_dir / store.get_asset(aid)["file_path"]) as im:
                        stills[str(s["key"])] = im.convert("RGB")
                    used += 1
                except Exception:  # noqa: BLE001 - an unreadable still becomes a placeholder
                    pass
        sheet = treatment_mod.sheet_image(t, stills, productions_mod.display_name(state))
        recipe = {"operation": "storyboard_sheet", "production": slug, "shots": [s["key"] for s in shots],
                  "stills": used, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        asset = engine._save_sheet(store, project, sheet, recipe, f"Storyboard - {productions_mod.display_name(state)}"[:100])
        if state.get("treatment"):
            with productions_mod.lock_for(slug):
                fresh = productions_mod.load_state(store.data_dir, slug)
                if fresh.get("treatment"):
                    fresh["treatment"]["storyboard"] = {"asset_id": asset["id"], "jobs": jobs, "stills": used,
                                                        "placeholders": len(shots) - used}
                    productions_mod.save_state(store.data_dir, fresh)
        return {"production": slug, "asset_id": asset["id"], "shots": len(shots), "stills": used,
                "placeholders": len(shots) - used, "queued_jobs": queued, **({"note": note} if note else {})}

    @app.post("/api/productions/{slug}/storyboard-sheet")
    def production_storyboard_route(slug: str, body: StoryboardSheetBody):
        return op_storyboard_sheet(slug, body)

    @app.post("/api/agent/production_storyboard_sheet")
    def agent_production_storyboard(production: str, body: StoryboardSheetBody):
        return agent("production_storyboard_sheet", production, lambda: op_storyboard_sheet(production, body))
    # -- end treatment

    @app.put("/api/productions/{slug}/song")
    def production_song(slug: str, body: ProductionSongBody):
        return op_production_song(slug, body)

    @app.post("/api/agent/studio_production_song")
    def agent_production_song(production: str, body: ProductionSongBody):
        return agent("studio_production_song", production, lambda: op_production_song(production, body))

    @app.post("/api/productions/{slug}/time-lyrics")
    def production_time_lyrics(slug: str):
        return {**productions_mod.time_lyrics_now(store, slug), "production": production_view(slug)}

    @app.get("/api/agent/studio_production_timing")
    def agent_production_timing(production: str):
        def run() -> dict[str, Any]:
            state = productions_mod.load_fresh(store.data_dir, production)
            timing = productions_mod.shot_timing(store.data_dir, store, state)
            return {"production": production, "duration_s": timing.get("duration_s"), "timed": timing.get("timed"),
                    "song_asset_id": timing.get("song_asset_id"), "lines": timing.get("lines") or [],
                    "sections": [{k: v for k, v in sec.items() if k != "lines"} for sec in timing.get("sections") or []],
                    "spans": timing.get("spans") or {},
                    "shots": {k: [{"start_s": c["start_s"], "duration_s": c["duration_s"]} for c in v]
                              for k, v in (timing.get("shots") or {}).items()}}
        return agent("studio_production_timing", production, run)

    @app.put("/api/productions/{slug}/cast")
    def production_cast(slug: str, body: ProductionCastBody):
        for member in body.cast:
            aid = str(member.get("asset_id") or "") if isinstance(member, dict) else ""
            if aid and store.get_asset(aid)["kind"] != "image":
                raise engine.EngineError("bad_cast", f"cast member {aid} is not an image (take a frame out of a video first)")
        out = productions_mod.set_cast(store.data_dir, slug, body.cast, body.per_shot)
        if body.run and out["redraw"]:
            out["job"] = engine.job_view(queue_production(slug))
        return {**out, "production": production_view(slug)}

    @app.post('/api/agent/studio_production_cast')
    def agent_production_cast(production: str, body: ProductionCastBody):
        return agent('studio_production_cast',production,lambda:production_cast(production,body))

    def op_download(project_id: str, body: DownloadMediaBody) -> dict[str, Any]:
        store.get_project(project_id)
        url = media_download.check_url(body.url)
        for v in (body.start_s, body.end_s):
            if v is not None and not 0 <= v <= 6 * 3600:
                raise engine.EngineError("bad_range", "start_s/end_s are seconds into the video")
        job = queue.enqueue("download_media", "cpu", {"url": url, "audio_only": body.audio_only, "start_s": body.start_s,
                                                       "end_s": body.end_s}, project_id=project_id)
        return {"job": engine.job_view(job)}

    @app.post("/api/projects/{project_id}/download")
    def project_download(project_id: str, body: DownloadMediaBody):
        return op_download(project_id, body)

    @app.post("/api/agent/studio_download_media")
    def agent_download_media(project: str, body: DownloadMediaBody):
        return agent("studio_download_media", body.url[:120], lambda: op_download(project, body))

    @app.post("/api/assets/{asset_id}/frames")
    def asset_frames(asset_id: str, count: int = 6, at_s: Optional[float] = None):
        if at_s is not None:
            return {"items": [engine.frame_at(store, asset_id, at_s)]}
        return {"items": engine.extract_frames(store, asset_id, count)}

    @app.post("/api/agent/studio_video_frames")
    def agent_video_frames(body: VideoFramesBody):
        if body.at_s is not None:
            return agent("studio_video_frames", body.asset_id,
                         lambda: {"items": [engine.frame_at(store, body.asset_id, float(body.at_s))]})
        return agent("studio_video_frames", body.asset_id, lambda: {"items": engine.extract_frames(store, body.asset_id,
                                                                                                    body.count)})

    @app.post("/api/productions/{slug}/continue")
    def production_continue(slug: str, take: Optional[int] = None):
        return op_production_continue(slug, take)

    @app.patch("/api/productions/{slug}/shots")
    def production_shots(slug: str, body: ProductionShotsBody):
        return op_production_shots(slug, body)

    @app.get("/api/productions/{slug}/report")
    def production_report(slug: str):
        path = productions_mod.production_dir(store.data_dir, slug) / "REPORT.md"
        if not path.is_file():
            state = productions_mod.load_state(store.data_dir, slug)
            if productions_mod.is_legacy(state):
                raise NotFound("report", slug)
            path = productions_mod.write_report(store, state)
        return Response(path.read_text(encoding="utf-8"), media_type="text/markdown; charset=utf-8")

    @app.post("/api/productions/{slug}/recipe")
    def production_to_recipe(slug: str, body: RecipeExportBody):
        return recipes_mod.recipe_summary(recipes_mod.export_recipe(store, slug, body.name, overwrite=body.overwrite))

    @app.get("/api/recipes")
    def recipes_list():
        return {"items": recipes_mod.list_recipes(store.data_dir)}

    @app.get("/api/recipes/{name}")
    def recipe_get(name: str):
        return recipes_mod.get_recipe(store.data_dir, name)

    @app.post("/api/recipes/{name}/run")
    def recipe_run(name: str, body: RecipeRunBody):
        return op_recipe_run(name, body)

    @app.get("/api/agent/studio_productions")
    def agent_productions():
        return agent("studio_productions", "", lambda: {"items": productions_mod.list_productions(store.data_dir, job_or_none)[:30]})

    @app.get("/api/agent/studio_production")
    def agent_production(production: str):
        return agent("studio_production", production, lambda: production_view(production))

    @app.post("/api/agent/studio_production_create")
    def agent_production_create(body: ProductionCreateBody):
        return agent("studio_production_create", body.name[:80], lambda: op_production_create(body))

    @app.post("/api/agent/studio_production_continue")
    def agent_production_continue(production: str, take: Optional[int] = None):
        return agent("studio_production_continue", production, lambda: op_production_continue(production, take))

    @app.post("/api/agent/studio_production_shots")
    def agent_production_shots(production: str, body: ProductionShotsBody):
        return agent("studio_production_shots", production, lambda: op_production_shots(production, body))

    # ------------------------------------------------------ graphic shots
    def _shot_of(slug: str, key: str) -> tuple[dict[str, Any], dict[str, Any]]:
        state = productions_mod.load_state(store.data_dir, slug)
        if productions_mod.is_legacy(state):
            raise engine.EngineError("legacy_production", "a scripted production has no graphic shots; run it from a recipe")
        shot = next((x for x in (state.get("spec") or {}).get("shots") or [] if x["key"] == str(key)), None)
        if shot is None:
            raise engine.EngineError("unknown_shot", f"the production has no shot '{key}'")
        return state, shot

    def _graphic_shot_view(slug: str, key: str) -> dict[str, Any]:
        _, shot = _shot_of(slug, key)
        span = productions_mod.shot_span(shot)
        return {"key": shot["key"], "kind": shot.get("kind") or "image", "prompt": shot.get("prompt"),
                **({"graphic": shot["graphic"]} if shot.get("kind") == "graphic" else {}),
                **({"span": {"start_s": span[0], "end_s": span[1]}} if span else {})}

    def op_graphic_shot(body: GraphicShotBody) -> dict[str, Any]:
        slug = body.production
        state = productions_mod.load_state(store.data_dir, slug)
        graphic = {k: v for k, v in {"grammar": body.grammar, "mode": body.mode, "data": body.data, "style": body.style,
                                     "look": body.look, "cues": body.cues, "safe": body.safe, "seed": body.seed,
                                     "suppress_captions": body.suppress_captions}.items() if v is not None}
        existing = next((x for x in (state.get("spec") or {}).get("shots") or [] if x["key"] == str(body.key)), None) if body.key else None
        if body.key and existing is None:
            raise engine.EngineError("unknown_shot", f"the production has no shot '{body.key}' (leave key out to add a new graphic shot)")
        span = None
        if body.start_s is not None or body.end_s is not None:
            old = productions_mod.shot_span(existing) if existing else None
            start = body.start_s if body.start_s is not None else (old[0] if old else None)
            end = body.end_s if body.end_s is not None else (old[1] if old else None)
            if start is None or end is None:
                raise engine.EngineError("graphic_needs_span", "give start_s and end_s: the stretch of the song the graphic covers")
            span = {"start_s": start, "end_s": end}
        if existing:
            change: dict[str, Any] = {"key": existing["key"]}
            if existing.get("kind") != "graphic":
                change["kind"] = "graphic"
            if graphic or change.get("kind"):
                change["graphic"] = graphic
            if span:
                change["span"] = span
        else:
            if not span:
                raise engine.EngineError("graphic_needs_span", "a new graphic shot needs start_s and end_s: the stretch of the song it covers")
            shots = (state.get("spec") or {}).get("shots") or []
            after = body.after if body.after is not None else (shots[-1]["key"] if shots else "start")
            change = {"insert": {"kind": "graphic", "graphic": graphic, "span": span, "after": after}}
        if body.section is not None:
            (change["insert"] if "insert" in change else change)["section"] = body.section
        result = op_production_shots(slug, ProductionShotsBody(changes=[change], run=body.run))
        key = body.key or (result.get("changed") or [None])[0]
        return {"shot": _graphic_shot_view(slug, key) if key else None, **result}

    def op_graphic_render(body: GraphicRenderBody) -> dict[str, Any]:
        if body.what not in graphic_shots.STILLS:
            raise engine.EngineError("bad_render", f"what is one of {', '.join(graphic_shots.STILLS)}")
        if body.aspect is not None and body.aspect not in timeline_mod.ASPECTS:
            raise engine.EngineError("bad_aspect", f"aspect must be one of {', '.join(timeline_mod.ASPECTS)}")
        if not 12 <= int(body.fps) <= 60:
            raise engine.EngineError("bad_fps", "fps must be between 12 and 60")
        if body.production:
            if not body.shot:
                raise engine.EngineError("bad_render", "name the shot to render (shot), or leave production out and give project + graphic")
            state, shot = _shot_of(body.production, body.shot)
            if not graphic_shots.is_graphic(shot):
                raise engine.EngineError("not_a_graphic", f"shot {body.shot} is generated, not a graphic (set it with studio_graphic_shot)")
            if not productions_mod.shot_span(shot):
                raise engine.EngineError("graphic_needs_span", f"shot {body.shot} has no span")
            project_id = state.get("project_id")
            if not project_id:
                raise engine.EngineError("no_project", "the production has no project yet (it makes one when it first runs)")
            params: dict[str, Any] = {"production": body.production, "shot": str(body.shot), "project_id": project_id}
        elif body.graphic is not None and body.project:
            store.get_project(body.project)
            if not body.duration_s:
                raise engine.EngineError("bad_render", "an inline graphic needs duration_s (seconds)")
            graphic_shots.clean_shot_graphic(body.graphic)
            project_id = body.project
            params = {"graphic": body.graphic, "duration_s": body.duration_s, "project_id": project_id}
        else:
            raise engine.EngineError("bad_render", "render a production's shot (production + shot) or an inline graphic (project + graphic + duration_s)")
        params.update(what=body.what, aspect=body.aspect, fps=int(body.fps))
        job = queue.enqueue("graphic_render", "cpu", params, project_id=project_id)
        return {"job": wait(job, body.wait_s)}

    def op_graphic_preview(body: GraphicPreviewBody) -> bytes:
        state = graphic_shots.preview_state(store, body.production, body.project)
        spec = graphic_shots.graphic_for(store, state, body.graphic, body.start_s, body.end_s, body.duration_s)
        width, height = graphic_shots.frame_size(state, body.aspect)
        scale = min(1.0, max(240, min(1920, int(body.max_side))) / max(width, height))
        width, height = max(64, int(width * scale) // 2 * 2), max(64, int(height * scale) // 2 * 2)
        return graphic_shots.preview_png(spec, width, height, at_s=body.at_s)

    @app.post("/api/graphics/preview")
    def graphics_preview(body: GraphicPreviewBody):
        return Response(op_graphic_preview(body), media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.get("/api/graphics/options")
    def graphics_options():
        return {"grammars": list(mg.GRAMMARS), "modes": list(mg.MODES), "default_mode": dict(mg.DEFAULT_MODE),
                "transitions": list(mg.TRANSITIONS), "easings": list(mg.EASINGS), "layouts": list(mg.LAYOUTS),
                "backgrounds": list(mg.BACKGROUNDS), "shadows": list(mg.SHADOWS), "cases": list(mg.CASES), "aligns": list(mg.ALIGNS),
                "cue_kinds": list(mg.CUE_KINDS), "fonts": sorted(mg.design._FONT_FILES), "palette_roles": list(mg.PALETTE_ROLES),
                "default_look": mg.DEFAULT_LOOK, "aspects": list(timeline_mod.ASPECTS)}

    @app.post("/api/productions/{slug}/graphic")
    def production_graphic(slug: str, body: GraphicShotBody):
        body.production = slug
        return op_graphic_shot(body)

    @app.post("/api/productions/{slug}/graphic-render")
    def production_graphic_render(slug: str, body: GraphicRenderBody):
        body.production = slug
        return op_graphic_render(body)

    @app.post("/api/agent/studio_graphic_shot")
    def agent_graphic_shot(body: GraphicShotBody):
        return agent("studio_graphic_shot", f"{body.production}:{body.key or 'new'}", lambda: op_graphic_shot(body))

    @app.post("/api/agent/studio_graphic_render")
    def agent_graphic_render(body: GraphicRenderBody):
        return agent("studio_graphic_render", f"{body.production or body.project}:{body.shot or ''}:{body.what}",
                     lambda: {"job": job_result(op_graphic_render(body)["job"])})

    # ----------------------------------------------------------- style cards
    def _card_ref(ref: Optional[str], project: Optional[str] = None) -> dict[str, Any]:
        if not ref:
            raise engine.EngineError("card_required", "give the card's id or name")
        card = graphic_shots.style_card(store, project, ref)
        if card is None:
            raise NotFound("style_card", str(ref))
        return card

    def _variant_sections(base: dict[str, Any], body: StyleCardBody) -> dict[str, Any]:
        """The sections of a variant of `base` with `body.changes` applied, and the report on what each change means."""
        sections = {k: dict(v) for k, v in (base.get("sections") or {}).items()}
        changes = {str(k).strip().lower(): str(v) for k, v in (body.changes or {}).items()}
        unknown = [k for k in changes if k not in style_cards.SECTION_KEYS]
        if unknown:
            raise engine.EngineError("unknown_section", f"unknown section(s): {', '.join(unknown)}; sections are {', '.join(style_cards.SECTION_KEYS)}")
        report = style_cards.classify_change(base, list(changes))
        if report["breaks_essence"] and not body.allow_essence_change:
            raise engine.EngineError("changes_essence", f"{', '.join(report['breaks_essence'])} is the essence of this style: changing it makes a different style, "
                                     "not a variant. Start a new card instead, or pass allow_essence_change=true if you really mean it.")
        if report["changes_character"] and not body.accept_character_change:
            raise engine.EngineError("changes_character", f"{', '.join(report['changes_character'])} would change the character of this style "
                                     "(its materials or camera grammar). Say so with accept_character_change=true, or keep to: "
                                     + ", ".join((base.get("variants") or {}).get("safe", {}).get("sections", [])) + ".")
        for key, text in changes.items():
            title = (sections.get(key) or {}).get("title") or style_cards.SECTION_LABELS.get(key, key)
            sections[key] = {"title": title, "text": text.strip()}
        return {"sections": sections, "report": {"changed": list(changes), **report, "accepted_character_change": bool(report["changes_character"]),
                                                  "accepted_essence_change": bool(report["breaks_essence"])}}

    def op_style_cards(body: StyleCardBody) -> dict[str, Any]:
        if body.action == "list":
            cards = store.list_style_presets(body.project, library=(body.source or True) if (body.library or body.source) else None)
            if body.category:
                cards = [c for c in cards if body.category.lower() in (c.get("category") or "").lower()]
            return {"items": [engine.style_card_view(c, brief=True) for c in cards[: body.limit or 400]]}
        if body.action == "search":
            cards = store.search_style_cards(body.query or "", source=body.source, category=body.category, project_id=body.project,
                                             limit=body.limit or 40)
            return {"query": body.query or "", "count": len(cards), "items": [engine.style_card_view(c, brief=True) for c in cards],
                    "sources": style_cards.SOURCES and {k: {"name": v["name"], "url": v["url"], "license": v["license"]} for k, v in style_cards.SOURCES.items()}}
        if body.action == "get":
            return engine.style_card_view(_card_ref(body.id, body.project), section=body.section)
        if body.action == "import":
            if not body.path or body.kind not in style_cards.SOURCES:
                raise engine.EngineError("bad_import", f"import needs path (a local checkout) and kind, one of: {', '.join(style_cards.SOURCES)}")
            folder = Path(body.path).expanduser()
            if not folder.is_dir():
                raise engine.EngineError("bad_import", f"{body.path} is not a folder")
            try:
                parsed = style_cards.parse_lemo_folder(folder) if body.kind == "lemo-opuscar" else style_cards.parse_mg_folder(folder)[0]
            except OSError as exc:
                raise engine.EngineError("bad_import", f"could not read {body.path}: {exc}") from None
            if not parsed:
                raise engine.EngineError("bad_import", f"no styles found in {body.path} (expected {'styles/<slug>/STYLE.md' if body.kind == 'lemo-opuscar' else 'prompts/NN-name.md'})")
            return {"kind": body.kind, "found": len(parsed), **store.import_direction_cards(parsed, project_id=body.project)}
        if body.action == "delete":
            card = _card_ref(body.id, body.project)
            store.delete_style_preset(card["id"])
            return {"deleted": card["id"], "name": card["name"]}
        fields = {k: v for k, v in {"technique": body.technique, "palette": body.palette, "motion": body.motion,
                                    "signature_transition": body.signature_transition, "quality": body.quality,
                                    "pitfalls": body.pitfalls, "typography": body.typography}.items() if v is not None}
        card_fields = mg.clean_card_fields(fields)
        text = {k: v for k, v in {"prompt_prefix": body.prompt_prefix, "prompt_suffix": body.prompt_suffix, "negative": body.negative,
                                  "notes": body.notes}.items() if v is not None}
        if body.action == "create":
            base: dict[str, Any] = {}
            variant: dict[str, Any] = {}
            if body.from_card:
                src = _card_ref(body.from_card, body.project)
                base = {k: src[k] for k in ("technique", "palette", "motion", "signature_transition", "quality", "pitfalls", "typography")
                        if src.get(k) not in (None, "", [], {})}
                base.update({k: src.get(k) or "" for k in ("prompt_prefix", "prompt_suffix", "negative")})
                base["defaults"] = src.get("defaults") or {}
                if src.get("sections"):
                    # a variant of a direction card keeps its sections, its licence and its attribution, and records what was changed
                    made = _variant_sections(src, body)
                    meta = {k: v for k, v in (src.get("meta") or {}).items() if k != "changes"}
                    meta["changes"] = made["report"]
                    variant = {"sections": made["sections"], "variants": src.get("variants") or {}, "meta": meta, "category": src.get("category"),
                              "license": src.get("license"), "attribution": src.get("attribution"), "source_url": src.get("source_url"),
                              "slug": src.get("slug"), "based_on": src.get("id")}
            elif body.changes:
                raise engine.EngineError("from_card_required", "changes apply to a card: give from_card")
            if not body.name:
                raise engine.EngineError("name_required", "a style card needs a name")
            created = store.create_style_preset(body.name, project_id=body.project, **{**base, **variant, **text, **card_fields})
            return engine.style_card_view(created)
        if body.action == "update":
            card = _card_ref(body.id, body.project)
            patch = {**text, **card_fields}
            if body.name is not None:
                patch["name"] = body.name
            if body.changes and card.get("sections"):
                made = _variant_sections(card, body)
                patch["sections"] = made["sections"]
                patch["meta"] = {**(card.get("meta") or {}), "changes": made["report"]}
            return engine.style_card_view(store.update_style_preset(card["id"], **patch))
        raise engine.EngineError("bad_action", "action is list, search, get, create, update, import or delete")

    @app.post("/api/style-presets")
    def style_card_create(body: StyleCardBody):
        body.action = "create"
        return op_style_cards(body)

    @app.patch("/api/style-presets/{card_id}")
    def style_card_update(card_id: str, body: StyleCardBody):
        body.action, body.id = "update", card_id
        return op_style_cards(body)

    @app.delete("/api/style-presets/{card_id}")
    def style_card_delete(card_id: str):
        return op_style_cards(StyleCardBody(action="delete", id=card_id))

    @app.post("/api/agent/studio_style_cards")
    def agent_style_cards(body: StyleCardBody):
        return agent("studio_style_cards", f"{body.action}:{body.id or body.name or ''}"[:80], lambda: op_style_cards(body))

    # ------------------------------------------------------ narrated shorts
    @app.post("/api/explainers")
    @app.post("/api/agent/studio_explainer")
    def explainer_operation(body: ExplainerBody):
        from . import explainers
        def execute():
            if body.action == "import":
                bundle = body.bundle or {}
                if bundle.get("format") != "prospero.explainer/1":
                    raise engine.EngineError("bad_explainer_format", "Choose a native explanatory-video project.")
                if body.project:
                    store.get_project(body.project)
                state = explainers.create(store.data_dir, bundle.get("name") or body.name, topic=bundle.get("topic", ""), sources=bundle.get("sources"), scenes=bundle.get("scenes"),
                                          options=bundle.get("options"), settings=body.settings, project_id=body.project)
            elif body.action == "create":
                if body.project:
                    store.get_project(body.project)
                state = explainers.create(store.data_dir, body.name, topic=body.topic, sources=body.sources, scenes=body.scenes,
                                          options=body.options, settings=body.settings, project_id=body.project)
            elif body.action == "edit":
                state = explainers.update(store.data_dir, body.production, scenes=body.scenes, sources=body.sources, voice=body.voice, base_revision=body.base_revision)
            elif body.action == "get":
                state = productions_mod.load_state(store.data_dir, body.production)
            else:
                raise engine.EngineError("bad_action", "Use create, get, edit or import.")
            result = {"explainer": explainers.view(state), "production": production_view(state["slug"])}
            if body.run:
                result["job"] = engine.job_view(queue_production(state["slug"]))
            return result
        return agent("studio_explainer", body.production or body.name, execute)

    @app.get("/api/productions/{slug}/explainer.{kind}")
    def explainer_file(slug: str, kind: str):
        from . import explainers
        state = productions_mod.load_state(store.data_dir, slug)
        explainers.view(state)
        if kind == "json":
            return Response(json.dumps(explainers.export_project(state), ensure_ascii=False), media_type="application/json")
        if kind != "srt":
            raise HTTPException(404, "Unknown explainer export.")
        path = productions_mod.production_dir(store.data_dir, slug) / "explainer.srt"
        if not path.is_file() or not state["done"].get("narration") or not state["done"].get("report"):
            raise HTTPException(404, "Run the narration before exporting subtitles.")
        return FileResponse(path, media_type="application/x-subrip", filename=f"{slug}.srt")

    # ------------------------------------------------------ director films (director.py)
    def op_director(body: DirectorBody) -> dict[str, Any]:
        from . import director as director_mod
        action = body.action
        if action == "catalog":
            return director_mod.catalog(body.lang if body.lang in ("es", "en") else "es")
        if action == "plan":
            options = {**body.options}
            language = options.get("language") or body.language
            duration = float(options.get("duration_s") or body.duration_s)
            out = director_mod.plan(studio.chat, body.idea, language, duration, body.director, body.shots_wanted)
            return {"idea": body.idea, **out}
        if action == "create":
            if body.project:
                store.get_project(body.project)
            d = dict(body.director)
            if body.shots is not None:
                d["shots"] = body.shots
            options = {"language": body.language, "duration_s": body.duration_s, **body.options}
            name = (body.name or body.idea or "Película").strip()[:80] or "Película"
            state = director_mod.create(store.data_dir, name, idea=body.idea, director=d, options=options,
                                        settings=body.settings, project_id=body.project)
            out: dict[str, Any] = {"director": director_mod.view(state), "production": production_view(state["slug"])}
            if body.run:
                out["job"] = engine.job_view(queue_production(state["slug"]))
            return out
        if not body.production:
            raise engine.EngineError("production_required", "give the film's production slug (studio_productions)")
        if action == "get":
            return {"director": director_mod.view(productions_mod.load_state(store.data_dir, body.production))}
        if action == "edit":
            state = director_mod.update_shots(store.data_dir, body.production, body.changes or [], body.director or None)
            out = {"director": director_mod.view(state)}
            if body.run:
                out["job"] = engine.job_view(queue_production(body.production))
            return out
        if action == "run":
            director_mod.view(productions_mod.load_state(store.data_dir, body.production))
            return {"job": engine.job_view(queue_production(body.production)), "production": production_view(body.production)}
        raise engine.EngineError("bad_action", "action is catalog, plan, create, get, edit or run")

    @app.post("/api/director")
    def director_operation(body: DirectorBody):
        return op_director(body)

    @app.get("/api/director/catalog")
    def director_catalog(lang: str = "es"):
        return op_director(DirectorBody(action="catalog", lang=lang))

    @app.post("/api/agent/studio_director")
    def agent_director(body: DirectorBody):
        return agent("studio_director", f"{body.action}:{body.production or body.idea or ''}"[:80], lambda: op_director(body))

    @app.post("/api/agent/studio_director_catalog")
    def agent_director_catalog(body: DirectorBody):
        if body.action == "get" and not body.production:
            # the tool reads the catalogue when no film is named (the body's default action is "get")
            body = body.model_copy(update={"action": "catalog"})
        if body.action not in ("catalog", "get"):
            raise engine.EngineError("bad_action", "studio_director_catalog reads: action catalog or get")
        return agent("studio_director_catalog", body.production or "catalog", lambda: op_director(body))

    # ------------------------------------------------------ sound effects and layer shots (no model)
    def op_sound_effect(body: SoundEffectBody) -> dict[str, Any]:
        from . import sound_kit
        from .util import now_iso
        lang = body.lang if body.lang in ("es", "en") else "es"
        if not body.sound:
            return sound_kit.catalog(lang)
        if not body.project:
            raise engine.EngineError("project_required", "say which project the sound goes to")
        store.get_project(body.project)
        data, sid, place = _sound_wav(body.sound, body.place, body.seconds, body.seed)
        asset_id = new_id("a")
        dest = store.path_for_asset_file(asset_id, ".wav")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        sound = sound_kit.KIT[sid]
        return store.create_asset(
            project_id=body.project, kind="audio", file_path=engine._rel(store, dest), mime="audio/wav",
            duration_s=round((len(data) - 44) / 2 / sound_kit.SR, 3), source="generated", asset_id=asset_id, name=getattr(sound, lang), tags=["sound effect"],
            recipe={"operation": "sound_effect", "sound": sid, "place": place, "seconds": body.seconds, "seed": body.seed, "created_at": now_iso()})

    @app.get("/api/sound-kit")
    def sound_kit_catalog(lang: str = "es"):
        return op_sound_effect(SoundEffectBody(lang=lang))

    @app.get("/api/sound-kit/{sound}")
    def sound_kit_preview(sound: str, place: Optional[str] = None, seconds: Optional[float] = None, seed: int = 0):
        data, _, _ = _sound_wav(sound, place, min(30.0, seconds) if seconds else None, max(0, seed))
        return Response(data, media_type="audio/wav", headers={"Cache-Control": "max-age=3600"})

    @app.post("/api/agent/studio_sound_effect")
    def agent_sound_effect(body: SoundEffectBody):
        return agent("studio_sound_effect", body.sound or "list", lambda: op_sound_effect(body))

    def op_layer_shot(body: LayerShotBody) -> dict[str, Any]:
        from . import layer_shots
        store.get_project(body.project)
        try:
            shot = layer_shots.clean(body.shot)
        except layer_shots.LayerShotError as exc:
            raise engine.EngineError(exc.code, exc.message) from None
        for asset_id in layer_shots.pictures(shot):
            store.get_asset(asset_id)
        job = queue.enqueue("layer_shot", "cpu", {"shot": body.shot, "name": body.name}, project_id=body.project)
        if body.wait_s:
            job = queue.wait_for(job["id"], body.wait_s)
        return {"job": engine.job_view(job)}

    @app.post("/api/layer-shots")
    def layer_shot(body: LayerShotBody):
        return op_layer_shot(body)

    @app.post("/api/agent/studio_layer_shot")
    def agent_layer_shot(body: LayerShotBody):
        return agent("studio_layer_shot", body.name or body.project, lambda: op_layer_shot(body))

    def op_short_create(body: ShortCreateBody) -> dict[str, Any]:
        spec = dict(body.options or {})
        if body.topic:
            spec["topic"] = body.topic
        if body.script is not None:
            spec["script"] = body.script
        if body.project:
            store.get_project(body.project)
        name = (body.name or spec.get("title") or spec.get("topic") or "Short").strip()[:80] or "Short"
        states = shorts_mod.create_batch(store.data_dir, name, spec, body.settings, project_id=body.project, count=body.count)
        out = []
        for state in states:
            job = queue_production(state["slug"])
            out.append({"production": production_view(state["slug"]), "job": engine.job_view(job)})
        return out[0] if len(out) == 1 else {"items": out}

    def op_short_script(slug: str, body: ShortScriptBody) -> dict[str, Any]:
        if body.script is None:
            state = productions_mod.load_state(store.data_dir, slug)
            if not shorts_mod.is_short(state):
                raise engine.EngineError("not_a_short", f"'{slug}' is not a narrated short")
            script = (state.get("done") or {}).get("script") or state["spec"].get("script")
            return {"production": slug, "script": script}
        state = productions_mod.load_state(store.data_dir, slug)
        if "explainer" in state["spec"]:
            from . import explainers
            segments = shorts_mod.normalise_script(body.script)["segments"]
            previous = state["spec"]["explainer"]["scenes"]
            scenes = [{**(previous[index] if index < len(previous) else {"id": f"scene-{new_id('s')}", "title": "Scene", "source_ids": []}), "narration": seg["text"]} for index, seg in enumerate(segments)]
            explainers.update(store.data_dir, slug, scenes=scenes)
        elif "director" in state["spec"]:
            # a directed film keeps its shots: the new lines go to them, one per shot
            from . import director as director_mod
            segments = shorts_mod.normalise_script(body.script)["segments"]
            shots = state["spec"]["director"].get("shots") or []
            if len(segments) != len(shots):
                raise engine.EngineError("shot_count_changed", f"this film has {len(shots)} shots and the script {len(segments)} "
                                                               "lines: add or remove shots with studio_director(action='edit')")
            director_mod.update_shots(store.data_dir, slug, [{"id": s["id"], "text": seg["text"]}
                                                             for s, seg in zip(shots, segments) if seg["text"] != s["text"]])
            title = str(body.script.get("title") or "").strip() if isinstance(body.script, dict) else ""
            if title:
                with productions_mod.lock_for(slug):
                    fresh = productions_mod.load_state(store.data_dir, slug)
                    if fresh["done"].get("script"):
                        fresh["done"]["script"]["title"] = title[:300]
                    fresh["spec"]["title"] = title[:300]
                    productions_mod.save_state(store.data_dir, fresh)
        else:
            shorts_mod.replace_script(store.data_dir, slug, body.script)
        out: dict[str, Any] = {"production": production_view(slug)}
        if body.run:
            out["job"] = engine.job_view(queue_production(slug))
        return out

    @app.post("/api/agent/studio_short_create")
    def agent_short_create(body: ShortCreateBody):
        return agent("studio_short_create", (body.topic or body.name or "script")[:80], lambda: op_short_create(body))

    @app.post("/api/shorts")
    def short_create(body: ShortCreateBody):
        return op_short_create(body)

    @app.post("/api/agent/studio_production_script")
    def agent_short_script(body: ShortScriptBody):
        if not body.production:
            raise engine.EngineError("production_required", "give the short's production slug (studio_productions)")
        return agent("studio_production_script", body.production, lambda: op_short_script(body.production, body))

    @app.put("/api/productions/{slug}/script")
    def short_script_put(slug: str, body: ShortScriptBody):
        return op_short_script(slug, body)

    @app.get("/api/productions/{slug}/publish")
    def short_publish(slug: str):
        state = productions_mod.load_state(store.data_dir, slug)
        if not shorts_mod.is_short(state):
            raise engine.EngineError("not_a_short", f"'{slug}' is not a narrated short")
        return Response(shorts_mod.publish_text(store, state), media_type="text/plain; charset=utf-8")

    # ---------------------------------------------------------- stock
    _stock_cache: dict[str, dict[str, Any]] = {}

    def op_stock_search(body: StockSearchBody) -> dict[str, Any]:
        keys = studio.stock_keys()
        client = studio.stock_client()
        orientation = body.orientation or stock_mod.aspect_orientation(body.aspect)
        out: dict[str, Any] = {}
        if body.refs:
            if not body.project:
                raise engine.EngineError("project_required", "importing stock needs a project")
            missing = [r for r in body.refs if r not in _stock_cache]
            if missing:
                raise engine.EngineError("unknown_ref", f"search first; unknown ref(s): {', '.join(missing[:5])}")
            items = [_stock_cache[r] for r in body.refs[:10]]
        else:
            found = stock_mod.search(keys, body.query, body.kind, orientation, body.providers, body.per_page, body.page,
                                     body.min_duration_s, client=client)
            for it in found["items"]:
                _stock_cache[it["ref"]] = it
            while len(_stock_cache) > 600:
                _stock_cache.pop(next(iter(_stock_cache)))
            out = {"query": found["query"], "providers": found["providers"], "errors": found["errors"] or None,
                   "items": [stock_mod.compact_item(it) for it in found["items"]]}
            items = found["items"][:max(0, min(10, body.take))] if body.project else []
        if items:
            imported = [engine.asset_view(stock_mod.fetch(store, body.project, it, query=body.query, client=client)) for it in items]
            out["imported"] = imported
        return out

    @app.post("/api/agent/studio_stock_search")
    def agent_stock_search(body: StockSearchBody):
        return agent("studio_stock_search", body.query[:80], lambda: op_stock_search(body))

    @app.post("/api/stock/search")
    def stock_search(body: StockSearchBody):
        return op_stock_search(body)

    @app.get("/api/backend/stock")
    def stock_status():
        return stock_mod.status(studio.stock_keys())

    @app.put("/api/backend/stock")
    def stock_set(body: StockKeysBody):
        try:
            backend.set_stock_keys(body.model_dump(exclude_none=True))
        except ValueError as exc:
            raise engine.EngineError("bad_stock_keys", str(exc)) from None
        return stock_mod.status(backend.stock_keys())

    @app.post("/api/agent/studio_recipe_export")
    def agent_recipe_export(body: RecipeExportBody):
        def run():
            recipe = recipes_mod.export_recipe(store, body.production, body.name, overwrite=body.overwrite)
            return {**recipes_mod.recipe_summary(recipe), "cast": recipe["cast"], "warnings": recipe["warnings"][:12],
                    "notes": recipe["notes"]}
        return agent("studio_recipe_export", body.production, run)

    @app.get("/api/agent/studio_recipes_list")
    def agent_recipes_list():
        return agent("studio_recipes_list", "", lambda: {"items": recipes_mod.list_recipes(store.data_dir)[:50]})

    @app.get("/api/agent/studio_recipe_get")
    def agent_recipe_get(recipe: str):
        def run():
            data = recipes_mod.get_recipe(store.data_dir, recipe)
            spec = data.get("spec") or {}
            shots = [{k: v for k, v in {"key": s.get("key"), "lead": s.get("lead"), "prompt": engine._clip(s.get("prompt"), 140),
                                        "seed": s.get("seed"), "variants": s.get("variants"), "clips": s.get("clips") or None,
                                        "motion": s.get("motion")}.items() if v is not None}
                     for s in spec.get("shots") or []]
            return {**recipes_mod.recipe_summary(data), "cast": data.get("cast"), "placeholders": data.get("placeholders"),
                    "song": {k: engine._clip(v, 160) if isinstance(v, str) else v for k, v in (spec.get("song") or {}).items()},
                    "world": {k: engine._clip(v, 200) for k, v in (spec.get("world") or {}).items()},
                    "shot_list": shots, "timeline": {k: v for k, v in (spec.get("timeline") or {}).items() if k != "storyboard"},
                    "storyboard_sections": list(((spec.get("timeline") or {}).get("storyboard") or {}).keys()),
                    "settings": data.get("settings"), "warnings": data.get("warnings"), "notes": data.get("notes")}
        return agent("studio_recipe_get", recipe, run)

    @app.post("/api/agent/studio_recipe_run")
    def agent_recipe_run(body: RecipeRunBody):
        if not body.recipe:
            raise engine.EngineError("recipe_required", "give the recipe name (studio_recipes_list)")
        return agent("studio_recipe_run", body.recipe, lambda: op_recipe_run(body.recipe, body))

    # ------------------------------------------------------------- status --
    def _auto_image_engine() -> str:
        try:
            return engine.resolve_image_engine(engine._object_info(backend), "auto")
        except Exception:  # ComfyUI unreachable and nothing cached yet - status still renders
            return "sdxl"

    @app.get("/api/agent/studio_services")
    def agent_services():
        def run():
            svc = backend.services()
            return {
                "items": [{k: v for k, v in {"id": i["id"], "label": i["label"], "state": i["state"], "role": i.get("role"),
                                             "capabilities": i["capabilities"], "url": i["url"], "startable": i["startable"],
                                             "stoppable": i["stoppable"], "started_by": i["started_by"], "gpu": i["gpu"],
                                             "problem": i["problem"]}.items() if v not in (None, [], "")}
                          for i in svc["items"]],
                "gpus": [{"index": g["index"], "name": g["name"], "free_mb": g["free_mb"]} for g in svc["gpus"]],
                "autostart_comfy": svc["autostart_comfy"],
            }
        return agent("studio_services", "", run)

    @app.get("/api/agent/studio_gpu_memory")
    def agent_gpu_memory():
        def run():
            mem = backend.memory()
            return {
                "gpus": [{"index": g["index"], "name": g["name"], "free_mb": g["free_mb"], "total_mb": g["total_mb"],
                          "held_by": g["services"], "other_processes": g["others"]} for g in mem["gpus"]],
                "servers": [{k: v for k, v in {"id": x["id"], "label": x["label"], "gpus": x["gpus"],
                                               "models": [m.get("name") for m in x["models"]] or None,
                                               "held_mb": x["held_mb"], "stoppable": x["stoppable"]}.items() if v not in (None, [])}
                            for x in mem["services"]],
                "vram_needed_mb": {k: v for k, v in mem["vram_estimates_mb"].items() if k in ("qwen21", "klein", "moss", "flux", "sdxl", "wan", "ace")},
            }
        return agent("studio_gpu_memory", "", run)

    @app.post("/api/agent/studio_service_start")
    def agent_service_start(body: ServiceStartBody):
        wait_s = min(max(body.wait_s, 0.0), MAX_WAIT_S)
        return agent("studio_service_start", body.id,
                     lambda: backend.start_service(body.id, gpu=_gpu_arg(body.gpu), wait_s=wait_s,
                                                   lease_id=body.lease_id))

    @app.post("/api/agent/studio_service_stop")
    def agent_service_stop(body: ServiceBody):
        return agent("studio_service_stop", body.id, lambda: backend.stop_service(body.id))

    @app.get("/api/agent/studio_status")
    def agent_status():
        def run():
            status = backend.status()
            link = status["hoard_link"]
            counts = store.count_jobs(("queued", "waiting_gpu", "running"))
            return {
                "demo_backend": status["demo"],
                "capabilities": {cap: {k: v for k, v in {"state": r.get("state"), "provider": r.get("provider"),
                                                         "model": r.get("model"), "reason": engine._clip(r.get("reason"), 140)}.items() if v}
                                 for cap, r in link.items()},
                "comfyui": {k: status["comfy"].get(k) for k in ("reachable", "url", "checkpoints", "vram_free_mb", "reason",
                                                                "templates") if k != "templates" or status["comfy"].get(k)},
                "services": [{"id": i["id"], "state": i["state"], "startable": i["startable"]}
                             for i in status["services"]["items"]],
                "image_template_services": template_engines.template_status(
                    status["comfy"].get("url") if status["comfy"].get("reachable") else None),
                "autostart_comfy": status["services"]["autostart_comfy"],
                "image_engine": {"available": list(engine.IMAGE_ENGINES), "auto_resolves_to": _auto_image_engine()},
                "ffmpeg": status["ffmpeg"]["found"],
                "piper_tts": status["piper"]["installed"],
                "music_generation": [{"name": m["name"], "available": m["available"], "reason": m["reason"]} for m in status["music"]],
                "vram_estimates_mb": status["vram_estimates_mb"],
                "queue": counts,
                "recent_jobs": [engine.job_view(j) for j in store.list_jobs(limit=5)["items"]],
            }
        return agent("studio_status", "", run)

    # ------------------------------------------------------------ family
    # the shared agent contract (/api/agent/tools and /api/agent/call), the four tools other apps call and the family settings;
    # the two shared routes go to the front of the router, so the catch-all routes below never swallow them
    family_api.install(app, family_api.Context(
        store=store, backend=backend, settings=family_settings, agent=agent, error_payload=error_payload, export_lookup=_export_lookup,
        resolve_timeline=lambda **kw: _export_timeline_id(ExportTimelineBody(**kw)), casting_project=_casting_project,
        production_view=production_view, mcp_source=Path(__file__).with_name("mcp_server.py"), studio=studio,
        generate=lambda project, body: op_generate(project, GenerateImageBody(**{k: v for k, v in body.items() if v is not None})),
        short_create=lambda body: op_short_create(ShortCreateBody(**body)), enqueue=queue.enqueue))

    # Shared conversation and agent execution; this app only supplies domain context.
    from .hoard_link import LinkConfig
    from .hoard_link.copilot import make_copilot_router
    copilot_config = LinkConfig.load(path=backend.config_path, app='prospero')
    copilot_url = os.environ.get('PROSPERO_FAUSTUS_URL') or os.environ.get('HOARD_FAUSTUS_URL')
    app.include_router(make_copilot_router('prospero', data_dir,
        faustus_urls=[copilot_url] if copilot_url else copilot_config.faustus_urls,
        token=copilot_config.faustus_token, app_name="Prospero's Hoard"))

    # -------------------------------------------------------- static / SPA
    @app.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def api_not_found(rest: str):
        return JSONResponse({"error": "not_found", "message": f"no API route /api/{rest[:100]}"}, status_code=404)

    if static_dir and Path(static_dir).is_dir() and (Path(static_dir) / "index.html").is_file():
        from fastapi.staticfiles import StaticFiles

        static_root = Path(static_dir).resolve()
        if (static_root / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=str(static_root / "assets")), name="ui-assets")

        @app.get("/{full_path:path}")
        def spa(full_path: str):
            if full_path:
                candidate = (static_root / full_path).resolve()
                if candidate.is_file() and _is_within(candidate, static_root):
                    return FileResponse(candidate)
            return FileResponse(static_root / "index.html", headers={"Cache-Control": "no-cache"})
    else:
        @app.get("/")
        def no_ui():
            return HTMLResponse(
                "<html><body style='font-family:sans-serif;background:#141018;color:#eee;padding:2rem'>"
                "<h1>Prospero's Hoard</h1>"
                "<p>No built frontend found. Build it with:</p>"
                "<pre>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</pre>"
                "<p>The API is live at <a style='color:#ff4d8d' href='/api/health'>/api/health</a>.</p>"
                "</body></html>"
            )

    app.state.resume_held_jobs = queue.resume_held
    if start_workers:
        _housekeeping(store)
        queue.start(resume_pending=resume_pending)
    return app


# ---------------------------------------------------------------- helpers

def _housekeeping(store: Store, tmp_max_age_s: float = 24 * 3600) -> None:
    """On start-up: trim the assistant-activity log and remove scratch files
    a crash left in data/tmp (render work folders, partial uploads). Only
    entries older than a day go, so nothing a live job is using is touched."""
    try:
        store.prune_agent_calls()
    except sqlite3.Error:
        logger.warning("could not prune the agent call log", exc_info=True)
    tmp = store.data_dir / "tmp"
    if not tmp.is_dir():
        return
    cutoff = time.time() - tmp_max_age_s
    for entry in list(tmp.iterdir()) + (list((tmp / "uploads").iterdir()) if (tmp / "uploads").is_dir() else []):
        try:
            if entry.name == "uploads" or entry.stat().st_mtime > cutoff:
                continue
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry, ignore_errors=True)
            else:
                entry.unlink(missing_ok=True)
        except OSError:
            continue


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _asset_path(store: Store, rel: str) -> Path:
    """Files are only ever served by asset id: the stored relative path is
    re-checked to stay inside the data folder."""
    root = store.data_dir.resolve()
    path = (root / rel).resolve()
    if not _is_within(path, root) or not path.is_file():
        raise NotFound("file", rel)
    return path


def _download_name(asset: dict[str, Any], path: Path) -> str:
    base = re.sub(r"[^\w\- .]+", "", asset.get("name") or asset["id"]).strip()[:80] or asset["id"]
    return base if base.lower().endswith(path.suffix.lower()) else f"{base}{path.suffix}"


def _lyrics_text(body: LyricsBody) -> str:
    if body.text is not None:
        return body.text
    if body.lrc_text is not None:
        return body.lrc_text
    if body.lines is not None:
        clean = []
        for ln in body.lines:
            try:
                clean.append({"time_s": float(ln["time_s"]), "text": str(ln.get("text", ""))[:300]})
            except (KeyError, TypeError, ValueError):
                raise engine.EngineError("bad_lyrics", "each line needs time_s (seconds) and text") from None
        return audio_mod.to_lrc(clean)
    raise engine.EngineError("bad_lyrics", "send text (LRC or plain) or lines [{time_s, text}]")


def _character_view(c: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in {
        "id": c["id"], "name": c["name"], "element": None if c.get("element") in (None, "character") else c["element"],
        "role": c.get("role"), "prompt": engine._clip(c.get("prompt"), 240),
        "negative": engine._clip(c.get("negative"), 160), "palette": c.get("palette") or None,
        "canonical_asset_id": c.get("canonical_asset_id"), "voice": c.get("voice"), "bio": engine._clip(c.get("bio"), 200),
        "adapters": [f"{a['arch']}{'' if a.get('enabled') else ' (off)'}" for a in (c.get("kit") or {}).get("adapters") or []]
        or None,
        "library": (c.get("kit") or {}).get("library"),
    }.items() if v is not None}


def _check_loopback_or_lan_url(url: str) -> None:
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise engine.EngineError("bad_url", f"'{url[:100]}' is not an http(s) URL")


def _download_voice_job(store: Store, job: dict[str, Any], progress) -> dict[str, Any]:
    voice_id = job["params"]["voice_id"]
    progress(0.1, f"downloading {voice_id} from Hugging Face")
    voices_mod.download_voice(store.data_dir / "voices", voice_id)
    return {"voice_id": voice_id}


def _install_voice_engine_job(job: dict[str, Any], progress) -> dict[str, Any]:
    """The one explicit, user-triggered install action for a voice engine
    (`POST /api/voice/engines/{id}/install`): runs `pip install` for its
    packages into this app's own venv. Never triggered on its own."""
    params = job["params"]
    if params.get("sidecar") and params.get("engine_id") in ("kittentts", "voxcpm"):
        from . import kitten_engine, voxcpm_engine
        from .voice_engines import EngineNotInstalled

        installer = (voxcpm_engine if params["engine_id"] == "voxcpm" else kitten_engine).install
        try:
            return {**installer(Path(params["voices_dir"]), progress), "kind": params["kind"]}
        except EngineNotInstalled as exc:
            raise engine.EngineError("install_failed", exc.install_hint[-1500:]) from exc
    packages = params["pip_packages"]
    progress(0.05, f"installing {', '.join(packages)}")
    exe = sys.executable
    cmd = [exe, "-m", "pip", "install", *packages]
    proc = procutil.run(cmd, text=True, timeout=1800)
    if proc.returncode != 0:
        raise engine.EngineError("install_failed", (proc.stderr or "")[-1500:] or "pip install failed")
    return {"engine_id": params["engine_id"], "kind": params["kind"], "installed_packages": packages,
            "log_tail": (proc.stdout or "")[-1500:]}
