<p align="center"><img src="desktop/ui/icon.png" width="104" alt=""></p>

<h1 align="center">Clone'n'Speak</h1>

<p align="center">
  <b>Record your voice once. Speak any language with it.</b><br>
  A voice studio for macOS, Windows and Linux that runs on your own computer.<br>
  No cloud, no account, no subscription.
</p>

<p align="center">
  <a href="../../releases/latest"><img src="https://img.shields.io/badge/macOS-Apple%20Silicon-000000?logo=apple" alt="Download for macOS"></a>
  <a href="../../releases/latest"><img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4" alt="Download for Windows"></a>
  <a href="../../releases/latest"><img src="https://img.shields.io/badge/Linux-AppImage-FCC624?logo=linux&logoColor=black" alt="Download for Linux"></a>
  <a href="../../releases/latest"><img src="https://img.shields.io/github/v/release/kreal-dev/Clone-n-Speak?label=release" alt="Release"></a>
  <a href="../../actions/workflows/build.yml"><img src="../../actions/workflows/build.yml/badge.svg" alt="Build"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-34D399" alt="MIT"></a>
</p>

<p align="center">
  <img src="docs/screenshots/mac-synth-dark.png" width="49%" alt="A voice recorded in Ukrainian speaks English, macOS, dark theme">
  <img src="docs/screenshots/mac-synth-light.png" width="49%" alt="A voice recorded in Ukrainian speaks English, macOS, light theme">
</p>

**1. Record** 3–10 seconds in the language you speak. **2. Paste** a text in any language. **3. Press *Speak*.**

When the text is in another language, a native speaker reads it and your voice is put on the reading, so the accent of the
recording is gone. Nothing to train, nothing to set up. Switch **Remove accent** off, and your voice speaks the text directly:
closer to you, with your own accent.

The pages, the voices and the settings are the same on the three systems. A voice is a folder with its name: copy it to another
computer and it works there without cloning again. Everything runs locally; the few features that use the network are marked and
are switched off by Offline mode.

<p align="center">
  <img src="docs/screenshots/win-emotions-dark.png" width="49%" alt="Emotions in the text, Windows and Linux, dark theme">
  <img src="docs/screenshots/win-emotions-light.png" width="49%" alt="Emotions in the text, Windows and Linux, light theme">
</p>

## Speech models

<!-- models:en -->
Models are downloaded inside the app. Paste a text, and the app sees its language and offers the models that speak it. By default they go to the Hugging Face cache; any other folder will do, an external disk too.

**Qwen3-TTS 1.7B** · copies a voice · Checked by us<br>
Natural reading, clones from 3 seconds. No Ukrainian. A cloned voice has no emotion switch.<br>
<sub>Size: 3.1 GB · Memory: 5 GB · License: Apache-2.0 · Runs on: Mac</sub>

<details><summary>10 languages</summary>

Chinese, English, French, German, Italian, Japanese, Korean, Portuguese, Russian, Spanish.

</details>

**OmniVoice** · copies a voice · Checked by us<br>
The closest copy of a voice in its own language, the widest choice of languages. Takes its mood from the recording. Russian stress is sometimes wrong.<br>
<sub>Size: 1.64 / 3.27 GB · Memory: 3 GB · License: not stated · Runs on: Mac, Windows and Linux</sub>

<details><summary>646 languages</summary>

Abkhazian, Afrikaans, Akan, Albanian, Amharic, Aragonese, Armenian, Assamese, Azerbaijani, Bangla, Bashkir, Basque, Belarusian, Bosnian, Breton, Bulgarian, Burmese, Catalan, Chinese, Chuvash, Cornish, Croatian, Czech, Danish, Divehi, Dutch, English, Esperanto, Estonian, Finnish, French, Fula, Galician, Ganda, Georgian, German, Greek, Guarani, Gujarati, Haitian Creole, Hausa, Hebrew, Herero, Hindi, Hungarian, Icelandic, Igbo, Indonesian, Interlingua, Inupiaq, Irish, Italian, Japanese, Javanese, Kannada, Kashmiri, Kazakh, Khmer, Kinyarwanda, Korean, Kuanyama, Kyrgyz, Lao, Latvian, Lingala, Lithuanian, Luxembourgish, Macedonian, Malay, Malayalam, Maltese, Manx, Māori, Marathi, Mongolian, Ndonga, Norwegian, Norwegian Bokmål, Norwegian Nynorsk, Nyanja, Occitan, Oromo, Ossetic, Pashto, Persian, Polish, Portuguese, Punjabi, Romanian, Romansh, Russian, Sanskrit, Sardinian, Serbian, Shona, Sindhi, Sinhala, Slovak, Slovenian, Somali, Spanish, Swahili, Swedish, Tajik, Tamil, Tatar, Telugu, Thai, Tibetan, Tigrinya, Tswana, Turkish, Turkmen, Ukrainian, Urdu, Uyghur, Uzbek, Vietnamese, Welsh, Western Frisian, Wolof, Xhosa, Yiddish, Yoruba, Zulu and 521 more.

</details>

**ZONOS3 Mini** · copies a voice · Not checked by us yet<br>
Very fast and small: speaks faster than real time and needs about 1 GB of memory. The recording needs no text. A small model: long or rare words may come out wrong.<br>
<sub>Size: 1.4 GB · Memory: 1 GB · License: Apache-2.0 · Runs on: Mac</sub>

<details><summary>43 languages</summary>

Arabic, Bangla, Bulgarian, Chinese, Czech, Danish, Dutch, English, Filipino, Finnish, French, Georgian, German, Greek, Gujarati, Hebrew, Hindi, Hungarian, Indonesian, Italian, Japanese, Kannada, Korean, Malay, Malayalam, Marathi, Norwegian, Odia, Polish, Portuguese, Punjabi, Romanian, Russian, Slovak, Spanish, Swedish, Tamil, Telugu, Thai, Turkish, Ukrainian, Urdu, Vietnamese.

</details>

**VoxCPM2** · copies a voice, voice from a description, emotions · Not checked by us yet<br>
Invents a voice from a description, 48 kHz sound. With an emotion a cloned voice becomes less like the person. Slow. Russian stress cannot be set.<br>
Emotions: In words: “angry, shouting”.<br>
<sub>Size: 3.23 / 4.96 GB · Memory: 5 GB · License: Apache-2.0 · Runs on: Mac, Windows and Linux</sub>

<details><summary>30 languages</summary>

Arabic, Burmese, Chinese, Danish, Dutch, English, Filipino, Finnish, French, German, Greek, Hebrew, Hindi, Indonesian, Italian, Japanese, Khmer, Korean, Lao, Malay, Norwegian, Polish, Portuguese, Russian, Spanish, Swahili, Swedish, Thai, Turkish, Vietnamese.

</details>
<!-- /models:en -->

## Read this in your language

<details>
<summary><b>Русский</b></summary>

<br>

**Запишите голос один раз и говорите им на любом языке. На macOS, Windows и Linux.** Без облака, аккаунтов и подписок.

Запишите 3–10 секунд на языке, на котором говорите. Вставьте текст на другом языке и нажмите «Озвучить»: приложение само видит,
что язык другой, текст читает носитель, а на чтение накладывается ваш голос. Обучать и настраивать ничего не нужно.
Выключите **«Убрать акцент»**, и ваш голос прочитает текст сам, с вашим акцентом.

### Скачать

Последняя версия лежит в [Releases](../../releases/latest).

| | macOS | Windows | Linux |
|---|---|---|---|
| Файл | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| Система | macOS 13+, Apple Silicon (M1 и новее) | Windows 10 или 11, 64-бит | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 и новее) |
| Запуск | перетащить в «Программы» | один файл, просто запустить | `chmod +x` и запустить |
| Движок | Apple MLX, хватит 8 ГБ памяти | PyTorch: видеокарта NVIDIA от 6 ГБ или процессор (намного медленнее) | как на Windows |
| Диск | ~3 ГБ и ещё 2,7 ГБ для удаления акцента | 6–10 ГБ на движок, 5–10 ГБ на модели | как на Windows |

При первом запуске откроется **«Подготовка»**: приложение поставит движок в свою папку и скачает выбранные модели.

Приложения не подписаны платным сертификатом, поэтому система один раз переспросит:

- *macOS:* дважды щёлкните **Allow Clone'n'Speak to open** в образе диска или откройте «Системные настройки» → «Конфиденциальность и безопасность» → «Всё равно открыть».
- *Windows:* если вмешается SmartScreen, нажмите **«Подробнее» → «Выполнить в любом случае»**.
- *Linux:* если файл не запускается, поставьте FUSE (`sudo apt install fuse3`) или запустите с `--appimage-extract-and-run`.

### Что умеет

- **Один голос, много языков:** акцент убирается сам; носители для 11 языков идут вместе с приложением.
- **Эмоции прямо в тексте:** поставьте перед фразой `[злость]`, `[страх]`, `[сарказм]` или `[грусть]`, а там, где нужна тишина, `[пауза 1,5]`.
- **Голос по описанию:** «усталый детектив, сухая ирония». Приложение придумает трёх человек: послушайте, выберите одного, и он прочитает любой текст.
- **Голоса:** шум и гул убираются из образца сами, на каждое настроение свой образец, а голос хранится папкой с его именем, которую можно скопировать на другой компьютер.
- **Конвертация и живой голос:** переозвучить запись или менять голос на лету через микрофон, в том числе для Zoom и Discord.
- **Обучение:** свой голос RVC или LoRA для VoxCPM2. Для тех, кому нужно больше: клонирование работает и без него.
- **Инструменты, разделение, плагины:** чистка от шума и эха, голос без музыки, звук из видео и с YouTube, нарезка по паузам, звук для Reels.
- **Для скриптов:** локальный API, который понимают клиенты OpenAI, команда `cns` для терминала, пакетная озвучка, субтитры с временем каждого слова.

Интерфейс на русском и английском.

### Два движка озвучки

- **OmniVoice:** 600+ языков, в том числе украинский; повторяет голос и манеру образца; 24 кГц; около 3 ГБ памяти.
- **VoxCPM2:** 30 языков, без украинского; слушается указаний на английском или китайском (“whispering, slowly”), придумывает голоса по описанию; 48 кГц. На Mac с 8 или 16 ГБ начните с 8-битной модели.

Удаление акцента требует времени: короткая фраза на Mac с 16 ГБ занимает около полуминуты. На языке записи это секунды.

### Модели речи

<!-- models:ru -->
Модели скачиваются в самой программе. Вставьте текст: программа увидит его язык и предложит модели, которые на нём говорят. По умолчанию они лежат в кэше Hugging Face; можно выбрать любую папку, и на внешнем диске тоже.

