# sonic-bin: next steps, 8 Dec 2026

A read-only look at the whole project: its shape, what is wasted, and where it should go next.
Nothing was changed to make this report. Today's code audit (`docs/audit-2026-12-08.md`) already
covered bugs line by line, so this one looks at shape, waste and direction.

## 1. North star

> Music Ben would post under @bnsh_av without apologising for it, made by a self-organising
> ecosystem where his main job is to listen and say what he likes.

## 2. Architecture map

```
Raspberry Pi (always on)                     Mac (live set)
  breeder -> Ears pre-listen -> population     run.py -> app (Session)
  radio server -> bnsh.io (public votes)         -> group of four (drone, pad, texture, accents)
  dream desk + Nursery page (private)            -> one ambient world -> audio engine -> speakers
        ^                                        -> OSC out -> TouchDesigner -> OSC in (picture steers sound)
        |  pi_link / pi_sync (pulls, votes)      -> habitat page :8765 (votes, notes, saves)
        +----------------------------------------+
  Offline on the Mac: Audition -> render -> Ears (features, aspects, motifs, images)
                      Dreaming Ears -> blind sets -> founders -> Pi
  Every vote from every page -> one verdict route -> fitness + taste model -> breeder
```

- **Size:** about 26,000 lines of Python in the app, 8,700 in tests (69 files), 2,500 of web pages.
  Five dependencies, all pinned.
- **Biggest packages:** evo (5,800), tools (3,600), dreaming (3,300), ears (3,300).
- **State:** files on disk (genomes, lineage, vote inboxes), settings in `config.toml`.
- **Shape:** good. The 7 Dec pass left one module per job (verdicts, Pi link, founder route, page
  server).

## 3. Findings

### Unbounded growth (confirmed)

- The Mac's disk is 95% full with 10 GB free. Ears sessions hold 13 GB across 866 sessions, renders
  12 GB (6 GB from 7 Dec alone), dreams 3.6 GB. Nothing prunes them on its own. This is the thing
  most likely to break first: a long render or an overnight run can fill the disk.
  (Corrected later on 8 Dec: a manual prune command already existed, `python -m sonic_bin.ears
  prune`; nothing ran it. See the update at the end.)
- The radio keeps each visitor's request times until restart (tiny, already noted in today's audit).

### Performance

- Confirmed by the ecology baseline (`docs/ecology.md`): a third of the Pi's births are the same
  sound as an earlier one, so about a third of its listening time is wasted (IDEAS 53).
- Suspected: the start-up audio spike in the live set (open thread, not profiled).
- Suspected: the full test suite takes 10 minutes and has three known flaky tests, so it rarely
  gets run whole.

### Dead or half-dead code

- The old control system is still wired into the engine: `sonic_bin/cyber/regulator.py` (587 lines)
  plus the pieces `homeostat`, `granulator_texture`, `test_pattern`, `test_pattern_cyber` and two
  generators. The four-node instrument does not use them. About 1,100 lines.
- Three tools nothing refers to: `voice_lab`, `reaction_history`, `reservoir_resonator` (730 lines).
- The old habitat page (`sonic_bin/web/habitat.html`, 827 lines) is still served at `/classic` as a
  fallback from 5 Dec.
- `td/` holds ten numbered `.toe` files (loop, loop2 ... loop5) in a public repo, and `loop5.toe`
  has an uncommitted change.

### Duplicated logic

- Two maps of "where a sound sits": Dreaming Ears' spread map (`dreaming/spread.py`) and the
  nursery's atlas (`evo/ecology.py`). They use different measures, so a dream and an organism
  cannot be placed on the same map.
