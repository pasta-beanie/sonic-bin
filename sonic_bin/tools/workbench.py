"""The Organism Workbench (6 Dec): pick an organism from the current population, change its genes on a
copy, and hear the copy for 10 s through the normal signal chain and mastering. Read-only: nothing here
writes to the population, the Pi nursery, the lineage or the votes. The copy lives only in the request.

The habitat page serves it at /workbench (sonic_bin/web/bridge.py and workbench.html):

  organisms()              the living organisms (state.json "living"), with a line about each
  genes(gid)               every gene of one organism, as a slider: section, name, label, its permanent
                           range from genome.SCHEMA (choices are stepped through by name), its value
  edited(gid, edits)       the organism's genome with the edits laid over it, validated (clamped into
                           the permanent limits) and renamed <gid>_wb: a copy, never saved
  render_wav(genome, ...)  the copy, heard as audition.hear() hears every organism (all four parts in a
                           world, together from the first bar, the room and echo), then safe_render's
                           mastering (25 Hz high-pass, the world's loudness target, the true-peak limiter):
                           WAV bytes, made in a separate low-priority process so the live sound never waits

    python -m sonic_bin.tools.workbench                    the page on its own (no live set needed)
    python -m sonic_bin.tools.workbench render < g.json    one render: genome JSON in, WAV out (the page's helper)
    python -m sonic_bin.tools.workbench sweep [ids...]     which genes make the biggest audible difference (Ears)
"""
from __future__ import annotations

import copy
import io
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RENDER_S = 10.0
WARM_S = 20.0               # heard first and left out, so the parts have faded in (a drone's attack is up to 20 s,
                            # a pad's 15): without it a 10 s render is mostly the drone arriving
MAX_RENDER_S = 30.0
WORLDS = ("ambient",)       # one world since 6 Dec evening (the four merged)
TIMEOUT_S = 180
_ONE_AT_A_TIME = threading.Lock()

# what each gene does, in plain words (shown under its slider)
LABELS = {
    "tuning": {"root_hz": "the drone's root note", "mode": "the scale every part plays in"},
    "drone": {"level": "how loud the drone is", "fifth": "how much of the fifth above sits with the root",
              "octave": "the drone an octave up", "warmth": "how saturated and warm the drone is",
              "drift_cents": "how far the drone's pitch wanders", "drift_s": "how slowly it wanders",
              "attack_s": "how slowly the drone fades in"},
    "pad": {"level": "how loud the pad is", "wave": "the pad's raw tone (saw is buzzy, sine is pure)",
            "bright": "how open the pad's filter is", "detune_cents": "how far apart its copies are tuned (chorus)",
            "copies": "how many detuned copies play each note", "attack_s": "how slowly each chord fades in",
            "release_s": "how slowly each chord fades out", "lfo_s": "how slowly the filter sweeps",
            "lfo_depth": "how far the filter sweeps", "width": "how wide the pad is in stereo",
            "voicing": "how far apart the chord's notes are spread", "octave": "the pad's register",
            "colour": "how the chord is stacked"},
    "texture": {"level": "how loud the granular cloud is", "grain_ms": "how long each grain is",
                "density_hz": "how many grains a second", "scan_jitter": "how scattered the grains are",
                "reverse": "grains played backwards", "shimmer": "the octave-up shimmer on the grains",
                "pitch_ratios": "the pitches the grains are played at", "cloud_s": "how long each cloud lasts",
                "gap": "the pause between clouds", "octave": "the cloud's register",
                "field": "which field recording sits underneath", "field_level": "how loud the field recording is",
                "field_band": "the slice of the field recording you hear"},
    "accents": {"level": "how loud the foreground notes are", "timbre": "what the foreground notes sound like",
                "per_min": "how many foreground notes a minute", "decay_s": "how long each note rings",
                "octave": "how high the notes sit", "delay_send": "how much of them goes to the echo",
                "reverb_send": "how much of them goes to the room"},
    "space": {"reverb_s": "how long the room rings", "delay_l_ms": "the left echo's time",
              "delay_r_ms": "the right echo's time", "feedback": "how many times the echo repeats",
              "delay_to_reverb": "how much of the echo feeds the room", "reverb_hpf_hz": "how much bass is kept out of the room",
              "wet": "how much room against dry sound"},
    "weather": {"swell_s": "the two slow swells' periods", "depth": "how deep the slow swells are",
                "chord_s": "how long each chord holds (shortest, longest)"},
}
QUORUM_LABELS = {"quorum": "how crowded the room may get before this part backs off",   # every part has these
                 "quorum_hyst": "the gap between backing off and coming back (no flicker)"}  # (evo/genome.py QUORUM)
