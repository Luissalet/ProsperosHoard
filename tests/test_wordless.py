"""Films without a narrator: the shot list with its seconds and sounds, the
sound kit, the shots drawn without a model, and a whole film through the real
API and job queue."""

from __future__ import annotations

import io
import json
import wave

import numpy as np
import pytest

from prosperos_hoard import director, layer_shots, productions, sound_kit, video, wordless
from test_shorts import wait_job

REPLY = """```json
{"title": "El vecino", "ambience": "noche", "shots": [
 {"text": "Tres golpes arriba.", "visual": "a lamp under a cracked ceiling at night", "action": "the lamp swings", "seconds": 2.0,
  "sounds": [{"sound": "thud", "at": 0.4, "place": "above"}, {"sound": "golpe en el techo", "at": 1.1}, {"sound": "laser", "at": 1.5}], "framing": "low", "move": "static"},
 {"text": "Escucha.", "visual": "an old wooden puppet in bed, eyes open", "action": "he blinks", "seconds": 90, "sounds": [], "framing": "close", "move": "push-in"},
 {"text": "Apaga la luz.", "visual": "the puppet pulls the cord", "action": "he pulls", "seconds": 1.2, "sounds": ["interruptor"], "framing": "wide", "move": "static"}
]}
```"""


def test_every_sound_is_finite_repeatable_and_short():
    for sid, s in sound_kit.KIT.items():
        x = sound_kit.render(sid, 2.0 if s.bed else None, seed=3)
        assert np.isfinite(x).all() and np.abs(x).max() == pytest.approx(1, abs=.05), sid
        assert 0.02 < len(x) / sound_kit.SR < 6, sid
        assert np.array_equal(x, sound_kit.render(sid, 2.0 if s.bed else None, seed=3)), sid
    low, here = sound_kit.render("knock_wall", place="above"), sound_kit.render("knock_wall")

    def centre(x):
        power = np.abs(np.fft.rfft(x)) ** 2
        return float((power * np.fft.rfftfreq(len(x), 1 / sound_kit.SR)).sum() / power.sum())
    assert centre(low) < centre(here)


def test_sounds_are_found_by_what_a_script_calls_them():
    for said, sid, place in (("un golpe en el techo", "knock_wall", "here"), ("three thuds upstairs", "thud", "above"), ("se rompe un vaso", "glass_break", "here"),
                             ("cae una gota", "drop", "here"), ("a bell far away", "bell", "far"), ("switch", "switch", "here")):
        assert (sound_kit.find(said), sound_kit.place_in(said)) == (sid, place), said
    assert sound_kit.find("rayo láser") is None and sound_kit.find("noche", beds=True) == "night"
    with pytest.raises(sound_kit.SoundKitError):
        sound_kit.clean_cues([{"sound": "laser"}])


def test_the_mix_puts_each_sound_on_its_time_and_keeps_the_silence():
    y = sound_kit.mix(sound_kit.clean_cues([{"sound": "knock_wood", "at": 1.0, "pan": -1}, {"sound": "glass_break", "at": 3.0}]), 6, "room", hush=[(4.2, 6)])
    assert y.shape == (6 * sound_kit.SR, 2) and np.abs(y).max() == pytest.approx(10 ** (-1.5 / 20), abs=1e-3)

    def level(a, b, c=slice(None)):
        return float(np.sqrt((y[int(a * sound_kit.SR):int(b * sound_kit.SR), c] ** 2).mean()))
    assert level(1.0, 1.1) > 4 * level(.6, .9) and level(3.0, 3.2) > 4 * level(2.5, 2.9)
    assert level(1.0, 1.05, 0) > 2 * level(1.0, 1.05, 1)
    assert level(5, 5.8) < .5 * level(.3, .9)


def test_a_reply_becomes_a_shot_list_with_seconds_and_sounds():
    out = director.plan(lambda m, n, t: REPLY, "un vecino ruidoso", "es", 20, {"wordless": True})
    a, b, c = out["shots"]
    assert out["source"] == "llm" and out["ambience"] == "noche"
    assert director.normalise_shots([{"visual": "x", "motion": "still"}], silent=True)[0]["action"] == ""
    assert [(x["sound"], x["at"], x["place"]) for x in a["sounds"]] == [("thud", .4, "above"), ("knock_wall", 1.1, "here")]  # what we have
    assert b["seconds"] == wordless.MAX_SHOT_S and c["sounds"][0]["sound"] == "switch" and a["motion"] == "video"
    broken = director.parse_shot_reply(REPLY[:REPLY.index(' {"text": "Apaga')], silent=True)
    assert [s["text"] for s in broken["shots"]] == ["Tres golpes arriba.", "Escucha."]
    split = director.plan(None, "Uno. Dos. Tres.", "es", 12, {"wordless": True})
    assert [s["seconds"] for s in split["shots"]] == [4, 4, 4]
    asked = director.plan_messages("x", "es", 30, director.normalise_director({"wordless": True}))[1]["content"]
    assert "glass_break" in asked and "No narrator" in asked
    for bad in ({"drawings": 15}, {"ambience": "disco"}, {"title_card": "middle"}, {"shots": [{"visual": "x", "seconds": 99}]},
                {"shots": [{"visual": "x", "sounds": [{"sound": "laser"}]}]}, {"shots": [{"visual": "x", "motion": "layers"}]}):
        with pytest.raises(director.DirectorError):
            director.normalise_director({"wordless": True, **bad})


