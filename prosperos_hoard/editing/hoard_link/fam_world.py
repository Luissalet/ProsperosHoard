"""A character, a place or an object that is the same in every app, by **traits** and at a **moment** of the story.

The app that owns it (Writer) says in its row of ``things`` which traits it has and from when (``docs/commons/world.md``)::

    "traits": {"stages": [
        {"at": "start", "label": {"es": "Al principio", "en": "At the start"}, "order": 0, "set": {"look": {"Ojos": "verdes"}}},
        {"at": "wr_3", "label": {"es": "Capítulo 3", "en": "Chapter 3"}, "order": 3, "set": {"look": {"Cicatriz": "en la ceja"}}}]}

Each stage holds only what changes (``None``: it is no longer so). Whatever is made from it keeps the values of the parts it
used and the moment it stood for, so a change of the eyes leaves the portrait behind and not the voice, and a portrait of
chapter 1 is still right for chapter 1 when the scar comes in chapter 3.

This module is the reckoning, with no storage and no network; the Hub keeps the records (``hub/world.py``). Standard
library only.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Iterable, Optional

PARTS = ("look", "clothes", "age", "voice", "temper", "role", "mood", "layout", "other")
PART_LABELS = {
    "look": {"es": "Aspecto", "en": "Look"}, "clothes": {"es": "Ropa", "en": "Clothes"}, "age": {"es": "Edad", "en": "Age"},
    "voice": {"es": "Voz", "en": "Voice"}, "temper": {"es": "Carácter", "en": "Temper"}, "role": {"es": "Papel", "en": "Role"},
    "mood": {"es": "Ambiente", "en": "Mood"}, "layout": {"es": "Distribución", "en": "Layout"}, "other": {"es": "Otros", "en": "Other"},
}
_SEEN = ("look", "clothes", "age", "mood", "layout")
_HEARD = ("voice", "age", "temper")
#: What a result shows of its origin when its app does not say it (``reads`` in the manifest).
READS_BY_TYPE = {"image": _SEEN, "mesh": _SEEN, "print": _SEEN, "video": _SEEN, "design": _SEEN, "voice": _HEARD, "audio": (*_HEARD, "mood")}
START = "start"
MAX_VALUE = 400


def reads_for(type_: Any, declared: Optional[Iterable[Any]] = None) -> list[str]:
    """The parts a result of this type uses: the ones declared, or the usual ones."""
    said = [p for p in dict.fromkeys(declared or ()) if p in PARTS]
    return said or list(READS_BY_TYPE.get(str(type_ or "").split("/")[0], PARTS))


def clean_part_values(raw: Any) -> dict[str, dict[str, Optional[str]]]:
    out: dict[str, dict[str, Optional[str]]] = {}
    for part, values in (raw or {}).items() if isinstance(raw, dict) else ():
        if part not in PARTS or not isinstance(values, dict):
            continue
        kept = {str(k)[:80]: None if v is None else " ".join(str(v).split())[:MAX_VALUE] for k, v in values.items() if str(k).strip() and (v is None or str(v).strip())}
        if kept:
            out[part] = kept
    return out


def clean_stages(traits: Any) -> list[dict[str, Any]]:
    """The stages of a row of ``things``, in story order; ``[]`` when it has none."""
    rows = traits.get("stages") if isinstance(traits, dict) else traits if isinstance(traits, list) else None
    out = []
    for row in rows or ():
        if not isinstance(row, dict) or not str(row.get("at") or "").strip():
            continue
        label = row.get("label")
        if not (isinstance(label, dict) and label.get("es") and label.get("en")):
            label = {"es": str(label or row["at"]), "en": str(label or row["at"])}
        try:
            order = float(row.get("order") or 0)
        except (TypeError, ValueError):
            order = 0.0
        out.append({"at": str(row["at"]), "label": {"es": str(label["es"])[:120], "en": str(label["en"])[:120]}, "order": order, "set": clean_part_values(row.get("set"))})
    out.sort(key=lambda s: s["order"])
    return out


def moment_of(stages: list[dict[str, Any]], at: Any) -> Optional[dict[str, Any]]:
    """``{id, label, order}`` of a moment: a stage's id, or an object the app gave with its own order. ``None`` means the
    latest there is."""
    if isinstance(at, dict):
        known = next((s for s in stages if s["at"] == at.get("id")), None)
        if known:
            return {"id": known["at"], "label": known["label"], "order": known["order"]}
        if at.get("id") and isinstance(at.get("order"), (int, float)):
            return {"id": str(at["id"]), "label": at.get("label") or {"es": str(at["id"]), "en": str(at["id"])}, "order": float(at["order"])}
        return None
    known = next((s for s in stages if at and s["at"] == at), None)
    return {"id": known["at"], "label": known["label"], "order": known["order"]} if known else None


def values_at(stages: list[dict[str, Any]], at: Any = None) -> dict[str, dict[str, str]]:
    """``{part: {trait: value}}`` at a moment (the latest when it is ``None``)."""
    moment = moment_of(stages, at)
    out: dict[str, dict[str, str]] = {}
    for stage in stages:
        if moment is not None and stage["order"] > moment["order"]:
            break
        for part, values in stage["set"].items():
            here = out.setdefault(part, {})
            for trait, value in values.items():
                if value is None:
                    here.pop(trait, None)
                else:
                    here[trait] = value
    return {part: values for part, values in out.items() if values}


def only(values: dict[str, dict[str, str]], reads: Iterable[str]) -> dict[str, dict[str, str]]:
    return {part: dict(values.get(part) or {}) for part in reads if values.get(part)}


def _same(a: Optional[str], b: Optional[str]) -> bool:
    if a is None or b is None:
        return a is b

    def plain(text: str) -> str:
        folded = "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).lower()
        return " ".join(re.findall(r"\w+", folded))
    return plain(a) == plain(b)


def _since(stages: list[dict[str, Any]], part: str, trait: str, limit: Optional[float]) -> Optional[dict[str, Any]]:
    """The last stage, up to ``limit``, that set a trait."""
    for stage in reversed(stages):
        if (limit is None or stage["order"] <= limit) and trait in stage["set"].get(part, {}):
            return stage
    return None


_FEMININE = re.compile(r"^(cicatriz|cicatrice|barba|barbilla|nariz|boca|piel|voz|cara|frente|ceja|oreja|mano|pierna|rodilla|espalda|melena|coleta|trenza|calva|cojera|marca|quemadura|venda|"
                       r"escayola|muleta|protesis|estatura|altura|complexion|constitucion|mandibula|perilla|ropa|chaqueta|capa|camisa|falda|armadura|mascara|corona|bufanda|capucha|"
                       r"gorra|edad|risa|mirada|sonrisa|postura|herida|pluma|cola|garra|ala)s?$")
_MASCULINE = re.compile(r"^(ojo|pelo|cabello|flequillo|bigote|rostro|labio|diente|brazo|dedo|hombro|cuello|pie|tatuaje|lunar|piercing|parche|baston|bigote|peinado|color|peso|acento|"
                        r"tono|caracter|humor|oficio|papel|rango|cargo|abrigo|vestido|traje|sombrero|uniforme|zapato|guante|anillo|collar|pendiente|cinturon|pantalon|olor|cuerno|colmillo|"
                        r"aspecto|ambiente|clima)(e?s)?$")
_FEM_PLURAL = re.compile(r"^(gafas|lentes|pecas|arrugas|canas|ojeras|botas|unas|manos|cejas|orejas|piernas|gafas de sol)$")


def _the(trait: str) -> str:
    """«La cicatriz», «Los ojos»; the bare name between quotes when its gender is not known."""
    folded = "".join(c for c in unicodedata.normalize("NFD", trait.lower()) if not unicodedata.combining(c)).strip()
    first = folded.split(" ")[0] if folded else ""
    name = trait[:1].lower() + trait[1:]
    if _FEM_PLURAL.match(folded) or (_FEMININE.match(first) and first.endswith("s") and first not in ("protesis",)):
        return f"Las {name}"
    if _FEMININE.match(first):
        return f"La {name}"
    if _MASCULINE.match(first):
        return f"Los {name}" if first.endswith("s") else f"El {name}"
    return f"«{trait}»"


def _in(label: dict[str, str], lang: str) -> str:
    text = label[lang]
    return text[:1].lower() + text[1:]


def _flat(value: str) -> str:
    """A value inside a sentence: without the capital its field starts with, unless it is a name or an acronym."""
    first = value.split(" ")[0]
    return value[:1].lower() + value[1:] if first[1:].islower() and len(value.split()) > 1 and not value.split()[1][:1].isupper() else value


def sentence(change: dict[str, Any]) -> dict[str, str]:
    """What happened to a trait, in a short sentence."""
    trait, before, now, since = change["trait"], change.get("before"), change.get("now"), change.get("since")
    later = bool(since and since.get("order", 0) > 0)
    the, plural = _the(trait), _the(trait).startswith(("Los ", "Las "))
    since_es = f"{', desde el' if later and since['label']['es'].lower().startswith('cap') else ', en'} {_in(since['label'], 'es')}" if later else ""
    since_en = f", since {_in(since['label'], 'en')}" if later else ""
    if the.startswith("«") and before is None and now and len(now) <= 90:      # «Estado» says little without what it is
        return {"es": f"{trait}: {_flat(now)}{since_es}", "en": f"{trait}: {_flat(now)}{since_en}"}
    if before is None and now is not None:
        if later:
            return {"es": f"{the} {'son posteriores' if plural else 'es posterior'} ({_in(since['label'], 'es')})", "en": f"{trait} comes later ({_in(since['label'], 'en')})"}
        return {"es": f"{the} {'son nuevos' if the.startswith('Los') else 'son nuevas' if plural else 'es nueva' if the.startswith('La ') else 'es nuevo'}: {now}", "en": f"{trait} is new: {now}"}
    if now is None:
        when = {k: f" ({_in(since['label'], k)})" if later else "" for k in ("es", "en")}
        return {"es": f"{the} ya no {'están' if plural else 'está'}{when['es']}", "en": f"{trait} is gone{when['en']}"}
    when = {"es": f" desde el {_in(since['label'], 'es')}" if later and since["label"]["es"].lower().startswith("cap") else f" ({_in(since['label'], 'es')})" if later else "",
            "en": f" since {_in(since['label'], 'en')}" if later else ""}
    if len(before) + len(now) <= 90:
        a, b = _flat(before), _flat(now)
        return {"es": f"{trait}: antes {a}; ahora {b}{',' if when['es'].startswith(' desde') else ''}{when['es']}", "en": f"{trait}: was {a}; now {b}{',' if when['en'] else ''}{when['en']}"}
    return {"es": f"{the} {'han' if plural else 'ha'} cambiado{when['es']}", "en": f"{trait} has changed{when['en']}"}


def differences(stages: list[dict[str, Any]], before: dict[str, dict[str, str]], now: dict[str, dict[str, str]], reads: Iterable[str],
                limit: Optional[float] = None) -> list[dict[str, Any]]:
    """What is not the same between two sets of values, for the parts used."""
    out = []
    for part in reads:
        old, new = before.get(part) or {}, now.get(part) or {}
        for trait in dict.fromkeys((*old, *new)):
            a, b = old.get(trait), new.get(trait)
            if _same(a, b):
                continue
            stage = _since(stages, part, trait, limit)
            change = {"part": part, "trait": trait, "before": a, "now": b,
                      "since": {"at": stage["at"], "label": stage["label"], "order": stage["order"]} if stage else None}
            out.append({**change, "text": sentence(change)})
    return out


def judge(stages: list[dict[str, Any]], used: dict[str, dict[str, str]], reads: Iterable[str], at: Any = None) -> dict[str, Any]:
    """Whether what was made with ``used``, for the moment ``at``, still stands.

    ``{state, why, until}``: ``old`` when the traits it used are other now (``why`` says which); ``until`` when it is right for
    its moment and the story changes them later (``until`` is that moment, with ``why``); else ``ok``."""
    reads = list(reads)
    moment = moment_of(stages, at)
    now = values_at(stages, moment)
    why = differences(stages, used, now, reads, moment["order"] if moment else None)
    if why:
        return {"state": "old", "why": why, "until": None}
    if moment is not None:
        for stage in stages:
            if stage["order"] <= moment["order"]:
                continue
            later = differences(stages, now, values_at(stages, stage["at"]), reads, stage["order"])
            if later:
                return {"state": "until", "why": later, "until": {"at": stage["at"], "label": stage["label"], "order": stage["order"]}}
    return {"state": "ok", "why": [], "until": None}


def stage_changes(stages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each stage with what changes in it, for a list."""
    out, before = [], {}
    for stage in stages:
        now = values_at(stages, stage["at"])
        first = not out
        changes = [] if first else differences(stages, before, now, PARTS, stage["order"])
        out.append({"at": stage["at"], "label": stage["label"], "order": stage["order"], "changes": changes, "values": now})
        before = now
    return out


def prompt(values: dict[str, dict[str, str]], reads: Optional[Iterable[str]] = None) -> str:
    """The values of some parts as one line of text, for a tool that takes a description."""
    return ". ".join(f"{trait}: {value.rstrip('.')}" for part in (reads or PARTS) for trait, value in (values.get(part) or {}).items())


def split_moment(uri: Any) -> tuple[str, str]:
    """``("hoard://writer/character/1", "wr_3")`` of ``hoard://writer/character/1#at:wr_3``."""
    plain, _, locator = str(uri or "").strip().partition("#")
    from urllib.parse import unquote
    locator = unquote(locator)
    return plain, locator[3:].strip() if locator.startswith("at:") else ""


__all__ = ["PARTS", "PART_LABELS", "READS_BY_TYPE", "START", "reads_for", "clean_stages", "moment_of", "values_at", "only", "differences", "judge",
           "stage_changes", "sentence", "prompt", "split_moment"]
