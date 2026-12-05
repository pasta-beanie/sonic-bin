"""Make a render safe to hear on headphones, and prove it.

finish(): a 25 Hz high-pass (nothing below it is music here), the DC removed, gain to TARGET_LUFS,
then a final lookahead limiter so no sample passes CEILING_DB. check(): the numbers that must hold
for every render saved: peak <= -1 dBFS, |DC| < 1e-4, integrated loudness -16..-14 LUFS, little
energy below 25 Hz, no piercing top (energy above 10 kHz).

    python -m sonic_bin.tools.safe_render check a.wav b.wav     check WAVs already written
"""
from __future__ import annotations

import sys

import numpy as np
from scipy import signal

TARGET_LUFS = -15.0
LUFS_RANGE = (-16.0, -14.0)
CEILING_DB = -1.0
LOOKAHEAD_S = 0.005
RELEASE_S = 0.12
MAX_SUB_SHARE = 0.01        # energy below 25 Hz, share of all
MAX_AIR_SHARE = 0.03        # energy above 10 kHz, share of all (piercing highs)


def _limit(x: np.ndarray, sr: int, ceiling: float) -> np.ndarray:
    """Lookahead peak limiter: the gain glides down over LOOKAHEAD_S before each peak (a ramp,
    not a step: a step clicks, 5 Dec), recovers over RELEASE_S."""
    L = max(1, int(LOOKAHEAD_S * sr))
    peak = np.abs(x).max(axis=1)
    need = np.minimum(1.0, ceiling / np.maximum(peak, 1e-12))
    # a running minimum 2L ahead, then (below) averaged over the last L+1 samples: every sample
    # averaged at a peak already holds that peak's gain, so the gain is down by the peak, ramped
    padded = np.concatenate([need, np.ones(2 * L)])
    ahead = np.lib.stride_tricks.sliding_window_view(padded, 2 * L + 1).min(axis=1)[:len(need)]
    # release: the gain climbs back no faster than 1/RELEASE_S (one-pole on the way up)
    a = np.exp(-1.0 / (RELEASE_S * sr))
    g = np.empty_like(ahead)
    cur = 1.0
    for i, v in enumerate(ahead):
        cur = v if v < cur else v + (cur - v) * a
        g[i] = cur
    c = np.concatenate([[0.0], np.cumsum(np.concatenate([np.ones(L), g]))])
    g = (c[L + 1:] - c[:-L - 1]) / (L + 1)                  # mean of g[i-L .. i] (ones before the start)
    y = x * g[:, None]
    return np.clip(y, -ceiling, ceiling)        # a last guard against rounding


def finish(x: np.ndarray, sr: int, lufs: float = TARGET_LUFS) -> np.ndarray:
    from ..ears.features import loudness
    x = np.asarray(x, np.float64)
    sos = signal.butter(4, 25.0, "highpass", fs=sr, output="sos")
    x = signal.sosfiltfilt(sos, x, axis=0)
    x = x - x.mean(axis=0)
    ceiling = 10 ** (CEILING_DB / 20)
    for _ in range(4):                        # the limiter takes a little loudness: aim again
        now = loudness(x, sr, sr // 10)["integrated"]
        if now is None:
            break
        x = _limit(x * 10 ** ((lufs - now) / 20), sr, ceiling)
        if abs(loudness(x, sr, sr // 10)["integrated"] - lufs) < 0.3:
            break
    return x


def check(x: np.ndarray, sr: int) -> dict:
    from ..ears.features import loudness
    x = np.asarray(x, np.float64)
    peak_db = 20 * np.log10(max(np.abs(x).max(), 1e-12))
    dc = float(np.abs(x.mean(axis=0)).max())
    lufs = loudness(x, sr, sr // 10)["integrated"]
    f, P = signal.welch(x.mean(axis=1), sr, nperseg=1 << 15)
    tot = P.sum() + 1e-30
    sub, air = float(P[f < 25].sum() / tot), float(P[f > 10000].sum() / tot)
    ok = {"peak": bool(peak_db <= CEILING_DB + 1e-3), "dc": bool(dc < 1e-4),
          "loudness": bool(lufs is not None and LUFS_RANGE[0] <= lufs <= LUFS_RANGE[1]),
          "sub": bool(sub <= MAX_SUB_SHARE), "air": bool(air <= MAX_AIR_SHARE)}
    return {"peak_db": round(float(peak_db), 2), "dc": dc, "lufs": None if lufs is None else round(lufs, 2),
            "sub_share": round(sub, 5), "air_share": round(air, 5), "ok": ok, "pass": all(ok.values())}


def write(path, x: np.ndarray, sr: int) -> dict:
    """finish, check, and write only if it passes (else raise: fix it before saving)."""
    from scipy.io import wavfile
    y = finish(x, sr)
    c = check(y, sr)
    if not c["pass"]:
        raise ValueError(f"{path}: fails the safety check {c}")
    wavfile.write(str(path), sr, y.astype(np.float32))
    return c


def main(argv=None):
    from scipy.io import wavfile
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] != "check":
        print(__doc__)
        return 1
    bad = 0
    for p in argv[1:]:
        sr, x = wavfile.read(p)
        x = x.astype(np.float64) / (32768.0 if x.dtype.kind == "i" else 1.0)
        c = check(x if x.ndim == 2 else np.stack([x, x], 1), sr)
        bad += not c["pass"]
        print(f"{'PASS' if c['pass'] else 'FAIL'}  {p}  peak {c['peak_db']} dBFS, {c['lufs']} LUFS, dc {c['dc']:.1e}, "
              f"<25 Hz {c['sub_share']:.2%}, >10 kHz {c['air_share']:.2%}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
