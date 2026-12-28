"""Who speaks and what is said, written into a finished WAV: the artist is the voice, the track is the text. Players,
Telegram and Finder show them; MP3, M4A and FLAC copies take them from the WAV. Standard library only (cns_edge)."""
import os
import plistlib
import re
import struct
import sys
import traceback

TITLE = 150   # characters of the track name; the whole text goes to the comment


def spoken(text):
    """The text as it is read: without emotion, pause and sound tags and without stress marks."""
    text = re.sub(r"\[[^\]\n]{1,40}\]", " ", text or "").replace("\u0301", "")
    return re.sub(r"\s+([,.!?;:…])", r"\1", " ".join(text.split()))


def title(text):
    text = spoken(text)
    if len(text) <= TITLE:
        return text
    return re.sub(r"\W+$", "", text[:TITLE].rsplit(" ", 1)[0]) + "…"


def voice_name(voice):
    """The name of a cloned voice, from its folder."""
    folder = os.path.dirname(os.path.abspath((voice or {}).get("base_audio") or (voice or {}).get("audio") or "x"))
    if os.path.basename(folder) == "moods":
        folder = os.path.dirname(folder)
    try:
        with open(os.path.join(folder, "meta.plist"), "rb") as f:
            return str(plistlib.load(f).get("name") or "")
    except Exception:
        return ""


def _chunk(name, data):
    return name + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2)


def _frame(name, text, comment=False):
    body = b"\x01" + (b"und\xff\xfe\0\0" if comment else b"") + text.encode("utf-16")
    return name + struct.pack(">I", len(body)) + b"\0\0" + body


def chunks(name, artist, comment=""):
    """The two forms players read: RIFF INFO (Windows, ffmpeg) and ID3 (Finder, Music)."""
    info = b"INFO" + b"".join(_chunk(k, v.encode("utf-8") + b"\0") for k, v in ((b"INAM", name), (b"IART", artist), (b"ICMT", comment)) if v)
    frames = b"".join(_frame(k, v, k == b"COMM") for k, v in ((b"TIT2", name), (b"TPE1", artist), (b"COMM", comment)) if v)
    n = len(frames)
    size = bytes((n >> s) & 127 for s in (21, 14, 7, 0))
    return _chunk(b"LIST", info) + _chunk(b"id3 ", b"ID3\x03\0\0" + size + frames)


def write(path, text, artist):
    """Adds the tags after the sound; the sound is not touched, and a file that is not a plain WAV is left alone."""
    try:
        name = title(text)
        with open(path, "r+b") as f:
            head = f.read(12)
            f.seek(0, 2)
            size = f.tell()
            if head[:4] != b"RIFF" or head[8:] != b"WAVE" or struct.unpack("<I", head[4:8])[0] + 8 != size or not (name or artist):
                return
            said = spoken(text)
            f.write(chunks(name, artist, said if said != name else ""))
            size = f.tell()
            f.seek(4)
            f.write(struct.pack("<I", size - 8))
    except Exception:  # a finished file is never lost over its tags
        traceback.print_exc(file=sys.stderr)
