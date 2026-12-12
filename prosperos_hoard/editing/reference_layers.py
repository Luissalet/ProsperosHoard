"""Turn one source into independent, non-destructive timeline clips."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import cue_take, ffmpeg, media as library
from .errors import Conflict, LumiereError
from .timeline import MAX_CLIPS, MAX_TRACKS, Clip, Project, TextStyle, Track

_CLOCK = r"(\d{1,3}):([0-5]\d):([0-5]\d)[,.](\d{3})"
_RANGE = re.compile(_CLOCK + r"\s*-->\s*" + _CLOCK)


def _ms(h, m, s, ms):
    return int(h) * 3600000 + int(m) * 60000 + int(s) * 1000 + int(ms)


def parse_srt(text: str):
    if not isinstance(text, str) or not text.strip() or len(text) > 1_000_000 or "\0" in text:
        raise LumiereError("Supply non-empty SRT text up to 1 million characters.")
    blocks = re.split(r"\n[ \t]*\n+", text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n").strip())
    for i, block in enumerate(blocks, 1):
        lines = block.strip().splitlines()
        if lines and lines[0].strip().isdigit():
            lines.pop(0)
        match = _RANGE.fullmatch(lines[0].strip()) if lines else None
        if not match or len(lines) < 2 or any("-->" in line for line in lines[1:]):
            raise LumiereError(f"Invalid SRT cue {i}. Separate cues with a blank line.")
        parts = match.groups()
        yield _ms(*parts[:4]), _ms(*parts[4:]), "\n".join(lines[1:]).strip()


def _stamp(info):
    stat = Path(info["path"]).stat()
    return stat.st_size, stat.st_mtime_ns


def _assign(svc, shots, takes):
    """Replace only the selected picture ranges. Probe each take once, even when reused."""
    if not isinstance(takes, list):
        raise LumiereError("Supply takes as a list of shot, media and optional src_in_ms.")
    assigned, sources = {}, {}
    for item in takes:
        if not isinstance(item, dict) or item.keys() - {"shot", "media", "src_in_ms"}:
            raise LumiereError("Each take needs a shot, media and optional src_in_ms.")
        number, mid, start = item.get("shot"), item.get("media"), item.get("src_in_ms", 0)
        if type(number) is not int or not 1 <= number <= len(shots) or number in assigned:
            raise LumiereError(f"Choose each shot at most once, from 1 to {len(shots)}.")
        if not isinstance(mid, str) or not mid or type(start) is not int or start < 0:
            raise LumiereError(f"Shot {number} needs a media ID and a non-negative integer offset in milliseconds.")
        if mid not in sources:
            info = library.get(svc, mid)
            if info["missing"] or info["kind"] not in ("video", "image"):
                raise LumiereError(f"Choose an available image or video for shot {number}.")
            probe = ffmpeg.probe(svc.tools(), Path(info["path"])) if info["kind"] == "video" else None
            sources[mid] = info, probe, _stamp(info)
        info, probe, _ = sources[mid]
        clip = shots[number - 1]
        stop = start + clip.duration
        if probe is not None:
            try:
                cue_take._check_streams(probe, stop, False)
            except LumiereError as error:
                raise LumiereError(f"Shot {number}: {error}") from error
        elif start:
            raise LumiereError(f"Shot {number}: still images have no source offset.")
        clip.media, clip.src_in, clip.src_out = mid, start, stop
        clip.label = f"Plano {number:02} · {info['name']}"[:120]
        assigned[number] = {"shot": number, "media": mid, "start_ms": clip.start,
                            "src_in_ms": start, "src_out_ms": stop}
    return [assigned[k] for k in sorted(assigned)], {mid: src[2] for mid, src in sources.items()}


def build(p: Project, info: dict, cuts: list, cues, source: str, expected: str | None = None, *, svc=None, takes=None):
    main = p.main_track()
    if not main or main.locked or main.hidden:
        raise LumiereError("Use a visible, unlocked main video track.")
    offset, duration = p.duration, info["duration_ms"]
    if p.content_end > offset:
        raise LumiereError("Trim clips beyond the main track or switch to longest-track duration before appending.")
    points = [0, *sorted({c["t"] for c in cuts if 0 < c["t"] < duration}), duration]
    timed = []
    end = 0
    for i, (start, stop, text) in enumerate(cues, 1):
        if not 0 <= start < stop <= duration or start < end or not text.strip() or len(text) > 4000:
            raise LumiereError(f"Check cue {i}. Use non-overlapping times within the video and 1–4000 characters.")
        timed.append((start, stop, text))
        end = stop
    if source != "none" and not timed:
        raise LumiereError("No timed text found. Choose another source or continue without text.")
    sound = bool(info["has_audio"])
    if len(p.tracks) + int(sound) + bool(timed) > MAX_TRACKS:
        raise LumiereError(f"This edit would exceed {MAX_TRACKS} tracks.")
    if sum(len(t.clips) for t in p.tracks) + len(points) - 1 + int(sound) + len(timed) > MAX_CLIPS:
        raise LumiereError(f"This edit would exceed {MAX_CLIPS} clips.")

    mid = info["id"]
    # All source ranges are half-open. Never split the audio or a cue at a picture cut.
    shots = [Clip(media=mid, start=offset + a, src_in=a, src_out=b, mute=True, label=f"Plano {i:02} · {info['name']}"[:120])
             for i, (a, b) in enumerate(zip(points, points[1:]), 1)]
    assigned, stamps = _assign(svc, shots, [] if takes is None else takes)
    if "path" in info:
        stamps[mid] = _stamp(info)
    payload = [p.dump(), mid, sound, points, source, timed, assigned, stamps]
    token = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    if expected is not None and expected != token:
        raise Conflict("The montage, source, takes or analysis changed. Preview the layers again.")
    main.clips.extend(shots)
    if sound:
        audio = Clip(media=mid, start=offset, src_out=duration, label=info["name"][:120])
        p.tracks.append(Track(kind="audio", name="Audio original", role="sfx", clips=[audio]))
    if timed:
        h = p.canvas.height
        style = TextStyle(position="bottom", animation="none", size=max(12, min(160, round(h * 0.055))),
                          margin=min(2000, round(h * 0.07)), outline_width=min(8, max(1, h / 420)))
        titles = [Clip(type="text", start=offset + a, length=b - a, text=text, style=style.model_copy()) for a, b, text in timed]
        name = "Subtítulos · SRT" if source == "srt" else "Subtítulos · Transcripción"
        p.tracks.append(Track(kind="text", name=name, role="titles", clips=titles))
    return p, {"media": mid, "start_ms": offset, "duration_ms": duration, "shots": len(shots), "cuts_ms": points[1:-1],
               "audio": sound, "texts": len(timed), "text_source": source, "token": token, "takes": assigned}
