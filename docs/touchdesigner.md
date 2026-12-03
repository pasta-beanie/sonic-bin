# TouchDesigner setup

> Since phase 8 these messages are only sent with `python3 run.py --osc-verbose` (or `verbose = true` under `[osc]`). By default sonic-bin sends the small `/sb/...` set in `docs/td_quickstart.md`.

sonic-bin sends OSC over UDP for every musical event. Each message leaves **at the moment its sound reaches the speakers**: the engine measures its own output latency and holds every message until then. Visuals land with the sound instead of ahead of it.

There are two streams on two ports. Use either one or both:

| Port | What | Receive with |
|------|------|--------------|
| **7000** | The full messages (several values each, plus text) | **OSC In DAT** |
| **7002** | Single-value mirrors, one value per address, so each becomes its own CHOP channel | **OSC In CHOP** |

Both ports and the target host are set in `config.toml` under `[osc]`.

---

## 1. Where TouchDesigner runs

**Same computer:** nothing to change. The default host `127.0.0.1` is correct.

**Another computer on the network:**
1. Find the TouchDesigner machine's IP address (Windows: `ipconfig`; macOS: System Settings → Network). It looks like `192.168.1.42`.
2. In `config.toml` on the sonic-bin machine, set `host = "192.168.1.42"` under `[osc]`.
3. On the TouchDesigner machine, allow incoming UDP on ports 7000 and 7002 through the firewall. Windows usually asks the first time TouchDesigner opens the port; choose Allow on private networks.
4. Restart sonic-bin. The terminal shows `OSC -> 192.168.1.42:7000 / 7002`.

**No audio, OSC only** (useful while building a patch): `python3 run.py --device none` runs the engine silently in real time and sends all OSC as normal.

---

## 2. OSC In CHOP (port 7002): the quick route

1. Add an **OSC In CHOP**.
2. Set **Network Port** to `7002` and make sure **Active** is on.
3. Start sonic-bin. Channels appear as messages arrive, one per address under `/sonicbin/chop/`. TouchDesigner derives the channel names from the addresses, so use the exact names shown in the CHOP's viewer.

| Address (port 7002) | Value | Use it for |
|---|---|---|
| `/sonicbin/chop/onset0`, `onset1`, … | velocity on each hit, then back to `0` after 20 ms | one **pulse channel per layer**: flashes, triggers |
| `/sonicbin/chop/step` | step in bar, `0`–`15` | grid position |
| `/sonicbin/chop/bar` | bar count | slow structure |
| `/sonicbin/chop/section` | section index | scene changes |
| `/sonicbin/chop/cut` | `1` during a silence cut, `0` otherwise | blackouts |
| `/sonicbin/chop/rmsL`, `rmsR`, `peak` | levels, about 60 per second | brightness and size |

Useful follow-ons:
- **Trigger CHOP** or **Lag CHOP** on an `onset` channel turns the 20 ms pulse into an envelope with your own attack and decay.
- **Count CHOP** on an `onset` channel counts hits, for stepping through a sequence of images or positions.
- **Select CHOP** splits out individual channels for export to parameters.
- The pulse length is `pulse_ms` in `config.toml`. Raise it, for example to `40`, if your frame rate is low and pulses get missed. At 60 fps one frame is 16.7 ms.

Layer numbers match the order of `LAYERS` in each piece. In `test_pattern`, `0` = sine, `1` = clicks, `2` = noise.

---

## 3. OSC In DAT (port 7000): the full messages

1. Add an **OSC In DAT**.
2. Set **Network Port** to `7000` and make sure **Active** is on.
3. Messages scroll into the DAT as rows. To keep it light during a performance, lower **Max Lines** (for example to 50).
4. To act on messages with Python, use the DAT's **Callbacks DAT**. TouchDesigner creates a callbacks DAT next to it, with an `onReceiveOSC` function. Replace it with something like the code below. It keeps the latest state in a Table DAT called `state`, so create a Table DAT and name it `state`:

```python
def onReceiveOSC(dat, rowIndex, message, byteData, timeStamp, address, args, peer):
    s = op('state')
    def put(key, value):
        if s.row(key) is None:
            s.appendRow([key, value])
        else:
            s[key, 1] = value

    if address == '/sonicbin/onset':
        layer, velocity = args
        put(f'onset{layer}', velocity)
        # e.g. op('flash' + str(layer)).par.value0 = velocity
    elif address == '/sonicbin/freq':
        layer, hz = args
        put(f'freq{layer}', hz)
    elif address == '/sonicbin/step':
        put('step', args[0]); put('bar', args[1])
    elif address == '/sonicbin/section':
        put('section', args[0]); put('section_name', args[1])
    elif address == '/sonicbin/bits':
        put('bits', args[0])                 # e.g. "1011001": drive text or a pixel row
    elif address == '/sonicbin/cut':
        put('cut', args[0])
    elif address == '/sonicbin/piece':
        put('piece', args[0]); put('seed', args[1]); put('bpm', args[2])
    elif address == '/sonicbin/level':
        put('rmsL', args[0]); put('rmsR', args[1]); put('peak', args[2])
    return
```

If the function name or arguments in your TouchDesigner build differ, keep the body: `address` is the OSC address and `args` is the list of values.

### Message reference (port 7000)

| Address | Values | When |
|---|---|---|
| `/sonicbin/onset` | layer `int`, velocity `float` | every triggered sound |
| `/sonicbin/freq` | layer `int`, hz `float` | when a layer's pitch changes (repeats are not re-sent) |
| `/sonicbin/step` | step `int`, bar `int` | every step |
| `/sonicbin/section` | index `int`, name `string` | section change |
| `/sonicbin/bits` | bits `string` | when the binary pattern changes |
| `/sonicbin/level` | rmsL `float`, rmsR `float`, peak `float` | about 60 per second |
| `/sonicbin/cut` | on `int` (1 / 0) | start and end of a silence cut |
| `/sonicbin/piece` | name `string`, seed `int`, bpm `float` | piece start, tempo change |

### Self-regulation messages (cyber pieces: homeostat, test_pattern_cyber)

