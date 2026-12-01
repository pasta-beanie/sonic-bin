"""setlist.toml: the running order (keys 1-9), with optional auto-advance lengths."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass

from .config import ROOT
from .engine.piece import PIECES_DIR, list_pieces

SETLIST_PATH = ROOT / "setlist.toml"


@dataclass
class Entry:
    name: str
    seed: int | None = None
    bars: int = 0


@dataclass
class Setlist:
    entries: list
    loop: bool = False
    errors: list = None
    from_file: bool = False

    @property
    def names(self) -> list[str]:
        return [e.name for e in self.entries]


def load(path=None) -> Setlist:
    """Read the setlist. If the file is missing, empty or unreadable, every piece is
    listed alphabetically (and the problem is reported in .errors)."""
    p = path or SETLIST_PATH
    errors = []
    if p.exists():
        try:
            with open(p, "rb") as f:
                data = tomllib.load(f)
            entries = []
            for i, item in enumerate(data.get("piece", [])):
                name = str(item.get("name", "")).strip()
                if not (PIECES_DIR / f"{name}.py").exists():
                    errors.append(f"setlist entry {i + 1}: no piece called {name!r}")
                    continue
                seed = item.get("seed")
                entries.append(Entry(name, int(seed) if seed is not None else None, max(0, int(item.get("bars", 0)))))
            if entries:
                return Setlist(entries, bool(data.get("loop", False)), errors, True)
            errors.append("setlist.toml lists no playable pieces")
        except (tomllib.TOMLDecodeError, ValueError, TypeError) as ex:
            errors.append(f"setlist.toml could not be read: {ex}")
    return Setlist([Entry(n) for n in list_pieces()], False, errors, False)


def mtime(path=None) -> int:
    try:
        return os.stat(path or SETLIST_PATH).st_mtime_ns
    except OSError:
        return 0
