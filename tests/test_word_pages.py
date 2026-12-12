"""Indexed recognition and retakes must address the same word list, even across pages."""
from __future__ import annotations

import numpy as np
import pytest

from prosperos_hoard import voice_engines as ve, word_pages

AGENT = "/api/agent/voice_transcribe"
VOICE = "/api/voice/transcribe"
RETAKE = "/api/agent/voice_retake_words"


class Recognition(ve.STTEngine):
    id = "test-stt"
    label = "Test"
    capabilities = ve.EngineCapabilities()

    def __init__(self):
        self.calls = 0
        self.last = "fin"

    def is_installed(self):
        return True

    def transcribe(self, path, language=None, word_timestamps=True):
        self.calls += 1
        words = [" hola", " ", "dos", "tres", self.last] if self.last else []
        tokens = [{"start_s": i / 4, "end_s": i / 4 + .20, "word": w} for i, w in enumerate(words)]
        return {"language": language or "es", "text": " ".join(words),
                "segments": [{"start_s": 0.0, "end_s": 0.5, "text": "hola", "words": tokens[:2]},
                             {"start_s": 0.5, "end_s": 1.25, "text": "dos tres fin", "words": tokens[2:]}]}


def tone(length: int) -> bytes:
    return ve.wav_bytes_mono16((.3 * np.sin(.1 * np.arange(length))).astype(np.float32), 16000)


@pytest.fixture()
def speech(client, monkeypatch):
    c, app, allowed = client
    recognition = Recognition()
    monkeypatch.setattr(ve, "default_stt_engines", lambda: [recognition])
    project = c.post("/api/projects", json={"name": "Words"}).json()["id"]
    asset = c.post(f"/api/projects/{project}/import-upload", files={"file": ("sample.wav", tone(24000), "audio/wav")}).json()
    store = app.state.store
    path = store.data_dir / store.get_asset(asset["id"])["file_path"]
    return c, recognition, {"asset_id": asset["id"]}, path


def test_summary_and_full_response_stay_compatible(speech):
    c, stt, src, _ = speech
    assert set(c.post(AGENT, json=src).json()) == {"engine_id", "text", "language", "segment_count"}
    full = c.post(VOICE, json=src).json()
    assert "transcript_id" not in full
    assert {"srt", "vtt", "txt", "segments"} <= full.keys()
    assert stt.calls == 2


def test_paging_and_exact_retake_use_one_recognition(speech, monkeypatch):
    c, stt, src, path = speech
    original = path.read_bytes()
    first = c.post(AGENT, json={**src, "word_limit": 2}).json()
    assert first["word_count"] == 4 and first["next_offset"] == 2
    assert first["words"][1] == {"index": 1, "word": "dos", "start_s": .50, "end_s": .70}
    ref = {**src, "transcript_id": first["transcript_id"]}
    query = {**ref, "word_offset": first["next_offset"], "word_limit": 2}
    second = c.post(VOICE, json=query).json()
    assert second["next_offset"] is None and second["word_offset"] == 2
    assert second["words"][0]["index"] == 2 and second["words"][1]["index"] == 3
    assert second == c.post(AGENT, json=query).json()
    assert first == c.post(AGENT, json={**ref, "word_limit": 2}).json()
    monkeypatch.setattr("prosperos_hoard.api.voice_lab.synthesize_with_spec", lambda *_: (tone(3500), "test"))
    take = {"first_word": 1, "last_word": 2, "text": "otro", "voice": {"engine_id": "test"}}
    r = c.post(RETAKE, json={**ref, **take})
    assert r.status_code == 200, r.text
    result = r.json()
    assert result["retake"]["replaced"] == "dos tres" and result["asset"]["id"] != src["asset_id"]
    assert stt.calls == 1 and path.read_bytes() == original
    # A new asset has different timings, even if it is derived from the same input.
    other = {"asset_id": result["asset"]["id"]}
    assert c.post(RETAKE, json={**ref, **take, **other}).json()["error"] == "stale_transcript"
    assert c.post(VOICE, json={**query, **other}).json()["error"] == "stale_transcript"
    # Explicit recognition on a retake takes precedence over its saved recipe.
    new_ref = c.post(VOICE, json={**other, "word_limit": 4}).json()["transcript_id"]
    r = c.post(RETAKE, json={**other, **take, "transcript_id": new_ref})
    assert r.json()["retake"]["replaced"] == "dos tres"
    assert stt.calls == 2


