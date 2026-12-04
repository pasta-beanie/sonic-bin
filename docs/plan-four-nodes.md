# Plan: sonic-bin as four nodes around a pulse (draft for your OK, 3 December 2026)

## The idea in your words

"Like the original homeostat, sonic-bin is four nodes. Each node is an organism that is really good at one type of sound. The nodes influence each other and together try to maintain homeostasis by making steady music. If one node gets to be too much for the group, it's swapped out for a new one. I can save my favourite combinations. The pulse is a central node that runs through all four, working as a clock. Pitched nodes follow the same chord, and that chord can change over time. There's a melodic score: the higher it goes, the more favourable. When the melodic score reaches a threshold, the nodes can change chord. Tempo is a factor in keeping the balance."

Why: tonight's watch showed organisms fighting themselves. Each organism is a whole piece whose sections pull its sound one way while its own thermostats hold one target. 11 of the 16 living organisms do this, so they spend much of their time stuck at their limits. In this design the balance lives *between* organisms, as it did in Ashby's homeostat.

## The shape

```
                 melody
                   |
        bass --- PULSE --- harmony
                   |
                texture
```

- **The pulse (centre, never swapped).** It is the clock: one tempo and one grid that every node plays on. It is also heard, as a steady beat (it grows out of phase 8's pulse). The group can nudge its tempo, slowly.
- **Four nodes, one organism each, one kind of sound each.** Suggested roles (yours to confirm):
  - **bass**: low, pitched, follows the chord root
  - **harmony**: sustained chord tones (pads, drones)
  - **melody**: the line on top
  - **texture**: unpitched detail (clicks, noise, trains) that carries the intricate rhythm
- **One shared chord** for every pitched node. It comes from the chord moves and voice-leading already in sonic-bin. What's new: the chord changes when the music earns it, not on a timer (see the melodic score).

## How the group keeps its balance (the homeostat part)

*Changed 3 December, at your suggestion: energy replaces the share bounds.*

- **What each node must keep steady: its energy** (0 to 1). Playing costs energy, more the bigger the node's share of the whole sound (half loudness, measured from its own sound; half busyness). A node that takes over tires first. Resting brings energy back.
- **Play or rest, decided on the pulse.** Every bar each node looks at its urge: its energy, plus the group's motion through its own wiring. Some nodes are wired to play into the motion, others to fill the quiet. It rests when the urge falls low and comes back when it rises again. A rested node always comes back. While playing, a fresh node plays fuller and a tired one softer and sparser (up to 6 dB, and twice or half as many notes).
- **Motion** is the group's note activity. While TouchDesigner is linked, the picture's motion blends in as far as the loop's coupling allows. When the link drops, the picture's part fades out over a few bars and the group goes on by ear. Nothing is reset.
- **Drained = replaced.** A node whose wiring keeps it playing while it stays empty is replaced, on the next bar line, by the next organism of its role, with new wiring (Ashby's stepping switch). The other three keep playing. The melodic score buys the pitched nodes patience. The pulse never rests and is never replaced.
- **Tempo as part of the balance:** if the whole group stays too busy or too sparse for a while, the pulse eases its tempo down or up, by small steps only.

## The melodic score

One number from 0 to 1, counted from the notes the pitched nodes actually play. We know every note's pitch and time, so nothing is guessed. Four parts:

1. **Fits the chord:** how many notes land on chord tones, counting strong beats more.
2. **Moves like a melody:** mostly steps and small leaps, with a big leap usually followed by a step back, inside a singable range.
3. **Repeats with variation:** short figures come back, the same or shifted, rather than random notes.
4. **Lands on the pulse:** notes sit on the clock's beats and subdivisions.

How it's used:
- **Favourable:** a node that lifts the score is favoured. It's less likely to be swapped out and more likely to be bred from.
- **The chord is earned:** when the score stays above a threshold for a few bars, the group moves to the next chord. Right after a change, notes that fitted the old chord no longer fit, so the score dips. The nodes find the new chord and the score climbs, so tension and release come out of the loop itself.
- **Never stuck forever:** the longer a chord has held, the lower the threshold slowly gets, so a struggling group still moves on eventually.

## Saving combinations

One key saves the current four (plus tempo and chord) as a favourite you can return to. The swaps keep things fresh, which suits your "boring the second time" taste. Saves are also the strongest taste signal evolution gets.

## Styles: choosing what to listen to (your addition)

You pick a style, such as IDM or ambient, and the whole group plays in it. A style is a property of the group, not of one organism: the same clicks can belong in IDM or in ambient, depending on what's around them and the tempo. So a style is a small set of settings, one short block each:

Your choice (3 December): **IDM, ambient and chip**.

| | IDM | ambient | chip |
|---|---|---|---|
| pulse | heard: a detailed, syncopated beat | the clock only, or a soft heartbeat | heard: a tight, simple kick and snare grid |
| tempo | about 120-170 | slow, or barely felt | about 120-160 |
| who leads | texture and melody busy, bass tight | harmony wide and long, texture sparse | melody and fast arpeggios on square and pulse waves, bass bouncing |
| chord changes | when the melody earns them | slower, longer holds | when the melody earns them, and often |
| melodic score leans on | rhythm and figures that come back | chord fit and long, smooth lines | catchy figures that come back, clear chord fit |

- **Which organisms can play in a style:** each one is measured (how fast and dense it is, sustained or percussive, how bright). sonic-bin already sorts organisms into five "niches" this way, so this extends that. You can also tag one by hand while it plays. Your tag always wins.
- **Each style keeps its own pools and lineage,** so breeding IDM doesn't water down ambient.
- **Saved combinations are filed under their style.** Picking a style can start from one of your favourites in it.
- **Choosing:** a key in the window cycles styles, and the style's name is sent to TouchDesigner too, so the picture can follow.

*Built overnight 4 December:* the key is Y (page or terminal), on the next 4-bar line, and `/sb/style` carries the name. The pools are a filter over the one population (your choice of one breeder): a style's pool is the living organisms whose part fits it, and its lineage is the line of newcomers it brings in (IDEAS 44 asks whether you want separate populations). *Your answers, 4 December:* chip only for now (`styles_on`); each style its own population, so chip breeds in evo/styles/chip/, seeded from evo/'s living that fit it, keeping only offspring that fit (IDEAS 46). Saves go to evo/combos/<style>/; Y then L starts a style from its newest favourite.

## Evolution: newcomers from evolve mode's breeder (4 December)

*Your idea, and your choice not to grow a second evolution system:* the four-node mode uses the same breeder and the same population as `python3 run.py evolve` (evo/genomes, your votes, bookmarks and family tree). No separate pool.

- **The evolution rate** (0-1, config.toml `[nodes] evolution_rate`, and the slider at the bottom of the habitat page) sets only how long an organism lives, in bars of the pulse: from about 1,500 bars at the slow end (most of a set, 45 minutes at 130 bpm) to 48 at the fast end (about three phrases, 90 seconds), on a curve, so the middle is about 270 bars (8 minutes). Each arrival lives up to 25 % longer or shorter, so the four don't leave together. Breaths, phrases, energy, chords and tempo are the same at every rate.
- **Lifespan:** an organism that has lived its life out leaves at the end of its next rest. Its newcomer starts where it would have come back in, so nothing is cut off.
- **Depletion** works as before (32-bar window, at every rate). Measured 4 December: by ear alone it practically never happens (11 groups x 20 minutes, the lowest 32-bar average was 0.37; the line is 0.3), because resting refills energy. A still TouchDesigner picture can drain a node (the harmony after 6 minutes). So the lifespan turns the generations over, and the picture adds pressure.
- **The newcomer** is chosen the way evolve mode chooses its next organism: the newest unheard offspring half the time, else fitter and liked ones likelier. It must be living, have a part for that node, play it differently from the one leaving (most offspring change parts a node doesn't play), and not already be playing elsewhere in the group. It is built on the main thread when the node is due, never on the audio thread.
- **Nothing ready, nothing cut:** if no organism qualifies, the old one plays on and tries again at its next rest (or bar, if depleted).
- **Every part stays alive in the population:** trimming the population back to 16 never retires one of the last three players of a part (bass, harmony, melody, texture), unless there is no one else to retire. This changes evolve mode a little too: it now keeps a few bass and drone organisms alive. (On 4 December the 16 living were melody 16, texture 16, bass 4, harmony 1.)
- **The habitat shows** under each organism its generation and parents, and for its first 16 bars whom it replaced and why (lifespan or depleted); the strip marks each newcomer with its reason; D lists lifespans, generations, parents, ready newcomers and the replacements with reasons.
- `[nodes] evolve = false` turns the breeder off in this mode: everyone plays on.

## What happens to today's organisms

- They are split by layer into four role pools, keeping their lineage. Kick layers go to the pulse, bass to bass, drones and chords to harmony, blips and arps to melody, and clicks, noise and trains to texture.
- The per-organism thermostats, sections and inner rewiring are not used in this mode. That removes a lot of machinery.
- The current mode stays exactly as it is until the four-node mode has proved itself.

## The window

The four nodes sit around the pulse. Each lights only when it plays and shows its energy, whether it is playing, resting or new, and its organism. The window also shows the melodic score against its threshold, the current chord and tempo, and the swaps as they happen. Keys: save combination, and like or dislike a node.

*Built 3 December, as a web page (your choice, to save resources):* `python3 run.py nodes` serves the habitat itself (Python's built-in web server, this Mac only, http://127.0.0.1:8765/) and opens it in your browser instead of the pygame window. The other modes keep the pygame window.

- **Centre:** the pulse. Its core lights on its own hits, a ring ripples out on every beat (stronger on the bar's first), a dot runs around the clock step by step, and the outer arc is the group's motion.
- **Around it:** melody (top), harmony (right), texture (bottom), bass (left). An organism glows softly while it plays and flashes on each note; resting, it goes dark with a dashed outline. Its ring is its energy (amber while it is new, for its first 16 bars). Below: role, organism, playing / resting / new and energy.
- **Strip:** the last minute. Faint bands where each organism was playing, a tick for every note, chord changes and newcomers marked.
- **Top:** chord, melodic score against its threshold, replacements; on the right "TD off · audio only", or the link and the picture's weight while TouchDesigner is linked.
- **D (or the details button):** exact energy, its 32-bar average, urge, wiring, knob, share, motion from the notes and from the picture, score parts, replacements, the TD link and the stream.
- **Keys in the page:** space play/stop, C TD loop, [ ] coupling, P panic. The terminal keys work as before.
- **Cost, measured:** a full redraw takes 0.07 ms (about 0.2 % of one core at 30 frames a second); sonic-bin itself used the same CPU with and without the page open (8-9 % of one core for the whole silent engine). The pygame window cost 20-35 %, and 87 % full screen on the big monitor.

*Redrawn 4 December, as a cyber ecosystem (chip only):* the same page, the same keys and the same data, drawn as a living colony. On the left, the colony: one card per organism with its state, energy, urge and a like and dislike button (one vote, sent to that organism's population). In the middle, the field: the organisms drift slowly around the pulse, joined by mycelium, and send packets down their tendrils on the beat; chord changes and newcomers send a shockwave, notes throw spores, and the chaos (a logistic map fed by the motion, chord changes and swaps) makes the tendrils crackle. Under it, a scope of the four parts summed. On the right, the vitals: chord and how long it has held, the melodic score against its threshold, the tempo inside the chip range (120-160), motion and chaos, and the succession. The page draws 60 times a second while something is heard, about 10 when quiet, and nothing in a hidden tab; with reduced motion turned on in macOS it keeps the notes' flashes and drops the drift, ripples, crackle and shockwaves. Measured: a full redraw takes about 0.1 ms (0.16 ms with every effect at once), and sonic-bin used about the same CPU with and without the page open.

## TouchDesigner (after stage 3)

The picture pushes on the group, not on one organism. Four nodes map neatly onto visuals, for example four bands around a central beat.

## Stages (each ends with you listening, Ears and the numbers)

1. **Sound:** the central pulse plus four slots on one shared chord, filled by hand from the role pools, in IDM. No pushes or swaps yet. Check: does it sound like one piece rather than four? *Built 3 December:* `python3 run.py nodes`; who plays where is in config.toml `[nodes]`, and `python -m sonic_bin.nodes.group pools` lists the candidates.
2. **Melodic score and earned chords.** Check: does the score agree with what you and Ears hear? How often does the chord change? (Your aim: about every 5 minutes when things go right.) *Built 3 December:* every bar, the bass and melody notes of the last four bars are scored on the four parts above (IDM leans on figures and the pulse). The chord moves on, at a 4-bar line, once the score reaches a threshold that starts out of reach and falls the longer the chord holds: a group scoring 0.72 earns it after 5 minutes, a better one sooner, one scoring 0.5 after 9 minutes, and the threshold reaches zero at 18 minutes, so no group is stuck. Measured: 16 random IDM groups scored 0.66-0.77, steady within each group. Your starting group changed chord at 5.4, 10.9 and 15.5 minutes. Limit: today's melodies all move in steps (they run along their own notes), so 'moves like a melody' barely tells groups apart; figures and the pulse do.
3. **Energy, rests, replacements, tempo.** Check: does the group settle? How often is someone replaced? Does it stay musical? *Built 3 December, then rebuilt the same night on your energy idea* (see the homeostat section above). Each node starts full; playing costs 0.05 a bar at an even share (more for a bigger share), resting gets back 0.1 a bar. A node rests when its urge falls below 0.25 and plays again above 0.7; its wiring to the motion is random within +-0.5, so a rested node always comes back. A node whose energy averages below 0.3 over its last 32 bars (pitched nodes: 16-48 bars by the melodic score) stays depleted and is replaced. Motion is the group's notes against 5-12 notes a second, which is also the tempo rule's range (2 bpm every 8 bars, within 120-170). Measured, 10 random groups over 20 minutes, by ear alone: usually 2-3 of the 4 play (your group: phrases of 7-9 bars, rests of 5-6), the pulse almost never alone (0-6 % of bars), 3-4 chord changes, and nobody stays depleted (lowest 32-bar average 0.31; a typical node sits near 0.45). Your group: no replacements in 20 minutes, chords at 5.0, 10.3, 14.4 and 18.9 minutes. With a still picture linked from minute 5 to 15, the two nodes wired to fill the quiet (harmony, texture) played themselves out and were replaced three times, then the group settled; after the link dropped it went on by ear. Ears: it breathes, each node in and out every 10-20 seconds, sparser (6 notes a second, was 10.5) and more repetitive in its overall shape. *Tried and dropped:* replacing a node that rests most of its bars (it replaced the loud bass again and again, because a loud role always tires first, and the churn drove the tempo to 170).
4. **The four-node window, saving combinations, and styles.** Stages 1-3 are built in IDM. Ambient and chip are added here, which shows whether styles really sound different. *Built overnight 4 December (docs/morning-2026-12-04.md):* `STYLES` now holds idm, ambient and chip, each one block of settings (tempo range and start, chord hold, pulse, score weights, levels, note counts and lengths, waves, a bouncing bass), any part changeable in config.toml `[nodes.styles.<name>]`. Ambient: 60-84 bpm from 72, a kick every other beat 10 dB down, chords held at least ~8 min, notes 2-4 times longer, melody on sine. Chip: 120-160 bpm from 140, kick on every beat and a snare on 2 and 4, a 25 % pulse-wave melody, a square bass that jumps an octave every other note, chords free to move after ~2 min; its squares are band-limited (13-17 dB less aliasing). Y (page or terminal) moves to the next style on the next 4-bar line. Which organisms play in a style is measured from each part's genome (notes a second, sustain, brightness); a hand tag in evo/style_tags.toml wins, and newcomers must fit the style. One population and one breeder, as you chose: a style's pool is the living that fit it (ambient: 4 bass, 1 harmony, 10 melody, 13 texture players; chip: 4, 1, 14, 10). Ears, your group, same seed, 3 min each: 10.0 / 2.8 / 20.4 onsets a second, mean tone length 0.23 / 0.88 / 0.22 s, mean centroid 347 / 360 / 739 Hz, high band 0 / 0 / 9 %. Saving: S or the page's button writes evo/combos/<style>/<time>.toml (the pulse and the four, tempo, chord, style) and gives each of the four 2 votes; L plays the newest save of the style from the next 4-bar line, then older ones in turn. TouchDesigner gets its own small set in this mode (docs/td_quickstart.md section 6).
5. **Evolution switches over:** role pools bred and judged by how long organisms last in groups, the melodic score and your saves. Only if stages 1–4 work. *Started 4 December, differently:* not separate role pools but evolve mode's own breeder and population feeding the nodes (see the evolution section). Judging organisms by how they do in the group (live reports, votes per node) is not built yet.

## Taste questions for you

1. ~~Are the four roles right?~~ Decided 3 December: bass, harmony, melody, texture.
2. Is the pulse heard as a beat, or is it only the clock?
3. ~~How often should a chord change?~~ Decided 3 December: about every 5 minutes when things go right.
4. ~~Which styles first?~~ Decided 3 December: IDM, ambient, chip.
5. ~~Should a node tire?~~ Decided 3 December: yes. Each node has an energy reserve: it plays, tires, rests and comes back, and one that stays drained is replaced.
