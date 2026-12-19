"""The reaction history report (tools/reaction_history): the oldest votes carry no 'by' and are Ben's."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.tools import reaction_history as rh


class BensVotes(unittest.TestCase):
    def test_a_legacy_vote_without_by_counts_as_bens(self):
        with tempfile.TemporaryDirectory() as tmp:
            pop = Path(tmp)
            (pop / "lineage.json").write_text(json.dumps({"g1": {"fitness": [
                {"kind": "vote", "t": 1.0, "value": 1, "why": "habitat page (drone)"},
                {"kind": "vote", "t": 2.0, "value": 1, "by": "user", "why": "habitat page (pad)"},
                {"kind": "vote", "t": 3.0, "value": -1, "by": "visitor", "why": "habitat page (pad)"}]}}))
            with mock.patch.object(rh, "POP", pop):
                out = rh.report()
        self.assertIn("Ben's votes recorded: 2;", out)


if __name__ == "__main__":
    unittest.main()
