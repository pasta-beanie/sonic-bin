# Parked

Ideas set aside, each with a line: what, why it's parked, date. Struck-through lines were unparked, with when and why.

The 60-second ambient clip phase finished on 5 Dec 2026, and with it the rule that parked anything that wouldn't make the clip sound better. The sound notes below (from that phase's goal loops) stay as notes for anyone tuning the ambient world again: they are not blocked, just not started.

- ~~**Work on the Pi nursery, the cyber ecosystem UI, live performance features, new TouchDesigner outputs:** paused for the clip phase (5 Dec 2026).~~ **Unparked 6 Dec 2026: the clip phase is over and all four are open again (CLAUDE.md). The Pi keeps breeding throughout.**
- ~~**Polyrhythm / pendulum mode** (`docs/plan-polyrhythm.md`): a new mode, not a better sound for the clip (5 Dec 2026).~~ **Unparked 6 Dec 2026 with the clip phase's end; it waits in IDEAS (48) as planned, not built.**

## Sound notes from the clip phase

- ~~**Critic note (goal loop, 5 Dec)**~~ (resolved by iter08: the rumble's left and right differ, 0.4, while the drone's tones stay mono): the profile's low_correlation range (0.02-0.82) rewards a smeared, partly out-of-phase bass. Ours is mono (0.99) on purpose, so that gap (+0.21 on every seed) is left open; the critic is frozen for the loop.
- ~~**max_jump_db (goal loop, 5 Dec)**~~ (mostly closed by iter08: the jumps were in the tracks' noise-like low end): ours 1.1-3.5 dB, the liked tracks 4.2-7.8. Two attempts (the ambient world's accents +3 dB, then +5 dB) moved it by 0.2 dB at most, so the bells aren't where the tracks' level jumps come from. Parked; next idea, if any: find which events in the liked tracks make those jumps (Ears onsets on the reference windows) before changing anything.
- ~~**The forest bed's steady 4.5-7 kHz insects (goal loop iter04, 5 Dec)**~~: unparked. Ben preferred the clip without them by ear (iter04b), so it was built as iter06 (listening log).
- ~~**The pad's flutter (goal loop 2, iter07, 5 Dec):** the Wash's copies are detuned in cents, so a 988 Hz tone pulses 8 times a second. A fixed-Hz spread (0.6 Hz or 1.5 Hz cap) slows every tone to 0.6-3 beats a second but widens the stereo and raises the bass share in the metric. Two attempts reverted; clips `ambient_iter07*_seed*.wav` wait for Ben's ear. If he prefers them: `MAX_OFFSET_HZ` in dsp/pad.py (alters every Pi pad).~~ **Unparked 5 Dec: Ben liked iter07 and iter07b; the 0.6 Hz cap is in (iter12).**
- **The 60-250 Hz band's stillness (goal loop 2, iter09, 5 Dec):** our drone tones are steady (1.6-2 dB between 50 ms moments), the tracks' low band moves 5-7 dB and holds less energy. A ±3 dB breath at 2-9 Hz closed every gap but Ears hears a 2.3/s tremolo (`ambient_iter09a_seed*.wav`); a wider rumble overshoots the bass share. Next, only with Ben: a quieter drone tone with more rumble (he preferred the louder drone so far), or a much slower, deeper breath (0.2-0.5/s, like the tracks' tones) which won't move the 50 ms metric but may sound right.
- **A walking bass (iter17, 5 Dec):** one pure low tone under the drone, gliding between the key's root, fifth and octave every 5-12 s with a slow throb, after "Edge of the Universe" (a reference since 5 Dec). Built, rendered at three levels, and Ben picked off. The design is in the iter17 notes of the listening log (a `Walk` voice that keeps its phase so it can glide; `Style.walk`), and the clips are `ambient_iter17{,L3,L5}_seed3.wav`. Not to retry as is.

## Dreaming Ears (step 1 built 7 Dec 2026)

- **Votes into the habitat page:** the dream renders take a + or − through `python -m sonic_bin.dreaming vote` (logged in docs/dream-log.md, like /sound's describe log), not the habitat page's buttons: those teach the Pi's population, and a dream isn't an organism. Parked until a dream is worth breeding from (7 Dec 2026).
- ~~**Claude as the dreamer:** today the mishearings come from a fixed bank of written readings (sonic_bin/dreaming/bank.py), so every dream can be rendered and checked. A freer dreamer (Claude writing new readings per run, each still mapped to settings) would surprise more; parked until Ben has heard whether the bank's dreams are interesting at all (7 Dec 2026).~~ **Unparked 7 Dec: built as step 2 (the /dream command), Ben's pick.**
- ~~**Dreams that breed:** a liked dream's settings handed to the nursery as a new founder or a mutation pressure. Touches the Pi's breeding, so not without Ben (7 Dec 2026).~~ **Unparked 7 Dec on Ben's ask: a + vote makes a founder in evo/founders/; sending it to the Pi is its own command, run only on his yes.**
- **Unrenderable claims:** dreams only say what the ambient world can play. Things Ears hears but the world can't steer (the 24 s repeat, the stereo flips, the exact thump times) are left out of the bank (7 Dec 2026).
- **Dreaming from a dream:** feed a dream render's Ears notes back in as the next source, a chain of mishearings drifting further each step (7 Dec 2026).
- **Longer dreams:** renders are 20 s, so slow swells and the source's 24 s repeat can't show; a 60 s run is one flag away (`--seconds 60`) but five times slower (7 Dec 2026).

## Homeostat steward (feature 1 of the cybernetics plan, built 8 Dec 2026)

- **A rule against jumps that go the wrong way:** a rewire is blind, so a part that is already too loud can be jumped louder still (seen: +5.6 dB on a pad 9 dB over). Option: still random, but never further in the direction that is already wrong. Roughly doubles the hit rate; less pure Ashby. Ben's call (8 Dec 2026).
- **A random feedback gain in place of a random level:** closer to Ashby's machine. Each rewire would draw how strongly a part's level follows its own loudness error (and the other part's), so a good draw corrects itself continuously and a bad one runs away and is redrawn. Bigger change; parked until Ben has heard the simple version (8 Dec 2026).
- **A tone lever:** level, room send and coupling cannot move a part's own brightness, so a part that is only too bright or too dark goes straight to a swap. A gentle tilt filter per part would give the homeostat something to rewire for brightness. New DSP on the audio thread, so not without Ben (8 Dec 2026).
- **Ranges from more than one liked four:** the brightness ranges come from one four and are narrow (the drone's is 47 to 60 Hz, one key). Live, most newcomers would sit outside them. Measure two or three more liked sessions, or widen by hand, before the homeostat runs live. The accents have no range at all: that four's accents never play (8 Dec 2026).
- **The wiring on the habitat page:** the group already publishes each part's level and room send (`wires`); the page does not show them (8 Dec 2026).
- **Rewires in the steward's diary:** they are in their own log (`logs/steward-rewires.txt`) because the diary is public on the radio page. Ben decides if and when they join it (8 Dec 2026).

## Quorum sensing (feature 2 of the cybernetics plan, built 8 Dec 2026)

- **Judging with quorum on:** the Pi's pre-listen plays one organism's four parts with the world's switch as config.toml has it. While the switch is off the two genes are silent there: they are inherited and mutate, but nothing selects them, and about one number change in six lands on a gene nobody can hear (IDEAS 53 gets a little worse). Turning the switch on for judging would let selection act on them; it also changes what every newborn is scored on, so Ben decides (8 Dec 2026).
- **How long a voice's own signal lingers as a gene:** 60 s for everyone today (it sets the length of a phrase together with the two genes). A third gene would let organisms differ in stamina (8 Dec 2026).
- **The accents' turn:** in the test run the accents never chose to leave: they are too quiet and sparse to hear their own signal build. Option: count an accent part's notes a minute more heavily in its activity (8 Dec 2026).
- **The arrangement on the habitat page:** the group publishes each part's gain, direction and activity (`quorum`); the page does not show them (8 Dec 2026).
- **Homeostat ranges under quorum:** a part on its way in or out is not judged by the homeostat. The ranges themselves were measured with every part always in; with quorum on, the mix is thinner by design and the old steward's "too still" measure may want another look (8 Dec 2026).

## Votes as weather (feature 3 of the cybernetics plan, dry run built 8 Dec 2026)

- **Switching it on at the Pi:** the live version is built and off. Turning it on means `mode = "on"` plus a code update on the Pi, both on Ben's yes (8 Dec 2026).
- **A vote counts twice when it is on:** once in the organism's own fitness as before, once as food for it and its family. Taking the direct count out would be the purer "weather"; not done, it changes today's breeding.
- **Dormancy rarely fires on the Pi:** organisms there live for hours and food takes six days to run out, so in practice only disliked families would sleep. A shorter half-life or a higher threshold would make sleep common; Ben's call.
- **Show the field:** the Nursery page could show each organism's food and who sleeps. Not built.
- **Breeding costs food:** today a vote's share falls with each step in the family tree (`kin`), which already makes a line that breeds fast lose its food fast. Making that explicit (a parent hands part of its food to each child) would make the field a real budget; more bookkeeping, same direction (8 Dec 2026).
- **Kin by sound, not by blood:** the big family is one tangle (10 founders crossed together), so the family tree says little inside it. Feeding organisms that sound alike (the pre-listen's descriptors) may steer better than feeding relatives (8 Dec 2026).
- **A vote on a four:** on the radio a visitor hears four organisms at once and votes on one part. The field could feed all four a little, since the liking was of the mix (8 Dec 2026).
- **Dislikes and tiredness:** most of Ben's votes are dislikes (136 of 192), and some of those mean "heard enough" (repeat fatigue). The field takes them at face value (IDEAS 55 is the same question) (8 Dec 2026).
- **The field on the public page:** nothing about the radio page changes in this feature. A map of where the food lies would be a natural thing to show later (8 Dec 2026).
