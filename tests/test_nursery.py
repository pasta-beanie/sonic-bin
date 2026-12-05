"""The Pi nursery (docs/plan-pi-nursery.md, block 3): `overnight --forever` with a temperature
pause, stop rules that end it cleanly, notices, and an inbox that carries every message the live
session sends the breeder. No real breeding here: the breeder process and the population checks
are stand-ins, so these run in seconds."""
import concurrent.futures
import json
import queue
import shutil
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.config import ROOT
from sonic_bin.evo import breeder as B
from sonic_bin.evo import genome as G
from sonic_bin.evo import overnight as O
from sonic_bin.evo.breeder import _handle
from sonic_bin.evo.population import Population
from sonic_bin.evo.review import INBOX, take_inbox, to_inbox

FOUNDER = ROOT / "evo" / "founders" / "moss.toml"
HEALTHY = {"living": 16, "niches": {"a": 3, "b": 3, "c": 3, "d": 3, "e": 4}, "families": {"x": 2},
           "biggest_family": 2, "voice_mixes": 6, "distance": 0.8, "free_gb": 200.0}


class TestInbox(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_every_breeder_message_survives_the_inbox(self):
        sent = [("vote", "c00001", -1, "user", "too busy"), ("live", "c00002", {"score": 0.61, "healthy": True}),
                ("unhealthy", "c00003", "3 dropouts"), ("bookmark", "c00004"), ("playing", "c00005")]
        for m in sent:
            to_inbox(self.tmp, m)
        self.assertEqual(take_inbox(self.tmp), sent)
        self.assertEqual(take_inbox(self.tmp), [])                          # taken exactly once

    def test_old_vote_lines_still_count(self):
        with open(self.tmp / INBOX, "w") as f:
            f.write(json.dumps({"id": "g00001", "value": 1}) + "\n")                       # the first format
            f.write(json.dumps({"op": "vote", "id": "g00002", "value": -1, "by": "user",
                                "why": "a clip rated on the page", "t": 1.0}) + "\n")     # clips, nodes, judge
            f.write(json.dumps({"op": "teleport", "id": "g00003"}) + "\n")               # unknown: skipped
            f.write("not json\n")
        self.assertEqual(take_inbox(self.tmp), [("vote", "g00001", 1, "claude", ""),
                                                ("vote", "g00002", -1, "user", "a clip rated on the page")])

    def test_each_message_reaches_the_population_through_the_breeders_handling(self):
        pop = Population(self.tmp)
        g = {**G.load(FOUNDER), "id": "c00001"}
        pop.record(g, [], [], {"total": 0.5}, "living")
        pop.add_living(g)
        pop.state["living"].append("c00001")
        pop.save()
        for m in [("vote", "c00001", 1, "user", "keeps a beat"), ("live", "c00001", {"score": 0.7, "healthy": True}),
                  ("unhealthy", "c00001", "3 dropouts"), ("bookmark", "c00001"), ("playing", "c00001")]:
            to_inbox(self.tmp, m)
        for m in take_inbox(self.tmp):                                     # what the breeder's loop does
            _handle(pop, m)
        kinds = [(f["kind"], f["value"]) for f in pop.lineage["c00001"]["fitness"]]
        self.assertIn(("vote", 1.0), kinds)
        self.assertIn(("live", 0.7), kinds)
        self.assertIn(("live", 0.0), kinds)                                 # the unhealthy report
        self.assertEqual(pop.state["votes"]["c00001"], 1)
        self.assertIn("c00001", pop.state["unhealthy"])
        self.assertTrue((self.tmp / "bookmarks" / "c00001.toml").exists())
        self.assertEqual(pop.state["playing"], "c00001")


class TestThermostat(unittest.TestCase):
    def test_pauses_above_80_and_resumes_only_below_70(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            sensor = tmp / "temp"
            th = O.Thermostat(80.0, 70.0, sensor)
            self.assertIsNone(th.step())                                    # no sensor (the Mac): nothing happens
            got = []
            for c in (55.0, 79.9, 80.0, 83.5, 75.0, 70.1, 70.0, 64.0, 81.0):
                sensor.write_text(f"{int(c * 1000)}\n")                     # Linux: thousandths of a degree
                got.append(th.step())
            self.assertEqual(got, [None, None, "pause", None, None, None, "resume", None, "pause"])
            self.assertEqual(th.peak, 83.5)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class _Proc:
    def __init__(self, alive=True):
        self.alive = alive

    def start(self):
        pass

    def is_alive(self):
        return self.alive

    def join(self, timeout=None):
        pass

    def terminate(self):
        self.alive = False


class _Ctx:
    """multiprocessing's spawn context, without a breeder: the queues are plain."""

    def __init__(self, alive=True):
        self.alive, self.queues, self.procs, self.news = alive, [], [], []

    def Queue(self):
        q = queue.Queue()
        if len(self.queues) == 1:                                           # the breeder's news (outq)
            for m in self.news:
                q.put(m)
        self.queues.append(q)
        return q

    def Process(self, target, args, name):
        self.procs.append(args)
        return _Proc(self.alive)


class TestNurseryRun(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.sent = []
        (self.tmp / "pop").mkdir()                                          # the nursery's population folder
        self.ctx = _Ctx()
        self.patches = [mock.patch.object(O.mp, "get_context", lambda _: self.ctx),
                        mock.patch.object(O, "sonic_bin_running", lambda: False),
                        mock.patch.object(O, "notify", lambda topic, text: self.sent.append(text)),
                        mock.patch.object(O, "LOG", self.tmp / "overnight.log"),
                        mock.patch.object(O, "POLL_S", 0.01),
                        mock.patch.object(O, "print", lambda *a, **k: None, create=True),   # the log still gets it
                        mock.patch.object(O.signal, "signal")]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_it(self, *argv, health=HEALTHY):
        with mock.patch.object(O, "diversity", lambda pop: dict(health)):
            return O.main(["--root", str(self.tmp / "pop"), *argv])

    def test_a_stop_rule_ends_the_nursery_with_0_and_says_why(self):
        rc = self.run_it("--forever", "--notify", "--check-min", "0", health={**HEALTHY, "niches": {"a": 16}})
        self.assertEqual(rc, 0)                                             # the service won't restart it
        self.assertTrue(self.sent[0].startswith("started: 2 helpers at duty 0.5"), self.sent)   # [nursery]
        self.assertEqual(self.sent[-1], "stopped: only 1 niches filled (minimum 2). It won't restart until someone looks.")
        cfg = self.ctx.procs[0][2]
        self.assertEqual((cfg["workers"], cfg["duty"]), (2, 0.5))

    def test_a_crash_exits_1_and_says_so(self):
        self.ctx.alive = False                                              # the breeder died at once
        rc = self.run_it("--forever", "--notify")
        self.assertEqual(rc, 1)
        self.assertTrue(self.sent[-1].startswith("crashed: the breeder stopped"), self.sent)

    def test_too_little_disk_is_a_stop_not_a_restart_loop(self):
        with mock.patch.object(O, "free_gb", lambda root: 1.5):
            rc = self.run_it("--forever", "--notify")
        self.assertEqual(rc, 0)
        self.assertEqual(self.ctx.procs, [])                                # no breeder started
        self.assertIn("not started: only 1.5 GB free", self.sent[-1])

    def test_the_temperature_pauses_the_breeder(self):
        sensor = self.tmp / "temp"
        sensor.write_text("85000\n")
        with mock.patch.object(O, "THERMAL", sensor), mock.patch.object(O, "TEMP_S", 0.0):
            rc = self.run_it("--hours", str(0.5 / 3600), "--workers", "1")
        self.assertEqual(rc, 0)
        inq = self.ctx.queues[0]
        self.assertEqual(list(inq.queue), [("pause", True), ("quit",)])      # once, then it waits to cool
        summary = json.loads(next((self.tmp / "pop" / "reviews").glob("overnight-*.json")).read_text())
        self.assertEqual((summary["peak_c"], summary["pauses"]), (85.0, 1))
        self.assertEqual(self.ctx.procs[0][2]["workers"], 1)                # a flag beats [nursery]


    def test_each_birth_gets_a_line_with_its_fitness(self):
        self.ctx.news = [("born", "c00007", 0.62, ["c00001", "c00002"], ["mutate"], "living"),
                         ("born", "c00008", 0.12, ["c00003"], [], "rejected")]
        self.run_it("--hours", str(0.2 / 3600), "--workers", "1")
        log = (self.tmp / "overnight.log").read_text()
        self.assertIn(" born c00007 from c00001 × c00002: living (fitness 0.62)\n", log)
        self.assertIn(" born c00008 from c00003: rejected (fitness 0.12)\n", log)

class TestBreederPause(unittest.TestCase):
    def test_no_new_offspring_while_paused(self):
        tmp = Path(tempfile.mkdtemp())
        submitted = []

        class Pool:
            def __init__(self, *a, **k):
                pass

            def submit(self, fn, *a):
                submitted.append(a[0]["id"])
                return concurrent.futures.Future()                          # a pre-listen that never ends

            def shutdown(self, **k):
                pass

        class Quit(Exception):
            pass

        def fake_exit(code):
            raise Quit()

        inq, outq = queue.Queue(), queue.Queue()
        inq.put(("pause", True))
        done = []

        def run():
            try:
                B.main(inq, outq, {"workers": 1, "interval_s": 0.0, "fresh_blood_every": 0}, str(tmp))
            except Quit:
                done.append(True)

        try:
            with mock.patch.object(B, "seed_population"), mock.patch.object(B, "reseed_niches"), \
                    mock.patch.object(B, "_helper_init"), mock.patch.object(B.os, "_exit", fake_exit), \
                    mock.patch.object(B, "make_child", lambda pop, rng, c: ({"id": pop.next_id()}, [], [])), \
                    mock.patch("concurrent.futures.ProcessPoolExecutor", Pool):
                t = threading.Thread(target=run, daemon=True)
                t.start()
                time.sleep(0.6)
                self.assertEqual(submitted, [])                             # paused: nothing new
                inq.put(("pause", False))
                time.sleep(0.6)
                self.assertEqual(len(submitted), 1)                         # resumed (one helper, still busy)
                inq.put(("quit",))
                t.join(5)
            self.assertEqual(done, [True])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


    def test_each_vote_counted_gets_a_line_in_the_log(self):
        tmp = Path(tempfile.mkdtemp())
        to_inbox(tmp, ("vote", "c00001", 1, "user", "clip page"))
        inq, outq, handled = queue.Queue(), queue.Queue(), []
        inq.put(("pause", True))

        def fake_exit(code):
            raise SystemExit

        try:
            with mock.patch.object(B, "seed_population"), mock.patch.object(B, "reseed_niches"), \
                    mock.patch.object(B, "_helper_init"), mock.patch.object(B.os, "_exit", fake_exit), \
                    mock.patch.object(B, "_handle", lambda pop, m: handled.append(m)), \
                    mock.patch("concurrent.futures.ProcessPoolExecutor", mock.MagicMock()):
                t = threading.Thread(target=B.main, args=(inq, outq, {"workers": 1}, str(tmp)), daemon=True)
                t.start()
                got = [outq.get(timeout=5) for _ in range(2)]
                inq.put(("quit",))
                t.join(5)
            self.assertEqual(got, [("ready",), ("log", "vote counted: c00001 like (clip page)")])
            self.assertEqual(handled, [("vote", "c00001", 1, "user", "clip page")])     # counted as before
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

if __name__ == "__main__":
    unittest.main()
