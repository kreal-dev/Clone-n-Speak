"""Build check: installs the engines' environment with the app's own installer (processor build) into a temporary profile, then
runs what needs no downloaded model: the engine's hello, the imports of every engine script, the voice engines' sound path.

    python desktop/tools/engine_check.py [--speech]

--speech also downloads OmniVoice and Seed-VC (about 5 GB; HF_HUB_CACHE and CNS_ENGINES_ROOT keep them between runs) and
speaks English with a Russian test voice (the narrator ru-m, no living person), through the English narrator and Seed-VC.
It is given 9 minutes; a runner too slow for that gets a warning, not a failed build. Anything else that goes wrong fails.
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
app.settings.update({"setupAccent": False, "uiLanguage": "en"})   # Seed-VC only when the speech check asks for it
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
import vox_engine, vox_train, pro, media, cns_vox, cns_subtitles, cns_dataset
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

class TooSlow(Exception):
    pass


def wait(jid, deadline, what):
    j, said = app.jobs.get(jid), set()
    while j.state in ("queued", "running"):
        if j.status and j.status not in said:
            said.add(j.status)
            print("%s: %s" % (what, j.status), flush=True)
        if time.time() > deadline:
            app.jobs.stop(jid)
            raise TooSlow(what)
        time.sleep(0.2)
    if j.state != "done":
        raise RuntimeError("%s: %s %s\n%s" % (what, j.state, j.error or "", "\n".join(list(j.lines)[-20:])))
    return j.result, said


def speech(minutes=9):
    deadline = time.time() + minutes * 60
    app.settings.update({"numStep": 8, "autoplay": False, "improve": False})
    wait(app.op_models_download("k2-fsa/OmniVoice"), deadline, "OmniVoice")
    jid = app.op_engines_install("seedvc")
    if jid:
        wait(jid, deadline, "Seed-VC")
    narrator = os.path.join(os.path.dirname(os.path.dirname(HERE)), "Sources", "narrators", "ru-m")
    vid = app.op_voices_create("Test voice")
    app.op_voices_sample(vid, narrator + ".wav")
    with open(narrator + ".txt", encoding="utf-8") as f:
        text = f.read().strip()
    wait(app.op_voices_clone(vid, text, "ru", preview=False), deadline, "clone")
    req = app.synth_request("The weather is nice today.", vid, "en", "omnivoice")
    if not req.get("native"):
        raise RuntimeError("the request does not go through a narrator")
    res, said = wait(app.op_synth_speak("The weather is nice today.", vid, "en", engine="omnivoice"), deadline, "speech")
    if not any("in your voice" in s for s in said) or not res.get("seconds", 0) > 0.8 or not os.path.getsize(res["path"]):
        raise RuntimeError("no converted take: %r, %r" % (res, sorted(said)))
    print("speech in another language: %.1f s, ok" % res["seconds"])


if "--speech" in sys.argv:
    try:
        speech()
    except TooSlow as slow:
        print("::warning::the speech check did not finish in its time (at: %s): NOT CHECKED in this run" % slow, flush=True)
app.shutdown()
print("OK", flush=True)   # _exit below does not flush
os._exit(0)
