<original_request>
add a /api/history endpoint to the sonic-bin radio that returns the last 20 tracks played. Criteria: runs on the Pi, simple, doesn't slow the stream
</original_request>

## Orchestrator context

- Project folder: /Users/ben/Documents/claude/sound/python-music (repo pasta-beanie/sonic-bin, public). You may read files in it. Do not change anything.
- Ben's stack: Python (one `.venv` per project), TouchDesigner, GLSL, JavaScript, Flask, OSC. Machines: MacBook Pro, Windows PC with an RTX 4070, Raspberry Pi 5.
- Relevant files:
  - `sonic_bin/evo/radio.py`: the whole radio. A stdlib `ThreadingHTTPServer` on the Pi at 127.0.0.1:8771, reached only through a Cloudflare tunnel (radio.bnsh.io). Routes today: GET /radio.json, /fours/<id>.mp3, /stats.json, /verdicts.json, POST /verdict. No `/api/` prefix exists yet. `Answers` caches radio.json and stats.json for 15 s.
  - `docs/radio.md`: how it works. A systemd timer renders one "four" (a 90 s MP3 of four organisms) every 40 minutes; `refill` keeps the newest 10 in `radio.json` (TARGET=10) and deletes older MP3s. 
  - Important fact: there is no server-side stream. The page on bnsh.io/sonic-bin/ fetches radio.json and plays the MP3s itself, one after another with a crossfade, in each listener's browser. The Pi never knows what a given listener is hearing. "Tracks played" must therefore be defined by the design (e.g. fours that went on air, fours that listeners actually fetched/played, ...). The radio only holds 10 fours, so "last 20" reaches past what is on air now.
  - The bnsh.io site's page code lives in another repo (`~/Documents/claude/visuals-web/`), not here.
  - `web/pages.py` (PageHandler, reply_json, LIMITS), `tests/` (unittest, no pytest; there are radio tests).
- Constraints Ben mentioned: runs on the Pi, simple, doesn't slow the stream.
- House rules (sound/python-music/CLAUDE.md): the radio is public and live; never publish what a visitor typed or their address; visitor weights/limits are Ben's taste calls, don't touch. Pi heat matters (renders paused above 68 °C).

You are one member of a design council. Other AI models are answering the same brief independently. Don't try to guess or match them: the council's value is that members differ.

## ROUND 2: score

Ben's criteria (his words, verbatim): runs on the Pi, simple, doesn't slow the stream

Below are the other members' proposals, labelled P1, P2 and so on. Your own is not included. Score each from 1 to 10 on each criterion. Be honest; don't reward a proposal for being similar to what you'd have done. Output only this markdown:

# Scores from <your model name>

| Proposal | runs on the Pi | simple | doesn't slow the stream | Total |
|---|---|---|---|---|
| P<n> | <1-10> | <1-10> | <1-10> | <sum> |

## Reasons
- P<n>: <one line per criterion where the score isn't obvious>

## Best ideas (up to 5, from any proposal, best first)
1. P<n>-I<m>: <why it's worth keeping>

## Fatal flaws
- P<n>: <anything that would make it fail outright; "none" if none>

## P1

# Proposal: Log each four as it goes on air, and serve the last 20 from that log

## Summary
The radio has no server-side stream, so "played" has to mean "went on air": the moment `refill` puts a four into `radio.json`. I'd add one append-only file, `history.jsonl`, written at that single point and read by a new `GET /api/history`. The endpoint reuses the existing 15 s `Answers` cache. The stream path (`/radio.json`, `/fours/*.mp3`) isn't touched, and the endpoint reads one small file about 4 times a minute at most. Nothing in the player's request path changes, and the log grows by about 20 KB a day.

## Approach
**Meaning of "played".** A four counts as played when it goes on air. It stays in history after the MP3 is deleted. This is the only definition the Pi can know for certain, because it never sees what a given listener hears. It also doesn't depend on listener behaviour, so nobody can pad the list.

