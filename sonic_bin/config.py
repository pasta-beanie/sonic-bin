"""Load config.toml with defaults, so a missing or partial file still works."""
from __future__ import annotations

import copy
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config.toml"
LOCAL_PATH = ROOT / "config.local.toml"    # this machine's private settings (the ntfy topic): not in git,
                                           # because the repo is public; it wins over config.toml

DEFAULTS: dict = {
    "audio": {"device": "", "samplerate": 48000, "blocksize": 512, "latency": "low"},
    "safety": {
        "limiter_ceiling_db": -1.0,
        "limiter_lookahead_ms": 1.0,
        "limiter_release_ms": 50.0,
        "extreme_freq_gain_db": -12.0,
        "high_freq_limit": 16000.0,
        "low_freq_limit": 30.0,
        "runaway_peak": 4.0,
        "startup_fade_ms": 50.0,
        "panic_fade_ms": 20.0,
    },
    "osc": {"enabled": True, "host": "127.0.0.1", "port": 7000, "visual_offset_ms": 0.0,
            "level_rate_hz": 60.0, "state_resend_s": 2.0, "chop_mirror": True, "chop_port": 7002, "pulse_ms": 20.0,
            "tree": True, "tree_resend_s": 30.0, "verbose": False},
    "cyber": {"enabled": True},
    "depth": {"enabled": True},
    "td": {"enabled": True, "port": 7001, "coupling": 0.5, "loop_on": False, "wires": []},
    "evolution": {"mode": "normal", "population": 16, "lifetime_bars": 32, "workers": 2, "duty": 0.5,
                  "max_disk_mb": 300.0, "min_fitness": 0.3, "interval_s": 2.0, "crossover": 0.35, "seed": 1,
                  "prelisten_s": 40.0, "quick_s": 8.0, "xrun_limit": 3, "fresh_blood_every": 50},
    "gui": {"enabled": True, "fullscreen": False, "width": 1280, "height": 720, "fps": 60, "accent": ""},
    "web": {"port": 8765, "open_browser": True, "quit_when_closed": True},
    "nursery": {"root": "evo/styles/chip", "workers": 2, "duty": 0.5, "checkpoint_h": 24.0, "pause_c": 80.0,
                "resume_c": 70.0, "min_free_gb": 4.0, "max_disk_mb": 20000.0, "ntfy_topic": "", "host": "bencpi@raspberrypi.local",
                "path": "~/sonic-bin"},
    "clips": {"port": 8770, "target": 12, "page": "renders/clips-chip", "ratings": "renders/clips-chip-ratings"},
    "performance": {"start_piece": "", "autoplay": True, "auto_advance": False},
}


def load(path: Path | None = None, local: Path | None = None) -> dict:
    """The defaults, then config.toml, then config.local.toml (by default only with config.toml)."""
    cfg = copy.deepcopy(DEFAULTS)
    if local is None and path is None:
        local = LOCAL_PATH
    for p in (path or CONFIG_PATH, local):
        if p is None or not p.exists():
            continue
        with open(p, "rb") as f:
            user = tomllib.load(f)
        for section, values in user.items():
            if isinstance(values, dict):
                cfg.setdefault(section, {}).update(values)
            else:
                cfg[section] = values
    return cfg


def defaults() -> dict:
    return copy.deepcopy(DEFAULTS)
