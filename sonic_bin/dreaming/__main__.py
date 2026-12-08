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
    sk = sub.add_parser("sketch", help="synth dreams: temporary instruments, rendered, heard, mapped for range")
    sk.add_argument("--temps", default="0.4,0.6,0.9", help="comma-separated temperatures")
    sk.add_argument("--per", type=int, default=3, help="dreams per temperature")
    sk.add_argument("--seed", type=int, default=1)
    sk.add_argument("--seconds", type=float, default=16.0)
    sk.add_argument("--mechanisms", default="", help="comma-separated archetypes (default: all, in turn)")
    sk.add_argument("--tag", default="")
    sk.add_argument("--chain", action="store_true", help="each dream misheard from Ears' account of the one before")
    ch = sub.add_parser("chain", help="recursion: each synth dream starts from Ears' account of the one before")
    ch.add_argument("start", help="a dream folder (dream.wav + ears-heard-the-dream/)")
    ch.add_argument("--steps", type=int, default=3)
    ch.add_argument("--temp", type=float, default=0.7)
    ch.add_argument("--seed", type=int, default=1)
    ch.add_argument("--seconds", type=float, default=16.0)
    ch.add_argument("--tag", default="")
    sp = sub.add_parser("spread", help="how many distinct sounds: Ears profiles, nearest neighbours, regions")
    sp.add_argument("folders", nargs="+")
    bl = sub.add_parser("blind", help="a shuffled, level-matched listening set with a hidden key and a voting sheet")
    bl.add_argument("folders", nargs="+", help="dream folders, in any order")
    bl.add_argument("--out", required=True)
    bl.add_argument("--seed", type=int, default=1)
    ba = sub.add_parser("batch", help="one command: synth dreams at 0.9, the most distinct picked, a blind listening set")
    ba.add_argument("--seed", type=int, default=1)
    ba.add_argument("--temp", type=float, default=0.9)
    ba.add_argument("--out", default=None)
    ba.add_argument("--send", action="store_true", help="then send the set's dreams to the Pi's dream page")
    ba.add_argument("--no-steer", action="store_true", help="ignore Ben's votes (the batch as before 7 Dec evening)")
    sd = sub.add_parser("send-dreams", help="send dreams to the Pi's dream page, where Ben votes + (founder) or - (drop)")
    sd.add_argument("folders", nargs="+", help="dream folders, or a listening set / batch folder (its key.json lists them)")
    fs = sub.add_parser("set-founders", help="the + clips of a voted blind set as founder genomes in evo/founders/ "
                        "(a synth dream rides on a host organism as its bed); sends nothing")
    fs.add_argument("folder", help="the listening set, e.g. ears/dreams/listening/20261207_synth-dreams")
    fs.add_argument("--host", default=None, help="the organism a synth dream rides on (default: the fittest living)")
    vp = sub.add_parser("vote-page", help="a page to play a blind set and vote + or - on each clip (saves into VOTES.md)")
    vp.add_argument("folder", nargs="?", default=None, help="a listening set (default: the newest)")
    vp.add_argument("--port", type=int, default=8772)
    vp.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "send-dreams":
        import json as _j
        from pathlib import Path
        from .dream import ROOT as _R
        from .desk import send_dreams
        folders = []
        for f in a.folders:
            p = Path(f) if Path(f).is_absolute() else _R / f
            if (p / "key.json").exists():                       # a set: the dreams it was made from
                folders += [c["folder"] for c in _j.loads((p / "key.json").read_text())["clips"]]
            else:
                folders.append(str(p))
        print(send_dreams(folders))
        return 0
    if a.cmd == "set-founders":
        from pathlib import Path
        from .dream import ROOT as _R
        from .founder import from_set
        f = Path(a.folder)
        for p in from_set(f if f.is_absolute() else _R / f, host_id=a.host):
            print(p)
        return 0
    if a.cmd == "vote-page":
        from .vote_page import serve
        serve(a.folder, a.port, not a.no_browser)
        return 0
    if a.cmd in ("batch", "sketch", "chain", "dream", "render"):     # the commands that write audio (Mac only)
        from ..tools.disk import room
        room("dreaming")
    if a.cmd == "batch":
        from .sketch import cmd_batch
        got = cmd_batch(a.seed, a.temp, a.out, steer=not a.no_steer)
        if a.send:
            import json as _j
            from .desk import send_dreams
            print(send_dreams([c["folder"] for c in _j.loads((got / "key.json").read_text())["clips"]]))
        return 0
    if a.cmd == "sketch":
        from .sketch import cmd_sketch
        cmd_sketch([float(t) for t in a.temps.split(",")], a.per, a.seed, a.seconds,
                   [m for m in a.mechanisms.split(",") if m] or None, a.tag, a.chain)
        return 0
    if a.cmd == "chain":
        from .sketch import cmd_chain
        cmd_chain(a.start, a.steps, a.temp, a.seed, a.seconds, a.tag)
        return 0
    if a.cmd == "spread":
        from .spread import main as spread_main
        spread_main(a.folders)
        return 0
    if a.cmd == "blind":
        from .blind import make
        make(a.folders, a.out, a.seed)
        return 0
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
