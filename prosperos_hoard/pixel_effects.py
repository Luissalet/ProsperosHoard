"""Looping pixel art, drawn on an integer grid. No external textures or model weights."""

from __future__ import annotations

import hashlib
from io import BytesIO
import json
import math
import random
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import numpy as np
from PIL import Image

TAU = math.tau
PALETTES = {
    "tide": ("181844", "342888", "3055cb", "159bea", "16dcdb", "90ffd4", "f5fff3"),
    "sunset": ("391737", "78214b", "ca3350", "ff552b", "ff9b27", "ffdf63", "fffbd8"),
    "iris": ("221340", "4f2384", "8133cb", "c04ffc", "ff77d7", "ffbdb4", "fffad7"),
}


def _spark(field, x, y, size):
    """Four-point glint with a bright core and stepped edges."""
    d = np.maximum(abs(x), abs(y)) + 3 * np.minimum(abs(x), abs(y))
    np.maximum(field, np.where(d < size, 7.8 - d * 3 / size, 0), out=field)


def _rift(x, y, t, rng):
    r, a = np.hypot(x, y), np.arctan2(y, x)
    radius = .61 + .042 * np.sin(3 * a + t) + .026 * np.sin(7 * a - 2 * t)
    d = r - radius
    arc = np.cos(4 * a + t * 2 + 11 * d) + .35 * np.cos(9 * a - t - 8 * d)
    field = 6.7 - 29 * abs(d) + arc * 1.65
    field = np.where((d < -.04) & (arc < -.54), 0, field)
    field = np.where((abs(d - .175) < .018) & (arc > .2), 4, field)
    for i in range(7):
        angle = TAU * i / 7 - t + rng.uniform(-.18, .18)
        r0 = rng.uniform(.53, .78)
        _spark(field, x - r0 * math.cos(angle), y - r0 * math.sin(angle), .13 + .052 * math.sin(t * 3 + i))
    return field


def _flame(x, y, t, rng):
    # A rising plume, with narrower secondary tongues at different phases.
    field = np.zeros_like(x)
    for origin, width, height, phase in [(0, .48, 1.45, 0), (-.36, .21, .87, 2), (.34, .24, 1.04, 4)]:
        h = (.76 - y) / (height + .09 * math.sin(t * 2 + phase))
        center = origin + .13 * h * np.sin(8 * h - t + phase) + .06 * np.sin(12 * h - 2 * t + phase)
        bulb = np.sqrt(np.clip(1 - (h * 2 - 1) ** 2, 0, 1)) * (1.25 - h)
        hot = width * bulb - abs(x - center)
        np.maximum(field, np.where(hot > 0, 1 + hot * 14 + (1 - h) * 1.2, 0), out=field)
    for i in range(12):
        life = (i / 12 + t / TAU) % 1
        dx = (-1 if i % 2 else 1) * rng.uniform(.22, .62)
        u = x - dx - .09 * math.sin(t + i)
        v = y - .37 + 1.27 * life
        visible = abs(u) + abs(v) * .55 < .063 * math.sin(math.pi * life)
        field = np.where(visible, np.maximum(field, 6 - 3 * life), field)
    return field


def _bloom(x, y, t, rng):
    r, a = np.hypot(x, y), np.arctan2(y, x)
    petals = np.cos(6 * a - t + 2.8 * r)
    length = .49 + .19 * petals + .052 * math.sin(t * 2)
    field = np.where(r < length, 2.4 + petals + 3 * (length - r), 0)
    field = np.where((r < length) & (length - r < .045), 5, field)
    field = np.where(abs(r - .26 - .06 * np.cos(6 * a + t)) < .04, 6, field)
    field = np.where(r < .22, 3, field)
    _spark(field, x, y, .43 + .07 * math.cos(t * 3))
    for i in range(8):
        a0 = TAU * i / 8 + rng.uniform(-.14, .14) + t
        r0 = .78 + .045 * math.cos(t * 2 + i)
        _spark(field, x - r0 * math.cos(a0), y - r0 * math.sin(a0), .106 + .05 * math.sin(t * 2 + i))
    return field


def draw(effect: str, palette: str, size: int, seed: int, index: int, frames: int) -> Image.Image:
    y, x = (np.indices((size, size)) + .5) * 2 / size - 1
    rng = random.Random(seed)
    t = TAU * (index % frames / frames + rng.random())
    field = {"rift": _rift, "flame": _flame, "bloom": _bloom}[effect](x, y, t, rng)
    colors = np.array([(0, 0, 0, 0)] + [(*bytes.fromhex(c), 255) for c in PALETTES[palette]], dtype=np.uint8)
    return Image.fromarray(colors[np.clip(field, 0, 7).astype(np.uint8)])


def png(image: Image.Image) -> bytes:
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


def layout(size: int, frames: int, fps: int) -> dict:
    cols = 4 if frames <= 16 else 8
    return {"frames": [
        {"filename": f"frame-{i:02}.png", "duration": round((i + 1) * 1000 / fps) - round(i * 1000 / fps),
         "frame": {"x": i % cols * size, "y": i // cols * size, "w": size, "h": size}}
        for i in range(frames)],
        "meta": {"image": "atlas.png", "format": "RGBA8888", "size": {"w": cols * size, "h": frames // cols * size},
                 "columns": cols, "loop": True, "fps": fps, "duration_ms": round(frames * 1000 / fps)}}


def render(params: dict) -> tuple[bytes, dict]:
    manifest = layout(params["size"], params["frames"], params["fps"])
    size = manifest["meta"]["size"]
    atlas = Image.new("RGBA", (size["w"], size["h"]))
    for i, item in enumerate(manifest["frames"]):
        frame = draw(params["effect"], params["palette"], params["size"], params["seed"], i, params["frames"])
        atlas.paste(frame, (item["frame"]["x"], item["frame"]["y"]))
    data = png(atlas)
    return data, {"operation": "pixel_effect", "version": 1, "params": params, "sha256": hashlib.sha256(data).hexdigest()}


def pack(data: bytes, recipe: dict) -> bytes:
    """Export the saved pixels themselves, never a regeneration using today's algorithm."""
    if hashlib.sha256(data).hexdigest() != recipe["sha256"]:
        raise ValueError("Atlas changed / El atlas cambió")
    params = recipe["params"]
    manifest = layout(params["size"], params["frames"], params["fps"])
    result = BytesIO()
    with Image.open(BytesIO(data)) as atlas, ZipFile(result, "w") as archive:
        def add(name, payload):
            archive.writestr(ZipInfo(name), payload, compress_type=ZIP_DEFLATED)

        add("atlas.png", data)
        add("atlas.json", json.dumps({**manifest, "recipe": recipe}, indent=2))
        frames = []
        for item in manifest["frames"]:
            r = item["frame"]
            img = atlas.crop((r["x"], r["y"], r["x"] + r["w"], r["y"] + r["h"]))
            frames.append(img)
            add("frames/" + item["filename"], png(img))
        animation = BytesIO()
        frames[0].save(animation, format="PNG", save_all=True, append_images=frames[1:], loop=0,
                       duration=[item["duration"] for item in manifest["frames"]], disposal=0, blend=0)
        add("animation.png", animation.getvalue())
    return result.getvalue()
