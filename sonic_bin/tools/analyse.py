"""Measurements used for self-verification.

    python -m sonic_bin.tools.analyse test_pattern [seconds]

Renders the piece offline through the live engine code and checks:
  - output safety: finite, peak <= -1 dBFS, no DC
  - every scheduled onset appears in the audio within +/-1 sample (per layer, soloed)
  - gate lengths are exact
  - the bus delay is exactly the reported latency
  - spectrum matches the piece's EXPECT block
  - render time per block vs the real-time budget
  - determinism (same seed -> bit-identical; block size does not change the output)
"""
from __future__ import annotations

import math
import sys

import numpy as np
from scipy import signal

from .offline import Render, render

CEIL = 10 ** (-1 / 20)


def dbfs(x: float) -> float:
    return 20 * math.log10(max(float(x), 1e-12))


# --- basic safety -------------------------------------------------------------
def basic(r: Render) -> dict:
    a = r.audio.astype(np.float64)
    finite = bool(np.isfinite(a).all())
    peak = float(np.max(np.abs(a))) if finite else float("inf")
    dc = np.abs(a.mean(axis=0))
    return {
        "finite": finite,
        "peak": peak,
        "peak_db": dbfs(peak),
        "peak_ok": finite and peak <= CEIL + 1e-6,
        "dc": dc.tolist(),
        "dc_ok": bool(dc.max() < 1e-4),
        "rms_db": [dbfs(np.sqrt(np.mean(a[:, c] ** 2))) for c in (0, 1)],
    }


# --- onsets -------------------------------------------------------------------------
def runs(x: np.ndarray):
    """Start and end (exclusive) of runs of non-zero samples in a mono signal."""
    nz = (x != 0).astype(np.int8)
    d = np.diff(np.concatenate([[0], nz, [0]]))
    return np.flatnonzero(d == 1), np.flatnonzero(d == -1)


def onset_events(events, layer=None, kinds=("click", "noise", "blip", "train")):
    out = []
    for e in events:
        if e[1] == "onset" and e[5] in kinds and (layer is None or e[4] == layer):
            out.append(e)
    return out


def timing(r: Render, layer: str) -> dict:
    """Compare scheduled onsets of one soloed layer with the pre-bus audio."""
    mono = np.max(np.abs(r.pre), axis=1)
    starts, ends = runs(mono)
    evs = onset_events(r.events, layer)
    total = len(r.pre)
    evs = [e for e in evs if e[0] < total - 1]
    if not evs:
        return {"expected": 0, "found": 0, "matched": 0, "masked": 0, "max_err": 0, "extra": len(starts)}
    evs.sort(key=lambda e: e[0])
    exp = np.array([e[0] for e in evs])
    idx = np.searchsorted(starts, exp - 1)
    matched = masked = 0
    errs = []
    used = set()
    busy_until = -1          # end of the longest sound scheduled so far in this layer
    for j, e in enumerate(exp):
        k = idx[j]
        if k < len(starts) and abs(starts[k] - e) <= 1:
            matched += 1
            errs.append(int(starts[k] - e))
            used.add(k)
        elif e < busy_until:
            masked += 1      # starts while another sound of this layer is still playing
        else:
            # silent at its start because the sound itself starts at zero (a sine at phase 0)?
            if not np.any(mono[e:e + 2]) and np.any(mono[e:e + 3]):
                matched += 1
                errs.append(2)
            else:
                errs.append(10**9)
        busy_until = max(busy_until, e + max(1, int(evs[j][6])))
    return {
        "expected": len(exp), "found": len(starts), "matched": matched, "masked": masked,
        "max_err": max((abs(x) for x in errs), default=0), "extra": len(starts) - len(used),
    }


