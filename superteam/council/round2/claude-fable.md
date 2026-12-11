# Scores from council-fable (Contrarian)

| Proposal | runs on the Pi | simple | doesn't slow the stream | Total |
|---|---|---|---|---|
| P1 | 8 | 6 | 9 | 23 |
| P2 | 9 | 7 | 9 | 25 |
| P3 | 9 | 9 | 10 | 28 |

## Reasons
- P1: only design whose file grows forever; optional deferred trim; tail-seek, partial lines, merge, dedupe, sort; sort rule contradicts itself.
- P2: bounded file right, but skip-MP3-deletion couples a cosmetic feature to live cleanup; no on_air flag.
- P3: smallest change; but no merge of current playlist, so a lost history write is permanent (one-line fix).
- All: assume refill is the only on-air path; "made" stands in for "played at"; P2's meaning field is the only honest handling.

## Best ideas
1. P3-I2: fixed-size history.json replaced atomically.
2. P2 "meaning": "published_fours" field.
3. P1-I3 / P2 merge of current radio.json by id.
4. P3-I6: allow-list plus leak test.
5. P3-I5 / P1-I5: on_air flag.

## Fatal flaws
- P1: none (settle sort rule).
- P2: none (drop skip-deletion).
- P3: none (add playlist merge).
