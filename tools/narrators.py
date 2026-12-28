#!/usr/bin/env python3
"""Makes the native narrators shipped in Sources/narrators (run once, by hand; needs the models in the HF cache).

A narrator is a voice no living person owns: VoxCPM2 designs it by description, OmniVoice by tags for Ukrainian (VoxCPM2
does not speak it). It reads bridge_text of the language; of the takes, one that Whisper finds native (>= 0.9) and that
stands 40 dB above its noise is kept, the most periodic (clean, not robotic) first.

    "$HOME/Library/Application Support/Clone'n'Speak/runtime/.venv/bin/python" tools/narrators.py en-f de-m de-f uk-m …
"""
import glob
import os
import sys
import tempfile

SRC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "Sources")
sys.path.insert(0, SRC)
os.environ["HF_HUB_OFFLINE"] = "1"

import numpy as np  # noqa: E402

import cns_accent  # noqa: E402
import cns_vox  # noqa: E402
import worker as W  # noqa: E402

NAMES = dict(cns_vox._NAMES, en="English", nl="Dutch", tr="Turkish", cs="Czech")
DESCRIPTIONS = (
    "A native {name} {who} in {their} thirties, clear warm medium-low voice, {accent}, natural calm delivery, "
    "clean studio recording, no audible breaths",
    "A native {name} {who} in {their} twenties, clear bright medium voice, {accent}, conversational, "
    "clean studio recording, no audible breaths",
    "A native {name} {who} audiobook narrator, smooth clear voice, precise articulation, clean studio recording, no audible breaths")
TAGS = ("young adult", "middle-aged")
CLEAR, CLEAN_DB = 0.9, 40.0


def model(name):
    return glob.glob(os.path.expanduser("~/.cache/huggingface/hub/models--mlx-community--%s/snapshots/*" % name))[0]


def quality(wav, sr):
    """(signal to noise in dB, harmonicity 0…1): noise is what is heard between the sounds, a clean voice is periodic."""
    n = int(sr * 0.02)
    db = 20 * np.log10(np.sqrt((wav[: len(wav) // n * n].reshape(-1, n) ** 2).mean(axis=1)) + 1e-7)
    loud = np.where(db > db.max() - 30)[0]
    inside = db[loud[0]: loud[-1] + 1]
    quiet = inside[inside <= np.percentile(inside, 12)]
    w, periodic = int(sr * 0.04), []
    for a in range(0, len(wav) - w, w // 2):
        s = wav[a: a + w] * np.hanning(w)
        if 20 * np.log10(np.sqrt((s ** 2).mean()) + 1e-7) < db.max() - 22:
            continue
        c = np.fft.irfft(np.abs(np.fft.rfft(s, 2 * w)) ** 2)[:w]
        r = c / (c[0] + 1e-9) / (1 - np.arange(w) / w + 1e-3)
        periodic.append(r[int(sr / 300): int(sr / 70)].max())
    return float(db.max() - quiet.mean()), float(np.median(np.clip(periodic, 0, 0.999)))


def vox_takes(wanted, folder):
    import cns_core as core
    engine = cns_vox._engine
    m = engine.ensure({"path": model("VoxCPM2-8bit")}, False)
    sr = int(engine.sample_rate(m))
    for language, gender in wanted:
        who, their = ("man", "his") if gender == "m" else ("woman", "her")
        accent = "General American accent" if language == "en" else "native %s pronunciation" % NAMES[language]
        phrase = W._BRIDGE[language]
        for i, text in enumerate(DESCRIPTIONS):
            words = "(%s)%s" % (text.format(name="American" if language == "en" else NAMES[language], who=who,
                                            their=their, accent=accent), phrase)
            kw = {"cfg": 2.0, "steps": 10, "retry": True, "seed": int(os.environ.get("NARRATOR_SEED", "71")) * (i + 1), "max_len": cns_vox._max_len(phrase)}
            wav = W.polish(engine.take(m, words, None, kw, False), sr, pad=0.0, trim=False)
            W.write_wav(os.path.join(folder, "%s-%s-%d.wav" % (language, gender, i)), core.resample(wav, sr, W.SR))
        print("read", language, gender, flush=True)
    engine.unload()


def omni_takes(wanted, folder):
    tts = W.ensure_tts({"path": model("OmniVoice-bf16"), "bits": 16})
    for language, gender in wanted:
        for i, (age, seed) in enumerate((a, s) for a in TAGS for s in (3, 8)):
            how = W.clean_instruct("%s, moderate pitch, %s" % ("male" if gender == "m" else "female", age), language)
            wav = W._speak(tts, W._BRIDGE[language], language, None, {"instruct": how}, seed=seed, trim=False)
            W.write_wav(os.path.join(folder, "%s-%s-%d.wav" % (language, gender, i)), wav)
        print("read", language, gender, flush=True)
    W.unload_tts()


def main():
    wanted = [tuple(a.split("-")) for a in sys.argv[1:]]
    W.emit = lambda *a, **k: None
    W.status = lambda *a, **k: None
    W.cns_vox = cns_vox
    cns_vox.bind(W)
    out = os.path.join(SRC, "narrators")
    os.makedirs(out, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        vox = [w for w in wanted if w[0] in cns_vox.LANGUAGES]
        other = [w for w in wanted if w[0] not in cns_vox.LANGUAGES]
        if vox:
            vox_takes(vox, folder)
        if other:
            omni_takes(other, folder)
        stt = W.ensure_stt(model("whisper-large-v3-turbo-asr-fp16"), False, 16)
        for language, gender in wanted:
            takes = []
            for path in sorted(glob.glob(os.path.join(folder, "%s-%s-*.wav" % (language, gender)))):
                wav = W.load_mono(path)
                pron = W.pronunciation(stt, wav, W._BRIDGE[language], language)
                snr, harm = quality(np.asarray(wav, dtype=np.float64), W.SR)
                takes.append((pron >= CLEAR and snr >= CLEAN_DB, pron + 0.5 * harm, pron, snr, harm, path, wav))
            good, _, pron, snr, harm, path, wav = max(takes, key=lambda t: t[:2])
            name = os.path.join(out, "%s-%s" % (language, gender))
            W.write_wav(name + ".wav", cns_accent.soft(wav, W.SR))
            with open(name + ".txt", "w", encoding="utf-8") as f:
                f.write(W._BRIDGE[language] + "\n")
            print("KEPT %s-%s: %s pronunciation %.2f, SNR %.0f dB, harmonicity %.2f"
                  % (language, gender, "ok" if good else "BELOW THE BAR", pron, snr, harm), flush=True)


if __name__ == "__main__":
    main()
