"""VoxCPM2 on the Mac: what cns_vox asks of the engine, the LoRA layers of cns_vox_mlx and the training helpers.

The model itself is not loaded: a stand-in engine records what it is asked to speak, and the LoRA code runs on a model
of a few 4x4 layers.

Run: python3 -m unittest discover -s tests      (needs numpy and scipy; the LoRA tests also need mlx — skipped without)
"""
import contextlib
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None
try:
    import mlx.core as mx
    import mlx.nn as nn
except ImportError:
    mx = None

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCES = ROOT / "Sources"
sys.path.insert(0, str(SOURCES))
_spec = importlib.util.spec_from_file_location("worker_vox", SOURCES / "worker.py")
worker = importlib.util.module_from_spec(_spec)
_stdout = sys.stdout
_spec.loader.exec_module(worker)  # the worker redirects stdout to stderr on import
sys.stdout = _stdout

import cns_subtitles  # noqa: E402
import cns_vox  # noqa: E402

SR = 48000


class Engine:
    """Speaks half a second of a tone and remembers what it was asked."""

    def __init__(self):
        self.takes, self.prompts = [], []

    def ensure(self, spec, low_memory):
        return "model"

    def unload(self):
        pass

    def sample_rate(self, model):
        return SR

    def prompt(self, model, audio, text):
        self.prompts.append({"audio": audio, "text": text, "exists": os.path.isfile(audio)})
        return "who-%d" % len(self.prompts)

    def take(self, model, text, who, kw, live):
        self.takes.append({"text": text, "who": who, "kw": dict(kw), "live": live})
        return (0.3 * np.sin(2 * np.pi * 220 * np.arange(SR // 2) / SR)).astype(np.float32)


@unittest.skipUnless(np is not None, "needs numpy and scipy")
class Speaking(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="cns-vox-test-")
        self.engine = Engine()
        self.events = []
        self._emit, self._status, self._memory = worker.emit, worker.status, worker.report_memory
        worker.emit = lambda kind, **kw: self.events.append((kind, kw))
        worker.status = lambda *a, **kw: None
        worker.report_memory = lambda: None   # it asks mlx, which the build machines do not have
        cns_vox.bind(worker, self.engine)
        self.sample = os.path.join(self.home, "reference.wav")
        worker.write_wav(self.sample, (0.3 * np.sin(2 * np.pi * 180 * np.arange(SR) / SR)).astype(np.float32), SR)

    def tearDown(self):
        worker.emit, worker.status, worker.report_memory = self._emit, self._status, self._memory
        shutil.rmtree(self.home, ignore_errors=True)

    def speak(self, text, voice=None, params=None, language=None, **vox):
        req = {"text": text, "out": os.path.join(self.home, "out.wav"), "vox": vox, "language": language,
               "params": dict({"likeness": False, "seed": 100}, **(params or {}))}
        if voice:
            req["voice"] = voice
        return cns_vox.cmd_synth(req)

    def voice(self, ref_text="What the sample says."):
        return {"audio": self.sample, "ref_text": ref_text}

    def test_a_voice_cannot_be_invented_from_nothing(self):
        with self.assertRaises(ValueError):
            self.speak("Hello there.")
        with self.assertRaises(ValueError):
            self.speak("   ", instruction="a warm voice")
        self.assertEqual(self.engine.takes, [])

    def test_a_voice_without_its_sample_or_text_is_refused(self):
        with self.assertRaises(RuntimeError):
            self.speak("Hello.", voice={"audio": os.path.join(self.home, "gone.wav"), "ref_text": "x"}, mode="clone")
        with self.assertRaises(RuntimeError):  # the exact copy continues the transcript, so it needs one
            self.speak("Hello.", voice=self.voice(ref_text=""), mode="ultimate")
        self.assertEqual(self.engine.takes, [])

    def test_a_designed_voice_stays_one_person_through_the_text(self):
        r = self.speak("The first paragraph.\n\nThe second paragraph.", instruction="a calm older woman")
        first, second = self.engine.takes
        self.assertEqual(first["text"], "(%s)The first paragraph." % cns_vox.describe("a calm older woman", None))
        self.assertIsNone(first["who"])
        self.assertEqual(len(self.engine.prompts), 1)  # the first phrase became the sample for the rest
        self.assertTrue(self.engine.prompts[0]["exists"])
        self.assertIsNone(self.engine.prompts[0]["text"])
        self.assertFalse(os.path.exists(self.engine.prompts[0]["audio"]))  # and is removed afterwards
        self.assertEqual(second["who"], "who-1")
        self.assertEqual((r["mode"], r["instruction"], r["engine"], r["sample_rate"]), ("design", "a calm older woman", "voxcpm2", SR))
        self.assertEqual([x["text"] for x in r["lines"]], ["The first paragraph.", "The second paragraph."])
        self.assertLess(r["lines"][0]["end"], r["lines"][1]["start"])  # a pause between paragraphs
        self.assertTrue(os.path.isfile(r["path"]))
        self.assertAlmostEqual(r["seconds"], r["lines"][1]["end"] + 0.1, delta=0.05)

    def test_one_designed_phrase_needs_no_sample(self):
        self.speak("Only one phrase.", instruction="a cheerful girl")
        self.assertEqual(self.engine.prompts, [])

    def test_a_cloned_voice_follows_the_instruction_and_the_mood(self):
        r = self.speak("Come closer.", voice=self.voice(), mode="clone", instruction="whispering (slowly)", mood="calm")
        how = "whispering slowly, " + cns_vox.MOODS["calm"]
        self.assertEqual(self.engine.takes[0]["text"], "(%s)Come closer." % how)
        self.assertEqual(self.engine.takes[0]["who"], "who-1")
        self.assertEqual(self.engine.prompts[0]["text"], None)  # the transcript is for the exact copy only
        self.assertEqual((r["mode"], r["instruction"]), ("clone", how))

    def test_a_cloned_voice_speaks_plainly_without_an_instruction(self):
        r = self.speak("Come closer.", voice=self.voice(), mode="clone")
        self.assertEqual(self.engine.takes[0]["text"], "Come closer.")
        self.assertEqual(r["instruction"], "")

    def test_the_exact_copy_continues_the_sample_and_takes_no_instruction(self):
        r = self.speak("Come closer.", voice=self.voice(), mode="ultimate", instruction="whispering", mood="sad")
        self.assertEqual(self.engine.prompts[0]["text"], "What the sample says.")
        self.assertEqual(self.engine.takes[0]["text"], "Come closer.")
        self.assertEqual((r["mode"], r["instruction"]), ("ultimate", ""))

    def test_marks_of_the_other_engine_are_not_read_aloud(self):
        self.speak("He la" + worker.STRESS + "ughed [laughter] and left.", voice=self.voice(), mode="clone")
        spoken = self.engine.takes[0]["text"]
        self.assertNotIn(worker.STRESS, spoken)
        self.assertNotIn("[", spoken)
        self.assertIn("laughed", spoken)

    def test_numbers_are_spelled_out(self):
        self.speak("I have 3 cats.", voice=self.voice(), mode="clone", language="en")
        self.assertIn("three", self.engine.takes[0]["text"])
        self.speak("I have 3 cats.", voice=self.voice(), mode="clone", language="en", params={"normalize_text": False})
        self.assertIn("3", self.engine.takes[1]["text"])

    def test_every_phrase_gets_its_own_seed_and_a_length_limit(self):
        r = self.speak("One.\n\nTwo.", voice=self.voice(), mode="clone", cfg=2.5, steps=12)
        a, b = (t["kw"] for t in self.engine.takes)
        self.assertEqual((a["seed"], b["seed"], r["seed"]), (100, 201, 100))
        self.assertEqual((a["cfg"], a["steps"], a["retry"]), (2.5, 12, True))
        self.assertTrue(40 < a["max_len"] <= 2000)

    def test_the_retry_of_a_runaway_take_can_be_switched_off(self):
        self.speak("One.", voice=self.voice(), mode="clone", retry=False)
        self.assertIs(self.engine.takes[0]["kw"]["retry"], False)

    def test_playing_while_speaking_is_passed_on(self):
        self.speak("One.", voice=self.voice(), mode="clone", live=True)
        self.speak("One.", voice=self.voice(), mode="clone")
        self.assertEqual([t["live"] for t in self.engine.takes], [True, False])

    def test_speed_changes_the_length_not_the_request(self):
        slow = self.speak("One.", voice=self.voice(), mode="clone", params={"speed": 0.8})["seconds"]
        fast = self.speak("One.", voice=self.voice(), mode="clone", params={"speed": 1.25})["seconds"]
        self.assertGreater(slow, fast * 1.3)
        self.assertEqual(self.engine.takes[0]["text"], self.engine.takes[1]["text"])

    def test_progress_ends_at_one(self):
        self.speak("One.", voice=self.voice(), mode="clone")
        self.assertEqual([kw["value"] for kind, kw in self.events if kind == "progress"][-1], 1.0)


class SubtitleLines(unittest.TestCase):
    def words(self, text, step=0.3):
        return [{"text": t, "start": i * step, "end": i * step + step * 0.8} for i, t in enumerate(text.split())]

    def test_a_long_sentence_breaks_after_the_comma(self):
        lines = cns_subtitles.group(self.words("The light swept across the water, steady and bright."), max_chars=40)
        self.assertEqual([x["text"] for x in lines], ["The light swept across the water,", "steady and bright."])

    def test_no_line_is_a_single_stray_word(self):
        text = "It checks sixty places on your Mac in under a second and marks every target as safe moderate or careful."
        lines = cns_subtitles.group(self.words(text), max_chars=42)
        self.assertGreater(len(lines), 2)
        for x in lines:
            self.assertLessEqual(len(x["text"]), 42)
            self.assertGreater(len(x["text"].split()), 1)
        self.assertEqual(" ".join(x["text"] for x in lines), text)

    def test_a_pause_ends_the_line(self):
        words = self.words("One two three four")
        for w in words[2:]:
            w["start"] += 1.0
            w["end"] += 1.0
        self.assertEqual([x["text"] for x in cns_subtitles.group(words)], ["One two", "three four"])

    def test_lines_never_overlap(self):
        words = self.words("One two. Three four, five six seven eight nine ten. Eleven.")
        words.insert(0, {"text": "No.", "start": 0.0, "end": 0.05})  # shorter than a line stays on screen, the next one close
        for w in words[1:]:
            w["start"] += 0.1
            w["end"] += 0.1
        lines = cns_subtitles.group(words, max_chars=20)
        self.assertEqual(lines[0]["text"], "No.")
        for a, b in zip(lines, lines[1:]):
            self.assertLessEqual(a["end"], b["start"])

    def test_a_sentence_ends_the_line_without_a_pause(self):
        lines = cns_subtitles.group(self.words("One two. Three four."))
        self.assertEqual([x["text"] for x in lines], ["One two.", "Three four."])

    def test_a_line_stays_no_longer_than_six_seconds(self):
        lines = cns_subtitles.group(self.words("one two three four five six", step=1.5))  # 9 s of speech, 27 letters
        self.assertGreater(len(lines), 1)
        for x in lines:
            self.assertLessEqual(x["end"] - x["start"], 6.0)

    def test_a_short_line_stays_on_screen(self):
        lines = cns_subtitles.group([{"text": "Yes.", "start": 1.0, "end": 1.05}])
        self.assertAlmostEqual(lines[0]["end"], 1.3)

    def test_two_words_too_long_for_a_line_are_parted_and_one_is_left_whole(self):
        two = cns_subtitles.group(self.words("extraordinarily uncharacteristically"), max_chars=20)
        self.assertEqual([x["text"] for x in two], ["extraordinarily", "uncharacteristically"])
        one = cns_subtitles.group(self.words("uncharacteristically"), max_chars=10)
        self.assertEqual([x["text"] for x in one], ["uncharacteristically"])


class Pace(unittest.TestCase):
    """The OmniVoice model takes its share of the tempo (worker.model_pace); the rest is a time stretch in cmd_synth."""

    def say(self, speed, pitch=0, energy=0):
        """Seconds of the saved take when the model (a stand-in) reads for 4 s and change_pitch has played it."""
        saved = {}

        def speak(tts, text, language, prompt, gen, speed=1.0, seed=None, pitch=0.0, melody=1.0):
            t = np.arange(int(worker.SR * 4 / worker.model_pace(speed, pitch))) / worker.SR
            return worker.change_pitch((0.1 * np.sin(2 * np.pi * 200 * t)).astype(np.float32), pitch)

        def write(path, wav, sr=worker.SR):
            saved["audio"] = wav
            return len(wav) / sr
        with mock.patch.multiple(worker, _speak=speak, write_wav=write, ensure_tts=lambda spec: None,
                                 report_memory=lambda: None, emit=lambda *a, **k: None):
            worker.cmd_synth({"text": "Hello there.", "out": "unused.wav", "model": {},
                              "params": {"speed": speed, "style": {"pitch": pitch, "energy": energy}}})
        return len(saved["audio"]) / worker.SR - 0.2   # the silence at both ends

    @unittest.skipIf(np is None, "needs numpy and scipy")
    def test_the_take_lasts_as_the_speed_says_whatever_the_pitch(self):
        for speed in (0.5, 0.7, 1.0, 1.4, 2.0):
            for pitch in (-6, 0, 6):
                self.assertAlmostEqual(self.say(speed, pitch), 4 / speed, delta=0.1 * 4 / speed, msg=(speed, pitch))

    @unittest.skipIf(np is None, "needs numpy and scipy")
    def test_no_mood_is_time_stretched(self):
        moods = re.findall(r'@"styleEnergy": @(-?[\d.]+), @"stylePitch": @(-?[\d.]+)', (SOURCES / "OVStore.m").read_text(encoding="utf-8"))
        self.assertEqual(len(moods), 11)
        for energy, pitch in moods:
            stretched = []
            with mock.patch.object(cns_vox, "_change_speed", lambda wav, sr, k: stretched.append(k) or wav):
                self.say(1.0, float(pitch), float(energy))
            self.assertEqual(stretched, [1.0], (energy, pitch))

    @unittest.skipIf(np is None, "needs numpy and scipy")
    def test_neither_engine_asks_the_model_past_its_bounds(self):
        """Run apart: importing worker_torch replaces worker's engines."""
        code = """
import contextlib, sys, types
import numpy as np
sys.modules["torch"] = types.SimpleNamespace(manual_seed=lambda s: None, inference_mode=contextlib.nullcontext, Tensor=type("T", (), {}))
import worker_torch
asked = {}
class Model:
    def generate(self, text, language, **kw):
        asked.update(kw)
        return [np.zeros(2400, dtype=np.float32)]
for speed, pitch, want in ((1.0, 0.0, 1.0), (2.0, 0.0, 1.25), (0.5, 0.0, 0.8), (1.0, -1.0, 2 ** (1 / 12))):
    worker_torch.W._speak(Model(), "Hello.", "en", None, {}, speed, pitch=pitch)
    assert abs(asked["speed"] - want) < 1e-9, (speed, pitch, asked)
"""
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(str(ROOT / p) for p in ("Sources", "desktop/engine")))
        done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])

    @unittest.skipUnless(np is not None and importlib.util.find_spec("mlx_audio"), "needs mlx_audio")
    def test_the_mlx_model_is_given_the_voices_own_length(self):
        class Model:
            def generate(self, text, language, **kw):
                self.kw = kw
                return [type("R", (), {"audio": np.zeros(2400, dtype=np.float32)})]
        tts = Model()
        prompt = {"tokens": np.zeros((100, 8)), "ref_text": "What the sample says."}
        worker._speak(tts, "What the sample says.", "en", prompt, {}, 2.0)
        self.assertAlmostEqual(tts.kw["duration_s"], 4.0 / 1.25, delta=0.1)   # 100 tokens of sample, the same text
        worker._speak(tts, "Hello.", "en", None, {})
        self.assertNotIn("duration_s", tts.kw)


