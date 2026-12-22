"""Proposals of the studio: takes, cuts and lines of a script that an agent changes, kept apart until the person decides.

One store for both modules (``<data>/proposals.db``) and one type of thing, ``production``: a montage (``prj_...``), read as
a :mod:`cut_document`, or a production made from a script or a shot list, read as its lines.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
from pathlib import Path
from typing import Any, Iterator, Optional
from urllib.parse import quote

from . import cut_document
from .hoard_link import fam_proposals
from .hoard_link.agentkit import AppError
from .studio_response import scoped_json

MISSING = fam_proposals.MISSING
#: during a rehearsal: which shot each title and sound hung on, and when, the last time the montage was read
_hung: contextvars.ContextVar[Optional[dict[str, dict[str, tuple]]]] = contextvars.ContextVar("prospero_hung", default=None)
#: montage tools that only change the timeline document
MONTAGE = frozenset({"timeline_edit", "timeline_apply_text", "text_cut", "cut_proposals", "multicam_switch", "timeline_text", "project_get",
                     "timeline_transcript", "montage_shots", "montage_shot_replace", "clip_freeze"})
#: tables a rehearsed montage tool may write: the document, and the traces every edit leaves
MONTAGE_TABLES = ("projects", "history", "edit_receipts", "project_versions", "montages")
#: production tools that only change what the production says
SCRIPT = frozenset({"studio_production_script", "studio_director", "studio_production_shots", "studio_production"})
SHOT_FIELDS = ("prompt", "motion_prompt", "clip", "lead", "section")
FILM_FIELDS = ("text", "visual", "action", "framing", "move", "animate", "seconds", "sounds", "motion", "quiet", "still", "clip", "layers")


def is_montage(ident: str) -> bool:
    return ident.startswith("prj_")


class Branch:
    """What the proposal functions work on: the studio's modules, started when they are needed."""

    def __init__(self, studio):
        self.studio = studio
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self._read: dict[str, dict[str, Any]] = {}      # the montages as they were last read, to name what goes out of them

    def app(self, module: str):
        found = self.studio.modules[module]
        if found.phase != "on":
            if self.loop is None:
                raise AppError("unavailable", f"{module} is not running.")
            asyncio.run_coroutine_threadsafe(found.wake(), self.loop).result(60)
        return found.app

    @property
    def montage(self):
        return self.app("editing").state.services

    @property
    def store(self):
        return self.app("generation").state.store

    @property
    def root(self) -> Path:
        return self.studio.root

    # ------------------------------------------------------------------ rehearsal
    @contextlib.contextmanager
    def rehearsal(self) -> Iterator[Any]:
        """Everything a rehearsed tool may write, taken back at the end: the montage database and the production files."""
        from . import productions
        from .editing.hoard_link import family as montage_family

        token = _hung.set({})
        try:
            with productions.rehearsal(), montage_family.muted(), contextlib.ExitStack() as stack:
                conn = None
                if self.studio.modules["editing"].phase == "on":
                    conn = stack.enter_context(self.montage.db.transaction())
                yield conn
        finally:
            _hung.reset(token)

    # ------------------------------------------------------------------ montage
    def _remember(self, ident: str, doc: dict[str, Any]) -> dict[str, Any]:
        if not fam_proposals.rehearsing():
            self._read = {**dict(list(self._read.items())[-15:]), ident: doc}
        return doc

    def load_montage(self, ident: str) -> Optional[dict[str, Any]]:
        from .editing import projects
        from .editing.errors import NotFound

        try:
            row = projects._row(self.montage, ident)
        except NotFound:
            return None
        p = projects.load(json.loads(row["doc"]))
        doc = {"name": row["name"], **cut_document.relative(p)}
        seen = _hung.get()
        self._remember(ident, doc)
        if seen is not None:
            # A tool that moves the shots under a title without touching the title has not moved the title: it goes on
            # hanging on its shot. Otherwise every cut would bring along changes nobody asked for.
            starts = {c.id: c.start for t in p.tracks for c in t.clips}
            cut_document.hang(doc, starts, seen.get(ident) or {})
            seen[ident] = {k: (on, starts[k]) for k, on in cut_document.hung(doc).items()}
        return doc

    def apply_montage(self, ref, value: Any) -> None:
        from .editing import projects
        from .editing.errors import LumiereError
        from .editing.timeline import validate

        svc = self.montage
        if ref.parts == ("name",):
            projects.rename(svc, ref.id, str(value))
            return
        with svc.db.transaction() as conn:
            was, rev = projects.snapshot(svc, ref.id)
            doc = cut_document.relative(was)
            if ref.op == "insert" and len(ref.parts) == 4:      # a clip that changes track leaves the one it was on
                for track in doc["tracks"]:
                    track["clips"] = [c for c in track["clips"] if str(c["id"]) != ref.parts[3]]
            take = ref.parts[3] if len(ref.parts) == 4 and ref.parts[2] == "clips" else ""
            memory = f"proposals.hung.{ref.id}.{take}"
            if take and ref.op == "delete":
                svc.db.set_setting(memory, json.dumps({k: v for k, v in cut_document.hung(doc).items() if v[0] == take}))
            elif take and ref.op == "insert":               # a shot that comes back takes what hung on it with it
                back = json.loads(svc.db.get_setting(memory) or "{}")
                for track in doc["tracks"]:
                    for clip in track["clips"]:
                        clip["on"] = back.get(clip["id"], clip["on"]) if "on" in clip else None
                        if clip["on"] is None:
                            del clip["on"]
            cut_document.put(doc, ref.parts, ref.op, value, ref.after)
            new = cut_document.absolute(doc, was)
            look = projects.media_lookup(svc)
            known = {i["message"] for i in validate(was, look) if i["level"] == "error"}
            broken = [i["message"] for i in validate(new, look) if i["level"] == "error" and i["message"] not in known]
            if broken:
                raise LumiereError(broken[0])
            label = str((ref.change or {}).get("label") or "") or "Cambio propuesto"
            projects.save(svc, ref.id, new, label, "proposal", rev, _conn=conn)

    # ------------------------------------------------------------------ script
    def load_script(self, ident: str) -> Optional[dict[str, Any]]:
        from . import director, productions, shorts
        from .store import NotFound

        try:
            state = productions.load_state(self.root, ident)
        except (NotFound, productions.ProductionError):
            return None
        if productions.is_legacy(state):
            return None
        if director.is_director(state):
            shots = (state["spec"].get("director") or {}).get("shots") or []
            items = ((state.get("done") or {}).get("visuals") or {}).get("items") or {}
            was = {}
            if fam_proposals.rehearsing():      # an edited shot loses its picture until it is made again: that is not another change
                with productions.as_saved():
                    was = (((productions.load_state(self.root, ident).get("done") or {}).get("visuals") or {}).get("items") or {})
            fields = [k for k in FILM_FIELDS if k != "animate" or not director.is_wordless(state)]      # there `motion` says it
            return self._remember(ident, {"lines": [{"id": s["id"], **{k: s.get(k) for k in fields},
                                                     "take": (items.get(s["id"]) or was.get(s["id"]) or {}).get("asset_id")} for s in shots]})
        if shorts.is_short(state):
            script = (state.get("done") or {}).get("script") or (state.get("spec") or {}).get("script") or {}
            return self._remember(ident, {"title": script.get("title") or "", "description": script.get("description") or "",
                                          "lines": [{"id": str(s.get("id") or f"s{n}"), "text": s.get("text") or "", "visual": s.get("visual") or ""}
                                                    for n, s in enumerate(script.get("segments") or [], 1)]})
        frames = ((state.get("done") or {}).get("frames") or {}).get("items") or {}
        return self._remember(ident, {"lines": [{"id": str(s["key"]), **{k: s.get(k) for k in SHOT_FIELDS}, "take": (frames.get(str(s["key"])) or {}).get("best")}
                                                for s in (state.get("spec") or {}).get("shots") or []]})

    def apply_script(self, ref, value: Any) -> Optional[str]:
        from . import director, productions, shorts

        state = productions.load_state(self.root, ref.id)
        parts = ref.parts
        if director.is_director(state):
            return self._apply_film(ref, value)
        if shorts.is_short(state):
            script = (state.get("done") or {}).get("script") or (state.get("spec") or {}).get("script") or {}
            doc = {"title": script.get("title") or "", "description": script.get("description") or "",
                   "lines": [{**s, "id": str(s.get("id") or f"s{n}")} for n, s in enumerate(script.get("segments") or [], 1)]}
            cut_document.put(doc, parts, ref.op, value, ref.after)
            shorts.replace_script(self.root, ref.id, {"title": doc["title"], "description": doc["description"], "hashtags": script.get("hashtags"),
                                                      "segments": [{k: v for k, v in s.items() if v} for s in doc["lines"]]})
            return None
        key, field = parts[1], parts[2] if len(parts) > 2 else ""
        if ref.op == "insert":
            done = productions.update_shots(self.root, ref.id, [{"insert": {**{k: value.get(k) for k in SHOT_FIELDS if value.get(k) is not None},
                                                                            "after": ref.after}}], requeue=False)
            state = productions.load_state(self.root, ref.id)
            keys = [str(s["key"]) for s in state["spec"]["shots"]]
            made = next((str(k) for k in done.get("changed") or [] if str(k) in keys), keys[-1])
            return "lines/" + quote(made, safe="")
        change = {"key": key, "delete": True} if ref.op == "delete" else {"key": key, "best" if field == "take" else "after" if field == cut_document.AFTER else field: value}
        productions.update_shots(self.root, ref.id, [change], requeue=False)
        return None

    def _apply_film(self, ref, value: Any) -> Optional[str]:
        from . import director

        if ref.op == "insert":
            fields = {k: value.get(k) for k in FILM_FIELDS if value.get(k) is not None}
            state = director.update_shots(self.root, ref.id, [{"after": ref.after, **fields}])
            shots = [s["id"] for s in state["spec"]["director"]["shots"]]
            return "lines/" + shots[shots.index(ref.after) + 1 if ref.after in shots else 0]
        if ref.op == "delete":
            change = {"id": ref.parts[1], "delete": True}
        elif ref.parts[2] == cut_document.AFTER:
            order = [s["id"] for s in self.load_script(ref.id)["lines"] if s["id"] != ref.parts[1]]
            change = {"id": ref.parts[1], "move_to": order.index(value) + 1 if value in order else 0}
        else:
            change = {"id": ref.parts[1], ref.parts[2]: value}
        director.update_shots(self.root, ref.id, [change])
        return None

    # ------------------------------------------------------------------ both
    def load(self, ident: str):
        return self.load_montage(ident) if is_montage(ident) else self.load_script(ident)

    def apply(self, ref, value: Any):
        return self.apply_montage(ref, value) if is_montage(ref.id) else self.apply_script(ref, value)

    def title(self, ident: str) -> str:
        if is_montage(ident):
            return self.montage.db.one("SELECT name FROM projects WHERE id = ?", (ident,))["name"]
        from . import productions

        return productions.display_name(productions.load_state(self.root, ident))

    def label(self, doc: dict[str, Any], path: str) -> str:
        parts = path.split("/")
        if parts[0] == "tracks" and len(parts) == 4:
            here = [doc, *reversed(self._read.values())]
            doc = next((d for d in here for t in d.get("tracks", []) if t["id"] == parts[1] and any(c["id"] == parts[3] for c in t["clips"])), doc)
        if parts[0] == "lines" and len(parts) > 1 and not any(str(line["id"]) == parts[1] for line in doc["lines"]):
            ids = {str(line["id"]) for line in doc["lines"]}
            doc = next((d for d in reversed(self._read.values()) if ids & {str(x["id"]) for x in d.get("lines", [])}
                        and any(str(x["id"]) == parts[1] for x in d["lines"])), doc)
        return describe(doc, path, self._media_name)

    def _media_name(self, media: str) -> str:
        table = "projects" if media.startswith("prj_") else "media"
        row = self.montage.db.one(f"SELECT name FROM {table} WHERE id = ?", (media,))
        return row["name"] if row else ""

    # ------------------------------------------------------------------ tools
    def call(self, name: str, arguments: dict[str, Any]) -> Any:
        if name in MONTAGE:
            from .editing.agent_tools import call_tool

            return call_tool(self.montage, name, arguments)
        if fam_proposals.rehearsing():
            return self._script_tool(name, arguments)
        module = self.studio.tools.get(name)
        if module == "editing":
            from .editing.agent_tools import call_tool

            return call_tool(self.montage, name, arguments)
        from .family_api import call_tool as call_generation

        native = self.app("generation")
        return asyncio.run_coroutine_threadsafe(call_generation(native, native.state.family_context, name, arguments), self.loop).result(1800)

    def _script_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """The part of a production tool that changes what the production says; making it again waits until it is kept."""
        from . import director, productions, shorts

        slug = str(arguments.get("production") or "")
        if name == "studio_production_script" and arguments.get("script") is not None:
            shorts.replace_script(self.root, slug, arguments["script"])
        elif name == "studio_director" and arguments.get("action") == "edit":
            director.update_shots(self.root, slug, arguments.get("changes"), arguments.get("director"))
        elif name == "studio_production_shots":
            productions.update_shots(self.root, slug, arguments.get("changes") or arguments.get("shots") or [], requeue=False)
        elif name == "studio_director" and arguments.get("action") not in ("get", None):
            raise AppError("unsupported", "Only the shots of a film can be proposed: use action 'edit'.")
        return {"ok": True, "production": slug, **(self.load_script(slug) or {})}

    def marks(self, proposals: "fam_proposals.Proposals", ident: str) -> dict[str, Any]:
        """The waiting changes of a montage on its timeline, and the timeline as it would be with all of them."""
        from .editing import projects

        svc = self.montage
        was, rev = projects.snapshot(svc, ident)
        uri = f"hoard://prospero/production/{ident}"
        rows = [proposals.get(p["id"]) for p in proposals.list(uri=uri)["proposals"]]
        doc, marks, left = cut_document.relative(was), [], []
        for change in (c for p in rows for c in p["changes"] if c["status"] == "pending" and c["op"] != "call"):
            place = cut_document.mark(was, change)
            (marks if place else left).append({**(place or {"change": change["id"]}), "n": change["n"], "proposal": change["id"].rsplit("-", 1)[0],
                                               "label": change["label"], "reason": change["reason"], "before": change["before"], "after": change["after"]})
            with contextlib.suppress(KeyError, StopIteration, LookupError):
                value = change["after"]
                if change.get("anchor") and isinstance(value, str):
                    text = fam_proposals.walk(doc, tuple(change["path"].split("/")))
                    spot = fam_proposals.locate(text, change["anchor"])[0]
                    value = text[:spot[0]] + value + text[spot[1]:] if spot else text
                cut_document.put(doc, tuple(change["path"].split("/")), change["op"], value, (change.get("position") or {}).get("after"))
        coming = {m["clip"]: m["start"] for m in marks if m["does"] == "insert"}
        for m in marks:         # what hangs on a shot that is not there yet goes where that shot would go in
            on = m["after"].get("on") if m["does"] == "insert" and isinstance(m["after"], dict) else None
            if on and on[0] in coming and on[0] != m["clip"]:
                start = coming[on[0]] + int(on[1] or 0)
                m.update(start=start, end=start + m["end"] - m["start"])
        doc.pop("name", None)
        then = cut_document.absolute(doc, was)
        look = projects.media_lookup(svc)
        media = {m: look(m) for m in then.media_ids() | then.sequence_ids()}
        return {"rev": rev, "marks": marks, "elsewhere": left, "doc": then.dump(), "duration_ms": then.duration, "was_ms": was.duration,
                "media": scoped_json({k: v for k, v in media.items() if v}, "editing", self.studio.port),
                "proposals": [{k: v for k, v in p.items() if k != "changes"} for p in rows]}


