"""The plugins that come with the app (docs/examples/included): each on a synthetic example, on a Mac inside the real
sandbox through the real launch path. Needs numpy and scipy; ffmpeg for the loudness cross-check (skipped without it)."""
import http.server
import importlib.util
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import wave
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "docs" / "examples" / "included"
sys.path.insert(0, str(ROOT / "Sources"))
sys.dont_write_bytecode = True   # nothing may appear in the plugin folders: their checksum is what the user agrees to

import cns_plugins as P  # noqa: E402

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None

PARAGRAPH = "This is a sentence of the article, long enough to count, with a comma and a full stop. " * 3
PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>The headline | Some Site</title></head>
<body class="has-sidebar"><header><nav><ul><li><a href="/">Home page of the site menu</a></li><li><a href="/a">Politics and more menu</a></li></ul></nav></header>
<div class="cookie-banner"><p>We use cookies, lots of cookies, to make your visit better, please accept them all.</p></div>
<div class="layout"><div class="story"><h1>The headline</h1><p>%s</p><div class="ad-slot"><p>Buy the best thing today, only now, with a huge discount for you.</p></div>
<p>Second paragraph: %s</p></div><aside><p>Related reading, you may also like these other stories, click here now.</p></aside>
<div class="comments"><p>First comment from a reader, who has opinions, many of them, all long.</p></div></div>
<footer><p>Copyright, contacts, terms of use, privacy policy and everything else at the bottom.</p></footer></body></html>""" % (PARAGRAPH, PARAGRAPH)


def module(pid):
    spec = importlib.util.spec_from_file_location("included_" + pid.replace("-", "_"), BUNDLE / pid / "main.py")
    m = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(BUNDLE / pid))
    try:
        spec.loader.exec_module(m)
    finally:
        sys.path.remove(str(BUNDLE / pid))
    return m


def speech(path, parts, rate=24000, channels=1):
    """A WAV of (seconds, amplitude) parts: tones stand for speech, amplitude 0 for a pause."""
    out = []
    for seconds, amp in parts:
        n = int(seconds * rate)
        t = np.arange(n) / rate
        out.append(amp * np.sin(2 * np.pi * 220 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t)))
    x = (np.concatenate(out) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(np.repeat(x, channels).tobytes())
    return x


def frames(path):
    with wave.open(path, "rb") as w:
        return np.frombuffer(w.readframes(w.getnframes()), "<i2"), w.getframerate()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix="cns-inc-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.plugins = os.path.join(self.tmp, "plugins")

    def run_plugin(self, pid, inputs, network=False, folder=None):
        """Install the plugin and run it as the app does: inside sandbox-exec on a Mac, its plain host elsewhere."""
        if folder is None:
            if not os.path.isdir(os.path.join(self.plugins, pid)):
                P.install(str(BUNDLE / pid), self.plugins)
            folder = os.path.join(self.plugins, pid)
        m = P.load_manifest(folder)
        act = m["actions"][0]
        inputs = P.validate_inputs(act, inputs)
        work = tempfile.mkdtemp(prefix="work-", dir=self.tmp)
        data = tempfile.mkdtemp(prefix="data-", dir=self.tmp)
        host = str(ROOT / "Sources" / "cns_plugin_host.py")
        if P.sandbox_available():
            got = P.launch(sys.executable, host, folder, act["id"], work, data, network,
                           os.path.join(self.tmp, "p.sb"), P.input_paths(act, inputs))
            argv, env = got["argv"], got["env"]
        else:
            argv, env = [sys.executable, host, "--plugin", folder, "--action", act["id"]], dict(os.environ, OV_OFFLINE="0" if network else "1")
        r = subprocess.run(argv, input=json.dumps({"inputs": inputs, "work_dir": work}) + "\n", env=env, capture_output=True, text=True, timeout=120, cwd=work)
        events = [json.loads(line) for line in r.stdout.splitlines() if line.startswith("{")]
        for e in events:
            if e["event"] == "error":
                return work, {"error": e["msg"]}
            if e["event"] == "result":
                return work, e["data"]
        self.fail("no result: %s %s" % (r.stdout[-2000:], r.stderr[-2000:]))


class Bundle(Base):
    def test_four_valid_plugins_and_only_the_article_wants_the_network(self):
        got = P.included(str(BUNDLE), self.plugins, {})
        self.assertEqual([i["id"] for i in got], list(P.INCLUDED))
        self.assertEqual([i["id"] for i in got if i["manifest"]["permissions"]], ["article-link"])
        self.assertEqual({i["state"] for i in got}, {"absent"})

    def test_the_loudness_code_is_the_apps(self):
        self.assertEqual((BUNDLE / "reels-sound" / "cns_loudness.py").read_bytes(), (ROOT / "Sources" / "cns_loudness.py").read_bytes())

    def test_app_update_replaces_only_an_untouched_copy(self):
        old = os.path.join(self.tmp, "old")
        shutil.copytree(BUNDLE, old)
        path = os.path.join(old, "sort-takes", "plugin.json")
        with open(path) as f:
            text = f.read()
        with open(path, "w") as f:
            f.write(text.replace('"1.0"', '"0.9"'))
        P.install(os.path.join(old, "sort-takes"), self.plugins)
        mark = P.folder_digest(os.path.join(self.plugins, "sort-takes"))
        state = lambda marks: next(i for i in P.included(str(BUNDLE), self.plugins, marks) if i["id"] == "sort-takes")  # noqa: E731
        self.assertEqual(state({})["state"], "other")          # someone else's: left alone
        got = state({"sort-takes": mark})
        self.assertEqual((got["state"], got["updated"]), ("added", True))
        self.assertEqual(P.load_manifest(os.path.join(self.plugins, "sort-takes"))["version"], "1.0")
        with open(os.path.join(self.plugins, "sort-takes", "main.py"), "a") as f:
            f.write("# mine\n")
        got = state({"sort-takes": got["digest"]})
        self.assertEqual((got["state"], got["updated"]), ("changed", False))

    def test_files_input(self):
        act = {"inputs": [{"name": "takes", "type": "files", "label": "Takes"}]}
        got = P.validate_inputs(act, {"takes": ["/a.wav", {"path": "/b.wav", "text": "hi", "other": 1}]})["takes"]
        self.assertEqual(got[1], {"path": "/b.wav", "text": "hi", "voice": "", "date": ""})
        self.assertEqual(P.input_paths(act, {"takes": got}), ["/a.wav", "/b.wav"])
        for bad in ([], "a.wav", [1], [{"text": "x"}], ["/a"] * 201):
            with self.assertRaises(P.PluginError):
                P.validate_inputs(act, {"takes": bad})


@unittest.skipIf(np is None, "needs numpy and scipy")
class Split(Base):
    def test_pieces_are_byte_for_byte_and_quiet_endings_stay(self):
        src = os.path.join(self.tmp, "long take.wav")
        # 1.5 s speech + a quiet ending (38 dB under it), pause, speech, a short pause that does not split, speech, pause, a 0.3 s word
        x = speech(src, [(0.5, 0), (1.5, 0.5), (0.2, 0.006), (0.8, 0), (1.2, 0.5), (0.3, 0), (1.0, 0.5), (1.0, 0), (0.3, 0.5), (0.5, 0)])
        work, res = self.run_plugin("split-pauses", {"audio": src, "pause_s": 0.5})
        names = [os.path.basename(p) for p in res["outputs"]]
        self.assertEqual(names, ["01 long take.wav", "02 long take.wav"], res)
        got = [frames(p)[0] for p in res["outputs"]]
        at = [x.tobytes().find(g.tobytes()) // 2 for g in got]
        self.assertTrue(all(a >= 0 for a in at), "a piece is not a slice of the recording")
        rate = 24000
        self.assertLessEqual(at[0], int(0.4 * rate) + 2)                             # 100 ms before the speech
        self.assertGreaterEqual(at[0] + len(got[0]), int(2.2 * rate) + int(0.09 * rate))   # the quiet ending and 100 ms
        self.assertEqual(len(got), 2)                                                # the last word joined its neighbour
        self.assertGreaterEqual(min(len(g) for g in got), rate)

    def test_silence_and_other_formats_are_refused(self):
        src = os.path.join(self.tmp, "quiet.wav")
        speech(src, [(2, 0)])
        self.assertIn("no sound", self.run_plugin("split-pauses", {"audio": src})[1]["error"])
        with open(src, "wb") as f:
            f.write(b"ID3 not a wav")
        self.assertIn("Only WAV", self.run_plugin("split-pauses", {"audio": src})[1]["error"])


@unittest.skipIf(np is None, "needs numpy and scipy")
class Reels(Base):
    def check(self, src):
        work, res = self.run_plugin("reels-sound", {"audio": src})
        self.assertNotIn("error", res)
        out = res["outputs"][0]
        x, rate = frames(out)
        self.assertEqual(rate, 48000)
        loud = np.flatnonzero(np.abs(x) > 300)
        self.assertLessEqual(loud[0] / rate, 0.21)
        self.assertLessEqual((len(x) - loud[-1]) / rate, 0.21)
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            self.skipTest("no ffmpeg to compare with")
        log = subprocess.run([ffmpeg, "-nostats", "-i", out, "-filter_complex", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
        summary = log[log.rindex("Summary:"):]
        lufs = float(re.search(r"I:\s+(-?[\d.]+) LUFS", summary).group(1))
        peak = float(re.search(r"Peak:\s+(-?[\d.]+) dBFS", summary).group(1))
        print("  ffmpeg: %.1f LUFS, %.1f dBTP" % (lufs, peak))
        self.assertAlmostEqual(lufs, -14.0, delta=0.5)
        self.assertLessEqual(peak, -1.0)

    def test_quiet_tones_with_long_silence(self):
        src = os.path.join(self.tmp, "take.wav")
        speech(src, [(1.5, 0), (2, 0.05), (0.6, 0), (2, 0.08), (2, 0)])
        self.check(src)

    def test_recorded_speech_of_a_narrator(self):
        self.check(shutil.copy(ROOT / "Sources" / "narrators" / "de-m.wav", os.path.join(self.tmp, "n.wav")))


class Sort(Base):
    def test_folders_and_names_every_system_takes(self):
        files = []
        for i in range(4):
            p = os.path.join(self.tmp, "src %d.wav" % i)
            with open(p, "wb") as f:
                f.write(b"RIFF take %d" % i)
            files.append(p)
        takes = [{"path": files[0], "text": 'What? "Yes": a/b *now* [pause 1] <end>.', "voice": "Ann: the? voice", "date": "2026-12-01"},
                 {"path": files[1], "text": "Hello world", "voice": "CON", "date": "2026-12-02"},
                 {"path": files[2], "text": "hello WORLD", "voice": "con", "date": "2026-12-02"}, {"path": files[3]}]
        work, res = self.run_plugin("sort-takes", {"takes": takes})
        rel = [os.path.relpath(p, os.path.realpath(work)).replace(os.sep, "/") for p in res["outputs"]]
        self.assertEqual(rel[:3], ["Ann the voice/What Yes a b now end.wav", "_CON/Hello world.wav", rel[2]])
        self.assertEqual(rel[2].lower(), "_con/hello world 2.wav")
        self.assertRegex(rel[3], r"^\d{4}-\d\d-\d\d/src 3\.wav$")
        for i, p in enumerate(res["outputs"]):
            with open(p, "rb") as f, open(files[i], "rb") as g:
                self.assertEqual(f.read(), g.read())   # a copy; the original is still there
        work, res = self.run_plugin("sort-takes", {"takes": takes[:1], "by": "Date"})
        self.assertTrue(res["outputs"][0].endswith(os.path.join("2026-12-01", "What Yes a b now end.wav")))


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/to?"):
            self.send_response(302)
            self.send_header("Location", self.path[4:])
            self.end_headers()
            return
        body = {"/menu": "<html><body><nav>%s</nav><p>short</p></body></html>" % ("<a href=x>link in the menu</a>" * 40),
                "/big": "<p>" + "a" * (5 * 1024 * 1024 + 10)}.get(self.path, PAGE).encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass


class Article(Base):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.url = "http://127.0.0.1:%d" % cls.server.server_port
        cls.m = module("article-link")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def test_local_and_private_addresses_are_refused(self):
        for ip in ("127.0.0.1", "10.0.0.1", "192.168.1.1", "172.16.0.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "::",
                   "fe80::1%en0", "fd00::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "64:ff9b::7f00:1", "2002:7f00:1::"):
            self.assertFalse(self.m.allowed(ip), ip)
        self.assertTrue(self.m.allowed("93.184.216.34") and self.m.allowed("2606:4700::1111"))
        for url in (self.url, "http://10.0.0.1/", "http://[::1]/", "http://localhost/", "http://2130706433/", "http://0x7f.1/", "http://127.1/"):
            with self.assertRaisesRegex(ValueError, "local network|Could not open"):
                self.m.article(url)
        for url in ("file:///etc/passwd", "ftp://example.com/x"):
            with self.assertRaisesRegex(ValueError, "Only http"):
                self.m.article(url)

    def test_a_redirect_to_a_local_address_is_refused(self):
        real = self.m.allowed
        # the test server itself stands for a public site; every other address keeps the real check
        with mock.patch.object(self.m, "allowed", lambda ip: ip == "127.0.0.1" or real(ip)):
            for target in ("http://10.0.0.1/", "http://[::1]/", "http://192.168.0.1/"):
                with self.assertRaisesRegex(ValueError, "local network"):
                    self.m.article(self.url + "/to?" + target)
            with self.assertRaisesRegex(ValueError, "Only http"):
                self.m.article(self.url + "/to?file:///etc/passwd")
        with mock.patch.object(self.m, "allowed", lambda ip: True):
            with self.assertRaisesRegex(ValueError, "5 MB"):
                self.m.article(self.url + "/big")
            with self.assertRaisesRegex(ValueError, "No article text"):
                self.m.article(self.url + "/menu")

    def test_title_and_text_without_menu_and_ads(self):
        """In the sandbox, with the network open; the copy's address check is replaced to reach the test page."""
        folder = os.path.join(self.tmp, "patched")
        shutil.copytree(BUNDLE / "article-link", folder)
        with open(os.path.join(folder, "main.py"), "a") as f:
            f.write("\nallowed = lambda ip: True\n")
        work, res = self.run_plugin("article-link", {"url": self.url + "/to?/story"}, network=True, folder=folder)
        self.assertNotIn("error", res)
        text = res["text"]
        self.assertTrue(text.startswith("The headline\n\n"), text[:80])
        self.assertEqual(text.count("\n\n"), 2, text)
        self.assertIn("Second paragraph:", text)
        for junk in ("menu", "cookies", "discount", "Related", "comment", "Copyright", "Some Site"):
            self.assertNotIn(junk, text)
        with open(res["outputs"][0], encoding="utf-8") as f:
            self.assertEqual(f.read().strip(), text)

    @unittest.skipUnless(P.sandbox_available(), "the Mac sandbox")
    def test_without_the_permission_the_sandbox_keeps_the_network_closed(self):
        folder = os.path.join(self.tmp, "patched")
        shutil.copytree(BUNDLE / "article-link", folder)
        with open(os.path.join(folder, "main.py"), "a") as f:
            f.write("\nallowed = lambda ip: True\nos.environ['OV_OFFLINE'] = '0'\n")
        work, res = self.run_plugin("article-link", {"url": self.url}, network=False, folder=folder)
        self.assertIn("Could not open", res["error"])


if __name__ == "__main__":
    unittest.main()
