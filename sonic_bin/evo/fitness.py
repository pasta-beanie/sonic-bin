"""Fitness: how ALIVE an organism sounds, measured by Ears on an offline pre-listen.

See docs/fitness.md for the reasoning. Every component is 0-1:
  homeostasis  in its target bands most of the time, but not all the time (best ~75 %)
  novelty      repeats with variation: neither a frozen loop nor dissolving into noise
  structure    self-similarity at several timescales (< 2 s, 2-8 s, > 8 s)
  recovery     after a disturbance (one is forced at 15 s) it finds its way back, quickly
  form         sections are audible, contrast, and return
  sound        does it sound good: energy spread over the spectrum, loudness that breathes,
               and development over the minute instead of a loop in place
A gate sets fitness to 0 for anything unhealthy (non-finite, safety mute, too quiet,
too loud, almost all silence). total = gate * weighted sum (WEIGHTS).
"""
from __future__ import annotations

import math

import numpy as np

PRELISTEN_S = 40.0
FORCED_DISTURBANCE_S = 15.0
WEIGHTS = {"sound": 0.40, "homeostasis": 0.10, "novelty": 0.15, "structure": 0.15, "recovery": 0.05, "form": 0.15}
STRUCTURE_PROMINENCE = 0.2      # how much clearer than usual a repeat must be to count (journal exp. 1)
SETTLED = 0.2                   # tension at or below this counts as recovered (journal exp. 1)


def _tri(x, best, width):
    """1 at `best`, falling linearly to 0 at best +/- width."""
    return max(0.0, 1.0 - abs(x - best) / width)


