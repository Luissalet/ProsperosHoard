"""A board from another app as a montage: one photo replaced, two versions, both exports reproducible."""

from __future__ import annotations

import copy
import hashlib
import http.server
import threading
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from conftest import needs_ffmpeg
from prosperos_hoard.editing import board_montage as bm
from prosperos_hoard.editing import ffmpeg as ff
from prosperos_hoard.editing import media, projects, versions
from prosperos_hoard.editing.agent_tools import call_tool
from prosperos_hoard.editing.errors import LumiereError

BLUE, GREEN, RED, GOLD = (40, 90, 200), (30, 160, 80), (200, 40, 40), (220, 180, 40)


def _png(colour, size=(640, 360)) -> bytes:
    out = BytesIO()
    Image.new("RGB", size, colour).save(out, "PNG")
    return out.getvalue()


class Family:
    """Atlas, the voice app and the receivers, as the hub would relay them."""

    def __init__(self, folder: Path):
        self.folder, self.files, self.calls, self.down = folder, {}, [], False

    def asset(self, data: bytes, mime="image/png", name="photo.png") -> dict:
        digest = hashlib.sha256(data).hexdigest()
        (self.folder / digest).write_bytes(data)
        self.files[digest[:12]] = (digest, name)
        return {"file": {"uri": f"hoard://atlas/file/{digest[:12]}", "revision": "sha256:" + digest}, "mime": mime, "sha256": digest, "size_bytes": len(data)}

    def __call__(self, app, tool, arguments=None, *, timeout=60):
        self.calls.append((app, tool, arguments))
        if self.down:
            return {"ok": False, "error": "hub not reachable"}
        if tool == "atlas_file_download":
            digest, name = self.files[arguments["file_id"]]
            if arguments["revision"] != "sha256:" + digest:
                return {"ok": True, "result": {"ok": True, "state": "missing"}}
            return {"ok": True, "result": {"ok": True, "state": "available", "download_url": "/" + digest, "filename": name}}
        if tool == "atlas_file_upload":
            return {"ok": True, "result": {"ok": True, "file": {"uri": f"hoard://atlas/file/up{len(self.calls)}", "revision": "sha256:x"}}}
        if tool in ("campaign_draft_from_asset", "album_from_stills"):
            return {"ok": True, "result": {"status": "done", "request_id": arguments["request_id"], "outputs": [],
                                           "result": {"uri": f"hoard://{app}/thing/1", "revision": "1"}, "details": {}}}
        if tool == "voice_tts":
            return {"ok": True, "result": {"path": str(self.folder / "voice.wav")}}
        raise AssertionError(tool)


@pytest.fixture
def family(services, tmp_path, monkeypatch):
    folder = tmp_path / "atlas"
    folder.mkdir()

    class Files(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(folder), **k)

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(bm.fam_open, "apps", lambda *a, **k: {"atlas": {"url": f"http://127.0.0.1:{server.server_port}"}})
    monkeypatch.setattr(bm, "WAIT_S", 600)      # the machine may be busy: these tests are about the result, not the wait
    fake = Family(folder)
    services.family_call = fake
    yield fake
    server.shutdown()
    server.server_close()


def board(shots, request="r1", revision="1", **payload):
    return {"v": 1, "request_id": request, "flow_id": "trip", "origin": {"uri": "hoard://daguerre/board/b1", "revision": revision},
            "scope": {"sphere": "personal", "project": "demo"}, "project": {"uri": "hoard://atlas/project/demo", "revision": "1"},
            "payload": {"shots": shots, "frame_rate": 25, "title": "Un paseo", **payload}}


def shot(family, key, colour, ms, caption=""):
    out = {"key": key, "source": {"uri": f"hoard://daguerre/photo/{key}-{colour[0]}", "revision": "1"}, "image": family.asset(_png(colour)), "duration_ms": ms}
    return {**out, "caption": caption} if caption else out


def clips(services, pid):
    return {c.id: (c.start, c.end, c.media, c.text) for _, c in projects.doc(services, pid).all_clips()}


