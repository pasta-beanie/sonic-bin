"""The lineage as a tree for visuals (TouchDesigner 'Lineage' patch).

One row per organism ever made: id, first parent, second parent (crossover), generation,
birth time, status, fitness, and six traits scaled 0-1 from the organism's latest Ears
pre-listen and its genome line. The same rows feed the test snapshot and the live OSC
emitter, so the patch sees identical numbers either way.

    python -m sonic_bin.evo.tree touchdesigner/lineage/test_lineage.tsv

OSC (port 7000, OSC In DAT), sent by TreeEmitter from the live session:
  /sonicbin/tree/birth    id parent parent2 gen fitness register tempo brightness density regularity loudness status
                          (also sent again for every organism in each full resend; the patch treats
                          a known id as an update of its status and fitness)
  /sonicbin/tree/death    id status            (archived = retired by the breeder, rejected = failed its pre-listen)
  /sonicbin/tree/fitness  id value
  /sonicbin/tree/vote     id +1|-1             (a + or - key press, for the organism playing)
  /sonicbin/tree/playing  id                   (the organism now sounding)
  /sonicbin/tree/count    n                    (start of each full resend: how many organisms exist)
"""
from __future__ import annotations

import collections
import json
import math
import re
import sys
import time

from .population import score

TRAITS = ("register", "tempo", "brightness", "density", "regularity", "loudness")
COLUMNS = ("id", "parent", "parent2", "gen", "born", "status", "fitness") + TRAITS
PREFIX = "/sonicbin/tree/"

_DESCRIBE = re.compile(r"([\d.]+) bpm, \w+ on ([\d.]+) Hz")


def _clip(x: float) -> float:
    return 0.0 if not math.isfinite(x) else max(0.0, min(1.0, x))


def traits(entry: dict, pre: dict) -> list[float]:
    """Six 0-1 traits. Genome: register (root pitch), tempo. Ears: brightness, density,
    regularity (repetition), loudness. Missing measurements read as 0."""
    m = _DESCRIBE.search(entry.get("describe", ""))
    bpm, root = (float(m.group(1)), float(m.group(2))) if m else (30.0, 30.0)
    d = pre.get("descriptors") or {}
    cen = d.get("centroid") or 100.0
    lufs = d.get("lufs")
    return [
        _clip(math.log(root / 30.0) / math.log(2000.0 / 30.0)),
        _clip((bpm - 30.0) / 190.0),
        _clip(math.log(max(cen, 100.0) / 100.0) / math.log(100.0)),
        _clip(math.log1p(d.get("density") or 0.0) / math.log1p(30.0)),
        _clip(d.get("repetition") or 0.0),
        _clip(((lufs if lufs is not None else -60.0) + 60.0) / 50.0),
    ]


def rows(lineage: dict, state: dict) -> list[dict]:
    """Every organism in the lineage, oldest first (parents always before their children)."""
    out = []
    for gid, L in sorted(lineage.items(), key=lambda kv: kv[1].get("born", 0)):
        ps = L.get("parents", [])
        pre = [f for f in L.get("fitness", []) if f.get("kind") == "prelisten"]
        out.append({
            "id": gid, "parent": ps[0] if ps else "", "parent2": ps[1] if len(ps) > 1 else "",
            "gen": int(L.get("generation", 0)), "born": round(float(L.get("born", 0.0)), 3),
            "status": "alive" if L.get("status") == "living" else L.get("status", "archived"),
            "fitness": round(score(L, state, gid), 4),
            **dict(zip(TRAITS, (round(t, 4) for t in traits(L, pre[-1] if pre else {})))),
        })
    return out


