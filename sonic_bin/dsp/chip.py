"""Chip voices by additive synthesis.

The classic chip waves are built here from their Fourier series, one sine per
harmonic, instead of by switching between +1 and -1:

  saw       every harmonic n, amplitude 1/n
  square    odd harmonics, 1/n
  pulse     duty d: harmonic n has amplitude sin(pi n d)/n (d = 0.5 is the square)
  triangle  odd harmonics, 1/n^2, alternating sign
  noise     sines at random (seeded) frequencies with random phases: a metallic,
            chip-like noise whose density is the partial count

Because each partial is explicit, nothing ever aliases (partials above the
ceiling are simply left out) and `partials` is a brightness control.

A Chip note is position-based like Blip (a pure function of local time, so it is
identical at any block size): pitch glides exponentially from hz*sweep to hz
(sweep = 1: no glide; the kick uses ~4), the level decays exponentially with time
constant `decay` samples (0 = flat), and short linear edges avoid clicks.
"""
from __future__ import annotations

import math

import numpy as np

from .envelopes import IDX

WAVES = ("pulse", "square", "saw", "triangle", "noise")
CEILING_HZ = 16000.0


def partials(wave: str, duty: float, count: int, hz: float, top_hz: float, rng=None):
    """(harmonic numbers, amplitudes, phases) for one note. Peak of the sum is about 1."""
    count = max(1, int(count))
    if wave == "noise":
        rng = rng or np.random.default_rng(0)
        # log-spread between the note and the ceiling, so the note still sets the colour
        lo = math.log(max(hz, 30.0))
        hi = max(lo + 0.1, math.log(CEILING_HZ))
        mult = np.exp(rng.uniform(lo, hi, count)) / hz
        amp = np.full(count, 1.0 / math.sqrt(count))
        return mult, amp, rng.uniform(0, 2 * math.pi, count)
    n_max = max(1, int(CEILING_HZ // max(top_hz, 1.0)))       # highest harmonic that stays below the ceiling
    if wave in ("square", "triangle"):
        n = np.arange(1, 2 * count, 2, dtype=np.float64)
    else:
        n = np.arange(1, count + 1, dtype=np.float64)
    n = n[n <= n_max]
    if wave == "saw":
        a = 2 / math.pi / n
    elif wave == "square":
        a = 4 / math.pi / n
    elif wave == "triangle":
        a = 8 / math.pi ** 2 / n ** 2 * np.where(((n - 1) // 2) % 2 == 0, 1.0, -1.0)
    else:   # pulse: cos series, shifted so every partial starts in phase with the pulse edge
        d = min(0.5, max(0.02, float(duty)))
        a = 4 / math.pi / n * np.sin(math.pi * n * d)
        return n, a, math.pi / 2 - math.pi * n * d
    return n, a, np.zeros_like(n)


class Chip:
    kind = "chip"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp",
                 "f1", "df", "tau", "decay", "edge", "mult", "pamp", "phase")

    def __init__(self, start, length, layer, gl, gr, off_l, off_r, hz, sr, amp, wave="pulse",
                 duty=0.5, count=16, sweep=1.0, sweep_ms=30.0, decay=0.0, rng=None):
        self.start, self.length, self.layer = start, length, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.amp = float(amp)
        self.f1 = hz / sr                                   # cycles per sample at rest
        self.df = hz * (max(1.0, sweep) - 1.0) / sr         # extra at the start of the glide
        self.tau = max(1.0, sweep_ms * sr / 1000.0)
        self.decay = float(decay)
        self.edge = float(min(48, max(1, length // 4)))
        self.mult, self.pamp, self.phase = partials(wave, duty, count, hz, hz * max(1.0, sweep), rng)

    def render(self, out, t0, n, tmp):
        t = tmp[:n]
        np.add(IDX[:n], float(t0), out=t)
        # phase in cycles of the fundamental: integral of f1 + df*exp(-t/tau)
        theta = t * self.f1
        if self.df:
            theta += self.df * self.tau * (1.0 - np.exp(-t / self.tau))
        ph = np.multiply.outer(self.mult * (2 * math.pi), theta)
        ph += self.phase[:, None]
        np.sin(ph, out=ph)
        o = out[:n]
        np.dot(self.pamp, ph, out=o)
        env = np.minimum((t + 0.5) / self.edge, (self.length - t - 0.5) / self.edge)
        np.clip(env, 0.0, 1.0, out=env)
        if self.decay > 0:
            env *= np.exp(-t / self.decay)
        o *= env
        o *= self.amp
