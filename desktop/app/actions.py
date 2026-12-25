"""Everything the interface can ask for. Each public method of Actions named op_<group>_<what> answers
POST /api/call {"op": "<group>.<what>", ...}; what takes long becomes a task (jobs.py) and answers with its id."""
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

import jobs as J
import models as M
import runtime
from store import (DEFAULTS, ENGINE, MOODS, ROOT, SOURCES, WINDOWS, History, Settings, Voices, folder, outputs, read_json, size_of, support,
                   trash, wav_seconds, write_json)

for _p in (SOURCES, ENGINE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import cns_core as core  # noqa: E402
import media  # noqa: E402

core._read_other = media.read_any
os.environ.setdefault("CNS_BIN_DIR", folder("bin"))

import cns_analyze  # noqa: E402
import cns_batch  # noqa: E402
import cns_check  # noqa: E402
import cns_dfn  # noqa: E402
import cns_formant  # noqa: E402
import cns_fx  # noqa: E402
import cns_presets  # noqa: E402
import cns_separate  # noqa: E402

media.patch_dfn(cns_dfn)
with open(os.path.join(SOURCES, "Info.plist"), "rb") as _f:
    VERSION = plistlib.load(_f)["CFBundleShortVersionString"]  # one version for every system
AUDIO = (".wav", ".mp3", ".m4a", ".flac", ".ogg", ".aac", ".opus", ".wma", ".aif", ".aiff", ".mp4", ".mov", ".mkv", ".webm", ".avi")
from studio import Realtime, Studio  # noqa: E402  (needs Sources and desktop/engine on the path)

_here = threading.local()  # the task whose thread is running: the cns_* modules report progress to it


def _emit(event, **data):
    j = getattr(_here, "job", None)
    if j:
        j.check()
        if event == "progress":
            j.progress(data.get("value", 0))


def _say(msg):
    j = getattr(_here, "job", None)
    if j:
        j.check()
        j.say(msg)


core.bind(emit=_emit, status=_say, free=lambda: None)


def local(fn):
    """A task that runs in this process: the tools need numpy only, so speech and tools do not wait for each other."""
    def run(job):
        _here.job = job
        try:
            return fn(job)
        finally:
            _here.job = None
    return run


class Actions(Studio):
    def __init__(self, emit):
        self.emit = emit
        self.settings = Settings()
        self.voices, self.history, self.models = Voices(), History(self.settings), M.Models(self.settings)
        self.logs = []
        self.engine = J.Engine(self.settings, self.settings.ui_language, lambda: self.emit("engine", self.engine_state()), self.log)
        self.jobs = J.Jobs(emit)
        self.recorder = None
        self.window = self.report = self.on_report = None
        self.runtime, self.realtime = runtime.Runtime(self), Realtime(self)
        self.tmp = folder("tmp")
        for f in os.listdir(self.tmp):  # files of the last run: uploads, tool results nobody saved
            p = os.path.join(self.tmp, f)
            shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
        from bridge import Bridge
        from localapi import LocalApi
        from plugins import Plugins
        self.plugins, self.bridge = Plugins(self), Bridge(self)
        self.api = LocalApi(self)
        threading.Thread(target=self._warm, daemon=True).start()

    @staticmethod
    def _warm():
        """scipy takes a couple of seconds to import: better now than on the first sample check."""
        import scipy.io.wavfile  # noqa: F401
        import scipy.signal  # noqa: F401

    def call(self, op, args):
        fn = getattr(self, "op_" + str(op).replace(".", "_"), None)
        if fn is None:
            raise ValueError("Unknown action: %s" % op)
        return fn(**args)

    def log(self, line):
        if line:
            self.logs.append(time.strftime("%H:%M:%S ") + line)
            del self.logs[:-1500]

    # ------------------------------------------------------------ state
    def engine_state(self):
        e = self.engine
        return {"running": e.proc is not None, "busy": e.busy, "loaded": e.loaded, "memory": e.memory}

    def op_state(self):
        import platform
        return {"version": VERSION, "settings": self.settings.data, "defaults": DEFAULTS, "language": self.settings.ui_language(),
                "voices": self.voices.all(), "models": self.op_models_list(), "history": self.history.all(), "jobs": self.jobs.view(),
                "engine": self.engine_state(), "presets": self.op_presets_list(), "effects": cns_fx.fx_catalog()["effects"],
                "themes": read_json(os.path.join(ROOT, "Resources", "themes.json"), {})["palettes"],
                "moods": {k: dict(zip(("Intonation", "Energy", "Pitch", "Tone", "Pauses"), v)) for k, v in MOODS.items()},
                "ffmpeg": bool(media.ffmpeg()), "windows": WINDOWS, "system": platform.system(), "native": self.window is not None,
                "api": self.api.view(), "outputs": outputs(self.settings), "support": support(), "voxLanguages": self._vox_languages(),
                "engines": self.op_engines_list(), "rvc": self.op_rvc_list(), "realtime": self.realtime.view(), "plugins": self.plugins.view(),
                "pluginSandbox": self.plugins.sandbox(), "bridge": self.bridge.view(), "runtime": self.runtime.view()}

    @staticmethod
    def _vox_languages():
        import vox_engine
        return list(vox_engine.LANGUAGES)

    def op_hardware(self):
        """Graphics card and memory, asked from the driver: the engine itself may not be running."""
        out = {"gpu": None}
        try:
            p = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, timeout=8, **J.NO_WINDOW)
            name, total, free = [x.strip() for x in p.stdout.strip().splitlines()[0].split(",")]
            out.update(gpu=name, vram_total=round(int(total) / 1024, 1), vram_free=round(int(free) / 1024, 1))
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            pass
        try:
            import psutil
            m = psutil.virtual_memory()
            out.update(ram_total=round(m.total / 2 ** 30, 1), ram_free=round(m.available / 2 ** 30, 1))
        except ImportError:
            pass
        return out

    def op_settings_set(self, values):
        old = dict(self.settings.data)
        if values.get("hfEndpoint") and not values["hfEndpoint"].startswith("https://"):
            raise ValueError("The mirror address must start with https://")
        self.settings.update(values)
        changed = {k for k in values if old.get(k) != self.settings.data.get(k)}
        if changed & {"device", "hfCacheDir", "offline", "uiLanguage"} and not self.engine.busy:
            self.engine.kill()  # it reads these when it starts
        if changed & {"apiEnabled", "apiPort"}:
            self.api.apply()
        self.emit("settings", self.settings.data)
        if changed & {"hfCacheDir", "ttsModel", "voxModel", "asrModel", "lora", "voxLora"}:
            self.emit("models", self.op_models_list())
        if "outputsDir" in changed:
            self.emit("history", self.history.all())
        return self.settings.data

    def op_settings_mood(self, mood):
        self.settings.apply_mood(mood)
        self.emit("settings", self.settings.data)

    def op_window_show(self):
        if self.window is not None:
            self.window.restore()
            self.window.show()

    def op_selftest_report(self, **report):
        if self.on_report:
            self.report = report
            self.on_report()

    def op_log(self):
        return self.logs[-600:]

    # ------------------------------------------------------------ dialogs and files
    def op_dialog_open(self, types=None, multiple=False, directory=False):
        """The system's file window; None in the browser, where the page uses its own."""
        if self.window is None:
            return None
        import webview
        kind = webview.FOLDER_DIALOG if directory else webview.OPEN_DIALOG
        kw = {} if directory or not types else {"file_types": ("Files (%s)" % ";".join("*" + t for t in types), "All files (*.*)")}
        got = self.window.create_file_dialog(kind, allow_multiple=multiple, **kw)
        return list(got) if got else []

    def op_dialog_save(self, path, name=None):
        """Copies a file of the app where the user wants it."""
        path = self.own_file(path)
        if self.window is None:
            return None
        import webview
        got = self.window.create_file_dialog(webview.SAVE_DIALOG, save_filename=name or os.path.basename(path))
        if not got:
            return ""
        dst = got if isinstance(got, str) else got[0]
        ext, want = os.path.splitext(path)[1].lower(), os.path.splitext(dst)[1].lower()
        fmt = next((k for k, v in media.FORMATS.items() if v[0] == want), None)
        if want and want != ext and fmt:
            media.export(path, dst, fmt, self.settings["exportQuality"])
        else:
            shutil.copyfile(path, dst if want else dst + ext)
        return dst

    def roots(self):
        return [os.path.realpath(p) for p in (support(), outputs(self.settings))]

    def own_file(self, path):
        p = os.path.realpath(str(path))
        if not any(p == r or p.startswith(r + os.sep) for r in self.roots()) or not os.path.isfile(p):
            raise ValueError("The file is not there any more.")
        return p

    def op_reveal(self, path):
        if not os.path.exists(path):
            raise ValueError("The files are not there any more.")
        path = os.path.abspath(path)
        if WINDOWS:
            subprocess.Popen(["explorer", path] if os.path.isdir(path) else 'explorer /select,"%s"' % path)
        else:
            subprocess.Popen(["xdg-open", path if os.path.isdir(path) else os.path.dirname(path)], env=runtime.clean_env())

    def op_open_url(self, url):
        if not re.match(r"^https://(huggingface\.co|github\.com)/", url):
            raise ValueError("Unknown link")
        import webbrowser
        webbrowser.open(url)

    # ------------------------------------------------------------ voices
    def _voices_changed(self):
        self.emit("voices", self.voices.all())
        self.api.catalog_changed()

    def op_voices_create(self, name):
        vid = self.voices.create(name)
        self._voices_changed()
        return vid

    def op_voices_edit(self, id, name=None, refText=None, language=None, languageAuto=None):
        ch = {k: v for k, v in (("name", name), ("refText", refText), ("language", language), ("languageAuto", languageAuto)) if v is not None}
        if ch.get("language") == "":
            ch["language"] = None
        self.voices.edit(id, **ch)
        self._voices_changed()

    def op_voices_delete(self, id):
        trash(self.voices.path(id))
        self._voices_changed()

    def op_voices_import(self, path):
        if not os.path.isdir(path):
            raise ValueError("Choose a folder with voices.")
        n = self.voices.import_folder(path)
        self._voices_changed()
        return n

    def op_voices_sample(self, id, path):
        """A new recording becomes the voice's sample; the old profile no longer matches it."""
        dst, tmp = self.voices.path(id, "reference.wav"), self.voices.path(id, "new.wav")
        wav, _ = core.read_audio(path, sr=core.SR, max_seconds=5400)
        core.write_audio(tmp, wav, core.SR)
        for f in ("prompt.npz", "reference.orig.wav", "reference.print.npy", "preview.wav"):
            if os.path.exists(self.voices.path(id, f)):
                os.remove(self.voices.path(id, f))
        os.replace(tmp, dst)
        self.voices.forget_adaptations(id)
        self.voices.edit(id, seconds=len(wav) / core.SR, refText="", accented=False, design=None)
        self._voices_changed()

    def op_voices_trim(self, id, start, end):
        ref, orig = self.voices.path(id, "reference.wav"), self.voices.path(id, "reference.orig.wav")
        wav, sr = core.read_audio(ref)
        cut = wav[int(max(0, start) * sr): int(end * sr)]
        if len(cut) < sr:
            raise ValueError("The sample is too short to trim.")
        if not os.path.exists(orig):
            shutil.copyfile(ref, orig)
        core.write_audio(ref, cut, sr)
        self.voices.edit(id, seconds=len(cut) / sr)
        self._voices_changed()

    def op_voices_restore(self, id):
        os.replace(self.voices.path(id, "reference.orig.wav"), self.voices.path(id, "reference.wav"))
        self.voices.edit(id, seconds=wav_seconds(self.voices.path(id, "reference.wav")))
        self._voices_changed()

    def op_voices_forget(self, id):
        self.voices.forget_adaptations(id)
        self._voices_changed()

    def op_voices_check(self, id):
        return cns_check.cmd_sample_check({"audio": self.voices.path(id, "reference.wav")})

    def op_voices_compare(self, id, paths):
        return cns_check.cmd_compare_samples({"audios": [self.voices.path(id, "reference.wav")] + list(paths)})

    def _free_engine(self):
        if not self.runtime.ready():
            raise ValueError("Install the engine on the Setup page first.")
        if self.engine.busy or any(j.lane == "engine" for j in self.jobs.active()):
            raise ValueError("The engine is busy — try again in a moment.")

    def _follow(self, job):
        def on(e):
            k = e["event"]
            if k == "status":
                job.say(e["msg"])
            elif k == "progress":
                job.progress(e["value"])
            elif k == "chunk":
                self.emit("chunk", {"job": job.id, "sr": e["sr"], "pcm": e["pcm"]})
            elif k in ("train", "transcript"):
                job.note(**{k: {a: b for a, b in e.items() if a not in ("event", "id")}})
        return on

    def ask(self, job, req):
        """One engine request inside a task: progress, status and Stop are connected."""
        job.on_stop(self.engine.kill)
        job.check()
        if req.get("low_memory") is None:
            req["low_memory"] = self.low_memory()
        return self.engine.request(req, self._follow(job))

    def low_memory(self):
        """One model at a time: the setting, else on cards under 10 GB."""
        v = self.settings["lowMemory"]
        if v is None:
            if not hasattr(self, "_vram"):
                self._vram = self.op_hardware().get("vram_total") or 0
            v = 0 < self._vram < 10
        return bool(v)

    def op_voices_enhance(self, id, mode="light", strength=18):
        """mode: light | dfn | music."""
        self._free_engine()
        ref, orig = self.voices.path(id, "reference.wav"), self.voices.path(id, "reference.orig.wav")

        def run(job):
            out = self.voices.path(id, "clean.wav")
            res = self.ask(job, {"cmd": "enhance", "audio": ref, "out": out, "mode": mode, "strength_db": strength, "dir": self.sep_dir()})
            if not os.path.exists(orig):
                shutil.copyfile(ref, orig)
            os.replace(out, ref)
            self.voices.edit(id, seconds=wav_seconds(ref))
            self._voices_changed()
            return {"cut": res.get("cut"), "score": res.get("score")}
        return self.jobs.submit("tools", "Improve sample", run).id

    def op_voices_transcribe(self, id, language=None):
        self._free_engine()
        asr = self.need("asr")

        def run(job):
            res = self.ask(job, {"cmd": "transcribe", "audio": self.voices.path(id, "reference.wav"), "language": language or "auto", "asr_path": asr})
            self.voices.edit(id, refText=res["text"], language=res.get("language"))
            self._voices_changed()
            return res
        return self.jobs.submit("tools", "Transcribing…", run).id

    def need(self, kind):
        p = self.models.path(kind)
        if not p:
            raise ValueError({"asr": "Speech recognition model (Whisper) is not installed. Download it on the Models page.",
                              "voxcpm2": "VoxCPM2 is not installed. Download it on the Models page."}.get(
                kind, "The OmniVoice model isn’t downloaded."))
        if not self.runtime.ready():
            raise ValueError("Install the engine on the Setup page first.")
        return p

    def spec(self, engine):
        kind, lora = ("voxcpm2", "voxlora") if engine == "voxcpm2" else ("omnivoice", "lora")
        return {"path": self.need(kind), "lora": self.models.path(lora)}

    def op_voices_clone(self, id, text="", language=None, preview=True):
        v = self.voices.view(id)
        if not v["reference"]:
            raise ValueError("No sample yet.")
        asr, omni = self.models.path("asr"), self.models.path("omnivoice")
        if not text.strip() and not asr:
            raise ValueError("Enter the sample text or download Whisper to transcribe it automatically.")
        return self.jobs.submit("clone", v["name"], lambda job: self.clone(job, id, text, language, preview, asr, omni)).id

    def clone(self, job, vid, text, language, preview, asr, omni):
        ref = self.voices.path(vid, "reference.wav")
        if omni:
            res = self.ask(job, {"cmd": "clone", "audio": ref, "out": self.voices.path(vid, "prompt.npz"), "ref_text": text, "asr_path": asr,
                                 "language": language or "auto", "model": self.spec("omnivoice")})
        else:  # VoxCPM2 alone needs the sample and its text, no profile
            res = {"ref_text": text.strip(), "language": language}
            if not res["ref_text"]:
                got = self.ask(job, {"cmd": "transcribe", "audio": ref, "language": language or "auto", "asr_path": asr})
                res = {"ref_text": got["text"], "language": got.get("language"), "readings": got.get("readings")}
        if res.get("trimmed"):
            orig = self.voices.path(vid, "reference.orig.wav")
            os.replace(ref, orig) if not os.path.exists(orig) else os.remove(ref)
            os.replace(res["trimmed"], ref)
        lang = res.get("language") or language
        changes = {"refText": res["ref_text"], "seconds": wav_seconds(ref), "accented": bool((res.get("accent") or {}).get("accented"))}
        if lang and lang != "auto":
            changes["language"] = lang
        self.voices.edit(vid, **changes)
        self.settings.update({"voiceId": vid})
        self.emit("settings", self.settings.data)
        self._voices_changed()
        out = {k: res.get(k) for k in ("mismatch", "readings", "unknown_words", "accent") if res.get(k)}
        if preview and omni and not res.get("readings"):
            job.say("Speaking a test phrase with the new voice…")
            pre = self.voices.path(vid, "preview.wav")
            phrases = {"ru": "Привет! Теперь я говорю этим голосом.", "uk": "Привіт! Тепер я говорю цим голосом."}
            self.ask(job, {"cmd": "synth", "model": self.spec("omnivoice"), "voice": self.voices.spec(vid), "out": pre, "language": lang,
                           "text": phrases.get(lang, "Hello! This is how I sound now."), "params": {"likeness": False}})
            out["preview"] = pre
        return out

    def op_voices_from_take(self, path, name, text, language=None, design=None):
        """A designed voice (or any take) becomes a voice of its own."""
        path = self.own_file(path)
        vid = self.voices.create(name)
        wav, _ = core.read_audio(path, sr=core.SR)
        core.write_audio(self.voices.path(vid, "reference.wav"), wav, core.SR)
        self.voices.edit(vid, seconds=len(wav) / core.SR, refText=text, design=design or None)
        self._voices_changed()
        self.op_voices_clone(vid, text if len(wav) / core.SR <= 20 else "", language, preview=False)
        return vid

    def op_voices_train(self, id, language, rounds=4, text="", narrator=None):
        """narrator: None = the voice's own takes, "model" = the model's own voice, else a voice id; the last two go through Seed-VC."""
        v = self.voices.view(id)
        spec = self.voices.spec(id)
        req = {"cmd": "train_voice", "voice": dict(spec, adapt_name=language), "language": language, "rounds": int(rounds), "text": text,
               "out": self.voices.path(id, "adapted-%s.npz" % language), "model": self.spec("omnivoice"), "asr_path": self.need("asr")}
        if narrator:
            self.engine_ready("seedvc")
            req["native"] = {"dir": self.engines_root()}
            if narrator != "model":
                req["narrator"] = self.voices.spec(narrator)

        def run(job):
            info = self.ask(job, dict(req))
            self._voices_changed()
            return info
        return self.jobs.submit("train", "%s · %s" % (v["name"], language), run).id

    # moods
    def op_moods_set(self, id, mood, path, text=""):
        if mood not in MOODS:
            raise ValueError("Unknown mood")
        wav, _ = core.read_audio(path, sr=core.SR, max_seconds=5400)
        if len(wav) < core.SR:
            raise ValueError("The recording is too short")
        dst = self.voices.path(id, "moods", mood + ".wav")
        core.write_audio(dst, wav, core.SR)
        if os.path.exists(dst[:-4] + ".npz"):
            os.remove(dst[:-4] + ".npz")
        moods = dict(self.voices.meta(id).get("moods") or {})
        moods[mood] = {"refText": text, "seconds": len(wav) / core.SR}
        self.voices.edit(id, moods=moods)
        self._voices_changed()
        omni, asr, v = self.models.path("omnivoice"), self.models.path("asr"), self.voices.view(id)
        if not asr and not text:
            raise ValueError("Download Whisper on the Models page: it writes down what each mood sample says.")

        def run(job):
            base = {"audio": dst, "asr_path": asr, "language": v["language"] or "auto"}
            if omni:
                res = self.ask(job, dict(base, cmd="clone", out=dst[:-4] + ".npz", ref_text=text, check_text=False, model=self.spec("omnivoice")))
            else:
                res = {"ref_text": text or self.ask(job, dict(base, cmd="transcribe"))["text"]}
            if res.get("trimmed"):
                os.replace(res["trimmed"], dst)
            moods = dict(self.voices.meta(id).get("moods") or {})
            moods[mood] = {"refText": res["ref_text"], "seconds": wav_seconds(dst)}
            self.voices.edit(id, moods=moods)
            self._voices_changed()
            return {}
        return self.jobs.submit("clone", "%s · %s" % (v["name"], mood), run).id

    def op_moods_remove(self, id, mood):
        moods = dict(self.voices.meta(id).get("moods") or {})
        moods.pop(mood, None)
        for ext in (".wav", ".npz"):
            p = self.voices.path(id, "moods", mood + ext)
            if mood in MOODS and os.path.exists(p):
                trash(p)
        self.voices.edit(id, moods=moods)
        self._voices_changed()

    def op_moods_mine(self, id, path, speaker=None):
        ref = self.voices.view(id)["reference"]
        out = os.path.join(self.tmp, "moods-" + id)
        req = {"cmd": "mine_moods", "audio": path, "out_dir": out, "reference": ref, "speaker": speaker}
        return self.jobs.submit("tools", "Moods from a long recording", lambda job: self.ask(job, dict(req))).id

    # ------------------------------------------------------------ recording
    def op_rec_devices(self):
        try:
            sd = media.sound()
            api = sd.default.hostapi if sd.default.hostapi >= 0 else 0
            return [{"id": d["name"], "name": d["name"]} for d in sd.query_devices() if d["max_input_channels"] > 0 and d["hostapi"] == api]
        except Exception as e:
            self.log("microphones: %s" % e)
            return []

    def op_rec_start(self, seconds=60):
        if self.recorder:
            raise ValueError("Stop the recording first — the file was not added.")
        from recorder import Recorder
        self.recorder = Recorder(float(seconds), lambda level, t, full: self.emit("rec", {"level": level, "seconds": t, "full": full}))

    def op_rec_stop(self, keep=True):
        r, self.recorder = self.recorder, None
        if r is None:
            return None
        wav, sr = r.stop()
        if not keep:
            return None
        if len(wav) < sr * 0.7:
            raise ValueError("The recording is too short")
        path = os.path.join(self.tmp, "rec-%s.wav" % uuid.uuid4().hex[:8])
        core.write_audio(path, wav, sr)
        return {"path": path, "seconds": round(len(wav) / sr, 2), "cut": r.cut}

    # ------------------------------------------------------------ speech
    def chain(self, items=None):
        return [{"type": c["type"], "params": c.get("params") or {}} for c in (self.settings["chain"] if items is None else items) if c.get("on", True)]

    def synth_request(self, text, voice_id, language, engine=None, overrides=None):
        """Everything the Speech page shows, as an engine request."""
        s = self.settings
        engine = engine or s["engine"]
        params = s.params()
        params.update(overrides or {})
        mood = s["styleMood"]
        req = {"cmd": "synth", "engine": engine, "text": text, "language": language, "params": params, "model": self.spec(engine)}
        own = None
        if voice_id:
            v = self.voices.view(voice_id)
            if not v["reference"]:
                raise ValueError("This recording’s voice was deleted or isn’t ready")
            own = self.voices.mood_spec(voice_id, mood)
            req["voice"] = own or self.voices.spec(voice_id, language, s["adaptAccent"])
            if engine == "omnivoice" and req["voice"].get("adapt_prompt") and self.models.path("asr"):
                req["asr_path"] = self.models.path("asr")
            if not req["voice"]["ref_text"] and engine == "omnivoice":
                raise ValueError("Clone a voice on the Voices page first")
        if engine == "voxcpm2":
            req["vox"] = {"mode": s["voxMode"], "instruction": s["voxInstruction"] if voice_id else s["voxDesign"], "cfg": s["voxCfg"],
                          "steps": s["voxSteps"], "retry": s["voxRetry"], "live": s["voxLive"]}
            if mood in MOODS and mood != "neutral":  # said to the model in words; bending the melody on top would double it
                params["style"] = dict(params["style"], intonation=0.0, energy=0.0, pitch=0.0, tone=0.0, pauses=1.0)
                if not own:
                    req["vox"]["mood"] = mood
        return req

    def op_synth_speak(self, text, voice=None, language=None, improve=None, engine=None):
        text = (text or "").strip()
        if not text:
            raise ValueError("Enter text to speak")
        s = self.settings
        engine = engine or s["engine"]
        if engine == "edge":
            return self._edge(text)
        req = self.synth_request(text, voice, language, engine)
        if s["improve"] if improve is None else improve:
            req["improve"] = {"attempts": s["improveAttempts"], "threshold": s["improveThreshold"], "asr_path": self.need("asr")}
        chain = self.chain()
        req["out"] = self.history.new_path(text)
        if chain:
            req["chain"], req["dry_out"] = chain, os.path.splitext(req["out"])[0] + ".dry.wav"
        name = self.voices.view(voice)["name"] if voice else None
        fmt, quality = s["exportFormat"], s["exportQuality"]

        def run(job):
            res = self.ask(job, dict(req))
            return self.finish_take(job, req["out"], text, dict(res, language=language), voice, name, fmt, quality)
        return self.jobs.submit("synth", text, run, request={"text": text, "voice": voice, "engine": engine, "language": language}).id

    def finish_take(self, job, path, text, res, voice, name, fmt, quality):
        meta = {"text": text, "voice": name or "", "voiceId": voice, "seconds": res.get("seconds"), "elapsed": res.get("elapsed")}
        for k in ("clarity", "likeness", "problems", "engine", "mode", "instruction", "seed", "language"):
            if res.get(k) not in (None, "", []):
                meta[k] = res[k]
        out = {"path": path, "seconds": res.get("seconds"), "elapsed": res.get("elapsed"), "clarity": res.get("clarity"),
               "likeness": res.get("likeness"), "problems": res.get("problems") or [], "adapted": res.get("adapted")}
        if fmt != "wav":
            try:
                job.say("Saving as %s…" % fmt.upper())
                meta["exportedPath"] = media.export(path, os.path.splitext(path)[0] + media.FORMATS[fmt][0], fmt, quality)
                meta["formatId"] = fmt
            except Exception as e:
                out["exportError"] = str(e)
        self.history.record(path, meta)
        if res.get("adapted"):
            self._voices_changed()
        self.emit("history", self.history.all())
        return out

    def op_history_remove(self, path):
        self.history.remove(path)
        self.emit("history", self.history.all())

    def op_history_subtitles(self, path):
        path = self.own_file(path)
        m = self.history.meta(path)
        req = {"cmd": "subtitles", "audio": path, "text": m.get("text"), "language": m.get("language"), "asr_path": self.need("asr"),
               "out": os.path.splitext(path)[0]}

        def run(job):
            res = self.ask(job, dict(req))
            self.emit("history", self.history.all())
            return {"path": res["srt"], "srt": res["srt"], "vtt": res["vtt"], "words": res["words"], "count": len(res["lines"])}
        return self.jobs.submit("tools", "Subtitles · " + (m.get("text") or os.path.basename(path)), run).id

    # Edge TTS (online, asks first)
    def script(self, job, args, request, env=None, on_event=None, soft=False):
        """Runs an engine script that speaks the cns_proto line protocol; returns its result event. soft: Stop is the caller's
        business, and a script that ended without a result gives None."""
        if not self.runtime.ready():
            raise ValueError("Install the engine on the Setup page first.")
        p = runtime.popen([runtime.python()] + args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                             encoding="utf-8", errors="replace", env=env or J.engine_env(self.settings, self.settings.ui_language()))
        if job and not soft:
            job.on_stop(lambda: runtime.kill(p))
        tail = []

        def drain():
            for line in p.stderr:
                self.log(line.rstrip())
                tail.append(line.rstrip())
                del tail[:-20]
        t = threading.Thread(target=drain, daemon=True)
        t.start()
        p.stdin.write(json.dumps(request) + "\n")
        p.stdin.close()
        result = error = None
        for line in p.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            k = e.get("event")
            if on_event:
                on_event(e)
            if k == "result":
                result = e.get("data") or {}
            elif k == "error":
                error = e.get("msg")
            elif job and k == "status":
                job.say(e.get("msg"))
            elif job and k == "progress":
                job.progress(e.get("value") or 0)
            elif job and k == "log":
                job.log(e.get("line"))
            elif job and k == "train":
                job.note(train={a: b for a, b in e.items() if a != "event"})
        p.wait()
        t.join(2)
        if job:
            if not soft:
                job.check()
            for line in tail:
                job.log(line)
        if soft and not error and result is None:
            return None
        if error or result is None:
            raise J.EngineError(error or (tail or ["The task finished without a result."])[-1])
        return result

    def _online(self):
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        if not self.settings["edgeConsent"]:
            raise ValueError("Allow Edge TTS first: the text is sent to Microsoft.")

    def op_edge_voices(self):
        self._online()
        return self.script(None, [os.path.join(ENGINE, "edge.py"), "voices"], {"root": folder("engines")})["voices"]

    def _edge(self, text):
        self._online()
        s = self.settings
        if not s["edgeVoice"]:
            raise ValueError("Pick an Edge voice first.")
        speed, st = round((s["speed"] - 1) * 100), self.settings.style()
        req = {"text": text, "voice": s["edgeVoice"], "rate": "%+d%%" % max(-50, min(100, speed)), "pitch": "%+dHz" % round(st["pitch"] * 8),
               "outputs_dir": self.tmp, "work_dir": self.tmp, "out_name": uuid.uuid4().hex}
        out, chain, voice = self.history.new_path(text), self.chain(), s["edgeVoice"]
        fmt, quality = s["exportFormat"], s["exportQuality"]

        def run(job):
            t0 = time.time()
            wav = self.script(job, [os.path.join(ENGINE, "edge.py"), "synth"], dict(req))["outputs"][0]
            if chain:
                cns_fx.fx_apply({"audio": wav, "out": out, "chain": chain})
                os.remove(wav)
            else:
                shutil.move(wav, out)
            return self.finish_take(job, out, text, {"seconds": round(wav_seconds(out), 2), "elapsed": round(time.time() - t0, 1), "engine": "edge"},
                                    None, voice, fmt, quality)
        return self.jobs.submit("synth", text, run, lane="online").id

    # batch
    def op_batch_start(self, mode="lines", path=None, text=None, out_dir="", voice=None, language=None, fmt="wav", skip=True):
        plan = cns_batch.cmd_batch_plan(dict({"mode": mode, "ext": media.FORMATS[fmt][0][1:]}, **({"path": path} if path else {"text": text or ""})))
        if not out_dir:   # a folder of its own for every batch
            out_dir = os.path.join(outputs(self.settings), "Batch", time.strftime("%Y-%m-%d %H.%M.%S"))
        os.makedirs(out_dir, exist_ok=True)
        engine = "voxcpm2" if self.settings["engine"] == "voxcpm2" else "omnivoice"
        base = self.synth_request("-", voice, language, engine)
        base.get("vox", {}).pop("live", None)
        chain = self.chain()
        quality = self.settings["exportQuality"]

        def run(job):
            done = failed = skipped = 0
            total = len(plan["items"])
            for i, (item, name) in enumerate(zip(plan["items"], plan["names"])):
                job.check()
                dst = os.path.join(out_dir, name)
                job.note(batch={"index": i + 1, "total": total, "done": done, "failed": failed, "skipped": skipped})
                if skip and os.path.exists(dst):
                    skipped += 1
                    continue
                wav = os.path.join(self.tmp, "batch-%s.wav" % job.id)
                try:
                    req = dict(base, text=item["text"], out=wav, low_memory=self.low_memory())
                    if chain:
                        req["chain"] = chain
                    job.on_stop(self.engine.kill)
                    self.engine.request(req, lambda e: job.progress((i + e["value"]) / total) if e["event"] == "progress" else None)
                    shutil.move(wav, dst) if fmt == "wav" else media.export(wav, dst, fmt, quality)
                    done += 1
                    job.log("%s ✓" % name)
                except Exception as e:
                    job.check()
                    failed += 1
                    job.log("%s: %s" % (name, e))
            return {"path": out_dir, "done": done, "failed": failed, "skipped": skipped, "batch": True}
        return self.jobs.submit("batch", os.path.basename(path) if path else (text or "").strip()[:80], run).id

    # ------------------------------------------------------------ presets
    def preset_dir(self):
        return folder("presets")

    def op_presets_list(self):
        out = []
        for f in sorted(os.listdir(self.preset_dir()), key=str.lower):
            d = read_json(os.path.join(self.preset_dir(), f), None)
            if f.endswith(".json") and isinstance(d, dict):
                out.append(dict(d, file=f))
        return out

    def _preset_file(self, name):
        base = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", name).strip(" .")[:60]
        if not base:
            raise ValueError("Give the preset a name.")
        return os.path.join(self.preset_dir(), base + ".json")

    def op_presets_save(self, name, preset):
        clean, _ = cns_presets.validate_preset(dict(preset, name=name, version=cns_presets.PRESET_VERSION))
        write_json(self._preset_file(name), clean)
        self.emit("presets", self.op_presets_list())

    def op_presets_delete(self, name):
        trash(self._preset_file(name))
        self.emit("presets", self.op_presets_list())

    def op_presets_import(self, path):
        if os.path.getsize(path) > cns_presets.MAX_BYTES:
            raise ValueError("This is not a preset file.")
        preset, warnings = cns_presets.validate_preset(cns_presets._parse(open(path, encoding="utf-8").read()))
        name = preset.get("name") or os.path.splitext(os.path.basename(path))[0]
        write_json(self._preset_file(name), dict(preset, name=name))
        self.emit("presets", self.op_presets_list())
        return {"name": name, "warnings": warnings}

    def op_presets_file(self, name):
        return self._preset_file(name)

    # ------------------------------------------------------------ models
    def op_models_list(self):
        out = self.models.all()
        chosen = {k: (self.models.chosen(k) or {}).get("id") for k in ("omnivoice", "voxcpm2", "asr", "lora", "voxlora")}
        return {"items": out, "chosen": chosen, "cache": M.hub_cache(self.settings)}

    def op_models_use(self, kind, id):
        self.op_settings_set({{"omnivoice": "ttsModel", "voxcpm2": "voxModel", "asr": "asrModel", "lora": "lora", "voxlora": "voxLora"}[kind]: id or ""})

    def op_models_download(self, id):
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        if not self.runtime.ready():
            raise ValueError("Install the engine on the Setup page first.")
        if any(j.kind == "download" and j.request == id for j in self.jobs.active()):
            return None

        def run(job):
            res = self.models.download(id, job)
            self.emit("models", self.op_models_list())
            self.api.catalog_changed()
            return res
        return self.jobs.submit("download", id, run, lane="download-" + id, request=id).id

    def op_models_add(self, text):
        e = self.models.add(text)
        self.emit("models", self.op_models_list())
        return {"id": e["id"], "job": None if e["kind"] else self.op_models_download(e["id"])}

    def op_models_forget(self, id):
        self.models.forget(id)
        self.emit("models", self.op_models_list())

    def op_models_delete(self, id):
        """To the Recycle Bin. Only the shared cache's own folder of this model, or a LoRA trained here."""
        if self.engine.busy:
            raise ValueError("The engine is busy — try again in a moment.")
        self.engine.kill()
        root = os.path.realpath(folder("training"))
        if os.path.realpath(id).startswith(root + os.sep):
            trash(id)
        else:
            trash(self.models.cache_folder(id))
        self.emit("models", self.op_models_list())

    # ------------------------------------------------------------ audio tools and separation
    def op_tools_analyze(self, path):
        out = os.path.join(self.tmp, "an-" + uuid.uuid4().hex[:8])
        return self.jobs.submit("tools", os.path.basename(path), local(lambda job: cns_analyze.cmd_analyze_audio({"audio": path, "out_dir": out, "cols": 900, "rows": 192})),
                                lane="tools").id

    def op_tools_input(self, path):
        """Any recording or video -> a WAV the page can draw and play."""
        if os.path.splitext(path)[1].lower() not in AUDIO:
            raise ValueError("This file could not be read.")
        wav, sr = core.read_audio(path, mono=False)
        dst = os.path.join(self.tmp, "in-%s.wav" % uuid.uuid4().hex[:8])
        core.write_audio(dst, wav if wav.ndim == 1 or wav.shape[1] <= 2 else wav.mean(axis=1), sr)
        return {"path": dst, "name": os.path.basename(path), "seconds": round(len(wav) / sr, 2), "sr": sr, "channels": 1 if wav.ndim == 1 else wav.shape[1]}

    def op_tools_run(self, kind, path, name="audio", **p):
        base = re.sub(r"[^\w .-]+", "-", os.path.splitext(name)[0])[:60] or "audio"
        d = os.path.join(self.tmp, "out-" + uuid.uuid4().hex[:8])
        os.makedirs(d)
        out = lambda tag, ext=".wav": os.path.join(d, "%s-%s%s" % (base, tag, ext))  # noqa: E731

        def run(job):
            if kind == "effects":
                chain = self.chain(p["chain"])
                return cns_fx.fx_apply({"audio": path, "out": out("effects"), "chain": chain})
            if kind == "voice":
                src = path
                if abs(p.get("semitones", 0)) > 0.01:
                    cns_formant.pitch_apply({"audio": src, "out": out("voice"), "semitones": p["semitones"], "preserve_formants": bool(p.get("keep"))})
                    src = out("voice")
                if abs(p.get("ratio", 1) - 1) > 0.005:
                    cns_formant.formant_apply({"audio": src, "out": out("voice2"), "ratio": p["ratio"]})
                    src = out("voice2")
                if src == path:
                    raise ValueError("Move the formant or pitch slider first.")
                os.replace(src, out("voice"))
                return {"path": out("voice"), "seconds": wav_seconds(out("voice"))}
            if kind == "clean":
                return cns_dfn.dfn_apply({"audio": path, "out": out("clean"), "strength_db": p.get("strength", 18)})
            if kind == "convert":
                fmt = p["fmt"]
                dst = media.export(path, out("converted", media.FORMATS[fmt][0]), fmt, p.get("quality"))
                return {"path": dst, "seconds": wav_seconds(path)}
            if kind == "separate":
                return self.script(job, [os.path.join(ENGINE, "tool.py"), "separate"],
                                   {"audio": path, "out": out("voice" if p["stem"] == "vocals" else "music"), "stem": p["stem"], "dir": self.sep_dir()})
            raise ValueError("Unknown tool")
        return self.jobs.submit("separate" if kind == "separate" else "tools", "%s · %s" % (name, kind), local(run), lane="tools").id

    def op_tools_light(self, path, name="audio"):
        self._free_engine()
        dst = os.path.join(self.tmp, "%s-clean.wav" % uuid.uuid4().hex[:8])

        def run(job):
            res = self.ask(job, {"cmd": "enhance", "audio": path, "out": dst})
            return {"path": dst, "seconds": res["seconds"]}
        return self.jobs.submit("tools", name, run).id

    def sep_dir(self):
        return folder("models", "separation")

    def op_tools_status(self):
        return {"dfn": cns_dfn.dfn_status(), "separate": cns_separate.sep_status({"dir": self.sep_dir()})}

    def op_tools_install(self, what):
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        fn = {"dfn": lambda job: cns_dfn.dfn_install(), "separate": lambda job: cns_separate.sep_install_model({"dir": self.sep_dir()})}[what]
        title = {"dfn": "DeepFilterNet", "separate": "Kim_Vocal_2"}[what]
        return self.jobs.submit("install", title, local(fn), lane="install").id

    # ------------------------------------------------------------ training a VoxCPM2 LoRA
    def op_train_list(self):
        root, out = folder("training"), []
        for name in os.listdir(root):
            info = read_json(os.path.join(root, name, "info.json"), None)
            if info:
                steps = sorted(int(d[5:]) for d in os.listdir(os.path.join(root, name)) if re.fullmatch(r"step-\d+", d))
                out.append(dict(info, name=name, steps=steps, path=os.path.join(root, name), resumable=os.path.isfile(os.path.join(root, name, "optimizer.pt"))))
        return sorted(out, key=lambda t: t.get("created", 0), reverse=True)

    def op_train_check(self, paths):
        """Loudness, noise, clipping and near-duplicates of the recordings, before an hour of training."""
        files = self._recordings(paths)
        out, total = [], 0.0
        for p in files[:200]:
            wav, _ = core.read_audio(p, sr=core.SR, max_seconds=5400)
            r = core.quality_report(wav, core.SR)
            total += r["seconds"] * r["voiced"]
            out.append({"path": p, "name": os.path.basename(p), "seconds": r["seconds"], "snr_db": r["snr_db"],
                        "issues": [i for i in r["issues"] if i in ("clipping", "noisy", "quiet")]})
        return {"files": out, "speech": round(total, 1), "suggested": int(max(300, min(2000, round(total / 60 * 60 + 300, -2))))}

    @staticmethod
    def _recordings(paths):
        files = []
        for p in paths:
            if os.path.isdir(p):
                for base, _, names in os.walk(p):
                    files += [os.path.join(base, n) for n in sorted(names) if n.lower().endswith(AUDIO)]
            elif os.path.isfile(p):
                files.append(p)
        if not files:
            raise ValueError("Add recordings first.")
        return files

    def op_train_start(self, name, paths=None, language=None, steps=600, rank=32, batch=1, lr=1e-4, resume=False):
        slug = re.sub(r"[^\w-]+", "_", name.strip()).strip("_")[:40]
        if not slug:
            raise ValueError("Use letters or numbers in the name.")
        root = os.path.join(folder("training"), slug)
        info_path = os.path.join(root, "info.json")
        if os.path.exists(info_path) and not resume:
            raise ValueError("%s already has training progress. Continue it from the list below, or pick another name." % slug)
        model, asr = self.need("voxcpm2"), None if resume else self.need("asr")
        files = [] if resume else self._recordings(paths or [])
        os.makedirs(root, exist_ok=True)

        def run(job):
            info = read_json(info_path, {"title": name.strip(), "created": time.time()})
            if not resume:
                res = self.ask(job, {"cmd": "prepare_dataset", "audios": files, "out_dir": root, "language": language, "asr_path": asr})
                info.update(phrases=res["phrases"], seconds=res["seconds"], language=res["language"], examples=res["examples"])
                write_json(info_path, info)
                job.note(dataset=res)
            self.engine.kill()  # the whole graphics card is for training
            job._hooks[:] = [lambda: open(os.path.join(root, "stop"), "w").close()]  # Stop saves the voice first
            job.note(phase="train")
            res = self.train_script(job, {"model": model, "manifest": os.path.join(root, "train.jsonl"), "out_dir": root, "steps": int(steps),
                                          "rank": int(rank), "batch": int(batch), "lr": float(lr), "resume": bool(resume)})
            info.update(step=res["step"], loss=res["loss"])
            write_json(info_path, info)
            self.settings.update({"voxLora": res["lora"]})
            self.emit("settings", self.settings.data)
            self.emit("models", self.op_models_list())
            return {"path": res["lora"], "lora": res["lora"], "step": res["step"], "loss": res["loss"], "stopped": res.get("stopped")}
        return self.jobs.submit("train", name, run).id

    def train_script(self, job, request):
        """Like script(), but Stop is a file the trainer looks for, so a stopped voice is kept."""
        class Quiet:  # script() would kill the process and drop the result
            on_stop = staticmethod(lambda fn: None)
            check = staticmethod(lambda: None)
            say, progress, note, log = job.say, job.progress, job.note, job.log
        return self.script(Quiet, [os.path.join(ENGINE, "vox_train.py")], request)

    def op_train_delete(self, name):
        root = os.path.realpath(folder("training"))
        p = os.path.realpath(os.path.join(root, name))
        if os.path.dirname(p) != root:
            raise ValueError("Unknown voice")
        trash(p)
        self.emit("models", self.op_models_list())

    # ------------------------------------------------------------ jobs
    def op_jobs_stop(self, id):
        self.jobs.stop(id)

    def op_jobs_retry(self, id):
        return self.jobs.retry(id).id

    def op_jobs_remove(self, ids):
        self.jobs.remove(ids)

    def op_jobs_get(self, id):
        return self.jobs.get(id).view(full=True)

    def op_jobs_list(self):
        return self.jobs.view()

    # ------------------------------------------------------------ data and privacy
    def op_privacy_folders(self):
        s = support()
        rows = [("voices", "Voices", os.path.join(s, "voices")), ("outputs", "Recordings", outputs(self.settings)),
                ("training", "Training", os.path.join(s, "training")), ("presets", "Presets", os.path.join(s, "presets")),
                ("rvc", "Voice models (RVC)", os.path.join(s, "rvc")), ("engines", "Pro engines", os.path.join(s, "engines")),
                ("plugins", "Plugins", os.path.join(s, "plugins")), ("runtime", "Speech engine (Python + PyTorch)", os.path.join(s, "runtime")), ("jobs", "Jobs", os.path.join(s, "jobs")), ("models", "Tools", os.path.join(s, "models")),
                ("cache", "Models", M.hub_cache(self.settings))]
        return [{"id": i, "title": t, "path": p, "size": size_of(p) if i != "cache" else None} for i, t, p in rows if os.path.isdir(p)]

    def op_privacy_delete(self, id):
        row = next((r for r in self.op_privacy_folders() if r["id"] == id), None)
        if row is None or id in ("cache", "outputs", "runtime", "engines"):  # engines are removed on the Models page: some of their folders are links
            raise ValueError("Unknown folder")
        if self.jobs.active():
            raise ValueError("A task or the engine may be using this folder. Wait until it is finished.")
        self.engine.kill()
        trash(row["path"])
        os.makedirs(row["path"], exist_ok=True)
        if id == "jobs":
            self.jobs.items.clear()
            self.emit("jobs", None)
        self._voices_changed()
        self.emit("presets", self.op_presets_list())
        self.emit("models", self.op_models_list())
        self.emit("plugins", self.plugins.view())
        self._rvc_changed()

    # ------------------------------------------------------------ local API
    def op_api_view(self):
        return self.api.view()

    def op_api_rotate(self):
        self.api.rotate()
        return self.api.view()

    def shutdown(self):
        self.bridge.stop()
        runtime.kill(self.realtime.proc)
        self.api.stop()
        if self.recorder:
            self.recorder.stop()
        for j in self.jobs.active():
            self.jobs.stop(j.id)
        self.engine.kill()
