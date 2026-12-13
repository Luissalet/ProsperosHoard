"""Read-only checks on the actual frames of a saved HTML revision."""
from fractions import Fraction
import math
import re

from .errors import LumiereError
from .html_motion import HtmlFrameWorker, _TEXTS_JS

# Collect timing in the same seek as the boxes. Do not execute arbitrary seek
# twice, or infer easing by parsing the author's JavaScript.
_PROBE = """async times => {
  const effects = new Map();
  let truncated = false;
  function observe(t, pathOf) {
    for (const a of document.getAnimations()) {
      if (!a.effect?.getKeyframes) continue;
      if (!effects.has(a)) {
        if (effects.size >= 128) { truncated = true; break; }
        const timing = a.effect.getComputedTiming();
        const keys = a.effect.getKeyframes().slice(0, -1);
        effects.set(a, {
          target: pathOf(a.effect.target) || 'body',
          name: a.animationName || a.id || a.transitionProperty || String(effects.size + 1),
          curves: [...new Set([timing.easing, ...keys.map(k => k.easing)])],
          delay: timing.delay, duration: timing.duration, end: timing.endTime,
          first: t, clock: true, running: false
        });
      }
      const e = effects.get(a);
      e.last = t;
      e.running ||= a.playState === 'running';
      e.clock &&= typeof a.currentTime === 'number' && Math.abs(a.currentTime - t*1000) < .1;
    }
  }
  const texts = await (""" + _TEXTS_JS + """)(times, observe);
  return {...texts, effects: [...effects.values()], truncated};
}"""


def observe(page, errors, times):
    result = page.evaluate(_PROBE, times)
    if errors:
        raise LumiereError("HTML script failed: " + "; ".join(errors), code="html_motion_script")
    return result


def _overshoots(curve):
    """Check extrema of the actual cubic, not just its control points."""
    match = re.fullmatch(r"cubic-bezier\(([^()]+)\)", curve)
    if not match:
        return False
    _, y1, _, y2 = map(float, match[1].split(","))
    a, b, c = 1 + 3 * (y1 - y2), 3 * (y2 - 2 * y1), 3 * y1
    disc = b*b - 3*a*c
    if disc < 0:
        return False
    if abs(a) < 1e-10:
        roots = [-c / (2*b)] if b else []
    else:
        roots = [(-b + s * math.sqrt(disc)) / (3*a) for s in (-1, 1)]
    return any(0 < t < 1 and not -1e-6 <= ((a*t+b)*t+c)*t <= 1.000001 for t in roots)


def _text_rule(box, w, h, margin):
    left, top, right, bottom = (box[k] for k in ("x0", "y0", "x1", "y1"))
    if box["opacity"] < .5 or box["frac"] <= 0 or right <= 0 or bottom <= 0 or left >= w or top >= h:
        return None
    if box["frac"] < .999 or left < 0 or top < 0 or right > w or bottom > h:
        return "text.clipped"
    if min(left / w, top / h, (w-right) / w, (h-bottom) / h) * 100 < margin:
        return "text.margin"
    return None


def _timed(e):
    return (e["clock"] and not e["running"]
            and all(isinstance(e[k], (int, float)) and math.isfinite(e[k]) for k in ("delay", "duration", "end")))


def _issues(data, times, duration, fps, margin):
    # Keep separate intervals when the same title leaves the safe zone twice.
    last = {}
    for i, boxes in enumerate(data["frames"]):
        for box in boxes:
            rule = _text_rule(box, data["width"], data["height"], margin)
            if not rule:
                continue
            key = (rule, box["id"], box["text"])
            previous = last.get(key)
            if previous and previous["until_s"] == times[i-1]:
                previous["until_s"] = times[i]
            else:
                last[key] = dict(rule=rule, target=box["id"], text=box["text"][:120],
                                 at_s=times[i], until_s=times[i])
                yield last[key]

    for e in data["effects"]:
        target = dict(target=e["target"], animation=e["name"])
        if e["running"]:
            yield dict(**target, rule="time.running", at_s=e["first"], until_s=e["last"])
        # End times are relative to the effect clock, which need not be the
        # film clock. Report only if seek sets the same time throughout.
        if not _timed(e):
            continue
        start = min(e["last"], max(e["first"], e["delay"]/1000))
        end = max(start, min(e["last"], e["end"]/1000))
        if e["last"] == times[-1] and e["end"] > duration*1000 + 1e-6:
            yield dict(**target, rule="time.overrun", at_s=e["last"], until_s=e["last"], end_s=e["end"]/1000)
        if 0 < e["duration"] < 1000/fps:
            yield dict(**target, rule="time.subframe", at_s=start, until_s=end, duration_ms=e["duration"])
        for curve in e["curves"]:
            if _overshoots(curve):
                yield dict(**target, rule="curve.overshoot", at_s=start, until_s=end, curve=curve)


def preflight(store, composition, revision, margin_pct):
    manifest = store.pinned(store.get(composition, revision))
    fps = Fraction(str(manifest["fps"]))
    count = math.ceil(Fraction(str(manifest["duration"])) * fps)
    indices = range(count) if count <= 1200 else [i*(count-1)//1199 for i in range(1200)]
    times = [float(Fraction(i, 1)/fps) for i in indices]
    with HtmlFrameWorker(manifest) as worker:
        data = worker.call({"op": "preflight", "times": times})
    issues, total = [], 0
    for issue in _issues(data, times, manifest["duration"], float(fps), margin_pct):
        total += 1
        if len(issues) < 100:
            issues.append(issue)
    effects = data["effects"]
    text_count = sum(bool(frame) for frame in data["frames"])
    timed = sum(_timed(e) for e in effects)
    partial = count > len(times) or not text_count or not timed or timed < len(effects) or data["truncated"]
    return dict(composition=composition, revision=manifest["revision"], source_sha256=manifest["source_sha256"],
                margin_pct=margin_pct, duration=manifest["duration"], frames=count, sampled=len(times),
                text_source=data["source"], frames_with_text=text_count, effects=len(effects), timed=timed,
                partial=partial, effect_limit_reached=data["truncated"], issue_count=total, issues=issues)
