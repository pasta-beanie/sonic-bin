"""organic_rain: close and earthy. A forest recording (rain, birds, a river) under everything, a
smaller warmer room (6 s, short echoes), the drone a little back; the chord drifts every 35-75 s.
The bed plays when the texture organism brings no recording of its own (media/externals/ must hold
the forest file; without it the world is simply drier)."""
from .base import Space, Style, Weather, room

STYLE = Style(
    name="organic_rain",
    about="close and earthy: a forest bed under it all, a warm 6 s room",
    gains_db={"drone": -2.0, "pad": -1.0, "texture": 0.0, "accents": -2.0},
    weather=Weather(swell_s=(120.0, 260.0), depth=0.5, chord_s=(35.0, 75.0)),
    space=Space(room(reverb_s=6.0, delay=(0.24, 0.36), feedback=0.4, to_reverb=0.4, hpf=200.0, wet=0.5)),
    bed={"name": "forest", "level": 0.22},
    enter={"drone": 0, "texture": 0, "pad": 2, "accents": 5},
    loudness=-15.0,       # no reference tracks yet: the general target (tools/safe_render)
)
