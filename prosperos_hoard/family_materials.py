"""What Prospero holds, shows and hands over to the rest of the family.

Both stores are read directly and read-only, so the answers are the same whether Generación and Montaje are running or
asleep: a list of things never starts a module.
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
from typing import Any, Callable, Optional

from .hoard_link import fam_materials as fm

ASSET_FORMATS = ("image/png", "image/jpeg", "image/webp", "video/mp4", "video/webm", "audio/wav", "audio/mp3")
LABELS = {
    "aspect": {"es": "Formato", "en": "Format"}, "shots": {"es": "Planos", "en": "Shots"},
    "length": {"es": "Duración", "en": "Length"}, "status": {"es": "Estado", "en": "Status"},
    "role": {"es": "Papel", "en": "Role"}, "voice": {"es": "Voz", "en": "Voice"},
    "cast": {"es": "Reparto", "en": "Cast"}, "pieces": {"es": "Recursos", "en": "Assets"},
}
STATUS = {"done": "terminado", "queued": "en cola", "running": "en marcha", "failed": "con un fallo", "cancelled": "parado",
          "awaiting_review": "espera tu revisión", "draft": "borrador"}
IMAGE = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp", "gif": "image/gif"}


def clock(seconds: Any) -> str:
    total = int(round(float(seconds or 0)))
    return f"{total // 60}:{total % 60:02d}"


def plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def srt_time(ms: float) -> str:
    ms = max(0, int(round(ms)))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def to_srt(cues: list[tuple[float, float, str]]) -> str:
    return "".join(f"{n}\n{srt_time(a)} --> {srt_time(b)}\n{text}\n\n" for n, (a, b, text) in enumerate(cues, 1))


def script_lines(state: dict[str, Any]) -> list[dict[str, Any]]:
    """The spoken or written lines of a production, in order, with their times when the voice has been measured."""
    spec, done = state.get("spec") or {}, state.get("done") or {}
    if spec.get("director", {}).get("shots") if isinstance(spec.get("director"), dict) else False:
        times = (done.get("narration") or {}).get("segments") or []
        return [{"id": s["id"], "text": s.get("text") or "", "visual": s.get("visual") or "", **(times[i] if i < len(times) else {})}
                for i, s in enumerate(spec["director"]["shots"])]
    segments = (done.get("script") or {}).get("segments") or (spec.get("script") or {}).get("segments") or spec.get("script_segments") or []
    if segments:
        return [{"id": str(s.get("id") or f"s{i}"), "text": s.get("text") or "", "visual": s.get("visual") or "",
                 **{k: s[k] for k in ("start_s", "end_s") if s.get(k) is not None}} for i, s in enumerate(segments, 1)]
    return [{"id": str(s.get("key")), "text": s.get("prompt") or "", "visual": ""} for s in spec.get("shots") or [] if s.get("prompt")]


def script_markdown(title: str, lines: list[dict[str, Any]]) -> str:
    parts = [f"# {title}"]
    for n, line in enumerate(lines, 1):
        when = f" ({clock(line['start_s'])})" if line.get("start_s") is not None else ""
        parts.append(f"{n}.{when} {line['text']}".strip() + (f"\n\n   *{line['visual']}*" if line["visual"] and line["visual"] != line["text"] else ""))
    return "\n\n".join(parts) + "\n"


class Library:
    def __init__(self, root: Path):
        self.root = Path(root)
        self._states: dict[str, tuple[int, dict[str, Any]]] = {}

    # ------------------------------------------------------------------ reading
    def rows(self, module: str, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        file = self.root / ("prosperos.sqlite3" if module == "generation" else "editing/lumiere.db")
        if not file.is_file():
            return []
        with closing(sqlite3.connect(f"{file.resolve().as_uri()}?mode=ro", uri=True, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            return [dict(r) for r in db.execute(sql, params)]

    def file(self, value: Optional[str]) -> Optional[Path]:
        if not value:
            return None
        path = Path(value)
        path = path if path.is_absolute() else self.root / path
        return path if path.is_file() else None

    def asset(self, asset_id: Optional[str]) -> Optional[dict[str, Any]]:
        rows = self.rows("generation", "SELECT * FROM assets WHERE id=?", (asset_id,)) if asset_id else []
        return rows[0] if rows else None

    def states(self) -> dict[str, dict[str, Any]]:
        """The production states, read again only when their file changes."""
        found = {}
        for file in (self.root / "productions").glob("*/state.json"):
            try:
                stamp = file.stat().st_mtime_ns
                known = self._states.get(file.parent.name)
                if known is None or known[0] != stamp:
                    self._states[file.parent.name] = known = (stamp, json.loads(file.read_text(encoding="utf-8")))
                found[file.parent.name] = known[1]
            except (OSError, ValueError):
                continue
        return found

    def projects(self) -> dict[str, dict[str, Any]]:
        return {r["id"]: r for r in self.rows("generation", "SELECT * FROM projects WHERE deleted_at IS NULL")}

    # ------------------------------------------------------------------ videos
    def cut(self, state: dict[str, Any], kind: str = "") -> Optional[dict[str, Any]]:
        """The asset a production is watched with: its final cut, else its preview, else (``kind`` empty) the animatic."""
        done = state.get("done") or {}
        for info in ((done.get("timeline") or {}).get("timelines") or {}).values():
            renders = info.get("renders") or {}
            row = self.asset(renders.get("final") or renders.get("preview"))
            if row:
                return row
        if not kind:
            for asset_id in ((done.get("animatic") or {}).get("renders") or {}).values():
                row = self.asset(asset_id)
                if row:
                    return row
        return None

    def stills(self, state: dict[str, Any]) -> list[tuple[str, Path]]:
        done = state.get("done") or {}
        out = []
        for key, item in ((done.get("visuals") or {}).get("items") or {}).items():
            out.append((key, item.get("asset_id")))
        for key, item in ((done.get("frames") or {}).get("items") or {}).items():
            out.append((key, item.get("best")))
        found = []
        for key, asset_id in out[:60]:
            row = self.asset(asset_id)
            path = row and (self.file(row["thumb_path"]) or (self.file(row["file_path"]) if row["kind"] == "image" else None))
            if path:
                found.append((key, path))
        return found

    def montage(self, project_id: str) -> Optional[dict[str, Any]]:
        rows = self.rows("editing", "SELECT * FROM projects WHERE id=?", (project_id,))
        return {**rows[0], "doc": json.loads(rows[0]["doc"])} if rows else None

    def montage_clips(self, doc: dict[str, Any], *types: str) -> list[dict[str, Any]]:
        clips = [c for t in doc.get("tracks") or [] if not t.get("hidden") for c in t.get("clips") or [] if (c.get("type") or "media") in types]
        return sorted(clips, key=lambda c: c.get("start") or 0)

    def media(self, ids: list[str]) -> dict[str, dict[str, Any]]:
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        return {r["id"]: r for r in self.rows("editing", f"SELECT * FROM media WHERE id IN ({marks})", tuple(ids))}

    def poster(self, media: Optional[dict[str, Any]]) -> Optional[Path]:
        if not media:
            return None
        drawn = self.root / "editing" / "cache" / media["id"] / "poster.jpg"
        return drawn if drawn.is_file() else self.file(media["path"]) if media["kind"] == "image" else None

    def render(self, project_id: str) -> Optional[dict[str, Any]]:
        for row in self.rows("editing", "SELECT * FROM renders WHERE project_id=? ORDER BY created_ts DESC LIMIT 12", (project_id,)):
            if Path(row["path"]).suffix.lower() == ".mp4" and Path(row["path"]).is_file():
                return row
        return None


def _end(clip: dict[str, Any]) -> float:
    if (clip.get("type") or "media") == "text":
        return clip["start"] + (clip.get("length") or 0)
    return clip["start"] + ((clip.get("src_out") or 0) - (clip.get("src_in") or 0)) / (clip.get("speed") or 1)


def _duration(doc: dict[str, Any]) -> float:
    return max((_end(c) for t in doc.get("tracks") or [] for c in t.get("clips") or []), default=0)


# ---------------------------------------------------------------------- the three functions
def provider(root: Path) -> tuple[Callable, Callable, Callable]:
    lib = Library(root)

    def video_things(q) -> list[dict[str, Any]]:
        out, projects = [], lib.projects()
        for slug, state in lib.states().items():
            if q.id and slug != q.id:
                continue
            owner = projects.get(state.get("project_id"))
            if state.get("project_id") and owner is None:
                continue                                    # its project is in the trash
            from .productions import display_name

            cut, lines = lib.cut(state), script_lines(state)
            spec = state.get("spec") or {}
            form = "explainer" if spec.get("explainer") else "film" if isinstance(spec.get("director"), dict) else "short" if state.get("kind") == "short" else "video"
            out.append(fm.thing(
                "production", slug, display_name(state), updated=state.get("updated_at"), created=state.get("created_at"),
                summary=", ".join(x for x in (plural(len(lines), "plano", "planos") if lines else "", clock(cut["duration_s"]) if cut else "",
                                              STATUS.get(state.get("status"), "")) if x),
                form=form, shots=len(lines), seconds=cut["duration_s"] if cut else None, status=state.get("status"),
                cover=bool(cut or (state.get("done") or {}).get("visuals") or (state.get("done") or {}).get("frames")),
                project=_project(owner), formats=[*(["video/mp4"] if cut else []), "text/markdown", *(["text/srt"] if _timed(lines) else []),
                                                  *(["image/jpeg"] if cut or lib.stills(state) else [])]))
        where, args = ("AND id=?", (q.id,)) if q.id else ("", ())
        for row in lib.rows("editing", f"SELECT * FROM projects WHERE is_template=0 {where} ORDER BY updated_ts DESC LIMIT 500", args):
            doc = json.loads(row["doc"])
            shots, texts, render = lib.montage_clips(doc, "media", "sequence"), lib.montage_clips(doc, "text"), lib.render(row["id"])
            out.append(fm.thing(
                "production", row["id"], row["name"], updated=_when(row["updated_ts"]), created=_when(row["created_ts"]),
                revision="r-" + hashlib.sha256(row["doc"].encode()).hexdigest()[:16],
                summary=f"{plural(len(shots), 'clip', 'clips')}, {clock(_duration(doc) / 1000)}" if shots or texts else "montaje vacío",
                form="montage", shots=len(shots), seconds=_duration(doc) / 1000, status=None, cover=bool(shots),
                formats=[*(["video/mp4"] if render else []), *(["text/srt", "text/markdown"] if texts else []), *(["image/jpeg"] if shots else [])]))
        return out

    def things(q) -> list[dict[str, Any]]:
        kinds = set(q.kinds or ("production", "project", "asset", "character", "space", "timeline", "board"))
        out: list[dict[str, Any]] = []
        projects = lib.projects() if kinds - {"production"} else {}
        limit = q.limit + 1

        def rows(table: str, extra: str = "", order: str = "updated_at") -> list[dict[str, Any]]:
            if q.id:
                return lib.rows("generation", f"SELECT * FROM {table} WHERE id=? {extra}", (q.id,))
            words = [w for w in (q.text or "").split() if w] if table != "assets" else []
            match = "".join(" AND name LIKE ?" for _ in words)
            return lib.rows("generation", f"SELECT * FROM {table} WHERE 1 {extra}{match} ORDER BY {order} DESC LIMIT ?",
                            (*(f"%{w}%" for w in words), limit))

        if "production" in kinds:
            out += video_things(q)
        if "project" in kinds:
            counts = {(r["project_id"], r["kind"]): r["n"] for r in lib.rows(
                "generation", "SELECT project_id, kind, COUNT(*) n FROM assets GROUP BY project_id, kind")}
            for p in rows("projects", "AND deleted_at IS NULL"):
                n = {k: counts.get((p["id"], k), 0) for k in ("image", "video", "audio")}
                out.append(fm.thing("project", p["id"], p["name"], updated=p["updated_at"], created=p["created_at"], summary=", ".join(
                    x for x in (n["image"] and plural(n["image"], "imagen", "imágenes"), n["video"] and plural(n["video"], "vídeo", "vídeos"),
                                n["audio"] and plural(n["audio"], "audio", "audios")) if x) or "sin recursos"))
        if "asset" in kinds:
            for a in rows("assets", "AND kind IN ('image','video','audio')", "created_at"):
                if a["project_id"] not in projects or not lib.file(a["file_path"]):
                    continue
                form = fm.type_of_file(a["file_path"])
                title = a.get("name") or Path(a["file_path"]).stem
                size = f"{a['width']}×{a['height']}" if a["width"] and a["kind"] != "audio" else ""
                out.append(fm.thing("asset", a["id"], title, type=a["kind"], updated=a["created_at"], created=a["created_at"],
                                    summary=", ".join(x for x in (size, clock(a["duration_s"]) if a["duration_s"] else "") if x),
                                    project=_project(projects[a["project_id"]]), formats=[form]))
        if "character" in kinds:
            for c in rows("characters", "AND deleted_at IS NULL"):
                if c["project_id"] in projects:
                    face = lib.asset(c["canonical_asset_id"])
                    out.append(fm.thing("character", c["id"], c["name"], updated=c["updated_at"], created=c["created_at"],
                                        summary=c["role"] or (c["bio"] or "")[:120], project=_project(projects[c["project_id"]]),
                                        **_made_from(c["kit_json"]),
                                        formats=["character/json", *([fm.type_of_file(face["file_path"])] if face and lib.file(face["file_path"]) else [])]))
        if "space" in kinds:
            for s in rows("spaces", "AND deleted_at IS NULL"):
                if s["project_id"] in projects:
                    nodes = len(json.loads(s["graph_json"]).get("nodes") or [])
                    out.append(fm.thing("space", s["id"], s["name"], updated=s["updated_at"], created=s["created_at"], revision=f"v{s['version']}",
                                        summary=plural(nodes, "nodo", "nodos"), project=_project(projects[s["project_id"]])))
        if "timeline" in kinds:
            for t in rows("timelines"):
                if t["project_id"] in projects:
                    timeline = _timeline(t)
                    shots = [c for track in timeline["tracks"] if track.get("type") == "visual" for c in track.get("clips") or []]
                    out.append(fm.thing("timeline", t["id"], t["name"], updated=t["updated_at"], created=t["created_at"],
                                        summary=f"{plural(len(shots), 'plano', 'planos')}, {t['aspect']}", project=_project(projects[t["project_id"]]),
                                        formats=["data/xml", *(["text/srt"] if _cues(timeline) else [])]))
        if "board" in kinds:
            for b in rows("boards"):
                if b["project_id"] in projects:
                    out.append(fm.thing("board", b["id"], b["name"], updated=b["updated_at"], created=b["created_at"],
                                        summary=plural(len(json.loads(b["items_json"])), "imagen", "imágenes"), project=_project(projects[b["project_id"]])))
        return out

    # ------------------------------------------------------------------ preview
    def preview(ref):
        if ref.kind == "production":
            state = lib.states().get(ref.id)
            if state is not None:
                cut, stills, lines = lib.cut(state), lib.stills(state), script_lines(state)
                blocks = []
                if cut and lib.file(cut["file_path"]):
                    blocks.append(fm.video(lib.file(cut["file_path"]), poster=lib.file(cut["thumb_path"]), seconds=cut["duration_s"]))
                if stills:
                    blocks.append(fm.gallery([fm.image(p, alt=k) for k, p in stills[:fm.MAX_IMAGES]], total=len(stills)))
                if lines:
                    blocks.append(fm.text(script_markdown(state.get("name") or ref.id, lines), format="markdown"))
                return blocks or [fm.facts([(LABELS["status"], STATUS.get(state.get("status"), state.get("status") or ""))])]
            row = lib.montage(ref.id)
            if row is None:
                return None
            shots, texts, render = (lib.montage_clips(row["doc"], "media", "sequence"), lib.montage_clips(row["doc"], "text"), lib.render(ref.id))
            media = lib.media(list({c["media"] for c in shots if c.get("media")}))
            frames = [(media[c["media"]]["name"], lib.poster(media[c["media"]])) for c in shots if c.get("media") in media]
            frames = [(name, p) for name, p in frames if p]
            blocks = [fm.video(render["path"], poster=frames[0][1] if frames else None, seconds=render["duration_ms"] / 1000)] if render else []
            if frames:
                blocks.append(fm.gallery([fm.image(p, alt=name) for name, p in frames[:fm.MAX_IMAGES]], total=len(shots)))
            if texts:
                blocks.append(fm.text("\n\n".join(f"{clock(c['start'] / 1000)}  {c.get('text') or ''}" for c in texts)))
            canvas = row["doc"].get("canvas") or {}
            blocks.append(fm.facts([(LABELS["length"], clock(_duration(row["doc"]) / 1000)), (LABELS["shots"], str(len(shots))),
                                    (LABELS["aspect"], f"{canvas.get('width')}×{canvas.get('height')}")]))
            return blocks
        if ref.kind == "asset":
            a = lib.asset(ref.id)
            path = a and lib.file(a["file_path"])
            if not path:
                return None
            if a["kind"] == "video":
                return [fm.video(path, poster=lib.file(a["thumb_path"]), seconds=a["duration_s"])]
            if a["kind"] == "audio":
                return [fm.audio(path)]
            return [fm.image(path, alt=a.get("name") or "", width=a["width"], height=a["height"])]
        if ref.kind == "character":
            found = lib.rows("generation", "SELECT * FROM characters WHERE id=? AND deleted_at IS NULL", (ref.id,))
            if not found:
                return None
            c = found[0]
            ids = [c["canonical_asset_id"], *json.loads(c["reference_asset_ids_json"])]
            faces = [(a, lib.file(a["file_path"])) for a in (lib.asset(i) for i in dict.fromkeys(i for i in ids if i)) if a]
            blocks = [fm.gallery([fm.image(p, alt=c["name"]) for _, p in faces if p][:fm.MAX_IMAGES], total=len(faces))] if any(p for _, p in faces) else []
            body = "\n\n".join(x for x in (c["bio"], c["prompt"]) if x)
            if body:
                blocks.append(fm.text(body))
            palette = [p if isinstance(p, dict) else {"name": str(p), "value": str(p)} for p in json.loads(c["palette_json"])]
            colors = [{"name": str(p.get("name") or p.get("value") or p.get("hex")), "value": str(p.get("value") or p.get("hex"))} for p in palette]
            colors = [p for p in colors if p["value"].startswith("#")]
            if colors:
                blocks.append(fm.colors(colors))
            return blocks or [fm.facts([(LABELS["role"], c["role"] or "—")])]
        if ref.kind == "project":
            p = lib.projects().get(ref.id)
            if p is None:
                return None
            recent = lib.rows("generation", "SELECT * FROM assets WHERE project_id=? AND kind='image' ORDER BY (id=?) DESC, created_at DESC LIMIT ?",
                              (ref.id, p["cover_asset_id"] or "", fm.MAX_IMAGES))
            images = [fm.image(f, alt=a.get("name") or "") for a in recent if (f := lib.file(a["thumb_path"]) or lib.file(a["file_path"]))]
            return [*([fm.gallery(images, total=len(images))] if images else []), fm.text(_brief(lib, p), format="markdown")]
        if ref.kind == "timeline":
            found = lib.rows("generation", "SELECT * FROM timelines WHERE id=?", (ref.id,))
            if not found:
                return None
            timeline = _timeline(found[0])
            shots = [lib.asset(c.get("asset_id")) for t in timeline["tracks"] if t.get("type") == "visual" for c in t.get("clips") or []]
            images = [fm.image(f, alt=a.get("name") or "") for a in shots if a and (f := lib.file(a["thumb_path"]))]
            cues = _cues(timeline)
            return [*([fm.gallery(images[:fm.MAX_IMAGES], total=len(images))] if images else []),
                    *([fm.text("\n".join(c[2] for c in cues))] if cues else []),
                    fm.facts([(LABELS["shots"], str(len(shots))), (LABELS["aspect"], timeline["aspect"])])]
        if ref.kind == "board":
            found = lib.rows("generation", "SELECT * FROM boards WHERE id=?", (ref.id,))
            if not found:
                return None
            items = json.loads(found[0]["items_json"])
            images = [fm.image(f, alt=i.get("note") or "") for i in items
                      if (a := lib.asset(i.get("asset_id"))) and (f := lib.file(a["thumb_path"]) or lib.file(a["file_path"]))]
            notes = [i["note"] for i in items if i.get("note")]
            return [*([fm.gallery(images[:fm.MAX_IMAGES], total=len(images))] if images else []),
                    *([fm.text("\n".join(notes))] if notes else [])] or [fm.facts([(LABELS["pieces"], "0")])]
        if ref.kind == "space":
            found = lib.rows("generation", "SELECT * FROM spaces WHERE id=? AND deleted_at IS NULL", (ref.id,))
            if not found:
                return None
            nodes = json.loads(found[0]["graph_json"]).get("nodes") or []
            state = json.loads(found[0]["state_json"] or "{}")
            ids = _asset_ids([nodes, state])
            images = [fm.image(f) for i in ids[:60] if (a := lib.asset(i)) and (f := lib.file(a["thumb_path"]))]
            prompts = [str((n.get("data") or {}).get("text") or (n.get("data") or {}).get("prompt") or "") for n in nodes]
            return [*([fm.gallery(images[:fm.MAX_IMAGES], total=len(images))] if images else []),
                    *([fm.text("\n\n".join(p for p in prompts if p))] if any(prompts) else []),
                    fm.facts([({"es": "Nodos", "en": "Nodes"}, str(len(nodes)))])]
        return None

    # ------------------------------------------------------------------ material
    def material(ref, type_):
        if ref.kind == "production":
            state = lib.states().get(ref.id)
            if state is not None:
                name, lines = state.get("name") or ref.id, script_lines(state)
                if type_ == "text/markdown":
                    return fm.content(script_markdown(name, lines))
                if type_ == "text/srt":
                    return fm.content(to_srt([(x["start_s"] * 1000, x["end_s"] * 1000, x["text"]) for x in lines if x.get("end_s") is not None]))
                cut = lib.cut(state)
                if type_ == "video/mp4":
                    return _file(cut and lib.file(cut["file_path"]))
                still = cut and lib.file(cut["thumb_path"]) or next((p for _, p in lib.stills(state)), None)
                return _file(still)
            row = lib.montage(ref.id)
            if row is None:
                return None
            if type_ == "video/mp4":
                render = lib.render(ref.id)
                return _file(render and Path(render["path"]))
            texts = lib.montage_clips(row["doc"], "text")
            if type_ == "text/srt":
                return fm.content(to_srt([(c["start"], _end(c), c.get("text") or "") for c in texts]))
            if type_ == "text/markdown":
                return fm.content(f"# {row['name']}\n\n" + "\n\n".join(c.get("text") or "" for c in texts) + "\n")
            shots = lib.montage_clips(row["doc"], "media")
            media = lib.media([c["media"] for c in shots if c.get("media")])
            return _file(next((p for c in shots if (p := lib.poster(media.get(c.get("media"))))), None))
        if ref.kind == "asset":
            a = lib.asset(ref.id)
            path = a and lib.file(a["file_path"])
            real = path and fm.type_of_file(path)
            # one kind for pictures, clips and sound: asked for nothing in particular, the file as it is
            return fm.file(path, real) if path and (fm.fits(real, type_) or type_ == "image/png") else None
        if ref.kind == "project":
            p = lib.projects().get(ref.id)
            return p and fm.content(_brief(lib, p))
        if ref.kind == "character":
            found = lib.rows("generation", "SELECT * FROM characters WHERE id=? AND deleted_at IS NULL", (ref.id,))
            if not found:
                return None
            c = found[0]
            face = lib.asset(c["canonical_asset_id"])
            path = face and lib.file(face["file_path"])
            if type_.startswith("image/"):
                return _file(path)
            return fm.data({"name": c["name"], "role": c["role"], "bio": c["bio"], "look": c["prompt"], "avoid": c["negative"],
                            "palette": json.loads(c["palette_json"]), "voice": json.loads(c["voice_json"] or "null"), "notes": c["notes"],
                            "image": str(path) if path else None, "uri": ref.uri})
        if ref.kind == "timeline":
            found = lib.rows("generation", "SELECT * FROM timelines WHERE id=?", (ref.id,))
            if not found:
                return None
            timeline = _timeline(found[0])
            if type_ == "text/srt":
                return fm.content(to_srt(_cues(timeline)))
            from . import exporters

            def lookup(asset_id: str) -> dict[str, Any]:
                a = lib.asset(asset_id)
                if a is None:
                    raise KeyError(asset_id)
                return {**a, "path": str(lib.file(a["file_path"]) or a["file_path"]), "name": a.get("name") or asset_id}
            return fm.content(exporters.to_xmeml(timeline, lookup))
        return None

    return things, preview, material


# ---------------------------------------------------------------------- small readers
def _file(path: Optional[Path]):
    return fm.file(path) if path and Path(path).is_file() else None


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def _made_from(kit: Any) -> dict[str, Any]:
    """Which character of another app a member was made of."""
    uri = ((json.loads(kit or "{}") or {}).get("origin") or {}).get("uri")
    return {"made_from": uri} if uri else {}


def _project(row: Optional[dict[str, Any]]) -> Optional[dict[str, str]]:
    return {"uri": f"hoard://prospero/project/{row['id']}", "title": row["name"]} if row else None


def _timed(lines: list[dict[str, Any]]) -> bool:
    return any(x.get("end_s") is not None for x in lines)


def _timeline(row: dict[str, Any]) -> dict[str, Any]:
    return {**row, "tracks": json.loads(row["tracks_json"] or "[]"), "finishing": json.loads(row["finishing_json"] or "{}")}


def _cues(timeline: dict[str, Any]) -> list[tuple[float, float, str]]:
    from . import exporters

    return [(c["start_s"] * 1000, c["end_s"] * 1000, c["text"]) for c in exporters.caption_cues(timeline)]


def _asset_ids(value: Any) -> list[str]:
    found: dict[str, None] = {}

    def walk(node: Any) -> None:
        if isinstance(node, str) and node.startswith("a_") and len(node) > 12:
            found[node] = None
        elif isinstance(node, dict):
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(value)
    return list(found)


def _brief(lib: Library, project: dict[str, Any]) -> str:
    parts = [f"# {project['name']}"]
    if project.get("brief"):
        parts.append(project["brief"])
    cast = lib.rows("generation", "SELECT name, bio, prompt FROM characters WHERE project_id=? AND deleted_at IS NULL ORDER BY created_at", (project["id"],))
    if cast:
        parts.append("## Reparto\n\n" + "\n".join(f"- {c['name']}" + (f": {c['bio'] or c['prompt']}" if c["bio"] or c["prompt"] else "") for c in cast))
    cuts = lib.rows("generation", "SELECT name, aspect FROM timelines WHERE project_id=?", (project["id"],))
    if cuts:
        parts.append("## Cortes\n\n" + "\n".join(f"- {c['name']} ({c['aspect']})" for c in cuts))
    return "\n\n".join(parts) + "\n"


def install(app, root: Path):
    from fastapi.responses import FileResponse, Response

    things, preview, material = provider(root)

    @app.get("/api/family/thumb", include_in_schema=False)
    def thumb(uri: str):
        """The small picture of a video, for a list."""
        ref = fm.parse_uri(uri)
        found = material(ref, "image/jpeg") if ref and ref.app == "prospero" and ref.kind == "production" else None
        return FileResponse(found["path"], headers={"Cache-Control": "private, max-age=60"}) if found else Response(status_code=404)

    return fm.install_fastapi(app, "prospero", things=things, preview=preview, material=material)
