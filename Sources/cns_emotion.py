"""Emotion tags in a text: "[angry]" / "[злость]" hold until the next one; "[neutral]" goes back to the voice as it is.

The tags are cut out before any model, check or subtitle sees the text, and so is any other unknown one-word tag.
VoxCPM2 is told an emotion in words, "(angry)text", beside the person's recording: its authors' own way. OmniVoice cannot be
told, it speaks the way its sample does, so it gets one: the person's own recording of that mood, else a phrase VoxCPM2 read
once with this emotion in this voice (moods/auto-<emotion>.wav in the voice's folder, so it moves with the voice).
A model reads every take anew, 0.54 or 0.64 like the person with nothing changed: several are made and the closest is kept.
The sound itself is never altered: moving its tone or passing it through another model made the person someone else.
Standard library only at import: cns_edge runs in an environment without the engine.
"""
import hashlib
import json
import os
import plistlib
import re
import sys
import traceback
import wave

# id: (how VoxCPM2 is told, Russian names, the person's own mood that means the same)
EMOTIONS = {
    "angry": ("furious, angry, shouting, sharp and loud", ("злость", "злой", "злая", "гнев"), "angry"),
    "happy": ("cheerful, a warm light smile in the voice, natural and relaxed", ("радость", "радостно"), "cheerful"),
    "sad": ("very sad, crying, quiet trembling voice, slow", ("грусть", "грустно", "печаль"), "sad"),
    "scared": ("terrified, frightened, breathless, whispering fast", ("страх", "испуг"), "scared"),
    "surprised": ("very surprised, astonished, amazed, rising voice", ("удивление", "удивлённо"), "surprised"),
    "sarcastic": ("sarcastic, mocking, amused, drawling", ("сарказм", "саркастично"), "sarcastic"),
    "tender": ("tender, warm, soft and loving voice, gentle", ("нежность", "нежно"), "warm"),
    "excited": ("very excited, thrilled, fast and energetic, loud", ("восторг", "возбуждённо"), "energetic"),
    "irritated": ("irritated, annoyed, tense, clipped words", ("раздражение", "раздражённо"), "irritated"),
    "serious": ("serious and firm, confident tone", ("серьёзно", "серьёзность"), "serious"),
    "tired": ("tired, exhausted, low and slow voice, sighing", ("усталость", "устало"), "tired"),
    "whisper": ("whispering, very quiet breathy voice", ("шёпот", "шепотом"), "whisper"),
    "neutral": ("", ("нейтрально", "обычно", "спокойно"), "neutral"),
}
# the sounds OmniVoice voices (worker.NONVERBAL_TAGS): they are tags too, but not ours
SOUNDS = ("laughter", "sigh", "confirmation-en", "question-en", "question-ah", "question-oh", "question-ei", "question-yi",
          "surprise-ah", "surprise-oh", "surprise-wa", "surprise-yo", "dissatisfaction-hnn")

_ALIAS = {name.replace("ё", "е"): key for key, (_, names, _own) in EMOTIONS.items() for name in (key,) + names}
TAG = re.compile(r"\[\s*([^\W\d_](?:[^\W\d_]|-){1,23})\s*\]")  # one word in brackets; "[B EY1 S]" and "[1]" are not tags

