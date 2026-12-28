"""Realtime voice conversion on Windows and Linux. This process holds the microphone, the model and the output itself
(on a Mac the app holds the sound and the model sits behind a Unix socket).

stdin: one JSON request, then live lines {"set": {pitch, index_rate, protect, silent_threshold, monitor}} | {"cmd": "quit"}.
stdout (cns_proto): status "ready", then ten times a second {"event": "rt", level, p50, p95, delay_ms, …}.

    python realtime.py run
    python realtime.py devices
"""
import collections
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.environ.get("CNS_SOURCES") or os.path.join(os.path.dirname(os.path.dirname(HERE)), "Sources")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
import cns_proto as proto  # noqa: E402
import cns_realtime as mac  # noqa: E402  (settings, voice detection, fades)
import cns_rt_proto as rt  # noqa: E402
import media  # noqa: E402

RATE = rt.SAMPLE_RATE
VIRTUAL = ("cable", "voicemeeter", "virtual", "null", "blackhole", "loopback")
SPEAKERS = ("speaker", "динамики", "динаміки", "built-in audio analog")
EARS = ("headphone", "headset", "earphone", "hands-free", "наушники", "навушники", "гарнитура", "гарнітура", "usb", "bluetooth", "hdmi")
ONBOARD = ("realtek", "conexant", "cirrus", "senary", "smart sound", "high definition audio", "built-in")


# ------------------------------------------------------------------------------------------------ devices
def _hostapi(sd):
    """WASAPI on Windows (MME adds a tenth of a second), the default one elsewhere."""
    apis = sd.query_hostapis()
    if os.name == "nt":
        for i, a in enumerate(apis):
            if "WASAPI" in a["name"]:
                return i
    i = sd.default.hostapi
    return i if i >= 0 else 0


def has_battery():
    """A laptop: there the sound chip's "Speakers" are the built-in ones."""
    try:
        if os.name == "nt":
            import ctypes

            class Power(ctypes.Structure):
                _fields_ = [(n, ctypes.c_ubyte) for n in ("ac", "battery", "percent", "saver")] + [("left", ctypes.c_ulong), ("full", ctypes.c_ulong)]
            s = Power()
            return bool(ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(s))) and s.battery not in (128, 255)
        return any(n.startswith("BAT") for n in os.listdir("/sys/class/power_supply"))
    except (OSError, AttributeError):
        return False


def speakers(name, laptop):
    """"builtin": surely the computer's own speakers (no monitoring); "maybe": probably speakers (only warn); else None."""
    n = name.lower()
    if any(w in n for w in EARS + VIRTUAL) or not any(w in n for w in SPEAKERS):
        return None
    return "builtin" if laptop and any(w in n for w in ONBOARD) else "maybe"


def devices():
    sd = media.sound()
    api = _hostapi(sd)
    info, out = sd.query_hostapis(api), {"inputs": [], "outputs": []}
    laptop = has_battery()
    for i, d in enumerate(sd.query_devices()):
        if d["hostapi"] != api:
            continue
        if d["max_input_channels"] > 0:
            out["inputs"].append({"id": d["name"], "name": d["name"], "default": i == info["default_input_device"]})
        if d["max_output_channels"] > 0:
            out["outputs"].append({"id": d["name"], "name": d["name"], "default": i == info["default_output_device"],
                                   "virtual": any(v in d["name"].lower() for v in VIRTUAL),
                                   "speakers": speakers(d["name"], laptop)})
    return out


def find(sd, name, kind):
    api = _hostapi(sd)
    key = "max_input_channels" if kind == "input" else "max_output_channels"
    for i, d in enumerate(sd.query_devices()):
        if d["hostapi"] == api and d[key] > 0 and d["name"] == name:
            return i
    i = sd.query_hostapis(api)["default_%s_device" % kind]
    if i < 0:
        raise proto.ProtoError("No microphone found" if kind == "input" else "No output device found")
    return i


# ------------------------------------------------------------------------------------------------ sound buffers
class Ring:
    """Samples between the sound card and the model. The lock is held for a copy only."""

    def __init__(self, cushion=0, limit=RATE):
        import numpy as np
        self.np, self.parts, self.size, self.lock = np, collections.deque(), 0, threading.Lock()
        self.cushion, self.limit = cushion, limit
        self.underruns = 0
        self.dry = True

    def push(self, x):
        with self.lock:
            if self.dry and self.cushion:   # after a gap: a little silence first, so uneven blocks do not click
                self.parts.append(self.np.zeros(self.cushion, dtype="float32"))
                self.size += self.cushion
            self.dry = False
            self.parts.append(x)
            self.size += len(x)
            while self.size > self.limit and len(self.parts) > 1:   # never let the delay grow
                self.size -= len(self.parts.popleft())

    def pull(self, n):
        out, at = self.np.zeros(n, dtype="float32"), 0
        with self.lock:
            while at < n and self.parts:
                p = self.parts[0]
                take = min(n - at, len(p))
                out[at:at + take] = p[:take]
                at += take
                if take == len(p):
                    self.parts.popleft()
                else:
                    self.parts[0] = p[take:]
            self.size -= at
            if at < n and not self.dry:
                self.dry = True
                self.underruns += 1
        return out


