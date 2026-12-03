"""nodes — four nodes around a central pulse (stage 1 of docs/plan-four-nodes.md).

The pulse is the clock. Around it, four nodes: bass, harmony, melody and texture. Each node is
one of today's organisms playing only its sounds of that role, and all of them share one tempo
and one chord. Choose who plays where in config.toml [nodes]. To see the candidates:

    python -m sonic_bin.nodes.group pools
"""
from sonic_bin.config import load
from sonic_bin.nodes.group import build_group

_c = load().get("nodes", {})
_m = build_group(_c.get("donors", {}), style=str(_c.get("style", "idm")), gains_db=_c.get("gains_db"),
                 chord_s=float(_c.get("chord_s", 300.0)), seed=int(_c.get("seed", 1)))
globals().update({k: v for k, v in vars(_m).items() if not k.startswith("__")})
