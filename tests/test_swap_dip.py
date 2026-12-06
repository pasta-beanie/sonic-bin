import json
import tempfile
import unittest
from pathlib import Path

from sonic_bin.tools import swap_dip

SR = 48000


def chunk(root, name, start_s, lufs, swaps=()):
    """An Ears session starting at start_s on the engine's clock, with one LUFS-S point every 0.1 s."""
    d = Path(root) / name
    d.mkdir()
    t = [round(i * 0.1, 1) for i in range(len(lufs))]
    (d / "features.json").write_text(json.dumps({"series": {"t": t, "lufs_s": lufs}}))
    ev = [{"t": 0.5, "sample": int((start_s + 0.5) * SR), "kind": "step"}]
    ev += [{"t": at - start_s, "sample": int(at * SR), "kind": "swap", "role": r, "old": "o", "new": "n"}
           for at, r in swaps]
    (d / "capture.json").write_text(json.dumps({"sr": SR, "events": ev}))
    return d


class TestSwapDip(unittest.TestCase):
    def test_the_morning_drop_and_a_smooth_swap(self):
        with tempfile.TemporaryDirectory() as t:
            # 45 s chunks 5 s apart; the drone swaps at 70 s and the mix falls from -21 to -27 for 15 s
            a = chunk(t, "a", 0.0, [-21.0] * 450)
            b = chunk(t, "b", 50.0, [-21.0] * 200 + [-27.0] * 150 + [-24.0] * 100, swaps=[(70.0, "drone")])
            rows = swap_dip.dips(*swap_dip.stitch([a, b]))
            self.assertEqual(len(rows), 1)
            self.assertAlmostEqual(rows[0]["dip"], 6.0)
            self.assertAlmostEqual(rows[0]["low_after_s"], 0.0, places=1)
            self.assertIn("1 over the 2 LU target", swap_dip.report(rows))
            # a swap that keeps the level: no dip
            c = chunk(t, "c", 100.0, [-22.0] * 450, swaps=[(120.0, "texture")])
            self.assertAlmostEqual(swap_dip.dips(*swap_dip.stitch([c]))[0]["dip"], 0.0)

    def test_a_swap_in_the_gap_between_chunks_is_left_out(self):
        with tempfile.TemporaryDirectory() as t:
            a = chunk(t, "a", 0.0, [-21.0] * 450, swaps=[(44.0, "pad")])     # 1 s of audio after it
            self.assertEqual(swap_dip.dips(*swap_dip.stitch([a])), [])


if __name__ == "__main__":
    unittest.main()
