"""The style refactor (5 Dec) must not change a sample: chip, idm and the old ambient block render
exactly as the fingerprints recorded from the code before it (tests/style_regression.py), and
send TouchDesigner exactly the same events."""
import json
import unittest

import numpy as np

from tests.style_regression import DATA, STYLES, render_style


class StyleRegression(unittest.TestCase):
    def test_styles_render_as_before(self):
        for s in STYLES:
            with self.subTest(style=s):
                ref = np.load(DATA / f"style_{s}.npz")
                a, ev = render_style(s)
                self.assertEqual(a.shape, ref["audio"].shape)
                diff = float(np.abs(a.astype(np.float64) - ref["audio"]).max())
                self.assertLess(diff, 1e-6, f"{s}: max difference {diff:.3g}")
                self.assertEqual(json.loads(ev), json.loads(str(ref["events"])), f"{s}: events differ")


if __name__ == "__main__":
    unittest.main()
