"""Sound effects and ambiences written in code: steps, knocks, clicks, glass, water, cloth, weather.

Nothing is sampled or downloaded. A thing that is hit is a handful of decaying modes and the noise of the contact; a
creak is a train of stick-slip pulses through the resonances of the board; a fire or the rain is many small events. The
same call gives the same sound, and `seed` gives another take of it.

`render(id)` makes one sound, `find("golpe en la madera")` reads a sound named in words, and `mix(cues, seconds)` puts a
list of cues, an ambience and a music file on one track: each cue has its time, its level, its side and where it comes
from (`here`, `above`, `below`, `behind`, `far`). What is quiet is lifted a little and what is loud stays, so a film with
silences still reads on small speakers.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, Callable, Optional

import numpy as np
from scipy import signal

SR = 48000
MAX_SECONDS = 600.0


class SoundKitError(ValueError):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


# ------------------------------------------------------------- materials

def _filter(x: np.ndarray, kind: str, freq: Any, order: int = 2) -> np.ndarray:
    return signal.sosfilt(signal.butter(order, freq, kind, fs=SR, output="sos"), x)


def _modes(rng: np.random.Generator, freqs: Any, decays: Any, amps: Any, seconds: float, jitter: float = 0.02) -> np.ndarray:
    t = np.arange(int(seconds * SR)) / SR
    return sum(a * np.sin(2 * np.pi * f * (1 + rng.normal(0, jitter)) * t + rng.uniform(0, 2 * np.pi)) * np.exp(-t / d) for f, d, a in zip(freqs, decays, amps))


def _burst(rng: np.random.Generator, seconds: float, decay: float, low: Optional[float] = None, high: Optional[float] = None) -> np.ndarray:
    n = int(seconds * SR)
    x = rng.normal(0, 1, n) * np.exp(-np.arange(n) / SR / decay)
    if low:
        x = _filter(x, "highpass", low)
    return _filter(x, "lowpass", high) if high else x


def _add(*parts: np.ndarray) -> np.ndarray:
    out = np.zeros(max(map(len, parts)))
    for p in parts:
        out[:len(p)] += p
    return out


def _at(length: int, events: list[tuple[int, np.ndarray]]) -> np.ndarray:
    out = np.zeros(max([length] + [i + len(x) for i, x in events]))
    for i, x in events:
        out[i:i + len(x)] += x
    return out


def _soft(x: np.ndarray, ms: float) -> np.ndarray:
    n = max(2, int(ms * SR / 1000))
    x = x.copy()
    x[:n] *= np.linspace(0, 1, n)
    return x


def _wander(rng: np.random.Generator, n: int, every_s: float, low: float, high: float) -> np.ndarray:
    k = max(2, int(n / SR / every_s) + 2)
    return np.interp(np.arange(n), np.linspace(0, n, k), rng.uniform(low, high, k))


# ----------------------------------------------------------------- sounds

def _step_clog(r, s):
    return _soft(_add(_modes(r, (118, 246, 431, 792, 1284, 2110), (.10, .07, .05, .03, .018, .01), (.8, 1, .8, .55, .35, .2), .45), .4 * _burst(r, .03, .005, 900, 7000)), .7)


def _step_shoe(r, s):
    heel = _add(_modes(r, (104, 198, 420, 870, 1650), (.05, .04, .02, .01, .006), (.7, .8, .7, .6, .4), .25), 1.3 * _burst(r, .05, .005, 900, 8000), .4 * _burst(r, .12, .03, 200, 1500))
    toe = _add(_modes(r, (240, 610), (.02, .01), (.4, .4), .12), .6 * _burst(r, .07, .014, 1400, 8500))
    return _at(0, [(0, _soft(heel, .4)), (int(r.uniform(.09, .13) * SR), .5 * toe)])


def _step_sock(r, s):
    n = int(.17 * SR)
    return _add(_filter(r.normal(0, 1, n) * np.hanning(n) ** 2, "lowpass", 480), _modes(r, (82, 131), (.05, .035), (.5, .3), .17))


def _step_gravel(r, s):
    n = int(.34 * SR)
    grains = [(int(r.beta(1.6, 2.4) * (n - 900)), _burst(r, .02, r.uniform(.001, .005), 1100, 9000) * r.uniform(.2, 1)) for _ in range(46)]
    return _add(_at(n, grains), .5 * _modes(r, (74, 120), (.05, .03), (1, .5), .2))


def _step_snow(r, s):
    n = int(.36 * SR)
    grains = [(int(r.beta(2, 2) * (n - 1400)), _burst(r, .028, r.uniform(.003, .009), 500, 3400) * r.uniform(.2, 1)) for _ in range(70)]
    return _soft(_at(n, grains), 12)


def _thud(r, s):
    return _soft(_add(_modes(r, (52, 74, 108, 161, 233), (.17, .13, .09, .06, .04), (1, .9, .55, .3, .16), .7), .5 * _burst(r, .12, .02, None, 340)), 3)


def _knock_wood(r, s):
    panel = _modes(r, (158, 243, 391, 587, 842, 1230, 1760), (.045, .05, .036, .026, .02, .012, .008), (.7, 1, .9, .7, .55, .4, .25), .3, .03)
    return _soft(_add(panel, 1.1 * _burst(r, .04, .0045, 700, 5200), .5 * _burst(r, .12, .025, 150, 1200)), .4)


def _knock_wall(r, s):
    return _soft(_add(_modes(r, (96, 187, 336, 612, 1040), (.07, .05, .035, .02, .012), (.9, 1, .7, .5, .3), .4), .55 * _burst(r, .05, .008, 500, 5200)), 1)


def _slam(r, s):
    air = _burst(r, .5, .075, 60, 900) * 1.5
    body = _add(_modes(r, (71, 118, 187, 296, 463, 720), (.16, .13, .09, .06, .04, .025), (1, 1, .8, .6, .4, .3), .8), 1.6 * _burst(r, .25, .022, 200, 7000), air)
    rattle = [(int((.05 + .045 * k + r.uniform(0, .015)) * SR), .5 * .6 ** k * _add(_burst(r, .03, .006, 1200, 6500), .4 * _modes(r, (940, 1610, 2480), (.02, .014, .01), (1, .7, .4), .1))) for k in range(4)]
    return _at(0, [(0, _soft(body, .6))] + rattle)


def _creak(r, s):
    n = int(max(.15, s) * SR)
    a, b = sorted(r.uniform(24, 64, 2))
    freq = np.linspace(a, b, n) if r.random() < .6 else np.linspace(b, a, n)
    freq = freq * (1 + .12 * _wander(r, n, .05, -1, 1))
    pulses = np.diff(np.floor(np.cumsum(freq) / SR), prepend=0) * r.uniform(.5, 1, n)
    x = sum(signal.lfilter(*signal.iirpeak(f, q, fs=SR), pulses) * g for f, q, g in ((430, 14, 1), (910, 18, .8), (1530, 22, .5), (2480, 20, .25)))
    return x * np.sqrt(np.hanning(n))


def _switch(r, s):
    down = _add(1.2 * _burst(r, .02, .0012, 1800, 12000), .5 * _modes(r, (1450, 2630, 4310, 6100), (.007, .006, .004, .003), (1, .9, .6, .4), .05), .4 * _modes(r, (260, 540), (.012, .008), (1, .6), .06))
    up = _add(_burst(r, .02, .0016, 1200, 9000), .5 * _modes(r, (1130, 2240, 3700), (.008, .006, .004), (1, .7, .5), .05))
    return _at(0, [(0, .8 * down), (int(r.uniform(.05, .075) * SR), up)])


def _tick(r, s):
    return _add(_modes(r, (2350, 3480, 5120), (.010, .007, .004), (1, .6, .4), .05), .4 * _burst(r, .01, .001, 2500))


def _keys(r, s):
    n, ev, t = int(max(.4, s) * SR), [], 0.0
    while t < n / SR - .1:                         # they fall against each other in little groups
        for _ in range(r.integers(2, 6)):
            hit = _modes(r, sorted(r.uniform(2900, 12500, 7)), r.uniform(.006, .032, 7), r.uniform(.2, 1, 7), .12)
            ev.append((int((t + r.uniform(0, .05)) * SR), _add(hit, 1.4 * _burst(r, .01, .0012, 3500)) * r.uniform(.15, 1)))
        t += r.uniform(.05, .16)
    return _at(n, ev)


def _coin(r, s):
    base, t, gap, ev = r.uniform(4300, 5200), 0.0, r.uniform(.17, .24), []
    for k in range(11):
        tone = _modes(r, (base, base * 1.34, base * 1.87, base * 2.41), (.05, .04, .025, .015), (1, .8, .6, .4), .25)
        ev.append((int(t * SR), _add(tone, .8 * _burst(r, .01, .0015, 2500), .35 * _modes(r, (310, 680), (.02, .012), (1, .6), .1)) * .78 ** k))
        t += gap
        gap *= .74
    return _at(0, ev)


def _bell(r, s):
    f = r.uniform(620, 760)
    return _modes(r, (f * .5, f, f * 1.19, f * 1.5, f * 2, f * 2.67, f * 3.9), (2.2, 1.7, 1.2, .9, .7, .4, .2), (.5, 1, .55, .45, .5, .3, .2), max(1.5, s), .002)


def _horn(r, s):
    """A ship's horn: two low reeds a third apart, with air in them."""
    n = int(max(1.2, s) * SR)
    t = np.arange(n) / SR
    f = r.uniform(104, 118) * (1 - .05 * np.exp(-t / .09)) * (1 + .002 * np.sin(2 * np.pi * 4.3 * t))
    phase = 2 * np.pi * np.cumsum(f) / SR
    x = sum(np.tanh(2.2 * np.sin(phase * k)) * g for k, g in ((1, 1), (1.26, .7)))
    x = _filter(x, "lowpass", 780) + .10 * _filter(r.normal(0, 1, n), "bandpass", (180, 1400))
    return x * np.clip(t / .14, 0, 1) ** 1.5 * np.clip((n / SR - t) / .35, 0, 1) ** 1.5


