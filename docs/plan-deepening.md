# Plan: deepening the vote and Pi modules (7 Dec 2026)

From the 7 Dec architecture review (candidates 1 to 5) and Ben's answers (all yes). Each step is
committed and pushed on its own; the Pi is updated only on Ben's yes; breeding keeps running.

## Decisions

Verdicts (candidate 1)
- A verdict is on an organism only (habitat page, radio). A dream desk + / − is a dream decision and
  goes by the founder route, not through Verdicts.
- The clip page's switched-off voting is removed (tagged in git first). The "change your mind" grace
  then lives only on the dream desk.
- `evo/verdicts.py` stays the name and becomes the one way any page gives a verdict: Ben's or a
  visitor's (the voter says which). GLOSSARY's Verdict widens to "from the habitat page or the radio".
- Visitor notes go through it too, into the same `visitor-notes.jsonl`; never published.
- The page says whether the part was silent and what played instead; Verdicts applies the
  notes-only rule for both pages.
- Verdicts answers sent → counted for every page. The radio's 10-minute guess goes. Done another
  way than agreed (7 Dec, step 3): the breeder doesn't keep a vote's id once counted, so remembering
  2000 would only have moved the guess; instead a vote is counted once it has left the nursery's
  inbox (the breeder takes and counts in one step), exact however old. The breeder is unchanged.
- Weights stay out of it: visitor half-weight (taste.py) and the kick's size stay where they are,
  unchanged (ADR 0002).
- Built and tested on the Mac against a copy of the radio's files; the Pi only on Ben's yes.

Pi link (candidate 2)
- One module owns the trip to the Pi: host and folder (from config), a safe upload, fetching a file.
  The population module keeps its file names; the Pi link asks it.
- It has two adapters: ssh to the Pi, and a local folder for tests (founder and dream sends get tests).

Pages (candidate 3)
- The Pi's page program on :8770 is renamed for what it serves (the Pi pages: dream desk, Nursery);
  the desk's routes move beside its logic. Same address, same service.
- One small shared module for replies, size limits, streamed audio and hung-up browsers. Each page
  keeps its own limits, written in one place; the radio's stay the same.

Founders (candidate 4)
- "A + dream becomes a founder with Ben's comment" lives in `dreaming/founder.py` only, used by the
  Mac's blind sets and the Pi's desk; the missing-genome guard protects both.

Bridge (candidate 5)
- With no verdicts handed to it, the bridge builds them the app's way, so breeder = "pi" is kept.

## Order

1. (Done 7 Dec) Two small fixes: dream taste reads the desk's folder from config; the radio's "births" shows births.
2. (Done 7 Dec) Remove the clip page's voting (tag first).
3. (Done 7 Dec) Verdicts for every page (then the bridge, candidate 5).
4. (Done 7 Dec) The Pi link.
5. (Done 7 Dec) One founder route.
6. (Done 7 Dec) The page plumbing. The Pi's page program is now evo/pi_pages.py (was clip_server.py).
