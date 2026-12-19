"""Synth sketches: dreams that invent their own instrument, rendered, heard by Ears, and mapped for range.

Each dream picks a way for sound to exist (an archetype: a struck object in silence, a bowed wire, a tone
that turns into noise, a broken clock, a diffuse field of grains, ...), builds a temporary instrument for
it (synth.py), and says in words what it built. Temperature widens every choice: at 0.4 the settings
stay near each archetype's middle, at 0.9 they reach its edges and extra stages are bolted on.

A dream can also start from what Ears heard in an earlier render (recursion): it keeps some of what was
heard (the pitch, the pace, the light) and mishears the rest, flipping one to three of its qualities
(pitched or noisy, sparse or continuous, dry or wide, steady or transforming) by temperature.

    python -m sonic_bin.dreaming sketch --temps 0.4,0.6,0.9 --per 3 --seed 1     a batch, into ears/dreams/sketches/
    python -m sonic_bin.dreaming chain <dream folder> --steps 3 --temp 0.7        each dream from the last one's Ears
    python -m sonic_bin.dreaming spread <dream folders...>                        how many distinct sounds?

Nothing here touches the population, the Pi or the radio; everything is written under ears/dreams/.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime
from pathlib import Path

import numpy as np

from . import synth
from .synth import at
from .dream import DREAMS, guard, listen, rel

SKETCHES = DREAMS / "sketches"
LABEL = "DREAM (a temporary instrument invented by Dreaming Ears, not a measurement)"


# ---------- choosing within a range, by temperature ----------

class Pick:
    """Random choices that widen with temperature: at 0.4 near the middle of a range, at 0.9 its edges."""

    def __init__(self, rng: np.random.Generator, temp: float):
        self.rng, self.T = rng, float(temp)

    def num(self, lo: float, hi: float, log: bool = True) -> float:
        w = 0.25 + 0.75 * min(1.0, max(0.0, (self.T - 0.3) / 0.6))       # share of the range open
        if log and lo > 0:
            a, b = math.log(lo), math.log(hi)
            c, h = (a + b) / 2, (b - a) / 2 * w
            return float(math.exp(self.rng.uniform(c - h, c + h)))
        c, h = (lo + hi) / 2, (hi - lo) / 2 * w
        return float(self.rng.uniform(c - h, c + h))

    def int(self, lo: int, hi: int) -> int:
        return int(round(self.num(lo, hi, log=False)))

    def one(self, xs):
        return xs[int(self.rng.integers(len(xs)))]

    def chance(self, p_at_09: float) -> bool:
        """Something odd happens more often when hot."""
        return bool(self.rng.random() < p_at_09 * (self.T / 0.9) ** 2)

    def glide(self, lo: float, hi: float, spread: float = 4.0) -> list | float:
        """A setting that moves over the clip more, and further, when hot."""
        a = self.num(lo, hi)
        if not self.chance(0.8):
            return round(a, 3)
        b = min(hi, max(lo, a * (spread ** self.rng.uniform(-1, 1)) ** self.T))
        return [round(a, 3), round(b, 3)]


def r3(x: float) -> float:
    return round(float(x), 3)


def _hz(hint: dict | None, P: Pick, lo: float, hi: float) -> float:
    """The tuning: what Ears heard last time if there is one (bent by a misheard interval), else a pick."""
    if hint and hint.get("hz"):
        f = hint["hz"] * P.one([1.0, 1.0, 0.5, 2.0, 1.5, 2 / 3, 1.25, 7 / 4])
        return r3(min(hi, max(lo, f)))
    return r3(P.num(lo, hi))


SIZE = [(90, "huge"), (200, "large"), (500, "hand-sized"), (1500, "small"), (1e9, "tiny")]


def size(hz: float) -> str:
    return next(w for f, w in SIZE if hz < f)


def twist(P: Pick, words: list[str]) -> list[dict]:
    """Hot dreams bolt one strange stage on the end, and say so."""
    out = []
    if P.chance(0.35):
        d = P.glide(1.5, 12.0, 6.0)
        out.append({"type": "fold", "drive": d})
        words.append("Its loudest moments fold back on themselves and fray into buzzing overtones.")
    elif P.chance(0.3):
        rate = P.glide(300.0, 6000.0, 8.0)
        out.append({"type": "crush", "bits": r3(P.num(3, 8, log=False)), "rate_hz": rate})
        words.append("It is heard through a broken sampler: grainy, stepped, a little aliased.")
    elif P.chance(0.25):
        out.append({"type": "ring", "hz": P.glide(20.0, 400.0, 3.0), "mix": r3(P.num(0.4, 1.0, log=False))})
        words.append("A ring modulator splits each pitch into a sour pair that do not belong to each other.")
    return out


# ---------- the archetypes: ways for a sound to exist ----------
# each returns (voices, space, words); its signature says where it tends to sit, for the recursion

MATERIAL = {"bar": "a metal bar", "membrane": "a stretched skin", "bell": "a cast bell", "glass": "a glass",
            "random": "an object nobody has a name for", "harmonic": "a tuned wire", "odd": "a stopped pipe"}


def struck(P: Pick, hint=None):
    """A dry object, struck a few times, close up, with silence around it."""
    ratios = P.one(["bar", "membrane", "glass", "random", "bell", "odd"])
    hz = _hz(hint, P, 60.0, 4000.0)
    decay = r3(P.num(0.08, 3.0))
    count = P.int(2, 6)
    hard = r3(P.num(0.03, 2.0))
    v = {"source": {"type": "impulse", "hardness_ms": hard},
         "body": [{"type": "modes", "hz": hz, "ratios": ratios, "count": P.int(4, 8), "decay_s": decay,
                   "tilt": r3(P.num(0.2, 1.5, log=False)), "spread_cents": r3(P.num(1, 40))}],
         "time": {"type": "punctuate", "count": count, "dur": 0.01, "gap_s": r3(P.num(1.0, 4.0))},
         "pan": r3(P.num(-0.6, 0.6, log=False)), "vel": 0.3}
    roll = P.chance(0.6)
    if roll:                                        # hot: the strikes come as a roll, a flam, or one alone
        kind = P.one(["roll", "flam", "one"])
        v["time"] = ({"type": "scatter", "per_s": [r3(P.num(1, 6)), r3(P.num(10, 40))], "dur": 0.01,
                      "start": r3(P.num(1, 5, log=False)), "stop": r3(P.num(8, 15, log=False))} if kind == "roll" else
                     {"type": "bounce", "at": r3(P.num(1, 8, log=False)), "first_gap_s": r3(P.num(0.02, 0.08)),
                      "ratio": 0.95, "count": P.int(2, 4), "dur": 0.01} if kind == "flam" else
                     {"type": "single", "at": r3(P.num(0.5, 9.0, log=False)), "dur": 0.01})
    else:
        kind = "strikes"
    when = {"strikes": f"{count} precise strikes", "roll": "A roll that gathers speed", "flam": "A flam, two or three strikes at once",
            "one": "One strike"}[kind]
    words = [f"{when} on {MATERIAL[ratios]}, {size(hz)}, tuned near {hz:.0f} Hz, "
             f"{'hard and bright' if hard < 0.2 else 'soft-headed'}, each dying in {decay:.1f} s.",
             "Close up and dry, with long silence around it." if kind != "roll" else "Close up and dry."]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(0.3, 1.2)) if P.chance(0.4) else 0.0, "mix": 0.15}, words


def bowed(P: Pick, hint=None):
    """A wire drawn with something rough: a held, grinding, pitched voice."""
    hz = _hz(hint, P, 40.0, 600.0)
    grit = P.glide(15.0, 400.0, 6.0)
    fb = r3(1 - P.num(0.0005, 0.02))
    bright = r3(P.num(0.1, 0.9, log=False))
    at = r3(P.num(0.2, 3.0))
    v = {"source": {"type": "scrape", "grit_hz": grit, "color": P.one(["white", "pink"]),
                    "attack_s": r3(P.num(0.3, 4.0)), "release_s": r3(P.num(0.5, 4.0))},
         "body": [{"type": "string", "hz": hz if not P.chance(0.5) else [hz, r3(hz * P.one([0.5, 0.75, 1.5, 2.0]))],
                   "feedback": fb, "bright": bright}],
         "time": {"type": "held", "at": at}, "pan": r3(P.num(-0.3, 0.3, log=False))}
    g = grit if isinstance(grit, float) else grit[0]
    bh = v["body"][0]["hz"]
    words = [f"A {'thick' if hz < 120 else 'thin'} wire around {hz:.0f} Hz is dragged with something rough, "
             f"{'a slow stutter of catches' if g < 60 else 'a fast grinding hiss'} feeding it.",
             (("Its pitch sags as the pull goes on." if bh[1] < bh[0] else "Its pitch climbs as the pull goes on.")
              if isinstance(bh, list) else "It holds one pitch, stubborn."),
             f"{'Dark and woody' if bright < 0.4 else 'Glassy and metallic'} at the edges."]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(0.5, 6.0)), "mix": r3(P.num(0.1, 0.4, log=False))}, words


def fm_bloom(P: Pick, hint=None):
    """A tone that grows sidebands until it turns into noise (or the other way)."""
    hz = _hz(hint, P, 50.0, 900.0)
    ratio = r3(P.one([1.0, 1.414, 2.0, 3.5, 0.5, 1.618, 7.03, 0.27]))
    top = r3(P.num(4.0, 35.0))
    idx = [0.05, top] if P.rng.random() < 0.65 else [top, 0.05]
    v = {"source": {"type": "osc", "wave": "sine", "hz": hz if not P.chance(0.4) else P.glide(hz * 0.8, hz * 1.25, 2.0),
                    "fm_ratio": ratio, "fm_index": idx, "attack_s": r3(P.num(0.05, 3.0)), "release_s": r3(P.num(0.3, 3.0))},
         "body": [], "time": {"type": "held", "at": r3(P.num(0.1, 1.5))}}
    turn = "from a pure tone into a roaring metal noise" if idx[0] < idx[1] else "from a roaring metal noise down to one pure tone"
    words = [f"One tone at {hz:.0f} Hz turns slowly {turn}.",
             f"Its sidebands sit at a {'harmonic' if ratio in (1.0, 2.0, 0.5) else 'clashing'} ratio of {ratio}, "
             f"so the noise is {'hollow, like a brass bore' if ratio in (1.0, 2.0, 0.5) else 'clangorous, like sheet metal'}."]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(0.5, 4.0)), "mix": r3(P.num(0.1, 0.3, log=False))}, words


def chaos_clock(P: Pick, hint=None):
    """A clock made of a chaotic map: it starts as a pitched buzz on a grid and breaks."""
    period = r3(hint["period_s"] if hint and hint.get("period_s") else P.num(0.08, 0.6))
    r = [r3(P.num(3.0, 3.5, log=False)), r3(P.num(3.7, 3.995, log=False))]
    rate = r3(P.num(300.0, 5000.0))
    brk = r3(P.num(0.3, 1.0, log=False))
    bp = r3(P.num(300.0, 3000.0))
    v = {"source": {"type": "chaos", "r": r, "rate_hz": rate, "smooth": P.one([0.0, 1.0]), "attack_s": 0.002,
                    "release_s": r3(period * 0.3)},
         "body": [{"type": "filter", "mode": "bp", "hz": bp, "q": r3(P.num(1.0, 12.0))}],
         "time": {"type": "pattern", "period_s": period, "break": brk, "accent": P.one([0, 3, 4, 5, 7]),
                  "jitter": r3(P.num(0.0, 0.08, log=False)), "dur": r3(period * P.num(0.2, 0.9, log=False))},
         "pan": r3(P.num(-0.5, 0.5, log=False))}
    words = [f"A small machine ticks {1 / period:.1f} times a second, each tick a short buzz through a {bp:.0f} Hz slot.",
             "At first each tick repeats exactly; then the arithmetic inside it slides into chaos and the buzz turns to static.",
             f"The clock itself {'breaks badly: hits go missing, double up, and the tempo slips' if brk > 0.6 else 'stumbles now and then'}."]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(0.3, 2.0)) if P.chance(0.5) else 0.0, "mix": 0.2}, words


def grain_field(P: Pick, hint=None):
    """A diffuse field: a source chopped into a wide cloud of grains."""
    hz = _hz(hint, P, 80.0, 900.0)
    chord = P.one([[1.0], [1.0, 1.5], [1.0, 1.189, 1.498], [1.0, 2.0, 2.997], [1.0, 1.059]])
    src = P.one(["osc", "noise", "osc"])
    s = ({"type": "osc", "wave": P.one(["saw", "triangle", "sine"]), "hz": hz, "chord": chord,
          "detune_cents": r3(P.num(1, 30)), "attack_s": 2.0, "release_s": 2.0} if src == "osc"
         else {"type": "noise", "color": "pink", "attack_s": 2.0, "release_s": 2.0})
    grain = P.glide(4.0, 200.0, 8.0)
    per = P.glide(30.0, 900.0, 6.0)
    pst = r3(P.num(0.1, 12.0))
    body = [] if src == "osc" else [{"type": "modes", "hz": hz, "ratios": P.one(["harmonic", "bell", "glass"]),
                                     "decay_s": r3(P.num(0.3, 3)), "count": 6}]
    body.append({"type": "granulate", "grain_ms": grain, "per_s": per, "reach_s": r3(P.num(0.2, 6.0)),
                 "pitch_st": pst, "reverse": r3(P.num(0.0, 0.6, log=False)), "width": 1.0})
    v = {"source": s, "body": body, "time": {"type": "held", "at": 0.0}}
    g = grain if isinstance(grain, float) else grain[0]
    words = [f"{'A chord near ' + str(int(hz)) + ' Hz' if src == 'osc' else 'Pink noise ringing a ' + str(int(hz)) + ' Hz body'} "
             f"is shattered into {'tiny ticks' if g < 20 else 'short fragments' if g < 80 else 'overlapping smears'}, "
             f"thrown all around the room.",
             f"The fragments {'wander far in pitch' if pst > 4 else 'stay close to their pitch'} "
             "and sometimes play backwards; nothing sits in the middle, there is no front."]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(2.0, 12.0)), "mix": r3(P.num(0.3, 0.6, log=False))}, words


def crackle(P: Pick, hint=None):
    """Dust: random tiny impulses ringing a short metal comb, thinning or thickening."""
    per = P.glide(2.0, 600.0, 20.0)
    ms = r3(1000.0 / (hint["hz"]) if hint and hint.get("hz") else P.num(1.5, 40.0))
    ms = min(max(ms, 5.0), 3000.0)
    v = {"source": {"type": "dust", "per_s": per, "attack_s": 0.5, "release_s": 1.0},
         "body": [{"type": "echo", "ms": ms, "feedback": r3(P.num(0.6, 0.95, log=False)), "lp_hz": r3(P.num(1500, 7000))}],
         "time": {"type": "held", "at": 0.0}, "pan": r3(P.num(-0.8, 0.8, log=False))}
    words = [f"Dust falls on a tight metal coil: each speck pings a {1000 / ms:.0f} Hz ring that dies at once.",
             ("The dust thickens into a sizzle." if isinstance(per, list) and per[1] > per[0]
              else "The dust thins out to a few lonely ticks." if isinstance(per, list) else "It falls at an even, patient rate.")]
    v["body"] += twist(P, words)
    return [v], {"t60": 0.0}, words


def dropped(P: Pick, hint=None):
    """A dropped object: a bounce, each hit quicker and quieter, on a hard floor."""
    hz = _hz(hint, P, 60.0, 1500.0)
    ratios = P.one(["membrane", "bar", "random", "glass"])
    n = P.int(6, 40)
    v = {"source": {"type": P.one(["noise", "impulse"]), "release_s": 0.005, "hardness_ms": 0.2},
         "body": [{"type": "modes", "hz": hz, "ratios": ratios, "decay_s": r3(P.num(0.05, 1.0)), "count": 6}],
         "time": {"type": "bounce", "at": r3(P.num(0.5, 6.0, log=False)), "first_gap_s": r3(P.num(0.2, 1.2)),
                  "ratio": r3(P.num(0.6, 0.93, log=False)), "count": n, "dur": 0.004}}
    if v["source"]["type"] == "noise":
        del v["source"]["hardness_ms"]
    else:
        del v["source"]["release_s"]
    words = [f"{MATERIAL[ratios].capitalize()}, {size(hz)}, is dropped on a stone floor and bounces {n} times,",
             "each bounce sooner and softer than the last, until it rattles still. Then nothing."]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(0.4, 2.5)), "mix": 0.2}, words


def frozen(P: Pick, hint=None):
    """One event, caught and frozen: a strike smeared into a still cloud of its own ringing."""
    hz = _hz(hint, P, 80.0, 1200.0)
    ratios = P.one(["bell", "glass", "bar", "random"])
    v = {"source": {"type": "impulse", "hardness_ms": r3(P.num(0.05, 1.0))},
         "body": [{"type": "modes", "hz": hz, "ratios": ratios, "decay_s": r3(P.num(0.5, 4.0)), "count": 7},
                  {"type": "freeze", "factor": r3(P.num(6.0, 60.0)), "window_s": r3(P.num(0.1, 1.5)), "mix": 0.9}],
         "time": {"type": "single", "at": 0.05, "dur": 0.01}}
    words = [f"A single strike on {MATERIAL[ratios]} near {hz:.0f} Hz is caught in the air and frozen,",
             "its ringing smeared into one still cloud that never decays."]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(1.0, 6.0)), "mix": 0.3}, words


def noise_rhythm(P: Pick, hint=None):
    """Dry bursts of noise in a breaking rhythm, each thrown somewhere else, through a slot that slides."""
    period = r3(hint["period_s"] if hint and hint.get("period_s") else P.num(0.06, 0.5))
    clock = period if hint else P.glide(0.05, 0.6, 3.0)      # no hint: the clock glides, bursts fit its shortest gap
    short = clock if isinstance(clock, float) else min(clock)
    hz = P.glide(300.0, 5000.0, 8.0)
    q = r3(P.num(0.7, 18.0))
    v = {"source": {"type": "noise", "color": P.one(["white", "pink"]), "attack_s": 0.001,
                    "release_s": r3(short * P.num(0.1, 0.8, log=False))},
         "body": [{"type": "filter", "mode": "bp", "hz": hz, "q": q}],
         "time": {"type": "pattern", "period_s": clock,
                  "break": r3(P.num(0.2, 1.0, log=False)), "accent": P.one([0, 2, 3, 5]),
                  "jitter": r3(P.num(0.0, 0.1, log=False)), "dur": r3(short * 0.9)},
         "scatter_pan": r3(P.num(0.4, 1.0, log=False)), "vel": r3(P.num(0.0, 0.7, log=False))}
    h0 = hz if isinstance(hz, float) else hz[0]
    words = [f"Short dry bursts of {'hiss' if h0 > 1500 else 'breathy noise'} in a rhythm, "
             f"{'whistling through a narrow slot' if q > 6 else 'brushed and open'}, each one landing somewhere else from ear to ear.",
             ("The slot slides " + ("up" if hz[1] > hz[0] else "down") + " as it goes." if isinstance(hz, list) else ""),
             "The rhythm keeps losing its place."]
    v["body"] += twist(P, words)
    return [v], {"t60": 0.0}, [w for w in words if w]


def breath(P: Pick, hint=None):
    """Noise blown through a tube: a whistling, pitched breath that travels across the field."""
    hz = _hz(hint, P, 60.0, 900.0)
    to = r3(hz * P.one([1.0, 0.5, 2.0, 1.5, 0.75]))
    fb = r3(P.num(0.8, 0.99, log=False))
    pan = [r3(P.num(-1.0, -0.4, log=False)), r3(P.num(0.4, 1.0, log=False))]
    if P.rng.random() < 0.5:
        pan = pan[::-1]
    v = {"source": {"type": "noise", "color": P.one(["pink", "white", "brown"]),
                    "attack_s": r3(P.num(0.5, 5.0)), "release_s": r3(P.num(0.5, 5.0))},
         "body": [{"type": "string", "hz": [hz, to] if to != hz else hz, "feedback": fb, "bright": r3(P.num(0.2, 0.8, log=False))}],
         "time": {"type": "held", "at": r3(P.num(0.2, 2.0))}, "pan": pan,
         "level_db": [r3(P.num(-12, 0, log=False)), r3(P.num(-12, 0, log=False))]}
    words = [f"Breath is blown through a {'long' if hz < 200 else 'short'} tube: half whistle near {hz:.0f} Hz, half air.",
             f"It travels from the {'left' if pan[0] < 0 else 'right'} ear to the {'right' if pan[0] < 0 else 'left'}"
             + (f", its pitch {'falling' if to < hz else 'rising'} as it goes." if to != hz else ".")]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(0.5, 3.0)), "mix": 0.2}, words


def rhythm_to_pitch(P: Pick, hint=None):
    """A train of strikes that speeds up until the rhythm becomes a pitch (or slows from a tone into a rhythm)."""
    slow = r3(P.num(0.25, 1.2))
    fast = r3(1.0 / (hint["hz"] if hint and hint.get("hz") and hint["hz"] < 400 else P.num(30.0, 220.0)))
    up = P.rng.random() < 0.7
    hz = r3(P.num(400.0, 3000.0))
    v = {"source": {"type": "impulse", "hardness_ms": r3(P.num(0.03, 0.5))},
         "body": [{"type": "modes", "hz": hz, "ratios": P.one(["bar", "glass", "random", "membrane"]),
                   "decay_s": r3(P.num(0.01, 0.15)), "count": 5}],
         "time": {"type": "pattern", "period_s": [slow, fast] if up else [fast, slow], "dur": 0.002,
                  "jitter": r3(P.num(0.0, 0.03, log=False)), "break": r3(P.num(0.0, 0.3, log=False))},
         "pan": [r3(P.num(-0.6, 0.6, log=False)), r3(P.num(-0.6, 0.6, log=False))]}
    words = [f"Single ticks on a small {hz:.0f} Hz bar, one every {slow:.1f} s, "
             + (f"speed up until they blur into a buzzing tone at {1 / fast:.0f} Hz." if up
                else f"begin as a buzzing tone at {1 / fast:.0f} Hz and slow down until it comes apart into separate ticks."),
             "The rhythm and the pitch turn out to be the same thing."]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(0.3, 1.5)) if P.chance(0.5) else 0.0, "mix": 0.15}, words


def howl(P: Pick, hint=None):
    """Feedback in an empty room: a loop that grows from almost nothing into a howl, then chokes."""
    ms = P.glide(1.5, 40.0, 3.0) if not (hint and hint.get("hz")) else r3(min(max(1000.0 / hint["hz"], 1.0), 500.0))
    peak = r3(P.num(1.05, 1.5, log=False))
    v = {"source": {"type": P.one(["dust", "noise"]), "per_s": r3(P.num(0.5, 6.0)), "color": "pink",
                    "attack_s": 0.5, "release_s": 0.5},
         "body": [{"type": "howl", "ms": ms, "gain": [r3(P.num(0.85, 0.97, log=False)), peak],
                   "lp_hz": r3(P.num(800.0, 6000.0))},
                  {"type": "filter", "mode": "hp", "hz": 60.0, "q": 0.7}],
         "time": {"type": "held", "at": 0.0}, "level_db": [-6.0, 0.0], "pan": r3(P.num(-0.4, 0.4, log=False))}
    v["source"].pop("per_s" if v["source"]["type"] == "noise" else "color")
    m0 = ms if isinstance(ms, float) else ms[0]
    words = [f"A microphone left near a speaker in an empty room. At first only faint {'ticks' if v['source']['type'] == 'dust' else 'hiss'}",
             f"go round the loop; then it catches, and a howl near {1000 / m0:.0f} Hz grows out of nothing,"
             + (" its pitch sliding as the room seems to change shape." if isinstance(ms, list) else " stuck on one note."),
             "At its loudest it chokes on itself and turns raw."]
    v["body"] += twist(P, words)
    return [v], {"t60": 0.0}, words


def mouth(P: Pick, hint=None):
    """A mouth without a voice: a buzz or a whisper shaped by vowels that slowly change."""
    vs = list("aeiou")
    a, b = P.one(vs), P.one(vs)
    whisper = P.rng.random() < 0.45
    hz = _hz(hint, P, 55.0, 260.0)
    s = ({"type": "noise", "color": "pink", "attack_s": 0.4, "release_s": 0.6} if whisper else
         {"type": "osc", "wave": "saw", "hz": [hz, r3(hz * P.one([1.0, 0.9, 1.12, 0.75]))], "detune_cents": r3(P.num(1, 25)),
          "attack_s": 0.2, "release_s": 0.4})
    v = {"source": s, "body": [{"type": "formant", "vowel_from": a, "vowel_to": b, "q": r3(P.num(4.0, 20.0)),
                                "shift": r3(P.num(0.6, 1.6))}],
         "time": P.one([{"type": "held", "at": r3(P.num(0.2, 2.0))},
                        {"type": "scatter", "per_s": r3(P.num(0.3, 1.5)), "dur": r3(P.num(0.4, 2.0))}]),
         "pan": r3(P.num(-0.5, 0.5, log=False)), "pitch_st": r3(P.num(0.0, 3.0, log=False))}
    words = [f"A mouth with no voice {'whispers' if whisper else 'hums a reedy buzz near ' + str(int(hz)) + ' Hz'},",
             f"shaping '{a}' that slowly opens or closes into '{b}'."
             + (" It comes in separate breaths." if v["time"]["type"] == "scatter" else " It never stops for air.")]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(0.3, 3.0)), "mix": 0.25}, words


def deep(P: Pick, hint=None):
    """Something enormous, struck once or twice, right against the ear in a dead room."""
    hz = _hz(hint, P, 28.0, 75.0)
    hz = min(hz, 90.0)
    n = P.int(1, 3)
    v = {"source": {"type": P.one(["noise", "impulse"]), "color": "brown", "release_s": r3(P.num(0.005, 0.05)),
                    "hardness_ms": r3(P.num(1.0, 12.0))},
         "body": [{"type": "modes", "hz": hz, "ratios": P.one(["membrane", "bell", "random"]), "count": 8,
                   "decay_s": r3(P.num(1.5, 8.0)), "tilt": r3(P.num(0.8, 2.0, log=False))}],
         "time": {"type": "punctuate", "count": n, "dur": 0.06, "gap_s": 4.0}, "vel": 0.2}
    v["source"].pop("hardness_ms" if v["source"]["type"] == "noise" else "color")
    if v["source"]["type"] == "impulse":
        v["source"].pop("release_s")
    words = [f"Something enormous, a hull or a buried tank, is struck {['once', 'twice', 'three times'][n - 1]} "
             f"right beside you, its body ringing near {hz:.0f} Hz and settling slowly.",
             "The room is dead: no echo, only the object."]
    v["body"] += twist(P, words)
    return [v], {"t60": 0.0}, words


def rain(P: Pick, hint=None):
    """A field made of events: thousands of tiny struck things falling everywhere around you."""
    hz = _hz(hint, P, 600.0, 5000.0)
    per = P.glide(20.0, 600.0, 10.0)
    v = {"source": {"type": "impulse", "hardness_ms": r3(P.num(0.02, 0.3))},
         "body": [{"type": "modes", "hz": hz, "ratios": P.one(["glass", "bar", "random"]), "count": 4,
                   "decay_s": r3(P.num(0.02, 0.5)), "spread_cents": r3(P.num(50, 300))}],
         "time": {"type": "swarm", "per_s": per, "dur": 0.002}, "scatter_pan": 1.0,
         "pitch_st": r3(P.num(1.0, 12.0)), "vel": 0.8}
    p0 = per if isinstance(per, float) else per[0]
    things = {"glass": "glasses", "bar": "metal bars", "random": "nameless objects"}[v["body"][0]["ratios"]]
    words = [f"{'Hundreds' if p0 > 100 else 'Dozens'} of tiny {things} "
             f"fall all around, each its own pitch, left, right and overhead.",
             ("The fall " + ("thickens into a downpour." if per[1] > per[0] else "thins to a last few.") if isinstance(per, list)
              else "It keeps an even density, like a shower that never ends.")]   # no twist: a crushed swarm is mush (round 4)
    return [v], {"t60": r3(P.num(0.8, 6.0)), "mix": r3(P.num(0.2, 0.5, log=False))}, words


def cut(P: Pick, hint=None):
    """One long rise that stops dead, then silence, then a single precise sound."""
    end = r3(P.num(6.0, 11.0, log=False))
    hz = P.glide(200.0, 3000.0, 6.0)
    rise = {"source": {"type": P.one(["noise", "osc"]), "color": "pink", "wave": "saw", "hz": r3(P.num(40.0, 160.0)),
                       "chord": [1.0, 1.5, 2.01], "detune_cents": 18.0, "attack_s": r3(end * 0.8), "release_s": 0.0},
            "body": [{"type": "filter", "mode": "bp", "hz": hz, "q": r3(P.num(0.8, 6.0))}],
            "time": {"type": "held", "at": 0.0, "dur": end}, "level_db": [-30.0, 0.0]}
    if rise["source"]["type"] == "noise":
        for k in ("wave", "hz", "chord", "detune_cents"):
            rise["source"].pop(k)
    else:
        rise["source"].pop("color")
    ping = {"source": {"type": "impulse", "hardness_ms": 0.05},
            "body": [{"type": "modes", "hz": r3(P.num(900.0, 3500.0)), "ratios": "glass", "decay_s": r3(P.num(0.2, 2.0)), "count": 4}],
            "time": {"type": "single", "at": r3(min(15.0, end + P.num(2.5, 4.5, log=False))), "dur": 0.01},
            "gain_db": r3(P.num(-6.0, 4.0, log=False)), "pan": r3(P.one([-0.7, 0.7]))}
    words = [f"A {'roar of air' if rise['source']['type'] == 'noise' else 'thick buzzing chord'} rises for {end:.0f} seconds, "
             "louder and louder, and stops dead.",
             "Silence. Then one small glass note, exactly placed, off to one side."]
    return [rise, ping], {"t60": 0.0}, words


SCALES = {"a minor pentatonic scale": [0, 3, 5, 7, 10], "a whole-tone scale": [0, 2, 4, 6, 8, 10],
          "a pelog-like scale": [0, 1, 3, 7, 8], "quarter-sharp steps": [0, 3.5, 7, 10.5],
          "octaves and a tritone": [0, 6, 12, -12]}


def motif(P: Pick, hint=None):
    """A melodic machine: a short motif on a plucked string, a struck bar or a bell-like FM tone, looping on a
    clock; as it goes, notes slip to wrong ones and the clock breaks."""
    scale_name = P.one(list(SCALES))
    scale = SCALES[scale_name]
    n = P.int(3, 6)
    notes = [float(P.one(scale)) + P.one([0, 0, 12]) for _ in range(n)]
    period = r3(hint["period_s"] if hint and hint.get("period_s") else P.num(0.09, 0.45))
    hz = _hz(hint, P, 110.0, 700.0)
    inst = P.one(["pluck", "bar", "fm"])
    if inst == "pluck":
        src = {"type": "noise", "color": "white", "attack_s": 0.0, "release_s": 0.004}
        body = [{"type": "string", "hz": hz, "feedback": r3(1 - P.num(0.001, 0.02)), "bright": r3(P.num(0.3, 0.9, log=False))}]
        what = "a plucked wire"
    elif inst == "bar":
        src = {"type": "impulse", "hardness_ms": r3(P.num(0.05, 1.0))}
        body = [{"type": "modes", "hz": hz * 2, "ratios": P.one(["bar", "glass", "odd"]), "count": 5, "decay_s": r3(P.num(0.2, 1.5))}]
        what = "a struck bar"
    else:
        src = {"type": "osc", "wave": "sine", "hz": hz, "fm_ratio": P.one([1.4, 3.5, 2.0]), "fm_index": r3(P.num(1, 8)),
               "attack_s": 0.002, "release_s": r3(period * 0.8)}
        body = []
        what = "a bell-like tone"
    v = {"source": src, "body": body, "notes": notes, "mutate": r3(P.num(0.2, 0.9, log=False)),
         "time": {"type": "pattern", "period_s": period, "break": r3(P.num(0.1, 0.7, log=False)), "accent": n,
                  "dur": r3(min(period * 0.9, 0.6) if inst == "fm" else 0.004), "jitter": r3(P.num(0.0, 0.04, log=False))},
         "pan": r3(P.num(-0.4, 0.4, log=False)), "vel": 0.3}
    words = [f"A {n}-note motif from {scale_name} on {what}, looping {1 / period:.1f} notes a second.",
             "As it goes, notes slip to wrong ones, an octave off or a step aside, and the clock begins to lose its place."]
    v["body"] += twist(P, words)
    return [v], {"t60": r3(P.num(0.3, 2.5)), "mix": 0.2}, words


def parts_words(v: dict) -> str:
    """Plain words for a voice from its own parts, so a hybrid's text says only what its spec does."""
    src, t, body = v["source"], v["time"], v.get("body", [])
    starts = {"impulse": "Sharp strikes", "noise": "Puffs of air" if t["type"] != "held" else "A steady hiss",
              "scrape": "Something dragged and catching", "osc": f"A tone near {at(src.get('hz', 220), 0):.0f} Hz",
              "chaos": "A small machine's arithmetic", "dust": "Falling dust"}[src["type"]]
    bw = []
    for b in body:
        k = b["type"]
        hz = b.get("hz")
        f = f" near {at(hz, 0):.0f} Hz" if hz is not None else ""
        bw.append({"modes": f"ring {MATERIAL.get(b.get('ratios', 'harmonic'), 'a body')}{f}", "string": f"set a wire humming{f}",
                   "echo": "run round a short metal coil", "filter": f"pass through a narrow slot{f}",
                   "fold": "fold back into buzzing overtones", "crush": "come out of a broken sampler",
                   "ring": "split into sour pairs by a ring modulator", "granulate": "shatter into grains thrown about the room",
                   "freeze": "freeze into a still cloud", "howl": "feed a loop that can tip into a howl",
                   "formant": f"pass through a mouth shaping '{b.get('vowel_from', 'a')}' into '{b.get('vowel_to', 'a')}'"}[k])
    when = {"single": "once", "held": "without a break",
            "pattern": f"on a clock that loses its place", "scatter": "at random moments",
            "punctuate": f"{t.get('count', 3)} times, with long silence between", "swarm": "hundreds of times, everywhere at once",
            "bounce": "in a bounce, each sooner and softer than the last", "_given": ""}[t["type"]]
    tune = " playing a short motif that goes wrong," if v.get("notes") else ""
    return (f"{starts},{tune} made to {', then '.join(bw) if bw else 'sound bare'}, {when}.").replace(",,", ",").replace(" ,", ",")


