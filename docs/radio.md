# The radio: sonic-bin on bnsh.io (7 December 2026)

Anyone can listen to sonic-bin at **https://bnsh.io/sonic-bin/**, vote and write notes. It all counts on the Pi.

## How it works

1. **The Pi renders fours.** Every 40 minutes (`sonic-radio-refill.timer`) the Pi picks four organisms from its living population, one for each part, the way the live set picks its opening four (fitter and liked ones likelier). It hears them together in the ambient world, exactly as an audition does, and keeps 90 seconds from after the opening build as an MP3 (−16 LUFS, the usual limiter at −1 dBTP). It keeps the newest 10 and makes one at a time, about 1.5 minutes of one core. Nothing is rendered above 68 °C (on 7 Dec two renders in a row took the Pi from 60 to 78.5 °C, just under the nursery's 80 °C pause), and the nursery never stops for it.
2. **The page plays them like a radio.** bnsh.io/sonic-bin/ fetches the fours from the Pi and plays them one after another with an 8-second crossfade, showing which organism plays the drone, the pad, the texture and the accents.
3. **Visitors judge what they hear.** Under each part: **+**, **−** and a note.
   - **+ / −**: one vote by `visitor`, straight into the nursery's inbox; the breeder counts it within a second. It moves the organism's fitness exactly as a vote of yours does. In the taste model (which learns *your* taste) visitors weigh 0.5, and all visitors together are one voter, so only the first visitor vote on an organism trains it.
   - **No kicks** (your choice, 7 Dec): the page has no kick button and the server refuses one. The few given before stay counted as strong down-votes (−2); they never retired anything. Only your kicks on the habitat page retire.
   - **note**: kept on the Pi in the population's `visitor-notes.jsonl`. The Mac's pull brings it back for `/notes`. Notes are never shown on the page, so nothing a stranger types is published.
   - A part that makes no sound in its world takes notes only (GLOSSARY: Silent part).
   - One vote per visitor per organism, 3 notes per organism, 60 verdicts an hour. A visitor is a salted hash of their address; the address itself is never stored or logged.
4. **"Counted" means counted.** After a vote the page asks the Pi how far it got: *sent* (in the nursery's inbox) and then *counted* (the breeder has it). The page also shows the nursery's births and the totals of every visitor verdict.

## The door: a Cloudflare tunnel

The radio server (`sonic-radio.service`) listens on `127.0.0.1:8771` on the Pi, nothing else. A Cloudflare tunnel carries `https://radio.bnsh.io` to it. The tunnel connects outwards from the Pi, so no port is opened on the router, and it reaches only the radio: not the dream desk, the Nursery page or SSH.

### Setting it up (once, on the Pi: these need your password and your Cloudflare login)

```bash
# 1. install cloudflared (Cloudflare's Debian package)
sudo mkdir -p --mode=0755 /usr/share/keyrings
curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
echo 'deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main' | sudo tee /etc/apt/sources.list.d/cloudflared.list
sudo apt-get update && sudo apt-get install cloudflared

# 2. log in: it prints a link; open it and pick bnsh.io
cloudflared tunnel login

# 3. the tunnel and its name
cloudflared tunnel create sonic-radio
cloudflared tunnel route dns sonic-radio radio.bnsh.io
```

Then write `~/.cloudflared/config.yml` (the tunnel id is printed by `create`):

```yaml
tunnel: <the tunnel id>
credentials-file: /home/bencpi/.cloudflared/<the tunnel id>.json
ingress:
  - hostname: radio.bnsh.io
    service: http://127.0.0.1:8771
  - service: http_status:404
```

and run it as a service that starts at boot:

```bash
sudo cloudflared --config /home/bencpi/.cloudflared/config.yml service install
```

### The radio itself (from the Mac over SSH, after `git pull` on the Pi)

```bash
systemctl --user enable --now ~/sonic-bin/deploy/sonic-radio.service
systemctl --user link ~/sonic-bin/deploy/sonic-radio-refill.service
systemctl --user enable --now ~/sonic-bin/deploy/sonic-radio-refill.timer
.venv/bin/python -m sonic_bin.evo.radio make 3     # the first three fours now
```

Check: `curl https://radio.bnsh.io/stats.json`.

## Turning it off

`systemctl --user stop sonic-radio` closes the door (the page says the radio is off air); `sudo systemctl stop cloudflared` closes the tunnel. Breeding carries on either way.

## Settings

`config.toml [radio]`: host, port, where the fours live (`renders/radio` on the Pi), how many are on air and how many each refill makes. The rules on verdicts (weights, limits) are at the top of `sonic_bin/evo/radio.py` and in IDEAS 52.

## Public ecosystem (Dec 2026)

A running log of the six features that bring more of the ecosystem to the radio page (family tree, crowd vs curator, steward's diary, Ears on air, dream hour, fossil record), one at a time.

### 1. Family tree strip (8 Dec)

- **What a visitor sees:** under each part, a small line drawing: grandparents on the left, parents in the middle, the organism playing on the right, with a plain line such as "1 parent · 1 grandparent" or "A founder: no parents". Hovering or tapping a dot shows its id and generation. Screen readers hear the whole tree as one sentence.
- **What the Pi sends:** each part in `radio.json` gets an optional `family`: its parents (at most two) and their parents, ids and generations only, about 100 to 250 bytes a part. It is worked out once, when the four is rendered (`radio.family_for`), from the record in play, and from the fossils only when an ancestor has left it. Fours made before this carry no family and the page shows no strip for them; after about seven hours (10 fours × 40 min) every four on air has one.
- **Cost on the Pi:** a tenth of a second of reading per four, no listening, no extra files.
- **Not sure about:** most organisms have one parent (a mutated copy), so most strips are a straight line of three dots; a crossover shows the full fork.

### 2. Crowd vs curator, public half (8 Dec)

- **What a visitor sees:** one line under the nursery numbers, such as "Ben and the listeners agreed on seven of the last ten organisms they both voted on". With fewer than ten it says "of the N organisms they have both voted on"; with one, "have both voted on one organism so far, and agreed on it"; with none, no line.
- **How it counts** (`tools/crowd.public`, the same tally as the private crowd page): an organism counts once both Ben's votes and the listeners' votes on it add up above or below zero. Agreeing means both sides like it or both don't. The last ten are the ten whose latest vote is newest.
- **What the Pi sends:** `stats.json` gets an optional `crowd`: two whole numbers, `agreed` and `of`. No ids, no parts, no count of visitors, never a note. Tests check that a note's text and a visitor's address never appear in `stats.json` or `radio.json`.
- **Cost on the Pi:** reading `lineage.json` (about 1 MB) takes 0.02 s, at most once every 15 s while someone has the page open. Needs a restart of `sonic-radio` (the radio server), a second or two off air; breeding is not touched.
- **Not sure about:** on 8 Dec only one organism has votes from both sides, so the line starts very small. Ben's own votes are now visible in aggregate; nothing shows which organism he voted on.

### 3. Steward's diary footer (8 Dec)

- **The route:** the steward acts on the Mac's live set and writes `logs/steward-diary.txt` there. Each round of the Mac's Pi sync (every 10 minutes during a set) now also puts the diary's newest two lines of the last 12 hours on the Pi as `steward-diary.json` in the population folder, whole and replaced each time, and only when they changed (`pi_sync.tell_diary`). The radio server reads it into `stats.json` as an optional `diary` (`radio.diary_lines`), dropping any line older than 12 hours. Pull never brings the file back.
- **What a visitor sees:** a "Tonight, the steward" footer under the nursery with one or two lines, each with its time, such as "16:09 Put a03004 back in the texture: a03115 made the mix too loud or too peaky." The steward's own words, organism ids kept (Ben, 8 Dec). Nothing from visitors.
- **Often empty:** the diary is written only when the steward acts during a live set. With no lines from the last 12 hours, there is no footer.
- **Cost:** about 0.5 KB sent from the Mac at most every 10 minutes during a set; one small file read on the Pi at most every 15 s while the page is open. No heat, nothing growing on either machine.

### 4. Ears on air (8 Dec)

- **Measured first:** on the Pi, one full Ears listen to a 90 s four took 15 s of one core (the render itself takes about 90 s) and took the Pi from 44.1 to 48.5 °C. The nursery already runs the same listen on every newborn. So every four gets one, skipped above 68 °C like the render.
- **What a visitor sees:** under the liner note, "Sounds like" and one line of plain words, such as "dark, warm low end, big slow swells, restless colour, wide". The liner note describes the genes; this line describes the sound.
- **How:** right after a render, Ears listens to the 90 s mix still in memory (`radio.ears_for`) and `ears/describe.for_radio` turns five measures into words: brightness, swell, how much the colour moves, how often notes start, and width (said only when narrow or wide). The cut-offs sit near the quartiles of 616 newborns' pre-listens. radio.json gets an optional `ears`; older fours, or ones too warm to listen to, have none and show no line.
- **Honest limits:** Ears hears the whole mix, so the line names sounds, never parts (a test checks it). Ears often misses soft plucks under the wash (a test four whose genes give "frequent plucked notes" measured almost no note starts), so the line mentions notes only when Ears finds them and never says "no notes".
- **Cost:** about 15 s of one core and a few degrees per four, once every 40 minutes; about 80 bytes in radio.json; no files. Needs only a `git pull` on the Pi: the refill starts fresh each time and the radio server is unchanged.

### 5. Dream hour: dropped (8 Dec)

Ben dropped it before anything was built: the radio keeps picking its fours from the living as before, with no daily "dreamed" four. Nothing changed on the Pi or the page.

## History (11 Dec)

- **The route:** `GET /api/history` answers `{"tracks": [...]}`: the last 20 fours the radio played, newest first.
- **What "played" means:** a four the Pi put on air, like a broadcaster's station log. The Pi has no stream: each listener's browser fetches `radio.json` and plays the MP3s itself, so the Pi never knows what anyone actually heard, and counting MP3 downloads would be wrong (they are cached and preloaded). `made` is when the four was rendered, which is when it went on air.
- **What each track carries:** only what `radio.json` already publishes: `id`, `made`, `seconds`, `key`, `liner`, `ears`, and for each part its `id` and `gen`. No family strips, no visitors' tallies, nothing from the ledger. Each track also has `on_air`: true while it is still in the playlist and its MP3 can be played; only the newest 10 are (the refill deletes older MP3s). A test checks that no visitor hash, note text, address, tallies or family ever appear.
- **How it is kept:** each refill (and a hand-run `make`) writes `history.json` next to `radio.json`, whole, right after the playlist: the fours on air now, then the history before, without repeats, cut to 20. Because it is rebuilt from the whole playlist, a write that is lost is made good by the next refill. If the write fails, the log says so and the four still goes on air.
- **First deploy:** with no `history.json` yet, the route answers with the fours on air now. It reaches 20 after about seven hours (10 more refills). Nothing is back-filled.
- **Cost on the Pi:** one file of about 5 KB written every 40 minutes; at most one small read every 15 s, and the answer may be kept by Cloudflare for 60 s (`on_air` can be about a minute stale). `/radio.json` and the MP3s are unchanged. Needs a `git pull` and a restart of `sonic-radio` on the Pi (a second or two off air; breeding is not touched).
