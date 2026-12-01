"""Gates, ramps, hard cuts — all as pure functions of local sample time.

A voice of `length` samples is non-zero exactly on t in [0, length). With a
ramp of r samples the edges are linear; with r == 0 the gate is a hard cut.
"""
from __future__ import annotations

import numpy as np

MAX_BLOCK = 1 << 15
IDX = np.arange(MAX_BLOCK, dtype=np.float64)   # 0, 1, 2, ... (read-only helper)
IDX.setflags(write=False)


def gate(out: np.ndarray, t0: int, n: int, length: int, ramp: float) -> np.ndarray:
    """Write the gate envelope for local times t0..t0+n-1 into out[:n]."""
    o = out[:n]
    if ramp <= 0:
        o.fill(1.0)
        return o
    np.add(IDX[:n], t0 + 0.5, out=o)               # t + 0.5
    head = o / ramp                                 # rising edge
    np.subtract(length, o, out=o)                   # length - t - 0.5
    np.divide(o, ramp, out=o)                       # falling edge
    np.minimum(o, head, out=o)
    np.clip(o, 0.0, 1.0, out=o)
    return o


def ramp_values(cur: float, target: float, step: float, n: int, out: np.ndarray) -> np.ndarray:
    """Linear slew from cur towards target by `step` per sample (first value is one step on)."""
    o = out[:n]
    if cur == target or step <= 0:
        o.fill(target if step <= 0 else cur)
        return o
    if target > cur:
        np.multiply(IDX[1:n + 1], step, out=o)
        o += cur
        np.minimum(o, target, out=o)
    else:
        np.multiply(IDX[1:n + 1], -step, out=o)
        o += cur
        np.maximum(o, target, out=o)
    return o