def hybrid(P: Pick, hint=None):
    """Parts no archetype puts together: one archetype's excitation, a second's body, a third's timing."""
    from .synth import SpecError, validate
    pool = [k for k in ARCHETYPES if k not in ("hybrid", "duet", "cut")]
    for _ in range(40):
        a, b, c = (str(x) for x in P.rng.choice(pool, 3, replace=False))
        va, _, _ = ARCHETYPES[a][0](P, hint)
        vb, sb, _ = ARCHETYPES[b][0](P, hint)
        vc, _, _ = ARCHETYPES[c][0](P, hint)
        if not [x for x in vb[0].get("body", []) if x["type"] not in ("fold", "crush", "ring")]:
            continue                                # borrow a real body (round 8: a bodyless one left one puff in silence)
        v = {**vb[0], "source": va[0]["source"], "time": vc[0]["time"]}
        if v["source"]["type"] == "impulse" and v["time"]["type"] == "held":
            continue                                # a held strike is one click
        if "notes" in vc[0] and "notes" not in v:
            v["notes"], v["mutate"] = vc[0]["notes"], vc[0].get("mutate", 0.0)
        try:
            validate({"kind": "synth", "seed": 1, "seconds": 16, "voices": [v], "space": sb})
            break
        except SpecError:
            continue
    words = [f"Parts that don't belong together: {a.replace('_', ' ')}'s way of starting a sound, "
             f"{b.replace('_', ' ')}'s body, {c.replace('_', ' ')}'s sense of time.", parts_words(v)]
    return [v], sb, words


