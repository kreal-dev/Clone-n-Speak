#!/usr/bin/env python3
"""Release notes for a version: its CHANGELOG.md section plus the install instructions.

  tools/release_notes.py 1.0.1 > notes.md      exits with an error when the changelog has no "## 1.0.1" section

The release workflow calls this, so a version can only be published once its changes are written down.
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent

FOOTER = """### Install

| System | File | First launch |
| --- | --- | --- |
| macOS 13+, Apple Silicon | `CloneNSpeak-macOS-v{version}.dmg` | Drag the app onto Applications, then double-click **Allow Clone'n'Speak to open** (not notarized). |
| Windows 10/11, 64-bit | `CloneNSpeak-Windows-v{version}.exe` | One file, run it. SmartScreen: **More info → Run anyway** (not signed). |
| Linux, x86-64 | `CloneNSpeak-Linux-v{version}-x86_64.AppImage` | `chmod +x` it, then run it. |

Setup opens first: it installs the engine and downloads the models you choose. Voices, settings and models from earlier versions are kept.

On a Mac by hand: `xattr -dr com.apple.quarantine "/Applications/Clone'n'Speak.app"`, or System Settings → Privacy & Security → **Open Anyway**.

---

**По-русски.** Скачайте файл для своей системы:

- **macOS:** перетащите приложение в «Программы» и дважды щёлкните **Allow Clone'n'Speak to open** в образе диска. Или «Системные настройки» → «Конфиденциальность и безопасность» → «Всё равно открыть».
- **Windows:** один файл, просто запустите. Если вмешается SmartScreen — «Подробнее» → «Выполнить в любом случае».
- **Linux:** сделайте файл исполняемым (`chmod +x`) и запустите.

Сначала откроется «Подготовка»: приложение поставит движок и скачает выбранные модели.
"""


def section(changelog, version):
    """Text under "## <version>" up to the next "## " heading, or None."""
    m = re.search(rf"^## {re.escape(version)}[ \t]*\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not m or not m.group(1).strip():
        return None
    # GitHub shows every newline of a release body as a line break: undo the changelog's hard wrapping
    return re.sub(r"\n[ \t]+(?![ \t]|[-*+] |\d+\. )", " ", m.group(1).strip())


def notes(version, changelog=None):
    if changelog is None:
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    body = section(changelog, version)
    if body is None:
        raise SystemExit(f"CHANGELOG.md has no \"## {version}\" section — describe the release there first")
    return f"{body}\n\n{FOOTER.format(version=version)}"


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.stdout.write(notes(sys.argv[1].lstrip("v")))
