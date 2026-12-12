"""Local transcription diagnostics apply equally to voice, dictation and dubbing."""
import io
import wave

import pytest

from prosperos_hoard import voice_engines as ve


def fallback(monkeypatch, reason, installed=True):
    monkeypatch.setattr(ve, "_spec_installed", lambda module: installed)
    monkeypatch.setattr(ve.fam_media, "transcribe", lambda *a, **k: {
        "ok": False, "kind": "app_down", "via": "local", "hub_error": "unavailable",
        "error": "unavailable; local fallback failed: " + reason,
    })


@pytest.mark.parametrize("reason, expected", [
    ("TypeError: open() got an unexpected keyword argument 'metadata_errors'", "av==18.1.1"),
    ("InvalidDataError: /private/test.wav", "audio"),
    ("LocalEntryNotFoundError: /private/test.bin", "model"),
    ("RuntimeError: /private/input.mp3", "local"),
])
def test_installed_backend_failed(monkeypatch, tmp_path, reason, expected):
    fallback(monkeypatch, reason)
    with pytest.raises(ve.TranscriptionFailed) as err:
        ve.FasterWhisperEngine().transcribe(tmp_path / "example.wav")
    assert expected in str(err.value)
    assert "/private" not in str(err.value)


def test_missing_package(monkeypatch, tmp_path):
    fallback(monkeypatch, "MissingDependency", installed=False)
    with pytest.raises(ve.EngineNotInstalled, match="av==18.1.1"):
        ve.FasterWhisperEngine().transcribe(tmp_path / "example.wav")


def test_local_decoder_accepts_a_wave():
    audio = pytest.importorskip("faster_whisper.audio")
    data = io.BytesIO()
    with wave.open(data, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(bytes(32000))
    data.seek(0)
    assert len(audio.decode_audio(data, sampling_rate=16000)) == 16000
