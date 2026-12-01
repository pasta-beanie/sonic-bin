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