def duet(P: Pick, hint=None):
    """Two different instruments on opposite sides, one answering the other, overlapping only a little."""
    others = [k for k in ARCHETYPES if k not in ("duet", "grain_field", "frozen", "cut", "hybrid")]
    a, b = P.rng.choice(others, 2, replace=False)
    va, _, wa = ARCHETYPES[a][0](P, hint)
    vb, sb, wb = ARCHETYPES[b][0](P, hint)
    side = P.one([-1, 1])
    for v, s in ((va[0], side), (vb[0], -side)):
        v["pan"] = r3(s * P.num(0.6, 1.0, log=False))
        v.pop("scatter_pan", None)
    va[0]["life"], vb[0]["life"] = [0.0, 9.5], [6.5, 16.0]
    words = [f"On the {'left' if side < 0 else 'right'}: " + " ".join(wa),
             f"Then, on the other side, an answer: " + " ".join(wb)]
    return [va[0], vb[0]], sb, words


ARCHETYPES = {
    #               (builder,      tone,      time,          space,  motion)
    "struck":      (struck,      "pitched", "sparse",      "dry",  "steady"),
    "bowed":       (bowed,       "pitched", "continuous",  "mid",  "steady"),
    "fm_bloom":    (fm_bloom,    "pitched", "continuous",  "mid",  "transforming"),
    "chaos_clock": (chaos_clock, "noisy",   "pattern",     "dry",  "transforming"),
    "grain_field": (grain_field, "mixed",   "continuous",  "wide", "steady"),
    "crackle":     (crackle,     "noisy",   "dense",       "dry",  "steady"),
    "dropped":     (dropped,     "pitched", "sparse",      "mid",  "transforming"),
    "frozen":      (frozen,      "pitched", "continuous",  "wide", "steady"),
    "noise_rhythm": (noise_rhythm, "noisy",  "pattern",     "wide", "transforming"),
    "breath":      (breath,      "mixed",   "continuous",  "wide", "transforming"),
    "duet":        (duet,        "mixed",   "sparse",      "wide", "transforming"),
    "rhythm_to_pitch": (rhythm_to_pitch, "mixed", "dense",    "dry",  "transforming"),
    "howl":        (howl,        "pitched", "continuous",  "dry",  "transforming"),
    "mouth":       (mouth,       "mixed",   "continuous",  "mid",  "steady"),
    "deep":        (deep,        "pitched", "sparse",      "dry",  "steady"),
    "rain":        (rain,        "noisy",   "dense",       "wide", "steady"),
    "cut":         (cut,         "noisy",   "sparse",      "dry",  "transforming"),
    "motif":       (motif,       "pitched", "pattern",     "mid",  "transforming"),
    "hybrid":      (hybrid,      "mixed",   "pattern",     "mid",  "transforming"),
}
QUALITIES = ("tone", "time", "space", "motion")


