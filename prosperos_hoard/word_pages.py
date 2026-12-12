"""Bounded in-process snapshots shared by transcription pages and word retakes."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import voice_retake
from .engine import EngineError, _clip

MAX_SNAPSHOTS = 8
MAX_WORDS = 100_000
TTL_SECONDS = 30 * 60


def _stale() -> EngineError:
    return EngineError("stale_transcript", "Word timings have changed or expired. Request the first page again and reselect the words.")


def file_stamp(path: Path) -> tuple[int, ...]:
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def summary(result: dict[str, Any]) -> dict[str, Any]:
    return {"engine_id": result["engine_id"], "language": result.get("language"),
            "text": _clip(result.get("text"), 4000), "segment_count": len(result.get("segments") or [])}


@dataclass(frozen=True)
class Snapshot:
    asset_id: str | None
    path: Path
    stamp: tuple[int, ...]
    audio_digest: bytes | None
    info: dict[str, Any]
    words: list[dict[str, Any]]
    id: str = field(default_factory=lambda: secrets.token_urlsafe(24), compare=False)
    expires: float = field(default_factory=lambda: time.monotonic() + TTL_SECONDS, compare=False)

    def page(self, offset: int, limit: int) -> dict[str, Any]:
        count = len(self.words)
        if offset > count:
            raise EngineError("bad_word_offset", "The requested offset exceeds the word count.")
        words = [{"index": i, **w} for i, w in enumerate(self.words[offset:offset + limit], offset)]
        return {**self.info, "transcript_id": self.id, "word_count": count, "word_offset": offset,
                "words": words, "next_offset": offset + limit if offset + limit < count else None}


class WordPages:
    """One current indexed transcription per source. Never hold the lock during recognition."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: OrderedDict[tuple[str | None, Path], Snapshot] = OrderedDict()

    def save(self, asset_id: str | None, path: Path, stamp: tuple[int, ...], result: dict[str, Any],
             *, audio: bool) -> Snapshot:
        words = [w for w in voice_retake.flatten_words(result) if w["word"]]
        if len(words) > MAX_WORDS:
            raise EngineError("too_many_words", "For indexed words, split the recording into shorter clips.")
        digest = None
        if audio:
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").digest()
        entry = Snapshot(asset_id, path, stamp, digest, summary(result), words)
        key = asset_id, path
        with self._lock:
            if file_stamp(path) != stamp:
                raise _stale()
            previous = self._entries.pop(key, None)
            if previous == entry and previous.expires > time.monotonic():
                entry = previous  # an identical request from another client keeps the selection valid
            self._entries[key] = entry
            while len(self._entries) > MAX_SNAPSHOTS or sum(len(e.words) for e in self._entries.values()) > MAX_WORDS:
                self._entries.popitem(last=False)
        return entry

    def get(self, asset_id: str | None, path: Path, transcript_id: str, *, audio: bytes | None = None) -> Snapshot:
        digest = hashlib.sha256(audio).digest() if audio is not None else None
        key = asset_id, path
        with self._lock:
            entry = self._entries.get(key)
            if not entry or entry.id != transcript_id:
                raise _stale()
            if (entry.expires <= time.monotonic() or entry.stamp != file_stamp(path)
                    or (audio is not None and digest != entry.audio_digest)):
                del self._entries[key]
                raise _stale()
            self._entries.move_to_end(key)
            return entry
