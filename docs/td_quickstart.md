# TouchDesigner quickstart: four layers of a soundscape

sonic-bin sends a small, fixed set of OSC messages to **port 7000** (`config.toml` → `[osc]`): values 0–1. The continuous levels and swells never go above 30 a second per address; each accent, chord change and new organism is sent as it happens, never rate-limited. Add an **OSC In CHOP** on port 7000; the channels appear as `sb/node/drone` and so on.

| Address | What it is |
|---|---|
| `/sb/node/drone`, `/sb/node/pad`, `/sb/node/texture`, `/sb/node/accents` | each component's level, continuously (0 while it waits to come in) |
| `/sb/node/<role>/swell` | where each component's slow swell is, once a bar (every 4 s) |
| `/sb/swell` | the four swells together, once a bar: the "weather" |
| `/sb/accent` | the velocity (0–1) of every accent note: the bells and plucks in the foreground |
| `/sb/chord/change` | int 1 when the chord moves (every 25–90 s) |
| `/sb/node/<role>/new` | int 1 when a new organism comes in to that component (a swap; at the default rate one every few minutes) |
| `/sb/style` | the world as a string: always `ambient` since 6 Dec (the four worlds merged into one), every 2 s |

Levels rise at once and fall over 0.3 s (−60 dBFS → 0, 0 dBFS → 1), about 22 a second. Measured over 45 s in each world (5 December): a playing drone sits at 0.53–0.64, the pad at 0.48–0.57, the texture at 0.44–0.60; the accents read 0 between notes and 0.4–0.55 on one, and come only a few times a minute (the accent velocity is 0.1–0.2). The swells change slowly: in 45 s each moved by 0.05–0.25, so lag and scale them up in TouchDesigner rather than expect big swings. Before a component comes in (the opening build: the accents after about 24 s) its level is 0.

There is no beat: everything here moves slowly, so long Lag CHOPs suit it. One chain per address:

| Address | Chain |
|---|---|
| `/sb/node/<role>` (x4) | **OSC In CHOP** → **Select CHOP** (`sb/node/drone` ...) → **Lag CHOP** (up 0.5 s, down 2 s) → **Null CHOP** → one layer of the picture: the drone a low, wide glow at the bottom; the pad a soft field in the middle; the texture grain or particles; level → brightness or opacity |
| `/sb/node/<role>/swell` (x4) | **Select CHOP** (`sb/node/*/swell`) → **Lag CHOP** (4 s) → **Null CHOP** → each layer's size or how far it spreads |
| `/sb/swell` | **Select CHOP** → **Lag CHOP** (4 s) → **Null CHOP** → the whole picture's scale or the camera's slow dolly |
| `/sb/accent` | **OSC In DAT** callback → **Trigger CHOP** `trig_accent` (attack 0, release 3 s) → a spark, a ripple or a star appearing, its size from the velocity |
| `/sb/chord/change` | **OSC In DAT** callback → **Trigger CHOP** `trig_chord` (release 8 s) → a slow hue shift |
| `/sb/node/<role>/new` | **OSC In DAT** callback → **Trigger CHOP** `trig_new_<role>` (release 8 s) → that layer's slow bloom or reshape as the newcomer fades in (8 s) |

The DAT callback for the triggers:

```python
def onReceiveOSC(dat, rowIndex, message, bytes, timeStamp, address, args, peer):
    if address == '/sb/accent':
        op('accent_vel').par.value0 = args[0]
        op('trig_accent').par.triggerpulse.pulse()
    elif address == '/sb/chord/change':
        op('trig_chord').par.triggerpulse.pulse()
    elif address.startswith('/sb/node/') and address.endswith('/new'):
        op('trig_new_' + address.split('/')[3]).par.triggerpulse.pulse()
    return
```

To see the messages without TouchDesigner: `python tools/fake_td.py --count --seconds 60` (while sonic-bin plays) prints each address's rate.

## Sending the picture back

Send `/td/motion` (0–1) to port 7001 (`docs/touchdesigner_loop.md` builds it step by step); press **C** to turn the loop on. All four hear the picture (since 7 Dec evening; `nodes/group.py` `_picture`), each value read against the picture's own last two minutes. At full coupling: a busy picture brings the accents up to twice as often and a still one half as often (gliding over ~5 s), and lifts or lowers the drone by up to 2 dB (over ~20 s); a detailed picture (`/td/edges`) brings the texture's clouds up to twice as often; a bright one (`/td/brightness`) opens the pad's brightness by up to 0.2. `[ ]` set how far it counts. Offline nothing changes. See `docs/touchdesigner_loop.md` for analysing the picture.

## Everything else

The older, much larger set (`/sonicbin/...` and the CHOP mirror on 7002) is still there: start with `python3 run.py --osc-verbose`, or set `verbose = true` under `[osc]`. It is described in `docs/touchdesigner.md`.
