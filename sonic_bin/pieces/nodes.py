"""nodes — the ambient instrument: four components (drone, pad, texture, accents), each one
organism from the population (evo/styles/ambient/, bred by the Pi or here), on one soundscape: one
harmony drifting by voice-leading, one weather, one room (sonic_bin/nodes/group.py). Organisms live
out a lifespan (the evolution rate) and are replaced by newcomers while the others play on. The
world (sonic_bin/styles/ambient.py, the only one since 6 Dec) sets levels, weather and room.
"""
import logging

import numpy as np

from sonic_bin.config import section
from sonic_bin.nodes.group import NODES, build_group

_c = section("nodes")                  # this run's settings (the app's, with its command line; else the files)
_style = str(_c["style"])
_donors = dict(_c["donors"])
_seed = int(_c["seed"])
if str(_c["opening"]) == "population":      # the population (the Pi's pulled copy)
    from sonic_bin.nodes.evolution import opening
    _donors = opening(_style, _donors, rng=np.random.default_rng(_seed))   # one seed, one opening (as the chords)
    logging.getLogger("sonic-bin").info("nodes: opening with %s", ", ".join(f"{r} {_donors.get(r)}" for r in NODES))
_m = build_group(_donors, style=_style, gains_db=_c["gains_db"],
                 seed=_seed,
                 candidates={}, rate=float(_c["evolution_rate"]),   # newcomers: the breeder's
                 styles=_c["styles"])
globals().update({k: v for k, v in vars(_m).items() if not k.startswith("__")})