| Address | Values | When |
|---|---|---|
| `/sonicbin/sensor` | name `string`, value `float` 0–1 | about 25/s for the master sensors (`loudness`, `density`, `brightness`, `roughness`, `silence`, `novelty`), about 12/s for per-layer ones (`<layer>.<sensor>`, e.g. `clicks.density`) |
| `/sonicbin/target` | name `string`, value `float` | when a piece starts (the sensor's target) |
| `/sonicbin/effector` | name `string`, value `float` | about 25/s: every parameter the instrument is moving (in its own units) |
| `/sonicbin/stepchange` | regulator `string` | each time a failing regulator is rewired at random: the moments to make visuals rupture |
| `/sonicbin/state` | tension `float` 0–1 | about 25/s: 0 = settled on every target, 1 = far from all of them |

On port 7002 (CHOP) the same arrive as single channels: `/sonicbin/chop/sensor/<name>` (dots become `_`), `/sonicbin/chop/effector/<name>` (colons become `_`), `/sonicbin/chop/tension`, and `/sonicbin/chop/stepchange` (a pulse: 1, then 0 after 20 ms).

Port **7001** receives messages coming *back* from TouchDesigner: the Phase 7 loop, built step by step in `docs/touchdesigner_loop.md`. Its state comes out on port 7000:

| Address | Arguments | Meaning |
|---|---|---|
| `/sonicbin/coupling` | value `float` 0–1 | the master coupling in effect (0 when the loop is off); on change and every 2 s |
| `/sonicbin/td_link` | on `int` | 1 while `/td/...` values arrive, 0 once they stop; on change and every 2 s |
| `/sonicbin/damp` | wire `string` | e.g. `motion->density`: the damper just halved that wire because sound and image were chasing each other |

`piece`, `section` and `bits` are also repeated every 2 seconds (`state_resend_s`). A patch opened mid-performance catches up within 2 seconds.

---

### Evolution messages (the experiment)

| Address | Arguments | When |
|---|---|---|
| `/sonicbin/evo` | id `str`, generation `int`, fitness `float` | when an organism starts, with its sound; repeated every few seconds |

When a rewired regulator is back in its band: `/sonicbin/settle` (regulator name) on 7000 and a pulse on `/sonicbin/chop/settle` on 7002. Together with `/sonicbin/chop/stepchange` (the rewiring itself) this is the organism adapting: it changes its mind, then finds its footing.

On port 7002: `/sonicbin/chop/evo/id` (the id's number: g00217 → 217), `/sonicbin/chop/evo/generation`, `/sonicbin/chop/evo/fitness`, and `/sonicbin/chop/evo/new` (a pulse when a new organism starts).

### Family tree messages (the Lineage patch)

While the experiment runs, sonic-bin also sends the evolution's whole family tree on port 7000. It is sent when it changes, and in full every 30 seconds (`tree_resend_s` in `config.toml`) so a patch opened late catches up. It's paced at about 1,000 messages a second. Turn it off with `tree = false` under `[osc]`.

| Address | Arguments | When |
|---|---|---|
| `/sonicbin/tree/birth` | id, parent, parent2, generation `int`, fitness `float`, register, tempo, brightness, density, regularity, loudness (6 × `float` 0–1), status `str` | an organism is born; and every organism again in each full resend |
| `/sonicbin/tree/death` | id, status (`archived` = retired, `rejected` = failed its pre-listen) | an organism leaves the population |
| `/sonicbin/tree/fitness` | id, fitness `float` | its fitness changes (live reports, votes) |
| `/sonicbin/tree/vote` | id, `+1` / `-1` | a + or − key press for the organism playing |
| `/sonicbin/tree/playing` | id | a new organism starts sounding |
| `/sonicbin/tree/count` | n | start of each full resend |

`parent2` is empty unless the organism came from a crossover. The traits are the ones `sonic_bin/evo/tree.py` computes. The same code writes the test file `touchdesigner/lineage/test_lineage.tsv` (`python -m sonic_bin.evo.tree`).

### The monitor patch

`touchdesigner/` holds the script and shaders of the monitor visual. Top two-thirds: `glsl_history_pixel.glsl` (constant → feedback → GLSL Multi → null_history, 1280×480), the organism's life as a waterfall flowing up 20 px/s from the present: 8 lanes that light up when their layer hits, black rows for silence cuts, a white row when a new organism starts. Bottom third, the present, in the same 8 lanes: each hit drops a burst of lines from the boundary into its lane (you see it pass into the history), plus a step ruler (current step lit). Also: `script_sonic_callbacks.py` (Script CHOP after the OSC In CHOP on 7002; gathers the channels with safe defaults) and `glsl_monitor_pixel.glsl` (GLSL Multi TOP, 1080×1920 phone frame since 2026-12-02, uniforms uA–uE from the Script CHOP; the history is 1080×1280). Adaptation is visible too (after 2026-12-01; the script and shaders need uniform `uE` = rewire, settle on both GLSL TOPs): a rewiring tears the present sideways, lights every lane and leaves a dashed row in the history; settling straightens the lanes and leaves a dim row. The picture is a black-and-white field of thin vertical lines: denser with density, finer with brightness, brighter with level and hits, bent by tension, black on silence cuts, with a scanline sweep for each new organism, six sensor bars and the organism's id, generation and fitness.

## 4. Fine-tuning sync

sonic-bin already waits for the audio output latency. TouchDesigner adds its own delay on top: a frame or two of rendering plus the display. To nudge everything, set `visual_offset_ms` in `config.toml`:
- **Positive** (for example `+150`): visuals arrive later. Use this with **Bluetooth headphones or speakers**, whose real delay (about 150–250 ms) is larger than macOS and Windows report.
- **Negative** (for example `-20`): visuals arrive earlier, to make up for TouchDesigner's render time. This works up to about the audio latency (about 10 ms by default). Messages can't be sent before their sound has been computed.

To check sync: watch a pulse channel flash against the `test_pattern` clicks, which alternate left/right on every step. Adjust in steps of 10 ms.

---

## 5. Troubleshooting

- **Nothing arrives:**
  1. Check that **Active** is on and the port matches (7000 for the DAT, 7002 for the CHOP).
  2. Check that sonic-bin's terminal shows the right host.
  3. On another machine, check the firewall.
- **"Address already in use" in TouchDesigner:** another program has the port. Pick other ports in `config.toml` (`port`, `chop_port`) and in TouchDesigner.
- **Channels flicker or miss hits:** raise `pulse_ms`, or use the DAT callbacks, which see every single message.
- **Everything looks late or early by a constant amount:** adjust `visual_offset_ms` (section 4).
