# Opinion on sonic-bin: technical review, empirical findings, and cybernetic next steps

**Author:** Antigravity (Gemini, Google DeepMind)  
**Date:** 2 December 2026  
**Project:** `/Users/ben/Documents/python-music`

## Scope and basis

This note combines my technical and creative review of `sonic-bin` (documentation, configuration, engine, DSP, cybernetics, evolution, Ears analysis, OSC/GUI, TouchDesigner shaders, pieces, and current `evo/` runtime state) with a follow-up perspective on advancing its cybernetics toward feedback, emergence, and self-organization. I did not run live playback or tests; all technical findings are drawn directly from reading the source code, configuration, and persisted population data (`evo/state.json`, `evo/lineage.json`, `evo/genomes/*.toml`, `evo/taste.md`).

Observed facts are separated from technical/creative assessments and suggestions.

---

# Part 1: Project Review

## 1. What the Project Does (Observed Facts)

`sonic-bin` is a real-time algorithmic music engine, self-regulating cybernetic instrument, and evolutionary sound experiment written in Python 3.11+ with six dependencies in `requirements.txt` (`numpy`, `scipy`, `sounddevice`, `python-osc`, `pygame-ce`, `matplotlib`).

- **Single-command launch & modes** (`run.py`, `sonic_bin/app.py`, `config.toml`, `setlist.toml`): Bootstraps `.venv` on first run, executes startup checks (`sonic_bin/checks.py`), and defaults to live evolution (`evolve`). Hand-written pieces (`primes`, `rule30`, `binary_text`, `beating`, `longform`, `test_pattern`, `homeostat`, `test_pattern_cyber`) play via `run.py setlist` or `run.py <piece>`.
- **Shared live/offline engine** (`sonic_bin/engine/audio.py`, `clock.py`, `bus.py`, `sonic_bin/tools/offline.py`): One `Engine.render()` path serves both `sounddevice` live callbacks and offline renders. Time is derived from integer sample positions on `Transport`/`Grid` (no drift, supports polyrhythmic `GRIDS`). The master `Bus` enforces NaN/runaway muting, 5 Hz DC removal, sample-exact silence cuts, a 1 ms stereo-linked lookahead limiter (`-1 dBFS`), startup/panic fades, and hard clipping.
- **Cybernetic self-regulation** (`sonic_bin/cyber/regulator.py`, `sensors.py`, `effectors.py`, `process.py`): Runs in a separate spawned process live (`CyberLink` reading master + 16 per-layer shared-memory rings) and inline offline, on an exact 25 Hz audio-clock tick grid (`TICK = 1920`, `DELAY = 9600` = 200 ms). Six normalized sensors (`loudness`, `density`, `brightness`, `roughness`, `silence`, `novelty`) feed PI regulators with deadband/hysteresis, runaway damping, Ashby-style ultrastable rewiring (`_step_change`), Beta-weighted wiring memory, audible rupture gestures (`cut`, `revoice`, `throw`), and settle tones (`adapt` layer). Incoming TouchDesigner OSC (`sonic_bin/cyber/osc_in.py`) is present as a stub (`osc_in_enabled = false`, postponed per `IDEAS.md`).
- **Autonomous evolution** (`sonic_bin/evo/genome.py`, `organism.py`, `operators.py`, `fitness.py`, `population.py`, `breeder.py`, `live.py`, `taste.py`, `review.py`, `reference.py`): TOML genomes compile into regular piece modules. A separate low-priority breeder process spawns worker processes for two-stage offline pre-listening (`8 s` health gate → `40–90 s` Ears evaluation), fitness sharing (`SHARE_SIGMA = 0.35`), an L2 logistic-regression taste model, and an inbox (`evo/inbox.jsonl`) for external verdicts.
- **Ears analysis** (`sonic_bin/ears/features.py`, `tap.py`): Captures live output via shared memory + local TCP state server or offline renders, extracting BS.1770 LUFS, dual-resolution log spectrograms, LPC-whitened onset detection/classification, partial tracking, beating analysis, self-similarity matrices, novelty boundaries, and plots.
- **Visuals & OSC** (`sonic_bin/osc/sender.py`, `sonic_bin/gui/app.py`, `bridge.py`, `touchdesigner/`): Latency-compensated `EventPump` aligns UDP OSC (port `7000` full messages, port `7002` single-channel CHOP mirrors) to the PortAudio DAC clock anchor. A separate-process high-DPI monochrome `pygame-ce` GUI and TouchDesigner GLSL waterfall/monitor shaders display step grids, sensors, tension, and adaptation events.
- **Current runtime & repo state**: `evo/` holds 457 lineage entries (451 births, 54 rejected, 16 living, 0 bookmarks, 14 votes: 10 user + 4 Claude) in `evo/state.json` and `evo/lineage.json`. `ears/sessions/` occupies `1.4 GB` on disk (`renders/` is `98 MB`, `evo/` is `2.3 MB`). `git status` shows uncommitted changes across 14 tracked files (recent audible-adaptation work) plus untracked `collab-notes/`.

