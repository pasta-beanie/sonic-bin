# Day session, 7 Dec 2026: new pad voices, the pad's influence, a steward that holds and tries

Worked from Ben's brief (Sonic Bin Claude Code development brief, 7 Dec) and, mid-session, his
"hold, audition and revert" request. Everything ran on the Mac, offline, on fixed lineups: nothing
was bred, voted, saved to the population or sent to the Pi. Renders were run one at a time at the
lowest priority after the Mac slowed down (two at once was too much, ~12:15).

## Listen first (blind: open each folder's key.md only afterwards)

All under `renders/day-2026-12-07/` (git-ignored). Every file in a `listen/` folder is at the same
loudness (-20 LUFS), labelled A, B, C... in a shuffled order. Lineup A is the four you saved on
5 Dec (drone a00716, pad a00724, texture a00557, accents a00715), seed 17, so chords, weather and
accents fall at the same moments in every version.

1. **The original ambient passage.** `6_long_take/listen/A.wav` or `B.wav` (6 min; one of them is
   the world exactly as it is today).
2. **The same passage with the strongest new voice.** The other file in `6_long_take/listen/`: the
   bowed resonator pad heard at -10 dB, the world's wash a little lower. Shorter versions of every
   new voice in the mix: `2_sketches_mix/listen/` (90 s each, the pad enters at 0:08).
   The voices alone, on the same notes: `1_sketches_solo/listen/` (40 s each).
3. **Two pads swapped over an otherwise identical ensemble.** `3_pads/listen/`: set 1 is today's
   world (expect no difference), set 2 the wash stretched from each pad's own voice, set 3 each
   pad heard directly. Listen from 0:30, after the opening.
4. **A parent and its descendants.** `4_lineage/listen/`: set 1 the pad alone, set 2 the mix with
   the wash stretched from each pad. One parent, three near children (one gene each), one far child.
5. **Interaction off and on.** `5_couple/listen/` (5 min each: off, subtle, exaggerated).
   Where to listen: 1:56-2:12 and 4:20-5:00 (in the exaggerated version the clouds are at under
   half their density there; 2:12-4:20 is where they recover).
6. **One uninterrupted take for a bnsh_av visual.** The steward's 15 min take:
   `steward/act_A_take_listen.wav` (timestamps below). Or the 6 min takes in step 1-2.

## What changed (all switchable; off, the sound is identical)

Checked sample for sample: the baseline minute rendered before and after today's changes
(`renders/styles/ambient_day_baseline_seed17.wav` vs `..._after_...`) differs by exactly 0.

**1. Pads can make their sound three ways** (IDEAS 50, first step). A pad's genome may carry a
`[source]` table: the original wash, **soft FM** (a sine carrier on each chord tone and one
modulator; ratio, depth, a slow drift of the depth, a bloom that settles) or **noise through tuned
resonators** (ring time, spacing of the partials, colour, how much breath). Old genomes have no such
table and play exactly as before; the Pi's population never gets one by mutation (only a genome
that already has a source mutates it). Each new voice is matched in level to the original pad
tone (within ~2 dB from 180 Hz to 1.4 kHz), keeps the FM's sidebands under 4 kHz, and the
resonators ring out on their own for at most their ring time after a chord change.

**2. The pad's influence.** Confirmed: in today's world the pad organism is silent (-60 dB), and the
wash you hear is the world's own, built from one fixed voice. Two new ways for a pad to count:
- *shared:* the world's wash is stretched from the pad's own voice (its wave, brightness, detune
  and its source family). The page then says the pad is heard "indirectly"; votes on it are still
  refused, as before, so no full credit for an indirect influence (see questions).
- *independent:* the pad heard at -10 dB with the wash lowered (0.22 -> 0.13). Settings only.

**3. The drone makes room in the texture** (`couple`, off by default). As the drone gets louder
(its own layer, before the room, read each bar), the texture's clouds thin, by at most the amount
(20 % subtle, 60 % exaggerated), never under 30 %, faster to respond (6 s) than to let go (16 s).

