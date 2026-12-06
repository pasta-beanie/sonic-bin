# Kinds of ambient music, and how Ears would hear them

Web research, 6 Dec 2026 night, at Ben's request: "look up different types of ambient music, learn as much as you can about them and relate them to Ears." Sources are at the end; most are encyclopedias, reviews and production guides, so the descriptions are interpretive.

## The kinds

| Kind | What it is | Ears signature we'd expect | What sonic-bin can borrow |
|---|---|---|---|
| **Eno's ambient** (Music for Airports, 1978) | Tape loops of different lengths, played out of sync, so they combine in ever-new ways; slowed to half speed (an octave down). Simple material, a "system" instead of a score. | Low onset rate, no beat (regularity ~0), high repetition at short lags but no exact repeat at long ones. | Variation without new material: give each voice its own cycle length, chosen so the cycles never line up (texture cloud period, accent rate, swell, chord). The mix then never repeats exactly. |
| **Drone** | Sustained tones that change very slowly; minimalist roots (1960s New York). | Long steady partials, timbral motion small, flatness ~0, very low onsets. | Our drone already is one. The music is in slow change *inside* the tone: filter movement, overtones fading in and out over minutes. |
| **Dark ambient** (mid-1980s, post-industrial) | Ominous, droning; low rumbles, machine noise, field recordings, dissonant or unresolved minor harmony, reverb used as composition. | Low centroid, a big sub/low share, some noise (flatness up), minor modes; rumble under 60 Hz. | Ben's taste sits here: the rumble floor, minor-ish modes (aeolian, dorian), field recordings. Production advice: heavy reverb on low sounds, *lighter* reverb on high textures (they turn harsh), filter automation for movement. |
| **Isolationism** (early 1990s; Thomas Köner, Lull) | Very quiet, slow, "the sound of absence"; polar landscapes; unease rather than comfort. | Very low level and density, long quiet stretches, a huge loudness range. | Rest: let parts drop out for minutes. Silence and near-silence as contrast make what comes back new. |
| **Lowercase / microsound** (Steve Roden, c. 2000) | Extremely quiet, barely-perceptible sound; tiny textures for close listening. | Very low level, high-frequency detail at low level, sparse micro-onsets. | Not our goal (Ben wants a bed to relax in), but it shows high detail can work when it is *very* quiet: the problem tonight was level and steadiness, not high frequencies as such. |
| **Space ambient** | Cosmic scale, vastness, a meditative journey. | Wide stereo, long reverb, slow swells. | Ben's best moment measured exactly this: the widest image (0.41) and the biggest swell (1.0). |
| **Orchestral drone** (Stars of the Lid) | Slow, classical-sounding drones, no drums or voices; influences Pärt, Górecki, Bryars. | Long harmonic partials in the low-mid, slow swells, consonant intervals. | Bowed or brass-like sustained tones in the low-mid could be the darker pad that replaces the muted saw. |
| **Decay** (Basinski, The Disintegration Loops) | Short loops in reverb and delay, slowly degrading as they repeat. | Repetition that slowly falls apart; timbral motion over many minutes. | A slow process applied to a sound over its life: an organism could darken, thin or crumble over its minutes instead of being swapped every 25 s. |
| **Arctic / atmospheric** (Biosphere, Substrata, 1997) | Cold, mountains, glaciers, running water. | Field textures (water, wind), low-mid pads, sparse. | Field recordings as the texture itself (water, wind), not only under it. |
| **Pop ambient** (Gas, Kompakt) | Ambient textures with the slow pull of techno repetition, sometimes new age. | A faint underlying pulse. | Not for us: Ben rejected a pulse in ambient. |

## What the research says about *why* some sounds annoy (this explains tonight)

