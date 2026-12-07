"""The 7 Dec day session's listening lab: controlled comparisons for the new pad sources, the pad's
influence, inheritance and the drone-texture coupling. Read-only on every population: organisms are
read, changed in memory (or in a scratch folder) and rendered through the normal renderer (the
four-node group in the ambient world, with its room and echo, as live). Nothing is bred, voted,
saved to evo/ or sent to the Pi.

    python -m sonic_bin.tools.voice_lab sketches   # each pad source alone, then in the mix
    python -m sonic_bin.tools.voice_lab pads       # the pad's three conditions, two pads each
    python -m sonic_bin.tools.voice_lab lineage    # a parent, three near children, one far child (saved + reloaded)
    python -m sonic_bin.tools.voice_lab couple     # the drone making room in the texture: off, subtle, exaggerated
    python -m sonic_bin.tools.voice_lab long       # one uninterrupted take (default 6 min)

Everything goes to renders/day-2026-12-07/<experiment>/: raw/ (the render as it came out, for
measuring), listen/ (each at the same loudness, labelled A, B, C... in a shuffled order) and key.md
(which is which, with Ears' numbers): listen blind first, then open the key.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "renders" / "day-2026-12-07"
SEED = 17
LISTEN_LUFS = -20.0
# lineup A: the four Ben saved with S on 5 Dec (evo/combos/ambient/20261205-234432.toml)
LINEUP_A = {"drone": "a00716", "pad": "a00724", "texture": "a00557", "accents": "a00715"}
# lineup B: the four playing at his last reaction (ears/moments, 7 Dec 10:34): a contrasting room
LINEUP_B = {"drone": "a02020", "pad": "a02043", "texture": "a01089", "accents": "a02041"}

# the pad's conditions (styles/ambient.py laid over; nothing else in the world changes)
WASH = {"with": "pad", "source": "pad", "octave": 1, "level": 0.22, "factor": 12, "window_s": 0.8, "spread": 0.15,
        "band": (90.0, 1500.0)}
ORIGINAL = {}
SHARED = {"stretch": ({**WASH, "voice": "pad"},)}                       # 2: the wash stretched from the pad's voice
INDEPENDENT = {"gains_db": {"pad": -10.0}, "stretch": ({**WASH, "level": 0.13},)}   # 3: the pad heard, the wash lower


def genomes(ids: dict) -> dict:
    from sonic_bin.evo.genome import validate
    from sonic_bin.evo.view import find_genome
    return {gid: validate(find_genome(gid))[0] for gid in set(ids.values())}


def with_source(g: dict, src: dict | None, new_id: str) -> dict:
    """A copy of genome g with this pad source (None: the original wash), under a new id."""
    from sonic_bin.evo.genome import validate
    h = copy.deepcopy(g)
    h["id"] = new_id
    h.pop("source", None)
    if src:
        h["source"] = dict(src)
    return validate(h)[0]


def render(four: dict, gmap: dict, seconds: float, world: dict | None = None, solo=None, seed: int = SEED):
    """(audio, sr, group, block times): the four (part -> id) from gmap in the ambient world with `world`
    laid over it, rendered offline as live (room and echo)."""
    from sonic_bin.config import load
    from sonic_bin.engine.piece import PieceInstance
    from sonic_bin.evo.audition import live_settings
    from sonic_bin.nodes.group import ROLES, build_group
    from sonic_bin.tools.offline import render as off
    cfg = load()
    live = live_settings(cfg)
    styles = {k: dict(v) for k, v in (live["styles"] or {}).items()}
    styles["ambient"] = {**styles.get("ambient", {}), **(world or {})}
    m = build_group(dict(four), style="ambient", seed=seed, gains_db=live["gains_db"], styles=styles,
                    candidates={r: [] for r in ROLES}, rate=0.0, genomes=gmap)
    sr = cfg["audio"]["samplerate"]
    inst = PieceInstance(m, seed, sr, cfg["safety"])
    r = off(inst, seconds, seed=seed, sr=sr, capture_pre=False, cfg=cfg, depth=True, solo=solo)
    group = getattr(inst.ctx.state, "group", None)
    return np.asarray(r.audio, np.float64), sr, group, r.block_times


def ears(x: np.ndarray, sr: int, skip_s: float = 0.0) -> dict:
    """Ears' numbers on a render (after skip_s): the s4 total, its six dimensions and a few plain measures."""
    from sonic_bin.ears.features import analyse
    from sonic_bin.evo.fitness import score
    y = x[int(skip_s * sr):]
    s = score(analyse(y, sr), len(y) / sr)
    M = s["metrics"]
    return {"total": s["total"], "gate": s["gate"], **{k: round(v, 3) for k, v in s["components"].items()},
            "lufs": None if M["lufs"] is None else round(M["lufs"], 1), "brightness_hz": round(M["brightness_hz"], 0),
            "noisiness": round(M["noisiness"], 4), "width": round(M["width"], 3),
            "spectral_change": round(M["spectral_change"], 4), "lra_lu": M["lra_lu"] and round(M["lra_lu"], 2),
            "notes": s["notes"]}


