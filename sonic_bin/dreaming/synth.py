"""Temporary instruments for Dreaming Ears: a dream that brings its own way of making sound.

The other dreams are built from the ambient world's four organisms and their settings. A synth dream
needs none of that: a seed and a small spec are enough. Each voice is

    source (how it is excited)  ->  body (what it is pushed through, in order)  ->  time (when it sounds)

and the voices meet in one room (or none: dry). Most numbers may be a glide, [start, end], which moves
over the clip (exponential when both ends are positive); the ones that take a single number are refused
(a modes body rings at the start of its hz glide).
The spec is checked before anything renders (validate), and the same spec and seed always give the same sound.

    {"kind": "synth", "seed": 7, "seconds": 16,
     "voices": [{"source": {"type": "impulse", "hardness_ms": 0.1},
                 "body":   [{"type": "modes", "hz": 520, "ratios": "bar", "decay_s": 1.5}],
                 "time":   {"type": "punctuate", "count": 3},
                 "gain_db": 0, "pan": -0.3}],
     "space": {"t60": 0}}

Sources: impulse, noise, scrape, osc, chaos, dust.
Bodies:  modes (tuned resonators), string (a plucked or bowed waveguide), echo, filter, fold, crush,
         ring, granulate (a cloud of grains, stereo), freeze (paulstretch, stereo).
Time:    single, held, pattern (a clock that breaks as it goes), scatter, punctuate (silence and a few
         precise events), swarm, bounce (a dropped object).
Reused from the repo: dsp.reverb.FDNReverb (the room), dsp.paulstretch (freeze), dsp.oscillators.pan_gains;
the render is then made safe by tools.safe_render, like every other render.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal

SR = 48000
MAX_SECONDS = 90.0
MAX_VOICES = 6
TOP_HZ = 9000.0                 # the master lowpass: nothing piercing (Ben finds sharp highs annoying)
MAX_EVENTS = 6000               # per voice

RATIOS = {                       # a resonating body's modes, as multiples of its lowest
    "harmonic": (1, 2, 3, 4, 5, 6, 7, 8),
    "bar": (1.0, 2.756, 5.404, 8.933, 13.34, 18.64),               # a free metal or wooden bar
    "membrane": (1.0, 1.594, 2.136, 2.296, 2.653, 2.918, 3.156, 3.501),   # a struck skin
    "bell": (0.5, 1.0, 1.183, 1.506, 2.0, 2.514, 2.662, 3.011),
    "glass": (1.0, 2.32, 4.25, 6.63, 9.38),                        # a wine glass, roughly
    "odd": (1, 3, 5, 7, 9, 11),                                    # a closed pipe
}
WAVES = ("sine", "saw", "square", "triangle")
VOWELS = {"a": ((800, 1.0), (1150, 0.5), (2900, 0.25)), "e": ((400, 1.0), (1600, 0.35), (2700, 0.2)),
          "i": ((250, 1.0), (1750, 0.12), (2600, 0.1)), "o": ((450, 1.0), (800, 0.3), (2830, 0.1)),
          "u": ((325, 1.0), (700, 0.12), (2530, 0.05))}       # (formant Hz, level): a mouth, roughly
COLORS = ("white", "pink", "brown")

# every stage's settings: name -> (low, high) for numbers (a glide's both ends), or a tuple of choices
_N = float
SOURCES = {
    "impulse": {"hardness_ms": (0.02, 20.0)},
    "noise": {"color": COLORS, "attack_s": (0.0, 60.0), "release_s": (0.0, 60.0)},
    "scrape": {"grit_hz": (2.0, 800.0), "color": COLORS, "attack_s": (0.0, 60.0), "release_s": (0.0, 60.0)},
    "osc": {"wave": WAVES, "hz": (15.0, 6000.0), "chord": "ratios", "detune_cents": (0.0, 100.0),
            "fm_ratio": (0.01, 16.0), "fm_index": (0.0, 40.0), "attack_s": (0.0, 60.0), "release_s": (0.0, 60.0)},
    "chaos": {"r": (2.8, 4.0), "rate_hz": (20.0, 12000.0), "smooth": (0.0, 1.0),
              "attack_s": (0.0, 60.0), "release_s": (0.0, 60.0)},
    "dust": {"per_s": (0.1, 3000.0), "attack_s": (0.0, 60.0), "release_s": (0.0, 60.0)},
}
BODIES = {
    "modes": {"hz": (20.0, 8000.0), "ratios": tuple(RATIOS) + ("random",), "count": (1, 12), "decay_s": (0.005, 30.0),
              "tilt": (0.0, 3.0), "spread_cents": (0.0, 300.0), "mix": (0.0, 1.0)},
    "string": {"hz": (20.0, 4000.0), "feedback": (0.5, 0.9999), "bright": (0.0, 1.0), "mix": (0.0, 1.0)},
    "echo": {"ms": (5.0, 3000.0), "feedback": (0.0, 0.97), "lp_hz": (200.0, 12000.0), "mix": (0.0, 1.0)},
    "filter": {"mode": ("lp", "hp", "bp"), "hz": (20.0, 12000.0), "q": (0.3, 40.0)},
    "fold": {"drive": (0.5, 30.0), "mix": (0.0, 1.0)},
    "crush": {"bits": (1.0, 16.0), "rate_hz": (20.0, 48000.0), "mix": (0.0, 1.0)},
    "ring": {"hz": (0.1, 4000.0), "mix": (0.0, 1.0)},
    "granulate": {"grain_ms": (2.0, 800.0), "per_s": (1.0, 2000.0), "reach_s": (0.0, 30.0),
                  "pitch_st": (0.0, 24.0), "reverse": (0.0, 1.0), "width": (0.0, 1.0), "mix": (0.0, 1.0)},
    "freeze": {"factor": (1.5, 200.0), "window_s": (0.05, 2.0), "mix": (0.0, 1.0)},
    "howl": {"ms": (1.0, 500.0), "gain": (0.3, 1.6), "lp_hz": (200.0, 9000.0), "mix": (0.0, 1.0)},
    "formant": {"vowel_from": tuple(VOWELS), "vowel_to": tuple(VOWELS), "q": (2.0, 40.0), "shift": (0.5, 2.0),
                "mix": (0.0, 1.0)},
}
TIMES = {
    "single": {"at": (0.0, MAX_SECONDS), "dur": (0.001, MAX_SECONDS)},
    "held": {"at": (0.0, MAX_SECONDS), "dur": (0.01, MAX_SECONDS)},
    "pattern": {"period_s": (0.002, 20.0), "jitter": (0.0, 0.5), "break": (0.0, 1.0), "accent": (0, 16),
                "dur": (0.001, 20.0), "start": (0.0, MAX_SECONDS), "stop": (0.0, MAX_SECONDS)},
    "scatter": {"per_s": (0.0, 400.0), "dur": (0.001, 20.0), "start": (0.0, MAX_SECONDS), "stop": (0.0, MAX_SECONDS)},
    "punctuate": {"count": (1, 12), "dur": (0.001, 20.0), "gap_s": (0.2, 30.0)},
    "swarm": {"per_s": (5.0, 3000.0), "dur": (0.001, 2.0), "start": (0.0, MAX_SECONDS), "stop": (0.0, MAX_SECONDS)},
    "bounce": {"at": (0.0, MAX_SECONDS), "first_gap_s": (0.02, 5.0), "ratio": (0.3, 0.97), "count": (2, 80),
               "dur": (0.001, 5.0)},
}
VOICE = {"gain_db": (-40.0, 12.0), "pan": (-1.0, 1.0), "pitch_st": (0.0, 24.0), "vel": (0.0, 1.0),
         "life": "span", "level_db": (-60.0, 12.0), "scatter_pan": (0.0, 1.0),
         "notes": "notes", "mutate": (0.0, 1.0), "twin": (0.0, 1.0)}
SPACE = {"t60": (0.0, 16.0), "mix": (0.0, 1.0), "damp_hz": (300.0, 16000.0), "top_hz": (500.0, 12000.0)}
INT_KEYS = {"count", "accent"}
# settings the renderers read as one number (float() on them, or only their start): a glide is refused here
NO_GLIDE = {"attack_s", "release_s", "hardness_ms", "detune_cents", "smooth", "decay_s", "tilt", "spread_cents",
            "mix", "feedback", "bright", "lp_hz", "q", "bits", "reach_s", "pitch_st", "reverse", "width", "window_s",
            "shift", "at", "dur", "jitter", "break", "start", "stop", "gap_s", "first_gap_s", "ratio",
            "gain_db", "vel", "scatter_pan", "twin", "mutate", "t60", "damp_hz", "top_hz"}


class SpecError(ValueError):
    """A synth spec that can't be rendered: says what and where."""


