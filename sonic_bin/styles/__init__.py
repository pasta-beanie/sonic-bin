"""The world the four components play in (sonic_bin/styles/base.py says what one is).

One since 6 Dec evening: ambient, which absorbed deep_space, organic_rain and dark_void (git tag
before-merge-worlds keeps the four). Every module in this package that defines STYLE is registered
under STYLE.name, ORDER first. (chip, idm and ambient_v0 retired 5 Dec: git tag before-retire-chip.)
"""
from __future__ import annotations

import importlib
import pkgutil

from .base import COMPONENTS, Space, Style, Weather, room

ORDER = ("ambient",)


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
    """The worlds you can choose: every registered one but the hidden."""
    return tuple(n for n, st in REGISTRY.items() if not st.hidden)


def get(name: str) -> Style:
    if name not in REGISTRY:
        raise ValueError(f"no style {name!r} (styles: {', '.join(REGISTRY)})")
    return REGISTRY[name]
