# Phase 7 (simplified): faster, deeper evolution

The TouchDesigner feedback loop (image shaping sound) is **postponed**. OSC *to* TouchDesigner works exactly as before. Phase 7 goes entirely into evolution, emergence and self-correction, built in this order.

## 1. Evolution runs faster

Today, about one offspring is born every 15–20 s.

- **Staged pre-listening.** Each offspring first gets a quick 8 s listen. Anything unhealthy is rejected there, without the full 40 s. (Since 2026-12-01 only unhealthy: musical judgment waits for the full listen, so slow openings get a fair hearing.)
- **Several breeders.** Two to three breeder workers share the spare processor cores, still at low priority with a duty-cycle cap.
- **A faster "generation clock".** Shorter default organism lifetimes, plus a `fast` setting for when you want to hear many generations quickly.
- **Target:** several offspring a minute, still **zero dropouts**, measured in a live soak with the breeders running flat out.

## 2. Evolving form

Organisms evolve long-range structure, not only textures that loop.

- **New genes for form:** sections (how many, how long, what changes between them), a development curve (sparse→dense, dark→bright, build-ups and releases), and when to rest (silence cuts as structure).
- **Ears rewards form:** clear section boundaries, contrast between sections, and returns (A … B … A′).
- **Target:** after a few hours of evolution, the best organisms show audible, measured structure over 1–3 minutes.

## 3. Self-correction that learns

- **Memory of what worked.** When a regulator is rewired (a step change), the system records whether the new wiring brought its sensor back. Later rewirings prefer wirings that worked before, in this organism and its descendants, because the memory is inherited.
- **Adaptive targets.** Set points drift slowly over an organism's lifetime, within bounds. The system doesn't stay pinned to one state, and the targets can evolve.
- **Audible ruptures.** A rewiring makes an audible gesture (a cut, a re-voicing, a delay throw), so you hear the moment the system "changes its mind". How strong the gestures are is itself a gene.
- **Target:** measured faster recovery after rewirings, and ruptures that Ears can detect as distinct moments.

## 4. Learning your taste

- **A taste model.** Every `+` and `−` is stored with the organism's Ears description: brightness, density, silence, roughness, form, and so on. A small model learns what your likes have in common, and what your dislikes have in common.
- **Breeding leans toward you.** When choosing parents and which offspring to play, predicted taste counts alongside fitness, even when you're not voting.
- **Readable.** A plain-language summary of what it thinks you like, for example "prefers sparse, dark, slowly changing; dislikes dense noise". You can check it and correct it.
- **Target:** on held-back votes, its predictions beat chance. With no votes at all, it changes nothing.

## Guardrails (unchanged)

- Safety rules, freeze/reset, effector limits and the test suite stay out of evolution's reach.
- The population, disk use and CPU are bounded.
- If the system degrades, it automatically returns to a bookmark or the best stable organism.
- Every change is checked with Ears and the full test suite, and logged in `JOURNAL.md`.
