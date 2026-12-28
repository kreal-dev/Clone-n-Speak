"""Accent removal at speech time (cns_accent): a narrator reads, Seed-VC converts, the best take stays.

No models and no mlx: speech engines, Whisper, the voice print and Seed-VC are stand-ins. The batch process itself is
real: the worker's wrapper runs with this Python against a stand-in `inference` module.

Run: python3 -m unittest tests.test_accent      (needs numpy and scipy)
"""
import importlib.util
import json
import os
import pathlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from unittest import mock

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None

SOURCES = pathlib.Path(__file__).resolve().parent.parent / "Sources"
sys.path.insert(0, str(SOURCES))
_spec = importlib.util.spec_from_file_location("worker_accent", SOURCES / "worker.py")
worker = importlib.util.module_from_spec(_spec)
sys.modules["worker_accent"] = worker  # the worker passes itself to cns_accent
_stdout = sys.stdout
_spec.loader.exec_module(worker)  # the worker redirects stdout to stderr on import
sys.stdout = _stdout

import cns_accent  # noqa: E402

SR = 24000
# a stand-in Seed-VC: notes what it was asked and returns the source a little quieter
INFERENCE = '''import os, shutil, time
def load_models(a):
    open("loads.txt", "a").write("load\\n")
    return 1
def main(a):
    load_models(a)
    open("pid.txt", "w").write(str(os.getpid()))
    open("calls.txt", "a").write("%s %d %s\\n" % (os.path.basename(a.source), a.diffusion_steps, os.environ.get("HF_HUB_OFFLINE")))
    time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
    stem = os.path.splitext(os.path.basename(a.source))[0]
    shutil.copy(a.source, os.path.join(a.output, "vc_%s_target_1.0_%d_0.7.wav" % (stem, a.diffusion_steps)))
'''


def tone(level, seconds=0.5):
    """A take is told apart by its loudness: the stand-in judges read it back."""
    return (level * np.sin(2 * np.pi * 200 * np.arange(int(SR * seconds)) / SR)).astype(np.float32)


def level(wav):
    return round(float(np.percentile(np.abs(np.asarray(wav)), 99)), 2)


def read_wav(path, sr=SR):
    """worker.load_mono without mlx_audio: the files here are its own 16-bit mono WAVs."""
    with wave.open(str(path)) as f:
        return np.frombuffer(f.readframes(f.getnframes()), dtype="<i2").astype(np.float32) / 32767


def seedvc(root):
    os.makedirs(os.path.join(root, "seed-vc"), exist_ok=True)
    with open(os.path.join(root, "seed-vc", "inference.py"), "w") as f:
        f.write(INFERENCE)
    return {"dir": root, "python": sys.executable}


def alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cns-accent-test-")
        self.patch(worker, load_mono=read_wav)
        self.sample = os.path.join(self.home, "reference.wav")
        worker.write_wav(self.sample, tone(0.3, 1.0))
        self.voice = {"audio": self.sample, "prompt": os.path.join(self.home, "prompt.npz"), "ref_text": "x",
                      "adapt_prompt": os.path.join(self.home, "adapted-en.npz"), "adapt_name": "English"}

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def patch(self, obj, **kw):
        for name, value in kw.items():
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)


