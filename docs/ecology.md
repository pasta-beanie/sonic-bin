# The nursery's ecology: audit, baseline and the first curiosity step (7 Dec 2026)

Worked from `docs/SONIC_BIN_AUTONOMY.md` (the roadmap) and `docs/BRIEF.md`. Everything here ran in
the cloud on a copy of the Pi's population as the Mac held it at 17:55 on 7 Dec. Nothing ran on the
Pi or the Mac, nothing was deployed, no votes were cast, and no weight, limit or kick rule changed.

## 1. Audit: the roadmap against what exists

| Roadmap part | Exists | Partly | Missing |
|---|---|---|---|
| 1 Curiosity, quality-diversity | Shared fitness (six sound measures plus copies of parts), four niches, the cull takes from the most crowded niche, family cap, fresh blood every 50 births, extinct founders return, the stop rule on sound distance. Dreaming Ears has its own map of a batch (`dreaming/spread.py`) and steers by votes. | Every birth's measures are kept for ever (lineage and fossils) and every genome stays in the archive, but nothing read them as a map or bred from them (IDEAS 23). | A map of what was heard, and anything that goes back to its empty corners. **Built here** (sections 3-4). Dreams do not yet search the nursery's gaps: the two maps use different measures. |
| 2 Meta-homeostat | The thermostat, the stop rules, the taste gate (taste steers only as far as it predicts votes), bolder mutation for weaker parents. The steward for the live mix (offline only). | | Anything that changes breeding conditions from ecology measures. **Shadow only, built here** (section 6). |
| 3 Symbiosis | Group, seats, reactions, saved fours (each of the four gets votes), the steward, the drone making room for the texture. Radio votes are cast on fours. | | Fitness hears an organism playing all four parts itself, never in company. No relational score. |
| 4 Memory | Sensory: Ears' live tap. Episodic: moments (the minute around each reaction), saved fours, habitat notes. Semantic: the taste model, dream steering. Evolutionary: genomes, lineage, fossils, inherited controller memory. | Moments are kept but nothing rebuilds their conditions. | Reusing an episode as a starting point. |
| 5 Habituation | The taste model reads only a voter's first vote on an organism ("a second-hearing dislike means heard it enough"). The live chooser prefers parts not yet heard this session. | | Exposure counted across sessions, and recovery. One real gap: selection fitness (`population.score`) still subtracts every later dislike, so familiarity is charged as poor quality there. That is a taste call for Ben (question 3 below). |
| 6 Bounded research | Claude's goal loops and session logs. | | A repeatable harness. **Built here**: `tools/breeding_trial.py`. |
| 7 Listening interface | Habitat page, dream desk, radio, one verdict route. | | An "Intrigued" verdict. Needs a small design decision first. |

## 2. Baseline (1,230 births under today's rules, 6 Dec 20:40 to 7 Dec 17:55, 21 h)

`python -m sonic_bin.evo.ecology report` prints this for any population. It only reads.

| Question | Measure | Value |
|---|---|---|
| Acoustic diversity | mean distance between the 16 living (the stop rule's measure) | 0.487 (stop rule 0.25; 0.36 on 6 Dec) |
| | niches and keys among the living | 4 of 4 niches, 13 keys |
| Coverage | map cells births have reached | 75 of 96 |
| | cells whose best scores 0.75+ | 71; **58 of them have no living organism** |
| Novelty | distance to the 5 nearest of the 400 births before | flat: 0.072, 0.075, 0.069, 0.074 per 200 births |
| Stagnation | new cells per 200 births | 36, 13, 10, 10, 5, 1 |
| Repetition | births within 0.03 of an earlier one | 45 % |
| | births that are the same sound as an earlier one | **33 %** |
| Lineage | biggest family; living from dreams | 8 of 16; 5 |
| Taste | model weight; predicted liking of the living | 0.20; 0.80 on average |
| Cost | births an hour on the Pi; still living | 58 (one a minute); 1.3 % |

What it says:

- **Today the living are varied.** Dream founders did that: 5 of 16 living come from dreams.
- **The nursery forgets.** With 16 places it holds 13 cells; 58 good corners it found have nobody
  living in them. The genomes are all still in the Pi's archive.
- **New ground is running out on this map.** Novelty per birth is steady, but new cells have nearly
  stopped. Part of that is the map filling up (96 cells is small).
- **A third of the Pi's listening re-hears a sound it already heard.** Of 785 one-parent children,
  47 % sound the same as their parent. Changes to the weather genes were silent 14 times of 14, the
  room's 34 of 39, the pad's 46 of 62, the accents' 26 of 37 (the world sets the room and weather and
  mutes the pad: the Workbench sweep found the same on 6 Dec).
- One of the six "sound distance" measures, noisiness, never moves (always about 0).

## 3. MAP-Elites: no rewrite needed

The quality-diversity idea needs three things: a way to place a sound, a quality score, and a best
kept for each place. sonic-bin has all three already. The pre-listen places and scores every
birth; the record keeps it; the archive keeps the genome. So the map (`evo/ecology.py`, the
**atlas**) is only a way of reading what is there:

- **Where:** the four existing niches cut finer on the same measures. Bright (150 / 250 / 400 Hz),
  swell (3.5 / 5 / 8 LU), width (0.3 / 0.5), spectral change (0.07): 96 cells. The edges sit near
  the quartiles of the baseline, and the niche edges (400 Hz, 5 LU) are kept.
- **Quality:** Ears' pre-listen score only. No votes and no predicted taste, so the map cannot
  shrink to what the taste model already likes.
