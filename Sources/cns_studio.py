"""Studio sound, by itself: any recording of a voice is cleaned before it is used, and every finished phrase loses the
clicks around it. numpy and scipy only, the same code on a Mac and on Windows / Linux.

studio()      hum, noise, muffled tone, long silences, loudness; only what the recording needs, and it says what it did
sample()      a new sample, before cloning: the recording stays in <name>.orig.wav, the cleaned one takes its place
voice()       a voice made earlier: the cleaned copy lies beside its sample, the sample itself is never touched
clean_edges() the last step of every phrase and file: stray clicks out, soft edges
`W` is the worker module where one is needed.
"""
import hashlib
import json
import math
import os
import shutil
import sys
import traceback

import numpy as np

GOAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "studio-tone.json")  # spectrum of a clean native narrator
CLEAN_SNR = 45.0     # dB between speech and pauses: above this no noise is taken out
GOOD_SNR = 40.0      # below this after our own cleaning, DeepFilterNet helps (when installed)
CLARITY = -11.0      # 2–5 kHz against 200–1000 Hz a studio sample reaches; under it the sample sounds muffled
TOP_GOOD = -14.0     # with a clarity above CLARITY and this much top a sample is studio sound already
TOP_LIMIT = -6.0     # 5–10 kHz against 200–1000 Hz above this hisses
PART = 12.0          # seconds of the sample Seed-VC takes: longer only makes it slow


# --------------------------------------------------------------------------
# Measuring
# --------------------------------------------------------------------------
def _frames_db(x, sr, ms=20):
    n = max(1, int(sr * ms / 1000))
    m = len(x) // n
    if not m:
        return np.full(1, -140.0)
    return 20 * np.log10(np.sqrt((np.asarray(x[: m * n], np.float64).reshape(m, n) ** 2).mean(axis=1)) + 1e-7)


def snr(x, sr):
    """Loudest frame against the quietest 5 %, dB."""
    db = _frames_db(x, sr)
    return float(db.max() - np.percentile(db, 5))


def tone(x, sr):
    """(clarity, top): 2–5 kHz and 5–10 kHz against 200–1000 Hz, dB."""
    from scipy.signal import welch
    f, p = welch(np.asarray(x, np.float64), sr, nperseg=min(4096, len(x)))
    band = lambda a, b: p[(f >= a) & (f < b)].sum() + 1e-15  # noqa: E731
    mid = band(200, 1000)
    return float(10 * np.log10(band(2000, 5000) / mid)), float(10 * np.log10(band(5000, 10000) / mid))


def ltas(x, sr, n=2048):
    """Average spectrum of the voiced parts: (60 frequencies, dB against its 200–1000 Hz)."""
    x = np.asarray(x, np.float64)
    if len(x) <= n:
        x = np.pad(x, (0, n + 1 - len(x)))
    hop, w = n // 4, np.hanning(n)
    f_ = np.array([np.abs(np.fft.rfft(x[i:i + n] * w)) ** 2 for i in range(0, len(x) - n, hop)])
    e = f_.sum(1)
    p = f_[e > e.max() * 10 ** -2.5].mean(0) if e.max() > 0 else f_.mean(0)
    f = np.fft.rfftfreq(n, 1 / sr)
    g = np.geomspace(90, min(sr / 2 * 0.98, 20000), 60)
    y = []
    for c in g:
        sel = p[(f >= c / 2 ** 0.33) & (f <= c * 2 ** 0.33)]
        y.append(10 * np.log10((sel.mean() if len(sel) else 0.0) + 1e-15))
    y = np.array(y)
    return g, y - y[(g > 200) & (g < 1000)].mean()


def goal():
    with open(GOAL, encoding="utf-8") as f:
        g, y = json.load(f)
    return np.array(g), np.array(y)


def bright(x, sr, target, share=1.0, lo=1200, cap=14):
    """Smooth lift of everything above ~1.2 kHz towards the goal curve; nothing below is touched, nothing is cut by
    more than 4 dB."""
    from scipy.signal import fftconvolve
    g, y = ltas(x, sr)
    d = np.interp(np.log(g), np.log(target[0]), target[1]) - y
    d = np.clip(d * share, -4, cap) * np.clip(np.log2(g / lo), 0, 1)
    d = np.convolve(np.pad(d, 2, mode="edge"), np.ones(5) / 5, "valid")
    f = np.fft.rfftfreq(4096, 1 / sr)
    a = 10 ** (np.interp(np.log(np.maximum(f, 1)), np.log(g), d) / 20)
    h = np.fft.fftshift(np.fft.irfft(a))[2048 - 1024:2048 + 1025] * np.hanning(2049)
    return fftconvolve(np.asarray(x, np.float64), h, "same").astype(np.float32)


