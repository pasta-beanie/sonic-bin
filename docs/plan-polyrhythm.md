# Plan: polyrhythm mode, pendulums and orbits (future, 5 December 2026)

Not built yet. This is the design to start from when it comes up; nothing here changes the four nodes, the ambient focus or the Pi nursery.

## The idea

A second instrument next to the four nodes: `python3 run.py polyrhythm` (optionally `--preset <name>`). A row of pendulums, or a set of orbits, is released together. Each one swings at its own slightly different rate, so they drift out of step into ripples, part-alignments and dense polyrhythms, then fall back into exact unison at the end of a master cycle. Every crossing is a note.

Two references:
1. **The 16-pendulum wave** (https://youtu.be/LtCRQUcw9TQ). Sixteen pendulums of graded lengths, each completing `base + i * step` swings in one cycle (for example 32 to 47 swings in 64 s). Unison, then travelling waves, then halves, thirds and quarters (at `T/2`, `T/3`, `T/4`), then apparent chaos, then unison again at `T`.
2. **Space Pendulum, Lucid Rhythms** (https://youtu.be/JhUcHtbDOWE). Long-form and ambient: slow outer orbits play deep warm tones, fast inner orbits play small high chimes and plucks, all inside a consonant scale, over a big room, a stereo echo and a soft bed.

Design (locked in for v1):
1. **Standalone mode.** Its own piece and its own launch. It reuses the engine as it is: `Engine`, `PieceInstance`, `Context`, `Depth`, the safety limiter, `EventPump` (OSC), `WebBridge` and Ears' offline renders. Nodes mode and the Pi nursery are untouched.
2. **The look: concentric orbits** (the Space Pendulum look) in the habitat page, `sonic_bin/web/habitat.html`, at 60 frames a second. Glowing bobs travel along concentric arcs with fading trails. They flash and ripple when they cross the trigger line, in time with the sound. A coherence meter shows how aligned the orbits are, with a countdown to the next unison.
3. **Presets and live controls, no evolution.** Presets, sliders in the page and defaults in `config.toml [polyrhythm]`. Nothing in `evo/` and nothing on the Pi. Breeding pendulum settings is a possible v2 (see "Afterwards").

## Rules for every block

- Each block ends with the test suite passing (apart from the known failures) and one commit, with the usual attribution.
- Use Ears for every claim about the sound. Numbers in the report, not adjectives.
- **Nodes mode must not change.** Every block re-runs the nodes and style-regression tests, and nothing under `sonic_bin/nodes/`, `sonic_bin/styles/` or `sonic_bin/evo/` is edited (it is read from, never written to).
- **Taste calls:** a sensible default, put in `config.toml [polyrhythm]` or the preset, and logged in `IDEAS.md` as `open (taste)`.
- Delete nothing in `evo/`, `td/`, `renders/` or `collab-notes/`.

## Sessions (each one ends with something that works)

| Session | Blocks | You end with |
|---|---|---|
| 1 (about 2 h) | 1, 2 | the timing engine proven exact, and a first render you can hear |
| 2 (about 1.5 h) | 3 | `python3 run.py polyrhythm --preset <name>` playing live, three presets |
| 3 (about 2 h) | 4 | the orbits in the page, with sliders, R and Y |
| 4 (about 1.5 h) | 5, 6 | TouchDesigner receiving the orbits, and an Ears report on each preset |

---

## How the timing works (one mechanism)

Every orbit `i` makes a whole number of trips `n_i` in one cycle of `cycle_s` seconds. That single rule covers both reference videos, and it is what makes the unison exact.

- **Two phase laws, one formula.** The period of orbit `i` is `cycle_s / n_i`. The laws differ only in how the `n_i` are chosen:
  - `wave`: `n_i = base + i * step` (the pendulum wave: 32, 33 ... 47 in 64 s). Clean travelling waves and clear `T/2`, `T/3`, `T/4` part-alignments.
  - `orbital`: small, widely spaced counts over a long cycle (96 to 180 s): harmonic (`n_i = base + i` with a small base, for example 6 to 17) or coprime (a list of primes). Slower, more meditative drift that seldom lines up before the full cycle. Because the counts are still whole numbers, the full unison at `cycle_s` is still exact.
- **Outer is slow, inner is fast.** Orbits are sorted by `n_i`. The lowest count is the outermost ring and the lowest note.
- **Where a note sounds (trigger geometry).** Each orbit sounds `h` times per trip, at phases `k / h`:
  - `center`, single (`h = 1`): one note per trip, as an orbit crossing a fixed line.
  - `center`, double (`h = 2`): a pendulum crossing the bottom of its swing, both ways.
  - `endpoints` (`h = 2`): a note at each end of the swing, panned left on the left end and right on the right.

  All orbits are released *on* the trigger line, so `t = 0` and every `cycle_s` are full unison strikes in every geometry. With `h = 2`, `T/2` is also a full unison (on alternating sides for odd `n_i`). This is a design choice: a pendulum released from the side (as in the video) and triggered at the centre would never strike all together, only in close clusters.
- **Exact in samples, forever.** Let `C = round(cycle_s * sr)` be the cycle in samples (64 s at 44.1 kHz is exactly 2 822 400). Hit `k` of orbit `i` lands at sample `origin + (k * C) // (h * n_i)`, computed with Python integers. At `k = h * n_i * m` that is exactly `origin + m * C`, so every orbit lands on the same sample at every unison, after one cycle or after a thousand. No floating-point time is ever accumulated.
- **On each tick.** The piece's `step(p)` takes the window `[p.now, p.now + step_samples)`, finds for each orbit the `k` whose sample falls inside it (a ceiling division, no loop over past hits), and schedules each note with `delay = sample - p.now`. Same code live and offline, so a render is the live sound.
- **Headroom at unison.** `N` notes at once must ring, not slam the -1 dBFS limiter. Each hit gets `amp = level / sqrt(N)`, and a gentle bloom (+1 to +2 dB) when the coherence `R` is high, so unison sounds like an event without clipping. Ears checks the limiter's gain reduction at the unison strikes (block 2).
- **Code:** `sonic_bin/polyrhythm/engine.py` (the pure solver: counts, hit samples, phases, coherence, next-unison countdown; no audio) and `sonic_bin/pieces/polyrhythm.py` (the playable piece that asks the solver and plays notes).

## The sound

- **Harmony.** Reuse the `Soundscape` idea from `sonic_bin/evo/organism.py` (root, mode, chord degree, `COLOURS` such as `sus2`, `add9`, `ninth`). Pentatonic scales live in `sonic_bin/polyrhythm/`, *not* in `evo/genome.py`'s `MODES`: adding a mode there would change what ambient organisms can mutate into.
- **Pitch ladder.** Orbits map, slow to fast, onto the tones of a pentatonic scale or the current extended chord, over 2 to 3 octaves. Every note is a chord or pentatonic tone, so even the densest cluster doesn't clash.
- **Chords locked to the cycle (optional).** At each full unison (or each `T/2`) the chord can move on by voice-leading: each orbit moves to the nearest tone of the next chord. The change lands on the strike.
- **Voices.** `Pluck` and `Bell` from `sonic_bin/dsp/pad.py`, as they are. New: a light `Mallet` voice in `pad.py`, additive, a few partials at marimba or vibraphone ratios (1, 3.9, 9.2 for wood; 1, 4, 10 for metal) with fast-decaying upper partials. The timbre blend picks, per orbit, between mallet, pluck and bell (low orbits lean pluck, high orbits bell, by default).
- **Stereo.** Orbits are spread across the stereo field (outer to inner, alternating sides, or a fan), so a phase wave visibly sweeps left to right in the sound too. All of it goes through `Depth` (`sonic_bin/engine/depth.py`), with each preset setting its room.
- **The bed (optional).** A soft `Drone` and `Wash` on the same root and mode, following the cycle-locked chords. `off`, `soft` or `full`.

## Presets

In `sonic_bin/polyrhythm/presets.py`, each one block of settings (any part changeable in `config.toml [polyrhythm.presets.<name>]`):

| Preset | Orbits | Cycle | Law and counts | Voices | Bed | Room |
|---|---|---|---|---|---|---|
| `space_pendulum` | 12 | 128 s | `orbital`, slow counts | low plucks, high bells | soft drone and pad | deep, 12 s, asymmetric echo |
| `pendulum_wave` | 16 | 64 s | `wave`, 32 to 47 swings | crisp mallet and pluck ladder | off or minimal | tight, 3.5 s |
| `minimal_phase` | 8 | 32 s | `wave`, tight whole-number ratios | mallet | subtle drone | dotted echo |

(`space_pendulum` is the default; a fourth preset can come from listening.)

## The page and the controls

The habitat page draws the orbits when sonic-bin runs in polyrhythm mode (the status it receives says which mode). The nodes view is unchanged.

- **Centre:** the concentric orbits, outermost slowest. A trigger line from the centre. Bobs glow, leave fading trails, and flash and send a ripple on each hit, timed to the sound (the same latency compensation as the nodes page).
- **Top:** preset, chord, cycle position, the coherence `R = |mean(exp(i * phase))|` as a meter, and a countdown to the next unison.
- **Controls:** a preset selector (and `Y` to cycle presets), sliders for **orbits (N)**, **cycle length (s)**, **timbre blend** (mallet, pluck, bell), **bed** (off to full) and **room / wet**, and **R** to re-release.
- **How a change reaches the sound.** The page posts to `WebBridge`, which hands the command to `Session.handle` like every other key. The piece picks it up at its next tick:
  - Timbre, bed and room apply at once with short ramps (no clicks).
  - Orbits and cycle length change the periods, so they apply as a **re-release**: the current notes ring out, a short gather (about 1 s), then every orbit starts again together from the trigger line with a unison strike. **R** does just that with the same settings. No phase is bent mid-swing, so the timing stays exact.

## TouchDesigner (OSC)

Added to `EventPump` (`sonic_bin/osc/sender.py`), latency-compensated like the existing `/sb/...` messages, continuous streams at 30 Hz or less:

| Address | Arguments | When |
|---|---|---|
| `/sb/poly/hit` | index, hz, velocity, pan | every note, at the moment it's heard |
| `/sb/poly/phase` | `a_0 ... a_{N-1}` (each orbit's angle, -1 to 1) | 30 Hz |
| `/sb/poly/coherence` | 0 to 1 (`R`) | 30 Hz |
| `/sb/poly/align` | 1 | each full unison and each chord change |

The picture's feedback (`C`, `/td/motion`) is allowed to move the *sound*, never the *timing*: brightness, echo feedback or the timbre blend, slowly and within limits. Orbits, counts and cycle are never touched by the picture, so the phase math stays exact. The contract goes into `docs/td_quickstart.md` as its own section.

---

## Block 1 (code in the repo): the timing engine

`sonic_bin/polyrhythm/engine.py`, pure Python and numpy, no audio.

- Counts for both laws, hit samples by integer arithmetic, hits inside a window, each orbit's phase at any sample, coherence `R`, samples to the next unison, and re-release (a new origin).
- Tests: every orbit lands on exactly `origin + m * C` at `m = 1, 2, 1000` (in all three geometries, at 44.1 and 48 kHz). Hits found window by window equal the hits computed all at once, for windows of any size (no hit dropped or doubled at a window edge). `R` is 1 at unison and low in the middle of a `wave` cycle. With `h = 2`, `T/2` is also a unison.

Done when: the timing is proven exact by tests, without a sound.

## Block 2 (code in the repo): the piece and the sound

`sonic_bin/pieces/polyrhythm.py`, the `Mallet` voice, the pentatonic ladder, the chords on the cycle, the bed and the headroom rule.

- Tests: a 16-orbit unison strike, rendered offline with `Depth`, peaks below the ceiling with the limiter taking at most about 1 dB. The `Mallet` voice is silent at its end (no click). A two-cycle render has its loudest onsets at `0`, `T` and `2T`.
- Ears: render `pendulum_wave` for two cycles. Report LUFS, peak, onsets a second over the cycle, spectral centroid, and how the onset density rises and falls (it should peak in the middle of the cycle and collapse into the unisons).

Done when: you have heard a two-cycle render and Ears agrees on where the unisons fall.

## Block 3 (code in the repo): presets and launch

`sonic_bin/polyrhythm/presets.py`, `config.toml [polyrhythm]`, `python3 run.py polyrhythm [--preset <name>]` through `sonic_bin/app.py`.

- `Session` loads the polyrhythm piece in place of the nodes piece. Nodes-only parts (the nodes' evolution, combos, styles) stay off in this mode.
- Tests: each preset builds and renders 30 s without errors. Running `nodes` after this block gives exactly the same output as before (the style-regression test).

Done when: `python3 run.py polyrhythm --preset space_pendulum` plays live, and Y moves to the next preset at the next unison.

## Block 4 (code in the repo): the page

The orbits view in `sonic_bin/web/habitat.html`, the status fields it needs, the sliders and keys, and the commands through `WebBridge` and `Session.handle`.

- Measure as before: the cost of one redraw, and sonic-bin's CPU with and without the page open. Reduced motion in macOS keeps the flashes and drops the trails and ripples.
- Tests: each command changes the piece's settings. A slider move during a cycle causes no click (offline render around the change). The nodes page still draws its own view.

Done when: you can play with the sliders and R, and the flashes land with the sound.

## Block 5 (code in the repo): TouchDesigner

The `/sb/poly/...` messages, the motion feedback mapping, and the quickstart section.

- Tests: the messages arrive on time (as the existing OSC timing test), the streams stay at 30 Hz or less, and with the picture pushing hard the hit samples are identical to a run without it.

Done when: TouchDesigner's OSC In shows the hits and phases in time with the sound.

## Block 6: listening and Ears

Render each preset for two full cycles (or 5 minutes, whichever is longer). Ears report on each one: LUFS, peak, how much the limiter worked at the unisons, centroid and the high band, onsets a second across the cycle, and whether the motif report sees the cycle repeat. Then you listen.

Done when: each preset has your verdict, and the defaults in `config.toml` reflect it.

## Afterwards

- **Evolution (v2).** The pendulum settings (law, counts, cycle, scale, voices, room) are a small genome. They could be bred like the ambient organisms, with their own population and your votes. Not in v1.
- **Clips.** A 60 s clip of one `pendulum_wave` cycle may suit Instagram (see the ambient focus).

## Taste questions for you

1. Is `space_pendulum` the right default, or should the crisper `pendulum_wave` come first?
2. Should the chord move at every unison, every second unison, or only by hand?
3. Do you want endpoint hits panned left and right (a ping-pong), or every orbit at its own fixed place?
4. Should the page's sliders save to `config.toml`, or reset to the preset every launch?
