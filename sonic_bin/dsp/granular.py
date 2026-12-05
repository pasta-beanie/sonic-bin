"""A granular cloud (5 Dec): many short Hann-windowed grains of a bell-like tone, scattered in time,
pitch (unison, a fifth, an octave) and across the stereo field, optionally played backwards so each
cloud swells up into its end instead of dying away. Modelled on an Ableton Granulator patch (a
reversed F#4 + G4 cloud through a high shimmer, an echo and a big reverb).

Nothing is pre-rendered. __init__ draws only the grain schedule (where each grain starts, which
moment of the source it reads, its pitch and its pan), from its own seeded rng; render_stereo()
then computes just the four or five grains that overlap the block asked for. The source is
analytic (three decaying harmonics: 1x, 2x, 3x the note, dying at 1.5, 2.8 and 4.5 per second;
harmonics at or above CEILING_HZ are left out, so nothing aliases) or, optionally, a preloaded
1-D array (an external WAV) read with linear interpolation.

reverse=True mirrors every grain in the cloud (start -> length - (start + grain)) and reads each
grain's source backwards: the same as reversing the whole bounced cloud, with no buffer.

The level is set by the expected grain overlap (sqrt(grain_ms x density / 1000)), not by scanning
the cloud, and the shimmer (the cloud plus `shimmer` x its 2.5 kHz high-pass) is a stateful
filter, so the output is the same at any block size.
"""
from __future__ import annotations

import math

import numpy as np
from scipy import signal

from .chip import CEILING_HZ

HARMONICS = ((1.0, 1.0, 1.5), (2.0, 0.5, 2.8), (3.0, 0.25, 4.5))   # (multiple, amplitude, decay per second)
PITCH_RATIOS = (1.0, 1.0, 1.5, 2.0)
SHIMMER_HZ = 2500.0
_SOS: dict = {}


def shimmer_sos(sr: int) -> np.ndarray:
    """The shimmer's 2nd-order 2.5 kHz high-pass, designed once per sample rate (not on the audio thread twice)."""
    s = _SOS.get(sr)
    if s is None:
        s = _SOS[sr] = signal.butter(2, SHIMMER_HZ, btype="high", fs=sr, output="sos")
    return s


class GranularCloud:
    kind = "granular"
    stereo = True
    __slots__ = ("start", "length", "layer", "gl", "gr", "off_l", "off_r", "amp", "sr", "hz", "G",
                 "gstart", "src0", "step", "pl", "pr", "reverse", "harm", "source", "shimmer", "sos", "zi",
                 "norm")

    def __init__(self, start, length, layer, gl, gr, hz, sr, amp, grain_ms=140.0, density_hz=28.0,
                 scan_jitter=0.15, src_s=4.0, reverse=True, shimmer=0.6, pitch_ratios=PITCH_RATIOS,
                 source=None, rng=None):
        self.start, self.length, self.layer = start, int(length), layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, 0, 0
        self.amp, self.sr, self.hz = float(amp), sr, float(hz)
        self.reverse = bool(reverse)
        self.shimmer = float(shimmer)
        L = self.length
        G = self.G = max(2, int(grain_ms / 1000.0 * sr))
        hop = max(1, int(sr / max(0.1, float(density_hz))))
        self.source = None if source is None else np.asarray(source, np.float64).ravel()
        n_src = len(self.source) if self.source is not None else int(src_s * sr)
        pos = np.arange(0, max(0, L - G), hop, dtype=np.int64)
        rng = rng or np.random.default_rng(0)
        k = len(pos)
        jitter = rng.uniform(-scan_jitter, scan_jitter, k)
        ratio = np.asarray(pitch_ratios, np.float64)[rng.integers(0, len(pitch_ratios), k)]
        pan = rng.uniform(0.15, 0.85, k)
        c = ((pos / L * 0.5 + jitter) * (n_src - G)).astype(np.int64)
        c = np.clip(c, 0, max(0, n_src - G - 1))
        ls = np.minimum((G * ratio).astype(np.int64), n_src - c)    # the slice a grain stretches (shorter at the end)
        ok = ls >= 2
        pos, c, ls, pan = pos[ok], c[ok], ls[ok], pan[ok]
        if self.reverse:
            pos = L - (pos + G)
        order = np.argsort(pos, kind="stable")
        self.gstart = pos[order]
        self.src0 = c[order].astype(np.float64)                     # first source sample the grain reads
        self.step = (ls[order] - 1).astype(np.float64) / (G - 1)    # source samples per output sample
        self.pl, self.pr = (1.0 - pan[order]) * gl, pan[order] * gr
        self.harm = HARMONICS                                       # pruned per grain by its pitch (_grain)
        self.norm = 1.0 / max(1.0, math.sqrt(grain_ms * density_hz / 1000.0))
        self.sos = shimmer_sos(sr) if self.shimmer else None
        self.zi = np.zeros((self.sos.shape[0], 2, 2)) if self.sos is not None else None

    def _grain(self, j: int, k: np.ndarray) -> np.ndarray:
        """Grain j at its own sample positions k (0..G-1, as written: reversal is done by the caller)."""
        G = self.G
        w = 0.5 - 0.5 * np.cos(2.0 * math.pi * k / (G - 1))              # np.hanning(G)
        x = self.src0[j] + k * self.step[j]                                # source position, samples
        if self.source is not None:
            s = np.interp(x, np.arange(len(self.source)), self.source)
        else:
            ratio = self.step[j]                                           # the grain's pitch ratio
            t = x / self.sr
            s = np.zeros(len(k))
            for m, a, d in self.harm:
                if m * self.hz * ratio >= CEILING_HZ:                   # heard at m x hz x pitch: above the ceiling, out
                    continue
                s += a * np.sin(2.0 * math.pi * self.hz * m * t) * np.exp(-d * t)
        return s * w

    def render_stereo(self, out, t0, n, gain, tmp1, tmp2):
        """Add the cloud's samples [t0, t0 + n) (its own time) to out (n, 2), times `gain`."""
        G = self.G
        lo = np.searchsorted(self.gstart, t0 - G, side="right")
        hi = np.searchsorted(self.gstart, t0 + n, side="left")
        y = np.zeros((n, 2))
        for j in range(lo, hi):
            p = int(self.gstart[j])
            a, b = max(t0, p), min(t0 + n, p + G)
            if b <= a:
                continue
            idx = np.arange(a - p, b - p, dtype=np.float64)
            k = (G - 1) - idx if self.reverse else idx
            g = self._grain(j, k)
            y[a - t0:b - t0, 0] += g * self.pl[j]
            y[a - t0:b - t0, 1] += g * self.pr[j]
        if self.sos is not None:
            hp, self.zi = signal.sosfilt(self.sos, y, axis=0, zi=self.zi)
            y += self.shimmer * hp
        out += y * (self.amp * self.norm * gain)
