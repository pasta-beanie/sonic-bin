"""The ambient group (sonic_bin/nodes/group.py, 5 Dec; the chip group's tests are at git tag
before-retire-chip): four components from four organisms on one soundscape, the same at any block
size; the drone a pedal, the pad above it and voice-led; newcomers crossfade in; worlds change on a
bar line; the population is seeded from the founders and newcomers come from it."""
import json
import math
import shutil
import tempfile
import types
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.evo import genome as GN
from sonic_bin.evo.organism import PadPart
from sonic_bin.nodes import evolution as NE
from sonic_bin.nodes.group import ROLES, SLOTS, build_group, load_genome
from sonic_bin.tools.offline import render

SR = 48000
FOUNDERS = {"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"}
SOLO = {r: [] for r in ROLES}


def group(style="ambient", donors=FOUNDERS, candidates=SOLO, rate=0.0, seed=1):
    inst = PieceInstance(build_group(donors, style=style, candidates=candidates, rate=rate, seed=seed), seed, SR,
                         defaults()["safety"])
    return inst, inst.ctx.state.group


class TestGroup(unittest.TestCase):
    def test_the_same_at_any_block_size(self):
        outs = []
        for block in (256, 512):
            inst, _ = group()
            r = render(inst, 30.0, sr=SR, block=block, capture_pre=False, depth=True)
            outs.append(np.asarray(r.audio, np.float64))
        self.assertTrue(np.allclose(outs[0], outs[1], atol=1e-5), float(np.abs(outs[0] - outs[1]).max()))
        self.assertGreater(float(np.abs(outs[0][int(20 * SR):]).max()), 0.01)        # it plays

    def test_the_four_come_in_as_the_world_says(self):
        inst, g = group()
        r = render(inst, 40.0, sr=SR, capture_pre=False)
        entered = {e[2]: e[0] / SR for e in r.events if e[1] == "enter"}
        self.assertEqual(set(entered), set(ROLES))
        for role in ROLES:
            self.assertAlmostEqual(entered[role], 4.0 * g.style.enter.get(role, 0), delta=1.01)
        self.assertEqual([e[2] for e in r.events if e[1] == "style"], ["ambient"])
        self.assertEqual(g.state("pad"), "playing")

    def test_the_drone_is_a_pedal_and_the_pad_stays_above_it(self):
        inst, g = group(seed=3)
        r = render(inst, 30.0, sr=SR, capture_pre=False)
        drone_voices = list(g.seats["drone"].node.part.held)
        chords = [e for e in r.events if e[1] == "chord"]
        self.assertGreaterEqual(len(chords), 1)
        p = g.p
        for _ in range(3):
            g.sc.move(p.now / p.sr)
            g._chord_change(4.0)
        self.assertEqual(g.seats["drone"].node.part.held, drone_voices)       # the same voices: held through
        self.assertAlmostEqual(g.seats["drone"].node.part.hz, g.sc.root * 2 ** g.seats["drone"].node.genome["drone"]["octave"])
        self.assertTrue(all(f >= PadPart.FLOOR_HZ for f in g.seats["pad"].node.part.hz))

    def test_a_shared_chord_tone_holds_through_a_change(self):
        inst, g = group(seed=2)
        render(inst, 20.0, sr=SR, capture_pre=False)
        pad = g.seats["pad"].node.part
        kept = 0
        for _ in range(6):
            old = {id(v) for v in pad.held}
            g.sc.move(g.p.now / g.p.sr)
            g._chord_change(4.0)
            kept += sum(1 for v in pad.held if id(v) in old)
        self.assertGreater(kept, 0)                          # voice-leading: common tones are not re-struck

    def test_a_newcomer_crossfades_in_and_a_new_drone_retunes_everyone(self):
        from unittest import mock
        cands = {"drone": ["nebula", "abyss"], "pad": [], "texture": [], "accents": []}
        inst, g = group(candidates=cands, rate=1.0)
        root0 = g.sc.root
        with mock.patch("sonic_bin.nodes.group.LIFE_BARS", (675, 23)):     # the old ~90 s, so 180 s holds a swap
            r = render(inst, 180.0, sr=SR, capture_pre=False)
        swaps = [e for e in r.events if e[1] == "swap"]
        self.assertTrue(swaps)
        self.assertEqual((swaps[0][2], swaps[0][3], swaps[0][4]), ("drone", "nebula", "abyss"))
        # 6 Dec: the new drone's key is its own moved to the nearest related one (same, a fourth or a fifth)
        steps = round(12 * math.log2(g.sc.root / root0)) % 12
        self.assertIn(steps, (0, 5, 7))
        self.assertAlmostEqual(g.sc.root, g.seats["drone"].node.genome["tuning"]["root_hz"], places=3)

    def test_a_new_drone_moves_the_key_by_a_fourth_or_a_fifth(self):
        from sonic_bin.nodes.key import on_grid, related_root
        self.assertAlmostEqual(related_root(41.2, 65.41), 61.8, delta=0.1)      # 5 Dec: 41 -> 65 Hz became a fifth
        self.assertAlmostEqual(related_root(49.0, 47.5), 49.0)                  # a quarter tone away: stays
        self.assertAlmostEqual(on_grid(47.5), 46.25, places=2)

    def test_y_moves_to_the_next_world_on_a_bar_line(self):
        inst, g = group()
        render(inst, 6.0, sr=SR, capture_pre=False)
        self.assertEqual(g.cycle_style(), "deep_space")
        r = render(inst, 6.0, sr=SR, capture_pre=False)
        styles = [e for e in r.events if e[1] == "style"]
        self.assertEqual([e[2] for e in styles], ["deep_space"])
        self.assertEqual(round(styles[0][0] / SR) % 4, 0)
        self.assertEqual(g.style_name, "deep_space")
        v = json.loads(json.dumps(g.view))                   # what the page and TouchDesigner read
        self.assertEqual(set(v["nodes"]), set(ROLES))
        self.assertEqual(set(v["layers"]), {n for r in ROLES for n in SLOTS[r]})

    def test_a_world_picked_by_name_comes_in_on_a_bar_line(self):
        inst, g = group()
        render(inst, 6.0, sr=SR, capture_pre=False)
        self.assertEqual(g.ask_style("nowhere"), "ambient")          # an unknown name changes nothing
        self.assertEqual(g.ask_style("dark_void"), "dark_void")      # past deep_space, straight there
        render(inst, 6.0, sr=SR, capture_pre=False)
        self.assertEqual(g.style_name, "dark_void")
        self.assertEqual(g.ask_style("dark_void"), "dark_void")      # the one playing: nothing queued
        self.assertIsNone(g.next_style)


