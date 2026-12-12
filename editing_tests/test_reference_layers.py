import pytest

from conftest import needs_ffmpeg
from prosperos_hoard.editing import commands, media, projects
from prosperos_hoard.editing.errors import Conflict, LumiereError
from prosperos_hoard.editing.reference_layers import build, parse_srt
from prosperos_hoard.editing.timeline import Clip, new_project, validate

SRT = "\ufeff1\r\n00:00:01,700 --> 00:00:02,300\r\nCruza\r\nel corte\r\n\r\n2\r\n00:00:04,000 --> 00:00:05,100\r\nSegundo"
INFO = dict(id="vid", name="Referencia", duration_ms=6000, has_audio=True)
CUTS = [{"t": x} for x in (0, 4000, 2000, 4000, 6000)]


def test_source_times_and_layer_offsets():
    p = new_project()
    p.main_track().clips.append(Clip(media="prev", src_out=900))
    p, summary = build(p, INFO, CUTS, parse_srt(SRT), "srt")
    assert not validate(p)
    assert summary["shots"] == 3 and summary["cuts_ms"] == [2000, 4000]
    assert p.duration == 6900
    assert [(c.start, c.src_in, c.src_out, c.mute) for c in p.main_track().clips[1:]] == [
        (900, 0, 2000, True), (2900, 2000, 4000, True), (4900, 4000, 6000, True)]
    audio, titles = p.tracks[-2:]
    assert len(audio.clips) == 1 and not audio.clips[0].mute and audio.clips[0].end == 6900
    assert [(c.start, c.end, c.text) for c in titles.clips] == [(2600, 3200, "Cruza\nel corte"), (4900, 6000, "Segundo")]


@pytest.mark.parametrize("srt", ["", "broken", "00:00:00,000 --> 00:00:06,001\nLong", SRT.replace("04,000", "02,000"),
                                 SRT.replace("\r\n\r\n", "\n"), SRT.replace("01,700", "02,300")])
def test_bad_text_is_atomic(srt):
    p = new_project()
    with pytest.raises(LumiereError):
        build(p, INFO, CUTS, parse_srt(srt), "srt")
    assert p.duration == 0


def test_protect_tracks_and_preview():
    p = new_project()
    p.main_track().locked = True
    with pytest.raises(LumiereError):
        build(p, INFO, CUTS, [], "none")
    p.main_track().locked = False
    token = build(new_project(), INFO, CUTS, [], "none")[1]["token"]
    with pytest.raises(Conflict):
        build(p, INFO, [], [], "none", token)
    p.main_track().clips.append(Clip(media="prev", src_out=900))
    p.tracks[-1].clips.append(Clip(media="music", src_out=1000))
    with pytest.raises(LumiereError, match="Trim"):
        build(p, INFO, CUTS, [], "none")


@needs_ffmpeg
def test_command_preview_edit_undo(services, media_dir):
    mid = media.import_path(services, str(media_dir / "talk.mp4"), prepare=False)["id"]
    pid = projects.create(services, "Montaje")["id"]
    media.put_analysis(services, mid, "scenes", {"cuts": CUTS[:3]})
    args = {"media": mid, "srt": SRT}
    def run(**kwargs):
        return commands.run(services, pid, "reference_layers", args, **kwargs)["summary"]
    token = run(preview=True)["token"]
    assert projects.doc(services, pid).duration == 0
    args["expected"] = token
    assert run()["token"] == token
    with pytest.raises(Conflict):
        run()
    p = projects.doc(services, pid)
    assert len([c for t in p.tracks for c in t.clips if c.media == mid and not c.mute]) == 1
    text = p.tracks[-1].clips[0]
    projects.edit(services, pid, [{"op": "set", "clip": text.id, "props": {"text": "Revisado"}}])
    assert projects.doc(services, pid).tracks[-1].clips[0].text == "Revisado"
    projects.undo(services, pid)
    assert projects.doc(services, pid).dump() == p.dump()
    projects.undo(services, pid)
    assert projects.doc(services, pid).duration == 0
    projects.redo(services, pid)
    assert projects.doc(services, pid).dump() == p.dump()


