"""The voice conversion engines on Windows and Linux: RVC (Applio) and Seed-VC.

The Mac modules in Sources/ do the work (cns_rvc, cns_train, cns_seedvc, cns_engines). This file replaces only what is
macOS in them: afinfo/afconvert, sandbox-exec, process groups, symbolic links and the separate Python environment (here
everything runs in the app's own). Standard library only at import: the app uses it for the state and the downloads.

    python pro.py rvc infer|batch|info|import|fetch|blend        one JSON request on stdin, events on stdout (cns_proto)
    python pro.py train run|review|clean
    python pro.py seedvc convert
    python pro.py youtube fetch
    python pro.py stems separate

A voice model file (.pth) is only ever opened with torch.load(weights_only=True), as on a Mac.
"""
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCES = os.environ.get("CNS_SOURCES") or os.path.join(os.path.dirname(os.path.dirname(HERE)), "Sources")
for _p in (HERE, SOURCES):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import cns_engines as eng  # noqa: E402
import cns_pins as pins  # noqa: E402
import media  # noqa: E402

WINDOWS = os.name == "nt"
NO_WINDOW = media.NO_WINDOW
CORE = ("rvc-core", "rvc-fcpe")
COMPONENTS = [
    {"id": "rvc", "title": "RVC voice conversion", "license": "MIT", "weights": CORE,
     "details": "Turns any recording into another voice, trains such voices and mixes them. Uses Applio."},
    {"id": "rvc-train-40k", "title": "Training base, 40 kHz", "license": "MIT", "weights": ("rvc-train-40k",), "details": "The usual choice for training an RVC voice."},
    {"id": "rvc-train-48k", "title": "Training base, 48 kHz", "license": "MIT", "weights": ("rvc-train-48k",), "details": "For recordings made at 48 kHz."},
    {"id": "rvc-train-32k", "title": "Training base, 32 kHz", "license": "MIT", "weights": ("rvc-train-32k",), "details": "For older or narrow recordings."},
    {"id": "seedvc", "title": "Seed-VC", "license": "GPL-3.0", "weights": (),
     "details": "Converts a recording into a voice you cloned, with no training."},
    {"id": "stems-kim-vocal-2", "title": "Fast (MDX)", "license": "unverified", "weights": (), "stems": "kim-vocal-2",
     "details": "Splits a song into voice and music, faster than Roformer. The author of these weights has published no license."},
    {"id": "stems-htdemucs", "title": "Stems (Demucs)", "license": "MIT", "weights": (), "stems": "htdemucs", "details": "Splits a song into vocals, drums, bass and the rest."},
    {"id": "stems-bs-roformer", "title": "Quality (Roformer)", "license": "unverified", "weights": (), "stems": "bs-roformer",
     "details": "The cleanest split into voice and music. The author of these weights has published no license."},
    {"id": "stems-dereverb-anvuew", "title": "Remove reverb", "license": "unverified", "weights": (), "stems": "dereverb-anvuew",
     "details": "Takes the echo of a room out of a voice. Fine-tuned from a model that has no published license."},
]


# ------------------------------------------------------------------------------------------------ files and downloads
def link(target, path):
    """A folder that shows another one: a junction on Windows (needs no rights), a symbolic link elsewhere."""
    if os.path.lexists(path):
        unlink(path)
    if WINDOWS:
        import _winapi
        _winapi.CreateJunction(os.path.abspath(target), os.path.abspath(path))
    else:
        os.symlink(os.path.relpath(target, os.path.dirname(path)), path)


def is_link(path):
    if os.path.islink(path):
        return True
    try:   # a junction of Windows
        return getattr(os.lstat(path), "st_reparse_tag", 0) == 0xA0000003
    except OSError:
        return False


def unlink(path):
    """Removes a link without touching what it points to, or a real folder of ours."""
    if is_link(path):
        os.rmdir(path) if WINDOWS else os.unlink(path)
    elif os.path.isdir(path):
        shutil.rmtree(path)


