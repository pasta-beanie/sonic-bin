"""Dreaming Ears: mishear a real Ears session on purpose, render the mishearings, and listen to them.

Ears is the honest listener; this is its sibling that invents. It reads an Ears session (never writes
to it), writes five descriptions at rising temperatures (bank.TEMPERATURES), renders each through
Describe-to-Sound's parts (the same spec /sound uses, the same safe chain), then lets the real,
unchanged Ears listen to each render. Everything goes under ears/dreams/, never ears/sessions/:

  ears/dreams/<time>_from-<source>/
    DREAMS.md                     the five dreams side by side, with what Ears heard (and votes, later)
    run.json                      the source, the date, every dream's spec and Ears numbers
    t0.1-true-ish/
      dream.md                    the dream's words, temperature, source, date, and dreamed-vs-heard
      dream.json                  the same as data, with the render spec
      dream.wav                   the render of the dream
      ears-heard-the-dream/       real Ears on dream.wav: summary.md, features.json, images
    t0.3-nudged/ ...

    python -m sonic_bin.dreaming dream <ears session folder> [--seconds 20] [--seed 7]   step 1: from the fixed bank
    python -m sonic_bin.dreaming render <dreams.json>                                     step 2: Claude's own dreams (/dream)
    python -m sonic_bin.dreaming vote <ears/dreams/run folder> --votes "+ - + - +" [--note "..."]

Nothing is bred, saved to the population or sent to the Pi: organisms are only read.
"""
from __future__ import annotations

import json
import random
import time
from datetime import datetime
from pathlib import Path

from . import bank

ROOT = Path(__file__).resolve().parents[2]
DREAMS = ROOT / "ears" / "dreams"
SESSIONS = ROOT / "ears" / "sessions"
LOG = ROOT / "docs" / "dream-log.md"
LABEL = "DREAM (invented by Dreaming Ears, not a measurement)"

# The settings that made a source, when it isn't the plain ambient world. The 6 Dec merge renders:
# the ambient world, hearth's texture (it brings no recording, so the bed plays), seed 3.
KNOWN_SOURCES = {
    "merge2_mix_alien": {"seed": 3, "truth": {"high": "alien_transmission_from_space", "grains": "hearth"}},
}
DEFAULT_TRUTH = {"floor": "breathing_floor", "tones": "stacked_beating", "high": "alien_transmission_from_space",
                 "events": "far_thumps", "room": "smeared_hall", "grains": "hearth", "light": "dark"}
# how much a measure must move to count as higher or lower than the source: (share, at least)
MARGIN = {"brightness_hz": (0.12, 25.0), "onsets_per_s": (0.3, 0.05), "width": (0.15, 0.04),
          "bass_share": (0.12, 0.04), "noisiness": (0.5, 0.003)}
WORDS = {"brightness_hz": "brightness", "onsets_per_s": "note starts a second", "width": "stereo width",
         "bass_share": "share of energy below 250 Hz", "noisiness": "noisiness"}


def rel(p: Path) -> str:
    p = Path(p).resolve()
    return str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)


class DreamLeak(RuntimeError):
    """A dream tried to write where Ears keeps its honest sessions."""


def guard(path: Path) -> Path:
    """Every write goes through here: a path inside ears/sessions is refused."""
    p = Path(path).resolve()
    if p == SESSIONS.resolve() or SESSIONS.resolve() in p.parents:
        raise DreamLeak(f"Dreaming Ears never writes into ears/sessions ({p})")
    return p


# ---------- reading the source (read only) ----------

def measures(summary: dict) -> dict:
    s = summary
    b = s["spectrum"]["bands_share"]
    return {"brightness_hz": round(float(s["spectrum"]["centroid_median_hz"]), 1),
            "onsets_per_s": round(float(s["rhythm"]["per_second"]), 3),
            "width": round(float(s["stereo"]["width"]), 3),
            "bass_share": round(float(b.get("sub", 0) + b.get("low", 0)), 3),
            "noisiness": round(float(s["spectrum"]["flatness_median"]), 4)}


def read_source(session: Path) -> dict:
    F = json.loads((Path(session) / "features.json").read_text())
    s = F["summary"]
    m = measures(s)
    loud = sorted(s.get("pitch", {}).get("partials", []), key=lambda p: -p["total_s"])[:4]     # the longest-held
    parts = sorted(loud, key=lambda p: p["hz"])
    fill = {"bass_pct": round(100 * m["bass_share"]), "tones": ", ".join(f"{p['hz']:.0f}" for p in parts) + " Hz",
            "onsets": s["rhythm"]["count"], "seconds": s["duration_s"], "width": m["width"],
            "brightness": m["brightness_hz"]}
    known = next((v for k, v in KNOWN_SOURCES.items() if k in Path(session).name), {})
    return {"name": Path(session).name, "path": str(session), "measures": m, "fill": fill,
            "seed": known.get("seed", 1), "truth": {**DEFAULT_TRUTH, **known.get("truth", {})}}


