"""The morning summary (docs/plan-pi-nursery.md, block 8): the nursery's last 24 hours in a few short
lines, from the population (fossils included), the clip page and the nursery's log."""
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.config import ROOT, defaults
from sonic_bin.evo import genome as G
from sonic_bin.evo import nursery_report as R
from sonic_bin.evo.population import Population

FOUNDER = ROOT / "evo" / "founders" / "moss.toml"
NOW = time.mktime(time.strptime("2026-12-05 08:40:00", "%Y-%m-%d %H:%M:%S"))


def stamp(hours_ago: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(NOW - hours_ago * 3600))


class TestMorningSummary(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "chip"
        pop = Population(self.root)
        base = G.load(FOUNDER)                                   # bass and arp layers: bass and melody parts
        for i in range(1, 31):
            g = {**base, "id": f"c{i:05d}"}
            status = "rejected" if i % 10 == 0 else "living" if i > 14 else "archived"
            pop.record(g, ["c00000"], [], {"total": 0.5, "descriptors": {"lufs": -18, "centroid": 700 + 40 * i,
                                                                         "density": 6, "silence": 0.2}}, status)
            pop.lineage[g["id"]]["born"] = NOW - (40 - i) * 3600   # c00001-c00015 more than 24 h ago
            if status == "living":
                pop.add_living(g)
        for _ in range(3):                                       # three presses on one organism: one vote
            pop.add_fitness("c00020", "vote", 1.0, by="user", why="clip page")
            pop.lineage["c00020"]["fitness"][-1]["t"] = NOW - 3600
        pop.add_fitness("c00021", "vote", -1.0, by="claude", why="review")
        pop.lineage["c00021"]["fitness"][-1]["t"] = NOW - 7200
        pop.add_fitness("c00003", "vote", 1.0, by="user")         # two days ago: not today's
        pop.lineage["c00003"]["fitness"][-1]["t"] = NOW - 50 * 3600
        pop.state["taste"] = {"votes": 17, "loo_accuracy": 0.63, "summary": "from 17 votes: the votes favour a steady pulse"}
        pop.save()
        pop.RECENT = 5
        pop.fossilise()                                          # the summary must read the fossils too
        self.log = self.tmp / "overnight.log"
        self.log.write_text("\n".join([
            f"{stamp(30)} check: births {{}}; {{}}; 77.0 °C",                     # yesterday: not counted
            f"{stamp(20)} check: births {{}}; {{}}; 51.5 °C",
            f"{stamp(12)} pause: 80.4 °C (pause at 80, resume at 70)",
            f"{stamp(11)} resume: 69.8 °C (pause at 80, resume at 70)",
            f"{stamp(6)} end: " + json.dumps({"peak_c": 81.2, "crashed": "the breeder stopped"}),
            f"{stamp(5)} start: forever, 2 helpers at duty 0.5",
            f"{stamp(4)} STOP: only 3.9 GB free on this disk",
            f"{stamp(2)} check: births {{}}; {{}}; 48.0 °C"]) + "\n")
        self.conf = defaults()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def text(self):
        with mock.patch.object(R, "load", lambda: self.conf):
            return R.report(self.root, self.log, NOW)

    def test_a_living_organism_with_no_pre_listen_does_not_make_a_fifth_niche(self):
        before = self.text().splitlines()[2]
        pop = Population(self.root)
        g = {**G.load(FOUNDER), "id": "c00099"}
        pop.record(g, ["c00000"], [], {"total": 0.5, "descriptors": {}}, "living")
        pop.add_living(g)
        pop.save()
        self.assertEqual(pop.niche("c00099"), None)                             # living, but no descriptors to place it
        self.assertEqual(self.text().splitlines()[2], before)
        self.assertNotIn("5 of 4", self.text())

    def test_the_last_24_hours_in_a_few_lines(self):
        lines = self.text().splitlines()
        self.assertEqual(lines[0], "15 born, 2 rejected (last 24 h)")             # c00016-c00030; c00020, c00030
        self.assertTrue(lines[1].startswith("living 14: 1 keys · biggest family"), lines[1])
        self.assertTrue(lines[2].startswith("niches "), lines[2])
        self.assertEqual(lines[3], "taste: 2 voted on (1 by you) · model right 63% · 17 in all")
        self.assertEqual(lines[4], "  from 17 votes: the votes favour a steady pulse")
        self.assertEqual(lines[5], "dream desk: http://raspberrypi.local:8770/")
        self.assertEqual(lines[6], "peak 81 °C, 1 heat pause")                     # the run's own peak, from its end line
        self.assertEqual(lines[7], "stopped: crashed, the breeder stopped; only 3.9 GB free on this disk")
        self.assertEqual(len(lines), 8)
        self.assertTrue(all(len(ln) <= 100 for ln in lines), lines)              # a lock screen, not a report

    def test_a_quiet_day(self):
        self.log.write_text("")
        lines = self.text().splitlines()
        self.assertEqual(lines[-1], "no temperature logged, no pauses")

    def test_it_is_sent_and_kept(self):
        sent = []
        with mock.patch.object(R, "report", lambda: "15 born"), mock.patch.object(R, "DIGEST", self.tmp / "digest.log"), \
                mock.patch("sonic_bin.evo.overnight.notify", lambda topic, text: sent.append((topic, text))), \
                mock.patch.object(R, "load", lambda: {"nursery": {"ntfy_topic": "a-private-topic"}}), \
                mock.patch.object(R, "print", lambda *a: None, create=True):
            R.main([])
        self.assertEqual(sent, [("a-private-topic", "15 born")])
        self.assertIn("15 born", (self.tmp / "digest.log").read_text())


class TestPrivateTopic(unittest.TestCase):
    def test_the_topic_lives_in_config_local_toml(self):
        """The repo is public: the topic is set in config.local.toml (not in git), which wins."""
        from sonic_bin import config as C
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "config.toml").write_text('[nursery]\nntfy_topic = ""\nworkers = 2\n')
            (tmp / "config.local.toml").write_text('[nursery]\nntfy_topic = "a-private-topic"\n')
            cfg = C.load(tmp / "config.toml", tmp / "config.local.toml")
            self.assertEqual((cfg["nursery"]["ntfy_topic"], cfg["nursery"]["workers"]), ("a-private-topic", 2))
            self.assertEqual(C.load(tmp / "config.toml")["nursery"]["ntfy_topic"], "")   # another file: not this machine's
            self.assertIn("config.local.toml", (C.ROOT / ".gitignore").read_text().splitlines())
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
