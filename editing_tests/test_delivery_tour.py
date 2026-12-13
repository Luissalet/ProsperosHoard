import pytest
from pydantic import ValidationError

from conftest import needs_ffmpeg
from prosperos_hoard.editing import media, projects
from prosperos_hoard.editing.agent_tools import Empty, ProjectCreateArgs, run_presets, run_project_create
from prosperos_hoard.editing.delivery_tour import Tour
from prosperos_hoard.editing.errors import Conflict, LumiereError


@pytest.mark.parametrize("views", [
    [], [{"media": ""}], [{"media": "x", "title": "a" * 73}], [{"media": "x", "duration_ms": True}],
    [{"media": "x", "duration_ms": 499}], [{"media": "x", "duration_ms": 60001}],
    [{"media": "x", "caption": "wrong key"}], [{"media": "x"}] * 201,
])
def test_bad_storyboard(views):
    with pytest.raises(ValidationError):
        Tour(views=views)


@needs_ffmpeg
def test_tour_editable_independent_and_repeatable(services, media_dir):
    assert run_presets(services, Empty())["delivery_tour"] is True
    mid = media.import_path(services, str(media_dir / "pic.png"), prepare=False)["id"]
    existing = projects.create(services, "Other project", media=[mid])
    views = [{"media": mid, "title": "Acceso principal", "duration_ms": 1200}, {"media": mid},
             {"media": mid, "title": "W" * 72, "duration_ms": 500}]

    def run(**kwargs):
        return run_project_create(services, ProjectCreateArgs(preset="reels", tour=Tour(views=views, **kwargs)))

    plan = run(preview=True)["tour"]
    assert plan["duration_ms"] == 4700
    assert [v["start_ms"] for v in plan["views"]] == [0, 1200, 4200]
    assert len(projects.list_projects(services)) == 1
    token = plan["token"]
    views.reverse()
    with pytest.raises(Conflict):
        run(expected=token)
    assert len(projects.list_projects(services)) == 1
    views.reverse()
    saved = run(expected=token)
    assert saved["tour"] == plan and saved["rev"] == 1
    assert projects.view(services, existing["id"])["doc"] == existing["doc"]
    p = projects.doc(services, saved["id"])
    assert p.duration == 4700
    assert [(c.start, c.end, c.text) for tr, c in p.all_clips() if tr.kind == "text"] == [
        (0, 1200, "Acceso principal"), (4200, 4700, "W" * 36 + "\n" + "W" * 36)]
    assert all(c.mute and c.transform.fit == "contain" and "pic" not in c.label for c in p.main_track().clips)
    assert not any(c for tr, c in p.all_clips() if tr.kind == "audio")
    assert not projects.view(services, saved["id"])["issues"]


@needs_ffmpeg
def test_failed_tour_does_not_create_partial_project(services, media_dir):
    pic, video = [media.import_path(services, str(media_dir / name), prepare=False)["id"] for name in ("pic.png", "talk.mp4")]
    views = [{"media": pic}]
    for item in ({"media": video}, {"media": pic, "title": "x\0y"}):
        with pytest.raises(LumiereError):
            projects.create(services, "Test", tour=Tour(views=views + [item]))
    for option in ({"media": [pic]}, {"from_project": "other"}, {"template": "sample"}, {"slots": {"main": pic}}):
        with pytest.raises(LumiereError):
            run_project_create(services, ProjectCreateArgs(tour=Tour(views=views), **option))
    assert not projects.list_projects(services)