# What the emotion sample says, and therefore its transcript
PHRASES = {
    "ru": {"angry": "Да сколько можно! Кто разрешил это трогать?! Немедленно верните всё на место!",
           "happy": "Как же здорово, что всё получилось! Это просто лучший день в моей жизни!",
           "sad": "Мы так надеялись, что всё получится. А теперь уже ничего не вернуть.",
           "scared": "Тише, тише! Слышите? Там кто-то есть, прямо за дверью. Не открывайте!",
           "surprised": "Да ладно! Не может быть! Это правда вы? Вот это да, кто бы мог подумать!",
           "sarcastic": "Ну конечно, гениальный план. И как же никто раньше не догадался?",
           "tender": "Иди сюда, моё солнышко. Всё будет хорошо, я рядом и никуда не уйду.",
           "excited": "Смотри, смотри, это невероятно! Мы сделали это, мы правда это сделали!",
           "irritated": "Ну вот, опять. Сколько раз повторять одно и то же? Это уже не смешно.",
           "serious": "Слушайте внимательно. Дело серьёзное, и второго шанса у нас не будет.",
           "tired": "Всё, больше нет сил. Давай закончим завтра, сегодня был такой длинный день.",
           "whisper": "Подойди поближе, это секрет. Только никому не говори, хорошо?",
           "": "Сегодня отличный день, чтобы рассказать одну историю. Слушайте внимательно, я начинаю."},
    "uk": {"": "Сьогодні чудовий день, щоб розповісти одну історію. Слухайте уважно, я починаю."},
    "en": {"angry": "How many times do I have to say it! Who touched this?! Put everything back right now!",
           "happy": "It worked, it really worked! This is simply the best day of my life!",
           "sad": "We had hoped so much that it would work. Now nothing can be brought back.",
           "scared": "Quiet, quiet! Did you hear that? Someone is there, right behind the door. Don't open it!",
           "surprised": "No way! That can't be true! Is it really you? Wow, who would have thought!",
           "sarcastic": "Oh sure, a brilliant plan. How come nobody ever thought of that before?",
           "tender": "Come here, my dear. Everything will be all right, I am here and I am not leaving.",
           "excited": "Look, look, this is incredible! We did it, we really did it!",
           "irritated": "Here we go again. How many times do I have to repeat it? This is not funny anymore.",
           "serious": "Listen carefully. This is a serious matter, and we will not get a second chance.",
           "tired": "That's it, I have no strength left. Let's finish tomorrow, it has been such a long day.",
           "whisper": "Come closer, this is a secret. Just don't tell anyone, all right?",
           "": "Today is a good day to tell you a story. Listen carefully, I am about to begin."},
}
OWN = 3.0  # seconds: OmniVoice asks for 3–10 of them; recordings of 2.5 s came out 0.5 like the person, made samples 0.6–0.7
LOW = 0.5  # a sample less like the person than this is not used
SEEDS = (11, 48, 93, 7, 29)
MADE = 2  # the kind of the samples: a higher number makes them anew
EXPRESSION = 0.2  # how much a take's expression counts beside its likeness, so the flattest one does not win


def lookup(word):
    return _ALIAS.get((word or "").strip().lower().replace("ё", "е"))


def _ours(m):
    """An emotion, or an unknown tag (dropped, never read aloud). Pauses and sounds are not ours."""
    word = m.group(1).lower()
    return word not in SOUNDS and word not in ("pause", "пауза")


def has(text):
    return any(lookup(m.group(1)) for m in TAG.finditer(text or ""))


def strip(text):
    """The text without emotion tags and unknown tags; a text without them comes back as it is."""
    if not any(_ours(m) for m in TAG.finditer(text or "")):
        return text or ""
    out = TAG.sub(lambda m: " " if _ours(m) else m.group(0), text)
    return re.sub(r" +([,.!?;:…])", r"\1", re.sub(r"[ \t]{2,}", " ", out)).strip()


def split(text):
    """[(emotion or None, text)]. A tag inside a word applies from that word on, so the word stays whole."""
    text = re.sub(r"(\w+)(%s)(?=\w)" % TAG.pattern.replace(r"([^", r"(?:[^"), r" \2 \1", text or "")
    out, current, last = [], None, 0
    for m in TAG.finditer(text):
        if not _ours(m):
            continue
        out.append((current, text[last:m.start()]))
        key = lookup(m.group(1))
        if key:
            current = None if key == "neutral" else key
        last = m.end()
    out.append((current, text[last:]))
    joined = []
    for emotion, part in out:
        if not re.search(r"\w", part) and not re.search(r"\[\s*(?:pause|пауза)", part, re.IGNORECASE):
            continue
        if joined and joined[-1][0] == emotion:
            joined[-1] = (emotion, re.sub(r"[ \t]{2,}", " ", joined[-1][1] + " " + part.lstrip(" \t")))
        else:
            joined.append((emotion, part))
    return [(e, p.strip()) for e, p in joined]


def plan(plan_speech, text, max_chars=160, default=None):
    """plan_speech (worker.py) piece by piece: (segments, gaps, lead, tail, emotion of every segment). `default` is the
    emotion of the text before the first tag and after "[neutral]" (the mood chosen on the page)."""
    pieces = split(text)
    segments, gaps, moods, lead, waiting = [], {}, [], 0.0, 0.0
    for emotion, part in pieces:
        segs, inner, first, last = plan_speech(part, max_chars)
        if not segs:
            waiting += first + last
            continue
        if segments:
            # a new emotion alone is no new paragraph
            if not re.search(r"\n\s*\n\s*(?:\[[^\]]*\]\s*)?" + re.escape(segs[0][0][:12]), text):
                segments[-1] = (segments[-1][0], False)
            if waiting + first:
                gaps[len(segments) - 1] = waiting + first
        else:
            lead = waiting + first
        gaps.update({len(segments) + i: g for i, g in inner.items()})
        segments += segs
        moods += [emotion or default] * len(segs)
        waiting = last
    return segments, gaps, lead, waiting, moods


