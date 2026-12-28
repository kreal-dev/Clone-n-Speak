"""Where the Windows / Linux app keeps things: folders, settings, voices and finished recordings.

Voices use the Mac app's own format (a folder with meta.plist, reference.wav, prompt.npz, moods/), so a voice folder
copied from a Mac works here as it is, and the other way round. Standard library only.
"""
import contextlib
import datetime
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import threading
import unicodedata
import uuid
import wave

APP = "CloneNSpeak"
WINDOWS = os.name == "nt"
# packed into one file, the app finds the same folders where it was unpacked (see desktop/clonenspeak.spec)
ROOT = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SOURCES = os.environ.get("CNS_SOURCES") or os.path.join(ROOT, "Sources")
os.environ["CNS_SOURCES"] = SOURCES
RESOURCES = os.path.join(ROOT, "Resources")
ENGINE = os.path.join(ROOT, "desktop", "engine")
sys.path.append(SOURCES)
import cns_pause  # noqa: E402


# ---------------------------------------------------------------- folders
def support():
    """CNS_HOME, else %LOCALAPPDATA%/CloneNSpeak or $XDG_DATA_HOME/clonenspeak."""
    p = os.environ.get("CNS_HOME")
    if p:
        return os.path.abspath(os.path.expanduser(p))
    if WINDOWS:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local"), APP)
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "clonenspeak")


def folder(*parts):
    p = os.path.join(support(), *parts)
    os.makedirs(p, exist_ok=True)
    return p


def music():
    """The user's Music folder, wherever the system keeps it."""
    if os.environ.get("CNS_HOME"):  # a self-contained profile keeps its recordings inside
        return support()
    if WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                return os.path.expandvars(winreg.QueryValueEx(k, "My Music")[0])
        except OSError:
            pass
    else:
        try:
            p = subprocess.run(["xdg-user-dir", "MUSIC"], capture_output=True, text=True, timeout=5).stdout.strip()
            if p and p != os.path.expanduser("~"):
                return p
        except (OSError, subprocess.SubprocessError):
            pass
    return os.path.expanduser("~/Music")


def outputs(settings=None):
    p = (settings or {}).get("outputsDir") or os.path.join(music(), "Clone'n'Speak")
    os.makedirs(p, exist_ok=True)
    return p


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def trash(path):
    """Moves to the Recycle Bin / Trash. Never deletes for good: raises when the system has no trash for this disk."""
    if not os.path.exists(path):
        return
    from send2trash import send2trash
    send2trash(os.path.abspath(path))


def size_of(path):
    if os.path.isfile(path):
        return os.path.getsize(path)
    total = 0
    for base, _, files in os.walk(path):
        for f in files:
            try:
                total += os.lstat(os.path.join(base, f)).st_size
            except OSError:
                pass
    return total


