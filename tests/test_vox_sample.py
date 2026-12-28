"""A voice sample for VoxCPM2 alone (cns_vox "vox_sample"): a long one is cut and the text belongs to what is kept.

Whisper is replaced by a stand-in; the cut is the real worker.trim_sample on real files.
"""
import importlib.util
import os
import pathlib
import sys
import tempfile
import unittest
import wave

try:
    import numpy as np
    import scipy  # noqa: F401
    import mlx_audio  # noqa: F401  (load_mono reads with it)
except ImportError:
    np = None

SOURCES = pathlib.Path(__file__).resolve().parent.parent / "Sources"
sys.path.insert(0, str(SOURCES))
_spec = importlib.util.spec_from_file_location("worker_vox_sample", SOURCES / "worker.py")
worker = importlib.util.module_from_spec(_spec)
_stdout = sys.stdout
_spec.loader.exec_module(worker)
sys.stdout = _stdout

import cns_vox  # noqa: E402


@unittest.skipIf(np is None, "needs numpy, scipy and mlx_audio")
class VoxSample(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.heard = "what is said in the kept part"
        self.asked = []
        saved = (worker.cmd_transcribe, worker._listen, worker.status, cns_vox.W)
        self.addCleanup(lambda: (setattr(worker, "cmd_transcribe", saved[0]), setattr(worker, "_listen", saved[1]),
                                 setattr(worker, "status", saved[2]), setattr(cns_vox, "W", saved[3])))
        cns_vox.W = worker
        worker.status = lambda *a, **k: None
        worker.cmd_transcribe = lambda req: self.asked.append(req) or {"text": self.heard, "language": "en"}
        worker._listen = lambda req, wav, language: (self.heard, "en")

    def sample(self, seconds):
        sr = worker.SR
        t = np.arange(int(sr * 2.5)) / sr
        phrase = np.concatenate([0.3 * np.sin(2 * np.pi * 220 * t), np.zeros(int(sr * 0.5))])
        wav = np.tile(phrase, int(np.ceil(seconds / 3)))[: int(sr * seconds)].astype(np.float32)
        path = os.path.join(self.tmp.name, "reference.wav")
        worker.write_wav(path, wav)
        return path

    def run_cmd(self, seconds, **req):
        req = dict({"audio": self.sample(seconds), "out": os.path.join(self.tmp.name, "cut.wav"), "asr_path": "w",
                    "language": "en", "check_text": True}, **req)
        return cns_vox.COMMANDS["vox_sample"](req)

    def test_long_sample_is_cut_and_transcribed_again(self):
        res = self.run_cmd(180, ref_text="the text of all three minutes")
        with wave.open(res["trimmed"]) as w:
            seconds = w.getnframes() / w.getframerate()
        self.assertTrue(6.0 <= seconds <= 14.0, seconds)
        self.assertEqual(res["text"], self.heard)
        self.assertEqual(self.asked[0]["audio"], res["trimmed"])

    def test_typed_text_of_another_recording_is_reported(self):
        res = self.run_cmd(8, ref_text="completely different words about something else")
        self.assertNotIn("trimmed", res)
        self.assertNotIn("text", res)
        self.assertEqual(res["mismatch"]["heard"], self.heard)

    def test_matching_text_passes(self):
        self.assertNotIn("mismatch", self.run_cmd(8, ref_text=self.heard))


if __name__ == "__main__":
    unittest.main()
