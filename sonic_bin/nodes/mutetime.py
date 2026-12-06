"""How long each organism was muted on the habitat page (Ben's ask, 6 Dec 2026), for the breeder.

Each part's stay is timed: how long its organism played, and how long it was muted while it played.
A mute counts against an organism only if it was pressed while that organism played: one that
arrives into a part already muted was never heard, so it is not blamed (its time is not counted
until Ben unmutes and mutes again). When an organism leaves its part, or the set ends, a stay with
any muted time becomes one message, muted(id, muted_s, heard_s), for the breeder (evo/mailbox.py).
"""
from __future__ import annotations

MIN_MUTED_S = 5.0          # shorter mutes (a quick check of the others) are not worth a message
MAX_STEP_S = 5.0           # a longer gap between ticks (the Mac asleep, the set paused) is not counted


class MuteTime:
    def __init__(self):
        self.stay: dict = {}            # part -> {"id", "heard_s", "muted_s"}
        self.muted_on: dict = {}        # part -> the organism playing when its mute was pressed

    def mute(self, role: str, on: bool, gid: str | None) -> None:
        """The page's mute button on a part, with who plays it now."""
        if on:
            self.muted_on[role] = gid
        else:
            self.muted_on.pop(role, None)

    def tick(self, playing: dict, dt: float) -> list:
        """playing: part -> id now; dt: seconds since the last tick. Returns the finished stays
        worth reporting, as (id, muted_s, heard_s)."""
        out = []
        dt = dt if 0.0 < dt <= MAX_STEP_S else 0.0
        for r, gid in playing.items():
            s = self.stay.get(r)
            if s is None or s["id"] != gid:
                if s is not None:
                    out += self._done(s)
                s = self.stay[r] = {"id": gid, "heard_s": 0.0, "muted_s": 0.0}
            s["heard_s"] += dt
            if self.muted_on.get(r) == gid:
                s["muted_s"] += dt
        return out

    def finish(self) -> list:
        """The set ends: every stay so far."""
        out = []
        for s in self.stay.values():
            out += self._done(s)
        self.stay.clear()
        return out

    @staticmethod
    def _done(s: dict) -> list:
        if s["muted_s"] < MIN_MUTED_S or s["heard_s"] <= 0.0:
            return []
        return [(s["id"], round(s["muted_s"], 1), round(s["heard_s"], 1))]


def share(muted_s: float, heard_s: float) -> float:
    """The part of its stay an organism spent muted, 0-1."""
    return max(0.0, min(1.0, muted_s / heard_s)) if heard_s > 0 else 0.0
