"""homeostat: a self-correcting ambient / glitch texture.

A sustained chord in just intonation drifts slowly over a breathing sub. Sparse
clicks, noise grains and high air tones fall into a feedback delay. sonic-bin
listens to the result and keeps five things near their targets:
  density     how many events     -> event probability
  brightness  how bright          -> master filter cutoff
  loudness    how loud            -> how many chord tones sound
  silence     how much space       -> event probability again (pulling the other way)
  roughness   how dissonant        -> how much feedback the delay has
Density and silence pull the same lever in opposite directions, and the root keeps
drifting, so it never fully settles: it drifts, overshoots, corrects, and every so
often a disturbance (a burst, a register jump, a forced silence) knocks it over. A
regulator that can't recover within 20 s is rewired at random: those ruptures are
the moments to listen for.
"""
from sonic_bin.generators import spectral

# ---- tweakable parameters -------------------------------------------------
BPM = 72                       # 16 steps per bar: one step is about 0.2 s, a bar 3.3 s
SEED = 1
INTONATION = "just"            # "just" or "equal"
ROOT_HZ = 220.0
CHORD = [1, 5 / 4, 3 / 2, 15 / 8, 9 / 4]      # just ratios (major seventh + ninth); "equal" tempers them
BREATH_BARS = 2                # one breath of the chord every 2 bars (6.7 s)
DRIFT_CENTS_PER_BAR = 6        # slow random walk of the root
SUB_RATIO = 3 / 16             # sub = 41.25 Hz under a 220 Hz root
SUB_LEVEL = 0.07
CLICK_LEVEL = 0.35
GRAIN_LEVEL = 0.18
AIR_HZ = (8000, 12500)         # high sine blips
AIR_LEVEL = 0.06

# ---- cybernetics ------------------------------------------------------------
RUPTURE = "cut"                # each rewiring is heard: a short silence cut ("cut", "revoice", "throw", "none")
RUPTURE_STRENGTH = 0.4
COUPLING = [                   # Phase 7: the TouchDesigner picture shifts these targets (C toggles, [ ] coupling)
    "motion -> density, gain 0.6, smoothing 2s",
    "brightness -> brightness, gain 0.5, smoothing 3s",
    "edges -> roughness, gain 0.5, smoothing 3s",
]
TARGETS = {                    # sensor: (target, tolerance +/-)
    "density": (0.30, 0.06),
    "brightness": (0.40, 0.07),
    "loudness": (0.38, 0.06),
    "silence": (0.30, 0.12),
    "roughness": (0.25, 0.10),
}
EFFECTORS = {                  # name: (default, min, max, max change per second)
    "event_prob": (0.25, 0.02, 0.7, 0.04),       # chance of a click / grain / air tone per step
    "air_share": (0.3, 0.05, 0.8, 0.04),         # share of events that are high air tones
    "cutoff": (8000.0, 1200.0, 16000.0, 900.0),  # master lowpass
    "chord_level": (0.035, 0.01, 0.07, 0.004),   # per chord tone
    "chord_tones": (3.0, 1.0, 5.0, 0.2),
    "breath_rest": (0.35, 0.05, 0.75, 0.03),     # share of each breath the chord is silent
    "delay_feedback": (0.45, 0.1, 0.8, 0.04),
    "delay_mix": (0.35, 0.1, 0.6, 0.03),
    "delay_time": (0.42, 0.21, 0.84, 0.01),
    "grain_ms": (6.0, 1.0, 40.0, 3.0),
}
REGULATORS = [                 # sensor, effector, direction, kp, ki
    ("density", "event_prob", +1, 1.6, 0.15),
    ("brightness", "air_share", +1, 1.4, 0.12),
    ("loudness", "chord_level", +1, 1.4, 0.12),
    ("silence", "breath_rest", +1, 1.0, 0.08),
    ("roughness", "chord_tones", +1, 1.0, 0.08),
]
REWIRE_CANDIDATES = {
    "density": ["event_prob", "grain_ms", "delay_feedback"],
    "brightness": ["air_share", "cutoff", "grain_ms"],
    "loudness": ["chord_level", "delay_mix", "chord_tones"],
    "silence": ["breath_rest", "event_prob", "delay_mix"],
    "roughness": ["chord_tones", "delay_feedback", "delay_time"],
}
SENSOR_SMOOTHING_S = {"loudness": 6.0, "silence": 6.0, "brightness": 3.0, "density": 3.0}   # judged over ~1 breath
ULTRASTABLE_AFTER_S = 25
DISTURBANCES_PER_MINUTE = 2.5
DISTURBANCE_KINDS = ("burst", "register", "silence", "kick")
# ---------------------------------------------------------------------------

