"""The Windows / Linux app (desktop/) without its models: storage, tasks, subtitles, translations, access rules.

Needs numpy and scipy only; no torch, no downloads, no window. Run: python -m unittest tests.test_desktop
"""
import json
import os
import pathlib
import plistlib
import re
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOME = tempfile.mkdtemp(prefix="cns-desktop-")
os.environ["CNS_HOME"] = HOME
os.environ.pop("AI_HOME", None)
os.environ["HF_HUB_CACHE"] = os.path.join(HOME, "hub")
for p in (ROOT / "Sources", ROOT / "desktop" / "engine", ROOT / "desktop" / "app"):
    sys.path.insert(0, str(p))

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None

import store  # noqa: E402


def tearDownModule():
    shutil.rmtree(HOME, ignore_errors=True)


class Storage(unittest.TestCase):
    def test_settings_keep_types_and_ignore_unknown_keys(self):
        s = store.Settings()
        s.update({"speed": 2, "numStep": 16.0, "nonsense": 1, "lowMemory": True})
        self.assertEqual((s["speed"], s["numStep"], s["lowMemory"]), (2, 16, True))
        self.assertNotIn("nonsense", s.data)
        for bad in ({"speed": "fast"}, {"offline": "yes"}, {"voiceId": 5}):
            with self.assertRaises(ValueError):
                s.update(bad)
        self.assertEqual(store.Settings()["numStep"], 16)  # it was saved

    def test_mood_sets_the_mac_apps_sliders(self):
        s = store.Settings()
        s.apply_mood("cheerful")
        self.assertEqual(s.style(), {"intonation": 0.6, "energy": 0.5, "pitch": 1.0, "tone": 0.3, "pauses": 0.9, "volume": 0.0})

    def test_voice_folder_from_a_mac(self):
        src = os.path.join(HOME, "mac", "06E844F6-8E2C-4FD1-99A9-A4D7D4B0C81D")
        os.makedirs(os.path.join(src, "moods"))
        with open(os.path.join(src, "meta.plist"), "wb") as f:
            plistlib.dump({"name": "Anna", "refText": "Hello", "language": "en", "seconds": 8.0, "moods": {"sad": {"refText": "Oh", "seconds": 7.0}}}, f)
        for name in ("reference.wav", "prompt.npz", "adapted-uk.npz", os.path.join("moods", "sad.wav")):
            open(os.path.join(src, name), "wb").close()
        v = store.Voices()
        self.assertEqual(v.import_folder(os.path.dirname(src)), 1)
        self.assertEqual(v.import_folder(os.path.dirname(src)), 0)  # never twice, never over an existing voice
        a = v.view(os.path.basename(src))
        self.assertEqual((a["name"], a["ready"], a["adapted"], list(a["moods"])), ("Anna", True, ["uk"], ["sad"]))
        self.assertEqual(v.mood_spec(a["id"], "sad")["ref_text"], "Oh")
        self.assertIsNone(v.mood_spec(a["id"], "calm"))
        self.assertNotIn("adapt_prompt", v.spec(a["id"], "en"))
        self.assertTrue(v.spec(a["id"], "uk")["adapt_prompt"].endswith("adapted-uk.npz"))

    def test_voice_ids_cannot_leave_the_folder(self):
        for bad in ("../../etc", "", None, "a/b", "..\\x"):
            with self.assertRaises(ValueError):
                store.Voices().path(bad, "meta.plist")

    def test_history_removes_only_its_own_files(self):
        h = store.History(store.Settings())
        with self.assertRaises(ValueError):
            h.remove(str(ROOT / "README.md"))
        name = os.path.basename(h.new_path('a/b:c*?"<>|\nline'))
        self.assertIsNone(re.search(r'[\\/:*?"<>|\n]', name))


class Translations(unittest.TestCase):
    def test_every_interface_string_has_russian(self):
        ru, missing = store.strings("ru"), set()
        for f in (ROOT / "desktop" / "ui").rglob("*.js"):
            for a, b in re.findall(r"""\bL\(\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")""", f.read_text(encoding="utf-8")):
                key = (a or b).replace("\\'", "'")
                if key and key not in ru and key not in ("my-voice", "SHA-256: %@", "A %d %% · B %d %%") and not key.startswith("https://"):
                    missing.add(key)
        self.assertEqual(missing, set())

    def test_new_translations_keep_the_placeholders(self):
        spec = re.compile(r"%(?:\.\d)?(?:l?[dus@f]|%)")
        for k, v in json.loads((ROOT / "desktop" / "ui" / "ru.json").read_text(encoding="utf-8")).items():
            self.assertEqual(spec.findall(k), spec.findall(v), k)

    def test_shared_strings_do_not_talk_about_this_mac(self):
        for lang in ("en", "ru"):
            for k, v in store.strings(lang).items():
                self.assertIsNone(re.search(r"\b[Tt]his Mac\b|\byour Mac\b|этом Mac|этот Mac|вашем Mac|\bFinder\b", v), v)


