# PyInstaller: the app as one file on Windows, as a folder for the AppImage on Linux (desktop/build.ps1, desktop/build.sh).
# The engines are not inside: the Setup page installs them. Their scripts are, as files the engines' own Python can read.
import glob
import os
import plistlib
import sys

ROOT = os.path.dirname(SPECPATH)
WINDOWS = sys.platform == "win32"
j = lambda *p: os.path.join(ROOT, *p)
with open(j("Sources", "Info.plist"), "rb") as f:
    VERSION = plistlib.load(f)["CFBundleShortVersionString"]

datas = [(p, "Sources") for p in glob.glob(j("Sources", "*.py"))] + [(j("Sources", "Info.plist"), "Sources")]
datas += [(j("Sources", "studio-tone.json"), "Sources"), (j("Sources", "voice-models.json"), "Sources")]
datas += [(p, "Sources/narrators") for p in glob.glob(j("Sources", "narrators", "*"))]
datas += [(p, "desktop/engine") for p in glob.glob(j("desktop", "engine", "*.py"))]
datas += [(j("desktop", "app", f), "desktop/app") for f in ("fetch.py",)]
datas += [(j("desktop", f), "desktop") for f in ("requirements.txt", "requirements-nodeps.txt")]
datas += [(j("desktop", "ui"), "desktop/ui"), (j("Resources", "themes.json"), "Resources"), (j("Resources", "ru.lproj"), "Resources/ru.lproj"),
          (j("docs", "examples", "plugin-gain"), "docs/examples/plugin-gain"), (j("LICENSE"), "."), (j("tools", "cns"), "tools")]
datas += [(p, "docs/examples/included/" + os.path.basename(os.path.dirname(p))) for p in glob.glob(j("docs", "examples", "included", "*", "*.*"))
          if not p.endswith(".pyc")]
app = [os.path.splitext(os.path.basename(p))[0] for p in glob.glob(j("desktop", "app", "*.py"))]
mac = [os.path.splitext(os.path.basename(p))[0] for p in glob.glob(j("Sources", "cns_*.py")) if "realtime" not in p]

a = Analysis([j("desktop", "app", "main.py")], pathex=[j("desktop", "app"), j("desktop", "engine"), j("Sources")], datas=datas,
             hiddenimports=app + mac + ["media", "pro", "vox_engine", "scipy.signal", "scipy.io.wavfile", "soundfile", "sounddevice", "send2trash", "psutil", "certifi"]
             + ([] if WINDOWS else ["webview.platforms.qt", "qtpy", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineCore", "PySide6.QtWebChannel", "PySide6.QtNetwork"]),
             excludes=["torch", "torchaudio", "transformers", "librosa", "numba", "matplotlib", "tkinter", "PIL", "pandas", "sklearn", "IPython", "onnxruntime", "faster_whisper",
                       "tensorboard", "datasets", "pytest", "cns_plugin_example"])
pyz = PYZ(a.pure)
if WINDOWS:
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    nums = tuple(int(x) for x in VERSION.split(".")) + (0,)
    info = VSVersionInfo(ffi=FixedFileInfo(filevers=nums, prodvers=nums), kids=[
        StringFileInfo([StringTable("040904B0", [StringStruct("FileDescription", "Clone'n'Speak"), StringStruct("ProductName", "Clone'n'Speak"),
                                                 StringStruct("FileVersion", VERSION), StringStruct("ProductVersion", VERSION), StringStruct("LegalCopyright", "MIT License")])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])])])
    exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="CloneNSpeak-Windows-v" + VERSION, console=False, icon=j("desktop", "ui", "icon.ico"), version=info, upx=False)
else:
    exe = EXE(pyz, a.scripts, exclude_binaries=True, name="clonenspeak", console=True, upx=False)
    COLLECT(exe, a.binaries, a.datas, name="clonenspeak", upx=False)