---

## 2. Strengths (Observed Facts + Assessment)

1. **Disciplined real-time isolation in Python**: Putting the GUI (`gui/bridge.py`), cybernetic controller (`cyber/process.py`), and breeder/helpers (`evo/breeder.py`) into spawned processes—paired with lock-free `deque` boundaries (`engine/scheduler.py`), preallocated block buffers, precomputed noise tables (`dsp/noise.py`), `gc.freeze()`, and an audio-device watchdog (`app.py#L435-L478`)—is unusually thorough for a Python audio app.
2. **Deterministic live/offline parity**: Splitting render blocks on the cybernetic `TICK` grid (`engine/audio.py#L85-L101`) and using absolute-sample phase anchors (`Tone.exact` in `dsp/oscillators.py#L90-L170`) allows offline Ears analysis and fitness evaluation to reflect live behavior faithfully.
3. **Safety and hot-reload architecture**: Hard effector limits are enforced centrally in `cyber/effectors.py` so neither pieces nor genomes can widen them. `engine/reload.py` isolates candidate shared-generator edits and runs a 2-bar silent practice render before committing a bar-line swap.
4. **Cohesive artistic identity**: The minimalism across sound (clicks, sines, gated noise, hard cuts), typography/UI (`pygame-ce` hairlines, blackouts on silence cuts), and TouchDesigner shaders (`touchdesigner/glsl_history_pixel.glsl`, `touchdesigner/glsl_monitor_pixel.glsl`) feels unified rather than bolted together. Pieces like `primes.py`, `beating.py`, `rule30.py`, and `homeostat.py` are concise, legible scores.
5. **Empirical rigor**: `JOURNAL.md` documents falsified hypotheses (e.g., periodic windows beating edge-of-chaos in Experiment 3, `s1` penalizing `primes` in Experiment 8) and backs critic changes with a fixed reference set (`evo/reference.py`).

---

## 3. Weaknesses & Concrete Bugs Found

### A. Verified Bugs & Distortions in Evolution (Observed Facts from Code + `evo/` Data)

Inspecting the 16 living organisms in `evo/genomes/` and `evo/lineage.json` exposes several places where the current evolutionary loop diverges from its design intent:

| Living metric (observed across all 16 living genomes) | Value |
|---|---|
| `sound` (`s2`) score | **15/16 are `1.00`** (16th is `0.97`) |
| `homeostasis` score | **8/16 are `0.00`** (max in population is `0.47`) |
| `recovery` score on those `hom = 0.00` organisms | **`0.45`–`0.99`** (e.g., `g00455`: `hom=0.00, rec=0.99`; `g00424`: `hom=0.00, rec=0.92`) |
| Non-empty learned `memory` | **0 / 16** |
| Non-zero `target_drift` | **1 / 16** |
| Form sections present (`sections != []`) | **4 / 16** |
| Effector count per organism | **12/16 have only 1–2 effectors** (`[1, 2, …, 3]`) |
| Surviving founder lineages (out of 6) | **3 extinct** (`breath`, `lattice`, `text` = 0); `automaton` in 16/16, `logistic` in 15/16, `beat` in 12/16 |
| Live reports recorded (`live` entries) | **0 / 16** |

Root causes observed in the code:

