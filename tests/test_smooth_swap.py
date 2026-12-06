"""Smooth swaps (6 Dec goal loop, round 2): the part leaving fades out as slowly as the newcomer comes in."""
import unittest

from sonic_bin.evo.organism import DronePart, PadPart


class TestSmoothSwap(unittest.TestCase):
    def test_the_leaving_part_waits_for_a_slow_newcomer(self):
        self.assertEqual(DronePart({"drone": {"attack_s": 13.27}}).fade(8.0), 13.27)
        self.assertEqual(PadPart({"pad": {"attack_s": 6.0}}).fade(8.0), 8.0)


if __name__ == "__main__":
    unittest.main()
