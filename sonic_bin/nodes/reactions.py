"""Ben's reactions (7 Dec): the one module that takes everything he does to the four from the habitat
page and the keys, and lets each land where it should.

  verdict(id, role, world, text, vote, kick)   a vote, a note or a kick-out from the page (its thread)
  kick(role, id)                               the kicked-out organism leaves the group (main thread)
  save()                                       S: the four as a saved combination, and its votes
  mute(role, on)                               the page's mute on one voice (not a verdict)

One rule for all of them: a part that makes no sound in its world (Console.silent: the world's
Style.silent) takes notes but no votes, no kick-outs and no save votes; a vote there would judge
what nobody hears. This module says what was heard; the Verdicts (evo/verdicts.py) apply the rule,
the same for the radio. Every reaction, refused ones included, marks its moment (ears/moments.py).

What sits behind it, each swappable in a test: the Console (the group), the Verdicts (the breeder's
mailbox), the Moments, the engine's mute, the evolution (mute timing for the breeder), and `later`,
which carries a kick-out from the page's thread to the main thread (the bridge's command queue).
"""
from __future__ import annotations

import logging

log = logging.getLogger("sonic-bin")


class Refused(ValueError):
    """A vote or kick-out on a part that makes no sound: `instead` is what plays in its place."""

    def __init__(self, gid, role: str, instead: str):
        super().__init__(f"{gid} makes no sound in this world: what you hear in the {role} is {instead}. "
                         f"Votes and kick-outs there aren't counted; a note alone (⌘-Enter) is kept.")
        self.instead = instead


class Reactions:
    """console: the group's (nodes/console.py; None: no group, every part heard). verdicts: an
    evo/verdicts.Verdicts, or a function giving one when first needed. combo_votes: a save's votes
    for each heard part. mute(layer, on): the engine's mute. evolution: nodes/evolution.NodesEvolution
    (its muted()). moments: ears/moments.Moments. later(command): to the main thread (None: now)."""

    def __init__(self, console=None, verdicts=None, combo_votes: int = 2, mute=None, evolution=None,
                 moments=None, later=None):
        self.console, self.verdicts, self.combo_votes = console, verdicts, int(combo_votes)
        self.engine_mute, self.evolution, self.moments, self.later = mute, evolution, moments, later
        self.muted: set[str] = set()               # voices muted from the page

    # --- the one rule, and every reaction's moment ----------------------------------------
    def silent(self, role: str, gid) -> str | None:
        """What plays instead of `gid` in `role` if it makes no sound there; None if it is heard."""
        return self.console.silent(role, str(gid)) if self.console is not None else None

    def mark(self, kind: str, gid: str = "", role: str = "", **extra) -> None:
        if self.moments is not None:
            try:
                self.moments.mark(kind, gid, role, **extra)
            except Exception:
                log.exception("moments: could not mark %s", kind)

    def _verdicts(self):
        v = self.verdicts
        return v() if callable(v) else v

    # --- the reactions -----------------------------------------------------------------
    def verdict(self, gid, role: str, world: str = "", text: str = "", vote=0, kick: bool = False) -> dict:
        """A vote (+1/-1), a note (vote 0 with text) or a kick-out from the page. Returns the verdict
        kept (evo/verdicts.py). Raises Refused on a silent part, ValueError on a bad vote."""
        from ..evo.verdicts import Silent
        instead = self.silent(role, gid) or ""
        try:
            if kick:
                d = self._verdicts().kick(gid, role, world, silent=instead)
            else:
                d = self._verdicts().judge(gid, vote, role, world, text, silent=instead)
        except Silent:
            self.mark("refused", str(gid), role, heard=instead, text=text or None, vote=-3 if kick else vote)
            raise Refused(gid, role, instead) from None
        if kick:
            cmd = ("nodes", "kick", role, d["id"])        # the group lets it go at the next bar line
            if self.later is not None:
                self.later(cmd)
            else:
                self.kick(role, d["id"])
        log.info("habitat: verdict on %s (%s)", d["id"], "kicked out" if d["kicked"]
                 else f"{d['vote']:+d}" + (" with a note" if d["note"] else ""))
        kind = "kick" if d["kicked"] else ("vote" if d["vote"] else "note")
        self.mark(kind, d["id"], role, vote=d["vote"] or None, text=text or None, note_t=(d["note"] or {}).get("t"))
        return d

    def kick(self, role: str, gid: str) -> bool:
        """The kicked-out organism leaves the group: a newcomer from the next bar line (main thread).
        False if it no longer plays (or no group plays)."""
        leaves = self.console.kick(role, gid) if self.console is not None else False
        log.info("nodes: %s kicked out (%s)%s", gid, role, ", leaving at the next bar line" if leaves else "")
        return leaves

    def save(self):
        """S: the four as a saved combination; each heard part gets combo_votes. Returns (file,
        part -> id, world), or None when no group plays."""
        got = self.console.save() if self.console is not None else None
        if got is None:
            return None
        path, four, world = got
        silent = {r: self.silent(r, g) for r, g in four.items() if self.silent(r, g)}
        v = self._verdicts()
        if v is not None and self.combo_votes > 0:
            v.saved(four, world, self.combo_votes, silent)
        log.info("nodes: saved %s (%d votes each for %s)", path, self.combo_votes if v is not None else 0,
                 ", ".join(four.values()))
        self.mark("save", "", "", four=dict(four))
        return got

    def mute(self, role: str, on: bool) -> None:
        """The page's mute on one voice: silences its layers until pressed again (not saved, not a
        verdict, but the breeder hears how long: nodes/mutetime.py)."""
        from .group import SLOTS
        (self.muted.add if on else self.muted.discard)(role)
        if self.engine_mute is not None:
            for name in SLOTS[role]:
                self.engine_mute(name, bool(on))
        log.info("nodes: %s %s", role, "muted" if on else "unmuted")
        playing = (self.console.playing() if self.console is not None else None) or {}
        self.mark("mute" if on else "unmute", playing.get(role, ""), role)
        if self.evolution is not None:
            self.evolution.muted(role, on)
