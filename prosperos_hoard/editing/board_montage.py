"""Montages made from another app's board: every shot keeps its key, and each change is a numbered version.

A board (photos, slides, sprite poses) arrives as ordered shots with a duration, an optional caption and an optional
voice file. It becomes an ordinary editable project: pictures on the main track, captions on a title track, voice on an
audio track. The shot keys are kept next to the project, so when the same board comes back with one photo replaced only
that picture changes: the other clips, the times, the captions and whatever was edited by hand stay as they are.

Originals are downloaded by their exact revision and checked against their digest, and stay in this app's data, so an
older version can always be rendered again.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import secrets
import textwrap
import time
import urllib.request
from collections import Counter
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Optional
from urllib.parse import urljoin, urlsplit

from pydantic import BaseModel, Field, model_validator

from . import ffmpeg as ff
from . import media as media_store
from . import projects as project_store
from . import versions
from .errors import LumiereError, NotFound
from .hoard_link import fam_open
from .timeline import Canvas, Clip, Project, TextStyle, Track, Transform, load, new_project
from .util import clip, dumps, ms_to_tc, slug

if TYPE_CHECKING:
    from .jobs import JobCtx
    from .services import Services

CAPTIONS, VOICE = "Subtítulos", "Narración"
TOOLS = ("production_from_board", "import_pose_strip", "apply_style_revision")
WAIT_S = 12.0            # a small board answers "done" in the same call; a longer one answers "pending" and is asked for later
FPS_CHOICES = (24, 25, 30, 50, 60, 100, 120)
SUFFIXES = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif", "image/bmp": ".bmp", "image/tiff": ".tiff",
            "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/wave": ".wav",
            "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac", "audio/flac": ".flac", "audio/ogg": ".ogg"}


class DeliveryError(Exception):
    def __init__(self, code: str, retryable: bool = False):
        super().__init__(code)
        self.code, self.retryable = code, retryable


class Ref(BaseModel):
    uri: str = Field(..., min_length=1, max_length=2048)
    revision: str = Field(..., min_length=1, max_length=200)
    locator: Optional[str] = Field(None, max_length=512)


class Asset(BaseModel):
    file: Ref
    mime: str
    sha256: str = Field(..., pattern=r"^[0-9a-fA-F]{64}$")
    size_bytes: int = Field(..., ge=1)


class Shot(BaseModel):
    key: str = Field(..., min_length=1, max_length=200, description="Stable identity of the shot in its board.")
    source: Ref
    image: Optional[Asset] = Field(None, description="Picture or video of the shot.")
    audio: Optional[Asset] = Field(None, description="Voice of the shot; it starts with it.")
    caption: Optional[str] = Field(None, max_length=2000)
    name: Optional[str] = Field(None, max_length=200)
    duration_ms: int = Field(..., ge=20, le=3_600_000)

    @model_validator(mode="after")
    def _something(self) -> "Shot":
        if not (self.image or self.audio or (self.caption or "").strip()):
            raise ValueError("A shot needs an image, an audio or a caption.")
        return self


class BoardPayload(BaseModel):
    shots: list[Shot] = Field(..., min_length=1, max_length=400)
    frame_rate: float = Field(25, ge=1, le=240)
    style: Optional[Ref] = None
    title: Optional[str] = Field(None, max_length=120, description="Name of the production.")
    narration: Optional[Asset] = Field(None, description="One voice file for the whole production, from the first shot.")
    partial: bool = Field(False, description="Only some shots of the board were sent: they make a production of their own.")

    @model_validator(mode="after")
    def _keys(self) -> "BoardPayload":
        if len({s.key for s in self.shots}) != len(self.shots):
            raise ValueError("Each shot needs a different key.")
        return self


class Sprite(BaseModel):
    key: str = Field(..., min_length=1, max_length=160)
    x: int = Field(..., ge=0)
    y: int = Field(..., ge=0)
    width: int = Field(..., ge=1)
    height: int = Field(..., ge=1)
    duration_ms: int = Field(..., ge=20, le=600_000)


class StripPayload(BaseModel):
    strip: Asset
    frames: list[Sprite] = Field(..., min_length=1, max_length=400)
    target: Optional[Ref] = Field(None, description="Production that receives the poses at its end; without it they make a new one.")
    title: Optional[str] = Field(None, max_length=120)
    loops: int = Field(1, ge=1, le=60, description="How many times the sequence plays.")


class StylePayload(BaseModel):
    target: Ref
    palette: list[str] = Field(..., min_length=1, max_length=24)
    typefaces: list[str] = Field(default_factory=list, max_length=8)
    base_revision: str = Field(..., min_length=1, max_length=200)

    @model_validator(mode="after")
    def _colours(self) -> "StylePayload":
        for colour in self.palette:
            if len(colour) != 7 or colour[0] != "#" or any(c not in "0123456789abcdefABCDEF" for c in colour[1:]):
                raise ValueError("palette takes #RRGGBB colours.")
        return self


class _Envelope(BaseModel):
    v: Literal[1] = 1
    request_id: str = Field(..., min_length=1, max_length=200, description="Key of this delivery: repeating it returns the same result.")
    flow_id: str = Field(..., min_length=1, max_length=200)
    origin: Ref
    scope: dict[str, Any] = Field(default_factory=dict)
    project: Ref


class BoardEnvelope(_Envelope):
    payload: BoardPayload


class StripEnvelope(_Envelope):
    payload: StripPayload


class StyleEnvelope(_Envelope):
    payload: StylePayload


ENVELOPES: dict[str, type[_Envelope]] = {"production_from_board": BoardEnvelope, "import_pose_strip": StripEnvelope,
                                         "apply_style_revision": StyleEnvelope}


def fingerprint(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def failed(request_id: str, code: str, retryable: bool = False) -> dict[str, Any]:
    return {"status": "failed", "request_id": request_id, "code": code, "retryable": retryable}


def relay(svc: "Services", app: str, tool: str, arguments: dict[str, Any], *, timeout: float = 60.0) -> dict[str, Any]:
    answer = svc.family_call(app, tool, arguments, timeout=timeout)
    result = answer.get("result")
    if not answer.get("ok") or not isinstance(result, dict) or result.get("ok") is False:
        raise DeliveryError(f"{app}_unavailable", True)
    return result


# ---------------------------------------------------------------- originals

def _originals(svc: "Services") -> Path:
    folder = svc.config.uploads_dir / "received"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def fetch(svc: "Services", asset: Asset) -> Path:
    """The exact bytes of a registered file, kept by digest. The same original is stored once whatever asks for it."""
    digest = asset.sha256.lower()
    folder = _originals(svc)
    kept = next((p for p in folder.glob(digest + ".*") if p.stat().st_size == asset.size_bytes), None)
    if kept:
        return kept
    parsed = fam_open.parse(asset.file.uri)
    if not parsed or (parsed["app"], parsed["kind"]) != ("atlas", "file"):
        raise DeliveryError("expected_atlas_file")
    found = relay(svc, "atlas", "atlas_file_download", {"file_id": parsed["id"], "revision": asset.file.revision})
    if found.get("state") not in (None, "available") or not found.get("download_url"):
        raise DeliveryError("revision_unavailable")
    base = fam_open.apps(15.0).get("atlas", {}).get("url") or ""      # a busy hub takes seconds to list its apps
    url = urljoin(base.rstrip("/") + "/", found["download_url"])
    if not base or urlsplit(url).netloc != urlsplit(base).netloc:
        raise DeliveryError("atlas_unavailable", True)
    suffix = SUFFIXES.get(asset.mime.lower()) or Path(found.get("filename") or "").suffix.lower()
    if suffix not in ff.MEDIA_EXTENSIONS:
        raise DeliveryError("unsupported_media")
    partial = folder / f".{digest[:16]}-{secrets.token_hex(4)}.part"
    seen, size = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(url, timeout=60) as source, partial.open("xb") as out:
            while block := source.read(1 << 20):
                size += len(block)
                if size > asset.size_bytes:
                    break
                seen.update(block)
                out.write(block)
        if size != asset.size_bytes or seen.hexdigest() != digest:
            raise DeliveryError("revision_unavailable")
        target = folder / (digest + suffix)
        os.replace(partial, target)
        return target
    except OSError as error:
        raise DeliveryError("atlas_unavailable", True) from error
    finally:
        partial.unlink(missing_ok=True)


def adopt(svc: "Services", path: Path, name: str) -> dict[str, Any]:
    """A kept original as library media."""
    try:
        return media_store.import_path(svc, str(path), origin="family", name=name)
    except LumiereError as error:
        raise DeliveryError("unsupported_media") from error


def _keep_bytes(svc: "Services", data: bytes, suffix: str) -> Path:
    target = _originals(svc) / (hashlib.sha256(data).hexdigest() + suffix)
    if not target.exists():
        partial = target.with_name(f".{secrets.token_hex(8)}.part")
        partial.write_bytes(data)
        os.replace(partial, target)
    return target


def _card(svc: "Services", canvas: Canvas) -> dict[str, Any]:
    """The plain picture behind a shot that only has words or voice."""
    from io import BytesIO

    from PIL import Image

    out = BytesIO()
    Image.new("RGB", (canvas.width, canvas.height), canvas.background).save(out, "PNG")
    return adopt(svc, _keep_bytes(svc, out.getvalue(), ".png"), "Fondo")


# ---------------------------------------------------------------- the timeline

def canvas_for(pictures: list[dict[str, Any]], fps: float) -> Canvas:
    """Landscape, square or vertical, as most of the pictures are."""
    def shape(m: dict[str, Any]) -> str:
        ratio = (m.get("width") or 16) / max(1, m.get("height") or 9)
        return "wide" if ratio > 1.15 else "tall" if ratio < 0.87 else "square"

    votes = Counter(shape(m) for m in pictures) or Counter({"wide": 1})
    best = max(votes.values())
    chosen = next((shape(m) for m in pictures if votes[shape(m)] == best), "wide")
    width, height = {"wide": (1920, 1080), "tall": (1080, 1920), "square": (1080, 1080)}[chosen]
    return Canvas(width=width, height=height, fps=fps)


def fps_for(durations: list[int], wanted: float) -> float:
    """The wanted rate when every duration is a whole number of its frames; else the first usual rate where they all are."""
    def exact(fps: float) -> bool:
        return all(abs(ms * fps / 1000 - round(ms * fps / 1000)) < 1e-6 for ms in durations)

    return next((float(fps) for fps in (wanted, *FPS_CHOICES) if exact(fps)), max(60.0, float(wanted)))


def wrap(text: str, canvas: Canvas, size: int) -> str:
    chars = max(12, int(canvas.width * 0.84 / (size * 0.54)))
    lines: list[str] = []
    for part in text.replace("\0", "").splitlines():
        lines += textwrap.wrap(" ".join(part.split()), chars) or []
    return "\n".join(lines)[:4000]


def caption_style(canvas: Canvas) -> TextStyle:
    short = min(canvas.width, canvas.height)
    return TextStyle(size=max(8, round(short * 0.044)), bold=True, outline_width=0, shadow=0, box="#000000A6", position="bottom",
                     margin=round(canvas.height * 0.055), animation="none")


def _fit(media: dict[str, Any], canvas: Canvas, pixels: bool) -> Transform:
    if pixels or not media.get("width") or not media.get("height"):
        return Transform()
    skew = (media["width"] / media["height"]) / (canvas.width / canvas.height)
    return Transform(fit="contain" if 0.97 < skew < 1.03 else "blur")


def _lane(p: Project, kind: str, name: str, role: str) -> Track:
    found = next((t for t in p.tracks if t.kind == kind and t.name == name), None)
    if found is None:
        found = Track(kind=kind, name=name, role=role)
        p.tracks.append(found)
    return found


def _drop(p: Project, clip_id: Optional[str]) -> None:
    for t in p.tracks:
        t.clips[:] = [c for c in t.clips if c.id != clip_id]


def lay_out(svc: "Services", p: Project, shots: list[dict[str, Any]], known: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Put the board on the timeline. ``known`` is what the previous delivery left: only what the board changed since then is
    touched, so a photo replaced by hand, a trim or a moved caption survive the next delivery."""
    main = p.main_track()
    captions, voice = _lane(p, "text", CAPTIONS, "titles"), _lane(p, "audio", VOICE, "voice")
    where = {c.id: c for _, c in p.all_clips()}
    before = {e["key"]: e for e in known if e["clip"] in where}
    keys = [s["key"] for s in shots]
    removed = [e["key"] for e in known if e["key"] in before and e["key"] not in keys]
    entries, changed, added, trimmed = [], [], [], []
    size = caption_style(p.canvas).size

    for number, shot in enumerate(shots, 1):
        old = before.get(shot["key"])
        picture = shot["media"]
        is_still = picture["kind"] == "image"
        label = clip(f"{number:02} · {shot['name'] or picture['name']}", 120)
        what = []
        if old is None:
            c = Clip(media=picture["id"], src_out=shot["duration_ms"], mute=bool(shot["audio"]), label=label,
                     transform=_fit(picture, p.canvas, shot["pixels"]))
            main.clips.append(c)
            added.append(shot["key"])
            old = {"caption": "", "audio_media": None, "caption_clip": None, "audio_clip": None}
            length = shot["duration_ms"]
        else:
            c = where[old["clip"]]
            length = c.duration
            if shot["duration_ms"] != old["duration_ms"]:
                c.speed_keys, c.src_out = [], c.src_in + round(shot["duration_ms"] * c.speed)
                what.append("duration")
            if picture["id"] != old["media"]:
                span = c.src_out - c.src_in
                c.media, c.type, c.reframe, c.label = picture["id"], "media", None, label
                c.src_in, c.src_out = 0, span   # a still or a shorter video holds its last picture: the shot keeps its time
                if is_still:
                    c.speed_keys = []
                if c.transform.fit in ("contain", "blur"):
                    c.transform = c.transform.model_copy(update={"fit": _fit(picture, p.canvas, shot["pixels"]).fit})
                what.append("picture")
        title = where.get(old["caption_clip"])
        text = wrap(shot["caption"], p.canvas, title.style.size if title and title.style else size)
        if shot["caption"] != old["caption"]:
            what.append("caption")
            if title and text:
                title.text = text
            elif title:
                _drop(p, title.id)
                title = None
            elif text:
                title = Clip(type="text", length=shot["duration_ms"], text=text, style=caption_style(p.canvas), label=clip(f"{number:02}", 120))
                captions.clips.append(title)
        if title and "duration" in what and title.length == length:
            title.length = shot["duration_ms"]
        sound = where.get(old["audio_clip"])
        spoken = shot["audio"]["id"] if shot["audio"] else None
        if spoken != old["audio_media"]:
            what.append("voice")
            _drop(p, old["audio_clip"])
            sound = None
            if shot["audio"]:
                sound = Clip(media=spoken, src_out=max(40, min(shot["audio"]["duration_ms"], c.duration)), label=label)
                voice.clips.append(sound)
                c.mute = True
        if sound and shot["audio"] and shot["audio"]["duration_ms"] > c.duration + 40:
            sound.src_out, sound.audio_fade_out = sound.src_in + c.duration, 120
            trimmed.append(shot["key"])
        if what and shot["key"] not in added:
            changed.append({"key": shot["key"], "position": number, "what": what})
        entries.append({"key": shot["key"], "clip": c.id, "caption_clip": title.id if title else None, "audio_clip": sound.id if sound else None,
                        "duration_ms": shot["duration_ms"], "caption": shot["caption"], "media": picture["id"], "audio_media": spoken,
                        "source": shot["source"], "image": shot["image"], "name": shot["name"]})

    kept = [e["key"] for e in known if e["key"] in before and e["key"] in keys]
    if added or removed or kept != [k for k in keys if k in before] or any("duration" in c["what"] for c in changed):
        _reflow(p, entries, known, removed)
    else:
        _follow(p, entries, {e["clip"]: where[e["clip"]].start for e in entries})
    p.sort()
    return entries, {"added": added, "removed": removed, "changed": changed, "unchanged": len(shots) - len(added) - len(changed),
                     "trimmed_audio": trimmed}


