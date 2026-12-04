"""Claude's review loop: the outer loop of the experiment.

  python -m sonic_bin.evo.review                    what happened since the last review, plus Ears
                                                    listens of the best and worst living organisms
  python -m sonic_bin.evo.review judge ID +1 "why"  record a verdict (+1 / -1) on an organism

A verdict is a vote, labelled `by: claude`, so the taste model learns from it exactly as
from the user's + / - keys. Verdicts go through evo/inbox.jsonl: the breeder (the only
writer of the population) picks them up within a second, or at its next start.
Reports are kept in evo/reviews/.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import uuid

import numpy as np

from .population import EVO, Population, history

INBOX = "inbox.jsonl"
COUNTED_KEEP = 200          # the newest message ids the breeder remembers as counted (state.json "counted")


# --- verdicts -----------------------------------------------------------------------------
def judge(gid: str, value: int, why: str = "", root=EVO):
    to_inbox(root, ("vote", gid, int(np.sign(value)), "claude", why))


# --- the inbox: the breeder's messages as lines, for a breeder that isn't this process's -----
# One JSON line per message, {"op", "id", ...}: the same five the live session puts on the
# breeder's queue. A line without "op" is a vote (the first format). Unknown ops are skipped.
# Each line carries its own message id ("mid"), made once, when the message is: a line sent again
# (a push retried after a lost answer) has the same mid, and the breeder counts it only once.
def inbox_line(m: tuple) -> str:
    op, gid = m[0], m[1]
    d = {"op": op, "id": gid, "t": time.time(), "mid": uuid.uuid4().hex[:12]}
    if op == "vote":
        d.update(value=int(m[2]), by=m[3] if len(m) > 3 else "user", why=m[4] if len(m) > 4 else "")
    elif op == "live":
        d["metrics"] = m[2]
    elif op == "unhealthy":
        d["why"] = m[2]
    elif op not in ("bookmark", "playing"):
        raise ValueError(f"not a breeder message: {op!r}")
    return json.dumps(d, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))


def to_inbox(root, m: tuple) -> None:
    drop_in(root, [inbox_line(m)])


def drop_in(root, lines: list) -> None:
    """Hand the breeder lines as one whole file, inbox-<hash>.jsonl: written under a temporary
    name, then moved. An append to inbox.jsonl could land in a file the breeder (another process)
    is taking at that moment, and be lost."""
    if not lines:
        return
    data = ("\n".join(lines) + "\n").encode()
    now = time.time_ns()                          # in the name too: Linux file times are coarse (ms)
    tmp = root / f".inbox-{os.getpid()}-{now}.part"
    tmp.write_bytes(data)
    tmp.replace(root / f"inbox-{now:020d}-{hashlib.sha1(data).hexdigest()[:12]}.jsonl")


def _message(d: dict) -> tuple | None:
    op, gid = d.get("op", "vote"), d["id"]
    if op == "vote":
        return ("vote", gid, d["value"], d.get("by", "claude"), d.get("why", ""))
    if op == "live":
        return ("live", gid, d["metrics"])
    if op == "unhealthy":
        return ("unhealthy", gid, d.get("why", ""))
    if op in ("bookmark", "playing"):
        return (op, gid)
    return None


def _age(p) -> tuple:
    try:
        return p.stat().st_mtime_ns, p.name
    except OSError:
        return 0, p.name


def take_inbox(root, counted: list | None = None) -> list:
    """For the breeder: claim and return the pending lines as breeder messages: inbox.jsonl, and
    the inbox-*.jsonl files the Mac's pushes leave (each arrives whole, so read and remove).
    counted: the breeder's list of message ids already counted (state.json "counted"). A line
    whose mid is in it is left out, and each new mid joins it (the newest COUNTED_KEEP are kept),
    so a message sent twice counts once. Lines without a mid (the older format) always count."""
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
            m = _message(d)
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


# --- the report ---------------------------------------------------------------------------
def _pre(L):
    pre = [f for f in L.get("fitness", []) if f["kind"] == "prelisten"]
    return pre[-1] if pre else {}


def report(root=EVO, listen: int = 2, seconds: float = 60.0) -> str:
    pop = Population(root)
    lin, st = history(root), pop.state                 # the fossils too: births since the last review
    rs_path = root / "reviews" / "last.json"
    since = json.loads(rs_path.read_text())["t"] if rs_path.exists() else 0.0
    now = time.time()
    born = [(g, L) for g, L in lin.items() if L.get("born", 0) > since and L.get("parents")]
    acc = [g for g, L in born if L["status"] != "rejected"]
    tot = [_pre(L).get("value", 0.0) for g, L in born]
    snd = [_pre(L).get("components", {}).get("sound") for g, L in born]
    snd = [x for x in snd if x is not None]
    lines = [f"# Review {time.strftime('%Y-%m-%d %H:%M')}", ""]
    span = "since the start" if not since else f"since {time.strftime('%Y-%m-%d %H:%M', time.localtime(since))}"
    lines.append(f"**{len(born)} offspring {span}**, {len(acc)} accepted, {len(born) - len(acc)} rejected. "
                 f"Highest generation: {max((L.get('generation', 0) for L in lin.values()), default=0)}. "
                 f"Votes so far: {sum(1 for L in lin.values() for f in L['fitness'] if f['kind'] == 'vote')}.")
    if tot:
        half = len(tot) // 2 or 1
        lines.append(f"Offspring fitness: median {np.median(tot):.2f} (first half {np.median(tot[:half]):.2f}, "
                     f"second half {np.median(tot[half:]):.2f})"
                     + (f"; sound median {np.median(snd):.2f}." if snd else "."))
    lines += ["", "## Living, best first", "",
              "| id | gen | fitness | sound | form | LUFS | centroid Hz | onsets/s | silence | made of |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    living = sorted(st["living"], key=lambda g: -pop.fitness(g))
    for g in living:
        L = lin[g]
        p = _pre(L)
        c, d = p.get("components", {}), p.get("descriptors", {})
        made = L.get("describe", "").split("; ", 1)[-1][:60]
        lines.append(f"| {g} | {L.get('generation', 0)} | {pop.fitness(g):.2f} | {c.get('sound', float('nan')):.2f} | "
                     f"{c.get('form', float('nan')):.2f} | {d.get('lufs') or float('nan'):.0f} | "
                     f"{d.get('centroid') or float('nan'):.0f} | {d.get('density') or float('nan'):.1f} | "
                     f"{d.get('silence') or 0:.0%} | {made} |")
    if listen and living:
        lines += ["", "## Ears listens (look at the images before judging)", ""]
        picks = living[:listen] + [g for g in living[-1:] if g not in living[:listen]]
        for g in picks:
            out = _listen(pop, g, seconds)
            breath = _one_breath(out)
            lines.append(f"- **{g}** ({'best' if g in living[:listen] else 'worst'}): {breath} -> `{out}`")
    text = "\n".join(lines) + "\n"
    (root / "reviews").mkdir(exist_ok=True)
    (root / "reviews" / f"{time.strftime('%Y%m%d-%H%M%S')}.md").write_text(text)
    rs_path.write_text(json.dumps({"t": now}))
    return text


def _listen(pop, gid, seconds):
    from ..config import defaults
    from ..ears import capture, session
    from ..engine.piece import PieceInstance
    from .organism import build_module
    inst = PieceInstance(build_module(pop.genome(gid)), None, 48000, defaults()["safety"])
    return session.save(capture.from_offline(inst, seconds), f"review_{gid}")


def _one_breath(folder) -> str:
    try:
        t = (folder / "summary.md").read_text().split("## In one breath", 1)[1].strip().split("\n\n")[0]
        return " ".join(t.split())
    except (OSError, IndexError):
        return ""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "judge":
        if len(argv) < 3:
            print('usage: python -m sonic_bin.evo.review judge ID +1|-1 "why"')
            return 1
        judge(argv[1], int(argv[2]), " ".join(argv[3:]))
        print(f"verdict on {argv[1]}: {argv[2]} (the breeder picks it up)")
        return 0
    print(report(listen=int(argv[0]) if argv else 2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
