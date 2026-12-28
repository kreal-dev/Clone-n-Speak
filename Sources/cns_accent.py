"""Accent removal at speech time. OmniVoice speaks from a bridge sample: a clean native narrator's recording given the
person's timbre by Seed-VC, once per voice and language, followed by the person's own recording. Speech with a mood or an
emotion, and VoxCPM2, go phrase by phrase: the narrator reads the text, Seed-VC gives the reading the person's timbre.

The narrators ship with the app (narrators/<language>-<m|f>.wav with the words in .txt, made by tools/narrators.py;
none of them is a living person). For a language without one, OmniVoice designs a narrator by tags once per voice
(native-<language>.wav/.txt next to the voice).

`W` is the worker module; the engines come as callables, so this file knows neither.
"""
import glob
import json
import os
import tempfile

import cns_studio

NARRATORS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "narrators")
PASSES = 1               # Seed-VC passes (25 steps each), picked by ear over two; req["accent_passes"] overrides
# Soft edges: a narrator's last word died away within 20-30 ms and sounded cut off
MELODY = 1.2             # how much wider the melody of a converted phrase is made; likeness stays (0.61 and 0.63)
SILENCE = 0.4            # seconds of silence on both sides of a reading before Seed-VC
AFTER = 0.1              # and around a converted take
QUIET_DB = 50.0          # this far below the loudest 10 ms is not speech
HEAD, TAIL = 0.06, 0.2   # kept before and after the speech
FADE_IN, FADE_OUT = 0.02, 0.12
EDGES = HEAD + TAIL + 2 * AFTER   # silence two neighbouring takes bring into the pause between them


def home(voice):
    """The folder of the voice (a mood's sample lives in its moods/ subfolder)."""
    folder = os.path.dirname(os.path.abspath(voice["audio"]))
    return os.path.dirname(folder) if os.path.basename(folder) == "moods" else folder


def trained(voice):
    """A language the user trained with the button. Its sample is used only where Seed-VC is not installed."""
    path = voice.get("adapt_prompt")
    if not path or not os.path.exists(path):
        return False
    try:
        with open(os.path.splitext(path)[0] + ".json", encoding="utf-8") as f:
            return bool(json.load(f).get("trained"))
    except Exception:
        return False


def wanted(req, language):
    """Speech through a narrator: the app asked for accent removal (adapt_prompt) and Seed-VC is installed (native)."""
    voice = req.get("voice") or {}
    return bool(req.get("native") and voice.get("adapt_prompt") and voice.get("audio") and language)


def forget(voice_dir):
    """A new sample: a narrator made for the previous one may be of the wrong gender, a bridge has the previous voice."""
    for kind in ("native-*", "bridge-*"):
        for f in glob.glob(os.path.join(glob.escape(voice_dir), kind)):
            os.remove(f)


def _load(base, name):
    try:
        with open(base + ".txt", encoding="utf-8") as f:
            words = f.read().strip()
    except OSError:
        return None
    return {"wav": base + ".wav", "text": words, "name": name} if words and os.path.exists(base + ".wav") else None


def narrator(W, req, language, text, design):
    """{"wav", "text", "name"} of the narrator for this voice and language, or None when there is none. The gender
    follows the pitch of the person's sample. design(phrase, gender) -> a narrator reading it at W.SR, for languages
    that ship without one (None: the engine can't make one)."""
    voice = req["voice"]
    # a mood's recording may be far higher than the person's voice: the gender comes from the voice's own sample
    gender = "m" if W.voice_pitch(W.load_mono(voice.get("base_audio") or voice["audio"])) < 165 else "f"
    name = "%s-%s" % (language, gender)
    found = _load(os.path.join(NARRATORS, name), name)
    if found or not design:
        return found
    base = os.path.join(home(voice), "native-" + language)
    found = _load(base, name)
    if not found:
        phrase = W.bridge_text(language, text) or W._TAG_RE.sub(" ", text).strip()
        W.write_wav(base + ".wav", soft(design(phrase, gender), W.SR))
        with open(base + ".txt", "w", encoding="utf-8") as f:
            f.write(phrase + "\n")
        found = _load(base, name)
    return found