**4. The steward** (your mid-session request). It holds the four by default. It waits 24 s after
any entrance, chord change or swap. If the mix stays out of its healthy range for three checks
(~12 s), it auditions one organism in the part most likely responsible, through the normal swap
(next bar line, 8 s crossfade); after that settles it keeps it if the problem improved and the mix
stayed healthy, reverts if worse, and returns to the old one after 60 s if unclear. Rarely, in a
long healthy stretch, it explores. A part it touched rests 150 s. Quiet is never a fault. It uses
no votes and no TouchDesigner. Not wired into live play yet: offline only (see next steps).

## What Ears measured

**New voices alone** (s4 total; the original wash 0.71): resonators 0.51-0.56, FM 0.41. Ears marks
them down mostly for "swell" (their loudness barely moves in 40 s) and FM also for "space" (narrow).
**In the mix** all score 0.80-0.81 (the world as it is: 0.80): the pad at -10 dB moves Ears little.

**Two pads, same ensemble** (how different the two pads make the mix):
| condition | pad heard? | brightness, pad 1 / pad 2 | spectral change | sample difference |
|---|---|---|---|---|
| 1 today's world | no | 165 / 165 Hz | 0.062 / 0.062 | -68 dB (identical) |
| 2 wash from the pad | indirectly | 197 / 219 Hz | 0.093 / 0.062 | large (but the wash is re-randomised) |
| 3 pad heard | yes | 138 / 133 Hz | 0.080 / 0.071 | -17 dB (subtle) |

Shared control gave the pad the clearest identity while the room kept its character.

**Parent and descendants** (resonator, bowed; alone / in the mix with the wash from the pad):
| | change | brightness alone | brightness in the mix | Ears alone / mix |
|---|---|---|---|---|
| parent | | 601 Hz | 197 Hz | 0.56 / 0.855 |
| child 1 | more breath (air 0.2 -> 0.4) | 820 Hz, twice the noisiness | 215 Hz | 0.61 / 0.854 |
| child 2 | darker (colour 0.5 -> 0.19) | 542 Hz | 185 Hz | 0.57 / 0.854 |
| child 3 | shorter ring (1.5 -> 0.54 s) | 625 Hz, more movement | 203 Hz | 0.55 / 0.855 |
| far child | back to a wash pad, plus 4 other changes | 264 Hz | 160 Hz | 0.71 / 0.838 |

All five were saved to disk, read back and checked identical before rendering
(`4_lineage/genomes/`). The near children keep the family's breathy, wide sound.

**Coupling:** at 20 % the clouds thinned to 80-100 % of their density (mean 89 %), at 60 % to
40-100 % (mean 68 %). Ears on the whole mix: no measurable difference (0.900-0.902). Whether it is
heard is for your ears.

**The steward's 15 min take** (lineup A, acting, 0 votes, no TouchDesigner):
- 1:20, 3:20, 5:44, 7:44, 11:12, 13:12: **holds** ("healthy").
- 9:20 **audition** (exploring, healthy stretch): texture a00557 -> a01014.
  10:12 **kept**: low-mid share -2.7 -> -4.6 dB, movement 2.8 -> 3.3.
- 13:36 **audition** (exploring): texture a01014 -> a02650.
  14:16 **reverted**: low-mid share rose 1.1 dB (over the 0.8 dB margin), back to a01014.

Its healthy range comes from three lineups in today's world (your save, your last reaction's four,
config.toml's donors): low-mid share at most -1.9 dB, movement at least 1.82. Your lineups were
inside it the whole time, as were two built to push it (a high drone, a loud low texture), so in
practice it mostly holds and occasionally explores. Shadow runs (`steward/shadow_*.json`) log the
same decisions without acting.

