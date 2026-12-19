"""The dream desk (dreaming/desk.py) and the Pi page serving it (evo/pi_pages.py with [dreams])."""
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sonic_bin.dreaming import desk
from sonic_bin.config import ROOT
from sonic_bin.evo import genome as G

FOUNDER = ROOT / "evo" / "founders" / "moss.toml"

SPEC = {"kind": "synth", "seed": 7, "seconds": 6,
        "voices": [{"source": {"type": "impulse"}, "body": [{"type": "modes", "hz": 520, "ratios": "bar", "decay_s": 1.5}],
                    "time": {"type": "punctuate", "count": 3}}], "space": {"t60": 0}}
HOST = {"id": "a00042", "seed": 4}


def a_page(root: Path) -> Path:
    page = root / "page"
    page.mkdir()
    for n, mech in (("01", "rain"), ("02", "deep")):
        (page / f"d12071600_{n}.json").write_text(json.dumps(
            {"temperature": 0.9, "mechanism": mech, "text": "words", "spec": SPEC, "seconds": 6}))
        (page / f"d12071600_{n}.mp3").write_bytes(b"ID3" + bytes(range(50)))
    return page


def a_population(root: Path) -> Path:
    """The nursery: a00042 living on disk, and a00043, fitter but its genome not arrived yet."""
    pop = root / "pop"
    (pop / "genomes").mkdir(parents=True)
    G.save(G.validate(G.load(FOUNDER))[0] | {"id": "a00042"}, pop / "genomes" / "a00042.toml")
    pre = lambda total: [{"kind": "prelisten", "value": total, "total": total, "t": 1}]
    (pop / "state.json").write_text(json.dumps({"living": ["a00042", "a00043"], "votes": {}, "prefix": "a"}))
    (pop / "lineage.json").write_text(json.dumps({"a00042": {"fitness": pre(0.5), "parents": [], "generation": 1},
                                                  "a00043": {"fitness": pre(0.9), "parents": [], "generation": 1}}))
    return pop


