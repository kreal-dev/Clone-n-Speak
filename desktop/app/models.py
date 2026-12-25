"""Models on this computer: the shared Hugging Face cache, local folders, LoRA adapters and downloads."""
import json
import os
import re
import subprocess
import sys

from store import ROOT, folder, read_json, support, write_json

NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}

# id, engine/kind, title, details (English keys for L()), size in GB, recommended, names of a plain local copy
CATALOG = [
    {"id": "k2-fsa/OmniVoice", "kind": "omnivoice", "title": "OmniVoice", "gb": 3.27, "recommended": True, "local": ["OmniVoice", "omnivoice-torch"],
     "details": "The main engine: clones a voice from 3–10 seconds and speaks 600+ languages. About 3 GB of video memory; works on the processor too, slower."},
    {"id": "openbmb/VoxCPM2", "kind": "voxcpm2", "title": "VoxCPM2", "gb": 4.96, "recommended": True, "local": ["VoxCPM2"],
     "details": "Second engine: creates a voice from a description, follows style instructions with a cloned voice, 48 kHz sound, 30 languages. Needs a graphics card with 8 GB."},
    {"id": "mobiuslabsgmbh/faster-whisper-large-v3-turbo", "kind": "asr", "title": "Whisper Large v3 Turbo", "gb": 1.62, "recommended": True,
     "local": ["faster-whisper-large-v3-turbo"],
     "details": "Speech recognition for sample transcripts, clarity checks and subtitles. Runs only while needed."},
    {"id": "Systran/faster-whisper-large-v3", "kind": "asr", "title": "Whisper Large v3", "gb": 3.09, "recommended": False, "local": ["faster-whisper-large-v3"],
     "details": "A little more accurate on difficult recordings, twice as large and slower."},
]
REPO = re.compile(r"^[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.-]{0,95}$")


def hub_cache(settings):
    if settings["hfCacheDir"]:
        return os.path.expanduser(settings["hfCacheDir"])
    env = os.environ
    if env.get("HF_HUB_CACHE"):
        return os.path.expanduser(env["HF_HUB_CACHE"])
    if env.get("HF_HOME"):
        return os.path.join(os.path.expanduser(env["HF_HOME"]), "hub")
    return os.path.expanduser("~/.cache/huggingface/hub")


def snapshot(cache, repo):
    """The newest complete snapshot folder of a repo in the cache, or None."""
    base = os.path.join(cache, "models--" + repo.replace("/", "--"))
    snaps = os.path.join(base, "snapshots")
    if not os.path.isdir(snaps):
        return None
    try:
        with open(os.path.join(base, "refs", "main"), encoding="utf-8") as f:
            names = [f.read().strip()]
    except OSError:
        names = sorted(os.listdir(snaps), key=lambda d: os.path.getmtime(os.path.join(snaps, d)), reverse=True)
    for n in names:
        p = os.path.join(snaps, n)
        if usable(p):
            return p
    return None


def usable(path):
    """The weights are there and are not a broken link of an unfinished download."""
    def has(name):
        p = os.path.join(path, name)
        return os.path.isfile(p) and os.path.getsize(p) > 0
    if not has("config.json"):
        return False
    if arch(path) == "voxcpm2":
        return has("model.safetensors") and (has("audiovae.pth") or has("audiovae.safetensors"))
    if has("model.bin"):
        return has("tokenizer.json")
    return has("model.safetensors") and has("tokenizer.json")


def arch(path):
    return str(read_json(os.path.join(path, "config.json"), {}).get("architecture", "")).lower()


def kind_of(path):
    """What a folder holds: omnivoice | voxcpm2 | asr | lora (OmniVoice) | voxlora, or None."""
    f = lambda n: os.path.isfile(os.path.join(path, n))  # noqa: E731
    if f("adapter_config.json") and f("adapter_model.safetensors"):
        return "lora"
    if f("lora_weights.safetensors") or f("lora_weights.ckpt"):
        return "voxlora"
    if not f("config.json"):
        return None
    if arch(path) == "voxcpm2":
        return "voxcpm2"
    if f("model.bin") and f("tokenizer.json"):
        return "asr"
    return "omnivoice" if f("model.safetensors") else None


