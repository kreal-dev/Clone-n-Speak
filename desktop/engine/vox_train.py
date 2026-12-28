"""Trains a VoxCPM2 LoRA on the phrases cns_dataset.py prepared: `python vox_train.py` with one JSON request on stdin.

The loop of VoxCPM's own scripts/train_voxcpm_finetune.py (Apache-2.0) cut down to one graphics card and a small set:
  - the frozen model is kept in bfloat16 and only the LoRA layers in float32, so it fits a 12 GB card (the original
    keeps everything in float32, about 9 GB before the first step);
  - audio is encoded once, before training, and the audio codec then leaves the memory;
  - every checkpoint is a complete LoRA folder (lora_weights.safetensors + lora_config.json) the Speech page can use.

Request: {model, manifest, out_dir, steps, lr, rank, batch, save_every, resume}. Events: cns_proto lines
(status, progress, train {step, loss, seconds_left, saved?}, result). A `stop` file in out_dir ends it after the current step, saved.
"""
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("CNS_SOURCES") or os.path.join(os.path.dirname(os.path.dirname(HERE)), "Sources"))
os.environ["USE_HUB_KERNELS"] = "NO"  # see worker_torch.py
import cns_proto as proto  # noqa: E402
import vox_engine  # noqa: E402


def lr_at(step, total, warmup, base):
    import math
    if step < warmup:
        return base * (step + 1) / warmup
    return base * 0.5 * (1 + math.cos(math.pi * (step - warmup) / max(1, total - warmup)))


def resume_point(out, load):
    """Where a stopped run goes on from: (step folder, step, optimizer state or None); None when no saved step is left.
    As on a Mac (Sources/cns_vox_train.py): the step the optimizer was saved with may have been deleted since, then the newest
    step still on disk is taken, with a fresh optimizer."""
    def whole(folder):
        return os.path.isfile(os.path.join(folder, "lora_weights.safetensors"))

    state = os.path.join(out, "optimizer.pt")
    if os.path.isfile(state):
        saved = load(state)
        if whole(saved["folder"]):
            return saved["folder"], int(saved["step"]), saved["optimizer"]
    steps = [(int(name[5:]), os.path.join(out, name)) for name in (os.listdir(out) if os.path.isdir(out) else [])
             if name.startswith("step-") and name[5:].isdigit() and whole(os.path.join(out, name))]
    if not steps:
        return None
    step, folder = max(steps)
    return folder, step, None


def save(model, cfg, out_dir, step, opt, base):
    from safetensors.torch import save_file
    folder = os.path.join(out_dir, "step-%05d" % step)
    os.makedirs(folder, exist_ok=True)
    save_file({n: p.detach().float().cpu().contiguous() for n, p in model.named_parameters() if "lora_" in n},
              os.path.join(folder, "lora_weights.safetensors"))
    with open(os.path.join(folder, "lora_config.json"), "w", encoding="utf-8") as f:
        json.dump({"base_model": "openbmb/VoxCPM2", "lora_config": cfg.model_dump()}, f, indent=1)
    import torch
    state = os.path.join(out_dir, "optimizer.pt")
    torch.save({"step": step, "optimizer": opt.state_dict(), "folder": folder}, state + ".part")
    os.replace(state + ".part", state)
    return folder


