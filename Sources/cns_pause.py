"""The pause tag in a text: "[pause 1.5]" / "[пауза 1,5]" / "[pause]" (1 s).

The app adds the silence itself, so the tag is cut out before any model, check or subtitle sees the text.
Standard library only: cns_edge runs in an environment without the engine.
"""
import re

import cns_emotion

TAG = re.compile(r"\[\s*(?:pause|пауза)(?:\s+(\d+(?:[.,]\d*)?|[.,]\d+))?\s*\]", re.IGNORECASE)
DEFAULT, SHORTEST, LONGEST = 1.0, 0.1, 10.0


def strip(text):
    """The text without its pause and emotion tags."""
    return cns_emotion.strip(re.sub(r"[ \t]{2,}", " ", TAG.sub(" ", text or "")).strip())


def split(text):
    """(lead, [(speech, pause after it in seconds or None)]). Pieces with nothing to say are dropped; tags in a row add up."""
    parts, lead, out = TAG.split(text or ""), 0.0, []
    for i, part in enumerate(parts):
        if i % 2:
            seconds = min(LONGEST, max(SHORTEST, float(part.replace(",", ".")))) if part else DEFAULT
            if out:
                out[-1] = (out[-1][0], (out[-1][1] or 0.0) + seconds)
            else:
                lead += seconds
            continue
        part = cns_emotion.strip(part)
        if re.search(r"\w", part):
            out.append((part.strip(), None))
    return lead, out
