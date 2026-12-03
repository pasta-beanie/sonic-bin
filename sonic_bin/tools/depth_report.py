"""Phase 8 numbers for one Ears session (live or offline):

  near silence     share of time below -60 dBFS (Ears' own silence measure)
  sounds at once   on average, how many separate sounds ring at the same moment: each heard
                   onset counts for its length, each held tone (a steady pitch held 0.5 s or
                   more, its harmonics counted once) for as long as it holds
  spectral spread  median spread of the spectrum around its centre, while something sounds (Hz)
  layers sounding  (depth on) how many of bed / pulse / events / texture are above -50 dBFS,
                   from the engine's own per-layer meters; without depth, the organism alone

    python -m sonic_bin.tools.depth_report latest
    python -m sonic_bin.tools.depth_report step0 latest       several sessions side by side
"""
from __future__ import annotations

import json
import sys

import numpy as np

FRAME = 0.05                 # seconds
HELD_S = 0.5                 # a partial track at least this long is a held tone
LAYER_ON_DB = -50.0


def _held_tones(audio: np.ndarray, sr: int, dur: float) -> np.ndarray:
    """Per frame: how many held tones sound (harmonics of a lower active tone merged)."""
    from ..ears.features import partials
    tracks = [p for p in partials(audio.mean(axis=1), sr) if p["end_s"] - p["start_s"] >= HELD_S]
    nf = int(np.ceil(dur / FRAME))
    count = np.zeros(nf)
    starts = np.array([p["start_s"] for p in tracks])
    ends = np.array([p["end_s"] for p in tracks])
    hz = np.array([p["hz"] for p in tracks])
    for i in range(nf):
        t = i * FRAME
        on = np.sort(hz[(starts <= t) & (ends > t)])
        roots: list[float] = []
        for f in on:
            if not any(abs(f / r - round(f / r)) < 0.015 * round(f / r) for r in roots):
                roots.append(f)
        count[i] = len(roots)
    return count


def numbers(ref: str) -> dict:
    from ..ears import session as S
    d = S.resolve(ref)
    F = json.loads((d / "features.json").read_text())
    summ = F["summary"]
    dur = float(summ["duration_s"])
    out = {"session": d.name, "seconds": round(dur), "near_silence_pct": round(100 * summ["silence"]["ratio"], 1)}

    nf = int(np.ceil(dur / FRAME))
    ringing = np.zeros(nf + 1)
    for o in F["onsets"]:
        a = int(o["t"] / FRAME)
        b = int((o["t"] + max(o.get("length_ms") or 0.0, 1.0) / 1000.0) / FRAME) + 1
        ringing[a:min(b, nf)] += 1
    held = np.zeros(nf)
    wav = d / "audio.wav"
    if wav.exists():
        from ..ears.capture import from_wav
        cap = from_wav(str(wav))
        held = _held_tones(cap.audio, cap.sr, dur)
    at_once = ringing[:nf] + held[:nf]
    out["sounds_at_once"] = round(float(at_once.mean()), 2)
    out["sounds_at_once_p90"] = round(float(np.percentile(at_once, 90)), 1)

    ser = F["series"]
    spread = np.array(ser["spread"], dtype=float)
    rms = np.array(ser["rms_db"], dtype=float)
    ok = np.isfinite(spread) & (rms > -60)
    out["spectral_spread_hz"] = round(float(np.median(spread[ok]))) if ok.any() else None

    cap = json.loads((d / "capture.json").read_text()) if (d / "capture.json").exists() else {}
    lv = [e["levels"] for e in cap.get("events", []) if e.get("kind") == "depth"]
    if lv:
        names = ("bed", "pulse", "events", "texture")
        on = np.array([[20 * np.log10(max(x[k], 1e-9)) > LAYER_ON_DB for k in names] for x in lv])
        n_on = on.sum(axis=1)
        out["layers_sounding_mean"] = round(float(n_on.mean()), 2)
        out["two_plus_layers_pct"] = round(100 * float((n_on >= 2).mean()), 1)
        out["layer_on_pct"] = {k: round(100 * float(on[:, i].mean()), 1) for i, k in enumerate(names)}
    else:
        audible = (rms > LAYER_ON_DB)
        out["layers_sounding_mean"] = round(float(audible.mean()), 2)
        out["two_plus_layers_pct"] = 0.0
    out["lufs"] = round(float(summ["loudness"]["lufs_integrated"]), 1)
    return out


def main(argv=None):
    refs = (argv if argv is not None else sys.argv[1:]) or ["latest"]
    for r in refs:
        print(json.dumps(numbers(r)))


if __name__ == "__main__":
    main()
