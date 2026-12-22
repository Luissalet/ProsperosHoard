"""A film without a narrator: the pictures and the sound tell it.

A director film (director.py) with `director.wordless` on. Each shot carries its own length (`seconds`) and its sounds
(`sounds`, see sound_kit.py), and its `text` says what happens, for whoever reads the script: nobody speaks it. What
changes in the pipeline:

- the times come from the shots, not from a voice; the ambience, the sounds, the music and the silences are mixed here;
- a shot moves in one of four ways (`motion`): `video` (the video model), `still` (the picture and the camera), `poses`
  (stop motion: the other takes of the shot come in on every blow, the camera shakes and dust falls; no model) and
  `layers` (a shot written layer by layer, see layer_shots.py);
- `drawings` is how many different pictures a second has: 24 is smooth, 12 and 8 look like puppets shot by hand;
- the title is a card at the end or at the start;
- `people` are the place, the characters and the things that come back from shot to shot. Those without a picture in the
  project's cast are drawn first, alone, and kept there; every shot that names them in its `cast` is drawn from them.
"""

from __future__ import annotations

import json
import re
from typing import Any, Optional

from . import layer_shots, sound_kit

MAX_SHOTS = 48
LOOK = "film still, rich detail, no text"
MIN_SHOT_S, MAX_SHOT_S, DEFAULT_SHOT_S = 0.4, 15.0, 3.0
MOTIONS = {
    "video": {"es": "Vídeo generado", "en": "Generated video"},
    "still": {"es": "Imagen fija con cámara", "en": "Still picture with camera"},
    "poses": {"es": "Stop-motion entre tomas", "en": "Stop motion between takes"},
    "layers": {"es": "Por capas", "en": "Layer by layer"},
}
DRAWINGS = {24: {"es": "Fluida", "en": "Smooth"}, 12: {"es": "Doce dibujos por segundo", "en": "Twelve drawings a second"},
            8: {"es": "Ocho dibujos por segundo", "en": "Eight drawings a second"}}
TITLES = {"none": {"es": "Sin título", "en": "No title"}, "start": {"es": "Al principio", "en": "At the start"}, "end": {"es": "Al final", "en": "At the end"}}
TITLE_S = 3.5
TITLE_LOOK = {"palette": ["#000000", "#e2d6bc", "#e2d6bc"], "fonts": {"display": "special-elite"}, "case": "none", "background": {"kind": "solid", "grain": 0.0},
              "fx": {"glow": 0.0, "shadow": "none", "rule": False}}
SIZES = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350)}
# how much a blow moves the camera, in pixels at 1080, and whether it brings dust down
BLOWS = {"thud": (9, True), "knock_wall": (12, True), "slam": (8, False), "step_clog": (4, False), "knock_wood": (4, False), "thunder": (7, False),
         "glass_break": (5, False), "splash": (3, False)}
CAMERA = {"push-in": (1.0, 1.07), "pull-back": (1.07, 1.0), "crash-zoom": (1.0, 1.35), "crane-up": (1.06, 1.06), "static": (1.0, 1.0)}


def catalog(lang: str = "es") -> dict[str, Any]:
    name = "en" if lang == "en" else "es"

    def options(table: dict[Any, dict[str, str]]) -> list[dict[str, Any]]:
        return [{"id": k, "name": v[name]} for k, v in table.items()]

    return {"kinds": options(KINDS), "motions": options(MOTIONS), "drawings": options(DRAWINGS), "titles": options(TITLES), "sounds": sound_kit.catalog(lang)}


# ------------------------------------------------------------------ spec

