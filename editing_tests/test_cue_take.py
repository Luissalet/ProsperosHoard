"""A title bounds a take, even across a picture cut. Nothing else ripples."""
import pytest

from conftest import needs_ffmpeg
from prosperos_hoard.editing import commands, media, projects
from prosperos_hoard.editing.cue_take import _check_streams
from prosperos_hoard.editing.errors import Conflict, LumiereError
from prosperos_hoard.editing.timeline import validate


@pytest.mark.parametrize("streams", [
    [{"codec_type": "video", "duration": 3}],
    [{"codec_type": "video", "duration": "N/A"}, {"codec_type": "audio", "duration": 3}],
    [{"codec_type": "video", "duration": 3}, {"codec_type": "audio", "duration": 1.99}],
    [{"codec_type": "video", "duration": 3}, {"codec_type": "audio", "duration": 3, "start_time": "0.12"}],
    [{"codec_type": "video", "duration": 3, "start_time": "0.08"}, {"codec_type": "audio", "duration": 3}],
])
def test_bad_streams(streams):
    with pytest.raises(LumiereError):
        _check_streams({"streams": streams}, 2000, True)


@pytest.fixture
def montage(services, media_dir):
    def load(filename):
        return media.import_path(services, str(media_dir / filename), prepare=False)["id"]
    source, video, still = map(load, ["talk.mp4", "vert.mp4", "pic.png"])
    pid = projects.create(services, "Montaje")["id"]
    media.put_analysis(services, source, "scenes", {"cuts": [{"t": 2000}, {"t": 4000}]})
    commands.run(services, pid, "reference_layers", {
        "media": source, "srt": "00:00:01,300 --> 00:00:02,800\nFirst\n\n00:00:05,000 --> 00:00:06,000\nSecond"})
    before = projects.doc(services, pid)
    cue = before.tracks[-1].clips[0].id
    audio = before.tracks[-2].clips[0].id
    return pid, before, cue, audio, video, still


@needs_ffmpeg
@pytest.mark.parametrize("with_sound", [False, True])
def test_take_receipt_ranges_undo_and_redo(services, montage, with_sound):
    pid, before, cue, audio, video, still = montage
    args = {"cue": cue, "media": video if with_sound else still, "text": "Updated"}
    if with_sound:
        args.update(src_in_ms=900, audio_clip=audio)
    def run(**kwargs):
        return commands.run(services, pid, "cue_take", args, **kwargs)["summary"]
    preview = run(preview=True)
    assert preview["shots"] == 2 and preview["start_ms"] == 1300 and preview["end_ms"] == 2800
    assert projects.doc(services, pid).dump() == before.dump()
    with pytest.raises(LumiereError, match="Preview"):
        run()
    args["expected"] = preview["token"]
    assert run() == preview
    after = projects.doc(services, pid)
    assert after.duration == before.duration and not validate(after)
    assert before.main_track() == after.main_track()
    assert after.find(cue)[1].text == "Updated"
    assert after.tracks[-1].clips[-1] == before.tracks[-1].clips[-1]
    overlay = after.tracks[-2].clips[0]
    assert overlay.start == 1300 and overlay.end == 2800 and overlay.mute and overlay.transform.fit == "cover"
    if with_sound:
        left, line, right = after.find(audio)[0].clips
        assert (left.start, left.src_out, left.end) == (0, 1300, 1300)
        assert (right.start, right.src_in, right.end) == (2800, 2800, before.duration)
        assert (line.media, line.start, line.end, line.src_in, line.src_out) == (video, 1300, 2800, 900, 2400)
        assert (overlay.src_in, overlay.src_out) == (line.src_in, line.src_out)
    else:
        assert before.find(audio)[0] == after.find(audio)[0]
    with pytest.raises((Conflict, LumiereError)):
        run()
    projects.undo(services, pid)
    assert projects.doc(services, pid).dump() == before.dump()
    projects.redo(services, pid)
    assert projects.doc(services, pid).dump() == after.dump()


