# Musical DNA of Ben's liked songs

6 Dec 2026. The six tracks in `media/liked-songs/` described the musical-dna way: six dimensions, techniques instead of names, then a short list of phrases. Nothing here names an artist. The songs themselves stay out of git.

**How it was measured.** Whole tracks: key and pitch profile, how often the harmony changes, tempo and pulse strength, the loudness curve split into tenths, band shares and stereo width (a one-off numpy script). A 60 s excerpt from the middle of each went through Ears, and Claude read its spectrograms. Key guesses are correlations against standard major/minor profiles, and tempi come from autocorrelation. Both are estimates, not transcriptions.

| Track | Length | Centre | Tempo / pulse | Harmony changes | Low end (sub + low) | Width | Shape |
|---|---|---|---|---|---|---|---|
| edge_universe | 36 min | B♭ (B♭ F A♭ E♭) | none; bass throbs ~1/s | 6/min (bass root steps every ~11 s) | 94 % | 0.22 | flat, a slow breath |
| ambient1 | 6 min | C minor | none (0.2 onsets/s) | 8/min | 53 % | 0.50 | gentle, last minute highest |
| ambient2 | 22 min | C (C B♭ D G) | none; falling sub booms every ~4 s | 3/min | 93 % | 0.44 | fades in from −36 dB, peaks at 65 %, fades out |
| atmospheric_dnb | 1.5 min | F♯ minor | ~172 BPM, strong | 0.6/min | 77 % | 0.26 | 30 s held intro, riser, drop; builds to the end |
| jazz | 1.5 min | B♭ major / C | loose; bass plucks ~80/min | 2/min | 48 % | 0.00 (mono) | flat |
| trance | 4.6 min | G minor | ~140 BPM, strongest | 2/min | 80 % | 0.23 | breakdown at 30-40 %, peak late |

