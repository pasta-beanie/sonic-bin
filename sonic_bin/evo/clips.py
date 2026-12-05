"""Training clips: rate organisms away from a live session (the clip page, 2 December).

  python -m sonic_bin.evo.clips make OUT [N]     render the N newest unrated organisms in their room as
                                                 25 s MP3s + OUT/clips.json (needs ffmpeg)
  python -m sonic_bin.evo.clips make OUT [N] --only ID,ID,...   just these organisms
  python -m sonic_bin.evo.clips ingest DIR       ratings saved by the page (one JSON file per organism,
                                                 {"v": 1 | -1 | 0}) -> evo/inbox.jsonl as the user's votes
  python -m sonic_bin.evo.clips refill PAGE DIR  the scheduled cycle: ingest new ratings from DIR, drop rated
                                                 clips from PAGE, breed and clip until PAGE holds TARGET unrated
                                                 ones; prints what changed as JSON (for the republish)
  python -m sonic_bin.evo.clips nursery          the same cycle on the Pi (docs/plan-pi-nursery.md, block 7),
                                                 for the nursery's population and config.toml [clips]: it never
                                                 breeds or writes the population (the nursery's breeder does both).
                                                 The clip page's server passes ratings on in between, every 30 s,
                                                 once each has stood [clips] grace_min (pass_on)

The page leads with the organisms the taste model is least sure about: a rating where it was
50/50 teaches it the most. Each clip (5 Dec, ambient) is the organism in its own room (depth),
CLIP_S long, from its fullest moment: the loudest CLIP_S window after the opening fade-in
(SKIP_S), so the parts are all in. It is finished as every render (sonic_bin/tools/safe_render:
-15 LUFS, a limiter at -1 dBFS), so the clips sit at one level on the phone.

Likes and dislikes count exactly like the + and - keys; skips (0) count for nothing. The breeder
picks the inbox up within a second, or at its next start.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from ..config import ROOT
from .population import Population
from .review import drop_in

EVO = ROOT / "evo" / "styles" / "ambient"     # the population the clips come from (config.toml [nursery] root)
CLIP_S = 25.0          # a clip (20-30 s)
SKIP_S = 10.0          # the opening fade-in: never in a clip
SEARCH_S = 55.0        # how far into a turn to look for its fullest moment


def window(audio, sr: int) -> float:
    """Where the clip starts (s): the loudest CLIP_S window after SKIP_S (1 s steps)."""
    import numpy as np
    x = np.asarray(audio, np.float64)
    e = (x ** 2).mean(axis=1) if x.ndim == 2 else x ** 2
    sec = np.add.reduceat(e, np.arange(0, len(e), sr)) if len(e) else np.zeros(0)
    w = int(CLIP_S)
    first, last = int(SKIP_S), len(sec) - w
    if last <= first:
        return max(0.0, len(e) / sr - CLIP_S)
    sums = [sec[i:i + w].sum() for i in range(first, last + 1)]
    return float(first + int(np.argmax(sums)))


TARGET = 60           # unrated clips the page should hold
POOL = 2              # breed until there are this many candidates per free slot, so there is a choice
LEDGER = "clip_ledger.json"


def candidates(pop: Population, n: int, exclude=()) -> list:
    voted = {g for g, L in pop.lineage.items() if any(f["kind"] == "vote" for f in L["fitness"])} | set(exclude)
    out = []
    for gid, L in pop.lineage.items():
        if L.get("status") == "rejected" or gid in voted or pop.descriptor(gid) is None:
            continue
        try:
            g = pop.genome(gid)
        except KeyError:
            continue
        if g.get("kind") == "ambient":                # the old chip genomes no longer play
            out.append((L.get("born", 0), gid, g))
    out.sort(key=lambda t: t[0], reverse=True)
    return out[:n]


def make(out: Path, n: int = 60, only: list | None = None, exclude=(), write_list: bool = True, root: Path = EVO) -> list:
    from ..config import defaults
    from ..engine.piece import PieceInstance
    from ..tools.offline import render
    from ..tools.safe_render import write as safe_write
    from . import genome as G
    from .organism import build_module
    pop = Population(root)
    (out / "clips").mkdir(parents=True, exist_ok=True)
    items = []
    chosen = [(0, gid, pop.genome(gid)) for gid in only] if only else candidates(pop, n, exclude)
    cfg = defaults()
    for _, gid, g in chosen:
        v = G.validate(g)[0]
        r = render(PieceInstance(build_module(v), None, 48000, cfg["safety"]), SEARCH_S, capture_pre=False,
                   cfg=cfg, depth=True)
        t0 = window(r.audio, r.sr)
        a, b = int(t0 * r.sr), int((t0 + CLIP_S) * r.sr)
        wav = Path(tempfile.gettempdir()) / f"{gid}.wav"
        try:
            safe_write(wav, r.audio[a:b], r.sr)             # -15 LUFS, limiter, checked (raises if it fails)
        except Exception as ex:
            print(f"{gid}: not clipped ({ex})", file=sys.stderr, flush=True)
            continue
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-b:a", "128k",
                        str(out / "clips" / f"{gid}.mp3")], check=True)
        wav.unlink()
        t = v["tuning"]
        items.append({"id": gid, "gen": pop.lineage.get(gid, {}).get("generation", 0),
                      "key": f"{t['mode']} on {t['root_hz']:.0f} Hz", "from_s": round(t0, 1)})
        print(len(items), gid, f"from {t0:.1f} s", file=sys.stderr, flush=True)
    if write_list:
        (out / "clips.json").write_text(json.dumps(items))
    return items


def rating_mid(f: Path, d: dict) -> str:
    """A rating's message id: the organism and when the page saved it. A rating passed on twice (a
    refill stopped before its ledger was written) has the same id, so the breeder counts it once."""
    t = d.get("t") or f.stat().st_mtime_ns // 1_000_000
    return f"{f.stem}-{t}"


def passed(root: Path) -> set:
    """The organisms whose rating has been passed on (the ledger): never passed on twice."""
    try:
        return set(json.loads((Path(root) / LEDGER).read_text()))
    except (OSError, ValueError, TypeError):
        return set()


def pass_on(ratings: Path, root: Path = EVO, grace_s: float = 0.0) -> dict:
    """Ratings not yet passed on become the user's votes (skips teach nothing) and join the ledger.
    grace_s: only those that have stood this long, so a mis-tap can still be changed on the page.
    The clip page's server and the refill both call this; a rating they both pass on has the same
    message id (rating_mid), so the breeder counts it once."""
    done, now, ready = passed(root), time.time(), set()
    for f in Path(ratings).rglob("*.json"):
        try:
            if now - f.stat().st_mtime >= grace_s:
                ready.add(f.stem)
        except OSError:
            continue
    new = ready - done
    if not new:
        return {"new_ratings": 0, "like": 0, "dislike": 0, "skip": 0}
    rated = {f.stem for f in Path(ratings).rglob("*.json")}
    counts = ingest(ratings, root, skip_ids=done | (rated - new))
    tmp = Path(root) / f".{LEDGER}.{os.getpid()}.part"
    tmp.write_text(json.dumps(sorted(passed(root) | new)))
    tmp.replace(Path(root) / LEDGER)                 # whole: the clip page reads it meanwhile
    return {"new_ratings": len(new), **counts}


def ingest(folder: Path, root: Path = EVO, skip_ids=()) -> dict:
    counts = {"like": 0, "dislike": 0, "skip": 0}
    lines = []
    for f in sorted(Path(folder).rglob("*.json")):
        if f.stem in skip_ids:
            continue
        try:
            d = json.loads(f.read_text())
            v = int(d.get("v", 0))
            mid = rating_mid(f, d)
        except (ValueError, OSError, AttributeError, TypeError):
            continue
        if v == 0:
            counts["skip"] += 1
            continue
        counts["like" if v > 0 else "dislike"] += 1
        lines.append(json.dumps({"op": "vote", "id": f.stem, "value": 1 if v > 0 else -1, "by": "user",
                                 "why": "clip page", "t": time.time(), "mid": mid}))
    drop_in(root, lines)                              # whole, so a breeder running meanwhile loses nothing
    return counts



def by_uncertainty(ids: list, predict) -> list:
    """Most informative first: the organisms the taste model is least sure about (P(like) nearest
    0.5) lead, so each rating teaches it the most. Ties keep their order (newest first)."""
    return sorted(ids, key=lambda g: abs(predict(g) - 0.5))


def taste_predictor(pop):
    from . import taste as T
    X, y, sw, _ = T.votes(pop)
    m = T.TasteModel().fit(X, y, sw)
    return lambda gid: m.predict(T.features(pop, gid))


def apply_inbox(root: Path = EVO):
    """With no live session, pass the inbox to the population now (the breeder's own handling), so
    the taste model and the choice of clips already know the new ratings."""
    from .breeder import _handle
    from .review import take_inbox
    pop = Population(root)
    msgs = take_inbox(root, pop.state.setdefault("counted", []))
    for m in msgs:
        _handle(pop, m)
    if msgs:
        pop.save()
    return len(msgs)


def live_session_running() -> bool:
    """A sonic-bin run owns the population (its breeder is the only writer): don't breed beside it."""
    r = subprocess.run(["pgrep", "-f", "run.py"], capture_output=True, text=True)
    return bool(r.stdout.strip())


def breed(n: int, limit_s: float = 600.0) -> int:
    """The breeder alone, no audio, fast mode, until n new organisms were accepted (or limit_s)."""
    import multiprocessing as mp
    import queue
    from ..config import load
    from .breeder import FAST, main
    cfg = dict(load().get("evolution", {}))
    cfg.update(FAST)
    ctx = mp.get_context("spawn")
    inq, outq = ctx.Queue(), ctx.Queue()
    p = ctx.Process(target=main, args=(inq, outq, cfg, str(EVO)), daemon=False)
    p.start()
    got, t0 = 0, time.time()
    while got < n and time.time() - t0 < limit_s:
        try:
            m = outq.get(timeout=1)
        except queue.Empty:
            continue
        if m[0] == "born" and m[5] != "rejected":
            got += 1
    inq.put(("quit",))
    p.join(20)
    return got


def refill(page: Path, ratings: Path, root: Path = EVO, breeds: bool = True, target: int = TARGET,
           grace_s: float = 0.0) -> dict:
    """One scheduled cycle. Ratings already passed on (the ledger) are never passed on twice.
    breeds=False: the population has a breeder of its own (the Pi's nursery), which takes the
    ratings from the inbox and breeds; this only clips what's there. A clip leaves the page once
    its rating has been passed on; one still in its grace stays, so it can still be changed."""
    got = pass_on(ratings, root, grace_s)
    done = passed(root)
    rated = {f.stem for f in Path(ratings).rglob("*.json")}
    lst = page / "clips.json"
    items = json.loads(lst.read_text()) if lst.exists() else []
    before = [c["id"] for c in items]
    removed = [c["id"] for c in items if c["id"] in done]
    items = [c for c in items if c["id"] not in done]
    live = live_session_running() if breeds else True    # breeds=False: like a live session, leave the population be
    if not live:
        apply_inbox(root)
    added, bred = [], 0
    need = target - len(items)
    exclude = done | rated | {c["id"] for c in items}
    if need > 0:
        have = len(candidates(Population(root), 10 ** 6, exclude))
        if have < POOL * need and not live:
            bred = breed(POOL * need - have)
    pop = Population(root)
    predict = taste_predictor(pop)
    if need > 0:
        pool = [gid for _, gid, _ in candidates(pop, 10 ** 6, exclude)]
        pick = by_uncertainty(pool, predict)[:need]
        if pick:
            added = make(page, only=pick, write_list=False, root=root)
            items += added
    order = by_uncertainty([c["id"] for c in items], predict)
    items.sort(key=lambda c: order.index(c["id"]))
    lst.write_text(json.dumps(items))
    for gid in removed:
        (page / "clips" / f"{gid}.mp3").unlink(missing_ok=True)
    files = {}
    if added or removed or [c["id"] for c in items] != before:
        files = {"clips.json": "clips.json", **{f"clips/{c['id']}.mp3": f"clips/{c['id']}.mp3" for c in added},
                 **{f"clips/{g}.mp3": None for g in removed}}
    return {**got, "bred": bred, "added": [c["id"] for c in added],
            "removed": removed, "unrated_on_page": len(items), "publish_files": files,
            "overwrite_unread": [k for k, v in files.items() if v is None] + (["clips.json"] if files else [])}


def nursery() -> dict:
    """The Pi's cycle (block 7): config.toml [clips] and [nursery]; never breeds."""
    from ..config import ROOT, load
    conf = load()
    C, N = conf.get("clips", {}), conf.get("nursery", {})
    page, ratings = ROOT / C.get("page", "renders/clips-ambient"), ROOT / C.get("ratings", "renders/clips-ambient-ratings")
    ratings.mkdir(parents=True, exist_ok=True)
    out = refill(page, ratings, ROOT / N.get("root", "evo/styles/ambient"), breeds=False, target=int(C.get("target", 12)),
                 grace_s=60.0 * float(C.get("grace_min", 2)))
    out.pop("publish_files", None)
    out.pop("overwrite_unread", None)
    return out


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "make":
        only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
        rest = [a for a in sys.argv[3:] if a != "--only" and (not only or a != ",".join(only))]
        make(Path(sys.argv[2]), int(rest[0]) if rest else 60, only)
    elif len(sys.argv) >= 3 and sys.argv[1] == "ingest":
        print(ingest(Path(sys.argv[2])))
    elif len(sys.argv) >= 4 and sys.argv[1] == "refill":
        print(json.dumps(refill(Path(sys.argv[2]), Path(sys.argv[3]))))
    elif len(sys.argv) >= 2 and sys.argv[1] == "nursery":
        print(json.dumps(nursery()))
    else:
        print(__doc__)
