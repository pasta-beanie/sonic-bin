# sonic-bin

A cybernetic experiment: a population of sound organisms that evolves on its own. Four of them play together as one generative ambient soundscape (a drone, a pad, a texture and sparse accents, in a shared room and slow weather), and a web page called the *habitat* shows them. A Raspberry Pi breeds new organisms around the clock; Ears listens to every offspring and judges it, your votes teach a taste model, and Claude reviews the runs and corrects the system. It plays the sound and drives TouchDesigner visuals over OSC.

## Start

Double-click **Sonic Bin.command** in this folder (drag it to the Dock to keep it there), or open a terminal and run:

```
cd ~/Documents/claude/sound/python-music
python3 run.py
```

(`python3 run.py nodes` does the same.) The very first run takes about a minute to set itself up. sonic-bin then prints a short **startup checklist** (Python, the audio device, whether TouchDesigner is listening, whether the four nodes load), opens the habitat page in your browser and starts playing. Lines marked `note` are information; lines marked `FAIL` explain what was switched off so the music can still start. Closing the page ends the set.

Four components, each played by one organism from the population, all in one key and one slowly drifting chord, inside one room:

- **Drone:** the low foundation, a held tone on the key's root (and its fifth), drifting very slowly.
- **Pad:** the evolving pad: soft chords that swell and breathe, voice-led from chord to chord.
- **Texture:** granular clouds (reversed or not, shimmering) and, in some worlds, a field recording (forest, rain).
- **Accents:** sparse foreground notes (bells, plucks, swells) that ring out into the echo and the room.