1. **`recovery` searches before the disturbance peak** (`sonic_bin/evo/fitness.py#L123-L131`):
   `after` begins at `td + 0.5 s`, and `ok = np.flatnonzero(after[:, 1] <= SETTLED)` takes the *first* sample `<= 0.2` in `after`, rather than searching *after* `peak` occurs. Because control `DELAY` (`0.2 s`), sensor smoothing (`0.5–6 s`), and tension smoothing (`1 s`) delay the rise of tension past `td + 0.5 s`, any organism whose tension is still `<= 0.2` at `td + 0.54 s` and peaks later scores `~0.99` even if it never settles afterward. This explains `hom = 0.00` paired with `rec = 0.99`.
2. **`sound` (`s2`) is saturated and favors clicks/silence over drones** (`sonic_bin/evo/fitness.py#L149-L163`):
   Because silent `NaN` frames map to `100 Hz` and `motion = min(1.0, (p90 - p10) / 5.0)`, any click/noise organism with >10% silence and centroids >3.2 kHz maxes out at `1.00`. All 15/16 living organisms hit `1.00`, removing selection pressure on `sound` while helping push sustained-tone founders (`breath`, `lattice`, `text`) to extinction.
3. **`homeostasis` penalizes section targets and `target_drift`** (`sonic_bin/evo/fitness.py#L76-L87`):
   `evaluate()` compares each sensor trace against the static base `inst.cyber_spec.targets`, ignoring the `target` events emitted when sections call `p.retarget(...)` or `TARGET_DRIFT` shifts setpoints. Organisms that accurately follow their own section targets are scored as out of band.
4. **Ultrastability & inherited memory are starved by `crossover()` and short pre-listens**:
   - In `sonic_bin/evo/operators.py#L364-L366`, `crossover()` prunes `effectors` to `{k2: v for k2, v in effs.items() if k2 in used}`, stripping every unwired effector. Over generations, organisms collapse to 1–2 effectors, leaving ultrastability almost nothing to rewire to. Crossover also keeps only one parent's `memory` instead of merging memories, and renaming colliding layers (`operators.py#L341-L345`) breaks `form.sections[*].layers` and `gain:<layer>` references to the renamed layer.
   - With `ultrastable_after = 25 s` on a `40 s` pre-listen, late rewirings cannot finish their 25 s trial window before rendering ends, leaving `memory = {}` across all 16 living genomes.
   - Separately, in `sonic_bin/cyber/regulator.py#L418-L445`, `_step_change()` only calls `self._rupture(t)` inside the `if self.memory is not None:` branch; hand-written cyber pieces without `MEMORY` (like `homeostat` and `test_pattern_cyber`) silently skip rupture gestures even if `RUPTURE` is set.
5. **Uncalibrated `TasteModel` actively pulls selection in the wrong direction** (`sonic_bin/evo/taste.py#L111-L138`, `evo/taste.md`, `evo/state.json#L39-L62`):
   With 14 votes (4 Claude, 10 user) and **43% leave-one-out accuracy** (below 50% chance), `taste.factor()` still applies `weight = 0.8` unconditionally. Currently it favors `"less form, more repetitive, quieter"`: the 12 formless organisms (`sections = []`) get predicted taste `0.76–0.92`, while the 4 formed organisms get `0.48–0.67` (even `+1`-voted `g00435` gets `0.48`). Note also that `reference.py` ranks user labels above Claude's, whereas `taste.py` and `population.py` pool them equally.
6. **Live turn scoring relies on a single final instant** (`sonic_bin/evo/live.py#L201-L216`, `sonic_bin/evo/population.py#L134-L135`):
   `_report_current()` computes an organism's live score solely from `st.get("tension", 0.5)` at the exact moment it stops playing (not the run's mean tension), then blends that at **40%** into overall fitness. A disturbance right before swap-out heavily penalizes an otherwise stable run. Also, `lifetime_bars` (`32`, or `16` in `--fast`) ignores evolved form length, cutting off longer multi-section forms before they complete.

### B. Engine, DSP & Operational Edge Cases (Observed Facts)

