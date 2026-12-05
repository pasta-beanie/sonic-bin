"""The low-end drone (5 Dec, ambient): the foundation everything else floats on.

One Drone is one held pitch (the group plays the root and, softer, its fifth), mono and centred.
It is a sine with a little warmth (soft 2nd-4th harmonics, `warmth` 0..1), its pitch drifting a
few cents on a slow sine (drift_cents over drift_s seconds: analytic, so exact at any block size),
under a raised-cosine attack. It holds until release(at, samples): then it fades over `samples`
(a chord change crossfades: the new drone rises while the old one falls). Its level follows a
Line (the weather), so a held note can swell without a retrigger.
Partials at or above CEILING_HZ are left out, as everywhere.
"""
from __future__ import annotations

import math

import numpy as np

from .automation import HOLD, Held, Line
from .chip import CEILING_HZ
from .envelopes import IDX

WARM = ((2.0, 0.5), (3.0, 0.22), (4.0, 0.1))   # (harmonic, amplitude at warmth 1)


class Drone(Held):
    kind = "drone"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp", "f1", "mult", "pamp",
                 "phase", "attack", "rel", "lv", "dev", "w", "ph0")

    def __init__(self, start, layer, gl, gr, hz, sr, amp, attack=0, warmth=0.3, drift_cents=5.0,
                 drift_s=60.0, rng=None, level=1.0):
        self.start, self.length, self.layer = start, HOLD, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, 0, 0
        self.amp = float(amp)
        self.f1 = hz / sr
        mult, a = [1.0], [1.0]
        for m, w in WARM:
            if warmth > 0 and m * hz * 2 ** (drift_cents / 1200) < CEILING_HZ:
                mult.append(m)
                a.append(w * float(warmth))
        self.mult, self.pamp = np.array(mult), np.array(a) / sum(a)
        rng = rng or np.random.default_rng(0)
        self.phase = rng.uniform(0, 2 * math.pi, len(self.mult))
        self.attack, self.rel = float(max(1, attack)), 1.0
        self.lv = Line(level)
        self.dev = 2 ** (float(drift_cents) / 1200) - 1.0          # the pitch's swing, a share of hz
        self.w = 2 * math.pi / max(1.0, drift_s * sr)              # the drift's rate, radians a sample
        self.ph0 = float(rng.uniform(0, 2 * math.pi))

    def render(self, out, t0, n, tmp):
        t = tmp[:n]
        np.add(IDX[:n], float(t0), out=t)
        # phase of f(t) = f1 (1 + dev sin(w t + ph0)), integrated exactly
        theta = t + (self.dev / self.w) * (math.cos(self.ph0) - np.cos(self.w * t + self.ph0))
        ph = np.multiply.outer(self.mult * (2 * math.pi * self.f1), theta)
        ph += self.phase[:, None]
        np.sin(ph, out=ph)
        o = out[:n]
        np.dot(self.pamp, ph, out=o)
        o *= self.env(t)
        o *= self.amp
