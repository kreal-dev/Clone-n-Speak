"""VoxCPM2 (OpenBMB, Apache-2.0) as the second speech engine of Clone'n'Speak.

What it adds to OmniVoice:
  design    a new voice from a description in plain words, no sample needed
  clone     a cloned voice that follows a style instruction ("whispering, slowly") — OmniVoice cannot
  ultimate  the sample is continued word for word (sample + transcript): the closest copy; no instruction here
  48 kHz    studio-rate output
  live      the take is sent in chunks while it is being spoken

A long text is spoken phrase by phrase like in OmniVoice, so memory does not grow with it. A designed voice would come
out as a different person in every phrase, so its first phrase becomes the reference for the rest of the text.
The style sliders, effects, presets and Auto-improve are the app's own and work the same for both engines.
"""
import base64
import contextlib
import os
import re
import sys
import tempfile
import time
import traceback

W = None  # the worker module (bind)
_device = _report = None
_model = None
_key = None

LANGUAGES = ("ar my zh da nl en fi fr de el he hi id it ja km ko lo ms no pl pt ru es sw sv tl th tr vi").split()

# The moods of the Speech page as instructions the model understands (it reads English and Chinese ones).
MOODS = {
    "calm": "calm and relaxed, soft voice, unhurried",
    "cheerful": "cheerful and smiling, bright happy tone",
    "energetic": "very energetic and excited, fast-paced",
    "serious": "serious and firm, confident tone",
    "warm": "warm, gentle and caring tone",
    "sad": "sad and melancholic, quiet, slow",
    "storyteller": "expressive storyteller, vivid intonation, dramatic pauses",
}


def bind(worker, device, report):
    global W, _device, _report
    W, _device, _report = worker, device, report


def unload():
    global _model, _key
    if _model is None:
        return
    _model = _key = None
    W._free()


def ensure(spec, low_memory=False):
    """spec = {"path", "lora"}. Only one speech model stays in memory."""
    global _model, _key
    if not spec or not spec.get("path"):
        raise RuntimeError(W.T("VoxCPM2 is not installed. Download it on the Models page."))
    key = (spec["path"], spec.get("lora"))
    if _model is not None and _key == key:
        return _model
    unload()
    W.unload_tts()
    if low_memory:
        W.unload_stt()
    W.status(W.T("Loading VoxCPM2…"))
    t0 = time.time()
    from voxcpm import VoxCPM
    # torch.compile takes minutes on the first run and does not work on Windows; the noise cleaner of the original
    # needs ModelScope, the app has DeepFilterNet for that
    with fast_init():
        _model = VoxCPM(spec["path"], zipenhancer_model_path=None, enable_denoiser=False, optimize=False,
                        device=_device(), lora_config=_lora_config(spec.get("lora")), lora_weights_path=spec.get("lora") or None)
    _key = key
    W.status(W.T("Model loaded in {sec} s", sec=f"{time.time() - t0:.0f}"))
    W.emit("model_loaded", path=spec["path"], lora=spec.get("lora"), engine="voxcpm2", device=_device())
    _report()
    return _model


@contextlib.contextmanager
def fast_init():
    """PyTorch fills new layers with random numbers, and the weights then overwrite every one of them: skipping that
    takes VoxCPM2 from 100 s to 7 s of loading (all its parameters are in the checkpoint; LoRA layers fill themselves)."""
    from torch import nn
    kinds = (nn.Linear, nn.Embedding, nn.Conv1d, nn.ConvTranspose1d)
    saved = [k.reset_parameters for k in kinds]
    for k in kinds:
        k.reset_parameters = lambda self: None
    try:
        yield
    finally:
        for k, fn in zip(kinds, saved):
            k.reset_parameters = fn


def _lora_config(folder):
    """Rank and layers the adapter was trained with: the released voxcpm assumes rank 8 whatever the folder says."""
    import json
    if not folder:
        return None
    from voxcpm.model.voxcpm2 import LoRAConfig
    try:
        with open(os.path.join(folder, "lora_config.json"), encoding="utf-8") as f:
            return LoRAConfig(**json.load(f)["lora_config"])
    except (OSError, ValueError, KeyError):
        return LoRAConfig(enable_lm=True, enable_dit=True, enable_proj=False)


