"""Place a selected take under one timed title. Keep all other times unchanged."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from . import ffmpeg, media as library
from .errors import Conflict, LumiereError
from .timeline import MAX_CLIPS, MAX_TRACKS, MIN_CLIP_MS, Clip, Mask, Project, TextStyle, Track, Transform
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


def _protected_bands(p, title, text, gap):
    """Reserve horizontal strips for all visible text sharing the interval, including wrapped lines."""
    w, h = p.canvas.width, p.canvas.height
    for track in p.tracks:
        if track.hidden:
            continue
        for line in track.clips:
            if line.type != "text" or line.end <= title.start or line.start >= title.end:
                continue
            style = line.style or TextStyle()
            tf = line.transform
            if tf.rotation or any(line.keyframes.get(k) for k in ("rotation", "scale", "y")):
                raise LumiereError("Use static, unrotated titles to place a presenter.")
            value = text if line.id == title.id and text is not None else line.text
            size = style.size * max(1, tf.scale)
            # CSS wraps inside both margins. Allow for wide glyphs and word breaks.
            width = max(1, w - 2 * style.margin)
            lines = sum(max(1, math.ceil(len(row) * size / width)) for row in value.split("\n"))
            extent = math.ceil(lines * size * 1.4)
            pad = gap + math.ceil(style.outline_width + style.shadow * 2 + (size * .25 if style.box else 0))
            y = {"top": style.margin, "bottom": h - style.margin, "middle": h / 2}[style.position] + tf.y * h
            top = y - {"top": 0, "bottom": extent, "middle": extent / 2}[style.position]
            move = max(40, h * .04) if style.animation == "slide_up" else 0
            yield math.floor(top - pad), math.ceil(top + extent + pad + move)
    if p.captions.enabled:
        from .render.ass import _caption_geometry

        cap = _caption_geometry(p)
        height = math.ceil(cap["size"] * 1.5 * max(2, math.ceil(
            p.captions.max_chars * cap["size"] / (w - 2 * cap["margin_h"]))))
        y = {8: cap["margin_v"], 5: (h - height) / 2, 2: h - cap["margin_v"] - height}[cap["align"]]
        yield math.floor(y - gap), math.ceil(y + height + gap)


def _presenter(p, info, title, text, corner, percent):
    if corner not in ("top_left", "top_right", "bottom_left", "bottom_right"):
        raise LumiereError("Choose top_left, top_right, bottom_left or bottom_right for the presenter.")
    if type(percent) is not int or not 16 <= percent <= 48:
        raise LumiereError("Use an integer presenter diameter from 16 to 48 percent of the shorter canvas side.")
    w, h = p.canvas.width, p.canvas.height
    mw, mh = info.get("width"), info.get("height")
    if not mw or not mh or max(mw, mh) > min(mw, mh) * 4:
        raise LumiereError("Choose a portrait or a video with a known aspect ratio between 1:4 and 4:1.")
    size = 2 * round(min(w, h) * percent / 200)
    gap = max(6, round(min(w, h) * .04))
    left = w - gap - size if corner.endswith("right") else gap
    bottom = corner.startswith("bottom")
    edge = h - gap - size if bottom else gap
    top = edge
    for lo, hi in sorted(_protected_bands(p, title, text, gap), reverse=bottom):
        if top + size > lo and top < hi:
            top = lo - size if bottom else hi
    if top < gap or top + size > h - gap:
        raise LumiereError("No clear space beside the titles. Reduce the presenter size or shorten the text.")
    # Contain preserves the source aspect ratio. Keep a little image outside
    # the soft circular edge instead of clipping the feather at the image boundary.
    fitted = min(w / mw, h / mh) * min(mw, mh)
    scale = size / (fitted * .96)
    transform = Transform(fit="contain", scale=scale, x=(left + size / 2) / w - .5, y=(top + size / 2) / h - .5)
    mask = Mask(shape="ellipse", w=.96 * min(mw, mh) / mw, h=.96 * min(mw, mh) / mh,
                feather=min(.04, max(.012, 2 / size)))
    frame = {"corner": corner, "diameter_pct": percent, "diameter_px": size, "left_px": left, "top_px": top,
             "shift_px": top - edge}
    return transform, mask, frame


def frame(svc, project_id, draft, summary):
    import base64
    from tempfile import TemporaryDirectory
    from .render.runner import render_frame

    midpoint = (summary["start_ms"] + summary["end_ms"]) // 2
    canvas = draft.canvas
    width = max(64, round(768 * canvas.width / max(canvas.width, canvas.height)))
    with TemporaryDirectory(prefix="cue-take-") as tmp:
        path = render_frame(svc, project_id, midpoint, width=width, draft=draft, output_path=Path(tmp) / "take.jpg")
        return "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


def apply(svc, p: Project, *, expected=None, **args):
    if not expected:
        raise LumiereError("Preview the take first and pass its token as expected.")
    return preview(svc, p, expected=expected, **args)


def preview(svc, p: Project, *, cue: str, media: str, src_in_ms: int = 0, text: str | None = None,
            audio_clip: str | None = None, expected: str | None = None, corner: str | None = None,
            diameter_pct: int | None = None):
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
    transform, mask = Transform(fit="cover"), None
    if corner is not None:
        transform, mask, summary["presenter"] = _presenter(
            p, info, title, text, corner, 30 if diameter_pct is None else diameter_pct)
    elif diameter_pct is not None:
        raise LumiereError("Choose a corner before setting the presenter diameter.")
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
                transform=transform, mask=mask, label=info["name"][:120])
    if audio_clip:
        _replace_audio(p, audio_clip, start, end, take)
    lane.clips.append(take)
    if text is not None:
        title.text = text
    if sum(len(t.clips) for t in p.tracks) > MAX_CLIPS:
        raise LumiereError("Too many clips after placing this take.")
    p.sort()
    return p, summary
