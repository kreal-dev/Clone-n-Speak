"""Audio in and out without macOS: soundfile for what it reads, ffmpeg for the rest (m4a, video, exotic WAV)."""
import os
import shutil
import subprocess
import sys

# sha256 of the DeepFilterNet 0.5.6 release binaries (GitHub publishes no digests for this release)
DFN_SHA = {
    "windows": "75e11fa16445f560cb6b021521ddb89e89270d13b83089705d98776f58fd7915",
    "linux": "70775e251eee44c0f2451a1e833326cf8bcbbe304d3e7cd12851e6fce72ef7da",
    "linux-arm": "14e02a1c0028f3ca0bdf83b62b3336e56ba0556894ef295a95e8573f06557166",
}

def sound():
    """The sounddevice module. On Linux PortAudio may be the copy packed with the app ($CNS_PORTAUDIO) when the system has none."""
    lib = os.environ.get("CNS_PORTAUDIO")
    if lib and os.path.isfile(lib):
        import ctypes.util
        find = ctypes.util.find_library
        ctypes.util.find_library = lambda name: find(name) or (lib if name == "portaudio" else None)
    import sounddevice
    return sounddevice


NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}


def ffmpeg():
    """ffmpeg's path: $CNS_FFMPEG, PATH, else the copy that comes with the imageio-ffmpeg package; None without one."""
    p = os.environ.get("CNS_FFMPEG") or shutil.which("ffmpeg")
    if p:
        return p
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _decode(path, sr=None):
    """float32 (n, channels) and the rate, through ffmpeg."""
    import numpy as np
    exe = ffmpeg()
    if not exe:
        raise RuntimeError("ffmpeg is missing")
    rate = int(sr or 48000)
    p = subprocess.run([exe, "-v", "error", "-nostdin", "-i", str(path), "-vn", "-f", "f32le", "-ac", "2", "-ar", str(rate), "-"],
                       capture_output=True, timeout=600, **NO_WINDOW)
    data = np.frombuffer(p.stdout, dtype="<f4")
    if p.returncode != 0 or not len(data):
        raise RuntimeError((p.stderr.decode("utf-8", "replace").strip() or "no audio in the file")[-200:])
    return data.reshape(-1, 2).copy(), rate


def read(path):
    import soundfile as sf
    try:
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return data, int(sr)
    except Exception:
        return _decode(path)


def read_any(path):
    """Replaces cns_core._read_other: same contract, same error codes."""
    import cns_core as core
    try:
        data, sr = read(path)
    except Exception as e:
        print("cns: could not decode %s: %s" % (os.path.basename(str(path)), e), file=sys.stderr, flush=True)
        core._fail("unsupported", "This file could not be decoded. Install ffmpeg or convert it to WAV first (Audio Tools → Convert).")
    return (data[:, 0] if data.shape[1] == 1 else data), sr


def load_mono(path, sr):
    import cns_core as core
    data, rate = read(path)
    return core.resample(data.mean(axis=1), rate, sr)


FORMATS = {  # id: (extension, ffmpeg arguments, default quality, uses quality)
    "wav": (".wav", ["-c:a", "pcm_s16le"], None),
    "mp3": (".mp3", ["-c:a", "libmp3lame", "-b:a", "{q}k"], 192),
    "m4a": (".m4a", ["-c:a", "aac", "-b:a", "{q}k"], 192),
    "flac": (".flac", ["-c:a", "flac"], None),
    "alac": (".m4a", ["-c:a", "alac"], None),
    "ogg": (".ogg", ["-c:a", "libvorbis", "-q:a", "{q}"], 5),
}


def export(src, dst, fmt, quality=None):
    """Converts src to dst in one of FORMATS; returns dst."""
    ext, args, default = FORMATS[fmt]
    q = default if quality in (None, "", -1) else int(quality)
    exe = ffmpeg()
    if not exe:
        raise RuntimeError("ffmpeg is missing, so only WAV is available.")
    tmp = dst + ".part" + ext
    try:
        p = subprocess.run([exe, "-v", "error", "-nostdin", "-y", "-i", str(src), "-vn"] + [a.format(q=q) for a in args] + [tmp],
                           capture_output=True, timeout=900, **NO_WINDOW)
        if p.returncode != 0:
            raise RuntimeError((p.stderr.decode("utf-8", "replace").strip() or "ffmpeg failed")[-300:])
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return dst


def patch_dfn(dfn):
    """Points cns_dfn at the DeepFilterNet build for this system (the module itself knows only the Mac one)."""
    import platform
    base = "https://github.com/Rikorose/DeepFilterNet/releases/download/v0.5.6/deep-filter-0.5.6-"
    if os.name == "nt":
        name, dfn.SIZE, dfn.SHA256 = "x86_64-pc-windows-msvc.exe", 26912256, DFN_SHA["windows"]
        dfn.BINARY = os.path.join(dfn.bin_dir(), "deep-filter.exe")  # Windows runs a file by its extension
    elif platform.machine().lower() in ("arm64", "aarch64"):
        name, dfn.SIZE, dfn.SHA256 = "aarch64-unknown-linux-gnu", 39238496, DFN_SHA["linux-arm"]
    else:
        name, dfn.SIZE, dfn.SHA256 = "x86_64-unknown-linux-musl", 36417296, DFN_SHA["linux"]
    dfn.URL = base + name
