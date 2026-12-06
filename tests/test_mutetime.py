"""How long Ben keeps an organism muted (sonic_bin/nodes/mutetime.py), and what the breeder makes of it."""
import json
import unittest

from sonic_bin.evo import mailbox as M
from sonic_bin.evo.population import score
from sonic_bin.nodes.mutetime import MIN_MUTED_S, MuteTime, share


def run(mt, playing, seconds, step=1.0):
    out = []
    for _ in range(int(seconds / step)):
        out += mt.tick(playing, step)
    return out


class TestMuteTime(unittest.TestCase):
    def test_a_stay_muted_halfway_is_reported_when_it_leaves(self):
        mt = MuteTime()
        four = {"drone": "a1", "texture": "t1"}
        mt.tick(four, 0.0)
        self.assertEqual(run(mt, four, 60), [])
        mt.mute("texture", True, "t1")
        self.assertEqual(run(mt, four, 60), [])
        out = mt.tick({"drone": "a1", "texture": "t2"}, 1.0)       # t1 leaves
        self.assertEqual(out, [("t1", 60.0, 120.0)])
        self.assertAlmostEqual(share(60.0, 120.0), 0.5)

    def test_a_newcomer_into_a_muted_part_is_not_blamed(self):
        mt = MuteTime()
        mt.tick({"texture": "t1"}, 0.0)
        mt.mute("texture", True, "t1")
        run(mt, {"texture": "t1"}, 30)
        out = run(mt, {"texture": "t2"}, 60)                        # t2 arrives muted: never heard
        self.assertEqual(out, [("t1", 30.0, 30.0)])
        self.assertEqual(mt.finish(), [])

    def test_a_quick_mute_and_a_long_gap_are_not_counted(self):
        mt = MuteTime()
        mt.tick({"pad": "p1"}, 0.0)
        mt.mute("pad", True, "p1")
        run(mt, {"pad": "p1"}, MIN_MUTED_S - 1)
        mt.mute("pad", False, "p1")
        mt.tick({"pad": "p1"}, 600.0)                               # the Mac slept
        self.assertEqual(mt.finish(), [])

    def test_the_message_survives_the_trip_to_the_pi(self):
        m = M.muted("t1", 60.0, 120.0)
        self.assertEqual(M.message(json.loads(M.line(m))), m)

    def test_a_whole_stay_muted_weighs_as_one_dislike(self):
        base = {"fitness": [{"kind": "prelisten", "value": 0.8}]}
        muted = {"fitness": base["fitness"] + [{"kind": "muted", "value": 1.0}]}
        half = {"fitness": base["fitness"] + [{"kind": "muted", "value": 0.5}]}
        st = {"votes": {}}
        disliked = score(base, {"votes": {"x": -1}}, "x")
        self.assertAlmostEqual(score(muted, st, "x"), disliked)
        self.assertAlmostEqual(score(half, st, "x"), 0.8 - 0.125)


if __name__ == "__main__":
    unittest.main()
