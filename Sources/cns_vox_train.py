"""Trains a VoxCPM2 LoRA on a Mac (Apple MLX), on the phrases cns_dataset.py prepared.

The loss and the settings are VoxCPM's own (Apache-2.0), the same as in desktop/engine/vox_train.py, so an adapter trained on
one system works on the others. What a Mac needs differently:
  - the frozen model stays in its 16-bit or 8-bit form and only the LoRA layers are 32-bit;
  - every layer is computed again on the way back instead of being remembered (mx.checkpoint): more time, far less memory;
  - it runs inside the speech engine, which loads nothing else meanwhile.

Command train_lora: {model, manifest, out_dir, steps, lr, rank, save_every, resume}. Events: status, progress, note {msg}, train {step,
total, loss, seconds_left, peak_gb}. A `stop` file in out_dir ends it after the current step, saved.
"""
import json
import math
import os
import random
import time

W = None  # the worker module (bind)


def bind(worker):
    global W
    W = worker


def lr_at(step, total, warmup, base):
    if step < warmup:
        return base * (step + 1) / warmup
    return base * 0.5 * (1 + math.cos(math.pi * (step - warmup) / max(1, total - warmup)))


def lean(model):
    """For training only: 16-bit activations (the position tables would turn them into 32-bit ones) and checkpointed layers."""
    import mlx.core as mx
    from mlx_audio.tts.models.voxcpm2 import minicpm
    if not hasattr(minicpm, "_cns_rotary"):
        minicpm._cns_rotary = rotary = minicpm.apply_rotary_pos_emb

        def typed(q, k, cos, sin):
            a, b = rotary(q, k, cos, sin)
            return a.astype(q.dtype), b.astype(k.dtype)
        minicpm.apply_rotary_pos_emb = typed
    layer = minicpm.MiniCPMDecoderLayer
    if not hasattr(layer, "_cns_call"):
        layer._cns_call = call = layer.__call__

        def again(self, *args, **kw):
            def run(params, *a, **k):
                self.update(params)
                return call(self, *a, **k)
            return mx.checkpoint(run)(self.trainable_parameters(), *args, **kw)
        layer.__call__ = again


def plain():
    """Puts back what lean() changed: speech runs without it."""
    from mlx_audio.tts.models.voxcpm2 import minicpm
    if hasattr(minicpm, "_cns_rotary"):
        minicpm.apply_rotary_pos_emb = minicpm._cns_rotary
        del minicpm._cns_rotary
    if hasattr(minicpm.MiniCPMDecoderLayer, "_cns_call"):
        minicpm.MiniCPMDecoderLayer.__call__ = minicpm.MiniCPMDecoderLayer._cns_call
        del minicpm.MiniCPMDecoderLayer._cns_call


def pack(model, feats, text):
    """One phrase as the model is taught it: text <audio start> sound <audio end>; the last sound patch says "stop"."""
    import mlx.core as mx
    ids = model._tokenize(text) + [model.audio_start_token]
    n, z = feats.shape[0], mx.zeros((1,) + feats.shape[1:])
    sound = [0.0] * len(ids) + [1.0] * n + [0.0]
    x = {"tokens": mx.array([ids + [0] * n + [model.audio_end_token]], dtype=mx.int32),
         "feats": mx.concatenate([mx.broadcast_to(z, (len(ids),) + z.shape[1:]), feats, z])[None],
         "sound": mx.array([sound]), "stop": len(ids) + n - 1}
    mx.eval(x["tokens"], x["feats"], x["sound"])
    return x


def noise(model, count):
    """The random part of the loss for `count` patches: VoxCPM's schedule (log-normal time, every tenth patch without its text)."""
    import mlx.core as mx
    return {"t": mx.sigmoid(mx.random.normal((count,)) - 0.4), "z": mx.random.normal((count, model.feat_dim, model.patch_size)),
            "keep": (mx.random.uniform(shape=(count,)) > 0.1).astype(mx.float32)}


