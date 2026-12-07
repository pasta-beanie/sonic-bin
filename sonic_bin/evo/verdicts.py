"""Verdicts on organisms (GLOSSARY: Verdict): the one way a page judges one, Ben's on the habitat page
or a visitor's on the radio.

A verdict is a + good / - bad vote, a note, a kick-out, or the votes each of the four gets when
they are saved with S. Every verdict names its organism by id, so it lands on the organism that was
heard, even if it has left since the click.

  Verdicts(root, box)                 root: the population the page plays from; box: its breeder's
                                      mailbox (None: its inbox file, counted at the breeder's next
                                      start: a verdict is never thrown away)
  .judge(gid, value, role, world, text, silent, visitor)
                                      value +1 / -1 / 0 (0: a note alone); text: the note. visitor:
                                      None for Ben, else Visitor(who, four) for a radio listener
  .kick(gid, role, world, silent)     Ben's: kept in the notes file, a strong down-vote, "retire"
  .saved(four, world, weight, silent) weight votes for each of the four (part -> id)
  .status(mids)                       how far each vote got: "sent" (in the breeder's mailbox) or
                                      "counted" (the breeder has it); only for votes this gave

Each verdict returns what was recorded, for the page to show ({"id", "vote", "note", "kicked",
"mid"}; mid: the vote's message id, for status).

One rule for every page: a part that makes no sound in its world (GLOSSARY: Silent part) takes notes
but no votes and no kick-outs. The page says what it heard (silent: what played instead, "" if the
organism was heard; saved: part -> that); a vote or kick there raises Silent, and a save leaves the
part out.

Behind them: Ben's notes and kicks go to evo/notes.py's file in the population, a visitor's notes to
its visitor file (never published); votes and "retire" go to the population's breeder, or (an
organism from evo/, a donor) to evo/'s inbox, which its breeder takes at its next start. Only the
breeder's own organisms are retired: a donor kicked out here gets its down-vote there and is only
kept out of this habitat. Taking it out of the playing group at the next bar line is the Console's
(Console.kick), not this module's. What a vote weighs (a visitor's half, a kick's three) is the taste
model's and fitness's, not this module's: it only says who gave it (by "user" or "visitor").

The page's thread and the main thread (S) both call it; it is safe from either.
"""
from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from pathlib import Path

from . import notes
from .mailbox import InboxBox, Mailbox, OutboxBox, waiting
from .population import EVO
from .taste import KICKED_WHY
from .view import PopulationView, home

KICK_VOTES = 3             # a kick-out is this many down-votes in its fitness (each - is one)
BEN = "user"               # a vote's "by": Ben's
VISITOR = "visitor"        # a radio listener's (evo/taste.py VISITOR_WEIGHT)


class Silent(ValueError):
    """A vote or kick-out on a part that makes no sound: `instead` is what plays in its place."""

    def __init__(self, gid, role: str, instead: str):
        super().__init__(f"{gid} makes no sound here ({instead} plays in the {role} instead): a note only")
        self.gid, self.role, self.instead = gid, role, instead


@dataclass(frozen=True)
class Visitor:
    """A radio listener: who (a salted hash of their address) and the four they heard."""
    who: str
    four: str


