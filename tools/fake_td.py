"""A stand-in for TouchDesigner: sends plausible /td/... values to sonic-bin (port 7001).

    python tools/fake_td.py                     slow smooth drift on all four channels
    python tools/fake_td.py --set motion=0.9    hold a channel (others drift); repeatable
    python tools/fake_td.py --unstable          chase the sound on purpose, to test the damper
    python tools/fake_td.py --seconds 60        stop after a minute (sonic-bin should say "TD lost")

Drift: each channel is a sum of three slow sines (periods 30-120 s, random phases),
like Perlin noise: smooth, never repeating exactly, mostly between 0.15 and 0.85.

--unstable: listens to sonic-bin's own /sb/events/density (the phase 8 contract on port 7000,
so TouchDesigner must not be using that port at the same time) and drives the channel
motion hard against it, 1.5 s late (the other channels drift). A delayed, high-gain opponent is
exactly what makes a loop hunt: sound and image chase each other.
"""
from __future__ import annotations

import argparse
import math
import random
import threading
import time
from collections import deque

CHANNELS = ("brightness", "motion", "edges", "colour")
# channel -> (sound sensor, sign of the wire's gain); only motion -> density is chased below
CHASE = {"motion": ("density", +1), "edges": ("roughness", +1), "brightness": ("silence", -1),
         "colour": ("novelty", +1)}


def drift_fn(seed: int):
    rnd = random.Random(seed)
    parts = [(rnd.uniform(30, 120), rnd.uniform(0, 2 * math.pi), a) for a in (0.2, 0.1, 0.05)]
    return lambda t: 0.5 + sum(a * math.sin(2 * math.pi * t / p + ph) for p, ph, a in parts)


class SoundEars:
    """Latest sonic-bin values from the /sb/ contract (for --unstable)."""

    def __init__(self, port: int):
        from pythonosc.dispatcher import Dispatcher
        from pythonosc.osc_server import ThreadingOSCUDPServer
        self.hist = {s: deque(maxlen=2000) for s, _ in CHASE.values()}
        d = Dispatcher()
        d.map("/sb/events/density", self._on)
        self.server = ThreadingOSCUDPServer(("0.0.0.0", port), d)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _on(self, addr, *args):
        name = addr.rsplit("/", 1)[-1]                     # /sb/events/density -> density
        if name in self.hist and args:
            self.hist[name].append((time.time(), float(args[0])))

    def late(self, name: str, delay: float):
        """(value delay seconds ago, mean of the last 20 s) or None."""
        h = self.hist[name]
        if len(h) < 10:
            return None
        now = time.time()
        old = [v for t, v in h if t <= now - delay]
        recent = [v for t, v in h if t >= now - 20]
        if not old or not recent:
            return None
        return old[-1], sum(recent) / len(recent)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=7001)
    ap.add_argument("--rate", type=float, default=30.0, help="messages per second per channel (TD: ~30)")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="hold a channel at a value, e.g. motion=0.9 or custom/pulse=0.2")
    ap.add_argument("--unstable", action="store_true", help="chase the sound (tests the damper)")
    ap.add_argument("--listen", type=int, default=7000, help="--unstable: the port sonic-bin sends /sb/... to")
    ap.add_argument("--seconds", type=float, default=0, help="stop after this long (0 = until Ctrl-C)")
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args(argv)

    from pythonosc.udp_client import SimpleUDPClient
    out = SimpleUDPClient(args.host, args.port)
    held = {}
    for s in args.set:
        k, _, v = s.partition("=")
        held[k.strip()] = max(0.0, min(1.0, float(v)))
    drift = {c: drift_fn(args.seed * 31 + i) for i, c in enumerate(CHANNELS)}
    ears = SoundEars(args.listen) if args.unstable else None
    chase = {c: 0.5 for c in CHANNELS}
    print(f"fake_td -> {args.host}:{args.port}  {'UNSTABLE (chasing the sound)' if ears else 'drift'}"
          + (f"  held {held}" if held else "") + "   Ctrl-C to stop")
    t0 = time.time()
    period = 1.0 / args.rate
    next_t = t0
    last_print = 0.0
    try:
        while not args.seconds or time.time() - t0 < args.seconds:
            t = time.time() - t0
            vals = {}
            for c in CHANNELS:
                v = drift[c](t)
                if ears is not None and c == "motion":     # chase on the one wire every piece has
                    sensor, sign = CHASE[c]
                    got = ears.late(sensor, 1.5)
                    if got is not None:
                        late, mean = got
                        # push the target the opposite way, hard (x8), from 1.5 s ago
                        want = 0.5 - 8.0 * sign * (late - mean)
                        chase[c] += 0.2 * (max(0.0, min(1.0, want)) - chase[c])
                        v = chase[c]
                vals[c] = held.get(c, max(0.0, min(1.0, v)))
            for k, v in held.items():
                if k not in vals:
                    vals[k] = v
            for k, v in vals.items():
                out.send_message(f"/td/{k}", float(v))
            if time.time() - last_print > 2.0:
                last_print = time.time()
                print("  ".join(f"{k} {v:.2f}" for k, v in vals.items()), flush=True)
            next_t += period
            time.sleep(max(0.0, next_t - time.time()))
    except KeyboardInterrupt:
        pass
    print("fake_td stopped (sonic-bin should show 'TD lost' within a second)")


if __name__ == "__main__":
    main()
