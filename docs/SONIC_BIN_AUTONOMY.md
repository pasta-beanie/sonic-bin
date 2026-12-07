# North star

**A self-organising musical ecosystem in which Ben's primary responsibility is to listen and express his taste.**

Ben should be able to open the habitat, discover what the ecosystem has produced, express an aesthetic judgement and leave. That judgement becomes a signal within the ecosystem, rather than a fresh instruction to its developer.

This autonomy serves the artistic north star in `BRIEF.md`: **music Ben would post under @bnsh_av without apologising for it.** Autonomy is a means to sustaining that music, not an independent optimisation target.

The permanent principles are:

- **Novelty:** continually discover sounds and musical relationships the ecosystem has not encountered.
- **Feedback:** meaningful interactions should have the potential to influence future behaviour.
- **Self-organisation:** coherent musical structures should increasingly emerge from local interactions rather than central instructions.

**Whenever a recurring problem requires human intervention, first ask whether a feedback loop could allow the system to resolve it itself.**

## Status and grounding

This document preserves the full autonomy roadmap proposed in the referenced conversation, “Reaction to Sonic Bin”, and grounds it in the attached `BRIEF.md`, last updated 7 December 2026. It is a living constitution and development direction, not a claim that these mechanisms are implemented or experimentally validated. Illustrative interface figures and unavailable interactive widgets from the conversation are not measured project results.

The implementation has not been audited for this document. Before adding anything, identify what exists, what partially exists and what is missing. Reuse the established architecture and consult `GLOSSARY.md`, `docs/adr/`, `IDEAS.md` and the current session notes.

According to the brief:

- sonic-bin is a cybernetic music experiment. Four organisms, a drone, pad, texture and sparse accents, form one generative ambient soundscape in a shared room with slow weather and no beat.
- The Raspberry Pi breeds organisms continuously. Ears evaluates newborns, votes teach a taste model, and Claude reviews runs and helps correct the system.
- Dreaming Ears provides an additional source of novelty. Liked dreams become nursery founders through the existing founder route.
- The Mac hosts the live set, habitat, Ears, Dreaming Ears and renders. The Pi hosts the nursery, private dream desk and radio server. The public radio at bnsh.io has real listeners whose verdicts affect breeding.
- The 60-second clip phase ended on 5 December 2026. The focus is the ecosystem, habitat, live performance and TouchDesigner outputs. Short renders remain useful experiments, but cannot establish long-term musical interest.
- Ben's reported taste is dark, warm, vast ambient with a rumble floor, no whistle and no walking bass. Liked organisms can bore him on a second hearing. Taste is therefore dynamic, not a stationary target.

The opportunity is to connect existing components into deeper feedback loops, rather than construct a parallel ecosystem.

## 1. Intrinsic curiosity and quality-diversity

Selection and reproduction should be complemented by pressure to explore unfamiliar acoustic territory. “Curiosity” here means an operational novelty reward, not subjective desire.

Ears should maintain an acoustic feature map of what the system has heard, distinguishing densely explored regions from underexplored territory. Dreaming Ears should search the gaps. The nursery should preserve promising discoveries even when they do not immediately match the established taste model.

Investigate **MAP-Elites and quality-diversity algorithms**. Instead of converging on one optimal sound, retain successful sounds across different acoustic niches. Define both behavioural descriptors and quality criteria explicitly. Novelty alone can reward noise or pathological extremes; historical liking alone can eliminate unfamiliar discoveries.

Start with an inexpensive archive and feature set compatible with the Pi's resources. Audit existing Ears features, dream spread and nursery diversity mechanisms before selecting a representation. Keep archive coverage, acoustic diversity, lineage diversity and taste alignment distinguishable.

The objective becomes discovery alongside musical quality. Preserve unusual lineages and unresolved discoveries so they have time to develop.

## 2. A bounded meta-homeostat

Allow the ecosystem to adapt the conditions under which sounds evolve, as well as the sounds themselves. A meta-homeostat regulates existing regulatory processes: a practical application of second-order cybernetics.

| Observed condition | Candidate autonomous response |
| --- | --- |
| Sounds becoming too similar | Increase exploration and mutation within agreed bounds |
| Excessive dissonance | Strengthen coherence constraints |
| Evolutionary stagnation | Introduce new dream founders through the existing route |
| Loss of diversity | Protect rare lineages |
| Repetitive musical behaviour | Increase novelty pressure |
| Declining listener satisfaction | Investigate and reassess permitted selection pressures |
| Healthy, diverse population | Reduce intervention |

