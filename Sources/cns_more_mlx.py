"""The models of cns_more.py on Apple MLX: mlx-audio loads and runs every one of them."""
import cns_folder

W = None
_model = None
_key = None

QWEN = {"zh": "chinese", "en": "english", "ja": "japanese", "ko": "korean", "de": "german", "fr": "french", "ru": "russian",
        "pt": "portuguese", "es": "spanish", "it": "italian"}


def bind(worker):
    global W
    W = worker


def unload():
    global _model, _key
    if _model is None:
        return
    _model = _key = None
    W._free()


def ensure(spec, low_memory=False):
    """spec = {"path", "id"}. Only one speech model stays in memory."""
    global _model, _key
    if not spec.get("path"):
        raise RuntimeError(W.T("This model is not downloaded yet: see the Models page."))
    if _model is not None and _key == spec["path"]:
        return _model
    unload()
    W.unload_tts()
    W.vox_unload()   # VoxCPM2 too
    if low_memory:
        W.unload_stt()
    W._mx().set_cache_limit(256 * 1024 * 1024)   # without it a large model fills the memory of the Mac with its own leftovers
    W.status(W.T("Loading the model…"))
    from mlx_audio.tts.utils import load_model
    _model = load_model(cns_folder.clean(spec["path"]))
    _key = spec["path"]
    W.emit("model_loaded", path=spec["path"], engine="more")
    return _model


def asked(model_id, voice, language, kw):
    """What generate() of this model is called with: its authors' defaults, the recording and the language."""
    out = {"ref_audio": voice["audio"], "ref_text": voice.get("ref_text") or None, "lang_code": language or "en", "verbose": False}
    if kw.get("speed", 1.0) != 1.0:
        out["speed"] = kw["speed"]
    if model_id == "qwen3-tts-base":
        out["lang_code"] = QWEN.get(language or "", "auto")
    if model_id == "zonos3-mini":
        out.pop("ref_text")
    return out


def take(model, model_id, text, voice, language, kw):
    import mlx.core as mx
    import numpy as np
    mx.random.seed(kw["seed"])
    parts = list(model.generate(text=text, **asked(model_id, voice, language, kw)))
    if not parts:
        return np.zeros(0, dtype=np.float32), 24000
    return np.concatenate([np.array(x.audio.astype(mx.float32)).reshape(-1) for x in parts]), int(parts[0].sample_rate)
