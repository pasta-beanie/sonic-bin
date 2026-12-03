# IDEAS backlog

Suggestions and thoughts that come up mid-phase are logged here with where they fit.

| # | Idea | From | Fits in | Status |
|---|------|------|---------|--------|
| 1 | Warn at startup when the output device isn't running at 48 kHz (macOS resamples, softening single-sample clicks) | Claude, phase 1 test | Phase 5 startup checks | done |
| 2 | Option to run the engine at the device's own rate (44.1 kHz) instead of resampling | Claude | Phase 5 | open (needs your taste call) |
| 3 | Band-limited (anti-aliased) square/pulse waves, so low squares stay clean when they step high | Claude | later (no piece uses squares yet) | open |
| 4 | Bluetooth headphones add ~150–250 ms of latency the OS under-reports; add a manual "visual offset" setting for TouchDesigner sync | Claude | Phase 2 (OSC latency) | done: `visual_offset_ms` in config.toml |
| 5 | Watch the generators folder too, so editing a shared generator also hot-reloads the pieces using it | Claude | Phase 4 | done |
| 6 | Show reload errors in the GUI corner (currently on the terminal status line and in the log) | spec | Phase 3 | done |
| 7 | Scope "persistence" option: keep fading traces of recent sounds, since sparse pieces leave the 21 ms scope empty most of the time | Claude | Phase 5 polish | open (taste) |
| 8 | Sharper text on Retina screens (the window currently renders at standard resolution, scaled up by macOS) | Claude | Phase 5 polish | done |
| 9 | Per-section tempo for longform (e.g. a slower coda); the engine supports tempo changes on bar lines | Claude | Phase 5 or on request | open (taste) |
| 10 | A visible "safety reduced" marker in the window when a tone sits above 16 kHz / below 30 Hz | Claude | Phase 5 polish | open |
| 11 | Per-piece level balance (beating is much louder overall than binary_text) | Claude | after your listening | open (taste) |
| 12 | Setlist order and auto-advance lengths: the current ones are a first guess | Claude | after your listening | open (taste) |
| 13 | Intermittent test: `test_osc_waits_for_output_latency` fails about 1 run in 4 of the full suite (one OSC message > 17 ms late). 8 probe runs: worst 2.9 ms, sender never > 1.1 ms late. The test now reports which side was late: in phase 6.5 it failed once with the SENDER 9.6 ms late, under full-suite load only (passes alone, and in live soaks the sender is never more than ~1 ms late). Likely macOS timer coalescing of a busy process's sleeps | Claude, phase 5.5 | investigate | open (sender-side) |
| 14 | Ears finding: longform's trains and coda put ~35 dB more energy in a 33/35 Hz sub than in everything else; on laptop speakers (no output at 33 Hz) those sections will sound nearly empty. Option: lift the trains/high tone or add an audible harmonic of the sub | Ears, phase 5.5 | pieces | open (taste) |
| 15 | Ears finding: binary_text's bit rotation removes every 48 Hz thump from the second pass (the always-zero ASCII bit lands on the thump slot): the sentence returns thinner and 10 dB quieter. Keep as a feature, or rotate only within the 7 used bits | Ears, phase 5.5 | pieces | open (taste) |
| 16 | Ears: optional live per-layer taps (today per-layer listening is offline, with --solo) | Claude | Phase 6 sensors | partly done: cyber pieces render each layer separately and sense it live |
| 17 | homeostat finding: when the brightness regulator rewires to the master filter, it can turn the cutoff down far enough to remove the 8-12 kHz air layer (Ears heard 55 of 130 air tones). Option: exempt the air layer from the master filter | Ears, phase 6 | homeostat | open (taste) |
| 18 | Sensor smoothing per piece is now possible (homeostat judges loudness over ~6 s so it doesn't chase its own breathing); expose these as "how patient is the listener" controls | Claude | Phase 6.5 genomes | open |
| 19 | CHOP mirror port moved 7001 -> 7002 so 7001 can receive from TouchDesigner (Phase 7) | spec | Phase 6 | done |
| 20 | homeostat: its brightness target (0.40) is out of reach for this texture, so the brightness regulator keeps failing and rewiring every ~25 s while the other four settle. Lower it to settle, or keep it as the restless dimension | Ears, phase 6 | homeostat | open (taste) |
| 21 | Step changes are subtle in sound (an effector starts drifting elsewhere). Option: give each rupture an audible gesture (a cut, a re-voicing, a delay throw) so ruptures are the "most interesting moments" | Claude, phase 6 | homeostat / Phase 6.5 | open (taste) |
| 22 | test_pattern_cyber can touch the -1 dBFS ceiling (long tone + long noise + loud downbeat click together); the limiter catches it, but its levels could come down a little | Ears, phase 6 | test_pattern_cyber | open |
| 23 | Novelty search: reward distance from the archive too (not only from the living), so niches move to genuinely new sounds | Journal exp. 2 | Phase 6.5+ | open |
| 24 | Apply the periodic-window idea to cellular-automaton rules (class 2 vs class 3 vs Rule 110) | Journal exp. 3 | Phase 6.5+ | open |
| 25 | Phase 7 TouchDesigner feedback loop (TD analysis -> sensors, coupling, fake_td, TD guide) | you, before phase 7 | Phase 7 | done (2026-12-02) |
| 26 | Coupling wires into genomes, so organisms evolve how they listen to the picture (today: one shared set in config.toml) | brief; **you chose this direction** (2026-12-02) | Phase 7+ | open: planned |
| 27 | Under a picture that keeps chasing, the damper holds a wire at about a quarter of its gain, re-damping every ~30 s as it recovers. Option: recover only after a quiet minute (fewer log lines) | Claude, Phase 7 test | Phase 7 | open |
| 28 | A wire only acts if the playing organism has a target for its sensor; few organisms target brightness or loudness, so the default wires aim at density, roughness, silence and novelty | Claude, Phase 7 | taste | open |
| 29 | Events ignore the harmony: organisms keep their own tuning root, so their tones can rub against the bed (e.g. g02718's 600-1000 Hz chords over the bed's 110 Hz chord). Option: retune organisms' pitched voices to the harmony's centre, live only | Claude, phase 8 A1 | after phase 8 step 3 | open (taste) |
| 30 | The bed fills organisms' own rests: g02718's on/off blocks become blocks over a continuous drone. Option: let the bed dip (not stop) in an organism's rest sections, so written rests still read as rests | Claude, phase 8 A1 | depth | decided 2026-12-03: keep as built. The bed already rides ~9 dB under the organism (smoothed ~3 s) and sinks to its floor (-36 dBFS) in longer rests; the user chose to keep it dipping, not filling |
| 31 | Depth layers are not genes: evolution shapes the events layer only. Later the pulse subdivision, bed brightness or texture density could be inherited and judged | Claude, phase 8 A1 | Phase 8+ | open |
| 32 | Organisms that carry their own delay effectors (delay_mix/feedback/time) now echo twice: their own delay, then the shared one. Option: let those effectors steer the shared delay instead | Claude, phase 8 A2 | depth | open (taste) |
| 33 | Space that breathes: longer reverb and more delay feedback in the releases, drier in the builds (follow the drifting set points of step 4) | Claude, phase 8 A2 | after step 4 | open (taste) |
| 34 | The chord cycle is the same six chords every time round (about 20 min). Option: draw a new cycle each time it returns home, or let the cycle drift one chord at a time | Claude, phase 8 A3 | harmony | open (taste) |
| 35 | The register set point moves the bed's voicing and the pulse only. Organisms have no register target (register is an effector their regulators move), so transposing them would fight their homeostasis and the harmony. Option: a pitch-centre sensor, so organisms can hold a register target that drifts | Claude, phase 8 A4 | homeostasis | open |
| 36 | /sb/trig/... are always 1, which an OSC In CHOP can't show twice in a row; the quickstart catches them with an OSC In DAT callback. Option: follow each 1 with a 0 a frame later (as the old CHOP mirror pulses did) for a CHOP-only patch | Claude, phase 8 B | TD contract | open (your call) |
| 37 | The drift also could steer the space (longer room and more echo in the releases), see 33, and the chord changes could land on the build's peaks | Claude, phase 8 A4 | depth | open (taste) |
| 38 | Ears live listen: at the end of a long listen, sending all its events back holds sonic-bin's interpreter (135 ms after a 5-minute listen, mostly the 25 Hz sensor streams; phase 8's levels add ~5% of the events). Only during Ears listens, but it could drop audio on a real device. Option: send the events in chunks, or thin the sensor streams | Claude, phase 8 final check | Ears | open |
