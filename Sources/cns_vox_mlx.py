"""VoxCPM2 on Apple MLX: the model behind cns_vox.py on a Mac.

mlx-audio brings the network; the loop around it is ours, because the app needs what its generate() has not: a take sent in
pieces while it is being spoken, one encoding of the voice for a whole text, the retry of a runaway take, and LoRA adapters
(the folders VoxCPM itself trains: lora_weights.safetensors + lora_config.json, the same on every system).
"""
import json
import os
import re
import time

W = None  # the worker module (bind)
_model = None
_key = None

PREFIX = 4       # patches of the sample's end that lead into an exact copy, as in the original
CONTEXT = 6      # patches decoded again in front of every new piece of a live take: the decoder looks back about 4
PIECE = 4        # patches per piece of a live take (0.64 s)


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
    """spec = {"path", "lora"}. Only one speech model stays in memory."""
    global _model, _key
    if not spec or not spec.get("path"):
        raise RuntimeError(W.T("VoxCPM2 is not installed. Download it on the Models page."))
    key = (spec["path"], spec.get("lora"))
    if _model is not None and _key == key:
        return _model
    W.vox_unload()   # this one and the other models of the catalog
    W.unload_tts()
    if low_memory:
        W.unload_stt()
    W._mx().set_cache_limit(int(spec.get("cache_mb", 128)) * 1024 * 1024)
    W.status(W.T("Loading VoxCPM2…"))
    t0 = time.time()
    _model, _key = load(spec["path"], spec.get("lora")), key
    W.status(W.T("Model loaded in {sec} s", sec=f"{time.time() - t0:.0f}"))
    W.emit("model_loaded", path=spec["path"], lora=spec.get("lora"), engine="voxcpm2")
    W.report_memory()
    return _model


def load(path, lora=None):
    import mlx.core as mx
    from mlx_audio.tts.utils import load_model
    import cns_folder
    model = load_model(cns_folder.clean(path))
    align_encoder(model)
    if lora:
        apply_lora(model, lora)
    mx.eval(model.parameters())
    return model


def align_encoder(model):
    """mlx-audio 0.5.9 pads the layer of the sample's encoder that steps by 5 with one value too many, so every voice sample is
    read shifted (0.97 correlation with the original encoder instead of 1.00). One value less brings it back."""
    import mlx.core as mx
    import mlx.nn as nn
    for block in model.audio_vae.encoder.blocks.layers:
        conv = block.conv
        if conv.stride % 2 == 0 or hasattr(conv, "output_padding") or not hasattr(conv, "pad_val"):
            continue

        class Aligned(type(conv)):
            def __call__(self, x):
                return nn.Conv1d.__call__(self, mx.pad(x, ((0, 0), (self.pad_val * 2 - 1, 0), (0, 0))))
        conv.__class__ = Aligned


# --------------------------------------------------------------------------
# LoRA
# --------------------------------------------------------------------------
def lora_layers(model, cfg):
    """[(parent module, attribute, full name)] of the linear layers the adapter sits on, named as VoxCPM names them."""
    out = []

    def walk(root, prefix, names):
        for k, layer in enumerate(root.layers):
            for n in names:
                if n in layer.self_attn:
                    out.append((layer.self_attn, n, "%s.layers.%d.self_attn.%s" % (prefix, k, n)))
                elif n in layer.mlp:
                    out.append((layer.mlp, n, "%s.layers.%d.mlp.%s" % (prefix, k, n)))
    if cfg.get("enable_lm"):
        walk(model.base_lm, "base_lm", cfg["target_modules_lm"])
        walk(model.residual_lm, "residual_lm", cfg["target_modules_lm"])
    if cfg.get("enable_dit"):
        walk(model.feat_decoder.estimator.decoder, "feat_decoder.estimator.decoder", cfg["target_modules_dit"])
    if cfg.get("enable_proj"):
        out += [(model, n, n) for n in cfg["target_proj_modules"] if n in model]
    return out


def lora_config(folder=None, **values):
    """The settings an adapter was trained with (VoxCPM's own defaults where the folder does not say)."""
    attention = ["q_proj", "v_proj", "k_proj", "o_proj"]
    cfg = {"enable_lm": True, "enable_dit": True, "enable_proj": False, "r": 8, "alpha": 16, "dropout": 0.0,
           "target_modules_lm": attention, "target_modules_dit": attention,
           "target_proj_modules": ["enc_to_lm_proj", "lm_to_dit_proj", "res_to_dit_proj", "fusion_concat_proj"]}
    if folder:
        try:
            with open(os.path.join(folder, "lora_config.json"), encoding="utf-8") as f:
                cfg.update(json.load(f)["lora_config"])
        except (OSError, ValueError, KeyError):
            pass
    cfg.update(values)
    return cfg