def main():
    proto.install_stdout_guard()
    req = proto.read_request()
    import numpy as np
    import soundfile as sf
    import torch
    if not torch.cuda.is_available():
        proto.fail("Training needs an NVIDIA graphics card.")
        return 1
    from voxcpm.model.voxcpm2 import LoRAConfig, VoxCPM2Model
    from voxcpm.training.packers import AudioFeatureProcessingPacker

    out, steps = req["out_dir"], int(req.get("steps") or 600)
    rank, batch, base_lr = int(req.get("rank") or 32), int(req.get("batch") or 1), float(req.get("lr") or 1e-4)
    every = int(req.get("save_every") or max(100, steps // 4))
    stop_file = os.path.join(out, "stop")
    os.makedirs(out, exist_ok=True)
    random.seed(7), torch.manual_seed(7)

    proto.status("Loading VoxCPM2…")
    cfg = LoRAConfig(enable_lm=True, enable_dit=True, enable_proj=False, r=rank, alpha=rank, dropout=0.0)
    with vox_engine.fast_init():
        model = VoxCPM2Model.from_local(req["model"], optimize=False, training=True, device="cuda", lora_config=cfg)
    for name, p in model.named_parameters():
        if "audio_vae" in name:
            continue
        p.data = p.data.float() if "lora_" in name else p.data.to(torch.bfloat16)

    proto.status("Reading the phrases…")
    base = os.path.dirname(req["manifest"])
    with open(req["manifest"], encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    vae = model.audio_vae.to("cuda").eval()
    packer = AudioFeatureProcessingPacker(dataset_cnt=1, max_len=model.config.max_length, patch_size=model.config.patch_size,
                                          feat_dim=model.config.feat_dim, audio_vae=vae)
    items = []
    import cns_core as core
    with torch.no_grad():
        for i, r in enumerate(rows):
            wav, sr = sf.read(os.path.join(base, r["audio"]), dtype="float32", always_2d=True)
            wav = core.resample(wav.mean(axis=1), sr, vae.sample_rate)
            ids = torch.tensor([model.text_tokenizer(r["text"])], dtype=torch.int32, device="cuda")
            packed = packer(audio_tokens=torch.from_numpy(np.asarray(wav))[None].cuda(), text_tokens=ids,
                            task_ids=torch.ones(1, dtype=torch.int32, device="cuda"),
                            dataset_ids=torch.zeros(1, dtype=torch.int32, device="cuda"), is_prompts=[False])
            items.append({k: v.cpu() for k, v in packed.items() if torch.is_tensor(v)})
            proto.progress(0.05 * (i + 1) / len(rows))
    del packer, vae, model.audio_vae
    model = model.to("cuda")
    model.train()
    torch.cuda.empty_cache()

    params = [p for n, p in model.named_parameters() if "lora_" in n]
    opt = torch.optim.AdamW(params, lr=base_lr, weight_decay=0.01)
    start = 0
    if req.get("resume"):
        point = resume_point(out, lambda path: torch.load(path, map_location="cuda", weights_only=True))
        if point is None:
            proto.fail("No saved steps are left: start the training again.")
            return 1
        folder_from, start, state = point
        if state is None:
            proto.emit("note", step=start)   # stays on the page for the whole run
        model.load_lora_weights(folder_from, device="cuda")
        if state is not None:
            opt.load_state_dict(state)
    accum = max(1, 4 // batch)
    warmup = min(50, max(1, steps // 10))
    total = start + steps
    order, t0, smooth, folder = [], time.time(), None, None
    keys = ("text_tokens", "text_mask", "audio_feats", "audio_mask", "loss_mask", "position_ids", "labels")

    def one():
        if not order:
            order.extend(random.sample(range(len(items)), len(items)))
        return items[order.pop()]

    proto.status("Training…")
    step = start
    for step in range(start + 1, total + 1):
        for g in opt.param_groups:
            g["lr"] = lr_at(step - start - 1, steps, warmup, base_lr)
        opt.zero_grad(set_to_none=True)
        shown = 0.0
        for _ in range(accum * batch):  # phrases differ in length: one at a time costs no padding and little memory
            x = one()
            with torch.autocast("cuda", dtype=torch.bfloat16):
                res = model(*[x[k].cuda() for k in keys], progress=(step - start) / steps)
                loss = sum(v for k, v in res.items() if k.startswith("loss/")) / (accum * batch)
            loss.backward()
            shown += float(res["loss/diff"].detach()) / (accum * batch)
        torch.nn.utils.clip_grad_norm_(params, 1.0)
        opt.step()
        smooth = shown if smooth is None else 0.95 * smooth + 0.05 * shown
        left = (time.time() - t0) / (step - start) * (total - step)
        proto.progress(0.05 + 0.95 * (step - start) / steps)
        stopping = os.path.exists(stop_file)
        if step % every == 0 or step == total or stopping:
            folder = save(model, cfg, out, step, opt, req["model"])
        if step % 5 == 0 or step == start + 1 or step == total or stopping:
            proto.emit("train", step=step, total=total, loss=round(smooth, 4), seconds_left=round(left),
                       peak_gb=round(torch.cuda.max_memory_reserved() / 1e9, 1))
        if stopping:
            os.remove(stop_file)
            break
    proto.result(lora=folder, step=step, loss=round(smooth or 0, 4), phrases=len(items), stopped=step < total)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        import traceback
        traceback.print_exc(file=sys.stderr)
        proto.fail("%s: %s" % (type(e).__name__, str(e).split("\n")[0][:300]))
        sys.exit(1)
