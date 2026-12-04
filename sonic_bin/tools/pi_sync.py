"""The Mac's side of the Pi nursery (docs/plan-pi-nursery.md, block 5): the Pi breeds, the Mac plays.

  python -m sonic_bin.tools.pi_sync pull [--all]   copy the Pi's population to the Mac (--all: archive/ too)
  python -m sonic_bin.tools.pi_sync push           send the Mac's votes and reports to the Pi's breeder
  python -m sonic_bin.tools.pi_sync status         is the nursery running, how warm, births since the last pull

Where: config.toml [nursery] (host, path, root). If the Pi can't be reached, each command says
so in one line and changes nothing: sonic-bin keeps playing the last copy.

pull copies genomes/, bookmarks/, founders/, fossils/, state.json, lineage.json and taste.md, never
snapshots/. rsync writes every file under a temporary name and moves them all into place at the
end (--delay-updates), so a sonic-bin that's playing never reads half a file. Nothing on the Mac
is deleted.

push renames outbox.jsonl to outbox.sending, then writes it on the Pi as one new file,
inbox-<hash>.jsonl, moved into place whole, so the breeder never reads half of it. The sending
file goes only once that succeeded; after a failure its lines wait for the next push. The name is
the content's hash, so a push repeated after a lost answer replaces its own file, not a second copy.
"""
from __future__ import annotations

import hashlib
import json
import shlex
import subprocess
import sys

from ..config import ROOT, load

SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5"]
TIMEOUT_S = 300
PULL = ["genomes/", "bookmarks/", "founders/", "fossils/", "state.json", "lineage.json", "taste.md"]
OUTBOX, SENDING = "outbox.jsonl", "outbox.sending"
SEP = "==sonic-bin=="


class Failed(Exception):
    pass


def _where():
    """(host, the repo on the Pi, the population on the Pi, the population on the Mac)"""
    N = load()["nursery"]
    path = N["path"].rstrip("/")
    return N["host"], path, f"{path}/{N['root'].strip('/')}", ROOT / N["root"]


def _q(p: str) -> str:
    """A path for the Pi's shell, quoted; a leading ~ still means the Pi user's home."""
    return '"$HOME"/' + shlex.quote(p[2:]) if p.startswith("~/") else shlex.quote(p)


def _last(b: bytes) -> str:
    lines = b.decode(errors="replace").strip().splitlines()
    return lines[-1] if lines else "no answer"


def _run(args, data=b""):
    try:
        return subprocess.run(args, input=data, capture_output=True, timeout=TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Failed(str(e)) from None


def _ssh(host, cmd, data=b""):
    r = _run([*SSH, host, cmd], data)
    if r.returncode == 255:                               # ssh's own failure: the Pi wasn't reached
        raise Failed(_last(r.stderr))
    return r


def _births(folder) -> int | None:
    try:
        return int(json.loads((folder / "state.json").read_text())["births"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def pull(everything: bool = False) -> str:
    host, _, pop, local = _where()
    rules = []
    for k in PULL + (["archive/"] if everything else []):
        rules += [f"--include=/{k}"] + ([f"--include=/{k}**"] if k.endswith("/") else [])
    local.mkdir(parents=True, exist_ok=True)
    before = _births(local)
    r = _run(["rsync", "-a", "--delay-updates", "-e", " ".join(SSH), *rules, "--exclude=*",
              f"{host}:{pop}/", f"{local}/"])
    if r.returncode != 0:
        raise Failed(_last(r.stderr))
    after = _births(local)
    st = json.loads((local / "state.json").read_text())
    new = "" if before is None or after is None else f"{after - before} births since the last pull, "
    return f"pulled from the Pi: {new}{len(st.get('living', []))} living."


def _send(host, pop, sending) -> int:
    data = sending.read_bytes()
    n = len(data.splitlines())
    if n:
        name = f"inbox-{hashlib.sha1(data).hexdigest()[:12]}.jsonl"
        r = _ssh(host, f'cd {_q(pop)} && t=$(mktemp .inbox-XXXXXX) && cat > "$t" && mv "$t" {name}', data)
        if r.returncode != 0:
            raise Failed(_last(r.stderr))
    sending.unlink()
    return n


def push() -> str:
    host, _, pop, local = _where()
    out, sending = local / OUTBOX, local / SENDING
    sent = 0
    try:
        for _ in range(2):              # what a failed push left first, then what's new since
            if not sending.exists():
                if not out.exists():
                    break
                out.rename(sending)     # sonic-bin's next lines start a fresh outbox meanwhile
            sent += _send(host, pop, sending)
    except Failed as e:
        kept = len(sending.read_bytes().splitlines())
        raise Failed(f"{e}. {kept} message(s) kept for the next push") from None
    return f"sent {sent} message(s) to the Pi." if sent else "nothing to send."


def status() -> str:
    host, path, pop, local = _where()
    cmd = (f"systemctl --user is-active sonic-nursery 2>/dev/null; echo {SEP}; "
           f"cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null; echo {SEP}; "
           f"cat {_q(pop)}/state.json 2>/dev/null; echo {SEP}; "
           f"tail -n 1 {_q(path)}/logs/overnight.log 2>/dev/null")
    r = _ssh(host, cmd)
    parts = (r.stdout.decode(errors="replace").split(SEP + "\n") + ["", "", "", ""])[:4]
    active, temp, state, log = (p.strip() for p in parts)
    try:
        temp = f", {int(temp) / 1000:.0f} °C"
    except ValueError:
        temp = ""
    try:
        theirs = int(json.loads(state)["births"])
        mine = _births(local)
        births = f"{theirs} births on the Pi" + ("" if mine is None else f", {theirs - mine} since the last pull")
    except (ValueError, KeyError, TypeError):
        births = "no population found on the Pi"
    log = log[:157] + "..." if len(log) > 160 else log
    return f"nursery: {active or 'unknown'}{temp}. {births}.\nlast log line: {log or '(none)'}"


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    cmd = argv[0] if argv else ""
    if cmd not in ("pull", "push", "status"):
        print(__doc__)
        return 2
    try:
        msg = pull("--all" in argv) if cmd == "pull" else push() if cmd == "push" else status()
    except Failed as e:
        print(f"{cmd} failed: {e}. Nothing is lost; sonic-bin keeps playing what it has.")
        return 1
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
