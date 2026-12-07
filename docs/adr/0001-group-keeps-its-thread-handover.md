# 0001: The Group keeps its main-thread handover; no inbox, no Console split

Date: 7 Dec 2026. Status: accepted.

## Context

An architecture review (7 Dec) proposed splitting the Group (`nodes/group.py`) at its thread seam:
the main thread would put every offer, kick-out, saved combination and rate into one inbox, and the
audio thread would drain it, so that only the audio thread ever writes to a Seat. The same review
called the Console (`nodes/console.py`) a pass-through to be deepened.

A closer reading found:

- The Console earns its keep. It loads saved combinations (L), builds the "new sound" (N), saves (S),
  catches newcomers that can't be built, and handles "no group playing" for every caller. Deleting it
  would spread that complexity across the app, the evolution and the page.
- Today's sharing between threads is safe in CPython. Each handover replaces one whole object
  (`seat.offer`, `group.pending`) or sets one flag (`seat.kicked`). The main thread offers only for parts
  the Group reports as due. A pad wash built for a drone that left in between is rebuilt when the pad
  arrives (`_crossfade` calls `_beds`).
- An inbox would change live behaviour. A kick-out would show in `due()` only after the next drain, so
  the newcomer could arrive a bar (4 s) later. Between an offer and its drain, `due()` would still list
  the part, so the evolution could offer twice.

## Decision

Keep the Group's main-thread methods (`offer`, `kick`, `queue`, `set_rate`, and the others under "the
main thread's") and the Console as they are.

## Consequences

- The thread rule stays a convention, written in the Group's docstring: whole-object handovers, one
  writer for each field, building done on the main thread.
- Reopen this if Python drops the GIL (free-threaded builds), if a handover needs more than one field
  changed together, or if a real lost update shows up in a live session. The only one known today: an
  L pressed in the same instant a saved combination loads can be lost. It is harmless, because pressing
  L again brings it.
