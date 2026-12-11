"""Lip-sync cue selection keeps the original asset and respects the engine budget."""
import io
import wave

import numpy as np
import pytest

from prosperos_hoard.audio import _pause_ranges


def test_continuous_voice_keeps_short_tail_and_marks_both_sides():
    cues = _pause_ranges(38100, [], 19000)
    assert [(c["start_s"], c["end_s"]) for c in cues] == [(0, 19), (19, 37.1), (37.1, 38.1)]
    assert [(c["forced_start"], c["forced_end"]) for c in cues] == [(False, True), (True, True), (True, False)]
    assert _pause_ranges(38100, [], 90000)[0]["seconds"] == 38.1


@pytest.mark.parametrize("duration, quiet", [
    (550, []), (1440, [[200, 1270]]), (2000, [[0, 2000]]), (19350, [[0, 750], [17800, 19350]]),
    (6400, [[0, 1100], [1300, 2000], [2150, 3100], [5800, 6400]]),
    (2500, [[0, 2000]]), (4100, [[1200, 3500], [3680, 4100]]),
])
def test_pause_selection_bounds_and_coverage(duration, quiet):
    cues = _pause_ranges(duration, quiet, 2000)
    if duration < 1000 or quiet == [[0, duration]]:
        assert cues == []
        return
    prev = 0
    for cue in cues:
        assert 1 <= cue["seconds"] <= 2
        assert prev <= cue["start_s"] < cue["end_s"] <= duration / 1000
        prev = cue["end_s"]
    for instant in range(0, duration, 10):
        if not any(a <= instant < b for a, b in quiet):
            assert any(c["start_s"] <= instant / 1000 < c["end_s"] for c in cues)


def test_audio_pause_api_and_agent_return_identical_takes_without_altering_asset(client):
    c, _, _ = client
    pid = c.post("/api/agent/studio_create_project", json={"name": "Interview"}).json()["id"]
    buf = io.BytesIO()
    tone = np.sin(np.arange(32000) * 2 * np.pi * 440 / 16000) * 12000
    silence = np.zeros(16000)
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        w.writeframes(np.concatenate([silence, tone, silence, tone, silence]).astype("<i2").tobytes())
    asset = c.post(f"/api/projects/{pid}/import-upload", files={"file": ("sample.wav", buf.getvalue(), "audio/wav")}).json()
    params = {"asset_id": asset["id"], "max_seconds": 19}
    url = f"/api/assets/{asset['id']}/file"
    original = c.get(url)
    assert original.status_code == 200 and original.content == buf.getvalue()
    result = c.get("/api/voice/pause-cues", params=params).json()
    assert c.get("/api/agent/voice_pause_cues", params=params).json() == result
    assert [(s["start_s"], s["end_s"]) for s in result["cues"]] == [(0.9, 3.1), (3.9, 6.1)]
    assert c.get(url).content == original.content
    for limit in [1, 91]:
        assert c.get("/api/voice/pause-cues", params={**params, "max_seconds": limit}).status_code == 400