def wav_seconds(path):
    try:
        with wave.open(path, "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except (OSError, wave.Error, EOFError, ZeroDivisionError):
        try:
            import soundfile
            return float(soundfile.info(path).duration)
        except Exception:
            return 0.0


# ---------------------------------------------------------------- settings
MOODS = {  # intonation, energy, pitch, tone, pauses — the table of +[OVSettings moods]
    "neutral": (0.0, 0.0, 0.0, 0.0, 1.0), "calm": (-0.3, -0.5, -0.5, -0.3, 1.3), "cheerful": (0.6, 0.5, 1.0, 0.3, 0.9),
    "energetic": (0.4, 0.9, 0.5, 0.4, 0.8), "serious": (-0.5, 0.1, -1.0, 0.0, 1.1), "warm": (0.2, -0.2, -0.5, -0.6, 1.15),
    "sad": (-0.6, -0.8, -1.0, -0.4, 1.5), "angry": (0.0, 0.0, 0.0, 0.0, 1.0), "scared": (0.0, 0.0, 0.0, 0.0, 1.0),
    "sarcastic": (0.0, 0.0, 0.0, 0.0, 1.0), "storyteller": (0.7, -0.1, 0.0, -0.2, 1.4),
}

DEFAULTS = {
    "uiLanguage": "system", "theme": "system", "palette": "classic", "voiceId": "", "language": "auto",
    "engine": "omnivoice", "exportFormat": "wav", "exportQuality": -1, "fileLoudness": 0, "recordLimit": 60, "autoplay": True,
    # OmniVoice
    "numStep": 32, "guidance": 2.0, "speed": 1.0, "tShift": 0.1, "classTemp": 0.0, "posTemp": 5.0, "layerPenalty": 5.0,
    "normalizeText": True, "prepareText": True, "seed": -1, "adaptAccent": True, "setupAccent": True, "studioSound": True,
    # voice style
    "moodWords": "", "styleMood": "neutral", "styleIntonation": 0.0, "styleEnergy": 0.0, "stylePitch": 0.0, "styleTone": 0.0,
    "stylePauses": 1.0, "styleVolume": 0.0, "chain": [], "preset": "",
    "designGender": "", "designAge": "", "designPitch": "", "designAccent": "", "designWhisper": False,
    # auto-improve
    "improve": False, "improveAttempts": 3, "improveThreshold": 0.08,
    # VoxCPM2
    "voxMode": "clone", "voxInstruction": "", "voxDesign": "", "designedId": "", "voxCfg": 2.0, "voxSteps": 10, "voxRetry": True, "voxLive": True,
    # Edge TTS
    "edgeVoice": "", "edgeConsent": False, "edgeRate": 0, "edgePitch": 0, "edgeVolume": 0,
    "edgeThen": False, "edgeThenKind": "rvc", "edgeThenRvc": "", "edgeThenVoice": "",
    # batch
    "batchOutDir": "", "batchSkip": False,
    # models and memory
    "ttsModel": "", "voxModel": "", "asrModel": "", "lora": "", "voxLora": "", "device": "auto", "lowMemory": None,
    "idleUnloadMinutes": 10, "hfCacheDir": "", "modelFolders": [], "moreModel": "", "moreEmotion": 0.5, "hfEndpoint": "", "runtimePath": "", "outputsDir": "", "offline": False,
    "convert": {}, "realtime": {}, "bridgeConsent": False,
    "apiEnabled": False, "apiPort": 18777, "window": None, "pluginsEnabled": False,
}


def add_emotion(req, mood, words=""):
    """Asks OmniVoice for a mood it can only take from a sample (+[OVSettings addEmotion:mood:])."""
    if mood in ("angry", "scared", "sarcastic"):
        req["emotion"] = mood
    elif mood == "words" and words:
        req["emotion"], req["emotion_words"] = "words", words


def without_mood_layer(style, mood):
    """A voice speaking from its own recording of `mood` gets no sliders of that mood on top (+[OVSettings
    params:overRecordingOfMood:]): a style that is that preset comes back neutral, sliders set otherwise stay."""
    preset = MOODS.get(mood)
    keys = ("intonation", "energy", "pitch", "tone", "pauses")
    if not preset or any(abs(float(style.get(k) or 0) - v) > 0.001 for k, v in zip(keys, preset)):
        return style
    return dict(style, intonation=0.0, energy=0.0, pitch=0.0, tone=0.0, pauses=1.0)


class Settings:
    def __init__(self):
        self.path = os.path.join(support(), "settings.json")
        self.lock = threading.Lock()
        saved = read_json(self.path, {})
        self.data = dict(DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS})
        # the Hugging Face token stays out of `data`, which the page, the events and the local API get to see
        self.token = str(saved.get("hfToken") or "")
        self.data["hfTokenSet"] = bool(self.token)

    def __getitem__(self, k):
        return self.data[k]

    def get(self, k, default=None):
        return self.data.get(k, default)

    def update(self, values):
        """Known keys of the right type only: the page is not trusted with anything else."""
        with self.lock:
            for k, v in values.items():
                if k == "hfToken":
                    if not isinstance(v, str):
                        raise ValueError("Bad value for hfToken")
                    self.token = "".join(v.split())
                    self.data["hfTokenSet"] = bool(self.token)
                    continue
                if k not in DEFAULTS:
                    continue
                d = DEFAULTS[k]
                if d is not None and v is not None and not (
                        isinstance(v, type(d)) or isinstance(d, float) and isinstance(v, int) and not isinstance(v, bool)
                        or type(d) is int and isinstance(v, float) and v == int(v)):
                    raise ValueError("Bad value for %s" % k)
                self.data[k] = int(v) if type(d) is int and isinstance(v, float) else v
            saved = {k: v for k, v in self.data.items() if k != "hfTokenSet"}
            write_json(self.path, dict(saved, hfToken=self.token) if self.token else saved)

    def apply_mood(self, mood):
        i, e, p, t, pause = MOODS[mood]
        self.update({"styleMood": mood, "styleIntonation": i, "styleEnergy": e, "stylePitch": p, "styleTone": t, "stylePauses": pause})

    def style(self):
        return {k: self["style" + k.capitalize()] for k in ("intonation", "energy", "pitch", "tone", "pauses", "volume")}

    def params(self):
        """Generation parameters of a synth request (+[OVSettings generationParams])."""
        s = self
        tags = [s[k] for k in ("designGender", "designAge", "designPitch", "designAccent") if s[k]]
        if s["designWhisper"]:
            tags.append("whisper")
        extra = {"loudness": s["fileLoudness"]} if s["fileLoudness"] else {}  # no key at all for "as is"
        return {**extra, "style": self.style(), "instruct": ", ".join(tags), "num_step": s["numStep"], "guidance_scale": s["guidance"],
                "speed": s["speed"], "t_shift": s["tShift"], "class_temperature": s["classTemp"],
                "position_temperature": s["posTemp"], "layer_penalty_factor": s["layerPenalty"],
                "normalize_text": s["normalizeText"], "prepare_text": s["prepareText"], "seed": s["seed"]}

    def ui_language(self):
        if self["uiLanguage"] in ("en", "ru"):
            return self["uiLanguage"]
        code = ""
        if WINDOWS:
            try:
                import ctypes
                import locale
                code = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
            except (AttributeError, OSError):
                pass
        code = code or os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
        return "ru" if code[:2] in ("ru", "uk", "be", "kk") else "en"


