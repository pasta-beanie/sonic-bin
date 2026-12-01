"""Single-sample clicks and impulse trains (position-based)."""
from __future__ import annotations

import math

import numpy as np


class Click:
    kind = "click"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp")

    def __init__(self, start, layer, gl, gr, off_l, off_r, amp):
        self.start, self.length, self.layer = start, 1, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.amp = amp

    def render(self, out, t0, n, tmp):
        # only ever called with t0 == 0, n == 1
        out[0] = self.amp


class Train:
    """Impulses every `period` samples (fractional periods allowed, each impulse
    lands on round(k * period)) for `length` samples. Fast trains read as pitch."""

    kind = "train"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp", "period")

    def __init__(self, start, length, layer, gl, gr, off_l, off_r, hz, sr, amp):
        self.start, self.length, self.layer = start, length, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.amp = amp
        self.period = max(1.0, sr / float(hz))

    def render(self, out, t0, n, tmp):
        o = out[:n]
        o.fill(0.0)
        p = self.period
        k0 = max(0, math.ceil((t0 - 0.5) / p))
        k1 = math.floor((t0 + n - 0.5) / p)
        if k1 < k0:
            return
        pos = np.rint(np.arange(k0, k1 + 1) * p).astype(np.int64) - t0
        pos = pos[(pos >= 0) & (pos < n)]
        o[pos] = self.amp
