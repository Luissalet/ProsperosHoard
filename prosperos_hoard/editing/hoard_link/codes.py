"""Printed codes the family can read back: QR and Data Matrix (ECC 200) matrices, made here with the standard library.

A label is a short stable code. On a phone it has to open a page, so the QR carries a link; a label too small for that
link carries only the code, in a Data Matrix, which the family's own reader resolves. :func:`fit_code` makes that choice
from the space there is and the smallest module the process can hold (ink on paper, a 0.4 mm nozzle...).

``matrix[row][column]`` is ``True`` for a dark module and never includes the quiet zone.

* :func:`qr_matrix` — QR model 2, versions 1 to 10 (213 bytes at level M), numeric / alphanumeric / byte.
* :func:`datamatrix_matrix` — ECC 200, squares from 10 to 48 and the six rectangles.
* :func:`mint` / :func:`clean_code` — short codes people can type, with a check character.
* :func:`code_of` — the code inside whatever a reader returned (a link of any host, or the bare code).
* :func:`runs` / :func:`svg` — the matrix as rectangles, for a PDF, a page or a mesh.
"""

from __future__ import annotations

import re
import secrets
from typing import Any, Callable, Iterable, Optional

__all__ = ["CodeError", "qr_matrix", "datamatrix_matrix", "fit_code", "mint", "clean_code", "code_of", "check_char",
           "label_link", "runs", "svg", "QR_QUIET", "DM_QUIET"]

QR_QUIET = 4      # light modules around the symbol
DM_QUIET = 2

Matrix = list[list[bool]]


class CodeError(ValueError):
    """The text does not fit in any symbol this module makes."""


# ================================================================ short codes
# Crockford's alphabet: no I, L, O or U, so a code read aloud or typed from a worn label is not mistaken.
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
CODE_LENGTH = 5
_CODE = re.compile(rf"^[{ALPHABET}]{{{CODE_LENGTH}}}$")
_LINK = re.compile(r"(?:^|/)[Tt]/([0-9A-Za-z-]{5,7})/?(?:[?#].*)?$")
_FOLD = str.maketrans({"I": "1", "L": "1", "O": "0", "U": "V"})


def check_char(body: str) -> str:
    """The last character of a code. Weights are odd, so any single wrong character and any swap of two different
    neighbours whose values do not differ by 16 is caught."""
    return ALPHABET[sum((2 * i + 3) * ALPHABET.index(c) for i, c in enumerate(body)) % 32]


def mint(taken: Callable[[str], bool], *, choice: Callable[[str], str] = secrets.choice) -> str:
    """A new code that ``taken`` does not know."""
    for _ in range(10_000):
        body = "".join(choice(ALPHABET) for _ in range(CODE_LENGTH - 1))
        code = body + check_char(body)
        if not code.isdigit() and not taken(code):       # an all-digit code reads like a price or a year
            return code
    raise CodeError("no free codes left")


def clean_code(text: Any) -> str:
    """The code a person typed (spaces, hyphens, lower case, O for 0...) in its canonical form, or ``""``."""
    code = re.sub(r"[\s-]+", "", str(text or "")).upper().translate(_FOLD)
    return code if _CODE.match(code) and check_char(code[:-1]) == code[-1] else ""


def code_of(text: Any) -> str:
    """The code in what a reader returned: ``http://any-host/t/CODE`` (any case) or the bare code; ``""`` for anything else."""
    text = str(text or "").strip()
    found = _LINK.search(text)
    return clean_code(found.group(1)) if found else clean_code(text) if len(text) <= 8 else ""


def label_link(base: str, code: str) -> str:
    """The link a QR carries, in capitals: a QR stores capitals in 5.5 bits instead of 8, so the modules are larger. Scheme
    and host ignore case and the page answers ``/T/`` like ``/t/``."""
    return f"{base.rstrip('/')}/t/{code}".upper()


# ================================================================ Reed-Solomon
def _field(poly: int) -> tuple[list[int], list[int]]:
    exp, log, x = [0] * 512, [0] * 256, 1
    for i in range(255):
        exp[i], log[x] = x, i
        x <<= 1
        if x & 0x100:
            x ^= poly
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    return exp, log


_QR_FIELD, _DM_FIELD = _field(0x11D), _field(0x12D)


def _remainder(data: Iterable[int], count: int, field: tuple[list[int], list[int]], first: int) -> list[int]:
    exp, log = field
    gen = [1]
    for i in range(count):                       # product of (x - a^(first+i)), highest power first
        grown = gen + [0]
        for j, c in enumerate(gen):
            if c:
                grown[j + 1] ^= exp[log[c] + first + i]
        gen = grown
    rem = [0] * count
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for j in range(count):
                if gen[j + 1]:
                    rem[j] ^= exp[log[factor] + log[gen[j + 1]]]
    return rem