def _follow(p: Project, entries: list[dict[str, Any]], old_start: dict[str, int]) -> None:
    """Captions and voice of a shot start where they did relative to it; new ones start with it."""
    where = {c.id: c for _, c in p.all_clips()}
    for e in entries:
        c = where[e["clip"]]
        for part in (where.get(e["caption_clip"]), where.get(e["audio_clip"])):
            if part is None:
                continue
            fresh = e["clip"] not in old_start or (part.start == 0 and c.start > 0 and old_start[e["clip"]] > 0)
            part.start = c.start if fresh else max(0, part.start + c.start - old_start[e["clip"]])


def _reflow(p: Project, entries: list[dict[str, Any]], known: list[dict[str, Any]], removed: list[str]) -> None:
    """New order or durations: shots one after another, each followed by whatever was inserted after it by hand."""
    main = p.main_track()
    where = {c.id: c for _, c in p.all_clips()}
    new_ids = {e["clip"] for e in entries}
    known_ids = {e["clip"] for e in known}
    gone = {e["clip"] for e in known if e["key"] in removed}
    parts = {x for e in known if e["key"] in removed for x in (e["caption_clip"], e["audio_clip"]) if x}
    old_start = {c.id: c.start for c in main.clips if c.id in known_ids}
    tail: dict[Optional[str], list[Clip]] = {}
    owner: Optional[str] = None
    for c in sorted(main.clips, key=lambda c: c.start):
        if c.id in known_ids and c.id not in gone:
            owner = c.id
        elif c.id not in new_ids and c.id not in gone:
            tail.setdefault(owner, []).append(c)
    for cid in gone | parts:
        _drop(p, cid)
    order = list(tail.get(None, []))
    for e in entries:
        order += [where[e["clip"]], *tail.get(e["clip"], [])]
    cursor = 0
    for c in order:
        c.start = max(0, cursor - (c.transition_in.dur if c.transition_in and cursor else 0))
        cursor = c.end
    main.clips = order
    _follow(p, entries, old_start)


