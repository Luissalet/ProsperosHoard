"""Compare a script to an indexed recognition without changing any timings."""
from __future__ import annotations

import unicodedata
from typing import Any

from .engine import EngineError

MAX_WORDS = 1200
PAGE = 10
PREVIEW = 240


def _key(word: str) -> str:
    text = unicodedata.normalize("NFC", word.strip()).casefold()
    # Ignore surrounding punctuation, keep accents, inner separators and numeric signs.
    start, end = 0, len(text)
    while start < end and unicodedata.category(text[start]).startswith("P"):
        if text[start] == "-" and text[start + 1:start + 2].isdigit():
            break
        start += 1
    while end > start and text[end - 1] != "%" and unicodedata.category(text[end - 1]).startswith("P"):
        end -= 1
    return text[start:end]


def _spans(script: list[str], heard: list[str]) -> list[tuple[int, int, int, int]]:
    """Backtrace minimum word edits, coalescing adjacent changes. Prefer exact matches."""
    # One byte per cell for directions. Only the previous row of costs is needed.
    turns = [bytearray([2]) * (len(heard) + 1)]
    # Break ties in favor of retaining exact neighbors. The summed penalty
    # for substitutions stays below the cost of one additional edit.
    unit = MAX_WORDS + 1
    costs = [j * unit for j in range(len(heard) + 1)]
    for i, word in enumerate(script, 1):
        row = bytearray(len(heard) + 1)
        row[0] = 1
        prev, costs = costs, [i * unit]
        for j, recognized in enumerate(heard, 1):
            if word == recognized:
                costs.append(prev[j - 1])
            else:
                best = min(prev[j - 1] + 1, prev[j], costs[-1])
                row[j] = 3 if best == prev[j - 1] + 1 else 1 if best == prev[j] else 2
                costs.append(best + unit)
        turns.append(row)
    i, j = len(script), len(heard)
    spans = []
    while i or j:
        end_i, end_j = i, j
        while (i or j) and (turn := turns[i][j]):
            if turn != 2:
                i -= 1
            if turn != 1:
                j -= 1
        if (i, j) != (end_i, end_j):
            spans.append((i, end_i, j, end_j))
        if i and j:
            i, j = i - 1, j - 1
    return spans[::-1]


def compare(words: list[dict[str, Any]], reference: str, offset: int) -> dict[str, Any]:
    script = [(w, key) for w in reference.split() if (key := _key(w))]
    if len(script) > MAX_WORDS or len(words) > MAX_WORDS:
        raise EngineError("review_too_long", f"Compare clips of up to {MAX_WORDS} words per side.")
    heard = [(i, key) for i, w in enumerate(words) if (key := _key(w["word"]))]
    if not script or not heard:
        raise EngineError("review_no_words", "Both the script and the transcription need words.")
    spans = _spans([key for _, key in script], [key for _, key in heard])
    if offset and offset >= len(spans):
        raise EngineError("bad_review_offset", "The requested difference does not exist.")
    items = []
    for a, b, c, d in spans[offset:offset + PAGE]:
        expected = " ".join(w for w, _ in script[a:b])
        if c < d:
            first, last = heard[c][0], heard[d - 1][0]
            start, end = words[first]["start_s"], words[last]["end_s"]
            recognized = " ".join(w["word"] for w in words[first:last + 1])
        else:
            # A gap is a listening cue only. It never refers to a replaceable word.
            start = end = words[heard[c][0]]["start_s"] if c < len(heard) else words[heard[-1][0]]["end_s"]
            first = last = None
            recognized = ""
        items.append({"expected": expected[:PREVIEW], "recognized": recognized[:PREVIEW],
                      "truncated": max(len(expected), len(recognized)) > PREVIEW,
                      "first_word": first, "last_word": last, "start_s": start, "end_s": end})
    return {"total": len(spans), "items": items, "offset": offset,
            "next_offset": offset + PAGE if offset + PAGE < len(spans) else None}
