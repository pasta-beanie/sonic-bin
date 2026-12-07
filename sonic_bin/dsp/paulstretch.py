"""Paulstretch: a sound slowed many times over without changing its pitch, into a smooth, slowly
moving wash (goal loop iter13-14, 5 Dec: beds for the ambient world).

Credit: the algorithm is Paul Nasca's Paulstretch (public domain); this follows the numpy outline
of apply_paulstretch in beowulf-audio/ambient-gen (MIT). Written afresh here, numpy only.

How it works: overlapping windows of the source are read `stretch` times slower than they are
written; each window's spectrum keeps its magnitudes and gets random phases, so what's left is the
sound's colour without its attacks, smeared in time. Two differences from the original:
  seeded   every random phase comes from the rng given (the same seed renders the same bed);
  stereo   left and right get their own random phases, so the stretched layer is wide, not mono.
           `spread` (0..1) sets how far apart: the right's phase is the left's plus a random
           offset within +-spread x 180 degrees (1: fully independent sides). Below 1 both sides
           swell and fade together, so the image stays put instead of wandering (iter15k: 11
           sudden stereo flips with independent sides narrowed afterwards).

bed() builds a stretched bed from sonic-bin's own voices (dsp/pad.py): a held pad chord or a bell
on the drone's root, fifth and octave (`chord`: multiples of hz), rendered offline, stretched, and
scaled to the field recordings' RMS (about -16 dBFS, dsp/field.py) so it plays through FieldBed at
the same levels as the forest. Built while a piece is being built or a drone is made (the main
thread) and kept: ready() says whether one is there, so the audio thread only ever looks it up.
"""
from __future__ import annotations

import numpy as np

from .envelopes import MAX_BLOCK
from .pad import Bell, Pad

CHORD = ((1.0, 1.0), (1.5, 0.7), (2.0, 0.5))      # (multiple of hz, level): root, fifth, octave


def window(n: int) -> np.ndarray:
    """Nasca's window: (1 - x^2)^1.25 over x in -1..1 (smoother overlap than a Hann at 50 %)."""
    x = np.linspace(-1.0, 1.0, n)
    return np.clip(1.0 - x * x, 0.0, None) ** 1.25


