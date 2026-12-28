"""The Windows / Linux app (desktop/) without its models: storage, tasks, subtitles, translations, access rules.

Needs numpy and scipy only; no torch, no downloads, no window. Run: python -m unittest tests.test_desktop
On a Mac only what the Mac app shares runs (the engine modules and the translations): that app is not built there.
"""
import json
import os
import pathlib
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
HOME = os.path.realpath(tempfile.mkdtemp(prefix="cns-desktop-"))   # the links on the way to a temporary folder are not what is tested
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

import runtime  # noqa: E402
import store  # noqa: E402

APP = unittest.skipIf(sys.platform == "darwin", "the Windows and Linux app")


def tearDownModule():
    shutil.rmtree(HOME, ignore_errors=True)


@APP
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
        import cns_subtitles as subtitles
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
        import cns_vox as vox_engine
        self.assertEqual(vox_engine.instruction("warm (very) voice", "sad"), "warm very voice, " + vox_engine.MOODS["sad"])
        self.assertEqual(vox_engine.instruction("", None), "")
        self.assertEqual(set(vox_engine.MOODS), set(store.MOODS) - {"neutral"})
        self.assertEqual(len(vox_engine.LANGUAGES), 30)
        self.assertNotIn("uk", vox_engine.LANGUAGES)

    def test_dataset_check_takes_every_file_and_retries_through_a_wav_copy(self):
        import cns_core as core
        import cns_dataset
        path = os.path.join(HOME, "set.wav")
        core.write_audio(path, (0.3 * np.sin(2 * np.pi * 220 * np.arange(core.SR) / core.SR)).astype(np.float32), core.SR)
        self.assertEqual(len(cns_dataset.check([path] * 205)["files"]), 205)   # the page takes up to 2000

        def read(f):   # the Mac's reader without ffmpeg
            if f.endswith(".m4a"):
                raise RuntimeError("no ffmpeg")
            return f
        real = cns_dataset._wav_copy
        self.addCleanup(setattr, cns_dataset, "_wav_copy", real)
        cns_dataset._wav_copy = lambda p: shutil.copy(path, path + ".copy.wav")
        self.assertEqual(cns_dataset._read(read, "x.m4a"), path + ".copy.wav")
        self.assertFalse(os.path.exists(path + ".copy.wav"))
        cns_dataset._wav_copy = lambda p: None   # no afconvert: the first error is the answer
        with self.assertRaisesRegex(RuntimeError, "no ffmpeg"):
            cns_dataset._read(read, "x.m4a")
        with self.assertRaisesRegex(core.AudioInputError, "empty"):   # not a decoding problem: no second try
            open(os.path.join(HOME, "empty.m4a"), "wb").close()
            cns_dataset._wav_copy = lambda p: self.fail("converted")
            cns_dataset._read(lambda f: core.read_audio(f), os.path.join(HOME, "empty.m4a"))

    def test_engine_check_imports_modules_that_exist(self):
        """The release waits for desktop/tools/engine_check.py, which installs gigabytes first: a moved module is found here."""
        code = (ROOT / "desktop" / "tools" / "engine_check.py").read_text(encoding="utf-8")
        names = re.search(r"^import (vox_engine, .*)$", code, re.M).group(1).split(", ") + ["realtime"]
        self.assertGreater(len(names), 5)
        for n in names:
            self.assertTrue(any((ROOT / d / (n + ".py")).is_file() for d in ("desktop/engine", "Sources")), n)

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


@APP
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


