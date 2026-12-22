"""Prospero's side of the Hoard family on HTTP: the shared agent contract (with accountable agents), the four tools other apps call, and the settings route.

`family.install_fastapi` builds `GET /api/agent/tools` and `POST /api/agent/call` from an app's POST routes by calling each endpoint
with its body model alone. Prospero's per-tool routes mix query parameters (`project`, `production`, `job_id`...) with bodies and
include GET tools, so that builder cannot serve them. This module keeps the same contract (same paths, the bearer token in
`<data>/mcp-token`, the same answers) and dispatches in-process: each tool's schema is its query parameters plus its body model, the
description is the docstring of the matching tool in `mcp_server.py`, and a call runs the very endpoint the per-tool route runs.
The per-tool routes `/api/agent/<tool>` are untouched and keep answering (they are the person's way in, with no reason and no
journal); the shared routes are moved to the front of the router so the catch-all routes (`/api/{rest}`, the single-page app) never
swallow them.

The shared routes are `hoard_link.agentkit.make_agent_router` (HoardLink 0.8.2, "accountable agents"): `GET /api/agent/tools`,
`POST /api/agent/call` (a write needs a `reason`, is journalled with its agent and session in `data/agent_journal.jsonl`),
`GET /api/agent/journal`, `POST /api/agent/undo` and the per-agent token routes. The undo, capture and track hooks of each tool,
and which tools are draft-safe, are in `agent_undo.py`; this module builds a `Tool` from every route of the catalogue and attaches
them.

Routes added: `POST /api/agent/production_export_lumiere`, `cast_import_character`, `production_from_storyboard`, `voice_tts`
(the logic is in `family_tools`), `studio_character_art`, `studio_text_picture`, `studio_text_trailer` (in `to_order`) and `GET|PUT /api/family/settings` (`family_settings`).
"""

from __future__ import annotations

import ast
import inspect
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, Optional

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from . import production_dossier, project_brief, project_family
from . import agent_undo, engine, exporters, family_tools, to_order
from .family_settings import FamilySettings, SettingsError
from .hoard_link import family
from .hoard_link.agentkit import AppError, Tool, make_agent_router
from .store import Store

PREFIX = "/api/agent/"
#: the routes of the shared router (catalogue, call, journal, undo, tokens): they are not tools
SHARED = tuple(PREFIX + name for name in ("tools", "call", "journal", "undo", "tokens"))


@dataclass
class Context:
    """What the app lends this module (closures of `create_app`)."""

    store: Store
    backend: Any
    settings: FamilySettings
    agent: Callable[[str, str, Callable[[], Any]], Any]             # records an agent call in the activity view
    error_payload: Callable[[Exception], tuple[int, dict[str, str]]]
    export_lookup: exporters.Lookup
    resolve_timeline: Callable[..., str]
    casting_project: Callable[[], str]
    production_view: Callable[[str], dict[str, Any]]
    mcp_source: Path
    studio: Any = None                                              # queues work and talks to the language model (`AppStudio`)
    generate: Optional[Callable[[str, dict[str, Any]], dict[str, Any]]] = None        # studio_generate_image
    short_create: Optional[Callable[[dict[str, Any]], dict[str, Any]]] = None         # studio_short_create
    enqueue: Optional[Callable[..., dict[str, Any]]] = None


# ---------------------------------------------------------------- bodies of the four tools

class ExportLumiereBody(BaseModel):
    production: str = Field(..., description="The production's slug (studio_productions).")
    aspect: Optional[str] = Field(None, description="Which cut when a production has several (16:9, 9:16...); default the first.")
    timeline_id: Optional[str] = Field(None, description="A timeline id instead of a production's cut.")
    reuse: bool = Field(False, description="Reopen the existing edit if the latest transfer is the same cut.")


class CastImportBody(BaseModel):
    name: str = ""
    card: Optional[dict[str, Any]] = Field(None, description="The character as another app exports it; the fields given apart win over it.")
    description: str = ""
    look: str = ""
    images: list[str] = Field(default_factory=list, description="Reference image paths (inside the folders Prospero may import from); the first is the canonical one.")
    source_ref: str = Field("", description="hoard://... of the thing it comes from; the same name and ref again returns the same member.")
    project: Optional[str] = Field(None, description="Cast it into this project (default: the 'Casting' project).")
    element: Literal["character", "location", "prop"] = Field("character", description="A person, a place or an object of the cast.")


