"""longform — six sections, joined by hard silence cuts.

  void     4 bars  single clicks, a faint 17.2 kHz air tone
  grid     8 bars  a click on every step; Euclidean noise accents rotating each bar
  trains   8 bars  impulse trains whose rates are the digits of pi, blurring into pitch; 33 Hz sub
  cluster  8 bars  an inharmonic sine cluster, retuned by pi every 2 bars; clicks on the prime steps
  rupture  4 bars  random noise bursts and random silence cuts (the seed decides)
  coda     6 bars  a high tone climbing past 16 kHz over a 35 Hz sub; the last bar is silence

Every section opens with a 2-step silence. 38 bars, 76 s at 120 BPM, then it loops.
Left/right arrows jump sections (on the next bar line).
"""
from sonic_bin.generators import binary, numeric, spectral

# ---- tweakable parameters -------------------------------------------------
BPM = 120
SEED = 1
SECTIONS = [("void", 4), ("grid", 8), ("trains", 8), ("cluster", 8), ("rupture", 4), ("coda", 6)]
SECTION_CUT_STEPS = 2          # silence at the start of every section

VOID_CLICK_LEVEL = 0.5
AIR_HZ = 17200                 # above 16 kHz: automatically reduced by the safety rule
AIR_LEVEL = 0.10

GRID_CLICK_LEVEL = 0.22
GRID_ACCENT_LEVEL = 0.40
GRID_EUCLID = (5, 16)          # noise accents: 5 spread over 16 steps
GRID_NOISE_LEVEL = 0.30

TRAIN_BASE_HZ = 30             # pi digit d -> 30 * 2**(d/3) impulses per second (30-240)
TRAIN_LEVEL = 0.18
TRAIN_STEPS = 3
TRAINS_SUB_HZ = 33
SUB_LEVEL = 0.22

CLUSTER_F0 = 310
CLUSTER_N = 5
CLUSTER_STRETCH = 1.07
CLUSTER_LEVEL = 0.05           # per sine
CLUSTER_CLICK_LEVEL = 0.28

RUPTURE_NOISE_LEVEL = 0.28
RUPTURE_LENGTHS_MS = [1, 2, 4, 8]

CODA_HZ = [15000, 15500, 16000, 16500, 17000]   # one per bar
CODA_LEVEL = 0.12
CODA_SUB_HZ = 35
CODA_CLICK_LEVEL = 0.5
# ---------------------------------------------------------------------------

NAME = "longform"
STEPS_PER_BAR = 16
LAYERS = ["clicks", "noise", "trains", "air", "sub", "cluster"]
TONES = {"air": 1, "sub": 1, "cluster": CLUSTER_N}
ANALYSE_SECONDS = 80


def setup(p):
    p.state.pi = numeric.pi_digits(4000)
    p.state.k = 0
    p.state.side = 1
    p.state.pattern = "0" * 16


def next_digit(p):
    d = p.state.pi[p.state.k % len(p.state.pi)]
    p.state.k += 1
    return d


def silence_tones(p, keep=()):
    for layer, voices in TONES.items():
        if layer not in keep:
            for v in range(voices):
                p.tone(layer, amp=0.0, voice=v, ramp=0)


def step(p):
    i, b = p.step_in_bar, p.bar_in_section
    name = p.section_name
    entering = b == 0 and i == 0
    if entering:
        silence_tones(p)
        if p.bar > 0:
            p.cut(steps=SECTION_CUT_STEPS)
    after_cut = p.steps(SECTION_CUT_STEPS) if entering else 0
    globals()["sec_" + name](p, i, b, entering, after_cut)


# --- sections ------------------------------------------------------------------
def sec_void(p, i, b, entering, after_cut):
    if i == 0:
        p.state.side = -p.state.side
        p.click("clicks", VOID_CLICK_LEVEL, pan=p.state.side, delay=after_cut)
        p.bits("1" + "0" * 15)
    if b == 1 and i == 0:
        p.tone("air", hz=AIR_HZ, amp=AIR_LEVEL, ramp=p.ms(500))
    if b == 3 and i == 8:
        p.noise("noise", ms=1, amp=GRID_NOISE_LEVEL)


