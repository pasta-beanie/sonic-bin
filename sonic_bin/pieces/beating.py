"""beating — sustained sine pairs a few hertz apart.

Two sines at 1000 and 1003 Hz are heard as one tone pulsing three times a
second. Three such pairs sound at once: middle (1000 + 3 Hz), high
(14000 + 7 Hz) and sub (40 + 0.5 Hz, one slow swell every two seconds).

Every 4 bars the middle pair flips between "split" (one sine in each ear, so
the beating happens inside your head) and "mono" (both sines in both ears, so
the beating is in the air). Every 8 bars a hard silence cut moves the pairs
to the next chord of an inharmonic series. A single click marks each bar.

Seed 1 starts the series at the beginning; other seeds start elsewhere in it.
"""
from sonic_bin.generators import spectral

# ---- tweakable parameters -------------------------------------------------
BPM = 60                      # 16 steps per bar -> 4 s bars
SEED = 1

MID_HZ = 1000.0
MID_BEAT_HZ = 3.0
MID_LEVEL = 0.12              # per sine
HIGH_HZ = 14000.0
HIGH_BEAT_HZ = 7.0
HIGH_LEVEL = 0.025
SUB_HZ = 40.0
SUB_BEAT_HZ = 0.5
SUB_LEVEL = 0.18

FLIP_EVERY_BARS = 4           # middle pair: split <-> mono
CHORD_EVERY_BARS = 8          # move to the next chord (after a silence cut)
CUT_STEPS = 4                 # length of that cut (4 steps = 1 s)
SERIES_STRETCH = 1.06         # inharmonic series the chords walk through
SERIES_LENGTH = 7

TICK_LEVEL = 0.35             # bar-line click
TONE_FADE_MS = 40             # fade on tone entries
# ---------------------------------------------------------------------------

NAME = "beating"
STEPS_PER_BAR = 16
LAYERS = ["mid", "high", "sub", "ticks"]
ANALYSE_SECONDS = 30          # stays in the first chord: spectral checks below apply


def setup(p):
    ratios = [f / 100.0 for f in spectral.inharmonic(100.0, SERIES_LENGTH, SERIES_STRETCH)]
    start = 0 if p.seed == SEED else int(p.rng.integers(SERIES_LENGTH))
    p.state.ratios = ratios[start:] + ratios[:start]
    p.state.chord = -1


def set_chord(p, k):
    r = p.state.ratios[k % len(p.state.ratios)]
    fold = lambda f: spectral.fold(f, 600, 1600)
    mid = fold(MID_HZ * r)
    high = spectral.fold(HIGH_HZ * r, 9000, 15500)
    sub = spectral.fold(SUB_HZ * r, 34, 60)
    fade = p.ms(TONE_FADE_MS)
    for layer, f, beat, level in (("mid", mid, MID_BEAT_HZ, MID_LEVEL), ("high", high, HIGH_BEAT_HZ, HIGH_LEVEL),
                                  ("sub", sub, SUB_BEAT_HZ, SUB_LEVEL)):
        a, b = spectral.beating_pair(f, beat)
        p.tone(layer, hz=a, amp=level, voice=0, ramp=fade, pan=-1 if layer == "mid" else 0)
        p.tone(layer, hz=b, amp=level, voice=1, ramp=fade, pan=1 if layer == "mid" else 0)


def step(p):
    i, bar = p.step_in_bar, p.bar
    if i != 0:
        return
    p.click("ticks", TICK_LEVEL, pan=-1 if bar % 2 else 1)
    k = bar // CHORD_EVERY_BARS
    if k != p.state.chord:
        if p.state.chord >= 0:
            p.cut(steps=CUT_STEPS)              # hard silence, then the new chord
        p.state.chord = k
        set_chord(p, k)
    split = (bar // FLIP_EVERY_BARS) % 2 == 0
    p.tone("mid", pan=-1 if split else 0, voice=0)
    p.tone("mid", pan=1 if split else 0, voice=1)
    p.bits(("10" if split else "11") + format(k % 8, "03b"))


EXPECT = {
    "mid": {"peaks_hz": [MID_HZ], "beat_hz": (MID_HZ, MID_BEAT_HZ)},
    "high": {"peaks_hz": [HIGH_HZ], "beat_hz": (HIGH_HZ, HIGH_BEAT_HZ)},
    "sub": {"peaks_hz": [SUB_HZ], "beat_hz": (SUB_HZ, SUB_BEAT_HZ)},
}
