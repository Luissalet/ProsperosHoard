def test_project_brief_collects_the_saved_plan(client):
    http, app, _ = client
    store = app.state.store
    project = store.create_project("Paper Lighthouse", "Three shots on the coast.")
    project_id = project["id"]
    store.create_character(project_id, "Keeper", bio="Carries the lantern")
    store.create_board(project_id, "Light studies", "storyboard")
    timeline = store.create_timeline(project_id, "Vertical cut")

    response = http.get("/api/agent/studio_project_brief", params={"project": project_id, "lang": "es"})
    assert response.status_code == 200
    brief = response.json()
    assert brief["cuts"] == [{"id": timeline["id"], "name": "Vertical cut", "aspect": "9:16", "fps": 30}]
    assert brief["counts"] == {"cast": 1, "boards": 1, "cuts": 1}
    for phrase in ("## Encargo", "Carries the lantern", "Light studies", "Vertical cut"):
        assert phrase in brief["markdown"]
