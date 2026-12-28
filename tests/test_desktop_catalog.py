"""The catalog of speech models of the Windows / Linux app: the shared data, several folders, what is offered for a language.

No downloads, no torch. Run: python -m unittest tests.test_desktop_catalog
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
for p in (ROOT / "Sources", ROOT / "desktop" / "engine", ROOT / "desktop" / "app"):
    sys.path.insert(0, str(p))

import models as M  # noqa: E402
import store  # noqa: E402

DATA = json.loads((ROOT / "Sources" / "voice-models.json").read_text(encoding="utf-8"))["models"]
MORE = {"id": "tiny", "family": "more", "title": "Tiny", "pc": {"repo": "org/tiny", "gb": 1}, "languages": ["en"], "needs": ["org/codec"]}


def put(folder, repo, *names):
    """A repository in a Hugging Face cache."""
    snap = os.path.join(folder, "models--" + repo.replace("/", "--"), "snapshots", "a1")
    os.makedirs(snap)
    for n in names or ("config.json", "model.safetensors", "tokenizer.json"):
        with open(os.path.join(snap, n), "w") as f:
            f.write("{}")
    return snap


class Catalog(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp(prefix="cns-catalog-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        env = mock.patch.dict(os.environ, {"CNS_HOME": os.path.join(self.dir, "home"), "HF_HUB_CACHE": os.path.join(self.dir, "hub")})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("AI_HOME", None)
        catalog = mock.patch.object(M, "CATALOG", M.with_voice_models(M.CATALOG, [MORE]))
        catalog.start()
        self.addCleanup(catalog.stop)
        self.settings = store.Settings()
        self.models = M.Models(self.settings)

    def item(self, repo):
        return next(m for m in self.models.all() if m["id"] == repo)

    def test_shared_data(self):
        by = {c["id"]: c for c in M.with_voice_models(M.CATALOG[:4], DATA)}
        self.assertIn("uk", by["k2-fsa/OmniVoice"]["languages"])
        self.assertEqual((by["openbmb/VoxCPM2"]["checked"], by["k2-fsa/OmniVoice"]["checked"]), (False, True))
        self.assertEqual(by["openbmb/VoxCPM2"]["local"], ["VoxCPM2"])
        self.assertEqual({c.get("key") for c in by.values()} & {v["id"] for v in DATA if not v["pc"]}, set())

    def test_a_model_in_a_second_folder(self):
        other = os.path.join(self.dir, "disk")
        snap = put(other, "k2-fsa/OmniVoice")
        self.assertIsNone(self.item("k2-fsa/OmniVoice")["path"])
        self.settings.update({"modelFolders": [other]})
        m = self.item("k2-fsa/OmniVoice")
        self.assertEqual((m["path"], m["inCache"]), (snap, True))
        self.assertEqual(self.models.cache_folder(m["id"]), os.path.join(other, "models--k2-fsa--OmniVoice"))

    def test_a_disconnected_folder_is_offline_not_an_error(self):
        other = os.path.join(self.dir, "disk")
        put(other, "k2-fsa/OmniVoice")
        self.settings.update({"modelFolders": [other]})
        self.item("k2-fsa/OmniVoice")
        os.rename(other, other + ".away")
        m = self.item("k2-fsa/OmniVoice")
        self.assertEqual((m["path"], m["offline"]), (None, other))
        self.assertNotIn("offline", self.item("openbmb/VoxCPM2"))
        with self.assertRaises(ValueError):
            self.models.target("k2-fsa/OmniVoice", other)

    def test_download_into_another_folder_with_what_it_needs(self):
        other = os.path.join(self.dir, "disk")
        os.makedirs(other)
        asked = []

        def fetch(repo, cache, job, index=0, count=1):
            asked.append((repo, cache))
            return put(cache, repo, "weights.pt")
        with mock.patch.object(self.models, "fetch", fetch):
            self.assertEqual(self.models.download("org/tiny", None, other)["kind"], "more")
        self.assertEqual(asked, [("org/tiny", other), ("org/codec", other)])
        self.assertEqual(self.settings["modelFolders"], [other])
        self.assertTrue(self.item("org/tiny")["path"])
        self.assertEqual(self.models.chosen("more")["key"], "tiny")

    def test_the_request_of_a_more_model(self):
        import actions
        put(os.path.join(self.dir, "hub"), "org/tiny", "weights.pt")
        snap = put(os.path.join(self.dir, "hub"), "org/codec", "weights.pt")
        app = actions.Actions.__new__(actions.Actions)
        app.settings, app.models = self.settings, self.models
        app.runtime = mock.Mock(ready=lambda: True)
        app.emit = lambda *a: None
        app.engine = mock.Mock(busy=False)
        app.api = mock.Mock()
        self.settings.update({"moreEmotion": 3, "speed": 1.2})
        self.settings.update({"moreModel": "tiny"})
        req = app.synth_request("Hello", None, "en", "more")
        self.assertEqual(req, {"cmd": "synth", "engine": "more", "model": {"path": req["model"]["path"], "id": "tiny"}, "text": "Hello",
                               "language": "en", "params": {"speed": 1.2}, "more": {"emotion": 1.0}})
        self.assertNotEqual(req["model"]["path"], snap)

    def test_offer_for_a_language(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        js = (ROOT / "desktop" / "ui" / "pages" / "synth.js").read_text(encoding="utf-8")
        core = (ROOT / "desktop" / "ui" / "core.js").read_text(encoding="utf-8")
        fits = core[core.index("export const fits"):].split("\n")[0]
        code = (fits + "\n" + js[js.index("export function modelsFor"):js.index("/** What the line under the voice says")]).replace("export ", "")
        items = [dict(c, path=None) for c in M.with_voice_models(M.CATALOG[:4], [dict(v, pc=v["pc"] or v["mac"]) for v in DATA])]
        code += """
const items = %s, keys = l => l && l.map(m => m.key), have = id => items.map(m => m.key === id ? { ...m, path: '/p' } : m);
const offer = (i, lang, engine) => keys(modelOffer(i, lang, { engine, ram: 8 }));
console.log(JSON.stringify([keys(modelsFor(items, 'uk', 8)), keys(modelsFor(items, 'ru', 8)), keys(modelsFor(have('zonos3-mini'), 'uk', 8)),
  offer(have('omnivoice'), 'uk', 'omnivoice'), offer(have('omnivoice'), 'uk', 'voxcpm2'), offer(items, '', 'omnivoice'), offer(items, 'uk', 'edge')]));""" % json.dumps(items)
        got = json.loads(subprocess.run([node, "-e", code], capture_output=True, text=True, check=True).stdout)
        uk, ru, mine, fine, switch, empty, edge = got
        without = {v["id"] for v in DATA if "uk" not in v["languages"]}
        self.assertFalse(set(uk) & without)
        self.assertEqual(uk, ["omnivoice", "zonos3-mini"])
        # checked first; then enough memory, free for any use, the order of the catalog
        self.assertEqual(ru, ["qwen3-tts-base", "omnivoice", "zonos3-mini", "voxcpm2"])
        self.assertEqual(mine[0], "zonos3-mini")
        self.assertEqual((fine, switch[0], empty, edge), (None, "omnivoice", None, None))


if __name__ == "__main__":
    unittest.main()
