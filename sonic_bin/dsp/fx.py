"""Effects that effectors can move (Phase 6): a feedback delay and a master lowpass.
Only created for pieces that declare the matching effectors; other pieces never
pass through them (so they stay bit-identical)."""
from __future__ import annotations

import numpy as np
from scipy import signal


class FeedbackDelay:
    """Stereo feedback delay with a damped (lowpassed) feedback path and optional
    ping-pong (feedback crosses channels). Vectorised in chunks no longer than the
    delay itself, so the feedback is exact at any block size."""

    def __init__(self, sr: int, max_s: float = 2.0, damping_hz: float = 4000.0):
        self.sr = sr
        self.N = int(max_s * sr) + 4096
        self.buf = np.zeros((2, self.N))
        self.w = 0
        self.time = 0.25
        self.feedback = 0.0
        self.mix = 0.0
        self.pingpong = True
        b, a = signal.butter(1, damping_hz, fs=sr)
        self.b, self.a = b, a
        self.zi = np.zeros((2, 1))

    def set(self, time=None, feedback=None, mix=None):
        if time is not None:
            self.time = float(min(max(time, 0.02), (self.N - 4096) / self.sr))
        if feedback is not None:
            self.feedback = float(min(max(feedback, 0.0), 0.85))     # hard cap, never 1
        if mix is not None:
            self.mix = float(min(max(mix, 0.0), 1.0))

    def process(self, x: np.ndarray) -> None:
        """x: (n, 2) mix, modified in place."""
        n = x.shape[0]
        if self.mix <= 0 and self.feedback <= 0 and not self.buf.any():
            return
        D = max(1, int(round(self.time * self.sr)))
        c = 0
        N = self.N
        while c < n:
            m = min(n - c, D)
            ridx = (self.w - D + np.arange(m)) % N
            d = self.buf[:, ridx]
            d, self.zi = signal.lfilter(self.b, self.a, d, axis=1, zi=self.zi)
            fbk = d[::-1] if self.pingpong else d
            widx = (self.w + np.arange(m)) % N
            self.buf[:, widx] = x[c:c + m].T + self.feedback * fbk
            x[c:c + m] += self.mix * d.T
            self.w = (self.w + m) % N
            c += m


class MasterLowpass:
    def __init__(self, sr: int, cutoff: float = 20000.0):
        self.sr = sr
        self.cutoff = None
        self.sos = None
        self.zi = None
        self.set(cutoff)

    def set(self, cutoff: float):
        cutoff = float(min(max(cutoff, 20.0), self.sr * 0.45))
        if self.cutoff is not None and abs(cutoff - self.cutoff) < 0.01 * self.cutoff:
            return
        self.cutoff = cutoff
        sos = signal.butter(2, cutoff, fs=self.sr, output="sos")
        if self.zi is None:
            self.zi = np.zeros((sos.shape[0], 2, 2))
        self.sos = sos

    def process(self, x: np.ndarray) -> None:
        if self.cutoff >= self.sr * 0.449:
            return
        y, self.zi = signal.sosfilt(self.sos, x, axis=0, zi=self.zi)
        x[:] = y
