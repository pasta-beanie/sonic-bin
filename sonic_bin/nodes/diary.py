"""The steward's diary (7 Dec): one plain sentence, with the time, each time the steward auditions,
keeps or reverts an organism.

The diary only watches. A Steward given one (Steward(..., diary=Diary())) hands it every decision
after it is made; nothing the steward decides, draws or offers reads the diary, so the sound is the
same with it or without it. It writes only for a steward that acts ("act"): a shadow steward changes
nothing in the set, so there is nothing to tell. A write that fails is logged and forgotten: the
music never waits for the diary.

  Diary(path)               logs/steward-diary.txt by default (logs/ is git-ignored)
  .note(entry, audition)    a steward log entry (what: audition / keep / revert) as a line; returns it
  sentence(entry, audition) the sentence alone
  tonight(path, n, now)     the newest n lines of the last HOURS hours, for the habitat page:
                            [{"time": "21:14", "text": "..."}], oldest first
  for_radio(path, n, now)   the newest PUBLIC lines with their times, which the Mac's Pi sync sends
                            to the Pi for the public radio's footer (tools/pi_sync.tell_diary)

A line in the file: "2026-12-07 21:14 the mix got muddy, so I'm trying another drone (a01671 in for
a02817)." The words follow what the steward measures and nothing else: low-mid build-up is "muddy",
too little spectral movement is "still", an exploratory audition is curiosity.
"""
from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from ..config import ROOT

log = logging.getLogger("sonic-bin")

PATH = ROOT / "logs" / "steward-diary.txt"
HOURS = 12.0                    # "tonight": this far back
LINES = 8                       # the habitat page's panel shows this many

WHY = {"lowmid": "the mix got muddy", "movement": "the mix went still"}


def _ids(why: str) -> tuple:
    """(old, new) from an audition's why ("lowmid: a1 -> a2")."""
    if "->" not in why:
        return "", ""
    left, right = why.rsplit("->", 1)
    return left.split()[-1].strip(), right.strip()


def sentence(entry: dict, audition=None) -> str:
    """One steward decision in plain words. entry: the steward's log entry; audition: the Audition it
    belongs to (its part, condition, old and new organism), None for an entry read back from a log."""
    what, role = entry.get("what"), entry.get("role") or "part"
    why = str(entry.get("why", ""))
    cond = getattr(audition, "cond", None) or ("explore" if why.startswith("explor") else why.split(":")[0])
    old, new = (audition.old, audition.new) if audition is not None else _ids(why)
    if what == "audition":
        other = "other accents" if role == "accents" else f"another {role}"
        if cond == "explore":
            return f"nothing was wrong and I was curious, so I'm trying {other} ({new} in for {old})."
        if cond == "range" or "rewires" in why:
            was = "were" if role == "accents" else "was"
            return f"the {role} {was} still out of balance after rewiring, so I'm trying {other} ({new} in for {old})."
        return f"{WHY.get(cond, 'the mix drifted')}, so I'm trying {other} ({new} in for {old})."
    gain = entry.get("gain")
    if what == "keep":
        if cond == "explore":
            return f"kept {new} in the {role}: the mix stayed healthy with it."
        if cond == "range" or "sits in its range" in why:
            return f"kept {new} in the {role}: it sits in balance and the mix stayed healthy."
        if cond == "lowmid" and gain is not None:
            return f"kept {new} in the {role}: the mud cleared by {abs(gain):.1f} dB and the mix stayed healthy."
        if cond == "movement":
            return f"kept {new} in the {role}: the mix is moving again and stayed healthy."
        return f"kept {new} in the {role}: it helped and the mix stayed healthy."
    if what == "revert":
        back = f"put {old} back in the {role}"
        if "never settled" in why:
            return f"{back}: {new} never settled in."
        if "health got worse" in why:
            return f"{back}: {new} made the mix too loud or too peaky."
        if "still out of its range" in why:
            return f"{back}: {new} was out of balance too."
        if "no clear change" in why:
            return f"{back}: {new} made no clear difference."
        if cond == "lowmid":
            return f"{back}: {new} made the mix muddier."
        if cond == "movement":
            return f"{back}: {new} made the mix stiller."
        return f"{back}: the mix got worse with {new}."
    return ""


class Diary:
    def __init__(self, path=None, now=time.time):
        self.path = Path(path) if path else PATH
        self.now = now
        self._lock = threading.Lock()

    def note(self, entry: dict, audition=None) -> str | None:
        """Append the line for an audition, keep or revert by a steward that acts; None for anything
        else (a hold, a shadow steward) or if it could not be written."""
        if entry.get("what") not in ("audition", "keep", "revert") or entry.get("mode") != "act":
            return None
        try:
            text = sentence(entry, audition)
            if not text:
                return None
            line = time.strftime("%Y-%m-%d %H:%M", time.localtime(self.now())) + " " + text
            with self._lock:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(line + "\n")
            return line
        except Exception:                       # the music never waits for the diary
            log.exception("steward's diary: a line could not be written")
            return None


def _recent(path, now: float, hours: float) -> list:
    """(time, "HH:MM", text) for each line written in the last `hours`, oldest first."""
    try:
        with open(Path(path) if path else PATH, encoding="utf-8") as f:
            raw = f.read().splitlines()[-200:]
    except OSError:
        return []
    out = []
    for line in raw:
        stamp, text = line[:16], line[17:].strip()
        try:
            t = time.mktime(time.strptime(stamp, "%Y-%m-%d %H:%M"))
        except ValueError:
            continue
        if text and now - hours * 3600 <= t <= now + 120:
            out.append((t, stamp[11:], text))
    return out


def tonight(path=None, n: int = LINES, now: float | None = None, hours: float = HOURS) -> list:
    """The newest n lines written in the last `hours`, oldest first; [] if there is no diary yet."""
    now = time.time() if now is None else now
    out = [{"time": hm, "text": text} for _, hm, text in _recent(path, now, hours)]
    return out[-max(0, int(n)):] if n else []


PUBLIC = 2                      # the radio shows this many


def for_radio(path=None, n: int = PUBLIC, now: float | None = None, hours: float = HOURS) -> dict:
    """What the Mac sends the Pi for the public radio's footer: {"made", "lines": [{"t", "time",
    "text"}]}, the newest n lines of the last `hours`, oldest first. The steward's own words only."""
    now = time.time() if now is None else now
    lines = [{"t": t, "time": hm, "text": text} for t, hm, text in _recent(path, now, hours)]
    return {"made": now, "lines": lines[-max(0, int(n)):] if n else []}