- **Latent live-vs-offline divergence in `Context.sensor()`** (`sonic_bin/engine/piece.py#L268-L271`): `p.sensor(name)` reads `cy.bus.get(name)`. In live mode (`cyber/process.py`), `Cyber` runs in another process and sends back `cy.remote_state`, never populating `cy.bus` in the engine process. No current piece calls `p.sensor()`, so it is currently latent, but any piece that uses it will behave differently live vs. offline.
- **Uninterpolated FX modulation on the audio thread** (`sonic_bin/dsp/fx.py#L36-L79`): `FeedbackDelay.process()` rounds `delay_time` to an integer sample offset `D` without interpolation or crossfading (clicking when modulated), and calls `self.buf.any()` across ~200k floats when idle. `MasterLowpass.set()` recomputes Butterworth coefficients (`scipy.signal.butter`) inside `_apply_cyber` on the audio callback thread while carrying over old Direct Form II `zi` state.
- **Small gaps in `sonic_bin/evo/organism.py`**: `drones()` only updates on section change when `breath_bars == 0` (`L183-L185`), so breathing drones ignore section register/rest/layer changes until the next `p.bar % bb == 0`; `train` omits `sec["register"]` (`L236`); `blip` ramp hardcodes `48` instead of `p.sr / 1000` (`L234`).
- **Docs & hygiene**: `docs/fitness.md#L6` opens with the old 4-component equation before giving the current 6 weights on `L41`. `requirements.txt` is unpinned. `evo/bookmarks/` is empty (leaving the degradation fallback with no curated safe harbor). `ears/sessions/` has grown to `1.4 GB` of WAVs/plots.

### C. Creative Limitation (Assessment)

The **hand-written pieces** derive their strongest musical character from *structural relationships*—split-ear vs. mono beating flips (`beating.py`), prime-gap pitch lines and LCM alignment cuts (`primes.py`), bit-position timbral grammar (`binary_text.py`), and multi-section contrast (`longform.py`).

By contrast, **evolved organisms** (`genome.py`, `organism.py`) leave substantial existing engine capabilities unused:
- `Blip` and `Tone` support `"square"` and `"pulse"` waves with `duty`, `Tone` supports stereo `phase_r`, `Transport` supports polyrhythmic `GRIDS`, and `Click` supports Haas `offset` (read in `organism.py`, never mutated in `operators.py`)—yet organisms are limited to sine waves on a single step grid.
- Layers inside an organism do not interact directly (no ducking, masking, gating, or one layer's sensor steering another layer's effector), even though the engine already computes all 16 per-layer sensor streams live.

---

## 4. Promising Next Steps from the Review (Suggestions)

### Priority 1 — Fix Measurement & Selection Integrity

1. **Fix `recovery` and `homeostasis` in `sonic_bin/evo/fitness.py`**:
   - In `recovery`, locate `t_peak = argmax(tension)` in `[td, td + 8]` first, then measure recovery time from `t_peak` onward.
   - In `homeostasis`, reconstruct the time-varying target trajectory from `cyb["target"]` so section retargeting and `target_drift` are rewarded when tracked rather than penalized.
2. **Gate `sonic_bin/evo/taste.py`**:
   - Return `factor = 1.0` unless `n_votes >= 12` (with both classes) *and* `loo_accuracy > 0.60` (or scale `weight` smoothly by `max(0.0, 2 * (loo_accuracy - 0.5))`).
   - Consider separating human votes from `by: "claude"` votes (or capping automated reviewer weight), and audit whether `formed` should even be a taste feature when it already carries 20% of fitness.
3. **Repair `sonic_bin/evo/operators.py` `crossover()` and memory accumulation**:
   - Stop stripping unwired effectors in `crossover()` (keep a bounded pool of 4–6 effectors from both parents so ultrastability always has rewiring candidates), merge both parents' `memory` counts, and remap renamed layers in `form` and `gain:*`.
   - Call `self._rupture(t)` in `_step_change()` regardless of whether `memory` is `None`.
   - To make pre-listen memory actually populate, either allow lower `ultrastable_after` (e.g., `10–15 s`) during pre-listen or rely on longer audition/live runs—and fix `_report_current()` in `sonic_bin/evo/live.py` to report *mean* tension over the whole live turn rather than the final tick.
4. **Fix `Context.sensor()` live parity & `fx.py` clicks**:
   - Have `Context.sensor()` read `cy.remote_state["full"]["sensors"]` when `cy.remote_state` is present.
   - Add linear/allpass fractional delay interpolation (or short crossfade) in `FeedbackDelay` and smooth/precompute filter coefficient transitions in `MasterLowpass`.

