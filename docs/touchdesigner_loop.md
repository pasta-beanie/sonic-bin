# The TouchDesigner loop (Phase 7): the picture talks back

> **Since 5 December 2026 (evolve mode retired):** only `/td/motion` matters. The four nodes have no
> targets of their own, so the wires below no longer move anything; the picture's motion, weighted by
> the coupling, makes the four busier or calmer (`sonic_bin/nodes/group.py`). The rest of this page is
> kept for analysing the picture, which is unchanged.

sonic-bin already sends its sound to TouchDesigner (port 7000, plus single-value mirrors on 7002; see `docs/touchdesigner.md`). In Phase 7, TouchDesigner analyses **its own output picture** and sends four numbers back to sonic-bin on **port 7001**:

| Address | 0 … 1 means | Default wire (what it nudges in the sound) |
|---|---|---|
| `/td/brightness` | black … white | none by default (add a wire if your picture uses it) |
| `/td/motion` | still … everything changing | busy picture → more **density** (events) |
| `/td/edges` | soft … sharp, detailed | edgy picture → more **roughness** and more **novelty** (change) |
| `/td/colour` | grey … saturated | none by default (a black-and-white picture never changes it) |
| `/td/custom/<name>` | anything you like | only if you add a wire for it |

The picture never moves sonic-bin's parameters directly. It shifts the **targets** the organism pursues (at most ±0.2 each), and the organism's own regulators get there at their own pace.

**Any picture works, with nothing to calibrate.** sonic-bin reads every channel against that picture's own last two minutes: 0.5 means "as usual for this picture", 1 means "far more than usual", 0 "far less". A still picture reads neutral and changes nothing. A picture that changes and stays changed pushes for about a minute, then becomes the new usual. A change smaller than about 5 % of the full range is never treated as a full swing, so invisible wobble doesn't steer the sound.

## Quick start: `sonicbin_out` (any visual in, OSC out)

**`td/sonicbin_out.tox`**: drag it into any project and wire your final TOP into its input. That's all.

- It passes your picture straight through its output, so you can put it inline anywhere.
- Inside, it measures brightness, motion, edges and colour on a 160×90 copy and sends them to `127.0.0.1:7001`.
- Its parameter page **Sonicbin** has *Send to sonic-bin* (on/off), *sonic-bin address* and *Port*.
- Then start `python run.py` and press **C** to let the picture act. The footer reads `TD linked`.

A working example is in `td/loop2.toe` (a drifting noise picture `noise_test` feeds `sonicbin_out`; replace it with your own visual).

The older all-in-one patch `td/sonicbin_loop.tox` (its own picture plus the analysis) still works too. Its hand-set ranges are no longer needed.

The sections below explain how the analysis is built, in case you want to change it.

---

## 0. Before you start

- Start sonic-bin: `python run.py`. The window footer shows `TD lost  loop off`. The loop starts **off**: values are received and shown as linked, but they change nothing until you press **C** (then the footer reads `loop 0.50`).
- Keys in the sonic-bin window or terminal: **C** loop on/off, **[** and **]** master coupling down/up by 0.05.
- To test without TouchDesigner: `python tools/fake_td.py` (the footer turns to `TD linked`).

---

## 1. Receive sonic-bin and make a minimal reactive picture

You may already have this from the earlier monitor patch. If so, skip to step 2 and use your existing final TOP.

