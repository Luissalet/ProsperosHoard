"""The four operations other Hoard apps call on Prospero through the family hub, as plain functions (the routes are in
`family_api.py`):

- `production_export_lumiere`: writes a production's cut (FCP7 XML + EDL, as `exporters` makes them) into the data folder and asks
  the video editor to open it as a project (`project_from_timeline` through the hub).
- `cast_import_character`: a cast member from a name, a description, a look and reference images, from another app.
- `production_from_storyboard`: a production draft from a list of shots (text, duration, image); it is not queued, because a
  production still needs a song before it can run.
- `voice_tts`: speaks a text and returns the path of the audio file (the existing speech engines and library voices).

Pure logic: no FastAPI here; what the app owns (store, backend, the lookups of `api.py`) comes in as arguments.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Callable, Optional

from . import engine, exporters, productions, voice_engines as ve, voice_lab
from .hoard_link import fam_world
from .ids import new_id
from .store import NotFound, Store
from .util import write_text_atomic

DEFAULT_SHOT_S = 4.0
MAX_SHOTS = 80
SOURCE_PREFIX = "source_ref: "


def _slug(text: str) -> str:
    return re.sub(r"[^\w-]+", "_", text).strip("_")[:60] or "cut"


# ---------------------------------------------------------------- production_export_lumiere

def export_to_lumiere(store: Store, *, production: str, aspect: Optional[str], timeline_id: Optional[str], lookup: exporters.Lookup,
                      resolve_timeline: Callable[..., str], call: Callable[..., dict[str, Any]], local_handoff=None, reuse=False) -> dict[str, Any]:
    """Export a production's cut (or one timeline) to files and hand it to the video editor.

    `resolve_timeline(timeline_id=, production=, aspect=)` is the app's own rule for which timeline a production means;
    `call(app, tool, arguments)` is `family.call`. The answer says `ok` and, when the editor took it, `project_id` and `url`;
    when it could not (not running, a folder it may not read) `ok` is false with its reason, and the files are still there."""
    tid = resolve_timeline(timeline_id=timeline_id, production=production, aspect=aspect)
    timeline = store.get_timeline(tid)
    state = productions.load_state(store.data_dir, production) if production else {}
    title = str(state.get("name") or timeline.get("name") or tid)[:100]
    if aspect or timeline.get("aspect"):
        title = f"{title} {aspect or timeline.get('aspect')}".strip()
    folder = store.data_dir / "exports" / "lumiere" / _slug(f"{production or 'timeline'}-{tid}")
    folder.mkdir(parents=True, exist_ok=True)
    base = _slug(title)
    xml_path, edl_path = folder / f"{base}.xml", folder / f"{base}.edl"
    write_text_atomic(xml_path, exporters.to_xmeml(timeline, lookup, title))
    write_text_atomic(edl_path, exporters.to_edl(timeline, lookup, title))
    visual = next((t for t in timeline.get("tracks") or [] if t.get("type") == "visual"), {"clips": []})
    out: dict[str, Any] = {"ok": False, "timeline_id": tid, "clips": len(visual["clips"]), "fps": timeline.get("fps"),
                           "files": {"xml": str(xml_path), "edl": str(edl_path)}}
    payload = {"title": title, "fcpxml_path": str(xml_path)}
    context = {'timeline_id': tid, 'production': production, 'project_id': timeline['project_id'], 'reuse': reuse}
    res = (local_handoff(payload, context)
           if local_handoff else call("lumiere", "project_from_timeline", payload))
    result = res.get("result") if isinstance(res.get("result"), dict) else {}
    if res.get("ok") and result.get("ok", True) and result.get("project_id"):
        out.update(ok=True, project_id=result["project_id"], url=result.get("url"), imported_clips=result.get("clips"),
                   skipped=result.get("skipped") or [])
    else:
        out["error"] = str(res.get("error") or result.get("error") or "the video editor did not take the cut")[:300]
        out["hint"] = ("Activa Montaje en los módulos de Prospero y vuelve a llevar el corte. Los archivos XML y EDL se conservan."
                       if local_handoff else "Open Lumiere's Hoard and try again; if it only reads some folders (LUMIERE_FILE_ROOTS), allow Prospero's data "
                       "folder. The XML and EDL files above can also be opened in it by hand.")
    return out


# ---------------------------------------------------------------- cast_import_character

#: how the apps of the family call the same thing in a character's card
CARD_FIELDS = {
    "name": ("name", "nombre", "title"),
    "look": ("look", "appearance", "aspecto", "apariencia", "physical", "physical_description", "prompt"),
    "description": ("description", "descripcion", "descripción", "summary", "bio", "biography", "biografia", "biografía", "background"),
    "images": ("image", "images", "portrait", "avatar", "canonical_image"),
    "role": ("role", "rol", "papel", "archetype"),
}


def from_card(card: dict[str, Any]) -> dict[str, Any]:
    """The fields of a cast member read from another app's character card (flat, or with its fields one level down)."""
    flat: dict[str, Any] = {}
    for key, value in card.items():
        if isinstance(value, dict):
            for inner, text in value.items():
                flat.setdefault(str(inner).lower(), text)
    flat.update({str(k).lower(): v for k, v in card.items()})

    def plain(value: Any) -> str:
        if isinstance(value, list):
            return ", ".join(plain(v) for v in value if v)
        if isinstance(value, dict):
            return ". ".join(f"{k}: {plain(v)}" for k, v in value.items() if v)
        return str(value or "").strip()

    found = {field: next((flat[k] for k in keys if flat.get(k)), None) for field, keys in CARD_FIELDS.items()}
    images = found.pop("images")
    return {**{k: plain(v) for k, v in found.items()},
            "images": [str(i) for i in (images if isinstance(images, list) else [images]) if isinstance(i, str) and Path(i).is_file()]}


