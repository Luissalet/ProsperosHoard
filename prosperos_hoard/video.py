"""ffmpeg-backed rendering: normalise each timeline clip to a short mp4,
concatenate (cut or xfade), burn an ASS subtitle track for lyrics, mux the
song, and produce the final file. Every ffmpeg invocation is built by a
pure `build_*_cmd()` function (argv list, no I/O) so it can be snapshot
-tested without running ffmpeg; `run_ffmpeg_with_progress` is the only
part that actually shells out.

Quality presets: `preview` = 540p short side, `-preset ultrafast`;
`final` = the timeline's native resolution, `-preset medium -crf 18`,
AAC 192k; `animatic` = 720p short side, `-preset veryfast -crf 26` (a
production's animatic, see `animatic.py`).
"""

from __future__ import annotations

import math
import random
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable, Optional

from . import procutil
from .hoard_link import proc as hlproc
from .backend import ffmpeg_path
from .hoard_link.media import subs

FONTS_DIR = Path(__file__).parent / "fonts"

QUALITY_PRESETS = {
    "preview": {"preset": "ultrafast", "crf": 28, "short_side": 540, "audio_bitrate": "128k"},
    "final": {"preset": "medium", "crf": 18, "short_side": None, "audio_bitrate": "192k"},
    # a production's animatic: the stills with Ken Burns and crossfades, cheap to make
    "animatic": {"preset": "veryfast", "crf": 26, "short_side": 720, "audio_bitrate": "128k"},
}

TRANSITION_MAP = {"crossfade": "fade", "dip_black": "fadeblack", "flash_white": "fadewhite"}
XFADE_NATIVE = frozenset({"fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "wipeup", "wipedown",
                          "slideleft", "slideright", "slideup", "slidedown", "circleopen", "circleclose", "radial",
                          "pixelize", "zoomin", "smoothleft", "smoothright", "distance", "hblur"})

# Finishing: an optional grade/texture pass applied once over the whole cut
# (not per clip), plus a lyric caption style. All keys are optional; an
# empty/absent `finishing` dict renders exactly as before this feature.
#
#   {"color_grade": "teal_orange"|"sodium_night"|"bleach_bypass",
#    "grain": 0.0-1.0, "vignette": bool, "letterbox": bool,
#    "glitch_on_downbeats": bool, "lyric_style": "default"|"horror"|"bold",
#    "drawings": 4-24 (different pictures a second: 12 or 8 look shot by hand),
#    "beat_fx": {"source": "kick"|"beats"|"downbeats", "zoom"/"flash"/"shake": 0-1}}
#
# Colour grades are single-pass `eq`/`colorbalance`/`curves` approximations,
# not a real 3D LUT - good enough for a fast local render, not a colourist's
# tool. `curves=preset=strong_contrast` is one of ffmpeg's built-in curve
# presets (see the `curves` filter docs), used as-is for bleach bypass.
# The RGB-only filters (`colorbalance`, `curves`) sit in an explicit packed
# `rgb24` island: left to itself, ffmpeg negotiates planar `gbrp` for them
# and the following `noise`/`vignette`, and ffmpeg 8's gbrp <-> yuv420p
# conversion blacks out the right-most 8 columns of a frame whose width is
# not a multiple of 16 (1080 is not) - a dark red stripe once the grade
# tints it. Packed RGB and YUV keep every column.
COLOR_GRADE_PRESETS = {
    "teal_orange": "eq=contrast=1.12:saturation=1.12,format=rgb24,"
                   "colorbalance=rs=-0.12:gs=0.02:bs=0.16:rm=0.04:bm=-0.02:rh=0.18:gh=0.02:bh=-0.14,format=yuv420p",
    "sodium_night": "eq=brightness=-0.04:contrast=1.08:saturation=0.55,format=rgb24,"
                    "colorbalance=rs=0.1:bs=-0.22:rm=0.18:gm=0.03:bm=-0.22:rh=0.1:bh=-0.12,format=yuv420p",
    "bleach_bypass": "format=rgb24,curves=preset=strong_contrast,format=yuv420p,eq=saturation=0.35:contrast=1.18",
}
FINISHING_KEYS = {"color_grade", "grain", "vignette", "letterbox", "glitch_on_downbeats", "lyric_style", "beat_fx", "framing", "drawings"}
# Beat effects ("beat_fx"): a punch-in zoom, a brightness flash and a camera
# shake that fire on the song's hits ({"source": "kick"|"beats"|"downbeats",
# "zoom"|"flash"|"shake": 0-1}). They are applied per clip, with only that
# clip's hits in the expressions, so a three-minute song never builds a
# command line longer than Windows allows.
BEAT_FX_SOURCES = ("kick", "beats", "downbeats", "drums", "bass", "vocals", "other")
# a stem as the source: the hits are that stem's own attacks (split the song first)
STEM_HIT_SOURCE = {"drums": "onsets", "bass": "kick", "vocals": "onsets", "other": "onsets"}
BEAT_FX_TAU = {"zoom": 0.14, "flash": 0.09, "shake": 0.10}
LYRIC_STYLES = ("default", "horror", "bold", "pop", "pulse", "typewriter", "handwritten", "cinema")
# how a clip of another shape fills the frame: cropped to fill, fitted over a
# blurred copy of itself, or fitted between black bars
FRAMINGS = ("fill", "blur", "fit")


def validate_finishing(finishing: Optional[dict[str, Any]]) -> dict[str, Any]:
    """Returns a clean copy, or raises RenderError for a bad value. `None`
    and `{}` both mean "no finishing", so old timelines keep rendering as
    before."""
    if not finishing:
        return {}
    if not isinstance(finishing, dict):
        raise RenderError("finishing must be an object")
    unknown = set(finishing) - FINISHING_KEYS
    if unknown:
        raise RenderError(f"unknown finishing field(s): {', '.join(sorted(unknown))}")
    out: dict[str, Any] = {}
    grade = finishing.get("color_grade")
    if grade:
        if grade not in COLOR_GRADE_PRESETS:
            raise RenderError(f"color_grade must be one of {', '.join(COLOR_GRADE_PRESETS)}")
        out["color_grade"] = grade
    if "grain" in finishing and finishing["grain"]:
        try:
            grain = float(finishing["grain"])
        except (TypeError, ValueError):
            raise RenderError("grain must be a number between 0 and 1") from None
        if not 0.0 < grain <= 1.0:
            raise RenderError("grain must be between 0 and 1")
        out["grain"] = grain
    if finishing.get("vignette"):
        out["vignette"] = True
    if finishing.get("letterbox"):
        out["letterbox"] = True
    if finishing.get("glitch_on_downbeats"):
        out["glitch_on_downbeats"] = True
    drawings = finishing.get("drawings")
    if drawings:
        if isinstance(drawings, bool) or not isinstance(drawings, (int, float)) or not 4 <= drawings <= 24:
            raise RenderError("drawings is how many pictures a second, from 4 to 24")
        out["drawings"] = int(drawings)
    fx = finishing.get("beat_fx")
    if fx:
        if not isinstance(fx, dict):
            raise RenderError("beat_fx must be an object like {\"source\": \"kick\", \"zoom\": 0.5}")
        unknown = set(fx) - {"source", "zoom", "flash", "shake"}
        if unknown:
            raise RenderError(f"unknown beat_fx field(s): {', '.join(sorted(unknown))}")
        clean: dict[str, Any] = {"source": fx.get("source") or "kick"}
        if clean["source"] not in BEAT_FX_SOURCES:
            raise RenderError(f"beat_fx.source must be one of {', '.join(BEAT_FX_SOURCES)}")
        for key in ("zoom", "flash", "shake"):
            if fx.get(key):
                try:
                    value = float(fx[key])
                except (TypeError, ValueError):
                    raise RenderError(f"beat_fx.{key} must be a number between 0 and 1") from None
                if not 0.0 <= value <= 1.0:
                    raise RenderError(f"beat_fx.{key} must be between 0 and 1")
                if value > 0:
                    clean[key] = round(value, 3)
        if any(k in clean for k in ("zoom", "flash", "shake")):
            out["beat_fx"] = clean
    framing = finishing.get("framing")
    if framing and framing != "fill":
        if framing not in FRAMINGS:
            raise RenderError(f"framing must be one of {', '.join(FRAMINGS)}")
        out["framing"] = framing
    style = finishing.get("lyric_style")
    if style and style != "default":
        if style not in LYRIC_STYLES:
            raise RenderError(f"lyric_style must be one of {', '.join(LYRIC_STYLES)}")
        out["lyric_style"] = style
    return out