def _glass_clink(r, s):
    f = r.uniform(2050, 2400)
    return _modes(r, (f, f * 1.66, f * 2.37), (.16, .10, .05), (1, .6, .3), .7, .004)


def _glass_shiver(r, s):
    n = int(max(.4, s) * SR)
    t = np.arange(n) / SR
    f = r.uniform(2050, 2250)
    return (np.sin(2 * np.pi * f * t) * .6 + np.sin(2 * np.pi * f * 1.58 * t) * .35) * np.exp(-t / .22) * (.6 + .4 * np.sin(2 * np.pi * 31 * t))


def _glass_break(r, s):
    ev = [(0, 1.2 * _burst(r, .35, .016, 1500)), (0, .8 * _burst(r, .5, .06, 3200) * _wander(r, int(.5 * SR), .012, .1, 1)), (0, .5 * _modes(r, (190, 420, 890), (.03, .02, .012), (1, .6, .5), .2))]
    for _ in range(130):                           # the shards, and where they land
        t = r.exponential(.13)
        f = r.uniform(2100, 8200)
        ev.append((int(t * SR), _add(_modes(r, (f, f * r.uniform(1.2, 1.9)), r.uniform(.006, .06, 2), (1, .6), .25), .3 * _burst(r, .006, .0008, 3000, 9000)) * r.uniform(.05, .55) * math.exp(-t / .35)))
    return _at(0, ev)


