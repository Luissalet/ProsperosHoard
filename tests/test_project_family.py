from prosperos_hoard.hoard_link import fam_know


def test_a_family_result_can_start_a_local_project(client, monkeypatch):
    http, app, _ = client
    source = "hoard://notes/document/lighthouse"
    monkeypatch.setattr(fam_know, "recall", lambda query, **_: {
        "ok": True, "result": {"hits": [{"title": "Coastal storyboard", "uri": source}]},
    })
    found = http.get("/api/agent/studio_family_references", params={"query": "coast"}).json()
    assert found["items"] == [{"title": "Coastal storyboard", "uri": source, "app": "notes"}]
    response = http.post("/api/agent/studio_project_from_reference", json={
        "name": found["items"][0]["title"], "source_uri": source, "brief": "Make a vertical cut.",
    })
    assert response.status_code == 200
    project = app.state.store.get_project(response.json()["id"])
    assert project["name"] == "Coastal storyboard"
    assert project["brief"] == "Make a vertical cut.\n\n" + source