def _envelope(hits: list[tuple[float, float]], var: str, tau: float, amp: float) -> str:
    """sum of decaying pulses a*exp(-(t-ti)/tau), each only inside its own
    window, as an ffmpeg expression in `var` (seconds)."""
    terms = [f"{a * amp:.4f}*exp(-({var}-{t:.3f})/{tau})*between({var},{t:.3f},{t + 5 * tau:.3f})"
             for t, a in hits if a > 0]
    return "+".join(terms) if terms else "0"


def build_beat_fx_vf(fx: Optional[dict[str, Any]], hits: list[tuple[float, float]], width: int, height: int,
                     fps: int) -> str:
    """The beat effects of one clip: `hits` are (time in the clip, strength).
    A d=1 zoompan does the punch-in and the shake (time = input frame / fps,
    so seeks and timestamps never matter) and eq the flash. Empty when
    there is nothing to do."""
    if not fx or not hits:
        return ""
    parts: list[str] = []
    zoom, shake, flash = float(fx.get("zoom") or 0), float(fx.get("shake") or 0), float(fx.get("flash") or 0)
    if zoom or shake:
        var = f"(in/{fps})"
        z = f"1+{_envelope(hits, var, BEAT_FX_TAU['zoom'], 0.12 * zoom)}" if zoom else "1"
        # the shake needs room to move: a slight zoom so the frame never
        # shows its edge, then an offset that wobbles fast and dies out
        if shake:
            z = f"{z}+{0.03 * shake:.4f}"
            amp = max(1.0, 0.02 * shake * min(width, height))
            sh = _envelope(hits, var, BEAT_FX_TAU["shake"], amp)
            x = f"iw/2-(iw/zoom/2)+({sh})*sin(in*1.9)"
            y = f"ih/2-(ih/zoom/2)+({sh})*cos(in*1.3)"
        else:
            x, y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
        q = lambda e: "'" + _escape_enable_arg(e) + "'"  # noqa: E731
        parts.append(f"zoompan=z={q(z)}:x={q(x)}:y={q(y)}:d=1:s={width}x{height}:fps={fps}")
    if flash:
        bright = _envelope(hits, f"(n/{fps})", BEAT_FX_TAU["flash"], 0.22 * flash)
        parts.append(f"eq=brightness='{_escape_enable_arg(bright)}':eval=frame")
    if parts:
        parts.append("format=yuv420p")
    return ",".join(parts)


def clip_hits(hits: list[tuple[float, float]], start_s: float, duration_s: float) -> list[tuple[float, float]]:
    """The hits a clip starting at `start_s` shows, in clip time - a hit
    just before the cut still decays into it."""
    return [(round(t - start_s, 3), a) for t, a in hits if start_s - 0.5 <= t < start_s + duration_s]


def _escape_enable_arg(value: str) -> str:
    """Commas inside a filter's own function args (e.g. `between(t,0,1)`)
    must be backslash-escaped once the filter sits in a comma-joined
    filtergraph string."""
    return value.replace(",", "\\,")


def build_finishing_vf(finishing: Optional[dict[str, Any]], width: int, height: int,
                        glitch_points: Optional[list[tuple[float, float]]] = None) -> str:
    """Builds the finishing portion of a `-vf` chain (no leading/trailing
    comma), applied to the whole joined cut before the lyric captions are
    burned on top. Pure and snapshot-testable: no I/O."""
    finishing = finishing or {}
    parts: list[str] = []
    drawings = finishing.get("drawings")
    if drawings:                                  # each picture is held, and the grain with it
        parts.append(f"fps={drawings}")
    grade = finishing.get("color_grade")
    if grade:
        parts.append(COLOR_GRADE_PRESETS[grade])
    grain = finishing.get("grain")
    if grain:
        # luma-only temporal grain: film grain lives in brightness, and noise
        # on the chroma planes of a yuv420p frame is both uglier (coloured
        # speckle) and far harder to encode - it made a 2 min 1080p final
        # eight times bigger at the same CRF
        parts.append(f"noise=c0s={float(grain) * 24:.1f}:c0f=t+u")
    if finishing.get("vignette"):
        parts.append("vignette=PI/5")
    if finishing.get("letterbox"):
        bar = max(2, int(round(height * 0.10 / 2) * 2))
        parts.append(f"drawbox=x=0:y=0:w={width}:h={bar}:color=black:t=fill")
        parts.append(f"drawbox=x=0:y={height - bar}:w={width}:h={bar}:color=black:t=fill")
    if finishing.get("glitch_on_downbeats"):
        for start, dur in glitch_points or []:
            end = start + max(0.08, min(dur, 0.22))
            enable = _escape_enable_arg(f"between(t,{start:.3f},{end:.3f})")
            # chromashift, not rgbashift: rgbashift only takes planar RGB, and
            # the gbrp round trip blacks out the right edge on ffmpeg 8 (see
            # COLOR_GRADE_PRESETS) on every frame, glitch window or not.
            parts.append(f"chromashift=crh=4:cbv=-4:enable='{enable}'")
    return ",".join(parts)


class RenderError(RuntimeError):
    pass


class RenderCancelled(RenderError):
    pass


def _scaled_resolution(width: int, height: int, short_side: Optional[int]) -> tuple[int, int]:
    if not short_side:
        return width, height
    if width < height:
        scale = short_side / width
    else:
        scale = short_side / height
    w = int(round(width * scale / 2) * 2)
    h = int(round(height * scale / 2) * 2)
    return w, h


def _zoompan_expr(zoom_start: float, zoom_end: float, pan: str, n_frames: int,
                  progress_range: tuple[float, float] = (0.0, 1.0)) -> tuple[str, str, str]:
    """zoompan expressions for one still. The zoom is a closed form of the
    output frame number `on` (0 on the first frame): exactly `zoom_start` on
    the first frame and `zoom_end` on the last, in either direction. (An
    incremental `zoom+inc` capped with `min()` ignored `zoom_start` on a
    zoom-in and snapped a zoom-out to 1.0 after one frame.) The pan drifts
    the crop window by up to `drift` source pixels over the clip, clamped to
    the room the zoom leaves (none at zoom 1.0). `progress_range` renders
    only that part of the move (a clip cut short by a range render)."""
    n_frames = max(1, n_frames)
    span = max(1, n_frames - 1)
    p0, p1 = progress_range
    if (p0, p1) == (0.0, 1.0):
        progress = f"(on/{span})"
    else:
        progress = f"({p0:.6f}+{p1 - p0:.6f}*on/{span})"
    z = f"{zoom_start:.6f}+({zoom_end - zoom_start:.6f})*{progress}"
    drift = 48
    x = "iw/2-(iw/zoom/2)"
    y = "ih/2-(ih/zoom/2)"
    if pan == "left":
        x = f"(iw/2-(iw/zoom/2))-{progress}*{drift}"
    elif pan == "right":
        x = f"(iw/2-(iw/zoom/2))+{progress}*{drift}"
    elif pan == "up":
        y = f"(ih/2-(ih/zoom/2))-{progress}*{drift}"
    elif pan == "down":
        y = f"(ih/2-(ih/zoom/2))+{progress}*{drift}"
    x = f"max(0,min(iw-iw/zoom,{x}))"
    y = f"max(0,min(ih-ih/zoom,{y}))"
    return z, x, y


def framing_vf(width: int, height: int, framing: str = "fill", focus_x: float = 0.5, focus_y: float = 0.5) -> str:
    """The filter that puts a picture of any shape into width x height:
    "fill" crops it (around focus_x/focus_y, 0-1, the subject's place),
    "blur" fits it whole over a blurred, darkened fill of itself, "fit"
    fits it between black bars."""
    fx = min(1.0, max(0.0, float(focus_x)))
    fy = min(1.0, max(0.0, float(focus_y)))
    if framing == "blur":
        return (f"split[fb_bg][fb_fg];[fb_bg]scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},boxblur=24:3,eq=brightness=-0.08[fb_b];"
                f"[fb_fg]scale={width}:{height}:force_original_aspect_ratio=decrease,setsar=1[fb_f];"
                f"[fb_b][fb_f]overlay=(W-w)/2:(H-h)/2")
    if framing == "fit":
        return (f"scale={width}:{height}:force_original_aspect_ratio=decrease,setsar=1,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black")
    return (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}:(iw-{width})*{fx:.3f}:(ih-{height})*{fy:.3f}")


# dips and flashes are fades inside the clips on either side of the cut, so
# a timeline of cuts, dips and flashes is joined with the concat demuxer
FADE_COLORS = {"dip_black": "black", "flash_white": "white"}