# ---------------------------------------------------------------- receiving

def _entries(svc: "Services", project_id: str) -> Optional[dict[str, Any]]:
    row = svc.db.one("SELECT * FROM montages WHERE project_id = ?", (project_id,))
    return {**dict(row), "context": json.loads(row["context"]), "shots": json.loads(row["shots"])} if row else None


def receive(svc: "Services", tool: str, envelope: _Envelope) -> dict[str, Any]:
    """Take a delivery once: the same key answers the same receipt, a lost answer is recovered with ``family_delivery_get``."""
    body = envelope.model_dump(mode="json", exclude_none=True)
    digest, request_id = fingerprint([tool, body]), envelope.request_id
    with svc.db.transaction() as conn:
        row = conn.execute("SELECT * FROM family_deliveries WHERE request_id = ?", (request_id,)).fetchone()
        if row and row["fingerprint"] != digest:
            return failed(request_id, "request_mismatch")
        now = delivery(svc, request_id) if row else None
        start = now is None or (now["status"] == "failed" and now["retryable"])
        if start:
            conn.execute("INSERT INTO family_deliveries(request_id, tool, fingerprint, envelope, created_ts) VALUES (?, ?, ?, ?, ?) "
                         "ON CONFLICT(request_id) DO UPDATE SET receipt = '', job_id = ''", (request_id, tool, digest, dumps(body), time.time()))
    if start:
        job = svc.jobs.submit("family_delivery", {"request_id": request_id}, label=f"Recibir de {_app_name(envelope.origin.uri)}", dedupe=False)
        svc.db.execute("UPDATE family_deliveries SET job_id = ? WHERE request_id = ?", (job["id"], request_id))
    deadline = time.monotonic() + WAIT_S
    while (now := delivery(svc, request_id))["status"] == "pending" and time.monotonic() < deadline:
        time.sleep(0.1)
    return now


def delivery(svc: "Services", request_id: str) -> dict[str, Any]:
    row = svc.db.one("SELECT job_id, receipt FROM family_deliveries WHERE request_id = ?", (request_id,))
    if row is None:
        return {"status": "missing", "request_id": request_id}
    if row["receipt"]:
        return json.loads(row["receipt"])
    if not row["job_id"]:
        return {"status": "pending", "request_id": request_id, "job_id": "starting"}
    job = svc.jobs.get(row["job_id"])
    if job["state"] in ("queued", "running"):
        return {"status": "pending", "request_id": request_id, "job_id": row["job_id"]}
    row = svc.db.one("SELECT receipt FROM family_deliveries WHERE request_id = ?", (request_id,))
    return json.loads(row["receipt"]) if row["receipt"] else failed(request_id, "delivery_interrupted", True)


