# sonic-bin

A cybernetic experiment: a population of sound organisms that evolves on its own. Four of them play together around a central beat, in a style (chip or ambient), and a web page called the *habitat* shows them. A Raspberry Pi breeds new organisms around the clock; Ears listens to every offspring and judges it, your votes teach a taste model, and Claude reviews the runs and corrects the system. It plays the sound and drives TouchDesigner visuals over OSC.

## Start

Double-click **Sonic Bin.command** in this folder (drag it to the Dock to keep it there), or open a terminal and run:

```
cd ~/Documents/python-music
python3 run.py
```

(`python3 run.py nodes` does the same.) The very first run takes about a minute to set itself up. sonic-bin then prints a short **startup checklist** (Python, the audio device, whether TouchDesigner is listening, whether the four nodes load), opens the habitat page in your browser and starts playing. Lines marked `note` are information; lines marked `FAIL` explain what was switched off so the music can still start. Closing the page ends the set.

A central beat (the *pulse*) and four nodes around it: **bass**, **harmony**, **melody** and **texture**. Each node is played by one organism from the population, all on one tempo and one shared chord, with a room and an echo around them.

- **Styles:** **chip** (120–160 bpm, a kick on every beat and a snare on 2 and 4, a pulse-wave melody, a bouncing square bass) and **ambient** (soft pads and bells, open chords, a slow swell, a big room). **Y** moves between the styles listed in `styles_on` in `config.toml` under `[nodes]`; `python3 run.py --style ambient` starts in a given one. idm is kept but off.
- **Energy:** playing tires a node and resting restores it, so usually two or three of the four play at a time. A node that stays worn out is replaced on the next bar line while the others play on.
- **Chords:** the chord moves on only when the bass and melody have earned it (the *melodic score* over the last four bars), always on a 4-bar line.
- **Evolution:** newcomers come from the style's own population (chip's is bred on the Pi, see below). The evolution rate sets how long each organism lives: 0 = most of a set (~45 min), 0.5 = about 8 minutes, 1 = about 90 seconds.
- **Saves:** **S** saves the four with their tempo, chord and style (in `evo/combos/`), and gives each of the four two votes. **L** plays the newest save from the next 4-bar line; press again for older ones.

Useful variations:

| Command | What it does |
|---|---|
| `python3 run.py --style ambient` | start in another style |
| `python3 run.py --device none` | silent: visuals and OSC only, for building a TouchDesigner patch |
| `python3 run.py --device "MacBook"` | play through a particular output, matched by part of its name |
| `python3 run.py --no-gui` | no page: terminal keys only |
| `python3 run.py --osc-verbose` | send every OSC message (the older `/sonicbin/...` set and the CHOP mirror), not only the `/sb/...` set |

### The habitat page

sonic-bin serves it itself at `http://127.0.0.1:8765` (this Mac only; the terminal prints the address).

