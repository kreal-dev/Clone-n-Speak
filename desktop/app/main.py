"""Clone'n'Speak for Windows and Linux.

    python desktop/app/main.py             the app window (WebView2 on Windows, WebKitGTK or Qt on Linux)
    python desktop/app/main.py --browser   the same interface in the default browser
    python desktop/app/main.py --server    only the server; prints its address

The interface is a page served by this process on 127.0.0.1 at a random port. Nothing else on the computer can use it:
every request needs the key made at start, and the Host header must be the local one (a web page cannot get in by DNS).
"""
import argparse
import http.server
import json
import mimetypes
import os
import socket
import queue
import re
import secrets
import shutil
import sys
import threading
import time
import traceback
import urllib.parse
import uuid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from store import ROOT, WINDOWS, strings, support  # noqa: E402
import notify  # noqa: E402

UI = os.path.join(ROOT, "desktop", "ui")
MAX_UPLOAD = 4 << 30
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("audio/wav", ".wav")
mimetypes.add_type("audio/flac", ".flac")


class Hub:
    """Server-sent events to every open page."""

    def __init__(self):
        self.clients, self.lock = [], threading.Lock()

    def emit(self, kind, data):
        msg = json.dumps({"kind": kind, "data": data}, ensure_ascii=False)
        with self.lock:
            for q in list(self.clients):
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    self.clients.remove(q)

    def join(self):
        q = queue.Queue(maxsize=2000)
        with self.lock:
            self.clients.append(q)
        return q

    def leave(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "CloneNSpeak", ""

    def log_message(self, *a):
        pass

    # ------------------------------------------------------------ checks and answers
    def allowed(self, query):
        if self.headers.get("Host") != "127.0.0.1:%d" % self.server.server_port:
            return False
        origin = self.headers.get("Origin")
        if origin and origin != "http://127.0.0.1:%d" % self.server.server_port:
            return False
        cookie = re.search(r"(?:^|;\s*)cns=([\w-]+)", self.headers.get("Cookie") or "")
        given = (query.get("k") or [cookie.group(1) if cookie else ""])[0]
        return secrets.compare_digest(given, self.server.key)

    def answer(self, code, body, kind="application/json; charset=utf-8", **headers):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, code, data):
        self.answer(code, json.dumps(data, ensure_ascii=False).encode("utf-8"))

    # ------------------------------------------------------------ GET
    def do_GET(self):
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        if not self.allowed(query):
            return self.answer(403, b"forbidden", "text/plain")
        try:
            if url.path == "/":
                with open(os.path.join(UI, "index.html"), "rb") as f:
                    return self.answer(200, f.read(), "text/html; charset=utf-8", Set_Cookie="cns=%s; HttpOnly; SameSite=Strict; Path=/" % self.server.key,
                                       Content_Security_Policy="default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' blob:; frame-ancestors 'none'")
            if url.path == "/api/events":
                return self.events()
            if url.path == "/api/strings":
                return self.json(200, strings(self.server.app.settings.ui_language()))
            if url.path == "/file":
                return self.file(self.server.app.own_file(query["p"][0]), "dl" in query)
            name = os.path.realpath(os.path.join(UI, url.path.lstrip("/")))
            if name.startswith(os.path.realpath(UI) + os.sep) and os.path.isfile(name):
                with open(name, "rb") as f:
                    kind = mimetypes.guess_type(name)[0] or "application/octet-stream"
                    return self.answer(200, f.read(), kind + ("; charset=utf-8" if kind.startswith("text/") else ""))
            self.answer(404, b"not found", "text/plain")
        except (ConnectionError, TimeoutError):
            pass
        except (ValueError, KeyError, OSError) as e:
            self.answer(404, str(e).encode("utf-8"), "text/plain; charset=utf-8")

    def events(self):
        q = self.server.hub.join()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        try:
            while True:
                try:
                    msg = "data: %s\n\n" % q.get(timeout=15)
                except queue.Empty:
                    msg = ": still here\n\n"
                self.wfile.write(msg.encode("utf-8"))
                self.wfile.flush()
        except (ConnectionError, TimeoutError, ValueError):
            pass
        finally:
            self.server.hub.leave(q)

    def file(self, path, download):
        size = os.path.getsize(path)
        start, end, code = 0, size - 1, 200
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
        if m and (m.group(1) or m.group(2)) and size:
            if m.group(1):
                start, end = int(m.group(1)), min(int(m.group(2) or size - 1), size - 1)
            else:
                start = max(0, size - int(m.group(2)))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", "bytes */%d" % size)
                self.send_header("Content-Length", "0")
                return self.end_headers()
            code = 206
        self.send_response(code)
        self.send_header("Content-Type", mimetypes.guess_type(path)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if code == 206:
            self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        if download:
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(os.path.basename(path)))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                part = f.read(min(1 << 16, left))
                if not part:
                    break
                self.wfile.write(part)
                left -= len(part)

    # ------------------------------------------------------------ POST
    def do_POST(self):
        url = urllib.parse.urlsplit(self.path)
        query = urllib.parse.parse_qs(url.query)
        length = int(self.headers.get("Content-Length") or 0)
        if not self.allowed(query) or not self.headers.get("X-CNS"):  # a header a foreign page cannot send without asking
            self.close_connection = True
            return self.answer(403, b"forbidden", "text/plain")
        if url.path == "/api/upload":
            return self.upload(query, length)
        if url.path != "/api/call" or length > 16 << 20:
            self.close_connection = True
            return self.answer(404, b"not found", "text/plain")
        try:
            req = json.loads(self.rfile.read(length))
            op = req.pop("op")
            self.json(200, {"ok": True, "data": self.server.app.call(op, req)})
        except Exception as e:
            if not isinstance(e, ValueError):
                self.server.app.log(traceback.format_exc())
            self.json(200, {"ok": False, "error": str(e) or type(e).__name__, "code": getattr(e, "code", None)})

    def upload(self, query, length):
        """The body is the file; answers with where it was put (the app's tmp folder)."""
        if not 0 < length <= MAX_UPLOAD:
            self.close_connection = True
            return self.json(200, {"ok": False, "error": "The file is empty."})
        name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "-", (query.get("name") or ["file"])[0])[-120:]
        d = os.path.join(self.server.app.tmp, "up-" + uuid.uuid4().hex[:8])
        os.makedirs(d)
        path, left = os.path.join(d, name), length
        with open(path, "wb") as f:
            while left > 0:
                part = self.rfile.read(min(1 << 20, left))
                if not part:
                    break
                f.write(part)
                left -= len(part)
        if left:
            shutil.rmtree(d, ignore_errors=True)
            return
        self.json(200, {"ok": True, "data": path})


