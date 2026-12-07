"""The dream desk (dreaming/desk.py) and the Pi page serving it (evo/clip_server.py with [dreams])."""
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from sonic_bin.dreaming import desk
from sonic_bin.evo import genome as G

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


class Desk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        r = Path(self.tmp.name)
        self.page, self.pop = a_page(r), r / "pop"
        self.find = lambda gid: G.validate(HOST)[0]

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

    def test_nonsense_is_refused(self):
        for did, v in (("../x", 1), ("d12071600_01", 2)):
            with self.assertRaises(ValueError):
                desk.vote(self.page, did, v)
        with self.assertRaises(KeyError):
            desk.vote(self.page, "d12071600_99", 1)


class Page(unittest.TestCase):
    def test_the_pi_page_serves_dreams_only(self):
        from sonic_bin.evo import clip_server as C
        with tempfile.TemporaryDirectory() as tmp:
            r = Path(tmp)
            page = a_page(r)
            srv = C.serve(r / "clips", r / "ratings", "127.0.0.1", 0, root=r / "pop", log=r / "log", dreams=page)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{srv.server_address[1]}"
            try:
                self.assertIn(b"dreams", urllib.request.urlopen(base + "/").read())
                self.assertEqual(len(json.loads(urllib.request.urlopen(base + "/dreams.json").read())["open"]), 2)
                req = urllib.request.Request(base + "/dreams/d12071600_01.mp3", headers={"Range": "bytes=3-9"})
                res = urllib.request.urlopen(req)
                self.assertEqual((res.status, res.read()), (206, bytes(range(7))))
                post = urllib.request.Request(base + "/vote", data=json.dumps({"id": "d12071600_02", "v": -1}).encode(),
                                              headers={"Content-Type": "application/json"})
                self.assertEqual(json.loads(urllib.request.urlopen(post).read())["v"], -1)
                for bad in ("/clips.json", "/status.json", "/dreams/d12071600_01.json", "/dreams/../config.toml"):
                    with self.subTest(path=bad), self.assertRaises(urllib.error.HTTPError):
                        urllib.request.urlopen(base + bad)
                self.assertEqual(urllib.request.urlopen(base + "/nursery").status, 200)
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
