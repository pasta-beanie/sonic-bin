"""The fossil record (docs/plan-pi-nursery.md, block 5b): lineage.json keeps what's in play, the rest
is written once to fossils/<month>.jsonl, organisms carry their founder lines, a late vote brings a
fossil back, and breeding carries on across splits."""
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

from sonic_bin.config import ROOT
from sonic_bin.evo import breeder as B
from sonic_bin.evo import genome as G
from sonic_bin.evo.breeder import _handle, accept_child, make_child
from sonic_bin.evo.population import Population, history

REAL = ROOT / "evo"                                   # evolve mode's record: 4,470 entries on 4 December
FOUNDER = ROOT / "evo" / "founders" / "moss.toml"


def old_walk(lineage: dict, gid: str) -> set:
    """The founder lines as found before block 5b: by walking every ancestor."""
    seen, stack, roots = set(), [gid], set()
    while stack:
        g = stack.pop()
        if g in seen:
            continue
        seen.add(g)
        ps = lineage.get(g, {}).get("parents", [])
        if not ps:
            roots.add(g)
        stack += ps
    return roots


def fossil_ids(root: Path) -> list:
    return [json.loads(ln)["id"] for p in sorted((root / "fossils").glob("*.jsonl")) for ln in p.read_text().splitlines()]


class TestSplitTheRealRecord(unittest.TestCase):
    def setUp(self):
        if not (REAL / "lineage.json").exists():
            self.skipTest("evolve mode's record isn't here (it isn't in git; the Mac has it)")
        self.tmp = Path(tempfile.mkdtemp())
        for name in ("lineage.json", "state.json"):
            shutil.copy2(REAL / name, self.tmp / name)
        self.before = json.loads((self.tmp / "lineage.json").read_text())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_each_entry_lands_in_one_file_and_history_has_them_all(self):
        pop = Population(self.tmp)
        moved = pop.fossilise()
        kept = json.loads((self.tmp / "lineage.json").read_text())
        gone = fossil_ids(self.tmp)
        self.assertEqual(moved, len(gone))
        self.assertGreater(moved, 3000)                                    # most of the dead leave ...
        self.assertLess(len(kept), 800)                                    # ... the record in play stays small
        self.assertEqual(set(kept) & set(gone), set())                     # in one file only
        self.assertEqual(set(kept) | set(gone), set(self.before))          # and none lost
        st = pop.state
        for gid in set(st["living"]) | set(st["bookmarks"]) | set(st["votes"]):
            if gid in self.before:
                self.assertIn(gid, kept)                                   # what's in play stays
        everything = history(self.tmp)
        self.assertEqual(set(everything), set(self.before))
        for gid, L in self.before.items():                                 # unchanged but for the founder lines
            self.assertEqual({k: v for k, v in everything[gid].items() if k != "roots"}, L)

    def test_stored_founder_lines_equal_the_old_ancestor_walk(self):
        pop = Population(self.tmp)
        pop.fossilise()
        everything = history(self.tmp)
        for gid in self.before:
            self.assertEqual(set(everything[gid]["roots"]), old_walk(self.before, gid), gid)

    def test_a_crash_between_the_two_writes_loses_nothing(self):
        pop = Population(self.tmp)
        with mock.patch.object(Population, "save", side_effect=OSError("power cut")):
            with self.assertRaises(OSError):
                pop.fossilise()                                            # fossils written, record not
        self.assertEqual(len(json.loads((self.tmp / "lineage.json").read_text())), len(self.before))
        self.assertEqual(set(history(self.tmp)), set(self.before))         # in both files, counted once
        Population(self.tmp).fossilise()                                   # the next split finishes the job
        self.assertEqual(set(history(self.tmp)), set(self.before))


