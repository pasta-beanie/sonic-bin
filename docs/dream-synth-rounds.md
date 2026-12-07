# Synth dreams: the goal loop of 7 Dec 2026

Dreaming Ears gets its own instruments (`sonic_bin/dreaming/synth.py`, `sketch.py`, `spread.py`, `blind.py`).
Renders live in `ears/dreams/sketches/` (out of git). Judgments here are **measurement-based**: Claude cannot
hear audio, only read Ears' numbers and look at its spectrograms.

How "distinct" is measured (`spread.py`): a level-independent profile per clip (brightness, noisiness,
pitch clarity, event rate, silence, dynamics, width, movement across the field, and change between the
clip's thirds), each axis scaled so 1 unit is clearly audible. Clips closer than 1.5 are counted as one
sound. That threshold sits just above how far apart the current dreamer's own variants are.

## Baseline (two current runs, reused and rendered)

- `ears/dreams/20261207-130940_from-20261207-104033_hunt1` (Claude dreamer, 13:09) and
  `ears/dreams/20261207-143256_from-20261207-104033_hunt1` (bank dreamer, rendered for this session, seed 11).
- **All ten form one cluster**: pitched, dark (160-640 Hz), continuous, sparse, mid-width. Ears called nine of
  ten "a moderate, dark, pure-toned texture". The words differ a lot; the sound does not.

## Round 1, temperature 0.4 (`20261207-143535_sketch-r1-t0.4`)

Eight mechanisms: struck object, bowed wire, FM bloom, chaos clock, grain field, dust crackle, dropped object,
frozen strike. 8 of 8 distinct from each other; grain field and frozen strike fall into the baseline cluster.
Gaps: everything pitched except the dust; everything in the middle of the stereo field; one voice per sketch.
Measure fix: Ears' flatness reads ~0 on these renders (their top is cut at 9 kHz), so noisiness is now
measured 100 Hz-8 kHz.

## Round 2, temperatures 0.5 and 0.6 (`20261207-143759_sketch-r2`)

Changed: per-event placement across the field (`scatter_pan`), travelling pan (a glide), three new
archetypes: noise rhythm, breath (noise through a tube), duet (two instruments on opposite sides). A master
35 Hz high-pass after the safety check refused a brown-noise breath (9 % below 25 Hz). 11 of 12 distinct;
noise rhythm opened a noisy, rhythmic region; struck = dropped at these settings.
Measure fix: Ears' width counts decorrelation only, so a sound placed hard left or moving across the field
read as narrow. Added "place" (spread of Ears' pan).

## Round 3, temperature 0.7 (`20261207-144017_sketch-r3-t0.7`)

Changed: three mechanisms the donor-and-settings dreamer cannot express: rhythm into pitch (a click train
that speeds into a tone, or slows out of one), howl (a feedback loop that grows from faint ticks into a
self-oscillating roar), mouth (vowel resonances on a buzz or a whisper). 13 of 14 distinct. Rhythm-to-pitch's
spectrogram: 4.5 s of solid buzz, then separating ticks, as written.
Measure fix: "move" now includes event rate and sounding-vs-silent per third (it missed rhythm-to-pitch).

Across rounds 1-3 plus baselines: 25 distinct of 44. The baselines are one; grain field joins them. Repeats
come from the same archetype at a new seed (struck, dropped, frozen), and bowed = chaos clock (both
"pitched, mid, busy, narrow").

## Round 4, temperature 0.8 (`20261207-144256_sketch-r4-t0.8`)

Changed: struck objects now come as strikes, a roll, a flam or one alone, over 60-4000 Hz (a new seed gave the
same object before); three archetypes for the empty regions: deep (something enormous struck in a dead
room), rain (a wide field made of thousands of tiny events, not a wash), cut (a long rise that stops dead,
silence, one exact glass note). 16 of 16 distinct, nearest pair 2.1 apart. Across everything so far:
38 distinct of 60. The rain's "broken sampler" twist crushed its swarm into a broadband mush with sub
rumble (spectrogram): rain no longer gets a twist.

## Round 5, recursion test, temperature 0.8

Two chains of three (`..._chain-from-baseline` from the 13:09 lucid dream, `..._chain-from-howl` from round
4's howl): each dream reads Ears' account of the one before, keeps its pitch and pace, and flips one to three
of its qualities (pitched/noisy, sparse/dense, dry/wide, steady/transforming). Against six independent dreams
(`..._sketch-r5-independent`).

| | new (not within 1.5 of anything earlier) | mean distance to the nearest earlier sound |
|---|---|---|
| chains (6 dreams) | 5 of 6 | 2.5 |
| independent (6 dreams) | 2 of 6 | 1.3 |

Independent struck, cut and chaos-clock dreams repeated earlier ones; the same mechanisms inside a chain came
out new, because the pitch and pace they inherit push their settings off each archetype's usual middle.
**Kept**: `sketch --chain` dreams a whole batch this way.

## Round 6, temperature 0.9 (`..._sketch-r6-chain-t0.9`, `..._sketch-r6-fresh-t0.9`)

No new mechanism; temperature only. Chained 8 of 9 new (mean 2.2), fresh 5 of 8 (mean 1.85). The "new" ones are
hotter settings of existing instruments (a deeper hull, a longer cut), so this round counts as **variants in kind**.
A spiky dust render was refused (the limiter could not reach the loudness target): the target is now at most
6 dB above where the clip's peaks already touch the ceiling.

## Round 7, temperature 0.9: melody (`..._r7-motif-t0.9`, `..._r7-chain-t0.9`)

Every pitched sketch so far was one note or one glide. Added per-event notes: a short motif in a scale on a
plucked wire (new: impulse-excited string), a struck bar or a bell-like FM tone, with notes slipping to wrong
ones more and more as the clock breaks. Spectrogram: a clean four-note loop for ~5 s, then wrong notes and a
thinning clock. Measure fix: the profile had no melody axis; added "steps" (pitch jumps of a semitone or more
a second between clear pitches): motifs 1.3-4.5, everything else 0-1.6. **New kind.**

## Round 8, temperature 0.9: hybrids (`..._r8-hybrid-t0.9`, `..._r8-chain-t0.9`)

The dreamer only built fixed pairings. A hybrid takes one archetype's excitation, a second's body and a third's
timing. 7 of 8 new, mean 2.7 (the highest of any batch). Faults found: the furthest hybrid (6.0) was nearly
empty (a body-less donor: 11.7 s of silence and one 60 ms puff), which is distance inflated by extreme silence,
not a new sound; and the hybrid words described the donor's original sound, not the parts used. Fixed: hybrids
borrow only a real body, and their words are written from the parts. Round 8 hybrids are left out of the set
because their words were wrong.

## Round 9, temperature 0.9 (`..._r9-hybrid`, `..._r9-motif`, `..._r9-chain`)

Hybrids 4 of 6 new (mean 1.6), motifs 2 of 2 (1.7), chain 6 of 8 (1.9): mostly just past the variant line, and no
new kind. **Variants.**

## Round 10, temperature 0.9: twins (`..._sketch-r10-twin-t0.9`)

Nearly every sketch was a single sound in one place. Added a twin: the same instrument rendered twice from
different seeds, one per ear, the right one's clock 6 % slower and pitch 2 % higher at most, so patterns phase
and tones beat. Width rose from 0.02-0.18 to 0.35-0.58. Twins of events (struck, dropped, chaos clock, motif)
became new wide, phasing pairs; twins of held sounds (a howl, a hybrid drone) fell into the baseline cluster:
spreading a held sound across the field is what makes it read as the current ambient wash. 8 of 12 new, mean
2.0. A spatial modifier, not a new instrument: **mostly variants**.

**Stopped after round 10**: rounds 9 and 10 sit near the variant line with no new instrument; rounds 4, 7 and 8
were the ones that opened territory, each through a new way of making sound, not through temperature.

## Measure revision after the tests

The test for level independence caught one axis that moved with level: roughness came from Ears' psychoacoustic
fluctuation, which grows with loudness (0.85 against 0.62 for the same clip at a quarter of the level). It is now
the envelope's flicker at 20-150 Hz against the envelope's own mean. Re-measured:

- everything rendered today: 106 distinct sounds of 139 clips;
- the baseline cluster: all ten current renders, plus both grain fields and two twins of held sounds (a howl, a hybrid drone);
- recursion (round 5): chains 6 of 6 new (mean distance 3.3 and 5.6), independent 2 of 6 (1.6). The conclusion holds and is stronger.

## The listening set

`ears/dreams/listening/20261207_synth-dreams/`: 12 WAVs at temperature 0.9, shuffled (seed 7), all at -18 LUFS
by gain. 8 short (one per idea: cut, noise rhythm, motif, rhythm into pitch, deep, voiced mouth, dropped twin,
rain), 2 at 60 s (chaos clock twin, FM bloom), 2 hidden baselines (the 0.9 dream of each current dreamer). 12 of 12
distinct, closest pair 1.94. `KEY.md` (identities, words, seeds, specs, Ears, why each is in) and `VOTES.md` (blank).

To vote: `.venv/bin/python -m sonic_bin.dreaming vote-page` opens the newest set at http://127.0.0.1:8772/: play each clip, press + or −, add a comment if you like. Each press saves into the set's `VOTES.md` (and `votes.json`); the page never shows what a clip is, and a Reveal button opens the key once every clip has a vote.

Picked by hand with the map, not by the farthest-apart rule alone: that rule took 5 of 8 mostly-silent clips
(silence reads as far from everything) and left out melody, rhythm into pitch and tone into noise. `batch` now
caps mostly-silent picks at three. 60 s versions: the chaos clock developed most by both measure and spectrogram;
the FM bloom was chosen from its spectrogram (two pitch lines crossing over a minute) although the measure calls it
steady; the howl (a saturated noise wall from the first second, not "growing from nothing") and the crackle
(changes only in its first 5 s) were left out.

Known limits: the measure has no axis for crossing pitch lines; the 60 s pick inside `batch` is by measure only, so
it can choose a wall like the howl; whispered mouths read as noise washes; twinning a held sound lands it in the
ambient cluster.

## Another batch

    .venv/bin/python -m sonic_bin.dreaming batch --seed 2

About 3.5 minutes on the Mac, renders one at a time: 10 fresh and 10 chained dreams at 0.9, the 8 farthest apart
(one per mechanism, at most 3 mostly silent, none near a baseline), the 4 most developing growers again at 60 s
(keeps 2), two current-dreamer baselines hidden, into `ears/dreams/listening/<time>_batch2/`.

## From dream to founder: the synth gene (7 Dec, evening)

A liked synth dream can now join the population. A genome may carry a `[synth]` table: the dream's recipe and a
level (0 to 0.6). The organism renders the recipe once (0.1 to a few seconds, cached by its contents in
`renders/.synth-cache/`) and loops it as a bed on the texture's layer, in its own room, with the weather. Children
change it: one number of the recipe moves a small step inside synth.py's own ranges (a glide's one end, a count by
one, a frequency or time by a share of its octaves), or the seed or the level; every step is checked again and one
the recipe refuses is not taken. Crossover passes it on with the texture. Genomes without one are untouched (the
same random draws), so the Pi's population breeds exactly as before.

Measured (not auditioned): the Pi's fittest-ranked local organism with a struck dream at level 0.3 keeps its
pre-listen fitness (0.62 to 0.63, gate passed), and Ears hears the strikes (0.1 to 0.5 note starts a second; the
spectrogram shows about 25 strikes reaching 10 kHz over the unchanged drone and pad). So the breeder won't cull a
dream for being there, and it is audible. Open: the dream plays at its own pitch, not in the organism's key.

After voting: `.venv/bin/python -m sonic_bin.dreaming set-founders ears/dreams/listening/20261207_synth-dreams`
writes a founder to `evo/founders/` for every clip voted +: a synth dream rides on the fittest living organism
(`--host ID` to choose), a baseline is built from its donors as before. Nothing is sent; `send-founders` (Ben's yes)
copies founders to the Pi, and the Pi needs this code first.

## The dream desk: the Pi's page holds dreams only (7 Dec, evening)

Ben's redesign: the Pi's private page (http://raspberrypi.local:8770/) no longer rates organism clips. It holds
dreams, and his vote decides each one. His choices: the Mac makes the dreams and sends them (the Pi only serves and
breeds), a + makes a founder at once, and the organism clips stop.

- Send: `.venv/bin/python -m sonic_bin.dreaming batch --seed N --send` (a new batch, straight to the page), or
  `send-dreams <dream folders or a set>`. Each dream goes over levelled like a blind set, as an MP3 plus its
  recipe (never served). Ids are `d<MMDDHHMM>_<nn>`.
- Vote on the phone: play, +/−, an optional comment. A vote can be changed or taken back for a minute, then the
  page's server settles it: + writes a founder `dream_<id>` into the nursery's founders folder (a synth dream on the
  fittest living organism as its `[synth]` bed, a donor dream from its donors), with "Ben: <comment>" in its
  `about`; − deletes its audio and keeps the decision. Each settled vote is a line in the nursery log
  ("dreams: ...") so the Nursery page shows it. The breeder reads its founders folder at each fresh blood, so a
  founder is bred from within minutes, pre-listened and kept only if it holds its own.
- On the Pi this needs: `git pull`; a restart of `sonic-nursery` (the breeder must know the synth gene, or it would
  strip the dream from the founder) and of `sonic-clip-page`; `sonic-clips.timer` stopped and disabled.

## Batches steered by Ben's votes (7 Dec, evening)

`batch` now reads every vote Ben has cast on a dream: the blind sets on the Mac and the Pi page's decisions (kept in
`ears/dreams/pi-votes.json` when the Pi can't be reached). `sonic_bin/dreaming/taste.py`, one mechanism:

- Kinds: each archetype is dreamed with weight (likes + 1) / (votes + 2): liked kinds twice as often as dropped
  ones, unvoted kinds in between, none ruled out. Chains use the same weights among the kinds that fit the
  mishearing equally. Only kinds weighted 0.5 or more get a 60 s version.
- Picks: a near-copy of a dropped dream (within 1.5 on the spread map, nearer it than any like) is left out, and a
  set shows at most one dream of a kind dropped more than liked (a second chance). Unvoted ground stays in: the
  surprises.

Measured on the first 12 votes: the spread map does not separate likes from drops (each dropped dream's nearest
neighbours were liked ones), so for now the kinds carry the steering; at a wider threshold (3.0) the map cut a rain
and a motif. The first steered batch (seed 4): its fresh dreams had none of cut, rhythm to pitch, FM bloom or noise
rhythm, its 60 s versions were rain and a hybrid (batch 3: chaos clock and rhythm to pitch), and the set's eight
dreams, re-picked under the final rule, hold no dropped kind. `--no-steer` makes a batch as before.
