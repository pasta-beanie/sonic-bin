"""Votes as weather, the dry run (evo/nutrients.py): deposits, the family's share, decay, the three
sources kept apart, the visitors' cap, dormancy and waking, and the report (tools/nutrients_dry.py)
reading a population without changing a byte of it."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from sonic_bin.evo import nutrients as N

DAY = N.DAY_S
T0 = 1_800_000_000.0


def vote(t, by, value):
    return {"t": t, "kind": "vote", "value": value, "by": by}


def tree():
    """f (a founder) -> a -> b -> c, and d, a's other child; x, a stranger. All born at T0."""
    H = {g: {"parents": p, "born": T0, "generation": i, "fitness": [{"t": T0, "kind": "prelisten", "value": 0.8}]}
         for i, (g, p) in enumerate([("f", []), ("a", ["f"]), ("b", ["a"]), ("c", ["b"]), ("d", ["a"]), ("x", [])])}
    return H


R = N.Rules()


class TestField(unittest.TestCase):
    def test_a_newborn_has_its_ration_and_it_halves(self):
        H = tree()
        F = N.field_at(H, T0, R)
        self.assertEqual(F["x"]["total"], R.ration)
        F = N.field_at(H, T0 + R.half_life_d * DAY, R)
        self.assertAlmostEqual(F["x"]["total"], R.ration / 2)
        self.assertNotIn("x", N.field_at(H, T0 - 1, R))             # not born yet

    def test_a_like_feeds_the_organism_and_its_family_less_with_each_step(self):
        H = tree()
        H["b"]["fitness"].append(vote(T0, "user", 1.0))
        F = N.field_at(H, T0, R)
        self.assertAlmostEqual(F["b"]["user"], 1.0)
        self.assertAlmostEqual(F["a"]["user"], R.kin)               # its parent
        self.assertAlmostEqual(F["c"]["user"], R.kin)               # its child
        self.assertAlmostEqual(F["d"]["user"], R.kin ** 2)          # its sibling: two steps
        self.assertAlmostEqual(F["f"]["user"], R.kin ** 2)
        self.assertEqual(F["x"]["user"], 0.0)                       # no relation
        near = N.Rules(reach=1)
        self.assertEqual(N.field_at(H, T0, near)["d"]["user"], 0.0)

    def test_a_dislike_takes_food_and_reaches_relatives_at_half(self):
        H = tree()
        H["b"]["fitness"].append(vote(T0, "user", -1.0))
        F = N.field_at(H, T0, R)
        self.assertAlmostEqual(F["b"]["total"], 0.0)                # 1 ration - 1: never under 0
        self.assertAlmostEqual(F["a"]["user"], -R.kin * R.dislike_spread)

    def test_old_votes_fade_and_later_ones_do_not_count_yet(self):
        H = tree()
        H["b"]["fitness"].append(vote(T0 + DAY, "user", 1.0))
        self.assertEqual(N.field_at(H, T0, R)["b"]["user"], 0.0)
        self.assertAlmostEqual(N.field_at(H, T0 + DAY + 2 * R.half_life_d * DAY, R)["b"]["user"], 0.25)

    def test_the_three_voters_are_kept_apart_and_visitors_are_capped(self):
        H = tree()
        H["b"]["fitness"] += [vote(T0, "user", 1.0), vote(T0, "claude", 1.0)] + [vote(T0, "visitor", 1.0)] * 10
        F = N.field_at(H, T0, R)["b"]
        self.assertAlmostEqual(F["user"], R.weights["user"])
        self.assertAlmostEqual(F["claude"], R.weights["claude"])
        self.assertAlmostEqual(F["visitor"], 10 * R.weights["visitor"])     # the data keeps what they gave
        self.assertAlmostEqual(F["total"], R.ration + R.weights["user"] + R.weights["claude"] + R.visitor_cap)
        H["x"]["fitness"].append({"t": T0, "kind": "vote", "value": 1.0})   # an old record with no voter: Ben's
        self.assertEqual(N.votes(H)[-1][2] if N.votes(H)[-1][1] == "x" else "user", "user")
        self.assertAlmostEqual(N.field_at(H, T0, R)["x"]["user"], 1.0)

    def test_chance_and_dormancy_and_waking(self):
        self.assertEqual(N.chance(0.0, R), 0.5)
        self.assertEqual(N.chance(R.ration, R), 1.0)
        self.assertEqual(N.chance(10.0, R), 2.0)
        H = tree()
        late = T0 + 7 * DAY                                         # a week nobody voted: 0.2 of a ration left
        F = N.field_at(H, late, R)
        sleep, _ = N.dormancy(F, ["a", "b", "x"], [], R)
        self.assertEqual(sleep, ["a", "b", "x"])
        H["b"]["fitness"].append(vote(late, "user", 1.0))           # then one of the family is liked
        F = N.field_at(H, late, R)
        sleep, wake = N.dormancy(F, ["x"], ["a", "b"], R)
        self.assertEqual(wake, ["a", "b"])                          # dormant relatives wake
        self.assertEqual(sleep, ["x"])                              # the stranger sleeps on

    def test_rules_from_config(self):
        from sonic_bin.config import load
        r = N.Rules.from_config(load()["nutrients"])
        self.assertEqual(r, N.Rules())                              # config.toml carries the proposals as written here
        r = N.Rules.from_config({"mode": "off", "weights": {"claude": 0.0}, "half_life_d": 5})
        self.assertEqual((r.weights["claude"], r.weights["user"], r.half_life_d), (0.0, 1.0, 5))


