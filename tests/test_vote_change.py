"""A dream voted + and then - has its founder set aside, so the README's send command does not send it."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from sonic_bin.dreaming import dream, founder
from sonic_bin.tools.analyse import beat_rate


class ChangedVote(unittest.TestCase):
    def test_a_founder_is_set_aside_when_its_dream_is_no_longer_liked(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, name = Path(tmp), "20261209-141221_from-x"
            run, founders = root / name, root / "founders"
            (run / "d").mkdir(parents=True)
            founders.mkdir()
            toml = founders / f"{founder.founder_id(name, 0.1)}.toml"
            toml.write_text("x = 1\n")
            (run / "d" / "dream.json").write_text("{}")
            (run / "run.json").write_text(json.dumps({"dreams": [{"folder": f"{name}/d", "temperature": 0.1, "name": "n", "text": "t",
                "ears": {"one_breath": "o"}, "checks": [], "from_liked": 0, "founder": toml.stem}]}))
            with mock.patch.multiple(dream, ROOT=root, LOG=root / "log.md", guard=lambda p: p, run_md=lambda r: "",
                                     cmd_founders=lambda f: None), mock.patch.object(founder, "FOUNDERS", founders):
                self.assertEqual(dream.cmd_vote(str(run), "-"), 0)
            self.assertEqual([p.name for p in founders.iterdir()], [toml.name + ".off"])
            self.assertNotIn("founder", json.loads((run / "run.json").read_text())["dreams"][0])


class BeatRate(unittest.TestCase):
    def test_a_pulse_reads_the_same_at_every_sample_rate(self):
        for sr in (44100, 48000):
            t = np.arange(sr * 12) / sr
            x = (1 + 0.8 * np.cos(2 * np.pi * 4 * t)) * np.sin(2 * np.pi * 1000 * t)
            self.assertAlmostEqual(beat_rate(x, sr, 1000.0), 4.0, delta=0.03)


if __name__ == "__main__":
    unittest.main()
