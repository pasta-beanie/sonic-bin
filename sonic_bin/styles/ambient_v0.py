"""ambient_v0: the first ambient block (3 Dec), slow and sparse on the organisms' own voices.
Kept as it was, for comparison with ambient (5 Dec); not in styles_on."""
from .base import Arc, Harmony, Palette, Rhythm, Space, Style

MAX_DENSITY = {"bass": 3.0, "melody": 4.0, "texture": 6.0}   # notes a second (open, IDEAS 40) ...
SUSTAIN = 0.5                                                # ... unless it sounds this share of the time


def fit(role: str, m: dict) -> bool:
    """Ambient leaves out parts that are dense and short."""
    return role == "harmony" or m["sustain"] >= SUSTAIN or m["density"] <= MAX_DENSITY.get(role, 4.0)

STYLE = Style(
    name="ambient_v0",
    about="the 3 Dec ambient block: slow, sparse, the organisms' own voices",
    palette=Palette(waves={"melody": "sine", "bass": "triangle"},
                    gains_db={"pulse": -10.0, "harmony": 3.0, "texture": -4.0},
                    activity={"bass": 0.5, "melody": 0.45, "texture": 0.3},
                    length={"bass": 3.0, "melody": 4.0, "texture": 2.0}),
    harmony=Harmony(chord_s=480.0, weights={"fit": 2.0, "motion": 1.5, "figures": 0.5, "pulse": 0.25}),
    rhythm=Rhythm(bpm=(60.0, 84.0), start_bpm=72.0, busy=(2.0, 6.0), pulse="heartbeat"),
    arc=Arc(),
    space=Space(),
    fit=fit,
    hidden=True,
)