def _drop(r, s):
    t = np.arange(int(.26 * SR)) / SR
    f = r.uniform(700, 860) + r.uniform(900, 1200) * np.clip(t / .035, 0, 1) ** 1.6
    return _add(np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / .038), .22 * _burst(r, .02, .003, 2500))


def _splash(r, s):
    n = int(max(.6, s) * SR)
    ev = [(0, _burst(r, .5, .11, 350, 6500)), (0, .7 * _burst(r, .3, .05, None, 420))]
    ev += [(int(min(.95, r.exponential(.22)) * (n - 13000)), _drop(r, 0) * r.uniform(.05, .35)) for _ in range(34)]
    return _soft(_at(n, ev), 6)


def _pour(r, s):
    n = int(max(.5, s) * SR)
    ev = []
    for _ in range(int(230 * n / SR)):             # a stream is many bubbles, each with its own note
        f, m = r.uniform(380, 2600), int(r.uniform(.006, .03) * SR)
        t = np.arange(m) / SR
        ev.append((int(r.uniform(0, 1) * max(1, n - m)), np.sin(2 * np.pi * f * t * (1 + 5 * t)) * np.hanning(m) * r.random() ** 2))
    hiss = _filter(_filter(r.normal(0, 1, n), "highpass", 1500), "lowpass", 7500) * _wander(r, n, .03, .3, 1)
    x = _at(n, ev)[:n] + .10 * hiss
    return x * np.minimum(1, np.minimum(np.arange(n) / (.08 * SR), (n - np.arange(n)) / (.12 * SR)))


def _crumbs(r, s):
    n = int(max(.4, s) * SR)
    return _at(n, [(int(r.beta(1.2, 2.6) * (n - 900)), _burst(r, .012, .0018, 2200) * r.uniform(.15, 1) ** 2) for _ in range(int(44 * n / SR))])


def _cloth(r, s):
    n = int(max(.25, s) * SR)
    env = np.interp(np.arange(n), np.linspace(0, n, 14), np.r_[0, r.uniform(.2, 1, 12), 0])
    return _filter(_filter(r.normal(0, 1, n), "highpass", 700), "lowpass", 4200) * env


def _paper(r, s):
    n = int(max(.3, s) * SR)
    ev = [(int(r.uniform(0, 1) * (n - 1500)), _burst(r, .03, r.uniform(.001, .006), 1500, 11000) * r.uniform(.1, 1) ** 2) for _ in range(int(120 * n / SR))]
    return _at(n, ev)


