"""Build check: installs the engines' environment with the app's own installer (processor build) into a temporary profile, then
runs what needs no downloaded model: the engine's hello, the imports of every engine script, the voice engines' sound path.

    python desktop/tools/engine_check.py
"""
import os
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
os.environ["CNS_HOME"] = tempfile.mkdtemp(prefix="cns-engine-")
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
from actions import Actions  # noqa: E402
import runtime  # noqa: E402

app = Actions(lambda kind, data: None)
job = app.jobs.get(app.op_runtime_install(cpu=True))
shown = ""
while job.state in ("queued", "running"):
    if job.status != shown:
        shown = job.status
        print("%3.0f%%  %s" % ((job.value or 0) * 100, shown), flush=True)
    time.sleep(0.5)
print("\n".join(list(job.lines)[-12:]))
print("install:", job.state, job.error or "")
if job.state != "done" or not app.runtime.ready():
    sys.exit(1)
code = """
import sys
sys.path[:0] = [r'%s', r'%s']
import torch, torchaudio, omnivoice, voxcpm, faster_whisper, onnxruntime, faiss, torchcrepe, torchfcpe, webrtcvad, stftpitchshift, yt_dlp, librosa, edge_tts, tensorboard
import vox_engine, vox_train, pro, subtitles, dataset, media
pro.patch_rvc(); pro.patch_train(); pro.patch_seedvc(); pro.patch_youtube(); pro.patch_stems()
import audio_separator.separator
from audio_separator.separator.architectures import mdx_separator, mdxc_separator, demucs_separator
import realtime
print('imports ok, torch', torch.__version__, 'ffmpeg', bool(media.ffmpeg()))
""" % (os.path.join(os.path.dirname(HERE), "engine"), os.path.join(os.path.dirname(os.path.dirname(HERE)), "Sources"))
p = subprocess.run([runtime.python(), "-c", code], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
print(p.stdout[-3000:], p.stderr[-3000:])
if p.returncode:
    sys.exit(1)
if app.plugins.sandbox() == "bwrap":   # the example plugin inside bubblewrap
    import wave
    wav = os.path.join(app.tmp, "a.wav")
    with wave.open(wav, "wb") as w:
        w.setparams((1, 2, 16000, 0, "NONE", ""))
        w.writeframes(b"\x00\x10" * 16000)
    pid = app.op_plugins_install(app.op_plugins_example())
    app.op_plugins_trust(pid, True)
    j = app.jobs.get(app.op_plugins_run(pid, "gain", {"audio": wav}))
    while j.state in ("queued", "running"):
        time.sleep(0.1)
    print("plugin in the sandbox:", j.state, j.error or "", "\n".join(list(j.lines)[-8:]))
    if j.state != "done":
        sys.exit(1)
else:
    print("plugins: no sandbox on this system")
app.shutdown()
print("OK")
os._exit(0)
