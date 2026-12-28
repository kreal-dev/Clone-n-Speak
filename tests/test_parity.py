"""What Windows and Linux do like the Mac app, checked on any system by naming the platform (V8d)."""
import importlib.machinery
import importlib.util
import json
import os
import pathlib
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
for p in (ROOT / "Sources", ROOT / "desktop" / "app"):
    sys.path.insert(0, str(p))

import clitool  # noqa: E402
import notify  # noqa: E402


def load_cns():
    loader = importlib.machinery.SourceFileLoader("cns_tool", str(ROOT / "tools" / "cns"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("cns_tool", loader))
    loader.exec_module(module)
    return module


class Notice(unittest.TestCase):
    def test_what_is_worth_saying_is_the_macs(self):
        j = notify.judge
        self.assertIsNone(j("synth", "done", 30, False, "t", None))                # not longer than 30 s
        self.assertEqual(j("synth", "done", 31, False, "t", None), ("Speech is ready", "t", "synth"))
        self.assertIsNone(j("synth", "done", 31, True, "t", None))                 # the window is in front
        self.assertIsNone(j("synth", "stopped", 99, False, "t", None))
        self.assertIsNone(j("tools", "done", 99, False, "t", None))
        self.assertEqual(j("batch", "done", 1, False, "a.txt", None), ("Batch is ready", "a.txt", "jobs"))
        self.assertEqual(j("train", "failed", 1, False, "Anna", "no memory"), ("Training failed", "Anna: no memory", "training"))
        self.assertEqual(j("train", "done", 1, False, "Anna · English", None)[2], "voices")
        self.assertEqual(j("train", "done", 1, False, "Anna · RVC", None)[2], "training")
        self.assertEqual(j("download", "done", 1, False, "OmniVoice", None), ("Model downloaded", "OmniVoice", "models"))

    def test_windows_keeps_the_text_out_of_the_script(self):
        argv, env = notify.command("Speech is ready", "'; calc; '", "jobs", "win32")
        self.assertEqual(argv[0], "powershell")
        self.assertNotIn("calc", " ".join(argv))
        self.assertEqual(env, {"CNS_NOTICE_TITLE": "Speech is ready", "CNS_NOTICE_BODY": "'; calc; '", "CNS_NOTICE_LINK": "clonenspeak:jobs"})

    def test_linux_uses_what_the_system_has(self):
        with mock.patch.object(notify.shutil, "which", lambda n: "/usr/bin/" + n):
            self.assertEqual(notify.command("T", "-a <b>", platform="linux")[0][-3:], ["--", "T", "-a &lt;b&gt;"])
        with mock.patch.object(notify.shutil, "which", lambda n: "/usr/bin/gdbus" if n == "gdbus" else None):
            argv = notify.command("T", "it's", platform="linux")[0]
            self.assertEqual((argv[0], argv[-4]), ("gdbus", "'it\\'s'"))
        with mock.patch.object(notify.shutil, "which", lambda n: None):
            self.assertIsNone(notify.command("T", "b", platform="linux"))


class Click(unittest.TestCase):
    def test_a_link_opens_only_the_pages_of_the_notices(self):
        self.assertEqual(notify.link_page("clonenspeak:voices"), "voices")
        for bad in ("clonenspeak:settings", "clonenspeak:../x", "http://voices", "", None):
            self.assertIsNone(notify.link_page(bad), bad)

    def test_linux_opens_the_page_when_the_notice_is_clicked(self):
        ran, seen = [], []

        def run(argv, **kw):
            ran.append(argv)
            if "--wait" in argv and len(ran) == 1:
                return mock.Mock(returncode=1, stdout=b"", stderr=b"Unknown option")   # an old notify-send
            return mock.Mock(returncode=0, stdout=b"default\n" if "--wait" in argv else b"", stderr=b"")
        with mock.patch.object(notify.shutil, "which", lambda n: "/usr/bin/" + n), mock.patch.object(notify.subprocess, "run", run), \
                mock.patch.object(notify.sys, "platform", "linux"), mock.patch.object(notify.threading, "Thread", lambda target, daemon: mock.Mock(start=target)):
            notify.post("T", "b", "jobs", clicked=seen.append)
            self.assertEqual((len(ran), seen), (2, []))
            notify.post("T", "b", "jobs", clicked=seen.append)
        self.assertEqual(seen, ["jobs"])

    def test_training_goes_on_from_the_newest_step_left(self):
        sys.path.insert(0, str(ROOT / "desktop" / "engine"))
        import vox_train
        with tempfile.TemporaryDirectory() as out:
            def step(n):
                os.makedirs(os.path.join(out, "step-%05d" % n), exist_ok=True)
                open(os.path.join(out, "step-%05d" % n, "lora_weights.safetensors"), "w").close()
                return os.path.join(out, "step-%05d" % n)
            step(100)
            last = step(200)
            open(os.path.join(out, "optimizer.pt"), "w").close()
            load = lambda path: {"folder": last, "step": 200, "optimizer": "state"}   # noqa: E731
            self.assertEqual(vox_train.resume_point(out, load), (last, 200, "state"))
            shutil.rmtree(last)
            self.assertEqual(vox_train.resume_point(out, load)[1:], (100, None))
            shutil.rmtree(os.path.join(out, "step-00100"))
            self.assertIsNone(vox_train.resume_point(out, load))


class CommandTool(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cns-parity-")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))
        self.cns = load_cns()

    def test_the_port_comes_from_the_apps_settings_on_windows_and_linux(self):
        for platform, env, where in (("win32", {"LOCALAPPDATA": self.dir}, "CloneNSpeak"), ("linux", {"XDG_DATA_HOME": self.dir}, "clonenspeak")):
            os.makedirs(os.path.join(self.dir, where), exist_ok=True)
            with open(os.path.join(self.dir, where, "settings.json"), "w") as f:
                json.dump({"apiPort": 19001}, f)
            with mock.patch.object(self.cns.sys, "platform", platform), mock.patch.dict(os.environ, env):
                os.environ.pop("CNS_HOME", None)
                os.environ.pop("CNS_PORT", None)
                self.assertEqual(self.cns.port(), 19001, platform)

    def test_windows_asks_for_the_key_at_its_console(self):
        opened = []

        def no_console(path, flags):
            opened.append(path)
            raise OSError
        with mock.patch.object(self.cns.sys, "platform", "win32"), mock.patch.object(self.cns.os, "open", no_console), mock.patch.dict(os.environ, {"CNS_KEY": ""}):
            with self.assertRaises(self.cns.Stop) as stop:
                self.cns.read_key()
        self.assertEqual((opened, stop.exception.code), (["CONIN$"], self.cns.NO_KEY))

    def test_linux_plays_with_what_it_has(self):
        with mock.patch.object(self.cns.sys, "platform", "linux"), mock.patch.object(self.cns.shutil, "which", lambda n: "/usr/bin/aplay" if n == "aplay" else None):
            self.assertEqual(self.cns.player_command(), ["/usr/bin/aplay"])

    def test_install_writes_a_launcher_and_leaves_a_foreign_one(self):
        env = {"HOME": self.dir, "USERPROFILE": self.dir, "LOCALAPPDATA": os.path.join(self.dir, "Local"), "CNS_HOME": os.path.join(self.dir, "Local", "CloneNSpeak")}
        with mock.patch.dict(os.environ, env):
            for windows, python in ((True, os.path.join(env["CNS_HOME"], "python.exe")), (False, "/opt/it's/python")):
                clitool.install(python, windows)
                with open(clitool.launcher(windows), "rb") as f:
                    text = f.read().decode("ascii" if windows else "utf-8")
                if windows:
                    self.assertTrue(clitool.launcher(True).endswith("cns.cmd"))
                    self.assertIn('"%LOCALAPPDATA%', text)
                    self.assertIn(' -X utf8 ', text)
                    self.assertTrue(text.endswith(" %*\r\n"))
                else:
                    self.assertIn("exec '/opt/it'\\''s/python' ", text)
                    self.assertTrue(os.access(clitool.launcher(False), os.X_OK))
                self.assertEqual(clitool.state(windows), "installed")
                with open(clitool.launcher(windows), "w") as f:
                    f.write("someone else's")
                with self.assertRaises(ValueError):
                    clitool.install(python, windows)

    @unittest.skipIf(os.name == "nt", "a POSIX launcher")
    def test_the_installed_command_runs(self):
        import subprocess
        with mock.patch.dict(os.environ, {"HOME": self.dir, "CNS_HOME": os.path.join(self.dir, "app")}):
            clitool.install(sys.executable, False)
            out = subprocess.run([clitool.launcher(False), "version"], capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertRegex(out.stdout, r"^cns \d+\.\d+")


@unittest.skipIf(sys.platform == "darwin", "the Windows and Linux app")
class Training(unittest.TestCase):
    def test_a_run_goes_on_only_while_a_saved_step_is_left(self):
        import actions
        home = tempfile.mkdtemp(prefix="cns-train-")
        self.addCleanup(lambda: __import__("shutil").rmtree(home, ignore_errors=True))
        run = os.path.join(home, "training", "anna")
        os.makedirs(os.path.join(run, "step-00100"))
        for name in ("info.json", "optimizer.pt"):
            with open(os.path.join(run, name), "w") as f:
                f.write("{}" if name == "optimizer.pt" else '{"title": "Anna"}')
        with mock.patch.dict(os.environ, {"CNS_HOME": home}):
            self.assertEqual([(t["steps"], t["resumable"]) for t in actions.Actions.op_train_list(None)], [([], False)])
            open(os.path.join(run, "step-00100", "lora_weights.safetensors"), "w").close()
            self.assertEqual([(t["steps"], t["resumable"]) for t in actions.Actions.op_train_list(None)], [([100], True)])


if __name__ == "__main__":
    unittest.main()