class TestWorldBeds(unittest.TestCase):
    """The world's field bed and washes (nodes/beds.py), with a stand-in player: no render."""

    class Voice:
        def __init__(self, log, what):
            self.log, self.what = log, what

        def release(self, now, n):
            self.log.append(("release", self.what))

        def level_to(self, now, lv, sr):
            pass

    def player(self, log):
        V = TestWorldBeds.Voice
        return types.SimpleNamespace(
            now=0, sr=8000,
            field=lambda layer, name, amp, attack_ms: (log.append(("bed", name)), V(log, "bed"))[1],
            held_buffer=lambda layer, buf, amp, band, attack_ms, delay, drift: (
                log.append(("wash", layer, delay)), V(log, "wash"))[1])

    def test_the_bed_comes_and_goes_with_the_world_and_the_texture(self):
        from sonic_bin.nodes.beds import WorldBeds
        from sonic_bin.styles import REGISTRY
        log = []
        b = WorldBeds(self.player(log), 1, 8.0)
        plain = GN.validate(load_genome("frost"))[0]                 # no recording of its own
        own = {**plain, "texture": {**plain["texture"], "field": "forest", "field_level": 0.3}}
        drone = GN.validate(load_genome("nebula"))[0]
        b.apply(REGISTRY["organic_rain"], drone, plain, lambda r: 0)
        b.apply(REGISTRY["organic_rain"], drone, plain, lambda r: 0)     # nothing changed: nothing new
        self.assertEqual(log, [("bed", "forest")])
        b.apply(REGISTRY["organic_rain"], drone, own, lambda r: 0)       # the texture brings its own
        self.assertEqual(log[-1], ("release", "bed"))
        self.assertIsNone(b.bed)

    def test_a_wash_waits_for_the_part_it_follows(self):
        from sonic_bin.nodes.beds import WorldBeds, prepare
        from sonic_bin.styles import REGISTRY
        log = []
        b = WorldBeds(self.player(log), 1, 8.0)
        drone = GN.validate(load_genome("nebula"))[0]
        amb = {"ambient": REGISTRY["ambient"]}
        prepare(amb, drone, 8000, 1)
        b.apply(amb["ambient"], drone, GN.validate(load_genome("frost"))[0], lambda r: 1234 if r == "pad" else 0)
        self.assertEqual(log, [("wash", "pad", 1234)])                  # ambient's wash follows the pad in
        moved = {**drone, "tuning": {**drone["tuning"], "root_hz": drone["tuning"]["root_hz"] * 1.5}}
        prepare(amb, moved, 8000, 1)
        b.apply(amb["ambient"], moved, GN.validate(load_genome("frost"))[0], lambda r: 0)
        self.assertEqual(log[1:], [("release", "wash"), ("wash", "pad", 0)])   # a new drone: a new wash

    def test_a_wash_built_in_the_background_comes_in_after_a_change(self):
        """6 Dec review: a change whose wash wasn't built yet (another sample rate) left the old one
        playing for good; once the new one is built it comes in."""
        import time
        from sonic_bin.nodes.beds import WorldBeds, prepare
        from sonic_bin.styles import REGISTRY
        log = []
        b = WorldBeds(self.player(log), 1, 8.0)
        sc = types.SimpleNamespace(knob=lambda t, r: 1.0)
        drone = GN.validate(load_genome("nebula"))[0]
        texture = GN.validate(load_genome("frost"))[0]
        amb = {"ambient": REGISTRY["ambient"]}
        prepare(amb, drone, 8000, 1)
        b.apply(amb["ambient"], drone, texture, lambda r: 0)
        moved = {**drone, "tuning": {**drone["tuning"], "root_hz": drone["tuning"]["root_hz"] * 1.25}}
        b.apply(amb["ambient"], moved, texture, lambda r: 0)        # not built: built in the background
        self.assertEqual(log, [("wash", "pad", 0)])                 # the old one plays on meanwhile
        until = time.monotonic() + 60
        while len(log) < 3 and time.monotonic() < until:
            time.sleep(0.05)
            b.tick(sc, 0.0)
        self.assertEqual(log[1:], [("release", "wash"), ("wash", "pad", 0)])