**Components and boundaries (two processes, one file between them):**
1. `refill` is the timer process. It is the only writer. After `write_list(page, keep)` succeeds, it appends one JSON line per new four to `page/history.jsonl`. A single `os.write` on an `O_APPEND` descriptor of a line well under 4 KB is atomic on Linux, so no lock is needed. A crash between the two steps leaves a gap, which the reader repairs.
2. `sonic-radio serve` is the only reader: `if path == "/api/history": return self.reply_json(code=200, obj=self.answers.get(path, self._history))`.

**Line format.** Only fields already public in `radio.json`: `{"id","made","key","liner","ears","parts":{role:{"id","gen"}}}`. No tallies, visitor rows or notes.

**`_history()` algorithm:**
- Read the last 64 KB of the file (seek from the end, drop the first partial line) and parse the lines.
- Merge in any four in the current `radio.json` whose id isn't in the log (heals the crash gap, bootstraps first deploy). Dedupe by id.
- Sort by `made` descending (file order first, `made` as tiebreaker) and take 20.
- Add `"on_air": bool`. Return `{"count": n, "tracks": [...]}`.

**State and time.** The log is the only new state. ~36 lines a day, ~600 bytes each. Optional trim to newest 500 lines, skipped until the file passes 1 MB. No feedback loops.

**Load on the stream.** At most one 64 KB read every 15 s, shared by all listeners. A vote doesn't need to clear this cache. Runs in its own thread under ThreadingHTTPServer.

**Rollout.** git pull on the Pi, one-second restart of sonic-radio. Docs and module docstring updated.

**Tests (unittest).** refill writes a line per new four; /api/history returns at most 20, newest first, on_air correct; a partial last line is ignored; a four in radio.json but missing from the log still appears; no tallies, notes or visitor hash in the response.

## Ideas
I1. Define "played" as "went on air", logged at the single point where that happens (`refill`, after `write_list`).
I2. Use an append-only `history.jsonl` with an atomic single-line `O_APPEND` write. Two processes share it without locks.
I3. Make the reader self-healing: merge the current `radio.json` into the log by id. No migration script.
I4. Read only the tail (last 64 KB) and cache through the existing `Answers`. Constant cost as the log grows.
I5. Keep history to immutable facts plus a computed `on_air` flag. Votes and notes left out.
I6. Put the route at `/api/history` and keep the old routes as they are.

## Risks
- Restart needed: a second or two off air.
- Tail read splits a line: ignore the first partial line, try/except each json.loads.
- Clock jumps on the Pi: sort by file order first.
- on_air race: a four can drop off air before the page fetches its MP3; the page treats 404 as gone.
- Public repo: history.jsonl lives under renders/radio/ on the Pi; confirm it is git-ignored.

## Effort
About 1 to 2 hours: ~40 lines in radio.py, 4 or 5 tests and a docs section.

## What I'd deliberately leave out
- Counting MP3 fetches or per-listener plays (wrong because of Cloudflare caching, and puts writes in the stream path).
- SQLite.
- An in-memory list in the server (lost on restart).
- Pagination, filters or ?n=.
- Votes, notes or visitor counts in history rows.
- Keeping old MP3s longer.

---

## P2

# Proposal: A bounded history of fours put on air

## Summary
Add `GET /api/history` for the newest 20 distinct fours published to the radio, newest first. “Played” means made available on air: playback happens independently in each browser, so the Pi cannot report a universal listening order. Keep a small persistent metadata file separate from the 10 playable MP3s. Update it during refill and serve it through the existing 15-second cache, adding no work to MP3 requests.

## Approach
Use Python’s standard library and the existing `ThreadingHTTPServer`, `Answers` and `reply_json`; introduce no dependencies or services.

During `refill`, merge the newly published `radio.json` entries with saved history, deduplicate by four ID, preserve newest-first ordering and retain 20 entries. Save `history.json` using a temporary file and atomic replacement, before deleting expired MP3s. If history persistence fails, report the error and skip deletion that cycle so recovery remains possible.