def dream(rng: np.random.Generator, temp: float, seed: int, seconds: float = 16.0,
          mechanism: str | None = None, hint: dict | None = None) -> dict:
    """One synth dream: its words, its validated spec, its mechanism and temperature."""
    P = Pick(rng, temp)
    name = mechanism or P.one(list(ARCHETYPES))
    voices, space, words = ARCHETYPES[name][0](P, hint)
    if name not in ("duet", "cut", "frozen") and P.chance(0.5):   # round 10: a twin in the other ear
        k = r3(P.num(0.2, 1.0, log=False))
        voices[0]["twin"] = k
        voices[0].pop("scatter_pan", None)
        words = words + [f"There are two of them, one in each ear, the right one {'slowly' if k < 0.5 else 'steadily'} "
                         "drifting out of step with the left."]
    for v in voices:                                # lives and start times were written for a 16 s clip
        if "life" in v:
            v["life"] = [r3(min(x * seconds / 16.0, seconds)) for x in v["life"]]
        if seconds < 16.0:
            t = v["time"]
            for k in ("at", "start", "stop"):
                if k in t:
                    t[k] = r3(t[k] * seconds / 16.0)
    spec = {"kind": "synth", "seed": int(seed), "seconds": float(seconds), "mechanism": name,
            "voices": voices, "space": space}
    synth.validate(spec)
    return {"temperature": temp, "mechanism": name, "text": " ".join(words), "spec": spec,
            "hint": hint or {}}


