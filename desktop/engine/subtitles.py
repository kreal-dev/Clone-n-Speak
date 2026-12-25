"""Subtitles with word timestamps for a finished take (or any recording): the idea of VoxCPM's --timestamps, done with
the Whisper the app already has instead of a second model.

Whisper hears the words with their times; the known text is laid over them, so the subtitles say what was written, not
what was heard. Words Whisper missed or heard differently get their time from their neighbours.
"""
import difflib
import json
import os
import re

W = None
MAX_CHARS, MAX_SECONDS = 42, 6.0


def bind(worker):
    global W
    W = worker


def _plain(word):
    return re.sub(r"[^\w]", "", W._norm_for_compare(word))


def lay_text(text, heard, seconds):
    """[{text, start, end}] for the words of `text` from Whisper's words [{word, start, end}]."""
    words = [w for w in text.split() if _plain(w)]
    if not words:
        return []
    a, b = [_plain(w) for w in words], [_plain(h["word"]) for h in heard]
    times = [None] * len(words)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                times[i] = (float(heard[j]["start"]), float(heard[j]["end"]))
        elif op == "replace":  # heard differently: share the stretch by word length
            t0, t1 = float(heard[j1]["start"]), float(heard[j2 - 1]["end"])
            _spread(times, a, i1, i2, t0, t1)
    i = 0
    while i < len(words):  # words nobody heard: between the neighbours
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(words) and times[j] is None:
            j += 1
        _spread(times, a, i, j, times[i - 1][1] if i else 0.0, times[j][0] if j < len(words) else seconds)
        i = j
    out, last = [], 0.0
    for w, (s, e) in zip(words, times):
        s = max(last, min(s, seconds))
        e = max(s, min(e, seconds))
        out.append({"text": w, "start": round(s, 3), "end": round(e, 3)})
        last = e
    return out


def _spread(times, plain, i1, i2, t0, t1):
    total = sum(len(p) for p in plain[i1:i2]) or 1
    t, span = t0, max(0.0, t1 - t0)
    for i in range(i1, i2):
        d = span * len(plain[i]) / total
        times[i] = (t, t + d)
        t += d


def group(words, max_chars=MAX_CHARS, max_seconds=MAX_SECONDS):
    """Subtitle lines: end at a sentence, a pause over 0.6 s, or when a line gets too long to read."""
    lines, cur = [], []
    for k, w in enumerate(words):
        if cur:
            size = sum(len(x["text"]) + 1 for x in cur) + len(w["text"])
            if size > max_chars or w["end"] - cur[0]["start"] > max_seconds or w["start"] - cur[-1]["end"] > 0.6 \
                    or re.search(r"[.!?…。！？][\"»”)]*$", cur[-1]["text"]):
                lines.append(cur)
                cur = []
        cur.append(w)
    if cur:
        lines.append(cur)
    return [{"text": " ".join(w["text"] for w in ln), "start": ln[0]["start"], "end": max(ln[-1]["end"], ln[0]["start"] + 0.3)}
            for ln in lines]


def clock(t, sep=","):
    ms = int(round(t * 1000))
    return "%02d:%02d:%02d%s%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, sep, ms % 1000)


def srt(lines):
    return "".join("%d\n%s --> %s\n%s\n\n" % (i + 1, clock(x["start"]), clock(x["end"]), x["text"]) for i, x in enumerate(lines))


def vtt(lines):
    return "WEBVTT\n\n" + "".join("%s --> %s\n%s\n\n" % (clock(x["start"], "."), clock(x["end"], "."), x["text"]) for x in lines)


def cmd_subtitles(req):
    """{audio, text?, language?, asr_path, out: path without an extension} -> <out>.srt, .vtt and .words.json."""
    wav = W.load_mono(req["audio"])
    stt = W.ensure_stt(req.get("asr_path"), req.get("low_memory"))
    W.status(W.T("Listening for the subtitles…"))
    W.emit("progress", value=0.1)
    heard = stt.generate(W._resample_16k(wav), language=W._whisper_lang(req.get("language")), word_timestamps=True)
    words = [w for s in heard.segments for w in s["words"]]
    text = W._TAG_RE.sub(" ", req.get("text") or "").replace(W.STRESS, "").strip()
    seconds = len(wav) / W.SR
    laid = lay_text(text, words, seconds) if text and words else \
        [{"text": w["word"].strip(), "start": round(w["start"], 3), "end": round(w["end"], 3)} for w in words]
    lines, out = group(laid), req["out"]
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    for ext, body in ((".srt", srt(lines)), (".vtt", vtt(lines)),
                      (".words.json", json.dumps({"text": text or heard.text.strip(), "words": laid}, ensure_ascii=False, indent=1))):
        with open(out + ext, "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
    W.emit("progress", value=1.0)
    return {"srt": out + ".srt", "vtt": out + ".vtt", "words": out + ".words.json", "lines": lines, "count": len(laid)}
