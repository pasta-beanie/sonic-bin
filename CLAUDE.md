# sonic-bin

## North star
sonic-bin exists to make music Ben would post under @bnsh_av without apologising for it.

Current target: one 60-second ambient clip that holds up next to the liked ambient reference tracks in media/liked-songs/ (ambient1.mp3, ambient2.mp3).

## Rules for this phase
- Every change must make the sound better. If it doesn't, write it in docs/parked.md and don't build it.
- Paused this phase: Pi nursery work, cyber ecosystem UI, live performance features, new TD outputs.
- Breeding on the Pi keeps running (Ben, 5 Dec 2026): don't stop or disable it. Paused means no new work on the nursery, not switching it off.
- Allowed: the style refactor, the ambient style, and Ears analysis used to compare our output against the reference.
- End every session by rendering a clip to renders/ and noting in docs/listening-log.md what changed and what Ears reports against the reference.

## How to do that here
- Python: `.venv/bin/python` (the system `python3` lacks packages). Tests: `.venv/bin/python -m unittest discover -s tests -t .` (no pytest).
- Render a world: `.venv/bin/python -m sonic_bin.tools.render_styles <world> <seed> --seconds 60 --tag <tag>` writes `renders/styles/<world>_<tag>_seed<seed>.wav`. The worlds are ambient, deep_space, organic_rain and dark_void (`sonic_bin/styles/`).
- Listen: `.venv/bin/python -m sonic_bin.ears listen --wav <file> --name <name>`, then look at the images it writes (`docs/ears.md`).
- Against the reference: `.venv/bin/python -m sonic_bin.tools.style_profile compare ambient <file>.wav` gives each feature's gap to the liked tracks (0 = inside their range). Compare like with like: a 60 s clip can't show a whole track's slow swell.
- `media/liked-songs/` holds other people's music and stay out of git (the repo is public). So do secrets: those go in `config.local.toml`.
- Ben doesn't read code. Report in plain words what it sounds like and what Ears measured, and commit each change he accepts.