def clip_fade_vf(n_frames: int, fade_in: Optional[tuple[str, int]] = None,
                 fade_out: Optional[tuple[str, int]] = None, out_end_frame: Optional[int] = None) -> str:
    """`fade` filters for one clip (no leading/trailing comma): `fade_in` =
    (colour, frames) from that colour at the start; `fade_out` = (colour,
    frames) into it, ending at `out_end_frame` (default: the last frame; a
    clip rendered longer for a crossfade stays full colour after it)."""
    parts = []
    if fade_in and fade_in[1] > 0:
        parts.append(f"fade=t=in:s=0:n={fade_in[1]}:color={fade_in[0]}")
    if fade_out and fade_out[1] > 0:
        end = n_frames if out_end_frame is None else out_end_frame
        parts.append(f"fade=t=out:s={max(0, end - fade_out[1])}:n={fade_out[1]}:color={fade_out[0]}")
    return ",".join(parts)


def upright_still(src: Path, work_dir: Path, name: str) -> Path:
    """`src`, or an upright PNG copy of it in `work_dir` when it carries an
    EXIF orientation: ffmpeg's image input ignores that tag, so a phone
    photo stored sideways rendered sideways. (New imports are baked
    upright; this covers older assets.)"""
    from PIL import Image, ImageOps

    try:
        with Image.open(src) as im:
            if im.getexif().get(0x0112, 1) in (None, 0, 1):
                return src
            out = work_dir / f"{name}.png"
            ImageOps.exif_transpose(im).save(out)
            return out
    except (OSError, ValueError, SyntaxError):  # not something Pillow reads: let ffmpeg try
        return src


def build_image_clip_cmd(
    ffmpeg: str, src: Path, out_path: Path, width: int, height: int, fps: int, duration_s: float,
    ken_burns: Optional[dict[str, Any]] = None, extra_vf: str = "", framing: str = "fill",
    focus: tuple[float, float] = (0.5, 0.5), progress_range: tuple[float, float] = (0.0, 1.0),
) -> list[str]:
    """`extra_vf` (e.g. `clip_fade_vf`) runs on the finished frames;
    `progress_range` renders only that part of the Ken Burns move."""
    ken_burns = ken_burns or {"zoom_start": 1.0, "zoom_end": 1.0, "pan": "none"}
    n_frames = max(1, round(duration_s * fps))
    z, x, y = _zoompan_expr(ken_burns.get("zoom_start", 1.0), ken_burns.get("zoom_end", 1.0), ken_burns.get("pan", "none"),
                            n_frames, progress_range)
    vf = (
        f"{framing_vf(width * 2, height * 2, framing, *focus)},"
        f"zoompan=z='{z}':d={n_frames}:s={width}x{height}:fps={fps}:x='{x}':y='{y}',"
        f"format=yuv420p"
    ) + (f",{extra_vf}" if extra_vf else "")
    return [
        ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-loop", "1", "-i", str(src), "-t", f"{duration_s + 0.5 / fps:.3f}",
        "-vf", vf, "-r", str(fps), "-frames:v", str(n_frames), "-an", "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", str(out_path),
    ]


def build_video_clip_cmd(
    ffmpeg: str, src: Path, out_path: Path, width: int, height: int, fps: int, duration_s: float, trim_start_s: float,
    extra_vf: str = "", framing: str = "fill", focus: tuple[float, float] = (0.5, 0.5),
    source_duration_s: Optional[float] = None, source_fit: str = "stretch",
) -> list[str]:
    if source_fit not in ("stretch", "hold", "error"):
        raise RenderError("source_fit must be stretch, hold or error")
    available = None if source_duration_s is None else max(0.0, source_duration_s - trim_start_s)
    timing = "setpts=PTS-STARTPTS,"
    padding = 2 / fps
    if available is not None and available + 1 / fps < duration_s:
        if source_fit == "hold":
            padding = duration_s
        elif source_fit == "error" or available < duration_s * 0.65:
            raise RenderError(f"source is too short ({available:.2f}s for {duration_s:.2f}s). "
                              "Shorten the shot or generate a longer take; use hold only for an intentional still ending.")
        else:
            timing = f"setpts={duration_s / available:.8f}*(PTS-STARTPTS),"
    vf = (f"{timing}{framing_vf(width, height, framing, *focus)},fps={fps},"
          f"tpad=stop_mode=clone:stop_duration={padding:.3f},format=yuv420p") + (f",{extra_vf}" if extra_vf else "")
    return [
        ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-ss", f"{trim_start_s:.3f}", "-i", str(src),
        "-t", f"{duration_s + 0.5 / fps:.3f}", "-vf", vf, "-frames:v", str(max(1, round(duration_s * fps))),
        "-an", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out_path),
    ]


def build_loop_cmd(ffmpeg: str, src: Path, out_path: Path, start_s: float, seconds: float, fade_s: float,
                   width: int, height: int, fps: int, src_width: int, src_height: int) -> list[str]:
    """A seamless silent loop of `seconds` (a Spotify Canvas): the clip
    from start+fade, whose tail crossfades into the stretch just before
    it, so the last frame leads straight back into the first. The source
    is centre-cropped to the target's shape first (a 16:9 cut gives a 9:16
    loop)."""
    target = width / height
    if src_width / max(1, src_height) > target:
        crop = f"crop=trunc(ih*{target:.6f}/2)*2:ih"
    else:
        crop = f"crop=iw:trunc(iw/{target:.6f}/2)*2"
    prep = f"setpts=PTS-STARTPTS,fps={fps},{crop},scale={width}:{height}:flags=lanczos,setsar=1"
    graph = (f"[0:v]{prep}[main];[1:v]{prep}[head];"
             f"[main][head]xfade=transition=fade:duration={fade_s:.3f}:offset={seconds - fade_s:.3f},format=yuv420p")
    return [ffmpeg, "-y", "-nostdin", "-loglevel", "error",
            "-ss", f"{start_s + fade_s:.3f}", "-t", f"{seconds:.3f}", "-i", str(src),
            "-ss", f"{start_s:.3f}", "-t", f"{fade_s:.3f}", "-i", str(src),
            "-filter_complex", graph, "-an", "-c:v", "libx264", "-preset", "medium", "-crf", "19",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out_path)]


def build_concat_cmd(ffmpeg: str, list_file: Path, out_path: Path) -> list[str]:
    return [ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(list_file),
            "-c", "copy", str(out_path)]


def concat_list_text(clip_paths: list[Path]) -> str:
    """Entries relative to the list file (all clips live next to it), so
    the concat demuxer never has to parse the absolute path - which in the
    Windows install folder contains an apostrophe ("Prospero's Hoard")."""
    lines = []
    for p in clip_paths:
        name = p.name.replace("'", "'\\''")
        lines.append(f"file '{name}'\n")
    return "".join(lines)


def transition_duration(transition: Optional[dict[str, Any]], fps: int) -> float:
    """Length of the overlap entering a clip. A plain cut inside a timeline
    that also has real transitions is a one-frame blend (visually a cut),
    because xfade is what keeps every clip on its beat-aligned start."""
    t = transition or {}
    if t.get("type", "cut") == "cut":
        return 1.0 / max(1, fps)
    return max(0.05, float(t.get("duration_s") or 0.15))


def build_xfade_cmd(ffmpeg: str, clip_paths: list[Path], durations: list[float], transitions: list[dict[str, Any]],
                     out_path: Path, fps: int = 30) -> list[str]:
    """`transitions[i]` is the transition entering clip i (i=0 unused).

    Clip i-1 is rendered `transition_duration(i)` longer than its nominal
    duration (see `render_timeline`), so each xfade starts exactly at the
    nominal start of the incoming clip: cuts stay on the beat and the output
    is as long as the timeline instead of drifting earlier per transition.
    """
    inputs: list[str] = []
    for p in clip_paths:
        inputs += ["-i", str(p)]
    # Every input is pinned to the timeline's constant frame rate first:
    # without it the xfade chain's output carries no frame rate, the encoder
    # falls back to the stream's 1/12288 time base and drops everything after
    # the second clip (a two-minute cut came out 6.9 s long).
    filters = [f"[{i}:v]fps={fps},setpts=PTS-STARTPTS[s{i}]" for i in range(len(clip_paths))]
    label = "s0"
    start = 0.0
    for i in range(1, len(clip_paths)):
        start += durations[i - 1]
        t = transitions[i] or {}
        kind = t.get("type", "cut")
        # a native xfade name (wipeleft, slideup, circleopen... from an edit plan) passes through as it is
        xfade_type = TRANSITION_MAP.get(kind) or (kind if kind in XFADE_NATIVE else "fade")
        dur = transition_duration(t, fps)
        out_label = f"v{i}"
        filters.append(f"[{label}][s{i}]xfade=transition={xfade_type}:duration={dur:.3f}:offset={start:.3f}[{out_label}]")
        label = out_label
    filter_complex = ";".join(filters)
    return [
        ffmpeg, "-y", "-nostdin", "-loglevel", "error", *inputs, "-filter_complex", filter_complex, "-map", f"[{label}]",
        "-r", str(fps), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out_path),
    ]