def shot_fields(raw: dict[str, Any], where: str, strict: bool, fail: Any) -> dict[str, Any]:
    """What a shot of a wordless film adds: seconds, sounds, motion, quiet, layers. `fail(message)` gives the exception."""
    seconds = raw.get("seconds", raw.get("duration_s", raw.get("duration", DEFAULT_SHOT_S)))
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not MIN_SHOT_S <= seconds <= MAX_SHOT_S:
        if strict:
            raise fail(f"{where}.seconds goes from {MIN_SHOT_S:g} to {MAX_SHOT_S:g}")
        seconds = min(MAX_SHOT_S, max(MIN_SHOT_S, float(seconds))) if isinstance(seconds, (int, float)) else DEFAULT_SHOT_S
    out: dict[str, Any] = {"seconds": round(float(seconds), 3)}
    raw_sounds = raw.get("sounds") or []
    if strict:
        try:
            out["sounds"] = sound_kit.clean_cues(raw_sounds, f"{where}.sounds", MAX_SHOT_S)
        except sound_kit.SoundKitError as exc:
            raise fail(exc.message) from None
    else:                                        # a language model's list: what it names and we have
        out["sounds"] = []
        for cue in raw_sounds if isinstance(raw_sounds, list) else []:
            try:
                out["sounds"] += sound_kit.clean_cues([cue], f"{where}.sounds", MAX_SHOT_S)
            except sound_kit.SoundKitError:
                continue
        out["sounds"].sort(key=lambda c: c["at"])
    layers = raw.get("layers") or None
    motion = raw.get("motion") or ("layers" if layers else "still" if raw.get("animate") is False else "video")
    if motion not in MOTIONS or (motion == "layers" and not layers):
        if strict:
            raise fail(f"{where}.motion is one of {', '.join(MOTIONS)}" + (" (layers needs the shot's `layers`)" if motion == "layers" else ""))
        motion = "video"
    if motion == "layers":
        try:
            layer_shots.clean({**layers, "duration": out["seconds"]})
        except layer_shots.LayerShotError as exc:
            raise fail(f"{where}.layers: {exc.message}") from None
        out["layers"] = json.loads(json.dumps(layers))
    out["motion"] = motion
    if raw.get("quiet"):
        out["quiet"] = True
    return out


def film_fields(d: dict[str, Any], fail: Any) -> dict[str, Any]:
    """The film's own: drawings a second, ambience and where the title goes."""
    drawings = d.get("drawings", 24)
    if drawings not in DRAWINGS:
        raise fail(f"director.drawings is one of {', '.join(map(str, DRAWINGS))}")
    ambience = d.get("ambience", "room") or "none"
    if ambience != "none" and ambience not in sound_kit.BEDS:
        found = sound_kit.find(str(ambience), beds=True)
        if not found:
            raise fail(f"director.ambience is none or one of {', '.join(sound_kit.BEDS)}")
        ambience = found
    title = d.get("title_card", "end") or "none"
    if title not in TITLES:
        raise fail(f"director.title_card is one of {', '.join(TITLES)}")
    return {"drawings": int(drawings), "ambience": ambience, "title_card": title}


KINDS = {"character": {"es": "Personaje", "en": "Character"}, "location": {"es": "Lugar", "en": "Place"}, "prop": {"es": "Objeto", "en": "Object"}}
MAX_PEOPLE = 4                                    # as many pictures as a shot can be drawn from


def people(raw: Any, strict: bool, fail: Any) -> list[dict[str, str]]:
    """The place and the characters of the film: [{name, kind, look}] (`look` in English, for the image model)."""
    out: list[dict[str, str]] = []
    if raw in (None, ""):
        return out
    if not isinstance(raw, list):
        if strict:
            raise fail("director.people is a list of {name, kind, look}")
        return out
    for i, p in enumerate(raw):
        p = p if isinstance(p, dict) else {}
        name = " ".join(str(p.get("name") or "").split()).lstrip("@")[:60]
        look = " ".join(str(p.get("look") or p.get("prompt") or p.get("description") or "").split())[:500]
        kind = str(p.get("kind") or "character").lower()
        kind = {"place": "location", "set": "location", "object": "prop", "person": "character"}.get(kind, kind)
        if not name or not look or kind not in KINDS:
            if strict:
                raise fail(f"director.people[{i}] needs name, look and a kind ({', '.join(KINDS)})")
            continue
        if name.lower() not in {q["name"].lower() for q in out} and len(out) < MAX_PEOPLE:
            out.append({"name": name, "kind": kind, "look": look})
    return out


def sheet_prompt(person: dict[str, str], style: str) -> str:
    """The picture a place or a character is kept by: alone, whole and in a plain light."""
    alone = {"location": "The whole place in one wide shot at eye level, every corner of it in view. It is empty: no people, no animals.",
             "character": "Alone, full body from head to feet, standing and facing the camera, arms relaxed, on a plain light grey background, soft even light.",
             "prop": "Alone, whole, on a plain light grey background, soft even light."}[person["kind"]]
    return " ".join(p.rstrip(". ") + "." for p in (person["look"], alone, style, "No text, no letters") if p.strip())


