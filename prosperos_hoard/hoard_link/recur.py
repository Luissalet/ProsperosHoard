"""Repetitions of an RFC 5545 rule (``FREQ=WEEKLY;BYDAY=TU``), with the days taken out, added or moved.

Everything here is wall time: a class at seven is at seven the week after the clocks change too. The caller turns each
one into a moment with its zone (:func:`hoard_link.tz.localize`). Standard library only.

* :func:`occurrences` the starts between two moments. :func:`parse_rule` / :func:`write_rule` the rule as a dict and back.
* :func:`describe` ``"cada martes hasta el 30 de junio de 2027"``, in Spanish or English.
* :func:`series` the occurrences of an event with its ``exdates``, ``rdates`` and overrides.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, datetime, time, timedelta
from typing import Any, Iterable, Iterator, Optional

from .dates import MONTH_NAMES, WEEKDAY_NAMES

__all__ = ["parse_rule", "write_rule", "occurrences", "series", "describe", "end_before"]

DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
FREQS = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
MAX_STEPS = 20000
_BYDAY = re.compile(r"^([+-]?[0-9]{1,2})?(MO|TU|WE|TH|FR|SA|SU)$")


def _naive(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None, fold=0)
    if isinstance(value, date):
        return datetime.combine(value, time())
    text = str(value).strip().replace("Z", "")
    if re.fullmatch(r"[0-9]{8}(?:T[0-9]{6})?", text):
        return datetime.strptime(text, "%Y%m%dT%H%M%S" if "T" in text else "%Y%m%d")
    return datetime.fromisoformat(text).replace(tzinfo=None)


def parse_rule(rule: Any) -> Optional[dict[str, Any]]:
    """``{freq, interval, count, until, until_utc, byday: [(n, weekday)], bymonthday, bymonth, bysetpos, wkst}``; None for a rule
    this module cannot repeat (hourly ones, week numbers, days of the year)."""
    text = re.sub(r"^RRULE:", "", str(rule or "").strip(), flags=re.I)
    if not text:
        return None
    parts = {}
    for piece in text.split(";"):
        key, eq, value = piece.partition("=")
        if eq:
            parts[key.strip().upper()] = value.strip().upper()
    if parts.get("FREQ") not in FREQS or any(k in parts for k in ("BYWEEKNO", "BYYEARDAY", "BYHOUR", "BYMINUTE", "BYSECOND")):
        return None
    try:
        out: dict[str, Any] = {"freq": parts["FREQ"], "interval": max(1, int(parts.get("INTERVAL") or 1)), "count": int(parts["COUNT"]) if parts.get("COUNT") else None,
                               "until": None, "until_utc": False, "byday": [], "bymonthday": [], "bymonth": [], "bysetpos": [], "wkst": DAYS.index(parts.get("WKST") or "MO")}
        if parts.get("UNTIL"):
            out["until"], out["until_utc"] = _naive(parts["UNTIL"]), parts["UNTIL"].endswith("Z")
            if "T" not in parts["UNTIL"]:
                out["until"] = out["until"].replace(hour=23, minute=59, second=59)
        for piece in filter(None, parts.get("BYDAY", "").split(",")):
            m = _BYDAY.match(piece)
            if not m:
                return None
            out["byday"].append((int(m.group(1) or 0), DAYS.index(m.group(2))))
        for key in ("BYMONTHDAY", "BYMONTH", "BYSETPOS"):
            out[key.lower()] = [int(x) for x in parts.get(key, "").split(",") if x]
    except ValueError:
        return None
    return out


def write_rule(rule: dict[str, Any]) -> str:
    out = [f"FREQ={rule['freq']}"]
    if rule.get("interval", 1) > 1:
        out.append(f"INTERVAL={rule['interval']}")
    if rule.get("bymonth"):
        out.append("BYMONTH=" + ",".join(map(str, rule["bymonth"])))
    if rule.get("bymonthday"):
        out.append("BYMONTHDAY=" + ",".join(map(str, rule["bymonthday"])))
    if rule.get("byday"):
        out.append("BYDAY=" + ",".join(f"{n or ''}{DAYS[d]}" for n, d in rule["byday"]))
    if rule.get("bysetpos"):
        out.append("BYSETPOS=" + ",".join(map(str, rule["bysetpos"])))
    if rule.get("wkst"):
        out.append("WKST=" + DAYS[rule["wkst"]])
    if rule.get("count"):
        out.append(f"COUNT={rule['count']}")
    elif rule.get("until"):
        whole = rule["until"].time() == time(23, 59, 59) and not rule.get("until_utc")
        out.append("UNTIL=" + rule["until"].strftime("%Y%m%d" if whole else "%Y%m%dT%H%M%S") + ("Z" if rule.get("until_utc") else ""))
    return ";".join(out)


def _month_days(year: int, month: int, r: dict[str, Any], day0: int) -> list[date]:
    size = calendar.monthrange(year, month)[1]
    days = range(1, size + 1)
    if r["bymonthday"]:
        wanted = {d if d > 0 else size + 1 + d for d in r["bymonthday"]}
        chosen = [d for d in days if d in wanted]
    elif r["byday"]:
        chosen = list(days)
    else:
        chosen = [day0] if day0 <= size else []
    out = [date(year, month, d) for d in chosen]
    if r["byday"]:
        def fits(d: date) -> bool:
            for n, weekday in r["byday"]:
                if d.weekday() == weekday and (n == 0 or (n > 0 and (d.day - 1) // 7 + 1 == n) or (n < 0 and (size - d.day) // 7 + 1 == -n)):
                    return True
            return False
        out = [d for d in out if fits(d)]
    return out


def _periods(start: datetime, r: dict[str, Any], skip: int) -> Iterator[list[date]]:
    """The candidate days of each period, in order, from the period number ``skip`` (counted in intervals)."""
    freq, step, first = r["freq"], r["interval"], start.date()
    n = skip
    while True:
        k = n * step
        if freq == "DAILY":
            d = first + timedelta(days=k)
            ok = (not r["bymonth"] or d.month in r["bymonth"]) and (not r["byday"] or d.weekday() in [w for _, w in r["byday"]])
            if ok and r["bymonthday"]:
                size = calendar.monthrange(d.year, d.month)[1]
                ok = d.day in r["bymonthday"] or d.day - size - 1 in r["bymonthday"]
            yield [d] if ok else []
        elif freq == "WEEKLY":
            monday = first - timedelta(days=(first.weekday() - r["wkst"]) % 7) + timedelta(weeks=k)
            wanted = sorted({w for _, w in r["byday"]} or {first.weekday()}, key=lambda w: (w - r["wkst"]) % 7)
            days = [monday + timedelta(days=(w - r["wkst"]) % 7) for w in wanted]
            yield [d for d in days if not r["bymonth"] or d.month in r["bymonth"]]
        elif freq == "MONTHLY":
            index = first.year * 12 + first.month - 1 + k
            year, month = index // 12, index % 12 + 1
            yield [] if (r["bymonth"] and month not in r["bymonth"]) else _month_days(year, month, r, first.day)
        else:
            year = first.year + k
            if r["byday"] and not r["bymonth"] and any(num for num, _ in r["byday"]):      # the n-th weekday of the year
                whole = [date(year, 1, 1) + timedelta(days=i) for i in range(366 if calendar.isleap(year) else 365)]
                out = []
                for num, weekday in r["byday"]:
                    same = [d for d in whole if d.weekday() == weekday]
                    out += same if not num else [same[num - 1 if num > 0 else num]] if abs(num) <= len(same) else []
                yield sorted(set(out))
            else:
                months = sorted(r["bymonth"]) or ([first.month] if not r["byday"] or r["bymonthday"] else list(range(1, 13)))
                yield [d for m in months for d in _month_days(year, m, r, first.day)]
        n += 1


def _far(start: datetime, r: dict[str, Any], after: datetime) -> int:
    """Periods that can be skipped because they end before ``after`` (only when nothing has to be counted)."""
    if r["count"] or after <= start:
        return 0
    days = (after.date() - start.date()).days
    whole = {"DAILY": days, "WEEKLY": days // 7, "MONTHLY": (after.year - start.year) * 12 + after.month - start.month, "YEARLY": after.year - start.year}[r["freq"]]
    return max(0, whole // r["interval"] - 1)


def occurrences(start: Any, rule: Any, after: Any, before: Any, *, limit: int = 2000, until: Optional[datetime] = None) -> list[datetime]:
    """The starts of the series in ``[after, before)``, as wall times. ``start`` is always the first one, as calendars do,
    also when the rule would not give it. ``until`` replaces the rule's own when that one came in UTC."""
    first, lo, hi = _naive(start), _naive(after), _naive(before)
    r = rule if isinstance(rule, dict) else parse_rule(rule)
    if r is None:
        return [first] if lo <= first < hi else []
    last = until or r["until"]
    out: list[datetime] = [first] if lo <= first < hi else []
    seen, steps = 1, 0
    for days in _periods(first, r, _far(first, r, lo)):
        steps += 1
        if steps > MAX_STEPS or len(out) >= limit:
            break
        if r["bysetpos"] and days:
            days = sorted({days[p - 1 if p > 0 else p] for p in r["bysetpos"] if abs(p) <= len(days)})
        done = False
        for d in days:
            at = datetime.combine(d, first.time())
            if at <= first:
                continue
            if (last and at > last) or (r["count"] and seen >= r["count"]) or at >= hi:
                done = True
                break
            seen += 1
            if at >= lo:
                out.append(at)
        if done or (not days and steps > 1 and _beyond(first, r, steps, hi, last)):
            break
    return out[:limit]


