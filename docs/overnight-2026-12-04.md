# Overnight plan: 4 December 2026 (unattended)

Ben is asleep. Work through the blocks in order. Each block ends with the full test suite passing and one commit. Morning deliverable: `docs/morning-2026-12-04.md` (see block 6).

## Rules for the night

- **No taste calls.** Anything that needs Ben's ears (levels, which sounds belong to a style, how often things change) gets a sensible default plus an entry in `IDEAS.md` marked `open (taste)`. Build it so the choice is one setting in `config.toml`.
- **Evolve mode stays as it is.** Only the four-node mode (`python3 run.py nodes`) changes, except where a block says otherwise.
- **Delete nothing.** Leave `td/`, `.toe` files, `evo/archive`, `evo/snapshots`, `collab-notes/` and `renders/` alone, except for adding new renders.
- **Commit after every block,** with tests green. If a block's tests fail three attempts running, revert that block's changes, write down why in the morning report and move on.
- **Use Ears for every sound claim** (`python -m sonic_bin.ears ...`, offline renders, not live listens, see IDEAS 38). Put numbers in the morning report, not adjectives.
- **Stop at 07:30** or if free disk drops below 2 GB.

## Block 0: secure yesterday's work (about 15 min)

1. Run the full test suite.
2. Commit the uncommitted four-node evolution work (`sonic_bin/nodes/evolution.py`, `group.py`, `population.py`, `habitat.html`, tests, plan doc, config) as one commit, with the usual attribution. Don't commit the `td/` changes or `.DS_Store`.
3. Create the branch `overnight-2026-12-04` and do everything else there.

## Block 1: styles, ambient and chip (plan stage 4, the main job)

`STYLES` in `sonic_bin/nodes/group.py` holds only `idm`. Add `ambient` and `chip` from the table in `docs/plan-four-nodes.md`:
- **ambient:** slow or barely felt tempo, pulse as the clock or a soft heartbeat, harmony wide and long, texture sparse, longer chord holds, melodic score leaning on chord fit and long smooth lines.
- **chip:** about 120-160 bpm, tight simple kick and snare grid, melody and fast arpeggios on square/pulse waves, bouncing bass, frequent earned chord changes, score leaning on catchy figures and clear chord fit. Chip needs band-limited squares (IDEAS 3): build them first so high steps don't alias.
- **Which organisms can play in a style:** measure each one (speed, density, sustained or percussive, brightness), extending the five niches. A hand tag in a small file (`evo/style_tags.toml`) always wins. Each style keeps its own pool and lineage, as the plan says.
- **Choosing:** a key in the habitat page (and the terminal) cycles styles on the next 4-bar line; the style name goes to TouchDesigner (block 3).

Check with Ears: render 3 minutes of each style from the same seed and compare tempo, onsets per second, sustain, brightness and low band. The three must differ clearly in the numbers. If two look alike, adjust the style blocks, not the organisms.

## Block 2: saving combinations

- One key (S) and a button in the habitat page save the current four plus tempo, chord and style to `evo/combos/<style>/<time>.toml`.
- Another key (L) loads the newest one in the current style, or cycles through saved ones; picking a style can start from a favourite in it.
- A save counts as the strongest taste vote for each of the four organisms (state the weight as a setting, default 2 votes each, and log it as `open (taste)`).
- Tests: save, reload, file format, vote weight.

## Block 3: a simple TouchDesigner contract for the four-node mode

Same spirit as phase 8 part B: few addresses, every value 0-1, smoothed, capped at 30 a second.
- `/sb/node/bass`, `/harmony`, `/melody`, `/texture`: each node's level (0 while resting)
- `/sb/node/<role>/energy`
- `/sb/pulse/beat` (a single 1 per beat, as IDEAS 36 decided) and `/sb/pulse/bar`
- `/sb/chord/change` (single 1), `/sb/score` (melodic score), `/sb/style` (string)
- Check it with `tools/fake_td.py`: measure the message rate and include it in the morning report.
- Add a short section to `docs/td_quickstart.md`: "four bands around a central beat", one TD operator chain per address. Don't touch the `.toe` files.

## Block 4: one small fix (only if time allows)

IDEAS 38: Ears live listens stall the interpreter when the events are sent back. Send them in chunks (or thin the 25 Hz sensor streams). Measure the stall before and after for a 5-minute listen with `--device none`.

## Block 5: feed the population (last, about 3 hours)

On 4 December the living 16 were melody 16, texture 16, bass 4 and harmony 1, so harmony and bass newcomers are scarce. The "every part stays alive" rule is now committed.
- Close anything that plays audio, then run `caffeinate -i python -m sonic_bin.evo.overnight --hours 3 --workers 4` in the background.
- Before and after, record how many living organisms have a bass, a harmony, a melody and a texture part, plus the overnight summary's diversity numbers.
- Don't code while it runs (the breeder is the population's only writer and needs the CPU).

## Block 6: morning pack for Ben

Write `docs/morning-2026-12-04.md`, one screen long, plain words:
1. **What got built**, one line per block, with commit hashes. What didn't, and why.
2. **Listen first:** 3 renders, one per style, in `renders/overnight-2026-12-04/`, about 2 minutes each, and the one command to hear each style live.
3. **Numbers:** the style comparison table from block 1, the TD message rate, the population counts before and after.
4. **Taste questions:** at most 5, each answerable in a word (for example "chip tempo: 140 or 160?").
5. **One suggested next step.**

Then update `JOURNAL.md` with an Experiment entry for the night and the plan doc's stage 4 section.