def gate_lengths(r: Render, layer: str) -> dict:
    """Measured length of each isolated sound vs its scheduled length (pre-bus, exact)."""
    mono = np.max(np.abs(r.pre), axis=1)
    # a band-limited square or pulse whose edge lands exactly on a sample is exactly 0 there (the
    # middle of the jump): one zero sample between sounding samples is not an end (an early or
    # late end still leaves its gap of 2 samples or more, isolated sounds have 2 clear either side)
    lone = np.flatnonzero((mono[1:-1] == 0) & (mono[:-2] > 0) & (mono[2:] > 0)) + 1
    mono[lone] = mono[lone - 1]
    starts, ends = runs(mono)
    evs = sorted((e for e in onset_events(r.events, layer, kinds=("click", "noise", "blip"))
                  if e[0] + e[6] < len(r.pre)), key=lambda e: e[0])
    allev = sorted(onset_events(r.events, layer), key=lambda e: e[0])
    spans = [(e[0], e[0] + max(1, e[6])) for e in allev]
    # only isolated sounds can be measured: nothing else in the layer within 2 samples of them
    iso = []
    for e in evs:
        a, b = e[0], e[0] + e[6]
        if all(not (sa < b + 2 and sb > a - 2) for sa, sb in spans if (sa, sb) != (a, b)):
            iso.append(e)
    evs = iso
    lut = {int(s): int(e - s) for s, e in zip(starts, ends)}
    exact = 0
    bad = []
    by_len: dict = {}
    for e in evs:
        got = lut.get(int(e[0]))
        if got is None and e[5] == "blip":   # sine starts at phase 0 -> first sample is 0
            got = lut.get(int(e[0]) + 1)
            got = None if got is None else got + 1
        if got == e[6]:
            exact += 1
        else:
            bad.append((e[0], e[6], got))
        by_len.setdefault(e[6], 0)
        by_len[e[6]] += 1
    return {"checked": len(evs), "exact": exact, "bad": bad[:5], "lengths": sorted(by_len)}


def cuts_silent(r: Render) -> tuple[int, int]:
    """(cuts checked, cuts that are exact digital silence at the output)."""
    ons = [e[0] for e in r.events if e[1] == "cut" and e[2] == 1]
    offs = [e[0] for e in r.events if e[1] == "cut" and e[2] == 0]
    L = r.latency
    ok = n = 0
    for a, b in zip(ons, offs):
        if b + L > len(r.audio):
            continue
        n += 1
        ok += int(not np.any(r.audio[a + L:b + L]))
    return n, ok


def bus_delay(r: Render) -> int | None:
    """Delay through the master bus, measured exactly: the render starts from digital
    silence, so the first non-zero output sample must come `latency` samples after
    the first non-zero pre-bus sample (should equal r.latency)."""
    pre = np.flatnonzero(np.any(r.pre != 0, axis=1))
    post = np.flatnonzero(np.any(r.audio != 0, axis=1))
    if len(pre) == 0 or len(post) == 0:
        return None
    return int(post[0] - pre[0])


# --- spectrum -----------------------------------------------------------------------
def spectrum(x: np.ndarray, sr: int, nper: int = 16384):
    f, p = signal.welch(x, sr, nperseg=nper)
    return f, p


def peaks(x: np.ndarray, sr: int, n: int = 5, min_hz: float = 20.0) -> list[float]:
    f, p = spectrum(x, sr)
    m = f >= min_hz
    f, p = f[m], p[m]
    pk, _ = signal.find_peaks(p, distance=8)
    top = pk[np.argsort(p[pk])[::-1][:n]]
    return sorted(float(f[i]) for i in top)


def peak_nper(f0: float) -> int:
    return 65536 if f0 < 200 else 16384      # finer resolution for low tones


def peak_near(x: np.ndarray, sr: int, f0: float, nper: int | None = None) -> tuple[float, float]:
    """Strongest frequency within +/-1 bin of f0, and how far (dB) it stands above
    the median of the spectrum (the background)."""
    nper = nper or peak_nper(f0)
    f, p = spectrum(x, sr, nper)
    k = int(round(f0 / (sr / nper)))
    lo, hi = max(1, k - 1), min(len(p) - 1, k + 2)
    j = lo + int(np.argmax(p[lo:hi]))
    bg = float(np.median(p[(f > 20) & (f < 20000)])) + 1e-30
    return float(f[j]), 10 * math.log10(p[j] / bg + 1e-30)


