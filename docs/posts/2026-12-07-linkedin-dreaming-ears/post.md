# LinkedIn post: Dreaming Ears (7 Dec 2026)

Carousel, in this order (1080 x 1350):
1. `1-dreaming-planetarium.png`: the 0.7 "planetarium" plate. The hook.
2. `2-heard-then-dreamed.png`: real session vs dreamed render, both as Ears heard them. The proof.
3. `3-lucid-hayloft.png`: the 0.9 "hayloft" plate. The furthest dream.

---

I built a listening machine that dreams.

sonic-bin is my generative ambient system. It breeds sound "organisms" on a Raspberry Pi and plays them as a living ecosystem. Ears is the part that listens: it records what sonic-bin plays and measures it. Spectrogram, brightness, how much energy sits in the low end, stereo width, how often notes start.

Dreaming Ears is the new piece. It takes one real listening session and mishears it on purpose, at five temperatures:

0.1 true-ish: a gritty rumble, like a lorry idling two floors below
0.3 nudged: an office block's air handling at night
0.5 drifting: a disused salt mine
0.7 dreaming: a planetarium after closing time
0.9 lucid: a hayloft in a summer storm

Claude writes each dream in words. sonic-bin turns the words back into sound. Then the real Ears listens to the render and checks which of the dreamed changes actually made it into the audio. The planetarium dream asked for less rumble and more light: Ears measured the brightness rising from 218 to 475 Hz and the low end falling from 67% to 41% of the energy.

Then I vote. A dream I like becomes a founder for the next generation of the breeding population.

What the votes show so far (evidence: 15 dreams, one listener, one day):
→ Every dream I disliked had shrunk the room: a dry tiled bathroom, the inside of a steel tank. Every dream I liked kept the wide hall.
→ A harsh score from Ears did not predict a no. A frozen glasshouse that Ears rated the harshest of its run still got a yes.
→ Claude's dreams beat the fixed bank of descriptions: 10 of 10 liked, against 3 of 5.

Why I find this interesting (speculation, not a claim about brains): one influential view in neuroscience is that perception is a controlled hallucination, where the brain predicts and the senses correct. Another is that dreams add noise to what we learned so we don't overfit to the day. Dreaming Ears is a toy with the same shape: a listener whose predictions are let off the leash, then checked against what it can actually hear. It is not a model of the brain. It is a way to find sounds I would never have thought to ask for.

Reading:
Anil Seth, Being You: A New Science of Consciousness (2021)
Erik Hoel, "The overfitted brain: Dreams evolved to assist generalization", Patterns (2021)

#GenerativeMusic #CreativeCoding #Neuroscience #AmbientMusic #SoundDesign

---

Alt text:
1. A dark plate titled "Dreaming", temperature 0.7: a star-filled dome over faint dashed rings, with the dream text "A planetarium after closing time..." below.
2. Two spectrograms. Top: 60 seconds of a live sonic-bin session, heavy rumble below 60 Hz. Bottom: the 20-second render of the planetarium dream, thinner low end and gliding lines between 1 and 4 kHz.
3. A dark plate titled "Lucid", temperature 0.9: a glowing barn outline in slanting rain over a hatched field, with the dream text "A hayloft in a summer storm..." below.