@unittest.skipIf(np is None, "needs numpy and scipy")
class Engine(unittest.TestCase):
    def setUp(self):
        import subtitles
        import types
        self.sub = subtitles
        subtitles.bind(types.SimpleNamespace(_norm_for_compare=lambda s: " ".join(re.sub(r"[^\w\s]", " ", s.lower()).split())))

    def test_subtitles_say_the_written_text_with_the_heard_times(self):
        heard = [{"word": w, "start": i, "end": i + 0.8} for i, w in enumerate(["привет", "это", "двадцать", "пять", "проверка"])]
        out = self.sub.lay_text("Привет! Это 25 проверка новая.", heard, 7.0)
        self.assertEqual([w["text"] for w in out], ["Привет!", "Это", "25", "проверка", "новая."])
        self.assertEqual((out[0]["start"], out[2]["start"], out[2]["end"], out[3]["start"]), (0, 2, 3.8, 4))
        self.assertEqual((out[4]["start"], out[4]["end"]), (4.8, 7.0))  # nobody heard it: up to the end
        for a, b in zip(out, out[1:]):
            self.assertLessEqual(a["end"], b["start"])

    def test_subtitle_lines_and_formats(self):
        words = [{"text": t, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, t in enumerate("One two. Three four five".split())]
        lines = self.sub.group(words)
        self.assertEqual([x["text"] for x in lines], ["One two.", "Three four five"])
        self.assertTrue(self.sub.srt(lines).startswith("1\n00:00:00,000 --> 00:00:00,900\nOne two.\n\n2\n"))
        self.assertTrue(self.sub.vtt(lines).startswith("WEBVTT\n\n00:00:00.000 -->"))
        self.assertEqual(self.sub.clock(3661.5), "01:01:01,500")

    def test_vox_instruction(self):
        import vox_engine
        self.assertEqual(vox_engine.instruction("warm (very) voice", "sad"), "warm very voice, " + vox_engine.MOODS["sad"])
        self.assertEqual(vox_engine.instruction("", None), "")
        self.assertEqual(set(vox_engine.MOODS), set(store.MOODS) - {"neutral"})
        self.assertEqual(len(vox_engine.LANGUAGES), 30)
        self.assertNotIn("uk", vox_engine.LANGUAGES)

    def test_model_folders_are_told_apart(self):
        import models
        def make(name, files):
            d = os.path.join(HOME, "m", name)
            os.makedirs(d)
            for f, body in files.items():
                with open(os.path.join(d, f), "w") as h:
                    h.write(body)
            return d
        cases = {"voxcpm2": {"config.json": '{"architecture": "voxcpm2"}'}, "asr": {"config.json": "{}", "model.bin": "x", "tokenizer.json": "x"},
                 "omnivoice": {"config.json": "{}", "model.safetensors": "x"}, "voxlora": {"lora_weights.safetensors": "x", "lora_config.json": "{}"},
                 "lora": {"adapter_config.json": "{}", "adapter_model.safetensors": "x"}, None: {"readme.txt": "x"}}
        for kind, files in cases.items():
            self.assertEqual(models.kind_of(make(str(kind), files)), kind)
        self.assertFalse(models.usable(os.path.join(HOME, "m", "omnivoice")))  # no tokenizer yet: still downloading


class Tasks(unittest.TestCase):
    def setUp(self):
        import jobs
        self.jobs = jobs.Jobs(lambda kind, data: None)

    def wait(self, j):
        end = time.time() + 5
        while j.state in ("queued", "running") and time.time() < end:
            time.sleep(0.01)
        return j.state

    def test_states(self):
        ok = self.jobs.submit("tools", "a", lambda j: {"x": 1})
        bad = self.jobs.submit("tools", "b", lambda j: 1 / 0)
        self.assertEqual((self.wait(ok), self.wait(bad), ok.result), ("done", "failed", {"x": 1}))
        self.assertIn("division", bad.error)

    def test_stop_running_and_queued(self):
        begun = threading.Event()

        def slow(j):
            begun.set()
            while True:
                j.check()
                time.sleep(0.01)
        a, b = self.jobs.submit("tools", "a", slow), self.jobs.submit("tools", "b", slow)
        begun.wait(5)
        self.jobs.stop(b.id)
        self.jobs.stop(a.id)
        self.assertEqual((self.wait(a), self.wait(b)), ("stopped", "stopped"))
        self.jobs.remove([a.id, b.id])
        self.assertNotIn(a.id, self.jobs.items)


@unittest.skipIf(np is None, "needs numpy and scipy")
class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import main
        cls.server = main.Server()
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base, cls.key = cls.server.url.split("/?k=")

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.server.app.shutdown()

    def get(self, path, **headers):
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base + path, headers=headers), timeout=60) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, b""

    def call(self, op, headers=None, **args):
        r = urllib.request.Request(self.base + "/api/call?k=" + self.key, json.dumps(dict(args, op=op)).encode(), {"X-CNS": "1"} if headers is None else headers)
        with urllib.request.urlopen(r, timeout=120) as f:
            return json.load(f)

    def test_only_the_page_gets_in(self):
        k = "k=" + self.key
        self.assertEqual(self.get("/?" + k)[0], 200)
        self.assertEqual(self.get("/")[0], 403)
        self.assertEqual(self.get("/?k=wrong")[0], 403)
        self.assertEqual(self.get("/?" + k, Host="evil.example")[0], 403)
        self.assertEqual(self.get("/?" + k, Origin="https://evil.example")[0], 403)
        with self.assertRaises(urllib.error.HTTPError):
            self.call("state", headers={})  # without the page's own header

    def test_files_outside_the_app_are_not_served(self):
        for p in (str(ROOT / "README.md"), HOME + "/../x", "/etc/passwd"):
            self.assertEqual(self.get("/file?k=%s&p=%s" % (self.key, urllib.request.quote(p)))[0], 404)
        self.assertEqual(self.get("/../app/main.py?k=" + self.key)[0], 404)

    def test_state_and_errors(self):
        st = self.call("state")["data"]
        self.assertEqual({e["id"] for e in st["effects"]} >= {"reverb", "eq"}, True)
        self.assertEqual(self.call("no.such")["ok"], False)
        r = self.call("synth.speak", text="hi", engine="voxcpm2")
        self.assertEqual((r["ok"], r["error"]), (False, "VoxCPM2 is not installed. Download it on the Models page."))
        self.assertIn("Offline", (self.call("settings.set", values={"offline": True}), self.call("models.download", id="a/b"))[1]["error"])
        self.call("settings.set", values={"offline": False})

    def test_sample_trim_restore_and_range(self):
        import cns_core as core
        wav = os.path.join(HOME, "in.wav")
        core.write_audio(wav, 0.3 * np.sin(np.arange(48000 * 4) * 0.03).astype(np.float32), 48000)
        vid = self.call("voices.create", name="T")["data"]
        self.assertTrue(self.call("voices.sample", id=vid, path=wav)["ok"])
        self.assertTrue(self.call("voices.trim", id=vid, start=1, end=3)["ok"])
        view = lambda: next(v for v in self.call("state")["data"]["voices"] if v["id"] == vid)  # noqa: E731
        self.assertEqual((view()["seconds"], view()["original"]), (2.0, True))
        self.call("voices.restore", id=vid)
        self.assertEqual((view()["seconds"], view()["original"]), (4.0, False))
        code, body = self.get("/file?k=%s&p=%s" % (self.key, urllib.request.quote(view()["reference"])), Range="bytes=0-3")
        self.assertEqual((code, body), (206, b"RIFF"))

    def test_nothing_starts_without_the_engine(self):
        if self.server.app.runtime.ready():
            self.skipTest("this Python has the engine")
        for op, args in (("youtube.fetch", {"url": "https://youtu.be/jNQXAC9IVRw", "consent": True}), ("convert.start", {"engine": "rvc", "paths": [__file__], "model": "a-1"}),
                         ("models.download", {"id": "a/b"})):
            self.assertIn("Setup page", self.call(op, **args)["error"])


