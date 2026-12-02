# Fitness: what "alive" means here

Every offspring is pre-listened offline for 40 s through the same engine and analysed with Ears before it may play live. A disturbance is forced at 15 s. Organisms with a form are listened to for one whole pass of it (up to 90 s). Scoring version **s3** (2 December 2026). The score is between 0 and 1:

```
total = gate × (0.25·sound + 0.20·form + 0.15·homeostasis + 0.15·novelty + 0.15·structure + 0.10·recovery)
```

## The gate (health)

The score is 0, and the organism is rejected, if the output:
- contains invalid numbers, or triggers a safety mute
- is louder than −12 LUFS or quieter than −48 LUFS
- is more than 90% silence

Offspring scoring below `min_fitness` (0.3) are also rejected. Rejected genomes are archived with the reason, never deleted.

## Homeostasis: "within bounds most of the time, but not all the time"

This is the share of time (after 8 s) that each regulated sensor spends inside its target band, measured against the target the organism was pursuing at that moment: its own target moved by section retargets and slow drift (s3; s2 compared against the base target, so following its own form counted as failure). The best score is 75%, falling to 0 at 25% and to 0.5 at 100%. Never leaving its bands means the organism is effectively frozen. Never reaching them means the self-regulation has failed.

## Novelty: "without collapsing into noise or freezing into repetition"

This is half Ears' *repetition* score, best at 0.8, and half the mean of the *novelty* sensor, best between 0.1 and 0.45. The result is scaled down when the sound becomes noise (spectral flatness above 0.3).

## Structure: "self-similarity at several timescales"

Ears' self-similarity is checked at three timescales, under 2 s, 2–8 s, and from 8 s up to half the capture. A timescale counts if repetition there stands clearly above the background (by 0.2). That part is worth 70%. The other 30% is for having between 1 and 8 big changes per minute.

## Recovery: "recovery from disturbances"

For each disturbance (one forced, plus the genome's own): after the tension **peak**, did tension fall to settled (≤ 0.2) and **stay there for 2 s** within 25 s, and how fast? (s3. s2 timed from the disturbance itself and accepted any passing dip, so a slowly building disturbance or a flickering organism looked instantly recovered.) A disturbance that barely moves the organism scores a neutral 0.6. Pieces without self-regulation get 0.3.

## Sound: "does it sound alive?" (weight 0.25, scoring version s3)

A fitness rule is a compositional opinion, so it is checked against listening before it counts. The reference set in `evo/reference/` holds 14 clips across five aesthetics (sparse clicks, sustained tones, dense noise, clear pulse, slow transformation), labelled like / dislike / neither by listening. `python -m sonic_bin.evo.reference score` reports how often liked clips outscore disliked ones, and whether any aesthetic is penalised as a whole.

- **s1** (spectral spread, loudness range, first-vs-last development): 67 % agreement. It penalised sparse and sub-heavy music, scoring the liked *primes* lowest of all.
- **s2**: **timbral motion**, how far the brightness moves over the listen (spectral centroid, 10th–90th percentile, in octaves; silence counts as dark). 86 % agreement, no penalty on sparse clicks. Known weakness: sustained tones with a deliberately fixed timbre score low, so this opinion carries only a modest weight.
- **s3** (now): the same measure without the ceiling. s2 gave 1.0 from 5 octaves, and by 2 December all 16 living organisms scored 1.00, so it no longer selected. s3 reaches 1.0 only at 8.5 octaves, along a gentle curve (exponent 0.6). Same order as s2, so the same 86 % agreement. Sustained tones keep about half the score of the best-treated aesthetic, as under s2 (`evo/reference/reports/s3.md`).

Weights: form 0.20, sound 0.25, novelty 0.15, structure 0.15, homeostasis 0.15, recovery 0.10. Every pre-listen records its scoring version. After a rule change, `rescore_living` in `evo/breeder.py` pre-listens the living population again; selection always reads each organism's latest pre-listen.

**The quick listen** (6–8 s) only rejects unhealthy output. Music is judged on the full listen, so slow openings get a fair hearing.

## Selection

These shape which organisms breed, which survive, and which you hear:
- **Votes:** `+` adds 0.15 and `−` subtracts 0.25. A dislike weighs more than a like.
- **Live reports:** after each live turn, the organism's tension and health are blended in at 40%.
- **Health:** an unhealthy organism (dropouts, safety mute or a crash live) scores 0.
- **Breeding:** parents are picked by tournaments on *shared* fitness, which is fitness divided by how crowded the organism's region of "sound space" is (see `JOURNAL.md`, experiment 2). This keeps several lineages alive.
- **The elite:** the best living genome, the one playing and every bookmark are never retired.
- **Live playback:** organisms are chosen in proportion to fitness squared, and new offspring get a turn.

These definitions are hypotheses, refined in `JOURNAL.md` as Ears shows what they reward.