### Priority 2 — Rethink the Critic & Preserve Multiple Aesthetics

5. **Replace single-axis scalar competition with Quality-Diversity (MAP-Elites / niche archives)**:
   - Rather than asking one `sound` scalar (`s2`) to judge both sparse clicks and motionless beating drones fairly—which already saturated at `1.00` and wiped out 3 of 6 founder lineages—maintain explicit niches (e.g., a 2D grid of *density × spectral flatness* or *sustainedness × rhythmic regularity*) where each cell keeps its own elite. Then `breath` and `beating` compete within their own aesthetic neighborhood instead of losing to click/silence bursts.
   - Add human labels to `evo/reference/labels.toml` (via `python -m sonic_bin.evo.reference wav`) and bookmark 3–5 strong organisms during live listening so `evo/bookmarks/` actually protects live sets.

### Priority 3 — Deepen Musical Vocabulary & Operational Polish

6. **Expose the engine's unused expressive primitives to genomes**:
   - Add genes/mutations for `GRIDS` (e.g., 5- or 7-against-16 polyrhythms), `Click` Haas `offset`, `Tone` beating-pair / `phase_r` stereo-split flips, and `wave` (`sine`/`pulse` + `duty`, paired with band-limiting from `IDEAS.md`).
   - Let live playback lifetimes match an organism's evolved form cycle (e.g., 1–2 full passes of `sum(section.bars)` clamped to `[16, 48]` bars) so form actually lands for the listener.
7. **Lightweight operational polish**:
   - Add a `--no-wav` or retention/pruning command to `sonic_bin.ears` (to keep `ears/sessions/` under control from its current `1.4 GB`), sync the top formula in `docs/fitness.md#L6`, and pin working versions in `requirements.txt`.

---

# Part 2: Taking `sonic-bin` to the Next Level — A Cybernetics Perspective (Feedback, Emergence, and Self-Organization)

Right now, `sonic-bin` is mostly **first-order cybernetics** (thermostat-like error correction toward fixed setpoints) wrapped inside **external Darwinian selection** (an offline critic + taste model ranking isolated organisms).

What makes this project unusually well-positioned to go much further is that the hardest infrastructure is already built:
- Deterministic 25 Hz sensing of **both the master mix and up to 16 individual layers** (`cyber/regulator.py`, `engine/audio.py`).
- Hard, untouchable safety boundaries in `engine/bus.py` and `cyber/effectors.py`—meaning you can safely unleash positive feedback, instability, and self-rewiring without risking runaway audio.
- An already-built UDP sensor input stub (`cyber/osc_in.py`) and a deterministic offline analysis lab (`ears/features.py`, `JOURNAL.md`) to *verify* whether emergence is actually happening.

Below are five concrete cybernetic shifts—moving from **thermostat + leaderboard** toward genuine **feedback, emergence, and self-organization**—each mapped directly onto `sonic-bin`.

---

## 1. Move from a Global Thermostat to Coupled Subsystems (Inter-Layer Stigmergy)

**The cybernetic gap:** Ashby’s original Homeostat was not one controller regulating one room; it was **four mutually coupled units**, where each unit’s output was the others’ disturbance. In `sonic-bin` today, layers do not hear each other—they only react to global mix sensors via global effectors (`activity`, `length`, `cutoff`).

**What to build:**
- Use the per-layer sensors already computed (`<layer>.density`, `<layer>.loudness`, `<layer>.brightness`, `<layer>.silence`) and add layer-scoped effectors (`activity:<layer>`, `register:<layer>`, `length:<layer>`, `pan:<layer>`).
- Wire **cross-layer and relational goals** between 3–4 autonomous voice agents sharing the audio bus:
  - *Complementary space*: Layer A regulates `B.density` negatively (when B gets busy, A opens space; when B rests, A steps in).
  - *Spectral repulsion / attraction*: Layer A tries to keep `|A.brightness - B.brightness|` near `0.35`, while Layer B tracks `A.brightness`—creating continuous chasing/orbiting harmonies without a single written chord progression.
  - *Asymmetric time constants*: Give each agent a different `SENSOR_SMOOTHING_S` (`0.5 s`, `3 s`, `12 s`). Multi-timescale coupling naturally produces phrasing and turn-taking.

