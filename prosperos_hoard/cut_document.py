"""A montage as a document whose places survive an edit, so each change of an agent can be kept or discarded alone.

The timeline stores absolute times: shortening one shot moves every later clip, and the difference between two versions
would be forty changes that only make sense together. Here a shot of the main track says how far it is from the one
before it (``gap``) and which part of its media it shows (``source``); a title or a sound says which moment of which shot
it hangs on (``on``). Shortening a shot is then one change, and the rest follows whichever changes are kept.

``relative`` reads a project into that form and ``absolute`` lays it out again; one undoes the other exactly.
"""
from __future__ import annotations

from typing import Any, Optional

from .editing.timeline import Clip, Project
from .editing.util import new_id

AFTER = "@after"
TIMES = ("start", "src_in", "src_out")
OUTER = ("fade_in", "audio_fade_in"), ("fade_out", "audio_fade_out")


def _main(p: Project):
    return p.main_track()


def _plain(clip: Clip) -> dict[str, Any]:
    return clip.model_dump(mode="json", by_alias=True)


def _continues(left: Clip, right: Clip) -> bool:
    """Two clips that are one shot with something taken out of the middle."""
    if left.type != right.type or left.media != right.media or right.transition_in or left.has_ramp or right.has_ramp \
            or left.keyframes or right.keyframes or left.reverse or right.reverse or left.type == "text" \
            or abs(right.start - left.end) > 1 or right.src_in < left.src_out or left.fade_out or right.fade_in \
            or left.audio_fade_out or right.audio_fade_in:
        return False
    skip = {"id", "transition_in", *TIMES, *OUTER[0], *OUTER[1]}
    a, b = _plain(left), _plain(right)
    return all(a[k] == b[k] for k in a if k not in skip)


def takes(clips: list[Clip]) -> list[list[Clip]]:
    out: list[list[Clip]] = []
    for clip in sorted(clips, key=lambda c: c.start):
        if out and _continues(out[-1][-1], clip):
            out[-1].append(clip)
        else:
            out.append([clip])
    return out


def _take(parts: list[Clip]) -> dict[str, Any]:
    row = _plain(parts[0])
    for key in TIMES:
        row.pop(key)
    for key in OUTER[1]:
        row[key] = _plain(parts[-1])[key]
    if row["type"] != "text":
        row.pop("text"), row.pop("style"), row.pop("length")
        row["source"] = [row.pop("media"), [[c.src_in, c.src_out] for c in parts]]
    else:
        row.pop("media")
    return row


def _moment(main: list[list[Clip]], start: int) -> list[Any]:
    """The place of something laid over the picture: a moment of a shot, or a plain time where there is no picture."""
    for parts in main:
        for clip in parts:
            if clip.start <= start < clip.end:
                if not clip.has_ramp and not clip.reverse:
                    at = clip.src_in + round((start - clip.start) * clip.speed)
                    if clip.start + round((at - clip.src_in) / clip.speed) == start:
                        return [parts[0].id, at, "source"]
                return [parts[0].id, start - parts[0].start, "ms"]
    return ["", start, "ms"]


def relative(p: Project) -> dict[str, Any]:
    main = _main(p)
    shots = takes(main.clips) if main else []
    tracks = []
    for track in p.tracks:
        row = track.model_dump(mode="json", exclude={"clips"})
        clips, end = [], 0
        for parts in (shots if track is main else takes(track.clips)):
            item = _take(parts)
            if track is main:
                item["gap"] = parts[0].start - end
                end = parts[-1].end
            elif track.role == "music" or not shots:
                item["on"] = ["", parts[0].start, "ms"]
            else:
                item["on"] = _moment(shots, parts[0].start)
            clips.append(item)
        tracks.append({**row, "clips": clips})
    rest = p.model_dump(mode="json", by_alias=True, exclude={"tracks"})
    rest.pop("schema", None)
    return {**rest, "tracks": tracks}


