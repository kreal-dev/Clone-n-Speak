"""Plugins on Windows and Linux: Sources/cns_plugins.py (manifest, install, inputs) with a runner for these systems.

On Linux a plugin runs under bubblewrap when it is installed and works: it sees its own folder, its data folder, the files
given to it and the system libraries, nothing else, and the network only when allowed. On Windows there is no sandbox yet: a
plugin runs with the user's own rights, and the page says so before the first run.
"""
import json
import os
import shutil
import subprocess
import threading
import time

import cns_plugin_relay as relay
import cns_plugins as P
import jobs as J
import runtime
from store import SOURCES, WINDOWS, folder, read_json, support, wav_seconds, write_json


class Plugins:
    def __init__(self, app):
        self.app, self.root = app, folder("plugins")
        self.trust_path = os.path.join(support(), "plugins.json")
        self._bwrap = None

    def path(self, pid):
        import re
        p = os.path.join(self.root, str(pid))
        if not re.match(P.ID_RE, str(pid)) or not os.path.isdir(p):
            raise ValueError("Unknown plugin")
        return p

    def sandbox(self):
        """'bwrap' when it is installed and the system lets it start (some forbid user namespaces), else 'none'."""
        if self._bwrap is None:
            exe = None if WINDOWS else shutil.which("bwrap")
            try:
                ok = exe and subprocess.run([exe, "--unshare-all", "--ro-bind", "/", "/", "true"], capture_output=True, timeout=10).returncode == 0
            except (OSError, subprocess.SubprocessError):
                ok = False
            self._bwrap = exe if ok else ""
        return "bwrap" if self._bwrap else "none"

    def view(self):
        trusted, out = read_json(self.trust_path, {}), []
        for p in P.list_plugins(self.root):
            m, t = p.get("manifest"), trusted.get(p["dir_id"]) or {}
            base = {"id": p["dir_id"], "folder": p["folder"], "error": p.get("error"), "name": p["dir_id"], "version": "", "author": "", "description": "",
                    "actions": [], "permissions": [], "trusted": False, "changed": False, "network": False}
            if m:
                same = not P.needs_trust(t.get("digest"), p["digest"])
                base.update({k: m[k] for k in ("name", "version", "author", "description", "actions", "permissions")}, trusted=same,
                            changed=bool(t.get("digest")) and not same, network=same and bool(t.get("network")))
            out.append(base)
        return out

    def install(self, src):
        if os.path.isfile(src):
            src = os.path.dirname(src)
        return P.install(src, self.root)

    def trust(self, pid, on, network):
        t = read_json(self.trust_path, {})
        if on:
            t[pid] = {"digest": P.folder_digest(self.path(pid)), "network": network}
        else:
            t.pop(pid, None)
        write_json(self.trust_path, t)

    # ------------------------------------------------------------ run
    def prepare(self, pid, action, inputs, offline):
        path = self.path(pid)
        m = P.load_manifest(path)
        act = next((a for a in m["actions"] if a["id"] == action), None)
        if act is None:
            raise ValueError("Unknown action")
        t = read_json(self.trust_path, {}).get(pid) or {}
        if P.needs_trust(t.get("digest"), P.folder_digest(path)):
            raise ValueError("Allow this plugin first.")
        values = P.validate_inputs(act, inputs or {})
        files = []
        for i in act["inputs"]:
            if i["type"] == "audio" and values.get(i["name"]):
                f = os.path.realpath(values[i["name"]])
                if not os.path.isfile(f):
                    raise ValueError("The file is not there any more.")
                values[i["name"]] = f
                files.append(f)
        return {"id": pid, "path": path, "action": action, "values": values, "files": files, "timeout": m["timeout_s"], "title": "%s · %s" % (m["name"], act["label"]),
                "network": "network" in m["permissions"] and bool(t.get("network")) and not offline}

    def command(self, s, work, data):
        host = os.path.join(SOURCES, "cns_plugin_host.py")
        run = [runtime.python(), host, "--plugin", s["path"], "--action", s["action"]]
        if self.sandbox() == "none":
            return run
        ro = [p for p in ("/usr", "/lib", "/lib64", "/lib32", "/bin", "/sbin", "/etc/ld.so.cache", "/etc/alternatives", "/etc/fonts") if os.path.exists(p)]
        if s["network"]:
            ro += [p for p in ("/etc/resolv.conf", "/etc/hosts", "/etc/nsswitch.conf", "/etc/ssl", "/etc/ca-certificates", "/etc/pki", "/run/systemd/resolve") if os.path.exists(p)]
        py = os.path.dirname(os.path.dirname(run[0]))
        # the Python the environment was made from, under every name the links on the way use
        bases, at = [os.path.dirname(os.path.dirname(os.path.realpath(run[0])))], run[0]
        while os.path.islink(at):
            at = os.path.normpath(os.path.join(os.path.dirname(at), os.readlink(at)))
            bases.append(os.path.dirname(os.path.dirname(at)))
        ro += [py] + bases + [s["path"]] + [os.path.join(SOURCES, f) for f in ("cns_plugin_host.py", "cns_plugins.py", "cns_proto.py")] + s["files"]
        cmd = [self._bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
        cmd += ["--share-net"] if s["network"] else []
        for p in dict.fromkeys(ro):
            cmd += ["--ro-bind", p, p]
        for p in (work, data):
            cmd += ["--bind", p, p]
        return cmd + ["--chdir", work, "--"] + run

    def run(self, job, s):
        work, data = self.app.work_dir("plugin"), folder("plugins-data", s["id"])
        env = P.build_env(os.environ, work, data)
        env.update(OV_OFFLINE="0" if s["network"] else "1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1", TEMP=work, TMP=work)
        if WINDOWS:
            env.update({k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS") if k in os.environ}, USERPROFILE=data,
                       PATH=os.pathsep.join([os.path.join(os.environ["SYSTEMROOT"], "System32"), os.environ["SYSTEMROOT"]]))
        p = runtime.popen(self.command(s, work, data), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=work)
        job.on_stop(lambda: runtime.kill(p))
        late = threading.Timer(s["timeout"], lambda: (setattr(p, "late", True), runtime.kill(p)))
        late.daemon = True
        late.start()

        def drain():
            for raw in p.stderr:
                job.log(raw.decode("utf-8", "replace").rstrip()[:2000])
        err = threading.Thread(target=drain, daemon=True)
        err.start()
        result = error = None
        try:
            p.stdin.write((json.dumps({"inputs": s["values"], "work_dir": work}) + "\n").encode())
            p.stdin.close()
        except OSError:
            pass
        try:
            while True:
                raw = p.stdout.readline(relay.MAX_LINE + 1)
                if not raw:
                    break
                try:
                    ev = json.loads(raw)
                except (ValueError, RecursionError):
                    continue
                e, why = relay.sanitize(ev, work) if isinstance(ev, dict) else (None, "not an event")   # paths outside the work folder are dropped
                if e is None:
                    job.log("Dropped a plugin event (%s)" % why)
                elif e["event"] == "status":
                    job.say(e["msg"])
                elif e["event"] == "progress":
                    job.progress(e["value"])
                elif e["event"] == "log":
                    job.log(e["line"])
                elif e["event"] == "error":
                    error = e["msg"]
                elif e["event"] == "result":
                    result = e["data"]
            p.wait()
        finally:
            late.cancel()
            runtime.kill(p)
        err.join(1)
        job.check()
        if getattr(p, "late", False):
            raise J.EngineError("The plugin ran longer than %d seconds and was stopped" % s["timeout"])
        if error or result is None:
            raise J.EngineError(error or "The plugin ended with exit code %d" % p.returncode)
        out = [{"path": f, "name": os.path.basename(f), "seconds": round(wav_seconds(f), 2) or None if f.lower().endswith((".wav", ".flac", ".mp3", ".ogg")) else None}
               for f in result["outputs"]]
        return {"outputs": out, "text": result.get("text"), "path": out[0]["path"] if out else None, "elapsed": round(time.time() - job.started, 1)}