class TestPicture(unittest.TestCase):
    """The TD loop: a busy picture brings the accents more often, a still one less; none offline."""
    def accents(self, picture):
        from unittest import mock
        from sonic_bin.engine.piece import Context
        inst = PieceInstance(build_group(FOUNDERS, candidates=SOLO), 1, SR, defaults()["safety"])
        with mock.patch.object(Context, "picture", lambda self: picture):
            r = render(inst, 240.0, sr=SR, capture_pre=False)
        acc = {inst.layer(n).index for n in SLOTS["accents"]}
        return sum(1 for e in r.events if e[1] == "onset" and e[2] in acc), inst.ctx.state.group.view["motion"]

    def test_the_picture_moves_how_often_accents_come(self):
        calm, _ = self.accents({"motion": 0.0, "weight": 1.0})
        usual, m0 = self.accents(None)
        busy, m1 = self.accents({"motion": 1.0, "weight": 1.0})
        self.assertEqual(m0["activity"], 1.0)                      # offline: no picture, as bred
        self.assertAlmostEqual(m1["activity"], 2.0, places=2)
        self.assertLess(calm, usual)
        self.assertGreater(busy, usual * 1.4)
        unlinked, _ = self.accents({"motion": 1.0, "weight": 0.0})
        self.assertEqual(unlinked, usual)                           # the loop off: nothing changes