- **Worlds:** **ambient** (warm and wide, a 9 s room), **deep space** (vast and slow, lydian, a 14 s room, long echoes), **organic rain** (close and earthy, a forest bed, a warm 6 s room) and **dark void** (low and heavy, aeolian, a dark pad, deep slow swells). Each opens with the drone and the texture, then the pad, then the accents. **Y** moves to the next world on the next bar line (`styles_on` in `config.toml` under `[nodes]`); `python3 run.py --style dark_void` starts in a given one.
- **Weather:** every component swells slowly (minutes, not seconds), each a little after the other, so the whole breathes. There is no beat: the clock (one step a second, a bar of 4 s) only decides when things change.
- **Chords:** the chord moves every 25–90 s (the world's range); tones that the chords share hold, the rest crossfade. A new drone brings its own key, and everything follows it.
- **Evolution:** newcomers come from the population, which the Pi breeds (see below). The evolution rate sets how long each organism lives: 0 = most of a set (~45 min), 0.5 = about 8 minutes, 1 = about 90 seconds.
- **Saves:** **S** saves the four with their world and chord (in `evo/combos/<world>/`), and gives each of the four two votes. **L** plays the newest save from the next bar line; press again for older ones.

Useful variations:

| Command | What it does |
|---|---|
| `python3 run.py --style deep_space` | start in another world |
| `python3 run.py --device none` | silent: visuals and OSC only, for building a TouchDesigner patch |
| `python3 run.py --device "MacBook"` | play through a particular output, matched by part of its name |
| `python3 run.py --no-gui` | no page: terminal keys only |
| `python3 run.py --osc-verbose` | send every OSC message (the older `/sonicbin/...` set and the CHOP mirror), not only the `/sb/...` set |

### The habitat page

sonic-bin serves it itself at `http://127.0.0.1:8765` (this Mac only; the terminal prints the address). Since 5 Dec the default is the **ambient player** (`sonic_bin/web/ambient.html`); the older page is still at `http://127.0.0.1:8765/classic` as a fallback. Both speak the same protocol and either one closing quits sonic-bin.

The ambient player keeps the instrument in front: the harmonic core in the middle (the chord written under it) and the four around it: the drone below (wide and slow), the pad left (a soft shifting shape), the texture right (a cloud of grains), the accents above (a small clear point that rings when it plays). Each has its own **−** and **+** (one vote each).

- **Header:** the Pi line (its last sync, and how many of this session's votes it has counted) and **More**.
- **Player bar:** the world (and the next one, after **Y**), chord, bar and time; save, play / stop, next world; the **Change** slider (how long each organism lives; greyed out with no breeder), **volume** and **Silence**.
- **More (D):** each component's level, swell, age and lineage; the weather (chord, room, echo, the TouchDesigner picture); evolution and recent arrivals; the TouchDesigner loop and coupling; the last minute's notes and a sketch of the four together; the connection.
- **Volume** is a master gain before the limiter and the −1 dBFS ceiling: it can only turn sonic-bin down (0–1), and it ramps over 50 ms so it never clicks. Ears' live tap hears what the speakers get, so measure live at full volume.
- Opened as a file, or with `?demo`, the page runs on simulated data (for design work). Served live it never does: if the stream drops it says "Waiting for sonic-bin…".

| Key (in the page) | Action |
|---|---|
| **Space** | play / stop |
| **S** | save these four |
| **L** | play a saved combination (newest first) |
| **Y** | next world (from the next bar line) |
| **C** | TouchDesigner loop on / off |
| **[ ]** | coupling down / up |
| **P** | panic (Silence) |
| **D** | the More panel (**Esc** closes it) |

The terminal accepts Space, S, L, Y, C, [ ], P and Esc too. **Closing the page quits sonic-bin** (a reload doesn't); `quit_when_closed = false` under `[web]` in `config.toml` keeps it playing without a page.

sonic-bin sends TouchDesigner a small set of OSC addresses (each component's level and swell, the whole swell, every accent note, chord changes and the world): see `docs/td_quickstart.md`. With the TouchDesigner loop on (**C**), a busy picture brings the accents more often and a still one less.

## The files you might touch

- **`config.toml`**: settings (restart sonic-bin after changing it):
  - audio device and buffer size
  - OSC target (the TouchDesigner computer's address and ports), and `visual_offset_ms` to nudge visuals earlier or later
  - `[nodes]`: the world, which worlds **Y** moves between, each component's level, and the evolution rate
  - `[depth]`: the room and the echo (each style can set its own in `sonic_bin/styles/`)
  - `[web]`: the habitat page's port, whether it opens the browser, and whether closing it quits
- **`sonic_bin/styles/`**: one file per world (levels, weather, room, mode, field bed, the opening build).
- **`docs/td_quickstart.md`**: TouchDesigner in one page.
- **`docs/plan-four-nodes.md`** and **`docs/plan-pi-nursery.md`**: how the four nodes and the Pi nursery were designed.
- **`evo/combos/`**: the combinations you saved with **S**, one small file each, a folder per world.
- **`docs/fitness.md`**: what the critic listens for when it judges a newborn (warmth, swell, drift, space, calm, cohesion).
- **`IDEAS.md`**: the backlog of ideas and suggestions, with where each fits.
- **`ears/` and `docs/ears.md`**: how Claude listens. While sonic-bin runs, `python3 -m sonic_bin.ears listen --seconds 20` captures what it is playing. Each listen leaves pictures, measurements and a plain-language description in `ears/sessions/`.
- **`logs/sonic-bin.log`**: what happened, for when something goes wrong.

(Until 5 December 2026 sonic-bin also had *evolve mode* (git tag `before-retire-evolve`) and, after it, the chip, idm and ambient styles of four nodes around a central beat (git tag `before-retire-chip`). Their populations stay on disk in `evo/styles/chip/` and `evo/archive/`.)

## Giving feedback

Describe what you hear in plain words: "fewer bells", "the drone is too loud", "deep space should swell more slowly", "the texture hisses". Vote with + and − on the page or rate clips on the phone; Claude maps the rest onto the styles and settings.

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

The Raspberry Pi breeds the ambient population (`evo/styles/ambient/`) around the clock (`docs/plan-pi-nursery.md`); the Mac plays. Until 5 December it bred chip (`evo/styles/chip/`, kept).

**Moving the Pi to ambient** (once, on the Pi, after this change is pulled there):

```
systemctl --user stop sonic-nursery                     # already stopped and disabled since 5 Dec: harmless
cd ~/sonic-bin && git pull
.venv/bin/python -m sonic_bin.nodes.evolution seed   # the ten ambient founders, each pre-listened (~15 min)
systemctl --user enable --now ~/sonic-bin/deploy/sonic-nursery.service   # start it, and at every boot again
systemctl --user restart sonic-clip-page                # the phone page: ambient clips from now on
```

Then check it from the Mac: `python -m sonic_bin.tools.pi_sync status`, and http://raspberrypi.local:8770/nursery.

- **Playing it:** `python3 run.py` plays the Pi's copy (`config.toml [nodes] breeder = "pi"`). It fetches the copy at start and every 10 minutes and sends your votes and saves back; the page's footer shows the last fetch, and the red line warns after 30 minutes without the Pi. Without the Pi it plays the last copy.
- **Rating clips on the phone:** `http://raspberrypi.local:8770/`, at home only. A rating goes to the nursery about 2 minutes after you give it (`[clips] grace_min`), and the page shows when the nursery has counted it. Every 2 hours the Pi tops the page up to 12 clips, the ones the taste model is least sure about.
- **Watching the nursery:** `http://raspberrypi.local:8770/nursery` (or tap the nursery line on the clip page). One status line (breeding, paused because it is too hot, stopped, or disconnected) over the nursery's log as it grows: each birth with its fitness, each vote counted, the 10-minute checks, pauses, stops and errors. It opens on the last 100 lines and checks for new ones every 5 seconds; scrolling up or "pause scroll" stops the page following (the nursery keeps breeding), "load older lines" goes further back, and after a dropped link it carries on where it left off. It only reads.
- **The morning summary:** at 08:40 the Pi writes the last 24 hours (births, the living: keys and the biggest family, votes, clips waiting, the temperature) to `~/sonic-bin/logs/nursery-digest.log`, and sends it to the phone if `[nursery] ntfy_topic` is set. `python -m sonic_bin.evo.nursery_report --print` shows it now.
- **See it:** on the Pi, `systemctl --user status sonic-nursery` (running or not, and why it last stopped); `~/sonic-bin/logs/overnight.log` (every 10 minutes: births so far and the temperature; every pause for heat). From the Mac: `python -m sonic_bin.tools.pi_sync status`.
- **Stop it:** `systemctl --user stop sonic-nursery` (the breeder finishes what it's doing; nothing is lost). `systemctl --user disable sonic-nursery` keeps it from starting at boot.
