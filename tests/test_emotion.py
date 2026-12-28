"""Emotion tags (cns_emotion.py): cut out of the text, planned phrase by phrase, samples made once per voice."""
import json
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
import cns_emotion  # noqa: E402
import cns_pause  # noqa: E402
import cns_subtitles  # noqa: E402
import worker  # noqa: E402


def read_wav(path):
    with wave.open(str(path)) as w:
        return np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768




class Tags(unittest.TestCase):
    def test_russian_and_english_names_and_neutral(self):
        self.assertEqual(cns_emotion.split("А. [злость] Б. [Surprised] В. [neutral] Г."),
                         [(None, "А."), ("angry", "Б."), ("surprised", "В."), (None, "Г.")])
        self.assertEqual(cns_emotion.lookup("Шепот"), "whisper")

    def test_a_tag_inside_a_word_does_not_break_it(self):
        self.assertEqual(cns_emotion.split("Это при[angry]вет всем"), [(None, "Это"), ("angry", "привет всем")])

    def test_unknown_tags_are_not_read_sounds_and_pauses_stay(self):
        self.assertEqual(cns_emotion.strip("Да [bogus] нет [laughter] [B EY1 S] [1]."), "Да нет [laughter] [B EY1 S] [1].")
        self.assertEqual(cns_pause.split("[sad] Раз [пауза 2] [мяу] два"), (0.0, [("Раз", 2.0), ("два", None)]))
        self.assertEqual(cns_pause.strip("[angry] Стой [pause]!"), "Стой!")
        self.assertEqual(set(cns_emotion.SOUNDS), set(worker.NONVERBAL_TAGS))

    def test_two_paragraphs_of_one_emotion_stay_two(self):
        self.assertEqual(cns_emotion.split("[angry] One.\n\n[angry] Two."), [("angry", "One.\n\n Two.")])

    def test_a_text_without_tags_is_not_touched(self):
        for text in ("Привет,  мир !\n\nЕщё [laughter] раз [pause 1].", "[1] см. [B EY1 S]"):
            self.assertIs(cns_emotion.strip(text), text)
            self.assertFalse(cns_emotion.has(text))

    def test_plan_gives_every_phrase_its_emotion_and_keeps_pauses(self):
        segments, gaps, lead, tail, moods = cns_emotion.plan(
            worker.plan_speech, "[pause 1] Раз. [злость] Два! [pause 2] [грусть] Три. [pause]")
        self.assertEqual([s for s, _ in segments], ["Раз.", "Два!", "Три."])
        self.assertEqual(moods, [None, "angry", "sad"])
        self.assertEqual((gaps, lead, tail), ({1: 2.0}, 1.0, 1.0))
        self.assertFalse(segments[0][1])  # an emotion alone is no paragraph
        self.assertEqual(cns_emotion.plan(worker.plan_speech, "Раз. [neutral] Два.", default="scared")[4], ["scared"])

    def test_preparation_and_subtitles_leave_tags_out_of_the_words(self):
        self.assertEqual(worker.map_speech("2 [angry] 3", lambda t: t.replace("2", "два").replace("3", "три")), "два [angry] три")
        heard = [{"word": "Стой", "start": 0.0, "end": 0.5}]
        self.assertEqual([c["text"] for c in cns_subtitles.lay_text("[angry] Стой", heard, 1.0)], ["Стой"])