for _part in ("drone", "pad", "texture", "accents"):
    LABELS[_part].update(QUORUM_LABELS)
UNITS = {"root_hz": "Hz", "drift_cents": "cents", "detune_cents": "cents", "grain_ms": "ms", "density_hz": "/s",
         "per_min": "/min", "delay_l_ms": "ms", "delay_r_ms": "ms", "reverb_hpf_hz": "Hz", "field_band": "Hz",
         **{g: "s" for g in ("drift_s", "attack_s", "release_s", "lfo_s", "cloud_s", "decay_s", "reverb_s", "swell_s",
                             "chord_s")}}


# --- the population, read ----------------------------------------------------------------
def _view(root=None):
    from ..evo.view import PopulationView, home
    return PopulationView(Path(root) if root is not None else home())


def organisms(root=None) -> list[dict]:
    """The current population: the living, healthy organisms, in the breeder's order."""
    from ..evo.genome import describe
    v = _view(root)
    out = []
    for gid in v.living():
        g = v.genome(gid)
        if g is None:
            continue
        try:
            fit = round(float(v.fitness(gid)), 3)
        except Exception:                       # a fitness is a nicety here, never a reason to fail
            fit = None
        out.append({"id": gid, "about": g.get("about") or describe(g), "family": g.get("family", ""),
                    "generation": g.get("generation", 0), "fitness": fit})
    return out


def _fields() -> list[str]:
    """The field recordings there are (the "" choice is none)."""
    try:
        from ..dsp.field import available
        return [""] + [f for f in available() if f]
    except Exception:
        return [""]


def _slider(sec: str, name: str, spec, value, fields) -> list[dict]:
    """One gene as one or more sliders (a pair, a band or a list of ratios is one slider per number)."""
    from ..evo.genome import RATIO_SETS
    base = {"section": sec, "gene": name, "label": LABELS.get(sec, {}).get(name, name), "unit": UNITS.get(name, "")}
    k = spec[0]
    if k in ("f", "i"):
        step = 1 if k == "i" else _step(spec[1], spec[2])
        return [{**base, "kind": "num", "min": spec[1], "max": spec[2], "step": step, "value": value}]
    if k == "b":
        return [{**base, "kind": "choice", "choices": [False, True], "names": ["off", "on"], "value": bool(value)}]
    if k in ("c", "name"):
        choices = list(spec[1]) if k == "c" else sorted(set(fields) | {value})
        names = [c if c != "" else "none" for c in choices]
        return [{**base, "kind": "choice", "choices": choices, "names": names, "value": value}]
    if k in ("pair", "band"):
        lo, hi = spec[1], spec[2]
        parts = ("shortest", "longest") if k == "pair" else ("low edge", "high edge")
        return [{**base, "kind": "num", "index": i, "part": parts[i], "min": lo, "max": hi,
                 "step": _step(lo, hi), "log": k == "band", "value": value[i]} for i in range(2)]
    if k == "ratios":
        return [{**base, "kind": "num", "index": i, "part": f"grain pitch {i + 1}", "min": 0.25, "max": 4.0,
                 "step": 0.01, "log": True, "value": v, "presets": [list(s) for s in RATIO_SETS]}
                for i, v in enumerate(value)]
    return []


def _step(lo: float, hi: float) -> float:
    span = hi - lo
    return 0.001 if span <= 1.5 else 0.01 if span <= 30 else 0.1 if span <= 500 else 1.0


def genes(gid: str, root=None) -> dict:
    """One organism's genes, each as a labelled slider with its permanent range."""
    from ..evo.genome import SCHEMA
    v = _view(root)
    g = v.genome(gid)
    if g is None:
        raise KeyError(gid)
    fields = _fields()
    sliders = [s for sec, specs in SCHEMA.items() for name, spec in specs.items()
               for s in _slider(sec, name, spec, g[sec][name], fields)]
    return {"id": gid, "about": g.get("about", ""), "family": g.get("family", ""), "generation": g.get("generation", 0),
            "sections": list(SCHEMA), "genes": sliders}