class Models:
    def __init__(self, settings):
        self.settings = settings
        self.custom_path = os.path.join(support(), "custom-models.json")

    def local_copy(self, names):
        home = os.environ.get("AI_HOME")
        for root in filter(None, (os.path.join(support(), "models"), os.path.join(home, "models") if home else None)):
            for n in names:
                p = os.path.join(root, n)
                if os.path.isdir(p) and usable(p):
                    return p
        return None

    def custom(self):
        return [c for c in read_json(self.custom_path, []) if isinstance(c, dict) and c.get("id")]

    def trained(self):
        """LoRAs made on the Training page: the last checkpoint of every voice."""
        root, out = os.path.join(support(), "training"), []
        if not os.path.isdir(root):
            return out
        for name in sorted(os.listdir(root)):
            info = read_json(os.path.join(root, name, "info.json"), {})
            for step in sorted((d for d in os.listdir(os.path.join(root, name)) if re.fullmatch(r"step-\d+", d)), reverse=True):
                p = os.path.join(root, name, step)
                if kind_of(p) == "voxlora":
                    out.append({"id": p, "kind": "voxlora", "title": "%s · %d" % (info.get("title") or name, int(step[5:])), "path": p,
                                "trained": True, "gb": 0, "details": ""})
        return out

    def all(self):
        cache, out = hub_cache(self.settings), []
        for m in CATALOG + self.custom():
            m = dict(m)
            m["path"] = m["id"] if os.path.isabs(m["id"]) and os.path.isdir(m["id"]) else \
                self.local_copy(m.get("local") or []) or (snapshot(cache, m["id"]) if REPO.match(m["id"]) else None)
            m["inCache"] = bool(m["path"] and m["path"].startswith(cache))
            m["custom"] = not any(c["id"] == m["id"] for c in CATALOG)
            m.pop("local", None)
            out.append(m)
        return out + self.trained()

    def chosen(self, kind):
        """The model used now: the user's pick when it is still installed, else the first installed one."""
        key = {"omnivoice": "ttsModel", "voxcpm2": "voxModel", "asr": "asrModel", "lora": "lora", "voxlora": "voxLora"}[kind]
        want = self.settings[key]
        have = [m for m in self.all() if m["kind"] == kind and m["path"]]
        hit = next((m for m in have if m["id"] == want), None)
        return hit or (have[0] if have and "lora" not in kind else None)

    def path(self, kind):
        m = self.chosen(kind)
        return m["path"] if m else None

    def add(self, text):
        """A folder, an author/name or a huggingface.co link. Returns the new entry (kind None = known after download)."""
        text = text.strip().strip('"')
        if os.path.isdir(text):
            kind = kind_of(text)
            if not kind:
                raise ValueError("This folder holds no OmniVoice, VoxCPM2, Whisper or LoRA files.")
            entry = {"id": os.path.abspath(text), "kind": kind, "title": os.path.basename(os.path.normpath(text)), "details": "", "gb": 0}
        else:
            m = re.match(r"^(?:https://)?(?:huggingface\.co/)?([^/\s]+/[^/\s?#]+)", text)
            if not m or not REPO.match(m.group(1)):
                raise ValueError("Enter a model as “author/name”, a link, or an existing folder.")
            entry = {"id": m.group(1), "kind": None, "title": m.group(1).split("/")[1], "details": "", "gb": 0}
        items = [c for c in self.custom() if c["id"] != entry["id"]]
        if entry["kind"]:
            write_json(self.custom_path, items + [entry])
        return entry

    def remember(self, repo, kind):
        if any(c["id"] == repo for c in CATALOG):
            return
        write_json(self.custom_path, [c for c in self.custom() if c["id"] != repo] +
                   [{"id": repo, "kind": kind, "title": repo.split("/")[1], "details": "", "gb": 0}])

    def forget(self, mid):
        write_json(self.custom_path, [c for c in self.custom() if c["id"] != mid])

    def cache_folder(self, repo):
        if not REPO.match(repo):
            raise ValueError("Not a Hugging Face model")
        return os.path.join(hub_cache(self.settings), "models--" + repo.replace("/", "--"))

    # ------------------------------------------------------------ download
    def download(self, repo, job):
        """Runs fetch.py in a child process so Stop works at once; the finished files stay and the next try goes on."""
        if not REPO.match(repo):
            raise ValueError("Not a Hugging Face model")
        env = dict(os.environ, HF_HUB_CACHE=hub_cache(self.settings), HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_XET="1",
                   PYTHONIOENCODING="utf-8")
        env.pop("HF_HUB_OFFLINE", None)
        if self.settings["hfEndpoint"].startswith("https://"):
            env["HF_ENDPOINT"] = self.settings["hfEndpoint"]
        p = subprocess.Popen([sys.executable, os.path.join(ROOT, "desktop", "app", "fetch.py"), repo], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env, **NO_WINDOW)
        job.on_stop(p.kill)
        import threading
        errors = []
        threading.Thread(target=lambda: errors.extend(p.stderr.read()[-3000:].splitlines()), daemon=True).start()
        path = None
        for line in p.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("total"):
                job.progress(e["done"] / e["total"], done=e["done"], total=e["total"])
            path = e.get("path") or path
        p.wait()
        job.check()
        if p.returncode or not path:
            for line in errors:
                job.log(line)
            raise RuntimeError((errors or ["The download failed."])[-1][:300])
        kind = kind_of(path)
        if not kind:
            raise RuntimeError("This model has no files the app can use (OmniVoice, VoxCPM2, Whisper or a LoRA).")
        self.remember(repo, kind)
        return {"repo": repo, "kind": kind, "path": path}


def training_folder(name):
    return folder("training", name)
