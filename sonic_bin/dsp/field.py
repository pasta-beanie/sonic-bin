"""The field-recording bed (5 Dec, ambient): real-world air under the synths.

Recordings live in media/externals/ and, since 6 Dec, Ben's sample folder sonic_bin/samples/incoming/long/
(neither in git: other people's recordings, and big). Each is known by a short name (short()): an
"Ambience, Forest, ..." file is "forest" (as before), an Epidemic Sound file ("ES_Ice, Misc, Designed,
Ice Cold Wind, Sci-Fi - Epidemic Sound") by its longest descriptive part, "ice_cold_wind". load() decodes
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

import functools
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from scipy import signal

from .automation import HOLD, Held, Line

ROOT = Path(__file__).resolve().parents[2]
FIELD_DIR = ROOT / "media" / "externals"
SAMPLE_DIR = ROOT / "sonic_bin" / "samples" / "incoming" / "long"     # Ben's long samples (6 Dec)
FIELD_DIRS = (FIELD_DIR, SAMPLE_DIR)                                  # the first holding a name wins
AUDIO = (".mp3", ".wav", ".flac", ".aif", ".aiff")
CACHE = FIELD_DIR / ".cache"
SR = 48000
MAX_S = 90.0
XFADE_S = 6.0
_BUFS: dict = {}


def _files() -> dict:
    """Short name -> file, over every folder (the first folder holding a name wins)."""
    found: dict = {}
    for d in FIELD_DIRS:
        try:
            paths = sorted(p for p in d.iterdir() if p.suffix.lower() in AUDIO and not p.name.startswith("."))
        except OSError:
            continue
        for p in paths:
            found.setdefault(short(p), p)
    return found


def available() -> list[str]:
    """The recordings there are, by their short names (forest, office, ice_cold_wind ...)."""
    return sorted(_files())


def short(p: Path) -> str:
    """A recording's short name: lower case, a-z 0-9 and _, at most 32 characters (a genome's name gene)."""
    stem = re.sub(r"\s*(\([^)]*\)|\[[^\]]*\])", "", p.stem)     # "(1)", "(Multimono)", "[a video id]": not the name
    stem = re.sub(r"\s*-\s*epidemic sound\s*$", "", stem, flags=re.I)
    words = [w.strip().lower() for w in stem.split(",")]
    if words and words[0].startswith("es_"):                           # Epidemic Sound: category, then tags
        tags = [w for w in words[1:] if w] or [words[0][3:]]
        pick = max(tags, key=lambda w: len(w.split()))                 # the longest tag (the first of equals)
    else:
        words = [w for w in words if w and w != "ambience"]
        pick = words[0] if words else stem.lower()
    parts = [w for w in re.split(r"[^a-z0-9]+", pick) if w]
    while len(parts) > 1 and len("_".join(parts)) > 32:              # too long: whole words off the end
        parts.pop()
    return "_".join(parts)[:32] or "recording"


def _file(name: str) -> Path | None:
    return _files().get(name)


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


@functools.lru_cache(maxsize=256)
def band_sos(lo: float, hi: float, sr: int) -> np.ndarray:
    """A bed's band-pass, 24 dB/oct (was 12: goal loop iter04b, with the bed's top at 3.5 kHz in
    organism.py). Designed once per band and kept: designing it at a swap's bar line, on the audio
    thread, made that block late (the clip at "new sound", 7 Dec). TexturePart.prepare designs a
    newcomer's band when it is built, on the main thread."""
    lo, hi = float(lo), float(min(hi, 0.45 * sr))
    sos = signal.butter(4, [lo, max(lo * 1.5, hi)], btype="band", fs=sr, output="sos")
    return sos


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
        self.sos = band_sos(float(band[0]), float(band[1]), int(sr)).copy()    # its own (sosfilt wants it writable)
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
