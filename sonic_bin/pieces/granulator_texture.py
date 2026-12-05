"""granulator_texture — a reversed granular cloud (5 Dec), after an Ableton Granulator patch.

Two clouds of short grains of a bell-like tone, F#4 and G4 a semitone apart, each played
backwards so it swells up into its end instead of dying away, overlapping every few bars:
  cloud_a   F#4 (369.99 Hz), 130 ms grains, 30 a second
  cloud_b   G4 (392.00 Hz), 150 ms grains, 24 a second, at 0.8x the level
The grains read through the source at unison, a fifth and an octave and spread across the
stereo field; a high shimmer (the cloud plus its 2.5 kHz high-pass) adds air. With the room on
(offline depth=True, or live), the cloud goes through an asymmetric echo (320 ms left, 480 ms
right, no ping-pong) and then into a long reverb (9 s), echo and room in series.
"""

# ---- tweakable parameters -------------------------------------------------
BPM = 60                  # 16 steps per bar -> one bar = 4 s
SEED = 1

FREQ_A = 369.99           # F#4
FREQ_B = 392.00           # G4
LEVEL_A = 0.6
LEVEL_B = 0.48            # 0.8x cloud A
CLOUD_MS = 8000           # each cloud lasts 8 s (two bars)
GRAIN_A_MS = 130
DENSITY_A_HZ = 30
GRAIN_B_MS = 150
DENSITY_B_HZ = 24
SHIMMER = 0.6             # the 2.5 kHz shimmer's level (0: none)
EVERY_BARS = 3            # a new pair of clouds every 3 bars: 12 s, so the swell and its tail breathe

ECHO_MS = (320, 480)      # left, right
ECHO_FEEDBACK = 0.55
ECHO_TO_REVERB = 0.7      # how much of the echo goes on into the reverb
REVERB_SECONDS = 9.0
# ---------------------------------------------------------------------------

NAME = "granulator_texture"
STEPS_PER_BAR = 16
LAYERS = ["cloud_a", "cloud_b"]


def _space(p):
    beat_ms = 60000.0 / BPM
    p._engine.depth.set_space({
        "delay_beats": (ECHO_MS[0] / beat_ms, ECHO_MS[1] / beat_ms),
        "delay_feedback": ECHO_FEEDBACK, "delay_pingpong": False, "delay_to_reverb": ECHO_TO_REVERB,
        "reverb_seconds": REVERB_SECONDS,
        "delay_send": {"events": 0.45}, "reverb_send": {"events": 0.7},
    })
    p._engine.depth.on_step(p.now, 0, p._engine.transport)     # the echo times now, not from the next bar


def step(p):
    if p.step_in_bar != 0:
        return
    if p.bar == 0 and getattr(p._engine, "depth", None) is not None:
        _space(p)
    if p.bar % EVERY_BARS == 0:
        p.granular("cloud_a", FREQ_A, ms=CLOUD_MS, amp=LEVEL_A, grain_ms=GRAIN_A_MS, density_hz=DENSITY_A_HZ,
                   shimmer=SHIMMER)
        p.granular("cloud_b", FREQ_B, ms=CLOUD_MS, amp=LEVEL_B, grain_ms=GRAIN_B_MS, density_hz=DENSITY_B_HZ,
                   shimmer=SHIMMER)
