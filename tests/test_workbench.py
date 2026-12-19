"""The Organism Workbench (sonic_bin/tools/workbench.py, /workbench on the habitat page): it lists the
current population, shows every gene as a slider with its permanent range, keeps edits inside those
limits, renders the edited copy through the normal chain and mastering, and never writes anything to
the population."""
import hashlib
import http.client
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scipy.io import wavfile

from sonic_bin.evo.genome import SCHEMA
from sonic_bin.evo.population import EVO
from sonic_bin.tools import workbench as W
from sonic_bin.web import bridge as B

FOUNDERS = ("nebula", "lumen", "moss")


def snapshot(root: Path) -> dict:
    """Every file under root, by its content."""
    return {str(p.relative_to(root)): hashlib.sha1(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


class TestWorkbench(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        (cls.tmp / "genomes").mkdir()
        for gid in FOUNDERS:
            shutil.copy(EVO / "founders" / f"{gid}.toml", cls.tmp / "genomes" / f"{gid}.toml")
        (cls.tmp / "state.json").write_text(json.dumps({"living": list(FOUNDERS), "votes": {}, "unhealthy": []}))
        (cls.tmp / "lineage.json").write_text("{}")
        cls.home = mock.patch("sonic_bin.evo.view.home", return_value=cls.tmp)
        cls.home.start()

    @classmethod
    def tearDownClass(cls):
        cls.home.stop()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_it_lists_the_living(self):
        self.assertEqual([o["id"] for o in W.organisms()], list(FOUNDERS))

    def test_every_gene_is_a_labelled_slider_with_its_permanent_range(self):
        d = W.genes("nebula")
        names = {(s["section"], s["gene"]) for s in d["genes"]}
        self.assertEqual(names, {(sec, g) for sec in SCHEMA for g in SCHEMA[sec]})
        for s in d["genes"]:
            self.assertTrue(s["label"] and s["label"] != s["gene"], s)
            if s["kind"] == "num":
                spec = SCHEMA[s["section"]][s["gene"]]
                if spec[0] in ("f", "i", "pair", "band"):
                    self.assertEqual((s["min"], s["max"]), (spec[1], spec[2]))
                self.assertLessEqual(s["min"], s["value"])
                self.assertLessEqual(s["value"], s["max"])
            else:
                self.assertIn(s["value"], s["choices"])

    def test_every_seconds_gene_says_seconds(self):
        seconds = [s for s in W.genes("nebula")["genes"] if s["gene"].endswith("_s")]
        self.assertEqual(len(seconds), 12)            # ten seconds genes; the two pairs are two sliders each
        self.assertEqual({s["unit"] for s in seconds}, {"s"})

    def test_an_edit_is_kept_inside_the_limits_on_a_copy(self):
        before = snapshot(self.tmp)
        g, repairs = W.edited("nebula", {"pad": {"bright": 5.0}, "drone": {"level": 0.1}, "nope": {"x": 1}})
        self.assertEqual(g["pad"]["bright"], 1.0)
        self.assertEqual(g["drone"]["level"], 0.1)
        self.assertEqual(g["id"], "nebula_wb")
        self.assertTrue(any("pad.bright" in r for r in repairs))
        self.assertEqual(W.genes("nebula")["id"], "nebula")
        self.assertEqual(snapshot(self.tmp), before)

    def test_an_unknown_organism_is_refused(self):
        with self.assertRaises(KeyError):
            W.genes("no_such")


class TestWorkbenchPage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TestWorkbench.setUpClass.__func__(cls)

    @classmethod
    def tearDownClass(cls):
        TestWorkbench.tearDownClass.__func__(cls)

    def setUp(self):
        self.b = B.WebBridge({"port": 0})
        self.b.start()

    def tearDown(self):
        self.b.stop()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.b.port, timeout=120)
        c.request(method, path, body=body, headers={"Host": f"127.0.0.1:{self.b.port}", **(headers or {})})
        r = c.getresponse()
        data = r.read()
        hdrs = dict(r.getheaders())
        c.close()
        return r.status, data, hdrs

    def test_the_workbench_page_and_its_data_are_served(self):
        status, page, _ = self.req("GET", "/workbench")
        self.assertEqual(status, 200)
        self.assertIn(b"Render 10s", page)
        status, body, _ = self.req("GET", "/workbench/organisms")
        self.assertEqual([o["id"] for o in json.loads(body)["organisms"]], list(FOUNDERS))
        status, body, _ = self.req("GET", "/workbench/genes?id=lumen")
        self.assertEqual(json.loads(body)["id"], "lumen")
        self.assertEqual(self.req("GET", "/workbench/genes?id=nope")[0], 404)

    def test_a_render_needs_the_page_and_writes_nothing(self):
        body = json.dumps({"id": "moss", "edits": {"drone": {"octave": 1}}, "seconds": 2, "warm": 1}).encode()
        self.assertEqual(self.req("POST", "/workbench/render", body)[0], 403)
        before = snapshot(self.tmp)
        status, wav, hdrs = self.req("POST", "/workbench/render", body, {"X-Sonicbin": "1", "Content-Type": "application/json"})
        self.assertEqual(status, 200, wav[:300])
        self.assertEqual(hdrs["Content-Type"], "audio/wav")
        sr, x = wavfile.read(io.BytesIO(wav))
        self.assertEqual((sr, x.shape[1]), (48000, 2))
        self.assertAlmostEqual(len(x) / sr, 2.0, delta=0.05)
        rep = json.loads(hdrs["X-Workbench-Report"])
        self.assertLessEqual(rep["true_peak_db"], -1.0)
        self.assertEqual(snapshot(self.tmp), before)


if __name__ == "__main__":
    unittest.main()
