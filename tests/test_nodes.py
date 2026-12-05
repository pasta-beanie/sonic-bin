"""Four nodes around a pulse (docs/plan-four-nodes.md).

Stage 1: every role is filled, all on one clock, every pitched note sits on the shared chord, the
chord moves on only at a 4-bar line, and phase 8 adds only its echo and room.
Stage 2: the melodic score prefers a singable line to random leaps, and the chord moves on
exactly when the score reaches the falling threshold.
Stage 3: each node's share is measured; playing costs energy (more for a bigger share) and resting
restores it; nodes rest and come back on the pulse, silent while resting, and the pulse never
rests; the motion follows the notes and eases the picture in and out; a node that stays depleted is
replaced on a bar line while the others play on; a group that stays too busy slows down.
Evolution (4 December): the rate sets each organism's lifespan; one that has lived it out leaves
at the end of a rest; a newcomer offered by the breeder's side joins on the bar line (and the
window shows its parents); with nothing ready the old one plays on; the breeder's side offers only
living organisms that can play the part, and play it differently; the population keeps players
of every part.
Donors are the tracked founders, so the tests don't depend on today's population."""
import json
import math
import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import sonic_bin.nodes.group as G
from sonic_bin.config import defaults
from sonic_bin.engine.harmony import CYCLE
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.nodes.group import (CHORD_TONES, GOOD, NODES, ROLES, SCALES, STYLES, build_group,
                                   melodic_score, spend, threshold)
from sonic_bin.tools.offline import render

HEADLESS = os.environ.get("SONIC_BIN_HEADLESS") == "1"   # a breeding-only machine (the Pi nursery): no sound device,
                                                       # and evo/ stays on the Mac

SR = 48000
FOUNDERS = {"pulse": "chip", "bass": "chip", "harmony": "breath", "melody": "automaton", "texture": "lattice"}
SOLO = {r: [] for r in ROLES}                         # no one to swap in
EVERYONE = {r: ["chip"] if r in ("pulse", "bass") else ["breath", "beat"] if r == "harmony" else
            ["automaton", "lattice", "logistic", "text", "breath"] for r in ROLES}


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
        self.assertEqual(len(m.LAYERS), 9)                # 8 + chip's snare, silent in the other styles
        lo, hi = STYLES["idm"]["bpm"]
        self.assertTrue(lo <= m.BPM <= hi)
        self.assertEqual(m.BPM, 124.0)                   # the pulse donor's own tempo, inside the style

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
        lines = [e[0] for e in r.events if e[1] == "score"]  # every bar line, whatever the tempo
        for t, _ in chords:
            self.assertIn(t, lines)
            self.assertEqual(lines.index(t) % 4, 0)       # only at a 4-bar line, for every node at once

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


