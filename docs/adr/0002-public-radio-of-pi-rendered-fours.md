# 0002: A public radio of Pi-rendered fours, with half-weight visitor votes and no visitor kicks

Date: 7 Dec 2026. Status: accepted.

## Context

sonic-bin's verdicts came only from Ben (habitat page, clip page, dream desk). On 7 Dec the radio
opened it to anyone at https://bnsh.io/sonic-bin/ (`evo/radio.py`, `docs/radio.md`, IDEAS 52). The
Pi breeds around the clock and pauses at 80 °C; the Mac is not always on.

## Decisions

1. **The radio is for public visitors, not just Ben.** Strangers hear the living population and judge
   it, so the nursery hears more ears than one. Ben's own pages stay as they were.
   Reopen if visitors' verdicts start pulling the population away from Ben's taste, or if abuse
   (spam notes, vote floods) gets past the limits.

2. **It plays fours rendered on the Pi**, not a live stream from the Mac and not a Web Audio port of
   the engine. The Pi is always on and already holds the population; a rendered MP3 is light to serve
   through a tunnel, needs no engine in the browser, and is heard exactly as an audition hears it.
   Reopen if listeners want to hear organisms change live, or if a browser engine becomes worth
   keeping in step with the Python one.

3. **Visitor votes count at half weight in the taste model** (`evo/taste.py` VISITOR_WEIGHT = 0.5),
   and all visitors together are one voter. The taste model learns Ben's taste; visitors inform it
   without steering it. In fitness a visitor's vote moves an organism exactly as Ben's does.
   Reopen if the radio gets busy enough that visitor votes outweigh Ben's in fitness (the option
   noted in IDEAS 52: cap visitor votes per organism). The weights and limits are Ben's taste call.

4. **Visitors can't kick.** First a visitor's kick was a −2 vote that never retired anything; then on
   7 Dec Ben took kicks off: the page has no kick button and the server refuses one (`KICKS = False`).
   Retiring an organism stays Ben's alone; a visitor who dislikes one votes −. The kicks given before
   stay counted as −2.
   Reopen only if Ben wants visitors to have a stronger "no" than a − vote.

5. **One four every 40 minutes, none rendered above 68 °C** (`PER_RUN = 1`, `HOT_C = 68`,
   `sonic-radio-refill.timer`). Two renders in a row took the Pi from 60 to 78.5 °C, just under the
   nursery's 80 °C pause. Spread out, each render costs about 1.5 minutes of one core and the nursery
   never stops for the radio. 10 fours stay on air.
   Reopen if the Pi gets better cooling, if listeners hear the same fours too often, or if the
   nursery's temperature log shows room to spare.

## Consequences

- `evo/radio.py`, `deploy/sonic-radio*`, `config.toml [radio]` and the visitor weights now reach real
  listeners and the Pi's breeding: change them with care, and the weights only on Ben's word.
- Visitor notes are never published (`visitor-notes.jsonl`, read through `/notes`), so nothing a
  stranger types appears on bnsh.io.
- The door is a Cloudflare tunnel to 127.0.0.1:8771 only: no router port, no reach to the clip page,
  the Nursery page or SSH.
