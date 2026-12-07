"""Dreaming Ears' vocabulary: every thing a dream can say, written so Describe-to-Sound can render it.

Seven facts about a sound (its floor, tones, high layer, events, room, grains, light). For each, a
pool of readings: one is what the source really had (picked by the source's own settings), the
others are mishearings. Each reading carries:

  text      a concrete sentence (materials, spaces, motion), {placeholders} filled from Ears' numbers
  donors / gains_db / settings   the /sound spec fragment that renders it (docs: .claude/commands/sound.md)
  away      1-3: how far it pushes from Ben's liked reference tracks (dark, still, warm, few onsets);
            hot dreams prefer the far ones
  expect    what Ears should hear if the render matches the words: (measure, "higher"|"lower"|"about"),
            compared with the source session (measures: brightness_hz, onsets_per_s, width, bass_share,
            noisiness)

Only ambient-world levers appear here, so every dream stays in sonic-bin's world and key.
"""
from __future__ import annotations

# The ambient world's ceiling (sonic_bin/styles/ambient.py). A ceiling setting replaces the whole record,
# so readings give only what they change and dream.py lays them over this.
CEILING = {"texture_hz": 800.0, "accent_hz": 1000.0, "shimmer": 0.3, "field_hz": 1200.0, "grain_ms": 250.0}

FACTS = ("floor", "tones", "high", "events", "room", "grains", "light")

