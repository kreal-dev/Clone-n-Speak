"""cns_tags.py: the artist and the track in a finished WAV; the sound itself is not touched."""
import os
import plistlib
import shutil
import sys
import tempfile
import unittest
import wave
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "Sources"))
import cns_studio  # noqa: E402
import cns_tags  # noqa: E402
import worker  # noqa: E402


class Tags(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cns-tags-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.wav = os.path.join(self.dir, "o.wav")
        worker.write_wav(self.wav, np.sin(np.arange(2401) / 9) * 0.5)

    def sound(self):
        with wave.open(self.wav) as f:
            return f.readframes(f.getnframes())

    def test_the_text_without_tags_and_stress_is_the_track(self):
        self.assertEqual(cns_tags.title("[angry]Это проба! [pause 1] [sad]  Вре\u0301мени нет ."), "Это проба! Времени нет.")
        long = cns_tags.title("слово " * 60)
        self.assertTrue(long.endswith("слово…") and len(long) <= cns_tags.TITLE + 1)

    def test_written_after_the_sound_which_stays_the_same(self):
        before = self.sound()
        cns_tags.write(self.wav, "[angry] Привет, мир.", "Диктор")
        self.assertEqual(self.sound(), before)
        with open(self.wav, "rb") as f:
            data = f.read()
        self.assertEqual(int.from_bytes(data[4:8], "little") + 8, len(data))
        for part in (b"INAM", "Привет, мир.".encode(), b"IART", "Диктор".encode(), b"id3 ID3"[:4], "Диктор".encode("utf-16")):
            self.assertIn(part, data)
        size = len(data)
        cns_tags.write(os.path.join(self.dir, "none.wav"), "x", "y")  # no file: no error
        with open(self.wav, "ab") as f:
            f.write(b"torn")
        cns_tags.write(self.wav, "x", "y")  # not a whole WAV: left alone
        self.assertEqual(os.path.getsize(self.wav), size + 4)

    def test_every_spoken_file_gets_the_name_of_its_voice(self):
        with open(os.path.join(self.dir, "meta.plist"), "wb") as f:
            plistlib.dump({"name": "Диктор"}, f)
        for voice, name in (({"audio": os.path.join(self.dir, "reference.wav")}, "Диктор"),
                            ({"audio": os.path.join(self.dir, "moods", "sad.wav")}, "Диктор"), (None, "OmniVoice")):
            worker.write_wav(self.wav, np.zeros(2400))
            with mock.patch.object(worker, "cmd_synth", lambda req: {"path": self.wav}):
                worker.COMMANDS["synth"]({"text": "Да.", "voice": voice})
            with open(self.wav, "rb") as f:
                self.assertIn(name.encode(), f.read())


class WholeSentences(unittest.TestCase):
    """A recording that stops mid-word is used up to its last whole sentence."""
    TEXT = "Раз два три четыре пять шесть. Семь восемь девять десять. Подсуди"

    def recording(self, seconds=(4.0, 3.3, 0.9), gap=0.3):
        rng, parts = np.random.default_rng(1), []
        for i, s in enumerate(seconds):
            if i:
                parts.append(np.zeros(int(worker.SR * gap)))
            parts.append(rng.normal(0, 0.1, int(worker.SR * s)))
        return np.concatenate(parts).astype(np.float32)

    def test_a_broken_end_is_noticed(self):
        x = self.recording()
        self.assertTrue(cns_studio.cut_off(x, worker.SR))
        self.assertFalse(cns_studio.cut_off(np.concatenate([x, np.zeros(worker.SR // 5, np.float32)]), worker.SR))

    def test_ends_with_the_last_sentence_that_fits(self):
        x = self.recording()
        wav, words = cns_studio.whole_sentences(x, self.TEXT, worker.SR)
        self.assertEqual(words, "Раз два три четыре пять шесть. Семь восемь девять десять.")
        self.assertAlmostEqual(len(wav) / worker.SR, 7.75, 1)
        self.assertFalse(cns_studio.cut_off(wav, worker.SR))
        wav, words = cns_studio.whole_sentences(x, self.TEXT, worker.SR, longest=6)
        self.assertEqual(words, "Раз два три четыре пять шесть.")

    def test_nothing_is_guessed(self):
        self.assertIsNone(cns_studio.whole_sentences(self.recording((8.0,)), self.TEXT, worker.SR))      # no pause
        self.assertIsNone(cns_studio.whole_sentences(self.recording(), "одно длинное без точек", worker.SR))


if __name__ == "__main__":
    unittest.main()
