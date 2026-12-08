"""ambient: the one world (6 Dec evening, Ben: "Mix the four worlds together into one ambient world").

The old ambient world as Ben tuned it (the pad wash, the throb, the ceiling, the soft bell, -18.8
LUFS), with the best of the three it absorbed:

  deep space    a bigger, slower room: 12 s (was 9), longer echoes (0.45 / 0.7 s, was 0.32 / 0.48)
                feeding it more, the accents further back; swells every 3-7 minutes, chords held
                40-80 s
  dark void     the drone 1.5 dB forward, deeper swells (depth 0.7), the room high-passed at 200 Hz
  organic rain  the forest recording under textures that bring no recording of their own, under the
                world's 1.2 kHz field ceiling like a texture's own bed (as if through a wall)

No fixed mode any more (deep space forced lydian, dark void aeolian): the drone's own mode plays, so
both still come through the organisms. git tag before-merge-worlds keeps the four separate worlds.

Ears on the same minute (hearth's texture, which brings no recording, so the bed plays; seed 3):
the old ambient vs the merged one: brightness 172 -> 183 Hz, swell 0.70 -> 0.84 (loudness range 4.1
-> 6.2 LU), width 0.32 -> 0.46, 2 -> 4 % of the loudness at 2-5 kHz, sharpness 0.49 -> 0.55 acum
(Ben's "calm" stretches to ~0.53); the rumble floor and the throb untouched. The alien transmission
bed (deep space's, Ben's pick there) was brighter here: 346 Hz, 0.62 acum.

The history of the parts kept from the old ambient world:

The pad (goal loop iter15, Ben's pick by ear, 5 Dec): the saw pad organism is silent here (-60 dB:
Ben found its bright top "annoying to listen to"); in its place a Paulstretched wash of the pad's
voice on the drone's root, fifth and octave, an octave up, 90-1500 Hz (dsp/paulstretch.py), each
tone swaying slowly (0.3-1.5 times a second), centred and a little wide. 3.8 dB down since 6 Dec
(Ben: "drone is a bit too loud": the loud 147-294 Hz tones were this wash), level 0.22.

The pad is heard again (8 Dec, Ben, after a blind six-minute take against the world above: both
liked, this one "relaxing"; then "Keep the pad on" and "Take it to the Pi"): every pad plays in the
bowed resonator voice (pad_source: noise through tuned resonances, 1.5 s ring; a pad whose genome
brings its own [source] keeps it), 10 dB down, and the wash under it comes down from 0.22 to 0.13.
The saw voice he found annoying is not what plays: the pad's chords, brightness and width are its
own, the body is the world's. Organisms are judged this way too (fitness s4p), and the pad takes
votes like any other part. Back to the silent pad: -60.0, 0.22 and no pad_source.

The ceiling (6 Dec, after the live session: "way too high pitched"): a cloud's highest grain stays
under 800 Hz and an accent's note under 1 kHz, whatever the key; shimmer at most 0.3; any field
recording under 1.2 kHz (dark ambient's way with field recordings, docs/ambient-styles.md).
Grains at least 250 ms (6 Dec live session, Ben: "it's out of tune"): a cloud of 120 ms grains at random
phases smeared each note into side tones a few Hz away; 250 ms keeps the notes on the key. The gene stays free.

The throb (6 Dec, Ben's pick of three renders: "The 90% throb"): the drone swells and dips 0.9 times a
second, each dip to a tenth, like the drone in the liked edge_universe track (docs/liked-songs-dna.md).

The bell (5 Dec, Ben: "too sharp, dampen it quite a bit"): accents that strike a bell strike it
softly, rising over 200 ms, only its partials under 3 kHz, 18 dB down (Ben: "That's good").

Aimed at the profile of the reference tracks Ben likes (sonic_bin/styles/profiles/ambient.json):
dark and warm, almost no onsets, no beat, a big slow swell over the whole track. The drone and the
texture open, the pad comes in after 8 s, the accents after 28 s, each fading in over 16 s.
"""
from .base import Space, Style, Weather, room

STYLE = Style(
    name="ambient",
    about="warm, vast and low: drone, breathing wash, reversed clouds over a forest, a far bell; a 12 s room",
    gains_db={"drone": 1.5, "pad": -10.0, "texture": 2.0, "accents": -3.0},
    weather=Weather(swell_s=(180.0, 420.0), depth=0.7, chord_s=(40.0, 80.0)),
    space=Space(room(reverb_s=12.0, delay=(0.45, 0.7), feedback=0.55, to_reverb=0.6, hpf=200.0, wet=0.7,
                     accents_delay=0.6, accents_reverb=0.8)),
    bright=-0.15,
    stretch=({"with": "pad", "source": "pad", "octave": 1, "level": 0.13, "factor": 12, "window_s": 0.8, "spread": 0.15,
              "band": (90.0, 1500.0)},),
    pad_source={"family": "resonator", "ring_s": 1.5, "spacing": 1.0, "colour": 0.5, "air": 0.2},
    bed={"name": "forest", "level": 0.22},
    bell={"attack_ms": 200.0, "top_hz": 3000.0, "db": -18.0},
    throb={"rate_hz": 0.9, "depth": 0.9},
    ceiling={"texture_hz": 800.0, "accent_hz": 1000.0, "shimmer": 0.3, "field_hz": 1200.0, "grain_ms": 250.0},
    enter={"drone": 0, "texture": 0, "pad": 2, "accents": 7},
    fade_bars=4,
    loudness=-18.8,       # Ben's pick (goal loop iter16, 5 Dec)
)