def component(cid):
    c = next((c for c in COMPONENTS if c["id"] == cid), None)
    if c is None:
        raise eng.EngineError("Unknown engine component: %s" % cid)
    return c


def files(root, cid):
    """[(where it goes, pin)] of everything a component downloads besides source code."""
    out = [(os.path.join(eng.weights_dir(root), e["path"]), e) for w in component(cid)["weights"] for e in pins.WEIGHTS[w]]
    if component(cid).get("stems"):
        sid = component(cid)["stems"]
        out += [(os.path.join(root, "stems", sid, e["path"]), e) for e in pins.STEMS[sid]]
    if cid == "seedvc":
        out += [(snap, e) for _blob, snap, e, _repo, _rev in eng.seedvc_model_files(root)]
    return out


def marker(root, cid):
    return os.path.join(root, "state", cid + ".json")


def source_version(cid):
    return {"rvc": pins.APPLIO_COMMIT, "seedvc": pins.SEEDVC_COMMIT}.get(cid, "")


def state(root, cid):
    """ready | partial | missing. Sizes are checked, hashes were checked when the files were downloaded."""
    have = [os.path.isfile(p) and os.path.getsize(p) == e["size"] for p, e in files(root, cid)]
    m = eng._read_json(marker(root, cid))
    src = {"rvc": os.path.join(eng.applio_dir(root), "rvc", "infer", "infer.py"), "seedvc": os.path.join(eng.seedvc_dir(root), "seed-vc", "inference.py")}.get(cid)
    if m and m.get("version") == source_version(cid) and all(have) and (src is None or os.path.isfile(src)):
        return "ready"
    return "partial" if any(have) or any(os.path.exists(p + ".part") for p, _ in files(root, cid)) else "missing"


def status(root):
    return [{"id": c["id"], "title": c["title"], "details": c["details"], "license": c["license"], "state": state(root, c["id"]),
             "bytes": sum(e["size"] for _, e in files(root, c["id"]))} for c in COMPONENTS]


def install(root, cid, on_status, on_progress):
    """Downloads what is missing (it resumes), checks every SHA-256 and writes the marker last."""
    say = {"rvc": _install_applio, "seedvc": _install_seedvc}.get(cid)
    with contextlib.suppress(FileNotFoundError):
        os.remove(marker(root, cid))
    todo = files(root, cid)
    total, before = sum(e["size"] for _, e in todo) or 1, 0
    free = shutil.disk_usage(_existing(root)).free
    need = sum(e["size"] for p, e in todo if not os.path.isfile(p))
    if free < need * 1.1 + (200 << 20):
        raise eng.EngineError("Not enough disk space: %.1f GB needed, %.1f GB free." % (need * 1.1 / 1e9, free / 1e9))
    if say:
        say(root, on_status)
    for path, e in todo:
        on_status("Downloading %s…" % os.path.basename(e["path"]))
        eng.download(e["url"], path, e["sha256"], e["size"], lambda event, value=0.0, _b=before, _e=e, **_: on_progress((_b + value * _e["size"]) / total))
        before += e["size"]
        on_progress(before / total)
    if cid == "seedvc":
        for _blob, _snap, _e, repo, rev in eng.seedvc_model_files(root):
            os.makedirs(os.path.join(repo, "refs"), exist_ok=True)
            with open(os.path.join(repo, "refs", "main"), "w") as f:
                f.write(rev)
    eng._atomic_json(marker(root, cid), {"version": source_version(cid)})


def _existing(path):
    while not os.path.exists(path):
        path = os.path.dirname(path)
    return path


def _swap(new, final):
    old = final + ".old"
    unlink(old) if os.path.lexists(old) else None
    if os.path.lexists(final):
        for sub in (("logs",), ("rvc", "models"), ("checkpoints",)):   # the links first, so nothing walks through them
            p = os.path.join(final, *sub)
            if is_link(p):
                unlink(p)
        os.rename(final, old)
    os.rename(new, final)
    shutil.rmtree(old, ignore_errors=True)