def evaluate(genome: dict, seconds: float = PRELISTEN_S) -> dict:
    from ..config import defaults
    from ..ears.capture import _event_dict, split_cyber
    from ..ears.features import analyse
    from ..engine.piece import PieceInstance
    from ..tools.offline import render
    from .organism import build_module
    sr = 48000
    form = (genome.get("form") or {}).get("sections") or []
    if len(form) >= 2 and seconds >= 20:             # the full listen hears the whole form once
        bar_s = 60 * 4 / genome.get("bpm", 120)
        seconds = min(90.0, max(seconds, sum(s_["bars"] for s_ in form) * bar_s + 4))
    inst = PieceInstance(build_module(genome), None, sr, defaults()["safety"])
    has_cyber = inst.cyber_spec is not None
    cmds = [(0.1 + FORCED_DISTURBANCE_S, ("cyber", "disturb"))] if has_cyber else []
    r = render(inst, seconds, capture_pre=False, preroll=0.1, commands=cmds)
    start = int(0.1 * sr)
    audio = r.audio[start:]
    out = {"seconds": seconds, "components": {}, "gate": 1.0, "notes": []}
    # --- gate ---
    if not np.isfinite(audio).all() or r.engine.bus.muted:
        out.update(gate=0.0, total=0.0)
        out["notes"].append("unhealthy: non-finite output or safety mute")
        return out
    evs = [_event_dict(e, start, r.latency, sr) for e in r.events]
    evs = [e for e in evs if 0 <= e["t"] < len(audio) / sr]
    music, cyb = split_cyber(evs)
    F = analyse(audio, sr, music)
    S = F["summary"]
    lufs = S["loudness"]["lufs_integrated"]
    sil = S["silence"]["ratio"]
    out["descriptors"] = {
        "lufs": lufs, "centroid": S["spectrum"]["centroid_median_hz"], "flatness": S["spectrum"]["flatness_median"],
        "density": S["rhythm"]["per_second"], "silence": sil, "width": S["stereo"]["width"],
        "repetition": S["structure"]["repetition"],
    }
    if lufs is None or lufs < -48 or lufs > -12:
        out["gate"] = 0.0
        out["notes"].append(f"loudness out of range ({lufs})")
    if sil > 0.9:
        out["gate"] = 0.0
        out["notes"].append(f"almost all silence ({sil:.0%})")
    # --- homeostasis ---
    targets = (inst.cyber_spec.targets if has_cyber else {})
    if targets and cyb:
        fr = []
        for name, (tgt, tol) in targets.items():
            d = np.array(cyb.get("sensor", {}).get(name, []))
            if len(d):
                d = d[d[:, 0] > 8.0]
                if len(d):
                    fr.append(float(np.mean(np.abs(d[:, 1] - tgt) <= tol)))
        f = float(np.mean(fr)) if fr else 0.0
        out["in_band"] = f
        h = _tri(f, 0.75, 0.5)
    else:
        h = 0.25
        out["notes"].append("no self-regulation")
    # --- novelty ---
    rep = S["structure"]["repetition"] or 0.0
    s_rep = _tri(rep, 0.8, 0.35)
    flat = S["spectrum"]["flatness_median"] or 0.0
    noise_pen = 1.0 - max(0.0, min(1.0, (flat - 0.3) / 0.4))
    nov = cyb.get("sensor", {}).get("novelty", []) if cyb else []
    nmean = float(np.mean([v for t, v in nov if t > 5])) if nov else 0.2
    s_nov = 1.0 if 0.1 <= nmean <= 0.45 else max(0.0, 1 - min(abs(nmean - 0.1), abs(nmean - 0.45)) / 0.25)
    n = (0.5 * s_rep + 0.5 * s_nov) * noise_pen
    # --- structure: self-similarity at several timescales ---
    lp = np.array(F["structure_detail"].get("lag_profile", []))
    step = F["structure_detail"].get("step_s", 0.25)
    hits = 0
    if len(lp) > 8:
        lags = (np.arange(len(lp)) + 1) * step
        base = float(np.median(lp))
        for lo, hi in ((0.25, 2.0), (2.0, 8.0), (8.0, seconds / 2)):
            m = (lags >= lo) & (lags < hi)
            if m.any() and float(lp[m].max()) - base > STRUCTURE_PROMINENCE:
                hits += 1
    bpm_ = len(S["structure"]["boundaries"]) / (seconds / 60)
    s_bound = 1.0 if 1 <= bpm_ <= 8 else max(0.0, 1 - min(abs(bpm_ - 1), abs(bpm_ - 8)) / 6)
    st = 0.7 * hits / 3 + 0.3 * s_bound
    # --- recovery ---
    rec = 0.3
    if has_cyber and cyb.get("tension"):
        ten = np.array(cyb["tension"])
        dist_t = [t for t, txt in r.engine.cyber.log if "disturbance" in txt]
        scores = []
        for td in dist_t:
            if td > seconds - 10:
                continue
            after = ten[(ten[:, 0] > td + 0.5) & (ten[:, 0] < td + 25)]
            before = ten[(ten[:, 0] > td - 5) & (ten[:, 0] < td)]
            pre = float(before[:, 1].mean()) if len(before) else 0.0
            peak = float(after[after[:, 0] < td + 8, 1].max()) if len(after) else pre
            if peak < pre + 0.05:
                scores.append(0.6)              # barely felt it: neither credit nor blame
                continue
            ok = np.flatnonzero(after[:, 1] <= SETTLED)
            scores.append(0.0 if not len(ok) else 1.0 - 0.6 * min(1.0, (after[ok[0], 0] - td) / 25.0))
        rec = float(np.mean(scores)) if scores else 0.3
        out["disturbances_heard"] = len(scores)
    fm, form_info = form_score(music, F, seconds)
    out["form"] = form_info
    snd, sound_info = sound_score(F)
    out["sound"] = sound_info
    comp = {"sound": round(snd, 4), "homeostasis": round(h, 4), "novelty": round(n, 4), "structure": round(st, 4), "recovery": round(rec, 4),
            "form": round(fm, 4)}
    out["components"] = comp
    out["timescales"] = hits
    if has_cyber and r.engine.cyber is not None and r.engine.cyber.memory is not None:
        out["memory"] = dict(r.engine.cyber.memory)
        out["step_changes"] = sum(x.step_changes for x in r.engine.cyber.regs)
    out["total"] = round(out["gate"] * sum(WEIGHTS[k] * v for k, v in comp.items()), 4)
    return out


