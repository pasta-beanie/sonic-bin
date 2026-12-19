"""Steering synth-dream batches by Ben's votes (dreaming/taste.py)."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from sonic_bin.dreaming import sketch, taste


def votes(**kinds):
    """kinds: name -> (likes, drops)."""
    out = []
    for k, (y, n) in kinds.items():
        out += [{"folder": f"/x/{k}{i}", "v": 1, "mechanism": k} for i in range(y)]
        out += [{"folder": f"/x/{k}n{i}", "v": -1, "mechanism": k} for i in range(n)]
    return out


def a_taste(vs, points=()):
    with mock.patch("sonic_bin.dreaming.spread.profile", side_effect=OSError):
        t = taste.Taste(vs)
    t.points = [(np.array(p, float), v) for p, v in points]
    return t


class Kinds(unittest.TestCase):
    def test_liked_kinds_likelier_dropped_ones_rarer_but_never_gone(self):
        t = a_taste(votes(rain=(2, 0), cut=(0, 3)))
        self.assertGreater(t.weight("rain"), t.weight("howl"))
        self.assertEqual(t.weight("howl"), 0.5)
        self.assertLess(t.weight("cut"), t.weight("howl"))
        self.assertGreater(t.weight("cut"), 0.0)

    def test_a_steered_sketch_draws_liked_kinds_more_often(self):
        w = {"rain": 0.9, "cut": 0.1}
        with mock.patch.object(sketch, "realise", side_effect=lambda ds, *a, **k: ds):
            got = sketch.cmd_sketch([0.9], 200, 1, 2.0, ["rain", "cut"], weights=w)
        n = sum(d["mechanism"] == "rain" for d in got)
        self.assertGreater(n, 150)
        self.assertLess(n, 200)

    def test_a_chain_prefers_liked_kinds_among_equal_fits(self):
        h = {"hz": 200.0, "period_s": None, "qualities": {"tone": "pitched", "time": "continuous", "space": "mid",
                                                           "motion": "steady"}}
        picks = {sketch.mishear(h, np.random.default_rng(i), 0.4, None)[0] for i in range(60)}
        fav = sorted(picks)[0]
        w = {n: (0.95 if n == fav else 0.05) for n in sketch.ARCHETYPES}
        plain = [sketch.mishear(h, np.random.default_rng(i), 0.4, None)[0] for i in range(60)]
        steered = [sketch.mishear(h, np.random.default_rng(i), 0.4, None, w)[0] for i in range(60)]
        self.assertGreater(len(picks), 1)
        self.assertGreater(steered.count(fav), plain.count(fav))


class Picks(unittest.TestCase):
    def test_a_close_cousin_of_a_dropped_dream_is_left_out_new_ground_is_kept(self):
        t = a_taste([], [((0, 0), -1), ((10, 0), 1)])
        with mock.patch("sonic_bin.dreaming.spread.profile", return_value={}), \
                mock.patch("sonic_bin.dreaming.spread.vector", side_effect=lambda p: p["at"]):
            def out(at):
                with mock.patch("sonic_bin.dreaming.spread.profile", return_value={"at": np.array(at, float)}):
                    return t.why_out("/x")
            self.assertIsNotNone(out((1, 0)))          # by the drop
            self.assertIsNone(out((9, 0)))             # by the like
            self.assertIsNone(out((0, 50)))            # far from every vote: a surprise, shown
            self.assertIsNone(a_taste([]).why_out("/x"))


class Gathering(unittest.TestCase):
    def test_votes_from_a_blind_set_and_the_kept_pi_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s = root / "listening" / "set1"
            s.mkdir(parents=True)
            (s / "key.json").write_text(json.dumps({"clips": [
                {"clip": "01", "folder": "a", "what": "NEW: synth dream, rain"},
                {"clip": "02", "folder": "b", "what": "BASELINE: current Dreaming Ears (bank dreamer)"},
                {"clip": "03", "folder": "c", "what": "NEW: synth dream, cut"}]}))
            (s / "votes.json").write_text(json.dumps({"01": {"vote": "+", "comment": "nice"}, "02": {"vote": "−"},
                                                      "03": {"vote": "", "comment": ""}}))
            pi = root / "pi-votes.json"
            pi.write_text(json.dumps([{"id": "d12071549_01", "v": -1, "folder": "d", "mechanism": "crackle"},
                                      {"id": "d12071549_02", "v": 1, "folder": "a", "mechanism": "rain"}]))
            with mock.patch.object(taste, "LISTENING", root / "listening"), mock.patch.object(taste, "PI_VOTES", pi):
                got = {x["folder"]: (x["v"], x["mechanism"]) for x in taste.gather(fetch=False)}
        self.assertEqual(got, {"a": (1, "rain"), "b": (-1, "baseline"), "d": (-1, "crackle")})

    def test_a_set_voted_only_on_the_sheet_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            s = root / "listening" / "set1"
            s.mkdir(parents=True)
            (s / "key.json").write_text(json.dumps({"clips": [{"clip": "01", "folder": "a", "what": "NEW: synth dream, rain"}]}))
            (s / "VOTES.md").write_text("| clip | length | +/− | comment |\n|---|---|---|---|\n| 01 | 4 s | + | typed |\n")
            with mock.patch.object(taste, "LISTENING", root / "listening"), mock.patch.object(taste, "PI_VOTES", root / "none.json"):
                got = [(x["folder"], x["v"]) for x in taste.gather(fetch=False)]
        self.assertEqual(got, [("a", 1)])


class PiPage(unittest.TestCase):
    def test_the_pi_script_reads_the_desks_folder_from_config(self):
        with mock.patch("sonic_bin.config.load", return_value={"dreams": {"page": "renders/elsewhere"}}):
            script = taste.pi_script()
        self.assertIn('pathlib.Path("renders/elsewhere")', script)
        compile(script, "pi", "exec")


if __name__ == "__main__":
    unittest.main()
