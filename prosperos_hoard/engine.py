"""The business logic behind every `/api/agent/*` endpoint (and the richer
UI endpoints that wrap the same functions). Kept separate from `api.py` so
it is directly unit-testable without spinning up FastAPI.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import mimetypes
import os
import random
import re
import shutil
import time
import uuid
from pathlib import Path
from fractions import Fraction
from typing import Any, Callable, Optional
from urllib.parse import urlsplit, urlunsplit

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from . import audio as audio_mod
from . import character_keys
from . import comfy_driver
from . import design
from . import draft_art
from . import draft_grip as grip_mod
from . import identity as identity_mod
from . import procutil, regional_edit
from . import style_cards
from . import templates as design_templates
from . import timeline as timeline_mod
from . import video as video_mod
from . import voices as voices_mod
from .backend import Backend, ffmpeg_path, ffprobe_path
from .hoard_link.errors import Unavailable
from .ids import new_id
from .jobs import JobCancelled, WaitingForResources
from .store import NotFound, Store
from .util import now_iso, write_text_atomic
from .workflows import convert as convert_mod

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
AUDIO_EXTS = {".mp3", ".wav", ".flac", ".ogg", ".m4a"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv", ".gif"}  # an animated GIF is a (silent) video
LYRICS_EXTS = {".lrc", ".txt"}
FONT_EXTS = {".ttf", ".otf"}
KIND_EXTS = {"image": IMAGE_EXTS, "audio": AUDIO_EXTS, "video": VIDEO_EXTS, "lyrics": LYRICS_EXTS, "font": FONT_EXTS}

MAX_IMAGE_BYTES = 50 * 1024 * 1024
MAX_MEDIA_BYTES = 2 * 1024 * 1024 * 1024
MAX_LYRICS_BYTES = 512 * 1024
MAX_FONT_BYTES = 20 * 1024 * 1024
MAX_IMAGE_PIXELS = 80_000_000

ASPECT_SIZES = {"1:1": (1024, 1024), "9:16": (768, 1344), "16:9": (1344, 768), "2:3": (832, 1216), "3:2": (1216, 832),
                "4:5": (896, 1120)}
SHOW_MAX_BYTES = 200 * 1024


class EngineError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _first(*values: Any) -> Any:
    for v in values:
        if v is not None:
            return v
    return None


def _clip(text: Optional[str], n: int) -> Optional[str]:
    """`text` cut to `n` characters at a word boundary when one is near
    (a name never ends in half a word: "...four on the floor…", not "...dru")."""
    if text is None:
        return None
    if len(text) <= n:
        return text
    cut = text[: n - 1]
    word = cut.rsplit(" ", 1)[0] if " " in cut else cut
    if len(word) >= n * 0.6:
        cut = word
    return cut.rstrip(" ,;:-·") + "…"


def random_seed() -> int:
    return random.SystemRandom().randrange(0, 2**31 - 1)


# ------------------------------------------------------------- compact views
# What the agent endpoints return: small, id-first, no file paths or bulky
# arrays (waveforms, analysis). The UI endpoints return the full rows.

def asset_view(asset: dict[str, Any]) -> dict[str, Any]:
    recipe = asset.get("recipe") or {}
    params = recipe.get("params") or {}
    name = _clip(asset.get("name"), 60)
    prompt = params.get("positive_prompt") or recipe.get("text")
    if prompt and name and prompt.startswith(name.rstrip("…")):
        prompt = None  # the name already is the start of the prompt
    summary = {k: v for k, v in {
        "operation": recipe.get("operation"), "template": recipe.get("template"), "seed": params.get("seed"),
        "prompt": _clip(prompt, 120), "inputs": (recipe.get("input_asset_ids") or [])[:4] or None,
        "depth_asset_id": recipe.get("depth_asset_id"), "object_asset_ids": recipe.get("object_asset_ids"),
        "engine_service": recipe.get("engine_service"),
        "draft_grip": recipe.get("draft_grip"),
        "draft_identity": recipe.get("draft_identity"),
        "character_key": recipe.get("character_key"),
        "hub_piece": recipe.get("hub_piece"),
    }.items() if v is not None}
    view = {
        "id": asset["id"], "kind": asset["kind"], "name": name, "source": asset["source"],
        "width": asset.get("width"), "height": asset.get("height"),
        "duration_s": round(asset["duration_s"], 2) if asset.get("duration_s") else None,
        "tags": asset.get("tags") or [], "rating": asset.get("rating", 0), "favourite": asset.get("favourite", False),
        "notes": _clip(asset.get("notes"), 200), "created_at": asset.get("created_at"),
    }
    if summary:
        view["recipe"] = summary
    return {k: v for k, v in view.items() if v not in (None, [], "")} | {"id": asset["id"]}


def job_view(job: dict[str, Any]) -> dict[str, Any]:
    outputs = job.get("outputs") or {}
    asset_ids = outputs.get("asset_ids") or ([outputs["asset_id"]] if outputs.get("asset_id") else [])
    view = {
        "id": job["id"], "type": job["type"], "state": job["state"], "progress": round(float(job.get("progress") or 0), 3),
        "message": job.get("message"), "project_id": job.get("project_id"), "asset_ids": asset_ids,
        "created_at": job.get("created_at"), "finished_at": job.get("finished_at"),
    }
    if job["state"] in ("queued", "waiting_gpu", "running"):
        view["hint"] = "poll with studio_job(job_id, wait_s=30)"
    if job["state"] == "failed":
        view["error"] = job.get("message")
    if outputs.get("draft_identity"):
        view["draft_identity"] = outputs["draft_identity"]
    if job["state"] == "done" and job["type"] in _RESULT_JOB_TYPES:
        # jobs whose answer is data, not assets (identity scores, captions,
        # a trained adapter): the agent needs it in the job view itself
        result = {k: v for k, v in outputs.items() if k not in ("asset_ids", "asset_id", "sheet_checkpoint")}
        if isinstance(result.get("code"), str) and len(result["code"]) > 3000:   # a long scene: the asset's recipe keeps all of it
            result["code"] = result["code"][:3000] + "\n# ... (cut; the clip's recipe keeps the whole scene)\n"
        if len(json.dumps(result, default=str)) > 4000:
            result = {k: v for k, v in result.items() if not isinstance(v, list)} | {"truncated": True}
        view["result"] = result
    return {k: v for k, v in view.items() if v is not None}


_RESULT_JOB_TYPES = ("character_identity", "character_caption", "train_lora", "character_sheet", "manim_render", "install_manim_engine", "promo_render", "website_walkthrough")


# ---------------------------------------------------------------- prompts

_WORD = re.compile(r"[\w'-]", re.UNICODE)


def _mention_aliases(characters: list[dict[str, Any]]) -> list[tuple[str, dict[str, Any]]]:
    """(alias, character) longest first. Every character answers to its
    full name ("Iris Volt"), the name without spaces or with _ / - ("IrisVolt",
    "Iris_Volt"), and its first word when no other character shares it."""
    aliases: dict[str, list[dict[str, Any]]] = {}

    def add(alias: str, char: dict[str, Any]) -> None:
        alias = alias.lower().strip()
        if alias and char not in aliases.setdefault(alias, []):
            aliases[alias].append(char)

    for c in characters:
        name = re.sub(r"\s+", " ", c["name"].strip())
        add(name, c)
        add(name.replace(" ", ""), c)
        add(name.replace(" ", "_"), c)
        add(name.replace(" ", "-"), c)
    firsts: dict[str, list[dict[str, Any]]] = {}
    for c in characters:
        first = c["name"].strip().split()[0].lower() if c["name"].strip() else ""
        if first:
            firsts.setdefault(first, []).append(c)
    for first, chars in firsts.items():
        if len(chars) == 1:
            add(first, chars[0])
    unique = [(a, cs[0]) for a, cs in aliases.items() if len(cs) == 1]
    return sorted(unique, key=lambda ac: -len(ac[0]))


ELEMENTS = ("character", "location", "prop")
_ELEMENT_WORD = {"character": "character", "location": "place", "prop": "object"}


def element_of(char: dict[str, Any]) -> str:
    """What a cast entry is: a character (default), a location or a prop.
    All three are @mentionable and carry a look and a reference image."""
    value = char.get("element") or "character"
    return value if value in ELEMENTS else "character"


def _scan_mentions(store: Store, project_id: str, prompt: str) -> tuple[list[Any], list[dict[str, Any]], list[str]]:
    """Split a prompt into text pieces and mention hits. Returns (pieces,
    matched entries in first-mention order, unknown names); a piece is a
    str or a cast entry dict. An `@` only starts a mention at the start of
    the text or after a non-word character, so e-mail addresses are left
    alone; the longest matching name wins ("@Iris Volt" over "@Iris"), and
    the match must end at a word boundary ("@Irisa" is not "@Iris")."""
    aliases = _mention_aliases(store.list_characters(project_id))
    pieces: list[Any] = []
    matched: list[dict[str, Any]] = []
    unknown: list[str] = []
    buf: list[str] = []
    i, n = 0, len(prompt)
    while i < n:
        ch = prompt[i]
        if ch == "@" and (i == 0 or not _WORD.match(prompt[i - 1])):
            rest = prompt[i + 1:]
            low = rest.lower()
            hit = None
            for alias, char in aliases:
                if low.startswith(alias) and (len(rest) == len(alias) or not _WORD.match(rest[len(alias)])):
                    hit = (alias, char)
                    break
            if hit:
                alias, char = hit
                if buf:
                    pieces.append("".join(buf))
                    buf = []
                pieces.append(char)
                if all(m["id"] != char["id"] for m in matched):
                    matched.append(char)
                i += 1 + len(alias)
                continue
            m = re.match(r"[\w-]+", rest, re.UNICODE)
            if m:
                unknown.append(m.group(0))
        buf.append(ch)
        i += 1
    if buf:
        pieces.append("".join(buf))
    return pieces, matched, sorted(set(unknown))


def expand_mentions(store: Store, project_id: str, prompt: str) -> dict[str, Any]:
    """Replace @Name with the cast entry's prompt fragment (its look).
    Returns {"expanded_prompt", "negative_extra", "reference_asset_id",
    "matched_characters", "matched_elements", "element_references",
    "unknown_mentions"}: `matched_characters` are the characters,
    `matched_elements` the locations and props, `element_references` the
    reference images of the mentioned locations/props ({name, element,
    asset_id}), and `reference_asset_id` the first mentioned character's
    canonical image (else the first element's)."""
    pieces, matched, unknown = _scan_mentions(store, project_id, prompt)
    out = [p if isinstance(p, str) else (p.get("prompt") or p["name"]).strip() for p in pieces]
    chars = [m for m in matched if element_of(m) == "character"]
    others = [m for m in matched if element_of(m) != "character"]
    reference = next((m["canonical_asset_id"] for m in chars if m.get("canonical_asset_id")), None) \
        or next((m["canonical_asset_id"] for m in others if m.get("canonical_asset_id")), None)
    return {
        "expanded_prompt": "".join(out),
        "negative_extra": ", ".join(m["negative"] for m in matched if m.get("negative")),
        "reference_asset_id": reference,
        "matched_characters": [m["name"] for m in chars],
        "matched_elements": [m["name"] for m in others],
        "element_references": [{"name": m["name"], "element": element_of(m), "asset_id": m["canonical_asset_id"]}
                               for m in others if m.get("canonical_asset_id")],
        "unknown_mentions": unknown,
    }


def element_reference_notes(refs: list[dict[str, Any]], first_index: int, tag: str = "<image{}>") -> str:
    """'<image3>: the place Stage - keep its layout...; ...' for the
    location/prop references added after a prompt's own images."""
    notes = []
    for i, ref in enumerate(refs):
        what = ("the place {n}: keep its layout, architecture, lighting and colours" if ref["element"] == "location"
                else "the object {n}: keep its exact design, shape and colours")
        notes.append(tag.format(first_index + i) + ": " + what.format(n=ref["name"]))
    return "; ".join(notes)


def add_element_references(composed: dict[str, Any], refs: list[str], engine_name: str,
                           template: Optional[str] = None, use: bool = True) -> list[dict[str, Any]]:
    """Put the mentioned places/props with an image after the call's own
    references (`refs`, image_1 first) and number them in the positive
    prompt - on the engines that read several references (Qwen-Image 2.1
    and FLUX.2 klein); the same rule for a real render and for the Generate
    screen's preview. Mutates `composed["positive_prompt"]`; returns the
    references added."""
    family = engine_family(engine_name)
    if not use or family not in REFERENCE_TAGS or (template and template not in (*QWEN_EDIT_TEMPLATES, "klein_edit")):
        return []
    tag, most = REFERENCE_TAGS[family]
    added = [r for r in composed.get("element_references") or [] if r["asset_id"] not in refs]
    added = added[:max(0, most - len(refs))]
    if added:
        notes = element_reference_notes(added, len(refs) + 1, tag)
        composed["positive_prompt"] = composed["positive_prompt"].rstrip(" .,") + ". " + notes
    return added


def compose_prompt(store: Store, project_id: str, prompt: str, negative: Optional[str], style_id: Optional[str]) -> dict[str, Any]:
    if not isinstance(prompt, str) or not prompt.strip():
        raise EngineError("empty_prompt", "the prompt is empty; describe the image (mention characters as @Name)")
    if len(prompt) > 4000:
        raise EngineError("prompt_too_long", "the prompt is longer than 4000 characters")
    store.get_project(project_id)
    expansion = expand_mentions(store, project_id, prompt)
    prefix = suffix = ""
    style_negative = ""
    defaults: dict[str, Any] = {}
    style_name = None
    if style_id:
        style = _find_style(store, project_id, style_id)
        style_name = style["name"]
        prefix = style.get("prompt_prefix") or ""
        suffix = style.get("prompt_suffix") or ""
        style_negative = style.get("negative") or ""
        defaults = style.get("defaults") or {}
    positive = " ".join(p for p in (prefix.strip(), expansion["expanded_prompt"].strip()) if p)
    if suffix.strip():
        # a preset written in sentences closes the caller's own with a full stop
        positive = positive.rstrip(" ,." if suffix.startswith(".") else " ,") + (suffix if suffix.startswith((",", ".")) else " " + suffix)
    positive = re.sub(r"\s*,(\s*,)+", ",", positive)
    negative_parts: list[str] = []
    for part in (negative, expansion["negative_extra"], style_negative):
        for piece in (part or "").split(","):
            piece = piece.strip()
            if piece and piece.lower() not in {p.lower() for p in negative_parts}:
                negative_parts.append(piece)
    return {
        "positive_prompt": re.sub(r"\s+", " ", positive).strip(),
        "negative_prompt": ", ".join(negative_parts),
        "reference_asset_id": expansion["reference_asset_id"],
        "matched_characters": expansion["matched_characters"],
        "matched_elements": expansion["matched_elements"],
        "element_references": expansion["element_references"],
        "unknown_mentions": expansion["unknown_mentions"],
        "style": style_name,
        "style_defaults": defaults,
    }


CROP_PRESETS = {"full": (0.0, 0.0, 1.0, 1.0), "left_third": (0.0, 0.0, 1 / 3, 1.0),
                "middle_third": (1 / 3, 0.0, 1 / 3, 1.0), "right_third": (2 / 3, 0.0, 1 / 3, 1.0)}


def apply_canonical_crop(store: Store, project_id: str, fields: dict[str, Any],
                         current_canonical: Optional[str] = None) -> dict[str, Any]:
    """"Cast -> Reference sheet -> mark the canonical crop": a turnaround
    sheet shows the character three times (front / three-quarter / back),
    and handing all three to Kontext as *the* reference invites a triptych
    back. `fields["canonical_crop"]` - a preset name (full, left_third,
    middle_third, right_third) or `[x, y, w, h]` as fractions of the image -
    crops `canonical_asset_id` (or the current canonical) into a new image
    asset (lineage: operation "crop", derived_from the sheet, the box) that
    becomes the canonical reference; the sheet is kept in
    reference_asset_ids. Returns the fields to store (no canonical_crop)."""
    fields = dict(fields)
    crop = fields.pop("canonical_crop", None)
    if crop is None or crop == "full":
        return fields
    if isinstance(crop, str):
        if crop not in CROP_PRESETS:
            raise EngineError("bad_crop", f"canonical_crop must be one of {', '.join(CROP_PRESETS)} or [x, y, w, h] fractions")
        box = CROP_PRESETS[crop]
    else:
        try:
            box = tuple(float(v) for v in crop)
        except (TypeError, ValueError):
            box = ()
        if len(box) != 4 or not (0 <= box[0] < 1 and 0 <= box[1] < 1 and 0 < box[2] <= 1 and 0 < box[3] <= 1
                                 and box[0] + box[2] <= 1.0001 and box[1] + box[3] <= 1.0001):
            raise EngineError("bad_crop", "canonical_crop [x, y, w, h] must be fractions of the image (0-1) inside it")
    source_id = fields.get("canonical_asset_id") or current_canonical
    if not source_id:
        raise EngineError("bad_crop", "canonical_crop needs a canonical_asset_id (the reference sheet) to crop")
    src = store.get_asset(source_id)
    if src["kind"] != "image" or src["project_id"] != project_id:
        raise EngineError("bad_crop", f"asset {source_id} is not an image of this project")
    with Image.open(store.data_dir / src["file_path"]) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        w, h = img.size
        left, top = int(round(box[0] * w)), int(round(box[1] * h))
        right, bottom = min(w, int(round((box[0] + box[2]) * w))), min(h, int(round((box[1] + box[3]) * h)))
        if right - left < 64 or bottom - top < 64:
            raise EngineError("bad_crop", "the crop is smaller than 64 px; pick a bigger area")
        cropped = img.crop((left, top, right, bottom))
    asset_id = new_id("a")
    dest = store.path_for_asset_file(asset_id, ".png")
    cropped.save(dest)
    make_thumbnail(dest, store.path_for_thumb(asset_id))
    recipe = {"operation": "crop", "backend": "local", "derived_from": src["id"], "input_asset_ids": [src["id"]],
              "box": [round(v, 4) for v in box], "created_at": now_iso()}
    asset = store.create_asset(project_id=project_id, kind="image", file_path=_rel(store, dest), mime="image/png",
                               width=cropped.width, height=cropped.height, thumb_path=_rel(store, store.path_for_thumb(asset_id)),
                               source="generated", recipe=recipe, asset_id=asset_id,
                               name=_clip(f"canonical crop of {src.get('name') or src['id']}", 80))
    refs = list(fields.get("reference_asset_ids") or [])
    if src["id"] not in refs:
        refs.append(src["id"])
    fields["reference_asset_ids"] = refs
    fields["canonical_asset_id"] = asset["id"]
    return fields


def build_kontext_instruction(store: Store, project_id: str, prompt: str, engine: str = "flux",
                              extra_count: int = 0) -> dict[str, Any]:
    """For `consistent=true` generation ("Cast -> Reference sheet"): turn
    "@Name doing X" into an edit instruction ("the same character from the
    reference, now doing X") instead of inlining the character's full look
    description the way `compose_prompt` does for a fresh txt2img - the
    reference image already carries the look, so the instruction should
    describe only the change. Mentions are resolved the same way (longest
    name, word boundaries, unknowns kept).

    The first mentioned character with a canonical image is the reference
    (`reference_asset_id`, image_1). `engine="qwen21"` phrases it
    Qwen-Image 2.1's way (`<image1>`, `<image2>`...) and gives every other
    mentioned entry with an image - a second character, a location, a prop
    - its own numbered reference: they come back in `reference_asset_ids`
    and number after image_1 and the caller's own `extra_count` references
    (which sit right after image_1). Entries without an image, and every
    extra entry on a single-reference engine, are inlined by their look."""
    pieces, matched, unknown = _scan_mentions(store, project_id, prompt)
    chars = [m for m in matched if element_of(m) == "character"]
    primary = next((m for m in chars if m.get("canonical_asset_id")), None)
    tag, most = REFERENCE_TAGS.get(engine_family(engine), ("", 0))
    multi = bool(tag)
    numbered: dict[str, int] = {}
    refs: list[str] = []
    if multi:
        nxt = 2 + max(0, extra_count)
        for m in matched:
            if m is primary or not m.get("canonical_asset_id") or nxt > most:
                continue
            numbered[m["id"]] = nxt
            refs.append(m["canonical_asset_id"])
            nxt += 1
    several = bool(numbered)
    out: list[str] = []
    for piece in pieces:
        if isinstance(piece, str):
            out.append(piece)
        elif primary is not None and piece["id"] == primary["id"]:
            # alone, the reference is implied ("now dancing"); with others
            # in the scene it has to be named so each one keeps its action
            out.append(f"the character from {tag.format(1)}" if several else "")
        elif piece["id"] in numbered:
            out.append(f"the {_ELEMENT_WORD[element_of(piece)]} from {tag.format(numbered[piece['id']])}")
        else:
            out.append((piece.get("prompt") or piece["name"]).strip())
    scene = re.sub(r"\s+", " ", "".join(out)).strip(" ,")
    # both engines follow explicit preservation best ("keep X, change Y"):
    # name what must not drift, then the new scene
    if multi:
        # the design must not drift, the pose must: "silhouette" here used
        # to freeze every shot in the reference image's stance
        keep = (f"Keep the character from {tag.format(1)} exactly the same design (face, body shape, colours, props), "
                "in a new pose and action as described")
        keeps = [keep] if primary is not None else []
        for m in matched:
            if m["id"] not in numbered:
                continue
            k, word = numbered[m["id"]], _ELEMENT_WORD[element_of(m)]
            if word == "character":
                keeps.append(f"keep the character from {tag.format(k)} exactly the same design too")
            elif word == "place":
                keeps.append(f"set it in the place from {tag.format(k)} (same layout, architecture, lighting and colours)")
            else:
                keeps.append(f"the object from {tag.format(k)} keeps its exact design, shape and colours")
        keep = "; ".join(keeps)
    else:
        keep = "the same character from the reference image, with exactly the same design, proportions and colours"
    instruction = (f"{keep}, now {scene}" if keep else scene) if scene else keep
    # what a character must never get (a faceless head given eyes, an
    # extra limb): the edit has no other place to hear it than the text
    avoid = ", ".join(dict.fromkeys(p.strip() for m in matched for p in str(m.get("negative") or "").split(",") if p.strip()))
    if avoid:
        instruction = f"{instruction}. Do not add: {avoid}"
    return {
        "instruction": instruction, "negative_extra": avoid,
        "reference_asset_id": primary["canonical_asset_id"] if primary else None,
        "reference_asset_ids": refs, "matched_characters": [m["name"] for m in chars],
        "matched_elements": [m["name"] for m in matched if element_of(m) != "character"],
        "unknown_mentions": unknown,
    }


def _find_style(store: Store, project_id: str, style: str) -> dict[str, Any]:
    """A style preset by id or by (case-insensitive) name."""
    try:
        return store.get_style_preset(style)
    except NotFound:
        pass
    presets = store.list_style_presets(project_id)
    for p in presets:
        if p["name"].lower() == style.strip().lower():
            return p
    raise EngineError("unknown_style", f"unknown style '{style}'; available: {', '.join(p['name'] for p in presets)}")


# -------------------------------------------------------------- ComfyUI --

def check_vram_or_wait(backend: Backend, spec: dict[str, Any]) -> None:
    estimate = needed = comfy_driver.estimate_vram_mb(spec, backend.vram_estimates_mb())
    free = backend.vram_free_mb()
    total_of = getattr(backend, "vram_total_mb", None)
    total = total_of() if total_of is not None and free is not None and free < needed else None
    if total and needed > total * VRAM_CARD_SHARE:
        # a model bigger than this card ever frees (the desktop and drivers
        # keep a slice) would wait forever; ComfyUI offloads what does not
        # fit, so ask only for most of the card
        needed = int(total * VRAM_CARD_SHARE)
    if free is not None and free < needed:
        manages = getattr(backend, "comfy_manages_memory", None)
        if manages is not None and manages(estimate):
            return
        raise WaitingForResources(
            f"waiting for {needed} MB of free VRAM for a {spec.get('vram_class', 'sdxl')} job ({free} MB free now); "
            "retrying every 15 s for up to 30 min. Nothing is unloaded automatically - use Backends > Free ComfyUI "
            "memory if you want to make room."
        )


def _comfy(backend: Backend, autostart: Optional[bool] = None):
    """The ComfyUI client, or `Unavailable` with the reason. When ComfyUI is
    a local server that is off, it is started first (standalone, no Faustus
    needed) on a GPU worker thread, or here when `autostart=True` (a request
    that is about to queue a job); status and listing calls never start it."""
    wants = getattr(backend, "wants_comfy_autostart", None)
    if wants is not None and wants(autostart):
        backend.ensure_comfy()
    try:
        comfy = backend.comfy()
    except Exception as exc:  # noqa: BLE001 - resolver failures become one readable reason
        raise Unavailable("image", [f"ComfyUI could not be resolved: {exc}"]) from exc
    if comfy is None and _comfy_port_busy(backend):
        # the server is up (its port listens) but too busy to answer the
        # probe - loading a large model, or a heavy step on a shared card. A
        # GPU job waits for it instead of failing on the spot.
        deadline = time.monotonic() + COMFY_BUSY_WAIT_S
        while comfy is None and time.monotonic() < deadline and _comfy_port_busy(backend):
            time.sleep(COMFY_BUSY_POLL_S)
            try:
                comfy = backend.comfy()
            except Exception:  # noqa: BLE001
                comfy = None
    if comfy is None:
        res = backend.link.sync.resolve("image")
        raise Unavailable("image", (res.details or {}).get("reasons") or [res.reason or "ComfyUI is not reachable"])
    return comfy


# how long a GPU job waits for a ComfyUI that listens but does not answer
COMFY_BUSY_WAIT_S = 600.0
VRAM_CARD_SHARE = 0.85  # the most of a card's memory a job ever waits for (see check_vram_or_wait)
COMFY_BUSY_POLL_S = 5.0


def _comfy_port_busy(backend: Any) -> bool:
    """True on a GPU worker whose ComfyUI port accepts connections (the
    server is alive, only slow). Request threads never wait."""
    bound = getattr(backend, "_bound", None)
    if not getattr(bound, "worker", False):
        return False
    url = getattr(bound, "url", None)
    if not url:
        port = getattr(backend, "main_comfy_port", lambda: None)()
        if port is None:
            return False
        url = f"http://127.0.0.1:{port}"
    from .hoard_link.launch import _port_open

    return _port_open(url, timeout=1.0)


# How long a job may take on ComfyUI. A render on a busy or shared card
# takes far longer than on an idle one (a 5 s Wan clip: ~10 min on an idle
# 16 GB card, 40+ min when a language model spills onto the same GPU), so
# the wait is generous per output kind and PROSPERO_COMFY_TIMEOUT_S
# overrides it for every kind.
COMFY_TIMEOUT_S = {"video": 3600.0, "audio": 1800.0}
COMFY_TIMEOUT_DEFAULT_S = 1200.0


def comfy_timeout_s(kind: Optional[str]) -> float:
    raw = os.environ.get("PROSPERO_COMFY_TIMEOUT_S", "").strip()
    if raw:
        try:
            value = float(raw)
        except ValueError:
            value = 0.0
        if value > 0:
            return value
    return COMFY_TIMEOUT_S.get(kind or "", COMFY_TIMEOUT_DEFAULT_S)


COMFY_QUEUE_CHECK_EVERY_S = 15.0
COMFY_LOST_GRACE_S = 30.0  # a prompt absent from ComfyUI's queue this long (and from its history) is lost


async def _comfy_queue_ids(comfy: Any) -> tuple[set, set]:
    """(running, pending) prompt ids from ComfyUI's `GET /queue`."""
    response = await comfy._client.get(comfy.url + "/queue", timeout=5.0)
    response.raise_for_status()
    queue = response.json() if response.content else {}

    def ids(key: str) -> set:
        items = queue.get(key) if isinstance(queue, dict) else None
        return {item[1] for item in items or [] if isinstance(item, (list, tuple)) and len(item) > 1}

    return ids("queue_running"), ids("queue_pending")


async def _cancel_comfy_prompt(comfy: Any, prompt_id: str) -> str:
    """Stop only this job's prompt on a (possibly shared) ComfyUI.

    A bare ``/interrupt`` stops whatever is executing, which may be another
    job's prompt while ours still waits in ComfyUI's queue. Read the queue
    first: interrupt only when our prompt is the one running (targeted by id),
    dequeue it when pending, and do nothing when it already left the queue.
    The vendored client stays untouched; its transport is reused as-is.
    """
    response = await comfy._client.get(comfy.url + "/queue", timeout=5.0)
    response.raise_for_status()
    queue = response.json() if response.content else {}

    def ids(key: str) -> set:
        items = queue.get(key) if isinstance(queue, dict) else None
        return {item[1] for item in items or [] if isinstance(item, (list, tuple)) and len(item) > 1}

    if prompt_id in ids("queue_running"):
        (await comfy._client.post(comfy.url + "/interrupt", json={"prompt_id": prompt_id},
                                  timeout=5.0)).raise_for_status()
        return "interrupted"
    if prompt_id in ids("queue_pending"):
        (await comfy._client.post(comfy.url + "/queue", json={"delete": [prompt_id]},
                                  timeout=5.0)).raise_for_status()
        return "dequeued"
    return "not_queued"


def _queue_tolerant(backend: Any, comfy: Any, workflow: dict[str, Any], client_id: str) -> str:
    """POST the prompt, riding out a ComfyUI too busy to answer in time. A
    timed-out POST may still have been accepted, so before sending it again
    look for our client_id in ComfyUI's queue - never queue the same render
    twice."""
    last: Optional[Exception] = None
    for attempt in range(4):
        try:
            return backend.run_async(comfy.queue(workflow, client_id))
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = exc
        for _ in range(6):  # up to ~30 s to see whether it got in after all
            time.sleep(COMFY_BUSY_POLL_S)
            found = _queued_prompt_for(backend, comfy, client_id)
            if found:
                return found
    raise last if last else RuntimeError("could not queue the prompt")


def _queued_prompt_for(backend: Any, comfy: Any, client_id: str) -> Optional[str]:
    async def look() -> Optional[str]:
        resp = await comfy._client.get(comfy.url + "/queue", timeout=10.0)
        resp.raise_for_status()
        data = resp.json() if resp.content else {}
        for key in ("queue_running", "queue_pending"):
            for item in data.get(key) or []:
                if (isinstance(item, (list, tuple)) and len(item) > 3 and isinstance(item[3], dict)
                        and item[3].get("client_id") == client_id):
                    return str(item[1])
        return None

    try:
        return backend.run_async(look())
    except Exception:  # noqa: BLE001 - still too busy; the caller tries again
        return None


def _run_comfy_workflow(backend: Backend, workflow: dict[str, Any], uploads: list[tuple[bytes, str]],
                         progress: Callable[..., None], timeout_s: float, output_node: Optional[str]) -> list:
    comfy = _comfy(backend)
    for data, name in uploads:
        for attempt in range(4):  # same name overwrites, so a retry is harmless
            try:
                backend.run_async(comfy.upload_image(data, name))
                break
            except (httpx.TimeoutException, httpx.TransportError):
                if attempt == 3:
                    raise
                time.sleep(COMFY_BUSY_POLL_S)
    client_id = str(uuid.uuid4())
    record = getattr(progress, "record_comfy_submission", None)
    receipt = {"phase": "intent", "client_id": client_id,
               "workflow_sha256": hashlib.sha256(json.dumps(workflow, sort_keys=True).encode("utf-8")).hexdigest()}
    if record is not None:
        endpoint = urlsplit(comfy.url)
        host = endpoint.hostname or ""
        host = f"[{host}]" if ":" in host else host
        receipt["endpoint"] = urlunsplit((endpoint.scheme, host + (f":{endpoint.port}" if endpoint.port else ""),
                                          endpoint.path, "", ""))
        record(receipt)  # durable commit precedes the potentially accepted POST
    prompt_id = _queue_tolerant(backend, comfy, workflow, client_id)
    if record is not None:
        record(dict(receipt, phase="accepted", prompt_id=prompt_id))
    deadline = time.monotonic() + timeout_s
    cancelled = getattr(progress, "cancelled", lambda: False)
    next_queue_check = time.monotonic() + COMFY_QUEUE_CHECK_EVERY_S
    missing_since: Optional[float] = None
    while True:
        if cancelled():
            try:
                backend.run_async(_cancel_comfy_prompt(comfy, prompt_id))
            except Exception:  # pragma: no cover - best effort
                pass
            raise JobCancelled("cancelled")
        try:
            backend.run_async(comfy.wait(prompt_id, timeout_s=2.0, poll_interval_s=0.5))
            break
        except (TimeoutError, httpx.TimeoutException, httpx.TransportError) as exc:
            now = time.monotonic()
            if now >= next_queue_check:
                # not in the history yet: if it is not in ComfyUI's queue either, ComfyUI forgot
                # the prompt (it was restarted, or the job was deleted there) and waiting is pointless
                next_queue_check = now + COMFY_QUEUE_CHECK_EVERY_S
                try:
                    running, pending = backend.run_async(_comfy_queue_ids(comfy))
                except Exception:  # noqa: BLE001 - busy or an odd server: rely on the deadline
                    running = pending = None
                if running is not None and prompt_id not in running and prompt_id not in pending:
                    missing_since = missing_since or now
                    if now - missing_since > COMFY_LOST_GRACE_S:
                        raise EngineError("comfy_lost_job", f"ComfyUI no longer has job {prompt_id} in its queue or history "
                                          "(it was probably restarted, or the job was deleted there); run it again") from None
                else:
                    missing_since = None
            # TimeoutError: not finished yet. An httpx timeout or dropped
            # connection: ComfyUI is too busy to answer /history right now
            # (a model loading, a heavy step) - the render is still going,
            # so keep polling until the job's own deadline instead of failing
            if not isinstance(exc, TimeoutError) and time.monotonic() <= deadline:
                time.sleep(1.0)
            if time.monotonic() > deadline:
                # a render given up on must not stay on the card: it would
                # keep the GPU (and any language model sharing it) busy for
                # an output nobody collects
                try:
                    stopped = backend.run_async(_cancel_comfy_prompt(comfy, prompt_id))
                except Exception:  # noqa: BLE001 - best effort
                    stopped = "unknown"
                what = {"interrupted": "stopped it there", "dequeued": "took it out of ComfyUI's queue"}.get(
                    stopped, "it may still be running there - check ComfyUI's queue")
                raise EngineError("comfy_timeout", f"ComfyUI did not finish job {prompt_id} within {int(timeout_s)} s; "
                                  f"{what}. On a shared or busy GPU free it first (the header shows who holds it) "
                                  "or raise PROSPERO_COMFY_TIMEOUT_S") from None
    for attempt in range(6):
        try:
            outputs = backend.run_async(comfy.outputs(prompt_id))
            break
        except (httpx.TimeoutException, httpx.TransportError):
            if attempt == 5:
                raise
            time.sleep(COMFY_BUSY_POLL_S)
    saved = [o for o in outputs if o.type == "output"]
    if output_node:                 # a template that ends in PreviewImage leaves its files in ComfyUI's temporary folder
        preferred = [o for o in outputs if o.node_id == output_node]
        saved = preferred or saved
    return saved


def _download_output(backend: Backend, output) -> bytes:
    comfy = _comfy(backend)
    for attempt in range(6):
        try:
            return backend.run_async(comfy.download(output))
        except (httpx.TimeoutException, httpx.TransportError):
            if attempt == 5:
                raise
            time.sleep(COMFY_BUSY_POLL_S)
    raise RuntimeError("unreachable")


_object_info_cache_hash: dict[str, str] = {}


def object_info_cache_path(data_dir: Path, profile=None) -> Path:
    name = f"object_info-{profile['id'].partition(':')[2]}.json" if profile else "object_info.json"
    return Path(data_dir) / "comfy" / name


def _object_info(backend: Backend, autostart: Optional[bool] = None, *, use_cache: bool = True) -> dict[str, Any]:
    """The live `/object_info`, also saved to `data/comfy/object_info.json`
    whenever it changes, so UI-format workflows can still be converted while
    ComfyUI is off (see `cached_object_info`)."""
    comfy = _comfy(backend, autostart)
    profile = getattr(getattr(backend, "_bound", None), "profile", None)
    path = object_info_cache_path(backend.data_dir, profile)
    try:
        info = backend.run_async(comfy.object_info())
    except httpx.TimeoutException as exc:
        # up but too busy to answer (a long render holds it): the node list
        # does not change while it runs, so the last saved copy is as good
        # and the job just waits its turn in ComfyUI's queue
        if use_cache and path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        raise Unavailable("image", [f"ComfyUI is not answering ({type(exc).__name__}): start it in Backends > "
                                    "Local services (or studio_service_start), or turn on autostart"]) from exc
    except httpx.TransportError as exc:
        raise Unavailable("image", [f"ComfyUI is not answering ({type(exc).__name__}): start it in Backends > "
                                    "Local services (or studio_service_start), or turn on autostart"]) from exc
    try:
        if info:
            # Schema order determines positional widgets, including dynamic
            # combo children that have no separate input_order metadata.
            blob = json.dumps(info)
            digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()
            if _object_info_cache_hash.get(str(path)) != digest:
                path.parent.mkdir(parents=True, exist_ok=True)
                write_text_atomic(path, blob)
                _object_info_cache_hash[str(path)] = digest
    except OSError:
        pass  # the cache is a convenience; never fail a job over it
    return info


def object_info_live_or_cached(backend: Backend) -> dict[str, Any]:
    """For converting a UI-format workflow: live when ComfyUI answers, else the
    last copy saved by `_object_info`."""
    try:
        return _object_info(backend)
    except Exception as live_exc:  # noqa: BLE001
        path = object_info_cache_path(backend.data_dir)
        if path.is_file():
            return json.loads(path.read_text(encoding="utf-8"))
        raise RuntimeError(str(live_exc) or "ComfyUI is not reachable") from live_exc


def _svd_size(width: int, height: int) -> tuple[int, int]:
    if width > height * 1.2:
        return 1024, 576
    if height > width * 1.2:
        return 576, 1024
    return 768, 768


def _depth_guide(store: Store, asset_id: str, values: dict[str, Any]) -> bytes:
    asset = store.get_asset(asset_id)
    if asset["kind"] != "image":
        raise EngineError("depth_not_image", "the depth guide must be an image")
    with Image.open(store.data_dir / asset["file_path"]) as guide:
        width, height = values["width"], values["height"]
        if any(isinstance(side, bool) or not isinstance(side, int) or side < 256 or side > 2048 or side % 16
               for side in (width, height)):
            raise EngineError("bad_depth_size", "guided images need width and height from 256 to 2048 in multiples of 16")
        if abs(guide.width * height - guide.height * width) > 8 * max(guide.size):
            raise EngineError("bad_depth_aspect", "the canvas must match the aspect ratio of the depth guide")
        if guide.mode.startswith("I;16") or (guide.format == "PNG" and guide.mode == "I"):
            # Keep the take's fixed near/far mapping and the zero background.
            # Converting I;16 directly to RGB clips all values over 255.
            pixels = np.asarray(guide, dtype=np.uint32)
            guide = Image.fromarray(((pixels + 128) // 257).astype(np.uint8))
        else:
            guide = guide.convert("L")
        output = io.BytesIO()
        guide.resize((width, height), Image.Resampling.BILINEAR).convert("RGB").save(output, format="PNG")
        return output.getvalue()


def _draft_layers(store: Store, ids: list[str], size: tuple[int, int]) -> list[Image.Image]:
    """Read full-canvas object renders whose alpha already accounts for occlusion."""
    if not isinstance(ids, list) or len(ids) > 8 or any(not isinstance(aid, str) or not aid for aid in ids):
        raise EngineError("bad_draft_layers", "object_asset_ids must be a list of up to eight image asset IDs")
    layers = []
    for aid in ids:
        asset = store.get_asset(aid)
        if asset["kind"] != "image":
            raise EngineError("bad_draft_layer", f"object layer {aid} must be an image")
        with Image.open(store.data_dir / asset["file_path"]) as layer:
            if layer.size != size or ("A" not in layer.getbands() and "transparency" not in layer.info):
                raise EngineError("bad_draft_layer", f"object layer {aid} needs alpha and the draft canvas size {size}")
            layers.append(layer.convert("RGBA"))
    return layers


def _apply_draft_layers(data: bytes, layers: list[Image.Image]) -> bytes:
    with Image.open(io.BytesIO(data)) as rendered:
        image = rendered.convert("RGBA")
    if image.size != layers[0].size:
        raise EngineError("bad_draft_output_size", "the render and its object layers have different sizes")
    for layer in layers:
        image.alpha_composite(layer)
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


_GRIP_GUIDES = ("color_asset_id", "part_ids_asset_id")


def _draft_extra_inputs(settings: dict) -> list[str]:
    ids = []
    if settings.get("paper"):
        ids.append(settings["paper"]["asset_id"])
    if settings.get("identity"):
        ids.extend(settings["identity"].get("reference_asset_ids", []))
    if settings.get("continuity_asset_id"):
        ids.append(settings["continuity_asset_id"])
    return ids


def _draft_paper(store: Store, paper: dict, layer_count: int, source_size: tuple[int, int],
                 output_size: tuple[int, int]) -> tuple[int, Image.Image]:
    if (not isinstance(paper, dict) or set(paper) != {"asset_id", "layer", "quad"}
            or not isinstance(paper["asset_id"], str) or type(paper["layer"]) is not int
            or not 0 <= paper["layer"] < layer_count):
        raise ValueError("paper needs an image asset_id, object layer index and projected quad")
    asset = store.get_asset(paper["asset_id"])
    if asset["kind"] != "image":
        raise ValueError("paper needs an image reference")
    with Image.open(store.data_dir / asset["file_path"]) as image:
        projected = draft_art.project_paper(image, source_size, paper["quad"])
    return paper["layer"], projected.resize(output_size, Image.Resampling.LANCZOS)


def _draft_part_ids(ids: object) -> bool:
    return isinstance(ids, list) and all(type(part) is int and 1 <= part <= 255 for part in ids)


def _draft_identity_check(store: Store, settings: dict, position_id: str, reference_ids: list[str], vision_provider):
    if (not isinstance(settings, dict) or set(settings) - {"threshold", "max_attempts", "part_ids",
                                                           "reference_asset_ids", "notes"}):
        raise EngineError("bad_draft_identity", "identity needs a threshold and the character part_ids")
    threshold = settings.get("threshold", 6.5)
    attempts = settings.get("max_attempts", 3)
    parts = settings.get("part_ids")
    ids = settings.get("reference_asset_ids", reference_ids)
    notes = settings.get("notes", "")
    if (type(threshold) not in (int, float) or not 0 <= threshold <= 10
            or type(attempts) is not int or not 1 <= attempts <= 4 or not _draft_part_ids(parts) or not parts
            or not isinstance(ids, list) or not 1 <= len(ids) <= identity_mod.MAX_REFS
            or any(not isinstance(aid, str) or not aid for aid in ids)
            or not isinstance(notes, str) or len(notes) > 400):
        raise EngineError("bad_draft_identity", "identity takes threshold 0-10, max_attempts 1-4, character part_ids "
                          "and up to three reference image IDs")
    ref_images = [identity_mod.asset_image(store, aid, side=640) for aid in ids]
    if any(image is None for image in ref_images):
        raise EngineError("bad_draft_identity", "all identity references must be available images")
    position = store.get_asset(position_id)
    with Image.open(store.data_dir / position["file_path"]) as labels:
        if labels.mode != "L":
            raise EngineError("bad_draft_identity", "part IDs must be an 8-bit grayscale PNG")
        area = Image.fromarray(np.isin(np.asarray(labels), parts).astype(np.uint8))
    box = area.getbbox()
    if box is None:
        raise EngineError("bad_draft_identity", "none of the identity part_ids are visible in the blocking")
    margin = max(2, round(min(area.size) * 0.026))
    crop = (max(0, box[0] - margin), max(0, box[1] - margin),
            min(area.width, box[2] + margin), min(area.height, box[3] + margin))
    vision, model = vision_provider() if vision_provider else (None, None)
    if vision is None:
        raise EngineError("draft_identity_unavailable", "the configured family vision model is needed to score identity")
    refs = [identity_mod._jpeg(image) for image in ref_images]
    prompt = identity_mod.vision_prompt("the draft key character", notes, len(refs))
    prompt += (
        "\nIgnore the held objects and any details cropped out. Compare the visible face, hair, sleeve colours, "
        "clothing and belt directly. Give at most 6 when one of these visible details clearly contradicts the reference."
    )

    def check(data: bytes) -> tuple[float, str]:
        with Image.open(io.BytesIO(data)) as image:
            scale = (image.width / area.width, image.height / area.height)
            box = tuple(round(p * scale[i % 2]) for i, p in enumerate(crop))
            sample = identity_mod._jpeg(image.crop(box).convert("RGB"))
        try:
            score, why = identity_mod.parse_identity(vision([*refs, sample], prompt))
        except Exception as exc:
            raise EngineError("draft_identity_unavailable", f"identity model could not score the key: {exc}") from exc
        if score is None:
            raise EngineError("draft_identity_unavailable", "the identity model returned no identity score")
        return score, why

    return check, threshold, attempts, model


def _draft_continuity(store: Store, asset_id: str, guide: dict) -> tuple[Image.Image, Image.Image]:
    if not isinstance(asset_id, str) or not asset_id:
        raise ValueError("continuity_asset_id needs an earlier draft key")
    key = store.get_asset(asset_id)
    previous_id = ((key.get("recipe") or {}).get("draft_grip") or {}).get("part_ids_asset_id")
    if key["kind"] != "image" or not previous_id or key["project_id"] != guide["project_id"]:
        raise ValueError("the continuity key must be a guided draft from the same project")
    previous = store.get_asset(previous_id)
    with Image.open(store.data_dir / key["file_path"]) as frame, Image.open(
        store.data_dir / previous["file_path"]
    ) as labels:
        return frame.convert("RGBA"), labels.copy()


def _draft_grip(store: Store, settings: dict, object_ids: list[str], depth_id: str,
                size: tuple[int, int]) -> grip_mod.GripRegion:
    required = {*_GRIP_GUIDES, "grip_ids", "prop_mask_asset_ids"}
    optional = {"paint_props", "finish_prompt", "preserve_ids", "paper", "contacts", "identity",
                "cylinder_layers", "continuity_asset_id"}
    if not isinstance(settings, dict) or not required <= settings.keys() <= required | optional:
        raise EngineError("bad_draft_grip", "draft_grip needs color_asset_id, part_ids_asset_id, grip_ids and prop_mask_asset_ids")
    grip_ids = settings["grip_ids"]
    preserve_ids = settings.get("preserve_ids", [])
    if not _draft_part_ids(grip_ids) or not grip_ids or not _draft_part_ids(preserve_ids):
        raise EngineError("bad_draft_grip", "grip_ids and preserve_ids take nonzero part labels from the blocking key")
    if not depth_id or not isinstance(object_ids, list) or not object_ids:
        raise EngineError("bad_draft_grip", "draft_grip requires depth_asset_id and object_asset_ids")
    mask_ids = settings["prop_mask_asset_ids"]
    if not isinstance(mask_ids, list) or len(mask_ids) != len(object_ids):
        raise EngineError("bad_draft_grip", "supply the full prop masks in object_asset_ids order")
    paint_props = settings.get("paint_props", False)
    finish_prompt = settings.get("finish_prompt", "")
    if not isinstance(paint_props, bool) or not isinstance(finish_prompt, str) or len(finish_prompt) > 1000:
        raise EngineError("bad_draft_grip", "paint_props must be a boolean and finish_prompt at most 1000 characters")
    guides = [settings[key] for key in _GRIP_GUIDES]
    if any(not isinstance(aid, str) or not aid for aid in [*guides, *mask_ids]):
        raise EngineError("bad_draft_grip", "the blocking guides and prop masks must be image asset IDs")
    color, labels, *masks = [store.get_asset(aid) for aid in [*guides, *mask_ids]]
    if any(asset["kind"] != "image" for asset in (color, labels, *masks)):
        raise EngineError("bad_draft_grip", "the blocking guides and prop masks must be images")
    with (Image.open(store.data_dir / color["file_path"]) as color_image,
          Image.open(store.data_dir / labels["file_path"]) as label_image,
          Image.open(store.data_dir / store.get_asset(depth_id)["file_path"]) as depth_image):
        if label_image.size != depth_image.size:
            raise EngineError("bad_draft_grip", "part IDs and depth must share the blocking pixel grid")
        layers = _draft_layers(store, object_ids, label_image.size)
        full_masks = []
        for mask in masks:
            with Image.open(store.data_dir / mask["file_path"]) as image:
                if image.mode != "L":
                    raise EngineError("bad_draft_grip", "the full prop masks must be grayscale")
                full_masks.append(image.copy())
        try:
            paper = _draft_paper(store, settings["paper"], len(layers), label_image.size, size) if "paper" in settings else None
            cylinders = settings.get("cylinder_layers", [])
            if (not isinstance(cylinders, list)
                    or any(type(index) is not int or not 0 <= index < len(layers) for index in cylinders)
                    or len(set(cylinders)) != len(cylinders)
                    or (paper and paper[0] in cylinders)):
                raise ValueError("cylinder_layers must be distinct object indices outside the paper layer")
            continuity = (_draft_continuity(store, settings["continuity_asset_id"], labels)
                          if "continuity_asset_id" in settings else None)
            return grip_mod.GripRegion(color_image, label_image, grip_ids, layers, full_masks, size, paint_props,
                                       preserve_ids, paper=paper, contacts=settings.get("contacts"),
                                       cylinder_layers=cylinders, continuity=continuity)
        except (ValueError, np.linalg.LinAlgError) as exc:
            raise EngineError("bad_draft_grip", str(exc)) from exc


_GRIP_PROMPT = (
    "Finish the blocked region of <image1> as a continuous painting, borrowing the colors, costume, "
    "skin tones and brushwork from <image2>. Follow the pose, hand placement and object outlines in <image1>. "
    "Replace the temporary block colors with matching skin and clothing. Paint exactly one hand per wrist. "
    "Connect the shoulder through the sleeve and wrist to its hand. Where a hand touches a held object, "
    "wrap the fingers around its edge in a natural grip, with the near fingers in front "
    "and the far fingers hidden by the object. Keep the accessory's position and outline, layout, camera and lighting."
)


def _paint_grip(backend: Backend, progress, grip: grip_mod.GripRegion, data: bytes,
                graph: dict, spec: dict, recipe: dict, object_info: dict) -> bytes:
    base, guide = grip.prepare(data)
    longest = max(guide.size)
    width, height = (max(256, round(512 * side / longest / 16) * 16) for side in guide.size)
    settings = {**recipe["grip_params"], "seed": recipe["params"]["seed"], "width": width, "height": height}
    workflow = comfy_driver.apply_params(graph, spec, settings)
    guide_bytes = grip_mod.png_bytes(guide.resize((width, height), Image.Resampling.LANCZOS))
    guide_name = f"prospero_grip_{hashlib.sha256(guide_bytes).hexdigest()[:24]}.png"
    style_bytes = grip_mod.png_bytes(base.crop(grip.box).convert("RGB").resize((width, height), Image.Resampling.LANCZOS))
    style_name = f"prospero_grip_style_{hashlib.sha256(style_bytes).hexdigest()[:24]}.png"
    comfy_driver.wire_reference_group(workflow, spec, [guide_name, style_name])
    problems = convert_mod.validate_values(workflow, object_info) if object_info else []
    if problems:
        raise EngineError("comfy_validation", "the grip pass workflow is invalid: " + "; ".join(problems[:4]))
    outputs = _run_comfy_workflow(backend, workflow, [(guide_bytes, guide_name), (style_bytes, style_name)], progress,
                                  timeout_s=comfy_timeout_s("image"), output_node=spec["output_node"])
    if not outputs:
        raise EngineError("no_outputs", "the grip pass saved no image")
    replay = {key: recipe[key] for key in (
        "template", "template_hash", "params", "input_asset_ids", "depth_asset_id",
        "object_asset_ids", "draft_grip", "grip_params", "grip_template_hash",
    )}
    with Image.open(io.BytesIO(_download_output(backend, outputs[0]))) as painted:
        return grip.finish(base, painted, replay)


def run_template(store: Store, backend: Backend, job: dict[str, Any], progress: Callable[..., None], *,
                 template_name: str, values: dict[str, Any], operation: str, count: int = 1,
                 reference_asset_id: Optional[str] = None, reference_asset_ids: Optional[list[str]] = None,
                 mask_asset_id: Optional[str] = None, driving_asset_id: Optional[str] = None,
                 driving_start_s: float = 0.0, audio_asset_id: Optional[str] = None, audio_start_s: float = 0.0,
                 audio_seconds: Optional[float] = None, end_asset_id: Optional[str] = None,
                 extra_recipe: Optional[dict[str, Any]] = None, name: Optional[str] = None,
                 use_vocals: bool = True, control_video: Optional[tuple[bytes, bytes]] = None,
                 source_video: Optional[bytes] = None, depth_asset_id: Optional[str] = None,
                 object_asset_ids: Optional[list[str]] = None,
                 draft_grip: Optional[dict] = None, grip_values: Optional[dict] = None,
                 vision_provider=None, exact_seed: bool = False,
                 postprocess: Optional[Callable[[bytes], bytes]] = None,
                 character_key: Optional[dict] = None) -> dict[str, Any]:
    """Run one workflow template `count` times (seed, seed+1, ...) and import
    each output as an asset whose recipe can re-run it exactly."""
    project_id = job["project_id"]
    try:
        workflow, spec = comfy_driver.load_template(template_name, store.data_dir)
    except comfy_driver.WorkflowError as exc:
        raise EngineError("unknown_template", str(exc)) from exc
    anchor = None
    if spec.get("character_sheet_anchor"):
        anchor = character_keys.prepare(store, project_id, {**(character_key or {}), "depth_asset_id": depth_asset_id},
                                        reference_asset_ids or [], (values["width"], values["height"]))
    layers = []
    grip = None
    identity_check = None
    identity_reports = {}
    use_grip = draft_grip is not None
    if use_grip:
        if template_name != "qwen21_depth":
            raise EngineError("bad_draft_grip", "draft_grip is supported by qwen21_depth")
        grip_graph, grip_spec = comfy_driver.load_template("qwen21_edit", store.data_dir)
    elif object_asset_ids is not None:
        if not spec.get("depth_image_node"):
            raise EngineError("bad_draft_layers", f"template '{template_name}' does not take object layers")
        layers = _draft_layers(store, object_asset_ids, (values["width"], values["height"]))
    started = time.monotonic()
    progress(0.02, "checking free VRAM")
    check_vram_or_wait(backend, spec)
    progress(0.05, "validating against ComfyUI")
    object_info = _object_info(backend)
    profile = getattr(getattr(backend, "_bound", None), "profile", None)
    try:
        values = comfy_driver.validate_against_object_info(spec, values, object_info, workflow)
    except comfy_driver.ValidationError as exc:
        raise EngineError("comfy_validation", str(exc)) from exc

    uploads: list[tuple[bytes, str]] = []
    input_ids: list[str] = []
    group_names: list[str] = []
    extra_names: list[str] = []
    reference_group = spec.get("reference_group")
    if reference_group:
        refs = list(reference_asset_ids or ([reference_asset_id] if reference_asset_id else []))
        refs = [r for r in refs if r]
        minimum = int(reference_group.get("min", 1))
        maximum = int(reference_group.get("max", len(reference_group.get("nodes") or []) or 10))
        if len(refs) < minimum:
            raise EngineError("reference_required",
                              f"template '{template_name}' needs at least {minimum} reference image(s) (reference_asset_ids)")
        if len(refs) > maximum:
            raise EngineError("too_many_references", f"template '{template_name}' accepts at most {maximum} reference images")
        for ref_id in refs:
            ref = store.get_asset(ref_id)
            if ref["kind"] != "image":
                raise EngineError("reference_not_image", f"reference {ref['id']} is {ref['kind']}, not an image")
            ref_path = store.data_dir / ref["file_path"]
            ref_name = f"prospero_{ref['id']}{ref_path.suffix}"
            if anchor and not group_names:
                ref_name = f"prospero_anchor_{anchor[2]['anchor_sha256']}.png"
                uploads.append((anchor[0], ref_name))
            else:
                uploads.append((ref_path.read_bytes(), ref_name))
            group_names.append(ref_name)
            input_ids.append(ref["id"])
    elif spec.get("requires_reference"):
        if not reference_asset_id and reference_asset_ids and spec.get("extra_image_nodes"):
            reference_asset_id = reference_asset_ids[0]
        if not reference_asset_id:
            raise EngineError("reference_required", f"template '{template_name}' needs a reference image (reference_asset_id)")
        ref = store.get_asset(reference_asset_id)
        if ref["kind"] != "image":
            raise EngineError("reference_not_image", f"reference {ref['id']} is {ref['kind']}, not an image")
        ref_path = store.data_dir / ref["file_path"]
        ref_name = f"prospero_{ref['id']}{ref_path.suffix}"
        uploads.append((ref_path.read_bytes(), ref_name))
        input_ids.append(ref["id"])
        # an imported app's further image inputs, in order, from reference_asset_ids
        extra_nodes = list(spec.get("extra_image_nodes") or [])
        extra_refs = [r for r in (reference_asset_ids or []) if r and r != ref["id"]] if extra_nodes else []
        if len(extra_refs) > len(extra_nodes):
            raise EngineError("too_many_references", f"template '{template_name}' takes {1 + len(extra_nodes)} image(s)")
        for ref_id in extra_refs:
            extra = store.get_asset(ref_id)
            if extra["kind"] != "image":
                raise EngineError("reference_not_image", f"reference {extra['id']} is {extra['kind']}, not an image")
            extra_path = store.data_dir / extra["file_path"]
            extra_names.append(f"prospero_{extra['id']}{extra_path.suffix}")
            uploads.append((extra_path.read_bytes(), extra_names[-1]))
            input_ids.append(extra["id"])
    if spec.get("requires_mask"):
        if not mask_asset_id:
            raise EngineError("mask_required", "inpainting needs mask_asset_id (a black/white image, white = repaint)")
        mask = store.get_asset(mask_asset_id)
        mask_path = store.data_dir / mask["file_path"]
        mask_name = f"prospero_{mask['id']}_mask{mask_path.suffix}"
        uploads.append((mask_path.read_bytes(), mask_name))
        input_ids.append(mask["id"])

    depth_name = None
    if spec.get("depth_image_node"):
        if not depth_asset_id:
            raise EngineError("depth_required", f"template '{template_name}' needs depth_asset_id")
        if depth_asset_id in input_ids:
            raise EngineError("depth_is_reference", "the depth guide and identity must be separate assets")
        depth_name = f"prospero_{depth_asset_id}_depth_{values['width']}x{values['height']}.png"
        uploads.append((_depth_guide(store, depth_asset_id, values), depth_name))
        input_ids.append(depth_asset_id)
        if use_grip:
            grip = _draft_grip(store, draft_grip, object_asset_ids, depth_asset_id, (values["width"], values["height"]))
            if "identity" in draft_grip:
                identity_check, threshold, identity_attempts, identity_model = _draft_identity_check(
                    store, draft_grip["identity"], draft_grip["part_ids_asset_id"], input_ids[:-1], vision_provider)
                if exact_seed:
                    identity_attempts = 1
            if grip_values is None:
                finish = " ".join(filter(None, [_GRIP_PROMPT, draft_grip.get("finish_prompt"), grip.contact_prompt]))
                grip_values = {**grip_spec["defaults"], "custom_size": True, "resolution": 512, "steps": 12,
                               "positive_prompt": finish,
                               **{key: values[key] for key in ("unet_name", "clip_name", "vae_name") if key in values}}
            try:
                grip_values = comfy_driver.validate_against_object_info(grip_spec, grip_values, object_info, grip_graph)
            except comfy_driver.ValidationError as exc:
                raise EngineError("comfy_validation", str(exc)) from exc

    end_name: Optional[str] = None
    if spec.get("end_image_node"):
        if not end_asset_id:
            if spec.get("requires_end_image"):
                raise EngineError("end_image_required", f"template '{template_name}' needs the image the clip ends on "
                                                        "(end_asset_id)")
        else:
            end = store.get_asset(end_asset_id)
            if end["kind"] != "image":
                raise EngineError("end_not_image", f"end frame {end['id']} is {end['kind']}, not an image")
            end_path = store.data_dir / end["file_path"]
            end_name = f"prospero_{end['id']}_end{end_path.suffix}"
            uploads.append((end_path.read_bytes(), end_name))
            input_ids.append(end["id"])

    driving_name: Optional[str] = None
    if spec.get("driving_video_node"):
        if not driving_asset_id:
            raise EngineError("driving_video_required", f"template '{template_name}' needs a driving video "
                                                        "(driving_asset_id: the motion to copy)")
        drive = store.get_asset(driving_asset_id)
        if drive["kind"] != "video":
            raise EngineError("driving_not_video", f"driving asset {drive['id']} is {drive['kind']}, not a video")
        fps = float(values.get("fps") or 24)
        seconds = (int(values.get("length") or 81) + 2) / fps
        clip = _driving_clip(store, drive, float(driving_start_s or 0), seconds, fps,
                             int(values.get("width") or 832), int(values.get("height") or 480))
        driving_name = f"prospero_{drive['id']}_{int(float(driving_start_s or 0) * 1000)}.mp4"
        uploads.append((clip, driving_name))
        input_ids.append(drive["id"])

    control_names: Optional[tuple[str, str]] = None
    if spec.get("control_video_node"):
        if not control_video:
            raise EngineError("control_required", f"template '{template_name}' needs a control video and its mask")
        tag = new_id("ctl")
        control_names = (f"prospero_{tag}_control.mp4", f"prospero_{tag}_mask.mp4")
        uploads += [(control_video[0], control_names[0]), (control_video[1], control_names[1])]

    source_name: Optional[str] = None
    if spec.get("source_video_node"):
        if not source_video:
            raise EngineError("source_required", f"template '{template_name}' needs the video to edit")
        source_name = f"prospero_{new_id('src')}_source.mp4"
        uploads.append((source_video, source_name))

    audio_name: Optional[str] = None
    vocals_name: Optional[str] = None
    if spec.get("audio_node"):
        if not audio_asset_id:
            raise EngineError("audio_required", f"template '{template_name}' needs the audio to sing or speak "
                                                "(audio_asset_id, audio_start_s, audio_seconds)")
        sound = store.get_asset(audio_asset_id)
        if sound["kind"] not in ("audio", "video"):
            raise EngineError("audio_not_audio", f"asset {sound['id']} is {sound['kind']}, not audio")
        seconds = float(audio_seconds or 0) or (int(values.get("length") or 77) * int(values.get("chunks") or 1)
                                                / float(values.get("fps") or 16))
        audio_name = f"prospero_{sound['id']}_{int(float(audio_start_s or 0) * 1000)}_{int(seconds * 1000)}.wav"
        uploads.append((_audio_clip(store, sound, float(audio_start_s or 0), seconds), audio_name))
        input_ids.append(sound["id"])
        if use_vocals:
            # the song's own vocals stem, when it was split: the lips follow a
            # clean voice, while the clip keeps the full mix as its sound
            from . import stems as stems_mod
            vocals = stems_mod.existing(store, sound["id"]).get("vocals")
            if vocals:
                vocals_name = f"prospero_{vocals}_{int(float(audio_start_s or 0) * 1000)}_{int(seconds * 1000)}.wav"
                uploads.append((_audio_clip(store, store.get_asset(vocals), float(audio_start_s or 0), seconds), vocals_name))
                input_ids.append(vocals)

    if grip:
        input_ids.extend(draft_grip[key] for key in _GRIP_GUIDES)
        input_ids.extend(draft_grip["prop_mask_asset_ids"])
        input_ids.extend(_draft_extra_inputs(draft_grip))
    if layers or grip:
        input_ids.extend(object_asset_ids)
    count = max(1, min(int(count or 1), 8))
    thash = comfy_driver.template_hash(workflow, spec)
    grip_hash = comfy_driver.template_hash(grip_graph, grip_spec) if grip else None
    assets = []
    resumable = job.get("type") in ("generate_image", "edit_image")
    base_seed = None
    completed = {}
    if resumable:
        attempts = store.retry_lineage(store.get_job(job["id"]))
        for attempt in attempts:
            previous = attempt.get("outputs") or {}
            for index, ids in (previous.get("comfy_batches") or {}).items():
                completed.setdefault(index, ids)
            if base_seed is None:
                base_seed = previous.get("comfy_base_seed")
        if base_seed is None:
            # The first checkpoints recorded assets but had no separate seed field.
            for index, ids in completed.items():
                if not ids:
                    continue
                try:
                    recipe = store.get_asset(ids[0]).get("recipe") or {}
                except NotFound:
                    continue
                effective_seed = (recipe.get("params") or {}).get("seed")
                if effective_seed is not None:
                    base_seed = int(effective_seed) - int(index)
                    break
    if base_seed is None:
        base_seed = int(values.get("seed") if values.get("seed") is not None else random_seed())
    if resumable:
        previous = attempts[0].get("outputs") or {}
        store.update_job(job["id"], outputs={**previous, "comfy_base_seed": base_seed})
    batches = {}

    def checkpoint_batch(index: int, batch: list[dict[str, Any]]) -> None:
        batches[str(index)] = [asset["id"] for asset in batch]
        store.update_job(job["id"], outputs={"asset_ids": [asset["id"] for asset in assets],
                                              "comfy_batches": batches, "comfy_base_seed": base_seed,
                                              **({"draft_identity": identity_reports} if identity_reports else {})})

    upload_pending = True
    for i in range(count):
        progress.check_cancel() if hasattr(progress, "check_cancel") else None
        seed = base_seed + i
        seeds = [(seed + count * attempt) % (2**64) for attempt in range(identity_attempts)] if identity_check else [seed]
        run_values = {**values, "seed": seeds[0]}
        ids = completed.get(str(i), [])
        if ids:
            try:
                restored = [store.get_asset(asset_id) for asset_id in ids]
            except NotFound:
                restored = []
            if restored and all(
                (store.data_dir / asset["file_path"]).is_file()
                and (asset["recipe"] or {}).get("template_hash") == thash
                and (asset["recipe"].get("params") or {}).get("seed") in seeds
                and asset["recipe"].get("params") == {**run_values, "seed": asset["recipe"]["params"]["seed"]}
                and (not identity_check or asset["recipe"].get("draft_identity", {}).get("status") == "accepted")
                and asset["recipe"].get("input_asset_ids") == input_ids
                and (not anchor or all(asset["recipe"].get("character_key", {}).get(key) == value
                                       for key, value in anchor[2].items()))
                and asset["recipe"].get("draft_grip") == draft_grip
                and asset["recipe"].get("grip_template_hash") == grip_hash
                and asset["recipe"].get("grip_params") == grip_values
                for asset in restored
            ):
                assets.extend(restored)
                if identity_check:
                    identity_reports[str(i)] = restored[0]["recipe"]["draft_identity"]
                checkpoint_batch(i, restored)
                continue
        wf = comfy_driver.apply_params(workflow, spec, run_values)
        if run_values.get("loras"):
            # character adapters (charkit.resolve_adapters): part of the
            # recipe's params, so reuse/vary re-inject the same LoRAs
            comfy_driver.inject_loras(wf, run_values["loras"])
        if reference_group:
            comfy_driver.wire_reference_group(wf, spec, group_names)
        elif spec.get("requires_reference"):
            node, _, inp = spec["reference_node"].partition(".")
            wf[node]["inputs"][inp] = uploads[0][1]
            for target, filename in zip(spec.get("extra_image_nodes") or [], extra_names):
                node, _, inp = target.partition(".")
                wf[node]["inputs"][inp] = filename
        if spec.get("requires_mask"):
            node, _, inp = spec["mask_node"].partition(".")
            wf[node]["inputs"][inp] = next(n for _, n in uploads if n.endswith(f"_mask{Path(n).suffix}"))
        if depth_name:
            node, _, inp = spec["depth_image_node"].partition(".")
            wf[node]["inputs"][inp] = depth_name
        if driving_name:
            node, _, inp = spec["driving_video_node"].partition(".")
            wf[node]["inputs"][inp] = driving_name
        if audio_name:
            node, _, inp = spec["audio_node"].partition(".")
            wf[node]["inputs"][inp] = audio_name
            if vocals_name:
                wf["vocals_in"] = {"class_type": "LoadAudio", "inputs": {"audio": vocals_name}}
                for n in wf.values():
                    if n.get("class_type") == "AudioEncoderEncode" and n["inputs"].get("audio") == [node, 0]:
                        n["inputs"]["audio"] = ["vocals_in", 0]
        if spec.get("chunks"):
            comfy_driver.expand_chunks(wf, spec, int(run_values.get("chunks") or 1), seed)
        if spec.get("talk_chunks"):
            comfy_driver.expand_talk_chunks(wf, spec, int(run_values.get("chunks") or 1), seed)
        if end_name:
            node, _, inp = spec["end_image_node"].partition(".")
            if spec.get("end_image_guide"):
                _ltx_end_guide(wf, node, inp, end_name)
            else:
                wf[node]["inputs"][inp] = end_name
        if control_names:
            for key, fname in zip(("control_video_node", "control_mask_node"), control_names):
                node, _, inp = spec[key].partition(".")
                wf[node]["inputs"][inp] = fname
        if source_name:
            node, _, inp = spec["source_video_node"].partition(".")
            wf[node]["inputs"][inp] = source_name
        if upload_pending and object_info:
            # the whole prompt, the way ComfyUI's /prompt will check it: every
            # model file (UNet, text encoders, VAE - not only checkpoints),
            # every combo choice and number range, dynamic-combo children
            problems = convert_mod.validate_values(wf, object_info)
            if problems:
                raise EngineError("comfy_validation", "ComfyUI would reject this workflow: " + "; ".join(problems[:4]))
        before = len(assets)
        if identity_check:
            review = {"status": "below_threshold", "threshold": threshold, "model": identity_model, "attempts": []}
            identity_reports[str(i)] = review
        for candidate_seed in seeds:
            if candidate_seed != run_values["seed"]:
                if hasattr(progress, "check_cancel"):
                    progress.check_cancel()
                run_values = {**run_values, "seed": candidate_seed}
                wf = comfy_driver.apply_params(wf, spec, {"seed": candidate_seed})
            progress(0.1 + 0.8 * i / count, f"rendering {i + 1}/{count} on ComfyUI")
            t0 = time.monotonic()
            outputs = _run_comfy_workflow(backend, wf, uploads if upload_pending else [], progress,
                                          timeout_s=comfy_timeout_s(spec.get("kind")),
                                          output_node=spec.get("output_node"))
            upload_pending = False
            if not outputs:
                raise EngineError("no_outputs", "ComfyUI finished but saved no output; check the workflow's Save node")
            for out in outputs:
                data = _download_output(backend, out)
                recipe = {
                    "operation": operation, "backend": "comfyui", "template": template_name, "template_hash": thash,
                    "checkpoint": run_values.get("checkpoint"), "params": run_values, "input_asset_ids": input_ids,
                    "elapsed_s": round(time.monotonic() - t0, 2), "job_id": job.get("id"), "created_at": now_iso(),
                    **({"depth_asset_id": depth_asset_id} if depth_name else {}),
                    **({"object_asset_ids": object_asset_ids} if layers or grip else {}),
                    **({"draft_grip": draft_grip, "grip_params": grip_values, "grip_template_hash": grip_hash}
                       if grip else {}),
                    **(extra_recipe or {}),
                    **({"engine_service": {"id": profile["id"], "version": profile["version"]}} if profile else {}),
                }
                if template_name == "ltx23_i2v_hq":
                    recipe["video_refinement"] = {
                        "scale": 2, "steps": 3, "cfg": 1, "sigmas": [0.85, 0.725, 0.4219, 0],
                        "sampler": run_values["sampler"], "seed": run_values["seed"],
                    }
                if audio_name and audio_seconds and spec.get("kind") == "video":
                    # a lip-sync render is made in whole generations: keep exactly the line
                    data = _trim_video_bytes(data, float(audio_seconds))
                if postprocess:
                    data = postprocess(data)
                if layers:
                    data = _apply_draft_layers(data, layers)
                if grip:
                    progress(0.1 + 0.8 * (i + 0.65) / count, f"painting grip {i + 1}/{count} on ComfyUI")
                    data = _paint_grip(backend, progress, grip, data, grip_graph, grip_spec, recipe, object_info)
                if anchor:
                    progress(0.1 + 0.8 * (i + 0.85) / count, "comparing the key with the character sheet")
                    recipe["character_key"] = {**anchor[2], "comparison": character_keys.compare(
                        anchor[1], data, anchor[2]["checks"], vision_provider)}
                if identity_check:
                    progress(0.1 + 0.8 * (i + 0.85) / count, "scoring draft identity")
                    score, why = identity_check(data)
                    review["attempts"].append({"seed": candidate_seed, "score": score})
                    if score > review.get("score", -1):
                        review.update(score=score, why=_clip(why, 130))
                    if score < threshold:
                        continue
                    review["status"] = "accepted"
                    recipe["draft_identity"] = review
                assets.append(_import_comfy_output(store, project_id, data, spec.get("kind", "image"), recipe, run_values, name))
            if len(assets) > before:
                break
        if resumable:
            checkpoint_batch(i, assets[before:])
    free_after(backend, spec)
    progress(0.97, "imported outputs")
    return {"asset_ids": [a["id"] for a in assets], "elapsed_s": round(time.monotonic() - started, 2),
            **({"draft_identity": identity_reports} if identity_reports else {})}


def _trim_video_bytes(data: bytes, seconds: float) -> bytes:
    """The first `seconds` of an encoded video (re-encoded, so the cut is
    frame exact); the bytes unchanged when ffmpeg is missing or fails, or
    the video is already short enough."""
    exe = ffmpeg_path()
    if not exe or seconds <= 0:
        return data
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.mp4", Path(tmp) / "out.mp4"
        src.write_bytes(data)
        probe = procutil.run([exe, "-nostdin", "-hide_banner", "-i", str(src)], text=True, timeout=60)
        m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe.stderr or "")
        if m and int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) <= seconds + 0.05:
            return data
        res = procutil.run([exe, "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-t", f"{seconds:.3f}",
                            "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac",
                            "-b:a", "192k", "-movflags", "+faststart", str(dst)], timeout=600)
        if res.returncode != 0 or not dst.is_file() or not dst.stat().st_size:
            return data
        return dst.read_bytes()


def free_after(backend: Any, spec: dict[str, Any]) -> bool:
    """A model that only just fits (`free_after` in its template) leaves the
    server's memory in a state where the next run of it streams at minutes
    per step. On servers that are Prospero's alone (`comfy_dedicated`), the
    next job starts from a clean card. Best effort; True when asked."""
    if not spec.get("free_after") or not getattr(backend, "comfy_dedicated", lambda: False)():
        return False
    try:
        comfy = _comfy(backend)
        backend.run_async(comfy.free(unload_models=True, free_memory=True))
        return True
    except Exception:  # noqa: BLE001 - the render is done either way
        return False


def _ltx_end_guide(workflow: dict, image_node: str, image_input: str, filename: str) -> None:
    motion = "129:115"
    condition = "end_condition"
    workflow[image_node] = {"class_type": "LoadImage", "inputs": {image_input: filename}}
    workflow[condition] = {"class_type": "LTXVAddGuide", "inputs": {
        "positive": [motion, 0], "negative": [motion, 1], "latent": [motion, 2],
        "vae": workflow[motion]["inputs"]["vae"], "image": [image_node, 0], "frame_idx": -2, "strength": 1,
    }}
    for node in ("129:704", "129:106"):
        workflow[node]["inputs"].update(positive=[condition, 0], negative=[condition, 1])
    workflow["129:119"]["inputs"]["video_latent"] = [condition, 2]


def _driving_clip(store: Store, asset: dict[str, Any], start_s: float, seconds: float, fps: float,
                  width: int, height: int) -> bytes:
    """The part of a driving video a motion-transfer render reads: from
    `start_s`, `seconds` long, resampled to the render's fps and fitted to
    its frame (cropped to fill, so the dancer keeps the framing), no audio."""
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed to cut the driving video")
    src = store.data_dir / asset["file_path"]
    tmp = store.data_dir / "tmp" / f"{new_id('drv')}.mp4"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    vf = (f"fps={fps:g},scale={width}:{height}:force_original_aspect_ratio=increase,"
          f"crop={width}:{height},setsar=1")
    procutil.run([exe, "-nostdin", "-y", "-loglevel", "error", "-ss", f"{max(0.0, start_s):.3f}", "-i", str(src),
                  "-t", f"{seconds:.3f}", "-vf", vf, "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                  "-pix_fmt", "yuv420p", str(tmp)], timeout=180)
    try:
        if not tmp.is_file() or tmp.stat().st_size < 1000:
            raise EngineError("driving_cut_failed", f"could not cut {seconds:.1f} s of the driving video at {start_s:.1f} s "
                                                    "(is it long enough?)")
        return tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)


def _audio_clip(store: Store, asset: dict[str, Any], start_s: float, seconds: float) -> bytes:
    """`seconds` of a song (or a video's sound) from `start_s`, as a 16-bit
    stereo WAV - what a lip-sync render listens to. Past the end of the
    song it is padded with silence, so a short last line still renders."""
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed to cut the audio")
    src = store.data_dir / asset["file_path"]
    tmp = store.data_dir / "tmp" / f"{new_id('aud')}.wav"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    procutil.run([exe, "-nostdin", "-y", "-loglevel", "error", "-ss", f"{max(0.0, start_s):.3f}", "-i", str(src),
                  "-t", f"{seconds:.3f}", "-vn", "-af", f"apad=whole_dur={seconds:.3f}", "-ac", "2", "-ar", "44100",
                  "-c:a", "pcm_s16le", str(tmp)], timeout=120)
    try:
        if not tmp.is_file() or tmp.stat().st_size < 1000:
            raise EngineError("audio_cut_failed", f"could not cut {seconds:.1f} s of audio at {start_s:.1f} s")
        return tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)


def _import_comfy_output(store: Store, project_id: str, data: bytes, kind: str, recipe: dict[str, Any],
                         values: dict[str, Any], name: Optional[str] = None) -> dict[str, Any]:
    asset_id = new_id("a")
    if kind == "video":
        is_webp = data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        src = store.path_for_asset_file(asset_id, ".webp" if is_webp else ".mp4")
        src.write_bytes(data)
        dest = store.path_for_asset_file(asset_id, ".mp4")
        fps = float(values.get("fps") or 8)
        if is_webp:
            work = store.data_dir / "tmp" / asset_id
            try:
                video_mod.animated_webp_to_mp4(src, dest, fps, work)
            finally:
                shutil.rmtree(work, ignore_errors=True)
            src.unlink(missing_ok=True)
        duration = audio_mod.probe_duration_s(dest)
        thumb = _video_thumbnail(dest, store.path_for_thumb(asset_id))
        with_size = _probe_video_size(dest)
        return store.create_asset(
            project_id=project_id, kind="video", file_path=_rel(store, dest), mime="video/mp4",
            width=with_size[0], height=with_size[1], duration_s=duration, thumb_path=thumb,
            source="generated", recipe=recipe, asset_id=asset_id, name=_clip(name, 80) or f"{recipe['operation']} {asset_id[-6:]}",
        )
    if kind == "audio":
        # ComfyUI's real ACE-Step returns mp3; the fake backend returns a
        # real WAV (see devtools/fake_comfy.render_fake_song) - sniff the
        # RIFF/WAVE header rather than assuming, same spirit as the webp/mp4
        # sniff above.
        is_wav = data[:4] == b"RIFF" and data[8:12] == b"WAVE"
        dest = store.path_for_asset_file(asset_id, ".wav" if is_wav else ".mp3")
        dest.write_bytes(data)
        duration = audio_mod.probe_duration_s(dest)
        asset = store.create_asset(
            project_id=project_id, kind="audio", file_path=_rel(store, dest), mime="audio/wav" if is_wav else "audio/mpeg",
            duration_s=duration, source="generated", recipe=recipe, asset_id=asset_id,
            name=_clip(name or values.get("tags") or recipe["operation"], 80),
        )
        try:
            store.set_asset_media(asset_id, waveform=audio_mod.waveform_peaks(audio_mod.decode_to_mono(dest)))
        except audio_mod.DecodeError:
            pass
        return asset
    dest = store.path_for_asset_file(asset_id, ".png")
    dest.write_bytes(data)
    with Image.open(dest) as img:
        width, height = img.size
    make_thumbnail(dest, store.path_for_thumb(asset_id))
    return store.create_asset(
        project_id=project_id, kind="image", file_path=_rel(store, dest), mime="image/png", width=width, height=height,
        thumb_path=_rel(store, store.path_for_thumb(asset_id)), source="generated", recipe=recipe, asset_id=asset_id,
        name=_clip(name or values.get("positive_prompt") or recipe["operation"], 80),
    )


def _rel(store: Store, path: Path) -> str:
    return path.relative_to(store.data_dir).as_posix()


def _probe_video_size(path: Path) -> tuple[Optional[int], Optional[int]]:
    exe = ffmpeg_path()
    if not exe:
        return None, None
    out = procutil.run([exe, "-nostdin", "-hide_banner", "-i", str(path)], text=True, timeout=30)
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", out.stderr or "")
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def _video_thumbnail(path: Path, dest: Path) -> Optional[str]:
    exe = ffmpeg_path()
    if not exe:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".jpg")
    procutil.run([exe, "-nostdin", "-y", "-loglevel", "error", "-ss", "0.3", "-i", str(path), "-frames:v", "1", str(tmp)], timeout=60)
    if not tmp.is_file():
        procutil.run([exe, "-nostdin", "-y", "-loglevel", "error", "-i", str(path), "-frames:v", "1", str(tmp)], timeout=60)
    if not tmp.is_file():
        return None
    make_thumbnail(tmp, dest)
    tmp.unlink(missing_ok=True)
    return dest.relative_to(dest.parent.parent).as_posix()


