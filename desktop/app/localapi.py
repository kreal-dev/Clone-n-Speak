"""The local API (Sources/cns_api.py) next to the app: started when it is switched on, its requests become tasks here."""
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
import uuid

import jobs as J
import runtime
from store import MOODS, SOURCES, folder, read_json, support, wav_seconds, write_json, without_mood_layer, add_emotion


class LocalApi:
    def __init__(self, app):
        self.app, self.proc, self.state, self.error = app, None, "off", None
        self.lock = threading.Lock()
        self.key_path = os.path.join(support(), "api-key.json")
        self.uploads, self.outputs = folder("api", "uploads"), folder("api", "outputs")
        for d in (self.uploads, self.outputs):  # results are kept for a day
            for f in os.listdir(d):
                p = os.path.join(d, f)
                if os.path.isfile(p) and time.time() - os.path.getmtime(p) > 86400:
                    os.remove(p)
        self.remote = {}  # job id -> {"name", "type"} of the audio it makes
        app.jobs.listeners.append(self._job_changed)
        if app.settings["apiEnabled"]:
            self.start()

    def key(self):
        k = read_json(self.key_path, {}).get("key")
        if not k:
            k = "cns_" + secrets.token_urlsafe(32)
            write_json(self.key_path, {"key": k})
            if os.name != "nt":
                os.chmod(self.key_path, 0o600)
        return k

    def rotate(self):
        write_json(self.key_path, {"key": "cns_" + secrets.token_urlsafe(32)})
        self.apply()

    def view(self):
        return {"state": self.state, "error": self.error, "port": self.app.settings["apiPort"], "key": self.key()}

    def apply(self):
        self.stop()
        if self.app.settings["apiEnabled"]:
            self.start()
        self.app.emit("api", self.view())

    def send(self, msg):
        p = self.proc
        if p is None:
            return
        with self.lock:
            try:
                p.stdin.write(json.dumps(msg) + "\n")
                p.stdin.flush()
            except (OSError, ValueError):
                pass

    def catalog(self):
        a = self.app
        return {"voices": [{"id": v["id"], "name": v["name"], "language": v["language"], "seconds": v["seconds"]} for v in a.voices.all() if v["refText"]],
                "models": {"tts": [{"id": m["id"], "name": m["title"]} for m in a.models.all() if m["path"] and m["kind"] in ("omnivoice", "voxcpm2")
                                   and re.match(r"^[\w.-]+/[\w.-]+$", m["id"])], "rvc": [{"id": m["id"], "name": m["name"]} for m in a.op_rvc_list()]}}

    def catalog_changed(self):
        if self.proc:
            self.send(dict(self.catalog(), op="catalog"))

    def start(self):
        if not self.app.runtime.ready():
            self.state, self.error = "error", "Install the engine on the Setup page first."
            return
        self.state, self.error = "starting", None
        p = self.proc = runtime.popen([runtime.python(), os.path.join(SOURCES, "cns_api.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True, encoding="utf-8")
        threading.Thread(target=self._read, args=(p,), daemon=True).start()
        threading.Thread(target=lambda: [self.app.log(x.rstrip()) for x in p.stderr], daemon=True).start()
        self.send(dict(self.catalog(), op="config", key_sha256=hashlib.sha256(self.key().encode()).hexdigest(), uploads_dir=self.uploads,
                       outputs_dir=self.outputs, port=self.app.settings["apiPort"], devices=self.app.bridge.for_server()))

    def stop(self):
        p, self.proc, self.state = self.proc, None, "off"
        if p and p.poll() is None:
            try:   # asked to quit it closes the tunnel itself
                p.stdin.write('{"op": "quit"}\n')
                p.stdin.close()
                p.wait(3)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                runtime.kill(p)
                p.wait(5)

    def _read(self, p):
        for line in p.stdout:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            op = m.get("op")
            self.app.bridge.message(m)
            if op == "listening":
                self.state = "running"
                self.app.emit("api", self.view())
            elif op == "error" and m.get("code") != "BRIDGE":
                self.state = "error"
                self.error = "This port is taken by another program. Choose another one." if m.get("code") == "EADDRINUSE" or self._taken(m) else m.get("msg")
                self.app.emit("api", self.view())
            elif op == "submit":
                try:
                    self.send({"op": "submitted", "reqId": m["reqId"], "jobId": self._submit(m["kind"], m["params"], m.get("origin") or "api")})
                except Exception as e:
                    self.send({"op": "rejected", "reqId": m.get("reqId"), "error": "rejected: %s" % e})
            elif op == "stop":
                try:
                    self.app.jobs.stop(m["jobId"])
                except ValueError:
                    pass
        if self.proc is p:
            self.proc, self.state = None, "error"
            self.app.emit("api", self.view())

    @staticmethod
    def _taken(m):
        return os.name == "nt" and m.get("msg") == "cannot listen"  # Windows reports its own error number

    def _submit(self, kind, q, origin):
        a = self.app
        if kind == "design":
            out = os.path.join(self.outputs, uuid.uuid4().hex + ".json")
            req = a.design_request(q["description"], q.get("language") or "en", q.get("count") or 3)
            req["out"] = out

            def make(job):
                a.ask(job, dict(req))
                return {"path": out}
            return self._remote(a.jobs.submit("design", q["description"], make, origin=origin, params=q), "json")
        if kind == "synthesize":
            voice, text = q.get("voice"), q["text"]
            engine = q.get("engine") or "omnivoice"
            if q.get("appEngine") and not q.get("engine"):   # an OpenAI model name: the app's engine (Edge is online, never here)
                engine = a.settings["engine"] if a.settings["engine"] in ("voxcpm2", "more") else "omnivoice"
            i, e, p, t, pause = MOODS.get(q.get("mood"), MOODS["neutral"])
            over = {"style": {"intonation": i, "energy": e, "pitch": p, "tone": t, "pauses": pause, "volume": 0}, "speed": q.get("speed") or 1.0}
            req = a.synth_request(text, voice, q.get("language"), engine, over)
            req.pop("emotion", None)   # the request's mood, not the page's
            own = None
            if voice and q.get("mood"):
                own = a.voices.mood_spec(voice, q["mood"], q.get("language"), a.settings["adaptAccent"])
                if own:   # the recording carries the mood
                    req["voice"], req["params"]["style"] = own, without_mood_layer(req["params"]["style"], q["mood"])
            if engine == "omnivoice" and not own:
                add_emotion(req, q.get("mood"))
                if req.get("emotion"):   # tags in the text were seen by synth_request
                    a.emotion_native(req)
            if engine == "voxcpm2":
                req["vox"] = {"mode": q.get("mode") or "clone", "instruction": q.get("instruction") or "", "mood": q.get("mood")}
                req["params"]["style"] = {}
            name, fmt = uuid.uuid4().hex, q.get("format") or "wav"
            if q.get("designedId") and not voice:
                req["design"] = dict(a.design(q["designedId"]), description="", strict=True)
                req.setdefault("vox_model", a.spec("voxcpm2"))
            else:
                req.pop("design", None)   # the page's chosen card belongs to the page
            req["out"] = os.path.join(self.outputs, name + ".wav")

            def run(job):
                res = a.ask(job, dict(req))
                out = {"path": req["out"], "seconds": res["seconds"]}
                if fmt != "wav":
                    import media
                    out["path"] = media.export(req["out"], os.path.join(self.outputs, name + media.FORMATS[fmt][0]), fmt)
                return out
            return self._remote(a.jobs.submit("synth", text, run, origin=origin, params=q), fmt)
        if kind == "clone":
            src = next((os.path.join(self.uploads, f) for f in os.listdir(self.uploads) if f.split(".")[0] == q["uploadId"]), None)
            if not src:
                raise ValueError("unknown upload")
            vid = a.voices.create(q["name"])
            a.op_voices_sample(vid, src)
            asr, omni = a.models.path("asr"), a.models.path("omnivoice")
            text, lang = q.get("ref_text") or "", q.get("language")
            if not text and not asr:
                shutil.rmtree(a.voices.path(vid))
                raise ValueError("send ref_text (Whisper is not installed to transcribe the sample)")
            return self._remote(a.jobs.submit("clone", q["name"], lambda job: dict(a.clone(job, vid, text, lang, False, asr, omni), voice=vid), origin=origin, params=q), None)
        if kind == "convert":
            src = next((os.path.join(self.uploads, f) for f in os.listdir(self.uploads) if f.split(".")[0] == q["uploadId"]), None)
            if not src:
                raise ValueError("unknown upload")
            engine = "rvc" if q.get("model") else "seedvc"
            a.engine_ready(engine)
            model = a.rvc_path(q["model"]) if engine == "rvc" else None
            voice = a.voices.view(q["voice"])["reference"] if engine == "seedvc" else None
            params = q.get("params") or {} if engine == "rvc" else {}

            def turn(job):
                done, _ = a.convert(job, engine, [src], model, voice, params, self.outputs)
                return done[0]
            return self._remote(a.jobs.submit("convert", "API", turn, origin=origin, request={"model": q.get("model")}, params=q), "wav")
        raise ValueError("not available")

    def _remote(self, job, fmt):
        self.remote[job.id] = fmt
        self._job_changed(job)
        return job.id

    def _job_changed(self, job):
        if self.proc is None or job.id not in self.remote:
            return
        fmt = self.remote[job.id]
        s = {"id": job.id, "kind": "synthesize" if job.kind == "synth" else job.kind, "origin": job.origin, "progress": job.value, "status": job.status,
             "state": {"done": "succeeded", "interrupted": "failed"}.get(job.state, job.state)}
        if job.error:
            s["error"] = job.error
        if job.state == "done" and fmt:
            p = job.result["path"]
            s["output"] = {"path": p, "name": os.path.basename(p), "bytes": os.path.getsize(p), "type": {"wav": "audio/wav", "m4a": "audio/mp4", "flac": "audio/flac", "json": "application/json"}[fmt]}
        self.send({"op": "job", "job": s})