# ---------- dreaming ----------

def dream_one(src: dict, temp: float, rng: random.Random, used: set | None = None) -> dict:
    """One dream: which facts it mishears, what it says about each, the spec that renders it."""
    how = bank.TEMPERATURES[temp]
    facts = list(bank.FACTS)
    pool = [f for f in facts if f in how.get("only", facts) and f not in how.get("keep", ())]
    swapped = [f for f in how.get("must", ()) if f in pool]
    rest = [f for f in pool if f not in swapped]
    rng.shuffle(rest)
    swapped += rest[:max(0, how["swap"] - len(swapped))]
    readings = {}
    for f in facts:
        true = bank.atom(f, src["truth"][f])
        if f not in swapped:
            readings[f] = true
            continue
        alts = [a for a in bank.BANK[f] if a["id"] != true["id"]]
        weights = [max(a["away"], 0.5) ** (4 * temp)             # hotter: further from the liked tracks
                   * (0.1 if used is not None and a["id"] in used else 1.0) for a in alts]   # and new each time
        readings[f] = rng.choices(alts, weights)[0]
        if used is not None:
            used.add(readings[f]["id"])
    text = " ".join(readings[f]["text"].format(**src["fill"]) for f in facts)
    spec = {"label": f"t{temp} {how['name']}", "world": "ambient", "donors": {}, "gains_db": {},
            "settings": {"ceiling": dict(bank.CEILING)},
            "seed": rng.randint(4, 99) if how.get("new_seed") else src["seed"]}
    for f in facts:                                 # the truth first, then the dreamed readings on top
        for a in (bank.atom(f, src["truth"][f]), readings[f]):
            spec["donors"].update(a.get("donors", {}))
            spec["gains_db"].update(a.get("gains_db", {}))
            for k, v in a.get("settings", {}).items():
                if isinstance(v, dict) and isinstance(spec["settings"].get(k), dict) and k in ("space", "gains_db", "ceiling"):
                    spec["settings"][k] = {**spec["settings"][k], **v}
                else:
                    spec["settings"][k] = v
    expect, seen = [], set()
    for f in facts:                                 # one check per claim, even if two sentences make it
        for m, d in readings[f].get("expect", []):
            if (m, d) not in seen:
                seen.add((m, d))
                expect.append((f, m, d))
    return {"temperature": temp, "name": how["name"], "text": text, "misheard": swapped,
            "readings": {f: readings[f]["id"] for f in facts}, "spec": spec, "expect": expect}


def dream_all(src: dict, seed: int) -> list[dict]:
    rng, used = random.Random(seed), set()
    return [dream_one(src, t, rng, used) for t in sorted(bank.TEMPERATURES)]


# ---------- rendering and listening ----------

def render(spec: dict, seconds: float, wav: Path, cfg: dict) -> dict:
    """Describe-to-Sound's render (its plan, the four nodes auditioned, the safe chain), without its listen.
    A synth spec (a temporary instrument, synth.py) renders on its own, with no organisms."""
    if spec.get("kind") == "synth":
        from .sketch import render_wav
        spec = {**spec, "seconds": float(seconds)}
        return {**render_wav(spec, wav), "donors": {}}
    from ..evo.audition import hear_four, loudness
    from ..nodes.group import style_objects
    from ..tools.describe_render import plan
    from ..tools.safe_render import write
    p = plan(spec, cfg)
    style_objects(p["styles"])                      # a bad setting fails before any render
    h = hear_four(p["donors"], seconds, p["world"], p["seed"], cfg, p["gains_db"], p["styles"])
    c = write(guard(wav), h.audio, h.sr, lufs=loudness(p["world"], p["styles"]))
    return {"lufs": c["lufs"], "true_peak_db": c["true_peak_db"], "donors": p["donors"]}


