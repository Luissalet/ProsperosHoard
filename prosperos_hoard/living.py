"""Videos that follow what they were made from.

Anything of the family (a presentation, an article, a recording, a set of pictures, a table) can become a montage: the
Hub shows its content the same way for every app, so no app is named here. The montage remembers which piece of the
source each shot came from. When the source changes, :meth:`Living.update` compares it with what the video last saw and
puts the difference on the timeline as a proposal: a new shot, a caption with other words, a picture that is no longer the
same. What the person cut, moved or wrote by hand is not touched, and nothing enters the montage until it is kept.
"""
from __future__ import annotations

import difflib
import hashlib
import json
import re
import threading
import time
from typing import Any, Optional
from urllib.parse import quote, urlencode

from . import cut_document
from .hoard_link import fam_gestures, fam_open, fam_proposals
from .hoard_link.agentkit import AppError

SUFFIX = {"image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp", "image/gif": ".gif", "audio/wav": ".wav", "audio/x-wav": ".wav",
          "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/ogg": ".ogg", "audio/flac": ".flac", "video/mp4": ".mp4", "video/webm": ".webm",
          "video/quicktime": ".mov"}
CAPTION = 170            # characters that fit on screen and are read in one shot
MAX_SHOTS = 200
MAX_BYTES = 2_000_000_000
STILL_MS = 4000
#: What is behind words that have no picture: a deep tone for the sentences and a lighter one for the titles.
TONES = (("#13212c", "#1d3646"), ("#1b1d2e", "#2b3050"), ("#14251f", "#1f3d32"), ("#2a1a1c", "#48292c"), ("#241d13", "#40331f"), ("#231a2a", "#3d2c49"))
KNOWN_S = 45.0           # how long an answer about the source is good for a list


# ---------------------------------------------------------------------------------------------------- reading the source
def ask(path: str, *, timeout: float = 60.0) -> tuple[bytes, str]:
    """The Hub's answer as bytes and media type."""
    status, headers, answer = fam_gestures.ask_hub("GET", path, timeout=timeout)
    if answer is None:
        raise AppError("hub_unavailable", "The Hub does not answer: open it to read things of other apps.", status=503)
    with answer:
        data = answer.read(MAX_BYTES)
    if status >= 400:
        code = "not_found" if status == 404 else "source_unavailable"
        try:
            said = json.loads(data)
            message = said.get("error") or said.get("reason")
        except ValueError:
            message = ""
        raise AppError(code, str(message or "The source could not be read."), status=404 if status == 404 else 502)
    return data, headers.get("content-type", "").split(";")[0].strip().lower()


def ask_json(path: str, **options: Any) -> dict[str, Any]:
    data, _ = ask(path, **options)
    found = json.loads(data)
    return found if isinstance(found, dict) else {}


def look(uri: str) -> dict[str, Any]:
    """The source as the Hub knows it now: title, revision, app, type, formats."""
    return ask_json("/api/things/one?" + urlencode({"uri": uri}), timeout=20.0).get("thing") or {}


def plain(text: str) -> str:
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"^\s*(#{1,6}|[-*+]|\d+[.)]|>)\s+", "", text, flags=re.M)
    text = re.sub(r"(\*\*|__|`|~~)", "", text)
    text = re.sub(r"(?<!\w)[*_]([^*_\n]+)[*_](?!\w)", r"\1", text)
    return " ".join(text.split())


def phrases(text: str) -> list[str]:
    """A text in pieces that are read at a glance, cut where it breathes."""
    out: list[str] = []
    for sentence in re.split(r"(?<=[.!?…])\s+", text.strip()):
        while len(sentence) > CAPTION:
            at = max((sentence.rfind(mark, 40, CAPTION) for mark in (", ", "; ", ": ", " ")), default=-1)
            at = at if at > 0 else CAPTION
            out.append(sentence[:at + 1].strip())
            sentence = sentence[at + 1:].strip()
        if out and sentence and len(out[-1]) + len(sentence) < 90:
            out[-1] += " " + sentence
        elif sentence:
            out.append(sentence)
    return out


def reading_ms(text: str) -> int:
    return max(2600, min(16000, round((900 + 360 * len(text.split())) / 40) * 40)) if text else STILL_MS


