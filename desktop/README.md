# Clone'n'Speak for Windows and Linux

The same interface, voices and settings as the Mac app, on PyTorch instead of Apple MLX, with a second speech engine:
[VoxCPM2](https://github.com/OpenBMB/VoxCPM). Everything runs on this computer.

[Русская версия ↓](#русский)

## Install

You need Windows 10/11 or a recent Linux, about 6 GB for the environment and 5–10 GB for the models. An NVIDIA card with
8 GB or more is recommended; without one OmniVoice still works on the processor, slowly.

```powershell
powershell -ExecutionPolicy Bypass -File desktop\install.ps1
```

```bash
desktop/install.sh        # Linux; then: sudo apt install libportaudio2   (for the microphone)
```

The script makes a private Python environment, installs the engines and adds *Clone'n'Speak* to the menu. The models are
downloaded from the app's Setup page into the shared Hugging Face cache; ones already there are used as they are.
By hand: `python desktop/app/main.py` (`--browser` opens it in the browser, `--server` only prints the address).

Voices from a Mac: copy the `voices` folder from *Settings → Files* of the Mac app and press *Bring voices from another
computer…* on the Voices page. The format is the same, nothing is cloned again.

## Two engines

| | OmniVoice | VoxCPM2 |
|---|---|---|
| Languages | 600+ | 30, **no Ukrainian** (the app warns) |
| Clone from a sample | yes | yes |
| "Say it whispering, slowly" with a cloned voice | no, the mood comes from the sample | yes, in English or Chinese words |
| New voice from a description | a few tags (gender, age, pitch, accent) | free text; keep the one you like as a voice |
| Exact copy (continues the sample) | – | yes |
| Sound | 24 kHz | 48 kHz |
| Video memory while speaking | about 2.5 GB | 5.4–6.7 GB |
| Heard while it is still speaking | no | yes, when the model keeps up |

What came from VoxCPM2: the three modes above, live playback, its settings (closeness, steps, another try for a broken
take), LoRA training and adapters, and the idea of word timestamps. The timestamps are made with the Whisper the app
already has and work for both engines: the *subtitles* button of every take writes SRT, VTT and JSON. Its noise cleaner
and Chinese speech recognition were not taken: DeepFilterNet and Whisper do that here.

## Training (VoxCPM2 LoRA)

The Training page cuts your recordings into phrases, writes their text with Whisper and trains an adapter. Measured on an
RTX 5070 (12 GB): 7.6 GB of video memory, about 1.2 s per step, so 600 steps take around 12 minutes. *Stop* keeps the voice as it is, and
*Continue training* goes on from there.

## Not here yet

Convert, Realtime, Voice Blender (RVC), Plugins, Bridge, YouTube import and the Seed-VC narrator are still tied to macOS. Their pages
are in the sidebar with a "Mac" badge.

## How it is built

| | |
|---|---|
| `app/` | the app process: window (pywebview), local server on 127.0.0.1 with a key made at start, tasks, voices, settings |
| `engine/worker_torch.py` | imports `Sources/worker.py` and replaces what touches MLX, so text, style, scoring and accent logic stay shared |
| `engine/vox_engine.py`, `vox_train.py` | VoxCPM2 speech and LoRA training |
| `engine/subtitles.py`, `dataset.py`, `media.py` | subtitles, training sets, audio formats through soundfile and ffmpeg |
| `ui/` | the interface: plain HTML, CSS and JavaScript, no build step. Colors and Russian strings come from `Resources/` |

Data: `%LOCALAPPDATA%\CloneNSpeak` or `~/.local/share/clonenspeak` (`CNS_HOME` moves it), recordings in *Music/Clone'n'Speak*.
Tests: `python -m unittest tests.test_desktop` (no models needed).

Licenses: VoxCPM and OmniVoice are Apache-2.0 (code and weights), faster-whisper MIT, icons [Lucide](https://lucide.dev) ISC.

---

## Русский

Тот же интерфейс, голоса и настройки, что в приложении для Mac, но на PyTorch, и второй движок — VoxCPM2. Всё считается
на вашем компьютере.

**Установка.** Windows: `powershell -ExecutionPolicy Bypass -File desktop\install.ps1`. Linux: `desktop/install.sh`, для микрофона
ещё `sudo apt install libportaudio2`. Скрипт создаст отдельное окружение Python и ярлык; модели скачиваются на странице
«Подготовка». Нужно около 6 ГБ на окружение и 5–10 ГБ на модели; желательна видеокарта NVIDIA от 8 ГБ.

**Голоса с Mac.** Скопируйте папку `voices` и нажмите «Перенести голоса с другого компьютера…» на странице «Голоса».

**Какой движок выбрать.** OmniVoice — 600+ языков, в том числе украинский, и меньше видеопамяти. VoxCPM2 — когда нужно указать
манеру словами («шёпотом, медленно»), придумать голос по описанию или получить звук 48 кГц; украинского он не знает.

**Чего пока нет.** Конвертация, «Живой голос», «Микс голосов» (RVC), плагины, мост, импорт с YouTube и диктор Seed-VC работают только на Mac.
