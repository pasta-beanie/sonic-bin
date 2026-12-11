# Design: GET /api/history on the sonic-bin radio

## The request (verbatim)

> add a /api/history endpoint to the sonic-bin radio that returns the last 20 tracks played. Criteria: runs on the Pi, simple, doesn't slow the stream

## Council

- **Mode:** external, but partial. Members who answered: Claude Opus (Pragmatist), Claude Sonnet (Systems Thinker), Claude Fable (Contrarian) and Codex (GPT-6). **Gemini did not take part:** its CLI refused to run ("This client is no longer supported for Gemini Code Assist for individuals", it says to migrate to Google's Antigravity). So there is one non-Claude voice, not two.
- Files: `superteam/council/` (proposals, `labels.md`, `round2/` scores).

### Scores (mean of the three members who scored each one; nobody scored their own)

| Proposal | Author | runs on the Pi | simple | doesn't slow the stream | Total (of 30) |
|---|---|---|---|---|---|
| P3 | Claude Opus | 9.7 | 9.0 | 10.0 | **28.7** |
| P4 | Claude Fable | 9.7 | 8.3 | 9.7 | 27.7 |
| P2 | Codex (GPT-6) | 9.0 | 6.7 | 9.3 | 25.0 |
| P1 | Claude Sonnet | 8.7 | 6.3 | 9.7 | 24.7 |

All four members, Codex included, independently reached the same definition of "played" (below). They differed only in how the history is stored. No member raised a fatal flaw against any proposal.

## The one thing the design hinges on: what "played" means

The radio has no stream on the Pi. Each listener's browser fetches `radio.json` and plays the MP3s itself, so the Pi never knows what any listener heard. Counting MP3 downloads would be wrong too: they are cached for a week by browsers and Cloudflare, and a page that preloads the next four downloads it without playing it.

So **"played" means "went on air"**: a four the Pi put into the radio's playlist. It's a station log, the way a broadcaster keeps one. It is the only thing the Pi actually knows, nobody can pad it, and it reveals nothing about any listener. **Ben should confirm this is what he meant** (open question 1).

## Base design: P3 (Claude Opus), a fixed 20-entry history.json written by the refill

1. **A constant** `HISTORY = 20` beside `TARGET` in `sonic_bin/evo/radio.py`.
2. **The writer is the refill.** Every 40 minutes, the refill already rewrites `radio.json` whole and atomically. Right after that, it also rewrites `page/history.json` (`renders/radio/history.json` on the Pi). The new history is made by taking the playlist now on air (`keep`), followed by the previous history, dropping duplicate ids and keeping the newest 20. It uses the same write-then-replace helper as `radio.json`, generalised to take a filename rather than copied. The hand-run `make N` goes through the refill too, so it is covered.
3. **Slim, allow-listed entries.** Each entry keeps only fields `radio.json` already publishes: `id`, `made`, `seconds`, `key`, `liner`, `ears`, and `parts` cut to `{role: {"id", "gen"}}`. It leaves out family strips, visitor tallies and anything from the ledger. About 5 KB in all.
4. **The reader is one new route.** `GET /api/history` returns `{"tracks": [...]}`, at most 20, newest first, through the existing 15-second `Answers` cache. That means at most one small file read every 15 s, however many listeners ask. Each entry gets `"on_air": true/false`, worked out at read time against `radio.json`. Only the newest 10 still have an MP3 (the refill deletes older ones), and the flag tells the page which those are.
5. **First deploy.** If `history.json` doesn't exist yet, the route answers with the fours on air now. The history starts at 10 and reaches 20 after about seven hours (10 more refills). Nothing is back-filled.
6. **Nothing touches the stream.** `/radio.json` and `/fours/*.mp3` are unchanged. The server gains no state and no writes for this route. It runs in its own thread like every other request.

## Ideas grafted in from other members

1. **Best-effort history write** (P4-I5, from Fable; picked as a best idea by Opus and Sonnet). The history write is wrapped like the liner and ears lines: if it fails, it prints to the log and the four still goes on air. A broken history file can never stop the radio.
2. **Self-healing merge** (P1-I3 from Sonnet and P2's read-time merge from Codex; picked by Fable and Codex). The refill builds the history from the whole playlist on air (`keep`), not just the four it made this time. So if one history write is lost (a crash, or a hand-run `make` racing the timer), the next refill puts the missing four back. This replaces read-time merging, which would be extra work on every request.
3. **Privacy test** (P4-I6 / P3-I6, all members). A test checks that the `/api/history` answer never contains a visitor hash, note text, an address or tallies, the same kind of test that already guards `radio.json` and `stats.json`.
4. **Edge caching** (P3-I7, Opus's own idea, noted by Sonnet). The route sends `Cache-Control: public, max-age=60`, so Cloudflare answers repeat requests and the Pi may not see them at all. `reply_json` already takes a cache argument, so this is one line. The cost is that `on_air` can be up to about 75 s stale, which hardly matters with one change every 40 minutes.

## Ideas rejected

- **Append-only `history.jsonl`, read from the end** (P1, Sonnet): it grows forever on the SD card. It needs tail reads, half-line handling and a trim that nobody would remember to build. Twenty entries fit in one small file rewritten whole.
- **Skip deleting old MP3s when the history write fails** (P2, Codex): flagged by all three scorers. It ties a nice-to-have to the radio's housekeeping, and repeated failures would fill the Pi's disk.
- **A `"meaning": "published_fours"` field in the answer** (P2, Codex; Fable's #2): honest, but it is noise in every answer. `docs/radio.md` and the module docstring say what "played" means instead. (Easy to add if Ben wants it.)
- **Counting MP3 downloads, or a play beacon from the page** (rejected by every member): downloads aren't plays behind caching, the beacon adds writes to the stream path, and either one edges toward publishing what listeners do.
- **Keeping old MP3s so all 20 stay playable:** it changes the radio's disk use and TARGET, which is Ben's call, and wasn't asked for.
- **Query parameters, paging, SQLite:** Ben said 20.
- **Family strips in history entries** (P4 stored them verbatim): 30 to 40 KB instead of 5 KB, for no request.

## Fatal flaws raised, and the answers

None were raised against the base design. The concerns that came up:

- "A lost history write is permanent" (Fable on P3): fixed by grafted idea 2.
- "Two writers race" (manual `make` and the timer): the worst case is the same as it already is for `radio.json`, and grafted idea 2 repairs it on the next refill.
- "`made` is the render time, not when anyone listened" (Fable, Codex): true, and it is said plainly in the docs. The four goes on air the moment it's made, to within the render time.
- "The `/api/` prefix is new, next to `/radio.json`": Ben named the path. The tunnel forwards every path, which `curl https://radio.bnsh.io/api/history` checks after deploy.

## Open questions only Ben can decide

1. **Is "played" = "went on air" what you meant?** If you meant "what listeners actually heard", that is a different and bigger job. It needs the bnsh.io page to report plays, in the other repo, and it is privacy-sensitive.
2. **Deploying to the Pi:** after `git pull` on the Pi, `sonic-radio` must restart (a second or two off air, breeding untouched). The house rule says never to restart Pi services without asking. Should the run do the pull and restart at the end, or leave it to you?
3. **Showing it on bnsh.io** (a "recently on air" list on the page) is not part of this request. It would be a separate step in `visuals-web/`.

## Build plan

**Single builder.** It is one file (`sonic_bin/evo/radio.py`), one test file (`tests/test_radio.py`) and a docs paragraph. Nothing separates cleanly into lanes.

- Files touched: `sonic_bin/evo/radio.py`, `tests/test_radio.py`, `docs/radio.md` (a new "History" section), and the route list in the module docstring.
- Note for the builder: this Mac has no `.venv` for the project. Create one (`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`) only if the radio tests need packages system Python lacks. The Mac's disk is nearly full, so check `space --min 2` first.

### The verifier's "done when" checks

1. `.venv/bin/python -m unittest tests.test_radio` passes (or the same with the interpreter the builder used, stated), and the whole suite `-m unittest discover -s tests -t .` has no new failures against the start commit.
2. A refill test with fake renders: after 25 fours, `history.json` holds exactly 20, newest first, no duplicate ids. After the MP3s of the old ones are deleted, they are still listed, with `on_air: false`. The 10 on air have `on_air: true`.
3. With no `history.json`, `GET /api/history` returns the fours on air.
4. A lost history write (simulated failure) does not stop the four going on air, and the next refill puts the missing entry back.
5. A real `serve()` on a free local port answers `GET /api/history` with 200 and JSON `{"tracks": [...]}` of at most 20, with `Cache-Control: public, max-age=60`, and CORS for `https://bnsh.io`.
6. Privacy: the answer contains no visitor hash, note text, address, `visitors` tallies or `family`.
7. Stream untouched: `/radio.json` and `/fours/<id>.mp3` answer byte-for-byte as before (existing tests still pass, and the diff does not change those branches).
8. `docs/radio.md` has the History section, saying what "played" means.

### What an agent can't check

- The live radio after deploy: `curl https://radio.bnsh.io/api/history` from anywhere, once the Pi has pulled and restarted `sonic-radio`. Needs the Pi and your OK (open question 2).
- Nothing here makes sound or visuals, so there is nothing to listen to.
