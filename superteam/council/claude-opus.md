# Proposal: A bounded history.json written by refill, served cached at GET /api/history
Member: council-opus (Pragmatist)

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
