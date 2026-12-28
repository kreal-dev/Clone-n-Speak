"""The models of the catalog behind one adapter (cns_more.py) and the catalog itself (voice-models.json)."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "Sources"))
import worker  # noqa: E402
import cns_more  # noqa: E402
import cns_more_mlx  # noqa: E402
import cns_folder  # noqa: E402


class Speaking(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cns-more-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.ref = os.path.join(self.dir, "reference.wav")
        worker.write_wav(self.ref, np.zeros(2400, dtype=np.float32))

    def synth(self, text, model="told", silent=0, **req):
        calls, left = [], [silent]

        def take(m, mid, phrase, voice, language, kw):
            calls.append((phrase, kw["seed"]))
            left[0] -= 1
            return np.full(24000, 0.0 if left[0] >= 0 else 0.2, dtype=np.float32), 24000
        engine = mock.Mock(ensure=lambda s, low: "m", take=take)
        with mock.patch.object(cns_more, "W", worker), mock.patch.object(cns_more, "_engine", engine), \
                mock.patch.dict(cns_more.TAGS, told={"angry": "<angry>"}), \
                mock.patch.multiple(worker, status=mock.DEFAULT, emit=mock.DEFAULT, report_memory=mock.DEFAULT), \
                mock.patch.object(worker, "sample_print", lambda v: None):
            res = cns_more.cmd_synth(dict({"text": text, "out": os.path.join(self.dir, "o.wav"), "language": "ru", "engine": "more",
                                           "model": {"path": "x", "id": model}, "voice": {"audio": self.ref}, "params": {"seed": 1}}, **req))
        return res, calls

    def test_emotions_by_name_where_the_model_has_them(self):
        res, calls = self.synth("Раз. [злость] Два!")
        self.assertEqual([c[0] for c in calls], ["Раз.", "<angry>Два!"])
        self.assertNotIn("emotionHint", res)
        res, calls = self.synth("[злость] Два!", model="qwen3-tts-base")
        self.assertEqual([c[0] for c in calls], ["Два!"])
        self.assertIn("emotionHint", res)

    def test_a_silent_take_is_said_again_and_three_are_an_error(self):
        _, calls = self.synth("Раз.", silent=2)
        self.assertEqual(len({s for _, s in calls}), 3)
        with self.assertRaises(RuntimeError):
            self.synth("Раз.", silent=3)

    def test_authors_defaults(self):
        voice = {"audio": "a.wav", "ref_text": "т"}
        self.assertEqual(cns_more_mlx.asked("qwen3-tts-base", voice, "ru", {})["lang_code"], "russian")
        self.assertNotIn("speed", cns_more_mlx.asked("zonos3-mini", voice, "uk", {"speed": 1.0}))


class Folder(unittest.TestCase):
    def test_a_folder_of_an_external_disk_is_read_without_the_mac_leftovers(self):
        root = tempfile.mkdtemp(prefix="cns-folder-")
        self.addCleanup(shutil.rmtree, root, True)
        model = os.path.join(root, "disk", "m")
        os.makedirs(os.path.join(model, "part"))
        for name in ("config.json", "part/model.safetensors"):
            with open(os.path.join(model, name), "w") as f:
                f.write(name)
        self.assertEqual(cns_folder.clean(model), model)
        for name in ("._config.json", "part/._model.safetensors", "._part"):
            open(os.path.join(model, name), "w").close()
        seen = cns_folder.clean(model, os.path.join(root, "mirror"))
        self.assertEqual(sorted(os.path.relpath(os.path.join(d, f), seen) for d, _, fs in os.walk(seen) for f in fs),
                         ["config.json", "part/model.safetensors"])
        with open(os.path.join(seen, "part", "model.safetensors")) as f:
            self.assertEqual(f.read(), "part/model.safetensors")
        self.assertTrue(os.path.exists(os.path.join(model, "._part")))


class Catalog(unittest.TestCase):
    def test_every_model_is_described_and_has_an_adapter(self):
        with open(os.path.join(ROOT, "Sources", "voice-models.json"), encoding="utf-8") as f:
            models = json.load(f)["models"]
        self.assertEqual(len({m["id"] for m in models}), len(models))
        for m in models:
            self.assertTrue(m["languages"] and m["strong"] and m["weak"] and m["license"] and (m["mac"] or m["pc"]), m["id"])
            self.assertIn(m["family"], ("omnivoice", "voxcpm2", "more"))
            self.assertEqual("emotion" in m["does"], bool(m["emotion"]), m["id"])
        self.assertLessEqual(set(cns_more.TAGS), {m["id"] for m in models})
        self.assertTrue([m for m in models if "uk" in m["languages"]])

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_the_readme_lists_the_same_models_and_languages(self):
        import subprocess
        done = subprocess.run(["node", os.path.join(ROOT, "tools", "readme_models.mjs"), "--check"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)


if __name__ == "__main__":
    unittest.main()
