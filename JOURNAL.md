# Design journal (Phase 6.5 onward)

The emergent design loop: hypothesis, then implement, render, listen with Ears, judge, and keep or revert. Every change that joins the gene pool has passed the full test suite first.

---

## Experiment 1: does fitness discriminate? (2026-12-01)

**Hypothesis.** The first fitness function gave the six founders scores from 0.50 to 0.84. But *structure* (0.77–1.0) and *recovery* (0.33–0.99) were nearly saturated, so selection would hardly see them.

**Change.**
- **Structure:** a repetition must stand out more clearly from the background to count at a timescale.
- **Recovery:** an organism must get back to genuinely settled (tension ≤ 0.2) within 25 s. Before, merely returning to its pre-disturbance tension counted, even if it was never settled. A disturbance that barely moved it now scores a neutral 0.6.

**Ears / numbers.** Founders before → after:

| Founder | Before | After | Main reason |
|---|---|---|---|
| automaton | 0.65 | 0.65 | |
| beat | 0.71 | 0.63 | recovery 0.99 → 0.6: it barely felt the disturbance |
| breath | 0.84 | 0.85 | |
| lattice | 0.66 | 0.44 | structure 1.0 → 0.3: no repetition beyond 2 s |
| logistic | 0.50 | 0.44 | |
| text | 0.71 | 0.54 | recovery 0.88 → 0.0: it never settles again |

**Verdict.** Kept. The spread doubled, and each drop has an audible reason.

---

## Experiment 2: why does the population collapse onto one lineage? (2026-12-01)

**Observation.** After 14 births, all 8 living genomes descended from *breath*, the founder best at homeostasis.