def recent(rs: list[dict], playing: str | None = None, limit: int = 40) -> list[list]:
    """A bounded slice of the tree for the window: the living organisms (and the one playing),
    then their ancestors a generation at a time, newest first, until `limit`. Rejected organisms
    never appear. Each node is [id, parent, parent2, gen, alive], oldest first; a parent outside
    the slice is blanked, so the node is drawn as a root."""
    by_id = {r["id"]: r for r in rs if r["status"] != "rejected"}
    seeds = [r["id"] for r in rs if r["status"] == "alive"]
    if playing in by_id and playing not in seeds:
        seeds.append(playing)
    keep: list = []
    seen: set = set()
    frontier = sorted(seeds, key=lambda g: -by_id[g]["born"])
    while frontier and len(keep) < limit:
        nxt = []
        for g in frontier:
            if g in seen or len(keep) >= limit:
                continue
            seen.add(g)
            keep.append(g)
            nxt += [p for p in (by_id[g]["parent"], by_id[g]["parent2"]) if p in by_id and p not in seen]
        frontier = sorted(dict.fromkeys(nxt), key=lambda g: -by_id[g]["born"])
    ks = set(keep)
    out = []
    for g in sorted(keep, key=lambda g: by_id[g]["born"]):
        r = by_id[g]
        out.append([g, r["parent"] if r["parent"] in ks else "", r["parent2"] if r["parent2"] in ks else "",
                    r["gen"], r["status"] == "alive"])
    return out


def write_tsv(path, rs: list[dict]):
    with open(path, "w") as f:
        f.write("\t".join(COLUMNS) + "\n")
        for r in rs:
            f.write("\t".join(str(r[c]) for c in COLUMNS) + "\n")


def birth_args(r: dict) -> list:
    return [r["id"], r["parent"], r["parent2"], r["gen"], float(r["fitness"])] + [float(r[t]) for t in TRAITS] + [r["status"]]


class TreeEmitter:
    """Turns changes in the lineage into /sonicbin/tree/ messages.

    update() is cheap to call often: it only diffs when the lineage or state object changed
    (the live session re-reads those files only when they change on disk). Every resend_s it
    queues the whole tree again so a patch opened late catches up. Messages leave through
    pump() at most per_call at a time, so a full resend never floods the network."""

    def __init__(self, send, resend_s: float = 30.0, per_call: int = 10):
        self.send = send                     # callable(address, args)
        self.resend_s = float(resend_s)
        self.per_call = int(per_call)
        self.known: dict = {}                # id -> (status, fitness) as last sent
        self.queue = collections.deque()
        self._seen = (None, None)
        self._next_resend = 0.0
        self.playing = None

    def update(self, lineage: dict, state: dict, now: float | None = None):
        now = time.time() if now is None else now
        full = self.resend_s > 0 and now >= self._next_resend
        if not full and self._seen == (id(lineage), id(state)):
            return
        self._seen = (id(lineage), id(state))
        rs = rows(lineage, state)
        if full:
            self._next_resend = now + self.resend_s
            self.queue.append(("count", [len(rs)]))
        for r in rs:
            gid, st, fit = r["id"], r["status"], r["fitness"]
            old = self.known.get(gid)
            if full or old is None:
                self.queue.append(("birth", birth_args(r)))
            else:
                if st != old[0] and st != "alive":
                    self.queue.append(("death", [gid, st]))
                if abs(fit - old[1]) > 0.005:
                    self.queue.append(("fitness", [gid, float(fit)]))
            self.known[gid] = (st, fit)
        if full and self.playing:
            self.queue.append(("playing", [self.playing]))

    def set_playing(self, gid: str):
        self.playing = gid
        self.queue.append(("playing", [gid]))

    def vote(self, gid: str, d: int):
        self.queue.append(("vote", [gid, int(d)]))

    def pump(self) -> int:
        n = 0
        while self.queue and n < self.per_call:
            kind, args = self.queue.popleft()
            self.send(PREFIX + kind, args)
            n += 1
        return n


# --- the Nursery page's tree (clip_server: tree.json, node.json) --------------------------------

_held: dict = {}                     # root -> (files' mtimes, history): history is read again only when it changed


