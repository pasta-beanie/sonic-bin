"""How different are these sounds, really? Ears' account of a batch, turned into a map of its range.

Every clip gets a profile from the real Ears session written beside it (features.json, its 0.1 s
series) plus one thing Ears doesn't keep per window, pitch clarity. Each measure is read three ways:
over the whole clip, in thirds (so a sound that turns into another registers as moving, not as its
average), and as how much it wanders from one 2 s window to the next. None of them depends on level:
loudness enters only as movement and silence relative to the clip's own loud parts, so a louder
render isn't a different one.

Two clips whose profiles sit closer than the variants of one Dreaming Ears run sit to each other
(VARIANT, calibrated on the 7 Dec baseline) are reported as the same sound.

    python -m sonic_bin.dreaming spread <wav or dream folder> ...     a table, nearest neighbours, regions
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

# one unit on each axis is "clearly different by ear" (set by hand, then checked on the baseline)
SCALE = {"bright": 1.0,          # octaves of median spectral centroid
         "noisy": 0.15,          # spectral flatness 100 Hz-8 kHz (0 tone .. 1 white noise)
         "clear": 0.25,          # pitch clarity (0 none .. 1 one clear pitch)
         "events": 0.6,          # log10(1 + onsets per second)
         "silence": 0.25,        # share of the clip far below its own loud parts
         "dyn": 8.0,             # dB between its loud and quiet (non-silent) moments
         "width": 0.25,          # Ears' stereo width (how decorrelated the sides are)
         "place": 0.25,          # how far its position moves across the field (spread of Ears' pan)
         "rough": 0.25,          # envelope flicker at 20-150 Hz against the envelope's own mean (level-free)
         "steps": 0.3,           # log10(1 + jumps a second between clear pitches a semitone or more apart): melody
         "move": 0.6,            # how far it travels: thirds apart, in the units above
         "wander": 0.4}          # window-to-window restlessness, in the units above
VARIANT = 1.5                    # closer than this: a variant, not a new sound (see calibrate())


def _clarity(mono: np.ndarray, sr: int, hop: int) -> tuple[np.ndarray, np.ndarray]:
    """Per window: pitch clarity (the normalised autocorrelation's best peak at a 40-1500 Hz lag) and
    noisiness (spectral flatness between 100 Hz and 8 kHz: Ears' own flatness runs over the whole band,
    where a render's empty top end pins it near 0)."""
    n = int(0.08 * sr)
    lo, hi = int(sr / 1500), int(sr / 40)
    freqs = np.fft.rfftfreq(2 * n, 1 / sr)
    band = (freqs > 100) & (freqs < 8000)
    clar, flat, lag = [], [], []
    for s in range(0, max(1, len(mono) - n), hop):
        w = mono[s:s + n] * np.hanning(n)
        e = float(np.dot(w, w))
        if e < 1e-10:
            clar.append(np.nan)
            flat.append(np.nan)
            lag.append(np.nan)
            continue
        f = np.fft.rfft(w, 2 * n)
        pw = np.abs(f) ** 2
        ac = np.fft.irfft(pw)[:n] / e
        clar.append(float(np.clip(ac[lo:hi].max(), 0, 1)))
        lag.append(float(lo + np.argmax(ac[lo:hi])))
        b = pw[band] + 1e-20
        flat.append(float(np.exp(np.mean(np.log(b))) / np.mean(b)))
    return np.array(clar), np.array(flat), sr / np.array(lag)


def _roughness(mono: np.ndarray, sr: int) -> float:
    """How much the loudness flickers at 20-150 Hz (the rate the ear hears as rough), as a share of the
    envelope's own mean, median over 1 s windows that sound: independent of level (Ears' psychoacoustic
    fluctuation grows with loudness, so a quieter copy read as smoother)."""
    from scipy import signal
    k = sr // 1000
    env = np.abs(mono[: len(mono) // k * k]).reshape(-1, k).mean(axis=1)          # 1 kHz envelope
    if len(env) < 2000:
        return 0.0
    sos = signal.butter(2, [20, 150], "bandpass", fs=1000, output="sos")
    flick = signal.sosfiltfilt(sos, env)
    out = []
    top = np.percentile(env, 95) + 1e-12
    for i in range(0, len(env) - 1000, 1000):
        m = env[i:i + 1000].mean()
        if m > top * 0.02:
            out.append(flick[i:i + 1000].std() / m)
    return float(np.median(out)) if out else 0.0


def profile(folder) -> dict:
    """A clip's profile: folder is a dream folder (dream.wav + ears-heard-the-dream/) or an Ears session."""
    from scipy.io import wavfile
    folder = Path(folder)
    ears = folder / "ears-heard-the-dream" if (folder / "ears-heard-the-dream").exists() else folder
    F = json.loads((ears / "features.json").read_text())
    S, s = F["series"], F["summary"]
    wav = folder / "dream.wav" if (folder / "dream.wav").exists() else ears / "audio.wav"
    sr, x = wavfile.read(wav)
    x = x.astype(np.float64)
    mono = x.mean(axis=1) if x.ndim == 2 else x
    t = np.array(S["t"])
    hop = int(round((t[1] - t[0]) * sr)) if len(t) > 1 else sr // 10
    rms = np.array(S["rms_db"], float)
    loud = np.nanpercentile(rms, 95)
    alive = rms > loud - 35.0                               # not silent, relative to its own loud parts
    clar, flat, f0 = _clarity(mono, sr, hop)
    m = min(len(t), len(clar))
    frame = {"bright": np.log2(np.maximum(np.array(S["centroid"], float)[:m], 20.0)),
             "noisy": flat[:m],
             "clear": clar[:m],
             "width": np.array(S["width"], float)[:m],
             "level": rms[:m]}
    alive = alive[:m]
    for k in ("bright", "noisy", "clear", "width"):
        frame[k] = np.where(alive, frame[k], np.nan)
    dur = float(s["duration_s"])
    per_s = float(s["rhythm"]["per_second"])
    on = rms[alive]
    p = {"bright": float(np.nanmedian(frame["bright"])),
         "noisy": float(np.nanmedian(frame["noisy"])),
         "clear": float(np.nanmedian(frame["clear"])),
         "events": math.log10(1 + per_s),
         "silence": float(1 - alive.mean()),
         "dyn": float(np.percentile(on, 95) - np.percentile(on, 10)) if len(on) > 3 else 0.0,
         "width": float(s["stereo"]["width"]),
         "place": float(np.nanstd(np.where(alive, np.array(S["pan"], float)[:len(alive)], np.nan))) if len(S.get("pan", [])) else 0.0,
         "rough": _roughness(mono, sr)}
    sure = (clar[:m] > 0.6) & alive                         # windows with a clear pitch
    st = 12 * np.log2(np.where(sure, f0[:m], np.nan))
    jumps = np.abs(np.diff(st))
    p["steps"] = math.log10(1 + float(np.nansum(jumps >= 0.9)) / max(dur, 1e-9))
    thirds, wins = [], []
    for k in ("bright", "noisy", "clear", "width"):
        parts = [np.nanmean(c) if np.isfinite(c).any() else p[k] for c in np.array_split(frame[k], 3)]
        thirds.append([parts[i] / SCALE[k] for i in range(3)])
        w = [np.nanmean(c) for c in np.array_split(frame[k], max(1, int(dur / 2))) if np.isfinite(c).any()]
        wins.append(float(np.std(np.diff(w))) / SCALE[k] if len(w) > 2 else 0.0)
    on_t = np.array([o["t"] for o in F.get("onsets", [])], float)
    edges = np.linspace(0, dur, 4)
    rate3 = [math.log10(1 + ((on_t >= a) & (on_t < b)).sum() / max(b - a, 1e-9)) for a, b in zip(edges[:-1], edges[1:])]
    thirds.append([r / SCALE["events"] for r in rate3])                  # it speeds up, slows, or stops
    thirds.append([c.mean() / SCALE["silence"] for c in np.array_split(alive.astype(float), 3)])   # or falls silent
    th = np.array(thirds)                                   # (6 measures, 3 thirds)
    p["move"] = float(np.linalg.norm(th[:, 2] - th[:, 0]) + 0.5 * np.linalg.norm(th[:, 1] - (th[:, 0] + th[:, 2]) / 2))
    p["wander"] = float(np.mean(wins))
    p["_thirds"] = {k: [round(float(v * SCALE[k2]), 3) for v in th[i]]
                    for i, (k, k2) in enumerate((("bright", "bright"), ("noisy", "noisy"), ("clear", "clear"),
                                                 ("width", "width"), ("events", "events"), ("sounding", "silence")))}
    p["_hz"] = round(2 ** p["bright"], 0)
    p["_onsets_per_s"] = round(per_s, 2)
    p["_ears"] = describe_one(F)
    return p


def describe_one(F: dict) -> str:
    try:
        from ..ears.describe import one_breath
        return one_breath(F)
    except Exception:
        return ""


def vector(p: dict) -> np.ndarray:
    return np.array([p[k] / SCALE[k] for k in SCALE])


def region(p: dict) -> str:
    """A rough name for where a sound sits (pitched or noisy, sparse or dense, still or moving, near or wide)."""
    tone = "pitched" if p["clear"] > 0.6 and p["noisy"] < 0.1 else "noisy" if p["noisy"] > 0.25 or p["clear"] < 0.3 else "mixed"
    ev = 10 ** p["events"] - 1
    time = ("silence+events" if p["silence"] > 0.35 else "dense events" if ev > 3 else "events" if ev > 0.4
            else "continuous")
    motion = "transforming" if p["move"] > 1.2 else "restless" if p["wander"] > 0.5 else "steady"
    space = ("wide" if p["width"] > 0.45 else "narrow" if p["width"] < 0.15 else "mid") + (", moving" if p["place"] > 0.25 else "")
    light = "dark" if p["_hz"] < 400 else "bright" if p["_hz"] > 1800 else "mid"
    return f"{tone}, {light}, {time}, {motion}, {space}"


def table(named: dict[str, dict]) -> tuple[str, dict]:
    """A markdown report: each clip's region, its numbers, its nearest neighbour, and the variants."""
    names = list(named)
    V = np.array([vector(named[n]) for n in names])
    D = np.linalg.norm(V[:, None, :] - V[None, :, :], axis=2)
    np.fill_diagonal(D, np.inf)
    rows = ["| clip | region | centroid Hz | noisy | clear | onsets/s | silence | dyn dB | width | place | move | nearest (distance) |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    near = {}
    for i, n in enumerate(names):
        p = named[n]
        j = int(np.argmin(D[i])) if len(names) > 1 else i
        near[n] = (names[j], float(D[i, j]) if len(names) > 1 else float("inf"))
        rows.append(f"| {n} | {region(p)} | {p['_hz']:.0f} | {p['noisy']:.2f} | {p['clear']:.2f} | {p['_onsets_per_s']:.2f} "
                    f"| {p['silence']:.2f} | {p['dyn']:.1f} | {p['width']:.2f} | {p['place']:.2f} | {p['move']:.2f} | "
                    f"{near[n][0]} ({near[n][1]:.2f}){' VARIANT' if near[n][1] < VARIANT else ''} |")
    groups = clusters(names, D)
    rows += ["", f"Distinct sounds (clips closer than {VARIANT} merged): **{len(groups)} of {len(names)}**"]
    rows += [f"- {' = '.join(g)}" for g in groups if len(g) > 1]
    return "\n".join(rows) + "\n", {"near": near, "groups": groups, "distance": D}


def clusters(names: list, D: np.ndarray) -> list[list[str]]:
    parent = list(range(len(names)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            if D[i, j] < VARIANT:
                parent[root(i)] = root(j)
    out: dict[int, list] = {}
    for i, n in enumerate(names):
        out.setdefault(root(i), []).append(n)
    return list(out.values())


def main(paths: list[str]) -> str:
    named = {}
    for p in paths:
        p = Path(p)
        p = p.parent if p.name == "ears-heard-the-dream" else p
        name = f"{p.parent.name[9:15]}/{p.name}"            # the run's time: two runs share dream names
        named[name] = profile(p)
    out, _ = table(named)
    print(out)
    return out
