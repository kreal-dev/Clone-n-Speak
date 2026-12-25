"""Bridge: the local API from a phone, through a temporary Cloudflare address (as OVBridge.m does on a Mac).

Never starts by itself. The tunnel program (cloudflared) is a pinned version checked by its SHA-256 before every start; the API
server owns it. A device that asks to connect is shown with a code and gets access only when the user allows it here; its token
is never seen by this app, only the token's hash is kept.
"""
import os
import platform
import re
import threading
import time

from store import WINDOWS, folder, read_json, write_json

VERSION = "2026.11.1"
PIN = {   # sha256 published by GitHub for the release files
    "windows": ("cloudflared-windows-amd64.exe", "341deda3db5ec498a0482254d6c38c0b7cf01a30c37bb5dd95d2216d08955e35", 55483112),
    "linux": ("cloudflared-linux-amd64", "97bb3b02d23a5980fc9c15a1a270e692da1923f103f920d5b16d4931d5ab55e7", 40346301),
    "linux-arm": ("cloudflared-linux-arm64", "b155cec3e48e489cfb8e5c602769fb8c771083018d8881d68b4d18a791567c5a", 37818397),
}
STARTING_HOST = "bridge-starting.invalid"   # until the address is known; nobody can reach it
ADDRESS = re.compile(r"(?:^|[\s|(\"'<\[])https://([a-z0-9]+(?:-[a-z0-9]+)+\.trycloudflare\.com)(?=$|[\s/|)\"',>\]}])")
HEX = re.compile(r"^[0-9a-f]{64}$")