def soft(wav, sr, pad=AFTER):
    """Room around the speech and a tail that fades instead of stopping: HEAD/TAIL beyond the speech, cosine fades,
    `pad` seconds of silence on both sides."""
    import numpy as np
    wav = np.asarray(wav, dtype=np.float32)
    n = int(sr * 0.01)
    frames = wav[: len(wav) // n * n].reshape(-1, n)
    db = 20 * np.log10(np.sqrt((frames ** 2).mean(axis=1)) + 1e-7)
    loud = np.where(db > max(db.max() - QUIET_DB, -90))[0] if len(db) else []
    if not len(loud):
        return wav
    out = np.array(wav[max(0, loud[0] * n - int(sr * HEAD)): (loud[-1] + 1) * n + int(sr * TAIL)], dtype=np.float32)
    short = int(sr * TAIL) - (len(wav) - (loud[-1] + 1) * n)
    if short > 0:  # a reading that stops dead gets its tail as silence after a fade
        fade = min(len(out), int(sr * FADE_OUT))
        out[-fade:] *= np.cos(np.linspace(0, np.pi / 2, fade, dtype=np.float32)) ** 2
        out = np.concatenate([out, np.zeros(short, dtype=np.float32)])
    head, tail = min(int(sr * FADE_IN), len(out) // 4), min(int(sr * FADE_OUT), len(out) // 4)
    out[:head] *= np.linspace(0, 1, head, dtype=np.float32)
    out[len(out) - tail:] *= np.cos(np.linspace(0, np.pi / 2, tail, dtype=np.float32)) ** 2
    silence = np.zeros(int(sr * pad), dtype=np.float32)
    return np.concatenate([silence, out, silence])


# names for the statuses when the app sends only a code (desktop); the Mac app sends the name in its own language
_NAMES = {"en": ("English", "английский"), "de": ("German", "немецкий"), "es": ("Spanish", "испанский"),
          "fr": ("French", "французский"), "it": ("Italian", "итальянский"), "pt": ("Portuguese", "португальский"),
          "pl": ("Polish", "польский"), "nl": ("Dutch", "нидерландский"), "cs": ("Czech", "чешский"),
          "ru": ("Russian", "русский"), "uk": ("Ukrainian", "украинский")}


def progress_note(W, req, language, takes):
    """Status of the conversion, counted in phrases: `takes` waves in a row belong to one phrase."""
    name = (req.get("voice") or {}).get("adapt_name")
    if not name or name == language:
        pair = _NAMES.get(language)
        name = pair and pair[1 if W._LANG == "ru" else 0]

    def note(i, n):
        done, total = (i - 1) // takes + 1, max(1, n // takes)
        if name:
            return W.T("Speaking {lang} in your voice: {i} of {n}…", lang=name, i=done, n=total)
        return W.T("Speaking in your voice: {i} of {n}…", i=done, n=total)

    return note


BRIDGE = 1               # the format of a bridge sample: a higher number makes them anew
GAP = 0.3                # seconds between its halves


def bridge(W, req, language, cast, release, build):
    """A sample that speaks `language` natively and is the person: the narrator's own recording put once through Seed-VC,
    then the person's real recording. OmniVoice cloning it is closer to the person than a conversion of every phrase
    (likeness 0.61 against 0.45–0.58), keeps most of the native pronunciation (0.59; the person's own sample alone
    0.47) and needs no Seed-VC afterwards. Kept next to the voice; returns the path of its prompt.

    build(audio, text, path) makes the OmniVoice prompt."""
    voice = req["voice"]
    base = os.path.join(home(voice), "bridge-" + language)
    stat = os.stat(voice["audio"])
    made_of = [BRIDGE, cast["name"], cast["text"], voice.get("ref_text") or "", stat.st_size, int(stat.st_mtime)]
    try:
        with open(base + ".json", encoding="utf-8") as f:
            if json.load(f) == made_of and os.path.exists(base + ".npz"):
                return base + ".npz"
    except (OSError, ValueError):
        pass
    import numpy as np
    spoken = convert(W, req, [W.load_mono(cast["wav"])], release, language, melody=1.0)[0]
    own, words = cns_studio.natural(W, voice), (voice.get("ref_text") or "").strip()
    if words and cns_studio.cut_off(own, W.SR):   # it stops mid-word: that word would be heard at the edges of phrases
        own, words = cns_studio.whole_sentences(own, words, W.SR) or (own, words)

    def level(x):
        loud = np.abs(x) > 1e-3
        return x * (0.1 / np.sqrt((x[loud] ** 2).mean())) if loud.any() else x

    W.write_wav(base + ".wav", np.concatenate([level(spoken), np.zeros(int(W.SR * GAP), np.float32), level(own)]).astype(np.float32))
    build(base + ".wav", (cast["text"] + " " + words).strip(), base + ".npz")
    with open(base + ".json", "w", encoding="utf-8") as f:
        json.dump(made_of, f, ensure_ascii=False)
    return base + ".npz"


def convert(W, req, waves, release, language=None, takes=1, melody=MELODY, target=None, keep=None, note=None):
    """All takes through Seed-VC in one batch, to the person's voice, with soft edges. The speech models and Whisper are
    unloaded first: Seed-VC next to them left 16 GB Macs with under 20 % free. Its process stays for the next request
    where memory allows (W.keep_seedvc), or as `keep` says. target: the person's recording (at W.SR) when it is not the plain one."""
    release()
    W.unload_stt()
    # the narrator's own click before a phrase would come out of Seed-VC as an audible "uh"
    sources = [soft(cns_studio.clean_edges(w, W.SR), W.SR, SILENCE) for w in waves]
    with tempfile.TemporaryDirectory(prefix="cns-target-") as tmp:
        path = os.path.join(tmp, "target.wav")
        W.write_wav(path, cns_studio.natural(W, req["voice"]) if target is None else target)
        converted = W.convert_voices(req["native"], sources, path,
                                     passes=int(req.get("accent_passes") or PASSES), keep=W.keep_seedvc(req) if keep is None else keep,
                                     note=note or progress_note(W, req, language, takes))
    # Seed-VC puts a click and its fading tail where the source was silent, and keeps the source's time: what lies
    # before and after the source's speech is silenced before the edges are made (soft would keep the click as speech)
    # Seed-VC narrows the melody of the reading (13 semitones become 7): some of it is given back
    return [soft(W.polish(W.scale_melody(cns_studio.mute_outside(cns_studio.mute_pauses(x, s, W.SR), W.SR, SILENCE, len(s) / W.SR - SILENCE), melody), pad=0.0, trim=False), W.SR)
            for x, s in zip(converted, sources)]


def judge(W, req, language, text, takes, stt, me):
    """Scores converted takes of one phrase (audio at W.SR) by pronunciation and likeness; fills cer, heard, score."""
    spoken = W._spoken(text, language)
    for t in takes:
        t["heard"] = W.transcribe_wave(stt, t["audio"], language)
        t["cer"] = W.char_error_rate(spoken, W._spoken(t["heard"], language))
        like = W.likeness(W.voice_print(t["audio"]), me) if me is not None else 0.0
        t["score"] = min(W.pronunciation(stt, t["audio"], text, language), 0.9) + like
