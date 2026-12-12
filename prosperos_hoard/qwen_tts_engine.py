"""Short reads with stock Qwen3-TTS voices. Only the isolated worker imports Torch."""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path

from . import gpu_lease, procutil
from .hoard_link.lease import Lease, LeaseError, LeaseTimeout
from .hoard_link.proc import kill_tree
from .voice_engines import (
    LANGUAGE_NAMES, EngineCapabilities, EngineNotInstalled, TTSEngine, UnsupportedLanguage, normalize_language,
)
from .voice_lab import VoiceSpecError

WORKER = Path(__file__).with_name("qwen_tts_worker.py")
MODEL = "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
# Pinned snapshot, including the 12 Hz audio decoder. Reject incomplete downloads before reserving VRAM.
WEIGHTS = {"model.safetensors": 3833402552, "speech_tokenizer/model.safetensors": 682293092}
METADATA = ("config.json", "generation_config.json", "tokenizer_config.json", "vocab.json", "merges.txt",
            "preprocessor_config.json", "speech_tokenizer/config.json", "speech_tokenizer/preprocessor_config.json")
SPEAKERS = ("Ryan", "Aiden", "Vivian", "Serena", "Uncle_Fu", "Dylan", "Eric", "Ono_Anna", "Sohee")
MAX_TEXT = 240
MAX_STYLE = 240
VRAM_MB = 8192


def installation(voices_dir: Path | None) -> tuple[Path, Path] | None:
    if not voices_dir:
        return None
    try:
        config = json.loads((Path(voices_dir).parent / "qwen_tts.json").read_text(encoding="utf-8-sig"))
        python, models = Path(config["python"]), Path(config["models"])
        if not (python.is_absolute() and python.is_file() and WORKER.is_file() and models.is_absolute()):
            return None
        root = python.parent.parent
        sites = [root / "Lib/site-packages", *root.glob("lib/python*/site-packages")]
        if not any(all((site / module / "__init__.py").is_file() for module in
                       ("qwen_tts", "torch", "transformers")) for site in sites):
            return None
        if not all((models / k).is_file() and (models / k).stat().st_size == v for k, v in WEIGHTS.items()):
            return None
        if not all((models / k).is_file() and (models / k).stat().st_size for k in METADATA):
            return None
        model = json.loads((models / "config.json").read_text(encoding="utf-8"))
        if (model["tts_model_type"], model["tts_model_size"], model["tokenizer_type"]) != (
                "custom_voice", "1b7", "qwen3_tts_tokenizer_12hz"):
            return None
        return python, models
    except (OSError, KeyError, TypeError, ValueError):
        return None


