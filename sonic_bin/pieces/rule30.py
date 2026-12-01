"""rule30 — an elementary cellular automaton read as a score.

Every bar is one generation of Rule 30 (a ring of 64 cells, computed live). The 16 cells in
the middle are read across the bar, one per step: a live cell sounds, a dead
cell is silence. Every step position has its own sound, four families
interleaved across the bar (click, noise, sine, sub), four variants each, so
the same cell always sounds the same and the automaton's structure is audible
as timbre.

Seed 1 starts from a single live cell (the classic triangle); other seeds
start from a random sparse row.
"""
import numpy as np

from sonic_bin.generators import numeric

# ---- tweakable parameters -------------------------------------------------
BPM = 116
SEED = 1
RULE = 30                     # try 90 (Sierpinski), 110, 45, 73 ...
WIDTH = 64                    # cells in the ring (wraps around)
WINDOW_OFFSET = 0             # shift which 16 cells are heard (0 = centred)
RANDOM_DENSITY = 0.2          # live-cell density of the starting row for seeds other than 1

CLICK_PANS = [-1.0, -0.33, 0.33, 1.0]      # position 0, 4, 8, 12
CLICK_LEVEL = 0.45
CLICK_STEREO_OFFSET = 12                     # samples the right channel lags (stereo precision)
NOISE_LENGTHS_MS = [1, 2, 4, 8]             # positions 1, 5, 9, 13
NOISE_LEVEL = 0.22
SINE_HZ = [2400, 3600, 5400, 8100]          # positions 2, 6, 10, 14 (ratio 3:2 ladder)
SINE_LEVEL = 0.13
SINE_LENGTH_MS = 25
SUB_HZ = [36, 41, 47, 54]                   # positions 3, 7, 11, 15
SUB_LEVEL = 0.32
SUB_LENGTH_MS = 110
EMPTY_BAR_CUT = True          # a generation with no live cells in the window = a hard silence cut
# ---------------------------------------------------------------------------

NAME = "rule30"
STEPS_PER_BAR = 16
LAYERS = ["clicks", "noise", "sine", "sub"]
ANALYSE_SECONDS = 40


def setup(p):
    init = None
    if p.seed != SEED:
        init = (p.rng.random(WIDTH) < RANDOM_DENSITY).astype(np.uint8)
    p.state.cells = numeric.automaton(RULE, WIDTH, 1, init)[0]
    p.state.started = False
    c = WIDTH // 2 - 8 + WINDOW_OFFSET
    p.state.idx = (np.arange(16) + c) % WIDTH
    p.state.row = ""


def window(p):
    """Cells heard this bar. The automaton advances one generation per bar played
    (after a live edit it starts again from its first row)."""
    st = p.state
    if st.started:
        st.cells = numeric.automaton(RULE, WIDTH, 2, st.cells)[1]
    st.started = True
    return numeric.row_bits(st.cells[st.idx])


def step(p):
    i = p.step_in_bar
    if i == 0:
        p.state.row = window(p)
        p.bits(p.state.row)
        if EMPTY_BAR_CUT and "1" not in p.state.row:
            p.cut(steps=16)
    if p.state.row[i] != "1":
        return
    family, variant = i % 4, i // 4
    if family == 0:
        p.click("clicks", CLICK_LEVEL, pan=CLICK_PANS[variant], offset=CLICK_STEREO_OFFSET * (variant - 1))
    elif family == 1:
        p.noise("noise", ms=NOISE_LENGTHS_MS[variant], amp=NOISE_LEVEL, pan=CLICK_PANS[3 - variant])
    elif family == 2:
        p.blip("sine", SINE_HZ[variant], ms=SINE_LENGTH_MS, amp=SINE_LEVEL)
    else:
        p.blip("sub", SUB_HZ[variant], ms=SUB_LENGTH_MS, amp=SUB_LEVEL, ramp=p.ms(3))


EXPECT = {
    "sine": {"peaks_hz": SINE_HZ[:2]},      # the window's early generations reach the inner positions first
}
