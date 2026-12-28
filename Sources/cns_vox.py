"""VoxCPM2 (OpenBMB, Apache-2.0) as the second speech engine of Clone'n'Speak.

What it adds to OmniVoice:
  design    a new voice from a description in plain words, no sample needed
  clone     a cloned voice that follows a style instruction ("whispering, slowly") — OmniVoice cannot
  ultimate  the sample is continued word for word (sample + transcript): the closest copy; no instruction here
  48 kHz    studio-rate output
  live      the take is sent in chunks while it is being spoken

A long text is spoken phrase by phrase like in OmniVoice, so memory does not grow with it. A designed voice would come
out as a different person in every phrase, so its first phrase becomes the reference for the rest of the text.
The style sliders, effects, presets and Auto-improve are the app's own and work the same for both engines.
"""
import base64
import cns_emotion
import json
import os
import re
import sys
import tempfile
import time
import traceback

W = None        # the worker module (bind)
_engine = None  # what runs the model (bind)

LANGUAGES = ("ar my zh da nl en fi fr de el he hi id it ja km ko lo ms no pl pt ru es sw sv tl th tr vi").split()

# The moods of the Speech page as instructions the model understands (it reads English and Chinese ones).
MOODS = {
    "calm": "calm and relaxed, soft voice, unhurried",
    "cheerful": "cheerful and smiling, bright happy tone",
    "energetic": "very energetic and excited, fast-paced",
    "serious": "serious and firm, confident tone",
    "warm": "warm, gentle and caring tone",
    "sad": "sad and melancholic, quiet, slow",
    "storyteller": "expressive storyteller, vivid intonation, dramatic pauses",
    **{k: cns_emotion.EMOTIONS[k][0] for k in ("angry", "scared", "sarcastic")},
}


_NAMES = {"uk": "Ukrainian", "ru": "Russian", "de": "German", "fr": "French", "es": "Spanish", "it": "Italian",
          "pl": "Polish", "pt": "Portuguese"}


FELT = 4  # takes of a phrase with an emotion in a cloned voice


def bind(worker, engine=None):
    """`engine` runs the model: a module with ensure(spec, low_memory), unload(), sample_rate(model), prompt(model, audio, text)
    and take(model, text, who, kw, live). Without one it is MLX (cns_vox_mlx); Windows and Linux bring PyTorch (vox_engine)."""
    global W, _engine
    W = worker
    if engine is None:
        import cns_vox_mlx as engine
        engine.bind(worker)
    _engine = engine


def unload():
    if _engine is not None:
        _engine.unload()


def instruction(text, mood=None):
    """The words in front of the text: the user's own description, else the mood's. Brackets would end it early."""
    text = re.sub(r"[()（）\[\]]", " ", text or "").strip()
    mood = MOODS.get(mood or "")
    return " ".join(", ".join(p for p in (text, mood) if p).split())


# How the narrator reads a mood in another language (the recording's voice comes afterwards, through Seed-VC)
_NARRATED = {"cheerful": "cheerful, energetic, smiling, lively and expressive, every word distinct"}


def narrated(mood):
    return _NARRATED.get(mood) or MOODS.get(mood or "") or cns_emotion.EMOTIONS.get(mood or "", ("",))[0]


def narrator_takes(spec, cast, mood, texts, seed, low_memory=False, how=None):
    """The narrator's reading of `texts` in this mood, at W.SR: VoxCPM2 speaks as the narrator does, with the mood said
    in words."""
    import cns_core as core
    model = _engine.ensure(spec, low_memory)
    who = _engine.prompt(model, cast["wav"], None)
    how, sr = instruction(how) if how else narrated(mood), int(_engine.sample_rate(model))
    out = []
    for i, text in enumerate(texts):
        W.status(W.T("Phrase {i} of {n}", i=i + 1, n=len(texts)) + W.T(": speaking…"))
        kw = {"cfg": 2.0, "steps": 10, "retry": True, "seed": seed + i * 101, "max_len": _max_len(text)}
        out.append(core.resample(_engine.take(model, f"({how}){text}", who, kw, False), sr, W.SR))
    return out


def _max_len(text):
    """Latent patches (6.25 per second) a phrase can reasonably need: stops a take that never ends."""
    return int(min(2000, 40 + 6.25 * 0.35 * W._tlen(text)))


def _change_speed(wav, sr, speed):
    """Tempo without pitch: the model has no speed control of its own."""
    if abs(speed - 1.0) < 0.02:
        return wav
    from fractions import Fraction
    import cns_formant
    ratio = Fraction(1.0 / speed).limit_denominator(64)
    return cns_formant._stretch_mono(wav, ratio.numerator, ratio.denominator)


