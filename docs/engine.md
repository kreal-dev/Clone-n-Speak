# How the speech engine works, and the measurements behind it

[По-русски](engine.ru.md) · [Back to the README](../README.md)

This is the part under the interface: cloning, accent removal, pronunciation training, stress, moods. It was built and
measured on the Mac app (OmniVoice on MLX). The Windows and Linux app runs the same code for text, style, scoring, accent
removal and training (`Sources/worker.py`) with OmniVoice on PyTorch, so what follows holds there too; the memory and speed
numbers are a Mac's.

## Why it is light

| | Clone'n'Speak | OmniVoice on PyTorch |
|---|---|---|
| Python environment on disk | ~360 MB (MLX, no PyTorch) | ~1.1 GB |
| Voice model | full 16-bit, loaded straight from the download | 3.3 GB fp32 |
| RAM while speaking | ~3 GB peak, Whisper unloaded meanwhile | ~4.2 GB |
| RAM while transcribing | ~1.9 GB (Whisper 16-bit), voice model unloaded meanwhile | +4 GB on top |
| RAM when idle | ~0 — the engine is unloaded after a few idle minutes | stays loaded |
| Speed on M1 | ~real time (10 s of speech ≈ 10 s) | similar |

How: speech recognition and synthesis **take turns** in memory, so an 8 GB Mac with 2–3 GB free runs both at full
quality; text is spoken sentence by sentence, so memory doesn't grow with the text length; MLX's buffer cache is capped.
The app shows the engine's memory and the free memory live, and on Macs with less RAM you can switch to 8-bit.


## Cloning and speech in detail

- **Voice cloning from 3–10 seconds** — pick a file, drop it on the window or record from the microphone.
  - *Sample language*: detected automatically from the recording (or pick it by hand).
  - *Sample check*: loudness, noise, clipping, pauses → a 0–100 score with tips.
  - *Improve sample*: noise reduction, rumble filter, shorter pauses, level normalisation (the original is kept).
  - *Long recordings* are cut to their best ~10 seconds at a pause (the original is kept).
  - *Transcript check*: Whisper listens to the sample and warns when your transcript doesn't match it —
    the most common reason for a bad clone.
  - *Instant preview*: the new voice says a short phrase right after cloning.
