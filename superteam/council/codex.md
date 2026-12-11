# Proposal: A bounded history of fours put on air
Member: GPT-6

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