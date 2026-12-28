"""The pause tag (T2): parsing, the silence in a finished take, subtitles, file names, Edge.

The speech engine is a stand-in that speaks a tone with quiet edges, as a model does; no models, no mlx.
Run: python3 -m unittest tests.test_pause      (needs numpy and scipy)
"""
import importlib.util
import os
import pathlib
import sys
import tempfile
import unittest
import wave
from unittest import mock

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Sources"))
_spec = importlib.util.spec_from_file_location("worker_pause", ROOT / "Sources" / "worker.py")
worker = importlib.util.module_from_spec(_spec)
_stdout = sys.stdout
_spec.loader.exec_module(worker)  # the worker redirects stdout to stderr on import
sys.stdout = _stdout

import cns_batch  # noqa: E402
import cns_edge  # noqa: E402
import cns_pause  # noqa: E402
import cns_subtitles  # noqa: E402
import cns_vox  # noqa: E402

SR = 48000


def tone(sr, seconds=0.5):
    """A phrase with 0.3 s of near silence on both sides."""
    x = 0.3 * np.sin(2 * np.pi * 220 * np.arange(int(sr * seconds)) / sr)
    quiet = np.full(int(sr * 0.3), 1e-4)
    return np.concatenate([quiet, x, quiet]).astype(np.float32)


class Engine:
    def __init__(self):
        self.texts = []

    def ensure(self, spec, low_memory):
        return "model"

    def unload(self):
        pass

    def sample_rate(self, model):
        return SR

    def prompt(self, model, audio, text):
        return "who"

    def take(self, model, text, who, kw, live):
        self.texts.append(text)
        return tone(SR)


def silences(path):
    """Lengths (s) of the silent stretches longer than 0.15 s: before, between and after the phrases."""
    with wave.open(path, "rb") as f:
        sr = f.getframerate()
        x = np.frombuffer(f.readframes(f.getnframes()), np.int16) / 32768.0
    loud = np.flatnonzero(np.abs(x) > 0.003)
    gaps = [loud[0]] + list(np.diff(loud)[np.diff(loud) > 0.15 * sr]) + [len(x) - 1 - loud[-1]]
    return [g / sr for g in gaps]


class Parsing(unittest.TestCase):
    def setUp(self):
        cns_subtitles.bind(worker)

    def test_forms_of_the_tag(self):
        for text, want in (("[pause 1.5]", 1.5), ("[пауза 1,5]", 1.5), ("[PAUSE]", 1.0), ("[Пауза 0.01]", 0.1), ("[pause 60]", 10.0)):
            self.assertEqual(cns_pause.split("a " + text + " b"), (0.0, [("a", want), ("b", None)]), text)
        self.assertEqual(cns_pause.split("[pausing] a"), (0.0, [("a", None)]))   # not a pause; an unknown tag is not read

    def test_edges_and_tags_in_a_row(self):
        self.assertEqual(cns_pause.split("[pause 2] Hi [pause][pause 0.5]. [pause 3]"), (2.0, [("Hi", 4.5)]))

    def test_numbers_in_a_tag_never_become_words(self):
        out = worker.map_speech("I have 5 cats [pause 5] and 2 dogs", lambda t: t.replace("5", "five").replace("2", "two"))
        self.assertEqual(out, "I have five cats [pause 5] and two dogs")

    def test_not_in_names_or_checks(self):
        self.assertEqual(cns_batch.slugify("Hello [pause 2] world"), "hello-world")
        self.assertEqual(worker.char_error_rate("Hello [пауза 1,5] world", "hello world"), 0.0)

    def test_subtitle_line_breaks_at_a_pause(self):
        heard = [{"word": w, "start": i * 0.4, "end": i * 0.4 + 0.35} for i, w in enumerate("one two three four".split())]
        lines = cns_subtitles.group(cns_subtitles.lay_text("one two [pause 0.3] three four", heard, 2.0))
        self.assertEqual([x["text"] for x in lines], ["one two", "three four"])


@unittest.skipUnless(np is not None, "needs numpy and scipy")
class Speaking(unittest.TestCase):
    def say(self, text):
        engine = Engine()
        cns_vox.bind(worker, engine)
        fd, out = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        self.addCleanup(os.remove, out)
        with mock.patch.object(worker, "report_memory", lambda: None), mock.patch.object(worker, "emit", lambda *a, **k: None):
            cns_vox.cmd_synth({"engine": "voxcpm2", "text": text, "out": out, "language": "en", "model": {"path": "x"},
                               "params": {"style": {"pauses": 3.0}}, "vox": {"instruction": "a voice"}})
        return engine, silences(out)

    def test_silence_is_as_asked(self):
        for seconds in (0.3, 1.5, 5):
            engine, gaps = self.say("Hello there [pause %s] General" % seconds)
            self.assertEqual(len(gaps), 3)
            self.assertAlmostEqual(gaps[1], seconds, delta=0.05)  # the Pauses slider (3x) does not touch it
            self.assertNotIn("pause", " ".join(engine.texts))

    def test_silence_at_both_ends(self):
        _, gaps = self.say("[pause 1] Hello [pause 2]")
        self.assertAlmostEqual(gaps[0], 1.0, delta=0.05)
        self.assertAlmostEqual(gaps[-1], 2.0, delta=0.05)

    def test_omnivoice_gets_no_tag_and_keeps_the_silence(self):
        spoken = []

        def speak(tts, seg, *a, **k):
            spoken.append(seg)
            return tone(worker.SR)
        fd, out = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        self.addCleanup(os.remove, out)
        with mock.patch.object(worker, "_speak", speak), mock.patch.object(worker, "ensure_tts", lambda spec: None), \
                mock.patch.object(worker, "report_memory", lambda: None), mock.patch.object(worker, "emit", lambda *a, **k: None):
            worker.cmd_synth({"text": "I have 5 [пауза 1,5] cats", "out": out, "language": "en", "model": {"path": "x"}})
        self.assertEqual(spoken, ["I have five", "cats"])
        self.assertAlmostEqual(silences(out)[1], 1.5, delta=0.05)

    def test_edge_pieces_are_joined_with_the_silence(self):
        tmp = tempfile.mkdtemp()
        pieces = []
        for i, pause in enumerate((1.5, None)):
            path = os.path.join(tmp, "%d.wav" % i)
            worker.write_wav(path, tone(24000), 24000)
            pieces.append((path, pause))
        out = os.path.join(tmp, "out.wav")
        cns_edge._join(out, pieces, 0.0)
        self.assertAlmostEqual(silences(out)[1], 1.5, delta=0.05)
        os.remove(out)
        os.rmdir(tmp)


if __name__ == "__main__":
    unittest.main()
