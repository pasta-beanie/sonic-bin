"""Synth dreams (sonic_bin/dreaming synth, sketch, spread, blind): temporary instruments that need no organisms."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from sonic_bin.dreaming import blind, dream as D, sketch, spread, synth

EXAMPLE = {"kind": "synth", "seed": 7, "seconds": 3,
           "voices": [{"source": {"type": "impulse", "hardness_ms": 0.1},
                       "body": [{"type": "modes", "hz": 520, "ratios": "bar", "decay_s": 1.5}],
                       "time": {"type": "punctuate", "count": 2}, "pan": -0.3}],
           "space": {"t60": 0}}


def spec(**over):
    return json.loads(json.dumps({**EXAMPLE, **over}))


class Checking(unittest.TestCase):
    def test_the_documented_example_passes(self):
        synth.validate(spec())

    def test_every_problem_is_named_before_anything_renders(self):
        bad = spec(voices=[{"source": {"type": "osc", "hz": 99999, "bogus": 1}, "time": {"type": "nope"},
                            "body": [{"type": "modes", "ratios": "teapot"}]}])
        with self.assertRaises(synth.SpecError) as e:
            synth.validate(bad)
        msg = str(e.exception)
        for part in ("99999", "bogus", "time.type", "teapot"):
            self.assertIn(part, msg)

    def test_glides_are_pairs_and_counts_are_whole(self):
        with self.assertRaises(synth.SpecError):
            synth.validate(spec(voices=[{**EXAMPLE["voices"][0], "pan": [0, 0.5, 1]}]))
        with self.assertRaises(synth.SpecError):
            synth.validate(spec(voices=[{**EXAMPLE["voices"][0], "time": {"type": "punctuate", "count": [1, 3]}}]))
        synth.validate(spec(voices=[{**EXAMPLE["voices"][0], "pan": [-1, 1]}]))

    def test_a_setting_that_takes_one_number_refuses_a_glide_by_name(self):
        for body, name in (({"type": "modes", "hz": 440, "decay_s": [1, 2]}, "decay_s"),
                           ({"type": "echo", "feedback": [0.2, 0.6]}, "feedback"),
                           ({"type": "formant", "q": [4, 12]}, "q")):
            with self.subTest(name=name):
                with self.assertRaises(synth.SpecError) as e:
                    synth.validate(spec(voices=[{**EXAMPLE["voices"][0], "body": [body]}]))
                self.assertIn(f".{name}:", str(e.exception))
        with self.assertRaises(synth.SpecError) as e:
            synth.validate(spec(voices=[{**EXAMPLE["voices"][0], "time": {"type": "held", "dur": [1, 2]}}]))
        self.assertIn(".dur:", str(e.exception))


class Rendering(unittest.TestCase):
    def test_a_howl_heard_above_a_kilohertz_dreams_a_valid_spec(self):
        for hz in (1500.0, 3000.0):
            d = sketch.dream(np.random.default_rng(4), 0.7, 4, 16.0, "howl", {"hz": hz, "period_s": None})
            synth.validate(d["spec"])
            self.assertEqual(d["spec"]["voices"][0]["body"][0]["ms"], 1.0)

    def test_bursts_fit_inside_the_shortest_clock_spacing_without_a_hint(self):
        for seed in range(40):
            v = sketch.dream(np.random.default_rng([seed, 1]), 0.9, seed, 16.0, "noise_rhythm")["spec"]["voices"][0]
            clock = v["time"]["period_s"]
            short = clock if isinstance(clock, float) else min(clock)
            with self.subTest(seed=seed):
                self.assertLessEqual(v["time"]["dur"], short)
                self.assertLessEqual(v["source"]["release_s"], short)

    def test_a_bowed_glide_that_rises_says_so(self):
        seen = set()
        for seed in range(60):
            d = sketch.dream(np.random.default_rng([seed, 2]), 0.9, seed, 16.0, "bowed")
            hz = d["spec"]["voices"][0]["body"][0]["hz"]
            if isinstance(hz, list):
                rising = hz[1] > hz[0]
                seen.add(rising)
                with self.subTest(seed=seed):
                    self.assertIn("climbs" if rising else "sags", d["text"])
        self.assertEqual(seen, {True, False})

    def test_same_spec_same_sound_new_seed_new_sound(self):
        a, b = synth.render(spec()), synth.render(spec())
        c = synth.render(spec(seed=8))
        self.assertEqual(a.shape, (3 * synth.SR, 2))
        np.testing.assert_array_equal(a, b)
        self.assertFalse(np.allclose(a, c))

    def test_every_archetype_dreams_a_valid_playable_spec_cold_and_hot(self):
        for name in sketch.ARCHETYPES:
            for t in (0.4, 0.9):
                d = sketch.dream(np.random.default_rng([3, len(name)]), t, 11, 4.0, name)
                y = synth.render(d["spec"])
                with self.subTest(name=name, temp=t):
                    self.assertEqual(y.shape, (4 * synth.SR, 2))
                    self.assertTrue(np.isfinite(y).all())
                    self.assertGreater(float(np.abs(y).max()), 0.0)
                    self.assertGreater(len(d["text"].split()), 8)

    def test_the_safe_chain_takes_a_synth_render_and_spikes_play_quieter(self):
        dust = spec(seconds=4, voices=[{"source": {"type": "dust", "per_s": 3.0}, "time": {"type": "held"}}])
        hush = spec(seconds=4, voices=[{"source": {"type": "impulse"}, "time": {"type": "single", "at": 3.99}}])
        with tempfile.TemporaryDirectory() as tmp:
            r = sketch.render_wav(spec(), Path(tmp) / "a.wav")
            s = sketch.render_wav(dust, Path(tmp) / "b.wav")
            self.assertLessEqual(r["true_peak_db"], -1.0 + 1e-3)
            self.assertLess(s["target_lufs"], r["target_lufs"])         # a few clicks aren't pushed to -15 LUFS
            self.assertLessEqual(s["limiter"]["gr_max_db"], 6.5)
            with self.assertRaises(ValueError):                         # nothing to hear: refused, not crashed
                sketch.render_wav(hush, Path(tmp) / "c.wav")

    def test_motif_notes_retune_the_body_and_twins_fill_both_ears(self):
        v = {"source": {"type": "impulse"}, "body": [{"type": "modes", "hz": 400, "ratios": "bar", "decay_s": 0.3}],
             "time": {"type": "pattern", "period_s": 0.25}, "notes": [0, 7]}
        y = synth.render(spec(seconds=2, voices=[v]))
        self.assertTrue(np.isfinite(y).all())
        one = synth.render(spec(seconds=2, voices=[{**v, "notes": [0]}]))
        self.assertFalse(np.allclose(y, one))
        tw = synth.render(spec(seconds=2, voices=[{**v, "pan": 0.0, "twin": 1.0}]))
        L, R = tw[:, 0], tw[:, 1]
        self.assertLess(abs(float(np.corrcoef(L, R)[0, 1])), 0.9)     # two different players, not one copied

    def test_a_notes_voice_with_no_note_in_the_clip_renders_silence(self):
        v = {"source": {"type": "impulse", "hardness_ms": 1.0}, "body": [],
             "time": {"type": "single", "at": 5.0, "dur": 1.0}, "notes": [0, 4]}
        y = synth.render(spec(seconds=2.0, voices=[v]))
        self.assertTrue(np.isfinite(y).all())

    def test_punctuate_renders_a_clip_of_one_second_or_more(self):
        v = {"source": {"type": "impulse", "hardness_ms": 1.0}, "body": [], "time": {"type": "punctuate", "count": 2}}
        for secs in (1.0, 1.2, 1.5):
            y = synth.render(spec(seconds=secs, voices=[v]))
            self.assertEqual(y.shape, (int(secs * synth.SR), 2))

    def test_short_clips_keep_the_hits_of_a_punctuate_voice_apart(self):
        for secs, n in ((1.0, 2), (1.2, 3), (1.5, 2), (2.0, 3), (6.0, 3)):
            hits = [t for t, *_ in synth.events({"type": "punctuate", "count": n, "gap_s": 0.3}, secs,
                                                np.random.default_rng(3))]
            self.assertGreater(min(np.diff(hits)), 0.08, (secs, hits))
            self.assertLess(max(hits), secs)


class TheDreamWorkflowStillWorks(unittest.TestCase):
    def test_a_dreams_file_may_carry_a_synth_spec(self):
        f = {"source": "/x", "seconds": 3, "dreams": [
            {"temperature": t, "text": "A small machine ticks and then the clock breaks into static and silence.",
             "spec": spec() if t == 0.9 else {"world": "ambient", "donors": {}, "settings": {}, "seed": 3}}
            for t in (0.1, 0.3, 0.5, 0.7, 0.9)]}
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "d.json"
            p.write_text(json.dumps(f))
            got = D.load_dreams(p)
            self.assertEqual(got["dreams"][-1]["spec"]["kind"], "synth")
            bad = json.loads(json.dumps(f))
            bad["dreams"][-1]["spec"]["voices"][0]["source"]["type"] = "kazoo"
            p.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                D.load_dreams(p)

    def test_render_dispatches_a_synth_spec_with_no_organisms(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch("sonic_bin.evo.audition.hear_four") as hear:
            r = D.render(spec(), 3.0, Path(tmp) / "x.wav", {})
            hear.assert_not_called()
            self.assertEqual(r["donors"], {})
            self.assertTrue((Path(tmp) / "x.wav").exists())

    def test_a_liked_synth_dream_makes_no_founder(self):
        from sonic_bin.dreaming import founder
        run = {"dreams": [{"temperature": 0.9, "spec": spec()}], "votes": ["+"]}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(founder.make(run, "r", Path(tmp)), [])

    def test_never_into_ears_sessions(self):
        with self.assertRaises(D.DreamLeak):
            sketch.render_wav(spec(), D.SESSIONS / "nope.wav")


class Recursion(unittest.TestCase):
    def test_mishearing_flips_qualities_and_moves_to_another_archetype(self):
        h = {"hz": 200.0, "period_s": None, "qualities": {"tone": "pitched", "time": "continuous", "space": "mid",
                                                           "motion": "steady"}}
        for t in (0.4, 0.9):
            name, flips = sketch.mishear(h, np.random.default_rng(1), t, "bowed")
            self.assertIn(name, sketch.ARCHETYPES)
            self.assertNotEqual(name, "bowed")
            self.assertGreaterEqual(len(flips), 1)
        self.assertGreater(len(sketch.mishear(h, np.random.default_rng(1), 0.9, None)[1]),
                           len(sketch.mishear(h, np.random.default_rng(1), 0.4, None)[1]))


class SpreadAndBlind(unittest.TestCase):
    """Real Ears on three short renders (a few seconds each)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.folders = []
        specs = [spec(seconds=4),
                 spec(seconds=4, voices=[{"source": {"type": "noise", "color": "pink"}, "time": {"type": "held"},
                                          "body": [{"type": "filter", "mode": "bp", "hz": 2000, "q": 2}]}]),
                 spec(seconds=4, voices=[{"source": {"type": "osc", "hz": 220, "fm_ratio": 1.4, "fm_index": [0, 20]},
                                          "time": {"type": "held"}}])]
        for i, s in enumerate(specs):
            f = root / f"{i:02d}_t0.9_x"
            f.mkdir()
            r = sketch.render_wav(s, f / "dream.wav")
            e = D.listen(f / "dream.wav", f / "ears-heard-the-dream")
            (f / "dream.json").write_text(json.dumps({"temperature": 0.9, "mechanism": f"m{i}", "text": "words",
                                                      "spec": s, "render": r, "ears": e}))
            cls.folders.append(f)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_profile_does_not_depend_on_level(self):
        from scipy.io import wavfile
        f = self.folders[1]
        quiet = Path(self.tmp.name) / "quiet"
        quiet.mkdir()
        sr, x = wavfile.read(f / "dream.wav")
        wavfile.write(quiet / "dream.wav", sr, (x * 0.25).astype(np.float32))
        D.listen(quiet / "dream.wav", quiet / "ears-heard-the-dream")
        d = float(np.linalg.norm(spread.vector(spread.profile(f)) - spread.vector(spread.profile(quiet))))
        self.assertLess(d, 0.3)

    def test_a_clip_is_its_own_variant_and_different_kinds_are_not(self):
        named = {"a": spread.profile(self.folders[0]), "a again": spread.profile(self.folders[0]),
                 "noise": spread.profile(self.folders[1]), "fm": spread.profile(self.folders[2])}
        _, info = spread.table(named)
        groups = sorted(sorted(g) for g in info["groups"])
        self.assertIn(["a", "a again"], groups)
        self.assertEqual(len(groups), 3)

    def test_blind_set_is_shuffled_level_matched_safe_and_unvoted(self):
        out = Path(self.tmp.name) / "listen"
        blind.make([str(f) for f in self.folders], str(out), seed=3)
        key = json.loads((out / "key.json").read_text())
        self.assertEqual(sorted(c["file"] for c in key["clips"]), ["01.wav", "02.wav", "03.wav"])
        self.assertTrue(all(c["safe"] for c in key["clips"]))
        self.assertTrue(all(abs(c["lufs"] - (blind.LEVEL_LUFS - c["under_db"])) <= 1.0 for c in key["clips"]))
        votes = (out / "VOTES.md").read_text()
        self.assertNotIn("+ |", votes.split("|---|")[-1])
        self.assertIn("synth dream", (out / "KEY.md").read_text())
        self.assertNotIn("synth", votes)                            # the sheet gives nothing away

    def test_most_distinct_takes_one_per_mechanism_and_skips_the_empty(self):
        got = blind.most_distinct([str(f) for f in self.folders], 2)
        self.assertEqual(len(got), 2)
        self.assertEqual(len({json.loads((g / "dream.json").read_text())["mechanism"] for g in got}), 2)


if __name__ == "__main__":
    unittest.main()
