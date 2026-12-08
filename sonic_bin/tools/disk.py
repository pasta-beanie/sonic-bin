"""Room on the disk: a render or a listen refuses to start when the disk is nearly full.

Audio here is uncompressed (a 15-minute take is 350 MB), and a full disk breaks far more than the
render that filled it. Called at the start of the commands that write audio on the Mac: Ears'
listen, render_styles, describe_render, steward_run and the dream commands that render. Nothing on
the Pi calls it.
"""
from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIN_FREE_GB = 5.0


def free_gb(path=ROOT) -> float:
    return shutil.disk_usage(path).free / 1e9


def room(what: str, min_gb: float = MIN_FREE_GB, path=ROOT) -> None:
    """Stop with a plain sentence if less than `min_gb` is free where the project lives."""
    free = free_gb(path)
    if free < min_gb:
        raise SystemExit(f"{what}: not started, only {free:.1f} GB free on this disk (it wants {min_gb:g}). "
                         f"Free some space first: python -m sonic_bin.ears prune drops old session audio.")
