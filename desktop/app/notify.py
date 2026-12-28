"""The system's notice about long work that ended while the window is not in front (as Sources/OVNotify.m on a Mac):
speech over 30 s, a batch, training, a model download. Windows: a toast through PowerShell; Linux: notify-send or gdbus.
Nothing to install. A click opens the window on the page of that work: on Windows through the clonenspeak: link the app
registers for this user (in HKCU, beside the name the toast needs), on Linux by waiting for notify-send's answer (gdbus
and an old notify-send cannot say that the notice was clicked)."""
import os
import shutil
import subprocess
import sys
import threading

LONG_SPEECH = 30
AUMID = "Kreal.CloneNSpeak"   # main.py gives the process the same one
SCHEME = "clonenspeak"
PAGES = ("synth", "jobs", "voices", "training", "models")   # a link from outside can open these and nothing else
TOAST = r"""
$ErrorActionPreference = 'Stop'
[void][Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$x.DocumentElement.SetAttribute('launch', $env:CNS_NOTICE_LINK)
$x.DocumentElement.SetAttribute('activationType', 'protocol')
$t = $x.GetElementsByTagName('text')
[void]$t.Item(0).AppendChild($x.CreateTextNode($env:CNS_NOTICE_TITLE))
[void]$t.Item(1).AppendChild($x.CreateTextNode($env:CNS_NOTICE_BODY))
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('""" + AUMID + """').Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


def judge(kind, state, seconds, active, name, error):
    """(title, body, page to open) with the texts in English, or None when there is nothing to say."""
    if active or state not in ("done", "failed"):
        return None
    ok = state == "done"
    if kind == "synth":
        if seconds <= LONG_SPEECH:
            return None
        title, page = "Speech is ready" if ok else "Speech failed", "synth"
    elif kind == "batch":
        title, page = "Batch is ready" if ok else "Batch failed", "jobs"
    elif kind == "train":
        title = "Training is finished" if ok else "Training failed"
        page = "training" if name.endswith(" · RVC") or " · " not in name else "voices"   # a language is taught on Voices
    elif kind == "download":
        title, page = "Model downloaded" if ok else "Model download failed", "models"
    else:
        return None
    return title, "%s: %s" % (name, error) if not ok and error else name, page


def link_page(link):
    """The page of a clonenspeak: link, or None."""
    page = str(link or "")[len(SCHEME) + 1:].strip("/") if str(link or "").startswith(SCHEME + ":") else ""
    return page if page in PAGES else None


def command(title, body, page="synth", platform=None, click=True):
    """(argv, extra environment) that shows the notice on this system; None when it has nothing to show it with.
    click: ask notify-send to wait and print "default" when the notice is clicked."""
    platform = platform or sys.platform
    if platform == "win32":
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", TOAST], {
            "CNS_NOTICE_TITLE": title, "CNS_NOTICE_BODY": body, "CNS_NOTICE_LINK": "%s:%s" % (SCHEME, page)}
    markup = body.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")   # notification servers read markup
    if shutil.which("notify-send"):
        return ["notify-send", "--app-name=Clone'n'Speak"] + (["--action=default=Open", "--wait"] if click else []) + ["--", title, markup], {}
    if shutil.which("gdbus"):
        quoted = lambda s: "'%s'" % s.replace("\\", "\\\\").replace("'", "\\'")  # noqa: E731
        return ["gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path", "/org/freedesktop/Notifications",
                "--method", "org.freedesktop.Notifications.Notify", quoted("Clone'n'Speak"), "0", "''", quoted(title), quoted(markup), "[]", "{}", "-1"], {}
    return None


def opener():
    """The command line Windows runs for a clonenspeak: link."""
    exe = sys.executable
    if not getattr(sys, "frozen", False):
        w = os.path.join(os.path.dirname(exe), "pythonw.exe")
        return '"%s" "%s" "%%1"' % (w if os.path.isfile(w) else exe, os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py"))
    return '"%s" "%%1"' % exe


def register():
    """Windows shows toasts only of a program it knows by name, and opens it on a click through its own kind of link."""
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\AppUserModelId" + "\\" + AUMID) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, "Clone'n'Speak")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Software\\Classes\\" + SCHEME) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:Clone'n'Speak")
        winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
        with winreg.CreateKey(k, r"shell\open\command") as c:
            winreg.SetValueEx(c, "", 0, winreg.REG_SZ, opener())


def post(title, body, page="synth", env=None, log=lambda line: None, clicked=lambda page: None):
    """Shows the notice without holding up the task that ended. clicked(page): the user clicked it (Linux; on Windows the
    link starts the app again, which hands the page to the running one)."""
    def show(click):
        found = command(title, body, page, click=click)
        if not found:
            log("No notification program on this system.")
            return None
        argv, extra = found
        flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}   # no console window
        return subprocess.run(argv, env=dict(env or os.environ, **extra), capture_output=True, timeout=600, **flags)

    def run():
        try:
            if sys.platform == "win32":
                register()
            r = show(True)
            if r is not None and r.returncode and sys.platform != "win32":
                r = show(False)   # an older notify-send does not know --action
            if r is None:
                return
            if r.returncode:
                log("Notification: %s" % r.stderr.decode("utf-8", "replace")[-300:])
            elif sys.platform != "win32" and r.stdout.strip() == b"default":
                clicked(page)
        except subprocess.TimeoutExpired:
            pass   # nobody clicked it
        except (OSError, subprocess.SubprocessError) as e:
            log("Notification: %s" % e)
    threading.Thread(target=run, daemon=True).start()
