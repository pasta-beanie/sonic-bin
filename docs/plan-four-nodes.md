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

- **What each node must keep steady:** its share of the whole, in loudness and in busyness. For example, it must stay between 10 % and 45 % of the total. Each layer is already measured on its own, so this needs no new listening.
- **How nodes influence each other:** each node has one intensity knob. The other nodes push on it, each with its own weight. Some pushes make room ("when bass gets busy, texture backs off") and some follow ("when melody rises, harmony brightens"). A node that arrives gets random weights, exactly like the stepping switch in Ashby's machine.
- **"Too much for the group" = swap.** A node that stays outside its bounds for too long, dominating or vanishing, is swapped for a new organism of the same role. The group settles when all four stay inside their bounds. That is the steady music.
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

## What happens to today's organisms

- They are split by layer into four role pools, keeping their lineage. Kick layers go to the pulse, bass to bass, drones and chords to harmony, blips and arps to melody, and clicks, noise and trains to texture.
- The per-organism thermostats, sections and inner rewiring are not used in this mode. That removes a lot of machinery.
- The current mode stays exactly as it is until the four-node mode has proved itself.

## The window

The four nodes sit around the pulse. Each shows its share (with its bounds), its organism and how long it has lasted. Lines between nodes show the pushes. The window also shows the melodic score against its threshold, the current chord and tempo, and the swaps as they happen. Keys: save combination, and like or dislike a node.

## TouchDesigner (after stage 3)

The picture pushes on the group, not on one organism. Four nodes map neatly onto visuals, for example four bands around a central beat.

## Stages (each ends with you listening, Ears and the numbers)

1. **Sound:** the central pulse plus four slots on one shared chord, filled by hand from the role pools, in IDM. No pushes or swaps yet. Check: does it sound like one piece rather than four? *Built 3 December:* `python3 run.py nodes`; who plays where is in config.toml `[nodes]`, and `python -m sonic_bin.nodes.group pools` lists the candidates.
2. **Melodic score and earned chords.** Check: does the score agree with what you and Ears hear? How often does the chord change? (Your aim: about every 5 minutes when things go right.) *Built 3 December:* every bar, the bass and melody notes of the last four bars are scored on the four parts above (IDM leans on figures and the pulse). The chord moves on, at a 4-bar line, once the score reaches a threshold that starts out of reach and falls the longer the chord holds: a group scoring 0.72 earns it after 5 minutes, a better one sooner, one scoring 0.5 after 9 minutes, and the threshold reaches zero at 18 minutes, so no group is stuck. Measured: 16 random IDM groups scored 0.66-0.77, steady within each group. Your starting group changed chord at 5.4, 10.9 and 15.5 minutes. Limit: today's melodies all move in steps (they run along their own notes), so 'moves like a melody' barely tells groups apart; figures and the pulse do.
3. **Pushes, swaps, tempo.** Check: does the group settle? How many swaps per 10 minutes? Does it stay musical between swaps? *Built 3 December:* each node's share (half loudness, measured from its own sound; half busyness) must stay between 10 % and 45 %. Each node has one knob (up to 6 dB louder or softer, and twice or half as many notes); every bar every node's distance from an even share pushes on every knob through random weights, its own included, as in Ashby's machine. A node out of bounds too long (16 bars; pitched nodes 8-24 by the melodic score) is swapped for the next organism of its role and arrives with new weights. Who goes: a node above its bounds; when a node is drowned out with its knob all the way up, the loudest; a node that fades otherwise goes itself. The pulse never goes. If the whole group stays outside 12-21 notes a second, the tempo moves 2 bpm every 8 bars, within 120-170. Measured over 20 minutes, 10 random groups: 0-4 swaps each (median 3), most of them in the first minutes while a group finds its balance, and 3-5 chord changes. Your starting group balanced at once and kept its five organisms for 20 minutes.
4. **The four-node window, saving combinations, and styles.** Stages 1-3 are built in IDM. Ambient and chip are added here, which shows whether styles really sound different.
5. **Evolution switches over:** role pools bred and judged by how long organisms last in groups, the melodic score and your saves. Only if stages 1–4 work.

## Taste questions for you

1. ~~Are the four roles right?~~ Decided 3 December: bass, harmony, melody, texture.
2. Is the pulse heard as a beat, or is it only the clock?
3. ~~How often should a chord change?~~ Decided 3 December: about every 5 minutes when things go right.
4. ~~Which styles first?~~ Decided 3 December: IDM, ambient, chip.
5. A settled group keeps its organisms as long as it stays in balance (Ashby's homeostat holds still until disturbed). Is that right, or should a node also tire after a while, so the group keeps renewing itself?
