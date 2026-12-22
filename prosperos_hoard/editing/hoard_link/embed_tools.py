"""The common ``embed_*`` tools of every app that shows things of others (``docs/commons/embeds.md``). ``EMBED_TOOLS_JSON`` is the one
text both runtimes read: ``fam_inlays.py`` and, copied to ``js/hoard-commons/embed-tools.json``, ``fam-inlays.js``."""

import json

EMBED_TOOLS_JSON = json.dumps({
    "embed_make": {
        "description": "Show a thing of another app inside a document of this one, as it is and not copied: a table, a piece, a passage, a page. Returns `mark`, one line to "
                       "write in the text of the document with this app's own tools (alone in its line). part picks a piece: rows=1-12;cols=Mes,Ventas · show=bars|line|area|pie "
                       "(a table as a chart) · page=3 · quote=<exact words> · section=<heading> · view=<yaw>,<pitch> (the angle of a 3D model, radians) · area=x,y,w,h (0 to 1) · t=12-40 "
                       "(seconds). live: when the original changes, a proposal arrives; fixed: it stays as it is today.\n"
                       "Incrustar una cosa de otra app dentro de un documento. Keywords: incrustar, insertar tabla, cita viva, enlazar cosa, embed, transclude.",
        "readOnly": False,
        "inputSchema": {"type": "object", "required": ["uri"], "additionalProperties": False, "properties": {
            "uri": {"type": "string", "description": "hoard://<app>/<kind>/<id> of the thing to show."},
            "part": {"type": "string", "description": "Which piece of it; empty for the whole."},
            "mode": {"type": "string", "enum": ["live", "fixed"], "default": "live"},
            "host": {"type": "string", "description": "hoard:// address of the document it goes in: with it a loop is refused and the original shows where it is."},
            "title": {"type": "string", "description": "The name under it; the thing's own by default."}}}},
    "embed_check": {
        "description": "Whether the things embedded in a document of this app are still as their originals: same, changed, lost (the piece is no longer there), gone or unknown. What "
                       "changed in a live one is left as a proposal.\nVer si lo incrustado en un documento sigue al día.",
        "readOnly": False,
        "inputSchema": {"type": "object", "required": ["host"], "additionalProperties": False, "properties": {
            "host": {"type": "string", "description": "hoard:// address of the document."},
            "marks": {"type": "array", "items": {"type": "string"}, "description": "Its marks, when the app cannot read them itself."}}}},
}, ensure_ascii=False, indent=1) + "\n"
