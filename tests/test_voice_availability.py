"""A voice probe that fails once must not keep the shared engine marked as absent while the hub is back."""
import importlib

import pytest


@pytest.mark.parametrize("package", ["prosperos_hoard.hoard_link", "prosperos_hoard.editing.hoard_link"])
def test_a_failed_voice_probe_is_not_cached(package, monkeypatch):
    famsvc = importlib.import_module(package + "._famsvc")
    answers = iter([(503, None), (200, {"services": [{"service": "stt", "available": True, "state": "ready"}]})])
    calls = []

    def fetch(url, timeout=None, headers=None, **_):
        calls.append(url)
        return next(answers)

    monkeypatch.setattr(famsvc, "fetch", fetch)
    monkeypatch.setattr(famsvc, "_cache", {})
    assert famsvc.available("stt") is False      # the hub failed this one request
    assert famsvc.available("stt") is True       # asked again, not answered from a cached failure
    assert len(calls) == 2 and all(url.endswith("/api/services/status") for url in calls)