"""An edit or retake changes pictures, never the source clip's sound."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from prosperos_hoard import engine
from prosperos_hoard.backend import ffmpeg_path, ffprobe_path

FFMPEG, FFPROBE = ffmpeg_path(), ffprobe_path()
pytestmark = pytest.mark.skipif(not FFMPEG or not FFPROBE, reason="needs FFmpeg and ffprobe")


def _make_clip(path: Path, colour: str, audio: str = "none") -> None:
    args = [FFMPEG, "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"color={colour}:s=96x64:r=16:d=1.0625"]
    if audio != "none":
        duration = {"short": "0.375", "long": "2"}.get(audio, "1.062")
        args += ["-f", "lavfi", "-i", f"sine=frequency=330:sample_rate=48000:duration={duration}"]
        if audio == "dual":
            args += ["-f", "lavfi", "-i", "sine=frequency=550:sample_rate=48000:duration=0.375",
                     "-map", "0:v", "-map", "1:a", "-map", "2:a", "-c:a", "aac"]
        elif audio == "mixed":
            args += ["-map", "0:v", "-map", "1:a", "-map", "1:a", "-c:a:0", "aac", "-c:a:1", "pcm_s16le"]
        else:
            args += ["-c:a", "pcm_s16le" if audio == "pcm" else "aac"]
    subprocess.run([*args, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True, timeout=30)


def _audio(path: Path) -> dict:
    raw = subprocess.check_output([FFPROBE, "-v", "error", "-select_streams", "a", "-show_entries",
                                   "stream=codec_name,time_base,start_pts,duration_ts:packet=stream_index,pts,duration,data_hash",
                                   "-show_data_hash", "sha256", "-of", "json", str(path)], timeout=30)
    return json.loads(raw)


@pytest.mark.parametrize("audio,middle", [
    ("aac", False), ("aac", True), ("short", False), ("short", True),
    ("none", True), ("pcm", False), ("mixed", True), ("long", False), ("long", True),
    ("dual", True), ("unprobed", False),
])
def test_splice_preserves_video_extent_and_original_sound(store, tmp_path, audio, middle, monkeypatch):
    src = tmp_path / ("before.mov" if audio in ("pcm", "mixed") else "before.mp4")
    render, out = tmp_path / "render.mp4", tmp_path / "result.mp4"
    _make_clip(src, "black", audio)
    _make_clip(render, "white", "aac")  # the generated soundtrack must never leak in
    start, end = (4, 13) if middle else (0, 17)
    duration = 2 if audio == "long" else 17 / 16
    if audio == "unprobed":
        monkeypatch.setattr(engine, "ffprobe_path", lambda: None)
    out.write_bytes(engine._splice_stretch(store, FFMPEG, src, render.read_bytes(), start, end, start / 16,
                                           end / 16, duration, 96, 64, 16, engine._has_audio(FFMPEG, src),
                                           "edit_failed"))
    frames = subprocess.check_output([FFMPEG, "-nostdin", "-v", "error", "-i", str(out), "-vf", "scale=1:1",
                                      "-pix_fmt", "gray", "-f", "rawvideo", "-"], timeout=30)
    assert [level > 128 for level in frames] == [start <= i < end for i in range(17)]
    before, after = _audio(src), _audio(out)
    assert [s["codec_name"] for s in after["streams"]] == ["aac"] * len(before["streams"])
    if audio in ("aac", "short", "mixed"):
        assert after["streams"][0] == before["streams"][0]
        assert [p for p in after["packets"] if p["stream_index"] == 1] == [
            p for p in before["packets"] if p["stream_index"] == 1]
    if audio == "dual":
        assert before == after
    if audio in ("pcm", "mixed", "unprobed"):
        assert after["streams"][-1]["duration_ts"] >= 50976
    if audio == "long":
        assert 50976 <= after["streams"][0]["duration_ts"] <= 51000