Store only explicitly selected public metadata: `id`, `made`, `seconds`, `key`, `liner`, optional `ears`, and each part’s organism ID. Do not copy visitor records, notes or tallies. `made` remains the render timestamp; do not relabel it as a playback timestamp.

Return:
```json
{
  "meaning": "published_fours",
  "limit": 20,
  "tracks": [
    {
      "id": "r1797000000abcd",
      "made": 1797000000,
      "seconds": 90,
      "key": "dorian on 110 Hz",
      "parts": {
        "drone": {"id": "a00001"}
      }
    }
  ]
}
```

The example abbreviates the four parts. Historical entries are metadata, with no promise that their MP3 remains available.

On first use, seed from the existing playlist: return up to 10 initially and accumulate toward 20 without inventing older records. On reads, merge the saved history with the current playlist to cover a refill interrupted between the two file replacements.

Extend `tests/test_radio.py` with unittest coverage for ordering, deduplication, the 20-entry bound, persistence across restart, initial seeding, deleted audio, privacy and interrupted writes. Document the precise meaning in `docs/radio.md`.

## Ideas
I1. Count each published four once, regardless of listener count, browser looping or repeat downloads.

I2. Retain metadata beyond MP3 expiry, giving 20 historical entries without increasing audio storage.

I3. Keep history writes in the refill process; audio delivery never records listening events or takes a history lock.

I4. Reuse the existing 15-second answer cache and CORS behavior for a small, predictable request cost.

I5. Bootstrap honestly from the surviving playlist, allowing fewer than 20 entries until enough history exists.

## Risks
- “Played” may mean actual browser playback to Ben. The explicit response field and documentation expose this distinction; actual listening history would require a different design and frontend changes.
- Two separate file replacements leave a crash window. Merging the current playlist on reads and before the next refill repairs that window under the existing single-writer operation.
- Missing history can be seeded; malformed history should emit a clear server warning rather than silently erase accumulated records.
- Older entries cannot necessarily be replayed. Avoid advertising audio URLs for the archive.

## Effort
About half a day for implementation, focused tests and documentation. First, pin down the publication-history contract in tests using mocked renders; no Pi rendering is needed to build or verify it.

## What I'd deliberately leave out
- Browser playback telemetry: requires another repo, introduces public writes and measures a different thing.
- MP3-fetch logging: caching and preloading make requests unreliable evidence of playback.
- SQLite, background workers and unbounded logs: unnecessary for 20 small records.
- Longer audio retention or changes to visitor rules: neither is required for this endpoint.

---

## P3

# Proposal: A bounded history.json written by refill, served cached at GET /api/history

## Summary
There is no server-side stream, so "played" can't mean "what a listener heard". The only fact the Pi knows for sure is "this four went on air", so that is the definition. `refill` already rewrites `radio.json` atomically every 40 minutes. It would also write a sibling `history.json` holding the newest 20 fours ever put on air (cut down, newest first), using the same atomic replace. The server adds one GET route that reads that small file through the existing 15 s `Answers` cache. The file never grows, there is no new process and no new write path in the server, and nothing touches MP3 serving, so the stream can't slow down.

