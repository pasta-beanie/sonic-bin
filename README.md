# sonic-bin

A cybernetic experiment: a population of sound organisms that evolves on its own. Four of them play together as one generative ambient soundscape (a drone, a pad, a texture and sparse accents, in a shared room and slow weather), and a web page called the *habitat* shows them. A Raspberry Pi breeds new organisms around the clock; Ears listens to every offspring and judges it, your votes teach a taste model, and Claude reviews the runs and corrects the system. It plays the sound and drives TouchDesigner visuals over OSC. Since 7 December a sibling of Ears, *Dreaming Ears*, mishears on purpose: it invents sounds that weren't there, and the ones you like become new founders for the Pi to breed from.

## Start

The easiest way is the **Sonic Bin** app (since 9 Dec): open it from Spotlight, Launchpad or `~/Applications`. sonic-bin starts in the background with no Terminal window, the habitat page opens, and closing the page leaves it playing. Opening the app again shows the page, or starts sonic-bin if it was stopped. If a set is already playing (started from a terminal), the app uses that one rather than starting a second.

In the menu bar, four small bars move with the drone, pad, texture and accents (flat when paused, dimmed when stopped, still if macOS is set to reduce motion). Its menu:

- the state and the chord (e.g. "sonic-bin is playing · I ionian");
- the four playing now, each with **−** and **+**: one vote, exactly like the page's (a part that makes no sound is greyed out). The menu stays open, so you can vote on several;
- **Save this four**, **Pause / Play** and a **volume** slider (it can only turn sonic-bin down, like the page's);
- **Open page**, **Stop / Start sonic-bin**, **Show log** (`logs/launcher.log`) and **Quit**, which stops sonic-bin too (so does any other way the app is closed).

The app talks to sonic-bin the way the page does, on this Mac only. It is built from `launcher/SonicBin.swift` and its icon from `launcher/icon.swift` (`launcher/icon-preview.png` shows it) by `launcher/build.sh`; run that again after changing either (it needs Xcode's command-line tools; add `--preview` to refresh the preview picture after changing the icon). Stop and Quit end any set the app finds playing, whoever started it, with the same fade as Esc. It runs `run.py nodes --keep-playing`. For a silent test with no page: `open -n --env SONICBIN_EXTRA="--device none --no-browser" ~/Applications/Sonic\ Bin.app`.

Or double-click **Sonic Bin.command** in this folder, or open a terminal and run:

```
cd ~/Documents/claude/sound/python-music
python3 run.py
```

(`python3 run.py nodes` does the same.) The very first run takes about a minute to set itself up. sonic-bin then prints a short **startup checklist** (Python, the audio device, whether TouchDesigner is listening, whether the four nodes load), opens the habitat page in your browser and starts playing. Lines marked `note` are information; lines marked `FAIL` explain what was switched off so the music can still start. Closing the page ends the set.

Four components, each played by one organism from the population, all in one key and one slowly drifting chord, inside one room:

- **Drone:** the low foundation, a held tone on the key's root (and its fifth), drifting very slowly.
- **Pad:** the evolving pad: soft chords that swell and breathe, voice-led from chord to chord.
- **Texture:** granular clouds (reversed or not, shimmering) and a field recording under them (their own, or the world's forest), kept under 1.2 kHz as if through a wall.
- **Accents:** sparse foreground notes (bells, plucks, swells) that ring out into the echo and the room.

- **The world:** one, **ambient** (`sonic_bin/styles/ambient.py`): warm, vast and low. A 12 s room with long echoes, the drone a little forward with a slow throb, the pad in a soft bowed voice over a quiet stretched wash, reversed clouds over a forest bed, a soft far bell now and then, big slow swells. On 6 December the four worlds (ambient, deep space, organic rain, dark void) were mixed into this one; git tag `before-merge-worlds` keeps them. It opens with the drone and the texture, then the pad, then the accents.
- **Weather:** every component swells slowly (minutes, not seconds), each a little after the other, so the whole breathes. There is no beat: the clock (one step a second, a bar of 4 s) only decides when things change.
- **Chords:** the chord moves every 25–90 s (the world's range); tones that the chords share hold, the rest crossfade. A new drone brings its own key, and everything follows it.
- **Evolution:** newcomers come from the population, which the Pi breeds (see below). The evolution rate sets how long each organism lives: 0 = most of a set (~45 min), 0.5 = about 13 minutes, 0.7 (the default) = about 8 minutes, 1 = about 4 minutes.
- **Saves:** **S** saves the four with their chord (in `evo/combos/ambient/`), and gives each of the four two votes. **L** plays the newest save from the next bar line; press again for older ones.

Useful variations:

| Command | What it does |
|---|---|
| `python3 run.py --device none` | silent: visuals and OSC only, for building a TouchDesigner patch |
| `python3 run.py --device "MacBook"` | play through a particular output, matched by part of its name |
| `python3 run.py --no-gui` | no page: terminal keys only |
| `python3 run.py --keep-playing` | closing the page doesn't quit (the app uses this) |
| `python3 run.py --no-browser` | serve the page without opening it (for tests) |
| `python3 run.py --osc-verbose` | send every OSC message (the older `/sonicbin/...` set and the CHOP mirror), not only the `/sb/...` set |

### The habitat page

sonic-bin serves it itself at `http://127.0.0.1:8765` (this Mac only; the terminal prints the address). Since 5 Dec the default is the **ambient player** (`sonic_bin/web/ambient.html`); the older page is still at `http://127.0.0.1:8765/classic` as a fallback. Both speak the same protocol and either one closing quits sonic-bin.

The ambient player keeps the instrument in front: the harmonic core in the middle (the chord written under it) and the four around it: the drone below (wide and slow), the pad left (a soft shifting shape), the texture right (a cloud of grains), the accents above (a small clear point that rings when it plays). Each has its own **−** and **+** (one vote each).

- **Header:** the Pi line (its last sync, and how many of this session's votes it has counted) and **More**.
- **Player bar:** the world, chord, bar and time; save, play / stop; the **Change** slider (how long each organism lives; greyed out with no breeder), **volume** and **Silence**.
- **More (D):** each component's level, swell, age and lineage; the weather (chord, room, echo, the TouchDesigner picture); evolution and recent arrivals; the TouchDesigner loop and coupling; the last minute's notes and a sketch of the four together; the connection.
- **Volume** is a master gain before the limiter and the −1 dBFS ceiling: it can only turn sonic-bin down (0–1), and it ramps over 50 ms so it never clicks. Ears' live tap hears what the speakers get, so measure live at full volume.
- Opened as a file, or with `?demo`, the page runs on simulated data (for design work). Served live it never does: if the stream drops it says "Waiting for sonic-bin…".

| Key (in the page) | Action |
|---|---|
| **Space** | play / stop |
| **S** | save these four |
| **L** | play a saved combination (newest first) |
| **C** | TouchDesigner loop on / off |
| **[ ]** | coupling down / up |
| **P** | panic (Silence) |
| **D** | the More panel (**Esc** closes it) |

The terminal accepts Space, S, L, C, [ ], P and Esc too. **Closing the page quits sonic-bin** (a reload doesn't); `quit_when_closed = false` under `[web]` in `config.toml` keeps it playing without a page.

sonic-bin sends TouchDesigner a small set of OSC addresses (each component's level and swell, the whole swell, every accent note, chord changes and the world): see `docs/td_quickstart.md`. With the TouchDesigner loop on (**C**), a busy picture brings the accents more often and a still one less.

## The files you might touch

- **`config.toml`**: settings (restart sonic-bin after changing it):
  - audio device and buffer size
  - OSC target (the TouchDesigner computer's address and ports), and `visual_offset_ms` to nudge visuals earlier or later
  - `[nodes]`: the world's overrides, each component's level, and the evolution rate
  - `[depth]`: the room and the echo (each style can set its own in `sonic_bin/styles/`)
  - `[web]`: the habitat page's port, whether it opens the browser, and whether closing it quits
- **`sonic_bin/styles/`**: one file per world (levels, weather, room, mode, field bed, the opening build).
- **`docs/td_quickstart.md`**: TouchDesigner in one page.
- **`docs/plan-four-nodes.md`** and **`docs/plan-pi-nursery.md`**: how the four nodes and the Pi nursery were designed.
- **`evo/combos/`**: the combinations you saved with **S**, one small file each, a folder per world.
- **`docs/fitness.md`**: what the critic listens for when it judges a newborn (warmth, swell, drift, space, calm, cohesion).
- **`IDEAS.md`**: the backlog of ideas and suggestions, with where each fits.
- **`ears/` and `docs/ears.md`**: how Claude listens. While sonic-bin runs, `python3 -m sonic_bin.ears listen --seconds 20` captures what it is playing. Each listen leaves pictures, measurements and a plain-language description in `ears/sessions/`.
- **`ears/dreams/`**: Dreaming Ears' runs (below), kept apart from `ears/sessions/` so Ears stays a record of what really played.
- **`docs/describe-log.md`** and **`docs/dream-log.md`**: every `/sound` and `/dream` request, what Ears heard, and your votes.
- **`logs/sonic-bin.log`**: what happened, for when something goes wrong.

(Until 5 December 2026 sonic-bin also had *evolve mode* (git tag `before-retire-evolve`) and, after it, the chip, idm and ambient styles of four nodes around a central beat (git tag `before-retire-chip`). Their populations stay on disk in `evo/styles/chip/` and `evo/archive/`.)

## Giving feedback

Describe what you hear in plain words: "fewer bells", "the drone is too loud", "the room should swell more slowly", "the texture hisses". Vote with + and − on the page or rate clips on the phone; Claude maps the rest onto the styles and settings.

## Asking Claude for sounds

Three commands to type in a Claude Code session in this folder. None of them breeds, votes on the population or touches the Pi by itself.

- **`/sound <words>`**: three 10-second clips from your description ("cold glassy rain at night"), made from sonic-bin's own organisms and world, each heard by Ears and described in one line. Vote + or − on each; the log is `docs/describe-log.md`, the clips `renders/describe/`.
- **`/dream [an Ears session]`**: Dreaming Ears (below).
- **`/notes`**: reads what you wrote under organisms on the habitat page and what you kicked out, finds the patterns, and proposes changes in plain words. Since 7 December it also shows what listeners on the bnsh.io radio wrote (and the kicks they gave before kicks were taken off), in a section of its own, never mixed with yours. Nothing changes until you say yes.

## Dreaming Ears

Ears is the honest listener; Dreaming Ears is its sibling that mishears on purpose, to find sounds sonic-bin wouldn't reach by itself. It reads a real Ears session and writes five invented descriptions of it at rising *temperatures*: 0.1 true-ish (one small detail invented), 0.3 nudged, 0.5 drifting (same mood, different material), 0.7 dreaming, 0.9 lucid (barely connected, but still in sonic-bin's world and key). Each dream is concrete ("a glasshouse at night in a hard frost, ice breaking far out on a lake") and written so every sentence is something the ambient world can play.

Each dream is rendered (20 s, the same safe chain as `/sound`), then the real Ears listens to the render. Its notes sit next to the dream, so you can compare what was dreamed with what came out: Ears checks the claims it can measure (brighter, darker, wider, less bass...) and how far the render sits from your liked tracks.

- **Run one:** `/dream` in Claude Code (Claude writes the dreams), or `python -m sonic_bin.dreaming dream <ears session folder>` for five picked from a fixed bank of readings (the first version).
- **Where it goes:** `ears/dreams/<time>_from-<session>/`: `DREAMS.md` with all five, and a folder per dream with `dream.md` (headed DREAM, not a measurement), `dream.wav`, and `ears-heard-the-dream/`. Never `ears/sessions/` (a test checks it).
- **Listen:** `for f in ears/dreams/<run>/t*/dream.wav; do echo "$f"; afplay "$f"; done`
- **Vote:** `python -m sonic_bin.dreaming vote ears/dreams/<run> --votes "+ - + + -"` (coolest first). It logs to `docs/dream-log.md`.
- **Liked dreams become founders:** a + turns the dream into a founder genome in `evo/founders/dream_*.toml` (each part's genes from the organism that played it, with the dream's mode, field recording, room and levels). They stay on the Mac until you send them: `python -m sonic_bin.dreaming send-founders evo/founders/dream_*.toml` copies them into the Pi's population, where the breeder's fresh blood picks the founder with the fewest descendants first. Breeding never stops for it, and a dream's children are kept only if they hold their own.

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

Claude is the outer loop. After a run, Claude reads `python -m sonic_bin.evo.review` (what evolved, plus Ears listening to the best and worst), looks at the images, and records verdicts with `python -m sonic_bin.evo.review judge ID +1|-1 "why"`. Verdicts count as votes, so breeding learns from them, and every review is kept in `reviews/` under the population folder (`evo/styles/ambient` on the Mac). Your own + / − votes count exactly the same way.

Since December the Pi does the breeding, so supervision means reading it rather than running it. Each morning the Pi writes its summary (births, the living, votes, the model's accuracy, the peak temperature); Claude reads it with `python -m sonic_bin.tools.pi_sync status` and the Nursery page, only reads on the Pi, and reports anything broken instead of fixing it there. Once a week the numbers go into `JOURNAL.md` (the first week is Experiment 17: about 1,400 births a day, peaks of 76-78 °C with no pauses, and the taste model stuck near 70 % because the votes stopped after 8 December). Votes stay yours: Claude's verdicts weigh half, and Claude never votes on the Pi's pages.

## The Pi nursery

The Raspberry Pi breeds the ambient population (`evo/styles/ambient/`) around the clock (`docs/plan-pi-nursery.md`); the Mac plays. Until 5 December it bred chip (`evo/styles/chip/`, kept).

The Pi was moved to ambient on 5 December and seeded from the ten hand-made founders in `evo/founders/`; since 7 December the founders you liked in Dreaming Ears (`dream_*`) join them when you send them. Check the nursery from the Mac with `python -m sonic_bin.tools.pi_sync status`, or at http://raspberrypi.local:8770/nursery. (Starting it from scratch on a new Pi: `.venv/bin/python -m sonic_bin.nodes.evolution seed`, then `systemctl --user enable --now ~/sonic-bin/deploy/sonic-nursery.service`.)

- **Playing it:** `python3 run.py` plays the Pi's copy (`config.toml [nodes] breeder = "pi"`). It fetches the copy at start and every 10 minutes and sends your votes and saves back; the page's footer shows the last fetch, and the red line warns after 30 minutes without the Pi. Without the Pi it plays the last copy.
- **Voting:** + and − on the habitat page or in the Sonic Bin menu-bar app, saves, the radio's visitors and Claude's verdicts all reach the nursery. The phone clip page (4 to 7 December, 72 ratings) was retired on 7 December; `http://raspberrypi.local:8770/` is now the dream desk.
- **Watching the nursery:** `http://raspberrypi.local:8770/nursery` (or tap "nursery" on the dream desk). One status line (breeding, paused because it is too hot, stopped, or disconnected) over the nursery's log as it grows: each birth with its fitness, each vote counted, the 10-minute checks, pauses, stops and errors. It opens on the last 100 lines and checks for new ones every 5 seconds; scrolling up or "pause scroll" stops the page following (the nursery keeps breeding), "load older lines" goes further back, and after a dropped link it carries on where it left off. It only reads.
- **The morning summary:** at 08:40 the Pi writes the last 24 hours (births, the living: keys and the biggest family, votes, clips waiting, the temperature) to `~/sonic-bin/logs/nursery-digest.log`, and sends it to the phone if `[nursery] ntfy_topic` is set. `python -m sonic_bin.evo.nursery_report --print` shows it now.
- **See it:** on the Pi, `systemctl --user status sonic-nursery` (running or not, and why it last stopped); `~/sonic-bin/logs/overnight.log` (every 10 minutes: births so far and the temperature; every pause for heat). From the Mac: `python -m sonic_bin.tools.pi_sync status`.
- **Stop it:** `systemctl --user stop sonic-nursery` (the breeder finishes what it's doing; nothing is lost). `systemctl --user disable sonic-nursery` keeps it from starting at boot.

## The radio on bnsh.io

Since 7 December anyone can hear sonic-bin at **https://bnsh.io/sonic-bin/**: the Pi renders a 90-second *four* (four living organisms together in the ambient world) every 40 minutes or so, and the page plays them one after another like a radio. Visitors can vote + or − and write a note under each organism (kicks were taken off on 7 December), and every one counts on the Pi: votes go straight to the nursery (weighing half in the taste model, which learns your taste), and notes come back to the Mac for `/notes` (never shown publicly). The door is a Cloudflare tunnel to `radio.bnsh.io`, which reaches the radio and nothing else on the Pi. Setup and rules: [docs/radio.md](docs/radio.md).

## Experiments that are off by default

From the 7 December day session (`docs/overnight/2026-12-07-day-session.md`), all switchable and identical to before when off: new pad voices (soft FM, noise through tuned resonators) a pad genome can carry; ways for the pad organism to be heard again (through the world's wash, or directly); the drone thinning the texture's clouds as it swells (`couple`); and a *steward* that holds the four and, if the mix stays unhealthy, auditions one replacement and keeps it only if things improve.

The steward plays in the live set since 7 December evening: `config.toml [steward] mode` is `act` (it swaps), `shadow` (it decides and logs only) or `off`. Acting, it writes one plain sentence for each audition, keep and revert to `logs/steward-diary.txt`, and the habitat page shows the latest under "what changed tonight" (pro mode). `python -m sonic_bin.tools.crowd --page` (or `/crowd` on the habitat page) compares Ben's votes with the radio visitors', read-only.

## License

MIT (`LICENSE`). The field recordings and samples (`media/externals/`, `sonic_bin/samples/`) and the liked tracks (`media/liked-songs/`) are other people's work and are not in the repository.