def _source(root, name, url, limit, extract, on_status):
    """The pinned source archive of an engine, unpacked into a new folder; every file is checked by its SHA-256."""
    tmp, new = os.path.join(root, name + ".download"), os.path.join(root, name + ".new")
    on_status("Downloading %s…" % name)
    tar = os.path.join(tmp, "source.tar.gz")
    eng.download(url, tar, None, None, None, None, max_bytes=limit)
    shutil.rmtree(new, ignore_errors=True)
    os.makedirs(new)
    extract(tar, new)
    shutil.rmtree(tmp, ignore_errors=True)
    return new


def _install_applio(root, on_status):
    new, train, weights = _source(root, "applio", pins.APPLIO_URL, 200 << 20, eng.extract_applio, on_status), eng.training_dir(root), eng.weights_dir(root)
    os.makedirs(train, exist_ok=True)
    logs = os.path.join(new, "logs")
    for name in os.listdir(logs):   # the silent clips training mixes in; voices being trained live outside applio/
        shutil.rmtree(os.path.join(train, name), ignore_errors=True)
        shutil.move(os.path.join(logs, name), os.path.join(train, name))
    os.rmdir(logs)
    for sub in ("embedders/embedders_custom", "embedders/contentvec", "formant", "pretraineds/custom", "pretraineds/hifi-gan", "predictors"):
        os.makedirs(os.path.join(weights, sub), exist_ok=True)
    shutil.rmtree(os.path.join(new, "rvc", "models"), ignore_errors=True)
    final = eng.applio_dir(root)
    _swap(new, final)
    link(train, os.path.join(final, "logs"))
    link(weights, os.path.join(final, "rvc", "models"))


def _install_seedvc(root, on_status):
    base = eng.seedvc_dir(root)
    os.makedirs(base, exist_ok=True)
    new = _source(base, "seed-vc", pins.SEEDVC_URL, 300 << 20, lambda t, d: eng.extract_pinned(t, d, pins.SEEDVC_FILES, pins.SEEDVC_SIZES), on_status)
    final, hf = os.path.join(base, "seed-vc"), os.path.join(base, "hf", "checkpoints")
    os.makedirs(hf, exist_ok=True)
    _swap(new, final)
    link(hf, os.path.join(final, "checkpoints"))


def remove(root, cid):
    """Deletes an engine's own files. Trained voices (training/) stay."""
    with contextlib.suppress(FileNotFoundError):
        os.remove(marker(root, cid))
    if cid == "rvc":
        final = eng.applio_dir(root)
        for sub in (("logs",), ("rvc", "models")):
            p = os.path.join(final, *sub)
            if is_link(p):
                unlink(p)
        shutil.rmtree(final, ignore_errors=True)
    if cid == "seedvc":
        p = os.path.join(eng.seedvc_dir(root), "seed-vc", "checkpoints")
        if is_link(p):
            unlink(p)
        shutil.rmtree(eng.seedvc_dir(root), ignore_errors=True)
        return
    for path, _ in files(root, cid):
        for p in (path, path + ".part"):
            with contextlib.suppress(FileNotFoundError):
                os.remove(p)


# ------------------------------------------------------------------------------------------------ processes
def kill_tree(p, _sig=None):
    """The child and everything it started (training has loader processes of its own)."""
    if p.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **NO_WINDOW)
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(p.pid, signal.SIGKILL if _sig is None else _sig)


def child_env(root, extra=None):
    """An allowlist, as on a Mac: no tokens and no package index settings reach the engines."""
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TMPDIR", "SYSTEMROOT", "SystemRoot", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA",
                                      "PROGRAMDATA", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "LD_LIBRARY_PATH", "CUDA_VISIBLE_DEVICES")
           if os.environ.get(k)}
    env.update(PYTHONNOUSERSITE="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1", USE_HUB_KERNELS="NO")
    env.update({k: str(v) for k, v in (extra or {}).items()})
    return env