def instruction(text, mood=None):
    """The words in front of the text: the user's own description, else the mood's. Brackets would end it early."""
    text = re.sub(r"[()（）\[\]]", " ", text or "").strip()
    mood = MOODS.get(mood or "")
    return " ".join(", ".join(p for p in (text, mood) if p).split())


def _max_len(text):
    """Latent patches (6.25 per second) a phrase can reasonably need: stops a take that never ends."""
    return int(min(2000, 40 + 6.25 * 0.35 * W._tlen(text)))


def _change_speed(wav, sr, speed):
    """Tempo without pitch: the model has no speed control of its own."""
    if abs(speed - 1.0) < 0.02:
        return wav
    from fractions import Fraction
    import cns_formant
    ratio = Fraction(1.0 / speed).limit_denominator(64)
    return cns_formant._stretch_mono(wav, ratio.numerator, ratio.denominator)


def _take(model, text, kw, live):
    """One phrase. With `live` its chunks are also emitted as base64 16-bit PCM."""
    import numpy as np
    import torch
    kw = dict(kw)
    torch.manual_seed(kw.pop("seed"))  # the released voxcpm has no seed argument of its own (only its git version)
    if not live:
        return np.asarray(model.generate(text=text, **kw), dtype=np.float32)
    kw["retry_badcase"] = False  # a retry cannot take back what was already played
    parts = []
    for chunk in model.generate_streaming(text=text, **kw):
        chunk = np.asarray(chunk, dtype=np.float32)
        parts.append(chunk)
        pcm = (np.clip(chunk, -1, 1) * 32767).astype("<i2").tobytes()
        W.emit("chunk", sr=model.tts_model.sample_rate, pcm=base64.b64encode(pcm).decode("ascii"))
    return np.concatenate(parts) if parts else np.zeros(1, dtype=np.float32)