_FADE_COLOR = {"fadeblack": "black", "fadewhite": "white"}


def build_overlay_fade_cmd(ffmpeg: str, clip_paths: list[Path], durations: list[float], transitions: list[dict[str, Any]],
                           out_path: Path, fps: int = 30) -> list[str]:
    """The same join as `build_xfade_cmd` for an ffmpeg without `xfade`
    (added in 4.3; the imageio-ffmpeg fallback binary is 4.2): each incoming
    clip is padded to its offset with `tpad` and the chain so far is laid
    over it, fading its alpha out across the overlap. Every transition is a
    crossfade; a dip to black/white also fades both sides through that
    colour. Same offsets, so the output has the same length."""
    inputs: list[str] = []
    for p in clip_paths:
        inputs += ["-i", str(p)]
    filters = [f"[{i}:v]fps={fps},setpts=PTS-STARTPTS[s{i}]" for i in range(len(clip_paths))]
    label = "s0"
    start = 0.0
    for i in range(1, len(clip_paths)):
        start += durations[i - 1]
        t = transitions[i] or {}
        kind = TRANSITION_MAP.get(t.get("type", "cut"), "fade")
        dur = transition_duration(t, fps)
        color = _FADE_COLOR.get(kind)
        incoming = f"[s{i}]"
        outgoing = f"[{label}]"
        if color:
            incoming += f"fade=t=in:st=0:d={dur:.3f}:color={color},"
            outgoing += f"fade=t=out:st={start:.3f}:d={dur:.3f}:color={color},"
        else:
            incoming += "null,"
            outgoing += "null,"
        filters.append(f"{incoming}tpad=start_duration={start:.3f}[p{i}]")
        filters.append(f"{outgoing}format=yuva420p,fade=t=out:st={start:.3f}:d={dur:.3f}:alpha=1[a{i}]")
        out_label = f"v{i}"
        filters.append(f"[p{i}][a{i}]overlay=eof_action=pass:format=yuv420,format=yuv420p[{out_label}]")
        label = out_label
    filter_complex = ";".join(filters)
    return [
        ffmpeg, "-y", "-nostdin", "-loglevel", "error", *inputs, "-filter_complex", filter_complex, "-map", f"[{label}]",
        "-r", str(fps), "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out_path),
    ]


_FILTER_CACHE: dict[tuple[str, str], bool] = {}


def ffmpeg_has_filter(ffmpeg: str, name: str) -> bool:
    """Whether this ffmpeg build ships the filter `name` (cached per binary).
    If the listing itself fails, assume yes and let the real command say why."""
    key = (ffmpeg, name)
    if key not in _FILTER_CACHE:
        try:
            proc = procutil.run([ffmpeg, "-hide_banner", "-filters"], text=True, timeout=30)
            listing = proc.stdout or ""
            _FILTER_CACHE[key] = proc.returncode != 0 or re.search(rf"^\s*\S+\s+{re.escape(name)}\s", listing, re.M) is not None
        except (OSError, procutil.subprocess.SubprocessError):
            _FILTER_CACHE[key] = True
    return _FILTER_CACHE[key]


