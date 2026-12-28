#!/usr/bin/env python3
"""How long OmniVoice takes to say a phrase and how many letters Whisper mishears, for every speed (story M5).

Run with the engine's own Python, models from the shared cache (nothing is downloaded), one heavy job at a time:
    pace_probe.py OUT   what the app gives for each mood and speed (worker.cmd_synth), rows in OUT/rows.json
The voices are synthetic: none, and a clone of the model's own 1.0 take."""
import glob
import json
import os
import re
import sys
from pathlib import Path

os.environ["HF_HUB_OFFLINE"] = os.environ["OV_OFFLINE"] = "1"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Sources"))
import worker as W  # noqa: E402

TEXT = {
    "ru": "Утром мы вышли из дома пораньше, чтобы спокойно дойти до реки, посмотреть на лодки и вернуться к обеду домой.",
    "en": "We left the house early in the morning so that we could walk to the river, look at the old boats "
          "and still be back home for lunch.",
}
SEED = 1234


def cached(name):
    return sorted(glob.glob(os.path.expanduser(f"~/.cache/huggingface/hub/models--mlx-community--{name}/snapshots/*")))[-1]


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    W._proto = open(os.devnull, "w")
    spec = {"path": cached("OmniVoice-bf16"), "bits": 16}
    tts = W.ensure_tts(spec)
    takes = []  # (voice, language, speed, mood, stretch, file)
    voices = {}
    for lang, text in TEXT.items():
        ref = str(out / f"ref-{lang}.wav")
        W.write_wav(ref, W._speak(tts, text, lang, None, {}, seed=SEED))
        voices[lang] = {"audio": ref, "ref_text": text, "prompt": str(out / f"ref-{lang}.npz")}
    src = (Path(W.__file__).parent / "OVStore.m").read_text(encoding="utf-8")
    moods = {m: {"intonation": float(i), "energy": float(e), "pitch": float(p), "tone": float(t), "pauses": float(u)}
             for m, i, e, p, t, u in re.findall(
                 r'@"id": @"(\w+)".*?@"styleIntonation": @(\S+?), @"styleEnergy": @(\S+?), @"stylePitch": @(\S+?), '
                 r'@"styleTone": @(\S+?), @"stylePauses": @([\d.]+)', src)}
    cases = {"clone": [(1.0, m) for m in moods] + [(s, "neutral") for s in (0.5, 0.7, 1.4, 2.0)],
             "none": [(s, "neutral") for s in (0.5, 0.7, 1.0, 1.4, 2.0)]}
    stretched = []
    change = W.sys.modules["cns_vox"]._change_speed
    W.sys.modules["cns_vox"]._change_speed = lambda wav, sr, k: stretched.append(k) or change(wav, sr, k)
    for who in ("none", "clone"):
        for lang, text in TEXT.items():
            for speed, mood in cases[who]:
                path = str(out / f"{who}-{lang}-{speed}-{mood}.wav")
                voice = voices[lang] if who == "clone" else None
                W.cmd_synth({"text": text, "language": lang, "voice": voice, "out": path, "model": spec,
                             "params": {"speed": speed, "seed": SEED, "likeness": False, "style": moods[mood]}})
                takes.append((who, lang, speed, mood, round(stretched[-1], 3), path))
                print(who, lang, speed, mood, "spoken", file=sys.stderr, flush=True)
    W.unload_tts()
    stt = W.ensure_stt(cached("whisper-large-v3-turbo-asr-fp16"), False, 16)
    rows = []
    for who, lang, speed, mood, stretch, path in takes:
        wav = W.load_mono(path)
        heard = W.transcribe_wave(stt, wav, lang)
        row = {"voice": who, "lang": lang, "speed": speed, "mood": mood, "stretch": stretch, "seconds": round(len(wav) / W.SR, 2),
               "cer": round(100 * W.char_error_rate(TEXT[lang], heard), 1), "heard": heard}
        rows.append(row)
        print("ROW", who, lang, speed, mood, stretch, row["seconds"], row["cer"], file=sys.stderr, flush=True)
    (out / "rows.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