These are hypotheses to test, not unconditional rules. Sparse feedback, unfamiliarity and habituation can resemble dissatisfaction. Dissonance can be artistically valuable. No response may alter visitor weights or limits, rewrite objectives, or bypass Ben's authority.

All adjustments must be **bounded, reversible and logged**. Define permitted controls, safe ranges, observation windows, adjustment rates, resource budgets, rollback conditions and a safe fallback. Avoid rapidly changing several controls in response to one noisy measurement. Begin in observation or shadow mode before allowing local experimental control.

The system must never arbitrarily rewrite its objectives or production code. Healthy conditions should lead to less intervention, not continual activity for its own sake.

## 3. Musical symbiosis and relational fitness

An organism can sound mediocre alone and extraordinary in a group. Selection should account for contribution to musical relationships as well as individual fitness.

Explore measurable compatibility: complementary spectral regions, responses to other organisms' activity, leaving space, creating tension and resolving it. Preserve recurring combinations that behave like musical communities, while testing whether their success generalises beyond one seed or moment.

Build on the existing group, seats, reactions, saved combinations and steward. Use the vocabulary and four-part ambient world already established in the project. Do not replace it with four independently optimised synthesizers or an unrelated composition system.

Compare organisms in context through Audition. Evaluate both collective coherence and whether relationships remain interesting over longer listening periods. The aim is composition emerging through interaction, rather than centrally prescribing every musical event.

## 4. Musical memory

Distinguish four useful forms of memory, drawing loosely on neuroscience:

| Memory | Function |
| --- | --- |
| Sensory | What is happening acoustically now |
| Episodic | Previously successful musical moments and their conditions |
| Semantic | Learned relationships between acoustic features and taste |
| Evolutionary | Genomes, lineages and inherited characteristics |

Remember the conditions that made an extraordinary atmosphere possible, not only the resulting recording. Relevant context might include the organisms, their relationships, world state, seed, features and verdicts. Reconstruct those conditions and explore variations rather than replaying the same success indefinitely.

Reuse existing genomes, lineage records, moments, motifs, saved combinations, taste data and listening logs where suitable. Define retention and storage limits. Keep evidence and provenance sufficient to explain why a memory was retained.

Memory should become a source of new behaviour, not a static library of favourite recordings.

## 5. Habituation: boredom as a computational signal

Ben losing interest in a previously liked organism is useful feedback. The ecosystem should distinguish **poor quality** from **familiarity**.

Model underlying quality separately from exposure-dependent reward. Repeated exposure can reduce the immediate selection or recommendation reward without erasing evidence that the organism was once valued. Habituation must recover over time: something tired last week may be beautiful again next month.

Track exposure at useful levels, potentially including an organism, acoustic neighbourhood, motif or repeated combination. Test which level predicts boredom before adding complexity. Treat unobserved listening and sparse verdicts as uncertainty, not evidence of dislike.

Combine habituation with memory and quality-diversity so that familiar favourites can rest, rare discoveries survive, and recovery permits meaningful rediscovery. Do not permanently penalise an entire lineage merely because it has been heard often.

The conversational habituation widget was illustrative. No particular decay formula, numerical quality score or exposure threshold was established.

## 6. Bounded autonomous research

Claude's role can gradually shift from developer towards experimental scientist. The ecosystem should increasingly learn to operate without needing Claude for recurring corrections.

A bounded research loop should:

1. Observe a repeated musical or ecological problem.
2. Form a testable hypothesis.
3. Choose a small, reversible configuration or sandboxed behavioural change.
4. Compare it with a baseline across multiple seeds and appropriate listening durations.
5. Evaluate through Ears, inspect its images, and retain measurements and provenance.
6. Preserve promising discoveries and report uncertainty, failures and resource costs.
7. Present consequential choices or close aesthetic calls to Ben.

For example, test whether reducing texture activity during harmonically dense passages improves coherence. Compare multiple seeds and relevant contexts before claiming success. Do not reintroduce old worlds merely because the original proposal mentioned testing multiple worlds: the current brief specifies one ambient world.

Initially restrict autonomous experiments to configuration and isolated behaviours. Set explicit limits on runtime, compute, disk, experiment count and permitted parameters. A proposed overnight loop is not permission to schedule jobs, operate indefinitely, deploy, or change production code.

