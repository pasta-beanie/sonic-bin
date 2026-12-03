"""Four nodes around a pulse, stage 1 (docs/plan-four-nodes.md): every role is filled, all of
them play on one clock, every pitched note sits on the shared chord, the chord moves on only at
a 4-bar line, and phase 8 adds only its echo and room (the nodes bring their own bed, pulse and
texture). Donors are the tracked founders, so the tests don't depend on today's population."""
import math
import types
import unittest

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.engine.harmony import CYCLE
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.nodes.group import CHORD_TONES, ROLES, SCALES, STYLES, build_group
from sonic_bin.tools.offline import render

SR = 48000
FOUNDERS = {"pulse": "chip", "bass": "chip", "harmony": "breath", "melody": "automaton", "texture": "lattice"}


def on_scale(hz: float, centre: float, ratios) -> bool:
    """hz is one of these ratios above centre, in some octave (within 1 cent)."""
    x = math.log2(hz / centre) % 1.0
    return any(min(abs(x - math.log2(r) % 1.0), 1.0 - abs(x - math.log2(r) % 1.0)) < 1 / 1200 for r in ratios)


class TestNodes(unittest.TestCase):
    def test_every_role_is_filled_on_one_clock(self):
        m = build_group(FOUNDERS)
        self.assertEqual(set(m.NODE_OF_LAYER.values()), set(ROLES))
        self.assertLessEqual(len(m.LAYERS), 8)
        lo, hi = STYLES["idm"]["bpm"]
        self.assertTrue(lo <= m.BPM <= hi)
        self.assertEqual(m.BPM, 124.0)                   # the pulse donor's own tempo, inside the style
        self.assertEqual(m.DEPTH, "space")

    def test_a_missing_role_is_refused(self):
        with self.assertRaises(ValueError):
            build_group({**FOUNDERS, "bass": ""})
        with self.assertRaises(ValueError):
            build_group({**FOUNDERS, "pulse": "breath"})  # breath has no kick

    def test_pitched_notes_follow_the_shared_chord(self):
        m = build_group(FOUNDERS, chord_s=8.0, seed=3)
        r = render(PieceInstance(m, 3, SR, defaults()["safety"]), 30.0, sr=SR, capture_pre=False)
        chords = [(e[0], e[2]) for e in r.events if e[1] == "chord"]
        self.assertGreaterEqual(len(chords), 3)          # it moved on at least twice in 30 s
        bar = SR * 60.0 * 4 / m.BPM
        for (t0, _), (t1, _) in zip(chords, chords[1:]):
            bars = (t1 - t0) / bar
            self.assertAlmostEqual(bars, round(bars), delta=0.01)
            self.assertEqual(round(bars) % 4, 0)         # only at a 4-bar line, for every node at once

        notes = [e for e in r.events if e[1] == "freq"]
        self.assertGreater(len(notes), 50)
        roles_heard = set()
        for t, _, li, hz in notes:
            i = [c for tc, c in chords if tc <= t][-1] if chords[0][0] <= t else 0
            centre, q = m.HARMONY.chords[i % CYCLE]
            role = m.NODE_OF_LAYER[m.LAYERS[li]]
            ratios = CHORD_TONES[q] if role == "harmony" else SCALES[q]
            self.assertTrue(on_scale(hz, centre, ratios), f"{m.LAYERS[li]} played {hz:.1f} Hz off chord {i} ({q})")
            roles_heard.add(role)
        self.assertTrue({"pulse", "bass", "harmony", "melody"} <= roles_heard)

    def test_registers_keep_the_nodes_apart(self):
        m = build_group(FOUNDERS, chord_s=8.0, seed=3)
        r = render(PieceInstance(m, 3, SR, defaults()["safety"]), 20.0, sr=SR, capture_pre=False)
        low = {}
        for _, _, li, hz in (e for e in r.events if e[1] == "freq"):
            role = m.NODE_OF_LAYER[m.LAYERS[li]]
            low[role] = min(low.get(role, hz), hz)
        self.assertGreaterEqual(low["pulse"], 45.0)      # the kick is above the speakers' safety floor
        self.assertLess(low["bass"], low["harmony"])
        self.assertLess(low["harmony"], low["melody"])


class TestSpaceOnlyDepth(unittest.TestCase):
    """A piece with DEPTH = "space" gets phase 8's echo and room, but no bed, pulse or texture."""

    def one_click(self, space: bool):
        m = types.ModuleType("one_click")
        m.NAME, m.BPM, m.STEPS_PER_BAR, m.LAYERS = "one click", 120, 8, ["c"]
        if space:
            m.DEPTH = "space"

        def step(p):
            if p.bar == 0 and p.step_in_bar == 0:
                p.click("c", 0.9)
        m.step = step
        return PieceInstance(m, 1, SR, defaults()["safety"])

    def test_echo_and_room_stay_bed_pulse_and_texture_go(self):
        def level(r, a, b):
            x = r.audio[int(a * SR):int(b * SR)].astype(float)
            return 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-12)
        space = render(self.one_click(True), 7.0, sr=SR, depth=True, capture_pre=False, preroll=0.0)
        full = render(self.one_click(False), 7.0, sr=SR, depth=True, capture_pre=False, preroll=0.0)
        dry = render(self.one_click(True), 7.0, sr=SR, depth=False, capture_pre=False, preroll=0.0)
        self.assertLess(level(dry, 0.5, 1.0), -150.0)         # the click alone is over in milliseconds ...
        self.assertGreater(level(space, 0.5, 1.0), -100.0)    # ... its echo and room ring on
        self.assertGreater(level(full, 6.0, 7.0), -45.0)      # a normal piece keeps its bed under it
        self.assertLess(level(space, 6.0, 7.0), -100.0)       # this one doesn't: no bed, pulse or grains


if __name__ == "__main__":
    unittest.main()
