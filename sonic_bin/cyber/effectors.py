"""Effectors: the parameters the instrument may move, with limits enforced HERE ONLY.

Every effector has a default, a hard minimum and maximum, and a maximum rate of
change (units per second). Regulators and resets only ever *request* targets;
the bank moves each value toward its target at no more than its rate, and never
outside its limits. Engine-level effectors (tempo, feedback delay, filter, layer
gains) also have GLOBAL limits that no piece, regulator or future evolution can
widen: the piece's limits are intersected with them.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

# Absolute limits on effectors the engine itself acts on. Nothing may exceed these.
GLOBAL_LIMITS = {
    "bpm": (20.0, 300.0, 30.0),            # min, max, max rate per second
    "delay_mix": (0.0, 0.8, 0.5),
    "delay_feedback": (0.0, 0.85, 0.3),
    "delay_time": (0.02, 2.0, 0.25),        # seconds
    "cutoff": (60.0, 20000.0, 4000.0),      # Hz (master lowpass)
}
GAIN_LIMITS = (0.0, 1.0, 2.0)               # "gain:<layer>" effectors


def global_limits(name: str):
    if name.startswith("gain:"):
        return GAIN_LIMITS
    return GLOBAL_LIMITS.get(name)


@dataclass
class EffectorSpec:
    name: str
    default: float
    lo: float
    hi: float
    rate: float        # max change per second

    @classmethod
    def make(cls, name, default, lo, hi, rate):
        g = global_limits(name)
        if g is not None:                    # a piece may narrow, never widen
            lo, hi, rate = max(lo, g[0]), min(hi, g[1]), min(rate, g[2])
        if lo > hi:
            lo = hi = min(max(lo, g[0] if g else lo), g[1] if g else hi)
        rate = max(0.0, float(rate))
        default = min(hi, max(lo, float(default)))
        return cls(name, default, float(lo), float(hi), rate)


class EffectorBank:
    """Holds every effector's value and target. The only code that changes values."""

    def __init__(self, specs: list[EffectorSpec]):
        self.specs = {s.name: s for s in specs}
        self.value = {s.name: s.default for s in specs}
        self.target = dict(self.value)
        self.frozen = False
        self.reset_from: dict | None = None
        self.reset_left = 0.0
        self.reset_total = 4.0
        self.pinned_s = {s.name: 0.0 for s in specs}

    def request(self, name: str, target: float):
        s = self.specs.get(name)
        if s is None or not math.isfinite(target):
            return
        self.target[name] = min(s.hi, max(s.lo, float(target)))

    def freeze(self, on: bool):
        self.frozen = bool(on)

    def start_reset(self, seconds: float = 4.0):
        """Glide every effector back to its default over `seconds` (limits still apply)."""
        self.reset_from = dict(self.value)
        self.reset_total = self.reset_left = float(seconds)
        self.frozen = False

    @property
    def resetting(self) -> bool:
        return self.reset_from is not None

    def step(self, dt: float):
        """Advance one control tick."""
        if self.reset_from is not None:
            self.reset_left = max(0.0, self.reset_left - dt)
            k = 1 - self.reset_left / self.reset_total
            for n, s in self.specs.items():
                v = self.reset_from[n] + k * (s.default - self.reset_from[n])
                self.value[n] = min(s.hi, max(s.lo, v))
                self.target[n] = s.default
            if self.reset_left <= 0:
                self.reset_from = None
            return
        if self.frozen:
            return
        for n, s in self.specs.items():
            v, t = self.value[n], self.target[n]
            d = max(-s.rate * dt, min(s.rate * dt, t - v))
            v = min(s.hi, max(s.lo, v + d))
            self.value[n] = v
            span = max(1e-12, s.hi - s.lo)
            at_limit = (v - s.lo) / span < 0.005 or (s.hi - v) / span < 0.005
            self.pinned_s[n] = self.pinned_s[n] + dt if at_limit and s.hi > s.lo else 0.0

    def normalised(self, name: str) -> float:
        s = self.specs[name]
        return 0.0 if s.hi <= s.lo else (self.value[name] - s.lo) / (s.hi - s.lo)
