"""ambient (5 Dec overnight): slow, warm, wide. The same organisms, played on soft voices in a
big room, over chords coloured open (maj7, add9, sus2, m9), with a swell of a few minutes.

Aimed at the profile of two reference tracks Ben likes (sonic_bin/styles/profiles/ambient.json):
dark and warm (median brightness ~265 Hz), slow onsets (~0.6 a second), almost no beat, a swell
of ~13 LU over the whole track. The 3 Dec block is kept as ambient_v0 to compare.

  Palette   bass on a warm sine drone, melody on glassy bells, harmony and any held notes on
            detuned saw pads with slow attacks, texture's noise as reversed granular clouds
  Harmony   the engine's chords, each played open (major -> maj7, minor -> m9 ...); a good score
            earns a change after ~16 s, so in practice every ~30 s (since 5 Dec; was 125 s), a better one sooner
  Rhythm    60-80 bpm, few notes; no pulse heard (since 5 Dec: a soundscape, not a song)
  Arc       Swell: two slow waves (2.5-4 and 4.5-7 minutes) laid together, so the swells come
            every 2-5 minutes and are never quite the same twice; it starts low
  Build     the drone and the texture open, then harmony and melody come in (bars 3 and 6; 10 and
            21 s at 70 bpm), each fading in over 3 bars
  Space     an 8 s reverb most of everything goes into, an asymmetric echo feeding it
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from .base import Arc, Harmony, Palette, Rhythm, Space, Style

MAX_DENSITY = {"bass": 3.0, "melody": 4.0, "texture": 6.0}   # notes a second (open, IDEAS 40) ...
SUSTAIN = 0.5                                                # ... unless it sounds this share of the time


def fit(role: str, m: dict) -> bool:
    """Ambient leaves out parts that are dense and short (as ambient_v0)."""
    return role == "harmony" or m["sustain"] >= SUSTAIN or m["density"] <= MAX_DENSITY.get(role, 4.0)


@lru_cache(maxsize=64)
def _waves(seed: int):
    r = np.random.default_rng(int(seed) + 11)
    return float(r.uniform(150, 240)), float(r.uniform(270, 420)), float(r.uniform(0, 2 * math.pi))


@dataclass(frozen=True)
class Swell(Arc):
    """Two slow waves laid together: swells every 2-5 minutes, each a little different."""

    def at(self, t: float, seed: int) -> float:
        a, b, ph = _waves(seed)
        x = 0.65 * -math.cos(2 * math.pi * t / a) + 0.35 * -math.cos(2 * math.pi * t / b + ph * (1 - math.exp(-t / b)))
        return max(-1.0, min(1.0, x))


STYLE = Style(
    name="ambient",
    about="slow, warm, wide: soft pads, bells and a drone in a big room, open chords, swells of minutes",
    palette=Palette(
        waves={"melody": "sine", "bass": "triangle"},
        gains_db={"pulse": -12.0, "bass": -10.0, "harmony": -7.0, "melody": 0.0, "texture": -6.0},   # bass -10: a drone (Ben, 5 Dec: "almost deafening")
        activity={"bass": 0.2, "melody": 0.3, "texture": 0.25},
        length={"bass": 3.0, "melody": 3.0, "texture": 3.0},
        voices={
            "bass": {"voice": "pad", "wave": "sine", "copies": 1, "attack_ms": 2500.0, "release_ms": 3500.0,
                     "min_ms": 8000.0, "stretch": 2.0, "gain": 0.7},
            "harmony": {"voice": "pad", "wave": "saw", "copies": 3, "detune_cents": 9.0, "attack_ms": 2500.0,
                        "release_ms": 4000.0, "min_ms": 7000.0, "stretch": 2.0, "bright": 0.3, "gain": 0.6},
            "melody": {"voice": "bell", "min_ms": 4000.0, "decay_ms": 1500.0, "gain": 0.7},
            # texture (5 Dec, granular): its noise plays reversed grain clouds on a chord tone, one at a
            # time, swelling into their end (dsp/granular.py); its clicks and trains, softened
            "texture": {"voice": "granular", "on": ("noise", "click", "train"), "reverse": True,
                        "grain_ms": 140.0, "density_hz": 24.0, "shimmer": 0.3, "min_ms": 7000.0,
                        "stretch": 3.0, "gap": 0.75, "gain": 1.2},
        }),
    harmony=Harmony(chord_s=16.0,   # was 125; 16 gives a change every ~30 s at ambient's scores (~0.5): a 60 s clip heard one chord ("boring", Ben, 5 Dec)
                    colours={"major": "maj7", "minor": "m9", "sus4": "sus2", "seventh": "add9",
                             "minor7": "m9", "add9": "add9"},
                    weights={"fit": 2.0, "motion": 1.5, "figures": 0.5, "pulse": 0.25}),
    rhythm=Rhythm(bpm=(60.0, 80.0), start_bpm=70.0, busy=(1.5, 5.0), pulse="silent"),   # a soundscape, not a song (Ben, 5 Dec): the clock keeps time, unheard
    arc=Swell(depth=0.6, bright=0.3,
              # the build-up (5 Dec, after Eli Fieldsteel's live set): the drone and the detail open
              # ("too quiet at first", Ben), then the pad and last the melody, each fading in over
              # ~10 s; full by ~31 s
              enter={"texture": 0, "bass": 0, "harmony": 3, "melody": 6}, fade_bars=3),
    # echo then room (5 Dec, granular): an asymmetric echo (~320 / 480 ms at 70 bpm), no ping-pong,
    # half of it going on into the reverb
    space=Space(depth={"reverb_seconds": 8.0, "delay_beats": (0.373, 0.56), "delay_feedback": 0.55,
                       "delay_pingpong": False, "delay_to_reverb": 0.5,
                       "reverb_send": {"events": 0.6, "pulse": 0.6, "texture": 0.8},
                       "delay_send": {"events": 0.3, "pulse": 0.4, "texture": 0.4},
                       "delay_db": -3.0, "reverb_db": 0.0}),
    fit=fit,
)
