"""Sensors: the instrument listening to itself.

Each control tick (25 per second of music time) the Sensor set reads the most
recent window of sound (the master output, and each layer before the bus) and
measures six things, each normalised to 0-1 and smoothed:

  loudness    RMS level         -60 dBFS -> 0,   -6 dBFS -> 1
  density     onsets per second  0 -> 0, ~6/s -> 0.63, many -> 1
  brightness  spectral centroid  100 Hz -> 0,  10 kHz -> 1  (log scale)
  roughness   sensory dissonance of the strongest partials (Sethares / Plomp-Levelt)
  silence     share of the recent past below -60 dBFS
  novelty     how different the current spectrum is from the recent average

Everything registers on a SensorBus (name, value, engine time), which regulators
read and which the OSC-in source will also write to (Phase 7).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy import signal

SENSORS = ("loudness", "density", "brightness", "roughness", "silence", "novelty")
DEFAULT_TAU = {"loudness": 0.5, "density": 2.0, "brightness": 1.0, "roughness": 1.0, "silence": 3.0, "novelty": 2.0}
WINDOW = 8192          # samples heard per tick (170 ms); the spectrum uses the newest NFFT
NFFT = 4096


@dataclass
class Reading:
    value: float
    t: float          # engine time (s) of the end of the window it measures
    source: str = "internal"


class SensorBus:
    """Every sensor in one place: name -> latest Reading."""

    def __init__(self):
        self.readings: dict[str, Reading] = {}

    def write(self, name: str, value: float, t: float, source: str = "internal"):
        v = float(value)
        if not math.isfinite(v):
            return
        self.readings[name] = Reading(min(1.0, max(0.0, v)), t, source)

    def get(self, name: str, default: float | None = None) -> float | None:
        r = self.readings.get(name)
        return default if r is None else r.value

    def snapshot(self) -> dict:
        return {k: r.value for k, r in self.readings.items()}


class _Raw:
    """Instantaneous measurements of one signal window (before smoothing)."""

    win = np.hanning(NFFT)
    freqs = np.fft.rfftfreq(NFFT, 1 / 48000)
    edges = None

    def __init__(self, sr: int):
        self.sr = sr
        self.freqs = np.fft.rfftfreq(NFFT, 1 / sr)
        e = np.geomspace(40, min(16000, sr / 2), 25)
        self.band_idx = np.clip(np.searchsorted(self.freqs, e), 1, len(self.freqs) - 1)
        self.audible = (self.freqs >= 30) & (self.freqs <= min(20000, sr / 2))
        self.hp = signal.butter(4, 1000, btype="highpass", fs=sr, output="sos")

    def measure(self, x: np.ndarray, prev_tail_db: np.ndarray | None):
        """x: mono window. Returns dict of raw values and the frame-energy tail for onset tracking."""
        newest = x[-NFFT:]                       # loudness and audibility: the same 85 ms as the spectrum
        ms = float(np.mean(newest * newest))
        rms_db = 10 * math.log10(ms + 1e-14)
        # onsets, judged two ways so sustained low chords (whose summed waveform swells
        # periodically) are never mistaken for attacks:
        #   above 1 kHz on 2.5 ms frames (clicks, noise, air), and
        #   broadband on 10 ms frames against the previous 80 ms (tones, thumps)
        # frames are aligned to the END of the window, so each tick's new samples are whole frames
        hop = 120
        nf = len(x) // hop
        fe = 10 * np.log10((x[len(x) - nf * hop:].reshape(nf, hop) ** 2).mean(1) + 1e-14)
        hpx = signal.sosfilt(self.hp, x)
        fh = 10 * np.log10((hpx[len(x) - nf * hop:].reshape(nf, hop) ** 2).mean(1) + 1e-14)
        nb = len(x) // 480
        fb = 10 * np.log10((x[len(x) - nb * 480:].reshape(nb, 480) ** 2).mean(1) + 1e-14)
        # silence share of the window
        quiet = float(np.mean(fe[-int(0.085 * self.sr) // hop:] < -60))
        spec = np.abs(np.fft.rfft(x[-NFFT:] * self.win)) * (2 / self.win.sum())
        P = spec ** 2
        Pa = P[self.audible]
        fa = self.freqs[self.audible]
        tot = Pa.sum()
        centroid = float((Pa * fa).sum() / tot) if tot > 1e-14 else None
        cs = np.concatenate([[0], np.cumsum(P)])
        bands = np.log10(np.maximum(cs[self.band_idx[1:]] - cs[self.band_idx[:-1]], 1e-14))
        rough = roughness(spec, self.freqs) if tot > 1e-12 else 0.0
        return {"rms_db": rms_db, "frames_db": fe, "frames_hp": fh, "frames_10ms": fb, "quiet": quiet,
                "centroid": centroid, "bands": bands,
                "rough": rough, "silent": rms_db < -70}


def roughness(mag: np.ndarray, freqs: np.ndarray, n_peaks: int = 14) -> float:
    """Sensory roughness of the strongest spectral peaks (Sethares' fit of Plomp-Levelt),
    normalised by the peaks' total energy, so it measures dissonance, not loudness."""
    m = mag.copy()
    m[freqs < 25] = 0
    if m.max() <= 0:
        return 0.0
    # local maxima
    pk = np.flatnonzero((m[1:-1] > m[:-2]) & (m[1:-1] >= m[2:])) + 1
    if len(pk) < 2:
        return 0.0
    pk = pk[np.argsort(m[pk])[::-1][:n_peaks]]
    pk = pk[m[pk] > m[pk].max() * 0.03]
    if len(pk) < 2:
        return 0.0
    f = freqs[pk]
    a = m[pk]
    i, j = np.triu_indices(len(f), 1)
    fmin = np.minimum(f[i], f[j])
    df = np.abs(f[i] - f[j])
    s = 0.24 / (0.0207 * fmin + 18.96)
    d = a[i] * a[j] * (np.exp(-3.51 * s * df) - np.exp(-5.75 * s * df))
    return float(d.sum() / ((a ** 2).sum() + 1e-12))


@dataclass
class SensorSet:
    """Smoothed sensors for one signal (master or a layer)."""

    sr: int
    tick_s: float
    tau: dict = field(default_factory=lambda: dict(DEFAULT_TAU))
    values: dict = field(default_factory=dict)

    def __post_init__(self):
        self.raw = _Raw(self.sr)
        self.avg_bands = None
        self.onset_rate = 0.0
        self.last_frames = None
        self.values = {k: 0.0 for k in SENSORS}
        self.values["silence"] = 1.0
        self._seen = 0

    def _smooth(self, key, target):
        a = 1 - math.exp(-self.tick_s / max(1e-3, self.tau.get(key, 1.0)))
        self.values[key] += a * (target - self.values[key])

    def update(self, window: np.ndarray, new_samples: int) -> dict:
        """window: the most recent WINDOW samples (mono); new_samples: how many are new since last tick."""
        r = self.raw.measure(window, self.last_frames)
        # onsets among the new frames only
        fh, fb = r["frames_hp"], r["frames_10ms"]
        hits = []
        start = len(fh) - max(1, new_samples // 120)
        for idx in range(max(8, start), len(fh)):
            if fh[idx] > -58 and fh[idx] - fh[idx - 4:idx].max() > 9:
                if not hits or idx - hits[-1] > 6:
                    hits.append(idx)
        start_b = len(fb) - max(1, new_samples // 480)
        for jdx in range(max(8, start_b), len(fb)):
            if fb[jdx] > -55 and fb[jdx] - fb[jdx - 8:jdx].max() > 10:
                at = jdx * 4
                if all(abs(at - h) > 10 for h in hits):
                    hits.append(at)
        count = len(hits)
        rate = count / max(new_samples / self.sr, 1e-6)
        self.onset_rate += (1 - math.exp(-self.tick_s / self.tau["density"])) * (rate - self.onset_rate)
        loud = min(1.0, max(0.0, (r["rms_db"] + 60) / 54))
        self._smooth("loudness", loud)
        self.values["density"] = 1 - math.exp(-self.onset_rate / 6.0)
        if r["centroid"] is not None and not r["silent"]:
            b = math.log2(max(r["centroid"], 100) / 100) / math.log2(100)
            self._smooth("brightness", min(1.0, max(0.0, b)))
            self._smooth("roughness", min(1.0, math.tanh(r["rough"] * 6)))
        self._smooth("silence", r["quiet"])
        bands = r["bands"]
        if self.avg_bands is None:
            self.avg_bands = bands.copy()
        if not r["silent"]:
            a = bands - bands.mean()
            b = self.avg_bands - self.avg_bands.mean()
            dist = 1 - float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))
            self._smooth("novelty", min(1.0, max(0.0, dist * 1.5)))
            k = 1 - math.exp(-self.tick_s / 8.0)
            self.avg_bands += k * (bands - self.avg_bands)
        else:
            self._smooth("novelty", 0.0)
        return self.values
