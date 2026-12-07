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
