"""Verify the public entry signatures using the same renderers as the module servers."""
import hashlib
import json
from pathlib import Path

from prosperos_hoard.editing.hoard_link.copilot import inject_launcher
from prosperos_hoard.studio_response import HTML


def module_inserts(module):
    template = b"<head></head><body>#</body>"
    parser = HTML(module, 8815)
    parser.feed((inject_launcher(template) if module == "editing" else template).decode())
    parser.close()
    head, body = "".join(parser.parts).split("</head><body>")
    start, end = body.removesuffix("</body>").split("#")
    fragments = {"head_start": head.removeprefix("<head>"), "body_start": start, "body_end": end}
    return {key: {"bytes": len(text.encode()), "sha256": hashlib.sha256(text.encode()).hexdigest()}
            for key, text in fragments.items() if text}


def test_compiled_ui_covers_both_module_entries():
    manifest = Path(__file__).resolve().parents[1] / "faustus-plugin.json"
    builds = json.loads(manifest.read_text(encoding="utf-8"))["x-family"]["compiled_ui"]
    assert len(builds) == 2
    expected = {"generation": ("frontend", "frontend/dist"),
                "editing": ("editing_frontend", "prosperos_hoard/editing/static")}
    for build in builds:
        module = build["route"].strip("/")
        source, output = expected.pop(module)
        assert build["route"] == build["asset_base"] == f"/{module}/"
        assert build["output"] == output and source in build["sources"]
        assert build["html_inserts"] == module_inserts(module)
    assert not expected
