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
**Next:** compare 60 s against the liked tracks in `media/liked-songs/`.

## Goal loop (branch goal-loop/ambient), 5 Dec 2026

Each iteration: one change, the ambient world rendered for 60 s at seeds 1-3, `style_profile compare ambient` on each (gaps in units of the liked tracks' own spread, 0 = inside their 10-90% range; swell_lu ignored: a 60 s clip can't show a whole track's swell), Ears on seed 1.

### iter00: baseline
Clips: `renders/styles/ambient_iter00_seed{1,2,3}.wav`.

| feature | seed 1 | seed 2 | seed 3 | liked tracks (10-90%) |
|---|---|---|---|---|
| low_share (60-250 Hz) | 0.71 (+0.55) | 0.76 (+0.68) | 0.45 (0) | 0.17-0.52 |
| max_jump_db | 2.3 (-0.53) | 1.5 (-0.75) | 3.6 (-0.17) | 4.2-7.8 |
| low_correlation | 0.99 (+0.21) | 0.99 (+0.21) | 0.99 (+0.21) | 0.02-0.82 |
| width | 0.28 (0) | 0.25 (0) | 0.40 (+0.14) | 0.13-0.37 |
| sub_share (<60 Hz) | 0.00 (-0.02) | 0.00 (-0.02) | 0.00 (-0.02) | 0.01-0.57 |
| **sum of gaps** | **1.31** | **1.66** | **0.54** | |

Ears, seed 1: -15 LUFS, warm (brightness 514 Hz), 0.6 note starts a second, no beat, mono bass under a 0.28-wide top. The loudest tone is the drone at 82 Hz, then its octave (164 Hz) and fifth (124 Hz): 71% of the energy sits in 60-250 Hz and none below 60 Hz. The liked tracks put about 16% under 60 Hz and less in 60-250.

Not chased: low_correlation. Our bass is mono on purpose (it survives phone speakers and mono playback); the liked tracks' looser low end is not something to copy. Noted in docs/parked.md.