1. **OSC In CHOP** `oscin_sb`: Network Port **7002**, Active on. Channels appear such as `sonicbin/chop/onset0`, `.../rmsL`, `.../cut`, `.../sensor/brightness`. (Port 7002 carries one value per address, which suits a CHOP. Port 7000 is for an OSC In DAT.)
2. **Select CHOP** `sel_hits`: Channel Names `sonicbin/chop/onset*`. Then **Math CHOP**, Combine Channels: **Maximum**. This gives one channel, `hit`, that pulses on every onset.
3. **Lag CHOP** on `hit`: Lag 0 / 0.15 (instant attack, 150 ms release). This is the flash.
4. A picture, for example:
   - **Circle TOP** or **Rectangle TOP** (geometry). Radius driven by `op('sel_freq')` (the `sonicbin/chop/sensor/brightness` channel works well: brighter sound, bigger shape).
   - **Level TOP** after it. Brightness 1 = `0.3 + op('lag_hit')[0]` (onsets → flashes). Opacity = `min(1, op('oscin_sb')['sonicbin/chop/rmsL'] * 4)` (level → strength).
   - **Transform TOP**: Scale = `1 + op('oscin_sb')['sonicbin/chop/rmsL'] * 2` (level → scale).
   - **Constant TOP** (black) and a **Switch TOP**: Index = `op('oscin_sb')['sonicbin/chop/cut']`. Cut → black frame.
5. Name the last TOP `out_final`. That is what you see, and what step 2 analyses.

---

## 2. Analyse the picture

Put a **Resolution TOP** `ana_in` after `out_final` (Output Resolution: Custom, 160 × 90). Analysis on a small copy is just as accurate for averages and costs almost nothing. All four chains start from `ana_in`.

### Brightness
`ana_in` → **Monochrome TOP** → **Analyze TOP** (Function: **Average**) → **TOP to CHOP** `br_chop`.
The red channel `r` is the mean luminance (0–1).

### Motion
1. `ana_in` → **Cache TOP** `motion_cache`: Cache Size **2**, Output Index **-1**. This outputs the previous frame.
2. **Composite TOP** `motion_diff`: input 1 = `ana_in`, input 2 = `motion_cache`, Operation **Difference**.
3. → **Monochrome TOP** → **Analyze TOP** (Average) → **TOP to CHOP** `mo_chop`.

Raw motion values are small (often 0.00–0.15), so step 3 scales them up.

### Edges
`ana_in` → **Edge TOP** → **Monochrome TOP** → **Analyze TOP** (Average) → **TOP to CHOP** `ed_chop`.

### Colour (saturation)
`ana_in` → **RGB to HSV TOP** → **Analyze TOP** (Average) → **TOP to CHOP** `co_chop`.
Here `g` is the mean saturation (`r` is hue, `b` is value). If your build has no RGB to HSV TOP, use an **HSV Adjust TOP** with the saturation multiplier at 0 and take the Difference against the original. That picture is "how colourful", and you can then Monochrome → Analyze it.

---

## 3. Normalise, smooth, name and send

1. On each TOP to CHOP, keep one channel: **Select CHOP** (`r` for brightness/motion/edges, `g` for colour), or set the TOP to CHOP's RGBA parameter to that channel only.
2. No per-picture ranges are needed: sonic-bin reads each channel relative to its own recent past. `sonicbin_out` only multiplies motion by 4, because a frame-to-frame difference is always a small number.
3. **Limit CHOP**: Type **Clamp**, 0 … 1. sonic-bin clamps too, but clean numbers are easier to read.
4. **Merge CHOP** `td_merge`: all four channels.
5. **Lag CHOP** (or **Filter CHOP**, width 0.2 s): Lag 0.15 / 0.15. Flicker is removed here. sonic-bin smooths again by 8 s per wire (slow enough that a picture mirroring each breath of the sound does not trip the damper), so don't over-smooth here.
6. **Rename CHOP** `td_names`: From `*` (in merge order), To
   `td/brightness td/motion td/edges td/colour`
