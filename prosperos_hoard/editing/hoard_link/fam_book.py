"""Books: a description of a book in, printed pages out.

``render`` turns a ``hoard.book/1`` document (plain JSON: title, author, chapters made of
blocks) into a PDF set like a book: one baseline grid, real small capitals and drop caps,
dialogue dashes that hold on to their words, no widows, five interiors. ``cover`` makes the
whole cover with its spine; ``from_markdown`` makes blocks out of Markdown. The format, the
interiors and examples: ``docs/commons/book.md``.

    from .hoard_link import fam_book
    fam_book.render({"title": "Tres días hacia el norte", "design": "lamina", "chapters": [...]},
                    "viaje.pdf", assets="fotos/")

It needs the ``typst`` wheel (Apache-2.0, no other dependency) and the ``book/`` folder beside
this file, with the templates and the fonts (SIL OFL). Pictures are made smaller with Pillow when it is
there. Nothing is asked of the network. Each book is set in a process of its own, so an app
that keeps running does not keep the memory.

    python fam_book.py book.json out.pdf [--print] [--cover cover.pdf] [--design aldina]
"""

from __future__ import annotations

import sys

if __name__ == "__main__" and not sys.flags.safe_path:
    sys.path.pop(0)      # run as a file, this folder would hide standard modules behind its own (types.py, text.py…)

import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path
from typing import Any, Iterator, Optional

HERE = Path(__file__).resolve().parent
BOOK = HERE / "book"
SCHEMA = "hoard.book/1"
DESIGNS = {
    "aldina": {"es": "Novela literaria: márgenes clásicos, sin cabeceras, capitular", "en": "Literary novel: classical margins, no running heads, drop cap"},
    "meseta": {"es": "Narrativa actual: todo cuelga de la izquierda", "en": "Contemporary fiction: everything hangs from the left"},
    "bolsillo": {"es": "Bolsillo: muchas palabras por página, cabecera centrada", "en": "Paperback: many words to the page, centred running head"},
    "ensayo": {"es": "Ensayo: apartados, notas al pie, tablas y figuras", "en": "Essay: sections, footnotes, tables and figures"},
    "lamina": {"es": "Fotos y texto: columna de lectura y columna de datos", "en": "Pictures and words: a reading column and a column of facts"},
}
TRIMS = {"aldina": (135, 210), "meseta": (140, 215), "bolsillo": (120, 185), "ensayo": (150, 230), "lamina": (190, 250)}
#: The kinds of block a chapter may hold.
BLOCKS = {"p", "h", "break", "quote", "verse", "letter", "aside", "list", "table", "image", "images", "code", "space", "newpage"}
PRINT = {"bleed": 3, "marks": True}


class BookError(ValueError):
    """The book could not be set; the message says which part and why."""


def available() -> bool:
    """Whether this app can make books: the ``typst`` wheel and the ``book/`` folder are there."""
    return importlib.util.find_spec("typst") is not None and (BOOK / "libro.typ").is_file()


# ---------------------------------------------------------------- the document
def _blocks(chapter: dict) -> Iterator[dict]:
    todo = list(chapter.get("blocks") or [])
    while todo:
        block = todo.pop(0)
        yield block
        for item in [block] + [i for i in block.get("items") or [] if isinstance(i, dict)]:
            todo[:0] = [b for b in item.get("blocks") or [] if isinstance(b, dict)]


def _pictures(book: dict) -> Iterator[dict]:
    """Everything in the book with a picture file in ``src``."""
    for chapter in book.get("chapters") or []:
        if isinstance(chapter.get("image"), str):
            chapter["image"] = {"src": chapter["image"]}
        if chapter.get("image"):
            yield chapter["image"]
        aside = chapter.get("aside") or {}
        if aside.get("map"):
            if isinstance(aside["map"], str):
                aside["map"] = {"src": aside["map"]}
            yield aside["map"]
        for box in chapter.get("boxes") or []:
            if box.get("src"):
                yield box
        for block in _blocks(chapter):
            if block.get("t") == "image":
                yield block
            yield from block.get("images") or []
    art = (book.get("cover") or {}).get("image")
    if isinstance(art, str):
        book["cover"]["image"] = art = {"src": art}
    if art:
        yield art


