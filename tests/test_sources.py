"""The pad's new sound sources (7 Dec day session): the voices (dsp/sources.py) and their genes
(evo/sources.py): old genomes unchanged, block-size independence, a bounded ring-out, no aliasing,
mutation inside its ranges, crossover carrying the source with the pad, save and reload."""
import copy
import tempfile
import unittest
from pathlib import Path

import numpy as np

from sonic_bin.dsp.sources import TOP_HZ, FMTone, ResonatorTone
from sonic_bin.evo import genome as G
from sonic_bin.evo import sources as S
from sonic_bin.evo.operators import crossover, mutate

SR = 48000


def base(gid="t1"):
    g = {"id": gid}
    return G.validate(g)[0]


def play(v, n, block):
    out = np.zeros((n, 2))
    for t0 in range(0, n, block):
        m = min(block, n - t0)
        v.render_stereo(out[t0:t0 + m], t0, m, 1.0, None, None)
    return out


class TestVoices(unittest.TestCase):
    def test_same_at_any_block_size(self):
        for cls, k in ((FMTone, {"ratio": 1.41, "index": 0.8, "bloom": 0.5}), (ResonatorTone, {"ring_s": 2.0, "air": 0.3})):
            a = play(cls(0, None, 1, 1, 330.0, SR, 0.3, attack=SR // 4, rng=np.random.default_rng(1), **k), SR * 2, 512)
            b = play(cls(0, None, 1, 1, 330.0, SR, 0.3, attack=SR // 4, rng=np.random.default_rng(1), **k), SR * 2, 333)
            self.assertLess(np.abs(a - b).max(), 1e-9, cls.__name__)
            self.assertTrue(np.isfinite(a).all())

    def test_resonator_rings_out_and_ends(self):
        v = ResonatorTone(0, None, 1, 1, 220.0, SR, 0.3, attack=SR // 10, ring_s=2.0, air=0.0, rng=np.random.default_rng(2))
        v.release(SR * 2, SR // 2)                     # noise off over 0.5 s from 2 s; then it rings for 2 s
        self.assertEqual(v.length, SR * 2 + SR // 2 + 2 * SR)
        x = play(v, v.length, 512)
        rms = lambda a: float(np.sqrt((a ** 2).mean()))
        held, tail = rms(x[SR:2 * SR]), rms(x[-SR // 4:])
        self.assertLess(tail, held * 0.1)              # the tail has died down
        self.assertGreater(rms(x[int(2.6 * SR):int(2.9 * SR)]), held * 0.02)   # but it does ring after the noise stops
        self.assertLess(np.abs(x[-1]).max(), 1e-3)

    def test_fm_sidebands_stay_under_the_top(self):
        hz = 1800.0
        v = FMTone(0, None, 1, 1, hz, SR, 0.3, attack=1, ratio=3.0, index=2.5, bloom=1.0, bright=1.0,
                   rng=np.random.default_rng(3))
        x = play(v, SR, 512).mean(axis=1)
        S_ = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2
        f = np.fft.rfftfreq(len(x), 1 / SR)
        self.assertLess(S_[f > TOP_HZ + 2 * hz * 3].sum() / S_.sum(), 1e-3)
        self.assertEqual(v.imax, 0.0)                  # this high a note gets no modulation at all


class TestGenes(unittest.TestCase):
    def test_old_genome_unchanged(self):
        g = base()
        self.assertNotIn("source", g)
        self.assertEqual(G.validate(g)[0], g)
        self.assertEqual(G.validate({**g, "source": {"family": "wash"}})[0], g)   # a plain wash: dropped

    def test_validate_clamps_and_drops_foreign_genes(self):
        g, rep = G.validate({**base(), "source": {"family": "fm", "ratio": 99, "ring_s": 3.0}})
        self.assertEqual(g["source"]["ratio"], 4.0)
        self.assertNotIn("ring_s", g["source"])
        self.assertTrue(any("ring_s" in r for r in rep))
        with self.assertRaises(G.GenomeError):
            G.validate({**base(), "source": {"family": "theremin"}})

    def test_plain_population_mutates_as_before(self):
        g = base()
        a = [mutate(g, np.random.default_rng(s))[0] for s in range(30)]
        self.assertTrue(all("source" not in x for x in a))

    def test_mutation_stays_in_range_and_family_change_starts_fresh(self):
        g = G.validate({**base(), "source": S.SKETCHES["res_bowed"]})[0]
        rng = np.random.default_rng(4)
        fams = set()
        for _ in range(400):
            h = copy.deepcopy(g)
            S.mutate_source(h, rng)
            h = G.validate(h)[0]
            fam = S.family(h)
            fams.add(fam)
            for k, (lo, hi) in S.SCHEMA[fam].items():
                self.assertTrue(lo <= h["source"][k] <= hi)
            self.assertEqual(set(h.get("source", {"family": "wash"})) - {"family"}, set(S.SCHEMA[fam]))
        self.assertEqual(fams, {"resonator", "fm", "wash"})

    def test_crossover_carries_the_source_with_the_pad(self):
        a = G.validate({**base("a"), "source": S.SKETCHES["fm_bloom"]})[0]
        b = G.validate({"id": "b", "pad": {"wave": "triangle", "bright": 0.9}})[0]
        seen = set()
        for s in range(40):
            c = crossover(a, b, np.random.default_rng(s))[0]
            from_a = c["pad"] == a["pad"]
            seen.add(from_a)
            self.assertEqual("source" in c, from_a)
        self.assertEqual(seen, {True, False})

    def test_save_and_reload(self):
        g = G.validate({**base(), "source": S.SKETCHES["res_hollow"]})[0]
        with tempfile.TemporaryDirectory() as d:
            G.save(g, Path(d) / "t1.toml")
            self.assertEqual(G.validate(G.load(Path(d) / "t1.toml"))[0], g)


class TestWorldSwitches(unittest.TestCase):
    def test_defaults_are_off(self):
        from sonic_bin.styles import REGISTRY
        st = REGISTRY["ambient"]
        self.assertIsNone(st.couple)
        self.assertTrue(all(w.voice == "world" for w in st.stretch))

    def test_pad_voice_wash_and_influence(self):
        from sonic_bin.nodes.beds import STRETCH_VOICE, pad_voice
        self.assertEqual(pad_voice(None), STRETCH_VOICE)
        g = G.validate({**base(), "source": S.SKETCHES["fm_pure"]})[0]
        v = pad_voice(g)
        self.assertEqual(v["family"], "fm")
        hash(tuple(sorted(v.items())))                 # usable as a cache key


if __name__ == "__main__":
    unittest.main()
