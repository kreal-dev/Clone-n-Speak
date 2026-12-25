#!/usr/bin/env python3
"""Clone'n'Speak worker for Windows and Linux: the Mac worker with PyTorch in place of MLX.

Sources/worker.py holds everything that is not tied to Apple hardware: text preparation, the voice style, sample
trimming, take scoring, accent removal, pronunciation training, moods. This file imports it and replaces only the
functions that touch MLX:

  OmniVoice          the original PyTorch model (package `omnivoice`)
  Whisper            faster-whisper (CTranslate2)
  voice likeness     the same ECAPA network, on torch
  audio reading      soundfile, else ffmpeg

and adds the second speech engine, VoxCPM2 (vox_engine.py), plus subtitles and the LoRA dataset builder.
The line protocol is the one worker.py documents. Voice profiles (.npz) are interchangeable with the Mac app.
"""
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCES = os.environ.get("CNS_SOURCES") or os.path.join(os.path.dirname(os.path.dirname(HERE)), "Sources")
for _p in (SOURCES, HERE):
    if _p not in sys.path:
        sys.path.insert(0, _p)
# transformers 5 would fetch and run "kernels" (code) from the Hub on its own: nothing here may do that
os.environ["USE_HUB_KERNELS"] = "NO"
if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

import media  # noqa: E402
import cns_core as core  # noqa: E402

core._read_other = media.read_any  # every cns_* module decodes through soundfile / ffmpeg here

import worker as W  # noqa: E402  (binds the protocol channel and loads the cns_* modules)

SR = W.SR
T, status, emit = W.T, W.status, W.emit

W._RU.update({
    "Loading the voice model…": "Загрузка модели голоса…",
    "Loading Whisper on {dev}…": "Загрузка Whisper ({dev})…",
    "Loading VoxCPM2…": "Загрузка VoxCPM2…",
    "VoxCPM2 is not installed. Download it on the Models page.": "VoxCPM2 не установлена. Скачайте её на странице «Модели».",
    "Describe the voice first: VoxCPM2 creates it from your words.": "Сначала опишите голос: VoxCPM2 создаст его по вашим словам.",
    "Listening for the subtitles…": "Слушаю запись для субтитров…",
    "Cutting the recordings into phrases…": "Режу записи на фразы…",
    "Writing down phrase {i} of {n}…": "Записываю текст фразы {i} из {n}…",
    "The recordings have too little speech. Add at least a minute.": "В записях слишком мало речи. Добавьте хотя бы минуту.",
    " — not enough video memory: close other apps that use the graphics card or switch the engine to CPU in Settings.":
        " — не хватает видеопамяти: закройте другие программы, занимающие видеокарту, или переключите движок на процессор в «Настройках».",
})


# --------------------------------------------------------------------------
# Device
# --------------------------------------------------------------------------
def device():
    """"cuda" or "cpu": the CNS_DEVICE setting, else the graphics card when torch can use it."""
    import torch
    want = (os.environ.get("CNS_DEVICE") or "auto").lower()
    if want == "cpu" or not torch.cuda.is_available():
        return "cpu"
    return "cuda"


def _free():
    import gc
    gc.collect()
    if "torch" in sys.modules:
        import torch
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


def report_memory():
    import torch
    if device() == "cuda":
        free, total = torch.cuda.mem_get_info()
        emit("memory", active=round(torch.cuda.memory_reserved() / 1e9, 2),
             peak=round(torch.cuda.max_memory_reserved() / 1e9, 2), free=round(free / 1e9, 2),
             total=round(total / 1e9, 2))
    else:
        emit("memory", active=0, peak=0)


def _no_mlx():
    raise RuntimeError("This step needs Apple MLX and is not available on Windows and Linux.")


W._mx, W._free, W.report_memory = _no_mlx, _free, report_memory
W.optimize = lambda path, lora=None, bits=None, kind="tts": path  # torch loads the download as it is


# --------------------------------------------------------------------------
# OmniVoice on PyTorch
# --------------------------------------------------------------------------
_loaded = None  # (path, lora) of the model in memory


