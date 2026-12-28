"""The engine process and the queue of tasks shown on the Jobs page."""
import collections
import json
import os
import re
import subprocess
import threading
import time
import traceback
import uuid

import models
import runtime
from store import ENGINE, SOURCES, folder, read_json, support, write_json

NO_WINDOW = models.NO_WINDOW


calling = threading.local()   # the arguments of the request being answered (actions.call)
SECRET = re.compile("key|token|secret|password|consent|sha|cookie|authorization", re.I)


def parameters(args):
    """What the Details of a task may show: no secrets, nothing empty, long texts as their length."""
    out = {}
    for k, v in (args or {}).items():
        if SECRET.search(k) or k.startswith("_") or v is None or v == "" or v == [] or v == {}:
            continue
        if isinstance(v, dict):
            v = parameters(v)
        elif isinstance(v, str) and len(v) > 300:
            v = {"chars": len(v)}
        out[k] = v
    return out


class Stopped(Exception):
    pass


class EngineError(RuntimeError):
    pass


def engine_env(settings, lang):
    """The environment of every engine process."""
    env = dict(os.environ, OV_LANG=lang, CNS_SOURCES=SOURCES, CNS_DEVICE=settings["device"], CNS_BIN_DIR=folder("bin"),
               HF_HUB_CACHE=models.hub_cache(settings), HF_HUB_DISABLE_TELEMETRY="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               TOKENIZERS_PARALLELISM="false")
    env.pop("PYTHONDONTWRITEBYTECODE", None)   # compiled libraries must be kept: they load several times faster
    if settings["offline"]:
        env.update(OV_OFFLINE="1", HF_HUB_OFFLINE="1")
    return env


class Engine:
    """worker_torch.py: started on the first request, stopped when idle, killed by Stop."""

    def __init__(self, settings, lang, on_state, on_log):
        self.settings, self.lang, self.on_state, self.on_log = settings, lang, on_state, on_log
        self.proc, self.busy, self.last, self.count = None, False, time.time(), 0
        self.memory, self.loaded = {}, None
        self.lock = threading.Lock()
        threading.Thread(target=self._idle, daemon=True).start()

    def _start(self):
        self.proc = runtime.popen([runtime.python(), os.path.join(ENGINE, "worker_torch.py")], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                                     env=engine_env(self.settings, self.lang()), cwd=support())
        p = self.proc

        def drain():
            for line in p.stderr:
                self.on_log(line.rstrip())
        threading.Thread(target=drain, daemon=True).start()

    def request(self, req, on_event=lambda e: None):
        with self.lock:
            self.busy = True
            try:
                if self.proc is None or self.proc.poll() is not None:
                    self.loaded = None
                    self._start()
                self.count += 1
                rid, p = self.count, self.proc
                try:
                    p.stdin.write(json.dumps(dict(req, id=rid)) + "\n")
                    p.stdin.flush()
                except OSError:
                    raise EngineError("The speech engine stopped. Try again; details are in the log.")
                for line in p.stdout:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if e.get("id") not in (None, rid):
                        continue
                    kind = e.get("event")
                    if kind == "result":
                        return e.get("data") or {}
                    if kind == "error":
                        err = EngineError(str(e.get("msg") or "The task failed."))
                        err.code = e.get("code")
                        raise err
                    if kind == "memory":
                        self.memory = {k: e.get(k) for k in ("active", "peak", "free", "total")}
                        self.on_state()
                    elif kind == "model_loaded":
                        self.loaded = {"engine": e.get("engine"), "device": e.get("device")}
                        self.on_state()
                    on_event(e)
                raise EngineError("The speech engine stopped. Try again; details are in the log.")
            finally:
                self.busy, self.last = False, time.time()

    def kill(self):
        p, self.proc, self.loaded, self.memory = self.proc, None, None, {}
        if p and p.poll() is None:
            runtime.kill(p)
            p.wait(10)
        self.on_state()

    def _idle(self):
        while True:
            time.sleep(15)
            minutes = self.settings["idleUnloadMinutes"]
            if self.proc and not self.busy and minutes > 0 and time.time() - self.last > minutes * 60:
                self.kill()


ACTIVE = ("queued", "running")


class Job:
    def __init__(self, owner, kind, title, lane, run, request=None, origin="app"):
        self.id, self.kind, self.title, self.lane = uuid.uuid4().hex, kind, title[:200], lane
        self.owner, self.run, self.request, self.origin = owner, run, request, origin
        self.state, self.value, self.status, self.error, self.result = "queued", None, "", None, None
        self.created, self.started, self.finished = time.time(), None, None
        self.lines, self.extra, self.params = collections.deque(maxlen=400), {}, {}
        self._stop, self._hooks, self._sent = threading.Event(), [], 0.0

    # called from the running task
    def progress(self, value, **extra):
        self.value = max(0.0, min(1.0, float(value)))
        self.extra.update(extra)
        if time.time() - self._sent > 0.12:
            self._sent = time.time()
            self.owner.changed(self)

    def say(self, status):
        self.status = str(status)
        self.log(self.status)
        self.owner.changed(self)

    def log(self, line):
        self.lines.append(time.strftime("%H:%M:%S ") + str(line))

    def note(self, **extra):
        self.extra.update(extra)
        self.owner.changed(self)

    def check(self):
        if self._stop.is_set():
            raise Stopped()

    def on_stop(self, fn):
        self._hooks.append(fn)
        if self._stop.is_set():
            fn()

    def view(self, full=False):
        v = {"id": self.id, "kind": self.kind, "title": self.title, "state": self.state, "progress": self.value, "status": self.status,
             "error": self.error, "created": self.created, "started": self.started, "finished": self.finished, "origin": self.origin,
             "request": self.request, "extra": self.extra, "result": self.result, "canRetry": self.run is not None and self.state not in ACTIVE}
        if full:
            v["log"], v["params"] = list(self.lines), self.params
        return v


class Jobs:
    """Lanes run side by side; tasks of one lane one after another ("engine" and "train" share the graphics card)."""

    def __init__(self, emit):
        self.emit, self.items, self.lock = emit, {}, threading.RLock()
        self.queues, self.listeners = {}, []
        self.snapshot = dict              # what voice folders were called when a task was made (Voices.snapshot)
        self.dir = folder("jobs")
        for f in sorted(os.listdir(self.dir)):
            d = read_json(os.path.join(self.dir, f), None) if f.endswith(".json") else None
            if not isinstance(d, dict) or "id" not in d:
                continue
            j = Job(self, d.get("kind", "synth"), d.get("title", ""), None, None, origin=d.get("origin", "app"))
            j.id, j.state = d["id"], "interrupted" if d.get("state") in ACTIVE else d.get("state", "failed")
            j.value, j.status, j.error, j.result = d.get("progress"), d.get("status", ""), d.get("error"), d.get("result")
            j.created, j.started, j.finished = d.get("created", 0), d.get("started"), d.get("finished")
            j.lines.extend(d.get("log") or [])
            j.params = d.get("params") or {}
            self.items[j.id] = j

    def submit(self, kind, title, run, lane="engine", request=None, origin="app", then=None, params=None, folders=None):
        j = Job(self, kind, title, lane, run, request, origin)
        j.folders = self.snapshot() if folders is None else folders
        j.params = parameters(getattr(calling, "args", None) if params is None else params)
        j.then = then
        with self.lock:
            if sum(1 for x in self.items.values() if x.state in ACTIVE) >= 200:
                raise RuntimeError("Too many tasks are waiting.")
            self.items[j.id] = j
            q = self.queues.get(lane)
            if q is None:
                q = self.queues[lane] = collections.deque()
                threading.Thread(target=self._lane, args=(q,), daemon=True, name="lane-" + lane).start()
            q.append(j)
        self.changed(j)
        return j

    def _lane(self, q):
        while True:
            if not q:
                time.sleep(0.03)
                continue
            j = q.popleft()
            if j.state == "queued":
                self._run(j)

    def _run(self, j):
        j.state, j.started = "running", time.time()
        self.changed(j)
        try:
            j.check()
            j.result = j.run(j) or {}
            j.state, j.value = "done", 1.0
        except Stopped:
            j.state = "stopped"
        except Exception as e:
            if j._stop.is_set():
                j.state = "stopped"
            else:
                j.state, j.error = "failed", str(e) or type(e).__name__
                j.log(j.error)
                if not isinstance(e, EngineError):
                    traceback.print_exc()
        j.finished = time.time()
        self.changed(j, save=True)
        if getattr(j, "then", None):
            try:
                j.then(j)
            except Exception:
                traceback.print_exc()

    def changed(self, j, save=False):
        if save:
            try:
                write_json(os.path.join(self.dir, "%d-%s.json" % (int(j.created), j.id)), j.view(full=True))
            except OSError:  # a full disk: the task is done all the same
                traceback.print_exc()
        self.emit("job", j.view())
        for fn in self.listeners:
            try:
                fn(j)
            except Exception:  # a side job that fails must not stop the lane: every later task would wait for ever
                traceback.print_exc()

    def get(self, jid):
        j = self.items.get(jid)
        if not j:
            raise ValueError("Unknown task")
        return j

    def stop(self, jid):
        j = self.get(jid)
        if j.state not in ACTIVE:
            return
        j._stop.set()
        if j.state == "queued":
            j.state, j.finished = "stopped", time.time()
            self.changed(j, save=True)
            return
        for fn in list(j._hooks):
            try:
                fn()
            except Exception:
                traceback.print_exc()

    def retry(self, jid):
        j = self.get(jid)
        if j.run is None or j.state in ACTIVE:
            raise ValueError("This task cannot be started again.")
        return self.submit(j.kind, j.title, j.run, j.lane, j.request, j.origin, getattr(j, "then", None), j.params, j.folders)

    def remove(self, ids):
        with self.lock:
            for jid in ids:
                j = self.items.get(jid)
                if j and j.state not in ACTIVE:
                    self.items.pop(jid)
                    p = os.path.join(self.dir, "%d-%s.json" % (int(j.created), j.id))
                    if os.path.isfile(p):
                        os.remove(p)
        self.emit("jobs", None)

    def view(self):
        return [j.view() for j in sorted(self.items.values(), key=lambda j: j.created, reverse=True)[:200]]

    def active(self):
        return [j for j in self.items.values() if j.state in ACTIVE]
