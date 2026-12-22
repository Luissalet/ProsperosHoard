"""What another app orders from Prospero in one call: the picture of a character, a picture or a poster of a text, and the trailer of a text.

Each takes `direction`, what the person says about the result in their own words ("older", "the dress red"). With a language model
running, the text is read for the image that carries it and the prompts are written in English; without one, the text's own sentences
and the person's words go as they are, so an order made at night comes out all the same. A poster's title is set in type over the
picture (`templates.teaser_poster`), never drawn by the image model.

- `CharacterArt`: one full-length picture on a plain background, which is also what a 3D generator needs.
- `TextPicture`: a job (`text_picture`) that makes the picture and, for a poster, sets the title.
- `trailer`: the spec of a narrated short in 16:9 with the lines worth showing, in their order, and never the ending.
"""

from __future__ import annotations

import re
import time
from typing import Any, Callable, Optional

from . import engine, image_prompts, shorts
from .store import Store

JOB = "text_picture"
POSTER = re.compile(r"\b(?:cartel(?:es)?|p[oó]sters?|portadas?|cubiertas?|covers?)\b", re.I)
_HEAD = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*#*$", re.M)
#: what a sentence names when it can be seen: light, matter, places, bodies, weather (Spanish and English)
_SEEN = re.compile(
    r"\b(?:luz|luces|sombras?|oscur\w*|fuego|llama\w*|l[aá]mpara|farol\w*|faro|noche|alba|amanec\w*|luna|sol|cielo|mar|agua|olas?|r[ií]o|lluvia|nieve|niebla|viento|tormenta|roca|piedra|"
    r"puerta|ventana|escaler\w*|escalon\w*|torre|casa|calle|bosque|[aá]rbol\w*|puente|barco|vela|camino|sangre|manos?|ojos|rostro|cara|vestido|capa|espada|ciudad|muralla|puerto|isla|"
    r"roj\w+|azul\w*|verde\w*|blanc\w+|negr\w+|dorad\w+|gris\w*|light\w*|shadow\w*|dark\w*|fire|flame\w*|lamp|lighthouse|night|dawn|moon|sun|sky|sea|water|waves?|river|rain|snow|fog|wind|"
    r"storm|rock|stone|door|window|stairs?|tower|house|street|forest|trees?|bridge|ship|sails?|road|blood|hands?|eyes|face|dress|cloak|sword|city|walls?|harbou?r|island|red|blue|green|"
    r"white|black|golden|grey|gray)\b", re.I)
PLAIN = ("standing and facing the viewer, the whole figure in the frame from head to feet, arms slightly away from the body, "
         "plain light grey background, soft even light")
NO_TEXT = "No text, letters, logos or borders in the picture."


def plain(text: str) -> str:
    """A text without its Markdown marks."""
    out = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", _HEAD.sub("", text or ""))
    return re.sub(r"[ \t]+", " ", re.sub(r"^\s*(?:[-*+>]|\d+[.)])\s+|[*_`~]+", "", out, flags=re.M)).strip()


def title_of(text: str, title: str = "") -> str:
    found = _HEAD.search(text or "")
    out = (title or (found.group(1) if found else "")).strip()
    return re.sub(r"^\s*(?:\d+|[IVXLC]+)\s*[.):·-]\s*", "", out)[:80].strip()


