"""Recordings -> a training set for a VoxCPM2 LoRA: phrases of 2–14 s cut in pauses, each with its text by Whisper."""
import json
import os

W = None
MIN_SECONDS = 60.0


def bind(worker):
    global W
    W = worker


def cmd_prepare_dataset(req):
    """{audios: [...], out_dir, language?, asr_path} -> out_dir/clips/*.wav and out_dir/train.jsonl."""
    import numpy as np
    import cns_core as core
    import cns_moods
    T, status, emit = W.T, W.status, W.emit
    out = req["out_dir"]
    clips = os.path.join(out, "clips")
    os.makedirs(clips, exist_ok=True)
    for f in os.listdir(clips):
        if f.endswith(".wav"):
            os.remove(os.path.join(clips, f))
    status(T("Cutting the recordings into phrases…"))
    rate, pieces = 48000, []
    for n, path in enumerate(req["audios"]):
        wav = W.load_mono(path, rate)
        db = core.frames_db(wav, rate, cns_moods.HOP)
        voiced = db > max(np.percentile(db, 10) + 10, -55)
        for a, b in cns_moods.speech_runs(voiced, min_len=2.0):
            i, j = max(0, int((a * cns_moods.HOP - 0.08) * rate)), int((b * cns_moods.HOP + 0.12) * rate)
            seg = wav[i:j]
            if len(seg) and float(np.abs(seg).max()) < 0.999:  # a clipped phrase teaches the model to clip
                pieces.append((n, seg))
        emit("progress", value=0.2 * (n + 1) / len(req["audios"]))
    seconds = sum(len(s) for _, s in pieces) / rate
    if seconds < MIN_SECONDS:
        raise core.AudioInputError("too_short", T("The recordings have too little speech. Add at least a minute."))
    stt = W.ensure_stt(req.get("asr_path"), True)
    language, kept, rows = req.get("language"), 0.0, []
    if language in (None, "", "auto"):
        longest = max(pieces, key=lambda p: len(p[1]))[1]
        language = W.transcribe_auto(stt, core.resample(longest, rate, W.SR))[1]
    for k, (n, seg) in enumerate(pieces):
        if k % 5 == 0:
            status(T("Writing down phrase {i} of {n}…", i=k + 1, n=len(pieces)))
        text = W.transcribe_wave(stt, core.resample(seg, rate, W.SR), language)
        dur = len(seg) / rate
        if not text or not 2.0 <= W._tlen(text) / dur <= 30.0:  # music, silence or a hallucinated line
            continue
        name = "%03d-%04d.wav" % (n, k)
        rms = float(np.sqrt((seg ** 2).mean() + 1e-12))
        core.write_audio(os.path.join(clips, name), seg * min(0.1 / rms, 0.95 / (np.abs(seg).max() + 1e-9)), rate)
        rows.append({"audio": "clips/" + name, "text": text, "duration": round(dur, 3)})
        kept += dur
        emit("progress", value=0.2 + 0.8 * (k + 1) / len(pieces))
    if kept < MIN_SECONDS / 2:
        raise core.AudioInputError("too_short", T("The recordings have too little speech. Add at least a minute."))
    with open(os.path.join(out, "train.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        f.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    W.unload_stt()
    return {"manifest": os.path.join(out, "train.jsonl"), "phrases": len(rows), "dropped": len(pieces) - len(rows),
            "seconds": round(kept, 1), "language": language, "examples": [r["text"] for r in rows[:5]]}
