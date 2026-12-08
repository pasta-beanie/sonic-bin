"""The Pi link: the one way the Mac reaches the Pi (GLOSSARY: Pi link).

  link()                      the Pi of config.toml [nursery] (host, path, root), over ssh
  PiLink.local(folder, mac)   a stand-in Pi in a local folder: the same commands, run on this machine
                              (tests; touch folder/.unreachable and it fails as a Pi that can't be reached)

A PiLink knows where things are on the Pi (repo: the sonic-bin checkout, pop: the nursery's
population) and on the Mac (local: the Mac's copy of that population), and does four things:

  run(cmd, data)              a shell command on the Pi; data goes to its stdin
  put(dest, name, data)       a file into a folder on the Pi, whole: written under a temporary name
                              and moved into place, so nothing on the Pi ever reads half of one
  python(script)              a Python script run in the Pi's repo, with its .venv; its output
  pull(names, local)          rsync the population's files and folders named to the Mac, each moved
                              into place only when all have arrived (--delay-updates)

Each raises Failed when the Pi can't be reached or says no, with the Pi's last line. What a
population's files are called is the population's (evo/population.py) and the mailbox's
(evo/mailbox.py), not this module's.
"""
from __future__ import annotations

import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

from ..config import population_root, section

SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5"]
TIMEOUT_S = 300

# The stand-in's ssh: the "Pi" is this machine. A flag file makes it fail as an unreachable Pi
# (before running) or as a lost answer (after running).
_HERE = """#!/bin/sh
[ -e "{down}" ] && {{ echo "ssh: connect to host pi port 22: No route to host" >&2; exit 255; }}
while [ $# -gt 0 ]; do case "$1" in -o|-p|-l) shift 2;; -*) shift;; *) break;; esac; done
shift
sh -c "$*"; rc=$?
[ -e "{lost}" ] && {{ echo "Connection reset by peer" >&2; exit 255; }}
exit $rc
"""


class Failed(Exception):
    pass


def q(p: str) -> str:
    """A path for the Pi's shell, quoted; a leading ~ still means the Pi user's home."""
    return '"$HOME"/' + shlex.quote(p[2:]) if p.startswith("~/") else shlex.quote(p)


def _last(b: bytes) -> str:
    lines = b.decode(errors="replace").strip().splitlines()
    return lines[-1] if lines else "no answer"


@dataclass
class PiLink:
    host: str
    repo: str                      # the sonic-bin checkout on the Pi (may start with ~/)
    root: str                      # the population, inside repo (evo/styles/ambient)
    local: Path                    # the Mac's copy of that population
    ssh: list = field(default_factory=lambda: list(SSH))

    @property
    def pop(self) -> str:
        return f"{self.repo.rstrip('/')}/{self.root.strip('/')}"

    @classmethod
    def local_pi(cls, folder, mac=None, root: str = "evo/styles/ambient") -> "PiLink":
        """A stand-in Pi: folder/sonic-bin is its repo; mac (default folder/mac) the Mac's copy."""
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        here = folder / ".ssh-here"
        here.write_text(_HERE.format(down=folder / ".unreachable", lost=folder / ".answer-lost"))
        here.chmod(0o755)
        repo = folder / "sonic-bin"
        (repo / root).mkdir(parents=True, exist_ok=True)
        return cls("pi", str(repo), root, Path(mac) if mac else folder / "mac", [str(here)])

    # --- the four things ---------------------------------------------------------------------
    def _call(self, args, data=b""):
        try:
            # close_fds=False lets macOS start ssh/rsync with posix_spawn, not a fork of this whole process,
            # which holds Python's lock and made the audio block at a swap late (7 Dec); our files are not
            # inherited anyway (Python opens them non-inheritable)
            return subprocess.run(args, input=data, capture_output=True, timeout=TIMEOUT_S, close_fds=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise Failed(str(e)) from None

    def run(self, cmd: str, data: bytes = b"", check: bool = True):
        """The command on the Pi. Failed if the Pi wasn't reached; with check, also if it said no."""
        r = self._call([*self.ssh, self.host, cmd], data)
        if r.returncode == 255 or (check and r.returncode != 0):    # 255: ssh's own failure
            raise Failed(_last(r.stderr))
        return r

    def put(self, dest: str, name: str, data: bytes) -> str:
        """data as dest/name on the Pi, whole (a temporary name in dest, then mv). Returns its path."""
        if "/" in name or name.startswith("."):
            raise ValueError(f"not a file name: {name!r}")
        self.run(f'mkdir -p {q(dest)} && cd {q(dest)} && t=$(mktemp .sending-XXXXXX) && cat > "$t" '
                 f'&& chmod 644 "$t" && mv "$t" {shlex.quote(name)}', data)
        return f"{dest.rstrip('/')}/{name}"

    def python(self, script: str) -> bytes:
        """The script's output, run in the Pi's repo with its .venv."""
        return self.run(f"cd {q(self.repo)} && .venv/bin/python -", script.encode()).stdout

    def pull(self, names: list, local: Path | None = None) -> None:
        """The population's files and folders named (folders end in /) to the Mac, nothing else."""
        local = Path(local or self.local)
        rules = []
        for k in names:
            rules += [f"--include=/{k}"] + ([f"--include=/{k}**"] if k.endswith("/") else [])
        local.mkdir(parents=True, exist_ok=True)
        r = self._call(["rsync", "-a", "--delay-updates", "-e", " ".join(self.ssh), *rules, "--exclude=*",
                        f"{self.host}:{self.pop}/", f"{local}/"])
        if r.returncode != 0:
            raise Failed(_last(r.stderr))


def link() -> PiLink:
    """The Pi of config.toml [nursery]."""
    N = section("nursery")
    return PiLink(N["host"], N["path"].rstrip("/"), N["root"].strip("/"), population_root())


if __name__ == "__main__":
    print(__doc__)
    sys.exit(0)
