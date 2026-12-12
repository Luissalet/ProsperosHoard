"""Differences are recognition cues, never silent edits."""
import pytest

from prosperos_hoard.engine import EngineError
from prosperos_hoard.script_review import compare
from test_word_pages import AGENT, VOICE, speech  # noqa: F401


def review(recognized, reference, offset=0):
    return compare([{"word": w, "start_s": i, "end_s": i + .8}
                    for i, w in enumerate(recognized.split())], reference, offset)


def test_normalization_keeps_accents_and_values():
    assert not review("¡Hola! , AQUÍ", "hola aquí.")["items"]
    for a, b in [("él", "el"), ("25", "veinticinco"), ("-1", "1"), ("42%", "42"), ("2,5", "25")]:
        assert review(a, b)["total"] == 1


def test_gaps_have_no_retake_and_real_words_keep_indices():
    items = review("va , a Vivao hoy que sí", "Ya va a Bilbao hoy sí señor")["items"]
    assert [(d["expected"], d["recognized"], d["first_word"], d["last_word"]) for d in items] == [
        ("Ya", "", None, None), ("Bilbao", "Vivao", 3, 3), ("", "que", 5, 5), ("señor", "", None, None)]
    assert [d["start_s"] for d in items] == [0, 3, 5, 6.8]
    gap = review("él sale", "él ya sale")["items"][0]
    assert gap["start_s"] == gap["end_s"] == 1 and gap["first_word"] is None
    assert review("ven ven aquí", "ven aquí")["total"] == 1


def test_bounds():
    assert review("hola", "palabra " * 40)["items"][0]["truncated"]
    for args in [("", "hola"), ("hola", "¿ ?"), ("hola", "hola " * 1201), ("hola " * 1201, "hola"), ("hola", "hola", 1)]:
        with pytest.raises(EngineError):
            review(*args)
    assert review("a b " * 12, "a c " * 12)["next_offset"] == 10
    tail = review("a b " * 12, "a c " * 12, 10)
    assert tail["next_offset"] is None and [d["first_word"] for d in tail["items"]] == [21, 23]


def test_review_uses_entire_snapshot_on_both_routes(speech):
    c, stt, src, path = speech
    script = "Hola dos cuatro termina"
    assert c.post(VOICE, json={**src, "reference_text": script}).json()["error"] == "bad_word_page"
    first = c.post(VOICE, json={**src, "word_limit": 1}).json()
    assert "review" not in first
    req = {**src, "word_limit": 1, "transcript_id": first["transcript_id"], "reference_text": script}
    r = c.post(AGENT, json=req).json()
    assert r == c.post(VOICE, json=req).json()
    item, = r["review"]["items"]
    assert item["first_word"] == 2 and item["last_word"] == 3 and item["expected"] == "cuatro termina"
    assert c.post(VOICE, json={**req, "review_offset": 1}).json()["error"] == "bad_review_offset"
    path.write_bytes(path.read_bytes() + b"x")
    assert c.post(AGENT, json=req).json()["error"] == "stale_transcript"
    assert stt.calls == 1