# ---------- checking ----------

def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _check_params(where: str, got: dict, allowed: dict, errs: list):
    for k, v in got.items():
        if k == "type":
            continue
        if k not in allowed:
            errs.append(f"{where}: unknown setting {k!r} (has: {', '.join(allowed)})")
            continue
        if isinstance(v, list) and k in NO_GLIDE:
            errs.append(f"{where}.{k}: a single number, not a glide")
            continue
        rule = allowed[k]
        if rule == "notes":
            if not (isinstance(v, list) and 1 <= len(v) <= 12 and all(_num(x) and -36 <= x <= 36 for x in v)):
                errs.append(f"{where}.{k}: a list of 1-12 semitone steps between -36 and 36")
        elif rule == "ratios":
            if not (isinstance(v, list) and 1 <= len(v) <= 8 and all(_num(x) and 0.1 <= x <= 16 for x in v)):
                errs.append(f"{where}.{k}: a list of 1-8 frequency ratios between 0.1 and 16")
        elif rule == "span":
            if not (isinstance(v, list) and len(v) == 2 and all(_num(x) and 0 <= x <= MAX_SECONDS for x in v) and v[0] < v[1]):
                errs.append(f"{where}.{k}: [start_s, end_s] with start < end")
        elif isinstance(rule, tuple) and rule and isinstance(rule[0], str):
            if v not in rule:
                errs.append(f"{where}.{k}: {v!r} is not one of {', '.join(rule)}")
        else:
            lo, hi = rule
            vals = v if isinstance(v, list) else [v]
            if isinstance(v, list) and len(v) != 2:
                errs.append(f"{where}.{k}: a glide is [start, end]")
                continue
            for x in vals:
                if not _num(x) or not lo <= x <= hi:
                    errs.append(f"{where}.{k}: {x!r} outside {lo}..{hi}")
            if k in INT_KEYS and isinstance(v, list):
                errs.append(f"{where}.{k}: a whole number, not a glide")


