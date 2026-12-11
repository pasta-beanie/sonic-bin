# Proposal: A station log written by the refill, not a play counter in the server
Member: council-fable (Contrarian)

## The obvious approach, and what's wrong with it
The obvious reading of "tracks played" is to have the server record each `/fours/<id>.mp3` fetch, or keep a `deque(maxlen=20)` in memory, and return that. Both are wrong for this radio.
- Fetches are not plays: MP3s are served `immutable, max-age=604800`, so browsers and Cloudflare answer repeats without the Pi seeing them; a page that preloads fetches without playing.
- Fetch logging costs the stream: a write on the one request path that is the stream, and listener behaviour on a public endpoint.
- An in-memory deque cannot work: fours are made by the refill timer in a separate process, and a deque empties on every restart.

## Summary
Define "played" as a broadcaster does: the station log of what went on air, newest first. The refill process, the only thing that puts a four on air, keeps a second small file, `history.json`, holding the newest 20 entries. `/api/history` only reads that file through the existing 15-second `Answers` cache. The server gains no state, no writes and no new lock on the MP3 path, so the stream cannot slow. History survives restarts and contains only what `radio.json` already published.

## Approach
All changes in `sonic_bin/evo/radio.py`, plus tests and a docs paragraph. Stdlib only.
1. Constant `HISTORY = 20` beside `TARGET`.
2. Writer in `refill()`, after `write_list(page, keep)`: `log = made[::-1] + read_history(page)`, dedupe by id, cut to HISTORY, write whole with temp-file-then-replace to `page/history.json`. Wrapped in try/except printing to stderr: a failed log never stops a four going on air. `make N` also goes through refill.
3. Seeding: if `history.json` is missing, `read_history` falls back to `read_list(page)`. Day one shows the 10 on air; 20 after about seven hours.
4. Entry shape: the same dict radio.json carries (`id`, `made`, `seconds`, `key`, `parts`, `liner`, `ears`), stored verbatim; no visitor tallies.
5. Reader: `if path == "/api/history": return self.reply_json(code=200, obj=self.answers.get(path, self._history))`. `_history()` returns `{"tracks": [...]}`, each with `"on_air": true/false` computed at read time.
6. CORS already handled by extra_headers.
7. Tests: refill appends and caps at 20; seeding; a history write failure leaves radio.json intact; newest first with correct on_air; no who, note text or address in the answer.
8. Docs: a short "History" entry in docs/radio.md.
9. Deploy: git pull on the Pi, restart sonic-radio (Ben asked first).

## Ideas
I1. "Played" means "went on air": a station log, not a listener log.
I2. Write at render time, read at request time: the server stays stateless and write-free for this route.
I3. An `on_air` flag per entry, computed at read time.
I4. Seed from the current radio.json when no history exists; state the limit honestly (10 now, 20 in about seven hours).
I5. The history write is best effort, logged to stderr, never blocking a four going on air.
I6. A privacy test that the history answer contains no visitor hash, note text or address.
I7. Reuse the Answers 15-second cache for the route.

## Risks
- Ben may have meant "what listeners actually heard"; that needs the page in the other repo to report plays, a bigger and more privacy-sensitive job.
- A hand-run make and the timer's refill could overlap; worst case one missing entry.
- The page could try to play an off-air entry; on_air guards it, and the server 404s.
- Payload: 20 entries with family strips is roughly 30 to 40 KB; drop family if too heavy.
- The /api/ prefix is new; check with curl https://radio.bnsh.io/api/history after deploy.

## Effort
One to two hours. First step: failing test that a refill leaves a history.json of at most 20 entries, newest first.

## What I'd deliberately leave out
- Logging MP3 fetches or per-listener plays.
- Visitor tallies in history.
- Keeping old MP3s so history is playable.
- "Where are they now" per organism.
- A database, pagination, query params, ETags.
- The page change on bnsh.io.
