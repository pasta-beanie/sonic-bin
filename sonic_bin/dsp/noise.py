"""White / band-passed noise with exact gate lengths.

Noise is read from a precomputed table generated from the piece seed, so it is
deterministic and costs no random-number generation in the audio thread.
"""
from __future__ import annotations

import numpy as np
from scipy import signal

from .envelopes import IDX, gate

TABLE_LEN = 1 << 18   # 5.46 s at 48 kHz before the table repeats


class NoiseTables:
    def __init__(self, seed: int, sr: int):
        self.sr = sr
        rng = np.random.default_rng([int(seed) & 0xFFFFFFFF, 0x5EED])
        white = rng.uniform(-1.0, 1.0, TABLE_LEN)
        white[white == 0.0] = 1e-9          # never an exact zero inside a burst
        self.tables: dict = {None: white}
        self._rng = rng

    def get(self, band=None) -> np.ndarray:
        """band = (low_hz, high_hz); filtered tables are built once, off the audio thread
        when declared in a piece's NOISE_BANDS, and normalised to peak 1."""
        key = None if band is None else (float(band[0]), float(band[1]))
        t = self.tables.get(key)
        if t is None:
            lo, hi = key
            nyq = self.sr / 2
            hi = min(hi, nyq * 0.98)
            sos = signal.butter(4, [lo / nyq, hi / nyq], btype="bandpass", output="sos")
            t = signal.sosfiltfilt(sos, self.tables[None])
            t /= np.max(np.abs(t))
            t[t == 0.0] = 1e-9
            self.tables[key] = t
        return t

    def offset(self) -> int:
        return int(self._rng.integers(TABLE_LEN))


class NoiseBurst:
    kind = "noise"
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp", "ramp", "table", "toff")

    def __init__(self, start, length, layer, gl, gr, off_l, off_r, amp, ramp, table, toff):
        self.start, self.length, self.layer = start, length, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, off_l, off_r
        self.amp, self.ramp, self.table, self.toff = amp, ramp, table, toff

    def render(self, out, t0, n, tmp):
        o = out[:n]
        idx = (self.toff + t0) + IDX[:n].astype(np.int64)
        np.take(self.table, idx, out=o, mode="wrap")
        if self.ramp > 0:
            o *= gate(tmp, t0, n, self.length, self.ramp)
        o *= self.amp
