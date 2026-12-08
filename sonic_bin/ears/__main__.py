"""Ears command line.

  python -m sonic_bin.ears listen --seconds 20              listen to the running engine
  python -m sonic_bin.ears listen --offline primes --seconds 20 [--seed 3] [--skip 10] [--solo p2,p3]
  python -m sonic_bin.ears listen --wav some.wav
  python -m sonic_bin.ears compare A B                      A, B: session folders, 'latest', 'previous' or part of a name
  python -m sonic_bin.ears ls
  python -m sonic_bin.ears prune [--days 7]                 drop session audio older than that (summaries and images stay)

Every listen ends with that prune (7 days). A session keeps its audio however old if a dream was made
from it or a log or doc names it (session.protected). A listen does not start under 5 GB free (tools/disk.py).
"""
from __future__ import annotations

import argparse
import sys


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m sonic_bin.ears")
    sub = ap.add_subparsers(dest="cmd", required=True)
    li = sub.add_parser("listen", help="capture and analyse")
    li.add_argument("--seconds", type=float, default=20.0)
    li.add_argument("--offline", metavar="PIECE", help="render this piece through the engine instead of listening live")
    li.add_argument("--seed", type=int)
    li.add_argument("--skip", type=float, default=0.0, help="offline: seconds of the piece to skip first")
    li.add_argument("--solo", help="offline: comma-separated layers to solo")
    li.add_argument("--mute", help="offline: comma-separated layers to mute")
    li.add_argument("--wav", help="analyse a WAV file instead")
    li.add_argument("--genome", help="render an organism (by id: evo/styles/ambient first, then evo/ and the archives), "
                                     "in its room unless --dry")
    li.add_argument("--name", help="label for the session folder")
    li.add_argument("--depth", action="store_true", help="offline: with the room and echo, as live (a genome always is)")
    li.add_argument("--dry", action="store_true", help="genome: without its room and echo")
    li.add_argument("--no-images", action="store_true")
    co = sub.add_parser("compare", help="compare two sessions")
    co.add_argument("a")
    co.add_argument("b")
    co.add_argument("--name")
    sub.add_parser("ls", help="list sessions")
    pr = sub.add_parser("prune", help="drop the audio of old sessions (summaries and images stay)")
    pr.add_argument("--days", type=float, default=7.0)
    args = ap.parse_args(argv)

    if args.cmd == "listen":
        from . import capture, session
        from ..tools.disk import room
        room("ears")
        if args.wav:
            cap = capture.from_wav(args.wav)
        elif args.genome:
            from ..evo import audition
            from ..evo.genome import GenomeError, validate
            from ..nodes.group import load_genome
            try:
                g = validate(load_genome(args.genome))[0]
            except (FileNotFoundError, GenomeError) as ex:
                print(f"ears: no ambient genome {args.genome!r} ({ex})")
                return 1
            cap = audition.capture(g, args.seconds, seed=args.seed, skip=args.skip, depth=not args.dry)
        elif args.offline:
            solo = args.solo.split(",") if args.solo else None
            mutes = args.mute.split(",") if args.mute else ()
            cap = capture.from_offline(args.offline, args.seconds, seed=args.seed, solo=solo, mutes=mutes, skip=args.skip,
                                       depth=args.depth)
        else:
            try:
                cap = capture.from_live(args.seconds)
            except RuntimeError as ex:
                print(f"ears: {ex}")
                return 1
        out = session.save(cap, args.name, images=not args.no_images)
        print(f"ears: {cap.label} ({cap.source}, {cap.seconds:.1f} s) -> {out}")
        print((out / "summary.md").read_text())
        n, mb = session.prune()             # the storage rule: old audio goes, notes and images stay
        if n:
            print(f"ears: dropped the audio of {n} session(s) older than {session.KEEP_DAYS:g} days, {mb:.0f} MB freed")
        return 0
    if args.cmd == "compare":
        from .compare import compare
        out = compare(args.a, args.b, args.name)
        print(f"ears: comparison -> {out}")
        print((out / "compare.md").read_text())
        return 0
    if args.cmd == "prune":
        from .session import prune
        n, mb = prune(args.days)
        print(f"ears: dropped the audio of {n} session(s) older than {args.days:g} days, {mb:.0f} MB freed")
        return 0
    if args.cmd == "ls":
        from .session import SESSIONS
        for d in sorted(SESSIONS.glob("*")):
            print(d.name)
        return 0


if __name__ == "__main__":
    sys.exit(main())
