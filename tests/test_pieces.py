"""Generators, every piece passes self-verification (the four nodes and the test pieces), generator reload."""
import os
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance, list_pieces
from sonic_bin.engine.reload import GENERATORS_DIR, Reloader
from sonic_bin.generators import binary, numeric, spectral
from sonic_bin.tools import analyse
from sonic_bin.tools.offline import render

HEADLESS = os.environ.get("SONIC_BIN_HEADLESS") == "1"   # a breeding-only machine (the Pi nursery): no sound device,
                                                       # and evo/ stays on the Mac

SR = 48000


class TestGenerators(unittest.TestCase):
    def test_numeric(self):
        self.assertEqual(numeric.primes(8), [2, 3, 5, 7, 11, 13, 17, 19])
        self.assertEqual(numeric.pi_digits(12), [3, 1, 4, 1, 5, 9, 2, 6, 5, 3, 5, 8])
        self.assertEqual(numeric.fibonacci(8), [0, 1, 1, 2, 3, 5, 8, 13])
        g = numeric.automaton(30, 9, 3)
        self.assertEqual([numeric.row_bits(r) for r in g], ["000010000", "000111000", "001100100"])
        self.assertEqual(numeric.prime_gaps(4), [1, 2, 2, 4])

    def test_binary(self):
        self.assertEqual(binary.from_text("A"), "01000001")
        self.assertEqual(binary.euclid(3, 8), "10010010")
        self.assertEqual(binary.euclid(5, 16).count("1"), 5)
        self.assertEqual(binary.rotate("1000", 1), "0100")
        self.assertEqual(binary.xor("1100", "1010"), "0110")
        self.assertEqual([binary.gray(i, 3) for i in range(4)], ["000", "001", "011", "010"])

    def test_spectral(self):
        self.assertEqual(spectral.beating_pair(1000, 3), (1000.0, 1003.0))
        self.assertAlmostEqual(spectral.fold(17000, 1000, 2000), 1062.5)
        self.assertEqual(spectral.harmonic(100, 3), [100, 200, 300])


class TestAllPieces(unittest.TestCase):
    def test_every_piece_passes_self_verification(self):
        for name in list_pieces():
            with self.subTest(piece=name):
                if HEADLESS and name == "nodes":
                    self.skipTest("the nodes piece starts from organisms in evo/, which stays on the Mac (SONIC_BIN_HEADLESS)")
                self.assertTrue(analyse.report(name, analyse.default_seconds(name)))

    def test_every_piece_is_deterministic_for_other_seeds(self):
        for name in list_pieces():
            with self.subTest(piece=name):
                if HEADLESS and name == "nodes":
                    self.skipTest("the nodes piece starts from organisms in evo/, which stays on the Mac (SONIC_BIN_HEADLESS)")
                a = render(name, 6.0, seed=777, capture_pre=False)
                b = render(name, 6.0, seed=777, capture_pre=False)
                self.assertTrue(np.array_equal(a.audio, b.audio))


class TestGeneratorReload(unittest.TestCase):
    def test_editing_a_generator_reloads_the_piece(self):
        path = GENERATORS_DIR / "spectral.py"
        original = path.read_text()
        r = Reloader(SR, defaults()["safety"])
        r.watch("homeostat")
        eng = type("E", (), {"cur_bar": 0, "sec_idx": 0, "sec_start_bar": 0})()
        try:
            self.assertIsNone(r.poll(eng, 1))
            path.write_text(original + "\n\nRELOAD_MARKER = 1\n")
            st = os.stat(path)
            os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
            inst = r.poll(eng, 1)
            self.assertIsNotNone(inst)
            self.assertEqual(spectral.RELOAD_MARKER, 1)
        finally:
            path.write_text(original)
            import importlib
            importlib.reload(spectral)


if __name__ == "__main__":
    unittest.main()
