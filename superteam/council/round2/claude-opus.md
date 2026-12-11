# Scores from council-opus (Pragmatist)

| Proposal | runs on the Pi | simple | doesn't slow the stream | Total |
|---|---|---|---|---|
| P1 | 9 | 6 | 10 | 25 |
| P2 | 9 | 7 | 10 | 26 |
| P4 | 10 | 9 | 10 | 29 |

## Reasons
- P1 simple: unbounded log plus O_APPEND, tail reads and partial-line handling is extra machinery when 20 entries fit in one small file rewritten whole.
- P1 runs on the Pi: the file grows forever; "trim at 1 MB" is easy to forget on an unattended box.
- P2 simple: capped file is right, but skipping MP3 deletion when the history write fails ties a nice-to-have to live housekeeping; merging the playlist on every read is a second safety net it doesn't need.
- P2 runs on the Pi: repeated history failures would pile MP3s up on the Pi's disk.
- P4 simple: smallest design that does the whole job; best-effort write; seeds from radio.json.
- All: none touch /radio.json or the MP3 path.

## Best ideas
1. P4-I2: write at render time, read at request time; server gains no state or writes.
2. P4-I5: best-effort history write; never stops a four going on air.
3. P1-I1 / P4-I1: "played" = "went on air". Ben should confirm.
4. P4-I4 / P2-I5: seed from radio.json; say honestly 10 now, 20 in ~7 hours.
5. P4-I6: privacy test.

## Fatal flaws
- P1: none (slow leak, not a failure).
- P2: none outright; remove skip-MP3-deletion before building.
- P4: none.
