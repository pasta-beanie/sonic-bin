# TouchDesigner quickstart: four bands around a central beat

sonic-bin sends a small, fixed set of OSC messages to **port 7000** (`config.toml` → `[osc]`): values 0–1, smoothed, timed to arrive with the sound, never more than 30 a second per address. Add an **OSC In CHOP** on port 7000; the channels appear as `sb/node/bass` and so on.

| Address | What it is |
|---|---|
| `/sb/node/bass`, `/sb/node/harmony`, `/sb/node/melody`, `/sb/node/texture` | each node's level, on every step (0 while it rests) |
| `/sb/node/<role>/energy` | each node's energy reserve, once a bar (it falls as the node plays, refills as it rests) |
| `/sb/pulse/beat` | int 1 on every beat |
| `/sb/pulse/bar` | int 1 on every bar |
| `/sb/chord/change` | int 1 when the melody earns a new chord |
| `/sb/score` | the melodic score, once a bar |
| `/sb/style` | the style as a string: `idm`, `ambient` or `chip` (when it changes, and every 2 s) |

Node levels rise at once and fall over 0.3 s (−60 dBFS → 0, 0 dBFS → 1). Measured on your group (1 minute per style), a playing node sits around 0.5–0.75 (melody, harmony), 0.4–0.6 (bass) and 0.2–0.4 (texture); ambient runs lower. They arrive once per step: about 8.5 a second in idm, 4.8 in ambient, 9.3 in chip.

One chain per address:

| Address | Chain |
|---|---|
| `/sb/node/<role>` (x4) | **OSC In CHOP** → **Select CHOP** (`sb/node/bass` ...) → **Lag CHOP** (up 0.05 s, down 0.3 s) → **Null CHOP** → one band of a ring (**Circle SOP** arc, or a **Rectangle TOP** strip): level → its width or brightness |
| `/sb/node/<role>/energy` (x4) | **Select CHOP** (`sb/node/*/energy`) → **Lag CHOP** (2 s) → **Null CHOP** → each band's colour saturation: a tired node fades to grey |
| `/sb/pulse/beat` | **OSC In DAT** callback → **Trigger CHOP** `trig_beat` (attack 0, release 0.2 s) → the centre circle's scale: `1 + 0.2 * op('trig_beat')[0]` |
| `/sb/pulse/bar` | **OSC In DAT** callback → **Trigger CHOP** `trig_bar` → a slow rotation step of the whole ring |
| `/sb/chord/change` | **OSC In DAT** callback → **Trigger CHOP** `trig_chord` → a scene change or a hue jump |
| `/sb/score` | **Select CHOP** → **Lag CHOP** (4 s) → **Null CHOP** → the centre's glow |
| `/sb/style` | **OSC In DAT** → **Select DAT** of the last `/sb/style` row → a **Switch TOP** index (idm 0, ambient 1, chip 2) |

The DAT callback for the triggers:

```python
def onReceiveOSC(dat, rowIndex, message, bytes, timeStamp, address, args, peer):
    if address == '/sb/pulse/beat':
        op('trig_beat').par.triggerpulse.pulse()
    elif address == '/sb/pulse/bar':
        op('trig_bar').par.triggerpulse.pulse()
    elif address == '/sb/chord/change':
        op('trig_chord').par.triggerpulse.pulse()
    return
```

To see the messages without TouchDesigner: `python tools/fake_td.py --count --seconds 60` (while sonic-bin plays) prints each address's rate.

## Sending the picture back

Send `/td/motion` (0–1) to port 7001 (`docs/touchdesigner_loop.md` builds it step by step); press **C** to turn the loop on. A busy picture makes the four nodes busier, a still one calmer; `[ ]` set how far it counts. See `docs/touchdesigner_loop.md` for analysing the picture.

## Everything else

The older, much larger set (`/sonicbin/...` and the CHOP mirror on 7002) is still there: start with `python3 run.py --osc-verbose`, or set `verbose = true` under `[osc]`. It is described in `docs/touchdesigner.md`.
