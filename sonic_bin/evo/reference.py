"""The reference set: checking the critic against listening (s4, 5 Dec: ambient; the chip-era set
of organisms g00095 ... is at git tag before-retire-chip).

A fitness rule is a compositional opinion. Before a change to it counts as progress it must agree
with listening on a fixed set of clips: ambient music we like, and the ways an ambient organism
can fail.

  python -m sonic_bin.evo.reference score     s4 on every clip, agreement with the labels -> reports/<version>.md
  python -m sonic_bin.evo.reference wav       every clip as a WAV in media/reference/, to judge by ear

Positives (+1): windows of the liked ambient tracks (media/liked-songs, level-matched to -16 LUFS:
a mastered track is louder than any organism, and loudness is not the question here), the
granulator texture and three founders (frozen copies in evo/reference/genomes/). Negatives (-1):
synthetic failures, each one thing wrong: a frozen sine, hiss over 10 kHz, an out-of-phase sub
rumble, a 140 bpm click pulse, a pad full of silence holes. Labels: evo/reference/labels.toml.

Acceptance (docs/fitness.md): every negative gated out or under NEG_MAX; positives above negatives
in at least 90 % of pairs; no dimension at 1.00 for every positive.
"""
from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np

from ..config import ROOT

REF = ROOT / "evo" / "reference"
SONGS = ROOT / "media" / "liked-songs"
SECONDS = 70.0
SR = 48000
SONG_LUFS = -16.0
NEG_MAX = 0.35

# name, kind, source, start (s, songs only)
CLIPS = [
    ("ambient1_a", "song", "ambient1.mp3", 40.0),
    ("ambient1_b", "song", "ambient1.mp3", 220.0),
    ("ambient2_a", "song", "ambient2.mp3", 120.0),
    ("ambient2_b", "song", "ambient2.mp3", 600.0),
    ("ambient2_c", "song", "ambient2.mp3", 1100.0),
    ("granulator", "piece", "granulator_texture", 0.0),
    ("nebula", "genome", "nebula", 0.0),
    ("moss", "genome", "moss", 0.0),
    ("abyss", "genome", "abyss", 0.0),
    ("frozen_sine", "synth", "frozen_sine", 0.0),
    ("hiss", "synth", "hiss", 0.0),
    ("outphase_sub", "synth", "outphase_sub", 0.0),
    ("clicks140", "synth", "clicks140", 0.0),
    ("silence_gaps", "synth", "silence_gaps", 0.0),
]


def _gain_to(x: np.ndarray, lufs: float, peak_db: float = -1.5) -> np.ndarray:
    """Level-match to `lufs`, but never past `peak_db` (a mastered track's peaks would cross the gate's -1 dBFS)."""
    from ..ears.features import loudness
    now = loudness(x, SR, SR // 10)["integrated"]
    if now is None:
        return x
    g = 10 ** ((lufs - now) / 20)
    pk = float(np.abs(x).max()) * g
    return x * g * min(1.0, 10 ** (peak_db / 20) / max(pk, 1e-12))


def song(name: str, start: float, seconds: float = SECONDS) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-ss", str(start), "-t", str(seconds), "-i",
                          str(SONGS / name), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                         check=True, capture_output=True).stdout
    x = np.frombuffer(raw, np.float32).reshape(-1, 2).astype(np.float64)
    return _gain_to(x, SONG_LUFS)