def normalize(book: dict) -> dict:
    """A copy ready to set: ids on every block, Markdown chapters turned into blocks, unknown blocks refused."""
    book = json.loads(json.dumps(book))
    if book.get("design", "aldina") not in DESIGNS:
        raise BookError(f"unknown design {book['design']!r}; one of {', '.join(DESIGNS)}")
    book.setdefault("v", 1)
    book.setdefault("design", "aldina")
    chapters = book.get("chapters") or []
    if not chapters:
        raise BookError("the book has no chapters")
    for n, chapter in enumerate(chapters, 1):
        chapter.setdefault("id", f"c{n}")
        if isinstance(chapter.get("markdown"), str):
            blocks = from_markdown(chapter.pop("markdown"))
            if blocks and blocks[0]["t"] == "h" and blocks[0]["level"] == 1:
                first = blocks.pop(0)
                chapter.setdefault("title", first["c"])
            chapter["blocks"] = [*(chapter.get("blocks") or []), *blocks]
        for m, block in enumerate(_blocks(chapter), 1):
            if block.get("t") not in BLOCKS:
                raise BookError(f"chapter {n}: unknown block {block.get('t')!r}")
            if block["t"] == "p" and block.get("c") is None:
                block["c"] = ""
            block.setdefault("id", f"{chapter['id']}-{m}")
            if block["id"] in (book.get("adjust") or {}):
                block["adjust"] = book["adjust"][block["id"]]
    return book


# ---------------------------------------------------------------- pictures
def _place(picture: dict, base: Path, folder: Path, longest: int, done: dict) -> None:
    """Bring one picture beside the book: upright, no bigger than the page can show, with its size noted."""
    source = Path(str(picture.get("src") or ""))
    source = source if source.is_absolute() else base / source
    if not source.is_file():
        raise BookError(f"picture not found: {picture.get('src')}")
    if str(source) not in done:
        name = hashlib.sha1(str(source.resolve()).encode()).hexdigest()[:16]
        ext = source.suffix.lower().replace(".jpeg", ".jpg")
        size = None
        if ext != ".svg":
            try:
                from PIL import Image, ImageOps
                with Image.open(source) as im:
                    if im.getexif().get(0x0112, 1) != 1 or max(im.size) > longest or ext not in (".jpg", ".png", ".gif", ".webp"):
                        if im.format == "JPEG":
                            im.draft("RGB", (longest, longest))
                        small = ImageOps.exif_transpose(im)
                        small.thumbnail((longest, longest), Image.LANCZOS)
                        clear = small.mode in ("RGBA", "LA", "P")
                        ext = ".png" if clear else ".jpg"
                        small = small.convert("RGBA" if clear else "L" if small.mode in ("L", "1") else "RGB")
                        small.save(folder / (name + ext), **({} if clear else {"quality": 90, "subsampling": 0}))
                        size = small.size
                    else:
                        size = im.size
            except ImportError:
                pass
            except OSError as exc:
                raise BookError(f"picture not readable: {picture.get('src')} ({exc})") from exc
        target = folder / (name + ext)
        if not target.is_file():
            try:
                os.link(source, target)
            except OSError:
                shutil.copyfile(source, target)
        done[str(source)] = (f"img/{target.name}", size)
    picture["src"], size = done[str(source)]
    if size:
        picture["pw"], picture["ph"] = size


