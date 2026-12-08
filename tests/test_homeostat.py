"""The homeostat steward (nodes/homeostat.py): nothing in range, a random rewire after the grace period,
settling, the swap as a last resort, brightness alone, shadow, the coupling, the parts' ring, and the
engine's side (untouched until a rewire; a level that glides)."""
import math
import types
import unittest
from unittest import mock

import numpy as np

from sonic_bin.nodes import homeostat as H
from sonic_bin.nodes import steward as S

SR = 8000
RANGES = {"drone": {"loud_db": (-37.0, -27.0), "bright_hz": (47.0, 60.0)},
          "pad": {"loud_db": (-40.0, -30.0), "bright_hz": (230.0, 340.0)},
          "texture": {"loud_db": (-41.0, -29.0), "bright_hz": (330.0, 610.0)}}
OK = {"drone": {"loud_db": -32.0, "bright_hz": 53.0}, "pad": {"loud_db": -35.0, "bright_hz": 280.0},
      "texture": {"loud_db": -35.0, "bright_hz": 470.0}, "accents": {"loud_db": None, "bright_hz": None}}
MIX = {"level_db": -25.0, "peak_db": -8.0, "lowmid_db": -4.0, "movement": 2.8}


def row(**over):
    """A check's part measures: OK, with e.g. pad={"loud_db": -20.0} laid over."""
    return {r: {**OK[r], **over.get(r, {})} for r in OK}


class FakeGroup:
    def __init__(self):
        self.seats = {r: types.SimpleNamespace(playing=True, offer=None, age=100,
                                               node=types.SimpleNamespace(gid=f"{r}0", genome={r: {"level": 0.3}}))
                      for r in H.ROLES}
        self.sc = types.SimpleNamespace(root=36.7)
        self.chords, self.swaps, self.wired = [], [], []

    def here(self):
        return {s.node.gid for s in self.seats.values()}

    def silent(self, r):
        return None

    def offer(self, r, gid, g, info=None):
        self.seats[r].offer = (gid, g)

    def kick(self, r, gid):
        s = self.seats[r]
        gid2, g = s.offer
        self.swaps.append((r, s.node.gid, gid2))
        s.node = types.SimpleNamespace(gid=gid2, genome=g)
        s.offer, s.age = None, 0

    def wire(self, r, level_db, send):
        self.wired.append((r, level_db, send))


def pool():
    return {r: {f"{r}{i}": {r: {"level": 0.1 * i}} for i in range(1, 4)} for r in H.ROLES}


def drive(h, g, rows, start=100.0, step=4.0):
    """One check a bar; rows: the parts' measures for each check (a function of the group, or a dict)."""
    it = iter(rows)
    cur = {}

    def parts_m(x, sr):
        return dict(cur["row"][cur["roles"].pop(0)])

    t = start
    with mock.patch.object(H, "part_measures", parts_m), mock.patch.object(S, "measures", lambda x, sr: dict(MIX)):
        for r in it:
            cur["row"] = r(g) if callable(r) else r
            cur["roles"] = list(H.ROLES)
            h.check(t, np.zeros((10, 2)), SR, g, np.zeros((int(64 * SR), 4), np.float32))
            for s in g.seats.values():
                s.age += 1
            t += step
    return t


def whats(h):
    return [e["what"] for e in h.log]


