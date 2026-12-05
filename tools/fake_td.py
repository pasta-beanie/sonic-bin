"""A stand-in for TouchDesigner: sends plausible /td/... values to sonic-bin (port 7001).

    python tools/fake_td.py                     slow smooth drift on all four channels
    python tools/fake_td.py --set motion=0.9    hold a channel (others drift); repeatable
    python tools/fake_td.py --seconds 60        stop after a minute (sonic-bin should say "TD lost")
    python tools/fake_td.py --count             also listen to sonic-bin's /sb/ messages (port 7000)
                                                and print each address's rate when it stops

Drift: each channel is a sum of three slow sines (periods 30-120 s, random phases),
like Perlin noise: smooth, never repeating exactly, mostly between 0.15 and 0.85.

"""
from __future__ import annotations

import argparse
import math
import random
import threading
import time

CHANNELS = ("brightness", "motion", "edges", "colour")


def drift_fn(seed: int):
    rnd = random.Random(seed)
    parts = [(rnd.uniform(30, 120), rnd.uniform(0, 2 * math.pi), a) for a in (0.2, 0.1, 0.05)]
    return lambda t: 0.5 + sum(a * math.sin(2 * math.pi * t / p + ph) for p, ph, a in parts)


class Counter:
    """Every /sb/ message sonic-bin sends (port 7000): how many per address, and the gaps."""

    def __init__(self, port: int):
        from pythonosc.dispatcher import Dispatcher
        from pythonosc.osc_server import ThreadingOSCUDPServer
        self.times: dict = {}
        self.last: dict = {}
        d = Dispatcher()
        d.set_default_handler(self._on)
        self.server = ThreadingOSCUDPServer(("127.0.0.1", port), d)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _on(self, addr, *args):
        self.times.setdefault(addr, []).append(time.time())
        self.last[addr] = args[0] if args else None

    def report(self, seconds: float) -> str:
        lines, total = [], 0
        for a in sorted(self.times):
            ts = self.times[a]
            total += len(ts)
            gap = min((t1 - t0 for t0, t1 in zip(ts, ts[1:])), default=0.0)
            lines.append(f"  {a:28s} {len(ts) / seconds:6.1f}/s   shortest gap {1000 * gap:5.1f} ms   last {self.last[a]!r}")
        return "\n".join([f"sonic-bin sent {total / seconds:.1f} messages a second to {len(self.times)} addresses:"] + lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=7001)
    ap.add_argument("--rate", type=float, default=30.0, help="messages per second per channel (TD: ~30)")
    ap.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                    help="hold a channel at a value, e.g. motion=0.9 or custom/pulse=0.2")
    ap.add_argument("--listen", type=int, default=7000, help="--count: the port sonic-bin sends /sb/... to")
    ap.add_argument("--seconds", type=float, default=0, help="stop after this long (0 = until Ctrl-C)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--count", action="store_true", help="count what sonic-bin sends on --listen and print the rates")
    args = ap.parse_args(argv)

    from pythonosc.udp_client import SimpleUDPClient
    out = SimpleUDPClient(args.host, args.port)
    held = {}
    for s in args.set:
        k, _, v = s.partition("=")
        held[k.strip()] = max(0.0, min(1.0, float(v)))
    drift = {c: drift_fn(args.seed * 31 + i) for i, c in enumerate(CHANNELS)}
    counter = Counter(args.listen) if args.count else None
    print(f"fake_td -> {args.host}:{args.port}  drift"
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
    if counter is not None:
        print(counter.report(max(1e-9, time.time() - t0)))
    print("fake_td stopped (sonic-bin should show 'TD lost' within a second)")


if __name__ == "__main__":
    main()