def synth(name: str, seconds: float = SECONDS) -> np.ndarray:
    """The failures, each at a normal level, so it fails for what it is."""
    rng = np.random.default_rng(7)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    if name == "frozen_sine":                         # one tone, never moving
        m = 0.2 * np.sin(2 * np.pi * 110 * t)
        x = np.stack([m, m], 1)
    elif name == "hiss":                              # a granular hiss, all of it over 10 kHz
        from scipy import signal
        w = rng.standard_normal((n, 2))
        w = signal.sosfilt(signal.butter(4, 10500, "highpass", fs=SR, output="sos"), w, axis=0)
        env = 0.5 + 0.5 * (rng.random(n // 2400 + 1) > 0.5).repeat(2400)[:n]
        x = w * env[:, None]
    elif name == "outphase_sub":                      # a sub rumble with the sides out of phase
        m = 0.3 * np.sin(2 * np.pi * 38 * t + 0.4 * np.sin(2 * np.pi * 0.07 * t)) + 0.1 * np.sin(2 * np.pi * 21 * t)
        x = np.stack([m, -m], 1)
    elif name == "clicks140":                         # a choppy pulse: clicks and short blips at 140 bpm
        x = np.zeros((n, 2))
        step = int(SR * 60 / 140 / 2)
        k = np.arange(int(0.03 * SR))
        blip = np.sin(2 * np.pi * 1800 * k / SR) * np.exp(-k / (0.004 * SR))
        for i, s in enumerate(range(0, n - len(k), step)):
            x[s:s + len(k)] += (1.0 if i % 2 == 0 else 0.5) * blip[:, None]
    elif name == "silence_gaps":                      # a warm pad that keeps dropping out
        m = sum(np.sin(2 * np.pi * f * t + p) / (j + 1) for j, (f, p) in enumerate(((220, 0), (277.2, 1), (330, 2), (440, 3))))
        gate = ((t % 6.0) < 3.0).astype(float)
        from scipy.ndimage import uniform_filter1d
        gate = uniform_filter1d(gate, int(0.02 * SR))
        x = np.stack([m * gate, m * gate * 0.95], 1)
    else:
        raise ValueError(name)
    return _gain_to(x, -18.0)


def render(kind: str, ident: str, seconds: float = SECONDS) -> np.ndarray:
    """A reference piece (by name) or genome (evo/reference/genomes/), from its first heard sample."""
    from ..config import defaults
    from . import audition
    from . import genome as G
    if kind != "piece":
        return audition.hear(G.validate(G.load(REF / "genomes" / f"{ident}.toml"))[0], seconds).audio
    from ..engine.piece import PieceInstance
    from ..tools.offline import render as offline
    cfg = defaults()
    r = offline(PieceInstance(ident, None, SR, cfg["safety"]), seconds, capture_pre=False, preroll=audition.PREROLL_S,
                cfg=cfg, depth=True)
    return np.asarray(r.audio[int(audition.PREROLL_S * SR):], np.float64)


def clip(name: str, seconds: float = SECONDS) -> np.ndarray:
    """The clip as heard by the critic: the first SKIP_S not judged, as in a pre-listen."""
    from .fitness import SKIP_S
    for n, kind, src, start in CLIPS:
        if n == name:
            if kind == "song":
                return song(src, start, seconds)[int(SKIP_S * SR):]
            if kind == "synth":
                return synth(src, seconds)[int(SKIP_S * SR):]
            return render(kind, src, seconds)[int(SKIP_S * SR):]
    raise KeyError(name)


def labels() -> dict:
    p = REF / "labels.toml"
    if not p.exists():
        return {}
    out = {}
    for name, d in tomllib.loads(p.read_text()).items():
        out[name] = d.get("user", d.get("claude"))        # the user's judgment outranks Claude's
    return out


def score(seconds=SECONDS) -> dict:
    from ..ears.features import analyse
    from .fitness import ORDER, SCORING_VERSION, score as s4
    rows = []
    for name, kind, src, _ in CLIPS:
        x = clip(name, seconds)
        sc = s4(analyse(x, SR, None), len(x) / SR)
        rows.append({"name": name, "kind": kind, "total": sc["total"], "gate": sc["gate"], **sc["components"],
                     "notes": sc["notes"], "metrics": sc["metrics"]})
        print(f"  {name:14} {sc['total']:.3f}  gate {sc['gate']:.0f}  " + " ".join(f"{k} {sc['components'][k]:.2f}" for k in ORDER)
              + ("  " + "; ".join(sc["notes"]) if sc["notes"] else ""), flush=True)
    lab = labels()
    lb = {r["name"]: (lab.get(r["name"]) or {}).get("label", 0) for r in rows}
    pos = [r for r in rows if lb[r["name"]] > 0]
    neg = [r for r in rows if lb[r["name"]] < 0]
    pairs = [(a["total"], b["total"]) for a in pos for b in neg]
    agree = (sum(1.0 if a > b else 0.5 if a == b else 0.0 for a, b in pairs) / len(pairs)) if pairs else None
    neg_ok = all(r["gate"] == 0 or r["total"] < NEG_MAX for r in neg)
    saturated = [k for k in ORDER if pos and all(r[k] >= 0.9999 for r in pos)]
    return {"version": SCORING_VERSION, "rows": rows, "labels": lb, "agreement": agree, "pairs": len(pairs),
            "negatives_ok": neg_ok, "saturated": saturated,
            "pass": bool(neg_ok and agree is not None and agree >= 0.9 and not saturated)}


def report(res: dict) -> str:
    from .fitness import ORDER
    lab = labels()
    L = [f"# Reference check, scoring version {res['version']}", "",
         f"**{'PASS' if res['pass'] else 'FAIL'}**: every negative gated out or under {NEG_MAX}: "
         f"{'yes' if res['negatives_ok'] else 'NO'}; positives above negatives in {res['agreement']:.0%} of "
         f"{res['pairs']} pairs (needs 90 %); dimensions at 1.00 for every positive: "
         f"{', '.join(res['saturated']) or 'none'}.", "",
         "| clip | label | total | gate | " + " | ".join(ORDER) + " | why it is labelled so / what the gate said |",
         "|---|---|---|---|" + "---|" * len(ORDER) + "---|"]
    for r in sorted(res["rows"], key=lambda r: -r["total"]):
        why = (lab.get(r["name"]) or {}).get("why", "")
        L.append(f"| {r['name']} | {res['labels'][r['name']]:+d} | {r['total']:.2f} | {r['gate']:.0f} | "
                 + " | ".join(f"{r[k]:.2f}" for k in ORDER) + f" | {why}" + (f"; {'; '.join(r['notes'])}" if r["notes"] else "") + " |")
    L += ["", "## Measures", "", "| clip | " + " | ".join(KEYS) + " |", "|---|" + "---|" * len(KEYS)]
    for r in res["rows"]:
        L.append(f"| {r['name']} | " + " | ".join(_fmt(r["metrics"].get(k)) for k in KEYS) + " |")
    return "\n".join(L) + "\n"


KEYS = ("lufs", "brightness_hz", "lra_lu", "swell_lu", "max_jump_db", "motion_oct", "spectral_change", "width",
        "low_correlation", "onsets_per_s", "beat", "crest_db", "repetition", "silence", "sub25_share", "air10k_share")


def _fmt(v):
    return "-" if v is None else f"{v:.3g}"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else "score"
    if cmd == "wav":
        from ..tools.safe_render import finish
        from scipy.io import wavfile
        d = ROOT / "media" / "reference"
        d.mkdir(parents=True, exist_ok=True)
        for name, *_ in CLIPS:
            x = clip(name, 45.0)
            wavfile.write(str(d / f"{name}.wav"), SR, (np.clip(x, -1, 1) * 32767).astype(np.int16))
            print(d / f"{name}.wav")
        return 0
    res = score()
    text = report(res)
    (REF / "reports").mkdir(exist_ok=True)
    (REF / "reports" / f"{res['version']}.md").write_text(text)
    print(text)
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
