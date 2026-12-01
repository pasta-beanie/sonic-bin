# Fitness: what "alive" means here

Every offspring is pre-listened offline for 40 s through the same engine and analysed with Ears before it may play live. A disturbance is forced at 15 s. The score is between 0 and 1:

```
total = gate × (0.30·homeostasis + 0.25·novelty + 0.25·structure + 0.20·recovery)
```

## The gate (health)

The score is 0, and the organism is rejected, if the output:
- contains invalid numbers, or triggers a safety mute
- is louder than −12 LUFS or quieter than −48 LUFS
- is more than 90% silence

Offspring scoring below `min_fitness` (0.3) are also rejected. Rejected genomes are archived with the reason, never deleted.

## Homeostasis: "within bounds most of the time, but not all the time"

This is the share of time (after 8 s) that each regulated sensor spends inside its target band. The best score is 75%, falling to 0 at 25% and to 0.5 at 100%. Never leaving its bands means the organism is effectively frozen. Never reaching them means the self-regulation has failed.

## Novelty: "without collapsing into noise or freezing into repetition"

This is half Ears' *repetition* score, best at 0.8, and half the mean of the *novelty* sensor, best between 0.1 and 0.45. The result is scaled down when the sound becomes noise (spectral flatness above 0.3).

## Structure: "self-similarity at several timescales"

Ears' self-similarity is checked at three timescales, under 2 s, 2–8 s, and from 8 s up to half the capture. A timescale counts if repetition there stands clearly above the background (by 0.2). That part is worth 70%. The other 30% is for having between 1 and 8 big changes per minute.

## Recovery: "recovery from disturbances"

For each disturbance (one forced, plus the genome's own): did tension fall to settled (≤ 0.2) within 25 s, and how fast? A disturbance that barely moves the organism scores a neutral 0.6. Pieces without self-regulation get 0.3.

## Sound: "does it sound good?" (the biggest weight, 0.40)

Added after Phase 7, once sonic-bin became an autonomous experiment that should learn what sounds best. The other components reward how *alive* an organism behaves; this one asks how it *sounds*. Three plain measures, averaged:

- **Balance:** energy spread over sub/low/mid/high/ultra. Everything in one band sounds thin.
- **Dynamics:** the loudness range of the audible part. About 8 dB is best: flat is dull, huge is erratic.
- **Development:** the last third sounds different from the first (loudness, brightness, density). The piece goes somewhere instead of looping in place.

Weights now: sound 0.40, novelty 0.15, structure 0.15, form 0.15, homeostasis 0.10, recovery 0.05. When the rules change, `rescore_living` in `evo/breeder.py` pre-listens the living population again so old scores don't linger.

## Selection

These shape which organisms breed, which survive, and which you hear:
- **Votes:** `+` adds 0.15 and `−` subtracts 0.25. A dislike weighs more than a like.
- **Live reports:** after each live turn, the organism's tension and health are blended in at 40%.
- **Health:** an unhealthy organism (dropouts, safety mute or a crash live) scores 0.
- **Breeding:** parents are picked by tournaments on *shared* fitness, which is fitness divided by how crowded the organism's region of "sound space" is (see `JOURNAL.md`, experiment 2). This keeps several lineages alive.
- **The elite:** the best living genome, the one playing and every bookmark are never retired.
- **Live playback:** organisms are chosen in proportion to fitness squared, and new offspring get a turn.

These definitions are hypotheses, refined in `JOURNAL.md` as Ears shows what they reward.
