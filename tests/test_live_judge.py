import json
import tempfile
import unittest
from pathlib import Path

from sonic_bin.tools import live_judge


def chunk(root, name, acum, high_share=0.0, top_hz=600.0, swaps=()):
    d = Path(root) / name
    d.mkdir()
    summary = {"psycho": {"sharpness_median": acum, "high_loudness_share": high_share},
               "pitch": {"partials": [{"hz": 150.0, "level_db": -24.0}, {"hz": top_hz, "level_db": -26.0}]}}
    (d / "features.json").write_text(json.dumps({"summary": summary}))
    ev = [{"kind": "swap", "role": r, "old": o, "new": n} for r, o, n in swaps]
    (d / "capture.json").write_text(json.dumps({"events": ev}))
    return live_judge.measure(d)


class TestLiveJudge(unittest.TestCase):
    def test_votes_only_at_the_clear_ends(self):
        with tempfile.TemporaryDirectory() as t:
            # the morning of 6 Dec: a darker drone and texture came in -> +1 each
            calm = [chunk(t, "a1", 0.52), chunk(t, "a2", 0.53),
                    chunk(t, "a3", 0.51, swaps=[("drone", "x1", "d2"), ("texture", "x2", "t2")]),
                    chunk(t, "a4", 0.35), chunk(t, "a5", 0.39)]
            self.assertEqual({(c["id"], c["value"]) for c in live_judge.calls(calm)}, {("d2", 1), ("t2", 1)})
            # a bright texture arrives: a loud tone at 3 kHz after it -> -1
            bright = [chunk(t, "b1", 0.45), chunk(t, "b2", 0.46), chunk(t, "b3", 0.5, swaps=[("texture", "t2", "t3")]),
                      chunk(t, "b4", 0.6, top_hz=3000.0), chunk(t, "b5", 0.62)]
            self.assertEqual([(c["id"], c["value"]) for c in live_judge.calls(bright)], [("t3", -1)])
            # in between, or not enough chunks around the swap: no vote
            mid = [chunk(t, "c1", 0.5), chunk(t, "c2", 0.5), chunk(t, "c3", 0.5, swaps=[("accents", "a", "b")]),
                   chunk(t, "c4", 0.6), chunk(t, "c5", 0.6)]
            self.assertEqual(live_judge.calls(mid), [])
            self.assertEqual(live_judge.calls(calm[1:]), [])


if __name__ == "__main__":
    unittest.main()
