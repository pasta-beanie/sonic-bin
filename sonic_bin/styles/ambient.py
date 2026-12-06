"""ambient: the home world. Warm and wide: a soft drone, a dark pad wash, reversed clouds and now
and then a bell, in a 9 s room with an asymmetric echo feeding it.

The pad (goal loop iter15, Ben's pick by ear, 5 Dec): the saw pad organism is silent here (-60 dB:
Ben found its bright top "annoying to listen to"); in its place a Paulstretched wash of the pad's
voice on the drone's root, fifth and octave, an octave up, 90-1500 Hz (dsp/paulstretch.py), each
tone swaying slowly (0.3-1.5 times a second), centred and a little wide.

The wash 3.8 dB down (6 Dec, Ben at 23:30: "drone is a bit too loud, I want a low pass on it"): the loud
tones he heard (the drone's root, fifth and octave an octave up, 147-294 Hz) were this wash, not the drone
(a render without the wash loses them, one without the drone keeps them); a low-pass on the drone changed
nothing. Level 0.34 -> 0.22: the midrange 13 % -> 9 % of the energy. renders/night/c2_w_oct0.wav keeps
the alternative (the wash an octave down) for Ben's ear.

The ceiling (6 Dec, after the live session: "way too high pitched", five times about the texture): a
cloud's highest grain stays under 800 Hz and an accent's note under 1 kHz, whatever the key (their pitch
follows the root, so the same organism was lovely on 37 Hz and unlistenable on 65 Hz); shimmer at most
0.3; plucks and swells at the soft bell's level. The worst moment of the night went from 17 % of its
loudness at 2-5 kHz to 1 %; the saved dorian moment from 6.9 % to 6.0 % (docs/ambient-styles.md).

The field bed under 1.2 kHz (6 Dec night): after the ceiling, the brightest textures left were the ones
with a field recording (suburban, office) up to 3.5 kHz: alone, 10 % of their loudness at 2-5 kHz and
0.76 acum. Under 1.2 kHz the recording stays, as if heard through a wall: 1.3 % and 0.61 acum (dark
ambient's way with field recordings, docs/ambient-styles.md).

The throb (6 Dec, Ben's pick of three renders: "The 90% throb"): the drone swells and dips 0.9 times a
second, each dip to a tenth, like the drone in the liked edge_universe track (docs/liked-songs-dna.md).
Ears on the same minute: the drone's band swings 18.5 dB a throb (0.5 before), the whole mix 4.7 dB
(3.1); the rumble floor under it is untouched; beat 0.01, calm 1.00, ease 1.00.

The bell (5 Dec, Ben: "too sharp, dampen it quite a bit"): accents that strike a bell strike it
softly here, rising over 200 ms, only its partials under 3 kHz, 18 dB down (iter19: at -6 its note
still sat 13-17 dB over the mix; now 4-7 dB, Ben: "That's good").

Aimed at the profile of two reference tracks Ben likes (sonic_bin/styles/profiles/ambient.json):
dark and warm (median brightness ~265 Hz), almost no onsets, no beat, a swell of ~13 LU over the
whole track. The weather swells every 2-7 minutes; the chord drifts every 30-70 s. The drone and the
texture open, the pad comes in after 8 s, the accents after 24 s, each fading in over 12 s.
"""
from .base import Space, Style, Weather, room

STYLE = Style(
    name="ambient",
    about="warm and wide: drone, breathing pad, reversed clouds, a bell now and then; a 9 s room",
    gains_db={"drone": 0.0, "pad": -60.0, "texture": 2.0, "accents": -2.0},
    weather=Weather(swell_s=(150.0, 330.0), depth=0.6, chord_s=(30.0, 70.0)),
    space=Space(room(reverb_s=9.0, delay=(0.32, 0.48), feedback=0.5, to_reverb=0.5, hpf=220.0, wet=0.6)),
    stretch=({"with": "pad", "source": "pad", "octave": 1, "level": 0.22, "factor": 12, "window_s": 0.8, "spread": 0.15,
              "band": (90.0, 1500.0)},),
    bell={"attack_ms": 200.0, "top_hz": 3000.0, "db": -18.0},
    throb={"rate_hz": 0.9, "depth": 0.9},
    ceiling={"texture_hz": 800.0, "accent_hz": 1000.0, "shimmer": 0.3, "field_hz": 1200.0},
    enter={"drone": 0, "texture": 0, "pad": 2, "accents": 6},
    fade_bars=3,
    loudness=-18.8,       # Ben's pick (goal loop iter16, 5 Dec), fixed here 6 Dec: a third reference had moved it to -16.17
)
