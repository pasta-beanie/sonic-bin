# Fitness: what a good soundscape is here (scoring version s4, 5 December 2026)

Every offspring is pre-listened offline for **70 s** through the same engine, with the room (depth) on, and analysed with Ears. The first 3 s (the fade-in) are skipped. The critic is `sonic_bin/evo/fitness.py`. Its earlier versions (s1–s3), which judged the chip instrument's homeostasis, recovery and form, are at git tag `before-retire-chip`. The score is between 0 and 1:

```
total = gate × (0.25·warmth + 0.25·swell + 0.20·drift + 0.15·space + 0.10·calm + 0.05·cohesion)
```

Each dimension is built from "bands": 1 inside a range, falling along a raised cosine to 0 at a set distance outside it (`_band`). The ranges come from the liked ambient tracks in `media/liked-songs` (the "ref" values below).

## The gate (health)

The score is 0, and the organism is rejected, if the output:
- contains invalid numbers, triggers the safety mute, or peaks above −1 dBFS
- is quieter than −42 LUFS or louder than −12 LUFS
- is more than 35% silence (75% for an accents part judged alone)
- has more than 1.5% of its energy under 25 Hz (rumble) or more than 3.5% over 10 kHz (hiss)
- is frozen: loudness range under 0.5 LU **and** timbral motion under 0.15 octaves

Offspring scoring below `min_fitness` are also rejected. Rejected genomes are archived with the reason, never deleted.

## The six dimensions

| dimension | weight | what it rewards | measured from |
|---|---|---|---|
| warmth | 0.25 | a warm, round middle | brightness 150–900 Hz (ref 265); 45–90% of the energy in 60 Hz–2 kHz, with penalties if more than 55% is under 60 Hz or more than 30% over 2 kHz; tone rather than noise (flatness ≤ 0.15, 0 by 0.40) |
| swell | 0.25 | slow breathing in loudness, without jolts | loudness range 4–14 LU (ref 7.6); the slow (18 s) loudness curve moving 3.5–15 LU; × smoothness from the largest frame-to-frame jump |
| drift | 0.20 | the colour keeps slowly changing | timbral motion 1.2–4.0 octaves (ref 2.0; 0 at 0.15 and 6.5); spectral flux 0.04–0.14 (ref 0.08) |
| space | 0.15 | wide on top, mono underneath | width 0.18–0.55 (ref 0.23); the bass under 180 Hz correlated L–R ≥ 0.80 (penalised under 0.40) |
| calm | 0.10 | no beat, few hard starts | 0.05–1.5 onsets/s (ref 0.6; 0 above 4); beat strength ≤ 0.12; crest factor 12–22 dB |
| cohesion | 0.05 | it holds together | repetition 0.65–0.92 (ref 0.79) |

**Parts judged alone** (`evaluate(genome, role=...)`) use their own ranges: the drone mostly under 250 Hz, narrow (width ≤ 0.20) and with almost no onsets; the pad 150 Hz–2 kHz, width 0.25–0.60; the texture 400 Hz–8 kHz, wide (0.30–0.75) and with almost nothing under 100 Hz; accents 0.08–0.8 onsets/s, no beat, long tails.

## Checked against listening

`python -m sonic_bin.evo.reference score` scores 14 reference clips: windows of the two liked tracks, the granulator piece, three founders (all labelled liked), and five synthetic negatives (a frozen sine, hiss, an out-of-phase sub, a 140 bpm click pulse, a pad that drops to silence). The check passes when every negative is gated out or scores under 0.35, liked clips outscore disliked ones in at least 90% of pairs, and no dimension is 1.00 for every liked clip.

**s4: PASS** (`evo/reference/reports/s4.md`). All five negatives are gated out. Liked clips outscore disliked ones in 94% of 45 pairs. No dimension saturates. One known disagreement: the first window of the second liked track is gated for hiss (4.4% of its energy over 10 kHz, over the 3.5% limit). The limit was kept: safe_render applies an even stricter one (3%) to every clip.

Known leniency: the ten founders score 0.66–1.00, and calm and cohesion are 1.00 for most of them. So selection mostly works through warmth, swell, drift and space.

Every pre-listen records its scoring version. After a rule change, `relisten_stale` in `evo/breeder.py` pre-listens the living population again at the next start; selection always reads each organism's latest pre-listen.

**The quick listen** (10 s) only rejects unhealthy output. Music is judged on the full listen, so slow openings get a fair hearing.

## Where breeding happens

Only on the Raspberry Pi, around the clock (`docs/plan-pi-nursery.md`; the service `sonic-nursery`, 2 helpers at duty 0.5, a pause at 80 °C). Every offspring is pre-listened there with this critic, in the ambient world. The Mac never breeds `evo/styles/ambient`: it plays a pulled copy (`[nodes] breeder = "pi"`) and sends votes, saves and live reports to the Pi's inbox. In the first week (JOURNAL 17) that was about 1,400 births a day, 0.7 % rejected by the gate. On top of fitness, the taste model (`sonic_bin/evo/taste.py`, weight 0.21 of 0.8 on 11 December) and, since 8 December, the votes' nutrient field (`[nutrients]`) lean on which organisms breed and survive.

## Selection

These shape which organisms breed, which survive, and which you hear:
- **Votes:** `+` adds 0.15 and `−` subtracts 0.25. A dislike weighs more than a like.
- **Health:** an unhealthy organism (dropouts, safety mute or a crash live) scores 0.
- **Breeding:** parents are picked by tournaments on *shared* fitness, which is fitness divided by how crowded the organism's region of "sound space" is (population niches: dark/bright at 400 Hz × still/moving at 5 LU loudness range). This keeps several lineages alive.
- **The elite:** the best living genome, the one playing and every bookmark are never retired.
- **Live playback:** organisms are chosen in proportion to fitness squared, and new offspring get a turn.

These definitions are hypotheses, refined in `JOURNAL.md` as Ears shows what they reward.