class TestHomeostat(unittest.TestCase):
    def make(self, mode="act", seed=1):
        return H.Homeostat(pool(), mode=mode, seed=seed, ranges=RANGES)

    def test_in_range_nothing_happens_and_a_silent_part_is_not_judged(self):
        h, g = self.make(), FakeGroup()
        drive(h, g, [row()] * 60)
        self.assertEqual(h.log, [])
        self.assertEqual(g.wired, [])                   # never rewired: the engine is never told anything
        self.assertEqual(g.swaps, [])
        drive(h, g, [row(pad={"loud_db": None, "bright_hz": None})] * 40, start=400.0)   # the pad silent: a state
        self.assertEqual(h.log, [])

    def test_a_short_departure_is_forgiven_and_a_long_one_is_rewired_at_random(self):
        h, g = self.make(), FakeGroup()
        loud = row(pad={"loud_db": -22.0})
        drive(h, g, [loud] * 8 + [row()] * 3 + [loud] * 8)        # 32 s out, back in, 32 s out: under the grace each time
        self.assertEqual(h.log, [])
        h, g = self.make(), FakeGroup()
        drive(h, g, [loud] * 13)                                    # 48 s out
        self.assertEqual(whats(h), ["rewire"])
        e = h.log[0]
        w = e["wiring"]
        self.assertEqual(e["role"], "pad")
        self.assertTrue(H.LEVEL_DB[0] <= w["level_db"] <= H.LEVEL_DB[1])
        self.assertTrue(0.5 <= w["send"] <= 2.0)
        self.assertIn(w["other"], ("drone", "texture", "accents"))
        self.assertTrue(abs(w["weight"]) <= H.COUPLE_MAX)
        self.assertIn("the pad was too loud", e["why"])
        self.assertIn("rewired", e["why"])
        self.assertEqual([x[0] for x in g.wired], ["pad"])         # only the part that left its range
        # blind: another seed, another wiring (a jump, not a correction worked out from the error)
        h2, g2 = self.make(seed=2), FakeGroup()
        drive(h2, g2, [loud] * 13)
        self.assertNotEqual(h2.log[0]["wiring"], w)

    def test_it_waits_then_settles_and_keeps_the_wiring(self):
        h, g = self.make(), FakeGroup()
        loud = row(pad={"loud_db": -22.0})
        drive(h, g, [loud] * 13 + [loud] * 7 + [row()] * 4)        # rewired, 28 s of waiting (nothing), then in range
        self.assertEqual(whats(h), ["rewire", "settled"])
        self.assertEqual(h.wiring["pad"].level_db, h.log[0]["wiring"]["level_db"])
        self.assertEqual(h.watch["pad"].fails, 0)
        self.assertEqual(g.swaps, [])

    def test_three_failed_rewires_then_the_swap_as_a_last_resort_kept_if_in_range(self):
        h, g = self.make(), FakeGroup()
        loud = row(pad={"loud_db": -22.0})

        def by_who(g):                                  # the newcomer sits in range; pad0 never does
            return row() if g.seats["pad"].node.gid != "pad0" else loud
        drive(h, g, [by_who] * 80)
        self.assertEqual(whats(h)[:6], ["rewire", "rewire", "rewire", "last resort", "audition", "keep"])
        self.assertEqual(len(g.swaps), 1)
        self.assertEqual(g.swaps[0][0], "pad")
        self.assertTrue(h.wiring["pad"].neutral())      # the newcomer starts from neutral wiring
        self.assertEqual(g.wired[-1], ("pad", 0.0, 1.0))
        times = [e["t"] for e in h.log if e["what"] == "rewire"]
        self.assertTrue(all(b - a >= H.WAIT_S for a, b in zip(times, times[1:])))

    def test_last_resort_reverts_when_the_newcomer_is_out_too(self):
        h, g = self.make(), FakeGroup()
        drive(h, g, [row(pad={"loud_db": -22.0})] * 90)
        w = whats(h)
        self.assertEqual(w[:6], ["rewire", "rewire", "rewire", "last resort", "audition", "revert"])
        self.assertEqual(g.seats["pad"].node.gid, "pad0")           # put back
        self.assertEqual(w.count("audition"), 1)                    # then left alone for the cooldown

    def test_brightness_alone_goes_straight_to_the_last_resort(self):
        h, g = self.make(), FakeGroup()

        def by_who(g):
            return row() if g.seats["texture"].node.gid != "texture0" else row(texture={"bright_hz": 900.0})
        drive(h, g, [by_who] * 50)
        self.assertEqual(whats(h)[:3], ["last resort", "audition", "keep"])
        self.assertNotIn("rewire", whats(h))
        self.assertEqual(g.wired, [])
        self.assertIn("no rewiring can change", h.log[0]["why"])

    def test_shadow_decides_and_touches_nothing(self):
        h, g = self.make(mode="shadow"), FakeGroup()
        drive(h, g, [row(pad={"loud_db": -22.0})] * 60)
        self.assertIn("rewire", whats(h))
        self.assertEqual(g.wired, [])
        self.assertEqual(g.swaps, [])

    def test_a_swap_puts_a_parts_wiring_back_to_neutral(self):
        h, g = self.make(), FakeGroup()
        loud = row(pad={"loud_db": -22.0})
        drive(h, g, [loud] * 13)
        self.assertFalse(h.wiring["pad"].neutral())
        g.seats["pad"].node = types.SimpleNamespace(gid="padX", genome={})      # its lifespan, or Ben's kick
        g.seats["pad"].age = 0
        drive(h, g, [loud] * 2, start=200.0)
        self.assertTrue(h.wiring["pad"].neutral())
        self.assertEqual(whats(h)[-1], "reset")
        self.assertEqual(g.wired[-1], ("pad", 0.0, 1.0))

    def test_coupling_moves_a_level_with_the_other_part_and_stays_in_bounds(self):
        h = self.make()
        h.wiring["pad"] = H.Wiring(level_db=-2.0, send=1.0, other="drone", weight=0.5)
        self.assertEqual(h.level_db("pad", row()), -2.0)                            # the drone on its middle (-32)
        self.assertEqual(h.level_db("pad", row(drone={"loud_db": -28.0})), 0.0)     # 4 dB over: +2
        self.assertEqual(h.level_db("pad", row(drone={"loud_db": -10.0})), 1.0)     # counted no further than 6 dB
        h.wiring["pad"] = H.Wiring(level_db=5.5, other="drone", weight=0.6)
        self.assertEqual(h.level_db("pad", row(drone={"loud_db": -10.0})), H.LEVEL_DB[1])
        self.assertEqual(h.level_db("pad", row(drone={"loud_db": None})), 5.5)      # the other silent: no pull


