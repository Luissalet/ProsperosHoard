"""Place a selected take under one timed title. Keep all other times unchanged."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import ffmpeg, media as library
from .errors import Conflict, LumiereError
from .timeline import MAX_CLIPS, MAX_TRACKS, MIN_CLIP_MS, Clip, Project, Track, Transform
from .util import new_id


def _check_streams(probe: dict, stop: int, sound: bool):
    """Container duration may hide a shorter picture or soundtrack."""
    streams = probe.get("streams", [])
    video = [s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")]
    audio = [s for s in streams if s.get("codec_type") == "audio"]
    if len(video) != 1 or (sound and len(audio) != 1):
        raise LumiereError("Use a single video stream and, for sound replacement, one audio stream.")
    for stream in video + (audio if sound else []):
        try:
            duration = round(float(stream.get("duration")) * 1000)
            start = round(float(stream.get("start_time", 0)) * 1000)
        except (ValueError, TypeError, OverflowError):
            raise LumiereError("This take needs a known duration for each selected stream.") from None
        if start or duration < stop:
            raise LumiereError("The take must start at zero and cover the whole cue, including the source offset.")


def _replace_audio(p, clip_id, start, end, take):
    track, old = p.find(clip_id)
    if track.kind != "audio" or track.locked or track.hidden or track.muted or old.mute:
        raise LumiereError("Select an audible clip on an unlocked, visible audio track.")
    if (old.type != "media" or old.multicam or old.speed != 1 or old.reverse or old.has_ramp or old.slot
            or old.audio_fade_in or old.audio_fade_out or old.transition_in or old.filters or old.keyframes):
        raise LumiereError("Use a plain audio clip without effects, fades, time changes or multicam links.")
    if old.start > start or old.end < end or any(
            c.id != old.id and c.start < end and c.end > start for c in track.clips):
        raise LumiereError("One independent audio clip must cover the entire cue.")
    if any(0 < ms < MIN_CLIP_MS for ms in (start - old.start, old.end - end)):
        raise LumiereError("This cut would leave less than 40 ms of the original audio.")
    parts = []
    if old.start < start:
        parts.append(old.model_copy(update={"src_out": old.src_in + start - old.start}))
    parts.append(Clip(media=take.media, start=start, src_in=take.src_in, src_out=take.src_out,
                      label=take.label, volume_db=old.volume_db))
    if end < old.end:
        parts.append(old.model_copy(update={"id": new_id("clp") if old.start < start else old.id,
                                            "start": end, "src_in": old.src_in + end - old.start}))
    pos = track.clips.index(old)
    track.clips[pos:pos + 1] = parts


def apply(svc, p: Project, *, expected=None, **args):
    if not expected:
        raise LumiereError("Preview the take first and pass its token as expected.")
    return preview(svc, p, expected=expected, **args)


def preview(svc, p: Project, *, cue: str, media: str, src_in_ms: int = 0, text: str | None = None,
          audio_clip: str | None = None, expected: str | None = None):
    if (not isinstance(cue, str) or not isinstance(media, str) or type(src_in_ms) is not int or src_in_ms < 0
            or (audio_clip is not None and (not isinstance(audio_clip, str) or not audio_clip))):
        raise LumiereError("Use clip and media IDs and a non-negative integer source offset in milliseconds.")
    titles, title = p.find(cue)
    if title.type != "text" or titles.locked or titles.hidden:
        raise LumiereError("Select one timed title on an unlocked, visible track.")
    if text is not None and (not isinstance(text, str) or not text.strip() or len(text) > 4000):
        raise LumiereError("Use 1–4000 characters for the title.")
    start, end = title.start, title.end
    main = p.main_track()
    if not main or main.hidden or end > p.duration:
        raise LumiereError("The cue must be within the visible montage.")
    shots = [c.id for c in main.clips if c.start < end and c.end > start]
    if not shots:
        raise LumiereError("Select a title over the main video.")
    info = library.get(svc, media)
    if info["missing"] or info["kind"] not in ("video", "image"):
        raise LumiereError("Choose an available image or video from the library.")
    path = Path(info["path"])
    stop = src_in_ms + title.duration
    if info["kind"] == "image":
        if src_in_ms or audio_clip:
            raise LumiereError("A still image has no source offset or replacement audio.")
    else:
        _check_streams(ffmpeg.probe(svc.tools(), path), stop, bool(audio_clip))
    stat = path.stat()
    summary = {"cue": cue, "media": media, "start_ms": start, "end_ms": end, "src_in_ms": src_in_ms,
               "src_out_ms": stop, "shots": len(shots), "main_clips": shots[:20],
               "text_changed": text is not None and text != title.text, "audio_clip": audio_clip}
    payload = [p.dump(), summary, text, stat.st_size, stat.st_mtime_ns]
    summary["token"] = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    if expected is not None and expected != summary["token"]:
        raise Conflict("The cue, montage or take changed. Preview the take again.")

    # Keep the new picture under the title in both the CSS preview and the export.
    idx = p.tracks.index(titles)
    if any(t.kind == "video" and not t.hidden and any(c.start < end and c.end > start for c in t.clips)
           for t in p.tracks[idx + 1:]):
        raise LumiereError("Move the title track above the visible video tracks first.")
    lane = next(t for t in reversed(p.tracks[:idx]) if t.kind == "video")
    if (lane is main or lane.role != "overlay" or lane.hidden or lane.locked or
            any(c.start < end and c.end > start for c in lane.clips)):
        if len(p.tracks) >= MAX_TRACKS:
            raise LumiereError("No track available for the take.")
        lane = Track(kind="video", name="Tomas", role="overlay")
        p.tracks.insert(idx, lane)
    take = Clip(media=media, start=start, src_in=src_in_ms, src_out=stop, mute=True,
                transform=Transform(fit="cover"), label=info["name"][:120])
    if audio_clip:
        _replace_audio(p, audio_clip, start, end, take)
    lane.clips.append(take)
    if text is not None:
        title.text = text
    if sum(len(t.clips) for t in p.tracks) > MAX_CLIPS:
        raise LumiereError("Too many clips after placing this take.")
    p.sort()
    return p, summary
