# Proposal: Log each four as it goes on air, and serve the last 20 from that log
Member: council-sonnet (Systems Thinker)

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
