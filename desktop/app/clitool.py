"""The cns command on Windows and Linux (the Mac app links its bundled copy, Sources/OVCLI.m). A copy of tools/cns is
kept in the app's folder and started by the engine's Python: the built app unpacks itself into a temporary folder."""
import os
import shutil
import sys

from store import ROOT, SOURCES, folder

MARK = "Clone'n'Speak cns launcher"


def launcher(windows=None):
    """Windows: a folder that is on every user's PATH already. Linux: ~/.local/bin, as on a Mac."""
    if sys.platform == "win32" if windows is None else windows:
        local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~/AppData/Local")
        return os.path.join(local, "Microsoft", "WindowsApps", "cns.cmd")
    return os.path.expanduser("~/.local/bin/cns")


def state(windows=None):
    """installed | missing | foreign (something else is named cns there)."""
    try:
        with open(launcher(windows), "rb") as f:
            return "installed" if MARK.encode() in f.read(4096) else "foreign"
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "foreign"


def script(python, target, windows):
    if not windows:
        quote = lambda s: "'%s'" % s.replace("'", "'\\''")  # noqa: E731
        return "#!/bin/sh\n# %s\nexec %s %s \"$@\"\n" % (MARK, quote(python), quote(target))
    def cmd(path):   # a variable keeps the file in plain letters whatever the user's name is
        for name in ("LOCALAPPDATA", "USERPROFILE"):
            base = os.environ.get(name)
            if base and path.startswith(base + os.sep):
                return "%%%s%%%s" % (name, path[len(base):].replace("%", "%%"))
        return path.replace("%", "%%")
    line = '"%s" -X utf8 "%s" %%*\r\n' % (cmd(python), cmd(target))
    page = "" if line.isascii() else "chcp 65001 >nul\r\n"   # cmd reads the file in the old code page otherwise
    return "@echo off\r\nrem %s\r\n%s%s" % (MARK, page, line)


def copy():
    home = folder("cns")
    shutil.copyfile(os.path.join(ROOT, "tools", "cns"), os.path.join(home, "cns.py"))
    shutil.copyfile(os.path.join(SOURCES, "Info.plist"), os.path.join(home, "Info.plist"))
    return home


def refresh():
    """At the app's start: an installed command is as new as the app (on a Mac the link does that)."""
    if state() == "installed":
        try:
            copy()
        except OSError:
            pass


def install(python, windows=None):
    windows = sys.platform == "win32" if windows is None else windows
    path = launcher(windows)
    if state(windows) == "foreign":
        raise ValueError("Another program named cns is already there. It was left alone.")
    home = copy()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(script(python, os.path.join(home, "cns.py"), windows))
    if not windows:
        os.chmod(path, 0o755)


def view(windows=None):
    path = launcher(windows)
    on_path = os.path.dirname(path) in os.environ.get("PATH", "").split(os.pathsep)
    return {"state": state(windows), "path": path, "onPath": on_path}
