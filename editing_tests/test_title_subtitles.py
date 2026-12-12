"""Sidecars for an explicitly selected text track use timeline coordinates, with no speech analysis."""

import pytest

from prosperos_hoard.editing import agent_tools, projects
from prosperos_hoard.editing.errors import Conflict, LumiereError, NotFound
from prosperos_hoard.editing.reference_layers import parse_srt
from prosperos_hoard.editing.render import ass, runner
from prosperos_hoard.editing.timeline import Clip, Project, TextStyle, Track


def title(start, length, text):
    return Clip(type="text", start=start, length=length, text=text,
                style=TextStyle(position="top", align="left", margin=40, animation="none"))


@pytest.fixture
def timeline():
    main = Track(kind="video", role="main", clips=[Clip(media="med_dummy", src_out=5000)])
    target = Track(kind="text", role="titles", hidden=True, clips=[
        title(4550, 1000, "Fin"), title(5250, 750, "Outside"),
        title(500, 1400, "Cámara\nÁrea 7 & luz"), title(2200, 400, "   ")])
    other = Track(kind="text", clips=[title(100, 1200, "Another title")])
    project = Project(tracks=[main, other, target])
    project.captions.enabled = project.captions.uppercase = True
    return project, target


def test_srt_uses_exact_edited_track_even_when_hidden(timeline):
    project, target = timeline
    before = project.model_dump()
    text = ass.title_subtitles(project, target.id, "srt")
    assert list(parse_srt(text)) == [(500, 1900, "Cámara\nÁrea 7 & luz"), (4550, 5000, "Fin")]
    assert before == project.model_dump()


def test_vtt_escapes_text_and_uses_the_project_end(timeline):
    project, target = timeline
    target.clips[2].text += " <B>"
    text = ass.title_subtitles(project, target.id, "vtt")
    assert text.startswith("WEBVTT\n\n00:00:00.500 --> 00:00:01.900\nCámara\nÁrea 7 &amp; luz &lt;B&gt;")
    assert "00:00:04.550 --> 00:00:05.000\nFin" in text
    assert text.count("-->") == 2


def test_ass_keeps_position_and_breaks_without_other_layers(timeline):
    project, target = timeline
    text = ass.title_subtitles(project, target.id, "ass")
    assert text.count("Dialogue:") == 2 and r"\an7\pos(40,40)" in text
    assert r"Cámara\NÁrea 7 & luz" in text
    assert "0:00:04.55,0:00:05.00" in text
    assert "Another title" not in text and "Outside" not in text
    default, counts = ass.build_ass(project, lambda _: [])
    assert counts["titles"] == 1 and "Another title" in default and "Cámara" not in default


def test_missing_wrong_kind_empty_or_unrepresentable(timeline):
    project, target = timeline
    with pytest.raises(NotFound):
        ass.title_subtitles(project, "missing", "srt")
    with pytest.raises(LumiereError, match="text track"):
        ass.title_subtitles(project, project.tracks[0].id, "srt")
    target.clips = [title(6000, 600, "Past end")]
    with pytest.raises(LumiereError, match="no subtitles"):
        ass.title_subtitles(project, target.id, "vtt")
    target.clips = [title(4999, 600, "Last millisecond")]
    assert "04,999 --> 00:00:05,000" in ass.title_subtitles(project, target.id, "srt")
    with pytest.raises(LumiereError, match="ASS precision"):
        ass.title_subtitles(project, target.id, "ass")


def test_revision_ripple_and_undo_share_a_snapshot(services, tmp_path):
    pid = projects.create(services, "Sidecars", width=640, height=360, fps=50)["id"]
    projects.edit(services, pid, [{"op": "add_text", "start": 2000, "length": 1200, "text": "Entrada\nsegunda línea"}])
    doc, rev = projects.snapshot(services, pid)
    tid = next(t.id for t in doc.tracks if t.kind == "text" and t.clips)
    before = runner.subtitles_export(services, pid, "srt", title_track=tid, expected_revision=rev)
    projects.edit(services, pid, [{"op": "delete_range", "start": 500, "end": 1500, "ripple": True}])
    out = tmp_path / "edit.srt"
    args = agent_tools.SubtitlesArgs(project=pid, title_track=tid, expected_revision=rev, path=str(out))
    with pytest.raises(Conflict):
        agent_tools.run_subtitles(services, args)
    assert not out.exists()
    actual = agent_tools.run_subtitles(services, args.model_copy(update={"path": "", "expected_revision": rev + 1}))
    assert list(parse_srt(actual["text"])) == [(1000, 2200, "Entrada\nsegunda línea")]
    projects.undo(services, pid)
    assert before == runner.subtitles_export(services, pid, "srt", title_track=tid)


@pytest.mark.parametrize("opts", [{"language": "en"}, {"dual": True}])
def test_translation_and_title_track_are_exclusive(services, opts):
    pid = projects.create(services, "Sidecars")["id"]
    with pytest.raises(LumiereError, match="separately"):
        runner.subtitles_export(services, pid, "srt", title_track="trk_fake", **opts)
