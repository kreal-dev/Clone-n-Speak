"""File loudness (Q1): the BS.1770-4 meter, the true-peak ceiling, "as is". Checked against ffmpeg when it is there.

Run: python3 -m unittest tests.test_loudness      (needs numpy and scipy)
"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "Sources"))

import cns_loudness  # noqa: E402

SR = 24000


def tone(amplitude, seconds=3.0, freq=997.0, sr=SR):
    return (amplitude * np.sin(2 * np.pi * freq * np.arange(int(sr * seconds)) / sr)).astype(np.float32)


def peaky():
    """Quiet speech-like noise with loud clicks: too little headroom for -16 without a limiter."""
    x = 0.02 * np.random.default_rng(1).standard_normal(SR * 4)
    x[:: SR // 3] = 0.9
    return x.astype(np.float32)


@unittest.skipUnless(np is not None, "needs numpy and scipy")
class Loudness(unittest.TestCase):
    def test_reference_tone(self):
        # BS.1770: a full-scale 997 Hz sine in one channel reads -3.01 LUFS
        self.assertAlmostEqual(cns_loudness.integrated(tone(1.0, sr=48000), 48000), -3.01, delta=0.05)

    def test_silence_is_gated_out(self):
        x = tone(0.1)
        quiet = np.concatenate([x, np.zeros(SR * 6, np.float32)])
        self.assertAlmostEqual(cns_loudness.integrated(quiet, SR), cns_loudness.integrated(x, SR), delta=0.5)

    def test_targets_and_ceiling(self):
        for wav in (tone(0.003), tone(0.99), peaky()):
            for target in cns_loudness.TARGETS:
                y = cns_loudness.normalize(wav, SR, target)
                self.assertEqual(len(y), len(wav))
                self.assertAlmostEqual(cns_loudness.integrated(y, SR), target, delta=1.0)
                self.assertLessEqual(cns_loudness.true_peak(y), -1.0)

    def test_as_is_changes_nothing(self):
        x = peaky()
        for req in ({}, {"params": {}}, {"params": {"loudness": 0}}):
            self.assertIs(cns_loudness.apply(x, SR, req), x)

    def test_edge_takes_get_it_as_the_last_step(self):
        import cns_core
        import cns_fx
        with tempfile.TemporaryDirectory() as tmp:
            src, out = tmp + "/in.wav", tmp + "/out.wav"
            cns_core.write_audio(src, tone(0.01), SR)
            cns_fx.fx_apply({"audio": src, "out": out, "chain": [], "loudness": -23})
            y, sr = cns_core.read_audio(out, mono=True, sr=None)
            self.assertAlmostEqual(cns_loudness.integrated(y, sr), -23, delta=1.0)

    def test_silence_stays_silence(self):
        x = np.zeros(SR, np.float32)
        self.assertTrue((cns_loudness.normalize(x, SR, -16) == 0).all())

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_an_independent_meter_agrees(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = tmp + "/a.wav"
            y = cns_loudness.normalize(peaky(), SR, -16)
            with wave.open(path, "wb") as f:
                f.setnchannels(1)
                f.setsampwidth(2)
                f.setframerate(SR)
                f.writeframes((y * 32767).astype(np.int16).tobytes())
            r = subprocess.run(["ffmpeg", "-nostats", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"],
                               capture_output=True, text=True, timeout=60).stderr
            summary = r[r.rindex("Summary:"):]
            self.assertAlmostEqual(float(re.search(r"I:\s+(-?[\d.]+)", summary).group(1)), -16, delta=1.0)
            self.assertLessEqual(float(re.search(r"Peak:\s+(-?[\d.]+)", summary).group(1)), -1.0)


if __name__ == "__main__":
    unittest.main()