@APP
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
class OwnLanguageOrNarrator(unittest.TestCase):
    """V8b: samples ru/en/de x texts ru/en/de, both engines: the own language goes straight, another one through a
    narrator. No model is loaded: only the request is built. Runs on a Mac too."""

    @classmethod
    def setUpClass(cls):
        from actions import Actions
        cls.app = Actions(lambda kind, data: None)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()

    def voice(self, language):
        v = self.app.voices
        vid = v.create("Voice " + language)
        vid = vid["id"] if isinstance(vid, dict) else vid
        open(v.path(vid, "reference.wav"), "wb").close()
        v.edit(vid, refText="words", language=language, seconds=5.0)
        return vid

    def test_nine_of_nine_for_both_engines(self):
        import cns_accent
        import pro
        voices = {lang: self.voice(lang) for lang in ("ru", "en", "de")}
        a = self.app
        with mock.patch.object(pro, "state", lambda root, cid: "ready"), mock.patch.object(a, "spec", lambda engine: {}), \
                mock.patch.object(a.models, "path", lambda kind: None):
            for engine in ("omnivoice", "voxcpm2"):
                got = {(s, t): bool(cns_accent.wanted(a.synth_request("Text.", vid, t, engine), t))
                       for s, vid in voices.items() for t in voices}
                self.assertEqual(got, {(s, t): s != t for s in voices for t in voices}, engine)

    def test_without_seedvc_no_request_goes_to_a_narrator(self):
        import pro
        vid, a = self.voice("ru"), self.app
        with mock.patch.object(pro, "state", lambda root, cid: "missing"), mock.patch.object(a, "spec", lambda engine: {}), \
                mock.patch.object(a.models, "path", lambda kind: None):
            self.assertNotIn("native", a.synth_request("Text.", vid, "en", "omnivoice"))

    def test_a_new_users_engine_brings_seedvc_unless_unticked(self):
        import pro
        a, asked, work = self.app, [], []
        with mock.patch.object(a.jobs, "submit", lambda kind, title, run, **kw: work.append(run) or mock.Mock(id="1")), \
                mock.patch.object(a.runtime, "install", lambda job, cpu: {}), mock.patch.object(a, "op_engines_install", asked.append), \
                mock.patch.object(pro, "state", lambda root, cid: "missing"):
            def run(voices=(), wanted=True):
                asked.clear()
                with mock.patch.object(a.voices, "all", lambda: list(voices)), mock.patch.object(a.history, "all", lambda *x: []), mock.patch.dict(a.settings.data, {"setupAccent": wanted, "offline": False}):
                    a.op_runtime_install()
                    work.pop()(None)
                return asked
            self.assertEqual(run(), ["seedvc"])
            self.assertEqual(run(wanted=False), [])
            self.assertEqual(run(voices=["a voice"]), [])   # set up already: an engine update downloads nothing extra

    def test_the_line_under_the_voice(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        js = (ROOT / "desktop" / "ui" / "pages" / "synth.js").read_text(encoding="utf-8")
        start = js.index("const NARRATED")
        code = js[start:js.index("const engine = ()", start)].replace("export function", "function") + """
const v = l => ({ language: l, accented: false, training: {} }), ask = (s, t, o) => voiceLine(v(s), t, { engine: 'omnivoice', adapt: true, installed: true, ...o });
console.log(JSON.stringify([ask('ru', 'ru'), ask('ru', 'en'), ask('ru', 'en', { installed: false }), ask('ru', 'en', { adapt: false }),
  ask('ru', 'ja', { engine: 'voxcpm2', installed: false }), ask('ru', 'ja', { installed: false }), ask('ru', ''), ask('ru', 'en', { direct: true })]));"""
        out = subprocess.run([node, "-e", code], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(out), ["recorded", "inVoice", "download", "off", "inVoice", "download", "recorded", "keeps"])


@unittest.skipIf(np is None, "needs numpy and scipy")
class Included(unittest.TestCase):
    """The plugins that come with the app, through the desktop runner: on any system, a Mac too."""

    @classmethod
    def setUpClass(cls):
        from actions import Actions
        cls.app = Actions(lambda kind, data: None)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()

    def test_included_plugins_run_here(self):
        """The same plugin folders, through the app's own runner; here without bubblewrap."""
        import jobs
        import plugins
        a = self.app
        a.settings.update({"pluginsEnabled": False})
        takes = []
        for text in ("First take of the day", "Second take"):
            path = a.history.new_path(text)
            tone = (0.3 * np.sin(2 * np.pi * 220 * np.arange(24000 * 3) / 24000)).astype("float32")
            tone[24000:48000] = 0
            import cns_core
            cns_core.write_audio(path, tone, 24000)
            a.history.record(path, {"text": text, "voice": "Test voice"})
            takes.append(path)
        runs = {"split-pauses": {"audio": takes[0]}, "reels-sound": {"audio": takes[0]}, "sort-takes": {"takes": takes},
                "article-link": {"url": "http://127.0.0.1:1/"}}
        with mock.patch.object(plugins.Plugins, "sandbox", lambda self: "none"), mock.patch.object(runtime, "python", lambda: sys.executable), mock.patch.object(a.runtime, "ready", lambda: True):
            for pid, inputs in runs.items():
                self.addCleanup(shutil.rmtree, os.path.join(HOME, "plugins", pid), True)
                a.op_plugins_add(pid, True)
                self.assertTrue(a.settings["pluginsEnabled"])
                view = next(p for p in a.op_plugins_list() if p["id"] == pid)
                self.assertEqual((view["included"], view["trusted"], view["network"]), (True, True, pid == "article-link"))
                action = view["actions"][0]["id"]
                job = a.jobs.get(a.op_plugins_run(pid, action, inputs))
                end = time.time() + 60
                while job.state in jobs.ACTIVE and time.time() < end:
                    time.sleep(0.1)
                if pid == "article-link":   # a local address: refused by the plugin itself
                    self.assertEqual(job.state, "failed")
                    self.assertIn("local network", job.error)
                    continue
                self.assertEqual(job.state, "done", job.error)
                names = [o["name"] for o in job.result["outputs"]]
                self.assertTrue(names, pid)
                if pid == "sort-takes":
                    self.assertEqual(names, ["Test voice/First take of the day.wav", "Test voice/Second take.wav"])
                    out = tempfile.mkdtemp(dir=HOME)
                    a.op_plugins_save_all([[o["path"], o["name"]] for o in job.result["outputs"]], out)
                    self.assertTrue(os.path.isfile(os.path.join(out, "Test voice", "Second take.wav")))
                    with self.assertRaises(ValueError):
                        a.op_plugins_save_all([[job.result["outputs"][0]["path"], "../x.wav"]], out)
            self.assertEqual([i["state"] for i in a.op_plugins_included()], ["added"] * 4)
        import studio
        with mock.patch.object(studio, "trash", lambda path: shutil.rmtree(path, ignore_errors=True)):   # no send2trash here
            a.op_plugins_delete("split-pauses")
        self.assertEqual(a.op_plugins_included()[0]["state"], "absent")


@APP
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
        a.settings.update({"pluginsEnabled": True})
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


@APP
class Access(unittest.TestCase):
    """The Hugging Face token, and the recordings the page removes from a dataset."""

    def test_token_never_leaves(self):
        from actions import Actions
        sent = []
        app = Actions(lambda kind, data: sent.append(data))
        try:
            got = app.op_settings_set({"hfToken": " hf_secret123 "})
            self.assertTrue(got["hfTokenSet"])
            self.assertNotIn("hf_secret123", json.dumps([got, app.op_state(), sent], default=str))
            self.assertEqual(store.Settings().token, "hf_secret123")   # saved for the next start
            self.assertFalse(app.op_settings_set({"hfToken": ""})["hfTokenSet"])
            self.assertNotIn("hf_secret123", pathlib.Path(app.settings.path).read_text(encoding="utf-8"))
        finally:
            app.shutdown()

    def test_token_is_not_redirected_to_another_host(self):
        import http.server
        import models
        seen = {}

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                seen[self.path] = self.headers.get("Authorization")
                if self.path.startswith("/go"):
                    self.send_response(302)
                    self.send_header("Location", "/same" if self.path == "/go-same" else other + "/other")
                    self.end_headers()
                else:
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b"[]")

            def log_message(self, *a):
                pass
        servers = [http.server.ThreadingHTTPServer(("127.0.0.1", 0), H) for _ in range(2)]
        for s in servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        here, other = ("http://127.0.0.1:%d" % s.server_port for s in servers)
        try:
            models.fetch_json(here + "/go-same", "hf_x")
            models.fetch_json(here + "/go-away", "hf_x")
            self.assertEqual((seen["/same"], seen["/go-away"], seen["/other"]), ("Bearer hf_x", "Bearer hf_x", None))
        finally:
            for s in servers:
                s.shutdown()
                s.server_close()

    def test_catalog_takes_only_usable_models(self):
        import models
        files = lambda *n: [{"rfilename": x} for x in n]
        got = models.parse_catalog([
            {"id": "a/lora", "siblings": files("adapter_config.json", "adapter_model.safetensors"), "tags": ["en"], "downloads": 9},
            {"id": "b/full", "siblings": files("config.json", "model.safetensors", "tokenizer.json"), "tags": ["uk"], "gated": "auto"},
            {"id": "c/model-mlx", "siblings": files("config.json", "model.safetensors", "tokenizer.json")},
            {"id": "d/readme", "siblings": files("README.md")}])
        self.assertEqual([(c["id"], c["kind"], c["gated"]) for c in got], [("b/full", "omnivoice", True), ("a/lora", "lora", False)])

    @unittest.skipIf(np is None, "numpy and scipy are needed")
    def test_folder_recordings_keep_their_own_paths(self):
        import cns_core
        from actions import Actions
        src, out = tempfile.mkdtemp(dir=HOME), tempfile.mkdtemp(dir=HOME)
        os.makedirs(os.path.join(src, "sub"))
        for p in ("take.wav", os.path.join("sub", "take.wav")):
            cns_core.write_audio(os.path.join(src, p), np.zeros(1600, dtype="float32"), 16000)
        files = Actions._recordings([src])
        self.assertEqual(len(files), 2)

        class Job:
            check = staticmethod(lambda: None)
        sources = Actions._dataset(None, Job, files, out)
        self.assertEqual(sorted(sources.values()), sorted(files))   # two takes of one name stay two
        self.assertEqual(sorted(sources), sorted(os.listdir(out)))