# ---------------------------------------------------------------- voices
VOICE_ID = re.compile(r"^[A-Za-z0-9-]{8,64}\Z")
# How a voice folder is named: the same rules as Sources/OVVoiceNames.h. Lengths are in code points, the name is NFC.
FOLDER_LIMIT = 60
DEVICES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {p + d for p in ("COM", "LPT") for d in "0123456789\u00b9\u00b2\u00b3"}


def folder_base(name):
    """The folder name a voice called `name` asks for."""
    s = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 or ord(c) == 127 else c for c in unicodedata.normalize("NFC", name or ""))
    r = s.lstrip(" .")[:FOLDER_LIMIT].rstrip(" .")
    if not r:
        return "Voice"
    stem = r.split(".")[0].rstrip(" ")
    if stem.upper() in DEVICES:
        r = (stem + "_" + r[len(stem):])[:FOLDER_LIMIT].rstrip(" .")
    return r


def folder_numbered(base, n):
    suffix = " %d" % n
    return base[:FOLDER_LIMIT - len(suffix)].rstrip(" .") + suffix


def folder_key(name):
    """Two names with one key are one name (Mac and Windows ignore case)."""
    return unicodedata.normalize("NFC", name).lower()


def folder_name(name, taken):
    """`taken`: folder_key of everything else in the voices folder."""
    base, n = folder_base(name), 2
    r = base
    while folder_key(r) in taken:
        r, n = folder_numbered(base, n), n + 1
    return r


def folder_ok(current, name, taken):
    """Whether `current` may stay: the name itself, or a numbered one while the name itself is taken."""
    base = folder_base(name)
    if current == base:
        return True
    m = re.search(r" ([0-9]{1,6})\Z", current)
    return bool(m) and int(m[1]) >= 2 and current == folder_numbered(base, int(m[1])) and folder_key(base) in taken


