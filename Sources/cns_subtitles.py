"""Subtitles with word timestamps for a finished take (or any recording): the idea of VoxCPM's --timestamps, done with
the Whisper the app already has instead of a second model.

Whisper hears the words with their times; the known text is laid over them, so the subtitles say what was written, not
what was heard. Words Whisper missed or heard differently get their time from their neighbours.
"""
import difflib
import json
import os
import re

import cns_emotion
import cns_pause

W = None
MAX_CHARS, MAX_SECONDS = 42, 6.0


def bind(worker):
    global W
    W = worker


def _plain(word):
    return re.sub(r"[^\w]", "", W._norm_for_compare(word))


def lay_text(text, heard, seconds):
    """[{text, start, end}] for the words of `text` from Whisper's words [{word, start, end}]. A pause tag is not a word;
    the word after it carries "br": a new subtitle line starts there."""
    words, breaks = [], set()
    for k, part in enumerate(cns_pause.TAG.split(text)[::2]):
        if k:
            breaks.add(len(words))
        words += [w for w in cns_emotion.strip(part).split() if _plain(w)]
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
    for n, (w, (s, e)) in enumerate(zip(words, times)):
        s = max(last, min(s, seconds))
        e = max(s, min(e, seconds))
        out.append({"text": w, "start": round(s, 3), "end": round(e, 3), **({"br": True} if n and n in breaks else {})})
        last = e
    return out


def _spread(times, plain, i1, i2, t0, t1):
    total = sum(len(p) for p in plain[i1:i2]) or 1
    t, span = t0, max(0.0, t1 - t0)
    for i in range(i1, i2):
        d = span * len(plain[i]) / total
        times[i] = (t, t + d)
        t += d


def _size(words):
    return sum(len(w["text"]) + 1 for w in words) - 1


def _wrap(words, max_chars, max_seconds):
    """A stretch too long for one line is cut where its halves are closest in length, rather after a comma: no word is left alone."""
    if len(words) < 2 or (_size(words) <= max_chars and words[-1]["end"] - words[0]["start"] <= max_seconds):
        return [words]

    def cost(k):
        apart = abs(_size(words[:k]) - _size(words[k:]))
        return apart - (16 if re.search(r"[,;:—–][\"»”)]*$", words[k - 1]["text"]) else 0)
    k = min(range(1, len(words)), key=cost)
    return _wrap(words[:k], max_chars, max_seconds) + _wrap(words[k:], max_chars, max_seconds)


def group(words, max_chars=MAX_CHARS, max_seconds=MAX_SECONDS):
    """Subtitle lines: end at a sentence or a pause over 0.6 s; what is still too long to read is cut into even parts."""
    runs, cur = [], []
    for w in words:
        if cur and (w.get("br") or w["start"] - cur[-1]["end"] > 0.6 or re.search(r"[.!?…。！？][\"»”)]*$", cur[-1]["text"])):
            runs.append(cur)
            cur = []
        cur.append(w)
    if cur:
        runs.append(cur)
    lines = [ln for run in runs for ln in _wrap(run, max_chars, max_seconds)]
    starts = [ln[0]["start"] for ln in lines[1:]] + [float("inf")]
    return [{"text": " ".join(w["text"] for w in ln), "start": ln[0]["start"],  # a short line stays 0.3 s, never into the next one
             "end": max(ln[-1]["end"], min(ln[0]["start"] + 0.3, nxt))}
            for ln, nxt in zip(lines, starts)]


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
    stt = W.ensure_stt(req.get("asr_path"), req.get("low_memory"), req.get("asr_bits") or 8)
    W.status(W.T("Listening for the subtitles…"))
    W.emit("progress", value=0.1)
    heard = stt.generate(W._resample_16k(wav), language=W._whisper_lang(req.get("language")), word_timestamps=True)
    words = [w for s in heard.segments for w in s["words"]]
    text = W._TAG_RE.sub(" ", req.get("text") or "").replace(W.STRESS, "").strip()
    seconds = len(wav) / W.SR
    laid = lay_text(text, words, seconds) if cns_pause.strip(text) and words else \
        [{"text": w["word"].strip(), "start": round(w["start"], 3), "end": round(w["end"], 3)} for w in words]
    lines, out = group(laid), req["out"]
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    for ext, body in ((".srt", srt(lines)), (".vtt", vtt(lines)),
                      (".words.json", json.dumps({"text": cns_pause.strip(text) or heard.text.strip(),
                                                  "words": [{k: v for k, v in x.items() if k != "br"} for x in laid]}, ensure_ascii=False, indent=1))):
        with open(out + ext, "w", encoding="utf-8", newline="\n") as f:
            f.write(body)
    W.emit("progress", value=1.0)
    return {"srt": out + ".srt", "vtt": out + ".vtt", "words": out + ".words.json", "lines": lines, "count": len(laid)}


COMMANDS = {"subtitles": cmd_subtitles}
