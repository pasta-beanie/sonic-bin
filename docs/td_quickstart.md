# TouchDesigner quickstart (phase 8)

sonic-bin sends a small, fixed set of OSC messages to **port 7000** (`config.toml` → `[osc]`). Every value is a float from 0 to 1, already smoothed, timed to arrive with the sound, and never more than 30 a second per address.

| Address | What it is |
|---|---|
| `/sb/bed/level`, `/sb/bed/bright` | the bed (the slow chord underneath): how loud, how bright |
| `/sb/pulse/level`, `/sb/pulse/phase` | the pulse (plucks on the beat): how loud; where we are in the beat (0 on the beat, rising to 1) |
| `/sb/events/level`, `/sb/events/density` | the organism itself: how loud; how many sounds a second (log scale, 1 = 31/s) |
| `/sb/texture/level`, `/sb/texture/bright` | the texture (grains of the last 30 s): how loud, how bright |
| `/sb/global/tension` | how hard the organism is working to hold its targets |
| `/sb/global/harmony` | where the music is in its six-chord cycle (one round is about 20 min) |
| `/sb/trig/event` | int 1 each time an organism sound starts |
| `/sb/trig/chord` | int 1 each time the harmony moves to the next chord |

Levels map −60 dBFS → 0 and 0 dBFS → 1, so expect each layer to move around 0.2–0.6.

Brightness is measured from each layer's own sound on one shared scale (60 Hz → 0, 6 kHz → 1), so the bed usually sits around 0.2–0.4 and the texture around 0.6–0.8. A **Math CHOP** (Range) can stretch either to 0–1.

## 1. Receive

Add an **OSC In CHOP**, Network Port `7000`. The channels appear as `sb/bed/level`, `sb/pulse/phase` and so on.

## 2. One Select CHOP per layer

Wire five **Select CHOPs** from it, with Channel Names `sb/bed/*`, `sb/pulse/*`, `sb/events/*`, `sb/texture/*`, `sb/global/*`. Add a **Null CHOP** after each and reference the Nulls in parameters (e.g. `op('bed')['sb/bed/level']`).

## 3. A visual for each layer

| Layer | Suggested visual | Wiring |
|---|---|---|
| **bed** | slow geometry: a large ring, torus or grid that turns and breathes | `level` → scale or opacity; `bright` → line count, subdivision or lightness. A **Lag CHOP** (1–2 s) makes it even slower |
| **pulse** | rhythm and scale: everything pumps on the beat | `phase` gives a bump on each beat: scale = `1 + 0.15 * (1 - phase) ** 4`; `level` sets how big the bump is |
| **events** | flashes | `level` through a **Lag CHOP** (lag up 0, down 0.15 s) into a **Level TOP** brightness; `density` → how many flashes or particles |
| **texture** | noise and feedback | `level` → the **Feedback TOP** loop's opacity (e.g. 0.80–0.98); `bright` → **Noise TOP** period or harmonics |
| **global** | the whole picture | `tension` → displacement or jitter; `harmony` → a slow hue rotation or camera orbit |

## 4. Triggers

A trigger is always the value 1, so in an OSC In CHOP it just stays at 1. Catch the two triggers with an **OSC In DAT** on the same port 7000, then add two **Trigger CHOPs** named `trig_event` and `trig_chord` (set their attack and release to taste). Put this in the DAT's callbacks:

```python
def onReceiveOSC(dat, rowIndex, message, bytes, timeStamp, address, args, peer):
    if address == '/sb/trig/event':
        op('trig_event').par.triggerpulse.pulse()
    elif address == '/sb/trig/chord':
        op('trig_chord').par.triggerpulse.pulse()
    return
```

`trig_event` gives a sharp flash per organism sound; `trig_chord` is a good moment for a scene change.

## 5. Sending the picture back

The return path is unchanged: `/td/brightness`, `/td/motion`, `/td/edges`, `/td/colour` (0–1) to port 7001, for example with `td/sonicbin_out.tox`. See `docs/touchdesigner_loop.md`.

## Everything else

The older, much larger set (`/sonicbin/...`, the CHOP mirror on 7002, the Lineage tree) is still there: start with `python3 run.py --osc-verbose`, or set `verbose = true` under `[osc]`. It is described in `docs/touchdesigner.md`.

No TouchDesigner? `python tools/fake_td.py` sends the picture side, and `python tools/fake_td.py --unstable` chases `/sb/events/density` on purpose to test the damper.
