# sonic-bin glossary

The words the code and its docs use for the musical ecosystem. Keep to them.

- **Organism**: one bred ambient genome (`evo/genome.py`), with all four parts in it.
- **Part**: one of an organism's four components: drone, pad, texture, accents (`evo/organism.py`).
- **Node**: one organism playing one part in the group.
- **Group**: the four nodes playing together on one soundscape, in one world (`nodes/group.py`). It plays on the audio thread and takes what it's handed at a bar line.
- **World** (also "style" in the code): the room the four play in, made of levels, weather, mode, bed, washes, bell and ceiling (`styles/`). A world never changes an organism. There is one, ambient, since 6 Dec 2026 (the four worlds were mixed into it; git tag `before-merge-worlds`).
- **Seat**: one part of the group: the node playing it, when it came in, its age and life, where it comes from, and the offer waiting for it (`nodes/group.Seat`).
- **Part world**: everything one part hears of its world: level, brightness, ceiling, throb and bell (`styles/base.PartWorld`, from `Style.for_part`).
- **Bed**: a field recording a world lays under a texture that brings none of its own.
- **Wash**: a Paulstretched bed on the drone's root that a world lays under the four.
- **World beds**: a world's bed and washes together, kept by `nodes/beds.WorldBeds`.
- **Key move**: a new drone's root is moved to the nearest related key (same, a fourth or a fifth) (`nodes/key.py`).
- **Audition**: hearing an organism, or any four, offline exactly as the live set would, in a world with config.toml's overrides (`evo/audition.py`). One organism plays all four parts together from the first bar (as judged); four come in as the live set brings them in. The pre-listen, clips, reviews, Ears, world renders, /sound, the Workbench, the steward and the voice lab all audition; nothing else builds a group offline (settings laid over the world, organisms not on disk, solo parts and the Group heard all go through it).
- **World loudness**: the level a finished render of a world is mastered to, a fixed number in the world (`styles/<world>.py` loudness; ambient: Ben's −18.8 LUFS, worlds without references −15). A new reference track never moves it by itself.
- **Pre-listen**: the breeder's audition of a newborn, scored by `evo/fitness.py`.
- **Offer**: a newcomer for one part, built on the main thread, which the group takes once that part is due. Offline, with no breeder, the group offers itself the next of its **candidates**: every newcomer arrives as an offer.
- **Silent part**: a part whose organism makes no sound in its world (the world turns it to −50 dB or under, or its own level is 0). The world says so and names what plays instead (`Style.silent`); a silent part takes notes but no votes, kick-outs or save votes, from Ben or a visitor (the rule is applied once, in `evo/verdicts.py`).
- **Reactions**: everything Ben does to the four from the page and keys (a Verdict, a save, a mute), taken by one module (`nodes/reactions.py`) that says which parts are heard, hands verdicts to `evo/verdicts.py` and marks each moment (`ears/moments.py`).
- **Verdict**: a judgement on one organism, Ben's from the habitat page (a + good / − bad vote, a note, a kick-out, or the votes it gets when its four are saved) or a visitor's from the radio (a Visitor verdict). Always sent by organism id, so it lands on the organism that was heard even if it has left since. One module takes them all (`evo/verdicts.py`): it applies the silent-part rule, keeps the notes and says whether a vote is **sent** (in the breeder's mailbox) or **counted** (the breeder has it). What a vote weighs is the taste model's, not its. Mute is not a verdict; a dream desk + / − is not either (it decides whether a dream becomes a founder).
- **Saved combination**: the four plus their world and chord, saved with S and loaded with L (`nodes/combos.py`). One queued to load is **pending**.
- **Console**: the main thread's one way to reach the group (`nodes/console.py`).
- **Mailbox**: the one way to send the breeder messages (`evo/mailbox.py`).
- **Breeder**: what breeds the population, the Pi by default (`evo/breeder.py`).
- **Pi link**: the one way the Mac reaches the Pi (`tools/pi_link.py`): where things are there (the repo, the nursery's population), a command, a file put whole, a Python script in the Pi's repo, a pull. The sync, founders, dream sends and the dream steering all go through it. Its stand-in, a local folder, takes the same commands in tests. What the population's files are called stays with the population and the mailbox.
- **Synth dream**: a Dreaming Ears dream that brings its own temporary instrument instead of organisms and a world (`dreaming/synth.py`): source (how it's excited) → body (what it's pushed through) → time (when it sounds), voices meeting in one room or none. It becomes a founder only by riding on a host organism as a **synth gene**.
- **Dream desk**: the Pi's private page since 7 Dec (http://raspberrypi.local:8770/, `dreaming/desk.py`): it holds only dreams the Mac sent (`send-dreams`). Ben's + makes a dream a founder (with his comment), − drops it; each vote stands after a minute.
- **Synth gene**: an organism's optional `[synth]` table (`evo/synth_gene.py`): a synth dream's recipe and a level. The organism renders it once (cached) and loops it as a bed on the texture's layer; the breeder nudges the recipe's numbers inside synth.py's ranges, and crossover passes it on with the texture. Genomes without one play as before.
- **Archetype**: one way for a synth dream's sound to exist (a struck object, a bowed wire, a breaking clock, rhythm into pitch, a howl, a motif, a hybrid of three others...), whose settings widen with temperature (`dreaming/sketch.py`).
- **Chain**: synth dreams where each is misheard from Ears' account of the one before (`sketch --chain`).
- **Spread**: how many distinct sounds a set of renders holds, from level-free Ears profiles; closer than 1.5 counts as one sound (`dreaming/spread.py`).
- **Radio**: sonic-bin for anyone, at https://bnsh.io/sonic-bin/ since 7 Dec 2026 (`evo/radio.py`, `docs/radio.md`). The Pi renders fours and the page plays them one after another with a crossfade. Its server (`sonic-radio.service`, 127.0.0.1:8771) is reached only through the Cloudflare tunnel at radio.bnsh.io.
- **Four** (radio): one 90 s MP3 of four living organisms, one for each part, picked as the live set picks its opening four and auditioned together in the world, kept from after the opening build. One is made every 40 minutes, none above 68 °C; 10 are on air.
- **Visitor**: a listener on the radio, known only by a salted hash of their address. Their votes are by `visitor`.
- **Visitor verdict**: a visitor's + / − vote or note on one organism of a four. Given through `evo/verdicts.py` like Ben's (by `visitor`): a vote goes straight to the nursery's inbox and moves fitness like Ben's; in the taste model visitors weigh 0.5 and all count as one voter (`evo/taste.py` VISITOR_WEIGHT). Visitors can't kick (off since 7 Dec; the kicks given before stay as −2 votes that retired nothing). A silent part takes notes only.
- **Visitor notes**: what visitors write under organisms, kept in the population's `visitor-notes.jsonl` on the Pi and pulled back to the Mac. `/notes` shows them in a section of their own; they are never published.
