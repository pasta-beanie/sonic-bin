"""Claude's review loop: the outer loop of the experiment.

  python -m sonic_bin.evo.review                    what happened since the last review, plus Ears
                                                    listens of the best and worst living organisms
  python -m sonic_bin.evo.review judge ID +1 "why"  record a verdict (+1 / -1) on an organism

A verdict is a vote, labelled `by: claude`, so the taste model learns from it exactly as
from the user's + / - keys. Verdicts go through the population's inbox: the breeder (the only
writer of the population) picks them up within a second, or at its next start.
Reports are kept in reviews/ under the population folder (config.population_root).
"""
from __future__ import annotations

import json
import sys
import time

import numpy as np

from ..config import population_root
from .population import Population, history
from .mailbox import INBOX, InboxBox, drop_in, take_inbox  # noqa: F401  (the breeder's mailbox, sonic_bin/evo/mailbox.py)
from .mailbox import line as inbox_line, message as _message  # noqa: F401


# --- verdicts -----------------------------------------------------------------------------
def judge(gid: str, value: int, why: str = "", root=None):
    InboxBox(population_root() if root is None else root).vote(gid, int(np.sign(value)), "claude", why)


def to_inbox(root, m: tuple) -> None:
    InboxBox(root).send(m)


# --- the report ---------------------------------------------------------------------------
def _pre(L):
    pre = [f for f in L.get("fitness", []) if f["kind"] == "prelisten"]
    return pre[-1] if pre else {}


def report(root=None, listen: int = 2, seconds: float = 60.0) -> str:
    root = population_root() if root is None else root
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
        fit = f"Offspring fitness: median {np.median(tot):.2f}"
        if len(tot) >= 2:                                 # halves need two births (one leaves the second empty)
            half = len(tot) // 2
            fit += f" (first half {np.median(tot[:half]):.2f}, second half {np.median(tot[half:]):.2f})"
        lines.append(fit + (f"; sound median {np.median(snd):.2f}." if snd else "."))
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
    from ..ears import session
    from . import audition
    return session.save(audition.capture(pop.genome(gid), seconds), f"review_{gid}")


def _one_breath(folder) -> str:
    try:
        t = (folder / "summary.md").read_text().split("## In one breath", 1)[1].strip().split("\n\n")[0]
        return " ".join(t.split())
    except (OSError, IndexError):
        return ""


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "judge":
        if len(argv) < 3 or argv[2] not in ("+1", "-1", "1"):
            print('usage: python -m sonic_bin.evo.review judge ID +1|-1 "why"')
            return 1
        value = int(argv[2])
        judge(argv[1], value, " ".join(argv[3:]))
        print(f"verdict on {argv[1]}: {value:+d} (the breeder picks it up)")
        return 0
    print(report(listen=int(argv[0]) if argv else 2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