@unittest.skipUnless(np is not None, "needs numpy and scipy")
class Batch(Base):
    def test_one_process_converts_every_take_in_as_many_passes_as_asked(self):
        spec = seedvc(self.home)
        out = worker.convert_voices(spec, [tone(0.2), tone(0.4)], self.sample, passes=2)
        self.assertEqual([level(x) for x in out], [0.2, 0.4])
        folder = pathlib.Path(self.home, "seed-vc")
        self.assertEqual((folder / "loads.txt").read_text().split(), ["load"])
        calls = [line.split() for line in (folder / "calls.txt").read_text().splitlines()]
        self.assertEqual(calls, [["s000.wav", "25", "1"], ["s000p.wav", "25", "1"], ["s001.wav", "25", "1"], ["s001p.wav", "25", "1"]])

    def test_training_keeps_fifty_steps_one_pass(self):
        spec = seedvc(self.home)
        worker.convert_voice(spec, tone(0.2), self.sample)
        self.assertEqual(pathlib.Path(self.home, "seed-vc", "calls.txt").read_text().split()[1], "50")

    def test_a_failed_conversion_says_so(self):
        spec = seedvc(self.home)
        pathlib.Path(self.home, "seed-vc", "inference.py").write_text("raise SystemExit(1)\n")
        with self.assertRaises(RuntimeError):
            worker.convert_voices(spec, [tone(0.2)], self.sample)

    def test_the_process_stays_warm_when_asked_and_unload_closes_it(self):
        spec = seedvc(self.home)
        self.addCleanup(worker.close_seedvc)
        folder = pathlib.Path(self.home, "seed-vc")
        worker.convert_voices(spec, [tone(0.2)], self.sample, keep=True)
        first = int((folder / "pid.txt").read_text())
        worker.convert_voices(spec, [tone(0.4)], self.sample, keep=True)
        self.assertEqual(int((folder / "pid.txt").read_text()), first)
        self.assertEqual((folder / "loads.txt").read_text().split(), ["load"])
        self.assertTrue(alive(first))
        worker.cmd_unload({})
        self.assertFalse(alive(first))
        worker.convert_voices(spec, [tone(0.2)], self.sample)  # without keep it goes at once
        self.assertFalse(alive(int((folder / "pid.txt").read_text())))

    def test_low_memory_does_not_keep_it(self):
        self.assertFalse(worker.keep_seedvc({"low_memory": True}))

    def test_stop_ends_the_seedvc_process(self):
        seedvc(self.home)
        script = ("import sys, numpy as np; sys.path.insert(0, %r); import worker\n"
                  "worker.load_mono = lambda p: np.zeros(2400, dtype=np.float32)\n"
                  "worker.convert_voices({'dir': %r, 'python': sys.executable}, [np.zeros(2400, dtype=np.float32)], %r)\n"
                  % (str(SOURCES), self.home, self.sample))
        engine = subprocess.Popen([sys.executable, "-c", script], env=dict(os.environ, FAKE_SLEEP="60"))
        self.addCleanup(engine.kill)
        pid_file = pathlib.Path(self.home, "seed-vc", "pid.txt")
        for _ in range(200):
            if pid_file.exists() and pid_file.read_text():
                break
            time.sleep(0.1)
        child = int(pid_file.read_text())
        self.assertTrue(alive(child))
        engine.send_signal(signal.SIGKILL)  # the worst way the app can stop the engine
        engine.wait()
        for _ in range(50):
            if not alive(child):
                break
            time.sleep(0.1)
        self.assertFalse(alive(child))
        self.assertEqual([p for p in os.listdir(self.home) if p.startswith("tmp")], [])  # no recordings left behind


@unittest.skipUnless(np is not None, "needs numpy and scipy")
class Narrator(Base):
    def setUp(self):
        super().setUp()
        self.shipped = os.path.join(self.home, "shipped")
        os.makedirs(self.shipped)
        for name in ("en-m", "en-f"):
            worker.write_wav(os.path.join(self.shipped, name + ".wav"), tone(0.2))
            pathlib.Path(self.shipped, name + ".txt").write_text("words of " + name)
        self.patch(cns_accent, NARRATORS=self.shipped)
        self.hz, self.designed = 110.0, []
        self.patch(worker, voice_pitch=lambda wav: self.hz)
        self.req = {"voice": self.voice, "native": {"dir": "x", "python": "y"}}

    def pick(self, language="en"):
        def design(phrase, gender):
            self.designed.append(gender)
            return tone(0.3)

        return cns_accent.narrator(worker, self.req, language, "Hello there.", design)

    def test_the_shipped_narrator_follows_the_pitch_of_the_sample(self):
        self.assertEqual((self.pick()["name"], self.pick()["text"]), ("en-m", "words of en-m"))
        self.hz = 210.0
        self.assertEqual(self.pick()["name"], "en-f")
        self.assertEqual(self.designed, [])

    def test_a_language_without_one_gets_a_narrator_made_once(self):
        first = self.pick("de")
        self.assertEqual(self.pick("de"), first)
        self.assertEqual(self.designed, ["m"])
        cns_accent.forget(self.home)  # a new sample
        self.pick("de")
        self.assertEqual(self.designed, ["m", "m"])

    def test_the_narrators_in_the_bundle_come_with_their_words(self):
        folder = SOURCES / "narrators"
        names = sorted(p.stem for p in folder.glob("*.wav"))
        self.assertLessEqual({"%s-%s" % (l, g) for l in "en de es fr it pt pl nl cs ru uk".split() for g in "mf"}, set(names))
        for name in names:
            self.assertTrue((folder / (name + ".txt")).read_text().strip(), name)

    def test_without_seedvc_or_with_the_cleanup_off_there_is_no_narrator(self):
        self.assertTrue(cns_accent.wanted(self.req, "en"))
        self.assertFalse(cns_accent.wanted(dict(self.req, native=None), "en"))
        self.assertFalse(cns_accent.wanted(dict(self.req, voice={"audio": self.sample}), "en"))

    def test_a_trained_language_is_used_only_without_seedvc(self):
        pathlib.Path(self.voice["adapt_prompt"]).write_bytes(b"trained")
        pathlib.Path(self.home, "adapted-en.json").write_text(json.dumps({"trained": {"round": 1}}))
        self.assertTrue(cns_accent.wanted(self.req, "en"))  # with Seed-VC the narrator reads
        self.assertEqual(worker.ensure_adapted(dict(self.req, native=None), "en", "Hello."), self.voice["adapt_prompt"])

    def test_a_dying_word_is_not_cut_on_the_way_into_seedvc(self):
        word = np.concatenate([tone(0.3), tone(0.3, 0.3) * np.linspace(1, 0.02, int(SR * 0.3), dtype=np.float32)])
        ready = cns_accent.soft(word, SR, cns_accent.SILENCE)
        sound = np.flatnonzero(np.abs(ready) > 1e-4)
        self.assertGreaterEqual(sound[0] / SR, cns_accent.SILENCE)
        self.assertGreaterEqual((len(ready) - 1 - sound[-1]) / SR, cns_accent.SILENCE)
        self.assertGreater(len(sound) / SR, 0.75)  # the whole tail is there
        edged = cns_accent.soft(tone(0.3), SR)  # a reading that stops dead gets a tail and a soft edge
        self.assertAlmostEqual(len(edged) / SR, 0.5 + cns_accent.TAIL + 2 * cns_accent.AFTER, delta=0.03)
        self.assertEqual(float(edged[-1]), 0.0)

    def test_the_speech_model_and_whisper_make_room_and_one_pass_is_the_default(self):
        order = []
        self.patch(worker, unload_stt=lambda: order.append("whisper"), status=lambda *a, **k: None,
                   convert_voices=lambda spec, waves, target, passes, keep, note: order.append(("seedvc", passes)) or list(waves))
        cns_accent.convert(worker, self.req, [tone(0.2)], lambda: order.append("speech"))
        cns_accent.convert(worker, dict(self.req, accent_passes=2), [tone(0.2)], lambda: None)
        self.assertEqual(order, ["speech", "whisper", ("seedvc", 1), "whisper", ("seedvc", 2)])