NAME = "homeostat"
STEPS_PER_BAR = 16
LAYERS = ["chord", "sub", "clicks", "grains", "air"]
NOISE_BANDS = [(1500, 7000)]
ANALYSE_SECONDS = 120


def fx(p, name):
    return p.fx.get(name, EFFECTORS[name][0])


def ratios():
    if INTONATION == "equal":
        import math
        return [2 ** (round(12 * math.log2(r)) / 12) for r in CHORD]
    return list(CHORD)


def setup(p):
    p.state.cents = 0.0
    p.state.side = 1


def breathe(p):
    """One breath: the chord swells in, holds, and fades, then rests for breath_rest of the cycle."""
    cycle = p.steps(16 * BREATH_BARS)
    rest = fx(p, "breath_rest")
    sound = int(cycle * (1 - rest))
    rise = min(p.ms(2500), sound // 3)
    fall = min(p.ms(3000), sound // 2)
    root = ROOT_HZ * 2 ** (p.state.cents / 1200)
    n = int(round(fx(p, "chord_tones")))
    lvl = fx(p, "chord_level")
    for v, r in enumerate(ratios()):
        pan = -0.7 + 1.4 * v / max(1, len(CHORD) - 1)
        p.tone("chord", hz=root * r, amp=lvl if v < n else 0.0, pan=pan, voice=v, ramp=rise)
        p.tone("chord", amp=0.0, voice=v, ramp=fall, delay=max(rise, sound - fall))
    p.tone("sub", hz=root * SUB_RATIO, amp=SUB_LEVEL, ramp=rise)
    p.tone("sub", amp=0.0, ramp=fall, delay=max(rise, sound - fall))


def step(p):
    i, rng = p.step_in_bar, p.rng
    if i == 0:
        p.state.cents += float(rng.normal(0, DRIFT_CENTS_PER_BAR))     # slow seeded drift of the root
        if p.bar % BREATH_BARS == 0:
            breathe(p)
    prob = fx(p, "event_prob")
    r = rng.random()
    if r < prob:
        kind = rng.random()
        if kind < fx(p, "air_share"):
            hz = float(rng.uniform(*AIR_HZ)) * 2 ** (p.disturbance.get("register", 0.0) / 12)
            p.blip("air", min(hz, 17500.0), ms=float(rng.uniform(15, 80)), amp=AIR_LEVEL, ramp=p.ms(3),
                   pan=float(rng.uniform(-1, 1)))
        elif kind < fx(p, "air_share") + (1 - fx(p, "air_share")) * 0.5:
            p.state.side = -p.state.side
            p.click("clicks", CLICK_LEVEL * float(rng.uniform(0.5, 1.0)), pan=p.state.side,
                    offset=int(rng.choice([0, 0, 12, -12, 48])))
        else:
            p.noise("grains", ms=fx(p, "grain_ms") * float(rng.uniform(0.5, 1.5)), amp=GRAIN_LEVEL,
                    pan=float(rng.uniform(-1, 1)), band=NOISE_BANDS[0])
    if i == 0:
        p.bits("".join("1" if rng.random() < prob else "0" for _ in range(16)))


EXPECT = {}