def ensure_thumbnail(store: Store, asset: dict[str, Any]) -> Optional[str]:
    """The asset's thumbnail, made now when it has none (an asset some
    operation saved without one): picture or clip; None for other kinds or
    when it cannot be made."""
    if asset.get("thumb_path"):
        return asset["thumb_path"]
    if asset["kind"] not in ("image", "video"):
        return None
    src = store.data_dir / asset["file_path"]
    if not src.is_file():
        return None
    dest = store.path_for_thumb(asset["id"])
    try:
        if asset["kind"] == "image":
            dest.parent.mkdir(parents=True, exist_ok=True)
            make_thumbnail(src, dest)
            rel = dest.relative_to(store.data_dir).as_posix()
        else:
            rel = _video_thumbnail(src, dest)
            rel = dest.relative_to(store.data_dir).as_posix() if rel and dest.is_file() else None
    except Exception:  # noqa: BLE001 - an unreadable file has no preview
        return None
    if rel:
        store.set_asset_media(asset["id"], thumb_path=rel)
    return rel


def frame_at(store: Store, asset_id: str, at_s: float, project_id: Optional[str] = None) -> dict[str, Any]:
    """The frame of a clip at `at_s` seconds (0 = its first frame) as an
    image asset: the picture to edit before propagating the edit through
    the clip (studio_clip_edit, mode propagate)."""
    asset = store.get_asset(asset_id)
    if asset["kind"] != "video":
        raise EngineError("not_video", f"asset {asset_id} is {asset['kind']}; a frame comes out of a video")
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed to take a frame out of a video")
    try:
        at_s = float(at_s)
    except (TypeError, ValueError):
        raise EngineError("bad_parameter", "at_s must be a finite, non-negative time") from None
    duration = float(asset.get("duration_s") or 0)
    if not math.isfinite(at_s) or at_s < 0 or (duration and at_s >= duration):
        raise EngineError("bad_parameter", f"at_s must be between 0 and the clip's length ({duration:.2f} s)")
    src = store.data_dir / asset["file_path"]
    # Decode timestamps in ffmpeg's playback time base, including VFR. The
    # muxer's cutoff can log a later frame: compare PTS explicitly, never FPS
    # or the last log line. This also works with ffmpeg-only installations.
    probe = procutil.run([exe, "-nostdin", "-hide_banner", "-nostats", "-loglevel", "info",
                          "-t", str(at_s + 1), "-i", str(src), "-map", "0:v:0", "-vf", "showinfo",
                          "-an", "-sn", "-dn", "-f", "null", "-"], timeout=90, text=True)
    log = probe.stderr or ""
    base = re.search(r"config in time_base:\s*(\d+)/(\d+)", log)
    frames = re.findall(r"\bn:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:", log)
    if probe.returncode or not base or not frames:
        raise EngineError("no_frames", "no frame timestamps could be read from that video")
    time_base = Fraction(int(base[1]), int(base[2]))
    # The browser/API and recipe expose IEEE-754 seconds. Compare in that
    # same representation, so a returned PTS such as 1/3 round-trips exactly.
    presented = [(int(n), int(pts) * time_base) for n, pts in frames if float(int(pts) * time_base) <= at_s]
    if not presented:
        raise EngineError("no_frames", "no frame could be read at that time")
    index, frame_time = max(presented, key=lambda item: (item[1], item[0]))
    tmp_dir = store.data_dir / "tmp" / "frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"{new_id('fr')}.png"
    procutil.run([exe, "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-map", "0:v:0", "-vf",
                  f"select=eq(n\\,{index})", "-frames:v", "1", str(tmp)], timeout=90)
    if not tmp.is_file() or not tmp.stat().st_size:
        raise EngineError("no_frames", "no frame could be read at that time")
    try:
        return import_asset(store, project_id or asset["project_id"], tmp, "image",
                            original_name=f"{Path(asset.get('name') or 'clip').stem} frame {at_s:.2f}s.png",
                            recipe={"operation": "frame", "at_s": at_s, "frame_time_s": float(frame_time), "backend": "local",
                                    "input_asset_ids": [asset_id], "derived_from": asset_id}, source="derived")
    finally:
        tmp.unlink(missing_ok=True)