@unittest.skipUnless(np is not None, "needs numpy and scipy")
class Speech(Base):
    """OmniVoice end to end with a narrator."""

    def setUp(self):
        super().setUp()
        self.said, self.trims = [], []
        shipped = os.path.join(self.home, "shipped")
        os.makedirs(shipped)
        worker.write_wav(os.path.join(shipped, "en-m.wav"), tone(0.2))
        pathlib.Path(shipped, "en-m.txt").write_text("p")
        self.patch(cns_accent, NARRATORS=shipped)
        self.patch(worker.cns_studio, voice=lambda W, req, spec: spec)  # studio sound has its own tests (test_studio)

        def speak(tts, text, language, prompt, gen, speed=1.0, seed=None, pitch=0.0, melody=1.0, trim=True):
            self.said.append((text, prompt and prompt.get("ref_text"), seed))
            self.trims.append(trim)
            return tone(0.1 + 0.1 * (len(self.said) % 2))

        self.patch(worker, polish=lambda wav, *a, **k: wav)  # the stand-in judges read the loudness
        self.patch(worker, status=lambda *a, **k: None, emit=lambda *a, **k: None, report_memory=lambda: None,
                   ensure_tts=lambda spec: "tts", unload_tts=lambda: None, ensure_stt=lambda *a, **k: "stt",
                   unload_stt=lambda: None, load_prompt=lambda voice, tts: {"ref_text": os.path.basename(voice["prompt"])},
                   build_prompt=lambda tts, audio, text: np.zeros((8, 25)), _speak=speak, voice_pitch=lambda wav: 110.0,
                   _progress_window=lambda *a: None, convert_voices=lambda spec, waves, target, **k: list(waves),
                   sample_print=lambda v: "me", voice_print=level, likeness=lambda a, me: 0.5,
                   transcribe_wave=lambda stt, wav, lang: "Hello there.",
                   pronunciation=lambda stt, wav, text, lang: level(wav))

    def synth(self, text="Hello there. [pause 1.5] Bye now.", **extra):
        req = dict({"text": text, "out": os.path.join(self.home, "out.wav"), "language": "en", "model": {"path": "m"},
                    "voice": self.voice, "native": {"dir": "x", "python": "y"},
                    "params": {"likeness": False, "normalize_text": False}}, **extra)
        return worker.cmd_synth(req)

    def in_a_mood(self):
        return dict(self.voice, mood="sad")  # a mood goes phrase by phrase; the ordinary voice speaks from a bridge

    def test_the_narrator_reads_each_phrase_once(self):
        r = self.synth(voice=self.in_a_mood())
        self.assertEqual(r["accent"], {"method": "native", "narrator": "en-m"})
        self.assertEqual([p for _, p, _ in self.said], ["p", "p"])

    def test_auto_improve_takes_two_and_keeps_the_better(self):
        r = self.synth(voice=self.in_a_mood(), improve={"attempts": 5, "asr_path": "asr"})
        self.assertEqual(len(self.said), 4)
        self.assertEqual(r["accent"]["method"], "native")

    def test_the_pause_stays_between_the_converted_phrases(self):
        r = self.synth(voice=self.in_a_mood())
        quiet = np.abs(read_wav(r["path"])) < 0.002
        edges = np.flatnonzero(np.diff(np.concatenate([[0], quiet.view(np.int8), [0]])))
        self.assertAlmostEqual(max(edges[1::2] - edges[::2]) / SR, 1.5, delta=0.15)
        self.assertEqual(self.trims, [False] * 2)  # the narrator's readings are not cut

    def test_the_ordinary_voice_speaks_from_a_bridge_made_once(self):
        """The narrator's recording goes through Seed-VC once per voice and language; phrases are then plain cloning."""
        converted, saved = [], []

        def save(path, tokens, words):
            pathlib.Path(path).write_text("npz")
            saved.append(words)

        self.patch(worker, save_prompt=save, vox_unload=lambda: None,
                   convert_voices=lambda spec, waves, target, **k: converted.append(len(waves)) or list(waves))
        self.patch(worker.cns_studio, natural=lambda W, spec: tone(0.3))
        for _ in range(2):
            r = self.synth()
            self.assertEqual(r["accent"], {"method": "native", "narrator": "en-m"})
        self.assertEqual([p for _, p, _ in self.said], ["bridge-en.npz"] * 4)
        self.assertEqual((converted, saved), ([1], ["p x"]))  # its words are the narrator's and the person's
        self.voice["ref_text"] = "other words"
        self.synth()
        self.assertEqual(converted, [1, 1])  # another sample: made anew
        cns_accent.forget(self.home)
        self.assertFalse([f for f in os.listdir(self.home) if f.startswith("bridge-")])

    def test_a_voice_without_its_words_still_goes_phrase_by_phrase(self):
        self.voice["ref_text"] = ""
        self.synth()
        self.assertEqual([p for _, p, _ in self.said], ["p", "p"])

    def test_with_the_cleanup_off_nothing_changes(self):
        voice = {k: v for k, v in self.voice.items() if not k.startswith("adapt_")}
        r = self.synth(voice=voice)
        self.assertEqual(r["accent"], {"method": "none", "narrator": None})
        self.assertEqual([p for _, p, _ in self.said], ["prompt.npz"] * 2)

    def test_without_seedvc_nothing_is_learned(self):
        r = self.synth(native=None)
        self.assertEqual(r["accent"]["method"], "none")
        self.assertEqual([p for _, p, _ in self.said], ["prompt.npz"] * 2)
        self.assertFalse(os.path.exists(self.voice["adapt_prompt"]))


