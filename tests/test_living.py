"""A video made from a thing of another app, and what it is told when that thing changes."""
import json
from io import BytesIO

import pytest
from PIL import Image
from starlette.testclient import TestClient

from prosperos_hoard import living
from prosperos_hoard.studio import create_app

URI = "hoard://lector/deck/7"


class Reader:
    """What the Hub answers about one presentation, as long as it is asked with the addresses it gives."""

    def __init__(self):
        self.slides = [("El puerto", "Menos barcos y más carga.", "#1d3a4f"), ("Los barcos", "Han entrado cuatrocientos doce barcos este invierno.", "#5a3b2e"),
                       ("La carga", "Cada barco trae más que antes.", "#2f4a35")]

    def __call__(self, path, *, timeout=60.0):
        def say(value):
            return json.dumps(value).encode(), "application/json"
        if path.startswith("/api/things/one"):
            return say({"thing": {"uri": URI, "title": "Balance", "type": "deck", "app": "lector", "app_name": "Lector", "formats": ["text/markdown"],
                                  "revision": str(hash(tuple(self.slides)))}})
        if path.startswith("/api/things/preview"):
            return say({"blocks": [{"as": "gallery", "total": len(self.slides), "images": [{"src": f"/asset/{c[1:]}", "alt": t} for t, _, c in self.slides]}]})
        if path.startswith("/asset/"):
            out = BytesIO()
            Image.new("RGB", (320, 180), "#" + path[7:]).save(out, "PNG")
            return out.getvalue(), "image/png"
        assert path.startswith("/api/things/material") and "text%2Fmarkdown" in path
        return "\n---\n".join(f"# {t}\n\nDato\n\n<!-- Notas: {n} -->" for t, n, _ in self.slides).encode(), "text/markdown"


@pytest.fixture()
def studio(tmp_path, monkeypatch):
    reader = Reader()
    monkeypatch.setattr(living, "ask", reader)
    monkeypatch.setattr(living, "KNOWN_S", 0.0)
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1:8815") as client:
        def post(path, body, status=200):
            answer = client.post(path, json=body, headers={"x-hoard-request": "1"})
            assert answer.status_code == status, answer.text
            return answer.json()
        yield client, post, reader


def cut(client, project):
    doc = client.get(f"/editing/api/projects/{project}").json()["doc"]
    shots = next(t for t in doc["tracks"] if t["role"] == "main")["clips"]
    return shots, [c["text"].replace("\n", " ") for t in doc["tracks"] if t["name"] == "Subtítulos" for c in t["clips"]]


def test_a_presentation_becomes_shots_and_its_changes_arrive_as_changes(studio):
    client, post, reader = studio
    made = post("/api/studio/video-from-thing", {"uri": URI})
    project = made["production"]
    shots, words = cut(client, project)
    assert made["shots"] == 3 and words == [n for _, n, _ in reader.slides]
    assert client.get(f"/api/studio/source?project={project}").json()["source"]["changed"] is False

    reader.slides = [reader.slides[0], ("Los barcos", "Han entrado trescientos barcos este invierno.", "#5a3b2e"),
                     ("Quién falta", "Faltan los barcos pequeños de pesca.", "#24455a"), reader.slides[2]]
    assert client.get(f"/api/studio/source?project={project}").json()["source"]["changed"] is True
    assert [v["production"] for v in client.get("/api/studio/sources").json()["videos"] if v["changed"]] == [project]
    told = post("/api/studio/video-update", {"production": project})
    assert (told["added"], told["changed"], told["removed"]) == (1, 1, 0)
    assert cut(client, project) == (shots, words)                    # nothing enters before it is kept
    marks = client.get(f"/api/family/montage-proposals?project={project}").json()["marks"]
    new = [m for m in marks if m["does"] == "insert"]
    assert len(new) == 2 and len({m["start"] for m in new}) == 1    # the shot and its words, in the same place
    assert {m["does"] for m in marks if m not in new} <= {"text", "set", "extend", "cut"}

    kept = client.post(f"/api/family/proposals/{told['proposal']['id']}/decide", json={"keep": "all"}, headers={"x-hoard-request": "1"})
    assert kept.status_code == 200 and not kept.json().get("failed"), kept.text
    after, said = cut(client, project)
    assert len(after) == 4 and said == [n for _, n, _ in reader.slides]
    assert post("/api/studio/video-update", {"production": project})["changes"] == 0