# --------------------------------------------------------------------------
# Cleaning
# --------------------------------------------------------------------------
def _dehum(x, sr):
    """Mains hum (50 or 60 Hz and harmonics): a line that stands in the spectrum for the whole recording."""
    from scipy.signal import iirnotch, sosfiltfilt, tf2sos
    if len(x) < sr:
        return x, False
    p = np.abs(np.fft.rfft(np.asarray(x, np.float64) * np.hanning(len(x)))) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)

    def stands(c):
        peak, around = p[np.abs(f - c) <= 1.0], p[(np.abs(f - c) > 3) & (np.abs(f - c) < 12)]
        return float(peak.max() / (np.median(around) + 1e-20)) if len(peak) and len(around) else 0.0

    base = max((50, 60), key=stands)
    if stands(base) < 200:
        return x, False
    out = np.asarray(x, np.float64)
    for k in range(1, 9):
        if k == 1 or stands(base * k) > 30:
            out = sosfiltfilt(tf2sos(*iirnotch(base * k, max(8.0, base * k / 3.0), sr)), out)
    return out.astype(np.float32), True


def _gate(x, sr, floor=0.06, over=1.8):
    """Wiener filter with the noise measured in the quietest tenth of the recording (decision-directed, so that it
    does not warble), then pauses are turned further down."""
    from scipy.ndimage import uniform_filter1d
    from scipy.signal import istft, stft
    nper = 1024
    _, _, z = stft(x, fs=sr, nperseg=nper, noverlap=nper * 3 // 4)
    power = np.abs(z) ** 2
    energy = power.sum(0)
    live = energy > energy.max() * 1e-9  # digital silence says nothing about the noise
    quiet = live & (energy <= np.percentile(energy[live], 10)) if live.any() else live
    if not quiet.any():
        return x
    noise = power[:, quiet].mean(1) * over + 1e-12
    post = power / noise[:, None]
    gain = np.ones_like(power)
    prev = np.zeros(len(noise))
    for i in range(power.shape[1]):
        prio = 0.96 * prev + 0.04 * np.maximum(post[:, i] - 1, 0)
        gain[:, i] = np.maximum(prio / (1 + prio), floor)
        prev = gain[:, i] ** 2 * post[:, i]
    gain = uniform_filter1d(uniform_filter1d(gain, 3, axis=0), 2, axis=1)
    _, out = istft(z * gain, fs=sr, nperseg=nper, noverlap=nper * 3 // 4)
    return _expand(np.asarray(out[: len(x)], np.float32), sr)


def _expand(x, sr, down=18.0):
    """Pauses (more than 35 dB under the loudest speech, or near the noise floor) lowered by `down` dB, gently."""
    from scipy.ndimage import maximum_filter1d, uniform_filter1d
    db = _frames_db(x, sr, 10)
    threshold = min(db.max() - 30, max(np.percentile(db, 10) + 9, db.max() - 45))
    open_ = maximum_filter1d((db > threshold).astype(np.float64), 11)  # 50 ms around speech stays as it is
    g = 10 ** (-down * (1 - uniform_filter1d(open_, 7)) / 20)
    n = int(sr * 0.01)
    gain = np.interp(np.arange(len(x)), (np.arange(len(g)) + 0.5) * n, g)
    return (x * gain).astype(np.float32)


def _dfn(x, sr):
    dfn = sys.modules.get("cns_dfn")
    if dfn is None:
        try:
            import cns_dfn as dfn
        except ImportError:
            return None
    try:
        if not dfn._installed():
            return None
        out = dfn.dfn_denoise(x, sr, 30.0)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return None
    out = np.asarray(out, np.float32).reshape(-1)[: len(x)]
    return np.pad(out, (0, len(x) - len(out)))


def _silences(x, sr, keep=0.15, pause=0.6):
    """Edges cut to `keep` seconds, pauses longer than `pause` shortened to it. Every word stays."""
    n = int(sr * 0.03)
    db = _frames_db(x, sr, 30)
    voiced = np.where(db > max(db.max() - 45, -65))[0]
    if not len(voiced):
        return x, False
    a, b = max(0, voiced[0] * n - int(sr * keep)), min(len(x), (voiced[-1] + 1) * n + int(sr * keep))
    parts, at, cut = [], a, a > sr * 0.2 or len(x) - b > sr * 0.2
    for i, j in zip(voiced[:-1], voiced[1:]):
        gap = (j - i - 1) * n
        if gap > int(sr * (pause + 0.1)):
            half = int(sr * pause / 2)
            parts.append(x[at:(i + 1) * n + half])
            at = j * n - half
            cut = True
    parts.append(x[at:b])
    return (np.concatenate(parts), True) if cut else (x, False)


def studio(wav, sr, brighten=False):
    """(cleaned recording, report). report: what was done (hum, noise, tone, silence, volume), dfn, and the numbers.
    The tone of the recording stays as it is: brightening it made the person hard to recognize (likeness 0.62 against 0.76
    in the same language, 0.39 against 0.57 in another). brighten=True is for measuring only."""
    wav = np.asarray(wav, np.float32)
    report = dict.fromkeys(("hum", "noise", "tone", "silence", "volume", "dfn"), False)
    report["before"] = _numbers(wav, sr)
    if len(wav) < sr // 2 or not np.abs(wav).max() > 1e-4:
        report["after"] = report["before"]
        return wav, report
    x, report["hum"] = _dehum(wav, sr)
    # a recording that already sounds like a studio one is not repaired or brightened again
    clarity, top = tone(x, sr) if len(x) >= 2048 else (CLARITY, TOP_GOOD)
    good = clarity >= CLARITY and top >= TOP_GOOD
    if snr(x, sr) < (GOOD_SNR if good else CLEAN_SNR):
        cleaned = _gate(x, sr)
        if snr(cleaned, sr) < GOOD_SNR:
            deep = _dfn(x, sr)
            if deep is not None:
                cleaned, report["dfn"] = _expand(deep, sr), True
            else:
                cleaned = _expand(_gate(cleaned, sr), sr, 30.0)
        x, report["noise"] = cleaned, True
    x, report["silence"] = _silences(x, sr)
    # the tone comes after the noise: lifting the highs first would lift the hiss. A recording that needed no repair
    # and is not muffled is left as it is
    if brighten and not good and (report["noise"] or report["hum"] or tone(x, sr)[0] < CLARITY):
        target, share = goal(), 0.7
        out = bright(x, sr, target, share)
        if tone(out, sr)[0] < CLARITY:
            out = bright(out, sr, target, 0.6, cap=max(2.0, 14 - 10 * share))
        while tone(out, sr)[1] > TOP_LIMIT and share > 0.1:
            share -= 0.15
            out = bright(x, sr, target, share)
        report["tone"] = bool(np.abs(out - x).max() > 1e-3)
        x = out
    rms = float(np.sqrt((np.asarray(x[np.abs(x) > 1e-3] if (np.abs(x) > 1e-3).any() else x, np.float64) ** 2).mean()))
    gain = min(0.1 / (rms + 1e-9), 0.89 / (float(np.abs(x).max()) + 1e-9))
    x = (x * gain).astype(np.float32)
    report["volume"] = bool(abs(20 * np.log10(gain)) > 3.0)
    report["after"] = _numbers(x, sr)
    return clean_edges(x, sr), report


def _numbers(x, sr):
    if len(x) < 2048:
        return {}
    c, t = tone(x, sr)
    return {"snr": round(snr(x, sr), 1), "clarity": round(c, 1), "top": round(t, 1)}


def done(report):
    return any(report.get(k) for k in ("hum", "noise", "tone", "silence", "volume"))


# --------------------------------------------------------------------------
# Clicks and edges of finished speech
# --------------------------------------------------------------------------
def _ramp(n):
    return 0.5 - 0.5 * np.cos(np.linspace(0, np.pi, n, dtype=np.float32))


def clean_edges(wav, sr):
    """Removes a short sound (≤ 80 ms) set apart from the speech by ≥ 120 ms of quiet at either end, and a lone spike
    (≤ 40 ms) inside a pause; fades the two edges. Everything else stays bit for bit."""
    wav = np.asarray(wav, np.float32)
    if wav.ndim != 1 or len(wav) < sr // 20:
        return wav
    n = int(sr * 0.01)
    db = _frames_db(wav, sr, 10)
    top = db.max()
    if top < -70:
        return wav
    loud = np.where(db > top - 45)[0]
    islands = []
    for i in loud:
        if islands and i - islands[-1][1] <= 3:
            islands[-1][1] = i + 1
        else:
            islands.append([i, i + 1])
    bad = []
    while len(islands) > 1 and islands[0][1] - islands[0][0] <= 8 and islands[1][0] - islands[0][1] >= 12:
        bad.append((islands.pop(0), 0, islands[0][0]))
    while len(islands) > 1 and islands[-1][1] - islands[-1][0] <= 8 and islands[-1][0] - islands[-2][1] >= 12:
        island = islands.pop()
        bad.append((island, islands[-1][1], len(db)))
    for k in range(len(islands) - 2, 0, -1):
        a, b = islands[k]
        if b - a <= 4 and a - islands[k - 1][1] >= 12 and islands[k + 1][0] - b >= 12:
            bad.append((islands.pop(k), islands[k - 1][1], islands[k][0]))
    out = np.array(wav)
    for (a, b), lo, hi in bad:
        if db[a:b].max() < top - 36:  # a quiet breath or release, not a click
            continue
        while a > lo and db[a - 1] > top - 60:  # with what is left of its tail
            a -= 1
        while b < min(hi, len(db)) and db[b] > top - 60:
            b += 1
        a, b = 0 if a <= 2 else a * n - n, len(out) if b >= len(db) - 2 else b * n + n
        r = min(n // 2, (b - a) // 2)
        keep = np.zeros(b - a, np.float32)
        if a > 0 and r:
            keep[:r] = _ramp(r)[::-1]
        if b < len(out) and r:
            keep[-r:] = _ramp(r)
        out[a:b] *= keep
    head, tail = min(int(sr * 0.005), len(out) // 4), min(int(sr * 0.01), len(out) // 4)
    out[:head] *= _ramp(head)
    out[len(out) - tail:] *= _ramp(tail)[::-1]
    return out


def mute_outside(wav, sr, start, end, fade=0.02):
    """Silence before `start` and after `end` (seconds), with `fade` seconds of ramp ending / beginning there."""
    out = np.array(wav, np.float32)
    n = int(sr * fade)
    a, b = max(0, int(sr * start)), min(len(out), int(sr * end))
    if b - a <= 2 * n:
        return out
    if a:
        out[: a - n] = 0
        out[max(0, a - n): a] *= _ramp(a - max(0, a - n))
    if b < len(out):
        out[b + n:] = 0
        out[b: b + n] *= _ramp(len(out[b: b + n]))[::-1]
    return out


def mute_pauses(wav, source, sr, shortest=0.15):
    """Where the source of a converted take is silent for `shortest` seconds or longer, so is the take: whatever is heard
    there was made by the converter. Both have the same time. 60 ms after the last sound and 40 ms before the next stay."""
    db = _frames_db(source, sr, 10)
    quiet = db < max(db.max() - 45, -65)
    out, n, i = np.array(wav, np.float32), int(sr * 0.01), 0
    while i < len(quiet):
        j = i
        while j < len(quiet) and quiet[j]:
            j += 1
        if j - i >= round(shortest * 100):
            a, b = (0 if i == 0 else (i + 6) * n), (len(out) if j == len(quiet) else (j - 4) * n)
            a, b = min(a, len(out)), min(b, len(out))
            f = min(n * 2, (b - a) // 2)
            if f > 0:
                gain = np.zeros(b - a, np.float32)
                if a > 0:
                    gain[:f] = _ramp(f)[::-1]
                if b < len(out):
                    gain[-f:] = _ramp(f)
                out[a:b] *= gain
        i = max(j, i + 1)
    return out


def mute_like(wav, source, sr, source_sr=None):
    """A converted take keeps the time of its source: whatever it has before the source's speech begins or after it
    ends is the converter's own noise (Seed-VC puts a click at the very start)."""
    source_sr = source_sr or sr
    db = _frames_db(source, source_sr, 10)
    loud = np.where(db > max(db.max() - 45, -65))[0]
    if not len(loud):
        return np.asarray(wav, np.float32)
    start, end = loud[0] * 0.01 - 0.02, (loud[-1] + 1) * 0.01 + 0.05
    return mute_outside(wav, sr, start if start > 0.03 else 0.0, end if end < len(source) / source_sr - 0.03 else len(wav) / sr)


# --------------------------------------------------------------------------
# The files of a voice
# --------------------------------------------------------------------------
def _stem(audio):
    stem = os.path.splitext(audio)[0]
    for extra in (".new", ".trimmed"):
        if stem.endswith(extra):
            stem = stem[: -len(extra)]
    return stem


def marker_path(audio):
    """studio.json beside reference.wav, <mood>.studio.json beside a mood's sample."""
    stem = _stem(audio)
    folder, name = os.path.split(stem)
    return os.path.join(folder, "studio.json") if name == "reference" else stem + ".studio.json"


def copy_path(audio):
    return marker_path(audio)[: -len("json")] + "wav"


def _sha(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _mark(audio, of, in_place, report):
    data = {"sha": _sha(of), "size": os.path.getsize(of), "inplace": in_place, "report": report}
    with open(marker_path(audio), "w", encoding="utf-8") as f:
        json.dump(data, f)


def sample(W, req, audio, raw=None):
    """A new sample, before cloning: cleaned in place; `raw` (the recording as it came: `audio` itself, or the long one
    `audio` was cut from) names the voice's files and is kept as <name>.orig.wav, which is never overwritten.
    The report, or None when switched off."""
    if not req.get("studio", True):
        return None
    raw = raw or audio
    mark = _read(marker_path(raw))
    if mark.get("inplace") and mark.get("sha") == _sha(audio):
        return mark.get("report")  # cloned again: never twice
    orig = _stem(raw) + ".orig.wav"
    if audio == raw and os.path.exists(orig):
        return None  # trimmed or improved by hand: its file stays, the cleaned copy goes beside it (voice)
    if audio != raw and not os.path.exists(orig):
        shutil.copyfile(raw, orig)  # the whole long recording
    out, report = studio(W.load_mono(audio), W.SR)
    if done(report):
        if not os.path.exists(orig):
            shutil.copyfile(raw, orig)
        W.write_wav(audio, out)
    _mark(raw, audio, True, report)
    if os.path.exists(copy_path(raw)):
        os.remove(copy_path(raw))
    return report


def voice(W, req, spec):
    """The voice spec to speak with: a sample made before studio sound gets a cleaned copy beside it, with its own
    prompt. The sample and its profile stay as they were."""
    audio = (spec or {}).get("audio")
    if not audio or not req.get("studio", True) or not os.path.isfile(audio):
        return spec
    try:
        mark, sha = _read(marker_path(audio)), _sha(audio)
        copy = copy_path(audio)
        if mark.get("sha") == sha and (mark.get("inplace") or not done(mark.get("report") or {})):
            return spec
        # a copy made while the tone was still changed is made again
        if mark.get("sha") != sha or not os.path.exists(copy) or (mark.get("report") or {}).get("tone"):
            out, report = studio(W.load_mono(audio), W.SR)
            npz = copy[: -len("wav")] + "npz"
            if os.path.exists(npz):
                os.remove(npz)  # made from the previous copy
            if done(report):
                W.write_wav(copy, out)
            _mark(audio, audio, False, report)
            if not done(report):
                return spec
        out = dict(spec, audio=copy, raw_audio=audio)
        if spec.get("prompt") and (spec.get("ref_text") or "").strip():
            out["prompt"] = copy[: -len("wav")] + "npz"  # made from the copy on first use (load_prompt)
        return out
    except Exception:  # a read-only folder, a broken file: speak with the sample as it is
        traceback.print_exc(file=sys.stderr)
        return spec


# --------------------------------------------------------------------------
# 48 kHz
# --------------------------------------------------------------------------
_vae = None  # (path, encode, sample rate, chunk): only VoxCPM2's sound codec stays in memory, not the model
FREE_TO_LOAD = 40  # percent of memory that must be free to load VoxCPM2 for this alone


ENOUGH = 6.0         # seconds of a recording Seed-VC needs to know a voice; a shorter mood is followed by the voice's sample


def cut_off(wav, sr):
    """Whether a recording stops in the middle of speech: OmniVoice then starts phrases with the rest of that word and
    stops them just as abruptly, which is heard as stray sounds between phrases."""
    n = int(sr * 0.01)
    db = 20 * np.log10(np.sqrt((np.asarray(wav[: len(wav) // n * n], np.float64).reshape(-1, n) ** 2).mean(axis=1)) + 1e-7)
    return len(db) > 50 and db[-6:].mean() > np.percentile(db, 97) - 25


def tidy_end(wav, sr):
    """(wav, how loud it still is where it stops, dB under its loud parts). After a phrase OmniVoice may pause and begin a
    word that is not in the text: that stub, up to 0.35 s of sound that never dies away, is cut off. So is a quiet
    rustle before the first word or after the last."""
    wav, n = np.asarray(wav, np.float32), int(sr * 0.01)
    if len(wav) < 60 * n:
        return wav, -99.0
    db = 20 * np.log10(np.sqrt((wav[: len(wav) // n * n].astype(np.float64).reshape(-1, n) ** 2).mean(axis=1)) + 1e-7)
    db -= np.percentile(db, 97)
    # a breath or a rustle before the first word: quiet, up to 0.5 s, and then a pause
    speech = int(np.argmax(db > -25))
    before = np.where(db[:speech] < -45)[0]
    gaps = [i for i in before if i + 6 <= speech and (db[i: i + 6] < -45).all()]
    if gaps and speech <= 60 and (db[: gaps[-1]] > -50).any():
        wav, db = wav[(gaps[-1] + 3) * n:], db[gaps[-1] + 3:]
    said = len(db) - int(np.argmax(db[::-1] > -25))   # and after the last one
    after = [i for i in range(said, len(db) - 6) if (db[i: i + 6] < -45).all()]
    if after and len(db) - said <= 60 and (db[after[0]:] > -50).any():
        wav, db = wav[: (after[0] + 3) * n], db[: after[0] + 3]
    end = float(db[-6:-2].max())   # the last 20 ms are faded by polish
    if end > -30:
        quiet = np.where(db[:-2] < -40)[0]
        if len(quiet) and len(db) - quiet[-1] <= 36:
            last = first = int(quiet[-1])
            while first > 0 and db[first - 1] < -40:
                first -= 1
            if last - first >= 8 and first > 30:
                keep = min(first + 8, last)
                return wav[: keep * n], float(db[keep - 6: keep].max())
    return wav, end


def whole_sentences(wav, words, sr, spoken=None, longest=60.0, shortest=3.0):
    """(wav, words) of the recording up to the end of a sentence, the last one that ends within `longest` seconds; None
    when no sentence ends in a pause where its share of the text says it should. spoken(text): numbers in words."""
    import re
    ends = [m.end() for m in re.finditer(r"[.!?…]+(?=\s|$)", words)]
    n = int(sr * 0.01)
    db = 20 * np.log10(np.sqrt((np.asarray(wav[: len(wav) // n * n], np.float64).reshape(-1, n) ** 2).mean(axis=1)) + 1e-7)
    quiet = np.append(db < np.percentile(db, 97) - 28, False)
    pauses, start = [], None
    for i, q in enumerate(quiet):
        if q and start is None:
            start = i
        elif not q and start is not None:
            if i - start >= 12 and start > 0:
                pauses.append((start * 0.01, i * 0.01))
            start = None
    size = lambda t: len(re.sub(r"\W", "", (spoken or (lambda x: x))(t))) or 1
    total, seconds, best = size(words), len(wav) / sr, None
    for end in ends:
        due = seconds * size(words[:end]) / total
        near = [p for p in pauses if abs(p[0] - due) <= 0.06 * seconds + 0.3]
        if not near or not shortest <= due <= longest:
            continue
        at = max(near, key=lambda p: (p[1] - p[0]) - 0.3 * abs(p[0] - due))
        best = (at[0] + min(0.15, (at[1] - at[0]) / 2), end)
    if not best:
        return None
    out = np.array(wav[: int(best[0] * sr)], np.float32)
    fade = min(len(out), int(sr * 0.05))
    out[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    return out, words[: best[1]].strip()


def natural(W, spec):
    """The recording a voice is taken from for speech in another language: hum, noise and long pauses out, its tone as it
    was. A brightened sample made the person hard to recognize (likeness 0.39–0.43 against 0.51), and the owner chose the
    natural one by ear."""
    def one(audio):
        orig, now = _stem(audio) + ".orig.wav", W.load_mono(audio)
        if os.path.exists(orig):
            whole, mark = W.load_mono(orig), _read(marker_path(audio))
            # shorter than it was: trimmed by hand or cut from a long recording, and only what was kept is the sample.
            # Cleaning may have shortened the pauses, though.
            pauses = mark.get("inplace") and mark.get("sha") == _sha(audio) and (mark.get("report") or {}).get("silence")
            if len(whole) <= (1.3 * len(now) if pauses else len(now) + 0.3 * W.SR):
                now = whole
        return studio(now, W.SR)[0]

    x = one(spec.get("raw_audio") or spec["audio"])
    base = spec.get("base_audio")
    if len(x) < ENOUGH * W.SR and base and os.path.isfile(base):
        x = np.concatenate([x, np.zeros(int(0.3 * W.SR), np.float32), one(base)])
    return x


def free_memory():
    """Percent of memory free for the taking; 0 when the system does not say."""
    try:
        if sys.platform == "darwin":
            import subprocess
            return int(subprocess.run(["/usr/sbin/sysctl", "-n", "kern.memorystatus_level"], capture_output=True,
                                      text=True, timeout=5).stdout)
        if os.name == "nt":
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(str(i), ctypes.c_ulonglong) for i in range(7)]
            s = Status(size=ctypes.sizeof(Status))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
            return 100 - int(s.load)
        with open("/proc/meminfo") as f:
            m = {line.split(":")[0]: int(line.split()[1]) for line in f}
        return int(100 * m["MemAvailable"] / m["MemTotal"])
    except Exception:
        return 0


def _codec(W, spec, low_memory=False):
    global _vae
    vox = sys.modules.get("cns_vox")
    engine = vox and vox._engine
    if not engine or not spec or not spec.get("path"):
        return None
    if _vae and _vae[0] == spec["path"]:
        return _vae
    model = getattr(engine, "_model", None)
    if model is None:
        if low_memory or free_memory() < FREE_TO_LOAD:
            return None
        W.status(W.T("Finishing the sound…"))   # only its sound codec is loaded, not the model that speaks
        model = engine.load_codec(spec)
    _vae = (spec["path"],) + engine.codec(model)
    del model
    W._free()
    return _vae


def through_codec(wav, sr, encode, rate, chunk, out_rate=48000, block=20.0, overlap=0.5):
    """`wav` through a codec that hears `rate` and speaks `out_rate`, in blocks so that memory does not grow."""
    from fractions import Fraction
    from scipy.signal import resample_poly
    r = Fraction(rate, sr)
    x = resample_poly(np.asarray(wav, np.float32), r.numerator, r.denominator).astype(np.float32)
    step, lap = int(block * rate), int(overlap * rate)
    lap_out = lap * out_rate // rate
    out = np.zeros(len(x) * out_rate // rate, np.float32)
    for a in range(0, len(x), step):
        part = x[a: a + step + lap]
        y = encode(np.pad(part, (0, -len(part) % chunk)))[: len(part) * out_rate // rate]
        at = a * out_rate // rate
        y = y[: len(out) - at]
        if a:
            n = min(lap_out, len(y))
            y = np.array(y)
            y[:n] *= np.linspace(0, 1, n, dtype=np.float32)
            out[at: at + n] *= np.linspace(1, 0, n, dtype=np.float32)
        out[at: at + len(y)] += y
        if a + step + lap >= len(x):
            break
    return out


# Finished speech of a cloned voice is brought to the sound of a voice recorded for a film: the mean of four voices VoxCPM2
# made for one, in dB against 200–1000 Hz. The sound of the sample's microphone goes, the person stays: the sample itself is
# never changed (that cost 0.14 of likeness), the finished sound may be (0.80 → 0.79, 0.58 → 0.57).
CENTRES = (141, 283, 566, 1095, 1936, 3162, 4899, 7348, 10392, 14697)
FILM = (-5, 0, 1, -4, -6, -13, -17, -19, -25, -35)
FILM_SHARE = 0.8     # of the way
AIR = 8500.0         # Hz: above it the sound comes from VoxCPM2's codec, below it stays the engine's own


def film_curve(x, sr):
    from scipy.signal import welch
    f, p = welch(np.asarray(x, np.float64), sr, nperseg=int(sr * 0.085))
    base = p[(f >= 200) & (f < 1000)].mean() + 1e-20
    edges = [c / 1.3 for c in CENTRES], [c * 1.3 for c in CENTRES]
    return np.array([10 * np.log10(p[(f >= a) & (f < b)].mean() / base + 1e-12) if b < sr / 2 else np.nan for a, b in zip(*edges)])


def even_out(x, sr, threshold=-22.0, ratio=2.2):
    """Gentle compression: quiet ends of words come forward, the level of the whole stays."""
    x = np.asarray(x, np.float64)
    loud = np.abs(x) > 1e-3
    if not loud.any():
        return x.astype(np.float32)
    rms = np.sqrt((x[loud] ** 2).mean())
    y, k = x * (0.1 / rms), int(sr * 0.002)
    w = int(sr * 0.006)
    level = 20 * np.log10(np.sqrt(np.convolve(y ** 2, np.ones(w) / w, "same"))[::k] + 1e-6)
    want, gain, g = -np.maximum(0, level - threshold) * (1 - 1 / ratio), np.zeros(len(level)), 0.0
    fast, slow = math.exp(-0.002 / 0.005), math.exp(-0.002 / 0.09)
    for i, target in enumerate(want):
        c = fast if target < g else slow
        g = c * g + (1 - c) * target
        gain[i] = g
    y = y * 10 ** (np.interp(np.arange(len(y)), np.arange(len(gain)) * k, gain) / 20)
    y *= rms / (np.sqrt((y[loud] ** 2).mean()) + 1e-12)
    top = np.abs(y).max()
    return (y * min(1.0, 0.95 / top)).astype(np.float32)


def finish(W, req, wav, sr):
    """(wav, rate): the last touch on the speech of a cloned voice: air, tone, evenness. 48 kHz when VoxCPM2 is there."""
    if not req.get("studio", True) or not req.get("voice") or len(wav) < sr // 2 or np.abs(wav).max() < 1e-3:
        return wav, sr
    try:
        from scipy.signal import fftconvolve, firwin
        x = np.asarray(wav, np.float64)
        if sr < 48000:
            y, rate = upsample(W, dict(req, upsample=True), wav, sr)
            if rate == 48000:
                x = np.asarray(W.core.resample(np.asarray(wav, np.float32), sr, rate), np.float64)
                y = np.asarray(y, np.float64)[:len(x)]
                y = np.pad(y, (0, len(x) - len(y)))
                low = firwin(511, AIR, fs=rate)
                x, sr = fftconvolve(x, low, "same") + y - fftconvolve(y, low, "same"), rate
        now = film_curve(x, sr)
        lift = np.nan_to_num(np.clip((np.array(FILM) - now) * FILM_SHARE, -3, 10))
        c = np.array(CENTRES, float)
        lift[c < 600] = 0
        lift[c > 9000] = np.minimum(lift[c > 9000], 4)
        f = np.fft.rfftfreq(4096, 1 / sr)
        h = np.fft.fftshift(np.fft.irfft(10 ** (np.interp(np.log(np.maximum(f, 30)), np.log(c), lift) / 20)))[1024:3073] * np.hanning(2049)
        # what was quiet in the pauses must not come up with the highs: 40 dB under the speech and lower sinks further
        return even_out(_expand(fftconvolve(x, h, "same"), sr, 24.0), sr), sr
    except Exception:  # the speech as it came is a fine result: never an error for this
        traceback.print_exc(file=sys.stderr)
        return wav, sr


def upsample(W, req, wav, sr):
    """(wav, rate): finished speech in 48 kHz through VoxCPM2's sound codec, only when the request asks ("upsample"): the
    codec changes the person (likeness 0.66 → 0.59, 0.67 → 0.62 and 0.50 → 0.41 on the owner's phrases)."""
    if sr >= 48000 or not req.get("upsample") or not req.get("vox_model") or not req.get("studio", True) or len(wav) < sr // 2:
        return wav, sr
    try:
        codec = _codec(W, req["vox_model"], bool(req.get("low_memory")))
        if not codec:
            return wav, sr
        out = through_codec(wav, sr, *codec[1:])
        out *= np.sqrt((np.asarray(wav) ** 2).mean() / ((out ** 2).mean() + 1e-12))
        out *= min(1.0, 0.98 / (np.abs(out).max() + 1e-9))
        # the codec puts a short burst at the very start: the first and last 60 ms are silence around the speech
        return mute_outside(out, 48000, 0.06, len(out) / 48000 - 0.06, fade=0.005), 48000
    except Exception:  # 24 kHz is a fine result: never an error for this
        traceback.print_exc(file=sys.stderr)
        return wav, sr


def clean_file(path, source=None):
    """clean_edges() of a finished WAV in place; with `source` (the recording it was converted from) also its silence."""
    try:
        from scipy.io import wavfile
        sr, data = wavfile.read(path)
        kind = data.dtype
        scale = 32768.0 if kind == np.int16 else 2147483648.0 if kind == np.int32 else 1.0
        x = data.astype(np.float32) / scale
        mono = x if x.ndim == 1 else x.mean(axis=1)
        out = mono
        if source:
            s_sr, s = wavfile.read(source)
            s = s.astype(np.float32) / (32768.0 if s.dtype == np.int16 else 2147483648.0 if s.dtype == np.int32 else 1.0)
            out = mute_like(out, s if s.ndim == 1 else s.mean(axis=1), sr, s_sr)
        out = clean_edges(out, sr)
        gain = np.divide(out, mono, out=np.ones_like(out), where=np.abs(mono) > 1e-9)
        x = x * (gain if x.ndim == 1 else gain[:, None])
        wavfile.write(path, sr, x.astype(np.float32) if scale == 1.0 else np.clip(np.round(x * scale), -scale, scale - 1).astype(kind))
    except Exception:  # a finished file is never lost over its edges
        traceback.print_exc(file=sys.stderr)


def best_part(W, wav, seconds=PART):
    """The best stretch of a long sample for Seed-VC: a longer one only makes every phrase slower."""
    if len(wav) <= seconds * W.SR:
        return wav
    return W.trim_sample(wav, W.SR, target=seconds - 1, limit=seconds)