- **Ben's verdicts on quality stand:** an organism he kicked out, or disliked at first hearing, is
  never a cell's best. A dislike after a like is read as familiarity and does not count against it.
  Visitors' votes are not read.

## 4. The increment: a curious offspring (off by default)

`[evolution] curious_every = N`: every Nth offspring is a mutated copy of the best organism ever
heard in a cell where nothing lives now, the rarely visited cells likelier. It is pre-listened,
accepted and culled like any other, so it costs no extra listening. With 0 (the default, and what
is in `config.toml`) breeding is exactly as before, and a test holds that.

Expected audible effect: none straight away. Over days, organisms from corners the population had
dropped should turn up again among the living.

## 5. The trial

`tools/breeding_trial.py`: two copies of the same population, the same seed, 100 births each, one
with `curious_every = 5`; then again with a second seed. 400 births, 65 minutes on 4 cloud cores
(9.5 s a birth). A cloud pre-listen of three living organisms matched the Pi's numbers exactly.
Caveat: the copy held 118 of the 1,230 genomes (the Mac does not sync the archive), so the trial's
map had 22 corners to go back to; the Pi has all of them.

| | seed 1 as it is | seed 1 curious | seed 2 as it is | seed 2 curious |
|---|---|---|---|---|
| good births in rarely visited cells | 8 | **14** | 9 | **19** |
| novelty of the births | 0.070 | 0.074 | 0.078 | 0.087 |
| median score of the births | 0.816 | 0.809 | 0.827 | 0.824 |
| same sound as an earlier birth | 35 | 39 | 26 | 27 |
| new cells | 0 | 0 | 1 | 2 |
| distance between the living at the end | 0.468 | 0.487 | 0.470 | 0.486 |
| median score of the living at the end | 0.823 | 0.847 | 0.834 | 0.843 |
| living that descend from a curious birth | | 4 of 16 | | 3 of 16 |

- It does what it was built for: about twice as many good births in the rare corners, in both
  seeds, with no loss of score.
- The effect on the living is small: 0.02 more distance in both seeds, which two seeds cannot tell
  from chance. Of 18 curious children per run, 2 and 1 were still living at the end; most are culled
  within 100 births.
- It does nothing about the repeated sounds.

**Heard with Audition and Ears** (70 s each, images inspected; files in the project's `curiosity/`
folder, all at the world's loudness):

- `home_a03231`: the living organism the taste model rates highest. A still stack of steady tones
  from 80 Hz to 1 kHz over the rumble floor; one faint accent in 70 s.
- `curious_a03255` (score 0.92, a corner with 2 births before): the same floor and a 116 Hz chord,
  with the "alien transmission" recording chirping and sweeping at 1-4 kHz. Ears sees the
  recording's loop come round every 24 s.
- `curious_a03315` (0.88, still living at the end): dark (222 Hz), strong tones at 440 and 655 Hz
  that keep changing, four bell-like accents, the loudness moving 6.7 LU.
- `curious_a03295` (0.76): the unfamiliar one. Brighter (454 Hz), 85 % of its energy in the
  middle, only 4 % under 60 Hz, a chord that moves every 9 s, clear bell accents, very wide. It is
  outside the taste written down so far (dark, rumble floor), which is why it is worth a listen.
- `curious_a03280` (0.76, still living): dim and very steady (3.3 LU), a fast-changing top.

## 6. The shadow regulator

`python -m sonic_bin.evo.ecology shadow` reads the measures and says what a regulator would do with
its one control, `curious_every` (off, 50, 25, 10), one notch at a time, and appends that to
`logs/ecology-shadow.jsonl`. It changes nothing and is run by hand; the breeder never calls it.

It presses for more curiosity only when two of four signs agree in the latest 200 births: novelty
under 0.060 (baseline 0.069-0.075), more than 55 % repeats (baseline 40-48 %), 400 births without a
new cell, the living closer than 0.30 (the stop rule is 0.25). With none pressing and novelty at
0.080 or more it eases off. On today's population it says **hold: inside every band**.

Not built, on purpose: any control over mutation, selection, votes, visitors or the radio.

## 7. Uncertain

- Two seeds and 100 births are a small trial; the gain among the living is not established.
- The map's edges come from one day of births. Another day may want other edges.
- "New cell" stops meaning much once most of 96 cells are reached.
- Whether what comes back from a rare corner is worth hearing is Ben's call, not Ears'.
- On the Pi the atlas is built once when the breeder starts, by reading the whole record (0.4 s
  for 1,230 births in the cloud; the fossils grow about 1.5 MB a day). Not timed on the Pi.

## 8. Rollback

- The setting: `curious_every = 0` in `config.toml` (it is 0 now). Nothing else is needed.
- The code: `git revert` this commit. `evo/ecology.py`, `tools/breeding_trial.py` and
  `tests/test_ecology.py` are new files; `evo/breeder.py` gains `atlas_of`, `make_curious` and
  `make_next`. No new state files: the atlas is read from the record each time.
- The trial left nothing in any real population. Its copies are in the cloud only.
- One 63 KB temporary file is on the Mac: `renders/_claude_tmp/ambient-genomes.tgz` (git-ignored).

## 9. Next steps the evidence points to

1. **Stop re-hearing the same sound** (the 33 %). The record already shows which gene changes are
   silent in this world; the breeder could learn that from its own births and change something
   audible instead. Worth up to a third more real exploration for the same Pi time.
2. **Let rare finds stay a while** before the cull, so Ben can hear them (a short grace period, or
   a few of the 16 places held for rare corners). This changes who lives: Ben's call.
3. **Familiarity in fitness** (question 3).