def _app_name(uri: str) -> str:
    parsed = fam_open.parse(uri)
    return parsed["app"].capitalize() if parsed else "otra app"


def delivery_job(svc: "Services", ctx: "JobCtx") -> dict[str, Any]:
    request_id = ctx.params["request_id"]
    row = svc.db.one("SELECT tool, envelope FROM family_deliveries WHERE request_id = ?", (request_id,))
    envelope = ENVELOPES[row["tool"]].model_validate_json(row["envelope"])
    work = {"production_from_board": _receive_board, "import_pose_strip": _receive_strip, "apply_style_revision": _receive_style}[row["tool"]]
    try:
        receipt = work(svc, ctx, envelope)
    except DeliveryError as error:
        receipt = failed(request_id, error.code, error.retryable)
        svc.db.execute("UPDATE family_deliveries SET receipt = ? WHERE request_id = ?", (dumps(receipt), request_id))
        raise LumiereError(f"The delivery could not be taken: {error.code}.", code=error.code) from error
    return {"project": receipt["details"]["project_id"], "version": receipt["details"]["version"]}


def _prepare_shots(svc: "Services", ctx: "JobCtx", shots: list[Shot]) -> list[dict[str, Any]]:
    out = []
    for i, shot in enumerate(shots):
        ctx.check()
        ctx.progress(0.9 * i / len(shots), f"{i + 1}/{len(shots)}", force=True)
        name = clip(shot.name or shot.caption or f"Plano {i + 1}", 120)
        picture = adopt(svc, fetch(svc, shot.image), name) if shot.image else None
        if picture and picture["kind"] == "audio":
            raise DeliveryError("unsupported_media")
        audio = adopt(svc, fetch(svc, shot.audio), name) if shot.audio else None
        if audio and not audio["has_audio"]:
            raise DeliveryError("unsupported_media")
        out.append({"key": shot.key, "media": picture, "audio": audio, "caption": (shot.caption or "").strip(), "duration_ms": shot.duration_ms,
                    "name": (shot.name or "").strip(), "source": shot.source.model_dump(exclude_none=True), "pixels": False,
                    "image": shot.image.model_dump(exclude_none=True) if shot.image else None})
    return out


def _context(envelope: _Envelope, **extra: Any) -> dict[str, Any]:
    return {"origin": envelope.origin.model_dump(exclude_none=True), "scope": envelope.scope, "flow_id": envelope.flow_id,
            "project": envelope.project.model_dump(exclude_none=True), **extra}


def _store(svc: "Services", conn: Any, envelope: _Envelope, p: Project, *, project_id: Optional[str], name: str, board: str, context: dict[str, Any],
           shots: list[dict[str, Any]], label: str, changes: dict[str, Any], uses_of: Optional[set[str]] = None) -> dict[str, Any]:
    """Save the timeline, its shots, its version and the receipt together."""
    created = project_id is None
    if created:
        project_id = project_store.new_id("prj")
        now = time.time()
        conn.execute("INSERT INTO projects(id, name, doc, rev, head, is_template, created_ts, updated_ts) VALUES (?, ?, ?, 1, 1, 0, ?, ?)",
                     (project_id, clip(name, 120), dumps(p.dump()), now, now))
        conn.execute("INSERT INTO history(project_id, seq, label, actor, doc, ts) VALUES (?, 1, ?, 'family', ?, ?)", (project_id, label, dumps(p.dump()), now))
    else:
        row = conn.execute("SELECT doc FROM projects WHERE id = ?", (project_id,)).fetchone()
        if versions.revision_of(load(json.loads(row["doc"]))) != versions.revision_of(p):
            project_store.save(svc, project_id, p, label, "family", _conn=conn)
    conn.execute("INSERT INTO montages(project_id, board_uri, context, shots) VALUES (?, ?, ?, ?) ON CONFLICT(project_id) DO UPDATE SET "
                 "board_uri = excluded.board_uri, context = excluded.context, shots = excluded.shots", (project_id, board, dumps(context), dumps(shots)))
    version = versions.record(svc, project_id, p, label, "family", conn=conn)
    result = {"uri": versions.production_uri(project_id), "revision": version["revision"]}
    where = {c.id: c for _, c in p.all_clips()}
    uses = [{"key": e["key"], "position": i, "label": f"{i} · {ms_to_tc(where[e['clip']].start)}", "start_ms": where[e["clip"]].start,
             "ref": {**result, "locator": "shot:" + e["key"]}} for i, e in enumerate(shots, 1) if e["clip"] in where and (uses_of is None or e["key"] in uses_of)]
    receipt = {"status": "done", "request_id": envelope.request_id, "result": result, "outputs": [version["ref"]], "details": {
        "project_id": project_id, "title": conn.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()["name"],
        "version": version["version"], "created": created, "duration_ms": p.duration, "frame_rate": p.canvas.fps, "shot_count": len(uses), **changes,
        "uses": uses, "origin": envelope.origin.model_dump(exclude_none=True), "flow_id": envelope.flow_id}}
    conn.execute("UPDATE family_deliveries SET receipt = ? WHERE request_id = ?", (dumps(receipt), envelope.request_id))
    return receipt


def _receive_board(svc: "Services", ctx: "JobCtx", envelope: BoardEnvelope) -> dict[str, Any]:
    payload = envelope.payload
    shots = _prepare_shots(svc, ctx, payload.shots)
    narration = adopt(svc, fetch(svc, payload.narration), "Narración") if payload.narration else None
    origin = envelope.origin.uri.partition("#")[0]
    board = origin + ("#" + fingerprint(sorted(s.key for s in payload.shots))[:16] if payload.partial else "")
    find = ("SELECT m.project_id, m.shots, p.doc FROM montages m JOIN projects p ON p.id = m.project_id WHERE m.board_uri = ? "
            "ORDER BY p.created_ts DESC LIMIT 1")
    row = svc.db.one(find, (board,))
    canvas = load(json.loads(row["doc"])).canvas if row else canvas_for([s["media"] for s in shots if s["media"]], payload.frame_rate)
    if any(s["media"] is None for s in shots):
        plain = _card(svc, canvas)
        for s in shots:
            s["media"] = s["media"] or plain
    with svc.db.transaction() as conn:
        row = conn.execute(find, (board,)).fetchone()
        p = load(json.loads(row["doc"])) if row else new_project(canvas.width, canvas.height, canvas.fps)
        before = load(json.loads(row["doc"])) if row else None
        if before and versions.revision_of(before):
            versions.record(svc, row["project_id"], before, "Cambios en el montaje", "ui", conn=conn)
        entries, changes = lay_out(svc, p, shots, json.loads(row["shots"]) if row else [])
        if narration:
            lane = _lane(p, "audio", VOICE, "voice")
            if not any(c.media == narration["id"] for c in lane.clips):
                lane.clips.append(Clip(media=narration["id"], src_out=min(narration["duration_ms"], p.duration), label="Narración"))
        label = _label(changes, entries) if row else f"Recibir de {_app_name(origin)}"
        context = _context(envelope, frame_rate=payload.frame_rate, style=payload.style.model_dump(exclude_none=True) if payload.style else None)
        receipt = _store(svc, conn, envelope, p, project_id=row["project_id"] if row else None, name=payload.title or _title(envelope, shots),
                         board=board, context=context, shots=entries, label=label, changes=changes)
    _announce(svc, receipt)
    return receipt