def sec_grid(p, i, b, entering, after_cut):
    pat = binary.euclid(*GRID_EUCLID, rotate_by=b)
    if i == 0:
        p.bits(pat)
    pans = binary.gray(b, 4)
    if not entering and i < SECTION_CUT_STEPS and b == 0:
        return
    if entering:
        return
    pan = -1 if pans[i % 4] == "1" else 1
    p.click("clicks", GRID_ACCENT_LEVEL if pat[i] == "1" else GRID_CLICK_LEVEL, pan=pan)
    if pat[i] == "1":
        p.noise("noise", ms=1 + (i % 3), amp=GRID_NOISE_LEVEL, pan=-pan)


def sec_trains(p, i, b, entering, after_cut):
    if entering:
        p.tone("sub", hz=TRAINS_SUB_HZ, amp=SUB_LEVEL, ramp=p.ms(200), delay=after_cut)
    if i % 4 == 0 and not (b == 0 and i < SECTION_CUT_STEPS):
        d = next_digit(p)
        p.state.side = -p.state.side
        p.train("trains", TRAIN_BASE_HZ * 2 ** (d / 3), steps=TRAIN_STEPS, amp=TRAIN_LEVEL, pan=0.7 * p.state.side)
        p.bits(binary.from_int(d, 4))


def sec_cluster(p, i, b, entering, after_cut):
    if i == 0 and b % 2 == 0:
        f0 = CLUSTER_F0 * (1 + next_digit(p) / 40)
        freqs = [spectral.fold(f, 300, 3000) for f in spectral.inharmonic(f0, CLUSTER_N, CLUSTER_STRETCH)]
        for v, f in enumerate(freqs):
            pan = -0.8 + 1.6 * v / (CLUSTER_N - 1)
            p.tone("cluster", hz=f, amp=CLUSTER_LEVEL, pan=pan, voice=v, ramp=p.ms(30), delay=after_cut)
    primes = (2, 3, 5, 7, 11, 13)
    if i == 0:
        p.bits("".join("1" if k in primes else "0" for k in range(16)))
    if i in primes:
        p.click("clicks", CLUSTER_CLICK_LEVEL, pan=-1 if i % 4 == 1 else 1)


def sec_rupture(p, i, b, entering, after_cut):
    rng = p.rng
    if i == 0:
        p.state.pattern = binary.from_int(int(rng.integers(1 << 16)), 16)
        p.bits(p.state.pattern)
        start = int(rng.integers(4, 12))
        p.cut(steps=int(rng.integers(1, 4)), delay=p.steps(start))
    if entering and i < SECTION_CUT_STEPS:
        return
    if p.state.pattern[i] == "1":
        ms = RUPTURE_LENGTHS_MS[int(rng.integers(len(RUPTURE_LENGTHS_MS)))]
        p.noise("noise", ms=ms, amp=RUPTURE_NOISE_LEVEL, pan=float(rng.choice([-1.0, 1.0])))
    if i in (0, 8) and not entering:
        p.train("trains", 1200, ms=50, amp=TRAIN_LEVEL * 0.6, pan=0)


def sec_coda(p, i, b, entering, after_cut):
    last = b == dict(SECTIONS)["coda"] - 1
    if i == 0:
        if last:
            silence_tones(p)
            p.cut(steps=16)
            p.bits("0" * 16)
            return
        p.tone("air", hz=CODA_HZ[b % len(CODA_HZ)], amp=CODA_LEVEL, ramp=p.ms(20), delay=after_cut)
        if entering:
            p.tone("sub", hz=CODA_SUB_HZ, amp=SUB_LEVEL, ramp=p.ms(400), delay=after_cut)
        p.click("clicks", CODA_CLICK_LEVEL, pan=0, delay=after_cut)
        p.bits(binary.from_int(b, 16))


EXPECT = {
    "air": {"peaks_hz": [AIR_HZ, CODA_HZ[0]]},
    "sub": {"peaks_hz": [TRAINS_SUB_HZ, CODA_SUB_HZ]},
}