**Hypothesis.** Without diversity pressure, tournament selection is greedy. Fitness sharing (an organism's fitness is divided by how many living organisms sound like it, using Ears descriptors: loudness, brightness, density, silence, noisiness, width and repetition) should keep several lineages alive.

**Experiment.** 30 births from the same founders, population 10, two seeds per condition.

| Condition | Founder lineages alive | Sound spread | Mean fitness | Best fitness |
|---|---|---|---|---|
| no sharing | 2, 2 | 0.07, 0.39 | 0.81, 0.73 | 0.94, 0.78 |
| sharing, σ 0.35 | **5, 4** | **0.46, 0.51** | 0.60, 0.58 | 0.79, 0.74 |
| sharing, σ 0.20 | 2, 3 | 0.40, 0.60 | 0.68, 0.59 | 0.82, 0.76 |

**Verdict.** Kept, with σ = 0.35. Diversity is the point of the phase: the aesthetic should emerge, not freeze into the first good founder. The cost in mean fitness is real, so two things protect quality:
- the breeder always keeps the single fittest living genome (the elite)
- live playback chooses organisms in proportion to fitness squared, so you hear the fitter ones more often

**Next.** Watch whether the niches drift toward genuinely new sounds or just preserve the founders. Consider "novelty search" (rewarding distance from the archive, not only from the living).

---

## Experiment 3: is the logistic map's edge of chaos the sweet spot? (2026-12-01)

**Hypothesis.** The `logistic` pattern generator is my own addition: x ← r·x·(1−x), firing when x passes a threshold. Complex-systems lore says the edge of chaos (r ≈ 3.57) is the most "alive". So structure should peak there and fall in full chaos.

**Experiment.** The logistic founder with r ∈ {3.5, 3.57, 3.7, 3.83, 3.95}, 3 seeds each, 30 s pre-listens.

| r | Regime | Structure | Novelty | Total |
|---|---|---|---|---|
| 3.50 | period-4 | 0.77 | 0.84 | 0.60 |
| 3.57 | edge of chaos (same on/off pattern here) | 0.77 | 0.84 | 0.60 |
| 3.70 | chaotic | **0.38** | 0.86 | 0.46 |
| 3.83 | **period-3 window** | **0.84** | 0.82 | **0.65** |
| 3.95 | chaotic | 0.50 | 0.85 | 0.56 |

**Verdict.** The hypothesis is wrong. The best region is a *periodic window inside the chaos*. At r ≈ 3.83 the orbit has period 3, which against a 16-step bar behaves like a polymeter: strictly regular, yet never aligned with the bar. Full chaos (3.7) has the least structure.

**Change kept.** Half of all new logistic patterns now pick one of the map's periodic windows (periods 4, 8, 6, 5, 3). The other half stay free, so evolution can still find chaos where chaos pays.

**Next.** The same idea applies to cellular-automaton rules: class-2 rules (periodic) against class-3 (chaotic), and Rule 110 (class 4).

---

## Experiment 4: can self-correction learn from its own failures? (2026-12-01, Phase 7)

**Hypothesis.** Ashby's homeostat rewires at random. If each regulator remembers which rewirings brought its sensor back, prefers those, and passes that memory to its offspring, an organism should fail less often, and its descendants even less.

**Experiment.** The lattice founder with a deliberately useless wiring: density steered by register. Target density 0.35, patience 12 s, 3 disturbances a minute, 5 minutes, 3 seeds per condition.

| Condition | Rewirings per 5 min | Time density spent in band |
|---|---|---|
| No memory (pure random, as in Phase 6) | 23.7 | 0% |
| Learning from scratch | 18.3 | 4% |
| Inherited memory (starting with what the previous run learned) | **14.0** | **18%** |

The memory learned the right lesson. For density, "+activity" worked 2 times in 4, while register wirings rarely worked.

**Verdict.** Kept, and inherited. Every offspring stores what it learned during its pre-listen in its genome, and live runs add to it. *(Correction, 2026-12-01: that last clause was not true when written. The live report never sent the memory back, so only pre-listen learning was inherited. Fixed on 2026-12-01: see experiment 8.)* A wiring that usually works gets re-tuned instead of replaced. 20% of rewirings stay purely random, so the memory can still be surprised.

**Next.** Memory is per (sensor, effector, direction). Context, such as which section the organism is in, could make it sharper.

---

## Experiment 5: can it learn a listener's taste from a few votes? (2026-12-01, Phase 7)

**Hypothesis.** A small, heavily regularised logistic regression on each organism's Ears description should learn a consistent listener's taste from about 30 votes, and do nothing at all with no votes. The description covers loudness, brightness, density, silence, noisiness, width, repetition, form and structure.

**Experiment.** A simulated listener who likes dark and sparse sounds, with noisy judgements. 30 votes to train on, 30 held back.

**Result.**
- **Held-out accuracy:** 80% (leave-one-out on the training votes: 87%).
- **Explanation:** "you seem to like darker, sparser, more varied, more tonal". The first two are right. The last two are weak, spurious effects of the noisy judgements.
- **With no votes:** every prediction is exactly 0.5, so selection is unchanged.

**Verdict.** Kept, weighted modestly. A predicted like multiplies an organism's selection score by up to ×1.4, and a predicted dislike by as little as ×0.6. Fitness still matters most. `evo/taste.md` always states the current picture of your taste, and how well it predicts your votes once there are 6 or more.

**Watch.** Real votes are fewer and less consistent than a simulation. If the explanation ever sounds wrong to you, that's the signal to vote against it.

---

## Note: form (Phase 7)

Organisms now carry sections (energy, register, which layers, rests, and section-specific targets). Ears scores whether section changes are audible, whether sections contrast, and whether material returns.

The breath founder with an A–B–C–A′ form scores 0.80 for form: full contrast and a clear return, but only half its section changes are audible. That gives evolution room to make sections *heard*, not just present.

## Phase 7 live soak (2026-12-01)

5 min, `run.py evolve --fast` on BlackHole: 0 dropouts, audio-thread load median 5 %, worst 29 % (one 16.8 ms callback, absorbed by the buffer), 102 offspring born (~20/min), 10 organisms played, clean exit. Two bugs found on the way: the breeder could not start its helpers (it was launched as a daemon), and helpers could outlive the breeder and stop sonic-bin from exiting. Fix: helpers leave as soon as their breeder is gone.

## Experiment 6: a critic for "sounds best" (2026-12-01)

Direction set by the user: sonic-bin is an autonomous cybernetic experiment that learns what sounds best via Ears, with Claude monitoring and correcting it.

Finding: fitness rewarded behaviour, not sound, so evolution converged on tidy midrange loops (g00095, g00229: an A–B cycle of two-note chords every 18 s, 95–100 % of energy in one band) at fitness 0.95–0.98.

Change: a new `sound` component (balance across bands, loudness range near 8 dB, development first-third vs last-third), weight 0.40. A first version of development (spread across 10 s windows) gave g00095 a full 1.0 because A and B windows differ; comparing first and last third caught it (0.28).

Check by listening (Ears + spectrograms): g00217 (sound 0.90) has a real four-part arc, from dense clicks and noise with rising sweeps, thinning to sparse hits and near-silence, then returning; g00229 (0.45) is the 18 s loop. The judgment agrees with listening. Living population rescored: loops fell (g00095 0.98 → 0.73, g00229 0.95 → 0.77), varied organisms rose (g00209 0.63 → 0.78, g00217 0.59 → 0.77).

Open: g00217 is quiet (−28 LUFS) and very spiky, and balance can be earned with broadband clicks; watch for evolution gaming balance with noise.

## Experiment 7: the review loop, first review (2026-12-01)

`python -m sonic_bin.evo.review` summarises the experiment since the last review and has Ears listen to the two best and the worst living organisms; `... review judge ID +1|-1 "why"` records a verdict. Verdicts reach the breeder through evo/inbox.jsonl and become votes (`by: claude`), so the taste model learns Claude's judgment. Reports are kept in evo/reviews/.

First review: 229 offspring so far, generation 12; offspring fitness rose from a median of 0.55 to 0.64 across the run. Verdicts: +1 g00209 (dense full-range bursts against sustained chords that climb each pass), +1 g00217 (four-part arc), −1 g00225 (relentless click wall, no space), −1 g00229 (loop in place). The taste model could not see sound quality, so its summary said "more repetitive"; with the sound score added as a taste feature it now says "fuller, breathing, developing sound" and predicts unseen organisms sensibly (g00122 0.76 liked, the loop g00095 0.31).

## Experiment 8: trustworthy records, and the critic checked against listening (2026-12-01)

Prompted by an outside review of the code and docs (shared by the user). All four of its implementation findings were confirmed and fixed:
1. Descriptors and most taste inputs were read from an organism's *first* pre-listen, so a rescore did not reach selection. Now everything reads the latest pre-listen (`Population.latest_prelisten`).
2. Live experience was not inherited (the claim in experiment 4 was wrong; corrected there). The live report now carries the controller's memory, and the breeder stores it in the genome after healthy runs.
3. A rejected edit to a shared generator could still change the running piece (the module was reloaded before the practice run). Edits now load as candidate modules seen only by the practice run and are committed after it passes.
4. The 6–8 s quick listen rejected on musical score (35 of 430 offspring). It now rejects only unhealthy output.

**Reference set** (`evo/reference/`, `python -m sonic_bin.evo.reference`): 14 clips over five aesthetics (sparse clicks, sustained tones, dense noise, clear pulse, slow transformation), 6 hand-written pieces and 8 frozen organisms. Labelled by Claude from Ears summaries and spectrograms *before* any scores were seen: 7 likes, 3 dislikes, 4 valid-but-neither. Labels by the user outrank these.

| Scoring version | Agreement (liked above disliked, 21 pairs) | Acceptable music by aesthetic |
|---|---|---|
| s1: spread + loudness range + first/last development | 67 % | sparse clicks **0.53** (lowest), dense noise 0.78 |
| s2: timbral motion (brightness range, silence counts as dark) | **86 %** | sparse clicks 0.95, sustained tones **0.49** (lowest) |

s1 punished exactly what the review predicted: *primes* (liked) scored lowest of all, 0.22; the click wall scored 0.59. No single Ears feature separated likes from dislikes cleanly, and with three dislikes a fitted rule would memorise them, so s2 is deliberately small: one style-neutral measure, weight lowered from 0.40 to 0.25. Every pre-listen now records its scoring version.

**Auditions** (3 min each, after rescoring the living under s2): g00313 (0.79) develops over minutes. g00465 (0.74) is a striking 25 s four-part cycle repeated unchanged seven times. **Open:** s2 catches short loops but not long ones; the 40–90 s pre-listen hears only 2–3 cycles. Also open: fixed-timbre sustained tones score low under s2; the reference set is small, and its labels are Claude's until the user relabels them (WAVs: `python -m sonic_bin.evo.reference wav`).

## Experiment 9: making adaptation audible, and what it revealed (2026-12-02)

**Finding 1: adaptation was silent.** 15 of 16 living organisms had `rupture = none`, so every rewiring happened unheard. Now every rewiring makes a gesture (cut, revoice or throw; strength at least 0.2; the organism chooses which, not whether), and recovery is heard: when a rewired regulator's sensor is back in its band, the organism plays a short clean tone at its own root on a new `adapt` layer. Both moments go to TouchDesigner (`stepchange`, `settle`).

**Finding 2: an organism must not sense its own gestures.** With gestures on, inherited memory went from helping to hurting:

| Same "wrong wiring" organism, 6 seeds × 240 s | inherited memory | fresh |
|---|---|---|
| before gestures | 51 rewirings | 95 |
| with gestures | 77 | 43 |
| with gestures + masking (now) | **37** | **46** |

The gestures moved the very sensors used to judge whether a wiring worked. Fix: saccadic masking. While its own gesture sounds (plus the control delay and 1.5 s for the sensor windows), the organism's sensors hold their values.

**Finding 3 (open, for the user): failure was counted leniently.** In 3-minute renders, real organisms (g00313, g00465, g00217, g00435) rewired **zero** times although tension reached 0.99, because failure only counted while the sensor was *continuously* out of band, and lively music keeps crossing it. Counting honestly (failure time drains instead of resetting) makes them adapt 2–5 times per 3 minutes, each followed by a settle tone. But it also removes the benefit of inherited memory (inherited 68 vs fresh 62; with success counted as honestly, only 1 of 35 trials ever "worked"). So part of experiment 4's memory benefit depended on lenient counting. Honest counting is kept on branch `experiment/honest-failure`, and `test_memory_is_learned_inherited_and_helps` fails there. Merging it means deciding what "failure" should mean; the test was not weakened.

**Decision (user, 2026-12-02): honest counting merged into main.** Organisms now adapt audibly in lively music. `test_memory_is_learned_inherited_and_helps` fails as a direct consequence (see finding 3) and was deliberately left unchanged: it records a claim that honest counting no longer supports. Proposed next step (not started): second-order goal revision, where an organism whose memory shows every wiring failing for a goal revises that goal, and its offspring inherit the revised goal.

## Experiment 10: honest steering, scoring version s3 (2026-12-02, morning)

Six fixes from the collaborator reviews (`docs/plan-2026-12-02.md`), each with tests (`tests/test_steering.py`, the taste tests in `tests/test_phase7.py`).

| Measurement | Was | Now |
|---|---|---|
| Taste model | steered breeding at weight 0.8 while predicting votes 33 % right | no influence until ≥ 12 votes and > 60 % leave-one-out; the user's votes weigh 1, Claude's 0.5. Today: 43 %, so **off** |
| Recovery | timed from the disturbance, any passing dip counted | timed from the tension **peak**, must **stay** settled 2 s |
| Homeostasis | against the base target | against the target the organism was pursuing (section retargets, drift) |
| Sound critic | 1.00 for 16/16 living | rises to 1 at 8.5 octaves along a gentle curve: living now 0.50–0.94; reference agreement still 86 %, sustained tones still about half the best aesthetic, as under s2 |
| Diversity | fitness sharing only; one founder line left | four niches (sustained/percussive × sparse/dense); the cull retires the weakest of the **most crowded** niche; extinct founders return to niches with room |
| Rewiring options | crossover kept only wired effectors (12/16 had 1–2) | a pool of 4–6, both parents' memories merged, layer references follow each parent's own (renamed) layers; hand-written pieces' rewirings are heard too (homeostat: a 0.5 s cut) |
| Live report | tension at the instant of swap-out | mean over the whole turn; lifetimes are 1–2 passes of the organism's form, 16–48 bars |

**Rescore (s3).** Of the 8 organisms that scored homeostasis 0 with recovery 0.83–0.99, one was retired by the niche cull, four now score lower, and three still recover cleanly after the kick while sitting outside their band the rest of the time, which can honestly both be true. The niches before: 15 percussive dense, 1 percussive sparse. *breath* (sustained sparse, g00505) and *lattice* (percussive sparse, g00506) came back; *text* stayed out (its niche is full). Ears on g00505: warm sustained chord swells at 250–400 Hz under sparse clicks, a low sparse B section, a busy bright C, then a return.

**Open:** "spans ≥ 3 niches after an hour" is checked in the supervised long run.

## Experiment 11: the TouchDesigner loop, the picture talks back (2026-12-02)

TouchDesigner analyses its own output picture (brightness, motion, edges, colour, plus custom channels) and sends the values to port 7001. Coupling wires (`motion -> density, gain 0.6, smoothing 2s`) turn them into **shifts of the organism's targets**, never into direct effector moves, so the regulators still do all the acting at their own pace. The limits: at most ±0.2 per wire, ±0.25 per sensor in total, 0.1 per second. The damper halves a wire whose picture and sound both keep reversing (6 times in 60 s). Dropout: after 1 s of quiet, the values fade to neutral over about 3 s. The wires come from config.toml for organisms, or from `COUPLING = [...]` in a piece file. Keys: C (loop), [ ] (coupling).

| Test (live, silent through BlackHole; stand-in `tools/fake_td.py`) | Result |
|---|---|
| homeostat, held bright and busy picture, coupling 1 | density target 0.30 → 0.42, brightness 0.40 → 0.50. Ears: 3.3 vs 2.1 onsets/s, more clicks and grains in the breaths, brighter (sub share 51 → 29 %) |
| fake TD stops | `TD lost`; targets glide back to the piece's own over about 5 s |
| `--unstable` (a picture that chases the density, 1.5 s late), 4 min | damper first acts after 30 s, then holds the wire at about 0.25 of its gain (8 damps, each logged and sent as /sonicbin/damp) |
| coupling 0 / loop off | no command ever reaches the controller (test); an empty shift gives bit-identical audio and events (test) |
| 10-min soak, evolving mode, loop on, drifting picture | 11 organisms, 0 dropouts, TD linked throughout, 0 damps. One 59 ms audio callback at an organism switch (earlier runs today: 15–29 ms at switches, without the loop) |

**Decisions (user):** keep the default pairings; the loop starts off (C turns it on); organisms should eventually evolve how they listen to the picture. **Open:** wires are shared, not evolved yet (IDEAS 26); under a picture that never stops chasing, the damper re-acts every ~30 s as the wire recovers (IDEAS 27). Not yet tested with real TouchDesigner (it was closed).

**Real TouchDesigner (later the same day).** The patch is built in `td/loop.toe` as `/project1/sonicbin_loop` and exported as `td/sonicbin_loop.tox`. It hears sonic-bin on 7002 and draws a noise field: density sets the drift speed, roughness the detail, novelty the colour, and level and onsets the light. It then analyses that picture at 160×90 and sends `/td/...` to 7001 about 60 times a second. The ranges are calibrated so typical playing sits near 0.5. Homeostat seed 1, 90 s Ears each (`ears/compare/20261202-150036_realtd`), loop off vs `--coupling 1`: with the loop on there is more chord and less sub (sub share 52 → 25 %), it is brighter (189 → 245 Hz), and there are fewer clicks. Onset density and loudness are unchanged. 0 xruns, 0 late ticks. **Problem:** the damper fired on all three wires within 40 s and held them at about 0.2 of their gain. The homeostat breathes every ~6 s and the picture faithfully mirrors each breath, so both sides reverse about 10 times a minute. The damper reads that as a chase, but it is the sound's own breathing reflected back, not the loop running away. Two short TD stalls (> 1 s, while the project was being saved) showed as `TD lost` and then `TD linked` straight away.

**Wire smoothing 2–4 s → 8 s (user's choice).** The same live test at `--coupling 1` (`ears/compare/20261202-150727_realtd_8s`) gave **0 damps** in 135 s (before: 14), 0 xruns and 0 late ticks. Against loop-off it is brighter (189 → 225 Hz), has less sub (52 → 44 %) and more mid. The chord sits higher in the second half, there are more air ticks, and there are fewer onsets overall. Between 25 and 55 s the homeostat sagged (density and roughness near 0 while event_prob was pinned at 1). Its own step changes re-weighted air_share down to 0 and then recovered. Step changes happen with the loop off too (5–6 per run), so I don't attribute the sag to the loop.

## Experiment 12: the first listening session, and harmony that can evolve (2026-12-02, evening)

**Listening session (1 hour, live, user voting).** 57 turns from 46 organisms played. 0 dropouts, no safety mutes, no crashes. The user cast 61 votes (30 +, 31 −) and made the project's first 6 bookmarks: g00845, g00885, g00941, g00945, g00990, g01002. Taste is still off.
- **Favourites:** the 8 favourites (the bookmarks, plus g00870 and g00919) have a median of 4 voice types and 4 pattern kinds; the 25 disliked organisms have 3 and 3. Favourites lean sustained-dense; dislikes lean percussive-sparse.
- **g00885 (liked 4 times):** builds from one layer to all seven over 10 bars, then lifts a fifth.
- **Repeats:** repeat turns drew 9 + / 4 −; first turns drew 21 + / 27 −. Liked organisms sometimes bored on a second hearing ("they get boring the second time"), but not as a rule.
- **What the user asked for:** "more complexity", meaning a mix of more layers at once, change over time, richer harmony and more intricate rhythm. Most of all they want organisms that **follow a beat** (an Aphex Twin-like direction), which they called "a big one".

**Finding:** harmony could barely evolve.
- A scale could only be swapped for one of 7 fixed scales. 838 of 972 organisms ever made have exactly 4 notes.
- A layer's notes were chosen at birth and never mutated.

**Change:** a new mutation, `op_harmony` (weight 0.08). Each mutation makes one small step:
- in just and equal tunings, a scale note is added, dropped or replaced, from a pool of 18 simple just intervals (scales stay at 3–9 notes, root kept);
- or one pitched layer's chord or melody gains, loses or moves a note.

**Ears.** g00885 against a copy given 6 harmony steps (`ears/compare/20261202-183845_g00885_vs_g00885h`). The scale went from 1, 4/3, 3/2, 2 to 1, 8/5, 5/3, 2. The tone lines between 250 Hz and 1 kHz move to new, wider intervals. Rhythm, onsets, loudness and density are unchanged (within normal variation). The change sits in the harmony and nowhere else. This was one hand-made step chain; whether selection keeps richer scales shows in the next runs.

**Beat backbone (same evening, user's choice).** The user's strongest preference from the session: organisms that follow a beat. Every offspring, from mutation or crossover, now carries a kick that holds the metre (`ensure_backbone`):
- **Missing kick:** a kick is added, replacing a random non-drone layer if the organism already has 7.
- **Level:** 0.12–0.22, so it is heard.
- **Sections:** the kick is put into every section that names its layers, so no section loses the beat.
- **Building:** the kick already thins by the metre with a section's energy, so the backbone builds with the form: downbeats only when quiet, the full pattern at full energy.
- **Pulse niche:** now means having a bass or arp. A kick alone is everyone's backbone, and counting it would have put every organism in one niche.

Ears, g00885 against g00885 with the backbone (`ears/compare/20261202-184450_g00885_vs_g00885b`): a pitch-swept kick runs through the whole piece. It is sparse in the quiet opening and becomes a steady pulse under everything from 25 s, as the form reaches full energy. Low band 0.6 → 3.3 %, onsets 12.8 → 15.4 /s, loudness −1 LU. The tone lines sit a little higher, probably the organism's own regulation answering the extra density. The living population had no kick except in 3 organisms, so the backbone arrives as new offspring replace them (about 150 births an hour).

**Open, the next rhythm step:** layers that know the metre (syncopation, rolls and ratchets, accents around the beat). Proposed and still to be agreed with the user.

## Experiment 13: what the taste model can see (2026-12-02, evening)

97 votes (91 the user's), with leave-one-out accuracy at 56 %, below the 60 % gate. Each feature from the session's analysis was tried on its own, added to the 10 Ears and fitness features:

| added | leave-one-out |
|---|---|
| none | 56 % |
| **layers build up across sections** (spread of layers sounding between the emptiest and fullest section, as a share of all layers) | **65 %** |
| number of layers | 63 % |
| all six together | 64 % |
| has a beat; voice variety; pattern variety; scale size | 53–56 % |

Only "building" was added. It is the simplest feature, it scored best, and it is the user's own description of a favourite ("the layers really build"). Six candidates were tried on 97 votes, so part of the gain may be luck; more votes will tell. "Has a beat" cannot show yet, because nearly every vote came before the backbone existed.

The gate opens: taste steers selection at weight 0.10 (of 0.8). The model now says the votes favour less silence, wider stereo, less form and layers that build up across sections. "Less form" alongside "building" probably means a simple build is liked, not many separate sections.

## Experiment 14: groove, rhythm that knows the metre (2026-12-02, night)

The second rhythm step after the beat backbone (the user's Aphex Twin direction). One new gene, `groove`, on click, noise and blip layers. A mutation (`op_groove`, weight 0.10) adds or reshapes it. Layers without it play exactly as before.
- **accent** (0–1): a hit is scaled by 1 + accent × (strength/3 − 0.5), where strength is 3 on the downbeat, 2 at the half bar, 1 on the beats and 0 between. Strong beats get louder and weak steps softer, so the layer leans on the metre.
- **roll** (0–0.6) and **roll_n** (2–6): the chance a hit becomes a fast burst of roll_n repeats inside its own step, each 10 % softer, with lengths cut to fit. A blip roll runs along the layer's notes. These are the ratchets and drills.

**Ears.** g00885 with its backbone, against the same with groove on its click and two blip layers (accents 0.35–0.65, rolls 6–14 %, roll_n 2–6): `ears/compare/20261202-204822_g00885b2_vs_g00885bg2`.
- Rhythm: onsets heard 15 → 31 per second, steadier timing, spikier (crest +3 dB), more mid.
- Loudness: −4.5 LU, because the organism's own density regulation answered the extra activity by shortening every note (its length control fell from 2.5 to its minimum, 0.5).

**Found and fixed: the backbone was being regulated away.** The kick's decay follows the length control, so the kick's low band fell 19 dB while it still fired the same 50 times. The kick may now be lengthened by regulation but never shortened below its own length. After the fix it is 9 dB lower in absolute terms and about 3 dB lower relative to the mix; the strokes show through the whole render.

**Open.** Whether the user hears this as the intended direction; the clip page will tell. The doubled onset count also changes what the density sensor sees, so grooved organisms tend to settle shorter and tighter.

## Experiment 15: one group, three styles (overnight 2026-12-04)

**Question.** Is a style a property of the group rather than of its organisms (the plan's claim)? Concretely: can the same five organisms, given a different block of settings, sound clearly different in the numbers?

**Setup.** The styles idm, ambient and chip are now blocks of settings in `sonic_bin/nodes/group.py`: tempo range and start, chord hold, how the pulse plays, the melodic score's weights, per-node levels, note counts and lengths, waves, and a bouncing bass. Nothing about the organisms changes. The user's group (config.toml `[nodes]`) played each style for 3 minutes from the same seed, offline, through Ears (`ears/sessions/20261204-015*_style-*`).

**Result.** The three differ clearly, each pair in at least two measures:

| | idm | ambient | chip |
|---|---|---|---|
| tempo | 127 → 131 bpm | 72 bpm | 140 → 144 bpm |
| onsets a second | 10.0 | 2.8 | 20.4 |
| strongest period | 120 ms | 625 ms | 105 ms |
| mean steady-tone length | 0.23 s | 0.88 s | 0.22 s |
| mean centroid | 347 Hz | 360 Hz | 739 Hz |
| below 250 Hz / high band | 75 % / 0 % | 73 % / 0 % | 69 % / 9 % |

Ambient differs from idm in time (tempo, density, length), not in colour: the bass and the drone carry most of the energy in every style, so brightness and the low band barely move. Chip differs from idm in density and colour (its snare and pulse-wave melody put 9 % of the energy above 4 kHz). Chip's squares are band-limited first (polyBLEP): 13-17 dB less folded-back energy at 0.9-3.5 kHz.

**Which organisms may play a style** is measured from each part's genome (notes a second at 120 bpm, how much of the time it sounds, roughly where it sits). The rules are lenient: on 4 December ambient kept 10 of 16 melody parts and 13 of 16 textures, chip 14 and 10. The one harmony and the four basses fit everywhere. So the style filter cannot yet do much: the population is short of exactly the parts that would make the styles sound most different (harmony, bass).

**Breeding.** Three hours of the overnight breeder afterwards (1,671 offspring, 4 helpers): harmony players 1 → 3, bass 4 → 3 (now kept at three or more by the part rule), melody 16 → 14, texture 16 → 15; the niches evened out (smallest 1 → 3) and the mean sound distance rose 0.80 → 0.83.

**Also built.** Saved combinations (S, L; a save is 2 votes for each of the four). The four-node mode's own TouchDesigner set (39.6 messages a second over 12 addresses). Ears live listens fetch events in chunks: the interpreter is held 8-10 ms instead of 67-68 ms.

**Open.** Whether the styles sound right to the user (IDEAS 40-45). Whether the bass and drone should change with the style too: today they stay, which is why ambient and idm share their colour.

## Experiment 16: the Pi as nursery (2026-12-04, afternoon)

**Question.** Can the Raspberry Pi 5 (no fan, no heatsink case) breed the chip population continuously, at a setting it can hold for months (Ben's goal: sustainable, not fast)?

**Setup.** One hour of `overnight` on a copy of chip (`~/bench-chip`, 16 living): 2 helpers at duty 0.5, low priority, the Mac's gentle setting. Every minute: temperature, throttling and load (`logs/bench-temp.log` on the Pi). Then three pre-listens timed alone at full speed.

**Result.**

| | |
|---|---|
| offspring | 61 in the hour, about one a minute; 60 joined the living (and 5 founders whose lines had died out were brought back at the start) |
| rejected | 1 of 61 (1.6 %) |
| one pre-listen | 40-56 s of one core at full speed (median 45 s); duty 0.5 rests about as long again |
| temperature | 36.7 °C at the start; 39-55 °C while breeding (peak 54.9 °C), no upward drift over the hour |
| throttling | none (0x0 every minute) |
| load | about 1.0 out of 4 cores; the Pi's own services add nothing measurable (idle 35.6 °C, load falls to 0.4) |
| diversity | 5 niches filled throughout, biggest family 8 → 6, sound distance 0.82 → 0.81; one fresh-blood founder joined |

The temperature rises and falls with each pre-listen and settles in a band 25 °C below the 80 °C pause, so the setting stays: 2 helpers, duty 0.5 (config.toml `[nursery]`). That is about 1,500 offspring a day, against 15 votes so far for chip: breeding already outruns the votes that judge it, which is why speed isn't the goal.

**Found: the record grows faster than the organisms.** Each birth adds about 1 KB to `lineage.json` (the family record, 1.03 KB per entry on the Pi, the same as evolve mode's 4,470 entries in 4.5 MB). The breeder rewrites the whole file at least twice per birth, and each daily checkpoint copies it. At 1,500 a day:
- the population folder reaches `max_disk_mb` (300) in about two weeks, and breeding pauses there (safely: nothing is deleted, a log line says so);
- what's written to the SD card grows by about 4.5 GB a day each day (on day 14, about 60 GB that day), and each rewrite costs more CPU as the file grows.

The Mac never ran long enough for this to show. It doesn't threaten the first two weeks.

**Open.** How the record should grow over months: append instead of rewrite, or keep only recent and living organisms in the file the breeder rewrites (Ben's call).

## 2026-12-05 01:10, overnight session paused (Ben restarting the laptop)
- Branch `overnight/2026-12-05` (from main). Commits: WIP pre-overnight snapshot (Ben's changes), motif report, Ears aspects.
- Uncommitted: `sonic_bin/ears/motifs.py` tightens the "varied return" grade (VARIED_KEEP: a pitched bar must keep half its notes). Its checks had not finished: rerun `python -m sonic_bin.tools.motif_test`, `python3 -m unittest tests.test_motifs`, `python3 renders/sc-mode/motif_sets.py` before committing.
- Stopped mid-run: vote renders for the aspects check (`python -m sonic_bin.tools.aspect_check votes chip|evo`; chip finished, evo ~75/108, cache was in memory only for evo so it restarts), reference + SC-set rescoring with the final beat definition.
- Overnight phases 0-3 not started beyond the branch and snapshot (no baseline test run yet, no tags).

## 2026-12-05 01:40, overnight resumed after the restart
- Motif work finished: varied returns must keep half their notes (d5990f4). Aspects vote check rescored
  from its saved notes: beat leans the right way (59 % of like/dislike pairs, chip and evo), too weak
  to add to fitness; taste model unchanged (62 % / 67 %).
- Phase 1 underway: sonic_bin/styles/ package; chip, idm, old ambient sample-identical after the
  rewiring (regression fingerprints recorded before it). Baseline suite still running.
- Ambient target profile measured from Ben's two references (sonic_bin/styles/profiles/ambient.json).

## 2026-12-05 02:00, overnight phase 1 done (style refactor)
- Styles are data now: sonic_bin/styles/ (base.py: Palette, Harmony, Rhythm, Arc, Space; chip.py, idm.py,
  ambient.py, ambient_v0.py). Chip, idm and the old ambient render sample-identical to before (fingerprints
  in tests/data, recorded before the refactor). Full suite: 324 run, only the known learning test fails
  (it fails at baseline too).
- Not run: tools/fake_td.py live check (it would start the live app, which syncs with the Pi). The events
  TouchDesigner is sent are byte-identical in the regression test instead, and osc/ is untouched.

## 2026-12-05 02:30, overnight phase 2 done (ambient)
- New voices (dsp/pad.py: detuned pad, glassy bell), chord colours (maj7, add9, sus2, m9), a swell arc
  of 2-5 minutes the pulse follows, an 8 s room. Renders in renders/overnight-2026-12-05/ (ambient and
  chip at seeds 1-3, iterations 1-3, a 6-minute check in the scratch folder only).
- Chip unchanged (regression). Report: docs/overnight/2026-12-05-report.md.

## 2026-12-05 morning, evolve mode retired (Ben: "Yes, retire it", then "Do all other steps")
- An audit found two instruments in one. Everything Ben listens to is the four nodes, so evolve mode went:
  the setlist, five hand-written pieces, the black-and-white window, the live control process, depth's
  bed/pulse/texture (depth is now the room and echo only), and the TouchDesigner family-tree feed.
  `python3 run.py` is the four nodes. Tag `before-retire-evolve` has the old code.
- Sound: chip, idm and the old ambient render identically except for the first seconds. The old bed leaked
  into the reverb before anything played (a tail of at most -50 dBFS, gone by 4 s, identical from 12 s). The
  regression fingerprints were re-recorded.
- Housekeeping: renders/ and media/liked-songs/ git-ignored; 8.7 GB of old audio moved to the Trash
  (~/.Trash/sonic-bin-old-audio-2026-12-05, kept: last night's renders, SC sets 02/04/12, every report);
  finished plans and collab-notes moved to docs/archive/; 21 IDEAS retired; test files named by subject.
- Code: about 4,500 lines of Python lighter (tests included). Tests: 290, only the known learning test fails (it still covers live code:
  pre-listen memory is inherited by offspring).
- Left for Ben: delete ambient_v0 once ambient is judged; idm's fate; the learning test (fix or drop).

## 2026-12-05, Ben's ambient listen (aiming at a 60 s Instagram clip)
- Pi nursery paused: moving away from chip (Ben: "breeding more of what I don't want will not help").
- "g04559 is way too strong. the bass is almost deafening."
  Measured: Ears (20 s live) put 92 % of the energy below 250 Hz, peaks at the -1 dBFS ceiling. Offline, the same
  four one part at a time: bass -22.7 dBFS RMS, melody -34.0, harmony -42.9, pulse -43.8: the bass alone is
  nearly the whole mix. Not just g04559: other basses in ambient sit 6-17 dB over the melody (c00049 -17.0,
  g00895 -28.2). Cause: the bass is a sustained drone, and the +3 dB bass level in config.toml was set for chip.

### 5 Dec, ambient listen: the bass is too loud, and the music is boring

Ben: "g04559 is way too strong. the bass is almost deafening." Then: "a00035 is also much too loud." Then: "it's also quite boring."

- **Fix:** ambient's bass goes from 0 to -10 dB (`sonic_bin/styles/ambient.py`). Chip is unchanged and the style tests pass.
- **Measured** offline, 60 s, after this fix, each bass played alone, in dBFS RMS:

  | Bass | Bass level | Melody level |
  |---|---|---|
  | a00035 | -29.1 | -32.6 |
  | g04559 | -32.7 | -34.0 |
  | g04565 | -32.7 | -34.0 |
  | c00049 | -27.0 | -33.0 |
  | g00895 | -38.2 | -33.9 |

  Before the fix g04559 was at -22.7. The basses still differ by up to 11 dB from one organism to the next.
- **Ears**, 45 s of the live session, still at the old bass level: 97% of the energy is below 250 Hz, 3% is in the mids and nothing is in the highs. Brightness is 117 Hz. Beat 0.07 (almost no pulse is heard). The melody's notes are mostly masked: 16 of 27 merge into the low end.
- **Reading:** "boring" fits the measurements. The music is one dark hum with no pulse and nothing up top. That cuts against Ben's taste for beats.
- **Pulse up:** Ben said yes, so ambient's pulse goes from -12 to -2 dB. Measured alone over 60 s, it now plays at -33.9 dBFS RMS, level with the melody (-32.6 to -34.0). Before, it was about -44.
- **Ears after the restart** (45 s): the low end fell from 97% to 87% of the energy, the mids rose from 3% to 12%, and brightness went from 117 to 237 Hz. 34 of 44 bass and melody notes are heard. The beat is still 0.03. Of 26 pulse hits, 9 were lost and the rest did not form a steady beat. The cause is the design, not the volume: the "heartbeat" pulse plays only beats 1 and 3, at 60-80 bpm, the swell holds it down (pulse_bias -0.5), and 60% of it goes into an 8 s reverb. The style was aimed at reference tracks with almost no beat.
- **A soft, steady beat** (Ben: "Keep it soft"): ambient's pulse switches from the "heartbeat" (beats 1 and 3) to chip's steady pattern, a kick on every beat and a light snare on 2 and 4. The swell barely moves it now (arc pulse 0.3, bias 0). With more hits it was louder, so its level drops to -9 dB, which measures -33.5 dBFS RMS, just under the melody's -32.4. The style's "pulse" and "texture" reverb sends have done nothing since evolve mode retired: one send covers everything. They are left alone.
- **Direction: pure ambient.** Ben: "i actually disagree with this new pulse. we need to target pure ambient." Ambient's pulse goes back to how it was: the soft heartbeat on 1 and 3 at -12 dB, held down by the swell. The pulse-up and the steady beat are undone. The bass cut (-10 dB) stays. "Boring" is to be fixed within ambient, not with a beat.
- **Chords every ~30 s** (Ben: "Yes, every 30 s"): with chord_s at 125, a 60 s clip heard one chord. Setting it to 30 gave a first change only at 55-69 s, because a change waits for the music's score to clear a bar that falls over time, and ambient scores about 0.5. chord_s 16 gives, in 2-minute renders (4 seeds): changes 27-41 s apart, at 27-41 s, 68-82 s and 95-109 s. A 60 s clip now hears two chords, or three if the clip starts after the first few seconds.

### 5 Dec: Eli Fieldsteel's set, measured, and ambient's build-up

Ben shared an engineering journal of Eli Fieldsteel's SuperCollider live set (SC Symposium 2025) and the recording (`media/liked-songs/ambient2.mp3`, git-ignored, 22:20). He asked what ambient can learn from it, then said: "Do the build up."

**Ears and a 30 s spectrum series on the recording, checked against the journal's claims:**

| Journal says | Measured | Verdict |
|---|---|---|
| 0:00-2:15: high clicks at 4-12 kHz, quiet | -60 to -49 dB; 66-73% of the energy above 4 kHz; brightness 4.4 kHz | confirmed |
| Clicks at random, insect-like gaps | strongest periodicity every 250 ms (strength 0.76) | more regular than described |
| 110 bpm | periodicities of 125, 250 and 500 ms: 120 bpm | probably 120 |
| 3:45: low-mid plucks (200-600 Hz) | 150-800 Hz is 49-79% of the energy from 2:30 | confirmed, a minute earlier |
| 5:18: sub drone below 150 Hz, 10 s fade | at 5:00 the level jumps 17 dB in 30 s and 93-98% of the energy goes below 150 Hz | confirmed: a big step, not a gentle fade |
| 7:01: a lush pad, 0.8-2.5 kHz | 0.8-4 kHz stays at 0-1% | not visible |
| 10:00-12:15: metallic percussion, sine lead at 1-4 kHz | 0.8-4 kHz rises to 6-12% | partly: quiet against the drone |
| 13:45: octave drop; 15:40: back up | brightness 108-133 Hz, then 97-99, then 129-172 | a slight dip and return, small |
| End: only high clicks left, brightness rises sharply | brightness rises 137 to 402 Hz, but the end is 91% at 150-800 Hz, 0% above 4 kHz | the rise is there; the high clicks are not |

The arc: -60 dB rising to -19 dB, with the drone at 5:00, then down to -42 dB at the end. From 5:00 to 19:30 his middle is as bass-heavy as ours (80-98% below 150 Hz). What sets it apart is the build and the order (high and sparse, then the mids, then the drone, then the upper detail), not its balance.

**The build-up (built):** a style's arc may name the bar on which each part comes in (`enter`) and how many bars its fade takes (`fade_bars`). The group starts with the pulse alone (the clock). Each part waits for its bar, comes in 30 dB down and rises to its level over the fade, then belongs to the ecosystem like any other part. A style without a build plays everyone from the first bar, so chip is unchanged (its regression test passes). Pressing Y mid-build brings the waiting parts in at once. In ambient, a newcomer also fades in. Ambient's order follows Fieldsteel: texture at bar 2, bass 5, harmony 8, melody 11, 3-bar fades. At 70 bpm that is 7, 17, 27 and 38 s, and the band is full by about 48 s. 3 new tests (test_nodes TestBuild).

**Measured, 60 s offline (a00035, g04565, g04552, a00029):** the entries came on their bars (7.0, 17.2, 27.5 and 37.6 s); the bass rose -77, -57, -35 dB over 10 s. The mix went -44, -48, -41, -34, -30, -24 dB in 10 s steps, the same rising shape as his opening. **The problem:** his opening is high air (70% above 4 kHz); ours is the heartbeat's low thump with 0% above 800 Hz. The texture's ticks are sparse (playing, but silent from 20 to 35 s) and add nothing up high. Letting all of them play (activity 0.25 to 1.0) changed nothing, so it is the click sound itself. Reverted; next step.

**Also (Ben):** remove chip from the Pi altogether and work out how to breed ambient only. Later (IDEAS 47).

**Test fix:** test_nodes asserted that ambient holds chords longer than chip. Since Ben's 30 s chords that is no longer true; the line was replaced by a note.

### 5 Dec: no pulse in ambient (a soundscape, not a song)

Ben, listening to the build-up: "Get rid of all sound from the pulse. We are going for more of a soundscape, not a song."

- **Change:** a new pulse kind, "silent": the clock still keeps time (bars, chords, the build), but the pulse plays at level 0. Ambient uses it; its swell no longer moves the pulse. Chip is unchanged.
- **The build now opens with the texture,** since the pulse alone would be silence: texture at bar 0, bass 3, harmony 6, melody 9 (at 70 bpm: 0, 10, 21 and 31 s), full by about 41 s.
- **Measured** (60 s offline, a00035, g04565, g04552, a00029): the pulse solo is -106 dB or lower, the other parts' leak at -80. The parts entered at 10.4, 20.7 and 31.0 s.
- **The problem it exposes:** the first 10 s measure -101 and -90 dB, almost silence, because the texture's ticks are almost inaudible. The mix then reaches -46 dB at 15 s, -33 at 20 s and -23 to -28 from 40 s.
- **"Too quiet at first"** (Ben, after hearing it live): the drone now opens with the texture (bass at bar 0; then harmony at bar 3 and melody at bar 6, at 10 and 21 s). A part on bar 0 opens at its level, not 30 dB down: a held note keeps the level it starts at, so a faded drone stayed quiet for its whole first 8 s note. The pad's own 2.5 s attack still swells it in. Measured, 60 s offline in 5 s windows: the mix opens at -34 and -28 dB (was -101 and -90), then holds -35 to -24 dB, and everything plays by about 31 s.

### 5 Dec: the ambient player becomes the default page

Ben's redesigned habitat page (built outside the repo as a prototype) is now `sonic_bin/web/ambient.html` and what `/` serves; the old page stays at `/classic`.

- **Protocol checked field by field** against `bridge.py`, `app.py` and the group's view. Everything the prototype reads exists. Fixed in the page: the chord-change wave now keys on the chord list (as the old page did), the stage shows "stopped" when the stream is lost instead of the last state, and "waiting for the first bar" replaces the old four-node-mode hint (nodes is the only mode now). Fixed in the bridge: `/?demo` was a 404.
- **New command: volume.** `{"cmd": "volume", "value": 0-1}` sets a master gain on the heard bus, after DC removal and before the lookahead limiter and the −1 dBFS ceiling; clamped to 0–1 (it can only turn down), ramped over 50 ms (no click), not applied to the sensors' bus. The status now carries `volume`, so the slider shows the real level after a reload.
- **Dropped on purpose:** the spores and the chaos `r` readout. The readout was a logistic map running in the page itself, not anything sonic-bin measured, so it carried no information and was not put back.
- **Monochrome (Ben):** the page is greys only; the four agents (and their ripples, haze and dots) keep their colours. The core turns white.
- **Sound:** unchanged at the default volume of 1 (the gain stage does nothing then); tests pin the ceiling with volume moving under a +9.5 dBFS signal.

## Experiment 17: the Pi nursery's first week (2026-12-04 to 2026-12-11)

**Question.** With the Pi breeding around the clock and Ben voting from his phone and the Mac (Experiment 16, `docs/plan-pi-nursery.md`): does the taste model's accuracy climb as votes come in, does the living population move toward what the votes favour, and does the Pi stay healthy?

**What changed during the week.** The plan was written for chip. The Pi bred chip until 5 December 13:35, then ambient (`evo/styles/ambient`, seeded from the ten founders); chip's files moved to `~/retired-chip-2026-12-06` on the Pi on 6 December. The worlds were merged on 6 December (fitness s4m). The phone clip page was retired on 7 December and replaced by the dream desk; the bnsh.io radio opened the same day; votes as weather (`[nutrients]`) went live on 8 December. So "the week" is one day of chip and six of ambient, and the numbers below keep them apart.

**Sources (all read only).** The Pi's morning summaries (`logs/nursery-digest.log`), its 10-minute checks (`logs/overnight.log`), every vote's timestamp in the record (`history()`), and the services' state. Accuracy is the model's own leave-one-out check. Day-by-day accuracy recomputed from the record uses today's pre-listens (the population was relistened under s4m on 6 December), so it is close to, not identical with, what the model saw that day; the summaries' figures are what it saw.

**1. The taste model's accuracy did not climb.** It settled at about 70 % and stayed there, because the votes stopped.

| morning summary | votes in the model (Ben's) | right when each vote is left out | population |
|---|---|---|---|
| 4 Dec 16:04 | 15 (15) | 80 % | chip |
| 4 Dec 16:30 (baseline) | 29 (29) | 76 %, weight 0.32 | chip |
| 5 Dec 08:40 | 55 (54) | 73 % | chip |
| 6 Dec 08:40 | 268 (40) | 71 % | ambient |
| 7 Dec 08:40 | 318 | 70 % | ambient |
| 8 Dec 08:40 | 321 | 70 % | ambient |
| 9 to 11 Dec 08:40 | 328 (67 Ben's, 256 Claude's, 5 visitors') | 71 %, weight 0.21 of 0.8 | ambient |

Votes cast on ambient, by day (every vote, not only the first per organism, which is what the model trains on):

| day | Ben | Claude | radio visitors |
|---|---|---|---|
| 5 Dec | 153 (34 +, 119 −; mostly − on the habitat page) | 3 | |
| 6 Dec | 37 | 457 (an overnight offline review) | |
| 7 Dec | 2 | | 1 |
| 8 Dec | 3 | | 4 |
| 9 to 11 Dec | 0 | 0 | 0 |

- Phone ratings: 72 in all, every one in the first three days: 36 on chip on 4 December (9 likes, 27 dislikes) and 36 on ambient on 5 and 6 December (23 likes, 13 dislikes). Then the clip page was retired.
- On Ben's votes alone the model is right 70 % of the time with 40 of them (5 Dec), 66 % with 62 and 67 % with 67. More of his votes did not make it better. Claude's 256 overnight verdicts tripled the training set in one night and moved the overall figure by a point.
- What the model favours turned over with the instrument: chip's 55 votes favoured wider stereo, quieter and brighter; ambient's 328 favour darker, quieter, a spectrum that changes faster and timbre that stays put. Ben's 67 ambient votes alone favour darker, faster-changing and wider. **Darker** is the strongest preference in both readings.

**2. The living population moved toward the model's likes, except on the axis it weighs most.** The model's average chance that Ben likes a living organism (Ears descriptors from each one's latest pre-listen):

| | start | end | the model's preference |
|---|---|---|---|
| ambient, P(like), all votes | 0.63 (the 10 founders, 5 Dec 13:35) | 0.79 (16 living, 11 Dec) | |
| ambient, P(like), Ben's votes only | 0.56 | 0.72 | |
| brightness (0-1) | 0.395 | 0.397 | darker (strongest) |
| width | 0.48 | 0.79 | wider (Ben's votes); neutral (all) |
| spectral change | 0.31 | 0.59 | faster |
| loudness | 0.75 | 0.69 | quieter (all votes) |
| chip, P(like) | 0.75 (4 Dec 16:27) | 0.71 (5 Dec, retired) | chip moved slightly away: narrower (0.43 to 0.32) against "wider" |

Caveats: the taste factor itself steers selection (weight 0.21), so part of the rise is the model agreeing with its own choices; and the critic rewards change and width on its own (drift, space), so these two would likely have moved without votes. The one direction only votes ask for, darker, did not move at all.

**Heard (Ears, one radio four rendered by the Pi this morning, 90 s; `ears/sessions/20261211-093349_week1_radio_four_end`).** The rumble floor and a pulsing 110 Hz drone carry it, under a bright band near 950 Hz and thin steady lines at 3-6 kHz; grain clouds thicken from almost nothing to 10-20 starts a second. Very wide, with the low end smeared (left and right correlate 0.06 under 180 Hz, the whole mix −0.27). Ease 0.00 (18 % of the loudness in 2-5 kHz). It sounds like the measured drift: wide and moving, not darker. One four is not the population; a founders-against-now comparison by ear was not made (the Mac was busy with another job, so no new renders).

**3. Health.**

| | |
|---|---|
| births (last 24 h at each summary) | 1,281 · 1,292 · 1,358 · 1,390 · 1,454 · 1,518 · 1,546 (5 to 11 Dec): about 11,100 from 4 Dec 13:00 to 11 Dec 08:40, about 1,550 of them chip |
| rejected | 79 (0.7 %) |
| peak temperature | 70 · 77 · 64 · 78 · 78 · 76 · 76 °C; the pause is at 80 °C, and there were no pauses |
| stops and crashes | none. Every end in the log is a clean one: the bench, test runs and restarts for code updates (39 since 4 Dec 13:00, 32 of them on 4 to 6 December); the nursery has run since 8 Dec 18:07 without one, and systemd counts 0 restarts |
| uptime | 6 days 17 h (since the reboot test on 4 December) |
| disk | 219 GiB free of 235 (3 % used); the population folder is 85 MB, the record now kept small by fossils |
| diversity | 4 of 4 niches throughout; biggest family 8 to 6; sound distance 0.46 to 0.51 (not comparable with chip's 0.84, a different measure of a different instrument) |
| services | sonic-nursery and sonic-clip-page (now the dream desk and the Nursery page) running; sonic-digest.timer ran at 08:40 today; sonic-clips.timer is gone on purpose (clip page retired 7 Dec); sonic-radio and its refill timer, added 7 Dec, running |

The bench's 55 °C peak (Experiment 16) became 76-78 °C under ambient: its pre-listens are longer (70 s, room on) and the radio renders a four every 40 minutes on top. The margin to the pause is 2-4 °C. A pause is safe (breeding waits), but a warm room would start causing them.

**Verdict.** The Pi holds: about 1,400 births a day for a week, cool enough, nothing broken. Taste is still the bottleneck, now more than ever: in the last three days there were about 4,500 births and no votes at all, and the model is stuck near 70 % (two-thirds on Ben's own votes). The population drifted where the critic and the model agree (wider, more changing) but not where only Ben's taste points (darker).

**Open (taste).** How Ben would like to vote now the phone page is gone (IDEAS 59); whether darkness should count in the critic, or only through votes.
