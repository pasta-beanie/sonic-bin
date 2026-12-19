---
description: Dreaming Ears, Claude as the dreamer. Mishear an Ears session five ways, render the dreams, hear them with Ears, and collect Ben's votes
argument-hint: <Ears session folder, or empty for a recent interesting one>
---

Source session: **$ARGUMENTS**

Ears is sonic-bin's honest listener. Dreaming Ears mishears on purpose: you read a real Ears session and
write five invented descriptions of sounds that weren't there, at rising temperatures. The tool renders
each dream with Describe-to-Sound's parts and lets the real Ears hear each render, so Ben can compare what
was dreamed with what came out. The point is new sounds: hot dreams push away from Ben's liked tracks.

## Rules

- Never write into `ears/sessions/` and never change how Ears works. Everything goes in `ears/dreams/`
  (git-ignored); the tool refuses any other place.
- Read only: nothing under `evo/`, no `config.toml` edits, no breeding. The one thing sent to the Pi is the
  dreams themselves, to its dream page (step 4).
- Python: `.venv/bin/python` from the repo root.
- Ben doesn't read code: report what each dream says, what it sounds like, and what Ears measured.

## 1. Read the source

If no session was given, pick a recent one in `ears/sessions/` with something going on (events, a bed,
movement), not a plain drone, and say which and why in one line. Read its `summary.md` and look at its
`spectrogram.png`. Note the facts you'll mishear: the floor, the tones, the high layer, the events, the
room, the grains, the light.

## 2. Dream five times

One dream per temperature. Each is 4-7 sentences, vivid and concrete (materials, spaces, motion,
textures: "a felt mallet on a wooden crate"), never vague poetry ("a sound of longing"). Write each
fresh for this session; don't reuse step 1's bank sentences (`sonic_bin/dreaming/bank.py`), though
they show the register.

- **0.1 true-ish**: almost accurate, one small detail invented.
- **0.3 nudged**: the accurate shape, one or two strange substitutions.
- **0.5 drifting**: the same mood, different material or source.
- **0.7 dreaming**: only loosely related.
- **0.9 lucid**: barely connected, but still playable in sonic-bin's ambient world and key.

**What Ben's votes say so far** (`docs/dream-log.md`, read it for newer runs): the two dreams he voted
down were the only two that shrank the room (a dry bathroom, a steel tank); every liked one kept the
wide hall. Surf hiss that Ears scored as harsh still got a +. So at high temperatures, mishear the
materials, sources and motion, and keep the room big (reverb 12 s or more) unless a dream really needs
otherwise.

**Every sentence must be playable.** Write the dream, then its spec, and cut or rewrite any sentence
the spec can't make. The levers are the ones in `.claude/commands/sound.md` (world always `ambient`;
donors per component from the ten founders; gains_db; settings: mode, bright, space, throb, bell,
ceiling, bed, stretch, swell_s, depth, chord_s; seed). Things learned in step 1:

- The ambient world keeps the pad low (-10 dB, in its own bowed voice), so `bright` alone barely moves the sound. To change the
  light, move the `ceiling` (a full table: `{"texture_hz": 800, "accent_hz": 1000, "shimmer": 0.3,
  "field_hz": 1200, "grain_ms": 250}` is the world's own) and the drone's level.
- A texture organism that brings its own recording (moss: forest, basalt: office, ember: suburban)
  replaces the world's bed. If the dream names a bed, use a texture without one (hearth, prism, frost,
  nebula, lumen, orbit, abyss).
- Beds: alien_transmission_from_space, control_panel_beeps, control_room, corridor_room_tone, forest,
  ice_breaks, ice_cold_wind, ice_interference, office, suburban, wave_swells, waves_crashing_on_rocks.
  A bed's hiss only gets through if the ceiling's `field_hz` lets it.
- Accents play only a few notes in 20 s: don't promise "many" of anything.
- prism's accents strike up to 16 kHz whatever the ceiling, and the ice_breaks bed crackles in buzzing
  bursts (Ears "ease" near 0): use them only when a dream really wants something sharp, and say so.
- Ear safety: Ben has called high, sharp sounds annoying. Lift a ceiling only when the dream is about
  light or air, and not past about 3 kHz.

**expect**: for each dream, list the claims Ears can check against the source, as
`[measure, "higher" | "lower" | "about"]`, measures `brightness_hz`, `onsets_per_s`, `width`,
`bass_share`, `noisiness`. Only claims the spec should really deliver.

**A synth dream** (a temporary instrument, no organisms): give the dream a spec with `"kind": "synth"`
instead of world and donors. Write it like the example in `sonic_bin/dreaming/synth.py`'s docstring (sources:
impulse, noise, scrape, osc, chaos, dust; bodies: modes, string, echo, filter, fold, crush, ring, granulate,
freeze, howl, formant; time: single, held, pattern, scatter, punctuate, swarm, bounce; many numbers may be a glide
`[start, end]`, and the check names any that may not). It is checked before anything renders. Use one when the dream's sound can't come from the
ambient world's parts (a tune that breaks, a click train turning into a pitch, a hard stop into silence).
For whole batches of these, without writing each, see `docs/dream-synth-rounds.md`
(`python -m sonic_bin.dreaming batch --seed N`).

## 3. Render and hear

Write the file to `ears/dreams/_dreams.json`:

```json
{"source": "<absolute path of the Ears session folder>", "seconds": 20,
 "dreams": [{"temperature": 0.1, "name": "true-ish", "text": "<the dream>", "misheard": ["the light"],
             "spec": {"world": "ambient", "donors": {}, "gains_db": {}, "settings": {}, "seed": 3},
             "expect": [["brightness_hz", "lower"]]},
            ... one each for 0.3 nudged, 0.5 drifting, 0.7 dreaming, 0.9 lucid]}
```

Then run:

```
.venv/bin/python -m sonic_bin.dreaming render ears/dreams/_dreams.json
```

It checks the file (a bad setting stops it before any render: fix and rerun), renders the five, runs
Ears on each into the dream's own folder, and ends with `run: ears/dreams/<time>_from-<source>`.
Look at each `ears-heard-the-dream/spectrogram.png` before describing it.

## 4. Report and ask

For each dream: its words (short), one plain line on what it sounds like, and how far the render got
from its dream by Ears (claims heard, brightness, width, distance from the liked tracks, ease).
Then how to play them:

```
for f in ears/dreams/<run>/t*/dream.wav; do echo "$f"; afplay "$f"; done
```

Always send the dreams to the Pi's dream page (Ben's standing yes, 9 Dec 2026), so he can vote from his phone,
then check they arrived and give him http://raspberrypi.local:8770/:

```
.venv/bin/python -m sonic_bin.dreaming send-dreams ears/dreams/<run or listening set>
curl -s http://raspberrypi.local:8770/dreams.json
```

A + there makes a founder on the Pi at once. If he votes here instead, ask for + or − on each, coolest
first. When he answers:

```
.venv/bin/python -m sonic_bin.dreaming vote ears/dreams/<run> --votes "+ - + + -" --note "<his note>"
```

A + vote also turns that dream into a founder genome in `evo/founders/dream_*.toml` (each part's genes
from the organism that played it, the dream's mode, bed, room and levels laid on). They stay on the Mac.
Sending them to the Pi's breeder is a separate command; run it only when Ben says yes:
`.venv/bin/python -m sonic_bin.dreaming send-founders evo/founders/dream_<...>.toml ...`

Look for a pattern in his votes against what changed, and say it in one line. Commit
`docs/dream-log.md` only when he's accepted the run.
