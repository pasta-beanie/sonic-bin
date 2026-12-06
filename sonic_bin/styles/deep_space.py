"""deep_space: vast and slow. Lydian whatever the drone brings, long echoes (0.6 / 0.9 s) into a
14 s room, the pad a little darker, the clouds forward, the accents far away; the weather turns
over 4-8 minutes and the chord holds 50-90 s.

The bed (6 Dec, Ben's pick of four 60 s renders: "alien transmission for the bed"): Epidemic Sound's
Alien Transmission From Space (sonic_bin/samples/incoming/long, the Pi's media/externals) under a
texture that brings no recording of its own. Ears with it on moss: the brightest of the four tried
(402 Hz), its warbling at 0.4-3 kHz, mid 39 % of the energy (forest 20 %)."""
from .base import Space, Style, Weather, room

STYLE = Style(
    name="deep_space",
    about="vast and slow: lydian, 14 s room, long echoes, clouds forward, accents far away",
    gains_db={"drone": -1.0, "pad": 0.0, "texture": 2.0, "accents": -4.0},
    weather=Weather(swell_s=(240.0, 480.0), depth=0.7, chord_s=(50.0, 90.0)),
    space=Space(room(reverb_s=14.0, delay=(0.6, 0.9), feedback=0.55, to_reverb=0.7, hpf=240.0, wet=0.8,
                     accents_delay=0.7, accents_reverb=0.9)),
    mode="lydian",
    bright=-0.1,
    enter={"drone": 0, "texture": 0, "pad": 3, "accents": 8},
    bed={"name": "alien_transmission_from_space", "level": 0.22},
    fade_bars=4,
    loudness=-15.0,       # no reference tracks yet: the general target (tools/safe_render)
)
