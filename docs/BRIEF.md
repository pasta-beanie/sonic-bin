# sonic-bin: brief for agents

Read this first if you are an agent starting work here. It says what the project is, what is live, what you must not break, and how to work with Ben. Details live in the files it points to. Last updated 8 Dec 2026.

## What it is

sonic-bin is a cybernetic music experiment by Ben (neuroscientist and creative coder, @bnsh_av). A population of sound **organisms** evolves on its own. Four of them play together as one generative ambient soundscape: a **drone**, a **pad**, a **texture** and sparse **accents**, in one shared room with slow weather and no beat. A Raspberry Pi breeds new organisms around the clock, **Ears** listens to and judges every newborn, votes teach a taste model, and Claude reviews the runs and corrects the system. It also drives TouchDesigner visuals over OSC.

North star: music Ben would post under @bnsh_av without apologising for it. The 60-second clip phase ended on 5 Dec 2026; the work now is the musical ecosystem (Pi nursery, the habitat UI, live performance, TouchDesigner outputs).

Use the words in `GLOSSARY.md` (organism, part, node, group, world, offer, verdict, four, visitor...). Design decisions are in `docs/adr/`.

## What runs where

| Place | What runs | How to reach it |
|---|---|---|
| Mac (main machine) | The live set (`run.py`), the habitat page at http://127.0.0.1:8765, Ears, Dreaming Ears, renders | This repo |
| Raspberry Pi 5 | The **breeder** (nursery), always on. The Pi pages on :8770 (dream desk, read-only Nursery page). The radio server on 127.0.0.1:8771 | `bencpi@raspberrypi.local`, only through `sonic_bin/tools/pi_link.py` |
| bnsh.io (public) | The **radio** at https://bnsh.io/sonic-bin/: the Pi renders a 90 s "four" every 40 min; real listeners vote and write notes | Cloudflare tunnel to the Pi's radio server. See `docs/radio.md` |

## Hard rules

