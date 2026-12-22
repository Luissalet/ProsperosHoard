"""What changed between two versions of a thing, as data (``docs/commons/compare.md``).

The Python twin of ``ui/compare.js`` (the browser and Node run that one; both run ``tests/vectors/compare.json``)::

    from .hoard_link.fam_compare import compare, merge

    result = compare(before, after)          # texts, blocks of a preview, whole preview answers, tables or plain objects
    result["summary"]["es"]                  # «3 frases más cortas, fuera el segundo párrafo»
    result["changes"]                        # [{id, op: change|add|remove|move, how, path, label, before, after, parts}]
    merge(before, after, ["c1", "c4"])       # before with only those changes: the same kind of value

Nothing here calls a model: the summary is counted. The standard library is enough for texts, code, tables, facts and
objects; pictures need numpy and Pillow and are ``unknown`` without them. The page shows it with ``<hoard-compare>``.
"""

from __future__ import annotations

import json
import math
import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any, Optional, Union

from .fam_proposals import sentences as passages

VERSION = 1


# ---- small things --------------------------------------------------------------------------------------------------------------
def _say(es: str, en: str) -> dict[str, str]:
    return {"es": es, "en": en}


def _each(fn: Callable[[str], str]) -> dict[str, str]:
    return {"es": fn("es"), "en": fn("en")}


def both(v: Any, lang: str = "es") -> str:
    said = _said(v, lang) if isinstance(v, Mapping) else v
    return "" if said is None else show_value(said, lang) if isinstance(said, (Mapping, list, tuple)) else _str(said)


def _said(v: Mapping[str, Any], lang: str) -> Any:
    return next((v[k] for k in (lang, "es", "en") if v.get(k) is not None), None)