def edited(gid: str, edits: dict, root=None) -> tuple[dict, list[str]]:
    """The organism's genome with edits laid over it ({"pad": {"bright": 0.8}, "weather": {"swell_s": [90, 300]}}),
    validated: every number is clamped into the permanent limits. A copy, renamed <gid>_wb; never saved."""
    from ..evo.genome import SCHEMA, validate
    g = _view(root).genome(gid)
    if g is None:
        raise KeyError(gid)
    g = copy.deepcopy(g)
    for sec, vals in (edits or {}).items():
        if sec not in SCHEMA or not isinstance(vals, dict):
            continue
        for name, v in vals.items():
            if name in SCHEMA[sec]:
                g[sec][name] = v
    g["id"] = f"{gid}_wb"
    return validate(g)


# --- hearing the copy ----------------------------------------------------------------------
def render_audio(genome: dict, seconds: float = RENDER_S, world: str = "ambient", warm: float = WARM_S):
    """The copy through the normal chain and mastering: (audio (n, 2) float32, sr, report). warm: seconds
    played first and left out (the fade-in); 0 hears it from the first bar."""
    import numpy as np
    from ..evo.audition import hear, loudness
    from .safe_render import check, finish
    h = hear(genome, warm + seconds, world=world)
    if not h.healthy:
        raise RuntimeError("the safety muted this copy (a runaway level): try gentler settings")
    lufs = loudness(world)
    x = np.asarray(h.audio[int(warm * h.sr):], np.float64)
    y, lim = finish(x, h.sr, lufs, report=True)
    c = check(y, h.sr, lufs)
    c["limiter"] = lim
    return y.astype(np.float32), h.sr, c


def wav_bytes(y, sr: int) -> bytes:
    from scipy.io import wavfile
    buf = io.BytesIO()
    wavfile.write(buf, sr, y)
    return buf.getvalue()


def render_wav(genome: dict, seconds: float = RENDER_S, world: str = "ambient", warm: float = WARM_S) -> tuple[bytes, dict]:
    """WAV bytes of the copy, made in a separate low-priority process (the live sound never waits on it),
    one render at a time. Returns (wav, report)."""
    seconds = max(1.0, min(MAX_RENDER_S, float(seconds)))
    warm = max(0.0, min(WARM_S, float(warm)))
    if world not in WORLDS:
        raise ValueError(f"no world {world!r}")
    with _ONE_AT_A_TIME:
        args = [sys.executable, "-m", "sonic_bin.tools.workbench", "render", "--seconds", str(seconds), "--world", world,
                "--warm", str(warm)]
        pre = (lambda: os.nice(10)) if hasattr(os, "nice") else None
        r = subprocess.run(args, input=json.dumps(genome).encode(), capture_output=True, cwd=str(ROOT),
                           timeout=TIMEOUT_S, preexec_fn=pre)
    if r.returncode != 0:
        msg = r.stderr.decode(errors="replace").strip().splitlines()
        raise RuntimeError(msg[-1] if msg else "the render failed")
    head = r.stdout.index(b"\n")
    return r.stdout[head + 1:], json.loads(r.stdout[:head])


def _render_main(seconds: float, world: str, warm: float) -> int:
    genome = json.loads(sys.stdin.buffer.read())
    y, sr, rep = render_audio(genome, seconds, world, warm)
    out = sys.stdout.buffer
    out.write(json.dumps({"lufs": rep["lufs"], "true_peak_db": rep["true_peak_db"], "pass": rep["pass"],
                          "limiter_max_db": rep["limiter"]["gr_max_db"]}, default=float).encode() + b"\n")
    out.write(wav_bytes(y, sr))
    out.flush()
    return 0


# --- which genes matter (Ears) --------------------------------------------------------------
def _variants(sl: list[dict]) -> list:
    """The settings to try for one gene: its ends (and the middle) for a number, every choice for a choice."""
    s = sl[0]
    if s["kind"] == "choice":
        return list(s["choices"])
    if len(sl) > 1:                                 # a pair or a band: both ends together; ratios: the presets
        if "presets" in s:
            return [p for p in s["presets"]]
        return [[s["min"], s["min"] * 1.5 if s.get("log") else s["min"]], [s["max"] / 1.5 if s.get("log") else s["max"], s["max"]]]
    return [s["min"], (s["min"] + s["max"]) / 2, s["max"]]