class TestEars(unittest.TestCase):
    def test_part_measures_hears_level_and_brightness(self):
        t = np.arange(4 * SR) / SR
        a = H.part_measures(0.05 * np.sin(2 * np.pi * 300 * t), SR)
        b = H.part_measures(0.10 * np.sin(2 * np.pi * 300 * t), SR)
        c = H.part_measures(0.05 * np.sin(2 * np.pi * 1200 * t), SR)
        self.assertAlmostEqual(b["loud_db"] - a["loud_db"], 6.02, places=1)
        self.assertAlmostEqual(a["bright_hz"], 300.0, delta=3.0)
        self.assertAlmostEqual(c["bright_hz"], 1200.0, delta=6.0)
        self.assertEqual(H.part_measures(np.zeros(4 * SR), SR), {"loud_db": None, "bright_hz": None})

    def test_outside(self):
        self.assertEqual(H.outside({"loud_db": -20.0, "bright_hz": 100.0}, RANGES["pad"]), [("loud_db", "high"), ("bright_hz", "low")])
        self.assertEqual(H.outside({"loud_db": None, "bright_hz": None}, RANGES["pad"]), [])
        self.assertEqual(H.outside({"loud_db": -20.0, "bright_hz": 100.0}, {}), [])    # no range (the accents): not judged

    def test_the_parts_ring_keeps_each_part_apart_and_reads_across_its_wrap(self):
        ring = H.PartRing(100, seconds=1.0)                         # 100 frames
        buf = np.zeros((16, 64, 2))
        parts = {"drone": [0], "pad": [1], "texture": [2, 3], "accents": [4]}
        k = 0
        for _ in range(5):                                          # 5 x 30 frames: wraps
            for i in range(5):
                buf[i, :30] = (i + 1) * 0.1 + k
            ring.write(buf, parts, 30)
            k += 1
        self.assertEqual(ring.written, 150)
        x = ring.last(0.6, 100)
        self.assertEqual(x.shape, (60, 4))
        np.testing.assert_allclose(x[-1], [0.1 + 4, 0.2 + 4, 0.3 + 0.4 + 8, 0.5 + 4], rtol=1e-6)
        np.testing.assert_allclose(x[0], [0.1 + 3, 0.2 + 3, 0.7 + 6, 0.5 + 3], rtol=1e-6)
        self.assertIsNone(ring.last(2.0, 100))

    def test_sentences_are_plain(self):
        e = {"what": "rewire", "role": "accents", "out": [("loud_db", "low")], "measures": {"loud_db": -50.0},
             "range": {"loud_db": [-40.0, -30.0]}, "for_s": 48.0, "fails": 2,
             "wiring": {"level_db": 3.5, "send": 0.71, "other": "drone", "weight": -0.3}}
        s = H.sentence(e)
        self.assertIn("the accents were too quiet for 48 s", s)
        self.assertIn("level +3.5 dB, room send x0.71, listening to the drone (-0.30)", s)
        self.assertNotIn("—", s)


