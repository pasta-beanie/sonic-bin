"""Soft voices for slow styles (ambient, 5 Dec): a detuned pad and a glassy bell.

Both are additive and position-based like Chip (a pure function of local time, so identical at
any block size, and nothing aliases: partials above CEILING_HZ are left out).

  Pad   a few copies of a saw, triangle or sine, each a few cents apart (the slow beating that
        makes a pad wide and alive), with a slow raised-cosine attack and release. `bright`
        0..1 sets how many harmonics and how steeply they fall (0: nearly a sine; 1: a soft saw),
        so a style can sweep its brightness slowly from note to note.
  Bell  inharmonic partials (the ratios of a struck bar, softened), each dying away on its own
        time, the high ones first: a glassy, FM-bell-like ping with a long tail.
"""
from __future__ import annotations

import math

import numpy as np

from .chip import CEILING_HZ
from .envelopes import IDX

PAD_WAVES = ("saw", "triangle", "sine")
BELL_RATIOS = (1.0, 2.0, 2.76, 4.07, 5.4)        # a struck bar's modes, the second made harmonic
BELL_AMPS = (1.0, 0.3, 0.45, 0.18, 0.1)
MAX_PAD_PARTIALS = 12


def _rise(t, n):
    """0 -> 1 over n samples, raised cosine (no corner to click)."""
    x = np.clip(t / max(1.0, n), 0.0, 1.0)
    return 0.5 - 0.5 * np.cos(math.pi * x)


class Pad:
    kind = "pad"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp",
                 "attack", "release", "mult", "pamp", "phase", "f1")

    def __init__(self, start, length, layer, gl, gr, off_l, off_r, hz, sr, amp, wave="saw",
                 attack=0, release=0, detune_cents=7.0, copies=3, bright=0.5, rng=None):
        self.start, self.length, self.layer = start, int(length), layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.amp = float(amp)
        self.f1 = hz / sr
        self.attack = float(min(attack, self.length // 2))
        self.release = float(min(release, self.length - self.attack))
        bright = min(1.0, max(0.0, float(bright)))
        count = 1 if wave == "sine" else max(1, round(1 + bright * (MAX_PAD_PARTIALS - 1)))
        n = np.arange(1, count + 1, dtype=np.float64)
        if wave == "triangle":
            n = np.arange(1, 2 * count, 2, dtype=np.float64)
        tilt = 1.0 + 1.5 * (1.0 - bright)                   # dark: harmonics fall faster than a saw's
        a = n ** -tilt * (np.where(((n - 1) // 2) % 2 == 0, 1.0, -1.0) if wave == "triangle" else 1.0)
        copies = 1 if wave == "sine" else max(1, int(copies))
        cents = np.linspace(-detune_cents, detune_cents, copies) if copies > 1 else np.zeros(1)
        mult = np.concatenate([n * 2 ** (c / 1200.0) for c in cents])
        amp_all = np.tile(a, copies) / copies
        keep = mult * hz < CEILING_HZ
        self.mult, self.pamp = mult[keep], amp_all[keep]
        self.pamp = self.pamp / max(1e-9, float(np.abs(self.pamp).sum())) * min(1.0, float(np.abs(a).sum()))
        rng = rng or np.random.default_rng(0)
        self.phase = rng.uniform(0, 2 * math.pi, len(self.mult))   # copies start apart: no flam at the onset

    def render(self, out, t0, n, tmp):
        t = tmp[:n]
        np.add(IDX[:n], float(t0), out=t)
        ph = np.multiply.outer(self.mult * (2 * math.pi * self.f1), t)
        ph += self.phase[:, None]
        np.sin(ph, out=ph)
        o = out[:n]
        np.dot(self.pamp, ph, out=o)
        env = _rise(t + 0.5, self.attack) * _rise(self.length - t - 0.5, self.release)
        o *= env
        o *= self.amp


class Bell:
    kind = "bell"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp", "f1", "mult", "pamp",
                 "decay", "edge", "phase")

    def __init__(self, start, length, layer, gl, gr, off_l, off_r, hz, sr, amp, decay=0, rng=None):
        self.start, self.length, self.layer = start, int(length), layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.amp = float(amp)
        self.f1 = hz / sr
        r, a = np.asarray(BELL_RATIOS), np.asarray(BELL_AMPS)
        keep = r * hz < CEILING_HZ
        self.mult, self.pamp = r[keep], a[keep] / a[keep].sum()
        d = float(decay or self.length / 4)
        self.decay = d / self.mult ** 0.7                    # the high partials die first
        self.edge = 24.0
        rng = rng or np.random.default_rng(0)
        self.phase = rng.uniform(0, 2 * math.pi, len(self.mult))

    def render(self, out, t0, n, tmp):
        t = tmp[:n]
        np.add(IDX[:n], float(t0), out=t)
        ph = np.multiply.outer(self.mult * (2 * math.pi * self.f1), t)
        ph += self.phase[:, None]
        np.sin(ph, out=ph)
        ph *= np.exp(-np.multiply.outer(1.0 / self.decay, t))   # each partial on its own time
        o = out[:n]
        np.dot(self.pamp, ph, out=o)
        env = np.minimum((t + 0.5) / self.edge, (self.length - t - 0.5) / self.edge)
        np.clip(env, 0.0, 1.0, out=env)
        o *= env
        o *= self.amp
