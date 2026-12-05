"""Fitness: how ALIVE an organism sounds, measured by Ears on an offline pre-listen.

See docs/fitness.md for the reasoning. Every component is 0-1:
  homeostasis  in its target bands most of the time, but not all the time (best ~75 %)
  novelty      repeats with variation: neither a frozen loop nor dissolving into noise
  structure    self-similarity at several timescales (< 2 s, 2-8 s, > 8 s)
  recovery     after a disturbance (one is forced at 15 s) it finds its way back, quickly
  form         sections are audible, contrast, and return
  sound        timbral motion: how far the brightness moves over the listen (s3, checked
               against the reference set; see sound_score)
s3 (2 December): recovery is timed from the tension peak; homeostasis is judged against
the target the organism was pursuing (section retargets, drift); the sound scale no longer
tops out at 5 octaves, so it still separates organisms (16/16 living scored 1.00 under s2).
A gate sets fitness to 0 for anything unhealthy (non-finite, safety mute, too quiet,
too loud, almost all silence). total = gate * weighted sum (WEIGHTS).
"""
from __future__ import annotations

import math

import numpy as np

PRELISTEN_S = 40.0
FORCED_DISTURBANCE_S = 15.0
SCORING_VERSION = "s3"          # bump on any change to the rules; recorded with every pre-listen
WEIGHTS = {"sound": 0.25, "homeostasis": 0.15, "novelty": 0.15, "structure": 0.15, "recovery": 0.10, "form": 0.20}
STRUCTURE_PROMINENCE = 0.2      # how much clearer than usual a repeat must be to count (journal exp. 1)
SOUND_FULL_OCT = 8.5             # brightness range (octaves) that scores sound = 1 (s3; s2 used 5)
SOUND_CURVE = 0.6                # < 1 lifts small ranges, so sustained tones are not pushed further behind than in s2
SETTLED_HOLD_S = 2.0             # ... and must stay there this long (s3: a passing dip is not recovery)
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
    out = {"seconds": seconds, "components": {}, "gate": 1.0, "notes": [], "version": SCORING_VERSION}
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
        f = in_band(cyb, targets)
        out["in_band"] = f
        h = _tri(f, 0.75, 0.5)
    else:
        h = 0.25
        out["notes"].append("no self-regulation")
    # --- novelty ---
    s_rep, noise_pen = repetition_score(S)
    nov = cyb.get("sensor", {}).get("novelty", []) if cyb else []
    nmean = float(np.mean([v for t, v in nov if t > 5])) if nov else 0.2
    s_nov = 1.0 if 0.1 <= nmean <= 0.45 else max(0.0, 1 - min(abs(nmean - 0.1), abs(nmean - 0.45)) / 0.25)
    n = (0.5 * s_rep + 0.5 * s_nov) * noise_pen
    # --- structure: self-similarity at several timescales ---
    st, hits = structure_score(F["structure_detail"], S, seconds)
    # --- recovery ---
    rec = 0.3
    if has_cyber and cyb.get("tension"):
        dist_t = [t for t, txt in r.engine.cyber.log if "disturbance" in txt]
        rec, heard = recovery_score(np.array(cyb["tension"]), dist_t, seconds)
        out["disturbances_heard"] = heard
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


def repetition_score(S: dict) -> tuple[float, float]:
    """Novelty's audio half: (repetition score, best at 0.8; noise penalty, 1 = not noise)."""
    rep = S["structure"]["repetition"] or 0.0
    flat = S["spectrum"]["flatness_median"] or 0.0
    return _tri(rep, 0.8, 0.35), 1.0 - max(0.0, min(1.0, (flat - 0.3) / 0.4))


def structure_score(sd: dict, S: dict, seconds: float) -> tuple[float, int]:
    """Self-similarity at three timescales (70 %) and 1-8 big changes a minute (30 %).
    sd: Ears' structure detail (lag_profile, step_s). Returns (score, timescales heard)."""
    lp = np.array(sd.get("lag_profile", []))
    step = sd.get("step_s", 0.25)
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
    return 0.7 * hits / 3 + 0.3 * s_bound, hits


