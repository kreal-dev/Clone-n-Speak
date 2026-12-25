<p align="center"><img src="desktop/ui/icon.png" width="104" alt=""></p>

<h1 align="center">Clone'n'Speak</h1>

<p align="center">
  <b>Clone a voice from a few seconds and speak with it — on your own computer.</b><br>
  macOS, Windows and Linux. Voice cloning, speech in 600+ languages, voice conversion, live voice, training and audio tools.
</p>

<p align="center">
  <a href="../../actions/workflows/build.yml"><img src="../../actions/workflows/build.yml/badge.svg" alt="Build"></a>
  <a href="../../releases/latest"><img src="https://img.shields.io/github/v/release/kreal-dev/Clone-n-Speak?label=release" alt="Release"></a>
  <img src="https://img.shields.io/badge/macOS-Apple%20Silicon-000000?logo=apple" alt="macOS">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Windows">
  <img src="https://img.shields.io/badge/Linux-AppImage-FCC624?logo=linux&logoColor=black" alt="Linux">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-34D399" alt="MIT"></a>
</p>

<p align="center"><a href="#русский">Русская версия ↓</a></p>

<p align="center">
  <img src="docs/screenshots/win-synth.png" width="49%" alt="Speech on Windows">
  <img src="docs/screenshots/synth-dark.png" width="49%" alt="Speech on macOS">
</p>

You record a few seconds of a voice, type text and hear it in that voice. Everything runs locally: no cloud, no account, no
subscription. The few features that use the network are marked, ask first and are switched off by Offline mode.

## Download

Get the latest version from [Releases](../../releases/latest). All three files come from the same build.

| | macOS | Windows | Linux |
|---|---|---|---|
| File | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| System | macOS 13+, Apple Silicon (M1 or newer) | Windows 10 or 11, 64-bit | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 or newer) |
| Start | drag the app to *Applications* | one file, run it | `chmod +x` the file, run it |
| Engine | Apple MLX, 8 GB of memory is enough | PyTorch: NVIDIA card with 6 GB or more, or the processor (much slower) | the same as on Windows |
| Disk | ~3 GB | 6–10 GB for the engine, 5–10 GB for the models | the same as on Windows |

The first start opens **Setup**: it installs the engine into the app's own folder (nothing else on the computer changes) and
downloads the models you choose. On Windows that took 5 minutes on a fast connection.

**First launch.** The apps are not signed with a paid certificate, so the system asks:

- *macOS:* double-click **Allow Clone'n'Speak to open** in the disk image, or run
  `xattr -dr com.apple.quarantine "/Applications/Clone'n'Speak.app"`, or *System Settings → Privacy & Security → Open Anyway*.
- *Windows:* if SmartScreen stops it, **More info → Run anyway**.
- *Linux:* if the file does not start, install FUSE (`sudo apt install libfuse2`) or run it with `--appimage-extract-and-run`.

## What it does

| Page | What it is for |
|---|---|
| **Speech** | text in a cloned voice, in the model's own voice, or in a voice you describe; mood, intonation, pace, pitch; effects; batch speech from .txt, .md and .srt; subtitles |
| **Voices** | clone from 3–10 seconds, a sample check with tips, clean-up, a sample per mood, moods found in a long recording, clean pronunciation in another language |
| **Convert** | re-voice a recording with an RVC model, or with a voice you cloned (Seed-VC), one file or a batch |
| **Realtime** | your voice changed live through the microphone, also for Zoom or Discord with a virtual audio device |
| **Models** | speech models, LoRA adapters, RVC voices: search on Hugging Face, link, import |
| **Training** | a voice from your own recordings: RVC for Convert and Realtime, a VoxCPM2 LoRA for Speech (Windows and Linux) |
| **Voice Blender** | two RVC voices mixed in a ratio you choose |
| **Audio Tools** | analyzer, effects, formant and pitch, noise removal, format conversion, sound from video and YouTube |
| **Separation** | voice without music and the reverse, stems (vocals, drums, bass, other), reverb removal |
| **Jobs** | everything that ran: progress, log, stop, run again |
| **API & Bridge** | a local API for scripts; Bridge opens it to your phone through a Cloudflare address, each device approved by you |
| **Plugins** | your own tools in Python ([example](docs/examples/plugin-gain/README.md)) |

English and Russian, light and dark, nine color palettes.

<p align="center">
  <img src="docs/screenshots/win-convert.png" width="49%" alt="Convert on Windows">
  <img src="docs/screenshots/win-realtime.png" width="49%" alt="Realtime on Windows">
