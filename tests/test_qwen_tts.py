"""Exercise the stock-voice contract without installing a model or using a GPU."""
import json
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

from prosperos_hoard import qwen_tts_engine as qwen
from prosperos_hoard import voice_engines as engines
from prosperos_hoard.voice_lab import VoiceSpecError


def configured(data_dir, monkeypatch):
    python = data_dir / "env/Scripts/python.exe"
    python.parent.mkdir(parents=True)
    python.touch()
    for module in ("qwen_tts", "torch", "transformers"):
        package = data_dir / "env/Lib/site-packages" / module
        package.mkdir(parents=True)
        (package / "__init__.py").touch()
    weights = data_dir / "weights"
    (weights / "speech_tokenizer").mkdir(parents=True)
    for name in qwen.METADATA:
        (weights / name).write_text("{}")
    (weights / "config.json").write_text(json.dumps({
        "tts_model_type": "custom_voice", "tts_model_size": "1b7", "tokenizer_type": "qwen3_tts_tokenizer_12hz"}))
    for name in qwen.WEIGHTS:
        monkeypatch.setitem(qwen.WEIGHTS, name, 5)
        (weights / name).write_bytes(b"model")
    (data_dir / "qwen_tts.json").write_text(json.dumps({"python": str(python), "models": str(weights)}))
    return qwen.QwenTTSEngine(data_dir / "voices"), weights


def test_incomplete_weights_and_wrong_family_are_unavailable(tmp_path, monkeypatch):
    engine, weights = configured(tmp_path, monkeypatch)
    assert engine.is_installed()
    for name in qwen.WEIGHTS:
        (weights / name).write_bytes(b"part")
        assert not engine.is_installed()
        (weights / name).unlink()
        assert not engine.status()["installed"]
        (weights / name).write_bytes(b"model")
    (weights / "config.json").write_text('{"tts_model_type":"base"}')
    assert not engine.is_installed()
    (tmp_path / "qwen_tts.json").write_text("null")
    assert not engine.is_installed()


def test_explicit_only(tmp_path, monkeypatch):
    engine, _ = configured(tmp_path, monkeypatch)
    assert engines.best_installed_tts([engine]) is None
    assert engines.best_installed_tts([engine], prefer="absent") is None
    assert engines.best_installed_tts([engine], prefer=engine.id) is engine
    assert engines.best_installed_tts([engine], prefer=engine.id, needs_cloning=True) is None


@pytest.mark.parametrize("spec", [{"voice_ref": "x.wav"}, {"style": "x" * 241}, {"speed": 0.8},
                                  {"sample_path": Path("speaker.wav")}])
def test_bad_request_rejected_without_lease(spec):
    with pytest.raises(VoiceSpecError):
        qwen.QwenTTSEngine().synthesize("Hi", **spec)


def test_api_stock_voice_contract(client, data_dir, monkeypatch):
    c, _, _ = client
    headers = {"Authorization": "Bearer " + (data_dir / "mcp-token").read_text().strip()}
    info = c.get("/api/agent/voice_engines", headers=headers).json()
    q = next(e for e in info["tts"] if e["id"] == "qwen_tts")
    assert not q["installed"] and not q["cloning"] and q["manual_setup"]
    assert q["style"]["field"] == "style" and q["default_voice"] in q["voices"]
    assert "es" in q["languages"] and len(q["voices"]) == 9
    body = {"voice": {"engine_id": "qwen_tts"}, "text": "Hola"}
    assert c.post("/api/voice/speak", json=body).json()["error"] == "engine_not_installed"
    assert c.post("/api/voice/engines/qwen_tts/install", json={"kind": "tts"}).json()["error"] == "no_installer"
    engine, _ = configured(data_dir, monkeypatch)
    assert engine.is_installed()
    assert c.post("/api/voice/audiobook", json=body).json()["error"] == "short_lines_only"
    body["voice"].update(language="pl")
    assert c.post("/api/voice/speak", json=body).json()["error"] == "unsupported_language"
    body["voice"].update(language="es-ES", voice_ref="aiden", style="  Con calma  ")
    calls = []

    @contextmanager
    def held(vram_mb, **kwargs):
        assert vram_mb == qwen.VRAM_MB and not kwargs["autostart"]
        yield "reserved"
        calls.append("released")

    def render(python, models, spec, lease):
        assert lease == "reserved"
        calls.append(spec)
        return b"RIFF"

    monkeypatch.setenv("PROSPERO_GPU_LEASE", "0")
    with pytest.raises(VoiceSpecError, match="reservations"):
        engine.synthesize("Hi")
    monkeypatch.setenv("PROSPERO_GPU_LEASE", "1")
    monkeypatch.setattr(qwen, "Lease", held)
    monkeypatch.setattr(qwen, "_render", render)
    result = c.post("/api/agent/voice_speak", headers=headers, json=body)
    assert result.json()["bytes"] == 4
    assert calls == [{"text": "Hola", "language": "Spanish", "speaker": "Aiden", "instruct": "Con calma"}, "released"]


@pytest.mark.parametrize("state,via,gpu", [("granted", "local", 0), ("lost", "hub", 1), ("granted", "hub", None)])
def test_no_local_fallback(state, via, gpu):
    with pytest.raises(VoiceSpecError, match="reservation"):
        qwen._render(None, None, {}, SimpleNamespace(state=state, via=via, gpu=gpu))


def test_lost_lease_stops_worker_and_removes_line(monkeypatch):
    lease = SimpleNamespace(state="granted", via="hub", gpu=2)
    killed = []
    directories = []

    def query(args, **kwargs):
        assert args[1:3] == ["-i", "2"]
        return SimpleNamespace(stdout="GPU-test\n")

    def run(args, cwd, env, **kwargs):
        directories.append(cwd)
        assert env["HF_HUB_OFFLINE"] == "1" and env["CUDA_VISIBLE_DEVICES"] == "GPU-test"
        assert "test line" not in str(args) and "test line" in (cwd / "line.json").read_text()
        lease.state = "lost"
        return SimpleNamespace(poll=lambda: None, wait=lambda timeout: 0)

    monkeypatch.setattr(qwen.procutil, "run", query)
    monkeypatch.setattr(qwen.procutil, "popen", run)
    monkeypatch.setattr(qwen, "kill_tree", killed.append)
    with pytest.raises(VoiceSpecError, match="expired"):
        qwen._render("python", "weights", {"text": "test line"}, lease)
    assert killed and not directories[0].exists()