FIELDS = {"source": "corte", "text": "texto", "speed": "velocidad", "volume_db": "volumen", "transform": "encuadre", "filters": "efectos",
          "transition_in": "transición", "gap": "hueco", "on": "posición", "@after": "orden", "length": "duración", "mute": "sonido",
          "visual": "imagen", "action": "acción", "framing": "plano", "move": "cámara", "prompt": "imagen", "motion_prompt": "movimiento",
          "take": "toma", "clip": "animación", "name": "nombre", "title": "título", "description": "descripción", "captions": "subtítulos",
          "canvas": "formato", "markers": "marcadores", "style": "estilo", "crop": "recorte", "section": "sección", "lead": "protagonista",
          "animate": "animación", "seconds": "duración", "sounds": "sonidos", "motion": "animación", "quiet": "silencio", "still": "imagen", "layers": "capas", "fade_in": "entrada", "fade_out": "salida"}


def describe(doc: dict[str, Any], path: str, media_name=lambda media: "") -> str:
    parts = path.split("/")
    if parts[0] == "lines" and len(parts) > 1:
        at = next((i for i, line in enumerate(doc["lines"], 1) if str(line["id"]) == parts[1]), len(doc["lines"]) + 1)
        return f"Plano {at}" + (f", {FIELDS.get(parts[2], parts[2])}" if len(parts) > 2 else "")
    if parts[0] == "tracks" and len(parts) > 3:
        track = next((t for t in doc["tracks"] if t["id"] == parts[1]), None)
        clip = next((c for c in (track or {}).get("clips", []) if c["id"] == parts[3]), None)
        name = "" if clip is None else (clip.get("text") or "")[:32] if clip["type"] == "text" else clip.get("label") or media_name(clip["source"][0])
        field = FIELDS.get(parts[4], parts[4]) if len(parts) > 4 else ""
        return ", ".join(x for x in (f"«{name}»" if name else "", field) if x) or (track or {}).get("name") or "Clip nuevo"
    return FIELDS.get(parts[0], parts[0]).capitalize()