def test_reject_stale_pages_and_retakes_before_synthesis(speech, monkeypatch):
    c, stt, src, path = speech
    monkeypatch.setattr("prosperos_hoard.api.voice_lab.synthesize_with_spec", lambda *_: pytest.fail("stale input"))
    page = {**src, "word_limit": 1}
    take = {**src, "first_word": 0, "last_word": 0, "text": "x", "voice": {"engine_id": "test"}}
    first = c.post(AGENT, json=page).json()["transcript_id"]
    assert c.post(VOICE, json=page).json()["transcript_id"] == first
    stt.last = "cambio"
    second = c.post(AGENT, json=page).json()["transcript_id"]
    assert second != first
    for route, payload in [(VOICE, page), (RETAKE, take)]:
        assert c.post(route, json={**payload, "transcript_id": first}).json()["error"] == "stale_transcript"
    assert c.post(RETAKE, json={**take, "transcript_id": second, "words": []}).json()["error"] == "ambiguous_words"
    assert c.post(VOICE, json={**page, "transcript_id": second, "language": "en"}).json()["error"] == "transcript_mismatch"
    path.write_bytes(tone(22000))
    for route, payload in [(AGENT, page), (RETAKE, take)]:
        assert c.post(route, json={**payload, "transcript_id": second}).json()["error"] == "stale_transcript"
    assert stt.calls == 3


def test_page_parameters_and_empty_transcript(speech):
    c, stt, src, _ = speech
    for args in [{"word_limit": 101}, {"word_limit": -1}, {"word_limit": 5, "word_offset": -1},
                 {"word_limit": 1, "transcript_id": ""}]:
        assert c.post(AGENT, json={**src, **args}).status_code == 422
    for args in [{"word_limit": 1, "word_timestamps": False}, {"word_limit": 1, "word_offset": 1},
                 {"word_offset": 1}, {"transcript_id": "old"}]:
        assert c.post(VOICE, json={**src, **args}).json()["error"] == "bad_word_page"
    assert stt.calls == 0
    stt.last = ""
    page = c.post(AGENT, json={**src, "word_limit": 100}).json()
    assert page["word_count"] == 0 and page["words"] == [] and page["next_offset"] is None
    r = c.post(AGENT, json={**src, "word_limit": 1, "word_offset": 20, "transcript_id": page["transcript_id"]})
    assert r.json()["error"] == "bad_word_offset"


def test_external_source_is_rechecked_and_expires(client, speech, monkeypatch):
    c, stt, _, path = speech
    external = client[2] / "source.wav"
    external.write_bytes(path.read_bytes())
    monkeypatch.setattr(word_pages, "TTL_SECONDS", 0)
    body = {"path": str(external), "word_limit": 3}
    first = c.post(AGENT, json=body).json()
    assert str(external) not in str(first)
    body.update(transcript_id=first["transcript_id"], word_offset=3)
    assert c.post(AGENT, json=body).json()["error"] == "stale_transcript"
    body.update(path=str(path))
    assert c.post(AGENT, json=body).status_code >= 400
    assert stt.calls == 1


def test_audio_fingerprint_detects_changes_even_when_file_stats_match(speech, monkeypatch):
    c, _, src, path = speech
    stamp = word_pages.file_stamp(path)
    monkeypatch.setattr(word_pages, "file_stamp", lambda _: stamp)
    token = c.post(AGENT, json={**src, "word_limit": 1}).json()["transcript_id"]
    path.write_bytes(tone(18000))
    r = c.post(RETAKE, json={**src, "first_word": 0, "last_word": 0, "text": "x", "transcript_id": token})
    assert r.json()["error"] == "stale_transcript"


def test_change_during_recognition_never_publishes_a_page(speech, monkeypatch):
    c, stt, src, path = speech
    recognize = stt.transcribe

    def change(*args, **kwargs):
        result = recognize(*args, **kwargs)
        path.write_bytes(tone(22000))
        return result

    monkeypatch.setattr(stt, "transcribe", change)
    assert c.post(VOICE, json={**src, "word_limit": 1}).json()["error"] == "stale_transcript"


def test_word_budget_evicts_old_source_without_mixing_pages(speech, client, monkeypatch):
    c, _, src, path = speech
    other = client[2] / "other.wav"
    other.write_bytes(path.read_bytes())
    monkeypatch.setattr(word_pages, "MAX_WORDS", 4)
    first = c.post(AGENT, json={**src, "word_limit": 2}).json()
    assert c.post(VOICE, json={"path": str(other), "word_limit": 1}).json()["word_count"] == 4
    old = {**src, "word_limit": 2, "word_offset": 2, "transcript_id": first["transcript_id"]}
    assert c.post(VOICE, json=old).json()["error"] == "stale_transcript"
    monkeypatch.setattr(word_pages, "MAX_WORDS", 3)
    assert c.post(AGENT, json={**src, "word_limit": 1}).json()["error"] == "too_many_words"