@APP
@unittest.skipIf(np is None, "needs numpy and scipy")
class SystemPages(unittest.TestCase):
    """Data & Privacy never leaves the app's folders, plugins that are off run nothing, the log is rotated."""

    @classmethod
    def setUpClass(cls):
        import actions
        cls.actions, cls.app = actions, actions.Actions(lambda kind, data: None)

    @classmethod
    def tearDownClass(cls):
        cls.app.shutdown()

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cns-bin-", dir=HOME)
        self.gone = []

        def fake(path):   # the tests never fill the real Recycle Bin
            if os.path.lexists(path):
                self.gone.append(os.path.abspath(path))
                shutil.move(path, os.path.join(self.tmp, str(len(self.gone))))
        real, self.actions.trash = self.actions.trash, fake
        self.addCleanup(setattr, self.actions, "trash", real)

    def touch(self, *parts):
        p = os.path.join(*parts)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as f:
            f.write("x")
        return p

    def junction(self, target, link):
        import pro
        os.makedirs(os.path.dirname(link), exist_ok=True)
        pro.link(target, link)

    def test_only_the_apps_own_audio_is_deleted(self):
        a, out = self.app, os.path.join(self.tmp, "music")
        a.settings.update({"outputsDir": out})
        self.addCleanup(a.settings.update, {"outputsDir": ""})
        take = os.path.join(store.outputs(a.settings), "2026-01-02 03.04.05 hi")
        for e in (".wav", ".srt", ".words.json"):
            self.touch(take + e)
        a.history.record(take + ".wav", {"text": "hi"})
        foreign = [self.touch(out, "song.wav"), self.touch(out, "2026-01-02 03.04.05 mine.wav"), self.touch(out, "Batch", "album", "a.wav"),
             self.touch(out, "Converted", "notes.txt"), self.touch(self.tmp, "elsewhere", "keep.wav")]
        self.junction(os.path.join(self.tmp, "elsewhere"), os.path.join(out, "Separated"))
        self.touch(out, "Batch", "2026-01-02 03.04.05", "1.wav")
        a.op_privacy_delete("outputs")
        self.assertTrue(all(os.path.isfile(p) for p in foreign))
        self.assertFalse(any(os.path.exists(take + e) for e in (".wav", ".srt", ".words.json", ".plist")))
        self.assertFalse(os.path.exists(os.path.join(out, "Batch", "2026-01-02 03.04.05")))

    def test_delete_all_keeps_links_targets_recordings_and_foreign_files(self):
        a = self.app
        kept = self.touch(self.tmp, "outside", "keep.txt")
        self.junction(os.path.dirname(kept), os.path.join(HOME, "engines", "applio", "logs"))
        mine = self.touch(HOME, "my-own.txt")
        self.touch(HOME, "logs", "x.log")
        left = a.sweep(self.actions.APP_DATA)
        self.assertEqual(left, [])
        self.assertTrue(os.path.isfile(kept) and os.path.isfile(mine))
        self.assertFalse(os.path.exists(os.path.join(HOME, "engines")))
        self.assertTrue(all(p.startswith(HOME + os.sep) for p in self.gone))
        os.makedirs(os.path.join(HOME, "logs"), exist_ok=True)

    def ended(self, j, seconds=30):
        """Waits for a task, but not for ever: a test that hung held the build machines for six hours."""
        end = time.time() + seconds
        while j.state in ("queued", "running"):
            self.assertLess(time.time(), end, "the task never ended")
            time.sleep(0.02)

    def test_a_missing_voices_folder_or_a_failing_listener_does_not_stop_the_tasks(self):
        a = self.app
        shutil.rmtree(a.voices.root, ignore_errors=True)
        self.ended(a.jobs.submit("tools", "first", lambda job: {}, lane="alive"))
        self.assertFalse(a.voices.tidy())   # what every finished task calls
        self.assertTrue(os.path.isdir(a.voices.root))

        def broken(job):
            raise RuntimeError("listener")
        a.jobs.listeners.append(broken)
        try:
            for title in ("second", "third"):
                j = a.jobs.submit("tools", title, lambda job: {}, lane="alive")
                self.ended(j)
                self.assertEqual(j.state, "done")
        finally:
            a.jobs.listeners.remove(broken)

    def test_delete_refuses_while_a_task_runs(self):
        a, go = self.app, threading.Event()
        j = a.jobs.submit("tools", "wait", lambda job: go.wait(20) and {}, lane="test")
        try:
            for op in (lambda: a.op_privacy_delete("logs"), a.op_privacy_wipe):
                with self.assertRaisesRegex(ValueError, "may be using"):
                    op()
        finally:
            go.set()
            self.ended(j)

    def test_one_voice_training_at_a_time(self):
        a, go = self.app, threading.Event()
        j = a.jobs.submit("train", "my-voice", lambda job: go.wait(20) and {}, lane="test")
        try:
            for op in (lambda: a.op_train_start("my-voice", resume=True), lambda: a.op_train_delete("my-voice")):
                with self.assertRaisesRegex(ValueError, "being trained"):
                    op()
        finally:
            go.set()
            self.ended(j)

    def test_plugins_off_run_nothing(self):
        a = self.app
        a.settings.update({"pluginsEnabled": True})
        pid = "gain" if os.path.isdir(os.path.join(HOME, "plugins", "gain")) else a.op_plugins_install(a.op_plugins_example())
        a.op_plugins_trust(pid, True, False)
        self.addCleanup(shutil.rmtree, os.path.join(HOME, "plugins", pid), True)
        self.addCleanup(a.plugins.trust, pid, False, False)
        wav = self.touch(self.tmp, "p.wav")
        start = a.plugins.prepare(pid, "gain", {"audio": wav}, False)
        a.settings.update({"pluginsEnabled": False})
        with self.assertRaisesRegex(ValueError, "switched off"):
            a.plugins.prepare(pid, "gain", {"audio": wav}, False)
        with self.assertRaisesRegex(ValueError, "switched off"):
            a.plugins.run(None, start)   # one that waited, or Retry

    def test_log_is_rotated_with_one_old_copy(self):
        a = self.app
        for _ in range(3 * self.actions.LOG_LIMIT // 1000):
            a.log("y" * 1000)
        d = os.path.dirname(a.log_path)
        self.assertEqual(sorted(f for f in os.listdir(d) if f.startswith("app.log")), ["app.log", "app.log.1"])
        self.assertLess(os.path.getsize(a.log_path), self.actions.LOG_LIMIT + 2000)

    def test_task_parameters_have_no_secrets(self):
        import jobs
        self.assertEqual(jobs.parameters({"text": "a" * 400, "apiKey": "s", "consent": True, "voice": None, "p": {"token": "t", "n": 1}}),
                         {"text": {"chars": 400}, "p": {"n": 1}})


@APP
class Speech(unittest.TestCase):
    """The Speech page's backend: older takes, dry files, presets that travel to and from a Mac, the Edge voice change."""
    @classmethod
    def setUpClass(cls):
        import actions
        cls.a = actions.Actions(lambda *x: None)

    @classmethod
    def tearDownClass(cls):
        cls.a.shutdown()

    def test_history_pages_and_the_dry_file(self):
        self.addCleanup(self.a.settings.update, {"outputsDir": self.a.settings["outputsDir"]})
        self.a.settings.update({"outputsDir": tempfile.mkdtemp(dir=HOME)})   # other tests leave takes of their own
        h, root = self.a.history, store.outputs(self.a.settings)
        for i in range(45):
            path = os.path.join(root, "page %02d.wav" % i)
            open(path, "wb").close()
            h.record(path, {"text": str(i), "seconds": 1.0})
        open(os.path.join(root, "page 00.dry.wav"), "wb").close()
        every = h.all(1000)
        self.assertEqual(len(h.all()), 40)
        self.assertEqual(self.a.op_history_list(40, 3), every[40:43])
        self.assertEqual([g["text"] for g in every if g["dry"]], ["0"])

    def test_preset_keeps_format_and_can_be_renamed(self):
        a = self.a
        a.op_presets_save("Old", {"style": {"pitch": 1.0}, "chain": [], "format": {"id": "mp3", "quality": 128}, "formant": 1.0})
        a.op_presets_rename("Old", "New")
        p = [x for x in a.op_presets_list() if x["name"] in ("Old", "New")]
        self.assertEqual([(x["name"], x["format"]) for x in p], [("New", {"id": "mp3", "quality": 128})])
        a.op_presets_save("Other", {"style": {}, "chain": []})
        with self.assertRaisesRegex(ValueError, "already exists"):
            a.op_presets_rename("Other", "New")
        import actions
        real, actions.trash = actions.trash, os.remove   # not the real Recycle Bin, and no send2trash on a Mac
        self.addCleanup(setattr, actions, "trash", real)
        a.op_presets_delete("New")
        a.op_presets_delete("Other")
        self.assertEqual([x["name"] for x in a.op_presets_list() if x["name"] in ("New", "Other")], [])

    def test_edge_voice_change_needs_a_target(self):
        a = self.a
        self.assertIsNone(a._edge_then())
        a.settings.update({"edgeThen": True, "edgeThenKind": "rvc"})
        try:
            with self.assertRaisesRegex(ValueError, "Pick a voice to change to"):
                a._edge_then()
        finally:
            a.settings.update({"edgeThen": False})

    def test_edge_take_changes_voice_in_the_same_task(self):
        import wave
        a, made, calls = self.a, {}, []

        def sound(path):
            with wave.open(path, "wb") as w:
                w.setparams((1, 2, 8000, 0, "NONE", ""))
                w.writeframes(bytes(1600))
            return path

        def script(job, args, req):
            calls.append((req["rate"], req["pitch"], req["volume"]))
            return {"outputs": [sound(os.path.join(a.tmp, "edge.wav"))]}

        def convert(job, engine, paths, model, voice, params, out_dir):
            if calls[-1][2] == "-7%":
                raise RuntimeError("broken model")
            return [{"path": sound(os.path.join(out_dir, "c.wav"))}], []
        job = type("J", (), {"say": lambda *x: None, "check": lambda *x: None, "log": lambda *x: None})()
        fakes = {"_online": lambda: None, "_edge_then": lambda: ("rvc", "Bob", "folder", None, {}), "script": script, "convert": convert}
        a.settings.update({"edgeVoice": "en-US-AriaNeural", "edgeRate": 20, "edgePitch": -5, "edgeVolume": 10})
        submit = a.jobs.submit
        a.jobs.submit = lambda kind, title, run, **kw: made.update(run=run, lane=kw["lane"]) or type("R", (), {"id": "x"})
        vars(a).update(fakes)
        try:
            a._edge("Hello there")
            out = made["run"](job)
            a.settings.update({"edgeVolume": -7})
            a._edge("Hello again")
            kept = made["run"](job)
        finally:
            a.jobs.submit = submit
            for k in fakes:
                delattr(a, k)
        self.assertEqual((calls[0], made["lane"]), (("+20%", "-5Hz", "+10%"), "engine"))
        self.assertTrue(os.path.isfile(out["dry"]))
        self.assertEqual(a.history.meta(out["path"])["voice"], "Edge → RVC · Bob")
        self.assertIn("not changed", kept["notice"])
        self.assertEqual(a.history.meta(kept["path"])["voice"], "en-US-AriaNeural")


@unittest.skipIf(np is None, "needs numpy and scipy")
class LongSampleWithoutOmniVoice(unittest.TestCase):
    """VoxCPM2 alone: a long recording is cut by the engine's own vox_sample, run here with a stand-in Whisper."""
    @classmethod
    def setUpClass(cls):
        import actions
        cls.a = actions.Actions(lambda *x: None)

    @classmethod
    def tearDownClass(cls):
        cls.a.shutdown()

    def voice(self, seconds):
        """A new voice with a recording of `seconds` as its sample, and the engine standing in for this test."""
        import wave
        import cns_vox
        import worker
        a = self.a
        vid = a.voices.create("Long")
        self.addCleanup(shutil.rmtree, a.voices.path(vid), True)
        self.last = vid
        ref = a.voices.path(vid, "reference.wav")
        t = np.arange(16000 * 4) / 16000.0
        phrase = np.concatenate([0.2 * np.sin(2 * np.pi * 180 * t), np.zeros(8000)])   # 4 s of sound, a pause
        pcm = (np.resize(phrase, 16000 * seconds) * 32767).astype("<i2").tobytes()
        with wave.open(ref, "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(pcm)
        with open(ref, "rb") as f:
            before = f.read()

        def load(path, sr=16000):
            with wave.open(path, "rb") as w:
                return np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768

        def engine(job, req):
            self.assertEqual(req["cmd"], "vox_sample")
            fake = {"load_mono": load, "SR": 16000, "status": lambda *x: None,
                    "cmd_transcribe": lambda r: {"text": "what is left", "language": "en"}}
            with mock.patch.multiple(worker, **fake):
                return cns_vox.cmd_vox_sample(req)
        a.ask = engine
        self.addCleanup(delattr, a, "ask")
        return vid, before

    def clone(self, seconds, text, asr):
        vid, before = self.voice(seconds)
        job = type("J", (), {"say": lambda *x: None})()
        return vid, before, lambda: self.a.clone(job, vid, text, "en", False, asr, None)

    def mood(self, seconds, text, asr):
        """Adds the voice's own recording as its sad mood; returns the voice and the mood's files."""
        a = self.a
        vid, before = self.voice(seconds)
        job = type("J", (), {"id": "x"})()
        paths = {"asr": asr, "omnivoice": None}
        with mock.patch.object(a.models, "path", paths.get), \
                mock.patch.object(a.jobs, "submit", lambda kind, title, run, **kw: run(job) and None or job):
            a.op_moods_set(vid, "sad", a.voices.path(vid, "reference.wav"), text)
        return vid

    def test_a_long_mood_sample_is_cut_too(self):
        vid = self.mood(180, "The text of the whole recording.", "whisper")
        sad = self.a.voices.meta(vid)["moods"]["sad"]
        self.assertTrue(6 <= sad["seconds"] <= 14.5, sad["seconds"])
        self.assertEqual(sad["refText"], "what is left")
        self.assertEqual(sorted(os.listdir(self.a.voices.path(vid, "moods"))), ["sad.orig.wav", "sad.studio.json", "sad.wav"])  # the recording is kept

    def test_without_whisper_a_long_mood_sample_is_refused_and_nothing_is_written(self):
        with self.assertRaisesRegex(ValueError, "Download Whisper"):
            self.mood(180, "The text of the whole recording.", None)
        self.assertFalse(os.path.exists(self.a.voices.path(self.last, "moods", "sad.wav")))

    def test_the_best_seconds_become_the_sample_and_the_recording_is_kept(self):
        vid, before, run = self.clone(180, "The text of the whole recording.", "whisper")
        run()
        v = self.a.voices.view(vid)
        self.assertTrue(6 <= v["seconds"] <= 14.5, v["seconds"])
        self.assertEqual(v["refText"], "what is left")
        with open(self.a.voices.path(vid, "reference.orig.wav"), "rb") as f:
            self.assertEqual(f.read(), before)

    def test_without_whisper_a_long_recording_is_refused_and_left_alone(self):
        vid, before, run = self.clone(180, "The text of the whole recording.", None)
        with self.assertRaisesRegex(ValueError, "Download Whisper"):
            run()
        with open(self.a.voices.path(vid, "reference.wav"), "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(sorted(x for x in os.listdir(self.a.voices.path(vid)) if x.endswith(".wav")), ["reference.wav"])

    def test_without_whisper_a_short_recording_keeps_its_typed_text(self):
        vid, _, run = self.clone(8, "Typed text.", None)
        run()
        self.assertEqual(self.a.voices.view(vid)["refText"], "Typed text.")


@APP
class TrainingRounds(unittest.TestCase):
    """The rounds of a pronunciation training: listed, one taken into use, the original again."""

    def test_use_a_round_and_go_back(self):
        import actions
        with tempfile.TemporaryDirectory() as d:
            class App:
                voices = type("V", (), {"path": lambda self, vid, *p: os.path.join(d, *p)})()
                _training_base = actions.Actions._training_base

                def _voices_changed(self):
                    pass
            for n in ("adapted-en.r1.npz", "adapted-en.r1.wav", "reference.wav"):
                open(os.path.join(d, n), "wb").write(b"x")
            with open(os.path.join(d, "adapted-en.json"), "w") as f:
                json.dump({"history": [{"round": 0, "pronunciation": 0.5, "likeness": 0.7}, {"round": 1, "pronunciation": 0.8, "likeness": 0.6}]}, f)
            actions.Actions.op_voices_train_use(App(), "v", "en", 1)
            got = actions.Actions.op_voices_rounds(App(), "v", "en")
            self.assertEqual((got["kept"], len(got["rows"])), (1, 2))
            self.assertTrue(os.path.isfile(os.path.join(d, "adapted-en.npz")))
            actions.Actions.op_voices_train_use(App(), "v", "en", 0)
            self.assertEqual(actions.Actions.op_voices_rounds(App(), "v", "en")["kept"], 0)
            self.assertFalse(os.path.exists(os.path.join(d, "adapted-en.npz")))


@APP
class BuiltInSpeakers(unittest.TestCase):
    def test_only_sure_speakers_block_monitoring(self):
        import realtime
        self.assertEqual(realtime.speakers("Speakers (Realtek(R) Audio)", True), "builtin")
        self.assertEqual(realtime.speakers("Speakers (Realtek(R) Audio)", False), "maybe")
        self.assertIsNone(realtime.speakers("Speakers (USB Audio Device)", True))
        self.assertIsNone(realtime.speakers("Headphones (Realtek(R) Audio)", True))


class MoodRecordingOverSliders(unittest.TestCase):
    """V12: the API must not lay a mood's sliders over the voice's own recording of that mood."""

    def style_for(self, recorded, mood="cheerful"):
        import localapi
        asked = []

        class Voices:
            def mood_spec(self, voice, m, language, adapt):
                return {"audio": "cheerful.wav"} if recorded else None

        class App:
            settings = {"engine": "omnivoice", "adaptAccent": True}
            voices = Voices()

            def synth_request(self, text, voice, language, engine, over):
                return {"params": {"style": over["style"]}, "voice": {"audio": "reference.wav"}}

            def ask(self, job, req):
                asked.append(req)
                return {"seconds": 1}

        class Jobs:
            def submit(self, kind, title, run, **k):
                run(None)
                return type("J", (), {"id": "j1"})()

        api = localapi.LocalApi.__new__(localapi.LocalApi)
        api.app, api.proc, api.remote, api.outputs = App(), None, {}, HOME
        api.app.jobs = Jobs()
        api._submit("synthesize", {"text": "hi", "voice": "v1", "mood": mood}, "api")
        return asked[0]["params"]["style"]

    def test_a_recorded_mood_is_neutral_and_an_unrecorded_one_keeps_the_sliders(self):
        neutral = {"intonation": 0.0, "energy": 0.0, "pitch": 0.0, "tone": 0.0, "pauses": 1.0, "volume": 0}
        self.assertEqual(self.style_for(True), neutral)
        self.assertEqual(self.style_for(False), {"intonation": 0.6, "energy": 0.5, "pitch": 1.0, "tone": 0.3, "pauses": 0.9, "volume": 0})


class OpenAIModelNames(unittest.TestCase):
    """/v1/audio/speech with "tts-1": the app's own engine speaks (runs on every system, no engine needed)."""

    def engine_for(self, selected, **request):
        import localapi
        seen = []

        class App:
            settings = {"engine": selected}

            def synth_request(self, text, voice, language, engine, over):
                seen.append(engine)
                return {"params": {}}

        class Jobs:
            def submit(self, *a, **k):
                return type("J", (), {"id": "j1"})()

        api = localapi.LocalApi.__new__(localapi.LocalApi)
        api.app, api.proc, api.remote, api.outputs = App(), None, {}, HOME
        api.app.jobs = Jobs()
        api._submit("synthesize", dict({"text": "hi"}, **request), "api")
        return seen[0]

    def test_the_selected_engine_and_never_the_online_one(self):
        self.assertEqual(self.engine_for("voxcpm2", appEngine=True), "voxcpm2")
        self.assertEqual(self.engine_for("edge", appEngine=True), "omnivoice")
        self.assertEqual(self.engine_for("voxcpm2", appEngine=True, engine="omnivoice"), "omnivoice")
        self.assertEqual(self.engine_for("voxcpm2"), "omnivoice")          # /v1/synthesize as before


if __name__ == "__main__":
    unittest.main()
