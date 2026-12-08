"""The steward's diary (nodes/diary.py): one plain sentence for each audition, keep and revert of a
steward that acts; it only watches (the steward decides the same with it or without it)."""
import http.client
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.nodes import diary as D
from sonic_bin.nodes import steward as S
from tests.test_steward import HEALTHY, FakeGroup, drive, pool

BAD = {**HEALTHY, "lowmid_db": 0.0}
GOOD = {**HEALTHY, "lowmid_db": -3.0}
WORSE = {**HEALTHY, "lowmid_db": 2.0}
SAME = {**HEALTHY, "lowmid_db": -0.2}
STILL = {**HEALTHY, "movement": 1.0}
MOVING = {**HEALTHY, "movement": 3.0}
NOON = time.mktime((2026, 12, 7, 21, 14, 0, 0, 0, -1))


class TestDiary(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.path = self.tmp / "logs" / "steward-diary.txt"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_steward(self, rows, mode="act", diary=True, explore=False):
        g = FakeGroup()
        st = S.Steward(pool(), mode=mode, seed=1, diary=D.Diary(self.path, now=lambda: NOON) if diary else None)
        if not explore:
            st.rng = mock.Mock(random=lambda: 1.0)
        drive(st, g, rows)
        return st, g

    def lines(self):
        return self.path.read_text().splitlines() if self.path.exists() else []

    def test_audition_then_keep(self):
        self.run_steward([BAD] * 12 + [GOOD] * 6)
        self.assertEqual(self.lines(), [
            "2026-12-07 21:14 the mix got muddy, so I'm trying another texture (texture1 in for texture0).",
            "2026-12-07 21:14 kept texture1 in the texture: the mud cleared by 3.0 dB and the mix stayed healthy.",
        ])

    def test_revert_when_worse_and_at_the_deadline(self):
        self.run_steward([BAD] * 4 + [WORSE] * 14)
        self.assertEqual(self.lines()[1], "2026-12-07 21:14 put texture0 back in the texture: texture1 made the mix muddier.")
        self.path.unlink()
        self.run_steward([BAD] * 4 + [SAME] * 40)
        self.assertEqual(self.lines()[1],
                         "2026-12-07 21:14 put texture0 back in the texture: texture1 made no clear difference.")

    def test_a_still_mix(self):
        self.run_steward([STILL] * 12 + [MOVING] * 6)
        got = self.lines()
        self.assertTrue(got[0].endswith("the mix went still, so I'm trying another texture (texture1 in for texture0)."), got)
        self.assertTrue(got[1].endswith("the mix is moving again and stayed healthy."), got)

    def test_one_line_for_each_audition_keep_and_revert_and_none_for_a_hold(self):
        st, _ = self.run_steward([HEALTHY] * 20 + [BAD] * 4 + [WORSE] * 40)
        told = [d for d in st.log if d["what"] in ("audition", "keep", "revert")]
        self.assertTrue(any(d["what"] == "hold" for d in st.log))
        self.assertEqual(len(self.lines()), len(told))
        for line in self.lines():
            self.assertRegex(line, r"^\d{4}-\d\d-\d\d \d\d:\d\d \S.*\.$")
            self.assertNotIn("\u2014", line)                              # no em dashes

    def test_a_shadow_steward_writes_nothing(self):
        st, _ = self.run_steward([BAD] * 60, mode="shadow")
        self.assertTrue(any(d["what"] == "audition" for d in st.log))
        self.assertEqual(self.lines(), [])

    def test_the_diary_only_watches(self):
        rows = [HEALTHY] * 50 + [BAD] * 4 + [WORSE] * 14 + [HEALTHY] * 60 + [STILL] * 12 + [MOVING] * 30
        with_d, g1 = self.run_steward(list(rows), explore=True)
        without, g2 = self.run_steward(list(rows), diary=False, explore=True)
        self.assertEqual(with_d.log, without.log)                         # every decision, time and number
        self.assertEqual(g1.swaps, g2.swaps)
        self.assertEqual(with_d.rng.random(), without.rng.random())       # the same random draws were made

    def test_a_failed_write_never_stops_the_steward(self):
        self.tmp.joinpath("logs").write_text("a file where the folder should be")
        with self.assertLogs("sonic-bin", level="ERROR"):
            st, g = self.run_steward([BAD] * 12 + [GOOD] * 6)
        self.assertEqual(st.log[-1]["what"], "keep")
        self.assertEqual(g.seats["texture"].node.gid, "texture1")

    def test_tonight_is_the_newest_lines_of_the_last_hours(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("2026-12-06 21:00 an old night.\n"
                             + "".join(f"2026-12-07 20:{m:02d} line {m}.\n" for m in range(10)) + "not a line\n")
        got = D.tonight(self.path, now=NOON)
        self.assertEqual(len(got), D.LINES)
        self.assertEqual(got[-1], {"time": "20:09", "text": "line 9."})
        self.assertEqual(got[0]["text"], "line 2.")
        self.assertEqual(D.tonight(self.tmp / "none.txt"), [])

    def test_for_the_radio_the_newest_two_with_their_times(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("2026-12-06 21:00 an old night.\n"
                             + "".join(f"2026-12-07 20:{m:02d} line {m}.\n" for m in range(5)))
        d = D.for_radio(self.path, now=NOON)
        self.assertEqual([(l["time"], l["text"]) for l in d["lines"]], [("20:03", "line 3."), ("20:04", "line 4.")])
        self.assertEqual(set(d["lines"][0]), {"t", "time", "text"})
        self.assertEqual(d["made"], NOON)
        self.assertEqual(D.for_radio(self.tmp / "none.txt", now=NOON)["lines"], [])

    def test_the_habitat_page_shows_it(self):
        from sonic_bin.web import bridge as B
        self.path.parent.mkdir(parents=True)
        self.path.write_text(time.strftime("%Y-%m-%d %H:%M") + " kept a01671 in the texture: it helped.\n")
        before = self.path.read_bytes()
        b = B.WebBridge({"port": 0, "diary": str(self.path)})
        b.start()
        try:
            def get(path, host=None):
                c = http.client.HTTPConnection("127.0.0.1", b.port, timeout=5)
                c.request("GET", path, headers={"Host": host or f"127.0.0.1:{b.port}"})
                r = c.getresponse()
                data = r.read()
                c.close()
                return r.status, data
            status, body = get("/diary")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["lines"][0]["text"], "kept a01671 in the texture: it helped.")
            self.assertEqual(get("/diary", "example.com")[0], 403)        # this Mac only
            page = get("/")[1].decode()
            self.assertIn("what changed tonight", page)
            self.assertIn('fetch("/diary")', page)
        finally:
            b.stop()
        self.assertEqual(self.path.read_bytes(), before)                  # the page only reads


if __name__ == "__main__":
    unittest.main()