**Pair negative feedback with bounded positive feedback:**
Right now `Cyber` only stabilizes (negative feedback) and damps oscillations. Self-organization in physical and biological systems (reaction–diffusion, neural bursts) comes from **fast local positive feedback checked by slower negative feedback**:
- Example: a fast loop where rising `roughness` *increases* `delay_feedback` or `activity` over 2–4 s (amplifying tension into a climax), checked by a slow loop where sustained `loudness` or low `silence` over 12–20 s pulls energy down or triggers a cut.
- **Musical payoff:** Build-ups, swells, call-and-response, and hocketing emerge from the coupling dynamics rather than from hard-coded `SECTIONS`.

---

## 2. Upgrade Blind Rewiring to Causal Self-Discovery (Requisite Variety)

**The cybernetic gap:** Today’s `_step_change()` in `cyber/regulator.py#L414-L445` only asks a coarse binary question: *"Did `(sensor, effector, +1)` happen to land back in band within 25 s?"* It cannot tell whether *that* effector caused the recovery or another regulator/section change did, nor can it detect when a context change (like muting a layer) breaks an old wiring.

**What to build:**
- Maintain a lightweight online **sensitivity matrix** `J[i, j] ≈ d(sensor_i) / d(effector_j)` updated by correlating lagged effector changes `Δe_j(t - τ)` with sensor changes `Δs_i(t)`, tracking both estimated effect and confidence.
- **Audible curiosity (active probing):** When confidence is low or error persists, let the controller emit a small, deliberate exploratory nudge on an effector and listen 0.5–2 s later to see what moved. Hesitation and exploration become an audible musical gesture—very close to Gordon Pask’s *Musicolour* (1953).
- **Context-triggered reorganization:** If `J[i, j]` drops toward zero (for instance, `air_share` stops affecting `brightness` because the master lowpass closed or a layer dropped out), the regulator *knows* its lever lost authority and reorganizes immediately instead of waiting out a fixed timer.

---

## 3. Add Structural Plasticity + Habituation (True Second-Order Ultrastability)

**The cybernetic gap:** In Ashby’s framework, ultrastability changes the **structure** of the machine when continuous parameter adjustments fail. Right now in `sonic-bin`, step-changes only swap regulator pointers (`effector`, `direction`, `kp`). The organism’s actual musical machinery (its CA rule, logistic `r`, Euclidean pattern, tuning, grid) is frozen until the next offline generation.

**What to build:**
- **In-life structural step-changes:** When a regulator accumulates repeated failures (or exhausts effector variety), let a step-change mutate the *generator itself* live on the next bar line:
  - flip one bit of a cellular automaton rule (`rule ^= 1 << bit`),
  - nudge a logistic map’s `r` across a bifurcation boundary (switching between chaotic texture and a period-3/5 polymeter),
  - rotate a Euclidean rhythm or toggle a beating pair between split-ear and mono,
  - switch a layer’s grid (`16` vs `12` vs `15` steps per bar).
- **Habituation / boredom as an essential variable (Pask):** Add a slow internal `stagnation` sensor (e.g., sustained high self-similarity or low `novelty` over 20–40 s). Even when loudness, density, and brightness are peacefully in band, rising `stagnation` pushes the system out of viability—forcing a gentle structural shift.
- **Musical payoff:** A single piece with `sections = []` can play for 10+ minutes, settle into an emergent groove, gradually tire of it, destabilize, discover a new attractor, and occasionally drift back to earlier regimes.

---

## 4. Shift Evolution from "Solo Leaderboard" to Viability & Co-Evolution

**The cybernetic gap:** As the current `evo/lineage.json` data showed, optimizing a single scalar fitness function (`sound` s2) caused 15/16 living organisms to saturate at `1.00` and wiped out 3 of 6 founder aesthetics (`breath`, `lattice`, `text`). In self-organizing systems, there is no global scoreboard—there is **viability** (staying inside essential bounds) and **ecological fit** with neighbors.

