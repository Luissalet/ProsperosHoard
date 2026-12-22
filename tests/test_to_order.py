"""One call from another app: the portrait of a character, the poster of a chapter and its trailer, without a language model."""
import json
import re

import pytest
from PIL import Image

from prosperos_hoard import to_order

CHAPTER = """# 3. La lámpara

La noche en que se apagó el faro, Odila bajó los ciento doce escalones contando en voz alta. En el noventa oyó el agua.
No la de fuera: otra, más vieja, que respiraba dentro de la roca. —¿Quién anda ahí? —preguntó.
Nadie contestó. La luz del farol tembló sobre la piedra mojada y entonces vio la puerta azul.
Era una puerta de barco, con el nombre borrado. Odila puso la mano en la madera y la notó caliente.
Pensó en su madre. Pensó en el capitán. Empujó.
Al otro lado había un muelle, una lámpara encendida y un vestido rojo colgado de un clavo.
El capitán estaba muerto y siempre lo había estado."""


def finished(c, job):
    for _ in range(40):
        got = c.get("/api/agent/studio_job", params={"job_id": job["id"], "wait_s": 5}).json()
        if got["state"] in ("done", "failed", "cancelled"):
            assert got["state"] == "done", got
            return got
    raise AssertionError(got)


def picture(app, asset_id):
    asset = app.state.store.get_asset(asset_id)
    return Image.open(app.state.store.data_dir / asset["file_path"]).convert("RGB"), asset


def red(img):
    pixels = list(img.resize((60, 90)).getdata())
    return sum(1 for r, g, b in pixels if r > 120 and r > 1.7 * g and r > 1.7 * b) / len(pixels)


def test_a_portrait_wears_what_the_person_says(client):
    c, app, _ = client
    app.state.short_hooks = {"chat": _off}
    who = c.post("/api/agent/cast_import_character", json={"card": {"name": "Odila Brenn", "appearance": "farera de 42 años, capa corta"}}).json()["character_id"]
    grey = finished(c, c.post("/api/agent/studio_character_art", json={"character_id": who, "seed": 5}).json()["job"])
    dressed = c.post("/api/agent/studio_character_art", json={"character_id": who, "seed": 5, "direction": "con el vestido rojo"}).json()
    assert "vestido rojo" in dressed["final_prompt"] and "farera de 42" in dressed["final_prompt"] and "head to feet" in dressed["final_prompt"]
    img, asset = picture(app, finished(c, dressed["job"])["asset_ids"][0])
    assert asset["name"] == "Odila Brenn" and asset["height"] > asset["width"] and red(img) > 0.15 > red(picture(app, grey["asset_ids"][0])[0])


def _off(*_):
    raise ConnectionError("no model at night")


def test_a_poster_has_its_title_in_type_and_an_illustration_has_none(client):
    c, app, _ = client
    app.state.short_hooks = {"chat": _off}
    made = c.post("/api/agent/studio_text_picture", json={"text": CHAPTER, "direction": "Haz el cartel de este capítulo"}).json()
    assert made["poster"] is True and "No text" in made["prompt"] and "muerto" not in made["prompt"]
    ids = finished(c, made["job"])["asset_ids"]
    _, poster = picture(app, ids[0])
    assert poster["name"] == "La lámpara" and poster["recipe"]["template"] == "teaser_poster" and poster["recipe"]["fields"] == {"image": ids[1], "title": "La lámpara"} and (poster["width"], poster["height"]) == (1600, 2400)
    plain = c.post("/api/agent/studio_text_picture", json={"text": CHAPTER, "title": "La lámpara"}).json()
    assert plain["poster"] is False and plain["project_id"] == made["project_id"] and len(finished(c, plain["job"])["asset_ids"]) == 1


def test_there_is_nothing_to_draw_without_a_text_or_a_title(client):
    c, app, _ = client
    answer = c.post("/api/agent/studio_text_picture", json={"text": "  "})
    assert answer.status_code == 400 and "give the text" in answer.text
    assert not app.state.store.list_projects()["items"]


def test_a_trailer_shows_the_text_in_order_and_not_its_ending(client):
    c, app, _ = client
    app.state.short_hooks = {"chat": _off, "synthesize": _off, "transcribe": lambda *_: None}
    made = c.post("/api/agent/studio_text_trailer", json={"text": CHAPTER, "direction": "de 20 segundos"}).json()
    where = [to_order.plain(CHAPTER).index(line[:25]) for line in made["lines"]]
    assert where == sorted(where) and len(made["lines"]) == 4 and not any("muerto" in line for line in made["lines"])
    finished(c, made["job"])
    view = c.get("/api/agent/studio_production", params={"production": made["production"]}).json()
    assert view["status"] == "done", json.dumps(view)[:800]
    state = json.loads((app.state.store.data_dir / "productions" / made["production"] / "state.json").read_text())
    assert state["spec"]["timeline"]["aspects"] == ["16:9"] and state["spec"]["timeline"]["qualities"] == ["final"] and state["done"]["music"].get("asset_id")


def test_the_model_reads_the_text_when_there_is_one():
    asked = []

    def chat(messages, tokens, warmth, effort=None):
        asked.append(messages[-1]["content"])
        return '{"title": "x", "segments": [{"text": "Ciento doce escalones.", "visual": "a woman walks down a spiral stair"}]}'
    got = to_order.trailer(CHAPTER, "3. La lámpara", "más oscuro, de 1 minuto", "es", chat=chat)
    assert got["script"]["segments"][0]["visual"].startswith("a woman") and got["script"]["title"] == "La lámpara" and got["options"]["duration_s"] == 60 and "más oscuro" in asked[0]
    assert to_order.picture_prompt(CHAPTER, "La lámpara", "", True, lambda *a, **k: "A keeper on a stair.").startswith("A keeper on a stair. No text")
    assert re.search("escalones|farol|puerta", " ".join(to_order.moments(CHAPTER, 3)))


def test_a_picture_without_a_title_is_kept_by_its_first_words():
    assert to_order.first_words("un faro de noche\n\ncon la luna") == "Un faro de noche" and to_order.first_words("") == ""
    assert to_order.first_words("palabra " * 20).endswith("palabra…") and len(to_order.first_words("palabra " * 20)) <= 61


@pytest.mark.parametrize("said,seconds", [("un vídeo de 30 segundos", 30), ("2 minutos", 120), ("", 35)])
def test_the_length_is_read_from_what_was_said(said, seconds):
    assert to_order.seconds_in(said) == seconds
