import io
import json
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from prosperos_hoard import app_bundles

WORKFLOWS = Path(__file__).resolve().parent.parent / "prosperos_hoard" / "workflows"


def _workflow() -> dict:
    wf = json.loads((WORKFLOWS / "sdxl_img2img.json").read_text(encoding="utf-8"))
    wf["10"] = {"class_type": "LoadImage", "inputs": {"image": "style.png"}}  # a second picture the app asks for
    return wf


APP = {
    "id": "restyle", "name": "Restyle", "section": "Image", "description": "Repaint a photo after a style picture.",
    "inputs": [
        {"id": "prompt", "label": "Prompt", "type": "textarea", "bind": "6.text"},
        {"id": "photo", "label": "Photo", "type": "image", "bind": {"node": "1", "field": "image"}},
        {"id": "strength", "label": "Strength", "type": "number", "bind": ["3", "denoise"], "min": 0.1, "max": 1,
         "step": 0.05, "default": 0.6},
        {"id": "sampler", "label": "Sampler", "type": "select", "bind": "3:sampler_name", "options": ["euler", "dpmpp_2m"]},
        {"id": "style", "label": "Style picture", "type": "image", "bind": "10.image"},
        {"id": "Look Name", "label": "Look", "type": "text", "bind": "7.text"},
    ],
}


def _project(c, name="Apps"):
    return c.post("/api/agent/studio_create_project", json={"name": name}).json()["id"]