def loss(model, x, rnd):
    """(diffusion loss, stop loss): VoxCPM2Model.forward + UnifiedCFM.compute_loss for one phrase."""
    import mlx.core as mx
    import mlx.nn as nn
    dtype = mx.bfloat16
    feats, sound = x["feats"].astype(dtype), x["sound"].astype(dtype)[..., None]
    lm = model.args.lm_config
    embed = model.enc_to_lm_proj(model.feat_encoder(feats))
    words = model.base_lm.embed_tokens(x["tokens"]).astype(dtype) * (lm.scale_emb if lm.use_mup else 1.0)
    out, _ = model.base_lm((1 - sound) * words + sound * embed, mask="causal")
    q = mx.tanh(model.fsq_layer.in_proj(out))
    q = q + mx.stop_gradient(mx.round(q * model.fsq_layer.scale) / model.fsq_layer.scale - q)  # rounding must not stop the gradient
    out = model.fsq_layer.out_proj(q) * sound + out * (1 - sound)
    rest, _ = model.residual_lm(model.fusion_concat_proj(mx.concatenate([out, sound * embed], axis=-1)), mask="causal")

    def before(v):  # what is known when a patch is spoken: everything up to the one before it
        return mx.concatenate([mx.zeros_like(v[:, :1]), v[:, :-1]], axis=1)
    hidden = before(out)
    mu = mx.concatenate([model.lm_to_dit_proj(hidden), model.res_to_dit_proj(before(rest))], axis=-1)[0]
    x1, cond = x["feats"][0].transpose(0, 2, 1), before(feats)[0].transpose(0, 2, 1)
    t = rnd["t"][:, None, None]
    y = (1 - t) * x1 + t * rnd["z"]
    v = model.feat_decoder.estimator(y.astype(dtype), mu * rnd["keep"][:, None].astype(dtype), rnd["t"].astype(dtype), cond,
                                     mx.zeros_like(rnd["t"]).astype(dtype))
    mask = x["sound"][0]
    square = ((v.astype(mx.float32) - (rnd["z"] - x1)) ** 2).mean(axis=1)            # [patches, 4]
    diff = (square * mask[:, None]).sum() / (mask.sum() * model.patch_size)
    label = mx.zeros((mask.shape[0],), dtype=mx.int32)
    label[x["stop"]] = 1
    logits = model.stop_head(nn.silu(model.stop_proj(hidden)))[0].astype(mx.float32)
    return diff, (nn.losses.cross_entropy(logits, label) * mask).sum() / mask.sum()


def save(model, cfg, out_dir, step, opt):
    import mlx.core as mx
    from mlx.utils import tree_flatten
    import cns_vox_mlx as vox
    folder = os.path.join(out_dir, "step-%05d" % step)
    os.makedirs(folder, exist_ok=True)
    weights = {}
    for parent, attr, name in vox.lora_layers(model, cfg):
        layer = getattr(parent, attr)
        weights[name + ".lora_A"], weights[name + ".lora_B"] = layer.lora_A, layer.lora_B
    mx.save_safetensors(os.path.join(folder, "lora_weights.safetensors"), weights)
    with open(os.path.join(folder, "lora_config.json"), "w", encoding="utf-8") as f:
        json.dump({"base_model": "openbmb/VoxCPM2", "lora_config": cfg}, f, indent=1)
    state = os.path.join(out_dir, "optimizer.safetensors")
    mx.save_safetensors(state + ".part.safetensors", dict(tree_flatten(opt.state)), {"step": str(step), "folder": os.path.basename(folder)})
    os.replace(state + ".part.safetensors", state)
    return folder


def resume_point(out):
    """Where a stopped run goes on from: (step folder, step, optimizer state or None); None when no saved step is left.

    The optimizer state names the folder it was saved with. That folder may have been deleted since (on the Models page or in
    the Finder): then the newest step still on disk is taken, with a fresh optimizer — the old one belongs to other weights."""
    import mlx.core as mx

    def whole(folder):
        return os.path.isfile(os.path.join(folder, "lora_weights.safetensors"))

    state = os.path.join(out, "optimizer.safetensors")
    if os.path.isfile(state):
        arrays, info = mx.load(state, return_metadata=True)
        folder = os.path.join(out, info["folder"])
        if whole(folder):
            return folder, int(info["step"]), arrays
    steps = [(int(name[5:]), os.path.join(out, name)) for name in (os.listdir(out) if os.path.isdir(out) else [])
             if name.startswith("step-") and name[5:].isdigit() and whole(os.path.join(out, name))]
    if not steps:
        return None
    step, folder = max(steps)
    return folder, step, None