def extract_frames(store: Store, asset_id: str, count: int = 6, project_id: Optional[str] = None) -> list[dict[str, Any]]:
    """Stills out of a video or an animated GIF, evenly spaced, as image
    assets: a dance GIF becomes poses to hand a shot as references."""
    asset = store.get_asset(asset_id)
    if asset["kind"] != "video":
        raise EngineError("not_video", f"asset {asset_id} is {asset['kind']}; frames come out of a video or a GIF")
    if not 1 <= int(count) <= 24:
        raise EngineError("bad_parameter", "count must be between 1 and 24")
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed to take frames out of a video")
    src = store.data_dir / asset["file_path"]
    duration = float(asset.get("duration_s") or 0) or 1.0
    pid = project_id or asset["project_id"]
    tmp_dir = store.data_dir / "tmp" / "frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out = []
    n = int(count)
    for i in range(n):
        t = round(duration * (i + 0.5) / n, 3)
        tmp = tmp_dir / f"{new_id('fr')}.png"
        procutil.run([exe, "-nostdin", "-y", "-loglevel", "error", "-ss", str(t), "-i", str(src), "-frames:v", "1", str(tmp)],
                     timeout=60)
        if not tmp.is_file():
            continue
        try:
            out.append(import_asset(store, pid, tmp, "image",
                                    original_name=f"{Path(asset.get('name') or 'video').stem} frame {i + 1}.png",
                                    recipe={"operation": "extract_frame", "backend": "local", "input_asset_ids": [asset_id],
                                            "derived_from": asset_id, "time_s": t},
                                    source="derived"))
        finally:
            tmp.unlink(missing_ok=True)
    if not out:
        raise EngineError("no_frames", "no frame could be read from that video")
    return out


