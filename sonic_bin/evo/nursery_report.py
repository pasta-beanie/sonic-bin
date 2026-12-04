"""The morning summary (docs/plan-pi-nursery.md, block 8): the nursery's last 24 hours in one
message, short enough for a phone's lock screen.

  python -m sonic_bin.evo.nursery_report          send it (ntfy, [nursery] ntfy_topic) and log it
  python -m sonic_bin.evo.nursery_report --print  only show it

Every summary is also appended to logs/nursery-digest.log, so a week of them can be read at once.
It only reads: the population (with its fossils), the clip page and logs/overnight.log.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from ..config import ROOT, load
from .population import Population, history

DAY_S = 24 * 3600
DIGEST = ROOT / "logs" / "nursery-digest.log"
PARTS = ("bass", "harmony", "melody", "texture")


def _log_day(log: Path, since: float) -> dict:
    """Temperatures, heat pauses and stops in the nursery's log since `since`."""
    temps, pauses, stops = [], 0, []
    try:
        lines = log.read_text().splitlines()
    except OSError:
        lines = []
    for ln in lines:
        try:
            t = time.mktime(time.strptime(ln[:19], "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue
        if t < since:
            continue
        temps += [float(x) for x in re.findall(r"(\d+(?:\.\d+)?) °C", ln)]
        text = ln[20:]
        pauses += text.startswith("pause:")
        if text.startswith("STOP:"):
            stops.append(text[5:].strip()[:80])
        elif text.startswith("end:"):                       # each run's summary: its own peak, and any crash
            try:
                end = json.loads(text[4:])
            except ValueError:
                continue
            temps += [end["peak_c"]] if isinstance(end.get("peak_c"), (int, float)) else []
            if end.get("crashed"):
                stops.append(f"crashed, {end['crashed']}"[:80])
    return {"peak": max(temps) if temps else None, "pauses": pauses, "stops": stops}


def _clips(conf: dict) -> tuple:
    C = conf.get("clips", {})
    page, ratings = ROOT / C.get("page", "renders/clips-chip"), ROOT / C.get("ratings", "renders/clips-chip-ratings")
    try:
        ids = [c["id"] for c in json.loads((page / "clips.json").read_text())]
    except (OSError, ValueError, KeyError, TypeError):
        ids = []
    waiting = sum(1 for g in ids if not (ratings / f"{g}.json").exists())
    host = str(conf.get("nursery", {}).get("host", "raspberrypi.local")).split("@")[-1]
    return waiting, f"http://{host}:{int(C.get('port', 8770))}/"


def report(root: Path | None = None, log: Path | None = None, now: float | None = None) -> str:
    conf = load()
    root = root or ROOT / conf.get("nursery", {}).get("root", "evo/styles/chip")
    log = log or ROOT / "logs" / "overnight.log"
    now = time.time() if now is None else now
    since = now - DAY_S
    from .overnight import diversity
    pop = Population(root)
    every = history(root)
    born = [L for L in every.values() if L.get("parents") and L.get("born", 0) >= since]
    rejected = sum(1 for L in born if L.get("status") == "rejected")
    votes = [(gid, f) for gid, L in every.items() for f in L.get("fitness", [])
             if f.get("kind") == "vote" and f.get("t", 0) >= since]
    voted = {gid for gid, _ in votes}                       # once per organism, as the taste model counts:
    yours = len({gid for gid, f in votes if f.get("by") in (None, "user")})   # five + presses are one vote
    d = diversity(pop)
    parts = {p: sum(1 for g in pop.state["living"] if p in pop.parts(g)) for p in PARTS}
    taste = pop.state.get("taste") or {}
    acc = taste.get("loo_accuracy")
    waiting, link = _clips(conf)
    day = _log_day(log, since)
    heat = (f"peak {day['peak']:.0f} °C" if day["peak"] is not None else "no temperature logged") + \
           (f", {day['pauses']} heat pause{'s' if day['pauses'] != 1 else ''}" if day["pauses"] else ", no pauses")
    lines = [
        f"{len(born)} born, {rejected} rejected (last 24 h)",
        f"living {d['living']}: " + " · ".join(f"{p} {parts[p]}" for p in PARTS),
        f"niches {len(d['niches'])} of {len(Population.NICHES)} · sound distance {d['distance']:.2f}",
        f"taste: {len(voted)} voted on ({yours} by you)"
        + (f" · model right {acc:.0%}" if acc is not None else "") + f" · {taste.get('votes', 0)} in all",
        f"clips waiting: {waiting} · {link}",
        heat,
    ]
    if taste.get("summary"):
        lines.insert(4, "  " + taste["summary"][:160])
    if day["stops"]:
        lines.append("stopped: " + "; ".join(day["stops"]))
    return "\n".join(lines)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    text = report()
    if "--print" in argv:
        print(text)
        return 0
    DIGEST.parent.mkdir(exist_ok=True)
    with open(DIGEST, "a") as f:
        f.write(f"--- {time.strftime('%Y-%m-%d %H:%M')}\n{text}\n")
    from .overnight import notify
    notify(str(load().get("nursery", {}).get("ntfy_topic", "")), text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
