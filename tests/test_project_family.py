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


def test_publishing_shares_only_the_project_title_address_and_counts(client, monkeypatch):
    http, app, _ = client
    project = app.state.store.create_project("Paper Lighthouse", "Private working notes")
    sent = []
    def remember(item, *, idempotency_key, timeout_s):
        sent.append((item, idempotency_key))
        return {"ok": True}

    monkeypatch.setattr(fam_know, "remember", remember)
    for _ in range(2):
        result = http.post("/api/agent/studio_project_publish", json={"project": project["id"]}).json()
        assert result["ok"] and result["uri"].endswith(project["id"])
    assert sent[0] == sent[1]
    item = sent[0][0]
    assert item["title"] == item["text"] == "Paper Lighthouse"
    assert item["kind"] == "project" and item["scope"] == {"sphere": "personal"}
    assert item["meta"] == {"counts": project["counts"]}
    assert "Private working notes" not in repr(item)