class Samples(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="cns-emotion-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.ref = os.path.join(self.dir, "reference.wav")
        worker.write_wav(self.ref, np.zeros(2400, dtype=np.float32))
        self.voice = {"audio": self.ref, "ref_text": "a"}
        self.meta({})
        self.takes, self.alike = [], 0.9
        engine = mock.Mock(sample_rate=lambda m: worker.SR)
        engine.take = lambda m, text, *a: self.takes.append(text) or np.ones(worker.SR, dtype=np.float32) * 0.1
        vox = mock.Mock(_engine=engine, instruction=lambda s: s, _max_len=lambda t: 9)
        for patch in (mock.patch.dict(sys.modules, cns_vox=vox),
                      mock.patch.multiple(worker, unload_tts=mock.DEFAULT, vox_unload=mock.DEFAULT, status=mock.DEFAULT),
                      mock.patch.object(worker, "load_mono", read_wav),  # mlx_audio is not there on the build machine
                      mock.patch.object(worker, "sample_print", lambda v: 1), mock.patch.object(worker, "voice_print", lambda x: 1),
                      mock.patch.object(worker, "likeness", lambda a, b: self.alike),
                      mock.patch.object(worker.cns_studio, "studio", lambda x, sr: (x, {}))):
            patch.start()
            self.addCleanup(patch.stop)

    def meta(self, moods):
        with open(os.path.join(self.dir, "meta.plist"), "wb") as f:
            plistlib.dump({"language": "ru", "moods": moods}, f)

    def get(self, *emotions, vox=True):
        req = {"studio": False, **({"vox_model": {"path": "x"}} if vox else {})}
        return cns_emotion.samples(worker, req, self.voice, list(emotions), "", "ru")

    def test_made_once_and_again_after_a_new_recording(self):
        found, lacking = self.get("angry")
        self.assertEqual((os.path.basename(found["angry"]["audio"]), lacking), ("auto-angry.wav", {}))
        self.assertEqual(len(self.takes), len(cns_emotion.SEEDS))
        self.get("angry")
        self.assertEqual(len(self.takes), len(cns_emotion.SEEDS))
        worker.write_wav(self.ref, np.zeros(4800, dtype=np.float32))
        self.get("angry")
        self.assertEqual(len(self.takes), 2 * len(cns_emotion.SEEDS))

    def test_own_recording_comes_first(self):
        os.makedirs(os.path.join(self.dir, "moods"))
        worker.write_wav(os.path.join(self.dir, "moods", "cheerful.wav"), np.zeros(4 * worker.SR, dtype=np.float32))
        self.meta({"cheerful": {"refText": "ха"}})
        found, _ = self.get("happy")
        self.assertEqual((found["happy"]["ref_text"], self.takes), ("ха", []))

    def test_an_own_recording_too_short_to_clone_serves_only_without_a_made_one(self):
        os.makedirs(os.path.join(self.dir, "moods"))
        worker.write_wav(os.path.join(self.dir, "moods", "cheerful.wav"), np.zeros(int(2.5 * worker.SR), dtype=np.float32))
        self.meta({"cheerful": {"refText": "ха"}})
        with mock.patch.object(cns_emotion, "_make", side_effect=RuntimeError("boom")):
            found, lacking = self.get("happy")
        self.assertEqual((found["happy"]["ref_text"], lacking), ("ха", {}))
        found, _ = self.get("happy")
        self.assertEqual(len(self.takes), len(cns_emotion.SEEDS))
        self.assertIn("auto-happy", found["happy"]["audio"])

    def test_the_take_most_like_the_person_is_kept_as_it_was_said(self):
        alike = iter([0.6, 0.55, 0.8, 0.7, 0.4, 0.8])
        seconds = iter([1, 2, 3, 4, 5])
        sys.modules["cns_vox"]._engine.take = lambda *a: np.full(worker.SR * next(seconds), 0.1, dtype=np.float32)
        with mock.patch.object(worker, "likeness", lambda a, b: next(alike)), mock.patch.object(cns_emotion, "_expression", lambda t, p: 0), \
                mock.patch.object(worker.cns_studio, "studio", side_effect=AssertionError("the sound is not altered")):
            found, _ = self.get("angry")
        self.assertEqual(round(len(read_wav(found["angry"]["audio"])) / worker.SR), 3)

    def test_a_sample_of_an_earlier_kind_is_made_anew(self):
        self.get("angry")
        with mock.patch.object(cns_emotion, "MADE", cns_emotion.MADE + 1):
            self.get("angry")
        self.assertEqual(len(self.takes), 2 * len(cns_emotion.SEEDS))

    def test_without_voxcpm2_or_likeness_the_phrase_is_plain(self):
        self.assertEqual(self.get("sad", vox=False), ({}, {"sad": "voxcpm2"}))
        self.alike = 0.45  # under LOW
        self.assertEqual(self.get("sad"), ({}, {"sad": "unlike"}))
        self.assertFalse(os.path.exists(os.path.join(self.dir, "moods", "auto-sad.wav")))
        self.assertEqual(self.get("sad"), ({}, {"sad": "unlike"}))
        self.assertEqual(len(self.takes), len(cns_emotion.SEEDS))


class Request(unittest.TestCase):
    """What the engine is asked for: the same as before without tags, the emotion's sample with them."""

    def synth(self, text, **req):
        calls = []
        out = os.path.join(tempfile.mkdtemp(prefix="cns-emotion-"), "o.wav")
        self.addCleanup(shutil.rmtree, os.path.dirname(out), True)
        tone = (0.1 * np.sin(np.arange(worker.SR) / 9) * np.linspace(1, 0, worker.SR)).astype(np.float32)
        speak = lambda tts, seg, language, prompt, gen, speed, seed, pitch, melody, **kw: calls.append((seg, prompt, speed, pitch, melody)) or tone
        with mock.patch.multiple(worker, ensure_tts=lambda s: "tts", _speak=speak, status=mock.DEFAULT, emit=mock.DEFAULT,
                                 load_prompt=lambda v, t: os.path.basename(v["audio"]), sample_print=lambda v: None,
                                 report_memory=mock.DEFAULT), \
                mock.patch.object(worker.cns_emotion, "samples", lambda W, r, v, asked, *a: ({m: {"audio": m + ".wav"} for m in asked}, {})):
            worker.cmd_synth(dict({"text": text, "out": out, "model": {}, "studio": False,
                                   "voice": {"audio": "reference.wav"}, "params": {"style": {"pitch": 2}}}, **req))
        return calls

    def test_without_tags_the_engine_is_asked_as_before(self):
        fx = worker.resolve_style({"pitch": 2})
        self.assertEqual(self.synth("Раз. Два."), [("Раз. Два.", "reference.wav", 1.0, fx["pitch"], fx["melody"])])

    def test_each_phrase_from_its_emotion_without_the_sliders_on_top(self):
        calls = self.synth("Раз. [злость] Два! [neutral] Три.")
        self.assertEqual([(c[0], c[1], c[3]) for c in calls], [("Раз.", "reference.wav", 2.0), ("Два!", "angry.wav", 0.0),
                                                              ("Три.", "reference.wav", 2.0)])
        self.assertEqual(self.synth("Раз.", emotion="scared")[0][1], "scared.wav")


if __name__ == "__main__":
    unittest.main()