def near(a, b):
    return all(abs(x - y) < 24 for x, y in zip(a, b))


@needs_ffmpeg
def test_replacing_one_photo_makes_another_version_and_moves_nothing(services, family):
    shots = [shot(family, "a", BLUE, 1200, "Salida del puerto"), shot(family, "b", GREEN, 800, "El faro"), shot(family, "c", GOLD, 1000)]
    first = call_tool(services, "production_from_board", board(shots))
    pid = first["details"]["project_id"]
    assert first["status"] == "done" and first["result"]["uri"] == f"hoard://prospero/production/{pid}"
    assert [(u["key"], u["start_ms"], u["ref"]["locator"]) for u in first["details"]["uses"]] == [("a", 0, "shot:a"), ("b", 1200, "shot:b"), ("c", 2000, "shot:c")]
    assert call_tool(services, "production_from_board", board(shots)) == first == call_tool(services, "family_delivery_get", {"request_id": "r1"})
    assert call_tool(services, "production_from_board", board(shots[:2]))["code"] == "request_mismatch"
    before = clips(services, pid)

    # something done by hand survives the next delivery, and is a version of its own
    main = projects.doc(services, pid).main_track().clips
    projects.edit(services, pid, [{"op": "set", "clip": main[2].id, "props": {"fade_out": 200}}], label="Fundido")
    swapped = copy.deepcopy(shots)
    swapped[1] = shot(family, "b", RED, 800, "El faro")
    second = call_tool(services, "production_from_board", board(swapped, "r2", "2"))
    assert second["details"]["project_id"] == pid and not second["details"]["created"]
    assert second["details"]["changed"] == [{"key": "b", "position": 2, "what": ["picture"]}] and second["details"]["unchanged"] == 2
    after = clips(services, pid)
    assert {k: (v[0], v[1], v[3]) for k, v in before.items()} == {k: (v[0], v[1], v[3]) for k, v in after.items()}
    assert [k for k in before if before[k] != after[k]] == [main[1].id]
    assert projects.doc(services, pid).main_track().clips[2].fade_out == 200
    listing = call_tool(services, "montage_versions", {"project": pid})
    assert [v["version"] for v in listing["versions"]] == [3, 2, 1] and listing["current"] == 3
    change = call_tool(services, "montage_versions", {"project": pid, "action": "compare", "version": 2, "other": 3})["changes"]
    assert [c["clip"] for c in change] == [main[1].id] and "media" in change[0] and "time" not in change[0]

    def export(version):
        job = services.jobs.wait(call_tool(services, "render_start", {"project": pid, "preset": "preview", "version": version, "subtitles": True})["job"])
        assert job["state"] == "done", job["error"]
        return job["result"]

    old, new = export(1), export(3)
    assert (old["version"], new["version"]) == (1, 3) and old["sha256"] != new["sha256"]
    assert old["revision"] == first["result"]["revision"] and new["production"]["locator"] == "version:3"
    assert "El faro" in Path(old["subtitles"]).read_text("utf-8")
    assert Path(old["subtitles"]).read_text("utf-8") == Path(new["subtitles"]).read_text("utf-8")

    def colour(render, ms):
        out = services.config.work_dir / f"{render['id']}-{ms}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        ff.run(services.tools(), ["-ss", str(ms / 1000), "-i", render["path"], "-frames:v", "1", "-y", str(out)])
        with Image.open(out) as im:
            return im.convert("RGB").getpixel((im.width // 2, im.height // 3))

    assert near(colour(old, 1600), GREEN) and near(colour(new, 1600), RED)
    assert near(colour(old, 600), BLUE) and near(colour(new, 600), BLUE) and near(colour(new, 2400), GOLD)
    made = {v["version"]: [r["id"] for r in v["renders"]] for v in versions.listing(services, pid)["versions"]}
    assert made[1] == [old["id"]] and made[3] == [new["id"]]


@needs_ffmpeg
def test_order_durations_and_shots_that_come_and_go(services, family):
    shots = [shot(family, "a", BLUE, 1000, "Uno"), shot(family, "b", GREEN, 800, "Dos"), shot(family, "c", GOLD, 600, "Tres")]
    pid = call_tool(services, "production_from_board", board(shots))["details"]["project_id"]
    again = [shots[2], {**shots[0], "duration_ms": 1500}, shot(family, "d", RED, 400, "Nuevo")]
    done = call_tool(services, "production_from_board", board(again, "r2", "2"))["details"]
    assert (done["added"], done["removed"], done["duration_ms"]) == (["d"], ["b"], 2500)
    doc = projects.doc(services, pid)
    assert [(c.start, c.end) for c in doc.main_track().clips] == [(0, 600), (600, 2100), (2100, 2500)]
    assert [(c.start, c.end, c.text) for t, c in doc.all_clips() if t.kind == "text"] == [(0, 600, "Tres"), (600, 2100, "Uno"), (2100, 2500, "Nuevo")]
    versions.restore(services, pid, 1)
    assert projects.doc(services, pid).duration == 2400 and versions.current(services, pid)["version"] == 1


@needs_ffmpeg
def test_replace_here_add_voice_and_send_the_version(services, family, media_dir):
    ff.run(services.tools(), ["-f", "lavfi", "-i", "sine=f=300:d=1.5", "-y", str(family.folder / "voice.wav")])
    shots = [shot(family, "a", BLUE, 1000, "Uno"), shot(family, "b", GREEN, 2000, "Dos"), shot(family, "c", GOLD, 600)]
    pid = call_tool(services, "production_from_board", board(shots))["details"]["project_id"]
    pic = media.import_path(services, str(media_dir / "pic.png"))["id"]
    was = clips(services, pid)
    old = was[projects.doc(services, pid).main_track().clips[1].id][2]
    done = call_tool(services, "montage_shot_replace", {"project": pid, "shot": "2", "media": pic})
    assert (done["shot"], done["version"], done["start_ms"], done["duration_ms"]) == ("b", 2, 1000, 2000)
    assert sum(1 for k, v in clips(services, pid).items() if v != was[k]) == 1
    view = call_tool(services, "montage_shots", {"project": pid})
    assert [s["replaced_here"] for s in view["shots"]] == [False, True, False] and view["current"] == 2
    assert call_tool(services, "montage_shot_replace", {"project": pid, "shot": "b", "media": pic})["unchanged"]
    with pytest.raises(LumiereError, match="older versions"):       # version 1 still shows the picture that was replaced
        media.delete(services, old)

    job = services.jobs.wait(call_tool(services, "montage_narrate", {"project": pid, "voice": "sol"})["job"])
    assert job["state"] == "done", job["error"]
    assert job["result"]["narrated"] == 2 and job["result"]["longer_shots"] == ["a"]
    doc = projects.doc(services, pid)
    assert [(c.start, c.duration) for c in doc.main_track().clips] == [(0, 1750), (1750, 2000), (3750, 600)]
    assert [(c.start, c.duration) for t, c in doc.all_clips() if t.role == "voice"] == [(0, 1500), (1750, 1500)]

    render = services.jobs.wait(call_tool(services, "render_start", {"project": pid, "preset": "preview"})["job"])["result"]
    receipt = call_tool(services, "montage_send", {"project": pid, "channel": "youtube"})
    sent = family.calls[-1]
    assert receipt["status"] == "done" and sent[:2] == ("mercator", "campaign_draft_from_asset")
    assert sent[2]["origin"]["locator"] == f"version:{render['version']}" and sent[2]["origin"]["revision"] == render["revision"]
    assert sent[2]["payload"]["creative"] == {"uri": f"hoard://lumiere/render/{render['id']}", "revision": render["sha256"], "locator": f"version:{render['version']}"}
    count = len(family.calls)
    assert call_tool(services, "montage_send", {"project": pid, "channel": "youtube"}) == receipt and len(family.calls) == count
    album = call_tool(services, "montage_send", {"project": pid, "target": "daguerre"})
    assert album["status"] == "done" and [f["at_ms"] for f in family.calls[-1][2]["payload"]["frames"]] == [875, 2750, 4050]


@needs_ffmpeg
def test_poses_keep_their_own_time(services, family):
    sheet = Image.new("RGBA", (30, 20), (0, 0, 0, 0))
    for i, colour in enumerate((BLUE, GREEN, RED)):
        sheet.paste((*colour, 255), (i * 10, 0, i * 10 + 10, 20 if i != 1 else 10))
    out = BytesIO()
    sheet.save(out, "PNG")
    frames = [{"key": k, "x": i * 10, "y": 0, "width": 10, "height": 10 if i == 1 else 20, "duration_ms": ms}
              for i, (k, ms) in enumerate((("idle", 120), ("jump", 80), ("land", 240)))]
    body = {**board([]), "origin": {"uri": "hoard://seurat/model/m1", "revision": "3"}, "payload": {"strip": family.asset(out.getvalue()), "frames": frames, "loops": 2}}
    done = call_tool(services, "import_pose_strip", body)
    assert done["status"] == "done", done
    doc = projects.doc(services, done["details"]["project_id"])
    assert [c.duration for c in doc.main_track().clips] == [120, 80, 240] * 2 and doc.canvas.fps == 25
    assert done["details"]["uses"][1]["ref"]["locator"].endswith(":jump")

    montage = call_tool(services, "production_from_board", board([shot(family, "a", BLUE, 1000)], "r8"))
    target = {**copy.deepcopy(body), "request_id": "r9"}
    target["payload"]["target"] = montage["result"]
    added = call_tool(services, "import_pose_strip", target)
    doc = projects.doc(services, montage["details"]["project_id"])
    assert added["details"]["project_id"] == montage["details"]["project_id"]
    assert [c.start for c in doc.main_track().clips] == [0, 1000, 1120, 1200, 1440, 1560, 1640]
    broken = {**copy.deepcopy(body), "request_id": "r10"}
    broken["payload"]["frames"][2]["x"] = 25
    assert call_tool(services, "import_pose_strip", broken)["code"] == "frame_outside_strip"


@needs_ffmpeg
def test_style_makes_a_variant_and_bad_files_leave_nothing(services, family):
    first = call_tool(services, "production_from_board", board([shot(family, "a", BLUE, 1000, "Uno")]))
    pid, base = first["details"]["project_id"], first["result"]["revision"]
    style = {**board([], "s1"), "origin": {"uri": "hoard://vitruvius/project/p1", "revision": "4"},
             "payload": {"target": first["result"], "palette": ["#F4E9D8", "#22303C", "#C8553D"], "typefaces": ["Georgia"], "base_revision": base}}
    variant = call_tool(services, "apply_style_revision", style)
    doc = projects.doc(services, variant["details"]["project_id"])
    title = next(c for t, c in doc.all_clips() if t.kind == "text")
    assert variant["details"]["project_id"] != pid and (doc.canvas.background, title.style.color, title.style.font) == ("#22303C", "#F4E9D8", "Georgia")
    assert versions.current(services, pid)["revision"] == base
    stale = {**style, "request_id": "s2", "payload": {**style["payload"], "base_revision": "0" * 24}}
    assert call_tool(services, "apply_style_revision", stale)["code"] == "revision_unavailable"

    count = len(projects.list_projects(services))
    other = {"origin": {"uri": "hoard://daguerre/board/other", "revision": "1"}}
    bad = shot(family, "x", RED, 500)
    bad["image"] = {**bad["image"], "sha256": "0" * 64}
    assert call_tool(services, "production_from_board", {**board([bad], "r3"), **other}) == {
        "status": "failed", "request_id": "r3", "code": "revision_unavailable", "retryable": False}
    retry = {**board([shot(family, "y", (9, 9, 9), 500)], "r4"), **other}
    family.down = True
    assert call_tool(services, "production_from_board", retry)["retryable"] and len(projects.list_projects(services)) == count
    family.down = False
    assert call_tool(services, "production_from_board", retry)["status"] == "done"
    assert call_tool(services, "family_delivery_get", {"request_id": "nope"}) == {"status": "missing", "request_id": "nope"}
