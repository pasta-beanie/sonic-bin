"""The Nursery page's family tree (clip_server: tree.json, node.json), read from a population's
records: who was born when, from whom, who is in the pool, and who the Mac is playing."""
from __future__ import annotations

import json
import time

from .population import score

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

