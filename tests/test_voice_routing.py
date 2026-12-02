"""Transcripts the hub hands to the previous speech owner keep being followed there, and the voice probe keeps its own budget."""
import importlib

import pytest

PACKAGES = ["prosperos_hoard.hoard_link", "prosperos_hoard.editing.hoard_link"]


def _hub_with_only_the_previous_owner(calls):
    def call(owner, tool, args, timeout=None):
        calls.append((owner, tool))
        if owner != "funes":
            return {"ok": False, "status": 404, "error": f"unknown app {owner}", "contract": 1}
        if tool == "transcribe_file":
            return {"ok": True, "status": 200, "result": {"job_id": "j1", "status": "running"}}
        if tool == "transcribe_status":
            return {"ok": True, "status": 200, "result": {"job_id": "j1", "status": "done", "text": "hola", "segments": []}}
        if tool == "transcribe_cancel":
            return {"ok": True, "status": 200, "result": {"job_id": "j1", "status": "cancelled"}}
        return {"ok": False, "status": 404, "error": "unknown tool", "contract": 1}
    return call


@pytest.mark.parametrize("package", PACKAGES)
def test_a_transcript_job_is_followed_and_cancelled_where_the_hub_accepts_it(package, monkeypatch):
    media = importlib.import_module(package + ".fam_media")
    family = importlib.import_module(package + ".family")
    calls = []
    monkeypatch.setattr(family, "call", _hub_with_only_the_previous_owner(calls))

    status = media.transcribe_status("j1")
    assert status["ok"] is True, status
    cancel = media.transcribe_cancel("j1")
    assert cancel["ok"] is True, cancel
    assert {owner for owner, _ in calls} == {"funes"}


@pytest.mark.parametrize("package", PACKAGES)
def test_the_speech_probe_is_not_cut_to_one_second(package, monkeypatch):
    famsvc = importlib.import_module(package + "._famsvc")
    media = importlib.import_module(package + ".fam_media")
    seen = []

    def fetch(url, timeout=None, headers=None, **_):
        seen.append(timeout)
        if timeout is not None and timeout < 1.25:       # a healthy catalogue that answers in 1.25 s
            return 0, None
        return 200, {"services": [{"service": "stt", "available": True, "state": "ready"}]}

    monkeypatch.setattr(famsvc, "fetch", fetch)
    monkeypatch.setattr(famsvc, "_cache", {})
    assert media.available("stt") is True, seen

def _hub_that_routes_speech_to_its_new_owner(calls):
    """A hub that still accepts the previous speech address but answers through the provider it chose (``service_owner``)."""
    def call(owner, tool, args, timeout=None):
        calls.append((owner, tool, dict(args or {})))
        if owner != "funes":
            return {"ok": False, "status": 404, "error": f"unknown app {owner}", "contract": 1}
        results = {"transcribe_file": {"job_id": "j7", "status": "running"},
                   "transcribe_status": {"job_id": "j7", "status": "done", "text": "hola", "language": "es", "segments": []},
                   "transcribe_cancel": {"job_id": "j7", "status": "cancelled"}}
        if tool not in results:
            return {"ok": False, "status": 404, "error": "unknown tool", "contract": 1}
        return {"ok": True, "status": 200, "service_owner": "boltagon", "result": results[tool]}
    return call


@pytest.mark.parametrize("package", PACKAGES)
def test_a_transcript_started_follows_and_cancels_by_its_receipt_and_names_who_made_it(package, monkeypatch, tmp_path):
    media = importlib.import_module(package + ".fam_media")
    family = importlib.import_module(package + ".family")
    calls = []
    monkeypatch.setattr(family, "call", _hub_that_routes_speech_to_its_new_owner(calls))
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"RIFF0000WAVE")

    done = media.transcribe(str(audio), language="es", timeout_s=5, local_fallback=False)
    assert done["ok"] is True and done["via"] == "boltagon", done
    job = next(args["job_id"] for _, tool, args in calls if tool == "transcribe_status")
    status = media.transcribe_status(job)
    assert status["ok"] is True and status["via"] == "boltagon", status
    cancel = media.transcribe_cancel(job)
    assert cancel["ok"] is True and cancel["via"] == "boltagon" and cancel["job_id"] == "j7", cancel
    assert {owner for owner, _, _ in calls} == {"funes"}          # the address the hub accepts, whoever answers
