---
description: Turn a description into three 10-second sonic-bin clips, hear them with Ears, and log Ben's votes
argument-hint: <what you want to hear, in your own words>
---

Ben's description: **$ARGUMENTS**

Turn it into three different 10-second clips made with sonic-bin's existing parts, listen to them with
Ears, tell Ben in one plain line each what they sound like, ask for a + or − on each, then log it all.
If the description is empty, ask Ben what he wants to hear and stop.

## Rules

- Read only. Never touch the population, the nursery or the Pi: nothing under `evo/`, no `config.toml`
  edits, no breeding, no saving combos, no remote commands. The tool below only reads organisms.
- Run Python with `.venv/bin/python` from the repo root.
- The clips go to `renders/describe/<date>-<slug>/` and stay out of git (`renders/` is ignored).
- Ben doesn't read code: talk about what it sounds like and what Ears measured, not settings names.

## 1. Translate the words into three readings

Make three readings that really differ (a different world, or different organisms, or a clearly
different room or brightness), not three seeds of one idea. Give each a short label in Ben's
register ("glass in the rain"). Each reading is these settings:

**world**, the base character (`sonic_bin/styles/`):
- `ambient`: warm and wide, soft drone with a slow throb, a dark wash, reversed clouds, a soft bell now and then, 9 s room
- `deep_space`: vast and slow, lydian, 14 s room, long echoes, clouds forward, accents far away
- `organic_rain`: close and earthy, a forest recording under it, a warm 6 s room
- `dark_void`: low and heavy, aeolian (minor), drone forward, dark pad, 12 s room, deep swells

**donors**, which organism plays each component (drone, pad, texture, accents). Any of the founders
(`evo/founders/*.toml`, read their `about` lines if unsure); components you leave out use config.toml's
donors (drone nebula, pad lumen, texture moss, accents frost):
- abyss: dark drone, low aeolian drone, dark pad, rare bells
- basalt: dark drone, dorian, heavy fifths, granular rumble from office hum
- ember: warm organic, saw pad with slow breath, close clouds, distant suburb
- hearth: warm organic, thick sus4 pad, warm drone, few accents
- moss: warm organic, a forest bed, triangle pad, soft plucks
- frost: glassy, bright sine pad, shimmering reversed clouds, many bells
- lumen: glassy, wide saw shimmer, reversed swells as accents
- prism: glassy, triangle pad, fast fine grains, plucks in a bright room
- nebula: deep space, slow lydian wash, reversed clouds, far bells
- orbit: deep space, sine pad, sparse plucks, a wide dark room

Note: in `ambient` the pad organism is muted (the world sets it to -60 dB) and a stretched wash plays
instead; to hear a pad organism there, reset the world's own level in settings:
`"settings": {"gains_db": {"pad": 0}}` (and `"stretch": []` to drop the wash).

**gains_db**, each component's level on top of the world's, in dB (e.g. `{"accents": 3, "drone": -4}`).
Keep moves within about ±6 dB.

**settings**, anything a world can change (`sonic_bin/styles/base.py` has the full list):
- `bright`: -0.5 (dark, muffled) .. 0.5 (bright, airy), added to the pad
- `mode`: ionian (major, open), lydian (floating), mixolydian, dorian (bittersweet), aeolian (minor, sad)
- `swell_s` [min, max] seconds per swell, `depth` 0-1 of the swells, `chord_s` [min, max] seconds a chord holds
  (in 10 s these barely show; use them only when the words are about slow change)
- `space`: the room, e.g. `{"reverb_seconds": 16, "delay_beats": [0.6, 0.9], "delay_feedback": 0.6,
  "reverb_hpf_hz": 200, "reverb_send": {"accents": 0.9}, "delay_send": {"texture": 0.4}}`
  (small and close: reverb 3-5 s; huge: 14-20 s; more echoes: feedback up to 0.75)
- `throb`: `{"rate_hz": 0.9, "depth": 0.9}` a pulsing drone; `null` for a steady one
- `bell`: `{"attack_ms": 200, "top_hz": 3000, "db": -18}` softer, darker, quieter bells
- `ceiling`: `{"texture_hz": 800, "accent_hz": 1000, "shimmer": 0.3}` keep high parts low
- `bed`: `{"name": "forest", "level": 0.2}` a field recording under it (`null` for none)

Keep the ear-safety the worlds already have (the ambient ceiling and soft bell): Ben has called
high, sharp sounds "annoying" before. Only lift a ceiling when the words ask for brightness.

**seed**: a whole number, different for each reading.

All four components come in from the start of the clip by default, so a short clip hears all of them.

## 2. Render and listen

Write the spec to `renders/describe/_spec.json` (ignored by git), with `"seconds": 10`:

```json
{"description": "<Ben's words exactly>", "slug": "<3-5 words, kebab-case>", "seconds": 10,
 "variations": [{"label": "...", "world": "...", "donors": {...}, "gains_db": {...}, "settings": {...}, "seed": 1}, ...]}
```

Then run:

```
.venv/bin/python -m sonic_bin.tools.describe_render render renders/describe/_spec.json
```

It checks every setting before rendering (a misspelt name stops it with a clear error: fix and rerun),
renders the three clips through the safe chain (loudness matched, true peak under -1 dBTP), runs Ears
on each, and prints for each: the file, Ears' one-breath line, its numbers and its session folder.
It ends with `folder: renders/describe/<date>-<slug>`.

Look at each clip's `spectrogram.png` in its Ears session folder before you describe it.

## 3. Describe and ask

For each clip, write **one plain line**: what it sounds like (dark or bright, still or moving, close or
far, what stands out), backed by an Ears number or two in plain words (brightness in Hz, onsets a
second, calm, space). Then the file path. For example:

> **v1 glass in the rain**: a dark, still hum with a few far bells; Ears puts its brightness at 410 Hz
> and hears one sound starting every five seconds. `renders/describe/.../v1.wav`

Then ask Ben: "Vote + or − on each (e.g. `+ − +`), and add a note if you like." Stop and wait.

## 4. Log the votes

When Ben answers, run (one `--line` per clip, in order, the lines you showed him):

```
.venv/bin/python -m sonic_bin.tools.describe_render log renders/describe/<date>-<slug> --votes "+ - +" \
  --line "..." --line "..." --line "..." --note "<Ben's note, if any>"
```

It appends the description, each clip's full settings, Ears' numbers and the votes to
`docs/describe-log.md`. Commit that file only (`git add docs/describe-log.md`), with a message like
`Describe log: "<description>" (+ − +)`. Never commit the renders.

If Ben liked a clip and wants more of it, the next `/sound` can start from that clip's settings in
the log.
