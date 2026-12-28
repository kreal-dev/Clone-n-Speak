"""Sort takes into folders: copies to <voice or date>/<start of the text>.wav. The originals are only read.

A take from the history comes with its text, voice and date; a file from the disk has its name and modification date.
"""
import datetime
import os
import re
import shutil

RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.I)


def safe(name, fallback, limit=40):
    """A file or folder name every system takes (Windows has the strictest rules); long text is cut at a word."""
    name = re.sub(r"\[[^\]\n]{0,24}\]", " ", name).replace("\u0301", "")   # pause tags and stress marks are not words
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    if len(name) > limit:
        cut = name[:limit + 1]
        name = cut[:cut.rfind(" ")] if cut.rfind(" ") > limit // 2 else cut[:limit]
    name = name.strip(" .,;-") or fallback
    return "_" + name if RESERVED.match(name) else name


def run(action, inputs, ctx):
    takes = inputs["takes"]
    by_voice = inputs.get("by", "Voice") == "Voice"
    used, names = set(), []
    for i, take in enumerate(takes):
        src = take["path"]
        stem, ext = os.path.splitext(os.path.basename(src))
        date = take.get("date") or datetime.date.fromtimestamp(os.path.getmtime(src)).isoformat()
        folder = safe(take.get("voice") or "", safe(date, "takes")) if by_voice else safe(date, "takes")
        base = safe(take.get("text") or "", safe(stem, "take"))
        ext = re.sub(r"[^A-Za-z0-9.]", "", ext)[:8] or ".wav"
        name, n = base, 1
        while (folder + "/" + name + ext).lower() in used:   # Mac and Windows do not tell letter case apart
            n += 1
            name = "%s %d" % (base, n)
        rel = folder + "/" + name + ext
        used.add(rel.lower())
        os.makedirs(os.path.join(ctx.work_dir, folder), exist_ok=True)
        shutil.copyfile(src, os.path.join(ctx.work_dir, folder, name + ext))
        names.append(rel)
        ctx.progress((i + 1) / len(takes))
    return {"outputs": names}