- Four TouchDesigner docs overlap, and one points at a file that no longer exists (already flagged
  in today's audit).

### Overly complex

- `sonic_bin/app.py`: one Session class of about 420 lines and a 161-line `run`.
- `sonic_bin/web/bridge.py`: one 170-line function holds every page route.
- Neither is urgent. They work and are tested.

### Slop and drift

- IDEAS.md is mostly retired rows: about 12 of 55 are still open.
- BRIEF.md says "7 Dec" and still calls the steward offline, though it now acts live.
- The Pi runs older code than `main`: three of today's fixes wait for Ben's yes.

### The real bottleneck

**Evidence:** six blind listening folders from 7 Dec (`renders/day-2026-12-07/`) have no votes
logged. New pad voices, the drone making room, the shared wash and the curious offspring are all
built and switched off. The taste model has 114 votes and predicts 68% (chance is about 50%).

**Reading (an interpretation, not a measurement):** the system now builds faster than it gets
listened to. The queue of unheard work is longer than the queue of unbuilt ideas.

## 4. Brainstorm

### Architecture

- One shared map for dreams and organisms, so curiosity can aim dreams at the nursery's empty
  corners.
- Retire the old control system behind a git tag, as with evolve mode.
- A storage rule: keep the newest N Ears sessions and anything voted on, drop the rest.

### Bugs and robustness

- A disk check before any render or long run: refuse to start under 5 GB free.
- A fast test set (under a minute) that always runs, with the flaky three moved out of it.

### Reducing slop

- Trim IDEAS.md to open rows and move the retired ones to an archive file.
- One TouchDesigner doc instead of four. Keep `loop5.toe`, tag and remove the older ones.
- Drop `/classic` if Ben has not opened it since 5 Dec.

### Where it can go

- A weekly "listen list": one page with everything waiting for Ben's ear, shortest first.
- Rests instead of penalties: a later dislike rests an organism for a while (IDEAS 55).
- Reserved places for rare finds, so they survive long enough to be heard (IDEAS 54).
- An "Intrigued" verdict (needs a small design decision first).
- **Bold:** a posted piece every week, cut by the system. The steward already makes 15-minute
  takes. Let it pick its best stretch, pair it with the TD picture and hand Ben one file to
  approve. Too big as a whole; the smallest version is "pick the best 60 seconds of last night's
  take with Ears".
- **Subtract:** freeze new mechanisms for a week. Only listen, vote and switch on or delete what
  is already built.

## 5. Prioritised next steps

| Item | Impact | Effort | First shippable step |
|---|---|---|---|
| Listening session on the 7 Dec folders | High | S (Ben's time) | Vote on `6_long_take` and `3_pads`; log it and switch on or delete each feature |
| Free the disk and add a storage rule | High | S | A list of what can go, with sizes, for Ben's yes |
| Update the Pi to `main` | High | S | Ben's yes, then pull and restart the three services |
| Stop the Pi re-hearing the same sound (IDEAS 53) | High | M | Skip mutations of genes the world cannot play; trial on a copy first |
| Rests instead of penalties (IDEAS 55) | High | M | Trial on a copy; Ben's call on how long a rest lasts |
| Best 60 seconds from a steward take | High | M | Ears scores each minute of one existing take and names the winner |
| A listen list page | Medium | M | A plain list of unvoted folders on the habitat page |
| Reserved places for rare finds (IDEAS 54) | Medium | M | Trial with 2 of 16 places held, on a copy |
| Retire the old control system and unused tools | Medium | M | Tag, remove the four old pieces, run the regression test |
| One map for dreams and organisms | Medium | L | Place one dream batch on the atlas, read-only |
| Fast test set | Medium | S | A named list of quick tests in the brief |
| Tidy IDEAS, BRIEF and the TD docs | Low | S | Archive retired IDEAS rows |
| Drop `/classic` and old `.toe` files | Low | S | Tag, then remove |
| Split Session and the page routes | Low | L | Leave until one of them blocks a change |

Effort: S under an hour, M half a day, L one to three days, assuming work through Claude Code.

## 6. Quick wins

1. Free the disk (Ben's yes on a list).
2. Update the Pi (Ben's yes).
3. A 30-minute listening session on two folders.

## 7. Recommended next move

**The listening session.** Four finished features are waiting on Ben's ear, and every breeding
idea after that depends on fresh votes more than on new code.

## 8. Total effort

- High-impact items: about 2 days of Claude's work plus roughly an hour of Ben's listening.
- Everything: about 5 to 6 days.
- Caveat: the breeding changes need trials on copies and Ben's taste calls, so those estimates are
  the shakiest.

## Update, later on 8 Dec: the disk item is done

- **Cleanup (Ben's yes):** 779 files, 17.6 GB, moved to the Mac's Trash in a folder named
  `sonic-bin-cleanup-2026-12-08` (the space is free once the Trash is emptied). That is the audio of
  626 Ears sessions from 5 and 6 Dec (their notes, numbers and images stay), five raw steward takes
  whose level-matched copies stay, the clip-phase renders Ben did not pick, and the 5 Dec overnight
  render. Kept: the six unvoted 7 Dec listening folders, the dream sets, Ben's picks (iter04b,
  iter07, iter07b, iter12, iter17), the `dark_void_reddit` clips and the 7 Dec baseline clips.
- **Storage rule (built):** every Ears listen ends by dropping the audio of sessions older than
  7 days. A session keeps its audio however old if a dream was made from it or a log or doc names
  it. Ears' listen, `render_styles`, `describe_render`, `steward_run` and the dream commands that
  render do not start with under 5 GB free, and say so in one sentence (`sonic_bin/tools/disk.py`).
  No sound changed. Nothing on the Pi runs these commands.
- **Not built:** renders have no automatic rule (a human decides which clips matter), and audio is
  still uncompressed. Converting kept audio to FLAC remains an option; the saving is unmeasured.
