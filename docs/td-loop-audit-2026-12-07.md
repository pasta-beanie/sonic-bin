# TouchDesigner loop audit: how far the picture changes the sound

7 December 2026, 20:45. Live set running (`run.py nodes`), curl-noise picture in
`td/loop5.toe`, loop on, coupling 1.00.

## In one line

The picture changes one thing only: how often the accents (the bells and plucks) play, between
half and twice their own rate. Nothing else in the sound listens to it, and the accents do not
feed the picture, so the loop is not closed yet.

## The path, as the code has it

1. TouchDesigner's `sonicbin_loop` component measures the picture and sends four numbers to
   port 7001: `/td/brightness`, `/td/motion`, `/td/edges`, `/td/colour`.
2. sonic-bin reads each one against its own last two minutes (`sonic_bin/cyber/coupling.py`):
   0.5 means "as usual", 1 "far more", 0 "far less". A full swing needs the raw value to move by
   at least 0.05.
3. Only motion is passed on (`sonic_bin/app.py:248`), together with a weight: the coupling while
   TouchDesigner is linked and the loop is on, otherwise 0.
4. The four nodes turn that into one number, "activity" (`sonic_bin/nodes/group.py:248`):
   2 to the power of 2 x (motion - 0.5) x weight, gliding over about 5 s.
   - coupling 1.0: x0.5 to x2
   - coupling 0.5 (the config default): x0.71 to x1.41
5. Activity multiplies the accents' note rate (`sonic_bin/evo/organism.py:389`). That is its
   only use.

## What does not listen

- The drone, the pad and the texture.
- Chord changes, the slow swell, swaps and breeding.
- Brightness, edges and colour: received, shown on the page, used by nothing.
- The three "wires" on the page (motion to density, edges to roughness, edges to novelty) still
  show a shift, but since evolve mode was retired (5 Dec) nothing applies it. They are display
  only.

## Measured live (75 s of sonic-bin's status, 60 s of raw motion from TouchDesigner)

| What | Low | Middle | High |
|---|---|---|---|
| Raw `/td/motion` from the picture | 0.015 | 0.035 | 0.094 |
| Motion as sonic-bin reads it (0.5 = usual) | 0.00 | 0.86 | 1.00 |
| Activity (accent rate multiplier) | 0.61 | 1.76 | 1.99 |

- The raw motion's usual range (10th to 90th percentile) is 0.037, under the 0.05 floor, so
  small wobbles in the picture already read as full swings. Motion sat pinned at 0 or 1 for 51 %
  of the sample: it behaves more like a switch than a dial.
- The middle of 0.86 is because the picture had just become busier (the pad came in and
  lengthened the trails). The two-minute memory will pull that back to 0.5: a lasting change
  pushes for about a minute and then becomes the new usual.
- The accents were audible 4 % of the time. The playing accent organism runs at roughly 3 notes
  a minute on its own, so at activity 1.76 the picture adds about 2 notes a minute.

## What that means (my reading, not a measurement)

- The effect is real but small: a few more or fewer bell notes a minute, in the quietest layer.
  I would not expect a listener to notice the picture's hand in the sound.
- The loop is one-way in practice. The picture follows the texture, pad and drone levels and
  the swell, none of which the picture can change. The one thing the picture does change, the
  accents, is not mapped onto the picture (`sb/node/accents` and `/sb/accent` are unused in the
  TouchDesigner patch). So sound moves picture, picture nudges accents, and it stops there.

## Update, 21:00: the loop is closed

Each accent note now blooms in the picture, in `td/loop5.toe`:

- `sb/node/accents` (the accents' level) rises at once and falls over 3 s (`select_accent`,
  `lag_accent`, `math_accent`, `null_accent`).
- It multiplies the dye injected into the picture (`level_seed_in` opacity): up to x4 at the
  default `accent_bloom` of 0.5, a new 0 to 1 channel in `ctrl_params`. 0 turns the bloom off.
- So the circle is: accent note, bloom of new dye, more motion in the picture, sonic-bin reads
  the motion, accents come more often.

Measured:

- One fake accent sent to TouchDesigner only: raw motion rose from 0.02 to 0.09 within a second
  and stayed raised for about 6 s. What looked like real notes later took it to 0.18.
- Three minutes of the closed loop at coupling 1.0: activity averaged 1.5 to 1.7 for the first
  minute, then settled to 0.7 to 1.1 as sonic-bin's two-minute memory took the blooms as the new
  usual. 12 accent notes in 180 s, never more than 2 in any 20 s. No runaway.

My reading: the loop now feeds itself but is held by two limits that were already there, the x2
cap and the two-minute memory. It is still only the accents that hear the picture.

## Update, 21:40: all four hear the picture

Built in `sonic_bin/nodes/group.py` (`_picture`), live only. Offline sound is unchanged (the
regression render matches), so breeding and renders are not affected.

| Component | Hears | What it does, at full coupling | How fast |
|---|---|---|---|
| Accents | motion | notes x0.5 to x2 as often (as before) | ~5 s |
| Texture | edges (detail) | clouds x0.5 to x2 as often | ~5 s |
| Pad | brightness | its brightness -0.2 to +0.2 | ~10 s |
| Drone | motion | its level -2 to +2 dB | ~20 s |

The sizes are first guesses, not measured against Ben's ear yet. Colour is still unused.

In `td/loop5.toe` the old analysis patch sent brightness as 0 for this dark picture (its range
was hand-set for an older, brighter one). Its range is now 0 to 0.2 of mean luminance.

Each of the three closes its own circle through the picture: the pad's level sets the trail
length (so brightness), the texture's level sets the push (so motion and detail), the drone's
level sets the size of the swirls.

Measured live after a restart (3 minutes, coupling 1.0):

| What | Low | Middle | High |
|---|---|---|---|
| Accent rate multiplier | 0.62 | 1.21 | 1.91 |
| Texture cloud multiplier | 0.63 | 1.33 | 1.90 |
| Pad brightness shift | -0.12 | +0.06 | +0.16 |
| Drone lift (dB) | -1.0 | +0.6 | +1.3 |

- All three picture readings (motion, edges, brightness) rose and fell together: high for the
  first 90 s (0.7 to 0.85), usual at 2 minutes, low by 3 minutes (0.2 to 0.35). So the four
  swell and settle as one slow breath, not independently. My reading: this picture gets busier,
  more detailed and brighter all at once, so three channels carry roughly one signal.
- The pad organism playing at the time read -63 dB (the world's wash was standing in for it), so
  the pad's brightness shift was probably not audible in this sample.
- No warnings, link held.

## Open questions for the next step

- Should colour mean something?
- Are the sizes right to the ear (texture x2, pad 0.2, drone 2 dB)?
- The log shows the link dropping and returning within a fraction of a second, twice. Cause not
  found; it may be TouchDesigner stalling for a frame while being inspected.
