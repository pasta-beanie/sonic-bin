# sonic-bin

## North star
sonic-bin exists to make music Ben would post under @bnsh_av without apologising for it.

Current target: keep building sonic-bin as a musical ecosystem. The 60-second ambient clip phase is finished (5 Dec 2026).

## Rules for this phase
- Open again: Pi nursery work, the ecosystem UI, live performance features and TD outputs.
- Breeding on the Pi keeps running: don't stop or disable it.
- The bnsh.io radio is public and live (https://bnsh.io/sonic-bin/, since 7 Dec 2026): real listeners vote on the Pi's organisms. `sonic_bin/evo/radio.py`, `deploy/sonic-radio*`, `config.toml [radio]` and anything about visitor weights reach those listeners and the Pi's breeding. See `docs/radio.md`.
- The visitor weights and limits are open taste calls (IDEAS 52): Ben decides them, don't change them on your own.

## How to do that here
- New here? Read `docs/BRIEF.md` first: what runs where, the hard rules, and where things stand.
- Python: `.venv/bin/python` (the system `python3` lacks packages). Tests: `.venv/bin/python -m unittest discover -s tests -t .` (no pytest).
- Render a world: `.venv/bin/python -m sonic_bin.tools.render_styles <world> <seed> --seconds 60 --tag <tag>` writes `renders/styles/<world>_<tag>_seed<seed>.wav`. There is one world, ambient (`sonic_bin/styles/ambient.py`); the four it was mixed from on 6 Dec are at git tag `before-merge-worlds`.
- Listen: `.venv/bin/python -m sonic_bin.ears listen --wav <file> --name <name>`, then look at the images it writes (`docs/ears.md`).
- Against the reference: `.venv/bin/python -m sonic_bin.tools.style_profile compare ambient <file>.wav` gives each feature's gap to the liked tracks (0 = inside their range). Compare like with like: a 60 s clip can't show a whole track's slow swell.
- `media/liked-songs/` holds other people's music and stay out of git (the repo is public). So do secrets: those go in `config.local.toml`.
- Ben doesn't read code. Report in plain words what it sounds like and what Ears measured, and commit each change he accepts.

## Agent skills

### Issue tracker

Issues live in GitHub Issues for pasta-beanie/sonic-bin (via the `gh` CLI). See `docs/agents/issue-tracker.md`.

### Domain docs

Single-context: one `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