class StoryboardShot(BaseModel):
    text: str
    duration_s: Optional[float] = None
    image: Optional[str] = Field(None, description="An existing asset id, or an image path Prospero may import from; the shot reuses it instead of generating.")


class StoryboardBody(BaseModel):
    title: str
    shots: list[StoryboardShot]
    source_ref: str = ""
    project: Optional[str] = None
    character_id: Optional[str] = Field(None, description="The production's lead from the cast (shots do not show the lead unless you say so later).")
    lead_name: Optional[str] = None
    lead_look: Optional[str] = None
    song_asset_id: Optional[str] = Field(None, description="An existing song for the cut; without one the draft waits for it.")


class PublishProjectBody(BaseModel):
    project: str


class ReferenceProjectBody(BaseModel):
    name: str
    source_uri: str
    brief: str = ""


class DossierImportBody(BaseModel):
    dossier_json: str = Field(..., description="The complete hoard.production-dossier/1 document encoded as JSON.")
    reference_files: dict[str, str] = Field(default_factory=dict, description="Image id to importable local path for approved references.")


class DossierDiscardBody(BaseModel):
    project: str = Field(..., description="Project id from the handoff result.")
    production: str = Field(..., description="Production slug from the handoff result.")
    receipt: str = Field(..., description="The undo_receipt returned by the handoff.")


class CharacterArtBody(BaseModel):
    character_id: str
    direction: str = Field("", max_length=2000)
    seed: Optional[int] = None


class TextPictureBody(BaseModel):
    text: str = Field(..., max_length=400_000)
    title: str = Field("", max_length=200)
    direction: str = Field("", max_length=2000)
    poster: Optional[bool] = None
    project: Optional[str] = None
    seed: Optional[int] = None


class TextTrailerBody(BaseModel):
    text: str = Field(..., max_length=400_000)
    title: str = Field("", max_length=200)
    direction: str = Field("", max_length=2000)
    seconds: Optional[float] = Field(None, ge=12, le=120)
    language: str = "es"
    project: Optional[str] = None


class TtsBody(BaseModel):
    text: str
    voice: Optional[str] = Field(None, description="A library voice (id or name) or an engine's own voice id; empty = the best installed engine.")
    lang: Optional[str] = None
    engine: Optional[str] = Field(None, description="A speech engine id such as piper; a library voice's own engine wins. 400 unknown_engine when it is not installed here.")
    speed: Optional[float] = Field(None, description="0.5 to 2.0; 1.0 is normal.")
    local_only: bool = Field(False, description="Use only the local speech reserve / Usar solo la reserva local.")
    origin: Optional[str] = Field(None, description="Origin of a forwarded synthesis request / Origen de una síntesis delegada.")
    version: Optional[Literal["cyrano.voice/v0"]] = None


# ---------------------------------------------------------------- reading the app's own routes

def _tool_routes(app: FastAPI) -> dict[str, Any]:
    found: dict[str, Any] = {}
    for route in getattr(app.router, "routes", []):
        path = getattr(route, "path", "")
        methods = getattr(route, "methods", None) or set()
        if not path.startswith(PREFIX) or path in SHARED or not ({"GET", "POST"} & methods):
            continue
        name = path[len(PREFIX):]
        if not name or "/" in name or "{" in name:
            continue
        found[name] = route
    return found


def _params(route: Any) -> tuple[list[Any], Optional[tuple[str, type[BaseModel]]]]:
    """(query parameters, (body parameter name, body model)) of a route, as FastAPI resolved them."""
    dep = route.dependant
    body = None
    for field in dep.body_params:
        model = getattr(field.field_info, "annotation", None)
        if isinstance(model, type) and issubclass(model, BaseModel):
            body = (field.name, model)
            break
    return list(dep.query_params), body


def _annotation(field: Any) -> Any:
    return getattr(field.field_info, "annotation", None) or Any


def _schema(route: Any) -> dict[str, Any]:
    query, body = _params(route)
    props: dict[str, Any] = {}
    required: list[str] = []
    defs: dict[str, Any] = {}
    for q in query:
        schema = TypeAdapter(_annotation(q)).json_schema()
        defs.update(schema.pop("$defs", {}))
        props[q.name] = schema
        if q.required:
            required.append(q.name)
    if body:
        model_schema = body[1].model_json_schema()
        defs.update(model_schema.pop("$defs", {}))
        for key, value in (model_schema.get("properties") or {}).items():
            props.setdefault(key, value)
        required += [r for r in model_schema.get("required", []) if r not in required]
    out: dict[str, Any] = {"type": "object", "properties": props}
    if required:
        out["required"] = required
    if defs:
        out["$defs"] = defs
    return out


