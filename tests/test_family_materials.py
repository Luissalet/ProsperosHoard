"""What the studio shows and hands over, read with both modules asleep."""
import json

import pytest
from PIL import Image
from starlette.testclient import TestClient

from prosperos_hoard.family_materials import script_lines, to_srt
from prosperos_hoard.store import Store
from prosperos_hoard.studio import create_app


@pytest.fixture()
def studio(tmp_path):
    store = Store(tmp_path)
    project = store.create_project("El farero", "Un corto de invierno")
    picture = tmp_path / "assets" / "faro.png"
    picture.parent.mkdir(exist_ok=True)
    Image.new("RGB", (64, 36), "#204060").save(picture)
    asset = store.create_asset(project["id"], "image", "assets/faro.png", source="import", width=64, height=36, name="Faro")
    person = store.create_character(project["id"], "Inés", bio="Vive en el faro", prompt="abrigo azul", palette=["#204060"],
                                    canonical_asset_id=asset["id"])
    folder = tmp_path / "productions" / "invierno"
    folder.mkdir(parents=True)
    (folder / "state.json").write_text(json.dumps({
        "slug": "invierno", "name": "Invierno", "project_id": project["id"], "status": "done", "kind": "short", "spec": {},
        "updated_at": "2026-12-20T10:00:00+00:00",
        "done": {"script": {"segments": [{"text": "El faro sigue encendido.", "start_s": 0, "end_s": 2.5}]}}}), encoding="utf-8")
    app = create_app(tmp_path)
    with TestClient(app, base_url="http://127.0.0.1:8815") as client:
        yield client, {"project": project["id"], "asset": asset["id"], "character": person["id"], "production": "invierno"}, app


def test_everything_answers_while_the_modules_sleep(studio):
    client, ids, _ = studio
    rows = {r["kind"]: r for r in client.get("/api/family/things").json()["things"]}
    assert set(rows) == {"project", "asset", "character", "production"}
    assert rows["production"]["formats"] == ["text/markdown", "text/srt"] and rows["asset"]["project"]["title"] == "El farero"
    for kind, key in ids.items():
        uri = f"hoard://prospero/{kind}/{key}"
        assert client.get("/api/family/things", params={"uri": uri}).json()["things"][0]["revision"] == rows[kind]["revision"]
        assert client.get("/api/family/things/preview", params={"uri": uri}).json()["blocks"]
        assert client.get("/api/family/material", params={"uri": uri, "type": rows[kind]["formats"][0]}).json()["ok"]
    assert not any(m["enabled"] for m in client.get("/api/studio/modules").json()["modules"])


def test_a_script_leaves_with_its_times_and_a_character_with_its_portrait(studio):
    client, ids, _ = studio
    srt = client.get("/api/family/material", params={"uri": "hoard://prospero/production/invierno", "type": "text/srt"}).json()["text"]
    assert srt == "1\n00:00:00,000 --> 00:00:02,500\nEl faro sigue encendido.\n\n"
    card = client.get("/api/family/material", params={"uri": f"hoard://prospero/character/{ids['character']}"}).json()["json"]
    assert card["look"] == "abrigo azul" and card["image"].endswith("faro.png")
    assert client.get("/api/family/material", params={"uri": f"hoard://prospero/asset/{ids['asset']}", "type": "audio/wav"}).status_code == 406


def test_a_tool_or_a_page_wakes_its_module_and_a_forgotten_tab_does_not(studio):
    client, _, app = studio
    assert client.get("/editing/api/projects").status_code == 409
    token = (app.studio.root / "mcp-token").read_text().strip()
    made = client.post("/api/agent/call", headers={"authorization": "Bearer " + token},
                       json={"name": "project_create", "arguments": {"name": "Montaje"}, "reason": "Open an edit"})
    assert made.status_code == 200 and made.json()["id"].startswith("prj_")
    assert app.studio.modules["editing"].phase == "on" and app.studio.modules["generation"].phase == "off"
    client.put("/api/studio/modules/editing", json={"enabled": False})
    assert client.get("/editing/api/projects").status_code == 409


def test_a_character_card_of_another_app_is_read(studio):
    from prosperos_hoard.family_tools import from_card

    read = from_card({"title": "Inés Roca", "profile": {"Appearance": "abrigo azul", "role": "farera"}, "bio": "Vive en el faro", "image": "/no/such.png"})
    assert read == {"name": "Inés Roca", "look": "abrigo azul", "description": "Vive en el faro", "role": "farera", "images": []}


def test_lines_come_from_whatever_the_production_has():
    assert script_lines({"spec": {"director": {"shots": [{"id": "p1", "text": "Uno", "visual": "mar"}]}}})[0]["id"] == "p1"
    assert script_lines({"spec": {"shots": [{"key": "3", "prompt": "olas"}]}}) == [{"id": "3", "text": "olas", "visual": ""}]
    assert to_srt([(0, 1000, "a")]).startswith("1\n00:00:00,000 --> 00:00:01,000\na")


def test_a_member_says_which_character_it_was_made_of(studio, tmp_path):
    client, ids, _ = studio
    uri = "hoard://writer/character/7"
    Store(tmp_path).set_character_kit(ids["character"], {"origin": {"uri": uri, "at": None, "looks": {}}})
    [row] = client.get("/api/family/things", params={"uri": f"hoard://prospero/character/{ids['character']}"}).json()["things"]
    assert row["made_from"] == uri
