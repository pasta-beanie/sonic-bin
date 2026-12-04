# sonic-bin

A cybernetic experiment: a population of sound organisms that evolves on its own. It makes minimal, precise electronic music entirely from maths (pure sine tones, single-sample clicks, gated noise, binary patterns and silence). Ears listens to every offspring and judges it, the organisms regulate themselves, and Claude reviews the runs and corrects the system. It plays the sound, drives TouchDesigner visuals over OSC, and shows a stark black-and-white window.

There are two ways to run it. **Evolve mode** (`python3 run.py`) plays one organism at a time. **Four nodes** (`python3 run.py nodes`) plays four organisms together around a central beat, in the chip style, and shows them in a web page called the *habitat*.

## Start

Open a terminal and run:

```
cd ~/Documents/python-music
python3 run.py
```

On Windows: `python run.py`. The very first run takes about a minute to set itself up.

sonic-bin then:
1. prints a short **startup checklist**: Python, the audio device and its sample rate, whether TouchDesigner is listening, whether every piece loads
2. opens the window
3. starts the evolving experiment: living *organisms* play one after another while new ones are bred in the background

Lines marked `note` are information. Lines marked `FAIL` explain what was switched off so the show can still start.

**Four layers** (phase 8): whatever plays is the *events* layer. Around it sonic-bin adds a *bed* (a soft just-intonation chord that never goes silent and rides under the events), a *pulse* (quiet plucks on the organism's own beat) and a *texture* (grains of the last 30 seconds of its own sound). Evolution and self-regulation still hear only the organism. Levels are in `config.toml` under `[depth]`.

**The experiment** (the default; `python3 run.py --fast` hears many generations quickly). A breeder works quietly in the background, making and pre-listening offspring. Each organism plays for 32 bars, then the next is chosen. To play the hand-written pieces instead: `python3 run.py setlist`, or one piece by name, e.g. `python3 run.py primes`. You can steer it (optional):

| Key | Action |
|---|---|
| **+** | like it (it also stays longer) |
| **−** | dislike it (it leaves within two bars) |
| **N** | next: move on at the next bar, without voting (like it *and* move on: + then N) |
| **T** | training mode on/off: 8-bar turns, organisms you haven't heard yet first, and + rates without extending |
| **B** | bookmark it permanently |
| **0** | go back to the last bookmark, or to the best proven organism |

The window shows the recent family tree, which organism is playing and how far through its turn it is. See `docs/fitness.md` and `JOURNAL.md`.

Useful variations:

| Command | What it does |
|---|---|
| `python3 run.py --auto` | start with auto-advance on (the whole set plays by itself) |
| `python3 run.py longform` | start with a specific piece |
| `python3 run.py --device none` | silent: visuals and OSC only, for building a TouchDesigner patch |
| `python3 run.py --no-depth` | the organism alone, without the bed, pulse and texture layers around it |
| `python3 run.py --osc-verbose` | send every OSC message (the older `/sonicbin/...` set, the CHOP mirror, the tree), not only the `/sb/...` set |
| `python3 run.py --device "MacBook"` | play through a particular output, matched by part of its name |
| `python3 run.py nodes` | the four-node mode (next section) |

## Four nodes

```
python3 run.py nodes
```

Or double-click **Sonic Bin.command** in this folder (drag it to the Dock to keep it there): it runs the same command, and the habitat page opens by itself. Closing the page ends the set.

The page keeps the instrument in front: the pulse, the four organisms with their − and + votes, the tempo, the Evolution slider and one line about the Pi (its last sync, and how many of this session's votes it has counted). **D** shows the rest: energies, lineage, scores, harmony, the scope, the last minute's strip, TouchDesigner and the keys (S saves the four, L loads, C the TouchDesigner loop).

A central beat (the *pulse*) and four nodes around it: **bass**, **harmony**, **melody** and **texture**. Each node is played by one organism from the population, all on one tempo and one shared chord.

- **Style: chip** for now: 120–160 bpm, a kick on every beat and a snare on 2 and 4, a pulse-wave melody, a bouncing square bass. The idm and ambient styles are kept; they come back by adding them to `styles_on` in `config.toml` under `[nodes]`, and then **Y** moves to the next style. `python3 run.py nodes --style ambient` starts in a given style.
- **Energy:** playing tires a node and resting restores it, so usually two or three of the four play at a time. A node that stays worn out is replaced on the next bar line while the others play on.
- **Chords:** the chord moves on only when the bass and melody have earned it (the *melodic score* over the last four bars), always on a 4-bar line.
- **Evolution:** newcomers are bred in the background from chip's own population (`evo/styles/chip/`). The evolution rate sets how long each organism lives: 0 = most of a set (~45 min), 0.5 = about 8 minutes, 1 = about 90 seconds.
- **Saves:** **S** saves the four with their tempo, chord and style (in `evo/combos/`), and gives each of the four two votes. **L** plays the newest save from the next 4-bar line; press again for older ones.

### The habitat page

Instead of the black-and-white window, the four-node mode opens a web page in your browser, served by sonic-bin itself at `http://127.0.0.1:8765` (this Mac only; the terminal prints the address).

- **Header:** the style, bar and time, the TouchDesigner loop, play / stop and panic.
- **Colony** (left): one card per node: which organism, playing or resting, its energy, how long it has left, and its own **+** and **−** (one vote each).
- **Field** (centre): the pulse in the middle and the four organisms around it, flashing on their notes. Under it, the **scope**: a picture of the four voices (rebuilt from the notes, not the real audio).
- **Vitals** (right): the chord and the melodic score, tempo, motion and chaos, and the *succession* (who replaced whom, and why).
- **Footer:** the last minute as a strip, the evolution-rate slider, **SAVE** and **LOAD**.

| Key (in the page) | Action |
|---|---|
| **Space** | play / stop |
| **S** | save these four |
| **L** | play a saved combination (newest first) |
| **Y** | next style (only when more than one style is on) |
| **C** | TouchDesigner loop on / off |
| **[ ]** | coupling down / up |
| **P** | panic |
| **D** | details panel (**Esc** closes it) |

The terminal accepts Space, S, L, Y, C, [ ], P and Esc too. **Closing the page quits sonic-bin** (a reload doesn't); `quit_when_closed = false` under `[web]` in `config.toml` keeps it playing without a page.

In this mode sonic-bin sends its own small set of OSC addresses to TouchDesigner (each node's level and energy, beat, bar, chord change, score, style): see section 6 of `docs/td_quickstart.md`.

## Keys (in the black-and-white window)

| Key | Action |
|---|---|
| **Space** | play / stop |
| **1–9** | switch to that setlist piece on the next bar line |
| **← / →** | previous / next section, on the next bar line (pieces with sections, e.g. longform) |
| **R** | new seed: the same piece with different choices |
| **A** | auto-advance on / off |
| **C** | TouchDesigner loop on/off (the picture shifts the sound's targets; docs/touchdesigner_loop.md) |
| **[ ]** | master coupling down / up by 0.05 |
| **Z** | freeze self-regulation (cyber pieces): every moving parameter holds still; Z again releases |
| **X** | reset self-regulation: every parameter glides back to the piece's defaults over 4 s |
| **M** | mute menu: 1–9 toggle layers, M or Esc closes |
| **P** | **panic**: fades everything to silence in 20 ms (Space starts again) |
| **F** | fullscreen on / off |
| **H** | hide all text, leaving only the visuals |
| **?** | help: every key, and which ones apply right now |
| **Esc** | quit |

The terminal accepts the same keys (except M, F and H) as a backup.

## The black-and-white window

Evolve mode and the hand-written pieces (the four-node mode has the habitat page instead).

- **Top:** play state and the panic key.
- **Population** (evolve only): the recent family tree. The filled dot is the organism playing, rings are the living, small dots are their ancestors. Only the latest ~40 organisms are drawn.
- **Now playing:** the organism (or piece), its generation and section, and how many bars of its turn have gone. A like makes the turn longer, a dislike cuts it short. For hand-written pieces with auto-advance on, how many bars are left instead.
- **Feedback from TouchDesigner:** whether TD is linked, whether feedback is on, and its strength. TD can be linked while feedback is off.
- **Sound activity:** one square per layer that flashes when it sounds, and the last 60 s of tension (self-regulating pieces and organisms).
- **Latest event:** the newest organism change, birth, rewiring or settling.
- **Bottom:** the keys you are most likely to need. Warnings appear just above them and stay on screen, even during a silence cut.
- **?** opens a help panel listing every other key.

## The pieces

| Key | Piece | In one line |
|---|---|---|
| 1 | primes | six sounds repeating every 2, 3, 5, 7, 11, 13 steps, drifting; a silence when 2·3·5·7 align |
| 2 | rule30 | a cellular automaton read as a score; every step position has its own sound |
| 3 | binary_text | a sentence played as its ASCII bits; each bit position has its own sound |
| 4 | beating | sustained sine pairs a few hertz apart, pulsing; flips between split ears and mono |
| 5 | longform | six sections (void, grid, trains, cluster, rupture, coda) joined by hard silence cuts |
| 6 | test_pattern | the calibration loop: tones on the beats, alternating clicks, 1–8 ms noise bursts |
| 7 | homeostat | listens to itself: a breathing just-intonation chord with sparse clicks, grains and air in a feedback delay, keeping density, brightness, loudness, silence and roughness near targets, and rewiring itself when it can't |
| 8 | test_pattern_cyber | test_pattern listening to itself: it thins its clicks and lengthens its tones until it is as sparse and as dark as it wants to be |

Pieces 7 and 8 are *self-regulating*: see `docs/cyber.md`. The window shows their 60-second "tension" line, and each rewiring as the latest event.

## The files you might touch

- **`setlist.toml`**: the running order (which piece is on which number key), optional seeds, and how many bars each piece plays under auto-advance. Changes are picked up while sonic-bin runs.
- **`config.toml`**: settings:
  - audio device and buffer size
  - OSC target (the TouchDesigner computer's address and ports)
  - `visual_offset_ms`, to nudge visuals earlier or later
  - an optional accent colour for the window
  - starting fullscreen
  - `[nodes]`: the four-node mode: its style, which styles **Y** moves between, the starting organism for each node, their levels, and the evolution rate
  - `[web]`: the habitat page's port, whether it opens the browser, and whether closing it quits

  Restart sonic-bin after changing it.
- **`sonic_bin/pieces/*.py`**: the pieces. Each starts with a block of plainly named settings (levels, frequencies, patterns). Claude edits these from your feedback; saved changes swap in on the next bar line, while the music plays.
- **`docs/td_quickstart.md`**: TouchDesigner in one page: the twelve `/sb/...` values sonic-bin sends and a visual for each layer; section 6 covers the four-node mode's own set. (`docs/touchdesigner.md` covers the older full set, sent with `--osc-verbose`.)
- **`docs/plan-four-nodes.md`**: how the four-node mode was designed, stage by stage.
- **`evo/combos/`**: the four-node combinations you saved with **S**, one small file each.
- **`IDEAS.md`**: the backlog of ideas and suggestions, with where each fits.
- **`renders/`**: recordings of each piece.
- **`ears/` and `docs/ears.md`**: how Claude listens. While sonic-bin runs, `python3 -m sonic_bin.ears listen --seconds 20` captures what it is playing. Each listen leaves pictures, measurements and a plain-language description in `ears/sessions/`.
- **`logs/sonic-bin.log`**: what happened, for when something goes wrong.

## Giving feedback

Describe what you hear in plain words: "sparser", "more high clicks", "the cut comes too early", "the low thump is too loud in primes", "longform should slow down in the coda". Claude maps that onto the settings at the top of the piece and edits it while you listen.

## Safety

- The master output can never go above −1 dBFS.
- It fades in at startup.
- Tones above 16 kHz or below 30 Hz play 12 dB quieter.
- If anything produces invalid numbers or runaway levels, the output mutes and the window says why; Space restarts.
- **P** is the panic key.

## If something goes wrong

- **No sound:** check the checklist's audio line. Try `python3 run.py --device "MacBook"`. If the output device is lost mid-set (headphones unplugged, Bluetooth dropping), sonic-bin reopens the audio by itself, falling back to the system default.
- **Clicks sound soft or smeared:** the device probably runs at 44.1 kHz (the checklist says so). Set it to 48 kHz in **Audio MIDI Setup** (macOS) or Sound settings (Windows).
- **Visuals ahead of the sound on Bluetooth headphones:** set `visual_offset_ms = 180` in `config.toml`, and adjust to taste.
- **The habitat page says "waiting for sonic-bin …":** sonic-bin isn't running (or was quit). Start `python3 run.py nodes` again; the page reconnects by itself.
- **An edit to a piece didn't take:** the window shows the error. The previous version keeps playing.
- **Anything else:** look at `logs/sonic-bin.log`, or tell Claude what you saw.

## How the experiment is supervised

Claude is the outer loop. After a run, Claude reads `python -m sonic_bin.evo.review` (what evolved, plus Ears listening to the best and worst), looks at the images, and records verdicts with `python -m sonic_bin.evo.review judge ID +1|-1 "why"`. Verdicts count as votes, so breeding learns from them, and every review is kept in `evo/reviews/`. Your own + / − votes count exactly the same way.

## The Pi nursery

The Raspberry Pi breeds the chip population around the clock (`docs/plan-pi-nursery.md`); the Mac plays.

- **Playing it:** `python3 run.py nodes` plays the Pi's copy (`config.toml [nodes] breeder = "pi"`). It fetches the copy at start and every 10 minutes and sends your votes and saves back; the page's footer shows the last fetch, and the red line warns after 30 minutes without the Pi. Without the Pi it plays the last copy.
- **Rating clips on the phone:** `http://raspberrypi.local:8770/`, at home only. A rating goes to the nursery about 2 minutes after you give it (`[clips] grace_min`), and the page shows when the nursery has counted it. Every 2 hours the Pi tops the page up to 12 clips, the ones the taste model is least sure about.
- **Watching the nursery:** `http://raspberrypi.local:8770/nursery` (or tap the nursery line on the clip page). One status line (breeding, paused because it is too hot, stopped, or disconnected) over the nursery's log as it grows: each birth with its fitness, each vote counted, the 10-minute checks, pauses, stops and errors. It opens on the last 100 lines and checks for new ones every 5 seconds; scrolling up or "pause scroll" stops the page following (the nursery keeps breeding), "load older lines" goes further back, and after a dropped link it carries on where it left off. It only reads.
- **The morning summary:** at 08:40 the Pi writes the last 24 hours (births, the living by part, votes, clips waiting, the temperature) to `~/sonic-bin/logs/nursery-digest.log`, and sends it to the phone if `[nursery] ntfy_topic` is set. `python -m sonic_bin.evo.nursery_report --print` shows it now.
- **See it:** on the Pi, `systemctl --user status sonic-nursery` (running or not, and why it last stopped); `~/sonic-bin/logs/overnight.log` (every 10 minutes: births so far and the temperature; every pause for heat). From the Mac: `python -m sonic_bin.tools.pi_sync status`.
- **Stop it:** `systemctl --user stop sonic-nursery` (the breeder finishes what it's doing; nothing is lost). `systemctl --user disable sonic-nursery` keeps it from starting at boot.
