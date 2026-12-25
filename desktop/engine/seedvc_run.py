"""Runs Seed-VC's own inference.py (its folder is the working directory) on current library versions.

With --serve it stays: one JSON list of inference.py's arguments per line on stdin, "done" or "error" per line on the real
stdout. The models are loaded once, which is most of the time of a short phrase.
"""
import json
import os
import runpy
import sys

sys.path.insert(0, os.getcwd())
sys.argv[0] = "inference.py"

if __name__ == "__main__":
    import soundfile
    import torch
    import torchaudio

    def save(path, wav, rate, **kw):   # torchaudio 2.8 hands this to torchcodec, which the app does not ship
        soundfile.write(str(path), torch.as_tensor(wav).detach().cpu().numpy().T, rate, subtype="PCM_16")
    torchaudio.save = save
    # modules/length_regulator.py imports one class of the `dac` package, for a mode the installed model does not use:
    # an empty stand-in saves the package and its fifteen dependencies
    import types
    names = "dac", "dac.nn", "dac.nn.quantize"
    mods = [types.ModuleType(n) for n in names]
    mods[2].VectorQuantize = type("VectorQuantize", (torch.nn.Module,), {})
    mods[0].nn, mods[1].quantize = mods[1], mods[2]
    sys.modules.update(zip(names, mods))
    from modules.bigvgan.bigvgan import BigVGAN   # written for an older huggingface_hub, which passed two more arguments
    load = BigVGAN._from_pretrained.__func__
    BigVGAN._from_pretrained = classmethod(lambda cls, **kw: load(cls, **dict({"proxies": None, "resume_download": False}, **kw)))
    if sys.argv[1:] != ["--serve"]:
        runpy.run_path("inference.py", run_name="__main__")
        sys.exit(0)
    answers, sys.stdout = sys.stdout, sys.stderr   # what the program prints is a log, not an answer
    import argparse
    import traceback
    import inference
    loaded, load_models = [], inference.load_models

    def once(args):
        if not loaded:
            loaded.append(load_models(args))
        return loaded[0]
    inference.load_models = once
    for line in sys.stdin:
        a = json.loads(line)
        kw = {k[2:].replace("-", "_"): v for k, v in zip(a[::2], a[1::2])}
        args = argparse.Namespace(source=kw["source"], target=kw["target"], output=kw["output"], diffusion_steps=int(kw["diffusion_steps"]),
                                  length_adjust=float(kw["length_adjust"]), inference_cfg_rate=float(kw["inference_cfg_rate"]), f0_condition=False,
                                  auto_f0_adjust=False, semi_tone_shift=0, checkpoint=None, config=None, fp16=kw["fp16"] == "True")
        try:
            inference.main(args)
            print("done", file=answers, flush=True)
        except Exception:   # noqa: BLE001 - the app shows one line, the log has the rest
            traceback.print_exc()
            print("error", file=answers, flush=True)
