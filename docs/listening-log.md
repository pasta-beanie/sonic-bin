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

### iter01: a sub-octave under the drone (kept)
**Hypothesis:** I think adding a pure sine an octave below the drone will close the low_share gap because the liked tracks keep about 16% of their energy under 60 Hz, while our drone put all its weight in 60-250 Hz.
**Change:** the drone adds a sine an octave down (0.7 of its root's level, no harmonics, same slow drift), only when that is at least 32 Hz (`SUB`, `SUB_MIN_HZ` in organism.py). Tried 0.8 (sub 31% of the energy, twice the tracks' typical 16%: likely heavy) and 0.55 (60-250 Hz still above range); 0.7 sits between.

| | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| low_share | 0.71 → 0.53 | 0.76 → 0.56 | 0.45 → 0.37 |
| sub_share | 0.00 → ~0.26 | 0.00 → ~0.27 | 0.00 → ~0.17 |
| max_jump_db | 2.3 → 2.0 | 1.5 → 1.1 | 3.6 → 3.5 |
| **sum of gaps** | **1.31 → 0.86** | **1.66 → 1.17** | **0.54 → 0.55** |

**Ears, seed 1:** brightness 514 → 388 Hz (darker, nearer the tracks' 265); sub 26%, low 53%, mid 17%. A steady 41 Hz band under the 82 Hz drone; it does not beat after the opening (depth 0.11, then 0.04). Clips: `renders/styles/ambient_iter01_seed{1,2,3}.wav`.
**Listen for:** a deeper floor under everything. On laptop speakers it will hardly show; on headphones it should feel fuller, not louder (the level is the same -15 LUFS). If it feels heavy, the knob is `SUB`.
**Tests:** all pass; style snapshots re-recorded (audio changed by the sub; events gained only its start). All 10 Pi genomes validate and play.
**Noticed for later:** steady bright lines at 5-7 kHz through the whole clip (a thin whistle?), and faint regular ticks above 16 kHz (~-60 dB).

### iter02: louder accents (reverted, then parked)
**Hypothesis:** I think louder accents will close the max_jump_db gap because the liked tracks' level jumps by 4-8 dB from one moment to the next and our bells were the only thing that could make such jumps.
**Change:** the ambient world's accent gain -2 → +1 dB (iter02), then → +3 dB (iter02b). Both reverted.

| | iter01 | iter02 (+3 dB) | iter02b (+5 dB) |
|---|---|---|---|
| max_jump_db s1 / s2 / s3 | 1.95 / 1.13 / 3.45 | 2.19 / 1.15 / 3.64 | 2.19 / 1.23 / 3.72 |
| width s3 (gap) | 0.40 (+0.13) | 0.42 (+0.23) | 0.44 (+0.30) |
| **sum of gaps** | **0.86 / 1.17 / 0.55** | **0.78 / 1.15 / 0.59** | **0.78 / 1.10 / 0.64** |

The sum fell on two seeds, but only through small low_share shifts; the gap it aimed at barely moved (0.2 dB at most) and seed 3 got wider than the tracks. Two attempts, so max_jump goes to docs/parked.md: the jumps in the tracks come from something other than bells.

### iter03: the pad up 3 dB in the ambient world (kept)
**Hypothesis:** I think a louder pad will close the low_share gap because seeds 1-2 put 53-56% of their energy in 60-250 Hz (the tracks: 17-52%) and only 13-17% in the middle, where the pad's chords sit (the tracks' median: 21%).
**First try, reverted:** the texture an octave lower (`REGISTER` 8 → 4), aimed at the steady 5-7 kHz lines. The gaps got worse on every seed (0.86/1.17/0.55 → 0.94/1.17/0.65: more weight in 60-250 Hz) and the lines stayed, because they aren't the texture's grains: they're the forest recording under it (with the bed off, the texture has no 4-8 kHz content at all).
**Change:** `gains_db` pad 0 → +3 dB in `sonic_bin/styles/ambient.py` (+1.5 tried first: 0.84/1.12/0.50; +3 better on every seed).

| | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| low_share | 0.53 → 0.51 | 0.56 → 0.55 | 0.37 → 0.39 |
| mid_share | 0.17 → 0.23 | 0.13 → ~0.19 | 0.34 → ~0.36 |
| width | 0.28 → 0.27 | 0.24 → 0.24 | 0.40 → 0.37 (+0.13 → +0.02) |
| max_jump_db | 1.95 → 1.95 | 1.13 → 1.40 | 3.45 → 3.45 |
| **sum of gaps** | **0.86 → 0.83** | **1.17 → 1.06** | **0.55 → 0.44** |

