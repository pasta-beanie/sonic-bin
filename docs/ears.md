# Ears: how sonic-bin is listened to

Claude can't hear, so Ears measures what sonic-bin sounds like and draws pictures of it. Every musical change is checked with Ears before it is reported.

## Commands

```
python -m sonic_bin.ears listen --seconds 20                      # the running sonic-bin, from now on
python -m sonic_bin.ears listen --offline granulator_texture --depth --seconds 30   # a render, with the room
python -m sonic_bin.ears listen --genome nebula --seconds 60      # one organism (with the room; --dry without)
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
| Loudness | RMS, LUFS (momentary, short-term, integrated; ITU-R BS.1770), peak, crest factor; loudness range (10th–90th percentile of short-term LUFS), swell (10th–90th percentile of an 18 s moving-average loudness curve, drawn on `features.png`), largest jump (99th percentile of 50 ms RMS steps, after the first 3 s) |
| Spectrum | centroid (brightness), spread, flatness (tone 0 .. noise 1), 85% rolloff, flux; energy in sub < 60, low < 250, mid < 2k, high < 14k and ultra > 14k Hz; the shares under 25 Hz (rumble) and over 10 kHz (hiss), from a Welch spectrum as safe_render measures them; timbral motion (how far the brightness moves, 10th–90th percentile, in octaves). Timbre is judged only while something is audible |
| Rhythm | onset times, sample-exact for clicks, found even under loud sustained tones by subtracting the predictable part of the signal. Each onset gets a kind (click, click+tone, tone, noise, or train for click runs fast enough to buzz), a length, a pitch and a pan. Also density, the gaps between onsets, regularity, and periodicity (autocorrelation) |
| Pitch | partial tracking of steady sines (grouped by frequency); beating rate and depth, measured only while a tone holds its pitch |
| Stereo | width, L/R correlation and pan; flips are sustained changes of the stereo image; low-end correlation (L/R correlation under 180 Hz while audible: a mono bass reads near 1, written on `stereo_rhythm.png`) |
| Silence | share of time below −60 dBFS, hard cuts to digital silence (exact length), quiet gaps |
| Structure | self-similarity of 0.25 s frames, novelty curve and big changes, repetition score, repeat lags |
| Cause and effect | scheduled sounds against onsets heard, per layer; sections, pieces and cuts on the same clock |

## Aspects: a few judgements on top of the measurements

`sonic_bin/ears/aspects.py` turns the measurements into scores from 0 to 1, each with a one-line reason. They appear in every `summary.md`, and `ears compare` lists the ones that moved by 0.1 or more.

| Aspect | What it says |
|---|---|
| health | inside the fitness gate (level, peak, silence, rumble, hiss, not frozen) |
| warmth, swell, drift, space, calm, cohesion | the six dimensions of the s4 critic (`docs/fitness.md`) |
| beat | how well the notes sit on a steady grid (reported only; a soundscape wants it low) |
| audibility | share of the notes the audio supports (reported only) |
| ease | gentle on the ear: how little of the loudness sits at 2-5 kHz, where the ear is most sensitive (reported only; `psycho.py`: loudness in sone, sharpness in acum, fluctuation strength, Zwicker annoyance, approximated; 6 Dec it matched 13 of Ben's 15 live reactions, the centroid did not; see docs/ambient-styles.md) |

Health and the six dimensions call the fitness code itself, so they always match what the breeder scores. Whether they agree with listening is checked by `python -m sonic_bin.tools.aspect_check votes ambient` (your votes) and `... reference` (the reference clips). Results go to `renders/aspect-check/`.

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
- a mono 80 Hz bass under wide noise reads low-end correlation > 0.9 and width > 0.4; an inverted bass reads < −0.8 and loses space (`tests/test_aspects.py`)
- a pad swelling 10 dB scores high on swell with small jumps; a static sine is gated as frozen
- noise over 10 kHz reads as hiss and fails health; a 120 bpm click track is not calm, sparse bells are

## The rule

Before reporting any musical change: listen with Ears, look at the images, compare against the version before the change, and include a 2–3 line description of what it sounds like.
