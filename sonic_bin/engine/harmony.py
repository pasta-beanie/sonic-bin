"""Slow harmony (phase 8): a cycle of just-intonation chords that the bed and the pulse follow.

The cycle is six chords long. Each holds for 2-5 minutes; the tonal centre moves by a
consonant ratio (3/2, 4/3, 5/4, 6/5, 5/3, 8/5) and the last chord leads back home, so the
cycle closes and starts again. Everything is a function of engine time, so live and offline
agree and nothing needs to be stored.

Voice-leading: when the chord changes, each bed voice moves to the nearest tone of the new
chord (octaves free), choosing the assignment with the least total movement, and glides there.
"""
from __future__ import annotations

import itertools
import math

QUALITIES = {
    "major": (1.0, 5 / 4, 3 / 2, 2.0),
    "minor": (1.0, 6 / 5, 3 / 2, 2.0),
    "sus4": (1.0, 4 / 3, 3 / 2, 2.0),
    "seventh": (1.0, 5 / 4, 3 / 2, 7 / 4),
    "minor7": (1.0, 6 / 5, 3 / 2, 9 / 5),
    "add9": (1.0, 9 / 8, 5 / 4, 3 / 2),
}
MOVES = (3 / 2, 4 / 3, 5 / 4, 6 / 5, 5 / 3, 8 / 5)
HOME_HZ = 110.0
CYCLE = 6


def fold(hz: float, home: float = HOME_HZ) -> float:
    """Keep a centre within half an octave of home."""
    while hz > home * math.sqrt(2):
        hz /= 2
    while hz < home / math.sqrt(2):
        hz *= 2
    return hz


class Harmony:
    def __init__(self, rng, min_s: float = 120.0, max_s: float = 300.0, home_hz: float = HOME_HZ):
        self.chords = []                      # (centre hz, quality name)
        centre = home_hz
        names = list(QUALITIES)
        for i in range(CYCLE):
            if i == 0:
                q = "major"
            elif i == CYCLE - 1:              # the way home: a fifth above it, wanting to resolve
                centre, q = fold(home_hz * 3 / 2, home_hz), str(rng.choice(["seventh", "major", "sus4"]))
            else:
                centre = fold(centre * float(rng.choice(MOVES)), home_hz)
                q = str(rng.choice(names))
            self.chords.append((centre, q))
        self.durations = [float(rng.uniform(min_s, max_s)) for _ in range(CYCLE)]
        self.length = sum(self.durations)

    def at(self, t: float) -> tuple[int, float]:
        """(chord index, progress 0-1 through it) at engine time t seconds."""
        x = t % self.length
        for i, d in enumerate(self.durations):
            if x < d:
                return i, x / d
            x -= d
        return CYCLE - 1, 1.0

    def position(self, t: float) -> float:
        """Where the music is in the whole cycle, 0-1."""
        i, p = self.at(t)
        return (i + p) / CYCLE

    def tones(self, i: int) -> list[float]:
        centre, q = self.chords[i % CYCLE]
        return [centre * r for r in QUALITIES[q]]

    def name(self, i: int) -> str:
        centre, q = self.chords[i % CYCLE]
        return f"{centre:.1f} Hz {q}"


def voice_lead(current: list[float], tones: list[float], anchor: list[float] | None = None,
               pull: float = 0.3) -> list[float]:
    """Move each voice to a tone of the chord (any octave), with the least total movement
    (in octaves). Two voices never share a note when the chord allows otherwise, and `anchor`
    (a home voicing) pulls the voices gently back so they don't creep up or down over time."""
    def nearest(f, tone):
        k = round(math.log2(f / tone))
        return tone * 2.0 ** k

    best, best_cost = None, None
    pool = tones if len(tones) >= len(current) else (tones * len(current))[:len(current)]
    for perm in itertools.permutations(range(len(pool)), len(current)):
        tgt = [nearest(f, pool[j]) for f, j in zip(current, perm)]
        cost = sum(abs(math.log2(t / f)) for f, t in zip(current, tgt))
        if anchor is not None:
            cost += pull * sum(abs(math.log2(t / a)) for a, t in zip(anchor, tgt))
        if len({round(math.log2(t), 2) for t in tgt}) < len(tgt):
            cost += 1.0                                   # a doubled note: avoid if possible
        if best_cost is None or cost < best_cost:
            best, best_cost = tgt, cost
    return best
