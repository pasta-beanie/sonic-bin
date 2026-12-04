"""nodes — four nodes around a central pulse (docs/plan-four-nodes.md, stages 1-3).

The pulse is the clock. Around it, four nodes: bass, harmony, melody and texture. Each node is
one of today's organisms playing only its sounds of that role, all on one tempo and one chord.
A melodic score earns the chord changes. Each node has an energy reserve: it plays, tires, rests
and comes back on the pulse. One that stays drained, or has lived out its lifespan (the evolution
rate), is replaced by a newcomer from evolve mode's breeder and population while the others play
on. The four open with organisms from the style's own population (config.toml [nodes] opening;
"donors" opens with the ones chosen there). Choose the rate in [nodes]; the style there too (chip
only for now: styles_on), or `python3 run.py nodes --style ambient`. To see the candidates:

    python -m sonic_bin.nodes.group pools
"""
import logging
import os

import numpy as np

from sonic_bin.config import load
from sonic_bin.nodes.group import NODES, build_group

_c = load().get("nodes", {})
_style = os.environ.get("SONICBIN_NODES_STYLE") or str(_c.get("style", "chip"))   # run.py nodes --style chip
_donors = dict(_c.get("donors", {}))
_seed = int(_c.get("seed", 1))
if str(_c.get("opening", "population")) == "population":      # the style's own (for chip: the Pi's)
    from sonic_bin.nodes.evolution import opening
    _donors = opening(_style, _donors, rng=np.random.default_rng(_seed))   # one seed, one opening (as the chords)
    logging.getLogger("sonic-bin").info("nodes: opening with %s", ", ".join(f"{r} {_donors.get(r)}" for r in NODES))
_m = build_group(_donors, style=_style, gains_db=_c.get("gains_db"),
                 chord_s=float(_c.get("chord_s", 300.0)), seed=_seed,
                 candidates={}, rate=float(_c.get("evolution_rate", 0.5)),   # newcomers: the breeder's
                 styles=_c.get("styles"), order=_c.get("styles_on"))
globals().update({k: v for k, v in vars(_m).items() if not k.startswith("__")})
