"""Master bus: safety check -> DC removal -> silence cuts -> volume -> lookahead limiter
-> master fade (startup / panic) -> hard ceiling -> meters.

The volume is the listener's master gain (the page's slider): clamped to 0-1, so it can only
turn the sound down, and ramped so a change never clicks. It sits before the limiter and the
-1 dBFS ceiling, so nothing it does can get past them.

Every stage is vectorised over the block. The limiter delays the signal by its
lookahead (`latency` samples); everything is delayed equally, so relative
timing is untouched, and OSC compensation adds this latency.
"""
from __future__ import annotations

import math

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from scipy.signal import lfilter

from ..dsp.envelopes import IDX


def db_to_lin(db: float) -> float:
    return 10.0 ** (db / 20.0)


class Bus:
    def __init__(self, sr: int, max_block: int, safety: dict):
        from ..config import filled
        safety = filled("safety", safety)
        self.sr = sr
        self.ceiling = db_to_lin(safety["limiter_ceiling_db"])
        self.runaway = float(safety["runaway_peak"])
        L = max(1, int(round(safety["limiter_lookahead_ms"] * sr / 1000.0)))
        self.latency = L
        self.rel = 1.0 / max(1.0, safety["limiter_release_ms"] * sr / 1000.0)
        self.startup_rate = 1.0 / max(1.0, safety["startup_fade_ms"] * sr / 1000.0)
        self.panic_rate = 1.0 / max(1.0, safety["panic_fade_ms"] * sr / 1000.0)
        # a full-scale volume change takes this long (a short linear ramp: no click)
        self.volume_rate = 1.0 / max(1.0, float(safety["volume_ramp_ms"]) * sr / 1000.0)

        # DC blocker: y[n] = x[n] - x[n-1] + R y[n-1], ~5 Hz
        R = 1.0 - 2.0 * math.pi * 5.0 / sr
        self.dc_b = np.array([1.0, -1.0])
        self.dc_a = np.array([1.0, -R])
        self.dc_R = R
        self.dc_zi = np.zeros((1, 2))

        # limiter state
        self.xbuf = np.zeros((max_block + L, 2))
        self.hbuf = np.zeros(max_block + L)
        self.w = 1.0 - np.arange(L + 1) / (L + 1.0)
        self.g_prev = 1.0
        self.reduction_db = 0.0

        # master fade
        self.master = 0.0
        self.master_target = 1.0
        self.master_rate = self.startup_rate
        self.gbuf = np.zeros(max_block)

        # volume (the listener's): 1 = as made; only ever lower
        self.volume = 1.0
        self.volume_target = 1.0
        self.vbuf = np.zeros(max_block)

        # silence cuts: list of [start, end) in engine samples (pre-latency)
        self.cuts: list = []
        self.cut_active = False

        # safety latch
        self.muted = False
        self.mute_reason = ""
        self.mute_count = 0

        # meters (read by other threads; plain floats are atomic)
        self.rms_l = 0.0
        self.rms_r = 0.0
        self.peak = 0.0
        self.peak_in = 0.0
        self.hold_l = 0.0       # decaying peak meters (~300 ms fall) for displays
        self.hold_r = 0.0

        # per-block meter ring for the OSC level stream: sum of squares L/R, sample count,
        # peak, block start sample. `mblk` counts blocks written (written last, so readers
        # never see a half-filled slot).
        self.m_ssl = np.zeros(256)
        self.m_ssr = np.zeros(256)
        self.m_n = np.zeros(256)
        self.m_pk = np.zeros(256)
        self.m_s = np.zeros(256, np.int64)
        self.mblk = 0

        # output ring for the GUI oscilloscope / spectrum
        self.scope = np.zeros((8192, 2), np.float32)
        self.scope_w = 0

        self.out = np.zeros((max_block, 2))

    # --- control -------------------------------------------------------------
    def panic(self):
        self.master_target = 0.0
        self.master_rate = self.panic_rate

    def fade_in(self):
        self.master_target = 1.0
        self.master_rate = self.startup_rate

    def set_volume(self, v) -> None:
        """The listener's master gain, 0-1 (anything else is clamped; not a number is ignored)."""
        try:
            v = float(v)
        except (TypeError, ValueError):
            return
        if math.isfinite(v):
            self.volume_target = min(1.0, max(0.0, v))

    @property
    def silent(self) -> bool:
        return self.master == 0.0 and self.master_target == 0.0

    def add_cut(self, start: int, end: int):
        if end > start:
            self.cuts.append([int(start), int(end)])

    def reset_safety(self):
        self.muted = False
        self.mute_reason = ""
        self.dc_zi[:] = 0.0
        self.xbuf[:] = 0.0
        self.hbuf[:] = 0.0
        self.g_prev = 1.0

    def _latch(self, reason: str):
        if not self.muted:
            self.mute_count += 1
        self.muted = True
        self.mute_reason = reason

    def cut_gain(self, bstart: int, n: int):
        """Phase 8 depth: the silence cuts as a gain (n,) of 1s and 0s for this block, or None
        when no cut touches it. Consumes cuts that end inside the block, like process() does."""
        if not self.cuts:
            return None
        bend = bstart + n
        g = None
        keep = []
        for c in self.cuts:
            a, b = c
            if a < bend and b > bstart:
                if g is None:
                    g = np.ones(n)
                g[max(a, bstart) - bstart:min(b, bend) - bstart] = 0.0
            if b > bend:
                keep.append(c)
        self.cuts = keep
        return g

    # --- processing ------------------------------------------------------------
    def process(self, x: np.ndarray, bstart: int, cuts: bool = True) -> np.ndarray:
        n = x.shape[0]
        out = self.out[:n]
        L = self.latency

        # 1. safety: never let NaN/inf or runaway levels through
        if not np.isfinite(x).all():
            self._latch("NaN/inf in mix")
        else:
            pk = float(np.max(np.abs(x))) if n else 0.0
            self.peak_in = pk
            if pk > self.runaway:
                self._latch(f"runaway level ({20 * math.log10(pk):+.1f} dBFS before limiter)")
        if self.muted:
            out.fill(0.0)
            self.rms_l = self.rms_r = self.peak = self.hold_l = self.hold_r = 0.0
            self._meter_ring(bstart, n, 0.0, 0.0, 0.0)
            self.dc_zi[:] = 0.0
            self.xbuf[:] = 0.0
            self.hbuf[:] = 0.0
            return out

        # 2. DC removal
        y, self.dc_zi = lfilter(self.dc_b, self.dc_a, x, axis=0, zi=self.dc_zi)

        # 3. full-mix silence cuts (hard, sample-exact); with depth on, the engine applies them itself
        if cuts and self.cuts:
            bend = bstart + n
            keep = []
            for c in self.cuts:
                a, b = c
                if a < bend and b > bstart:
                    y[max(a, bstart) - bstart:min(b, bend) - bstart] = 0.0
                if b > bend:
                    keep.append(c)
            self.cuts = keep

        # 3b. volume, ramped towards its target (before the limiter and the ceiling)
        if self.volume != self.volume_target:
            g = self.vbuf[:n]
            step = self.volume_rate if self.volume_target > self.volume else -self.volume_rate
            np.multiply(IDX[1:n + 1], step, out=g)
            g += self.volume
            (np.minimum if step > 0 else np.maximum)(g, self.volume_target, out=g)
            y *= g[:, None]
            if n:
                self.volume = float(g[-1])
        elif self.volume != 1.0:
            y *= self.volume

        # 4. lookahead limiter (stereo-linked)
        xb, hb = self.xbuf, self.hbuf
        xb[L:L + n] = y
        pk = np.max(np.abs(y), axis=1)
        h = hb[L:L + n]
        np.maximum(pk, 1e-30, out=h)
        np.divide(self.ceiling, h, out=h)
        np.minimum(h, 1.0, out=h)
        np.subtract(1.0, h, out=h)                 # required reduction (0 = none)
        hv = hb[:L + n]
        if hv.max() > 0.0 or self.g_prev < 1.0:
            if hv.max() > 0.0:
                a = (sliding_window_view(hv, L + 1) * self.w).max(axis=1)
                gt = 1.0 - a
            else:
                gt = np.ones(n)
            r = self.rel
            k = IDX[1:n + 1]
            hh = gt - r * k
            np.minimum.accumulate(hh, out=hh)
            g = r * k + np.minimum(hh, self.g_prev)
            self.g_prev = float(g[-1])
            np.multiply(xb[:n], g[:, None], out=out)
            gmin = float(g.min())
            self.reduction_db = 20.0 * math.log10(max(gmin, 1e-9))
        else:
            out[:] = xb[:n]
            self.reduction_db = 0.0
        xb[:L] = xb[n:n + L]
        hb[:L] = hb[n:n + L]

        # 5. master fade (startup fade-in, panic fade-out)
        if self.master != self.master_target or self.master != 1.0:
            if self.master == self.master_target:
                if self.master == 0.0:
                    out.fill(0.0)
                else:
                    out *= self.master
            else:
                g = self.gbuf[:n]
                if self.master_target > self.master:
                    np.multiply(IDX[1:n + 1], self.master_rate, out=g)
                    g += self.master
                    np.minimum(g, self.master_target, out=g)
                else:
                    np.multiply(IDX[1:n + 1], -self.master_rate, out=g)
                    g += self.master
                    np.maximum(g, self.master_target, out=g)
                out *= g[:, None]
                self.master = float(g[-1])

        # 6. hard ceiling — guarantees peak <= -1 dBFS whatever happened above
        np.clip(out, -self.ceiling, self.ceiling, out=out)

        # 7. meters
        if n:
            self.rms_l = float(np.sqrt(np.mean(out[:, 0] ** 2)))
            self.rms_r = float(np.sqrt(np.mean(out[:, 1] ** 2)))
            self.peak = float(np.max(np.abs(out)))
            dec = math.exp(-n / (0.3 * self.sr))
            self.hold_l = max(float(np.max(np.abs(out[:, 0]))), self.hold_l * dec)
            self.hold_r = max(float(np.max(np.abs(out[:, 1]))), self.hold_r * dec)
            self._meter_ring(bstart, n, self.rms_l ** 2 * n, self.rms_r ** 2 * n, self.peak)
            self._scope_write(out)
        return out

    def _scope_write(self, x):
        n = min(len(x), 8192)
        w = self.scope_w & 8191
        a = min(n, 8192 - w)
        self.scope[w:w + a] = x[len(x) - n:len(x) - n + a]
        if n > a:
            self.scope[:n - a] = x[len(x) - n + a:]
        self.scope_w += n

    def scope_tail(self, n: int = 2048) -> np.ndarray:
        """Most recent n output samples (n, 2) float32, oldest first."""
        w = self.scope_w & 8191
        idx = (np.arange(w - n, w)) & 8191
        return self.scope[idx]

    def _meter_ring(self, bstart, n, ssl, ssr, pk):
        b = self.mblk & 255
        self.m_ssl[b], self.m_ssr[b], self.m_n[b], self.m_pk[b], self.m_s[b] = ssl, ssr, n, pk, bstart
        self.mblk += 1

    def read_meters(self, since: int):
        """(rmsL, rmsR, peak, last_block_start_sample, new_since) over blocks written since `since`."""
        now = self.mblk
        k = min(now - since, 255)
        if k <= 0:
            return None
        idx = np.arange(now - k, now) & 255
        n = self.m_n[idx].sum()
        if n <= 0:
            return None
        return (math.sqrt(self.m_ssl[idx].sum() / n), math.sqrt(self.m_ssr[idx].sum() / n),
                float(self.m_pk[idx].max()), int(self.m_s[idx[-1]]), now)