def _count_steps(*_):
    """Runs after every decoding step of the language model: the progress bar of the current phrase."""
    s = W._steps
    s["done"] += 1
    emit("progress", value=min(0.99, s["start"] + s["span"] * min(1.0, s["done"] / max(1, s["total"]))))


def ensure_tts(spec):
    global _loaded
    key = (spec["path"], spec.get("lora"))
    if W._tts is not None and _loaded == key:
        return W._tts
    W.unload_tts()
    vox_unload()
    if spec.get("low_memory"):
        W.unload_stt()
    status(T("Loading the voice model…"))
    t0 = time.time()
    import torch
    from omnivoice import OmniVoice
    dev = device()
    model = OmniVoice.from_pretrained(spec["path"], device_map=dev,
                                      dtype=torch.float16 if dev == "cuda" else torch.float32)
    # converted copies of the weights often lack this buffer, and transformers then leaves random memory in it
    model.codebook_layer_offsets = (torch.arange(model.config.num_audio_codebook) * model.config.audio_vocab_size).to(model.device)
    if spec.get("lora"):
        from omnivoice.utils.lora import load_lora_adapter
        status(T("Merging the LoRA adapter…"))
        merged = load_lora_adapter(model, spec["lora"], merge=True)
        for name in ("text_tokenizer", "audio_tokenizer", "feature_extractor", "sampling_rate", "duration_estimator"):
            if not hasattr(merged, name):
                setattr(merged, name, getattr(model, name))
        model = merged
    model.eval()
    model.llm.register_forward_hook(_count_steps)
    W._tts, W._tts_dir, _loaded = model, spec["path"], key
    status(T("Model loaded in {sec} s", sec=f"{time.time() - t0:.0f}"))
    emit("model_loaded", path=spec["path"], lora=spec.get("lora"), engine="omnivoice", device=dev)
    report_memory()
    return model


def build_prompt(tts, audio, ref_text):
    """Audio tokens of a sample as (frames, codebooks): the layout the Mac app stores."""
    import torch
    with torch.inference_mode():
        p = tts.create_voice_clone_prompt(ref_audio=str(audio), ref_text=ref_text)
    return p.ref_audio_tokens.detach().cpu().numpy().astype("int32").T


def load_prompt(voice, tts):
    import numpy as np
    path = voice.get("prompt")
    if path and os.path.exists(path):
        mtime = os.path.getmtime(path)
        cached = W._prompts.get(path)
        if cached and cached[0] == mtime:
            return cached[1]
        with np.load(path) as data:
            prompt = {"tokens": np.array(data["tokens"]), "ref_text": str(data["ref_text"])}
        W._prompts[path] = (mtime, prompt)
        return prompt
    audio, ref_text = voice.get("audio"), (voice.get("ref_text") or "").strip()
    if not audio or not os.path.exists(audio) or not ref_text:
        raise RuntimeError(T("This voice needs to be re-created: its sample or text is missing."))
    tokens = build_prompt(tts, audio, ref_text)
    if path:
        W.save_prompt(path, tokens, ref_text)
    return {"tokens": tokens, "ref_text": ref_text}


W._GEN_KEYS = {k: k for k in W._GEN_KEYS}  # torch OmniVoice uses the app's own parameter names


def _speak(tts, text, language, prompt, gen, speed=1.0, seed=None, pitch=0.0, melody=1.0):
    import numpy as np
    import torch
    if seed is not None:
        torch.manual_seed(int(seed))
    kw = dict(gen)
    # a pitch change is "speak slower, play faster" (see worker.change_pitch)
    kw["speed"] = W._clamp((speed or 1.0) / 2 ** (pitch / 12.0), 0.55, 1.8)
    if prompt:
        from omnivoice import VoiceClonePrompt
        kw["voice_clone_prompt"] = VoiceClonePrompt(
            ref_audio_tokens=torch.from_numpy(np.asarray(prompt["tokens"]).T.astype("int64")).to(tts.device),
            ref_text=prompt["ref_text"].replace(W.STRESS, ""), ref_rms=0.1)
    with torch.inference_mode():
        audio = tts.generate(text=W.encode_stress(text), language=language, **kw)[0]
    audio = np.asarray(audio, dtype=np.float32).squeeze()
    return W.polish(W.scale_melody(W.change_pitch(audio, pitch), melody), pad=0.0)