Separate experimental retention from production promotion. Autonomous research must not rewrite production code, disrupt breeding, alter public verdict handling, or silently expand its scope.

## 7. The listening interface: Dream Desk

Reduce Ben's routine interaction to listening and expressing aesthetic judgement. Build on the existing private dream desk and habitat rather than assuming a new interface is needed.

Present a manageable selection of discoveries with useful context: what sounds new, why it was retained, and which comparisons merit attention. Summarise actual overnight activity, such as organisms auditioned, niches discovered and founders retained, only when those figures are measured. The original mockup's counts were illustrative.

Include an **Intrigued** verdict. A sound may be unfamiliar, uncomfortable or unresolved and still deserve exploration. Binary liking and disliking can eliminate discoveries prematurely.

Route verdicts through the existing central verdict module. Distinguish Ben's judgement, visitor signals and technical measurements. Any new verdict semantics need a small, explicit design decision; do not silently change public visitor behaviour or weights.

The interface should help Ben hear and judge, not require him to tune synthesis parameters or diagnose routine ecological problems. His ear overrules the metric.

## Phased development roadmap

| Phase | Focus | Intended outcome |
| --- | --- | --- |
| 1 | Curiosity and quality-diversity | The ecosystem actively discovers new sounds |
| 2 | Habituation and memory | It avoids becoming repetitive and supports rediscovery |
| 3 | Meta-homeostasis | It regulates its evolutionary conditions within agreed bounds |
| 4 | Musical symbiosis | Composition increasingly emerges through interaction |
| 5 | Autonomous experimentation | It improves its bounded behaviours through evidence |
| 6 | Human listening interface | Ben's primary input becomes aesthetic judgement |

Begin with an audit, a measurable baseline, then small steps in phases 1 and 2, followed by a bounded meta-homeostat prototype. These build directly on Ears, Dreaming Ears and the nursery. The phases describe increasing capability, not permission to implement everything in one session. Listening and feedback should inform every phase.

### First development increment

1. Read the current brief, glossary, architecture decisions and relevant session notes. Inspect concurrent changes before touching shared files.
2. Map each proposal to existing modules and identify duplication risks.
3. Establish a baseline of acoustic diversity, archive coverage, repetition, stagnation, taste alignment and resource cost. State which measurements exist and which need instrumentation.
4. Choose one small, reversible local increment in curiosity or habituation. State the expected audible effect and how it will be evaluated.
5. Compare baseline and experiment using controlled seeds, Audition and Ears. Inspect the images before making musical claims.
6. Record what changed, what it sounded like, what Ears measured and what remains uncertain. Recommend the next increment from that evidence.

No numerical thresholds are mandated here. Choose them from the baseline and document the rationale rather than inventing evidence.

### Continuing research questions

- What constitutes musical novelty, beyond numerical distance in a feature space?
- Can taste be learned without inducing convergence?
- Can collective coherence emerge through individual and relational selection?
- How does liking change with exposure, time and context?
- Does an improvement remain interesting over an hour, rather than only a short render?
- Are the feedback loops reducing recurring human intervention while preserving artistic authority?

## Production safeguards and working boundaries

The current `BRIEF.md` remains authoritative for operational safeguards. Re-read it when beginning implementation. This roadmap does not override it or authorise deployment.

### Pi, breeding and public listeners

- **Never stop or disable breeding on the Pi. Never stop any Pi service without Ben's explicit yes.** Pi code updates, git pulls and restarts also require his yes.
- Access the Pi only through `sonic_bin/tools/pi_link.py`.
- The radio is public and live. Changes to `sonic_bin/evo/radio.py`, `deploy/sonic-radio*`, `config.toml [radio]` or anything touching visitor verdicts are production changes affecting real listeners and breeding.
- Visitor weights and limits are Ben's taste decisions, recorded in IDEAS 52 and ADR 0002. Do not change them. Visitors cannot kick, as of 7 December 2026.
- Do not let a meta-homeostat or experiment bypass these restrictions. Public satisfaction signals do not authorise changes to their weighting.

### Scope, privacy and concurrent work

- Do not widen scope without asking. Break large ideas into small shippable steps and state plainly when something is too ambitious.
- The repo is public. Never put `media/liked-songs/`, vote inboxes or secrets in git. Secrets belong in `config.local.toml`.
- Other Claude sessions may be working in the same repo and files. Read before overwriting and do not commit someone else's unfinished work.
- Use the central routes already established: `evo/verdicts.py` for verdicts, `tools/pi_link.py` for Pi access, `dreaming/founder.py` for founders, and `web/pages.py` for the shared page server.
- Parked threads are not automatically included: the live start-up spike, habitat tweaks, polyrhythm/pendulum mode and parked clip-phase sound notes require Ben's direction before being picked up.