@needs_ffmpeg
def test_invalid_or_stale_plans_do_not_touch_the_project(services, montage):
    pid, before, cue, audio, video, still = montage
    args = {"cue": cue, "media": video}
    def preview(**kwargs):
        return commands.run(services, pid, "cue_take", {**args, **kwargs}, preview=True)["summary"]
    token = preview()["token"]
    for bad in [{"src_in_ms": 4600}, {"src_in_ms": -1}, {"src_in_ms": True}, {"audio_clip": cue},
                {"audio_clip": audio, "media": still}, {"text": " "}, {"cue": audio}]:
        with pytest.raises(LumiereError):
            preview(**bad)
    with pytest.raises(Conflict):
        preview(text="Other", expected=token)
    assert projects.doc(services, pid).dump() == before.dump()
    projects.edit(services, pid, [{"op": "set", "clip": cue, "props": {"text": "Edited"}}])
    with pytest.raises(Conflict):
        commands.run(services, pid, "cue_take", {**args, "expected": token})
    assert projects.doc(services, pid).find(cue)[1].text == "Edited"


@needs_ffmpeg
@pytest.mark.parametrize("corner", ["bottom_left", "bottom_right", "top_left", "top_right"])
@pytest.mark.parametrize("line", ["Landing", "Flight 25\nLanding"])
def test_presenter_leaves_the_caption_and_original_shots_clear(services, montage, corner, line):
    pid, before, cue, audio, video, _ = montage
    args = {"cue": cue, "media": video, "text": line, "corner": corner, "diameter_pct": 35, "audio_clip": audio}

    def run(**kwargs):
        return commands.run(services, pid, "cue_take", args, actor="agent", **kwargs)

    draft = run(preview=True)
    assert projects.doc(services, pid).dump() == before.dump() and "frame" not in draft
    info = draft["summary"]["presenter"]
    w, h = before.canvas.width, before.canvas.height
    assert (info["left_px"] < w / 2) == corner.endswith("left")
    assert (info["shift_px"] < 0) == corner.startswith("bottom")
    d = info["diameter_px"]
    assert abs(d - .35 * min(w, h)) <= 1
    style = before.find(cue)[1].style
    assert 0 < info["top_px"] < h - style.margin - style.size * len(line.splitlines()) - d
    args["expected"] = draft["summary"]["token"]
    with pytest.raises(Conflict):
        commands.run(services, pid, "cue_take", {**args, "diameter_pct": 36})
    assert run()["summary"] == draft["summary"]
    after = projects.doc(services, pid)
    take = after.tracks[-2].clips[0]
    assert not validate(after) and take.mute and take.mask.shape == "ellipse" and take.mask.feather > 0
    assert take.transform.fit == "contain" and before.main_track() == after.main_track()
    scale = min(w / 720, h / 1280) * take.transform.scale
    assert 720 * scale * take.mask.w == pytest.approx(d)
    assert 1280 * scale * take.mask.h == pytest.approx(d)
    assert w * (take.transform.x + .5) == pytest.approx(info["left_px"] + d / 2)
    assert h * (take.transform.y + .5) == pytest.approx(info["top_px"] + d / 2)
    projects.undo(services, pid)
    assert projects.doc(services, pid).dump() == before.dump()


@needs_ffmpeg
def test_presenter_middle_frame_is_a_draft(services, montage):
    import base64

    pid, before, cue, _, _, still = montage
    args = {"cue": cue, "media": still, "corner": "bottom_left"}
    draft = commands.run(services, pid, "cue_take", args, preview=True)
    assert draft["summary"]["presenter"]["diameter_pct"] == 30
    assert base64.b64decode(draft["frame"].split(",")[1]).startswith(b"\xff\xd8")
    assert projects.doc(services, pid).dump() == before.dump()


@needs_ffmpeg
def test_invalid_presenter_does_not_change_the_project(services, montage):
    pid, before, cue, _, video, _ = montage
    args = {"cue": cue, "media": video}
    for bad in [{"diameter_pct": 24}, {"corner": "wrong"}, {"corner": "top_left", "text": "line\n" * 22},
                *({"corner": "bottom_right", "diameter_pct": v} for v in (0, True, 15, 49, 28.5, "23"))]:
        with pytest.raises(LumiereError):
            commands.run(services, pid, "cue_take", {**args, **bad}, preview=True)
    assert projects.doc(services, pid).dump() == before.dump()