def old_id(name):
    """A folder of an earlier version: named by the id itself, no "id" in meta.plist."""
    return bool(re.match(r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\Z", name))


def voice_id(meta):
    v = meta.get("id")
    return v if isinstance(v, str) and VOICE_ID.match(v) else None


def read_meta(d):
    try:
        with open(os.path.join(d, "meta.plist"), "rb") as f:
            m = plistlib.load(f)
        return m if isinstance(m, dict) else None
    except Exception:  # missing or damaged
        return None


def write_meta(d, meta):
    p = os.path.join(d, "meta.plist")
    with open(p + ".part", "wb") as f:
        plistlib.dump({k: v for k, v in meta.items() if v is not None}, f)
    os.replace(p + ".part", p)


def file_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


class Voices:
    """A voice folder is named after the voice; the id lives in meta.plist."""

    def __init__(self):
        self.root = folder("voices")
        self.folders = {}                 # id -> folder name
        self.holds = 0                    # operations outside the task list that are using voice files
        self.busy = lambda: False         # a task is reading voice files: no renames
        self.lock = threading.RLock()

    def leaves(self):
        """What lies in the voices folder; it is made again when someone moved it away while the app was open."""
        os.makedirs(self.root, exist_ok=True)
        return os.listdir(self.root)

    def scan(self):
        """[(id, folder name, meta)]. A folder with no id, or with the id another one holds, gets a new one (-[OVVoices scan])."""
        with self.lock:
            metas = {}
            for name in sorted(self.leaves()):
                meta = None if name.startswith(".") else read_meta(os.path.join(self.root, name))
                if meta is not None:
                    metas[name] = meta
            ids, taken = {}, set()
            for first in (True, False):  # first the folder that held the id until now, then the rest
                for name, meta in metas.items():
                    vid = voice_id(meta)
                    if name in ids or not vid or vid in taken or first and self.folders.get(vid) != name:
                        continue
                    ids[name] = vid
                    taken.add(vid)
            for name, meta in metas.items():
                if name not in ids:
                    ids[name] = name if "id" not in meta and old_id(name) and name not in taken else str(uuid.uuid4()).upper()
                    taken.add(ids[name])
            for name, meta in metas.items():
                if meta.get("id") != ids[name]:  # before any rename: a folder found half-way still knows its id
                    meta["id"] = ids[name]
                    try:
                        write_meta(os.path.join(self.root, name), meta)
                    except OSError as e:
                        print("voice %s: %s" % (name, e), file=sys.stderr, flush=True)
            self.folders = {vid: name for name, vid in ids.items()}
            return [(ids[name], name, meta) for name, meta in metas.items()]

    def path(self, vid, *parts):
        if not VOICE_ID.match(vid or ""):
            raise ValueError("Bad voice id")
        d = self.folders.get(vid)
        if d is None or not os.path.isdir(os.path.join(self.root, d)):
            self.scan()
            d = self.folders.get(vid, vid)
        return os.path.join(self.root, d, *parts)

    def taken(self, but=None):
        return {folder_key(n) for n in self.leaves() if n != but}

    def tidy(self):
        """Renames folders to the names of their voices; True when any moved. One that cannot be renamed stays for next time."""
        with self.lock:
            done = False
            if self.holds or self.busy():
                return done
            for vid, now, meta in sorted(self.scan(), key=lambda e: str(e[2].get("created", ""))):  # oldest: no number
                if not meta.get("name") or folder_ok(now, str(meta["name"]), self.taken(now)):
                    continue
                if (read_meta(os.path.join(self.root, now)) or {}).get("id") != vid:  # an id not on disk would be lost
                    continue
                leaf = folder_name(str(meta["name"]), self.taken(now))
                src, dst = os.path.join(self.root, now), os.path.join(self.root, leaf)
                try:
                    if os.path.lexists(dst) and not os.path.samefile(src, dst):  # POSIX would replace an empty folder
                        continue
                    os.rename(src, dst)
                except OSError:  # open in another program
                    continue
                self.folders[vid], done = leaf, True
            return done

    @contextlib.contextmanager
    def held(self):
        """No renames while the block runs."""
        with self.lock:
            self.holds += 1
        try:
            yield
        finally:
            with self.lock:
                self.holds -= 1

    def snapshot(self):
        """folder path -> id, taken when a task is made."""
        return {os.path.join(self.root, d): vid for vid, d in list(self.folders.items())}

    def relocate(self, value, then):
        """A request made when the folders were as in `then` (a retry), pointed at them as they are named now."""
        if isinstance(value, dict):
            return {k: self.relocate(v, then) for k, v in value.items()}
        if isinstance(value, list):
            return [self.relocate(v, then) for v in value]
        if isinstance(value, str):
            for old, vid in then.items():
                if (value == old or value.startswith(old + os.sep)) and vid in self.folders:
                    return os.path.join(self.root, self.folders[vid]) + value[len(old):]
        return value

    def meta(self, vid):
        with open(self.path(vid, "meta.plist"), "rb") as f:
            return plistlib.load(f)

    def save(self, vid, meta):
        write_meta(self.path(vid), dict(meta, id=vid))

    def edit(self, vid, **changes):
        m = self.meta(vid)
        m.update(changes)
        self.save(vid, m)
        return m

    def view(self, vid):
        m, p = self.meta(vid), lambda *a: self.path(vid, *a)
        ref, moods = p("reference.wav"), {}
        for mood, info in (m.get("moods") or {}).items():
            wav = p("moods", mood + ".wav")
            if mood in MOODS and os.path.isfile(wav):
                moods[mood] = {"seconds": round(float(info.get("seconds") or 0), 2), "refText": info.get("refText") or "",
                               "ready": os.path.isfile(p("moods", mood + ".npz")), "path": wav}
        has = os.path.isfile(ref)
        studio = self.studio(vid)
        return {"id": vid, "folder": p(), "name": m.get("name") or vid[:8], "refText": m.get("refText") or "", "language": m.get("language"),
                "languageAuto": bool(m.get("languageAuto", m.get("language") is None)), "seconds": round(float(m.get("seconds") or 0), 2),
                "accented": bool(m.get("accented")), "created": m["created"].isoformat() if m.get("created") else "",
                "reference": ref if has else None, "original": os.path.isfile(p("reference.orig.wav")),
                "ready": has and os.path.isfile(p("prompt.npz")), "moods": moods, "studio": studio, "design": m.get("design"),
                "stamp": int(os.path.getmtime(ref)) if has else 0,
                "adapted": sorted(f[8:-4] for f in os.listdir(p()) if re.fullmatch(r"adapted-[a-z]{2,3}\.npz", f)),
                "training": {f[8:-5]: read_json(p(f), {}) for f in os.listdir(p()) if re.fullmatch(r"adapted-[a-z]{2,3}\.json", f)}}

    def studio(self, vid):
        """What studio sound did to the sample (-[OVVoice studio]): {done, before, after}, or None."""
        ref = self.path(vid, "reference.wav")
        mark = read_json(self.path(vid, "studio.json"), {})
        report = mark.get("report") if isinstance(mark, dict) else None
        if not isinstance(report, dict) or not os.path.isfile(ref) or os.path.getsize(ref) != mark.get("size"):
            return None
        before, after = (self.path(vid, "reference.orig.wav"), ref) if mark.get("inplace") else (ref, self.path(vid, "studio.wav"))
        done = [k for k in ("noise", "hum", "silence", "volume", "tone") if report.get(k)]
        if not done or not os.path.isfile(before) or not os.path.isfile(after):
            return None
        return {"done": done, "before": before, "after": after}

    def all(self):
        out = []
        for vid, name, _ in self.scan():
            try:
                out.append(self.view(vid))
            except Exception as e:  # one damaged folder must not hide the others
                print("voice %s was skipped: %s" % (name, e), file=sys.stderr, flush=True)
        return sorted(out, key=lambda v: v["created"], reverse=True)

    def create(self, name):
        vid = str(uuid.uuid4()).upper()
        with self.lock:
            leaf = folder_name(name[:80] or "Voice", self.taken())
            os.mkdir(os.path.join(self.root, leaf))
            self.folders[vid] = leaf
            # under the same lock: a scan in between would not see a folder without meta.plist
            self.save(vid, {"name": name[:80] or "Voice", "refText": "", "seconds": 0.0, "languageAuto": True,
                            "created": datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)})
        return vid

    def forget_adaptations(self, vid):
        for f in os.listdir(self.path(vid)):
            if f.startswith("adapted-"):
                os.remove(self.path(vid, f))

    def spec(self, vid, language=None, adapt=True):
        """The worker's voice spec (-[OVVoice workerSpecForLanguage:])."""
        v = self.view(vid)
        spec = {"prompt": self.path(vid, "prompt.npz"), "audio": self.path(vid, "reference.wav"), "ref_text": v["refText"]}
        if not language or not v["language"]:
            return spec
        npz = self.path(vid, "adapted-%s.npz" % language)
        trained = os.path.isfile(npz) and (v["training"].get(language) or {}).get("trained")
        if trained or adapt and (language != v["language"] or v["accented"]):
            spec["adapt_prompt"], spec["adapt_name"] = npz, language
        return spec

    def mood_spec(self, vid, mood, language=None, adapt=True):
        m = self.view(vid)["moods"].get(mood)
        if not m or not m["refText"]:
            return None
        spec = {"prompt": self.path(vid, "moods", mood + ".npz"), "audio": m["path"], "ref_text": m["refText"]}
        own = self.spec(vid, language, adapt)
        if "adapt_prompt" in own:  # another language: a narrator reads in this mood and takes the recording's voice
            spec.update(adapt_prompt=own["adapt_prompt"], adapt_name=own["adapt_name"], mood=mood, base_audio=own["audio"])
        return spec

    def import_folder(self, src):
        """A voice folder (or a folder of them) from another computer; returns how many were added."""
        found = [src] if os.path.isfile(os.path.join(src, "meta.plist")) else \
            [os.path.join(src, d) for d in sorted(os.listdir(src)) if os.path.isfile(os.path.join(src, d, "meta.plist"))]
        added = 0
        for d in found:
            meta = read_meta(d)
            if meta is None:
                continue
            leaf = os.path.basename(os.path.normpath(d))
            own = voice_id(meta) or (leaf if old_id(leaf) else None)
            name, sample = str(meta.get("name") or leaf), file_bytes(os.path.join(d, "reference.wav"))
            with self.lock:
                here = self.scan()
                # already here: the same sample under the same name (and the same id, when it has one)
                if any((not own or v == own) and str(m.get("name") or f) == name
                       and file_bytes(os.path.join(self.root, f, "reference.wav")) == sample for v, f, m in here):
                    continue
                vid = own if own and own not in self.folders else str(uuid.uuid4()).upper()
                # built next to the voices folder and moved in whole: a half-copied voice never shows up in the list
                tmp = os.path.join(os.path.dirname(self.root), "voice-import-" + uuid.uuid4().hex)
                shutil.copytree(d, tmp, ignore=shutil.ignore_patterns(".DS_Store"))
                write_meta(tmp, dict(meta, id=vid))
                target = folder_name(name, self.taken())
                os.rename(tmp, os.path.join(self.root, target))
                self.folders[vid] = target
            added += 1
        return added


# ---------------------------------------------------------------- finished recordings
class History:
    def __init__(self, settings):
        self.settings = settings

    def new_path(self, text):
        base = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f\[\]\u0301]', " ", cns_pause.strip(text))).strip()[:40].strip(" .") or "speech"
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H.%M.%S")
        root, n = outputs(self.settings), 1
        path = os.path.join(root, "%s %s.wav" % (stamp, base))
        while os.path.exists(path):
            n += 1
            path = os.path.join(root, "%s %s %d.wav" % (stamp, base, n))
        return path

    def record(self, path, meta):
        meta = {k: v for k, v in dict(meta, date=datetime.datetime.now().replace(microsecond=0)).items() if v is not None}
        with open(os.path.splitext(path)[0] + ".plist", "wb") as f:
            plistlib.dump(meta, f)

    def meta(self, path):
        try:
            with open(os.path.splitext(path)[0] + ".plist", "rb") as f:
                return plistlib.load(f)
        except Exception:
            return {}

    def attach(self, path, **values):
        m = self.meta(path)
        m.update(values)
        with open(os.path.splitext(path)[0] + ".plist", "wb") as f:
            plistlib.dump(m, f)

    def all(self, limit=40, offset=0):
        """Newest first. One screenful goes with every change; the page asks for older takes itself."""
        root, out = outputs(self.settings), []
        for f in os.listdir(root):
            path = os.path.join(root, f)
            if not f.lower().endswith(".wav") or f.lower().endswith(".dry.wav") or not os.path.isfile(path):
                continue
            m = self.meta(path)
            date = m.get("date") or datetime.datetime.fromtimestamp(os.path.getmtime(path))
            exported = m.get("exportedPath")
            srt, dry = os.path.splitext(path)[0] + ".srt", os.path.splitext(path)[0] + ".dry.wav"
            if not os.path.isfile(dry):
                dry = m.get("originalPath")   # a history brought from a Mac may keep it elsewhere
            out.append({"dry": dry if dry and os.path.isfile(dry) else None, "path": path, "text": m.get("text") or os.path.splitext(f)[0], "voice": m.get("voice") or "", "voiceId": m.get("voiceId"),
                        "date": date.isoformat(), "seconds": m.get("seconds") or round(wav_seconds(path), 2), "elapsed": m.get("elapsed"),
                        "clarity": m.get("clarity"), "likeness": m.get("likeness"), "problems": m.get("problems") or [],
                        "engine": m.get("engine") or "omnivoice", "mode": m.get("mode"), "instruction": m.get("instruction"),
                        "seed": m.get("seed"), "language": m.get("language"),
                        "exported": exported if exported and os.path.isfile(exported) else None, "srt": srt if os.path.isfile(srt) else None})
        out.sort(key=lambda g: g["date"], reverse=True)
        return out[offset:offset + limit]

    def remove(self, path):
        root = os.path.realpath(outputs(self.settings))
        if os.path.dirname(os.path.realpath(path)) != root:
            raise ValueError("Not a recording of this app")
        base, m = os.path.splitext(path)[0], self.meta(path)
        for p in {path, m.get("exportedPath"), base + ".dry.wav", base + ".srt", base + ".vtt", base + ".words.json", base + ".plist"}:
            if p and os.path.isfile(p):
                trash(p)


