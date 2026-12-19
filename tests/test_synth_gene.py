"""The synth gene (evo/synth_gene.py): a synth dream's recipe carried, bred and played by an organism."""
import copy
import json
import tempfile
import tomllib
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.evo import genome as G, operators as O, synth_gene as S

SPEC = {"kind": "synth", "seed": 7, "seconds": 6,
        "voices": [{"source": {"type": "impulse", "hardness_ms": 0.1},
                    "body": [{"type": "modes", "hz": 520, "ratios": "bar", "decay_s": 1.5}],
                    "time": {"type": "punctuate", "count": 3}, "pan": [-0.3, 0.3]}],
        "space": {"t60": 0}}


def host(**over):
    return G.validate({"id": "h1", "seed": 4, **over})[0]


def carrier(level=0.3):
    return G.validate(dict(host(), id="c1", synth={"level": level, "spec": copy.deepcopy(SPEC)}))[0]


class Gene(unittest.TestCase):
    def test_a_genome_without_one_is_untouched(self):
        g = host()
        self.assertNotIn("synth", g)
        self.assertEqual(G.validate(g)[0], g)
        self.assertNotIn("synth", G.validate(dict(g, synth=None))[0])

    def test_it_survives_the_genome_file_and_is_checked(self):
        g = carrier()
        self.assertEqual(G.validate(tomllib.loads(G.dumps(g)))[0]["synth"], g["synth"])
        g2, rep = G.validate(dict(g, synth={"level": 2.0, "spec": SPEC}))
        self.assertEqual(g2["synth"]["level"], S.LEVEL[1])
        self.assertTrue(any("synth.level" in r for r in rep))
        bad = copy.deepcopy(SPEC)
        bad["voices"][0]["source"]["type"] = "kazoo"
        for t in ({"level": 0.3, "spec": bad}, {"level": 0.3}, {"level": 0.3, "spec": dict(SPEC, seconds=2)}):
            with self.subTest(t=str(t)[:40]), self.assertRaises(G.GenomeError):
                G.validate(dict(g, synth=t))

    def test_a_dream_alone_is_not_silent(self):
        quiet = {c: {"level": 0.0} for c in G.COMPONENTS}
        G.validate(dict(host(), **quiet, synth={"level": 0.3, "spec": SPEC}))
        with self.assertRaises(G.GenomeError):
            G.validate(dict(host(), **quiet))


class Breeding(unittest.TestCase):
    def test_children_change_the_recipe_and_every_child_is_valid(self):
        rng, g, seen = np.random.default_rng(1), carrier(), []
        for _ in range(40):
            g, notes = O.mutate(g, rng)
            seen += [n for n in notes if n.startswith("synth")]
            self.assertIn("synth", g)
        self.assertGreater(len(seen), 5)
        self.assertNotEqual(g["synth"]["spec"], SPEC)
        self.assertEqual(g["synth"]["spec"]["kind"], "synth")

    def test_a_plain_genome_never_grows_one(self):
        rng, g = np.random.default_rng(2), host()
        for _ in range(40):
            g, _ = O.mutate(g, rng)
            self.assertNotIn("synth", g)

    def test_crossover_carries_it_with_the_texture(self):
        a, b = host(), carrier()
        for s in range(20):
            child, notes = O.crossover(a, b, np.random.default_rng(s))
            took = notes[0].split(":")[1].split(" from ")[0].split(", ")
            self.assertEqual("synth" in child, "texture" in [t.strip() for t in took])


class Sound(unittest.TestCase):
    def test_the_bed_is_levelled_cached_and_at_the_devices_rate(self):
        with tempfile.TemporaryDirectory() as tmp:
            S.CACHE, S._BUFS = Path(tmp), {}
            try:
                a = S.buffer(SPEC, 48000)
                self.assertEqual(a.shape, (6 * 48000, 2))
                self.assertLessEqual(float(np.abs(a).max()), 0.9 + 1e-6)
                self.assertEqual(len(list(Path(tmp).glob("*.npy"))), 1)
                S._BUFS = {}
                np.testing.assert_array_equal(S.buffer(SPEC, 48000), a)          # from the disk cache
                self.assertEqual(S.buffer(SPEC, 44100).shape, (6 * 44100, 2))
            finally:
                S._BUFS = {}

    def test_an_organism_plays_it(self):
        from sonic_bin.evo import audition as A
        plain = A.hear(host(), 8.0, seed=3).audio
        with_bed = A.hear(carrier(0.6), 8.0, seed=3).audio
        self.assertTrue(np.isfinite(with_bed).all())
        self.assertGreater(float(np.abs(with_bed - plain).max()), 0.01)


