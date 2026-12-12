"""Turn one source into independent, non-destructive timeline clips."""

from __future__ import annotations

import hashlib
import json
import re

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


def build(p: Project, info: dict, cuts: list, cues, source: str, expected: str | None = None):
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
    payload = [p.dump(), mid, sound, points, source, timed]
    token = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    if expected is not None and expected != token:
        raise Conflict("The montage, source or analysis changed. Preview the layers again.")
    # All source ranges are half-open. Never split the audio or a cue at a picture cut.
    shots = [Clip(media=mid, start=offset + a, src_in=a, src_out=b, mute=True, label=f"Plano {i:02} · {info['name']}"[:120])
             for i, (a, b) in enumerate(zip(points, points[1:]), 1)]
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
               "audio": sound, "texts": len(timed), "text_source": source, "token": token}
