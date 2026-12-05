"""idm: the organisms as they were bred, leaning on rhythm and figures."""
from .base import Arc, Harmony, Palette, Rhythm, Space, Style

STYLE = Style(
    name="idm",
    about="every organism as bred; rhythm and figures",
    palette=Palette(),
    harmony=Harmony(chord_s=None, weights={"fit": 1.0, "motion": 1.0, "figures": 1.5, "pulse": 1.5}),
    rhythm=Rhythm(bpm=(120.0, 170.0), start_bpm=None,
                  busy=(9.0, 16.0),    # 4 Dec, with 2-bar rests: 10 random groups, motion held neutral,
                                       # played 9-16 in the middle half of their bars
                  pulse="own"),
    arc=Arc(),
    space=Space(),
)
