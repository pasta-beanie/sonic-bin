"""Saved combinations (overnight plan, block 2): the four nodes and the pulse, with the tempo,
chord and style they were playing in, one small file each:

    evo/combos/<style>/<YYYYmmdd-HHMMSS>.toml

    style = "chip"
    bpm = 141.2
    chord = 2                 # where in the chord cycle (0-5)
    chord_name = "IV"
    saved = "2026-12-04T02:30:11"

    [nodes]
    pulse = "g02689"
    bass = "g00895"
    harmony = "g00945"
    melody = "g00870"
    texture = "g02316"

S (or the page's save button) writes one; L plays the newest in the current style from the next
4-bar line, and each further L the next older one, round and round. A save also counts as a
vote for each of the four ([nodes] combo_votes, default 2 votes each: the strongest there is).
"""
from __future__ import annotations

import time
import tomllib
from pathlib import Path

from .group import EVO, ROLES

COMBOS = EVO / "combos"
VOTES = 2                   # a save is worth this many votes for each of the four (open (taste), IDEAS 45)


def save(g, root: Path | None = None, now: float | None = None) -> Path:
    """Write what the group plays now; returns the file."""
    now = time.time() if now is None else now
    folder = (root or COMBOS) / g.style_name
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    path, n = folder / f"{stamp}.toml", 2
    while path.exists():                        # two saves in one second
        path, n = folder / f"{stamp}-{n}.toml", n + 1
    bpm = float(g.p._engine.transport.bpm) if getattr(g.p, "_engine", None) is not None else float(g.spec.bpm)
    lines = [f"# sonic-bin four-node combination ({g.style_name}), saved with S",
             f'style = "{g.style_name}"',
             f"bpm = {bpm:.1f}",
             f"chord = {int(g.chord_i)}",
             f'chord_name = "{g.spec.harmony.name(g.chord_i)}"',
             f'saved = "{time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))}"',
             "", "[nodes]"]
    lines += [f'{r} = "{g.nodes[r].gid}"' for r in ROLES]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n")
    tmp.replace(path)
    return path


def load(path: Path) -> dict:
    """A saved combination: {style, bpm, chord, nodes: {role: id}, path}. ValueError if it is not one."""
    with open(path, "rb") as f:
        c = tomllib.load(f)
    nodes = c.get("nodes") or {}
    if not isinstance(c.get("style"), str) or set(nodes) != set(ROLES):
        raise ValueError(f"{path} is not a saved combination")
    return {"style": c["style"], "bpm": float(c.get("bpm", 0.0)), "chord": int(c.get("chord", 0)),
            "nodes": {r: str(nodes[r]) for r in ROLES}, "path": Path(path)}


def saved(style: str, root: Path | None = None) -> list[Path]:
    """This style's saved combinations, newest first."""
    folder = (root or COMBOS) / style
    def order(p):                               # 20261204-023011, then -2, -3 ... in the same second
        parts = p.stem.split("-")
        return parts[:2], int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1
    return sorted(folder.glob("*.toml"), key=order, reverse=True) if folder.is_dir() else []