def _beyond(first: datetime, r: dict[str, Any], steps: int, hi: datetime, last: Optional[datetime]) -> bool:
    """A rule whose periods come out empty (the 31st of February) has to stop somewhere."""
    size = {"DAILY": 1, "WEEKLY": 7, "MONTHLY": 28, "YEARLY": 365}[r["freq"]] * r["interval"]
    return first + timedelta(days=min(steps * size, 3_000_000)) > min(hi, last or hi) and first + timedelta(days=min(steps * size, 3_000_000)) > hi


def series(start: Any, rule: Any, after: Any, before: Any, *, exdates: Iterable[Any] = (), rdates: Iterable[Any] = (),
           until: Optional[datetime] = None, limit: int = 2000) -> list[datetime]:
    """:func:`occurrences` with the days taken out (``exdates``: a date takes out that whole day) and the ones added."""
    out = {o: None for o in occurrences(start, rule, after, before, limit=limit, until=until)}
    lo, hi = _naive(after), _naive(before)
    for extra in rdates:
        at = _naive(extra)
        if lo <= at < hi:
            out[at] = None
    gone_days, gone = set(), set()
    for value in exdates:
        whole = (isinstance(value, date) and not isinstance(value, datetime)) or (isinstance(value, str) and "T" not in value and " " not in value.strip())
        (gone_days if whole else gone).add(_naive(value).date() if whole else _naive(value))
    return sorted(o for o in out if o not in gone and o.date() not in gone_days)[:limit]