def paulstretch(x: np.ndarray, sr: int, stretch: float, window_s: float, rng: np.random.Generator,
                spread: float = 1.0) -> np.ndarray:
    """x (n,) or (n, 2) stretched `stretch` times: (m, 2) float32, left and right with independent
    random phases (as far apart as `spread`). window_s: the analysis window (0.25-1 s: longer, smoother
    and slower; shorter keeps more grain)."""
    x = np.asarray(x, np.float64)
    if x.ndim == 1:
        x = np.stack([x, x], axis=1)
    n = max(16, int(window_s * sr) // 2 * 2)
    half = n // 2
    w = window(n)
    hop_in = half / float(stretch)
    x = np.concatenate([np.zeros((half, 2)), x, np.zeros((n, 2))])
    frames = int((len(x) - n) / hop_in)
    out = np.zeros((frames * half + n, 2))
    bins = n // 2 + 1
    pos = 0.0
    for k in range(frames):
        i = int(pos)
        seg = x[i:i + n] * w[:, None]
        mag = np.abs(np.fft.rfft(seg, axis=0))                       # (bins, 2)
        ph = rng.uniform(0.0, 2 * np.pi, (bins, 2))                   # each side its own phases: wide
        if spread < 1.0:
            ph[:, 1] = ph[:, 0] + (ph[:, 1] - np.pi) * spread         # the right: the left's, a little off
        y = np.fft.irfft(mag * np.exp(1j * ph), n, axis=0) * w[:, None]
        out[k * half:k * half + n] += y
        pos += hop_in
    return out[half:].astype(np.float32)                              # without the leading pad


def _voice(v, n: int) -> np.ndarray:
    buf = np.zeros(n)
    tmp = np.zeros(MAX_BLOCK)
    o = np.zeros(MAX_BLOCK)
    for t0 in range(0, n, MAX_BLOCK):
        m = min(MAX_BLOCK, n - t0)
        v.render(o, t0, m, tmp)
        buf[t0:t0 + m] = o[:m]
    return buf


def source(kind: str, hz: float, sr: int, seconds: float, rng: np.random.Generator, pad: dict | None = None,
           chord=CHORD) -> np.ndarray:
    """The sound to stretch, mono: 'pad' a held chord in the pad's voice, or 'bell' a bell on the
    chord's first tone an octave up, its second a moment later."""
    n = int(seconds * sr)
    pad = pad or {}
    if kind == "bell":
        x = _voice(Bell(0, n, None, 1, 1, 0, 0, 2 * hz * chord[0][0], sr, 1.0, rng=rng), n)
        d = int(0.6 * sr)
        x[d:] += 0.7 * _voice(Bell(0, n - d, None, 1, 1, 0, 0, 2 * hz * chord[1][0], sr, 1.0, rng=rng), n - d)
        return x
    x = np.zeros(n)
    fam = pad.get("family")
    if fam in ("fm", "resonator"):                  # the pad's own sound source (7 Dec, dsp/sources.py)
        from .sources import FMTone, ResonatorTone, mono
        k = {a: v for a, v in pad.items() if a in (("ratio", "index", "drift_s", "bloom", "bloom_s") if fam == "fm"
                                                    else ("ring_s", "spacing", "colour", "air"))}
        cls = FMTone if fam == "fm" else ResonatorTone
        for f, a in chord:
            v = cls(0, None, 1.0, 1.0, f * hz, sr, 1.0, attack=int(0.3 * sr), width=0.0,
                    bright=float(pad.get("bright", 0.4)), rng=rng, **k)
            x += a * mono(v, n)
        return x
    for f, a in chord:
        x += a * _voice(Pad(0, n, None, 1, 1, 0, 0, f * hz, sr, 1.0, pad.get("wave", "saw"), int(0.3 * sr),
                            int(0.3 * sr), float(pad.get("detune_cents", 8.0)), int(pad.get("copies", 3)),
                            float(pad.get("bright", 0.4)), rng), n)
    return x


_BEDS: dict = {}
KEEP = 4                     # beds kept (each ~16 MB: 45 s of stereo float32); a voice playing one holds its own


def _key(kind, hz, sr, stretch, window_s, seed, pad, spread):
    return (kind, round(float(hz), 3), int(sr), float(stretch), float(window_s), int(seed),
            tuple(sorted((pad or {}).items())), float(spread))


def ready(kind, hz, sr, stretch, window_s, seed, pad=None, spread=1.0) -> np.ndarray | None:
    """The bed if it has been built, else None (never builds: safe on the audio thread)."""
    return _BEDS.get(_key(kind, hz, sr, stretch, window_s, seed, pad, spread))


def bed(kind: str, hz: float, sr: int, stretch: float, window_s: float, seed: int, pad: dict | None = None,
        spread: float = 1.0, seconds: float = 4.0, chord=CHORD) -> np.ndarray:
    """A stretched bed (m, 2) float32 at the field recordings' RMS (FieldBed loops it), built once and kept."""
    key = _key(kind, hz, sr, stretch, window_s, seed, pad, spread)
    if key in _BEDS:
        return _BEDS[key]
    rng = np.random.default_rng(seed)
    y = paulstretch(source(kind, hz, sr, seconds, rng, pad, chord), sr, stretch, window_s, rng, spread)
    edge = int(0.5 * window_s * sr * stretch)                         # the stretched fade-in and -out: trimmed
    y = y[edge:len(y) - edge] if len(y) > 4 * edge else y
    y = y - y.mean(axis=0)
    y = (y / max(1e-9, float(np.sqrt((y.astype(np.float64) ** 2).mean())) * 6.0)).astype(np.float32)
    _BEDS[key] = y
    while len(_BEDS) > KEEP:
        _BEDS.pop(next(iter(_BEDS)))
    return y
