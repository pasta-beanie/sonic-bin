"""Smooth swaps (6 Dec goal loop): a newcomer starts at the level of the part it replaces, then drifts to its own."""
import types
import unittest

from sonic_bin.evo.organism import MATCH_MAX_DB, MATCH_S, DronePart

SR = 48000


def part(level):
    return DronePart({"drone": {"level": level}})


class TestSmoothSwap(unittest.TestCase):
    def test_a_quiet_newcomer_starts_at_the_old_level_and_drifts_to_its_own(self):
        p = types.SimpleNamespace(now=0, sr=SR)
        old, new = part(0.16), part(0.1)                     # a quieter drone: -4.1 dB
        self.assertAlmostEqual(new.match(p, old), 4.08, places=2)
        self.assertAlmostEqual(new.matched(p), 1.6, places=2)
        p.now = int(MATCH_S / 2 * SR)
        self.assertAlmostEqual(new.matched(p), 10 ** (4.0824 / 2 / 20), places=2)
        p.now = int(MATCH_S * SR) + 1
        self.assertEqual(new.matched(p), 1.0)
        self.assertEqual(new.match_db, 0.0)

    def test_the_offset_is_capped(self):
        p = types.SimpleNamespace(now=0, sr=SR)
        self.assertEqual(part(0.02).match(p, part(0.5)), MATCH_MAX_DB)
        self.assertEqual(part(0.5).match(p, part(0.02)), -MATCH_MAX_DB)
        self.assertEqual(part(0.0).match(p, part(0.5)), 0.0)

    def test_a_newcomer_replacing_a_matched_one_takes_its_heard_level(self):
        p = types.SimpleNamespace(now=0, sr=SR)
        a, b = part(0.16), part(0.1)
        b.match(p, a)                                        # b plays at 0.16's level
        c = part(0.16)
        self.assertAlmostEqual(c.match(p, b), 0.0, places=2)


if __name__ == "__main__":
    unittest.main()
