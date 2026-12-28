"""The Python environment the engines run in, and how the app installs it.

The app itself is small (a window, a server, numpy). Everything heavy — PyTorch, OmniVoice, VoxCPM2, Whisper, RVC — lives in
an environment of its own that the Setup page installs, as on a Mac: uv from astral.sh (a pinned version, checked by its
SHA-256), Python 3.12, the pinned packages of requirements.txt. Nothing on the computer outside that folder changes.
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import zipfile

from store import ROOT, SOURCES, WINDOWS, folder, read_json, support, write_json

NO_WINDOW = {"creationflags": 0x08000000} if WINDOWS else {}
FROZEN = bool(getattr(sys, "frozen", False))
REQ = os.path.join(ROOT, "desktop")
PYTHON, TORCH = "3.12", "2.8.0"
UV_VERSION = "0.13.9"
UV = {
    "windows": ("uv-x86_64-pc-windows-msvc.zip", "edd61f7f5728a56cc62455386661860bdfc7bab65872f39b0c25bdcc1d8e1beb", 15567875),
    "linux": ("uv-x86_64-unknown-linux-gnu.tar.gz", "a7fbaff2b9a271d85c1bdb540941090fd1ce011797b4abeb48e4dcd39c2471d5", 17068176),
    "linux-arm": ("uv-aarch64-unknown-linux-gnu.tar.gz", "0797542018e541a9288855df555c8077eed06f7a47d206362030480e8ecc9f3d", 16120245),
}
DISK_GB = {"cuda": 9.5, "cpu": 4.0}


# ------------------------------------------------------------------------------------------------ child processes
_job = None


def _job_object():
    """Windows: a job that ends every child when the app is gone, however it went (a crash included)."""
    global _job
    if _job is None:
        import ctypes
        from ctypes import wintypes as w

        class Basic(ctypes.Structure):
            _fields_ = [("a", ctypes.c_int64), ("b", ctypes.c_int64), ("LimitFlags", w.DWORD), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                        ("e", w.DWORD), ("f", ctypes.c_size_t), ("g", w.DWORD), ("h", w.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("Basic", Basic), ("io", ctypes.c_uint64 * 6), ("m", ctypes.c_size_t * 4)]
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateJobObjectW.restype = w.HANDLE
        k.CreateJobObjectW.argtypes = [w.LPVOID, w.LPCWSTR]
        k.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, w.LPVOID, w.DWORD]
        k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
        h = k.CreateJobObjectW(None, None)
        info = Extended()
        info.Basic.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        k.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info))
        _job = (k, h)
    return _job


def clean_env(env=None):
    """The environment without what the packed app added for itself: its library folder would break the engines' Python."""
    env = {k: v for k, v in (os.environ if env is None else env).items() if not k.startswith(("_PYI", "_MEI", "PYTHONHOME", "PYTHONPATH", "QT", "QML"))} if FROZEN else dict(os.environ if env is None else env)
    if FROZEN and not WINDOWS:
        before = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if before:
            env["LD_LIBRARY_PATH"] = before
    return env


_starting = threading.Lock()


def popen(args, **kw):
    """subprocess.Popen for the app's own helpers: no console window, and they never outlive the app on Windows."""
    kw["env"] = clean_env(kw.get("env"))
    if not WINDOWS:
        kw.setdefault("start_new_session", True)
    with _starting:
        if WINDOWS and FROZEN:   # children inherit the packed app's DLL folder: theirs must come from their own Python
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            p = subprocess.Popen(args, **NO_WINDOW, **kw)
        finally:
            if WINDOWS and FROZEN:
                ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
    if WINDOWS:
        try:
            k, h = _job_object()
            k.AssignProcessToJobObject(h, int(p._handle))
        except Exception:
            pass
    return p


def kill(p):
    """The process and everything it started."""
    if p is None or p.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **NO_WINDOW)
    else:
        import signal
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    if p.poll() is None:
        p.kill()


# ------------------------------------------------------------------------------------------------ where it is
def home():
    return os.environ.get("CNS_RUNTIME") or os.path.join(support(), "runtime")


def _python_in(d):
    return os.path.join(d, "Scripts", "python.exe") if WINDOWS else os.path.join(d, "bin", "python")


custom = ""   # the user's own interpreter (setting runtimePath); CNS_RUNTIME is stronger


def chosen():
    return custom if custom and not os.environ.get("CNS_RUNTIME") and os.path.isfile(custom) else ""


def env_root(py):
    d = os.path.dirname(py)
    return os.path.dirname(d) if os.path.basename(d).lower() in ("scripts", "bin") else d


def find_python(path):
    """The interpreter of an environment, given as its folder or as the python file itself."""
    path = os.path.abspath(os.path.expanduser(str(path).strip().strip('"')))
    if os.path.isfile(path):
        return path if os.path.basename(path).lower().startswith("python") else ""
    # a conda environment on Windows keeps python.exe in its root
    return next((p for p in (_python_in(path), os.path.join(path, "python.exe" if WINDOWS else "python")) if os.path.isfile(p)), "")