def _lay(item: dict[str, Any], start: int, known: dict[str, list[str]]) -> list[Clip]:
    row = {k: v for k, v in item.items() if k not in ("gap", "on", "source")}
    if item["type"] == "text":
        return [Clip.model_validate({**row, "start": max(0, start)})]
    media, cut = item["source"]
    ids = known.get(item["id"], [item["id"]])
    parts, at = [], max(0, start)
    for n, (a, b) in enumerate(cut):
        edge = {k: 0 for k in OUTER[0]} if n else {}
        edge |= {k: 0 for k in OUTER[1]} if n < len(cut) - 1 else {}
        clip = Clip.model_validate({**row, **edge, "id": ids[n] if n < len(ids) else new_id("clp"), "media": media, "start": at,
                                    "src_in": int(a), "src_out": int(b), "transition_in": row.get("transition_in") if n == 0 else None})
        parts.append(clip)
        at = clip.end
    return parts


def _place(on: list[Any], laid: dict[str, list[Clip]], before: Optional[int]) -> int:
    take, at, unit = on
    parts = laid.get(take)
    if not take:
        return int(at)
    if not parts:                       # the shot it hung on is gone: it stays where it was
        return int(before if before is not None else at)
    if unit == "ms":
        return parts[0].start + int(at)
    for clip in parts:
        if at < clip.src_out:
            return clip.start + max(0, round((at - clip.src_in) / clip.speed))
    return parts[-1].end


def absolute(doc: dict[str, Any], was: Project) -> Project:
    """The project a document describes. ``was`` is the one it was read from: it gives the names of the pieces of a shot
    and where things were."""
    known = {parts[0].id: [c.id for c in parts] for track in was.tracks for parts in takes(track.clips)}
    starts = {c.id: c.start for track in was.tracks for c in track.clips}
    main = _main(was)
    main_id = main.id if main else None
    laid: dict[str, list[Clip]] = {}
    placed: dict[str, list[Clip]] = {}
    for row in (t for t in doc["tracks"] if t["id"] == main_id):
        end, out = 0, []
        for item in row["clips"]:
            gap = int(item.get("gap") or 0)
            if gap < 0 and not item.get("transition_in"):
                gap = 0
            parts = _lay(item, end + (gap if out else max(0, gap)), known)
            laid[item["id"]], end = parts, parts[-1].end
            out += parts
        placed[row["id"]] = out
    for row in (t for t in doc["tracks"] if t["id"] != main_id):
        out = []
        for item in row["clips"]:
            out.append(_lay(item, _place(item.get("on") or ["", 0, "ms"], laid, starts.get(item["id"])), known))
        out.sort(key=lambda parts: parts[0].start)
        flat: list[Clip] = []
        for parts in out:               # what no longer fits beside its neighbour waits for it to end
            late = flat[-1].end - parts[0].start if flat and not parts[0].transition_in else 0
            for clip in parts:
                if late > 0:
                    clip.start += late
                flat.append(clip)
        placed[row["id"]] = flat
    body = {**was.model_dump(mode="json", by_alias=True), **{k: v for k, v in doc.items() if k != "tracks"}}
    body["tracks"] = [{**{k: v for k, v in t.items() if k != "clips"}, "clips": [_plain(c) for c in placed[t["id"]]]} for t in doc["tracks"]]
    return Project.model_validate(body)


def hung(doc: dict[str, Any]) -> dict[str, list[Any]]:
    """What each title and sound hangs on."""
    return {c["id"]: c["on"] for t in doc["tracks"] for c in t["clips"] if "on" in c}


def hang(doc: dict[str, Any], starts: dict[str, int], known: dict[str, tuple[list[Any], int]]) -> None:
    """Hang again on its shot whatever is still at the time it was: what moved is the shot under it."""
    for track in doc["tracks"]:
        for clip in track["clips"]:
            on, start = known.get(clip["id"]) or (None, None)
            if on and "on" in clip and start == starts[clip["id"]]:
                clip["on"] = on


