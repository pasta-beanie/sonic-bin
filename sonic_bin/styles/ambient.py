"""ambient: for now the 3 Dec block under its own name (phase 2 of the 5 Dec overnight replaces it)."""
from dataclasses import replace

from .ambient_v0 import STYLE as _V0

STYLE = replace(_V0, name="ambient", hidden=False)
