"""Studio sound (cns_studio): spoiled recordings become studio ones, clean ones stay, clicks leave finished speech,
the user's recording is never lost. No model is loaded."""
import os
import shutil
import sys
import tempfile
import types
import unittest
import wave
from pathlib import Path

try:
    import numpy as np
    from scipy.signal import butter, fftconvolve, sosfilt
except ImportError:  # the app's runtime has them
    np = None

SOURCES = Path(__file__).resolve().parents[1] / "Sources"
sys.path.insert(0, str(SOURCES))
if np is not None:
    import cns_accent  # noqa: E402
    import cns_studio  # noqa: E402

SR = 24000


def read(path):
    with wave.open(str(path), "rb") as f:
        assert f.getframerate() == SR
        return np.frombuffer(f.readframes(f.getnframes()), "<i2").astype(np.float32) / 32768


def write(path, x):
    with wave.open(str(path), "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(SR)
        f.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def level(x):
    x = x * (0.08 / np.sqrt((x ** 2).mean() + 1e-9))
    return (x / max(1, np.abs(x).max() / .95)).astype(np.float32)


def spoiled():
    """The five spoiled recordings of the story, made from the clean Russian narrator."""
    x = level(read(SOURCES / "narrators" / "ru-m.wav"))
    rng = np.random.default_rng(3)
    t = np.arange(len(x)) / SR
    pink = np.cumsum(rng.normal(size=len(x)))
    pink -= np.convolve(pink, np.ones(2400) / 2400, "same")
    pink = pink / pink.std() + rng.normal(size=len(x)) * .6
    pink /= pink.std()
    p = x.std()
    ir = np.concatenate([[1], np.zeros(int(.012 * SR)),
                         rng.normal(size=int(.5 * SR)) * np.exp(-np.arange(int(.5 * SR)) / (.12 * SR)) * .12])
    return x, {"noise 20 dB": x + pink * p * .1, "noise 10 dB": x + pink * p * .316, "echo": fftconvolve(x, ir)[:len(x)],
               "phone": sosfilt(butter(6, [300, 3400], "band", fs=SR, output="sos"), x),
               "hum": x + p * .5 * (np.sin(2 * np.pi * 50 * t) + .5 * np.sin(2 * np.pi * 150 * t))}


@unittest.skipIf(np is None, "needs numpy and scipy")
class Studio(unittest.TestCase):
    def test_spoiled_recordings_become_studio_ones(self):  # brightening is off by default: it is measured here only
        for name, y in spoiled()[1].items():
            with self.subTest(name):
                out, report = cns_studio.studio(level(y), SR, brighten=True)
                clarity, top = cns_studio.tone(out, SR)
                self.assertGreaterEqual(clarity, -12)
                self.assertGreaterEqual(cns_studio.snr(out, SR), 40)
                self.assertLess(top, -5)  # never a hiss
                if name != "phone":  # nothing above 3.4 kHz to bring back
                    self.assertGreaterEqual(top, -14)
                    self.assertTrue(cns_studio.done(report))

    def test_the_tone_of_the_person_stays(self):
        """Brightening made the owner hard to recognize: a muffled recording is cleaned, never recoloured."""
        x = spoiled()[0]
        muffled = sosfilt(butter(1, 1500, "low", fs=SR, output="sos"), x).astype(np.float32)
        for name, y in (("muffled", muffled), ("clean", x)):
            with self.subTest(name):
                out, report = cns_studio.studio(level(y), SR)
                self.assertFalse(report["tone"])
                for a, b in zip(cns_studio.tone(y, SR), cns_studio.tone(out, SR)):
                    self.assertAlmostEqual(a, b, delta=1)
        for name, y in spoiled()[1].items():
            with self.subTest(name):
                out, report = cns_studio.studio(level(y), SR)
                self.assertFalse(report["tone"])
                self.assertGreaterEqual(cns_studio.snr(out, SR), 40)

    def test_the_report_names_only_what_was_done(self):
        recordings = spoiled()[1]
        self.assertTrue(cns_studio.studio(level(recordings["hum"]), SR)[1]["hum"])
        self.assertFalse(cns_studio.studio(level(recordings["noise 20 dB"]), SR)[1]["hum"])
        self.assertTrue(cns_studio.studio(level(recordings["noise 20 dB"]), SR)[1]["noise"])

    def test_a_studio_sample_is_not_brightened_again(self):
        for name, y in spoiled()[1].items():
            with self.subTest(name):
                once = cns_studio.studio(level(y), SR)[0]
                clarity, top = cns_studio.tone(once, SR)
                if clarity >= -11 and top >= -14:
                    twice, report = cns_studio.studio(once, SR)
                    self.assertFalse(report["tone"] or report["noise"] or report["hum"])
                    for a, b in zip((clarity, top), cns_studio.tone(twice, SR)):
                        self.assertAlmostEqual(a, b, delta=.5)

    def test_a_clean_recording_stays(self):
        x = spoiled()[0]
        out, report = cns_studio.studio(x, SR)
        self.assertFalse(report["noise"] or report["hum"] or report["tone"])
        self.assertEqual(len(out), len(x))
        for a, b in zip(cns_studio.tone(x, SR), cns_studio.tone(out, SR)):
            self.assertAlmostEqual(a, b, delta=1)


def tone_burst(seconds, amp, f=220):
    t = np.arange(int(SR * seconds)) / SR
    return (amp * np.sin(2 * np.pi * f * t) * np.hanning(len(t)) ** .2).astype(np.float32)


def quiet(seconds):
    return np.zeros(int(SR * seconds), np.float32)


def peak_db(x, top):
    return 20 * np.log10(np.abs(x).max() / top + 1e-12) if len(x) else -200


@unittest.skipIf(np is None, "needs numpy and scipy")
class Edges(unittest.TestCase):
    def phrase(self):
        return np.concatenate([quiet(.3), tone_burst(.6, .5), quiet(.4), tone_burst(.5, .5), quiet(.3)])

    def test_a_click_before_after_and_between_phrases_is_removed(self):
        x = self.phrase()
        click = tone_burst(.03, .06, 2000)  # −18 dB under the speech
        for name, at in (("before", int(.05 * SR)), ("between", int(1.1 * SR)), ("after", len(x) - int(.08 * SR))):
            with self.subTest(name):
                y = x.copy()
                y[at:at + len(click)] += click
                out = cns_studio.clean_edges(y, SR)
                self.assertLess(peak_db(out[at:at + len(click)], .5), -60)
                np.testing.assert_array_equal(out[int(.3 * SR):int(.9 * SR)], x[int(.3 * SR):int(.9 * SR)])

    def test_a_short_word_and_a_final_plosive_stay(self):
        for name, y in (("short word", np.concatenate([quiet(.2), tone_burst(.1, .4), quiet(.3), tone_burst(.6, .5), quiet(.2)])),
                        ("final stop", np.concatenate([quiet(.2), tone_burst(.6, .5), quiet(.08), tone_burst(.03, .15, 3000), quiet(.2)])),
                        ("breath", np.concatenate([quiet(.2), tone_burst(.35, .03, 900), quiet(.3), tone_burst(.6, .5), quiet(.2)]))):
            with self.subTest(name):
                np.testing.assert_array_equal(cns_studio.clean_edges(y, SR)[int(.02 * SR):-int(.02 * SR)],
                                              y[int(.02 * SR):-int(.02 * SR)])

    def test_the_narrators_pass_unchanged_but_for_their_edges(self):
        for path in sorted((SOURCES / "narrators").glob("*.wav")):
            with self.subTest(path.name):
                x = read(path)
                out = cns_studio.clean_edges(x, SR)
                np.testing.assert_array_equal(out[int(.01 * SR):-int(.02 * SR)], x[int(.01 * SR):-int(.02 * SR)])

    def test_nothing_louder_than_minus_60_before_the_speech_of_a_converted_phrase(self):
        source = read(SOURCES / "narrators" / "ru-m.wav")

        def seedvc(spec, waves, target, **kw):  # the source comes back with a click and its tail at the very start
            out = []
            for w in waves:
                y = w.copy()
                n = int(.3 * SR)
                y[:n] += (.12 * np.exp(-np.arange(n) / (.05 * SR)) * np.random.default_rng(1).standard_normal(n)).astype(np.float32)
                out.append(y)
            return out

        W = types.SimpleNamespace(SR=SR, unload_stt=lambda: None, scale_melody=lambda x, k: x, convert_voices=seedvc, load_mono=lambda p: source, write_wav=write, keep_seedvc=lambda r: False,
                                  polish=lambda x, **kw: x, _LANG="en", T=lambda text, **kw: text)
        take = cns_accent.convert(W, {"native": {}, "voice": {"audio": "x"}}, [source], lambda: None)[0]
        top = np.abs(take).max()
        frames = np.abs(take[:len(take) // 240 * 240]).reshape(-1, 240).max(axis=1)
        speech = int(np.argmax(frames > top * 10 ** (-30 / 20)))
        self.assertLess(peak_db(take[:max(0, speech * 240 - int(.07 * SR))], top), -60)

    def test_the_narrators_click_never_reaches_the_converter(self):
        """A 30 ms click, 0.7 s of silence, then the phrase: Seed-VC made an audible "uh" of the click."""
        speech = read(SOURCES / "narrators" / "ru-m.wav")[:2 * SR]
        rng = np.random.default_rng(2)
        click = (rng.standard_normal(int(.03 * SR)) * np.abs(speech).max() * .15).astype(np.float32)
        seen = []

        def seedvc(spec, waves, target, **kw):
            seen.extend(waves)
            return [w.copy() for w in waves]

        W = types.SimpleNamespace(SR=SR, unload_stt=lambda: None, scale_melody=lambda x, k: x, convert_voices=seedvc, keep_seedvc=lambda r: False,
                                  load_mono=lambda p: speech, write_wav=write, polish=lambda x, **kw: x, _LANG="en", T=lambda t, **kw: t)
        dirty = np.concatenate([quiet(.05), click, quiet(.7), speech])
        cns_accent.convert(W, {"native": {}, "voice": {"audio": "x"}}, [dirty, speech], lambda: None)
        self.assertAlmostEqual(len(seen[0]) / SR, len(seen[1]) / SR, delta=.08)

    def test_a_pause_of_the_reading_stays_silent_after_the_conversion(self):
        speech = read(SOURCES / "narrators" / "ru-m.wav")
        source = np.concatenate([tone_burst(.5, .5), np.zeros(int(.5 * SR), np.float32), tone_burst(.5, .5)]).astype(np.float32)
        noisy = source.copy()
        noisy[int(.7 * SR):int(.8 * SR)] += .1
        out = cns_studio.mute_pauses(noisy, source, SR)
        self.assertLess(np.abs(out[int(.6 * SR):int(.9 * SR)]).max(), 1e-4)
        np.testing.assert_array_equal(out[:int(.5 * SR)], source[:int(.5 * SR)])
        np.testing.assert_array_equal(out[int(1.0 * SR):], source[int(1.0 * SR):])
        self.assertEqual(len(cns_studio.mute_pauses(speech, speech, SR)), len(speech))


class FakeWorker:
    SR = SR

    @staticmethod
    def load_mono(path):
        return read(path)

    @staticmethod
    def write_wav(path, x):
        write(path, x)


@unittest.skipIf(np is None, "needs numpy and scipy")
class Files(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.ref = os.path.join(self.dir, "reference.wav")
        write(self.ref, level(spoiled()[1]["noise 20 dB"]))
        self.raw = Path(self.ref).read_bytes()

    def path(self, name):
        return os.path.join(self.dir, name)

    def test_finished_speech_gets_the_sound_of_a_film_voice(self):
        """The muffled sound of a microphone goes from the finished speech; the length, the level and the pauses stay."""
        x = level(read(SOURCES / "narrators" / "ru-m.wav"))
        dull = sosfilt(butter(1, 900, "low", fs=SR, output="sos"), x).astype(np.float32)
        out, sr = cns_studio.finish(FakeWorker, {"voice": {"audio": "x"}}, dull, SR)
        self.assertEqual((sr, len(out)), (SR, len(dull)))
        before, after = cns_studio.film_curve(dull, SR), cns_studio.film_curve(out, SR)
        for k in (4, 5):  # 1.9 and 3.2 kHz, where words are understood
            self.assertGreater(after[k], before[k] + 4)
            self.assertLess(after[k], cns_studio.FILM[k] + 3)
        self.assertAlmostEqual(20 * np.log10(np.sqrt((out ** 2).mean() / (dull ** 2).mean())), 0, delta=1.5)
        self.assertLessEqual(np.abs(out).max(), .951)

    def test_the_finish_can_be_switched_off_and_leaves_ready_made_voices_alone(self):
        x = level(read(SOURCES / "narrators" / "ru-m.wav"))
        for req in ({"voice": {"audio": "x"}, "studio": False}, {}):
            out, sr = cns_studio.finish(FakeWorker, req, x, SR)
            self.assertIs(out, x)

    def test_the_sound_codec_is_off_unless_asked(self):
        x = np.zeros(SR, np.float32)
        out, sr = cns_studio.upsample(None, {"vox_model": {"path": "x"}}, x, SR)
        self.assertIs(out, x)
        self.assertEqual(sr, SR)

    def test_the_voice_for_another_language_comes_from_the_recording_as_it_was(self):
        """The narrator's reading takes the untouched recording, not its changed copy; a short mood borrows the sample."""
        x = level(read(SOURCES / "narrators" / "ru-m.wav"))[:4 * SR]
        write(self.ref, x * .5)
        write(os.path.join(self.dir, "reference.orig.wav"), x)
        mood = os.path.join(self.dir, "cheerful.wav")
        write(mood, x[:2 * SR])
        got = cns_studio.natural(FakeWorker, {"audio": os.path.join(self.dir, "studio.wav"), "raw_audio": self.ref})
        np.testing.assert_allclose(got, cns_studio.studio(read(os.path.join(self.dir, "reference.orig.wav")), SR)[0], atol=1e-3)
        both = cns_studio.natural(FakeWorker, {"audio": mood, "base_audio": self.ref})
        self.assertGreater(len(both), len(cns_studio.natural(FakeWorker, {"audio": mood})) + 3 * SR)

    def test_what_was_trimmed_by_hand_never_comes_back(self):
        x = level(read(SOURCES / "narrators" / "ru-m.wav"))[:6 * SR]
        write(os.path.join(self.dir, "reference.orig.wav"), x)
        write(self.ref, x[:5 * SR])
        self.assertLess(len(cns_studio.natural(FakeWorker, {"audio": self.ref})), 5.1 * SR)

    def test_a_word_begun_after_the_phrase_is_cut_off_and_a_phrase_stopped_at_full_voice_is_noticed(self):
        rng = np.random.default_rng(2)
        voice, still = (lambda s: rng.normal(0, 0.1, int(SR * s)).astype(np.float32)), (lambda s: np.zeros(int(SR * s), np.float32))
        phrase = np.concatenate([voice(1.5) * np.linspace(1, 0.01, int(SR * 1.5), dtype=np.float32), still(0.3)])
        for stub in (0.08, 0.25):
            out, end = cns_studio.tidy_end(np.concatenate([phrase, voice(stub)]), SR)
            self.assertTrue(1.4 * SR < len(out) <= len(phrase) and end < -40, (stub, len(out) / SR, end))
        for whole in (phrase, np.concatenate([phrase, voice(0.25), still(0.1)]), np.concatenate([phrase, voice(0.6)])):
            self.assertEqual(len(cns_studio.tidy_end(whole, SR)[0]), len(whole))   # an ending, a short last word, a long one
        self.assertGreater(cns_studio.tidy_end(voice(2.0), SR)[1], -18)
        rustle = voice(0.15) * 0.02
        out, _ = cns_studio.tidy_end(np.concatenate([rustle, still(0.1), phrase]), SR)
        self.assertAlmostEqual(len(out) / SR, len(phrase) / SR, 1)
        out, _ = cns_studio.tidy_end(np.concatenate([phrase, rustle, still(0.05)]), SR)
        self.assertLessEqual(len(out), len(phrase))
        quiet_start = np.concatenate([voice(0.15) * 0.3, still(0.1), phrase])   # a soft first word stays
        self.assertEqual(len(cns_studio.tidy_end(quiet_start, SR)[0]), len(quiet_start))

    def test_a_new_sample_is_cleaned_once_and_the_recording_kept(self):
        report = cns_studio.sample(FakeWorker, {}, self.ref)
        self.assertTrue(report["noise"])
        self.assertEqual(Path(self.path("reference.orig.wav")).read_bytes(), self.raw)
        cleaned = Path(self.ref).read_bytes()
        self.assertEqual(cns_studio.sample(FakeWorker, {}, self.ref), report)  # cloned again
        self.assertEqual(Path(self.ref).read_bytes(), cleaned)
        spec = {"audio": self.ref, "prompt": self.path("prompt.npz"), "ref_text": "words"}
        self.assertEqual(cns_studio.voice(FakeWorker, {}, spec), spec)

    def test_a_cut_of_a_long_recording_is_named_after_the_recording(self):
        cut = self.path("prompt.trimmed.wav")
        shutil.copyfile(self.ref, cut)
        cns_studio.sample(FakeWorker, {}, cut, raw=self.ref)
        self.assertEqual(Path(self.ref).read_bytes(), self.raw)
        self.assertEqual(Path(self.path("reference.orig.wav")).read_bytes(), self.raw)
        os.replace(cut, self.ref)  # what the app does with the cut
        spec = {"audio": self.ref}
        self.assertEqual(cns_studio.voice(FakeWorker, {}, spec), spec)

    def test_a_voice_made_earlier_gets_a_copy_beside_its_sample(self):
        spec = {"audio": self.ref, "prompt": self.path("prompt.npz"), "ref_text": "words"}
        out = cns_studio.voice(FakeWorker, {}, spec)
        self.assertEqual(out["audio"], self.path("studio.wav"))
        self.assertEqual(out["prompt"], self.path("studio.npz"))
        self.assertEqual(Path(self.ref).read_bytes(), self.raw)
        self.assertEqual(sorted(os.listdir(self.dir)), ["reference.wav", "studio.json", "studio.wav"])

    def test_a_sample_trimmed_by_hand_is_never_overwritten(self):
        write(self.path("reference.orig.wav"), level(spoiled()[0]))
        self.assertIsNone(cns_studio.sample(FakeWorker, {}, self.ref))
        self.assertEqual(Path(self.ref).read_bytes(), self.raw)

    def test_a_converted_file_of_another_rate_loses_the_click_too(self):
        x = np.concatenate([quiet(.4), tone_burst(.6, .5), quiet(.3)])
        source = np.repeat(x, 2)  # 48 kHz source, 24 kHz result
        y = x.copy()
        y[:int(.3 * SR)] += .1
        out = cns_studio.mute_like(y, source, SR, 2 * SR)
        self.assertLess(peak_db(out[:int(.3 * SR)], .5), -60)

    def test_switched_off_nothing_happens(self):
        spec = {"audio": self.ref}
        self.assertEqual(cns_studio.voice(FakeWorker, {"studio": False}, spec), spec)
        self.assertIsNone(cns_studio.sample(FakeWorker, {"studio": False}, self.ref))
        self.assertEqual(os.listdir(self.dir), ["reference.wav"])

    def test_a_mood_has_its_own_files(self):
        os.makedirs(self.path("moods"))
        mood = os.path.join(self.dir, "moods", "sad.wav")
        shutil.copyfile(self.ref, mood)
        cns_studio.sample(FakeWorker, {}, mood)
        self.assertEqual(sorted(os.listdir(self.path("moods"))), ["sad.orig.wav", "sad.studio.json", "sad.wav"])


class SpeechAPI(unittest.TestCase):
    """POST /v1/audio/speech takes the language and the mood, as /v1/synthesize does."""

    def ask(self, **extra):
        import cns_api
        return cns_api.speech_request(dict({"input": "Hello", "voice": "v1"}, **extra), [{"id": "v1", "name": "Me"}], cns_api.Limits())

    def test_language_and_mood_reach_the_app(self):
        params, problem = self.ask(language="en", mood="cheerful")
        self.assertIsNone(problem)
        self.assertEqual((params["language"], params["mood"]), ("en", "cheerful"))
        self.assertNotIn("mood", self.ask()[0])

    def test_a_bad_value_is_refused(self):
        self.assertIsNone(self.ask(mood="Very Happy!")[0])


if __name__ == "__main__":
    unittest.main()
