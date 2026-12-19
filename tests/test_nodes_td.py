"""The four-node mode's TouchDesigner contract (osc/sender.py, docs/td_quickstart.md): a few /sb/
addresses for the four components of the soundscape, every value 0-1 (the style a string), the
continuous ones never more than 30 a second per address (the one-shot triggers are not capped)."""
import socket
import time
import unittest

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
import sonic_bin.nodes.group as G
from sonic_bin.nodes.group import NODES, ROLES, build_group
from sonic_bin.tools.offline import render

SR = 48000
FOUNDERS = {"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"}
SOLO = {r: [] for r in ROLES}
CONTRACT = {f"/sb/node/{r}" for r in NODES} | {f"/sb/node/{r}/swell" for r in NODES} | {f"/sb/node/{r}/new" for r in NODES} | {
    "/sb/swell", "/sb/accent", "/sb/chord/change", "/sb/style"}


class TestNodesContract(unittest.TestCase):
    def test_every_step_carries_each_node_s_layers(self):
        m = build_group(FOUNDERS, candidates=SOLO, style="ambient")
        inst = PieceInstance(m, 1, SR, defaults()["safety"])
        r = render(inst, 40.0, sr=SR, capture_pre=False)
        steps = [e for e in r.events if e[1] == "nodestep"]
        n_steps = len([e for e in r.events if e[1] == "step"])
        self.assertEqual(len(steps), n_steps)
        entered = {e[2]: e[0] for e in r.events if e[1] == "enter"}
        self.assertEqual(set(entered), set(NODES))
        n_wait = n_play = 0
        for e in steps:                                      # a node waiting to come in sounds on no layer
            self.assertEqual(set(e[2]), set(NODES))
            for role in NODES:
                if e[0] < entered[role]:
                    self.assertEqual(e[2][role], ())
                    n_wait += 1
                elif e[0] > entered[role]:
                    self.assertEqual(len(e[2][role]), len(G.SLOTS[role]))
                    n_play += 1
        self.assertGreater(n_wait, 0)                        # the opening build: not all at once
        self.assertGreater(n_play, n_wait)
        self.assertEqual([e[2] for e in r.events if e[1] == "style"], ["ambient"])

    def test_a_swap_says_new_on_its_component(self):
        from sonic_bin.osc.sender import EventPump
        pump = EventPump.__new__(EventPump)
        pump.osc, pump._sb_last, got = None, {}, []
        pump._send = lambda a, args: got.append((a, args))
        pump._deliver(("ev", (0.0, "swap", "texture", "a00817", "a01415", "life")))
        self.assertEqual(got, [("/sb/node/texture/new", [1])])

    def test_every_accent_note_is_sent_even_two_close_together(self):
        from sonic_bin.osc.sender import EventPump
        pump = EventPump.__new__(EventPump)
        pump.osc, pump._sb_last, pump.nodes_mode, pump.node_slots, got = None, {}, True, {"accents": [2]}, []
        pump._send = lambda a, args: got.append((a, args))
        pump._deliver(("ev", (0.0, "onset", 2, 0.4)))
        pump._deliver(("ev", (0.005, "onset", 2, 0.7)))
        self.assertEqual([x for x in got if x[0] == "/sb/accent"], [("/sb/accent", [0.4]), ("/sb/accent", [0.7])])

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
        pump.listeners.append(lambda a, args: a.startswith("/sb/") and a != "/sb/style"
                              and sent.append((pump._sb_last[a], a)))      # the moment the cap judged it
        stream.start()
        pump.start()
        m = build_group(FOUNDERS, candidates=SOLO, style="ambient")
        eng.commands.push("play", PieceInstance(m, 1, SR, cfg["safety"]))
        msgs, t0 = [], time.time()
        while time.time() < t0 + 10.0:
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
        self.assertTrue(addrs <= CONTRACT, addrs - CONTRACT)          # nothing else goes out
        self.assertTrue({f"/sb/node/{r}" for r in NODES} | {"/sb/swell", "/sb/style"} <= addrs, addrs)
        for _, a, args in msgs:
            if a == "/sb/style":
                self.assertEqual(args, ["ambient"])
            elif a == "/sb/chord/change" or a.endswith("/new"):
                self.assertEqual(args, [1])
            else:
                self.assertTrue(0.0 <= args[0] <= 1.0, (a, args))
        for a in addrs:
            if a in ("/sb/accent", "/sb/chord/change") or a.endswith("/new"):
                continue                                 # one-shot triggers: not rate-limited
            ts = sorted(t for t, x in sent if x == a)
            self.assertTrue(all(t1 - t0 >= 1 / 30 - 1e-9 for t0, t1 in zip(ts, ts[1:])), a)
        heard = {r: max(args[0] for _, a, args in msgs if a == f"/sb/node/{r}") for r in NODES}
        self.assertGreater(max(heard.values()), 0.3, heard)              # the opening parts are heard
        self.assertGreater(heard["drone"], 0.2, heard)


if __name__ == "__main__":
    unittest.main()