7. **OSC Out CHOP** `td_out`: Network Address **127.0.0.1**, Network Port **7001**, Active on. Each channel is sent with its name as the address (`/td/motion`, …).
   - **Rate.** About 30 messages per second is ideal, but anything from 10 to 60 works, because sonic-bin smooths. The OSC Out CHOP sends once per cooked frame, so at 60 fps leaving it as it is works fine. (Not yet checked inside TouchDesigner: if your build's OSC Out CHOP has a send-rate parameter, 30 is the value to use.)
8. Check: the sonic-bin footer now says **`TD linked`** (press **C** to let the picture act), and its log (`logs/sonic-bin.log`) shows `td: TD linked`.

---

## 4. Add a custom channel

Any 0–1 channel named `td/custom/<name>`, merged into `td_merge`, arrives as `/td/custom/<name>`. For example, a slider or a particle count → Math CHOP → `td/custom/swarm`.

It does nothing until a wire uses it. Wires live:
- for organisms (the default `python run.py`) in **`config.toml`**, under `[td] wires`;
- for a hand-written piece, at the top of the piece file, `COUPLING = [...]`.

```toml
"custom/swarm -> loudness, gain 0.5, smoothing 8s",
```

`gain` runs from −1 to 1, and a negative gain inverts the wire. `smoothing` is in seconds (at least 0.5). The sound sensors you can aim at are loudness, density, brightness, roughness, silence and novelty. A wire only has an effect if the playing organism has a target for that sensor. Most organisms regulate novelty and density, a few also roughness or brightness (of 18 played on 2026-12-03: 13 novelty, 12 density, 3 roughness, 3 brightness, none silence or loudness). That is why the default wires aim at novelty, density and roughness.

---

## 5. What keeps the loop sane (you don't need to do anything)

- **Smoothing and delay** on every wire. The sound reacts over seconds, never per frame.
- **Limits.** Each target moves at most ±0.25 in total, and at most 0.1 per second.
- **Damper.** If, within a minute, the picture swings back and forth 6 times *and* the sound sensor it drives does too, sound and image are chasing each other. The sound is smoothed over the same seconds as the wire before its swings are counted, so the beat's own flicker never counts as a chase. That wire's gain is then halved. This is logged, and sonic-bin sends `/sonicbin/damp <wire>` on port 7000. The gain recovers slowly over about two minutes once the chase stops.
- **Dropout.** If TouchDesigner stops sending for 1 s, the footer says `TD lost`, `/sonicbin/td_link 0` is sent, and every TD value glides back to neutral over about 3 s, so the targets go home.
- **Off is truly off.** With the loop off (C) or coupling at 0, sonic-bin sends nothing to its controller. The music is exactly as it would be without Phase 7.

sonic-bin also reports its loop state on port 7000 every 2 s: `/sonicbin/coupling <0–1>` (0 when off) and `/sonicbin/td_link <0|1>`. These are handy for an on-screen indicator in TouchDesigner.

---

## 6. Troubleshooting

| Symptom | Check |
|---|---|
| Footer stays `TD lost` | Is the OSC Out CHOP **Active**, with address 127.0.0.1 and port **7001**? Are the channel names `td/...`? Look at `logs/sonic-bin.log`: `OSC in: cannot listen on port 7001` means another program has the port. Quit it, or change `[td] port` in config.toml and the OSC Out CHOP's port to match. |
| `fake_td.py --unstable` says the address is in use | It listens on 7002 to hear sonic-bin. Stop the TouchDesigner patch's OSC In CHOP on 7002 while testing, or run it with `--listen <another port>` and set `chop_port` in config.toml to match. |
| Linked, but nothing changes | Is the coupling above 0 (footer `loop 0.50`), and is the loop on (**C**)? Is the picture actually changing? A still picture reads neutral on purpose. Does the organism target the sensor your wire aims at? |
| Sound pumps in and out | The damper should catch this and log `damped …`. If it keeps happening, lower the coupling with **[**, or lengthen that wire's smoothing. |
| **TouchDesigner on another machine** | On that machine, the OSC Out CHOP address is the **sonic-bin Mac's** LAN IP (System Settings → Wi-Fi → Details), port 7001. On the Mac, allow incoming connections for Python when macOS asks (System Settings → Network → Firewall → Options). Separately, set `[osc] host` in config.toml to the TouchDesigner machine's IP, so sonic-bin's sound reaches it. On Windows, allow TouchDesigner through the firewall on private networks. Both machines must be on the same network, and guest Wi-Fi often blocks this. |
| Still nothing | Test the path alone: run `python tools/fake_td.py --seconds 10` on the sonic-bin machine. If the footer says `TD linked`, sonic-bin is fine, and the problem is on the TouchDesigner side or the network. |
