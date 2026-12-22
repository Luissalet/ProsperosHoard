"""FLUX.2 klein: when it is chosen, what each reference becomes in the
graph and how the prompt names them."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from prosperos_hoard import comfy_driver, engine
from prosperos_hoard.devtools import fake_comfy as catalog


@pytest.fixture()
def klein(client, fake_comfy):
    """The app against a ComfyUI that has the klein files."""
    server, _ = fake_comfy
    server.klein = True
    yield client[0]
    server.klein = False


def _png(c, pid: str, colour) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (160, 96), colour).save(buf, "PNG")
    r = c.post(f"/api/projects/{pid}/import-upload", files={"file": ("ref.png", buf.getvalue(), "image/png")})
    r.raise_for_status()
    return r.json()["id"]


def test_klein_is_ready_with_its_three_files():
    base = catalog.real_object_info()
    full = catalog.with_klein(base)
    assert len(engine.engine_missing(base, "klein")) == 3
    assert engine.engine_missing(full, "klein") == [] and engine.engine_missing(full, "klein", "edit") == []
    assert engine.resolve_image_engine(full, "klein") == engine.resolve_image_engine(full, "klein", "edit") == "klein"
    assert engine.resolve_image_engine(base, "klein") == "qwen21"
    assert engine.resolve_image_engine(full, "auto") == "qwen21"  # auto alone does not change
    del full["TextEncodeQwenImage21"]
    assert engine.resolve_image_engine(full, "auto") == "klein"
    assert comfy_driver.template_arch("klein_edit") == comfy_driver.template_arch("klein_txt2img") == "flux2_klein"


def _chain(wf, guider_input: str) -> list[str]:
    """The pictures a side of the guidance reads, in order."""
    files, link = [], wf["7"]["inputs"][guider_input]
    while wf[link[0]]["class_type"] == "ReferenceLatent":
        node = wf[link[0]]
        scaled = wf[wf[node["inputs"]["latent"][0]]["inputs"]["pixels"][0]]
        files.append(wf[scaled["inputs"]["image"][0]]["inputs"]["image"])
        link = node["inputs"]["conditioning"]
    return files[::-1]


def test_every_reference_hangs_from_both_sides_of_the_guidance_in_order():
    workflow, spec = comfy_driver.load_template("klein_edit")
    for names in (["set.png"], ["set.png", "ana.png"], ["set.png", "ana.png", "cat.png", "hat.png"]):
        wf = comfy_driver.wire_reference_group(comfy_driver.load_template("klein_edit")[0], spec, names)
        assert _chain(wf, "positive") == names and _chain(wf, "negative") == names
        assert len([n for n in wf.values() if n["class_type"] == "LoadImage"]) == len(names)
        assert catalog.validate_values(wf, catalog.with_klein(catalog.real_object_info())) == []
    assert len(comfy_driver.wire_reference_group(workflow, spec, [f"{i}.png" for i in range(9)])) == len(wf)  # four at most


def test_a_shot_from_the_set_and_a_character(klein, fake_comfy):
    c = klein
    pid = c.post("/api/projects", json={"name": "Film"}).json()["id"]
    room, puppet = _png(c, pid, (40, 60, 70)), _png(c, pid, (200, 160, 90))
    r = c.post(f"/api/agent/studio_generate_image?project={pid}", json={
        "prompt": "The puppet from image 2 sits on the bed in the room of image 1", "engine": "klein", "aspect": "16:9",
        "reference_asset_ids": [room, puppet], "seed": 5, "count": 2, "wait_s": 30}).json()
    assert r["engine"] == "klein" and r["template"] == "klein_edit" and r["job"]["state"] == "done", r
    wf = fake_comfy[0].prompts_seen[-1]
    assert len(_chain(wf, "positive")) == 2 and wf["4"]["inputs"]["text"].startswith("The puppet from image 2")
    size = wf["5"]["inputs"]
    assert (wf["10"]["inputs"]["width"], wf["10"]["inputs"]["height"]) == (size["width"], size["height"])
    assert size["width"] > size["height"] and size["width"] % 16 == size["height"] % 16 == 0
    text = c.post(f"/api/agent/studio_generate_image?project={pid}", json={"prompt": "an attic at night", "engine": "klein", "wait_s": 20}).json()
    assert text["template"] == "klein_txt2img" and text["job"]["state"] == "done", text
    body = c.get("/api/image-engines").json()
    assert body["installed"]["klein"] and body["models"]["klein"] == ["flux-2-klein-4b.safetensors"] and body["vram_mb"]["klein"] > 0


def test_mentions_become_numbered_pictures(klein, fake_comfy):
    c = klein
    pid = c.post("/api/projects", json={"name": "Cast"}).json()["id"]
    for name, kind, colour in (("Evaristo", "character", (200, 160, 90)), ("Attic", "location", (40, 60, 70))):
        r = c.post(f"/api/projects/{pid}/characters", json={"name": name, "fields": {
            "prompt": f"{name} look", "element": kind, "canonical_asset_id": _png(c, pid, colour)}})
        assert r.status_code < 300, r.text
    r = c.post(f"/api/agent/studio_generate_image?project={pid}", json={
        "prompt": "@Evaristo sleeps in @Attic", "engine": "klein", "consistent": True, "wait_s": 30}).json()
    assert r["template"] == "klein_edit" and r["job"]["state"] == "done", r
    text = fake_comfy[0].prompts_seen[-1]["4"]["inputs"]["text"]
    assert "the character from image 1" in text.lower() and "image 2" in text and "<image" not in text
    assert len(_chain(fake_comfy[0].prompts_seen[-1], "negative")) == 2
