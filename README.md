# sonic-bin

A cybernetic experiment: a population of sound organisms that evolves on its own. It makes minimal, precise electronic music entirely from maths (pure sine tones, single-sample clicks, gated noise, binary patterns and silence). Ears listens to every offspring and judges it, the organisms regulate themselves, and Claude reviews the runs and corrects the system. It plays the sound, drives TouchDesigner visuals over OSC, and shows a stark black-and-white window.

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

## Keys (in the window)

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

## The window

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

  Restart sonic-bin after changing it.
- **`sonic_bin/pieces/*.py`**: the pieces. Each starts with a block of plainly named settings (levels, frequencies, patterns). Claude edits these from your feedback; saved changes swap in on the next bar line, while the music plays.
- **`docs/td_quickstart.md`**: TouchDesigner in one page: the twelve `/sb/...` values sonic-bin sends and a visual for each layer. (`docs/touchdesigner.md` covers the older full set, sent with `--osc-verbose`.)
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
- **An edit to a piece didn't take:** the window shows the error. The previous version keeps playing.
- **Anything else:** look at `logs/sonic-bin.log`, or tell Claude what you saw.

## How the experiment is supervised

Claude is the outer loop. After a run, Claude reads `python -m sonic_bin.evo.review` (what evolved, plus Ears listening to the best and worst), looks at the images, and records verdicts with `python -m sonic_bin.evo.review judge ID +1|-1 "why"`. Verdicts count as votes, so breeding learns from them, and every review is kept in `evo/reviews/`. Your own + / − votes count exactly the same way.