class Verdicts:
    def __init__(self, root, box: Mailbox | None = None, main_root=EVO):
        self.root = Path(root)
        self.box = box if box is not None else InboxBox(self.root)
        self.donor_box = InboxBox(main_root)
        self.pop = PopulationView(self.root)
        self._lock = threading.Lock()

    def judge(self, gid, value: int, role: str = "", world: str = "", text: str = "", silent: str = "",
              visitor: Visitor | None = None) -> dict:
        """A + (1) or - (-1) vote, with the note typed above it if any; value 0 is a note alone.
        silent: on a part that makes no sound here, what was heard in its place (then a note only)."""
        gid = notes.clean_id(gid)
        if isinstance(value, bool) or value not in (-1, 0, 1):
            raise ValueError("a vote is +1, -1 or 0")
        if value and silent:
            raise Silent(gid, role, silent)
        text = " ".join(str(text or "").split())
        if not value and not text:
            raise ValueError("an empty note")
        sign = "+" if value > 0 else "-"
        with self._lock:
            if visitor is None:
                note = notes.add(self.root, gid, text, {1: "good", -1: "bad", 0: ""}[value], role, world,
                                 silent) if text else None
                mid = self._box(gid).vote(gid, value, BEN, f"{sign} on the habitat page ({role})") if value else None
            else:
                note = notes.add_visitor(self.root, gid, text, role, world, visitor.four, visitor.who) if text else None
                mid = self._box(gid).vote(gid, value, VISITOR, f"{sign} on the bnsh.io radio ({role})") if value else None
        return {"id": gid, "vote": value, "note": note, "kicked": False, "mid": mid}

    def kick(self, gid, role: str = "", world: str = "", silent: str = "") -> dict:
        """Kicked out (Ben's alone): the habitat stops choosing it at once (notes.kicked), KICK_VOTES
        down-votes (three votes' worth in the taste model), and its breeder archives it (kept, never deleted)."""
        gid = notes.clean_id(gid)
        if silent:
            raise Silent(gid, role, silent)
        with self._lock:
            notes.kick(self.root, gid, role, world)
            mine = self._mine(gid)
            box = self.box if mine else self.donor_box
            mid = box.vote(gid, -KICK_VOTES, BEN, f"{KICKED_WHY} on the habitat page ({role})")
            if mine:
                box.retire(gid, f"{KICKED_WHY} on the habitat page ({role}, {world})")
        return {"id": gid, "vote": -KICK_VOTES, "note": None, "kicked": True, "mid": mid}

    def saved(self, four: dict, world: str, weight: int, silent: dict | None = None) -> list:
        """The four saved as a combination: `weight` votes for each part heard (silent: part -> what
        played instead, for the parts that make no sound: those get none)."""
        silent = silent or {}
        out = []
        with self._lock:
            for role, gid in four.items():
                if silent.get(role):
                    continue
                mid = None
                if weight > 0:
                    mid = self._box(gid).vote(gid, int(weight), BEN, f"saved in a combination ({world})")
                out.append({"id": gid, "vote": int(weight), "note": None, "kicked": False, "mid": mid})
        return out

    def status(self, mids) -> dict:
        """mid -> "sent" or "counted". With the breeder's inbox here (InboxBox: the Pi's own pages), a
        vote is counted once it has left the inbox (the breeder takes and counts it in one step), so
        the answer is exact however old the vote. Through the outbox (the Mac, the Pi breeding) a vote
        is counted when the population's state.json names it (the newest mailbox.COUNTED_KEEP)."""
        mids = [m for m in mids if m]
        counted = set(self.pop.state().get("counted", []))
        if isinstance(self.box, InboxBox):
            still = waiting(self.box.root) | waiting(self.donor_box.root)
            return {m: "sent" if m in still and m not in counted else "counted" for m in mids}
        return {m: "counted" if m in counted else "sent" for m in mids}

    # --- behind the seam ----------------------------------------------------------------------
    def _mine(self, gid: str) -> bool:
        """Does it belong to this population (not a donor from evo/)? It is living here, its record
        says so, or its id does: a newborn on the Pi may not have reached this copy yet."""
        st = self.pop.state()
        prefix = st.get("prefix")
        return (gid in st.get("living", []) or gid in self.pop.lineage()
                or bool(prefix and re.fullmatch(re.escape(prefix) + r"\d{5}", gid)))

    def _box(self, gid: str) -> Mailbox:
        return self.box if self._mine(gid) else self.donor_box


def for_habitat(nodes_cfg: dict | None = None, root=None) -> Verdicts:
    """Verdicts with no breeder running here (breeding off): the Pi's population's go to the
    outbox (pushed at the next sync), a local one's to its inbox (taken at the breeder's next start).
    nodes_cfg: config.toml [nodes] (None: read it), whose breeder says which."""
    if nodes_cfg is None:
        from ..config import load
        nodes_cfg = load().get("nodes", {})
    root = Path(root or home())
    pi = nodes_cfg.get("breeder", "local") == "pi"
    return Verdicts(root, OutboxBox(root) if pi else InboxBox(root))
