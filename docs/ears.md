# Ears: how sonic-bin is listened to

Claude can't hear, so Ears measures what sonic-bin sounds like and draws pictures of it. Every musical change is checked with Ears before it is reported.

## Commands

```
python -m sonic_bin.ears listen --seconds 20                      # the running sonic-bin, from now on
python -m sonic_bin.ears listen --offline longform --seconds 78   # a render through the same engine
python -m sonic_bin.ears listen --offline primes --skip 20 --seconds 10 --solo p2,p3
python -m sonic_bin.ears listen --wav some_file.wav
python -m sonic_bin.ears compare previous latest                  # did the change do what it should?
python -m sonic_bin.ears ls
```

Live listening needs sonic-bin running (`python3 run.py`; `--device none` works too). It reads the engine's output from shared memory and never touches the audio thread.

## What one listen produces

Each listen writes a folder `ears/sessions/<time>_<name>/` containing:
- `summary.md`: a plain-language description, the aspects (below), a list of measurements, and Claude's listening notes
- `aspects.json`: the aspects, each a score 0-1 with its reason
- `features.json`: every measurement, as time series plus onset, partial and cut lists
- `capture.json` and `engine_state.json`: what the engine did during the listen. That's the events fired (placed at the moment they were heard), the piece, its seed and parameters, and the mutes
- `audio.wav`: exactly what was heard
- five images:
  - `spectrogram.png`: frequency over time on a log scale, with scheduled events per layer and the onsets heard above it
  - `waveform.png`: left and right channels with onsets marked by kind, a 2-second detail view, and loudness
  - `features.png`: brightness, noisiness, change, density, stereo, band energies and novelty over time, with sections and cuts marked
  - `selfsimilarity.png`: which moments sound alike, and how long until the sound repeats
  - `stereo_rhythm.png`: a goniometer (stereo picture), the pan of each onset, and the gaps between onsets with their periodicity

Sessions and comparisons are not stored in git; they can be regenerated.

## What is measured

| Area | Measurements |
|---|---|
| Loudness | RMS, LUFS (momentary, short-term, integrated; ITU-R BS.1770), peak, crest factor |
| Spectrum | centroid (brightness), spread, flatness (tone 0 .. noise 1), 85% rolloff, flux; energy in sub < 60, low < 250, mid < 2k, high < 14k and ultra > 14k Hz. Timbre is judged only while something is audible |
| Rhythm | onset times, sample-exact for clicks, found even under loud sustained tones by subtracting the predictable part of the signal. Each onset gets a kind (click, click+tone, tone, noise, or train for click runs fast enough to buzz), a length, a pitch and a pan. Also density, the gaps between onsets, regularity, and periodicity (autocorrelation) |
| Pitch | partial tracking of steady sines (grouped by frequency); beating rate and depth, measured only while a tone holds its pitch |
| Stereo | width, L/R correlation and pan, judged above 120 Hz; flips are sustained changes of the stereo image |
| Silence | share of time below −60 dBFS, hard cuts to digital silence (exact length), quiet gaps |
| Structure | self-similarity of 0.25 s frames, novelty curve and big changes, repetition score, repeat lags |
| Cause and effect | scheduled sounds against onsets heard, per layer; sections, pieces and cuts on the same clock |

## Aspects: a few judgements on top of the measurements

`sonic_bin/ears/aspects.py` turns the measurements into six scores from 0 to 1, each with a one-line reason. They appear in every `summary.md`, and `ears compare` lists the ones that moved by 0.1 or more.

| Aspect | What it says | Source |
|---|---|---|
| signal health | inside the fitness gate (−48 to −12 LUFS, at most 90% silence) | fitness gate |
| timbral motion | how far the brightness moves | fitness `sound_score` |
| novelty (repetition) | repetition near 0.8, not noise (the audio half of fitness's novelty) | fitness `repetition_score` |
| structure | repeats at three timescales, 1–8 big changes a minute | fitness `structure_score` |
| beat | how well the notes sit on a steady grid, however busy (from the engine's notes when it has them, else from the onsets heard) | new, reported only |
| lead parts audible | share of bass and melody notes the audio supports (per-layer stems, or the mix in the ear's critical band) | new, reported only |

The first four call the fitness code itself, so they always match what the breeder scores. Beat and audibility are **not** in fitness. Whether they agree with listening is checked by `python -m sonic_bin.tools.aspect_check votes evo|chip` (your votes) and `... reference` (the reference clips). Results go to `renders/aspect-check/`.

## Verified on known signals

`tests/test_ears.py` checks each of these:
- a sine sweep raises the centroid
- a click train at 8 per second gives 8.0/s, a period of 125 ms, and sample-exact onsets
- clicks under a loud tone are all found
- white noise reads as flat, and independent noise channels read as uncorrelated
- a hard-left tone reads pan −1
- a 250 ms gap measures 250 ms
- a −20 dBFS 1 kHz sine reads −20 LUFS
- a 1000 + 1003 Hz pair beats at 3.0/s
- steady tones don't beat
- a split-to-mono switch is found at the right time
- click, noise and tone are told apart
- a repeating pattern repeats, and a sudden change is found where it happens
- events in live and offline captures line up with the onsets heard, within 2 samples

## The rule

Before reporting any musical change: listen with Ears, look at the images, compare against the version before the change, and include a 2–3 line description of what it sounds like.