def peak_gb():
    try:
        import torch
        if torch.cuda.is_available():
            return round(torch.cuda.max_memory_reserved() / 1e9, 2)
    except ImportError:
        pass
    return None


# ------------------------------------------------------------------------------------------------ the Mac modules here
def patch_rvc():
    import cns_rvc as rvc

    def probe(path, run=None):
        import soundfile
        try:
            i = soundfile.info(path)
            return {"channels": i.channels, "rate": i.samplerate, "seconds": i.duration, "pcm16": i.format == "WAV" and i.subtype == "PCM_16"}
        except Exception:
            return None
    ffmpeg = media.ffmpeg()
    rvc.probe_audio = probe
    rvc.prepare_input.__defaults__ = (0, probe, rvc._run_quiet)
    rvc._tool = lambda name: ffmpeg if name == "ffmpeg" else None
    rvc._run_quiet = lambda cmd, timeout=900: subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                                                             errors="replace", timeout=timeout, **NO_WINDOW)
    rvc.prepare_input.__defaults__ = (0, probe, rvc._run_quiet)
    rvc.final_output.__defaults__ = (rvc._run_quiet,)
    rvc.peak_gb = peak_gb
    return rvc


def patch_train():
    import cns_train as train
    popen = subprocess.Popen

    def start(*a, **kw):
        kw.update(NO_WINDOW, encoding="utf-8")
        return popen(*a, **kw)
    train._kill_group = kill_tree
    train.run_child.__defaults__ = tuple(start if d is subprocess.Popen else d for d in train.run_child.__defaults__)
    train._engine_paths = lambda req: {"python": sys.executable, "applio": eng.applio_dir(req["root"]), "training": eng.training_dir(req["root"]),
                                       "weights": eng.weights_dir(req["root"])}

    class Trainer(train.Trainer):
        def __init__(self, req):
            super().__init__(req, popen=start, memory=free_vram)
            self.stop_file = os.path.join(self.exp, "stop")
            with contextlib.suppress(FileNotFoundError):
                os.remove(self.stop_file)

        def _env(self):
            os.makedirs(self.tmp, exist_ok=True)
            return child_env(self.req["root"], {
                "APPLIO_LOGS_DIR": self.paths["training"], "APPLIO_ROOT": self.paths["applio"], "APPLIO_CONFIG_DIR": os.path.join(self.tmp, "applio-config"),
                "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PYTHONUNBUFFERED": "1", "MPLCONFIGDIR": self.tmp, "XDG_CACHE_HOME": self.tmp,
                "NUMBA_CACHE_DIR": os.path.join(self.req["root"], "numba-cache"), "TEMP": self.tmp, "TMP": self.tmp, "TMPDIR": self.tmp, "USE_LIBUV": "0"})

        def _should_stop(self):   # a Stop button cannot send SIGTERM on Windows: the app writes this file instead
            return self.stop.is_set() or os.path.exists(self.stop_file) or os.getppid() != self.parent

        def _detect(self):   # after every epoch; the app draws the losses
            super()._detect()
            rows = train.read_epoch_losses(os.path.join(self.exp, "eval"))
            curve = [[self.step_epoch.get(s, self.start_epoch + i + 1), round(mel, 3)] for i, (s, mel, _gen) in enumerate(rows)]
            self.emit.emit("progress", value=self.pm.value, losses=curve[-600:], overtraining=self.detector.report())

        def _argv(self, script_args):
            return [self.paths["python"]] + ([os.path.join(HERE, "applio_run.py")] if WINDOWS else []) + script_args

        def run(self):
            try:
                return super().run()
            finally:
                with contextlib.suppress(FileNotFoundError):
                    os.remove(self.stop_file)
    train.Trainer = Trainer
    train.default_batch = lambda free: train.BATCH_DEFAULT if free is None else 8 if free >= 11 else 4 if free >= 6.5 else 2
    train.BATCH_TIGHT = -1   # its log line speaks of a Mac's memory
    return train