# ================================================================ QR
_ALNUM = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
_ECC = {"L": (7, 10, 15, 20, 26, 18, 20, 24, 30, 18), "M": (10, 16, 26, 18, 24, 16, 18, 22, 22, 26),
        "Q": (13, 22, 18, 26, 18, 24, 18, 22, 20, 24), "H": (17, 28, 22, 16, 22, 28, 26, 26, 24, 28)}
_BLOCKS = {"L": (1, 1, 1, 1, 1, 2, 2, 2, 2, 4), "M": (1, 1, 1, 2, 2, 4, 4, 4, 5, 5),
           "Q": (1, 1, 2, 2, 4, 4, 6, 6, 8, 8), "H": (1, 1, 2, 4, 4, 4, 5, 6, 8, 8)}
_FORMAT = {"L": 1, "M": 0, "Q": 3, "H": 2}
MAX_VERSION = 10


def _qr_codewords(version: int) -> int:
    bits = (16 * version + 128) * version + 64
    if version >= 2:
        n = version // 7 + 2
        bits -= (25 * n - 10) * n - 55
        if version >= 7:
            bits -= 36
    return bits // 8


def _qr_capacity(version: int, level: str) -> int:
    return _qr_codewords(version) - _ECC[level][version - 1] * _BLOCKS[level][version - 1]


def _qr_segment(text: str, version: int) -> list[int]:
    bits: list[int] = []

    def put(value: int, size: int) -> None:
        bits.extend((value >> i) & 1 for i in range(size - 1, -1, -1))

    wide = version >= 10
    if text.isascii() and text.isdigit():
        put(1, 4); put(len(text), 12 if wide else 10)
        for i in range(0, len(text), 3):
            part = text[i:i + 3]
            put(int(part), len(part) * 3 + 1)
    elif all(c in _ALNUM for c in text):
        put(2, 4); put(len(text), 11 if wide else 9)
        for i in range(0, len(text) - 1, 2):
            put(_ALNUM.index(text[i]) * 45 + _ALNUM.index(text[i + 1]), 11)
        if len(text) % 2:
            put(_ALNUM.index(text[-1]), 6)
    else:
        raw = text.encode("utf-8")
        put(4, 4); put(len(raw), 16 if wide else 8)
        for byte in raw:
            put(byte, 8)
    return bits


