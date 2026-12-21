"""Family and assistant routes served independently of the native modules."""
import asyncio
from urllib.parse import urlencode

from fastapi import FastAPI
from fastapi.responses import JSONResponse, RedirectResponse, Response

from ..family_items import SCOPE, address
from ..hoard_link import fam_known, fam_open, fam_related
from ..hoard_link.related_element import RELATED_JS
from .. import __version__
from ..hoard_link.copilot import install_copilot


def create_app(root, lookup=None):
    app = FastAPI(title="Prospero's Hoard", version=__version__, docs_url=None, redoc_url=None)
    fam_open.install_fastapi(app)
    fam_known.install_fastapi(app, scope=SCOPE)
    if lookup is not None:
        install_navigation(app, lookup)
    from .. import family_materials
    from ..hoard_link import fam_gestures
    family_materials.install(app, root)
    fam_gestures.install_fastapi(app, app_id="prospero", name="Prospero", root=__file__)
    install_copilot(app, 'prospero', str(root), app_name="Prospero's Hoard", inject=False)
    return app


def install_navigation(app, lookup):
    headers = {"Cache-Control": "no-store"}

    @app.get("/api/family/related.js", include_in_schema=False)
    def related_script():
        return Response(RELATED_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})

    @app.get("/api/family/related", include_in_schema=False)
    async def related(uri: str = ""):
        parsed = address(uri)
        item = await lookup(parsed) if parsed else None
        if not item or not item.related or len(fam_related.distinctive_terms(item.title, max_terms=2)) < 2:
            return JSONResponse(fam_related.declined(), headers=headers)
        result = await asyncio.to_thread(
            fam_related.related, uri=parsed["uri"], title=item.title, scope=SCOPE,
            exclude_app=("prospero", "lumiere"), limit=6, timeout_s=4.0,
        )
        return JSONResponse(result, headers=headers)

    @app.get("/api/family/item", include_in_schema=False)
    async def item(uri: str = ""):
        parsed = address(uri)
        target = await lookup(parsed) if parsed else None
        if target is None:
            return JSONResponse({"error": "not_found"}, status_code=404, headers=headers)
        return JSONResponse({"title": target.title, "project": target.project}, headers=headers)

    @app.get("/family/{kind}/{key}", include_in_schema=False)
    async def arrival(kind: str, key: str, shot: str = "", version: str = ""):
        parsed = address(f"hoard://prospero/{kind}/{key}")
        target = await lookup(parsed) if parsed else None
        if target is None:
            return RedirectResponse("/generation/?from=hoard#/missing", status_code=303, headers=headers)
        place = urlencode({k: v for k, v in (("shot", shot), ("version", version)) if v})
        return RedirectResponse(target.route + ("?" + place if place else ""), status_code=303, headers=headers)