def validate(spec: dict) -> dict:
    """The spec, checked (raises SpecError listing every problem). Nothing renders before this passes."""
    errs: list[str] = []
    if not isinstance(spec, dict) or spec.get("kind") != "synth":
        raise SpecError('a synth spec is a dict with "kind": "synth"')
    for k in spec:
        if k not in ("kind", "seed", "seconds", "voices", "space", "label", "mechanism", "notes"):
            errs.append(f"spec: unknown key {k!r}")
    if not (isinstance(spec.get("seed"), int) and not isinstance(spec.get("seed"), bool)):
        errs.append("spec.seed: a whole number")
    secs = spec.get("seconds", 16)
    if not _num(secs) or not 1.0 <= secs <= MAX_SECONDS:
        errs.append(f"spec.seconds: 1..{MAX_SECONDS:g}")
    voices = spec.get("voices")
    if not isinstance(voices, list) or not 1 <= len(voices) <= MAX_VOICES:
        errs.append(f"spec.voices: a list of 1-{MAX_VOICES} voices")
        voices = []
    for i, v in enumerate(voices):
        w = f"voice {i}"
        if not isinstance(v, dict):
            errs.append(f"{w}: a dict")
            continue
        for k in v:
            if k not in ("source", "body", "time", *VOICE):
                errs.append(f"{w}: unknown key {k!r}")
        src = v.get("source") or {}
        if src.get("type") not in SOURCES:
            errs.append(f"{w}.source.type: one of {', '.join(SOURCES)}")
        else:
            _check_params(f"{w}.source", src, SOURCES[src["type"]], errs)
        body = v.get("body", [])
        if not isinstance(body, list) or len(body) > 8:
            errs.append(f"{w}.body: a list of at most 8 stages")
            body = []
        for j, b in enumerate(body):
            if not isinstance(b, dict) or b.get("type") not in BODIES:
                errs.append(f"{w}.body[{j}].type: one of {', '.join(BODIES)}")
            else:
                _check_params(f"{w}.body[{j}]", b, BODIES[b["type"]], errs)
        t = v.get("time") or {}
        if t.get("type") not in TIMES:
            errs.append(f"{w}.time.type: one of {', '.join(TIMES)}")
        else:
            _check_params(f"{w}.time", t, TIMES[t["type"]], errs)
        _check_params(w, {k: x for k, x in v.items() if k in VOICE}, VOICE, errs)
    sp = spec.get("space", {})
    if not isinstance(sp, dict):
        errs.append("spec.space: a dict")
    else:
        _check_params("space", sp, SPACE, errs)
    if errs:
        raise SpecError("; ".join(errs))
    return spec


# ---------- glides ----------

def glide(p, n: int) -> np.ndarray:
    """A setting over n samples: a constant, or [start, end] (exponential when both ends are positive)."""
    if isinstance(p, list):
        a, b = float(p[0]), float(p[1])
        if a > 0 and b > 0:
            return np.exp(np.linspace(math.log(a), math.log(b), n))
        return np.linspace(a, b, n)
    return np.full(n, float(p))


def at(p, frac: float) -> float:
    """A setting's value at a fraction of the clip (0 = start, 1 = end)."""
    if isinstance(p, list):
        a, b = float(p[0]), float(p[1])
        f = min(max(frac, 0.0), 1.0)
        return a * (b / a) ** f if a > 0 and b > 0 else a + (b - a) * f
    return float(p)


# ---------- time: when a voice sounds ----------

