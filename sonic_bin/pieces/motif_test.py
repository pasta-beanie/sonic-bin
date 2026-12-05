"""motif_test — six test clips for Ears' motif report (sonic_bin/ears/motifs.py).

Eight bars at 120 bpm, the same patches throughout. A melody motif M1 (four notes: up a step,
up a step, down a step), a bass on beats 1 and 3, and a texture. Which clip plays is set by the
environment variable SONICBIN_MOTIF_CLIP (A to F; default A):

  A  literal     M1 eight times, unchanged; clicks underneath throughout
  B  developed   M1 returns with a changed ending in bars 5 and 7 (the last note goes up a
                 fourth instead of down a step); the texture changes from clicks to noise at bar 5
  C  sweep       clip A, getting brighter: melody and bass gain harmonics bar by bar (2 -> 40)
  D  buried      clip B's melody 20 dB quieter, under continuous noise: the engine plays the
                 changed endings, but they should not be audible
  E  varied      M1 comes back the way organisms repeat: a note added (bars 2 and 6), dropped
                 (bar 3), moved (bar 4) or changed in pitch (bar 7); bars 5 and 8 literal
  F  no motif    a different random melody every bar (seeded): nothing should count as a return

CLIP_EXPECT lists what each clip plays, so the report can be scored against it
(python -m sonic_bin.tools.motif_test).
"""
import os

BPM = 120
STEPS_PER_BAR = 16
SEED = 1
NAME = "motif_test"
LAYERS = ["mel", "bass", "tex", "tex2"]
METER_LAYERS = True      # each layer rendered on its own before the master (as in the four-node mode): Ears gets stems

CLIP = os.environ.get("SONICBIN_MOTIF_CLIP", "A").upper()
BARS = 8
ROOT_HZ = 440.0
MOTIF = [(0, 0), (2, 2), (4, 4), (8, 2)]          # (step in the bar, semitones above the root)
CHANGED = [(0, 0), (2, 2), (4, 4), (8, 9)]        # same opening, the last note up a fourth
CHANGED_BARS = (4, 6) if CLIP in ("B", "D") else ()   # bars 5 and 7, counted from 0
VARIED = {1: MOTIF + [(12, 0)],                   # clip E, by bar counted from 0: a note added
          2: [x for x in MOTIF if x[0] != 2],     # one dropped
          3: MOTIF[:3] + [(10, 2)],               # the last one moved
          5: MOTIF + [(14, 4)],                   # another added
          6: [(0, 0), (2, 5), (4, 4), (8, 2)]}    # the second one changed in pitch


def _random_bars(seed: int = 7):
    """Clip F: a new random melody every bar (4-6 notes, on the major scale)."""
    import numpy as np
    rng = np.random.default_rng(seed)
    scale = [0, 2, 4, 5, 7, 9, 11, 12]
    out = []
    for _ in range(BARS):
        steps = sorted(rng.choice(16, size=int(rng.integers(4, 7)), replace=False).tolist())
        out.append([(s, int(rng.choice(scale))) for s in steps])
    return out


RANDOM = _random_bars() if CLIP == "F" else []
MEL_LEVEL = 0.03 if CLIP == "D" else 0.3
NOTE_STEPS = 2

CLIP_EXPECT = {
    "A": {"changed": [], "varied": [], "texture_change": None, "timbre_only": False, "audible": True},
    "B": {"changed": [5, 7], "varied": [], "texture_change": 5, "timbre_only": False, "audible": True},
    "C": {"changed": [], "varied": [], "texture_change": None, "timbre_only": True, "audible": True},
    "D": {"changed": [5, 7], "varied": [], "texture_change": None, "timbre_only": False, "audible": False},
    "E": {"changed": [], "varied": [2, 3, 4, 6, 7], "texture_change": None, "timbre_only": False, "audible": True},
    "F": {"changed": [], "varied": [], "texture_change": None, "timbre_only": False, "audible": True},
}


def _partials(p) -> int:
    if CLIP != "C":
        return 8
    return int(round(2 + 38 * min(1.0, p.bar / (BARS - 1))))


def step(p):
    if p.bar >= BARS:
        return
    i = p.step_in_bar
    if CLIP == "F":
        figure = RANDOM[p.bar]
    elif CLIP == "E":
        figure = VARIED.get(p.bar, MOTIF)
    else:
        figure = CHANGED if p.bar in CHANGED_BARS else MOTIF
    for s, semis in figure:
        if s == i:
            p.chip("mel", ROOT_HZ * 2 ** (semis / 12), steps=NOTE_STEPS, amp=MEL_LEVEL, wave="pulse", duty=0.25,
                   partials=_partials(p), decay_ms=400)
    if i in (0, 8):
        p.chip("bass", 110.0, steps=4, amp=0.3, wave="square", partials=_partials(p), decay_ms=600)
    if CLIP == "D":
        if i % 2 == 0:
            p.noise("tex2", steps=2, amp=0.35)
    elif CLIP == "B" and p.bar >= 4:
        if i % 2 == 1:
            p.noise("tex2", ms=60, amp=0.25)
    elif i % 2 == 0:
        p.click("tex", amp=0.6)
