"""The clip page on the Pi (docs/plan-pi-nursery.md, block 7): the server keeps each rating as a file,
and the nursery's refill turns new ratings into votes for the breeder, drops rated clips and tops
the page up, without breeding or writing the population."""
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from sonic_bin.config import ROOT
from sonic_bin.evo import clips as C
from sonic_bin.evo import genome as G
from sonic_bin.evo.clip_server import serve
from sonic_bin.evo.population import Population
from sonic_bin.evo.review import take_inbox

FOUNDER = ROOT / "evo" / "founders" / "chip.toml"


class TestServer(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.page, self.ratings = self.tmp / "page", self.tmp / "ratings"
        (self.page / "clips").mkdir(parents=True)
        (self.page / "clips.json").write_text(json.dumps([{"id": "c00001"}, {"id": "c00002"}]))
        (self.page / "clips" / "c00001.mp3").write_bytes(b"ID3 not really")
        (self.tmp / "secret.txt").write_text("not for the phone")
        self.root = self.tmp / "chip"                                  # the nursery's population
        self.root.mkdir()
        (self.root / "state.json").write_text("{}")
        self.srv = serve(self.page, self.ratings, "127.0.0.1", 0, ROOT / "deploy" / "clip_page.html", root=self.root)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def get(self, path):
        with urllib.request.urlopen(self.url + path, timeout=5) as r:
            return r.status, r.read()

    def post(self, body):
        req = urllib.request.Request(self.url + "rate", data=json.dumps(body).encode(), method="POST",
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status
        except urllib.error.HTTPError as e:
            e.close()
            return e.code

    def test_the_page_its_clips_and_nothing_else(self):
        code, html = self.get("")
        self.assertEqual(code, 200)
        self.assertIn(b"TRAINING CLIPS", html)
        self.assertNotIn(b"claude.use", html)                       # no artifact storage: ratings go to the Pi
        self.assertEqual(json.loads(self.get("clips.json")[1])[0]["id"], "c00001")
        self.assertEqual(self.get("clips/c00001.mp3")[1], b"ID3 not really")
        for bad in ("../secret.txt", "clips/../../secret.txt", "secret.txt", "clips/c00001.wav"):
            with self.assertRaises(urllib.error.HTTPError, msg=bad) as e:
                self.get(bad)
            self.assertEqual(e.exception.code, 404)
            e.exception.close()

    def test_each_rating_is_a_file_the_refill_takes_in(self):
        self.assertEqual(self.post({"id": "c00001", "v": 1}), 200)
        self.assertEqual(self.post({"id": "c00001", "v": -1}), 200)    # changed: the last one counts
        self.assertEqual(self.post({"id": "c00002", "v": 0}), 200)
        self.assertEqual(json.loads((self.ratings / "c00001.json").read_text())["v"], -1)
        for bad in ({"id": "../x", "v": 1}, {"id": "c00001", "v": 2}, {"id": "c00001"}, ["c00001", 1]):
            self.assertEqual(self.post(bad), 400, bad)
        given = json.loads(self.get("status.json")[1])["ratings"]
        self.assertEqual({g: r["v"] for g, r in given.items()}, {"c00001": -1, "c00002": 0})
        self.assertEqual(sorted(p.name for p in self.ratings.iterdir()), ["c00001.json", "c00002.json"])

    def test_the_page_sees_a_rating_saved_then_sent_then_counted(self):
        state = lambda: json.loads(self.get("status.json")[1])["ratings"]["c00001"]["state"]
        self.post({"id": "c00001", "v": 1})
        self.assertEqual(state(), "saved")
        self.assertEqual(C.pass_on(self.ratings, self.root, grace_s=60)["new_ratings"], 0)   # still in its grace
        self.assertEqual(C.pass_on(self.ratings, self.root)["new_ratings"], 1)
        self.assertEqual(state(), "sent")
        self.assertEqual(self.post({"id": "c00001", "v": -1}), 409)                         # sent: it stands
        counted = []                                                    # the nursery's breeder takes it
        self.assertEqual(take_inbox(self.root, counted), [("vote", "c00001", 1, "user", "clip page")])
        (self.root / "state.json").write_text(json.dumps({"counted": counted}))
        self.assertEqual(state(), "counted")


class TestNurseryRefill(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root, self.page, self.ratings = self.tmp / "chip", self.tmp / "page", self.tmp / "ratings"
        pop = Population(self.root)
        base = G.load(FOUNDER)
        for i in range(1, 9):
            g = {**base, "id": f"c{i:05d}"}
            pop.record(g, [], [], {"total": 0.5, "descriptors": {"lufs": -18, "centroid": 900 + 50 * i,
                                                                 "density": 6, "silence": 0.2}}, "living")
            pop.lineage[g["id"]]["born"] = 1000.0 + i
            pop.add_living(g)
        pop.save()
        (self.page / "clips").mkdir(parents=True)
        (self.page / "clips.json").write_text(json.dumps([{"id": "c00001"}, {"id": "c00002"}]))
        for gid in ("c00001", "c00002"):
            (self.page / "clips" / f"{gid}.mp3").write_bytes(b"mp3")
        self.ratings.mkdir()
        (self.ratings / "c00001.json").write_text('{"v": 1}')            # a like and a skip from the phone
        (self.ratings / "c00002.json").write_text('{"v": 0}')
        self.state = (self.root / "state.json").read_text()
        self.lineage = (self.root / "lineage.json").read_text()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def fake_make(self, out, n=60, only=None, exclude=(), write_list=True, root=None):
        self.assertEqual(root, self.root)
        for gid in only:
            (out / "clips" / f"{gid}.mp3").write_bytes(b"mp3")
        return [{"id": gid} for gid in only]

    def test_ratings_become_votes_and_the_page_is_topped_up_without_breeding(self):
        never = mock.Mock(side_effect=AssertionError("the nursery's breeder does that"))
        with mock.patch.object(C, "make", self.fake_make), mock.patch.object(C, "breed", never), \
                mock.patch.object(C, "apply_inbox", never):
            out = C.refill(self.page, self.ratings, self.root, breeds=False, target=3)
            self.assertEqual((out["like"], out["skip"], out["bred"]), (1, 1, 0))
            self.assertEqual(sorted(out["removed"]), ["c00001", "c00002"])
            page = [c["id"] for c in json.loads((self.page / "clips.json").read_text())]
            self.assertEqual(len(page), 3)                                  # topped up to the target
            self.assertFalse(set(page) & {"c00001", "c00002"})              # rated clips are gone
            self.assertFalse((self.page / "clips" / "c00001.mp3").exists())
            counted = []                                                    # the breeder's, in state.json
            self.assertEqual(take_inbox(self.root, counted), [("vote", "c00001", 1, "user", "clip page")])   # skips teach nothing
            again = C.refill(self.page, self.ratings, self.root, breeds=False, target=3)
            self.assertEqual((again["new_ratings"], again["added"]), (0, []))
            self.assertEqual(take_inbox(self.root), [])                     # never passed on twice
            C.ingest(self.ratings, self.root)                               # a refill stopped before its ledger
            self.assertEqual(take_inbox(self.root, counted), [])            # passes it on again: counted once
        self.assertEqual((self.root / "state.json").read_text(), self.state)       # the population is untouched
        self.assertEqual((self.root / "lineage.json").read_text(), self.lineage)


if __name__ == "__main__":
    unittest.main()
