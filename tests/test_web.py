"""The habitat page (sonic_bin/web): served on this Mac only, streams the status and every onset
and step as it is heard, takes a few commands from the page and nothing from other pages, and
the four-node group's state reaches it as plain JSON; closing the page quits sonic-bin (a reload
does not)."""
import http.client
import json
import socket
import time
import unittest
from unittest import mock

from sonic_bin.config import defaults
from sonic_bin.engine.piece import PieceInstance
from sonic_bin.nodes.group import ROLES, build_group
from sonic_bin.tools.offline import render
from sonic_bin.web import bridge as B

FOUNDERS = {"drone": "nebula", "pad": "lumen", "texture": "frost", "accents": "prism"}


class TestWebBridge(unittest.TestCase):
    def setUp(self):
        self.b = B.WebBridge({"port": 0})
        self.b.start()
        self.port = self.b.port

    def tearDown(self):
        self.b.stop()

    def req(self, method, path, body=None, headers=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        h = {"Host": host or f"127.0.0.1:{self.port}", **(headers or {})}
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_the_page_is_served_to_this_mac_only(self):
        status, page = self.req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b"sonic-bin", page)
        self.assertEqual(self.req("GET", "/", host="example.com")[0], 403)   # a page pretending to be here
        self.assertEqual(self.b.server.server_address[0], "127.0.0.1")

    def test_commands_come_only_from_the_page(self):
        cmd = json.dumps({"cmd": "play_toggle"})
        self.assertEqual(self.req("POST", "/cmd", cmd)[0], 403)              # without the page's header
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "quit"}), {"X-Sonicbin": "1"})[0], 400)
        self.assertEqual(self.req("POST", "/cmd", cmd, {"X-Sonicbin": "1"})[0], 204)
        self.assertEqual(list(self.b.commands()), [("play_toggle",)])

    def test_the_evolution_rate_slider_sends_a_value_between_0_and_1(self):
        h = {"X-Sonicbin": "1"}
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "evo_rate", "value": 0.25}), h)[0], 204)
        for bad in (1.5, -0.1, "fast", None):
            self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "evo_rate", "value": bad}), h)[0], 400)
        self.assertEqual(list(self.b.commands()), [("evo_rate", 0.25)])

    def test_the_ambient_page_is_the_default_and_the_classic_page_is_kept(self):
        status, page = self.req("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(b'id="volume"', page)                                  # the ambient player
        self.assertEqual(self.req("GET", "/?demo")[1], page)                  # a query is still the page
        status, classic = self.req("GET", "/classic")
        self.assertEqual(status, 200)
        self.assertIn(b"// HABITAT", classic)
        self.assertEqual(self.req("GET", "/classic", host="example.com")[0], 403)
        self.assertEqual(self.req("GET", "/nothing")[0], 404)

    def test_the_page_sends_only_commands_the_bridge_takes(self):
        import re
        from sonic_bin.web.bridge import COMMANDS, PAGE
        sent = set(re.findall(r'post\("([a-z_]+)"', PAGE.read_text()))
        self.assertTrue({"play_toggle", "style", "vote", "volume"} <= sent)       # the simple player
        self.assertLessEqual(sent, set(COMMANDS) | {"evo_rate", "volume", "vote", "mute", "kick"})

    def test_the_volume_slider_sends_a_value_between_0_and_1(self):
        h = {"X-Sonicbin": "1"}
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "volume", "value": 0.4}), h)[0], 204)
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "volume", "value": 0}), h)[0], 204)
        for bad in (1.01, -0.1, "loud", None, float("nan"), float("inf")):
            self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "volume", "value": bad}), h)[0], 400)
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "volume", "value": 0.5}))[0], 403)
        self.assertEqual(list(self.b.commands()), [("volume", 0.4), ("volume", 0.0)])

    def test_a_voice_can_be_muted_from_the_page(self):
        h = {"X-Sonicbin": "1"}
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "mute", "role": "texture", "on": True}), h)[0], 204)
        for bad in ({"role": "bass", "on": True}, {"role": "texture", "on": 1}, {"role": "texture"}):
            self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "mute", **bad}), h)[0], 400)
        self.assertEqual(list(self.b.commands()), [("mute", "texture", True)])
        self.assertIn("meters", B.SNAP_KEYS)
        self.assertIn("mutes", B.SNAP_KEYS)

    def test_a_world_can_be_picked_by_name(self):
        h = {"X-Sonicbin": "1"}
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "style", "world": "dark_void"}), h)[0], 204)
        for bad in ("Dark Void", "", "x" * 40, 3, None):
            self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "style", "world": bad}), h)[0], 400)
        self.assertEqual(list(self.b.commands()), [("nodes", "style", "dark_void")])

    def test_the_status_carries_the_volume(self):
        self.assertIn("volume", B.SNAP_KEYS)

    def test_style_save_and_load_reach_the_four_node_mode(self):
        h = {"X-Sonicbin": "1"}
        for cmd in ("style", "save", "load"):
            self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": cmd}), h)[0], 204)
        self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "vote", "role": "drone", "value": -1}), h)[0], 204)
        for bad in ({"role": "bass", "value": 1}, {"role": "drone", "value": 2}, {"role": "drone"}):
            self.assertEqual(self.req("POST", "/cmd", json.dumps({"cmd": "vote", **bad}), h)[0], 400)
        self.assertEqual(list(self.b.commands()), [("nodes", "style"), ("nodes", "save"), ("nodes", "load"),
                                                   ("nodes", "vote", "drone", -1)])

    def test_the_stream_carries_the_status_and_every_onset_and_step(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        s.sendall(f"GET /stream HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n".encode())
        got = b""
        while b"\r\n\r\n" not in got:
            got += s.recv(4096)
        self.assertEqual(len(self.b.clients), 1)    # the page listens from its first answer on
        self.b.send(("snap", {"piece": "nodes", "playing": True, "pieces": ["not sent"]}))
        self.b.send(("snap", {"piece": "nodes", "playing": False}))         # too soon after: not sent
        self.b.send(("tree", []))                                       # not a status: ignored
        self.b.on_event("/sonicbin/onset", [3, 0.5])
        self.b.on_event("/sonicbin/step", [4, 17])
        self.b.on_event("/sonicbin/freq", [3, 220.0])                   # not needed by the page
        while got.count(b"\n\n") < 3:                  # the status, the onset, the step
            got += s.recv(4096)
        s.close()
        body = got.split(b"\r\n\r\n", 1)[1]
        self.assertIn(b"event: o\ndata: 3\n\n", body)
        self.assertIn(b"event: s\ndata: 4 17\n\n", body)
        snaps = [json.loads(line[6:]) for line in body.split(b"\n") if line.startswith(b"data: {")]
        self.assertEqual(len(snaps), 1)
        self.assertTrue(snaps[0]["playing"])
        self.assertNotIn("pieces", snaps[0])
        self.assertNotIn(b"freq", body)

    def open_page(self):
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        s.sendall(f"GET /stream HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\n\r\n".encode())
        got = b""
        while b"\r\n\r\n" not in got:
            got += s.recv(4096)
        return s

    def close_page(self, s):
        s.close()
        for _ in range(200):                    # the server notices at its next write
            self.b.on_event("/sonicbin/step", [0, 0])
            if not self.b.clients:
                return
            time.sleep(0.01)
        self.fail("the server never noticed the page closing")

    def test_closing_the_page_quits_but_a_reload_does_not(self):
        self.assertEqual(list(self.b.commands()), [])            # no page yet: sonic-bin plays on
        with mock.patch.object(B, "CLOSE_GRACE_S", 0.3):
            self.close_page(self.open_page())
            self.assertEqual(list(self.b.commands()), [])        # just closed: maybe a reload ...
            page = self.open_page()                              # ... it was
            time.sleep(0.4)
            self.assertEqual(list(self.b.commands()), [])
            self.close_page(page)                                # closed for good
            time.sleep(0.4)
            self.assertEqual(list(self.b.commands()), [("quit",)])
            self.assertEqual(list(self.b.commands()), [])        # said once


class TestGroupView(unittest.TestCase):
    def test_each_voice_has_a_live_level_and_a_mute(self):
        from types import SimpleNamespace
        from sonic_bin.app import Session
        from sonic_bin.dsp.meter import LayerMeter
        from sonic_bin.nodes.group import SLOTS
        m = build_group(FOUNDERS, candidates={r: [] for r in ROLES})
        inst = PieceInstance(m, 1, 48000, defaults()["safety"])
        render(inst, 4.0, sr=48000, capture_pre=False)
        g = inst.ctx.state.group
        meter = LayerMeter(48000)
        meter.level[g.slot_index[SLOTS["drone"][0]]] = 10 ** (-12 / 10)      # the drone at -12 dB, the rest silent
        pushed = []
        s = SimpleNamespace(engine=SimpleNamespace(layer_meter=meter, commands=SimpleNamespace(push=lambda *a: pushed.append(a))),
                            muted_roles=set())
        from sonic_bin.nodes.console import Console
        lv = Console(lambda: inst).meters(meter)
        self.assertAlmostEqual(lv["drone"], 0.8, places=2)
        self.assertEqual(lv["texture"], 0.0)
        Session.mute_role(s, "texture", True)
        self.assertEqual(s.muted_roles, {"texture"})
        self.assertEqual(pushed, [("mute", n, True) for n in SLOTS["texture"]])
        Session.mute_role(s, "texture", False)
        self.assertEqual(s.muted_roles, set())

    def test_the_group_state_is_plain_json_for_the_page(self):
        m = build_group(FOUNDERS, candidates={r: [] for r in ROLES})
        inst = PieceInstance(m, 1, 48000, defaults()["safety"])
        render(inst, 20.0, sr=48000, capture_pre=False)
        from sonic_bin.nodes.console import Console
        v = json.loads(json.dumps(Console(lambda: inst).view()))
        self.assertEqual(set(v["nodes"]), {"drone", "pad", "texture", "accents"})
        for n in v["nodes"].values():
            self.assertTrue(0.0 <= n["energy"] <= 1.0)                  # where its swell is
            self.assertIn(n["state"], ("playing", "waiting"))
        self.assertEqual(set(v["layers"].values()), set(ROLES))
        self.assertGreater(v["bar"], 3)
        self.assertTrue(0.0 <= v["swell"] <= 1.0)
        self.assertIn(v["style"], v["styles"])
        self.assertTrue(v["about"])                                       # the pro page's world list and weather
        self.assertLessEqual(set(v["styles"]), set(v["rooms"]))
        self.assertEqual(len(v["weather"]["swell_s"]), 2)
        self.assertEqual(len(v["chord"]), 3)                              # degree, name, mode
        self.assertNotIn("tempo_range", v)                                # no tempo: a soundscape
        self.assertIsNone(Console(lambda: None).view())


if __name__ == "__main__":
    unittest.main()
