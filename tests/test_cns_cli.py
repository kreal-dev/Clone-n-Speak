"""tools/cns against the real local API server with a stand-in engine.  Stdlib only, no app and no models."""
import os
import pathlib
import select
import subprocess
import sys
import time
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_api_server as api  # noqa: E402

CNS = str(pathlib.Path(__file__).resolve().parent.parent / "tools" / "cns")


@unittest.skipIf(os.name == "nt", "the command is shipped with the Mac app")
class CommandLine(api.Base):
    def setUp(self):
        super().setUp()
        self.backend = api.SpeechBackend(self.outputs)
        self.srv.core.backend = self.backend
        self.srv.core.poll = 0.01
        self.bin = os.path.join(self.tmp.name, "bin")
        os.mkdir(self.bin)
        self.played = os.path.join(self.tmp.name, "played")
        with open(os.path.join(self.bin, "afplay"), "w") as f:
            f.write('#!/bin/sh\ncat "$1" > "%s"\n' % self.played)
        os.chmod(os.path.join(self.bin, "afplay"), 0o755)

    def env(self, key=api.KEY, port=None):
        env = {"HOME": self.tmp.name, "PATH": self.bin + ":/usr/bin:/bin", "CNS_PORT": str(port or self.port)}
        if key is not None:
            env["CNS_KEY"] = key
        return env

    def cns(self, *args, stdin="", **env):
        # a new session has no controlling terminal, so nothing can be asked
        return subprocess.run([sys.executable, CNS, *args], input=stdin.encode(), capture_output=True,
                              env=self.env(**env), cwd=self.tmp.name, timeout=20, start_new_session=True)

    def test_say_to_a_file_in_three_formats(self):
        for ext in ("wav", "flac", "m4a"):
            r = self.cns("say", "Hello", "--voice", "anna", "-o", "out." + ext, "--speed", "1.5")
            self.assertEqual(r.returncode, 0, r.stderr)
            with open(os.path.join(self.tmp.name, "out." + ext), "rb") as f:
                self.assertEqual(f.read(), b"RIFF-" + ext.encode())
        params = self.backend.submits[-1][1]
        self.assertEqual((params["text"], params["voice"], params["speed"], params["appEngine"]),
                         ("Hello", "anna", 1.5, True))

    def test_say_reads_stdin_and_plays(self):
        r = self.cns("say", "--voice", "Олена", "--model", "voxcpm2", "--instructions", "softly", stdin="Привіт\n")
        self.assertEqual(r.returncode, 0, r.stderr)
        params = self.backend.submits[-1][1]
        self.assertEqual((params["text"], params["voice"], params["instruction"], params["engine"]),
                         ("Привіт\n", "v2", "softly", "voxcpm2"))
        with open(self.played, "rb") as f:
            self.assertEqual(f.read(), b"RIFF-wav")

    def test_voices(self):
        r = self.cns("voices")
        self.assertEqual((r.returncode, r.stdout.decode()), (0, "Anna\tuk\nОлена\tuk\n"))

    def test_status(self):
        r = self.cns("status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.decode().splitlines(),
                         ["Clone'n'Speak is running: http://127.0.0.1:%d" % self.port, "Voices: 2",
                          "Engines: omnivoice, voxcpm2"])

    def test_version_needs_neither_app_nor_key(self):
        r = self.cns("version", key=None, port=1)
        self.assertEqual(r.returncode, 0)
        self.assertRegex(r.stdout.decode(), r"^cns \d+\.\d+\.\d+\n$")

    def test_closed_app_is_code_2_without_asking_for_a_key(self):
        self.srv.shutdown()
        for args in (("status",), ("voices",), ("say", "hi", "--voice", "anna")):
            r = self.cns(*args, key=None)
            self.assertEqual(r.returncode, 2, (args, r.stderr))
            self.assertIn(b"not running, or its local API is off", r.stderr)

    def test_no_key_is_code_3_and_stdin_is_not_taken_for_it(self):
        r = self.cns("say", "--voice", "anna", key=None, stdin=api.KEY + "\n")
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertEqual(self.backend.submits, [])

    def test_wrong_or_broken_key_is_code_3_and_never_printed(self):
        for key in ("cns_wrong-secret", "cns_two\nlines-secret", "ключ-secret"):
            r = self.cns("voices", key=key)
            self.assertEqual(r.returncode, 3, r.stderr)
            self.assertNotIn(b"secret", r.stdout + r.stderr)
            self.assertNotIn(b"Traceback", r.stderr)

    def test_key_is_asked_on_the_terminal_without_echo(self):
        self.ask_and_paste(after=0.2)

    def ask_and_paste(self, after):
        import pty
        pid, fd = pty.fork()
        if pid == 0:
            os.execve(sys.executable, [sys.executable, CNS, "voices"], self.env(key=None))
        seen, sent, end = b"", False, time.time() + 20
        while time.time() < end:
            if select.select([fd], [], [], 0.1)[0]:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    break
                if not chunk:
                    break
                seen += chunk
            if not sent and b"paste it here" in seen:
                time.sleep(after)
                os.write(fd, api.KEY.encode() + b"\n")
                sent = True
        os.close(fd)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), 0, seen)
        self.assertIn(b"Anna", seen)
        self.assertNotIn(api.KEY.encode(), seen)

    def test_usage_errors_are_code_64(self):
        for args in (("say", "hi"), ("say", "hi", "--voice", "anna", "-o", "x.mp3"), ("say", "--voice", "anna"),
                     ("voices", "--key", api.KEY), ("say", "hi", "--voice", "anna", "--key=" + api.KEY), ()):
            self.assertEqual(self.cns(*args).returncode, 64, args)
        self.assertEqual(self.backend.submits, [])

    def test_failure_is_code_1_and_keeps_the_old_file(self):
        out = os.path.join(self.tmp.name, "keep.wav")
        with open(out, "wb") as f:
            f.write(b"old")
        r = self.cns("say", "hi", "--voice", "nobody", "-o", out)
        self.assertEqual(r.returncode, 1)
        self.assertIn("Unknown voice 'nobody'. Voices: Anna", r.stderr.decode())
        self.backend.end = "failed"
        self.assertEqual(self.cns("say", "hi", "--voice", "anna", "-o", out).returncode, 1)
        with open(out, "rb") as f:
            self.assertEqual(f.read(), b"old")
        self.assertEqual([n for n in os.listdir(self.tmp.name) if n.startswith(".cns-")], [])


@unittest.skipIf(os.name == "nt", "the command is shipped with the Mac app")
class SlowPaste(CommandLine):
    limits = api.Limits(socket_timeout=1)

    def test_a_key_pasted_later_than_the_server_waits_still_works(self):
        self.ask_and_paste(after=1.8)


for name in [n for n in dir(CommandLine) if n.startswith("test_")]:
    setattr(SlowPaste, name, None)          # only its own test


if __name__ == "__main__":
    unittest.main()