The page keeps the instrument in front: the pulse, the four organisms with their − and + votes, the tempo, the Evolution slider and one line about the Pi (its last sync, and how many of this session's votes it has counted). **D** shows the rest: energies, lineage, scores, harmony, the scope, the last minute's strip and TouchDesigner.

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

sonic-bin sends TouchDesigner a small set of OSC addresses (each node's level and energy, beat, bar, chord change, score, style): see `docs/td_quickstart.md`. With the TouchDesigner loop on (**C**), the picture's motion makes the four busier or calmer.

## The files you might touch

- **`config.toml`**: settings (restart sonic-bin after changing it):
  - audio device and buffer size
  - OSC target (the TouchDesigner computer's address and ports), and `visual_offset_ms` to nudge visuals earlier or later
  - `[nodes]`: the style, which styles **Y** moves between, the starting organism for each node, their levels, and the evolution rate
  - `[depth]`: the room and the echo (each style can set its own in `sonic_bin/styles/`)
  - `[web]`: the habitat page's port, whether it opens the browser, and whether closing it quits
- **`sonic_bin/styles/`**: one file per style (palette, harmony, rhythm, arc, space).
- **`docs/td_quickstart.md`**: TouchDesigner in one page.
- **`docs/plan-four-nodes.md`** and **`docs/plan-pi-nursery.md`**: how the four nodes and the Pi nursery were designed.
- **`evo/combos/`**: the combinations you saved with **S**, one small file each.
- **`IDEAS.md`**: the backlog of ideas and suggestions, with where each fits.
- **`ears/` and `docs/ears.md`**: how Claude listens. While sonic-bin runs, `python3 -m sonic_bin.ears listen --seconds 20` captures what it is playing. Each listen leaves pictures, measurements and a plain-language description in `ears/sessions/`.
- **`logs/sonic-bin.log`**: what happened, for when something goes wrong.

(Until 5 December 2026 sonic-bin also had *evolve mode*, one organism at a time with a bed, pulse and texture around it, a black-and-white window and eight hand-written pieces. It was retired to keep one instrument; git tag `before-retire-evolve` has it.)

## Giving feedback

Describe what you hear in plain words: "sparser", "the snare is too loud", "ambient should swell more slowly", "the bass jumps too much". Vote with + and − on the page or rate clips on the phone; Claude maps the rest onto the styles and settings.

## Safety

- The master output can never go above −1 dBFS.
- It fades in at startup.
- Tones above 16 kHz or below 30 Hz play 12 dB quieter.
- If anything produces invalid numbers or runaway levels, the output mutes and the page says why; Space restarts.
- **P** is the panic key.

## If something goes wrong

- **No sound:** check the checklist's audio line. Try `python3 run.py --device "MacBook"`. If the output device is lost mid-set (headphones unplugged, Bluetooth dropping), sonic-bin reopens the audio by itself, falling back to the system default.
- **Clicks sound soft or smeared:** the device probably runs at 44.1 kHz (the checklist says so). Set it to 48 kHz in **Audio MIDI Setup** (macOS) or Sound settings (Windows).
- **Visuals ahead of the sound on Bluetooth headphones:** set `visual_offset_ms = 180` in `config.toml`, and adjust to taste.
- **The habitat page says "waiting for sonic-bin …":** sonic-bin isn't running (or was quit). Start it again; the page reconnects by itself.
- **Anything else:** look at `logs/sonic-bin.log`, or tell Claude what you saw.

## How the experiment is supervised

Claude is the outer loop. After a run, Claude reads `python -m sonic_bin.evo.review` (what evolved, plus Ears listening to the best and worst), looks at the images, and records verdicts with `python -m sonic_bin.evo.review judge ID +1|-1 "why"`. Verdicts count as votes, so breeding learns from them, and every review is kept in `evo/reviews/`. Your own + / − votes count exactly the same way.

## The Pi nursery

The Raspberry Pi breeds the chip population around the clock (`docs/plan-pi-nursery.md`); the Mac plays.

- **Playing it:** `python3 run.py` plays the Pi's copy (`config.toml [nodes] breeder = "pi"`). It fetches the copy at start and every 10 minutes and sends your votes and saves back; the page's footer shows the last fetch, and the red line warns after 30 minutes without the Pi. Without the Pi it plays the last copy.
- **Rating clips on the phone:** `http://raspberrypi.local:8770/`, at home only. A rating goes to the nursery about 2 minutes after you give it (`[clips] grace_min`), and the page shows when the nursery has counted it. Every 2 hours the Pi tops the page up to 12 clips, the ones the taste model is least sure about.
- **Watching the nursery:** `http://raspberrypi.local:8770/nursery` (or tap the nursery line on the clip page). One status line (breeding, paused because it is too hot, stopped, or disconnected) over the nursery's log as it grows: each birth with its fitness, each vote counted, the 10-minute checks, pauses, stops and errors. It opens on the last 100 lines and checks for new ones every 5 seconds; scrolling up or "pause scroll" stops the page following (the nursery keeps breeding), "load older lines" goes further back, and after a dropped link it carries on where it left off. It only reads.
- **The morning summary:** at 08:40 the Pi writes the last 24 hours (births, the living by part, votes, clips waiting, the temperature) to `~/sonic-bin/logs/nursery-digest.log`, and sends it to the phone if `[nursery] ntfy_topic` is set. `python -m sonic_bin.evo.nursery_report --print` shows it now.
- **See it:** on the Pi, `systemctl --user status sonic-nursery` (running or not, and why it last stopped); `~/sonic-bin/logs/overnight.log` (every 10 minutes: births so far and the temperature; every pause for heat). From the Mac: `python -m sonic_bin.tools.pi_sync status`.
- **Stop it:** `systemctl --user stop sonic-nursery` (the breeder finishes what it's doing; nothing is lost). `systemctl --user disable sonic-nursery` keeps it from starting at boot.