class TestEcosystem(unittest.TestCase):
    def rows(self, r):
        return [(e[0], e[2]) for e in r.events if e[1] == "nodes"]

    def test_each_node_has_a_measured_share(self):
        m = build_group(FOUNDERS, candidates=SOLO, balance=False)
        _, r = play(m, 20.0)
        rows = self.rows(r)
        self.assertGreater(len(rows), 8)
        for _, row in rows[4:]:
            self.assertAlmostEqual(sum(row[n][0] for n in NODES), 1.0, delta=0.02)
            for n in NODES:
                self.assertGreater(row[n][0], 0.0, n)

    def test_playing_costs_energy_the_more_it_takes_and_resting_restores_it(self):
        self.assertAlmostEqual(spend(1.0, True, 1.0), 1.0 - G.COST)          # an even share
        self.assertAlmostEqual(spend(1.0, True, 2.0), 1.0 - 2 * G.COST)      # twice the share: twice the cost
        self.assertAlmostEqual(spend(0.5, False, 2.0), 0.5 + G.RECOVER)      # resting costs nothing
        self.assertEqual(spend(0.01, True, 3.0), 0.0)
        self.assertEqual(spend(0.95, False, 0.0), 1.0)

    def test_nodes_rest_and_return_on_the_pulse_and_a_resting_node_is_silent(self):
        m = build_group(FOUNDERS, candidates=SOLO, seed=2)
        inst, r = play(m, 150.0)
        rows = self.rows(r)
        bars = list(zip(rows, [t for t, _ in rows[1:]]))                         # ((bar line, row), next bar line)
        onsets = [(e[0], e[2]) for e in r.events if e[1] == "onset"]
        slot = {name: i for i, name in enumerate(m.LAYERS)}
        for n in NODES:
            states = [row[n][2] for _, row in rows]
            self.assertIn("resting", states, n)
            self.assertIn("playing", states[states.index("resting"):], n)        # ... and it comes back
            mine = {slot[x] for x in G.SLOTS[n] if x in slot}
            for (t, row), t2 in bars:
                if row[n][2] == "resting":                                       # the bar without a note
                    late = t + (t2 - t) // 8                                     # (a note from before may ring over the line)
                    self.assertFalse([1 for at, li in onsets if li in mine and late <= at < t2], (n, t))
        pulse = {slot[x] for x in G.SLOTS["pulse"] if x in slot}
        for (t, _), t2 in bars:                                                  # the pulse never rests
            self.assertTrue([1 for at, li in onsets if li in pulse and t <= at < t2], t)

    def test_motion_follows_the_notes_and_the_picture_eases_in_and_out(self):
        inst = PieceInstance(build_group(FOUNDERS, candidates=SOLO), 1, SR, defaults()["safety"])
        g = inst.ctx.state.group
        e = inst.ctx._engine = types.SimpleNamespace(picture=None)
        lo, hi = STYLES["idm"]["busy"]
        g.busy_window = [hi * 2.0]                       # a busy bar of two seconds
        for _ in range(8):
            g._motion(2.0)
        self.assertGreater(g.motion["audio"], 0.95)       # the notes alone: busy
        e.picture = {"motion": 0.0, "weight": 1.0}        # TouchDesigner linked: a still picture
        blends = []
        for _ in range(24):
            g._motion(2.0)
            blends.append(g.motion["blend"])
        self.assertLess(1.0 - blends[0], 0.3)              # it eases in, no jump ...
        self.assertLess(blends[-1], 0.05)                  # ... until the picture leads
        e.picture = {"motion": 0.0, "weight": 0.0}         # the link drops
        g._motion(2.0)
        self.assertLess(g.motion["blend"], 0.3)            # no jump back ...
        for _ in range(40):
            g._motion(2.0)
        self.assertGreater(g.motion["blend"], 0.95)        # ... the group goes on by ear
        e.picture = None                                   # offline: no picture at all
        g._motion(2.0)
        self.assertEqual(g.motion["weight"], 0.0)

    def test_who_stays_depleted(self):
        g = PieceInstance(build_group(FOUNDERS, candidates=SOLO), 1, SR, defaults()["safety"]).ctx.state.group
        n = G.DEPLETED_BARS
        cycling = [0.7, 0.5, 0.3, 0.25, 0.45, 0.65] * n        # plays, tires, rests, comes back
        g.recent = {"bass": cycling, "harmony": cycling, "melody": cycling, "texture": [0.1] * n}
        self.assertEqual(g.depleted(), "texture")
        g.recent["texture"] = [0.1] * (n - 1)
        self.assertIsNone(g.depleted())                    # a newcomer is not judged yet
        g.recent["texture"] = [0.1] * n + [0.6] * (n // 2)
        self.assertIsNone(g.depleted())                    # it recovered: only its last bars count
        g.recent["texture"] = cycling
        g.recent["melody"], g.score = [0.6] * n + [0.1] * 20, 0.9
        self.assertIsNone(g.depleted())                    # a good melodic score buys the melody patience ...
        g.score = 0.2
        self.assertEqual(g.depleted(), "melody")           # ... a poor one less

    def test_a_depleted_node_is_replaced_on_the_bar_while_the_others_play_on(self):
        everyone = {r: ["chip"] if r in ("pulse", "bass") else ["breath", "beat"] if r == "harmony" else
                    ["automaton", "lattice", "logistic", "text", "breath"] for r in ROLES}
        with mock.patch.object(G, "REST_AT", -10.0):       # nobody ever rests: everyone stays depleted
            m = build_group(FOUNDERS, candidates=everyone, seed=4)
            inst, r = play(m, 120.0)
        swaps = [e for e in r.events if e[1] == "swap"]
        self.assertTrue(swaps)
        self.assertNotIn("pulse", {e[2] for e in swaps})
        bars = {t for t, _ in self.rows(r)}
        first = swaps[0]
        self.assertIn(first[0], bars)                      # on a bar line
        self.assertIn(first[4], everyone[first[2]])
        self.assertNotEqual(first[3], first[4])
        slot = {name: i for i, name in enumerate(m.LAYERS)}
        mine = {slot[x] for x in G.SLOTS[first[2]] if x in slot}
        self.assertTrue(any(e[1] == "onset" and e[2] in mine and e[0] >= first[0] for e in r.events))
        before = dict(next(row for t, row in self.rows(r) if t < first[0] and t >= first[0] - 48000 * 4))
        after = next(row for t, row in self.rows(r) if t > first[0])
        for n in NODES:                                    # nobody else changed or was reset
            if n != first[2] and not any(s[0] == first[0] and s[2] == n for s in swaps):
                self.assertEqual(before[n][3], after[n][3], n)

    def test_a_group_that_stays_too_busy_slows_down(self):
        with mock.patch.dict(STYLES["idm"], {"busy": (1.0, 2.0)}):
            m = build_group(FOUNDERS, candidates=SOLO)
            _, r = play(m, 120.0)
        tempi = [e[4] for e in r.events if e[1] == "piece"]
        self.assertEqual(tempi, [124.0, 122.0, 120.0])                  # a step at a time, never below IDM


class TestEvolution(unittest.TestCase):
    def rows(self, r):
        return [(e[0], e[2]) for e in r.events if e[1] == "nodes"]

    def test_the_evolution_rate_sets_the_lifespan(self):
        g = PieceInstance(build_group(FOUNDERS, candidates=SOLO), 1, SR, defaults()["safety"]).ctx.state.group
        for n in NODES:
            self.assertTrue(1 - G.LIFE_JITTER <= g.life[n] <= 1 + G.LIFE_JITTER)
        bars = []
        for rate in (0.0, 0.5, 1.0):
            g.rate = rate
            bars.append(g.lifespan("bass") / g.life["bass"])
        self.assertAlmostEqual(bars[0], G.LIFE_BARS[0])           # most of a set ...
        self.assertAlmostEqual(bars[2], G.LIFE_BARS[1])           # ... to about three phrases
        self.assertTrue(200 < bars[1] < 350)

    def test_an_organism_that_has_lived_its_life_leaves_at_the_end_of_a_rest(self):
        with mock.patch.object(G, "LIFE_BARS", (8, 8)):
            m = build_group(FOUNDERS, candidates=EVERYONE, seed=4)
            inst, r = play(m, 120.0)
        swaps = [e for e in r.events if e[1] == "swap" and e[5] == "lifespan"]
        self.assertGreaterEqual(len(swaps), 4)
        rows = self.rows(r)
        for t, role, old, new in ((e[0], e[2], e[3], e[4]) for e in swaps):
            before = [row for tt, row in rows if tt < t][-1]
            after = next(row for tt, row in rows if tt >= t)
            self.assertEqual(before[role][2:], ("resting", old))   # it was resting ...
            self.assertEqual(after[role][2:], ("playing", new))    # ... and its newcomer plays where it would have
            self.assertIn(new, EVERYONE[role])

    def test_with_no_newcomer_ready_the_old_organism_plays_on(self):
        with mock.patch.object(G, "LIFE_BARS", (8, 8)):
            m = build_group(FOUNDERS, candidates=SOLO, seed=4)
            inst, r = play(m, 90.0)
        g = inst.ctx.state.group
        self.assertFalse([e for e in r.events if e[1] == "swap"])
        self.assertTrue(all(g.want[n] for n in NODES))              # due, waiting for a newcomer
        rows = self.rows(r)
        self.assertTrue(all(row[n][3] == FOUNDERS[n] for _, row in rows for n in NODES))
        for n in NODES:                                              # ... still resting and coming back
            states = [row[n][2] for _, row in rows[-30:]]
            self.assertIn("playing", states, n)

    def test_a_newcomer_offered_for_a_node_no_longer_due_is_dropped(self):
        g = PieceInstance(build_group(FOUNDERS, candidates=SOLO, seed=4), 3, SR, defaults()["safety"]).ctx.state.group
        g.offers["melody"] = ("lattice", None, {})
        g.rate = 0.0                                                  # most of a set: nobody is due
        render(g.p._inst, 10.0, sr=SR, capture_pre=False)
        self.assertIsNone(g.offers["melody"])
        self.assertEqual(g.nodes["melody"].gid, "automaton")

    def test_an_offered_newcomer_joins_and_the_window_shows_its_parents(self):
        with mock.patch.object(G, "LIFE_BARS", (0.001, 0.001)):    # everyone is due at once; only melody has an offer
            m = build_group(FOUNDERS, candidates=SOLO, seed=4)
            inst = PieceInstance(m, 3, SR, defaults()["safety"])
            g = inst.ctx.state.group
            g.offers["melody"] = ("lattice", m.SPEC.new_node("melody", "lattice", G.load_genome("lattice")),
                                  {"parents": ["text"], "generation": 3})
            r = render(inst, 90.0, sr=SR, capture_pre=False)
        swaps = [e for e in r.events if e[1] == "swap"]
        self.assertEqual([e[2:5] for e in swaps], [("melody", "automaton", "lattice")])
        self.assertIsNone(g.offers["melody"])
        v = json.loads(json.dumps(g.view))
        self.assertEqual((v["nodes"]["melody"]["id"], v["nodes"]["melody"]["parents"], v["nodes"]["melody"]["gen"]),
                         ("lattice", ["text"], 3))
        self.assertEqual(v["swaps"][-1][1:], ["melody", "automaton", "lattice", swaps[0][5], ["text"]])
        slot = {name: i for i, name in enumerate(m.LAYERS)}
        mine = {slot[x] for x in G.SLOTS["melody"]}
        self.assertTrue(any(e[1] == "onset" and e[2] in mine and e[0] > swaps[0][0] for e in r.events))


class TestNewcomers(unittest.TestCase):
    """The breeder's side (sonic_bin/nodes/evolution.py), on a small population of founders."""

    def setUp(self):
        from sonic_bin.evo import genome as GN
        self.root = Path(tempfile.mkdtemp())
        (self.root / "genomes").mkdir()
        for gid in ("automaton", "lattice", "beat", "text"):
            GN.save(G.load_genome(gid), self.root / "genomes" / f"{gid}.toml")
        twin = G.load_genome("automaton")                  # automaton's melody, other things changed
        twin["id"] = "twin"
        for L in twin["layer"]:
            if L["voice"] == "click":
                L["level"] = 0.05
        GN.save(twin, self.root / "genomes" / "twin.toml")
        (self.root / "state.json").write_text(json.dumps(
            {"living": ["automaton", "twin", "beat", "lattice", "text"], "unhealthy": [], "votes": {}}))
        (self.root / "lineage.json").write_text(json.dumps(
            {g: {"parents": ["logistic"] if g == "text" else [], "generation": 4 if g == "text" else 1,
                 "born": 1, "fitness": [{"kind": "prelisten", "value": 0.5}]}
             for g in ("automaton", "twin", "beat", "lattice", "text")}))
        self.inst = PieceInstance(build_group(FOUNDERS, candidates=SOLO), 1, SR, defaults()["safety"])
        from sonic_bin.nodes.evolution import NodesEvolution
        sess = types.SimpleNamespace(engine=types.SimpleNamespace(piece=self.inst), cfg={})
        self.ev = NodesEvolution(sess, {}, root=self.root, style="idm")   # idm takes everyone

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_a_style_s_own_population_starts_from_the_living_that_fit_it(self):
        from sonic_bin.evo.population import Population
        from sonic_bin.nodes.evolution import style_root
        from sonic_bin.nodes.styles import fits_style
        from sonic_bin.evo import genome as GN
        drone = dict(TestStyleFit.melody(None, 0.05, 1500.0), id="drone")   # slow and long: no chip part
        GN.save(GN.validate(drone)[0], self.root / "genomes" / "drone.toml")
        st = json.loads((self.root / "state.json").read_text())
        st["living"].append("drone")
        st["votes"] = {"text": 2, "drone": 1}
        (self.root / "state.json").write_text(json.dumps(st))
        root = style_root("chip", self.root)
        want = [gid for gid in st["living"] if fits_style(GN.load(self.root / "genomes" / f"{gid}.toml"), "chip")]
        self.assertTrue(0 < len(want) < len(st["living"]), want)      # the fixture has both kinds
        pop = Population(root)
        self.assertEqual(pop.state["living"], want)
        self.assertEqual(sorted(p.stem for p in (root / "founders").glob("*.toml")), sorted(want))
        self.assertTrue(all(pop.lineage[gid]["parents"] == [] for gid in want))   # founders of its own line
        self.assertEqual(pop.state["votes"], {"text": 2})
        self.assertEqual(pop.next_id(), "c00001")                       # never clashes with evo/'s ids
        (root / "genomes" / f"{want[0]}.toml").unlink()
        style_root("chip", self.root)                                   # seeded once only
        self.assertFalse((root / "genomes" / f"{want[0]}.toml").exists())
        self.assertEqual(json.loads((self.root / "state.json").read_text())["living"], st["living"])  # evo/ untouched

    def test_a_style_s_breeder_keeps_only_offspring_that_fit_it(self):
        from sonic_bin.evo.breeder import accept_child
        from sonic_bin.evo.population import Population
        from sonic_bin.nodes.evolution import style_root
        pop = Population(style_root("chip", self.root))
        F = {"gate": 1, "total": 0.9, "notes": []}
        drone = TestStyleFit.melody(None, 0.05, 1500.0)                 # slow and long: no chip part
        busy = TestStyleFit.melody(None, 0.9, 30.0)
        for g, want in ((drone, "rejected"), (busy, "living")):
            g = dict(g, id=pop.next_id(), generation=1)
            self.assertEqual(accept_child(pop, g, [], [], F, {"min_fitness": 0.3}, set())[4], want)
        self.assertIn("plays no part in the chip style", pop.lineage["c00001"]["fitness"][0]["notes"])

    def test_a_save_votes_in_the_population_each_organism_lives_in(self):
        from sonic_bin.evo.review import take_inbox
        import queue
        g = self.inst.ctx.state.group
        self.ev.inq = queue.Queue()
        self.ev.vote_combo(g, 2)
        sent = list(self.ev.inq.queue)
        here = [g.nodes[r].gid for r in NODES if g.nodes[r].gid in self.ev._lineage()]
        there = [g.nodes[r].gid for r in NODES if g.nodes[r].gid not in self.ev._lineage()]
        self.assertTrue(here and there, (here, there))
        self.assertEqual([m[1:3] for m in sent], [(gid, 2) for gid in here])
        self.assertEqual([m[1:3] for m in take_inbox(self.root)], [(gid, 2) for gid in there])   # evo/'s, next start

    def test_only_living_organisms_that_play_the_part_differently_are_offered(self):
        g = self.inst.ctx.state.group
        for _ in range(10):        # twin sounds like automaton; beat has no melody; lattice plays texture already
            gid, node, info = self.ev.newcomer(g, "melody")
            self.assertEqual((gid, node.role, info), ("text", "melody", {"parents": ["logistic"], "generation": 4}))
        self.assertIsNone(self.ev.newcomer(g, "bass"))     # no living organism plays bass: the swap waits
        g.offers["texture"] = ("text", None, {})            # one organism, one place: text is offered elsewhere
        self.assertIsNone(self.ev.newcomer(g, "melody"))

    def test_newcomers_fit_the_group_s_style(self):
        g = self.inst.ctx.state.group
        (self.root / "style_tags.toml").write_text('text = ["idm"]\n')
        g.style_name = "ambient"
        self.assertIsNone(self.ev.newcomer(g, "melody"))    # text is tagged idm only
        g.style_name = "idm"
        self.assertEqual(self.ev.newcomer(g, "melody")[0], "text")

    def test_a_due_node_gets_an_offer_from_the_main_loop(self):
        g = self.inst.ctx.state.group
        self.ev.poll()
        self.assertEqual(g.offers, {n: None for n in NODES})   # nobody due yet
        g.want["melody"] = True
        self.ev.rate = 0.9
        self.ev.poll()
        self.assertEqual(g.offers["melody"][0], "text")
        self.assertEqual(g.rate, 0.9)


class TestStyles(unittest.TestCase):
    """Stage 4: idm, ambient and chip (sonic_bin/nodes/group.py STYLES, sonic_bin/nodes/styles.py)."""

    def test_each_style_starts_in_its_own_tempo_range(self):
        self.assertEqual(G.STYLE_ORDER, ("idm", "ambient", "chip"))
        for name in G.STYLE_ORDER:
            m = build_group(FOUNDERS, style=name, candidates=SOLO)
            lo, hi = STYLES[name]["bpm"]
            self.assertTrue(lo <= m.BPM <= hi, (name, m.BPM))
        self.assertLess(STYLES["ambient"]["bpm"][1], STYLES["idm"]["bpm"][0])     # ambient is slower
        # (ambient held its chords longer than chip until 5 Dec; Ben then asked for a change about every 30 s)
        with self.assertRaises(ValueError):
            build_group(FOUNDERS, style="polka", candidates=SOLO)

    def test_a_setting_in_config_changes_one_part_of_a_style(self):
        b = G.style_blocks({"chip": {"bpm": [150, 170], "gains_db": {"melody": -2.0}}})
        self.assertEqual(b["chip"]["bpm"], (150, 170))
        self.assertEqual(b["chip"]["gains_db"], {"harmony": -4.0, "texture": -3.0, "melody": -2.0})
        self.assertEqual(b["ambient"], STYLES["ambient"])
        self.assertEqual(STYLES["chip"]["bpm"], (120.0, 160.0))                   # the table itself is untouched
        m = build_group(FOUNDERS, style="chip", candidates=SOLO, styles={"chip": {"start_bpm": 155.0}})
        self.assertEqual(m.BPM, 155.0)

    def test_chip_keeps_a_kick_and_snare_grid_and_ambient_a_heartbeat(self):
        g = G.load_genome("chip")
        four = G.node_genome(g, "pulse", 140.0, 16, 0.0, pulse="four")["layer"]
        kick, snare = four
        self.assertEqual(kick["pattern"], {"kind": "every", "n": 4, "offset": 0})        # every beat
        self.assertEqual(snare["voice"], "noise")
        self.assertEqual(snare["pattern"], {"kind": "every", "n": 8, "offset": 4})       # 2 and 4
        beat = G.node_genome(g, "pulse", 72.0, 16, 0.0, pulse="heartbeat")["layer"]
        self.assertEqual(len(beat), 1)
        self.assertEqual(beat[0]["pattern"], {"kind": "every", "n": 8, "offset": 0})     # every other beat
        self.assertEqual(G.node_genome(g, "pulse", 120.0, 16, 0.0)["layer"][0]["pattern"],
                         [L for L in g["layer"] if L["voice"] == "kick"][0]["pattern"])  # idm: its own

    def test_with_chip_only_y_stays_in_chip(self):
        m = build_group(FOUNDERS, style="chip", candidates=SOLO, seed=2, order=["chip"])
        inst = PieceInstance(m, 3, SR, defaults()["safety"])
        g = inst.ctx.state.group
        self.assertEqual((g.cycle_style(), g.next_style), ("chip", None))
        render(inst, 2.0, sr=SR, capture_pre=False)
        self.assertEqual((g.style_name, g.view["styles"]), ("chip", ["chip"]))      # the page shows no Y

    def test_y_asks_for_the_next_style_and_it_starts_on_a_4_bar_line(self):
        m = build_group(FOUNDERS, candidates=SOLO, seed=2)
        inst = PieceInstance(m, 3, SR, defaults()["safety"])
        g = inst.ctx.state.group
        self.assertEqual((g.cycle_style(), g.cycle_style(), g.cycle_style()), ("ambient", "chip", "idm"))
        self.assertIsNone(g.next_style)                     # all the way round: stay
        g.cycle_style()
        r = render(inst, 20.0, sr=SR, capture_pre=False)
        bar = SR * 60.0 * 4 / m.BPM
        style = [e for e in r.events if e[1] == "style"]
        self.assertEqual([e[2] for e in style], ["idm", "ambient"])        # said at the start (for TD), then the change
        first_bar = min(e[0] for e in r.events if e[1] == "score")
        self.assertAlmostEqual((style[1][0] - first_bar) / bar, 4.0, places=3)       # bar 4, the first line
        self.assertEqual(g.style_name, "ambient")
        self.assertEqual(g.p._engine.transport.bpm, STYLES["ambient"]["start_bpm"])
        self.assertEqual(g.chord_s, STYLES["ambient"]["chord_s"])
        self.assertTrue(all(L["level"] == 0.0 for L in g.nodes["pulse"].layers))     # ambient's pulse is silent
        self.assertIsNone(g.next_style)
        self.assertEqual(g.view["style"], "ambient")

    @unittest.skipIf(HEADLESS, "the nodes piece starts from organisms in evo/, which stays on the Mac (SONIC_BIN_HEADLESS)")
    def test_run_py_nodes_style_chooses_the_starting_style(self):
        import os
        from sonic_bin.engine.piece import load_module
        with mock.patch.dict(os.environ, {"SONICBIN_NODES_STYLE": "chip"}):
            m = load_module("nodes")
        self.assertEqual((m.STYLE, m.BPM), ("chip", STYLES["chip"]["start_bpm"]))

    def test_band_limited_squares_alias_far_less(self):
        from sonic_bin.dsp.oscillators import _wave
        f, n = 3517.0, 1 << 15                              # a high chip step: its 7th harmonic folds back
        phase = np.arange(n) * f / SR
        win = np.hanning(n)
        bins = np.fft.rfftfreq(n, 1 / SR)
        harm = np.zeros(bins.size, bool)
        for k in range(1, int(SR / 2 / f) + 1, 2):         # the square's own odd harmonics
            harm |= np.abs(bins - k * f) < 40.0
        def alias_db(dt):
            spec = np.abs(np.fft.rfft(_wave(phase, "square", 0.5, np.empty(n), dt) * win)) ** 2
            return 10 * np.log10(spec[~harm].sum() / spec[harm].sum())
        naive, bl = alias_db(0.0), alias_db(f / SR)
        self.assertGreater(naive - bl, 10.0, (naive, bl))   # at least 10 dB less folded energy


class TestBuild(unittest.TestCase):
    """The build-up (a style's arc.enter, 5 Dec): the parts come in one by one on their bars, each
    fading in over the style's fade_bars; a part on bar 0 fades in from the start."""

    def group(self, style):
        inst = PieceInstance(build_group(FOUNDERS, style=style, candidates=SOLO), 1, SR, defaults()["safety"])
        return inst, inst.ctx.state.group

    def waiting(self):
        enter = G.style_objects()["ambient"].arc.enter
        return enter, sorted((r for r in enter if enter[r] > 0), key=enter.get)

    def test_ambient_brings_its_parts_in_on_their_bars_and_its_pulse_is_silent(self):
        enter, later = self.waiting()
        self.assertEqual(sorted(enter), sorted(NODES))
        self.assertGreaterEqual(len(later), 2)
        m = build_group(FOUNDERS, style="ambient", candidates=SOLO)
        _, r = play(m, 45.0)
        bars = [e[0] for e in r.events if e[1] == "nodes"]                       # bar lines from bar 1 on
        enters = [(e[0], e[2]) for e in r.events if e[1] == "enter"]
        self.assertEqual([n for _, n in enters], later)
        slot = {name: i for i, name in enumerate(m.LAYERS)}
        onsets = [(e[0], e[2]) for e in r.events if e[1] == "onset"]
        for t, n in enters:
            self.assertEqual(t, bars[enter[n] - 1], n)                           # on its own bar line
            mine = {slot[x] for x in G.SLOTS[n] if x in slot}
            self.assertFalse([1 for at, li in onsets if li in mine and at < t], n)   # silent until then
        self.assertTrue(all(L["level"] == 0.0 for L in m.SPEC.pulse_node(FOUNDERS["pulse"], "silent", 0.0).layers))

    def test_a_part_fades_in_over_fade_bars_and_the_ecosystem_waits_for_it(self):
        _, g = self.group("ambient")
        g.p._engine = types.SimpleNamespace(events=types.SimpleNamespace(emit=lambda e: None))   # no engine here
        enter, later = self.waiting()
        arc, r = g.style.arc, later[0]
        at = enter[r]
        self.assertFalse(g.playing[r])
        g._build(at - 1)
        self.assertIsNone(g.entered[r])
        self.assertIsNone(g.entered[later[-1]])                                  # the last waits too
        levels = []
        for bar in range(at, at + arc.fade_bars + 2):
            g._build(bar)
            levels.append(g.fade_db[r])
        self.assertEqual(levels[0], -G.FADE_DB)                                 # comes in well down ...
        self.assertEqual(levels, sorted(levels))                                 # ... rises bar by bar ...
        self.assertEqual(levels[arc.fade_bars:], [0.0, 0.0])                     # ... to its level
        self.assertTrue(g.playing[r])
        _, g = self.group("ambient")
        g.p._engine = types.SimpleNamespace(events=types.SimpleNamespace(emit=lambda e: None))
        g._build(0)
        self.assertTrue(all(g.playing[n] and g.fade_db[n] == 0.0 for n in NODES if enter[n] == 0))   # openers: at their level

    def test_a_style_without_a_build_plays_everyone_from_the_start(self):
        _, g = self.group("chip")
        self.assertTrue(all(g.playing[r] for r in NODES))
        inst, g = self.group("ambient")
        self.assertEqual(g.cycle_style(), "chip")                                # Y mid-build: chip from bar 4
        r = render(inst, 20.0, sr=SR, capture_pre=False)
        self.assertEqual(g.style_name, "chip")
        self.assertEqual([e[2] for e in r.events if e[1] == "enter"], self.waiting()[1])   # the waiting ones at once
        self.assertTrue(all(g.entered[n] is not None and g.fade_db[n] == 0.0 for n in NODES))


class TestStyleFit(unittest.TestCase):
    """Which organisms' parts can play in a style: measured from the genome, a hand tag wins."""

    def melody(self, p, length_ms):
        return {"id": "x", "tuning": {"root_hz": 220.0},
                "layer": [{"name": "m", "voice": "blip", "level": 0.2, "length_ms": length_ms,
                           "pattern": {"kind": "prob", "p": p}}]}

    def test_dense_short_notes_are_chip_not_ambient_and_slow_long_ones_the_reverse(self):
        from sonic_bin.nodes import styles as S
        busy, slow = self.melody(0.9, 30.0), self.melody(0.05, 1500.0)
        self.assertEqual(S.measure(busy, "melody")["density"], 7.2)
        self.assertEqual([s for s in G.STYLE_ORDER if S.fits("x", busy, "melody", s, {})], ["idm", "chip"])
        self.assertEqual([s for s in G.STYLE_ORDER if S.fits("x", slow, "melody", s, {})], ["idm", "ambient"])
        self.assertIsNone(S.measure(busy, "bass"))
        self.assertFalse(S.fits("x", busy, "bass", "idm", {}))           # no such part, no style

    def test_a_hand_tag_wins(self):
        from sonic_bin.nodes import styles as S
        busy = self.melody(0.9, 30.0)
        self.assertTrue(S.fits("x", busy, "melody", "ambient", {"x": ["ambient"]}))
        self.assertFalse(S.fits("x", busy, "melody", "idm", {"x": ["ambient"]}))
        d = Path(tempfile.mkdtemp())
        try:
            (d / "style_tags.toml").write_text('g00895 = ["idm", "chip"]\n')
            self.assertEqual(S.tags(d / "style_tags.toml"), {"g00895": ["idm", "chip"]})
            self.assertEqual(S.tags(d / "none.toml"), {})
        finally:
            shutil.rmtree(d)


class TestRoom(unittest.TestCase):
    """Depth is the echo and the room, nothing else (no bed, pulse or texture since 5 Dec)."""

    def one_click(self):
        m = types.ModuleType("one_click")
        m.NAME, m.BPM, m.STEPS_PER_BAR, m.LAYERS = "one click", 120, 8, ["c"]

        def step(p):
            if p.bar == 0 and p.step_in_bar == 0:
                p.click("c", 0.9)
        m.step = step
        return PieceInstance(m, 1, SR, defaults()["safety"])

    def test_echo_and_room_ring_and_nothing_else_plays(self):
        def level(r, a, b):
            x = r.audio[int(a * SR):int(b * SR)].astype(float)
            return 20 * np.log10(np.sqrt((x ** 2).mean()) + 1e-12)
        space = render(self.one_click(), 7.0, sr=SR, depth=True, capture_pre=False, preroll=0.0)
        dry = render(self.one_click(), 7.0, sr=SR, depth=False, capture_pre=False, preroll=0.0)
        self.assertLess(level(dry, 0.5, 1.0), -150.0)         # the click alone is over in milliseconds ...
        self.assertGreater(level(space, 0.5, 1.0), -100.0)    # ... its echo and room ring on
        self.assertLess(level(space, 6.0, 7.0), -100.0)       # ... and die away: no bed, pulse or grains


if __name__ == "__main__":
    unittest.main()
