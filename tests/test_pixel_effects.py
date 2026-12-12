import base64
import hashlib
from io import BytesIO
import json
from zipfile import ZipFile

import pytest
from PIL import Image

from prosperos_hoard import pixel_effects as fx


@pytest.mark.parametrize("effect", ["rift", "flame", "bloom"])
@pytest.mark.parametrize("size,frames,fps", [(32, 8, 24), (64, 12, 12), (128, 32, 30)])
def test_deterministic_loop_and_independent_frames(effect, size, frames, fps):
    params = dict(effect=effect, size=size, seed=123, palette="iris", frames=frames, fps=fps)
    png, recipe = fx.render(params)
    assert fx.render(params) == (png, recipe)
    assert fx.render(dict(params, seed=42))[0] != png
    assert fx.draw(effect, "iris", size, 123, 0, frames).tobytes() == fx.draw(effect, "iris", size, 123, frames, frames).tobytes()
    packed = fx.pack(png, recipe)
    assert fx.pack(png, recipe) == packed
    with ZipFile(BytesIO(packed)) as z:
        assert z.read("atlas.png") == png
        data = json.loads(z.read("atlas.json"))
        assert data["recipe"] == recipe
        assert sum(f["duration"] for f in data["frames"]) == round(frames * 1000 / fps)
        atlas = Image.open(BytesIO(png))
        loop = Image.open(BytesIO(z.read("animation.png")))
        assert loop.n_frames == frames and loop.info["loop"] == 0
        for i, meta in enumerate(data["frames"]):
            frame = Image.open(BytesIO(z.read("frames/" + meta["filename"])))
            assert frame.mode == "RGBA" and frame.getchannel("A").getextrema() == (0, 255)
            assert frame.getpixel((0, 0))[3] == 0
            x, y = meta["frame"]["x"], meta["frame"]["y"]
            assert atlas.crop((x, y, x + size, y + size)).tobytes() == frame.tobytes()
            loop.seek(i)
            assert loop.info["duration"] == meta["duration"]
            assert loop.convert("RGBA").tobytes() == frame.tobytes()
    with pytest.raises(ValueError, match="Atlas"):
        fx.pack(png + b"changed", recipe)


def test_preview_is_read_only_save_keeps_recipe_and_bytes(client):
    c, app, folder = client
    pid = app.state.store.create_project("Effects")["id"]
    body = {"project": pid, "effect": "flame", "palette": "sunset", "seed": 0, "include_image": True}
    preview = c.post("/api/pixel-effects", json=body).json()
    assert "asset_id" not in preview and not c.get(f"/api/projects/{pid}/assets").json()["items"]
    png = base64.b64decode(preview["_image"]["data"])
    assert hashlib.sha256(png).hexdigest() == preview["recipe"]["sha256"]
    saved = c.post("/api/agent/studio_pixel_effect", json={**body, "save": True}).json()
    assert saved["recipe"] == preview["recipe"]
    aid = saved["asset_id"]
    assert c.get(f"/api/assets/{aid}/file").content == png
    assert c.get(f"/api/assets/{aid}").json()["recipe"] == saved["recipe"]
    assert c.get(f"/api/projects/{pid}/assets").json()["items"][0]["recipe"]["params"]["effect"] == "flame"
    download = c.get(f"/api/assets/{aid}/pixel-pack")
    assert download.headers["content-type"] == "application/zip"
    assert ZipFile(BytesIO(download.content)).read("atlas.png") == png
    for extra in ({"size": 9999}, {"frames": 0}, {"fps": 31}, {"seed": -1}, {"seed": True}, {"effect": "unknown"}, {"save": "true"}):
        assert c.post("/api/pixel-effects", json={**body, "save": True, **extra}).status_code in (400, 422)
    assert len(c.get(f"/api/projects/{pid}/assets").json()["items"]) == 1