def cmd_vox_sample(req):
    """A sample for VoxCPM2 alone (OmniVoice is not downloaded), with Whisper only: a long recording is cut to its best
    seconds by the rule of OmniVoice's clone, and the text is made to belong to what is kept."""
    T = W.T
    audio = req["audio"]
    ref_text = (req.get("ref_text") or "").strip()
    wav = W.load_mono(audio)
    result = {}
    if len(wav) / W.SR > 20 and (req.get("asr_path") or not ref_text):
        wav = W.trim_sample(wav)
        W.status(T("The sample is long — keeping its best {sec} seconds…", sec=round(len(wav) / W.SR)))
        audio = req["out"]
        W.write_wav(audio, wav)
        W.cns_accent.forget(os.path.dirname(os.path.abspath(audio)))  # a narrator chosen for the previous sample
        result["trimmed"] = audio
        ref_text = ""  # the old transcript no longer matches the shorter recording
    cleaned = W.cns_studio.sample(W, req, audio, raw=req["audio"])
    if cleaned:
        result["studio"] = cleaned
        wav = W.load_mono(audio)
    result["seconds"] = round(len(wav) / W.SR, 2)
    if not ref_text:
        result.update(W.cmd_transcribe(dict(req, audio=audio, ref_text="")))
    elif req.get("asr_path") and req.get("check_text"):
        language = req.get("language")
        auto = language in (None, "", "auto")
        heard, language = W._listen(req, wav, None if auto else language)
        if auto and language:
            result["language"] = language
        W._check_words(result, ref_text, language)
        if heard != ref_text:
            cer = W.char_error_rate(W._spoken(ref_text, language), W._spoken(heard, language))
            odd_heard = W.unknown_uk_words(heard) if language in ("uk", "ukrainian") else None
            odd_typed = W.unknown_uk_words(ref_text) if odd_heard is not None else None
            if cer > 0.12 and not (odd_heard is not None and len(odd_heard) > len(odd_typed)):
                result["mismatch"] = {"heard": heard, "cer": round(cer, 3)}
    return result


# The short phrase a designed voice says on its card (5–6 s), in the language of the text; it is also the card's transcript.
PHRASES = {
    "en": "Hello! This is how I sound. I can read your text calmly and clearly, from the first word to the last.",
    "ru": "Здравствуйте! Вот как звучит мой голос. Я прочитаю ваш текст спокойно и понятно, от первого слова до последнего.",
    "uk": "Добрий день! Ось як звучить мій голос. Я прочитаю ваш текст спокійно і зрозуміло, від першого слова до останнього.",
    "de": "Guten Tag! So klingt meine Stimme. Ich lese Ihren Text ruhig und deutlich vor, vom ersten bis zum letzten Wort.",
    "fr": "Bonjour ! Voici comment sonne ma voix. Je lirai votre texte calmement et clairement, du premier au dernier mot.",
    "es": "¡Hola! Así suena mi voz. Leeré su texto con calma y claridad, desde la primera palabra hasta la última.",
    "it": "Buongiorno! Ecco come suona la mia voce. Leggerò il suo testo con calma e chiarezza, dalla prima all'ultima parola.",
    "pt": "Olá! É assim que soa a minha voz. Vou ler o seu texto com calma e clareza, da primeira à última palavra.",
    "pl": "Dzień dobry! Tak brzmi mój głos. Przeczytam twój tekst spokojnie i wyraźnie, od pierwszego do ostatniego słowa.",
    "nl": "Hallo! Zo klinkt mijn stem. Ik lees uw tekst rustig en duidelijk voor, van het eerste tot het laatste woord.",
    "sv": "Hej! Så här låter min röst. Jag läser din text lugnt och tydligt, från första ordet till det sista.",
    "no": "Hei! Slik høres stemmen min ut. Jeg leser teksten din rolig og tydelig, fra første ord til det siste.",
    "da": "Hej! Sådan lyder min stemme. Jeg læser din tekst roligt og tydeligt, fra det første ord til det sidste.",
    "fi": "Hei! Tältä ääneni kuulostaa. Luen tekstisi rauhallisesti ja selkeästi, ensimmäisestä sanasta viimeiseen.",
    "el": "Γεια σας! Έτσι ακούγεται η φωνή μου. Θα διαβάσω το κείμενό σας ήρεμα και καθαρά, από την πρώτη ως την τελευταία λέξη.",
    "he": "שלום! כך נשמע הקול שלי. אקרא את הטקסט שלך ברוגע ובבהירות, מהמילה הראשונה ועד האחרונה.",
    "hi": "नमस्ते! मेरी आवाज़ ऐसी सुनाई देती है। मैं आपका पाठ शांति से और साफ़-साफ़ पढ़ूँगा, पहले शब्द से आख़िरी तक।",
    "ar": "مرحبا! هكذا يبدو صوتي. سأقرأ نصك بهدوء ووضوح، من الكلمة الأولى إلى الأخيرة.",
    "tr": "Merhaba! Sesim böyle duyuluyor. Metninizi ilk kelimeden son kelimeye kadar sakin ve anlaşılır biçimde okuyacağım.",
    "zh": "你好！这就是我的声音。我会从第一个字到最后一个字，平静而清楚地朗读您的文章。",
    "ja": "こんにちは。これが私の声です。最初の言葉から最後の言葉まで、落ち着いてはっきりと読み上げます。",
    "ko": "안녕하세요! 제 목소리는 이렇게 들립니다. 첫 단어부터 마지막 단어까지 차분하고 또렷하게 읽어 드리겠습니다.",
    "vi": "Xin chào! Giọng của tôi nghe như thế này. Tôi sẽ đọc văn bản của bạn một cách bình tĩnh và rõ ràng.",
    "th": "สวัสดี นี่คือเสียงของฉัน ฉันจะอ่านข้อความของคุณอย่างใจเย็นและชัดเจน ตั้งแต่คำแรกจนถึงคำสุดท้าย",
    "id": "Halo! Beginilah suara saya. Saya akan membacakan teks Anda dengan tenang dan jelas, dari kata pertama sampai terakhir.",
    "ms": "Helo! Beginilah bunyi suara saya. Saya akan membaca teks anda dengan tenang dan jelas, dari mula hingga akhir.",
    "sw": "Habari! Hivi ndivyo sauti yangu inavyosikika. Nitasoma maandishi yako kwa utulivu na kwa uwazi.",
    "tl": "Kumusta! Ganito ang tunog ng boses ko. Babasahin ko ang iyong teksto nang mahinahon at malinaw.",
}

