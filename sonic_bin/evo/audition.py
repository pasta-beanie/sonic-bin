"""Audition (6 Dec): the one way to hear an organism, or any four, offline, as it is heard live.

Everything that listens to organisms away from the live set (the breeder's pre-listen in
fitness.py, the clips, the reviews, Ears' --genome, the aspect check, the critic's reference clips,
the Workbench, the world renders and /sound) asks here.

One organism plays all four of its parts in the four-node group (nodes/group.py), in a
world (JUDGE_WORLD unless asked), together from the first bar, with config.toml's [nodes] gains_db
and [nodes.styles] laid over the world exactly as the live set lays them: what is judged is what
is heard.

  piece(genome, world)               the playable piece module
  instance(genome, seed, world)      ready for the engine (SR, the default safety)
  hear(genome, seconds, role=...)    rendered with the room and echo; the preroll left out
  capture(genome, seconds, ...)      the same as an Ears capture (with its events)

Any four (part -> organism id), as a world render or a /sound clip hears them: they come in as the
live set brings them in (the world's entry order), no newcomers, at config.toml's sample rate and
safety, from the first sample (no preroll):

  hear_four(four, seconds, world, seed, ...)     with `settings` laid over the world, `genomes` not on
                                                disk yet, `solo` parts; Heard.group is the Group heard
  four_instance(four, world, seed, ...)         the same four, ready for an engine of your own (block by
                                                block, as tools/steward_run does)

Nothing else builds a group offline: the rules "no newcomers offline" and "the world's overrides are
laid over config.toml's" live here only.

and the level a finished render of a world is mastered to (GLOSSARY: world loudness):

  loudness(world)

SR is the rate every single-organism audition plays at (the world's washes are built for it); the
live set plays at the sound card's.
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


def piece(genome: dict, world: str = JUDGE_WORLD, cfg: dict | None = None) -> types.ModuleType:
    """One genome as a playable piece, as it is heard live: all four parts played by the four-node
    group in a world (its levels, ceiling, bell, bed and washes, weather and room, with config.toml's
    overrides), together from the first bar. GenomeError if it can't play."""
    from ..nodes.group import ROLES, build_group
    from .genome import validate
    g, _ = validate(genome)
    m = build_group({r: g["id"] for r in ROLES}, style=world, seed=int(g["seed"]), genomes={g["id"]: g},
                    judge=True, **live_settings(cfg))
    m.GENOME = g
    m.NAME = g["id"]
    return m


def instance(genome: dict, seed=None, world: str = JUDGE_WORLD, cfg: dict | None = None):
    """The piece, ready for the engine."""
    from ..config import defaults
    from ..engine.piece import PieceInstance
    return PieceInstance(piece(genome, world, cfg), seed, SR, defaults()["safety"])


@dataclass
class Heard:
    audio: np.ndarray            # (N, 2) float64, from the first heard sample (the preroll left out)
    sr: int
    muted: bool                  # the safety muted it
    render: object               # tools/offline.Render, for the engine and its events
    instance: object = None      # the PieceInstance heard

    @property
    def healthy(self) -> bool:
        return bool(np.isfinite(self.audio).all()) and not self.muted

    @property
    def group(self):
        """The Group that played (nodes/group.py): its seats, swaps and view, after the render."""
        st = getattr(getattr(self.instance, "ctx", None), "state", None)
        return getattr(st, "group", None)


def hear(genome: dict, seconds: float, role: str | None = None, seed=None, world: str = JUDGE_WORLD,
         cfg: dict | None = None) -> Heard:
    """Render it with the room and echo, as live. role: that part alone (its layers soloed)."""
    from ..config import defaults
    from ..tools.offline import render
    from .organism import LAYERS
    inst = instance(genome, seed, world, cfg)
    r = render(inst, seconds, capture_pre=False, preroll=PREROLL_S, cfg=defaults(),
               depth=True, solo=list(LAYERS[role]) if role else None)
    audio = np.asarray(r.audio[int(PREROLL_S * SR):], np.float64)
    return Heard(audio, SR, bool(r.engine.bus.muted), r, inst)


def world_table(styles: dict | None, world: str, settings: dict | None = None) -> dict:
    """The worlds' table ([nodes.styles] form) with `settings` laid over `world`'s own entry."""
    out = {k: dict(v) for k, v in (styles or {}).items()}
    if settings:
        out[world] = {**out.get(world, {}), **settings}
    return out


def four_instance(four: dict, world: str = JUDGE_WORLD, seed: int = 1, cfg: dict | None = None,
                  gains_db: dict | None = None, styles: dict | None = None, settings: dict | None = None,
                  genomes: dict | None = None):
    """Four organisms (part -> id) as a PieceInstance, as the live set brings them in, no newcomers.
    gains_db, styles: in place of config.toml's [nodes] gains_db and [nodes.styles]; settings: laid over
    the world on top of those; genomes: id -> genome for organisms not on disk. Raises on a misspelt
    setting or an unknown organism, before anything plays."""
    from ..config import load
    from ..engine.piece import PieceInstance
    from ..nodes.group import ROLES, build_group
    cfg = cfg if cfg is not None else load()
    live = live_settings(cfg)
    m = build_group(dict(four), style=world, seed=seed,
                    gains_db=live["gains_db"] if gains_db is None else gains_db,
                    styles=world_table(live["styles"] if styles is None else styles, world, settings),
                    candidates={r: [] for r in ROLES}, rate=0.0, genomes=genomes)
    return PieceInstance(m, seed, cfg["audio"]["samplerate"], cfg["safety"])


def hear_four(four: dict, seconds: float, world: str = JUDGE_WORLD, seed: int = 1, cfg: dict | None = None,
              gains_db: dict | None = None, styles: dict | None = None, *, settings: dict | None = None,
              genomes: dict | None = None, solo=None) -> Heard:
    """Four organisms (part -> id) in a world, as the live set brings them in, with the room and echo.
    gains_db, styles: in place of config.toml's [nodes] gains_db and [nodes.styles] (/sound's variations);
    settings: laid over the world; genomes: organisms not on disk; solo: layer names heard alone."""
    from ..config import load
    from ..tools.offline import render
    cfg = cfg if cfg is not None else load()
    inst = four_instance(four, world, seed, cfg, gains_db, styles, settings, genomes)
    sr = cfg["audio"]["samplerate"]
    r = render(inst, seconds, seed=seed, sr=sr, capture_pre=False, cfg=cfg, depth=True, solo=solo)
    return Heard(np.asarray(r.audio, np.float64), sr, bool(r.engine.bus.muted), r, inst)


def loudness(world: str, styles: dict | None = None, cfg: dict | None = None) -> float:
    """The LUFS a finished render of this world is mastered to: the world's own number (styles/), with
    config.toml's [nodes.styles] (or `styles`) laid over it."""
    from ..nodes.group import style_objects
    return style_objects(live_settings(cfg)["styles"] if styles is None else styles)[world].loudness


def capture(genome: dict, seconds: float, seed=None, skip: float = 0.0, depth: bool = True,
            world: str = JUDGE_WORLD):
    """An Ears capture of it (ears/capture.py), as a live listen would make."""
    from ..ears.capture import from_offline
    return from_offline(instance(genome, seed, world), seconds, skip=skip, depth=depth)