def beat_rate(x: np.ndarray, sr: int, f0: float) -> float:
    """How many times per second the sound around f0 pulses (amplitude beating)."""
    bw = max(15.0, f0 * 0.05)
    lo, hi = max(5.0, f0 - bw), min(sr / 2 * 0.98, f0 + bw)
    sos = signal.butter(4, [lo, hi], btype="bandpass", fs=sr, output="sos")
    env = np.abs(signal.hilbert(signal.sosfiltfilt(sos, x)))
    q = max(1, round(sr / 100))                # envelope at about 100 Hz
    env = env[: len(env) // q * q].reshape(-1, q).mean(axis=1)
    env = env[50:-50] - env[50:-50].mean()
    spec = np.abs(np.fft.rfft(env * np.hanning(len(env)), n=8 * len(env)))
    fr = np.fft.rfftfreq(8 * len(env), q / sr)
    m = (fr > 0.2) & (fr < 20)
    return float(fr[m][np.argmax(spec[m])])


def band_energy(x: np.ndarray, sr: int) -> dict:
    f, p = spectrum(x, sr)
    tot = p.sum() + 1e-30
    return {
        "below_30": float(p[f < 30].sum() / tot),
        "30_16k": float(p[(f >= 30) & (f <= 16000)].sum() / tot),
        "above_16k": float(p[f > 16000].sum() / tot),
    }


# --- performance & determinism ------------------------------------------------------
def benchmark(r: Render) -> dict:
    t = r.block_times
    dur = r.block / r.sr
    return {
        "block": r.block, "block_ms": dur * 1000,
        "median_pct": 100 * float(np.median(t)) / dur,
        "p99_pct": 100 * float(np.percentile(t, 99)) / dur,
        "max_pct": 100 * float(t.max()) / dur,
        "ok": float(np.percentile(t, 99)) / dur < 0.5,
    }


def determinism(piece, seconds=10.0, seed=None) -> dict:
    a = render(piece, seconds, seed=seed, capture_pre=False)
    b = render(piece, seconds, seed=seed, capture_pre=False)
    c = render(piece, seconds, seed=seed, block=256, capture_pre=False)
    d = render(piece, seconds, seed=(a.engine.piece.seed + 1), capture_pre=False)
    # events are compared by time: their emission order can differ between block sizes
    # (control-loop messages interleave differently) without anything sounding different
    key = lambda e: (e[0], str(e[1:]))
    same = bool(np.array_equal(a.audio, b.audio)) and a.events == b.events
    blockdiff = float(np.max(np.abs(a.audio.astype(np.float64) - c.audio)))
    ev_same = sorted(a.events, key=key) == sorted(c.events, key=key)
    other_seed_differs = not np.array_equal(a.audio, d.audio)
    return {"identical": same, "block_size_max_diff": blockdiff, "block_size_events_same": ev_same,
            "other_seed_differs": other_seed_differs}


# --- report ---------------------------------------------------------------------------
def report(piece="test_pattern", seconds=30.0, seed=None) -> bool:
    ok_all = True

    def line(ok, text):
        nonlocal ok_all
        ok_all &= bool(ok)
        print(f"  [{'PASS' if ok else 'FAIL'}] {text}")

    full = render(piece, seconds, seed=seed)
    inst = full.engine.piece
    mod = inst.module
    expect = getattr(mod, "EXPECT", {})
    print(f"\n{inst.name}  seed {inst.seed}  {inst.bpm:g} BPM  {seconds:g} s  block {full.block}")
    print("-" * 60)

    if inst.sections:
        secs = [e for e in full.events if e[1] == "section"]
        names = " -> ".join(f"{e[3]}@{e[0] / full.sr - 0.1:.0f}s" for e in secs)
        print(f"         sections heard: {names}")
    nc, okc = cuts_silent(full)
    if nc:
        line(okc == nc, f"{okc}/{nc} silence cuts are exact digital silence at the output")
    b = basic(full)
    line(b["finite"], "no NaN / inf in the output")
    line(b["peak_ok"], f"peak {b['peak_db']:.2f} dBFS (limit -1.00)")
    line(b["dc_ok"], f"DC offset L {b['dc'][0]:.1e}  R {b['dc'][1]:.1e}")
    print(f"         loudness (RMS) L {b['rms_db'][0]:.1f} dBFS  R {b['rms_db'][1]:.1f} dBFS")
    lim = full.engine.bus
    print(f"         limiter: {'never engaged' if lim.reduction_db == 0 else f'{lim.reduction_db:.1f} dB at end'}")

    d = bus_delay(full)
    line(d == full.latency, f"bus delay measured {d} samples = reported latency {full.latency}")

    bm = benchmark(full)
    line(bm["ok"], f"render time per {bm['block_ms']:.1f} ms block: median {bm['median_pct']:.1f}%, "
                   f"99th pct {bm['p99_pct']:.1f}%, worst {bm['max_pct']:.1f}% (budget 50%)")
    if getattr(full, "control_s", 0):
        print(f"         self-regulation: {1000 * full.control_s / max(1, full.engine.cyber.k):.2f} ms per control tick "
              f"(live this runs in its own process, not in the audio callback)")

    for layer in inst.layers:
        name = layer.name
        r = render(piece, seconds, seed=seed, solo=[name])
        t = timing(r, name)
        print(f"  layer {layer.index} '{name}':")
        if t["expected"]:
            line(t["matched"] + t["masked"] == t["expected"] and t["max_err"] <= 1,
                 f"{t['matched']}/{t['expected']} onsets found within +/-1 sample "
                 f"(worst {t['max_err']}){', ' + str(t['masked']) + ' overlapped' if t['masked'] else ''}")
            g = gate_lengths(r, name)
            if g["checked"]:
                line(g["exact"] == g["checked"], f"{g['exact']}/{g['checked']} sounds exactly their scheduled length "
                                                 f"(lengths: {', '.join(f'{x} smp' for x in g['lengths'][:8])})")
        mono = r.audio.astype(np.float64).mean(axis=1)
        e = expect.get(name, {})
        if "peaks_hz" in e:
            for want in e["peaks_hz"]:
                got, above = peak_near(mono, r.sr, want)
                line(abs(got - want) <= 1.5 * r.sr / peak_nper(want) and above >= 30,
                     f"spectral peak at {want:g} Hz (measured {got:.1f} Hz, {above:.0f} dB above the background)")
        if "beat_hz" in e:
            f0, want = e["beat_hz"]
            got = beat_rate(mono, r.sr, f0)
            line(abs(got - want) <= max(0.1, want * 0.05), f"{f0:g} Hz pair pulses {got:.2f} times/s (want {want:g})")
        if "lengths_ms" in e:
            want = sorted(int(round(ms * r.sr / 1000)) for ms in e["lengths_ms"])
            g = gate_lengths(r, name)
            line(set(want) <= set(g["lengths"]), f"burst lengths {e['lengths_ms']} ms present")
        be = band_energy(mono, r.sr)
        print(f"         energy: <30 Hz {100*be['below_30']:.1f}%  30 Hz-16 kHz {100*be['30_16k']:.1f}%  "
              f">16 kHz {100*be['above_16k']:.1f}%")

    det = determinism(piece, min(seconds, 10.0), seed)
    line(det["identical"], "same seed renders bit-identical audio and events")
    line(det["block_size_events_same"] and det["block_size_max_diff"] < 1e-6,
         f"block size 256 vs 512: same events, max sample difference {det['block_size_max_diff']:.1e}")
    if inst.noise is not None:
        print(f"         a different seed changes the output: {det['other_seed_differs']}")

    n_on = len(onset_events(full.events))
    print(f"\n  {n_on} onsets in {seconds:g} s; verdict: {'ALL CHECKS PASSED' if ok_all else 'SOME CHECKS FAILED'}\n")
    return ok_all


def default_seconds(piece: str) -> float:
    from ..engine.piece import load_module
    return float(getattr(load_module(piece), "ANALYSE_SECONDS", 30.0))


if __name__ == "__main__":
    args = sys.argv[1:]
    name = args[0] if args else "test_pattern"
    ok = report(name, float(args[1]) if len(args) > 1 else default_seconds(name))
    sys.exit(0 if ok else 1)