def wrap(base, rank, alpha):
    """base(x) + x·Aᵀ·Bᵀ·alpha/rank. The base layer may be quantized: it is left alone."""
    import math
    import mlx.core as mx
    import mlx.nn as nn

    class LoRALinear(nn.Module):
        def __init__(self):
            super().__init__()
            quantized = isinstance(base, nn.QuantizedLinear)
            rows, cols = base.weight.shape
            if quantized:
                cols = cols * 32 // base.bits
            self.base = base
            self._scale = alpha / rank
            bound = 1 / math.sqrt(cols)  # kaiming_uniform(a=√5), as in VoxCPM
            self.lora_A = mx.random.uniform(-bound, bound, (rank, cols))
            self.lora_B = mx.zeros((rows, rank))

        def __call__(self, x):
            y = self.base(x)
            return y + (((x @ self.lora_A.T) @ self.lora_B.T) * self._scale).astype(y.dtype)
    return LoRALinear()


def apply_lora(model, folder):
    import mlx.core as mx
    weights = mx.load(os.path.join(folder, "lora_weights.safetensors"))
    cfg = lora_config(folder)
    used = 0
    for parent, attr, name in lora_layers(model, cfg):
        a, b = weights.get(name + ".lora_A"), weights.get(name + ".lora_B")
        if a is None or b is None:
            continue
        layer = wrap(getattr(parent, attr), a.shape[0], cfg["alpha"])
        layer.lora_A, layer.lora_B = a.astype(mx.bfloat16), b.astype(mx.bfloat16)
        setattr(parent, attr, layer)
        used += 1
    if not used:
        raise RuntimeError(W.T("This LoRA is not for VoxCPM2."))


# --------------------------------------------------------------------------
# Speaking
# --------------------------------------------------------------------------
def sample_rate(model):
    return model.sample_rate


def load_codec(spec):
    return load(spec["path"])


def codec(model):
    """(sound at `rate` -> sound at 48 kHz, rate, samples per latent) from the model's sound codec alone."""
    import mlx.core as mx
    import numpy as np
    vae, rate, chunk = model.audio_vae, model._encode_sample_rate, model.audio_vae.chunk_size * model.patch_size

    def encode(x):
        z = vae.encode(mx.array(x)[None, :], rate)
        z = z[0] if isinstance(z, tuple) else z
        return np.array(vae.decode(z).astype(mx.float32)).ravel()
    return encode, rate, chunk