# ---------- recursion: dreaming from what Ears heard ----------

def heard(folder) -> dict:
    """What Ears heard in a render, reduced to what a dream can take from it."""
    from .spread import profile
    p = profile(folder)
    F = json.loads((Path(folder) / "ears-heard-the-dream" / "features.json").read_text())
    parts = sorted(F["summary"].get("pitch", {}).get("partials", []), key=lambda q: -q["total_s"])
    hz = parts[0]["hz"] if parts else None
    per = p["_onsets_per_s"]
    q = {"tone": "pitched" if p["clear"] > 0.6 else "noisy" if p["clear"] < 0.35 else "mixed",
         "time": "sparse" if per < 0.5 else "dense" if per > 4 else "pattern",
         "space": "wide" if p["width"] > 0.45 else "dry" if p["width"] < 0.15 else "mid",
         "motion": "transforming" if p["move"] > 1.2 else "steady"}
    if p["silence"] < 0.1 and per < 0.5:
        q["time"] = "continuous"
    return {"hz": hz, "period_s": (1.0 / per) if 0.5 < per < 20 else None, "bright_hz": p["_hz"],
            "qualities": q, "ears": p["_ears"]}


FLIP = {"tone": {"pitched": "noisy", "noisy": "pitched", "mixed": "pitched"},
        "time": {"sparse": "dense", "dense": "sparse", "pattern": "continuous", "continuous": "sparse"},
        "space": {"wide": "dry", "dry": "wide", "mid": "wide"},
        "motion": {"steady": "transforming", "transforming": "steady"}}


