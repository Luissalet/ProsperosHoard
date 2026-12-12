"""Fresh editions reuse unchanged stock narration, never the compressed final mix."""
import hashlib
import json
import wave

import numpy as np
import pytest

from prosperos_hoard import audiobook_cast as cast, voice_engines, voice_pipelines as vp
from prosperos_hoard.store import Store
from prosperos_hoard.voice_lab import VoiceSpecError

MAIN = "es_ES-davefx-medium"
OTHER = "es_ES-sharvard-medium"
SCRIPT = "# Primera\nBienvenidos a la IA.\n\n[Ana] Buen día. Buen día.\n\n# Segunda\nBuen día."


@pytest.fixture
def book(tmp_path, monkeypatch):
    store = Store(tmp_path / "book")
    folder = store.data_dir / "voices"
    folder.mkdir(exist_ok=True)
    for name in (MAIN, OTHER):
        (folder / f"{name}.onnx").write_bytes(name.encode())
        (folder / f"{name}.onnx.json").write_text("{}")
    calls = []

    def synth(self, voice, spoken):
        calls.append((voice, spoken))
        # Equal lines have different samples. Reusing the first take twice is a bug.
        samples = np.sin(np.arange(2000 + len(spoken) * 90) * .1).astype("float32") * (.05 * len(calls))
        return voice_engines.wav_bytes_mono16(samples, vp.COMMON_SR)

    monkeypatch.setattr(cast.Reader, "_render", synth)
    project = store.create_project("Story")["id"]
    voice = {"engine_id": "piper", "voice_ref": MAIN, "lexicon": {"IA": "inteligencia artificial"}}
    params = {"project_id": project, "text": SCRIPT, "cast": {"Ana": OTHER}, "voice": voice}
    yield store, params, calls
    store.conn.close()


def render(store, params):
    job = store.create_job("audiobook", "cpu", params, project_id=params["project_id"])
    outputs = vp.audiobook_job(store, None, job, lambda *_: None)
    store.update_job(job["id"], state="done", outputs=outputs)
    root = store.data_dir / outputs["work_dir"]
    lines = []
    for path in sorted(root.glob("*.lines.json")):
        with wave.open(str(path.with_suffix("").with_suffix(".wav")), "rb") as stream:
            for item in json.loads(path.read_text(encoding="utf-8")):
                stream.setpos(item["start_frame"])
                data = stream.readframes(item["frames"])
                assert hashlib.sha256(data).hexdigest() == item["sha256"]
                assert abs(item["start_frame"] / vp.COMMON_SR - item["start_s"]) <= .00051
                assert abs((item["start_frame"] + item["frames"]) / vp.COMMON_SR - item["end_s"]) <= .00051
                lines.append(item["sha256"])
    return job["id"], outputs, lines


def test_reorder_same_words_distinct_voices_and_repeated_occurrences(book):
    store, params, calls = book
    first, out, old = render(store, params)
    assert calls == [(MAIN, "Bienvenidos a la inteligencia artificial."), (OTHER, "Buen día."),
                     (OTHER, "Buen día."), (MAIN, "Buen día.")]
    assert len(set(old)) == 4
    before = (store.data_dir / out["srt_file"]).read_text(encoding="utf-8")
    assert "[Ana]" not in before and "IA." in before
    revised = {"text": "Buen día.\n[Ana] Buen día. Buen día. Buen día.\n\nBienvenidos a la IA.", "reuse_job": first}
    second, out2, new = render(store, {**params, **revised})
    assert new[:3] == [old[3], old[1], old[2]] and new[4] == old[0] and new[3] not in old
    assert len(calls) == 5 and out2["narration"]["reused"] == 4 and out2["narration"]["synthesized"] == 1
    assert out["work_dir"] != out2["work_dir"] and before == (store.data_dir / out["srt_file"]).read_text(encoding="utf-8")
    assert vp.audiobook_outputs_view(out2)["narration"]["reuse_job"] == first
    assert store.get_asset(out2["asset_ids"][0])["recipe"]["job_id"] == second


