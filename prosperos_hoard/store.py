"""Data access layer: every read/write to SQLite goes through here.

Kept free of FastAPI imports so it can be unit tested directly and reused
by the MCP adapter's own tests. Every ``list_*`` method returns a small
number of items by default and marks ``has_more`` / ``next_offset`` per the
contract's "compact tool outputs" rule.
"""

from __future__ import annotations

from contextlib import closing
import functools
import re
import shutil
import sqlite3
from pathlib import Path
import threading
from typing import Any, Callable, Iterable, Optional

from . import style_cards
from .db import DATABASE_NAME, connect, dumps, loads, row_to_dict
from .ids import new_id
from .util import now_iso


_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")


def _like_escape(text: str) -> str:
    """`text` as a literal inside a LIKE pattern (used with ESCAPE '\\')."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class NotFound(KeyError):
    def __init__(self, kind: str, id_: str):
        super().__init__(f"{kind} not found: {id_}")
        self.kind = kind
        self.id = id_

    def __str__(self) -> str:  # KeyError would wrap the message in quotes
        return f"{self.kind} not found: {self.id}"


class AssetInUse(ValueError):
    """The asset is used somewhere; `references` says where."""

    def __init__(self, asset_id: str, references: list[dict[str, Any]]):
        where = ", ".join(f"{r['kind'].replace('_', ' ')} '{r.get('name') or r['id']}'" for r in references[:6])
        timeline = any(r["kind"] == "timeline" for r in references)
        super().__init__(f"asset {asset_id} is in use ({where}); "
                         + ("take it out of the timeline first" if timeline else "pass force=true to detach it and delete"))
        self.asset_id = asset_id
        self.references = references


class ProjectBusy(ValueError):
    """The project has jobs queued or running."""

    def __init__(self, project_id: str, jobs: list[dict[str, Any]]):
        kinds = ", ".join(sorted({j["type"] for j in jobs}))
        super().__init__(f"project {project_id} has {len(jobs)} job(s) queued or running ({kinds}); "
                         "cancel them or wait for them to finish")
        self.project_id = project_id
        self.jobs = jobs


BUILTIN_STYLE_PRESETS = [
    dict(
        name="Studio portrait",
        prompt_prefix="studio portrait photography, softbox lighting, shallow depth of field,",
        prompt_suffix=", sharp focus, high detail skin texture",
        negative="blurry, deformed, extra fingers, watermark, text",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1024, height=1024, steps=30, cfg=6.5, sampler="dpmpp_2m", scheduler="karras"),
    ),
    dict(
        name="Film still 35mm",
        prompt_prefix="35mm film still, cinematic lighting, kodak portra colour grade,",
        prompt_suffix=", subtle film grain, anamorphic bokeh",
        negative="digital artifacts, oversharpened, watermark, text",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1152, height=896, steps=32, cfg=6.0, sampler="dpmpp_2m", scheduler="karras"),
    ),
    dict(
        name="Anime cel",
        prompt_prefix="anime cel shading, clean line art, vibrant flat colours,",
        prompt_suffix=", studio quality key visual",
        negative="photorealistic, blurry lines, watermark, text",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1024, height=1024, steps=28, cfg=7.0, sampler="euler_ancestral", scheduler="normal"),
    ),
    # Two looks written for MOSS-Image, in the plain sentences it reads best;
    # on "auto" they pick that engine when it is installed (defaults.engine).
    dict(
        name="Anime épico",
        prompt_prefix="Modern anime key visual with an immense sense of scale.",
        prompt_suffix=". Clean cel shading with crisp fine line art over a painterly hand-painted background, a huge saturated blue sky "
                      "with towering sunlit white cumulus clouds, strong backlight with a thin rim of light on the edges, soft blue "
                      "shadows, light haze between the depth planes, cool blue palette with one small warm accent, high contrast, "
                      "cinematic lighting.",
        negative="photorealistic, 3d render, flat empty background, text, logo",
        defaults=dict(engine="moss_turbo", width=864, height=1536),
        notes="Para ilustraciones anime con cielo enorme y fondo pintado. Escribe la escena con frases: quién está, dónde y qué hay detrás.",
    ),
    dict(
        name="Siluetas colosales",
        prompt_prefix="Modern anime key visual, vertical poster composition about scale: the main subject is small, seen from behind and "
                      "standing in the lower centre of a wide empty foreground.",
        # it says how the giants of the request are drawn and never calls them figures or bodies: either word turns the
        # whales or the lighthouses asked for into men
        prompt_suffix=". Everything the scene calls giant rises far behind the small subject, side by side across the middle of the "
                      "picture, as dark slate-blue backlit silhouettes without detail, each with the real shape of the thing named, two "
                      "narrow white eyes or lights glowing near its top and its base lost in low mist. The sun hides exactly behind the "
                      "central silhouette and outlines it with a thin rim of light. Above "
                      "them an enormous saturated blue sky with towering sunlit white cumulus clouds. Clean cel shading, crisp fine line "
                      "art, painterly background, cool blue palette with one small warm accent on the subject, high contrast.",
        negative="photorealistic, 3d render, close-up, crowded foreground, text, logo",
        defaults=dict(engine="moss_turbo", width=864, height=1536),
        notes="Alguien pequeño de espaldas frente a figuras gigantes a contraluz. Di quién es, qué lleva, dónde pisa y qué cuatro o cinco "
              "figuras se levantan detrás, cada una con su forma.",
    ),
    dict(
        name="Pastel dream",
        prompt_prefix="soft pastel colour palette, dreamy diffused light, gentle gradients,",
        prompt_suffix=", airy and delicate atmosphere",
        negative="high contrast, harsh shadows, watermark, text",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1024, height=1024, steps=28, cfg=6.0, sampler="dpmpp_2m", scheduler="karras"),
    ),
    dict(
        name="Neon night city",
        prompt_prefix="neon-lit night city, cyberpunk colour grade, wet reflective streets,",
        prompt_suffix=", glowing signage, moody atmosphere",
        negative="daylight, flat lighting, watermark, text",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1024, height=1024, steps=32, cfg=7.0, sampler="dpmpp_2m", scheduler="karras"),
    ),
    dict(
        name="Album art minimal",
        prompt_prefix="minimalist album cover art, bold negative space, striking single subject,",
        prompt_suffix=", graphic design composition",
        negative="cluttered, busy background, watermark, text",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1024, height=1024, steps=30, cfg=6.5, sampler="dpmpp_2m", scheduler="karras"),
    ),
    # Style cards of the motion graphics (motion_graphics.py): the image prompt as for any preset, plus how
    # the titles, lyrics and credits of the same look are drawn and moved. Our own recipes, rated by eye on
    # its renders (0-3 stars).
    dict(
        name="Neón nocturno",
        prompt_prefix="neon-lit night street, magenta and cyan light, wet asphalt reflections,",
        prompt_suffix=", glowing signs, deep shadows, cinematic",
        negative="daylight, flat lighting, watermark, text",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1024, height=1024, steps=30, cfg=6.5, sampler="dpmpp_2m", scheduler="karras"),
        technique="Letras crema con halo de neón magenta sobre un fondo casi negro. Entran con el parpadeo de un tubo que "
                  "se asienta; la palabra que se canta se enciende en magenta y el cian queda para los reflejos.",
        palette=["#07060f", "#f6f2ff", "#ff2e93", "#27e0ff", "#6b6a8c"],
        motion=dict(easing="out_expo", stagger_s=0.06, pop=0.8),
        signature_transition="flicker",
        quality=3,
        pitfalls="El halo se come los trazos finos: el cuerpo del texto no baja del 5 % de la altura. Sobre metraje claro pierde "
                 "el efecto; como rótulo encima del vídeo, solo con metraje oscuro.",
        typography=dict(fonts=dict(display="space-grotesk", body="inter"), weight=dict(display=700, body=500), case="upper",
                        tracking=0.02, align="center", background=dict(kind="gradient", grain=0.15),
                        fx=dict(glow=0.9, shadow="soft", rule=True)),
    ),
    dict(
        name="Papel recortado",
        prompt_prefix="layered cut-paper craft, handmade paper collage, soft shadows between the layers,",
        prompt_suffix=", tactile paper texture, flat colours",
        negative="photorealistic, 3d render, glossy, watermark, text",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1024, height=1024, steps=30, cfg=6.5, sampler="dpmpp_2m", scheduler="karras"),
        technique="Letras de papel recortado con sombra dura y un ligero giro distinto en cada palabra. Todo se mueve a 12 "
                  "fotogramas por segundo, como en stop-motion, y las palabras suben deslizándose con un pequeño rebote.",
        palette=["#f1e6cf", "#1f1a16", "#e4572e", "#2e86ab", "#8c7a6b"],
        motion=dict(easing="out_back", stagger_s=0.09, stepped_fps=12, pop=0.6),
        signature_transition="slide_up",
        quality=3,
        pitfalls="La sombra dura necesita fondo claro: sobre negro desaparece. Con el giro alto las palabras largas se tocan; "
                 "bájalo a 1,5 grados si hay líneas de cuatro palabras.",
        typography=dict(fonts=dict(display="bebas-neue", body="caveat"), weight=dict(display=400, body=700), case="upper",
                        tracking=0.02, align="center", background=dict(kind="paper", grain=0.25),
                        fx=dict(glow=0.0, shadow="hard", shadow_px=0.007, jitter_deg=2.5, rule=False)),
    ),
    dict(
        name="VHS terror",
        prompt_prefix="found-footage VHS horror still, tracking glitches, crushed blacks, sickly green and red colour cast,",
        prompt_suffix=", analog noise, dread atmosphere",
        negative="clean digital image, bright, watermark, text",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1024, height=1024, steps=30, cfg=6.5, sampler="dpmpp_2m", scheduler="karras"),
        technique="Cinta VHS gastada: líneas de barrido, una barra de seguimiento que sube, grano fuerte y el color "
                  "desdoblado en rojo y verde. La entrada es un glitch a trozos; la letra es seca y en mayúsculas.",
        palette=["#060807", "#e9e6da", "#c1121f", "#3fd0a0", "#6a6e66"],
        motion=dict(easing="in_out_cubic", stagger_s=0.05, pop=0.3),
        signature_transition="glitch",
        quality=2,
        pitfalls="Las líneas de barrido y el desdoblado restan legibilidad: en vertical la letra no baja del 5 % de la altura y "
                 "no se combina con el estilo de subtítulos «horror». El grano fuerte multiplica el tamaño del vídeo final.",
        typography=dict(fonts=dict(display="bebas-neue", body="special-elite"), weight=dict(display=400, body=400), case="upper",
                        tracking=0.04, align="center", background=dict(kind="scanlines", grain=0.7),
                        fx=dict(glow=0.15, shadow="soft", rgb_split=0.6, scanlines=0.6, rule=False)),
    ),
    dict(
        name="Tipografía suiza",
        prompt_prefix="international typographic style poster, strict grid, flat colour blocks, bold grotesque type,",
        prompt_suffix=", asymmetric layout, generous white space",
        negative="ornament, gradient, drop shadow, watermark",
        defaults=dict(checkpoint="sd_xl_base_1.0.safetensors", width=1024, height=1024, steps=30, cfg=6.5, sampler="dpmpp_2m", scheduler="karras"),
        technique="Grotesca negra alineada a la izquierda sobre una rejilla, un único acento rojo y una regla. El movimiento es "
                  "seco, con la curva cubic-bezier(0,7; 0; 0,2; 1), y los textos entran como una cortinilla.",
        palette=["#f4f3ee", "#111111", "#e30613", "#111111", "#8a8a85"],
        motion=dict(bezier=[0.7, 0.0, 0.2, 1.0], stagger_s=0.05, pop=0.0),
        signature_transition="wipe",
        quality=3,
        pitfalls="Sin sombra ni halo no se lee sobre metraje: úsalo como tarjeta a pantalla completa. Alineado a la izquierda, un "
                 "título muy corto deja el cuadro descompensado en horizontal.",
        typography=dict(fonts=dict(display="space-grotesk", body="inter"), weight=dict(display=700, body=500), case="none",
                        tracking=-0.01, align="left", background=dict(kind="grid", grain=0.0),
                        fx=dict(glow=0.0, shadow="none", rule=True)),
    ),
]

_CARD_FIELDS = ("technique", "palette", "motion", "signature_transition", "quality", "pitfalls", "typography")


def is_voice_asset(kind: str, recipe: dict[str, Any] | None) -> bool:
    operation = recipe.get("operation") if isinstance(recipe, dict) else None
    return ((kind == "audio" and operation in ("voice", "voice_speak", "voice_retake_words", "audiobook"))
            or (kind == "video" and operation == "dub"))


class Store:
    def __init__(self, data_dir: Path, *, connection_owner: object | None = None, voice_provider=None):
        self.data_dir = Path(data_dir)
        self.connection_owner = connection_owner
        self.voice_provider = voice_provider
        connect(self.data_dir, owner=connection_owner)  # create the schema up front
        self.assets_dir = self.data_dir / "assets"
        self.thumbs_dir = self.data_dir / "thumbs"
        self.projects_dir = self.data_dir / "projects"
        for d in (self.assets_dir, self.thumbs_dir, self.projects_dir):
            d.mkdir(parents=True, exist_ok=True)
        self._seed_builtin_presets()
        self._seed_library_cards()
        self._space_lock = threading.Lock()  # runs patch a space's state from worker threads

    @property
    def conn(self) -> sqlite3.Connection:
        """The calling thread's own connection. The API handlers (a thread
        pool) and the two job workers each get theirs: one sqlite3
        connection shared between threads interleaves transactions."""
        return connect(self.data_dir, owner=self.connection_owner)

    # ---------------------------------------------------------------- misc
    def _seed_builtin_presets(self) -> None:
        """Insert the built-in presets, and refresh their text/defaults on
        databases created by an older version (a built-in preset is not
        user-editable, so overwriting it loses nothing)."""
        for preset in BUILTIN_STYLE_PRESETS:
            card = (dumps(preset.get("palette") or []), dumps(preset.get("motion") or {}), preset.get("signature_transition"),
                    int(preset.get("quality") or 0), preset.get("pitfalls"), dumps(preset.get("typography") or {}), preset.get("technique"))
            exists = self.conn.execute(
                "SELECT id FROM style_presets WHERE name=? AND is_builtin=1", (preset["name"],)
            ).fetchone()
            if exists:
                self.conn.execute(
                    "UPDATE style_presets SET prompt_prefix=?, prompt_suffix=?, negative=?, defaults_json=?, palette_json=?, "
                    "motion_json=?, signature_transition=?, quality=?, pitfalls=?, typography_json=?, technique=? WHERE id=?",
                    (preset["prompt_prefix"], preset["prompt_suffix"], preset["negative"], dumps(preset["defaults"]), *card, exists["id"]),
                )
                continue
            self.conn.execute(
                """INSERT INTO style_presets
                   (id, project_id, name, prompt_prefix, prompt_suffix, negative,
                    defaults_json, notes, is_builtin, created_at, palette_json, motion_json, signature_transition,
                    quality, pitfalls, typography_json, technique)
                   VALUES (?, NULL, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    new_id("sp"), preset["name"], preset["prompt_prefix"], preset["prompt_suffix"],
                    preset["negative"], dumps(preset["defaults"]), preset.get("notes", ""), now_iso(), *card,
                ),
            )
        self.conn.commit()

    def _seed_library_cards(self) -> None:
        """Put the packaged direction cards (two open style libraries) in the table, read-only, once per library version.
        They carry their licence and attribution; custom cards are never touched."""
        library = style_cards.load_library()
        if not library["cards"]:
            return
        have = self.conn.execute("SELECT value FROM schema_meta WHERE key='style_library'").fetchone()
        if have and have[0] == library["version"]:
            return
        stamp = now_iso()
        keep = set()
        for card in library["cards"]:
            row_id = "sp_lib_" + re.sub(r"[^a-z0-9]+", "_", style_cards.card_id(card).lower()).strip("_")
            keep.add(row_id)
            meta = {k: v for k, v in {**(card.get("meta") or {}), "line": card.get("line"), "uses": card.get("uses"),
                                      "summary": card.get("summary"), "name_alt": card.get("name_alt"), "lang": card.get("lang"),
                                      "extra": card.get("extra"), "source_commit": card.get("source_commit")}.items() if v not in (None, "", [], {})}
            values = (card["name"], card.get("technique") or None, dumps(card.get("palette") or []), card.get("pitfalls") or None,
                      card["slug"], card["source"], card.get("category"), card["license"], card["attribution"], card.get("source_url"),
                      dumps(card["sections"]), dumps(card.get("variants") or {}), dumps(meta))
            if self.conn.execute("SELECT 1 FROM style_presets WHERE id=?", (row_id,)).fetchone():
                self.conn.execute("UPDATE style_presets SET name=?, technique=?, palette_json=?, pitfalls=?, slug=?, source=?, category=?, license=?, "
                                  "attribution=?, source_url=?, sections_json=?, variants_json=?, meta_json=? WHERE id=?", (*values, row_id))
            else:
                self.conn.execute(
                    """INSERT INTO style_presets (name, technique, palette_json, pitfalls, slug, source, category, license, attribution, source_url,
                       sections_json, variants_json, meta_json, id, project_id, prompt_prefix, prompt_suffix, negative, defaults_json, notes,
                       is_builtin, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,NULL,'','','','{}','',1,?)""", (*values, row_id, stamp))
        # a card the library no longer ships goes away; a variant made from it keeps working (it carries its own sections)
        for row in self.conn.execute("SELECT id FROM style_presets WHERE source IS NOT NULL AND source != '' AND is_builtin=1").fetchall():
            if row["id"] not in keep:
                self.conn.execute("DELETE FROM style_presets WHERE id=?", (row["id"],))
        self.conn.execute("INSERT OR REPLACE INTO schema_meta(key, value) VALUES ('style_library', ?)", (library["version"],))
        self.conn.commit()

    def path_for_asset_file(self, asset_id: str, ext: str) -> Path:
        return self.assets_dir / f"{asset_id}{ext}"

    def path_for_thumb(self, asset_id: str) -> Path:
        return self.thumbs_dir / f"{asset_id}.webp"

    # ------------------------------------------------------------ projects
    def create_project(self, name: str, brief: str | None = None) -> dict[str, Any]:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("a project needs a non-empty name")
        name = name.strip()[:120]
        pid = new_id("proj")
        ts = now_iso()
        self.conn.execute(
            "INSERT INTO projects (id, name, brief, cover_asset_id, created_at, updated_at)"
            " VALUES (?, ?, ?, NULL, ?, ?)",
            (pid, name, brief, ts, ts),
        )
        (self.projects_dir / pid).mkdir(parents=True, exist_ok=True)
        self.conn.commit()
        return self.get_project(pid)

    def get_project(self, project_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()
        if not row:
            raise NotFound("project", project_id)
        d = row_to_dict(row)
        d["counts"] = self._project_counts(project_id)
        return d

    def _project_counts(self, project_id: str) -> dict[str, int]:
        row = self.conn.execute(
            "SELECT "
            "(SELECT COUNT(*) FROM assets WHERE project_id=?) assets, "
            "(SELECT COUNT(*) FROM assets WHERE project_id=? AND kind='image') images, "
            "(SELECT COUNT(*) FROM assets WHERE project_id=? AND kind='video') videos, "
            "(SELECT COUNT(*) FROM assets WHERE project_id=? AND kind='audio') audio, "
            "(SELECT COUNT(*) FROM characters WHERE project_id=? AND deleted_at IS NULL) characters, "
            "(SELECT COUNT(*) FROM groups WHERE project_id=?) groups, "
            "(SELECT COUNT(*) FROM timelines WHERE project_id=?) timelines",
            (project_id,) * 7,
        ).fetchone()
        return row_to_dict(row)

    def update_project(self, project_id: str, name: str | None = None, brief: str | None = None,
                       cover_asset_id: str | None = None, image_engine: str | None = None) -> dict[str, Any]:
        # every check before the first write: a half-applied update is never committed
        self.get_project(project_id)
        if name is not None and not name.strip():
            raise ValueError("project name cannot be empty")
        if cover_asset_id is not None:
            self.get_asset(cover_asset_id)
        if image_engine is not None:
            from .engine import IMAGE_ENGINES  # local import: engine.py imports Store at module level

            if image_engine not in IMAGE_ENGINES:
                raise ValueError(f"image_engine must be one of {', '.join(IMAGE_ENGINES)}")
        if name is not None:
            self.conn.execute("UPDATE projects SET name=? WHERE id=?", (name.strip()[:120], project_id))
        if brief is not None:
            self.conn.execute("UPDATE projects SET brief=? WHERE id=?", (brief[:4000], project_id))
        if cover_asset_id is not None:
            self.conn.execute("UPDATE projects SET cover_asset_id=? WHERE id=?", (cover_asset_id, project_id))
        if image_engine is not None:
            self.conn.execute("UPDATE projects SET image_engine=? WHERE id=?", (image_engine, project_id))
        self.conn.commit()
        self.touch_project(project_id)
        return self.get_project(project_id)

    def list_projects(self, query: str | None = None, limit: int = 10, offset: int = 0) -> dict[str, Any]:
        limit = max(1, min(limit, 50))
        sql = "SELECT * FROM projects WHERE deleted_at IS NULL"
        params: list[Any] = []
        if query:
            sql += " AND (name LIKE ? ESCAPE '\\' OR brief LIKE ? ESCAPE '\\')"
            like = f"%{_like_escape(query)}%"
            params += [like, like]
        sql += " ORDER BY updated_at DESC LIMIT ? OFFSET ?"
        params += [limit + 1, offset]
        rows = [row_to_dict(r) for r in self.conn.execute(sql, params).fetchall()]
        has_more = len(rows) > limit
        rows = rows[:limit]
        for p in rows:
            p["counts"] = self._project_counts(p["id"])
        return {"items": rows, "has_more": has_more, "next_offset": offset + limit if has_more else None}

    LIVE_JOB_STATES = ("queued", "waiting_gpu", "running")

    def project_live_jobs(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id, type, state FROM jobs WHERE project_id=? AND state IN (?,?,?)",
            (project_id, *self.LIVE_JOB_STATES)).fetchall()
        return [row_to_dict(r) for r in rows]

    def trash_project(self, project_id: str) -> dict[str, Any]:
        """Move a project to the trash: it disappears from every list (and
        its assets from the all-projects search) but nothing is deleted
        until purge_project. Refused while one of its jobs is queued or
        running (cancel or wait first)."""
        project = self.get_project(project_id)
        live = self.project_live_jobs(project_id)
        if live:
            raise ProjectBusy(project_id, live)
        if not project.get("deleted_at"):
            self.conn.execute("UPDATE projects SET deleted_at=? WHERE id=?", (now_iso(), project_id))
            self.conn.commit()
        return self.get_project(project_id)

    def restore_project(self, project_id: str) -> dict[str, Any]:
        self.get_project(project_id)
        self.conn.execute("UPDATE projects SET deleted_at=NULL WHERE id=?", (project_id,))
        self.conn.commit()
        self.touch_project(project_id)
        return self.get_project(project_id)

    def list_trashed_projects(self) -> list[dict[str, Any]]:
        rows = [row_to_dict(r) for r in self.conn.execute(
            "SELECT * FROM projects WHERE deleted_at IS NOT NULL ORDER BY deleted_at DESC").fetchall()]
        for p in rows:
            p["counts"] = self._project_counts(p["id"])
        return rows

    def purge_project(self, project_id: str) -> dict[str, Any]:
        """Delete a trashed project for good: its rows (assets, characters,
        groups, boards, timelines), its files and thumbnails, its trashed
        assets and its folder. Only a project already in the trash."""
        project = self.get_project(project_id)
        if not project.get("deleted_at"):
            raise ValueError(f"project {project_id} is not in the trash; move it there first")
        live = self.project_live_jobs(project_id)
        if live:
            raise ProjectBusy(project_id, live)
        rows = self.conn.execute("SELECT id, file_path, thumb_path FROM assets WHERE project_id=?", (project_id,)).fetchall()
        files = 0
        for r in rows:
            for rel in (r["file_path"], r["thumb_path"]):
                if not rel:
                    continue
                path = (self.data_dir / rel).resolve()
                # only files inside the data folder (imports by path are copied in)
                if self.data_dir.resolve() in path.parents and path.is_file():
                    try:
                        path.unlink()
                        files += 1
                    except OSError:
                        pass
        trashed = [r["id"] for r in self.conn.execute("SELECT id FROM asset_trash WHERE project_id=?", (project_id,))]
        for tid in trashed:
            shutil.rmtree(self.data_dir / "trash" / tid, ignore_errors=True)
        self.conn.execute("DELETE FROM asset_trash WHERE project_id=?", (project_id,))
        self.conn.execute("UPDATE jobs SET project_id=NULL WHERE project_id=?", (project_id,))
        self.conn.execute("DELETE FROM projects WHERE id=?", (project_id,))
        self.conn.commit()
        shutil.rmtree(self.projects_dir / project_id, ignore_errors=True)
        return {"id": project_id, "name": project["name"], "purged": True, "assets": len(rows),
                "files_deleted": files, "trashed_assets": len(trashed)}

    def touch_project(self, project_id: str) -> None:
        self.conn.execute(
            "UPDATE projects SET updated_at=? WHERE id=?", (now_iso(), project_id)
        )
        self.conn.commit()

    # -------------------------------------------------------------- assets
    def create_asset(
        self,
        project_id: str,
        kind: str,
        file_path: str,
        mime: str | None = None,
        width: int | None = None,
        height: int | None = None,
        duration_s: float | None = None,
        thumb_path: str | None = None,
        waveform: list[float] | None = None,
        tags: list[str] | None = None,
        source: str = "import",
        notes: str | None = None,
        recipe: dict[str, Any] | None = None,
        asset_id: str | None = None,
        name: str | None = None,
    ) -> dict[str, Any]:
        self.get_project(project_id)
        aid = asset_id or new_id("a")
        self.conn.execute(
            """INSERT INTO assets
               (id, project_id, kind, file_path, mime, width, height, duration_s,
                thumb_path, waveform_json, tags_json, rating, favourite, notes,
                source, recipe_json, created_at, name)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,0,0,?,?,?,?,?)""",
            (
                aid, project_id, kind, file_path, mime, width, height, duration_s,
                thumb_path, dumps(waveform) if waveform is not None else None,
                dumps(tags or []), notes, source,
                dumps(recipe) if recipe is not None else None, now_iso(), (name or "")[:200] or None,
            ),
        )
        self.conn.commit()
        self.touch_project(project_id)
        return self.get_asset(aid)

    @staticmethod
    def has_voice_asset(data_dir: Path, asset_id: str) -> bool:
        """Recognize a persisted voice output without booting a runtime."""
        path = data_dir / DATABASE_NAME
        if not path.is_file():
            return False
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
            row = conn.execute("SELECT kind, recipe_json FROM assets WHERE id=?", (asset_id,)).fetchone()
        return row is not None and is_voice_asset(row[0], loads(row[1], None))

    def get_asset(self, asset_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
        if not row:
            raise NotFound("asset", asset_id)
        d = row_to_dict(row)
        d["tags"] = loads(d.pop("tags_json"), [])
        d["waveform"] = loads(d.pop("waveform_json"), None)
        d["recipe"] = loads(d.pop("recipe_json"), None)
        d["analysis"] = loads(d.pop("analysis_json", None), None)
        d["favourite"] = bool(d["favourite"])
        return d

    def set_asset_media(self, asset_id: str, *, waveform: list[float] | None = None, analysis: dict[str, Any] | None = None,
                        duration_s: float | None = None, width: int | None = None, height: int | None = None,
                        thumb_path: str | None = None) -> dict[str, Any]:
        self.get_asset(asset_id)
        cols, params = [], []
        for col, value in (("waveform_json", dumps(waveform) if waveform is not None else None),
                           ("analysis_json", dumps(analysis) if analysis is not None else None),
                           ("duration_s", duration_s), ("width", width), ("height", height), ("thumb_path", thumb_path)):
            if value is not None:
                cols.append(f"{col}=?")
                params.append(value)
        if cols:
            params.append(asset_id)
            self.conn.execute(f"UPDATE assets SET {', '.join(cols)} WHERE id=?", params)
            self.conn.commit()
        return self.get_asset(asset_id)

    def update_asset(self, asset_id: str, **fields: Any) -> dict[str, Any]:
        self.get_asset(asset_id)
        if fields.get("rating") is not None and not (isinstance(fields["rating"], int) and 0 <= fields["rating"] <= 5):
            raise ValueError("rating must be an integer from 0 to 5")
        if fields.get("tags") is not None:
            tags = fields["tags"]
            if not isinstance(tags, list) or len(tags) > 30 or not all(isinstance(t, str) and 0 < len(t.strip()) <= 40 for t in tags):
                raise ValueError("tags must be a list of at most 30 non-empty strings of up to 40 characters")
            fields["tags"] = sorted({t.strip().lower() for t in tags})
        if fields.get("name") is not None:
            fields["name"] = str(fields["name"]).strip()[:200]
        cols, params = [], []
        for key in ("tags", "rating", "favourite", "notes", "name"):
            if key in fields and fields[key] is not None:
                if key == "tags":
                    cols.append("tags_json=?")
                    params.append(dumps(fields[key]))
                elif key == "favourite":
                    cols.append("favourite=?")
                    params.append(1 if fields[key] else 0)
                else:
                    cols.append(f"{key}=?")
                    params.append(fields[key])
        if cols:
            params.append(asset_id)
            self.conn.execute(f"UPDATE assets SET {', '.join(cols)} WHERE id=?", params)
            self.conn.commit()
        return self.get_asset(asset_id)

    # --------------------------------------------------------------- trash
    def asset_references(self, asset_id: str) -> list[dict[str, Any]]:
        """Where an asset is in use: a project cover, a character's canonical
        or reference image, a group logo, a board, a timeline."""
        like = f'%"{asset_id}"%'
        refs: list[dict[str, Any]] = []
        for row in self.conn.execute("SELECT id, name FROM projects WHERE cover_asset_id=?", (asset_id,)):
            refs.append({"kind": "project_cover", "id": row["id"], "name": row["name"]})
        for row in self.conn.execute(
                "SELECT id, name, canonical_asset_id FROM characters WHERE canonical_asset_id=? OR reference_asset_ids_json LIKE ?",
                (asset_id, like)):
            refs.append({"kind": "character_canonical" if row["canonical_asset_id"] == asset_id else "character_reference",
                         "id": row["id"], "name": row["name"]})
        for row in self.conn.execute("SELECT id, name FROM groups WHERE logo_asset_id=?", (asset_id,)):
            refs.append({"kind": "group_logo", "id": row["id"], "name": row["name"]})
        for row in self.conn.execute("SELECT id, name FROM boards WHERE items_json LIKE ?", (f"%{asset_id}%",)):
            refs.append({"kind": "board", "id": row["id"], "name": row["name"]})
        for row in self.conn.execute("SELECT id, name FROM timelines WHERE audio_asset_id=? OR tracks_json LIKE ?",
                                     (asset_id, f"%{asset_id}%")):
            refs.append({"kind": "timeline", "id": row["id"], "name": row["name"]})
        return refs

    def trash_asset(self, asset_id: str, force: bool = False) -> dict[str, Any]:
        """Move an asset to the trash: its row goes to `asset_trash`, its file
        and thumbnail to data/trash/<id>/. An asset a timeline uses is never
        deleted; one used as a cover, canonical/reference image, logo or on a
        board needs `force`, which detaches it from those (and restore puts it
        back). Raises AssetInUse with the references otherwise."""
        asset = self.get_asset(asset_id)
        refs = self.asset_references(asset_id)
        blocking = [r for r in refs if r["kind"] == "timeline" or not force]
        if blocking:
            raise AssetInUse(asset_id, blocking)
        detached = []
        for ref in refs:
            if ref["kind"] == "project_cover":
                self.conn.execute("UPDATE projects SET cover_asset_id=NULL WHERE id=?", (ref["id"],))
            elif ref["kind"] == "character_canonical":
                self.conn.execute("UPDATE characters SET canonical_asset_id=NULL WHERE id=?", (ref["id"],))
            elif ref["kind"] == "character_reference":
                row = self.conn.execute("SELECT reference_asset_ids_json FROM characters WHERE id=?", (ref["id"],)).fetchone()
                ids = [x for x in loads(row["reference_asset_ids_json"], []) if x != asset_id]
                self.conn.execute("UPDATE characters SET reference_asset_ids_json=? WHERE id=?", (dumps(ids), ref["id"]))
            elif ref["kind"] == "group_logo":
                self.conn.execute("UPDATE groups SET logo_asset_id=NULL WHERE id=?", (ref["id"],))
            elif ref["kind"] == "board":
                row = self.conn.execute("SELECT items_json FROM boards WHERE id=?", (ref["id"],)).fetchone()
                items = [it for it in loads(row["items_json"], []) if asset_id not in dumps(it)]
                self.conn.execute("UPDATE boards SET items_json=? WHERE id=?", (dumps(items), ref["id"]))
                ref["items"] = [it for it in loads(row["items_json"], []) if asset_id in dumps(it)]
            detached.append(ref)
        moved: dict[str, str] = {}
        dest = self.data_dir / "trash" / asset_id
        for key in ("file_path", "thumb_path"):
            rel = asset.get(key)
            if not rel:
                continue
            src = self.data_dir / rel
            if src.is_file():
                dest.mkdir(parents=True, exist_ok=True)
                target = dest / f"{key}{src.suffix}"
                shutil.move(str(src), str(target))
                moved[key] = target.relative_to(self.data_dir).as_posix()
        row = self.conn.execute("SELECT * FROM assets WHERE id=?", (asset_id,)).fetchone()
        self.conn.execute(
            "INSERT OR REPLACE INTO asset_trash (id, project_id, kind, name, asset_json, files_json, detached_json, deleted_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (asset_id, asset["project_id"], asset["kind"], asset.get("name"), dumps(dict(row)), dumps(moved),
             dumps(detached), now_iso()))
        self.conn.execute("DELETE FROM assets WHERE id=?", (asset_id,))
        self.conn.commit()
        return {"id": asset_id, "trashed": True, "detached": detached}

    def restore_asset(self, asset_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM asset_trash WHERE id=?", (asset_id,)).fetchone()
        if not row:
            raise NotFound("trashed asset", asset_id)
        original = loads(row["asset_json"], {})
        for key, rel in loads(row["files_json"], {}).items():
            src = self.data_dir / rel
            back = original.get(key)
            if src.is_file() and back:
                (self.data_dir / back).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(self.data_dir / back))
        cols = list(original)
        self.conn.execute(f"INSERT OR REPLACE INTO assets ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
                          [original[c] for c in cols])
        for ref in loads(row["detached_json"], []):
            kind, rid = ref.get("kind"), ref.get("id")
            if kind == "project_cover":
                self.conn.execute("UPDATE projects SET cover_asset_id=? WHERE id=? AND cover_asset_id IS NULL", (asset_id, rid))
            elif kind == "character_canonical":
                self.conn.execute("UPDATE characters SET canonical_asset_id=? WHERE id=? AND canonical_asset_id IS NULL",
                                  (asset_id, rid))
            elif kind == "character_reference":
                r = self.conn.execute("SELECT reference_asset_ids_json FROM characters WHERE id=?", (rid,)).fetchone()
                if r:
                    ids = loads(r["reference_asset_ids_json"], [])
                    if asset_id not in ids:
                        self.conn.execute("UPDATE characters SET reference_asset_ids_json=? WHERE id=?",
                                          (dumps(ids + [asset_id]), rid))
            elif kind == "group_logo":
                self.conn.execute("UPDATE groups SET logo_asset_id=? WHERE id=? AND logo_asset_id IS NULL", (asset_id, rid))
            elif kind == "board":
                r = self.conn.execute("SELECT items_json FROM boards WHERE id=?", (rid,)).fetchone()
                if r:
                    self.conn.execute("UPDATE boards SET items_json=? WHERE id=?",
                                      (dumps(loads(r["items_json"], []) + list(ref.get("items") or [])), rid))
        self.conn.execute("DELETE FROM asset_trash WHERE id=?", (asset_id,))
        self.conn.commit()
        shutil.rmtree(self.data_dir / "trash" / asset_id, ignore_errors=True)
        return self.get_asset(asset_id)

    def list_trash(self, project_id: Optional[str] = None, limit: int = 200) -> list[dict[str, Any]]:
        sql = "SELECT id, project_id, kind, name, files_json, detached_json, deleted_at FROM asset_trash"
        params: list[Any] = []
        if project_id:
            sql += " WHERE project_id=?"
            params.append(project_id)
        sql += " ORDER BY deleted_at DESC LIMIT ?"
        params.append(max(1, min(int(limit), 1000)))
        out = []
        for r in self.conn.execute(sql, params):
            files = loads(r["files_json"], {})
            out.append({"id": r["id"], "project_id": r["project_id"], "kind": r["kind"], "name": r["name"],
                        "deleted_at": r["deleted_at"], "thumb": files.get("thumb_path") or files.get("file_path"),
                        "detached": len(loads(r["detached_json"], []))})
        return out

    def trash_file(self, asset_id: str) -> Optional[Path]:
        row = self.conn.execute("SELECT files_json FROM asset_trash WHERE id=?", (asset_id,)).fetchone()
        if not row:
            raise NotFound("trashed asset", asset_id)
        files = loads(row["files_json"], {})
        rel = files.get("thumb_path") or files.get("file_path")
        return self.data_dir / rel if rel else None

    def empty_trash(self, project_id: Optional[str] = None, ids: Optional[list[str]] = None) -> dict[str, Any]:
        """Delete trashed assets for good (their files too)."""
        rows = self.list_trash(project_id, limit=1000)
        if ids is not None:
            wanted = set(ids)
            rows = [r for r in rows if r["id"] in wanted]
        for r in rows:
            shutil.rmtree(self.data_dir / "trash" / r["id"], ignore_errors=True)
            self.conn.execute("DELETE FROM asset_trash WHERE id=?", (r["id"],))
        self.conn.commit()
        return {"purged": [r["id"] for r in rows]}

    def list_assets(
        self,
        project_id: str | None = None,
        kind: str | None = None,
        query: str | None = None,
        tag: str | None = None,
        favourite: bool | None = None,
        limit: int = 12,
        offset: int = 0,
        source: str | None = None,
        min_rating: int | None = None,
        exclude_sources: tuple[str, ...] = (),
    ) -> dict[str, Any]:
        limit = max(1, min(int(limit), 60))
        offset = max(0, int(offset))
        sql = "SELECT id FROM assets WHERE 1=1"
        params: list[Any] = []
        if project_id:
            sql += " AND project_id=?"
            params.append(project_id)
        else:
            sql += " AND project_id NOT IN (SELECT id FROM projects WHERE deleted_at IS NOT NULL)"
        if kind:
            sql += " AND kind=?"
            params.append(kind)
        if source:
            sql += " AND source=?"
            params.append(source)
        for src in exclude_sources:
            sql += " AND source<>?"
            params.append(src)
        if query:
            sql += " AND (name LIKE ? ESCAPE '\\' OR notes LIKE ? ESCAPE '\\' OR tags_json LIKE ? ESCAPE '\\' OR recipe_json LIKE ? ESCAPE '\\')"
            like = "%" + _like_escape(query) + "%"
            params += [like, like, like, like]
        if tag:
            sql += " AND tags_json LIKE ? ESCAPE '\\'"
            params.append(f'%"{_like_escape(tag.strip().lower())}"%')
        if favourite:
            sql += " AND favourite=1"
        if min_rating:
            sql += " AND rating>=?"
            params.append(int(min_rating))
        sql += " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?"
        params += [limit + 1, offset]
        rows = self.conn.execute(sql, params).fetchall()
        items = [self.get_asset(r["id"]) for r in rows[:limit]]
        has_more = len(rows) > limit
        return {"items": items, "has_more": has_more, "next_offset": offset + limit if has_more else None}

    # --------------------------------------------------------- characters
    def create_character(self, project_id: str, name: str, **fields: Any) -> dict[str, Any]:
        self.get_project(project_id)
        if not isinstance(name, str) or not name.strip():
            raise ValueError("a character needs a non-empty name")
        name = name.strip()[:80]
        if any(c["name"].lower() == name.lower() for c in self.list_characters(project_id)):
            raise ValueError(f"this project already has a character called '{name}'; @mentions need unique names")
        self._check_character_fields(fields)
        cid = new_id("char")
        ts = now_iso()
        self.conn.execute(
            """INSERT INTO characters
               (id, project_id, name, role, bio, prompt, negative, palette_json,
                reference_asset_ids_json, canonical_asset_id, voice_json, notes,
                created_at, updated_at, element)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                cid, project_id, name,
                fields.get("role"), fields.get("bio"), fields.get("prompt"),
                fields.get("negative"), dumps(fields.get("palette", [])),
                dumps(fields.get("reference_asset_ids", [])),
                fields.get("canonical_asset_id"),
                dumps(fields.get("voice")) if fields.get("voice") else None,
                fields.get("notes"), ts, ts, fields.get("element") or "character",
            ),
        )
        self.conn.commit()
        return self.get_character(cid)

    def get_character(self, character_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM characters WHERE id=?", (character_id,)).fetchone()
        if not row:
            raise NotFound("character", character_id)
        d = row_to_dict(row)
        d["palette"] = loads(d.pop("palette_json"), [])
        d["reference_asset_ids"] = loads(d.pop("reference_asset_ids_json"), [])
        d["voice"] = loads(d.pop("voice_json"), None)
        d["kit"] = loads(d.pop("kit_json", None), {}) or {}
        d["element"] = d.get("element") or "character"
        return d

    def set_character_kit(self, character_id: str, kit: dict[str, Any]) -> dict[str, Any]:
        """Replace the character's kit (adapters, dataset, sheet, history...;
        see `charkit`). Validation of the kit's shape lives in `charkit`."""
        self.get_character(character_id)
        if not isinstance(kit, dict):
            raise ValueError("a character kit must be an object")
        self.conn.execute("UPDATE characters SET kit_json=?, updated_at=? WHERE id=?", (dumps(kit), now_iso(), character_id))
        self.conn.commit()
        return self.get_character(character_id)

    def change_character_kit(self, character_id: str, change: Callable[[dict[str, Any]], None]) -> None:
        """Read and merge one kit under the write transaction."""
        with self.conn:
            self.conn.execute("BEGIN IMMEDIATE")
            kit = self.get_character(character_id)["kit"]
            change(kit)
            self.set_character_kit(character_id, kit)

    def _check_character_fields(self, fields: dict[str, Any]) -> None:
        allowed = {"role", "bio", "prompt", "negative", "palette", "reference_asset_ids", "canonical_asset_id", "voice", "notes", "name",
                   "element"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown character field(s): {', '.join(sorted(unknown))}; allowed: {', '.join(sorted(allowed))}")
        if fields.get("element") is not None and fields["element"] not in ("character", "location", "prop"):
            raise ValueError("element must be 'character', 'location' or 'prop'")
        palette = fields.get("palette")
        if palette is not None:
            if not isinstance(palette, list) or len(palette) > 12 or not all(isinstance(c, str) and _HEX_RE.match(c) for c in palette):
                raise ValueError("palette must be a list of up to 12 hex colours like '#ff4d8d'")
        if fields.get("canonical_asset_id"):
            asset = self.get_asset(fields["canonical_asset_id"])
            if asset["kind"] != "image":
                raise ValueError("canonical_asset_id must be an image asset")
        for aid in fields.get("reference_asset_ids") or []:
            self.get_asset(aid)
        voice = fields.get("voice")
        if voice is not None and not isinstance(voice, dict):
            raise ValueError("voice must be an object like {'backend': 'piper', 'voice_id': 'es_ES-davefx-medium', 'speed': 1.0}")

    def update_character(self, character_id: str, **fields: Any) -> dict[str, Any]:
        current = self.get_character(character_id)
        self._check_character_fields(fields)
        if fields.get("name") is not None:
            new_name = str(fields["name"]).strip()[:80]
            if not new_name:
                raise ValueError("a character name cannot be empty")
            if any(c["name"].lower() == new_name.lower() and c["id"] != character_id
                   for c in self.list_characters(current["project_id"])):
                raise ValueError(f"this project already has a character called '{new_name}'")
            fields["name"] = new_name
        simple = {"name", "role", "bio", "prompt", "negative", "notes", "canonical_asset_id", "element"}
        cols, params = [], []
        for key in simple:
            if key in fields and fields[key] is not None:
                cols.append(f"{key}=?")
                params.append(fields[key] if key != "canonical_asset_id" else fields[key] or None)
        if "canonical_asset_id" in fields and fields["canonical_asset_id"] is None:
            # the other fields treat None as "unchanged"; an explicit canonical_asset_id=None
            # clears the canonical reference (the UI's "remove image")
            cols.append("canonical_asset_id=NULL")
        for key, col in (("palette", "palette_json"), ("reference_asset_ids", "reference_asset_ids_json")):
            if key in fields and fields[key] is not None:
                cols.append(f"{col}=?")
                params.append(dumps(fields[key]))
        if "voice" in fields and fields["voice"] is not None:
            cols.append("voice_json=?")
            params.append(dumps(fields["voice"]))
        cols.append("updated_at=?")
        params.append(now_iso())
        params.append(character_id)
        self.conn.execute(f"UPDATE characters SET {', '.join(cols)} WHERE id=?", params)
        self.conn.commit()
        return self.get_character(character_id)

    def list_characters(self, project_id: str, deleted: bool = False) -> list[dict[str, Any]]:
        """The project's live cast (characters, places and objects); with
        `deleted=True`, the deleted entries that can still be restored."""
        rows = self.conn.execute(
            f"SELECT id FROM characters WHERE project_id=? AND deleted_at IS {'NOT ' if deleted else ''}NULL "
            "ORDER BY created_at ASC", (project_id,)
        ).fetchall()
        return [self.get_character(r["id"]) for r in rows]

    def delete_character(self, character_id: str) -> dict[str, Any]:
        """Take a cast entry out of the cast (recoverable): it no longer
        answers to its @mention nor shows in its groups, but productions
        and lineage that name it still resolve, and `restore_character`
        brings it back as it was."""
        char = self.get_character(character_id)
        if not char.get("deleted_at"):
            self.conn.execute("UPDATE characters SET deleted_at=?, updated_at=? WHERE id=?",
                              (now_iso(), now_iso(), character_id))
            self.conn.commit()
        return self.get_character(character_id)

    def restore_character(self, character_id: str) -> dict[str, Any]:
        char = self.get_character(character_id)
        if not char.get("deleted_at"):
            return char
        if any(c["name"].lower() == char["name"].lower() for c in self.list_characters(char["project_id"])):
            raise ValueError(f"this project already has someone called '{char['name']}' again; rename that one first")
        self.conn.execute("UPDATE characters SET deleted_at=NULL, updated_at=? WHERE id=?", (now_iso(), character_id))
        self.conn.commit()
        return self.get_character(character_id)

    def delete_group(self, group_id: str) -> dict[str, Any]:
        """Delete a group (its members stay in the cast)."""
        group = self.get_group(group_id)
        self.conn.execute("DELETE FROM groups WHERE id=?", (group_id,))
        self.conn.commit()
        return group

    # -------------------------------------------------------------- groups
    def _check_group_fields(self, project_id: str, fields: dict[str, Any]) -> None:
        allowed = {"concept", "member_ids", "logo_asset_id", "colours", "name"}
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown group field(s): {', '.join(sorted(unknown))}; allowed: {', '.join(sorted(allowed))}")
        for cid in fields.get("member_ids") or []:
            char = self.get_character(cid)
            if char["project_id"] != project_id:
                raise ValueError(f"character {cid} belongs to another project")
            if char["element"] != "character":
                raise ValueError(f"{char['name']} is a {char['element']}, not a character: groups are made of characters")
        if len(set(fields.get("member_ids") or [])) != len(fields.get("member_ids") or []):
            raise ValueError("member_ids lists a character twice")
        colours = fields.get("colours")
        if colours is not None and (not isinstance(colours, list) or not all(isinstance(c, str) and _HEX_RE.match(c) for c in colours)):
            raise ValueError("colours must be a list of hex colours like '#ff4d8d'")
        if fields.get("logo_asset_id"):
            if self.get_asset(fields["logo_asset_id"])["kind"] != "image":
                raise ValueError("logo_asset_id must be an image asset")

    def create_group(self, project_id: str, name: str, **fields: Any) -> dict[str, Any]:
        self.get_project(project_id)
        if not isinstance(name, str) or not name.strip():
            raise ValueError("a group needs a non-empty name")
        name = name.strip()[:80]
        self._check_group_fields(project_id, fields)
        gid = new_id("grp")
        ts = now_iso()
        self.conn.execute(
            """INSERT INTO groups (id, project_id, name, concept, member_ids_json,
                logo_asset_id, colours_json, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                gid, project_id, name, fields.get("concept"),
                dumps(fields.get("member_ids", [])), fields.get("logo_asset_id"),
                dumps(fields.get("colours", [])), ts, ts,
            ),
        )
        self.conn.commit()
        return self.get_group(gid)

    def get_group(self, group_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM groups WHERE id=?", (group_id,)).fetchone()
        if not row:
            raise NotFound("group", group_id)
        d = row_to_dict(row)
        gone = {r["id"] for r in self.conn.execute(
            "SELECT id FROM characters WHERE project_id=? AND deleted_at IS NOT NULL", (d["project_id"],)).fetchall()}
        d["member_ids"] = [m for m in loads(d.pop("member_ids_json"), []) if m not in gone]
        d["colours"] = loads(d.pop("colours_json"), [])
        return d

    def update_group(self, group_id: str, **fields: Any) -> dict[str, Any]:
        group = self.get_group(group_id)
        self._check_group_fields(group["project_id"], fields)
        cols, params = [], []
        for key in ("name", "concept", "logo_asset_id"):
            if key in fields and fields[key] is not None:
                cols.append(f"{key}=?")
                params.append(fields[key])
        for key, col in (("member_ids", "member_ids_json"), ("colours", "colours_json")):
            if key in fields and fields[key] is not None:
                cols.append(f"{col}=?")
                params.append(dumps(fields[key]))
        cols.append("updated_at=?")
        params.append(now_iso())
        params.append(group_id)
        self.conn.execute(f"UPDATE groups SET {', '.join(cols)} WHERE id=?", params)
        self.conn.commit()
        return self.get_group(group_id)

    def list_groups(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id FROM groups WHERE project_id=? ORDER BY created_at ASC", (project_id,)
        ).fetchall()
        return [self.get_group(r["id"]) for r in rows]

    # -------------------------------------------------------- style presets
    @staticmethod
    def _preset_view(row: Any) -> dict[str, Any]:
        d = row_to_dict(row)
        d["defaults"] = loads(d.pop("defaults_json"), {})
        d["palette"] = loads(d.pop("palette_json", None), [])
        d["motion"] = loads(d.pop("motion_json", None), {})
        d["typography"] = loads(d.pop("typography_json", None), {})
        d["quality"] = int(d.get("quality") or 0)
        d["sections"] = loads(d.pop("sections_json", None), {})
        d["variants"] = loads(d.pop("variants_json", None), {})
        d["meta"] = loads(d.pop("meta_json", None), {})
        return d

    def list_style_presets(self, project_id: str | None = None, *, library: str | bool | None = None) -> list[dict[str, Any]]:
        """The studio's cards (built-in, custom and variants). ``library`` adds the imported direction cards: True for all of
        them, a source name ("lemo-opuscar", "mg-styles-15") for one library; they are left out by default so the pickers
        that existed before keep their short list."""
        rows = self.conn.execute(
            "SELECT * FROM style_presets WHERE is_builtin=1 OR project_id=? OR (project_id IS NULL AND is_builtin=0) "
            "ORDER BY is_builtin DESC, created_at ASC",
            (project_id,),
        ).fetchall()
        cards = [self._preset_view(r) for r in rows]
        if library is True:
            return cards
        if isinstance(library, str) and library:
            return [c for c in cards if not c.get("source") or c.get("source") == library]
        return [c for c in cards if not c.get("source")]

    def search_style_cards(self, query: str = "", *, source: str | None = None, category: str | None = None, project_id: str | None = None,
                           limit: int = 100) -> list[dict[str, Any]]:
        """Cards of every kind that mention each word of ``query`` (name, category, line, uses, sections), best first."""
        words = [w for w in re.split(r"\s+", (query or "").lower().strip()) if w]
        found: list[tuple[int, dict[str, Any]]] = []
        for card in self.list_style_presets(project_id, library=True):
            if source and card.get("source") != source:
                continue
            if category and category.lower() not in (card.get("category") or "").lower():
                continue
            meta = card.get("meta") or {}
            head = " ".join([card["name"], meta.get("name_alt", ""), card.get("category") or "", meta.get("line", ""), " ".join(meta.get("uses", [])),
                             card.get("slug") or "", card.get("technique") or ""]).lower()
            body = " ".join(s.get("text", "") for s in card["sections"].values()).lower() if words else ""
            score, ok = 0, True
            for w in words:
                if w in head:
                    score += 10 if w in card["name"].lower() else 4
                elif w in body:
                    score += 1
                else:
                    ok = False
                    break
            if ok:
                found.append((score, card))
        found.sort(key=lambda item: (-item[0], item[1].get("source") or "", item[1]["name"].lower()))
        return [c for _, c in found[:limit]]

    def get_style_preset(self, preset_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM style_presets WHERE id=?", (preset_id,)).fetchone()
        if not row:
            raise NotFound("style_preset", preset_id)
        return self._preset_view(row)

    def create_style_preset(self, name: str, *, project_id: str | None = None, prompt_prefix: str = "", prompt_suffix: str = "",
                            negative: str = "", defaults: dict[str, Any] | None = None, notes: str = "", **card: Any) -> dict[str, Any]:
        """A custom style card. `card` takes the graphic fields (technique, palette, motion, signature_transition,
        quality, pitfalls, typography), already validated by `motion_graphics.clean_card_fields`."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("a style card needs a non-empty name")
        name = name.strip()[:80]
        taken = self.conn.execute("SELECT 1 FROM style_presets WHERE lower(name)=lower(?) AND (is_builtin=1 OR project_id IS ?)",
                                  (name, project_id)).fetchone()
        if taken:
            raise ValueError(f"there is already a style card named '{name}'")
        if project_id:
            self.get_project(project_id)
        preset_id = new_id("sp")
        self.conn.execute(
            """INSERT INTO style_presets (id, project_id, name, prompt_prefix, prompt_suffix, negative, defaults_json, notes,
               is_builtin, created_at, technique, palette_json, motion_json, signature_transition, quality, pitfalls, typography_json,
               slug, source, category, license, attribution, source_url, sections_json, variants_json, meta_json, based_on)
               VALUES (?,?,?,?,?,?,?,?,0,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (preset_id, project_id, name, prompt_prefix, prompt_suffix, negative, dumps(defaults or {}), notes, now_iso(),
             card.get("technique"), dumps(card.get("palette") or []), dumps(card.get("motion") or {}), card.get("signature_transition"),
             int(card.get("quality") or 0), card.get("pitfalls"), dumps(card.get("typography") or {}),
             card.get("slug"), card.get("source"), card.get("category"), card.get("license"), card.get("attribution"), card.get("source_url"),
             dumps(card.get("sections") or {}), dumps(card.get("variants") or {}), dumps(card.get("meta") or {}), card.get("based_on")),
        )
        self.conn.commit()
        return self.get_style_preset(preset_id)

    def update_style_preset(self, preset_id: str, **fields: Any) -> dict[str, Any]:
        """Change a custom style card (a built-in one is read-only: duplicate it first)."""
        current = self.get_style_preset(preset_id)
        if current["is_builtin"]:
            raise ValueError("a built-in style card cannot be edited: create your own from it (studio_style_cards action 'create' with from_card)")
        columns = {"name": "name", "prompt_prefix": "prompt_prefix", "prompt_suffix": "prompt_suffix", "negative": "negative", "notes": "notes",
                   "technique": "technique", "signature_transition": "signature_transition", "quality": "quality", "pitfalls": "pitfalls",
                   "category": "category", "based_on": "based_on"}
        json_columns = {"palette": "palette_json", "motion": "motion_json", "typography": "typography_json", "defaults": "defaults_json",
                        "sections": "sections_json", "variants": "variants_json", "meta": "meta_json"}
        sets, values = [], []
        for key, value in fields.items():
            if key in columns:
                if key == "name":
                    value = str(value or "").strip()[:80]
                    if not value:
                        raise ValueError("a style card needs a non-empty name")
                sets.append(f"{columns[key]}=?")
                values.append(value)
            elif key in json_columns:
                sets.append(f"{json_columns[key]}=?")
                values.append(dumps(value if value is not None else ([] if key == "palette" else {})))
            else:
                raise ValueError(f"unknown style card field '{key}'")
        if sets:
            self.conn.execute(f"UPDATE style_presets SET {', '.join(sets)} WHERE id=?", (*values, preset_id))
            self.conn.commit()
        return self.get_style_preset(preset_id)

    def import_direction_cards(self, cards: list[dict[str, Any]], *, project_id: str | None = None) -> dict[str, Any]:
        """Add direction cards parsed from a local checkout of a style library (see style_cards.parse_*_folder). The packaged
        library already holds its own copy of the same cards, so a card whose source and slug are packaged is skipped; others are
        added as editable cards (or updated when imported before). Returns {added, updated, skipped: [slug]}."""
        packaged = {style_cards.card_id(c) for c in style_cards.load_library()["cards"]}
        added, updated, skipped = [], [], []
        for card in cards:
            if style_cards.card_id(card) in packaged:
                skipped.append(card["slug"])
                continue
            meta = {k: v for k, v in {**(card.get("meta") or {}), "line": card.get("line"), "uses": card.get("uses"), "summary": card.get("summary"),
                                      "name_alt": card.get("name_alt"), "lang": card.get("lang"), "extra": card.get("extra"),
                                      "source_commit": card.get("source_commit")}.items() if v not in (None, "", [], {})}
            existing = self.conn.execute("SELECT id FROM style_presets WHERE source=? AND slug=? AND is_builtin=0 AND project_id IS ?",
                                         (card["source"], card["slug"], project_id)).fetchone()
            if existing:
                self.conn.execute("UPDATE style_presets SET name=?, technique=?, pitfalls=?, category=?, license=?, attribution=?, source_url=?, "
                                  "sections_json=?, variants_json=?, meta_json=? WHERE id=?",
                                  (card["name"], card.get("technique"), card.get("pitfalls"), card.get("category"), card["license"], card["attribution"],
                                   card.get("source_url"), dumps(card["sections"]), dumps(card.get("variants") or {}), dumps(meta), existing["id"]))
                updated.append(card["slug"])
                continue
            taken = self.conn.execute("SELECT 1 FROM style_presets WHERE lower(name)=lower(?) AND (is_builtin=1 OR project_id IS ?)",
                                      (card["name"], project_id)).fetchone()
            name = card["name"] if not taken else f"{card['name']} ({card['source']})"
            self.conn.execute(
                """INSERT INTO style_presets (id, project_id, name, prompt_prefix, prompt_suffix, negative, defaults_json, notes, is_builtin, created_at,
                   technique, palette_json, pitfalls, slug, source, category, license, attribution, source_url, sections_json, variants_json, meta_json)
                   VALUES (?,?,?,'','','','{}','',0,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (new_id("sp"), project_id, name[:80], now_iso(), card.get("technique"), dumps([]), card.get("pitfalls"), card["slug"], card["source"],
                 card.get("category"), card["license"], card["attribution"], card.get("source_url"), dumps(card["sections"]),
                 dumps(card.get("variants") or {}), dumps(meta)))
            added.append(card["slug"])
        self.conn.commit()
        return {"added": added, "updated": updated, "skipped": skipped}

    def delete_style_preset(self, preset_id: str) -> None:
        current = self.get_style_preset(preset_id)
        if current["is_builtin"]:
            raise ValueError("a built-in style card cannot be deleted")
        self.conn.execute("DELETE FROM style_presets WHERE id=?", (preset_id,))
        self.conn.commit()

    # -------------------------------------------------------------- boards
    # -------------------------------------------------------------- spaces
    # A Space is a node canvas (spaces.py): `graph` is what the person draws
    # (nodes, wires, positions) and saves with an optimistic `version`;
    # `state` is what runs write (per node: status, jobs, outputs, history),
    # kept apart so a run never fights an edit of the canvas.
    def render_timings(self, limit: int = 600) -> dict[str, list[float]]:
        """Seconds each recent render took, by template (from the recipes):
        what an estimate of a run is made from."""
        out: dict[str, list[float]] = {}
        rows = self.conn.execute("SELECT recipe_json FROM assets WHERE recipe_json IS NOT NULL AND source != 'import' "
                                 "ORDER BY created_at DESC LIMIT ?", (int(limit),)).fetchall()
        for r in rows:
            rec = loads(r["recipe_json"], None) or {}
            t, el = rec.get("template"), rec.get("elapsed_s")
            if t and isinstance(el, (int, float)) and el > 0:
                out.setdefault(str(t), []).append(float(el))
        return out

    def create_space(self, project_id: str, name: str, graph: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        self.get_project(project_id)
        name = (name or "").strip()[:80] or "Space"
        sid = new_id("space")
        ts = now_iso()
        self.conn.execute(
            "INSERT INTO spaces (id, project_id, name, graph_json, state_json, version, created_at, updated_at)"
            " VALUES (?,?,?,?,'{}',1,?,?)",
            (sid, project_id, name, dumps(graph or {"nodes": [], "edges": []}), ts, ts),
        )
        self.conn.commit()
        return self.get_space(sid)

    def get_space(self, space_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM spaces WHERE id=?", (space_id,)).fetchone()
        if not row:
            raise NotFound("space", space_id)
        d = row_to_dict(row)
        d["graph"] = loads(d.pop("graph_json"), {}) or {"nodes": [], "edges": []}
        d["state"] = loads(d.pop("state_json"), {}) or {}
        return d

    def list_spaces(self, project_id: str, deleted: bool = False) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            f"SELECT id FROM spaces WHERE project_id=? AND deleted_at IS {'NOT ' if deleted else ''}NULL "
            "ORDER BY updated_at DESC", (project_id,)).fetchall()
        return [self.get_space(r["id"]) for r in rows]

    def save_space_graph(self, space_id: str, graph: dict[str, Any], version: Optional[int] = None,
                         name: Optional[str] = None) -> dict[str, Any]:
        """Replace the drawn graph. With `version`, refused (ValueError
        'stale') when someone saved a newer one in between."""
        current = self.get_space(space_id)
        if version is not None and int(version) != int(current["version"]):
            raise ValueError(f"stale: the space is at version {current['version']}, not {version}")
        self.conn.execute("UPDATE spaces SET graph_json=?, version=version+1, updated_at=?"
                          + (", name=?" if name else "") + " WHERE id=?",
                          (dumps(graph), now_iso(), *( [name.strip()[:80]] if name else []), space_id))
        self.conn.commit()
        return self.get_space(space_id)

    def patch_space_state(self, space_id: str, node_id: str, patch: Optional[dict[str, Any]]) -> dict[str, Any]:
        """Merge `patch` into one node's run state (None removes it)."""
        with self._space_lock:
            state = self.get_space(space_id)["state"]
            if patch is None:
                state.pop(node_id, None)
            else:
                state[node_id] = {**(state.get(node_id) or {}), **patch}
            self.conn.execute("UPDATE spaces SET state_json=?, updated_at=? WHERE id=?", (dumps(state), now_iso(), space_id))
            self.conn.commit()
            return state

    def delete_space(self, space_id: str) -> dict[str, Any]:
        self.get_space(space_id)
        self.conn.execute("UPDATE spaces SET deleted_at=?, updated_at=? WHERE id=?", (now_iso(), now_iso(), space_id))
        self.conn.commit()
        return self.get_space(space_id)

    def restore_space(self, space_id: str) -> dict[str, Any]:
        self.get_space(space_id)
        self.conn.execute("UPDATE spaces SET deleted_at=NULL, updated_at=? WHERE id=?", (now_iso(), space_id))
        self.conn.commit()
        return self.get_space(space_id)

    def create_board(self, project_id: str, name: str, kind: str = "moodboard") -> dict[str, Any]:
        self.get_project(project_id)
        if not isinstance(name, str) or not name.strip():
            raise ValueError("a board needs a name")
        if kind not in ("moodboard", "storyboard", "shotlist"):
            raise ValueError("board kind must be moodboard, storyboard or shotlist")
        name = name.strip()[:80]
        bid = new_id("board")
        ts = now_iso()
        self.conn.execute(
            "INSERT INTO boards (id, project_id, name, kind, items_json, created_at, updated_at)"
            " VALUES (?,?,?,?,'[]',?,?)",
            (bid, project_id, name, kind, ts, ts),
        )
        self.conn.commit()
        return self.get_board(bid)

    def get_board(self, board_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM boards WHERE id=?", (board_id,)).fetchone()
        if not row:
            raise NotFound("board", board_id)
        d = row_to_dict(row)
        d["items"] = loads(d.pop("items_json"), [])
        return d

    def update_board(self, board_id: str, name: str | None = None, kind: str | None = None) -> dict[str, Any]:
        self.get_board(board_id)
        if name is not None and not name.strip():
            raise ValueError("a board needs a name")
        if kind is not None and kind not in ("moodboard", "storyboard", "shotlist"):
            raise ValueError("board kind must be moodboard, storyboard or shotlist")
        if name is not None:
            self.conn.execute("UPDATE boards SET name=?, updated_at=? WHERE id=?", (name.strip()[:80], now_iso(), board_id))
        if kind is not None:
            self.conn.execute("UPDATE boards SET kind=?, updated_at=? WHERE id=?", (kind, now_iso(), board_id))
        self.conn.commit()
        return self.get_board(board_id)

    def delete_board(self, board_id: str) -> None:
        self.get_board(board_id)
        self.conn.execute("DELETE FROM boards WHERE id=?", (board_id,))
        self.conn.commit()

    def update_board_items(self, board_id: str, items: list[dict[str, Any]]) -> dict[str, Any]:
        board = self.get_board(board_id)
        if not isinstance(items, list) or len(items) > 500:
            raise ValueError("items must be a list of at most 500 {asset_id, note} objects")
        clean = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("asset_id"), str):
                raise ValueError("every board item needs an 'asset_id'")
            asset = self.get_asset(item["asset_id"])
            if asset["project_id"] != board["project_id"]:
                raise ValueError(f"asset {asset['id']} belongs to another project")
            clean.append({"asset_id": asset["id"], "note": str(item.get("note") or "")[:500]})
        items = clean
        self.conn.execute(
            "UPDATE boards SET items_json=?, updated_at=? WHERE id=?",
            (dumps(items), now_iso(), board_id),
        )
        self.conn.commit()
        return self.get_board(board_id)

    def list_boards(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id FROM boards WHERE project_id=? ORDER BY created_at ASC", (project_id,)
        ).fetchall()
        return [self.get_board(r["id"]) for r in rows]

    # ----------------------------------------------------------- timelines
    def create_timeline(self, project_id: str, name: str, aspect: str = "9:16", fps: int = 30, **fields: Any) -> dict[str, Any]:
        tid = new_id("tl")
        ts = now_iso()
        wh = {"9:16": (1080, 1920), "16:9": (1920, 1080), "1:1": (1080, 1080)}.get(aspect, (1080, 1920))
        width = fields.get("width", wh[0])
        height = fields.get("height", wh[1])
        self.conn.execute(
            """INSERT INTO timelines (id, project_id, name, aspect, fps, width, height,
                audio_asset_id, tracks_json, finishing_json, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                tid, project_id, name, aspect, fps, width, height,
                fields.get("audio_asset_id"), dumps(fields.get("tracks", [])),
                dumps(fields.get("finishing", {})), ts, ts,
            ),
        )
        self.conn.commit()
        return self.get_timeline(tid)

    def get_timeline(self, timeline_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM timelines WHERE id=?", (timeline_id,)).fetchone()
        if not row:
            raise NotFound("timeline", timeline_id)
        d = row_to_dict(row)
        d["tracks"] = loads(d.pop("tracks_json"), [])
        d["finishing"] = loads(d.pop("finishing_json", None), {})
        return d

    def update_timeline(self, timeline_id: str, **fields: Any) -> dict[str, Any]:
        self.get_timeline(timeline_id)
        cols, params = [], []
        for key in ("name", "aspect", "fps", "width", "height", "audio_asset_id"):
            if key in fields and fields[key] is not None:
                cols.append(f"{key}=?")
                params.append(fields[key])
        if "tracks" in fields and fields["tracks"] is not None:
            cols.append("tracks_json=?")
            params.append(dumps(fields["tracks"]))
        if "finishing" in fields and fields["finishing"] is not None:
            cols.append("finishing_json=?")
            params.append(dumps(fields["finishing"]))
        cols.append("updated_at=?")
        params.append(now_iso())
        params.append(timeline_id)
        self.conn.execute(f"UPDATE timelines SET {', '.join(cols)} WHERE id=?", params)
        self.conn.commit()
        return self.get_timeline(timeline_id)

    def list_timelines(self, project_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id FROM timelines WHERE project_id=? ORDER BY created_at DESC", (project_id,)
        ).fetchall()
        return [self.get_timeline(r["id"]) for r in rows]

    # ---------------------------------------------------------------- jobs
    def create_job(self, type_: str, lane: str, params: dict[str, Any], inputs: dict[str, Any] | None = None,
                    project_id: str | None = None, state: str = "queued") -> dict[str, Any]:
        jid = new_id("job")
        ts = now_iso()
        self.conn.execute(
            """INSERT INTO jobs (id, project_id, type, lane, params_json, inputs_json,
                state, progress, message, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,0.0,NULL,?,?)""",
            (jid, project_id, type_, lane, dumps(params), dumps(inputs or {}), state, ts, ts),
        )
        self.conn.commit()
        return self.get_job(jid)

    def get_job(self, job_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not row:
            raise NotFound("job", job_id)
        d = row_to_dict(row)
        d["params"] = loads(d.pop("params_json"), {})
        d["inputs"] = loads(d.pop("inputs_json"), {})
        d["outputs"] = loads(d.pop("outputs_json"), None)
        d["comfy_submission"] = loads(d.pop("comfy_submission_json"), None)
        d["cancel_requested"] = bool(d.get("cancel_requested"))
        return d

    def retry_lineage(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        """This attempt first, followed by compatible attempts of the same job."""
        attempts = []
        seen = set()
        while job["id"] not in seen:
            attempts.append(job)
            seen.add(job["id"])
            params = job["params"] or {}
            parent_id = params.get("retry_of")
            if not parent_id or params.get("retry_fresh"):
                break
            try:
                parent = self.get_job(parent_id)
            except NotFound:
                break
            if (parent["type"], parent["project_id"]) != (job["type"], job["project_id"]):
                break
            job = parent
        return attempts

    def job_assets(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT id FROM assets WHERE project_id=? AND json_extract(recipe_json, '$.job_id')=? "
            "ORDER BY created_at, id", (job["project_id"], job["id"]),
        )
        assets = []
        for row in rows:
            try:
                asset = self.get_asset(row["id"])
            except NotFound:
                continue
            if (self.data_dir / asset["file_path"]).is_file():
                assets.append(asset)
        return assets

    def list_jobs(self, state: str | None = None, limit: int = 10, offset: int = 0,
                  project_id: str | None = None) -> dict[str, Any]:
        limit = max(1, min(int(limit), 50))
        offset = max(0, int(offset))
        states = ("queued", "waiting_gpu", "running", "done", "failed", "cancelled", "active")
        if state and state not in states:
            raise ValueError(f"unknown job state '{state}'; use one of {', '.join(states)}")
        sql = "SELECT id FROM jobs WHERE 1=1"
        params: list[Any] = []
        if state == "active":
            sql += " AND state IN ('queued','waiting_gpu','running')"
        elif state:
            sql += " AND state=?"
            params.append(state)
        if project_id:
            sql += " AND project_id=?"
            params.append(project_id)
        sql += " ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?"
        params += [limit + 1, offset]
        rows = self.conn.execute(sql, params).fetchall()
        items = [self.get_job(r["id"]) for r in rows[:limit]]
        has_more = len(rows) > limit
        return {"items": items, "has_more": has_more, "next_offset": offset + limit if has_more else None}

    def count_jobs(self, states: Iterable[str]) -> dict[str, int]:
        """How many jobs are in each of `states` (no page limit)."""
        states = list(states)
        counts = {st: 0 for st in states}
        if states:
            rows = self.conn.execute(
                f"SELECT state, COUNT(*) AS n FROM jobs WHERE state IN ({','.join('?' * len(states))}) GROUP BY state",
                states).fetchall()
            counts.update({r["state"]: r["n"] for r in rows})
        return counts

    def count_projects(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM projects WHERE deleted_at IS NULL").fetchone()[0]

    def update_job(self, job_id: str, **fields: Any) -> dict[str, Any]:
        self.get_job(job_id)
        cols, params = [], []
        for key in ("state", "progress", "message", "backend", "log_excerpt", "started_at", "finished_at", "cancel_requested"):
            if key in fields and fields[key] is not None:
                cols.append(f"{key}=?")
                params.append(fields[key])
        if "outputs" in fields and fields["outputs"] is not None:
            cols.append("outputs_json=?")
            params.append(dumps(fields["outputs"]))
        cols.append("updated_at=?")
        params.append(now_iso())
        params.append(job_id)
        self.conn.execute(f"UPDATE jobs SET {', '.join(cols)} WHERE id=?", params)
        self.conn.commit()
        return self.get_job(job_id)

    def record_comfy_submission(self, job_id: str, receipt: dict[str, Any]) -> None:
        """Commit before GPU submission; a failed commit must prevent the POST."""
        self.get_job(job_id)
        try:
            self.conn.execute("UPDATE jobs SET comfy_submission_json=?, updated_at=? WHERE id=?",
                              (dumps(receipt), now_iso(), job_id))
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

    def requeue_running_jobs(self, *, types: tuple[str, ...] = (), exclude_types: tuple[str, ...] = (),
                             only_ids: Iterable[str] | None = None) -> int:
        """Recover interrupted work belonging to this runtime only."""
        ts = now_iso()
        scope = ""
        if types:
            scope += f" AND type IN ({','.join('?' * len(types))})"
        if exclude_types:
            scope += f" AND type NOT IN ({','.join('?' * len(exclude_types))})"
        limits = (*types, *exclude_types)
        if only_ids is not None:
            scope += " AND id IN (SELECT value FROM json_each(?))"
            limits += (dumps(sorted(only_ids)),)
        with self.conn as conn:
            conn.execute(
                "UPDATE jobs SET state='cancelled', message='cancelled', finished_at=?, updated_at=? "
                "WHERE state IN ('running','waiting_gpu') AND cancel_requested=1 "
                # an image job that may already be on the GPU is held below, whatever the user asked
                "AND NOT (type IN ('generate_image','edit_image') AND comfy_submission_json IS NOT NULL)" + scope,
                (ts, ts, *limits),
            )
            # Legacy running image jobs have no receipt: absence is not proof that
            # their POST never happened. Keep the old state enum for UI compatibility.
            conn.execute(
                "UPDATE jobs SET state='failed', message='outcome_unknown: interrupted image job; "
                "not resubmitted automatically', finished_at=?, updated_at=? "
                "WHERE type IN ('generate_image','edit_image') AND "
                "(state='running' OR (state IN ('queued','waiting_gpu') AND comfy_submission_json IS NOT NULL))" + scope,
                (ts, ts, *limits),
            )
            cur = conn.execute(
                "UPDATE jobs SET state='queued', progress=0.0, message='requeued after restart', cancel_requested=0, updated_at=? "
                "WHERE state IN ('running','waiting_gpu')" + scope,
                (ts, *limits),
            )
        return cur.rowcount

    def request_cancel(self, job_id: str) -> dict[str, Any]:
        """Queued/waiting jobs are cancelled at once; a running job is
        flagged and its handler stops at the next checkpoint."""
        self.get_job(job_id)
        now = now_iso()
        # conditional updates: a worker claiming the job at the same moment
        # either sees it cancelled or the running job sees the flag
        cur = self.conn.execute(
            "UPDATE jobs SET state='cancelled', message='cancelled before it started', finished_at=?, updated_at=? "
            "WHERE id=? AND state IN ('queued','waiting_gpu')", (now, now, job_id))
        if not cur.rowcount:
            self.conn.execute(
                "UPDATE jobs SET cancel_requested=1, message='cancelling...', updated_at=? WHERE id=? AND state='running'",
                (now, job_id))
        self.conn.commit()
        return self.get_job(job_id)

    def transition_job(self, job_id: str, to_state: str, from_states: tuple[str, ...], message: str) -> bool:
        """Move a job to `to_state` only if it is still in one of `from_states`
        (a queue claim or a retry must not undo a cancel). True if it moved."""
        now = now_iso()
        extra = ", started_at=?" if to_state == "running" and "queued" in from_states else ""
        params: list[Any] = [to_state, message, now] + ([now] if extra else [])
        cur = self.conn.execute(
            f"UPDATE jobs SET state=?, message=?, updated_at=?{extra} "
            f"WHERE id=? AND state IN ({','.join('?' * len(from_states))})",
            [*params, job_id, *from_states])
        self.conn.commit()
        return cur.rowcount == 1

    def is_cancel_requested(self, job_id: str) -> bool:
        row = self.conn.execute("SELECT cancel_requested, state FROM jobs WHERE id=?", (job_id,)).fetchone()
        return bool(row and (row["cancel_requested"] or row["state"] == "cancelled"))

    def next_queued_job(self, lane: str, types: Optional[tuple[str, ...]] = None,
                        exclude_types: Optional[tuple[str, ...]] = None,
                        skip_ids: Optional[set[str]] = None) -> Optional[dict[str, Any]]:
        """The oldest queued job of a lane; `types` keeps only those job
        types, `exclude_types` skips them (the orchestrator worker takes
        production jobs stored on the cpu lane, the cpu worker leaves them)."""
        sql = "SELECT id FROM jobs WHERE lane=? AND state='queued'"
        params: list[Any] = [lane]
        if types:
            sql += f" AND type IN ({','.join('?' * len(types))})"
            params += list(types)
        if exclude_types:
            sql += f" AND type NOT IN ({','.join('?' * len(exclude_types))})"
            params += list(exclude_types)
        if skip_ids:
            sql += f" AND id NOT IN ({','.join('?' * len(skip_ids))})"
            params += sorted(skip_ids)
        row = self.conn.execute(sql + " ORDER BY created_at ASC, id ASC LIMIT 1", params).fetchone()
        return self.get_job(row["id"]) if row else None

    # ------------------------------------------------------- studio voices
    def create_studio_voice(
        self, name: str, engine_id: str, voice_ref: str | None = None, sample_path: str | None = None,
        language: str | None = None, cloned: bool = False, reference_transcript: str | None = None,
        quality: dict[str, Any] | None = None, tags: list[str] | None = None, notes: str | None = None,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("a voice needs a non-empty name")
        if project_id:
            self.get_project(project_id)
        vid = new_id("voice")
        now = now_iso()
        self.conn.execute(
            """INSERT INTO studio_voices
               (id, project_id, name, engine_id, voice_ref, sample_path, language, cloned,
                reference_transcript, quality_json, presets_json, tags_json, notes, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (vid, project_id, name.strip()[:120], engine_id, voice_ref, sample_path, language,
             1 if cloned else 0, reference_transcript, dumps(quality or {}), dumps([]), dumps(tags or []),
             notes, now, now),
        )
        self.conn.commit()
        return self.get_studio_voice(vid)

    def get_studio_voice(self, voice_id: str) -> dict[str, Any]:
        row = self.conn.execute("SELECT * FROM studio_voices WHERE id=?", (voice_id,)).fetchone()
        if not row:
            raise NotFound("voice", voice_id)
        d = row_to_dict(row)
        d["cloned"] = bool(d["cloned"])
        d["quality"] = loads(d.pop("quality_json"), {})
        d["presets"] = loads(d.pop("presets_json"), [])
        d["tags"] = loads(d.pop("tags_json"), [])
        return d

    def list_studio_voices(self, project_id: str | None = None, engine_id: str | None = None) -> list[dict[str, Any]]:
        sql = "SELECT id FROM studio_voices WHERE 1=1"
        args: list[Any] = []
        if project_id is not None:
            sql += " AND (project_id=? OR project_id IS NULL)"
            args.append(project_id)
        if engine_id:
            sql += " AND engine_id=?"
            args.append(engine_id)
        sql += " ORDER BY created_at DESC"
        rows = self.conn.execute(sql, args).fetchall()
        return [self.get_studio_voice(r["id"]) for r in rows]

    def update_studio_voice(self, voice_id: str, **fields: Any) -> dict[str, Any]:
        self.get_studio_voice(voice_id)
        cols, args = [], []
        json_fields = {"quality": "quality_json", "presets": "presets_json", "tags": "tags_json"}
        for key, value in fields.items():
            if key in json_fields:
                cols.append(f"{json_fields[key]}=?")
                args.append(dumps(value))
            elif key in ("name", "engine_id", "voice_ref", "sample_path", "language", "reference_transcript", "notes"):
                cols.append(f"{key}=?")
                args.append(value)
            elif key == "cloned":
                cols.append("cloned=?")
                args.append(1 if value else 0)
        if not cols:
            return self.get_studio_voice(voice_id)
        cols.append("updated_at=?")
        args.append(now_iso())
        args.append(voice_id)
        self.conn.execute(f"UPDATE studio_voices SET {', '.join(cols)} WHERE id=?", args)
        self.conn.commit()
        return self.get_studio_voice(voice_id)

    def add_voice_preset(self, voice_id: str, preset: dict[str, Any]) -> dict[str, Any]:
        voice = self.get_studio_voice(voice_id)
        presets = [p for p in voice["presets"] if p.get("name") != preset.get("name")]
        presets.append(preset)
        return self.update_studio_voice(voice_id, presets=presets)

    def delete_studio_voice(self, voice_id: str) -> None:
        self.get_studio_voice(voice_id)
        self.conn.execute("DELETE FROM studio_voices WHERE id=?", (voice_id,))
        self.conn.commit()

    # --------------------------------------------------------- agent calls
    def record_agent_call(self, tool: str, args_summary: str, duration_ms: float, ok: bool, error: str | None = None) -> None:
        self.conn.execute(
            "INSERT INTO agent_calls (id, tool, args_summary, duration_ms, ok, error, created_at)"
            " VALUES (?,?,?,?,?,?,?)",
            (new_id("call"), tool, (args_summary or "")[:500], round(duration_ms, 1), 1 if ok else 0,
             (error or None) and error[:500], now_iso()),
        )
        self.conn.commit()

    def prune_agent_calls(self, keep: int = 5000) -> int:
        """Keep the newest `keep` rows of the assistant-activity log (it
        otherwise grows by one row per tool call, forever)."""
        cur = self.conn.execute(
            "DELETE FROM agent_calls WHERE id NOT IN (SELECT id FROM agent_calls ORDER BY created_at DESC LIMIT ?)",
            (max(1, int(keep)),))
        self.conn.commit()
        return cur.rowcount

    def list_agent_calls(self, limit: int = 20) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 100))
        rows = self.conn.execute(
            "SELECT * FROM agent_calls ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        out = []
        for r in rows:
            d = row_to_dict(r)
            d["ok"] = bool(d["ok"])
            out.append(d)
        return out


def _rollback_on_error(fn):
    """A method that fails half-way (a NotFound after an UPDATE, a constraint
    error) must not leave its thread's implicit transaction open: the
    connection would hold SQLite's write lock until that pool thread happens
    to commit something else - every other writer times out meanwhile - and
    that later commit would save the half-applied change."""
    @functools.wraps(fn)
    def wrapper(self: "Store", *args: Any, **kwargs: Any) -> Any:
        try:
            return fn(self, *args, **kwargs)
        except BaseException:
            conn = self.conn
            if conn.in_transaction:
                conn.rollback()
            raise
    return wrapper


for _name, _value in list(vars(Store).items()):
    if callable(_value) and not isinstance(_value, (staticmethod, classmethod, type)) and _name != "__init__":
        setattr(Store, _name, _rollback_on_error(_value))