def test_poses_change_the_picture_on_the_blow_and_shake_the_camera():
    shot = director.normalise_shots([{"visual": "x", "seconds": 1.5, "motion": "poses", "move": "static", "sounds": [{"sound": "thud", "at": .5}]}], silent=True)[0]
    spec = layer_shots.clean({**wordless.layer_spec(shot, ["a", "b"], "16:9", 12, 1), "width": 128, "height": 72})
    from PIL import Image

    grey = {"a": Image.new("RGB", (128, 72), (60, 60, 60)), "b": Image.new("RGB", (128, 72), (200, 200, 200))}
    got = [int(f[36, 64].mean()) for f in layer_shots.frames(spec, grey.__getitem__)]
    assert len(got) == 36 and max(got[:12]) < 90 and min(got[12:18]) > 150 and max(got[20:]) < 90
    assert spec["hold"] == 2 and spec["shake"][0]["at"] == .5 and spec["dust"]


def test_drawings_hold_each_picture():
    assert video.build_finishing_vf(video.validate_finishing({"drawings": 12, "vignette": True}), 1920, 1080) == "fps=12,vignette=PI/5"
    with pytest.raises(video.RenderError):
        video.validate_finishing({"drawings": 60})


def _state(store, slug):
    return json.loads((store.data_dir / "productions" / slug / "state.json").read_text(encoding="utf-8"))


