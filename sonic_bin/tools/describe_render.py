"""From words to sound: render a description's variations, let Ears hear them, and log Ben's votes
(the /sound command, .claude/commands/sound.md; 6 Dec 2026).

    python -m sonic_bin.tools.describe_render render spec.json     -> renders/describe/<date>-<slug>/
    python -m sonic_bin.tools.describe_render log <folder> --votes "+ - +" [--note "..."]   -> docs/describe-log.md

spec.json (Claude writes it from Ben's words):

    {"description": "cold glassy rain at night",
     "slug": "cold-glassy-rain",                  # optional: made from the description
     "seconds": 10,                               # optional, default 10
     "variations": [
       {"label": "glass in the rain",             # a few words: what this reading of the words is
        "world": "organic_rain",                  # ambient, deep_space, organic_rain, dark_void
        "donors": {"drone": "abyss", "pad": "frost", "texture": "prism", "accents": "frost"},
        "gains_db": {"accents": 2.0},             # each component's level on top of the world's, dB
        "settings": {"bright": 0.2, "swell_s": [60, 120], "space": {"reverb_seconds": 14.0}},
        "seed": 3},
       ...]}

donors: which organism plays each component (any id find_genome knows: the founders in evo/founders,
or a living one), missing ones from config.toml's [nodes] donors. settings: anything a world's
[nodes.styles.<world>] table in config.toml may hold (sonic_bin/styles/base.py: mode, bright, weather,
space (the room), bell, ceiling, throb, stretch, bed, enter, fade_bars), laid over the world after
config.toml's own table. A short clip hears everything: unless settings say otherwise, all four
components come in on the first bar, fading in over one bar (4 s), not over the 24 s a world opens with.

Nothing is bred, saved to the population, or sent to the Pi: the organisms are only read, as
render_styles does. Each clip goes through safe_render (loudness target the world's, true peak
-1 dBTP); then Ears listens (ears/sessions/<time>_describe-<slug>-v<n>/: images and summary.md).
settings.json in the folder keeps the spec with each render's numbers and Ears session.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "renders" / "describe"
LOG = ROOT / "docs" / "describe-log.md"
ROLES = ("drone", "pad", "texture", "accents")
SHORT = {"enter": {"drone": 0, "pad": 0, "texture": 0, "accents": 0}, "fade_bars": 1}


def slugify(text: str, words: int = 6) -> str:
    w = re.findall(r"[a-z0-9]+", text.lower())[:words]
    return "-".join(w) or "sound"


def folder_for(spec: dict) -> Path:
    base = OUT / f"{date.today().isoformat()}-{spec.get('slug') or slugify(spec['description'])}"
    out, k = base, 1
    while out.exists():
        k += 1
        out = base.with_name(f"{base.name}-{k}")
    return out


def plan(v: dict, cfg: dict) -> dict:
    """A variation as build_group takes it: world, the four donors, gains, the world's table."""
    from sonic_bin.styles import playable
    c = cfg.get("nodes", {})
    world = v.get("world", "ambient")
    if world not in playable():
        raise ValueError(f"no world {world!r} (worlds: {', '.join(playable())})")
    unknown = set(v.get("donors") or {}) - set(ROLES)
    if unknown:
        raise ValueError(f"donors for unknown components: {', '.join(sorted(unknown))}")
    donors = {**dict(c.get("donors", {})), **(v.get("donors") or {})}
    gains = {**dict(c.get("gains_db") or {}), **(v.get("gains_db") or {})}
    styles = {k: dict(b) for k, b in (c.get("styles") or {}).items()}
    styles[world] = {**SHORT, **styles.get(world, {}), **(v.get("settings") or {})}
    return {"world": world, "donors": donors, "gains_db": gains, "styles": styles, "seed": int(v.get("seed", 1))}


def render_one(p: dict, seconds: float, cfg: dict):
    from sonic_bin.engine.piece import PieceInstance
    from sonic_bin.nodes.group import ROLES as R, build_group
    from sonic_bin.tools.offline import render as offline
    sr = cfg["audio"]["samplerate"]
    m = build_group(p["donors"], style=p["world"], seed=p["seed"], gains_db=p["gains_db"], styles=p["styles"],
                    candidates={r: [] for r in R}, rate=0.0)
    inst = PieceInstance(m, p["seed"], sr, cfg["safety"])
    r = offline(inst, seconds, seed=p["seed"], sr=sr, capture_pre=False, cfg=cfg, depth=True)
    return np.asarray(r.audio, np.float64), sr


def ears_numbers(F: dict, A: dict | None) -> dict:
    s = F["summary"]
    n = {"lufs": s["loudness"]["lufs_integrated"], "brightness_hz": s["spectrum"]["centroid_median_hz"],
         "noisiness": s["spectrum"]["flatness_median"], "onsets_per_s": s["rhythm"]["per_second"],
         "repetition": s["structure"]["repetition"]}
    if A:
        n["aspects"] = {k: (round(float(v), 2) if isinstance(v, (int, float)) else v) for k, v in A.items()}
    return {k: (round(v, 3) if isinstance(v, float) else v) for k, v in n.items()}


def listen(wav: Path, name: str) -> dict:
    """Ears on a clip: its session folder (images, summary.md), the one-breath line and a few numbers."""
    from sonic_bin.ears import capture, describe, session
    out = session.save(capture.from_wav(str(wav)), name)
    F = json.loads((out / "features.json").read_text())
    try:
        raw = json.loads((out / "aspects.json").read_text())
        A = {k: v.get("score") for k, v in raw.items() if isinstance(v, dict) and v.get("score") is not None}
    except (OSError, ValueError, AttributeError):          # aspects are a bonus, never a reason to fail
        A = None
    return {"session": str(out.relative_to(ROOT)), "one_breath": describe.one_breath(F),
            "numbers": ears_numbers(F, A), "images": sorted(p.name for p in out.glob("*.png"))}


