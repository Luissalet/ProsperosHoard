"""Shots animated by layers: a picture becomes a shot with exact timing and no model.

A video model moves a face well and counts badly: asked for three knocks it gives two, or none on the frame where
the sound has to fall. Here a shot is a list of layers cut from stills (`cut_out`: the picture minus the same picture
without the thing that moves), with keys, damped swings, shakes, falling dust, a camera, an iris and the light, all in
seconds, so what is seen and what is heard are written in the same place.

    {"width": 1920, "height": 1080, "fps": 24, "hold": 2, "duration": 2.5,
     "layers": [{"image": "a_1"},
                {"image": "a_1", "minus": "a_2", "pivot": [960, 80], "swing": {"hits": [0.4, 1.1], "deg": 3}},
                {"image": "a_3", "keys": [{"t": 0, "y": 160}, {"t": 0.4, "y": 0, "ease": "in"}]}],
     "dust": [{"at": 0.4, "x": 980, "y": 300, "w": 220, "count": 70}],
     "shake": [{"at": 0.4, "px": 9}]}

* `hold`: frames each drawing is held. 2 at 24 fps is how puppets are shot; 1 is smooth.
* A layer sits at (`x`, `y`) in the world, `depth` 1 moves with the camera and less moves less. `keys` move it from
  there: x, y, rot (degrees), scale, opacity. `frames` changes its picture at a time, with `fade_s` if wanted.
* `camera` keys: the point of the world at the centre of the frame and the zoom.
* Everything is deterministic: the same shot gives the same frames.
"""

from __future__ import annotations

import math
import subprocess
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

import numpy as np
from PIL import Image, ImageFilter

from . import procutil

MAX_LAYERS, MAX_SECONDS, MAX_SIDE = 60, 60.0, 4096
EASES: dict[str, Callable[[float], float]] = {
    "linear": lambda p: p,
    "in": lambda p: p * p * p,
    "out": lambda p: 1 - (1 - p) ** 3,
    "in_out": lambda p: p * p * (3 - 2 * p),
    "hold": lambda p: 0.0,
}
LAYER_VALUES = {"x": 0.0, "y": 0.0, "rot": 0.0, "scale": 1.0, "opacity": 1.0}


class LayerShotError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# ------------------------------------------------------------------ spec