def band_db(x: np.ndarray, sr: int, lo: float, hi: float) -> float:
    """Energy in a band, dB (for low-mid build-up)."""
    m = x.mean(axis=1)
    S = np.abs(np.fft.rfft(m * np.hanning(len(m)))) ** 2
    f = np.fft.rfftfreq(len(m), 1 / sr)
    return round(float(10 * np.log10(S[(f >= lo) & (f < hi)].sum() / max(1e-30, S.sum()))), 2)


def health(x: np.ndarray, times: np.ndarray, sr: int, block: int = 512) -> dict:
    """Non-finite samples, peak, the biggest sample-to-sample jump, and the engine's block times."""
    fin = bool(np.isfinite(x).all())
    budget = block / sr
    t = np.asarray(times)
    return {"finite": fin, "peak_db": round(float(20 * np.log10(max(1e-9, np.abs(x).max()))), 2),
            "max_step": round(float(np.abs(np.diff(x, axis=0)).max()), 4),
            "block_median_pct": round(float(np.median(t)) / budget * 100, 1) if len(t) else None,
            "block_p99_pct": round(float(np.percentile(t, 99)) / budget * 100, 1) if len(t) else None,
            "first_block_pct": round(float(t[0]) / budget * 100, 1) if len(t) else None,
            "late_blocks": int((t > budget).sum()) if len(t) else None}


class Session:
    """One experiment's folder: raw renders, loudness-matched blind copies and the key."""

    def __init__(self, name: str, rng_seed: int = 7):
        self.dir = OUT / name
        (self.dir / "raw").mkdir(parents=True, exist_ok=True)
        (self.dir / "listen").mkdir(parents=True, exist_ok=True)
        self.items: list = []
        self.rng = np.random.default_rng(rng_seed)

    def add(self, label: str, x: np.ndarray, sr: int, info: dict) -> None:
        from scipy.io import wavfile
        wavfile.write(str(self.dir / "raw" / f"{label}.wav"), sr, x.astype(np.float32))
        self.items.append((label, x, sr, info))
        print(f"  {label}: {json.dumps(info, default=str)[:400]}", flush=True)

    def finish(self, title: str, notes: str = "", groups: list | None = None) -> None:
        """groups: lists of labels to blind together (default: all together)."""
        from sonic_bin.tools.safe_render import write
        groups = groups or [[it[0] for it in self.items]]
        by = {it[0]: it for it in self.items}
        lines = [f"# {title}", "", notes, "", "Listen to listen/ first; this is the answer key.", ""]
        for gi, labels in enumerate(groups):
            order = list(labels)
            self.rng.shuffle(order)
            lines.append(f"## Set {gi + 1}" if len(groups) > 1 else "## Key")
            lines.append("")
            lines.append("| file | what it is | Ears total | brightness Hz | noisiness | width | spectral change | LRA LU |")
            lines.append("|---|---|---|---|---|---|---|---|")
            for i, lab in enumerate(order):
                _, x, sr, info = by[lab]
                name = f"set{gi + 1}_{chr(65 + i)}.wav" if len(groups) > 1 else f"{chr(65 + i)}.wav"
                write(self.dir / "listen" / name, x, sr, lufs=LISTEN_LUFS)
                e = info.get("ears", {})
                lines.append(f"| {name} | {lab} | {e.get('total')} | {e.get('brightness_hz')} | {e.get('noisiness')} | "
                             f"{e.get('width')} | {e.get('spectral_change')} | {e.get('lra_lu')} |")
            lines.append("")
        lines.append("## Details")
        lines.append("")
        for lab, _, _, info in self.items:
            lines.append(f"- **{lab}**: `{json.dumps(info, default=str)}`")
        (self.dir / "key.md").write_text("\n".join(lines) + "\n")
        print(f"wrote {self.dir}", flush=True)


