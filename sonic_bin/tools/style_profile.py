"""A style's target profile: what Ears hears in reference tracks, and how far a render is from it.

    python -m sonic_bin.tools.style_profile make ambient a.wav b.wav     measure the references
    python -m sonic_bin.tools.style_profile compare ambient x.wav ...    gaps of renders to the target

`make` cuts each reference into WINDOW_S windows (up to MAX_WINDOWS, spread over the track),
lets Ears analyse each, and keeps every PROFILE feature's median and its 10-90 % range across
all windows; it also measures the slow swell over each whole track (SWELL). Saved to
sonic_bin/styles/profiles/<style>.json. `compare` measures renders the same way and lists each
feature's gap in units of the reference's own spread (0 = inside the range), biggest first.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

PROFILES = Path(__file__).resolve().parents[1] / "styles" / "profiles"
WINDOW_S = 120.0
MAX_WINDOWS = 4
SR = 48000

# feature -> (path into Ears' summary or a computed name, unit, what it means)
PROFILE = {
    "loudness_range_lu": (("loudness", "lra_lu"), "LU", "short-term loudness spread (10-90 %) inside a window"),
    "crest_db": (("loudness", "crest_db"), "dB", "peak over RMS: spiky (high) or sustained (low)"),
    "brightness_hz": (("spectrum", "centroid_median_hz"), "Hz", "median spectral centroid"),
    "rolloff_hz": (("spectrum", "rolloff_median_hz"), "Hz", "85 % rolloff"),
    "noisiness": (("spectrum", "flatness_median"), "", "spectral flatness: tone 0 .. noise 1"),
    "spectral_change": (("spectrum", "flux_mean"), "", "how fast the spectrum changes"),
    "sub_share": (("spectrum", "bands_share", "sub"), "", "energy under 60 Hz"),
    "low_share": (("spectrum", "bands_share", "low"), "", "energy 60-250 Hz"),
    "mid_share": (("spectrum", "bands_share", "mid"), "", "energy 250 Hz-2 kHz"),
    "high_share": (("spectrum", "bands_share", "high"), "", "energy 2-14 kHz"),
    "onsets_per_s": (("rhythm", "per_second"), "/s", "note starts heard a second"),
    "beat": ("beat", "", "beats marked by onsets heard (Ears aspects)"),
    "silence": (("silence", "ratio"), "", "share of time below -60 dBFS"),
    "width": (("stereo", "width"), "", "stereo width"),
    "repetition": (("structure", "repetition"), "", "self-similarity"),
    "timbral_motion_oct": (("spectrum", "timbral_motion_oct"), "oct", "brightness range over the window"),
    "low_correlation": (("stereo", "low_correlation"), "", "left-right correlation below 180 Hz"),
    "max_jump_db": (("loudness", "max_jump_db"), "dB", "the biggest level jumps (99th percentile, 50 ms)"),
}
SWELL = ("swell_lu", "LU", "the whole track's slow loudness swing (30 s average, 10-90 %)")


def _get(d, path):
    for k in path:
        d = (d or {}).get(k)
    return d


def _median(vals):
    """The median over the windows that measured a feature, as make takes it (None if none did)."""
    v = [x for x in vals if x is not None]
    return float(np.median(v)) if v else None


def measure(x: np.ndarray, sr: int, seconds: float) -> dict:
    """Every PROFILE feature, straight from Ears' summary (the s4 measures live in features.py)."""
    from ..ears.aspects import beat_strength
    from ..ears.features import analyse
    F = analyse(np.asarray(x, np.float32), sr, None)
    S = F["summary"]
    out = {}
    for k, (path, _, _) in PROFILE.items():
        out[k] = beat_strength([o["t"] for o in F["onsets"]], seconds)[0] if path == "beat" else _get(S, path)
    return out


def swell(x, sr: int) -> float | None:
    """Slow swing of the whole track: 10-90 % range of its K-weighted loudness averaged over 30 s
    (worked out a minute at a time, so a long track never sits in memory at once)."""
    from ..ears.features import k_weight
    ms = []
    for a in range(0, len(x), 60 * sr):
        kw = k_weight(np.asarray(x[a:a + 60 * sr], np.float64), sr)
        n = len(kw) // sr
        if n:
            ms += list((kw[:n * sr] ** 2).sum(axis=1).reshape(n, sr).mean(axis=1))
    if len(ms) < 60:
        return None
    sm = np.convolve(np.asarray(ms), np.ones(30) / 30, mode="valid")
    lu = -0.691 + 10 * np.log10(np.maximum(sm, 1e-12))
    lu = lu[lu > -70]
    return float(np.percentile(lu, 90) - np.percentile(lu, 10)) if len(lu) > 30 else None


def read(path):
    """(samples (n, 2), sr), memory-mapped where the file allows: slice it, then convert."""
    from scipy.io import wavfile
    sr, x = wavfile.read(str(path), mmap=True)
    if x.ndim == 1:
        x = np.stack([x, x], 1)
    if x.dtype.kind == "i":
        x = x.astype(np.float64) / 32768.0
    return x, sr