def events(t: dict, seconds: float, rng: np.random.Generator) -> list[tuple[float, float, float]]:
    """(start s, velocity 0-1, length s) for each event of a voice."""
    kind = t["type"]
    T = seconds
    out: list[tuple[float, float, float]] = []
    if kind == "single":
        out = [(float(t.get("at", 0.5)), 1.0, float(t.get("dur", 1.0)))]
    elif kind == "held":
        a = float(t.get("at", 0.0))
        out = [(a, 1.0, float(t.get("dur", T - a)))]
    elif kind == "pattern":
        start, stop = float(t.get("start", 0.0)), float(t.get("stop", T))
        brk, jit, acc = float(t.get("break", 0.0)), float(t.get("jitter", 0.0)), int(t.get("accent", 0))
        period = t.get("period_s", 0.5)
        scale, x, k = 1.0, start, 0
        while x < stop and len(out) < MAX_EVENTS:
            frac = (x - start) / max(stop - start, 1e-9)
            p = at(period, frac / 1.0) * scale
            b = brk * frac                                  # the pattern starts whole and breaks as it goes
            r = rng.random()
            vel = 1.0 if (acc and k % acc == 0) else (0.55 if acc else 0.85)
            if r < b * 0.35:
                pass                                        # a missing hit
            elif r < b * 0.55:
                out.append((x, vel, float(t.get("dur", 0.1))))
                out.append((x + p / 2, vel * 0.7, float(t.get("dur", 0.1))))   # a doubled one
            else:
                out.append((x + rng.normal(0, jit * p), vel, float(t.get("dur", 0.1))))
            if rng.random() < b * 0.08:                     # now and then the clock itself slips
                scale *= rng.choice([2 / 3, 3 / 4, 4 / 3, 3 / 2])
            if rng.random() < b * 0.05:
                x += p * rng.uniform(0.2, 0.8)              # or the phase jumps
            x += p
            k += 1
    elif kind in ("scatter", "swarm"):
        start, stop = float(t.get("start", 0.0)), float(t.get("stop", T))
        rate = t.get("per_s", 1.0)
        top = max(at(rate, 0.0), at(rate, 1.0), 1e-6)
        x = start
        while len(out) < MAX_EVENTS:
            x += rng.exponential(1.0 / top)
            if x >= stop:
                break
            if rng.random() < at(rate, (x - start) / max(stop - start, 1e-9)) / top:     # thinning: a density curve
                out.append((x, float(rng.uniform(0.3, 1.0)), float(t.get("dur", 0.05))))
    elif kind == "punctuate":
        n = int(t.get("count", 3))
        gap = float(t.get("gap_s", 2.0))
        first = min(0.6, T / 4)
        span = max(T - 1.0, first + (T - first) / 2)        # a short clip: the window stays open, with room for the hits
        for _ in range(200):                                # irregular times, never closer than the gap
            xs = np.sort(rng.uniform(first, span, n))
            if n == 1 or np.diff(xs).min() >= min(gap, (span - first) / (n + 1)):
                break
        out = [(float(x), 1.0, float(t.get("dur", 0.05))) for x in xs]
    elif kind == "bounce":
        x, g, v = float(t.get("at", 0.5)), float(t.get("first_gap_s", 0.6)), 1.0
        for _ in range(int(t.get("count", 12))):
            out.append((x, v, float(t.get("dur", 0.05))))
            x += g
            g *= float(t.get("ratio", 0.75))
            v *= 0.82
    return [(s, v, d) for s, v, d in out if 0.0 <= s < T]


# ---------- sources: what excites a voice ----------

def _colored(color: str, n: int, rng: np.random.Generator) -> np.ndarray:
    w = rng.standard_normal(n)
    if color == "white":
        return w
    f = np.fft.rfftfreq(n, 1.0 / SR)
    f[0] = f[1] if n > 1 else 1.0
    tilt = f ** (-0.5 if color == "pink" else -1.0)
    x = np.fft.irfft(np.fft.rfft(w) * tilt, n)
    return x / (np.std(x) + 1e-12)


def _env(n: int, attack_s: float, release_s: float) -> np.ndarray:
    e = np.ones(n)
    a, r = min(int(attack_s * SR), n), min(int(release_s * SR), n)
    if a > 0:
        e[:a] *= np.linspace(0, 1, a) ** 2
    if r > 0:
        e[n - r:] *= np.linspace(1, 0, r) ** 2
    return e