CARDS = 9  # designed voices kept; older ones go
_CARD_ID = re.compile(r"d[0-9]{1,24}")


def cards(folder):
    """The designed voices of `folder`, oldest first: only whole ones (the sound and, written after it, its words)."""
    out = []
    for name in sorted(os.listdir(folder)) if folder and os.path.isdir(folder) else []:
        stem, ext = os.path.splitext(name)
        if ext != ".json" or not _CARD_ID.fullmatch(stem):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            continue
        audio = os.path.join(folder, stem + ".wav")
        if isinstance(meta, dict) and os.path.isfile(audio):
            out.append(dict(meta, id=stem, audio=audio))
    return sorted(out, key=lambda c: int(c["id"][1:]))


def _prune(folder, keep):
    old = cards(folder)
    extra = len(old) - CARDS
    for c in [c for c in old if c["id"] not in keep][:max(0, extra)]:
        for suffix in (".json", ".wav", ".npz", ".print.npy"):
            try:
                os.remove(os.path.join(folder, c["id"] + suffix))
            except OSError:
                pass


_NAMED = {"man": r"\b(man|male|boy|gentleman|guy|grandfather|grandpa|father|he|his)\b|мужчин|мужск|парень|дед|男",
          "woman": r"\b(woman|female|girl|lady|grandmother|grandma|mother|she|her)\b|женщин|женск|девуш|девоч|бабуш|女",
          "child": r"\b(child|kid|toddler|teenager|teen)\b|ребен|ребён|подрост|童|孩"}
_ROUGH = r"hoarse|raspy|rasp\b|gravel|rough|husky|whisper|breathy|croak|scratchy|smoky|хрип|шепот|шёпот|сипл|沙哑|耳语"
_ENGLISH = dict(zip(LANGUAGES, ("Arabic Burmese Chinese Danish Dutch English Finnish French German Greek Hebrew Hindi Indonesian "
                                "Italian Japanese Khmer Korean Lao Malay Norwegian Polish Portuguese Russian Spanish Swahili "
                                "Swedish Tagalog Thai Turkish Vietnamese").split()), uk="Ukrainian")
CLEAR = 0.7  # harmonicity of a clean voice (the norm of tools/narrators.py)
SPLIT = 165  # Hz: a lower pitch is heard as a man, a higher one as a woman


def named(description):
    """"man", "woman", "child" when the description says who speaks, else ""."""
    low = (description or "").lower()
    for who in ("child", "woman", "man"):
        if re.search(_NAMED[who], low):
            return who
    return ""


