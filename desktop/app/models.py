"""Models on this computer: the shared Hugging Face cache, local folders, LoRA adapters and downloads."""
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request

import runtime
from store import ROOT, SOURCES, folder, read_json, support, write_json

NO_WINDOW = runtime.NO_WINDOW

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


# what Sources/voice-models.json (shared with the Mac app) says about a model; its "id" is kept here as "key"
INFO = ("rank", "family", "ram", "license", "commercial", "languages", "moreLanguages", "does", "strong", "weak", "emotion", "checked", "needs")


def with_voice_models(catalog, models):
    """The catalog with the shared data: the engines' own entries get it added, "more" models are appended.
    A model whose "pc" is null is not offered on this system."""
    out = [dict(c) for c in catalog]
    for v in models:
        pc = v.get("pc") or {}
        if not REPO.match(pc.get("repo") or ""):
            continue
        info = dict({k: v[k] for k in INFO if k in v}, key=v["id"])
        hit = next((c for c in out if c["id"] == pc["repo"]), None)
        if hit:
            hit.update(info)
        elif v.get("family") == "more":
            out.append(dict(info, id=pc["repo"], kind="more", title=v["title"], gb=pc.get("gb") or 0, recommended=False, details=""))
    return out


CATALOG = with_voice_models(CATALOG, read_json(os.path.join(SOURCES, "voice-models.json"), {}).get("models") or [])

BASE = "k2-fsa/OmniVoice"
NOT_OURS = ("mlx", "onnx", "gguf", "tiny-random", "coreml")


def endpoint(settings):
    """huggingface.co or the user's mirror: the only place the token is sent to."""
    e = settings["hfEndpoint"].strip().rstrip("/")
    return e if e.startswith("https://") else "https://huggingface.co"


class _SameHost(urllib.request.HTTPRedirectHandler):
    """urllib repeats every header after a redirect: the token must not travel to another host (or to plain http)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            a, b = urllib.parse.urlsplit(req.full_url), urllib.parse.urlsplit(new.full_url)
            if (a.scheme, a.netloc.lower()) != (b.scheme, b.netloc.lower()):
                new.remove_header("Authorization")
        return new


def fetch_json(url, token=""):
    req = urllib.request.Request(url, headers={"User-Agent": "CloneNSpeak"})
    if token:
        req.add_header("Authorization", "Bearer " + token)
    with urllib.request.build_opener(_SameHost).open(req, timeout=30) as r:
        return json.load(r)


def parse_catalog(found):
    """The API's list -> the adapters and fine-tunes the app can use, Ukrainian ones first (-[OVModels applyCatalog:])."""
    out, seen = [], set()
    for it in found:
        repo = it.get("id") or ""
        if repo in seen or not REPO.match(repo) or any(w in repo.lower() for w in NOT_OURS):
            continue
        files = {s.get("rfilename") for s in it.get("siblings") or []}
        if {"adapter_model.safetensors", "adapter_config.json"} <= files:
            kind = "lora"
        elif {"config.json", "model.safetensors", "tokenizer.json"} <= files:
            kind = "omnivoice"
        else:
            continue
        langs = [t for t in it.get("tags") or [] if len(t) == 2 and t == t.lower()]
        if len(langs) > 30:   # copies of the multilingual base keep all 600+ tags
            langs = ["uk", "multi"]
        seen.add(repo)
        out.append({"id": repo, "kind": kind, "title": repo, "languages": langs, "gated": bool(it.get("gated")), "downloads": int(it.get("downloads") or 0)})
    return sorted(out, key=lambda c: ("uk" not in c["languages"], -c["downloads"]))


def hub_cache(settings):
    if settings["hfCacheDir"]:
        return os.path.expanduser(settings["hfCacheDir"])
    env = os.environ
    if env.get("HF_HUB_CACHE"):
        return os.path.expanduser(env["HF_HUB_CACHE"])
    if env.get("HF_HOME"):
        return os.path.join(os.path.expanduser(env["HF_HOME"]), "hub")
    return os.path.expanduser("~/.cache/huggingface/hub")


