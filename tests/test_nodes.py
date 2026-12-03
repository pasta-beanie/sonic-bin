"""Four nodes around a pulse (docs/plan-four-nodes.md).

Stage 1: every role is filled, all on one clock, every pitched note sits on the shared chord, the
chord moves on only at a 4-bar line, and phase 8 adds only its echo and room.
Stage 2: the melodic score prefers a singable line to random leaps, and the chord moves on
exactly when the score reaches the falling threshold.
Stage 3: each node's share is measured, the knobs pull the shares together, a node too much for
the group is swapped (never the pulse), and a group that stays too busy slows down.
Donors are the tracked founders, so the tests don't depend on today's population."""
import math
import types
import unittest
from unittest import mock

import numpy as np

import sonic_bin.nodes.group as G
from sonic_bin.config import defaults
from sonic_bin.engine.harmony import CYCLE
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.nodes.group import (CHORD_TONES, GOOD, NODES, ROLES, SCALES, STYLES, build_group,
                                   melodic_score, threshold)
from sonic_bin.tools.offline import render

SR = 48000
FOUNDERS = {"pulse": "chip", "bass": "chip", "harmony": "breath", "melody": "automaton", "texture": "lattice"}
SOLO = {r: [] for r in ROLES}                         # no one to swap in


def on_scale(hz: float, centre: float, ratios) -> bool:
    """hz is one of these ratios above centre, in some octave (within 1 cent)."""
    x = math.log2(hz / centre) % 1.0
    return any(min(abs(x - math.log2(r) % 1.0), 1.0 - abs(x - math.log2(r) % 1.0)) < 1 / 1200 for r in ratios)


def play(m, seconds, seed=3):
    inst = PieceInstance(m, seed, SR, defaults()["safety"])
    return inst, render(inst, seconds, sr=SR, capture_pre=False)


class TestNodes(unittest.TestCase):
    def test_every_role_is_filled_on_one_clock(self):
        m = build_group(FOUNDERS, candidates=SOLO)
        inst = PieceInstance(m, 1, SR, defaults()["safety"])
        g = inst.ctx.state.group
        for r in ROLES:
            self.assertTrue(g.nodes[r].layers, r)
        self.assertEqual(len(m.LAYERS), 8)
        lo, hi = STYLES["idm"]["bpm"]
        self.assertTrue(lo <= m.BPM <= hi)
        self.assertEqual(m.BPM, 124.0)                   # the pulse donor's own tempo, inside the style
        self.assertEqual(m.DEPTH, "space")

    def test_a_missing_role_is_refused(self):
        with self.assertRaises(ValueError):
            build_group({**FOUNDERS, "bass": ""}, candidates=SOLO)
        with self.assertRaises(ValueError):
            build_group({**FOUNDERS, "pulse": "breath"}, candidates=SOLO)  # breath has no kick

    def test_pitched_notes_follow_the_shared_chord(self):
        m = build_group(FOUNDERS, chord_s=8.0, seed=3, candidates=SOLO)
        _, r = play(m, 40.0)
        chords = [(e[0], e[2]) for e in r.events if e[1] == "chord"]
        self.assertGreaterEqual(len(chords), 3)          # it moved on at least twice in 40 s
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
        m = build_group(FOUNDERS, chord_s=8.0, seed=3, candidates=SOLO)
        _, r = play(m, 20.0)
        low = {}
        for _, _, li, hz in (e for e in r.events if e[1] == "freq"):
            role = m.NODE_OF_LAYER[m.LAYERS[li]]
            low[role] = min(low.get(role, hz), hz)
        self.assertGreaterEqual(low["pulse"], 45.0)      # the kick is above the speakers' safety floor
        self.assertLess(low["bass"], low["harmony"])
        self.assertLess(low["harmony"], low["melody"])


class TestMelodicScore(unittest.TestCase):
    W = STYLES["idm"]["weights"]

    def test_a_singable_line_scores_higher_than_random_leaps(self):
        # C major around 110 Hz: chord tones C E G = 0, 4, 7 semitones (just, near enough)
        tones = {0: True, 2: False, 4: True, 5: False, 7: True, 9: False}
        figure = [(0, 0), (2, 2), (4, 4), (8, 7), (10, 5), (12, 4)]          # (step, semitones)
        good = [(16 * b + s, "melody", "mel", 12 + p + (2 if b % 2 else 0), tones.get(p + (2 if b % 2 else 0), False))
                for b in range(4) for s, p in figure]                           # a figure, and it again a step up
        rng = np.random.default_rng(1)
        bad = [(float(16 * b + rng.uniform(0, 16)), "melody", "mel", float(rng.integers(-12, 30)), False)
               for b in range(4) for _ in range(6)]
        s_good, p_good = melodic_score(good, 16, 0.0, self.W)
        s_bad, p_bad = melodic_score(bad, 16, 0.0, self.W)
        self.assertGreater(s_good, s_bad + 0.3)
        for part in ("fit", "motion", "figures", "pulse"):
            self.assertGreater(p_good[part], p_bad[part], part)
        self.assertEqual(melodic_score([], 16, 0.0, self.W)[0], 0.0)

    def test_the_threshold_falls_the_longer_a_chord_holds(self):
        self.assertEqual(threshold(0.0, 300.0), 1.0)                # out of reach at first
        self.assertAlmostEqual(threshold(300.0, 300.0), GOOD)       # a good group earns it after chord_s
        self.assertLess(threshold(800.0, 300.0), 0.3)               # and nobody is stuck forever

    def test_the_chord_moves_exactly_when_the_score_earns_it(self):
        m = build_group(FOUNDERS, chord_s=8.0, seed=3, candidates=SOLO)
        _, r = play(m, 60.0)
        bar = SR * 60.0 * 4 / m.BPM
        changes = {e[0] for e in r.events if e[1] == "chord"}
        last = min(changes)
        n_changed = n_held = 0
        for e in r.events:
            if e[1] != "score":
                continue
            t, score = e[0], e[2]
            line = round((t - min(changes)) / bar) % 4 == 0 and t > min(changes)
            if not line:
                continue
            earned = score >= threshold((t - last) / SR, 8.0) - 1e-3
            if t in changes:
                self.assertTrue(earned, f"changed at {t / SR:.1f} s without earning it")
                last, n_changed = t, n_changed + 1
            else:
                self.assertFalse(earned, f"earned at {t / SR:.1f} s but held")
                n_held += 1
        self.assertGreaterEqual(n_changed, 2)
        self.assertGreaterEqual(n_held, 1)