- **Accent removal across languages**: record the sample in Russian, speak English (or any other pair). A cloned
  voice keeps the accent of its sample's language, so with the optional Seed-VC download the app joins your recording with
  native speech in your timbre, once per language, and speaks from that. Nothing to train or choose.
  [How it works ↓](#accent-removal)
- **Pronunciation training** (Speech page, *Train…* next to the voice): teaches a voice clean pronunciation in a
  language — a Russian voice speaking Ukrainian or English, or an English sample read with an accent — round by round,
  showing two numbers for every round: pronunciation (how native Whisper finds it) and likeness to the original sample.
  Every round can be heard and picked by ear. With the optional Seed-VC download (~2.7 GB) the voice learns from a
  native narrator converted to its own timbre, which removes even an accent in the sample's own language.
  [How it works ↓](#pronunciation-training)
- **Voice likeness** after every take: how much the result sounds like the sample, measured by an ECAPA
  speaker-verification model (speechbrain, run on MLX).
- **Voice style** on the Speech page: mood presets (calm, cheerful, energetic, serious, warm, sad, storyteller),
  intonation (flat ↔ lively), energy, pitch, tone (warm ↔ bright), speed, pauses, volume.
  For the model's own voice: gender, age, pitch, whisper and English accents. Sounds between words:
  `[laughter]`, `[sigh]`, surprise, questions.
- **600+ languages**, auto-detected while you type (Apple NaturalLanguage) or picked from the list.
- **✨ Auto-improve**: every phrase is spoken several times and the best take is kept — the one with the fewest
  recognition errors, the most native pronunciation (Whisper's likelihood of the text, which also catches a Russian
  «и» in Ukrainian), the most like the sample and, for Ukrainian, with the most words on their dictionary stress.
- **Stress marks**: select a vowel and press **Stress ´** (⌘') — `виши́вка` — to fix a misplaced stress. The mark
  steers ✨ Auto-improve: of the takes of that phrase, the one that stresses the marked syllable wins. No mark is
  sent to the model: marks in the text make Ukrainian sound Russian ([measured below](#stress)).
- **Sample checks for Ukrainian**: Whisper can't tell accented Ukrainian from Russian, so the app makes both readings;
  Whisper's likelihood of each settles clean speech by itself, and only an accented sample is shown for a choice; an
  accented sample also goes through accent removal in its own language; words of the transcript that aren't in the Ukrainian dictionary (misheard ones) are highlighted;
  Russian letters typed into Ukrainian text (`оксамыт`) are fixed.
- **Ukrainian text preparation**: years (`у 2025 р.` → *у дві тисячі двадцять п'ятому році*), numbers with units in the
  right grammatical form (`21 грн` → *двадцять одна гривня*), abbreviations, apostrophes.
- **LoRA adapters and fine-tunes** from Hugging Face are discovered automatically; the chosen one is downloaded,
  merged and quantized for your Mac. Your own adapter can be added from a folder.
- **Zero setup**: on first launch the app installs its own Python + MLX (~360 MB) and the model (1.6 GB) with
  progress in the window. No Homebrew, no terminal.
- **Shared Hugging Face cache** (`~/.cache/huggingface/hub`, the standard layout used by VoiceStudio and
  `huggingface_hub`): models already downloaded by other apps are reused, including the original `k2-fsa/OmniVoice`.
- Live memory meter: how much the engine uses and how much is still free.
- English and Russian interface, light and dark themes, ~500 KB native binary.

## Tips for a great clone

1. **A sample in the language you will synthesize is still the best start.** For another language *accent removal*
   (*Remove accent* under the voice, on by default) needs the Seed-VC download; the first phrase in a new language takes
   about half a minute longer.
   **Your own accent carries over too**: a clone copies how the sample is spoken, so Ukrainian read with a Russian
   accent stays accented. For the cleanest Ukrainian, record the sample as a native speaker would read it.
2. 5–10 seconds of natural speech from one person, in a quiet room, without music or echo. Aim for a quality score of 80+.
3. **The transcript must match the recording word for word.** Leave it empty to let Whisper fill it in, or let the app
   check it for you.
4. Noisy recording? Press **Improve sample**, then re-clone.
5. For long texts turn on **✨ Auto-improve**; rewrite phrases it reports as unclear (expand abbreviations, add commas).
6. **The mood of a clone comes from its sample**: OmniVoice has no emotion switch. Record a sample for each mood, or put a
   tag such as `[angry]` before a phrase: the app makes a sample of that emotion once (see *Emotions* below). Record the sample the way the result
   should feel, then shape it with the style sliders — they change the melody, pace, pitch and tone, not the acting.
7. Want a different accent or a narrow domain? Train a LoRA adapter on a rented NVIDIA GPU with the
   [official recipe](https://github.com/k2-fsa/OmniVoice/blob/master/docs/lora_finetuning.md) and add the folder in
   *Models → Add your own model or LoRA*. (As of now there are no public Ukrainian OmniVoice adapters; OmniVoice was
   pre-trained on ~1,850 hours of Ukrainian, so a clean Ukrainian sample already gives native pronunciation.)


## How it works

```
AppKit UI (Objective-C) ──JSON lines──▶ worker.py (Python, one long-lived process)
  OVRuntime  installs Python + MLX with uv       OmniVoice on MLX (mlx-audio), 4/8/16-bit
  OVModels   Hugging Face cache, catalog, LoRA   Whisper on MLX for transcripts & clarity checks
  OVWorker   requests, progress, idle unload     sample analysis / cleanup, Ukrainian text prep
  OVLocale   UI language, language detection, theme   voice style: melody, pitch, tone, pauses (numpy/scipy)
```

## Voice style

OmniVoice exposes speed, sampling temperature and guidance — and no emotion or intonation control (emotions come from samples). Measured on the
installed model, guidance and temperature do not move the pitch range at all, so the style sliders work on the
finished take instead:

| Control | What happens |
|---|---|
| Intonation | the pitch melody is narrowed or widened by replaying the take at a gently varying rate (no vocoder) |
| Pitch | the model speaks slower or faster and the take is resampled back: pitch and timbre shift, length stays |
| Speed | the model reads at 0.8–1.25 of its pace; beyond that, where it drops words, the rest is a phase-vocoder time stretch. No mood reaches the stretch |
| Tone | tilt EQ: low shelf against high shelf, loudness kept |
| Energy | pace, pauses, melody, presence and a light compressor together |
| Mood | a preset of the above |
| Gender, age, pitch, whisper, accent | OmniVoice voice-design tags; they only affect the model's own voice |

## Accent removal

A cloned voice keeps the accent of its sample's language: the model continues the way its prompt sounds (the OmniVoice
authors say the same). When the text is in another language (or the sample itself was found accented), *Remove accent* is
on and Seed-VC is installed, a native narrator helps. The narrators ship with the app (`Sources/narrators`: English,
German, Spanish, French, Italian, Portuguese, Polish, Dutch, Czech, Russian, Ukrainian, a man and a woman each where one
came out well; made by `tools/narrators.py`; designed voices, no living person). For any other language OmniVoice designs
one by tags, once per voice.

**OmniVoice, ordinary speech: a bridge sample.** Once per voice and language Seed-VC gives the narrator's own recording
the person's timbre, and the person's real recording is put after it. OmniVoice clones that sample and speaks every phrase
itself. The sample is kept next to the voice (`bridge-<language>`) and is made anew when the recording changes. Measured
on one Russian voice speaking English, four hard sentences, one take each (Whisper errors 0 % in both rows):

| Spoken from | Likeness | Pronunciation |
|---|---|---|
| the person's own recording | 0.68 | 47 % |
| the bridge sample | 0.61 | 59 % |

**Moods and VoxCPM2: phrase by phrase.** The narrator reads the text with the chosen engine, and Seed-VC converts
the reading to the person's voice, one pass of 25 steps, after the speech model and Whisper have been unloaded. Readings
and results keep 0.2 s beyond the last word and fade, so words are not cut off. With *Auto-improve* two takes are read and
Whisper plus the speaker model keep the better one. On the same voice this way gave a likeness of 0.45–0.58.

Without Seed-VC nothing is learned or converted: the voice's own sample speaks (a language trained with *Train…* uses
the trained sample). Seed-VC's process stays loaded between requests on Macs with more than 16 GB.

## Emotions

VoxCPM2 is told an emotion in words, `(angry)text`, beside the person's recording: its authors' own way. OmniVoice can't be told
one, it speaks the way its sample does, so it gets a sample of the emotion, kept in the voice's *moods* folder:

1. The person's own recording of that mood, when there is one of 3 seconds or more: OmniVoice asks for 3–10.
   Recordings of 2.5 s came out 0.49–0.51 like the person, samples made as in 2 came out 0.62–0.69.
2. Otherwise VoxCPM2 reads one phrase with the emotion in the person's voice, once per voice and emotion. OmniVoice then needs
   VoxCPM2 downloaded; without it the phrase is spoken plainly and the app says so.

A model reads every take anew: the same angry phrase of one voice came out 0.54 and 0.64 like the person. So several takes are
made, four for a phrase of VoxCPM2 and five for a sample, and the closest one that still has expression is kept. The sound is not
altered: moving its tone, or passing an actor's reading through Seed-VC, made the person someone else.

## The sound of a finished take

A clone copies the microphone of its sample too. The sample is never brightened: that made the person hard to recognize
(likeness 0.76 → 0.62). The finished speech is, which costs almost nothing (0.80 → 0.79): above 8.5 kHz the sound comes
from VoxCPM2's codec when that model is downloaded (the file is then 48 kHz), the tone is moved 80 % of the way to the mean
of four voices made for a film, pauses are lowered and a light compressor evens the level. *Studio sound* in Settings
switches it off. See `finish` in `Sources/cns_studio.py`.

Two more checks run by themselves: anything that sounds before, between or after phrases is silenced, and a calm phrase in
which one word leaps 8 semitones or more is said again, up to three times.

## Pronunciation training

*Train…* next to the voice on the Speech page re-samples the voice for one language, in up to three rounds. Each round
makes a new sample out of learning phrases and judges it on held-out phrases it never learned on, by two numbers:
**pronunciation** — Whisper's likelihood of the text, scaled so that −0.06 (clean native speech) is 100 % and −0.24
(a strong accent) is 0 %, times one minus twice the error rate — and **likeness**, the ECAPA cosine to the original
sample. The best round becomes `adapted-<lang>.npz`, which speech in that language starts from; every round stays to
be heard and picked by ear.

Where the learning takes come from decides what training can do:

- **its own takes** (ensure_adapted's method, in rounds) work across languages — the 1.0.2 numbers above — but can't
  remove an accent in the sample's own language: an English clone of a Russian-accented sample went from 72 % to
  59 % and 57 % in two rounds;
- **a native narrator** — the model's own voice, or another voice of the user's in that language — read through
  [Seed-VC](https://github.com/Plachtaa/seed-vc), which gives the reading the person's timbre: the voice is re-cloned on
  accent-free speech in its own voice. That is how the accent was taken out of a clone by hand before it became a
  feature. On the same English voice:

| Learns from | Pronunciation | Likeness |
|---|---|---|
| — (original sample) | 72 % | 66 % |
| its own takes, best round | 59 % | 60 % |
| native narrator: the model's own voice → Seed-VC | 87 % | 52 % |
| native narrator: a native speaker's clone → Seed-VC | 89 % | 47 % |

Seed-VC (GPL-3.0) needs PyTorch, so it is not part of the app: the Models page (or the training sheet) downloads it
into `~/Library/Application Support/Clone'n'Speak/accent` — its own Python environment with PyTorch 2.8, the Seed-VC
code at a pinned commit and its models, ~2.7 GB — and the engine runs it as a separate program, only while training.
Chatterbox's converter (MLX, no PyTorch) came out as close by the numbers but garbled a short phrase on every run.

## Stress

OmniVoice was not trained on stress marks. A paired test on a cloned voice (same seed, the combining acute moved
between two syllables of 12 words) shows it follows a mark weakly: the marked syllable comes out stressed 56 % of
the time; upper-case vowels (`вИшивка`) and `+` (`в+ишивка`) do nothing. Worse, a mark in the text pulls the
pronunciation towards Russian — the language whose texts carry stress marks. Measured on four Ukrainian sentences,
two seeds each, with Whisper as the judge (how sure it is the speech is Ukrainian, its error rate, and the
likelihood it gives the text — the closer to 0, the more native the speech sounds):

| Marks in the text | Native Ukrainian clone: P(uk) · errors · likelihood | Russian-accented clone: P(uk) / P(ru) · errors |
|---|---|---|
| none (current) | **0.79 · 1.3 % · −0.17** | 0.61 / 0.21 · 2.1 % |
| only the ten placed by hand | 0.67 · 2.9 % · −0.29 | 0.61 / 0.24 · 1.8 % |
| on every word, from the [lang-uk dictionary](https://github.com/lang-uk/ukrainian-word-stress) | 0.73 · 3.7 % · −0.38 | 0.41 / **0.43** · 4.7 % |

Dictionary marks on every word turned the accented clone's Ukrainian into something Whisper takes for Russian more
often than not — that was release 1.0.1's "stress fight", and it is why no mark reaches the model any more. A
hand-placed mark now works through auto-improve instead: each take of the phrase is judged for stress (vowel length,
loudness and pitch inside Whisper's word timestamps — right 64 % of the time on real speech), a hand-marked word
counting three times a dictionary word, and the judged stress is one of four votes next to recognition errors,
Whisper's likelihood of the text and likeness to the sample.

## Other engines tried

Fish Speech 1.5 Ukrainian (fine-tuned on 240 h of Ukrainian) was compared on the same six sentences and three voices:
likeness to the sample 0.64–0.75 against OmniVoice's 0.80–0.87, Whisper errors about the same, ~4 GB of RAM on
PyTorch and several times slower. Not worth a second engine; OmniVoice stays the only one.

| Where | What |
|---|---|
| `~/.cache/huggingface/hub` | downloaded models (configurable in *Settings → Storage*) |
| `~/Library/Application Support/Clone'n'Speak` | Python engine, optimized models, voices, logs |
| `~/Music/Clone'n'Speak` | generated WAV files |

## Moods

A cloned voice takes its feeling from its sample: sliders can bend the melody, pace and pitch of a take, but they can't
make it sound happy or sad. So a voice now keeps **one sample per mood** — neutral, calm, cheerful, energetic, serious,
warm, sad, storyteller.

- **Moods card** (Voices page): record each mood from the microphone or pick a file, listen, replace or remove it.
  Every sample is cloned into its own voice profile, and Whisper writes down what it says.
- **From a long recording…**: give it an interview, a podcast or a show up to 90 minutes. The app finds where each
  person speaks, picks this voice (the one most like its sample, or the one who speaks most), cuts it into 6–14 s
  stretches in its pauses, and suggests three stretches per mood by intonation — pitch, melody range, loudness,
  syllable rate, brightness and pauses, compared with this person's own way of speaking. You listen, keep what sounds
  right and save. It uses the voice-likeness model the app already has; nothing new is downloaded.
- **Speech page**: a mood the voice has its own sample for is spoken from that sample ("Cheerful · own sample").

The picks are made by intonation, not by an emotion detector, so the choice is yours: on eight takes of one voice, one
per mood, the right mood came first for 4 and was among the three suggestions for 5 (by chance: 1 and 3).

<p align="center">
  <img src="screenshots/mac-voices-moods-light.png" width="49%" alt="Moods card, light theme">
  <img src="screenshots/mac-voices-moods-dark.png" width="49%" alt="Moods card, dark theme">
</p>