def cmd_render(spec_path: str) -> int:
    from sonic_bin.config import load
    from sonic_bin.tools.render_styles import target_lufs
    from sonic_bin.tools.safe_render import write
    spec = json.loads(Path(spec_path).read_text())
    if not spec.get("description") or not spec.get("variations"):
        print("describe_render: the spec needs a description and at least one variation")
        return 1
    cfg = load()
    seconds = float(spec.get("seconds", 10.0))
    plans = [plan(v, cfg) for v in spec["variations"]]          # every variation checked before any render
    for p in plans:
        from sonic_bin.nodes.group import style_objects
        style_objects(p["styles"])                              # a misspelt setting fails here, not mid-render
    out = folder_for(spec)
    out.mkdir(parents=True)
    slug = out.name
    results = []
    for i, (v, p) in enumerate(zip(spec["variations"], plans), 1):
        t = time.perf_counter()
        x, sr = render_one(p, seconds, cfg)
        lufs = target_lufs(p["world"])
        wav = out / f"v{i}.wav"
        c = write(wav, x, sr, **({"lufs": lufs} if lufs is not None else {}))
        heard = listen(wav, f"describe-{slug}-v{i}")
        res = {"n": i, "label": v.get("label", ""), "file": str(wav.relative_to(ROOT)), "donors": p["donors"],
               "render": {"lufs": c["lufs"], "true_peak_db": c["true_peak_db"],
                          "limiter_max_db": c["limiter"]["gr_max_db"], "took_s": round(time.perf_counter() - t, 1)},
               "ears": heard}
        results.append(res)
        who = ", ".join(r + " " + p["donors"][r] for r in ROLES)
        print(f"v{i} {v.get('label', '')}: {wav.relative_to(ROOT)}\n"
              f"   world {p['world']}, donors {who}, seed {p['seed']}\n"
              f"   Ears: {heard['one_breath']}\n   numbers: {json.dumps(heard['numbers'])}\n"
              f"   session: {heard['session']} ({', '.join(heard['images'])})", flush=True)
    (out / "settings.json").write_text(json.dumps({**spec, "folder": str(out.relative_to(ROOT)), "seconds": seconds,
                                                   "results": results}, indent=1))
    print(f"folder: {out.relative_to(ROOT)}")
    return 0


VOTE = {"+": "+", "-": "−", "−": "−", "0": "0", "?": "0"}


def entry(info: dict, votes: list, note: str = "", lines: list | None = None) -> str:
    """The log's markdown for one description: words, each variation's settings, Ears, vote."""
    head = (f"\n## {info['folder'].split('/')[-1]}\n\n"
            f"**Description:** {info['description']}\n\n"
            f"Clips: `{info['folder']}/` ({info.get('seconds', 10):g} s each, not in git)\n\n")
    rows = []
    for i, (v, r) in enumerate(zip(info["variations"], info.get("results", [])), 0):
        vote = votes[i] if i < len(votes) else "0"
        d = dict(r.get("donors") or v.get("donors") or {})
        rows.append(f"### v{i + 1} {VOTE.get(vote, vote)} {v.get('label', '')}\n\n"
                    + (f"- Heard as: {lines[i]}\n" if lines and i < len(lines) else "")
                    + f"- World: {v.get('world', 'ambient')}, seed {v.get('seed', 1)}\n"
                    + (("- Donors: " + ", ".join(k + " " + d[k] for k in ROLES if k in d) + "\n") if d else "")
                    + (f"- Levels (dB): {json.dumps(v['gains_db'])}\n" if v.get("gains_db") else "")
                    + (f"- World settings: `{json.dumps(v['settings'])}`\n" if v.get("settings") else "")
                    + f"- Ears: {r['ears']['one_breath']} Numbers: `{json.dumps(r['ears']['numbers'])}`\n")
    tail = f"\n**Ben's note:** {note}\n" if note else ""
    return head + "\n".join(rows) + tail


def cmd_log(folder: str, votes: str, note: str = "", lines: list | None = None) -> int:
    f = Path(folder)
    f = f if f.is_absolute() else ROOT / f
    info = json.loads((f / "settings.json").read_text())
    vs = votes.replace(",", " ").split()
    if len(vs) != len(info["variations"]) or any(x not in VOTE for x in vs):
        print(f"describe_render: give one vote (+ or -) for each of the {len(info['variations'])} variations")
        return 1
    if not LOG.exists():
        LOG.write_text("# Describe log\n\nWords Ben gave /sound, the settings Claude turned them into, what Ears "
                       "heard, and Ben's vote on each clip (+ liked, − not). The clips are in renders/describe/, "
                       "out of git.\n")
    with LOG.open("a") as h:
        h.write(entry(info, vs, note, lines))
    info["votes"] = [VOTE[x] for x in vs]
    (f / "settings.json").write_text(json.dumps(info, indent=1))
    print(f"logged {f.name} in {LOG}: {' '.join(info['votes'])}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("render", help="render and listen to a spec's variations")
    r.add_argument("spec")
    lg = sub.add_parser("log", help="append the description, settings and votes to docs/describe-log.md")
    lg.add_argument("folder")
    lg.add_argument("--votes", required=True, help='one per variation, in order: "+ - +"')
    lg.add_argument("--note", default="")
    lg.add_argument("--line", action="append", default=[], help="the plain line for each variation, in order")
    a = ap.parse_args(argv)
    if a.cmd == "render":
        return cmd_render(a.spec)
    return cmd_log(a.folder, a.votes, a.note, a.line or None)


if __name__ == "__main__":
    sys.exit(main())