class TestPopulation(unittest.TestCase):
    def setUp(self):
        self.main = Path(tempfile.mkdtemp())
        (self.main / "founders" / "chip").mkdir(parents=True)
        for gid in ("nebula", "moss", "abyss"):
            GN.save(load_genome(gid), self.main / "founders" / f"{gid}.toml")
        (self.main / "founders" / "chip" / "old.toml").write_text('kind = "chip"\n')

    def tearDown(self):
        shutil.rmtree(self.main, ignore_errors=True)

    def test_the_population_is_seeded_from_the_ambient_founders_once(self):
        root = NE.style_root("deep_space", self.main)        # every world: one population
        self.assertEqual(root, self.main / "styles" / "ambient")
        st = json.loads((root / "state.json").read_text())
        self.assertEqual(sorted(st["living"]), ["abyss", "moss", "nebula"])
        self.assertEqual(st["prefix"], "a")
        lin = json.loads((root / "lineage.json").read_text())
        self.assertEqual(lin["moss"]["generation"], 0)
        st["living"].remove("moss")
        (root / "state.json").write_text(json.dumps(st))
        NE.style_root("ambient", self.main)                  # already there: left as it is
        self.assertNotIn("moss", json.loads((root / "state.json").read_text())["living"])

    def test_the_opening_takes_a_different_living_organism_for_each_node(self):
        for seed in range(5):
            o = NE.opening("ambient", {}, main=self.main, rng=np.random.default_rng(seed))
            self.assertEqual(set(o), set(ROLES))
            self.assertEqual(len(set(o[r] for r in ("drone", "pad", "texture"))), 3)

    def test_a_part_key_tells_parts_apart(self):
        a, b = load_genome("nebula"), load_genome("abyss")
        self.assertNotEqual(NE.part_key(a, "pad"), NE.part_key(b, "pad"))
        c = json.loads(json.dumps(a))
        c["accents"]["per_min"] = 9.0
        self.assertEqual(NE.part_key(a, "pad"), NE.part_key(c, "pad"))
        self.assertNotEqual(NE.part_key(a, "accents"), NE.part_key(c, "accents"))
        c["tuning"]["root_hz"] = 50.0
        self.assertNotEqual(NE.part_key(a, "drone"), NE.part_key(c, "drone"))   # the drone carries the key

    def test_a_newcomer_is_living_sounds_different_and_is_not_already_playing(self):
        from sonic_bin.nodes.console import Console
        NE.style_root("ambient", self.main)
        inst, g = group(donors={"drone": "nebula", "pad": "moss", "texture": "abyss", "accents": "moss"})
        c = Console(lambda: inst)
        ev = NE.NodesEvolution(c, {}, root=self.main)
        self.assertIsNone(ev.newcomer("pad", "moss", c.here()))   # all three living already play somewhere
        g.seats["texture"].node.gid = "x"                        # abyss leaves the texture: free to come in
        gid, genome, info = ev.newcomer("pad", "moss", c.here())
        self.assertEqual(gid, "abyss")
        self.assertTrue(c.offer("pad", gid, genome, info))  # the console builds it, off the audio thread
        self.assertEqual(g.seats["pad"].offer.gid, "abyss")
        self.assertEqual(g.seats["pad"].offer.node.role, "pad")
        self.assertIn("abyss", c.here())                    # offered: no longer free elsewhere

    def test_a_part_the_same_or_nearly_is_no_change(self):
        from sonic_bin.evo.view import same_part
        a = load_genome("nebula")
        c = json.loads(json.dumps(a))
        self.assertTrue(same_part(a, c, "pad"))
        c["pad"]["bright"] = float(c["pad"]["bright"]) + 0.001             # a hair's difference: still the same
        self.assertTrue(same_part(a, c, "pad"))
        self.assertFalse(same_part(a, load_genome("abyss"), "pad"))
        self.assertFalse(same_part(None, a, "pad"))


if __name__ == "__main__":
    unittest.main()