</p>
<p align="center">
  <img src="docs/screenshots/win-training.png" width="49%" alt="RVC training on Windows">
  <img src="docs/screenshots/win-models.png" width="49%" alt="Models on Windows">
</p>

## New in 3.0

- **Windows and Linux.** The same pages, voices and settings as on a Mac, as one file to download. A voice folder from a Mac
  works there without cloning again (*Voices → Bring voices from another computer*), and the other way round.
- **VoxCPM2, a second speech engine** (Windows and Linux): a new voice from a description ("an elderly man, deep hoarse voice"),
  a cloned voice that follows an instruction ("whispering, slowly"), an exact copy that continues the sample, 48 kHz sound,
  playback while it is still speaking.
- **Subtitles** with the time of every word for any take: SRT, VTT, JSON (Windows and Linux).
- **Training a VoxCPM2 LoRA** on your own recordings. It fits a 12 GB card and can be continued later (Windows and Linux).

Older versions are in the [changelog](CHANGELOG.md).

### Which speech engine

| | OmniVoice | VoxCPM2 |
|---|---|---|
| Systems | macOS, Windows, Linux | Windows, Linux |
| Languages | 600+, Ukrainian among them | 30, no Ukrainian |
| Manner | sliders and a sample per mood | an instruction in words, a sample per mood |
| A voice from a description | gender, age, pitch, accent, whisper | free text |
| Sound | 24 kHz | 48 kHz |
| Video memory | about 3 GB | 5.4–6.7 GB measured |

## Differences between the systems

One version number, one interface, two programs: the Mac app is native (Objective-C, AppKit, MLX), the Windows and Linux app is
Python with a web interface in its own window. What is not the same:

| | macOS | Windows | Linux |
|---|---|---|---|
| VoxCPM2, subtitles, LoRA training | — | ✓ | ✓ |
| Convert, Realtime, RVC training, Voice Blender | 16 GB of memory | NVIDIA card recommended | NVIDIA card recommended |
| Plugins run in a sandbox | ✓ system sandbox | — they run with your rights, the app says so before the first run | ✓ with [bubblewrap](https://github.com/containers/bubblewrap) installed |
| Engines run without network and may write only to their folders | ✓ enforced by the system | the engines are told to stay offline | the engines are told to stay offline |
| Where the API key is kept | Keychain | a file in your profile | a file in your profile, readable only by you |

## Privacy

Voices, recordings, models and history stay on the computer. What goes online, and only when you use it:

| Feature | Goes to | What is sent |
|---|---|---|
| Installing the engine and the models | Hugging Face, GitHub, PyPI, pytorch.org | the names of the files |
| Edge TTS | Microsoft speech servers | the text you want to hear |
| YouTube import | YouTube | the link of the video |
| Search of RVC voices | Hugging Face | the words you type |
| Bridge | Cloudflare | requests of the devices you approved, and the results |

**Data & Privacy** in the app shows where every folder lives. **Offline mode** refuses all of the above. The local API listens on
127.0.0.1, needs a key and is off by default. Engines and weights are pinned to exact versions and checked by SHA-256. RVC models
are opened without running code from them.

**Only clone a voice with the consent of its owner**, and do not pass generated speech off as a real person's.

## Build from source

The version of all three apps is `CFBundleShortVersionString` in `Sources/Info.plist`.

```bash
./build.sh                     # macOS: Xcode Command Line Tools; builds, installs into /Applications, opens  (--test, --dmg, --zip)
bash desktop/build.sh          # Linux: uv, libportaudio2; makes dist/*.AppImage  (--test)
```

```powershell
powershell -ExecutionPolicy Bypass -File desktop\build.ps1     # Windows: uv; makes dist\*.exe  (-Test)
```

`-Test` also opens the finished app and visits every page. The Windows and Linux app without building, its layout and its tests:
[desktop/README.md](desktop/README.md). How cloning, accent removal, stress and moods work, with the measurements:
[docs/engine.md](docs/engine.md).

**Releases.** Every push to `main` tests and builds the three apps ([build.yml](.github/workflows/build.yml)) and publishes them
together as `v<version>` with that version's section of the changelog. If one of them fails, nothing is published.

## Licenses and credits

The app is MIT, see [LICENSE](LICENSE). It contains no models: they are downloaded on request and keep their authors' licenses.

- Speech: [OmniVoice](https://github.com/k2-fsa/OmniVoice) (Apache-2.0), [VoxCPM2](https://github.com/OpenBMB/VoxCPM) (Apache-2.0);
  on a Mac through [MLX](https://github.com/ml-explore/mlx) and [mlx-audio](https://github.com/Blaizzy/mlx-audio).
- Recognition: [Whisper](https://github.com/openai/whisper) (MIT), through [faster-whisper](https://github.com/SYSTRAN/faster-whisper)
  (MIT) on Windows and Linux. Voice likeness: [SpeechBrain](https://github.com/speechbrain/speechbrain) ECAPA (Apache-2.0).
- Conversion: [Applio](https://github.com/IAHispano/Applio) (MIT) for RVC; [Seed-VC](https://github.com/Plachtaa/seed-vc) (GPL-3.0),
  an optional download that runs as a separate program and is not part of the app.
- Sound: [DeepFilterNet](https://github.com/Rikorose/DeepFilterNet) (MIT or Apache-2.0),
  [audio-separator](https://github.com/nomadkaraoke/python-audio-separator) (MIT), [Demucs](https://github.com/facebookresearch/demucs) (MIT).
- [yt-dlp](https://github.com/yt-dlp/yt-dlp) (Unlicense), [edge-tts](https://github.com/rany2/edge-tts) (LGPL-3.0),
  [cloudflared](https://github.com/cloudflare/cloudflared) (Apache-2.0), [pywebview](https://github.com/r0x0r/pywebview) (BSD-3-Clause),
  [uv](https://github.com/astral-sh/uv) (MIT or Apache-2.0), icons [Lucide](https://lucide.dev) (ISC).

**Unverified weights.** The authors of **Kim_Vocal_2**, **BS-Roformer** (viperx) and the **dereverb** model (anvuew, fine-tuned from
Kim's) published no clear license for the weights. The app says so and downloads them only when you press the button. Check with
the rights holders before commercial use. **htdemucs** is under the MIT license of its repository.

---

<a id="русский"></a>

# Clone'n'Speak по-русски

**Клонируйте голос по нескольким секундам записи и озвучивайте им что угодно — на своём компьютере.** macOS, Windows и Linux.
Клонирование, озвучка на 600+ языках, конвертация голоса, живой голос, обучение и инструменты для звука.

Всё считается локально: без облака, аккаунтов и подписок. Несколько функций выходят в сеть, они помечены, спрашивают разрешения и
отключаются офлайн-режимом.

## Скачать

Последняя версия — в [Releases](../../releases/latest). Все три файла из одной сборки.

| | macOS | Windows | Linux |
|---|---|---|---|
| Файл | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| Система | macOS 13+, Apple Silicon (M1 и новее) | Windows 10 или 11, 64-бит | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 и новее) |
| Запуск | перетащить в «Программы» | один файл, просто запустить | `chmod +x` и запустить |
| Движок | Apple MLX, хватит 8 ГБ памяти | PyTorch: видеокарта NVIDIA от 6 ГБ или процессор (намного медленнее) | как на Windows |
| Диск | ~3 ГБ | 6–10 ГБ на движок, 5–10 ГБ на модели | как на Windows |

При первом запуске откроется **«Подготовка»**: приложение поставит движок в свою папку (больше на компьютере ничего не меняется) и
скачает выбранные модели. На Windows при быстром интернете движок встал за 5 минут.

**Первый запуск.** Приложения не подписаны платным сертификатом, поэтому система переспросит:

- *macOS:* дважды щёлкните **Allow Clone'n'Speak to open** в образе диска, или выполните
  `xattr -dr com.apple.quarantine "/Applications/Clone'n'Speak.app"`, или «Системные настройки» → «Конфиденциальность и
  безопасность» → «Всё равно открыть».
- *Windows:* если вмешается SmartScreen — **«Подробнее» → «Выполнить в любом случае»**.
- *Linux:* если файл не запускается, поставьте FUSE (`sudo apt install libfuse2`) или запустите с `--appimage-extract-and-run`.

## Что умеет

| Страница | Для чего |
|---|---|
| **Озвучка** | текст клонированным голосом, голосом модели или голосом по описанию; настроение, интонация, темп, высота; эффекты; пакетная озвучка .txt, .md и .srt; субтитры |
| **Голоса** | клон по 3–10 секундам, проверка образца с советами, очистка, свой образец на каждое настроение, поиск настроений в длинной записи, чистое произношение на другом языке |
| **Конвертация** | переозвучить запись моделью RVC или клонированным голосом (Seed-VC), по одной или пачкой |
| **Живой голос** | меняет голос на лету через микрофон, в том числе для Zoom и Discord через виртуальное аудиоустройство |
| **Модели** | модели озвучки, LoRA, голоса RVC: поиск на Hugging Face, ссылка, импорт |
| **Обучение** | голос по своим записям: RVC для конвертации и живого голоса, LoRA для VoxCPM2 (Windows и Linux) |
| **Микс голосов** | два голоса RVC в выбранной пропорции |
| **Аудио-инструменты** | анализатор, эффекты, форманты и высота, очистка от шума, смена формата, звук из видео и с YouTube |
| **Разделение** | голос без музыки и наоборот, дорожки (вокал, ударные, бас, остальное), удаление эха |
| **Задачи** | всё, что запускалось: ход, журнал, стоп, повтор |
| **API и мост** | локальный API для скриптов; мост открывает его телефону через адрес Cloudflare, каждое устройство разрешаете вы |
| **Плагины** | свои инструменты на Python ([пример](docs/examples/plugin-gain/README.md)) |

Русский и английский, светлая и тёмная тема, девять палитр.

## Новое в 3.0

- **Windows и Linux.** Те же страницы, голоса и настройки, что на Маке, одним файлом. Папка голосов с Мака подходит без повторного
  клонирования («Голоса» → «Перенести голоса с другого компьютера»), и наоборот.
- **VoxCPM2, второй движок озвучки** (Windows и Linux): новый голос по описанию («пожилой мужчина, низкий хриплый голос»),
  клонированный голос слушается указаний («шёпотом, медленно»), точная копия, которая продолжает образец, звук 48 кГц,
  воспроизведение ещё до конца расчёта.
- **Субтитры** со временем каждого слова к любой озвучке: SRT, VTT, JSON (Windows и Linux).
- **Обучение LoRA для VoxCPM2** на своих записях: помещается в карту с 12 ГБ, можно продолжить позже (Windows и Linux).

**Какой движок выбрать.** OmniVoice — 600+ языков, в том числе украинский, и около 3 ГБ видеопамяти. VoxCPM2 — когда нужно задать
манеру словами, придумать голос по описанию или получить 48 кГц; украинского он не знает, видеопамяти берёт 5,4–6,7 ГБ.

## Чем отличаются системы

Номер версии и интерфейс общие, программы две: для Мака нативная (Objective-C, AppKit, MLX), для Windows и Linux — на Python с
веб-интерфейсом в своём окне.

| | macOS | Windows | Linux |
|---|---|---|---|
| VoxCPM2, субтитры, обучение LoRA | — | ✓ | ✓ |
| Конвертация, живой голос, обучение RVC, микс | нужно 16 ГБ памяти | желательна карта NVIDIA | желательна карта NVIDIA |
| Плагины в песочнице | ✓ системная | — работают с вашими правами, приложение предупреждает до первого запуска | ✓ если установлен [bubblewrap](https://github.com/containers/bubblewrap) |
| Движки без сети и с записью только в свои папки | ✓ следит система | движкам указано не выходить в сеть | движкам указано не выходить в сеть |
| Где лежит ключ API | «Связка ключей» | файл в вашем профиле | файл в профиле, читаете только вы |

## Приватность

Голоса, записи, модели и история остаются на компьютере. В сеть приложение выходит только за установкой движка и моделей, для
Edge TTS (текст уходит в Microsoft), импорта с YouTube, поиска голосов на Hugging Face и для моста (Cloudflare). Офлайн-режим
запрещает всё это. Локальный API слушает только 127.0.0.1, требует ключ и по умолчанию выключен. Движки и веса закреплены за
точными версиями и проверяются по SHA-256, модели RVC открываются без запуска кода из них.

**Клонируйте голос только с согласия его владельца** и не выдавайте синтез за речь настоящего человека.

## Подробнее

[Как устроено клонирование, снятие акцента, ударения и настроения](docs/engine.ru.md) · [Версия для Windows и Linux](desktop/README.md) ·
[Журнал изменений](CHANGELOG.md) · сборка из исходников и лицензии — в английской части выше.

Код — MIT. Модели в приложение не входят и сохраняют лицензии авторов. У весов **Kim_Vocal_2**, **BS-Roformer** и модели удаления эха
лицензия не указана: приложение предупреждает об этом и скачивает их только по кнопке, перед коммерческим использованием уточните
права у авторов.
