"""Plugins on Windows and Linux: Sources/cns_plugins.py (manifest, install, inputs) with a runner for these systems.

On Linux a plugin runs under bubblewrap when it is installed and works: it sees its own folder, its data folder, the files
given to it and the system libraries, nothing else, and the network only when allowed. On Windows there is no sandbox yet: a
plugin runs with the user's own rights, and the page says so before the first run.
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time

import cns_plugin_relay as relay
import cns_plugins as P
import jobs as J
import runtime
from store import History, SOURCES, WINDOWS, folder, read_json, support, wav_seconds, write_json


class Plugins:
    def __init__(self, app):
        self.app, self.root = app, folder("plugins")
        self.trust_path = os.path.join(support(), "plugins.json")
        self._bwrap = None
        self.bundle = os.path.join(os.path.dirname(SOURCES), "docs", "examples", "included")
        self.marks_path = os.path.join(support(), "plugins-included.json")   # id -> checksum of the copy the app added
        self._included, self._lock = None, threading.RLock()

    # ------------------------------------------------------------ the plugins that come with the app
    def included(self, again=False):
        """cns_plugins.included(); once per start it also replaces the untouched copies after an app update."""
        with self._lock:
            if self._included is None or again:
                marks = read_json(self.marks_path, {})
                found, trusted = P.included(self.bundle, self.root, marks), read_json(self.trust_path, {})
                for i in (i for i in found if i["updated"]):
                    t = trusted.get(i["id"])
                    if t and t.get("digest") == marks.get(i["id"]):   # agreed to the old one: the new one is the app's too
                        t["digest"] = i["digest"]
                    marks[i["id"]] = i["digest"]
                if any(i["updated"] for i in found):
                    write_json(self.marks_path, marks)
                    write_json(self.trust_path, trusted)
                self._included = found
            return self._included

    def add(self, pid, network):
        """One press: install the included plugin, trust it and turn plugins on."""
        with self._lock:
            item = next((i for i in self.included(True) if i["id"] == pid), None)
            if item is None or item["state"] in ("other", "changed"):
                raise ValueError("Another plugin with this name is installed. Remove it first.")
            if item["state"] == "absent":
                P.install(item["source"], self.root)
            write_json(self.marks_path, dict(read_json(self.marks_path, {}), **{pid: item["digest"]}))
            if not self.app.settings["pluginsEnabled"]:   # nothing of someone else's starts working again by this press
                ours = {i["id"] for i in self.included(True) if i["state"] == "added"}
                write_json(self.trust_path, {k: v for k, v in read_json(self.trust_path, {}).items() if k in ours})
            self.trust(pid, True, network and "network" in item["manifest"]["permissions"])
            self.app.settings.update({"pluginsEnabled": True})
            self.included(True)

    def forget(self, pid):
        marks = read_json(self.marks_path, {})
        if marks.pop(pid, None):
            write_json(self.marks_path, marks)
        self._included = None

    def shelf(self):
        return [{"id": i["id"], "name": i["manifest"]["name"], "description": i["manifest"]["description"], "state": i["state"],
                 "permissions": i["manifest"]["permissions"]} for i in self.included()]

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
        ours = {i["id"] for i in self.included(True) if i["state"] == "added"}
        trusted, out = read_json(self.trust_path, {}), []
        for p in P.list_plugins(self.root):
            m, t = p.get("manifest"), trusted.get(p["dir_id"]) or {}
            base = {"id": p["dir_id"], "folder": p["folder"], "error": p.get("error"), "name": p["dir_id"], "version": "", "author": "", "description": "",
                    "actions": [], "permissions": [], "trusted": False, "changed": False, "network": False,
                    "included": p["dir_id"] in ours}
            if m:
                same = not P.needs_trust(t.get("digest"), p["digest"])
                base.update({k: m[k] for k in ("name", "version", "author", "description", "actions", "permissions")}, trusted=same,
                            changed=bool(t.get("digest")) and not same, network=same and bool(t.get("network")))
            out.append(base)
        return out

    def install_dropped(self, files):
        """A folder dropped on the page arrives as uploads: [[path inside the folder, uploaded file], ...]."""
        tmp = os.path.realpath(self.app.tmp)
        made = tempfile.mkdtemp(prefix="drop-", dir=tmp)
        try:
            for rel, up in files:
                parts, up = str(rel).replace("\\", "/").split("/"), os.path.realpath(str(up))
                if any(x in ("", ".", "..") or ":" in x for x in parts) or not up.startswith(tmp + os.sep):
                    raise ValueError("This file could not be read.")
                dst = os.path.join(made, *parts)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copyfile(up, dst)
            return P.install(made, self.root)
        finally:
            shutil.rmtree(made, ignore_errors=True)

    def check_on(self):
        if not self.app.settings["pluginsEnabled"]:
            raise ValueError("Plugins are switched off.")

    def install(self, src):
        if isinstance(src, list):
            return self.install_dropped(src)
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
        self.check_on()
        path = self.path(pid)
        m = P.load_manifest(path)
        act = next((a for a in m["actions"] if a["id"] == action), None)
        if act is None:
            raise ValueError("Unknown action")
        t = read_json(self.trust_path, {}).get(pid) or {}
        if P.needs_trust(t.get("digest"), P.folder_digest(path)):
            raise ValueError("Allow this plugin first.")
        values = P.validate_inputs(act, inputs or {})
        def real(f):
            f = os.path.realpath(f)
            if not os.path.isfile(f):
                raise ValueError("The file is not there any more.")
            return f
        for i in act["inputs"]:
            name = i["name"]
            if i["type"] == "audio" and values.get(name):
                values[name] = real(values[name])
            elif i["type"] == "files":
                values[name] = [self.take(dict(x, path=real(x["path"]))) for x in values[name]]
        files = P.input_paths(act, values)
        return {"id": pid, "path": path, "action": action, "values": values, "files": files, "timeout": m["timeout_s"], "title": "%s · %s" % (m["name"], act["label"]),
                "network": "network" in m["permissions"] and bool(t.get("network")) and not offline}

    def take(self, item):
        """A file of the history comes with its text, voice and date."""
        m = History(self.app.settings).meta(item["path"])
        if m.get("text"):
            date = m.get("date")
            item.update(text=str(m["text"])[:2000], voice=str(m.get("voice") or ""), date=date.strftime("%Y-%m-%d") if hasattr(date, "strftime") else "")
        return item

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
        self.check_on()   # a task that waited, or Retry: the switch and the trust may have changed since
        if P.needs_trust((read_json(self.trust_path, {}).get(s["id"]) or {}).get("digest"), P.folder_digest(s["path"])):
            raise ValueError("Allow this plugin first.")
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
        out = [{"path": f, "name": os.path.relpath(f, os.path.realpath(work)).replace(os.sep, "/"), "seconds": round(wav_seconds(f), 2) or None if f.lower().endswith((".wav", ".flac", ".mp3", ".ogg")) else None}
               for f in result["outputs"]]
        return {"outputs": out, "text": result.get("text"), "path": out[0]["path"] if out else None, "elapsed": round(time.time() - job.started, 1)}