def model_folders(settings):
    """Where models are looked for: the chosen folder, Hugging Face's usual cache, every folder downloaded into."""
    extra = [os.path.expanduser(f) for f in settings.get("modelFolders") or [] if isinstance(f, str) and f]
    return list(dict.fromkeys([hub_cache(settings), hub_cache({"hfCacheDir": ""})] + extra))


def find_snapshot(folders, repo, check=None):
    """(the folder, the snapshot) of the first folder that has the repo; a folder that cannot be read is passed over."""
    for f in folders:
        try:
            p = snapshot(f, repo, check)
        except OSError:
            continue
        if p:
            return f, p
    return None, None


def complete(path):
    """A "more" model: every engine lays out its files in its own way, so: weights are there and no download is unfinished."""
    blobs = os.path.join(path, os.pardir, os.pardir, "blobs")
    if os.path.isdir(os.path.normpath(blobs)) and any(n.endswith(".incomplete") for n in os.listdir(os.path.normpath(blobs))):
        return False
    index = read_json(os.path.join(path, "model.safetensors.index.json"), {}).get("weight_map") or {}
    if not all(os.path.isfile(os.path.join(path, n)) for n in set(index.values())):
        return False
    return any(n.endswith((".safetensors", ".pt", ".pth", ".bin", ".ckpt")) and os.path.isfile(os.path.join(d, n)) and os.path.getsize(os.path.join(d, n)) > 0
               for d, _, names in os.walk(path) for n in names)


