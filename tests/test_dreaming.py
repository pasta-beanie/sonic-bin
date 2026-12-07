"""Dreaming Ears (sonic_bin/dreaming): dreams never get written into ears/sessions, Ears' own folder."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from sonic_bin.dreaming import bank, dream as D
from sonic_bin.ears import session

SOURCE_FEATURES = {"summary": {
    "duration_s": 60.0,
    "spectrum": {"centroid_median_hz": 346.0, "flatness_median": 0.0, "bands_share": {"sub": 0.27, "low": 0.26}},
    "rhythm": {"per_second": 0.1, "count": 6}, "stereo": {"width": 0.45},
    "pitch": {"partials": [{"hz": 82.0, "total_s": 55.0}, {"hz": 165.0, "total_s": 50.0}]}}}


def sessions_now() -> set:
    return set(session.SESSIONS.glob("*")) if session.SESSIONS.exists() else set()


def write_sine(path, seconds=3.0, sr=48000):
    from scipy.io import wavfile
    t = np.arange(int(seconds * sr)) / sr
    x = 0.2 * np.sin(2 * np.pi * 110 * t)
    wavfile.write(path, sr, np.stack([x, x], 1).astype(np.float32))


class NeverInEarsSessions(unittest.TestCase):
    def test_guard_refuses_ears_sessions(self):
        with self.assertRaises(D.DreamLeak):
            D.guard(D.SESSIONS / "20261207-000000_a-dream")
        with self.assertRaises(D.DreamLeak):
            D.guard(D.SESSIONS)
        D.guard(D.DREAMS / "a-run")                     # its own folder is fine

    def test_a_whole_run_writes_only_into_its_dreams_folder(self):
        before = sessions_now()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            src = tmp / "20261206-000000_source"
            src.mkdir()
            (src / "features.json").write_text(json.dumps(SOURCE_FEATURES))
            dreams = tmp / "dreams"

            def fake_render(spec, seconds, wav, cfg):        # no synth: a plain tone stands in for the render
                write_sine(D.guard(wav))
                return {"lufs": -18.8, "true_peak_db": -1.0, "donors": {}}

            with mock.patch.object(D, "DREAMS", dreams), mock.patch.object(D, "render", fake_render), \
                    mock.patch.object(D, "from_liked", lambda wav: None):
                run = D.cmd_dream(str(src), seconds=3.0)
            self.assertEqual(sessions_now(), before, "a dream reached ears/sessions")
            self.assertEqual(session.SESSIONS.resolve(), D.SESSIONS.resolve(), "Ears' folder was not put back")
            self.assertTrue(run.resolve().is_relative_to(dreams.resolve()))
            folders = sorted(p for p in run.iterdir() if p.is_dir())
            self.assertEqual(len(folders), 5)
            for f in folders:
                self.assertTrue((f / "dream.wav").exists())
                self.assertTrue((f / "ears-heard-the-dream" / "summary.md").exists())
                md = (f / "dream.md").read_text()
                self.assertTrue(md.startswith("# DREAM"), "every dream file says it is a dream")
                d = json.loads((f / "dream.json").read_text())
                self.assertEqual(d["kind"], D.LABEL)
                self.assertEqual(d["source"], src.name)
                self.assertIn("made", d)
                self.assertIn(d["temperature"], bank.TEMPERATURES)

    def test_ears_folder_is_put_back_even_if_listening_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "dream.wav"
            write_sine(wav, 1.0)
            with mock.patch.object(session, "save", side_effect=RuntimeError("boom")):
                with self.assertRaises(RuntimeError):
                    D.listen(wav, Path(tmp) / "ears-heard-the-dream")
        self.assertEqual(session.SESSIONS.resolve(), D.SESSIONS.resolve())


class Dreams(unittest.TestCase):
    def test_five_temperatures_hotter_mishears_more(self):
        src = {"name": "s", "measures": {}, "seed": 3, "truth": dict(D.DEFAULT_TRUTH),
               "fill": {"bass_pct": 53, "tones": "82 Hz", "onsets": 6, "seconds": 60, "width": 0.45, "brightness": 346}}
        ds = D.dream_all(src, 7)
        self.assertEqual([d["temperature"] for d in ds], [0.1, 0.3, 0.5, 0.7, 0.9])
        counts = [len(d["misheard"]) for d in ds]
        self.assertEqual(counts, sorted(counts))
        self.assertEqual(counts[0], 1)
        self.assertEqual(counts[-1], len(bank.FACTS))
        for d in ds:
            self.assertEqual(d["spec"]["world"], "ambient")

    def test_every_reading_renders_as_a_spec(self):
        from sonic_bin.nodes.group import style_objects
        from sonic_bin.tools.describe_render import plan
        cfg = {"nodes": {"donors": {"drone": "nebula", "pad": "lumen", "texture": "moss", "accents": "frost"}}}
        for fact, pool in bank.BANK.items():
            for a in pool:
                v = {"world": "ambient", "donors": a.get("donors", {}), "gains_db": a.get("gains_db", {}),
                     "settings": a.get("settings", {})}
                style_objects(plan(v, cfg)["styles"])        # raises on a misspelt setting


if __name__ == "__main__":
    unittest.main()
