"""The steward (nodes/steward.py): hold by default, audition on a sustained departure, keep or revert,
cooldowns, quiet allowed, shadow acts on nothing; and no votes or TouchDesigner are needed."""
import types
import unittest
from unittest import mock

import numpy as np

from sonic_bin.nodes import steward as S


class FakeGroup:
    """Four seats; offer + kick swap at once (the real group does it at the next bar line)."""

    def __init__(self):
        self.seats = {r: types.SimpleNamespace(playing=True, offer=None, age=100,
                                               node=types.SimpleNamespace(gid=f"{r}0", genome={r: {"level": 0.3}}))
                      for r in ("drone", "pad", "texture", "accents")}
        self.seats["accents"].node.genome = {"accents": {"level": 0.3, "octave": 2}}
        self.sc = types.SimpleNamespace(root=36.7)     # clouds ~294 Hz (in the low-mid band), accents ~587
        self.chords, self.swaps = [], []
        self.mute_pad = True

    def here(self):
        return {s.node.gid for s in self.seats.values()}

    def silent(self, r):
        return "the world's wash" if (r == "pad" and self.mute_pad) else None

    def offer(self, r, gid, g, info=None):
        self.seats[r].offer = (gid, g)

    def kick(self, r, gid):
        s = self.seats[r]
        gid2, g = s.offer
        self.swaps.append((r, s.node.gid, gid2))
        s.node = types.SimpleNamespace(gid=gid2, genome=g)
        s.offer, s.age = None, 0


def pool():
    return {r: {f"{r}{i}": {r: {"level": 0.1 * i, "octave": 0, "fifth": 0.1}} for i in range(1, 4)}
            for r in ("drone", "pad", "texture", "accents")}


HEALTHY = {"level_db": -25.0, "peak_db": -8.0, "lowmid_db": -4.0, "movement": 2.8}


class Script:
    """measures() as a script: each check gets the next dict (the last repeats)."""

    def __init__(self, rows):
        self.rows = list(rows)

    def __call__(self, x, sr):
        return dict(self.rows.pop(0) if len(self.rows) > 1 else self.rows[0])


def drive(st, g, rows, start=40.0, step=4.0, on_check=None):
    with mock.patch.object(S, "measures", Script(rows)):
        t = start
        for i in range(len(rows)):
            if on_check:
                on_check(i, t, g)
            st.check(t, np.zeros((10, 2)), 48000, g)
            for s in g.seats.values():
                s.age += 1
            t += step
    return st