class TestBalance(unittest.TestCase):
    def shares(self, r):
        return [e[2] for e in r.events if e[1] == "nodes"]

    def test_each_node_has_a_measured_share(self):
        m = build_group(FOUNDERS, candidates=SOLO, balance=False)
        _, r = play(m, 20.0)
        rows = self.shares(r)
        self.assertGreater(len(rows), 8)
        for row in rows[4:]:
            self.assertAlmostEqual(sum(row[n][0] for n in NODES), 1.0, delta=0.02)
            for n in NODES:
                self.assertGreater(row[n][0], 0.0, n)

    def test_the_knobs_pull_the_shares_together(self):
        def spread(balance):
            m = build_group(FOUNDERS, candidates=SOLO, balance=balance, seed=2)
            _, r = play(m, 90.0)
            rows = self.shares(r)[-16:]
            return float(np.mean([max(x[n][0] for n in NODES) - min(x[n][0] for n in NODES) for x in rows]))
        with mock.patch.object(G, "SELF_WEIGHT", (-1.0, -0.5)):      # every node corrects itself
            open_loop, closed = spread(False), spread(True)
        self.assertLess(closed, 0.6 * open_loop)

    def test_who_is_too_much_for_the_group(self):
        g = PieceInstance(build_group(FOUNDERS, candidates=SOLO), 1, SR, defaults()["safety"]).ctx.state.group
        g.age = {n: 100 for n in NODES}
        g.share = {"bass": 0.5, "harmony": 0.05, "melody": 0.25, "texture": 0.2}
        g.knob = {n: 0.0 for n in NODES}
        g.out = {"bass": 0, "harmony": 40, "melody": 0, "texture": 0}
        self.assertEqual(g.too_much(), ("harmony", "harmony"))     # fading on its own: it goes itself
        g.knob["harmony"] = 1.0
        self.assertEqual(g.too_much(), ("bass", "harmony"))        # drowned at full knob: the loudest goes
        g.age["bass"] = 2
        self.assertIsNone(g.too_much())                            # ... unless it has only just arrived
        g.age["bass"], g.out = 100, {"bass": 40, "harmony": 0, "melody": 0, "texture": 0}
        self.assertEqual(g.too_much(), ("bass", "bass"))           # above its bounds: it goes
        g.out["bass"] = 5
        self.assertIsNone(g.too_much())                            # not for long enough yet
        g.score, g.out["bass"] = 1.0, 20
        self.assertIsNone(g.too_much())                            # a high melodic score buys patience

    def test_a_swap_brings_in_the_next_of_its_role_and_never_the_pulse(self):
        everyone = {r: ["chip"] if r in ("pulse", "bass") else ["breath", "beat"] if r == "harmony" else
                    ["automaton", "lattice", "logistic", "text", "breath"] for r in ROLES}
        m = build_group(FOUNDERS, candidates=everyone, seed=4, gains_db={"harmony": -40.0})   # harmony drowned
        inst, r = play(m, 180.0)
        swaps = [e for e in r.events if e[1] == "swap"]
        self.assertTrue(swaps)
        self.assertNotIn("pulse", {e[2] for e in swaps})
        first = swaps[0]
        self.assertIn(first[4], everyone[first[2]])
        self.assertNotEqual(first[3], first[4])
        slots = {m.LAYERS.index(n) for n in G.SLOTS[first[2]] if n in m.LAYERS}
        self.assertTrue(any(e[1] == "onset" and e[2] in slots and e[0] >= first[0] for e in r.events))

    def test_a_group_that_stays_too_busy_slows_down(self):
        with mock.patch.dict(STYLES["idm"], {"busy": (1.0, 2.0)}):
            m = build_group(FOUNDERS, candidates=SOLO)
            _, r = play(m, 120.0)
        tempi = [e[4] for e in r.events if e[1] == "piece"]
        self.assertEqual(tempi, [124.0, 122.0, 120.0])                  # a step at a time, never below IDM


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
