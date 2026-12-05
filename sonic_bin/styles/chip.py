"""chip: catchy figures over four on the floor, square bass bouncing octaves, pulse-wave melody.
The four-node style (4 Dec: "sounds the best")."""
from .base import Arc, Harmony, Palette, Rhythm, Space, Style

MIN_DENSITY = 1.0          # pitched parts need this many notes a second (at 120 bpm) ...
MAX_SUSTAIN = 0.8          # ... and must not only hold; textures must be shorter than this


def fit(role: str, m: dict) -> bool:
    """Which organisms' parts play in chip (nodes/styles.py measures them)."""
    if role == "harmony":
        return True
    if role in ("bass", "melody"):
        return m["density"] >= MIN_DENSITY and m["sustain"] < MAX_SUSTAIN
    return m["sustain"] < MAX_SUSTAIN

STYLE = Style(
    name="chip",
    about="catchy figures, clear chord fit, four on the floor",
    palette=Palette(waves={"melody": "pulse", "bass": "square"}, bounce=True,
                    gains_db={"harmony": -4.0, "texture": -3.0},
                    activity={"melody": 1.3, "texture": 0.7},
                    length={"melody": 0.7, "bass": 0.8}),
    harmony=Harmony(chord_s=120.0, weights={"fit": 1.5, "motion": 0.5, "figures": 2.0, "pulse": 1.0}),
    rhythm=Rhythm(bpm=(120.0, 160.0), start_bpm=140.0, busy=(10.0, 20.0), pulse="four"),
    arc=Arc(),            # none: the ecosystem alone
    space=Space(),        # phase 8's space as configured
    fit=fit,
)