def test_keeping_all_takes_the_title_out_with_its_shot(studio):
    client, post, reader = studio
    project = post("/api/studio/video-from-thing", {"uri": URI})["production"]
    reader.slides = [reader.slides[0], reader.slides[2], ("Otra idea", "Nada de lo que había antes sigue aquí ahora.", "#401020")]
    told = post("/api/studio/video-update", {"production": project})
    assert told["removed"] == 1
    kept = client.post(f"/api/family/proposals/{told['proposal']['id']}/decide", json={"keep": "all"}, headers={"x-hoard-request": "1"})
    assert kept.status_code == 200, kept.text
    assert cut(client, project)[1] == [n for _, n, _ in reader.slides]


def test_what_the_person_does_not_want_does_not_come_back(studio):
    client, post, reader = studio
    project = post("/api/studio/video-from-thing", {"uri": URI, "shape": "9:16"})["production"]
    assert client.get(f"/editing/api/projects/{project}").json()["doc"]["canvas"]["height"] == 1920
    reader.slides.append(("Otra cosa", "Esto no va en el vídeo de ninguna manera.", "#401020"))
    told = post("/api/studio/video-update", {"production": project})
    again = post("/api/studio/video-update", {"production": project})      # asked twice, told once
    assert again["proposal"]["id"] == told["proposal"]["id"]
    client.post(f"/api/family/proposals/{told['proposal']['id']}/decide", json={"discard": "all"}, headers={"x-hoard-request": "1"})
    reader.slides[0] = ("El puerto", "Menos barcos, más carga y más ruido.", "#1d3a4f")
    told = post("/api/studio/video-update", {"production": project})
    assert (told["added"], told["changed"]) == (0, 1)


def test_undecided_news_is_told_again_with_what_there_is_now(studio):
    client, post, reader = studio
    project = post("/api/studio/video-from-thing", {"uri": URI})["production"]
    first, reader.slides = reader.slides, reader.slides + [("Más", "Una frase que todavía no estaba en ningún sitio.", "#112233")]
    old = post("/api/studio/video-update", {"production": project})["proposal"]["id"]
    reader.slides = reader.slides + [("Y más", "Otra frase distinta que llega después de la primera.", "#332211")]
    told = post("/api/studio/video-update", {"production": project})
    assert told["added"] == 2 and told["proposal"]["id"] != old
    waiting = client.get(f"/api/family/proposals?uri=hoard://prospero/production/{project}").json()["proposals"]
    assert [p["id"] for p in waiting] == [told["proposal"]["id"]]


def test_an_article_is_read_in_sentences_and_a_sound_keeps_its_time():
    scenes = living.scenes_of_text("# El faro\n\nLa lámpara no gira. Gira la lente que la rodea, con cientos de prismas que doblan la luz.\n\n- Se limpia cada semana.\n")
    assert scenes[0]["title"] and scenes[0]["caption"] == "El faro" and scenes[-1]["caption"] == "Se limpia cada semana."
    parts = living._shared("Nadie. " + "Lleva un temporizador desde hace veinte años y nunca ha fallado. " * 4, "Hugo", 9000)
    assert len(parts) > 1 and sum(p["ms"] for p in parts) == 9000 and all(len(p["caption"]) <= living.CAPTION for p in parts)
    assert living.plain("**Hola** [mundo](http://x) <!-- no --> `ya`") == "Hola mundo ya"


def test_a_thing_that_is_gone_is_said_so(studio, monkeypatch):
    client, post, _ = studio

    def gone(path, *, timeout=60.0):
        raise living.AppError("not_found", "no app has that thing", status=404)
    monkeypatch.setattr(living, "ask", gone)
    assert post("/api/studio/video-from-thing", {"uri": URI}, 404)["code"] == "not_found"