if mx is not None:
    class Attention(nn.Module):
        def __init__(self):
            super().__init__()
            self.q_proj, self.k_proj, self.v_proj, self.o_proj = (nn.Linear(4, 4) for _ in range(4))

    class Feed(nn.Module):
        def __init__(self):
            super().__init__()
            self.fc = nn.Linear(4, 4)

    class Layer(nn.Module):
        def __init__(self):
            super().__init__()
            self.self_attn, self.mlp = Attention(), Feed()

    class Stack(nn.Module):
        def __init__(self, count):
            super().__init__()
            self.layers = [Layer() for _ in range(count)]

    class Estimator(nn.Module):
        def __init__(self):
            super().__init__()
            self.decoder = Stack(1)

    class Decoder(nn.Module):
        def __init__(self):
            super().__init__()
            self.estimator = Estimator()

    class Tiny(nn.Module):
        """The parts of VoxCPM2 a LoRA sits on, at 4x4."""

        def __init__(self):
            super().__init__()
            self.base_lm, self.residual_lm, self.feat_decoder = Stack(2), Stack(1), Decoder()
            self.enc_to_lm_proj = nn.Linear(4, 4)


class Quiet:
    """The worker as cns_vox_mlx sees it in these tests."""
    T = staticmethod(lambda s, **kw: s)