def listen(wav: Path, into: Path) -> dict:
    """The real Ears, unchanged, on a dream's render: its session is written into the dream's folder."""
    from ..ears import capture, describe, session
    into = guard(into)
    keep = session.SESSIONS
    session.SESSIONS = into.parent                  # Ears' own save(), pointed at the dream instead
    try:
        out = session.save(capture.from_wav(str(wav)), "ears-heard-the-dream")
    finally:
        session.SESSIONS = keep
    out.rename(into)
    F = json.loads((into / "features.json").read_text())
    try:
        A = {k: v.get("score") for k, v in json.loads((into / "aspects.json").read_text()).items()
             if isinstance(v, dict) and v.get("score") is not None}
    except (OSError, ValueError):
        A = {}
    return {"one_breath": describe.one_breath(F), "measures": measures(F["summary"]),
            "aspects": {k: round(float(v), 2) for k, v in A.items()}}


def from_liked(wav: Path) -> float | None:
    """Sum of the gaps to Ben's liked ambient tracks (style_profile; 0 = inside their range on everything)."""
    try:
        from ..tools.style_profile import PROFILES, SWELL, gaps, measure_file
        prof = json.loads((PROFILES / "ambient.json").read_text())
        rows, sw = measure_file(wav, most=1)
        got = {**rows[0], SWELL[0]: sw}
        return round(sum(abs(g[3]) for g in gaps(prof, got)), 1)
    except Exception:                               # a bonus number, never a reason to fail
        return None


def check(expect: list, src: dict, heard: dict) -> list[dict]:
    """Each claim the dream makes that Ears can test: did the render do it, compared with the source?"""
    out = []
    for fact, m, d in expect:
        a, b = src[m], heard[m]
        share, least = MARGIN[m]
        step = max(abs(a) * share, least)
        ok = (b > a + step) if d == "higher" else (b < a - step) if d == "lower" else abs(b - a) <= step
        out.append({"fact": fact, "measure": m, "dreamed": d, "source": a, "render": b, "heard": bool(ok)})
    return out


def heard_line(c: dict) -> str:
    want = {"higher": "more", "lower": "less", "about": "about the same"}[c["dreamed"]]
    return (f"{'yes' if c['heard'] else 'no'}: dreamed {want} {WORDS[c['measure']]} than the source "
            f"({c['source']:g}); Ears measured {c['render']:g}")


# ---------- writing ----------

def dream_md(d: dict, src: dict, made: str) -> str:
    lines = [f"# {LABEL}", "",
             f"**Temperature {d['temperature']} ({d['name']})**, dreamed {made} from the Ears session "
             f"`{src['name']}`.", "",
             "> " + d["text"], "",
             (f"Dreamed by Claude. Misheard on purpose: {', '.join(d['misheard']) or 'not said'}." if d.get("dreamer") == "claude"
              else f"Misheard: {', '.join(d['misheard'])}. Everything else is what the source really had."), "",
             "## What the real Ears heard in the render", "",
             f"{d['ears']['one_breath']}", "",
             "| measure | source session | this render |", "|---|---|---|"]
    lines += [f"| {WORDS[k]} | {src['measures'][k]:g} | {d['ears']['measures'][k]:g} |" for k in WORDS]
    lines += ["", "## Dreamed vs heard", ""]
    lines += ([f"- {heard_line(c)}" for c in d["checks"]] or ["- this dream makes no claim Ears can measure"])
    lines += ["", f"Distance from Ben's liked tracks (sum of gaps, 0 = inside their range): "
                  f"{d['from_liked'] if d['from_liked'] is not None else 'n/a'}", "",
              "Audio: `dream.wav`. Ears' own notes: `ears-heard-the-dream/summary.md` (a real measurement of an "
              "invented sound)."]
    return "\n".join(lines) + "\n"


def run_md(run: dict) -> str:
    src = run["source"]
    who = "Claude, in its own words" if run.get("dreamer") == "claude" else "the fixed bank of readings"
    out = [f"# DREAMS: Dreaming Ears run, {run['made']} (dreamed by {who})", "",
           f"Invented descriptions of the Ears session `{src['name']}`, rendered and then heard by the real Ears. "
           "The words are dreams, not measurements; the numbers under each are real Ears measurements of the render.",
           "", f"Source, as Ears measured it: " + ", ".join(f"{WORDS[k]} {v:g}" for k, v in src["measures"].items()),
           f"; distance from Ben's liked tracks {run.get('source_from_liked', 'n/a')}.", ""]
    for i, d in enumerate(run["dreams"]):
        vote = run.get("votes", [None] * 5)[i]
        hit = sum(c["heard"] for c in d["checks"])
        out += [f"## {d['temperature']} {d['name']}" + (f"  (vote {vote})" if vote else ""), "",
                "> " + d["text"], "",
                f"- Ears: {d['ears']['one_breath']}",
                f"- Claims Ears could test: {hit} of {len(d['checks'])} heard"
                + "".join(f"; {heard_line(c)}" for c in d["checks"]),
                f"- Distance from the liked tracks: {d['from_liked']}",
                f"- Audio: `{d['folder']}/dream.wav`", ""]
    if run.get("note"):
        out += [f"**Ben's note:** {run['note']}", ""]
    return "\n".join(out)