@unittest.skipIf(np is None, "needs numpy and scipy")
class Workbench(unittest.TestCase):
    """Engines, RVC models, plugins and the bridge: the rules around them, without the engines."""

    @classmethod
    def setUpClass(cls):
        from actions import Actions
        cls.app = Actions(lambda kind, data: None)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()

    def test_engine_states(self):
        import pro
        root = os.path.join(HOME, "eng")
        self.assertEqual({e["id"]: e["state"] for e in pro.status(root)}, {c["id"]: "missing" for c in pro.COMPONENTS})
        path, pin = pro.files(root, "rvc")[0]
        os.makedirs(os.path.dirname(path))
        open(path + ".part", "wb").close()
        self.assertEqual(pro.state(root, "rvc"), "partial")
        for c in pro.COMPONENTS:   # everything downloaded is pinned by hash and size, over https
            for _, e in pro.files(root, c["id"]):
                self.assertRegex(e["sha256"], r"^[0-9a-f]{64}$")
                self.assertTrue(e["url"].startswith("https://") and e["size"] > 0)

    def test_links_never_lose_what_they_point_to(self):
        import pro
        target, link = os.path.join(HOME, "voices-kept"), os.path.join(HOME, "applio", "logs")
        os.makedirs(target)
        os.makedirs(os.path.dirname(link))
        with open(os.path.join(target, "G.pth"), "w") as f:
            f.write("x")
        pro.link(target, link)
        self.assertTrue(pro.is_link(link) and os.path.isfile(os.path.join(link, "G.pth")))
        pro.unlink(link)
        self.assertTrue(os.path.isfile(os.path.join(target, "G.pth")) and not os.path.lexists(link))

    def test_voice_model_names_stay_in_their_folder(self):
        for bad in ("../x", "", None, "a/b", "C:\\x"):
            with self.assertRaises(ValueError):
                self.app.op_rvc_delete(bad)
        for bad in ("../x", "mute", "", "голос"):
            with self.assertRaises(ValueError):
                self.app.op_rvctrain_delete(bad)

    def test_plugin_needs_trust_again_after_a_change(self):
        a = self.app
        pid = a.op_plugins_install(a.op_plugins_example())
        wav = os.path.join(HOME, "p.wav")
        open(wav, "wb").close()
        with self.assertRaisesRegex(ValueError, "Allow this plugin"):
            a.plugins.prepare(pid, "gain", {"audio": wav}, False)
        a.op_plugins_trust(pid, True, True)
        s = a.plugins.prepare(pid, "gain", {"audio": wav}, False)
        self.assertFalse(s["network"])   # its manifest asks for none
        with open(os.path.join(a.plugins.path(pid), "main.py"), "a") as f:
            f.write("# changed\n")
        view = next(p for p in a.op_plugins_list() if p["id"] == pid)
        self.assertEqual((view["trusted"], view["changed"]), (False, True))
        with self.assertRaisesRegex(ValueError, "Allow this plugin"):
            a.plugins.prepare(pid, "gain", {"audio": wav}, False)

    @unittest.skipIf(os.name == "nt", "symbolic links and bubblewrap")
    def test_plugin_sandbox_sees_python_through_its_links(self):
        import plugins
        import runtime
        root = os.path.join(HOME, "py")   # uv: runtime/bin/python -> python/cpython-3.12/bin/python, a link to cpython-3.12.16
        os.makedirs(os.path.join(root, "cpython-3.12.16", "bin"))
        os.makedirs(os.path.join(root, "runtime", "bin"))
        open(os.path.join(root, "cpython-3.12.16", "bin", "python"), "w").close()
        os.symlink("cpython-3.12.16", os.path.join(root, "cpython-3.12"))
        py = os.path.join(root, "runtime", "bin", "python")
        os.symlink(os.path.join(root, "cpython-3.12", "bin", "python"), py)
        real, p = runtime.python, plugins.Plugins.__new__(plugins.Plugins)
        p._bwrap, runtime.python = "bwrap", lambda: py
        try:
            cmd = p.command({"path": "/p", "action": "a", "network": False, "files": []}, "/w", "/d")
        finally:
            runtime.python = real
        for d in ("runtime", "cpython-3.12", "cpython-3.12.16"):
            self.assertIn(os.path.join(root, d), cmd)
        self.assertNotIn("--share-net", cmd)

    def test_batch_without_a_folder_gets_one(self):
        made = []
        a, submit = self.app, self.app.jobs.submit
        a.jobs.submit = lambda kind, title, run, **kw: made.append(kind) or type("J", (), {"id": "x"})
        request, a.synth_request = a.synth_request, lambda *x: {}
        try:
            self.assertEqual(a.op_batch_start(text="One line."), "x")
        finally:
            a.jobs.submit, a.synth_request = submit, request
        self.assertEqual((made, len(os.listdir(os.path.join(store.outputs(a.settings), "Batch")))), (["batch"], 1))

    def test_bridge_takes_only_a_cloudflare_address(self):
        from bridge import ADDRESS
        self.assertEqual(ADDRESS.search("2026 INF |  https://three-word-name.trycloudflare.com   |").group(1), "three-word-name.trycloudflare.com")
        for bad in ("https://api.trycloudflare.com", "https://a-b.trycloudflare.com.evil.example", "http://a-b.trycloudflare.com", "https://u@a-b.trycloudflare.com"):
            self.assertIsNone(ADDRESS.search(bad), bad)
        with self.assertRaisesRegex(ValueError, "Cloudflare"):
            self.app.op_bridge_start()
        self.assertEqual(self.app.bridge.state, "off")

    def test_everything_the_page_calls_exists(self):
        ops = {"window.show"}
        for f in (ROOT / "desktop" / "ui").rglob("*.js"):
            ops |= set(re.findall(r"\b(?:act|call|task|run)\('([a-z]+\.[a-z.]+|state|hardware|log)'", f.read_text(encoding="utf-8")))
        missing = sorted(o for o in ops if not hasattr(self.app, "op_" + o.replace(".", "_")))
        self.assertEqual(missing, [])
        self.assertGreater(len(ops), 60)


if __name__ == "__main__":
    unittest.main()