@unittest.skipUnless(mx is not None, "needs mlx (Apple Silicon)")
class LoRA(unittest.TestCase):
    def setUp(self):
        import cns_vox_mlx
        import cns_vox_train
        self.vox, self.train = cns_vox_mlx, cns_vox_train
        self.vox.bind(Quiet)
        self.home = tempfile.mkdtemp(prefix="cns-lora-test-")
        mx.random.seed(7)

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def test_settings_come_from_the_folder_then_from_the_caller(self):
        cfg = self.vox.lora_config()
        self.assertEqual((cfg["r"], cfg["alpha"], cfg["enable_lm"], cfg["enable_dit"], cfg["enable_proj"]), (8, 16, True, True, False))
        with open(os.path.join(self.home, "lora_config.json"), "w", encoding="utf-8") as f:
            json.dump({"lora_config": {"r": 32, "alpha": 64}}, f)
        self.assertEqual(self.vox.lora_config(self.home)["r"], 32)
        self.assertEqual(self.vox.lora_config(self.home, r=4)["r"], 4)
        self.assertEqual(self.vox.lora_config(os.path.join(self.home, "missing"))["r"], 8)  # a folder without the file
        with open(os.path.join(self.home, "lora_config.json"), "w", encoding="utf-8") as f:
            f.write("not json")
        self.assertEqual(self.vox.lora_config(self.home)["r"], 8)

    def test_layers_are_named_as_voxcpm_names_them(self):
        names = [n for _, _, n in self.vox.lora_layers(Tiny(), self.vox.lora_config())]
        self.assertEqual(len(names), (2 + 1 + 1) * 4)  # four attention projections in every layer of the three stacks
        self.assertIn("base_lm.layers.1.self_attn.q_proj", names)
        self.assertIn("residual_lm.layers.0.self_attn.o_proj", names)
        self.assertIn("feat_decoder.estimator.decoder.layers.0.self_attn.v_proj", names)
        with_proj = [n for _, _, n in self.vox.lora_layers(Tiny(), self.vox.lora_config(enable_proj=True, enable_dit=False))]
        self.assertIn("enc_to_lm_proj", with_proj)  # of the four projections only the one this model has
        self.assertNotIn("lm_to_dit_proj", with_proj)
        self.assertFalse([n for n in with_proj if n.startswith("feat_decoder")])
        mlp = [n for _, _, n in self.vox.lora_layers(Tiny(), self.vox.lora_config(target_modules_lm=["fc"], enable_dit=False))]
        self.assertEqual(mlp[0], "base_lm.layers.0.mlp.fc")

    def test_a_new_adapter_changes_nothing_until_it_is_trained(self):
        base = nn.Linear(4, 4)
        x = mx.random.normal((3, 4))
        layer = self.vox.wrap(base, 2, 4)
        self.assertEqual(layer.lora_A.shape, (2, 4))
        self.assertTrue(mx.allclose(layer(x), base(x)).item())
        layer.lora_B = mx.random.normal((4, 2))
        want = base(x) + ((x @ layer.lora_A.T) @ layer.lora_B.T) * (4 / 2)
        self.assertTrue(mx.allclose(layer(x), want, atol=1e-5).item())
        self.assertFalse(mx.allclose(layer(x), base(x), atol=1e-3).item())

    def test_an_adapter_sits_on_a_quantized_layer(self):
        base = nn.QuantizedLinear.from_linear(nn.Linear(64, 4), group_size=64, bits=4)
        layer = self.vox.wrap(base, 2, 4)
        self.assertEqual((layer.lora_A.shape, layer.lora_B.shape), ((2, 64), (4, 2)))  # the true width, not the packed one
        x = mx.random.normal((1, 64))
        self.assertTrue(mx.allclose(layer(x), base(x)).item())

    def trained(self):
        model = Tiny()
        cfg = self.vox.lora_config(r=2, alpha=4)
        for parent, attr, _ in self.vox.lora_layers(model, cfg):
            layer = self.vox.wrap(getattr(parent, attr), cfg["r"], cfg["alpha"])
            layer.lora_B = mx.random.normal((4, 2)) * 0.5
            setattr(parent, attr, layer)
        return model, cfg

    def test_a_saved_adapter_speaks_the_same_when_loaded_again(self):
        import mlx.optimizers as optim
        model, cfg = self.trained()
        folder = self.train.save(model, cfg, self.home, 12, optim.Adam(learning_rate=1e-4))
        self.assertEqual(os.path.basename(folder), "step-00012")
        self.assertEqual(sorted(os.listdir(folder)), ["lora_config.json", "lora_weights.safetensors"])
        self.assertTrue(os.path.isfile(os.path.join(self.home, "optimizer.safetensors")))  # what a stopped run goes on from
        self.assertFalse([f for f in os.listdir(self.home) if ".part" in f])
        with open(os.path.join(folder, "lora_config.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["lora_config"]["r"], 2)

        fresh = Tiny()
        plain, taught = fresh.base_lm.layers[1].self_attn.q_proj, model.base_lm.layers[1].self_attn.q_proj
        plain.weight, plain.bias = taught.base.weight, taught.base.bias
        self.vox.apply_lora(fresh, folder)
        loaded = fresh.base_lm.layers[1].self_attn.q_proj
        x = mx.random.normal((3, 4))
        self.assertTrue(mx.allclose(loaded(x).astype(mx.float32), taught(x), atol=0.05).item())  # kept as bfloat16
        self.assertFalse(mx.allclose(loaded(x).astype(mx.float32), plain(x), atol=0.05).item())

    def test_an_adapter_of_another_model_is_refused(self):
        os.makedirs(os.path.join(self.home, "other"))
        mx.save_safetensors(os.path.join(self.home, "other", "lora_weights.safetensors"), {"encoder.block.0.lora_A": mx.zeros((2, 4))})
        with self.assertRaises(RuntimeError):
            self.vox.apply_lora(Tiny(), os.path.join(self.home, "other"))

    def run_training(self, **req):
        """The whole train_lora command on the tiny model: only what needs the real VoxCPM2 is replaced."""
        said = []
        self.notes = []

        class Host:
            T = staticmethod(lambda s, **kw: s.format(**kw) if kw else s)
            status = staticmethod(said.append)
            emit = staticmethod(lambda kind, **kw: kind == "note" and self.notes.append(kw["msg"]))
            unload_tts = unload_stt = vox_unload = _free = staticmethod(lambda: None)

        def load(path):
            model = Tiny()
            model.audio_vae = nn.Linear(1, 1)
            return model

        def loss(model, x, rnd):
            diff = model.base_lm.layers[0].self_attn.q_proj(mx.ones((1, 4))).square().mean()
            return diff, diff * 0

        manifest = os.path.join(self.home, "train.jsonl")
        with open(manifest, "w", encoding="utf-8") as f:
            f.write(json.dumps({"audio": "a.wav", "text": "A phrase."}) + "\n")
        stubs = [(self.vox, "load", load), (self.vox, "prompt", lambda *a: {"ref": None}), (self.train, "loss", loss),
                 (self.train, "pack", lambda *a: {"feats": mx.zeros((1, 1))}), (self.train, "noise", lambda *a: None),
                 (self.train, "lean", lambda model: None)]
        with contextlib.ExitStack() as undo:
            for where, name, stub in stubs:
                undo.callback(setattr, where, name, getattr(where, name))
                setattr(where, name, stub)
            undo.callback(setattr, self.train, "W", self.train.W)
            self.train.W = Host
            result = self.train.cmd_train_lora(dict({"model": "m", "manifest": manifest, "out_dir": self.home, "rank": 2,
                                                     "steps": 2, "save_every": 2}, **req))
        return result, said

    def test_training_goes_on_after_its_last_checkpoint_was_deleted(self):
        self.run_training(steps=4)
        shutil.rmtree(os.path.join(self.home, "step-00004"))  # as on the Models page or in the Finder
        result, said = self.run_training(resume=True)
        self.assertEqual((result["step"], os.path.basename(result["lora"])), (4, "step-00004"))  # 2 kept + 2 more
        self.assertIn("The last saved step is gone: continuing from step 2.", said)
        self.assertEqual(self.notes, ["The last saved step is gone: continuing from step 2."])  # the page keeps it
        result, said = self.run_training(resume=True)  # with every step in place nothing is said
        self.assertEqual(result["step"], 6)
        self.assertFalse([s for s in said if "gone" in s])
        self.assertEqual(self.notes, [])

    def test_with_no_saved_step_left_it_offers_to_start_again(self):
        self.run_training()
        shutil.rmtree(os.path.join(self.home, "step-00002"))
        with self.assertRaisesRegex(RuntimeError, "start the training again"):
            self.run_training(resume=True)
        self.assertEqual(self.run_training()[0]["step"], 2)  # the name is free: a new run writes over the old state

    def test_the_learning_rate_warms_up_then_fades(self):
        lr = [self.train.lr_at(s, 100, 10, 1e-4) for s in range(100)]
        self.assertAlmostEqual(lr[0], 1e-5)
        self.assertAlmostEqual(lr[9], 1e-4)
        self.assertAlmostEqual(max(lr), 1e-4)
        self.assertTrue(all(a >= b for a, b in zip(lr[10:], lr[11:])))
        self.assertLess(lr[-1], 1e-6)
        self.assertGreater(self.train.lr_at(5, 5, 10, 1e-4), 0)  # a run shorter than its warm-up


if __name__ == "__main__":
    unittest.main()