### Verification and reporting

- Use `.venv/bin/python`, never system `python3`.
- Use unittest, not pytest: `.venv/bin/python -m unittest discover -s tests -t .`. The full suite takes about ten minutes; for small changes run the relevant tests. The brief identifies existing flakes in TestLiveTap under load, the pi_sync end-state race and notes review timing.
- All offline listening goes through Audition (`evo/audition.py`). Nothing else should build an offline group.
- Render command from the brief: `.venv/bin/python -m sonic_bin.tools.render_styles ambient <seed> --seconds 60 --tag <tag>`.
- Listen with `.venv/bin/python -m sonic_bin.ears listen --wav <file> --name <name>` and inspect its images, following `docs/ears.md`.
- Optional reference comparison: `.venv/bin/python -m sonic_bin.tools.style_profile compare ambient <file>.wav`. Compare like with like; a short clip cannot demonstrate a whole track's slow swell, and feature similarity is not aesthetic proof.
- Sound should remain bit-identical unless a change intentionally alters it. Say which applies.
- Report briefly in plain language: what it sounds like, what Ears measured and what changed. Bring Ben close aesthetic calls; his ear overrules metrics.
- During a later authorised implementation session, follow the brief's rule to commit each accepted change and push to `main`, while respecting concurrent work. This document's creation authorises no repository changes, commits, pushes or deployments.
- For publication, use clear, non-academic writing without em dashes and keep evidence separate from speculation.

## Definition of success

Ben can return to sonic-bin and hear genuinely unfamiliar, musically worthwhile sounds. The system preserves rare possibilities, responds to feedback, rests familiar material, recalls productive conditions and sustains coherent relationships over time.

It handles more recurring problems through bounded feedback loops, while leaving Ben in artistic control. It behaves as an autonomous musical environment from which composition emerges, without claims of consciousness or subjective desire.

Ben cultivates the conditions. The ecosystem discovers what can grow within them.

## Starting Claude Code prompt

Read `BRIEF.md` and `SONIC_BIN_AUTONOMY.md` in full, then the relevant glossary, architecture decisions and current session notes.

North star: transform sonic-bin into a self-organising musical ecosystem in which Ben's primary responsibility is to listen and express his taste. This serves the brief's artistic north star: music he would post under @bnsh_av without apologising for it. Novelty, feedback and self-organisation govern the work.

Begin with an architecture audit against the roadmap. Identify what already exists, partially exists and is missing, especially in Ears, Dreaming Ears, the nursery, taste model, memory and group interactions. Reuse existing modules and central routes. Inspect concurrent work before editing.

Establish a measurable baseline of acoustic diversity, novelty, stagnation, repetition and resource cost. Then select and implement one small, reversible local increment in curiosity/quality-diversity or habituation/memory. Evaluate it before expanding. Prototype meta-homeostasis in shadow mode once the measurements support it. Treat MAP-Elites as a candidate to investigate, not a mandatory rewrite.

Use controlled seeds and appropriate listening durations. Build offline groups only through Audition. Listen through Ears and inspect its images before making musical claims. Keep underlying quality separate from familiarity, preserve rare discoveries and allow an Intrigued response. Do not let the taste model collapse exploration into one narrow aesthetic.

Respect every safeguard in the current BRIEF.md. Never interrupt Pi breeding or stop Pi services. No Pi updates or deployment without Ben's explicit yes. Do not change visitor weights, limits or kick behaviour. Keep autonomous research within bounded configuration or isolated behavioural experiments; never let it rewrite production code. Do not pick up unrelated parked work or widen scope without asking.

Use the project's virtual environment and relevant unittest checks. State whether audio should remain bit-identical. Keep compute and storage reasonable, especially on the Pi. Log experiments, limits, results and rollback paths.

Work independently within this small scope. Continue from audit into the chosen implementation and evaluation rather than stopping at a plan. Report briefly in plain language: what changed, what it sounds like, what Ears measured, what remains uncertain and the evidence-based next step. Bring Ben meaningful aesthetic decisions and consequential architectural choices. Follow the current brief's acceptance and commit rules; do not treat this prompt as permission for production changes or deployment.