@unittest.skipUnless(np is not None, "needs numpy and scipy")
class Progress(Base):
    """What the person reads while Seed-VC converts: phrases, not takes, and no language it can't name."""

    def note(self, language, takes, **voice):
        self.patch(worker, _LANG="en")
        return cns_accent.progress_note(worker, {"voice": voice}, language, takes)

    def test_two_takes_of_a_phrase_count_as_one(self):
        note = self.note("en", 2, adapt_name="en")
        self.assertEqual([note(i, 6) for i in (1, 2, 3, 6)],
                         ["Speaking English in your voice: %d of 3…" % n for n in (1, 1, 2, 3)])

    def test_the_apps_own_name_of_the_language_wins(self):
        self.assertEqual(self.note("de", 1, adapt_name="немецкий")(2, 5), "Speaking немецкий in your voice: 2 of 5…")

    def test_a_code_without_a_name_is_left_out(self):
        self.assertEqual(self.note("tr", 1, adapt_name="tr")(1, 4), "Speaking in your voice: 1 of 4…")

    def test_the_conversion_reports_every_phrase(self):
        said = []
        self.patch(worker, status=said.append, _LANG="en", unload_stt=lambda: None, polish=lambda w, *a, **k: w)

        def convert(spec, waves, target, note=None, **kw):
            for i in range(len(waves)):
                worker.status(note(i + 1, len(waves)))
            return list(waves)

        self.patch(worker, convert_voices=convert)
        cns_accent.convert(worker, {"voice": self.voice, "native": {}}, [tone(0.2)] * 4, lambda: None, "en", 2)
        self.assertEqual(said, ["Speaking English in your voice: %d of 2…" % n for n in (1, 1, 2, 2)])

if __name__ == "__main__":
    unittest.main()