class Bridge:
    def __init__(self, app):
        self.app, self.root = app, folder("bridge")
        self.state, self.status, self.url, self.error, self.pair = "off", "", None, None, None
        self.waiting, self.own_api, self.run = [], False, 0
        self.name, self.sha, self.size = PIN["windows" if WINDOWS else "linux-arm" if platform.machine() in ("aarch64", "arm64") else "linux"]
        self.exe = os.path.join(self.root, "cloudflared-%s%s" % (VERSION, ".exe" if WINDOWS else ""))
        self.devices_path = os.path.join(self.root, "devices.json")
        self.devices = [d for d in read_json(self.devices_path, {}).get("devices", []) if isinstance(d, dict) and HEX.match(str(d.get("token_sha256")))]

    def view(self):
        return {"state": self.state, "status": self.status, "url": self.url, "error": self.error, "helper": self.helper(), "helperBytes": self.size,
                "consent": self.app.settings["bridgeConsent"], "devices": [{k: d.get(k) for k in ("id", "name", "created", "seen")} for d in self.devices], "pair": self.pair}

    def helper(self):
        return os.path.isfile(self.exe) and os.path.getsize(self.exe) == self.size

    def changed(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.app.emit("bridge", self.view())

    def for_server(self):
        return [{k: d[k] for k in ("id", "name", "token_sha256")} for d in self.devices]

    def save(self):
        write_json(self.devices_path, {"devices": self.devices})
        if not WINDOWS:
            os.chmod(self.devices_path, 0o600)

    # ------------------------------------------------------------ start
    def start(self):
        if self.state in ("starting", "running"):
            return
        self.run += 1
        self.changed(state="starting", status="Starting tunnel…", url=None, error=None, pair=None)
        threading.Thread(target=self._start, args=(self.run,), daemon=True).start()

    def _start(self, run):
        try:
            if not self.helper():
                self._download(run)
            api = self.app.api
            if api.proc is None:
                self.own_api = True
                api.start()
            for _ in range(100):
                if api.state != "starting":
                    break
                time.sleep(0.1)
            if api.state != "running":
                raise RuntimeError(api.error or "The API server did not start.")
            if run != self.run:
                return
            api.send({"op": "bridge", "host": STARTING_HOST})   # it answers "listening" with a port: message() goes on from there
            for _ in range(400):
                time.sleep(0.1)
                if run != self.run or self.state != "starting":
                    return
            raise RuntimeError("Bridge could not open the tunnel. Check your internet connection and try again.")
        except Exception as e:
            if run == self.run:
                self.stop(str(e))

    def _download(self, run):
        import cns_engines as eng
        last = [-1]

        def on(event, value=0.0, **_):
            if run != self.run:
                raise RuntimeError("stopped")
            if int(value * 100) != last[0]:
                last[0] = int(value * 100)
                self.changed(status="Downloading helper %d %%" % last[0])
        on("progress", 0.0)
        eng.download("https://github.com/cloudflare/cloudflared/releases/download/%s/%s" % (VERSION, self.name), self.exe, self.sha, self.size, on)
        if not WINDOWS:
            os.chmod(self.exe, 0o700)
        for f in os.listdir(self.root):   # older versions go
            if f.startswith("cloudflared-") and os.path.join(self.root, f) != self.exe:
                os.remove(os.path.join(self.root, f))
        self.changed(status="Starting tunnel…")

    # ------------------------------------------------------------ messages of the API server
    def message(self, m):
        op = m.get("op")
        if op == "listening" and m.get("bridgePort") and self.state == "starting":
            home, config = folder("bridge", "home"), os.path.join(self.root, "tunnel.yml")
            open(config, "w").close()
            self.app.api.send({"op": "tunnel_start", "path": self.exe, "sha256": self.sha, "config": config, "home": home, "cwd": self.root})
        elif op == "tunnel_line" and self.state == "starting":
            found = ADDRESS.search(str(m.get("line")))
            if found:
                self.app.api.send({"op": "bridge", "host": found.group(1)})
                self.changed(state="running", status="Running", url="https://" + found.group(1))
        elif op == "tunnel_exit" and self.state in ("starting", "running"):
            self.stop("The tunnel stopped. Start Bridge again." if self.state == "running" else "Bridge could not open the tunnel. Check your internet connection and try again.")
        elif op == "tunnel_error" and self.state in ("starting", "running"):
            if m.get("code") in ("hash", "unsafe_file") and os.path.isfile(self.exe):
                os.remove(self.exe)
                return self.stop("Bridge helper integrity verification failed")
            self.stop("The tunnel program did not start.")
        elif op == "error" and m.get("code") == "BRIDGE":
            self.stop("Bridge could not open its listener.")
        elif op == "pair_request" and self.state == "running":
            p = {"id": m.get("pairId"), "name": str(m.get("name"))[:200], "code": str(m.get("code")), "until": time.time() + 120}
            if len(self.waiting) < 8:
                self.waiting.append(p)
                self._next()
        elif op == "device_added" and HEX.match(str(m.get("token_sha256"))) and not any(d["id"] == m.get("id") for d in self.devices):
            self.devices.append({"id": m["id"], "name": str(m.get("name") or "Device")[:200], "created": int(time.time()), "seen": None, "token_sha256": m["token_sha256"]})
            self.save()
            self.changed()
        elif op == "device_seen":
            for d in self.devices:
                if d["id"] == m.get("id") and time.time() - (d.get("seen") or 0) > 30:
                    d["seen"] = int(time.time())
                    self.save()
                    self.changed()

    def _next(self):
        self.waiting = [p for p in self.waiting if p["until"] > time.time()]
        if self.pair is None and self.waiting:
            p = self.waiting.pop(0)
            self.changed(pair={k: p[k] for k in ("id", "name", "code")})
            t = threading.Timer(p["until"] - time.time(), lambda: self.decide(p["id"], False))   # not answered in time: refused
            t.daemon = True
            t.start()

    def decide(self, pid, ok):
        if not self.pair or self.pair["id"] != pid:
            return
        self.app.api.send({"op": "pair_decision", "pairId": pid, "approve": ok and self.state == "running"})
        self.changed(pair=None)
        self._next()

    def revoke(self, did):
        self.devices = [d for d in self.devices if d["id"] != did]
        self.save()
        self.app.api.send({"op": "revoke", "deviceId": did})
        for j in self.app.jobs.active():
            if j.origin == "bridge:" + str(did):
                self.app.jobs.stop(j.id)
        self.changed()

    def stop(self, error=None):
        if self.state == "off" and not error:
            return
        self.run += 1
        self.app.api.send({"op": "bridge", "host": None})   # ends the tunnel, then the listener
        self.waiting = []
        self.changed(state="error" if error else "off", status="", url=None, error=error, pair=None)
        if self.own_api and not self.app.settings["apiEnabled"]:
            time.sleep(0.5)
            self.app.api.stop()
            self.app.emit("api", self.app.api.view())
        self.own_api = False