def from_story(idea: str, shots: list[dict[str, Any]], language: str, duration_s: float, cast: list[str]) -> dict[str, Any]:
    """A film with no words when no language model answers: the sentences of the story are its shots, the sounds are the
    ones those sentences name, and its place and its main character are drawn from the story itself, so that they stay
    the same from shot to shot. One lone sentence becomes four shots."""
    es = language == "es"
    out: dict[str, Any] = {}
    opening = str(shots[0]["text"])[:300]         # what comes later (a visitor, a storm) must not be in the first pictures
    place, lead = ("El lugar", "Protagonista") if es else ("The place", "Lead")
    if not cast:
        out["people"] = people([
            {"name": place, "kind": "location", "look": f"Only the place where this story happens, before anybody comes in. The story opens like this: {opening}"},
            {"name": lead, "kind": "character", "look": f"Only the main character of this story, with the face, the age and the clothes that suit it. The story opens like this: {opening}"}], False, None)
    here, who = (out["people"][:1], [place, lead]) if not cast else ([], cast[:MAX_PEOPLE])
    if len(shots) == 1:
        beats = (("El lugar, antes de que pase nada.", "The place before anything happens.", "the whole place, nobody in it", "wide", "push-in", bool(here)),
                 (shots[0]["text"], shots[0]["text"], shots[0]["visual"], "medium", "static", False),
                 ("Su cara, de cerca.", "The face, close.", "a close view of the face, eyes wide open, thinking about what to do", "close", "push-in", False),
                 ("Se queda mirando.", "Standing there, looking.", "seen from behind, small in the middle of the place, standing still", "wide", "pull-back", False))
        shots = [{"text": a if es else b, "visual": v, "framing": f, "move": m, "cast": [place] if alone else who} for a, b, v, f, m, alone in beats]
    else:
        shots = [{**s, "cast": who} for s in shots]
    each = min(6.0, max(1.0, float(duration_s) / len(shots)))
    for s in shots:
        heard: dict[str, str] = {}
        for part in re.split(r"[,;:]|\by\b|\band\b", s["text"]):
            sound = None if re.search(r"\b(no|nunca|sin|not|never|without)\b", part.lower()) else sound_kit.find(part)
            if sound and heard.get(sound, "here") == "here":
                heard[sound] = sound_kit.place_in(part)
        s["sounds"] = [{"sound": k, "at": round(each * (n + .5) / (len(heard) + 1), 2), "place": where} for n, (k, where) in enumerate(list(heard.items())[:3])]
        s["seconds"] = each
    bed = sound_kit.find(idea, beds=True)
    return {**out, "shots": shots, **({"ambience": bed} if bed else {})}


def messages(idea: str, lang: str, duration_s: float, n: int, style: str, moves: str, framings: str, cast: list[str]) -> list[dict[str, Any]]:
    """The brief for the language model: a film with no words, shot by shot, with its sounds."""
    effects = ", ".join(sound_kit.EFFECTS)
    user = (
        f"Idea for a short film with no words: {idea}\n"
        f"Exactly {n} shots, about {int(duration_s)} seconds in all. No narrator, no dialogue, no signs or letters: everything is understood "
        "from what is seen and heard. One place, few characters, one clear want, and an ending that turns the story round.\n"
        + (f"Direction for every shot: {style}.\n" if style else "")
        + (f"These already have a picture; name them exactly like this in \"cast\" when they appear: {', '.join(cast)}.\n" if cast else "")
        + f"First give \"people\": the place and the characters or things that come back from shot to shot (at most {MAX_PEOPLE - min(MAX_PEOPLE, len(cast))}"
        + (", besides those" if cast else "") + "), each one {\"name\", \"kind\": \"location\", \"character\" or \"prop\", \"look\": an exact English description for an "
        "image model: material, age, shape, clothes, colours}. Invented ones only: no real person, brand or character of others.\n"
        "For every shot give:\n"
        f"- \"text\": what happens, in {lang}, one short sentence for whoever reads the script;\n"
        "- \"visual\": an English description of the first frame for an image model: who, where in the place, light, composition; it must stand "
        "alone (the model never sees the other shots);\n"
        "- \"action\": in English, what moves during the shot, in one sentence;\n"
        "- \"seconds\": how long it lasts, from 0.8 to 6: short where it surprises, long where we wait;\n"
        "- \"sounds\": what is heard and when, a list of {\"sound\": id, \"at\": seconds from the start of the shot, \"place\": where it comes from}. "
        f"Ids: {effects}. Places: {', '.join(sound_kit.PLACES)}. Leave it empty where silence says more;\n"
        f"- \"framing\": one of {framings};\n- \"move\": the camera move, one of {moves};\n"
        + "- \"cast\": who and what of those is in the shot, by name, the place included (a list, may be empty).\n"
        f"Also give \"title\" (at most 60 characters, in {lang}) and \"ambience\" (one of {', '.join(sound_kit.BEDS)}).\n"
        "Answer with one JSON object only: {\"title\": \"...\", \"ambience\": \"room\", \"people\": [{\"name\": \"...\", \"kind\": \"character\", \"look\": \"...\"}], \"shots\": [{\"text\": \"...\", \"visual\": \"...\", "
        "\"action\": \"...\", \"seconds\": 2.5, \"sounds\": [{\"sound\": \"thud\", \"at\": 0.8, \"place\": \"above\"}], \"framing\": \"wide\", \"move\": \"static\", \"cast\": [\"...\"]}]}"
    )
    return [{"role": "system", "content": "You are a film director who tells stories without words. You answer with one JSON object and nothing else."},
            {"role": "user", "content": user}]