def _match(r, s):
    n = int(max(.9, s) * SR)
    t = np.arange(n) / SR
    grit = _filter(r.normal(0, 1, n), "bandpass", (1500, 10000)) * (r.random(n) < .3) * 1.6
    scrape = grit * np.interp(t, (0, .02, .13, .17), (0, .7, 1, 0))
    flare = _filter(r.normal(0, 1, n), "bandpass", (500, 9000)) * np.interp(t, (.12, .17, .32, .6, t[-1]), (0, 1, .6, .16, 0)) * _wander(r, n, .012, .4, 1)
    return scrape + flare + .4 * _fire(r, n / SR)[:n] * np.interp(t, (.3, .6, t[-1]), (0, 1, .3))


def _whoosh(r, s):
    n = int(max(.25, s) * SR)
    x, u = r.normal(0, 1, n), np.linspace(-1, 1, n)
    low, high = _filter(x, "bandpass", (180, 700)), _filter(x, "bandpass", (700, 3400))
    return (low * np.exp(-(u / .5) ** 2) + .8 * high * np.exp(-(u / .28) ** 2))


def _heart(r, s):
    beat = _soft(_modes(r, (44, 61, 88), (.09, .07, .04), (1, .8, .3), .35), 8)
    return _at(0, [(0, beat), (int(.29 * SR), .7 * _soft(_modes(r, (52, 71, 99), (.07, .05, .03), (1, .8, .3), .3), 6))])


def _thunder(r, s):
    n = int(max(3.0, s) * SR)
    t = np.arange(n) / SR
    roll = signal.filtfilt(*signal.butter(1, 5, fs=SR), _wander(r, n, .09, 0, 1) ** 2).clip(0) * np.interp(t, (0, .15, .8, t[-1]), (0, 1, .8, 0))
    low = _filter(r.normal(0, 1, n), "bandpass", (35, 160)) * 5 + _filter(r.normal(0, 1, n), "bandpass", (160, 700)) * 1.5
    crack = [(int(r.uniform(0, .35) * SR), _burst(r, .5, r.uniform(.03, .12), 120, 4500) * r.uniform(.3, 1)) for _ in range(9)]
    return _add(low * roll, _at(0, crack))


def _bird(r, s):
    ev, t = [], 0.0
    for _ in range(r.integers(3, 6)):
        n = int(r.uniform(.05, .11) * SR)
        u = np.linspace(0, 1, n)
        f = r.uniform(3100, 4200) + r.uniform(-1200, 1300) * u + 260 * np.sin(2 * np.pi * r.uniform(1, 3) * u)
        ev.append((int(t * SR), np.sin(2 * np.pi * np.cumsum(f) / SR) * np.hanning(n) * r.uniform(.5, 1)))
        t += n / SR + r.uniform(.03, .14)
    return _at(0, ev)


def _owl(r, s):
    ev = []
    for t, d, a in ((0, .22, .7), (.42, .16, .5), (.72, .62, 1)):
        n = int(d * SR)
        u = np.linspace(0, 1, n)
        f = r.uniform(385, 405) * (1 - .06 * u)
        ev.append((int(t * SR), (np.sin(2 * np.pi * np.cumsum(f) / SR) + .12 * np.sin(4 * np.pi * np.cumsum(f) / SR)) * np.sin(np.pi * u) ** .7 * a))
    return _at(0, ev)


# -------------------------------------------------------------- ambiences

def _room(r, s):
    n = int(s * SR)
    x = _filter(signal.lfilter([1], [1, -.995], r.normal(0, 1, n)), "highpass", 45)
    return x / (np.abs(x).max() + 1e-9) + .25 * _wind(r, s)


def _wind(r, s):
    n = int(s * SR)
    x = r.normal(0, 1, n)
    low, mid = _filter(x, "bandpass", (120, 420)), _filter(x, "bandpass", (420, 1100))
    gust = signal.filtfilt(*signal.butter(1, .8, fs=SR), _wander(r, n, 1.7, 0, 1)).clip(0)
    out = low * (.25 + gust) + .55 * mid * gust ** 2
    return out / (np.abs(out).max() + 1e-9)


def _rain(r, s):
    n = int(s * SR)
    wash = _filter(_filter(r.normal(0, 1, n), "highpass", 900), "lowpass", 8500) * .10
    drops = np.zeros(n)
    idx = r.integers(0, n, int(150 * s))
    drops[idx] = r.uniform(-1, 1, len(idx)) * r.random(len(idx)) ** 3
    out = wash + _filter(drops, "bandpass", (900, 6500)) * 5
    return out / (np.abs(out).max() + 1e-9)


def _sea(r, s):
    n = int(s * SR)
    t = np.arange(n) / SR
    wave = (.5 + .5 * np.sin(2 * np.pi * t / r.uniform(6.5, 8.5) + r.uniform(0, 6))) ** 2.2
    x = r.normal(0, 1, n)
    out = _filter(x, "lowpass", 500) * (.35 + wave) * 1.6 + _filter(x, "bandpass", (500, 5200)) * wave ** 1.5 * .7
    return out / (np.abs(out).max() + 1e-9)