def build_mux_cmd(ffmpeg: str, video_path: Path, audio_path: Optional[Path], ass_name: Optional[str],
                   out_path: Path, preset: str, crf: int, audio_bitrate: str, finishing_vf: str = "",
                   overlay_path: Optional[Path] = None, max_duration_s: Optional[float] = None,
                   duration_s: Optional[float] = None, audio_start_s: float = 0.0) -> list[str]:
    """`ass_name` is a bare file name inside the ffmpeg working directory
    (`render_timeline` runs this with `cwd=work_dir`): the `ass=` filter
    argument is parsed by ffmpeg's filter-graph syntax, where the drive
    colon of a Windows path and the apostrophe in the install folder name
    are both special. A plain name like `lyrics.ass` needs no escaping.
    `finishing_vf` (from `build_finishing_vf`) runs first, so the grade/
    grain/vignette/glitch pass sits under the captions, not over them.
    `overlay_path` is the transparent video of the graphics track (see
    `motion_graphics.render_overlay_track`): it goes over the finished picture and under
    the captions, so the grade does not tint it and a caption still reads on top of it;
    `max_duration_s` then stops the output at the cut's end.

    With `duration_s` the output is exactly that long: the song is padded
    with silence (`apad`) and cut there, so an edit longer than the song
    keeps its last shots (`-shortest` stopped at the song's end while the
    render reported the edit's length). `audio_start_s` seeks into the song
    (a range render)."""
    cmd = [ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-i", str(video_path)]
    if overlay_path:
        cmd += ["-i", str(overlay_path)]
    if audio_path:
        if audio_start_s > 0:
            cmd += ["-ss", f"{audio_start_s:.3f}"]
        cmd += ["-i", str(audio_path)]
    audio_index = 2 if overlay_path else 1
    ass_filter = ""
    if ass_name:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", ass_name):
            raise ValueError(f"unsafe subtitle file name for the ass filter: {ass_name!r}")
        ass_filter = f"ass={ass_name}:fontsdir=fonts"
    if overlay_path:
        # [0:v] -> finishing -> overlay (graphics) -> captions
        chain = f"[0:v]{finishing_vf}[base];[base][1:v]" if finishing_vf else "[0:v][1:v]"
        chain += "overlay=format=auto:eof_action=pass"
        chain += f"[ov];[ov]{ass_filter}[vout]" if ass_filter else "[vout]"
        cmd += ["-filter_complex", chain, "-map", "[vout]"]
    else:
        vf_parts = [finishing_vf] if finishing_vf else []
        if ass_filter:
            vf_parts.append(ass_filter)
        if vf_parts:
            cmd += ["-vf", ",".join(vf_parts)]
        cmd += ["-map", "0:v"]
    if audio_path:
        cmd += ["-map", f"{audio_index}:a"]
        cmd += ["-af", "apad"] if duration_s else ["-shortest"]
    if duration_s:
        cmd += ["-t", f"{duration_s:.3f}"]
    elif overlay_path and max_duration_s:
        cmd += ["-t", f"{max_duration_s:.3f}"]
    cmd += ["-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if audio_path:
        cmd += ["-c:a", "aac", "-b:a", audio_bitrate]
    cmd += ["-progress", "pipe:1", "-nostats", str(out_path)]
    return cmd


def graphic_caption_windows(timeline: dict[str, Any]) -> list[tuple[float, float]]:
    """The stretches [start, end] of the cut where a graphic stands in for the burned-in lyric captions
    (kinetic lyrics, by default): graphic clips of the visual track and overlays of the graphics track."""
    from . import motion_graphics as mg

    windows: list[tuple[float, float]] = []
    at = 0.0
    for track in timeline.get("tracks") or []:
        if track.get("type") == "visual":
            at = 0.0
            for c in track["clips"]:
                dur = float(c["duration_s"])
                if c.get("kind") == "graphic" and mg.captions_suppressed(c.get("graphic") or {}):
                    windows.append((at, at + dur))
                at += dur
        elif track.get("type") == "graphics":
            for c in track["clips"]:
                if mg.captions_suppressed(c.get("graphic") or {}):
                    windows.append((float(c["start_s"]), float(c["end_s"])))
    return windows


def drop_covered_captions(lyric_clips: list[dict[str, Any]], windows: list[tuple[float, float]]) -> list[dict[str, Any]]:
    """The lyric captions that do not run under one of `windows`: a caption and a kinetic line saying the same
    words must not be on screen together."""
    return [c for c in lyric_clips
            if not any(float(c["start_s"]) < w1 - 0.05 and float(c["end_s"]) > w0 + 0.05 for w0, w1 in windows)]


# ---------------------------------------------------------------- ASS ----

_ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, BorderStyle, Outline, Shadow, Spacing, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Lyrics,{fontname},{fontsize},{primary},{secondary},{outline},{back},{bold},0,1,{border},{shadow},{spacing},2,{margin_h},{margin_h},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

# "horror" lyric style: a condensed display face (Bebas Neue, already
# bundled) set fully uppercase; a line appears in dim fog grey and each word
# lights up bone white as it is sung (karaoke), with a near-black soft
# outline that stays legible over sodium-orange footage; a short fade in and
# out; and a small per-line rotation/shear "jitter" seeded from the line's
# own text so the same lyrics always render the same wobble
# (snapshot-testable) without every line looking identically stamped.
# ASS colours are &HAABBGGRR (AA = transparency).
_LYRIC_STYLE_ASS = {
    "default": {"fontname": "Inter", "primary": "&H00FFFFFF", "secondary": "&H0000D8FF", "outline": "&H00201018",
                "back": "&H80000000", "bold": 1, "border": 2, "shadow": 1, "spacing": 0},
    "horror": {"fontname": "Bebas Neue", "primary": "&H00DAE6ED", "secondary": "&H5099908A", "outline": "&H00100C0B",
               "back": "&H90000000", "bold": 0, "border": 3, "shadow": 1, "spacing": 2},
    # "bold": short-form captions (a narrated short) - two or three words at
    # a time, heavy white type with a thick black outline in the middle of
    # the lower half, the word being said in yellow and a touch bigger
    "bold": {"fontname": "Inter", "primary": "&H00FFFFFF", "secondary": "&H00FFFFFF", "outline": "&H00000000",
             "back": "&H99000000", "bold": 1, "border": 7, "shadow": 3, "spacing": 0},
    # "pop": one word at a time, huge, in the middle, popping in on its beat
    "pop": {"fontname": "Space Grotesk", "primary": "&H00FFFFFF", "secondary": "&H00FFFFFF", "outline": "&H00140A1E",
            "back": "&H80000000", "bold": 1, "border": 6, "shadow": 2, "spacing": 1},
    # "pulse": the whole line, condensed caps, that swells on every beat
    "pulse": {"fontname": "Bebas Neue", "primary": "&H00FFFFFF", "secondary": "&H00FFFFFF", "outline": "&H00000000",
              "back": "&H80000000", "bold": 0, "border": 4, "shadow": 2, "spacing": 3},
    # "typewriter": letters typed out one by one in a typewriter face
    "typewriter": {"fontname": "Special Elite", "primary": "&H00E8F0F2", "secondary": "&HFF000000", "outline": "&H00101010",
                   "back": "&H80000000", "bold": 0, "border": 2, "shadow": 1, "spacing": 0},
    # "handwritten": a hand-lettered line that drifts in softly
    "handwritten": {"fontname": "Caveat", "primary": "&H00F4F8FF", "secondary": "&H00F4F8FF", "outline": "&H00302020",
                    "back": "&H60000000", "bold": 1, "border": 2, "shadow": 2, "spacing": 0},
    # "cinema": film-title serif, wide letter spacing, slow fades in the lower third
    "cinema": {"fontname": "Playfair Display", "primary": "&H00F0F0F0", "secondary": "&H00F0F0F0", "outline": "&H00000000",
               "back": "&H00000000", "bold": 0, "border": 1, "shadow": 0, "spacing": 4},
}

# the highlighted word of a "bold" caption: ASS colour &HBBGGRR (yellow #FFD400)
BOLD_ACTIVE = "\\c&H00D4FF&\\fscx112\\fscy112"


def _horror_jitter(seed_text: str) -> tuple[float, float]:
    """(z-rotation degrees, x-shear factor) for one lyric line, deterministic
    per line so re-rendering the same song produces byte-identical output."""
    rng = random.Random(f"horror-jitter:{seed_text}")
    return round(rng.uniform(-2.0, 2.0), 2), round(rng.uniform(-0.05, 0.05), 3)


_VOWEL_GROUPS = re.compile(r"[aeiouáéíóúüy]+", re.IGNORECASE)


def _word_weight(word: str) -> int:
    """Rough syllable count (vowel groups), so a long word takes longer to
    light up than "la" - closer to how a line is actually sung than an even
    split per word."""
    return max(1, len(_VOWEL_GROUPS.findall(word)))


# the whole line lights up within this long at most: a sung line rarely
# takes more than two bars, even when its caption stays up longer
KARAOKE_MAX_FILL_S = 3.6


_ass_time = subs.ass_time


def ass_escape(text: str) -> str:
    """Make arbitrary lyric text inert inside an ASS Dialogue line (the shared escape: no override tags, no line breaks that could
    start a new event), at most 500 characters."""
    return subs.ass_escape(text)[:500]


def build_ass(width: int, height: int, lyric_clips: list[dict[str, Any]], style: str = "default",
              beats: Optional[list[float]] = None) -> str:
    """The lyric captions as an ASS script. `beats` (seconds) drive the
    "pulse" style; the others ignore them."""
    if style not in LYRIC_STYLES:
        raise RenderError(f"lyric_style must be one of {', '.join(LYRIC_STYLES)}")
    style_vars = _LYRIC_STYLE_ASS[style]
    short = min(width, height)
    if style in ("pop", "pulse", "typewriter", "handwritten", "cinema"):
        fontsize = {"pop": short // 6, "pulse": short // 8, "typewriter": short // 13, "handwritten": short // 8,
                    "cinema": short // 15}[style]
        margin_h = int(width * 0.08)
        margin_v = int(height * {"pop": 0.0, "pulse": 0.24, "typewriter": 0.18, "handwritten": 0.2, "cinema": 0.1}[style]
                       * (1.0 if height > width else 0.6))
        header = _ASS_HEADER.format(width=width, height=height, fontsize=max(24, fontsize), margin_v=margin_v, margin_h=margin_h,
                                    **style_vars)
        if style == "pop":
            header = header.replace(",2,{0},{0},{1},1\n".format(margin_h, margin_v), ",5,{0},{0},{1},1\n".format(margin_h, margin_v))
        lines = [header]
        for clip in lyric_clips:
            start, end = float(clip["start_s"]), float(clip["end_s"])
            text = str(clip.get("text", ""))
            if end <= start or not text.strip():
                continue
            lines.extend(_styled_events(style, clip, start, end, text, beats or []))
        return "\n".join(lines) + "\n"
    if style == "horror":
        # sized from the short side so 16:9 captions are not tiny; lifted
        # above the bottom fifth on vertical video, where the short-video
        # apps draw their own buttons and captions
        fontsize = max(28, min(width, height) // 13)
        margin_v = int(height * (0.2 if height > width else 0.09))
        # 8% side margins: a long line wraps onto two instead of touching
        # the edges of a phone screen
        margin_h = int(width * 0.08)
    elif style == "bold":
        # big: a phone is held at arm's length; centred in the lower half,
        # above where the apps draw their own buttons and captions
        fontsize = max(30, min(width, height) // 10)
        margin_v = int(height * (0.26 if height > width else 0.12))
        margin_h = int(width * 0.07)
    else:
        fontsize = max(28, height // 24)
        margin_v, margin_h = 80, 60
    lines = [_ASS_HEADER.format(width=width, height=height, fontsize=fontsize, margin_v=margin_v, margin_h=margin_h,
                                **style_vars)]
    for clip in lyric_clips:
        start, end = float(clip["start_s"]), float(clip["end_s"])
        text = str(clip.get("text", ""))
        if end <= start or not text.strip():
            continue
        if style == "horror":
            text = text.upper()
        if style == "bold":
            lines.extend(_bold_events(clip, start, end, text))
            continue
        if clip.get("karaoke"):
            words = text.split() or [text]
            if style == "horror":
                fill_cs = max(len(words), int(round(min(0.92 * (end - start), KARAOKE_MAX_FILL_S) * 100)))
                weights = [_word_weight(w) for w in words]
                total_w = sum(weights)
                parts, used = [], 0
                for k, (w, wt) in enumerate(zip(words, weights)):
                    cs = fill_cs - used if k == len(words) - 1 else max(1, int(round(fill_cs * wt / total_w)))
                    used += cs
                    parts.append(f"{{\\k{cs}}}{ass_escape(w)}")
                text_out = " ".join(parts)
            else:
                total_cs = max(1, int(round((end - start) * 100)))
                per_word_cs = max(1, total_cs // len(words))
                text_out = " ".join(f"{{\\k{per_word_cs}}}{ass_escape(w)}" for w in words)
        else:
            text_out = ass_escape(text)
        if style == "horror":
            frz, fax = _horror_jitter(f"{start}:{text}")
            fade_out = 120 if end - start > 0.6 else 0
            text_out = f"{{\\frz{frz}\\fax{fax}\\blur1.2\\fad(90,{fade_out})}}{text_out}"
        lines.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Lyrics,,0,0,0,,{text_out}")
    return "\n".join(lines) + "\n"


def _styled_events(style: str, clip: dict[str, Any], start: float, end: float, text: str, beats: list[float]) -> list[str]:
    """Dialogue events of the typographic styles (pop, pulse, typewriter,
    handwritten, cinema)."""
    ev = "Dialogue: 0,{},{},Lyrics,,0,0,0,,{}"
    if style == "pop":
        words = [w for w in (clip.get("words") or estimate_word_times(text, start, end)) if str(w.get("text", "")).strip()]
        out = []
        for i, w in enumerate(words):
            ws = max(start, float(w["start_s"]))
            we = min(end, float(words[i + 1]["start_s"]) if i + 1 < len(words) else end)
            if we - ws < 0.04:
                continue
            word = ass_escape(str(w["text"]).strip().upper())
            out.append(ev.format(_ass_time(ws), _ass_time(we),
                                 f"{{\\fscx135\\fscy135\\t(0,90,\\fscx100\\fscy100)\\fad(0,40)}}{word}"))
        return out
    if style == "pulse":
        tags = []
        for b in beats:
            if start <= b < end - 0.05:
                t0 = int(round((b - start) * 1000))
                tags.append(f"\\t({t0},{t0 + 70},\\fscx114\\fscy114)\\t({t0 + 70},{t0 + 260},\\fscx100\\fscy100)")
        return [ev.format(_ass_time(start), _ass_time(end), f"{{\\fad(80,80){''.join(tags)}}}{ass_escape(text.upper())}")]
    if style == "typewriter":
        chars = list(text.strip())
        type_s = min(0.75 * (end - start), 0.06 * len(chars))
        cs = max(1, int(round(type_s * 100 / max(1, len(chars)))))
        typed = "".join(f"{{\\ko{cs}}}{ass_escape(c)}" if c.strip() else " " for c in chars)
        return [ev.format(_ass_time(start), _ass_time(end), f"{{\\fad(0,120)}}{typed}")]
    if style == "handwritten":
        rng = random.Random(f"hand:{start}:{text}")
        frz = round(rng.uniform(-3.0, 3.0), 1)
        return [ev.format(_ass_time(start), _ass_time(end),
                          f"{{\\frz{frz}\\fad(260,200)\\blur0.6}}{ass_escape(text)}")]
    # cinema: lower-case title serif, slow fade
    return [ev.format(_ass_time(start), _ass_time(end), f"{{\\fad(400,400)}}{ass_escape(text)}")]


def estimate_word_times(text: str, start: float, end: float) -> list[dict[str, Any]]:
    """Spread the words of a line over [start, end] by rough syllable count
    (the same weights the horror karaoke uses) - the fallback when no
    speech-to-text gave real word timestamps."""
    words = text.split()
    if not words or end <= start:
        return []
    weights = [_word_weight(w) for w in words]
    total = sum(weights)
    out, t = [], start
    for w, wt in zip(words, weights):
        dur = (end - start) * wt / total
        out.append({"text": w, "start_s": round(t, 3), "end_s": round(t + dur, 3)})
        t += dur
    out[-1]["end_s"] = round(end, 3)
    return out


def _bold_events(clip: dict[str, Any], start: float, end: float, text: str) -> list[str]:
    """One Dialogue per spoken word of a "bold" caption: the whole caption
    on screen, the current word highlighted. Word times come from the clip's
    `words` (speech-to-text or the narration's own timing) or, when absent
    and the clip is karaoke, an estimate; a plain clip is one event."""
    words = clip.get("words") or (estimate_word_times(text, start, end) if clip.get("karaoke") else [])
    words = [w for w in words if str(w.get("text", "")).strip()]
    if not words:
        return [f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Lyrics,,0,0,0,,{{\\fad(60,60)}}{ass_escape(text)}"]
    shown = [ass_escape(str(w["text"]).strip()) for w in words]
    events = []
    first = max(start, min(float(words[0]["start_s"]), end))
    if first - start >= 0.05:
        events.append(f"Dialogue: 0,{_ass_time(start)},{_ass_time(first)},Lyrics,,0,0,0,,{' '.join(shown)}")
    for i, w in enumerate(words):
        w_start = max(start, float(w["start_s"]))
        w_end = float(words[i + 1]["start_s"]) if i + 1 < len(words) else end
        w_end = min(end, max(w_end, w_start + 0.04))
        if w_end <= w_start:
            continue
        parts = [f"{{{BOLD_ACTIVE}}}{shown[k]}{{\\r}}" if k == i else shown[k] for k in range(len(shown))]
        events.append(f"Dialogue: 0,{_ass_time(w_start)},{_ass_time(w_end)},Lyrics,,0,0,0,,{' '.join(parts)}")
    return events


# ------------------------------------------------------------ execution --

def run_ffmpeg_with_progress(cmd: list[str], total_duration_s: float, on_progress: Optional[Callable[[float], None]] = None,
                              cwd: Optional[Path] = None, should_cancel: Optional[Callable[[], bool]] = None) -> None:
    """Runs ffmpeg with `-progress pipe:1`, reporting a 0-1 fraction.
    stderr goes to a temporary file (a full stderr pipe nobody reads would
    block ffmpeg forever)."""
    with tempfile.TemporaryFile(mode="w+b") as err:
        proc = procutil.popen(cmd, stdout=procutil.subprocess.PIPE, stderr=err, text=True, cwd=str(cwd) if cwd else None)
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                if should_cancel and should_cancel():
                    raise RenderCancelled("render cancelled")
                m = re.match(r"out_time_(?:ms|us)=(\d+)", line.strip())
                if m and on_progress and total_duration_s > 0:
                    out_s = int(m.group(1)) / 1_000_000.0
                    on_progress(min(1.0, out_s / total_duration_s))
        except BaseException:
            # a cancel, or on_progress raising (a job cancelled through its
            # progress callback, a database error): stop ffmpeg before it
            # writes any more of the output
            hlproc.kill_tree(proc, grace_s=1.0)
            proc.wait()
            raise
        code = proc.wait()
        if code != 0:
            err.seek(0)
            stderr = err.read().decode("utf-8", "replace")
            raise RenderError(f"ffmpeg exited {code}: {stderr[-800:]}")


def _run(cmd: list[str], cwd: Optional[Path] = None) -> None:
    proc = procutil.run(cmd, text=True, cwd=str(cwd) if cwd else None)
    if proc.returncode != 0:
        raise RenderError(f"ffmpeg exited {proc.returncode}: {proc.stderr[-800:]}")


def animated_webp_to_mp4(src: Path, dest: Path, fps: float, work_dir: Path) -> int:
    """ComfyUI's SaveAnimatedWEBP output -> H.264 mp4. ffmpeg's webp decoder
    does not read animated WebP, so Pillow extracts the frames and ffmpeg
    encodes the PNG sequence. Returns the frame count."""
    from PIL import Image, ImageSequence

    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        raise RenderError("ffmpeg not found (install ffmpeg or the imageio-ffmpeg wheel)")
    frames_dir = work_dir / f"frames_{src.stem}"
    frames_dir.mkdir(parents=True, exist_ok=True)
    try:
        n = 0
        with Image.open(src) as im:
            for frame in ImageSequence.Iterator(im):
                rgb = frame.convert("RGB")
                if rgb.width % 2 or rgb.height % 2:
                    rgb = rgb.crop((0, 0, rgb.width - rgb.width % 2, rgb.height - rgb.height % 2))
                rgb.save(frames_dir / f"f{n:05d}.png")
                n += 1
        if n == 0:
            raise RenderError(f"{src.name} has no frames")
        _run([ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-framerate", f"{max(1.0, fps):g}", "-i", "f%05d.png",
              "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dest.resolve())], cwd=frames_dir)
        return n
    finally:
        shutil.rmtree(frames_dir, ignore_errors=True)


def _render_graphic_clip(clip: dict[str, Any], out_clip: Path, width: int, height: int, fps: int, frames: int,
                         should_cancel: Optional[Callable[[], bool]], progress: Callable[[float], None]) -> None:
    """A graphic shot as an H.264 clip of the montage's size, `frames` frames from where this clip begins
    inside the graphic's own time (a shot the cut split resumes without a jump)."""
    from . import motion_graphics as mg

    try:
        mg.render_video(clip["graphic"], out_clip, width=width, height=height, fps=fps, frames=frames,
                        start_frame=int(round(float(clip.get("graphic_offset_s") or 0.0) * fps)), alpha=False,
                        progress=progress, should_cancel=should_cancel)
    except mg.GraphicCancelled:
        raise RenderCancelled("render cancelled") from None
    except mg.GraphicError as exc:
        raise RenderError(f"graphic clip: {exc}") from None


def _render_overlay_track(clips: list[dict[str, Any]], out: Path, width: int, height: int, fps: int, total_s: float,
                          should_cancel: Optional[Callable[[], bool]], progress: Callable[[float], None]) -> Path:
    from . import motion_graphics as mg

    inside = [dict(c, end_s=min(float(c["end_s"]), total_s)) for c in clips if float(c["start_s"]) < total_s - 0.05]
    if not inside:
        raise RenderError("every overlay starts after the end of the cut")
    try:
        mg.render_overlay_track(inside, out, width=width, height=height, fps=fps, progress=progress, should_cancel=should_cancel)
    except mg.GraphicCancelled:
        raise RenderCancelled("render cancelled") from None
    except mg.GraphicError as exc:
        raise RenderError(f"graphics track: {exc}") from None
    return out


MIN_RANGE_S = 0.2


def range_window(time_range: Any, total_s: float) -> Optional[tuple[float, float]]:
    """A validated (start_s, end_s) inside the edit (the end clamped to its
    length), or None for the whole edit."""
    if time_range is None:
        return None
    if not isinstance(time_range, (list, tuple)) or len(time_range) != 2:
        raise RenderError("range must be [start_s, end_s]")
    try:
        start, end = float(time_range[0]), float(time_range[1])
    except (TypeError, ValueError):
        raise RenderError("range must be [start_s, end_s]") from None
    if not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end <= start:
        raise RenderError("range must be [start_s, end_s] with 0 <= start_s < end_s")
    end = min(end, total_s)
    if end - start < MIN_RANGE_S:
        raise RenderError(f"range must cover at least {MIN_RANGE_S} s of the edit (the edit is {total_s:.2f} s long)")
    if start <= 1e-6 and end >= total_s - 1e-6:
        return None
    return start, end


def _dip_frames(transition: dict[str, Any], fps: int) -> int:
    """Whole frames a dip/flash takes (split between the two clips)."""
    return max(2, int(round(transition_duration(transition, fps) * fps)))


def _fade_clip_file(ffmpeg: str, path: Path, fade_vf: str) -> None:
    """Applies `clip_fade_vf` filters to a clip that was drawn elsewhere (a graphic shot)."""
    faded = path.with_name(f"{path.stem}_faded.mp4")
    _run([ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-i", str(path), "-vf", f"{fade_vf},format=yuv420p", "-an",
          "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(faded)])
    faded.replace(path)


def render_timeline(
    timeline: dict[str, Any],
    asset_path_for: Callable[[str], Path],
    work_dir: Path,
    out_path: Path,
    quality: str = "preview",
    progress: Optional[Callable[[float, Optional[str]], None]] = None,
    should_cancel: Optional[Callable[[], bool]] = None,
    beat_audio_path: Optional[Path] = None,
    stem_paths: Optional[dict[str, Path]] = None,
    time_range: Optional[Any] = None,
) -> dict[str, Any]:
    """Renders the timeline (or only `time_range` = [start_s, end_s] of it:
    the clips that overlap it, the first and last trimmed, the lyrics
    shifted and the song seeked) to `out_path`. On any failure, cancel
    included, a partial `out_path` is removed.
    `beat_audio_path`: the song's drums stem, when it was split - the
    "kick" beat effects read the bass drum there instead of in the mix.
    `stem_paths`: every stem of the song, for effects driven by one stem
    ("vocals", "bass"...); without it they fall back to the mix's kick."""
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        raise RenderError("ffmpeg not found (install ffmpeg or the imageio-ffmpeg wheel)")
    if quality not in QUALITY_PRESETS:
        raise ValueError(f"unknown quality '{quality}'; use 'preview' or 'final'")

    preset_cfg = QUALITY_PRESETS[quality]
    width, height = _scaled_resolution(timeline["width"], timeline["height"], preset_cfg["short_side"])
    fps = int(timeline["fps"])
    finishing = validate_finishing(timeline.get("finishing"))

    visual = next((t for t in timeline["tracks"] if t["type"] == "visual"), None)
    if not visual or not visual["clips"]:
        raise RenderError("timeline has no visual clips to render")
    clips = visual["clips"]
    durations = [float(c["duration_s"]) for c in clips]
    starts = [sum(durations[:i]) for i in range(len(clips))]
    total_duration = sum(durations)
    window = range_window(time_range, total_duration)
    seg_start, seg_end = window if window else (0.0, total_duration)
    work_dir.mkdir(parents=True, exist_ok=True)
    work_dir = work_dir.resolve()

    def report(frac: float, msg: Optional[str] = None) -> None:
        if progress:
            progress(frac, msg)

    def check_cancel() -> None:
        if should_cancel and should_cancel():
            raise RenderCancelled("render cancelled")

    # the transition entering clip 0 is never rendered (nothing precedes it)
    transitions = [{"type": "cut"}] + [c.get("transition_in") or {"type": "cut"} for c in clips[1:]]

    # the clips to render: (timeline index, start in the output, length,
    # seconds cut off its head, seconds cut off its tail); a range render
    # trims the first and last, a full render takes every clip whole
    half_frame = 0.5 / fps
    picked: list[tuple[int, float, float, float, float]] = []
    for i, (s, d) in enumerate(zip(starts, durations)):
        a, b = max(s, seg_start), min(s + d, seg_end)
        if b - a >= half_frame:
            picked.append((i, a - seg_start, b - a, max(0.0, a - s), max(0.0, s + d - b)))
    if not picked:
        raise RenderError("the range holds no clip")
    n = len(picked)

    # Everything on the frame grid: each clip starts on the frame nearest its
    # beat and lasts a whole number of frames, and (joined with crossfades)
    # is rendered one overlap + one spare frame longer. Float seconds drift
    # as they accumulate, and an xfade whose outgoing clip ends a fraction of
    # a frame before the overlap does silently ends the whole chain.
    start_frames = [int(round(rel * fps)) for _, rel, _, _, _ in picked]
    start_frames.append(int(round((seg_end - seg_start) * fps)))
    clip_frames = [max(1, start_frames[k + 1] - start_frames[k]) for k in range(n)]
    out_frames = start_frames[0] + sum(clip_frames)
    out_duration = out_frames / fps

    # Only crossfades need a blending join (xfade, or the overlay fallback on
    # an ffmpeg without it). Dips and flashes are colour fades inside the two
    # clips around the cut, so a timeline of cuts, dips and flashes is joined
    # with the concat demuxer (-c copy: fast and on the beat to the frame).
    local = [transitions[picked[k][0]] if k > 0 else {"type": "cut"} for k in range(n)]
    needs_join = any(t.get("type", "cut") == "crossfade" for t in local[1:])
    overlap_frames = [max(1, int(round(transition_duration(t, fps) * fps))) if t.get("type") == "crossfade" else 1
                      for t in local]
    grid_durations = [f / fps for f in clip_frames]
    grid_transitions = [dict(t, duration_s=overlap_frames[k] / fps) if t.get("type") == "crossfade" else {"type": "cut"}
                        for k, t in enumerate(local)]

    def fades(k: int) -> tuple[Optional[tuple[str, int]], Optional[tuple[str, int]]]:
        i, _, _, head, tail = picked[k]
        half = max(1, clip_frames[k] // 2)
        fade_in = fade_out = None
        t_in = transitions[i]
        if t_in.get("type") in FADE_COLORS and head < half_frame:
            total = _dip_frames(t_in, fps)
            fade_in = (FADE_COLORS[t_in["type"]], min(half, total - total // 2))
        t_out = transitions[i + 1] if i + 1 < len(clips) else {}
        if t_out.get("type") in FADE_COLORS and tail < half_frame:
            fade_out = (FADE_COLORS[t_out["type"]], min(half, _dip_frames(t_out, fps) // 2))
        return fade_in, fade_out

    hits: list[tuple[float, float]] = []  # in song time
    fx = finishing.get("beat_fx")
    if fx and timeline.get("audio_asset_id"):
        from . import audio as audio_mod  # numpy-only; only a render with beat effects pays for it
        try:
            source = fx.get("source") or "kick"
            stem = (stem_paths or {}).get(source) if source in STEM_HIT_SOURCE else None
            if stem:
                beat_src, source = stem, STEM_HIT_SOURCE[source]
            elif source in STEM_HIT_SOURCE:
                beat_src, source = beat_audio_path or asset_path_for(timeline["audio_asset_id"]), "kick"
            else:
                beat_src = beat_audio_path if (beat_audio_path and source == "kick") else asset_path_for(timeline["audio_asset_id"])
            samples = audio_mod.decode_to_mono(beat_src)
            hits = audio_mod.beat_hits(samples, source)
        except Exception:  # noqa: BLE001 - an unreadable song renders without the effect, not at all
            hits = []

    try:
        clip_paths: list[Path] = []
        upright: dict[Path, Path] = {}
        source_adjustments: list[dict[str, Any]] = []
        for k, (i, _rel, _dur, head, tail) in enumerate(picked):
            check_cancel()
            clip = clips[i]
            out_clip = work_dir / f"clip_{k:03d}.mp4"
            frames = clip_frames[k]
            if needs_join and k + 1 < n:
                frames += overlap_frames[k + 1] + 1
            duration = frames / fps
            fade_in, fade_out = fades(k)
            fade_vf = clip_fade_vf(frames, fade_in, fade_out, out_end_frame=clip_frames[k])
            hit_vf = (build_beat_fx_vf(fx, clip_hits(hits, start_frames[k] / fps + seg_start, duration), width, height, fps)
                      if hits else "")
            extra = ",".join(v for v in (hit_vf, fade_vf) if v)
            framing = finishing.get("framing") or "fill"
            focus = (float(clip.get("focus_x", 0.5)), float(clip.get("focus_y", 0.5)))
            if clip["kind"] == "graphic":
                graphic_clip = dict(clip, graphic_offset_s=float(clip.get("graphic_offset_s") or 0.0) + head) if head else clip
                _render_graphic_clip(graphic_clip, out_clip, width, height, fps, frames, should_cancel,
                                     lambda f, k=k: report(0.05 + 0.55 * (k + f) / n, f"drawing graphic {k + 1}/{n}"))
                if fade_vf:
                    _fade_clip_file(ffmpeg, out_clip, fade_vf)
                clip_paths.append(out_clip)
                report(0.05 + 0.55 * (k + 1) / n, f"rendered clip {k + 1}/{n}")
                continue
            src = asset_path_for(clip["asset_id"])
            if clip["kind"] == "video":
                from .audio import probe_duration_s
                source_s = probe_duration_s(src)
                fit = clip.get("source_fit") or ("error" if clip.get("synced") else "stretch")
                trim = float(clip.get("trim_start_s", 0.0)) + head
                available = (source_s or duration) - trim
                if available + 1 / fps < duration:
                    source_adjustments.append({"asset_id": clip["asset_id"], "source_fit": fit,
                                               "available_s": round(available, 3), "target_s": round(duration, 3)})
                cmd = build_video_clip_cmd(ffmpeg, src, out_clip, width, height, fps, duration, trim,
                                           extra_vf=extra, framing=framing, focus=focus, source_duration_s=source_s,
                                           source_fit=fit)
            else:
                if src not in upright:
                    upright[src] = upright_still(src, work_dir, f"still_{len(upright):03d}")
                d = durations[i]
                span = (head / d, 1.0 - tail / d) if d > 0 else (0.0, 1.0)
                cmd = build_image_clip_cmd(ffmpeg, upright[src], out_clip, width, height, fps, duration, clip.get("ken_burns"),
                                           extra_vf=extra, framing=framing, focus=focus,
                                           progress_range=span if (head or tail) else (0.0, 1.0))
            _run(cmd)
            clip_paths.append(out_clip)
            report(0.05 + 0.55 * (k + 1) / n, f"rendered clip {k + 1}/{n}")

        check_cancel()
        concatenated = work_dir / "concatenated.mp4"
        if not needs_join:
            list_file = work_dir / "concat_list.txt"
            list_file.write_text(concat_list_text(clip_paths), encoding="utf-8")
            _run(build_concat_cmd(ffmpeg, list_file, concatenated))
        else:
            join = build_xfade_cmd if ffmpeg_has_filter(ffmpeg, "xfade") else build_overlay_fade_cmd
            _run(join(ffmpeg, clip_paths, grid_durations, grid_transitions, concatenated, fps=fps))
        report(0.65, "joined clips")

        def shifted(a: float, b: float) -> Optional[tuple[float, float]]:
            """[a, b] of the edit in the output's time, or None outside it."""
            a, b = max(0.0, a - seg_start), min(out_duration, b - seg_start)
            return (a, b) if b - a >= 0.05 else None

        lyrics_track = next((t for t in timeline["tracks"] if t["type"] == "lyrics"), None)
        lyric_clips = list(lyrics_track["clips"]) if lyrics_track else []
        windows = graphic_caption_windows(timeline)
        if window:
            moved = []
            for lc in lyric_clips:
                span = shifted(float(lc["start_s"]), float(lc["end_s"]))
                if span:
                    words = [dict(w, start_s=max(0.0, float(w["start_s"]) - seg_start), end_s=max(0.0, float(w["end_s"]) - seg_start))
                             for w in (lc.get("words") or [])]
                    moved.append(dict(lc, start_s=round(span[0], 3), end_s=round(span[1], 3), **({"words": words} if words else {})))
            lyric_clips = moved
            windows = [w for w in (shifted(a, b) for a, b in windows) if w]
        if windows:
            lyric_clips = drop_covered_captions(lyric_clips, windows)
        ass_name = None
        if lyric_clips:
            ass_name = "lyrics.ass"
            lyric_style = finishing.get("lyric_style", "default")
            beats: list[float] = []
            if lyric_style == "pulse" and timeline.get("audio_asset_id"):
                try:
                    from . import audio as audio_mod
                    beats = [t for t, _ in audio_mod.beat_hits(audio_mod.decode_to_mono(asset_path_for(timeline["audio_asset_id"])), "beats")]
                except Exception:  # noqa: BLE001 - an unreadable song: the line just doesn't pulse
                    beats = []
                if window:
                    beats = [t - seg_start for t in beats if seg_start <= t < seg_end]
            (work_dir / ass_name).write_text(build_ass(width, height, lyric_clips, style=lyric_style, beats=beats),
                                             encoding="utf-8")
            fonts_out = work_dir / "fonts"
            fonts_out.mkdir(exist_ok=True)
            for ttf in FONTS_DIR.glob("*/*.ttf"):
                shutil.copyfile(ttf, fonts_out / ttf.name)

        overlay_path = None
        graphics_track = next((t for t in timeline["tracks"] if t.get("type") == "graphics"), None)
        overlay_clips = list(graphics_track["clips"]) if graphics_track else []
        if window:
            overlay_clips = [dict(c, start_s=span[0], end_s=span[1]) for c in overlay_clips
                             if (span := shifted(float(c["start_s"]), float(c["end_s"])))]
        if overlay_clips:
            check_cancel()
            overlay_path = _render_overlay_track(overlay_clips, work_dir / "graphics.mov", width, height, fps, out_duration,
                                                 should_cancel, lambda f: report(0.6 + 0.05 * f, "drawing overlays"))

        audio_path = asset_path_for(timeline["audio_asset_id"]) if timeline.get("audio_asset_id") else None

        # a glitch on each flash, from the clip's start on the output's grid
        glitch_points: list[tuple[float, float]] = []
        for k, (i, _rel, dur, head, _tail) in enumerate(picked):
            if transitions[i].get("type") == "flash_white" and head < half_frame:
                glitch_points.append((start_frames[k] / fps, dur))
        finishing_vf = build_finishing_vf(finishing, width, height, glitch_points)
        if finishing.get("drawings"):
            finishing_vf += f",fps={fps:g}"       # held drawings, on the film's own frame rate

        def ffmpeg_progress(frac: float) -> None:
            report(0.65 + 0.35 * frac, "encoding with audio and lyrics")

        run_ffmpeg_with_progress(
            build_mux_cmd(ffmpeg, concatenated, audio_path.resolve() if audio_path else None, ass_name, out_path.resolve(),
                          preset_cfg["preset"], preset_cfg["crf"], preset_cfg["audio_bitrate"], finishing_vf=finishing_vf,
                          overlay_path=overlay_path, duration_s=out_duration, audio_start_s=seg_start),
            out_duration, ffmpeg_progress, cwd=work_dir, should_cancel=should_cancel,
        )
    except BaseException:
        out_path.unlink(missing_ok=True)
        raise
    report(1.0, "done")
    result = {"path": str(out_path), "width": width, "height": height, "fps": fps, "duration_s": round(out_duration, 3),
              "source_adjustments": source_adjustments}
    if window:
        result["range"] = [round(seg_start, 3), round(seg_end, 3)]
    return result