def _ears(y, sr) -> dict:
    from ..ears.features import analyse
    return analyse(y, sr)["summary"]


def _difference(sa: dict, sb: dict) -> tuple[float, list[str]]:
    """How audibly two renders differ, by Ears: the sum of each meaningful change's size (in multiples of
    what Ears calls meaningful, each capped at 4 so one number can't take over), and the biggest changes in words."""
    from ..ears.compare import diff
    rows = [r for r in diff(sa, sb) if r["meaningful"]]
    return sum(min(4.0, r["score"]) for r in rows), [f"{r['words']} ({r['metric']})" for r in rows[:3]]


def _sweep_one(args) -> dict:
    gid, root, seconds, world, sec, name = args
    from ..evo.genome import SCHEMA
    fields = _fields()
    base = _view(root).genome(gid)
    sl = _slider(sec, name, SCHEMA[sec][name], base[sec][name], fields)
    heard = {}
    for v in _variants(sl):
        g, _ = edited(gid, {sec: {name: v}}, root)
        try:
            y, sr, _ = render_audio(g, seconds, world)
        except RuntimeError:
            continue
        heard[json.dumps(v)] = _ears(y, sr)
    best, words, pair = 0.0, [], None
    keys = list(heard)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            d, w = _difference(heard[a], heard[b])
            if d > best:
                best, words, pair = d, w, (a, b)
    return {"organism": gid, "gene": f"{sec}.{name}", "score": round(best, 2), "words": words, "between": pair}


def sweep(ids=None, seconds: float = RENDER_S, world: str = "ambient", workers: int = 4, root=None,
          out: Path | None = None) -> list[dict]:
    """For each organism (default: the whole current population) and each gene: render the copy at the
    gene's settings (both ends and the middle, or every choice), everything else as it is, and ask Ears
    how different the most different two sound. Read-only, like the page."""
    from concurrent.futures import ProcessPoolExecutor
    from ..evo.genome import SCHEMA
    ids = list(ids or [o["id"] for o in organisms(root)])
    jobs = [(gid, root, seconds, world, sec, name) for gid in ids for sec in SCHEMA for name in SCHEMA[sec]]
    rows = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for i, r in enumerate(ex.map(_sweep_one, jobs), 1):
            rows.append(r)
            print(f"[{i}/{len(jobs)}] {r['organism']} {r['gene']}: {r['score']} {'; '.join(r['words'])}", flush=True)
            if out is not None:
                Path(out).write_text(json.dumps(rows, indent=1))
    return rows


# --- on its own ----------------------------------------------------------------------------------
def serve(port: int = 8770) -> None:
    """The habitat page's server with only the workbench in use (no live set): Ctrl-C to stop."""
    import time
    import webbrowser
    from ..web.bridge import WebBridge
    b = WebBridge({"port": port, "quit_when_closed": False})
    b.start()
    url = f"http://127.0.0.1:{b.port}/workbench"
    print(f"workbench: {url} (read-only; Ctrl-C to stop)")
    webbrowser.open(url)
    try:
        while True:
            time.sleep(1)
            list(b.commands())              # the page's other buttons do nothing here
    except KeyboardInterrupt:
        b.stop()


def main(argv=None) -> int:
    import argparse
    sys.path.insert(0, str(ROOT))
    ap = argparse.ArgumentParser(prog="python -m sonic_bin.tools.workbench")
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("render")
    r.add_argument("--seconds", type=float, default=RENDER_S)
    r.add_argument("--world", default="ambient", choices=WORLDS)
    r.add_argument("--warm", type=float, default=WARM_S)
    s = sub.add_parser("sweep")
    s.add_argument("ids", nargs="*")
    s.add_argument("--seconds", type=float, default=RENDER_S)
    s.add_argument("--world", default="ambient", choices=WORLDS)
    s.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    s.add_argument("--out", default=str(ROOT / "renders" / "workbench" / "sweep.json"))
    p = sub.add_parser("serve")
    p.add_argument("--port", type=int, default=8770)
    a = ap.parse_args(argv)
    if a.cmd == "render":
        return _render_main(a.seconds, a.world, a.warm)
    if a.cmd == "sweep":
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        sweep(a.ids, a.seconds, a.world, a.workers, out=Path(a.out))
        return 0
    serve(getattr(a, "port", 8770))
    return 0


if __name__ == "__main__":
    sys.exit(main())
