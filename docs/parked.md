# Parked

Ideas that wouldn't make the sound better right now (CLAUDE.md, "Rules for this phase"). Each gets a line: what, why it's parked, date. Nothing here gets built this phase.

- **Work on the Pi nursery, the cyber ecosystem UI, live performance features, new TouchDesigner outputs:** paused for the whole phase (5 Dec 2026). The ambient cutover on the Pi was finished first (README, "The Pi nursery"), and the Pi keeps breeding (Ben's call).
- **Polyrhythm / pendulum mode** (`docs/plan-polyrhythm.md`): a new mode, not a better sound for the clip (5 Dec 2026).
- ~~**Critic note (goal loop, 5 Dec)**~~ (resolved by iter08: the rumble's left and right differ, 0.4, while the drone's tones stay mono): the profile's low_correlation range (0.02-0.82) rewards a smeared, partly out-of-phase bass. Ours is mono (0.99) on purpose, so that gap (+0.21 on every seed) is left open; the critic is frozen for the loop.
- ~~**max_jump_db (goal loop, 5 Dec)**~~ (mostly closed by iter08: the jumps were in the tracks' noise-like low end): ours 1.1-3.5 dB, the liked tracks 4.2-7.8. Two attempts (the ambient world's accents +3 dB, then +5 dB) moved it by 0.2 dB at most, so the bells aren't where the tracks' level jumps come from. Parked; next idea, if any: find which events in the liked tracks make those jumps (Ears onsets on the reference windows) before changing anything.
- ~~**The forest bed's steady 4.5-7 kHz insects (goal loop iter04, 5 Dec)**~~: unparked. Ben preferred the clip without them by ear (iter04b), so it was built as iter06 (listening log).
- **The pad's flutter (goal loop 2, iter07, 5 Dec):** the Wash's copies are detuned in cents, so a 988 Hz tone pulses 8 times a second. A fixed-Hz spread (0.6 Hz or 1.5 Hz cap) slows every tone to 0.6-3 beats a second but widens the stereo and raises the bass share in the metric. Two attempts reverted; clips `ambient_iter07*_seed*.wav` wait for Ben's ear. If he prefers them: `MAX_OFFSET_HZ` in dsp/pad.py (alters every Pi pad).
