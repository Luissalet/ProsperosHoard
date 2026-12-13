"""Workflow apps: a ComfyUI workflow in API format plus an `app.json` that
names its inputs (text, image, select, number...) and binds each one to a
node and field of the workflow. Importing one makes a custom workflow
(`wf_...`) whose parameter map uses the app's own input names and keeps the
app's labels, types, options and defaults under `spec["app"]`, so the
Generate view shows the app's form and agents fill `template_params`.

A bundle is a folder or zip holding `app.json` and the workflow
(`workflow.api.json`, `workflow_api.json`, `api.json`, `workflow.json` or
the only other JSON file beside it). A zip may hold many apps, one folder
each at any depth: every app is imported on its own and reported with the
nodes and models ComfyUI is missing, so a whole collection can be tried at
once and the ones that cannot run yet say why.

Pure logic plus the workflow files `comfy_driver` writes: no FastAPI here.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Optional

from . import comfy_driver

MAX_APP_BYTES = 256 * 1024
MAX_ZIP_BYTES = 64 * 1024 * 1024
MAX_ZIP_ENTRIES = 5000
MAX_APPS = 200
MAX_INPUTS = 40
WORKFLOW_NAMES = ("workflow.api.json", "workflow_api.json", "api.json", "workflow.json")
BIND_KEYS = ("bind", "binding", "target", "maps_to", "node_field")

IMAGE_TYPES = {"image", "img", "picture", "photo", "reference"}
VIDEO_TYPES = {"video", "clip", "movie"}
AUDIO_TYPES = {"audio", "sound", "voice", "music"}
NUMBER_TYPES = {"number", "int", "integer", "float", "slider", "range", "seed"}
CHOICE_TYPES = {"select", "choice", "combo", "dropdown", "radio", "enum"}
BOOL_TYPES = {"boolean", "bool", "toggle", "checkbox", "switch"}


class AppError(ValueError):
    """An app bundle that cannot be imported (message is actionable)."""


def _slug(text: Any) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", str(text or "").strip().lower()).strip("_")
    if not s or not s[0].isalpha():
        s = f"in_{s}" if s else "input"
    return s[:40].rstrip("_") or "input"


def parse_bind(bind: Any, workflow: dict[str, Any]) -> str:
    """'12.text', '12:text', {"node": "12", "field": "text"} (also node_id or
    id, and input, name, key or widget), ["12", "text"] -> '12.text', checked
    against the workflow."""
    node = field = None
    if isinstance(bind, str):
        m = re.match(r"^\s*([^.:/\s]+)\s*[.:/]\s*([A-Za-z0-9_.\-]+)\s*$", bind)
        if m:
            node, field = m.group(1), m.group(2)
    elif isinstance(bind, (list, tuple)) and len(bind) == 2:
        node, field = bind
    elif isinstance(bind, dict):
        node = next((bind[k] for k in ("node", "node_id", "nodeId", "id") if bind.get(k) is not None), None)
        field = next((bind[k] for k in ("field", "input", "name", "key", "widget", "param") if bind.get(k) is not None), None)
    if node is None or field is None:
        raise AppError(f"cannot read the bind {json.dumps(bind, default=str)[:80]}: use 'node.field' "
                       "or {\"node\": ..., \"field\": ...}")
    node, field = str(node), str(field)
    if node not in workflow:
        raise AppError(f"the bind {node}.{field} names node {node}, which is not in the workflow")
    if field not in (workflow[node].get("inputs") or {}):
        raise AppError(f"node {node} ({workflow[node].get('class_type')}) has no input '{field}'")
    return f"{node}.{field}"


def _inputs_of(app: dict[str, Any]) -> list[dict[str, Any]]:
    raw = next((app[k] for k in ("inputs", "fields", "params", "parameters", "controls")
                if isinstance(app.get(k), (list, dict))), [])
    if isinstance(raw, dict):  # {"prompt": {...}, "image": {...}}
        raw = [{"id": k, **(v if isinstance(v, dict) else {"default": v})} for k, v in raw.items()]
    out = [i for i in raw if isinstance(i, dict)]
    if not out:
        raise AppError("app.json has no inputs (expected an 'inputs' list with a bind for each)")
    if len(out) > MAX_INPUTS:
        raise AppError(f"app.json has {len(out)} inputs; the limit is {MAX_INPUTS}")
    return out


def _bind_of(raw: dict[str, Any]) -> Any:
    for k in BIND_KEYS:
        if raw.get(k) is not None:
            return raw[k]
    if raw.get("node") is not None:
        return {"node": raw["node"], "field": raw.get("field") or raw.get("input") or raw.get("widget")}
    return None


def _options(raw: dict[str, Any]) -> Optional[list[Any]]:
    options = next((raw[k] for k in ("options", "choices", "values", "enum") if isinstance(raw.get(k), list)), None)
    if options is None:
        return None
    out: list[Any] = []
    for o in options[:100]:
        if isinstance(o, dict) and "value" in o:
            out.append({"value": o["value"], "label": str(o.get("label") or o["value"])[:80]})
        elif isinstance(o, (str, int, float)) and not isinstance(o, bool):
            out.append(o)
    return out


def apply_app(workflow: dict[str, Any], spec: dict[str, Any], app: dict[str, Any]) -> dict[str, Any]:
    """`spec` (the proposed map of the imported workflow) rewritten after the
    app: each text, number, select or switch input becomes a parameter named
    after the app's input (or the existing name when the bind is already a
    known one, such as positive_prompt), the first image input is the
    reference image and the next ones `extra_image_nodes`, a video input the
    driving clip and an audio input the audio track. The app's form goes in
    `spec["app"]`."""
    if not isinstance(app, dict):
        raise AppError("app.json must be a JSON object")
    mapping = dict(spec.get("map") or {})
    by_target: dict[str, str] = {}
    for k, v in mapping.items():
        by_target.setdefault(v, k)
    fields: list[dict[str, Any]] = []
    images: list[str] = []
    video = audio = None
    used: set[str] = set()
    for raw in _inputs_of(app):
        target = parse_bind(_bind_of(raw), workflow)
        kind = str(raw.get("type") or raw.get("kind") or "text").strip().lower()
        ident = raw.get("id") or raw.get("key") or raw.get("name") or raw.get("label")
        label = str(raw.get("label") or raw.get("title") or raw.get("name") or raw.get("id") or target)[:80]
        entry: dict[str, Any] = {"label": label, "type": kind, "bind": target}
        hint = next((raw[k] for k in ("description", "help", "placeholder", "hint") if isinstance(raw.get(k), str)), None)
        if hint:
            entry["help"] = hint[:300]
        if raw.get("required") is not None:
            entry["required"] = bool(raw["required"])
        node_id, _, field = target.partition(".")
        current = workflow[node_id]["inputs"].get(field)
        if kind in IMAGE_TYPES:
            images.append(target)
            entry.update(key="reference_asset_id" if len(images) == 1 else f"image_{len(images)}", slot=len(images))
        elif kind in VIDEO_TYPES:
            if video:
                raise AppError("an app can take one video input")
            video = target
            entry["key"] = "driving_asset_id"
        elif kind in AUDIO_TYPES:
            if audio:
                raise AppError("an app can take one audio input")
            audio = target
            entry["key"] = "audio_asset_id"
        else:
            key = by_target.get(target) or _slug(ident)
            if key in used or (key in mapping and mapping[key] != target):
                n = 2
                while f"{key[:36]}_{n}" in mapping or f"{key[:36]}_{n}" in used:
                    n += 1
                key = f"{key[:36]}_{n}"
            mapping[key] = target
            entry["key"] = key
            options = _options(raw)
            if options:
                entry["options"] = options
            for k in ("min", "max", "step"):
                if isinstance(raw.get(k), (int, float)) and not isinstance(raw.get(k), bool):
                    entry[k] = raw[k]
            default = raw.get("default", raw.get("value"))
            if default is None and not isinstance(current, list):
                default = current
            if default is not None and not isinstance(default, (dict, list)):
                entry["default"] = default
        used.add(entry["key"])
        fields.append(entry)
    for t in (*images, video, audio):
        for k in [k for k, v in mapping.items() if t and v == t]:
            mapping.pop(k)
    out = {k: v for k, v in spec.items() if k not in ("extra_image_nodes", "driving_video_node", "audio_node")}
    out["map"] = mapping
    if images:
        out["reference_node"], out["requires_reference"] = images[0], True
        if len(images) > 1:
            out["extra_image_nodes"] = images[1:]
    if video:
        out["driving_video_node"] = video
    if audio:
        out["audio_node"] = audio
    out["app"] = {"id": str(app.get("id") or app.get("slug") or "")[:80],
                  "name": str(app.get("name") or app.get("title") or "")[:80],
                  "section": str(app.get("section") or app.get("category") or app.get("group") or "")[:60],
                  "description": str(app.get("description") or app.get("summary") or "")[:600],
                  "inputs": fields}
    comfy_driver.validate_param_map(workflow, out)
    return out


def _load_json(data: bytes, what: str, limit: int) -> Any:
    if len(data) > limit:
        raise AppError(f"{what} is larger than {limit // 1024} KB")
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AppError(f"{what} is not valid JSON: {exc}") from exc


def _pick_workflow(names: list[str]) -> Optional[str]:
    """The workflow file among the JSON files beside app.json."""
    lower = {n.lower(): n for n in names}
    for wanted in WORKFLOW_NAMES:
        if wanted in lower:
            return lower[wanted]
    rest = [n for n in names if n.lower() != "app.json"]
    return rest[0] if len(rest) == 1 else None


def read_folder(app_json: Path) -> tuple[dict[str, Any], Any]:
    """app.json and its workflow, read from the app's folder."""
    folder = app_json.parent
    names = sorted(p.name for p in folder.glob("*.json") if p.is_file())
    wf_name = _pick_workflow(names)
    if not wf_name:
        raise AppError(f"no workflow beside {app_json.name}: expected one of {', '.join(WORKFLOW_NAMES)}")
    app = _load_json(app_json.read_bytes(), "app.json", MAX_APP_BYTES)
    workflow = _load_json((folder / wf_name).read_bytes(), wf_name, comfy_driver.MAX_WORKFLOW_BYTES)
    return app, workflow


