"""A clip enlarged frame by frame: size, frame rate, sound, pieces, errors, and inside a directed film."""

from __future__ import annotations

import numpy as np
import pytest

from prosperos_hoard import clip_upscale, engine
from prosperos_hoard.hoard_link.media.ffmpeg import FFmpeg
from test_interpolate import source_clip
from test_shorts import wait_job


def test_sizes_keep_the_shape_and_land_on_a_video_size():
    assert clip_upscale.target_size(832, 480) == (1920, 1080)
    assert clip_upscale.target_size(1280, 704) == (1920, 1080)
    assert clip_upscale.target_size(720, 1280) == (1080, 1920)
    assert clip_upscale.target_size(640, 640, 720) == (720, 720)
    assert clip_upscale.target_size(1000, 500) == (2160, 1080)
    for bad, code in (((1920, 1080), "already_big"), ((640, 480, 900), "bad_parameter")):
        with pytest.raises(engine.EngineError) as why:
            clip_upscale.target_size(*bad)
        assert why.value.code == code


def test_a_clip_is_enlarged_in_pieces_with_its_rate_and_sound(client, fake_comfy, monkeypatch):
    c, app, _ = client
    store = app.state.store
    pid = store.create_project("Clips")["id"]
    aid = source_clip(store, pid, sound=True)
    before = store.get_asset(aid)
    monkeypatch.setattr(clip_upscale, "PIECE_BYTES", 192 * 96 * 16 * 3 * 4 * 20)       # 48 frames in pieces of 20
    r = c.post("/api/agent/studio_upscale_clip", json={"asset_id": aid, "height": 720}).json()
    job = wait_job(c, r["job"]["id"])
    assert job["state"] == "done", job
    made = store.get_asset(job["outputs"]["asset_ids"][0])
    assert made["recipe"]["params"]["upscale_model"] == engine.UPSCALE_MODEL_DEFAULT
    assert (made["width"], made["height"]) == (r["width"], r["height"]) == (1440, 720)
    assert made["recipe"]["upscale_of"] == aid and made["duration_s"] == pytest.approx(before["duration_s"], abs=.1)
    exe, path = engine.ffmpeg_path(), store.data_dir / made["file_path"]
    assert engine._has_audio(exe, path) and engine._video_fps(exe, path) == engine._video_fps(exe, store.data_dir / before["file_path"])
    a = engine._read_frames(exe, path, 192, 96, 24).astype(float)
    b = engine._read_frames(exe, store.data_dir / before["file_path"], 192, 96, 24).astype(float)
    assert len(a) == len(b) and np.abs(a - b).mean() < 6                                # the same pictures, in the same order
    assert c.post("/api/agent/studio_upscale_clip", json={"asset_id": made["id"], "height": 720}).json()["error"] == "already_big"


def test_a_film_takes_its_generated_clips_to_1080p(client, fake_comfy):
    c, app, _ = client
    r = c.post("/api/agent/studio_director", json={"action": "create", "name": "Grande", "settings": {"animatic": False},
                                                   "shots": [{"text": "Mira.", "visual": "a puppet", "action": "he looks", "seconds": 1, "motion": "video"},
                                                             {"text": "Nada.", "visual": "a lamp", "seconds": 1, "motion": "poses"}],
                                                   "director": {"wordless": True, "upscale": True, "title_card": "none", "engine": "wan"},
                                                   "options": {"timeline": {"aspects": ["16:9"], "qualities": ["preview"]}}}).json()
    job = wait_job(c, r["job"]["id"])
    assert job["state"] == "done", job
    film = c.post("/api/agent/studio_director", json={"action": "get", "production": r["production"]["slug"]}).json()["director"]
    big, drawn = (app.state.store.get_asset(s["clip"]) for s in film["shots"])
    assert film["direction"]["upscale"] is True and big["recipe"]["operation"] == "clip_upscale" and min(big["width"], big["height"]) == 1080
    assert drawn["recipe"].get("operation") != "clip_upscale"
    out = c.post("/api/agent/studio_director", json={"action": "edit", "production": r["production"]["slug"], "director": {"sharp": True}, "run": False}).json()
    assert [bool(s["still"]) for s in out["director"]["shots"]] == [True, True] and not any(s["clip"] for s in out["director"]["shots"])


def test_the_small_model_goes_first_and_a_missing_one_says_where_to_get_it(client, fake_comfy):
    _, app, backend = client
    assert clip_upscale.pick_model(app.state.backend) == engine.UPSCALE_MODEL_DEFAULT
    with pytest.raises(engine.EngineError) as why:
        clip_upscale.pick_model(app.state.backend, engine.UPSCALE_CLIP)
    assert "xinntao" in why.value.message
