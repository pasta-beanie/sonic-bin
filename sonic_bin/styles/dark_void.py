"""dark_void: low and heavy. Aeolian whatever the drone brings, the drone forward, the pad much
darker, the accents nearly gone, a 12 s room high-passed at 180 Hz, deep slow weather."""
from .base import Space, Style, Weather, room

STYLE = Style(
    name="dark_void",
    about="low and heavy: aeolian, drone forward, dark pad, 12 s room, deep slow swells",
    gains_db={"drone": 3.0, "pad": -1.0, "texture": -1.0, "accents": -6.0},
    weather=Weather(swell_s=(200.0, 420.0), depth=0.8, chord_s=(45.0, 90.0)),
    space=Space(room(reverb_s=12.0, delay=(0.45, 0.7), feedback=0.5, to_reverb=0.6, hpf=180.0, wet=0.7)),
    mode="aeolian",
    bright=-0.25,
    enter={"drone": 0, "texture": 0, "pad": 2, "accents": 8},
    fade_bars=4,
    loudness=-15.0,       # no reference tracks yet: the general target (tools/safe_render)
)