**Your reactions** (`renders/day-2026-12-07/reaction_history.md`, local only: it quotes your notes):
185 reaction events over 7 sessions (5-7 Dec), 7 notes, 1 saved moment.
- Ears does not separate what you liked from what you disliked: median score 0.82 liked, 0.84
  disliked (60 organisms; p = 0.62). a00716, the drone in your saved four, sits in Ears' bottom quarter;
  a00727 (net -15 from you) in its top quarter.
- Every one of your 11 pad votes was cast while the world muted the pad: they judged the wash.
- Variety of births per day: 0.69 (5 Dec), 0.66 (6 Dec), 0.80 (7 Dec): not shrinking so far, but
  that is births, not the living population; the Pi's snapshots would answer it properly.
- Questions 1-3 (what changes just before a reaction; combinations across sessions; states vs
  transitions) can't be answered yet: one moment of audio. About 30 moments over 3+ sessions would.

**TouchDesigner return path** (tested with synthetic pictures, no TouchDesigner): `/td/motion` on
port 7001 reaches the accents. A busy picture brings them more often (up to x2), a still one less
(x0.5), ~10 s to respond to a step, back to neutral when packets stop (after 1 s) or the loop is
off; nonsense values stay bounded. Your brief asks for the opposite polarity (dense image ->
fewer accents) and a "fraction of bright pixels" measure; neither was changed (your 3 Dec choice
stands until you say). TouchDesigner itself was not connected, so the patch side is unverified.

## Tests

- New: `tests/test_sources.py` (11), `test_steward.py` (8), `test_couple.py` (4),
  `test_td_return.py` (4): all pass.
- Full suite before the session: 350 pass. After (at the lowest priority, 13:20): 377 run, 375
  pass; the 2 failures (`test_pi_sync` end-state race, known flaky; `test_workbench` render) pass
  when run again on their own, twice each: timing under load, not breakage.
- `.venv/bin/python -m unittest discover -s tests -t .`

## How to switch things off

- New voices: a genome without `[source]` is the original pad. Nothing in the population has one.
- Pad conditions and coupling: not on in `sonic_bin/styles/ambient.py` or `config.toml`. To try
  one live, under `[nodes.styles.ambient]` in config.toml: `couple = { amount = 0.2, floor = 0.3,
  lo_db = -35.7, hi_db = -28.5 }`, or a `stretch` entry with `voice = "pad"`.
- The steward runs only through `python -m sonic_bin.tools.steward_run`.
- Back to before today: `git revert b669ca4` (the code) and delete the untracked files listed in git status.

## Git: something to check

Commit `b669ca4` (12:20, "7 Dec day session: ...; MIT license") was made and **pushed to GitHub**
during the session, not by Claude in this session: it holds the work up to ~12:15 and adds an MIT
`LICENSE` file. Since then, uncommitted: the lineage fix in `voice_lab.py`, `reaction_history.py`,
three test files and this report.

## Pi

Nothing to deploy yet. Before any of this goes to the Pi: its genome check would drop a `[source]`
table (it doesn't know it), and its breeder would need the new voices to judge such a pad.

## Not verified

- Live playback: everything was offline renders (the same group and engine code as live). No
  speaker, no live audio-thread timing, no habitat page.
- Whether the new voices, the indirect pad or the coupling sound good: measured, not heard.
- The steward live (it isn't wired into the app), and its healthy range beyond these lineups.
- TouchDesigner's own patch side of the loop.

## Next steps

- If a new voice wins: wire the shared-wash condition into the world behind a setting, then seed a
  few founders with a `[source]` so the Pi can breed them (after the Pi learns the table).
- The steward live: run its check on the main thread from Ears' live tap every bar, behind a
  setting, shadow first.
- Credit for an indirect pad: decide whether it may get votes (say half), then teach the page.

## Three questions for Ben

- Which sound would you miss if it disappeared?
- When the pad changes, does the room retain its character?
- Does the interaction feel like the musicians are listening to one another?