def _render(python, models, spec, lease):
    if lease.via != "hub" or lease.state != "granted" or lease.gpu is None:
        raise VoiceSpecError("qwen_lease", "Qwen3-TTS requires a GPU reservation from the Hub")
    uuid = procutil.run(["nvidia-smi", "-i", str(lease.gpu), "--query-gpu=uuid", "--format=csv,noheader"],
                        text=True, timeout=15, check=True).stdout.strip()
    if not uuid.startswith("GPU-") or len(uuid.split()) != 1 or "," in uuid:
        raise VoiceSpecError("qwen_gpu", "Could not identify the reserved GPU")
    with tempfile.TemporaryDirectory(prefix="prospero-tts-") as directory:
        folder = Path(directory)
        (folder / "line.json").write_text(json.dumps({**spec, "models": str(models)}), encoding="utf-8")
        env = dict(os.environ, CUDA_DEVICE_ORDER="PCI_BUS_ID", CUDA_VISIBLE_DEVICES=uuid, HF_HOME=directory,
                   HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", OMP_NUM_THREADS="3")
        with (folder / "worker.log").open("wb") as stream:
            process = procutil.popen([str(python), "-I", "-B", str(WORKER)], cwd=folder, env=env,
                                     stdout=stream, stderr=procutil.subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 420
                while process.poll() is None:
                    if lease.state != "granted":
                        raise VoiceSpecError("qwen_lease", "The GPU reservation expired")
                    if time.monotonic() > deadline:
                        raise VoiceSpecError("qwen_timeout", "Qwen3-TTS timed out. Try a shorter line")
                    time.sleep(0.25)
            finally:
                if process.poll() is None:
                    kill_tree(process)
                    process.wait(timeout=15)
        if process.returncode == 2:
            raise VoiceSpecError("qwen_length", "Qwen3-TTS reached its audio limit. Try a shorter line")
        if process.returncode:
            raise VoiceSpecError("qwen_failed", "Qwen3-TTS failed. Check the local environment, model and GPU")
        return (folder / "line.wav").read_bytes()


class QwenTTSEngine(TTSEngine):
    id = "qwen_tts"
    label = "Qwen3-TTS · CustomVoice 1.7B"
    capabilities = EngineCapabilities(languages=["es", "en", "fr", "it", "de", "pt", "ru", "zh", "ja", "ko"],
                                      needs_gpu=True, multi_speaker=True)
    explicit_only = True
    short_lines_only = True

    def __init__(self, voices_dir=None):
        self.voices_dir = voices_dir

    def is_installed(self):
        return installation(self.voices_dir) is not None

    def install_hint(self):
        return "Configure the local CustomVoice model and interpreter in qwen_tts.json (docs/VOICE.md)"

    def status(self):
        result = super().status()
        return {**result, "model": MODEL, "voices": list(SPEAKERS), "default_voice": SPEAKERS[0],
                "needs_gpu": True, "vram_mb": VRAM_MB,
                "explicit_only": True, "short_lines_only": True, "manual_setup": True, "max_text_chars": MAX_TEXT,
                "style": {"field": "style", "type": "text", "max_chars": MAX_STYLE}, "sample_rate": 24000}

    def check_language(self, language):
        code = normalize_language(language, allow_auto=True)
        if code and code not in self.capabilities.languages:
            raise UnsupportedLanguage(language, self.label)
        return LANGUAGE_NAMES[code] if code else "Auto"

    def synthesize(self, text, voice_ref=None, speed=None, pitch=None, style=None, sample_path=None, language=None):
        if sample_path is not None:
            raise VoiceSpecError("qwen_stock_only", "CustomVoice uses built-in voices only")
        if speed not in (None, 1):
            raise VoiceSpecError("qwen_speed", "Describe the desired pace in style")
        speaker = next((v for v in SPEAKERS if v.lower() == (voice_ref or SPEAKERS[0]).lower()), None)
        if not speaker:
            raise VoiceSpecError("unknown_voice", "Choose a stock voice from voice_engines")
        text, style = text.strip(), (style or "").strip()
        if not text or len(text) > MAX_TEXT or len(style) > MAX_STYLE:
            raise VoiceSpecError("qwen_length", f"Use 1–{MAX_TEXT} characters of text and up to {MAX_STYLE} for style")
        spec = dict(text=text, speaker=speaker, language=self.check_language(language), instruct=style)
        paths = installation(self.voices_dir)
        if not paths:
            raise EngineNotInstalled(self.id, self.install_hint())
        if not gpu_lease.enabled():
            raise VoiceSpecError("qwen_lease", "Enable GPU reservations to run Qwen3-TTS")
        try:
            with Lease(VRAM_MB, owner="prospero", purpose="Qwen3-TTS CustomVoice", timeout_s=90,
                       autostart=False) as lease:
                return _render(*paths, spec, lease)
        except (LeaseError, LeaseTimeout) as exc:
            raise VoiceSpecError("qwen_lease", "Could not reserve a GPU from the Hub") from exc
        except (OSError, procutil.subprocess.SubprocessError) as exc:
            raise VoiceSpecError("qwen_failed", "Check the Qwen3-TTS environment and NVIDIA driver") from exc
