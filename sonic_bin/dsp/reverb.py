"""A small feedback-delay-network reverb (numpy only), for the phase 8 depth sends.

Eight delay lines (21-67 ms) feed back through an orthogonal (Hadamard) matrix, each with
a gain that sets the decay time (T60) and a one-pole lowpass that makes highs die first.
The block is processed in chunks no longer than the shortest line, so every read lands on
samples already written: exact at any block size, no per-sample Python loop.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal

LINES_48K = (1009, 1277, 1559, 1907, 2203, 2557, 2833, 3203)   # samples at 48 kHz (mutually prime)


def hadamard(n: int) -> np.ndarray:
    h = np.array([[1.0]])
    while h.shape[0] < n:
        h = np.block([[h, h], [h, -h]])
    return h / math.sqrt(n)


class FDNReverb:
    def __init__(self, sr: int, t60: float = 3.0, damping_hz: float = 5000.0):
        self.sr = sr
        self.D = np.array([max(64, int(round(d * sr / 48000))) for d in LINES_48K])
        self.N = int(self.D.max()) + 8192
        self.buf = np.zeros((len(self.D), self.N))
        self.w = 0
        self.H = hadamard(len(self.D))
        self.out_sign = np.array([1.0, -1.0] * (len(self.D) // 2))
        self.t60 = None
        self.set(t60, damping_hz)

    def set(self, t60: float, damping_hz: float | None = None):
        t60 = float(min(max(t60, 0.3), 12.0))
        if self.t60 is not None and abs(t60 - self.t60) < 0.01 and damping_hz is None:
            return
        self.t60 = t60
        self.g = 10.0 ** (-3.0 * self.D / (t60 * self.sr))          # per-line decay per pass
        if damping_hz is not None:
            b, a = signal.butter(1, min(damping_hz, 0.45 * self.sr), fs=self.sr)
            self.b, self.a = b, a
            self.zi = np.zeros((len(self.D), 1))

    def process(self, x: np.ndarray, out: np.ndarray) -> None:
        """x: (n, 2) send; out: (n, 2) receives the wet signal only."""
        n = x.shape[0]
        mono = x.mean(axis=1)
        dmin = int(self.D.min())
        c = 0
        while c < n:
            m = min(n - c, dmin)
            i = np.arange(m)
            idx = (self.w + i[None, :] - self.D[:, None]) % self.N        # (L, m)
            y = np.take_along_axis(self.buf, idx, axis=1)
            y, self.zi = signal.lfilter(self.b, self.a, y, axis=1, zi=self.zi)
            fb = self.H @ (y * self.g[:, None])
            widx = (self.w + i) % self.N
            self.buf[:, widx] = fb + mono[c:c + m][None, :] * 0.5
            out[c:c + m, 0] = (y[0::2] * self.out_sign[0::2, None]).sum(axis=0) * 0.5
            out[c:c + m, 1] = (y[1::2] * self.out_sign[1::2, None]).sum(axis=0) * 0.5
            self.w = (self.w + m) % self.N
            c += m
