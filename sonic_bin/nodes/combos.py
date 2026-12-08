"""Saved combinations: the four nodes with the world and chord they were playing in, one small
file each (5 Dec: ambient; the chip ones with a pulse and tempo stay in evo/combos/chip/):

    evo/combos/<world>/<YYYYmmdd-HHMMSS>.toml

    style = "ambient"
    chord = 3                 # the chord's degree in the drone's mode (0-6)
    chord_name = "iv"
    saved = "2026-12-05T02:30:11"

    [nodes]
    drone = "a00012"
    pad = "nebula"
    texture = "a00031"
    accents = "frost"

S (or the page's save button) writes one; L plays the newest in the current style from the next
4-bar line, and each further L the next older one, round and round. A save also counts as a
vote for each of the four ([nodes] combo_votes, default 2 votes each: the strongest there is).
"""
from __future__ import annotations

import time
import tomllib
from pathlib import Path

from ..config import DEFAULTS as _SETTINGS
from .group import EVO, ROLES

COMBOS = EVO / "combos"
VOTES = _SETTINGS["nodes"]["combo_votes"]   # 2:                  # a save is worth this many votes for each of the four (open (taste), IDEAS 45)


def save(snap, root: Path | None = None, now: float | None = None) -> Path:
    """Write what the group plays now (snap: Group.snapshot()); returns the file."""
    now = time.time() if now is None else now
    folder = (root or COMBOS) / snap.style
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    path, n = folder / f"{stamp}.toml", 2
    while path.exists():                        # two saves in one second
        path, n = folder / f"{stamp}-{n}.toml", n + 1
    lines = [f"# sonic-bin four-node combination ({snap.style}), saved with S",
             f'style = "{snap.style}"',
             f"chord = {int(snap.chord)}",
             f'chord_name = "{snap.chord_name}"',
             f'saved = "{time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now))}"',
             "", "[nodes]"]
    lines += [f'{r} = "{snap.nodes[r]}"' for r in ROLES]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(lines) + "\n")
    tmp.replace(path)
    return path


def load(path: Path) -> dict:
    """A saved combination: {style, chord, nodes: {role: id}, path}. ValueError if it is not one."""
    with open(path, "rb") as f:
        c = tomllib.load(f)
    nodes = c.get("nodes") or {}
    if not isinstance(c.get("style"), str) or set(nodes) != set(ROLES):
        raise ValueError(f"{path} is not a saved combination")
    return {"style": c["style"], "chord": int(c.get("chord", 0)),
            "nodes": {r: str(nodes[r]) for r in ROLES}, "path": Path(path)}


def saved(style: str, root: Path | None = None) -> list[Path]:
    """This style's saved combinations, newest first."""
    folder = (root or COMBOS) / style
    def order(p):                               # 20261204-023011, then -2, -3 ... in the same second
        parts = p.stem.split("-")
        return parts[:2], int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1
    return sorted(folder.glob("*.toml"), key=order, reverse=True) if folder.is_dir() else []