def windows(n: int, sr: int, seconds: float = WINDOW_S, most: int = MAX_WINDOWS):
    w = int(seconds * sr)
    if n <= w:
        return [(0, n)]
    k = min(most, n // w)
    starts = np.linspace(0, n - w, k).astype(int)
    return [(int(a), int(a) + w) for a in starts]


def measure_file(path, seconds: float = WINDOW_S, most: int = MAX_WINDOWS) -> tuple[list, float | None]:
    x, sr = read(path)
    rows = [measure(np.asarray(x[a:b], np.float64), sr, (b - a) / sr) for a, b in windows(len(x), sr, seconds, most)]
    return rows, swell(x, sr)


def make(style: str, paths) -> dict:
    rows, sw = [], []
    for p in paths:
        r, s = measure_file(p)
        rows += r
        if s is not None:
            sw.append(s)
        print(f"  {Path(p).name}: {len(r)} windows, swell {s}", flush=True)
    prof = {"style": style, "references": [Path(p).name for p in paths], "windows": len(rows), "features": {}}
    for k, (_, unit, what) in PROFILE.items():
        v = np.array([r[k] for r in rows if r[k] is not None], float)
        prof["features"][k] = {"median": float(np.median(v)), "p10": float(np.percentile(v, 10)),
                               "p90": float(np.percentile(v, 90)), "unit": unit, "what": what}
    if len(sw) >= 2:                                 # one track has no range, so swell is left out
        prof["features"][SWELL[0]] = {"median": float(np.median(sw)), "p10": float(np.percentile(sw, 10)),
                                      "p90": float(np.percentile(sw, 90)), "unit": SWELL[1], "what": SWELL[2]}
    prof["loudness"] = reference_loudness(paths)
    PROFILES.mkdir(parents=True, exist_ok=True)
    (PROFILES / f"{style}.json").write_text(json.dumps(prof, indent=1))
    return prof


def reference_loudness(paths, seconds: float = WINDOW_S, most: int = MAX_WINDOWS) -> dict:
    """The references' integrated loudness (LUFS) over the profile's windows and over each whole
    track: a loudness target for the finish stage (tools/safe_render, goal loop iter16), not a gap."""
    from ..ears.features import loudness
    per, whole = [], {}
    for p in paths:
        x, sr = read(p)
        whole[Path(p).name] = round(whole_lufs(x, sr), 2)
        per += [loudness(np.asarray(x[a:b], np.float64), sr, sr // 10)["integrated"]
                for a, b in windows(len(x), sr, seconds, most)]
    v = np.array([w for w in per if w is not None], float)
    return {"median": round(float(np.median(v)), 2), "p10": round(float(np.percentile(v, 10)), 2),
            "p90": round(float(np.percentile(v, 90)), 2), "windows": [round(float(w), 2) for w in v],
            "tracks": whole, "unit": "LUFS"}


def whole_lufs(x, sr: int) -> float:
    """A whole track's integrated loudness (BS.1770 gating, as ears.features.loudness), worked out a
    minute at a time with the K-filter's state carried over, so a long track never sits in memory."""
    from scipy import signal
    from ..ears.features import k_weight_ba
    b1, a1, b2, a2 = k_weight_ba(sr)
    z1 = z2 = None
    hop = sr // 10
    ms = []                                                     # 100 ms mean squares, summed over channels
    for a in range(0, len(x), 600 * hop):                       # 60 s chunks, a whole number of hops
        c = np.asarray(x[a:a + 600 * hop], np.float64)
        if z1 is None:
            z1 = np.zeros((max(len(a1), len(b1)) - 1, c.shape[1]))
            z2 = np.zeros((max(len(a2), len(b2)) - 1, c.shape[1]))
        y, z1 = signal.lfilter(b1, a1, c, axis=0, zi=z1)
        y, z2 = signal.lfilter(b2, a2, y, axis=0, zi=z2)
        n = len(y) // hop
        ms += list((y[:n * hop] ** 2).sum(axis=1).reshape(n, hop).mean(axis=1))
    ms = np.asarray(ms)
    z = np.convolve(ms, np.ones(4) / 4, mode="valid")           # 400 ms blocks, 75 % overlap
    lb = -0.691 + 10 * np.log10(np.maximum(z, 1e-12))
    keep = lb > -70
    rel = -0.691 + 10 * np.log10(z[keep].mean()) - 10
    return float(-0.691 + 10 * np.log10(z[keep & (lb > rel)].mean()))


def gaps(prof: dict, got: dict) -> list:
    """[(feature, value, target median, gap)]: gap 0 inside the reference's 10-90 % range, else
    how far outside it in units of that range (at least 5 % of the median, so a narrow range
    doesn't turn a small miss into a big one); signed: + above, - below. Biggest first."""
    out = []
    for k, t in prof["features"].items():
        v = got.get(k)
        if v is None:
            continue
        lo, hi = t["p10"], t["p90"]
        spread = max(hi - lo, 0.05 * abs(t["median"]), 1e-6)
        g = 0.0 if lo <= v <= hi else ((v - hi) if v > hi else (v - lo)) / spread
        out.append((k, v, t["median"], g))
    return sorted(out, key=lambda r: -abs(r[3]))


def compare(style: str, paths, seconds: float = WINDOW_S) -> str:
    prof = json.loads((PROFILES / f"{style}.json").read_text())
    lines = []
    if SWELL[0] not in prof["features"]:
        lines.append("Swell has no known range (fewer than two reference tracks), so it is left out of the ranking.\n\n")
    for p in paths:
        rows, sw = measure_file(p, seconds)
        got = {k: _median([r[k] for r in rows]) for k in PROFILE}
        got[SWELL[0]] = sw
        g = gaps(prof, got)
        lines.append(f"## {Path(p).name}  (sum of gaps {sum(abs(x[3]) for x in g):.1f})\n")
        lines.append("| feature | render | target (10-90 %) | gap |\n|---|---|---|---|\n")
        for k, v, med, gap in g:
            t = prof["features"][k]
            lines.append(f"| {k} | {v:.3g} | {med:.3g} ({t['p10']:.3g}-{t['p90']:.3g}) | {gap:+.2f} |\n")
        lines.append("\n")
    return "".join(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) >= 3 and argv[0] == "make":
        print(json.dumps(make(argv[1], argv[2:]), indent=1))
        return 0
    if len(argv) >= 3 and argv[0] == "compare":
        print(compare(argv[1], argv[2:]))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main())