def test_a_film_with_no_voice_end_to_end(client):
    c, app, _ = client

    def silence(*_a, **_k):
        raise AssertionError("nobody speaks in this film")

    app.state.short_hooks = {"chat": lambda m, n, t: REPLY, "synthesize": silence, "transcribe": silence, "stock_keys": lambda: {}, "stock_client": lambda: None}
    cat = c.get("/api/director/catalog?lang=es").json()["wordless"]
    assert {"thud", "glass_break"} <= {s["id"] for s in cat["sounds"]["effects"]} and [d["id"] for d in cat["drawings"]] == [24, 12, 8]
    shots = [{"text": "Golpes.", "visual": "a lamp", "seconds": 1.0, "motion": "poses", "sounds": [{"sound": "thud", "at": .4, "place": "above"}]},
             {"text": "Escucha.", "visual": "a puppet", "seconds": 1.5, "motion": "still", "move": "push-in", "quiet": True},
             {"text": "Por capas.", "visual": "a room", "seconds": .8, "layers": {"layers": [{"image": "still", "keys": [{"t": 0, "opacity": 0}, {"t": .4, "opacity": 1}]}]}}]
    r = c.post("/api/agent/studio_director", json={"action": "create", "name": "El vecino", "shots": shots, "settings": {"animatic": False},
                                                   "director": {"wordless": True, "drawings": 12, "ambience": "room", "takes": 2},
                                                   "options": {"timeline": {"aspects": ["16:9"], "qualities": ["preview"]}}})
    assert r.status_code == 200, r.text
    slug = r.json()["production"]["slug"]
    job = wait_job(c, r.json()["job"]["id"])
    assert job["state"] == "done", job
    store = app.state.store
    state = _state(store, slug)
    assert state["done"]["narration"]["asset_id"] is None and state["done"]["narration"]["duration_s"] == pytest.approx(3.3 + wordless.TITLE_S)
    film = c.post("/api/agent/studio_director", json={"action": "get", "production": slug}).json()["director"]
    assert [s["start_s"] for s in film["shots"]] == [0, 1.0, 2.5]
    assert film["shots"][0]["clip"] and not film["shots"][1]["clip"] and film["shots"][2]["clip"]     # no video model was asked
    assert store.get_asset(film["shots"][0]["clip"])["recipe"]["operation"] == "layer_shot"
    line = store.get_timeline(state["done"]["timeline"]["timelines"]["16:9"]["timeline_id"])
    kinds = [x["kind"] for x in line["tracks"][0]["clips"]]
    assert kinds == ["video", "image", "video", "graphic"] and line["fps"] == 24 and line["finishing"]["drawings"] == 12
    assert [t["type"] for t in line["tracks"]] == ["visual"]
    mix = store.get_asset(state["done"]["mix"]["asset_id"])
    with wave.open(io.BytesIO((store.data_dir / mix["file_path"]).read_bytes())) as f:
        assert f.getnframes() / f.getframerate() == pytest.approx(3.3 + wordless.TITLE_S, abs=.01)
        y = np.frombuffer(f.readframes(f.getnframes()), "<i2").reshape(-1, 2) / 32767
    assert np.abs(y[int(.4 * 48000):int(.6 * 48000)]).max() > 4 * np.abs(y[int(.1 * 48000):int(.35 * 48000)]).max()
    render = store.get_asset(state["done"]["timeline"]["timelines"]["16:9"]["renders"]["preview"])
    from prosperos_hoard import engine
    from prosperos_hoard.backend import ffmpeg_path
    assert engine._video_fps(ffmpeg_path(), store.data_dir / render["file_path"]) == 24
    assert render["duration_s"] == pytest.approx(3.3 + wordless.TITLE_S, abs=.1)

    # a sound that moves redraws the shot that shakes with it, and nothing is drawn again
    before = {s["id"]: (s["still"], s["clip"]) for s in film["shots"]}
    r = c.post("/api/agent/studio_director", json={"action": "edit", "production": slug, "changes": [
        {"id": "p1", "sounds": [{"sound": "thud", "at": .7}]}, {"id": "p2", "seconds": 1.0}]})
    assert r.status_code == 200, r.text
    assert wait_job(c, r.json()["job"]["id"])["state"] == "done"
    film = c.post("/api/agent/studio_director", json={"action": "get", "production": slug}).json()["director"]
    after = {s["id"]: (s["still"], s["clip"]) for s in film["shots"]}
    assert after["p1"][0] == before["p1"][0] and after["p1"][1] != before["p1"][1] and after["p3"] == before["p3"]
    assert [s["start_s"] for s in film["shots"]] == [0, 1.0, 2.0]
    bad = c.post("/api/agent/studio_director", json={"action": "edit", "production": slug, "director": {"wordless": False}})
    assert bad.status_code >= 400

    # a clip and a picture of the library in place of the film's own, and back
    mine = {"clip": after["p1"][1], "still": after["p1"][0]}
    r = c.post("/api/agent/studio_director", json={"action": "edit", "production": slug, "changes": [{"id": "p3", "clip": mine["clip"]}, {"id": "p2", "still": mine["still"]}]})
    assert wait_job(c, r.json()["job"]["id"])["state"] == "done"
    film = c.post("/api/agent/studio_director", json={"action": "get", "production": slug}).json()["director"]
    assert film["shots"][2]["clip"] == mine["clip"] and film["shots"][1]["still"] == mine["still"] and film["shots"][2]["still"] == before["p3"][0]
    r = c.post("/api/agent/studio_director", json={"action": "edit", "production": slug, "changes": [{"id": "p3", "redo": "clip"}]})
    assert wait_job(c, r.json()["job"]["id"])["state"] == "done"
    film = c.post("/api/agent/studio_director", json={"action": "get", "production": slug}).json()["director"]
    assert film["shots"][2]["clip"] not in (mine["clip"], None)
    r = c.post("/api/agent/studio_director", json={"action": "edit", "production": slug, "changes": [{"id": "p2", "still": "a_nope"}]})
    assert wait_job(c, r.json()["job"]["id"])["state"] == "failed"