def build(studio) -> tuple["fam_proposals.Proposals", Branch]:
    branch = Branch(studio)
    proposals = fam_proposals.Proposals(studio.root, app="prospero", ctx=lambda: branch, sandbox=lambda b: b.rehearsal())
    proposals.kind("production", load=lambda b, i: b.load(i), apply=lambda b, ref, value: b.apply(ref, value), title=lambda b, i: b.title(i),
                   label=branch.label, url=lambda i, path: f"/editing/#/p/{i}" if is_montage(i) else f"/generation/#/productions/{i}")

    def touched(name: str, arguments: dict[str, Any], result: Any):
        ident = arguments.get("production") if name in SCRIPT else arguments.get("project")
        ident = ident or arguments.get("project")
        return [f"hoard://prospero/production/{quote(str(ident), safe='')}"] if ident and (name in SCRIPT or is_montage(str(ident))) else []

    proposals.tools((), call=lambda b, name, arguments: b.call(name, arguments), rehearse=MONTAGE | SCRIPT, covers=MONTAGE_TABLES, things=touched)
    return proposals, branch


def install(app, proposals, branch: Branch) -> None:
    """The common routes, and the marks of a montage for its timeline."""
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse

    @app.middleware("http")
    async def remember_loop(request, call_next):
        branch.loop = asyncio.get_running_loop()
        return await call_next(request)

    fam_proposals.install_fastapi(app, proposals)

    @app.get("/api/family/montage-proposals", include_in_schema=False)
    async def montage(project: str):
        if not is_montage(project):
            return JSONResponse({"error": "not_found"}, status_code=404)
        return JSONResponse(await run_in_threadpool(branch.marks, proposals, project), headers={"Cache-Control": "no-store"})