def test_lexicon_touches_only_matching_sentences_and_moves_time(book):
    store, params, calls = book
    first, out, old = render(store, params)
    edited = {"voice": {**params["voice"], "lexicon": {"IA": "i a"}}, "reuse_job": first, "format": "m4b"}
    _, other, new = render(store, {**params, **edited})
    assert new[1:] == old[1:] and old[0] != new[0]
    assert len(calls) == 5 and calls[-1] == (MAIN, "Bienvenidos a la i a.")
    assert other["chapters"][1]["start_s"] < out["chapters"][1]["start_s"]
    assert other["format"] == "m4b" and other["narration"]["reused"] == 3


@pytest.mark.parametrize("change", ["speed", "model", "voice"])
def test_settings_and_weights_invalidate_only_affected_voices(book, change):
    store, params, calls = book
    first, _, old = render(store, params)
    if change == "speed":
        params["voice"]["speed"] = 1.15
    elif change == "model":
        (store.data_dir / "voices" / f"{OTHER}.onnx").write_bytes(b"changed")
    else:
        params["cast"]["Ana"] = MAIN
    _, outputs, new = render(store, {**params, "reuse_job": first})
    expected = 0 if change == "speed" else 2
    assert outputs["narration"]["reused"] == expected
    assert len(calls) == 8 - expected
    assert len(set(old).intersection(new)) == expected


@pytest.mark.parametrize("damage", ["delete", "edit"])
def test_chapter_metadata_must_match_previous_edition(book, damage):
    store, params, calls = book
    first, out, _ = render(store, params)
    path = store.data_dir / out["work_dir"] / "ch001.lines.json"
    if damage == "delete":
        path.unlink()
    else:
        path.write_text("[]")
    with pytest.raises(VoiceSpecError, match="manifest"):
        render(store, {**params, "reuse_job": first})
    assert len(calls) == 4


def test_cross_project_or_damaged_previous_audio_is_refused(book):
    store, params, calls = book
    first, out, _ = render(store, params)
    params["reuse_job"] = first
    with pytest.raises(VoiceSpecError, match="this project"):
        render(store, {**params, "project_id": store.create_project("Other")["id"]})
    path = store.data_dir / out["work_dir"] / "ch000.wav"
    with path.open("r+b") as f:
        f.seek(48)
        f.write(b"BAD")
    with pytest.raises(VoiceSpecError, match="changed"):
        render(store, params)
    assert len(calls) == 4


@pytest.mark.parametrize("patch", [
    {"text": "[Barnaby] Hola."}, {"text": "[Ana]"}, {"cast": {"Ana": "../a"}},
    {"voice": {"engine_id": "piper", "voice_id": "library"}}, {"voice": {"engine_id": "xtts"}},
])
def test_bad_cast_is_refused_before_speaking(book, patch):
    store, params, calls = book
    with pytest.raises(VoiceSpecError):
        render(store, {**params, **patch})
    assert not calls


def test_bad_request_does_not_queue_an_edition_or_download_voices(client, data_dir, monkeypatch):
    c, _, _ = client
    pid = c.post("/api/projects", json={"name": "Book"}).json()["id"]
    folder = data_dir / "voices"
    folder.mkdir(exist_ok=True)
    (folder / f"{MAIN}.onnx").write_bytes(b"fixture")
    (folder / f"{MAIN}.onnx.json").write_text("{}")
    monkeypatch.setattr(voice_engines.PiperEngine, "is_installed", lambda _: True)
    monkeypatch.setattr(cast.voices, "download_voice", lambda *_: pytest.fail("download"))
    request = {"text": "Book", "voice": {"engine_id": "piper", "voice_ref": MAIN}, "project": pid}
    cases = [
        ({"cast": {}, "text": "a" * (vp.MAX_TEXT_CHARS + 1)}, "text_too_long"),
        ({"cast": {}, "text": "[Ana] Scene."}, "bad_cast_role"),
        ({"cast": {"Ana": OTHER}}, "missing_cast_voice"),
        ({"cast": {}, "project": None}, "project_required"),
        ({"cast": {}, "voice": {**request["voice"], "speed": -2}}, "bad_speed"),
        ({"reuse_job": "missing"}, "cast_required"),
    ]
    for patch, code in cases:
        for route in ["/api/voice/audiobook", "/api/agent/voice_audiobook"]:
            response = c.post(route, json={**request, **patch})
            assert response.status_code == 400 and response.json()["error"] == code, response.text
    assert not c.get("/api/jobs", params={"project": pid}).json()["items"]