def bundles_in_zip(data: bytes) -> list[dict[str, Any]]:
    """Every app in a zip: [{folder, app, workflow}] or {folder, error}."""
    if len(data) > MAX_ZIP_BYTES:
        raise AppError(f"the zip is larger than {MAX_ZIP_BYTES // (1024 * 1024)} MB")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise AppError(f"not a zip file: {exc}") from exc
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_ZIP_ENTRIES:
        raise AppError(f"the zip has {len(infos)} files; the limit is {MAX_ZIP_ENTRIES}")
    folders: dict[str, dict[str, zipfile.ZipInfo]] = {}
    for info in infos:
        p = PurePosixPath(info.filename.replace("\\", "/"))
        if p.suffix.lower() == ".json" and ".." not in p.parts:
            folders.setdefault(str(p.parent), {})[p.name] = info
    out: list[dict[str, Any]] = []
    for folder, files in sorted(folders.items()):
        app_name = next((n for n in files if n.lower() == "app.json"), None)
        if not app_name:
            continue
        if len(out) >= MAX_APPS:
            raise AppError(f"the zip holds more than {MAX_APPS} apps; split it")
        try:
            wf_name = _pick_workflow(sorted(files))
            if not wf_name:
                raise AppError(f"no workflow beside app.json: expected one of {', '.join(WORKFLOW_NAMES)}")
            for name in (app_name, wf_name):
                if files[name].file_size > comfy_driver.MAX_WORKFLOW_BYTES:
                    raise AppError(f"{name} is larger than {comfy_driver.MAX_WORKFLOW_BYTES // (1024 * 1024)} MB")
            app = _load_json(zf.read(files[app_name]), "app.json", MAX_APP_BYTES)
            workflow = _load_json(zf.read(files[wf_name]), wf_name, comfy_driver.MAX_WORKFLOW_BYTES)
            out.append({"folder": folder, "app": app, "workflow": workflow})
        except AppError as exc:
            out.append({"folder": folder, "error": str(exc)})
    if not out:
        raise AppError("the zip has no app.json")
    return out


