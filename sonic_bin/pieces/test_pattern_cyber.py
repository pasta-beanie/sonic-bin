"""test_pattern_cyber: test_pattern, listening to itself.

The same 16-step loop (tones on the beats, alternating clicks, 1-8 ms noise),
but sonic-bin now listens to its own output and steers it toward two targets:

  density     wants 0.58 (sparser than test_pattern's 0.73): it thins the
              clicks out by lowering their step probability
  brightness  wants 0.70 (darker than 0.83): it lengthens the tones, so
              more of the sound sits below 2 kHz

Corrections are slow gestures (seconds, not snaps). Every so often a
disturbance (a noise burst, a register jump, a forced silence, a nudge to a
parameter) knocks it off balance and you hear it find its way back. If a
regulator can't get its sensor back in range within 25 s, it is rewired at
random (Ashby's ultrastability) and tries again.
"""

# ---- tweakable parameters -------------------------------------------------
BPM = 120
SEED = 1
SINE_HZ = 1000
ACCENT_HZ = 2000
SINE_LEVEL = 0.25
CLICK_LEVEL = 0.8
CLICK_OTHER_LEVEL = 0.5
NOISE_PATTERN = "0010001000100010"
NOISE_LEVEL = 0.3

# ---- cybernetics: what it listens for and what it may move ----------------
COUPLING = [                      # Phase 7: the TouchDesigner picture shifts these targets
    "motion -> density, gain 0.6, smoothing 2s",
    "brightness -> brightness, gain 0.5, smoothing 3s",
]
TARGETS = {                       # sensor: (target, tolerance band +/-)
    "density": (0.58, 0.04),
    "brightness": (0.70, 0.04),
}
EFFECTORS = {                     # name: (default, minimum, maximum, max change per second)
    "click_prob": (1.0, 0.1, 1.0, 0.12),
    "tone_ms": (30.0, 10.0, 250.0, 40.0),     # length of the tone blips
    "register": (0.0, -12.0, 12.0, 3.0),      # semitones for the tones
    "noise_ms": (4.0, 1.0, 32.0, 4.0),        # noise burst length
}
REGULATORS = [                    # sensor, effector, direction (+1: more effector = more sensor), kp, ki
    ("density", "click_prob", +1, 3.0, 0.4),
    ("brightness", "tone_ms", -1, 3.0, 0.4),
]
REWIRE_CANDIDATES = {             # what a step change may rewire a failing regulator to
    "density": ["click_prob", "noise_ms"],
    "brightness": ["tone_ms", "register", "noise_ms"],
}
ULTRASTABLE_AFTER_S = 25
DISTURBANCES_PER_MINUTE = 3
DISTURBANCE_KINDS = ("burst", "register", "silence", "kick")
# ---------------------------------------------------------------------------

NAME = "test_pattern_cyber"
STEPS_PER_BAR = 16
LAYERS = ["sine", "clicks", "noise"]
ANALYSE_SECONDS = 40


def fx(p, name):
    return p.fx.get(name, EFFECTORS[name][0])


def setup(p):
    p.state.burst = 0


def step(p):
    i = p.step_in_bar
    shift = 2 ** ((fx(p, "register") + p.disturbance.get("register", 0.0)) / 12)
    if i % 4 == 0:
        p.blip("sine", (ACCENT_HZ if i == 0 else SINE_HZ) * shift, ms=fx(p, "tone_ms"), amp=SINE_LEVEL)
    keep = i == 0 or p.rng.random() < fx(p, "click_prob")
    if keep:
        p.click("clicks", CLICK_LEVEL if i == 0 else CLICK_OTHER_LEVEL, pan=-1 if i % 2 == 0 else 1)
    if NOISE_PATTERN[i] == "1":
        p.noise("noise", ms=fx(p, "noise_ms"), amp=NOISE_LEVEL)
        p.state.burst += 1
    if i == 0:
        p.bits("".join("1" if (fx(p, "click_prob") > k / 16) else "0" for k in range(16)))


EXPECT = {"sine": {"peaks_hz": []}}