def realise(session: str, dreams: list[dict], seconds: float, dreamer: str, extra: dict | None = None) -> Path:
    """Render five dreams, let the real Ears hear each, write it all under ears/dreams/."""
    from ..config import load
    from ..nodes.group import style_objects
    from ..tools.describe_render import plan
    session_dir = Path(session).resolve()
    src = read_source(session_dir)
    cfg = load()
    for d in dreams:                                # check every spec before the first render
        if d["spec"].get("kind") == "synth":
            from .synth import validate
            validate({**d["spec"], "seconds": float(seconds)})
        else:
            style_objects(plan(d["spec"], cfg)["styles"])
    made = datetime.now().strftime("%Y-%m-%d %H:%M")
    run_dir = guard(DREAMS / f"{time.strftime('%Y%m%d-%H%M%S')}_from-{src['name']}")
    run_dir.mkdir(parents=True)
    src["from_liked"] = from_liked(session_dir / "audio.wav") if (session_dir / "audio.wav").exists() else None
    for d in dreams:
        folder = guard(run_dir / f"t{d['temperature']}-{d['name']}")
        folder.mkdir()
        t = time.perf_counter()
        d["render"] = render(d["spec"], seconds, folder / "dream.wav", cfg)
        d["ears"] = listen(folder / "dream.wav", folder / "ears-heard-the-dream")
        d["checks"] = check(d["expect"], src["measures"], d["ears"]["measures"])
        d["from_liked"] = from_liked(folder / "dream.wav")
        d["folder"] = rel(folder)
        d["made"], d["source"], d["kind"], d["dreamer"] = made, src["name"], LABEL, dreamer
        (folder / "dream.json").write_text(json.dumps(d, indent=1))
        (folder / "dream.md").write_text(dream_md(d, src, made))
        print(f"{d['temperature']} {d['name']} ({time.perf_counter() - t:.0f} s): {d['text']}\n"
              f"   Ears: {d['ears']['one_breath']}\n   {json.dumps(d['ears']['measures'])}  "
              f"from liked {d['from_liked']}\n   " + "\n   ".join(heard_line(c) for c in d["checks"]), flush=True)
    run = {"kind": LABEL, "made": made, "seconds": seconds, "dreamer": dreamer, **(extra or {}),
           "source": {k: src[k] for k in ("name", "path", "measures", "truth", "seed")},
           "source_from_liked": src["from_liked"], "dreams": dreams}
    (run_dir / "run.json").write_text(json.dumps(run, indent=1))
    (run_dir / "DREAMS.md").write_text(run_md(run))
    print(f"run: {rel(run_dir)}")
    return run_dir


def cmd_dream(session: str, seconds: float = 20.0, seed: int = 7) -> Path:
    """Five dreams picked from the fixed bank (step 1)."""
    src = read_source(Path(session).resolve())
    return realise(session, dream_all(src, seed), seconds, "bank", {"seed": seed})


ROLES = ("drone", "pad", "texture", "accents")


def load_dreams(path) -> dict:
    """A dreams file Claude wrote (the /dream command, step 2), checked before anything renders.

    {"source": "<Ears session folder>", "seconds": 20,
     "dreams": [{"temperature": 0.1, "name": "true-ish", "text": "...", "misheard": ["the room", ...],
                 "spec": {"world": "ambient", "donors": {...}, "gains_db": {...}, "settings": {...}, "seed": 3},
                 "expect": [["brightness_hz", "lower"], ...]}, ... five, one per temperature]}
    """
    f = json.loads(Path(path).read_text())
    ds = f.get("dreams") or []
    temps = sorted(d.get("temperature") for d in ds)
    if temps != sorted(bank.TEMPERATURES):
        raise ValueError(f"dreams: one dream per temperature {sorted(bank.TEMPERATURES)}, got {temps}")
    for d in ds:
        t = d["temperature"]
        if len((d.get("text") or "").split()) < 12:
            raise ValueError(f"dream {t}: the text is missing or too short to be a dream")
        d.setdefault("name", bank.TEMPERATURES[t]["name"])
        d.setdefault("misheard", [])
        spec = d.get("spec") or {}
        if spec.get("kind") == "synth":                 # a temporary instrument: checked whole, no world or donors
            from .synth import SpecError, validate
            try:
                validate({**spec, "seconds": float(f.get("seconds", 20.0))})
            except SpecError as e:
                raise ValueError(f"dream {t}: {e}") from None
        elif spec.get("world", "ambient") != "ambient":
            raise ValueError(f"dream {t}: dreams stay in the ambient world")
        if set(spec.get("donors") or {}) - set(ROLES):
            raise ValueError(f"dream {t}: donors only for {', '.join(ROLES)}")
        spec.setdefault("label", f"t{t} {d['name']}")
        d["spec"] = spec
        exp = []
        for e in d.get("expect") or []:
            m, way = e[0], e[1]
            if m not in MARGIN or way not in ("higher", "lower", "about"):
                raise ValueError(f"dream {t}: can't check {e!r} (measures: {', '.join(MARGIN)}; higher, lower, about)")
            exp.append(("claude", m, way))
        d["expect"] = exp
    if not f.get("source"):
        raise ValueError("dreams: say which Ears session they dream from (source)")
    return {"source": f["source"], "seconds": float(f.get("seconds", 20.0)), "dreams": sorted(ds, key=lambda d: d["temperature"])}