def prompt(model, audio, text):
    """The recording the voice comes from, encoded once for all phrases; with its text the take continues it word for word."""
    import mlx.core as mx
    import numpy as np
    rate = model._encode_sample_rate
    wav = np.asarray(W.load_mono(audio, rate), dtype=np.float32)
    patch = model.patch_size * model.audio_vae.chunk_size
    pad = -len(wav) % patch

    def encode(x):
        z = model.audio_vae.encode(mx.array(x)[None, None, :], rate).squeeze(0)
        return z[: len(x) // patch * model.patch_size].reshape(-1, model.patch_size, z.shape[-1])
    who = {"ref": encode(np.pad(wav, (0, pad)))}
    if text:
        who.update(text=text, tail=encode(np.pad(wav, (pad, 0))))
    mx.eval([v for k, v in who.items() if k != "text"])
    return who


def _sequence(model, text, who):
    """What the model reads: [sample] text <audio start> [the sample again, to be continued]."""
    import mlx.core as mx
    who = who or {}
    ids = model._tokenize(who.get("text", "") + text) + [model.audio_start_token]
    dim = model.audio_vae.latent_dim
    tokens, feats, is_text = [ids], [mx.zeros((len(ids), model.patch_size, dim))], [[1.0] * len(ids)]
    if "ref" in who:
        n, z = who["ref"].shape[0], mx.zeros((1, model.patch_size, dim))
        tokens.insert(0, [model.ref_audio_start_token] + [0] * n + [model.ref_audio_end_token])
        feats.insert(0, mx.concatenate([z, who["ref"], z]))
        is_text.insert(0, [1.0] + [0.0] * n + [1.0])
    if "tail" in who:
        n = who["tail"].shape[0]
        tokens.append([0] * n), feats.append(who["tail"]), is_text.append([0.0] * n)
    mask = mx.array(sum(is_text, []))[None]
    return mx.array(sum(tokens, []), dtype=mx.int32)[None], mx.concatenate(feats)[None], mask, 1 - mask


def _patches(model, text, who, steps, cfg, max_len, min_len=2):
    """Yields the latent patches [1, 1, P, D] of a take, one every 0.16 s of sound."""
    import mlx.core as mx
    import mlx.nn as nn
    tokens, feats, text_mask, audio_mask = _sequence(model, text, who)
    lm = model.args.lm_config
    embed = model.enc_to_lm_proj(model.feat_encoder(feats))
    words = model.base_lm.embed_tokens(tokens) * (lm.scale_emb if lm.use_mup else 1.0)
    out, cache = model.base_lm(text_mask[..., None] * words + audio_mask[..., None] * embed)
    out = model.fsq_layer(out) * audio_mask[..., None] + out * text_mask[..., None]
    rest, rest_cache = model.residual_lm(model.fusion_concat_proj(mx.concatenate([out, audio_mask[..., None] * embed], axis=-1)))
    hidden, rest_hidden, last = out[:, -1], rest[:, -1], feats[:, -1]
    for i in range(max_len):
        mu = mx.concatenate([model.lm_to_dit_proj(hidden), model.res_to_dit_proj(rest_hidden)], axis=-1)
        last = model.feat_decoder.sample(mu=mu, n_timesteps=steps, patch_size=model.patch_size, cond=last.transpose(0, 2, 1),
                                         cfg_value=cfg).transpose(0, 2, 1)
        end = mx.argmax(model.stop_head(nn.silu(model.stop_proj(hidden))), axis=-1)
        mx.eval(last, end)
        yield last[:, None]
        if i > min_len and end.item() == 1:
            return
        embed = model.enc_to_lm_proj(model.feat_encoder(last[:, None]))
        out, cache = model.base_lm(inputs_embeds=embed, cache=cache)
        hidden = model.fsq_layer(out[:, -1])
        rest, rest_cache = model.residual_lm(inputs_embeds=model.fusion_concat_proj(mx.concatenate([hidden[:, None], embed], axis=-1)), cache=rest_cache)
        rest_hidden = rest[:, -1]


def _decode(model, patches, skip):
    """Sound of the patches after the first `skip` (they only lead in: the decoder is causal)."""
    import mlx.core as mx
    import numpy as np
    z, step = mx.concatenate(patches, axis=1), model.patch_size * model.audio_vae.decode_chunk_size
    wav = model.audio_vae.decode(z.reshape(1, -1, model.feat_dim)).flatten()[skip * step: len(patches) * step]  # it adds a few samples
    return np.array(wav.astype(mx.float32))


def take(model, text, who, kw, live):
    """One phrase. With `live` its pieces are also sent while it is being spoken."""
    import mlx.core as mx
    import numpy as np
    import cns_vox
    mx.random.seed(kw["seed"])
    text = re.sub(r"\s+", " ", text)
    runaway = int(len(model._tokenize(text)) * 6 + 10)  # longer than any speech of this text: it lost the thread
    limit = min(runaway, kw["max_len"])
    lead = [who["tail"][k][None, None] for k in range(max(0, len(who["tail"]) - PREFIX + 1), len(who["tail"]))] if who and "tail" in who else []
    if live:
        done, new, sound = list(lead), 0, []

        def send():
            back = done[-(new + CONTEXT):]
            sound.append(_decode(model, back, len(back) - new))
            cns_vox.send_chunk(sound[-1], sample_rate(model))
        for i, z in enumerate(_patches(model, text, who, kw["steps"], kw["cfg"], limit)):
            cns_vox.patched(i + 1)
            done.append(z)
            new += 1
            if new == PIECE:
                send()
                new = 0
        if new:
            send()
        return np.concatenate(sound) if sound else np.zeros(1, dtype=np.float32)
    for _ in range(3 if kw["retry"] else 1):
        patches = []
        for z in _patches(model, text, who, kw["steps"], kw["cfg"], limit):
            patches.append(z)
            cns_vox.patched(len(patches))
        if len(patches) < runaway - 10:
            break
    return _decode(model, lead + patches, len(lead))
