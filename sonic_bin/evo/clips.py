"""Training clips: rate organisms away from a live session (the clip page, 2 December).

  python -m sonic_bin.evo.clips make OUT [N]     render the N newest unrated organisms with the beat
                                                 backbone as 20 s MP3s + OUT/clips.json (needs ffmpeg)
  python -m sonic_bin.evo.clips make OUT [N] --only ID,ID,...   just these organisms
  python -m sonic_bin.evo.clips ingest DIR       ratings saved by the page (one JSON file per organism,
                                                 {"v": 1 | -1 | 0}) -> evo/inbox.jsonl as the user's votes

Each clip climbs into the organism's fullest section (LEAD_S before it starts, then the arrival),
so an organism that builds is heard building. The first batch used the first 20 s, and the
ratings showed the cost: organisms that build sounded thin there and were disliked for it.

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

from .population import EVO, Population
from .review import INBOX

CLIP_S = 20.0
LEAD_S = 8.0           # seconds of the climb before the fullest section arrives
SEARCH_S = 60.0        # how far into a turn to look for it


def window(r, g) -> float:
    """Where the clip starts (s): LEAD_S before the first entry of the section with the most
    layers sounding, kept inside the render. 0 for organisms without a form."""
    secs = (g.get("form") or {}).get("sections") or []
    if len(secs) < 2:
        return 0.0
    n_layers = len(g["layer"])
    best_t, best_n = 0.0, -1
    for ev in r.events:
        if len(ev) >= 3 and ev[1] == "section":
            n = len(secs[int(ev[2]) % len(secs)].get("layers") or []) or n_layers
            if n > best_n:
                best_t, best_n = ev[0] / r.sr, n
    total = len(r.audio) / r.sr
    return max(0.0, min(best_t - LEAD_S, total - CLIP_S))


def candidates(pop: Population, n: int) -> list:
    voted = {g for g, L in pop.lineage.items() if any(f["kind"] == "vote" for f in L["fitness"])}
    out = []
    for gid, L in pop.lineage.items():
        if L.get("status") == "rejected" or gid in voted or pop.descriptor(gid) is None:
            continue
        try:
            g = pop.genome(gid)
        except KeyError:
            continue
        if any(layer["voice"] == "kick" for layer in g["layer"]):
            out.append((L.get("born", 0), gid, g))
    out.sort(key=lambda t: t[0], reverse=True)
    return out[:n]


def make(out: Path, n: int = 60, only: list | None = None) -> list:
    from ..config import defaults
    from ..engine.piece import PieceInstance
    from ..tools.offline import render, write_wav
    from . import genome as G
    from .organism import build_module
    pop = Population()
    (out / "clips").mkdir(parents=True, exist_ok=True)
    items = []
    chosen = [(0, gid, pop.genome(gid)) for gid in only] if only else candidates(pop, n)
    for _, gid, g in chosen:
        v = G.validate(g)[0]
        r = render(PieceInstance(build_module(v), None, 48000, defaults()["safety"]), SEARCH_S, capture_pre=False)
        t0 = window(r, v)
        a, b = int(t0 * r.sr), int((t0 + CLIP_S) * r.sr)
        r.audio = r.audio[a:b]
        wav = Path(tempfile.gettempdir()) / f"{gid}.wav"
        write_wav(wav, r)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-b:a", "128k",
                        str(out / "clips" / f"{gid}.mp3")], check=True)
        wav.unlink()
        items.append({"id": gid, "gen": pop.lineage[gid].get("generation", 0), "bpm": round(v["bpm"]),
                      "layers": len(v["layer"]), "from_s": round(t0, 1)})
        print(len(items), gid, f"from {t0:.1f} s", flush=True)
    (out / "clips.json").write_text(json.dumps(items))
    return items


def ingest(folder: Path, root: Path = EVO) -> dict:
    counts = {"like": 0, "dislike": 0, "skip": 0}
    lines = []
    for f in sorted(Path(folder).rglob("*.json")):
        try:
            v = int(json.loads(f.read_text()).get("v", 0))
        except (ValueError, OSError, AttributeError):
            continue
        if v == 0:
            counts["skip"] += 1
            continue
        counts["like" if v > 0 else "dislike"] += 1
        lines.append(json.dumps({"op": "vote", "id": f.stem, "value": 1 if v > 0 else -1, "by": "user",
                                 "why": "clip page", "t": time.time()}))
    if lines:
        with open(root / INBOX, "a") as fh:
            fh.write("\n".join(lines) + "\n")
    return counts


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "make":
        only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else None
        rest = [a for a in sys.argv[3:] if a != "--only" and (not only or a != ",".join(only))]
        make(Path(sys.argv[2]), int(rest[0]) if rest else 60, only)
    elif len(sys.argv) >= 3 and sys.argv[1] == "ingest":
        print(ingest(Path(sys.argv[2])))
    else:
        print(__doc__)