def _history(root) -> tuple[dict, dict]:
    from pathlib import Path
    from .population import history, read_json
    root = Path(root)
    files = sorted((root / "fossils").glob("*.jsonl")) + [root / "lineage.json", root / "state.json"]
    key = tuple((str(p), p.stat().st_mtime_ns) for p in files if p.exists())
    if _held.get(root, (None,))[0] != key:
        _held[root] = (key, history(root), read_json(root / "state.json", {}))
    return _held[root][1], _held[root][2]


def nursery_tree(root, hours: float = 24.0, now: float | None = None) -> dict:
    """What the Nursery page draws: each organism born in the last `hours` (0: all of them), plus
    their parents and the pool, as [id, parent, parent2, born, status, fitness, left, votes].
    status: living (in the pool now), retired (left it), rejected (failed its pre-listen). left: when
    it left the pool, or 0 where that wasn't recorded yet (before 4 December 2026)."""
    H, state = _history(root)
    now = time.time() if now is None else now
    living = [g for g in state.get("living", []) if g in H]
    mac = mac_playing(root)
    since = now - hours * 3600 if hours > 0 else 0.0
    keep = {g for g, L in H.items() if float(L.get("born", 0)) >= since} | set(living)
    keep |= {g for g in mac.get("four", {}).values() if g in H}
    keep |= {p for g in list(keep) for p in H[g].get("parents", []) if p in H}
    votes = state.get("votes", {})
    out = []
    for g in sorted(keep, key=lambda g: H[g].get("born", 0)):
        L, ps = H[g], H[g].get("parents", [])
        st = "living" if g in living else "rejected" if L.get("status") == "rejected" else "retired"
        out.append([g, ps[0] if ps else "", ps[1] if len(ps) > 1 else "", round(float(L.get("born", 0)), 1), st,
                    round(score(L, state, g), 3), round(float(L.get("left", 0)), 1), votes.get(g, 0)])
    return {"now": round(now, 1), "since": round(since, 1), "pool": living, "nodes": out, "mac": mac}


def mac_playing(root) -> dict:
    """The four on the Mac, as its sync last sent them (tools/pi_sync.tell_playing): {"t", "open",
    "four": {part: id}}, or {} if it never did."""
    from pathlib import Path
    try:
        d = json.loads((Path(root) / "mac-playing.json").read_text())
        four = {str(k): str(v) for k, v in (d.get("four") or {}).items()}
        return {"t": float(d.get("t", 0)), "open": bool(d.get("open")), "four": four}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def nursery_node(root, gid: str) -> dict | None:
    """One organism for the Nursery page's details: family, what changed, its pre-listen, votes and
    live reports from the Mac."""
    H, state = _history(root)
    L = H.get(gid)
    if L is None:
        return None
    fit = L.get("fitness", [])
    pre = [f for f in fit if f.get("kind") == "prelisten"]
    return {
        "id": gid, "parents": L.get("parents", []), "generation": L.get("generation", 0), "born": L.get("born", 0),
        "left": L.get("left", 0),
        "status": "living" if gid in state.get("living", []) else "rejected" if L.get("status") == "rejected"
        else "retired",
        "describe": L.get("describe", ""), "mutations": L.get("mutations", []),
        "fitness": round(score(L, state, gid), 3),
        "prelisten": {"value": pre[-1].get("value"), "notes": pre[-1].get("notes", [])} if pre else None,
        "votes": [{k: f.get(k) for k in ("t", "value", "by", "why")} for f in fit if f.get("kind") == "vote"],
        "live": [{"t": f.get("t"), "value": f.get("value"), "healthy": f.get("healthy", True)}
                 for f in fit if f.get("kind") == "live"],
        "children": sorted((g for g, C in H.items() if gid in C.get("parents", [])),
                           key=lambda g: H[g].get("born", 0)),
    }


if __name__ == "__main__":
    from pathlib import Path
    from .population import Population
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "touchdesigner/lineage/test_lineage.tsv")
    out.parent.mkdir(parents=True, exist_ok=True)
    pop = Population()
    rs = rows(pop.lineage, pop.state)
    write_tsv(out, rs)
    print(f"{len(rs)} organisms -> {out}")