# ---------------------------------------------------------------- interface strings of the Mac app
_PAIR = re.compile(r'"((?:[^"\\]|\\.)*)"\s*=\s*"((?:[^"\\]|\\.)*)"\s*;')
# The same sentences, said about this computer. Order matters.
_RU = [("на этом Mac", "на этом компьютере"), ("На этом Mac", "На этом компьютере"), ("этого Mac", "этого компьютера"),
       ("этом Mac", "этом компьютере"), ("Этот Mac", "Этот компьютер"), ("этот Mac", "этот компьютер"), ("вашего Mac", "вашего компьютера"),
       ("вашем Mac", "вашем компьютере"), ("ваш Mac", "ваш компьютер"), ("кеш в Finder", "папку кеша"), ("в Finder", "в папке"),
       ("настройку macOS", "настройку системы"), ("⌘", "Ctrl+")]
_EN = [("this Mac", "this computer"), ("This Mac", "This computer"), ("your Mac", "your computer"), ("in Finder", "in folder"),
       ("follows macOS", "follows the system"), ("⌘", "Ctrl+")]


def _unescape(s):
    return re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), s)


def strings(lang):
    """English key -> what to show. Russian comes from the Mac app's tables plus ui/ru.json for what is new here."""
    pairs = {}
    ru = os.path.join(RESOURCES, "ru.lproj")
    files = [os.path.join(ru, "Localizable.strings")] + sorted(
        os.path.join(ru, "fragments", f) for f in os.listdir(os.path.join(ru, "fragments")))
    for path in files:
        with open(path, encoding="utf-8") as f:
            for k, v in _PAIR.findall(f.read()):
                pairs[_unescape(k)] = _unescape(v)
    if lang != "ru":
        pairs = {k: k for k in pairs}
    out = {}
    for k, v in pairs.items():
        for a, b in (_RU if lang == "ru" else _EN):
            v = v.replace(a, b)
        if v != k:
            out[k] = v
    if lang == "ru":
        out.update(read_json(os.path.join(ROOT, "desktop", "ui", "ru.json"), {}))
    return out