def _penalty(m: Matrix) -> int:
    size, score = len(m), 0
    for lines in (m, list(zip(*m))):
        for line in lines:
            run, last = 0, None
            text = "".join("1" if c else "0" for c in line)
            for c in line:
                run = run + 1 if c == last else 1
                last = c
                score += 3 if run == 5 else 1 if run > 5 else 0
            padded = "0000" + text + "0000"
            score += 40 * sum(padded[i:i + 11] in ("10111010000", "00001011101") for i in range(len(padded) - 10))
    for y in range(size - 1):
        for x in range(size - 1):
            score += 3 if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1] else 0
    dark = sum(map(sum, m))
    total = size * size
    return score + ((abs(dark * 20 - total * 10) + total - 1) // total - 1) * 10


_MASKS: tuple[Callable[[int, int], bool], ...] = (
    lambda x, y: (x + y) % 2 == 0, lambda x, y: y % 2 == 0, lambda x, y: x % 3 == 0, lambda x, y: (x + y) % 3 == 0,
    lambda x, y: (x // 3 + y // 2) % 2 == 0, lambda x, y: x * y % 2 + x * y % 3 == 0,
    lambda x, y: (x * y % 2 + x * y % 3) % 2 == 0, lambda x, y: ((x + y) % 2 + x * y % 3) % 2 == 0)


def qr_matrix(text: str, level: str = "M", *, boost: bool = True) -> Matrix:
    """The smallest QR for ``text`` at error-correction ``level`` (L, M, Q, H). With ``boost`` the spare room of that
    version goes to a higher level, which costs no size."""
    if level not in _ECC:
        raise CodeError(f"unknown level {level}")
    if not text:
        raise CodeError("empty text")
    for version in range(1, MAX_VERSION + 1):
        bits = _qr_segment(text, version)
        if len(bits) <= _qr_capacity(version, level) * 8:
            break
    else:
        raise CodeError("the text is too long for a printed label")
    if boost:
        for better in "MQH":
            if "LMQH".index(better) > "LMQH".index(level) and len(bits) <= _qr_capacity(version, better) * 8:
                level = better
    room = _qr_capacity(version, level)
    bits += [0] * min(4, room * 8 - len(bits))
    bits += [0] * (-len(bits) % 8)
    data = [int("".join(map(str, bits[i:i + 8])), 2) for i in range(0, len(bits), 8)]
    data += [0xEC if i % 2 == 0 else 0x11 for i in range(room - len(data))]

    blocks, ecc_len, raw = _BLOCKS[level][version - 1], _ECC[level][version - 1], _qr_codewords(version)
    short_blocks, short_len = blocks - raw % blocks, raw // blocks - ecc_len
    parts, at = [], 0
    for i in range(blocks):
        size = short_len + (i >= short_blocks)
        chunk = data[at:at + size]
        at += size
        parts.append((chunk, _remainder(chunk, ecc_len, _QR_FIELD, 0)))
    words = [chunk[i] for i in range(short_len + 1) for chunk, _ in parts if i < len(chunk)]
    words += [ecc[i] for i in range(ecc_len) for _, ecc in parts]

    size = version * 4 + 17
    m: Matrix = [[False] * size for _ in range(size)]
    fixed = [[False] * size for _ in range(size)]

    def put(x: int, y: int, dark: bool) -> None:
        if 0 <= x < size and 0 <= y < size:
            m[y][x], fixed[y][x] = bool(dark), True

    for i in range(size):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                put(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in (2, 4))
    if version >= 2:
        n = version // 7 + 2
        step = (version * 4 + n * 2 + 1) // (n * 2 - 2) * 2
        spots = [6] + sorted(size - 7 - i * step for i in range(n - 1))
        for a in spots:
            for b in spots:
                if (a, b) not in ((6, 6), (6, size - 7), (size - 7, 6)):
                    for dy in range(-2, 3):
                        for dx in range(-2, 3):
                            put(a + dx, b + dy, max(abs(dx), abs(dy)) != 1)

    def draw_format(mask: int) -> None:
        value = _FORMAT[level] << 3 | mask
        rem = value
        for _ in range(10):
            rem = (rem << 1) ^ ((rem >> 9) * 0x537)
        code = (value << 10 | rem) ^ 0x5412
        bit = lambda i: (code >> i) & 1  # noqa: E731
        for i in range(6):
            put(8, i, bit(i))
        put(8, 7, bit(6)); put(8, 8, bit(7)); put(7, 8, bit(8))
        for i in range(9, 15):
            put(14 - i, 8, bit(i))
        for i in range(8):
            put(size - 1 - i, 8, bit(i))
        for i in range(8, 15):
            put(8, size - 15 + i, bit(i))
        put(8, size - 8, True)

    draw_format(0)
    if version >= 7:
        rem = version
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        code = version << 12 | rem
        for i in range(18):
            a, b = size - 11 + i % 3, i // 3
            put(a, b, (code >> i) & 1)
            put(b, a, (code >> i) & 1)

    stream = [(w >> i) & 1 for w in words for i in range(7, -1, -1)]
    at = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for x in (right, right - 1):
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not fixed[y][x] and at < len(stream):
                    m[y][x] = bool(stream[at])
                    at += 1
        right -= 2

    best: Optional[tuple[int, Matrix]] = None
    plain = [row[:] for row in m]
    for index, rule in enumerate(_MASKS):
        for y in range(size):
            for x in range(size):
                m[y][x] = plain[y][x] ^ (rule(x, y) and not fixed[y][x])
        draw_format(index)
        score = _penalty(m)
        if best is None or score < best[0]:
            best = (score, [row[:] for row in m])
    return best[1]


# ================================================================ Data Matrix
# (rows, columns, data codewords, error codewords, regions down, regions across), smallest first
_DM_SQUARE = ((10, 10, 3, 5, 1, 1), (12, 12, 5, 7, 1, 1), (14, 14, 8, 10, 1, 1), (16, 16, 12, 12, 1, 1), (18, 18, 18, 14, 1, 1),
              (20, 20, 22, 18, 1, 1), (22, 22, 30, 20, 1, 1), (24, 24, 36, 24, 1, 1), (26, 26, 44, 28, 1, 1), (32, 32, 62, 36, 2, 2),
              (36, 36, 86, 42, 2, 2), (40, 40, 114, 48, 2, 2), (44, 44, 144, 56, 2, 2), (48, 48, 174, 68, 2, 2))
_DM_RECT = ((8, 18, 5, 7, 1, 1), (8, 32, 10, 11, 1, 2), (12, 26, 16, 14, 1, 1), (12, 36, 22, 18, 1, 2), (16, 36, 32, 24, 1, 2),
            (16, 48, 49, 28, 1, 2))


def _dm_words(text: str) -> list[int]:
    raw, out, i = text.encode("latin-1", "strict"), [], 0
    while i < len(raw):
        if raw[i:i + 2].isdigit() and len(raw) - i >= 2:
            out.append(130 + int(raw[i:i + 2]))
            i += 2
            continue
        if raw[i] > 127:
            out.append(235)
        out.append(raw[i] % 128 + 1)
        i += 1
    return out


def _dm_place(rows: int, cols: int, words: list[int]) -> Matrix:
    """The module placement of ISO/IEC 16022 (annex F) over the data area."""
    grid: list[list[Optional[bool]]] = [[None] * cols for _ in range(rows)]

    def module(r: int, c: int, word: int, bit: int) -> None:
        if r < 0:
            r, c = r + rows, c + 4 - (rows + 4) % 8
        if c < 0:
            r, c = r + 4 - (cols + 4) % 8, c + cols
        grid[r][c] = bool(words[word] >> (8 - bit) & 1)

    def utah(r: int, c: int, w: int) -> None:
        for bit, (dr, dc) in enumerate(((-2, -2), (-2, -1), (-1, -2), (-1, -1), (-1, 0), (0, -2), (0, -1), (0, 0)), 1):
            module(r + dr, c + dc, w, bit)

    corners = {
        1: ((rows - 1, 0), (rows - 1, 1), (rows - 1, 2), (0, cols - 2), (0, cols - 1), (1, cols - 1), (2, cols - 1), (3, cols - 1)),
        2: ((rows - 3, 0), (rows - 2, 0), (rows - 1, 0), (0, cols - 4), (0, cols - 3), (0, cols - 2), (0, cols - 1), (1, cols - 1)),
        3: ((rows - 3, 0), (rows - 2, 0), (rows - 1, 0), (0, cols - 2), (0, cols - 1), (1, cols - 1), (2, cols - 1), (3, cols - 1)),
        4: ((rows - 1, 0), (rows - 1, cols - 1), (0, cols - 3), (0, cols - 2), (0, cols - 1), (1, cols - 3), (1, cols - 2), (1, cols - 1))}

    def corner(which: int, w: int) -> None:
        for bit, (r, c) in enumerate(corners[which], 1):
            module(r, c, w, bit)

    r, c, w = 4, 0, 0
    while r < rows or c < cols:
        for which, here in ((1, r == rows and c == 0), (2, r == rows - 2 and c == 0 and cols % 4 != 0),
                            (3, r == rows - 2 and c == 0 and cols % 8 == 4), (4, r == rows + 4 and c == 2 and cols % 8 == 0)):
            if here:
                corner(which, w)
                w += 1
        while True:
            if r < rows and c >= 0 and grid[r][c] is None:
                utah(r, c, w)
                w += 1
            r, c = r - 2, c + 2
            if not (r >= 0 and c < cols):
                break
        r, c = r + 1, c + 3
        while True:
            if r >= 0 and c < cols and grid[r][c] is None:
                utah(r, c, w)
                w += 1
            r, c = r + 2, c - 2
            if not (r < rows and c >= 0):
                break
        r, c = r + 3, c + 1
    if grid[rows - 1][cols - 1] is None:
        grid[rows - 1][cols - 1] = grid[rows - 2][cols - 2] = True
    return [[bool(cell) for cell in row] for row in grid]


def datamatrix_matrix(text: str, *, shape: str = "square") -> Matrix:
    """The smallest ECC 200 symbol for ``text`` (Latin-1). ``shape`` is ``square``, ``rect`` or ``any``."""
    if not text:
        raise CodeError("empty text")
    try:
        words = _dm_words(text)
    except UnicodeEncodeError as exc:
        raise CodeError("only Latin-1 text fits in this Data Matrix") from exc
    sizes = {"square": _DM_SQUARE, "rect": _DM_RECT, "any": tuple(sorted(_DM_SQUARE + _DM_RECT, key=lambda s: s[0] * s[1]))}[shape]
    size = next((s for s in sizes if s[2] >= len(words)), None)
    if size is None:
        raise CodeError("the text is too long for a printed label")
    height, width, room, ecc, down, across = size
    if len(words) < room:
        words.append(129)
    while len(words) < room:
        pad = 129 + (149 * (len(words) + 1)) % 253 + 1
        words.append(pad if pad <= 254 else pad - 254)
    words += _remainder(words, ecc, _DM_FIELD, 1)
    inner_h, inner_w = height // down - 2, width // across - 2
    data = _dm_place(inner_h * down, inner_w * across, words)
    out: Matrix = [[False] * width for _ in range(height)]
    for y in range(height):
        for x in range(width):
            ry, rx = y % (inner_h + 2), x % (inner_w + 2)
            if rx == 0 or ry == inner_h + 1:
                out[y][x] = True
            elif ry == 0:
                out[y][x] = rx % 2 == 0
            elif rx == inner_w + 1:
                out[y][x] = ry % 2 == 1
            else:
                out[y][x] = data[y // (inner_h + 2) * inner_h + ry - 1][x // (inner_w + 2) * inner_w + rx - 1]
    return out


# ================================================================ choosing and drawing
def fit_code(link: str, code: str, width_mm: float, height_mm: float, module_mm: float, *, prefer: str = "auto",
             max_module_mm: float = 0.0) -> dict[str, Any]:
    """The code that fits in ``width_mm`` × ``height_mm`` with modules of at least ``module_mm``.

    A QR with the link is what any phone camera opens, so it goes first. When it does not fit, a Data Matrix with the
    link; when that does not fit either, a Data Matrix with the bare code, which only the family's reader understands
    (``opens`` says so). ``prefer`` pins one: ``qr``, ``datamatrix`` (link) or ``short``. Raises :class:`CodeError` when
    nothing fits."""
    options: list[tuple[str, str, Callable[[], Matrix], int]] = []
    if link and prefer in ("auto", "qr"):
        options.append(("qr", link, lambda: qr_matrix(link, "M"), QR_QUIET))
    if link and prefer in ("auto", "datamatrix"):
        options.append(("datamatrix", link, lambda: datamatrix_matrix(link), DM_QUIET))
    if code and prefer in ("auto", "short", "datamatrix"):
        options.append(("datamatrix", code, lambda: datamatrix_matrix(code), DM_QUIET))
        if abs(width_mm - height_mm) > 1e-6:
            options.append(("datamatrix", code, lambda: datamatrix_matrix(code, shape="rect"), DM_QUIET))
    needed = None
    for kind, text, make, quiet in options:
        try:
            matrix = make()
        except CodeError:
            continue
        rows, cols = len(matrix) + 2 * quiet, len(matrix[0]) + 2 * quiet
        module = min(width_mm / cols, height_mm / rows)
        needed = (round(cols * module_mm, 1), round(rows * module_mm, 1))
        if module + 1e-9 >= module_mm:
            if max_module_mm:
                module = min(module, max_module_mm)
            return {"kind": kind, "text": text, "matrix": matrix, "quiet": quiet, "module_mm": module, "rows": len(matrix),
                    "cols": len(matrix[0]), "width_mm": cols * module, "height_mm": rows * module,
                    "opens": text != code, "link": text != code}
    raise CodeError("the code does not fit" + (f": it needs at least {needed[0]:g} x {needed[1]:g} mm" if needed else ""))


def runs(matrix: Matrix) -> list[tuple[int, int, int, int]]:
    """The dark modules as rectangles ``(column, row, columns, rows)`` that neither overlap nor leave hairlines between
    rows: equal horizontal runs in consecutive rows are one rectangle."""
    out: list[tuple[int, int, int, int]] = []
    open_: dict[tuple[int, int], int] = {}
    for y in range(len(matrix) + 1):
        now: set[tuple[int, int]] = set()
        if y < len(matrix):
            row, x = matrix[y], 0
            while x < len(row):
                if not row[x]:
                    x += 1
                    continue
                start = x
                while x < len(row) and row[x]:
                    x += 1
                now.add((start, x - start))
        for span in [s for s in open_ if s not in now]:
            top = open_.pop(span)
            out.append((span[0], top, span[1], y - top))
        for span in now:
            open_.setdefault(span, y)
    return sorted(out, key=lambda r: (r[1], r[0]))


def svg(matrix: Matrix, *, quiet: int = QR_QUIET, size: str = "", dark: str = "#000", light: str = "#fff", title: str = "") -> str:
    """The code as a standalone SVG (one path), with its quiet zone in ``light``."""
    w, h = len(matrix[0]) + 2 * quiet, len(matrix) + 2 * quiet
    path = "".join(f"M{x + quiet} {y + quiet}h{a}v{b}h-{a}z" for x, y, a, b in runs(matrix))
    label = title.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    dims = f' width="{size}"' if size else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}"{dims} shape-rendering="crispEdges" role="img" aria-label="{label}">'
            f'<rect width="{w}" height="{h}" fill="{light}"/><path fill="{dark}" d="{path}"/></svg>')
