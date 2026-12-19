# Plan: the Pi nursery (4 December 2026)

> **Since 6 December 2026 the Pi breeds ambient only** (IDEAS 47): `[nursery] root = "evo/styles/ambient"`, the clip page serves ambient clips (`renders/clips-ambient`), and chip is off the Pi (its population is kept on the Mac in `evo/styles/chip/`). Read "chip" below as the history of how the nursery was built; every step applies to ambient the same way.

The Raspberry Pi 5 breeds the chip population all the time. The Mac is the stage: it plays, votes, saves combos and performs, but never breeds chip. Ratings come in from Ben's phone through the clip page, which the Pi serves on the home network.

Design (agreed with Ben, 4 December):
1. **Nursery and stage.** The Pi breeds continuously at low priority. Overnight runs on the Mac stop.
2. **Chip only.** The Pi breeds `evo/styles/chip/`. Evolve mode's `evo/` stays on the Mac, unchanged and not bred. Other styles get a nursery when they come back (IDEAS 46).
3. **The Pi is the only writer.** The Mac keeps a read-only copy (pulled). Votes, saves, live reports and Claude's verdicts travel to the Pi as lines in the population's `inbox.jsonl`.
4. **Taste is the bottleneck.** 4,580 births and 114 votes so far. The clip page (`evo/clips.py refill`) is kept topped up by the Pi and served on the home network, so Ben can rate on his phone.
5. **Guardrails.** Two helpers (the Pi has no cooling; Ben, 4 December), low priority, two cores left for the Pi's other services. Existing stop rules plus a temperature pause. Daily checkpoints, not hourly. A morning summary through ntfy.
6. **Sustainable, not fast** (Ben, 4 December). The goal is evolution that can run for months, not the most births. The Pi stays cool and quiet, and breeding needn't outrun the votes that judge it.
7. **Claude's role is unchanged.** Claude reviews on the Mac's copy, and its verdicts are pushed through the inbox.

## Rules for every block

- Each block ends with the test suite passing and one commit, with the usual attribution.
- Blocks marked **Pi** run on the Pi but are done from the Mac over SSH (`ssh bencpi@raspberrypi.local`, key login). Claude Code on the Mac runs the commands there. Code changes are made in the Mac's repo, pushed, and pulled on the Pi, so there is one copy of the code. Long runs are started on the Pi in the background, so they carry on if the Mac sleeps. Blocks marked **Mac** are done on the Mac.
- Use Ears for every claim about the sound. Put numbers in the report, not adjectives.
- Delete nothing in `evo/`, `td/`, `renders/` or `collab-notes/`.
- **Taste calls:** use a sensible default, put it in `config.toml`, and log it in `IDEAS.md` as `open (taste)`.
- **Until block 6 is done:** don't play nodes mode on the Mac with `evolve = true`. Otherwise two breeders write two different chip populations. Evolve mode (`evo/`) is fine.

## Sessions (each one ends with something that works)

| Session | Blocks | You end with |
|---|---|---|
| 1 (about 1.5 h) | 0, 1, 2 | the code on the Pi, tests passing, a real births-per-hour number |
| 2 (about 1.5 h) | 3, 4 | the nursery running as a service and surviving a reboot |
| 3 (about 2 h) | 5, 6 | the Mac playing chip from the Pi's population, votes flowing back |
| 4 (about 2 h) | 7, 8 | rating clips on your phone, a morning summary on ntfy |

---

## Block 0 (Mac): one clean main

On 4 December the Mac is on `overnight-2026-12-04` (with the habitat-page commits on top). The tree also has uncommitted changes: `sonic_bin/app.py`, `sonic_bin/web/bridge.py`, bookmarks, `evo/taste.md` and `td/` changes.

1. Show Ben the uncommitted code changes (`app.py`, `web/bridge.py`) in one line each, and commit them if he says they're wanted. Leave `td/` and `.DS_Store` out, as before.
2. Run the full test suite. Merge `overnight-2026-12-04` into `main` and push to `origin` (github.com/pasta-beanie/sonic-bin).
3. The population is not in git (`.gitignore`), so the code travels by git and the population by copying (block 2).