class Desk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = Path(self.tmp.name)
        self.page, self.pop = a_page(r), a_population(r)
        self.find = None                                   # the real one: the host from the population

    def tearDown(self):
        self.tmp.cleanup()

    def test_open_dreams_say_nothing_about_what_they_are(self):
        got = desk.listing(self.page)
        self.assertEqual([d["id"] for d in got["open"]], ["d12071600_01", "d12071600_02"])
        self.assertNotIn("rain", json.dumps(got))
        self.assertNotIn("synth", json.dumps(got))

    def test_a_vote_waits_out_its_grace_then_plus_is_a_founder_and_minus_is_dropped(self):
        desk.vote(self.page, "d12071600_01", 1, "more   reverb\nand delay")
        desk.vote(self.page, "d12071600_02", -1)
        self.assertEqual(desk.settle(self.page, self.pop, 60, find=self.find), [])          # still in grace
        later = time.time() + 61
        got = desk.settle(self.page, self.pop, 60, now=later, find=self.find)
        self.assertEqual(sorted(got), [("d12071600_01", 1, "dream_12071600_01"), ("d12071600_02", -1, None)])
        g = G.validate(G.load(self.pop / "founders" / "dream_12071600_01.toml"))[0]
        self.assertEqual(g["synth"]["spec"], SPEC)
        self.assertIn("over a00042", g["about"])                  # the fitter a00043 has no genome yet
        self.assertIn("Ben: more reverb and delay", g["about"])
        self.assertFalse((self.page / "d12071600_02.mp3").exists())
        listed = desk.listing(self.page)
        self.assertEqual(listed["open"], [])
        self.assertEqual({d["id"]: d["founder"] for d in listed["decided"]},
                         {"d12071600_01": "dream_12071600_01", "d12071600_02": None})
        with self.assertRaises(PermissionError):                                           # it stands
            desk.vote(self.page, "d12071600_01", -1)

    def test_a_vote_taken_back_is_forgotten(self):
        desk.vote(self.page, "d12071600_01", 1)
        desk.vote(self.page, "d12071600_01", 0)
        self.assertEqual(desk.settle(self.page, self.pop, 0, now=time.time() + 1, find=self.find), [])
        self.assertEqual(len(desk.listing(self.page)["open"]), 2)
        self.assertFalse((self.pop / "founders").exists())

    def test_a_vote_cannot_change_once_its_grace_is_over(self):
        desk.vote(self.page, "d12071600_01", 1)
        vf = self.page / "votes" / "d12071600_01.json"
        row = json.loads(vf.read_text())
        row["t"] -= 61000                                   # the minute has gone by; settle() has not run yet
        vf.write_text(json.dumps(row))
        with self.assertRaises(PermissionError):
            desk.vote(self.page, "d12071600_01", -1)
        self.assertEqual(json.loads(vf.read_text())["v"], 1)

    def test_a_plus_that_cannot_become_a_founder_says_why_and_keeps_its_vote(self):
        def gone(gid):
            raise KeyError(gid)
        dream = json.loads((self.page / "d12071600_02.json").read_text())
        dream.update(spec={}, render={"donors": {"drone": "gone1"}})         # a donor dream, its donor gone
        (self.page / "d12071600_02.json").write_text(json.dumps(dream))
        desk.vote(self.page, "d12071600_02", 1)
        self.assertEqual(desk.settle(self.page, self.pop, 0, now=time.time() + 1, find=gone), [])
        self.assertTrue((self.page / "votes" / "d12071600_02.json").exists())
        self.assertFalse((self.page / "decided.json").exists())
        item = [d for d in desk.listing(self.page)["open"] if d["id"] == "d12071600_02"][0]
        self.assertEqual((item["vote"], "KeyError" in item["why"]), (1, True))

    def test_a_plus_that_failed_can_be_changed_after_its_grace_and_the_reason_clears(self):
        def gone(gid):
            raise KeyError(gid)
        dream = json.loads((self.page / "d12071600_02.json").read_text())
        dream.update(spec={}, render={"donors": {"drone": "gone1"}})
        (self.page / "d12071600_02.json").write_text(json.dumps(dream))
        desk.vote(self.page, "d12071600_02", 1)
        self.assertEqual(desk.settle(self.page, self.pop, 0, now=time.time() + 1, find=gone), [])
        vf = self.page / "votes" / "d12071600_02.json"
        row = json.loads(vf.read_text())
        row["t"] -= 61000                                   # its grace is over, but its founder failed
        vf.write_text(json.dumps(row))
        desk.vote(self.page, "d12071600_02", -1)            # no longer refused: the dream is dropped instead
        item = [d for d in desk.listing(self.page)["open"] if d["id"] == "d12071600_02"][0]
        self.assertEqual((item["vote"], item["why"]), (-1, None))
        self.assertEqual(desk.settle(self.page, self.pop, 0, now=time.time() + 1, find=gone),
                         [("d12071600_02", -1, None)])

    def test_nonsense_is_refused(self):
        for did, v in (("../x", 1), ("d12071600_01", 2)):
            with self.assertRaises(ValueError):
                desk.vote(self.page, did, v)
        with self.assertRaises(KeyError):
            desk.vote(self.page, "d12071600_99", 1)


class OneRoute(unittest.TestCase):
    """A + dream becomes the same founder from the Mac's blind set as from the Pi's desk (founder_for)."""

    def test_the_mac_and_the_pi_make_the_same_founder_and_skip_a_host_with_no_genome(self):
        from sonic_bin.dreaming import founder
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp)
            page, pop = a_page(r), a_population(r)
            self.assertEqual(founder.best_host(pop), "a00042")
            desk.vote(page, "d12071600_01", 1, "warm")
            desk.settle(page, pop, 0, now=time.time() + 1)
            from_desk = G.load(pop / "founders" / "dream_12071600_01.toml")
            dream = json.loads((page / "d12071600_01.json").read_text())
            from_mac = founder.founder_for(dream, "dream_12071600_01", "warm", root=pop)
            self.assertEqual(G.validate(from_mac)[0], G.validate(from_desk)[0])