def snapshot(cache, repo, check=None):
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
        if (check or usable)(p):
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
        self.places_path = os.path.join(support(), "model-places.json")
        self.found, self.catalog_error = [], None

    def refresh_catalog(self):
        url = endpoint(self.settings) + "/api/models?filter=base_model:%s:" + BASE + "&full=true&sort=downloads&limit=200"
        token, found, self.catalog_error = getattr(self.settings, "token", ""), [], None
        for relation in ("adapter", "finetune"):
            try:
                got = fetch_json(url % relation, token)
                found += [x for x in got if isinstance(x, dict)] if isinstance(got, list) else []
            except (OSError, ValueError) as e:
                self.catalog_error = str(getattr(e, "reason", None) or e)[:200]
        if found or not self.catalog_error:
            self.found = parse_catalog(found)

    def catalog(self):
        """Without the ones already in the list of models; "path" when another program has downloaded it."""
        have = {c["id"] for c in CATALOG + self.custom()}
        folders = model_folders(self.settings)
        return [dict(c, path=find_snapshot(folders, c["id"])[1]) for c in self.found if c["id"] not in have]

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

    def places(self):
        """repo -> the folder it was last seen in (not Hugging Face's usual one): to say which disk is missing."""
        got = read_json(self.places_path, {})
        return got if isinstance(got, dict) else {}

    def place(self, repo, where):
        old = self.places()
        new = {k: v for k, v in old.items() if k != repo}
        if where and where != hub_cache({"hfCacheDir": ""}):
            new[repo] = where
        if new != old:
            write_json(self.places_path, new)

    def all(self):
        folders, places, out = model_folders(self.settings), self.places(), []
        for m in CATALOG + self.custom():
            m = dict(m)
            check = complete if m["kind"] == "more" else None
            where = None
            m["path"] = m["id"] if os.path.isabs(m["id"]) and os.path.isdir(m["id"]) else self.local_copy(m.get("local") or [])
            if not m["path"] and REPO.match(m["id"]):
                where, m["path"] = find_snapshot(folders, m["id"], check)
                if m["path"] and not all(find_snapshot(folders, n, complete)[1] for n in m.get("needs") or []):
                    m["path"] = None
                if m["path"]:
                    self.place(m["id"], where)
                elif m["id"] in places and not os.path.isdir(places[m["id"]]):
                    m["offline"] = places[m["id"]]
            m["inCache"] = bool(m["path"] and any(m["path"].startswith(os.path.join(f, "")) for f in folders))
            m["custom"] = not any(c["id"] == m["id"] for c in CATALOG)
            m.pop("local", None)
            out.append(m)
        return out + self.trained()

    def chosen(self, kind):
        """The model used now: the user's pick when it is still installed, else the first installed one."""
        key = {"omnivoice": "ttsModel", "voxcpm2": "voxModel", "asr": "asrModel", "lora": "lora", "voxlora": "voxLora", "more": "moreModel"}[kind]
        want = self.settings[key]
        have = [m for m in self.all() if m["kind"] == kind and m["path"]]
        hit = next((m for m in have if m.get("key" if kind == "more" else "id") == want), None)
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
        name = "models--" + repo.replace("/", "--")
        folders = model_folders(self.settings)
        have = next((f for f in folders if os.path.isdir(os.path.join(f, name))), folders[0])
        check = complete if any(c["id"] == repo and c["kind"] == "more" for c in CATALOG) else None
        return os.path.join(find_snapshot(folders, repo, check)[0] or have, name)

    # ------------------------------------------------------------ download
    def target(self, repo, where=None):
        """The folder a download goes to: the one asked for, else where it was started before, else the default."""
        if where:
            where = os.path.abspath(os.path.expanduser(where))
            if not os.path.isdir(where) or not os.access(where, os.W_OK):
                raise ValueError("The folder cannot be written to. Connect the disk or choose another folder.")
            return where
        before = self.places().get(repo)
        return before if before and os.path.isdir(before) else hub_cache(self.settings)

    def download(self, repo, job, where=None):
        """The model and the repositories it "needs"; `where`: another folder, remembered in modelFolders."""
        if not REPO.match(repo):
            raise ValueError("Not a Hugging Face model")
        entry = next((c for c in CATALOG if c["id"] == repo), {})
        cache = self.target(repo, where)
        folders = model_folders(self.settings)
        if cache not in folders:
            self.settings.update({"modelFolders": list(self.settings.get("modelFolders") or []) + [cache]})
            folders = model_folders(self.settings)
        self.place(repo, cache)
        todo = [repo] + [n for n in entry.get("needs") or [] if not find_snapshot(folders, n, complete)[1]]
        paths = [self.fetch(r, cache, job, i, len(todo)) for i, r in enumerate(todo)]
        kind = "more" if entry.get("kind") == "more" else kind_of(paths[0])
        if not kind:
            raise RuntimeError("This model has no files the app can use (OmniVoice, VoxCPM2, Whisper or a LoRA).")
        self.remember(repo, kind)
        return {"repo": repo, "kind": kind, "path": paths[0]}

    def fetch(self, repo, cache, job, index=0, count=1):
        """Runs fetch.py in a child process so Stop works at once; the finished files stay and the next try goes on."""
        if not REPO.match(repo):
            raise ValueError("Not a Hugging Face model")
        env = dict(os.environ, HF_HUB_CACHE=cache, HF_HUB_DISABLE_TELEMETRY="1", HF_HUB_DISABLE_XET="1",
                   PYTHONIOENCODING="utf-8")
        env.pop("HF_HUB_OFFLINE", None)
        if self.settings["hfEndpoint"].startswith("https://"):
            env["HF_ENDPOINT"] = self.settings["hfEndpoint"]
        token = getattr(self.settings, "token", "")
        if token:   # by environment, not on the command line; huggingface_hub drops it on a redirect to another host
            env["HF_TOKEN"] = token
        elif self.settings["hfEndpoint"].startswith("https://"):   # a login saved by other tools is not for a mirror
            env.pop("HF_TOKEN", None)
            env["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
        p = runtime.popen([runtime.python(), os.path.join(ROOT, "desktop", "app", "fetch.py"), repo], stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8", env=env)
        job.on_stop(lambda: runtime.kill(p))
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
                job.progress((index + e["done"] / e["total"]) / count, done=e["done"], total=e["total"])
            path = e.get("path") or path
        p.wait()
        job.check()
        if token:
            errors = [x.replace(token, "hf_***") for x in errors]
        if p.returncode or not path:
            for line in errors:
                job.log(line)
            raise RuntimeError((errors or ["The download failed."])[-1][:300])
        return path


def training_folder(name):
    return folder("training", name)