class TestEngineSide(unittest.TestCase):
    def test_a_layers_trim_and_the_rooms_send(self):
        from sonic_bin.engine.depth import Depth
        from sonic_bin.engine.piece import Layer
        lay = Layer(0, "pad")
        lay.gain = 0.37
        self.assertEqual(lay.eff, 0.37)                 # untouched: exactly its gain
        lay.trim = 0.5
        self.assertEqual(lay.eff, 0.185)
        sr, n = 8000, 512
        x = np.zeros((n, 2))
        x[:, 0] = np.sin(np.arange(n) * 0.2)
        outs = []
        for sx in ({}, {"pad": 1.0}, {"pad": 2.0}):
            d = Depth(sr, n, {"reverb_send": {"events": 0.0, "pad": 0.5}, "delay_send": {"events": 0.0}})
            d.fade = 1.0
            d.send_x = sx
            for _ in range(20):
                out = d.process(x.copy(), 0, n, True, None, {"pad": x.copy()}).copy()
            outs.append(out)
        np.testing.assert_array_equal(outs[0], outs[1])             # x1: the same samples
        wet = lambda o: o - x * 10 ** (d.cfg["events_db"] / 20)     # noqa: E731
        self.assertAlmostEqual(float(np.abs(wet(outs[2])).sum() / np.abs(wet(outs[0])).sum()), 2.0, places=3)

    def test_the_four_sound_the_same_until_rewired_and_a_rewire_glides(self):
        from sonic_bin.tools.homeostat_run import LIKED, run

        class Push:
            """Rewire the drone 6 dB down at 4 s (as the homeostat would, through the group)."""
            def __init__(self):
                self.done = False

            def check(self, t, window, sr, group, parts):
                if t >= 4.0 and not self.done:
                    group.wire("drone", -6.0, 1.0)
                    self.done = True
        try:
            plain, sr, _, _ = run(LIKED, 10.0, seed=3)
        except Exception as ex:                         # the population's copy is not here
            self.skipTest(f"the saved four can't be built: {ex}")
        tapped, _, _, eng = run(LIKED, 10.0, seed=3, every=lambda t, parts: None)
        np.testing.assert_array_equal(plain, tapped)                # listening changes nothing
        self.assertIsNone(eng.wires)
        wired, _, g, eng = run(LIKED, 10.0, Push(), seed=3)
        np.testing.assert_array_equal(plain[:4 * sr], wired[:4 * sr])
        self.assertFalse(np.array_equal(plain[4 * sr:], wired[4 * sr:]))
        self.assertEqual(g.wires, {"drone": (-6.0, 1.0)})
        trim = eng.piece.layer("drone").trim
        self.assertTrue(10 ** (-6 / 20) < trim < 0.62)              # 6 s on: most of the way, still gliding
        step = np.abs(np.diff(wired[4 * sr - 64:4 * sr + 2048, 0])).max()
        self.assertLess(step, 4 * np.abs(np.diff(plain[4 * sr - 64:4 * sr + 2048, 0])).max() + 1e-4)   # no click


if __name__ == "__main__":
    unittest.main()