def check(path):
    py = find_python(path)
    if not py:
        raise ValueError("No Python was found there.")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTHON", "VIRTUAL_ENV", "CONDA"))}
    p = popen([py, "-c", "import torch, omnivoice"], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, encoding="utf-8",
              errors="replace", env=env, cwd=support())
    try:
        err = p.communicate(timeout=180)[1]
    except subprocess.TimeoutExpired:
        kill(p)
        raise ValueError("This environment did not answer in time.")
    if p.returncode:
        why = (err.strip().splitlines() or ["?"])[-1]
        raise ValueError("torch and omnivoice could not be imported there: %s" % why[:200])
    return py


def python():
    """The interpreter of the engines. Started from an environment that already has them (a checkout), that one."""
    if chosen():
        return chosen()
    p = _python_in(home())
    if os.path.isfile(p):
        return p
    return p if FROZEN else sys.executable


def wanted():
    h = hashlib.sha256()
    for f in ("requirements.txt", "requirements-nodeps.txt"):
        with open(os.path.join(REQ, f), "rb") as r:
            h.update(r.read().replace(b"\r\n", b"\n"))
    h.update((PYTHON + TORCH).encode())
    return h.hexdigest()[:16]


def ffmpeg():
    """The copy that came with the environment; put into CNS_FFMPEG so that the app's own tools find it."""
    base = os.path.join(env_root(chosen()) if chosen() else home(), "Lib" if WINDOWS else "lib")
    for d, _, files in os.walk(base) if os.path.isdir(base) else ():
        if d.replace("\\", "/").endswith("imageio_ffmpeg/binaries"):
            for f in files:
                if f.startswith("ffmpeg-"):
                    return os.path.join(d, f)
    return None


def has_nvidia():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return False
    try:
        return subprocess.run([exe, "-L"], capture_output=True, timeout=15, **NO_WINDOW).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


