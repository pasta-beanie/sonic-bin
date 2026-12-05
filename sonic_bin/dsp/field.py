"""The field-recording bed (5 Dec, ambient): real-world air under the synths.

Recordings live in media/externals/ (not in git: other people's recordings, and big). load() decodes
one with ffmpeg to 48 kHz stereo, keeps at most MAX_S seconds of it (from a quiet-ish middle part),
and caches the result as .npy next to it: always called while a piece is being BUILT (setup, the
breeder, the main thread), never on the audio thread. A missing file is no error: the bed is
simply silent (the Pi may not have the recordings).

FieldBed plays the buffer as a seamless loop (an equal-power crossfade of XFADE_S across the
seam), band-passed (a stateful filter: exact at any block size), drifting slowly left and right,
with a little soft saturation (warmth) so it glues under the synths. It holds until released and
its level follows a Line (the weather), like the drone and the pad.
"""
from __future__ import annotations

import math
import subprocess
from pathlib import Path

import numpy as np
from scipy import signal

from .automation import HOLD, Held, Line

ROOT = Path(__file__).resolve().parents[2]
FIELD_DIR = ROOT / "media" / "externals"
CACHE = FIELD_DIR / ".cache"
SR = 48000
MAX_S = 90.0
XFADE_S = 6.0
_BUFS: dict = {}


def available() -> list[str]:
    """The recordings there are, by a short name: the file's first words after "Ambience, " (forest, office ...)."""
    return sorted(short(p) for p in FIELD_DIR.glob("*.mp3")) + sorted(short(p) for p in FIELD_DIR.glob("*.wav"))


def short(p: Path) -> str:
    words = [w.strip().lower() for w in p.stem.split(",")]
    words = [w for w in words if w and w != "ambience"]
    return words[0].replace(" ", "_") if words else p.stem.lower()


def _file(name: str) -> Path | None:
    for p in sorted(FIELD_DIR.glob("*.*")):
        if p.suffix.lower() in (".mp3", ".wav", ".flac") and short(p) == name:
            return p
    return None


def load(name: str, sr: int = SR) -> np.ndarray | None:
    """The recording `name` as (n, 2) float32 at sr, or None if there is no such recording."""
    key = (name, sr)
    if key in _BUFS:
        return _BUFS[key]
    p = _file(name) if name else None
    buf = None
    if p is not None:
        cached = CACHE / f"{name}_{sr}.npy"
        try:
            buf = np.load(cached)
        except (OSError, ValueError):
            try:
                raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(p), "-f", "f32le", "-ac", "2",
                                      "-ar", str(sr), "-"], check=True, capture_output=True, timeout=120).stdout
                x = np.frombuffer(raw, np.float32).reshape(-1, 2)
                n = int(MAX_S * sr)
                if len(x) > n:                               # the quietest stretch: fewest sudden events
                    hop = sr * 5
                    starts = range(0, len(x) - n, hop)
                    peaks = [float(np.abs(x[s:s + n:64]).max()) for s in starts]
                    s0 = list(starts)[int(np.argmin(peaks))]
                    x = x[s0:s0 + n]
                x = x - x.mean(axis=0)
                x = (x / max(1e-6, float(np.sqrt((x ** 2).mean())) * 6.0)).astype(np.float32)   # RMS about -16 dBFS
                CACHE.mkdir(parents=True, exist_ok=True)
                np.save(cached, x)
                buf = x
            except (OSError, subprocess.SubprocessError, ValueError):
                buf = None
    _BUFS[key] = buf
    return buf


_NOISE: dict = {}


def noise(sr: int = SR, seconds: float = 20.0) -> np.ndarray:
    """A fixed stereo white-noise buffer (left and right independent), the same every run: FieldBed
    band-passes it into the drone's low rumble (goal loop iter08). Built once per sample rate, while a
    piece is being built, never on the audio thread."""
    b = _NOISE.get(sr)
    if b is None:
        b = _NOISE[sr] = np.random.default_rng(20261205).standard_normal((int(seconds * sr), 2)).astype(np.float32)
    return b


class FieldBed(Held):
    kind = "field"
    stereo = True

    def __init__(self, start, layer, gl, gr, buf, sr, amp, band=(200.0, 6000.0), attack=0, warmth=0.3,
                 drift_s=70.0, rng=None, level=1.0, drift=0.35):
        self.start, self.length, self.layer = start, HOLD, layer
        self.gl, self.gr, self.off_l, self.off_r = gl, gr, 0, 0
        self.amp = float(amp)
        self.buf = buf
        self.attack, self.rel = float(max(1, attack)), 1.0
        self.lv = Line(level)
        rng = rng or np.random.default_rng(0)
        n = 0 if buf is None else len(buf)
        self.X = int(min(XFADE_S * sr, n // 4))
        self.P = max(1, n - self.X)                              # the loop's period
        self.off = int(rng.integers(0, self.P)) if n else 0       # each bed starts somewhere else in it
        lo, hi = float(band[0]), float(min(band[1], 0.45 * sr))
        self.sos = signal.butter(4, [lo, max(lo * 1.5, hi)], btype="band", fs=sr, output="sos")   # 24 dB/oct (was 12: goal loop iter04b, with the bed's top at 3.5 kHz in organism.py)
        self.zi = np.zeros((self.sos.shape[0], 2, 2))
        self.warmth = float(warmth)
        self.dw = 2 * math.pi / max(1.0, drift_s * sr)
        self.dph = float(rng.uniform(0, 2 * math.pi))
        self.drift = float(drift)                                # how far it drifts left and right (0: centred)

    def render_stereo(self, out, t0, n, gain, tmp1, tmp2):
        if self.buf is None:
            return
        t = np.arange(t0, t0 + n, dtype=np.int64)
        p = (t + self.off) % self.P
        y = self.buf[p].astype(np.float64)
        X = self.X
        seam = p < X                                             # the crossfade across the seam
        if X and seam.any():
            q = p[seam]
            w = q / X * (math.pi / 2)
            y[seam] = (self.buf[q] * np.sin(w)[:, None] + self.buf[q + self.P] * np.cos(w)[:, None])
        y, self.zi = signal.sosfilt(self.sos, y, axis=0, zi=self.zi)
        if self.warmth > 0:
            d = 1.0 + 2.0 * self.warmth
            y = np.tanh(d * y) / d
        tf = t.astype(np.float64)
        drift = self.drift * np.sin(self.dw * tf + self.dph)    # slowly left and right
        e = self.env(tf) * (self.amp * gain)
        out[:, 0] += y[:, 0] * (1.0 - drift) * e * self.gl
        out[:, 1] += y[:, 1] * (1.0 + drift) * e * self.gr
