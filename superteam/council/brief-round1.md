<original_request>
add a /api/history endpoint to the sonic-bin radio that returns the last 20 tracks played. Criteria: runs on the Pi, simple, doesn't slow the stream
</original_request>

## Orchestrator context

- Project folder: /Users/ben/Documents/claude/sound/python-music (repo pasta-beanie/sonic-bin, public). You may read files in it. Do not change anything.
- Ben's stack: Python (one `.venv` per project), TouchDesigner, GLSL, JavaScript, Flask, OSC. Machines: MacBook Pro, Windows PC with an RTX 4070, Raspberry Pi 5.
- Relevant files:
  - `sonic_bin/evo/radio.py`: the whole radio. A stdlib `ThreadingHTTPServer` on the Pi at 127.0.0.1:8771, reached only through a Cloudflare tunnel (radio.bnsh.io). Routes today: GET /radio.json, /fours/<id>.mp3, /stats.json, /verdicts.json, POST /verdict. No `/api/` prefix exists yet. `Answers` caches radio.json and stats.json for 15 s.
  - `docs/radio.md`: how it works. A systemd timer renders one "four" (a 90 s MP3 of four organisms) every 40 minutes; `refill` keeps the newest 10 in `radio.json` (TARGET=10) and deletes older MP3s. 
  - Important fact: there is no server-side stream. The page on bnsh.io/sonic-bin/ fetches radio.json and plays the MP3s itself, one after another with a crossfade, in each listener's browser. The Pi never knows what a given listener is hearing. "Tracks played" must therefore be defined by the design (e.g. fours that went on air, fours that listeners actually fetched/played, ...). The radio only holds 10 fours, so "last 20" reaches past what is on air now.
  - The bnsh.io site's page code lives in another repo (`~/Documents/claude/visuals-web/`), not here.
  - `web/pages.py` (PageHandler, reply_json, LIMITS), `tests/` (unittest, no pytest; there are radio tests).
- Constraints Ben mentioned: runs on the Pi, simple, doesn't slow the stream.
- House rules (sound/python-music/CLAUDE.md): the radio is public and live; never publish what a visitor typed or their address; visitor weights/limits are Ben's taste calls, don't touch. Pi heat matters (renders paused above 68 °C).

You are one member of a design council. Other AI models are answering the same brief independently. Don't try to guess or match them: the council's value is that members differ.

## ROUND 1: propose

Write a design proposal for the request. Output only this markdown:

# Proposal: <one-line title>
Member: <your model name>

## Summary
<3-5 sentences: the design and why>

## Approach
<components, data flow, interfaces, key algorithms, which tools and languages. Concrete enough to build from.>

## Ideas
I1. <a distinct, separable idea in one or two lines>
I2. ...
(3 to 7 ideas, each understandable on its own)

## Risks
- <what could go wrong and how you'd notice>

## Effort
<rough size and the first step>

## What I'd deliberately leave out
- <tempting things this design skips, and why>
