"""An agent proposes takes, cuts and lines; the person keeps some, discards others and takes one back."""
import json

import pytest
from starlette.testclient import TestClient

from prosperos_hoard import cut_document
from prosperos_hoard.editing.timeline import Clip, Project, Track, new_project
from prosperos_hoard.studio import create_app


def cut(**rows):
    p = new_project(1280, 720, 25)
    main = p.main_track()
    main.clips = [Clip(id="a", media="m1", start=0, src_in=0, src_out=4000), Clip(id="b", media="m2", start=4000, src_in=1000, src_out=6000),
                  Clip(id="c", media="m1", start=9000, src_in=0, src_out=3000)]
    p.tracks.append(Track(id="titles", kind="text", role="titles", clips=[
        Clip(id="t1", type="text", text="Llega el barco", start=500, length=1500), Clip(id="t2", type="text", text="Sube la escalera", start=9500, length=1000)]))
    p.tracks.append(Track(id="music", kind="audio", role="music", clips=[Clip(id="m", media="s1", start=0, src_in=0, src_out=12000)]))
    return Project.model_validate(p.dump())


def test_a_timeline_read_as_places_lays_out_the_same():
    p = cut()
    assert cut_document.absolute(cut_document.relative(p), p).dump() == p.dump()


def test_shortening_a_shot_is_one_change_and_the_rest_follows():
    p = cut()
    main = p.main_track().id
    doc = cut_document.relative(p)
    cut_document.put(doc, ("tracks", main, "clips", "b", "source"), "set", ["m2", [[1000, 2000], [4000, 6000]]])
    after = cut_document.absolute(doc, p)
    shots = after.main_track().clips
    assert [(c.start, c.end) for c in shots] == [(0, 4000), (4000, 5000), (5000, 7000), (7000, 10000)]
    assert [c.start for c in after.track("titles").clips] == [500, 7500] and after.track("music").clips[0].start == 0
    from prosperos_hoard.hoard_link.fam_proposals import diff

    steps = diff(cut_document.relative(p), cut_document.relative(after))
    assert [s["parts"][-2:] for s in steps] == [("b", "source")]


@pytest.fixture()
def studio(tmp_path):
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1:8815") as client:
        app = client.app
        head = {"authorization": "Bearer " + app.studio.token(), "x-agent-id": "faustus", "x-agent-session": "noche"}

        def call(name, arguments, status=200, **extra):
            answer = client.post("/api/agent/call", headers=head, json={"name": name, "arguments": arguments, "reason": "Quitar lo que sobra", **extra})
            assert answer.status_code == status, answer.text
            return answer.json()
        yield client, call, app.studio


def montage(call, studio):
    """A montage whose clips point at media written straight in the library: no file is read here."""
    pid = call("project_create", {"name": "Faro"})["id"]
    svc = studio.modules["editing"].app.state.services
    for mid, kind, length in (("m1", "video", 60000), ("m2", "video", 60000), ("s1", "audio", 60000)):
        svc.db.execute("INSERT INTO media(id, path, name, kind, fingerprint, duration_ms, has_video, has_audio, width, height, fps, created_ts) "
                       "VALUES (?, ?, ?, ?, ?, ?, ?, 1, 1280, 720, 25, 0)", (mid, "/nowhere/" + mid, mid, kind, mid, length, int(kind == "video")))
    svc.db.execute("UPDATE projects SET doc = ? WHERE id = ?", (json.dumps(cut().dump()), pid))
    return pid, svc


def test_cuts_are_kept_discarded_and_taken_back_one_by_one(studio):
    client, call, host = studio
    pid, svc = montage(call, host)
    uri = f"hoard://prospero/production/{pid}"
    opened = call("proposal_open", {"uri": uri, "request": "Déjalo más corto"})["id"]
    before = svc.db.one("SELECT doc, rev FROM projects WHERE id = ?", (pid,))
    main = next(t["id"] for t in json.loads(before["doc"])["tracks"] if t["role"] == "main")
    got = call("timeline_edit", {"project": pid, "ops": [{"op": "delete_range", "start": 5000, "end": 7000}]})
    assert got["proposal"]["applied"] is False and got["duration_ms"] == 10000
    call("timeline_edit", {"project": pid, "ops": [{"op": "delete", "clips": ["a"], "ripple": True}]})
    call("timeline_edit", {"project": pid, "ops": [{"op": "set", "clip": "t2", "props": {"text": "Sube despacio"}}]})
    call("proposal_ready", {"proposal": opened, "summary": "Un corte y un rótulo"})
    now = svc.db.one("SELECT doc, rev FROM projects WHERE id = ?", (pid,))
    assert (now["doc"], now["rev"]) == (before["doc"], before["rev"]), "nothing is written until it is kept"

    seen = client.get("/api/family/montage-proposals", params={"project": pid}).json()
    assert {(m["does"], m["clip"]) for m in seen["marks"]} == {("cut", "b"), ("cut", "m"), ("delete", "a"), ("text", "t2")}
    does = {m["does"]: m for m in seen["marks"] if m["clip"] != "m"}
    assert does["cut"]["spans"] == [[5000, 7000]] and does["cut"]["ms"] == -2000
    assert seen["duration_ms"] == 6000 and seen["was_ms"] == 12000

    decide = f"/api/family/proposals/{opened}/decide"
    kept = client.post(decide, json={"keep": [does["cut"]["change"], does["text"]["change"]], "discard": [does["delete"]["change"]]}).json()
    assert len(kept["kept"]) == 2 and not kept["failed"], kept
    p = json.loads(svc.db.one("SELECT doc FROM projects WHERE id = ?", (pid,))["doc"])
    shots = next(t for t in p["tracks"] if t["id"] == main)["clips"]
    titles = next(t for t in p["tracks"] if t["id"] == "titles")["clips"]
    assert sum((c["src_out"] - c["src_in"]) for c in shots) == 10000 and shots[0]["id"] == "a"
    assert [(c["text"], c["start"]) for c in titles] == [("Llega el barco", 500), ("Sube despacio", 7500)]

    decided = client.post(decide, json={"keep": [does["delete"]["change"]]}).json()
    if decided["kept"]:                                                       # a discarded one can still be taken
        client.post(f"/api/family/proposals/{opened}/undo", json={"changes": decided["kept"]})
    back = client.post(f"/api/family/proposals/{opened}/undo", json={"changes": [does["cut"]["change"]]}).json()
    assert back["ok"], back
    p = json.loads(svc.db.one("SELECT doc FROM projects WHERE id = ?", (pid,))["doc"])
    titles = next(t for t in p["tracks"] if t["id"] == "titles")["clips"]
    assert [(c["text"], c["start"]) for c in titles] == [("Llega el barco", 500), ("Sube despacio", 9500)]


