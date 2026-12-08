"""Crowd vs curator (tools/crowd.py): Ben's votes next to the radio visitors', read-only."""
import hashlib
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from sonic_bin.tools import crowd


def vote(value, by, why):
    d = {"t": 1.0, "kind": "vote", "value": float(value), "why": why}
    if by:
        d["by"] = by
    return d


LINEAGE = {
    "a00001": {"fitness": [vote(1, "user", "+ on the habitat page (drone)"),
                           vote(1, "visitor", "+ on the bnsh.io radio (drone)"),
                           vote(1, "visitor", "+ on the bnsh.io radio (drone)")]},
    "a00002": {"fitness": [vote(-1, "user", "- on the habitat page (texture)"),
                           vote(1, "visitor", "+ on the bnsh.io radio (texture)")]},
    "a00003": {"fitness": [vote(2, "user", "saved in a combination (ambient)"),
                           vote(-1, "visitor", "- on the bnsh.io radio (pad)")]},
    "a00004": {"fitness": [vote(1, "visitor", "+ on the bnsh.io radio (accents)")]},      # Ben hasn't voted
    "a00005": {"fitness": [vote(1, None, "clip page")]},                                  # no visitor yet
    "a00006": {"fitness": [vote(1, "claude", "night offline solo drone"),                 # Claude's: left out
                           {"t": 1.0, "kind": "prelisten", "value": 0.9}]},
    "a00007": {"fitness": [vote(-3, "user", "kicked out on the habitat page (accents)"),
                           vote(1, "visitor", "+ on the bnsh.io radio (accents)")]},
    "a00008": {"fitness": [vote(1, "user", "+ on the habitat page (pad)"),                # Ben undecided (0)
                           vote(-1, "user", "- on the habitat page (pad)"),
                           vote(1, "visitor", "+ on the bnsh.io radio (pad)")]},
}


class TestCrowd(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        (self.root / "lineage.json").write_text(json.dumps(LINEAGE))
        (self.root / "state.json").write_text(json.dumps({"votes": {"a00001": 3}}))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def ids(self, c, key):
        return [r["id"] for r in c[key]]

    def test_three_lists(self):
        c = crowd.compare(self.root)
        self.assertEqual(self.ids(c, "both"), ["a00001"])
        self.assertEqual(sorted(self.ids(c, "visitors_only")), ["a00002", "a00007"])
        self.assertEqual(self.ids(c, "ben_only"), ["a00003"])
        self.assertEqual(self.ids(c, "waiting_for_ben"), ["a00004"])
        self.assertEqual(c["waiting_for_visitors"], 1)
        self.assertEqual((c["ben_voted"], c["visitors_voted"]), (6, 6))

    def test_part_and_counts(self):
        rows = crowd.tally(LINEAGE)
        self.assertEqual(rows["a00001"]["parts"], ["drone"])
        self.assertEqual(rows["a00001"]["visitors"], {"up": 2, "down": 0, "net": 2})
        self.assertEqual(rows["a00003"]["ben"], {"up": 2, "down": 0, "net": 2})
        self.assertEqual(rows["a00003"]["parts"], ["pad"])
        self.assertTrue(rows["a00007"]["kicked"])
        self.assertEqual(rows["a00007"]["ben"]["down"], 3)
        self.assertNotIn("a00006", rows)                                  # Claude's votes are not Ben's

    def test_text_and_page_show_part_id_counts(self):
        c = crowd.compare(self.root)
        t = crowd.text(c)
        for title in ("Both like (1)", "Visitors like, I don't (2)", "I like, visitors don't (1)"):
            self.assertIn(title, t)
        self.assertRegex(t, r"drone\s+a00001\s+me \+1 / -0\s+visitors \+2 / -0")
        p = crowd.page(c)
        for bit in ("a00001", "a00002", "a00003", "kicked out", "+2 / -0", "texture"):
            self.assertIn(bit, p)

    def test_reads_only(self):
        def snap():
            return {p.name: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
                    for p in self.root.iterdir()}
        before = snap()
        c = crowd.compare(self.root)
        crowd.text(c), crowd.page(c)
        self.assertEqual(snap(), before)                                  # nothing written, nothing new

    def test_empty_population(self):
        empty = self.root / "none"
        empty.mkdir()
        c = crowd.compare(empty)
        self.assertEqual((c["both"], c["visitors_only"], c["ben_only"]), ([], [], []))
        self.assertIn("none yet", crowd.text(c))
        self.assertIn("none yet", crowd.page(c))

    def test_the_habitat_page_serves_it(self):
        import http.client
        from sonic_bin.evo.verdicts import Verdicts
        from sonic_bin.web import bridge as B
        b = B.WebBridge({"port": 0})
        b.verdicts = Verdicts(self.root, main_root=self.root)             # never the real evo/
        b.start()
        try:
            conn = http.client.HTTPConnection("127.0.0.1", b.port, timeout=5)
            conn.request("GET", "/crowd", headers={"Host": f"127.0.0.1:{b.port}"})
            r = conn.getresponse()
            body = r.read().decode()
            conn.close()
        finally:
            b.stop()
        self.assertEqual(r.status, 200)
        self.assertIn("Crowd vs curator", body)
        self.assertIn("a00001", body)


if __name__ == "__main__":
    unittest.main()


class TestPublic(unittest.TestCase):
    """The radio's public line: two totals, nothing that could point at a visitor."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write(self, lineage):
        (self.root / "lineage.json").write_text(json.dumps(lineage))

    def test_agreement_counts_both_like_and_both_dislike(self):
        lin = dict(LINEAGE)
        lin["a00009"] = {"fitness": [vote(-1, "user", "- on the habitat page (drone)"),
                                     vote(-1, "visitor", "- on the bnsh.io radio (drone)")]}
        self.write(lin)
        # decided by both: a00001 agree, a00002 / a00003 / a00007 disagree, a00009 agree (both dislike);
        # a00008 (Ben at zero), a00004 and a00005 (one side only) and Claude's are left out
        self.assertEqual(crowd.public(self.root), {"agreed": 2, "of": 5})

    def test_only_the_last_ones_both_decided(self):
        lin = {}
        for i in range(15):
            agree = i >= 10                                    # the five newest agree
            ben = {"t": 100.0 + i, "kind": "vote", "value": 1.0, "by": "user", "why": "+ (drone)"}
            vis = {"t": 100.0 + i, "kind": "vote", "value": 1.0 if agree else -1.0, "by": "visitor", "why": "x"}
            lin[f"a{i:05d}"] = {"fitness": [ben, vis]}
        self.write(lin)
        self.assertEqual(crowd.public(self.root), {"agreed": 5, "of": 10})
        self.assertEqual(crowd.public(self.root, last=5), {"agreed": 5, "of": 5})

    def test_two_numbers_and_nothing_else(self):
        lin = dict(LINEAGE)
        lin["a00001"] = {**LINEAGE["a00001"], "notes": ["a visitor wrote something private"],
                         "describe": "private"}
        self.write(lin)
        out = crowd.public(self.root)
        self.assertEqual(set(out), {"agreed", "of"})
        self.assertTrue(all(isinstance(v, int) for v in out.values()))
        self.assertNotIn("private", json.dumps(out))

    def test_nothing_yet(self):
        self.assertEqual(crowd.public(self.root), {"agreed": 0, "of": 0})