**Qwen3-TTS 1.7B** · копирует голос · Проверено нами<br>
Естественное чтение, клонирует по 3 секундам. Нет украинского. У клонированного голоса нет переключателя эмоций.<br>
<sub>Размер: 3,1 ГБ · Память: 5 ГБ · Лицензия: Apache-2.0 · Работает на: Mac</sub>

<details><summary>10 языков</summary>

английский, испанский, итальянский, китайский, корейский, немецкий, португальский, русский, французский, японский.

</details>

**OmniVoice** · копирует голос · Проверено нами<br>
Самая точная копия голоса на его родном языке и самый большой выбор языков. Настроение берёт из записи. Ударения в русском иногда неверны.<br>
<sub>Размер: 1,64 / 3,27 ГБ · Память: 3 ГБ · Лицензия: не указана · Работает на: Mac, Windows и Linux</sub>

<details><summary>646 языков</summary>

абхазский, азербайджанский, акан, албанский, амхарский, английский, арагонский, армянский, ассамский, африкаанс, баскский, башкирский, белорусский, бенгальский, бирманский, болгарский, боснийский, бретонский, валлийский, венгерский, волоф, вьетнамский, гаитянский, галисийский, ганда, гереро, греческий, грузинский, гуарани, гуджарати, датский, западнофризский, зулу, иврит, игбо, идиш, индонезийский, интерлингва, инупиак, ирландский, исландский, испанский, итальянский, йоруба, казахский, каннада, каталанский, кашмири, киньяруанда, киргизский, китайский, корейский, корнский, коса, кунама, кхмерский, лаосский, латышский, лингала, литовский, люксембургский, македонский, малайский, малаялам, мальдивский, мальтийский, маори, маратхи, монгольский, мэнский, ндонга, немецкий, нидерландский, норвежский, норвежский букмол, ньянджа, нюнорск, окситанский, оромо, осетинский, панджаби, персидский, польский, португальский, пушту, романшский, румынский, русский, санскрит, сардинский, сербский, сингальский, синдхи, словацкий, словенский, сомали, суахили, таджикский, тайский, тамильский, татарский, телугу, тибетский, тигринья, тсвана, турецкий, туркменский, узбекский, уйгурский, украинский, урду, финский, французский, фулах, хауса, хинди, хорватский, чешский, чувашский, шведский, шона, эсперанто, эстонский, яванский, японский и ещё 521.

</details>

**ZONOS3 Mini** · копирует голос · Ещё не проверено нами<br>
Очень быстрая и маленькая: говорит быстрее реального времени, нужно около 1 ГБ памяти. Текст записи не нужен. Маленькая модель: длинные и редкие слова могут получиться неверно.<br>
<sub>Размер: 1,4 ГБ · Память: 1 ГБ · Лицензия: Apache-2.0 · Работает на: Mac</sub>

<details><summary>43 языка</summary>

английский, арабский, бенгальский, болгарский, венгерский, вьетнамский, греческий, грузинский, гуджарати, датский, иврит, индонезийский, испанский, итальянский, каннада, китайский, корейский, малайский, малаялам, маратхи, немецкий, нидерландский, норвежский, ория, панджаби, польский, португальский, румынский, русский, словацкий, тайский, тамильский, телугу, турецкий, украинский, урду, филиппинский, финский, французский, хинди, чешский, шведский, японский.

</details>

**VoxCPM2** · копирует голос, голос по описанию, эмоции · Ещё не проверено нами<br>
Придумывает голос по описанию, звук 48 кГц. С эмоцией клонированный голос меньше похож на человека. Медленная. Ударение в русском задать нельзя.<br>
Эмоции: Словами: «злится, кричит».<br>
<sub>Размер: 3,23 / 4,96 ГБ · Память: 5 ГБ · Лицензия: Apache-2.0 · Работает на: Mac, Windows и Linux</sub>

<details><summary>30 языков</summary>

английский, арабский, бирманский, вьетнамский, греческий, датский, иврит, индонезийский, испанский, итальянский, китайский, корейский, кхмерский, лаосский, малайский, немецкий, нидерландский, норвежский, польский, португальский, русский, суахили, тайский, турецкий, филиппинский, финский, французский, хинди, шведский, японский.

</details>
<!-- /models:ru -->

### Приватность

Голоса, записи, модели и история остаются на компьютере. В сеть приложение выходит только за установкой движка и моделей, для
Edge TTS (текст уходит в Microsoft), импорта с YouTube, статьи по ссылке, поиска голосов на Hugging Face и для моста (Cloudflare).
Офлайн-режим запрещает всё это. Локальный API слушает только 127.0.0.1, требует ключ и по умолчанию выключен.

**Клонируйте голос только с согласия его владельца** и не выдавайте синтез за речь настоящего человека.

Код под лицензией MIT. Модели скачиваются по запросу и сохраняют лицензии авторов; подробности, сборка из исходников и отличия
систем описаны в английской части. Как устроены клонирование, снятие акцента, ударения и эмоции: [docs/engine.ru.md](docs/engine.ru.md).

</details>

<details>
<summary><b>Українська</b></summary>

<br>

**Запишіть голос один раз і говоріть ним будь-якою мовою. На macOS, Windows і Linux.** Без хмари, облікового запису й підписки.

Запишіть 3–10 секунд мовою, якою ви розмовляєте. Вставте текст іншою мовою й натисніть *Speak* («Озвучити»): програма сама чує,
що мова інша, текст читає носій мови, а на це читання накладається ваш голос. Нічого не треба ні навчати, ні налаштовувати.
Вимкніть **Remove accent** («Прибрати акцент»), і ваш голос прочитає текст сам, з вашим власним акцентом.

### Завантаження

Найновіша версія доступна в [Releases](../../releases/latest).

| | macOS | Windows | Linux |
|---|---|---|---|
| Файл | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| Система | macOS 13+, Apple Silicon (M1 або новіший) | Windows 10 або 11, 64-бітна | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 або новіші) |
| Запуск | перетягніть у *Програми* | один файл, просто запустіть | `chmod +x`, потім запустіть |
| Рушій | Apple MLX, достатньо 8 ГБ пам’яті | PyTorch: відеокарта NVIDIA з 6 ГБ або більше чи процесор (значно повільніше) | так само, як у Windows |
| Диск | ~3 ГБ і ще 2,7 ГБ для прибирання акценту | 6–10 ГБ для рушія, 5–10 ГБ для моделей | так само, як у Windows |

Під час першого запуску відкривається **Setup** («Підготовка»): програма встановлює рушій у власну теку й завантажує вибрані вами моделі.

Програми не підписані платним сертифікатом, тому система один раз перепитає:

- *macOS:* двічі клацніть **Allow Clone'n'Speak to open** («Дозволити відкрити Clone'n'Speak») в образі диска або відкрийте *Системні параметри → Приватність і безпека → Все одно відкрити*.
- *Windows:* якщо запуск блокує SmartScreen, натисніть **Докладніше → Усе одно запустити**.
- *Linux:* якщо файл не запускається, установіть FUSE (`sudo apt install fuse3`) або запустіть його з параметром `--appimage-extract-and-run`.

### Що вміє програма

- **Один голос, багато мов:** акцент прибирається сам; носії для 11 мов постачаються разом із програмою.
- **Емоції просто в тексті:** напишіть перед фразою `[angry]`, `[scared]`, `[sarcastic]` або `[sad]`, а там, де потрібна тиша, `[pause 1.5]`.
- **Голоси за описом:** «втомлений детектив, суха іронія». Програма створює трьох людей: послухайте, виберіть одну, і саме ця людина прочитає будь-який текст.
- **Голоси:** шум і гул самі прибираються зі зразка, на кожен настрій є окремий зразок, а голос зберігається як тека з його назвою, яку можна скопіювати на інший комп’ютер.
- **Конвертація й живий голос:** переозвучте запис або змінюйте свій голос наживо через мікрофон, зокрема для Zoom і Discord.
- **Навчання:** власний голос RVC або LoRA для VoxCPM2. Для тих, кому треба більше: клонування працює й без цього.
- **Аудіоінструменти, розділення, плагіни:** прибирання шуму й луни, голос без музики, звук із відео та YouTube, нарізання за паузами, звук для Reels.
- **Для скриптів:** локальний API, який розуміють клієнти OpenAI, команда `cns` для термінала, пакетне озвучення, субтитри з часом кожного слова.

Інтерфейс доступний англійською та російською.

### Два рушії синтезу мовлення

- **OmniVoice:** понад 600 мов, серед них українська; копіює голос і манеру зразка; 24 кГц; близько 3 ГБ пам’яті.
- **VoxCPM2:** 30 мов, української серед них немає; виконує вказівки англійською або китайською (“whispering, slowly”), вигадує голоси за описом; 48 кГц. На Mac із 8 або 16 ГБ почніть із 8-бітної моделі.

Прибирання акценту потребує часу: коротка фраза на Mac із 16 ГБ займає близько пів хвилини. Мовою запису це секунди.

### Приватність

Голоси, записи, моделі та історія залишаються на комп’ютері. Програма виходить в інтернет лише для встановлення рушія й моделей, для
Edge TTS (текст надсилається до Microsoft), імпорту з YouTube, статті за посиланням, пошуку голосів на Hugging Face та Bridge (Cloudflare). Офлайн-режим
забороняє все це. Локальний API слухає лише на 127.0.0.1, потребує ключа й за замовчуванням вимкнений.

**Клонуйте голос лише за згодою його власника** і не видавайте згенероване мовлення за мовлення реальної людини.

Код поширюється за ліцензією MIT. Моделі завантажуються на запит і зберігають ліцензії своїх авторів; подробиці, збирання з вихідного коду та
відмінності між системами описані в англійській частині.

</details>

<details>
<summary><b>Deutsch</b></summary>

<br>

**Nimm deine Stimme einmal auf und sprich damit jede Sprache. Unter macOS, Windows und Linux.** Keine Cloud, kein Konto, kein Abo.

Nimm 3–10 Sekunden in der Sprache auf, die du sprichst. Füge einen Text in einer anderen Sprache ein und drücke *Speak* (Sprechen): Die App hört, dass
die Sprache eine andere ist, ein Muttersprachler liest den Text, und deine Stimme wird auf diese Lesung gelegt. Du musst nichts trainieren und nichts einrichten.
Schalte **Remove accent** (Akzent entfernen) aus, und deine Stimme spricht den Text direkt, mit deinem eigenen Akzent.

### Download

Die neueste Version findest du unter [Releases](../../releases/latest).