def free_vram():
    try:
        p = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=8, **NO_WINDOW)
        return {"free_gb": int(p.stdout.split()[0]) / 1024}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return {"free_gb": None}


def patch_seedvc():
    import cns_seedvc as seed
    patch_rvc()
    seed.wrap_command = lambda root, cmd, tmp, env=None: [cmd[0], os.path.join(HERE, "seedvc_run.py")] + cmd[2:]

    def env(root, tmp):
        return child_env(root, dict(eng.seedvc_env(root), TEMP=tmp, TMP=tmp, TMPDIR=tmp, NUMBA_CACHE_DIR=os.path.join(root, "numba-cache")))
    seed.child_env = env
    base = seed.build_args

    def args(*a, **kw):
        out = base(*a, **kw)
        try:
            import torch
            out[out.index("--fp16") + 1] = str(torch.cuda.is_available())
        except ImportError:
            pass
        return out
    seed.build_args = args
    if "resource" not in sys.modules:   # cmd_convert reads the peak memory of its child through it
        import types
        r = types.ModuleType("resource")
        r.RUSAGE_CHILDREN, r.RUSAGE_SELF = -1, 0
        r.getrusage = lambda who: types.SimpleNamespace(ru_maxrss=0)
        sys.modules["resource"] = r
    return seed


def patch_youtube():
    import cns_ytdl as yt
    yt.find_ffmpeg = media.ffmpeg
    yt._env = lambda work: child_env("", {"PYTHONSAFEPATH": "1", "TEMP": work, "TMP": work, "TMPDIR": work})
    yt._base = lambda ff: [sys.executable, "-s", "-P", "-m", "yt_dlp", "--ignore-config", "--no-plugin-dirs", "--no-playlist", "--no-exec", "--no-warnings",
                           "--ffmpeg-location", ff]

    def run(argv, timeout, env, cwd=None):
        p = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", env=env, cwd=cwd,
                             start_new_session=not WINDOWS, **NO_WINDOW)
        try:
            out, err = p.communicate(timeout=timeout)
        except BaseException:
            kill_tree(p)
            raise
        return subprocess.CompletedProcess(argv, p.returncode, out, err)
    yt._run = run
    return yt


def patch_stems():
    """audio-separator without three packages it imports and the app's models never use: they need a compiler on some systems."""
    import types
    import cns_stems as stems

    def missing(*a, **kw):
        raise RuntimeError("This separation model needs a package the app does not include.")
    for name, attrs in (("diffq", ("DiffQuantizer", "UniformQuantizer", "restore_quantized_state")), ("onnx2torch", ("convert",)), ("onnx", ("load",))):
        m = types.ModuleType(name)
        for a in attrs:
            setattr(m, a, missing)
        sys.modules.setdefault(name, m)
    return stems


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    what = {"rvc": patch_rvc, "train": patch_train, "seedvc": patch_seedvc, "youtube": patch_youtube, "stems": patch_stems}.get(argv[0] if argv else "")
    if what is None:
        print(__doc__, file=sys.stderr)
        return 2
    os.environ.setdefault("USE_HUB_KERNELS", "NO")
    os.environ["PYTHONDONTWRITEBYTECODE"] = ""   # the Mac module forbids it (sandbox): here every start would compile the libraries again
    module = what()
    root = os.environ.get("CNS_ENGINES_ROOT")
    if root:   # librosa's compiled functions: made once, not for every task
        os.environ.setdefault("NUMBA_CACHE_DIR", os.path.join(root, "numba-cache"))
    if argv[0] == "rvc" and root and os.path.isdir(eng.applio_dir(root)):
        os.chdir(eng.applio_dir(root))   # Applio finds its files relative to its own folder
    return module.main(argv[1:])


if __name__ == "__main__":
    for _s in (sys.stdin, sys.stdout, sys.stderr):
        with contextlib.suppress(Exception):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
