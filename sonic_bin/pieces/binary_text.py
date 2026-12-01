"""binary_text — a sentence read out as its ASCII bits.

Each character is 8 bits, played one bit per step (most significant first),
so one bar = two characters. A 1 sounds, a 0 is silence. Each bit position
has its own sound, so the shape of the alphabet becomes audible: letters
share their high bits (011xxxxx), spaces are almost empty (00100000).
Bit 7 is always 0 in ASCII: the first step of every character is a rest.

At the end of the message: one bar of silence. Each new pass the whole bit
stream is rotated by one more step, so the same text yields a new rhythm.

Seed 1 uses the order below; other seeds rotate which sound belongs to which bit.
"""
from sonic_bin.generators import binary

# ---- tweakable parameters -------------------------------------------------
MESSAGE = "silence is a material"
BPM = 140
SEED = 1
ROTATE_PER_PASS = 1           # bits the stream shifts on each repeat
PAUSE_BARS = 1                # silence between passes

# one sound per bit position (bit 6 ... bit 0); bit 7 is the rest
B6_LOW_HZ, B6_LEVEL = 48, 0.34          # low sine thump
B5_LEVEL = 0.42                         # click hard left
B4_LEVEL = 0.42                         # click hard right
B3_LEVEL, B3_MS = 0.24, 2               # white noise
B2_HZ, B2_LEVEL = 1600, 0.14            # sine
B1_HZ, B1_LEVEL = 3200, 0.11            # sine
B0_LEVEL, B0_OFFSET = 0.40, 24          # centred click, right channel 0.5 ms late
# ---------------------------------------------------------------------------

NAME = "binary_text"
STEPS_PER_BAR = 16
LAYERS = ["b6_low", "b5_left", "b4_right", "b3_noise", "b2_mid", "b1_high", "b0_offset"]
ANALYSE_SECONDS = 40


def setup(p):
    p.state.bits = binary.from_text(MESSAGE)
    p.state.pos = 0
    p.state.passes = 0
    p.state.pause = 0
    p.state.shift = 0 if p.seed == SEED else int(p.rng.integers(1, 7))


def sound(p, bitpos):
    k = (bitpos + p.state.shift) % 7 if bitpos < 7 else 7
    if k == 6:
        p.blip("b6_low", B6_LOW_HZ, ms=90, amp=B6_LEVEL, ramp=p.ms(3))
    elif k == 5:
        p.click("b5_left", B5_LEVEL, pan=-1)
    elif k == 4:
        p.click("b4_right", B4_LEVEL, pan=1)
    elif k == 3:
        p.noise("b3_noise", ms=B3_MS, amp=B3_LEVEL)
    elif k == 2:
        p.blip("b2_mid", B2_HZ, ms=20, amp=B2_LEVEL)
    elif k == 1:
        p.blip("b1_high", B1_HZ, ms=10, amp=B1_LEVEL)
    elif k == 0:
        p.click("b0_offset", B0_LEVEL, offset=B0_OFFSET)


def step(p):
    st = p.state
    if st.pause:
        st.pause -= 1
        return
    stream = binary.rotate(st.bits, st.passes * ROTATE_PER_PASS)
    i = st.pos
    if i % 8 == 0:
        p.bits(stream[i:i + 8])                   # the current character's 8 bits
    if stream[i] == "1":
        sound(p, 7 - (i % 8))
    st.pos += 1
    if st.pos >= len(stream):                     # end of the message
        st.pos = 0
        st.passes += 1
        st.pause = PAUSE_BARS * STEPS_PER_BAR
        p.cut(steps=st.pause, delay=p.steps(1))


EXPECT = {
    "b2_mid": {"peaks_hz": [B2_HZ]},
    "b1_high": {"peaks_hz": [B1_HZ]},
    "b6_low": {"peaks_hz": [B6_LOW_HZ]},
}
