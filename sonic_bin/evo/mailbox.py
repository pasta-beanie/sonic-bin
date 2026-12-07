"""The breeder's mailbox: the one way anything but the breeder sends it a message.

The breeder is the only writer of a population. Everyone else (the live session, the radio,
Claude's review and live judge, the Pi sync) tells it things through here:

  vote(gid, value, by, why)   a like (+) or dislike (-)
  live(gid, metrics)          how it did live
  unhealthy(gid, why)         it misbehaved live
  bookmark(gid)               keep it
  playing(gid)                it is playing now
  retire(gid, why)            Ben kicked it out on the habitat page: archive it now (kept, never deleted)
  muted(gid, muted_s, heard_s) Ben muted it on the habitat page for muted_s of the heard_s it played

Three boxes carry them, by where the breeder runs:

  QueueBox(q)      the breeder is this process's child: its queue
  InboxBox(root)   a breeder on this machine, running or not: an inbox-*.jsonl file, handed over
                   whole, which the breeder takes within a second or at its next start
  OutboxBox(root)  the Pi's breeder: outbox.jsonl, which tools/pi_sync.py pushes

Each message is a tuple, (op, id, ...), on the queue; in a file it is one JSON line (line(), and
message() reads it back) with its own message id ("mid"), made once, when the message is: a line
sent twice (a push retried after a lost answer) counts once (take_inbox).
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from pathlib import Path

INBOX = "inbox.jsonl"
OUTBOX = "outbox.jsonl"
COUNTED_KEEP = 200          # the newest message ids the breeder remembers as counted (state.json "counted")
OPS = ("vote", "live", "unhealthy", "bookmark", "playing", "retire", "muted")


# --- the messages ---------------------------------------------------------------------------
def vote(gid: str, value: int, by: str = "user", why: str = "") -> tuple:
    return ("vote", gid, int(value), by, why)


def live(gid: str, metrics: dict) -> tuple:
    return ("live", gid, metrics)


def unhealthy(gid: str, why: str = "") -> tuple:
    return ("unhealthy", gid, why)


def bookmark(gid: str) -> tuple:
    return ("bookmark", gid)


def playing(gid: str) -> tuple:
    return ("playing", gid)


def retire(gid: str, why: str = "") -> tuple:
    return ("retire", gid, why)


def muted(gid: str, muted_s: float, heard_s: float) -> tuple:
    return ("muted", gid, float(muted_s), float(heard_s))


# --- as lines -------------------------------------------------------------------------------
# One JSON line per message, {"op", "id", ...}. A line without "op" is a vote (the first format).
# Unknown ops are skipped.
def line(m: tuple, mid: str | None = None) -> str:
    """A message as an inbox line, with a new message id (or mid: one made earlier, for the same message)."""
    op, gid = m[0], m[1]
    d = {"op": op, "id": gid, "t": time.time(), "mid": mid or uuid.uuid4().hex[:12]}
    if op == "vote":
        d.update(value=int(m[2]), by=m[3] if len(m) > 3 else "user", why=m[4] if len(m) > 4 else "")
    elif op == "live":
        d["metrics"] = m[2]
    elif op in ("unhealthy", "retire"):
        d["why"] = m[2]
    elif op == "muted":
        d.update(muted_s=float(m[2]), heard_s=float(m[3]))
    elif op not in ("bookmark", "playing"):
        raise ValueError(f"not a breeder message: {op!r}")
    return json.dumps(d, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))


def message(d: dict) -> tuple | None:
    """An inbox line (parsed) as the message it carries; None for an unknown op."""
    op, gid = d.get("op", "vote"), d["id"]
    if op == "vote":
        return vote(gid, d["value"], d.get("by", "claude"), d.get("why", ""))
    if op == "live":
        return live(gid, d["metrics"])
    if op == "unhealthy":
        return unhealthy(gid, d.get("why", ""))
    if op == "retire":
        return retire(gid, d.get("why", ""))
    if op == "muted":
        return muted(gid, d["muted_s"], d["heard_s"])
    if op in ("bookmark", "playing"):
        return (op, gid)
    return None


def inbox_name(data: bytes, stamp: int | None = None) -> str:
    """The name of one whole inbox file holding data: inbox-<hash>.jsonl, or inbox-<stamp>-<hash>.jsonl
    (stamp: time.time_ns(), so files made here sort by when). Only the breeder reads these, by
    "inbox-*.jsonl" (take_inbox). Without a stamp the same data always has the same name: a push
    repeated after a lost answer replaces its own file, not a second copy."""
    h = hashlib.sha1(data).hexdigest()[:12]
    return f"inbox-{h}.jsonl" if stamp is None else f"inbox-{stamp:020d}-{h}.jsonl"


def drop_in(root, lines: list) -> None:
    """Hand the breeder lines as one whole file, inbox-<hash>.jsonl: written under a temporary
    name, then moved. An append to inbox.jsonl could land in a file the breeder (another process)
    is taking at that moment, and be lost."""
    if not lines:
        return
    root = Path(root)
    data = ("\n".join(lines) + "\n").encode()
    now = time.time_ns()                          # in the name too: Linux file times are coarse (ms)
    tmp = root / f".inbox-{os.getpid()}-{now}.part"
    tmp.write_bytes(data)
    tmp.replace(root / inbox_name(data, now))


def _age(p) -> tuple:
    try:
        return p.stat().st_mtime_ns, p.name
    except OSError:
        return 0, p.name


def take_inbox(root, counted: list | None = None) -> list:
    """For the breeder: claim and return the pending lines as messages: inbox.jsonl, and the
    inbox-*.jsonl files (each arrives whole, so read and remove). counted: the breeder's list of
    message ids already counted (state.json "counted"). A line whose mid is in it is left out, and
    each new mid joins it (the newest COUNTED_KEEP are kept), so a message sent twice counts once.
    Lines without a mid (the older format) always count."""
    root = Path(root)
    lines = []
    for p in sorted(root.glob("inbox-*.jsonl"), key=_age):
        try:
            lines += p.read_text().splitlines()
            p.unlink()
        except OSError:
            pass
    path = root / INBOX
    claimed = path.with_suffix(".taking")
    try:
        path.rename(claimed)                      # new lines start a fresh inbox meanwhile
        lines += claimed.read_text().splitlines()
        claimed.unlink()
    except OSError:
        pass
    out = []
    for ln in lines:
        try:
            d = json.loads(ln)
            m = message(d)
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if m is None:
            continue
        mid = d.get("mid")
        if counted is not None and mid:
            if mid in counted:
                continue                          # already counted: a resend
            counted.append(mid)
        out.append(m)
    if counted is not None:
        del counted[:-COUNTED_KEEP]
    return out


def waiting(root) -> set:
    """The message ids still in a breeder's inbox here (inbox.jsonl, inbox-*.jsonl, one being taken):
    sent, not yet counted. One that has left it has been taken and counted (take_inbox)."""
    root = Path(root)
    out = set()
    for p in [root / INBOX, root / Path(INBOX).with_suffix(".taking").name, *root.glob("inbox-*.jsonl")]:
        try:
            text = p.read_text()
        except OSError:
            continue
        for ln in text.splitlines():
            try:
                mid = json.loads(ln).get("mid")
            except (ValueError, AttributeError):
                continue
            if mid:
                out.add(mid)
    return out


# --- the boxes ------------------------------------------------------------------------------
class Mailbox:
    """Where one breeder's messages go. send() returns the message id (None on a queue)."""

    def send(self, m: tuple) -> str | None:
        raise NotImplementedError

    def vote(self, gid: str, value: int, by: str = "user", why: str = "") -> str | None:
        return self.send(vote(gid, value, by, why))

    def retire(self, gid: str, why: str = "") -> str | None:
        return self.send(retire(gid, why))


class QueueBox(Mailbox):
    """The breeder is this process's child: straight onto its queue."""

    def __init__(self, q):
        self.q = q

    def send(self, m: tuple) -> None:
        self.q.put(m)
        return None


class InboxBox(Mailbox):
    """A breeder on this machine (running or not): one whole inbox file per send."""

    def __init__(self, root):
        self.root = Path(root)

    def send(self, m: tuple) -> str:
        ln = line(m)
        drop_in(self.root, [ln])
        return json.loads(ln)["mid"]

    def send_lines(self, lines: list) -> None:
        """Several lines made earlier (each with its own mid), in one file."""
        drop_in(self.root, lines)


class OutboxBox(Mailbox):
    """The Pi's breeder: a line in outbox.jsonl, which tools/pi_sync.py pushes. on_vote(mid): told
    of each vote (the syncer counts it and syncs soon)."""

    def __init__(self, root, on_vote=None):
        self.root, self.on_vote = Path(root), on_vote

    def send(self, m: tuple) -> str:
        ln = line(m)
        with open(self.root / OUTBOX, "a") as f:
            f.write(ln + "\n")
        mid = json.loads(ln)["mid"]
        if m[0] == "vote" and self.on_vote is not None:
            self.on_vote(mid)
        return mid