def test_the_lines_of_a_script_wait_for_the_person(studio):
    client, call, host = studio
    folder = host.root / "productions" / "invierno"
    folder.mkdir(parents=True)
    segments = [{"text": "El faro lleva cien años encendido."}, {"text": "Nadie recuerda quién lo encendió."}, {"text": "Alguien sube la escalera."}]
    (folder / "state.json").write_text(json.dumps({
        "format": "prospero.production/1", "slug": "invierno", "name": "Invierno", "project_id": None, "status": "done", "kind": "short", "settings": {},
        "spec": {"kind": "short", "script": {"segments": segments}}, "done": {"script": {"segments": segments}, "timeline": {"timelines": {}}}}), encoding="utf-8")
    uri = "hoard://prospero/production/invierno"
    got = call("studio_production_script", {"production": "invierno", "script": {"segments": [
        {"id": "s1", "text": "El faro lleva un siglo encendido."}, {"id": "s3", "text": "Alguien sube la escalera a oscuras."}]}}, mode="propose")
    rows = client.get("/api/family/proposals/" + got["proposal"]["id"]).json()["changes"]
    assert sorted((c["op"], c["path"]) for c in rows) == [("delete", "lines/s2"), ("set", "lines/s1/text"), ("set", "lines/s3/text")]
    first = next(c for c in rows if c["path"] == "lines/s1/text")
    client.post(f"/api/family/proposals/{got['proposal']['id']}/decide", json={"keep": [first["id"]], "discard": [c["id"] for c in rows if c is not first]})
    state = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    assert [s["text"] for s in state["spec"]["script"]["segments"]] == ["El faro lleva un siglo encendido.", segments[1]["text"], segments[2]["text"]]
    assert "timeline" not in state["done"], "what was made from the old line is made again"
    assert client.get("/api/family/proposals", params={"uri": uri}).json()["proposals"][0]["counts"]["pending"] == 0


def test_the_sounds_and_seconds_of_a_wordless_film_wait_for_the_person(studio):
    from prosperos_hoard import director

    client, call, host = studio
    film = director.create(host.root, "Mudo", director={"wordless": True, "shots": [
        {"text": "Golpes.", "visual": "a lamp", "seconds": 2, "sounds": [{"sound": "thud", "at": 1}]}, {"text": "Silencio.", "visual": "a bed", "seconds": 3}]})
    path = host.root / "productions" / film["slug"] / "state.json"
    got = call("studio_director", {"action": "edit", "production": film["slug"], "changes": [
        {"id": "p1", "seconds": 1.5, "sounds": [{"sound": "thud", "at": .5, "place": "above"}, {"sound": "drop", "at": 1.2}]}, {"id": "p2", "motion": "still"}]}, mode="propose")
    rows = client.get("/api/family/proposals/" + got["proposal"]["id"]).json()["changes"]
    assert sorted((c["op"], c["path"]) for c in rows) == [("set", "lines/p1/seconds"), ("set", "lines/p1/sounds"), ("set", "lines/p2/motion")]
    keep = [c["id"] for c in rows if c["path"] == "lines/p1/sounds"]
    client.post(f"/api/family/proposals/{got['proposal']['id']}/decide", json={"keep": keep, "discard": [c["id"] for c in rows if c["id"] not in keep]})
    shots = json.loads(path.read_text(encoding="utf-8"))["spec"]["director"]["shots"]
    assert [(s["sound"], s["at"]) for s in shots[0]["sounds"]] == [("thud", .5), ("drop", 1.2)] and shots[0]["seconds"] == 2 and shots[1]["motion"] == "video"