def _image(c, folder: Path, project: str, name: str, colour: str) -> str:
    p = folder / name
    Image.new("RGB", (64, 64), colour).save(p)
    r = c.post(f"/api/agent/studio_import?project={project}", json={"path": str(p)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_apply_app_names_parameters_after_the_app():
    wf = _workflow()
    from prosperos_hoard import comfy_driver
    spec = app_bundles.apply_app(wf, comfy_driver.propose_param_map(wf), APP)
    keys = [f["key"] for f in spec["app"]["inputs"]]
    assert keys == ["positive_prompt", "reference_asset_id", "denoise", "sampler", "image_2", "negative_prompt"]
    assert spec["reference_node"] == "1.image" and spec["extra_image_nodes"] == ["10.image"]
    strength = spec["app"]["inputs"][2]
    assert (strength["min"], strength["max"], strength["default"]) == (0.1, 1, 0.6)
    assert spec["app"]["inputs"][3]["options"] == ["euler", "dpmpp_2m"]
    assert "10.image" not in spec["map"].values() and spec["app"]["section"] == "Image"


@pytest.mark.parametrize("bind, message", [("42.text", "not in the workflow"), ("6.nope", "has no input"),
                                           ({"x": 1}, "cannot read the bind")])
def test_bad_binds_say_what_is_wrong(bind, message):
    app = {"inputs": [{"id": "p", "type": "text", "bind": bind}]}
    with pytest.raises(app_bundles.AppError, match=message):
        app_bundles.apply_app(_workflow(), {"map": {}}, app)


def test_import_app_and_generate_with_its_form(client):
    c, _, allowed = client
    r = c.post("/api/workflows/import-app", json={"app": APP, "workflow": _workflow()})
    assert r.status_code == 200, r.text
    item = r.json()["imported"][0]
    assert item["name"] == "Restyle" and item["inputs"][:2] == ["positive_prompt", "reference_asset_id"]
    assert item["ready"] is True and item["missing_nodes"] == 0
    spec = next(w for w in c.get("/api/workflows").json()["custom"] if w["template"] == item["template"])
    assert spec["app"]["inputs"][4]["label"] == "Style picture"
    project = _project(c)
    photo = _image(c, allowed, project, "prueba_photo.png", "red")
    style = _image(c, allowed, project, "prueba_style.png", "blue")
    r = c.post(f"/api/agent/studio_generate_image?project={project}",
               json={"prompt": "a watercolour street", "template": item["template"], "wait_s": 20, "seed": 3,
                     "reference_asset_id": photo, "reference_asset_ids": [photo, style],
                     "template_params": {"denoise": 0.4, "sampler": "euler"}})
    job = r.json()["job"]
    assert job["state"] == "done", r.json()
    recipe = c.get(f"/api/assets/{job['assets'][0]['id']}").json()["recipe"]
    assert recipe["template"] == item["template"] and recipe["input_asset_ids"] == [photo, style], recipe
    assert recipe["params"]["denoise"] == 0.4 and recipe["params"]["sampler"] == "euler"
    r = c.post(f"/api/agent/studio_generate_image?project={project}",
               json={"prompt": "x", "template": item["template"], "reference_asset_id": photo,
                     "template_params": {"colour": "red"}})
    assert r.status_code == 400 and "denoise" in r.json()["message"]


def test_a_wrong_app_leaves_no_workflow_behind(client, data_dir):
    c, _, _ = client
    before = sorted((data_dir / "workflows").glob("*.json")) if (data_dir / "workflows").is_dir() else []
    bad = {"inputs": [{"id": "p", "type": "text", "bind": "99.text"}]}
    r = c.post("/api/workflows/import-app", json={"app": bad, "workflow": _workflow()})
    assert r.status_code == 200 and r.json()["imported"] == []
    assert "not in the workflow" in r.json()["failed"][0]["error"]
    after = sorted((data_dir / "workflows").glob("*.json")) if (data_dir / "workflows").is_dir() else []
    assert after == before


def _zip(apps: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for folder, (app, wf) in apps.items():
            zf.writestr(f"collection-main/apps/{folder}/app.json", json.dumps(app))
            if wf is not None:
                zf.writestr(f"collection-main/apps/{folder}/workflow.api.json", json.dumps(wf))
    return buf.getvalue()


def test_a_zip_of_apps_imports_each_one_and_reports_the_rest(client):
    c, _, allowed = client
    wan = {"1": {"class_type": "UNETLoader", "inputs": {"unet_name": "missing_video_model.safetensors", "weight_dtype": "default"}},
           "2": {"class_type": "CLIPTextEncode", "inputs": {"text": "", "clip": ["3", 0]}},
           "3": {"class_type": "MadeUpLoader", "inputs": {}},
           "9": {"class_type": "SaveImage", "inputs": {"images": ["2", 0], "filename_prefix": "x"}}}
    data = _zip({"restyle": (APP, _workflow()),
                 "needs-models": ({"name": "Needs models", "inputs": [{"id": "prompt", "type": "text", "bind": "2.text"}]}, wan),
                 "no-workflow": ({"inputs": []}, None)})
    r = c.post("/api/workflows/import-app-file", files={"file": ("apps.zip", data, "application/zip")})
    assert r.status_code == 200, r.text
    out = r.json()
    names = {i["name"]: i for i in out["imported"]}
    assert set(names) == {"Restyle", "Needs models"} and out["ready"] == 1
    assert names["Needs models"]["ready"] is False and names["Needs models"]["missing_nodes"] == 1
    assert "MadeUpLoader" in names["Needs models"]["copy_text"]
    assert out["failed"][0]["folder"].endswith("no-workflow")
    # the same collection from an import folder, by path, through the agent route
    (allowed / "apps.zip").write_bytes(data)
    r = c.post("/api/agent/studio_import_app", json={"path": str(allowed / "apps.zip")})
    assert r.status_code == 200 and len(r.json()["imported"]) == 2
    folder = allowed / "restyle"
    folder.mkdir()
    (folder / "app.json").write_text(json.dumps(APP), encoding="utf-8")
    (folder / "workflow_api.json").write_text(json.dumps(_workflow()), encoding="utf-8")
    r = c.post("/api/agent/studio_import_app", json={"path": str(folder / "app.json"), "name": "Mine"})
    assert r.json()["imported"][0]["name"] == "Mine"
    r = c.post("/api/agent/studio_import_app", json={"path": "C:/Windows/win.ini"})
    assert r.status_code == 400