def _title(envelope: _Envelope, shots: list[dict[str, Any]]) -> str:
    first = next((s["caption"] or s["name"] for s in shots if s["caption"] or s["name"]), "")
    return clip(" ".join(first.split()), 80) or f"Producción de {_app_name(envelope.origin.uri)}"


def _label(changes: dict[str, Any], entries: list[dict[str, Any]]) -> str:
    """What this version is, in the words of the version list."""
    words = {"picture": "imagen", "caption": "subtítulo", "duration": "duración", "voice": "voz"}
    said = [f"Plano {c['position']}: {', '.join(words[w] for w in c['what'])}" for c in changes["changed"]]
    if changes["added"]:
        said.append(f"{len(changes['added'])} planos nuevos" if len(changes["added"]) > 1 else "Un plano nuevo")
    if changes["removed"]:
        said.append(f"{len(changes['removed'])} planos fuera" if len(changes["removed"]) > 1 else "Un plano fuera")
    return clip("; ".join(said), 180) or "Nuevo orden del tablero"


def _announce(svc: "Services", receipt: dict[str, Any]) -> None:
    d = receipt["details"]
    svc.emit("lumiere.project.created" if d["created"] else "lumiere.project.version",
             {"id": d["project_id"], "name": clip(d["title"], 80), "version": d["version"], "ref": receipt["result"]["uri"], "revision": receipt["result"]["revision"]})


# ---------------------------------------------------------------- a strip of poses

