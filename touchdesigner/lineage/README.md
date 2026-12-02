# Lineage

A TouchDesigner patch that shows sonic-bin's evolution and the organism playing right now in one 1920×1080 frame. Everything on screen comes from data sonic-bin really produces.

Load `lineage.tox` into any project. Its output is `out_lineage`.

## Using it

1. Start sonic-bin (`python3 run.py`). It sends everything to port 7000.
2. On the `lineage` component, set **Source** to **Live OSC**. The live strips start at once. The whole population arrives within 30 seconds (sonic-bin resends it every 30 s), and changes arrive as they happen.

Without sonic-bin running:

- **Test file** shows a saved snapshot (`test_lineage.tsv`).
- **Simulated** replays that snapshot in birth order. The data strips stay empty, because there's no music.

Refresh the snapshot with `python -m sonic_bin.evo.tree touchdesigner/lineage/test_lineage.tsv`. All sources feed the same calls, so switching Source never changes how things are drawn.

## What you see

### Top: the sound space (3D)

**Where an organism sits and how it looks**, from the six traits measured from its sound:

| What you see | What it shows |
|---|---|
| left–right position | brightness |
| height | register |
| depth | density |
| size | fitness |
| shade | tempo and regularity together |
| lightness | loudness |

**What happens to organisms:**

- **Lines:** each one joins a child to its parent. A faint thread goes to a second parent after a crossover.
- **The 16 living organisms** are bright. The lineages leading to them are half bright, and the rest of history is dim.
- **A birth:** the child shoots out of its parent along its mutation, glowing in the accent colour, then settles at its own sound.
- **A rejection:** a child that fails its pre-listen shoots out, flashes, then collapses back into its parent.
- **The playing organism** is a white star. A red tether joins it to a live point that shows where it sounds right now compared with its targets:
  - left–right: brightness
  - up–down: loudness
  - in–out: density

  Where no target is set, the live point is measured against its own recent average instead.
- **Tension** makes the live point shake. Every hit flashes it.
- **A rewire** (one of the controller's regulators replaced at random) jolts the live point and flashes the frame of the space.
- **Votes:**
  - **+** lights the organism and its ancestry.
  - **−** dims it and its descendants.
- **The camera** orbits the population and leans toward the star.

### Bottom: the data strips

About 13 seconds of history, scrolling left. Live values are on the right.

| Row | What it shows |
|---|---|
| HITS L0–7 | every hit of each layer, brighter = harder |
| loudness … novelty | the five whole-mix sensors; the red dotted line is the sensor's target, when it has one |
| tension | how far the organism is from all its targets (white → red) |
| last two rows | two of the parameters the controller is moving, in their own units |

**Full-height marks:**

| Mark | Meaning |
|---|---|
| red | a rewire |
| dim grey | settling back into its band |
| white | a new organism starts playing |

**Short ticks:**

| Tick | Meaning |
|---|---|
| red, along the top | a birth |
| white or red, along the bottom | a + or − vote |

### Text

- **Top left:** who is playing (generation, fitness, bpm), tension, rewires, and the population counts.
- **Top right:** the last six births and their biggest trait changes. The newest and the rejected ones are in red.
- **Bottom left:** the legend.

## Controls (custom parameters on the component)

| Parameter | What it does |
|---|---|
| Source | Test file / Simulated / Live OSC |
| Test File, Reload | Snapshot file; restart from the current source |
| OSC Port (live) | 7000. The listener is shared, so other OSC In DATs can use the port too |
| Palette | Signal (white with red accent), Mono, Ice |
| Space Size, Thickness | Size of the space; size of points and lines |
| Node Cap | Most organisms shown (512). Above it, dead ones retract and fade, rejected first, then the oldest |
| History Dim | How faint retired organisms are |
| Live Motion | How far the live point swings |
| Replay Rate (sim) | Births per second in the simulated replay |
| Grow Time, Ease | How long a birth takes; how quickly things glide |
| Zoom, Orbit Speed | Camera distance (0.6 = close on the population); orbit speed in degrees per second |
| Trails, Glow | Light feedback trails; bloom strength |

## OSC messages (port 7000)

The family tree is sent by `sonic_bin/evo/tree.py`, switched with `tree` / `tree_resend_s` under `[osc]` in `config.toml`:

| Address | Arguments |
|---|---|
| `/sonicbin/tree/birth` | id, parent, parent2, generation, fitness, register, tempo, brightness, density, regularity, loudness, status |
| `/sonicbin/tree/death` | id, status (`archived` or `rejected`) |
| `/sonicbin/tree/fitness` | id, fitness |
| `/sonicbin/tree/vote` | id, +1 / −1 |
| `/sonicbin/tree/playing` | id |
| `/sonicbin/tree/count` | n (start of each full resend) |

The patch also uses sonic-bin's existing live messages: `/sonicbin/sensor`, `/sonicbin/target`, `/sonicbin/effector`, `/sonicbin/state`, `/sonicbin/onset`, `/sonicbin/stepchange`, `/sonicbin/settle`, `/sonicbin/piece` and `/sonicbin/evo`. See `docs/touchdesigner.md`.

## Inside

- **`LineageExt`** (file-synced to `LineageExt.py`) holds all the state and draws everything.
- **Debug table:** `lineage_nodes` mirrors the population, refreshed at most once a second.
- **3D view:**
  - `script_branches` and `script_tips` feed instanced lines and points (`geo_branches`, `geo_tips`), so there is one draw each.
  - `render_main` → `comp_trail` (trails) → `bloom_glow` → `comp_hud` (adds the text from `script_hud`).
- **Data strips:** `script_strip` draws them as a pixel image with a built-in 5×7 font, shown at 2×.
- **Output:** `layout_out` stacks the view over the strips → `out_lineage`.
- **Every frame:** `execute_lineage` advances the animation.
