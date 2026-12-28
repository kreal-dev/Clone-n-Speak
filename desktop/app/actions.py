"""Everything the interface can ask for. Each public method of Actions named op_<group>_<what> answers
POST /api/call {"op": "<group>.<what>", ...}; what takes long becomes a task (jobs.py) and answers with its id."""
import functools
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
import uuid

import clitool
import jobs as J
import models as M
import notify
import runtime
from store import (DEFAULTS, ENGINE, MOODS, ROOT, SOURCES, WINDOWS, History, Settings, Voices, folder, outputs, read_json, size_of, strings, support,
                   trash, wav_seconds, write_json, without_mood_layer, add_emotion)

for _p in (SOURCES, ENGINE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import cns_core as core  # noqa: E402
import media  # noqa: E402
import pro  # noqa: E402

core._read_other = media.read_any
os.environ.setdefault("CNS_BIN_DIR", folder("bin"))

import cns_analyze  # noqa: E402
import cns_batch  # noqa: E402
import cns_check  # noqa: E402
import cns_emotion  # noqa: E402
import cns_dataset  # noqa: E402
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

# everything of the app in its folder, for "Delete all app data": only these names, the folder may be one the user chose
APP_DATA = ("voices", "training", "presets", "rvc", "engines", "plugins", "plugins-data", "runtime", "python", "uv-cache", "jobs", "models", "logs",
            "api", "bridge", "bin", "tmp", "settings.json", "plugins.json", "plugins-included.json", "api-key.json", "custom-models.json", "model-places.json", "app.log")
STAMP = r"\d{4}-\d\d-\d\d \d\d\.\d\d\.\d\d"   # how the app names a take and a batch folder
LOG_LIMIT = 1 << 20


def _unlink_junctions(path):
    """Before a folder of ours goes to the bin: a Windows junction inside it is removed as a link, so nothing it points to can go along."""
    if not WINDOWS or pro.is_link(path) or not os.path.isdir(path):
        return
    with os.scandir(path) as entries:
        for e in entries:
            if pro.is_link(e.path):
                if os.path.isdir(e.path):
                    pro.unlink(e.path)
            elif e.is_dir(follow_symlinks=False):
                _unlink_junctions(e.path)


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


def holding_voices(op):
    """Voice folders keep their names while this runs: it holds paths into them."""
    @functools.wraps(op)
    def run(self, *args, **kwargs):
        with self.voices.held():
            return op(self, *args, **kwargs)
    return run


class Actions(Studio):
    def __init__(self, emit):
        self.emit = emit
        self.settings = Settings()
        self.voices, self.history, self.models = Voices(), History(self.settings), M.Models(self.settings)
        self.logs, self._log_lock = [], threading.Lock()
        self.log_path = os.path.join(folder("logs"), "app.log")
        self.quitting = self.wiped = False
        self.done = threading.Event()   # set by quit() when there is no window to close
        self.engine = J.Engine(self.settings, self.settings.ui_language, lambda: self.emit("engine", self.engine_state()), self.log)
        self.jobs = J.Jobs(emit)
        self.focused, self._noticed = False, set()   # is the window in front: the page says so
        self.jobs.listeners.append(self._notice)
        self.jobs.snapshot = self.voices.snapshot
        self.voices.busy = lambda: bool(self.jobs.active())
        self.voices.tidy()  # folders are named after their voices
        self._voice_folders = dict(self.voices.folders)
        self.jobs.listeners.append(self._tidy_after)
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
        clitool.refresh()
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
        J.calling.args = args   # a task submitted by this call shows them as its parameters
        try:
            return fn(**args)
        finally:
            J.calling.args = None

    def log(self, line):
        if not line or self.wiped:
            return
        line = time.strftime("%H:%M:%S ") + line
        with self._log_lock:
            self.logs.append(line)
            del self.logs[:-1500]
            try:
                if os.path.isfile(self.log_path) and os.path.getsize(self.log_path) > LOG_LIMIT:
                    os.replace(self.log_path, self.log_path + ".1")
                os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
                with open(self.log_path, "a", encoding="utf-8", errors="replace") as f:
                    f.write(time.strftime("%Y-%m-%d ") + line + "\n")
            except OSError:
                pass
        self.emit("log", line)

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
        import cns_vox
        return list(cns_vox.LANGUAGES)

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
        values = {k: v for k, v in values.items() if k != "runtimePath"}   # only runtime.use: it is checked first
        self.settings.update(values)
        changed = {k for k in values if old.get(k) != self.settings.data.get(k)}
        if changed & {"device", "hfCacheDir", "offline", "uiLanguage"} and not self.engine.busy:
            self.engine.kill()  # it reads these when it starts
        if changed & {"apiEnabled", "apiPort"}:
            self.api.apply()
        self.emit("settings", self.settings.data)
        if changed & {"hfCacheDir", "modelFolders", "moreModel", "ttsModel", "voxModel", "asrModel", "lora", "voxLora"}:
            self.emit("models", self.op_models_list())
        if "outputsDir" in changed:
            self.emit("history", self.history.all())
        return self.settings.data

    def op_settings_mood(self, mood):
        self.settings.apply_mood(mood)
        self.emit("settings", self.settings.data)

    def op_window_focus(self, active):
        self.focused = bool(active)
        if self.focused:  # voice folders dragged in or renamed by hand
            moved = self.voices.tidy()
            self.voices.scan()
            if moved or self.voices.folders != self._voice_folders:
                self._voices_changed()

    def _notice(self, job):
        """Long work that ended while the window is not in front."""
        if job.origin != "app" or job.state not in ("done", "failed") or (job.id, job.finished) in self._noticed:
            return
        if job.kind == "download" and not job.lane.startswith("download-"):
            return   # only a model of the Models page has a lane of its own; other downloads say nothing, as on a Mac
        self._noticed.add((job.id, job.finished))
        name = next((m["title"] for m in self.models.all() if m["id"] == job.request), job.title) if job.kind == "download" else job.title
        said = strings(self.settings.ui_language())
        notice = notify.judge(job.kind, job.state, (job.finished or 0) - (job.started or 0), self.focused, name, said.get(job.error, job.error))
        if notice:
            notify.post(said.get(notice[0], notice[0]), notice[1], notice[2], env=runtime.clean_env(), log=self.log, clicked=self.op_window_show)

    def op_cli_view(self):
        return clitool.view()

    def op_cli_install(self):
        if not self.runtime.ready():
            raise ValueError("Install the engine on the Setup page first.")
        clitool.install(runtime.python())
        return clitool.view()

    def op_window_show(self, page=None):
        if page in notify.PAGES:
            self.emit("go", page)
        if self.window is not None:
            self.window.restore()
            self.window.show()

    def op_window_minimize(self):
        if self.window is not None:
            self.window.minimize()

    def op_window_quit(self):
        threading.Timer(0.3, self.quit).start()   # the page gets its answer first

    def quit(self):
        self.quitting = True
        if self.window is not None:
            self.window.destroy()
        else:
            self.done.set()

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
    def _tidy_after(self, job):
        """A rename that waited for the task to end."""
        if job.state not in J.ACTIVE and self.voices.tidy():
            self._voices_changed()

    def _voices_changed(self):
        self._voice_folders = dict(self.voices.folders)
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
        if name is not None:
            self.voices.tidy()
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

    @holding_voices
    def op_voices_sample(self, id, path):
        """A new recording becomes the voice's sample; the old profile no longer matches it."""
        dst, tmp = self.voices.path(id, "reference.wav"), self.voices.path(id, "new.wav")
        wav, _ = core.read_audio(path, sr=core.SR, max_seconds=5400)
        core.write_audio(tmp, wav, core.SR)
        for f in ("prompt.npz", "reference.orig.wav", "reference.print.npy", "preview.wav", "studio.json", "studio.wav", "studio.npz"):
            if os.path.exists(self.voices.path(id, f)):
                os.remove(self.voices.path(id, f))
        os.replace(tmp, dst)
        self.voices.forget_adaptations(id)
        self.voices.edit(id, seconds=len(wav) / core.SR, refText="", accented=False, design=None)
        self._voices_changed()

    @holding_voices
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

    @holding_voices
    def op_voices_restore(self, id):
        os.replace(self.voices.path(id, "reference.orig.wav"), self.voices.path(id, "reference.wav"))
        self.voices.edit(id, seconds=wav_seconds(self.voices.path(id, "reference.wav")))
        self._voices_changed()

    def op_voices_forget(self, id):
        self.voices.forget_adaptations(id)
        self._voices_changed()

    def op_voices_clips(self, id):
        """What can be heard again: the clone's test phrase and the phrase each language was learned on."""
        pre = self.voices.path(id, "preview.wav")
        adapted = {f[8:-4]: self.voices.path(id, f) for f in os.listdir(self.voices.path(id)) if re.fullmatch(r"adapted-[a-z]{2,3}\.wav", f)}
        return {"preview": pre if os.path.isfile(pre) else None, "adapted": adapted}

    def _training_base(self, id, language):
        if not re.fullmatch(r"[a-z]{2,3}", str(language)):
            raise ValueError("Unknown language")
        return self.voices.path(id, "adapted-" + language)

    def op_voices_rounds(self, id, language):
        """The rounds of the last training, with the sample of each; kept is the round the voice speaks from (0: the original)."""
        base = self._training_base(id, language)
        info = read_json(base + ".json", {})
        ref = self.voices.path(id, "reference.wav")
        rows = []
        for h in info.get("history") or []:
            sample = "%s.r%d.wav" % (base, h["round"]) if h["round"] else ref
            rows.append({"round": h["round"], "pronunciation": h["pronunciation"], "likeness": h["likeness"], "sample": sample if os.path.isfile(sample) else None})
        return {"rows": rows, "kept": (info.get("trained") or {}).get("round", 0), "original": ref}

    def op_voices_train_use(self, id, language, round):
        """Speak this language from a round's sample; 0 goes back to the original one."""
        base, n = self._training_base(id, language), int(round)
        info = read_json(base + ".json", {})
        if n:
            pick = next((h for h in info.get("history") or [] if h["round"] == n), None)
            if not pick or not os.path.isfile("%s.r%d.npz" % (base, n)):
                raise ValueError("The files are not there any more.")
            for ext in (".npz", ".wav"):
                if os.path.isfile("%s.r%d%s" % (base, n, ext)):
                    shutil.copyfile("%s.r%d%s" % (base, n, ext), base + ext)
            info["trained"] = {"pronunciation": pick["pronunciation"], "likeness": pick["likeness"], "round": n}
        else:
            for ext in (".npz", ".wav"):
                if os.path.exists(base + ext):
                    os.remove(base + ext)
            info.pop("trained", None)
        write_json(base + ".json", info)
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
            elif k == "design":
                cards = self.op_design_list()
                now = next((c for c in cards["cards"] if c["id"] == self.settings["designedId"]), None)
                fresh = next((c for c in cards["cards"] if c["id"] == e["card"]), {})
                # only a voice of the words in the field: one the API asked for leaves the page's choice alone
                if fresh.get("description") == cards["description"] and (not now or now.get("description") != cards["description"]):
                    self.settings.update({"designedId": e["card"]})
                self.emit("design", {})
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
        req["studio"] = self.settings["studioSound"]
        if req.get("cmd") == "synth" and req.get("engine") != "more" and self.models.path("voxcpm2"):  # moods of a narrator and 48 kHz (cns_studio)
            req.setdefault("vox_model", {"path": self.models.path("voxcpm2")})
        return self.engine.request(self.voices.relocate(req, getattr(job, "folders", {})), self._follow(job))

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
                              "voxcpm2": "VoxCPM2 is not installed. Download it on the Models page.",
                              "more": "This model is not installed. Download it on the Models page."}.get(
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
        elif asr:  # VoxCPM2 alone needs the sample and its text, no profile; a long recording is cut to its best seconds
            res = self.ask(job, {"cmd": "vox_sample", "audio": ref, "out": self.voices.path(vid, "reference.trimmed.wav"),
                                 "ref_text": text.strip(), "check_text": True, "asr_path": asr, "language": language or "auto"})
            res["ref_text"] = res.get("text") or text.strip()  # "text": Whisper wrote it down
        else:  # without Whisper nothing can be cut: only a short recording with its typed text
            if wav_seconds(ref) > 20:
                raise ValueError("The sample is long. Download Whisper on the Models page, or cut it to 20 s with Trim.")
            res = {"ref_text": text.strip(), "language": language}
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

    @holding_voices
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
    @holding_voices
    def op_moods_set(self, id, mood, path, text=""):
        if mood not in MOODS:
            raise ValueError("Unknown mood")
        wav, _ = core.read_audio(path, sr=core.SR, max_seconds=5400)
        if len(wav) < core.SR:
            raise ValueError("The recording is too short")
        omni, asr = self.models.path("omnivoice"), self.models.path("asr")
        long_sample = not omni and len(wav) > 20 * core.SR  # VoxCPM2 alone: cut here, OmniVoice cuts when it clones
        if not asr and not text:
            raise ValueError("Download Whisper on the Models page: it writes down what each mood sample says.")
        if long_sample and not asr:
            raise ValueError("The sample is long. Download Whisper on the Models page, or cut it to 20 s with Trim.")
        dst = self.voices.path(id, "moods", mood + ".wav")
        core.write_audio(dst, wav, core.SR)
        for ext in (".orig.wav", ".studio.json", ".studio.wav", ".studio.npz"):  # of the recording replaced just now
            if os.path.exists(dst[:-4] + ext):
                os.remove(dst[:-4] + ext)
        if os.path.exists(dst[:-4] + ".npz"):
            os.remove(dst[:-4] + ".npz")
        moods = dict(self.voices.meta(id).get("moods") or {})
        moods[mood] = {"refText": text, "seconds": len(wav) / core.SR}
        self.voices.edit(id, moods=moods)
        self._voices_changed()
        v = self.voices.view(id)

        def run(job):
            base = {"audio": dst, "asr_path": asr, "language": v["language"] or "auto"}
            if omni:
                res = self.ask(job, dict(base, cmd="clone", out=dst[:-4] + ".npz", ref_text=text, check_text=False, model=self.spec("omnivoice")))
            elif long_sample or not text:
                res = self.ask(job, dict(base, cmd="vox_sample", out=dst[:-4] + ".trimmed.wav", ref_text=text))
                res["ref_text"] = res.get("text") or text  # "text": Whisper wrote it down
            else:
                res = {"ref_text": text}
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
        if engine == "more":
            return self.more_request(text, voice_id, language, overrides)
        params = s.params()
        params.update(overrides or {})
        mood = s["styleMood"]
        req = {"cmd": "synth", "engine": engine, "text": text, "language": language, "params": params, "model": self.spec(engine)}
        own = None
        if "\u0301" in unicodedata.normalize("NFD", req["text"]) and self.models.path("asr"):
            req["asr_path"] = self.models.path("asr")   # a stress placed by hand is listened to afterwards
        if voice_id:
            v = self.voices.view(voice_id)
            if not v["reference"]:
                raise ValueError("This recording’s voice was deleted or isn’t ready")
            own = self.voices.mood_spec(voice_id, mood, language, s["adaptAccent"])
            req["voice"] = own or self.voices.spec(voice_id, language, s["adaptAccent"])
            if own and "style" in params:
                params["style"] = without_mood_layer(params["style"], mood)
            if engine == "omnivoice" and req["voice"].get("adapt_prompt") and self.models.path("asr"):
                req["asr_path"] = self.models.path("asr")
            # accent removal: with Seed-VC a native narrator reads (cns_accent)
            if req["voice"].get("adapt_prompt") and s["adaptAccent"] and pro.state(self.engines_root(), "seedvc") == "ready":
                req["native"] = {"dir": self.engines_root()}
            if not req["voice"]["ref_text"] and engine == "omnivoice":
                raise ValueError("Clone a voice on the Voices page first")
        if engine == "omnivoice" and not own:
            add_emotion(req, mood, s["moodWords"])
        if not voice_id and (engine == "voxcpm2" or (self.models.path("voxcpm2") and s["voxDesign"].strip())):
            req["design"] = self.design()   # a designed voice speaks: the chosen card, else the engine makes one
            if engine == "omnivoice":
                req["vox_model"] = self.spec("voxcpm2")
        if engine == "voxcpm2":
            req["vox"] = {"mode": s["voxMode"], "instruction": s["voxInstruction"] if voice_id else s["voxDesign"], "cfg": s["voxCfg"],
                          "steps": s["voxSteps"], "retry": s["voxRetry"], "live": s["voxLive"]}
            if mood in MOODS and mood != "neutral":  # said to the model in words; bending the melody on top would double it
                params["style"] = dict(params["style"], intonation=0.0, energy=0.0, pitch=0.0, tone=0.0, pauses=1.0)
                if not own:
                    req["vox"]["mood"] = mood
        if engine == "voxcpm2" and mood == "words" and s["moodWords"]:
            req["vox"]["words"] = s["moodWords"]
        self.emotion_native(req)
        return req

    def more_request(self, text, voice_id, language, overrides=None):
        """A model of the "more" family: the sample, the text, the pace and how strong the emotion is."""
        path = self.need("more")
        speed = (overrides or {}).get("speed", self.settings["speed"])
        req = {"cmd": "synth", "engine": "more", "model": {"path": path, "id": self.models.chosen("more")["key"]},
               "text": text, "language": language, "params": {"speed": speed},
               "more": {"emotion": max(0.0, min(1.0, float(self.settings["moreEmotion"])))}}
        if voice_id:
            if not self.voices.view(voice_id)["reference"]:
                raise ValueError("This recording’s voice was deleted or isn’t ready")
            req["voice"] = self.voices.spec(voice_id, language, False)
        return req

    def emotion_native(self, req):
        """Emotion samples are re-voiced by Seed-VC in the person's own language too (cns_emotion); without an
        adapt_prompt the engine removes no accent from the text, so nothing else changes."""
        if (req["engine"] == "omnivoice" and not (req.get("voice") or {}).get("adapt_prompt")
                and (req.get("emotion") or cns_emotion.has(req["text"]))
                and pro.state(self.engines_root(), "seedvc") == "ready"):
            req["native"] = {"dir": self.engines_root()}

    # ------------------------------------------------------------ designed voices
    def designed_folder(self):
        return os.path.join(support(), "designed")

    def design(self, id=None):
        """The "design" part of an engine request without a voice (cns_vox.card_for)."""
        cards = self.op_design_list()
        return {"dir": self.designed_folder(), "description": " ".join(self.settings["voxDesign"].split()),
                "id": id or cards["chosen"] or ""}

    def op_design_list(self):
        import cns_vox
        cards = cns_vox.cards(self.designed_folder())
        now, chosen = " ".join(self.settings["voxDesign"].split()), self.settings["designedId"]
        same = [c["id"] for c in cards if c.get("description") == now]
        if chosen not in [c["id"] for c in cards]:
            chosen = same[-1] if same else ""
        return {"cards": cards, "chosen": chosen, "current": bool(same), "description": now}

    def design_request(self, description, language, count=3):
        s = self.settings
        return {"cmd": "design", "model": self.spec("voxcpm2"), "count": count, "language": language,
                "design": dict(self.design(), description=description), "vox": {"cfg": s["voxCfg"], "steps": s["voxSteps"]}}

    def op_design_create(self, language):
        if not self.settings["voxDesign"].strip():
            raise ValueError("Describe the voice first: VoxCPM2 creates it from your words.")
        req = self.design_request(self.settings["voxDesign"], language)
        return self.jobs.submit("synth", "Creating voices", lambda job: self.ask(job, dict(req)), request={"design": True}).id

    def op_synth_speak(self, text, voice=None, language=None, improve=None, engine=None):
        text = (text or "").strip()
        if not text:
            raise ValueError("Enter text to speak")
        s = self.settings
        engine = engine or s["engine"]
        if engine == "edge":
            return self._edge(text)
        req = self.synth_request(text, voice, language, engine)
        if engine != "more" and (s["improve"] if improve is None else improve):
            req["improve"] = {"attempts": s["improveAttempts"], "threshold": s["improveThreshold"], "asr_path": self.need("asr")}
        chain = self.chain()
        req["out"] = self.history.new_path(text)
        if chain:
            req["chain"], req["dry_out"] = chain, os.path.splitext(req["out"])[0] + ".dry.wav"
        name = self.voices.view(voice)["name"] if voice else None
        fmt, quality = s["exportFormat"], s["exportQuality"]

        def run(job):
            res = self.ask(job, dict(req))
            if res.get("designedId"):
                self.settings.update({"designedId": res["designedId"]})
                self.emit("design", {})
            return self.finish_take(job, req["out"], text, dict(res, language=language), voice, name, fmt, quality)
        return self.jobs.submit("synth", text, run, request={"text": text, "voice": voice, "engine": engine, "language": language}).id

    def finish_take(self, job, path, text, res, voice, name, fmt, quality):
        meta = {"text": text, "voice": name or "", "voiceId": voice, "seconds": res.get("seconds"), "elapsed": res.get("elapsed")}
        for k in ("clarity", "likeness", "problems", "engine", "mode", "instruction", "seed", "language"):
            if res.get(k) not in (None, "", []):
                meta[k] = res[k]
        out = {"path": path, "seconds": res.get("seconds"), "elapsed": res.get("elapsed"), "clarity": res.get("clarity"),
               "likeness": res.get("likeness"), "problems": res.get("problems") or [], "adapted": res.get("adapted"),
               "emotionHint": res.get("emotionHint")}
        if fmt != "wav":
            try:
                job.say("Saving as %s…" % fmt.upper())
                meta["exportedPath"] = media.export(path, os.path.splitext(path)[0] + media.FORMATS[fmt][0], fmt, quality)
                meta["formatId"] = fmt
            except Exception as e:
                out["exportError"] = str(e)
        dry = os.path.splitext(path)[0] + ".dry.wav"
        if os.path.isfile(dry):   # for Original | Result, here and on a Mac
            meta["originalPath"] = out["dry"] = dry
        self.history.record(path, meta)
        if res.get("adapted"):
            self._voices_changed()
        self.emit("history", self.history.all())
        return out

    def op_history_list(self, offset=0, limit=40):
        return self.history.all(max(0, int(limit)), max(0, int(offset)))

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
            elif job and k == "note":
                job.note(resumed=e.get("step"))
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
        req = {"text": text, "voice": s["edgeVoice"], "rate": "%+d%%" % max(-50, min(100, s["edgeRate"])),
               "pitch": "%+dHz" % max(-50, min(50, s["edgePitch"])), "volume": "%+d%%" % max(-50, min(50, s["edgeVolume"])),
               "outputs_dir": self.tmp, "work_dir": self.tmp, "out_name": uuid.uuid4().hex}
        out, chain, voice = self.history.new_path(text), self.chain(), s["edgeVoice"]
        fmt, quality = s["exportFormat"], s["exportQuality"]
        then = self._edge_then()
        loudness = s["fileLoudness"]

        def run(job):
            t0 = time.time()
            wav = self.script(job, [os.path.join(ENGINE, "edge.py"), "synth"], dict(req))["outputs"][0]
            if chain or loudness:
                cns_fx.fx_apply({"audio": wav, "out": out, "chain": chain, "loudness": loudness})
                if chain:
                    shutil.move(wav, os.path.splitext(out)[0] + ".dry.wav")
                else:  # loudness alone is no effect: no A side
                    os.remove(wav)
            else:
                shutil.move(wav, out)

            def finish(path, label):
                return self.finish_take(job, path, text, {"seconds": round(wav_seconds(path), 2), "elapsed": round(time.time() - t0, 1), "engine": "edge"},
                                        None, label, fmt, quality)
            first = finish(out, voice)
            if not then:
                return first
            made = self.work_dir("edge-then")
            try:
                job.say("Changing the voice…")
                engine, name, model, target, params = then
                done, failed = self.convert(job, engine, [out], model, target, params, made)
                if not done:
                    raise J.EngineError(failed[0]["error"])
                final = self.history.new_path(text)
                shutil.copyfile(out, os.path.splitext(final)[0] + ".dry.wav")
                shutil.move(done[0]["path"], final)
                if loudness:  # the last step: after the voice change
                    cns_fx.fx_apply({"audio": final, "out": final + ".lufs.wav", "chain": [], "loudness": loudness})
                    os.replace(final + ".lufs.wav", final)
                return finish(final, "Edge → %s · %s" % ("Seed-VC" if engine == "seedvc" else "RVC", name))
            except Exception as e:
                job.check()   # Stop is Stop; anything else leaves the Edge take, which is done
                job.log(str(e))
                return dict(first, notice="The voice was not changed — the Edge take is in the history.")
            finally:
                shutil.rmtree(made, ignore_errors=True)
        # the voice change needs the graphics card, so it waits in the engine's queue
        return self.jobs.submit("synth", text, run, lane="engine" if then else "online").id

    def _edge_then(self):
        """“Then change the voice”: (engine, name, model folder, sample, params), or None when it is off."""
        s = self.settings
        if not s["edgeThen"]:
            return None
        seed = s["edgeThenKind"] == "seedvc"
        items = [v for v in self.voices.all() if v["reference"]] if seed else self.op_rvc_list()
        want = s["edgeThenVoice" if seed else "edgeThenRvc"]
        item = next((x for x in items if x["id"] == want), items[0] if items else None)
        if not item:
            raise ValueError("Pick a voice to change to, or turn “Then change the voice” off.")
        self.engine_ready("seedvc" if seed else "rvc")
        if seed:
            return "seedvc", item["name"], None, item["reference"], {}
        c = s["convert"]   # the user's saved Convert settings, when there are any
        params = {"pitch": c.get("pitch", 0), "f0_method": c.get("f0", "rmvpe"), "export_format": "WAV"}
        if "index" in c:
            params["index_rate"] = c["index"]
        return "rvc", item["name"], self.rvc_path(item["id"]), None, params

    # batch
    def op_batch_start(self, mode="lines", path=None, text=None, out_dir="", voice=None, language=None, fmt="wav", skip=True, preset=None):
        """preset: its style, effects and file format replace the Speech settings for this batch."""
        quality, chain, over = self.settings["exportQuality"], None, None
        if preset:
            data = read_json(self._find_preset(preset), None)
            if not isinstance(data, dict):
                raise ValueError("This is not a preset file.")
            pr, _ = cns_presets.validate_preset(data)
            style = self.settings.style()
            style.update({k: v for k, v in pr["style"].items() if k in style and not isinstance(v, str)})
            over, chain = {"style": style}, self.chain(pr["chain"])
            ratio = pr.get("formant", 1.0)
            if abs(ratio - 1) > 0.001 and not any(c["type"] == "formant" for c in chain):
                chain.append({"type": "formant", "params": {"ratio": ratio}})
            if pr.get("format"):
                fmt, quality = pr["format"]["id"], pr["format"]["quality"]
        out_dir = os.path.expanduser(out_dir or "")
        plan = cns_batch.cmd_batch_plan(dict({"mode": mode, "ext": media.FORMATS[fmt][0][1:]}, **({"path": path} if path else {"text": text or ""})))
        if not out_dir:   # a folder of its own for every batch
            out_dir = os.path.join(outputs(self.settings), "Batch", time.strftime("%Y-%m-%d %H.%M.%S"))
        os.makedirs(out_dir, exist_ok=True)
        engine = self.settings["engine"] if self.settings["engine"] in ("voxcpm2", "more") else "omnivoice"
        base = self.synth_request("-", voice, language, engine, over)
        base.get("vox", {}).pop("live", None)
        if chain is None:
            chain = self.chain()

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
                    self.emotion_native(req)   # tags are in the item's text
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

    def _find_preset(self, name):
        """A file copied from a Mac is named by its identifier, not by the preset."""
        f = next((p["file"] for p in self.op_presets_list() if p.get("name") == name), None)
        return os.path.join(self.preset_dir(), f) if f else self._preset_file(name)

    def op_presets_rename(self, name, to):
        old, to = self._find_preset(name), str(to or "").strip()
        data = read_json(old, None)
        if not isinstance(data, dict):
            raise ValueError("This is not a preset file.")
        clean, _ = cns_presets.validate_preset(dict(data, name=to))
        new = self._preset_file(to)
        taken = any(p.get("name") == to for p in self.op_presets_list()) or os.path.exists(new) and not os.path.samefile(new, old)
        if to != name:
            if taken:
                raise ValueError("A preset with this name already exists.")
            write_json(old, clean)
            os.replace(old, new)   # also when only the letters' case changed
        self.emit("presets", self.op_presets_list())
        return {"name": to}

    def op_presets_save(self, name, preset):
        clean, _ = cns_presets.validate_preset(dict(preset, name=name, version=cns_presets.PRESET_VERSION))
        write_json(self._preset_file(name), clean)
        self.emit("presets", self.op_presets_list())

    def op_presets_delete(self, name):
        trash(self._find_preset(name))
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
        return self._find_preset(name)

    # ------------------------------------------------------------ models
    def op_models_list(self):
        out = self.models.all()
        chosen = {k: (self.models.chosen(k) or {}).get("id") for k in ("omnivoice", "voxcpm2", "asr", "lora", "voxlora", "more")}
        return {"items": out, "chosen": chosen, "cache": M.hub_cache(self.settings), "catalog": self.models.catalog(),
                "catalogError": self.models.catalog_error}

    def op_models_catalog(self):
        """Adapters and fine-tunes of OmniVoice published on Hugging Face."""
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        self.models.refresh_catalog()
        self.emit("models", self.op_models_list())

    def op_models_adopt(self, id, use=False):
        """A catalog entry becomes one of the user's models; downloaded at once unless another program did it."""
        m = next((c for c in self.models.catalog() if c["id"] == id), None)
        if m is None:
            raise ValueError("Unknown action: %s" % id)
        if not m["path"]:
            if self.settings["offline"]:
                raise ValueError("Offline mode is on.")
            if not self.runtime.ready():
                raise ValueError("Install the engine on the Setup page first.")
        self.models.remember(id, m["kind"])
        if use:
            self.op_models_use(m["kind"], id)
        self.emit("models", self.op_models_list())
        return None if m["path"] else self.op_models_download(id)

    def op_models_rescan(self):
        """Look at the cache and the model folders again: another program may have downloaded something."""
        self.emit("models", self.op_models_list())
        self.api.catalog_changed()

    def op_runtime_use(self, path):
        """The user's own Python environment instead of the app's, once torch and omnivoice import in it."""
        self._runtime_idle()
        py = runtime.check(path)
        self.settings.update({"runtimePath": py})
        self._runtime_changed(py)

    def op_runtime_reset(self):
        self._runtime_idle()
        self.settings.update({"runtimePath": ""})
        self._runtime_changed("")

    def _runtime_idle(self):
        if self.engine.busy or self.jobs.active() or self.realtime.state != "idle":
            raise ValueError("A task is using the engines. Wait until it is finished.")

    def _runtime_changed(self, py):
        runtime.custom = py
        self.engine.kill()
        self.runtime._use_ffmpeg()
        self.emit("settings", self.settings.data)
        self.emit("runtime", self.runtime.view())

    def op_models_use(self, kind, id):
        if kind == "more":   # the setting holds the shared id of voice-models.json, not the repository
            id = next((c["key"] for c in M.CATALOG if c["kind"] == "more" and id in (c["id"], c["key"])), id)
            return self.op_settings_set({"moreModel": id or ""})
        self.op_settings_set({{"omnivoice": "ttsModel", "voxcpm2": "voxModel", "asr": "asrModel", "lora": "lora", "voxlora": "voxLora"}[kind]: id or ""})

    def op_models_download(self, id, folder=None):
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        if not self.runtime.ready():
            raise ValueError("Install the engine on the Setup page first.")
        if any(j.kind == "download" and j.request == id for j in self.jobs.active()):
            return None

        where = self.models.target(id, folder) if folder else None   # a folder that is not there is said at once

        def run(job):
            res = self.models.download(id, job, where)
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
            self.models.place(id, None)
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
                # read from disk each time: a step may have been deleted; the optimizer's state alone is nothing to go on with
                steps = sorted(int(d[5:]) for d in os.listdir(os.path.join(root, name))
                               if re.fullmatch(r"step-\d+", d) and os.path.isfile(os.path.join(root, name, d, "lora_weights.safetensors")))
                out.append(dict(info, name=name, steps=steps, path=os.path.join(root, name), resumable=bool(steps) and os.path.isfile(os.path.join(root, name, "optimizer.pt"))))
        return sorted(out, key=lambda t: t.get("created", 0), reverse=True)

    def op_train_check(self, paths):
        """Loudness, noise, clipping and near-duplicates of the recordings, before an hour of training."""
        return cns_dataset.check(self._recordings(paths))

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

    def _no_vox_training(self):
        """One VoxCPM2 training at a time (its task is titled by the voice alone): a second click would train the same voice twice."""
        if any(j.kind == "train" and " · " not in j.title for j in self.jobs.active()):
            raise ValueError("A voice is being trained. Wait until it is finished.")

    def op_train_start(self, name, paths=None, language=None, steps=600, rank=32, batch=1, lr=1e-4, resume=False):
        self._no_vox_training()
        slug = re.sub(r"[^\w-]+", "_", name.strip()).strip("_")[:40]
        if not slug:
            raise ValueError("Use letters or numbers in the name.")
        root = os.path.join(folder("training"), slug)
        info_path = os.path.join(root, "info.json")
        # a run that failed before its first save has nothing to continue: its name is free
        if os.path.exists(info_path) and not resume and any(t["name"] == slug and t["resumable"] for t in self.op_train_list()):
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
            if os.path.exists(os.path.join(root, "stop")):   # left by an earlier run; the script must not remove it: Stop may come while it starts
                os.remove(os.path.join(root, "stop"))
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
        self._no_vox_training()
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
                ("logs", "Logs", os.path.join(s, "logs")), ("api", "API uploads and results", os.path.join(s, "api")),
                ("bridge", "Bridge devices", os.path.join(s, "bridge")),
                ("cache", "Models", M.hub_cache(self.settings))]
        return [{"id": i, "title": t, "path": p, "size": size_of(p) if i != "cache" else None} for i, t, p in rows if os.path.isdir(p)]

    def op_privacy_delete(self, id):
        row = next((r for r in self.op_privacy_folders() if r["id"] == id), None)
        if row is None or id in ("cache", "runtime", "engines"):  # engines are removed on the Models page: some of their folders are links
            raise ValueError("Unknown folder")
        self._idle_or_refuse()
        self.engine.kill()
        if id == "outputs":
            return self._delete_audio()
        if pro.is_link(row["path"]):
            raise ValueError("This folder is a link to another place, so it is left alone.")
        if id == "bridge":
            self.bridge.stop()
        _unlink_junctions(row["path"])
        trash(row["path"])
        os.makedirs(row["path"], exist_ok=True)
        if id == "api":
            folder("api", "uploads"), folder("api", "outputs")
        if id == "bridge":
            self.bridge.devices = []
            if self.api.proc is not None:
                self.api.apply()   # it holds the keys of the devices
            self.bridge.changed()
        if id == "jobs":
            self.jobs.items.clear()
            self.emit("jobs", None)
        self._voices_changed()
        self.emit("presets", self.op_presets_list())
        self.emit("models", self.op_models_list())
        self.emit("plugins", self.plugins.view())
        self._rvc_changed()

    def _idle_or_refuse(self):
        if self.jobs.active() or self.realtime.view()["state"] != "idle" or self.recorder:
            raise ValueError("A task or the engine may be using this folder. Wait until it is finished.")

    def _delete_audio(self):
        """Only what the app made in the recordings folder: the user may have chosen a folder with files of their own."""
        root = os.path.realpath(outputs(self.settings))

        def ours(p):
            return os.path.isfile(p) and not pro.is_link(p)
        for f in os.listdir(root):
            if not re.match(STAMP + r" .*\.plist$", f) or not ours(os.path.join(root, f)):
                continue
            base = os.path.join(root, f[:-6])
            meta = self.history.meta(base + ".wav")
            if not isinstance(meta, dict) or "date" not in meta or "text" not in meta:
                continue
            files = [base + e for e in (".wav", ".dry.wav", ".srt", ".vtt", ".words.json", ".plist")]
            copy = str(meta.get("exportedPath") or "")
            if copy and os.path.splitext(os.path.realpath(copy))[0] == base:
                files.append(copy)
            for p in dict.fromkeys(files):
                if ours(p):
                    trash(p)
        for name in ("Batch", "Converted", "Separated"):
            d = os.path.join(root, name)
            if pro.is_link(d) or not os.path.isdir(d):
                continue
            for f in os.listdir(d):
                p = os.path.join(d, f)
                if name == "Batch" and re.fullmatch(STAMP, f) and os.path.isdir(p) and not pro.is_link(p):
                    _unlink_junctions(p)
                    trash(p)
                elif name != "Batch" and f.lower().endswith(AUDIO) and ours(p):
                    trash(p)
            if not os.listdir(d):
                os.rmdir(d)
        self.emit("history", self.history.all())

    def op_privacy_reset(self):
        """Every consent the app keeps: each network feature asks again."""
        self.bridge.stop()
        values = {"edgeConsent": False, "bridgeConsent": False}
        if self.settings["engine"] == "edge":
            values["engine"] = "omnivoice"
        self.op_settings_set(values)
        trusted = read_json(self.plugins.trust_path, {})
        if trusted:
            write_json(self.plugins.trust_path, {k: dict(v, network=False) for k, v in trusted.items()})
        self.emit("plugins", self.plugins.view())
        self.emit("bridge", self.bridge.view())

    def op_privacy_wipe(self):
        """Delete all app data: the app's folder goes to the Trash and the app quits. Recordings and the shared model folder stay."""
        self._idle_or_refuse()
        self.bridge.stop()
        self.api.stop()
        self.engine.kill()
        self.wiped = True
        left = self.sweep(APP_DATA)
        if left:
            self.wiped = False
            raise ValueError(self._left(left))
        self.jobs.items.clear()
        threading.Timer(0.7, self.quit).start()

    def _left(self, names):
        self.log("Not moved to the Trash: " + ", ".join(names))
        return "Some files could not be moved to the Trash. Close other programs that use them and try again."

    def sweep(self, names):
        """Moves these entries of the app's folder to the Trash; returns the ones that would not go."""
        keep = [os.path.realpath(p) for p in (M.hub_cache(self.settings), outputs(self.settings))]
        left = []
        for name in names:
            p = os.path.join(support(), name)
            real = os.path.realpath(p)
            if not os.path.lexists(p) or pro.is_link(p) or any(k == real or k.startswith(real + os.sep) for k in keep):
                continue
            try:
                _unlink_junctions(p)
                trash(p)
            except OSError:
                left.append(name)
        return left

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
