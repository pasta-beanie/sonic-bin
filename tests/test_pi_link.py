"""The Pi link (tools/pi_link.py): every trip from the Mac to the Pi, tested on its stand-in Pi, a local
folder reached through an ssh that runs commands here (the same shell commands and rsync as the Pi)."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from sonic_bin.config import ROOT
from sonic_bin.tools import pi_link


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.pi = pi_link.PiLink.local_pi(self.tmp / "pihome", self.tmp / "mac")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        patch = mock.patch.object(pi_link, "link", lambda: self.pi)
        patch.start()
        self.addCleanup(patch.stop)

    def unreachable(self):
        (self.tmp / "pihome" / ".unreachable").touch()

    def files(self, folder):
        folder = Path(folder)
        return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file())


class TestLink(Base):
    def test_a_file_arrives_whole_with_no_temporary_left(self):
        path = self.pi.put(self.pi.pop + "/founders", "x.toml", b"id = 'x'\n")
        self.assertEqual(Path(path).read_bytes(), b"id = 'x'\n")
        self.assertEqual(self.files(Path(self.pi.pop) / "founders"), ["x.toml"])

    def test_an_unreachable_pi_says_so_and_puts_nothing(self):
        self.unreachable()
        with self.assertRaises(pi_link.Failed) as e:
            self.pi.put(self.pi.pop, "x.toml", b"x")
        self.assertIn("No route to host", str(e.exception))
        self.assertEqual(self.files(self.pi.pop), [])

    def test_only_a_plain_file_name(self):
        for bad in ("../x", "a/b", ".hidden"):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                self.pi.put(self.pi.pop, bad, b"x")

    def test_a_command_that_fails_on_the_pi_is_a_failure(self):
        with self.assertRaises(pi_link.Failed):
            self.pi.run("echo the Pi said no >&2; exit 3")
        self.assertEqual(self.pi.run("exit 3", check=False).returncode, 3)

    def test_python_runs_in_the_pis_repo_with_its_venv(self):
        os.symlink(ROOT / ".venv", Path(self.pi.repo) / ".venv")
        self.assertEqual(self.pi.python("import os; print(os.getcwd())").decode().strip(),
                         str(Path(self.pi.repo).resolve()))

    def test_pull_brings_only_what_is_named(self):
        pop = Path(self.pi.pop)
        (pop / "genomes").mkdir()
        (pop / "genomes" / "a1.toml").write_text("a1")
        (pop / "state.json").write_text("{}")
        (pop / "secret.txt").write_text("stays on the Pi")
        self.pi.pull(["genomes/", "state.json"])
        self.assertEqual(self.files(self.pi.local), ["genomes/a1.toml", "state.json"])


class TestSends(Base):
    """The sends that went to the Pi with no test before 7 Dec: dream founders, dreams for the desk,
    and the desk's decisions fetched back."""

    def test_dream_founders_reach_the_nurserys_founders(self):
        from sonic_bin.dreaming import founder
        a, b = self.tmp / "dream_1207_a.toml", self.tmp / "dream_1207_b.toml"
        a.write_text("a"), b.write_text("b")
        msg = founder.send([a, b])
        self.assertIn("sent 2 dream founder(s)", msg)
        self.assertEqual(self.files(Path(self.pi.pop) / "founders"), ["dream_1207_a.toml", "dream_1207_b.toml"])

    def test_founders_to_an_unreachable_pi_send_nothing_and_say_so(self):
        from sonic_bin.dreaming import founder
        a = self.tmp / "dream_1207_a.toml"
        a.write_text("a")
        self.unreachable()
        self.assertIn("stopped after 0 of 1", founder.send([a]))

    def test_dreams_reach_the_desks_folder_from_config_each_mp3_before_its_dream(self):
        from sonic_bin.dreaming import desk

        def package(folders, out, stamp=None):
            out.mkdir(parents=True, exist_ok=True)
            js = []
            for i, _ in enumerate(folders, 1):
                (out / f"d12071800_0{i}.mp3").write_bytes(b"ID3")
                (out / f"d12071800_0{i}.json").write_text("{}")
                js.append(out / f"d12071800_0{i}.json")
            return js

        with mock.patch.object(desk, "package", package), \
                mock.patch.object(desk, "page_path", lambda: "renders/elsewhere"):
            msg = desk.send_dreams(["one", "two"])
        self.assertIn("sent 2 dream(s)", msg)
        self.assertEqual(self.files(Path(self.pi.repo) / "renders" / "elsewhere"),
                         ["d12071800_01.json", "d12071800_01.mp3", "d12071800_02.json", "d12071800_02.mp3"])

    def test_the_desks_decisions_come_back_for_the_steering(self):
        from sonic_bin.dreaming import taste
        os.symlink(ROOT / ".venv", Path(self.pi.repo) / ".venv")
        page = Path(self.pi.repo) / "renders" / "dreams-page"
        page.mkdir(parents=True)
        (page / "decided.json").write_text(json.dumps({"d1": {"v": 1, "comment": "lovely"}}))
        (page / "d1.json").write_text(json.dumps({"folder": "ears/dreams/x", "mechanism": "rain",
                                                  "spec": {"kind": "synth"}}))
        kept = self.tmp / "pi-votes.json"
        with mock.patch.object(taste, "PI_VOTES", kept), \
                mock.patch("sonic_bin.dreaming.desk.page_path", lambda: "renders/dreams-page"):
            got = taste._pi_votes()
        self.assertEqual([(x["folder"], x["v"], x["mechanism"], x["comment"]) for x in got],
                         [("ears/dreams/x", 1, "rain", "lovely")])
        self.unreachable()                                   # the Pi gone: the kept copy still steers
        with mock.patch.object(taste, "PI_VOTES", kept):
            self.assertEqual(len(taste._pi_votes()), 1)


if __name__ == "__main__":
    unittest.main()