def _receive_strip(svc: "Services", ctx: "JobCtx", envelope: StripEnvelope) -> dict[str, Any]:
    from io import BytesIO

    from PIL import Image

    payload = envelope.payload
    target = _target(svc, payload.target) if payload.target else None
    with Image.open(fetch(svc, payload.strip)) as raw:
        sheet = raw.convert("RGBA")
    if any(f.x + f.width > sheet.width or f.y + f.height > sheet.height for f in payload.frames):
        raise DeliveryError("frame_outside_strip")
    canvas = project_store.doc(svc, target).canvas if target else None
    width, height = max(f.width for f in payload.frames), max(f.height for f in payload.frames)
    if canvas is None:
        tall = height > width * 1.15
        canvas = Canvas(width=1080, height=1920 if tall else 1080, background="#1F1C2E")
    scale = max(1, min(canvas.width * 0.8 // width, canvas.height * 0.8 // height))
    shots = []
    for i, f in enumerate(payload.frames):
        ctx.check()
        pose = sheet.crop((f.x, f.y, f.x + f.width, f.y + f.height)).resize((int(f.width * scale), int(f.height * scale)), Image.Resampling.NEAREST)
        # Every pose sits on the same floor line, centred, so a taller one grows upwards instead of jumping.
        frame = Image.new("RGBA", (canvas.width, canvas.height), (0, 0, 0, 0))
        floor = int(canvas.height * 0.5 + height * scale / 2)
        frame.paste(pose, ((canvas.width - pose.width) // 2, floor - pose.height))
        out = BytesIO()
        frame.save(out, "PNG")
        picture = adopt(svc, _keep_bytes(svc, out.getvalue(), ".png"), f.key)
        source = {**payload.strip.file.model_dump(exclude_none=True), "locator": f"xywh={f.x},{f.y},{f.width},{f.height}"}
        shots.append({"key": f.key, "media": picture, "audio": None, "caption": "", "duration_ms": f.duration_ms, "name": f.key, "source": source,
                      "pixels": True, "image": payload.strip.model_dump(exclude_none=True)})
    group = "poses:" + fingerprint(envelope.origin.uri)[:8]
    played = [{**s, "key": f"{group}:{turn}:{i}:{s['key']}"} for turn in range(payload.loops) for i, s in enumerate(shots)]
    keys = {s["key"] for s in played}
    with svc.db.transaction() as conn:
        montage = _entries(svc, target) if target else None
        row = conn.execute("SELECT doc, name FROM projects WHERE id = ?", (target,)).fetchone() if target else None
        if target and row is None:
            raise DeliveryError("target_missing")
        p = load(json.loads(row["doc"])) if row else new_project(canvas.width, canvas.height, 30)
        if not row:
            p.canvas.background = canvas.background
        known = montage["shots"] if montage else []
        mine = [e for e in known if e["key"].startswith(group + ":")]
        others = [e for e in known if not e["key"].startswith(group + ":")]
        p.canvas.fps = fps_for([s["duration_ms"] for s in played], p.canvas.fps)
        entries, changes = _lay_group(svc, p, played, mine)
        receipt = _store(svc, conn, envelope, p, project_id=target, name=payload.title or f"Poses · {slug(shots[0]['name'], 40)}",
                         board=montage["board_uri"] if montage else envelope.origin.uri.partition("#")[0],
                         context=montage["context"] if montage else _context(envelope, frame_rate=p.canvas.fps, style=None),
                         shots=[*others, *entries], label=f"{len(shots)} poses", changes=changes, uses_of=keys)
    _announce(svc, receipt)
    return receipt


def _lay_group(svc: "Services", p: Project, shots: list[dict[str, Any]], known: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Lay out one group of shots after what the main track already has, or in place of its previous delivery."""
    main = p.main_track()
    ids = {e["clip"] for e in known}
    rest = sorted((c for c in main.clips if c.id not in ids), key=lambda c: c.start)
    start = min((c.start for c in main.clips if c.id in ids), default=max((c.end for c in rest), default=0))
    before, after = [c for c in rest if c.start < start], [c for c in rest if c.start >= start]
    old_end = max((c.end for c in main.clips if c.id in ids), default=start)
    main.clips = [c for c in main.clips if c.id in ids]
    for c in main.clips:
        c.start -= start
    entries, changes = lay_out(svc, p, shots, known)
    main = p.main_track()
    for c in main.clips:
        c.start += start
    push = max((c.end for c in main.clips), default=start) - old_end
    for c in after:
        c.start += push
    main.clips = [*before, *main.clips, *after]
    p.sort()
    return entries, changes


def _target(svc: "Services", target: Ref) -> str:
    parsed = fam_open.parse(target.uri)
    if not parsed or (parsed["app"], parsed["kind"]) not in (("prospero", "production"), ("lumiere", "project")) or not parsed["id"].startswith("prj_"):
        raise DeliveryError("expected_prospero_production")
    if svc.db.one("SELECT 1 FROM projects WHERE id = ?", (parsed["id"],)) is None:
        raise DeliveryError("target_missing")
    return parsed["id"]


# ---------------------------------------------------------------- a style

def _luma(colour: str) -> float:
    def linear(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(int(colour[i:i + 2], 16) / 255) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def style_colours(palette: list[str]) -> tuple[str, str, str]:
    """Background, caption box and text: the darkest, the darkest again and the lightest, with enough contrast to be read."""
    ranked = sorted(palette, key=_luma)
    back, text = ranked[0].upper(), ranked[-1].upper()
    box = back
    high, low = _luma(text), _luma(box)
    if (high + 0.05) / (low + 0.05) < 4.5:
        box, text = ("#000000", "#FFFFFF") if low < 0.18 else ("#FFFFFF", "#000000")
    return back, box, text


def _receive_style(svc: "Services", ctx: "JobCtx", envelope: StyleEnvelope) -> dict[str, Any]:
    """A variant of the production with the colours and type of a design; the one it starts from is not changed."""
    payload = envelope.payload
    source = _target(svc, payload.target)
    row = svc.db.one("SELECT doc FROM project_versions WHERE project_id = ? AND revision = ?", (source, payload.base_revision))
    p = load(json.loads(row["doc"])) if row else project_store.doc(svc, source)
    if versions.revision_of(p) != payload.base_revision:
        raise DeliveryError("revision_unavailable")
    back, box, text = style_colours(payload.palette)
    p.canvas.background = back
    p.captions.color = text
    p.captions.highlight = next((c.upper() for c in payload.palette if c.upper() not in (back, text)), p.captions.highlight)
    for _, c in p.all_clips():
        if c.type == "text" and c.style:
            c.style.color = text
            c.style.box = (box + c.style.box[7:]) if c.style.box else None
            if payload.typefaces:
                c.style.font = payload.typefaces[0][:80]
    if payload.typefaces:
        p.captions.font = payload.typefaces[-1][:80]
    montage = _entries(svc, source)
    name = svc.db.one("SELECT name FROM projects WHERE id = ?", (source,))["name"]
    with svc.db.transaction() as conn:
        receipt = _store(svc, conn, envelope, p, project_id=None, name=clip(f"{name} · estilo", 120), board=envelope.origin.uri + "#" + source,
                         context=_context(envelope, frame_rate=p.canvas.fps, style=envelope.origin.model_dump(exclude_none=True),
                                          variant_of={"uri": versions.production_uri(source), "revision": payload.base_revision}),
                         shots=montage["shots"] if montage else [], label="Estilo aplicado", changes={"palette": payload.palette, "typefaces": payload.typefaces,
                                                                                                     "variant_of": versions.production_uri(source)})
    _announce(svc, receipt)
    return receipt


# ---------------------------------------------------------------- working on it here

def view(svc: "Services", project_id: str) -> dict[str, Any]:
    """The shots of a production with what each one shows now, its source and its versions."""
    p = project_store.doc(svc, project_id)
    montage = _entries(svc, project_id)
    where = {c.id: c for _, c in p.all_clips()}
    look = project_store.media_lookup(svc)
    shots = []
    for i, e in enumerate(montage["shots"] if montage else [], 1):
        c = where.get(e["clip"])
        info = look(c.media) if c else None
        title, sound = where.get(e["caption_clip"]), where.get(e["audio_clip"])
        voice = look(sound.media) if sound else None
        shots.append({"key": e["key"], "position": i, "clip": e["clip"], "present": c is not None, "start_ms": c.start if c else None,
                      "duration_ms": c.duration if c else None, "name": e.get("name") or (info["name"] if info else ""), "media": c.media if c else None,
                      "media_kind": info["kind"] if info else None, "thumb": (info.get("urls") or {}).get("poster") or (info.get("urls") or {}).get("file") if info else None,
                      "source": e["source"], "caption": title.text.replace("\n", " ") if title else "", "replaced_here": bool(c and c.media != e["media"]),
                      "voice": {"media": voice["id"], "name": voice["name"], "duration_ms": voice["duration_ms"],
                                "cut": bool(voice["duration_ms"] > sound.src_out + 40)} if voice else None})
    context = montage["context"] if montage else {}
    return {"project": project_id, "received": montage is not None, "shots": shots, "duration_ms": p.duration, "frame_rate": p.canvas.fps,
            "context": {k: context.get(k) for k in ("origin", "project", "scope", "flow_id", "variant_of")} if context else None,
            **{k: v for k, v in versions.listing(svc, project_id).items() if k != "project"},
            "sends": sends(svc, project_id)}


def _find(montage: Optional[dict[str, Any]], project_id: str, shot: str | int) -> dict[str, Any]:
    if not montage:
        raise LumiereError("This project was not made from a board; replace the clip with timeline_edit replace_media.", code="no_shots")
    shots = montage["shots"]
    found = next((e for e in shots if e["key"] == str(shot)), None)
    if found is None and str(shot).isdigit() and 1 <= int(shot) <= len(shots):
        found = shots[int(shot) - 1]
    if found is None:
        raise NotFound(f"Production {project_id} has no shot {shot}.")
    return found


def replace_shot(svc: "Services", project_id: str, shot: str | int, *, media: str = "", path: str = "", caption: Optional[str] = None,
                 actor: str = "ui", expected_revision: Optional[int] = None) -> dict[str, Any]:
    """Another picture (or caption) for one shot. Its time, the other shots and every other track stay as they are."""
    montage = _entries(svc, project_id)
    entry = _find(montage, project_id, shot)
    if bool(media) and bool(path):
        raise LumiereError("Give a library media or a path, not both.")
    if not media and not path and caption is None:
        raise LumiereError("Give the new picture (media or path) or the new caption.")
    info = media_store.import_path(svc, path) if path else media_store.get(svc, media) if media else None
    if info and info["kind"] == "audio":
        raise LumiereError("A shot shows an image or a video.")
    p, rev = project_store.snapshot(svc, project_id)
    _, c = p.find(entry["clip"])
    number = montage["shots"].index(entry) + 1
    what = []
    if info and info["id"] != c.media:
        span = c.src_out - c.src_in
        c.media, c.type, c.reframe, c.src_in, c.src_out = info["id"], "media", None, 0, span
        c.label = clip(f"{number:02} · {info['name']}", 120)
        if info["kind"] == "image":
            c.speed_keys = []
        if c.transform.fit in ("contain", "blur"):
            c.transform = c.transform.model_copy(update={"fit": _fit(info, p.canvas, False).fit})
        what.append("imagen")
    if caption is not None:
        lane = _lane(p, "text", CAPTIONS, "titles")
        title = next((x for x in lane.clips if x.id == entry["caption_clip"]), None)
        text = wrap(caption, p.canvas, title.style.size if title and title.style else caption_style(p.canvas).size)
        if title and text != title.text:
            if text:
                title.text = text
            else:
                _drop(p, title.id)
            what.append("subtítulo")
        elif title is None and text:
            title = Clip(type="text", start=c.start, length=c.duration, text=text, style=caption_style(p.canvas), label=f"{number:02}")
            lane.clips.append(title)
            entry["caption_clip"] = title.id
            what.append("subtítulo")
    if not what:
        return {"project": project_id, "rev": rev, "unchanged": True, "version": (versions.current(svc, project_id) or {}).get("version")}
    label = f"Plano {number}: {', '.join(what)}"
    with svc.db.transaction() as conn:
        _keep_previous(svc, conn, project_id, montage)
        new_rev = project_store.save(svc, project_id, p, label, actor, expected_revision if expected_revision is not None else rev, _conn=conn)
        conn.execute("UPDATE montages SET shots = ? WHERE project_id = ?", (dumps(montage["shots"]), project_id))
        version = versions.record(svc, project_id, p, label, actor, conn=conn)
    svc.emit("lumiere.project.version", {"id": project_id, "version": version["version"], "revision": version["revision"],
                                         "ref": versions.production_uri(project_id), "shot": entry["key"]})
    return {**version, "project": project_id, "rev": new_rev, "shot": entry["key"], "position": number, "start_ms": c.start, "duration_ms": c.duration}


def _keep_previous(svc: "Services", conn: Any, project_id: str, montage: dict[str, Any]) -> None:
    """Edits made since the last version are kept as one before the next change, so going back never loses them."""
    row = conn.execute("SELECT doc FROM projects WHERE id = ?", (project_id,)).fetchone()
    versions.record(svc, project_id, load(json.loads(row["doc"])), "Cambios en el montaje", "ui", conn=conn)


# ---------------------------------------------------------------- voice

def narrate(svc: "Services", project_id: str, *, voice: str = "", lang: str = "", shots: Optional[list[str]] = None, fit: bool = True) -> dict[str, Any]:
    montage = _entries(svc, project_id)
    if not montage:
        _find(None, project_id, 1)
    wanted = [_find(montage, project_id, s)["key"] for s in shots] if shots else None
    return svc.jobs.submit("montage_narrate", {"project": project_id, "voice": voice, "lang": lang, "shots": wanted, "fit": fit},
                           label="Narrar los subtítulos", project_id=project_id)


def narrate_job(svc: "Services", ctx: "JobCtx") -> dict[str, Any]:
    """Speak the caption of every shot (the family's voice app does it) and put each take under its shot."""
    project_id, params = ctx.params["project"], ctx.params
    montage = _entries(svc, project_id)
    p = project_store.doc(svc, project_id)
    where = {c.id: c for _, c in p.all_clips()}
    todo = [e for e in montage["shots"] if (not params["shots"] or e["key"] in params["shots"]) and e["clip"] in where
            and e["caption_clip"] in where and where[e["caption_clip"]].text.strip()]
    if not todo:
        raise LumiereError("No shot has a caption to speak.", code="no_captions")
    takes = {}
    for i, e in enumerate(todo):
        ctx.check()
        ctx.progress(0.95 * i / len(todo), f"{i + 1}/{len(todo)}", force=True)
        args = {"text": " ".join(where[e["caption_clip"]].text.split()), **({"voice": params["voice"]} if params["voice"] else {}),
                **({"lang": params["lang"]} if params["lang"] else {})}
        answer = svc.family_call("boltagon", "voice_tts", args, timeout=180)
        result = answer.get("result") if answer.get("ok") else None
        spoken = Path(str((result or {}).get("path") or (result or {}).get("audio_path") or ""))
        if not result or not spoken.is_file():
            raise LumiereError(f"The voice app did not return the audio: {clip(str(answer.get('error') or (result or {}).get('error') or ''), 200)}", code="voice_unavailable")
        takes[e["key"]] = adopt(svc, _keep_bytes(svc, spoken.read_bytes(), spoken.suffix.lower() or ".wav"), f"Voz · {clip(args['text'], 60)}")
    with svc.db.transaction() as conn:
        # The takes took a while: put them on the timeline as it is now.
        _keep_previous(svc, conn, project_id, montage)
        montage = _entries(svc, project_id)
        p = load(json.loads(conn.execute("SELECT doc FROM projects WHERE id = ?", (project_id,)).fetchone()["doc"]))
        where = {c.id: c for _, c in p.all_clips()}
        lane = _lane(p, "audio", VOICE, "voice")
        longer, done = [], 0
        for e in montage["shots"]:
            take, c = takes.get(e["key"]), where.get(e["clip"])
            if not take or not c:
                continue
            _drop(p, e["audio_clip"])
            need = take["duration_ms"] + 250
            if params["fit"] and need > c.duration:
                title = where.get(e["caption_clip"])
                follow = title is not None and title.length == c.duration
                c.speed_keys, c.src_out = [], c.src_in + math.ceil(need * c.speed)
                if follow:
                    title.length = c.duration
                longer.append(e["key"])
            sound = Clip(media=take["id"], start=c.start, src_out=min(take["duration_ms"], c.duration), label=clip(take["name"], 120))
            lane.clips.append(sound)
            c.mute, e["audio_clip"], done = True, sound.id, done + 1
        if longer:
            _reflow(p, [e for e in montage["shots"] if e["clip"] in where], montage["shots"], [])
        p.sort()
        label = f"Voz en {done} planos" if done != 1 else "Voz en un plano"
        rev = project_store.save(svc, project_id, p, label, "agent", _conn=conn)
        conn.execute("UPDATE montages SET shots = ? WHERE project_id = ?", (dumps(montage["shots"]), project_id))
        version = versions.record(svc, project_id, p, label, "agent", conn=conn)
    return {"project": project_id, "rev": rev, "narrated": done, "longer_shots": longer, "duration_ms": p.duration, **version}


# ---------------------------------------------------------------- sending a result

UPLOAD_CHUNK = 192 * 1024


def atlas_projects(svc: "Services") -> list[dict[str, Any]]:
    found = relay(svc, "atlas", "atlas_projects", {"state": "active"}, timeout=10)
    return [{"name": x["name"], "ref": {"uri": f"hoard://atlas/project/{x['id']}", "revision": str(x.get("revision") or x.get("updated") or fingerprint(x["id"])[:16])},
             "scope": {"sphere": x.get("sphere") or "personal", "project": x["id"]}} for x in found.get("projects", [])]


def _upload(svc: "Services", project_id: str, path: Path, name: str, mime: str) -> dict[str, Any]:
    import base64

    from .util import sha256_file

    digest, size = sha256_file(path), path.stat().st_size
    args = {"project_id": project_id, "upload_id": "prospero-" + fingerprint([project_id, digest, name])[:40], "name": name, "size": size}
    offset = 0
    with path.open("rb") as source:
        while block := source.read(UPLOAD_CHUNK):
            file = relay(svc, "atlas", "atlas_file_upload", {**args, "offset": offset, "data": base64.b64encode(block).decode("ascii")}).get("file")
            if file:
                return {"file": {"uri": file["uri"], "revision": str(file["revision"])}, "mime": mime, "sha256": digest, "size_bytes": size}
            offset += len(block)
    raise DeliveryError("atlas_upload_incomplete", True)


def sends(svc: "Services", project_id: str) -> list[dict[str, Any]]:
    return [{"request_id": r["request_id"], "target": r["target"], "version": r["version"], "render": r["render_id"] or None, "created_ts": r["created_ts"],
             "receipt": json.loads(r["receipt"])} for r in
            svc.db.query("SELECT * FROM montage_sends WHERE project_id = ? ORDER BY created_ts DESC LIMIT 100", (project_id,))]


def send(svc: "Services", project_id: str, target: str, *, render: str = "", channel: str = "", caption: str = "", title: str = "",
         project: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Hand a result to another app with the exact version it was made from: an export to Mercator as a post draft, or one review
    still per shot to Daguerre as an album. Repeating the same send answers the same receipt."""
    project_store.doc(svc, project_id)
    montage = _entries(svc, project_id)
    context = montage["context"] if montage else {}
    atlas = project or context.get("project")
    parsed = fam_open.parse((atlas or {}).get("uri"))
    if not parsed or (parsed["app"], parsed["kind"]) != ("atlas", "project"):
        raise LumiereError("Choose the Atlas project that keeps the files.", code="project_required")
    scope = context.get("scope") if not project else None
    scope = scope or {"sphere": "personal", "project": parsed["id"]}
    if target == "mercator":
        row = svc.db.one("SELECT * FROM renders WHERE id = ? AND project_id = ?", (render, project_id)) if render else svc.db.one(
            "SELECT * FROM renders WHERE project_id = ? AND preset NOT IN ('audio_mp3', 'audio_wav') ORDER BY created_ts DESC LIMIT 1", (project_id,))
        if row is None or not Path(row["path"]).is_file():
            raise LumiereError("Export the production first: there is no file to send.", code="no_render")
        version, render = row["version"] or None, row["id"]
    else:
        version, row = versions.pin(svc, project_id, label="Imágenes de revisión")["version"], None
    origin = versions.get(svc, project_id, version)["ref"] if version else {"uri": versions.production_uri(project_id), "locator": "render:" + render,
                                                                           "revision": row["sha256"] or "unknown"}
    settings = {"project": project_id, "target": target, "render": render, "version": version, "channel": channel, "caption": caption, "title": title,
                "atlas": atlas["uri"]}
    request_id = "prospero-" + fingerprint(settings)[:40]
    old = svc.db.one("SELECT receipt FROM montage_sends WHERE request_id = ?", (request_id,))
    if old and json.loads(old["receipt"])["status"] == "done":
        return json.loads(old["receipt"])
    svc.db.execute("INSERT INTO montage_sends(request_id, project_id, render_id, version, target, receipt, created_ts) VALUES (?, ?, ?, ?, ?, ?, ?) "
                   "ON CONFLICT(request_id) DO UPDATE SET created_ts = excluded.created_ts",
                   (request_id, project_id, render, version, target, dumps({"status": "pending", "request_id": request_id}), time.time()))
    name = svc.db.one("SELECT name FROM projects WHERE id = ?", (project_id,))["name"]
    try:
        if target == "mercator":
            path = Path(row["path"])
            mime = {".mp4": "video/mp4", ".mov": "video/quicktime", ".gif": "image/gif"}.get(path.suffix.lower(), "application/octet-stream")
            asset = _upload(svc, parsed["id"], path, path.name, mime)
            tool, payload = "campaign_draft_from_asset", {
                "asset": asset, "creative": {"uri": f"hoard://lumiere/render/{render}", "revision": asset["sha256"],
                                             **({"locator": f"version:{version}"} if version else {})},
                "channel": channel or "other", "caption": caption or name, "title": title or name}
        else:
            tool, payload = "album_from_stills", {"frames": _review_frames(svc, project_id, parsed["id"], version, montage), "album_title": title or f"{name} · versión {version}"}
        answer = relay(svc, target, tool, {"v": 1, "request_id": request_id, "flow_id": context.get("flow_id") or project_id, "origin": origin,
                                           "scope": scope, "project": atlas, "payload": payload}, timeout=120)
        receipt = answer if answer.get("status") in ("done", "pending", "failed") else failed(request_id, "unexpected_receipt", True)
    except DeliveryError as error:
        receipt = failed(request_id, error.code, error.retryable)
    svc.db.execute("UPDATE montage_sends SET receipt = ? WHERE request_id = ?", (dumps(receipt), request_id))
    return receipt


def refresh_send(svc: "Services", project_id: str, request_id: str) -> dict[str, Any]:
    row = svc.db.one("SELECT target, receipt FROM montage_sends WHERE project_id = ? AND request_id = ?", (project_id, request_id))
    if row is None:
        return {"status": "missing", "request_id": request_id}
    receipt = json.loads(row["receipt"])
    if receipt["status"] == "done":
        return receipt
    try:
        now = relay(svc, row["target"], "family_delivery_get", {"request_id": request_id}, timeout=20)
    except DeliveryError:
        return receipt
    if now.get("status") in ("done", "pending", "failed"):
        svc.db.execute("UPDATE montage_sends SET receipt = ? WHERE request_id = ?", (dumps(now), request_id))
        return now
    return receipt


def _review_frames(svc: "Services", project_id: str, atlas_project: str, version: int, montage: Optional[dict[str, Any]]) -> list[dict[str, Any]]:
    """One still per shot (per clip when the project has no shots), at its middle, from the version as it is exported."""
    from .render import runner

    p = versions.doc(svc, project_id, version)
    where = {c.id: c for _, c in p.all_clips()}
    clips = [where[e["clip"]] for e in montage["shots"] if e["clip"] in where] if montage else sorted(p.main_track().clips, key=lambda c: c.start)[:60]
    ref = versions.get(svc, project_id, version)["ref"]
    frames = []
    for i, c in enumerate(clips, 1):
        at = min(p.duration - 1, c.start + c.duration // 2)
        out = svc.config.renders_dir / "frames" / f"{project_id}-v{version}-{at}.png"
        runner.render_frame(svc, project_id, at, fmt="png", output_path=out, draft=p)
        frames.append({"source": {**ref, "locator": f"version:{version};t:{at}"}, "at_ms": at,
                       "image": _upload(svc, atlas_project, out, f"{i:02}-{project_id}-v{version}.png", "image/png")})
    return frames
