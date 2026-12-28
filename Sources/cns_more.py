"""Other speech models of the catalog (voice-models.json, family "more"): downloaded, chosen, and they speak.

One adapter for all of them. Every model gets what its authors say it needs and nothing else: their default settings, the
recording as it is, no change to the sound afterwards. What a model cannot do is not imitated.
Request: the same as worker.cmd_synth plus {"engine": "more", "model": {"path", "id"}, "more": {"emotion": 0…1}}.
"""
import os
import time

W = None        # the worker module (bind)
_engine = None  # ensure(spec, low_memory), unload(), sample_rate(model), take(model, spec id, text, voice, language, kw)

# {model id: {emotion of cns_emotion: the model's own words for it}}. Empty: Higgs TTS 3 had them, and with an emotion it lost the voice
TAGS = {}
TAKES = 3        # a silent or a cut take is said again with another seed, this many times in all
SILENT = 0.01    # a peak under this is no speech


def bind(worker, engine=None):
    global W, _engine
    W = worker
    if engine is None:
        import cns_more_mlx as engine
        engine.bind(worker)
    _engine = engine


def unload():
    if _engine is not None:
        _engine.unload()


def told(model, emotion, text):
    """The phrase with its emotion in the model's own words; a model without them reads the phrase plainly."""
    return TAGS.get(model, {}).get(emotion or "", "") + text


def spoken(wav, sr, text):
    """Is this a take of the text at all? Not silence, and not less than 25 letters a second would take."""
    import numpy as np
    return len(wav) > 0 and float(np.abs(wav).max()) >= SILENT and len(wav) / sr >= min(0.4, len(text) / 25.0)


def cmd_synth(req):
    import numpy as np
    import cns_core as core
    import cns_emotion
    T, status, emit = W.T, W.status, W.emit
    text = (req.get("text") or "").strip()
    if not text:
        raise ValueError(T("The text is empty"))
    p, spec = dict(req.get("params") or {}), dict(req.get("model") or {})
    language = req.get("language") or None
    if language in ("auto", "None"):
        language = None
    if p.get("normalize_text", True):
        text = W.map_speech(text, lambda t: W.numbers_to_words(t, language))
    text = W._TAG_RE.sub(" ", text).replace(W.STRESS, "")
    voice = req.get("voice") or None
    if not voice:
        raise ValueError(T("Choose a voice first: this model speaks with a cloned voice."))
    if not os.path.isfile(voice.get("audio") or ""):
        raise RuntimeError(T("This voice needs to be re-created: its sample or text is missing."))
    fx = W.resolve_style(p.get("style"))
    if cns_emotion.has(text):
        segments, gaps, lead, tail, moods = cns_emotion.plan(W.plan_speech, text, 200)
    else:
        segments, gaps, lead, tail = W.plan_speech(text, 200)
        moods = [None] * len(segments)
    if not segments:
        raise ValueError(T("The text is empty"))
    seed = p.get("seed")
    seed = int(seed) if seed is not None and int(seed) >= 0 else int(time.time()) % 100000
    t0 = time.time()
    model = _engine.ensure(spec, bool(req.get("low_memory")))
    pieces, sr = [], None
    for i, (phrase, para_end) in enumerate(segments):
        emit("progress", value=min(0.98, i / len(segments)))
        status(T("Phrase {i} of {n}", i=i + 1, n=len(segments)) + T(": speaking…"))
        for k in range(TAKES):
            wav, sr = _engine.take(model, spec.get("id"), told(spec.get("id"), moods[i], phrase), voice, language,
                                   {"seed": seed + i * 101 + k * 7919, "speed": float(p.get("speed") or 1.0), **(req.get("more") or {})})
            if spoken(wav, sr, phrase):
                break
        else:
            raise RuntimeError(T("The model stayed silent on: {phrase}", phrase=phrase[:60]))
        if i == 0 and lead:
            pieces.append(np.zeros(int(sr * lead), dtype=np.float32))
        pieces.append(np.asarray(wav, dtype=np.float32))
        if i < len(segments) - 1:
            pieces.append(np.zeros(int(sr * (gaps[i] if i in gaps else (0.45 if para_end else 0.18) * fx["pause_mul"])), dtype=np.float32))
    if tail:
        pieces.append(np.zeros(int(sr * tail), dtype=np.float32))
    audio = np.concatenate(pieces)
    peak = float(np.abs(audio).max())
    if peak > 0.99:
        audio = audio * (0.99 / peak)
    duration = W.write_wav(req["out"], audio, sr)
    emit("progress", value=1.0)
    W.report_memory()
    result = {"path": req["out"], "seconds": round(duration, 2), "elapsed": round(time.time() - t0, 1), "sample_rate": sr, "text": text,
              "engine": "more", "model": spec.get("id"), "seed": seed, "adapted": False}
    if any(moods) and spec.get("id") not in TAGS:
        result["emotionHint"] = T("This model has no emotions by name, so the text was spoken plainly.")
    me = W.sample_print(voice) if p.get("likeness", True) else None
    if me is not None:
        try:
            result["likeness"] = round(float(W.likeness(W.voice_print(core.resample(audio, sr, W.SR)), me)), 3)
        except Exception:
            pass
    return result