## Rhythmic signature
- **Two modes, nothing in between:** either no beat at all (the three ambient tracks score 0.00 on Ears' beat), or a fast, locked pulse at 140-172 BPM. The only mid-tempo track is the jazz, and its pulse is loose.
- **Rhythm without drums in the ambient ones:** the pulse lives in the bass. edge_universe's sub notes throb about once a second (deep amplitude pulsing, 98 % depth), and ambient2 drops pitch-falling sub booms every ~4 s.
- **Drums, when there are any, are dense and intricate:** chopped breakbeat over a held sub after a long beatless intro (dnb), rolling off-beat bass under a four-square kick (trance).
- **Bass:** sub-heavy and mono-solid (left/right correlate 0.95-1.00 below 180 Hz), and it holds roots for seconds rather than walking. The exception is the jazz, which has a plucked acoustic bass on the beat.

## Harmonic DNA
- **Flat-side, minor-leaning centres:** B♭, C minor, G minor, F♯ minor. The same handful of pitches recurs: B♭, C, F, E♭, A♭. That is aeolian/dorian territory around C and G.
- **Very slow harmonic rhythm:** 0.6-8 changes a minute, with 1-4 pitch classes carrying the sound. That is drone-like even in the dance tracks: the dnb barely changes chord in 90 s.
- **Change by stepping the bass root** under a held upper stack (edge_universe: about 30 → 50 → 45 → 30 → 48 Hz, a step every ~11 s), not by moving voices.
- **Lingering, unresolved consonance:** stacked sustained partials that beat slowly against each other (0.3-1.8 times a second, 80-98 % deep) rather than clean, still intervals.

## Instrumental character
- **Sustained synthetic tones with soft edges:** pads and drones; in ambient1 a cloud of overlapping soft bell-like notes, each a few seconds long, in the 100-1000 Hz range.
- **Movement by sweep:** rising arpeggio and filter sweeps (dnb intro), pitch glides in the 1-4 kHz lead (trance), falling pitch on the sub booms (ambient2).
- **Fine noise as a texture layer:** ambient2's crackling high shimmer. Ears counts its specks as the 3 "onsets" a second.
- **One acoustic outlier:** the mono, band-limited jazz (nothing above ~11 kHz) with piano/horn lines moving stepwise over plucked bass. An old recording.

## Production fingerprint
- **Weight at the bottom, almost nothing up top:** in the ambient tracks under 0.2 % of the energy is above 2 kHz. Even the dance tracks keep only 5-6 % there. Median brightness is 86-600 Hz.
- **Mono floor, wide above:** a mono-solid bass under a 0.2-0.5 wide image. That is the "space" Ears rewards.
- **Two loudness worlds:** the ambient tracks are dynamic and quiet (crest 11-22 dB; ambient2 spans 30 dB over its length). The trance is mastered hard (−7.9 LUFS, crest 9.6 dB).
- **Ease:** the two pure ambient tracks are gentle on the ear (0.86 and 1.00). Ambient2's shimmer and all the beat tracks put 16-23 % of their loudness at 2-5 kHz (ease 0.00-0.10). Ambient2 shows brightness is fine in a bed when it is fine noise rather than a steady tone, which fits the 6 Dec rule about steady tones at 2-5 kHz.

## Genre fusion map
- **Primary foundation:** sub-bass drone ambient with slow, stepped harmony.
- **Secondary:** fast electronic dance rhythm (breakbeat, rolling 140 BPM bass) set over the same held, minor, sub-heavy harmony. The dnb is a drone that gets drums.
- **Tertiary accent:** acoustic small-group jazz, a warm, mono, stepwise melodic counterweight.
- **Innovation point the set shares:** rhythm carried by the bass itself (throbbing, falling, rolling), so even the beatless tracks have a slow pulse you feel more than hear.

## Energy architecture
- **Long arcs, late peaks:** the loudest stretch comes at 88-99 % of the way through four of the six tracks. ambient2 peaks at 65 % between a 2-minute fade-in and a long fade-out.
- **Contrast by density, not volume:** the dnb's drop adds a full spectrum of drums at nearly the same level. The trance's breakdown thins the texture and then opens the filter at full level.
- **The ambient tracks barely move in level** (2-3 LU slow swell in a minute). Their motion is timbre: the brightness travels 1-2 octaves while the loudness sits still.

## One-sentence DNA
Slow, sub-heavy harmony on the flat minor side, stepped at the bass every ten seconds or so, with a mono floor and a wide, dark, soft-edged top. It's either beatless with a throbbing bass pulse, or the same drone driven by fast, intricate electronic drums.

## Prompt-ready phrases
- "Mono sub-bass drone that throbs about once a second, root stepping every ten seconds"
- "Minor key on the flat side (C, B♭, F, E♭, A♭), one chord for half a minute"
- "Cloud of soft, overlapping bell tones between 100 Hz and 1 kHz, nothing bright"
- "Pitch-falling sub booms every four seconds under a fine crackling shimmer"
- "Long beatless intro of held bass and rising arpeggio sweeps, then a dense breakbeat drop at 172 BPM"
- "Rolling off-beat bass at 140 BPM with gliding lead, breakdown a third of the way in"
- "Wide, dark top above a mono-solid low end; under 1 % of the energy above 2 kHz"
- "Long arc: fade in from near silence, peak late, slow fade out"

## What sonic-bin could take from this
- **The ambient worlds already sit here:** the rumble floor, dark tops, minor-ish modes and Ears' warmth/space/calm all match. Two things the songs do that sonic-bin doesn't yet:
  1. **A throbbing or falling sub** as the only pulse: slow amplitude pulsing (~1/s) or a pitch-drop boom every few seconds, with no drums.
  2. **Bass-led harmonic steps:** keep the upper stack and move only the bass root, every ~10 s.
- **The "beats" taste and the "no beat in ambient" taste are one taste:** the dnb shows what Ben likes is a drone that a fast beat lands on, not a beat with chords added. That points to a separate world rather than a pulse inside the ambient ones.

## Read again after the 6 Dec evening listening session
Ben asked for musical-dna on the liked tracks at the end of the session; this profile was already made that morning, so it was re-read against what the session found rather than measured twice.
- **Slow beating is part of the taste, fast smear is not.** The liked tracks' stacked partials beat 0.3-1.8 times a second, 80-98 % deep. Ben called a02020 "great, very interesting": a wash of three copies detuned 19 cents, moving over two minutes. He called a02015's texture "out of tune": 120 ms grains smearing each note into side tones. *Evidence:* both reactions and their Ears measures (docs/overnight/2026-12-06-live-session-notes.md). *Reading:* detune is welcome when it is slow and wide, unwelcome as fast fuzz.
- **The songs' clouds are made of long notes.** ambient1's soft bell cloud is notes a few seconds long. That backs the 250 ms grain floor (commit 2ae3f44) and suggests longer still for the texture's character.
- **Still not in sonic-bin:** the throbbing or falling sub as the only pulse, and bass-led root steps every ~10 s (the two items above). The quiet, still bed Ben found "nice and relaxing" (centroid ~100 Hz, 63 % under 60 Hz) is already the songs' floor.