def read_only_tools(source: Path) -> set[str]:
    """The tools `mcp_server.py` marks `readOnlyHint=True` (read with `ast`, nothing is imported)."""
    try:
        tree = ast.parse(source.read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            for sub in ast.walk(deco):
                if isinstance(sub, ast.keyword) and sub.arg == "readOnlyHint" and isinstance(sub.value, ast.Constant) and sub.value.value is True:
                    names.add(node.name)
    return names


def tool_texts(source: Path) -> dict[str, str]:
    """The docstring of every `@tool(...)` function of the MCP adapter, read with `ast`. (The shared reader only knows `@mcp.tool`;
    Prospero's adapter wraps it in its own `tool` decorator, so it would find nothing.)"""
    try:
        tree = ast.parse(Path(source).read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return {}
    out = family.descriptions_from_fastmcp_source(str(source))         # also gives "__instructions__"
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for deco in node.decorator_list:
                call = deco.func if isinstance(deco, ast.Call) else deco
                if isinstance(call, ast.Name) and call.id == "tool" and ast.get_docstring(node):
                    out[node.name] = ast.get_docstring(node) or ""
    return out


def catalogue(app: FastAPI, source: Path) -> dict[str, Any]:
    texts = tool_texts(source)
    instructions = texts.pop("__instructions__", "")
    read_only = read_only_tools(source)
    tools = []
    for name, route in sorted(_tool_routes(app).items()):
        doc = texts.get(name) or (inspect.getdoc(route.endpoint) or "").strip() or name.replace("_", " ")
        annotations = {"readOnlyHint": name in read_only or (name not in texts and "GET" in route.methods)}
        if name in agent_undo.DRAFT_SAFE:
            annotations["draftSafeHint"] = True          # creates or edits drafts, never deletes or publishes (the `drafts` token profile)
        tools.append({"name": name, "description": doc, "inputSchema": _schema(route), "annotations": annotations})
    return {"instructions": instructions, "tools": tools, "contract": "shared", "app": "prospero"}


def accountable_tools(entries: list[dict[str, Any]]) -> list[Tool]:
    """The catalogue as `Tool` objects carrying the undo hooks of `agent_undo` (the router needs the hooks, `run` is never used:
    `call_tool` dispatches to the per-tool routes)."""
    def never(_ctx: Any, _args: Any) -> Any:
        raise RuntimeError("Prospero dispatches tool calls to its per-tool routes")

    return [Tool(e["name"], e["description"], e["inputSchema"], e["annotations"], never, **agent_undo.HOOKS.get(e["name"], {}))
            for e in entries]


class UnknownTool(LookupError):
    pass


async def call_tool(app: FastAPI, ctx: Context, name: str, args: dict[str, Any]) -> Any:
    route = _tool_routes(app).get(name)
    if route is None:
        raise UnknownTool(name)
    query, body = _params(route)
    kwargs: dict[str, Any] = {}
    rest = dict(args)
    for q in query:
        if q.name in rest:
            value = rest.pop(q.name)
            if value is not None:
                kwargs[q.name] = TypeAdapter(_annotation(q)).validate_python(value)
        elif q.required:
            raise engine.EngineError("missing_argument", f"{name} needs '{q.name}'")
    if body:
        known = set(body[1].model_fields)
        unknown = sorted(set(rest) - known)
        if unknown:
            raise engine.EngineError("unknown_argument", f"{name} has no argument {', '.join(unknown)}; it takes: "
                                                         + ", ".join(sorted(known | {q.name for q in query})))
        kwargs[body[0]] = body[1].model_validate(rest)
    elif rest:
        raise engine.EngineError("unknown_argument", f"{name} has no argument {', '.join(sorted(rest))}; it takes: "
                                                     + (", ".join(q.name for q in query) or "nothing"))
    if inspect.iscoroutinefunction(route.endpoint):
        return await route.endpoint(**kwargs)
    return await run_in_threadpool(route.endpoint, **kwargs)     # the per-tool routes are plain functions: off the event loop, as FastAPI runs them


# ---------------------------------------------------------------- install

def install(app: FastAPI, ctx: Context, app_id: str = "prospero") -> None:
    """Add the four tool routes and the settings route, join the family (id, token, agent-call events) and put the shared
    contract in front of every catch-all. Call it before the catch-all routes are added; it does not matter that the other
    per-tool routes exist already (they are read when a request comes)."""
    store = ctx.store
    app.state.family_context = ctx

    # ----- the production tools
    @app.post(PREFIX + "production_export_lumiere")
    def agent_export_lumiere(body: ExportLumiereBody):
        def run():
            return family_tools.export_to_lumiere(
                store, production=body.production, aspect=body.aspect, timeline_id=body.timeline_id, lookup=ctx.export_lookup,
                resolve_timeline=ctx.resolve_timeline, call=lambda *a, **k: family.call(*a, **k),
                local_handoff=getattr(app.state, 'editing_handoff', None), reuse=body.reuse)
        return ctx.agent("production_export_lumiere", body.production[:80], run)

    @app.post(PREFIX + "cast_import_character")
    def agent_cast_import(body: CastImportBody):
        def run():
            return family_tools.import_character(
                store, ctx.backend, name=body.name, description=body.description, look=body.look, images=body.images,
                source_ref=body.source_ref, project=body.project, casting_project=ctx.casting_project, card=body.card, element=body.element)
        return ctx.agent("cast_import_character", (body.name or str((body.card or {}).get("name") or ""))[:80], run)

    @app.post(PREFIX + "production_from_storyboard")
    def agent_from_storyboard(body: StoryboardBody):
        def run():
            return family_tools.production_from_storyboard(
                store, ctx.backend, title=body.title, shots=[s.model_dump() for s in body.shots], source_ref=body.source_ref,
                project=body.project, character_id=body.character_id, lead_name=body.lead_name, lead_look=body.lead_look,
                song_asset_id=body.song_asset_id, view=ctx.production_view)
        return ctx.agent("production_from_storyboard", body.title[:80], run)

    # ----- pictures, posters and trailers made to order (to_order.py)
    def project_of(project: Optional[str], title: str) -> str:
        if project:
            return store.get_project(project)["id"]
        name = (title or "Encargos")[:120]
        known = next((p for p in store.list_projects(name, 20)["items"] if p["name"] == name), None)
        return (known or store.create_project(name, "Made for another app"))["id"]

    @app.post(PREFIX + "studio_character_art")
    def agent_character_art(body: CharacterArtBody):
        def run():
            asked = to_order.character_request(store, body.character_id, body.direction, ctx.studio.chat)
            made = ctx.generate(asked["project"], {**asked["body"], "seed": body.seed})
            return {"ok": True, "job": engine.job_view(made["job"]), "project_id": asked["project"], "final_prompt": made["final_prompt"]}
        return ctx.agent("studio_character_art", body.character_id, run)

    @app.post(PREFIX + "studio_text_picture")
    def agent_text_picture(body: TextPictureBody):
        def run():
            poster = body.poster if body.poster is not None else bool(to_order.POSTER.search(body.direction))
            title = to_order.title_of(body.text, body.title)
            if not (body.text.strip() or title):
                raise engine.EngineError("empty_text", "give the text to draw, or a title")
            project = project_of(body.project, title)
            params = {"project": project, "prompt": to_order.picture_prompt(body.text, title, body.direction, poster, ctx.studio.chat), "seed": body.seed,
                      "aspect": "2:3" if poster else "3:2", "title": title if poster else "", "name": title or to_order.first_words(body.text) or "Imagen"}
            job = ctx.enqueue(to_order.JOB, "cpu", params, project_id=project)
            return {"ok": True, "job": engine.job_view(job), "project_id": project, "poster": poster, "prompt": params["prompt"]}
        return ctx.agent("studio_text_picture", (body.title or body.text)[:80], run)

    @app.post(PREFIX + "studio_text_trailer")
    def agent_text_trailer(body: TextTrailerBody):
        def run():
            language = body.language.strip().lower()[:2] or "es"
            asked = to_order.trailer(body.text, body.title, body.direction, language, body.seconds, ctx.studio.chat)
            made = ctx.short_create({**asked, "project": project_of(body.project, asked["options"]["title"])})
            return {"ok": True, "production": made["production"]["slug"], "job": made["job"], "lines": [s["text"] for s in asked["script"]["segments"]]}
        return ctx.agent("studio_text_trailer", (body.title or body.text)[:80], run)

    @app.post(PREFIX + "production_receive_dossier")
    def agent_receive_dossier(body: DossierImportBody):
        return ctx.agent("production_receive_dossier", "", lambda: production_dossier.receive(
            store, ctx.backend, body.dossier_json, body.reference_files))

    @app.post(PREFIX + "production_discard_dossier")
    def agent_discard_dossier(body: DossierDiscardBody):
        return ctx.agent("production_discard_dossier", body.production, lambda: production_dossier.discard(
            store, body.project, body.production, body.receipt))

    @app.get(PREFIX + "studio_project_brief")
    def agent_project_brief(project: str, lang: str = "en"):
        return ctx.agent("studio_project_brief", project, lambda: project_brief.build(store, project, lang))

    @app.get(PREFIX + "studio_family_references")
    def agent_family_references(query: str):
        return ctx.agent("studio_family_references", "", lambda: project_family.search(query))

    @app.post(PREFIX + "studio_project_from_reference")
    def agent_project_from_reference(body: ReferenceProjectBody):
        return ctx.agent("studio_project_from_reference", "", lambda: project_family.create(
            store, body.name, body.brief, body.source_uri))

    @app.post(PREFIX + "studio_project_publish")
    def agent_project_publish(body: PublishProjectBody):
        return ctx.agent("studio_project_publish", body.project, lambda: project_family.publish(store, body.project))

    # ----- settings
    @app.get("/api/family/settings")
    def family_settings_get():
        return ctx.settings.all()

    @app.put("/api/family/settings")
    def family_settings_put(body: dict[str, Any]):
        try:
            return ctx.settings.update(body)
        except SettingsError as exc:
            raise engine.EngineError("bad_setting", str(exc)) from None

    install_agent_contract(app, ctx, app_id)


def install_voice_tts(app: FastAPI, store: Store, agent, tts_engines) -> None:
    from .voice_provider import LOCAL_ORIGINS

    @app.post(PREFIX + "voice_tts")
    def agent_voice_tts(body: TtsBody):
        local_only = body.local_only or (body.origin or "").strip().lower() in LOCAL_ORIGINS
        return agent("voice_tts", body.text[:80], lambda: family_tools.tts(
            store, tts_engines, text=body.text, voice=body.voice, lang=body.lang,
            engine_id=body.engine, speed=body.speed, local_only=local_only))


def install_agent_contract(app: FastAPI, ctx, app_id: str = "prospero") -> None:
    data_dir = ctx.store.data_dir
    family.install_fastapi(app, app_id, str(data_dir), contract=False)
    token_path = data_dir / "mcp-token"

    def token() -> str:
        try:
            return token_path.read_text(encoding="utf-8").strip()
        except OSError:
            return ""

    # ----- the shared contract: the catalogue, the call, and (HoardLink 0.8.2) the accountable-agent routes. Every write through
    # /api/agent/call needs a `reason`, is journalled with the agent and session that made it, and a whole session can be undone
    # (POST /api/agent/undo). The web interface calls the operations directly, so it is exempt by construction.
    tools = accountable_tools(catalogue(app, ctx.mcp_source)["tools"])

    async def call_fn(name: str, arguments: dict[str, Any]) -> Any:
        try:
            return await call_tool(app, ctx, name, arguments)
        except UnknownTool:
            raise AppError("unknown_tool", f"unknown tool: {name}", status=404, details={"ok": False, "tools": sorted(_tool_routes(app))}) from None
        except AppError:
            raise
        except ValidationError as exc:
            msg = "; ".join(f"{'.'.join(str(p) for p in e['loc']) or 'input'}: {e['msg']}" for e in exc.errors()[:5])
            raise AppError("invalid_arguments", msg, status=400, details={"ok": False}) from None
        except Exception as exc:  # noqa: BLE001 - the same mapping the per-tool routes use
            status, payload = ctx.error_payload(exc)
            details = {"ok": False}
            if payload.get("job_id"):
                details["job_id"] = payload["job_id"]
            raise AppError(payload["error"], payload["message"], status=status, details=details) from None

    before = len(app.router.routes)
    app.include_router(make_agent_router(
        tools_fn=lambda: catalogue(app, ctx.mcp_source)["tools"], call_fn=call_fn, token_fn=token,
        instructions=lambda: catalogue(app, ctx.mcp_source)["instructions"], app_name="prospero",
        reasons=True, data_dir=data_dir, tools=tools, ctx_fn=lambda: ctx))
    routes = app.router.routes
    ours = routes[before:]
    del routes[before:]
    routes[0:0] = ours