# ------------------------------------------------------------------ time

def times(shots: list[dict[str, Any]], title_card: str) -> tuple[list[dict[str, float]], float]:
    """Each shot's start and end, and the film's length with its title."""
    t = TITLE_S if title_card == "start" else 0.0
    out = []
    for s in shots:
        end = round(t + s.get("seconds", DEFAULT_SHOT_S), 3)
        out.append({"start_s": round(t, 3), "end_s": end})
        t = end
    return out, round(t + (TITLE_S if title_card == "end" else 0.0), 3)


def film_cues(shots: list[dict[str, Any]], timed: list[dict[str, float]]) -> tuple[list[dict[str, Any]], list[tuple[float, float]]]:
    """Every sound on the film's clock, and the stretches that ask for silence."""
    cues, hush = [], []
    for k, (shot, when) in enumerate(zip(shots, timed)):
        for i, cue in enumerate(shot.get("sounds") or []):
            cues.append({**cue, "at": round(when["start_s"] + cue["at"], 4), "seed": cue.get("seed", 100 * k + i)})
        if shot.get("quiet"):
            hush.append((when["start_s"], when["end_s"]))
    return cues, hush


# ---------------------------------------------------------------- pictures

def ken_burns(move: str, i: int) -> dict[str, Any]:
    """The camera of a still shot, from its move."""
    a, b = CAMERA.get(move, (1.0, 1.05))
    pan = {"truck-left": "left", "orbit-left": "left", "whip-pan": "right", "orbit-right": "right", "crane-up": "up"}.get(move, "none")
    return {"zoom_start": a if pan == "none" else 1.08, "zoom_end": b if pan == "none" else 1.08, "pan": pan}


def layer_spec(shot: dict[str, Any], takes: list[str], aspect: str, drawings: int, seed: int) -> dict[str, Any]:
    """The layer shot (layer_shots.py) of a shot that needs no video model. `takes[0]` is the picture in use. In a written one, `still`
    is that picture and `take:2` another."""
    width, height = SIZES.get(aspect, SIZES["16:9"])
    base = {"width": width, "height": height, "fps": 24, "hold": max(1, 24 // drawings), "duration": shot["seconds"], "seed": seed}
    if shot["motion"] == "layers":
        names = {"still": takes[0], **{f"take:{i + 1}": a for i, a in enumerate(takes)}}

        def real(value: Any) -> Any:
            if isinstance(value, dict):
                return {k: (names.get(v, v) if k in ("image", "minus") and isinstance(v, str) else real(v)) for k, v in value.items()}
            return [real(v) for v in value] if isinstance(value, list) else value

        return {**base, **real(shot["layers"]), "duration": shot["seconds"]}
    blows = [(c, *BLOWS[c["sound"]]) for c in shot.get("sounds") or [] if c["sound"] in BLOWS and c["at"] < shot["seconds"]]
    frames = [{"t": 0, "image": takes[0]}]
    others = takes[1:]
    if others and blows:
        for k, (cue, _px, _dust) in enumerate(blows):
            frames += [{"t": cue["at"], "image": others[k % len(others)]}, {"t": round(cue["at"] + .25, 3), "image": takes[0]}]
    elif others:                                  # nothing hits: the takes follow one another, a pose each
        step = shot["seconds"] / len(takes)
        frames += [{"t": round(step * (k + 1), 3), "image": a} for k, a in enumerate(others)]
    a, b = CAMERA.get(shot.get("move") or "static", (1.0, 1.04))
    return {**base, "flicker": .02, "layers": [{"frames": frames, "scale": 1.02}],
            "camera": [{"t": 0, "zoom": a}, {"t": shot["seconds"], "zoom": b, "ease": "linear"}],
            "shake": [{"at": c["at"], "px": px * height / 1080, "decay": .16} for c, px, _ in blows],
            "dust": [{"at": c["at"], "x": width / 2, "y": height * .04, "w": width * .5, "count": 60, "size": 2.4, "gravity": 700, "spread": 40}
                     for c, _, falls in blows if falls]}