1. **The ear is most sensitive between 2 and 5 kHz** (equal-loudness contours, ISO 226; mainly the ear canal's resonance). A steady tone at 3 kHz sounds much louder than its level in dB says. Every texture Ben called "too high" put steady tones there: 3.5 kHz (a00701), 3.9 kHz (a00550), 5.3 kHz ("unlistenable"). Our rule "a loud steady tone above 1.5 kHz" is this curve, found by ear.
2. **Sharpness** (Zwicker, unit acum) is a standard measure of how much of a sound's loudness sits high up, and with loudness, roughness and fluctuation strength it makes up **psychoacoustic annoyance**. Ears measures none of these yet. It measures the spectral centroid, which research finds weaker than roughness, inharmonicity and flatness at predicting tension. That fits tonight: the centroid did not separate Ben's likes from his dislikes.
3. **Fluctuation strength peaks at about 4 beats a second**; roughness at about 70. Ears found tones beating at 1-3 per second at 90-99 % depth (a00701's 3.5 kHz tone at 2.9/s, 99 %): a slow, deep wobble at the ear's most sensitive pitch. That is close to the worst case.
4. Research comparing ambient with dance music finds ambient lower in spectral energy and with less regular rhythm and structure, which is linked to its sedative effect.

## What this suggests for Ears and for sonic-bin

- **Ears: add loudness-weighted measures.** A sharpness score (acum, from specific loudness), a fluctuation-strength score (beating at 1-8 per second, weighted by how loud and how high the tone is), and the two together as an annoyance score. Then judge by those, not by the centroid. This is the measured form of Ben's taste, and the cleanest way to make Claude's votes trustworthy.
- **sonic-bin, sound:** keep steady tones out of 2-5 kHz, or very quiet there (tonight's change 1: the ceiling). Avoid slow deep beating on high tones.
- **sonic-bin, variation** (Ben: "more variation"): borrow from the kinds above rather than adding randomness. Out-of-sync cycles per voice (Eno); long rests and returns (isolationism); slow transformation of a sound over its life (Basinski); field recordings as a texture (Biosphere); a low-mid orchestral drone for the pad (Stars of the Lid).

## Sources
- [Dark ambient (Wikipedia)](https://Www.wikipedia.org/wiki/Dark_ambient)
- [Ambient music guide (MasterClass)](https://www.masterclass.com/articles/ambient-music-guide)
- [Ambient (electronic-guide)](https://electronic-guide.neocities.org/genres/ambient)
- [Ambient 1: Music for Airports (Wikipedia)](https://en.wikipedia.org/wiki/Ambient_1:_Music_for_Airports)
- [Brian Eno, Music for Airports (OUP blog)](https://blog.oup.com/2018/12/brian-eno-music-for-airports/)
- [A music professor on Music for Airports (MusicRadar)](https://www.musicradar.com/artists/the-album-was-played-in-laguardia-airport-for-a-brief-period-in-1980-but-travellers-said-it-induced-unease-and-sounded-like-funeral-music-a-music-professor-breaks-down-brian-enos-ambient-1-music-for-airports)
- [How to make dark ambient (Music Production Wiki)](https://musicproductionwiki.com/articles/how-to-make-dark-ambient)
- [Dark ambient 101: field recordings](https://www.thisisdarkness.com/2018/04/07/dark-ambient-101-field-recordings/)
- [5 techniques for ambient (MusicRadar)](https://www.musicradar.com/news/5-techniques-ambient)
- [Ambient sound design (MusicRadar)](https://musicradar.com/news/ambient-sound-design)
- [The lowercase list (Bandcamp Daily)](https://daily.bandcamp.com/lists/lowercase-list)
- [Lowercase, ambient at its most minimal (Avant Music News)](https://avantmusicnews.com/2019/03/28/the-lowercase-music-genre-is-ambient-at-its-most-minimal/)
- [Muzak of the fears (Artforum)](https://www.artforum.com/features/muzak-of-the-fears-227397/)
- [Stars of the Lid (Drowned in Sound)](https://drownedinsound.com/artists/Stars_Of_The_Lid)
- [The Disintegration Loops (Sound On Sound)](https://www.soundonsound.com/techniques/classic-tracks-william-basinski-disintegration-loops?amp)
- [Gas (Wikipedia)](https://en.wikipedia.org/wiki/Gas_(musician)), [Pop (Wikipedia)](https://en.wikipedia.org/wiki/Pop_(Gas_album))
- [Substrata (Wikipedia)](https://www.Wikipedia.org/wiki/Substrata_(album))
- [Equal-loudness contour (Wikipedia)](https://en.wikipedia.org/wiki/Equal-loudness_contour), [Equal loudness curves (HyperPhysics)](https://hyperphysics.gsu.edu/hbase/Sound/eqloud.html)
- [Sharpness and annoyance (Salford acoustics)](https://acoustics.salford.ac.uk/?p=717), [Zwicker annoyance (TUM)](https://mediatum.ub.tum.de/doc/1138536/1138536.pdf)
- [Farbood & Price 2017: timbral features and tension](https://bpb-us-e1.wpmucdn.com/wp.nyu.edu/dist/f/11865/files/2020/08/Farbood_Price_2017.pdf)
- [Roughness and beats (SAGE)](https://sk.sagepub.com/ency/edvol/embed/music-in-the-social-and-behavioral-sciences/chpt/roughness-beats), [Critical band (Wikipedia)](https://en.wikipedia.com/wiki/Critical_band)
- [Acoustic features and emotion (CAIT 2025)](https://cs.uef.fi/sipu/pub/CAIT-2025.pdf)