@needs_ffmpeg
def test_silent_video_and_saved_text(services, media_dir):
    mid = media.import_path(services, str(media_dir / "scenes.mp4"), prepare=False)["id"]
    pid = projects.create(services, "Mudo")["id"]
    media.put_analysis(services, mid, "scenes", {"cuts": []})
    args = {"media": mid, "transcript": True}
    with pytest.raises(LumiereError, match="No saved"):
        commands.run(services, pid, "reference_layers", args)
    media.put_analysis(services, mid, "transcript", {"segments": [{"t0": 200, "t1": 700, "text": "Texto"}]})
    result = commands.run(services, pid, "reference_layers", args)["summary"]
    assert result["audio"] is False and result["shots"] == 1 and result["text_source"] == "transcript"
    assert not any(t.clips for t in projects.doc(services, pid).tracks if t.kind == "audio")


@needs_ffmpeg
def test_recast_multiple_shots_and_restore(services, media_dir):
    mid, video, image = [media.import_path(services, str(media_dir / name), prepare=False)["id"]
                         for name in ("talk.mp4", "vert.mp4", "pic.png")]
    pid = projects.create(services, "Tomas")["id"]
    media.put_analysis(services, mid, "scenes", {"cuts": [{"t": x} for x in (2000, 4000, 8000)]})
    args = {"media": mid, "srt": SRT, "takes": [
        {"shot": 4, "media": video, "src_in_ms": 2000},
        {"shot": 2, "media": image},
        {"shot": 1, "media": video, "src_in_ms": 3000},
    ]}
    def run(**kwargs):
        return commands.run(services, pid, "reference_layers", args, **kwargs)["summary"]
    plan = run(preview=True)
    assert [t["shot"] for t in plan["takes"]] == [1, 2, 4]
    assert "path" not in str(plan)
    args["expected"] = plan["token"]
    args["takes"][0]["src_in_ms"] -= 1
    with pytest.raises(Conflict):
        run()
    assert projects.doc(services, pid).duration == 0
    args["takes"][0]["src_in_ms"] += 1
    assert run() == plan
    p = projects.doc(services, pid)
    assert not validate(p)
    assert [(c.start, c.media, c.src_in, c.src_out, c.mute) for c in p.main_track().clips] == [
        (0, video, 3000, 5000, True), (2000, image, 0, 2000, True),
        (4000, mid, 4000, 8000, True), (8000, video, 2000, 6000, True)]
    audio, titles = p.tracks[-2:]
    assert [(c.media, c.start, c.end, c.mute) for c in audio.clips] == [(mid, 0, 12000, False)]
    assert [(c.start, c.end) for c in titles.clips] == [(1700, 2300), (4000, 5100)]
    projects.undo(services, pid)
    assert projects.doc(services, pid).duration == 0
    projects.redo(services, pid)
    assert projects.doc(services, pid).dump() == p.dump()


@needs_ffmpeg
def test_bad_take_never_appends_partial_edit(services, media_dir):
    mid, video, image, audio = [media.import_path(services, str(media_dir / name), prepare=False)["id"]
                                for name in ("talk.mp4", "vert.mp4", "pic.png", "clicks.wav")]
    pid = projects.create(services, "Revisión")["id"]
    media.put_analysis(services, mid, "scenes", {"cuts": [{"t": 6000}]})
    first = {"shot": 1, "media": image}
    for bad in [first, {}, {"shot": 3, "media": image}, {"shot": True, "media": image},
                {"shot": 2, "media": video, "src_in_ms": 1}, {"shot": 2, "media": audio},
                {"shot": 2, "media": image, "src_in_ms": 1}, {"shot": 2, "media": image, "src_in_ms": False}]:
        with pytest.raises(LumiereError):
            commands.run(services, pid, "reference_layers", {"media": mid, "takes": [first, bad]})
        assert projects.doc(services, pid).duration == 0