@pytest.mark.parametrize("w,h", [(1080, 1920), (1080, 1080), (1920, 1080)])
def test_presenter_respects_caption_bands_on_all_canvases(w, h):
    from prosperos_hoard.editing.cue_take import _presenter
    from prosperos_hoard.editing.timeline import Clip, TextStyle, Track, new_project

    p = new_project(w, h, 25)
    title = Clip(type="text", text="Title", length=1000, style=TextStyle(position="top", size=40))
    p.tracks.append(Track(kind="text", role="titles", clips=[title]))
    p.captions.enabled = True
    p.captions.position = "bottom"
    _, mask, frame = _presenter(p, {"width": 512, "height": 512}, title, None, "bottom_right", 30)
    assert mask.w == mask.h and frame["shift_px"] < 0
    assert frame["top_px"] + frame["diameter_px"] < h * .9
    assert frame["top_px"] > 140


@needs_ffmpeg
def test_overlay_ends_on_exact_frame_when_subtitles_start_at_9_2_seconds(tmp_path):
    import subprocess
    from prosperos_hoard.editing.render import compiler as c
    from prosperos_hoard.editing.timeline import Clip, Track, new_project

    ff = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-filter_complex_threads", "1"]
    path = tmp_path / "take.mp4"
    subprocess.run([*ff, "-f", "lavfi", "-i", "color=white:size=192x128:r=50:d=4", "-c:v", "libx264",
                    "-threads", "1", str(path)], check=True)
    (tmp_path / "text.ass").write_text("[Script Info]\nScriptType: v4.00+\n[Events]\n")
    source = c.MediaRef("take", str(path), "video", 192, 128, False, True, 4000, fps=50)
    p = new_project(192, 128, 50)
    p.tracks.append(Track(kind="video", role="overlay",
                          clips=[Clip(media="take", start=9200, src_in=320, src_out=1820, mute=True)]))
    out = c.Output(192, 128, 50, "50")
    cx = c.ChainCtx(out, lambda _: None, lambda _: None)
    # This chunk starts at frame 460. Converting 9.2 seconds to ticks via
    # floating point loses a tick before the subtitle filter and repeats one frame.
    g = c.chunk_graph(p, 1, 460, 560, out, lambda _: source, cx, "text.ass")
    raw = subprocess.check_output([*ff, *g.inputs[0], "-filter_complex", g.graph, "-map", "[vout]",
                                   "-frames:v", "100", "-r", "50", "-pix_fmt", "gray", "-f", "rawvideo", "-"], cwd=tmp_path)
    assert [x > 128 for x in raw[::192 * 128]] == [True] * 75 + [False] * 25


@needs_ffmpeg
def test_audio_limiter_preserves_sample_position(tmp_path):
    import subprocess
    import wave
    import numpy as np
    from prosperos_hoard.editing.render import compiler as c
    from prosperos_hoard.editing.timeline import Clip, Track, new_project

    samples = np.zeros(48000, dtype="<i2")
    samples[12000] = 10000
    with wave.open(str(tmp_path / "line.wav"), "wb") as w:
        w.setparams((1, 2, 48000, 0, "NONE", ""))
        w.writeframes(samples.tobytes())
    p = new_project()
    p.tracks.append(Track(kind="audio", role="voice", clips=[Clip(media="line", start=500, src_out=1000)]))
    source = c.MediaRef("line", "line.wav", "audio", 0, 0, True, False, 1000)
    g = c.audio_graph(p, 1500, lambda _: source, lambda *_: "line.wav")
    raw = subprocess.check_output(["ffmpeg", "-hide_banner", "-loglevel", "error", "-filter_complex", g.graph,
                                   "-map", "[aout]", "-ac", "1", "-f", "s16le", "-"], cwd=tmp_path)
    decoded = np.frombuffer(raw, dtype="<i2")
    assert len(decoded) == 72000 and decoded.argmax() == 36000
