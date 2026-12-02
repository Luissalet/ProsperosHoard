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