"""An editable, independent walkthrough made from an explicit sequence of stills."""

from __future__ import annotations

import hashlib
import json
import textwrap
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from . import media
from .errors import Conflict, LumiereError
from .timeline import Clip, Project, TextStyle, Transform


class TourView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    media: str = Field(min_length=1, description="Library image ID.")
    title: str = Field("", max_length=72, description="Optional caption, independent of the file name.")
    duration_ms: int = Field(3000, ge=500, le=60000, strict=True)


class Tour(BaseModel):
    model_config = ConfigDict(extra="forbid")
    views: list[TourView] = Field(min_length=1, max_length=200)
    preview: bool = Field(False, strict=True, description="Return the timed sequence without creating a project.")
    expected: str | None = Field(None, description="Token returned by a previous preview.")


def build(svc, project: Project, tour: Tour, name: str) -> dict:
    """Populate a fresh document before its first database write."""
    canvas = project.canvas
    main = project.main_track()
    titles = next(track for track in project.tracks if track.kind == "text")
    stamps, steps = {}, []
    start = 0
    for i, view in enumerate(tour.views, 1):
        if view.media not in stamps:
            source = media.get(svc, view.media)
            if source["kind"] != "image" or source["missing"]:
                raise LumiereError(f"Choose an available image for view {i}.")
            try:
                stat = Path(source["path"]).stat()
            except OSError as exc:
                raise LumiereError(f"Image for view {i} is unavailable.") from exc
            stamps[view.media] = (stat.st_size, stat.st_mtime_ns)
        if "\0" in view.title:
            raise LumiereError(f"Check the title of view {i}.")
        title = " ".join(view.title.split())
        # Reserve a separate strip for titles so even the bottom of a screenshot remains visible.
        picture = Transform(scale=0.82, y=-0.08) if title else Transform()
        main.clips.append(Clip(media=view.media, start=start, src_out=view.duration_ms, mute=True,
                               label=f"Vista {i:02}", transform=picture, fade_in=120, fade_out=120))
        if title:
            # A short last word can force a third line even when two lines fit.
            lines = textwrap.wrap(title, width=36)
            for width in range(37, 43):
                if len(lines) <= 2:
                    break
                lines = textwrap.wrap(title, width=width)
            size = max(8, int(min(canvas.height * 0.12 / (1.35 * len(lines)), canvas.height * 0.052,
                                  canvas.width * 0.9 / max(map(len, lines)))))
            style = TextStyle(size=size, outline_width=0, shadow=0, margin=0, animation="fade")
            titles.clips.append(Clip(type="text", start=start, length=view.duration_ms, text="\n".join(lines),
                                     style=style, transform=Transform(y=0.42)))
        steps.append({"media": view.media, "title": title, "start_ms": start, "duration_ms": view.duration_ms})
        start += view.duration_ms

    payload = [name, canvas.model_dump(), steps, stamps]
    token = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    if tour.expected is not None and tour.expected != token:
        raise Conflict("The selected views or settings have changed. Preview the tour again.")
    return {"views": steps, "duration_ms": start, "canvas": canvas.model_dump(), "token": token}