**Ears, seed 1:** -15 LUFS; brightness 388 → 406 Hz; sub 22%, low 51%, mid 23% (the tracks' median 21%). The spectrogram shows the pad's chords filling 250-1000 Hz from about 13 s on. The pad's tones flutter (165, 185, 332, 496 and 988 Hz pulse 1.5-8 times a second, depth ~0.9, after 25 s); that was the same before this change (iter01 measures the same), so it isn't new, but now it's 3 dB more present.
**Listen for:** the chords more in front, the drone a little less dominant. If the pad's shimmer (the flutter) bothers you, say so: it's a candidate for the next loop.
**Clips:** `renders/styles/ambient_iter03c_seed{1,2,3}.wav` (iter03 = the reverted texture octave, iter03b = pad +1.5 dB).

### iter04: the forest bed's insects (reverted twice, parked)
**Hypothesis:** I think taking the top off the forest recording will close the gap in brightness and high-band energy (ours 4-12% above 4 kHz, the tracks' median 0.2%) because the steady 4.5-7 kHz lines in every clip come from that bed alone.
**Attempt 1:** the field bed's band edge from 12 to 24 dB/oct (`dsp/field.py`). 4-8 kHz unchanged (the insects sit inside the band, below its 6 kHz top); sums 0.83/1.06/0.44 → 0.82/1.06/0.42. It didn't do what the hypothesis said, so reverted.
**Attempt 2:** the bed's top capped at 3.5 kHz (`FIELD_TOP_HZ` in organism.py). 4-8 kHz down 7-9 dB on every seed (s1 -16.2 → -24.7 dB of the total), width 0.27/0.24/0.37 → 0.24/0.22/0.34. Sums 0.83 → 0.84, 1.06 → 1.11, 0.44 → 0.29: fell on one seed only (low_share rose on seeds 1-2), so reverted by the loop's rule and parked.
**For Ben's ears:** `renders/styles/ambient_iter04b_seed{1,2,3}.wav` is the clip without the whistle. The metric is against it; your ear may not be.

### iter05: the drone 2 dB down in the ambient world (kept)
**Hypothesis:** I think a quieter drone will close the low_share gap because seeds 1-2 still put 73-80% of their energy below 250 Hz (the tracks' median: about 60%), and the drone is what's there.
**Change:** `gains_db` drone 0 → -2 dB in `sonic_bin/styles/ambient.py`.

| | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| low_share | 0.51 → 0.48 | 0.55 → 0.52 (+0.07 → 0) | 0.39 → 0.34 |
| sub_share | 0.22 → 0.18 | ~0.21 → 0.18 | ~0.12 → 0.11 |
| mid_share | 0.23 → 0.29 | ~0.19 → 0.24 | ~0.36 → 0.42 |
| width | 0.27 → 0.28 | 0.24 → 0.26 | 0.37 → 0.38 (+0.02 → +0.06) |
| max_jump_db | 1.95 → 2.26 | 1.40 → 1.64 | 3.45 → 3.55 |
| **sum of gaps** | **0.83 → 0.75** | **1.06 → 0.92** | **0.44 → 0.44** |

**Ears, seed 1:** -15 LUFS, crest 15 dB; brightness 406 → 505 Hz (the tracks' median 265, range 120-2330); sub, low and mid now sit within a few dB of each other through the clip instead of the bass on top. The drone's 82 Hz is still the loudest single tone (-20 dB). The pad's flutter is unchanged (as in iter03).
**Listen for:** the bass a touch lighter, the chords and the texture more in front. Seed 3 is now the brightest of the three (912 Hz) and slightly wider than the tracks.
**Clips:** `renders/styles/ambient_iter05_seed{1,2,3}.wav`.

### Loop summary (5 iterations)
Kept: iter01 (sub-octave), iter03 (pad +3 dB), iter05 (drone -2 dB). Reverted: iter02 (louder accents, max_jump parked), iter04 (forest bed's top, parked with clips for Ben).

| sum of gaps | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| iter00 baseline | 1.31 | 1.66 | 0.54 |
| iter05 | 0.75 | 0.92 | 0.44 |

What's left of the sums is the two parked gaps (max_jump 0.2-0.7, low_correlation 0.2, deliberately mono bass) and seed 3's width (+0.06).

### iter06: Ben's pick, iter04b (kept by ear, 5 Dec)
**Ben:** "iter04b is better than iter05, the muted drone sounds more like what i'm hoping for." His rating overrides the metric, which had reverted it.
**Change:** iter04b exactly: the forest bed's top capped at 3.5 kHz (`FIELD_TOP_HZ` in organism.py) and its band edges at 24 dB/oct (dsp/field.py); the ambient world's drone back at 0 dB (iter05's -2 dB undone), the pad stays at +3 dB. `ambient_iter06_seed*.wav` is sample-for-sample identical to `ambient_iter04b_seed*.wav`.
**What changed in the sound:** the steady insect whistle at 4.5-7 kHz is 7-9 dB quieter; the top is darker and a little narrower (width 0.24/0.22/0.34).

| sum of gaps | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| iter00 baseline | 1.31 | 1.66 | 0.54 |
| iter05 | 0.75 | 0.92 | 0.44 |
| **iter06 (kept)** | **0.84** | **1.11** | **0.29** |
| iter06b (iter06 + drone -2 dB, for comparison) | 0.71 | 0.97 | 0.22 |

The metric's remaining complaint on seed 2 is the bass share (0.56 against the tracks' top 0.52); Ben hears the darker balance as closer to what he wants.
**Tests:** all pass; ambient style snapshot re-recorded; the 10 Pi genomes validate and play.

## Goal loop 2 (from iter06, Ben's pick), 5 Dec 2026
Baseline: `renders/styles/ambient_iter06_seed{1,2,3}.wav`, sums 0.84 / 1.11 / 0.29.

### iter07: the pad's flutter (reverted twice, parked, clips for Ben)
**Hypothesis:** I think spreading the pad's copies by a fixed number of Hz instead of cents will take out the flutter (and lower the gap) because its tones pulsed 1.5-8 times a second (the higher the tone, the faster; lumen's copies are 14 cents apart) where the tracks' held tones barely move.
**Attempt 1 (`MAX_OFFSET_HZ` 0.6 in dsp/pad.py, Wash only):** every pad tone now beats 0.6-1.2 times a second (988 Hz: 8.0 → 0.6). Sums 0.84/1.11/0.29 → 0.91/1.27/0.40: the slow beating of copies panned apart reads as width (s1 0.24 → 0.37, s3 0.34 → 0.40) and the bass share rose. Reverted.
**Attempt 2 (cap 1.5 Hz: at most 3 beats a second):** pad tones 1.5-2.7 a second. Sums → 0.90/1.16/0.29: worse on two seeds, level on one. Reverted; parked.
**For Ben's ears:** `ambient_iter07_seed*.wav` (the slowest breathing) and `ambient_iter07b_seed*.wav` (in between) against `ambient_iter06_seed*.wav`.

### iter08: the drone's floor becomes a low rumble (kept)
**Diagnosis first (the max_jump park's "next idea"):** the liked tracks' level jumps come from their low end, not from bells. Between 50 ms moments their sub (<60 Hz) moves 8-14 dB and their 60-250 Hz 5-7 dB; ours moved 0.3 and 1-2 dB. Their sub is broad and noise-like (the strongest 2 % of its frequencies carry 3-7 % of its energy); ours was one pure 41 Hz sine (65 %).
**Hypothesis:** I think replacing the sine sub with band-passed noise will close the level-jump gap (and the parked low-end correlation gap) because a rumble's level moves from moment to moment and its left and right differ, like the tracks' low end.
**Change:** the drone's sub-octave sine (iter01) becomes a rumble: seeded stereo noise, left and right independent, band-passed 30-55 Hz (24 dB/oct), drifting and swelling with the drone (`RUMBLE`, `RUMBLE_BAND` in organism.py; `p.rumble()` in engine/piece.py plays field.noise() through the field bed's player). Calibrated on seed 1 (a 32-70 Hz band at level 10 left only 7 % under 60 Hz and pushed 60-250 Hz up).

| | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| max_jump_db | 2.0 → 3.35 | 1.37 → 3.26 | 3.9 → 3.8 |
| low_correlation | 0.99 → 0.39 | 0.99 → 0.40 | 0.99 → 0.40 |
| low_share | 0.53 → 0.51 | 0.56 → 0.54 | 0.41 → 0.40 |
| **sum of gaps** | **0.84 → 0.23** | **1.11 → 0.31** | **0.29 → 0.11** |

**Ears, seed 1:** -15 LUFS, crest 15 dB, brightness 260 Hz (the tracks' median 265); sub 25 %, low 51 %, mid 22 %. The spectrogram shows a broad, moving floor at 25-60 Hz where the thin 41 Hz line was. The limiter touches 0.002 % of the samples (as seed 3 already did). Onsets as before (no new clicks).
**Listen for:** on headphones or a good speaker, a soft low rumble like distant air or a room, moving a little, instead of a steady hum under the drone. On a phone or laptop nothing changes (they don't play under 60 Hz). Mono playback is safe: independent noise doesn't cancel.
**Clips:** `renders/styles/ambient_iter08_seed{1,2,3}.wav`.

### iter09: the 60-250 Hz band's stillness (two attempts reverted, parked)
After iter08 our sub moves like the tracks' (8.8 dB between 50 ms moments), but our 60-250 Hz still moves 1.6-2 dB against their 5-7: the drone's own tones are dead steady. The remaining level-jump gap (-0.11 to -0.26) lives there.
**Attempt 1, a "breath" on the drone's tones** (their level wavering ±3 dB, a sum of five sines at 2-9 Hz, same power on average): sums 0.23/0.31/0.11 → 0.00/0.04/0.00, the best numbers yet. **Rejected by ear-proxy, not by the metric:** Ears hears the 82 Hz drone pulsing 2.3 times a second at depth 0.75, a tremolo, against the brief (a soundscape, no pulse). The tracks' low tones move deeply but slowly (0.3-0.5 times a second); their fast low movement is noise-like. Clips kept as `ambient_iter09a_seed*.wav` in case Ben hears it differently.
**Attempt 2, the rumble reaching up into 60-80 or 60-110 Hz:** jumps 4.0-4.8 dB (in range), but the bass share overshoots (seed 2: 0.54 → 0.65-0.69); sums 0.34-0.39 / 0.40-0.48 / 0.00. Reverted.
**Parked:** the tracks have less energy in 60-250 Hz and more movement there; ours is a loud, steady tone. Closing it means trading drone tone for noise in that band, which reverses Ben's pick of the louder drone (iter04b over iter05), so it's his call, not the loop's.

### iter10: the texture up 2 dB in the ambient world (kept)
(Checked first: the faint regular ticks above 16 kHz sit ~66 dB under the music, far below hearing; nothing to fix.)
**Hypothesis:** I think a louder texture will close seed 2's bass-share gap because the middle is where the tracks hold more and the texture (grain clouds and the darkened forest) sits there, without touching the drone Ben chose.
**Change:** `gains_db` texture 0 → +2 dB in `sonic_bin/styles/ambient.py`.

| | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| low_share | 0.51 → 0.50 | 0.54 → 0.53 (+0.05 → +0.02) | 0.40 → 0.37 |
| max_jump_db | 3.35 → 3.43 | 3.26 → 3.25 | 3.80 → 4.01 |
| high_share | 0.016 → 0.019 | 0.024 → 0.027 | 0.042 → 0.046 |
| **sum of gaps** | **0.23 → 0.21** | **0.31 → 0.28** | **0.11 → 0.05** |

**Ears, seed 1:** -15 LUFS, brightness 282 Hz (tracks 265), sub 25 %, low 50 %, mid 24 %; 0.35 note starts a second. The forest whistle rose 0.7 dB (4-8 kHz: -24.8 → -24.1 dB of the total; before iter04b it was -16.2).
**Listen for:** the clouds a touch more present between the chords.
**Clips:** `renders/styles/ambient_iter10_seed{1,2,3}.wav`.

### iter11: the rumble ~2 dB louder (kept; listen for weight)
**Hypothesis:** I think a louder rumble will close the last level-jump gaps and seed 2's bass share because the moving noise then carries more of the low end and the steady drone tones less of it (as a share), without turning the drone down.
**Change:** `RUMBLE` 24 → 30 in organism.py (all worlds, the Pi's organisms too).

| | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| max_jump_db | 3.43 → 3.97 | 3.25 → 4.02 | 4.01 → 4.01 |
| low_share | 0.50 → 0.44 | 0.53 → 0.46 (+0.02 → 0) | 0.37 → 0.34 |
| sub_share | ~0.25 → 0.34 | ~0.26 → 0.35 | ~0.18 → 0.23 |
| **sum of gaps** | **0.21 → 0.06** | **0.28 → 0.05** | **0.05 → 0.05** |

**Ears, seed 1:** -15 LUFS, crest 14.9 dB, brightness 260 Hz; sub 34 %, low 44 %, mid 21 %; low end left/right 0.28. The limiter touches 0.008 % of the samples; no new clicks.
**Listen for:** a heavier floor on headphones (a third of the energy under 60 Hz; the tracks' median is 16 %, their range up to 57 %). If it's too much, iter10 is the same without it.
**Clips:** `renders/styles/ambient_iter11_seed{1,2,3}.wav`.

### Loop 2 summary
Kept: iter08 (the rumble), iter10 (texture +2 dB), iter11 (rumble +2 dB). Reverted and parked: iter07 (pad flutter; clips for Ben), iter09 (the low band's stillness; the breath pulsed).

| sum of gaps | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| iter00 (loop 1 baseline) | 1.31 | 1.66 | 0.54 |
| iter06 (Ben's pick, loop 2 baseline) | 0.84 | 1.11 | 0.29 |
| iter11 | 0.06 | 0.05 | 0.05 |

### iter12: the pad breathes slowly (Ben's pick, kept over the metric)
**Ben (5 Dec):** "I like iter07 and iter07b. Iter10 and iter11 are the same to me, both excellent."
**Change:** iter07's fixed-Hz spread of the pad's copies (`MAX_OFFSET_HZ = 0.6` in dsp/pad.py, Wash only) on top of iter11. The slower of his two picks, in line with his lean toward the softer, darker version.
**Ears (seed 1):** the pad tones pulse 0.6-1.2 times a second (988 Hz: 8.0 → 0.6, 332 Hz: 5.3 → 0.6); nothing else moved (the 82 Hz drone over the rumble measures as in iter11).

| sum of gaps | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| iter11 | 0.06 | 0.05 | 0.05 |
| iter12 | 0.12 | 0.06 | 0.18 |

The rise is all stereo width (s1 0.26 → 0.38, s3 0.35 → 0.40: slow beating of copies panned apart reads as width), as in iter07. Kept on Ben's ear; the metric guides, he decides. Style snapshots re-recorded (events unchanged, audio changed); all 10 genomes validate and play; tests pass.
Clips: `renders/styles/ambient_iter12_seed{1,2,3}.wav`.

### iter13: a Paulstretched bed under the drone (three variants; none kept by Ben's ear)
(Asked for as "iter12"; iter12 was already taken by the slow-breathing pad, so this is iter13 and its baseline is iter12 re-rendered as `ambient_iter13base_seed*.wav`: 0.12 / 0.06 / 0.18, as logged.)
**Hypothesis:** I think a Paulstretched bed made from our own sounds will give the 60-250 Hz band the tracks' noise-like movement because its random phases make a held chord's level waver like air, left and right apart, without turning down the drone.
**Change:** `sonic_bin/dsp/paulstretch.py` (Paul Nasca's algorithm, after beowulf-audio/ambient-gen; seeded; left and right with their own phases). A new `stretch` entry in the ambient world (`styles/ambient.py`, a second bed beside `bed`, which stays silent when the texture brings its own forest): our pad voice on the drone's root, fifth and octave (or a bell), 4 s stretched 12x with 0.35 s windows, band-passed 40-250 Hz, looped by FieldBed, following the drone's weather. Built on the drone's root, so the chord's drifts never clash with it. organism.py untouched.
Variants: **a** pad source at the forest's level (0.22); **b** bell source at 0.22; **c** pad source at 0.15 (-3.3 dB).
Measured movement of the 60-250 Hz band between 50 ms moments (median / 90th percentile): tracks 0.6-1.6 / 1.8-4.2 dB; iter12 0.38-0.43 / 0.95-1.20.

| seed 1 | iter12 | a | b | c |
|---|---|---|---|---|
| low band, 50 ms moves | 0.38 / 0.95 | 0.69 / 2.01 | 0.44 / 1.11 | 0.56 / 1.58 |
| max_jump_db | 3.92 | 4.01 | 3.95 | 3.83 |
| low_correlation | 0.28 | 0.26 | 0.27 | 0.27 |
| low_share | 0.46 | 0.51 | 0.49 | 0.49 |
| sub_share | 0.34 | 0.30 | 0.31 | 0.32 |
| width | 0.375 | 0.387 | 0.394 | 0.381 |
| crest_db / brightness | 15.1 / 258 | 15.1 / 241 | 15.2 / 252 | 15.1 / 248 |

| sum of gaps | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| iter11 | 0.06 | 0.05 | 0.05 |
| iter12 (baseline) | 0.12 | 0.06 | 0.18 |
| iter13a (pad, 0.22) | 0.15 | 0.03 | 0.21 |
| iter13b (bell, 0.22) | 0.19 | 0.07 | 0.22 |
| iter13c (pad, 0.15) | 0.17 | 0.00 | 0.18 |

a and c: the low band now moves like the tracks' (all three seeds; a: 0.67-0.70 / 1.86-2.19 dB) and the level jumps close on seed 2 (a 4.46 dB). The cost is width (+0.01-0.02 on seeds 1 and 3) and, in a, the bass share on seed 2 (+0.03). b adds width and hardly moves the band (its tones sit at the filter's top edge).
**Ears, seed 1:** no new clicks (a's one extra "click+tone" at 24.6 s is the first bell, the same 4.5 dB rise above 3 kHz as in iter12, labelled differently); no unwanted pulsing (beat 0.00 a and c, 0.03 b). The 82 Hz drone, which in iter12 measures a fast 6.5/s roughness (depth 97 %), becomes a slow 0.64/s sway in a (depth 74 %); **c turns it into 2.1/s (depth 68 %), close to iter09's rejected 2.3/s tremolo**; b leaves it as it was. Spectrogram (a): the thin 82 Hz line becomes a thicker, softly smeared band, with the fifth (123 Hz) and octave (164 Hz) faintly beside it; nothing above 250 Hz changes. Crest and brightness no worse.
**Listen for (headphones):** in a, the drone no longer a hard steady hum but a soft, slowly swaying chord under it, a little wider; is the drone still the drone you chose? In c, the same but thinner; listen for a 2-a-second flutter in the bass. b: little to hear.
**Clips:** `renders/styles/ambient_iter13{a,b,c}_seed{1,2,3}.wav` against `ambient_iter13base_seed{1,2,3}.wav`.
**Ben (5 Dec, headphones):** "None." He heard a very loud, pad-like sound saturating the top end, which none of the variants touch (the bed sits under 250 Hz), so it is in iter12 too. The low bed was reverted; Ben: "Why park Paulstretch? Just try something else", so it goes on in iter14.

### iter14: Paulstretch in the pad's range, a dark wash in place of some of the saw (three variants, for Ben's ear; not committed)
**Hypothesis:** I think a Paulstretched copy of our pad chord, cut above 1.5 kHz, will take the glare out of the top that Ben heard, because the stretch keeps the chord's colour but smears away the saw's shimmer and edges, and the saw can then be turned down without the pad getting thinner.
**Change:** the stretch slot holds several beds now, each going with the drone or the pad (its layer, weather and entry). The wash: our pad voice on the drone's root, fifth and octave, one octave up (164/246/328 Hz on seed 1), 12x, 0.35 s windows, 90-1500 Hz, on the pad's layer. Levels set so the pad range keeps today's total loudness. **d** saw pad -3 dB + wash 0.24 (half and half); **e** saw pad -6 dB + wash 0.30 (mostly wash); **f** e plus iter13a's low bed.

| sum of gaps | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| iter12 (baseline) | 0.12 | 0.06 | 0.18 |
| iter14d | 0.21 | 0.04 | 0.28 |
| iter14e | 0.26 | 0.17 | 0.36 |
| iter14f | 0.28 | 0.32 | 0.41 |

Nearly all of it is width (seed 3: 0.40 → 0.43-0.45): the wash's left and right are fully independent. Darker as aimed: brightness on seed 1 258 → 224 / 207 / 201 Hz. The top, share of the whole (three seeds' mean): 0.7-1.4 kHz -11.0 → -12.4 / -13.3 / -13.7 dB; 1.4-2.8 kHz -12.9 → -13.5 / -13.9 / -14.3; above 2.8 kHz under 1 dB less.
**Ears, seed 1:** no unwanted pulsing (beat 0.01-0.02), no new clicks. d: the pad tones beat as before (165 Hz 1.35/s, 185 Hz 1.2/s). **e: a 329 Hz tone flutters 2.35/s (depth 90 %), and f: 247 Hz 2.84/s and 660 Hz 2.58/s**, the iter09 tremolo range: the wash's random phases, once it's the louder half. A steady tone near 1.6 kHz stays at -20 dB in all three: **it comes from the accents layer** (soloed: the accents alone make all of it at that frequency; the pad nothing), today's accents organism plays reversed swells, which may be the "very loud pad" Ben heard.
**Listen for (headphones):** d against today: the pad's chord softer and rounder, a little less glassy, a touch wider; e and f: listen for a quick flutter in the chord. And `ambient_iter12_no_accents_seed1.wav`: if the loud high sound is gone there, the fix is in the accents, not the pad.
**Clips:** `renders/styles/ambient_iter14{d,e,f}_seed{1,2,3}.wav`, `ambient_iter12_no_accents_seed1.wav`, against `ambient_iter13base_seed{1,2,3}.wav`.

### iter15: the pad itself, darker saw or a stretched wash in its place (for Ben's ear; not committed)
**Ben (5 Dec, headphones, after the "take one part out" clips):** "the pad is the culprit. man is it annoying to listen to."
**Hypothesis:** I think the pad's glare comes from the saw's upper harmonics and its high chord note, so a darker saw, or a Paulstretched wash of the same chord in its place, will take the annoyance out without losing the pad's slow breathing.
**Variants:** **g** the saw pad darker (`bright` -0.4 in the ambient world: its low-pass from ~9x to ~3.6x each tone), level as today; **h** g's darker saw -3 dB + the wash (0.8 s windows) half and half; **i** no saw pad, the wash alone (level matched to today's pad). i fluttered 2.7-6.3/s: the source's three detuned copies beat inside the stretch. So: **j** the wash from one copy of each tone (flutter gone: every tone 0.7-0.9/s) but far too wide (width 0.51, sides uncorrelated, 8 sudden stereo flips); **k** j with the wash's sides narrowed (width 0.35).

| sum of gaps | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| iter12 (today) | 0.12 | 0.06 | 0.18 |
| g (darker saw) | **0.09** | **0.04** | **0.17** |
| h (darker saw + wash) | 0.14 | 0.04 | 0.30 |
| i (wash only, 3 copies) | 0.20 | 0.23 | 0.45 |
| j (wash only, 1 copy) | 0.63 | 0.45 | 0.22 |
| k (j narrowed) | 0.21 | 0.14 | **0.05** |

Top of the spectrum, share of the whole (3 seeds' mean; the clip with no pad at all for scale, seed 1): 0.7-1.4 kHz today -11.0, g -11.7, h -12.9, i -14.5, no pad -14.1 dB; 1.4-2.8 kHz -12.9 / -13.4 / -13.8 / -14.3 / -14.2. Brightness, seed 1: 258 → g 227, h 206, k 191 Hz.
**Ears, seed 1:** g: the saw's harmonics thin out but its high chord note stays (987 Hz, -24 dB, as today): darker, not gone. No new pulsing anywhere (beat 0.00-0.01). h: one wash tone moves 1.9/s. k: no saw at all, every pad tone sways 0.4-1.05/s (the tracks' held tones: 0.3-0.5); leans left (mean pan -0.13, FieldBed's slow drift) and 11 sudden stereo flips: both fixable if Ben likes where it goes.
**Listen for (headphones):** g: today's pad with the glare filed off, is it still annoying? k: no saw pad at all, a dark, slowly swaying chord instead; does it still feel like a pad, and does the left lean bother you?
**Clips:** `renders/styles/ambient_iter15{g,h,i,j,k}_seed{1,2,3}.wav` against `ambient_iter13base_seed{1,2,3}.wav`.
**Ben (5 Dec): "k".** Kept, and cleaned up before committing:
- *Centred:* the wash no longer drifts left and right like the forest (FieldBed's drift is now a setting, 0.35 as before for the forest and rumble; 0 for the wash): mean pan -0.13 → -0.04.
- *Stereo made with the phases:* instead of narrowing independent sides afterwards, the right's phases are the left's plus a small random offset (`spread` 0.15). Width 0.37, as today. Ears still counts 14 sudden stereo flips on seed 1 (today 1), whatever the spread (0.35: 13, 0.15: 14, 0.05: 13). They aren't the wash moving: today's clip without the pad already has 6 (the saw pad was the steady wide layer that held the image), and the wash's slow, deep sway swaps the centre (wash) and the sides (clouds) as it swells. Left as it is: Ben chose it by ear.
- *Live-safe:* the wash (0.25 s to build) is built when a drone is made (`new_node`/`make_node`: the main thread, for every world with a wash) and kept (the last 4, ~16 MB each); the audio thread only looks it up, and builds in the background if one is ever missing.

| sum of gaps | seed 1 | seed 2 | seed 3 |
|---|---|---|---|
| iter12 | 0.12 | 0.06 | 0.18 |
| iter15 (k, kept) | 0.11 | 0.19 (bass share +0.11) | 0.02 |

**Ears, seed 1:** -15 LUFS, crest 15.0 dB, brightness 191 Hz (was 258; the tracks' median 265); sub 31 %, low 53 %, mid 15 %, high 1 %. The pad's tones at 164/246/329 Hz sway 0.9-1.5 times a second; no unwanted pulsing (0.01), no new clicks (1 click+tone, was 3). Style snapshot re-recorded (ambient only; the other three worlds bit-identical); 234 tests pass.
**Clips:** `renders/styles/ambient_iter15_seed{1,2,3}.wav`.

### iter16: the finish stage, true-peak safe, loudness from the references (Ben's pick: c, -18.8 LUFS)
**Hypothesis:** I think a true-peak-safe finish with a loudness target taken from the references, instead of a fixed -15 LUFS, will keep the clip's dynamics closer to the liked tracks without any risk of overs, because today's limiter only sees sample peaks and the fixed target pushes quieter seeds up into it.
**Change (tools/safe_render.py; render_styles gets `--lufs` and prints the limiter):** the limiter's detector looks at the signal oversampled 4x (ceiling -1.0 dBTP); check() reports the true peak and checks loudness within 1 LU of the chosen target; finish() reports the limiter's work (most and mean gain reduction, share of the time it takes off more than 0.1 dB). The default stays -15 LUFS (the Pi's phone clips use it too). No master EQ. The references' loudness is in `profiles/ambient.json` ("loudness"; style_profile make writes it from now on): ambient1 -16.48 LUFS as a whole, ambient2 -21.32; over the profile's 120 s windows median -18.8 (p10 -37.2, p90 -16.2: ambient2 has long quiet stretches). New tests: tests/test_safe_render.py (a tone whose samples miss its peaks reads 3 dB higher in true peak; after finish() it's <= -1 dBTP).
**Found first:** the iter15 clips go over in true peak by up to 0.1 dB (seed 3: -0.9 dBTP, sample peak -1.0).

| seed 1 / 2 / 3 | a: -15 LUFS (today) | b: -16.5 (ambient1) | c: -18.8 (reference windows' median) |
|---|---|---|---|
| true peak, dBTP | -1.01 / -1.0 / -1.01 | -1.89 / -2.4 / -1.01 | -4.19 / -4.7 / -2.71 |
| limiter, most / mean dB | 0.62 / 0.012; 0.1 / 0; 2.1 / 0.017 | 0 / 0; 0 / 0; 0.6 / 0.011 | idle on all three |
| limiter working | 0.5 % / 0 % / 1.4 % | 0 / 0 / 0.4 % | 0 |
| crest, dB | 15.0 / 15.1 / 16.1 | 15.6 / 15.2 / 17.6 | 15.6 / 15.2 / 18.2 |
| loudness range, LU | 7.8 / 7.1 / 5.6 | 7.8 / 7.1 / 5.6 | 7.8 / 7.1 / 5.6 |
| **sum of gaps** | 0.11 / 0.19 / 0.02 | 0.11 / 0.19 / 0.02 | 0.12 / 0.19 / 0.02 |

The hypothesis holds only in part: the limiter works little even at -15 (at most 1.4 % of the time), so the loudness range doesn't move; what it does take is the loudest moments: seed 3's peak 2 dB, seed 1's 0.6 dB (crest 16.1 → 18.2 and 15.0 → 15.6). The profile's features don't change with level, so the sums are the same.
**Ears (seeds 1 and 3):** the same swell (7.8 / 5.6 LU), calm and no pulsing in all three; healthy. In c Ears counts fewer soft note starts (seed 1: 17 → 15) because its onset detector has a fixed floor, not because anything changed.
**Tonal balance (no master EQ):** the gap left is seed 2's bass share (+0.11 since iter15: the saw pad's middle is gone); for a source-level iteration, e.g. the wash a little louder or reaching higher.
**Listen for (headphones, level matched):** at matched level the only difference is the peaks: `ambient_iter16a_seed3_matched.wav` and `ambient_iter16b_seed3_matched.wav` are a and b turned down to c's -18.8 LUFS; against `ambient_iter16c_seed3.wav`, do the loudest bells hit a touch harder in c? At their own levels: b and c are quieter (1.5 and 3.8 dB), on a phone c may feel small.
**Clips:** `renders/styles/ambient_iter16{a,b,c}_seed{1,2,3}.wav`, `ambient_iter16{a,b}_seed3_matched.wav`.
**Ben (5 Dec): "c (-18.8)".** Kept: ambient renders now aim at their references' median loudness (render_styles reads it from `profiles/ambient.json`; the other worlds and the Pi's phone clips stay at -15 LUFS). Re-rendered with no option, `ambient_iter16_seed{1,2,3}.wav` are bit-identical to the c clips; 238 tests pass. The mastered track: `renders/styles/ambient_iter16_seed1.wav` (-18.8 LUFS, true peak -4.2 dBTP, the limiter idle).

### iter17: a third reference ("Edge of the Universe") and a walking bass (Ben's pick: off)
**Reference (Ben, 5 Dec: "add as a reference"):** `My Soundscape for Sleeping at the Edge of the Universe` (36 min, `renders/overnight-2026-12-05/reference/edge_universe.wav`) joins ambient1 and ambient2 in `profiles/ambient.json` (10 windows). Ears on three 60 s pieces of it (5, 17, 30 min): very dark (brightness 103-126 Hz), ~70 % of the energy under 60 Hz, all tone and no noise, a mono low end (correlation 1.00), 0.1-0.3 note starts a second; its bass steps between three low notes (~31, 46, 62 Hz: root, fifth, octave) every 5-11 s, each throbbing ~0.9 times a second. The yardstick widens (Ben: more references are coming, so that's fine): median brightness 265 → 120 Hz, sub share 0.16 → 0.57, swell 13 → 4.2 LU; the loudness target -18.8 → -16.2 LUFS (the track is -12.7 as a whole), so ambient renders now come out 2.6 dB louder. style_profile measures a whole track's loudness a minute at a time now (it loaded all 36 min at once, ~1.6 GB; identical on ambient1 to 1e-12 dB; tests/test_style_profile.py).
**Hypothesis:** I think a bass that walks between the key's root, fifth and octave under the drone, one tone gliding and never two overlapping, will bring the reference's sense of slow movement and weight, because that moving low note is the new track's most distinctive feature and our low end is a static rumble.
**Change:** a new held voice, `dsp/drone.py Walk` (a sine with a soft octave, mono, its phase kept from block to block so it can glide; a slow throb on its level), played by the drone part when the world has a `walk` (Style.walk): the drone's octave down, a new note every 5-12 s, a 0.6 s glide, throb 0.9/s at depth 0.5. Only the ambient world has one. (The drone's earlier chord-following crossfade beat roughly, two low tones a step apart: one gliding voice can't.)

| seed 3 | off | level 1, 1.5 s glide | level 3, 0.6 s | **level 5, 0.6 s (candidate)** |
|---|---|---|---|---|
| brightness, Hz | 299 | 284 | 198 | 140 |
| sub / low / mid share | 20 / 48 / 28 % | 22 / 49 / 26 % | 31 / 51 / 16 % | 37 / 53 / 9 % |
| low-end L/R correlation | 0.33 | 0.40 | 0.68 | 0.84 |
| crest, dB | 17.3 | 17.2 | 16.5 | 14.9 |
| sum of gaps (new profile) | 0.1 | | 0.2 | 0.2 |

**Ears:** at level 1 the bass is buried in the rumble (no tone found at 41 Hz); at 5 it's the loudest part, stepping 41 / 62 / 82 Hz on the spectrogram as the reference does; calm, no pulsing (beat 0.01), healthy, the limiter barely works. Everything sits inside the wider yardstick, so the gaps can't choose between them: the ear decides. With the mix loudness-matched, the louder the bass the quieter the pad and bells (mid share 28 → 9 %).
**Listen for:** is the walking bass the new track's weight, or does it crowd the rumble you like? Does level 5 bury the pad?
**Tests:** 251; the ambient snapshot re-recorded on purpose (the other three worlds bit-identical); TestLiveTap failed once under the full suite's load and passes alone (known flaky).
**Clips:** `renders/styles/ambient_iter17off_seed3.wav` (no bass), `ambient_iter17_seed3.wav` (level 1), `ambient_iter17L3_seed3.wav`, `ambient_iter17L5_seed3.wav`.
**Ben (5 Dec): "Off."** The walking bass is out again (code reverted, parked in docs/parked.md); the reference stays. Kept: the third reference in `profiles/ambient.json` and style_profile's minute-at-a-time loudness. Ambient renders now aim at -16.2 LUFS (the new references' median). The clip of record: `renders/styles/ambient_iter17b_seed3.wav`, re-rendered after the revert: bit-identical to `ambient_iter17off_seed3.wav`.


### iter18: the bell, softer (Ben: "the bell that plays in the second half is too sharp. Dampen it quite a bit."; kept: "Yes, commit it")
**Found first:** the accents organism (frost) strikes a glassy bell, octave 3: three in the clip (26, 34, 46 s; seed 3), fundamentals 1.6, 2 and 4 kHz, partials up to ~11 kHz, full level within 0.5 ms (the strike). The sparkles up to 16 kHz at 34-37 and 46-48 s aren't the bell: they stay with the accents muted (the texture's grains).
**Change:** a world setting, `Style.bell` (attack_ms, top_hz, db), passed to any accent that strikes a bell; the Bell voice gets a raised-cosine attack and leaves out partials above top_hz. The ambient world: 200 ms, 3 kHz, -6 dB (b). Other worlds, and bells with no setting, are bit-identical (new tests/test_bell.py; style snapshots unchanged: their founders strike no bell).

| seed 3 | before (iter17b) | a: 80 ms, < 4 kHz, -3 dB | **b: 200 ms, < 3 kHz, -6 dB (kept)** |
|---|---|---|---|
| energy over 8 kHz, 33-38 s / 45-49 s | -46 / -35 dB | | -59 / -55 dB (no bell at all: -58 / -58) |
| energy over 10 kHz, whole clip | 0.16 % | 0.00 % | 0.00 % |
| note starts heard | 30 | 24 | 25 (none at the 34 and 46 s bells) |
| brightness, Hz | 299 | 306 | 294 |

**Ears:** each bell is now one soft tone with no strike; the rest of the mix measures the same (loudness -16.2 LUFS, crest 17.2 dB, calm, no pulsing). Still there: the 46 s bell's tone sits at 4 kHz, a pure high note, quieter.
**Tests:** the ones covering the change (test_bell, test_ambient_voices, test_styles, test_style_regression, test_nodes: 23, all pass). They caught that the pluck shares the bell's render: fixed, plucks unchanged.
**Clips:** `renders/styles/ambient_iter18_seed3.wav` (= b), `ambient_iter18a_seed3.wav`; before: `ambient_iter17b_seed3.wav`.

### iter19: the bell, much quieter (Ben: "still much too loud"; kept: "That's good. Keep it like that.")
**Found first:** iter18's -6 dB hardly reached the note: with the partials above 3 kHz gone, the fundamental takes their share of the bell's level. Measured in a narrow band around each bell's note against the same render with the accents muted, the bells sat +15, +17 and +13 dB over the mix (26 s at 1.6 kHz, 34 s at 2 kHz, 46 s at 4 kHz), as loud as before iter18.
**Change:** the ambient world's bell at -18 dB (was -6); strike and top as iter18.
**Ears:** the bells now sit +6, +7 and +4 dB over the mix, faint lines on the spectrogram; the rest measures the same (-16.2 LUFS, brightness 258 Hz, calm).
**Tests:** none run: a number in the world file (test_styles and the snapshots don't cover the ambient bell's level).
**Clip:** `renders/styles/ambient_iter19_seed3.wav` (= the iter19a Ben heard, bit-identical).

## 5 Dec 2026, 23:23-23:57: live listening session with Ben (nodes, ambient world, Pi's population)

Ears listened live in 45 s chunks (`ears/sessions/*_live_01` to `_live_39`, plus `_blind_01`): 30 min, 73 organism swaps (one every ~25 s), 38 chord changes, 0 dropouts. Ben's verdict: "overall way too high pitched ... very few ambient relaxing moments."

**Satisfying**
- 23:42 "relaxing" (36.7 Hz aeolian; drone a00720, texture a00713) and 23:44 "dorian on 41 Hz" (saved: `evo/combos/ambient/20261205-234432.toml`; texture a00557 low, soft shimmer 0.3, field recording "suburban" under it). Ears: brightness 180 Hz, no treble, swell 0.94-1.00 (best of the night), widest image (0.41).
- the deep drone (a00707: on its 49 Hz root, octave 0), slow fade-ins, the rumble floor, clean signal throughout.

**Would modify**
1. Texture too high: five reactions ("way too high", "even worse", "too sharp as usual", "almost unlistenable"). Its pitch is root x 8 x 2^octave; 36/64 organisms carry octave 1, shimmer up to 0.6 adds a copy above 2.5 kHz. The same key can be lovely or unlistenable: a00713 (a00550's texture) on 36.7 Hz sat at 290-590 Hz; on 65 Hz the same genes go past 1-2 kHz. Rejected clouds came back in children four times (a00340 -> a00703; a00696 -> a00690; a00701 -> a00727 -> a00731): votes judge whole organisms, so a bad texture rides along.
2. Accents: bells too frequent (~3/min), and plucks are ~18 dB louder than bells: the world's bell softening applies only to timbre "bell" (`organism.py:333`).
3. Key changes: a new drone brings its own root; old and new keys overlap for the 8 s crossfade (247 vs 233 Hz, a semitone, at 23:27). Roots range 36.7-73.4 Hz, a few off the semitone grid.
4. Drone "a bit too loud; I want a low-pass on it": its 2nd-4th harmonics (165-494 Hz) were the loudest steady tones; the drone has no filter.
5. The pad is muted (-60 dB, iter15) in the ambient world, so pad votes judge something unheard.
6. Too little variation: drone 25 distinct of 70 (top one in 13 organisms), texture 35, room 26; 3 founders behind most of the pool.
7. UI: "make it clear which organism is playing": ids are only in the More drawer; one organism can play any role.

**Taste pattern (Ears)**: the overall brightness doesn't separate likes from dislikes; the highest loud steady tone does: disliked 2.3-7 kHz, liked 0.6-1 kHz. That rule matches 11 of Ben's 15 reactions (dislikes 9/11, likes 2/4). Blind call 1: right.

**Votes**: Ben -12 on a00701 (texture), -10 on a00696; Claude, at Ben's request via the page, -5 on a00703 and -10 on a00727; Claude's own (`by: claude`) -1 each on a00715, a00732, a00731.

## 6 Dec 2026, 10:12-10:24: live session with Ben, Claude calls a verdict each minute (nodes, ambient world, Pi's population)

Ears listened live in 45 s chunks (`ears/sessions/*_s6_01` to `_s6_14`): 12 min, 3 swaps, 0 dropouts. Each minute Claude gave a verdict from Ears (sharpness, share at 2-5 kHz, highest loud steady tone) and Ben said whether he agreed.

**Agreement: 8 of 10.** Both misses were predictions from the genes before the sound was heard: texture a01415 (octave 1, shimmer 0.21: "borderline"; Ben: "good"; Ears then measured the darkest minute, 0.35 acum) and accents a01400 (pluck, 3/min, octave 2: "dislike"; Ben: "sparse, but I actually like them, good loudness"; Ears: one pluck in 45 s at velocity 0.03). On measured sound, no disagreement.

**Satisfying**
- 10:20-10:24, drone a01405 (36.7 Hz, octave 0, 12 s fade-in) + texture a01415 (300 ms grains, ~5/s, 13 s cloud) + accents a01400 (rare soft plucks): 0.35-0.42 acum, 0-1 % at 2-5 kHz, brightness 122-180 Hz. Ben: "darker and calmer", "like", "me too".
- 10:12-10:15 (drone a01089, texture a00817): calm at 0.50-0.53 acum. Ben: "it's calm".

**Would modify**
1. Static: at rate 0.5 each organism lives 183-250 bars (12-16 min); no swap for 8 min, and the accents made one sound a minute. Ben: "getting static" by minute 4. The slider to 0.7 cut lives to 113-154 bars (~8-10 min); the first swap came at 10:20. Calm wants slow change: a swap every 2-4 min, or rare events inside a long life.
2. Loudness drop on the swap: -21 to -27 LUFS when the quiet drone (level 0.08) faded in; it filled to -25.

**Claude's rules, revised**: judge accents by measured loudness and rate, not timbre (a pluck can be a rare soft one); long slow grains keep an octave-1 texture dark; 0.50-0.53 acum still sounds calm to Ben (the 0.45 like line is strict).

**Votes** (Claude, half weight): +1 a00817 (texture), +1 a01405 (drone), +1 a01415 (texture), +1 a01400 (accents). The first three counted on the Pi; the last was sent at close.

## 6 Dec 2026, 14:20-15:30: goal loop, smooth swaps (silent sessions on the Mac, Pi's population)

Goal: a swap should not drop the mix (this morning: -21 to -27 LUFS when a quiet drone came in). Measure: `python -m sonic_bin.tools.swap_dip <Ears sessions>`, the median short-term loudness in the 20 s before a swap against the lowest point in the 30 s after it; target under 2 LU on every swap. Each run: 12 min silent at rate 1.0 (`run.py --device none --no-gui --no-keys --seconds 720 --rate 1.0`) with `live_judge --dry` beside it. On this morning's sessions the measure found the drop: 10.6 LU (texture and drone together), settling 6-7 LU lower.

| run | swaps | median dip | worst | over 2 LU | calm chunks | loud tone > 1.5 kHz |
|---|---|---|---|---|---|---|
| baseline | 10 | 2.6 LU | 5.8 | 7 | 36 % | 0 % |
| round 1: a newcomer starts at the old one's level (within 6 dB), drifts to its own over 60 s | 10 | 2.7 | 12.3 | 6 | 43 % (all in one quiet stretch) | 0 % |
| round 2: the part leaving fades out over the newcomer's own attack (up to 20 s), not 8 s | 10 | 2.2 | 7.7 | 5 | 36 % | 0 % |

- **Round 1 reverted.** The worst was a quiet texture (a01671) that held the mix ~12 LU down for 3 min: matching by genome level can't see that.
- **Round 2 kept (Ben, by ear, 6 Dec).** The late dips (+24 to +28 s) followed newcomers with slow attacks (drone 12-13 s, pad 12 s); swaps to fast attacks barely dipped (0.7, 0.0). No roughness from the longer overlap of two drones (Ears' beating under 250 Hz: slow, 0.8-2 a second, as before).
- **Not chased:** the dips that remain are mostly a quieter newcomer, a level that stays. Those are also the darker, calmer stretches Ben liked this morning, so a loudness floor would take them away. Round 3 was not run.
- Clips: `renders/swaps/` (baseline and round 2, drone and pad swaps).

## 8 Dec 2026: blind votes on the 7 Dec day-session sets (vote page, key hidden until voted)

The six sets under `renders/day-2026-12-07/` (see `docs/overnight/2026-12-07-day-session.md`), each played through the blind vote page from a `vote/` folder beside it. Votes here teach nothing: they reach neither the population nor the Pi.

### The long take (`6_long_take`, 2 clips of 6 min, lineup A, seed 17)

| clip | what it was | Ears total | Ben | comment |
|---|---|---|---|---|
| A | the world as it is today | 0.90 | + | |
| B | the bowed resonator pad heard at -10 dB, the world's wash lowered (0.22 to 0.13) | 0.87 | + | "relaxing" |

- **Ben liked both.** The new pad voice held for six minutes without putting him off, and it drew his one comment. Ears prefers the original by 0.03, mostly on swell.
- **Not a preference yet.** Two pluses do not say which he would keep, so nothing was switched on. The pads set (`3_pads`) compares the two ways a pad can be heard and is the one that would decide.
- Not yet voted (8 Dec): `3_pads`, `5_couple`, `2_sketches_mix`, `1_sketches_solo`, `4_lineage`.

### The pad stays on (Ben, 8 Dec: "Keep the pad on")

Asked whether to keep clip B's pad in the live world or leave the world as it is, Ben chose the pad.

- **On this Mac only**, in `config.local.toml` (git-ignored): every pad plays in the bowed resonator voice at -10 dB, and the world's wash comes down from 0.22 to 0.13.
- **Checked:** one minute of lineup A, seed 17, rendered through the new setting is sample for sample the clip he voted on (difference 0). With the setting absent the sound is unchanged (the style regression test passes).
- **New world setting:** `pad_source`, the voice of any pad whose genome brings none (`sonic_bin/styles/base.py`). A pad with its own `[source]` keeps it.
- **Not changed:** the world file itself, `config.toml`, the Pi and the radio. The Pi still judges pads with the pad silent, and radio listeners still hear the world's wash. Taking the heard pad there is a production change and waits for Ben.
- **Follows from it:** the habitat page now counts the pad as heard, so votes on a pad are accepted and go to the Pi's population like any other vote. They judge the pad's own chords, brightness and width in the bowed voice, which the Pi cannot yet reproduce.
- Not verified by ear live: the check was an offline render through the same group and engine code.

### The heard pad goes to the Pi (Ben, 8 Dec: "Take it to the Pi")

- **The world itself now carries it** (`sonic_bin/styles/ambient.py`): the pad at -10 dB in the bowed resonator voice, the wash at 0.13. The Mac's private block from the entry above is gone; the Mac, the Pi and the radio play one world again.
- **Checked:** lineup A, seed 17, one minute in the shared world is sample for sample the clip Ben voted on (difference 0). The world's regression fingerprint was re-recorded on purpose: this is a sound change.
- **Judging:** fitness is now `s4p` (the same rules, the pad heard), so the Pi listens again to its living organisms once at the restart and newborns compete on the same terms. Until now a pad's genes could not be heard in judging; from here they can.
- **Votes:** the pad is no longer a silent part, so it takes votes, kick-outs and save votes from Ben, and votes from radio visitors, like the other three. No weight or limit changed.
- **Radio:** fours rendered from now on carry the heard pad. Those already on air stay as they are until they rotate out (one new four every 40 minutes).


## 8 Dec 2026: three loops (homeostat inside the mix, quorum between voices, weather across generations)

Three ways for sonic-bin to organise itself were built today, each behind a switch, all off. This note is how they sit together. What was measured is marked as measured; the rest is reasoning and is marked as such.

**Each loop, and what was measured**

- **Homeostat (seconds to minutes, inside the mix).** Each part has a safe range of loudness and brightness, taken from Ben's saved four of 5 Dec. Out of range for 45 s, its level, room send and coupling jump to random values. Measured: with the pad pushed 9 dB up, two of four runs settled by themselves within two minutes (the pad back from -24 to -36 dB, the mix's low-mid share from -1.7 back to -5.7 dB); two missed three times and fell back to a swap that could not help. Ears found no clicks at any rewire.
- **Quorum (tens of seconds to minutes, between voices).** Each part hears the others and its own lingering signal, and comes in or backs off by its two genes. Measured over 10 minutes on one four: 9 arrangement changes among the held voices against 0 with it off, states of 23 to 90 s, the pad and the texture taking turns over the drone. Hearing only the others, as first designed, gave 1 change: the pad left at 2:08 and never came back.
- **Weather (days, across generations).** Votes feed a nutrient field that decays; a dry run only. Measured on the real votes of 5 to 8 Dec: the Pi breeds about 1,400 organisms a day, so the living are 15 to 55 steps down the family tree from anything Ben voted on; the big family would fade (its ancestors were mostly disliked) and one organism would go dormant.

**How they interact**

- **Homeostat and quorum (built and tested).** A part that has backed off by its own quorum choice is not judged by the homeostat: quiet by choice is not a fault. Both act on the same fader, so the group multiplies them: the homeostat's level times the quorum's gain.
- **Quorum and the homeostat's ranges (reasoning, not measured).** The ranges were measured with every part always in. With quorum on, the mix is thinner by design, and the old steward's "too still" measure has not been checked against it. The two have not been run together for a long session.
- **Quorum and weather (reasoning).** The quorum genes are inherited like any other, but the Pi cannot hear them while the switch is off in its judging, so nothing selects them: they drift. If the nutrient field goes live, votes on fours heard with quorum on would be the first selection those genes feel.
- **Weather and the homeostat (reasoning).** A swap made by the homeostat's last resort draws from the living. If the field goes live, dormant organisms would not be drawn, so the weather would decide who the steward can audition.
- **The time scales nest.** A rewire settles in a minute or two, a voice's phrase lasts about a minute, a vote's food halves in three days. Nothing was seen to fight across scales, but only the first pair has been tested together.

**Not verified by ear.** Every result above is from offline renders and Ears. Ben accepted each feature on the reports; none has run in a live set.
