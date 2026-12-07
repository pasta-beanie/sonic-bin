import argparse
import sys

from .dream import cmd_dream, cmd_founders, cmd_render, cmd_vote


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sonic_bin.dreaming", description="Dreaming Ears: mishear, render, listen")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dream", help="five dreams of an Ears session, rendered and heard, into ears/dreams/")
    d.add_argument("session", help="an Ears session folder (read only)")
    d.add_argument("--seconds", type=float, default=20.0)
    d.add_argument("--seed", type=int, default=7, help="which mishearings get picked")
    r = sub.add_parser("render", help="render and hear five dreams Claude wrote (a dreams file, /dream)")
    r.add_argument("dreams")
    v = sub.add_parser("vote", help="Ben's + or - on each dream, logged in docs/dream-log.md")
    v.add_argument("folder")
    v.add_argument("--votes", required=True)
    v.add_argument("--note", default="")
    fo = sub.add_parser("founders", help="the + dreams of a voted run as founder genomes in evo/founders/")
    fo.add_argument("folder")
    se = sub.add_parser("send-founders", help="copy dream founders to the Pi's population (breeding keeps running)")
    se.add_argument("paths", nargs="+")
    a = ap.parse_args(argv)
    if a.cmd == "founders":
        cmd_founders(a.folder)
        return 0
    if a.cmd == "send-founders":
        from pathlib import Path
        from .founder import send
        print(send([Path(p) for p in a.paths]))
        return 0
    if a.cmd == "dream":
        cmd_dream(a.session, a.seconds, a.seed)
        return 0
    if a.cmd == "render":
        cmd_render(a.dreams)
        return 0
    return cmd_vote(a.folder, a.votes, a.note)


if __name__ == "__main__":
    sys.exit(main())
