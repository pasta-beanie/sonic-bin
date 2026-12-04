"""Loudness as people hear it (ITU-R BS.1770 K-weighting), shared by Ears and the engine.

LayerMeter: the K-weighted energy of each layer of the playing piece, for pieces that ask for it
with METER_LAYERS = True (the four-node group measures each node's share of the whole with it).
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal


def k_weight_ba(sr: int):
    """The two K-weighting filters (high shelf, then high pass) as (b1, a1, b2, a2)."""
    G, Q, fc = 3.999843853973347, 0.7071752369554196, 1681.974450955533
    K = math.tan(math.pi * fc / sr)
    Vh, Vb = 10 ** (G / 20), (10 ** (G / 20)) ** 0.4996667741545416
    a0 = 1 + K / Q + K * K
    b1 = [(Vh + Vb * K / Q + K * K) / a0, 2 * (K * K - Vh) / a0, (Vh - Vb * K / Q + K * K) / a0]
    a1 = [1.0, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0]
    fc2, Q2 = 38.13547087602444, 0.5003270373238773
    K = math.tan(math.pi * fc2 / sr)
    a0 = 1 + K / Q2 + K * K
    b2 = [1.0, -2.0, 1.0]
    a2 = [1.0, 2 * (K * K - 1) / a0, (1 - K / Q2 + K * K) / a0]
    return b1, a1, b2, a2


DIGITS = 9                 # a reading keeps this many significant digits: the voices themselves
                           # differ by ~1e-13 between block sizes, which must not reach the piece


LEVEL_S = 0.3                   # LayerMeter.level (for TouchDesigner): how fast a layer's level falls


class LayerMeter:
    """Adds up each layer's K-weighted energy (mono) between marks placed at exact samples, so a
    reading never depends on where the audio blocks happen to fall (live = offline)."""

    def __init__(self, sr: int, n_layers: int = 16):
        b1, a1, b2, a2 = k_weight_ba(sr)
        self.sos = np.array([list(b1) + list(a1), list(b2) + list(a2)])
        self.zi = np.zeros((2, n_layers, 2))
        self.acc = np.zeros(n_layers)
        self.sr = sr
        self.level = np.zeros(n_layers)             # each layer's energy, block by block, falling over LEVEL_S (for TD)
        self.marks: list[int] = []                  # samples where a reading ends, not yet reached
        self.done: list[np.ndarray] = []            # finished readings, oldest first

    def mark(self, at: int) -> None:
        self.marks.append(int(at))

    def add(self, layer_buf: np.ndarray, bstart: int) -> None:
        """layer_buf: (layers, samples, 2), the block each layer played from sample bstart."""
        nl, n = layer_buf.shape[0], layer_buf.shape[1]
        y, self.zi[:, :nl] = signal.sosfilt(self.sos, layer_buf.mean(axis=2), axis=1, zi=self.zi[:, :nl])
        e = y * y
        if n:                                   # like a meter: rises at once, falls over LEVEL_S
            self.level[:nl] = np.maximum(e.mean(axis=1), self.level[:nl] * np.exp(-n / (LEVEL_S * self.sr)))
        i = 0
        while self.marks and self.marks[0] < bstart + n:
            k = min(n, max(0, self.marks.pop(0) - bstart))
            self.acc[:nl] += e[:, i:k].sum(axis=1)
            self.done.append(np.array([float(f"{x:.{DIGITS}g}") for x in self.acc]))
            self.acc.fill(0.0)
            i = k
        self.acc[:nl] += e[:, i:].sum(axis=1)

    def take(self):
        """The latest finished reading (and forget older ones), or None."""
        if not self.done:
            return None
        last = self.done[-1]
        self.done.clear()
        return last
