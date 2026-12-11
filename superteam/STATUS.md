# Superteam status

Request: add a /api/history endpoint to the sonic-bin radio that returns the last 20 tracks played. Criteria: runs on the Pi, simple, doesn't slow the stream

- Start commit: cbfc5fb1d50de28c2c72326f91171f7a49f6b3bf (main)
- Ben's uncommitted files left untouched: td/loop5.toe (modified), td/loop6.toe (new). Ben said continue (11 Dec 2026).
- Council mode: external (codex + gemini installed)

## Stages
- [x] 0 preflight (11 Dec 2026)
- [x] 1 council: Opus, Sonnet, Fable, Codex answered; Gemini failed (CLI no longer supported). Files in superteam/council/
- [x] 2 design doc: superteam/DESIGN.md (base P3 Opus, 28.7/30)
- [x] 3 Ben's approval: "Approve" (11 Dec 2026). Open questions not answered: "went on air" taken as approved with the design; Pi deploy: Ben later said verbatim "Deploy to the Pi at the end too" (git pull + restart sonic-radio after stage 7; run `pi` first).
- [x] 4 build + verify: Ben asked for the lighter path ("Lighter path"): full suite stopped, one verifier PASS (radio tests 42 OK, live local serve checked). Stages 5-7 skipped by Ben's choice.
- [-] 5-7 skipped (Ben: lighter path)
- [x] pushed 0e2215a; deployed to the Pi 11 Dec 2026, sonic-radio restarted, https://radio.bnsh.io/api/history live (10 tracks, grows to 20)

DONE