1. **Never stop or disable breeding on the Pi.** Never stop any Pi service without Ben's yes. Updating code on the Pi (git pull, restarts) only on his yes.
2. **The radio is public and live.** `sonic_bin/evo/radio.py`, `deploy/sonic-radio*`, `config.toml [radio]` and anything touching visitor verdicts reach real listeners and the Pi's breeding. Treat changes there as production changes.
3. **Visitor weights and limits are Ben's taste calls** (IDEAS 52, ADR 0002). Don't change them. Visitors cannot kick (off since 7 Dec).
4. **The repo is public.** `media/liked-songs/` (other people's music), vote inboxes and secrets never go into git. Secrets go in `config.local.toml`.
5. **Don't widen scope without asking.** Break big ideas into small shippable steps and say plainly when something is too ambitious.
6. **Watch for other sessions.** Several Claude sessions may work in this repo and in shared files at once. Read before you overwrite; don't commit someone else's half-done changes.

## How to work here

- Python: always `.venv/bin/python`, never system `python3`.
- Tests: `.venv/bin/python -m unittest discover -s tests -t .` (no pytest). The full suite takes about 10 minutes, so for small changes run only the tests that cover what you changed. Known flaky ones: TestLiveTap under load, the pi_sync end-state race, notes review timing.
- Render: `.venv/bin/python -m sonic_bin.tools.render_styles ambient <seed> --seconds 60 --tag <tag>` writes `renders/styles/ambient_<tag>_seed<seed>.wav`.
- Listen: `.venv/bin/python -m sonic_bin.ears listen --wav <file> --name <name>`, then look at the images it writes (`docs/ears.md`).
- Compare with Ben's liked tracks: `.venv/bin/python -m sonic_bin.tools.style_profile compare ambient <file>.wav` (0 = inside their range). Compare like with like: a 60 s clip can't show a whole track's slow swell.
- Offline listening always goes through **Audition** (`evo/audition.py`); nothing else builds a group offline.
- Sound changes should be bit-identical unless the change is meant to alter sound; say which.

## Working with Ben

- Ben directs the work and does not read code. Report in plain words: what it sounds like, what Ears measured, what changed. No code walkthroughs, short reports.
- Listen with Ears (and look at its images) before any musical claim. Trust your own Ears-based judgement and bring Ben only the close calls; his ear overrules the metric.
- His taste so far: dark, warm, vast ambient with a rumble floor; no whistle, no walking bass; liked organisms bore him on a second hearing. See `docs/ambient-styles.md` and `docs/listening-log.md`.
- Commit each change he accepts and push to `main`. Commit messages say in plain words what changed and why.
- Writing for publication: no em dashes; clear, not academic; evidence kept apart from speculation.

## Map of the code

- `sonic_bin/nodes/`: the live group of four (group, seats, key moves, beds, reactions, saved combinations, quorum sensing, the steward and the homeostat steward).
- `sonic_bin/styles/`: the one world, `ambient.py`. The old worlds are at git tag `before-merge-worlds`.
- `sonic_bin/evo/`: organisms, genomes, breeder, fitness, taste model, verdicts, mailbox, audition, radio, Pi pages, the nutrient field (a dry run).
- `sonic_bin/ears/`: the listener (features, aspects, motifs, moments, plots, descriptions).
- `sonic_bin/dreaming/`: Dreaming Ears (dreams, synth dreams, spread, blind sets, dream desk, founder route).
- `sonic_bin/dsp/` and `sonic_bin/engine/`: sound sources, effects, the audio thread and clock.
- `sonic_bin/web/`: the habitat page and the shared page server (`pages.py`).
- `sonic_bin/tools/`: render, compare, live judge, Pi link and sync, workbench.
- `deploy/`: systemd units for the Pi. `td/` and `touchdesigner/`: the visual side (`docs/td_quickstart.md`).

## Where things are written down

- `README.md`: how to run it and what each control does.
- `GLOSSARY.md`, `docs/adr/`: words and decisions.
- `IDEAS.md`: the numbered backlog. `docs/parked.md`: ideas set aside and why.
- `JOURNAL.md`, `docs/overnight/`: what happened in each session (newest: `2026-12-07-day-session.md`).
- `docs/listening-log.md`, `docs/describe-log.md`, `docs/dream-log.md`: what Ears heard and Ben's votes.
- `docs/plan-*.md`: plans. The latest, `docs/plan-deepening.md`, is fully done.
- Issues: GitHub Issues on `pasta-beanie/sonic-bin` via `gh` (`docs/agents/issue-tracker.md`).
- Slash commands: `/sound` (three clips from a description), `/dream` (Dreaming Ears), `/notes` (patterns in Ben's and listeners' notes).

## Where things stand (8 Dec 2026)

Three self-organising loops were built on 8 Dec, each behind its own switch in `config.toml`, all off (IDEAS 56 to 58; how they fit together is in the 8 Dec note of `docs/listening-log.md`):
- **Homeostat steward** (`[steward] homeostat`, `nodes/homeostat.py`): inside the mix. A part that leaves its safe range of loudness or brightness has its level, room send and coupling rewired at random; a swap is the last resort. The steward itself has acted live since 7 Dec (`[steward] mode = "act"`). Try it offline: `python -m sonic_bin.tools.homeostat_run disturb`.
- **Quorum sensing** (`[nodes.styles.ambient] quorum`, `Group._quorum`): between voices. Two genes on every part decide when it comes in and backs off; the drone is exempt. The genes are in the genome schema, so the Pi breeds them only after a code update there (Ben's yes). Try it offline: `python -m sonic_bin.tools.quorum_run`.
- **Votes as weather** (`[nutrients]`, `evo/nutrients.py`): across generations. A nutrient field fed by votes. Live since 8 Dec 18:23 on the Pi (`[nutrients] mode = "on"`, Ben's yes; the Pi's code is at `main` as of that update, so quorum sensing also reaches its judging and the radio's new fours): the breeder reads the field every 10 minutes, the well fed breed and play likelier (x0.5 to x2), the starved go dormant (kept in `archive/`, listed in `state.json` `dormant`, able to wake). It acts only where the breeder runs, so on the Pi. Off, nothing reads it and sleepers wake at the breeder's next start. See what it would do: `python -m sonic_bin.tools.nutrients_dry`.

Never run two renders at once on the Mac (8 Dec: it slowed to a crawl); one at a time, with `nice`.

Done recently:
- The radio went live on bnsh.io; visitor votes move fitness, at half weight in the taste model.
- Dreaming Ears with synth dreams: liked dreams become founders the Pi breeds from; the Pi's private page is now a dream desk.
- An architecture pass made one module for each job: verdicts from every page (`evo/verdicts.py`), every trip to the Pi (`tools/pi_link.py`), one founder route (`dreaming/founder.py`), one page server (`web/pages.py`).

Open threads (ask Ben before picking one up):
- The three loops' open calls: the homeostat's brightness ranges and its wrong-way rule, taking the quorum genes to the Pi, and the nutrient field going live (`docs/parked.md`, IDEAS 56 to 58).
- A start-up audio spike in the live set.
- Three habitat page tweaks parked in the 6 Dec session notes.
- Polyrhythm / pendulum mode (IDEAS 48, `docs/plan-polyrhythm.md`), planned, not built.
- Sound notes from the clip phase in `docs/parked.md` (the low band's stillness, longer dreams, dream chains).
