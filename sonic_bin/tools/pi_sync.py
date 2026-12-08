"""The Mac's side of the Pi nursery (docs/plan-pi-nursery.md, block 5): the Pi breeds, the Mac plays.

  python -m sonic_bin.tools.pi_sync pull [--all]   copy the Pi's population to the Mac (--all: archive/ too)
  python -m sonic_bin.tools.pi_sync push           send the Mac's votes and reports to the Pi's breeder
  python -m sonic_bin.tools.pi_sync status         is the nursery running, how warm, births since the last pull

Where: config.toml [nursery] (host, path, root), reached through the Pi link (tools/pi_link.py). If
the Pi can't be reached, each command says so in one line and changes nothing: sonic-bin keeps
playing the last copy.

pull copies what a copy of a population holds (evo/population.COPY; --all: COPY_ALL), never
snapshots/. rsync writes every file under a temporary name and moves them all into place at the
end (--delay-updates), so a sonic-bin that's playing never reads half a file. Nothing on the Mac
is deleted.

push renames outbox.jsonl to outbox.sending, then puts it on the Pi as one new inbox file
(evo/mailbox.inbox_name), moved into place whole, so the breeder never reads half of it. The sending
file goes only once that succeeded; after a failure its lines wait for the next push. The name is
the content's hash, so a push repeated after a lost answer replaces its own file, not a second copy.

While a set plays, the four organisms on the Mac go to the Pi as mac-playing.json in its population
folder (tell_playing): at each change and every HEARTBEAT_S, and {"open": false} at the end. Only the
Nursery page reads it; the breeder never does, and pull never brings it back.

Each round also sends the steward's diary's newest lines (nodes/diary.for_radio) as steward-diary.json
in the same folder, whole and replaced each time (one small file, never a growing one), when they
changed. Only the public radio reads it (evo/radio.diary_lines); pull never brings it back.
"""
from __future__ import annotations

import json
import logging
import sys
import threading
import time

from . import pi_link
from .pi_link import Failed, q
from ..evo.mailbox import OUTBOX, inbox_name
from ..evo.population import COPY, COPY_ALL

log = logging.getLogger("sonic-bin")

SENDING = "outbox.sending"
SEP = "==sonic-bin=="
WARN_S = 30 * 60                # the page warns when the Pi hasn't been reached for this long
HEARTBEAT_S = 300.0             # the four are sent again this often, so the page knows the set still plays
MAC_PLAYING = "mac-playing.json"
STEWARD_DIARY = "steward-diary.json"
TELL_AFTER_S = 2.0           # a change of the four is told this long after it (half a bar: not on the bar line)
SOON_S = 30.0                   # after a vote the next sync comes this soon (votes given together travel together)


