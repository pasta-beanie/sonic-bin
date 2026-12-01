"""test_pattern — a calibration piece.

One bar of 16 steps, repeating:
  sine    pure tone blips on every beat: 2 kHz on the downbeat, 1 kHz on the others
  clicks  a single-sample click on every step, alternating hard left / hard right
  noise   white-noise bursts on the off-beats, exactly 1, 2, 4 and 8 ms long
"""

# ---- tweakable parameters -------------------------------------------------
BPM = 120                 # 16 steps per bar -> one step = 125 ms
SEED = 1

SINE_HZ = 1000            # tone on beats 2, 3, 4
ACCENT_HZ = 2000          # tone on the downbeat
SINE_LENGTH_MS = 30
SINE_LEVEL = 0.25

CLICK_PATTERN = "1111111111111111"   # one character per step: 1 = click
CLICK_LEVEL = 0.8                    # downbeat click level
CLICK_OTHER_LEVEL = 0.5              # all other clicks
CLICKS_ALTERNATE_PAN = True          # even steps hard left, odd steps hard right

NOISE_PATTERN = "0010001000100010"
NOISE_LENGTHS_MS = [1, 2, 4, 8]      # cycles through these on each burst
NOISE_LEVEL = 0.3
# ---------------------------------------------------------------------------

NAME = "test_pattern"
STEPS_PER_BAR = 16
LAYERS = ["sine", "clicks", "noise"]


def setup(p):
    p.state.burst = 0


def step(p):
    i = p.step_in_bar

    if i % 4 == 0:
        p.blip("sine", ACCENT_HZ if i == 0 else SINE_HZ, ms=SINE_LENGTH_MS, amp=SINE_LEVEL)

    if CLICK_PATTERN[i % len(CLICK_PATTERN)] == "1":
        pan = (-1 if i % 2 == 0 else 1) if CLICKS_ALTERNATE_PAN else 0
        p.click("clicks", amp=CLICK_LEVEL if i == 0 else CLICK_OTHER_LEVEL, pan=pan)

    if NOISE_PATTERN[i % len(NOISE_PATTERN)] == "1":
        length = NOISE_LENGTHS_MS[p.state.burst % len(NOISE_LENGTHS_MS)]
        p.noise("noise", ms=length, amp=NOISE_LEVEL)
        p.state.burst += 1

    if i == 0:
        p.bits(CLICK_PATTERN)


# What the self-verification expects to measure (used by tools/analyse.py).
EXPECT = {
    "sine": {"peaks_hz": [SINE_HZ, ACCENT_HZ]},
    "noise": {"lengths_ms": NOISE_LENGTHS_MS},
}
