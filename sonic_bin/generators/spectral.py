"""Frequency sets: beating pairs, clusters, inharmonic series."""
from __future__ import annotations

import math


def beating_pair(f: float, beat_hz: float) -> tuple[float, float]:
    """Two sines `beat_hz` apart: heard as one tone pulsing `beat_hz` times a second."""
    return float(f), float(f) + float(beat_hz)


def cluster(center: float, n: int, spacing_hz: float) -> list[float]:
    """n sines evenly spaced (in Hz) around a centre."""
    off = (n - 1) / 2
    return [center + (i - off) * spacing_hz for i in range(n)]


def log_cluster(center: float, n: int, cents: float) -> list[float]:
    """n sines spaced `cents` apart (100 cents = one semitone) around a centre."""
    off = (n - 1) / 2
    return [center * 2 ** ((i - off) * cents / 1200) for i in range(n)]


def inharmonic(f0: float, n: int, stretch: float = 1.08) -> list[float]:
    """Partials f0 * k**stretch: stretch 1.0 is the harmonic series, above 1 is metallic."""
    return [f0 * k ** stretch for k in range(1, n + 1)]


def harmonic(f0: float, n: int) -> list[float]:
    return [f0 * k for k in range(1, n + 1)]


def fold(f: float, lo: float, hi: float) -> float:
    """Octave-fold f into [lo, hi)."""
    if f <= 0:
        return lo
    while f >= hi:
        f /= 2
    while f < lo:
        f *= 2
    return f


def cents(a: float, b: float) -> float:
    return 1200 * math.log2(b / a)