def cmd_render(path: str) -> Path:
    """Five dreams Claude wrote: checked, rendered, heard."""
    f = load_dreams(path)
    return realise(f["source"], f["dreams"], f["seconds"], "claude")


VOTES = {"+": "+", "-": "−", "−": "−", "0": "0"}


def cmd_vote(folder: str, votes: str, note: str = "") -> int:
    f = Path(folder)
    f = guard(f if f.is_absolute() else ROOT / f)
    run = json.loads((f / "run.json").read_text())
    vs = votes.replace(",", " ").split()
    if len(vs) != len(run["dreams"]) or any(v not in VOTES for v in vs):
        print(f"dreaming: give one vote (+ or -) for each of the {len(run['dreams'])} dreams, coolest first")
        return 1
    run["votes"], run["note"] = [VOTES[v] for v in vs], note
    for d, v in zip(run["dreams"], run["votes"]):
        p = ROOT / d["folder"] / "dream.json"
        p.write_text(json.dumps({**json.loads(p.read_text()), "vote": v}, indent=1))
        if v != "+" and d.pop("founder", None):      # liked before, not now: set its founder aside, so it isn't sent
            from . import founder
            old = founder.FOUNDERS / f"{founder.founder_id(f.name, d['temperature'])}.toml"
            if old.exists():
                old.replace(old.with_name(old.name + ".off"))
                print(f"set aside {old.name}.off (if it was already sent to the Pi, it is still there)")
    (f / "run.json").write_text(json.dumps(run, indent=1))
    (f / "DREAMS.md").write_text(run_md(run))
    if not LOG.exists():
        LOG.write_text("# Dream log\n\nDreaming Ears runs: invented descriptions of real Ears sessions, what the "
                       "real Ears heard in their renders, and Ben's vote (+ liked, − not). The words are dreams, "
                       "not measurements. The renders are in ears/dreams/, out of git.\n")
    with LOG.open("a") as h:
        h.write(f"\n## {f.name}\n\n" + "\n".join(
            f"- **{d['temperature']} {d['name']}** {v}: {d['text']} Ears: {d['ears']['one_breath']} "
            f"Claims heard {sum(c['heard'] for c in d['checks'])}/{len(d['checks'])}; from liked {d['from_liked']}."
            for d, v in zip(run["dreams"], run["votes"])) + (f"\n\n**Ben's note:** {note}\n" if note else "\n"))
    print(f"logged {f.name} in {LOG.relative_to(ROOT)}: {' '.join(run['votes'])}")
    cmd_founders(str(f))
    return 0


def cmd_founders(folder: str, out: Path | None = None) -> list:
    """Every + dream of a voted run as a founder genome in evo/founders/ (the Pi isn't touched)."""
    from . import founder
    f = Path(folder)
    f = f if f.is_absolute() else ROOT / f
    run = json.loads((f / "run.json").read_text())
    if not run.get("votes"):
        print("dreaming: this run has no votes yet")
        return []
    paths = founder.make(run, f.name, out or founder.FOUNDERS)
    for d, v in zip(run["dreams"], run["votes"]):
        if v == "+":
            d["founder"] = founder.founder_id(f.name, d["temperature"])
    (f / "run.json").write_text(json.dumps(run, indent=1))
    for p in paths:
        print(f"founder: {rel(p)}")
    if paths:
        print("these stay on the Mac; to breed from them on the Pi: python -m sonic_bin.dreaming send-founders "
              + " ".join(rel(p) for p in paths))
    return paths
