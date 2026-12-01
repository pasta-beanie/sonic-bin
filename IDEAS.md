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
