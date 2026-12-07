"""A blind listening set: numbered WAVs in a shuffled order, all at one loudness, with the key kept apart.

Each clip keeps its own dynamics: every clip is brought to LEVEL_LUFS integrated by a plain gain. A clip
made mostly of spikes (sparse clicks) can't get there without flattening its attacks, so the limiter may
take at most MAX_LIMIT_DB off it; past that it plays quieter, and the key says by how much. The answers (what each clip is, its words, seed, spec and Ears' notes)
go in KEY.md, to open after voting; VOTES.md is the sheet, left blank.

    python -m sonic_bin.dreaming blind <dream folders...> --out ears/dreams/listening/<name> [--seed 1]
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .dream import ROOT, guard, rel

LEVEL_LUFS = -18.0
MAX_LIMIT_DB = 4.0
MAX_QUIET = 3               # most_distinct: at most this many mostly-silent clips (silence reads as far from everything)


def _read(wav: Path) -> tuple[np.ndarray, int]:
    from scipy.io import wavfile
    sr, x = wavfile.read(wav)
    x = x.astype(np.float64) / (32768.0 if x.dtype.kind == "i" else 1.0)
    return (x if x.ndim == 2 else np.stack([x, x], 1)), sr


def headroom_lufs(x: np.ndarray, sr: int) -> float:
    """The loudest integrated loudness this clip reaches by gain alone, its true peak at the ceiling."""
    from ..ears.features import loudness
    from ..tools.safe_render import CEILING_DB, true_peak_db
    return loudness(x, sr, sr // 10)["integrated"] + (CEILING_DB - 0.2 - true_peak_db(x))


def identity(folder: Path) -> dict:
    d = json.loads((folder / "dream.json").read_text())
    spec = d.get("spec", {})
    synth = spec.get("kind") == "synth"
    return {"what": ("NEW: synth dream, " + d.get("mechanism", "?")) if synth
            else f"BASELINE: current Dreaming Ears ({d.get('dreamer', 'bank')} dreamer, ambient world + donors)",
            "temperature": d.get("temperature"), "seed": spec.get("seed"), "text": d.get("text", ""),
            "spec": spec, "ears": d.get("ears", {}).get("one_breath", ""), "folder": rel(folder)}


def make(folders: list[str], out: str, seed: int = 1) -> Path:
    from scipy.io import wavfile
    from ..ears.features import loudness
    from ..tools.safe_render import check
    from .spread import profile, region
    out_dir = Path(out)
    out_dir = guard(out_dir if out_dir.is_absolute() else ROOT / out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    fs = [Path(f) if Path(f).is_absolute() else ROOT / f for f in folders]
    clips = [(f, *_read(f / "dream.wav")) for f in fs]
    from ..tools.safe_render import finish
    level = LEVEL_LUFS
    order = np.random.default_rng(seed).permutation(len(clips))
    key, rows = [], []
    for num, i in enumerate(order, 1):
        f, x, sr = clips[i]
        target = round(min(level, headroom_lufs(x, sr) + MAX_LIMIT_DB), 1)
        if target >= headroom_lufs(x, sr):
            y, lim = finish(x, sr, target, report=True)               # a little limiting on its loudest peaks
        else:
            y = x * 10 ** ((target - loudness(x, sr, sr // 10)["integrated"]) / 20)
            lim = {"gr_max_db": 0.0}
        c = check(y, sr, target)
        if not c["pass"]:                                             # limiting didn't hold: gain only, quieter
            target = round(headroom_lufs(x, sr), 1)
            y = x * 10 ** ((target - loudness(x, sr, sr // 10)["integrated"]) / 20)
            lim = {"gr_max_db": 0.0}
            c = check(y, sr, target)
        if not c["pass"]:
            raise ValueError(f"{f}: fails the safety check even by gain alone {c}")
        c["under_db"], c["limit_db"] = round(level - target, 1), lim["gr_max_db"]
        name = f"{num:02d}.wav"
        wavfile.write(out_dir / name, sr, y.astype(np.float32))
        p = profile(f)
        key.append({"clip": f"{num:02d}", "file": name, "seconds": round(len(x) / sr, 1), **identity(f),
                    "region": region(p), "lufs": c["lufs"], "true_peak_db": c["true_peak_db"], "safe": c["pass"],
                    "under_db": c["under_db"], "limiter_db": c["limit_db"],
                    "profile": {k: round(v, 3) for k, v in p.items() if not k.startswith("_")}})
        rows.append(f"| {num:02d} | {round(len(x) / sr)} s |  |  |")
    (out_dir / "key.json").write_text(json.dumps({"level_lufs": round(level, 2), "seed": seed, "clips": key}, indent=1))
    md = [f"# Key (open after voting)", "",
          f"All clips at {level:.1f} LUFS integrated, by gain (each keeps its own dynamics; a spiky clip gets at most "
          f"{MAX_LIMIT_DB:g} dB of limiting, else plays quieter, noted below). Shuffle seed {seed}.", ""]
    for k in key:
        md += [f"## {k['clip']}  ({k['seconds']:g} s): {k['what']}", "",
               f"- temperature {k['temperature']}, seed {k['seed']}, from `{k['folder']}`",
               f"- dream: {k['text']}", f"- Ears: {k['ears']}", f"- where it sits: {k['region']}",
               f"- loudness {k['lufs']} LUFS, true peak {k['true_peak_db']} dBTP, limiter took at most {k['limiter_db']} dB, "
               f"safety check {'pass' if k['safe'] else 'FAIL'}"
               + (f"; plays {k['under_db']} dB under the others (all spikes: louder would flatten them)" if k['under_db'] > 0.2 else ""),
               "", "```json", json.dumps(k["spec"], indent=1), "```", ""]
    (out_dir / "KEY.md").write_text("\n".join(md))
    (out_dir / "VOTES.md").write_text("# Votes\n\n+ liked, − not. Comment optional. The key is in KEY.md: open it after.\n\n"
                                      "| clip | length | +/− | comment |\n|---|---|---|---|\n" + "\n".join(rows) + "\n")
    print(f"listening set: {rel(out_dir)} ({len(key)} clips at {level:.1f} LUFS)")
    return out_dir


def most_distinct(cands: list, k: int, avoid: list = ()) -> list:
    """k of the candidate dream folders, chosen far apart: each next one the farthest from everything chosen
    and from `avoid` (the baselines). One per mechanism while there are mechanisms left; nothing within the
    variant line of a baseline; nothing that is almost all silence, and at most MAX_QUIET mostly silent ones
    (silence reads as far from everything: round 8's near-empty hybrid, and 5 of 8 quiet picks before the cap)."""
    from .spread import VARIANT, profile, vector
    cands = [Path(c) for c in cands]
    prof = {c: profile(c) for c in cands}
    mech = {c: json.loads((c / "dream.json").read_text()).get("mechanism", "?") for c in cands}
    A = [vector(profile(Path(a))) for a in avoid]
    pool = [c for c in cands if prof[c]["silence"] < 0.92
            and (not A or min(np.linalg.norm(vector(prof[c]) - a) for a in A) >= VARIANT)]
    chosen: list = []
    while len(chosen) < k and pool:
        used = {mech[c] for c in chosen}
        quiet = sum(prof[c]["silence"] > 0.5 for c in chosen)
        ok = [c for c in pool if quiet < MAX_QUIET or prof[c]["silence"] <= 0.5] or pool
        fresh = [c for c in ok if mech[c] not in used] or ok
        ref = A + [vector(prof[c]) for c in chosen]
        best = max(fresh, key=lambda c: min((np.linalg.norm(vector(prof[c]) - r) for r in ref), default=0.0))
        chosen.append(best)
        pool.remove(best)
    return chosen
