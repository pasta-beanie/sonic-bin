"""The four-node mode's TouchDesigner contract (overnight plan block 3): a few /sb/ addresses,
every value 0-1 (the style a string), smoothed, never more than 30 a second per address."""
import socket
import time
import unittest

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
import sonic_bin.nodes.group as G
from sonic_bin.nodes.group import NODES, ROLES, build_group
from sonic_bin.tools.offline import render

SR = 48000
FOUNDERS = {"pulse": "chip", "bass": "chip", "harmony": "breath", "melody": "automaton", "texture": "lattice"}
SOLO = {r: [] for r in ROLES}
CONTRACT = {f"/sb/node/{r}" for r in NODES} | {f"/sb/node/{r}/energy" for r in NODES} | {
    "/sb/pulse/beat", "/sb/pulse/bar", "/sb/chord/change", "/sb/score", "/sb/style"}


class TestNodesContract(unittest.TestCase):
    def test_every_step_carries_each_node_s_level_and_the_beat_and_bar(self):
        m = build_group(FOUNDERS, candidates=SOLO, style="chip")
        inst = PieceInstance(m, 1, SR, defaults()["safety"])
        r = render(inst, 40.0, sr=SR, capture_pre=False)
        steps = [e for e in r.events if e[1] == "nodestep"]
        n_steps = len([e for e in r.events if e[1] == "step"])
        self.assertEqual(len(steps), n_steps)
        spb = inst.steps_per_bar // inst.beats_per_bar
        self.assertEqual(sum(e[3] for e in steps), -(-len(steps) // spb))          # a beat every spb steps
        self.assertEqual(sum(e[4] for e in steps), -(-len(steps) // inst.steps_per_bar))
        for e in steps:
            self.assertEqual(set(e[2]), set(NODES))
        rows = sorted((e[0], e[2]) for e in r.events if e[1] == "nodes")
        n_rest = n_play = 0
        for e in steps:                                      # a resting node sounds on no layer (level 0)
            before = [row for t, row in rows if t <= e[0]]
            for role in NODES:
                if before and before[-1][role][2] == "resting":
                    self.assertEqual(e[2][role], ())
                    n_rest += 1
                elif before:
                    self.assertEqual(len(e[2][role]), len(G.SLOTS[role]))
                    n_play += 1
        self.assertGreater(n_rest, 0)
        self.assertGreater(n_play, n_rest)
        self.assertEqual([e[2] for e in r.events if e[1] == "style"], ["chip"])

    def test_live_the_contract_is_small_0_to_1_and_capped(self):
        from pythonosc.osc_message import OscMessage
        from sonic_bin.engine.audio import Engine, NullStream
        from sonic_bin.osc.sender import EventPump, OscOut
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.05)
        port = sock.getsockname()[1]
        cfg = defaults()
        oc = dict(cfg["osc"], port=port, chop_port=port)
        eng = Engine(SR, 4096, cfg["safety"])
        stream = NullStream(eng, cfg["audio"])
        pump = EventPump(eng, stream, oc, OscOut(oc))
        sent = []
        pump.listeners.append(lambda a, args: a.startswith("/sb/") and sent.append((time.perf_counter(), a)))
        stream.start()
        pump.start()
        m = build_group(FOUNDERS, candidates=SOLO, style="chip")
        eng.commands.push("play", PieceInstance(m, 1, SR, cfg["safety"]))
        msgs, t0 = [], time.time()
        while time.time() < t0 + 6.0:
            try:
                data = sock.recv(65536)
            except socket.timeout:
                continue
            msg = OscMessage(data)
            msgs.append((time.time(), msg.address, list(msg.params)))
        stream.stop()
        pump.stop()
        sock.close()
        addrs = {a for _, a, _ in msgs}
        self.assertEqual(addrs, CONTRACT - {"/sb/chord/change"} | (addrs & {"/sb/chord/change"}))
        self.assertTrue({"/sb/node/bass", "/sb/pulse/beat", "/sb/style", "/sb/score"} <= addrs)
        for _, a, args in msgs:
            if a == "/sb/style":
                self.assertEqual(args, ["chip"])
            elif a in ("/sb/pulse/beat", "/sb/pulse/bar", "/sb/chord/change"):
                self.assertEqual(args, [1])
            else:
                self.assertTrue(0.0 <= args[0] <= 1.0, (a, args))
        for a in addrs:
            ts = sorted(t for t, x in sent if x == a)
            self.assertTrue(all(t1 - t0 >= 1 / 30 - 1e-6 for t0, t1 in zip(ts, ts[1:])), a)
        for role in NODES:                                   # each node is heard (all start out playing)
            self.assertGreater(max(args[0] for _, a, args in msgs if a == f"/sb/node/{role}"), 0.2, role)
        beats = [t for t, a, _ in msgs if a == "/sb/pulse/beat"]
        self.assertAlmostEqual((beats[-1] - beats[0]) / (len(beats) - 1), 60.0 / m.BPM, delta=0.02)


if __name__ == "__main__":
    unittest.main()
