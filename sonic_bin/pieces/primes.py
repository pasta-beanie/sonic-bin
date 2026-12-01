"""primes — a clock made of prime numbers.

Six layers fire every 2, 3, 5, 7, 11 and 13 steps. They never settle into a
bar: the patterns drift against each other and only fully realign every
30030 steps. A quiet high sine steps by the gap to the next prime each time
the step number itself is prime. Every 210 steps (when 2, 3, 5 and 7 line up)
the whole mix drops into a one-step silence.

Seed 1 is the canonical assignment; other seeds shuffle which prime gets
which sound.
"""
from sonic_bin.generators import numeric

# ---- tweakable parameters -------------------------------------------------
BPM = 132
SEED = 1

PRIMES = [2, 3, 5, 7, 11, 13]       # layer k fires every PRIMES[k] steps

P2_LEVEL = 0.30                     # click, hard left
P3_LEVEL = 0.30                     # click, hard right
P5_LEVEL = 0.22                     # 1 ms white noise, centre
P7_HZ = 1400                        # short sine
P7_LEVEL = 0.16
P7_LENGTH_MS = 12
P11_HZ = 43                         # low sine thump
P11_LEVEL = 0.40
P11_LENGTH_MS = 180
P13_LEVEL = 0.20                    # 8 ms band-passed noise, alternating sides
P13_BAND = (3000, 6000)

GAP_TONE_LEVEL = 0.035              # quiet high sine stepped by prime gaps
GAP_BASE_HZ = 1500
GAP_STEP_HZ = 166                   # Hz added per unit of prime gap

ALIGN_SILENCE = True                # one-step silence when 2*3*5*7 align (every 210 steps)
ALIGN_SILENCE_STEPS = 1
# ---------------------------------------------------------------------------

NAME = "primes"
STEPS_PER_BAR = 16
LAYERS = ["p2", "p3", "p5", "p7", "p11", "p13", "gap"]
NOISE_BANDS = [P13_BAND]
ANALYSE_SECONDS = 40


def setup(p):
    order = list(range(6))
    if p.seed != SEED:
        p.rng.shuffle(order)
    p.state.order = order            # order[k] = which sound plays for PRIMES[k]
    p.state.next_prime = {q: n for q, n in zip(numeric.primes(4000), numeric.primes(4001)[1:])}
    p.state.side = 1


def sound(p, which):
    if which == 0:
        p.click("p2", P2_LEVEL, pan=-1)
    elif which == 1:
        p.click("p3", P3_LEVEL, pan=1)
    elif which == 2:
        p.noise("p5", ms=1, amp=P5_LEVEL)
    elif which == 3:
        p.blip("p7", P7_HZ, ms=P7_LENGTH_MS, amp=P7_LEVEL)
    elif which == 4:
        p.blip("p11", P11_HZ, ms=P11_LENGTH_MS, amp=P11_LEVEL, ramp=p.ms(4))
    else:
        p.state.side = -p.state.side
        p.noise("p13", ms=8, amp=P13_LEVEL, pan=p.state.side, band=P13_BAND)


def step(p):
    n = p.step                       # steps since the piece started
    fired = ""
    for k, q in enumerate(PRIMES):
        hit = n % q == 0
        fired += "1" if hit else "0"
        if hit:
            sound(p, p.state.order[k])
    p.bits(fired)

    nxt = p.state.next_prime.get(n)
    if nxt is not None:              # n is prime: step the gap tone
        p.tone("gap", hz=GAP_BASE_HZ + (nxt - n) * GAP_STEP_HZ, amp=GAP_TONE_LEVEL, ramp=p.ms(3))

    if ALIGN_SILENCE and n > 0 and n % 210 == 0:
        p.cut(steps=ALIGN_SILENCE_STEPS)


EXPECT = {
    "p7": {"peaks_hz": [P7_HZ]},
    "p11": {"peaks_hz": [P11_HZ]},
}
