"""The page server (web/pages.py): what every small web server of sonic-bin shares, through a tiny page."""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from sonic_bin.web import pages as P


class Page(P.PageHandler):
    clip: Path = None

    def do_GET(self):
        if self.path == "/clip.mp3":
            return self.audio(self.clip, "audio/mpeg")
        self.reply_json({"hello": "é"})

    def do_POST(self):
        try:
            self.reply_json(self.read_json(8000 if self.path == "/big" else 64))
        except P.Bad as b:
            self.refuse(b)


class TestPages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        Page.clip = Path(self.tmp.name) / "clip.mp3"
        Page.clip.write_bytes(bytes(range(100)))
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def ask(self, path, body=None, headers=None):
        req = urllib.request.Request(self.url + path, data=body, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            out = e.code, e.read(), e.headers
            e.close()
            return out

    def test_json_is_never_cached(self):
        code, body, h = self.ask("/")
        self.assertEqual((code, json.loads(body)), (200, {"hello": "é"}))
        self.assertEqual(h["Cache-Control"], "no-store")

    def test_a_body_too_long_empty_or_unreadable_is_refused_in_words(self):
        self.assertEqual(self.ask("/", b'{"a": 1}')[:2], (200, b'{"a": 1}'))
        for body, code in ((b"x" * 65, 413), (b"not json", 400)):
            with self.subTest(code=code):
                got, text, _ = self.ask("/", body)
                self.assertEqual(got, code)
                self.assertIn("error", json.loads(text))

    def test_brackets_nested_too_deep_are_refused_too(self):
        got, text, _ = self.ask("/big", b"[" * 6000)                 # Python gives up on these: not a crash
        self.assertEqual((got, json.loads(text)), (400, {"error": "not JSON"}))

    def test_audio_can_be_sought_and_a_range_past_the_end_is_refused(self):
        self.assertEqual(self.ask("/clip.mp3")[1], bytes(range(100)))
        code, body, h = self.ask("/clip.mp3", headers={"Range": "bytes=10-19"})
        self.assertEqual((code, body, h["Content-Range"]), (206, bytes(range(10, 20)), "bytes 10-19/100"))
        code, body, _ = self.ask("/clip.mp3", headers={"Range": "bytes=90-"})
        self.assertEqual((code, len(body)), (206, 10))
        self.assertEqual(self.ask("/clip.mp3", headers={"Range": "bytes=200-"})[0], 416)

    def test_a_range_counted_from_the_end_gives_the_last_bytes(self):
        code, body, h = self.ask("/clip.mp3", headers={"Range": "bytes=-10"})
        self.assertEqual((code, body, h["Content-Range"]), (206, bytes(range(90, 100)), "bytes 90-99/100"))
        code, body, _ = self.ask("/clip.mp3", headers={"Range": "bytes=-500"})        # more than there is: all of it
        self.assertEqual((code, len(body)), (206, 100))
        self.assertEqual(self.ask("/clip.mp3", headers={"Range": "bytes=-0"})[0], 416)
        self.assertEqual(self.ask("/clip.mp3", headers={"Range": "bytes=-"})[:2], (200, bytes(range(100))))

    def test_every_pages_limit_is_listed_in_one_place(self):
        self.assertEqual(set(P.LIMITS), {"habitat verdict", "habitat command", "workbench render",
                                         "blind-set vote", "dream desk vote", "radio verdict"})


if __name__ == "__main__":
    unittest.main()
