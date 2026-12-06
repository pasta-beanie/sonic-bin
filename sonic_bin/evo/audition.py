"""Audition (6 Dec): the one way to hear an organism offline, as it is heard live.

Everything that listens to an organism away from the live set (the breeder's pre-listen in
fitness.py, the clips, the reviews, Ears' --genome, the aspect check, the critic's reference clips)
asks here. The organism plays all four of its parts in the four-node group (nodes/group.py), in a
world (JUDGE_WORLD unless asked), together from the first bar, with config.toml's [nodes] gains_db
and [nodes.styles] laid over the world exactly as the live set lays them: what is judged is what
is heard.

  piece(genome, world)               the playable piece module
  instance(genome, seed, world)      ready for the engine (SR, the default safety)
  hear(genome, seconds, role=...)    rendered with the room and echo; the preroll left out
  capture(genome, seconds, ...)      the same as an Ears capture (with its events)

SR is the rate every audition plays at (the world's washes are built for it); the live set plays
at the sound card's.
"""
from __future__ import annotations

import types
from dataclasses import dataclass

import numpy as np

SR = 48000
PREROLL_S = 0.1                # rendered first, never heard: the engine settling
JUDGE_WORLD = "ambient"        # organisms are judged in the world they are heard in most (6 Dec, fitness s5)


def live_settings(cfg: dict | None = None) -> dict:
    """What the live set lays over every world (config.toml [nodes]): gains_db, styles."""
    if cfg is None:
        from ..config import load
        cfg = load()
    n = cfg.get("nodes", {})
    return {"gains_db": n.get("gains_db"), "styles": n.get("styles")}


def piece(genome: dict, world: str = JUDGE_WORLD, sr: int = SR, cfg: dict | None = None) -> types.ModuleType:
    """One genome as a playable piece, as it is heard live: all four parts played by the four-node
    group in a world (its levels, ceiling, bell, bed and washes, weather and room, with config.toml's
    overrides), together from the first bar. GenomeError if it can't play."""
    from ..nodes.group import ROLES, build_group
    from .genome import validate
    g, _ = validate(genome)
    m = build_group({r: g["id"] for r in ROLES}, style=world, seed=int(g["seed"]), genomes={g["id"]: g},
                    sr=sr, judge=True, **live_settings(cfg))
    m.GENOME = g
    m.NAME = g["id"]
    return m


def instance(genome: dict, seed=None, world: str = JUDGE_WORLD, cfg: dict | None = None):
    """The piece, ready for the engine."""
    from ..config import defaults
    from ..engine.piece import PieceInstance
    return PieceInstance(piece(genome, world, SR, cfg), seed, SR, defaults()["safety"])


@dataclass
class Heard:
    audio: np.ndarray            # (N, 2) float64, from the first heard sample (the preroll left out)
    sr: int
    muted: bool                  # the safety muted it
    render: object               # tools/offline.Render, for the engine and its events

    @property
    def healthy(self) -> bool:
        return bool(np.isfinite(self.audio).all()) and not self.muted


def hear(genome: dict, seconds: float, role: str | None = None, seed=None, world: str = JUDGE_WORLD,
         cfg: dict | None = None) -> Heard:
    """Render it with the room and echo, as live. role: that part alone (its layers soloed)."""
    from ..config import defaults
    from ..tools.offline import render
    from .organism import LAYERS
    r = render(instance(genome, seed, world, cfg), seconds, capture_pre=False, preroll=PREROLL_S, cfg=defaults(),
               depth=True, solo=list(LAYERS[role]) if role else None)
    audio = np.asarray(r.audio[int(PREROLL_S * SR):], np.float64)
    return Heard(audio, SR, bool(r.engine.bus.muted), r)


def capture(genome: dict, seconds: float, seed=None, skip: float = 0.0, depth: bool = True,
            world: str = JUDGE_WORLD):
    """An Ears capture of it (ears/capture.py), as a live listen would make."""
    from ..ears.capture import from_offline
    return from_offline(instance(genome, seed, world), seconds, skip=skip, depth=depth)
