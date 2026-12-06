"""Ben's verdicts on organisms (GLOSSARY: Verdict): the one way the habitat page judges one.

A verdict is a + good / - bad vote, a note, a kick-out, or the votes each of the four gets when
they are saved with S. Every verdict names its organism by id, so it lands on the organism Ben
heard, even if it has left since he clicked.

  Verdicts(root, box)                 root: the population the habitat plays from; box: its
                                      breeder's mailbox (None: its inbox file, counted at the
                                      breeder's next start: a verdict is never thrown away)
  .judge(gid, value, role, world, text)   value +1 / -1 / 0 (0: a note alone); text: the note
  .kick(gid, role, world)             kept in the notes file, a strong down-vote, "retire"
  .saved(four, world, weight)         weight votes for each of the four (part -> id)

Each returns what was recorded, for the page to show ({"id", "vote", "note", "kicked"}).

Behind them: notes and kicks go to evo/notes.py's file in the population; votes and "retire" go
to the population's breeder, or (an organism from evo/, a donor) to evo/'s inbox, which its
breeder takes at its next start. Only the breeder's own organisms are retired: a donor kicked
out here gets its down-vote there and is only kept out of this habitat. Taking it out of the
playing group at the next bar line is the Console's (Console.kick), not this module's.

The page's thread and the main thread (S) both call it; it is safe from either.
"""
from __future__ import annotations

import re
import threading
from pathlib import Path

from . import notes
from .mailbox import InboxBox, Mailbox, OutboxBox
from .population import EVO
from .taste import KICKED_WHY
from .view import PopulationView, home

KICK_VOTES = 3             # a kick-out is this many down-votes in its fitness (each - is one)


class Verdicts:
    def __init__(self, root, box: Mailbox | None = None, main_root=EVO):
        self.root = Path(root)
        self.box = box if box is not None else InboxBox(self.root)
        self.donor_box = InboxBox(main_root)
        self.pop = PopulationView(self.root)
        self._lock = threading.Lock()

    def judge(self, gid, value: int, role: str = "", world: str = "", text: str = "", heard: str = "") -> dict:
        """A + (1) or - (-1) vote, with the note typed above it if any; value 0 is a note alone.
        heard: for a note on a part that makes no sound here, what Ben heard in its place."""
        gid = notes.clean_id(gid)
        if value not in (-1, 0, 1):
            raise ValueError("a vote is +1, -1 or 0")
        text = " ".join(str(text or "").split())
        if not value and not text:
            raise ValueError("an empty note")
        with self._lock:
            note = notes.add(self.root, gid, text, {1: "good", -1: "bad", 0: ""}[value], role, world, heard) if text else None
            if value:
                self._box(gid).vote(gid, value, "user", f"{'+' if value > 0 else '-'} on the habitat page ({role})")
        return {"id": gid, "vote": value, "note": note, "kicked": False}

    def kick(self, gid, role: str = "", world: str = "") -> dict:
        """Kicked out: the habitat stops choosing it at once (notes.kicked), KICK_VOTES down-votes
        (three votes' worth in the taste model), and its breeder archives it (kept, never deleted)."""
        gid = notes.clean_id(gid)
        with self._lock:
            notes.kick(self.root, gid, role, world)
            mine = self._mine(gid)
            box = self.box if mine else self.donor_box
            box.vote(gid, -KICK_VOTES, "user", f"{KICKED_WHY} on the habitat page ({role})")
            if mine:
                box.retire(gid, f"{KICKED_WHY} on the habitat page ({role}, {world})")
        return {"id": gid, "vote": -KICK_VOTES, "note": None, "kicked": True}

    def saved(self, four: dict, world: str, weight: int) -> list:
        """The four saved as a combination: `weight` votes for each."""
        out = []
        with self._lock:
            for gid in four.values():
                if weight > 0:
                    self._box(gid).vote(gid, int(weight), "user", f"saved in a combination ({world})")
                out.append({"id": gid, "vote": int(weight), "note": None, "kicked": False})
        return out

    # --- behind the seam ----------------------------------------------------------------------
    def _mine(self, gid: str) -> bool:
        """Does it belong to this population (not a donor from evo/)? Its record says so, or its
        id: a newborn on the Pi may not have reached this copy yet."""
        prefix = self.pop.state().get("prefix")
        return gid in self.pop.lineage() or bool(prefix and re.fullmatch(re.escape(prefix) + r"\d{5}", gid))

    def _box(self, gid: str) -> Mailbox:
        return self.box if self._mine(gid) else self.donor_box


def for_habitat(nodes_cfg: dict | None = None, root=None) -> Verdicts:
    """Verdicts with no breeder running here (breeding off): the Pi's population's go to the
    outbox (pushed at the next sync), a local one's to its inbox (taken at the breeder's next start)."""
    root = Path(root or home())
    pi = (nodes_cfg or {}).get("breeder", "local") == "pi"
    return Verdicts(root, OutboxBox(root) if pi else InboxBox(root))