# ------------------------------------------------------------------------- experiments
def sketches(seconds_solo: float = 40.0, seconds_mix: float = 90.0) -> None:
    """Each source on the same notes (lineup A's pad and chords): alone (the pad's layer only, no wash),
    then in the whole mix with the pad heard (condition 3)."""
    from sonic_bin.evo.sources import SKETCHES
    g = genomes(LINEUP_A)
    pad = g[LINEUP_A["pad"]]
    solo_world = {"gains_db": {"pad": 0.0}, "stretch": ({**WASH, "level": 0.0},),
                  "enter": {"pad": 0}}
    names = ["wash_original"] + list(SKETCHES)
    s = Session("1_sketches_solo")
    for name in names:
        gm = dict(g)
        gm["p_" + name] = with_source(pad, SKETCHES.get(name), "p_" + name)
        four = {**LINEUP_A, "pad": "p_" + name}
        x, sr, grp, times = render(four, gm, seconds_solo, solo_world, solo={"pad"})
        s.add(name, x, sr, {"ears": ears(x, sr, 8.0), "health": health(x, times, sr),
                            "low_mid_150_400_db": band_db(x, sr, 150, 400)})
    s.finish("Pad sources alone, on the same notes",
             "Lineup A's pad (a00724) and chords, seed 17, the pad's layer soloed with the world's wash at 0. "
             "The room and echo are as live. 40 s each (the chord moves once or twice).")
    m = Session("2_sketches_mix")
    for name in ["world_original"] + names:
        gm = dict(g)
        if name == "world_original":
            x, sr, grp, times = render(LINEUP_A, gm, seconds_mix, ORIGINAL)
        else:
            gm["p_" + name] = with_source(pad, SKETCHES.get(name), "p_" + name)
            x, sr, grp, times = render({**LINEUP_A, "pad": "p_" + name}, gm, seconds_mix, INDEPENDENT)
        m.add(name, x, sr, {"ears": ears(x, sr, 20.0), "health": health(x, times, sr),
                            "low_mid_150_400_db": band_db(x, sr, 150, 400)})
    m.finish("Pad sources in the whole mix",
             "Lineup A, seed 17, 90 s. world_original: the world as it is (pad silent, the world's wash). The others: "
             "condition 3, the pad heard at -10 dB with the wash lowered from 0.22 to 0.13. The pad comes in at bar 2 (8 s), "
             "the accents at bar 7 (28 s).")


def pads(seconds: float = 120.0) -> None:
    """The pad's three conditions, each with two different pads over an otherwise identical ensemble."""
    from sonic_bin.evo.sources import SKETCHES
    g = genomes(LINEUP_A)
    pad = g[LINEUP_A["pad"]]
    two = {"pad_res_bowed": with_source(pad, SKETCHES["res_bowed"], "pad_res_bowed"),
           "pad_fm_bloom": with_source(pad, SKETCHES["fm_bloom"], "pad_fm_bloom")}
    s = Session("3_pads")
    labels = []
    for cond, world in (("1_original", ORIGINAL), ("2_shared", SHARED), ("3_independent", INDEPENDENT)):
        for pid, pg in two.items():
            gm = {**g, pid: pg}
            x, sr, grp, times = render({**LINEUP_A, "pad": pid}, gm, seconds, world)
            lab = f"{cond}__{pid}"
            labels.append(lab)
            v = grp.view["nodes"]["pad"] if grp is not None and grp.view else {}
            s.add(lab, x, sr, {"ears": ears(x, sr, 20.0), "health": health(x, times, sr),
                               "low_mid_150_400_db": band_db(x, sr, 150, 400),
                               "page_says": {"silent": v.get("silent"), "influence": v.get("influence")}})
    # how different do the two pads make each condition? (the same seconds, sample by sample)
    by = {it[0]: it[1] for it in s.items}
    diffs = {}
    for cond in ("1_original", "2_shared", "3_independent"):
        a, b = by[f"{cond}__pad_res_bowed"], by[f"{cond}__pad_fm_bloom"]
        n = min(len(a), len(b))
        d = a[:n] - b[:n]
        diffs[cond] = round(float(10 * np.log10(max(1e-30, (d ** 2).mean()) / max(1e-30, (a[:n] ** 2).mean()))), 2)
    s.finish("Two pads in each of the pad's three conditions",
             "Lineup A, seed 17, 120 s; only the pad organism differs within a condition (a resonator pad, bowed, vs an FM "
             "pad that blooms; same pad genes otherwise). 1 original: the pad silent, the world's fixed wash. 2 shared: the "
             "wash is stretched from the pad's own voice. 3 independent: the pad heard at -10 dB, the wash lowered. "
             f"Difference between the two pads, as energy of (A - B) relative to A, dB (lower = more alike; -inf = identical): "
             f"{diffs}", groups=[[l for l in labels if l.startswith(c)] for c in ("1_", "2_", "3_")])