def _num(value: Any, where: str, lo: float, hi: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not lo <= value <= hi:
        raise LayerShotError("bad_shot", f"{where} must be a number from {lo:g} to {hi:g}")
    return float(value)


def _list(value: Any, where: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(v, dict) for v in value):
        raise LayerShotError("bad_shot", f"{where} must be a list of objects")
    return value


def _keys(raw: Any, where: str, names: dict[str, tuple[float, float]]) -> list[dict[str, Any]]:
    out = []
    for i, key in enumerate(_list(raw, where)):
        unknown = set(key) - set(names) - {"t", "ease"}
        if unknown:
            raise LayerShotError("bad_shot", f"{where}[{i}]: unknown {', '.join(sorted(unknown))}")
        if key.get("ease", "in_out") not in EASES:
            raise LayerShotError("bad_shot", f"{where}[{i}].ease is one of {', '.join(EASES)}")
        out.append({"t": _num(key.get("t", 0), f"{where}[{i}].t", 0, MAX_SECONDS), "ease": key.get("ease", "in_out"),
                    **{n: _num(key[n], f"{where}[{i}].{n}", *names[n]) for n in names if key.get(n) is not None}})
    return sorted(out, key=lambda k: k["t"])


def clean(raw: Any) -> dict[str, Any]:
    """A layer shot, checked and with its defaults. Pictures stay as the caller names them (asset ids or paths)."""
    if not isinstance(raw, dict):
        raise LayerShotError("bad_shot", "the shot must be an object")
    width, height = (int(_num(raw.get(k, d), k, 64, MAX_SIDE)) // 2 * 2 for k, d in (("width", 1920), ("height", 1080)))
    fps = int(_num(raw.get("fps", 24), "fps", 1, 60))
    shot: dict[str, Any] = {"width": width, "height": height, "fps": fps, "hold": int(_num(raw.get("hold", 2), "hold", 1, 12)),
                            "duration": _num(raw.get("duration", 3), "duration", 1 / fps, MAX_SECONDS), "seed": int(raw.get("seed") or 0),
                            "flicker": _num(raw.get("flicker", 0), "flicker", 0, 0.3), "boil": _num(raw.get("boil", 0), "boil", 0, 6)}
    far = (-1e5, 1e5)
    layers = _list(raw.get("layers"), "layers")
    if not 1 <= len(layers) <= MAX_LAYERS:
        raise LayerShotError("bad_shot", f"a shot has from 1 to {MAX_LAYERS} layers")
    shot["layers"] = []
    for i, layer in enumerate(layers):
        w = f"layers[{i}]"
        frames = _list(layer.get("frames"), f"{w}.frames") or ([{"t": 0, "image": layer.get("image")}] if layer.get("image") else [])
        if not frames or any(not isinstance(f.get("image"), str) or not f["image"] for f in frames):
            raise LayerShotError("bad_shot", f"{w} needs an image (or frames with one each)")
        pivot = layer.get("pivot")
        if pivot is not None and (not isinstance(pivot, (list, tuple)) or len(pivot) != 2):
            raise LayerShotError("bad_shot", f"{w}.pivot is [x, y] in the picture")
        swing = layer.get("swing") or None
        if swing is not None:
            swing = {"hits": sorted(_num(t, f"{w}.swing.hits", 0, MAX_SECONDS) for t in swing.get("hits") or [0]),
                     "deg": _num(swing.get("deg", 3), f"{w}.swing.deg", -90, 90), "period": _num(swing.get("period", 0.9), f"{w}.swing.period", 0.05, 20),
                     "decay": _num(swing.get("decay", 1.2), f"{w}.swing.decay", 0.02, 60)}
        shot["layers"].append({
            "frames": sorted(({"t": _num(f.get("t", 0), f"{w}.frames.t", 0, MAX_SECONDS), "image": f["image"]} for f in frames), key=lambda f: f["t"]),
            "fade_s": _num(layer.get("fade_s", 0), f"{w}.fade_s", 0, 20), "minus": layer.get("minus") or None,
            "cut": {k: _num(v, f"{w}.cut.{k}", 0, 400) for k, v in (layer.get("cut") or {}).items() if k in ("threshold", "feather", "grow", "smallest")},
            "box": [_num(v, f"{w}.box", *far) for v in layer["box"]] if layer.get("box") else None,
            "pivot": [_num(v, f"{w}.pivot", *far) for v in pivot] if pivot is not None else None, "swing": swing,
            "depth": _num(layer.get("depth", 1), f"{w}.depth", 0, 4), "blur": _num(layer.get("blur", 0), f"{w}.blur", 0, 60),
            **{n: _num(layer.get(n, d), f"{w}.{n}", *far) for n, d in LAYER_VALUES.items()},
            "keys": _keys(layer.get("keys"), f"{w}.keys", {"x": far, "y": far, "rot": (-3600, 3600), "scale": (0.001, 60), "opacity": (0, 1)})})
    shot["camera"] = _keys(raw.get("camera"), "camera", {"x": far, "y": far, "zoom": (0.01, 40), "rot": (-360, 360)})
    shot["light"] = _keys(raw.get("light"), "light", {"gain": (0, 4)})
    shot["iris"] = _keys(raw.get("iris"), "iris", {"x": far, "y": far, "r": (0, 8000), "feather": (0, 2000)})
    shot["shake"] = [{"at": _num(s.get("at", 0), "shake.at", 0, MAX_SECONDS), "px": _num(s.get("px", 8), "shake.px", 0, 400),
                      "decay": _num(s.get("decay", 0.18), "shake.decay", 0.01, 10)} for s in _list(raw.get("shake"), "shake")]
    shot["dust"] = []
    for i, d in enumerate(_list(raw.get("dust"), "dust")):
        w = f"dust[{i}]"
        colour = str(d.get("color") or "#e9dcc3")
        if len(colour) != 7 or colour[0] != "#":
            raise LayerShotError("bad_shot", f"{w}.color is #rrggbb")
        shot["dust"].append({"at": _num(d.get("at", 0), f"{w}.at", 0, MAX_SECONDS), "x": _num(d.get("x", width / 2), f"{w}.x", *far), "y": _num(d.get("y", 0), f"{w}.y", *far),
                             "w": _num(d.get("w", 200), f"{w}.w", 0, 1e4), "count": int(_num(d.get("count", 60), f"{w}.count", 1, 1500)),
                             "size": _num(d.get("size", 3), f"{w}.size", 0.3, 60), "up": _num(d.get("up", 0), f"{w}.up", -6000, 6000), "spread": _num(d.get("spread", 60), f"{w}.spread", 0, 6000),
                             "gravity": _num(d.get("gravity", 900), f"{w}.gravity", -6000, 6000), "fine": _num(d.get("fine", 0.6), f"{w}.fine", 0, 1),
                             "life": _num(d.get("life", 1.6), f"{w}.life", 0.05, 30), "opacity": _num(d.get("opacity", 0.9), f"{w}.opacity", 0, 1),
                             "floor": None if d.get("floor") is None else _num(d["floor"], f"{w}.floor", *far), "color": colour})
    return shot


def pictures(shot: dict[str, Any]) -> list[str]:
    """Every picture a (clean) shot reads."""
    names = [f["image"] for layer in shot["layers"] for f in layer["frames"]] + [layer["minus"] for layer in shot["layers"] if layer["minus"]]
    return list(dict.fromkeys(names))


# --------------------------------------------------------------- cutting

def cut_out(picture: Image.Image, plate: Image.Image, threshold: float = 22, feather: float = 1.6, grow: float = 2, smallest: float = 400,
            box: Optional[list[float]] = None) -> Image.Image:
    """What `picture` has and `plate` (the same picture without it) does not, on transparent. `smallest` drops specks under that many pixels."""
    from scipy import ndimage

    if plate.size != picture.size:
        plate = plate.resize(picture.size, Image.LANCZOS)
    a, b = (np.asarray(im.convert("RGB").filter(ImageFilter.GaussianBlur(1.2)), dtype=np.float32) for im in (picture, plate))
    mask = np.abs(a - b).max(axis=2) > threshold
    if box:
        inside = np.zeros_like(mask)
        x0, y0, x1, y1 = (int(max(0, v)) for v in box)
        inside[y0:y1, x0:x1] = True
        mask &= inside
    mask = ndimage.binary_closing(mask, iterations=4)
    mask = ndimage.binary_fill_holes(ndimage.binary_opening(mask, iterations=1))
    labels, n = ndimage.label(mask)
    if n:
        sizes = ndimage.sum_labels(mask, labels, np.arange(1, n + 1))
        mask = np.isin(labels, 1 + np.flatnonzero(sizes >= smallest))
    if grow >= 1:
        mask = ndimage.binary_dilation(mask, iterations=int(grow))
    alpha = ndimage.gaussian_filter(mask.astype(np.float32), feather) if feather else mask.astype(np.float32)
    out = picture.convert("RGBA")
    out.putalpha(Image.fromarray((np.clip(alpha, 0, 1) * 255).astype(np.uint8)))
    return out


# --------------------------------------------------------------- drawing

def value_at(keys: list[dict[str, Any]], name: str, t: float, default: float) -> float:
    """The value of a keyed parameter at `t`: held before its first key and after its last; the ease is the arriving key's."""
    known = [k for k in keys if name in k]
    if not known:
        return default
    if t <= known[0]["t"]:
        return known[0][name]
    for a, b in zip(known, known[1:]):
        if t < b["t"]:
            return a[name] + (b[name] - a[name]) * EASES[b["ease"]]((t - a["t"]) / (b["t"] - a["t"]))
    return known[-1][name]


def swing_deg(swing: Optional[dict[str, Any]], t: float) -> float:
    if not swing:
        return 0.0
    total = 0.0
    for i, hit in enumerate(swing["hits"]):
        if t >= hit:
            dt = t - hit
            total += (-1) ** i * swing["deg"] * math.exp(-dt / swing["decay"]) * math.sin(2 * math.pi * dt / swing["period"])
    return total


class _Dust:
    """The crumbs and the fine dust of one blow, each with its own path."""

    def __init__(self, spec: dict[str, Any], seed: int):
        rng = np.random.default_rng(seed)
        n = spec["count"]
        fine = rng.random(n) < spec["fine"]
        self.spec, self.colour = spec, np.array([int(spec["color"][i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)
        self.x = spec["x"] + (rng.random(n) - 0.5) * spec["w"]
        self.y = spec["y"] + rng.normal(0, 6, n)
        self.vx = rng.normal(0, spec["spread"], n) * np.where(fine, 0.5, 1)
        self.vy = -spec["up"] * (0.35 + 0.65 * rng.random(n)) + rng.normal(0, spec["spread"] * 0.3, n)
        self.gravity = spec["gravity"] * np.where(fine, 0.12, 1.0)
        self.drag = np.where(fine, 2.6, 0.25)
        self.radius = spec["size"] * np.where(fine, 0.25 + 0.45 * rng.random(n), 0.6 + 1.2 * rng.random(n) ** 2)
        self.life = spec["life"] * (0.5 + 0.5 * rng.random(n)) * np.where(fine, 1.5, 1.0)
        self.alpha = spec["opacity"] * np.where(fine, 0.25 + 0.4 * rng.random(n), 0.75 + 0.25 * rng.random(n))
        self.shade = 0.62 + 0.38 * rng.random(n)

    def draw(self, canvas: np.ndarray, t: float, place: Callable[[np.ndarray, np.ndarray], tuple[np.ndarray, np.ndarray]], zoom: float) -> None:
        dt = t - self.spec["at"]
        if dt < 0:
            return
        k = self.drag
        ease = (1 - np.exp(-k * dt)) / k
        x = self.x + self.vx * ease
        y = self.y + self.vy * ease + self.gravity / k * (dt - ease)
        fade = np.clip((self.life - dt) / (0.35 * self.life), 0, 1)
        if self.spec["floor"] is not None:                       # lands and stays there
            landed = y >= self.spec["floor"]
            y = np.minimum(y, self.spec["floor"])
            fade = np.where(landed, np.maximum(fade, 0.55), fade)
        u, v = place(x, y)
        h, w = canvas.shape[:2]
        for i in np.flatnonzero((fade > 0.01) & (u > -40) & (u < w + 40) & (v > -40) & (v < h + 40)):
            r = max(0.6, float(self.radius[i]) * zoom)
            m = int(math.ceil(r + 1.5))
            cx, cy = int(math.floor(u[i])), int(math.floor(v[i]))
            x0, x1, y0, y1 = max(0, cx - m), min(w, cx + m + 1), max(0, cy - m), min(h, cy + m + 1)
            if x0 >= x1 or y0 >= y1:
                continue
            gy, gx = np.mgrid[y0:y1, x0:x1]
            cover = np.clip(r + 0.5 - np.hypot(gx + 0.5 - u[i], gy + 0.5 - v[i]), 0, 1) * self.alpha[i] * fade[i]
            patch = canvas[y0:y1, x0:x1]
            patch += (self.colour * self.shade[i] - patch) * cover[..., None]


def frames(shot: dict[str, Any], load: Callable[[str], Image.Image], on_progress: Optional[Callable[[float], None]] = None) -> Iterator[np.ndarray]:
    """The frames of a clean shot, uint8 RGB. `load` gives the picture of a name."""
    W, H, fps, hold = shot["width"], shot["height"], shot["fps"], shot["hold"]
    total = max(1, round(shot["duration"] * fps))
    home = (W / 2, H / 2)

    @lru_cache(maxsize=None)
    def source(index: int, name: str, level: int) -> Image.Image:
        layer = shot["layers"][index]
        if level:
            im = source(index, name, 0)
            return im.reduce(2 ** level)
        im = load(name)
        if layer["minus"]:
            im = cut_out(im, load(layer["minus"]), box=layer["box"], **layer["cut"])
        elif layer["box"]:
            im = im.convert("RGBA")
            keep = Image.new("L", im.size, 0)
            keep.paste(255, tuple(int(v) for v in layer["box"]))
            im.putalpha(Image.fromarray(np.minimum(np.asarray(im.getchannel("A")), np.asarray(keep.filter(ImageFilter.GaussianBlur(layer["cut"].get("feather", 0)))))))
        im = im.convert("RGBA")
        return im.filter(ImageFilter.GaussianBlur(layer["blur"])) if layer["blur"] else im

    dusts = [_Dust(d, shot["seed"] * 977 + i) for i, d in enumerate(shot["dust"])]
    frame: Optional[np.ndarray] = None
    for n in range(total):
        if frame is not None and n % hold:
            yield frame
            continue
        t, step = n / fps, n // hold
        rng = np.random.default_rng(shot["seed"] * 7919 + step)
        cx, cy = value_at(shot["camera"], "x", t, home[0]), value_at(shot["camera"], "y", t, home[1])
        zoom, turn = value_at(shot["camera"], "zoom", t, 1.0), math.radians(value_at(shot["camera"], "rot", t, 0.0))
        push = np.zeros(2)
        for s in shot["shake"]:
            if t >= s["at"] - 1e-9:
                angle = rng.random() * 2 * math.pi
                push += s["px"] * math.exp(-(t - s["at"]) / s["decay"]) * np.array([0.55 * math.cos(angle), math.sin(angle)])
        if shot["boil"]:
            push += rng.normal(0, shot["boil"], 2)
        cos_c, sin_c = math.cos(turn) / zoom, math.sin(turn) / zoom
        canvas = np.zeros((H, W, 3), dtype=np.float32)
        for index, layer in enumerate(shot["layers"]):
            opacity = layer["opacity"] * value_at(layer["keys"], "opacity", t, 1.0)
            if opacity <= 0.002:
                continue
            depth = layer["depth"]
            ex, ey = home[0] + (cx - home[0]) * depth, home[1] + (cy - home[1]) * depth
            scale = layer["scale"] * value_at(layer["keys"], "scale", t, 1.0)
            rot = math.radians(layer["rot"] + value_at(layer["keys"], "rot", t, 0.0) + swing_deg(layer["swing"], t))
            lx, ly = layer["x"] + value_at(layer["keys"], "x", t, 0.0), layer["y"] + value_at(layer["keys"], "y", t, 0.0)
            now = [f for f in layer["frames"] if f["t"] <= t + 1e-9] or layer["frames"][:1]
            shown = [(now[-1]["image"], 1.0)]
            if layer["fade_s"] and len(now) > 1 and t - now[-1]["t"] < layer["fade_s"]:
                shown = [(now[-2]["image"], 1.0), (now[-1]["image"], (t - now[-1]["t"]) / layer["fade_s"])]
            size = zoom * scale
            level = max(0, min(5, int(math.floor(math.log2(1 / size))))) if size < 0.75 else 0
            for name, share in shown:
                if share <= 0:
                    continue
                im = source(index, name, level)
                full = source(index, name, 0)
                px, py = layer["pivot"] or (full.width / 2, full.height / 2)
                # output pixel -> world -> picture, all in one affine map
                c, s = math.cos(-rot) / scale, math.sin(-rot) / scale
                ox, oy = -(W / 2 + push[0]), -(H / 2 + push[1])
                wx = (cos_c, -sin_c, cos_c * ox - sin_c * oy + ex - lx - px)
                wy = (sin_c, cos_c, sin_c * ox + cos_c * oy + ey - ly - py)
                q = 2.0 ** -level
                m = [(c * wx[i] - s * wy[i]) * q for i in range(3)] + [(s * wx[i] + c * wy[i]) * q for i in range(3)]
                m[2] += px * q
                m[5] += py * q
                corners = [(m[0] * u + m[1] * v + m[2], m[3] * u + m[4] * v + m[5]) for u, v in ((0, 0), (W, 0), (0, H), (W, H))]
                if max(p[0] for p in corners) < 0 or min(p[0] for p in corners) > im.width or max(p[1] for p in corners) < 0 or min(p[1] for p in corners) > im.height:
                    continue
                still = abs(m[0] - 1) + abs(m[1]) + abs(m[2]) + abs(m[3]) + abs(m[4] - 1) + abs(m[5]) < 1e-6 and im.size == (W, H)
                placed = np.asarray(im if still else im.transform((W, H), Image.AFFINE, m, resample=Image.BICUBIC), dtype=np.float32)
                alpha = placed[..., 3:4] * (opacity * share / 255.0)
                canvas += (placed[..., :3] - canvas) * alpha

        def place(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
            dx, dy = (x - cx) * zoom, (y - cy) * zoom
            return (dx * math.cos(turn) + dy * math.sin(turn) + W / 2 + push[0], -dx * math.sin(turn) + dy * math.cos(turn) + H / 2 + push[1])

        for dust in dusts:
            dust.draw(canvas, t, place, zoom)
        gain = value_at(shot["light"], "gain", t, 1.0) * (1 + (rng.random() * 2 - 1) * shot["flicker"])
        if abs(gain - 1) > 1e-4:
            canvas *= gain
        if shot["iris"]:
            r, soft = value_at(shot["iris"], "r", t, H / 2), max(1.0, value_at(shot["iris"], "feather", t, 30.0))
            gy, gx = np.ogrid[0:H, 0:W]
            far = np.hypot(gx - value_at(shot["iris"], "x", t, W / 2), gy - value_at(shot["iris"], "y", t, H / 2))
            canvas *= np.clip((r - far) / soft + 0.5, 0, 1)[..., None].astype(np.float32)
        frame = np.clip(canvas + 0.5, 0, 255).astype(np.uint8)
        if on_progress and step % 4 == 0:
            on_progress(n / total)
        yield frame


def render(shot: dict[str, Any], out: Path, load: Callable[[str], Image.Image], ffmpeg: str, crf: int = 12,
           on_progress: Optional[Callable[[float], None]] = None) -> dict[str, Any]:
    """Draw a shot into an H.264 file without sound."""
    shot = clean(shot)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg, "-y", "-nostdin", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{shot['width']}x{shot['height']}", "-r", str(shot["fps"]),
           "-i", "pipe:0", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-movflags", "+faststart", str(out)]
    proc = procutil.popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    count = 0
    try:
        for frame in frames(shot, load, on_progress):
            proc.stdin.write(frame.tobytes())
            count += 1
        proc.stdin.close()
        error = proc.stderr.read()
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    if proc.wait() or not out.is_file():
        raise LayerShotError("render_failed", f"ffmpeg: {error.decode('utf-8', 'replace')[-400:]}")
    return {"frames": count, "duration_s": round(count / shot["fps"], 3), "width": shot["width"], "height": shot["height"], "fps": shot["fps"]}


def make_asset(store: Any, project_id: str, shot: dict[str, Any], name: str, tags: list[str], recipe: Optional[dict[str, Any]] = None,
               on_progress: Optional[Callable[[float], None]] = None) -> dict[str, Any]:
    """A layer shot whose pictures are images of the project's library, drawn and filed as a video of it."""
    from . import engine
    from .backend import ffmpeg_path
    from .ids import new_id
    from .store import NotFound
    from .util import now_iso

    shot = clean(shot)
    paths = {}
    for asset_id in pictures(shot):
        try:
            asset = store.get_asset(asset_id)
        except NotFound:
            raise LayerShotError("missing_picture", f"no picture '{asset_id}' in the library") from None
        if asset["kind"] != "image":
            raise LayerShotError("missing_picture", f"{asset_id} is not a picture")
        paths[asset_id] = store.data_dir / asset["file_path"]
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        raise LayerShotError("no_ffmpeg", "ffmpeg not found")

    def load(asset_id: str) -> Image.Image:
        with Image.open(paths[asset_id]) as im:
            im.load()
            return cover(im, shot["width"], shot["height"])

    out_id = new_id("a")
    out = store.path_for_asset_file(out_id, ".mp4")
    try:
        made = render(shot, out, load, ffmpeg, on_progress=on_progress)
    except BaseException:
        out.unlink(missing_ok=True)
        raise
    try:
        thumb = engine._video_thumbnail(out, store.path_for_thumb(out_id))
    except Exception:  # noqa: BLE001 - a missing thumbnail never fails the shot
        thumb = None
    return store.create_asset(project_id=project_id, kind="video", file_path=engine._rel(store, out), mime="video/mp4", width=made["width"], height=made["height"],
                              duration_s=made["duration_s"], thumb_path=thumb, source="rendered", asset_id=out_id, name=name, tags=tags,
                              recipe={"operation": "layer_shot", "shot": shot, "input_asset_ids": list(paths), "created_at": now_iso(), **(recipe or {})})


def cover(im: Image.Image, width: int, height: int) -> Image.Image:
    """The picture filling the frame, so the numbers of a shot are pixels of the film whatever the picture's size."""
    if im.size == (width, height):
        return im
    scale = max(width / im.width, height / im.height)
    im = im.resize((max(width, round(im.width * scale)), max(height, round(im.height * scale))), Image.LANCZOS)
    x, y = (im.width - width) // 2, (im.height - height) // 2
    return im.crop((x, y, x + width, y + height))