W.ensure_tts, W.build_prompt, W.load_prompt, W._speak = ensure_tts, build_prompt, load_prompt, _speak


# --------------------------------------------------------------------------
# Whisper on CTranslate2
# --------------------------------------------------------------------------
class _Text:
    def __init__(self, text, segments):
        self.text, self.segments = text, segments


class Whisper:
    """faster-whisper behind the small surface worker.py uses (generate) plus what its helpers need."""

    def __init__(self, path):
        from faster_whisper import WhisperModel
        dev = device()
        self.device = dev
        try:
            self.m = WhisperModel(path, device=dev, compute_type="float16" if dev == "cuda" else "int8")
        except (RuntimeError, ValueError):
            if dev != "cuda":
                raise
            traceback.print_exc(file=sys.stderr)  # no CUDA libraries for CTranslate2: Whisper is fine on the CPU
            self.device = "cpu"
            self.m = WhisperModel(path, device="cpu", compute_type="int8")

    def generate(self, wav16, language=None, word_timestamps=False, temperature=None):
        kw = {} if temperature is None else {"temperature": temperature}
        segs, _ = self.m.transcribe(wav16, language=language, word_timestamps=word_timestamps, beam_size=5,
                                    condition_on_previous_text=False, **kw)
        out = [{"text": s.text, "start": s.start, "end": s.end,
                "words": [{"word": w.word, "start": w.start, "end": w.end} for w in (s.words or [])]} for s in segs]
        return _Text("".join(s["text"] for s in out), out)

    def encode(self, wav16):
        """(encoder output of the first 30 s, number of real frames)"""
        from faster_whisper.audio import pad_or_trim
        fe = self.m.feature_extractor
        feats = fe(wav16[: 30 * 16000])
        return self.m.encode(pad_or_trim(feats, fe.nb_max_frames)), min(feats.shape[-1], fe.nb_max_frames)

    def tokenizer(self, language):
        from faster_whisper.tokenizer import Tokenizer
        return Tokenizer(self.m.hf_tokenizer, self.m.model.is_multilingual, task="transcribe", language=language)


def ensure_stt(path, low_memory=False, bits=None):
    if not path:
        raise RuntimeError(T("Speech recognition model (Whisper) is not installed. Download it on the Models page."))
    if W._stt is not None and W._stt_path == path:
        return W._stt
    W.unload_stt()
    if low_memory:
        W.unload_tts()
        vox_unload()
    status(T("Loading Whisper on {dev}…", dev={"cuda": "GPU", "cpu": "CPU"}[device()]))
    W._stt, W._stt_path = Whisper(path), path
    return W._stt


def _whisper_lang(language):
    if not language or language in ("auto", "None"):
        return None
    from faster_whisper.tokenizer import _LANGUAGE_CODES
    language = {"jv": "jw", "nb": "no"}.get(language, language)
    return language if language in _LANGUAGE_CODES else None


def detect_language(stt, wav):
    enc, _ = stt.encode(W._resample_16k(wav))
    return [(tok.strip("<|>"), float(p)) for tok, p in stt.m.model.detect_language(enc)[0]]


def fluency(stt, wav, text, language):
    """Mean log-probability of `text` for this audio under teacher forcing (see worker.fluency): CTranslate2 returns
    the probability of every text token together with the alignment."""
    import numpy as np
    tok = stt.tokenizer(_whisper_lang(language) or "en")
    target = tok.encode(" " + text.strip())[:200]
    if not target:
        return 0.0
    enc, frames = stt.encode(W._resample_16k(wav))
    res = stt.m.model.align(enc, tok.sot_sequence, [target], frames)[0]
    p = np.asarray(res.text_token_probs, dtype=np.float64)
    return float(np.log(np.maximum(p, 1e-10)).mean()) if len(p) else 0.0


W.ensure_stt, W._whisper_lang, W.detect_language, W.fluency = ensure_stt, _whisper_lang, detect_language, fluency


