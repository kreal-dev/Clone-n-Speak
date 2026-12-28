"""Ready for Reels: silence at the ends cut to 0.2 s, -14 LUFS with true peaks under -1 dBTP, 48 kHz mono, 16-bit.

The loudness meter and limiter are the app's own (cns_loudness.py, a copy of Sources/cns_loudness.py; ITU-R BS.1770-4).
"""
import math
import os
import re
import struct
import wave

import numpy as np
from scipy.signal import resample_poly

import cns_loudness

EDGE_S, FRAME_S, RATE, TARGET = 0.2, 0.01, 48000, -14.0


def read_wav(path):
    """(fmt chunk, sample bytes, rate, bytes per sample frame, mono signal in -1..1) of a PCM or float WAV."""
    with open(path, "rb") as f:
        blob = f.read()
    if blob[:4] != b"RIFF" or blob[8:12] != b"WAVE":
        raise ValueError("Only WAV files are supported.")
    fmt = data = None
    at = 12
    while at + 8 <= len(blob):
        name, size = blob[at:at + 4], struct.unpack("<I", blob[at + 4:at + 8])[0]
        if name == b"fmt ":
            fmt = blob[at + 8:at + 8 + size]
        elif name == b"data":
            data = memoryview(blob)[at + 8:at + 8 + size]
        at += 8 + size + (size & 1)
    if fmt is None or data is None or len(fmt) < 16:
        raise ValueError("This WAV file is damaged.")
    tag, channels, rate, _, align, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tag == 0xFFFE and len(fmt) >= 26:
        tag = struct.unpack("<H", fmt[24:26])[0]
    width = bits // 8
    if tag not in (1, 3) or not channels or not rate or width not in ((4, 8) if tag == 3 else (1, 2, 3, 4)) or align != channels * width:
        raise ValueError("This kind of WAV file is not supported.")
    data = data[:len(data) // align * align]
    if tag == 3:
        x = np.frombuffer(data, "<f%d" % width).astype(np.float64)
    elif width == 1:
        x = (np.frombuffer(data, np.uint8).astype(np.float64) - 128) / 128
    elif width == 3:
        b = np.frombuffer(data, np.uint8).reshape(-1, 3).astype(np.int32)
        x = (((b[:, 0] << 8) | (b[:, 1] << 16) | (b[:, 2] << 24)) >> 8).astype(np.float64) / (1 << 23)
    else:
        x = np.frombuffer(data, "<i%d" % width).astype(np.float64) / (1 << (bits - 1))
    mono = np.nan_to_num(x).reshape(-1, channels).mean(axis=1)
    return fmt, data, rate, align, mono


def loud_frames(mono, rate):
    """True for every 10 ms that holds sound. The threshold stays well under the speech, so quiet word endings count."""
    size = max(1, int(rate * FRAME_S))
    count = -(-len(mono) // size)
    if not count:
        raise ValueError("There is no sound in this recording.")
    pad = np.zeros(count * size)
    pad[:len(mono)] = mono
    db = 10 * np.log10(np.mean(pad.reshape(count, size) ** 2, axis=1) + 1e-12)
    speech, floor = float(np.percentile(db, 95)), float(np.percentile(db, 5))
    if db.max() < -60:
        raise ValueError("There is no sound in this recording.")
    speech = max(speech, float(db.max()) - 25)   # mostly silence: the percentile is not speech yet
    return db > min(max(floor + 8, speech - 50), speech - 20), size


def safe(name, fallback="recording"):
    """A file name every system takes (Windows has the strictest rules)."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', " ", name)
    return re.sub(r"\s+", " ", name).strip(" .")[:60].strip(" .") or fallback


def run(action, inputs, ctx):
    ctx.status("Reading the file")
    _, _, rate, _, mono = read_wav(inputs["audio"])
    loud, size = loud_frames(mono, rate)
    on = np.flatnonzero(loud)
    edge = int(rate * EDGE_S)
    mono = mono[max(0, int(on[0]) * size - edge):min(len(mono), (int(on[-1]) + 1) * size + edge)]
    ctx.progress(0.2)
    if rate != RATE:
        ctx.status("Changing the sample rate")
        g = math.gcd(RATE, rate)
        mono = resample_poly(mono, RATE // g, rate // g)
    ctx.progress(0.5)
    ctx.status("Setting the loudness")
    out = cns_loudness.normalize(mono, RATE, TARGET)
    ctx.log("%.1f LUFS, %.1f dBTP" % (cns_loudness.integrated(out, RATE), cns_loudness.true_peak(out)))
    name = safe(os.path.splitext(os.path.basename(inputs["audio"]))[0]) + " reels.wav"
    with wave.open(os.path.join(ctx.work_dir, name), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.clip(np.round(out.astype(np.float64) * 32767), -32768, 32767).astype("<i2").tobytes())
    ctx.progress(1.0)
    return {"outputs": [name]}