def home(voice):
    folder = os.path.dirname(os.path.abspath(voice.get("raw_audio") or voice.get("base_audio") or voice["audio"]))
    return os.path.dirname(folder) if os.path.basename(folder) == "moods" else folder


def _source(voice):
    """The recording the voice is: reference.wav of its folder, or the card of a designed voice."""
    folder = home(voice)
    ref = os.path.join(folder, "reference.wav")
    if os.path.isfile(ref):
        return folder, ref, ""
    audio = voice.get("raw_audio") or voice.get("base_audio") or voice["audio"]
    return folder, audio, os.path.splitext(os.path.basename(audio))[0] + "-"


def _sha(path):
    h = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _long_enough(path):
    try:
        with wave.open(path) as f:
            return f.getnframes() >= OWN * f.getframerate()
    except Exception:   # not a plain PCM file: the engine reads it, its length is not known here
        return True


def _own(voice, emotion, short=False):
    """The person's own recording of this emotion, which comes first when it is long enough: a voice spec or None.
    short: any length will do, there is nothing better."""
    folder = home(voice)
    try:
        with open(os.path.join(folder, "meta.plist"), "rb") as f:
            moods = plistlib.load(f).get("moods") or {}
    except Exception:
        return None
    for name in dict.fromkeys((emotion, EMOTIONS.get(emotion, ("", (), ""))[2])):
        base = os.path.join(folder, "moods", name)
        text = ((moods.get(name) or {}).get("refText") or "").strip()
        if name in moods and text and os.path.isfile(base + ".wav") and (short or _long_enough(base + ".wav")):
            return {"audio": base + ".wav", "prompt": base + ".npz", "ref_text": text}
    return None


def _name(emotion, words):
    return "custom-" + hashlib.sha1(words.encode("utf-8")).hexdigest()[:10] if emotion == "words" else emotion


def _auto(voice, emotion, words):
    folder, source, prefix = _source(voice)
    return os.path.join(folder, "moods", prefix + "auto-" + _name(emotion, words)), source


def _made(base, source):
    """(spec or None, whether it was made at all) of the sample on disk. A sample of an earlier recording, or of an earlier
    kind, is not there; a None spec that was made is a sample too unlike the person."""
    try:
        with open(base + ".json", encoding="utf-8") as f:
            meta = json.load(f)
    except Exception:
        return None, False
    if meta.get("source") != _sha(source) or meta.get("made") != MADE:
        return None, False
    if meta.get("likeness", 0) < LOW:
        return None, True
    if not os.path.isfile(base + ".wav"):
        return None, False
    return {"audio": base + ".wav", "prompt": base + ".npz", "ref_text": meta["text"]}, True


def _language(voice, language):
    try:
        with open(os.path.join(home(voice), "meta.plist"), "rb") as f:
            own = plistlib.load(f).get("language")
    except Exception:
        own = None
    for code in (own, language):
        if code in PHRASES:
            return code
    return "en"


