"""Effects that effectors can move (Phase 6): a feedback delay and a master lowpass.
Only created for pieces that declare the matching effectors; other pieces never
pass through them (so they stay bit-identical)."""
from __future__ import annotations

import numpy as np
from scipy import signal


class FeedbackDelay:
    """Stereo feedback delay with a damped (lowpassed) feedback path and optional
    ping-pong (feedback crosses channels). Vectorised in chunks shorter than the
    delay itself, so the feedback is exact at any block size.

    A change of delay time glides over GLIDE samples (fractional, linearly interpolated
    reads) instead of jumping, so a modulated delay time does not click. The glide is
    counted in samples from the moment set() is called, so it is the same at any block size."""

    GLIDE = 1024                       # samples (about 21 ms at 48 kHz)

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
        self.d0 = self.d1 = self._samples(self.time)     # glide from d0 to d1 (delay in samples)
        self.ramp = self.GLIDE

    def _samples(self, t: float) -> float:
        return max(2.0, t * self.sr)

    def _delay_now(self) -> float:
        return self.d0 + (self.d1 - self.d0) * min(1.0, self.ramp / self.GLIDE)

    def set(self, time=None, feedback=None, mix=None):
        if time is not None:
            self.time = float(min(max(time, 0.02), (self.N - 4096) / self.sr))
            d = self._samples(self.time)
            if abs(d - self.d1) > 1e-9:
                self.d0, self.d1, self.ramp = self._delay_now(), d, 0
        if feedback is not None:
            self.feedback = float(min(max(feedback, 0.0), 0.85))     # hard cap, never 1
        if mix is not None:
            self.mix = float(min(max(mix, 0.0), 1.0))

    def process(self, x: np.ndarray) -> None:
        """x: (n, 2) mix, modified in place."""
        n = x.shape[0]
        if self.mix <= 0 and self.feedback <= 0 and not self.buf.any():
            self.ramp = min(self.GLIDE, self.ramp + n)
            return
        c = 0
        N = self.N
        while c < n:
            # every read must land on samples written before this chunk (and its +1 neighbour)
            m = min(n - c, max(1, int(min(self._delay_now(), self.d1)) - 1))
            i = np.arange(m)
            if self.ramp >= self.GLIDE:
                D = np.full(m, self.d1)
            else:
                D = self.d0 + (self.d1 - self.d0) * np.minimum(1.0, (self.ramp + i) / self.GLIDE)
            pos = self.w + i - D
            i0 = np.floor(pos)
            frac = pos - i0
            i0 = i0.astype(np.int64) % N
            d = self.buf[:, i0] * (1 - frac) + self.buf[:, (i0 + 1) % N] * frac
            d, self.zi = signal.lfilter(self.b, self.a, d, axis=1, zi=self.zi)
            fbk = d[::-1] if self.pingpong else d
            widx = (self.w + i) % N
            self.buf[:, widx] = x[c:c + m].T + self.feedback * fbk
            x[c:c + m] += self.mix * d.T
            self.w = (self.w + m) % N
            self.ramp = min(self.GLIDE, self.ramp + m)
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