def lineage(seconds: float = 90.0) -> None:
    """A resonator pad as parent, three near children (one source step each, as the breeder's op_source),
    one far child (a family change and four other changes): each saved to a scratch folder, reloaded,
    validated, and rendered in condition 3 (the pad heard). The rest of the four never change."""
    from sonic_bin.evo import genome as G
    from sonic_bin.evo.operators import mutate
    from sonic_bin.evo.sources import SKETCHES, describe, distance, mutate_source
    g = genomes(LINEUP_A)
    parent = with_source(g[LINEUP_A["pad"]], SKETCHES["res_bowed"], "x_parent")
    scratch = OUT / "4_lineage" / "genomes"
    scratch.mkdir(parents=True, exist_ok=True)
    kids = []
    rng = np.random.default_rng(2026_12_07)
    from sonic_bin.evo.sources import SCHEMA as SRC
    seed = 0
    while len(kids) < 3:                            # one ordinary step each: at least half the breeder's typical
        seed += 1                                   # step (STEP x range), a different gene each
        c = copy.deepcopy(parent)
        note = mutate_source(c, np.random.default_rng(seed), family_change=0.0)
        gene = note.split()[0].split(".")[1]
        lo, hi = SRC["resonator"][gene]
        if abs(c["source"][gene] - parent["source"][gene]) < 0.06 * (hi - lo) or any(gene in k[1][0] for k in kids):
            continue
        c, rep = G.validate({**c, "id": f"x_child{len(kids) + 1}", "parents": ["x_parent"], "generation": 1})
        kids.append((c, [note, f"(mutation seed {seed})"] + rep))
    far = copy.deepcopy(parent)
    notes = [mutate_source(far, np.random.default_rng(5), family_change=1.0)]
    far, more = mutate({**far, "id": "x_far"}, np.random.default_rng(11), n_ops=4)
    far["id"], far["parents"], far["generation"] = "x_far", ["x_parent"], 1
    kids.append((far, notes + more))
    loaded = {}
    for gg, _ in [(parent, [])] + kids:
        G.save(gg, scratch / f"{gg['id']}.toml")
        back = G.validate(G.load(scratch / f"{gg['id']}.toml"))[0]
        assert back == G.validate(gg)[0], f"{gg['id']} changed on save and reload"
        loaded[gg["id"]] = back
    s = Session("4_lineage")
    solo_world = {"gains_db": {"pad": 0.0}, "stretch": ({**WASH, "level": 0.0},), "enter": {"pad": 0}}
    ids = ["x_parent"] + [k[0]["id"] for k in kids]
    for how, world, solo, secs in (("solo", solo_world, {"pad"}, 40.0), ("shared", SHARED, None, seconds)):
        for gid in ids:
            gm = {**g, gid: loaded[gid]}
            x, sr, grp, times = render({**LINEUP_A, "pad": gid}, gm, secs, world, solo=solo)
            why = next((n for k, n in kids if k["id"] == gid), [])
            s.add(f"{how}__{gid}", x, sr, {"ears": ears(x, sr, 8.0 if solo else 20.0), "health": health(x, times, sr),
                                           "source": describe(loaded[gid]),
                                           "source_distance_from_parent": round(distance(loaded["x_parent"], loaded[gid]), 3),
                                           "pad_distance_from_parent": round(G.part_distance(loaded["x_parent"], loaded[gid], "pad"), 3),
                                           "changes": why})
    s.finish("A resonator pad and its descendants",
             "Lineup A, seed 17. Set 1: the pad alone (40 s, the wash off). Set 2: the whole mix in condition 2 (the "
             "world's wash stretched from the pad's voice, 90 s). Every genome was saved to genomes/ here and read back "
             "before rendering (save and reload agree). Children 1-3: one ordinary step of one of the source's own genes "
             "each (the breeder's op_source; steps under half its typical size skipped, seeds noted). x_far: a family "
             "change and four more changes of any kind (operators.mutate).",
             groups=[[f"solo__{i}" for i in ids], [f"shared__{i}" for i in ids]])