| | macOS | Windows | Linux |
|---|---|---|---|
| Datei | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| System | macOS 13+, Apple Silicon (M1 oder neuer) | Windows 10 oder 11, 64-Bit | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 oder neuer) |
| Start | nach *Programme* ziehen | eine einzige Datei, einfach ausführen | `chmod +x`, dann starten |
| Engine | Apple MLX, 8 GB Arbeitsspeicher genügen | PyTorch: NVIDIA-Karte mit 6 GB oder mehr, oder der Prozessor (viel langsamer) | wie unter Windows |
| Speicherplatz | ~3 GB, dazu 2,7 GB für die Akzententfernung | 6–10 GB für die Engine, 5–10 GB für die Modelle | wie unter Windows |

Beim ersten Start öffnet sich **Setup** (Einrichtung): Die App installiert die Engine in ihren eigenen Ordner und lädt die Modelle herunter, die du auswählst.

Die Apps sind nicht mit einem kostenpflichtigen Zertifikat signiert, deshalb fragt das System einmal nach:

- *macOS:* im Disk-Image auf **Allow Clone'n'Speak to open** (Clone'n'Speak das Öffnen erlauben) doppelklicken, oder *Systemeinstellungen → Datenschutz & Sicherheit → Dennoch öffnen*.
- *Windows:* Falls SmartScreen die App blockiert, **Weitere Informationen → Trotzdem ausführen**.
- *Linux:* Falls die Datei nicht startet, installiere FUSE (`sudo apt install fuse3`) oder starte sie mit `--appimage-extract-and-run`.

### Was die App kann

- **Eine Stimme, viele Sprachen:** Der Akzent wird von selbst entfernt; Muttersprachler-Stimmen für 11 Sprachen sind in der App enthalten.
- **Emotionen im Text:** Schreib `[angry]`, `[scared]`, `[sarcastic]` oder `[sad]` vor einen Satz, und `[pause 1.5]` dorthin, wo du Stille brauchst.
- **Stimmen aus einer Beschreibung:** „ein müder Detektiv, trocken-ironischer Ton“. Die App erzeugt drei Personen; hör sie dir an, wähle eine aus, und genau diese Person liest jeden Text.
- **Stimmen:** Rauschen und Brummen werden von selbst aus der Aufnahme entfernt, für jede Stimmung gibt es eine eigene Aufnahme, und eine Stimme ist ein Ordner mit ihrem Namen, den du auf einen anderen Computer kopieren kannst.
- **Konvertieren und Echtzeit:** eine Aufnahme neu vertonen oder deine Stimme live über das Mikrofon verändern, auch für Zoom und Discord.
- **Training:** deine eigene RVC-Stimme oder eine VoxCPM2-LoRA. Für alle, die mehr wollen; das Klonen funktioniert auch ohne.
- **Audio-Werkzeuge, Trennung, Plugins:** Rauschen und Echo entfernen, Stimme ohne Musik, Ton aus Videos und YouTube, Schnitt an den Pausen, Ton für Reels.
- **Für Skripte:** eine lokale API, die OpenAI-Clients verstehen, der Befehl `cns` für das Terminal, Stapelverarbeitung von Sprache, Untertitel mit der Zeit jedes Wortes.

Die Oberfläche gibt es auf Englisch und Russisch.

### Zwei Sprach-Engines

- **OmniVoice:** über 600 Sprachen, darunter Ukrainisch; übernimmt Stimme und Sprechweise der Aufnahme; 24 kHz; etwa 3 GB Arbeitsspeicher.
- **VoxCPM2:** 30 Sprachen, kein Ukrainisch; folgt Anweisungen auf Englisch oder Chinesisch (“whispering, slowly”), erfindet Stimmen aus einer Beschreibung; 48 kHz. Auf einem Mac mit 8 oder 16 GB beginne mit dem 8-Bit-Modell.

Die Akzententfernung braucht Zeit: Ein kurzer Satz dauert auf einem Mac mit 16 GB etwa eine halbe Minute. In der Sprache der Aufnahme sind es Sekunden.

### Datenschutz

Stimmen, Aufnahmen, Modelle und Verlauf bleiben auf dem Computer. Die App geht nur online, um die Engine und die Modelle zu installieren, sowie für
Edge TTS (der Text geht an Microsoft), den Import von YouTube, einen Artikel aus einem Link, die Stimmensuche auf Hugging Face und Bridge (Cloudflare). Der Offline-Modus
unterbindet all das. Die lokale API lauscht nur auf 127.0.0.1, verlangt einen Schlüssel und ist standardmäßig ausgeschaltet.

**Klone eine Stimme nur mit dem Einverständnis der Person, der sie gehört**, und gib erzeugte Sprache nicht als die eines echten Menschen aus.

Der Code steht unter der MIT-Lizenz. Die Modelle werden auf Wunsch heruntergeladen und behalten die Lizenzen ihrer Urheber; die
Details, das Bauen aus dem Quellcode und die Unterschiede zwischen den Systemen findest du im englischen Teil.

</details>

<details>
<summary><b>Español</b></summary>

<br>

**Graba tu voz una vez y habla con ella en cualquier idioma. En macOS, Windows y Linux.** Sin nube, sin cuenta, sin suscripción.

Graba de 3 a 10 segundos en el idioma que hablas. Pega un texto en otro idioma y pulsa *Speak* (decir): la app detecta que el idioma
es distinto, un hablante nativo lee el texto y tu voz se aplica sobre esa lectura. No hay nada que entrenar ni que configurar.
Si desactivas **Remove accent** (quitar el acento), tu voz dice el texto directamente, con tu propio acento.

### Descarga

La última versión está en [Releases](../../releases/latest).

| | macOS | Windows | Linux |
|---|---|---|---|
| Archivo | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| Sistema | macOS 13+, Apple Silicon (M1 o posterior) | Windows 10 u 11, 64 bits | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 o posterior) |
| Inicio | arrastra la app a *Aplicaciones* | un solo archivo, ejecútalo | aplica `chmod +x` al archivo y ejecútalo |
| Motor | Apple MLX, bastan 8 GB de memoria | PyTorch: tarjeta NVIDIA con 6 GB o más, o el procesador (mucho más lento) | igual que en Windows |
| Disco | ~3 GB, y 2,7 GB para quitar el acento | 6–10 GB para el motor, 5–10 GB para los modelos | igual que en Windows |

En el primer arranque se abre **Setup** (configuración inicial): la app instala el motor en su propia carpeta y descarga los modelos que elijas.

Las apps no están firmadas con un certificado de pago, así que el sistema pregunta una vez:

- *macOS:* haz doble clic en **Allow Clone'n'Speak to open** (permitir que se abra Clone'n'Speak) dentro de la imagen de disco, o ve a *Ajustes del Sistema → Privacidad y seguridad → Abrir igualmente*.
- *Windows:* si SmartScreen la bloquea, **Más información → Ejecutar de todas formas**.
- *Linux:* si el archivo no arranca, instala FUSE (`sudo apt install fuse3`) o ejecútalo con `--appimage-extract-and-run`.

### Qué hace

- **Una voz, muchos idiomas:** el acento se quita solo; la app incluye lectores nativos para 11 idiomas.
- **Emociones en el texto:** escribe `[angry]`, `[scared]`, `[sarcastic]` o `[sad]` antes de una frase, y `[pause 1.5]` donde necesites silencio.
- **Voces a partir de una descripción:** “a tired detective, dry ironic tone” (un detective cansado, tono seco e irónico). La app crea tres personas; escúchalas, elige una, y esa misma persona lee cualquier texto.
- **Voces:** el ruido y el zumbido de la muestra se limpian solos, hay una muestra para cada estado de ánimo, y una voz es una carpeta con su nombre que puedes copiar a otro ordenador.
- **Convert y Realtime** (conversión y tiempo real): pon otra voz a una grabación, o cambia la tuya en directo a través del micrófono, también para Zoom y Discord.
- **Training** (entrenamiento): tu propia voz RVC o un LoRA de VoxCPM2. Para quien quiera más; la clonación funciona sin ello.
- **Audio Tools, Separation, plugins** (herramientas de audio, separación, complementos): eliminación de ruido y eco, voz sin música, sonido de vídeos y de YouTube, corte por las pausas, sonido para Reels.
- **Para scripts:** una API local que entienden los clientes de OpenAI, el comando `cns` para la terminal, generación de voz por lotes y subtítulos con el tiempo de cada palabra.

La interfaz está en inglés y en ruso.

### Dos motores de voz

- **OmniVoice:** más de 600 idiomas, entre ellos el ucraniano; copia la voz y la manera de hablar de la muestra; 24 kHz; unos 3 GB de memoria.
- **VoxCPM2:** 30 idiomas, sin ucraniano; sigue instrucciones en inglés o chino (“whispering, slowly”), inventa voces a partir de una descripción; 48 kHz. En un Mac con 8 o 16 GB, empieza con el modelo de 8 bits.

Quitar el acento lleva tiempo: una frase corta necesita cerca de medio minuto en un Mac con 16 GB. En el idioma de la grabación tarda unos segundos.

### Privacidad

Las voces, las grabaciones, los modelos y el historial se quedan en el ordenador. La app solo se conecta a internet para instalar el motor y los modelos, y
para Edge TTS (el texto se envía a Microsoft), la importación desde YouTube, un artículo a partir de un enlace, la búsqueda de voces en Hugging Face y Bridge (Cloudflare). Offline mode
(el modo sin conexión) prohíbe todo esto. La API local solo escucha en 127.0.0.1, necesita una clave y está desactivada de forma predeterminada.

**Clona una voz solo con el consentimiento de su dueño**, y no hagas pasar el habla generada por la de una persona real.

El código es MIT. Los modelos se descargan cuando los pides y conservan las licencias de sus autores; los detalles, la compilación desde el código fuente y las
diferencias entre los sistemas están en la parte en inglés.

</details>

<details>
<summary><b>Français</b></summary>

<br>

**Enregistrez votre voix une fois et parlez avec elle n’importe quelle langue. Sur macOS, Windows et Linux.** Pas de cloud, pas de compte, pas d’abonnement.

Enregistrez 3 à 10 secondes dans la langue que vous parlez. Collez un texte dans une autre langue et appuyez sur *Speak* (dire) :
l’application entend que la langue est différente, un locuteur natif lit le texte, et votre voix est appliquée sur cette lecture. Il n’y a rien à entraîner ni à régler.
Désactivez **Remove accent** (supprimer l’accent), et votre voix dit le texte directement, avec votre propre accent.

### Téléchargement

La dernière version se trouve dans les [Releases](../../releases/latest).

| | macOS | Windows | Linux |
|---|---|---|---|
| Fichier | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| Système | macOS 13+, Apple Silicon (M1 ou plus récent) | Windows 10 ou 11, 64 bits | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 ou plus récent) |
| Lancement | glissez l’application dans *Applications* | un seul fichier, à exécuter | `chmod +x`, puis lancez-le |
| Moteur | Apple MLX, 8 Go de mémoire suffisent | PyTorch : carte NVIDIA de 6 Go ou plus, ou le processeur (bien plus lent) | comme sous Windows |
| Disque | ~3 Go, plus 2,7 Go pour la suppression de l’accent | 6–10 Go pour le moteur, 5–10 Go pour les modèles | comme sous Windows |

