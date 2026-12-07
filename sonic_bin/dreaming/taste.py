"""Steering synth-dream batches by Ben's votes (7 Dec: "steer them").

Every vote he has cast on a dream counts: the blind sets on the Mac (ears/dreams/listening/*/votes.json)
and the Pi's dream page (decided.json in [dreams] page, fetched over ssh and kept in PI_VOTES so a
batch still steers when the Pi can't be reached). Each voted dream is placed by Ears' measures
(spread.profile, the same map that keeps a batch varied). Two uses, one mechanism:

  kinds    which archetypes get dreamed: (likes + 1) / (votes + 2) each, so an unvoted kind keeps an even
           chance and a dropped one is dreamed less, never not at all
  picks    a near-copy of a dream Ben dropped (within NEAR on the map, nearer it than any like) is left
           out; of the kinds he has dropped more than liked, a set shows at most SECOND_CHANCE dream (a
           second chance); everything else, new ground included (the surprises), may be picked

Nothing here votes or changes the population: it only decides what Ben is shown next.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np

from .dream import DREAMS, ROOT

LISTENING = DREAMS / "listening"
PI_VOTES = DREAMS / "pi-votes.json"
NEAR = 1.5              # map distance: closer than this to a dropped dream (and nearer it than any like) is left out.
                        # Only near-copies (spread.VARIANT): on 7 Dec's 12 votes the map did not separate likes from
                        # drops (each drop's nearest neighbours were likes), and at 3.0 it cut a rain and a motif
DOUBT = 0.4             # a kind weighted under this (dropped more than liked): at most SECOND_CHANCE of it in a set
SECOND_CHANCE = 1

_PI_SCRIPT = r'''
import json, pathlib
p = pathlib.Path(__PAGE__)
try:
    dec = json.loads((p / "decided.json").read_text())
except Exception:
    dec = {}
out = []
for did, x in dec.items():
    try:
        d = json.loads((p / (did + ".json")).read_text())
    except Exception:
        continue
    out.append({"id": did, "v": x.get("v"), "comment": x.get("comment", ""), "folder": d.get("folder"),
                "mechanism": d.get("mechanism") or ("baseline" if (d.get("spec") or {}).get("kind") != "synth" else "?")})
print(json.dumps(out))
'''


def pi_script() -> str:
    """The script the Pi runs to list its dream page's decisions, pointed at the desk's folder."""
    from .desk import page_path
    return _PI_SCRIPT.replace("__PAGE__", json.dumps(page_path()))


def _mac_votes() -> list[dict]:
    out = []
    for s in sorted(LISTENING.glob("*/votes.json")):
        try:
            votes = json.loads(s.read_text())
            key = json.loads((s.parent / "key.json").read_text())["clips"]
        except (OSError, ValueError, KeyError):
            continue
        for c in key:
            v = votes.get(c["clip"], {}).get("vote")
            if v in ("+", "−"):
                mech = c["what"].split(", ")[-1] if c["what"].startswith("NEW") else "baseline"
                out.append({"folder": c["folder"], "v": 1 if v == "+" else -1, "mechanism": mech,
                            "comment": votes[c["clip"]].get("comment", ""), "from": s.parent.name})
    return out


def _pi_votes(fetch: bool = True) -> list[dict]:
    """The Pi page's decisions: fetched (and kept), or the last kept copy if the Pi can't be reached."""
    if fetch:
        try:
            from ..tools.pi_sync import SSH, _where
            host, repo, _p, _l = _where()
            r = subprocess.run([*SSH, host, f"cd {repo} && .venv/bin/python -"], input=pi_script().encode(),
                               capture_output=True, timeout=30)
            if r.returncode == 0:
                got = json.loads(r.stdout.decode() or "[]")
                PI_VOTES.write_text(json.dumps(got, indent=1))
        except Exception:
            pass
    try:
        return [dict(x, **{"from": "pi"}) for x in json.loads(PI_VOTES.read_text()) if x.get("v") in (1, -1) and x.get("folder")]
    except (OSError, ValueError):
        return []


def gather(fetch: bool = True) -> list[dict]:
    """Every vote on a dream: [{folder, v (1 or -1), mechanism, comment, from}], one per dream (the latest wins)."""
    seen: dict = {}
    for x in _mac_votes() + _pi_votes(fetch):
        seen[x["folder"]] = x
    return list(seen.values())


class Taste:
    """Ben's votes, ready to steer: kind weights and the map's likes and dislikes."""

    def __init__(self, votes: list[dict]):
        from .spread import profile, vector
        self.votes = votes
        self.points = []                                     # (vector, v)
        for x in votes:
            f = Path(x["folder"]) if Path(x["folder"]).is_absolute() else ROOT / x["folder"]
            try:
                self.points.append((vector(profile(f)), x["v"]))
            except (OSError, ValueError, KeyError):
                continue

    def weight(self, mechanism: str) -> float:
        n = [x["v"] for x in self.votes if x["mechanism"] == mechanism]
        return (sum(v == 1 for v in n) + 1) / (len(n) + 2)

    def weights(self, names: list[str]) -> np.ndarray:
        w = np.array([self.weight(m) for m in names])
        return w / w.sum()

    def why_out(self, folder) -> str | None:
        """None if the candidate may be shown; else why not (nearest voted dream is a drop, close by)."""
        from .spread import profile, vector
        if not self.points:
            return None
        p = vector(profile(Path(folder)))
        d = [(float(np.linalg.norm(p - q)), v) for q, v in self.points]
        near_like = min((x for x, v in d if v == 1), default=np.inf)
        near_drop = min((x for x, v in d if v == -1), default=np.inf)
        if near_drop < NEAR and near_drop < near_like:
            return f"{near_drop:.2f} from a dream Ben dropped (nearest like {near_like:.2f})"
        return None

    def summary(self) -> str:
        from collections import Counter
        likes = Counter(x["mechanism"] for x in self.votes if x["v"] == 1)
        drops = Counter(x["mechanism"] for x in self.votes if x["v"] == -1)
        kinds = sorted(set(likes) | set(drops))
        return (f"steering by {len(self.votes)} votes ({sum(likes.values())} +, {sum(drops.values())} −): "
                + ", ".join(f"{k} {likes[k]}+/{drops[k]}−" for k in kinds))
