"""Test the application routes with invented objects and a fake central index."""

import threading
from urllib.parse import quote

from fastapi.testclient import TestClient

from prosperos_hoard import mopple_shadow, productions
from prosperos_hoard.family_items import generation_item
from prosperos_hoard.hoard_link import fam_know, fam_open, fam_related
from prosperos_hoard.studio import create_app

HOST = "http://localhost:18015"


def test_family_navigation_is_available_with_engines_off(data_dir, monkeypatch):
    calls = []

    def memory(**kwargs):
        calls.append(kwargs)
        return {"ok": True, "items": []}

    monkeypatch.setattr(fam_related, "related", memory)
    monkeypatch.setattr(fam_open, "open_target", lambda uri, locator, **_: {"ok": True, "exact": True})
    monkeypatch.setattr(fam_open, "open_in_app",
                        lambda uri, locator, **_: {"ok": True, "opened": True, "status": 200})
    with TestClient(create_app(data_dir, port=18015), base_url=HOST) as client:
        for path, content in [("/api/family/related.js", "hoard-related"),
                              ("/api/family/uri-links.js", "hoard-links"),
                              ("/studio-assets/family.js", "data-hoard-arrived")]:
            response = client.get(path)
            assert response.status_code == 200 and content in response.text

        project = client.post("/api/studio/projects", json={"title": "Cobalt Lighthouse"}).json()
        uri = "hoard://prospero/studio-project/" + project["id"]
        result = client.get("/api/family/related", params={
            "uri": uri, "title": "Ignored title", "text": "Ignored script", "scope": "work", "limit": 99,
        })
        assert result.json() == {"ok": True, "items": []}
        assert calls == [{"uri": uri, "title": "Cobalt Lighthouse", "scope": {"sphere": "personal"},
                          "exclude_app": ("prospero", "lumiere"), "limit": 6, "timeout_s": 4.0}]
        assert client.get("/api/family/open", params={"uri": uri}).json()["exact"]
        assert client.post("/api/family/open", json={"uri": uri}).json()["opened"]
        for bad in ["hoard://prospero/project/missing", "hoard://other/project/a", "hoard://prospero/project/%2Fdot"]:
            assert client.get("/api/family/related", params={"uri": bad}).json()["reason"] == "declined"
        assert len(calls) == 1
        assert all(not row["enabled"] for row in client.get("/api/studio/modules").json()["modules"])
        assert client.get("/api/studio/projects/absent").status_code == 404


def test_generation_targets_use_saved_names_and_skip_drafts(store, project):
    character = store.create_character(project["id"], "Harbour Keeper")
    target = generation_item(store, "character", character["id"])
    assert target.route.endswith(f'/p/{project["id"]}/cast/{character["id"]}')
    assert target.title == "Harbour Keeper"

    state = productions.new_state("night-shift", "Harbour Lights", {}, {}, project_id=project["id"])
    productions.save_state(store.data_dir, state)
    assert generation_item(store, "production", state["slug"]).related is False
    state["status"] = "done"
    productions.save_state(store.data_dir, state)
    assert generation_item(store, "production", state["slug"]).related is True
    store.trash_project(project["id"])
    assert generation_item(store, "project", project["id"]) is None
    assert generation_item(store, "character", character["id"]) is None


def test_shadow_uses_only_visible_project_addresses_and_never_queues(monkeypatch, caplog):
    monkeypatch.delenv("PROSPERO_KNOWLEDGE_BACKEND", raising=False)
    monkeypatch.setattr(mopple_shadow, "_slot", threading.BoundedSemaphore(1))
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def recall(uris, **kwargs):
        calls.append((uris, kwargs))
        entered.set()
        assert release.wait(5)
        return {"ok": True, "result": {"items": [{"uri": uris[0]}]}}

    rows = [{"id": "p test", "name": "Invented", "brief": "Never sent"},
            {"id": "private", "private": True}, {"id": "archived", "archived": True}]
    monkeypatch.setattr(fam_know, "get", recall)
    mopple_shadow.compare_projects(rows)
    assert not calls
    monkeypatch.setenv("PROSPERO_KNOWLEDGE_BACKEND", "shadow")
    with caplog.at_level("INFO", logger=mopple_shadow.__name__):
        try:
            mopple_shadow.compare_projects(rows)
            assert entered.wait(5)
            mopple_shadow.compare_projects(rows)
            assert calls == [(("hoard://prospero/project/" + quote("p test", safe=""),),
                              {"scope": {"sphere": "personal"}, "timeout_s": 2.5})]
        finally:
            release.set()
        assert mopple_shadow._slot.acquire(timeout=5)
        mopple_shadow._slot.release()
    assert "coverage: 1/1" in caplog.text
    assert "Never sent" not in caplog.text
