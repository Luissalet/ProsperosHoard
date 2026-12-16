"""Resolve saved family items without reading or sending their creative text."""

from dataclasses import dataclass
from pathlib import Path
import re
from urllib.parse import quote

from .hoard_link import fam_open

SCOPE = {"sphere": "personal"}
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9 _.-]{0,159}")
PROJECT_VIEWS = {
    "character": ("get_character", "cast"),
    "space": ("get_space", "spaces"),
    "timeline": ("get_timeline", "timeline"),
    "board": ("get_board", "boards"),
}


@dataclass(frozen=True)
class Item:
    title: str
    route: str
    related: bool = False
    project: str | None = None


def address(uri):
    value = fam_open.parse(uri)
    if value and not value["locator"] and ID.fullmatch(value["id"]):
        return value
    return None


def _available(record):
    return not any(record.get(key) for key in ("private", "archived", "deleted_at", "is_template"))


def generation_item(store, kind, key):
    from . import productions

    key_part = quote(key, safe="")
    prefix = "/generation/?from=hoard#/"
    if kind == "production":
        state = productions.load_state(store.data_dir, key)
        if state.get("project_id") and store.get_project(state["project_id"]).get("deleted_at"):
            return None
        return Item(productions.display_name(state), prefix + "productions/" + key_part,
                    _available(state) and state.get("status") == "done")
    if kind == "project":
        row = store.get_project(key)
        if not row.get("deleted_at"):
            return Item(row["name"], prefix + "p/" + key_part, _available(row))
    if kind == "asset":
        row = store.get_asset(key)
        if not store.get_project(row["project_id"]).get("deleted_at"):
            return Item(row["name"], prefix + "asset/" + key_part)
    if kind in PROJECT_VIEWS:
        getter, section = PROJECT_VIEWS[kind]
        row = getattr(store, getter)(key)
        if row.get("deleted_at") or store.get_project(row["project_id"]).get("deleted_at"):
            return None
        project = quote(row["project_id"], safe="")
        return Item(row["name"], f"{prefix}p/{project}/{section}/{key_part}")
    return None


def sleeping_item(module, kind, key):
    """Where an item lives while its module is off: that page offers to start it and then shows the item."""
    section = {"generation": {"production": "productions", "project": "p", "asset": "asset"},
               "editing": {"production": "p", "project": "p", "render": "render"}}[module].get(kind)
    return Item("", f"/{module}/?from=hoard#/{section}/{quote(key, safe='')}") if section else None


def editing_item(services, kind, key):
    prefix = "/editing/?from=hoard#/"
    if kind in ("project", "production"):
        row = services.db.one("SELECT name FROM projects WHERE id = ?", (key,))
        return Item(row["name"], prefix + "p/" + quote(key, safe="")) if row else None
    if kind == "render":
        row = services.db.one(
            "SELECT r.path, r.project_id, p.name, p.is_template FROM renders r "
            "LEFT JOIN projects p ON p.id = r.project_id WHERE r.id = ?", (key,),
        )
        if row and Path(row["path"]).is_file():
            return Item(row["name"] or "", prefix + "render/" + quote(key, safe=""),
                        bool(row["name"]) and not row["is_template"],
                        row["project_id"] if row["name"] else None)
    return None