class Session:
    def __init__(self, vc, settings, monitor):
        import numpy as np
        self.np, self.vc, self.s, self.live = np, vc, settings, dict(settings["live"])
        self.n = settings["block_frame"]
        self.monitor, self.stop, self.error = monitor, threading.Event(), None
        self.blocks, self.cv, self.pending, self.have = collections.deque(), threading.Condition(), [], 0
        self.out, self.own = Ring(cushion=int(0.02 * RATE), limit=self.n * 2 + int(0.06 * RATE)), Ring(limit=int(0.1 * RATE))
        self.times, self.count, self.dropped, self.level = collections.deque(maxlen=200), 0, 0, 0.0
        self.gate = None
        if settings["vad_enabled"]:
            try:
                self.gate = mac.Hangover(mac.VadGate(settings["vad_sensitivity"]))
            except Exception as e:
                proto.log("Voice detection is not available (%s); only the silence threshold is used." % e)

    def heard(self, data, frames, when, status):
        x = data[:, 0].copy()
        self.level = max(self.level * 0.8, float(self.np.abs(x).max()) if len(x) else 0.0)
        if self.monitor:
            self.own.push(x)
        self.pending.append(x)
        self.have += len(x)
        if self.have >= self.n:
            joined = self.np.concatenate(self.pending)
            k = len(joined) // self.n
            with self.cv:
                for i in range(k):
                    self.blocks.append(joined[i * self.n:(i + 1) * self.n])
                while len(self.blocks) > rt.MAX_QUEUE_BLOCKS:   # the model is behind: the newest sound matters
                    self.blocks.popleft()
                    self.dropped += 1
                self.cv.notify()
            rest = joined[k * self.n:]
            self.pending, self.have = [rest] if len(rest) else [], len(rest)

    def play(self, data, frames, when, status):
        x = self.out.pull(frames)
        if self.monitor:
            x = x + self.own.pull(frames)
        data[:] = self.np.clip(x, -1, 1)[:, None]

    def work(self):
        last, gated = 0.0, False
        try:
            while not self.stop.is_set():
                with self.cv:
                    while not self.blocks and not self.stop.is_set():
                        self.cv.wait(0.2)
                    if self.stop.is_set():
                        return
                    block = self.blocks.popleft()
                if self.gate is not None and not self.gate.process(block):
                    quiet = self.np.zeros(self.n, dtype="float32")
                    self.out.push(quiet if gated else mac.fade(quiet, tail=last))
                    gated = True
                    continue
                t0, live = time.perf_counter(), dict(self.live)
                res = self.vc.on_request(block, f0_up_key=live["pitch"], index_rate=live["index_rate"], protect=live["protect"])
                y = mac.fit(res[0] if isinstance(res, (tuple, list)) else res, self.n)
                self.times.append((time.perf_counter() - t0) * 1000)
                self.count += 1
                if gated:
                    y = mac.fade(y, fade_in=True)
                gated, last = False, float(y[-1])
                self.out.push(y)
        except Exception as e:
            import traceback
            traceback.print_exc()
            self.error = "Realtime stopped: %s" % e
        finally:
            self.stop.set()

    def control(self):
        for line in sys.stdin:
            try:
                m = json.loads(line)
                if m.get("cmd") == "quit":
                    break
                values = dict(m.get("set") or {})
                if "monitor" in values:
                    self.monitor = bool(values.pop("monitor"))
                if values:
                    self.live.update(rt.validate_set({"set": values}))
                    if "silent_threshold" in values:
                        self.vc.silent_threshold = values["silent_threshold"]
            except (ValueError, AttributeError) as e:
                proto.log("ignored: %s" % e)
        self.stop.set()

    def report(self, card_ms):
        t = sorted(self.times)
        p50, p95 = (t[len(t) // 2], t[min(len(t) - 1, int(len(t) * 0.95))]) if t else (0.0, 0.0)
        block = self.n / RATE * 1000
        return {"level": round(min(1.0, self.level), 3), "p50": round(p50, 1), "p95": round(p95, 1), "device_ms": round(card_ms, 1), "block_ms": round(block, 1),
                "delay_ms": round(block + p50 + 20 + card_ms, 1) if t else 0, "count": self.count, "dropped": self.dropped, "underruns": self.out.underruns}


# ------------------------------------------------------------------------------------------------ the model
def load(settings, pth, index):
    import torch
    root = os.environ["CNS_ENGINES_ROOT"]
    applio = os.path.join(root, "applio")
    work = settings["work_dir"]
    os.environ.update(APPLIO_CONFIG_DIR=os.path.join(work, "applio-config"), APPLIO_LOGS_DIR=os.path.join(work, "logs"), HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    os.makedirs(os.environ["APPLIO_LOGS_DIR"], exist_ok=True)
    os.chdir(applio)
    sys.path.insert(0, applio)
    from rvc.realtime.core import VoiceChanger
    cuda = torch.cuda.is_available() and os.environ.get("CNS_DEVICE") != "cpu"
    if not cuda:
        proto.log("No graphics card: the processor may be too slow for live conversion.")
    return VoiceChanger(block_frame=settings["block_frame"], cross_fade_overlap_size=settings["crossfade_s"], extra_convert_size=settings["extra_s"], model_path=pth,
                        index_path=index, f0_method=settings["f0_method"], embedder_model="contentvec", silent_threshold=settings["silent_threshold"],
                        device="cuda:0" if cuda else "cpu")


def run(req):
    sd = media.sound()
    settings = dict(mac.settings_from_request(req), work_dir=req["work_dir"])
    pth, index = mac.find_model_files(req.get("model"))
    proto.status("Loading the voice model")
    vc = load(settings, pth, index)
    proto.status("Warming up")
    vc.warmup(index_rate=settings["live"]["index_rate"], protect=settings["live"]["protect"])
    s = Session(vc, settings, bool(req.get("monitor")))
    if req.get("test_wav"):   # a check without a sound card: feeds a file at normal speed, writes what would be heard
        return offline(s, req)
    extra = {}
    if os.name == "nt" and "WASAPI" in sd.query_hostapis(_hostapi(sd))["name"]:
        extra = {"extra_settings": sd.WasapiSettings(auto_convert=True)}   # any device rate <-> 48 kHz
    i, o = find(sd, req.get("input"), "input"), find(sd, req.get("output"), "output")
    out_ch = min(2, sd.query_devices(o)["max_output_channels"])
    try:
        mic = sd.InputStream(device=i, samplerate=RATE, channels=1, dtype="float32", blocksize=480, latency="low", callback=s.heard, **extra)
        spk = sd.OutputStream(device=o, samplerate=RATE, channels=out_ch, dtype="float32", blocksize=480, latency="low", callback=s.play, **extra)
    except sd.PortAudioError as e:
        raise proto.ProtoError("The audio could not be started. (%s)" % str(e).split("\n")[0][:160])
    with mic, spk:
        threading.Thread(target=s.control, daemon=True).start()
        t = threading.Thread(target=s.work, daemon=True)
        t.start()
        proto.status("ready")
        card = (mic.latency + spk.latency) * 1000
        while not s.stop.wait(0.1):
            proto.emit("rt", **s.report(card))
        t.join(2)
    if s.error:
        raise proto.ProtoError(s.error)
    proto.result(stats=s.report(card))


def offline(s, req):
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly
    x, sr = sf.read(req["test_wav"], dtype="float32", always_2d=True)
    x = resample_poly(x[:, 0], RATE, sr).astype("float32")
    t = threading.Thread(target=s.work, daemon=True)
    t.start()
    proto.status("ready")
    out, t0, step = [], time.perf_counter(), 480
    for k, a in enumerate(range(0, len(x) - step, step)):
        s.heard(x[a:a + step, None], step, None, None)
        buf = np.zeros((step, 1), dtype="float32")
        s.play(buf, step, None, None)
        out.append(buf[:, 0].copy())
        time.sleep(max(0, t0 + (k + 1) * step / RATE - time.perf_counter()))
    s.stop.set()
    sf.write(req["test_out"], np.concatenate(out), RATE)
    if s.error:
        raise proto.ProtoError(s.error)
    proto.result(stats=s.report(0))


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    proto.install_stdout_guard()
    try:
        if sys.argv[1:] == ["devices"]:
            proto.result(**devices())
        elif sys.argv[1:] == ["run"]:
            run(proto.read_request())
        else:
            raise proto.ProtoError("usage: realtime.py run|devices")
        return 0
    except proto.ProtoError as e:
        proto.fail(str(e))
    except Exception as e:
        import traceback
        traceback.print_exc()
        proto.fail("Realtime failed: %s" % e)
    return 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)   # PortAudio and CUDA threads must not hold the process