def mishear(h: dict, rng: np.random.Generator, temp: float, last: str | None,
            weights: dict | None = None) -> tuple[str, list[str]]:
    """Which archetype the next dream becomes: keep some of what was heard, flip 1-3 qualities (more when hot).
    weights (Ben's taste, taste.py): among the archetypes that fit equally, the liked kinds are likelier."""
    k = 1 + int(round((temp - 0.4) / 0.25))
    flips = list(rng.permutation(QUALITIES)[:min(3, max(1, k))])
    want = {q: (FLIP[q][h["qualities"][q]] if q in flips else h["qualities"][q]) for q in QUALITIES}
    best, score = [], -1
    for name, (_, *sig) in ARCHETYPES.items():
        if name == last:
            continue
        s = sum(want[q] == v for q, v in zip(QUALITIES, sig)) + sum(2 * (want[q] == v) for q, v in zip(QUALITIES, sig) if q in flips)
        if s > score:
            best, score = [name], s
        elif s == score:
            best.append(name)
    if weights:
        w = np.array([weights.get(b, 0.5) for b in best])
        pick = best[int(rng.choice(len(best), p=w / w.sum()))]
    else:
        pick = best[int(rng.integers(len(best)))]
    return pick, [f"{q}: heard {h['qualities'][q]}, dreamed {want[q]}" for q in flips]