## Approach
- **Definition:** a track is "played" when `refill` puts it on air. Each entry records when it was made (`made`, which is also when it went on air, to within the render time).
- **Writer (radio.py, inside `refill`):** after working out `keep`, build `hist = [slim(f) for f in made[::-1]] + read_history(page)`, drop duplicate ids, cut to `HISTORY = 20`, and write `page/history.json` with the same tmp-file-plus-`replace` pattern as `write_list` (generalise `write_list` to take a filename, rather than copying it). `slim(f)` keeps only public fields that are already in radio.json: `id`, `made`, `seconds`, `key`, `liner`, `ears`, and `parts` reduced to `{role: {"id", "gen"}}`. No tallies, no family, nothing from visitors.
- **Seeding:** if `history.json` is missing, `read_history` falls back to `read_list(page)`. On the first deploy the endpoint immediately shows the 10 fours on air now, and grows to 20 over about 7 hours of refills. No migration script.
- **Reader (Handler.do_GET):** `if path == "/api/history": return self.reply_json(200, self.answers.get(path, self._history))`. `_history()` reads the file and adds `"on_air": True/False` to each entry by checking against the ids in `read_list` (one set lookup), so the page knows which entries still have a playable MP3. Answer shape: `{"tracks": [...]}`, newest first, at most 20 items, about 4 to 6 KB.
- **Cost on the Pi:** one extra write of about 6 KB every 40 minutes. On the server, one small JSON read at most every 15 s while anyone is asking. Python stdlib only, no new dependency, no heat.
- **Tests (unittest, tests/):** (1) refill with fake fours: history keeps the newest 20, newest first, with no duplicates, and survives fours being dropped from radio.json. (2) The missing-file fallback returns radio.json's fours. (3) The handler at `/api/history` returns 200, JSON, at most 20 items, and the strings `who`, `text` and `visitor` never appear in it (the same kind of privacy test the radio already has).
- **Deploy:** `git pull` on the Pi, then `systemctl --user restart sonic-radio` (a second or two off air; listeners mid-four don't notice, because their browser already holds the MP3). The refill timer picks up the new code on its next run.

## Ideas
I1. Define "played" as "went on air" (set by refill), not as listener playback. That is the only event the Pi actually witnesses.
I2. Store history as a whole, replaced, fixed-size `history.json` (newest 20), not an append-only log: no growth on the Pi's SD card, no rotation, and readers never see a half-written file.
I3. Fall back to radio.json when history.json doesn't exist yet, so the endpoint is useful from the minute it deploys.
I4. Serve it through the existing `Answers` 15 s cache. A spike of listeners costs at most one file read every 15 s.
I5. An `on_air` flag per entry, so the page can link playable fours and grey out ones whose MP3s have been deleted.
I6. A slim, allow-listed entry shape (ids, generations, key, liner, ears) with a test that visitor fields never leak. The history then can't become a side door to the ledger.
I7. Optionally send `Cache-Control: public, max-age=60` on this route, so Cloudflare absorbs repeat hits at the edge. This is a one-line change that can be dropped if `reply_json` doesn't take a cache argument cleanly.

## Risks
- **Two writers racing** (a manual `make` while the timer's `refill` runs) could lose one history entry. Both already race on radio.json in the same way, and the worst case is one missing line, not corruption, because the replace is atomic. Noticed as a gap in `made` times; accepted.
- **Fours made before deploy that already went off air** are gone for good. History really starts at "the 10 on air at deploy". This is acceptable and should be stated in docs/radio.md.
- **An `/api/` prefix that nothing else uses** is a small inconsistency (`/radio.json` and `/stats.json` sit at the root). Ben asked for `/api/history` by name, so that is the path. Not adding `/api/history.json` aliases.
- **If the page later polls this often,** the cache and the edge caching cover it. Watch `journalctl --user -u sonic-radio` for request volume after the page uses it.

## Effort
About 1 to 2 hours including tests and a docs/radio.md paragraph. First step: write the refill unit test that expects `history.json` to hold the newest 20 after 25 fake fours, then make it pass.

## What I'd deliberately leave out
- **Listener play beacons** (a POST from the page on each track start). That is a new public write path to rate-limit and keep private, it means a change in the other repo, and it measures nothing Ben asked for. Also, MP3s are cached for a week at Cloudflare, so counting fetches on the Pi would be wrong anyway.
- **Tallies or votes in the history.** They would need the ledger, and ledger data in an unauthenticated history is exactly the kind of drift the privacy rules guard against. `radio.json` already carries tallies for fours on air.
- **Keeping old MP3s so history entries stay playable.** That means disk growth on the Pi and a change to TARGET, which is a taste call for Ben.
- **SQLite, query parameters (`?n=`, paging) or a configurable count.** Ben said 20. A constant is the simplest thing that meets that.
- **Page UI on bnsh.io.** It's a separate repo and wasn't requested. Ask before widening scope.