# ---------------------------------------------------------------- setting it
def _typst(job: dict) -> dict:
    """Set one book in this process. ``job`` is what :func:`_run` writes."""
    import typst
    work = Path(job["work"])
    inputs = {"book": "book.json", **{k: str(v) for k, v in (job.get("inputs") or {}).items()}}
    compiler = typst.Compiler(input=str(work / job["main"]), root=str(work), font_paths=[str(BOOK / "fonts")],
                              ignore_system_fonts=True, sys_inputs=inputs)
    try:
        # Without tags a page carries only its ink: what a printer wants.
        raw = compiler.compile(format="pdf", pdf_tags=not job.get("boxes"))
        info = json.loads(compiler.query(job["label"], field="value", one=True))
    except typst.TypstError as exc:
        raise BookError(str(getattr(exc, "diagnostic", "") or exc)[:1500]) from exc
    boxes = job.get("boxes") or {}
    raw = finish_pdf(raw, boxes.get("slug", 0), boxes.get("bleed", 0))
    out = Path(job["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_name(out.name + ".part")
    part.write_bytes(raw)
    os.replace(part, out)
    return {"info": info, "bytes": len(raw)}


def _run(job: dict, isolate: bool, timeout: float) -> dict:
    if not available():
        raise BookError("books need the `typst` wheel and the `book/` folder beside fam_book.py")
    if not isolate:
        return _typst(job)
    path = Path(job["work"]) / "job.json"
    path.write_text(json.dumps(job), encoding="utf-8")
    try:
        from ._process import run_hidden as run
    except ImportError:          # run as a file, outside the package
        spec = importlib.util.spec_from_file_location("_process", HERE / "_process.py")
        shared = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(shared)
        run = shared.run_hidden
    try:
        done = run([sys.executable, "-P", str(HERE / "fam_book.py"), "--job", str(path)], capture_output=True, timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise BookError(f"the book took more than {timeout:.0f} s") from exc
    lines = done.stdout.decode("utf-8", "replace").strip().splitlines()
    try:
        answer = json.loads(lines[-1])
    except (IndexError, ValueError):
        raise BookError((done.stderr.decode("utf-8", "replace").strip() or f"exit code {done.returncode}")[-1500:]) from None
    if not answer.get("ok"):
        raise BookError(answer.get("error") or "unknown error")
    return answer["result"]


def _prepare(book: dict, assets: Any, work: Path, dpi: int) -> dict:
    book = normalize(book)
    trim = (book.get("options") or {}).get("trim") or TRIMS[book["design"]]
    longest = int(max(trim) / 25.4 * dpi * 1.15)
    (work / "img").mkdir()
    done: dict = {}
    for picture in _pictures(book):
        _place(picture, Path(assets or "."), work / "img", longest, done)
    for name in BOOK.glob("*.typ"):
        shutil.copyfile(name, work / name.name)
    return book


def _set(book: dict, work: Path, kind: str, **job: Any) -> dict:
    asked = book.get("print") or {}
    printed = {**asked, "bleed": asked.get("bleed", PRINT["bleed"]), "marks": asked.get("marks", PRINT["marks"])} if kind == "print" else {**asked, "bleed": 0, "marks": False}
    printed.setdefault("black", "k" if kind == "print" else "gray")      # screens show black ink alone as dark grey
    book["print"] = printed
    (work / "book.json").write_text(json.dumps(book, ensure_ascii=False), encoding="utf-8")
    if kind == "print":
        job["boxes"] = {"bleed": printed["bleed"], "slug": max(printed["bleed"] + 7, 10) if printed["marks"] else printed["bleed"]}
    return {"work": str(work), **job}


def render(book: dict, out: Any, *, kind: str = "screen", assets: Any = None, isolate: bool = True, timeout: float = 300) -> dict:
    """Set ``book`` and write the PDF at ``out``.

    ``kind="screen"`` gives the pages at their size; ``kind="print"`` adds 3 mm of bleed, crop marks and the
    page boxes a printer reads, with black text in black ink alone. ``assets`` is the folder relative picture
    paths start from. Returns ``{"path", "pages", "bytes", "places": {block id: {"kind", "page", "x", "y"}}}``
    (points from the top left corner of the sheet).
    """
    target = str(Path(out).resolve())
    with tempfile.TemporaryDirectory(prefix="book-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        ready = _prepare(book, assets, work, 300 if kind == "print" else 170)
        result = _run(_set(ready, work, kind, main="main.typ", label="<info>", out=target), isolate, timeout)
    info = result["info"]
    places = {str(i): {"kind": k, "page": p, "x": x, "y": y} for i, k, p, x, y in info["places"]}
    return {"path": target, "pages": info["pages"], "bytes": result["bytes"], "places": places}


def cover(book: dict, out: Any, *, pages: int, kind: str = "print", assets: Any = None, isolate: bool = True, timeout: float = 120) -> dict:
    """The whole cover on one sheet (back, spine, front, flaps). The spine comes from ``pages`` and the paper in
    ``book["cover"]``. Returns ``{"path", "bytes", "spine", "width", "height"}``, in millimetres."""
    target = str(Path(out).resolve())
    with tempfile.TemporaryDirectory(prefix="cover-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp)
        ready = _prepare({**book, "chapters": [{"title": "-"}]}, assets, work, 300)
        result = _run(_set(ready, work, kind, main="cover-main.typ", label="<cover>", out=target, inputs={"pages": pages}), isolate, timeout)
    return {"path": target, "bytes": result["bytes"], **{k: result["info"][k] for k in ("spine", "width", "height")}}


def _searchable(cmap: bytes) -> bytes:
    """The letters of a font as they are searched: the sign that keeps a dash with its word is not one of them."""
    def keep(m: "re.Match[bytes]") -> bytes:
        codes = [m[1][i:i + 4] for i in range(0, len(m[1]), 4)]
        kept = [c for c in codes if c != b"2060"]
        return b"<" + b"".join(kept or codes) + b">"
    return re.sub(rb"<((?:[0-9A-Fa-f]{4}){2,})>", keep, cmap)


def finish_pdf(pdf: bytes, slug_mm: float = 0, bleed_mm: float = 0) -> bytes:
    """The last touches to a file, as an update at its end: where the paper is cut (``TrimBox`` and ``BleedBox``
    on every page, when there are marks), and in every font the letters as they are searched and copied."""
    k = 72 / 25.4
    start = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*$", pdf)
    trailer = pdf.rfind(b"trailer")
    if not start or trailer < 0:
        return pdf
    out, entries = bytearray(pdf if pdf.endswith(b"\n") else pdf + b"\n"), []

    def update(number: bytes, body: bytes) -> None:
        entries.append((int(number), len(out)))
        out.extend(b"%s 0 obj\n%s\nendobj\n" % (number, body))

    if slug_mm:
        media = re.compile(rb"/MediaBox\s*\[\s*([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*\]")
        for m in re.finditer(rb"(?m)^(\d+) 0 obj\s*<<(/Type\s*/Page\b(?!s).*?)>>\s*endobj", pdf, re.S):
            box = media.search(m[2])
            if not box or b"/TrimBox" in m[2]:
                continue
            w, h = float(box[3]), float(box[4])
            rects = b"".join(b"/%s[%.4f %.4f %.4f %.4f]" % (name, d, d, w - d, h - d)
                             for name, d in ((b"TrimBox", slug_mm * k), (b"BleedBox", (slug_mm - bleed_mm) * k)))
            update(m[1], b"<<%s%s>>" % (m[2], rects))
    for number in dict.fromkeys(re.findall(rb"/ToUnicode\s+(\d+) 0 R", pdf)):
        m = re.search(rb"(?m)^" + number + rb" 0 obj\s*<<(.*?)>>\s*stream\r?\n", pdf, re.S)
        size = m and re.search(rb"/Length\s+(\d+)(?!\s+\d+\s+R)", m[1])
        if not size:
            continue
        raw = pdf[m.end():m.end() + int(size[1])]
        try:
            cmap = zlib.decompress(raw) if b"/FlateDecode" in m[1] else raw
        except zlib.error:
            continue
        clean = _searchable(cmap)
        if clean != cmap:
            update(number, b"<</Length %d>>\nstream\n%s\nendstream" % (len(clean), clean))
    if not entries:
        return pdf
    at = len(out)
    out += b"xref\n"
    for number, offset in entries:
        out += b"%d 1\n%010d 00000 n\r\n" % (number, offset)
    head = pdf[trailer:start.start()].strip()
    out += head[:head.rfind(b">>")] + b"/Prev %s>>\nstartxref\n%d\n%%%%EOF\n" % (start[1], at)
    return bytes(out)


# ---------------------------------------------------------------- Markdown
_INLINE = re.compile(r"(?P<code>`[^`]+`)|\[\^(?P<nid>[^\]]+)\]|\[(?P<label>[^\]]+)\]\((?P<url>[^)\s]+)\)"
                     r"|(?P<b>\*\*|__)(?P<bold>.+?)(?P=b)|(?P<i>\*|(?<!\w)_)(?P<it>[^*_]+?)(?P=i)(?!\w)|~~(?P<del>.+?)~~|(?P<br> {2,}\n|\\\n)")
_IMAGE = re.compile(r"^!\[(?P<alt>[^\]]*)\]\((?P<src>[^)\s]+)(?:\s+\"(?P<cap>[^\"]*)\")?\)(?:\{(?P<attrs>[^}]*)\})?$")


def inline_markdown(text: str, notes: Optional[dict] = None) -> Any:
    """Inline Markdown as the pieces a paragraph is made of."""
    out: list = []
    at = 0
    for m in _INLINE.finditer(text):
        if m.start() > at:
            out.append(text[at:m.start()].replace("\n", " "))
        if m["code"]:
            out.append({"code": m["code"][1:-1]})
        elif m["nid"]:
            out.append({"note": inline_markdown((notes or {}).get(m["nid"], ""))})
        elif m["url"]:
            out.append({"link": m["url"], "c": inline_markdown(m["label"])})
        elif m["bold"]:
            out.append({"strong": inline_markdown(m["bold"], notes)})
        elif m["it"]:
            out.append({"em": inline_markdown(m["it"], notes)})
        elif m["del"]:
            out.append({"s": inline_markdown(m["del"], notes)})
        else:
            out.append({"br": True})
        at = m.end()
    if at < len(text):
        out.append(text[at:].replace("\n", " "))
    return out[0] if len(out) == 1 and isinstance(out[0], str) else out


def from_markdown(text: str) -> list[dict]:
    """Blocks from Markdown: headings, quotes, lists, tables, footnotes, ``***`` for a scene break, pictures alone on
    their line (``![caption](file.jpg){fit=page}``) and ```` ```verse ```` or ```` ```letter ```` fences."""
    text = text.replace("\r\n", "\n").strip("\n")
    notes: dict[str, str] = {}

    def keep(m: re.Match) -> str:
        notes[m[1]] = re.sub(r"\n[ \t]+", " ", m[2]).strip()
        return ""

    def say(s: str) -> Any:
        return inline_markdown(s, notes)

    def cells(row: str) -> list:
        return [c.strip() for c in row.strip().strip("|").split("|")]

    text = re.sub(r"(?m)^\[\^([^\]]+)\]:[ \t]*(.+(?:\n[ \t]{2,}.+)*)\n?", keep, text)
    out: list[dict] = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line, j = lines[i], i
        if not line.strip():
            i += 1
            continue
        fence = re.match(r"^(`{3,}|~{3,})\s*(\w*)", line)
        head = re.match(r"^(#{1,6})\s+(.+?)\s*#*$", line)
        picture = _IMAGE.match(line.strip())
        if fence:
            j += 1
            while j < len(lines) and not lines[j].startswith(fence[1]):
                j += 1
            body, j = lines[i + 1:j], j + 1
            if fence[2] in ("verse", "poema", "verso"):
                stanzas: list[list] = [[]]
                for row in body:
                    if row.strip():
                        stanzas[-1].append(say(row.strip()))
                    elif stanzas[-1]:
                        stanzas.append([])
                out.append({"t": "verse", "stanzas": [s for s in stanzas if s]})
            elif fence[2] in ("letter", "carta"):
                out.append({"t": "letter", "blocks": from_markdown("\n".join(body))})
            else:
                out.append({"t": "code", "text": "\n".join(body)})
        elif re.match(r"^\s*([-*_])(\s*\1){2,}\s*$", line):
            out.append({"t": "break"})
            j += 1
        elif head:
            out.append({"t": "h", "level": min(4, len(head[1])), "c": say(head[2])})
            j += 1
        elif picture:
            block: dict = {"t": "image", "src": picture["src"]}
            if picture["cap"] or picture["alt"]:
                block["caption"] = say(picture["cap"] or picture["alt"])
            for key, value in re.findall(r"(\w+)=([\w.%/-]+)", picture["attrs"] or ""):
                block[key] = float(value.rstrip("%")) / 100 if value.endswith("%") else value
            out.append(block)
            j += 1
        elif line.startswith(">"):
            while j < len(lines) and lines[j].startswith(">"):
                j += 1
            out.append({"t": "quote", "blocks": from_markdown("\n".join(re.sub(r"^> ?", "", x) for x in lines[i:j]))})
        elif re.match(r"^\s*([-*+]|\d+[.)])\s+", line):
            items: list = []
            while j < len(lines) and lines[j].strip():
                item = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)", lines[j])
                if item:
                    items.append(item[1])
                else:
                    items[-1] += " " + lines[j].strip()
                j += 1
            out.append({"t": "list", "ordered": bool(re.match(r"^\s*\d", line)), "items": [say(x) for x in items]})
        elif line.lstrip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*:?-+", lines[i + 1]):
            j += 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                j += 1
            out.append({"t": "table", "head": [say(c) for c in cells(line)], "rows": [[say(c) for c in cells(x)] for x in lines[i + 2:j]],
                        "align": ["center" if c.startswith(":") and c.endswith(":") else "right" if c.endswith(":") else "left" for c in cells(lines[i + 1])]})
        else:
            while j < len(lines) and lines[j].strip() and not re.match(r"^(#{1,6}\s|>|```|~~~)", lines[j]):
                j += 1
            out.append({"t": "p", "c": say("\n".join(lines[i:j]))})
        i = j
    return out


def _main(argv: list[str]) -> int:
    if argv[:1] == ["--job"]:
        try:
            print(json.dumps({"ok": True, "result": _typst(json.loads(Path(argv[1]).read_text(encoding="utf-8")))}))
            return 0
        except Exception as exc:  # noqa: BLE001 - the parent process reports it
            print(json.dumps({"ok": False, "error": str(exc)}))
            return 1
    import argparse
    ap = argparse.ArgumentParser(description="Set a hoard.book/1 document (or a Markdown file) as a book.")
    ap.add_argument("book")
    ap.add_argument("out")
    ap.add_argument("--print", action="store_true", dest="printed", help="bleed, crop marks and page boxes")
    ap.add_argument("--cover", help="write the cover here too")
    ap.add_argument("--design", choices=DESIGNS)
    args = ap.parse_args(argv)
    source = Path(args.book)
    text = source.read_text(encoding="utf-8-sig")
    book = json.loads(text) if source.suffix == ".json" else {"title": source.stem, "chapters": [{"markdown": text}]}
    if args.design:
        book["design"] = args.design
    result = render(book, args.out, kind="print" if args.printed else "screen", assets=source.parent)
    result.pop("places")
    if args.cover:
        result["cover"] = cover(book, args.cover, pages=result["pages"], assets=source.parent)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