def end_before(rule: Any, moment: Any) -> str:
    """The rule, finished just before ``moment`` (to change a series from one day on)."""
    r = rule if isinstance(rule, dict) else parse_rule(rule)
    if r is None:
        return ""
    return write_rule({**r, "count": None, "until": _naive(moment) - timedelta(seconds=1), "until_utc": False})


_NTH = {"es": {1: "primer", 2: "segundo", 3: "tercer", 4: "cuarto", 5: "quinto", -1: "último", -2: "penúltimo"},
        "en": {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", -1: "last", -2: "second to last"}}


def describe(rule: Any, *, lang: str = "es", start: Any = None) -> str:
    """The rule in words: ``cada martes y jueves``, ``el primer lunes de cada mes``, ``every 2 weeks until 30 June 2027``."""
    r = rule if isinstance(rule, dict) else parse_rule(rule)
    if r is None:
        return ""
    es, n = lang != "en", r["interval"]
    names, months = WEEKDAY_NAMES["es" if es else "en"], MONTH_NAMES["es" if es else "en"]
    first = _naive(start) if start else None

    def joined(words: list[str]) -> str:
        return words[0] if len(words) == 1 else ", ".join(words[:-1]) + (" y " if es else " and ") + words[-1]
    weekdays = sorted({w for _, w in r["byday"]})
    plural = [names[w] if es or not names[w] else names[w] for w in weekdays]
    if r["freq"] == "DAILY":
        text = ("cada día" if n == 1 else f"cada {n} días") if es else ("every day" if n == 1 else f"every {n} days")
    elif r["freq"] == "WEEKLY":
        if weekdays == [0, 1, 2, 3, 4]:
            text = "de lunes a viernes" if es else "every weekday"
        elif weekdays:
            text = ("cada " if es else "every ") + joined(plural)
        else:
            text = "cada semana" if es else "every week"
        if n > 1:
            text = (f"cada {n} semanas" if es else f"every {n} weeks") + ((", " if es else " on ") + joined(plural) if weekdays else "")
    elif r["freq"] == "MONTHLY":
        every = ("cada mes" if n == 1 else f"cada {n} meses") if es else ("every month" if n == 1 else f"every {n} months")
        nth = [(num, w) for num, w in r["byday"] if num]
        pos = r["bysetpos"][0] if r["bysetpos"] and r["byday"] else 0
        if nth or pos:
            words = joined([(_NTH["es" if es else "en"].get(num or pos, str(num or pos)) + " " + names[w]) for num, w in (nth or r["byday"])])
            text = f"el {words} de {every}" if es else f"the {words} of {every}"
        elif r["bymonthday"] or first:
            day = r["bymonthday"][0] if r["bymonthday"] else first.day          # type: ignore[union-attr]
            text = (f"el último día de {every}" if day == -1 else f"el {day} de {every}") if es else (f"the last day of {every}" if day == -1 else f"on the {day} of {every}")
        else:
            text = every
    else:
        text = ("cada año" if n == 1 else f"cada {n} años") if es else ("every year" if n == 1 else f"every {n} years")
        if first and not r["byday"]:
            text += f", el {first.day} de {months[first.month - 1]}" if es else f" on {months[first.month - 1]} {first.day}"
    if r["count"]:
        text += f", {r['count']} veces" if es else f", {r['count']} times"
    elif r["until"]:
        u = r["until"]
        text += f" hasta el {u.day} de {months[u.month - 1]} de {u.year}" if es else f" until {months[u.month - 1]} {u.day}, {u.year}"
    return text