def _remove(data_dir: Path, wf_id: str) -> None:
    if comfy_driver.CUSTOM_ID_RE.match(wf_id or ""):
        for suffix in (".json", ".params.json"):
            (Path(data_dir) / "workflows" / f"{wf_id}{suffix}").unlink(missing_ok=True)


def import_app(data_dir: Path, app: Any, workflow: Any, name: Optional[str] = None,
               object_info: Optional[Callable[[], dict[str, Any]]] = None) -> dict[str, Any]:
    """Import one app as a custom workflow with the app's form; nothing is
    left behind when the app does not fit its workflow."""
    if not isinstance(app, dict):
        raise AppError("app.json must be a JSON object")
    title = str(name or app.get("name") or app.get("title") or app.get("id") or "App").strip()[:80] or "App"
    try:
        spec = comfy_driver.import_custom_workflow(data_dir, title, workflow, object_info=object_info)
    except comfy_driver.WorkflowError as exc:
        raise AppError(str(exc)) from exc
    wf_id = spec["template"]
    try:
        wf, stored = comfy_driver.load_template(wf_id, data_dir)
        out = apply_app(wf, stored, app)
    except (AppError, comfy_driver.WorkflowError) as exc:
        _remove(data_dir, wf_id)
        raise AppError(str(exc)) from exc
    out["auto_detected"] = False
    (Path(data_dir) / "workflows" / f"{wf_id}.params.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    out["builtin"] = False
    return out


def import_many(data_dir: Path, bundles: list[dict[str, Any]],
                object_info: Optional[Callable[[], dict[str, Any]]] = None,
                check: Optional[Callable[[str], dict[str, Any]]] = None) -> dict[str, Any]:
    """Import each bundle; `check(wf_id)` (the workflow preflight) says what
    ComfyUI misses for every imported app. Failures are reported, not raised."""
    imported, failed = [], []
    for b in bundles:
        if b.get("error"):
            failed.append({"folder": b.get("folder"), "error": b["error"]})
            continue
        try:
            spec = import_app(data_dir, b["app"], b["workflow"], b.get("name"), object_info)
        except AppError as exc:
            failed.append({"folder": b.get("folder"), "error": str(exc)})
            continue
        item = {"template": spec["template"], "name": spec["name"], "kind": spec.get("kind"),
                "section": spec["app"]["section"], "inputs": [f["key"] for f in spec["app"]["inputs"]],
                "folder": b.get("folder")}
        if check:
            try:
                report = check(spec["template"])
                item.update(ready=report.get("ok"), missing_nodes=report.get("missing_nodes"),
                            missing_models=report.get("missing_models"), copy_text=report.get("copy_text"))
            except Exception as exc:  # noqa: BLE001 - a preflight problem never undoes an import
                item["preflight_error"] = str(exc)[:200]
        imported.append(item)
    ready = sum(1 for i in imported if i.get("ready"))
    return {"imported": imported, "failed": failed, "ready": ready,
            "summary": f"{len(imported)} imported ({ready} ready to run), {len(failed)} failed"}