Au premier démarrage, **Setup** (configuration initiale) s’ouvre : l’application installe le moteur dans son propre dossier et télécharge les modèles que vous choisissez.

Les applications ne sont pas signées avec un certificat payant, le système demande donc une confirmation, une seule fois :

- *macOS :* double-cliquez sur **Allow Clone'n'Speak to open** (autoriser l’ouverture de Clone'n'Speak) dans l’image disque, ou allez dans *Réglages Système → Confidentialité et sécurité → Ouvrir quand même*.
- *Windows :* si SmartScreen bloque l’application, **Informations complémentaires → Exécuter quand même**.
- *Linux :* si le fichier ne démarre pas, installez FUSE (`sudo apt install fuse3`) ou lancez-le avec `--appimage-extract-and-run`.

### Ce que fait l’application

- **Une voix, plusieurs langues :** l’accent est supprimé automatiquement ; des lecteurs natifs pour 11 langues sont fournis avec l’application.
- **Des émotions dans le texte :** écrivez `[angry]`, `[scared]`, `[sarcastic]` ou `[sad]` avant une phrase, et `[pause 1.5]` là où il vous faut un silence.
- **Des voix à partir d’une description :** « a tired detective, dry ironic tone » (un détective fatigué, ton sec et ironique). L’application crée trois personnes ; écoutez-les, choisissez-en une, et cette même personne lit n’importe quel texte.
- **Voix :** le bruit et le bourdonnement de l’échantillon sont nettoyés automatiquement, un échantillon pour chaque humeur, et une voix est un dossier à son nom que vous copiez sur un autre ordinateur.
- **Convert et Realtime** (conversion et temps réel) : donnez une autre voix à un enregistrement, ou changez la vôtre en direct via le micro, y compris pour Zoom et Discord.
- **Training** (entraînement) : votre propre voix RVC ou un LoRA VoxCPM2. Pour ceux qui veulent aller plus loin ; le clonage fonctionne sans cela.
- **Audio Tools, Separation, plugins** (outils audio, séparation, extensions) : suppression du bruit et de l’écho, voix sans la musique, son extrait de vidéos et de YouTube, découpe sur les pauses, son pour les Reels.
- **Pour les scripts :** une API locale que les clients OpenAI comprennent, la commande `cns` pour le terminal, la synthèse par lots, des sous-titres avec le minutage de chaque mot.

L’interface est en anglais et en russe.

### Deux moteurs vocaux

- **OmniVoice :** plus de 600 langues, dont l’ukrainien ; copie la voix et la manière de parler de l’échantillon ; 24 kHz ; environ 3 Go de mémoire.
- **VoxCPM2 :** 30 langues, sans l’ukrainien ; suit des consignes en anglais ou en chinois (« whispering, slowly »), invente des voix à partir d’une description ; 48 kHz. Sur un Mac de 8 ou 16 Go, commencez par le modèle 8 bits.

La suppression de l’accent prend du temps : une phrase courte demande environ une demi-minute sur un Mac de 16 Go. Dans la langue de l’enregistrement, il faut quelques secondes.

### Confidentialité

Les voix, les enregistrements, les modèles et l’historique restent sur l’ordinateur. L’application ne se connecte que pour installer
le moteur et les modèles, et pour Edge TTS (le texte est envoyé à Microsoft), l’importation depuis YouTube, un article à partir d’un lien, la recherche de voix sur
Hugging Face et Bridge (Cloudflare). Offline mode (le mode hors ligne) interdit tout cela. L’API locale n’écoute que sur 127.0.0.1, exige une clé et est
désactivée par défaut.

**Ne clonez une voix qu’avec le consentement de la personne à qui elle appartient**, et ne faites pas passer une parole générée pour celle d’une personne réelle.

Le code est sous licence MIT. Les modèles sont téléchargés à la demande et conservent les licences de leurs auteurs ; les détails, la
compilation à partir des sources et les différences entre les systèmes se trouvent dans la partie en anglais.

</details>

<details>
<summary><b>Italiano</b></summary>

<br>

**Registra la tua voce una volta e parla con quella in qualsiasi lingua. Su macOS, Windows e Linux.** Niente cloud, niente account, niente abbonamento.

Registra 3–10 secondi nella lingua che parli. Incolla un testo in un’altra lingua e premi *Speak* (pronuncia): l’app sente che la lingua
è diversa, un madrelingua legge il testo e la tua voce viene applicata a quella lettura. Non c’è niente da addestrare né da configurare.
Disattiva **Remove accent** (rimuovi l’accento) e la tua voce pronuncia il testo direttamente, con il tuo accento.

### Download

L’ultima versione è in [Releases](../../releases/latest).

| | macOS | Windows | Linux |
|---|---|---|---|
| File | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| Sistema | macOS 13+, Apple Silicon (M1 o successivo) | Windows 10 o 11, 64 bit | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 o successivi) |
| Avvio | trascina l’app in *Applicazioni* | un solo file, eseguilo | `chmod +x`, poi avvialo |
| Motore | Apple MLX, bastano 8 GB di memoria | PyTorch: scheda NVIDIA con 6 GB o più, oppure il processore (molto più lento) | come su Windows |
| Disco | ~3 GB, e 2,7 GB per la rimozione dell’accento | 6–10 GB per il motore, 5–10 GB per i modelli | come su Windows |

Al primo avvio si apre **Setup** (configurazione iniziale): l’app installa il motore nella propria cartella e scarica i modelli che scegli.

Le app non sono firmate con un certificato a pagamento, quindi il sistema chiede conferma una volta:

- *macOS:* fai doppio clic su **Allow Clone'n'Speak to open** (consenti l’apertura di Clone'n'Speak) nell’immagine disco, oppure *Impostazioni di Sistema → Privacy e sicurezza → Apri comunque*.
- *Windows:* se SmartScreen la blocca, **Ulteriori informazioni → Esegui comunque**.
- *Linux:* se il file non si avvia, installa FUSE (`sudo apt install fuse3`) oppure eseguilo con `--appimage-extract-and-run`.

### Cosa fa

- **Una voce, tante lingue:** l’accento viene rimosso da solo; con l’app arrivano lettori madrelingua per 11 lingue.
- **Emozioni nel testo:** scrivi `[angry]`, `[scared]`, `[sarcastic]` o `[sad]` prima di una frase, e `[pause 1.5]` dove ti serve silenzio.
- **Voci da una descrizione:** «a tired detective, dry ironic tone» (un detective stanco, tono asciutto e ironico). L’app crea tre persone; ascoltale, scegline una, e quella stessa persona legge qualsiasi testo.
- **Voci:** rumore e ronzio vengono tolti dal campione automaticamente, un campione per ogni umore, e una voce è una cartella con il suo nome che copi su un altro computer.
- **Convert e Realtime** (conversione e tempo reale): dai un’altra voce a una registrazione, o cambia la tua in diretta attraverso il microfono, anche per Zoom e Discord.
- **Training** (addestramento): una tua voce RVC o un LoRA VoxCPM2. Per chi vuole di più; la clonazione funziona anche senza.
- **Audio Tools, Separation, plugin** (strumenti audio, separazione, estensioni): rimozione di rumore ed eco, voce senza musica, audio da video e da YouTube, taglio in base alle pause, audio per i Reels.
- **Per gli script:** un’API locale che i client OpenAI capiscono, il comando `cns` per il terminale, sintesi in blocco, sottotitoli con i tempi di ogni parola.

L’interfaccia è in inglese e in russo.

### Due motori vocali

- **OmniVoice:** oltre 600 lingue, tra cui l’ucraino; copia la voce e il modo di parlare del campione; 24 kHz; circa 3 GB di memoria.
- **VoxCPM2:** 30 lingue, senza l’ucraino; segue istruzioni in inglese o in cinese («whispering, slowly»), inventa voci a partire da una descrizione; 48 kHz. Su un Mac con 8 o 16 GB inizia dal modello a 8 bit.

La rimozione dell’accento richiede tempo: per una frase breve serve circa mezzo minuto su un Mac con 16 GB. Nella lingua della registrazione bastano pochi secondi.

### Privacy

Voci, registrazioni, modelli e cronologia restano sul computer. L’app va online solo per installare il motore e i modelli, e per
Edge TTS (il testo viene inviato a Microsoft), l’importazione da YouTube, un articolo da un link, la ricerca di voci su Hugging Face e Bridge (Cloudflare).
Offline mode (la modalità offline) vieta tutto questo. L’API locale è in ascolto solo su 127.0.0.1, richiede una chiave ed è disattivata per impostazione
predefinita.

**Clona una voce solo con il consenso di chi ne è titolare**, e non spacciare il parlato generato per quello di una persona reale.

Il codice è sotto licenza MIT. I modelli vengono scaricati su richiesta e mantengono le licenze dei rispettivi autori; i dettagli, la
compilazione dai sorgenti e le differenze tra i sistemi sono nella parte in inglese.

</details>

<details>
<summary><b>Polski</b></summary>

<br>

**Nagraj swój głos raz i mów nim w dowolnym języku. Na macOS, Windows i Linux.** Bez chmury, bez konta, bez subskrypcji.

Nagraj 3–10 sekund w języku, którym mówisz. Wklej tekst w innym języku i naciśnij *Speak* (Czytaj): aplikacja sama słyszy, że język
jest inny, tekst czyta rodzimy użytkownik tego języka, a na to czytanie nakładany jest twój głos. Niczego nie trzeba trenować ani ustawiać.
Wyłącz **Remove accent** (Usuń akcent), a twój głos przeczyta tekst bezpośrednio, z twoim własnym akcentem.

### Pobieranie

Najnowsza wersja jest w [Releases](../../releases/latest).

| | macOS | Windows | Linux |
|---|---|---|---|
| Plik | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| System | macOS 13+, Apple Silicon (M1 lub nowszy) | Windows 10 lub 11, 64-bitowy | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 lub nowsze) |
| Uruchomienie | przeciągnij do *Aplikacji* | jeden plik, wystarczy uruchomić | `chmod +x`, potem uruchom |
| Silnik | Apple MLX, wystarczy 8 GB pamięci | PyTorch: karta NVIDIA z co najmniej 6 GB albo procesor (znacznie wolniej) | tak samo jak w Windows |
| Dysk | ~3 GB oraz 2,7 GB na usuwanie akcentu | 6–10 GB na silnik, 5–10 GB na modele | tak samo jak w Windows |

Przy pierwszym uruchomieniu otwiera się **Setup** (Konfiguracja): aplikacja instaluje silnik we własnym folderze i pobiera wybrane przez ciebie modele.