class TestDryRun(unittest.TestCase):
    def test_the_report_reads_a_population_and_changes_nothing(self):
        from sonic_bin.tools import nutrients_dry as D
        H = tree()
        for g in H:
            H[g]["status"] = "living"
        H["b"]["fitness"].append(vote(T0 + 100, "user", 1.0))
        H["x"]["fitness"].append(vote(T0 + 200, "visitor", -1.0))
        H["x"]["roots"] = ["dream_x"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lineage.json").write_text(json.dumps(H))
            (root / "state.json").write_text(json.dumps({"counter": 6, "living": list(H), "bookmarks": [], "playing": None,
                                                         "votes": {"b": 1}, "unhealthy": [], "births": 6, "rejected": 0}))
            before = {p.name: hashlib.sha1(p.read_bytes()).hexdigest() for p in root.glob("*.json")}
            info = D.report(days_ahead=2, busy=5, root=root, now=T0 + DAY)
            after = {p.name: hashlib.sha1(p.read_bytes()).hexdigest() for p in root.glob("*.json")}
        self.assertEqual(before, after)
        self.assertEqual(info["votes"], {"user": 1, "visitor": 1, "claude": 0})
        self.assertEqual(info["rows"][0]["id"], "b")                # the liked one holds the most
        self.assertEqual({r["line"] for r in info["rows"]}, {"the first founders' family", "dream_x"})
        text = D.words(info)
        self.assertIn("Nothing here has happened", text)
        self.assertNotIn("—", text)

    def test_the_voted_count_is_members_not_votes(self):
        """Two votes on one member and one on another read as 2 of 6 members, not 3."""
        from sonic_bin.tools import nutrients_dry as D
        H = tree()
        for g in H:
            H[g]["status"] = "living"
        H["b"]["fitness"].append(vote(T0 + 100, "user", 1.0))
        H["c"]["fitness"].append(vote(T0 + 150, "user", 1.0))
        H["c"]["fitness"].append(vote(T0 + 200, "user", -1.0))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lineage.json").write_text(json.dumps(H))
            (root / "state.json").write_text(json.dumps({"counter": 6, "living": list(H), "bookmarks": [], "playing": None,
                                                         "votes": {"b": 1}, "unhealthy": [], "births": 6, "rejected": 0}))
            info = D.report(days_ahead=2, busy=5, root=root, now=T0 + DAY)
        self.assertIn("Ben voted on 2 of its 6 living members directly", D.words(info))


def population(tmp, living=("f", "a", "b", "c", "d", "x"), pop_max=6):
    """The tree as a real population folder (a genome file each), all living."""
    from sonic_bin.evo.population import Population
    pop = Population(Path(tmp), pop_max)
    H = tree()
    for g in H:
        H[g]["status"] = "living" if g in living else "archived"
        (pop.living_dir if g in living else pop.archive_dir).joinpath(f"{g}.toml").write_text(f'id = "{g}"\n')
    pop.lineage = H
    pop.state["living"] = list(living)
    pop.parts = lambda gid: {"pad"}                 # everyone plays one part: PART_KEEP holds 3 back
    pop.niche = lambda gid, genome=None: "n"
    pop.founder_roots = lambda gid: {"f"}
    pop.shared_fitness = lambda gid, among=None: 0.8
    pop.save()
    return pop


class TestLive(unittest.TestCase):
    """mode = "on": the breeder's weather step on a real population folder."""

    def test_off_is_the_default_and_on_is_a_choice(self):
        from sonic_bin import config
        self.assertEqual(config.DEFAULTS["nutrients"]["mode"], "off")
        self.assertEqual(config.CHOICES[("nutrients", "mode")], ("off", "on"))

    def test_without_the_field_selection_and_the_pick_are_as_before(self):
        from sonic_bin.evo.view import likelier
        with tempfile.TemporaryDirectory() as tmp:
            pop = population(tmp)
            self.assertEqual(pop.chance("b"), 1.0)
            before = pop.selection("b")
            pop.state["nutrients"] = {"chance": {"b": 2.0}}
            self.assertAlmostEqual(pop.selection("b"), 2 * before)
            self.assertAlmostEqual(pop.selection("a"), before)               # not in it (born since): x1
            st = {"votes": {}}
            even = likelier(["a", "b"], pop.lineage, st)
            self.assertAlmostEqual(even[0], even[1])
            fed = likelier(["a", "b"], pop.lineage, {**st, "nutrients": {"chance": {"b": 2.0, "a": 0.5}}})
            self.assertAlmostEqual(fed[1] / fed[0], 4.0, places=3)           # x2 against x0.5

    def test_the_starved_sleep_the_fed_wake_and_nothing_is_deleted(self):
        with tempfile.TemporaryDirectory() as tmp:
            pop = population(tmp)
            files = lambda: sorted(p.name for p in Path(tmp).rglob("*.toml"))
            every = files()
            late = T0 + 7 * DAY                                              # a week nobody voted
            slept, woke = N.weather(pop, R, protect={"f"}, now=late)
            self.assertEqual((len(slept), woke), (3, []))                    # 6 hungry: the part keeps its last 3
            self.assertNotIn("f", slept)                                     # never the protected
            self.assertEqual(len(pop.state["living"]), 3)
            self.assertEqual(sorted(pop.state["dormant"]), sorted(slept))
            self.assertEqual(files(), every)                                 # every genome still on disk
            self.assertTrue(all((pop.archive_dir / f"{g}.toml").exists() for g in slept))
            self.assertEqual({pop.lineage[g]["status"] for g in slept}, {"dormant"})
            self.assertTrue(set(slept) <= pop.in_play())                     # their entries stay: they may wake
            self.assertEqual(set(pop.state["nutrients"]["chance"]), set(pop.state["living"]))
            self.assertTrue(all(0.5 <= c < 1.0 for c in pop.state["nutrients"]["chance"].values()))
            on_disk = json.loads(pop.state_path.read_text())
            self.assertEqual(on_disk["dormant"], pop.state["dormant"])       # saved
            g = slept[0]
            pop.add_fitness(g, "vote", 1.0, by="user")                       # Ben likes a sleeper (a radio four still plays it)
            pop.lineage[g]["fitness"][-1]["t"] = late
            slept2, woke2 = N.weather(pop, R, protect={"f"}, now=late + 60)
            self.assertIn(g, woke2)                                          # it wakes, and its family is fed
            self.assertIn(g, pop.state["living"])
            self.assertTrue((pop.living_dir / f"{g}.toml").exists())
            self.assertEqual(pop.lineage[g]["status"], "living")
            self.assertNotIn(g, pop.state["dormant"])
            self.assertGreater(pop.state["nutrients"]["chance"][g], 1.0)
            self.assertLessEqual(len(pop.state["living"]), pop.pop_max)
            self.assertEqual(files(), every)

    def test_a_woken_one_takes_a_place_when_the_population_is_full(self):
        with tempfile.TemporaryDirectory() as tmp:
            pop = population(tmp, living=("f", "a", "b", "c", "d"), pop_max=5)
            pop.state["dormant"] = ["x"]
            pop.lineage["x"]["status"] = "dormant"
            pop.add_fitness("x", "vote", 1.0, by="user")
            pop.lineage["x"]["fitness"][-1]["t"] = T0
            slept, woke = N.weather(pop, R, protect=set(), now=T0)
            self.assertEqual(woke, ["x"])
            self.assertIn("x", pop.state["living"])
            self.assertEqual(len(pop.state["living"]), 5)                    # one of the others made room (archived)

    def test_a_famine_never_empties_the_house(self):
        with tempfile.TemporaryDirectory() as tmp:
            pop = population(tmp, pop_max=10)                                # 6 living, all starved; half of 10 stay awake
            slept, _ = N.weather(pop, R, protect=set(), now=T0 + 7 * DAY)
            self.assertEqual((len(slept), len(pop.state["living"])), (1, 5))

    def test_at_most_a_population_of_sleepers(self):
        with tempfile.TemporaryDirectory() as tmp:
            pop = population(tmp, living=("f", "a", "b", "c", "d", "x"), pop_max=1)
            pop.cull = lambda protect: None
            N.weather(pop, R, protect=set(), now=T0 + 7 * DAY)               # 3 would sleep; room for 1
            self.assertEqual(len(pop.state["dormant"]), 1)
            self.assertEqual(sum(L["status"] == "archived" for L in pop.lineage.values()), 2)

    def test_switched_off_the_sleepers_wake_and_the_lean_is_gone(self):
        with tempfile.TemporaryDirectory() as tmp:
            pop = population(tmp)
            self.assertEqual(N.clear(pop), [])                               # never on: nothing to do
            before = pop.state_path.read_bytes()
            N.clear(pop)
            self.assertEqual(pop.state_path.read_bytes(), before)            # and nothing written
            slept, _ = N.weather(pop, R, protect={"f"}, now=T0 + 7 * DAY)
            woke = N.clear(pop, protect={"f"})
            self.assertEqual(sorted(woke), sorted(slept))
            self.assertNotIn("nutrients", pop.state)
            self.assertNotIn("dormant", pop.state)
            self.assertEqual(len(pop.state["living"]), 6)
            self.assertEqual(pop.chance("a"), 1.0)

    def test_a_sleeper_kicked_out_leaves_the_sleepers(self):
        with tempfile.TemporaryDirectory() as tmp:
            pop = population(tmp)
            pop.sleep("x")
            pop.archive("x")
            self.assertEqual(pop.state["dormant"], [])
            self.assertEqual(pop.lineage["x"]["status"], "archived")


if __name__ == "__main__":
    unittest.main()
