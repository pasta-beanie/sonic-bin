# Listening log

One entry per session (CLAUDE.md): the clip rendered, what changed, and what Ears reports against the reference.

## 5 Dec 2026: the ambient instrument, first look

**Clip:** `renders/styles/organic_rain_s4final_seed3.wav` (organic rain, seed 3, 90 s).
**What changed:** sonic-bin became a four-part ambient soundscape (drone, pad, texture, accents) in four worlds; the pad keeps above 130 Hz, the drone holds the key's root, and the low end of the room is mono.
**Ears:** −15 LUFS, peak −2 dBFS, healthy. Warm (brightness ~1 kHz), wide on top with a mono bass (0.99), no beat, under one note a second. The drone's apparent pulsing comes from its fade-in and is gone after 30 s.
**Against the reference** (`style_profile compare ambient`, sum of gaps 0.7; all other features inside the liked tracks' range):
- smoother than the reference: the biggest level jumps are 3.3 dB (theirs 4.2–7.8);
- the bass is more mono than theirs (0.99 against 0.02–0.82): on purpose;
- it barely swells: 1.4 LU (theirs 3.9–22). Their figure is measured over whole tracks, so the next comparison should use a 60 s window of the reference;
- slightly more low-mid (55% against 17–52%), and no sub at all (theirs 1–57%).
**Next:** put the reference track in `examples/` and compare 60 s against 60 s.