def rough(description):
    """A hoarse or whispered voice was asked for: it must not be smoothed or judged by how clean it sounds."""
    return bool(re.search(_ROUGH, (description or "").lower()))


def describe(description, language, gender=""):
    """What the model is told about a new voice: the user's words, plus a native speaker of the text's language, a clean
    voice and a studio. Without them the same words gave hoarse takes, foreign accents and the other sex."""
    words = instruction(description)
    if not words:
        return ""
    name = _ENGLISH.get(language or "en", "English")
    who = "" if named(words) else gender
    parts = [f"A native {name} {who or 'speaker'}", words, "" if rough(words) else "clear smooth voice",
             f"natural {name} pronunciation", "clean close-up studio recording, no background noise"]
    return ", ".join(p for p in parts if p)


def quality(wav, sr):
    """(harmonicity 0…1, pitch in Hz) of the voiced frames: a clean voice is periodic (tools/narrators.py)."""
    import numpy as np
    w, periodic, lags = int(sr * 0.04), [], []
    frames = [wav[a: a + w] * np.hanning(w) for a in range(0, len(wav) - w, w // 2)]
    loud = [20 * np.log10(np.sqrt((f ** 2).mean()) + 1e-7) for f in frames]
    lo = int(sr / 400)
    for f, db in zip(frames, loud):
        if db < max(loud) - 22:
            continue
        c = np.fft.irfft(np.abs(np.fft.rfft(f, 2 * w)) ** 2)[:w]
        r = c / (c[0] + 1e-9) / (1 - np.arange(w) / w + 1e-3)
        part = r[lo: int(sr / 70)]
        periodic.append(part.max())
        if part.max() > 0.5:  # the first lag nearly as good as the best one: not an octave below
            first = int(np.argmax(part >= 0.9 * part.max()))
            while first + 1 < len(part) and part[first + 1] > part[first]:
                first += 1
            lags.append(sr / (lo + first))
    if not periodic:
        return 0.0, 0.0
    return float(np.median(np.clip(periodic, 0, 0.999))), float(np.median(lags)) if lags else 0.0


def _write_card(folder, wav, sr, meta):
    os.makedirs(folder, exist_ok=True)
    stamp = int(time.time() * 1000)
    while os.path.exists(os.path.join(folder, f"d{stamp}.wav")):
        stamp += 1
    stem = os.path.join(folder, f"d{stamp}")
    meta = dict(meta, seconds=round(W.write_wav(stem + ".wav", wav, sr), 2))
    with open(stem + ".json.part", "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False)
    os.replace(stem + ".json.part", stem + ".json")  # the card exists from this moment: a stopped job leaves no empty one
    return dict(meta, id=f"d{stamp}", audio=stem + ".wav")


def _make_cards(req, description, language, count, seed, made_one, scale=1.0):
    """`count` new people saying the short phrase of `language`. A few more are spoken than shown: a noisy take or one of
    the wrong sex gives way to a better one. Each kept card is written and announced at once."""
    design, vox = req["design"], req.get("vox") or {}
    folder = design["dir"]
    if not instruction(description):
        raise ValueError(W.T("Describe the voice first: VoxCPM2 creates it from your words."))
    model = _engine.ensure(req.get("vox_model") if req.get("engine") != "voxcpm2" else req.get("model"), bool(req.get("low_memory")))
    sr = int(_engine.sample_rate(model))
    text = PHRASES.get(language or "en", PHRASES["en"])
    asked, harsh, turn = named(description), rough(description), len(cards(folder))
    words = " ".join(description.split())
    made, spare, tries = [], [], 3 if count == 1 else count + 2

    def keep(wav, pitch):
        gender = "" if asked == "child" or not pitch else "man" if pitch < SPLIT else "woman"
        card = _write_card(folder, wav, sr, {"description": words, "language": language if language in PHRASES else "en",
                                             "text": text, "gender": gender})
        made.append(card)
        _prune(folder, {design.get("id")} | {c["id"] for c in made})
        made_one(card)

    for t in range(tries):
        if len(made) == count:
            break
        gender = asked or ("man", "woman")[(turn + len(made)) % 2]
        W.status(W.T("Creating voice {i} of {n}…", i=len(made) + 1, n=count))
        expect(scale * len(made) / count, scale / count, text)
        kw = {"cfg": float(vox.get("cfg") or 2.0), "steps": int(vox.get("steps") or 10), "retry": True,
              "seed": seed + t * 7919, "max_len": _max_len(text)}
        wav = _engine.take(model, f"({describe(description, language, gender)}){text}", None, kw, False)
        wav = W.cns_studio.clean_edges(W.polish(wav, sr, pad=0.1), sr)
        clear, pitch = quality(wav, sr)
        right = gender == "child" or ("man" if pitch < SPLIT else "woman") == gender
        if right and (harsh or clear >= CLEAR):
            keep(wav, pitch)
        else:
            spare.append(((right, clear), len(spare), wav, pitch))
        if spare and tries - t - 1 < count - len(made):
            best = max(spare)
            spare.remove(best)
            keep(best[2], best[3])
    return made


def card_for(req, language):
    """The designed voice that speaks this request: the chosen card; without one the newest card of the same
    description; without that a new one. So Speak keeps one person, however many times it is pressed."""
    design = req["design"]
    description = " ".join((design.get("description") or "").split())
    have = cards(design.get("dir"))
    chosen = [c for c in have if c["id"] == design.get("id")]
    if design.get("id") and not chosen and design.get("strict"):
        raise ValueError(W.T("This designed voice is gone: create new voices."))
    chosen = chosen or [c for c in have if c.get("description") == description]
    if chosen:
        return chosen[-1]
    if req.get("engine") != "voxcpm2":   # OmniVoice's request: nothing has set the bar for it yet
        global _shown
        _shown = 0.0
    W.status(W.T("Creating a voice…"))
    return _make_cards(req, description, language, 1, int(time.time() * 1000) % 100000,
                       lambda c: W.emit("design", card=c["id"]), scale=0.2)[0]


def cmd_design(req):
    """{design: {dir, description, id (chosen, never pruned)}, model, language, count, vox: {cfg, steps}}: new people, one
    after another, each announced by a "design" event as soon as it can be listened to."""
    design = req.get("design") or {}
    language = req.get("language")
    count = max(1, min(3, int(req.get("count") or 3)))
    global _shown
    _shown = 0.0
    req = dict(req, engine="voxcpm2")
    made = [c["id"] for c in _make_cards(req, design.get("description") or "", language, count, int(time.time() * 1000) % 100000,
                                         lambda c: W.emit("design", card=c["id"]))]
    if req.get("out"):  # the API's answer: the ids with their sound
        answer = []
        for c in [c for c in cards(design["dir"]) if c["id"] in made]:
            with open(c["audio"], "rb") as f:
                answer.append({"id": c["id"], "text": c["text"], "language": c["language"], "seconds": c.get("seconds"),
                               "audio": base64.b64encode(f.read()).decode("ascii")})
        with open(req["out"], "w", encoding="utf-8") as f:
            json.dump({"voices": answer}, f, ensure_ascii=False)
    W.emit("progress", value=1.0)
    W.report_memory()
    return {"cards": made, "path": req.get("out")}


class _Level:
    """Raises the pieces of a live take to the loudness of the finished file, which is evened out as a whole (polish: RMS
    0.1, about -20.5 LUFS for speech; or the chosen file loudness). The level is measured on all the speech so far, never
    on the pauses; what has already gone out too quiet or too loud is made up by the pieces that follow, and the gain
    moves smoothly from piece to piece."""

    def __init__(self, loudness=None):
        self.target, self.heard, self.sent, self.gain = -20.5 if loudness is None else loudness, [], [], None

    def __call__(self, chunk, sr):
        import numpy as np
        chunk = np.asarray(chunk, dtype=np.float32)
        if not len(chunk) or not np.any(chunk):
            return chunk
        self.heard.append(chunk)
        for kept in (self.heard, self.sent):   # the last half minute says the level: a long text must not slow down
            while len(kept) > 1 and sum(map(len, kept)) - len(kept[0]) > 30 * sr:
                del kept[0]
        have = W.cns_loudness.integrated(np.concatenate(self.heard), sr)
        if not np.isfinite(have):
            return chunk
        gain = self.target - have
        if self.sent:
            out = W.cns_loudness.integrated(np.concatenate(self.sent), sr)
            if np.isfinite(out):
                gain += min(3.0, max(-3.0, self.target - out))
        gain = 10 ** (min(gain, 18.0) / 20)
        ramp = np.linspace(gain if self.gain is None else self.gain, gain, len(chunk), dtype=np.float32)
        self.gain = gain
        out = chunk * ramp
        peak = np.abs(out)
        over = peak > 0.8  # a soft knee instead of clipping
        out[over] = np.sign(out[over]) * (0.8 + 0.18 * np.tanh((peak[over] - 0.8) / 0.18))
        self.sent.append(out)
        return out


_level = None    # the live take's level
_phrase = None   # (progress before the phrase, its share, patches expected)
_shown = 0.0     # the bar never goes back: a retaken card or a voice made on the way only moves what is left


def _bar(value):
    global _shown
    _shown = max(_shown, min(0.99, value))
    W.emit("progress", value=_shown)


def expect(base, share, text):
    """The phrase that is spoken next: its part of the progress bar and how many latent patches it will likely take
    (6.25 per second of speech, about 14 letters a second)."""
    global _phrase
    end = base + share
    base = max(base, _shown)
    _phrase = (base, max(0.0, end - base), max(1.0, 6.25 * W._tlen(text) / 14))
    _bar(base)


def patched(done):
    """The engine has made `done` patches of the phrase: the bar moves, and never arrives before the phrase does."""
    if _phrase and done % 3 == 0:
        base, share, n = _phrase
        part = done / n
        part = part if part < 0.8 else 0.8 + 0.17 * (1 - 2.718 ** (-(part - 0.8) * 3))
        _bar(base + share * part)


def send_chunk(chunk, sr):
    """A piece of a take that is still being spoken, for playback: base64 16-bit PCM."""
    import numpy as np
    if _level is not None:
        chunk = _level(chunk, sr)
    pcm = (np.clip(chunk, -1, 1) * 32767).astype("<i2").tobytes()
    W.emit("chunk", sr=sr, pcm=base64.b64encode(pcm).decode("ascii"))


def cmd_synth(req):
    """The same request as worker.cmd_synth plus {"engine": "voxcpm2", "vox": {mode, instruction, mood, cfg, steps,
    retry, live}}. mode: "clone" | "ultimate" with a voice; without one the voice is designed."""
    import numpy as np
    import cns_accent
    import cns_core as core
    import cns_formant
    global _shown, _phrase
    _shown, _phrase = 0.0, None
    T, status, emit = W.T, W.status, W.emit
    text = (req.get("text") or "").strip()
    if not text:
        raise ValueError(T("The text is empty"))
    p, vox = dict(req.get("params") or {}), dict(req.get("vox") or {})
    language = req.get("language") or None
    if language in ("auto", "None"):
        language = None
    if language in ("uk", "ukrainian"):
        text = W.map_speech(text, W.prepare_uk_text if p.get("prepare_text", True) else W.fix_russian_letters)
    if p.get("normalize_text", True):
        text = W.map_speech(text, lambda t: W.numbers_to_words(t, language))
    text = W._TAG_RE.sub(" ", text).replace(W.STRESS, "")  # OmniVoice's sound tags and stress marks would be read aloud

    voice = req.get("voice") or None
    if voice:
        voice = W.cns_studio.voice(W, req, voice)
        req = dict(req, voice=voice)
    fx = W.resolve_style(p.get("style"))
    ultimate = bool(voice) and vox.get("mode") == "ultimate"
    ref_text = (voice or {}).get("ref_text", "").strip()
    if voice and not os.path.isfile(voice.get("audio") or ""):
        raise RuntimeError(T("This voice needs to be re-created: its sample or text is missing."))
    if ultimate and not ref_text:
        raise RuntimeError(T("This voice needs to be re-created: its sample or text is missing."))
    card = card_for(req, language) if not voice and req.get("design") else None
    # a designed voice is already a person: only the mood is said in words, the description made them
    # "words": an emotion the person described; it is added to what the voice already is
    asked = ", ".join(x for x in ("" if card else vox.get("instruction"), vox.get("words")) if x)
    how = "" if ultimate else instruction(asked, vox.get("mood"))
    if not voice and not how and not card:
        raise ValueError(T("Describe the voice first: VoxCPM2 creates it from your words."))

    seed = p.get("seed")
    seed = int(seed) if seed is not None and int(seed) >= 0 else int(time.time()) % 100000
    base = {"cfg": float(vox.get("cfg") or 2.0), "steps": int(vox.get("steps") or 10), "retry": bool(vox.get("retry", True))}

    low_memory = bool(req.get("low_memory"))
    improve = req.get("improve") or None
    rounds = max(1, int(improve.get("attempts", 3))) if improve else 1
    good = float(improve.get("threshold", 0.08)) if improve else 1.0
    live = bool(vox.get("live")) and not improve
    global _level
    _level = _Level(p.get("loudness"))
    speed = W._clamp(float(p.get("speed") or 1.0) * fx["speed_mul"], 0.5, 2.0)
    if cns_emotion.has(text):
        segments, gaps, lead, tail, moods = cns_emotion.plan(W.plan_speech, text, 200)
    else:
        segments, gaps, lead, tail = W.plan_speech(text, 200)
        moods = [None] * len(segments)
    if not segments:
        raise ValueError(T("The text is empty"))
    t0 = time.time()
    cast = None
    if voice and not ultimate and cns_accent.wanted(req, language):
        cast = W.cns_accent.narrator(W, req, language, W.cns_pause.strip(text), None)
    if cast and voice.get("mood"):  # the narrator reads in the mood of the recording
        how = narrated(voice["mood"])
    elif cast and vox.get("words"):
        how = instruction(vox["words"])
    # designed on the fly (the API without a designed voice): the model hears more than the user's words
    told = describe(how, language) if not voice and not card else how
    model = _engine.ensure(req.get("model"), low_memory)
    sr = int(_engine.sample_rate(model))
    if cast:  # nothing is played until it is in the person's voice
        rounds, live = 2 if improve else 1, False
    share = 0.75 if improve else 0.6 if cast else 1.0
    total = len(segments) * rounds
    candidates = [[] for _ in segments]
    first_ref = None
    who = _engine.prompt(model, cast["wav"] if cast else voice["audio"], ref_text if ultimate else None) if voice else None
    if card:
        who = _engine.prompt(model, card["audio"], None)
    # an emotion is said in words, so an exact copy (which goes on from the sample) is left for that phrase
    free = _engine.prompt(model, voice["audio"], None) if ultimate and any(moods) else None

    def said_as(i):
        if not moods[i]:
            return told
        if cast:
            return narrated(moods[i])
        return ", ".join(x for x in (instruction("" if card or ultimate else vox.get("instruction")), cns_emotion.EMOTIONS[moods[i]][0]) if x)

    mine = W.sample_print(voice) if voice and not cast and any(moods) else None
    plainly = cns_emotion._manner(W, W.load_mono(voice["audio"])) if mine is not None else None
    try:
        for i, (seg, _) in enumerate(segments):
            for k in range(rounds):
                n = i * rounds + k
                expect(share * n / total, share / total, seg)
                label = T("Phrase {i} of {n}", i=i + 1, n=len(segments))
                status(label + (T(" · take {a} of {b}", a=k + 1, b=rounds) if rounds > 1 else "") + T(": speaking…"))
                kw = dict(base, seed=seed + i * 101 + k * 7919, max_len=_max_len(seg))
                asked = gaps.get(i - 1) if i else lead
                if live and asked:  # the live take keeps the pause too
                    send_chunk(np.zeros(int(sr * asked), dtype=np.float32), sr)
                style = said_as(i)
                felt = bool(moods[i] and voice and not cast)
                reads = lambda kw, live: _engine.take(model, f"({style}){seg}" if style else seg, free if free is not None and moods[i] else who, kw, live)
                wav = reads(kw, live and not felt)
                if felt and not improve and mine is not None:
                    # with an emotion one take is the person and the next is not: of several the closest is kept
                    takes = [wav] + [reads(dict(kw, seed=kw["seed"] + 31 * n), False) for n in range(1, FELT)]
                    wav = max(takes, key=lambda x: cns_emotion.score(W, core.resample(x, sr, W.SR), mine, plainly))
                if live and felt:
                    send_chunk(wav, sr)
                candidates[i].append({"audio": W.polish(wav, sr, pad=0.0, trim=not cast), "cer": 0.0, "heard": None})
            # the designed person keeps speaking; an angry first phrase would make all of them angry, so a plain one is taken
            if not voice and not card and not first_ref and len(segments) > 1 and (not moods[i] or all(moods)):
                fd, first_ref = tempfile.mkstemp(suffix=".wav", prefix="cns-design-")
                os.close(fd)
                core.write_audio(first_ref, candidates[i][0]["audio"], sr)
                who = _engine.prompt(model, first_ref, None)
    finally:
        if first_ref:
            try:
                os.remove(first_ref)
            except OSError:
                pass

    if cast:
        def release():
            nonlocal model, who
            model = who = None
            _engine.unload()

        flat = [c for takes_of in candidates for c in takes_of]
        heard_at = [core.resample(c["audio"], sr, W.SR) for c in flat]
        for c, wav in zip(flat, cns_accent.convert(W, req, heard_at, release, language, rounds)):
            c["judged"] = wav
            c["audio"] = core.resample(wav, W.SR, sr)
    if cast and improve:
        status(T("Choosing the best take of each phrase…"))
        stt = W.ensure_stt(improve.get("asr_path"), low_memory, req.get("asr_bits") or 8)
        me = W.sample_print(voice)
        for i, (seg, _) in enumerate(segments):
            emit("progress", value=min(0.99, 0.85 + 0.14 * i / len(segments)))
            judged = [{"audio": c["judged"]} for c in candidates[i]]
            cns_accent.judge(W, req, language, seg, judged, stt, me)
            for c, j in zip(candidates[i], judged):
                c.update(score=j["score"], cer=j["cer"], heard=j["heard"])
    elif improve:
        status(T("Choosing the best take of each phrase…"))
        stt = W.ensure_stt(improve.get("asr_path"), low_memory, req.get("asr_bits") or 8)
        me = W.sample_print(voice) if voice else None
        for i, (seg, _) in enumerate(segments):
            emit("progress", value=min(0.99, share + (1 - share) * i / len(segments)))
            for c in candidates[i]:
                judged = {"audio": core.resample(c["audio"], sr, W.SR)}
                c["score"] = W.score_take(stt, judged, seg, language, me)
                c["cer"], c["heard"] = judged["cer"], judged["heard"]
    takes = [max(c, key=lambda t: t.get("score", 0.0)) for c in candidates]

    pieces, lines, at = [], [], lead or 0.1
    for i, (seg, para_end) in enumerate(segments):
        wav = _change_speed(takes[i]["audio"], sr, speed)
        if abs(fx["pitch"]) > 0.05:
            wav = cns_formant.pitch_shift(wav, sr, fx["pitch"], preserve_formants=False)
        wav = np.asarray(W.scale_melody(wav, fx["melody"], sr), dtype=np.float32)
        if not cast:  # a converted take keeps its soft edges (cns_accent.soft): the pause is shortened by them instead
            wav = W.trim_edge(wav, sr, head=bool(lead if i == 0 else i - 1 in gaps),
                              tail=bool(tail if i == len(segments) - 1 else i in gaps))
        wav = W.cns_studio.clean_edges(wav, sr)
        lines.append({"text": seg, "start": round(at, 3), "end": round(at + len(wav) / sr, 3)})
        pieces.append(wav)
        at += len(wav) / sr
        if i < len(segments) - 1:
            gap = gaps[i] if i in gaps else (0.45 if para_end else 0.18) * fx["pause_mul"]
            if cast:
                gap = max(0.0, gap - W.cns_accent.EDGES)
            pieces.append(np.zeros(int(sr * gap), dtype=np.float32))
            at += gap
    spoken = np.concatenate(pieces)
    if cast:  # converted at 24 kHz: the codec gives it its highs back
        spoken, sr = W.cns_studio.finish(W, req, core.resample(spoken, sr, W.SR), W.SR)
    else:
        spoken, sr = W.cns_studio.finish(W, req, spoken, sr)
    voiced = core.run_post_synth(W.shape_voice(spoken, fx, sr), sr, req)
    audio = np.concatenate([np.zeros(int(sr * (lead or 0.1)), dtype=np.float32), voiced,
                            np.zeros(int(sr * (tail or 0.1)), dtype=np.float32)])
    audio = W.cns_loudness.apply(audio, sr, req)
    audio = W.cns_studio.clean_edges(audio, sr)
    duration = W.write_wav(req["out"], audio, sr)
    emit("progress", value=1.0)
    W.report_memory()
    result = {"path": req["out"], "seconds": round(duration, 2), "elapsed": round(time.time() - t0, 1), "sample_rate": sr,
              "text": text, "adapted": bool(cast),
              "accent": {"method": "native" if cast else "none", "narrator": cast and cast["name"]}, "engine": "voxcpm2", "seed": seed, "lines": lines,
              "mode": "ultimate" if ultimate else "clone" if voice else "design",
              "instruction": card.get("description", "") if card else how}
    if card:
        result["designedId"] = card["id"]
    if improve:
        weight = sum(len(s) for s, _ in segments) or 1
        result["clarity"] = round(max(0.0, 1.0 - sum(t["cer"] * len(s) for t, (s, _) in zip(takes, segments)) / weight), 3)
        result["segments"] = len(segments)
        result["problems"] = [{"text": s, "heard": t["heard"], "cer": round(t["cer"], 3)}
                              for t, (s, _) in zip(takes, segments) if t["cer"] > good]
    if voice and p.get("likeness", True):
        try:
            me = W.sample_print(voice)
            if me is not None:
                result["likeness"] = round(W.likeness(W.voice_print(core.resample(audio, sr, W.SR)), me), 3)
        except Exception:
            traceback.print_exc(file=sys.stderr)
    return result


COMMANDS = {"vox_sample": cmd_vox_sample, "design": cmd_design}
