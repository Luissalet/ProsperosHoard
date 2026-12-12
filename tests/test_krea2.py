"""An explicit text profile with no fallback to another set of weights."""
import pytest

from prosperos_hoard import comfy_driver, engine, gpu_lease


def _schema():
    graph, _ = comfy_driver.load_template(engine.KREA_TEMPLATE)
    return {node["class_type"]: {"input": {"required": {
        key: ["COMBO", {"options": [value]}] for key, value in node["inputs"].items()
    }}} for node in graph.values()}


def test_turbo_graph_and_reservation():
    graph, spec = comfy_driver.load_template(engine.KREA_TEMPLATE)
    params = {"positive_prompt": "text", "seed": 17, "width": 1344, "height": 768}
    engine.validate_krea(params, spec)
    values = engine._generation_values(params, spec["defaults"])
    wf = comfy_driver.apply_params(graph, spec, values)
    assert wf["4"]["inputs"]["text"] == "text"
    assert wf["6"]["inputs"] == {"width": 1344, "height": 768, "batch_size": 1}
    sampler = wf["7"]["inputs"]
    assert (sampler["steps"], sampler["cfg"], sampler["seed"], sampler["denoise"]) == (8, 1, 17, 1)
    assert sampler["negative"] == ["5", 0] and wf["5"]["class_type"] == "ConditioningZeroOut"
    job = {"type": "generate_image", "params": {"template": engine.KREA_TEMPLATE}}
    assert gpu_lease.vram_class(job, resolve_template_class=lambda n: comfy_driver.load_template(n)[1]["vram_class"]) == "krea2"


@pytest.mark.parametrize("cls,field", [
    ("UNETLoader", "unet_name"), ("CLIPLoader", "clip_name"), ("CLIPLoader", "type"),
    ("VAELoader", "vae_name"), ("KSampler", "scheduler"), ("KSampler", "sampler_name"),
])
def test_specific_weights_and_encoder_support(cls, field):
    info = _schema()
    assert not engine.krea_missing(info)
    info[cls]["input"]["required"][field] = [["unrelated"]]
    missing = engine.krea_missing(info)
    assert len(missing) == 1 and missing[0].startswith(f"{cls}.{field}=")
    del info[cls]
    assert engine.krea_missing(info) == [cls]


def test_explicit_and_unavailable(client, monkeypatch):
    c, _, _ = client
    pid = c.post("/api/projects", json={"name": "Paper"}).json()["id"]
    route = f"/api/agent/studio_generate_image?project={pid}"
    body = {"template": engine.KREA_TEMPLATE, "prompt": "paper"}
    status = c.get("/api/image-engines").json()
    assert not status["krea2"]["ready"]
    assert status["auto_resolves_to"] == "qwen21"
    response = c.post(route, json=body)
    assert response.is_error and "krea_missing" in response.text
    alias = c.post(route, json={"prompt": "paper", "engine": "krea2"})
    assert alias.is_error and "krea_missing" in alias.text
    conflict = c.post(route, json={"prompt": "paper", "engine": "krea2", "template": "qwen21_txt2img"})
    assert conflict.is_error and "conflicting_engine" in conflict.text
    info = _schema()
    monkeypatch.setattr(engine, "_object_info", lambda *a, **k: info)
    status = c.get("/api/image-engines").json()
    assert status["krea2"]["ready"] and status["auto_resolves_to"] != "krea2"
    assert status["vram_mb"]["krea2"] == 15000
    for extra, code in [
        ({"reference_asset_ids": ["unknown"]}, "krea_text_only"),
        ({"consistent": True}, "krea_text_only"), ({"negative": "rain"}, "krea_text_only"),
        ({"template_params": {"steps": 4}}, "krea_text_only"), ({"steps": 25}, "fixed_sampling"),
        ({"cfg": 2}, "fixed_sampling"), ({"sampler": "heun"}, "fixed_sampling"),
        ({"scheduler": "karras"}, "fixed_sampling"), ({"width": 777}, "bad_parameter"),
    ]:
        response = c.post(route, json={**body, **extra})
        assert response.is_error and code in response.text, response.text


def test_named_comfy_profiles_do_not_break_image_engine_status(tmp_path, monkeypatch):
    from prosperos_hoard import backend

    service = backend.Backend(tmp_path)
    items = [{"kind": "comfyui", "id": name, "state": state} for name, state in (
        ("comfyui@8188", "down"), ("comfyui@8190", "running"), ("comfyui:qwen-depth", "running"))]
    monkeypatch.setattr(backend, "list_gpus", lambda: [])
    monkeypatch.setattr(service, "main_comfy_port", lambda: 8188)
    monkeypatch.setattr(service, "comfy_ports", lambda: [8188, 8190])
    monkeypatch.setattr(service.launcher, "statuses", lambda ports: items)
    status = service.services()
    assert status["main_comfy"] == "comfyui@8188"
    assert [i["role"] for i in status["items"]] == ["main", "render_pool", "other"]
    assert status["items"][0]["state"] == "down"
