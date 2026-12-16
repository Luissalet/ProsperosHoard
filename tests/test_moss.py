"""MOSS-Image and the Qwen-Image 2.1 Turbo checkpoint: engine choice, the
style that brings its engine, the prompts each model receives, references,
the rewrite for a whole scene and the prompt read from a picture."""

from __future__ import annotations

import io

import pytest
from PIL import Image

from prosperos_hoard import charkit, comfy_driver, engine, image_prompts, spaces
from prosperos_hoard.devtools import fake_comfy as catalog


@pytest.fixture()
def stills(client, fake_comfy):
    """The app against a ComfyUI that has the new model files."""
    server, _ = fake_comfy
    server.still_models = True
    yield client
    server.still_models = False


def _png(c, pid: str, size=(96, 160)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", size, (40, 90, 200)).save(buf, "PNG")
    r = c.post(f"/api/projects/{pid}/import-upload", files={"file": ("look.png", buf.getvalue(), "image/png")})
    r.raise_for_status()
    return r.json()["id"]


def _project(c, name: str) -> str:
    return c.post("/api/projects", json={"name": name}).json()["id"]


# ------------------------------------------------------------ engine choice

def test_new_engines_need_every_file_and_fall_back_to_their_family():
    base = catalog.real_object_info()
    full = catalog.with_still_models(base)
    for name in ("moss", "moss_turbo", "qwen21_turbo"):
        assert engine.engine_missing(base, name) and engine.resolve_image_engine(base, name) == "qwen21"
        assert engine.engine_missing(full, name) == [] and engine.resolve_image_engine(full, name) == name
        assert engine.resolve_image_engine(full, name, "edit") == "qwen21_turbo"
    assert engine.resolve_image_engine(full, "auto") == "qwen21"  # auto alone does not change
    no_lora = catalog.with_still_models(base)
    catalog._replace_choices(no_lora["LoraLoaderModelOnly"], "lora_name", ["another.safetensors"])
    assert engine.engine_missing(no_lora, "moss_turbo") == ["LoraLoaderModelOnly.lora_name=moss_image_sft_8steps_dmd_lora.safetensors"]
    assert engine.resolve_image_engine(no_lora, "moss_turbo") == "moss"


def test_the_shared_edit_template_belongs_to_qwen():
    assert engine.TEMPLATE_TO_ENGINE["qwen21_turbo_edit"] == "qwen21_turbo"
    assert {comfy_driver.template_arch(t) for t in ("moss_txt2img", "moss_turbo_txt2img")} == {"moss_image"}
    assert set(charkit.ENGINE_ARCH) == set(engine.ENGINE_TEMPLATES)


def test_status_lists_the_engines_and_what_they_lack(client, fake_comfy):
    c, _, _ = client
    body = c.get("/api/image-engines").json()
    assert body["installed"]["moss"] is False and any("moss_image_sft" in m for m in body["missing"]["moss"])
    fake_comfy[0].still_models = True
    body = c.get("/api/image-engines").json()
    assert body["installed"]["moss"] and body["installed"]["moss_turbo"] and body["installed"]["qwen21_turbo"]
    assert body["models"]["moss"] == ["moss_image_sft_int8_convrot.safetensors"]
    assert all("turbo" not in m for m in body["models"]["qwen21"])
    assert body["vram_mb"]["moss_turbo"] == body["vram_mb"]["moss"] > 0


# ---------------------------------------------------- a style and its engine

def test_an_anime_style_renders_on_its_engine_only_on_auto(stills, fake_comfy):
    c, _, _ = stills
    pid = _project(c, "Anime")
    route = f"/api/agent/studio_generate_image?project={pid}"
    body = {"prompt": "A courier in an ochre parka stands before five sleeping giants", "style": "Siluetas colosales", "seed": 3, "wait_s": 20}
    r = c.post(route, json=body).json()
    assert r["engine"] == "moss_turbo" and r["template"] == "moss_turbo_txt2img" and r["job"]["state"] == "done", r
    wf = fake_comfy[0].prompts_seen[-1]
    assert "five sleeping giants. Everything the scene calls giant" in wf["4"]["inputs"]["text"]
    assert wf["6"]["inputs"]["height"] > wf["6"]["inputs"]["width"]  # the style's own vertical size
    assert wf["7"]["inputs"]["steps"] == 8 and wf["7"]["inputs"]["cfg"] == 1
    assert c.post(route, json={**body, "engine": "qwen21"}).json()["template"] == "qwen21_txt2img"
    assert c.post(route, json={**body, "style": "Studio portrait"}).json()["template"] == "qwen21_txt2img"
    ref = _png(c, pid)
    assert c.post(route, json={**body, "reference_asset_id": ref}).json()["template"] == "qwen21_edit"


def test_the_style_falls_back_when_the_model_is_not_there(client):
    c, _, _ = client
    pid = _project(c, "No MOSS")
    r = c.post(f"/api/agent/studio_generate_image?project={pid}", json={"prompt": "a fox", "style": "Anime épico", "wait_s": 20}).json()
    assert r["engine"] == "qwen21" and r["job"]["state"] == "done", r


# -------------------------------------------------------- what ComfyUI gets

def test_stock_negative_stays_next_to_the_callers(stills, fake_comfy):
    c, _, _ = stills
    pid = _project(c, "Negative")
    route = f"/api/agent/studio_generate_image?project={pid}"
    c.post(route, json={"prompt": "a lake", "engine": "moss", "wait_s": 20}).raise_for_status()
    stock = comfy_driver.load_template("moss_txt2img")[1]["defaults"]["negative_prompt"]
    assert fake_comfy[0].prompts_seen[-1]["5"]["inputs"]["text"] == stock
    c.post(route, json={"prompt": "a lake", "engine": "moss", "negative": "boats, watermark", "wait_s": 20}).raise_for_status()
    assert fake_comfy[0].prompts_seen[-1]["5"]["inputs"]["text"] == f"{stock}, boats"


def test_moss_with_references_goes_to_the_qwen_edit(stills):
    c, _, _ = stills
    pid = _project(c, "Edit")
    ref = _png(c, pid)
    for name in ("moss", "moss_turbo"):
        r = c.post(f"/api/agent/studio_generate_image?project={pid}", json={
            "prompt": "make it night", "engine": name, "reference_asset_id": ref, "strength": 0.5, "wait_s": 20}).json()
        assert r["template"] == "qwen21_turbo_edit" and r["engine"] == "qwen21_turbo" and r["job"]["state"] == "done", r
    assert engine.resolve_image_engine(catalog.real_object_info(), "moss", "edit") == "qwen21"


def test_qwen_turbo_keeps_qwens_references_and_its_own_sigmas(stills, fake_comfy):
    c, _, _ = stills
    pid = _project(c, "Turbo")
    refs = [_png(c, pid), _png(c, pid)]
    r = c.post(f"/api/agent/studio_generate_image?project={pid}", json={
        "prompt": "<image1> in the place from <image2>", "engine": "qwen21_turbo", "reference_asset_ids": refs,
        "reference_asset_id": refs[0], "width": 1344, "height": 768, "seed": 9, "wait_s": 20}).json()
    assert r["template"] == "qwen21_turbo_edit" and r["job"]["state"] == "done", r
    wf = fake_comfy[0].prompts_seen[-1]
    assert {"images.image_1", "images.image_2"} <= set(wf["4"]["inputs"]) and "images.image_3" not in wf["4"]["inputs"]
    assert wf["14"]["inputs"]["switch"] is True and wf["5"]["inputs"]["width"] == 1344
    assert wf["8"]["inputs"]["noise_seed"] == 9 and len(wf["10"]["inputs"]["sigmas"].split(",")) == 9


# ------------------------------------------------------------------ prompts

def test_rewrite_asks_moss_for_the_whole_scene_and_keeps_the_style():
    plain = image_prompts.rewrite_messages("a fox", "image")[1]["content"]
    scene = image_prompts.rewrite_messages("a fox", "image", family="moss", look="cel shading")[1]["content"]
    assert image_prompts.SCENE_GUIDE not in plain and image_prompts.SCENE_GUIDE in scene and "cel shading" in scene
    assert image_prompts.SCENE_GUIDE not in image_prompts.rewrite_messages("a fox", "video", family="moss")[1]["content"]
    # a request without mentions never hears of them: the model would write "@Name" into the picture
    assert "@" not in plain and "imageN" not in plain
    tall = image_prompts.rewrite_messages("a fox", "image", aspect="9:16")[1]["content"]
    assert "vertical, 9:16" in tall and "vertical" not in plain
    marked = image_prompts.rewrite_messages("@Iris Volt beside <image2>", "image")[1]["content"]
    assert "@Iris, <image2>" in marked
    assert image_prompts.clean('<think>hm</think>\n**Prompt:** "A fox\non snow."') == "A fox on snow."


def test_prompt_from_a_picture(client):
    c, app, _ = client
    pid = _project(c, "Look")
    ref = _png(c, pid)
    asked = []

    def see(images, prompt):
        asked.append((Image.open(io.BytesIO(images[0])).size, prompt))
        return 'Prompt: "A small robot before five giants."'

    app.state.qa_vision = (see, "test vision")
    r = c.post("/api/prompt/from-image", json={"asset_id": ref, "subject": "a small robot"})
    assert r.json() == {"text": "A small robot before five giants.", "asset_id": ref, "vision": "test vision"}
    size, prompt = asked[0]
    assert size == (96, 160) and "a small robot" in prompt and "Never name or describe a known character" in prompt
    c.post("/api/agent/studio_prompt_from_image", json={"asset_id": ref}).raise_for_status()
    assert "of your own invention" in asked[1][1]
    app.state.qa_vision = (None, "no vision model")
    r = c.post("/api/prompt/from-image", json={"asset_id": ref})
    assert r.is_error and "vision_unavailable" in r.text


# ------------------------------------------------------------------- spaces

def test_a_space_picture_estimates_and_builds_with_its_engine():
    op = {"op": "generate", "body": {"engine": "moss_turbo", "count": 2}}
    assert spaces._op_template(op) == ("moss_turbo_txt2img", 2)
    op["body"]["reference_asset_ids"] = ["a"]
    assert spaces._op_template(op)[0] == "qwen21_turbo_edit"
    assert spaces._op_template({"op": "generate", "body": {}})[0] == "qwen21_txt2img"
    for ops in engine.ENGINE_TEMPLATES.values():
        for template in ops.values():
            if template.startswith(("moss", "qwen21_turbo")):
                assert template in spaces.DEFAULT_SECONDS and template in spaces.TEMPLATE_VRAM
