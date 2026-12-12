"""Regression tests for the explicit local portrait route."""
from types import SimpleNamespace
import json

import pytest

from prosperos_hoard import engine, gpu_lease, portrait, spaces, video_engines


def inputs(tmp_path, **values):
    store = SimpleNamespace(data_dir=tmp_path, get_asset=lambda a: {
        "kind": "image" if a == "pic" else "audio", "project_id": "q" if a == "other" else "p"})
    body = dict(reference_asset_id="pic", audio_asset_id="voice", audio_start_s=0.65,
                audio_seconds=2.4, count=1, seed=0)
    return store, SimpleNamespace(**{**body, **values})


@pytest.mark.parametrize("change", [
    {"reference_asset_id": None}, {"audio_asset_id": "pic"}, {"audio_asset_id": "other"},
    {"audio_start_s": -1}, {"audio_seconds": float("nan")}, {"audio_seconds": 91},
    {"count": 2}, {"seed": 2**32},
])
def test_bad_input_before_gpu(tmp_path, change):
    store, body = inputs(tmp_path, **change)
    with pytest.raises(engine.EngineError) as err:
        portrait.params(store, "p", body)
    assert err.value.code in {"portrait_input", "portrait_range", "portrait_seed"}


def test_installation_and_catalog_without_render_server(tmp_path, monkeypatch):
    store, body = inputs(tmp_path)
    store.vram_estimates_mb = lambda: {}
    monkeypatch.setattr(engine, "_object_info", lambda *a, **k: 1 / 0)
    config = tmp_path / "portrait.json"
    config.write_text("invalid")
    with pytest.raises(engine.EngineError, match="portrait.json"):
        portrait.params(store, "p", body)
    config.write_text(json.dumps({"runtime": str(tmp_path), "models": str(tmp_path), "python": str(tmp_path / "python")}))
    for part in ["python", "upstream/flash_head/inference.py", "upstream/flash_head/configs/infer_params.yaml",
                 "wav2vec2-base-960h/model.safetensors", "wav2vec2-base-960h/config.json",
                 *["SoulX-FlashHead-1_3B/" + folder + "/" + name
                   for folder in ("Model_Lite", "VAE_LTX")
                   for name in ("config.json", "diffusion_pytorch_model.safetensors")]]:
        target = tmp_path / part
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"test")
    catalog = video_engines.catalog(store)
    assert not catalog["live"] and catalog["auto_resolves_to"] is None
    assert next(e for e in catalog["engines"] if e["id"] == "flashhead")["available"]
    params = portrait.params(store, "p", body)
    assert (params["seed"], params["audio_start_s"], params["audio_seconds"]) == (0, 0.65, 2.4)
    job = {"type": "generate_image", "params": params}
    assert gpu_lease.estimate_mb(job, {portrait.TEMPLATE: 8192}) == 8192
    target.write_bytes(b"")
    assert not portrait.installation(tmp_path)


def test_manual_engine_leaves_automatic_alone():
    body = {"template": "auto_sing", "audio_seconds": 14.4}
    op = {"op": "generate", "body": body}
    assert spaces._op_template(op)[0] == "wan21_infinitetalk"
    body["template_params"] = {"sing_engine": "flashhead"}
    template, count = spaces._op_template(op)
    assert template == portrait.TEMPLATE and count == pytest.approx(3)


def test_lease_loss_stops_worker(tmp_path, monkeypatch):
    calls = []
    proc = SimpleNamespace(poll=lambda: None, wait=lambda timeout: calls.append("wait"))
    monkeypatch.setattr(portrait.procutil, "popen", lambda *a, **k: proc)
    monkeypatch.setattr(portrait, "kill_tree", lambda p: calls.append("kill"))
    with pytest.raises(engine.EngineError, match="reservation"):
        portrait._worker([], tmp_path, SimpleNamespace(gpu=None, state="lost"),
                         SimpleNamespace(check_cancel=lambda: None))
    assert calls == ["kill", "wait"]
