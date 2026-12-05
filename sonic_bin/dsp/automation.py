"""A value that moves in straight lines under a held voice (5 Dec, ambient): its level or brightness.

The sequencer calls set(t, value, ramp) at a local sample t; from t the value ramps from wherever
it was to `value` over `ramp` samples. The last few segments are kept, so the samples of a block
that come before t still read the old line: a held voice stays the same at any block size.
"""
from __future__ import annotations

import math

import numpy as np

KEEP = 6
HOLD = 10 ** 12                     # a held voice's length "until released", in samples


def rise(t, n):
    """0 -> 1 over n samples, raised cosine."""
    x = np.clip(t / max(1.0, n), 0.0, 1.0)
    return 0.5 - 0.5 * np.cos(math.pi * x)


class Line:
    __slots__ = ("segs",)

    def __init__(self, value: float):
        self.segs = [(-1e18, float(value), float(value), 1.0)]      # (from t, a, b, ramp samples)

    @staticmethod
    def _at(seg, t):
        t0, a, b, r = seg
        return a + (b - a) * np.clip((t - t0) / r, 0.0, 1.0)

    def at(self, t: float) -> float:
        seg = self.segs[-1]
        for s in reversed(self.segs):
            if s[0] <= t:
                seg = s
                break
        return float(self._at(seg, t))

    def set(self, t: float, value: float, ramp: float) -> None:
        cur = self.at(t)
        self.segs = (self.segs + [(float(t), cur, float(value), max(1.0, float(ramp)))])[-KEEP:]

    @property
    def flat(self) -> bool:
        return len(self.segs) == 1

    def values(self, t: np.ndarray) -> np.ndarray:
        y = self._at(self.segs[-1], t)
        if len(self.segs) > 1 and t[0] < self.segs[-1][0]:
            for i in range(len(self.segs) - 2, -1, -1):          # earlier samples: the older lines
                lo, hi = self.segs[i][0], self.segs[i + 1][0]
                m = (t >= lo) & (t < hi)
                if m.any():
                    y[m] = self._at(self.segs[i], t[m])
                if t[0] >= lo:
                    break
        return y


class Held:
    """What every held voice shares: hold until released, a level line."""
    length: int
    start: int

    def release(self, at: int, samples: int) -> None:
        """Fade out from engine sample `at` over `samples` (once; later calls only shorten it)."""
        t = max(0, int(at) - self.start)
        end = t + max(1, int(samples))
        if end < self.length:
            self.rel = float(max(1, int(samples)))
            self.length = end

    def level_to(self, at: int, value: float, samples: int) -> None:
        self.lv.set(int(at) - self.start, float(value), samples)

    def env(self, t: np.ndarray) -> np.ndarray:
        e = rise(t + 0.5, self.attack)
        if self.length < HOLD:
            e *= rise(self.length - t - 0.5, self.rel)
        if not self.lv.flat:
            e *= self.lv.values(t)
        else:
            e *= self.lv.segs[0][1]
        return e
