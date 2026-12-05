"""ambient: the home world. Warm and wide: a soft drone, a slowly breathing pad, reversed clouds
and now and then a bell, in a 9 s room with an asymmetric echo feeding it.

Aimed at the profile of two reference tracks Ben likes (sonic_bin/styles/profiles/ambient.json):
dark and warm (median brightness ~265 Hz), almost no onsets, no beat, a swell of ~13 LU over the
whole track. The weather swells every 2-7 minutes; the chord drifts every 30-70 s. The drone and the
texture open, the pad comes in after 8 s, the accents after 24 s, each fading in over 12 s.
"""
from .base import Space, Style, Weather, room

STYLE = Style(
    name="ambient",
    about="warm and wide: drone, breathing pad, reversed clouds, a bell now and then; a 9 s room",
    gains_db={"drone": -2.0, "pad": 3.0, "texture": 0.0, "accents": -2.0},
    weather=Weather(swell_s=(150.0, 330.0), depth=0.6, chord_s=(30.0, 70.0)),
    space=Space(room(reverb_s=9.0, delay=(0.32, 0.48), feedback=0.5, to_reverb=0.5, hpf=220.0, wet=0.6)),
    enter={"drone": 0, "texture": 0, "pad": 2, "accents": 6},
    fade_bars=3,
)