def _fire(r, s):
    n = int(s * SR)
    ev = [(int(r.uniform(0, 1) * max(1, n - 1500)), _burst(r, .03, r.uniform(.0008, .005), 700, 9000) * r.random() ** 3) for _ in range(int(16 * s))]
    out = _at(n, ev)[:n] + .10 * _filter(r.normal(0, 1, n), "lowpass", 260) * _wander(r, n, .3, .5, 1) * 3
    return out / (np.abs(out).max() + 1e-9)


def _night(r, s):
    n = int(s * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    for f, rate, a in ((4300, 2.6, 1), (4750, 3.1, .5), (3900, 2.2, .35)):
        chirp = ((t * rate + r.random()) % 1 < .32) * (.5 + .5 * np.sin(2 * np.pi * r.uniform(38, 46) * t))
        out += a * np.sin(2 * np.pi * f * t) * signal.lfilter([.02], [1, -.98], chirp)
    return out / (np.abs(out).max() + 1e-9) + .15 * _wind(r, s)


def _city(r, s):
    n = int(s * SR)
    out = _filter(r.normal(0, 1, n), "lowpass", 190) * _wander(r, n, 2.5, .4, 1) * 3
    for _ in range(max(1, int(s / 6))):
        m = int(r.uniform(3, 5) * SR)
        i = int(r.uniform(0, 1) * max(1, n - m))
        x = _filter(r.normal(0, 1, m), "bandpass", (150, 900)) * np.hanning(m) ** 2
        out[i:i + m] += x[:n - i] * r.uniform(.5, 1)
    return out / (np.abs(out).max() + 1e-9)


def _forest(r, s):
    n = int(s * SR)
    ev = [(int(r.uniform(0, 1) * max(1, n - SR)), _filter(_bird(r, 0), "lowpass", 5200) * r.uniform(.08, .4)) for _ in range(max(2, int(s / 1.8)))]
    leaves = _filter(r.normal(0, 1, n), "bandpass", (1400, 6500)) * _wander(r, n, 1.3, .05, .5) * .12
    return _at(n, ev)[:n] + leaves + .3 * _wind(r, s)


# ---------------------------------------------------------------- catalogue

@dataclass(frozen=True)
class Sound:
    es: str
    en: str
    make: Callable[[np.random.Generator, float], np.ndarray]
    words: str                      # what a script calls it, in Spanish and English
    seconds: float = 0.0            # the length it takes when none is given (0: its own)
    db: float = -8.0                # its level in a mix when the cue gives none
    bed: bool = False


KIT: dict[str, Sound] = {
    "step_clog": Sound("Zueco en madera", "Clog on wood", _step_clog, "zueco zuecos tacon clog clogs heel", db=-10),
    "step_shoe": Sound("Paso con zapato", "Shoe step", _step_shoe, "paso pasos pisada pisadas zapato bota camina footstep footsteps step steps shoe boot walk", db=-12),
    "step_sock": Sound("Paso en calcetines", "Socked step", _step_sock, "puntillas calcetines descalzo tiptoe socks barefoot", db=-19),
    "step_gravel": Sound("Paso en grava", "Step on gravel", _step_gravel, "grava gravilla tierra arena gravel dirt sand", db=-13),
    "step_snow": Sound("Paso en nieve", "Step in snow", _step_snow, "nieve snow", db=-14),
    "thud": Sound("Golpe sordo", "Thud", _thud, "golpe sordo pisoton retumba cae caida thud stomp boom fall falls bump", db=-4),
    "knock_wood": Sound("Golpe en madera", "Knock on wood", _knock_wood, "llama toca puerta nudillos madera mesa knock knocks wood door table", db=-7),
    "knock_wall": Sound("Golpe en la pared o el techo", "Knock on a wall or ceiling", _knock_wall, "pared techo yeso escoba palo wall ceiling plaster broom", db=-5),
    "slam": Sound("Portazo", "Door slam", _slam, "portazo cierra slam slams shut", db=-4),
    "creak": Sound("Crujido", "Creak", _creak, "cruje crujido chirria chirrido bisagra tarima creak creaks hinge floorboard", .5, db=-22),
    "switch": Sound("Interruptor", "Switch", _switch, "interruptor clic click boton enciende apaga luz cordon switch button light lamp", db=-10),
    "tick": Sound("Tictac", "Clock tick", _tick, "reloj tictac segundero clock tick ticking watch", db=-20),
    "keys": Sound("Llaves", "Keys", _keys, "llaves llavero keys keyring jingle", .7, db=-18),
    "coin": Sound("Moneda que cae", "Coin drop", _coin, "moneda monedas coin coins", db=-15),
    "bell": Sound("Campana", "Bell", _bell, "campana timbre campanilla bell doorbell chime", 2.5, db=-13),
    "horn": Sound("Sirena de barco", "Ship's horn", _horn, "sirena barco bocina pita vapor puerto horn foghorn ship boat", 2.2, db=-12),
    "glass_clink": Sound("Tintineo de vaso", "Glass clink", _glass_clink, "tintineo brindis copa clink toast tip", db=-17),
    "glass_shiver": Sound("Vaso que tiembla", "Glass trembling", _glass_shiver, "tiembla vibra temblor shiver tremble rattle", 1.0, db=-22),
    "glass_break": Sound("Cristal roto", "Glass breaking", _glass_break, "rompe rompen romperse roto anicos cristal cristales vaso break breaks breaking broken shatter shatters smash glass", db=-8),
    "drop": Sound("Gota", "Water drop", _drop, "gota gotas gotea drop drops drip drips", db=-11),
    "splash": Sound("Chapuzón", "Splash", _splash, "ola wave chapuzon salpica charco splash puddle dive", .9, db=-10),
    "pour": Sound("Agua que se sirve", "Water pouring", _pour, "sirve vierte grifo agua pour pours pouring tap water", 1.5, db=-18),
    "crumbs": Sound("Arenilla que cae", "Crumbs falling", _crumbs, "arenilla polvo migas escombro crumbs dust grit debris", 1.1, db=-26),
    "cloth": Sound("Roce de tela", "Cloth rustle", _cloth, "tela manta ropa sabana roce cloth blanket clothes sheet rustle", .6, db=-30),
    "paper": Sound("Papel", "Paper", _paper, "papel carta pagina periodico paper letter page newspaper", .7, db=-22),
    "match": Sound("Cerilla", "Match", _match, "cerilla fosforo mechero match lighter", 1.0, db=-18),
    "whoosh": Sound("Ráfaga", "Whoosh", _whoosh, "rafaga zumbido vuela pasa whoosh swish swoosh flies", .5, db=-16),
    "heart": Sound("Latido", "Heartbeat", _heart, "latido corazon heartbeat heart", db=-10),
    "thunder": Sound("Trueno", "Thunder", _thunder, "trueno truena relampago thunder lightning", 4.0, db=-6),
    "bird": Sound("Pájaro", "Bird", _bird, "pajaro pajaros gorrion trino bird birds chirp tweet", db=-20),
    "owl": Sound("Búho", "Owl", _owl, "buho lechuza owl hoot", db=-17),
    "room": Sound("Silencio de cuarto", "Room tone", _room, "cuarto habitacion interior silencio room indoor silence", db=-34, bed=True),
    "wind": Sound("Viento", "Wind", _wind, "viento ventisca wind breeze blizzard", db=-24, bed=True),
    "rain": Sound("Lluvia", "Rain", _rain, "lluvia llueve rain raining", db=-24, bed=True),
    "sea": Sound("Mar", "Sea", _sea, "mar olas playa sea waves ocean beach", db=-22, bed=True),
    "fire": Sound("Fuego", "Fire", _fire, "fuego hoguera chimenea lumbre fire fireplace campfire", db=-20, bed=True),
    "night": Sound("Noche con grillos", "Night with crickets", _night, "grillos noche crickets night", db=-32, bed=True),
    "city": Sound("Ciudad a lo lejos", "Distant city", _city, "ciudad trafico calle city traffic street", db=-28, bed=True),
    "forest": Sound("Bosque", "Forest", _forest, "bosque arboles hojas forest trees leaves woods", db=-28, bed=True),
}
EFFECTS = tuple(k for k, s in KIT.items() if not s.bed)
BEDS = tuple(k for k, s in KIT.items() if s.bed)

# where a sound comes from: the highest frequency that gets through, its level and how much of the room it brings
PLACES: dict[str, dict[str, Any]] = {
    "here": {"es": "Aquí", "en": "Here", "cut": None, "db": 0.0, "room": .28},
    "above": {"es": "En el piso de arriba", "en": "On the floor above", "cut": 620, "db": 2.0, "room": .5},
    "below": {"es": "En el piso de abajo", "en": "On the floor below", "cut": 520, "db": 1.0, "room": .45},
    "behind": {"es": "Al otro lado de la pared", "en": "Behind the wall", "cut": 900, "db": -2.0, "room": .4},
    "far": {"es": "Lejos", "en": "Far away", "cut": 1800, "db": -8.0, "room": 1.4},
}


def catalog(lang: str = "es") -> dict[str, Any]:
    name = "en" if lang == "en" else "es"
    return {"effects": [{"id": k, "name": getattr(KIT[k], name), "seconds": KIT[k].seconds or None, "db": KIT[k].db} for k in EFFECTS],
            "ambiences": [{"id": k, "name": getattr(KIT[k], name)} for k in BEDS],
            "places": [{"id": k, "name": v[name]} for k, v in PLACES.items()]}


def _words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", str(text or "").lower())
    return re.findall(r"[a-z]+", "".join(c for c in plain if not unicodedata.combining(c)))


@lru_cache(maxsize=1)
def _index() -> dict[str, dict[str, float]]:
    table: dict[str, dict[str, float]] = {}
    for sid, s in KIT.items():
        for i, w in enumerate(_words(s.words)):
            table.setdefault(w, {})[sid] = 1.0 + .001 * (len(KIT) - i)
        for w in _words(f"{s.es} {s.en}"):
            if len(w) > 3:
                table.setdefault(w, {}).setdefault(sid, .6)
    return table


def find(text: str, beds: bool = False) -> Optional[str]:
    """The sound a script names in its own words ("un golpe en el techo", "glass shatters"), or None."""
    said = str(text or "").strip().lower().replace("-", "_").replace(" ", "_")
    pool = BEDS if beds else EFFECTS
    if said in pool:
        return said
    score: dict[str, float] = {}
    table = _index()
    for w in _words(text):
        for form in (w, w[:-1] if w.endswith("s") else w):
            hits = table.get(form)
            if hits:
                for sid, v in hits.items():
                    if sid in pool:
                        score[sid] = score.get(sid, 0) + v / len([k for k in hits if k in pool])
                break
    return max(score, key=lambda k: score[k]) if score else None


def place_in(text: str) -> str:
    """Where a cue written in words comes from ("arriba", "from below", "a lo lejos")."""
    said = " ".join(_words(text))
    for name, pattern in (("above", r"\b(arriba|encima|above|upstairs|overhead)\b"), ("below", r"\b(abajo|debajo|below|downstairs|under)\b"),
                          ("behind", r"\b(vecino|al otro lado|tras la pared|behind|next door|other side)\b"), ("far", r"\b(lejos|lejano|lejana|distancia|far|distant|away)\b")):
        if re.search(pattern, said):
            return name
    return "here"


# --------------------------------------------------------------- rendering

def render(sound: str, seconds: Optional[float] = None, seed: int = 0, place: str = "here") -> np.ndarray:
    """One sound, mono, its peak at 1 (a sound through a wall keeps what the wall takes)."""
    if sound not in KIT:
        raise SoundKitError("unknown_sound", f"no sound '{sound}'; there are {', '.join(KIT)}")
    if place not in PLACES:
        raise SoundKitError("bad_place", f"place is one of {', '.join(PLACES)}")
    s = KIT[sound]
    length = float(seconds or s.seconds or (10.0 if s.bed else 1.0))
    if not 0 < length <= MAX_SECONDS:
        raise SoundKitError("bad_seconds", f"seconds goes from 0 to {MAX_SECONDS:g}")
    x = np.asarray(s.make(np.random.default_rng([seed, *sound.encode()]), length), dtype=np.float64)
    x = x / (np.abs(x).max() + 1e-12)
    cut = PLACES[place]["cut"]
    if cut:
        x = _filter(x, "lowpass", cut, 3)
        x = x / (np.abs(x).max() + 1e-12)
    n = min(len(x), int(.004 * SR))
    x[-n:] *= np.linspace(1, 0, n)
    return x


def clean_cues(raw: Any, where: str = "sounds", seconds: Optional[float] = None) -> list[dict[str, Any]]:
    """A list of cues, checked: [{sound, at, db?, pan?, place?, seconds?, seed?}] or words ("three knocks above")."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise SoundKitError("bad_sounds", f"{where} must be a list")
    out = []
    for i, cue in enumerate(raw[:60]):
        if isinstance(cue, str):
            cue = {"sound": cue}
        if not isinstance(cue, dict):
            raise SoundKitError("bad_sounds", f"{where}[{i}] must be an object or the name of a sound")
        said = str(cue.get("sound") or cue.get("what") or cue.get("id") or "")
        sid = find(said)
        if sid is None:
            raise SoundKitError("unknown_sound", f"{where}[{i}]: no sound for '{said}'; there are {', '.join(EFFECTS)}")
        place = str(cue.get("place") or place_in(said))
        if place not in PLACES:
            raise SoundKitError("bad_place", f"{where}[{i}].place is one of {', '.join(PLACES)}")
        item: dict[str, Any] = {"sound": sid, "at": _number(cue.get("at", cue.get("at_s", 0)), f"{where}[{i}].at", 0, seconds or MAX_SECONDS), "place": place}
        for key, lo, hi in (("db", -60, 6), ("pan", -1, 1), ("seconds", .05, 60)):
            if cue.get(key) is not None:
                item[key] = _number(cue[key], f"{where}[{i}].{key}", lo, hi)
        if cue.get("seed") is not None:
            item["seed"] = int(_number(cue["seed"], f"{where}[{i}].seed", 0, 2 ** 31))
        out.append(item)
    return sorted(out, key=lambda c: c["at"])


def _number(value: Any, where: str, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
        raise SoundKitError("bad_sounds", f"{where} is a number from {low:g} to {high:g}")
    return round(float(value), 4)


def _room_answer(rng: np.random.Generator) -> np.ndarray:
    n = int(.9 * SR)
    ir = rng.normal(0, 1, (n, 2)) * np.exp(-np.arange(n) / SR / .15)[:, None]
    ir = _filter(ir.T, "lowpass", 2600).T
    ir[:int(.006 * SR)] = 0
    return ir / np.sqrt((ir ** 2).sum(0))


def mix(cues: list[dict[str, Any]], seconds: float, ambience: Optional[str] = None, ambience_db: Optional[float] = None,
        music: Optional[np.ndarray] = None, music_db: float = -16.0, hush: Optional[list[tuple[float, float]]] = None, seed: int = 0) -> np.ndarray:
    """The whole track, (n, 2) at 48 kHz with its peak at -1.5 dBFS. `music` is (m, 2) at 48 kHz. `hush` lists stretches
    [from, to] where the ambience and the music go down: silence after a blow is part of the sound."""
    if not 0 < seconds <= MAX_SECONDS:
        raise SoundKitError("bad_seconds", f"a track goes from 0 to {MAX_SECONDS:g} seconds")
    n = int(seconds * SR)
    dry, wet = np.zeros((n, 2)), np.zeros((n, 2))
    for k, cue in enumerate(cues):
        place = PLACES[cue.get("place", "here")]
        x = render(cue["sound"], cue.get("seconds"), int(cue.get("seed", seed * 1000 + k)), cue.get("place", "here"))
        i = int(cue["at"] * SR)
        if i >= n:
            continue
        x = x[:n - i] * 10 ** ((cue.get("db", KIT[cue["sound"]].db) + place["db"]) / 20)
        side = (cue.get("pan", 0.0) + 1) * np.pi / 4
        st = np.stack([x * math.cos(side), x * math.sin(side)], axis=1) * math.sqrt(2)
        dry[i:i + len(x)] += st
        wet[i:i + len(x)] += st * place["room"]
    rng = np.random.default_rng(seed + 17)
    level = np.ones(n)
    for a, b in hush or []:
        level[int(max(0, a) * SR):int(max(0, b) * SR)] = .12
    if hush:
        w = int(.06 * SR)
        level = np.convolve(np.pad(level, w, mode="edge"), np.hanning(2 * w + 1) / np.hanning(2 * w + 1).sum(), "same")[w:-w]
    out = dry
    if cues:
        ir = _room_answer(rng)
        out = out + .8 * np.stack([signal.fftconvolve(wet[:, c], ir[:, c])[:n] for c in (0, 1)], axis=1)
    if ambience:
        if ambience not in BEDS:
            raise SoundKitError("bad_ambience", f"ambience is one of {', '.join(BEDS)}")
        gain = 10 ** ((KIT[ambience].db if ambience_db is None else ambience_db) / 20)
        bed = np.stack([render(ambience, seconds, seed + c)[:n] for c in (0, 1)], axis=1)
        edge = np.minimum(1, np.minimum(np.arange(n), n - np.arange(n)) / (.4 * SR))
        out = out + bed * (gain * level * edge)[:, None]
    if music is not None and len(music):
        loops = -(-n // len(music))
        track = np.tile(music, (loops, 1))[:n]
        edge = np.minimum(1, np.minimum(np.arange(n) / (1.0 * SR), (n - np.arange(n)) / (1.5 * SR)))
        out = out + track * (10 ** (music_db / 20) * level * edge)[:, None]
    peak = np.abs(out).max()
    if peak < 1e-6:
        return out
    window = np.hanning(int(.24 * SR))
    env = np.sqrt(signal.fftconvolve((out ** 2).mean(axis=1), window / window.sum(), "same").clip(1e-14))
    lift = np.clip((-19 - 20 * np.log10(env / peak + 1e-9)) * .36, 0, 11)
    out = out * 10 ** (lift / 20)[:, None]
    out = np.tanh(out / np.abs(out).max() * 1.25)
    return out / np.abs(out).max() * 10 ** (-1.5 / 20)


def wav_bytes(x: np.ndarray, rate: int = SR) -> bytes:
    import io
    import wave

    data = (np.clip(x, -1, 1) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setnchannels(1 if data.ndim == 1 else data.shape[1])
        f.setsampwidth(2)
        f.setframerate(rate)
        f.writeframes(data.tobytes())
    return buf.getvalue()
