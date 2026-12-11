# Scores from council-sonnet (Systems Thinker)

| Proposal | runs on the Pi | simple | doesn't slow the stream | Total |
|---|---|---|---|---|
| P2 | 9 | 6 | 9 | 24 |
| P3 | 10 | 9 | 10 | 29 |
| P4 | 9 | 8 | 9 | 26 |

## Reasons
- P2 simple: merge on every read and before refill, plus skip-MP3-deletion recovery path and a long test list: the most to build.
- P2 runs on the Pi: skipping deletion after repeated failures can fill the Pi's disk.
- P3 stream: least per-request work; optional Cache-Control moves repeat hits to the edge.
- P3 simple: same shape as P4 but generalises write_list instead of copying it; slim allow-listed entries.
- P4 simple: copies write_list; "stored verbatim" conflicts with "no visitor tallies".
- P4 stream: 30-40 KB payload with family strips vs ~5 KB for P3; cached, minor.

## Best ideas
1. P3-I2: fixed-size history.json replaced whole.
2. P4-I5: best-effort history write.
3. P3-I6: allow-listed slim entries with a leak test.
4. P3-I3 (= P4-I4): seed from radio.json.
5. P3-I5 (= P4-I3): on_air flag.

## Fatal flaws
- P2: none; reconsider skip-MP3-deletion.
- P3: none.
- P4: none; entries should be an explicit allow-list.