def test_a_sound_and_a_layer_shot_from_the_tools(client):
    c, app, _ = client
    listed = c.post("/api/agent/studio_sound_effect", json={"lang": "en"}).json()
    assert len(listed["effects"]) >= 25 and {"room", "rain"} <= {b["id"] for b in listed["ambiences"]}
    pid = c.post("/api/projects", json={"name": "Taller"}).json()["id"]
    a = c.post("/api/agent/studio_sound_effect", json={"project": pid, "sound": "se rompe un vaso arriba"}).json()
    assert a["recipe"]["sound"] == "glass_break" and a["recipe"]["place"] == "above" and a["duration_s"] > .4, a
    heard = c.get("/api/sound-kit/rain?seconds=1&place=far")
    assert heard.status_code == 200 and heard.content[:4] == b"RIFF"
    assert c.get("/api/sound-kit/laser").status_code >= 400

    from PIL import Image
    ids = []
    for colour in ((30, 60, 90), (200, 180, 20)):
        buf = io.BytesIO()
        Image.new("RGB", (320, 180), colour).save(buf, "PNG")
        ids.append(c.post(f"/api/projects/{pid}/import-upload", files={"file": ("p.png", buf.getvalue(), "image/png")}).json()["id"])
    shot = {"width": 320, "height": 180, "duration": .5, "layers": [{"frames": [{"t": 0, "image": ids[0]}, {"t": .25, "image": ids[1]}]}], "shake": [{"at": .25}]}
    r = c.post("/api/agent/studio_layer_shot", json={"project": pid, "shot": shot, "name": "Golpe", "wait_s": 30}).json()
    assert r["job"]["state"] == "done", r
    made = app.state.store.get_asset(r["job"]["asset_ids"][0])
    assert made["kind"] == "video" and made["duration_s"] == .5 and made["name"] == "Golpe" and made["recipe"]["input_asset_ids"] == ids
    assert c.post("/api/agent/studio_layer_shot", json={"project": pid, "shot": {"layers": []}}).status_code >= 400


def test_the_place_and_the_characters_are_drawn_first_and_every_shot_from_them(client, fake_comfy):
    c, app, _ = client
    reply = json.dumps({"title": "El farero", "ambience": "sea", "people": [
        {"name": "Tomás", "kind": "character", "look": "an old lighthouse keeper of clay, yellow raincoat"}, {"name": "La linterna", "kind": "place", "look": "the lamp room of a lighthouse"},
        {"name": "Nadie", "kind": "ghost", "look": "x"}], "shots": [
        {"text": "Limpia la lente.", "visual": "he wipes the lens", "seconds": 1, "sounds": [], "cast": ["Tomás", "La linterna"], "framing": "medium", "move": "static"},
        {"text": "El mar.", "visual": "black sea at night", "seconds": 1, "sounds": ["wave"], "cast": [], "framing": "wide", "move": "static"}]})
    app.state.short_hooks = {"chat": lambda m, n, t: reply}
    plan = c.post("/api/agent/studio_director", json={"action": "plan", "idea": "un farero", "director": {"wordless": True}}).json()
    assert [(p["name"], p["kind"]) for p in plan["people"]] == [("Tomás", "character"), ("La linterna", "location")] and plan["shots"][0]["cast"] == ["Tomás", "La linterna"]
    for s in plan["shots"]:
        s["motion"] = "still"
    r = c.post("/api/agent/studio_director", json={"action": "create", "name": plan["title"], "shots": plan["shots"], "settings": {"animatic": False},
                                                   "director": {"wordless": True, "people": plan["people"], "ambience": plan["ambience"], "title_card": "none"},
                                                   "options": {"timeline": {"aspects": ["16:9"], "qualities": ["preview"]}}}).json()
    assert wait_job(c, r["job"]["id"])["state"] == "done"
    slug = r["production"]["slug"]
    project = _state(app.state.store, slug)["project_id"]
    cast = {x["name"]: x for x in app.state.store.list_characters(project)}
    assert set(cast) == {"Tomás", "La linterna"} and cast["La linterna"]["element"] == "location" and all(x["canonical_asset_id"] for x in cast.values())
    film = c.post("/api/agent/studio_director", json={"action": "get", "production": slug}).json()["director"]
    first, second = (app.state.store.get_asset(s["still"])["recipe"] for s in film["shots"])
    assert first["template"] == "qwen21_edit" and second["template"] == "qwen21_txt2img", (first["template"], second["template"])
    drawn = json.dumps(first, ensure_ascii=False)
    assert "the character from <image1> in the place from <image2>. He wipes the lens." in drawn
    sheets = [json.dumps(app.state.store.get_asset(x["canonical_asset_id"])["recipe"]) for x in cast.values()]
    assert any("plain light grey background" in p for p in sheets) and any("It is empty" in p for p in sheets)


def test_a_film_title_is_small_and_on_one_line():
    from prosperos_hoard import motion_graphics as mg

    spec = {"grammar": "title_card", "mode": "clip", "duration": 2, "look": wordless.TITLE_LOOK, "data": {"title": "El vecino de arriba"}}

    def ink(data):
        frame = np.asarray(mg.Renderer(mg.normalise_graphic({**spec, "data": {**spec["data"], **data}}), 960, 540, 24).frame(1.0).convert("L"))
        rows = np.flatnonzero((frame > 90).any(axis=1))
        return rows.max() - rows.min()
    assert ink({"size": .07}) < 45 < 100 < ink({})