class Server(http.server.ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"   # on Windows it would let another program take the same port

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

    daemon_threads = True

    def __init__(self, port=0):
        from actions import Actions
        self.key, self.hub = secrets.token_urlsafe(24), Hub()
        self.app = Actions(self.hub.emit)
        super().__init__(("127.0.0.1", port), Handler)
        self.url = "http://127.0.0.1:%d/?k=%s" % (self.server_port, self.key)

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


def has_webview2():
    """Windows 11 has it; an old Windows 10 may not, and then the page opens in the browser."""
    import winreg
    key = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    for root, path in ((winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\WOW6432Node\\"), (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE\\"), (winreg.HKEY_CURRENT_USER, "Software\\")):
        try:
            with winreg.OpenKey(root, path + key) as k:
                if winreg.QueryValueEx(k, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


INSTANCE = lambda: os.path.join(support(), "instance.json")  # noqa: E731


def show_running(page=None):
    """The app is open already: brings its window forward, on `page` if given. False when nobody answers."""
    import http.client
    try:
        with open(INSTANCE(), encoding="utf-8") as f:
            d = json.load(f)
        c = http.client.HTTPConnection("127.0.0.1", int(d["port"]), timeout=3)
        c.request("POST", "/api/call?k=" + d["key"], json.dumps({"op": "window.show", "page": page}), {"X-CNS": "1", "Content-Type": "application/json"})
        return json.loads(c.getresponse().read()).get("ok") is True
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        return False


SELFTEST = """
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms)), errors = [];
  addEventListener('error', e => errors.push(String(e.message)));
  addEventListener('unhandledrejection', e => errors.push(String(e.reason)));
  for (let i = 0; i < 100 && !document.querySelector('.pages button'); i++) await wait(100);
  const pages = [];
  for (const b of document.querySelectorAll('.pages button')) { b.click(); await wait(400); pages.push([location.hash.slice(1), (document.querySelector('#main h1') || document.getElementById('main')).textContent.slice(0, 40)]); }
  await fetch('/api/call', { method: 'POST', headers: { 'X-CNS': '1' }, body: JSON.stringify({ op: 'selftest.report', pages, errors, agent: navigator.userAgent }) });
})()"""


def open_window(server, selftest=False):
    """The app window; False when this system has no web view for it."""
    if not WINDOWS:
        os.environ.setdefault("QT_API", "pyside6")
        os.environ.setdefault("PYWEBVIEW_GUI", "qt")
    try:
        import webview
    except ImportError:
        return False
    if WINDOWS and not has_webview2():
        print("No WebView2 on this Windows: opening the browser instead.", file=sys.stderr)
        return False
    s = server.app.settings
    size = s["window"] if isinstance(s["window"], dict) else {}
    webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
    w = webview.create_window("Clone'n'Speak", server.url, width=max(900, size.get("w") or 1240), height=max(600, size.get("h") or 860),
                              min_size=(900, 600), background_color="#1c1c1e", text_select=True)
    server.app.window = w

    def closing():
        app = server.app
        n, on = len(app.jobs.active()), s["apiEnabled"] or app.bridge.state in ("starting", "running")
        # the question is in the page: the system's one has two answers, and there is a third, to go on working minimised
        if not app.quitting and (n or on) and server.hub.clients:
            app.emit("closing", {"tasks": n, "api": bool(on)})
            threading.Timer(0.1, app.op_window_show).start()   # not from here: this is the window's own thread
            return False
        if app.wiped:
            return True
        try:
            s.update({"window": {"w": int(w.width), "h": int(w.height)}})
        except Exception:
            pass
        return True
    w.events.closing += closing
    w.events.minimized += lambda: server.app.op_window_focus(False)   # a minimised window may not tell its page
    if selftest:
        w.events.loaded += lambda: w.run_js(SELFTEST) and None
        server.app.on_report = server.app.quit
        t = threading.Timer(float(os.environ.get("CNS_SELFTEST_SECONDS") or 240), server.app.quit)
        t.daemon = True
        t.start()
    try:
        webview.start(icon=os.path.join(UI, "icon.ico" if WINDOWS else "icon.png"), private_mode=False, storage_path=os.path.join(support(), "webview"))
        return True
    except Exception as e:
        print("No app window (%s): opening the browser instead." % e, file=sys.stderr)
        server.app.window = None
        return False


def main():
    a = argparse.ArgumentParser(description="Clone'n'Speak")
    a.add_argument("--browser", action="store_true", help="open in the default browser instead of the app window")
    a.add_argument("--server", action="store_true", help="start only the server and print its address")
    a.add_argument("--port", type=int, default=0)
    a.add_argument("--selftest", metavar="FILE", help="open the window, visit every page, write what happened to FILE and quit (for the build)")
    a.add_argument("link", nargs="?", help="a clonenspeak:<page> link (a click on a system notice)")
    links = [x for x in sys.argv[1:] if x.startswith("clonenspeak:")]
    args = a.parse_args(links[:1] if links else None)   # a link comes from outside: nothing beside it is taken as an option
    page = notify.link_page(args.link)
    os.makedirs(support(), exist_ok=True)
    if sys.stdout is None or sys.stderr is None:  # started by pythonw: no console to write to
        sys.stdout = sys.stderr = open(os.path.join(support(), "app.log"), "w", encoding="utf-8", buffering=1)
    if WINDOWS:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Kreal.CloneNSpeak")
    if not args.server and not args.selftest and show_running(page):
        return
    server = Server(args.port)
    if page:
        server.url += "#" + page
    if not args.selftest:
        with open(INSTANCE(), "w", encoding="utf-8") as f:
            json.dump({"port": server.server_port, "key": server.key}, f)
        if not WINDOWS:
            os.chmod(INSTANCE(), 0o600)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if args.selftest:
        opened = open_window(server, True)
        report = dict(server.app.report or {}, window=opened)
        with open(args.selftest, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        server.app.shutdown()
        os._exit(0 if opened and len(report.get("pages") or []) >= 14 and all(t for _, t in report["pages"]) and not report["errors"] else 1)
    try:
        if args.server or args.browser or not open_window(server):
            print(server.url, flush=True)
            if not args.server:
                import webbrowser
                webbrowser.open(server.url)
            server.app.done.wait()
    except KeyboardInterrupt:
        pass
    finally:
        server.app.shutdown()
        try:
            os.remove(INSTANCE())
        except OSError:
            pass
        if server.app.wiped:
            sweep_rest(server.app)


def sweep_rest(app):
    """What was in use while the window was open: its web storage, and the log of a start without a console."""
    if getattr(sys.stdout, "name", None) == os.path.join(support(), "app.log"):
        sys.stdout.close()
        sys.stdout = sys.stderr = open(os.devnull, "w")
    for _ in range(10):   # the web view lets go of its files a moment after the window
        if not app.sweep(("webview", "app.log")):
            break
        time.sleep(0.5)


if __name__ == "__main__":
    main()
