"""Family addresses of the studio's work: the manifest patterns checked by the Hub's own resolver (the host declares the
ones of the editing module it hosts) and the page routes that open a project, a production or a render by id."""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
HUB = Path(os.environ.get("HOARD_HUB_DIR") or ROOT.parent / "Hoard Hub")
GUEST = ROOT / "compatibility" / "lumiere" / "faustus-plugin.json"

# (uri, locator, path expected under the host's address)
CASES = [
    ("hoard://prospero/project/p_12ab", None, "/generation/#/p/p_12ab"),
    ("hoard://prospero/production/night-walk", None, "/generation/#/productions/night-walk"),
    ("hoard://lumiere/project/7f3a", None, "/editing/#/p/7f3a"),
    ("hoard://lumiere/render/r%201", None, "/editing/api/renders/r%201/file"),
]
# (uri, where it opens instead): the host's home, or the guest's module page on the host
NOT_LINKED = [("hoard://prospero/character/c1", "/"), ("hoard://prospero/project/a/b", "/"), ("hoard://lumiere/preset/x", "/editing/")]
RESOLVER = r"""
import json, sys
sys.path.insert(0, sys.argv[1])
from hoard_link.hub.open_uri import declared_patterns, resolve
data = json.loads(sys.stdin.read())
host, guest = data["host"], data["guest"]
patterns, errors = declared_patterns(host.get("x-family") or {})
apps = [{"id": host["id"], "name": host["name"], "url": "http://app.test", "state": "running", "launchable": True,
         "family": host.get("x-family") or {}},
        {"id": guest["id"], "name": guest["name"], "url": "http://guest.test", "state": "down", "launchable": False,
         "family": guest.get("x-family") or {}}]
print(json.dumps({"patterns": len(patterns), "errors": errors,
                  "results": [resolve(c[0], c[1], apps) for c in data["cases"]]}))
"""


def _manifest(path: Path = ROOT / "faustus-plugin.json") -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _hub_resolve(tmp_path: Path, cases: list) -> dict:
    python = next((HUB / rel for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe",
                                         "venv/bin/python") if (HUB / rel).is_file()), None)
    if python is None or not (HUB / "hoard_link" / "hub" / "open_uri.py").is_file():
        pytest.skip("the Hub repository (with its venv) is not next to this one; set HOARD_HUB_DIR")
    script = tmp_path / "resolve_with_hub.py"
    script.write_text(RESOLVER, encoding="utf-8")
    payload = {"host": _manifest(), "guest": _manifest(GUEST), "cases": cases}
    out = subprocess.run([str(python), str(script), str(HUB)], input=json.dumps(payload), capture_output=True, text=True,
                         timeout=120, cwd=str(tmp_path))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_open_patterns_are_valid_for_the_hub(tmp_path):
    declared = _manifest()["x-family"]["open"]
    answer = _hub_resolve(tmp_path, [])
    assert answer["errors"] == [] and answer["patterns"] == len(declared) == 4
    assert _manifest(GUEST)["x-family"]["absorbed_by"]["module"] == "editing"         # what the guest's patterns assume


def test_each_uri_opens_the_exact_page(tmp_path):
    answer = _hub_resolve(tmp_path, [[u, loc] for u, loc, _ in CASES] + [[u, None] for u, _ in NOT_LINKED])
    results = answer["results"]
    for (uri, locator, path), res in zip(CASES, results):
        assert res["ok"] and res["exact"] and res["app"] == "prospero", (uri, res)
        assert res["url"] == "http://app.test" + path, (uri, locator, res["url"])
    for (uri, path), res in zip(NOT_LINKED, results[len(CASES):]):
        assert res["exact"] is False and res["url"] == "http://app.test" + path, uri


def test_the_routes_exist_in_the_interfaces():
    generation = (ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    assert 'if (parts[0] === "p" && parts[1]) return { projectId: parts[1]' in generation
    assert 'section === "productions") view = <ProductionsView key={route.arg || ""} />' in generation
    assert "base: '/generation/'" in (ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8").replace('"', "'")
    editing = (ROOT / "editing_frontend" / "src" / "App.jsx").read_text(encoding="utf-8")
    assert 'if (route.page === "p" && route.id) page = <Editor key={route.id} projectId={route.id} />' in editing
    assert "base: '/editing/'" in (ROOT / "editing_frontend" / "vite.config.js").read_text(encoding="utf-8")
    renders = (ROOT / "prosperos_hoard" / "editing" / "api" / "misc.py").read_text(encoding="utf-8")
    assert 'router = APIRouter(prefix="/api")' in renders and '@router.get("/renders/{render_id}/file")' in renders
    events = (ROOT / "prosperos_hoard" / "editing" / "jobevents.py").read_text(encoding="utf-8")
    assert 'f"hoard://lumiere/render/{render_id}"' in events                         # the URI the module already announces
    assert re.search(r'hoard://prospero/production/\{job\[.params.\]\[.slug.\]\}', (ROOT / "prosperos_hoard" / "jobevents.py").read_text(encoding="utf-8"))