class TestSteward(unittest.TestCase):
    def test_holds_when_healthy_and_quiet_is_allowed(self):
        g = FakeGroup()
        st = S.Steward(pool(), mode="act", seed=1)
        st.rng = mock.Mock(random=lambda: 1.0)          # no exploration
        quiet = {"level_db": -70.0, "peak_db": -60.0, "lowmid_db": 5.0, "movement": 0.0}   # would be "bad" if loud
        drive(st, g, [HEALTHY] * 20 + [quiet] * 20)
        self.assertEqual(g.swaps, [])
        self.assertTrue(any(d["what"] == "hold" for d in st.log))
        self.assertFalse(any(d["what"] == "audition" for d in st.log))

    def test_needs_a_sustained_departure_after_settling(self):
        g = FakeGroup()
        st = S.Steward(pool(), mode="act", seed=1)
        bad = {**HEALTHY, "lowmid_db": 0.0}
        drive(st, g, [bad, bad, HEALTHY, bad, bad, HEALTHY])        # never three in a row
        self.assertEqual(g.swaps, [])
        g2 = FakeGroup()
        g2.chords = [1]
        st2 = S.Steward(pool(), mode="act", seed=1)

        def chord_at_start(i, t, g):                    # a chord change just now: wait SETTLE_S
            if i == 1:
                g.chords.append(2)
        drive(st2, g2, [bad] * 5, on_check=chord_at_start)
        self.assertEqual(g2.swaps, [])

    def test_audition_keep_skips_silent_part(self):
        g = FakeGroup()
        st = S.Steward(pool(), mode="act", seed=1)
        bad = {**HEALTHY, "lowmid_db": 0.0}
        good = {**HEALTHY, "lowmid_db": -3.0}

        def heal(i, t, g):
            pass
        rows = [bad] * 4 + [bad] * 8 + [good] * 6
        drive(st, g, rows)
        aud = [d for d in st.log if d["what"] == "audition"]
        self.assertEqual(aud[0]["role"], "texture")     # nearest 250 Hz; the pad makes no sound here: not a suspect
        self.assertEqual(g.seats["texture"].node.gid, "texture1")   # the quietest texture answers low-mid best
        self.assertEqual(st.log[-1]["what"], "keep")

    def test_revert_when_worse_and_cooldown(self):
        g = FakeGroup()
        st = S.Steward(pool(), mode="act", seed=1)
        bad = {**HEALTHY, "lowmid_db": 0.0}
        worse = {**HEALTHY, "lowmid_db": 2.0}
        drive(st, g, [bad] * 4 + [worse] * 12 + [worse] * 20)
        whats = [d["what"] for d in st.log if d["what"] != "hold"]
        self.assertEqual(whats[:2], ["audition", "revert"])
        self.assertEqual(g.seats["texture"].node.gid, "texture0")    # back to the one before
        rev = next(d for d in st.log if d["what"] == "revert")
        later = [d for d in st.log if d["what"] == "audition" and d["role"] == "texture" and d["t"] > rev["t"]]
        self.assertTrue(all(d["t"] >= rev["t"] + S.COOLDOWN_S for d in later))

    def test_ambiguous_returns_at_the_deadline(self):
        g = FakeGroup()
        st = S.Steward(pool(), mode="act", seed=1)
        bad = {**HEALTHY, "lowmid_db": 0.0}
        same = {**HEALTHY, "lowmid_db": -0.2}           # a little better, under the margin
        drive(st, g, [bad] * 4 + [same] * 40)
        rev = [d for d in st.log if d["what"] == "revert"]
        self.assertTrue(rev and "deadline" in rev[0]["why"])
        self.assertEqual(g.seats["texture"].node.gid, "texture0")

    def test_shadow_acts_on_nothing(self):
        g = FakeGroup()
        st = S.Steward(pool(), mode="shadow", seed=1)
        drive(st, g, [{**HEALTHY, "lowmid_db": 0.0}] * 60)
        self.assertEqual(g.swaps, [])
        self.assertTrue(any(d["what"] == "audition" and d["mode"] == "shadow" for d in st.log))

    def test_measures_quiet_and_lowmid(self):
        sr = 8000
        t = np.arange(sr * 6) / sr
        low = np.stack([0.3 * np.sin(2 * np.pi * 250 * t)] * 2, axis=1)
        M = S.measures(low, sr)
        self.assertGreater(M["lowmid_db"], -1.0)
        self.assertEqual(S.departures({**M, "level_db": -80.0}), [])       # quiet: never a fault

    def test_no_votes_or_touchdesigner_needed(self):
        import sonic_bin.nodes.steward as mod
        from pathlib import Path
        src = Path(mod.__file__).read_text()
        for word in ("vote", "mailbox", "osc", "picture", "pi_sync"):
            self.assertNotIn(f"import {word}", src)
            self.assertNotIn(f".{word}(", src)


class TestCalibrate(unittest.TestCase):
    def test_the_healthy_range_comes_from_the_healthy_lineups_only(self):
        """D and E are the unhealthy test cases: pooling them would loosen the low-mid ceiling."""
        import contextlib
        import io
        import tempfile
        from pathlib import Path
        from sonic_bin.tools import steward_run as R
        lowmid = {"A": -20.0, "B": -20.0, "C": -20.0, "D": -8.0, "E": -12.0}

        def fake_run(four, seconds):
            name = next(k for k, v in R.LINEUPS.items() if v is four)
            return np.full((6000, 2), lowmid[name]), 100, None, None

        def fake_measures(x, sr):
            return {"lowmid_db": float(x[0, 0]), "movement": 0.5, "level_db": -10.0}

        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(R, "run", fake_run), \
                mock.patch.object(R, "OUT", Path(tmp)), \
                mock.patch("sonic_bin.nodes.steward.measures", fake_measures), contextlib.redirect_stdout(io.StringIO()):
            res = R.calibrate(60.0)
        self.assertEqual(res["healthy"]["lowmid_max_db"], -19.0)
        self.assertEqual(set(res["per_lineup"]), {"A", "B", "C"})


if __name__ == "__main__":
    unittest.main()