def _str(v: Any) -> str:
    """As JavaScript writes it: 35.0 is «35», True is «true»."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and math.isfinite(v) and v == int(v) and abs(v) < 1e21:
        return str(int(v))
    return repr(v) if isinstance(v, float) else str(v)


def num(value: Any, lang: str = "es", digits: int = 2) -> str:
    """1284.5 as «1.284,5» or "1,284.5"; ``digits`` is the most decimals."""
    n = float(value)
    if not math.isfinite(n):
        return _str(value)
    text = str(math.floor(abs(n) * 10 ** digits + 0.5 + 1e-9)).rjust(digits + 1, "0")
    whole, part = (text[:-digits], text[-digits:]) if digits else (text, "")
    part = part.rstrip("0")
    whole = f"{int(whole):,}".replace(",", "." if lang == "es" else ",")
    out = whole + (("," if lang == "es" else ".") + part if part else "")
    return ("−" if n < 0 and out != "0" else "") + out


def _fold(s: Any) -> str:
    return re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFKD", "" if s is None else _str(s))).lower()


def _squash(s: Any) -> str:
    return re.sub(r"\s+", " ", "" if s is None else _str(s)).strip()


def _exact(v: float) -> float:
    n = math.floor(v * 1e6 + 0.5) / 1e6
    return int(n) if n == int(n) else n


_TOKENS = re.compile(r"\s+|\w+|[^\s\w]")
_WORDS = re.compile(r"\w+")
_LITTLE = frozenset(("a al ante con de del e el en ese esa eso esta este esto la las le les lo los me mi mis muy ni no o para pero por que se si sin su sus te tu un una unas unos y ya "
                     "an and as at be but by for from he her his i in is it its my not of on or she so that the their them they this to was were we with you your").split())


def _is_word(t: str) -> bool:
    return bool(_WORDS.match(t))


def _cut(s: Any, n: int = 60) -> str:
    t = _squash(s)
    return t if len(t) <= n else re.sub(r"\s+\S*$", "", t[:n - 1]) + "…"


def _listed(items: Sequence[str], lang: str) -> str:
    if len(items) < 2:
        return "".join(items)
    last = items[-1]
    return ", ".join(items[:-1]) + ((" e " if re.match(r"h?i(?!e)", last, re.I) else " y ") if lang == "es" else " and ") + last


def _capital(s: str) -> str:
    return s[:1].upper() + s[1:]


_ORDINAL = {"es": ["", "primer", "segundo", "tercer", "cuarto", "quinto", "sexto", "séptimo", "octavo", "noveno", "décimo"],
            "en": ["", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]}


def _rising(values: Sequence[float], weights: Optional[Sequence[float]] = None) -> list[int]:
    """Indices of the heaviest rising subsequence of ``values`` (all different)."""
    order = sorted(set(values))
    rank = {v: i + 1 for i, v in enumerate(order)}
    best, who = [0.0] * (len(order) + 1), [-1] * (len(order) + 1)
    back, total = [-1] * len(values), [0.0] * len(values)
    for i, v in enumerate(values):
        r, top, source = rank[v], 0.0, -1
        k = r - 1
        while k > 0:
            if best[k] > top:
                top, source = best[k], who[k]
            k -= k & -k
        total[i], back[i] = top + (weights[i] if weights else 1), source
        k = r
        while k <= len(order):
            if total[i] > best[k]:
                best[k], who[k] = total[i], i
            k += k & -k
    at = -1
    for i, v in enumerate(total):
        if at < 0 or v > total[at]:
            at = i
    out = []
    while at >= 0:
        out.append(at)
        at = back[at]
    return out[::-1]


def _common(a: Sequence[Any], b: Sequence[Any], limit: float = 4e6) -> list[tuple[int, int]]:
    """Longest common subsequence: ``[(i, j)…]``. Common ends are cut first."""
    s, ea, eb = 0, len(a), len(b)
    out: list[tuple[int, int]] = []
    while s < ea and s < eb and a[s] == b[s]:
        out.append((s, s))
        s += 1
    tail = []
    while ea > s and eb > s and a[ea - 1] == b[eb - 1]:
        ea, eb = ea - 1, eb - 1
        tail.append((ea, eb))
    x, y = a[s:ea], b[s:eb]
    n, m = len(x), len(y)
    if n and m and n * m <= limit:
        table = [[0] * (m + 1)]
        for i in range(n - 1, -1, -1):
            below, row, item = table[-1], [0] * (m + 1), x[i]
            for j in range(m - 1, -1, -1):
                row[j] = below[j + 1] + 1 if item == y[j] else (below[j] if below[j] >= row[j + 1] else row[j + 1])
            table.append(row)
        table.reverse()
        i = j = 0
        while i < n and j < m:
            if x[i] == y[j]:
                out.append((s + i, s + j))
                i, j = i + 1, j + 1
            elif table[i + 1][j] >= table[i][j + 1]:
                i += 1
            else:
                j += 1
    return out + tail[::-1]


# ---- words of two sentences -----------------------------------------------------------------------------------------------------
def words(before: Any, after: Any) -> list[list[str]]:
    """What differs between two short texts, in pieces a person reads: ``[["=", …], ["-", …], ["+", …]]``."""
    before, after = "" if before is None else _str(before), "" if after is None else _str(after)
    a, b = _TOKENS.findall(before), _TOKENS.findall(after)
    whole = [p for p in (["-", before], ["+", after]) if p[1]]
    if not a or not b:
        return whole

    def solid(items: Iterable[str]) -> float:
        return sum((0.35 if _fold(t) in _LITTLE else 1.0) for t in items if _is_word(t))

    pairs = _common(a, b, 3e6)
    kept, one, two = solid(a[i] for i, _ in pairs), solid(a), solid(b)
    if max(one, two) > 2 and kept < max(min(one, two) * 0.34, max(one, two) * 0.12):
        return whole
    runs: list[dict[str, list[str]]] = []
    i = j = 0

    def gap(i1: int, j1: int) -> None:
        if i1 > i or j1 > j:
            runs.append({"del": a[i:i1], "ins": b[j:j1]})

    for x, y in pairs:
        gap(x, y)
        if runs and "same" in runs[-1]:
            runs[-1]["same"].append(a[x])
        else:
            runs.append({"same": [a[x]]})
        i, j = x + 1, y + 1
    gap(len(a), len(b))
    again = True
    while again:                                      # a stray «de la» between two changes is noise: they read as one
        again = False
        for k in range(1, len(runs) - 1):
            left, mid, right = runs[k - 1], runs[k], runs[k + 1]
            if "same" not in mid or "same" in left or "same" in right:
                continue
            weight, gone, new = solid(mid["same"]), solid(left["del"]) + solid(right["del"]), solid(left["ins"]) + solid(right["ins"])
            around, count = max(gone, new), sum(1 for t in mid["same"] if _is_word(t))
            lone = not count and len(left["del"]) + len(left["ins"]) > 0 and not (any(not t.isspace() for t in mid["same"]) and around < 3)
            if (lone and around > 0 and gone > 0 and new > 0) or (count and weight < 1 and around >= 2) or (count == 1 and weight == 1 and around >= 6):
                runs[k - 1:k + 2] = [{"del": left["del"] + mid["same"] + right["del"], "ins": left["ins"] + mid["same"] + right["ins"]}]
                again = True
                break
    out: list[list[str]] = []

    def push(kind: str, text: str) -> None:
        if text:
            if out and out[-1][0] == kind:
                out[-1][1] += text
            else:
                out.append([kind, text])

    for run in runs:
        if "same" in run:
            push("=", "".join(run["same"]))
            continue
        gone_, new_, lead, tail = run["del"], run["ins"], "", ""
        while gone_ and new_ and gone_[0].isspace() and new_[0].isspace():
            lead, gone_, new_ = lead + new_[0], gone_[1:], new_[1:]
        while gone_ and new_ and gone_[-1].isspace() and new_[-1].isspace():
            tail, gone_, new_ = new_[-1] + tail, gone_[:-1], new_[:-1]
        push("=", lead)
        push("-", "".join(gone_))
        push("+", "".join(new_))
        push("=", tail)
    return out


# ---- text: sentences ------------------------------------------------------------------------------------------------------------
_ABBREVIATION = re.compile(r"(?:^|[\s(«\"“¿¡—–-])(?:Sr|Sra|Srta|Sres|Dr|Dra|D|Dña|Ud|Uds|Vd|Vds|Mr|Mrs|Ms|St|Sto|Sta|Prof|Lic|Ing|Arq|Gral|Cap|Cía|Av|Avda|C|pág|págs|núm|p|pp|vs|cf|ca|ej|Ej|fig|Fig|cap|vol|ed|EE|UU|([^\W\d_]))\.$")
_OPENERS = re.compile(r"^[«“\"'‘(¿¡—–\-\[*_\s]+")


def _upper(c: str) -> bool:
    return bool(c) and (c.lower() != c or c.isnumeric())


def _abbreviated(tail: str) -> bool:
    m = _ABBREVIATION.search(tail)
    return bool(m) and (m.group(1) is None or m.group(1).isupper())


def sentences(text: Any, wide: Optional[bool] = None) -> dict[str, Any]:
    """A text in sentences that put together again give the same text: ``{head, units: [{t, tail, p, s, n, start, end, kind}]}``.
    They are the passages of a proposal, joined where the sentence goes on («El Sr. Ortiz», «—¿Quién? —dijo»)."""
    src = re.sub(r"\r\n?", "\n", "" if text is None else str(text))
    blank = wide if wide is not None else bool(re.search(r"\S[^\S\n]*\n[^\S\n]*\n", src))
    units: list[dict[str, Any]] = []
    head = ""
    for atom in passages(src):
        t = atom.strip()
        lead = atom[:atom.index(t)] if t else ""
        tail = atom[len(lead) + len(t):] if t else atom
        last = units[-1] if units else None
        if last:
            last["tail"] += lead if t else tail
        else:
            head += lead if t else tail
        if not t:
            continue
        if last:
            ends = bool(re.search(r"\n[^\S\n]*\n", last["tail"])) if blank else "\n" in last["tail"]
            goes = False
            if not ends:
                if "\n" in last["tail"]:
                    goes = not re.search(r"[.!?…:;»”\"|]$", last["t"]) and t[0].upper() != t[0]
                else:
                    goes = not _upper(_OPENERS.sub("", t[:40])[:1]) or (bool(re.search(r"[^.]\.$", last["t"])) and _abbreviated(last["t"][-13:]))
            if goes:
                last["t"] += last["tail"] + t
                last["tail"] = tail
                continue
            if ends:
                last["end"] = True
        units.append({"t": t, "tail": tail, "p": 0, "s": 0, "n": 0, "kind": "text", "start": not last or last["end"], "end": False})
    p, s, shown, kind = -1, 0, 0, "text"
    for i, u in enumerate(units):
        if u["start"]:
            p, s, whole, k = p + 1, 0, u["t"], i + 1
            while k < len(units) and not units[k]["start"]:
                whole += units[k]["t"]
                k += 1
            kind = "title" if re.match(r"#{1,6}\s", u["t"]) else "rule" if re.fullmatch(r"[\s*_~=·.\-—–#]+", whole) else "text"
            shown += kind == "text"
        u.update(p=p, s=s, n=shown, kind=kind)
        s += 1
    if units:
        units[-1]["end"] = True
    return {"head": head, "units": units, "paragraphs": p + 1}


class _Bag:
    __slots__ = ("bag", "total", "solid")

    def __init__(self, bag: dict[str, int], total: float, solid: int):
        self.bag, self.total, self.solid = bag, total, solid


def _weigh(w: str) -> int:
    return 3 if w in _LITTLE else 10                  # whole numbers: the same sum in any order


def _bag_of(text: str) -> _Bag:
    bag: dict[str, int] = {}
    total, solid = 0.0, 0
    for w in _WORDS.findall(_fold(text)):
        bag[w] = bag.get(w, 0) + 1
        total += _weigh(w)
        solid += w not in _LITTLE
    return _Bag(bag, total, solid)


class _Unit(dict):
    """A piece of text whose words are counted only if someone asks: in a long text nearly all of it is the same."""

    def __missing__(self, key: str) -> Any:
        if key != "bag":
            raise KeyError(key)
        self["bag"] = bag = _bag_of(self["t"])
        return bag


def _score(shared: float, a: _Bag, b: _Bag, near: bool) -> float:
    if not a.total or not b.total:
        return 0.0
    dice = 2 * shared / (a.total + b.total)
    return max(dice, 0.8 * shared / min(a.total, b.total)) if near and min(a.solid, b.solid) >= 3 else dice


def _alike(a: _Bag, b: _Bag, near: bool = False) -> float:
    x, y = (a.bag, b.bag) if len(a.bag) <= len(b.bag) else (b.bag, a.bag)
    return _score(sum(_weigh(w) * min(n, y[w]) for w, n in x.items() if w in y), a, b, near)


def _joined(bags: Iterable[_Bag]) -> _Bag:
    bag: dict[str, int] = {}
    total, solid = 0.0, 0
    for b in bags:
        for w, n in b.bag.items():
            bag[w] = bag.get(w, 0) + n
        total, solid = total + b.total, solid + b.solid
    return _Bag(bag, total, solid)


def _align(A: list[dict[str, Any]], B: list[dict[str, Any]], *, floor: float = 0.42, move_words: int = 4, move_like: float = 0.7) -> tuple[list[dict[str, Any]], list[int], list[int]]:
    """Pairs two lists of units (``{key, bag, words}``) in order, and then what changed places."""
    to_b, to_a = [-1] * len(A), [-1] * len(B)

    def pair(i: int, j: int) -> None:
        to_b[i], to_a[j] = j, i

    stack = [(0, len(A), 0, len(B))]
    while stack:
        a0, a1, b0, b1 = stack.pop()
        while a0 < a1 and b0 < b1 and A[a0]["key"] == B[b0]["key"]:
            pair(a0, b0)
            a0, b0 = a0 + 1, b0 + 1
        while a0 < a1 and b0 < b1 and A[a1 - 1]["key"] == B[b1 - 1]["key"]:
            a1, b1 = a1 - 1, b1 - 1
            pair(a1, b1)
        if a0 >= a1 or b0 >= b1:
            continue
        seen: dict[str, list[int]] = {}
        for i in range(a0, a1):
            e = seen.setdefault(A[i]["key"], [0, 0, 0, 0])
            e[0], e[1] = e[0] + 1, i
        for j in range(b0, b1):
            e2 = seen.get(B[j]["key"])
            if e2:
                e2[2], e2[3] = e2[2] + 1, j
        marks = [(e[1], e[3]) for e in seen.values() if e[0] == 1 and e[2] == 1]
        if not marks and (a1 - a0) * (b1 - b0) > 200000:
            marks = _likely(A, B, a0, a1, b0, b1)
        if marks:
            marks.sort()
            i, j = a0, b0
            for k in _rising([m[1] for m in marks], [1 + A[m[0]]["words"] + 0.1 / (1 + abs(m[0] - a0 - m[1] + b0)) for m in marks]):
                x, y = marks[k]
                pair(x, y)
                stack.append((i, x, j, y))
                i, j = x + 1, y + 1
            stack.append((i, a1, j, b1))
            continue
        n, m = a1 - a0, b1 - b0
        if n * m > 4e6:
            continue
        index: dict[str, list[tuple[int, int]]] = {}
        for j in range(m):
            for w, k in B[b0 + j]["bag"].bag.items():
                index.setdefault(w, []).append((j, k))
        same: dict[str, list[int]] = {}
        for j in range(m):
            same.setdefault(B[b0 + j]["key"], []).append(j)
        table = [[0.0] * (m + 1) for _ in range(n + 1)]
        scores: list[dict[int, float]] = [{} for _ in range(n)]
        for i in range(n - 1, -1, -1):
            x_ = A[a0 + i]
            shared: dict[int, float] = {}
            for w, c in x_["bag"].bag.items():
                for j, k in index.get(w, ()):
                    shared[j] = shared.get(j, 0.0) + _weigh(w) * min(c, k)
            good = {j: s for j, v in shared.items() if (s := _score(v, x_["bag"], B[b0 + j]["bag"], True)) >= floor}
            for j in same.get(x_["key"], ()):
                good[j] = 1.3
            scores[i] = good
            below, row = table[i + 1], table[i]
            for j in range(m - 1, -1, -1):
                skip = below[j] if below[j] >= row[j + 1] else row[j + 1]
                s_ = good.get(j)
                row[j] = skip if s_ is None or below[j + 1] + s_ <= skip else below[j + 1] + s_
        i = j = 0
        while i < n and j < m:
            s_ = scores[i].get(j)
            skip = max(table[i + 1][j], table[i][j + 1])
            if s_ is not None and abs(table[i][j] - (table[i + 1][j + 1] + s_)) < 1e-6 and table[i][j] > skip - 1e-9:
                pair(a0 + i, b0 + j)
                i, j = i + 1, j + 1
            elif table[i + 1][j] >= table[i][j + 1]:
                i += 1
            else:
                j += 1
    groups: list[dict[str, Any]] = []

    def free(items: list[int], k: int) -> bool:
        return 0 <= k < len(items) and items[k] == -1

    i = 0
    while i < len(A):                                 # one that became several, or several that became one
        if to_b[i] < 0:
            i += 1
            continue
        a, b = [i, i], [to_b[i], to_b[i]]
        again = A[i]["key"] != B[to_b[i]]["key"]
        while again:
            again = False
            bag_a, bag_b = _joined(u["bag"] for u in A[a[0]:a[1] + 1]), _joined(u["bag"] for u in B[b[0]:b[1] + 1])
            now, tries = _alike(bag_a, bag_b), []
            if a[0] == a[1]:
                tries += [(_alike(bag_a, _joined([bag_b, B[k]["bag"]])), "b", end) for end, k in ((1, b[1] + 1), (0, b[0] - 1)) if free(to_a, k)]
            if b[0] == b[1]:
                tries += [(_alike(bag_b, _joined([bag_a, A[k]["bag"]])), "a", end) for end, k in ((1, a[1] + 1), (0, a[0] - 1)) if free(to_b, k)]
            tries.sort(key=lambda x: -x[0])
            if tries and tries[0][0] > now + 0.06:
                _, side, end = tries[0]
                if side == "b":
                    b[end] += 1 if end else -1
                    to_a[b[end]] = i
                else:
                    a[end] += 1 if end else -1
                    to_b[a[end]] = b[0]
                again = True
        groups.append({"a": a, "b": b, "moved": False})
        i = max(i, a[1]) + 1
    loose: dict[str, list[int]] = {}
    for j in range(len(B)):
        if to_a[j] < 0:
            loose.setdefault(B[j]["key"], []).append(j)

    def jump(i: int, j: int) -> None:
        pair(i, j)
        run, same_ = groups[-1] if groups else None, A[i]["key"] == B[j]["key"]
        if run and run["moved"] and run["a"][1] == i - 1 and run["b"][1] == j - 1:
            run["a"][1], run["b"][1], run["same"] = i, j, run["same"] and same_
        else:
            groups.append({"a": [i, i], "b": [j, j], "moved": True, "same": same_})

    if loose:                                         # what changed places: the same words, or nearly, somewhere else
        for i in range(len(A)):
            if to_b[i] >= 0:
                continue
            run = groups[-1] if groups else None
            nxt = run["b"][1] + 1 if run and run["moved"] and run["a"][1] == i - 1 else -1
            if 0 < nxt < len(B) and to_a[nxt] < 0 and (A[i]["key"] == B[nxt]["key"] or _alike(A[i]["bag"], B[nxt]["bag"]) >= move_like):
                jump(i, nxt)
                continue
            if A[i]["words"] < move_words:
                continue
            j = next((k for k in loose.get(A[i]["key"], ()) if to_a[k] < 0), -1)
            if j < 0:
                continue
            jump(i, j)
            k = 1
            while i - k >= 0 and j - k >= 0 and to_b[i - k] < 0 and to_a[j - k] < 0 and A[i - k]["key"] == B[j - k]["key"]:
                pair(i - k, j - k)
                groups[-1]["a"][0], groups[-1]["b"][0] = i - k, j - k
                k += 1
        where: dict[str, list[int]] = {}
        for j in range(len(B)):
            if to_a[j] < 0:
                for w in B[j]["bag"].bag:
                    if w not in _LITTLE:
                        where.setdefault(w, []).append(j)
        for i in range(len(A)):
            if to_b[i] >= 0 or A[i]["bag"].solid < 4:
                continue
            tally: dict[int, int] = {}
            for w in A[i]["bag"].bag:
                found = where.get(w)
                if found and len(found) < 40:
                    for j in found:
                        tally[j] = tally.get(j, 0) + 1
            best, top = -1, move_like
            for j, _ in sorted(tally.items(), key=lambda e: (-e[1], e[0]))[:8]:
                if to_a[j] < 0 and (s_ := _alike(A[i]["bag"], B[j]["bag"])) > top:
                    best, top = j, s_
            if best >= 0:
                jump(i, best)
    return groups, to_a, to_b


def _likely(A: list[dict[str, Any]], B: list[dict[str, Any]], a0: int, a1: int, b0: int, b1: int) -> list[tuple[int, int]]:
    """Anchors for a big gap without exact ones: pairs that share their rarest words."""
    index: dict[str, list[int]] = {}
    for j in range(b0, b1):
        for w in B[j]["bag"].bag:
            index.setdefault(w, []).append(j)
    out, used = [], set()
    for i in range(a0, a1):
        tally: dict[int, None] = {}
        for w in A[i]["bag"].bag:
            found = index.get(w)
            if found and len(found) <= 12:
                tally.update(dict.fromkeys(found))
        best, top = -1, 0.5
        for j in tally:
            if j not in used and (s := _alike(A[i]["bag"], B[j]["bag"])) > top:
                best, top = j, s
        if best >= 0:
            used.add(best)
            out.append((i, best))
    return out


def _text_of(units: list[dict[str, Any]], r: Sequence[int]) -> str:
    return "".join(units[i]["t"] + (units[i]["tail"] if i < r[1] else "") for i in range(r[0], r[1] + 1))


def _wide(*texts: str) -> bool:
    return any(re.search(r"\S[^\S\n]*\n[^\S\n]*\n\s*\S", re.sub(r"\r\n?", "\n", t)) for t in texts)


def _plan_text(a: str, b: str) -> dict[str, Any]:
    """What stays and each change in its place; :func:`merge` walks it."""
    wide = _wide(a, b)
    X, Y = sentences(a, wide), sentences(b, wide)
    A, B = ([_Unit(u, key=_squash(u["t"]), words=len(_WORDS.findall(u["t"]))) for u in side["units"]] for side in (X, Y))
    brief = sum(u["words"] for u in [*A, *B]) < (len(A) + len(B)) * 4                              # a list: what moves in it are short lines
    groups, to_a, to_b = _align(A, B, move_words=1 if brief else 4)
    fixed, moved = sorted((g for g in groups if not g["moved"]), key=lambda g: g["b"][0]), [g for g in groups if g["moved"]]
    flow: list[dict[str, Any]] = []

    def place(units: list[dict[str, Any]], i: int) -> dict[str, int]:
        return {k: units[i][k] for k in ("p", "s", "n")}

    def make(op: str, how: str, ga: Optional[Sequence[int]], gb: Optional[Sequence[int]], **more: Any) -> dict[str, Any]:
        return {"op": op, "how": how, **({"to": place(B, gb[0])} if gb else {}), **({"from": place(A, ga[0])} if ga else {}),
                "before": _text_of(A, ga) if ga else None, "after": _text_of(B, gb) if gb else None, "ga": ga, "gb": gb, **more}

    def whole(units: list[dict[str, Any]], r: Sequence[int]) -> bool:
        return units[r[0]]["start"] and units[r[1]]["end"]

    def runs(items: list[int], units: list[dict[str, Any]]) -> list[list[int]]:
        out: list[list[int]] = []
        for i in items:
            if out and out[-1][1] == i - 1 and not units[i - 1]["end"]:
                out[-1][1] = i
            else:
                out.append([i, i])
        return out

    leaving, arriving = {g["a"][0]: g for g in moved}, {g["b"][0]: g for g in moved}
    i = j = 0
    prev: Optional[dict[str, Any]] = None
    end = {"a": [len(A), len(A)], "b": [len(B), len(B)], "last": True}
    for g in [*fixed, end]:
        final = "last" in g
        ga, gb = g["a"], g["b"]
        gone = runs([k for k in range(i, ga[0]) if to_b[k] < 0], A)
        new = runs([k for k in range(j, gb[0]) if to_a[k] < 0], B)
        exits, entries = [leaving[k] for k in range(i, ga[0]) if k in leaving], [arriving[k] for k in range(j, gb[0]) if k in arriving]
        if prev is not None and not final:
            inside = not A[prev["a"][1]]["end"] or not A[ga[0]]["start"]
        elif prev is not None:
            inside = not A[prev["a"][1]]["end"]
        else:
            inside = not final and not A[ga[0]]["start"]
        items: list[tuple[float, int, dict[str, Any], str]] = []
        if len(gone) == 1 and len(new) == 1 and (inside or whole(A, gone[0]) == whole(B, new[0])) and not (whole(A, gone[0]) and gone[0][1] > gone[0][0] + 1):
            items.append((gone[0][0], new[0][0], make("change", "rewritten", gone[0], new[0]), "whole"))
        else:
            items += [(r[0], -1, make("remove", "paragraph" if whole(A, r) else "sentence", r, None, size=r[1] - r[0] + 1), "whole") for r in gone]
            items += [(math.inf, r[0], make("add", "paragraph" if whole(B, r) else "sentence", None, r, size=r[1] - r[0] + 1), "whole") for r in new]
        for m, side in [*((m, "from") for m in exits), *((m, "to") for m in entries)]:
            if "c" not in m:
                m["c"] = make("move", "paragraph" if whole(A, m["a"]) or whole(B, m["b"]) else "sentence", m["a"], m["b"], size=m["a"][1] - m["a"][0] + 1, edited=not m["same"])
            items.append((m["a"][0], -1, m["c"], side) if side == "from" else (math.inf, m["b"][0], m["c"], side))
        items.sort(key=lambda x: (x[0] == math.inf, x[0] if x[0] != math.inf else x[1]))
        flow += [{"c": c, "side": side, "ga": None if side == "to" else c["ga"], "gb": None if side == "from" else c["gb"]} for _, _, c, side in items]
        if final:
            break
        if prev is not None and prev["a"][1] == ga[0] - 1 and prev["b"][1] == gb[0] - 1 and A[prev["a"][1]]["end"] != B[prev["b"][1]]["end"]:
            c = make("change", "split" if B[prev["b"][1]]["end"] else "joined", prev["a"], gb)
            c["before"] = A[prev["a"][1]]["t"] + A[prev["a"][1]]["tail"] + A[ga[0]]["t"]
            c["after"] = B[prev["b"][1]]["t"] + B[prev["b"][1]]["tail"] + B[gb[0]]["t"]
            flow.append({"brk": c, "bi": prev["b"][1]})
        if ga[0] == ga[1] and gb[0] == gb[1] and A[ga[0]]["key"] == B[gb[0]]["key"]:
            flow.append({"same": True, "ga": ga, "gb": gb})
        else:
            c = make("change", _how_text(_text_of(A, ga), _text_of(B, gb), ga, gb), ga, gb)
            flow.append({"c": c, "side": "whole", "ga": ga, "gb": gb})
        prev, i, j = g, ga[1] + 1, gb[1] + 1
    changes = [f.get("c") or f["brk"] for f in flow if ("c" in f and f["side"] != "from") or "brk" in f]
    return {"flow": flow, "changes": changes, "A": A, "B": B, "head": (X["head"], Y["head"]), "paragraphs": [X["paragraphs"], Y["paragraphs"]]}


def _how_text(before: str, after: str, ga: Sequence[int], gb: Sequence[int]) -> str:
    x, y = _WORDS.findall(before), _WORDS.findall(after)
    if _WORDS.findall(_fold(before)) == _WORDS.findall(_fold(after)):
        return "punctuation" if x == y else "spelling"
    if ga[1] == ga[0] and gb[1] > gb[0]:
        return "divided"
    if gb[1] == gb[0] and ga[1] > ga[0]:
        return "fused"
    return "shorter" if len(y) < len(x) else "longer" if len(y) > len(x) else "words"


def _up_to_the_cut(plan: dict[str, Any], cut_a: bool, cut_b: bool) -> None:
    """When a side is only the beginning of the thing (``truncated``), what comes after the cut is not a change: it leaves the plan."""
    flow = plan["flow"]
    last = max((i for i, f in enumerate(flow) if "same" in f or (f.get("ga") and f.get("gb"))), default=-1)

    def over(i: int, f: dict[str, Any]) -> bool:
        c = f.get("c") or f.get("brk")
        if c is None or c["op"] == "move":
            return False
        return any(cut and ((c[side] and c[side][1] == len(units) - 1) or (i > last and not c[side])) for cut, side, units in ((cut_a, "ga", plan["A"]), (cut_b, "gb", plan["B"])))

    out = {id(f.get("c") or f.get("brk")) for i, f in enumerate(flow) if over(i, f)}
    plan["flow"] = [f for f in flow if id(f.get("c") or f.get("brk")) not in out or "same" in f]
    plan["changes"] = [c for c in plan["changes"] if id(c) not in out]


def _compare_text(a: str, b: str, cut_a: bool = False, cut_b: bool = False) -> dict[str, Any]:
    plan = _plan_text(a, b)
    if cut_a or cut_b:
        _up_to_the_cut(plan, cut_a, cut_b)
    for c in plan["changes"]:
        if c["op"] == "change" and c["how"] == "rewritten":
            c["parts"] = [["-", c["before"]], ["+", c["after"]]]
        elif (c["op"] == "change" and c["how"] not in ("split", "joined")) or (c["op"] == "move" and c["edited"]):
            c["parts"] = words(c["before"], c["after"])
        at = c.get("to") or c["from"]
        n = at["n"] or at["p"] + 1
        c["path"] = f"p{at['p'] + 1}/s{at['s'] + 1}"
        c["label"] = _say(f"Párrafo {n}", f"Paragraph {n}") if c["how"] in ("paragraph", "split", "joined") else _say(f"Párrafo {n}, frase {at['s'] + 1}", f"Paragraph {n}, sentence {at['s'] + 1}")
    count = [sum(u["words"] for u in plan[k]) for k in ("A", "B")]
    return {"changes": plan["changes"], "clauses": _text_clauses(plan, [0, 0] if cut_a or cut_b else count), "plan": plan, "partial": cut_a or cut_b,
            "measures": {"words": count, "paragraphs": plan["paragraphs"], "sentences": [len(plan["A"]), len(plan["B"])]}}


def _replaced(changes: list[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """The same word put in place of another again and again."""
    tally: dict[tuple[str, str], list[Any]] = {}
    for c in changes:
        parts = c.get("parts") or []
        for x, y in zip(parts, parts[1:]):
            if x[0] == "-" and y[0] == "+" and len(x[1]) < 40 and len(y[1]) < 40 and _is_word(x[1]):
                e = tally.setdefault((x[1].strip(), y[1].strip()), [0, []])
                e[0] += 1
                if not any(k is c for k in e[1]):
                    e[1].append(c)
    if not tally:
        return None
    (gone, new), (times, where) = max(tally.items(), key=lambda e: e[1][0])
    if times < 3:
        return None
    only = [c for c in where if all(p[1].strip() == (gone if p[0] == "-" else new) for p in c["parts"] if p[0] != "=")]
    return {"from": gone, "to": new, "times": times, "only": only}


class _Clauses(list):
    def add(self, weight: float, es: str, en: str) -> None:
        self.append({"weight": weight, "es": es, "en": en})


def _text_clauses(plan: dict[str, Any], count: list[int]) -> _Clauses:
    changes, A, B = plan["changes"], plan["A"], plan["B"]
    out = _Clauses()
    if len(A) <= 1 and len(B) <= 1 and len(changes) == 1 and changes[0]["before"] and changes[0]["after"]:
        x, y = _cut(changes[0]["before"], 40), _cut(changes[0]["after"], 40)
        out.add(9, f"«{x}» pasa a «{y}»", f"“{x}” becomes “{y}”")
        return out
    left, swap = changes, _replaced(changes)
    if swap:
        out.add(10, f"«{swap['from']}» pasa a «{swap['to']}» en {swap['times']} sitios", f"“{swap['from']}” becomes “{swap['to']}” in {swap['times']} places")
        left = [c for c in changes if not any(c is o for o in swap["only"])]

    def of(op: str, *how: str) -> list[dict[str, Any]]:
        return [c for c in left if c["op"] == op and (not how or c["how"] in how)]

    def phrases(n: int) -> tuple[str, str]:
        return ("una frase", "one sentence") if n == 1 else (f"{n} frases", f"{n} sentences")

    edits = of("change", "shorter", "longer", "words", "divided", "fused", "rewritten")
    kinds = [(n, k) for k in (("shorter", "más corta", "más cortas", "shorter"), ("longer", "más larga", "más largas", "longer"), ("words", "cambiada", "cambiadas", "changed"),
                              ("rewritten", "reescrita", "reescritas", "rewritten"), ("divided", "partida", "partidas", "divided"), ("fused", "unida a la de al lado", "unidas a la de al lado", "merged"))
             if (n := sum(1 for c in edits if c["how"] == k[0]))]
    if len(kinds) > 2:
        es, en = phrases(len(edits))
        out.add(8, f"{es} cambiadas", f"{en} changed")
    else:
        for k, (n, w) in enumerate(sorted(kinds, key=lambda e: -e[0])):
            one = n == 1
            out.add(8 - k / 10, f"{('una' if one else n) if k else phrases(n)[0]} {w[1] if one else w[2]}", f"{'one' if one else n} {w[3]}" if k else f"{'one' if one else n} {w[3]} sentence{'' if one else 's'}")
    gone, fresh = of("remove", "paragraph"), of("add", "paragraph")
    last = [max([0, *(u["n"] for u in units)]) for units in (A, B)]

    def heading(c: dict[str, Any]) -> Optional[str]:
        t = c["before"] or c["after"] or ""
        return _cut(re.sub(r"^#+\s*", "", t), 30) if t.startswith("#") else None

    if len(gone) == 1:
        c = gone[0]
        n = c["from"]["n"] or c["from"]["p"] + 1
        if (h := heading(c)) is not None:
            out.add(7, f"fuera el título «{h}»", f"the heading “{h}” is out")
        elif last[0] > 1 and c["from"]["n"] == last[0]:
            out.add(7, "fuera el último párrafo", "the last paragraph is out")
        elif 0 < n <= 10:
            out.add(7, f"fuera el {_ORDINAL['es'][n]} párrafo", f"the {_ORDINAL['en'][n]} paragraph is out")
        else:
            out.add(7, f"fuera el párrafo {n}", f"paragraph {n} is out")
    elif gone:
        ns = [str(c["from"]["n"] or c["from"]["p"] + 1) for c in gone]
        if len(gone) <= 3:
            out.add(7, f"fuera los párrafos {_listed(ns, 'es')}", f"paragraphs {_listed(ns, 'en')} are out")
        else:
            out.add(7, f"fuera {len(gone)} párrafos", f"{len(gone)} paragraphs are out")
    if len(fresh) == 1:
        c = fresh[0]
        n = c["to"]["n"] or c["to"]["p"] + 1
        if (h := heading(c)) is not None:
            out.add(6, f"título nuevo, «{h}»", f"new heading, “{h}”")
        else:
            es, en = ("al principio", "at the start") if n == 1 else ("al final", "at the end") if n == last[1] else (f"tras el {n - 1}", f"after {n - 1}")
            out.add(6, f"un párrafo nuevo {es}", f"a new paragraph {en}")
    elif fresh:
        out.add(6, f"{len(fresh)} párrafos nuevos", f"{len(fresh)} new paragraphs")
    jumps, hops = of("move", "paragraph"), of("move", "sentence")
    if len(jumps) == 1:
        c = jumps[0]
        n, first, final = c["to"]["n"], c["from"]["n"], A[c["ga"][1]]["n"]
        who = (f"los párrafos {first} a {final} pasan", f"paragraphs {first} to {final} move") if final > first else (f"el párrafo {first} pasa", f"paragraph {first} moves")
        es, en = ("al principio", "to the start") if n == 1 else ("al final", "to the end") if B[c["gb"][1]]["n"] == last[1] else (f"al {n}", f"to {n}")
        out.add(5, f"{who[0]} {es}", f"{who[1]} {en}")
    elif jumps:
        out.add(5, f"{len(jumps)} párrafos cambian de sitio", f"{len(jumps)} paragraphs move")
    if hops:
        out.add(5, "una frase cambia de sitio" if len(hops) == 1 else f"{len(hops)} frases cambian de sitio", "one sentence moves" if len(hops) == 1 else f"{len(hops)} sentences move")
    lost, won = (sum(c.get("size") or 1 for c in of(op, "sentence")) for op in ("remove", "add"))
    if lost:
        out.add(6.5, f"{phrases(lost)[0]} menos", f"{phrases(lost)[1]} fewer")
    if won:
        out.add(6.4, "una frase nueva" if won == 1 else f"{won} frases nuevas", "a new sentence" if won == 1 else f"{won} new sentences")
    splits, joins = len(of("change", "split")), len(of("change", "joined"))
    if splits:
        out.add(3, "un párrafo partido en dos" if splits == 1 else f"{splits} párrafos partidos", "one paragraph split in two" if splits == 1 else f"{splits} paragraphs split")
    if joins:
        out.add(3, "dos párrafos juntos" if joins == 1 else f"{joins} párrafos unidos al siguiente", "two paragraphs joined" if joins == 1 else f"{joins} paragraphs joined to the next")
    marks, spell = len(of("change", "punctuation")), len(of("change", "spelling"))
    if marks:
        out.add(2, f"puntuación en {phrases(marks)[0]}", f"punctuation in {phrases(marks)[1]}")
    if spell:
        out.add(2.5, f"ortografía o mayúsculas en {phrases(spell)[0]}", f"spelling or capitals in {phrases(spell)[1]}")
    delta = count[1] - count[0]
    if abs(delta) >= 30 and abs(delta) >= count[0] * 0.02 and count[0] and count[1]:
        out.add(4, f"{num(abs(delta), 'es')} palabras {'menos' if delta < 0 else 'más'}", f"{num(abs(delta), 'en')} words {'fewer' if delta < 0 else 'more'}")
    return out


def _merge_text(a: str, b: str, plan: dict[str, Any], keep: set[str]) -> str:
    A, B = plan["A"], plan["B"]
    out: list[dict[str, Any]] = []
    breaks: dict[int, bool] = {}

    def take(units: list[dict[str, Any]], r: Sequence[int], side: str) -> None:
        for k in range(r[0], r[1] + 1):
            out.append({"t": units[k]["t"], "a": k if side == "a" else None, "b": k if side == "b" else None})

    for f in plan["flow"]:
        if "brk" in f:
            breaks[f["bi"]] = f["brk"]["id"] in keep
            continue
        ga, gb = f["ga"], f["gb"]
        if "same" in f:
            out.append({"t": B[gb[0]]["t"], "a": ga[0], "b": gb[0]})
            continue
        yes = f["c"]["id"] in keep
        if f["side"] == "from":
            if not yes:
                take(A, ga, "a")
        elif f["side"] == "to":
            if yes:
                take(B, gb, "b")
        else:
            mine, units, other, side, back = (gb, B, ga, "b", "a") if yes else (ga, A, gb, "a", "b")
            if mine:
                take(units, mine, side)
                if other:
                    out[-1][back] = other[1]
                    first = out[len(out) - (mine[1] - mine[0] + 1)]
                    if first[back] is None:
                        first[back] = other[0]
    wide = next((u["tail"] for u in [*A, *B] if u["end"] and "\n" in u["tail"]), "\n\n")
    text = plan["head"][0]
    for u, n in zip(out, [*out[1:], None]):
        text += u["t"]
        if n is None:
            break
        next_a, next_b = (u[k] is not None and n[k] is not None and n[k] == u[k] + 1 for k in ("a", "b"))
        if next_b and next_a:
            text += (A[u["a"]] if breaks.get(u["b"]) is False else B[u["b"]])["tail"]
        elif next_b:
            text += B[u["b"]]["tail"]
        elif next_a:
            text += A[u["a"]]["tail"]
        else:
            ended = B[u["b"]]["end"] if u["b"] is not None else A[u["a"]]["end"]
            starts = B[n["b"]]["start"] if n["b"] is not None else A[n["a"]]["start"]
            text += wide if ended or starts else " "
    return text + ((A[-1]["tail"] if A else "") or (B[-1]["tail"] if B else ""))


# ---- code: lines ----------------------------------------------------------------------------------------------------------------
_FUNCTION = re.compile(r"^\s*(?:export\s+|default\s+|async\s+|public\s+|private\s+|protected\s+|static\s+)*(?:def|class|function\*?|func|fn|interface|struct|enum|impl|sub)\s+([\w$.]+)"
                       r"|^\s*(?:export\s+)?(?:const|let|var)\s+([\w$]+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[^\W\d][\w$]*)\s*=>")


def _lines_of(s: Any) -> list[str]:
    lines = re.sub(r"\r\n?", "\n", "" if s is None else str(s)).split("\n")
    return lines[:-1] if len(lines) > 1 and lines[-1] == "" else lines


def _plan_code(a: Any, b: Any) -> dict[str, Any]:
    X, Y = _lines_of(a), _lines_of(b)
    A, B = ([_Unit(t=t, key=t.rstrip(), words=4 if len(t.strip()) > 2 else 0) for t in lines] for lines in (X, Y))
    groups, _, _ = _align(A, B, floor=0.5, move_words=9, move_like=9)
    flow: list[dict[str, Any]] = []
    i = j = 0
    hunk: Optional[dict[str, Any]] = None

    def shut() -> None:
        nonlocal hunk
        if hunk is None:
            return
        x, y = hunk["a"], hunk["b"]
        op = "add" if x[1] < x[0] else "remove" if y[1] < y[0] else "change"
        before, after = X[x[0]:x[1] + 1], Y[y[0]:y[1] + 1]
        indent = op == "change" and [t.strip() for t in before] == [t.strip() for t in after]
        flow.append({"c": {"op": op, "how": "indent" if indent else "lines", "before": None if op == "add" else "\n".join(before), "after": None if op == "remove" else "\n".join(after),
                           "lines": {"a": [x[0] + 1, x[1] + 1], "b": [y[0] + 1, y[1] + 1]}, "rows": hunk["rows"], "ga": x, "gb": y}})
        hunk = None

    for g in [*sorted((g for g in groups if not g["moved"]), key=lambda g: g["b"][0]), None]:
        ai, bj = (g["a"][0], g["b"][0]) if g else (len(A), len(B))
        if ai > i or bj > j:
            hunk = hunk or {"a": [i, i - 1], "b": [j, j - 1], "rows": []}
            hunk["rows"] += [(k, -1) for k in range(i, ai)] + [(-1, k) for k in range(j, bj)]
            hunk["a"][1], hunk["b"][1], i, j = ai - 1, bj - 1, ai, bj
        if g is None:
            break
        ga, gb = g["a"], g["b"]
        if ga[0] == ga[1] and gb[0] == gb[1] and A[ga[0]]["key"] == B[gb[0]]["key"]:
            shut()
            if flow and "same" in flow[-1]:
                flow[-1]["ga"][1], flow[-1]["gb"][1] = i, j
            else:
                flow.append({"same": True, "ga": [i, i], "gb": [j, j]})
        else:
            hunk = hunk or {"a": [i, i - 1], "b": [j, j - 1], "rows": []}
            hunk["rows"] += [(ga[0] + k if ga[0] + k <= ga[1] else -1, gb[0] + k if gb[0] + k <= gb[1] else -1) for k in range(max(ga[1] - ga[0], gb[1] - gb[0]) + 1)]
            hunk["a"][1], hunk["b"][1] = ga[1], gb[1]
        i, j = ga[1] + 1, gb[1] + 1
    shut()
    return {"flow": flow, "changes": [f["c"] for f in flow if "c" in f], "X": X, "Y": Y}


def _compare_code(a: Any, b: Any) -> dict[str, Any]:
    plan = _plan_code(a, b)
    changes, X, Y = plan["changes"], plan["X"], plan["Y"]
    where: dict[str, None] = {}
    more = less = edited = 0
    for c in changes:
        at, lines = (c["ga"][0], X) if c["op"] == "remove" else (c["gb"][0], Y)
        name = ""
        for k in range(min(at, len(lines) - 1), max(-1, at - 400), -1):
            m = _FUNCTION.match(lines[k])
            if m:
                name = m.group(1) or m.group(2)
                break
        if name:
            where[name] = None
        c["path"] = f"l{at + 1}"
        c["label"] = _say(f"Línea {at + 1}, en {name}", f"Line {at + 1}, in {name}") if name else _say(f"Línea {at + 1}", f"Line {at + 1}")
        for x, y in c["rows"]:
            more, less, edited = more + (x < 0), less + (y < 0), edited + (x >= 0 and y >= 0 and X[x] != Y[y])
        if c["op"] == "change" and len(c["rows"]) <= 400:
            c["parts"] = []
            for k, (x, y) in enumerate(c["rows"]):
                end = "\n" if k < len(c["rows"]) - 1 else ""
                c["parts"] += [["+", Y[y] + end]] if x < 0 else [["-", X[x] + end]] if y < 0 else [p for p in [*words(X[x], Y[y]), ["=", end]] if p[1]]
        elif c["op"] == "change":
            c["parts"] = [["-", c["before"]], ["+", c["after"]]]
    out = _Clauses()

    def lines_(n: int) -> tuple[str, str]:
        return ("una línea", "one line") if n == 1 else (f"{num(n, 'es')} líneas", f"{num(n, 'en')} lines")

    if changes and all(c["how"] == "indent" for c in changes):
        out.add(8, "solo cambia el sangrado", "only the indentation changes")
    else:
        if edited:
            out.add(8, f"{lines_(edited)[0]} cambiada{'' if edited == 1 else 's'}", f"{lines_(edited)[1]} changed")
        if more:
            out.add(7, f"{lines_(more)[0]} nueva{'' if more == 1 else 's'}", "a new line" if more == 1 else f"{num(more, 'en')} new lines")
        if less:
            out.add(6, f"{lines_(less)[0]} menos", f"{lines_(less)[1]} fewer")
    if changes and 0 < len(where) <= 3:
        out.add(5, f"en {_listed(list(where), 'es')}", f"in {_listed(list(where), 'en')}")
    elif len(changes) > 1:
        out.add(5, f"en {len(changes)} sitios", f"in {len(changes)} places")
    return {"changes": changes, "clauses": out, "plan": plan, "measures": {"lines": [len(X), len(Y)]}}


def _merge_code(b: str, plan: dict[str, Any], keep: set[str]) -> str:
    out: list[str] = []
    for f in plan["flow"]:
        r = f["gb"] if "same" in f else f["c"]["gb"] if f["c"]["id"] in keep else None
        out += plan["Y"][r[0]:r[1] + 1] if r is not None else plan["X"][f["c"]["ga"][0]:f["c"]["ga"][1] + 1]
    return "\n".join(out) + ("\n" if b.endswith("\n") else "")


# ---- tables ---------------------------------------------------------------------------------------------------------------------
def _formula(c: Any) -> Optional[str]:
    if isinstance(c, Mapping):
        return re.sub(r"^=?", "=", str(c["f"]), count=1) if c.get("f") else None
    return c if isinstance(c, str) and re.match(r"=[^=\s]", c) else None


def _value(c: Any) -> Any:
    return c.get("v") if isinstance(c, Mapping) and ("v" in c or "f" in c) else c


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _cell_text(c: Any) -> str:
    v = _value(c)
    return "" if v is None else json.dumps(v, ensure_ascii=False, separators=(",", ":")) if isinstance(v, (Mapping, list, tuple)) else _squash(v)


_RAGGED = re.compile(r"^\s|\s$|\s\s|[^\S ]")


def _cell_key(c: Any) -> str:
    kind = type(c)
    if kind is str and not c.startswith("="):
        return _squash(c) if _RAGGED.search(c) else c
    if kind is int or (kind is float and c != c // 1):
        return f"#{c!r}"
    v, f = _value(c), _formula(c)
    return ("#" + _str(v) if _number(v) else _cell_text(c)) + ("\u0001" + f if f else "")


def _show_cell(c: Any, lang: str) -> str:
    v = _value(c)
    return num(v, lang, 4) if _number(v) else (("sí" if lang == "es" else "yes") if v else "no") if isinstance(v, bool) else _cell_text(c)


def parse_number(value: Any) -> Optional[float]:
    """A number written by a person: «1.284,50 €», "3,5 %", "1,234.5". None when it is not one."""
    if _number(value):
        return value if math.isfinite(value) else None
    m = re.match(r"^([≈~]?\s*[€$£]?\s*[-+−]?\s*[€$£]?\s*)(\d[\d.,\s]*)([^\d]{0,8})$", _squash(value if value is not None else ""))
    if not m or re.search(r"[/:]", m.group(3)):
        return None
    s = re.sub(r"[.,]$", "", re.sub(r"\s", "", m.group(2)), count=1)
    dot, comma = s.rfind("."), s.rfind(",")
    if dot >= 0 and comma >= 0:
        s = s.replace(",", "") if dot > comma else s.replace(".", "").replace(",", ".", 1)
    elif re.match(r"^\d{1,3}([.,]\d{3})+$", s) and not s.startswith("0"):
        s = re.sub(r"[.,]", "", s)
    else:
        s = s.replace(",", ".", 1)
    if not re.match(r"^\d+(\.\d+)?$", s) or not s.isascii():
        return None
    n: float = float(s)
    n = int(n) if n == int(n) else n
    return -n if re.search(r"[-−]", m.group(1)) else n


_KEY_NAMES = re.compile(r"^(id|uid|uuid|codigo|code|sku|ref|referencia|clave|key|isbn|nif|dni|n[.º]?)$")
_NOT_SUMS = re.compile(r"^(id|n[º.]?|año|ano|year|mes|month|dia|day|fecha|date|codigo|code|cp|telefono|phone|edad|age|orden|order|puesto|posicion|rank)$|%|porcentaje|percent|media|average|ratio")


def _plan_table(a: Mapping[str, Any], b: Mapping[str, Any]) -> dict[str, Any]:
    RA, RB = a.get("rows") or [], b.get("rows") or []

    def columns(t: Mapping[str, Any], rows: Sequence[Any]) -> list[Any]:
        names = list(t.get("columns") or [])
        return names + [""] * (max([0, *(len(r) for r in rows)]) - len(names))

    CA, CB = columns(a, RA), columns(b, RB)

    def at(row: Sequence[Any], k: int) -> Any:
        return row[k] if 0 <= k < len(row) else None

    def name_key(c: Any) -> str:
        return _fold(_squash(both(c)))

    col_b, used = [-1] * len(CB), set()
    for j, c in enumerate(CB):
        k = name_key(c)
        i = next((n for n, x in enumerate(CA) if n not in used and name_key(x) == k), -1) if k else -1
        if i >= 0:
            col_b[j] = i
            used.add(i)
    free_b, free_a = [j for j in range(len(CB)) if col_b[j] < 0], [i for i in range(len(CA)) if i not in used]
    if len(free_b) == len(CB) == len(CA) and not any(name_key(c) for c in CA):
        col_b = list(range(len(CB)))
    elif free_a and free_b:                           # a column with another name and the same things
        def share(i: int, j: int) -> float:
            seen: dict[str, int] = {}
            filled = hit = n = 0
            for r in RA:
                if k := _cell_key(at(r, i)):
                    seen[k] = seen.get(k, 0) + 1
                    filled += 1
            for r in RB:
                if k := _cell_key(at(r, j)):
                    n += 1
                    if seen.get(k, 0) > 0:
                        seen[k] -= 1
                        hit += 1
            return hit / max(1, filled, n)
        for s, i, j in sorted(((share(i, j), i, j) for i in free_a for j in free_b), key=lambda p: (-p[0], p[1])):
            if s >= (0.3 if i == j and len(CA) == len(CB) else 0.6) and col_b[j] < 0 and i not in used:
                col_b[j] = i
                used.add(i)
    linked = [(i, j) for j, i in enumerate(col_b) if i >= 0]
    keys_a, keys_b = [[_cell_key(at(r, i)) for i, _ in linked] for r in RA], [[_cell_key(at(r, j)) for _, j in linked] for r in RB]
    to_a, to_b = [-1] * len(RB), [-1] * len(RA)

    def pair(i: int, j: int) -> None:
        to_b[i], to_a[j] = j, i

    full: dict[tuple[str, ...], list[int]] = {}
    for i, k in enumerate(keys_a):
        full.setdefault(tuple(k), []).append(i)
    for j, k in enumerate(keys_b):
        found = full.get(tuple(k))
        if found:
            pair(found.pop(0), j)
    key, best = -1, 0.5                               # the column that names each row
    for n, (i, j) in enumerate(linked):
        x, y = [k[n] for k in keys_a if k[n]], [k[n] for k in keys_b if k[n]]
        if not x or not y or len(x) < len(RA) * 0.98 or len(y) < len(RB) * 0.98:
            continue
        sx, sy = set(x), set(y)
        if len(sx) < len(x) * 0.98 or len(sy) < len(y) * 0.98:
            continue
        score = len(sx & sy) / min(len(sx), len(sy)) + (0.6 if _KEY_NAMES.match(name_key(CB[j]) or name_key(CA[i])) else 0)
        if score > best + 1e-9:
            best, key = score, n
    if key >= 0:
        where = {k[key]: i for i, k in enumerate(keys_a) if to_b[i] < 0}
        for j, k in enumerate(keys_b):
            if to_a[j] < 0 and k[key] in where and to_b[where[k[key]]] < 0:
                pair(where[k[key]], j)
    weights = []                                      # the rest by how much they share, rare values counting more
    for n in range(len(linked)):
        vals = [k[n] for k in [*keys_a, *keys_b] if k[n]]
        weights.append(0.15 + len(set(vals)) / len(vals) if vals else 0.0)
    index: dict[tuple[int, str], list[int]] = {}
    for i, k in enumerate(keys_a):
        if to_b[i] < 0:
            for n, v in enumerate(k):
                if v:
                    index.setdefault((n, v), []).append(i)
    wanted = []
    for j, k in enumerate(keys_b):
        if to_a[j] >= 0:
            continue
        tally: dict[int, float] = {}
        for n, v in enumerate(k):
            hits = index.get((n, v)) if v else None
            if hits and len(hits) <= 60:
                for i in hits:
                    tally[i] = tally.get(i, 0.0) + weights[n]
        top = sum(weights[n] for n, v in enumerate(k) if v) or 1
        for i, s in tally.items():
            like = s / max(top, sum(weights[n] for n, v in enumerate(keys_a[i]) if v) or 1)
            if like >= (0.6 if key >= 0 else 0.34):
                wanted.append((like, -abs(i - j), i, j))
    for _, _, i, j in sorted(wanted, key=lambda w: (-w[0], -w[1])):
        if to_b[i] < 0 and to_a[j] < 0:
            pair(i, j)
    if key < 0:
        for j in range(len(RB)):
            if to_a[j] < 0:
                i = 0 if j == 0 else to_a[j - 1] + 1
                after = to_a[j + 1] if j + 1 < len(RB) else len(RA)
                if i < len(RA) and to_b[i] < 0 and (j == 0 or to_a[j - 1] >= 0) and after == i + 1:
                    pair(i, j)
    matched = [j for j in range(len(RB)) if to_a[j] >= 0]
    still = {matched[k] for k in _rising([to_a[j] for j in matched])}
    firm = [j for j in range(len(CB)) if col_b[j] >= 0]
    kept = {firm[k] for k in _rising([col_b[j] for j in firm])}
    return {"CA": CA, "CB": CB, "RA": RA, "RB": RB, "colB": col_b, "toA": to_a, "toB": to_b, "jumped": [j for j in matched if j not in still],
            "colsMoved": [j for j in firm if j not in kept], "keyCol": linked[key] if key >= 0 else None, "linked": linked, "at": at, "keysA": keys_a, "keysB": keys_b}


def _compare_table(a: Mapping[str, Any], b: Mapping[str, Any]) -> dict[str, Any]:
    plan = _plan_table(a, b)
    cut_a, cut_b = ((t.get("total") or 0) > len(t.get("rows") or []) for t in (a, b))
    if cut_a or cut_b:                                # only the first rows came: what is beyond them is neither new nor gone
        last_a, last_b = (max((i for i, k in enumerate(to) if k >= 0), default=-1) for to in (plan["toB"], plan["toA"]))
        if cut_b:
            plan["RA"] = plan["RA"][:last_a + 1]
        if cut_a:
            plan["RB"] = plan["RB"][:last_b + 1]
    CA, CB, RA, RB, col_b, to_a, to_b, at = (plan[k] for k in ("CA", "CB", "RA", "RB", "colB", "toA", "toB", "at"))
    key_col, linked, jumped = plan["keyCol"], plan["linked"], plan["jumped"]
    changes: list[dict[str, Any]] = []

    def col_name(c: Any, k: int) -> dict[str, str]:
        return _each(lambda l: _squash(both(c, l)) or (f"columna {k + 1}" if l == "es" else f"column {k + 1}"))

    def wordy(rows: Sequence[Any], width: int) -> int:
        for k in range(width):
            seen = [t for r in rows[:200] if (t := _cell_text(at(r, k)))]
            if seen and sum(1 for v in seen if parse_number(v) is None) > len(seen) * 0.7:
                return k
        return -1

    named = key_col                                    # followed by its id, called by its name
    if key_col and re.match(r"^(id|uid|uuid|key|clave)$", _fold(_squash(both(CB[key_col[1]])))):
        named = next((pair for pair in linked if re.match(r"^(name|nombre|title|titulo|label|etiqueta)$", _fold(_squash(both(CB[pair[1]]))))), key_col)
    name_a, name_b = named or (wordy(RA, len(CA)), wordy(RB, len(CB)))

    def row_name(r: Sequence[Any], k: int, n: int) -> dict[str, str]:
        v = at(r, k) if k >= 0 else None
        t = "" if v is None else _cut(_cell_text(v), 40)
        if t and not (key_col and re.match(r"^#?\d+$", t) and len(t) < 7):
            return _each(lambda l: _show_cell(v, l) if _number(_value(v)) else t)
        return _say(f"fila {n + 1}", f"row {n + 1}")

    def record(cols: Sequence[Any], r: Sequence[Any]) -> dict[str, Any]:
        return {both(c) or str(k + 1): _value(at(r, k)) for k, c in enumerate(cols)}

    used = {i for i in col_b if i >= 0}
    for i, c in enumerate(CA):
        if i not in used:
            changes.append({"op": "remove", "how": "column", "path": f"columns/{i + 1}", "label": col_name(c, i), "before": both(c) or str(i + 1), "after": None, "col": [i, -1]})
    for j, c in enumerate(CB):
        i = col_b[j]
        base = {"how": "column", "path": f"columns/{j + 1}", "label": col_name(c, j)}
        if i < 0:
            changes.append({"op": "add", **base, "before": None, "after": both(c) or str(j + 1), "col": [-1, j]})
        elif _squash(both(CA[i])) != _squash(both(c)):
            changes.append({"op": "change", **base, "before": both(CA[i]), "after": both(c), "col": [i, j]})
        if i >= 0 and j in plan["colsMoved"]:
            changes.append({"op": "move", **base, "before": i + 1, "after": j + 1, "col": [i, j]})
    sorted_by = None                                  # sorted again, rather than row by row
    if len(jumped) > max(2, len(RB) * 0.12):
        def rank(r: Sequence[Any], k: int) -> Any:
            n = parse_number(_value(at(r, k)))
            return n if n is not None else _fold(_cell_text(at(r, k)))

        def ok(rows: Sequence[Any], k: int, way: int) -> bool:
            bad, seen = 0, set()
            for r, s in zip(rows, rows[1:]):
                x, y = rank(r, k), rank(s, k)
                seen.add(x)
                bad += (((x > y) - (x < y)) * way > 0) if isinstance(x, str) == isinstance(y, str) else 1
            return len(seen) > 1 and bad <= len(rows) * 0.02
        sorted_by = next(((c, way) for c in linked for way in (1, -1) if ok(RB, c[1], way) and not ok(RA, c[0], way)), None)
    if sorted_by:
        c, way = CB[sorted_by[0][1]], sorted_by[1]
        changes.append({"op": "move", "how": "sorted", "path": "rows", "label": _say("Orden de las filas", "Row order"), "before": None,
                        "after": _say(f"por {both(c)}{', de mayor a menor' if way < 0 else ''}", f"by {both(c, 'en')}{', descending' if way < 0 else ''}"), "col": list(sorted_by[0]), "rows": len(jumped)})
    gone_at: dict[int, list[int]] = {}
    for i in range(len(RA)):
        if to_b[i] < 0:
            k = i - 1
            while k >= 0 and to_b[k] < 0:
                k -= 1
            gone_at.setdefault(-1 if k < 0 else to_b[k], []).append(i)

    def drop(j: int) -> None:
        for i in gone_at.get(j, ()):
            changes.append({"op": "remove", "how": "row", "path": f"rows/{i + 1}", "label": row_name(RA[i], name_a, i), "before": record(CA, RA[i]), "after": None, "row": [i, -1]})

    cells: list[dict[str, Any]] = []
    jumps = set() if sorted_by else set(jumped)
    drop(-1)
    for j, r in enumerate(RB):
        i, who = to_a[j], None
        if i < 0:
            changes.append({"op": "add", "how": "row", "path": f"rows/{j + 1}", "label": row_name(r, name_b, j), "before": None, "after": record(CB, r), "row": [-1, j]})
        else:
            if j in jumps:
                changes.append({"op": "move", "how": "row", "path": f"rows/{j + 1}", "label": row_name(r, name_b, j), "before": i + 1, "after": j + 1, "row": [i, j]})
            if plan["keysA"][i] == plan["keysB"][j]:
                drop(j)
                continue
            for n, (ci, cj) in enumerate(linked):
                if plan["keysA"][i][n] == plan["keysB"][j][n]:
                    continue
                x, y, who = at(RA[i], ci), at(r, cj), who or row_name(r, name_b, j)
                vx, vy, fx, fy = _value(x), _value(y), _formula(x), _formula(y)
                nx, ny = parse_number(vx), parse_number(vy)
                if not fx and not fy and _number(vx) != _number(vy) and nx is not None and nx == ny:
                    continue
                column = col_name(CB[cj], cj)
                c = {"op": "change", "how": "formula" if fx != fy else "recalculated" if fy else "cell", "path": f"rows/{j + 1}/{both(CB[cj]) or cj + 1}",
                     "label": _each(lambda l: f"{who[l]}, {column[l]}"), "before": vx, "after": vy, **({"formula": [fx, fy]} if fx or fy else {}), "row": [i, j], "col": [ci, cj]}
                if nx is not None and ny is not None:
                    c["delta"] = _exact(ny - nx)
                elif isinstance(vx, str) and isinstance(vy, str):
                    c["parts"] = words(vx, vy)
                changes.append(c)
                cells.append(c)
        drop(j)
    out = _Clauses()

    def of(op: str, how: str) -> list[dict[str, Any]]:
        return [c for c in changes if c["op"] == op and c["how"] == how]

    def quoted(c: dict[str, Any], l: str) -> str:
        return f"«{both(c['label'], l)}»" if l == "es" else f"“{both(c['label'], l)}”"

    if sorted_by:
        out.add(6.2, f"ordenada por {both(CB[sorted_by[0][1]])}", f"sorted by {both(CB[sorted_by[0][1]], 'en')}")
    typed = [c for c in cells if c["how"] != "recalculated"]
    redone = len(cells) - len(typed)
    if len(typed) == 1:
        c = typed[0]

        def line(l: str) -> str:
            sides = [_show_cell(c[k], l) or ("vacío" if l == "es" else "empty") for k in ("before", "after")]
            sides = [f or s for f, s in zip(c["formula"], sides)] if c["how"] == "formula" else [_cut(s, 30) for s in sides]
            return f"{both(c['label'], l)}: {' → '.join(sides)}"
        out.add(8, line("es"), line("en"))
    elif typed:
        cs, rs, f = {c["col"][1] for c in typed}, {c["row"][1] for c in typed}, sum(1 for c in typed if c["how"] == "formula")
        if len(cs) == 1:
            name = col_name(CB[typed[0]["col"][1]], typed[0]["col"][1])
            if f == len(typed):
                out.add(8, f"la fórmula de {name['es']} cambia en {f} filas", f"the formula of {name['en']} changes in {f} rows")
            else:
                out.add(8, f"{name['es']} cambia en {len(rs)} filas", f"{name['en']} changes in {len(rs)} rows")
        elif len(rs) == 1:
            who = row_name(RB[typed[0]["row"][1]], name_b, typed[0]["row"][1])
            out.add(8, f"{len(typed)} datos cambiados en {who['es']}", f"{len(typed)} values changed in {who['en']}")
        else:
            out.add(8, f"{num(len(typed), 'es')} celdas cambiadas" + (f", {'una' if f == 1 else f} con otra fórmula" if f else ""), f"{num(len(typed), 'en')} cells changed" + (f", {'one' if f == 1 else f} with another formula" if f else ""))
    if redone:
        out.add(3, "un resultado recalculado" if redone == 1 else f"{redone} resultados recalculados", "one result worked out again" if redone == 1 else f"{redone} results worked out again")
    new, gone, moved = of("add", "row"), of("remove", "row"), of("move", "row")
    if new:
        out.add(7, f"fila nueva, {quoted(new[0], 'es')}" if len(new) == 1 else f"{num(len(new), 'es')} filas nuevas", f"new row, {quoted(new[0], 'en')}" if len(new) == 1 else f"{num(len(new), 'en')} new rows")
    if gone:
        out.add(6.9, f"fuera {quoted(gone[0], 'es')}" if len(gone) == 1 else f"fuera {num(len(gone), 'es')} filas", f"{quoted(gone[0], 'en')} is out" if len(gone) == 1 else f"{num(len(gone), 'en')} rows are out")
    if moved:
        out.add(4, f"{quoted(moved[0], 'es')} cambia de sitio" if len(moved) == 1 else f"{len(moved)} filas cambian de sitio", f"{quoted(moved[0], 'en')} moves" if len(moved) == 1 else f"{len(moved)} rows move")
    c_new, c_gone, c_named, c_moved = of("add", "column"), of("remove", "column"), of("change", "column"), of("move", "column")

    def names(cs: list[dict[str, Any]], l: str) -> str:
        return _listed([both(c["label"], l) for c in cs], l)

    if c_new:
        s = "s" if len(c_new) > 1 else ""
        out.add(7.5, f"columna{s} nueva{s}: {names(c_new, 'es')}" if len(c_new) <= 3 else f"{len(c_new)} columnas nuevas", f"new column{s}: {names(c_new, 'en')}" if len(c_new) <= 3 else f"{len(c_new)} new columns")
    if c_gone:
        s = "s" if len(c_gone) > 1 else ""
        out.add(7.4, f"fuera la{s} columna{s} {names(c_gone, 'es')}" if len(c_gone) <= 3 else f"fuera {len(c_gone)} columnas", f"column{s} {names(c_gone, 'en')} out" if len(c_gone) <= 3 else f"{len(c_gone)} columns out")
    for c in c_named[:1]:
        out.add(5, f"«{c['before']}» se llama ahora «{c['after']}»", f"“{c['before']}” is now called “{c['after']}”")
    if c_moved:
        one = len(c_moved) == 1
        out.add(2, f"la columna {both(c_moved[0]['label'])} cambia de sitio" if one else f"{len(c_moved)} columnas cambian de sitio", f"the column {both(c_moved[0]['label'], 'en')} moves" if one else f"{len(c_moved)} columns move")
    top: Optional[tuple[float, float, dict[str, str]]] = None

    def total(rows: Sequence[Any], k: int) -> Optional[float]:
        s, n, filled = 0.0, 0, 0
        for r in rows:
            t = _cell_text(at(r, k))
            if not t:
                continue
            filled += 1
            if t.endswith("%"):
                return None
            v = parse_number(_value(at(r, k)))
            if v is not None:
                s, n = s + v, n + 1
        return s if filled > 1 and n >= filled * 0.9 else None

    through, touched = bool(new or gone), {c["col"][1] for c in cells}
    for i, j in linked:                               # what a column adds up to
        if (not through and j not in touched) or _NOT_SUMS.search(_fold(both(CB[j]))):
            continue
        x = total(RA, i)
        y = None if x is None else total(RB, j)
        if x is None or y is None:
            continue
        d = _exact(y - x)
        if d and len(changes) > 1 and (top is None or abs(d / (abs(x) + 1)) > abs(top[0] / (abs(top[1]) + 1))):
            top = (d, x, col_name(CB[j], j))
    if top and not cut_a and not cut_b:
        out.add(4.5, f"{top[2]['es']} suma {num(abs(top[0]), 'es')} {'más' if top[0] > 0 else 'menos'}", f"{top[2]['en']} adds up to {num(abs(top[0]), 'en')} {'more' if top[0] > 0 else 'less'}")
    total_a, total_b = (t.get("total") if t.get("total") is not None else len(t.get("rows") or []) for t in (a, b))
    return {"changes": changes, "clauses": out, "plan": plan, "partial": cut_a or cut_b, "measures": {"rows": [total_a, total_b], "columns": [len(CA), len(CB)]}}


def _merge_table(b: Mapping[str, Any], plan: dict[str, Any], changes: list[dict[str, Any]], keep: set[str]) -> dict[str, Any]:
    CA, CB, RA, RB, col_b, to_a, to_b, at = (plan[k] for k in ("CA", "CB", "RA", "RB", "colB", "toA", "toB", "at"))

    def yes(c: Optional[dict[str, Any]]) -> bool:
        return c is not None and c["id"] in keep

    def order(mine: list[int], theirs: list[int], moved: list[tuple[dict[str, Any], int]], lost: Callable[[int], Any], fresh: Callable[[int], Any]) -> list[list[int]]:
        """B's order (or A's, when what moved goes back), with the ones that stay from the other side behind their neighbour."""
        out: list[list[int]] = []

        def behind(side: int, before: int) -> int:
            for k in range(before - 1, -1, -1):
                n = next((n for n, e in enumerate(out) if e[side] == k), -1)
                if n >= 0:
                    return n + 1
            return 0

        if all(yes(c) for c, _ in moved):
            out += [[i, j] for j, i in enumerate(theirs) if i >= 0 or yes(fresh(j))]
            for i, j in enumerate(mine):
                if j < 0 and not yes(lost(i)):
                    out.insert(behind(0, i), [i, -1])
        else:
            out += [[i, j] for i, j in enumerate(mine) if j >= 0 or not yes(lost(i))]
            for j, i in enumerate(theirs):
                if i < 0 and yes(fresh(j)):
                    out.insert(behind(1, j), [-1, j])
            for c, pos in moved:
                n = next((n for n, e in enumerate(out) if e[1] == pos), -1)
                if yes(c) and n >= 0:
                    e = out.pop(n)
                    out.insert(behind(1, pos), e)
        return out

    col_a = [col_b.index(i) if i in col_b else -1 for i in range(len(CA))]
    by_col = {(c["op"], *c["col"]): c for c in changes if c["how"] == "column"}
    cols = order(col_a, col_b, [(c, c["col"][1]) for c in changes if c["op"] == "move" and c["how"] == "column"], lambda i: by_col.get(("remove", i, -1)), lambda j: by_col.get(("add", -1, j)))
    by_row = {(c["op"], *c["row"]): c for c in changes if c["how"] == "row"}
    by_cell = {(c["row"][1], c["col"][1]): c for c in changes if c["op"] == "change" and "row" in c}
    resort = [(c, -1) for c in changes if c["how"] == "sorted"]
    rows = order(to_b, to_a, resort or [(c, c["row"][1]) for c in changes if c["op"] == "move" and c["how"] == "row"], lambda i: by_row.get(("remove", i, -1)), lambda j: by_row.get(("add", -1, j)))

    def cell(i: int, j: int, ci: int, cj: int) -> Any:
        if i < 0:
            return at(RB[j], cj)
        if j < 0 or cj < 0:
            return at(RA[i], ci)
        c = by_cell.get((j, cj))
        return at(RA[i], ci) if ci >= 0 and c is not None and not yes(c) else at(RB[j], cj)

    def name(i: int, j: int) -> Any:
        c = by_col.get(("change", i, j))
        return CA[i] if j < 0 or (c is not None and not yes(c)) else CB[j]

    return {**b, "columns": [name(i, j) for i, j in cols], "rows": [[cell(i, j, ci, cj) for ci, cj in cols] for i, j in rows]}


# ---- fields: objects, facts, cards ----------------------------------------------------------------------------------------------
_MINOR = re.compile(r"^(updated|updated_at|modified|modified_at|updatedat|modifiedat|revision|rev|version|etag|seen|last_seen|hash|sha256|mtime|ts|timestamp|saved_at)$")
#: The names people give to the fields apps use most: key -> {es, en}.
FIELD_NAMES = {key: _say(es, en) for key, es, en in (row.split("|") for row in re.split(r"[;\n]", """name|Nombre|Name;nombre|Nombre|Name;title|Título|Title;titulo|Título|Title;summary|Resumen|Summary;resumen|Resumen|Summary;description|Descripción|Description;descripcion|Descripción|Description;notes|Notas|Notes;notas|Notas|Notes;text|Texto|Text;content|Contenido|Content
age|Edad|Age;edad|Edad|Age;role|Papel|Role;sex|Sexo|Sex;appearance|Aspecto|Appearance;look|Aspecto|Look;clothes|Ropa|Clothes;ropa|Ropa|Clothes;voice|Voz|Voice;personality|Carácter|Personality;temper|Carácter|Temper;speech|Forma de hablar|Speech;quotes|Frases|Quotes;eyes|Ojos|Eyes;hair|Pelo|Hair;scar|Cicatriz|Scar;portrait|Retrato|Portrait;traits|Rasgos|Traits;values|Valores|Values
address|Dirección|Address;direccion|Dirección|Address;city|Ciudad|City;ciudad|Ciudad|City;country|País|Country;pais|País|Country;phone|Teléfono|Phone;telefono|Teléfono|Phone;email|Correo|Email;correo|Correo|Email;company|Empresa|Company;url|Enlace|Link;website|Web|Website
date|Fecha|Date;fecha|Fecha|Date;due|Vence|Due;deadline|Plazo|Deadline;start|Empieza|Starts;end|Acaba|Ends;status|Estado|Status;state|Estado|State;estado|Estado|Status;priority|Prioridad|Priority;tags|Etiquetas|Tags;etiquetas|Etiquetas|Tags;category|Categoría|Category;categoria|Categoría|Category;type|Tipo|Type;kind|Clase|Kind
amount|Importe|Amount;importe|Importe|Amount;price|Precio|Price;precio|Precio|Price;total|Total|Total;quantity|Cantidad|Quantity;cantidad|Cantidad|Quantity;currency|Moneda|Currency;width|Ancho|Width;height|Alto|Height;depth|Fondo|Depth;size|Tamaño|Size;weight|Peso|Weight;peso|Peso|Weight;colour|Color|Colour;color|Color|Colour;material|Material|Material;language|Idioma|Language;author|Autor|Author
items|Elementos|Items;steps|Pasos|Steps;ingredients|Ingredientes|Ingredients;slides|Diapositivas|Slides;chapters|Capítulos|Chapters;rows|Filas|Rows;columns|Columnas|Columns;codigo|Código|Code;code|Código|Code;numero|Número|Number;number|Número|Number;pagina|Página|Page;updated_at|Modificado|Updated;updated|Modificado|Updated;created_at|Creado|Created;created|Creado|Created;revision|Revisión|Revision;version|Versión|Version"""))}


def _human(key: Any, names: Mapping[str, Any]) -> Any:
    own = names.get(str(key), FIELD_NAMES.get(str(key).lower()))
    if own is not None:
        return own if isinstance(own, str) else _say(own.get("es") or own.get("en") or "", own.get("en") or own.get("es") or "")
    s = re.sub(r"[_-]+", " ", re.sub(r"(?<=[^\W_])(?=[^\W\d_])", lambda m: " " if m.string[m.start()].isupper() and not m.string[m.start() - 1].isupper() else "", str(key))).strip()
    return s[:1].upper() + s[1:].lower()


_QUOTED = re.compile(r"^«.*»$", re.S)


def _placed(label: Sequence[Any]) -> dict[str, str]:
    """The name of a place in an object: «Edad», «Dirección (ciudad)», «Hugo (edad)»."""
    def one(l: str) -> str:
        names = [both(p, l) for p in label]
        k = len(names) - 1
        while k > 0 and not _QUOTED.match(names[k]):
            k -= 1
        item = bool(_QUOTED.match(names[k]))
        lead = names[k][1:-1] if item else names[0]
        rest = names[max(0, k - 1):k] if item and k == len(names) - 1 else names[k + 1:]
        rest = [n for n in rest if not re.match(r"^\d+$", n) or len(names) < 3]
        low = [n[0].lower() + n[1:] if len(n) > 1 and n[0].isupper() and n[1].islower() else n for n in rest]
        return _capital(lead + (f" ({', '.join(low)})" if low else ""))
    return _each(one)


_NAMING = ("name", "nombre", "title", "titulo", "título", "label", "id")


def _name_of(v: Any) -> str:
    return next((_cut(v[k], 40) for k in _NAMING if v.get(k) is not None and not isinstance(v[k], (Mapping, list, tuple))), "") if isinstance(v, Mapping) else ""


def _id_of(v: Any) -> Optional[str]:
    if isinstance(v, Mapping):
        for k in ("id", "uri", "key", "uuid", "name", "nombre", "title", "titulo"):
            if v.get(k) is not None and not isinstance(v[k], (Mapping, list, tuple)):
                return f"{k}:{_str(v[k])}"
    return None


def _stable(v: Any) -> str:
    if isinstance(v, (list, tuple)):
        return "[" + ",".join(map(_stable, v)) + "]"
    if isinstance(v, Mapping):
        return "{" + ",".join(f"{json.dumps(str(k))}:{_stable(v[k])}" for k in sorted(v, key=str)) + "}"
    return _str(v) if _number(v) else json.dumps(v, ensure_ascii=False, default=str)


def show_value(v: Any, lang: str = "es") -> str:
    es = lang == "es"
    if v is None or v == "":
        return "vacío" if es else "empty"
    if isinstance(v, bool):
        return ("sí" if es else "yes") if v else "no"
    if _number(v):
        return num(v, lang, 4)
    if isinstance(v, (list, tuple)):
        if not any(isinstance(x, (Mapping, list, tuple)) for x in v):
            return _cut(", ".join(show_value(x, lang) for x in v), 80)
        return f"{len(v)} elementos" if es else f"{len(v)} items"
    if isinstance(v, Mapping):
        return both(v, lang) if ("es" in v or "en" in v) and _said(v, lang) is not None and not isinstance(_said(v, lang), (Mapping, list, tuple)) else _name_of(v) or (f"{len(v)} campos" if es else f"{len(v)} fields")
    return str(v)


def _field_changes(a: Any, b: Any, path: list[Any], label: list[Any], out: list[dict[str, Any]], names: Mapping[str, Any]) -> list[dict[str, Any]]:
    if _stable(a) == _stable(b):
        return out

    def base(op: str, how: str, p: list[Any], l: list[Any], x: Any, y: Any) -> dict[str, Any]:
        c = {"op": op, "how": how, "path": "/".join(map(str, p)), "keys": p, "label": _placed(l) if l else _say("Contenido", "Content"), "before": x, "after": y}
        if p and _MINOR.match(str(p[-1]).lower()):
            c["minor"] = True
        return c

    def one(op: str, x: Any, y: Any, p: list[Any], l: list[Any], item: Optional[str] = None) -> None:
        out.append(base(op, "item" if item else "field", p, l, x, y))

    if isinstance(a, Mapping) and isinstance(b, Mapping):
        if all(k in ("es", "en") for k in [*a, *b]) and a and b:
            out.append({**base("change", "field", path, label, a, b), "parts": words(both(a), both(b))})
            return out
        for k in dict.fromkeys([*a, *b]):
            p, l = [*path, k], [*label, _human(k, names)]
            if k not in a:
                one("add", None, b[k], p, l)
            elif k not in b:
                one("remove", a[k], None, p, l)
            else:
                _field_changes(a[k], b[k], p, l, out, names)
        return out
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        def called(v: Any, i: int) -> str:
            return f"«{_name_of(v)}»" if _name_of(v) else str(i + 1) if isinstance(v, (Mapping, list, tuple)) or v is None or v == "" else f"«{_cut(v, 40)}»"
        ids = [[_id_of(v) for v in side] for side in (a, b)]
        if all(all(side) and len(set(side)) == len(side) for side in ids) and len(a) + len(b) > 0:
            where, order = {k: i for i, k in enumerate(ids[0])}, []
            for j, v in enumerate(b):
                i, p, l = where.get(ids[1][j]), [*path, j], [*label, called(v, j)]
                if i is None:
                    one("add", None, v, p, l, ids[1][j])
                else:
                    order.append((i, j))
                    _field_changes(a[i], v, p, l, out, names)
            for i, v in enumerate(a):
                if ids[0][i] not in ids[1]:
                    one("remove", v, None, [*path, i], [*label, called(v, i)], ids[0][i])
            still = set(_rising([o[0] for o in order]))
            for n, (i, j) in enumerate(order):
                if n not in still:
                    out.append({"op": "move", "how": "item", "path": "/".join(map(str, [*path, j])), "keys": [*path, j], "label": _placed([*label, called(b[j], j)]), "before": i + 1, "after": j + 1})
            return out
        i = j = 0
        for x, y in [*_common([_stable(v) for v in a], [_stable(v) for v in b]), (len(a), len(b))]:
            n = min(x - i, y - j)
            for k in range(n):
                _field_changes(a[i + k], b[j + k], [*path, j + k], [*label, called(b[j + k], j + k)], out, names)
            for k in range(i + n, x):
                one("remove", a[k], None, [*path, k], [*label, called(a[k], k)])
            for k in range(j + n, y):
                one("add", None, b[k], [*path, k], [*label, called(b[k], k)])
            i, j = x + 1, y + 1
        return out
    op = "add" if a is None or a == "" else "remove" if b is None or b == "" else "change"
    c = base(op, "field", path, label, a, b)
    if op != "change":
        c["kept"] = True
    else:
        nx, ny = parse_number(a), parse_number(b)
        if nx is not None and ny is not None:
            c["delta"] = _exact(ny - nx)
        elif isinstance(a, str) and isinstance(b, str):
            c["parts"] = words(a, b)
    out.append(c)
    return out


def _field_clauses(changes: list[dict[str, Any]], noun: Optional[tuple[str, str]] = None) -> _Clauses:
    out = _Clauses()
    use = [c for c in changes if not c.get("minor")] or changes
    edits, new, gone, moved = ([c for c in use if c["op"] == op] for op in ("change", "add", "remove", "move"))

    def names(cs: list[dict[str, Any]], l: str) -> str:
        said = [both(c["label"], l) for c in cs]
        return _listed(said, l) if len(said) <= 3 else f"{', '.join(said[:2])} {'y' if l == 'es' else 'and'} {len(said) - 2} {'más' if l == 'es' else 'more'}"

    if 0 < len(edits) <= 2:
        for k, c in enumerate(edits):
            long = (len(both(c["before"])) > 34 or len(both(c["after"])) > 34) and c.get("parts")

            def line(l: str) -> str:
                return f"{both(c['label'], l)} {'cambia' if l == 'es' else 'changes'}" if long else f"{both(c['label'], l)}: {_cut(show_value(c['before'], l), 34)} → {_cut(show_value(c['after'], l), 34)}"
            out.add(8 - k / 10, line("es"), line("en"))
    elif edits:
        out.add(8, f"{len(edits)} {noun[0] if noun else 'campos'} cambiados: {names(edits, 'es')}", f"{len(edits)} {noun[1] if noun else 'fields'} changed: {names(edits, 'en')}")
    if new:
        single = len(new) == 1 and not isinstance(new[0]["after"], (Mapping, list, tuple))

        def fresh(l: str) -> str:
            word = "nuevo" if l == "es" else "new"
            return f"{both(new[0]['label'], l)}: {_cut(show_value(new[0]['after'], l), 34)}, {word}" if single else f"{word}: {names(new, l)}"
        out.add(7, fresh("es"), fresh("en"))
    if gone:
        out.add(6, f"fuera {names(gone, 'es')}", f"{names(gone, 'en')} out")
    if moved:
        one = len(moved) == 1
        out.add(4, f"{both(moved[0]['label'])} cambia de sitio" if one else f"{len(moved)} cambian de sitio", f"{both(moved[0]['label'], 'en')} moves" if one else f"{len(moved)} change places")
    return out


def _merge_fields(b: Any, changes: list[dict[str, Any]], keep: set[str]) -> Any:
    undo = {(c["op"], c["path"]): c for c in changes if c["id"] not in keep}
    lists: dict[str, list[dict[str, Any]]] = {}
    for c in undo.values():
        if c["op"] in ("remove", "move") and c["keys"]:
            lists.setdefault("/".join(map(str, c["keys"][:-1])), []).append(c)

    def walk(y: Any, path: list[Any]) -> Any:
        here = "/".join(map(str, path))
        if ("change", here) in undo:
            return undo["change", here]["before"]
        for op in ("add", "remove"):
            if undo.get((op, here), {}).get("kept"):
                return undo[op, here]["before"]

        def added(k: Any) -> bool:
            c = undo.get(("add", "/".join(map(str, [*path, k]))))
            return c is not None and not c.get("kept")

        if isinstance(y, (list, tuple)):
            out = [walk(v, [*path, j]) for j, v in enumerate(y) if not added(j)]
            for m in lists.get(here, ()):
                if m["op"] == "move":
                    want = _stable(walk(y[m["after"] - 1], [*path, m["after"] - 1]))
                    n = next((n for n, v in enumerate(out) if _stable(v) == want), -1)
                    if n >= 0:
                        out.insert(min(m["before"] - 1, len(out) - 1), out.pop(n))
            for r in lists.get(here, ()):
                if r["op"] == "remove" and not r.get("kept"):
                    out.insert(min(int(r["keys"][-1]), len(out)), r["before"])
            return out
        if isinstance(y, Mapping):
            made = {k: walk(v, [*path, k]) for k, v in y.items() if not added(k)}
            made.update({r["keys"][-1]: r["before"] for r in lists.get(here, ()) if r["op"] == "remove" and not r.get("kept")})
            return made
        return y

    return walk(b, [])


# ---- pictures -------------------------------------------------------------------------------------------------------------------
_WHERE = {"es": (("arriba a la izquierda", "arriba", "arriba a la derecha"), ("a la izquierda", "en el centro", "a la derecha"), ("abajo a la izquierda", "abajo", "abajo a la derecha")),
          "en": (("top left", "at the top", "top right"), ("on the left", "in the centre", "on the right"), ("bottom left", "at the bottom", "bottom right"))}


def _picture(block: Mapping[str, Any]) -> Any:
    """A Pillow image from ``image`` (one already open), ``bytes`` or the path in ``path`` / ``src``; None when it cannot be read."""
    try:
        import io

        from PIL import Image, ImageOps
        source = block.get("image") if hasattr(block.get("image"), "convert") else None
        if source is None:
            raw = block.get("bytes")
            source = Image.open(io.BytesIO(raw) if raw else (block.get("path") or block["src"]))
        return ImageOps.exif_transpose(source).convert("RGBA")
    except Exception:  # noqa: BLE001 - no Pillow, an address or a broken file: the two are shown and nothing is claimed
        return None


def compare_pixels(a: Any, b: Any, side: int = 512) -> dict[str, Any]:
    """Two Pillow images: how much changes, where, and how strongly each point does (``map``). The grain of a photo, what
    saving again does to it and a point of drift are not changes. The same steps as ``comparePixels`` of ``compare.js``."""
    import numpy as np
    from PIL import Image

    shape = abs((a.width / a.height) / (b.width / b.height) - 1) > 0.012
    k = min(1, side / max(*a.size, *b.size))
    width, height = (max(8, round((max(x, y) if shape else y) * k)) for x, y in zip(a.size, b.size))

    def fit(p: Any) -> tuple[Any, Any]:
        size = (max(1, min(width, round(p.width * k))), max(1, min(height, round(p.height * k)))) if shape else (width, height)
        v = np.asarray(p.resize(size, Image.Resampling.BOX) if p.size != size else p, dtype=np.float32)
        alpha = v[..., 3:] / 255
        rgb = v[..., :3] * alpha + 128 * (1 - alpha)
        light = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
        out, mask = np.zeros((height, width, 3), np.float32), np.zeros((height, width), bool)
        out[:size[1], :size[0]] = np.stack([light, (rgb[..., 2] - light) * 0.56, (rgb[..., 0] - light) * 0.71], -1)
        mask[:size[1], :size[0]] = True
        return out, mask

    (va, ma), (vb, mb) = fit(a), fit(b)
    shared = ma & mb
    base = [float(np.floor(np.median(vb[..., c][shared] - va[..., c][shared]) + 0.5)) for c in range(3)] if shared.any() else [0.0, 0.0, 0.0]
    tone = any(abs(v) >= 4 for v in base)
    target = vb - np.array(base if tone else [0, 0, 0], np.float32)
    raw = np.full((height, width), np.inf, np.float32)
    pad, ok = np.pad(va, ((1, 1), (1, 1), (0, 0))), np.pad(ma, 1)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            d = target - pad[1 + dy:1 + dy + height, 1 + dx:1 + dx + width]
            far = np.sqrt(d[..., 0] ** 2 + 1.4 * d[..., 1] ** 2 + 1.4 * d[..., 2] ** 2) + (1.5 if dx or dy else 0)
            raw = np.where(ok[1 + dy:1 + dy + height, 1 + dx:1 + dx + width], np.minimum(raw, far), raw)
    raw = np.where(shared, raw, np.where(ma | mb, 255, 0)).astype(np.float32)
    near, ones = np.pad(raw, 1), np.pad(np.ones_like(raw), 1)
    window = [(slice(1 + dy, 1 + dy + height), slice(1 + dx, 1 + dx + width)) for dy in (-1, 0, 1) for dx in (-1, 0, 1)]
    soft = sum(near[w] for w in window) / sum(ones[w] for w in window)
    grain = float(np.sort(soft, axis=None)[soft.size // 2])
    limit = max(9.0, min(26.0, grain * 3 + 4))
    over = soft > limit
    strength = np.where(over, np.minimum(255, np.floor(40 + (soft - limit) * 2.4 + 0.5)), 0).astype(np.uint8)
    cell = max(4, round(max(width, height) / 64))
    cw, ch = math.ceil(width / cell), math.ceil(height / cell)
    full = np.zeros((ch * cell, cw * cell))
    full[:height, :width] = over
    heat = full.reshape(ch, cell, cw, cell).sum((1, 3))
    on, seen, regions = heat >= max(2, cell * cell * 0.12), set(), []
    for start in zip(*np.nonzero(on)):
        if start in seen:
            continue
        stack, spots = [start], []
        seen.add(start)
        while stack:
            y, x = stack.pop()
            spots.append((int(y), int(x)))
            for v in range(max(0, y - 2), min(ch, y + 3)):
                for u in range(max(0, x - 2), min(cw, x + 3)):
                    if on[v, u] and (v, u) not in seen:
                        seen.add((v, u))
                        stack.append((v, u))
        ys, xs = [s[0] for s in spots], [s[1] for s in spots]
        regions.append({"box": [min(xs) * cell / width, min(ys) * cell / height, min(1, (max(xs) + 1) * cell / width), min(1, (max(ys) + 1) * cell / height)],
                        "share": sum(float(heat[s]) for s in spots) / (width * height)})
    regions.sort(key=lambda r: -r["share"])
    return {"size": [width, height], "map": strength, "share": float(over.mean()), "regions": [r for r in regions if r["share"] > 0.0004][:40],
            "tone": {"light": base[0], "blue": base[1], "red": base[2]} if tone else None, "grain": grain, "sizes": [list(a.size), list(b.size)], "shape": shape}


def _third(v: float) -> int:
    return 0 if v < 0.36 else 2 if v > 0.64 else 1


def _compare_image(x: Mapping[str, Any], y: Mapping[str, Any]) -> dict[str, Any]:
    pa, pb = _picture(x), _picture(y)
    sizes = [list(p.size) if p else [b["width"], b["height"]] if b.get("width") and b.get("height") else None for p, b in ((pa, x), (pb, y))]
    changes: list[dict[str, Any]] = []
    out = _Clauses()
    if all(sizes) and sizes[0] != sizes[1]:
        before, after = (f"{s[0]} × {s[1]}" for s in sizes)
        changes.append({"op": "change", "how": "size", "path": "size", "label": _say("Tamaño", "Size"), "before": before, "after": after})
        out.add(5, f"de {before} a {after}", f"from {before} to {after}")
    try:
        got = compare_pixels(pa, pb) if pa and pb and not (x.get("lost") or y.get("lost")) else None
    except ImportError:
        got = None
    if got is None:
        return {"changes": changes, "clauses": out, "plan": {}, "measures": {}, "unknown": not changes and bool(x.get("src") != y.get("src") or x.get("lost") or y.get("lost"))}
    if tone := got["tone"]:
        es, en, warm = [], [], tone["red"] - tone["blue"]
        if abs(tone["light"]) >= 4:
            es.append("más clara" if tone["light"] > 0 else "más oscura")
            en.append("lighter" if tone["light"] > 0 else "darker")
        if abs(warm) >= 5:
            es.append("más cálida" if warm > 0 else "más fría")
            en.append("warmer" if warm > 0 else "cooler")
        es, en = es or ["con otro color"], en or ["in another colour"]
        changes.append({"op": "change", "how": "tone", "path": "tone", "label": _say("Luz y color", "Light and colour"), "before": None, "after": _say(_listed(es, "es"), _listed(en, "en")), "amount": tone})
        out.append({"weight": 7, "es": _listed(es, "es"), "en": _listed(en, "en"), "lone": ("imagen ", "picture ")})

    def place(box: Sequence[float], l: str) -> str:
        x0, y0, x1, y1 = box
        if x1 - x0 > 0.7 and y1 - y0 > 0.7:
            return "casi toda la imagen" if l == "es" else "nearly the whole picture"
        return _WHERE[l][_third((y0 + y1) / 2)][_third((x0 + x1) / 2)]

    spots = got["regions"]
    for r in spots:
        changes.append({"op": "change", "how": "region", "path": f"region/{len(changes) + 1}", "label": _each(lambda l: _capital(place(r["box"], l))), "before": None, "after": None,
                        "box": [round(v, 4) for v in r["box"]], "share": round(r["share"], 4)})
    if spots:
        pct, top = got["share"] * 100, spots[0]
        if "toda" in place(top["box"], "es"):
            out.add(8, "cambia casi toda la imagen", "nearly the whole picture changes")
        else:
            main = len(spots) == 1 or top["share"] > got["share"] * 0.6
            es = place(top["box"], "es") if len(spots) == 1 else f"sobre todo {place(top['box'], 'es')}" if main else f"en {len(spots)} sitios"
            en = place(top["box"], "en") if len(spots) == 1 else f"mostly {place(top['box'], 'en')}" if main else f"in {len(spots)} places"
            out.add(8, f"cambia {'menos de un 1 %' if pct < 1 else f'un {num(pct, chr(101) + chr(115), 0)} %'} de la imagen, {es}", f"{'less than 1%' if pct < 1 else num(pct, 'en', 0) + '%'} of the picture changes, {en}")
    return {"changes": changes, "clauses": out, "plan": {"pixels": got}, "measures": {"share": got["share"], "size": sizes}}


# ---- solids ---------------------------------------------------------------------------------------------------------------------
_AXES = (("width", "Ancho", "Width", ("más ancha", "más estrecha"), ("wider", "narrower")), ("depth", "Fondo", "Depth", ("más de fondo", "menos de fondo"), ("deeper", "shallower")),
         ("height", "Alto", "Height", ("más alta", "más baja"), ("taller", "shorter")))


def triangles_of(data: bytes) -> Any:
    """The corners of an STL, OBJ or GLB as an ``(n, 3, 3)`` array, z up; None when it is something else. Needs numpy."""
    import numpy as np

    if data[:4] == b"glTF":
        found = _glb_triangles(data)
        return None if found is None else np.stack([found[..., 0], -found[..., 2], found[..., 1]], -1)
    count = int.from_bytes(data[80:84], "little") if len(data) >= 84 else 0
    if count and 84 + count * 50 <= len(data) + 2:
        rows = np.frombuffer(data, dtype=np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), count=count, offset=84)
        return rows["v"].astype(np.float64)
    head = data[:4000]
    if head.lstrip().startswith(b"solid") and b"facet" in head:
        found = np.array([w.split() for w in re.findall(rb"vertex\s+(\S+\s+\S+\s+\S+)", data)], dtype=np.float64)
        return found[:len(found) - len(found) % 3].reshape(-1, 3, 3)
    if re.search(rb"(?m)^v\s", data[:20000]):
        points, faces = [], []
        for line in data.splitlines():
            w = line.split()
            if w[:1] == [b"v"]:
                points.append([float(v) for v in w[1:4]])
            elif w[:1] == [b"f"]:
                f = [int(v.split(b"/")[0]) for v in w[1:]]
                f = [i - 1 if i > 0 else len(points) + i for i in f]
                faces += [(f[0], f[k - 1], f[k]) for k in range(2, len(f))]
        return np.array(points)[np.array(faces)] if faces else None
    return None


def _glb_triangles(data: bytes) -> Any:
    import numpy as np

    at, doc, blob = 12, None, b""
    while at + 8 <= len(data):
        size, kind = int.from_bytes(data[at:at + 4], "little"), data[at + 4:at + 8]
        if kind == b"JSON":
            doc = json.loads(data[at + 8:at + 8 + size])
        elif kind == b"BIN\0":
            blob = data[at + 8:at + 8 + size]
        at += 8 + size
    if not doc or not blob or doc.get("extensionsRequired"):
        return None
    types = {5120: "i1", 5121: "u1", 5122: "<i2", 5123: "<u2", 5125: "<u4", 5126: "<f4"}

    def read(index: int) -> Any:
        a = doc["accessors"][index]
        view, kind, width = doc["bufferViews"][a["bufferView"]], np.dtype(types[a["componentType"]]), {"SCALAR": 1, "VEC3": 3}[a["type"]]
        start, step = view.get("byteOffset", 0) + a.get("byteOffset", 0), view.get("byteStride") or kind.itemsize * width
        raw = np.lib.stride_tricks.as_strided(np.frombuffer(blob, "u1")[start:], (a["count"], kind.itemsize * width), (step, 1))
        return np.ascontiguousarray(raw).view(kind).reshape(a["count"], width)

    def local(node: dict[str, Any]) -> Any:
        if node.get("matrix"):
            return np.array(node["matrix"], float).reshape(4, 4).T
        x, y, z, w = node.get("rotation") or (0, 0, 0, 1)
        turn = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)], [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)], [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
        out = np.eye(4)
        out[:3, :3], out[:3, 3] = turn * np.array(node.get("scale") or (1, 1, 1)), node.get("translation") or (0, 0, 0)
        return out

    found: list[Any] = []

    def walk(index: int, matrix: Any) -> None:
        node = doc["nodes"][index]
        m = matrix @ local(node)
        for prim in doc["meshes"][node["mesh"]]["primitives"] if "mesh" in node else ():
            if prim.get("mode", 4) != 4 or "POSITION" not in prim["attributes"]:
                continue
            p = read(prim["attributes"]["POSITION"]).astype(float) @ m[:3, :3].T + m[:3, 3]
            found.append(p[read(prim["indices"]).ravel().astype(int)].reshape(-1, 3, 3) if "indices" in prim else p[:len(p) - len(p) % 3].reshape(-1, 3, 3))
        for child in node.get("children") or ():
            walk(child, m)

    scene = (doc.get("scenes") or [{}])[doc.get("scene", 0)]
    for index in scene.get("nodes") or range(len(doc.get("nodes") or ())):
        walk(index, np.eye(4))
    return np.concatenate(found) if found else None


def measure_mesh(triangles: Any) -> dict[str, Any]:
    """Size, area, volume and whether it is closed, of an ``(n, 3, 3)`` array in millimetres."""
    import numpy as np

    low, high = triangles.min((0, 1)), triangles.max((0, 1))
    p = triangles - triangles[0, 0]
    normal = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
    area = float(np.linalg.norm(normal, axis=1).sum() / 2)
    volume = float(np.einsum("ij,ij->i", p[:, 0], np.cross(p[:, 1], p[:, 2])).sum() / 6)
    return {"triangles": len(p), "min": low.tolist(), "max": high.tolist(), "size": (high - low).tolist(), "area": area, "volume": abs(volume),
            "closed": bool(np.linalg.norm(normal.sum(0)) / 2 < area * 1e-3 and abs(volume) > 0)}


def _measured(block: Mapping[str, Any]) -> Optional[dict[str, Any]]:
    try:
        data = block.get("bytes")
        if data is None:
            with open(block.get("path") or block["src"], "rb") as fh:
                data = fh.read()
        found = triangles_of(data)
        if found is None or not len(found):
            return None
        if block.get("size_mm") and data[:4] == b"glTF":                    # a GLB may be in any unit; its block says the millimetres
            found = found * (max(block["size_mm"]) / float((found.max((0, 1)) - found.min((0, 1))).max()))
        return measure_mesh(found)
    except (ImportError, OSError, KeyError, ValueError, IndexError, TypeError):
        return None


def _compare_mesh(x: Mapping[str, Any], y: Mapping[str, Any]) -> dict[str, Any]:
    """Two solids by their measures. Where they differ point by point is worked out in the page (``compare-mesh.js``)."""
    ma, mb = _measured(x), _measured(y)
    both_, changes, out = ma is not None and mb is not None, [], _Clauses()
    sa, sb = (ma["size"], mb["size"]) if both_ else (x.get("size_mm"), y.get("size_mm"))
    if not sa or not sb:
        return {"changes": changes, "clauses": out, "plan": {}, "measures": {}, "unknown": x.get("src") != y.get("src")}

    def mm(v: float, l: str) -> str:
        return f"{num(v, l, 2 if abs(v) < 1 else 1 if abs(v) < 100 else 0)} mm"

    least = max(0.05, max(*sa, *sb) * 4e-4)
    deltas, ratios = [b - a for a, b in zip(sa, sb)], [b / (a or 1) for a, b in zip(sa, sb)]
    scaled = all(abs(d) > least for d in deltas) and max(ratios) - min(ratios) < 0.004
    for k, (how, es, en, words_es, words_en) in enumerate(_AXES):
        if abs(deltas[k]) <= least:
            continue
        changes.append({"op": "change", "how": how, "path": f"size/{'xyz'[k]}", "label": _say(es, en), "before": round(sa[k], 2), "after": round(sb[k], 2), "delta": round(deltas[k], 2), "axis": k})
        if not scaled:
            side = 0 if deltas[k] > 0 else 1
            out.add(8 - k * 0.1, f"{mm(abs(deltas[k]), 'es')} {words_es[side]}", f"{mm(abs(deltas[k]), 'en')} {words_en[side]}")
    if scaled:
        pct = (ratios[0] - 1) * 100
        out.add(8.2, f"un {num(abs(pct), 'es', 1)} % más {'grande' if pct > 0 else 'pequeña'}", f"{num(abs(pct), 'en', 1)}% {'bigger' if pct > 0 else 'smaller'}")
    grams = [b.get("grams") for b in (x, y)]
    if all(_number(g) for g in grams) and abs(grams[1] - grams[0]) >= 0.1:
        d = grams[1] - grams[0]
        changes.append({"op": "change", "how": "weight", "path": "weight", "label": _say("Peso", "Weight"), "before": grams[0], "after": grams[1], "delta": round(d, 1)})
        digits = 1 if abs(d) < 10 else 0
        out.add(7.4, f"{num(abs(d), 'es', digits)} g {'más' if d > 0 else 'menos'}", f"{num(abs(d), 'en', digits)} g {'more' if d > 0 else 'less'}")
    if both_:
        va, vb = ma["volume"] / 1000, mb["volume"] / 1000
        dv = vb - va
        if ma["closed"] and mb["closed"] and abs(dv) > max(0.005, va * 0.002):
            changes.append({"op": "change", "how": "volume", "path": "volume", "label": _say("Volumen", "Volume"), "before": round(va, 2), "after": round(vb, 2), "delta": round(dv, 2)})
            if not any(c["how"] == "weight" for c in changes):
                digits = 2 if abs(dv) < 1 else 1
                out.add(6, f"{num(abs(dv), 'es', digits)} cm³ {'más' if dv > 0 else 'menos'}", f"{num(abs(dv), 'en', digits)} cm³ {'more' if dv > 0 else 'less'}")
        if ma["closed"] != mb["closed"]:
            state = [_say("cerrada", "closed") if m["closed"] else _say("abierta", "open") for m in (ma, mb)]
            changes.append({"op": "change", "how": "closed", "path": "closed", "label": _say("Malla", "Mesh"), "before": state[0], "after": state[1]})
            out.add(7.8, "ya está cerrada" if mb["closed"] else "ya no está cerrada", "closed now" if mb["closed"] else "no longer closed")
        if not changes and abs(mb["area"] - ma["area"]) > ma["area"] * 1e-3:
            changes.append({"op": "change", "how": "surface", "path": "surface", "label": _say("Superficie", "Surface"), "before": round(ma["area"] / 100, 1), "after": round(mb["area"] / 100, 1), "delta": round((mb["area"] - ma["area"]) / 100, 1)})
            out.add(5, "cambia la superficie, no el tamaño", "the surface changes, not the size")
    measures = {"size": [list(sa), list(sb)]}
    if both_:
        measures.update(volume=[ma["volume"] / 1000, mb["volume"] / 1000], area=[ma["area"] / 100, mb["area"] / 100], triangles=[ma["triangles"], mb["triangles"]], closed=[ma["closed"], mb["closed"]])
    return {"changes": changes, "clauses": out, "plan": {}, "measures": measures, "unknown": not both_ and not changes and x.get("src") != y.get("src")}


# ---- whole things ---------------------------------------------------------------------------------------------------------------
def _flat_rows(v: Any) -> bool:
    return isinstance(v, (list, tuple)) and len(v) > 0 and all(isinstance(r, Mapping) and not any(isinstance(x, (Mapping, list, tuple)) for x in r.values()) for r in v)


def as_view(x: Any, other: Any = None) -> dict[str, Any]:
    """Anything a caller has in hand as ``{type, title, blocks}``."""
    if x is None:
        return {"type": "", "blocks": [], "none": True}
    if isinstance(x, str):
        return {"type": "text", "blocks": [{"as": "text", "text": x, "format": "plain"}], "bare": "text"}
    if isinstance(x, Mapping):
        if isinstance(x.get("blocks"), (list, tuple)):
            return dict(x)
        if isinstance(x.get("as"), str):
            return {"type": x.get("type") or x["as"], "blocks": [x], "bare": "block"}
        if isinstance(x.get("rows"), (list, tuple)):
            return {"type": "table", "blocks": [{"as": "table", **x}], "bare": "table"}
    if _flat_rows(x) and (other is None or _flat_rows(other) or (isinstance(other, (list, tuple)) and not other)):
        columns = list(dict.fromkeys(k for r in x for k in r))
        return {"type": "table", "blocks": [{"as": "table", "columns": columns, "rows": [[r.get(k) for k in columns] for r in x], "records": True}], "bare": "records"}
    return {"type": "data", "blocks": [{"as": "json", "value": x}], "bare": "value"}

_LOOK = (32, 24)


def _look(p: Any) -> Any:
    """What a picture looks like from afar: 32 × 24 points of light and colour."""
    import numpy as np
    from PIL import Image

    v = np.asarray(p.resize(_LOOK, Image.Resampling.BOX), dtype=np.float32)
    alpha = v[..., 3:] / 255
    return (v[..., :3] * alpha + 128 * (1 - alpha)).reshape(-1)


def _compare_gallery(x: Mapping[str, Any], y: Mapping[str, Any], deck: bool) -> dict[str, Any]:
    """A list of pictures against another: which is which, what is new, what is out, what moved, and what changes inside each pair."""
    A, B = list(x.get("images") or []), list(y.get("images") or [])
    word, plural = (("diapositiva", "slide"), ("diapositivas", "slides")) if deck else (("imagen", "picture"), ("imágenes", "pictures"))
    n, m = len(A), len(B)
    if any(p.get("lost") for p in [*A, *B]):
        return {"changes": [], "clauses": _Clauses(), "plan": {}, "measures": {}, "unknown": True}
    same_files = [p.get("src") for p in A] == [p.get("src") for p in B]
    pics = [[None if same_files and not (p.get("bytes") or p.get("path") or p.get("image")) else _picture(p) for p in side] for side in (A, B)]
    try:
        import numpy as np
        looks = [[_look(p) if p else None for p in side] for side in pics]
    except ImportError:
        looks = [[None] * n, [None] * m]
    every = [v for side in looks for v in side if v is not None]
    if len(every) < n + m and not same_files:
        return {"changes": [], "clauses": _Clauses(), "plan": {}, "measures": {}, "unknown": True}
    rest = np.sort(np.stack(every), 0)[len(every) // 2] if len(every) > 3 else 0        # what every slide shares, the template

    def alike(i: int, j: int) -> float:
        a, b = looks[0][i], looks[1][j]
        if a is None or b is None:
            return 1.0 if A[i].get("src") == B[j].get("src") else 0.0
        if float(np.abs(a - b).sum()) < a.size * 0.6:
            s = 1.0
        else:
            p, q = a - rest, b - rest
            p, q = p - p.mean(), q - q.mean()
            s = max(0.0, float((p * q).sum() / (math.sqrt(float((p * p).sum()) * float((q * q).sum())) or 1)))
        named = both(A[i].get("alt"))
        return min(1.0, s + 0.25) if named and named == both(B[j].get("alt")) and not re.match(r"^\D*\d*$", named) else s

    score = [[alike(i, j) for j in range(m)] for i in range(n)]
    to_b, to_a = [-1] * n, [-1] * m
    table = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s, skip = score[i][j], max(table[i + 1][j], table[i][j + 1])
            table[i][j] = max(skip, table[i + 1][j + 1] + s * s) if s >= 0.5 else skip
    i = j = 0
    while i < n and j < m:
        s = score[i][j]
        if s >= 0.5 and abs(table[i][j] - (table[i + 1][j + 1] + s * s)) < 1e-9:
            to_b[i], to_a[j] = j, i
            i, j = i + 1, j + 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1
    moved: set[int] = set()
    jumps = [(-score[i][j], i, j) for i in range(n) if to_b[i] < 0 for j in range(m) if to_a[j] < 0 and score[i][j] >= 0.8]
    for _s, i, j in sorted(jumps):
        if to_b[i] < 0 and to_a[j] < 0:
            to_b[i], to_a[j] = j, i
            moved.add(j)
    i = j = 0
    while i <= n and j <= m:                          # one out and one in at the same place: it was made again
        u, v = i, j
        while u < n and (to_b[u] < 0 or to_b[u] in moved):
            u += 1
        while v < m and (to_a[v] < 0 or v in moved):
            v += 1
        gone, come = [k for k in range(i, u) if to_b[k] < 0], [k for k in range(j, v) if to_a[k] < 0]
        if len(gone) == len(come):
            for g, c in zip(gone, come):
                to_b[g], to_a[c] = c, g
        i, j = u + 1, v + 1

    def label(k: int, side: Sequence[Mapping[str, Any]]) -> dict[str, str]:
        said = both(side[k].get("alt"))
        name = f", {_cut(said, 40)}" if said and not re.match(rf"(?i)^({word[0]}|{word[1]}|p[áa]gina|page)?\s*\d*$", said) else ""
        return _say(f"{_capital(word[0])} {k + 1}{name}", f"{_capital(word[1])} {k + 1}{name}")

    changes: list[dict[str, Any]] = []
    pairs: list[dict[str, Any]] = []
    after, seat = [], -1
    for i in range(n):
        seat = to_b[i] if to_b[i] >= 0 and to_b[i] not in moved else seat
        after.append(seat)

    def drop(at: int) -> None:
        for i in range(n):
            if to_b[i] < 0 and after[i] == at:
                c = {"op": "remove", "how": "picture", "path": f"images/{i + 1}", "label": label(i, A), "before": both(A[i].get("alt")) or str(i + 1), "after": None, "pair": [i, -1]}
                changes.append(c)
                pairs.append({"i": i, "j": -1, "c": c})

    drop(-1)
    for j in range(m):
        i, c, got = to_a[j], None, None
        if i < 0:
            c = {"op": "add", "how": "picture", "path": f"images/{j + 1}", "label": label(j, B), "before": None, "after": both(B[j].get("alt")) or str(j + 1), "pair": [-1, j]}
        else:
            if pics[0][i] and pics[1][j]:
                got = compare_pixels(pics[0][i], pics[1][j])
                got = got if got["regions"] or got["tone"] or got["shape"] else None
            inside = {"share": round(got["share"], 4), **({"box": [round(v, 4) for v in got["regions"][0]["box"]]} if got["regions"] else {})} if got else {}
            if j in moved:
                c = {"op": "move", "how": "picture", "path": f"images/{j + 1}", "label": label(j, B), "before": i + 1, "after": j + 1, "pair": [i, j], **inside}
            elif got:
                c = {"op": "change", "how": "picture", "path": f"images/{j + 1}", "label": label(j, B), "before": both(A[i].get("alt")) or str(i + 1), "after": both(B[j].get("alt")) or str(j + 1), "pair": [i, j], **inside}
        if c:
            changes.append(c)
        pairs.append({"i": i, "j": j, "c": c})
        drop(j)

    out = _Clauses()

    def tell(weight: float, op: str, es: Sequence[str], en: Sequence[str]) -> None:
        found = [c for c in changes if c["op"] == op]
        if found:
            c = found[0]
            at = {"n": (c["pair"][1] if c["pair"][1] >= 0 else c["pair"][0]) + 1, "k": len(found), "before": c["before"], "after": c["after"]}
            out.add(weight, es[len(found) > 1].format(**at), en[len(found) > 1].format(**at))

    first = not any(c["op"] == "change" for c in changes)          # the first clause says what they are; the rest only count
    tell(8, "change", (f"cambia la {word[0]} {{n}}", f"{{k}} {plural[0]} cambiadas"), (f"{word[1]} {{n}} changes", f"{{k}} {plural[1]} changed"))
    for weight, op, es, en in ((7, "add", ("nueva la {w}{n}", "{k} {p}nuevas"), ("{w}{n} is new", "{k} {p}new")), (6, "remove", ("fuera la {w}{n}", "{k} {p}fuera"), ("{w}{n} is out", "{k} {p}out")),
                               (5, "move", ("la {w}{before} pasa a la {after}", "{k} {p}cambian de sitio"), ("{w}{before} moves to {after}", "{k} {p}move"))):
        if any(c["op"] == op for c in changes):
            tell(weight, op, *([t.replace("{w}", f"{word[l]} " if first else "").replace("{p}", f"{plural[l]} " if first else "") for t in ts] for l, ts in ((0, es), (1, en))))
            first = False
    totals = [x.get("total") or n, y.get("total") or m]
    return {"changes": changes, "clauses": out, "plan": {"pairs": pairs}, "partial": totals[0] > n or totals[1] > m, "measures": {"pictures": totals}}


def _merge_gallery(x: Mapping[str, Any], y: Mapping[str, Any], plan: Mapping[str, Any], ids: set[str]) -> dict[str, Any]:
    A, B = x.get("images") or [], y.get("images") or []

    def on(p: Mapping[str, Any]) -> bool:
        return not p["c"] or p["c"]["id"] in ids

    out = [(p["i"], A[p["i"]] if p["i"] >= 0 and not on(p) else B[p["j"]]) for p in plan["pairs"] if p["j"] >= 0 and not (p["c"] and p["c"]["op"] == "move" and not on(p)) and not (p["i"] < 0 and not on(p))]
    for p in sorted((p for p in plan["pairs"] if p["i"] >= 0 and not on(p) and (p["j"] < 0 or p["c"]["op"] == "move")), key=lambda p: p["i"]):
        near = max(((i, k) for k, (i, _v) in enumerate(out) if 0 <= i < p["i"]), default=(-1, -1))
        out.insert(near[1] + 1, (p["i"], A[p["i"]]))
    return {**y, "images": [v for _i, v in out], "total": len(out)}

# ------------------------------------------------------------------ sounds (compare-sound.js is the twin)

_RATE, _BANDS, _FRAME, _QUIETEST, _GAP = 8000, 12, 512, -70.0, 0.34


def _samples(block: Mapping[str, Any]) -> Any:
    """One channel at 8 kHz from ``samples``, ``bytes`` or the path in ``path``: WAV by itself, the rest through ffmpeg when it is installed. None when it cannot be read."""
    import io
    import shutil
    import subprocess
    import wave

    import numpy as np

    from ._process import run_hidden
    if block.get("samples") is not None:
        return np.asarray(block["samples"], np.float32)
    raw, path = block.get("bytes"), block.get("path")
    if not raw and not path:
        return None
    try:
        with wave.open(io.BytesIO(raw) if raw else str(path)) as fh:
            rate, wide, channels = fh.getframerate(), fh.getsampwidth(), fh.getnchannels()
            data = fh.readframes(fh.getnframes())
        if wide not in (1, 2, 4):
            raise wave.Error("width")
        v = np.frombuffer(data, {1: np.uint8, 2: "<i2", 4: "<i4"}[wide]).astype(np.float32)
        v = (v - 128) / 128 if wide == 1 else v / float(1 << (8 * wide - 1))
        v = v[:len(v) // channels * channels].reshape(-1, channels).mean(1)
        if rate != _RATE:
            at = np.arange(0, len(v) * _RATE // rate) * (rate / _RATE)
            if rate > _RATE:                                   # nothing above 4 kHz comes back as something else
                width = max(1, round(rate / _RATE))
                v = np.convolve(v, np.ones(width, np.float32) / width, "same")
            v = np.interp(at, np.arange(len(v)), v).astype(np.float32)
        return v
    except (wave.Error, EOFError, OSError, ValueError):
        pass
    try:
        from .media import bins
        found = bins.find("ffmpeg")
        tool = found.command() if found else None
    except Exception:  # noqa: BLE001 - a copy without that module
        tool = None
    exe = shutil.which("ffmpeg")
    tool = tool or ([exe] if exe else None)
    if not tool:
        return None
    try:
        done = run_hidden([*tool, "-v", "error", "-nostdin", "-i", "pipe:0" if raw else str(path), "-ac", "1", "-ar", str(_RATE), "-f", "f32le", "pipe:1"],
                              input=raw, capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return np.frombuffer(done.stdout, "<f4") if done.returncode == 0 and done.stdout else None


def _hear(samples: Any, hop: float) -> dict[str, Any]:
    """What is heard, every ``hop`` seconds: how loud (dB) and in which of twelve bands."""
    import numpy as np

    step = int(hop * _RATE + 0.5)
    n = max(1, math.ceil(len(samples) / step))
    padded = np.concatenate([np.zeros(_FRAME, np.float32), samples, np.zeros(_FRAME + step, np.float32)])
    top = 2595 * math.log10(1 + (_RATE / 2 - 50) / 700)
    low_mel = 2595 * math.log10(1 + 90 / 700)
    edges = [int(700 * (10 ** ((low_mel + (top - low_mel) * k / (_BANDS + 1)) / 2595) - 1) * _FRAME / _RATE + 0.5) for k in range(_BANDS + 2)]
    window = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(_FRAME) / _FRAME)
    loud, bands = np.zeros(n), np.zeros((n, _BANDS))
    for at in range(0, n, 4096):
        rows = np.arange(at, min(n, at + 4096))
        frames = padded[(rows * step + step // 2 - _FRAME // 2 + _FRAME)[:, None] + np.arange(_FRAME)]
        loud[rows] = np.maximum(_QUIETEST, 10 * np.log10((frames.astype(np.float64) ** 2).mean(1) + 1e-12))
        power = np.abs(np.fft.rfft(frames * window)) ** 2
        got = np.stack([10 * np.log10(power[:, edges[b]:max(edges[b] + 1, edges[b + 2])].mean(1) + 1e-9) for b in range(_BANDS)], 1)
        got = np.maximum(got, got.max(1, keepdims=True) - 26)
        bands[rows] = np.where(loud[rows][:, None] <= _QUIETEST, 0, got - got.mean(1, keepdims=True))
    ordered = np.sort(loud)
    high, low = float(ordered[int(n * 0.9)]), float(ordered[int(n * 0.05)])
    return {"n": n, "loud": loud, "bands": bands.astype(np.float32), "seconds": len(samples) / _RATE, "level": high,
            "quiet": max(_QUIETEST + 2, min(high - 28, max(low + 6, high - 45)))}


def _align_sounds(a: Mapping[str, Any], b: Mapping[str, Any]) -> tuple[list[tuple[int, int, float]], list[list[int]], list[list[int]], float]:
    """Which moment of one is which of the other: ``(path, gone, come, gain)``."""
    import numpy as np

    n, m, gain = a["n"], b["n"], b["level"] - a["level"]
    wide = abs(n - m) + max(150, round(0.12 * max(n, m)))
    speaks_a, speaks_b = a["loud"] > a["quiet"], b["loud"] > b["quiet"]
    prev, was, rows = np.zeros(0), 0, []
    for i in range(n + 1):
        at = (2 * i * m + n) // (2 * n)
        lo, hi = 0 if i == 0 else max(0, at - wide), m if i == n else min(m, at + wide)
        ramp = np.arange(lo, hi + 1) * _GAP
        width = hi - lo + 1
        diagonal, down, cost = np.full(width, 1e9), np.full(width, 1e9), np.zeros(width)
        if i:
            js = np.arange(max(lo, was + 1, 1), min(hi, was + len(prev)) + 1)
            if len(js):
                k = js - 1
                far = np.minimum(1, np.abs(b["bands"][k] - a["bands"][i - 1]).mean(1) * 0.075 + np.abs(b["loud"][k] - a["loud"][i - 1] - gain) * 0.02)
                heard = speaks_b[k]
                far = np.where(heard, far, 0.9) if speaks_a[i - 1] else np.where(heard, 0.9, 0.02)
                cost[js - lo] = far
                diagonal[js - lo] = prev[k - was] + far
            js = np.arange(max(lo, was), min(hi, was + len(prev) - 1) + 1)
            down[js - lo] = prev[js - was] + _GAP
        first = np.minimum(diagonal, down)
        if i == 0:
            first[0] = 0
        row = np.minimum.accumulate(first - ramp) + ramp
        rows.append((lo, np.where(row < first - 1e-9, 3, np.where(diagonal <= down, 1, 2)).astype(np.uint8), cost.astype(np.float32)))
        prev, was = row, lo
    path, gone, come = [], [], []
    i, j = n, m
    while i > 0 or j > 0:
        lo, ways, cost = rows[i]
        way = int(ways[j - lo])
        if i and j and way == 1:
            path.append((i - 1, j - 1, float(cost[j - lo])))
            i, j = i - 1, j - 1
        elif i and (way != 3 or not j):
            i -= 1
            if gone and gone[-1][0] == i + 1 and gone[-1][2] == j:
                gone[-1][0] = i
            else:
                gone.append([i, i + 1, j])
        else:
            j -= 1
            if come and come[-1][1] == j + 1 and come[-1][0] == i:
                come[-1][1] = j
            else:
                come.append([i, j, j + 1])
    return path[::-1], gone[::-1], come[::-1], gain


def _clock(s: float, fine: bool = False) -> str:
    minutes = int(max(0, s) // 60)
    rest = max(0, s) - minutes * 60
    tenths = math.floor(rest * 10 + 0.5) / 10
    said = (f"{int(tenths):02d}" + (f".{round(tenths * 10) % 10}" if round(tenths * 10) % 10 else "")) if fine else f"{int(rest):02d}"
    return f"{minutes // 60}:{minutes % 60:02d}:{said}" if minutes >= 60 else f"{minutes}:{said}"


def _span(r: Sequence[float], l: str) -> str:
    if r[1] - r[0] < 1:
        return f"en {_clock(r[0], True)}".replace(".", ",") if l == "es" else f"at {_clock(r[0], True)}"
    return f"de {_clock(r[0])} a {_clock(r[1])}" if l == "es" else f"from {_clock(r[0])} to {_clock(r[1])}"


def _compare_audio(x: Mapping[str, Any], y: Mapping[str, Any]) -> dict[str, Any]:
    out = _Clauses()
    nothing = {"changes": [], "clauses": out, "plan": {}, "measures": {}, "unknown": x.get("src") != y.get("src") or bool(x.get("lost") or y.get("lost"))}
    if x.get("lost") or y.get("lost"):
        return nothing
    try:
        sa, sb = _samples(x), _samples(y)
    except ImportError:
        return nothing
    if sa is None or sb is None or not len(sa) or not len(sb):
        return nothing
    longest = max(len(sa), len(sb)) / _RATE
    hop = 0.04 if longest <= 480 else 0.08 if longest <= 1200 else 0.2 if longest <= 3600 else 0.4
    a, b = _hear(sa, hop), _hear(sb, hop)
    path, gone, come, gain = _align_sounds(a, b)

    def sec(f: float) -> float:
        return round(f * hop, 2)

    def silent(s: Mapping[str, Any], r: Sequence[int]) -> bool:
        return int((s["loud"][r[0]:r[1]] <= s["quiet"]).sum()) >= (r[1] - r[0]) * 0.8

    def near(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        joined: list[dict[str, Any]] = []
        for g in rows:
            last = joined[-1] if joined else None
            if last and g["a"][0] - last["a"][1] <= 3 and g["b"][0] - last["b"][1] <= 3:
                last["a"][1], last["b"][1], last["size"] = g["a"][1], g["b"][1], last["size"] + g["size"]
            else:
                joined.append(g)
        return joined

    least = 0.3 / hop
    found = [g for g in near({"op": "-", "a": [i, j], "b": [k, k], "size": j - i} for i, j, k in gone) if g["size"] >= least]
    found += [g for g in near({"op": "+", "a": [k, k], "b": [i, j], "size": j - i} for k, i, j in come) if g["size"] >= least]
    sums = [0.0]
    for p in path:
        sums.append(sums[-1] + p[2])
    other: list[dict[str, Any]] = []
    for k in range(len(path)):
        lo, hi = max(0, k - 4), min(len(path) - 1, k + 4)
        if (sums[hi + 1] - sums[lo]) / (hi + 1 - lo) > 0.2:
            if other and k - other[-1]["k"] <= 10:
                other[-1]["k"], other[-1]["a"][1], other[-1]["b"][1] = k, path[k][0] + 1, path[k][1] + 1
            else:
                other.append({"op": "~", "k": k, "a": [path[k][0], path[k][0] + 1], "b": [path[k][1], path[k][1] + 1]})
    for g in other:
        if g["b"][1] - g["b"][0] >= least or g["a"][1] - g["a"][0] >= least:
            found.append({**g, **{s: [g[s][0] + 2, g[s][1] - 2] if g[s][1] - g[s][0] > 6 else g[s] for s in "ab"}})
    found.sort(key=lambda g: (g["b"][0], g["a"][0]))
    rows: list[dict[str, Any]] = []                      # what goes and what comes at the same point is one thing in place of another
    for g in found:
        last = rows[-1] if rows else None
        if last and g["a"][0] - last["a"][1] < 0.5 / hop and g["b"][0] - last["b"][1] < 0.5 / hop and not (g["op"] == last["op"] and g["op"] != "~"):
            if not all(silent(s, r) for s, r in ((a, last["a"]), (b, last["b"]), (a, g["a"]), (b, g["b"]))):
                last["op"] = "~"
            for s in "ab":
                last[s] = [min(last[s][0], g[s][0]), max(last[s][1], g[s][1])]
        else:
            rows.append({**g, "a": list(g["a"]), "b": list(g["b"])})
    changes: list[dict[str, Any]] = []

    def put(op: str, how: str, g: Mapping[str, Any], **more: Any) -> None:
        r = [sec(v) for v in (g["a"] if op == "remove" else g["b"])]
        changes.append({"op": op, "how": how, "path": f"time/{r[0]:g}", "label": _each(lambda l: _capital(_span(r, l))), "before": sec(g["a"][1] - g["a"][0]) if g["a"][1] > g["a"][0] else None,
                        "after": sec(g["b"][1] - g["b"][0]) if g["b"][1] > g["b"][0] else None, "at": [[sec(v) for v in g["a"]], [sec(v) for v in g["b"]]], **more})

    def whole(s: Mapping[str, Any], r: Sequence[int]) -> list[int]:
        p, q = r
        while p > 0 and s["loud"][p - 1] <= s["quiet"]:
            p -= 1
        while q < s["n"] and s["loud"][q] <= s["quiet"]:
            q += 1
        return [p, q]

    for g in rows:
        u, v = g["a"][1] - g["a"][0], g["b"][1] - g["b"][0]
        if (u >= least or v >= least) and (u < least or silent(a, g["a"])) and (v < least or silent(b, g["b"])):
            w = {"a": whole(a, g["a"]), "b": whole(b, g["b"])}
            d = w["b"][1] - w["b"][0] - w["a"][1] + w["a"][0]
            if abs(d) >= least:
                put("change", "pause", w, delta=sec(d))
        elif g["op"] == "-":
            put("remove", "stretch", {"a": g["a"], "b": [g["b"][0]] * 2})
        elif g["op"] == "+":
            put("add", "stretch", {"a": [g["a"][0]] * 2, "b": g["b"]})
        else:
            put("change", "stretch", g)
    db = math.floor(gain * 10 + 0.5) / 10
    if abs(db) >= 1.5:
        changes.append({"op": "change", "how": "level", "path": "level", "label": _say("Volumen", "Volume"), "before": round(a["level"], 1), "after": round(b["level"], 1), "delta": db})
    longer = b["seconds"] - a["seconds"]
    if abs(longer) >= 0.3 and not any(c["how"] != "level" for c in changes):
        changes.append({"op": "change", "how": "length", "path": "length", "label": _say("Duración", "Length"), "before": round(a["seconds"], 1), "after": round(b["seconds"], 1), "delta": round(longer, 1)})
    if abs(longer) >= 0.3:
        out.add(8, f"{num(abs(longer), 'es', 1)} s más {'largo' if longer > 0 else 'corto'}", f"{num(abs(longer), 'en', 1)} s {'longer' if longer > 0 else 'shorter'}")

    def of(op: str, how: str) -> list[dict[str, Any]]:
        return [c for c in changes if c["op"] == op and c["how"] == how]

    def when(c: Mapping[str, Any], l: str) -> str:
        return _span(c["at"][0 if c["op"] == "remove" else 1], l)

    different = of("change", "stretch")
    if different:
        if sum(c["after"] or 0 for c in different) / max(0.1, b["seconds"]) > 0.7:
            out.add(9, "suena distinto casi todo", "nearly all of it sounds different")
        elif len(different) == 1:
            out.add(9, f"suena distinto {when(different[0], 'es')}", f"sounds different {when(different[0], 'en')}")
        else:
            out.add(9, f"{len(different)} tramos suenan distinto", f"{len(different)} stretches sound different")
    for op, weight, one, many in (("remove", 7, ("fuera lo que iba {}", "what went {} is out"), ("{} tramos fuera", "{} stretches are out")), ("add", 6, ("nuevo {}", "new {}"), ("{} tramos nuevos", "{} new stretches"))):
        some = of(op, "stretch")
        if some:
            out.add(weight, *((one[0].format(when(some[0], "es")), one[1].format(when(some[0], "en"))) if len(some) == 1 else (many[0].format(len(some)), many[1].format(len(some)))))
    pauses = of("change", "pause")
    if pauses:
        t = sum(c["delta"] for c in pauses)
        out.add(5, *((f"una pausa {num(abs(t), 'es', 1)} s más {'larga' if t > 0 else 'corta'}", f"a pause {num(abs(t), 'en', 1)} s {'longer' if t > 0 else 'shorter'}") if len(pauses) == 1 else (f"cambian {len(pauses)} pausas", f"{len(pauses)} pauses change")))
    if abs(db) >= 1.5:
        out.add(4, f"{num(abs(db), 'es', 0)} dB más {'alto' if db > 0 else 'bajo'}", f"{num(abs(db), 'en', 0)} dB {'louder' if db > 0 else 'quieter'}")
    return {"changes": changes, "clauses": out, "plan": {}, "measures": {"seconds": [round(a["seconds"], 1), round(b["seconds"], 1)]}}

# ------------------------------------------------------------------ documents with their pages

def _compare_document(x: Mapping[str, Any], y: Mapping[str, Any]) -> dict[str, Any]:
    """Two documents read page by page (``sheets``, from ``hub/compare_pages.py``): their text compared as a text, and each change
    with its page; the pictures by their content. Where the lines happened to break is not a change."""
    P, Q = x.get("sheets"), y.get("sheets")
    if not P or not Q or x.get("lost") or y.get("lost"):
        return {"changes": [], "clauses": _Clauses(), "plan": {}, "measures": {}, "unknown": x.get("src") != y.get("src") or bool(x.get("lost") or y.get("lost"))}
    r = _compare_text(P["text"], Q["text"])
    plan = r["plan"]
    changes = [c for c in r["changes"] if c["how"] not in ("split", "joined")]
    starts: list[list[int]] = []
    for units, head in ((plan["A"], plan["head"][0]), (plan["B"], plan["head"][1])):
        at, mine = len(head), []
        for u in units:
            mine.append(at)
            at += len(u["t"]) + len(u["tail"])
        starts.append(mine)
    ends = [[w[1] for w in s["words"]] for s in (P, Q)]

    def page(k: int, at: int) -> int:
        rows = (P, Q)[k]["words"]
        return rows[min(len(rows) - 1, bisect_right(ends[k], at))][2] if rows else 0

    for c in changes:
        c["pages"] = [page(k, starts[k][g[0]]) + 1 if g else 0 for k, g in enumerate((c["ga"], c["gb"]))]
        n = c["pages"][1] or c["pages"][0]
        away = c["op"] == "move" and c["pages"][0] != c["pages"][1]
        c["label"] = _say(f"Página {n}" + (f", antes en la {c['pages'][0]}" if away else ""), f"Page {n}" + (f", before on {c['pages'][0]}" if away else ""))
    n, m = len(P["pages"]), len(Q["pages"])
    share: Counter[tuple[int, int]] = Counter()
    for f in plan["flow"]:
        if "same" in f or (f.get("ga") and f.get("gb") and f.get("side") == "whole"):
            share[page(0, starts[0][f["ga"][0]]), page(1, starts[1][f["gb"][0]])] += f["gb"][1] - f["gb"][0] + 1
    mate = {j: i for (i, j), _n in sorted(share.items(), key=lambda e: e[1])}
    left, fresh, pics = list(P["pictures"]), [], []
    for q in Q["pictures"]:
        same = next((p for p in left if p[1] == q[1]), None)
        if same:
            left.remove(same)
        else:
            fresh.append(q)

    def over(p: Sequence[float], q: Sequence[float]) -> float:
        w, h = min(p[4], q[4]) - max(p[2], q[2]), min(p[5], q[5]) - max(p[3], q[3])
        return w * h / ((p[4] - p[2]) * (p[5] - p[3]) + (q[4] - q[2]) * (q[5] - q[3]) - w * h) if w > 0 and h > 0 else 0.0

    def picture(op: str, at: int, pages: list[int]) -> dict[str, Any]:
        return {"op": op, "how": "picture", "path": f"pages/{at + 1}", "label": _say(f"Imagen de la página {at + 1}", f"Picture on page {at + 1}"), "before": None, "after": None, "pages": pages}

    for q in fresh:
        old = next((p for p in left if mate.get(q[0]) == p[0] and over(p, q) > 0.4), None)
        if old:
            left.remove(old)
        pics.append(picture("change" if old else "add", q[0], [old[0] + 1 if old else 0, q[0] + 1]))
    pics += [picture("remove", p[0], [p[0] + 1, 0]) for p in left]
    changes += pics
    out = _Clauses(c for c in r["clauses"] if not re.search("párrafo|título", c["es"]))

    def tell(weight: float, op: str, how: str, k: int, one: Sequence[str], many: Sequence[str]) -> None:
        some = [c for c in changes if c["op"] == op and c["how"] == how]
        if some:
            out.add(weight, *(t.replace("#", str(some[0]["pages"][k] if len(some) == 1 else len(some))) for t in (one if len(some) == 1 else many)))

    tell(7, "remove", "paragraph", 0, ("fuera un párrafo de la página #", "a paragraph of page # is out"), ("fuera # párrafos", "# paragraphs are out"))
    tell(6, "add", "paragraph", 1, ("un párrafo nuevo en la página #", "a new paragraph on page #"), ("# párrafos nuevos", "# new paragraphs"))
    tell(5, "move", "paragraph", 1, ("un párrafo cambia de sitio", "a paragraph moves"), ("# párrafos cambian de sitio", "# paragraphs move"))
    tell(6.5, "change", "picture", 1, ("otra imagen en la página #", "another picture on page #"), ("# imágenes distintas", "# different pictures"))
    tell(6.4, "add", "picture", 1, ("una imagen nueva en la página #", "a new picture on page #"), ("# imágenes nuevas", "# new pictures"))
    tell(6.3, "remove", "picture", 0, ("fuera la imagen de la página #", "the picture of page # is out"), ("fuera # imágenes", "# pictures are out"))
    if n != m:
        d = abs(n - m)
        out.add(4.5, f"{d} {'página' if d == 1 else 'páginas'} {'más' if m > n else 'menos'}", f"{d} {'page' if d == 1 else 'pages'} {'more' if m > n else 'fewer'}")
    if not changes:
        moved = sum(1 for w, v in zip(P["words"], Q["words"]) if w[2] != v[2] or abs(w[3] - v[3]) > 0.006 or abs(w[4] - v[4]) > 0.006)
        if n != m or len(P["words"]) != len(Q["words"]) or moved > max(3, len(P["words"]) * 0.02):
            changes.append({"op": "change", "how": "layout", "path": "layout", "label": _say("Maquetación", "Layout"), "before": n, "after": m, "pages": [1, 1]})
            out.add(9, "el mismo texto con otra maquetación", "the same text laid out in another way")
    return {"changes": changes, "clauses": out, "plan": {}, "measures": {"pages": [n, m], "words": r["measures"]["words"]}}


_KIND = {k: k for k in ("text", "code", "table", "image", "gallery", "audio", "video", "mesh", "document", "facts", "colors", "json")}
_NEW = {"text": ("texto", "text"), "code": ("código", "code"), "table": ("tabla", "table"), "image": ("imagen", "picture"), "gallery": ("imágenes", "pictures"), "audio": ("audio", "audio"), "video": ("vídeo", "video"),
        "mesh": ("pieza", "model"), "document": ("documento", "document"), "facts": ("datos", "facts"), "colors": ("colores", "colours"), "json": ("datos", "data")}


def _kind(block: Mapping[str, Any]) -> str:
    return _KIND.get(str(block.get("as")), "json")


def _facts(b: Mapping[str, Any]) -> dict[str, Any]:
    return {both(f["label"] if f.get("label") is not None else f.get("name")): f for f in b.get("items") or []}


def _without(b: Mapping[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in b.items() if k not in ("as", "image")}


def _compare_blocks(x: Any, y: Any, names: Mapping[str, Any], deck: bool = False) -> dict[str, Any]:
    kind = _kind(y or x)
    if not x or not y:
        n, (es, en) = x or y, _NEW[kind]
        size = {"es": "", "en": ""}
        if kind == "table":
            size = _say(f" ({len(n.get('rows') or [])} filas)", f" ({len(n.get('rows') or [])} rows)")
        elif kind == "text":
            total = len(_WORDS.findall(n.get("text") or ""))
            size = _say(f" ({num(total, 'es')} palabras)", f" ({num(total, 'en')} words)")
        c = {"op": "remove" if x else "add", "how": "block", "path": kind, "label": _say(_capital(es), _capital(en)), "before": x.get("text") if x else None, "after": y.get("text") if y else None}
        clause = {"weight": 6, "es": f"{'fuera' if x else 'nuevo'}: {es}{size['es']}", "en": f"{'out' if x else 'new'}: {en}{size['en']}"}
        return {"kind": kind, "changes": [c], "clauses": [clause], "plan": {}, "measures": {}}
    if kind == "text":
        got = _compare_text(str(x.get("text") or ""), str(y.get("text") or ""), bool(x.get("truncated")), bool(y.get("truncated")))
    elif kind == "code":
        got = _compare_code(x.get("text"), y.get("text"))
    elif kind == "table":
        got = _compare_table(x, y)
    elif kind == "image":
        got = _compare_image(x, y)
    elif kind == "gallery":
        got = _compare_gallery(x, y, deck)
    elif kind == "audio":
        got = _compare_audio(x, y)
    elif kind == "document":
        got = _compare_document(x, y)
    elif kind == "video" and y.get("against"):                             # measured apart: hub/compare_film.py
        got = {"plan": {}, **{k: y["against"][k] for k in ("changes", "clauses", "measures")}}
    elif kind == "mesh":
        got = _compare_mesh(x, y)
    elif kind == "json":
        changes = _field_changes(*(s.get("value") if s.get("as") == "json" else _without(s) for s in (x, y)), [], [], [], names)
        got = {"changes": changes, "clauses": _field_clauses(changes), "plan": {}, "measures": {}}
    elif kind in ("facts", "colors"):
        fa, fb, changes = _facts(x), _facts(y), []
        for k in dict.fromkeys([*fa, *fb]):
            p, q = fa.get(k), fb.get(k)
            one = q or p
            v, w = p.get("value") if p else None, q.get("value") if q else None
            if p and q and _stable(v) == _stable(w):
                continue
            name = one["label"] if one.get("label") is not None else one.get("name")
            c = {"op": "add" if not p else "remove" if not q else "change", "how": "colour" if kind == "colors" else "field", "path": k, "keys": [k], "label": _each(lambda l: both(name, l)), "before": v, "after": w}
            if p and q:
                m, n_ = parse_number(both(v)), parse_number(both(w))
                if m is not None and n_ is not None:
                    c["delta"] = _exact(n_ - m)
                elif kind == "facts":
                    c["parts"] = words(both(v), both(w))
            changes.append(c)
        clauses = _field_clauses(changes, ("colores", "colours") if kind == "colors" else None)
        heavy = next((c for c in changes if c["op"] == "change" and "delta" in c and re.match(r"(?i)peso|weight", c["label"]["es"]) and re.search(r"\d\s*k?g\b", both(c["after"]))), None)
        if heavy and abs(heavy["delta"]) >= 0.1:                            # «8 g menos» says more than two numbers
            unit, more = "kg" if re.search(r"\d\s*kg\b", both(heavy["after"])) else "g", heavy["delta"] > 0
            clauses.add(12, f"{num(abs(heavy['delta']), 'es', 1)} {unit} {'más' if more else 'menos'}", f"{num(abs(heavy['delta']), 'en', 1)} {unit} {'more' if more else 'less'}")
        got = {"changes": changes, "clauses": clauses, "plan": {}, "measures": {}}
    else:
        same = x.get("src") == y.get("src") and _stable({**x, "src": 0}) == _stable({**y, "src": 0})
        got = {"changes": [], "clauses": [], "plan": {}, "measures": {}, "unknown": not same}
    return {"kind": kind, **got}


def _in_one_line(clauses: Iterable[Mapping[str, Any]], most: int = 3) -> dict[str, str]:
    top = sorted(clauses, key=lambda c: -c["weight"])[:most]
    ordered: list[Mapping[str, Any]] = []
    for c in top:       # what is of one part goes together
        if not any(c is d for d in ordered):
            ordered += [c, *(d for d in top if d is not c and "from" in d and d["from"] == c.get("from"))]
    return _each(lambda l: _capital(", ".join(c[l] for c in ordered)))


def _within(text: Any, whole: Any) -> bool:
    """Whether nearly every word of a text is also in a longer one."""
    mine, every = _WORDS.findall(_fold(text)), set(_WORDS.findall(_fold(whole)))
    return bool(mine) and sum(1 for w in mine if w in every) >= len(mine) * 0.9


class Comparison(dict):
    """What :func:`compare` gives: a plain dict, plus what :func:`merge` needs to walk it again."""

    input: dict[str, Any]


_HIDDEN = frozenset({"ga", "gb", "rows", "kept", "keys", "edited", "size"})


def _compare(a: Any, b: Any, names: Mapping[str, Any]) -> Comparison:
    X, Y = as_view(a, b), as_view(b, a)
    ba, bb = list(X.get("blocks") or []), list(Y.get("blocks") or [])
    used: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for j, y in enumerate(bb):
        i = next((i for i, x in enumerate(ba) if i not in used and _kind(x) == _kind(y) and (x.get("name") or "") == (y.get("name") or "")), -1)
        if i < 0 and _kind(y) in ("image", "gallery"):      # one picture that became several, or the other way round
            i = next((i for i, x in enumerate(ba) if i not in used and _kind(x) in ("image", "gallery")), -1)
        if i >= 0:
            used.add(i)
        pairs.append((i, j))
    pairs += [(i, -1) for i in range(len(ba)) if i not in used]
    changes: list[dict[str, Any]] = []
    clauses: list[dict[str, Any]] = []
    parts: list[dict[str, Any]] = []
    if X.get("title") and Y.get("title") and both(X["title"]) != both(Y["title"]):
        x_, y_ = both(X["title"]), both(Y["title"])
        changes.append({"op": "change", "how": "title", "path": "title", "label": _say("Título", "Title"), "before": x_, "after": y_, "parts": words(x_, y_), "part": -1})
        clauses.append({"weight": 7.6, "es": f"se llama ahora «{_cut(y_, 40)}»", "en": f"now called “{_cut(y_, 40)}”"})
    paper = next(((ba[i], bb[j]) for i, j in pairs if i >= 0 and j >= 0 and all(b.get("sheets") and not b.get("lost") for b in (ba[i], bb[j]))), None)
    echoes: list[dict[str, int]] = []
    sheet = -1
    for i, j in pairs:
        n = len(parts)
        x, y = ba[i] if i >= 0 else None, bb[j] if j >= 0 else None
        # the text that an app takes out of a document says the same as its pages: it would tell every change twice
        if paper and x and y and y.get("as") == "text" and not y.get("sheets") and all(_within(s.get("text"), whole["sheets"]["text"]) for s, whole in zip((x, y), paper)):
            echoes.append({"at": n, "a": i, "b": j})
            continue
        if paper and y is paper[1]:
            sheet = n
        if x and y and x.get("as") != y.get("as") and "gallery" in (x.get("as"), y.get("as")):
            x, y = ({"as": "gallery", "images": [s], "total": 1} if s.get("as") == "image" else s for s in (x, y))
        r = _compare_blocks(x, y, names, str(Y.get("type") or X.get("type") or "").startswith("deck"))
        for c in r["changes"]:
            c["part"] = n
        changes += r["changes"]
        main = n == 0 or r["kind"] != "facts"
        clauses += [{**c, **({"es": c["lone"][0] + c["es"], "en": c["lone"][1] + c["en"]} if "lone" in c and len(pairs) > 1 else {}), "from": n, "weight": c["weight"] - n * 0.01 if main else c["weight"] * (1.4 if paper else 0.6)} for c in r["clauses"]]
        unknown = bool(r.get("unknown"))
        parts.append({"as": r["kind"], "a": i, "b": j, "same": not r["changes"] and not unknown, "unknown": unknown, **({"partial": True} if r.get("partial") else {}), "count": len(r["changes"]), "summary": _in_one_line(r["clauses"]), "measures": r["measures"], "plan": r["plan"]})
    for k, c in enumerate(changes):
        c["id"] = f"c{k + 1}"
    unknown = any(p["unknown"] for p in parts)
    summary = _in_one_line(clauses)
    if not changes:
        spaced = any((x.get("text") or "") != (y.get("text") or "") for x, y in zip(ba, bb))
        summary = _say("No sé comparar esto por dentro", "I cannot compare the inside of this") if unknown else _say("Solo cambian los espacios", "Only the spacing changes") if spaced else _say("Sin cambios", "No changes")
    counts = {"total": len(changes), **{op: sum(1 for c in changes if c["op"] == op) for op in ("change", "add", "remove", "move")}}
    kind = str(Y.get("type") or X.get("type") or (parts[0]["as"] if parts else "")).split("/")[0]
    out = Comparison(v=VERSION, type=kind, same=not changes and not unknown, unknown=unknown, summary=summary, counts=counts,
                     changes=[{k: v for k, v in c.items() if k not in _HIDDEN} for c in changes],
                     parts=[{k: v for k, v in p.items() if k != "plan"} for p in parts], measures=parts[0]["measures"] if parts else {})
    out.input = {"a": a, "b": b, "X": X, "Y": Y, "changes": changes, "parts": parts, "echoes": echoes, "sheet": sheet}
    return out


def compare(a: Any, b: Any, *, names: Optional[Mapping[str, Any]] = None) -> Comparison:
    """What changed from ``a`` to ``b``: texts, blocks, whole previews (``{type, title, blocks}``), tables (``{columns, rows}``),
    lists of records or any object → ``{v, type, same, unknown, summary, counts, changes, parts, measures}``, ready for JSON.
    ``names`` says how the fields of an object are called: ``{"eyes": "Ojos"}`` or ``{"eyes": {"es", "en"}}``."""
    return _compare(a, b, names or {})


def limited(result: Mapping[str, Any], limit: int) -> dict[str, Any]:
    """The first ``limit`` changes; the counts stay whole and ``more`` says how many are missing."""
    changes = result["changes"]
    return dict(result) if len(changes) <= limit else {**result, "changes": changes[:limit], "more": len(changes) - limit}


def merge(a: Any, b: Any, keep: Union[str, Iterable[str]] = "all", result: Optional[Comparison] = None) -> Any:
    """``a`` with only the changes in ``keep`` (ids, or ``"all"``): the same kind of value that was given. Texts, code, tables,
    records, objects and facts can be mixed; for the rest it is one or the other."""
    r = result if isinstance(result, Comparison) else _compare(a, b, {})
    known = r.input
    changes, X, Y = known["changes"], known["X"], known["Y"]
    ids = {c["id"] for c in changes} if keep == "all" else set(keep)
    if all(c["id"] in ids for c in changes):
        return b
    if not any(c["id"] in ids for c in changes):
        return a
    blocks: list[Any] = []
    later = any(c.get("part") == known.get("sheet") and c["id"] in ids for c in changes)

    def echoed(n: int) -> None:
        blocks.extend(Y["blocks"][e["b"]] if later else X["blocks"][e["a"]] for e in known.get("echoes") or [] if e["at"] == n)

    for n, p in enumerate(known["parts"]):
        echoed(n)
        x, y = X["blocks"][p["a"]] if p["a"] >= 0 else None, Y["blocks"][p["b"]] if p["b"] >= 0 else None
        mine = [c for c in changes if c.get("part") == n]
        some, every = any(c["id"] in ids for c in mine), all(c["id"] in ids for c in mine)
        if x is None or y is None:
            chosen = y if some else x
            if chosen is not None:
                blocks.append(chosen)
        elif every or not some:
            blocks.append(y if every else x)
        elif p["as"] == "text":
            blocks.append({**y, "text": _merge_text(str(x.get("text") or ""), str(y.get("text") or ""), p["plan"], ids)})
        elif p["as"] == "code":
            blocks.append({**y, "text": _merge_code(str(y.get("text") or ""), p["plan"], ids)})
        elif p["as"] == "table":
            blocks.append(_merge_table(y, p["plan"], mine, ids))
        elif p["as"] == "gallery" and p["plan"].get("pairs"):
            blocks.append(_merge_gallery(x, y, p["plan"], ids))
        elif p["as"] == "json" and y.get("as") == "json":
            blocks.append({**y, "value": _merge_fields(y["value"], mine, ids)})
        elif p["as"] in ("facts", "colors"):
            by, was, items = {c["path"]: c for c in mine if c["id"] not in ids}, _facts(x), []
            for k, f in _facts(y).items():
                c = by.get(k)
                if c is None or c["op"] == "change":
                    items.append(was[k] if c else f)
            blocks.append({**y, "items": items + [was[k] for k, c in by.items() if c["op"] == "remove"]})
        else:
            blocks.append(y)
    echoed(len(known["parts"]))
    bare = {X.get("bare"), Y.get("bare")}
    if bare == {"text"}:
        return blocks[0]["text"]
    if "value" in bare:
        return blocks[0]["value"]
    if Y.get("bare") == "block":
        return blocks[0]
    if Y.get("bare") == "table":
        return {k: v for k, v in blocks[0].items() if k != "as"}
    if "records" in bare:
        return [dict(zip(blocks[0]["columns"], row)) for row in blocks[0]["rows"]]
    title = next((c for c in changes if c["how"] == "title"), None)
    return {**Y, "title": X.get("title") if title and title["id"] not in ids else Y.get("title"), "blocks": blocks}


__all__ = ["compare", "merge", "limited", "words", "sentences", "passages", "parse_number", "num", "show_value", "as_view", "compare_pixels", "triangles_of", "measure_mesh", "Comparison", "FIELD_NAMES", "VERSION"]
