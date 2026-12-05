"""The styles the four-node group can play (sonic_bin/styles/base.py says what a style is).

Every module in this package that defines STYLE is registered under STYLE.name. Order: ORDER
first (the habitat's Y key moves through config.toml [nodes] styles_on in that order), then the rest.
"""
from __future__ import annotations

import importlib
import pkgutil

from .base import PULSES, Arc, Harmony, Palette, Rhythm, Space, Style

ORDER = ("idm", "ambient", "chip")


def _discover() -> dict:
    found = {}
    for m in pkgutil.iter_modules(__path__):
        if m.name == "base":
            continue
        st = getattr(importlib.import_module(f"{__name__}.{m.name}"), "STYLE", None)
        if isinstance(st, Style):
            found[st.name] = st
    first = [n for n in ORDER if n in found]
    return {n: found[n] for n in first + sorted(set(found) - set(first))}


REGISTRY: dict = _discover()


def playable() -> tuple:
    """The styles you can choose (--style, styles_on): every registered one but the hidden."""
    return tuple(n for n, st in REGISTRY.items() if not st.hidden)


def get(name: str) -> Style:
    if name not in REGISTRY:
        raise ValueError(f"no style {name!r} (styles: {', '.join(REGISTRY)})")
    return REGISTRY[name]