def _manner(W, wav):
    """How a phrase is said: median tone and its range (semitones), loudness of the speech (dB). wav at W.SR."""
    import numpy as np
    wav = np.asarray(wav, dtype=np.float32)
    f0 = W.track_f0(wav)
    tone = 12 * np.log2(f0[f0 > 0]) if (f0 > 0).any() else np.zeros(1)
    n = W.SR // 50
    frames = wav[: len(wav) // n * n].reshape(-1, n)
    db = 10 * np.log10((frames ** 2).mean(axis=1) + 1e-10) if len(frames) else np.zeros(1)
    return float(np.median(tone)), float(np.percentile(tone, 90) - np.percentile(tone, 10)), float(db[db > db.max() - 30].mean())


def _expression(take, plain):
    """0…1: how far a take is from the person's ordinary speech in tone, range and loudness."""
    return sum(min(abs(t - p) / full, 1.0) for t, p, full in zip(take, plain, (3.0, 3.0, 6.0))) / 3


def score(W, wav, me, plain):
    """How good a take with an emotion is: like the person first, then how far from ordinary speech. wav at W.SR."""
    alike = float(W.likeness(W.voice_print(wav), me))
    return (alike >= LOW, alike + EXPRESSION * _expression(_manner(W, wav), plain))


def _takes(W, req, voice, me, missing, words, language, low_memory):
    """[(emotion, text, how, audio)]: VoxCPM2 reads a phrase per emotion in the person's voice; of the takes the one
    that is both like the person and expressive. The model is not referenced after this returns."""
    vox = sys.modules["cns_vox"]
    engine, core = vox._engine, W.core
    W.unload_tts()
    model = engine.ensure(req["vox_model"], low_memory)
    sr = int(engine.sample_rate(model))
    phrases = PHRASES[_language(voice, language)]
    made = []
    for n, emotion in enumerate(missing):
        W.status(W.T("Preparing the emotion {i} of {n} (once per voice)…", i=n + 1, n=len(missing)))
        try:
            source = _auto(voice, emotion, words)[1]
            how = vox.instruction(words if emotion == "words" else EMOTIONS[emotion][0])
            text = phrases.get(emotion) or phrases.get("") or PHRASES["en"][""]
            who = engine.prompt(model, source, None)
            plain = _manner(W, W.load_mono(source))
            takes = []
            for seed in SEEDS:
                kw = {"cfg": 2.0, "steps": 10, "retry": True, "seed": seed, "max_len": vox._max_len(text)}
                raw = engine.take(model, "(%s)%s" % (how, text), who, kw, False)
                x = core.resample(W.polish(raw, sr, pad=0.0, trim=False), sr, W.SR)
                takes.append((score(W, x, me, plain), x))
            made.append((emotion, text, how, max(takes, key=lambda t: t[0])[1]))
        except Exception:  # this emotion failed: the others are still made
            traceback.print_exc(file=sys.stderr)
    return made


def _make(W, req, voice, missing, words, language, low_memory):
    me = W.sample_print(voice)
    if me is None:  # nothing to measure with now: nothing is remembered about these samples
        raise RuntimeError("no voice print")
    for emotion, text, how, wav in _takes(W, req, voice, me, missing, words, language, low_memory):
        base, source = _auto(voice, emotion, words)
        alike = float(W.likeness(W.voice_print(wav), me))
        os.makedirs(os.path.dirname(base), exist_ok=True)
        for old in (base + ".npz", base + ".wav"):
            if os.path.exists(old):
                os.remove(old)
        if alike >= LOW:
            W.write_wav(base + ".wav", W.cns_studio.clean_edges(wav, W.SR))
        with open(base + ".json", "w", encoding="utf-8") as f:
            json.dump({"source": _sha(source), "likeness": round(alike, 3), "text": text, "how": how, "made": MADE}, f, ensure_ascii=False)


def samples(W, req, voice, emotions, words, language, low_memory=False):
    """({emotion: voice spec to clone it from}, {emotion: why it has none}). VoxCPM2 makes what is missing."""
    found, lacking, missing = {}, {}, []
    can = bool(req.get("vox_model") and "cns_vox" in sys.modules)
    for emotion in emotions:
        own = None if emotion == "words" else _own(voice, emotion)
        if own:
            found[emotion] = W.cns_studio.voice(W, req, own)
            continue
        spec, made = _made(*_auto(voice, emotion, words))
        if spec:
            found[emotion] = spec
        elif made:
            lacking[emotion] = "unlike"
        else:
            missing.append(emotion)
    if missing and not can:
        lacking.update(dict.fromkeys(missing, "voxcpm2"))
    elif missing:
        try:
            _make(W, req, voice, missing, words, language, low_memory)
        except Exception:  # VoxCPM2 did not load or speak: those phrases are spoken plainly
            traceback.print_exc(file=sys.stderr)
        finally:
            W.vox_unload()
        for emotion in missing:
            spec, made = _made(*_auto(voice, emotion, words))
            if spec:
                found[emotion] = spec
            else:
                lacking[emotion] = "unlike" if made else "failed"
    for emotion in list(lacking):
        own = None if emotion == "words" else _own(voice, emotion, short=True)
        if own:
            found[emotion] = W.cns_studio.voice(W, req, own)
            del lacking[emotion]
    return found, lacking


def hint(W, lacking):
    """What to tell the person when some phrases were spoken without their emotion."""
    reasons = set(lacking.values())
    if not reasons:
        return ""
    if "voice" in reasons:
        return W.T("Choose a voice: OmniVoice takes emotions from its recordings. Spoken without them.")
    if "voxcpm2" in reasons:
        return W.T("To speak with emotions, download VoxCPM2 on the Models page. Spoken without them.")
    return W.T("Some emotions didn’t sound like this voice, so those phrases are spoken plainly.")
