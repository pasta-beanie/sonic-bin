# Self-regulation (Phase 6): the instrument that listens to itself

Pieces with a `TARGETS` block (now **homeostat** and **test_pattern_cyber**) listen to their own sound 25 times a second. They measure it, and move their own parameters to keep the sound near what they want. The design follows Ashby's homeostat: when a regulator fails for too long, its wiring changes at random until something works.

## The loop

1. **Sensors.** Each sensor reads the most recent sound, both the whole mix and each layer on its own, and reports a value from 0 to 1:

   | sensor | what it measures |
   |---|---|
   | `loudness` | level |
   | `density` | events per second; sustained chords don't count as events |
   | `brightness` | the spectral centre, on a log scale from 100 Hz to 10 kHz |
   | `roughness` | how dissonant the strongest partials are |
   | `silence` | how much of the recent past is near-silent |
   | `novelty` | how different the sound is from its recent average |

2. **Targets.** Each regulated sensor has a target and a tolerance band, set at the top of the piece.
3. **Effectors.** These are the parameters the piece allows to move, for example click probability, tone length, filter cutoff, delay feedback or chord level.
   - Each has a default, hard minimum and maximum values, and a maximum speed.
   - Limits are enforced in one place, `sonic_bin/cyber/effectors.py`.
   - Engine-level effectors (tempo, delay, filter, layer gains) also have absolute limits that no piece can widen. For example, delay feedback can never exceed 0.85.
4. **Regulators.** A regulator steers one effector to bring one sensor back into its band.
   - It acts in proportion to how far out the sensor is, plus a slow pull that builds up over time.
   - It ignores small errors, and only lets go once well inside the band.
   - Effector speed limits turn corrections into gestures over seconds rather than jumps.
5. **Step changes (ultrastability).** If a sensor is outside its band for too long (`ULTRASTABLE_AFTER_S`), its regulator is rewired at random, using the seed. Failure time builds while the sensor is outside its band and drains twice as fast while it is inside, so a regulator that fails *most* of the time still counts as failing, even though lively music keeps crossing the band (before 2026-12-01 any touch of the band reset it, and organisms almost never rewired):
   - another effector
   - a reversed direction
   - a stronger or weaker response

   These are the ruptures. Every one is logged and sent over OSC.
6. **Disturbances.** At a seeded rate, the controller deliberately knocks the system: a noise burst, a register jump, a forced silence, or a kick to an effector. The system never fully stops.
7. **Safety dampers.** If an effector sits at its limit for 30 s, or a regulator keeps overshooting back and forth, that regulator's gains are halved and the event is logged.

## Timing and determinism

The loop runs on the music's own clock. Tick *k* hears the sound up to sample T, and its corrections take effect exactly 200 ms of music time later. Live, ticks are computed in a separate control program, with its own Python, so it can never hold up the audio thread. It reads the sound from shared memory and works long before each result is needed. Offline, the same code runs inline. Audio blocks are split on the tick grid, and sustained tones compute their phase from absolute sample positions. So the same piece and seed behave identically live and offline, and at any audio block size. A live tick that arrives late is counted and logged. In two 10-minute live soaks, none were late.

## Keys

- **Z**: freeze. Every effector holds its value; press again to release.
- **X**: reset. Every effector glides back to the piece's defaults over 4 s.

## Making a piece self-regulating

At the top of the piece file, add a `TARGETS`, `EFFECTORS` and `REGULATORS` block. Optionally add `REWIRE_CANDIDATES`, `ULTRASTABLE_AFTER_S`, `DISTURBANCES_PER_MINUTE`, `DISTURBANCE_KINDS` and `SENSOR_SMOOTHING_S`. In the piece's code, read the moving values with `p.fx["name"]`, and the current disturbance with `p.disturbance["register"]`. `homeostat.py` is the reference.

## OSC

Sensor, target, effector, step-change and tension messages are listed in `docs/touchdesigner.md`. Phase 7: `/td/...` values from TouchDesigner (port 7001) shift the targets through coupling wires, see `docs/touchdesigner_loop.md` and `sonic_bin/cyber/coupling.py`.

## Checked by tests

`tests/test_cyber.py` covers:
- sensors on known signals
- settling into the target bands, and recovery after disturbances
- no effector ever outside its limits or faster than its speed, even with absurd gains and a disturbance every second
- step changes on time and reproducible for the same seed
- both dampers
- freeze and reset
- live thread mode identical to offline
- audio-callback cost
- the cyber code being off for pieces without `TARGETS`

## Audible adaptation (2026-12-01)

- **Every rewiring is heard.** Organisms choose the gesture (cut, revoice, throw) and its strength (at least 0.2), not whether there is one. A genome with `rupture = "none"` is given one from its seed.
- **Recovery is heard.** When a rewired regulator's sensor is back in its band, the organism plays a short clean tone on its `adapt` layer, at its own root in the 440–1760 Hz register. Patience running out stays silent.
- **Failure is counted honestly.** See step changes above: failure time drains instead of resetting.
- **Success is counted honestly too.** A new wiring "works" once its sensor has mostly stayed in band for 3 s (proof builds inside the band, drains outside), not at the first touch.
- **Own gestures are not sensed.** While a rupture or settle tone sounds (plus the 200 ms control delay and 1.5 s for the sensor windows), sensors hold their values, like saccadic masking in vision.

Struggle itself (tension) shows in the TouchDesigner monitor; the moment of change and the moment of settling are both audible and visible.