def pages(markdown: str) -> list[dict[str, str]]:
    """A presentation's text by slide: ``---`` between slides and the notes in a comment."""
    out = []
    for part in re.split(r"\n\s*---\s*\n", "\n" + markdown.replace("\r\n", "\n") + "\n"):
        notes = " ".join(plain(n.split(":", 1)[-1]) for n in re.findall(r"<!--(.*?)-->", part, flags=re.S)).replace("&gt;", ">")
        title = next((plain(line) for line in part.splitlines() if line.lstrip().startswith("#")), "")
        out.append({"title": title, "notes": notes, "text": plain(part)})
    return out


def scenes_of_text(markdown: str) -> list[dict[str, Any]]:
    """An article as titles and sentences."""
    out: list[dict[str, Any]] = []
    for block in re.split(r"\n\s*\n|\n(?=#)", re.sub(r"```.*?```", "", markdown.replace("\r\n", "\n"), flags=re.S)):
        block = block.strip()
        if not block or re.fullmatch(r"[-*_\s]{3,}", block):
            continue
        head, _, rest = block.partition("\n") if block.startswith("#") else ("", "", block)
        if head and plain(head):
            out.append({"caption": plain(head)[:CAPTION], "name": plain(head)[:80], "title": True})
        rows = re.split(r"\n(?=\s*(?:[-*+]|\d+[.)])\s)", rest) if re.match(r"\s*([-*+]|\d+[.)])\s", rest) else [rest]
        for row in rows:
            if row.lstrip().startswith("|"):
                continue
            for phrase in phrases(plain(row)):
                out.append({"caption": phrase, "name": phrase[:60]})
    return out[:MAX_SHOTS]