def cmd_synth(req):
    """The same request as worker.cmd_synth plus {"engine": "voxcpm2", "vox": {mode, instruction, mood, cfg, steps,
    retry, live}}. mode: "clone" | "ultimate" with a voice; without one the voice is designed."""
    import numpy as np
    import cns_core as core
    import cns_formant
    T, status, emit = W.T, W.status, W.emit
    text = (req.get("text") or "").strip()
    if not text:
        raise ValueError(T("The text is empty"))
    p, vox = dict(req.get("params") or {}), dict(req.get("vox") or {})
    language = req.get("language") or None
    if language in ("auto", "None"):
        language = None
    if language in ("uk", "ukrainian"):
        text = W.prepare_uk_text(text) if p.get("prepare_text", True) else W.fix_russian_letters(text)
    if p.get("normalize_text", True):
        text = W.numbers_to_words(text, language)
    text = W._TAG_RE.sub(" ", text).replace(W.STRESS, "")  # OmniVoice's sound tags and stress marks would be read aloud

    voice = req.get("voice") or None
    fx = W.resolve_style(p.get("style"))
    ultimate = bool(voice) and vox.get("mode") == "ultimate"
    ref_text = (voice or {}).get("ref_text", "").strip()
    if voice and not os.path.isfile(voice.get("audio") or ""):
        raise RuntimeError(T("This voice needs to be re-created: its sample or text is missing."))
    if ultimate and not ref_text:
        raise RuntimeError(T("This voice needs to be re-created: its sample or text is missing."))
    how = "" if ultimate else instruction(vox.get("instruction"), vox.get("mood"))
    if not voice and not how:
        raise ValueError(T("Describe the voice first: VoxCPM2 creates it from your words."))

    seed = p.get("seed")
    seed = int(seed) if seed is not None and int(seed) >= 0 else int(time.time()) % 100000
    base = {"cfg_value": float(vox.get("cfg") or 2.0), "inference_timesteps": int(vox.get("steps") or 10),
            "retry_badcase": bool(vox.get("retry", True))}
    if voice:
        base["reference_wav_path"] = voice["audio"]
        if ultimate:
            base.update(prompt_wav_path=voice["audio"], prompt_text=ref_text)

    low_memory = bool(req.get("low_memory"))
    improve = req.get("improve") or None
    rounds = max(1, int(improve.get("attempts", 3))) if improve else 1
    good = float(improve.get("threshold", 0.08)) if improve else 1.0
    live = bool(vox.get("live")) and not improve
    speed = W._clamp(float(p.get("speed") or 1.0) * fx["speed_mul"], 0.5, 2.0)
    segments = W.split_segments(text, 200)
    t0 = time.time()
    model = ensure(req.get("model"), low_memory)
    sr = int(model.tts_model.sample_rate)
    share = 0.75 if improve else 1.0
    total = len(segments) * rounds
    candidates = [[] for _ in segments]
    first_ref = None
    try:
        for i, (seg, _) in enumerate(segments):
            for k in range(rounds):
                n = i * rounds + k
                emit("progress", value=min(0.99, share * n / total))
                label = T("Phrase {i} of {n}", i=i + 1, n=len(segments))
                status(label + (T(" · take {a} of {b}", a=k + 1, b=rounds) if rounds > 1 else "") + T(": speaking…"))
                kw = dict(base, seed=seed + i * 101 + k * 7919, max_len=_max_len(seg))
                if first_ref:
                    kw["reference_wav_path"] = first_ref
                wav = _take(model, f"({how}){seg}" if how else seg, kw, live)
                candidates[i].append({"audio": W.polish(wav, sr, pad=0.0), "cer": 0.0, "heard": None})
            if not voice and i == 0 and len(segments) > 1:  # the designed person keeps speaking
                fd, first_ref = tempfile.mkstemp(suffix=".wav", prefix="cns-design-")
                os.close(fd)
                core.write_audio(first_ref, candidates[0][0]["audio"], sr)
    finally:
        if first_ref:
            try:
                os.remove(first_ref)
            except OSError:
                pass

    if improve:
        status(T("Choosing the best take of each phrase…"))
        stt = W.ensure_stt(improve.get("asr_path"), low_memory)
        me = W.sample_print(voice) if voice else None
        for i, (seg, _) in enumerate(segments):
            emit("progress", value=min(0.99, share + (1 - share) * i / len(segments)))
            for c in candidates[i]:
                judged = {"audio": core.resample(c["audio"], sr, W.SR)}
                c["score"] = W.score_take(stt, judged, seg, language, me)
                c["cer"], c["heard"] = judged["cer"], judged["heard"]
    takes = [max(c, key=lambda t: t.get("score", 0.0)) for c in candidates]

    pieces, lines, at = [], [], 0.1
    for i, (seg, para_end) in enumerate(segments):
        wav = _change_speed(takes[i]["audio"], sr, speed)
        if abs(fx["pitch"]) > 0.05:
            wav = cns_formant.pitch_shift(wav, sr, fx["pitch"], preserve_formants=False)
        wav = np.asarray(W.scale_melody(wav, fx["melody"], sr), dtype=np.float32)
        lines.append({"text": seg, "start": round(at, 3), "end": round(at + len(wav) / sr, 3)})
        pieces.append(wav)
        at += len(wav) / sr
        if i < len(segments) - 1:
            gap = (0.45 if para_end else 0.18) * fx["pause_mul"]
            pieces.append(np.zeros(int(sr * gap), dtype=np.float32))
            at += gap
    silence = np.zeros(int(sr * 0.1), dtype=np.float32)
    voiced = core.run_post_synth(W.shape_voice(np.concatenate(pieces), fx, sr), sr, req)
    audio = np.concatenate([silence, voiced, silence])
    duration = W.write_wav(req["out"], audio, sr)
    emit("progress", value=1.0)
    _report()
    result = {"path": req["out"], "seconds": round(duration, 2), "elapsed": round(time.time() - t0, 1), "sample_rate": sr,
              "text": text, "adapted": False, "engine": "voxcpm2", "seed": seed, "lines": lines,
              "mode": "ultimate" if ultimate else "clone" if voice else "design", "instruction": how}
    if improve:
        weight = sum(len(s) for s, _ in segments) or 1
        result["clarity"] = round(max(0.0, 1.0 - sum(t["cer"] * len(s) for t, (s, _) in zip(takes, segments)) / weight), 3)
        result["segments"] = len(segments)
        result["problems"] = [{"text": s, "heard": t["heard"], "cer": round(t["cer"], 3)}
                              for t, (s, _) in zip(takes, segments) if t["cer"] > good]
    if voice and p.get("likeness", True):
        try:
            me = W.sample_print(voice)
            if me is not None:
                result["likeness"] = round(W.likeness(W.voice_print(core.resample(audio, sr, W.SR)), me), 3)
        except Exception:
            traceback.print_exc(file=sys.stderr)
    return result