REFRAME_ASPECTS = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080), "4:5": (1080, 1350),
                   "2:3": (1080, 1620), "3:2": (1620, 1080), "21:9": (2520, 1080)}


def subject_focus(store: Store, asset: dict[str, Any]) -> tuple[float, float]:
    """Where the subject sits in a picture or clip, as (x, y) 0-1: the
    centre of the sharpest detail (subjects are in focus, backgrounds soft)
    over a few frames, pulled a little towards the middle. (0.5, 0.5) when
    nothing can be read."""
    exe = ffmpeg_path()
    if not exe:
        return 0.5, 0.5
    src = store.data_dir / asset["file_path"]
    w, h = 192, 108
    seeks = [0.0]
    if asset["kind"] == "video" and float(asset.get("duration_s") or 0) > 0.5:
        d = float(asset["duration_s"])
        seeks = [d * 0.2, d * 0.5, d * 0.8]
    acc = None
    for t in seeks:
        cmd = [exe, "-nostdin", "-loglevel", "error", *(["-ss", f"{t:.2f}"] if t else []), "-i", str(src), "-frames:v", "1",
               "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"]
        proc = procutil.run(cmd, timeout=60, text=False)
        data = proc.stdout if isinstance(proc.stdout, (bytes, bytearray)) else b""
        if len(data) < w * h:
            continue
        img = np.frombuffer(bytes(data[: w * h]), dtype=np.uint8).reshape(h, w).astype(np.float32)
        gx = np.abs(np.diff(img, axis=1))[:-1, :]
        gy = np.abs(np.diff(img, axis=0))[:, :-1]
        g = gx + gy
        acc = g if acc is None else acc + g
    if acc is None or float(acc.sum()) <= 0:
        return 0.5, 0.5
    acc = acc ** 2  # the sharpest edges dominate
    cols, rows = acc.sum(axis=0), acc.sum(axis=1)
    cx = float((cols * np.arange(len(cols))).sum() / cols.sum()) / len(cols)
    cy = float((rows * np.arange(len(rows))).sum() / rows.sum()) / len(rows)
    return round(0.5 + (cx - 0.5) * 0.85, 3), round(0.5 + (cy - 0.5) * 0.85, 3)


def reframe_job(store: Store, job: dict[str, Any], progress) -> dict[str, Any]:
    """A picture or clip in another shape without generating it again:
    `framing` "fill" crops around the subject (found on its own, or at
    focus_x/focus_y 0-1), "blur" fits it whole over a blurred fill of
    itself, "fit" puts black bars around it."""
    p = job["params"]
    asset = store.get_asset(p["asset_id"])
    if asset["kind"] not in ("image", "video"):
        raise EngineError("not_visual", f"asset {asset['id']} is {asset['kind']}; only pictures and clips can be reframed")
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed to reframe")
    aspect = p.get("aspect") or "9:16"
    if aspect not in REFRAME_ASPECTS:
        raise EngineError("bad_aspect", f"aspect must be one of {', '.join(REFRAME_ASPECTS)}")
    framing = p.get("framing") or "fill"
    W, H = REFRAME_ASPECTS[aspect]
    if asset["kind"] == "image" or p.get("quality") == "preview":
        scale = 720 / min(W, H) if p.get("quality") == "preview" else 1.0
        W, H = int(W * scale) // 2 * 2, int(H * scale) // 2 * 2
    sw, sh = int(asset.get("width") or 0), int(asset.get("height") or 0)
    focus_x, focus_y = p.get("focus_x"), p.get("focus_y")
    found = None
    if framing == "fill" and (focus_x is None or focus_y is None):
        found = subject_focus(store, asset)
        focus_x = found[0] if focus_x is None else focus_x
        focus_y = found[1] if focus_y is None else focus_y
    fx, fy = 0.5, 0.5
    if framing == "fill" and sw and sh:
        # the crop window centred on the subject, kept inside the picture
        k = max(W / sw, H / sh)
        iw, ih = sw * k, sh * k
        fx = 0.5 if iw - W < 1 else min(1.0, max(0.0, (float(focus_x) * iw - W / 2) / (iw - W)))
        fy = 0.5 if ih - H < 1 else min(1.0, max(0.0, (float(focus_y) * ih - H / 2) / (ih - H)))
    vf = video_mod.framing_vf(W, H, framing, fx, fy)
    src = store.data_dir / asset["file_path"]
    out_id = new_id("a")
    ext = ".mp4" if asset["kind"] == "video" else ".png"
    out = store.path_for_asset_file(out_id, ext)
    progress(0.1, f"reframing to {aspect}")
    if asset["kind"] == "video":
        cmd = [exe, "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-vf", f"{vf},format=yuv420p",
               "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-c:a", "copy", "-movflags", "+faststart", str(out)]
    else:
        cmd = [exe, "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-vf", vf, "-frames:v", "1", str(out)]
    proc = procutil.run(cmd, timeout=3600)
    if proc.returncode != 0 or not out.is_file():
        out.unlink(missing_ok=True)
        raise EngineError("reframe_failed", (proc.stderr or "ffmpeg failed")[-400:] if isinstance(proc.stderr, str) else "ffmpeg failed")
    thumb = _video_thumbnail(out, store.path_for_thumb(out_id)) if asset["kind"] == "video" else None
    recipe = {"operation": "reframe", "aspect": aspect, "framing": framing, "focus": [fx, fy],
              **({"subject": list(found)} if found else {}), "input_asset_ids": [asset["id"]], "derived_from": asset["id"],
              "backend": "local", "created_at": now_iso()}
    new = store.create_asset(project_id=p.get("project_id") or asset["project_id"], kind=asset["kind"],
                             file_path=_rel(store, out), mime="video/mp4" if ext == ".mp4" else "image/png", width=W, height=H,
                             duration_s=asset.get("duration_s"), thumb_path=thumb, source="derived", recipe=recipe,
                             asset_id=out_id, name=_clip(f"{asset.get('name') or asset['id']} {aspect}", 100),
                             tags=["reframe", aspect])
    return {"asset_id": new["id"], "asset_ids": [new["id"]], "aspect": aspect, "framing": framing}


RETAKE_FPS = 16
RETAKE_CONTEXT = 8      # real frames kept on each side of the stretch, so it joins without a jump
RETAKE_MAX_FRAMES = 81


def retake_installed(object_info: dict[str, Any]) -> dict[str, bool]:
    return {"draft": _has_model_file(object_info, "UNETLoader", "unet_name", "wan2.1_vace_1.3B"),
            "final": _has_model_file(object_info, "UNETLoader", "unet_name", "wan2.2_fun_vace_high_noise")
            and _has_model_file(object_info, "UNETLoader", "unet_name", "wan2.2_fun_vace_low_noise")}


def _video_fps(exe: str, path: Path) -> float:
    probe = procutil.run([exe, "-nostdin", "-hide_banner", "-i", str(path)], text=True, timeout=60)
    m = re.search(r"(\d+(?:\.\d+)?) fps", probe.stderr or "")
    return float(m.group(1)) if m else 24.0


def retake_plan(duration_s: float, start_s: float, end_s: float, fps: int = RETAKE_FPS) -> dict[str, int]:
    """The frames a retake renders: the stretch [a, b) plus up to
    RETAKE_CONTEXT real frames on each side, grown to Wan's 4n+1 length.
    SpaceError-like EngineError when the stretch is too short or long."""
    total = max(1, int(round(duration_s * fps)))
    a = max(0, int(round(start_s * fps)))
    b = min(total, int(round(end_s * fps)))
    if b - a < 4:
        raise EngineError("retake_too_short", "pick at least a quarter of a second to redo")
    if b - a > RETAKE_MAX_FRAMES - 2 * RETAKE_CONTEXT:
        raise EngineError("retake_too_long", f"a retake redoes at most {(RETAKE_MAX_FRAMES - 2 * RETAKE_CONTEXT) / fps:.1f} s "
                                             "at a time: split it in two")
    s0 = max(0, a - RETAKE_CONTEXT)
    s1 = min(total, b + RETAKE_CONTEXT)
    length = s1 - s0
    length = min(RETAKE_MAX_FRAMES, length + (-(length - 1)) % 4)
    return {"a": a, "b": b, "start": s0, "length": length, "total": total}


def retake_job(store: Store, backend: Backend, job: dict[str, Any], progress) -> dict[str, Any]:
    """Redo a stretch of a clip (Wan VACE): the frames around it stay, the
    stretch is painted again from `prompt`, and the new stretch is spliced
    back into the clip at its own fps (the rest of the clip is untouched).
    quality "draft" uses Wan 2.1 VACE 1.3B, "final" Wan 2.2 Fun VACE 14B."""
    p = job["params"]
    clip = store.get_asset(p["asset_id"])
    if clip["kind"] != "video":
        raise EngineError("not_video", "a retake redoes part of a clip")
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed for a retake")
    src = store.data_dir / clip["file_path"]
    duration = float(clip.get("duration_s") or 0) or _probe_duration(exe, src)
    plan = retake_plan(duration, float(p["start_s"]), float(p["end_s"]))
    sw, sh = int(clip.get("width") or 832), int(clip.get("height") or 480)
    W, H = (832, 480) if sw > sh * 1.1 else ((480, 832) if sh > sw * 1.1 else (640, 640))
    F = RETAKE_FPS
    progress(0.03, "reading the clip")
    frames = _read_frames(exe, src, W, H, F)
    if len(frames) < plan["b"]:
        plan["b"] = min(plan["b"], len(frames))
        if plan["b"] - plan["a"] < 4:
            raise EngineError("retake_too_short", "that stretch is past the end of the clip")
    s0, L, a, b = plan["start"], plan["length"], plan["a"], plan["b"]
    control = np.full((L, H, W, 3), 127, dtype=np.uint8)
    mask = np.zeros((L, H, W, 3), dtype=np.uint8)
    for i in range(L):
        f = s0 + i
        if a <= f < b or f >= len(frames):
            mask[i] = 255  # painted again (frames past the end are thrown away)
        else:
            control[i] = frames[f]

    control_bytes = _encode_frames(store, exe, control, F, "retake_failed")
    mask_bytes = _encode_frames(store, exe, mask, F, "retake_failed")
    fps_src = _video_fps(exe, src)
    t0, t1 = a / F, b / F
    has_audio = _has_audio(exe, src)

    def splice(generated: bytes) -> bytes:
        return _splice_stretch(store, exe, src, generated, a - s0, b - s0, t0, t1, duration, sw, sh, fps_src, has_audio,
                               "retake_failed")

    quality = "final" if p.get("quality") == "final" else "draft"
    template = "wan22_vace_retake" if quality == "final" else "wan21_vace_retake"
    workflow, spec = comfy_driver.load_template(template)
    values = {**(spec.get("defaults") or {}), "positive_prompt": str(p.get("prompt") or "the scene continues naturally"),
              "width": W, "height": H, "length": L, "fps": F}
    if p.get("negative"):
        values["negative_prompt"] = p["negative"]
    if p.get("seed") is not None:
        values["seed"] = int(p["seed"])
    return run_template(store, backend, job, progress, template_name=template, values=values, operation="retake",
                        control_video=(control_bytes, mask_bytes), postprocess=splice,
                        extra_recipe={"retake_of": clip["id"], "start_s": round(t0, 3), "end_s": round(t1, 3),
                                      "prompt": p.get("prompt"), "quality": quality, "derived_from": clip["id"],
                                      "input_asset_ids": [clip["id"]]},
                        name=f"{clip.get('name') or clip['id']} retake {t0:.1f}-{t1:.1f}s")


def clip_edit_installed(object_info: dict[str, Any]) -> dict[str, bool]:
    """Which Bernini-R renderers ComfyUI has: draft (1.3B) and final
    (Wan 2.2 A14B experts with the lightx2v T2V cfg-distill LoRA)."""
    return {"draft": _has_model_file(object_info, "UNETLoader", "unet_name", "wan2.1_bernini_1.3B"),
            "final": _has_model_file(object_info, "UNETLoader", "unet_name", "wan2.2_bernini_r_high_noise")
            and _has_model_file(object_info, "UNETLoader", "unet_name", "wan2.2_bernini_r_low_noise")
            and _has_model_file(object_info, "LoraLoaderModelOnly", "lora_name", "lightx2v_T2V_14B_cfg_step_distill")}


EDIT_FPS = 16


def edit_size(width: int, height: int) -> tuple[int, int]:
    """Bernini-R's 480p canvas in the clip's orientation."""
    if width > height * 1.1:
        return 848, 480
    if height > width * 1.1:
        return 480, 848
    return 640, 640


def clip_edit_job(store: Store, backend: Backend, job: dict[str, Any], progress) -> dict[str, Any]:
    """Edit a clip from an instruction (Bernini-R, see clip_edit.py): up to
    5 s of it from `start_s` is cut at 16 fps on the model's 480p canvas,
    rendered again following `prompt` (already the renderer's text:
    references named image0, image1...), and spliced back into the clip at
    its own size, fps and sound. `first_frame_asset_id` (propagation) and
    `reference_asset_ids` become the references, in that order."""
    from . import clip_edit as ce
    p = job["params"]
    clip = store.get_asset(p["asset_id"])
    if clip["kind"] != "video":
        raise EngineError("not_video", "only a clip can be edited this way")
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed to edit a clip")
    src = store.data_dir / clip["file_path"]
    duration = float(clip.get("duration_s") or 0) or _probe_duration(exe, src)
    try:
        win = ce.window(duration, float(p.get("start_s") or 0), EDIT_FPS)
        task = p.get("task") or "v2v"
        text = ce.positive_text(task, str(p.get("prompt") or ""))
    except ce.ClipEditError as exc:
        raise EngineError(exc.code, exc.message) from None
    sw, sh = int(clip.get("width") or 848), int(clip.get("height") or 480)
    W, H = edit_size(sw, sh)
    progress(0.03, "reading the clip")
    frames = _read_frames(exe, src, W, H, EDIT_FPS)
    a = win["start"]
    L = min(win["length"], len(frames) - a)
    L -= (L - 1) % 4
    if L < 9:
        raise EngineError("clip_too_short", "too little of the clip is left from start_s")
    source = _encode_frames(store, exe, frames[a:a + L], EDIT_FPS, "edit_failed")
    refs = ([p["first_frame_asset_id"]] if p.get("first_frame_asset_id") else []) + list(p.get("reference_asset_ids") or [])
    t0, t1 = a / EDIT_FPS, min(duration, (a + L) / EDIT_FPS)
    fps_src, has_audio = _video_fps(exe, src), _has_audio(exe, src)

    def splice(generated: bytes) -> bytes:
        return _splice_stretch(store, exe, src, generated, 0, L, t0, t1, duration, sw, sh, fps_src, has_audio,
                               "edit_failed")

    quality = "final" if p.get("quality") == "final" else "draft"
    template = "wan22_bernini_edit" if quality == "final" else "wan21_bernini_edit"
    _, spec = comfy_driver.load_template(template)
    values = {**(spec.get("defaults") or {}), "positive_prompt": text, "width": W, "height": H, "length": L,
              "fps": EDIT_FPS}
    if p.get("negative"):
        values["negative_prompt"] = p["negative"]
    if p.get("seed") is not None:
        values["seed"] = int(p["seed"])
    whole = t0 < 0.02 and t1 > duration - 0.02
    return run_template(store, backend, job, progress, template_name=template, values=values, operation="clip_edit",
                        source_video=source, reference_asset_ids=refs, postprocess=splice,
                        extra_recipe={"edit_of": clip["id"], "task": task, "instruction": p.get("instruction"),
                                      "prompt": p.get("prompt"), "enhanced": bool(p.get("enhanced")),
                                      "start_s": round(t0, 3), "end_s": round(t1, 3), "quality": quality,
                                      "derived_from": clip["id"], "input_asset_ids": [clip["id"], *refs]},
                        name=f"{clip.get('name') or clip['id']} edited" + ("" if whole else f" {t0:.1f}-{t1:.1f}s"))