*Done 4 December:* the two code changes were the fix that silences the music about a second after the page closes (instead of seven). Ben wanted them, so they are committed (fd3fa76), merged into `main` and pushed. The 3-hourly clip refill job on the Mac (a Claude scheduled task) is paused until block 7, because it bred `evo/`. Ratings wait on the page meanwhile.

## Block 1 (Pi): install

1. **Look first, then report:** OS version, `python3 --version`, free disk, and whether it's an SD card or an SSD (`lsblk`). Also the cooler (`vcgencmd measure_temp` at idle) and what else runs (`systemctl list-units --type=service --state=running`, `uptime` load).
2. Clone to `~/sonic-bin` (the GitHub remote; set up a deploy key or token if the repo is private).
3. Python 3.14, which `requirements.txt` is pinned to: install `uv`, then `uv python install 3.14`. Then `uv venv .venv --python 3.14` and `uv pip install -r requirements.txt`. System packages: `libportaudio2` (sounddevice imports it even when nothing plays), `ffmpeg` (the clip page), `rsync`.
4. Run the test suite. Some tests may need an audio device or a window. Skip those with a marker on the Pi only (`SONIC_BIN_HEADLESS=1`), never by changing what the test checks. List which ones were skipped and why.

Done when: the tests pass (or skip for a stated reason) on the Pi.

*Done 4 December (from the Mac over SSH):*
- **The Pi:** a Raspberry Pi 5 (8 GB, 4 cores) on Debian 13 "trixie", with a 238 GB SD card. It has no cooling and idles at 30 °C.
- **Python and packages:** Python 3.14.10 from uv, and the same package versions as the Mac. Ben installed git, ffmpeg and libportaudio2, because `sudo` asks for his password.
- **The suite:** it ran on two cores at low priority (`taskset -c 0,1 nice -n 10`). It took 19 minutes, peaked at 50 °C, and didn't throttle.
- **Skipped with `SONIC_BIN_HEADLESS=1`:**
  - the missing-device fallback, because the Pi has no audio output to fall back to
  - the nodes piece in three tests, because it starts from organisms in `evo/`, which stays on the Mac
- **Skipped on any machine without it:** the BlackHole test.
- **Fails as on the Mac:** `test_memory_is_learned_inherited_and_helps` (known).

## Block 2 (Pi): benchmark on a copy

