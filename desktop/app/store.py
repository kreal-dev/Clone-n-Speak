"""Where the Windows / Linux app keeps things: folders, settings, voices and finished recordings.

Voices use the Mac app's own format (a folder with meta.plist, reference.wav, prompt.npz, moods/), so a voice folder
copied from a Mac works here as it is, and the other way round. Standard library only.
"""
import datetime
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import threading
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
    "sad": (-0.6, -0.8, -1.0, -0.4, 1.5), "storyteller": (0.7, -0.1, 0.0, -0.2, 1.4),
}

DEFAULTS = {
    "uiLanguage": "system", "theme": "system", "palette": "classic", "voiceId": "", "language": "auto",
    "engine": "omnivoice", "exportFormat": "wav", "exportQuality": -1, "recordLimit": 60, "autoplay": True,
    # OmniVoice
    "numStep": 32, "guidance": 2.0, "speed": 1.0, "tShift": 0.1, "classTemp": 0.0, "posTemp": 5.0, "layerPenalty": 5.0,
    "normalizeText": True, "prepareText": True, "seed": -1, "adaptAccent": True,
    # voice style
    "styleMood": "neutral", "styleIntonation": 0.0, "styleEnergy": 0.0, "stylePitch": 0.0, "styleTone": 0.0,
    "stylePauses": 1.0, "styleVolume": 0.0, "chain": [], "preset": "",
    "designGender": "", "designAge": "", "designPitch": "", "designAccent": "", "designWhisper": False,
    # auto-improve
    "improve": False, "improveAttempts": 3, "improveThreshold": 0.08,
    # VoxCPM2
    "voxMode": "clone", "voxInstruction": "", "voxDesign": "", "voxCfg": 2.0, "voxSteps": 10, "voxRetry": True, "voxLive": True,
    # Edge TTS
    "edgeVoice": "", "edgeConsent": False,
    # models and memory
    "ttsModel": "", "voxModel": "", "asrModel": "", "lora": "", "voxLora": "", "device": "auto", "lowMemory": None,
    "idleUnloadMinutes": 10, "hfCacheDir": "", "hfEndpoint": "", "outputsDir": "", "offline": False,
    "convert": {}, "realtime": {}, "bridgeConsent": False,
    "apiEnabled": False, "apiPort": 18777, "window": None,
}