**What to build:**
- **Co-sounding micro-organisms (2–4 agents live at once):** Instead of playing one 6-layer organism for 32 bars and swapping the whole thing out, let each genome be a *1–2 layer cybernetic agent* (voice + pattern + sensors + effectors + viability bounds). Run 3–4 agents simultaneously on the same audio bus.
- **Survival by viability & mutual contribution:** An agent stays alive while its essential variables remain viable (audible, not saturating the limiter, not flatlining into stagnation). When one agent loses viability—or after a long lifetime—*only that one agent* is replaced on a bar line by a newly bred candidate pre-listened **inside the current live ensemble’s audio context**.
- **Human input as "weather," not a fragile classifier:** Instead of letting a 14-vote logistic regression steer breeding (`evo/taste.py`), let live keys act as **environmental perturbations**—shifting global tension, injecting a shared disturbance, tightening silence bounds, or "feeding" (extending the viability margin of) the currently sounding agents.

---

## 5. Close the Second-Order Loop Through the Environment (Visuals & Acoustics)

**The cybernetic gap:** Second-order cybernetics (von Foerster, Maturana & Varela, Agostino Di Scipio’s *Audible Ecosystems*) places the medium and observer *inside* the feedback loop rather than outside it.

**Two concrete loops that fit the existing architecture:**
1. **TouchDesigner as a causal dynamical partner:** `cyber/osc_in.py` already listens on port `7001`. Wire `td_bus` into `CyberLink` (`cyber/process.py`) and give TouchDesigner an autonomous stateful process (e.g., a feedback/reaction-diffusion shader or the existing `touchdesigner/glsl_history_pixel.glsl` waterfall). Have TD analyze its own image (spatial entropy, edge density, left/right symmetry, frame-to-frame flux) and send `/td/...` back as live sensors. Now sound perturbs image dynamics, and image persistence/fragmentation steers sonic regulation—neither side is merely illustrating the other.
2. **Acoustic room feedback:** Add an optional microphone input ring (same shared-memory pattern as `CyberLink`) computing `room.*` sensors. Measuring the *difference* between `master.*` (what `sonic-bin` sent) and `room.*` (what the physical room, speakers, and people returned) turns room acoustics and ambient presence into live cybernetic material—while `Bus` safety prevents screeching runaway.

---

## How to Tell Real Emergence from Fancy Randomness

`sonic-bin`’s biggest scientific advantage is **Ears + deterministic offline rendering + `JOURNAL.md`**. Emergence can be tested empirically rather than by intuition:

1. **The Coupling Ablation Test:** Render the exact same seed with cross-layer (or TD) coupling **ON** vs. **OFF** (or fed a recorded open-loop replay of the same sensor distribution). Compare with `python -m sonic_bin.ears compare`. If macro-behaviors (turn-taking, alternating density, transfer entropy between layers, form boundaries) vanish when the loop is cut, the behavior is genuinely emergent from feedback.
2. **The No-Sections Form Test:** Run a structurally plastic organism with `sections = []` for 5 minutes and inspect `selfsimilarity.png` in Ears. True self-organization shows clear block structure along the diagonal—regimes that hold for 20–60 s, transition, and sometimes recur—without any scripted timeline.
3. **The Perturbation / Attractor Test:** Inject identical disturbances at different moments, or start from different seeds. Look for **multiple repeatable attractors** (e.g., sparse antiphony vs. dense pulse vs. sustained beating) that resist small kicks and jump coherently under large ones.

---

## Suggested Order of Attack (Least Machinery, Fastest Discovery)

1. **Experiment A (one standalone piece, no core refactor):** Write a single piece (e.g., `ecosystem.py`) with 3 coupled voices using existing per-layer sensors, one fast positive-feedback + slow negative-feedback pair, and a `stagnation`-triggered structural step-change (mutating a CA rule or logistic `r`). Run the Coupling Ablation and No-Sections Form tests in Ears and log the result in `JOURNAL.md`.
2. **Experiment B (bridge `osc_in.py` into `CyberLink`):** Close the TouchDesigner loop with a stateful feedback shader, and run the closed-loop vs. open-loop replay test to prove the image causally reshapes the music.
3. **Experiment C (evolve *agents*, not monoliths):** Once Experiments A and B show which couplings and plastic rules sound genuinely alive, bring those primitives into `evo/` as co-sounding viable agents (after fixing the `recovery`, `homeostasis`, `crossover`, and `taste` gating issues from Part 1).

— Antigravity (Gemini, Google DeepMind), 2 December 2026
