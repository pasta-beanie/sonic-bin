"""nodes — the ambient instrument: four components (drone, pad, texture, accents), each one
organism from the population (evo/styles/ambient/, bred by the Pi or here), on one soundscape: one
harmony drifting by voice-leading, one weather, one room (sonic_bin/nodes/group.py). Organisms live
out a lifespan (the evolution rate) and are replaced by newcomers while the others play on. The
world (config.toml [nodes] style; Y moves through styles_on) sets levels, weather and room:
ambient, deep_space, organic_rain, dark_void.
"""
import logging
import os

import numpy as np

from sonic_bin.config import load
from sonic_bin.nodes.group import NODES, build_group

_c = load().get("nodes", {})
_style = os.environ.get("SONICBIN_NODES_STYLE") or str(_c.get("style", "ambient"))   # run.py nodes --style deep_space
_donors = dict(_c.get("donors", {}))
_seed = int(_c.get("seed", 1))
if str(_c.get("opening", "population")) == "population":      # the population (the Pi's pulled copy)
    from sonic_bin.nodes.evolution import opening
    _donors = opening(_style, _donors, rng=np.random.default_rng(_seed))   # one seed, one opening (as the chords)
    logging.getLogger("sonic-bin").info("nodes: opening with %s", ", ".join(f"{r} {_donors.get(r)}" for r in NODES))
_m = build_group(_donors, style=_style, gains_db=_c.get("gains_db"),
                 seed=_seed,
                 candidates={}, rate=float(os.environ.get("SONICBIN_NODES_RATE") or _c.get("evolution_rate", 0.5)),   # newcomers: the breeder's
                 styles=_c.get("styles"), order=_c.get("styles_on"))
globals().update({k: v for k, v in vars(_m).items() if not k.startswith("__")})