class Settings:
    def __init__(self):
        self.path = os.path.join(support(), "settings.json")
        self.lock = threading.Lock()
        saved = read_json(self.path, {})
        self.data = dict(DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS})

    def __getitem__(self, k):
        return self.data[k]

    def get(self, k, default=None):
        return self.data.get(k, default)

    def update(self, values):
        """Known keys of the right type only: the page is not trusted with anything else."""
        with self.lock:
            for k, v in values.items():
                if k not in DEFAULTS:
                    continue
                d = DEFAULTS[k]
                if d is not None and v is not None and not (
                        isinstance(v, type(d)) or isinstance(d, float) and isinstance(v, int) and not isinstance(v, bool)
                        or type(d) is int and isinstance(v, float) and v == int(v)):
                    raise ValueError("Bad value for %s" % k)
                self.data[k] = int(v) if type(d) is int and isinstance(v, float) else v
            write_json(self.path, self.data)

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
        return {"style": self.style(), "instruct": ", ".join(tags), "num_step": s["numStep"], "guidance_scale": s["guidance"],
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
VOICE_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")


class Voices:
    def __init__(self):
        self.root = folder("voices")

    def path(self, vid, *parts):
        if not VOICE_ID.match(vid or ""):
            raise ValueError("Bad voice id")
        return os.path.join(self.root, vid, *parts)

    def meta(self, vid):
        with open(self.path(vid, "meta.plist"), "rb") as f:
            return plistlib.load(f)

    def save(self, vid, meta):
        p = self.path(vid, "meta.plist")
        with open(p + ".part", "wb") as f:
            plistlib.dump({k: v for k, v in meta.items() if v is not None}, f)
        os.replace(p + ".part", p)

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
        return {"id": vid, "name": m.get("name") or vid[:8], "refText": m.get("refText") or "", "language": m.get("language"),
                "languageAuto": bool(m.get("languageAuto", m.get("language") is None)), "seconds": round(float(m.get("seconds") or 0), 2),
                "accented": bool(m.get("accented")), "created": m["created"].isoformat() if m.get("created") else "",
                "reference": ref if has else None, "original": os.path.isfile(p("reference.orig.wav")),
                "ready": has and os.path.isfile(p("prompt.npz")), "moods": moods, "design": m.get("design"),
                "stamp": int(os.path.getmtime(ref)) if has else 0,
                "adapted": sorted(f[8:-4] for f in os.listdir(p()) if re.fullmatch(r"adapted-[a-z]{2,3}\.npz", f)),
                "training": {f[8:-5]: read_json(p(f), {}) for f in os.listdir(p()) if re.fullmatch(r"adapted-[a-z]{2,3}\.json", f)}}

    def all(self):
        out = []
        for vid in os.listdir(self.root):
            if VOICE_ID.match(vid) and os.path.isfile(os.path.join(self.root, vid, "meta.plist")):
                try:
                    out.append(self.view(vid))
                except Exception as e:  # one damaged folder must not hide the others
                    print("voice %s was skipped: %s" % (vid, e), file=sys.stderr, flush=True)
        return sorted(out, key=lambda v: v["created"], reverse=True)

    def create(self, name):
        vid = str(uuid.uuid4()).upper()
        os.makedirs(self.path(vid))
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

    def mood_spec(self, vid, mood):
        m = self.view(vid)["moods"].get(mood)
        if not m or not m["refText"]:
            return None
        return {"prompt": self.path(vid, "moods", mood + ".npz"), "audio": m["path"], "ref_text": m["refText"]}

    def import_folder(self, src):
        """A voice folder (or a folder of them) from another computer; returns how many were added."""
        found = [src] if os.path.isfile(os.path.join(src, "meta.plist")) else \
            [os.path.join(src, d) for d in sorted(os.listdir(src)) if os.path.isfile(os.path.join(src, d, "meta.plist"))]
        added = 0
        for d in found:
            vid = os.path.basename(os.path.normpath(d))
            if not VOICE_ID.match(vid):
                vid = str(uuid.uuid4()).upper()
            if os.path.exists(self.path(vid)):
                continue
            shutil.copytree(d, self.path(vid), ignore=shutil.ignore_patterns(".DS_Store"))
            added += 1
        return added


# ---------------------------------------------------------------- finished recordings
class History:
    def __init__(self, settings):
        self.settings = settings

    def new_path(self, text):
        base = re.sub(r"\s+", " ", re.sub(r'[\\/:*?"<>|\x00-\x1f\[\]\u0301]', " ", text)).strip()[:40].strip(" .") or "speech"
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

    def all(self, limit=100):
        root, out = outputs(self.settings), []
        for f in os.listdir(root):
            path = os.path.join(root, f)
            if not f.lower().endswith(".wav") or f.lower().endswith(".dry.wav") or not os.path.isfile(path):
                continue
            m = self.meta(path)
            date = m.get("date") or datetime.datetime.fromtimestamp(os.path.getmtime(path))
            exported = m.get("exportedPath")
            srt = os.path.splitext(path)[0] + ".srt"
            out.append({"path": path, "text": m.get("text") or os.path.splitext(f)[0], "voice": m.get("voice") or "", "voiceId": m.get("voiceId"),
                        "date": date.isoformat(), "seconds": m.get("seconds") or round(wav_seconds(path), 2), "elapsed": m.get("elapsed"),
                        "clarity": m.get("clarity"), "likeness": m.get("likeness"), "problems": m.get("problems") or [],
                        "engine": m.get("engine") or "omnivoice", "mode": m.get("mode"), "instruction": m.get("instruction"),
                        "seed": m.get("seed"), "language": m.get("language"),
                        "exported": exported if exported and os.path.isfile(exported) else None, "srt": srt if os.path.isfile(srt) else None})
        out.sort(key=lambda g: g["date"], reverse=True)
        return out[:limit]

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