BANK: dict[str, list[dict]] = {
    "floor": [
        {"id": "breathing_floor", "away": 0,
         "text": "Under everything sits a rumbling floor, {bass_pct}% of the energy below 250 Hz, swelling and "
                 "dipping about once a second like slow breathing heard through a wall."},
        {"id": "ship_engine", "away": 1, "donors": {"drone": "basalt"}, "settings": {"throb": None},
         "text": "The floor is a ship's engine two decks down: a steady iron hum with no breath in it at all."},
        {"id": "moth_lampshade", "away": 2, "settings": {"throb": {"rate_hz": 3.0, "depth": 0.8}},
         "text": "The floor flutters fast, three soft knocks a second, like a moth trapped inside a paper lampshade."},
        {"id": "no_floor", "away": 2, "gains_db": {"drone": -9.0}, "expect": [("bass_share", "lower")],
         "text": "There is no floor: the low end has drained out and the whole sound hangs from the ceiling on thin wires."},
        {"id": "organ_pedal", "away": 1, "donors": {"drone": "abyss"},
         "settings": {"throb": {"rate_hz": 0.15, "depth": 0.7}},
         "text": "The floor is a deep organ pedal held down with a brick, rising and sinking once every six or seven seconds."},
    ],
    "tones": [
        {"id": "stacked_beating", "away": 0,
         "text": "Above it, steady tones are stacked on one low note ({tones}), each slowly beating against itself."},
        {"id": "bowed_cables", "away": 1, "donors": {"drone": "abyss"}, "settings": {"mode": "aeolian"},
         "text": "The stacked tones are steel cables bowed under a motorway bridge, settling into a minor chord that sighs."},
        {"id": "lydian_brass", "away": 2, "settings": {"mode": "lydian"},
         "text": "The chord floats up a fourth and hangs there unresolved, like late sun on a dented brass bowl."},
        {"id": "one_pipe", "away": 2, "donors": {"drone": "nebula"}, "settings": {"stretch": []},
         "text": "There is only one tone: a single organ pipe sounding in a flooded church, nothing stacked on it."},
        {"id": "glass_harmonica", "away": 3, "donors": {"pad": "frost"}, "settings": {"mode": "dorian", "gains_db": {"pad": -4.0}},
         "expect": [("brightness_hz", "higher")],
         "text": "The tones are a glass harmonica, wet fingers circling the rims, bittersweet and a little out of reach."},
    ],
    "high": [
        {"id": "alien_transmission_from_space", "away": 0,
         "settings": {"bed": {"name": "alien_transmission_from_space", "level": 0.22}},
         "text": "High up, glassy chirps glide between 1 and 4 kHz, like birds heard through a shortwave radio."},
        {"id": "ice_breaks", "away": 2, "settings": {"bed": {"name": "ice_breaks", "level": 0.3}},
         "text": "High up, ice is cracking across a frozen lake, each crack running away into a long echo."},
        {"id": "waves_crashing_on_rocks", "away": 3,
         "settings": {"bed": {"name": "waves_crashing_on_rocks", "level": 0.4}, "ceiling": {"field_hz": 3000.0}},
         "text": "High up, waves break on rocks far below a cliff, a hiss and a long wash pulling back over stones."},
        {"id": "control_panel_beeps", "away": 3, "settings": {"bed": {"name": "control_panel_beeps", "level": 0.22}},
         "text": "High up, a control room is beeping behind a closed steel door, wet and muffled."},
        {"id": "corridor_room_tone", "away": 2, "settings": {"bed": {"name": "corridor_room_tone", "level": 0.35}},
         "text": "There are no birds, only a corridor's air conditioning: a dry grey hiss in an empty building."},
        {"id": "ice_cold_wind", "away": 2, "settings": {"bed": {"name": "ice_cold_wind", "level": 0.28}},
         "text": "A cold wind whistles through the struts of a radio mast on a bare hill."},
        {"id": "office", "away": 2, "settings": {"bed": {"name": "office", "level": 0.3}},
         "text": "Through the floor, an office after hours: a hum, a far keyboard, someone talking two rooms away."},
        {"id": "suburban", "away": 2, "settings": {"bed": {"name": "suburban", "level": 0.3}},
         "text": "A distant suburb seeps through the walls: a road, a garden, birds, somebody's afternoon."},
        {"id": "wave_swells", "away": 2, "settings": {"bed": {"name": "wave_swells", "level": 0.3}},
         "text": "Ocean swells roll in slowly, a soft roar that lifts and falls behind everything."},
    ],
    "events": [
        {"id": "far_thumps", "away": 0,
         "text": "Every few seconds a low thump lands ({onsets} in {seconds:.0f} s), thrown hard to the left or the right."},
        {"id": "mallet_crate", "away": 2, "donors": {"accents": "prism"}, "gains_db": {"accents": 3.0},
         "text": "Now and then a felt mallet knocks on a wooden crate, close and dry."},
        {"id": "dropped_coins", "away": 3, "gains_db": {"accents": 5.0},
         "settings": {"bell": {"attack_ms": 60.0, "top_hz": 3000.0, "db": -12.0}},
         "text": "A few small bells are struck hard and ring down a stone stairwell like dropped coins."},
        {"id": "reversed_breaths", "away": 1, "donors": {"accents": "lumen"},
         "text": "The thumps turn inside out: reversed swells that breathe in towards you instead of striking."},
        {"id": "dark_plucks", "away": 1, "donors": {"accents": "orbit"},
         "text": "One plucked string every few seconds, somewhere across a wide dark room."},
    ],
    "room": [
        {"id": "smeared_hall", "away": 0,
         "text": "The room is a wide, smeared hall (width {width:.2f}); even the bass spreads out of phase."},
        {"id": "tiled_bathroom", "away": 2, "settings": {"space": {"reverb_seconds": 3.0, "delay_feedback": 0.2}},
         "expect": [("width", "lower")],
         "text": "The room is small and tiled, a bathroom at night: everything close, dry and right in front of you."},
        {"id": "cistern", "away": 1, "settings": {"space": {"reverb_seconds": 20.0, "delay_feedback": 0.75}},
         "text": "The room is an enormous underground cistern: every sound comes back again and again long after it stops."},
        {"id": "water_tank", "away": 3,
         "settings": {"space": {"reverb_seconds": 4.0, "delay_beats": [0.12, 0.19], "delay_feedback": 0.7}},
         "text": "The room is the inside of a steel water tank: short metallic echoes that ring and flutter."},
    ],
    "grains": [                                     # textures with no recording of their own, so the high layer still plays
        {"id": "hearth", "away": 0, "donors": {"texture": "hearth"},
         "text": "A thin cloud of soft grains drifts under the tones, never quite settling."},
        {"id": "moth_wings", "away": 2, "donors": {"texture": "prism"},
         "text": "A swarm of moth wings brushes past the ear: fast, fine, glittering grains."},
        {"id": "frost_glints", "away": 2, "donors": {"texture": "frost"},
         "text": "Glints of frost are drawn backwards across a window pane, each one swelling and then gone."},
        {"id": "fog_rolls", "away": 1, "donors": {"texture": "nebula"},
         "text": "Slow reversed clouds roll in like fog over black water."},
        {"id": "wire_shimmer", "away": 2, "donors": {"texture": "lumen"},
         "text": "A wide shimmer of thin wire, like a fence humming in the wind, stretches from ear to ear."},
    ],
    "light": [
        {"id": "dark", "away": 0, "expect": [("brightness_hz", "about")],
         "text": "It is dark all the way through, the brightness sitting around {brightness:.0f} Hz."},
        {"id": "underwater", "away": 1, "gains_db": {"drone": 2.0},
         "settings": {"bright": -0.5, "ceiling": {"texture_hz": 400.0, "accent_hz": 500.0, "field_hz": 500.0, "shimmer": 0.1}},
         "expect": [("brightness_hz", "lower")],
         "text": "Everything is murky, as if heard from underwater through a ship's hull."},
        {"id": "lit_inside", "away": 2, "gains_db": {"drone": -4.0},
         "settings": {"bright": 0.4, "ceiling": {"texture_hz": 1600.0, "accent_hz": 2000.0, "field_hz": 3000.0, "shimmer": 0.5}},
         "expect": [("brightness_hz", "higher")],
         "text": "It is lit from inside, airy, the top end open like a window in winter."},
    ],
}

# How a temperature dreams: how many facts it mishears, which it must or must not touch.
TEMPERATURES = {
    0.1: {"name": "true-ish", "swap": 1, "only": ("events", "light", "room")},          # one small detail
    0.3: {"name": "nudged", "swap": 2, "keep": ("high",)},                              # one or two strange swaps
    0.5: {"name": "drifting", "swap": 4, "must": ("high", "grains"), "keep": ("light", "room")},  # new material, same mood
    0.7: {"name": "dreaming", "swap": 5},                                               # loosely related
    0.9: {"name": "lucid", "swap": 7, "new_seed": True},                                # barely connected
}


def atom(fact: str, atom_id: str) -> dict:
    for a in BANK[fact]:
        if a["id"] == atom_id:
            return a
    raise KeyError(f"no reading {atom_id!r} for {fact}")
