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
from sonic_bin.evo import clip_server as S
from sonic_bin.evo.clip_server import serve
from sonic_bin.evo.population import Population
from sonic_bin.evo.review import take_inbox

FOUNDER = ROOT / "evo" / "founders" / "moss.toml"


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
        self.log = self.tmp / "overnight.log"                          # the nursery's log
        self.srv = serve(self.page, self.ratings, "127.0.0.1", 0, ROOT / "deploy" / "clip_page.html", root=self.root,
                         log=self.log)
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


    def test_the_nursery_page_follows_the_log_without_repeating_a_line(self):
        self.assertIn(b"SONIC-BIN \xc2\xb7 NURSERY", self.get("nursery")[1])
        stamp = lambda i: f"2026-12-04 18:{i // 60:02d}:{i % 60:02d}"
        self.log.write_text("".join(f"{stamp(i)} born c{i:05d}: living (fitness 0.50)\n" for i in range(250))
                            + "2026-12-04 18:59:59 born c99999: liv")                  # still being written
        look = lambda q="": json.loads(self.get("nursery.json" + q)[1])
        d = look()
        self.assertEqual(d["lines"][0][1][20:31], "born c00150")                        # the last 100
        self.assertEqual(d["lines"][-1][1][20:31], "born c00249")
        self.assertTrue(d["older"])
        self.assertEqual(look(f"?after={d['end']}")["lines"], [])                         # nothing new yet
        with open(self.log, "a") as f:
            f.write("ing (fitness 0.61)\n2026-12-04 19:00:00 breeder: vote counted: c00007 like (clip page)\n")
        new = look(f"?after={d['end']}")                                                    # after a dropped link too
        self.assertEqual([t[20:] for _, t in new["lines"]],
                         ["born c99999: living (fitness 0.61)", "breeder: vote counted: c00007 like (clip page)"])
        self.assertEqual(look(f"?after={new['end']}")["lines"], [])
        old = look(f"?before={d['lines'][0][0]}")                                         # load older lines
        self.assertEqual([t[25:31] for _, t in old["lines"]], [f"c{i:05d}" for i in range(50, 150)])
        self.assertTrue(old["older"])
        oldest = look(f"?before={old['lines'][0][0]}")
        self.assertEqual((len(oldest["lines"]), oldest["older"]), (50, False))
        self.assertTrue(look("?after=99999999")["reset"])                                 # a new log: start again
        for bad in ("?after=x", "?before=-1"):
            with self.assertRaises(urllib.error.HTTPError, msg=bad) as e:
                self.get("nursery.json" + bad)
            self.assertEqual(e.exception.code, 400)
            e.exception.close()

    def test_the_status_line_says_breeding_paused_or_stopped(self):
        status = lambda: json.loads(self.get("nursery.json")[1])["nursery"]

        def say(text):
            with open(self.log, "a") as f:
                f.write(f"2026-12-04 18:00:00 {text}\n")
        with mock.patch.object(S, "nursery_state", lambda: "running"):
            say("start: forever, 2 helpers")
            self.assertEqual(status()["state"], "breeding")
            say("pause: 81.2 °C (pause at 80, resume at 70)")
            self.assertEqual((status()["state"], status()["why"]), ("paused", "81.2 °C (pause at 80, resume at 70)"))
            say("resume: 69.8 °C (pause at 80, resume at 70)")
            self.assertEqual(status()["state"], "breeding")
        with mock.patch.object(S, "nursery_state", lambda: "stopped"):
            say("STOP: only 3 niches filled (minimum 4)")
            self.assertEqual((status()["state"], status()["why"]), ("stopped", "only 3 niches filled (minimum 4)"))

    def test_the_family_tree_shows_the_window_its_parents_the_pool_and_when_each_left(self):
        (self.root / "state.json").unlink()                           # a population's own fresh state
        pop = Population(self.root, pop_max=2)
        g = G.load(FOUNDER)
        old, mid, kid, bad = ({**g, "id": i} for i in ("c00001", "c00002", "c00003", "c00004"))
        for c, ps, st in ((old, [], "living"), (mid, ["c00001"], "living"), (kid, ["c00002", "c00001"], "living"),
                          (bad, ["c00002"], "rejected")):
            pop.record(c, ps, ["a change"], {"total": 0.7, "notes": ["too quiet"] if st == "rejected" else []}, st)
            if st == "living":
                pop.add_living(c)
            else:
                pop.store_rejected(c)
        pop.lineage["c00001"]["born"] -= 48 * 3600                     # a founder from two days ago
        pop.archive("c00002")                                         # it leaves the pool now
        pop.state["votes"]["c00003"] = 1
        pop.save()
        t = json.loads(self.get("tree.json?hours=3")[1])
        self.assertEqual(t["pool"], ["c00001", "c00003"])
        rows = {n[0]: n for n in t["nodes"]}
        self.assertEqual(set(rows), {"c00001", "c00002", "c00003", "c00004"})   # the old founder: a parent and in the pool
        self.assertEqual([rows[i][4] for i in sorted(rows)], ["living", "retired", "living", "rejected"])
        self.assertEqual(rows["c00003"][1:3], ["c00002", "c00001"])
        self.assertGreater(rows["c00002"][6], 0)                       # when it left is on record
        self.assertEqual((rows["c00001"][6], rows["c00003"][7]), (0, 1))
        self.assertEqual(t["mac"], {})                                 # no set has told the Pi yet
        (self.root / "mac-playing.json").write_text(json.dumps(
            {"t": 1.0, "open": True, "four": {"bass": "c00002", "texture": "g00999"}}))
        t = json.loads(self.get("tree.json?hours=3")[1])
        self.assertEqual(t["mac"]["four"], {"bass": "c00002", "texture": "g00999"})
        self.assertIn("c00002", {n[0] for n in t["nodes"]})                # retired on the Pi, still drawn
        d = json.loads(self.get("node.json?id=c00004")[1])
        self.assertEqual((d["status"], d["prelisten"]["notes"], d["mutations"]), ("rejected", ["too quiet"], ["a change"]))
        self.assertEqual(json.loads(self.get("node.json?id=c00002")[1])["children"], ["c00003", "c00004"])
        for bad_q in ("node.json?id=c09999", "node.json?id=../x", "tree.json?hours=x", "tree.json?hours=0",
                      "tree.json?hours=9999"):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.get(bad_q)
            self.assertIn(e.exception.code, (400, 404))
            e.exception.close()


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