#: what a picture of somebody is made of; the rest of a card (voice, temper) changes without leaving a picture behind
LOOKS = ("look", "clothes", "age")


def looks_of(card: Optional[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """The traits of a card that are seen, as they are at the moment of the story the card is of."""
    traits = (card or {}).get("traits")
    traits = traits if isinstance(traits, dict) else {}
    return {part: values for part in LOOKS if isinstance(traits.get(part), dict) and isinstance(values := traits[part].get("values"), dict) and values}


def _free_name(name: str, at: Any, taken: set[str]) -> str:
    """The same person at another moment, under a name that a prompt can mention apart."""
    label = at.get("label") if isinstance(at, dict) else None
    label = label.get("es") if isinstance(label, dict) else label
    tries = [f"{name[:50]} {str(label)[:28].lower()}"] if label else []
    tries += [f"{name[:70]} {n}" for n in range(2, 200)]
    return next(text for text in tries if text.lower() not in taken)


def import_character(store: Store, backend: Any, *, name: str, description: str, look: str, images: list[str], source_ref: str,
                     project: Optional[str], casting_project: Callable[[], str], card: Optional[dict[str, Any]] = None,
                     element: str = "character") -> dict[str, Any]:
    """A cast member made from what another app knows about it. The same name and `source_ref` again returns the member that
    exists (`existing: true`) instead of failing, so a hub rule that fires twice does no harm. When the card says that they look
    different by now (a later chapter), they are another member beside the first, which stays as it was."""
    role = ""
    looks = looks_of(card)
    from_the_card: list[str] = []
    if card:
        read = from_card(card)
        name, look, description, role = (name or read["name"], look or fam_world.prompt(looks, LOOKS) or read["look"],
                                         description or read["description"], read["role"])
        from_the_card = [] if images else read["images"]
    name = (name or "").strip()
    if not name:
        raise engine.EngineError("name_required", "a character needs a name")
    pid = project or casting_project()
    store.get_project(pid)
    source, moment = fam_world.split_moment(source_ref.strip())
    marker = f"{SOURCE_PREFIX}{source}" if source else ""
    cast = store.list_characters(pid)
    mine = [c for c in cast if marker and marker in (c.get("notes") or "").splitlines()]
    same = next((c for c in mine if not looks or not c["kit"].get("origin") or c["kit"]["origin"].get("looks") == looks), None)
    if same:
        return {"ok": True, "character_id": same["id"], "project_id": pid, "name": same["name"], "existing": True,
                "images": len(same.get("reference_asset_ids") or [])}
    taken = {c["name"].lower() for c in cast}
    if name[:80].lower() in taken:
        if not mine:
            raise engine.EngineError("name_taken", f"this project already has a character called '{name[:80]}'; "
                                                   "give another name or another project")
        name = _free_name(name, (card or {}).get("at"), taken)
    asset_ids: list[str] = []
    left_out = 0
    for raw in [*images, *from_the_card][:12]:
        try:
            path = engine.resolve_import_path(backend, store, raw)
            asset_ids.append(engine.import_asset(store, pid, path, "image")["id"])
        except engine.EngineError:
            if raw in images:
                raise
            left_out += 1            # the card is worth having without the picture its app keeps elsewhere
    fields: dict[str, Any] = {"prompt": (look or description).strip()[:2000] or None, "bio": description.strip()[:2000] or None,
                              "role": role[:80] or None,
                              "notes": marker or None, "reference_asset_ids": asset_ids,
                              "canonical_asset_id": asset_ids[0] if asset_ids else None, "element": element}
    char = store.create_character(pid, name, **{k: v for k, v in fields.items() if v not in (None, [])})
    if source:
        at = (card or {}).get("at")
        store.set_character_kit(char["id"], {**char["kit"], "origin": {"uri": source, "at": at if isinstance(at, dict) else moment or None, "looks": looks}})
    return {"ok": True, "character_id": char["id"], "project_id": pid, "name": char["name"], "existing": False, "images": len(asset_ids),
            "canonical_asset_id": char.get("canonical_asset_id"), **({"images_left_out": left_out} if left_out else {})}


# ---------------------------------------------------------------- production_from_storyboard

def storyboard_spec(shots: list[dict[str, Any]], *, title: str, lead: dict[str, Any], source_ref: str,
                    reuse: dict[int, list[str]]) -> dict[str, Any]:
    """The production spec for a storyboard: one shot per entry, prompts = the text, spans from the durations (when any is given)."""
    if not shots:
        raise engine.EngineError("shots_required", "give at least one shot: {text, duration_s?, image?}")
    if len(shots) > MAX_SHOTS:
        raise engine.EngineError("too_many_shots", f"at most {MAX_SHOTS} shots; split the storyboard")
    timed = any(s.get("duration_s") for s in shots)
    out: list[dict[str, Any]] = []
    cursor = 0.0
    for i, shot in enumerate(shots, 1):
        text = str(shot.get("text") or shot.get("prompt") or "").strip()
        if not text:
            raise engine.EngineError("bad_shot", f"shot {i} needs text")
        item: dict[str, Any] = {"key": str(i), "prompt": text[:2000], "lead": False}
        if reuse.get(i):
            item["reuse_asset_ids"] = reuse[i]
        if timed:
            try:
                length = float(shot.get("duration_s") or DEFAULT_SHOT_S)
            except (TypeError, ValueError):
                raise engine.EngineError("bad_shot", f"shot {i}: duration_s must be a number of seconds") from None
            if not 0.2 <= length <= 600:
                raise engine.EngineError("bad_shot", f"shot {i}: duration_s must be between 0.2 and 600")
            item["start_s"], item["end_s"] = round(cursor, 3), round(cursor + length, 3)
            cursor += length
        out.append(item)
    spec: dict[str, Any] = {"title": title, "lead": lead, "shots": out}
    if source_ref.strip():
        spec["source_ref"] = source_ref.strip()[:300]
    return spec


def production_from_storyboard(store: Store, backend: Any, *, title: str, shots: list[dict[str, Any]], source_ref: str,
                               project: Optional[str], character_id: Optional[str], lead_name: Optional[str], lead_look: Optional[str],
                               song_asset_id: Optional[str], view: Callable[[str], dict[str, Any]]) -> dict[str, Any]:
    title = (title or "").strip()
    if not title:
        raise engine.EngineError("title_required", "a production needs a title")
    if character_id:
        lead = {"character_id": store.get_character(character_id)["id"]}
    else:
        lead = {"name": (lead_name or "Lead").strip()[:80], "look": (lead_look or "the main subject of the storyboard").strip()[:600]}
    if project:
        store.get_project(project)
    pid = project or store.create_project(title[:120], f"Storyboard from another app{': ' + source_ref if source_ref else ''}")["id"]
    reuse: dict[int, list[str]] = {}
    for i, shot in enumerate(shots[:MAX_SHOTS], 1):
        image = str(shot.get("image") or "").strip()
        if not image:
            continue
        try:
            asset = store.get_asset(image)
            reuse[i] = [asset["id"]]
        except NotFound:
            path = engine.resolve_import_path(backend, store, image)
            reuse[i] = [engine.import_asset(store, pid, path, "image")["id"]]
    spec = storyboard_spec(shots, title=title, lead=lead, source_ref=source_ref, reuse=reuse)
    if song_asset_id:
        spec["song"] = {"asset_id": store.get_asset(song_asset_id)["id"]}
    state = productions.create_production(store.data_dir, title, spec, None, project_id=pid)
    productions.adopt_lead(store, state)
    out = {"ok": True, "production": state["slug"], "project_id": pid, "shots": len(spec["shots"]), "queued": False,
           "view": view(state["slug"])}
    if not spec.get("song"):
        out["next"] = ("a draft: add the song (studio_production_song with asset_id, or compose it) and then "
                       "studio_production_continue to run it")
    else:
        out["next"] = "studio_production_continue to run it"
    return out


# ---------------------------------------------------------------- voice_tts

def tts(store: Store, tts_engines, *, text: str, voice: Optional[str], lang: Optional[str],
        engine_id: Optional[str] = None, speed: Optional[float] = None, local_only: bool = False) -> dict[str, Any]:
    """Speak `text` with a library voice (id or name), an engine's own voice id, or the best engine installed; the audio is a WAV file
    in the data folder and `path` says where. `engine_id` picks the engine (a library voice's own engine wins; `unknown_engine` when
    it is not one of ours) and `speed` (0.5..2.0) is passed to the engine."""
    text = (text or "").strip()
    if not text:
        raise engine.EngineError("empty_text", "give the text to speak")
    if len(text) > 20000:
        raise engine.EngineError("text_too_long", "at most 20000 characters per call; split the text")
    spec: dict[str, Any] = {}
    if lang:
        spec["language"] = lang.strip()[:10]
    if speed is not None:
        try:
            spec["speed"] = float(speed)
        except (TypeError, ValueError):
            raise engine.EngineError("bad_speed", "speed is a number from 0.5 to 2.0") from None
        if not 0.5 <= spec["speed"] <= 2.0:
            raise engine.EngineError("bad_speed", "speed is a number from 0.5 to 2.0 (1.0 is normal)")
    wanted_engine = (engine_id or "").strip()
    wanted = (voice or "").strip()
    if wanted:
        library = None
        try:
            library = store.get_studio_voice(wanted)
        except NotFound:
            library = next((v for v in store.list_studio_voices() if v["name"].strip().lower() == wanted.lower()), None)
        if library is not None:
            spec["voice_id"] = library["id"]
        else:
            spec["voice_ref"] = wanted
    from .voice_provider import VERSION

    if "voice_id" not in spec and wanted_engine:
        spec["engine_id"] = wanted_engine
    remote = voice_lab.delegate_speech(store, {**spec, "local_only": local_only}, text)
    if remote is not None:
        return _save_speech(store, remote.wav, remote.engine_id, via=remote.via, version=VERSION)
    tts_engines = tts_engines() if callable(tts_engines) else tts_engines
    if "voice_id" not in spec and wanted_engine:
        try:
            chosen = ve.get_engine(tts_engines, wanted_engine)
        except KeyError:
            chosen = None
        if chosen is None or not chosen.is_installed():
            raise engine.EngineError("unknown_engine", f"'{wanted_engine}' is not an installed speech engine here (Voice > Engines lists them)")
        spec["engine_id"] = chosen.id
    if "voice_id" not in spec and "engine_id" not in spec:
        picked = ve.best_installed_tts(tts_engines)
        if picked is None:
            raise engine.EngineError("tts_not_installed", "no text-to-speech engine is installed (Voice > Engines installs Piper or another)")
        spec["engine_id"] = picked.id
        if spec.get("voice_ref") == "default":
            spec.pop("voice_ref")
    wav, used_engine = voice_lab.synthesize_with_spec(store, tts_engines, {**spec, "local_only": True}, text)
    return _save_speech(store, wav, used_engine, via="prospero", version=VERSION)


def _save_speech(store: Store, wav: bytes, engine_id: str, *, via: str, version: str) -> dict[str, Any]:
    folder = store.data_dir / "exports" / "tts"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{new_id('tts')}.wav"
    path.write_bytes(wav)
    return {"ok": True, "path": str(path.resolve()), "engine_id": engine_id, "bytes": len(wav),
            "via": via, "version": version}