def put(doc: Any, parts: tuple[str, ...], op: str, value: Any, after: Any = None) -> None:
    """Write one change in a document: a value, an item put in or taken out of a list, or an item's place in it."""
    node = doc
    order = parts[-1] == AFTER
    for name in parts[:-2] if order else parts[:-1]:
        node = next(i for i in node if str(i["id"]) == name) if isinstance(node, list) else node[name]
    name = parts[-2] if order else parts[-1]
    if not isinstance(node, list):
        if op == "delete":
            node.pop(name, None)
        else:
            node[name] = value
        return
    at = next((i for i, item in enumerate(node) if str(item["id"]) == name), None)
    item = node.pop(at) if at is not None else None
    if op == "delete":
        return
    where = value if order else after if op == "insert" else None
    if op == "set" and not order:
        node.insert(at if at is not None else len(node), {"id": name, **value})
        return
    if where is None:
        node.insert(0, item if order else {"id": name, **value})
        return
    spot = next((i for i, other in enumerate(node) if str(other["id"]) == str(where)), len(node) - 1)
    node.insert(spot + 1, item if order else {"id": name, **value})


# ---------------------------------------------------------------------- where a change is seen on the timeline
def _minus(spans: list[list[int]], other: list[list[int]]) -> list[list[int]]:
    """What ``spans`` has and ``other`` does not."""
    out = [list(s) for s in spans]
    for a, b in other:
        out = [piece for s, e in out for piece in ([s, min(e, a)], [max(s, b), e]) if piece[1] > piece[0]]
    return out


def mark(p: Project, change: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Where a change falls on the timeline as it is now, and what it does there."""
    parts = tuple(change["path"].split("/"))
    if len(parts) < 4 or parts[0] != "tracks" or parts[2] != "clips":
        return None
    track = next((t for t in p.tracks if t.id == parts[1]), None)
    if track is None:
        return None
    groups = {g[0].id: g for g in takes(track.clips)}
    mine = groups.get(parts[3])
    base = {"change": change["id"], "track": track.id, "clip": parts[3]}
    if change["op"] == "insert":
        value, after = change["after"], (change.get("position") or {}).get("after")
        before = groups.get(str(after)) if after else None
        start = before[-1].end if before else 0
        main = _main(p)
        if value.get("on") and main is not None and track.id != main.id:
            start = _place(value["on"], {g[0].id: g for g in takes(main.clips)}, None)
        length = value.get("length") or round(sum(b - a for a, b in (value.get("source") or ["", []])[1]) / (value.get("speed") or 1))
        return {**base, "does": "insert", "start": start, "end": start + length, "text": value.get("text"),
                "media": (value.get("source") or [None])[0]}
    if mine is None:
        return None
    whole = {**base, "start": mine[0].start, "end": mine[-1].end}
    if change["op"] == "delete" and len(parts) == 4:
        return {**whole, "does": "delete"}
    field = parts[4] if len(parts) > 4 else ""
    if field == "source" and change["before"][0] == change["after"][0]:
        lost, won = _minus(change["before"][1], change["after"][1]), _minus(change["after"][1], change["before"][1])
        spans = [[c.start + round((max(a, c.src_in) - c.src_in) / c.speed), c.start + round((min(b, c.src_out) - c.src_in) / c.speed)]
                 for a, b in lost for c in mine if max(a, c.src_in) < min(b, c.src_out)]
        speed = mine[0].speed or 1
        return {**whole, "does": "cut" if lost else "extend", "spans": spans,
                "ms": round((sum(b - a for a, b in won) - sum(b - a for a, b in lost)) / speed)}
    if field == "source":
        return {**whole, "does": "take", "media": change["after"][0]}
    if field == "text":
        return {**whole, "does": "text"}
    if field in (AFTER, "on", "gap"):
        return {**whole, "does": "move"}
    return {**whole, "does": "set", "field": "/".join(parts[4:])}