def _births(folder) -> int | None:
    try:
        return int(json.loads((folder / "state.json").read_text())["births"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def pull(everything: bool = False) -> str:
    pi = pi_link.link()
    before = _births(pi.local)
    pi.pull(COPY_ALL if everything else COPY)
    after = _births(pi.local)
    try:
        st = json.loads((pi.local / "state.json").read_text())
    except (OSError, ValueError):
        raise Failed(f"the pull brought no readable state.json into {pi.local}") from None
    new = "" if before is None or after is None else f"{after - before} births since the last pull, "
    return f"pulled from the Pi: {new}{len(st.get('living', []))} living."


def _send(pi, sending) -> int:
    data = sending.read_bytes()
    n = len(data.splitlines())
    if n:
        pi.put(pi.pop, inbox_name(data), data)
    sending.unlink()
    return n


def push() -> str:
    pi = pi_link.link()
    out, sending = pi.local / OUTBOX, pi.local / SENDING
    sent = 0
    try:
        for _ in range(2):              # what a failed push left first, then what's new since
            if not sending.exists():
                if not out.exists():
                    break
                out.rename(sending)     # sonic-bin's next lines start a fresh outbox meanwhile
            sent += _send(pi, sending)
    except Failed as e:
        kept = len(sending.read_bytes().splitlines())
        raise Failed(f"{e}. {kept} message(s) kept for the next push") from None
    return f"sent {sent} message(s) to the Pi." if sent else "nothing to send."


def tell_playing(four: dict, open_: bool = True) -> None:
    """Write which organism plays each part on the Mac to the Pi, whole (a temporary name, then mv)."""
    pi = pi_link.link()
    data = json.dumps({"t": time.time(), "open": bool(open_), "four": four if open_ else {}}).encode()
    pi.put(pi.pop, MAC_PLAYING, data)


def tell_diary(path=None) -> dict:
    """Write the steward's diary's newest lines to the Pi, whole, for the radio's footer."""
    from ..nodes.diary import for_radio
    d = for_radio(path)
    pi = pi_link.link()
    pi.put(pi.pop, STEWARD_DIARY, json.dumps(d).encode())
    return d


def status() -> str:
    pi = pi_link.link()
    cmd = (f"systemctl --user is-active sonic-nursery 2>/dev/null; echo {SEP}; "
           f"cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null; echo {SEP}; "
           f"cat {q(pi.pop)}/state.json 2>/dev/null; echo {SEP}; "
           f"tail -n 1 {q(pi.repo)}/logs/overnight.log 2>/dev/null")
    r = pi.run(cmd, check=False)
    parts = (r.stdout.decode(errors="replace").split(SEP + "\n") + ["", "", "", ""])[:4]
    active, temp, state, log = (p.strip() for p in parts)
    try:
        temp = f", {int(temp) / 1000:.0f} °C"
    except ValueError:
        temp = ""
    try:
        theirs = int(json.loads(state)["births"])
        mine = _births(pi.local)
        births = f"{theirs} births on the Pi" + ("" if mine is None else f", {theirs - mine} since the last pull")
    except (ValueError, KeyError, TypeError):
        births = "no population found on the Pi"
    log = log[:157] + "..." if len(log) > 160 else log
    return f"nursery: {active or 'unknown'}{temp}. {births}.\nlast log line: {log or '(none)'}"


class Syncer:
    """sonic-bin's side while the Pi breeds (block 6): push and pull at once, then every every_s
    (SOON_S after a vote) in a thread of its own (never the audio thread), and push once more at
    the end. Push comes first, so the pull brings back what the Pi has counted."""

    def __init__(self, every_s: float = 600.0):
        self.every_s = float(every_s)
        self.started = time.time()
        self.last_pull = None                   # when a pull last worked
        self.sent, self.counted = set(), set()  # this session's votes (message ids); those the Pi has counted
        self._stop, self._soon = threading.Event(), threading.Event()
        self._thread = threading.Thread(target=self._run, name="sonic-bin-pi-sync", daemon=True)
        self.four, self._told = None, None      # the four on the Mac now; the last four the Pi has
        self._four_changed = threading.Event()
        self._teller = threading.Thread(target=self._tell, name="sonic-bin-pi-four", daemon=True)
        self.diary_path, self._diary_told = None, None   # the steward's diary; the lines the Pi has

    def start(self):
        self._thread.start()
        self._teller.start()

    def playing(self, four: dict):
        """The four organisms on the Mac (part -> id): cheap, called often; the Pi hears of changes."""
        if four != self.four:
            self.four = dict(four)
            self._four_changed.set()

    def _tell(self):
        """Its own thread, so a slow pull never delays it: each change at once, else every HEARTBEAT_S."""
        while not self._stop.is_set():
            self._four_changed.wait(HEARTBEAT_S)
            self._four_changed.clear()
            self._stop.wait(TELL_AFTER_S)            # off the bar line, where the swap's audio work is
            if self._stop.is_set() or not self.four:
                continue
            four = self.four
            try:
                tell_playing(four)
                self._told = four
            except Failed as e:
                log.warning("pi sync: the four didn't reach the Pi: %s", e)
                self._stop.wait(SOON_S)          # try again soon, not at once
                self._four_changed.set()

    def _run(self):
        while not self._stop.is_set():
            try:
                self.once()
            except Exception:                   # a surprise must not end the syncing for the rest of the set
                log.exception("pi sync: this round failed; trying again at the next one")
            if self._soon.wait(self.every_s) and not self._stop.is_set():
                self._stop.wait(SOON_S)         # a vote: sync soon, with any others given meanwhile
            self._soon.clear()

    def voted(self, mid: str):
        """A vote went into the outbox: count it in the page's line, and sync soon."""
        self.sent.add(mid)
        self._soon.set()

    def tally(self):
        """Which of this session's votes the pulled state.json lists as counted."""
        try:
            listed = json.loads((pi_link.link().local / "state.json").read_text()).get("counted", [])
        except (OSError, ValueError, AttributeError):
            return
        self.counted |= self.sent & set(listed)

    def once(self):
        self._push()
        self._diary()
        try:
            log.info("pi sync: %s", pull())
            self.last_pull = time.time()
            self.tally()
        except Failed as e:
            log.warning("pi sync: pull failed: %s (playing the last copy)", e)
        if self.sent - self.counted:
            self._soon.set()                    # not confirmed yet (a pull just after a push comes before the
                                                # breeder has counted): look again in SOON_S

    def _diary(self):
        """The diary's newest lines to the Pi, when they changed since the last time it heard."""
        try:
            from ..nodes.diary import for_radio
            lines = for_radio(self.diary_path)["lines"]
            if lines and lines != self._diary_told:
                self._diary_told = tell_diary(self.diary_path)["lines"]
        except Failed as e:
            log.warning("pi sync: the steward's diary didn't reach the Pi: %s", e)

    def _push(self):
        try:
            log.info("pi sync: %s", push())
        except Failed as e:
            log.warning("pi sync: push failed: %s", e)

    def note(self, now: float | None = None) -> tuple:
        """(what the page says, whether it is a warning)"""
        now = time.time() if now is None else now
        since = self.last_pull or self.started
        if now - since >= WARN_S:
            return f"breeder: Pi, not reached for {int((now - since) // 60)} min (playing the last copy)", True
        if self.last_pull is None:
            return "breeder: Pi, first pull ...", False
        votes = ""
        if self.sent:
            n, waiting = len(self.counted), len(self.sent - self.counted)
            votes = f" · {n} vote{'' if n == 1 else 's'} counted" + (f", {waiting} waiting" if waiting else "")
        return f"breeder: Pi, last pull {time.strftime('%H:%M', time.localtime(self.last_pull))}{votes}", False

    def finish(self, timeout: float = 10.0):
        """sonic-bin is closing: let a pull or push under way end, then push what's waiting, all
        within `timeout` (what isn't sent waits in outbox.sending for next time)."""
        t0 = time.time()
        self._stop.set()
        self._soon.set()
        self._four_changed.set()
        if self._thread.is_alive():
            self._thread.join(timeout)
        if self._thread.is_alive():
            return
        def last_words():
            self._push()
            if self._told is not None:
                try:
                    tell_playing({}, open_=False)        # the set has ended: the page stops highlighting
                except Failed as e:
                    log.warning("pi sync: couldn't tell the Pi the set ended: %s", e)
        last = threading.Thread(target=last_words, daemon=True)
        last.start()
        last.join(max(0.0, timeout - (time.time() - t0)))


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