class TestATornFossilLine(unittest.TestCase):
    def test_the_next_fossil_is_not_glued_to_a_cut_off_line(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        pop = Population(tmp)
        for i in range(1, 4):
            pop.lineage[f"g{i:05d}"] = {"parents": ["p"], "roots": [f"g{i:05d}"], "mutations": [], "generation": 0,
                                        "born": 1000.0 + i, "status": "archived", "describe": "x",
                                        "fitness": [{"t": 1.0, "kind": "prelisten", "value": 0.5}]}
        pop.save()
        (tmp / "fossils").mkdir()
        (tmp / "fossils" / f"{time.strftime('%Y-%m')}.jsonl").write_text('{"id": "g00000", "parents": ["p"], "fitn')
        with mock.patch.object(Population, "RECENT", 0):
            self.assertEqual(pop.fossilise(), 3)
        self.assertEqual(set(history(tmp)), {"g00001", "g00002", "g00003"})


class TestFossilsComeBack(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        pop = Population(self.tmp)
        g = {**G.load(FOUNDER), "id": "c00000"}
        pop.record(g, [], ["founder"], {"total": 0.5}, "living")
        pop.lineage["c00000"]["born"] = 1000.0                              # founders come first
        for i in range(1, 260):                                            # 259 offspring, all but 4 dead
            pop.record({**g, "id": f"c{i:05d}"}, ["c00000"], [], {"total": 0.4}, "archived")
            pop.lineage[f"c{i:05d}"]["born"] = 1000.0 + i
            G.save({**g, "id": f"c{i:05d}"}, pop.archive_dir / f"c{i:05d}.toml")
        pop.state["living"] = ["c00256", "c00257", "c00258", "c00259"]
        pop.save()
        self.moved = pop.fossilise()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_the_oldest_dead_are_fossils(self):
        pop = Population(self.tmp)
        self.assertEqual(self.moved, 59)                                   # 260 minus the founder and the newest 200
        self.assertNotIn("c00001", pop.lineage)
        self.assertIn("c00060", pop.lineage)
        self.assertEqual(pop.founder_roots("c00259"), {"c00000"})

    def test_a_late_vote_brings_a_fossil_back_and_counts(self):
        pop = Population(self.tmp)
        _handle(pop, ("vote", "c00007", 1, "user", "a clip rated days later"))
        pop = Population(self.tmp)
        self.assertIn(("vote", 1.0), [(f["kind"], f["value"]) for f in pop.lineage["c00007"]["fitness"]])
        self.assertEqual(pop.state["votes"]["c00007"], 1)
        pop.fossilise()
        self.assertIn("c00007", Population(self.tmp).lineage)               # voted: in play from now on
        self.assertEqual(history(self.tmp)["c00007"]["fitness"][-1]["why"], "a clip rated days later")

    def test_a_bookmark_or_live_report_brings_a_fossil_back(self):
        pop = Population(self.tmp)
        _handle(pop, ("bookmark", "c00003"))
        _handle(pop, ("live", "c00004", {"score": 0.7, "healthy": True}))
        pop = Population(self.tmp)
        self.assertTrue(pop.lineage["c00003"]["bookmarked"])
        self.assertTrue((self.tmp / "bookmarks" / "c00003.toml").exists())
        self.assertEqual(pop.lineage["c00004"]["fitness"][-1]["kind"], "live")


class TestBreedingAcrossSplits(unittest.TestCase):
    def test_ids_generations_and_founder_lines_carry_on(self):
        tmp = Path(tempfile.mkdtemp())
        try:
            pop = Population(tmp)
            rng = np.random.default_rng(1)
            base = G.load(FOUNDER)
            for i, fid in enumerate(("f1", "f2", "f3")):                   # three founder lines
                g = {**base, "id": fid}
                pop.record(g, [], ["founder"], {"total": 0.5}, "living")
                pop.add_living(g)
            pop.save()
            c = {**B.DEFAULTS, "population": 16, "crossover": 0.35, "tournament": 3}

            def listened(child):
                d = {"lufs": float(rng.uniform(-30, -12)), "centroid": float(rng.uniform(200, 4000)),
                     "density": float(rng.uniform(1, 12)), "silence": float(rng.uniform(0, 0.8))}
                return {"total": float(rng.uniform(0.35, 0.9)), "gate": 1, "components": {}, "descriptors": d}

            for n in range(1, 401):
                child, parents, notes = make_child(pop, rng, c)
                accept_child(pop, child, parents, notes, listened(child), c, set())
                if n % B.FOSSIL_EVERY == 0:
                    pop.fossilise()
                    self.assertLessEqual(len(pop.lineage), 3 + 16 + pop.RECENT)
            pop = Population(tmp)                                          # as the next start reads it
            everything = history(tmp)
            self.assertEqual(sorted(everything), sorted(["f1", "f2", "f3"] + [f"g{i:05d}" for i in range(1, 401)]))
            for gid, L in everything.items():
                if L["parents"]:
                    self.assertEqual(L["generation"], 1 + max(everything[p]["generation"] for p in L["parents"]))
                self.assertEqual(set(L["roots"]), old_walk(everything, gid), gid)
            self.assertEqual(pop.next_id(), "g00401")
            self.assertEqual(sum(pop.family_counts().values()) >= 16, True)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


class TestNewestFossilMonths(unittest.TestCase):
    def test_history_can_read_only_the_newest_months_and_nutrients_record_uses_that(self):
        from sonic_bin.evo import nutrients as N
        tmp = Path(tempfile.mkdtemp())
        try:
            (tmp / "fossils").mkdir()
            for month, gid in (("2026-10", "old1"), ("2026-11", "mid1"), ("2026-12", "new1")):
                (tmp / "fossils" / f"{month}.jsonl").write_text(json.dumps({"id": gid, "parents": []}) + "\n")
            (tmp / "lineage.json").write_text(json.dumps({"new2": {"parents": []}}))
            self.assertEqual(set(history(tmp, 1)), {"new1", "new2"})
            self.assertEqual(set(N.record(tmp)), {"mid1", "new1", "new2"})        # MONTHS = 2
            self.assertEqual(set(history(tmp)), {"old1", "mid1", "new1", "new2"})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