class Runtime:
    def __init__(self, app):
        global custom
        custom = app.settings["runtimePath"]
        self.app, self.gpu = app, has_nvidia()
        self.marker = os.path.join(home(), "clonenspeak.json")
        self._use_ffmpeg()

    def _use_ffmpeg(self):
        if not shutil.which("ffmpeg") and not os.environ.get("CNS_FFMPEG"):
            f = ffmpeg()
            if f:
                os.environ["CNS_FFMPEG"] = f

    def view(self):
        """missing | old (the app was updated and wants other packages) | ready."""
        if chosen():
            return {"state": "ready", "build": "cuda" if self.gpu else "cpu", "path": env_root(chosen()), "gpu": self.gpu, "disk_gb": 0, "custom": chosen()}
        m, own = read_json(self.marker, {}), os.path.isfile(_python_in(home()))
        state = "ready" if own and m.get("packages") == wanted() else "old" if own and m else "missing"
        if state == "missing" and own and os.environ.get("CNS_RUNTIME"):   # an environment someone made by hand
            state, m = "ready", {"build": "cuda" if self.gpu else "cpu"}
        if state == "missing" and not FROZEN and not own:   # a developer's checkout run from the finished environment
            import importlib.util
            if importlib.util.find_spec("omnivoice") and importlib.util.find_spec("torch"):
                state, m = "ready", {"build": "cuda" if self.gpu else "cpu"}
        kind = "cuda" if self.gpu else "cpu"
        return {"state": state, "build": m.get("build"), "path": home(), "gpu": self.gpu, "disk_gb": DISK_GB[kind]}

    def ready(self):
        return self.view()["state"] == "ready"

    # ------------------------------------------------------------ install
    def install(self, job, cpu=False):
        if self.app.settings["offline"]:
            raise ValueError("Offline mode is on.")
        if chosen():   # nothing is ever installed into an environment of the user's
            raise ValueError("Go back to the app's own engine first.")
        kind = "cuda" if self.gpu and not cpu else "cpu"
        os.makedirs(home(), exist_ok=True)
        free = shutil.disk_usage(home()).free / 1e9
        if not os.path.isfile(_python_in(home())) and free < DISK_GB[kind] + 1:
            raise RuntimeError("Not enough disk space: %.1f GB needed, %.1f GB free." % (DISK_GB[kind] + 1, free))
        self.app.engine.kill()   # its files are about to change
        job.say("Downloading the installer…")
        uv = self._uv(job)
        py = _python_in(home())
        cache = os.path.join(support(), "uv-cache")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("UV_", "PIP_", "PYTHON", "VIRTUAL_ENV", "CONDA"))}
        env.update(UV_CACHE_DIR=cache, UV_NO_CONFIG="1", UV_PYTHON_INSTALL_DIR=os.path.join(support(), "python"), UV_HTTP_TIMEOUT="120", UV_COMPILE_BYTECODE="1", NO_COLOR="1")
        if not os.path.isfile(py):
            self._run(job, "Installing Python…", [uv, "venv", "--allow-existing", "--python", PYTHON, "--python-preference", "only-managed", home()], env, 0.02, 0.06)
        pip = [uv, "pip", "install", "--python", py]
        index = "cu128" if kind == "cuda" else "cpu"
        # --reinstall-package only when the build changes (processor <-> graphics card): the version number is the same
        change = [] if read_json(self.marker, {}).get("build") in (None, kind) else ["--reinstall-package", "torch", "--reinstall-package", "torchaudio"]
        if os.path.isfile(self.marker):
            os.remove(self.marker)
        self._run(job, "Installing PyTorch…", pip + change + ["torch==" + TORCH, "torchaudio==" + TORCH, "--index-url", "https://download.pytorch.org/whl/" + index], env, 0.06, 0.62)
        self._run(job, "Installing the libraries…", pip + ["-r", os.path.join(REQ, "requirements.txt")], env, 0.62, 0.92)
        self._run(job, "Installing the speech engines…", pip + ["--no-deps", "-r", os.path.join(REQ, "requirements-nodeps.txt")], env, 0.92, 0.95)
        job.say("Checking the engine…")
        p = popen([py, os.path.join(REQ, "engine", "worker_torch.py"), "--once", "hello"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                  errors="replace", env=dict(env, CNS_SOURCES=SOURCES, PYTHONIOENCODING="utf-8", PYTHONUTF8="1"), cwd=support())
        job.on_stop(lambda: kill(p))
        out = p.communicate(timeout=300)[0]
        job.check()
        for line in out.splitlines()[-30:]:
            job.log(line)
        if p.returncode:
            raise RuntimeError("The engine was installed but does not start. Details are in the log.")
        write_json(self.marker, {"packages": wanted(), "build": kind, "installed": int(time.time())})
        shutil.rmtree(cache, ignore_errors=True)
        self._use_ffmpeg()
        self.app.emit("runtime", self.view())
        return {"build": kind}

    def _uv(self, job):
        """The pinned uv, downloaded once."""
        import platform
        name, sha, size = UV["windows" if WINDOWS else "linux-arm" if platform.machine() in ("aarch64", "arm64") else "linux"]
        exe = os.path.join(folder("bin"), "uv-%s%s" % (UV_VERSION, ".exe" if WINDOWS else ""))
        if os.path.isfile(exe):
            return exe
        import cns_engines as eng
        arc = os.path.join(folder("bin"), name)
        eng.download("https://github.com/astral-sh/uv/releases/download/%s/%s" % (UV_VERSION, name), arc, sha, size,
                     lambda e, value=0.0, **_: (job.check(), job.progress(value * 0.02)))
        want, tmp = "uv.exe" if WINDOWS else "uv", exe + ".part"
        if name.endswith(".zip"):
            with zipfile.ZipFile(arc) as z, open(tmp, "wb") as f:
                with z.open(next(n for n in z.namelist() if n.split("/")[-1] == want)) as src:
                    shutil.copyfileobj(src, f)
        else:
            with tarfile.open(arc) as t, open(tmp, "wb") as f:
                shutil.copyfileobj(t.extractfile(next(m for m in t if m.isfile() and m.name.split("/")[-1] == want)), f)
            os.chmod(tmp, 0o755)
        os.replace(tmp, exe)
        os.remove(arc)
        return exe

    def update_ytdlp(self, job):
        """YouTube changes often: its downloader is the one package that must be newer than the app."""
        if chosen():
            raise ValueError("Go back to the app's own engine first.")
        env = {k: v for k, v in os.environ.items() if not k.startswith(("UV_", "PIP_", "PYTHON"))}
        self._run(job, "Updating the YouTube downloader…", [self._uv(job), "pip", "install", "--python", python(), "-U", "yt-dlp"],
                  dict(env, UV_NO_CONFIG="1", NO_COLOR="1"), 0.0, 1.0)
        return {}

    @staticmethod
    def _run(job, title, args, env, lo, hi):
        """uv prints one line per package: the bar creeps from lo to hi, the lines go to the task's log."""
        job.say(title)
        job.progress(lo)
        p = popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=env)
        job.on_stop(lambda: kill(p))
        done, tail = threading.Event(), []

        def creep():   # a 3 GB wheel prints nothing while it downloads
            t0 = time.time()
            while not done.wait(1.0):
                job.progress(lo + (hi - lo) * (1 - 0.985 ** (time.time() - t0)) * 0.95)
        threading.Thread(target=creep, daemon=True).start()
        try:
            for line in p.stdout:
                line = re.sub(r"\x1b\[[0-9;]*m", "", line).rstrip()
                if line:
                    tail.append(line)
                    job.log(line)
            p.wait()
        finally:
            done.set()
        job.check()
        if p.returncode:
            why = next((x for x in reversed(tail) if "error" in x.lower() or "cause" in x.lower()), (tail or [""])[-1])
            raise RuntimeError("%s %s" % (title.rstrip("…") + " failed:", why[:300]))
        job.progress(hi)
