"""Make a render safe to hear on headphones, and prove it.

finish(): a 25 Hz high-pass (nothing below it is music here), the DC removed, gain to a loudness
target (TARGET_LUFS unless asked for another), then a final lookahead limiter so the TRUE peak stays
under CEILING_DB dBTP (goal loop iter16: its detector looks at the signal oversampled 4x, so the
peaks between samples that a DAC or an mp3 encoder rebuilds are caught too). check(): the numbers
that must hold for every render saved: true peak <= -1 dBTP, |DC| < 1e-4, integrated loudness
within 1 LU of the target, little energy below 25 Hz, no piercing top (energy above 10 kHz).
limiter report (finish(..., report=True), and every write()): the most and the mean gain reduction
(dB) and the share of the time the limiter works (taking off more than 0.1 dB).

    python -m sonic_bin.tools.safe_render check a.wav b.wav     check WAVs already written
"""
from __future__ import annotations

import sys

import numpy as np
from scipy import signal

TARGET_LUFS = -15.0
LUFS_TOL = 1.0              # check(): the integrated loudness within this many LU of the target
LUFS_RANGE = (TARGET_LUFS - LUFS_TOL, TARGET_LUFS + LUFS_TOL)
CEILING_DB = -1.0           # dBTP
OVERSAMPLE = 4              # the true-peak detector (ITU-R BS.1770's 4x)
ENGAGED_DB = 0.1            # the limiter "works" where it takes off more than this
LOOKAHEAD_S = 0.005
RELEASE_S = 0.12
MAX_SUB_SHARE = 0.01        # energy below 25 Hz, share of all
MAX_AIR_SHARE = 0.03        # energy above 10 kHz, share of all (piercing highs)


def _oversampled_peak(x: np.ndarray) -> np.ndarray:
    """Per sample, the largest |value| the signal reaches from it to the next (both channels),
    from a 4x oversampled copy: where the true peaks are."""
    up = signal.resample_poly(x, OVERSAMPLE, 1, axis=0)[: len(x) * OVERSAMPLE]
    return np.maximum(np.abs(up).reshape(len(x), OVERSAMPLE, -1).max(axis=(1, 2)), np.abs(x).max(axis=1))


def true_peak_db(x: np.ndarray) -> float:
    x = np.asarray(x, np.float64)
    x = x if x.ndim == 2 else x[:, None]
    return float(20 * np.log10(max(float(_oversampled_peak(x).max()), 1e-12)))


def _limit(x: np.ndarray, sr: int, ceiling: float) -> tuple[np.ndarray, np.ndarray]:
    """Lookahead true-peak limiter: the gain glides down over LOOKAHEAD_S before each peak (a ramp,
    not a step: a step clicks, 5 Dec), recovers over RELEASE_S. Returns (output, gain)."""
    L = max(1, int(LOOKAHEAD_S * sr))
    peak = _oversampled_peak(x)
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
    over = true_peak_db(y) - 20 * np.log10(ceiling)
    if over > 0:                                # a last guard (the gain's ramp between samples): scale, never clip
        y = y * 10 ** (-(over + 0.01) / 20)
        g = g * 10 ** (-(over + 0.01) / 20)
    return y, g


def limiter_report(g: np.ndarray) -> dict:
    """The limiter's work: the most and mean gain reduction (dB, over the whole render) and the share
    of the time it takes off more than ENGAGED_DB."""
    gr = np.maximum(0.0, -20 * np.log10(np.maximum(g, 1e-12)))    # dB taken off (0, never -0)
    return {"gr_max_db": round(float(gr.max()), 2), "gr_mean_db": round(float(gr.mean()), 3),
            "engaged": round(float((gr > ENGAGED_DB).mean()), 4)}


def finish(x: np.ndarray, sr: int, lufs: float = TARGET_LUFS, report: bool = False):
    """The finished render; with report=True, (render, limiter_report)."""
    from ..ears.features import loudness
    x = np.asarray(x, np.float64)
    sos = signal.butter(4, 25.0, "highpass", fs=sr, output="sos")
    x = signal.sosfiltfilt(sos, x, axis=0)
    x = x - x.mean(axis=0)
    ceiling = 10 ** (CEILING_DB / 20)
    g = np.ones(len(x))                       # the limiter's gain: what it took off
    now = loudness(x, sr, sr // 10)["integrated"]
    if now is not None:
        src, gain_db = x, lufs - now
        for _ in range(4):                    # the limiter takes a little loudness: aim again, from the source
            x, g = _limit(src * 10 ** (gain_db / 20), sr, ceiling)
            got = loudness(x, sr, sr // 10)["integrated"]
            if got is None or abs(got - lufs) < 0.3:
                break
            gain_db += lufs - got
    return (x, limiter_report(g)) if report else x


def check(x: np.ndarray, sr: int, lufs_target: float = TARGET_LUFS) -> dict:
    from ..ears.features import edge_shares, loudness
    x = np.asarray(x, np.float64)
    peak_db = 20 * np.log10(max(np.abs(x).max(), 1e-12))
    tp_db = true_peak_db(x)
    dc = float(np.abs(x.mean(axis=0)).max())
    lufs = loudness(x, sr, sr // 10)["integrated"]
    sub, air = edge_shares(x, sr)                    # the same measure Ears and the s4 critic use
    ok = {"peak": bool(tp_db <= CEILING_DB + 1e-3), "dc": bool(dc < 1e-4),
          "loudness": bool(lufs is not None and abs(lufs - lufs_target) <= LUFS_TOL),
          "sub": bool(sub <= MAX_SUB_SHARE), "air": bool(air <= MAX_AIR_SHARE)}
    return {"peak_db": round(float(peak_db), 2), "true_peak_db": round(tp_db, 2), "dc": dc, "lufs": None if lufs is None else round(lufs, 2),
            "sub_share": round(sub, 5), "air_share": round(air, 5), "ok": ok, "pass": all(ok.values())}


def write(path, x: np.ndarray, sr: int, lufs: float = TARGET_LUFS) -> dict:
    """finish, check, and write only if it passes (else raise: fix it before saving). The check's
    numbers, with the limiter's report under "limiter"."""
    from scipy.io import wavfile
    y, rep = finish(x, sr, lufs, report=True)
    c = check(y, sr, lufs)
    c["limiter"] = rep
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
        print(f"{'PASS' if c['pass'] else 'FAIL'}  {p}  peak {c['peak_db']} dBFS, true peak {c['true_peak_db']} dBTP, {c['lufs']} LUFS, dc {c['dc']:.1e}, "
              f"<25 Hz {c['sub_share']:.2%}, >10 kHz {c['air_share']:.2%}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