def _read_frames(exe: str, src: Path, W: int, H: int, F: int) -> np.ndarray:
    """A clip as RGB frames at F fps, covering W x H (cropped to fill)."""
    raw = procutil.run([exe, "-nostdin", "-loglevel", "error", "-i", str(src), "-vf",
                        f"fps={F},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], timeout=600)
    data = raw.stdout if isinstance(raw.stdout, (bytes, bytearray)) else b""
    return np.frombuffer(bytes(data[: len(data) // (W * H * 3) * W * H * 3]), dtype=np.uint8).reshape(-1, H, W, 3)


def _encode_frames(store: Store, exe: str, arr: np.ndarray, F: int, code: str) -> bytes:
    """RGB frames as a near-lossless mp4 (the input of a video model)."""
    L, H, W = arr.shape[:3]
    tmp = store.data_dir / "tmp" / f"{new_id('vid')}.mp4"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    try:
        res = procutil.run([exe, "-nostdin", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                            "-s", f"{W}x{H}", "-r", str(F), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                            "-crf", "12", "-pix_fmt", "yuv420p", str(tmp)], input=np.ascontiguousarray(arr).tobytes(),
                           timeout=600)
        if res.returncode != 0 or not tmp.is_file():
            raise EngineError(code, "could not prepare the video for the model")
        return tmp.read_bytes()
    finally:
        tmp.unlink(missing_ok=True)


def _splice_audio_args(src: Path, duration: float) -> list[str]:
    """Keep compatible soundtracks intact and trim excess sound, never pictures."""
    probe = ffprobe_path()
    streams = []
    origin = 0.0
    if probe:
        try:
            result = procutil.run([probe, "-v", "error", "-show_entries",
                                   "stream=codec_type,codec_name,start_time,duration:format=start_time",
                                   "-of", "json", str(src)], text=True, timeout=30)
            info = json.loads(result.stdout) if result.returncode == 0 else {}
            streams = info.get("streams", [])
            origin = float(info.get("format", {}).get("start_time", 0))
        except (OSError, ValueError, procutil.subprocess.SubprocessError):
            streams = []

    # The container can outlast the pictures. Use the actual video stream
    # duration where known, including for a short clip followed by long music.
    video = next((s for s in streams if s.get("codec_type") == "video"), {})
    end = float(video.get("duration") or duration)
    tracks = [s for s in streams if s.get("codec_type") == "audio"]
    args = ["-map", "0:a"]
    if not tracks:  # FFmpeg-only installations, or a failed probe
        return args + ["-c:a", "aac", "-b:a", "192k", "-filter:a", f"atrim=end={end:.9f}"]
    for i, track in enumerate(tracks):
        start = float(track.get("start_time", origin)) - origin
        length = float(track.get("duration") or 0)
        if track.get("codec_name") == "aac" and length > 0 and start + length <= end + 1e-6:
            args += [f"-c:a:{i}", "copy"]
        else:
            args += [f"-c:a:{i}", "aac", f"-b:a:{i}", "192k", f"-filter:a:{i}", f"atrim=end={end:.9f}"]
    return args


def _splice_stretch(store: Store, exe: str, src: Path, generated: bytes, ga: int, gb: int, t0: float, t1: float,
                    duration: float, sw: int, sh: int, fps_src: float, has_audio: bool, code: str) -> bytes:
    """The clip with [t0, t1) replaced by frames ga..gb of a render: before
    and after from the original, the middle from the render, all at the
    clip's own size and fps, with the clip's own sound."""
    work = store.data_dir / "tmp" / new_id("spl")
    work.mkdir(parents=True, exist_ok=True)
    try:
        gen = work / "gen.mp4"
        gen.write_bytes(generated)
        out = work / "out.mp4"
        norm = f"scale={sw // 2 * 2}:{sh // 2 * 2},setsar=1,fps={fps_src:g},format=yuv420p"
        parts, labels = [], []
        if t0 > 0.02:
            parts.append(f"[0:v]trim=start=0:end={t0:.4f},setpts=PTS-STARTPTS,{norm}[p1]")
            labels.append("[p1]")
        parts.append(f"[1:v]trim=start_frame={ga}:end_frame={gb},setpts=PTS-STARTPTS,{norm}[p2]")
        labels.append("[p2]")
        if t1 < duration - 0.02:
            parts.append(f"[0:v]trim=start={t1:.4f},setpts=PTS-STARTPTS,{norm}[p3]")
            labels.append("[p3]")
        graph = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(labels)}:v=1:a=0[v]"
        cmd = [exe, "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-i", str(gen), "-filter_complex", graph,
               "-map", "[v]"]
        if has_audio:
            cmd += _splice_audio_args(src, duration)
        cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "17", "-movflags", "+faststart", str(out)]
        res = procutil.run(cmd, text=True, timeout=900)
        if res.returncode != 0 or not out.is_file():
            raise EngineError(code, f"could not splice the new frames into the clip: {(res.stderr or '')[-300:]}")
        return out.read_bytes()
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _probe_duration(exe: str, path: Path) -> float:
    probe = procutil.run([exe, "-nostdin", "-hide_banner", "-i", str(path)], text=True, timeout=60)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", probe.stderr or "")
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0


def last_frame(store: Store, asset_id: str, project_id: Optional[str] = None) -> dict[str, Any]:
    """The last frame of a clip as an image asset: the start of the next
    shot when shots are chained (a space's clip "last frame" output)."""
    asset = store.get_asset(asset_id)
    if asset["kind"] != "video":
        raise EngineError("not_video", f"asset {asset_id} is {asset['kind']}; a last frame comes out of a video")
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed to take a frame out of a video")
    src = store.data_dir / asset["file_path"]
    tmp_dir = store.data_dir / "tmp" / "frames"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp = tmp_dir / f"{new_id('fr')}.png"
    for seek in (["-sseof", "-0.25"], ["-sseof", "-1"], []):
        procutil.run([exe, "-nostdin", "-y", "-loglevel", "error", *seek, "-i", str(src), "-update", "1", "-q:v", "1",
                      str(tmp)], timeout=90)
        if tmp.is_file() and tmp.stat().st_size:
            break
    if not tmp.is_file():
        raise EngineError("no_frames", "no frame could be read from that video")
    try:
        return import_asset(store, project_id or asset["project_id"], tmp, "image",
                            original_name=f"{Path(asset.get('name') or 'clip').stem} last frame.png",
                            recipe={"operation": "last_frame", "backend": "local", "input_asset_ids": [asset_id],
                                    "derived_from": asset_id}, source="derived")
    finally:
        tmp.unlink(missing_ok=True)


def _has_audio(exe: str, path: Path) -> bool:
    out = procutil.run([exe, "-nostdin", "-hide_banner", "-i", str(path)], text=True, timeout=30)
    return "Audio:" in (out.stderr or "")


def combine_clips(store: Store, project_id: str, clip_ids: list[str], audio_asset_id: Optional[str] = None,
                  audio_start_s: float = 0.0, fps: int = 24) -> dict[str, Any]:
    """Join clips one after the other into one video (the first clip sets the
    size; the others are fitted into it), with a song laid under them from
    `audio_start_s`, or the clips' own sound when every clip has some."""
    if not clip_ids:
        raise EngineError("no_clips", "wire at least one clip in")
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed to join clips")
    clips = [store.get_asset(c) for c in clip_ids[:60]]
    for c in clips:
        if c["kind"] != "video":
            raise EngineError("not_video", f"asset {c['id']} is {c['kind']}; only clips can be joined")
    paths = [store.data_dir / c["file_path"] for c in clips]
    w = int(clips[0].get("width") or 1280) // 2 * 2
    h = int(clips[0].get("height") or 720) // 2 * 2
    own_audio = not audio_asset_id and all(_has_audio(exe, p) for p in paths)
    cmd = [exe, "-nostdin", "-y", "-loglevel", "error"]
    for p in paths:
        cmd += ["-i", str(p)]
    parts, labels = [], []
    for i in range(len(paths)):
        parts.append(f"[{i}:v]scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                     f"setsar=1,fps={fps},format=yuv420p[v{i}]")
        labels.append(f"[v{i}]" + (f"[{i}:a]" if own_audio else ""))
    graph = ";".join(parts) + ";" + "".join(labels) + f"concat=n={len(paths)}:v=1:a={1 if own_audio else 0}[v]" + ("[a]" if own_audio else "")
    cmd += ["-filter_complex", graph, "-map", "[v]"]
    if own_audio:
        cmd += ["-map", "[a]", "-c:a", "aac", "-b:a", "192k"]
    elif audio_asset_id:
        song = store.get_asset(audio_asset_id)
        if song["kind"] != "audio":
            raise EngineError("not_audio", f"asset {audio_asset_id} is {song['kind']}")
        cmd[cmd.index("-filter_complex"):cmd.index("-filter_complex")] = [
            "-ss", f"{max(0.0, float(audio_start_s)):.3f}", "-i", str(store.data_dir / song["file_path"])]
        cmd += ["-map", f"{len(paths)}:a", "-c:a", "aac", "-b:a", "192k", "-shortest"]
    tmp_dir = store.data_dir / "tmp" / "combine"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out = tmp_dir / f"{new_id('cmb')}.mp4"
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "19", "-movflags", "+faststart", str(out)]
    res = procutil.run(cmd, text=True, timeout=1800)
    if res.returncode != 0 or not out.is_file():
        raise EngineError("combine_failed", (res.stderr or "ffmpeg failed")[-400:])
    try:
        return import_asset(store, project_id, out, "video", original_name=f"joined {len(paths)} clips.mp4",
                            recipe={"operation": "combine", "backend": "local", "input_asset_ids": clip_ids
                                    + ([audio_asset_id] if audio_asset_id else []), "audio_start_s": audio_start_s},
                            source="derived")
    finally:
        out.unlink(missing_ok=True)


BLEND_MODES = ("normal", "screen", "multiply", "overlay", "add", "lighten", "darken", "softlight", "difference")


def composite_media(store: Store, project_id: str, background_id: str, layers: list[dict[str, Any]]) -> dict[str, Any]:
    """Layers over a background, like a compositor: each layer (a picture,
    a cutout with transparency or a clip) is scaled to `scale` of the
    background's width, centred at x/y (0-1), with `opacity` and a blend
    mode; `key` "black" or "white" drops that colour (light effects shot on
    black, line art on white). The result is a clip when any input is one
    (as long as the longest, pictures held), else a picture."""
    exe = ffmpeg_path()
    if not exe:
        raise EngineError("no_ffmpeg", "ffmpeg is needed to composite")
    if not layers:
        raise EngineError("no_layers", "wire at least one layer over the background")
    bg = store.get_asset(background_id)
    items = [(store.get_asset(str(l["asset_id"])), l) for l in layers[:8]]
    for a in [bg] + [a for a, _ in items]:
        if a["kind"] not in ("image", "video"):
            raise EngineError("not_visual", f"asset {a['id']} is {a['kind']}; only pictures and clips can be layered")
    W = int(bg.get("width") or 1280) // 2 * 2
    H = int(bg.get("height") or 720) // 2 * 2
    videos = [a for a in [bg] + [a for a, _ in items] if a["kind"] == "video"]
    duration = max([float(a.get("duration_s") or 0) for a in videos] or [0]) or 5.0
    as_video = bool(videos)
    cmd = [exe, "-nostdin", "-y", "-loglevel", "error"]
    for a in [bg] + [a for a, _ in items]:
        if a["kind"] == "image" and as_video:
            cmd += ["-loop", "1", "-t", f"{duration:.3f}"]
        cmd += ["-i", str(store.data_dir / a["file_path"])]
    parts = [f"[0:v]scale={W}:{H},setsar=1,format=rgba[b0]"]
    cur = "b0"
    for i, (a, l) in enumerate(items, start=1):
        mode = str(l.get("blend") or "normal")
        if mode not in BLEND_MODES:
            raise EngineError("bad_blend", f"blend must be one of {', '.join(BLEND_MODES)}")
        opacity = min(1.0, max(0.0, float(l.get("opacity", 1.0))))
        scale = min(4.0, max(0.02, float(l.get("scale", 1.0))))
        cx = min(1.5, max(-0.5, float(l.get("x", 0.5)))) * W
        cy = min(1.5, max(-0.5, float(l.get("y", 0.5)))) * H
        lw = max(2, int(W * scale) // 2 * 2)
        chain = f"[{i}:v]scale={lw}:-2,setsar=1,format=rgba"
        key = l.get("key")
        if key in ("black", "white"):
            chain += f",colorkey={'0x000000' if key == 'black' else '0xFFFFFF'}:0.25:0.12"
        if mode == "normal":
            if opacity < 1.0:
                chain += f",colorchannelmixer=aa={opacity:.3f}"
            parts.append(f"{chain}[l{i}]")
            parts.append(f"[{cur}][l{i}]overlay=x={cx:.1f}-w/2:y={cy:.1f}-h/2:eof_action=pass:format=auto[b{i}]")
        else:
            # blend needs two frames of one size: the layer on a neutral canvas
            # (black for lightening modes, white for darkening ones)
            neutral = "white" if mode in ("multiply", "darken") else ("gray" if mode in ("overlay", "softlight") else "black")
            parts.append(f"{chain}[l{i}]")
            parts.append(f"color=c={neutral}:s={W}x{H}:d={duration:.3f},format=rgba[c{i}]")
            parts.append(f"[c{i}][l{i}]overlay=x={cx:.1f}-w/2:y={cy:.1f}-h/2:eof_action=pass:format=auto[p{i}]")
            parts.append(f"[{cur}][p{i}]blend=all_mode={mode}:all_opacity={opacity:.3f}:shortest=0[b{i}]")
        cur = f"b{i}"
    tmp_dir = store.data_dir / "tmp" / "composite"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out = tmp_dir / f"{new_id('cmp')}{'.mp4' if as_video else '.png'}"
    if as_video:
        parts.append(f"[{cur}]format=yuv420p[v]")
        cmd += ["-filter_complex", ";".join(parts), "-map", "[v]", "-t", f"{duration:.3f}"]
        if bg["kind"] == "video" and _has_audio(exe, store.data_dir / bg["file_path"]):
            cmd += ["-map", "0:a", "-c:a", "aac", "-b:a", "192k"]
        cmd += ["-r", "24", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-movflags", "+faststart", str(out)]
    else:
        cmd += ["-filter_complex", ";".join(parts), "-map", f"[{cur}]", "-frames:v", "1", str(out)]
    res = procutil.run(cmd, text=True, timeout=1800)
    if res.returncode != 0 or not out.is_file():
        out.unlink(missing_ok=True)
        raise EngineError("composite_failed", (res.stderr or "ffmpeg failed")[-500:])
    try:
        return import_asset(store, project_id, out, "video" if as_video else "image",
                            original_name=f"composite of {len(items) + 1}{'.mp4' if as_video else '.png'}",
                            recipe={"operation": "composite", "backend": "local",
                                    "input_asset_ids": [background_id] + [a["id"] for a, _ in items],
                                    "layers": [{k: l.get(k) for k in ("blend", "opacity", "scale", "x", "y", "key") if k in l}
                                               for _, l in items]},
                            source="derived")
    finally:
        out.unlink(missing_ok=True)


_SAMPLING_KEYS = ("steps", "cfg", "sampler", "scheduler")


def _generation_values(params: dict[str, Any], template_defaults: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Explicit params win; then the template's own `defaults` (a Flux,
    Kontext or Wan template declares the sampler settings it was converted
    with - schnell at 4 steps/cfg 1, not the SDXL 30/6.5 the generic
    fallbacks below are tuned for); then a style preset's defaults (only
    for templates without their own, since a preset is tuned for SDXL);
    then the generic SDXL fallbacks."""
    t = dict(template_defaults or {})
    d = {} if t else (params.get("style_defaults") or {})
    values = {
        # only an explicit checkpoint is a requirement; a style preset's is
        # a preference (see comfy_driver.validate_against_object_info)
        "checkpoint": params.get("checkpoint"),
        "checkpoint_preferred": None if params.get("checkpoint") else d.get("checkpoint"),
        "positive_prompt": params["positive_prompt"],
        "negative_prompt": params.get("negative_prompt") or t.get("negative_prompt") or "",
        "width": _first(params.get("width"), (params.get("style_defaults") or {}).get("width"), t.get("width"), 1024),
        "height": _first(params.get("height"), (params.get("style_defaults") or {}).get("height"), t.get("height"), 1024),
        "batch_size": 1,
        "seed": params.get("seed"),
        "steps": _first(params.get("steps"), t.get("steps"), d.get("steps"), 30),
        "cfg": _first(params.get("cfg"), t.get("cfg"), d.get("cfg"), 6.5),
        "sampler": _first(params.get("sampler"), t.get("sampler"), d.get("sampler"), "dpmpp_2m"),
        "scheduler": _first(params.get("scheduler"), t.get("scheduler"), d.get("scheduler"), "karras"),
        # a template that declares its own denoise wins over the img2img
        # fallback: Qwen-Image 2.1 edit reads its references through the
        # text encoder and samples a fresh latent, so 0.6 there turns the
        # empty canvas into noise texture
        "denoise": _first(params.get("strength"), params.get("denoise"), t.get("denoise"),
                          1.0 if not params.get("reference_asset_id") else 0.6),
    }
    for key, value in t.items():  # template-only knobs (guidance, shift, length, fps, ...)
        values.setdefault(key, value)
    return values


def _size_from_reference(mode: str, ref_w: int, ref_h: int) -> tuple[int, int]:
    """Output size when the caller gave none, following the reference's
    aspect: Kontext keeps it at ~1 MP (multiples of 16); Wan 2.2 TI2V 5B
    uses its native 1280x704 / 704x1280 (960x960 for near-square)."""
    ratio = (ref_w or 1) / float(ref_h or 1)
    if mode == "wan480":  # Wan 2.2 14B / Animate 2 with the 480p distillations
        if ratio > 1.2:
            return 832, 480
        if ratio < 1 / 1.2:
            return 480, 832
        return 640, 640
    if mode == "wan":
        if ratio > 1.2:
            return 1280, 704
        if ratio < 1 / 1.2:
            return 704, 1280
        return 960, 960
    area = 1024 * 1024
    width = int(round(math.sqrt(area * ratio) / 16) * 16)
    height = int(round(math.sqrt(area / ratio) / 16) * 16)
    return max(256, min(2048, width)), max(256, min(2048, height))


# Friendly per-project/per-call image engine choice (spec item 3). "auto"
# is the default everywhere a caller does not name one explicitly.
IMAGE_ENGINES = ("auto", "qwen21", "qwen21_turbo", "klein", "moss", "moss_turbo", "flux", "sdxl")
ENGINE_TEMPLATES = {
    "qwen21": {"txt2img": "qwen21_txt2img", "edit": "qwen21_edit"},
    "qwen21_turbo": {"txt2img": "qwen21_turbo_txt2img", "edit": "qwen21_turbo_edit"},
    # MOSS-Image draws from text only: a call that brings references goes to
    # the Qwen-Image 2.1 edit (see EDIT_ENGINE)
    "moss": {"txt2img": "moss_txt2img", "edit": "qwen21_turbo_edit"},
    "moss_turbo": {"txt2img": "moss_turbo_txt2img", "edit": "qwen21_turbo_edit"},
    "klein": {"txt2img": "klein_txt2img", "edit": "klein_edit"},
    "flux": {"txt2img": "flux_schnell_txt2img", "edit": "flux_kontext_edit"},
    "sdxl": {"txt2img": "sdxl_txt2img", "edit": "sdxl_img2img"},
}
# the engines that are ready only when every file their template names is on
# disk; a fast variant shares its family's prompts, references and adapters
FILE_CHECKED_ENGINES = ("qwen21_turbo", "klein", "moss", "moss_turbo")
ENGINE_FAMILY = {"qwen21_turbo": "qwen21", "moss_turbo": "moss"}
EDIT_ENGINE = {"moss": "qwen21_turbo", "moss_turbo": "qwen21_turbo"}
TEMPLATE_TO_ENGINE: dict[str, str] = {}
for _engine, _ops in ENGINE_TEMPLATES.items():
    for _template in _ops.values():
        TEMPLATE_TO_ENGINE.setdefault(_template, _engine)
KREA_TEMPLATE = "krea2_turbo_txt2img"
QWEN_EDIT_TEMPLATES = ("qwen21_edit", "qwen21_turbo_edit")
# how an engine that reads several numbered references is told which is which, and how many it takes
REFERENCE_TAGS = {"qwen21": ("<image{}>", 10), "klein": ("image {}", 4)}
TEMPLATE_TO_ENGINE.update({KREA_TEMPLATE: "krea2", "qwen21_depth": "qwen21", character_keys.TEMPLATE: "qwen21"})
# Generic per-call overrides for template-specific knobs that are not part
# of every template's shape (resolution/custom_size, QwenImage21Cache's
# device/dtype, the separate UNet/CLIP/VAE loader filenames, Kontext's
# guidance...): anything the template's own map exposes and the core
# generation fields below do not already own.
_CORE_GENERATION_KEYS = {"checkpoint", "positive_prompt", "negative_prompt", "width", "height", "batch_size",
                         "seed", "steps", "cfg", "sampler", "scheduler", "denoise"}


def engine_family(engine_name: Optional[str]) -> str:
    """The model family of an engine: a fast variant behaves like the model
    it was distilled from everywhere but the sampler."""
    return ENGINE_FAMILY.get(engine_name or "", engine_name or "")


def template_missing(info: dict[str, Any], template: str) -> list[str]:
    """What a built-in template lacks on this ComfyUI: node classes, or the
    exact model files and modes its loaders name ("UNETLoader.unet_name=x")."""
    graph, _ = comfy_driver.load_template(template)
    missing = {n["class_type"] for n in graph.values() if n["class_type"] not in info}
    for node in graph.values():
        cls = node["class_type"]
        for field in ("unet_name", "clip_name", "vae_name", "lora_name", "type", "sampler_name", "scheduler"):
            if field in node["inputs"] and cls in info:
                value = node["inputs"][field]
                if value not in comfy_driver.combo_choices(info, cls, field):
                    missing.add(f"{cls}.{field}={value}")
    return sorted(missing)


def engine_missing(info: dict[str, Any], engine_name: str, op: str = "txt2img") -> list[str]:
    """`template_missing` for the template an engine runs for `op`."""
    return template_missing(info or {}, ENGINE_TEMPLATES[engine_name][op])


def preferred_engine(store: Store, project_id: str, style_id: Optional[str], requested: Optional[str],
                     info: dict[str, Any], op: str = "txt2img") -> Optional[str]:
    """The engine to ask for: the caller's or the project's choice, and on
    "auto" the one the style was made for (an anime style renders on
    MOSS-Image) when everything it needs is installed."""
    if (requested or "auto").lower() != "auto" or not style_id or op != "txt2img":
        return requested
    wanted = (_find_style(store, project_id, style_id).get("defaults") or {}).get("engine")
    if wanted in ENGINE_TEMPLATES and (wanted not in FILE_CHECKED_ENGINES or not engine_missing(info, wanted, op)):
        return wanted
    return requested


def _has_model_file(object_info: dict[str, Any], class_type: str, input_name: str, needle: str) -> bool:
    try:
        entry = object_info[class_type]["input"]["required"][input_name][0]
    except (KeyError, IndexError, TypeError):
        return False
    return isinstance(entry, list) and any(needle.lower() in str(f).lower() for f in entry)


def wan14b_installed(object_info: dict[str, Any]) -> bool:
    """Wan 2.2 14B image-to-video: both experts and the 4-step LoRAs."""
    return ("WanImageToVideo" in object_info
            and _has_model_file(object_info, "UNETLoader", "unet_name", "wan2.2_i2v_high_noise")
            and _has_model_file(object_info, "UNETLoader", "unet_name", "wan2.2_i2v_low_noise")
            and _has_model_file(object_info, "LoraLoaderModelOnly", "lora_name", "lightx2v_4steps_lora_v1_high"))


def animate2_installed(object_info: dict[str, Any]) -> bool:
    """Wan Animate 2: the node class and its diffusion model."""
    return "WanAnimate2ToVideo" in object_info and _has_model_file(object_info, "UNETLoader", "unet_name", "wan_animate_2")


def animate2_unet(object_info: dict[str, Any]) -> Optional[str]:
    """The Wan Animate 2 diffusion file to load: an fp8 cast when there is
    one (it streams from system memory at full speed on a 12-16 GB card,
    where the int8 release crawls at minutes per step), else None - the
    template's own default."""
    try:
        files = object_info["UNETLoader"]["input"]["required"]["unet_name"][0]
    except (KeyError, IndexError, TypeError):
        return None
    fp8 = sorted(str(f) for f in files or [] if "wan_animate_2" in str(f).lower() and "fp8" in str(f).lower())
    distilled = [f for f in fp8 if "distill" in f.lower()]
    return (distilled or fp8 or [None])[0]


def s2v_installed(object_info: dict[str, Any]) -> bool:
    """Lip sync is possible: the S2V node class, its diffusion file and an
    audio encoder are all there."""
    if "WanSoundImageToVideo" not in (object_info or {}):
        return False
    try:
        enc = object_info["AudioEncoderLoader"]["input"]["required"]["audio_encoder_name"]
        encoders = enc[1].get("options") if enc and enc[0] == "COMBO" else enc[0]
    except (KeyError, IndexError, TypeError, AttributeError):
        encoders = []
    return (_has_model_file(object_info, "UNETLoader", "unet_name", "s2v") and bool(encoders)
            and _has_model_file(object_info, "LoraLoaderModelOnly", "lora_name", "lightx2v_4steps_lora_v1.1"))


def _combo_options(object_info: dict[str, Any], node: str, field: str) -> list[str]:
    try:
        spec = object_info[node]["input"]["required"][field]
        opts = spec[1].get("options") if spec and spec[0] in ("COMBO", "COMFY_COMBO") else spec[0]
        return [str(o) for o in (opts or [])]
    except (KeyError, IndexError, TypeError, AttributeError):
        return []


def infinitetalk_installed(object_info: dict[str, Any]) -> bool:
    """InfiniteTalk (long lip sync): the core node, its model patch, the
    Wan 2.1 I2V 14B model and the Chinese wav2vec2 encoder it was trained on."""
    if "WanInfiniteTalkToVideo" not in (object_info or {}):
        return False
    return (any("infinitetalk" in o.lower() for o in _combo_options(object_info, "ModelPatchLoader", "name"))
            and _has_model_file(object_info, "UNETLoader", "unet_name", "i2v-14b-480p")
            and any("chinese" in o.lower() for o in _combo_options(object_info, "AudioEncoderLoader", "audio_encoder_name")))


def flf_installed(object_info: dict[str, Any]) -> bool:
    """A clip that ends on a given frame: Wan 2.2 14B with WanFirstLastFrameToVideo."""
    return "WanFirstLastFrameToVideo" in (object_info or {}) and wan14b_installed(object_info)


def sing_template(object_info: dict[str, Any], seconds: float, prefer: Optional[str] = None) -> str:
    """The lip-sync template for a line: InfiniteTalk for long ones (or when
    asked) when it is installed, else S2V."""
    talk = infinitetalk_installed(object_info)
    if prefer == "infinitetalk" and talk:
        return "wan21_infinitetalk"
    if prefer == "s2v" or not talk:
        return "wan22_s2v"
    return "wan21_infinitetalk" if seconds > 10 else "wan22_s2v"


def clip_template(object_info: dict[str, Any], motion_ref: bool = False) -> str:
    """The clip template a still gets: motion copied from a driving video
    (Wan Animate 2) when there is one and it is installed, else the 14B
    image-to-video (real motion and camera moves), else the 5B."""
    if motion_ref and animate2_installed(object_info):
        return "wan_animate2"
    if wan14b_installed(object_info):
        return "wan22_i2v_14b"
    return "wan22_ti2v"


def resolve_image_engine(object_info: dict[str, Any], requested: Optional[str] = None, op: str = "txt2img") -> str:
    """The requested engine (one of IMAGE_ENGINES) -> the engine this call
    actually gets. The turbo and MOSS-Image engines need every file of their
    template and fall back to their family, then to `auto`. `auto` picks Qwen-Image 2.1 when its node class
    (`TextEncodeQwenImage21`) *and* a matching model file are installed,
    else Flux schnell, else SDXL - the last two always work, since they
    ship as built-in checkpoints/templates. An engine requested by name
    that turns out not to be installed falls back the same way, so a
    project already set to "qwen21" keeps rendering before the model
    finishes downloading. `op` is "txt2img" or "edit": Flux's edit template
    is Kontext, a separate UNet, so a Flux checkpoint alone does not make
    Flux an edit engine."""
    requested = (requested or "auto").lower()
    if requested not in IMAGE_ENGINES:
        requested = "auto"
    if op == "edit":
        requested = EDIT_ENGINE.get(requested, requested)
    if requested in FILE_CHECKED_ENGINES:
        if not engine_missing(object_info, requested, op):
            return requested
        parent = engine_family(requested)
        if parent != requested:
            return resolve_image_engine(object_info, parent, op)
        requested = "auto"
    has_qwen = "TextEncodeQwenImage21" in object_info and _has_model_file(object_info, "UNETLoader", "unet_name", "qwen")
    if op == "edit":
        has_flux = _has_model_file(object_info, "UNETLoader", "unet_name", "kontext")
    else:
        has_flux = _has_model_file(object_info, "CheckpointLoaderSimple", "ckpt_name", "flux")
    if requested == "sdxl":
        return "sdxl"
    if requested == "flux":
        return "flux" if has_flux else "sdxl"
    if requested in ("qwen21", "auto"):
        if has_qwen:
            return "qwen21"
        if not engine_missing(object_info, "klein", op):
            return "klein"
        if requested == "qwen21" and not has_flux:
            return "sdxl"
        return "flux" if has_flux else "sdxl"
    return "sdxl"


def _has_text_encoder(template: str, store: Store) -> bool:
    try:
        workflow, _ = comfy_driver.load_template(template, store.data_dir)
    except comfy_driver.WorkflowError:
        return False
    return any(comfy_driver._is_text_encoder(str(n.get("class_type"))) for n in workflow.values())


def krea_missing(info: dict[str, Any]) -> list[str]:
    """Krea is an explicit preset. Older CLIPLoader versions lack the required encoder mode."""
    return template_missing(info, KREA_TEMPLATE)


def validate_krea(params: dict[str, Any], spec: dict[str, Any]) -> None:
    if any(params.get(k) for k in ("reference_asset_id", "reference_asset_ids", "negative_prompt", "strength",
                                    "checkpoint", "loras", "driving_asset_id", "audio_asset_id", "end_asset_id")):
        raise EngineError("krea_text_only", "Krea 2 Turbo takes a positive text prompt only. Remove references, "
                                            "adapters, checkpoint and negative prompt, including style negatives.")
    values = _generation_values(params, spec["defaults"])
    for key in ("steps", "cfg", "sampler", "scheduler", "denoise"):
        expected = spec["defaults"][key]
        if isinstance(values[key], bool) or values[key] != expected:
            raise EngineError("fixed_sampling", f"Krea 2 Turbo uses fixed {key}={expected}")
    for key in ("width", "height"):
        size = values[key]
        if not isinstance(size, int) or size % 16 or not 256 <= size <= 2048:
            raise EngineError("bad_parameter", f"Krea 2 Turbo needs {key} between 256 and 2048 in multiples of 16")


def generate_image(store: Store, backend: Backend, job: dict[str, Any], progress, *,
                   vision_provider=None) -> dict[str, Any]:
    params = job["params"]
    template = params.get("template")
    engine_name = TEMPLATE_TO_ENGINE.get(template)
    if not template:
        is_edit = bool(params.get("reference_asset_id") or params.get("reference_asset_ids"))
        engine_name = resolve_image_engine(_object_info(backend), params.get("engine"), "edit" if is_edit else "txt2img")
        template = ENGINE_TEMPLATES[engine_name]["edit" if is_edit else "txt2img"]
    try:
        _, spec = comfy_driver.load_template(template, store.data_dir)
    except comfy_driver.WorkflowError as exc:
        raise EngineError("unknown_template", str(exc)) from exc
    values = _generation_values(params, spec.get("defaults"))
    if spec.get("negative_base") and params.get("negative_prompt"):
        # a model whose stock negative carries its quality and safety terms
        # keeps them next to whatever the caller or the style adds
        values["negative_prompt"] = ", ".join(dict.fromkeys(
            piece.strip() for text in (spec["defaults"]["negative_prompt"], params["negative_prompt"])
            for piece in text.split(",") if piece.strip()))
    if template == KREA_TEMPLATE:
        validate_krea(params, spec)
    if template in ("ltx23_i2v", "ltx23_i2v_hq"):
        # This distilled graph samples a fixed ManualSigmas schedule. Do not
        # record caller settings which the graph cannot execute.
        for key, expected in (("steps", 8), ("scheduler", "manual_sigmas"), ("denoise", 1.0)):
            if values[key] != expected:
                raise EngineError("fixed_sampling", f"{template} uses fixed {key}={expected}")
    mapping = spec.get("map", {})
    for key in mapping:
        # "prompt" is the job's raw request (with @mentions), never a node value
        if key not in _CORE_GENERATION_KEYS and key not in ("prompt", "depth_asset_id") and params.get(key) is not None:
            values[key] = params[key]
    if "positive_prompt" not in mapping and comfy_driver.CUSTOM_ID_RE.match(template):
        if "prompt" in mapping:
            # imported before the map said positive_prompt/text_N: its one
            # unclassified prompt input takes the composed prompt
            values["prompt"] = values["positive_prompt"]
        elif str(params.get("positive_prompt") or "").strip() and (
                any(k.startswith("text_") for k in mapping) or _has_text_encoder(template, store)):
            raise EngineError("unmapped_prompt",
                              f"workflow {template} has no positive_prompt in its parameter map, so this prompt would be "
                              "ignored; edit the workflow's map and point positive_prompt at its prompt input "
                              f"(candidates: {', '.join(k for k in mapping if k.startswith('text_')) or 'none detected'})")
    if params.get("loras"):
        values["loras"] = list(params["loras"])
    if template == "wan_animate2" and not params.get("unet_name"):
        unet = animate2_unet(_object_info(backend))
        if unet:
            values["unet_name"] = unet
    if template in QWEN_EDIT_TEMPLATES and params.get("custom_size") is None and (params.get("width") or params.get("height")):
        values["custom_size"] = True
    if spec.get("chunks"):
        # one generation is `length` frames; a longer line chains extend steps
        fps, length = float(values.get("fps") or 16), int(values.get("length") or 77)
        wanted = float(params.get("audio_seconds") or 0) * fps
        values["chunks"] = max(1, min(int(spec["chunks"].get("max") or 4), math.ceil((wanted + 3) / length) if wanted else 1))
        if wanted and not params.get("length"):
            # share the line evenly between the chunks instead of rendering
            # a whole last chunk for a few frames (Wan lengths are 4n+1)
            per = math.ceil((wanted + 3) / values["chunks"])
            values["length"] = min(length, max(33, (per - 1 + 3) // 4 * 4 + 1))
    if spec.get("talk_chunks"):
        fps, length = float(values.get("fps") or 25), int(values.get("length") or 81)
        values["chunks"] = comfy_driver.talk_chunks_for(spec, float(params.get("audio_seconds") or 0), fps, length,
                                                        int(values.get("motion_frames") or 9))
    size_mode = spec.get("size_from_reference")
    if size_mode and params.get("reference_asset_id") and not (params.get("width") and params.get("height")):
        ref = store.get_asset(params["reference_asset_id"])
        values["width"], values["height"] = _size_from_reference(size_mode, ref.get("width") or 1024, ref.get("height") or 1024)
    if template in ("ltx23_i2v", "ltx23_i2v_hq", "ltx23_control"):
        divisor = 64 if template == "ltx23_control" else 32
        if any(isinstance(values[key], bool) or not isinstance(values[key], int) or values[key] % divisor
               for key in ("width", "height")):
            raise EngineError("bad_video_size", f"{template} needs width and height in multiples of {divisor}")
        length = values["length"]
        if isinstance(length, bool) or not isinstance(length, int) or length < 9 or (length - 1) % 8:
            raise EngineError("bad_video_length", "LTX2.3 needs 8*n+1 frames (for example 73 or 121)")
    depth_id = params.get("depth_asset_id")
    if depth_id and not spec.get("depth_image_node"):
        raise EngineError("depth_unsupported", f"template '{template}' does not take a depth guide")
    if spec.get("depth_image_node"):
        if not depth_id:
            raise EngineError("depth_required", f"template '{template}' needs depth_asset_id")
        depth = store.get_asset(depth_id)
        size = _source_size(store, depth) if depth["kind"] == "image" else None
        if not size:
            raise EngineError("depth_not_image", "the depth guide must be an image")
        guide_width, guide_height = size
        if params.get("width") is None and params.get("height") is None:
            scale = max(512 / max(size), 256 / min(size))
            values["width"] = round(guide_width * scale / 16) * 16
            values["height"] = round(guide_height * scale / 16) * 16
        elif params.get("width") is None:
            values["width"] = round(values["height"] * guide_width / guide_height / 16) * 16
        elif params.get("height") is None:
            values["height"] = round(values["width"] * guide_height / guide_width / 16) * 16
        for key, maximum in (("control_strength", 10), ("control_end", 1)):
            value = values[key]
            if isinstance(value, bool) or not isinstance(value, (float, int)) or not 0 < value <= maximum:
                raise EngineError("bad_depth_control", f"{key} must be above 0 and at most {maximum}")
    return run_template(
        store, backend, job, progress, template_name=template, values=values,
        operation="generate_image", count=params.get("count", 1), reference_asset_id=params.get("reference_asset_id"),
        reference_asset_ids=params.get("reference_asset_ids"), depth_asset_id=depth_id,
        object_asset_ids=params.get("object_asset_ids"),
        draft_grip=params.get("draft_grip"), vision_provider=vision_provider,
        character_key={key: params[key] for key in character_keys.PARAMS if key in params},
        driving_asset_id=params.get("driving_asset_id"), driving_start_s=float(params.get("driving_start_s") or 0),
        audio_asset_id=params.get("audio_asset_id"), audio_start_s=float(params.get("audio_start_s") or 0),
        audio_seconds=float(params["audio_seconds"]) if params.get("audio_seconds") else None,
        end_asset_id=params.get("end_asset_id"), use_vocals=params.get("use_vocals", True) is not False,
        extra_recipe={"prompt": params.get("prompt"), "style": params.get("style"),
                      "matched_characters": params.get("matched_characters") or [],
                      **({"composition_asset_id": params["composition_asset_id"]} if params.get("composition_asset_id") else {}),
                      "image_engine": engine_name or "custom"},
        name=params.get("name") or params.get("prompt") or params["positive_prompt"],
    )


_EDIT_TEMPLATES = {"img2img": "sdxl_img2img", "inpaint": "sdxl_inpaint", "hires": "sdxl_hires",
                   "upscale": "esrgan_upscale", "remove_background": "birefnet_remove_background",
                   "pose_map": "control_pose", "depth_map": "control_depth"}

# The two operations that run on ComfyUI core nodes with a model file and no
# prompt: they take the source asset as reference and always make one output.
MODEL_EDIT_OPERATIONS = ("upscale", "remove_background", "pose_map", "depth_map")
UPSCALE_SCALES = (2, 4)
UPSCALE_MODEL_DEFAULT = "RealESRGAN_x4plus.safetensors"
UPSCALE_TEXT = "2x_Text2HD_v.1-RealPLKSR.pth"
UPSCALE_WEB = "4xNomosWebPhoto_RealPLKSR.safetensors"
UPSCALE_CLIP = "realesr-general-x4v3.pth"           # small: many frames at a fraction of the time
UPSCALE_SOURCES = {
    UPSCALE_TEXT: "https://github.com/starinspace/StarinspaceUpscale/releases/tag/Models",
    UPSCALE_WEB: "https://huggingface.co/Phips/4xNomosWebPhoto_RealPLKSR",
    UPSCALE_CLIP: "https://github.com/xinntao/Real-ESRGAN/releases/tag/v0.2.5.0",
}
MAX_UPSCALE_SIDE = 8192
# operation -> (node class, combo input, ComfyUI models folder, where to get the file)
_MODEL_FILES = {
    "upscale": ("UpscaleModelLoader", "model_name", "models/upscale_models",
                "https://huggingface.co/Comfy-Org/Real-ESRGAN_repackaged"),
    "remove_background": ("LoadBackgroundRemovalModel", "bg_removal_name", "models/background_removal",
                          "https://huggingface.co/Comfy-Org/BiRefNet"),
    "pose_map": ("CheckpointLoaderSimple", "ckpt_name", "models/checkpoints",
                 "https://huggingface.co/Comfy-Org/SDPose (checkpoints/sdpose_wholebody_fp16.safetensors)"),
    "depth_map": ("LoadDA3Model", "model_name", "models/geometry_estimation",
                  "https://huggingface.co/Comfy-Org/Depth-Anything-3 (geometry_estimation/depth_anything_3_mono_large.safetensors)"),
}
CONTROL_MODELS = {"pose_map": "sdpose_wholebody_fp16.safetensors", "depth_map": "depth_anything_3_mono_large.safetensors"}


def _source_size(store: Store, src: dict[str, Any]) -> Optional[tuple[int, int]]:
    if src.get("width") and src.get("height"):
        return int(src["width"]), int(src["height"])
    try:
        with Image.open(store.data_dir / src["file_path"]) as img:
            return img.size
    except (OSError, KeyError, ValueError):
        return None


def check_upscale_request(store: Store, src: dict[str, Any], scale: Any) -> int:
    """Validate an `upscale` edit before it is queued: `scale` is 2 or 4
    (default 2) and the result may not exceed 8192 px on a side. Returns
    the integer scale."""
    if scale is None:
        scale = 2
    if isinstance(scale, bool) or not isinstance(scale, int) or scale not in UPSCALE_SCALES:
        raise EngineError("bad_parameter", f"scale must be {' or '.join(str(s) for s in UPSCALE_SCALES)}, got {scale!r}")
    size = _source_size(store, src)
    if size and max(size) * scale > MAX_UPSCALE_SIDE:
        w, h = size
        raise EngineError("too_large", f"upscaling the {w}x{h} source by x{scale} would give {w * scale}x{h * scale}; "
                                       f"the maximum is {MAX_UPSCALE_SIDE} px on a side"
                                       + (" (try x2)" if scale == 4 and max(size) * 2 <= MAX_UPSCALE_SIDE else ""))
    return scale


def require_model_file(backend: Backend, operation: str, wanted: str) -> str:
    """The installed file name for `wanted`, or an actionable `model_missing`
    error naming the ComfyUI folder and what is installed. Skipped (returns
    `wanted`) when ComfyUI does not know the loader node at all: the node
    check of `run_template` then says to update ComfyUI."""
    class_type, input_name, folder, source = _MODEL_FILES[operation]
    if operation == "upscale":
        source = UPSCALE_SOURCES.get(Path(wanted).name, source)
    info = _object_info(backend)
    if not info or class_type not in info:
        return wanted
    options = comfy_driver.combo_choices(info, class_type, input_name)
    found = comfy_driver.resolve_checkpoint(wanted, options, None, operation) if options else None
    if found is None:
        installed = ", ".join(options) if options else "none"
        raise EngineError("model_missing", f"model not installed: '{wanted}' is not in ComfyUI's {folder} folder; "
                                           f"download it from {source} into ComfyUI/{folder}, or choose one of the "
                                           f"installed files: {installed}")
    return found


def _edit_with_model(store: Store, backend: Backend, job: dict[str, Any], progress, src: dict[str, Any],
                     operation: str) -> dict[str, Any]:
    params = job["params"]
    label = src.get("name") or src["id"]
    if src["kind"] != "image":
        raise EngineError("not_an_image", f"asset {src['id']} is {src['kind']}; edits need an image")
    if operation == "upscale":
        scale = check_upscale_request(store, src, params.get("scale"))
        model = require_model_file(backend, operation, params.get("model") or UPSCALE_MODEL_DEFAULT)
        # ImageScaleBy acts on the model output. Keep the existing 4x assumption for custom files.
        native_scale = 2 if Path(model).stem == Path(UPSCALE_TEXT).stem else 4
        values = {"upscale_model": model, "scale_by": scale / native_scale, "scale": scale,
                  "seed": params.get("seed")}
        # A cut-out keeps its transparency: the alpha variant puts the source
        # alpha back on the upscaled pixels (the plain one would bring back
        # the background colours hidden under the transparent area).
        template = UPSCALE_ALPHA_TEMPLATE if _has_transparency(store, src) else _EDIT_TEMPLATES[operation]
        return run_template(store, backend, job, progress, template_name=template, values=values,
                            operation="edit_image:upscale", count=1, reference_asset_id=src["id"],
                            extra_recipe={"derived_from": src["id"]}, name=f"upscaled x{scale}: {label}")
    if operation in CONTROL_MODELS:
        model = require_model_file(backend, operation, CONTROL_MODELS[operation])
        key = "pose_model" if operation == "pose_map" else "depth_model"
        return run_template(store, backend, job, progress, template_name=_EDIT_TEMPLATES[operation],
                            values={key: model, "seed": params.get("seed")}, operation=f"edit_image:{operation}", count=1,
                            reference_asset_id=src["id"], extra_recipe={"derived_from": src["id"]},
                            name=f"{'pose' if operation == 'pose_map' else 'depth'}: {label}")
    model = require_model_file(backend, operation, backend.bg_removal_model())
    result = run_template(store, backend, job, progress, template_name=_EDIT_TEMPLATES[operation],
                          values={"bg_model": model, "seed": params.get("seed")},
                          operation="edit_image:remove_background", count=1, reference_asset_id=src["id"],
                          extra_recipe={"derived_from": src["id"]}, name=f"background removed: {label}")
    # A scene with no clear subject comes back fully transparent. Say so
    # instead of handing back an empty picture as if the cut-out worked.
    coverage = _opaque_share(store, result["asset_ids"][0]) if result.get("asset_ids") else None
    if coverage is not None:
        result["foreground_share"] = round(coverage, 4)
        if coverage < MIN_FOREGROUND_SHARE:
            result["warning"] = ("no_subject_found: the background-removal model kept almost nothing "
                                 f"({coverage * 100:.1f} % of the pixels); the image may have no clear subject")
    return result


MIN_FOREGROUND_SHARE = 0.01
UPSCALE_ALPHA_TEMPLATE = "esrgan_upscale_alpha"


def _has_transparency(store: Store, src: dict[str, Any]) -> bool:
    """True when the source image has at least one pixel that is not fully opaque."""
    try:
        with Image.open(store.data_dir / src["file_path"]) as img:
            if img.mode == "P":
                return "transparency" in img.info
            if "A" not in img.getbands():
                return False
            return img.getchannel("A").getextrema()[0] < 255
    except (OSError, KeyError, ValueError):
        return False


def _opaque_share(store: Store, asset_id: str) -> Optional[float]:
    """Share of pixels whose alpha is at least half opaque, or None if unreadable."""
    try:
        asset = store.get_asset(asset_id)
        with Image.open(store.data_dir / asset["file_path"]) as img:
            if "A" not in img.getbands():
                return 1.0
            alpha = img.getchannel("A")
            histogram = alpha.histogram()
            total = sum(histogram)
            return sum(histogram[128:]) / total if total else None
    except (OSError, KeyError, ValueError):
        return None


_SD_TEMPLATES = {"sdxl_txt2img", "sdxl_img2img", "sdxl_inpaint", "sdxl_hires", "sd15_txt2img"}
_INSTRUCTION_TEMPLATES = {"flux_kontext_edit", "qwen21_edit", "qwen21_turbo_edit", "qwen21_depth", "klein_edit"}


def _is_sd_family(store: Store, recipe: dict[str, Any]) -> bool:
    """Was this recipe made with an SDXL/SD1.5 template (built-in, or an
    imported workflow whose VRAM class says so)?"""
    template = recipe.get("template")
    if recipe.get("backend") != "comfyui" or not template:
        return False
    if template in _SD_TEMPLATES:
        return True
    if comfy_driver.CUSTOM_ID_RE.match(str(template)):
        try:
            _, spec = comfy_driver.load_template(template, store.data_dir)
        except comfy_driver.WorkflowError:
            return False
        return spec.get("vram_class") in ("sdxl", "sd15")
    return False


def edit_image(store: Store, backend: Backend, job: dict[str, Any], progress, *,
               vision_provider=None) -> dict[str, Any]:
    params = job["params"]
    operation = params["operation"]
    src = store.get_asset(params["asset_id"])
    if operation == "regional":
        return _edit_region(store, backend, job, progress, src)
    if operation in ("reuse", "vary"):
        return rerun_recipe(store, backend, job, progress, src, vary=operation == "vary", seed=params.get("seed"),
                            count=params.get("count", 1), vision_provider=vision_provider)
    if operation in MODEL_EDIT_OPERATIONS:
        return _edit_with_model(store, backend, job, progress, src, operation)
    template = _EDIT_TEMPLATES[operation]
    src_recipe = src.get("recipe") or {}
    all_src_params = src_recipe.get("params") or {}
    # the SDXL edit templates only inherit sampling settings and the
    # checkpoint from an SD-family source: a Flux/Qwen/Kontext recipe's
    # cfg 1 / 4 steps / UNet name would wash out or break an SDXL pass
    sd_source = _is_sd_family(store, src_recipe)
    src_params = all_src_params if sd_source else {}
    source_prompt = all_src_params.get("positive_prompt")
    if src_recipe.get("template") in _INSTRUCTION_TEMPLATES or (not sd_source and src_recipe.get("prompt")):
        # an edit template's positive_prompt is an instruction ("keep <image1>
        # ..., now ..."), not a scene an img2img pass can use
        source_prompt = src_recipe.get("prompt") or ""
    values = {
        "checkpoint": src_params.get("checkpoint"),
        "positive_prompt": _first(params.get("prompt"), source_prompt, ""),
        "negative_prompt": _first(params.get("negative_prompt"), all_src_params.get("negative_prompt"), ""),
        "seed": params.get("seed"),
        "steps": _first(params.get("steps"), src_params.get("steps"), 30),
        "cfg": _first(params.get("cfg"), src_params.get("cfg"), 6.5),
        "sampler": _first(params.get("sampler"), src_params.get("sampler"), "dpmpp_2m"),
        "scheduler": _first(params.get("scheduler"), src_params.get("scheduler"), "karras"),
        "denoise": _first(params.get("strength"), 1.0 if operation == "inpaint" else 0.55),
    }
    if operation == "hires":
        # a "hires fix": the source's own txt2img recipe is re-run at its base
        # size and upscaled in latent space with a second sampling pass, so
        # it only applies to images generated here with SDXL txt2img
        recipe = src.get("recipe") or {}
        if recipe.get("backend") != "comfyui" or recipe.get("template") != "sdxl_txt2img":
            raise EngineError("hires_needs_recipe", "upscale re-runs an SDXL txt2img recipe at a higher resolution; "
                                                    f"asset {src['id']} was not made that way (try img2img instead)")
        w, h = int(src_params.get("width") or src.get("width") or 1024), int(src_params.get("height") or src.get("height") or 1024)
        scale = 1.5
        values.update({
            "negative_prompt": src_params.get("negative_prompt", ""), "width": w, "height": h,
            "seed": src_params.get("seed") if params.get("seed") is None else params.get("seed"),
            "hires_width": _first(params.get("width"), int(round(w * scale / 64) * 64)),
            "hires_height": _first(params.get("height"), int(round(h * scale / 64) * 64)),
            "hires_steps": params.get("hires_steps") or 16, "hires_denoise": _first(params.get("strength"), 0.45),
        })
        values.pop("denoise", None)
        return run_template(store, backend, job, progress, template_name=template, values=values,
                            operation="edit_image:hires", extra_recipe={"derived_from": src["id"]},
                            name=f"upscaled: {src.get('name') or src['id']}")
    return run_template(store, backend, job, progress, template_name=template, values=values,
                        operation=f"edit_image:{operation}", count=params.get("count", 1),
                        reference_asset_id=src["id"], mask_asset_id=params.get("mask_asset_id"),
                        name=f"{operation}: {src.get('name') or src['id']}")


def _regional_source(store: Store, asset: dict) -> tuple[bytes, Image.Image]:
    if asset["kind"] != "image":
        raise EngineError("not_an_image", "Regional edit inputs must be images / Las entradas deben ser imágenes")
    try:
        data = (store.data_dir / asset["file_path"]).read_bytes()
        return data, regional_edit.open_image(data)
    except (OSError, ValueError) as exc:
        raise EngineError("bad_image", f"{asset['id']}: {exc}") from exc


def validate_regional_edit(store: Store, src: dict, params: dict) -> None:
    _, base = _regional_source(store, src)
    try:
        regional_edit.Region.create(base.size, params["box"], params["quad"], params["clip_polygon"], params["feather_px"])
    except ValueError as exc:
        raise EngineError("bad_region", str(exc)) from exc
    if params["mode"] == "qwen":
        if not (params.get("prompt") or "").strip():
            raise EngineError("empty_prompt", "Write an edit instruction / Escribe una instrucción de edición")
        if params.get("drawing_asset_id") or params["rotation"] or params["contrast"] != 1 or params["saturation"] != 1:
            raise EngineError("bad_parameter", "Drawing, rotation, contrast and saturation are for paste / El dibujo, el giro, el contraste y la saturación son para pegar")
        for ref_id in params.get("reference_asset_ids") or []:
            if store.get_asset(ref_id)["kind"] != "image":
                raise EngineError("not_an_image", "Qwen references must be images / Las referencias de Qwen deben ser imágenes")
    else:
        if not params.get("drawing_asset_id"):
            raise EngineError("drawing_required", "Pass drawing_asset_id / Indica drawing_asset_id")
        if params.get("prompt") or params.get("reference_asset_ids") or params.get("seed") is not None:
            raise EngineError("bad_parameter", "Prompt, references and seed are for Qwen / La instrucción, las referencias y la semilla son para Qwen")
        _regional_source(store, store.get_asset(params["drawing_asset_id"]))


def _edit_region(store: Store, backend: Backend, job: dict, progress, src: dict) -> dict:
    params = job["params"]
    source_bytes, base = _regional_source(store, src)
    region = regional_edit.Region.create(base.size, params["box"], params["quad"], params["clip_polygon"],
                                         params["feather_px"])
    mode = params["mode"]
    references = (params.get("reference_asset_ids") or []) if mode == "qwen" else [params["drawing_asset_id"]]
    input_ids = [src["id"], *references]
    inputs = [{"asset_id": src["id"], "sha256": regional_edit.sha256(source_bytes)}]
    for ref_id in references:
        ref = store.get_asset(ref_id)
        inputs.append({"asset_id": ref_id, "sha256": regional_edit.sha256((store.data_dir / ref["file_path"]).read_bytes())})
    receipt = {"mode": mode, "inputs": inputs}
    operation = "edit_image:regional"
    if mode == "qwen":
        scale = min(1, 1024 / max(base.size))
        width, height = (max(16, round(axis * scale / 16) * 16) for axis in base.size)

        def composite(data):
            candidate = regional_edit.open_image(data).resize(base.size, Image.Resampling.LANCZOS)
            return regional_edit.finish(base, candidate.crop(region.bounds), region, receipt)

        result = run_template(
            store, backend, job, progress, template_name=regional_edit.TEMPLATE, operation=operation,
            values={"positive_prompt": params["prompt"].strip(), "steps": params["steps"], "seed": params.get("seed"),
                    "custom_size": True, "width": width, "height": height},
            reference_asset_ids=input_ids, extra_recipe={"regional_edit": receipt}, postprocess=composite,
        )
    else:
        progress(.2, "Projecting the drawing / Proyectando el dibujo")
        drawing = _regional_source(store, store.get_asset(references[0]))[1]
        tone = {key: params[key] for key in ("rotation", "contrast", "saturation")}
        receipt.update(tone)
        candidate = regional_edit.transfer_drawing(base, drawing, region, **tone)
        data = regional_edit.finish(base, candidate, region, receipt)
        progress.check_cancel()
        asset = _import_comfy_output(store, src["project_id"], data, "image",
                                     {"operation": operation, "backend": "local", "regional_edit": receipt,
                                      "input_asset_ids": input_ids, "job_id": job["id"]}, {}, src.get("name"))
        result = {"asset_ids": [asset["id"]]}
    made = [store.get_asset(aid) for aid in result["asset_ids"]]
    result["asset_fingerprints"] = {asset["id"]: regional_edit.asset_fingerprint(asset) for asset in made}
    result["regional_receipt"] = made[0]["recipe"]["regional_edit"]
    return result


def rerun_recipe(store: Store, backend: Backend, job: dict[str, Any], progress, src: dict[str, Any], vary: bool,
                 seed: Optional[int] = None, count: int = 1, *, vision_provider=None) -> dict[str, Any]:
    """"Reuse recipe" (same seed: reproduces the asset on the same backend)
    or "vary seed" (same recipe, new seed)."""
    recipe = src.get("recipe") or {}
    if recipe.get("backend") != "comfyui" or not recipe.get("template"):
        raise EngineError("not_reproducible", f"asset {src['id']} was not generated on ComfyUI ({recipe.get('operation') or src['source']}); "
                                              "only generated images and animations can be re-run")
    values = dict(recipe.get("params") or {})
    if vary:
        values["seed"] = seed if seed is not None else random_seed()
    depth_id = recipe.get("depth_asset_id")
    object_ids = recipe.get("object_asset_ids")
    draft_grip = recipe.get("draft_grip")
    inputs = list(recipe.get("input_asset_ids") or [])
    if object_ids:
        inputs = inputs[:-len(object_ids)]
    if draft_grip:
        inputs = inputs[:-(len(_GRIP_GUIDES) + len(draft_grip["prop_mask_asset_ids"])
                           + len(_draft_extra_inputs(draft_grip)))]
    inputs = [aid for aid in inputs if aid != depth_id]
    unchanged = True
    spec: dict[str, Any] = {}
    try:
        workflow, spec = comfy_driver.load_template(recipe["template"], store.data_dir)
        unchanged = comfy_driver.template_hash_matches(recipe.get("template_hash"), workflow, spec)
        if draft_grip:
            grip_graph, grip_spec = comfy_driver.load_template("qwen21_edit", store.data_dir)
            unchanged = unchanged and comfy_driver.template_hash_matches(recipe.get("grip_template_hash"), grip_graph, grip_spec)
    except comfy_driver.WorkflowError:
        pass
    anchor = recipe.get("character_key") or {}
    ref_ids: Optional[list[str]] = None
    if spec.get("reference_group"):
        # a multi-reference edit (Qwen-Image 2.1): every input is a reference
        ref, mask, ref_ids = (inputs[0] if inputs else None), None, inputs
    elif spec.get("extra_image_nodes"):
        # an imported app with several image inputs: they come back in order
        n = len(spec["extra_image_nodes"]) + 1
        ref, ref_ids = (inputs[0] if inputs else None), inputs[:n]
        mask = inputs[n] if len(inputs) > n else None
    else:
        ref = inputs[0] if inputs else None
        mask = inputs[1] if len(inputs) > 1 else None
    result = run_template(
        store, backend, job, progress, template_name=recipe["template"], values=values,
        operation=recipe.get("operation") or "generate_image", count=count if vary else 1,
        reference_asset_id=ref, reference_asset_ids=ref_ids, mask_asset_id=mask, depth_asset_id=depth_id,
        object_asset_ids=object_ids,
        draft_grip=draft_grip, grip_values=recipe.get("grip_params"),
        character_key={"sheet_asset_id": anchor.get("sheet_asset_id"), "anchor_box": anchor.get("anchor_box"),
                       "identity_checks": anchor.get("checks", {})} if anchor else None,
        vision_provider=vision_provider, exact_seed=not vary,
        extra_recipe={"derived_from": src["id"], "rerun": "vary" if vary else "reuse",
                      **({k: recipe[k] for k in ("prompt", "style", "matched_characters") if k in recipe})},
        name=f"{'vary' if vary else 'reuse'}: {src.get('name') or src['id']}",
    )
    if not unchanged:
        result["note"] = "the workflow template changed since this asset was made; the result may differ"
    return result


def animate_image(store: Store, backend: Backend, job: dict[str, Any], progress) -> dict[str, Any]:
    params = job["params"]
    src = store.get_asset(params["asset_id"])
    if src["kind"] != "image":
        raise EngineError("not_an_image", f"asset {src['id']} is {src['kind']}; animate needs an image")
    width, height = _svd_size(src.get("width") or 1024, src.get("height") or 576)
    frames = int(_first(params.get("frames"), 14))
    fps = int(_first(params.get("fps"), 7))
    motion = int(_first(params.get("motion"), 127))
    if not 4 <= frames <= 50 or not 1 <= fps <= 30 or not 1 <= motion <= 255:
        raise EngineError("bad_animation_params", "frames must be 4-50, fps 1-30 and motion 1-255")
    values = {
        "checkpoint": params.get("checkpoint") or "svd_xt.safetensors", "width": width, "height": height,
        "frames": frames, "fps": fps, "motion": motion, "augmentation": 0.0,
        "seed": params.get("seed"), "steps": 20, "cfg": 2.5,
    }
    return run_template(store, backend, job, progress, template_name="svd_img2vid", values=values,
                        operation="animate", reference_asset_id=src["id"], name=f"animated: {src.get('name') or src['id']}")


def compose_song(store: Store, backend: Backend, job: dict[str, Any], progress) -> dict[str, Any]:
    """`studio_compose`: a song with vocals and lyrics via the ACE-Step 1.5
    template, the same job-queue/lineage/VRAM-wait machinery as an image or
    video generation."""
    params = job["params"]
    if not str(params.get("tags") or "").strip():
        raise EngineError("empty_tags", "tags describe the sound (genre, mood, instruments, vocal style)")
    if not str(params.get("lyrics") or "").strip():
        raise EngineError("empty_lyrics", "lyrics are required (use [Section] tags in English, e.g. [Verse], [Chorus])")
    duration = float(_first(params.get("duration"), 120))
    if not 4 <= duration <= 240:
        raise EngineError("bad_parameter", "duration must be between 4 and 240 seconds")
    bpm = int(_first(params.get("bpm"), 120))
    if not 40 <= bpm <= 220:
        raise EngineError("bad_parameter", "bpm must be between 40 and 220")
    values = {
        "checkpoint": params.get("checkpoint"), "tags": params["tags"], "lyrics": params["lyrics"],
        "bpm": bpm, "duration": duration, "timesignature": str(_first(params.get("time_signature"), 4)),
        "language": _first(params.get("language"), "en"), "key": _first(params.get("key"), "C major"),
        "seed": params.get("seed"), "steps": 8, "cfg": 1,
    }
    base_name = params.get("name") or _clip(params["tags"], 60)
    out = run_template(
        store, backend, job, progress, template_name="ace15_song", values=values, operation="compose_song",
        count=params.get("count", 1),
        extra_recipe={"tags": params["tags"], "bpm": bpm, "key": values["key"], "language": values["language"]},
        name=base_name,
    )
    if len(out["asset_ids"]) > 1:  # takes to choose from: each its own name
        for i, aid in enumerate(out["asset_ids"]):
            store.update_asset(aid, name=f"{base_name} #{i + 1}")
    return out


# ------------------------------------------------------------------ i/o --

def make_thumbnail(src: Path, dest: Path, size: int = 512) -> None:
    with Image.open(src) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "P"):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (18, 14, 22))
            bg.paste(rgba, mask=rgba.split()[3])
            img = bg
        else:
            img = img.convert("RGB")
        img.thumbnail((size, size))
        dest.parent.mkdir(parents=True, exist_ok=True)
        img.save(dest, format="WEBP", quality=85)


def _inside(path: Path, root: Path) -> bool:
    try:
        path.relative_to(root)
        return True
    except ValueError:
        return False


def _is_unc(path: str) -> bool:
    r"""A UNC path (`\\host\share\x`, or `//host/share/x` on Windows) or an
    extended-length one (`\\?\C:\x`, `\\.\x`)."""
    if path.startswith("\\\\"):
        return True
    return os.name == "nt" and path.replace("\\", "/").startswith("//")


def resolve_import_path(backend: Backend, store: Store, raw_path: str) -> Path:
    """The only way a client-supplied path reaches the filesystem. The path
    is made absolute (relative paths are taken from `data/inbox/`),
    symlinks and `..` are resolved, and the result must be a regular file
    inside one of the allowed import folders and outside the app's own
    database/asset folders."""
    if not isinstance(raw_path, str) or not raw_path.strip() or "\x00" in raw_path:
        raise EngineError("bad_path", "give the absolute path of a local file")
    raw = raw_path.strip().strip('"')
    roots = backend.import_roots()
    lexical_roots = backend.import_roots(lexical=True)
    # A network (UNC) or extended-length path is refused before anything
    # touches it: on Windows even a stat() of a UNC path opens an SMB
    # connection that offers the user's credentials. Allowed only when an
    # import folder is itself on a network share.
    if _is_unc(raw) and not any(_is_unc(str(r)) for r in lexical_roots):
        raise EngineError("network_path", "network (UNC) and extended-length paths cannot be imported; copy the "
                                          "file to a local folder first, or add the share in Settings > Import folders")
    candidate = Path(raw).expanduser()
    inbox = (store.data_dir / "inbox")
    if not candidate.is_absolute():
        inbox.mkdir(parents=True, exist_ok=True)
        candidate = inbox / candidate
    # lexical check first, with no filesystem access: the path with `..`
    # collapsed must already sit inside an import folder
    lexical = Path(os.path.abspath(candidate))
    if not any(_inside(lexical, r) for r in (*lexical_roots, *roots)):
        raise EngineError(
            "outside_import_folders",
            f"{lexical} is outside the folders Prospero may import from ({', '.join(str(r) for r in roots)}). "
            "Move the file into one of them or add its folder in Settings > Import folders.",
        )
    try:
        resolved = candidate.resolve(strict=True)
    except (OSError, RuntimeError):
        raise EngineError("file_not_found", f"no such file: {raw_path[:200]}") from None
    if not resolved.is_file():
        raise EngineError("not_a_file", f"{raw_path[:200]} is not a regular file")
    # and again after symlinks are resolved
    if not any(_inside(resolved, r) for r in roots):
        raise EngineError(
            "outside_import_folders",
            f"{resolved} is outside the folders Prospero may import from ({', '.join(str(r) for r in roots)}). "
            "Move the file into one of them or add its folder in Settings > Import folders.",
        )
    data_root = store.data_dir.resolve()
    if _inside(resolved, data_root) and not _inside(resolved, (data_root / "inbox")):
        raise EngineError("inside_app_data", "files inside the app's own data folder cannot be imported (only data/inbox/)")
    return resolved


def _detect_kind(ext: str, kind_hint: Optional[str]) -> str:
    inferred = next((k for k, exts in KIND_EXTS.items() if ext in exts), None)
    if kind_hint:
        if kind_hint not in KIND_EXTS:
            raise EngineError("unsupported_kind", f"kind must be one of {', '.join(KIND_EXTS)}")
        if ext not in KIND_EXTS[kind_hint]:
            raise EngineError("kind_mismatch", f"a '{ext or 'no extension'}' file cannot be imported as {kind_hint}; "
                                               f"{kind_hint} files are {', '.join(sorted(KIND_EXTS[kind_hint]))}")
        return kind_hint
    if inferred is None:
        allowed = sorted(set().union(*KIND_EXTS.values()))
        raise EngineError("unsupported_kind", f"cannot import '{ext or 'no extension'}' files; supported: {', '.join(allowed)}")
    return inferred


def _validate_content(path: Path, kind: str) -> dict[str, Any]:
    """Proves the bytes are what the extension claims (so an arbitrary file
    renamed to .png or .lrc cannot be pulled into the library and served)."""
    size = path.stat().st_size
    info: dict[str, Any] = {}
    if kind == "image":
        if size > MAX_IMAGE_BYTES:
            raise EngineError("too_large", f"images are limited to {MAX_IMAGE_BYTES // (1024 * 1024)} MB")
        try:
            with Image.open(path) as img:
                if img.width * img.height > MAX_IMAGE_PIXELS:
                    raise EngineError("too_large", f"image is {img.width}x{img.height}; the limit is {MAX_IMAGE_PIXELS // 1_000_000} megapixels")
                img.verify()
            with Image.open(path) as img:
                info["format"] = (img.format or "").lower()
                img = ImageOps.exif_transpose(img)
                info["width"], info["height"] = img.size
        except EngineError:
            raise
        except Exception:
            raise EngineError("invalid_image", f"{path.name} is not a readable image") from None
    elif kind in ("audio", "video"):
        if size > MAX_MEDIA_BYTES:
            raise EngineError("too_large", "audio and video files are limited to 2 GB")
        duration = audio_mod.probe_duration_s(path)
        if not duration:
            raise EngineError(f"invalid_{kind}", f"{path.name} is not a readable {kind} file (ffmpeg could not read a duration)")
        info["duration_s"] = duration
    elif kind == "lyrics":
        if size > MAX_LYRICS_BYTES:
            raise EngineError("too_large", "lyrics files are limited to 512 KB")
        try:
            text = path.read_bytes().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise EngineError("invalid_lyrics", f"{path.name} is not UTF-8 text") from None
        if "\x00" in text:
            raise EngineError("invalid_lyrics", f"{path.name} is not a text file")
        info["text"] = text
    elif kind == "font":
        if size > MAX_FONT_BYTES:
            raise EngineError("too_large", "fonts are limited to 20 MB")
        try:
            from PIL import ImageFont

            ImageFont.truetype(str(path), 20)
        except Exception:
            raise EngineError("invalid_font", f"{path.name} is not a TrueType/OpenType font") from None
    return info


_MIME = {"image": None, "audio": None, "video": None, "lyrics": "text/plain; charset=utf-8", "font": None}
_EXIF_ORIENTATION = 0x0112


def _bake_exif_orientation(path: Path) -> None:
    """A phone photo stored sideways with an EXIF "rotate me" flag is
    rewritten upright (same format), so every consumer - designs, ffmpeg
    clips, ComfyUI uploads - sees it the way the user does, not only the
    thumbnails."""
    with Image.open(path) as img:
        orientation = img.getexif().get(_EXIF_ORIENTATION, 1)
        if orientation in (None, 1):
            return
        fmt = (img.format or "PNG").upper()
        upright = ImageOps.exif_transpose(img)
        upright.load()
    if fmt == "MPO":
        fmt = "JPEG"
    save_kwargs: dict[str, Any] = {}
    if fmt == "JPEG":
        save_kwargs = {"quality": 95, "subsampling": 0}
        if upright.mode not in ("RGB", "L", "CMYK"):
            upright = upright.convert("RGB")
    exif = upright.getexif()
    if exif:
        exif[_EXIF_ORIENTATION] = 1
        save_kwargs["exif"] = exif.tobytes()
    tmp = path.with_name(path.name + ".tmp")
    upright.save(tmp, format=fmt, **save_kwargs)
    tmp.replace(path)


def import_asset(store: Store, project_id: str, source_path: Path, kind_hint: Optional[str] = None,
                 original_name: Optional[str] = None, recipe: Optional[dict[str, Any]] = None,
                 tags: Optional[list[str]] = None, source: str = "import") -> dict[str, Any]:
    """Copy an already-authorised local file (see resolve_import_path) or a
    finished upload into the library. `recipe`/`tags`/`source` let a
    pipeline that fetched the file itself (stock footage, a mixed
    soundtrack) record where it came from."""
    store.get_project(project_id)
    name = Path(original_name or source_path.name).name
    ext = Path(name).suffix.lower()
    kind = _detect_kind(ext, kind_hint)
    info = _validate_content(source_path, kind)

    asset_id = new_id("a")
    stored_ext = ".lrc" if kind == "lyrics" else ext
    dest = store.path_for_asset_file(asset_id, stored_ext)
    dest.parent.mkdir(parents=True, exist_ok=True)
    thumb = store.path_for_thumb(asset_id)
    try:
        if kind == "lyrics":
            dest.write_text(info["text"].replace("\r\n", "\n"), encoding="utf-8")
        else:
            shutil.copyfile(source_path, dest)

        thumb_path = None
        mime = _MIME.get(kind) or mimetypes.guess_type(f"x{ext}")[0] or "application/octet-stream"
        if kind == "image":
            _bake_exif_orientation(dest)
            make_thumbnail(dest, thumb)
            thumb_path = _rel(store, thumb)
            mime = Image.MIME.get((info.get("format") or "").upper(), mime)
        elif kind == "video":
            thumb_path = _video_thumbnail(dest, thumb)
            info["width"], info["height"] = _probe_video_size(dest)
        elif kind == "audio":
            mime = {".mp3": "audio/mpeg", ".wav": "audio/wav", ".flac": "audio/flac", ".ogg": "audio/ogg", ".m4a": "audio/mp4"}.get(ext, mime)

        asset = store.create_asset(
            project_id=project_id, kind=kind, file_path=_rel(store, dest), mime=mime,
            width=info.get("width"), height=info.get("height"), duration_s=info.get("duration_s"), thumb_path=thumb_path,
            source=source, asset_id=asset_id, name=name, recipe=recipe, tags=tags,
        )
    except BaseException:
        # no orphaned assets/<id>.* (or its thumbnail) for an import that failed
        dest.unlink(missing_ok=True)
        thumb.unlink(missing_ok=True)
        thumb.with_suffix(".jpg").unlink(missing_ok=True)
        raise
    if kind == "audio":
        try:
            samples = audio_mod.decode_to_mono(dest)
            store.set_asset_media(asset_id, waveform=audio_mod.waveform_peaks(samples))
            asset = store.get_asset(asset_id)
        except audio_mod.DecodeError:
            pass
    return asset


def create_lyrics(store: Store, project_id: str, text: str, name: Optional[str] = None,
                  recipe: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    store.get_project(project_id)
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_LYRICS_BYTES:
        raise EngineError("bad_lyrics", "lyrics must be text of at most 512 KB")
    asset_id = new_id("a")
    dest = store.path_for_asset_file(asset_id, ".lrc")
    dest.write_text(text.replace("\r\n", "\n"), encoding="utf-8")
    return store.create_asset(project_id=project_id, kind="lyrics", file_path=_rel(store, dest),
                              mime="text/plain; charset=utf-8", source="derived", asset_id=asset_id,
                              name=(name or "Lyrics")[:120], recipe=recipe)


def save_lyrics(store: Store, asset_id: str, text: str) -> dict[str, Any]:
    asset = store.get_asset(asset_id)
    if asset["kind"] != "lyrics":
        raise EngineError("not_lyrics", f"asset {asset_id} is {asset['kind']}; only lyrics assets can be edited as text")
    if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_LYRICS_BYTES:
        raise EngineError("bad_lyrics", "lyrics must be text of at most 512 KB")
    (store.data_dir / asset["file_path"]).write_text(text.replace("\r\n", "\n"), encoding="utf-8")
    return {"asset_id": asset_id, "lines": audio_mod.parse_lrc(text), "lrc": text}


def read_lyrics(store: Store, asset_id: str) -> dict[str, Any]:
    asset = store.get_asset(asset_id)
    if asset["kind"] != "lyrics":
        raise EngineError("not_lyrics", f"asset {asset_id} is {asset['kind']}, not lyrics")
    text = (store.data_dir / asset["file_path"]).read_text(encoding="utf-8")
    sung, sections = audio_mod.lrc_sections(audio_mod.parse_lrc(text), float("inf"))
    for sec in sections:
        if sec["end_s"] == float("inf"):
            sec["end_s"] = None  # "until the end of the song" - resolved against the song's duration
    from .lyrics_sync import stored_timing

    explicit = stored_timing(asset, text)
    if explicit:
        sung = [row for row in explicit['lines'] if row.get('time_s') is not None]
    return {"asset_id": asset_id, "text": text, "lines": sung, "sections": sections,
            **({'text_timing': explicit} if explicit else {})}


def time_lyrics(store: Store, project_id: str, song_asset_id: str, lyrics: str, name: Optional[str] = None) -> dict[str, Any]:
    """`studio_time_lyrics`: a first-pass LRC for `lyrics` (with `[Section]`
    tags) timed to the song's bars (see `audio.time_lyrics`), saved as a
    lyrics asset whose section markers the auto-cut follows."""
    store.get_project(project_id)
    song = store.get_asset(song_asset_id)
    if song["kind"] != "audio":
        raise EngineError("not_audio", f"song_asset_id {song_asset_id} is {song['kind']}, not audio")
    if not isinstance(lyrics, str) or not lyrics.strip():
        raise EngineError("empty_lyrics", "lyrics are empty; paste them with [Verse]/[Chorus] section tags")
    analysis = analyze_audio(store, song_asset_id)
    bpm = ((song.get("recipe") or {}).get("params") or {}).get("bpm")
    try:
        timed = audio_mod.time_lyrics(lyrics, analysis, bpm=bpm)
    except ValueError as exc:
        raise EngineError("bad_lyrics", str(exc)) from None
    asset = create_lyrics(store, project_id, timed["lrc"], name or f"{song.get('name') or 'Song'} - timed lyrics",
                          recipe={"operation": "time_lyrics", "backend": "local", "input_asset_ids": [song_asset_id],
                                  "derived_from": song_asset_id, "method": "section tags + bar grid",
                                  "created_at": now_iso()})
    return {"id": asset["id"], "lines": len(timed["lines"]), "sections": timed["sections"],
            "note": "estimated from the lyrics' [Section] tags and the song's bars, not from the vocals: "
                    "re-time by ear in Audio > Lyrics timing before a final render"}


# --------------------------------------------------------------- design --

def _asset_resolver(store: Store):
    def resolve(asset_id: Optional[str]) -> Optional[Path]:
        if not asset_id or not isinstance(asset_id, str):
            return None
        try:
            asset = store.get_asset(asset_id)
        except NotFound:
            return None
        if asset["kind"] != "image":
            return None
        return store.data_dir / asset["file_path"]
    return resolve


def _check_design_fields(store: Store, template: str, fields: dict[str, Any]) -> dict[str, Any]:
    spec = design_templates.TEMPLATE_FIELDS.get(template)
    if spec is None:
        raise EngineError("unknown_template",
                          f"unknown design template '{template}'; use one of {', '.join(design_templates.TEMPLATE_FIELDS)}")
    if not isinstance(fields, dict):
        raise EngineError("bad_fields", "fields must be an object")
    clean = {}
    internal = {"holo_seed", "monogram"}
    for key, value in fields.items():
        if key not in spec and key not in internal:
            raise EngineError("unknown_field", f"template '{template}' has no field '{key}'. Fields: {design_templates.fields_hint(template)}")
        if value is None or value == "":
            continue
        ftype = spec.get(key, ("text",))[0]
        if ftype == "image":
            try:
                asset = store.get_asset(str(value))
            except NotFound:
                raise EngineError("unknown_asset", f"field '{key}': asset '{value}' does not exist") from None
            if asset["kind"] != "image":
                raise EngineError("not_an_image", f"field '{key}': asset {value} is {asset['kind']}, not an image")
        elif ftype == "colour":
            try:
                design._hex(value)
            except design.DesignError as exc:
                raise EngineError("bad_colour", f"field '{key}': {exc}") from None
        else:
            if isinstance(value, (list, tuple)):  # e.g. tracks as a list: one per line
                value = "\n".join(str(v) for v in value)
            value = str(value)[:2000]
        clean[key] = value
    missing = [f for f, (_, required, _) in spec.items() if required and f not in clean and f not in ("image", "cover_image")]
    if missing:
        raise EngineError("missing_fields", f"template '{template}' needs: {', '.join(missing)}. Fields: {design_templates.fields_hint(template)}")
    return clean


def render_design(store: Store, project_id: str, template: str, fields: dict[str, Any], variant: Optional[str] = None,
                  print_mode: bool = False) -> dict[str, Any]:
    store.get_project(project_id)
    fields = _check_design_fields(store, template, fields)
    try:
        layout = design_templates.get_layout(template, variant)
    except ValueError as exc:
        raise EngineError("bad_variant", str(exc)) from None
    started = time.monotonic()
    img = design.render_layout(layout, fields, _asset_resolver(store))
    data = design.image_bytes(img, print_mode=print_mode)
    asset_id = new_id("a")
    dest = store.path_for_asset_file(asset_id, ".png")
    dest.write_bytes(data)
    make_thumbnail(dest, store.path_for_thumb(asset_id))
    with Image.open(dest) as out:
        width, height = out.size
    input_ids = [v for k, v in fields.items() if design_templates.TEMPLATE_FIELDS[template].get(k, ("text",))[0] == "image"]
    recipe = {"operation": "design", "template": template, "variant": variant, "fields": fields, "print": print_mode,
              "input_asset_ids": input_ids, "elapsed_s": round(time.monotonic() - started, 2), "created_at": now_iso()}
    title = fields.get("member_name") or fields.get("title") or fields.get("quote") or fields.get("group_name") or template
    return store.create_asset(
        project_id=project_id, kind="image", file_path=_rel(store, dest), mime="image/png", width=width, height=height,
        thumb_path=_rel(store, store.path_for_thumb(asset_id)), source="rendered", recipe=recipe, asset_id=asset_id,
        name=_clip(f"{template.replace('_', ' ')} - {title}", 80), tags=[template],
    )


def preview_design(store: Store, template: str, fields: dict[str, Any], variant: Optional[str] = None, max_side: int = 720) -> bytes:
    """Reduced-size JPEG of a layout for the Designer's live preview. Nothing
    is stored."""
    fields = _check_design_fields(store, template, {k: v for k, v in (fields or {}).items() if v not in (None, "")} or {})
    layout = design_templates.get_layout(template, variant)
    scale = min(1.0, max_side / max(layout["width"], layout["height"]))
    img = design.render_layout(_scale_layout(layout, scale), fields, _asset_resolver(store))
    bg = Image.new("RGB", img.size, (18, 14, 22))
    bg.paste(img, mask=img.split()[3])
    buf = io.BytesIO()
    bg.save(buf, format="JPEG", quality=86)
    return buf.getvalue()


def _scale_layout(layout: dict[str, Any], s: float) -> dict[str, Any]:
    if s >= 0.999:
        return layout
    out = json.loads(json.dumps(layout))
    out["width"] = max(1, int(layout["width"] * s))
    out["height"] = max(1, int(layout["height"] * s))
    if out.get("radius"):
        out["radius"] = max(1, int(out["radius"] * s))
    for layer in out["layers"]:
        for key in ("x", "y", "w", "h", "size", "radius", "width", "inset"):
            if isinstance(layer.get(key), (int, float)) and not isinstance(layer.get(key), bool):
                layer[key] = max(1, int(layer[key] * s)) if layer[key] else 0
        if isinstance(layer.get("shadow"), dict):
            layer["shadow"] = {**layer["shadow"], "dx": int(layer["shadow"].get("dx", 0) * s), "dy": int(layer["shadow"].get("dy", 4) * s)}
    return out


def contact_sheet(image_paths: list[Path], cols: int = 3, cell: int = 320, labels: Optional[list[str]] = None) -> Image.Image:
    cols = max(1, min(cols, len(image_paths) or 1))
    rows = (len(image_paths) + cols - 1) // cols
    label_h = 26 if labels else 0
    sheet = Image.new("RGB", (cols * cell, rows * (cell + label_h)), (18, 14, 22))
    draw = ImageDraw.Draw(sheet)
    for i, path in enumerate(image_paths):
        with Image.open(path) as img:
            img = img.convert("RGBA")
            img.thumbnail((cell - 16, cell - 16))
            x = (i % cols) * cell + (cell - img.width) // 2
            y = (i // cols) * (cell + label_h) + (cell - img.height) // 2
            flat = Image.new("RGB", img.size, (18, 14, 22))
            flat.paste(img, mask=img.split()[3])
            sheet.paste(flat, (x, y))
        if labels:
            lx = (i % cols) * cell + 8
            ly = (i // cols) * (cell + label_h) + cell - 2
            draw.text((lx, ly), labels[i][:40], fill=(235, 225, 240), font=design.get_font("space-grotesk", 16))
    return sheet


def _save_sheet(store: Store, project_id: str, sheet: Image.Image, recipe: dict[str, Any], name: str) -> dict[str, Any]:
    sheet_id = new_id("a")
    path = store.path_for_asset_file(sheet_id, ".png")
    sheet.save(path, format="PNG")
    make_thumbnail(path, store.path_for_thumb(sheet_id))
    return store.create_asset(
        project_id=project_id, kind="image", file_path=_rel(store, path), mime="image/png", width=sheet.width,
        height=sheet.height, thumb_path=_rel(store, store.path_for_thumb(sheet_id)), source="rendered", recipe=recipe,
        asset_id=sheet_id, name=name, tags=["contact_sheet"],
    )


def _best_image_for(store: Store, project_id: str, char: dict[str, Any]) -> Optional[str]:
    """The member's canonical reference, else their best-rated generated
    image that mentions them, else None."""
    if char.get("canonical_asset_id"):
        return char["canonical_asset_id"]
    for ref in char.get("reference_asset_ids") or []:
        return ref
    candidates = store.list_assets(project_id=project_id, kind="image", query=char["name"], limit=30,
                                   exclude_sources=("rendered",))["items"]
    if candidates:
        return sorted(candidates, key=lambda a: (-(a.get("rating") or 0), a["created_at"]))[0]["id"]
    return None


def photocard_set(store: Store, project_id: str, group_id: str, template_front: str = "photocard_front",
                  template_back: str = "photocard_back", image_asset_ids: Optional[dict[str, str]] = None) -> dict[str, Any]:
    group = store.get_group(group_id)
    if group["project_id"] != project_id:
        raise EngineError("wrong_project", f"group {group_id} belongs to another project")
    if not group["member_ids"]:
        raise EngineError("empty_group", f"group '{group['name']}' has no members; add member_ids with studio_cast")
    image_asset_ids = image_asset_ids or {}
    monogram = "".join(w[0] for w in group["name"].split()[:3]).upper()
    fronts, backs, skipped = [], [], []
    total = len(group["member_ids"])
    for idx, member_id in enumerate(group["member_ids"], start=1):
        char = store.get_character(member_id)
        image_id = image_asset_ids.get(member_id) or _best_image_for(store, project_id, char)
        if not image_id:
            skipped.append(char["name"])
            continue
        accent = (char.get("palette") or group.get("colours") or ["#ff4d8d"])[0]
        front_fields = {"image": image_id, "member_name": char["name"], "role": char.get("role") or "",
                        "group_name": group["name"], "accent": accent}
        back_fields = {"member_name": char["name"], "group_name": group["name"],
                       "message": (char.get("bio") or f"Thank you for loving {group['name']}.")[:160],
                       "serial": f"No. {idx:03d}/{max(total, 1):03d}", "accent": accent}
        if group.get("logo_asset_id"):
            back_fields["group_logo"] = group["logo_asset_id"]
        else:
            back_fields["monogram"] = monogram
        fronts.append(render_design(store, project_id, template_front,
                                    {k: v for k, v in front_fields.items() if k in design_templates.TEMPLATE_FIELDS.get(template_front, {})}))
        backs.append(render_design(store, project_id, template_back,
                                   {k: v for k, v in back_fields.items()
                                    if k in design_templates.TEMPLATE_FIELDS.get(template_back, {}) or k == "monogram"}))
    if not fronts:
        raise EngineError(
            "no_reference_images",
            "no group member has a canonical reference image or a generated image mentioning them; "
            "generate one per member (e.g. studio_generate_image with '@Name portrait'), set canonical_asset_id, "
            "or pass image_asset_ids {character_id: asset_id}",
        )
    ordered = [a for pair in zip(fronts, backs) for a in pair]
    sheet = contact_sheet([store.data_dir / a["file_path"] for a in ordered], cols=min(4, len(ordered)), cell=360,
                          labels=[a["name"] or "" for a in ordered])
    sheet_asset = _save_sheet(store, project_id, sheet,
                              {"operation": "photocard_set", "group_id": group_id, "input_asset_ids": [a["id"] for a in ordered],
                               "created_at": now_iso()}, f"{group['name']} photocard set")
    result = {"asset_ids": [a["id"] for a in ordered], "front_ids": [a["id"] for a in fronts],
              "back_ids": [a["id"] for a in backs], "contact_sheet_id": sheet_asset["id"]}
    if skipped:
        result["skipped_members"] = skipped
        result["note"] = f"no image for {', '.join(skipped)}; generate one and run again"
    return result


def photocard_set_looks(store: Store, project_id: str, character_id: str, cards: list[dict[str, Any]],
                        template_front: str = "photocard_front", template_back: str = "photocard_back",
                        set_name: Optional[str] = None) -> dict[str, Any]:
    """A solo artist's set: one character in several looks (each card its
    own photo, role line, back message and accent), numbered "No. 001/005",
    plus one contact sheet (front and back side by side per card) - the
    shape `photocard_set` gives a group, for a single member."""
    char = store.get_character(character_id)
    if char["project_id"] != project_id:
        raise EngineError("wrong_project", f"character {character_id} belongs to another project")
    if not isinstance(cards, list) or not 1 <= len(cards) <= 12:
        raise EngineError("bad_cards", "cards must be a list of 1-12 {image_asset_id, role, message, accent}")
    total = len(cards)
    label = set_name or char["name"]
    fronts, backs = [], []
    for idx, card in enumerate(cards, start=1):
        if not isinstance(card, dict) or not card.get("image_asset_id"):
            raise EngineError("bad_cards", f"card {idx} needs an image_asset_id")
        accent = card.get("accent") or (char.get("palette") or ["#ff4d8d"])[0]
        front_fields = {"image": card["image_asset_id"], "member_name": char["name"], "role": card.get("role") or char.get("role") or "",
                        "group_name": label, "accent": accent}
        back_fields = {"member_name": char["name"], "group_name": label, "accent": accent,
                       "message": str(card.get("message") or char.get("bio") or "")[:160],
                       "serial": card.get("serial") or f"No. {idx:03d}/{total:03d}",
                       "monogram": char["name"][:1].upper()}
        fronts.append(render_design(store, project_id, template_front,
                                    {k: v for k, v in front_fields.items() if k in design_templates.TEMPLATE_FIELDS.get(template_front, {})}))
        backs.append(render_design(store, project_id, template_back,
                                   {k: v for k, v in back_fields.items()
                                    if k in design_templates.TEMPLATE_FIELDS.get(template_back, {}) or k == "monogram"}))
    ordered = [a for pair in zip(fronts, backs) for a in pair]
    sheet = contact_sheet([store.data_dir / a["file_path"] for a in ordered], cols=min(4, len(ordered)), cell=360,
                          labels=[f"{i // 2 + 1:02d} {'front' if i % 2 == 0 else 'back'}" for i in range(len(ordered))])
    sheet_asset = _save_sheet(store, project_id, sheet,
                              {"operation": "photocard_set", "character_id": character_id,
                               "input_asset_ids": [a["id"] for a in ordered], "created_at": now_iso()},
                              f"{label} photocard set")
    return {"asset_ids": [a["id"] for a in ordered], "front_ids": [a["id"] for a in fronts],
            "back_ids": [a["id"] for a in backs], "contact_sheet_id": sheet_asset["id"]}


# ---------------------------------------------------------------- audio --

def analyze_audio(store: Store, asset_id: str, force: bool = False) -> dict[str, Any]:
    asset = store.get_asset(asset_id)
    if asset["kind"] not in ("audio", "video"):
        raise EngineError("not_audio", f"asset {asset_id} is {asset['kind']}; analysis needs an audio (or video) asset")
    if asset.get("analysis") and not force and asset["analysis"].get("version") == ANALYSIS_VERSION:
        return asset["analysis"]
    path = store.data_dir / asset["file_path"]
    try:
        samples = audio_mod.decode_to_mono(path, max_duration_s=ANALYSIS_MAX_S)
    except audio_mod.DecodeError as exc:
        raise EngineError("decode_failed", f"could not decode {asset.get('name') or asset_id}: {exc}") from None
    result = audio_mod.analyze_samples(samples)
    result["version"] = ANALYSIS_VERSION
    duration_s = result["duration_s"]
    if duration_s >= ANALYSIS_MAX_S - 0.1:
        # the decode stopped at the analysis cap: the analysis covers the
        # first ANALYSIS_MAX_S seconds, but the asset keeps its real length
        probed = asset.get("duration_s") or audio_mod.probe_duration_s(path)
        if probed and probed > duration_s:
            duration_s = probed
            result["analyzed_s"] = result["duration_s"]
    store.set_asset_media(asset_id, waveform=audio_mod.waveform_peaks(samples), analysis=result, duration_s=duration_s)
    return result


ANALYSIS_VERSION = 2
ANALYSIS_MAX_S = 1200.0  # decode cap for beat/section analysis (memory bound)


def analysis_view(asset_id: str, analysis: dict[str, Any], max_beats: int = 32) -> dict[str, Any]:
    beats = analysis.get("beat_times") or []
    downs = analysis.get("downbeats") or []
    return {
        "asset_id": asset_id, "duration_s": analysis.get("duration_s"), "tempo_bpm": analysis.get("tempo_bpm"),
        "beat_count": len(beats), "beat_times": beats[:max_beats], "beats_truncated": len(beats) > max_beats,
        "downbeats": downs[: max_beats // 4], "sections": analysis.get("sections") or [], "notes": analysis.get("notes"),
    }


def _studio_tts_engines(store: Store, backend: Backend, engine_id: Optional[str]) -> list[Any]:
    """The voice studio's TTS engines (the same list `voice_speak` uses).
    ComfyUI's node list is only fetched for a ComfyUI-hosted engine."""
    from . import voice_engines as ve

    object_info = None
    if engine_id and "comfy" in engine_id.lower():
        try:
            object_info = _object_info(backend)
        except Exception:  # noqa: BLE001 - unreachable ComfyUI: that engine reports not installed
            object_info = None
    return ve.default_tts_engines(voices_dir=store.data_dir / "voices", object_info=object_info)


def _studio_voice_line(store: Store, backend: Backend, voice_cfg: dict[str, Any], text: str) -> tuple[bytes, str]:
    """A character voice {"backend": "studio", "voice_id": "<library voice>",
    "preset"?, "speed"?}: synthesized with that saved voice's own engine
    and sample, like `voice_speak`. Provider reads "studio:<engine>"."""
    from . import voice_lab

    voice_id = voice_cfg.get("voice_id")
    if not voice_id:
        raise EngineError("voice_required", "a studio voice needs voice_id (a saved library voice, see voice_list)")
    library_voice = store.get_studio_voice(voice_id)
    spec = {k: voice_cfg[k] for k in ("voice_id", "engine_id", "preset", "speed", "pitch", "style", "language")
            if voice_cfg.get(k) is not None}
    engines = _studio_tts_engines(store, backend, spec.get("engine_id") or library_voice.get("engine_id"))
    try:
        wav, engine_id = voice_lab.synthesize_with_spec(store, engines, spec, text)
    except voice_lab.VoiceLabError as exc:
        raise EngineError(exc.code, str(exc)) from None
    return wav, f"studio:{engine_id}"


def voice_line(store: Store, backend: Backend, project_id: str, text: str, character_id: Optional[str] = None,
               voice_override: Optional[str] = None, speed: Optional[float] = None) -> dict[str, Any]:
    store.get_project(project_id)
    if not isinstance(text, str) or not text.strip():
        raise EngineError("empty_text", "give the line to speak")
    if len(text) > 1500:
        raise EngineError("text_too_long", "a voice line is limited to 1500 characters; split longer text")
    voice_cfg: dict[str, Any] = {}
    char_name = None
    if character_id:
        char = store.get_character(character_id)
        char_name = char["name"]
        voice_cfg = dict(char.get("voice") or {})
    if voice_override:
        voice_cfg["voice_id"] = voice_override
        # a library voice id ("voice_...") speaks through the voice studio;
        # anything else is a curated Piper voice id
        if voice_override.startswith("voice_"):
            voice_cfg["backend"] = "studio"
        elif voice_cfg.get("backend") == "studio":
            voice_cfg["backend"] = "piper"
        voice_cfg.setdefault("backend", "piper")
    if speed:
        if not 0.5 <= float(speed) <= 2.0:
            raise EngineError("bad_speed", "speed must be between 0.5 and 2.0")
        voice_cfg["speed"] = float(speed)
    voices_dir = store.data_dir / "voices"
    if voice_cfg.get("backend") == "studio":
        wav_bytes, provider = _studio_voice_line(store, backend, voice_cfg, text.strip())
    else:
        try:
            wav_bytes, provider = voices_mod.synthesize(backend, voices_dir, text.strip(), voice_cfg,
                                                          voice_provider=getattr(store, "voice_provider", None))
        except voices_mod.VoiceError as exc:
            raise EngineError(exc.code, str(exc)) from None
    asset_id = new_id("a")
    dest = store.path_for_asset_file(asset_id, ".wav")
    dest.write_bytes(wav_bytes)
    duration_s = audio_mod.probe_duration_s(dest)
    recipe = {"operation": "voice", "provider": provider, "text": text, "voice": voice_cfg, "character_id": character_id,
              "created_at": now_iso()}
    asset = store.create_asset(
        project_id=project_id, kind="audio", file_path=_rel(store, dest), mime="audio/wav",
        duration_s=duration_s, source="generated", recipe=recipe, asset_id=asset_id,
        name=_clip(f"{char_name + ': ' if char_name else ''}{text.strip()}", 80), tags=["voice"],
    )
    try:
        store.set_asset_media(asset_id, waveform=audio_mod.waveform_peaks(audio_mod.decode_to_mono(dest)))
    except audio_mod.DecodeError:
        pass
    return store.get_asset(asset_id)


# ------------------------------------------------------------- timeline --

def _pool(store: Store, project_id: str, asset_ids: Optional[list[str]], board_id: Optional[str]) -> list[dict[str, Any]]:
    if asset_ids:
        pool = []
        for a in asset_ids:
            asset = store.get_asset(a)
            if asset["project_id"] != project_id:
                raise EngineError("wrong_project", f"asset {a} belongs to another project")
            pool.append(asset)
    elif board_id:
        board = store.get_board(board_id)
        pool = [store.get_asset(item["asset_id"]) for item in board["items"]]
    else:
        # generated/imported pictures and clips; rendered designs (cards,
        # covers, contact sheets) only when asked for explicitly
        pool = [a for a in store.list_assets(project_id=project_id, limit=60, exclude_sources=("rendered",))["items"]
                if a["kind"] in ("image", "video")]
    pool = [a for a in pool if a["kind"] in ("image", "video")]
    if not pool:
        raise EngineError("empty_pool", "no image or video assets to cut; generate or import some, or pass asset_ids / board_id")
    return pool


def timeline_auto(store: Store, project_id: str, song_asset_id: Optional[str], asset_ids: Optional[list[str]],
                  board_id: Optional[str], aspect: str, lyrics_asset_id: Optional[str],
                  options: Optional[dict[str, Any]]) -> dict[str, Any]:
    store.get_project(project_id)
    if not song_asset_id:
        raise EngineError("song_required", "action 'auto' needs song_asset_id (an audio asset)")
    if aspect not in timeline_mod.ASPECTS:
        raise EngineError("bad_aspect", f"aspect must be one of {', '.join(timeline_mod.ASPECTS)}")
    cut = auto_cut(store, project_id, song_asset_id, asset_ids, board_id, lyrics_asset_id, options)
    width, height = timeline_mod.ASPECTS[aspect]
    return store.create_timeline(project_id, name=f"Auto-cut - {cut['song_name']}"[:100], aspect=aspect,
                                 fps=cut["fps"], width=width, height=height, audio_asset_id=song_asset_id, tracks=cut["tracks"])


def auto_cut(store: Store, project_id: str, song_asset_id: str, asset_ids: Optional[list[str]], board_id: Optional[str],
             lyrics_asset_id: Optional[str], options: Optional[dict[str, Any]]) -> dict[str, Any]:
    """The auto-cut itself, without storing a timeline: `{"tracks", "fps",
    "sections", "duration_s", "song_name"}`. The final cut and a
    production's animatic both come from here, so their cut points are the
    same for the same song, lyrics and options."""
    song = store.get_asset(song_asset_id)
    if song["kind"] != "audio":
        raise EngineError("not_audio", f"song_asset_id {song_asset_id} is {song['kind']}, not audio")
    analysis = analyze_audio(store, song_asset_id)
    if float(analysis.get("duration_s") or 0.0) < timeline_mod.MIN_CLIP_S:
        raise EngineError("song_too_short", f"song {song_asset_id} is {float(analysis.get('duration_s') or 0.0):.2f} s long; "
                                            f"an auto-cut needs at least {timeline_mod.MIN_CLIP_S} s of audio")
    pool = _pool(store, project_id, asset_ids, board_id)
    lyrics_lines = None
    sections = analysis["sections"]
    options = dict(options or {})
    target_duration = options.pop("duration_s", None)
    cut_duration = analysis["duration_s"]
    if target_duration is not None:
        target_duration = float(target_duration)
        if not math.isfinite(target_duration) or target_duration <= 0:
            raise EngineError("bad_options", "duration_s must be finite and positive")
        cut_duration = min(cut_duration, target_duration)
    if lyrics_asset_id:
        lyrics = read_lyrics(store, lyrics_asset_id)
        lyrics_lines = lyrics["lines"]
        if not lyrics_lines:
            raise EngineError("lyrics_untimed", "the lyrics have no [mm:ss.xx] timestamps; time them in Audio > Lyrics timing first")
        # timed [Section] markers are the song's real structure (verse,
        # chorus...), which beats energy-based segmentation for cut density
        if lyrics["sections"] and options.get("sections", "auto") != "analysis":
            sections = [dict(sec, end_s=sec["end_s"] if sec["end_s"] is not None else analysis["duration_s"])
                        for sec in lyrics["sections"]]
            if sections[0]["start_s"] > 0:
                sections.insert(0, {"label": "Intro", "kind": "intro", "energy": "low", "start_s": 0.0,
                                    "end_s": sections[0]["start_s"]})
    options.pop("sections", None)
    graphic_shots = options.pop("graphic_shots", None)
    if options.get("section_pools") is not None:
        raw_pools = options["section_pools"]
        if not isinstance(raw_pools, dict) or len(raw_pools) > 40:
            raise EngineError("bad_options", "section_pools must be {section label or kind: [asset ids]}")
        resolved: dict[str, list[dict[str, Any]]] = {}
        for key, ids in raw_pools.items():
            if not isinstance(ids, list) or len(ids) > 200:
                raise EngineError("bad_options", f"section_pools['{key}'] must be a list of asset ids")
            resolved[str(key)] = [a for a in _pool(store, project_id, [str(i) for i in ids], None)] if ids else []
        options["section_pools"] = resolved
    if options.get("pinned_spans") is not None:
        raw_spans = options["pinned_spans"]
        if not isinstance(raw_spans, list) or len(raw_spans) > 80:
            raise EngineError("bad_options", "pinned_spans must be a list of {start_s, end_s, asset_ids}")
        spans = []
        for span in raw_spans:
            ids = span.get("asset_ids") if isinstance(span, dict) else None
            if not isinstance(ids, list) or not ids or len(ids) > 20:
                raise EngineError("bad_options", "each pinned span needs start_s, end_s and 1-20 asset_ids")
            spans.append({"start_s": span.get("start_s"), "end_s": span.get("end_s"),
                          "assets": _pool(store, project_id, [str(i) for i in ids], None),
                          "synced": bool(span.get("synced"))})
        options["pinned_spans"] = spans
    try:
        built = timeline_mod.build_auto_cut(
            cut_duration, analysis["beat_times"], sections, pool,
            options=options, lyrics_lines=lyrics_lines, downbeats=analysis.get("downbeats"),
        )
    except timeline_mod.TimelineError as exc:
        raise EngineError("bad_options", str(exc)) from None
    fps = int((options or {}).get("fps", 30))
    if fps not in (24, 25, 30):
        raise EngineError("bad_fps", "fps must be 24, 25 or 30")
    if graphic_shots:
        try:
            built["tracks"] = timeline_mod.inject_graphics(built["tracks"], graphic_shots, lyrics_lines, analysis["beat_times"],
                                                           cut_duration)
        except (timeline_mod.TimelineError, KeyError, TypeError, ValueError) as exc:
            raise EngineError("bad_graphic", f"the graphic shots did not fit the cut: {exc}") from None
    return {"tracks": built["tracks"], "fps": fps, "sections": sections, "duration_s": cut_duration,
            "song_name": re.sub(r"\.(mp3|wav|flac|ogg|m4a|aac|opus)$", "", song.get("name") or song["id"], flags=re.I)}


def style_card_view(card: dict[str, Any], brief: bool = False, section: Optional[str] = None) -> dict[str, Any]:
    """A style card for the API: the image prompt parts and the graphic fields (palette, motion, signature
    transition, typography, quality, technique, pitfalls) and, for a direction card, its source, licence and fixed sections.
    `brief` leaves out the long texts; `section` gives only that one section of the card (a direction card is long)."""
    out = {"id": card["id"], "name": card["name"], "builtin": bool(card.get("is_builtin")), "quality": int(card.get("quality") or 0),
           "palette": card.get("palette") or [], "signature_transition": card.get("signature_transition"),
           "motion": card.get("motion") or {}, "project_id": card.get("project_id")}
    sections = card.get("sections") or {}
    if sections or card.get("source") or card.get("based_on"):
        meta = card.get("meta") or {}
        out.update(slug=card.get("slug"), source=card.get("source"), category=card.get("category"), name_alt=meta.get("name_alt", ""),
                   line=meta.get("line", ""), uses=meta.get("uses", []), swatches=meta.get("swatches", []), lang=meta.get("lang", "en"),
                   license=card.get("license"), attribution=card.get("attribution"), source_url=card.get("source_url"),
                   based_on=card.get("based_on"), section_names=[k for k in style_cards.SECTION_KEYS if k in sections])
        if card.get("variants"):
            out["variants"] = card["variants"] if not brief else {k: v.get("sections", []) for k, v in card["variants"].items()}
        if meta.get("changes"):
            out["changes"] = meta["changes"]
    if section is not None:
        chosen = sections.get(section)
        if chosen is None:
            raise EngineError("unknown_section", f"this card has no section '{section}'; it has: {', '.join(sections) or 'none'}")
        out["section"] = {"key": section, **chosen}
        return out
    if not brief:
        out.update(technique=card.get("technique") or "", pitfalls=card.get("pitfalls") or "", typography=card.get("typography") or {},
                   prompt_prefix=card.get("prompt_prefix") or "", prompt_suffix=card.get("prompt_suffix") or "",
                   negative=card.get("negative") or "", notes=card.get("notes") or "", defaults=card.get("defaults") or {})
        if sections:
            out["summary"] = (card.get("meta") or {}).get("summary", "")
            out["sections"] = sections
    else:
        out["technique"] = (card.get("technique") or "")[:160]
    return out


def update_timeline(store: Store, timeline_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    tl = store.get_timeline(timeline_id)
    if not isinstance(patch, dict) or not patch:
        raise EngineError("empty_patch", "patch needs at least one of: name, aspect, fps, audio_asset_id, clip_updates, tracks, finishing")
    allowed = {"name", "aspect", "fps", "audio_asset_id", "clip_updates", "tracks", "lyrics_asset_id", "karaoke", "finishing"}
    unknown = set(patch) - allowed
    if unknown:
        raise EngineError("unknown_patch_field", f"unknown patch field(s): {', '.join(sorted(unknown))}; allowed: {', '.join(sorted(allowed))}")
    fields: dict[str, Any] = {}
    tracks = tl["tracks"]
    try:
        if "tracks" in patch:
            tracks = patch["tracks"]
        if "clip_updates" in patch:
            tracks = timeline_mod.apply_clip_updates(tracks, patch["clip_updates"])
        if "lyrics_asset_id" in patch:
            others = [t for t in tracks if t["type"] != "lyrics"]
            if patch["lyrics_asset_id"]:
                lines = read_lyrics(store, patch["lyrics_asset_id"])["lines"]
                duration = sum(c["duration_s"] for c in next(t for t in tracks if t["type"] == "visual")["clips"])
                others.append({"type": "lyrics", "clips": timeline_mod.lyrics_clips_from_lines(lines, duration, bool(patch.get("karaoke")))})
            tracks = others
        elif "karaoke" in patch:
            tracks = [dict(t, clips=[dict(c, karaoke=bool(patch["karaoke"])) for c in t["clips"]]) if t["type"] == "lyrics" else t
                      for t in tracks]

        def lookup(aid: str) -> Optional[dict[str, Any]]:
            try:
                a = store.get_asset(aid)
            except NotFound:
                return None
            return a if a["project_id"] == tl["project_id"] else None

        fields["tracks"] = timeline_mod.normalise_tracks(tracks, lookup)
    except timeline_mod.TimelineError as exc:
        raise EngineError("bad_timeline", str(exc)) from None
    if "name" in patch:
        if not str(patch["name"]).strip():
            raise EngineError("bad_name", "name cannot be empty")
        fields["name"] = str(patch["name"]).strip()[:100]
    if "aspect" in patch:
        if patch["aspect"] not in timeline_mod.ASPECTS:
            raise EngineError("bad_aspect", f"aspect must be one of {', '.join(timeline_mod.ASPECTS)}")
        fields["aspect"] = patch["aspect"]
        fields["width"], fields["height"] = timeline_mod.ASPECTS[patch["aspect"]]
    if "fps" in patch:
        if patch["fps"] not in (24, 25, 30):
            raise EngineError("bad_fps", "fps must be 24, 25 or 30")
        fields["fps"] = patch["fps"]
    if "audio_asset_id" in patch:
        if patch["audio_asset_id"]:
            a = store.get_asset(patch["audio_asset_id"])
            if a["kind"] != "audio":
                raise EngineError("not_audio", "audio_asset_id must be an audio asset")
        fields["audio_asset_id"] = patch["audio_asset_id"] or ""
    if "finishing" in patch:
        try:
            fields["finishing"] = video_mod.validate_finishing(patch["finishing"])
        except video_mod.RenderError as exc:
            raise EngineError("bad_finishing", str(exc)) from None
    return store.update_timeline(timeline_id, **fields)


def render_range(tl: dict[str, Any], value: Any) -> Optional[list[float]]:
    """A render's optional [start_s, end_s], checked against the timeline's
    length before the job is queued (None = the whole edit)."""
    if value is None:
        return None
    visual = next((t for t in tl["tracks"] if t["type"] == "visual"), {"clips": []})
    total = sum(float(c["duration_s"]) for c in visual["clips"])
    try:
        window = video_mod.range_window(value, total)
    except video_mod.RenderError as exc:
        raise EngineError("bad_range", str(exc)) from None
    return [round(window[0], 3), round(window[1], 3)] if window else None


def render_timeline_job(store: Store, backend: Backend, job: dict[str, Any], progress) -> dict[str, Any]:
    params = job["params"]
    timeline_id = params["timeline_id"]
    quality = params.get("quality", "preview")
    tl = store.get_timeline(timeline_id)

    def asset_path_for(asset_id: str) -> Path:
        asset = store.get_asset(asset_id)
        return store.data_dir / asset["file_path"]

    work_dir = store.data_dir / "tmp" / job["id"]
    out_id = new_id("a")
    out_path = store.path_for_asset_file(out_id, ".mp4")
    started = time.monotonic()
    try:
        drums = None
        stem_paths: dict[str, Path] = {}
        if tl.get("audio_asset_id") and ((tl.get("finishing") or {}).get("beat_fx") or {}):
            from . import stems as stems_mod
            stem_paths = {k: store.data_dir / store.get_asset(v)["file_path"]
                          for k, v in stems_mod.existing(store, tl["audio_asset_id"]).items()}
            drums = stem_paths.get("drums")
        result = video_mod.render_timeline(tl, asset_path_for, work_dir, out_path, quality=quality, progress=progress,
                                           should_cancel=getattr(progress, "cancelled", None), beat_audio_path=drums,
                                           stem_paths=stem_paths, time_range=params.get("range"))
    except video_mod.RenderCancelled:
        out_path.unlink(missing_ok=True)
        raise JobCancelled("cancelled") from None
    except video_mod.RenderError as exc:
        out_path.unlink(missing_ok=True)
        raise EngineError("render_failed", str(exc)) from None
    except BaseException:
        out_path.unlink(missing_ok=True)  # a cancel through progress, a database error: no half-written mp4
        raise
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
    thumb = _video_thumbnail(out_path, store.path_for_thumb(out_id))
    recipe = {"operation": "render", "timeline_id": timeline_id, "quality": quality, "timeline_updated_at": tl["updated_at"],
              "elapsed_s": round(time.monotonic() - started, 2), "created_at": now_iso()}
    label = quality
    if result.get("range"):
        recipe["range"] = result["range"]
        label = f"{quality}, {result['range'][0]:g}-{result['range'][1]:g} s"
    if result.get("source_adjustments"):
        recipe["source_adjustments"] = result["source_adjustments"]
    asset = store.create_asset(
        project_id=tl["project_id"], kind="video", file_path=_rel(store, out_path),
        mime="video/mp4", width=result["width"], height=result["height"], duration_s=result["duration_s"],
        thumb_path=thumb, source="rendered", recipe=recipe, asset_id=out_id,
        name=_clip(f"{tl['name']} ({label})", 100), tags=["render", quality],
    )
    return {"asset_id": asset["id"], "asset_ids": [asset["id"]], "duration_s": result["duration_s"]}


# --------------------------------------------------------------- lineage

def get_lineage(store: Store, asset_id: str, depth: int = 3) -> dict[str, Any]:
    """The recipe of an asset plus (compactly) the recipes of its inputs, up
    to `depth` levels, so "how was this card made" answers in one call."""
    asset = store.get_asset(asset_id)
    recipe = asset.get("recipe")
    out: dict[str, Any] = {"asset_id": asset_id, "kind": asset["kind"], "source": asset["source"], "recipe": recipe}
    if receipt := (recipe or {}).get("regional_edit"):
        refs = recipe["input_asset_ids"]
        args = {"asset_id": refs[0], **{key: receipt[key] for key in ("mode", "quad", "clip_polygon", "feather_px")}}
        if receipt["mode"] == "qwen":
            params = recipe["params"]
            args.update(prompt=params["positive_prompt"], steps=params["steps"], seed=params["seed"], reference_asset_ids=refs[1:])
        else:
            args.update(drawing_asset_id=refs[1], rotation=receipt["rotation"], contrast=receipt["contrast"],
                        saturation=receipt["saturation"])
        out["reproduce"] = {"tool": "studio_regional_edit", "args": args}
    elif recipe and recipe.get("backend") == "comfyui":
        out["reproduce"] = {"tool": "studio_edit_image", "args": {"asset_id": asset_id, "operation": "reuse"},
                            "vary": {"asset_id": asset_id, "operation": "vary"}}
    if depth > 0 and recipe:
        inputs = []
        for iid in (recipe.get("input_asset_ids") or [])[:6]:
            try:
                inp = get_lineage(store, iid, depth - 1)
            except NotFound:
                inputs.append({"asset_id": iid, "missing": True})
                continue
            r = inp.get("recipe") or {}
            inputs.append({"asset_id": iid, "source": inp["source"], "operation": r.get("operation"),
                           "template": r.get("template"), "seed": (r.get("params") or {}).get("seed")})
        if inputs:
            out["inputs"] = inputs
    return out


# ------------------------------------------------------------------ show

def _jpeg_under(img: Image.Image, max_bytes: int = SHOW_MAX_BYTES) -> bytes:
    img = img.convert("RGB")
    for quality in (85, 75, 65, 55):
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality)
        if buf.tell() <= max_bytes:
            return buf.getvalue()
    while True:
        img = img.resize((max(64, img.width * 3 // 4), max(64, img.height * 3 // 4)))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=60)
        if buf.tell() <= max_bytes or img.width <= 64:
            return buf.getvalue()


def _flatten(path: Path) -> Image.Image:
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img).convert("RGBA")
    bg = Image.new("RGB", img.size, (18, 14, 22))
    bg.paste(img, mask=img.split()[3])
    return bg


def show_assets(store: Store, asset_ids: list[str], size: int = 768) -> list[dict[str, Any]]:
    """Images for the model: up to 4 separate images, or one labelled contact
    sheet when more are asked for; a video becomes a 3-frame strip, audio a
    waveform picture. Each JPEG stays under ~200 KB."""
    size = max(128, min(int(size), 1024))
    ids = [a.strip() for a in asset_ids if a and a.strip()]
    if not ids:
        raise EngineError("no_assets", "pass one or more asset ids")
    if len(ids) > 24:
        raise EngineError("too_many", "studio_show takes at most 24 asset ids (more would be unreadable in one sheet)")
    assets = [store.get_asset(a) for a in ids]
    pictures: list[tuple[dict[str, Any], Image.Image]] = []
    for asset in assets:
        path = store.data_dir / asset["file_path"]
        if asset["kind"] == "image":
            img = _flatten(path)
        elif asset["kind"] == "video":
            img = _video_frames_sheet(path, asset.get("duration_s") or 1.0, size)
        elif asset["kind"] == "audio":
            img = _waveform_image(asset.get("waveform") or [], size, asset.get("analysis"))
        else:
            img = _text_card(asset, store, size)
        pictures.append((asset, img))
    if len(pictures) > 4:
        tmp_paths = []
        tmp_dir = store.data_dir / "tmp" / f"show_{uuid.uuid4().hex[:8]}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            for i, (_, img) in enumerate(pictures):
                p = tmp_dir / f"{i}.png"
                img.thumbnail((400, 400))
                img.save(p)
                tmp_paths.append(p)
            cols = 4 if len(pictures) > 9 else 3
            cell = max(160, min(320, (size * 2) // cols))
            sheet = contact_sheet(tmp_paths, cols=cols, cell=cell, labels=[f"{a['id'][-8:]} {a['kind']}" for a, _ in pictures])
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        sheet.thumbnail((max(size, 1024), max(size, 1024)))
        return [{"asset_id": ",".join(a["id"] for a, _ in pictures), "kind": "contact_sheet", "mime": "image/jpeg",
                 "bytes": _jpeg_under(sheet), "order": [a["id"] for a, _ in pictures]}]
    out = []
    for asset, img in pictures:
        img.thumbnail((size, size))
        out.append({"asset_id": asset["id"], "kind": asset["kind"], "mime": "image/jpeg", "bytes": _jpeg_under(img)})
    return out


def _text_card(asset: dict[str, Any], store: Store, size: int) -> Image.Image:
    img = Image.new("RGB", (size, size // 2), (18, 14, 22))
    draw = ImageDraw.Draw(img)
    text = asset.get("name") or asset["id"]
    if asset["kind"] == "lyrics":
        try:
            text = (store.data_dir / asset["file_path"]).read_text(encoding="utf-8")[:400]
        except OSError:
            pass
    draw.multiline_text((16, 16), text, fill=(235, 225, 240), font=design.get_font("inter", 18))
    return img


def _video_frames_sheet(path: Path, duration_s: float, size: int) -> Image.Image:
    ffmpeg = ffmpeg_path()
    frames: list[Image.Image] = []
    timestamps = [min(duration_s * f, max(0.0, duration_s - 0.05)) for f in (0.1, 0.5, 0.9)]
    tmp_dir = path.parent.parent / "tmp" / f"frames_{path.stem}_{uuid.uuid4().hex[:6]}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        for i, ts in enumerate(timestamps):
            out = tmp_dir / f"f{i}.jpg"
            if ffmpeg:
                procutil.run([ffmpeg, "-nostdin", "-y", "-loglevel", "error", "-ss", f"{ts:.2f}", "-i", str(path),
                              "-frames:v", "1", str(out)], timeout=60)
            if out.is_file():
                with Image.open(out) as im:
                    frames.append(im.convert("RGB"))
        if not frames:
            return Image.new("RGB", (size, size // 2), (30, 28, 34))
        cell_h = size // 2
        scaled = []
        for f in frames:
            f = f.copy()
            f.thumbnail((size, cell_h))
            scaled.append(f)
        width = sum(f.width for f in scaled) + 8 * (len(scaled) - 1)
        sheet = Image.new("RGB", (width, max(f.height for f in scaled)), (0, 0, 0))
        x = 0
        for f in scaled:
            sheet.paste(f, (x, 0))
            x += f.width + 8
        return sheet
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def _waveform_image(peaks: list[float], width: int, analysis: Optional[dict[str, Any]] = None) -> Image.Image:
    height = max(120, width // 4)
    img = Image.new("RGB", (width, height), (18, 14, 22))
    draw = ImageDraw.Draw(img)
    duration = (analysis or {}).get("duration_s")
    if analysis and duration:
        shades = {"low": (32, 28, 44), "mid": (44, 30, 52), "high": (64, 30, 58)}
        for s in analysis.get("sections") or []:
            x0, x1 = int(s["start_s"] / duration * width), int(s["end_s"] / duration * width)
            draw.rectangle([x0, 0, x1, height], fill=shades.get(s.get("energy"), (40, 30, 50)))
            draw.text((x0 + 4, 4), f"{s['label']} ({s.get('energy')})", fill=(220, 210, 230), font=design.get_font("inter", 12))
    if peaks:
        mid = height // 2
        n = len(peaks)
        for x in range(width):
            v = peaks[min(n - 1, int(x * n / width))]
            h = int(v * (height // 2 - 8))
            draw.line([(x, mid - h), (x, mid + h)], fill=(255, 77, 141))
    if analysis and duration:
        for b in analysis.get("downbeats") or []:
            x = int(b / duration * width)
            draw.line([(x, height - 10), (x, height)], fill=(245, 194, 107))
        bpm = analysis.get("tempo_bpm")
        draw.text((width - 110, height - 26), f"{bpm} BPM" if bpm else "no beat", fill=(245, 194, 107), font=design.get_font("inter", 14))
    return img