# --------------------------------------------------------------------------
# Voice likeness: the ECAPA network of worker.py on torch
# --------------------------------------------------------------------------
class Ecapa:
    def __init__(self, w):
        import torch
        self.t = torch
        self.w = {k: torch.from_numpy(v.copy()) if v.ndim else torch.tensor(v.item()) for k, v in w.items()}

    def conv(self, x, name, dilation=1):  # x: [C, T]
        F = self.t.nn.functional
        weight = self.w[name + ".weight"]
        pad = dilation * (weight.shape[-1] - 1) // 2
        x = x[None]
        if pad:
            x = F.pad(x, (pad, pad), mode="reflect")
        return F.conv1d(x, weight, self.w.get(name + ".bias"), dilation=dilation)[0]

    def bn(self, x, name):
        w = self.w
        s = lambda k: w[f"{name}.{k}"][:, None]  # noqa: E731
        return (x - s("running_mean")) / self.t.sqrt(s("running_var") + 1e-5) * s("weight") + s("bias")

    def tdnn(self, x, name, dilation=1):
        return self.bn(self.t.relu(self.conv(x, name + ".conv.conv", dilation)), name + ".norm.norm")

    def se_res2net(self, x, i, dilation):
        t, p = self.t, f"blocks.{i}"
        parts = self.tdnn(x, p + ".tdnn1").chunk(8, dim=0)
        ys = [parts[0]]
        for s in range(1, 8):
            ys.append(self.tdnn(parts[s] if s == 1 else parts[s] + ys[-1], f"{p}.res2net_block.blocks.{s - 1}", dilation))
        out = self.tdnn(t.cat(ys, dim=0), p + ".tdnn2")
        s = t.relu(self.conv(out.mean(dim=1, keepdim=True), p + ".se_block.conv1.conv"))
        return out * t.sigmoid(self.conv(s, p + ".se_block.conv2.conv")) + x

    def __call__(self, feats):
        t = self.t
        with t.inference_mode():
            x = self.tdnn(t.from_numpy(feats.T.copy()), "blocks.0")
            xl = []
            for i, d in ((1, 2), (2, 3), (3, 4)):
                x = self.se_res2net(x, i, d)
                xl.append(x)
            x = self.tdnn(t.cat(xl, dim=0), "mfa")
            mean = x.mean(dim=1, keepdim=True)
            std = ((x - mean) ** 2).mean(dim=1, keepdim=True).clamp(min=1e-12).sqrt()
            a = t.cat([x, mean.expand_as(x), std.expand_as(x)], dim=0)
            a = t.softmax(self.conv(t.tanh(self.tdnn(a, "asp.tdnn")), "asp.conv.conv"), dim=1)
            m = (a * x).sum(dim=1, keepdim=True)
            s = (a * (x - m) ** 2).sum(dim=1, keepdim=True).clamp(min=1e-12).sqrt()
            e = self.conv(self.bn(t.cat([m, s], dim=0), "asp_bn.norm"), "fc.conv")[:, 0]
            return (e / e.norm()).numpy()


def voice_print(wav, sr=SR):
    import numpy as np
    from scipy.signal import resample_poly
    wav = np.asarray(wav, dtype=np.float32)
    return W.speaker_model()(W._fbank(resample_poly(wav, 2, 3) if sr == 24000 else wav))


W._Ecapa, W.voice_print = Ecapa, voice_print
W.load_mono = lambda path, sr=SR: media.load_mono(path, sr)


if "cns_dfn" in sys.modules:
    media.patch_dfn(sys.modules["cns_dfn"])


# --------------------------------------------------------------------------
# VoxCPM2
# --------------------------------------------------------------------------
import vox_engine  # noqa: E402


def vox_unload():
    vox_engine.unload()


vox_engine.bind(W, device, report_memory)


def cmd_synth(req):
    return vox_engine.cmd_synth(req) if req.get("engine") == "voxcpm2" else _omni_synth(req)


_omni_synth = W.cmd_synth


