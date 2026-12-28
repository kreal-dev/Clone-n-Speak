"""Split by pauses: one WAV into pieces "01 …", "02 …". The samples of a piece are copied byte for byte.

A pause is a stretch quieter than a threshold that follows the recording itself (its noise floor and its loudest speech),
at least `pause_s` long. Every piece keeps 100 ms around the speech; a piece shorter than 1 s is joined to its neighbour.
"""
import os
import re
import struct

import numpy as np

PAD_S, MIN_PIECE_S, FRAME_S, MAX_PIECES = 0.1, 1.0, 0.01, 250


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


def pieces(mono, rate, pause_s):
    """[(first sample, end sample)] of the pieces."""
    loud, size = loud_frames(mono, rate)
    edges = np.flatnonzero(np.diff(np.concatenate([[0], loud.astype(np.int8), [0]])))
    spans = []
    for a, b in zip(edges[::2] * size, edges[1::2] * size):
        if spans and a - spans[-1][1] < pause_s * rate - 0.5:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    pad = int(rate * PAD_S)
    out = [[max(0, int(a) - pad), min(len(mono), int(b) + pad)] for a, b in spans]
    i = 0
    while len(out) > 1 and i < len(out):
        if out[i][1] - out[i][0] >= MIN_PIECE_S * rate:
            i += 1
            continue
        # join with the nearer neighbour, the pause between them included
        left = out[i][0] - out[i - 1][1] if i else None
        right = out[i + 1][0] - out[i][1] if i + 1 < len(out) else None
        j = i - 1 if right is None or (left is not None and left <= right) else i
        out[j:j + 2] = [[out[j][0], out[j + 1][1]]]
        i = j
    return out


def safe(name, fallback="recording"):
    """A file name every system takes (Windows has the strictest rules)."""
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', " ", name)
    return re.sub(r"\s+", " ", name).strip(" .")[:60].strip(" .") or fallback


def run(action, inputs, ctx):
    ctx.status("Reading the file")
    fmt, data, rate, align, mono = read_wav(inputs["audio"])
    ctx.status("Looking for pauses")
    found = pieces(mono, rate, float(inputs.get("pause_s", 0.5)))
    if len(found) > MAX_PIECES:
        raise ValueError("Too many pieces. Choose a longer pause.")
    stem = safe(os.path.splitext(os.path.basename(inputs["audio"]))[0])
    names = []
    for i, (a, b) in enumerate(found):
        body = data[a * align:b * align]
        name = "%0*d %s.wav" % (3 if len(found) > 99 else 2, i + 1, stem)
        head = b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt + b"\0" * (len(fmt) & 1) + b"data" + struct.pack("<I", len(body))
        with open(os.path.join(ctx.work_dir, name), "wb") as f:
            f.write(b"RIFF" + struct.pack("<I", len(head) + len(body) + (len(body) & 1)) + head)
            f.write(body)
            f.write(b"\0" * (len(body) & 1))
        names.append(name)
        ctx.progress((i + 1) / len(found))
    return {"outputs": names}