class Founders(unittest.TestCase):
    def test_a_voted_set_makes_founders_and_a_synth_dream_rides_on_its_host(self):
        from sonic_bin.dreaming import founder
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a", "b"):
                (root / name).mkdir()
                (root / name / "dream.json").write_text(json.dumps(
                    {"temperature": 0.9, "mechanism": "struck", "text": "a struck bar", "spec": SPEC}))
            st = root / "20261207_set"
            st.mkdir()
            (st / "key.json").write_text(json.dumps({"clips": [
                {"clip": "01", "file": "01.wav", "seconds": 6, "folder": str(root / "a")},
                {"clip": "02", "file": "02.wav", "seconds": 6, "folder": str(root / "b")}]}))
            (st / "votes.json").write_text(json.dumps({"01": {"vote": "+", "comment": ""}, "02": {"vote": "−", "comment": ""}}))
            got = founder.from_set(st, root / "founders", host_id="h1", find=lambda gid: host())
            self.assertEqual([p.name for p in got], ["dream_1207_set01.toml"])
            g = G.validate(G.load(got[0]))[0]
            self.assertEqual(g["synth"]["spec"], SPEC)
            self.assertEqual(g["drone"], host()["drone"])
            self.assertEqual(g["family"], "dream")
            other = root / "20261207_later"               # same day, so the same founder names, but other dreams
            other.mkdir()
            (root / "c").mkdir()
            (root / "c" / "dream.json").write_text(json.dumps({"temperature": 0.9, "text": "rain on tin", "spec": SPEC}))
            (other / "key.json").write_text(json.dumps({"clips": [{"clip": "01", "folder": str(root / "c")}]}))
            for votes in ({}, {"01": {"vote": "−", "comment": ""}}):
                (other / "votes.json").write_text(json.dumps(votes))
                founder.from_set(other, root / "founders", host_id="h1", find=lambda gid: host())
                self.assertTrue(got[0].exists(), votes)
            (other / "votes.json").write_text(json.dumps({"01": {"vote": "+", "comment": ""}}))
            for _ in range(2):                            # a + there takes a name of its own, the same one each time
                new = founder.from_set(other, root / "founders", host_id="h1", find=lambda gid: host())
                self.assertEqual([p.name for p in new], ["dream_1207_set01_2.toml"])
            self.assertIn("a struck bar", G.load(got[0])["about"])
            (other / "votes.json").write_text(json.dumps({"01": {"vote": "", "comment": ""}}))     # the + was cleared
            founder.from_set(other, root / "founders", host_id="h1", find=lambda gid: host())
            self.assertEqual([p.name for p in (root / "founders").glob("*.toml")], ["dream_1207_set01.toml"])
            # with the first set's founder gone, the other's is still found under its own name
            (other / "votes.json").write_text(json.dumps({"01": {"vote": "+", "comment": ""}}))
            founder.from_set(other, root / "founders", host_id="h1", find=lambda gid: host())
            got[0].rename(root / "kept")
            (other / "votes.json").write_text(json.dumps({"01": {"vote": "", "comment": ""}}))
            founder.from_set(other, root / "founders", host_id="h1", find=lambda gid: host())
            self.assertEqual(list((root / "founders").glob("*.toml")), [])
            (root / "kept").rename(got[0])
            (root / "founders" / "dream_1207_set01_2.toml.off").unlink()
            (st / "votes.json").write_text(json.dumps({"01": {"vote": "−", "comment": ""}}))
            self.assertEqual(founder.from_set(st, root / "founders", host_id="h1", find=lambda gid: host()), [])
            self.assertEqual([p.name for p in (root / "founders").iterdir()], ["dream_1207_set01.toml.off"])


if __name__ == "__main__":
    unittest.main()