class Page(unittest.TestCase):
    def test_the_pi_page_serves_dreams_only(self):
        from sonic_bin.evo import pi_pages as C
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp)
            page = a_page(r)
            srv = C.serve(page, "127.0.0.1", 0, root=r / "pop", log=r / "log")
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            try:
                self.assertIn(b"dreams", urllib.request.urlopen(base + "/").read())
                self.assertEqual(len(json.loads(urllib.request.urlopen(base + "/dreams.json").read())["open"]), 2)
                req = urllib.request.Request(base + "/dreams/d12071600_01.mp3", headers={"Range": "bytes=3-9"})
                res = urllib.request.urlopen(req)
                self.assertEqual((res.status, res.read()), (206, bytes(range(7))))
                post = urllib.request.Request(base + "/vote", data=json.dumps({"id": "d12071600_02", "v": -1}).encode(),
                                              headers={"Content-Type": "application/json", "Origin": base})
                self.assertEqual(json.loads(urllib.request.urlopen(post).read())["v"], -1)
                for bad in ("/clips.json", "/status.json", "/dreams/d12071600_01.json", "/dreams/../config.toml"):
                    with self.subTest(path=bad), self.assertRaises(urllib.error.HTTPError):
                        urllib.request.urlopen(base + bad)
                self.assertEqual(urllib.request.urlopen(base + "/nursery").status, 200)
            finally:
                srv.shutdown()
                srv.server_close()


class VoteOrigin(unittest.TestCase):
    """POST /vote is the desk's own page only: a cross-site page on the LAN cannot vote (Pi hardening, 16 Dec)."""

    def setUp(self):
        from sonic_bin.evo import pi_pages as C
        self.tmp = tempfile.TemporaryDirectory()
        r = Path(self.tmp.name)
        self.page = a_page(r)
        self.srv = C.serve(self.page, "127.0.0.1", 0, root=r / "pop", log=r / "log")
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def post(self, headers):
        import io
        import contextlib
        req = urllib.request.Request(self.base + "/vote",
                                     data=json.dumps({"id": "d12071600_01", "v": 1}).encode(),
                                     headers={"Content-Type": "application/json", **headers}, method="POST")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                with urllib.request.urlopen(req, timeout=5) as resp:
                    code, body = resp.status, json.loads(resp.read())
            except urllib.error.HTTPError as e:
                code, body = e.code, json.loads(e.read())
                e.close()
        return code, body, out.getvalue()

    def test_same_origin_is_accepted(self):
        code, body, log = self.post({"Origin": self.base})
        self.assertEqual((code, body["v"]), (200, 1))
        self.assertEqual(log, "")
        self.assertTrue((self.page / "votes" / "d12071600_01.json").exists())

    def test_same_site_referer_is_accepted_when_there_is_no_origin(self):
        code, _, _ = self.post({"Referer": self.base + "/"})
        self.assertEqual(code, 200)

    def test_a_foreign_origin_is_refused_and_logged_once(self):
        code, body, log = self.post({"Origin": "http://evil.example"})
        self.assertEqual((code, body), (403, {"error": "not from this page"}))
        self.assertEqual(len(log.strip().splitlines()), 1)
        self.assertIn("evil.example", log)
        self.assertFalse((self.page / "votes" / "d12071600_01.json").exists())

    def test_a_foreign_referer_with_no_origin_is_refused(self):
        code, _, _ = self.post({"Referer": "http://evil.example/page"})
        self.assertEqual(code, 403)

    def test_a_foreign_origin_wins_over_a_same_site_referer(self):
        code, _, _ = self.post({"Origin": "http://evil.example", "Referer": self.base + "/"})
        self.assertEqual(code, 403)

    def test_a_null_origin_is_refused(self):
        code, _, _ = self.post({"Origin": "null"})
        self.assertEqual(code, 403)

    def test_missing_both_is_refused_and_logged_once(self):
        code, body, log = self.post({})
        self.assertEqual((code, body), (403, {"error": "not from this page"}))
        self.assertEqual(len(log.strip().splitlines()), 1)
        self.assertFalse((self.page / "votes" / "d12071600_01.json").exists())


if __name__ == "__main__":
    unittest.main()
