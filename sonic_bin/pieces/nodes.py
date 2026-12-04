"""nodes — four nodes around a central pulse (docs/plan-four-nodes.md, stages 1-3).

The pulse is the clock. Around it, four nodes: bass, harmony, melody and texture. Each node is
one of today's organisms playing only its sounds of that role, all on one tempo and one chord.
A melodic score earns the chord changes. Each node has an energy reserve: it plays, tires, rests
and comes back on the pulse. One that stays drained, or has lived out its lifespan (the evolution
rate), is replaced by a newcomer from evolve mode's breeder and population while the others play
on. Choose who starts where, and the rate, in config.toml [nodes]. To see the candidates:

    python -m sonic_bin.nodes.group pools
"""
from sonic_bin.config import load
from sonic_bin.nodes.group import build_group

_c = load().get("nodes", {})
_m = build_group(_c.get("donors", {}), style=str(_c.get("style", "idm")), gains_db=_c.get("gains_db"),
                 chord_s=float(_c.get("chord_s", 300.0)), seed=int(_c.get("seed", 1)),
                 candidates={}, rate=float(_c.get("evolution_rate", 0.5)),   # newcomers: the breeder's
                 styles=_c.get("styles"))
globals().update({k: v for k, v in vars(_m).items() if not k.startswith("__")})
