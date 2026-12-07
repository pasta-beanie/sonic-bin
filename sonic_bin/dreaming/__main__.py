import argparse
import sys

from .dream import cmd_dream, cmd_vote


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m sonic_bin.dreaming", description="Dreaming Ears: mishear, render, listen")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dream", help="five dreams of an Ears session, rendered and heard, into ears/dreams/")
    d.add_argument("session", help="an Ears session folder (read only)")
    d.add_argument("--seconds", type=float, default=20.0)
    d.add_argument("--seed", type=int, default=7, help="which mishearings get picked")
    v = sub.add_parser("vote", help="Ben's + or - on each dream, logged in docs/dream-log.md")
    v.add_argument("folder")
    v.add_argument("--votes", required=True)
    v.add_argument("--note", default="")
    a = ap.parse_args(argv)
    if a.cmd == "dream":
        cmd_dream(a.session, a.seconds, a.seed)
        return 0
    return cmd_vote(a.folder, a.votes, a.note)


if __name__ == "__main__":
    sys.exit(main())
