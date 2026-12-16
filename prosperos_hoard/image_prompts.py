"""Prompt writing for the still-image models: the rewrite behind the "Improve"
button and the reading of a reference picture's look ("draw mine like this").

MOSS-Image reads a whole scene from a paragraph of plain sentences, so its
rewrite asks for one that says where everything stands and how big it is; the
other engines keep the shorter rewrite they always had."""

from __future__ import annotations

import re
from typing import Optional

KIND_WORDS = {
    "image": "a still image (subject, setting, framing, lens, light, colour)",
    "video": "a short video clip (subject, action, camera move, light; one continuous shot)",
    "music": "a song for a music model (genre, tempo, instruments, voice, mood, as comma-separated tags)",
}

SCENE_GUIDE = (
    "Write 130 to 220 words of plain English sentences describing the finished picture as if you were looking at it, in this order: "
    "what kind of picture it is and its framing; the main subject, where it stands in the frame, how big it is and what it wears or "
    "holds; what is behind it, with its position and size next to the subject; the sky or background; the foreground; the light and "
    "where it comes from; the palette with named colours and the accent; the drawing technique. Count the figures exactly and give "
    "each one a distinct shape. Do not add text, logos, borders or interface elements."
)

REWRITE_SYSTEM = ("You rewrite prompts for local image, video and music models. Answer with the improved prompt only, in English, "
                  "one paragraph, no quotes, no preamble.")


def rewrite_messages(text: str, kind: str, cast: str = "", family: str = "", look: str = "",
                     aspect: Optional[str] = None) -> list[dict[str, str]]:
    """The chat that turns a rough request into a prompt. `family` is the
    image model it is for, `look` the style preset already chosen (the
    rewrite follows it instead of inventing another) and `aspect` the
    picture's shape as "9:16"."""
    ask = (f"Improve this prompt for {KIND_WORDS.get(kind, 'an image')}. Keep the idea, add concrete visual detail about the "
           "scene, camera and light.")
    # the marks are named only when the request has them: told about "@Name"
    # in general, small models write that very word into the picture
    marks = list(dict.fromkeys(re.findall(r"@\w+|<image\d+>", text)))
    if marks:
        ask += f" Keep these names and tags exactly as the text writes them: {', '.join(marks)}."
    if kind == "image" and family == "moss":
        ask += " " + SCENE_GUIDE
    if aspect and kind == "image":
        wide, high = (int(n) for n in aspect.split(":"))
        shape = "square" if wide == high else "vertical" if wide < high else "horizontal"
        ask += f" The picture is {shape}, {aspect}: compose for that shape and name no other."
    if look and kind == "image":
        ask += f"\n\nThe picture will be drawn in this style, so describe a scene that suits it and do not contradict it: {look}"
    return [{"role": "system", "content": REWRITE_SYSTEM}, {"role": "user", "content": f"{ask}{cast}\n\n{text}"}]


def look_request(subject: Optional[str] = None) -> str:
    """What the vision model is asked about a reference picture: how it is
    made, never who is in it."""
    ask = ("Study how this picture is made, so that a different picture can be drawn the same way. Look at the framing and camera "
           "height, what occupies the top, the middle and the bottom and how big each thing is next to the others, the depth planes, "
           "the light and where it comes from, the palette with named colours, the line work, the shading and the background painting. "
           "Ignore any text, buttons, counters, borders, watermarks or app interface laid over it. Never name or describe a known "
           "character, person, brand or franchise.")
    subject = (subject or "").strip()
    if subject:
        ask += (f"\n\nNow write the prompt for a new picture that shows this instead, in that same composition, light, palette and "
                f"technique: {subject}")
    else:
        ask += ("\n\nNow write the prompt for a new picture in that same composition, light, palette and technique, with original "
                "figures of your own invention in the place of the ones in the picture.")
    return ask + "\n\n" + SCENE_GUIDE + " Answer with the prompt only, one paragraph, no title and no quotes."


def clean(answer: str) -> str:
    """The prompt alone: without a thinking block, a label, quotes or line breaks."""
    out = re.sub(r"<think>.*?</think>", "", answer or "", flags=re.S)
    out = re.sub(r"^\W*(?:improved |final |new )?prompt\s*(?:\*\*\s*:|:\s*\*\*|:)\s*", "", out.strip(), flags=re.I)
    return re.sub(r"\s+", " ", out).strip().strip('"“”').strip()