def test_clips_in_720p_follow_the_still(client, fake_comfy):
    c, app, _ = client
    for sharp, aspect, size in ((True, "16:9", (1280, 720)), (True, "9:16", (720, 1280)), (False, "16:9", (None, None))):
        r = c.post("/api/agent/studio_director", json={"action": "create", "name": f"{sharp} {aspect}", "settings": {"animatic": False},
                                                       "shots": [{"text": "Mira.", "visual": "a puppet", "action": "he looks", "seconds": 1, "motion": "video"}],
                                                       "director": {"wordless": True, "sharp": sharp, "title_card": "none", "engine": "wan14b"},
                                                       "options": {"timeline": {"aspects": [aspect], "qualities": ["preview"]}}}).json()
        wait_job(c, r["job"]["id"])                     # the test engine lacks the big model: what matters is what it was asked for
        slug = r["production"]["slug"]
        project = _state(app.state.store, slug)["project_id"]
        jobs = [j["params"] for j in app.state.store.list_jobs(project_id=project, limit=50)["items"]]
        asked = [p for p in jobs if p.get("template") == "wan22_i2v_14b"]
        assert asked and all((p.get("width"), p.get("height")) == size for p in asked), asked
        film = c.post("/api/agent/studio_director", json={"action": "get", "production": slug}).json()["director"]
        assert film["direction"]["sharp"] is sharp


def test_a_film_cut_by_a_restart_goes_on_when_it_is_asked_for(client, fake_comfy, data_dir):
    c, app, _ = client
    r = c.post("/api/agent/studio_director", json={"action": "create", "name": "A medias", "run": False, "settings": {"animatic": False},
                                                   "shots": [{"text": "Mira.", "visual": "a puppet", "seconds": 1, "motion": "still"}],
                                                   "director": {"wordless": True, "title_card": "none"},
                                                   "options": {"timeline": {"aspects": ["16:9"], "qualities": ["preview"]}}}).json()
    slug, store = r["production"]["slug"], app.state.store
    state = _state(store, slug)
    job = store.create_job("production", "cpu", {"slug": slug, "name": "A medias"})
    cut = store.create_job("generate_image", "gpu", {"prompt": "a puppet"}, project_id=state["project_id"])
    store.record_comfy_submission(cut["id"], {"phase": "accepted"})
    for j in (job, cut):
        store.update_job(j["id"], state="running")
    state["job_id"] = job["id"]
    state.setdefault("partial", {})["visuals"] = {"pending": {"p1": cut["id"]}}
    productions.save_state(store.data_dir, state)
    app.state.queue._held_jobs.update({job["id"], cut["id"]})                          # what a start without work of another day leaves
    assert store.get_job(job["id"])["state"] == "running" and app.state.queue.held() == {job["id"], cut["id"]}
    again = c.post("/api/agent/studio_director", json={"action": "run", "production": slug}).json()
    assert again["job"]["id"] == job["id"] and not app.state.queue.held()
    assert wait_job(c, job["id"])["state"] == "done"
    assert store.get_job(cut["id"])["state"] == "failed" and _state(store, slug)["done"]["visuals"]["complete"]
    assert app.state.resume_held_jobs == app.state.queue.resume_held


def test_without_a_language_model_a_story_still_has_its_place_its_lead_and_its_sounds():
    story = "Un farero no quiere apagar la luz. Llega un barco, y pita a lo lejos. Llueve sobre el mar. Se rompe un vaso arriba."
    out = director.plan(None, story, "es", 16, {"wordless": True})
    assert out["source"] == "split" and out["ambience"] == "sea" and [p["kind"] for p in out["people"]] == ["location", "character"]
    assert all("Un farero no quiere apagar la luz." in p["look"] and "barco" not in p["look"] for p in out["people"]) and all(s["cast"] == [p["name"] for p in out["people"]] for s in out["shots"])
    assert [[(x["sound"], x["place"]) for x in s["sounds"]] for s in out["shots"]] == [[], [("horn", "far")], [], [("glass_break", "above")]]
    one = director.plan(None, "A baker who is afraid of bread", "en", 20, {"wordless": True})
    assert [s["framing"] for s in one["shots"]] == ["wide", "medium", "close", "wide"] and one["shots"][0]["cast"] == ["The place"] and one["shots"][1]["text"].startswith("A baker")
    known = director.plan(None, "Una casa. Un perro.", "es", 10, {"wordless": True, "cast": ["Ana"]})
    assert "people" not in known and [s["cast"] for s in known["shots"]] == [["Ana"], ["Ana"]]
    assert "people" not in director.plan(None, story, "es", 16, {})