def in_band(cyb: dict, targets: dict, settle_s: float = 8.0) -> float:
    """Share of the time each regulated sensor sat within tolerance of the target the
    organism was actually pursuing at that moment: its base target, moved by section
    retargets and slow drift (the `target` events). Mean over sensors; the first
    `settle_s` seconds are skipped."""
    fr = []
    for name, (tgt, tol) in targets.items():
        d = np.array(cyb.get("sensor", {}).get(name, []), float)
        if not len(d):
            continue
        d = d[d[:, 0] > settle_s]
        if not len(d):
            continue
        ev = np.array(sorted(cyb.get("target", {}).get(name, [])), float).reshape(-1, 2)
        goal = np.full(len(d), float(tgt))
        if len(ev):
            i = np.searchsorted(ev[:, 0], d[:, 0], side="right") - 1
            goal = np.where(i >= 0, ev[np.maximum(i, 0), 1], goal)
        fr.append(float(np.mean(np.abs(d[:, 1] - goal) <= tol)))
    return float(np.mean(fr)) if fr else 0.0


def _settled_at(ten: np.ndarray):
    """Time at which tension first falls to SETTLED and stays there for SETTLED_HOLD_S, or None."""
    start = None
    for t, v in ten:
        if v <= SETTLED:
            start = t if start is None else start
            if t - start >= SETTLED_HOLD_S:
                return float(start)
        else:
            start = None
    return None


def recovery_score(ten: np.ndarray, dist_times: list, seconds: float) -> tuple[float, int]:
    """How quickly tension settles after each disturbance, timed from the tension PEAK
    (not from the disturbance: a disturbance that builds slowly is not yet recovered
    from while it is still building), to the moment tension falls to SETTLED and stays
    there for SETTLED_HOLD_S (a passing dip is not a recovery). 1.0 = settled at once, 0.4 = took 25 s, 0 = never.
    A disturbance that barely raised tension scores a neutral 0.6. Returns (score, heard)."""
    scores = []
    for td in dist_times:
        if td > seconds - 10:
            continue
        before = ten[(ten[:, 0] > td - 5) & (ten[:, 0] < td)]
        pre = float(before[:, 1].mean()) if len(before) else 0.0
        win = ten[(ten[:, 0] >= td) & (ten[:, 0] < td + 8)]
        if not len(win) or float(win[:, 1].max()) < pre + 0.05:
            scores.append(0.6)              # barely felt it: neither credit nor blame
            continue
        t_peak = float(win[int(np.argmax(win[:, 1])), 0])
        after = ten[(ten[:, 0] > t_peak) & (ten[:, 0] < t_peak + 25 + SETTLED_HOLD_S)]
        t_ok = _settled_at(after)
        scores.append(0.0 if t_ok is None or t_ok - t_peak > 25 else 1.0 - 0.6 * min(1.0, (t_ok - t_peak) / 25.0))
    return (float(np.mean(scores)) if scores else 0.3), len(scores)


def sound_score(F: dict) -> tuple[float, dict]:
    """Does it sound alive? Timbral motion, the range of brightness over the listen
    (spectral centroid, 10th to 90th percentile, in octaves). s2 gave 1 at 5 octaves and
    saturated; s3 rises to 1 only at SOUND_FULL_OCT, about the widest range the analysis can
    report (silence counts as 50 Hz), along a gentle curve (SOUND_CURVE). Same order as s2,
    so the same 86 % agreement with the reference labels, and no ceiling. Against the
    reference set, sustained tones keep about half the score of the best-treated aesthetic,
    as under s2 (a straight line would have dropped them to a third).
    Silent moments count as dark, so moving between sound and silence is motion too.

    Chosen against the reference set (evo/reference, JOURNAL experiment 8): it separates the
    liked clips from the disliked ones (loops in place, a click wall) better than s1 did, and
    it does not care which band the music lives in, so sparse clicks and sub-heavy pulses are
    no longer penalised. Known weakness: sustained tones whose timbre is fixed on purpose
    score low, which is why this opinion carries a modest weight."""
    s = F["series"]
    cen = np.log2(np.maximum(np.nan_to_num(np.asarray(s["centroid"], float), nan=100.0), 50.0))
    rng = float(np.percentile(cen, 90) - np.percentile(cen, 10)) if len(cen) > 10 else 0.0
    motion = min(1.0, (rng / SOUND_FULL_OCT) ** SOUND_CURVE)
    return motion, {"timbral_motion": round(motion, 3), "brightness_range_oct": round(rng, 2)}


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
