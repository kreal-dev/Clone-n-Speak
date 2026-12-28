"""VoxCPM2 on PyTorch (Windows and Linux): the model behind Sources/cns_vox.py, which holds everything else."""
import contextlib
import os
import sys
import time

import cns_vox
from cns_vox import LANGUAGES, MOODS, instruction  # noqa: F401

W = None  # the worker module (bind)
_device = None
_model = None
_key = None


def bind(worker, device):
    global W, _device
    W, _device = worker, device
    cns_vox.bind(worker, sys.modules[__name__])


def unload():
    global _model, _key
    if _model is None:
        return
    _model = _key = None
    W._free()


def sample_rate(model):
    return model.tts_model.sample_rate


def load_codec(spec):
    from voxcpm import VoxCPM
    with fast_init():
        return VoxCPM(spec["path"], zipenhancer_model_path=None, enable_denoiser=False, optimize=False, device=_device())


def codec(model):
    """(sound at `rate` -> sound at 48 kHz, rate, samples per latent) from the model's sound codec alone."""
    import numpy as np
    import torch
    tts = model.tts_model
    vae, rate = tts.audio_vae, getattr(tts, "_encode_sample_rate", 16000)
    chunk = int(getattr(vae, "chunk_size", 640) * tts.config.patch_size)

    def encode(x):
        p = next(vae.parameters())
        with torch.inference_mode():
            z = vae.encode(torch.from_numpy(x)[None, None].to(p.device, p.dtype), rate)
            z = z[0] if isinstance(z, tuple) else z
            return vae.decode(z).float().cpu().numpy().ravel().astype(np.float32)
    return encode, rate, chunk


def prompt(model, audio, text):
    """The recording the voice comes from; with its text the take continues it word for word."""
    return dict({"reference_wav_path": audio}, **({"prompt_wav_path": audio, "prompt_text": text} if text else {}))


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
    W.report_memory()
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


def take(model, text, who, kw, live):
    """One phrase. With `live` its chunks are also sent while it is being spoken."""
    import numpy as np
    import torch
    torch.manual_seed(kw["seed"])  # the released voxcpm has no seed argument of its own (only its git version)
    args = dict(who or {}, cfg_value=kw["cfg"], inference_timesteps=kw["steps"], max_len=kw["max_len"], retry_badcase=kw["retry"])
    if not live:
        count = [0]

        def made(*_):   # the flow decoder runs once per latent patch
            count[0] += 1
            cns_vox.patched(count[0])
        flow = getattr(model.tts_model, "feat_decoder", None)
        hook = flow.register_forward_hook(made) if hasattr(flow, "register_forward_hook") else None
        try:
            return np.asarray(model.generate(text=text, **args), dtype=np.float32)
        finally:
            if hook:
                hook.remove()
    args["retry_badcase"] = False  # a retry cannot take back what was already played
    parts = []
    for chunk in model.generate_streaming(text=text, **args):
        chunk = np.asarray(chunk, dtype=np.float32)
        parts.append(chunk)
        cns_vox.patched(round(sum(map(len, parts)) * 6.25 / sample_rate(model)))
        cns_vox.send_chunk(chunk, sample_rate(model))
    return np.concatenate(parts) if parts else np.zeros(1, dtype=np.float32)