Aplikacje nie są podpisane płatnym certyfikatem, więc system zapyta o to jeden raz:

- *macOS:* kliknij dwukrotnie **Allow Clone'n'Speak to open** (Pozwól otworzyć Clone'n'Speak) w obrazie dysku albo wybierz *Ustawienia systemowe → Prywatność i ochrona → Otwórz mimo to*.
- *Windows:* jeśli SmartScreen zablokuje uruchomienie, wybierz **Więcej informacji → Uruchom mimo to**.
- *Linux:* jeśli plik się nie uruchamia, zainstaluj FUSE (`sudo apt install fuse3`) lub uruchom go z opcją `--appimage-extract-and-run`.

### Możliwości

- **Jeden głos, wiele języków:** akcent usuwany jest sam; rodzimi lektorzy dla 11 języków są dostarczani z aplikacją.
- **Emocje w tekście:** wpisz `[angry]`, `[scared]`, `[sarcastic]` lub `[sad]` przed zdaniem, a `[pause 1.5]` tam, gdzie potrzebujesz ciszy.
- **Głosy z opisu:** „zmęczony detektyw, sucha ironia”. Aplikacja tworzy trzy osoby; posłuchaj, wybierz jedną, a ta sama osoba przeczyta dowolny tekst.
- **Głosy:** szum i buczenie same znikają z próbki, na każdy nastrój jest osobna próbka, a głos to folder z jego nazwą, który można skopiować na inny komputer.
- **Konwersja i głos na żywo:** zmień głos w nagraniu albo zmieniaj swój głos na żywo przez mikrofon, także na potrzeby Zoom i Discord.
- **Trenowanie:** własny głos RVC lub LoRA dla VoxCPM2. Dla tych, którzy chcą więcej; klonowanie działa bez tego.
- **Narzędzia audio, rozdzielanie, wtyczki:** usuwanie szumów i echa, głos bez muzyki, dźwięk z wideo i YouTube, cięcie według pauz, dźwięk do Reels.
- **Dla skryptów:** lokalne API, które rozumieją klienty OpenAI, polecenie `cns` w terminalu, wsadowe generowanie mowy, napisy z czasem każdego słowa.

Interfejs jest dostępny po angielsku i po rosyjsku.

### Dwa silniki mowy

- **OmniVoice:** ponad 600 języków, w tym ukraiński; kopiuje głos i sposób mówienia z próbki; 24 kHz; około 3 GB pamięci.
- **VoxCPM2:** 30 języków, bez ukraińskiego; wykonuje polecenia po angielsku lub chińsku („whispering, slowly”), wymyśla głosy na podstawie opisu; 48 kHz. Na Macu z 8 lub 16 GB zacznij od modelu 8-bitowego.

Usuwanie akcentu wymaga czasu: krótkie zdanie na Macu z 16 GB zajmuje około pół minuty. W języku nagrania to sekundy.

### Prywatność

Głosy, nagrania, modele i historia pozostają na komputerze. Aplikacja łączy się z internetem tylko po to, by zainstalować silnik i modele, oraz na potrzeby
Edge TTS (tekst trafia do Microsoft), importu z YouTube, artykułu z linku, wyszukiwania głosów na Hugging Face i Bridge (Cloudflare). Tryb offline
zabrania tego wszystkiego. Lokalne API nasłuchuje tylko na 127.0.0.1, wymaga klucza i jest domyślnie wyłączone.

**Klonuj głos tylko za zgodą jego właściciela** i nie przedstawiaj wygenerowanej mowy jako wypowiedzi prawdziwej osoby.

Kod jest na licencji MIT. Modele są pobierane na żądanie i zachowują licencje swoich autorów; szczegóły, budowanie ze źródeł oraz
różnice między systemami opisano w części angielskiej.

</details>

<details>
<summary><b>Português (Brasil)</b></summary>

<br>

**Grave sua voz uma vez e fale qualquer idioma com ela. No macOS, Windows e Linux.** Sem nuvem, sem conta, sem assinatura.

Grave de 3 a 10 segundos no idioma que você fala. Cole um texto em outro idioma e clique em *Speak* (falar): o app percebe que o idioma
é diferente, um falante nativo lê o texto e a sua voz é aplicada sobre essa leitura. Não há nada para treinar nem para configurar.
Desative o **Remove accent** (remover sotaque), e a sua voz fala o texto diretamente, com o seu próprio sotaque.

### Download

A versão mais recente está em [Releases](../../releases/latest).

| | macOS | Windows | Linux |
|---|---|---|---|
| Arquivo | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| Sistema | macOS 13+, Apple Silicon (M1 ou mais recente) | Windows 10 ou 11, 64 bits | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 ou mais recente) |
| Como iniciar | arraste o app para *Aplicativos* | um único arquivo, é só executar | `chmod +x` e execute |
| Motor | Apple MLX, 8 GB de memória são suficientes | PyTorch: placa NVIDIA com 6 GB ou mais, ou o processador (bem mais lento) | o mesmo que no Windows |
| Disco | ~3 GB, e 2,7 GB para a remoção de sotaque | 6–10 GB para o motor, 5–10 GB para os modelos | o mesmo que no Windows |

Na primeira execução, abre-se o **Setup** (configuração inicial): o app instala o motor na própria pasta e baixa os modelos que você escolher.

Os apps não são assinados com um certificado pago, por isso o sistema pergunta uma vez:

- *macOS:* dê um clique duplo em **Allow Clone'n'Speak to open** (permitir que o Clone'n'Speak abra) na imagem de disco, ou vá em *Ajustes do Sistema → Privacidade e Segurança → Abrir Mesmo Assim*.
- *Windows:* se o SmartScreen bloquear, **Mais informações → Executar assim mesmo**.
- *Linux:* se o arquivo não iniciar, instale o FUSE (`sudo apt install fuse3`) ou execute-o com `--appimage-extract-and-run`.

### O que ele faz

- **Uma voz, muitos idiomas:** o sotaque é removido automaticamente; o app vem com leitores nativos para 11 idiomas.
- **Emoções no texto:** escreva `[angry]`, `[scared]`, `[sarcastic]` ou `[sad]` antes de uma frase, e `[pause 1.5]` onde precisar de silêncio.
- **Vozes a partir de uma descrição:** “a tired detective, dry ironic tone” (um detetive cansado, tom seco e irônico). O app cria três pessoas; ouça, escolha uma, e essa mesma pessoa lê qualquer texto.
- **Vozes:** ruído e zumbido são limpos da amostra automaticamente, há uma amostra para cada humor, e uma voz é uma pasta com o nome dela, que você copia para outro computador.
- **Convert e Realtime** (conversão e tempo real): coloque outra voz em uma gravação, ou mude a sua ao vivo pelo microfone, inclusive para Zoom e Discord.
- **Training** (treinamento): a sua própria voz RVC ou um LoRA do VoxCPM2. Para quem quer mais; a clonagem funciona sem isso.
- **Audio Tools, Separation, plugins** (ferramentas de áudio, separação, complementos): remoção de ruído e eco, voz sem música, som de vídeos e do YouTube, corte pelas pausas, som para Reels.
- **Para scripts:** uma API local que os clientes da OpenAI entendem, o comando `cns` para o terminal, geração de fala em lote, legendas com o tempo de cada palavra.

A interface está em inglês e russo.

### Dois motores de fala

- **OmniVoice:** mais de 600 idiomas, entre eles o ucraniano; copia a voz e o jeito de falar da amostra; 24 kHz; cerca de 3 GB de memória.
- **VoxCPM2:** 30 idiomas, sem ucraniano; segue instruções em inglês ou chinês (“whispering, slowly”), inventa vozes a partir de uma descrição; 48 kHz. Em um Mac com 8 ou 16 GB, comece pelo modelo de 8 bits.

A remoção de sotaque leva tempo: uma frase curta precisa de cerca de meio minuto em um Mac com 16 GB. No idioma da gravação, leva segundos.

### Privacidade

Vozes, gravações, modelos e histórico ficam no computador. O app só acessa a internet para instalar o motor e os modelos, e
para o Edge TTS (o texto vai para a Microsoft), a importação do YouTube, um artigo a partir de um link, a busca de vozes no Hugging Face e o Bridge (Cloudflare). O Offline
mode (modo offline) proíbe tudo isso. A API local escuta apenas em 127.0.0.1, exige uma chave e vem desativada por padrão.

**Só clone uma voz com o consentimento do dono dela** e não faça a fala gerada passar pela de uma pessoa real.

O código é MIT. Os modelos são baixados quando você pede e mantêm as licenças dos seus autores; os detalhes, a compilação a partir do código-fonte e as
diferenças entre os sistemas estão na parte em inglês.

</details>

<details>
<summary><b>Türkçe</b></summary>

<br>

**Sesinizi bir kez kaydedin, onunla her dilde konuşun. macOS, Windows ve Linux'ta.** Bulut yok, hesap yok, abonelik yok.

Konuştuğunuz dilde 3–10 saniyelik bir kayıt yapın. Başka bir dilde bir metin yapıştırıp *Speak* (seslendir) düğmesine basın:
uygulama dilin farklı olduğunu duyar, metni ana dili o dil olan bir konuşmacı okur ve bu okumaya sizin sesiniz giydirilir.
Eğitmeniz veya ayarlamanız gereken hiçbir şey yoktur. **Remove accent** (aksanı kaldır) seçeneğini kapatırsanız sesiniz metni
doğrudan, kendi aksanınızla okur.

### İndirme

En son sürüm [Releases](../../releases/latest) sayfasındadır.

| | macOS | Windows | Linux |
|---|---|---|---|
| Dosya | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| Sistem | macOS 13+, Apple Silicon (M1 veya daha yenisi) | Windows 10 veya 11, 64 bit | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 veya daha yenisi) |
| Başlatma | *Uygulamalar* klasörüne sürükleyin | tek dosya, çalıştırmanız yeterli | `chmod +x` uygulayın, sonra çalıştırın |
| Motor | Apple MLX, 8 GB bellek yeterlidir | PyTorch: 6 GB veya daha fazla belleğe sahip NVIDIA ekran kartı ya da işlemci (çok daha yavaş) | Windows'taki ile aynı |
| Disk | ~3 GB, aksan kaldırma için ayrıca 2,7 GB | motor için 6–10 GB, modeller için 5–10 GB | Windows'taki ile aynı |

İlk açılışta **Setup** (kurulum) görüntülenir: uygulama motoru kendi klasörüne kurar ve seçtiğiniz modelleri indirir.

Uygulamalar ücretli bir sertifikayla imzalanmadığı için sistem bir kez onay ister:

- *macOS:* disk görüntüsündeki **Allow Clone'n'Speak to open** (Clone'n'Speak'in açılmasına izin ver) öğesine çift tıklayın veya *Sistem Ayarları → Gizlilik ve Güvenlik → Yine de Aç* yolunu izleyin.
- *Windows:* SmartScreen engellerse **Ek bilgi → Yine de çalıştır** seçeneğine tıklayın.
- *Linux:* dosya açılmazsa FUSE kurun (`sudo apt install fuse3`) veya dosyayı `--appimage-extract-and-run` ile çalıştırın.

### Neler yapar

- **Tek ses, birçok dil:** aksan kendiliğinden kaldırılır; 11 dil için ana dili konuşurlarının okuyucu sesleri uygulamayla birlikte gelir.
- **Metnin içinde duygular:** bir cümlenin önüne `[angry]`, `[scared]`, `[sarcastic]` veya `[sad]`, sessizlik gereken yere de `[pause 1.5]` yazın.
- **Tariften sesler:** “yorgun bir dedektif, kuru ve alaycı bir ton”. Uygulama üç kişi oluşturur; dinleyin, birini seçin, o aynı kişi istediğiniz metni okusun.
- **Sesler:** örnekteki gürültü ve uğultu kendiliğinden temizlenir, her ruh hali için ayrı bir örnek olabilir; ses, onun adını taşıyan bir klasördür ve başka bir bilgisayara kopyalayabilirsiniz.
- **Convert ve Realtime** (dönüştürme ve gerçek zamanlı)**:** bir kaydı yeniden seslendirin veya sesinizi mikrofon üzerinden canlı olarak değiştirin; Zoom ve Discord için de.
- **Training** (eğitim)**:** kendi RVC sesiniz veya bir VoxCPM2 LoRA. Daha fazlasını isteyenler içindir; klonlama bu olmadan da çalışır.
- **Audio Tools, Separation** (ses araçları, ayırma)**, eklentiler:** gürültü ve yankı giderme, müziksiz vokal, videodan ve YouTube'dan ses alma, duraklamalardan kesme, Reels için ses.
- **Betikler için:** OpenAI istemcilerinin anladığı yerel bir API, terminal için `cns` komutu, toplu seslendirme, her sözcüğün zamanını içeren altyazılar.

Arayüz İngilizce ve Rusçadır.

### İki konuşma motoru

- **OmniVoice:** aralarında Ukraynaca da bulunan 600+ dil; örneğin sesini ve konuşma tarzını kopyalar; 24 kHz; yaklaşık 3 GB bellek.
- **VoxCPM2:** 30 dil, Ukraynaca yok; İngilizce veya Çince verilen talimatlara uyar (“whispering, slowly”), tariften sesler üretir; 48 kHz. 8 veya 16 GB'lık bir Mac'te 8 bitlik modelle başlayın.

Aksan kaldırma zaman alır: 16 GB'lık bir Mac'te kısa bir cümle için yaklaşık yarım dakika gerekir. Kaydın dilinde ise birkaç saniye sürer.

### Gizlilik

Sesler, kayıtlar, modeller ve geçmiş bilgisayarda kalır. Uygulama internete yalnızca motoru ve modelleri kurmak için,
bir de Edge TTS (metin Microsoft'a gönderilir), YouTube'dan içe aktarma, bağlantıdan makale alma, Hugging Face'te ses arama ve Bridge (Cloudflare) için bağlanır. Offline mode (çevrimdışı mod)
bunların tümünü yasaklar. Yerel API yalnızca 127.0.0.1 adresini dinler, anahtar gerektirir ve varsayılan olarak kapalıdır.

**Bir sesi yalnızca sahibinin rızasıyla klonlayın** ve üretilen konuşmayı gerçek bir kişinin konuşması gibi sunmayın.

Kod MIT lisanslıdır. Modeller istek üzerine indirilir ve yazarlarının lisanslarını korur; ayrıntılar, kaynaktan derleme ve
sistemler arasındaki farklar İngilizce bölümde anlatılmaktadır.

</details>

<details>
<summary><b>简体中文</b></summary>

<br>

**录一次自己的声音，就能用它说任何语言。支持 macOS、Windows 和 Linux。** 没有云端，不用账号，无需订阅。

用你平时说的语言录 3–10 秒。粘贴一段另一种语言的文字，按下 *Speak*（朗读）：应用会听出语言不同，先由母语者朗读这段文字，再把你的声音套到这段朗读上。不需要训练，也不需要设置。关掉 **Remove accent**（去除口音），你的声音就会直接朗读文字，带着你自己的口音。

### 下载

最新版本在 [Releases](../../releases/latest)。

| | macOS | Windows | Linux |
|---|---|---|---|
| 文件 | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| 系统 | macOS 13+，Apple Silicon（M1 或更新） | Windows 10 或 11，64 位 | x86-64，glibc 2.35+（Ubuntu 22.04、Fedora 36、Debian 12 或更新版本） |
| 启动 | 拖到 *“应用程序”* | 单个文件，直接运行 | 执行 `chmod +x`，然后运行 |
| 引擎 | Apple MLX，8 GB 内存就够用 | PyTorch：6 GB 或以上显存的 NVIDIA 显卡，或使用处理器（慢得多） | 与 Windows 相同 |
| 磁盘 | 约 3 GB，去除口音另需 2.7 GB | 引擎 6–10 GB，模型 5–10 GB | 与 Windows 相同 |

首次启动会打开 **Setup**（安装设置）页面：应用把引擎安装到自己的文件夹中，并下载你选择的模型。

这些应用没有用付费证书签名，因此系统会询问一次：

- *macOS：* 在磁盘映像中双击 **Allow Clone'n'Speak to open**（允许打开 Clone'n'Speak），或前往 *系统设置 → 隐私与安全性 → 仍要打开*。
- *Windows：* 如果被 SmartScreen 拦截，点击 **更多信息 → 仍要运行**。
- *Linux：* 如果文件无法启动，请安装 FUSE（`sudo apt install fuse3`），或使用 `--appimage-extract-and-run` 参数运行。

### 功能

- **一个声音，多种语言：** 口音会自动去除；应用自带 11 种语言的母语朗读者。
- **在文字里写情绪：** 在句子前写上 `[angry]`、`[scared]`、`[sarcastic]` 或 `[sad]`，在需要停顿的地方写 `[pause 1.5]`。
- **用描述生成声音：** 比如“一位疲惫的侦探，冷淡而带着讽刺的语气”。应用会造出三个人；听一听，选一个，之后任何文字都由这同一个人来读。
- **声音库：** 样本中的噪声和嗡嗡声会自动清除，每种情绪可以单独配一个样本，一个声音就是一个以它命名的文件夹，复制到另一台电脑即可。
- **Convert 和 Realtime**（转换和实时）**：** 为一段录音换声，或通过麦克风实时改变你的声音，也可用于 Zoom 和 Discord。
- **Training**（训练）**：** 训练你自己的 RVC 声音或 VoxCPM2 LoRA。这是给想要更多的人准备的；不训练也能克隆。
- **Audio Tools、Separation**（音频工具、分离）**、插件：** 去噪声和回声，去除音乐只留人声，从视频和 YouTube 提取声音，按停顿切分，制作 Reels 用的声音。
- **供脚本使用：** OpenAI 客户端能识别的本地 API、终端里的 `cns` 命令、批量生成语音、带每个词时间点的字幕。

界面提供英语和俄语。

### 两个语音引擎

- **OmniVoice：** 600 多种语言，包括乌克兰语；复制样本的声音和说话方式；24 kHz；约占 3 GB 内存。
- **VoxCPM2：** 30 种语言，不含乌克兰语；能按英文或中文指令朗读（“whispering, slowly”，即“低声、缓慢”），能根据描述创造声音；48 kHz。在 8 GB 或 16 GB 内存的 Mac 上，建议先用 8-bit 模型。

去除口音需要时间：在 16 GB 内存的 Mac 上，一个短句大约要半分钟。用录音本身的语言朗读只需几秒。

### 隐私

声音、录音、模型和历史记录都保存在这台电脑上。应用只在以下情况联网：安装引擎和模型，以及使用 Edge TTS（文字会发送给 Microsoft）、从 YouTube 导入、从链接获取文章、在 Hugging Face 上搜索声音和 Bridge（Cloudflare）。Offline mode（离线模式）会禁止以上所有联网操作。本地 API 只监听 127.0.0.1，需要密钥，默认关闭。

**只有在声音主人同意的情况下才能克隆其声音**，也不要把生成的语音冒充成真人所说。

代码采用 MIT 许可证。模型按需下载，并沿用各自作者的许可证；详细信息、从源码构建的方法以及各系统之间的差异，请见英文部分。

</details>

<details>
<summary><b>日本語</b></summary>

<br>

**一度声を録音すれば、その声でどんな言語でも話せます。macOS、Windows、Linux に対応。** クラウドもアカウントもサブスクリプションも必要ありません。

ふだん話している言語で 3–10 秒録音します。別の言語のテキストを貼り付けて *Speak*（読み上げ）を押すと、アプリは言語が違うことを聞き分け、その言語のネイティブがテキストを読み、その読み上げにあなたの声をのせます。学習も設定も不要です。**Remove accent**（アクセント除去）をオフにすると、あなたの声がテキストを直接、あなた自身のアクセントのまま読み上げます。

### ダウンロード

最新版は [Releases](../../releases/latest) にあります。

| | macOS | Windows | Linux |
|---|---|---|---|
| ファイル | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| 対応システム | macOS 13+、Apple Silicon（M1 以降） | Windows 10 または 11、64 ビット | x86-64、glibc 2.35+（Ubuntu 22.04、Fedora 36、Debian 12 以降） |
| 起動方法 | *「アプリケーション」* にドラッグ | ファイル 1 つ、そのまま実行 | `chmod +x` を実行してから起動 |
| エンジン | Apple MLX、メモリは 8 GB で十分 | PyTorch：6 GB 以上の NVIDIA グラフィックカード、またはプロセッサ（かなり遅くなります） | Windows と同じ |
| ディスク | 約 3 GB、アクセント除去用にさらに 2.7 GB | エンジンに 6–10 GB、モデルに 5–10 GB | Windows と同じ |

初回起動時には **Setup**（セットアップ）が開きます。アプリ専用のフォルダーにエンジンがインストールされ、選んだモデルがダウンロードされます。

アプリは有料の証明書で署名されていないため、システムから一度だけ確認されます。

- *macOS：* ディスクイメージ内の **Allow Clone'n'Speak to open**（Clone'n'Speak を開けるようにする）をダブルクリックするか、*システム設定 → プライバシーとセキュリティ → このまま開く* を選びます。
- *Windows：* SmartScreen にブロックされた場合は、**詳細情報 → 実行** を選びます。
- *Linux：* ファイルが起動しない場合は、FUSE をインストールする（`sudo apt install fuse3`）か、`--appimage-extract-and-run` を付けて実行します。

### できること

- **1 つの声で、多くの言語：** アクセントは自動で取り除かれます。11 言語のネイティブの読み手がアプリに付属しています。
- **テキストに感情を指定：** フレーズの前に `[angry]`、`[scared]`、`[sarcastic]`、`[sad]` を書き、無音がほしい箇所には `[pause 1.5]` を書きます。
- **説明文から声を作成：** たとえば「疲れた探偵、乾いた皮肉っぽい口調」。アプリが 3 人の人物を作ります。聞き比べて 1 人を選べば、その同じ人物がどんなテキストでも読みます。
- **声の管理：** サンプルのノイズやハム音は自動で除去されます。感情ごとにサンプルを持てます。声は名前の付いたフォルダーなので、別のパソコンにコピーできます。
- **Convert と Realtime**（変換とリアルタイム）**：** 録音の声を置き換えたり、マイクを通して自分の声をその場で変えたりできます。Zoom や Discord にも使えます。
- **Training**（トレーニング）**：** 自分の RVC の声、または VoxCPM2 LoRA を作れます。さらに踏み込みたい人向けで、クローンはこれがなくても使えます。
- **Audio Tools、Separation**（音声ツール、分離）**、プラグイン：** ノイズと残響の除去、音楽を除いた声の抽出、動画や YouTube からの音声抽出、間（ま）の位置でのカット、Reels 向けの音声。
- **スクリプト向け：** OpenAI クライアントがそのまま扱えるローカル API、ターミナル用の `cns` コマンド、一括音声生成、単語ごとの時刻が付いた字幕。

インターフェースは英語とロシア語です。

### 2 つの音声エンジン

- **OmniVoice：** ウクライナ語を含む 600 以上の言語に対応。サンプルの声と話し方をコピーします。24 kHz。メモリ使用量は約 3 GB。
- **VoxCPM2：** 30 言語に対応し、ウクライナ語は含まれません。英語または中国語の指示（“whispering, slowly”、つまり「ささやくように、ゆっくり」）に従い、説明文から声を作り出します。48 kHz。メモリが 8 GB または 16 GB の Mac では、まず 8-bit モデルから始めてください。

アクセント除去には時間がかかります。メモリ 16 GB の Mac では、短いフレーズで約 30 秒です。録音と同じ言語なら数秒で終わります。

### プライバシー

声、録音、モデル、履歴はパソコン内に保存されます。アプリがインターネットに接続するのは、エンジンとモデルのインストール、Edge TTS（テキストは Microsoft に送信されます）、YouTube からの取り込み、リンク先の記事の取得、Hugging Face での声の検索、Bridge（Cloudflare）のときだけです。Offline mode（オフラインモード）はこれらをすべて禁止します。ローカル API は 127.0.0.1 でのみ待ち受け、キーが必要で、初期状態ではオフです。

**声をクローンするのは、その声の持ち主の同意がある場合だけにしてください**。また、生成した音声を実在の人物の発言として偽らないでください。

コードは MIT ライセンスです。モデルは必要に応じてダウンロードされ、それぞれの作者のライセンスが適用されます。詳細、ソースからのビルド方法、システム間の違いは英語の部分をご覧ください。

</details>

<details>
<summary><b>한국어</b></summary>

<br>

**목소리를 한 번 녹음하면 그 목소리로 어떤 언어든 말할 수 있습니다. macOS, Windows, Linux에서 사용할 수 있습니다.** 클라우드도, 계정도, 구독도 없습니다.

평소 사용하는 언어로 3–10초를 녹음하십시오. 다른 언어의 텍스트를 붙여 넣고 *Speak*(말하기)를 누르면, 앱이 언어가 다르다는 것을 알아듣고 해당 언어의 원어민이 텍스트를 읽은 다음, 그 낭독에 내 목소리를 입힙니다. 학습시키거나 설정할 것은 없습니다. **Remove accent**(억양 제거)를 끄면 내 목소리가 텍스트를 직접, 내 억양 그대로 말합니다.

### 다운로드

최신 버전은 [Releases](../../releases/latest)에 있습니다.

| | macOS | Windows | Linux |
|---|---|---|---|
| 파일 | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| 시스템 | macOS 13+, Apple Silicon(M1 이상) | Windows 10 또는 11, 64비트 | x86-64, glibc 2.35+(Ubuntu 22.04, Fedora 36, Debian 12 이상) |
| 실행 | *응용 프로그램* 폴더로 드래그 | 파일 하나를 바로 실행 | `chmod +x`를 적용한 뒤 실행 |
| 엔진 | Apple MLX, 메모리 8 GB면 충분 | PyTorch: 6 GB 이상의 NVIDIA 그래픽 카드 또는 프로세서(훨씬 느림) | Windows와 동일 |
| 디스크 | 약 3 GB, 억양 제거용으로 2.7 GB 추가 | 엔진 6–10 GB, 모델 5–10 GB | Windows와 동일 |

처음 실행하면 **Setup**(설정) 화면이 열립니다. 앱이 전용 폴더에 엔진을 설치하고 선택한 모델을 내려받습니다.

앱에 유료 인증서 서명이 없기 때문에 시스템에서 한 번 확인을 요청합니다.

- *macOS:* 디스크 이미지에서 **Allow Clone'n'Speak to open**(Clone'n'Speak 열기 허용)을 두 번 클릭하거나, *시스템 설정 → 개인정보 보호 및 보안 → 그래도 열기*를 선택합니다.
- *Windows:* SmartScreen이 실행을 막으면 **추가 정보 → 실행**을 선택합니다.
- *Linux:* 파일이 실행되지 않으면 FUSE를 설치하거나(`sudo apt install fuse3`) `--appimage-extract-and-run` 옵션으로 실행합니다.

### 주요 기능

- **하나의 목소리, 여러 언어:** 억양은 자동으로 제거됩니다. 11개 언어의 원어민 낭독자가 앱에 포함되어 있습니다.
- **텍스트 속 감정:** 문장 앞에 `[angry]`, `[scared]`, `[sarcastic]`, `[sad]`를 쓰고, 침묵이 필요한 곳에는 `[pause 1.5]`를 씁니다.
- **설명으로 만드는 목소리:** “지친 탐정, 건조하고 비꼬는 말투”. 앱이 세 사람을 만들어 줍니다. 들어 보고 한 명을 고르면, 바로 그 사람이 어떤 텍스트든 읽습니다.
- **목소리 관리:** 샘플의 잡음과 험은 자동으로 제거되고, 감정마다 샘플을 둘 수 있습니다. 목소리는 그 이름이 붙은 폴더이므로 다른 컴퓨터에 복사하면 됩니다.
- **Convert와 Realtime**(변환과 실시간)**:** 녹음의 목소리를 바꾸거나, 마이크를 통해 내 목소리를 실시간으로 바꿉니다. Zoom과 Discord에서도 쓸 수 있습니다.
- **Training**(학습)**:** 나만의 RVC 목소리 또는 VoxCPM2 LoRA를 만듭니다. 더 원하는 분을 위한 기능이며, 복제는 이것 없이도 됩니다.
- **Audio Tools, Separation**(오디오 도구, 분리)**, 플러그인:** 노이즈와 잔향 제거, 음악을 제거한 목소리, 동영상과 YouTube에서 소리 추출, 쉬는 구간을 기준으로 자르기, Reels용 사운드.
- **스크립트용:** OpenAI 클라이언트가 이해하는 로컬 API, 터미널용 `cns` 명령, 일괄 음성 생성, 모든 단어의 시간이 담긴 자막.

인터페이스는 영어와 러시아어로 제공됩니다.

### 두 가지 음성 엔진

- **OmniVoice:** 우크라이나어를 포함한 600개 이상의 언어, 샘플의 목소리와 말투를 그대로 복사, 24 kHz, 메모리 약 3 GB 사용.
- **VoxCPM2:** 30개 언어를 지원하며 우크라이나어는 없습니다. 영어 또는 중국어 지시(“whispering, slowly”, 즉 “속삭이듯, 천천히”)를 따르고, 설명으로 목소리를 만들어 냅니다. 48 kHz. 메모리가 8 GB 또는 16 GB인 Mac에서는 8-bit 모델로 시작하십시오.

억양 제거에는 시간이 걸립니다. 메모리 16 GB인 Mac에서 짧은 문장은 약 30초가 필요합니다. 녹음한 언어 그대로라면 몇 초면 됩니다.

### 개인정보 보호

목소리, 녹음, 모델, 기록은 컴퓨터에 남습니다. 앱이 인터넷에 접속하는 경우는 엔진과 모델 설치, Edge TTS(텍스트가 Microsoft로 전송됩니다), YouTube 가져오기, 링크에서 기사 가져오기, Hugging Face에서 목소리 검색, Bridge(Cloudflare)뿐입니다. Offline mode(오프라인 모드)는 이 모두를 금지합니다. 로컬 API는 127.0.0.1에서만 수신 대기하며, 키가 필요하고 기본적으로 꺼져 있습니다.

**목소리는 주인의 동의가 있을 때에만 복제하십시오**. 생성한 음성을 실제 인물의 말인 것처럼 속여서도 안 됩니다.

코드는 MIT 라이선스입니다. 모델은 요청할 때 내려받으며 각 제작자의 라이선스를 따릅니다. 자세한 내용, 소스에서 빌드하는 방법, 시스템 간의 차이는 영어 부분에 있습니다.

</details>

## Download

Get the latest version from [Releases](../../releases/latest). The three files come from the same build and have the same version.

| | macOS | Windows | Linux |
|---|---|---|---|
| File | `CloneNSpeak-macOS-v….dmg` | `CloneNSpeak-Windows-v….exe` | `CloneNSpeak-Linux-v…-x86_64.AppImage` |
| System | macOS 13+, Apple Silicon (M1 or newer) | Windows 10 or 11, 64-bit | x86-64, glibc 2.35+ (Ubuntu 22.04, Fedora 36, Debian 12 or newer) |
| Start | drag the app to *Applications* | one file, run it | `chmod +x` the file, run it |
| Engine | Apple MLX, 8 GB of memory is enough | PyTorch: NVIDIA card with 6 GB or more, or the processor (much slower) | the same as on Windows |
| Disk | ~3 GB, and 2.7 GB for accent removal | 6–10 GB for the engine, 5–10 GB for the models | the same as on Windows |

The first start opens **Setup**: it installs the engine into the app's own folder (nothing else on the computer changes) and
downloads the models you choose.

<details>
<summary><b>The system asks before the first launch</b></summary>

<br>

The apps are not signed with a paid certificate, so the system asks once:

- *macOS:* double-click **Allow Clone'n'Speak to open** in the disk image, or run
  `xattr -dr com.apple.quarantine "/Applications/Clone'n'Speak.app"`, or *System Settings → Privacy & Security → Open Anyway*.
- *Windows:* if SmartScreen stops it, **More info → Run anyway**.
- *Linux:* if the file does not start, install FUSE (`sudo apt install fuse3`) or run it with `--appimage-extract-and-run`.

</details>

## What it does

| Page | What it is for |
|---|---|
| **Speech** | text in your voice in any language, the accent removed by itself; emotions and pauses written in the text; a voice you describe; mood, pace, pitch, effects; batch speech from .txt, .md and .srt; subtitles |
| **Voices** | clone from 3–10 seconds; noise and hum are cleaned by themselves; a sample check with tips, a sample per mood, moods found in a long recording |
| **Convert** | re-voice a recording with an RVC model, or with a voice you cloned (Seed-VC), one file or a batch |
| **Realtime** | your voice changed live through the microphone, also for Zoom or Discord with a virtual audio device |
| **Models** | speech models, LoRA adapters, RVC voices: search on Hugging Face, link, import |
| **Training** | a voice from your own recordings: RVC for Convert and Realtime, a VoxCPM2 LoRA for Speech |
| **Voice Blender** | two RVC voices mixed in a ratio you choose |
| **Audio Tools** | analyzer, effects, formant and pitch, noise removal, format conversion, sound from video and YouTube |
| **Separation** | voice without music and the reverse, stems (vocals, drums, bass, other), reverb removal |
| **Jobs** | everything that ran: progress, log, stop, run again |
| **API & Bridge** | a local API for scripts that OpenAI clients understand, and the `cns` command for the terminal; Bridge opens it to your phone through a Cloudflare address, each device approved by you |
| **Plugins** | four included: split by pauses, ready for Reels, sort takes into folders, article from a link; and your own in Python ([example](docs/examples/plugin-gain/README.md)) |

The interface is in English and Russian, light and dark, with nine color palettes.

### Emotions in the text

```
[scared] Did you hear that? Someone is there. [angry] Come out!
[happy] Oh, it's you! [neutral] Come in, the tea is ready.
```

A tag holds until the next one: `angry`, `happy`, `sad`, `scared`, `surprised`, `sarcastic`, `tender`, `excited`, `irritated`,
`serious`, `tired`, `whisper`, `neutral`, in English or in Russian. Your own recording of a mood comes first: add one of 3–10 seconds on
the Voices page. Without one VoxCPM2 plays the emotion in your voice; for OmniVoice it does so once per voice, so download VoxCPM2 too.
Several takes are made and the one most like you is kept, so such phrases take longer. `[pause 1.5]` puts silence where you need it.

### A voice from a description

<p align="center">
  <img src="docs/screenshots/mac-design-dark.png" width="49%" alt="Three voices made from one description, macOS, dark theme">
  <img src="docs/screenshots/mac-design-light.png" width="49%" alt="Three voices made from one description, macOS, light theme">
</p>

Describe a person: "a tired detective, dry ironic tone". VoxCPM2 makes three; listen, choose one, and that same person says any
text. Keep the ones you like as voices.

<details>
<summary><b>More screenshots, dark and light</b></summary>

<br>

**macOS**

<p align="center">
  <img src="docs/screenshots/mac-emotions-dark.png" width="49%" alt="Emotions in the text, macOS, dark theme">
  <img src="docs/screenshots/mac-emotions-light.png" width="49%" alt="Emotions in the text, macOS, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/mac-voices-dark.png" width="49%" alt="Voices, macOS, dark theme">
  <img src="docs/screenshots/mac-voices-light.png" width="49%" alt="Voices, macOS, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/mac-voices-moods-dark.png" width="49%" alt="A sample for every mood, macOS, dark theme">
  <img src="docs/screenshots/mac-voices-moods-light.png" width="49%" alt="A sample for every mood, macOS, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/mac-models-dark.png" width="49%" alt="Models, macOS, dark theme">
  <img src="docs/screenshots/mac-models-light.png" width="49%" alt="Models, macOS, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/mac-training-dark.png" width="49%" alt="Training a VoxCPM2 LoRA, macOS, dark theme">
  <img src="docs/screenshots/mac-training-light.png" width="49%" alt="Training a VoxCPM2 LoRA, macOS, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/mac-plugins-dark.png" width="49%" alt="Plugins, macOS, dark theme">
  <img src="docs/screenshots/mac-plugins-light.png" width="49%" alt="Plugins, macOS, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/mac-api-dark.png" width="49%" alt="API and Bridge, macOS, dark theme">
  <img src="docs/screenshots/mac-api-light.png" width="49%" alt="API and Bridge, macOS, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/mac-privacy-dark.png" width="49%" alt="Data and Privacy, macOS, dark theme">
  <img src="docs/screenshots/mac-privacy-light.png" width="49%" alt="Data and Privacy, macOS, light theme">
</p>

**Windows and Linux**

<p align="center">
  <img src="docs/screenshots/win-synth-dark.png" width="49%" alt="Speech, Windows and Linux, dark theme">
  <img src="docs/screenshots/win-synth-light.png" width="49%" alt="Speech, Windows and Linux, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/win-design-dark.png" width="49%" alt="A voice from a description, Windows and Linux, dark theme">
  <img src="docs/screenshots/win-design-light.png" width="49%" alt="A voice from a description, Windows and Linux, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/win-voices-dark.png" width="49%" alt="Voices, Windows and Linux, dark theme">
  <img src="docs/screenshots/win-voices-light.png" width="49%" alt="Voices, Windows and Linux, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/win-convert-dark.png" width="49%" alt="Convert, Windows and Linux, dark theme">
  <img src="docs/screenshots/win-convert-light.png" width="49%" alt="Convert, Windows and Linux, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/win-realtime-dark.png" width="49%" alt="Realtime, Windows and Linux, dark theme">
  <img src="docs/screenshots/win-realtime-light.png" width="49%" alt="Realtime, Windows and Linux, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/win-training-dark.png" width="49%" alt="Training, Windows and Linux, dark theme">
  <img src="docs/screenshots/win-training-light.png" width="49%" alt="Training, Windows and Linux, light theme">
</p>

<p align="center">
  <img src="docs/screenshots/win-models-dark.png" width="49%" alt="Models, Windows and Linux, dark theme">
  <img src="docs/screenshots/win-models-light.png" width="49%" alt="Models, Windows and Linux, light theme">
</p>

</details>

## New in 3.0

- **One recording, any language.** Your voice speaks other languages without the accent of the recording. Native readers for 11
  languages come with the app: English, German, Spanish, French, Italian, Portuguese, Polish, Dutch, Czech, Russian, Ukrainian.
  For other languages the app makes a reader itself, and the quality varies.
- **Windows and Linux.** The same pages, voices and settings as on a Mac, as one file to download.
- **VoxCPM2, a second speech engine:** voices from a description that you hear before you use them, instructions in English or
  Chinese ("whispering, slowly"), an exact copy that continues the sample, playback while it is still speaking.
- **Emotions and pauses** written right in the text, for both engines.
- **Cleaner sound:** noise and hum leave the sample, clicks around phrases are cut out, and the app listens whether a stress
  mark placed by hand was spoken right.
- **For work:** drag a take into another app, media keys, shortcuts, a notification when a long job is done, even loudness for
  Reels and podcasts, subtitles with the time of every word, four plugins.
- **For scripts:** an OpenAI-compatible local API and the `cns` command.

Everything else, and older versions, is in the [changelog](CHANGELOG.md).

<details>
<summary><b>Which speech engine to choose</b></summary>

<br>

| | OmniVoice | VoxCPM2 |
|---|---|---|
| Languages | 600+, Ukrainian among them | 30, no Ukrainian |
| Manner | copies the sample; emotions by tags, sliders | an instruction in English or Chinese; emotions by tags |
| A voice from a description | gender, age, pitch, accent, whisper | free text in English or Chinese |
| Sound | 24 kHz | 48 kHz |
| Video memory, Windows and Linux | about 3 GB | 5.4–6.7 GB measured |
| Memory, Mac | about 3 GB | about 5 GB for the 8-bit model, about 7 GB for the full one, measured |

A cloned voice is a recording, so it works with both engines: nothing has to be cloned twice.

**Time.** Measured on a Mac with 16 GB: a short phrase in the language of the recording takes 5–25 seconds, the same phrase with the
accent removed 25–45 seconds, because it is read by a native speaker first and then put into your voice. Speech with the accent
removed comes at 24 kHz.

On a Mac with 8 or 16 GB start with the 8-bit VoxCPM2.

</details>

<details>
<summary><b>What differs between the systems</b></summary>

<br>

One version number, one interface, two programs: the Mac app is native (Objective-C, AppKit, MLX), the Windows and Linux app is
Python with a web interface in its own window. What is not the same:

| | macOS | Windows | Linux |
|---|---|---|---|
| Convert, Realtime, RVC training, Voice Blender | 16 GB of memory | NVIDIA card recommended | NVIDIA card recommended |
| Plugins run in a sandbox | ✓ system sandbox | — they run with your rights, the app says so before the first run | ✓ with [bubblewrap](https://github.com/containers/bubblewrap) installed |
| Engines run without network and may write only to their folders | ✓ enforced by the system | the engines are told to stay offline | the engines are told to stay offline |
| Where the API key is kept | Keychain | a file in your profile | a file in your profile, readable only by you |

</details>

## Privacy

Voices, recordings, models and history stay on the computer. What goes online, and only when you use it:

| Feature | Goes to | What is sent |
|---|---|---|
| Installing the engine and the models | Hugging Face, GitHub, PyPI, pytorch.org | the names of the files |
| Edge TTS | Microsoft speech servers | the text you want to hear |
| YouTube import | YouTube | the link of the video |
| Search of RVC voices | Hugging Face | the words you type |
| *Article from a link* plugin | the site you name | the link |
| Bridge | Cloudflare | requests of the devices you approved, and the results |

**Data & Privacy** in the app shows where every folder lives. **Offline mode** refuses all of the above. The local API listens on
127.0.0.1, needs a key and is off by default. Engines and weights are pinned to exact versions and checked by SHA-256. RVC models
are opened without running code from them.

**Only clone a voice with the consent of its owner**, and do not pass generated speech off as a real person's.

<details>
<summary><b>Build from source</b></summary>

<br>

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

**Releases.** `tools/check_build.sh` checks everything a Mac can check. Then the *Build* workflow, started by hand
([build.yml](.github/workflows/build.yml)), tests and builds the three apps and publishes them together as `v<version>` with that version's section of the changelog. If one of them fails, nothing is published.

</details>

<details>
<summary><b>Licenses and credits</b></summary>

<br>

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

</details>