def couple(seconds: float = 300.0) -> None:
    """The drone making room in the texture: off, subtle (20 %), exaggerated (60 %). The drone's range
    (lo_db, hi_db) is measured first, from a pass with the coupling at a trace (it reads but barely acts)."""
    g = genomes(LINEUP_A)
    probe = {"couple": {"amount": 1e-6}}
    x, sr, grp, _ = render(LINEUP_A, g, seconds, probe)
    dbs = np.array([r[1] for r in grp.couple_log if r[1] is not None])
    lo, hi = float(np.percentile(dbs, 10)), float(np.percentile(dbs, 90))
    print(f"  drone energy per bar: 10th {lo:.1f} dB, 90th {hi:.1f} dB, n={len(dbs)}", flush=True)
    s = Session("5_couple")
    logs = {}
    for name, amt in (("off", 0.0), ("subtle_20pc", 0.2), ("exaggerated_60pc", 0.6)):
        w = {"couple": {"amount": amt, "floor": 0.3, "lo_db": round(lo, 1), "hi_db": round(hi, 1)}}
        x, sr, grp, times = render(LINEUP_A, g, seconds, w)
        log = grp.couple_log
        logs[name] = log
        sc = [r[4] for r in log] or [1.0]
        s.add(name, x, sr, {"ears": ears(x, sr, 20.0), "health": health(x, times, sr),
                            "density_scale_min": min(sc), "density_scale_mean": round(float(np.mean(sc)), 3),
                            "bars_logged": len(log)})
    (s.dir / "log.json").write_text(json.dumps({"lo_db": lo, "hi_db": hi, "logs": logs}))
    s.finish("The drone makes room in the texture",
             f"Lineup A, seed 17, {seconds:.0f} s. The drone's loudness per bar (its own layer, before the room) is mapped "
             f"from {lo:.1f} dB (0) to {hi:.1f} dB (1), smoothed (6 s up, 16 s down), and thins the texture's clouds by up to "
             "the amount, never under 30 % of their bred density. off is the world exactly as before. log.json has every bar: "
             "(time, drone dB, wanted, smoothed, density scale).")


def long_take(seconds: float = 360.0) -> None:
    """One uninterrupted take: lineup A with the strongest new voice (set below after listening to the sketches)."""
    from sonic_bin.evo.sources import SKETCHES
    g = genomes(LINEUP_A)
    pick = LONG_PICK
    gm = {**g, "p_long": with_source(g[LINEUP_A["pad"]], SKETCHES[pick], "p_long")}
    s = Session("6_long_take")
    for name, four, world in (("original", LINEUP_A, ORIGINAL), (f"{pick}_independent", {**LINEUP_A, "pad": "p_long"}, INDEPENDENT)):
        t = time.perf_counter()
        x, sr, grp, times = render(four, gm, seconds, world)
        s.add(name, x, sr, {"ears": ears(x, sr, 20.0), "health": health(x, times, sr),
                            "render_s": round(time.perf_counter() - t, 1)})
    s.finish("One uninterrupted take", f"Lineup A, seed 17, {seconds:.0f} s, the original world and condition 3 with {pick}.")


LONG_PICK = "res_bowed"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["sketches", "pads", "lineage", "couple", "long", "all"])
    ap.add_argument("--seconds", type=float, default=None)
    a = ap.parse_args()
    k = {} if a.seconds is None else {"seconds": a.seconds}
    run = {"sketches": sketches, "pads": pads, "lineage": lineage, "couple": couple, "long": long_take}
    for name in (run if a.what == "all" else [a.what]):
        print(f"== {name}", flush=True)
        run[name](**({} if name == "sketches" else k))


if __name__ == "__main__":
    main()