def source(uri: str) -> dict[str, Any]:
    """What there is to show of a thing, in order: ``{thing, scenes, sound, left_out}``. A scene has a caption, a picture
    (the address of its bytes) or both, and how long it stays."""
    thing = look(uri)
    if not thing:
        raise AppError("not_found", "That is no longer in its app.", status=404)
    blocks = ask_json("/api/things/preview?" + urlencode({"uri": uri})).get("blocks") or []
    formats = thing.get("formats") or []

    def material(kind: str) -> str:
        return "/api/things/material?" + urlencode({"uri": uri, "type": kind, "raw": 1})

    text = ""
    wanted = next((f for f in ("text/markdown", "text/plain") if f in formats), None)
    if wanted:
        try:
            text = ask(material(wanted))[0].decode("utf-8", "replace")
        except AppError:                    # the app can show it but not write it right now
            wanted = None
    if not wanted:
        text = "\n\n".join(b.get("text") or "" for b in blocks if b.get("as") == "text")
    pictures = [{"src": i["src"], "alt": i.get("alt") or ""} for b in blocks
                for i in ([b] if b.get("as") == "image" else b.get("images") or [] if b.get("as") == "gallery" else []) if i.get("src")]
    pictures += [{"src": b["image"], "alt": b.get("title") or ""} for b in blocks if b.get("as") in ("document", "mesh", "place", "link") and isinstance(b.get("image"), str)]
    total = max([int(b.get("total") or 0) for b in blocks if b.get("as") == "gallery"] or [0])
    film = next((b for b in blocks if b.get("as") == "video" and b.get("src")), None)
    sound = next((b for b in blocks if b.get("as") == "audio" and b.get("src")), None)
    table = next((b for b in blocks if b.get("as") == "table" and b.get("rows")), None)
    kind, scenes = thing.get("type") or "", []

    if kind == "image" and pictures:
        best = next((f for f in ("image/png", "image/jpeg", "image/webp") if f in formats), None)
        scenes = [{"picture": material(best) if best else p["src"], "caption": "", "name": p["alt"] or thing["title"]} for p in pictures[:1]]
        scenes += [{"picture": p["src"], "caption": "", "name": p["alt"]} for p in pictures[1:]]
    elif film:
        best = next((f for f in ("video/mp4", "video/webm", "video/mov") if f in formats), None)
        scenes = [{"picture": material(best) if best else film["src"], "caption": "", "name": thing["title"], "film": True}]
    elif sound:
        best = next((f for f in ("audio/wav", "audio/mp3", "audio/m4a", "audio/ogg", "audio/flac") if f in formats), None)
        lines = [r for r in sound.get("lines") or [] if (r.get("text") or "").strip()]
        length = round(float(sound.get("seconds") or 0) * 1000)
        for n, line in enumerate(lines):
            start = 0 if n == 0 else round(float(line.get("at") or 0) * 1000)
            end = round(float(lines[n + 1].get("at") or 0) * 1000) if n + 1 < len(lines) else max(length, round(float(line.get("to") or 0) * 1000))
            scenes += _shared(line["text"].strip(), str(line.get("who") or ""), max(400, end - start))
        if not lines:
            marks = [c for c in sound.get("chapters") or [] if c.get("title")] or [{"at": 0, "title": thing["title"]}]
            ends = [round(float(c.get("at") or 0) * 1000) for c in marks[1:]] + [max(length, 1000)]
            scenes = [{"caption": c["title"], "name": c["title"], "ms": max(400, end - (0 if n == 0 else round(float(c.get("at") or 0) * 1000)))}
                      for n, (c, end) in enumerate(zip(marks, ends))]
        for n, scene in enumerate(scenes):
            if pictures:
                scene["picture"] = pictures[n * len(pictures) // len(scenes)]["src"]
        sound = {"src": material(best) if best else sound["src"]}
    elif pictures and (kind == "deck" or len(pictures) > 1):
        told = pages(text) if text else []
        if len(told) == total + 1:
            told = told[1:]
        for n, p in enumerate(pictures):
            page = told[n] if len(told) in (len(pictures), total) else {}
            said = phrases(page.get("notes") or "")
            name = page.get("title") or p["alt"] or f"{thing['title']} {n + 1}"
            scenes += [{"picture": p["src"], "caption": c, "name": name} for c in said or [""]]
    elif text.strip():
        scenes = scenes_of_text(text)
        for n, scene in enumerate(scenes):
            if pictures:
                scene["picture"] = pictures[n * len(pictures) // len(scenes)]["src"]
    elif table:
        heads = [str(c) for c in table.get("columns") or []]
        for row in table["rows"][:MAX_SHOTS]:
            cells = [f"{h}: {v}" if h and n else str(v) for n, (h, v) in enumerate(zip(heads or [""] * len(row), row)) if str(v).strip()]
            scenes.append({"caption": "\n".join(cells)[:CAPTION], "name": str(row[0])[:60]})
    elif pictures:
        scenes = [{"picture": p["src"], "caption": thing.get("title") if n == 0 else "", "name": p["alt"] or thing["title"]} for n, p in enumerate(pictures)]
    scenes = scenes[:MAX_SHOTS]
    if not scenes:
        raise AppError("nothing_to_show", "There is nothing in it that a video can show: no text, pictures or sound.", status=422)
    return {"thing": thing, "scenes": scenes, "sound": sound if sound and not film else None, "left_out": max(0, total - len(pictures))}


def _shared(text: str, who: str, ms: int) -> list[dict[str, Any]]:
    """One spoken line in the pieces that fit on screen, each for its share of the time."""
    parts = phrases(text) or [text]
    size, out, left = sum(len(p) for p in parts) or 1, [], ms
    for n, part in enumerate(parts):
        own = left if n == len(parts) - 1 else max(400, round(ms * len(part) / size))
        left -= own
        out.append({"caption": part, "name": who or part[:60], "ms": max(400, own)})
    return out


# ------------------------------------------------------------------------------------------- which shot is which
def match(known: list[dict[str, Any]], fresh: list[dict[str, Any]]) -> list[Optional[str]]:
    """The key each scene of the source had the last time, or None for a new one. The same picture with the same words is
    the same shot wherever it is now; then the same words, the same picture, and last what lies between two shots already
    recognised and still looks like it."""
    keys: list[Optional[str]] = [None] * len(fresh)
    free = {e["key"]: e for e in known}

    def same(rule) -> None:
        for n, scene in enumerate(fresh):
            if keys[n] is None:
                mark = rule(scene)
                found = next((k for k, e in free.items() if mark and rule(e) == mark), None)
                if found:
                    keys[n] = found
                    del free[found]

    def picture(x: dict[str, Any]) -> str:
        return str((x.get("image") or {}).get("sha256") or "")

    same(lambda x: (picture(x), x.get("caption") or "", x.get("name") or "") if picture(x) or x.get("caption") else None)
    same(lambda x: x.get("caption") if len(x.get("caption") or "") > 12 else None)
    if len({picture(e) for e in known}) > len(known) // 2:      # one picture for everything recognises nothing
        same(lambda x: (picture(x), x.get("name") or "") if picture(x) else None)
        same(picture)
    order = [e["key"] for e in known]
    for n, scene in enumerate(fresh):
        if keys[n] is None:
            before = max((order.index(k) for k in keys[:n] if k), default=-1)
            after = min((order.index(k) for k in keys[n + 1:] if k), default=len(order))
            near = [free[k] for k in order[before + 1:after] if k in free]

            def alike(e: dict[str, Any]) -> float:
                words = difflib.SequenceMatcher(None, e.get("caption") or "", scene.get("caption") or "").ratio() if e.get("caption") and scene.get("caption") else 0
                return max(words, 0.9 if e.get("name") and e.get("name") == scene.get("name") else 0, 0.5 if len(near) == 1 and not scene.get("caption") else 0)
            best = max(near, key=alike, default=None)
            if best is not None and alike(best) >= 0.45:
                keys[n] = best["key"]
                del free[best["key"]]
    return keys


class Living:
    """The videos of the studio that come from something else."""

    def __init__(self, studio):
        self.studio = studio
        self._now: dict[str, tuple[float, Optional[dict[str, Any]]]] = {}
        self._lock = threading.Lock()

    @property
    def svc(self):
        return self.studio.branch.montage

    # -------------------------------------------------------------------------------------------------- media
    def _shots(self, found: dict[str, Any], known: list[dict[str, Any]]) -> list[dict[str, Any]]:
        from .editing import board_montage as board

        svc, thing, kept, out = self.svc, found["thing"], {}, []
        ref = {"uri": thing["uri"], "revision": str(thing.get("revision") or "0")}
        for n, scene in enumerate(found["scenes"], 1):
            media, image, src = None, None, scene.get("picture")
            if src:
                if src not in kept:
                    data, kind = ask(src, timeout=300.0)
                    path = board._keep_bytes(svc, data, SUFFIX.get(kind) or (".mp4" if scene.get("film") else ".jpg"))
                    kept[src] = (board.adopt(svc, path, (scene.get("name") or f"{thing['title']} {n}")[:120]), hashlib.sha256(data).hexdigest())
                media, digest = kept[src]
                image = {"sha256": digest}
            ms = scene.get("ms") or (media["duration_ms"] if media and scene.get("film") else reading_ms(scene.get("caption") or ""))
            out.append({"media": media, "audio": None, "caption": scene.get("caption") or "", "duration_ms": max(40, int(ms)), "name": (scene.get("name") or "").strip()[:120],
                        "source": ref, "pixels": False, "image": image, "title": bool(scene.get("title"))})
        for shot, key in zip(out, match(known, out)):
            shot["key"] = key or "s" + hashlib.sha256(f"{time.time_ns()}{shot['caption']}{len(out)}{id(shot)}".encode()).hexdigest()[:10]
        return out

    # -------------------------------------------------------------------------------------------------- making
    def create(self, uri: str, title: str = "", shape: str = "") -> dict[str, Any]:
        """A new montage with what a thing has inside."""
        from .editing import board_montage as board
        from .editing import versions
        from .editing.timeline import Clip, new_project

        found = source(uri)
        svc, thing = self.svc, found["thing"]
        shots = self._shots(found, [])
        pictured = [s["media"] for s in shots if s["media"]]
        canvas = board.canvas_for(pictured, 25)
        if shape in ("16:9", "9:16", "1:1"):
            canvas.width, canvas.height = {"16:9": (1920, 1080), "9:16": (1080, 1920), "1:1": (1080, 1080)}[shape]
        p = new_project(canvas.width, canvas.height, canvas.fps)
        if not pictured:
            p.canvas.background = self._tone(thing["uri"])[0]
        self._back(shots, p.canvas, thing["uri"], bool(pictured))
        entries, _ = board.lay_out(svc, p, shots, [])
        self._dress(p, entries, shots, bool(pictured))
        voice = None
        if found["sound"]:
            data, kind = ask(found["sound"]["src"], timeout=300.0)
            voice = board.adopt(svc, board._keep_bytes(svc, data, SUFFIX.get(kind, ".wav")), thing["title"][:120])
            lane = board._lane(p, "audio", board.VOICE, "voice")
            lane.clips.append(Clip(media=voice["id"], src_out=min(voice["duration_ms"], max(p.duration, 40)), label=thing["title"][:120]))
        name = (title or thing["title"] or "Vídeo")[:120]
        project = board.project_store.new_id("prj")
        now = time.time()
        with svc.db.transaction() as conn:
            doc = json.dumps(p.dump(), ensure_ascii=False)
            conn.execute("INSERT INTO projects(id, name, doc, rev, head, is_template, created_ts, updated_ts) VALUES (?, ?, ?, 1, 1, 0, ?, ?)", (project, name, doc, now, now))
            conn.execute("INSERT INTO history(project_id, seq, label, actor, doc, ts) VALUES (?, 1, ?, 'family', ?, ?)", (project, f"Desde «{thing['title']}»"[:180], doc, now))
            conn.execute("INSERT INTO montages(project_id, board_uri, context, shots) VALUES (?, ?, ?, ?)",
                         (project, thing["uri"], json.dumps(self._context(thing, voice), ensure_ascii=False), json.dumps(entries, ensure_ascii=False)))
            versions.record(svc, project, p, f"Desde «{thing['title']}»"[:180], "family", conn=conn)
        svc.emit("lumiere.project.created", {"id": project, "name": name[:80], "from": thing["uri"]})
        return {"production": project, "uri": f"hoard://prospero/production/{project}", "title": name, "shots": len(shots), "duration_ms": p.duration,
                "left_out": found["left_out"], "from": {"uri": thing["uri"], "revision": thing.get("revision"), "title": thing["title"]}, "url": f"/editing/#/p/{project}"}

    @staticmethod
    def _context(thing: dict[str, Any], voice: Optional[dict[str, Any]]) -> dict[str, Any]:
        return {"origin": {"uri": thing["uri"], "revision": str(thing.get("revision") or "")}, "follows": True, "title": thing.get("title") or "",
                "app_name": thing.get("app_name") or thing.get("app") or "", "type": thing.get("type") or "", "sound": (voice or {}).get("id"), "seen": time.time()}

    @staticmethod
    def _tone(uri: str) -> tuple[str, str]:
        return TONES[int(hashlib.sha256(uri.encode()).hexdigest(), 16) % len(TONES)]

    def _back(self, shots: list[dict[str, Any]], canvas: Any, uri: str, pictured: bool) -> None:
        """Something behind the shots that have no picture of their own."""
        from .editing import board_montage as board

        cards: dict[str, Any] = {}
        for shot in shots:
            if shot["media"] is None:
                colour = canvas.background if pictured else self._tone(uri)[int(shot["title"])]
                if colour not in cards:
                    cards[colour] = board._card(self.svc, canvas.model_copy(update={"background": colour}))
                shot["media"] = cards[colour]

    @staticmethod
    def _dress(p: Any, entries: list[dict[str, Any]], shots: list[dict[str, Any]], pictured: bool) -> None:
        """Without a picture behind, the words are the picture."""
        if pictured:
            return
        where = {c.id: c for _, c in p.all_clips()}
        short = min(p.canvas.width, p.canvas.height)
        for entry, shot in zip(entries, shots):
            words = where.get(entry["caption_clip"])
            if words is not None and words.style is not None:
                words.style = words.style.model_copy(update={"position": "middle", "box": None, "size": round(short * (0.085 if shot["title"] else 0.06)), "bold": shot["title"], "margin": 0})

    # -------------------------------------------------------------------------------------------------- following
    def _row(self, project: str) -> Optional[dict[str, Any]]:
        """Read without starting the editor: a list asks for this."""
        from .family_materials import Library

        rows = Library(self.studio.root).rows("editing", "SELECT * FROM montages WHERE project_id = ?", (project,))
        if not rows:
            return None
        row = dict(rows[0])
        row.update(context=json.loads(row["context"]), shots=json.loads(row["shots"]))
        return row if (row["context"].get("origin") or {}).get("uri") else None

    def _seen_now(self, uri: str, *, fresh: bool) -> Optional[dict[str, Any]]:
        at, thing = self._now.get(uri, (0.0, None))
        if fresh or time.monotonic() - at > KNOWN_S:
            try:
                thing = look(uri) or None
            except AppError as error:
                thing = {"gone": True} if error.status == 404 else None
            with self._lock:
                self._now[uri] = (time.monotonic(), thing)
        return thing

    def origin(self, project: str, *, fresh: bool = True) -> Optional[dict[str, Any]]:
        """Where a montage comes from and whether that has changed since the video last looked."""
        row = self._row(project)
        if row is None:
            return None
        origin, context = row["context"]["origin"], row["context"]
        now = self._seen_now(origin["uri"], fresh=fresh)
        ref = fam_open.parse(origin["uri"]) or {}
        return {"production": project, "uri": origin["uri"], "title": (now or {}).get("title") or context.get("title") or origin["uri"].rsplit("/", 1)[-1],
                "app": ref.get("app"), "app_name": (now or {}).get("app_name") or context.get("app_name") or str(ref.get("app") or "").capitalize(),
                "revision": origin.get("revision"), "now": (now or {}).get("revision"), "gone": bool((now or {}).get("gone")),
                "changed": bool(now and now.get("revision") and str(now["revision"]) != str(origin.get("revision")))}

    def all(self) -> list[dict[str, Any]]:
        from .family_materials import Library

        rows = Library(self.studio.root).rows("editing", "SELECT m.project_id FROM montages m JOIN projects p ON p.id = m.project_id ORDER BY p.updated_ts DESC LIMIT 60", ())
        return [found for row in rows if (found := self.origin(row["project_id"], fresh=False))]

    def update(self, project: str, *, agent: str = "", session: str = "") -> dict[str, Any]:
        """What changed in the source, on the timeline, for the person to keep or discard."""
        from .editing import board_montage as board
        from .editing import projects
        from .editing.timeline import Clip, load

        row = self._row(project)
        if row is None:
            raise AppError("no_source", "This video was not made from another thing.", status=409)
        known, offer = row["shots"], row["context"].get("offer") or {}
        waiting = next((x for x in self.studio.proposals.list(uri=f"hoard://prospero/production/{project}")["proposals"] if x["id"] == offer.get("proposal")), None)
        found = source(row["context"]["origin"]["uri"])
        svc, thing = self.svc, found["thing"]
        if waiting and not waiting["counts"]["kept"] + waiting["counts"]["discarded"]:
            if str(thing.get("revision") or "") == row["context"]["origin"].get("revision"):
                return {"production": project, "changes": waiting["counts"]["total"], "proposal": waiting, "url": f"/editing/#/p/{project}"}
            self.studio.proposals.withdraw(waiting["id"])       # nobody decided on it: the same news is told again with what there is now
            known = offer["shots"]
        fresh = self._shots(found, known)
        was, _ = projects.snapshot(svc, project)
        p = load(was.dump())
        here = {c.id for _, c in p.all_clips()}
        # A shot the person took out, or did not want, does not come back by itself.
        refused = {e["key"] for e in known if e["clip"] not in here}
        shots = [s for s in fresh if s["key"] not in refused]
        pictured = any(s["media"] for s in fresh)
        before = {e["key"]: e for e in known}
        self._back(shots, p.canvas, thing["uri"], pictured)
        present = [e for e in known if e["key"] not in refused]
        entries, changes = board.lay_out(svc, p, shots, present)
        new = {s["key"] for s in shots} - set(before)
        self._dress(p, [e for e in entries if e["key"] in new], [s for s in shots if s["key"] in new], pictured)
        voice = None
        if found["sound"]:
            data, kind = ask(found["sound"]["src"], timeout=300.0)
            voice = board.adopt(svc, board._keep_bytes(svc, data, SUFFIX.get(kind, ".wav")), thing["title"][:120])
            lane = board._lane(p, "audio", board.VOICE, "voice")
            old = next((c for c in lane.clips if c.media == row["context"].get("sound")), None)
            if old is not None and voice["id"] != old.media:
                old.media, old.src_in, old.src_out = voice["id"], 0, min(voice["duration_ms"], max(p.duration, 40))
            elif old is None and not row["context"].get("sound"):
                lane.clips.append(Clip(media=voice["id"], src_out=min(voice["duration_ms"], max(p.duration, 40)), label=thing["title"][:120]))
        steps = fam_proposals.diff(cut_document.relative(was), cut_document.relative(p))
        why = self._reasons(known, entries, changes, thing)
        names = {e[part]: e["name"] or e["caption"][:60] for e in entries for part in ("clip", "caption_clip") if e.get(part)}
        items = [self._item(step, why, names) for step in steps if step["parts"][-1] != "label"]
        # A title hangs on its shot: taken out after the shot, it has already moved and no longer fits. So titles leave first.
        titles = {t.id for t in p.tracks if t.kind == "text"}
        items.sort(key=lambda item: not (item.get("op") == "delete" and item["path"].split("/")[1] in titles))
        proposal = None
        if items:
            asked = f"«{thing['title']}» ha cambiado desde que se hizo el vídeo"
            opened = self.studio.proposals.open(f"hoard://prospero/production/{project}", asked, agent=agent or str(thing.get("app_name") or thing.get("app") or ""),
                                                session=session, bind=False, changes=items)
            proposal = self.studio.proposals.ready(opened["id"], self._summary(changes, thing))
            proposal = proposal.get("proposal", proposal)
        # What the video has seen from now on; the shots that were refused stay refused.
        entries += [e for e in known if e["key"] in refused]
        with svc.db.transaction() as conn:
            conn.execute("UPDATE montages SET context = ?, shots = ? WHERE project_id = ?",
                         (json.dumps({**row["context"], **self._context(thing, voice), "offer": {"proposal": proposal["id"], "shots": known} if proposal else None}, ensure_ascii=False), json.dumps(entries, ensure_ascii=False), project))
        return {"production": project, "changes": len(items), "proposal": proposal, "added": len(changes["added"]),
                "removed": len(changes["removed"]), "changed": len(changes["changed"]), "left_out": found["left_out"], "url": f"/editing/#/p/{project}"}

    @staticmethod
    def _reasons(known: list[dict[str, Any]], entries: list[dict[str, Any]], changes: dict[str, Any], thing: dict[str, Any]) -> dict[str, str]:
        """Clip id -> why it changes, in the words of the source."""
        out: dict[str, str] = {}
        words = {"picture": "otra imagen", "caption": "otro texto", "duration": "otra duración", "voice": "otra voz"}
        what = {c["key"]: c["what"] for c in changes["changed"]}
        for n, e in enumerate(entries, 1):
            if e["key"] in changes["added"]:
                said = f"El punto {n} es nuevo en «{thing['title']}»"
            elif e["key"] in what:
                kinds = [w for w in what[e["key"]] if w != "duration"] or ["duration"]
                said = f"El punto {n} de «{thing['title']}» tiene " + " y ".join(words[w] for w in kinds)
            else:
                said = f"Sigue el orden de «{thing['title']}»"
            for part in ("clip", "caption_clip", "audio_clip"):
                if e.get(part):
                    out[e[part]] = said
        for e in known:
            if e["key"] in changes["removed"]:
                for part in ("clip", "caption_clip", "audio_clip"):
                    if e.get(part):
                        out[e[part]] = f"«{(e.get('name') or e.get('caption') or 'Este plano')[:80]}» ya no está en «{thing['title']}»"
        return out

    @staticmethod
    def _item(step: dict[str, Any], why: dict[str, str], names: dict[str, str]) -> dict[str, Any]:
        clip = step["parts"][3] if len(step["parts"]) > 3 and step["parts"][2] == "clips" else ""
        item: dict[str, Any] = {"path": "/".join(quote(str(part), safe="@") for part in step["parts"]), "op": step["op"], "split": False}
        if step["op"] != "delete":
            item["after"] = step["after"]
        if step["op"] == "insert":
            item["position"] = {"after": (step.get("position") or {}).get("after")}
            item["label"], item["ref"] = f"«{names.get(clip) or 'Plano nuevo'}»", clip
            host = (step["after"].get("on") or [None])[0] if isinstance(step["after"], dict) else None
            if why.get(str(host)) == why.get(clip) and "es nuevo" in why.get(clip, ""):
                item["depends_on"] = [host]         # words over a shot that is not there yet come with it
        if why.get(clip):
            item["reason"] = why[clip][:300]
        return item

    @staticmethod
    def _summary(changes: dict[str, Any], thing: dict[str, Any]) -> str:
        def many(n: int, one: str, more: str) -> str:
            return f"{n} {one if n == 1 else more}" if n else ""
        parts = [x for x in (many(len(changes["added"]), "plano nuevo", "planos nuevos"), many(len(changes["changed"]), "plano que cambia", "planos que cambian"),
                             many(len(changes["removed"]), "plano que sale", "planos que salen")) if x]
        return f"«{thing['title']}» ha cambiado: " + (", ".join(parts) or "otro orden")