# --------------------------------------------------------------------------
# Subtitles and the LoRA dataset
# --------------------------------------------------------------------------
import subtitles  # noqa: E402
import dataset  # noqa: E402

subtitles.bind(W)
dataset.bind(W)


def cmd_hello(req):
    import importlib.metadata as m
    import torch
    out = {"python": sys.version.split()[0], "torch": torch.__version__, "device": device(), "metal": False,
           "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else None}
    for pkg in ("omnivoice", "voxcpm", "faster-whisper"):
        try:
            out[pkg.replace("-", "_")] = m.version(pkg)
        except m.PackageNotFoundError:
            out[pkg.replace("-", "_")] = None
    return out


def cmd_unload(req):
    vox_unload()
    return W.cmd_unload(req)


W.COMMANDS.update({"hello": cmd_hello, "synth": cmd_synth, "unload": cmd_unload,
                   "subtitles": subtitles.cmd_subtitles, "prepare_dataset": dataset.cmd_prepare_dataset})
core.bind(emit=emit, status=status, free=lambda: (W.unload_tts(), W.unload_stt(), vox_unload()))


def _explain(fn):
    """Out-of-memory errors get the one hint that helps on a graphics card."""
    def run(req):
        try:
            if "torch" in sys.modules and sys.modules["torch"].cuda.is_available():
                sys.modules["torch"].cuda.reset_peak_memory_stats()
            return fn(req)
        except Exception as e:
            if "out of memory" in str(e).lower():
                W.unload_tts(), W.unload_stt(), vox_unload()
                raise RuntimeError(str(e).split("\n")[0][:160] + T(
                    " — not enough video memory: close other apps that use the graphics card or switch the engine to CPU in Settings.")) from e
            raise
    return run


for _name in list(W.COMMANDS):
    W.COMMANDS[_name] = _explain(W.COMMANDS[_name])


_seed = None   # the Seed-VC process of the training that runs now


def _seed_stop():
    global _seed
    if _seed:
        _seed.kill()
        _seed.wait()
        _seed.stdin.close()
        _seed.stdout.close()
        _seed = None


def convert_voice(spec, audio, target):
    """The native narrator of pronunciation training: Seed-VC re-voices `audio` with the voice of the `target` recording.
    One process for all phrases of a training: loading Seed-VC takes longer than converting a phrase."""
    global _seed
    import subprocess
    import tempfile
    import pro
    seed = pro.patch_seedvc()
    root = spec["dir"]   # the engines folder
    with tempfile.TemporaryDirectory() as tmp:
        source, ref = os.path.join(tmp, "source.wav"), os.path.join(tmp, "target.wav")
        W.write_wav(source, audio)
        W.write_wav(ref, W.load_mono(target)[: SR * 25])
        if _seed is None or _seed.poll() is not None:
            cmd = seed.wrap_command(root, [sys.executable, "inference.py", "--serve"], tempfile.gettempdir())
            _seed = subprocess.Popen(cmd, cwd=os.path.join(root, "seedvc", "seed-vc"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                     encoding="utf-8", env=seed.child_env(root, tempfile.gettempdir()), **media.NO_WINDOW)
        try:
            _seed.stdin.write(json.dumps(seed.build_args(source, ref, tmp)[1:]) + "\n")
            _seed.stdin.flush()
            answer = _seed.stdout.readline().strip()
        except OSError:   # it died: its log is on stderr
            answer = ""
        out = [f for f in os.listdir(tmp) if f.startswith("vc_")]
        if answer != "done" or not out:
            _seed_stop()
            raise RuntimeError(T("Accent removal failed — see the log on the Setup page."))
        return W.load_mono(os.path.join(tmp, out[0]))


def _train_voice(req, _train=W.COMMANDS["train_voice"]):
    try:
        return _train(req)
    finally:
        _seed_stop()


W.COMMANDS["train_voice"] = _train_voice
W.convert_voice = convert_voice


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--once":  # one request from the command line, for checks
        print(json.dumps(W.COMMANDS[sys.argv[2]](json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}), ensure_ascii=False))
        sys.exit(0)
    try:
        W.main()
    except KeyboardInterrupt:
        pass