# ---------- rendering, listening, writing ----------

def render_wav(spec: dict, wav: Path) -> dict:
    """The synth render through the safe chain. A sparse sound pushed to the usual loudness would lean on
    the limiter and lose its attacks, so when the limiter would take off more than 6 dB the target drops."""
    from ..tools.safe_render import TARGET_LUFS, write
    from .blind import headroom_lufs
    from ..ears.features import loudness
    x = synth.render(spec)
    if loudness(x, synth.SR, synth.SR // 10)["integrated"] is None:
        raise ValueError(f"{wav}: the render is silent")
    # the loudness this clip has when its true peak touches the ceiling; the limiter may take at most 6 dB more
    target = round(min(TARGET_LUFS, headroom_lufs(x, synth.SR) + 6.0), 1)
    try:
        c = write(guard(wav), x, synth.SR, lufs=target)
    except ValueError:                              # a clip all spikes: no limiting at all
        target = round(headroom_lufs(x, synth.SR), 1)
        c = write(guard(wav), x, synth.SR, lufs=target)
    return {"lufs": c["lufs"], "true_peak_db": c["true_peak_db"], "target_lufs": round(target, 1),
            "limiter": c["limiter"]}


def realise(dreams: list[dict], run_dir: Path, note: str = "", start: int = 0, map_it: bool = True) -> Path:
    """Render each dream in turn (sequential: one at a time on the Mac), let Ears hear it, map the batch."""
    from . import spread
    run_dir = guard(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    made = datetime.now().strftime("%Y-%m-%d %H:%M")
    kept = []
    for i, d in enumerate(dreams):
        folder = guard(run_dir / f"{start + i + 1:02d}_t{d['temperature']}_{d['mechanism']}")
        folder.mkdir(exist_ok=True)
        t = time.perf_counter()
        try:
            d["render"] = render_wav(d["spec"], folder / "dream.wav")
        except ValueError as e:                     # the safety check refused it: say so, keep going
            (folder / "REFUSED.txt").write_text(f"{e}\n\n{json.dumps(d['spec'], indent=1)}\n")
            print(f"{folder.name}: refused by the safety check, skipped ({e})", flush=True)
            continue
        kept.append(d)
        d["ears"] = listen(folder / "dream.wav", folder / "ears-heard-the-dream")
        d["folder"], d["made"], d["kind"] = rel(folder), made, LABEL
        (folder / "dream.json").write_text(json.dumps(d, indent=1))
        (folder / "dream.md").write_text(f"# {LABEL}\n\n**{d['mechanism']}**, temperature {d['temperature']}, "
                                         f"seed {d['spec']['seed']}\n\n> {d['text']}\n\nEars: {d['ears']['one_breath']}\n")
        print(f"{folder.name} ({time.perf_counter() - t:.0f} s): {d['text']}\n   Ears: {d['ears']['one_breath']}", flush=True)
    dreams = kept
    if not map_it:
        return run_dir
    names = {Path(d["folder"]).name: spread.profile(Path(spread.__file__).resolve().parents[2] / d["folder"]) for d in dreams}
    tab, info = spread.table(names)
    (run_dir / "SPREAD.md").write_text(f"# Spread of {run_dir.name}\n\n{note}\n\n{tab}")
    (run_dir / "run.json").write_text(json.dumps({"made": made, "note": note, "dreams": dreams,
                                                  "groups": info["groups"]}, indent=1, default=str))
    print(tab)
    print(f"run: {rel(run_dir)}")
    return run_dir


def cmd_sketch(temps: list[float], per: int, seed: int, seconds: float, mechanisms: list[str] | None = None,
               tag: str = "", chain: bool = False, weights: dict | None = None) -> Path:
    """A batch: `per` dreams at each temperature, each mechanism used in turn so a batch covers them all.
    chain=True: only the first is dreamed fresh; each next one is misheard from Ears' account of the one
    before (round 5: chains reached new sounds 5 times in 6, fresh dreams 2 in 6)."""
    rng = np.random.default_rng(seed)
    names = list(mechanisms or ARCHETYPES)
    order = list(rng.permutation(names))
    if weights:                                         # steered (taste.py): kinds drawn by Ben's votes, none ruled out
        w = np.array([weights.get(n, 0.5) for n in names])
        order = [str(x) for x in rng.choice(names, size=max(per * len(temps), 1), p=w / w.sum())]
    run = SKETCHES / f"{time.strftime('%Y%m%d-%H%M%S')}_sketch{('-' + tag) if tag else ''}"
    note = f"seed {seed}, temperatures {temps}, {per} each, {seconds:g} s" + (", chained (each from the last one's Ears)" if chain else "")
    plan = [t for t in temps for _ in range(per)]
    if not chain:
        dreams = [dream(np.random.default_rng([seed, k]), t, seed * 1000 + k, seconds, order[k % len(order)])
                  for k, t in enumerate(plan)]
        return realise(dreams, run, note)
    done, last, prev = [], None, None
    for k, t in enumerate(plan):
        if prev is None:
            d = dream(np.random.default_rng([seed, k]), t, seed * 1000 + k, seconds, order[0])
        else:
            h = heard(prev)
            name, flips = mishear(h, rng, t, last, weights)
            if name not in names:                       # stay inside the mechanisms asked for
                name = order[k % len(order)]
            d = dream(np.random.default_rng([seed, k]), t, seed * 1000 + k, seconds, name,
                      {"hz": h["hz"], "period_s": h["period_s"]})
            d["text"] = f"Ears heard: {h['ears']} The dream misheard it ({'; '.join(flips)}): " + d["text"]
            d["from"], d["flips"] = rel(prev), flips
        realise([d], run, note, start=k, map_it=False)
        if "render" in d:
            prev, last = ROOT_DIR / d["folder"], d["mechanism"]
            done.append(d)
    return remap(run, done, note)


ROOT_DIR = Path(__file__).resolve().parents[2]


def remap(run_dir: Path, dreams: list[dict], note: str) -> Path:
    """The spread map and run.json of a run whose dreams were rendered one by one."""
    from . import spread
    names = {Path(d["folder"]).name: spread.profile(ROOT_DIR / d["folder"]) for d in dreams}
    tab, info = spread.table(names)
    (run_dir / "SPREAD.md").write_text(f"# Spread of {run_dir.name}\n\n{note}\n\n{tab}")
    (run_dir / "run.json").write_text(json.dumps({"note": note, "dreams": dreams, "groups": info["groups"]},
                                                 indent=1, default=str))
    print(tab)
    print(f"run: {rel(run_dir)}")
    return run_dir


def cmd_chain(start: str, steps: int, temp: float, seed: int, seconds: float, tag: str = "") -> Path:
    """Recursion: each dream starts from what Ears heard in the one before."""
    from . import spread  # noqa: F401  (heard() uses it)
    rng = np.random.default_rng(seed)
    run = guard(SKETCHES / f"{time.strftime('%Y%m%d-%H%M%S')}_chain{('-' + tag) if tag else ''}")
    run.mkdir(parents=True)
    prev, last, dreams = Path(start), None, []
    try:
        last = json.loads((prev / "dream.json").read_text()).get("mechanism")
    except (OSError, ValueError):
        pass
    for i in range(steps):
        h = heard(prev)
        name, flips = mishear(h, rng, temp, last)
        d = dream(np.random.default_rng([seed, i]), temp, seed * 1000 + i, seconds, name,
                  {"hz": h["hz"], "period_s": h["period_s"]})
        d["text"] = f"Ears heard: {h['ears']} The dream misheard it ({'; '.join(flips)}): " + d["text"]
        d["from"], d["flips"] = rel(prev), flips
        realise([d], run / f"gen{i + 1}", f"generation {i + 1} of a chain from {rel(prev)}")
        prev = run / f"gen{i + 1}" / f"01_t{temp}_{name}"
        last = name
        dreams.append(d)
    (run / "chain.json").write_text(json.dumps(dreams, indent=1, default=str))
    print(f"chain: {rel(run)}")
    return run


GROWS = ("fm_bloom", "rhythm_to_pitch", "howl", "chaos_clock", "breath", "noise_rhythm", "motif", "crackle", "rain", "hybrid")


def longer(folders: list, seconds: float = 60.0, tag: str = "long") -> list[Path]:
    """The same dreams at a longer length: every glide, a breaking clock and a mutating motif stretch over the
    whole clip, so a sketch's development gets room. Returns the new dream folders."""
    run = SKETCHES / f"{time.strftime('%Y%m%d-%H%M%S')}_{tag}"
    dreams = []
    for f in folders:
        d = json.loads((Path(f) / "dream.json").read_text())
        spec = {**d["spec"], "seconds": float(seconds)}
        dreams.append({"temperature": d["temperature"], "mechanism": d["mechanism"], "spec": spec,
                       "text": d["text"] + f" (A {seconds:.0f} s version, to give it time to develop.)",
                       "hint": d.get("hint", {}), "longer_of": rel(Path(f))})
    realise(dreams, run, f"{seconds:g} s versions of {len(dreams)} sketches")
    return sorted(p for p in run.iterdir() if (p / "dream.wav").exists())


def cmd_batch(seed: int, temp: float = 0.9, out: str | None = None, baselines: list | None = None,
              steer: bool = True) -> Path:
    """One command for a new listening batch: fresh and chained dreams at `temp`, the eight farthest apart, two of
    the growing kinds again at 60 s (the two that develop most), two current Dreaming Ears renders hidden as
    baselines, shuffled and level-matched into ears/dreams/listening/."""
    from .blind import make, most_distinct
    from .spread import profile
    names = [m for m in ARCHETYPES if m != "grain_field"]
    T, w = None, None
    if steer:                                           # Ben's votes so far (taste.py), Mac and Pi
        from .taste import Taste, gather
        T = Taste(gather())
        w = {m: T.weight(m) for m in names}
        print(T.summary())
    a = cmd_sketch([temp], 10, seed, 16.0, names, f"batch{seed}-fresh", weights=w)
    b = cmd_sketch([temp], 10, seed + 1, 16.0, names, f"batch{seed}-chain", chain=True, weights=w)
    cands = sorted(p for r in (a, b) for p in r.iterdir() if (p / "dream.wav").exists())
    mech = {c: json.loads((c / "dream.json").read_text())["mechanism"] for c in cands}
    if T is not None:
        kept = []
        for c in cands:
            why = T.why_out(c)
            if why:
                print(f"left out {c.name}: {why}")
            else:
                kept.append(c)
        cands = kept if len(kept) >= 8 else cands       # too few left: show the batch unsteered rather than short
        from .taste import DOUBT, SECOND_CHANCE
        doubt = [c for c in cands if w[mech[c]] < DOUBT]
        sure = [c for c in cands if w[mech[c]] >= DOUBT]
        if len(sure) >= 8:                              # the dropped kinds: at most a second chance each set
            chance = [doubt[int(i)] for i in np.random.default_rng(seed).permutation(len(doubt))[:SECOND_CHANCE]]
            cands = sorted(sure + chance)
            if doubt:
                print(f"second chance: {', '.join(c.name for c in chance) or 'none'}; held back: "
                      f"{', '.join(c.name for c in doubt if c not in chance)}")
    base = baselines or default_baselines()
    short = most_distinct(cands, 8, base)
    grow = [c for c in cands if c not in short and mech[c] in GROWS and (w is None or w[mech[c]] >= 0.5)]
    grow = sorted(grow, key=lambda c: -profile(c)["move"])[:4]
    longs = longer(grow, 60.0, f"batch{seed}-long") if grow else []
    if T is not None:
        longs = [c for c in longs if not T.why_out(c)]
    longs = sorted(longs, key=lambda c: -profile(c)["move"])[:2]
    dest = out or str(DREAMS / "listening" / f"{time.strftime('%Y%m%d-%H%M')}_batch{seed}")
    return make([str(p) for p in short + longs + list(base)], dest, seed)


def default_baselines() -> list[Path]:
    """The hottest dream of the two newest current-dreamer runs (Claude's and the bank's), as hidden baselines."""
    runs = sorted((p for p in DREAMS.glob("*_from-*") if (p / "run.json").exists()), reverse=True)
    out, kinds = [], set()
    for r in runs:
        who = json.loads((r / "run.json").read_text()).get("dreamer", "bank")
        hot = sorted(r.glob("t0.9-*"))
        if who not in kinds and hot and (hot[0] / "dream.wav").exists():
            out.append(hot[0])
            kinds.add(who)
        if len(out) == 2:
            break
    return out