def _band_wave(wave: str, phase: np.ndarray, top_harm: int) -> np.ndarray:
    """A band-limited wave from its harmonics (phase in radians)."""
    if wave == "sine" or top_harm < 2:
        return np.sin(phase)
    y = np.zeros_like(phase)
    for h in range(1, top_harm + 1):
        if wave == "saw":
            y += np.sin(h * phase) / h
        elif wave == "square" and h % 2:
            y += np.sin(h * phase) / h
        elif wave == "triangle" and h % 2:
            y += ((-1) ** ((h - 1) // 2)) * np.sin(h * phase) / (h * h)
    return y * (0.6 if wave != "triangle" else 0.8)


def source(s: dict, n: int, t0: float, seconds: float, pitch: float, rng: np.random.Generator) -> np.ndarray:
    """One event's excitation, n samples long. t0: where in the clip it starts (for glides)."""
    kind = s["type"]
    frac0, frac1 = t0 / seconds, (t0 + n / SR) / seconds
    att, rel = float(s.get("attack_s", 0.002)), float(s.get("release_s", min(0.05, n / SR / 2)))
    if kind == "impulse":
        w = max(1, int(float(s.get("hardness_ms", 0.1)) * SR / 1000))
        x = np.zeros(n)
        k = min(w, n)
        x[:k] = np.hanning(k + 2)[1:-1] if k > 1 else 1.0
        return x * (1.0 if rng.random() < 0.5 else -1.0)
    if kind == "noise":
        return _colored(s.get("color", "white"), n, rng) * _env(n, att, rel)
    if kind == "scrape":
        grit = glide_slice(s.get("grit_hz", 60.0), n, frac0, frac1)
        stick = rng.random(n) < grit / SR                   # stick-slip: sudden releases of a dragged thing
        jolts = np.where(stick, rng.uniform(0.3, 1.0, n), 0.0)
        friction = signal.lfilter([1.0], [1.0, -0.995], jolts)          # each slip decays fast
        friction = friction / (friction.max() + 1e-9) + 0.05
        return _colored(s.get("color", "white"), n, rng) * friction * _env(n, att, rel)
    if kind == "osc":
        hz = glide_slice(s.get("hz", 220.0), n, frac0, frac1) * pitch
        chord = s.get("chord", [1.0])
        det = float(s.get("detune_cents", 0.0))
        fm_r, fm_i = s.get("fm_ratio"), s.get("fm_index", 0.0)
        y = np.zeros(n)
        for j, c in enumerate(chord):
            for side in ((-1, 1) if det > 0 else (0,)):
                f = hz * c * 2 ** (side * det / 2400)
                ph0 = rng.uniform(0, 2 * np.pi)
                ph = ph0 + 2 * np.pi * np.cumsum(f) / SR
                if fm_r is not None and (isinstance(fm_i, list) or float(fm_i) > 0):
                    idx = glide_slice(fm_i, n, frac0, frac1)
                    ph = ph + idx * np.sin(2 * np.pi * np.cumsum(f * float(at(fm_r, frac0))) / SR)
                top = int(min(40, TOP_HZ / max(float(f.max()), 1.0)))
                y += _band_wave(s.get("wave", "sine"), ph, top)
        return y / math.sqrt(len(chord) * (2 if det > 0 else 1)) * _env(n, max(att, 0.002), max(rel, 0.002))
    if kind == "chaos":
        # the logistic map, iterated at rate_hz: below r 3.57 it repeats (a pitch, then its octaves down),
        # above, it falls into chaos (noise). A glide of r is a tone turning into noise.
        rate = float(at(s.get("rate_hz", 2000.0), frac0))
        steps = max(2, int(n * rate / SR) + 2)
        r = glide_slice(s.get("r", 3.7), steps, frac0, frac1)
        x, v = np.empty(steps), rng.uniform(0.2, 0.8)
        for i in range(steps):
            v = r[i] * v * (1.0 - v)
            x[i] = v
        pos = np.arange(n) * rate / SR
        y = np.interp(pos, np.arange(steps), x) if float(s.get("smooth", 0.0)) > 0.5 else x[np.minimum(pos.astype(int), steps - 1)]
        y = y - y.mean()
        return y / (np.abs(y).max() + 1e-9) * _env(n, max(att, 0.002), max(rel, 0.002))
    if kind == "dust":
        rate = glide_slice(s.get("per_s", 30.0), n, frac0, frac1)
        hit = rng.random(n) < rate / SR
        return np.where(hit, rng.uniform(-1, 1, n), 0.0) * _env(n, att, rel)
    raise SpecError(f"unknown source {kind!r}")


def glide_slice(p, n: int, frac0: float, frac1: float) -> np.ndarray:
    """A setting's glide over one event (from its value at frac0 to its value at frac1)."""
    if isinstance(p, list):
        return glide([at(p, frac0), at(p, frac1)], n)
    return np.full(n, float(p))


# ---------- bodies: what a voice is pushed through ----------

def _feedback_loop(x: np.ndarray, delay: np.ndarray, fb: float, lp_hz: float) -> np.ndarray:
    """y = x + fb * lowpass(y delayed), worked a delay-length chunk at a time (no per-sample Python).
    delay: the delay in samples, per sample (it may glide; each chunk takes its own)."""
    n = len(x)
    D0 = int(delay.max()) + 2
    y = np.zeros(n + D0)
    b, a = signal.butter(1, min(lp_hz, 0.45 * SR), fs=SR)
    zi = np.zeros(1)
    c = 0
    while c < n:
        D = max(2, int(delay[c]))
        m = min(D, n - c)
        past = y[D0 + c - D: D0 + c - D + m]
        filt, zi = signal.lfilter(b, a, past, zi=zi)
        y[D0 + c: D0 + c + m] = x[c:c + m] + fb * filt
        c += m
    return y[D0:]


def _howl(x: np.ndarray, st: dict) -> np.ndarray:
    """A loop that feeds itself through a saturator: below gain 1 it rings, above it grows out of the
    faintest input into a self-sustaining howl (its pitch set by the loop, then pulled by the saturation)."""
    n = len(x)
    D = np.maximum(2, glide(st.get("ms", 20.0), n) * SR / 1000).astype(int)
    G = glide(st.get("gain", 1.1), n)
    D0 = int(D.max()) + 2
    y = np.zeros(n + D0)
    b, a = signal.butter(1, min(float(st.get("lp_hz", 3000.0)), 0.45 * SR), fs=SR)
    hb, ha = signal.butter(1, 40.0, "highpass", fs=SR)
    zi, zh = np.zeros(1), np.zeros(1)
    seed = 1e-4 * np.random.default_rng(len(x)).standard_normal(n)      # the room's own faint hiss
    c = 0
    while c < n:
        d = int(D[c])
        m = min(d, n - c)
        past = y[D0 + c - d: D0 + c - d + m]
        f, zi = signal.lfilter(b, a, past, zi=zi)
        f, zh = signal.lfilter(hb, ha, f, zi=zh)
        y[D0 + c: D0 + c + m] = np.tanh(x[c:c + m] + seed[c:c + m] + G[c] * f)
        c += m
    return y[D0:]


def _formant(x: np.ndarray, st: dict) -> np.ndarray:
    """A mouth: the voice through a vowel's resonances, gliding from one vowel to another."""
    q, shift = float(st.get("q", 8.0)), float(st.get("shift", 1.0))
    outs = []
    for v in (st.get("vowel_from", "a"), st.get("vowel_to", st.get("vowel_from", "a"))):
        y = np.zeros_like(x)
        for f, lv in VOWELS[v]:
            b, a = _biquad("bp", f * shift, q)
            y += lv * signal.lfilter(b, a, x)
        outs.append(y)
    w = np.linspace(0, 1, len(x)) ** 1.5
    return (1 - w) * outs[0] + w * outs[1]


def _modes(x: np.ndarray, st: dict, seconds: float, rng: np.random.Generator) -> np.ndarray:
    f0 = float(at(st.get("hz", 300.0), 0.0))
    name = st.get("ratios", "harmonic")
    count = int(st.get("count", 6))
    ratios = [1.0] + np.sort(rng.uniform(1.1, 7.0, count - 1)).tolist() if name == "random" else list(RATIOS[name])[:count]
    spread = float(st.get("spread_cents", 0.0))
    decay, tilt = float(st.get("decay_s", 1.0)), float(st.get("tilt", 0.7))
    y = np.zeros_like(x)
    for i, r in enumerate(ratios):
        f = f0 * r * 2 ** (rng.normal(0, spread) / 1200 if spread else 0.0)
        if not 20 <= f < min(TOP_HZ, 0.45 * SR):
            continue
        t60 = max(0.003, decay / (r ** tilt))
        rad = 10 ** (-3.0 / (t60 * SR))
        w = 2 * math.pi * f / SR
        amp = 1.0 / (1 + i * 0.6)
        y += amp * (1 - rad) * signal.lfilter([1.0], [1.0, -2 * rad * math.cos(w), rad * rad], x) * 8
    return y


def _biquad(mode: str, f: float, q: float):
    w = 2 * math.pi * min(f, 0.45 * SR) / SR
    al = math.sin(w) / (2 * q)
    c = math.cos(w)
    if mode == "lp":
        b = [(1 - c) / 2, 1 - c, (1 - c) / 2]
    elif mode == "hp":
        b = [(1 + c) / 2, -(1 + c), (1 + c) / 2]
    else:
        b = [al, 0.0, -al]
    a = [1 + al, -2 * c, 1 - al]
    return np.array(b) / a[0], np.array(a) / a[0]


def _filter(x: np.ndarray, st: dict) -> np.ndarray:
    hz, q, mode = st.get("hz", 1000.0), float(st.get("q", 0.707)), st.get("mode", "lp")
    if not isinstance(hz, list):
        b, a = _biquad(mode, float(hz), q)
        return signal.lfilter(b, a, x)
    f = glide(hz, len(x))
    y = np.empty_like(x)
    zi = np.zeros(2)
    for c in range(0, len(x), 256):                         # a sweep: new coefficients every 256 samples
        b, a = _biquad(mode, float(f[c]), q)
        y[c:c + 256], zi = signal.lfilter(b, a, x[c:c + 256], zi=zi)
    return y


def _granulate(x: np.ndarray, st: dict, seconds: float, rng: np.random.Generator) -> np.ndarray:
    """A cloud of short grains read back from the voice: (n, 2)."""
    n = len(x)
    out = np.zeros((n, 2))
    rate = st.get("per_s", 40.0)
    top = max(at(rate, 0), at(rate, 1))
    count = min(int(top * seconds), 40000)
    reach = int(float(st.get("reach_s", 1.0)) * SR)
    width = float(st.get("width", 0.8))
    rev = float(st.get("reverse", 0.0))
    pst = float(st.get("pitch_st", 0.0))
    starts = np.sort(rng.uniform(0, n, count)).astype(int)
    for s in starts:
        frac = s / n
        if rng.random() > at(rate, frac) / top:
            continue
        g = max(16, int(at(st.get("grain_ms", 60.0), frac) * SR / 1000))
        ratio = 2 ** (rng.normal(0, pst) / 12) if pst else 1.0
        src = int(min(max(s - rng.uniform(0, reach + 1), 0), n - 2))
        span = int(g * ratio) + 2
        seg = x[src: src + span]
        if len(seg) < 4:
            continue
        grain = np.interp(np.arange(g) * ratio, np.arange(len(seg)), seg, right=0.0) * np.hanning(g)
        if rng.random() < rev:
            grain = grain[::-1]
        L, R = math.cos((1 + rng.uniform(-width, width)) * math.pi / 4), math.sin((1 + rng.uniform(-width, width)) * math.pi / 4)
        e = min(s + g, n)
        out[s:e, 0] += grain[:e - s] * L
        out[s:e, 1] += grain[:e - s] * R
    return out


def _freeze(x: np.ndarray, st: dict, rng: np.random.Generator) -> np.ndarray:
    from ..dsp.paulstretch import paulstretch
    n = len(x)
    factor = float(at(st.get("factor", 8.0), 0.0))
    # the voice's busiest stretch, stretched to fill the clip
    take = max(int(n / factor), int(0.2 * SR))
    e = np.convolve(x * x, np.ones(min(take, n)), "valid") if n > take else np.array([0.0])
    i = int(np.argmax(e)) if len(e) else 0
    y = paulstretch(x[i:i + take], SR, n / max(take, 1) + 0.05, float(st.get("window_s", 0.5)), rng)
    y = np.asarray(y, np.float64)[:n]
    return np.pad(y, ((0, n - len(y)), (0, 0))) if len(y) < n else y


def _stage(y: np.ndarray, st: dict, seconds: float, rng: np.random.Generator) -> np.ndarray:
    """One body stage over each channel of y (n, c). granulate and freeze turn a mono voice stereo."""
    kind, n = st["type"], len(y)
    mix = float(st.get("mix", 1.0))
    if kind in ("granulate", "freeze"):
        mono = y.mean(axis=1)
        wet = _granulate(mono, st, seconds, rng) if kind == "granulate" else _freeze(mono, st, rng)
        dry = np.repeat(y, 2, axis=1) if y.shape[1] == 1 else y
        wet *= (np.std(dry) + 1e-9) / (np.std(wet) + 1e-9)
        return (1 - mix) * dry + mix * wet
    out = np.empty_like(y)
    for c in range(y.shape[1]):
        x = y[:, c]
        if kind == "modes":
            w = _modes(x, st, seconds, rng)
        elif kind == "string":
            hz = glide(st.get("hz", 110.0), n)
            bright = float(st.get("bright", 0.5))
            w = _feedback_loop(x, SR / hz, float(st.get("feedback", 0.995)), 300.0 + bright ** 2 * 14000.0)
            w *= 0.25
        elif kind == "echo":
            w = _feedback_loop(x, glide(st.get("ms", 300.0), n) * SR / 1000, float(st.get("feedback", 0.4)),
                               float(st.get("lp_hz", 4000.0)))
        elif kind == "filter":
            w = _filter(x, st)
        elif kind == "howl":
            w = _howl(x, st)
        elif kind == "formant":
            w = _formant(x, st)
        elif kind == "fold":
            pk = np.abs(x).max() + 1e-9
            w = np.sin(glide(st.get("drive", 3.0), n) * x / pk * math.pi / 2) * pk
        elif kind == "crush":
            rate = glide(st.get("rate_hz", 4000.0), n)
            ph = np.floor(np.cumsum(rate / SR))
            first = np.concatenate([[0], np.flatnonzero(np.diff(ph)) + 1])
            held = np.repeat(x[first], np.diff(np.concatenate([first, [n]])))
            pk = np.abs(x).max() + 1e-9
            steps = 2 ** (float(st.get("bits", 8)) - 1)
            w = np.round(held / pk * steps) / steps * pk
        elif kind == "ring":
            w = x * np.sin(2 * np.pi * np.cumsum(glide(st.get("hz", 30.0), n)) / SR)
        else:
            raise SpecError(f"unknown body {kind!r}")
        out[:, c] = (1 - mix) * x + mix * w
    return out


# ---------- a whole voice, a whole render ----------

PITCHED = {"modes": "hz", "string": "hz", "filter": "hz"}     # body stages a note retunes


def _retuned(body: list, ratio: float) -> list:
    out = []
    for st in body:
        k = PITCHED.get(st["type"])
        if k and k in st:
            hz = st[k]
            st = {**st, k: [min(x * ratio, BODIES[st["type"]][k][1]) for x in hz] if isinstance(hz, list)
                  else min(hz * ratio, BODIES[st["type"]][k][1])}
        out.append(st)
    return out


def _drifted(v: dict, k: float) -> dict:
    """The twin's copy: its clock a little slower and its pitch a little higher (k up to 1: 6 % and 2 %)."""
    v = {**v, "twin": 0.0}
    t = dict(v["time"])
    if "period_s" in t:
        p = t["period_s"]
        t["period_s"] = [min(x * (1 + 0.06 * k), 20.0) for x in p] if isinstance(p, list) else min(p * (1 + 0.06 * k), 20.0)
    v["time"] = t
    v["body"] = _retuned(v.get("body", []), 1 + 0.02 * k)
    if "hz" in v["source"]:
        h = v["source"]["hz"]
        v["source"] = {**v["source"], "hz": [x * (1 + 0.02 * k) for x in h] if isinstance(h, list) else h * (1 + 0.02 * k)}
    return v


def voice(v: dict, seconds: float, rng: np.random.Generator) -> np.ndarray:
    """One voice, (n, 2). With twin: the voice twice, one in each ear, from different seeds, the right one
    drifting (its clock slower, its pitch higher), so patterns phase and tones beat."""
    k = float(v.get("twin", 0.0))
    if k > 0:
        a = _one_voice({**v, "twin": 0.0}, seconds, rng).sum(axis=1)
        b = _one_voice(_drifted(v, k), seconds, np.random.default_rng(rng.integers(1 << 31))).sum(axis=1)
        y = np.stack([a + 0.15 * b, b + 0.15 * a], axis=1)
        return y / (np.sqrt(np.mean(y ** 2)) + 1e-12) * 0.1 * 10 ** (float(v.get("gain_db", 0.0)) / 20)
    return _one_voice(v, seconds, rng)


def _one_voice(v: dict, seconds: float, rng: np.random.Generator) -> np.ndarray:
    """One voice, (n, 2). With notes: a motif, one note per event in turn (a struck or plucked body is
    retuned to each note), each event taking a wrong note more often as the clip goes on (mutate)."""
    if v.get("notes"):
        notes = [float(x) for x in v["notes"]]
        evs = events(v["time"], seconds, rng)
        mut = float(v.get("mutate", 0.0))
        pick = []
        for k, (t0, _, _) in enumerate(evs):
            nt = notes[k % len(notes)]
            if rng.random() < mut * t0 / seconds:
                nt = float(rng.choice(notes)) + float(rng.choice([0, 0, 12, -12, 7, -5, 1]))
            pick.append(nt)
        out = None
        for nt in sorted(set(pick)):
            mine = [e for e, p in zip(evs, pick) if p == nt]
            sub = {k: x for k, x in v.items() if k not in ("notes", "mutate")}
            sub["time"] = {"type": "_given", "events": mine}
            sub["body"] = _retuned(v.get("body", []), 2 ** (nt / 12))
            sub["source"] = ({**v["source"], "hz": [x * 2 ** (nt / 12) for x in v["source"]["hz"]] if isinstance(v["source"]["hz"], list)
                              else v["source"]["hz"] * 2 ** (nt / 12)} if "hz" in v["source"] else v["source"])
            sub["gain_db"] = 0.0
            y = _voice(sub, seconds, rng)
            out = y if out is None else out + y
        if out is None:                                     # no note lands inside the clip: silence
            return np.zeros((int(seconds * SR), 2))
        rms = np.sqrt(np.mean(out ** 2)) + 1e-12
        return out / rms * 0.1 * 10 ** (float(v.get("gain_db", 0.0)) / 20)
    return _voice(v, seconds, rng)


def _voice(v: dict, seconds: float, rng: np.random.Generator) -> np.ndarray:
    n = int(seconds * SR)
    sp = float(v.get("scatter_pan", 0.0))                   # each event somewhere else across the field
    exc = np.zeros((n, 2 if sp > 0 else 1))
    pst, vvar = float(v.get("pitch_st", 0.0)), float(v.get("vel", 0.0))
    from ..dsp.oscillators import pan_gains
    evs = v["time"]["events"] if v["time"]["type"] == "_given" else events(v["time"], seconds, rng)
    for t0, vel, dur in evs:
        s0 = int(t0 * SR)
        m = max(1, min(int(dur * SR), n - s0))
        if m <= 0 or s0 >= n:
            continue
        pitch = 2 ** (rng.normal(0, pst) / 12) if pst else 1.0
        vel = vel * (1 - vvar * rng.random())
        x = vel * source(v["source"], m, t0, seconds, pitch, rng)
        if sp > 0:
            L, R = pan_gains(float(np.clip(at(v.get("pan", 0.0), t0 / seconds) + rng.uniform(-sp, sp), -1, 1)))
            exc[s0:s0 + m, 0] += x * L
            exc[s0:s0 + m, 1] += x * R
        else:
            exc[s0:s0 + m, 0] += x
    y = exc
    for st in v.get("body", []):
        y = _stage(y, st, seconds, rng)
        y = np.nan_to_num(y, nan=0.0, posinf=0.0, neginf=0.0)
    if "level_db" in v:
        y = y * (10 ** (glide(v["level_db"], n) / 20))[:, None]
    if "life" in v:                                         # the voice lives only for a span of the clip
        a, b = (int(x * SR) for x in v["life"])
        env = np.zeros(n)
        f = int(min(1.5 * SR, max(1, (b - a) // 4)))
        env[a:b] = 1.0
        env[a:a + f] *= np.linspace(0, 1, len(env[a:a + f]))
        env[max(a, b - f):b] *= np.linspace(1, 0, len(env[max(a, b - f):b]))
        y = y * env[:, None]
    pan = v.get("pan", 0.0)
    if y.shape[1] == 1:                                     # a mono voice: placed, or travelling (a glide)
        a = (np.clip(glide(pan, n) if isinstance(pan, list) else np.full(n, float(pan)), -1, 1) + 1) * math.pi / 4
        y = np.concatenate([y * np.cos(a)[:, None], y * np.sin(a)[:, None]], axis=1)
    elif "pan" in v and sp == 0:
        p = glide(pan, n) if isinstance(pan, list) else np.full(n, float(pan))
        y = y * np.stack([np.minimum(1.0, 1 - p), np.minimum(1.0, 1 + p)], axis=1)
    rms = np.sqrt(np.mean(y ** 2)) + 1e-12
    return y / rms * 0.1 * 10 ** (float(v.get("gain_db", 0.0)) / 20)


def render(spec: dict) -> np.ndarray:
    """The spec's sound, (n, 2) float64, before the safe chain (which sets its loudness)."""
    validate(spec)
    seconds = float(spec.get("seconds", 16.0))
    n = int(seconds * SR)
    mix = np.zeros((n, 2))
    for i, v in enumerate(spec["voices"]):
        rng = np.random.default_rng([int(spec["seed"]), i])
        mix += voice(v, seconds, rng)
    sp = spec.get("space", {})
    t60 = float(sp.get("t60", 0.0))
    if t60 > 0:
        from ..dsp.reverb import FDNReverb
        rv = FDNReverb(SR, t60, float(sp.get("damp_hz", 5000.0)))
        wet = np.zeros_like(mix)
        rv.process(mix, wet)
        m = float(sp.get("mix", 0.35))
        wet *= (np.std(mix) + 1e-9) / (np.std(wet) + 1e-9)
        mix = (1 - m) * mix + m * wet
    sos = signal.butter(4, float(sp.get("top_hz", TOP_HZ)), fs=SR, output="sos")
    mix = signal.sosfilt(sos, mix, axis=0)
    hp = signal.butter(4, 35.0, "highpass", fs=SR, output="sos")      # brown noise and slow folds hide sub rumble
    mix = signal.sosfilt(hp, mix, axis=0)
    f = int(0.25 * SR)
    mix[-f:] *= np.linspace(1, 0, f)[:, None]               # the clip ends without a click
    return np.nan_to_num(mix)