1. From the Mac: `rsync -a evo/styles/chip/ bencpi@<pi>:~/sonic-bin/evo/styles/chip/`. This is the Pi's starting population; from now on the Pi's copy is the real one. (It was 608 KB on 4 December, so SD card wear is not a concern for chip.)
2. Copy it again to `~/bench-chip/` and run on that copy: `python -m sonic_bin.evo.overnight --hours 1 --workers 2 --duty 0.5 --root ~/bench-chip --check-min 10` (the Mac's gentle setting, about one core on average).
3. Every minute, log `vcgencmd measure_temp` and `vcgencmd get_throttled` to `logs/bench-temp.log` (a small loop in the shell is fine).
4. Report: births per hour, rejected share, mean seconds per pre-listen, peak temperature, any throttling, and load from the Pi's other services. The Pi has no cooling, so watch the temperature closely: if the temperature hasn't settled below 70 °C by the end of the hour, lower the duty or try 1 worker for another hour.
5. Write the result as a JOURNAL experiment ("the Pi as nursery") and set the workers and duty from it.

Done when: there's a setting the Pi can hold for days, with its births per hour and the temperature it settles at (well below the 80 °C pause).

*Done 4 December (JOURNAL experiment 16):* 61 offspring in the hour (1 rejected), plus 5 founders brought back at the start; 40-56 s per pre-listen on one core, 39-55 °C while breeding (peak 54.9 °C), no throttling, load about 1 of 4 cores. The setting stays at 2 helpers, duty 0.5. One finding changes a line above: SD card wear *is* a concern over months, not because of the organisms but because `lineage.json` grows about 1.5 MB a day and is rewritten twice per birth. The 300 MB disk limit would pause breeding after about two weeks. To decide before then.

## Block 3 (Pi, code in the repo): nursery mode

Extend `sonic_bin/evo/overnight.py` rather than writing a new breeder. It is already the same breeder as `run.py`, with stop rules.

- `--forever`: no hour limit. With it, checkpoints come every `checkpoint_h` (default 24) instead of every hour.
- **Temperature pause:** on Linux, read `/sys/class/thermal/thermal_zone0/temp` each check. Above `pause_c` (default 80), tell the breeder to pause (it already has a duty cycle, so a pause can be duty 0 or a held queue). Resume below `resume_c` (default 70). Log both.
- **Stop rules:** keep all four. When one fires in `--forever` mode, exit with code 0 and a clear reason, so the service does not restart into a bad population. Ben or Claude looks first.
- **Notify:** `--notify` sends one ntfy message on start, on a stop rule, and on a crash (topic from config). Use the same pattern as the camera service.
- Free disk: make `MIN_FREE_GB` a setting.
- **Inbox ops:** `take_inbox` (`evo/review.py`) understands only votes today. Extend it to the other messages the live session sends the breeder: `live` (metrics), `unhealthy`, `bookmark` and `playing`, mapped to the same breeder messages as the queue. Keep old vote lines working.
- New `config.toml` section:

```toml
[nursery]                 # the Pi breeds chip continuously (docs/plan-pi-nursery.md)
root = "evo/styles/chip"
workers = 2               # no cooling (Ben, 4 December); block 2's benchmark confirms
duty = 0.5                # sustainable, not fast; block 2's benchmark confirms
checkpoint_h = 24
pause_c = 80
resume_c = 70
min_free_gb = 4
ntfy_topic = ""           # the same kind of private topic as the camera's
host = "bencpi@raspberrypi.local"   # used by the Mac's sync (block 5)
path = "~/sonic-bin"
```

Tests: temperature pause and resume (fake sensor file), stop rule exits 0, each new inbox op reaches the breeder, old vote lines still work.

*Done 4 December (written on the Mac; `tests/test_nursery.py`):*
- **The pause** is a held queue. The breeder takes `("pause", True|False)` and starts no new offspring while paused; the ones being pre-listened finish.
- **Temperature readings:** every 30 seconds (`TEMP_S`), not only at each 10-minute check, because a Pi with no cooling can warm faster than that.
- **Exit codes:**
  - A stop rule exits 0, so systemd won't restart it. Too little free disk at start counts as a stop rule too.
  - A crash, including the breeder dying, exits 1.
  - systemd's own stop (SIGTERM) ends cleanly with 0, with a final checkpoint.
- **Notices:** with `ntfy_topic = ""`, `--notify` sends nothing until Ben picks a topic. The camera service whose pattern the plan mentions went with the Pi's reset.
- **The summary** now also records the peak temperature and the number of pauses.
- **The inbox** carries all five messages as `{"op", "id", ...}` lines. `review.to_inbox` writes them, and block 6's outbox uses the same format. A line without `op` is still a vote.

## Block 4 (Pi): the service

`deploy/sonic-nursery.service` in the repo: a **user service** (Ben's choice, 4 December), so Claude can start, stop and restart it over SSH with no password. Every code update in blocks 6 to 8 needs a restart. The one sudo command, run by Ben once: `sudo loginctl enable-linger bencpi`, so the user's services start at boot.

```ini
[Unit]
Description=sonic-bin nursery (breeds the chip population)

[Service]
WorkingDirectory=%h/sonic-bin
Environment=SONIC_BIN_HEADLESS=1
ExecStart=%h/sonic-bin/.venv/bin/python -m sonic_bin.evo.overnight --forever --notify
Nice=15
CPUQuota=200%
Restart=on-failure
RestartSec=60
KillMode=mixed
TimeoutStopSec=60

[Install]
WantedBy=default.target
```

(`--forever` reads root, workers and so on from `[nursery]`. The Pi passes the CPU controller to user services, so `CPUQuota` holds.) Install: `systemctl --user enable --now ~/sonic-bin/deploy/sonic-nursery.service`. The unit file stays in the repo, so a `git pull` updates it (then `systemctl --user daemon-reload`). Check it: start it, watch `logs/overnight.log` and `systemctl --user status sonic-nursery` for 10 minutes, reboot the Pi, and confirm it comes back and carries on (the id counter continues, nothing is lost). Add two lines to README: how to see it and how to stop it.

Done when: births keep arriving after a reboot.

*Done 4 December. Ben rebooted the Pi at 16:06:*
- The breeder stopped cleanly: its `end:` line was written and so was its final checkpoint. It started again 20 s after boot, at 47 °C.
- Nothing was lost: the record still had all 224 organisms, and the id counter carried on from 236.
- The Mac's pull at 16:12 brought c00241 to c00244, all born after the reboot.
- The clip page failed once at boot, because the Pi had no network address yet. It came up on its 30 s retry, as `Restart=on-failure` intends.
- The clip refill ran 10 minutes after boot, as its timer says.

## Block 5 (Mac, code in the repo): sync

`sonic_bin/tools/pi_sync.py` (Python, so it runs the same way as everything else):

- `pull`: rsync the Pi's `evo/styles/chip/` into the Mac's `evo/styles/chip/`. Copy `genomes/`, `bookmarks/`, `founders/`, `state.json`, `lineage.json` and `taste.md`; skip `snapshots/`. rsync writes each file to a temp name and renames it, so a sonic-bin that's running never reads half a file. Also skip `archive/` unless `--all` is given (an option for reviews).
- `push`: send the Mac's `evo/styles/chip/outbox.jsonl` to the end of the Pi's `inbox.jsonl` over ssh. Rename the outbox to `outbox.sending` first. Remove it only when the ssh command succeeds; on failure, put the lines back so nothing is lost or sent twice.
- `status`: is the Pi reachable, is the nursery running, births since the last pull, the latest log line.
- If the Pi can't be reached, both commands say so in one line and exit without harm. sonic-bin keeps playing the last copy.

Tests: push survives a failed ssh (lines kept), a second push doesn't send twice, pull leaves no partial files (fake remote as a local folder).

*Done 4 December (written on the Mac; `tests/test_pi_sync.py`):*
- **push** doesn't append to the Pi's `inbox.jsonl`: the breeder renames that file ten times a second, so an append over ssh could land in a file already read and be lost. Each push instead arrives as one whole file, `inbox-<hash>.jsonl` (written under a temporary name, then moved), and the breeder reads those as well. The name is the content's hash, so a push repeated after a lost answer replaces its own file instead of sending the votes twice.
- **pull** uses `rsync --delay-updates`: every file arrives under a temporary name and all move into place at the end.
- **status** also shows the Pi's temperature, since it has no cooling.
- In the tests the "Pi" is a folder on the Mac reached through a stand-in ssh, so the real rsync and shell commands run.

## Block 5b (code in the repo): the fossil record

Added 4 December (Ben's choice), after block 2 found that `lineage.json` grows about 1 KB per birth and is rewritten at least twice per birth. Real evolution keeps no record of the dead: the living carry their history. So:

1. **`lineage.json` keeps only what's in play:** the living, bookmarks, the one playing, founders, anything voted on or played live, and the newest 200 births. Evolve mode's record: 470 of 4,470 entries, 0.5 MB instead of 4.2 MB.
2. **Everything else becomes a fossil.** Every 50 births (and at the breeder's start), the breeder appends the leavers once to `fossils/<year-month>.jsonl`, and only then rewrites `lineage.json` without them. Never rewritten, never deleted. A crash in between leaves an entry in both files, never in neither.
3. **Each entry carries its founder lines** (`roots`, set at birth from its parents, like mitochondrial DNA). The family cap and the return of extinct founders used ancestry only for this. The first split computes them for every entry from the full record.
4. **A late vote, report or bookmark on a fossil** brings its entry back into `lineage.json` first (searching the newest month first), then counts.
5. **Readers that want all of history** read both (`population.history`): the review report, the donor pools, the four-node window's family line for donors. The TouchDesigner tree shows what's in play, which is already its recent slice. `pi_sync pull` copies `fossils/` too.
6. **The nursery's own disk limit:** `[nursery] max_disk_mb = 20000`. The dead organisms' genomes in `archive/` still grow about 2 GB a year (written once each); the 4 GB free-space stop still guards the card.
7. The save after a new id is taken writes only `state.json`.

Tests: every entry is in exactly one file after a split (or both, after a simulated crash); a vote on a fossil counts and brings it back; stored founder lines equal the old ancestor walk on evolve mode's real record; breeding continues across a split (ids and generations); `history` returns every entry once.

*Done 4 December (`tests/test_fossils.py`):* on a copy of evolve mode's real record the first split moved 4,000 of its 4,470 entries to the fossils; the founder lines stored for all 4,470 equal the old ancestor walk. In a 400-birth run with a split every 50, the record in play never held more than 219 entries. The real record test skips on the Pi, where evolve mode's record doesn't exist (it isn't in git).

## Block 6 (Mac, code in the repo): play from the Pi

`[nodes] breeder = "pi"` (alternative `"local"`, today's behaviour):

- `NodesEvolution` doesn't start a breeder process.
- Everything that went into the breeder's queue (`vote`, `live`, `unhealthy`, `bookmark`, `playing`) is written to `evo/styles/chip/outbox.jsonl` instead, in the inbox format. Donors from `evo/` still vote in `evo/`'s inbox, as today.
- At start it pulls. Every `pull_min` minutes (default 10) it pulls in a background thread, never on the audio thread. The population is already re-read when its files change (mtime), so newcomers from the Pi show up by themselves. At quit, and every `pull_min`, it pushes.
- The habitat page shows "breeder: Pi" with the time of the last pull, and a warning when the Pi hasn't been reached for 30 minutes.
- **Guard against a second writer:** with `breeder = "pi"`, `python -m sonic_bin.evo.overnight --root evo/styles/chip` on the Mac refuses to start and says why.
- S saves (combos) stay on the Mac. Their votes go through the outbox like any other vote.

Tests: no breeder process starts, each message type lands in the outbox, a newcomer is chosen from a pulled copy, the guard refuses.

Check it live: play `python3 run.py nodes` for 10 minutes, press + on two organisms and S once, quit. Then confirm on the Pi that the votes are in `state.json` and in the taste summary.

*Done 4 December (`tests/test_play_from_pi.py`); the live check passed the same day:*
- The four-node mode only ever sent votes (+ / − and saves). They now go through `_send`: on the breeder's queue, or with `breeder = "pi"` into the outbox.
- A vote counts for the Pi's population if its record or its id says so (`c` and five digits): a newborn may not have reached the Mac's copy yet. Donors from `evo/` vote in `evo/`'s inbox, as before.
- Only the nursery's population (`[nursery] root`) is bred on the Pi; another style would keep its own local breeder.
- The guard recognises the Pi by its hostname (from `[nursery] host`), because the Pi's `config.toml` says `breeder = "pi"` too.
- Smoke run on the Mac (40 s, silent, no page): it pulled 66 births at start, started no breeder process, and pushed at quit. `overnight --root evo/styles/chip` on the Mac is refused, with the reason.
- The page's footer shows "breeder: Pi, last pull HH:MM"; after 30 minutes without the Pi, the red warning line says so.
- **Live check** (Ben, 4 December, 4 minutes at about 80 s lives):
  - His + on c00243 and − on c00085 reached the Pi when he quit; one second later they were in `state.json`, and the taste summary had been rebuilt.
  - His save and his other two + went to the opening four, the `[nodes] donors` from `evo/`. Their votes wait in `evo/inbox.jsonl` for evolve mode; they didn't teach the Pi.
  - So, on Ben's word, the four now open with the population's own living organisms:
    - Set by `[nodes] opening = "population"`; the code is `opening()` in `sonic_bin/nodes/evolution.py`.
    - They're chosen as evolve mode chooses, with fitter and liked ones likelier. Each node gets its own organism, and the scarcest node chooses first.
    - The pulse keeps its donor. `opening = "donors"` brings back the old opening.

## Block 7 (Pi): the clip page on the phone

1. Read `sonic_bin/evo/clips.py` and how its page saved ratings before (it was republished as an artifact). Then serve the same page from the Pi on the home network: a small stdlib server (`sonic_bin/evo/clip_server.py`, so the tests can import it; port 8770) that serves the MP3s and `clips.json` and writes each rating as the one-JSON-file-per-organism the page already produces.
2. Home network only: bind to the LAN address, no port forwarding, not through the portfolio site.
3. `deploy/sonic-clips.timer` (retired 7 Dec, see JOURNAL.md) was to run `clips refill` every 2 hours. Refill does three things: takes in new ratings (they become votes in the Pi's inbox, picked up within a second), drops rated clips, and tops the page back up to `clips_target` (default 12) unrated clips, least certain first. It must not breed: the nursery is already breeding, so refill only clips. Add a `--no-breed` flag if refill breeds today.
4. Phone check: open `http://<pi>:8770/`, rate 5 clips, and confirm 5 new votes in `state.json` within the next refill.

*Done 4 December (`tests/test_clip_page.py`); the phone check passed the same day:*
- The page is the artifact's page with its storage swapped: it saves each rating with `POST rate`, and the server writes it as `ratings/<id>.json`, the same one-file-per-organism form as before. It serves only the page, `clips.json`, `ratings.json` and the clips; anything else is a 404. It listens on the Pi's own LAN address (192.168.1.117 today), so nothing outside the home network sees it.
- The refill is `python -m sonic_bin.evo.clips nursery` (not a `--no-breed` flag): it reads `[clips]` in `config.toml`, sends new ratings as one whole inbox file, and never breeds, takes the inbox or writes the population. The test checks the population files are unchanged byte for byte.
- Votes from nodes mode and the clip page now reach the breeder as whole inbox files (`drop_in`), never as appends to `inbox.jsonl`, which the breeder could be taking at that moment.
- On the Pi: `sonic-clip-page` (a user service, starts at boot) and `sonic-clips.timer` (retired 7 Dec). The first refill made 12 clips in 2 min 12 s of CPU, while the nursery kept breeding; the Pi peaked at 57 °C. Checked from the Mac with reads only: the page, the list of 12, a 20 s MP3, and a 404 outside the page.
- **Phone check** (Ben, 4 December, 16:10):
  - He rated all 12 clips: 1 like, 11 dislikes.
  - The 16:16 refill sent them, and by 16:16:36 all 12 were votes in the Pi's record.
  - With block 6's two votes, the taste model went from 15 to 29 votes. Leaving each vote out in turn, it predicts 76 % of them correctly.

## Block 8 (Pi): the morning summary

`deploy/sonic-digest.timer` at 08:40 runs `python -m sonic_bin.evo.nursery_report`. It sends one ntfy message, readable on a lock screen:

- births and rejections in the last 24 h
- living by part (bass, harmony, melody, texture), niches filled, sound distance
- taste: votes in the last 24 h, the model's accuracy, its one-line summary
- clips waiting, with the page's link
- peak temperature, and any pause or stop

The same text is appended to `logs/nursery-digest.log`, so Claude can read a week of them.

*Done 4 December (`tests/test_digest.py`); Ben subscribed on his phone that day, and a test with the real summary arrived.* On the Pi's real data it reads

```
193 born, 2 rejected (last 24 h)
living 16: bass 3 · harmony 3 · melody 12 · texture 16
niches 5 of 5 · sound distance 0.89
taste: 15 voted on (15 by you) · model right 80% · 15 in all
  from 15 votes: the votes favour sparser
clips waiting: 12 · http://raspberrypi.local:8770/
peak 62 °C, no pauses
```

- Votes count once per organism, as the taste model counts them: five + presses on one organism are one vote. Births and votes include the fossils, so nothing that left the record in play is missed.
- Pauses, stops and crashes come from the nursery's log; a crash is only in a run's `end:` line, which also has that run's own peak temperature.
- Until `[nursery] ntfy_topic` is set on the Pi (an unguessable name, chosen by Ben: anyone who knows it can read the messages), nothing is sent and only the log is written. It's set in the Pi's `config.local.toml`, which git ignores and which wins over `config.toml`: the repo is public, so the topic must never be in it. `sonic-digest.timer` runs at 08:40; `Persistent=true` sends a missed one when the Pi comes back on.

## Afterwards

**Done 11 December** (JOURNAL 17; README "How the experiment is supervised"; `docs/fitness.md` "Where breeding happens"; IDEAS 59-61). In short: the Pi held all week (about 1,400 births a day, peaks 76-78 °C, no pauses or crashes); the taste model stayed near 70 % because the votes stopped after 8 December; the population moved wider and more changing, but not darker, the one direction only the votes ask for.

All blocks and their checks were done on 4 December. A week of data starts then: the first write-up is due around 11 December.

- Update README ("How the experiment is supervised"), `docs/fitness.md` (where breeding happens) and a JOURNAL experiment with the first week's numbers. The questions to answer: does the taste model's accuracy climb with phone ratings, and does the living chip population sound more like Ben's votes?
- Open questions for IDEAS (`open (taste)`): how many clips a day feels right; whether old daily checkpoints should ever be thinned (today nothing is deleted); whether `evo/` (evolve mode) gets a second nursery.