def moments(text: str, count: int, *, ending: bool = False) -> list[str]:
    """The sentences of a text that show something, one from each stretch of it and in their order. The last tenth stays out:
    a trailer does not tell how it ends."""
    from . import voice_pipelines as vp
    lines = [" ".join(s.split()) for s in vp.split_into_sentences(plain(text)) if len(s.split()) >= 3]
    if not ending and len(lines) > 8:
        lines = lines[:-max(1, len(lines) // 10)]
    if len(lines) <= count:
        return lines
    out = []
    for k in range(count):
        stretch = lines[k * len(lines) // count:(k + 1) * len(lines) // count]

        def worth(row: tuple[int, str]) -> float:
            n = len(row[1].split())
            return min(3, len(_SEEN.findall(row[1]))) - (abs(n - 13) / 9 if n > 5 else 1.0) - (0.6 if row[1].startswith(("—", "-", "«", '"')) else 0.0) - 0.05 * row[0]
        out.append(max(enumerate(stretch), key=worth)[1])
    return out


def _said(chat: Optional[Callable[..., str]], messages: list[dict[str, str]], tokens: int) -> str:
    """What the language model answers, or nothing when there is none."""
    if chat is None:
        return ""
    try:
        return chat(messages, tokens, 0.5, effort="off") or ""
    except Exception:  # noqa: BLE001 - off, asleep or busy: the caller has another way
        return ""


# ---------------------------------------------------------------- the picture of a character

def character_request(store: Store, character_id: str, direction: str, chat: Optional[Callable[..., str]] = None) -> dict[str, Any]:
    """The `studio_generate_image` arguments for one full-length picture of a cast member."""
    char = store.get_character(character_id)
    words = " ".join((direction or "").split())[:900]
    if words:
        words = image_prompts.clean(_said(chat, [
            {"role": "system", "content": "You translate what a person asks of a character's picture into plain English for an image model. Keep every "
                                          "trait and colour; leave out what is not about how the character looks. Answer with one or two sentences, nothing else."},
            {"role": "user", "content": f"Character: {char.get('prompt') or char.get('bio') or char['name']}\n\nAsked: {words}"}], 260)) or words
    prompt = f"Full-length portrait of @{char['name']}, {PLAIN}." + (f" {words.rstrip('.')}. This goes before any other description of the character." if words else "")
    return {"project": char["project_id"], "body": {"prompt": prompt, "name": char["name"][:80], "aspect": "2:3", "consistent": bool(char.get("canonical_asset_id"))}, "name": char["name"]}


# ---------------------------------------------------------------- a picture or a poster of a text

def first_words(text: str) -> str:
    """What a picture without a title is kept as: how its text begins."""
    line = next((row.strip() for row in plain(text).splitlines() if row.strip()), "")
    line = line if len(line) <= 60 else line[:60].rsplit(" ", 1)[0] + "…"
    return line[:1].upper() + line[1:]


def picture_prompt(text: str, title: str, direction: str, poster: bool, chat: Optional[Callable[..., str]] = None) -> str:
    kind = "film poster" if poster else "illustration"
    space = " Leave calm space in the lower third for a title that is added later." if poster else ""
    said = image_prompts.clean(_said(chat, [
        {"role": "system", "content": f"You choose the one image that makes someone want to read a text and write it as the prompt of a {kind} for an image model: "
                                      "subject, what it does, place, light, palette, framing. Describe the people as the text does. Plain English, 60 to 130 words, one "
                                      "paragraph, no names, no text in the picture. What the person asks goes before anything else."},
        {"role": "user", "content": (f"The person asks: {direction}\n\n" if direction else "") + f"Title: {title}\n\n{plain(text)[:9000]}"}], 420))
    if said:
        return f"{said} {NO_TEXT}{space}"
    seen = " ".join(moments(text, 2)) or plain(text)[:500]
    return (f"{'Film poster, vertical, one strong image' if poster else 'Illustration of one moment'}. {seen[:700]}" + (f" {direction.strip().rstrip('.')}." if direction else "") + f" {NO_TEXT}{space}")


def picture_job(store: Store, studio: Any, job: dict[str, Any], params: dict[str, Any], progress: Callable[..., None]) -> dict[str, Any]:
    """Make the picture, wait for it and set the title when it is a poster."""
    made = studio.generate(params["project"], {"prompt": params["prompt"], "aspect": params["aspect"], "seed": params.get("seed"), "count": 1})
    until = time.monotonic() + 3600
    while (now := studio.job(made["id"]))["state"] in ("queued", "waiting_gpu", "running"):
        if hasattr(progress, "check_cancel"):
            try:
                progress.check_cancel()
            except BaseException:
                studio.cancel(made["id"])
                raise
        if time.monotonic() > until:
            studio.cancel(made["id"])
            raise engine.EngineError("too_long", "the picture took more than an hour")
        progress(0.05 + 0.85 * float(now.get("progress") or 0), "drawing")
        time.sleep(0.4)
    if now["state"] != "done":
        raise engine.EngineError("picture_failed", str(now.get("message") or "the picture could not be made"))
    outputs = now.get("outputs") or {}
    picture = (outputs.get("asset_ids") or [outputs.get("asset_id")])[0]
    if not params.get("title"):
        store.update_asset(picture, name=params["name"][:80])
        return {"asset_ids": [picture], "prompt": params["prompt"]}
    progress(0.94, "setting the title")
    fields = {k: v for k, v in {"image": picture, "title": params["title"], "tagline": params.get("tagline")}.items() if v}
    poster = engine.render_design(store, params["project"], "teaser_poster", fields, params.get("look") or "classic")
    store.update_asset(poster["id"], name=params["title"][:80])
    return {"asset_ids": [poster["id"], picture], "prompt": params["prompt"]}


# ---------------------------------------------------------------- the trailer of a text

def seconds_in(direction: str, default: float = 35.0) -> float:
    found = re.search(r"(\d{1,3})\s*(?:s\b|seg\w*|sec\w*)", direction or "", re.I)
    minutes = re.search(r"(\d)\s*(?:min\w*)", direction or "", re.I)
    return max(12.0, min(120.0, float(found.group(1)) if found else 60.0 * float(minutes.group(1)) if minutes else default))


def trailer_script(text: str, title: str, seconds: float, direction: str, language: str, chat: Optional[Callable[..., str]] = None) -> dict[str, Any]:
    lang, shots = shorts.LANGUAGE_NAMES.get(language, language), max(3, min(9, round(seconds / 4.8)))
    said = _said(chat, [
        {"role": "system", "content": "You write trailers for books and films. You answer with one JSON object and nothing else."},
        {"role": "user", "content": (f"The person asks: {direction}\n" if direction else "") + f"Trailer of «{title}», {int(seconds)} seconds, narrated in {lang}, exactly {shots} shots.\n"
         "Use only what the text says. Open with the sentence that hooks, raise the stakes and stop before the ending: never tell it. Few words per shot (4 to 12), said aloud.\n"
         f"For every shot give \"text\" (the line, in {lang}) and \"visual\" (an English prompt for an image model: one filmable moment, with the same description of each recurring "
         "person every time, place, light; no text in the picture).\n"
         f'Answer as {{"title": "…", "description": "…", "segments": [{{"text": "…", "visual": "…"}}]}}\n\n{plain(text)[:12000]}'}], 1800)
    if said:
        try:
            return {**shorts.parse_script_reply(said), "title": title}
        except shorts.ShortError:
            pass
    look = f" {direction.strip().rstrip('.')}." if direction else ""
    return {"title": title, "segments": [{"text": s, "visual": f"Film still. {s}{look}"[:400]} for s in moments(text, shots)]}


def trailer(text: str, title: str, direction: str, language: str, seconds: Optional[float] = None, chat: Optional[Callable[..., str]] = None) -> dict[str, Any]:
    """The arguments of a narrated short that is a trailer: wide, with music under the voice, and that comes out without a voice
    engine too (the lines are read on the screen)."""
    title, length = title_of(text, title) or "Tráiler", seconds or seconds_in(direction)
    script = trailer_script(text, title, length, direction, language, chat)
    if not script["segments"]:
        raise engine.EngineError("empty_text", "the text has no sentence to show")
    return {"name": (f"{title}, tráiler" if language == "es" else f"{title}, trailer")[:80], "script": script,
            "options": {"title": title, "language": language, "duration_s": length, "voice": {"optional": True},
                        "visuals": {"source": "generate", "shot_s": 4.0, "look": "cinematic film still, 35mm, dramatic natural light, shallow depth of field, consistent characters"},
                        "music": {"mode": "compose", "optional": True, "tags": "cinematic trailer, low strings, slow build, deep percussion, tense, no vocals"},
                        "captions": {"style": "bold", "max_words": 6}, "timeline": {"aspects": ["16:9"], "transitions": "crossfade", "qualities": ["final"]}}}