def cmd_train_lora(req):
    import mlx.core as mx
    import mlx.nn as nn
    import mlx.optimizers as optim
    from mlx.utils import tree_map, tree_unflatten
    import cns_vox_mlx as vox
    T, status, emit = W.T, W.status, W.emit
    out, steps, base_lr = req["out_dir"], int(req.get("steps") or 600), float(req.get("lr") or 1e-4)
    every, stop_file = int(req.get("save_every") or max(100, steps // 4)), os.path.join(out, "stop")
    os.makedirs(out, exist_ok=True)
    point = resume_point(out) if req.get("resume") else None
    if req.get("resume") and point is None:
        raise RuntimeError(T("No saved steps are left: start the training again."))
    W.unload_tts(), W.unload_stt(), W.vox_unload()
    status(T("Loading VoxCPM2…"))
    mx.set_cache_limit(512 * 1024 * 1024)
    mx.random.seed(7)
    rng = random.Random(7)
    model = vox.load(req["model"])
    try:
        cfg = vox.lora_config(r=int(req.get("rank") or 32), alpha=int(req.get("rank") or 32))
        start, resumed, before = 0, None, None
        if point:
            folder, start, resumed = point
            if resumed is None:
                gone = T("The last saved step is gone: continuing from step {n}.", n=start)
                status(gone)
                emit("note", msg=gone)  # the next status replaces it; the page shows the note for the whole run
            cfg = vox.lora_config(folder)
            before = mx.load(os.path.join(folder, "lora_weights.safetensors"))
            mx.eval(before, resumed or {})  # MLX reads a file when it is needed: by then a new one is in its place
        model.freeze()
        for parent, attr, name in vox.lora_layers(model, cfg):
            layer = vox.wrap(getattr(parent, attr), cfg["r"], cfg["alpha"])
            if before is not None:
                layer.lora_A, layer.lora_B = before[name + ".lora_A"], before[name + ".lora_B"]
            layer.freeze()
            layer.unfreeze(keys=["lora_A", "lora_B"], recurse=False)
            setattr(parent, attr, layer)

        status(T("Reading the phrases…"))
        base, items = os.path.dirname(req["manifest"]), []
        with open(req["manifest"], encoding="utf-8") as f:
            rows = [json.loads(line) for line in f if line.strip()]
        for i, r in enumerate(rows):
            items.append(pack(model, vox.prompt(model, os.path.join(base, r["audio"]), None)["ref"], r["text"]))
            emit("progress", value=0.05 * (i + 1) / len(rows))
        model.pop("audio_vae")  # its work is done
        lean(model)
        mx.clear_cache()
        mx.reset_peak_memory()

        opt = optim.AdamW(learning_rate=base_lr, weight_decay=0.01, bias_correction=True)
        opt.init(model.trainable_parameters())
        if resumed is not None:
            opt.state = tree_unflatten(list(resumed.items()))

        def objective(x, rnd):
            diff, stop = loss(model, x, rnd)
            return diff + stop, diff
        step_fn = nn.value_and_grad(model, objective)
        warmup, total, accum = min(50, max(1, steps // 10)), start + steps, 4
        order, t0, smooth, folder, step = [], time.time(), None, None, start
        status(T("Training…"))
        for step in range(start + 1, total + 1):
            grads, shown = None, 0.0
            for _ in range(accum):  # phrases differ in length: one at a time costs no padding and little memory
                if not order:
                    order = rng.sample(range(len(items)), len(items))
                x = items[order.pop()]
                (_, diff), g = step_fn(x, noise(model, x["feats"].shape[1]))
                grads = g if grads is None else tree_map(lambda a, b: a + b, grads, g)
                mx.eval(grads, diff)
                shown += diff.item() / accum
            grads, _ = optim.clip_grad_norm(tree_map(lambda a: a / accum, grads), 1.0)
            opt.learning_rate = lr_at(step - start - 1, steps, warmup, base_lr)
            opt.update(model, grads)
            mx.eval(model.trainable_parameters(), opt.state)
            smooth = shown if smooth is None else 0.95 * smooth + 0.05 * shown
            emit("progress", value=0.05 + 0.95 * (step - start) / steps)
            stopping = os.path.exists(stop_file)
            if step % every == 0 or step == total or stopping:
                folder = save(model, cfg, out, step, opt)
            if step % 5 == 0 or step == start + 1 or step == total or stopping:
                emit("train", step=step, total=total, loss=round(smooth, 4), peak_gb=round(mx.get_peak_memory() / 1e9, 1),
                     seconds_left=round((time.time() - t0) / (step - start) * (total - step)))
            if stopping:
                os.remove(stop_file)
                break
        return {"lora": folder, "step": step, "loss": round(smooth or 0, 4), "phrases": len(items), "stopped": step < total}
    finally:
        plain()
        del model
        W._free()


COMMANDS = {"train_lora": cmd_train_lora}