def sound_score(F: dict) -> tuple[float, dict]:
    """Does it sound good? Three plain measures, each 0-1, averaged:
      balance      energy spread over sub/low/mid/high/ultra (all in one band = thin)
      dynamics     short-term loudness range of the audible part: best ~8 dB (flat = dull, huge = erratic)
      development  the last third sounds different from the first (loudness/brightness/density):
                   it goes somewhere instead of looping in place"""
    S, s = F["summary"], F["series"]
    sh = np.array([v for v in (S["spectrum"].get("bands_share") or {}).values()], float)
    sh = sh[sh > 0] / sh.sum() if sh.sum() > 0 else np.array([1.0])
    ent = float(-(sh * np.log(sh)).sum() / math.log(5))
    balance = _tri(ent, 0.7, 0.55)
    ls = np.asarray(s["lufs_s"], float)
    ls = ls[np.isfinite(ls) & (ls > -60)]
    lra = float(np.percentile(ls, 90) - np.percentile(ls, 10)) if len(ls) > 10 else 0.0
    dynamics = _tri(lra, 8.0, 12.0)
    t = np.asarray(s["t"], float)
    cols = [np.asarray(s["rms_db"], float) / 30.0,
            np.log2(np.maximum(np.nan_to_num(np.asarray(s["centroid"], float), nan=100.0), 100.0) / 100.0) / 7.0,
            np.asarray(s["density"], float) / 8.0]
    spread = 0.0
    if len(t) > 30:
        third = t[-1] / 3
        a, b = t < third, t >= 2 * third
        spread = float(np.linalg.norm([np.nanmean(c[b]) - np.nanmean(c[a]) for c in cols]))
    development = min(1.0, spread / 0.25)
    score = (balance + dynamics + development) / 3
    return score, {"balance": round(balance, 3), "band_entropy": round(ent, 3), "dynamics": round(dynamics, 3),
                   "lra_db": round(lra, 1), "development": round(development, 3), "spread": round(spread, 3)}


def form_score(events: list, F: dict, seconds: float) -> tuple[float, dict]:
    """Form: are the sections audible (Ears hears a change within 1 s of each section
    change), do they contrast (loudness, brightness, density differ), and does
    anything return (a later section that sounds like an earlier, non-adjacent one)?"""
    secs = sorted(e["t"] for e in events if e["kind"] == "section")
    starts = [t for t in secs if t > 0.5]
    if len(starts) < 1:
        return 0.2, {"sections_heard": 1}
    heard = F["summary"]["structure"]["boundaries"]
    audible = float(np.mean([any(abs(b - t) <= 1.0 for b in heard) for t in starts]))
    s = F["series"]
    t = np.asarray(s["t"], float)
    cols = [np.asarray(s["rms_db"], float) / 30.0,
            np.log2(np.maximum(np.nan_to_num(np.asarray(s["centroid"], float), nan=100.0), 100.0) / 100.0) / 7.0,
            np.asarray(s["density"], float) / 8.0]
    bounds = [0.0] + starts + [seconds]
    vecs = []
    for a, b in zip(bounds, bounds[1:]):
        m = (t >= a + 0.3) & (t < b - 0.1)
        if m.sum() >= 3:
            vecs.append(np.array([float(np.nanmean(c[m])) for c in cols]))
    if len(vecs) < 2:
        return 0.2 + 0.3 * audible, {"audible": audible}
    adj = [float(np.linalg.norm(vecs[i + 1] - vecs[i])) for i in range(len(vecs) - 1)]
    contrast = min(1.0, float(np.mean(adj)) / 0.4)
    ret = 0.0
    for i in range(len(vecs)):
        for j in range(i + 2, len(vecs)):
            if float(np.linalg.norm(vecs[j] - vecs[i])) < 0.5 * float(np.mean(adj)):
                ret = 1.0
    score = 0.4 * audible + 0.4 * contrast + 0.2 * ret
    return score, {"audible": round(audible, 3), "contrast": round(contrast, 3), "return": ret, "sections": len(vecs)}
