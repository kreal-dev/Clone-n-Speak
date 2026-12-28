"""The voice workbench of the app: engines, RVC models, Convert, Voice Blender, Realtime, RVC training, YouTube, plugins and
the bridge. A part of Actions (actions.py): every op_<group>_<what> answers POST /api/call."""
import json
import os
import re
import shutil
import threading
import time
import urllib.parse
import uuid

import jobs as J
import runtime
from store import ENGINE, SOURCES, folder, outputs, read_json, support, trash, wav_seconds, write_json

import pro
import cns_core as core
import cns_net

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
RVC_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")


class Studio:
    # ------------------------------------------------------------ engines
    def engines_root(self):
        p = os.environ.get("CNS_ENGINES_ROOT") or os.path.join(support(), "engines")
        os.makedirs(p, exist_ok=True)
        return p

    def rvc_dir(self):
        return folder("rvc", "models")

    def pro_env(self, work=None):
        """Folders the engine scripts may read models from and write to."""
        roots = [self.engines_root(), self.rvc_dir(), outputs(self.settings), self.tmp]
        return dict(J.engine_env(self.settings, self.settings.ui_language()), CNS_ENGINES_ROOT=self.engines_root(), CNS_RVC_MODELS=self.rvc_dir(),
                    CNS_ALLOWED_ROOTS=os.pathsep.join(roots))

    def pro(self, job, what, command, request, on_event=None):
        return self.script(job, [os.path.join(ENGINE, "pro.py"), what, command], request, env=self.pro_env(), on_event=on_event)

    def work_dir(self, name):
        d = os.path.join(self.tmp, "%s-%s" % (name, uuid.uuid4().hex[:8]))
        os.makedirs(d)
        return d

    def op_engines_list(self):
        return pro.status(self.engines_root())

    def engine_ready(self, cid):
        if not self.runtime.ready():
            raise ValueError("Install the engine on the Setup page first.")
        if pro.state(self.engines_root(), cid) != "ready":
            raise ValueError("This needs %s: install it on the Models page." % pro.component(cid)["title"])

    def op_engines_install(self, id):
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        title = pro.component(id)["title"]
        if any(j.kind == "install" and j.request == id for j in self.jobs.active()):
            return None

        def run(job):
            def progress(v):
                job.check()
                job.progress(v)
            try:
                pro.install(self.engines_root(), id, job.say, progress)
            finally:
                self.emit("engines", self.op_engines_list())
            return {"id": id}
        return self.jobs.submit("install", title, run, lane="install", request=id).id

    def op_engines_remove(self, id):
        if any(j.kind in ("convert", "train", "install") for j in self.jobs.active()) or self.realtime.state != "idle":
            raise ValueError("A task is using the engines. Wait until it is finished.")
        pro.remove(self.engines_root(), id)
        self.emit("engines", self.op_engines_list())

    # ------------------------------------------------------------ the environment (Setup)
    def op_runtime_install(self, cpu=False):
        if any(j.kind == "install" and j.request == "runtime" for j in self.jobs.active()):
            return None
        # a new user's setup brings Seed-VC too, unless it was unticked; someone with a voice or a recording is left alone
        new = not self.voices.all() and not self.history.all()

        def run(job):
            done = self.runtime.install(job, bool(cpu))
            if new and self.settings["setupAccent"] and not self.settings["offline"] and pro.state(self.engines_root(), "seedvc") != "ready":
                self.op_engines_install("seedvc")
            return done
        return self.jobs.submit("install", "Speech engine (Python + PyTorch)", run, lane="install", request="runtime").id

    def op_runtime_view(self):
        return self.runtime.view()

    # ------------------------------------------------------------ RVC voice models
    def rvc_path(self, mid):
        if not RVC_ID.match(str(mid or "")) or not os.path.isfile(os.path.join(self.rvc_dir(), mid, "meta.json")):
            raise ValueError("The voice model was not found. Import it again on the Models page.")
        return os.path.join(self.rvc_dir(), mid)

    def op_rvc_list(self):
        out = []
        for d in os.listdir(self.rvc_dir()):
            p = os.path.join(self.rvc_dir(), d)
            m = read_json(os.path.join(p, "meta.json"), None) if RVC_ID.match(d) else None
            if not m:
                continue
            i = m.get("info") or {}
            files = [f for f in os.listdir(p) if f.endswith((".pth", ".index"))]
            out.append({"id": d, "name": m.get("name") or d, "path": p, "sampleRate": i.get("sample_rate"), "epoch": m.get("epoch") or i.get("epochs"),
                        "hasIndex": any(f.endswith(".index") for f in files), "pitch": i.get("f0", True), "version": i.get("version"),
                        "size": sum(os.path.getsize(os.path.join(p, f)) for f in files), "sha256": m.get("sha256"), "source": m.get("source_url"),
                        "created": m.get("imported_at"), "trained": bool(m.get("trained"))})
        return sorted(out, key=lambda m: -(m["created"] or 0))

    def _rvc_changed(self):
        self.emit("rvc", self.op_rvc_list())
        self.api.catalog_changed()

    def _rvc_import(self, job, name, pth=None, index=None, archive=None, source=None, **extra):
        res = self.pro(job, "rvc", "import", {"name": name, "pth": pth, "index": index, "zip": archive, "source_url": source})
        meta = os.path.join(self.rvc_dir(), res["id"], "meta.json")
        if extra:
            write_json(meta, dict(read_json(meta, {}), **extra))
        self._rvc_changed()
        return {"id": res["id"], "name": read_json(meta, {}).get("name"), "already": res["already"]}

    def op_rvc_import(self, paths, name=None):
        self.engine_ready("rvc")
        by = lambda ext: [p for p in paths if p.lower().endswith(ext)]  # noqa: E731
        zips, pths, idx = by(".zip"), by(".pth"), by(".index")
        if not zips and not pths:
            raise ValueError("Choose a .pth file (and its .index) or a .zip.")
        todo = [(z, None, z) for z in zips]
        for p in pths:   # the index named like the model, else the only one there is
            stem = os.path.splitext(os.path.basename(p))[0].lower()
            i = next((x for x in idx if stem in os.path.basename(x).lower()), idx[0] if len(idx) == 1 and len(pths) == 1 else None)
            todo.append((p, i, None))

        def run(job):
            res = None
            for n, (p, i, z) in enumerate(todo):
                title = (name if len(todo) == 1 else None) or os.path.splitext(os.path.basename(p))[0]
                job.say("Checking the voice model…")
                res = self._rvc_import(job, title, None if z else p, i, z)
                job.progress((n + 1) / len(todo))
            return res
        return self.jobs.submit("convert", os.path.basename(todo[0][0]), run, lane="models").id

    def op_rvc_fetch(self, url, index=None, name=None):
        self.engine_ready("rvc")
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        host = (urllib.parse.urlsplit(url.strip()).hostname or "").lower()
        if host in ("drive.google.com", "docs.google.com", "drive.usercontent.google.com", "mega.nz", "mediafire.com", "www.mediafire.com"):
            raise ValueError("Google Drive and similar share pages aren’t supported. Download the file in your browser and use Import instead.")
        title = name or urllib.parse.unquote(os.path.splitext(os.path.basename(urllib.parse.urlsplit(url).path))[0]) or "voice"

        def run(job):
            work = self.work_dir("rvc")
            try:
                got = self.pro(job, "rvc", "fetch", {"url": url, "work_dir": work, "explicit_download": True})
                idx = self.pro(job, "rvc", "fetch", {"url": index, "work_dir": work, "explicit_download": True})["path"] if index else None
                job.say("Checking the voice model…")
                z = got["path"] if got["kind"] == "zip" else None
                return self._rvc_import(job, title, None if z else got["path"], idx, z, got.get("source_url"))
            finally:
                shutil.rmtree(work, ignore_errors=True)
        return self.jobs.submit("download", title, run, lane="models", request=url).id

    def op_rvc_search(self, query):
        """Voice models on Hugging Face: only the words go there."""
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        q = str(query).strip()[:100]
        if not q:
            raise ValueError("Type what to look for, for example “rvc”.")
        base = (self.settings["hfEndpoint"] or "https://huggingface.co").rstrip("/")
        import urllib.request
        try:
            req = urllib.request.Request("%s/api/models?search=%s&limit=20&full=true" % (base, urllib.parse.quote(q)), headers={"User-Agent": "Clone-n-Speak"})
            import cns_engines
            with cns_engines._default_opener(req) as r:
                data = json.loads(r.read(20 << 20))
        except Exception as e:
            raise ValueError("Couldn’t reach Hugging Face: %s" % e)
        out = []
        for m in data if isinstance(data, list) else []:
            repo = str(m.get("id") or "")
            names = [s.get("rfilename") for s in m.get("siblings") or [] if isinstance(s, dict)]
            names = [n for n in names if isinstance(n, str) and ".." not in n and "\\" not in n and not n.startswith("/") and len(n) < 300]
            pth = sorted(n for n in names if n.lower().endswith(".pth") and not re.match(r"^[gd]_\d+\.pth$", n.split("/")[-1], re.I))
            if not pth or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
                continue
            here = pth[0].rpartition("/")[0]
            idx = sorted((n for n in names if n.lower().endswith(".index") and n.rpartition("/")[0] == here), key=lambda n: (not n.split("/")[-1].startswith("added"), n))
            link = lambda n: "%s/%s/resolve/main/%s" % (base, repo, urllib.parse.quote(n))  # noqa: E731
            lic = next((t[8:] for t in m.get("tags") or [] if isinstance(t, str) and t.startswith("license:")), None)
            out.append({"repo": repo, "downloads": m.get("downloads") or 0, "likes": m.get("likes") or 0, "license": lic, "files": len(pth),
                        "url": link(pth[0]), "index": link(idx[0]) if idx else None, "name": os.path.splitext(pth[0].split("/")[-1])[0]})
        return out

    def op_rvc_rename(self, id, name):
        p = os.path.join(self.rvc_path(id), "meta.json")
        if not str(name).strip():
            raise ValueError("Give it a name.")
        write_json(p, dict(read_json(p, {}), name=str(name).strip()[:120]))
        self._rvc_changed()

    def op_rvc_delete(self, id):
        p = self.rvc_path(id)
        if self.realtime.state != "idle" and self.realtime.model == id or any(j.kind == "convert" and isinstance(j.request, dict) and j.request.get("model") == id for j in self.jobs.active()):
            raise ValueError("This voice is in use by a running task.")
        trash(p)
        self._rvc_changed()

    def op_rvc_check(self, id):
        p = self.rvc_path(id)
        return self.jobs.submit("tools", read_json(os.path.join(p, "meta.json"), {}).get("name") or id, lambda job: self.pro(job, "rvc", "info", {"model": p}), lane="models").id

    def op_rvc_blend(self, a, b, ratio, name):
        self.engine_ready("rvc")
        pa, pb = self.rvc_path(a), self.rvc_path(b)
        if a == b:
            raise ValueError("Pick two different voices.")
        if not str(name).strip():
            raise ValueError("Name the new voice.")

        def run(job):
            work = self.work_dir("blend")
            try:
                res = self.pro(job, "rvc", "blend", {"model_a": pa, "model_b": pb, "ratio": float(ratio), "name": str(name).strip(), "work_dir": work})
            finally:
                shutil.rmtree(work, ignore_errors=True)
            self._rvc_changed()
            return {"id": res["id"], "name": str(name).strip()}
        return self.jobs.submit("convert", str(name), run, lane="models").id

    def op_rvc_preview(self, id, path):
        """A new blend heard before it is kept: the first 5 seconds of a test recording through it."""
        self.engine_ready("rvc")
        src = self.rvc_path(id)
        try:
            wav, sr = core.read_audio(path, max_seconds=5400)
        except Exception:
            raise ValueError("This recording can’t be read. Choose another file.")
        d = os.path.join(self.tmp, "blend-" + uuid.uuid4().hex[:8])
        os.makedirs(d)
        cut = os.path.join(d, "test.wav")
        core.write_audio(cut, wav[: int(sr * 5)], sr)

        def run(job):
            done, _ = self.convert(job, "rvc", [cut], src, None, {"index_rate": 0}, d)
            return {"path": done[0]["path"], "source": cut}
        return self.jobs.submit("convert", "Hear the blend", run, request={"engine": "rvc", "model": id}).id

    # ------------------------------------------------------------ Convert
    def _room(self, job, need_gb):
        """The speech model leaves the graphics card when a conversion would not fit next to it."""
        if self.engine.proc and not self.engine.busy:
            free = self.op_hardware().get("vram_free")
            if free is not None and free < need_gb:
                job.log("The speech model was unloaded to free video memory.")
                self.engine.kill()

    def convert(self, job, engine, paths, model, voice, params, out_dir):
        """[{path, seconds, name}], [{input, error}]"""
        work = self.work_dir("convert")
        try:
            if engine == "rvc":
                self._room(job, 3.5)
                req = dict(params, inputs=paths, model=model, outputs_dir=out_dir, work_dir=work)
                res = self.pro(job, "rvc", "batch", req)
                done, failed = res["outputs"], res.get("failed") or []
            else:
                self._room(job, 5)
                done, failed = [], []
                for i, p in enumerate(paths):
                    job.check()
                    try:
                        done += self.pro(job, "seedvc", "convert", dict(params, input=p, target=voice, engines_root=self.engines_root(), outputs_dir=out_dir,
                                                                        work_dir=os.path.join(work, str(i))))["outputs"]
                    except J.EngineError as e:
                        failed.append({"input": p, "error": str(e)})
                    job.progress((i + 1) / len(paths))
                if not done:
                    raise J.EngineError(failed[0]["error"])
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return [{"path": p, "seconds": round(wav_seconds(p), 2), "name": os.path.basename(p)} for p in done], failed

    def op_convert_start(self, engine, paths, model=None, voice=None, params=None):
        if engine not in ("rvc", "seedvc"):
            raise ValueError("Unknown engine")
        self.engine_ready(engine)
        paths = [p for p in paths or [] if os.path.isfile(p)]
        if not paths:
            raise ValueError("Choose a recording to convert.")
        if len(paths) > 200:
            raise ValueError("Convert at most %d files at a time." % 200)
        src = self.rvc_path(model) if engine == "rvc" else None
        target = None
        if engine == "seedvc":
            target = self.voices.view(voice)["reference"]
            if not target:
                raise ValueError("No sample yet.")
        params = {k: v for k, v in (params or {}).items() if k in (
            ("pitch", "index_rate", "volume_envelope", "protect", "f0_method", "autotune", "formant", "cleanup", "export_format") if engine == "rvc" else
            ("steps", "cfg_rate", "length_adjust"))}
        out_dir = os.path.join(outputs(self.settings), "Converted")
        os.makedirs(out_dir, exist_ok=True)

        def run(job):
            t0 = time.time()
            done, failed = self.convert(job, engine, paths, src, target, params, out_dir)
            return {"outputs": done, "failed": failed, "elapsed": round(time.time() - t0, 1), "path": done[0]["path"] if len(done) == 1 else out_dir}
        title = os.path.basename(paths[0]) + ("" if len(paths) == 1 else " + %d" % (len(paths) - 1))
        return self.jobs.submit("convert", title, run, request={"engine": engine, "model": model, "voice": voice}).id

    # ------------------------------------------------------------ Separation into stems
    def op_stems_start(self, path, model, stems="all", fmt="wav"):
        cid = "stems-" + str(model)
        self.engine_ready(cid)
        if not os.path.isfile(path):
            raise ValueError("The file is not there any more.")
        out = os.path.join(outputs(self.settings), "Separated")
        os.makedirs(out, exist_ok=True)

        def run(job):
            work = self.work_dir("stems")
            try:
                self._room(job, 5)
                res = self.pro(job, "stems", "separate", {"input": path, "model": model, "stems": stems, "output_format": fmt, "engines_root": self.engines_root(),
                                                          "outputs_dir": out, "work_dir": work})
            finally:
                shutil.rmtree(work, ignore_errors=True)
            made = [{"path": p, "seconds": round(wav_seconds(p), 2), "name": os.path.basename(p),
                     "stem": next((s for s in ("vocals", "instrumental", "drums", "bass", "other", "dry", "reverb") if re.search(r"_%s( \(\d+\))?\.\w+$" % s, p)), "")} for p in res["outputs"]]
            return {"outputs": made, "path": out}
        return self.jobs.submit("separate", os.path.basename(path), run, request={"stems": model}).id

    # ------------------------------------------------------------ Realtime
    def op_realtime_devices(self):
        if not self.runtime.ready():
            return {"inputs": [], "outputs": []}
        return self.script(None, [os.path.join(ENGINE, "realtime.py"), "devices"], {}, env=self.pro_env())

    def op_realtime_start(self, model, **req):
        self.engine_ready("rvc")
        self.realtime.start(model, dict(req, model=self.rvc_path(model)))

    def op_realtime_set(self, values):
        self.realtime.send({"set": values})

    def op_realtime_stop(self):
        self.realtime.stop()

    # ------------------------------------------------------------ RVC training
    def training_dir(self, name=None):
        root = os.path.join(self.engines_root(), "training")
        if name is None:
            return root
        if not NAME.match(str(name)) or name == "mute":
            raise ValueError("Use only letters, numbers, - and _ in the voice name (up to 64 characters).")
        return os.path.join(root, name)

    def op_rvctrain_list(self):
        root, out = self.training_dir(), []
        for d in os.listdir(root) if os.path.isdir(root) else []:
            p, info = os.path.join(root, d), read_json(os.path.join(root, d, "clonenspeak.json"), None)
            if info is None or not NAME.match(d):
                continue
            files = os.listdir(p)
            ep = [int(m.group(1)) for m in (re.match(r".+_(\d+)e_\d+s\.pth$", f) for f in files) if m]
            out.append({"name": d, "epochs": max(ep, default=0), "sampleRate": info.get("sample_rate"), "path": p, "created": info.get("created"),
                        "resumable": any(f.startswith("G_") for f in files) and any(f.startswith("D_") for f in files),
                        "size": sum(os.path.getsize(os.path.join(b, f)) for b, _, fs in os.walk(p) for f in fs),
                        "exported": info.get("model") if info.get("model") and os.path.isdir(os.path.join(self.rvc_dir(), info["model"])) else None})
        return sorted(out, key=lambda t: -(t["created"] or 0))

    def op_rvctrain_check(self, paths):
        files = self._recordings(paths)

        def run(job):
            d = self.work_dir("dataset")
            try:
                sources = self._dataset(job, files, d)
                res = self.pro(job, "train", "review", {"folder": d})
                for f in (res.get("report") or {}).get("files") or []:   # the page removes flagged recordings by their own path
                    f["path"] = sources.get(f.get("file"))
                return res
            finally:
                shutil.rmtree(d, ignore_errors=True)
        return self.jobs.submit("tools", "Dataset check", run, lane="tools").id

    def _dataset(self, job, files, out):
        """The recordings as WAV files in one folder: that is what Applio reads. Names stay readable for the report."""
        import cns_core as core
        sources = {}
        for i, p in enumerate(files):
            job.check()
            wav, sr = core.read_audio(p, max_seconds=5400)
            stem = re.sub(r"[^\w.-]+", "_", os.path.splitext(os.path.basename(p))[0])[:60] or "take"
            dst = os.path.join(out, stem + ".wav")
            if os.path.exists(dst):
                dst = os.path.join(out, "%s-%d.wav" % (stem, i))
            core.write_audio(dst, wav, sr)
            sources[os.path.basename(dst)] = p
        return sources

    def op_rvctrain_start(self, name, paths=None, sample_rate=40000, epochs=200, save_every=10, f0_method="rmvpe", batch=None, resume=False, use_epoch=None, index_algorithm="Auto", keep=True):
        if index_algorithm not in ("Auto", "Faiss", "KMeans"):
            raise ValueError("Bad value for %s" % "index_algorithm")
        exp = self.training_dir(name)
        info_path = os.path.join(exp, "clonenspeak.json")
        info = read_json(info_path, {})
        if resume:
            sample_rate = info.get("sample_rate") or sample_rate
        self.engine_ready("rvc")
        self.engine_ready("rvc-train-%dk" % (int(sample_rate) // 1000))
        if not resume and any(f.startswith("G_") for f in (os.listdir(exp) if os.path.isdir(exp) else [])):
            raise ValueError("%s already has training progress. Continue it from the list below, or pick another name." % name)
        files = [] if resume else self._recordings(paths or [])

        def run(job):
            work, export = self.work_dir("train"), self.work_dir("export")
            data = self.work_dir("dataset")
            try:
                if not resume:
                    job.say("Preparing the recordings")
                    self._dataset(job, files, data)
                    os.makedirs(exp, exist_ok=True)
                    write_json(info_path, {"sample_rate": int(sample_rate), "created": time.time()})
                self.engine.kill()   # the whole graphics card is for training
                stop = lambda: open(os.path.join(exp, "stop"), "w").close()  # noqa: E731
                seen = {"losses": []}

                def on(e):
                    line = e.get("line") or "" if e.get("event") == "log" else ""
                    m = re.search(r"epoch=(\d+) \| step=\d+", line)
                    if m:
                        seen["epoch"] = int(m.group(1))
                    if e.get("losses"):
                        seen["losses"] = e["losses"]
                    if e.get("overtraining"):
                        seen.update(best_epoch=e["overtraining"].get("best_epoch"), state=e["overtraining"].get("state"))
                    if m or e.get("overtraining"):
                        job.note(train=dict({"state": "improving", "best_epoch": None}, **seen, total=int(epochs)))
                req = {"root": self.engines_root(), "name": name, "dataset": data, "sample_rate": int(sample_rate), "total_epoch": int(epochs), "save_every_epoch": int(save_every),
                       "f0_method": f0_method, "batch_size": batch, "resume": bool(resume), "use_epoch": use_epoch, "work_dir": work, "models_dir": export,
                       "index_algorithm": index_algorithm}
                stopped = False
                try:
                    res = self.pro_soft(job, "train", "run", req, stop, on)
                except J.EngineError:
                    if not job._stop.is_set():
                        raise
                    stopped, res = True, None
                # "Stop and use best epoch": the epoch the user asked for, even if the trainer finished meanwhile
                best = (job.request or {}).pop("use_epoch", None)
                if res is None or best:   # stopped: what was learned so far becomes a voice too, when a whole save exists
                    stopped = res is None
                    if not any(re.match(r".+_\d+e_\d+s\.pth$", f) for f in os.listdir(exp)):
                        raise J.Stopped()
                    job.say("Saving the voice")
                    res = self.pro_soft(job, "train", "run", dict(req, resume=False, steps=["index", "export"], use_epoch=best or use_epoch, overwrite=True), stop, on)
                pth = os.path.join(export, name, name + ".pth")
                idx = pth[:-4] + ".index"
                epoch = (res.get("meta") or {}).get("epoch")
                job._stop.clear()
                got = self._rvc_import(None, name, pth, idx if os.path.isfile(idx) else None, trained=True, epoch=epoch)
                write_json(info_path, dict(read_json(info_path, {}), model=got["id"], epoch=epoch))
                if not keep and (best or not stopped):
                    import cns_train
                    cns_train.clean_checkpoints(exp)
                return {"id": got["id"], "name": name, "epoch": epoch, "stopped": stopped}
            finally:
                for d in (work, export, data):
                    shutil.rmtree(d, ignore_errors=True)
        return self.jobs.submit("train", name + " · RVC", run, request={"rvc": name}).id

    def op_rvctrain_best(self, id, epoch):
        """Stop the running training and make the voice from its best epoch."""
        j = next((j for j in self.jobs.active() if j.id == id and j.kind == "train" and isinstance(j.request, dict) and "rvc" in j.request), None)
        if j:
            j.request["use_epoch"] = int(epoch)
            self.jobs.stop(id)

    def pro_soft(self, job, what, command, request, stop, on_event):
        """pro(), but Stop asks the script to finish instead of killing it. None when it stopped without a result."""
        job._hooks[:] = [stop]
        try:
            return self.script(job, [os.path.join(ENGINE, "pro.py"), what, command], request, env=self.pro_env(), on_event=on_event, soft=True)
        finally:
            job._hooks[:] = []

    def op_rvctrain_clean(self, name):
        import cns_train
        self._not_training(name)
        return cns_train.clean_checkpoints(self.training_dir(name))

    def op_rvctrain_delete(self, name):
        self._not_training(name)
        trash(self.training_dir(name))

    def _not_training(self, name):
        if any(j.kind == "train" and isinstance(j.request, dict) and j.request.get("rvc") == name for j in self.jobs.active()):
            raise ValueError("This voice is being trained.")

    # ------------------------------------------------------------ YouTube
    def op_youtube_fetch(self, url, consent=False, minutes=20):
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        if not self.runtime.ready():
            raise ValueError("Install the engine on the Setup page first.")
        if consent is not True:
            raise ValueError("Confirm that you have the rights to this recording and the speaker’s consent")

        def run(job):
            d = self.work_dir("yt")
            res = self.pro(job, "youtube", "fetch", {"url": url, "consent": True, "max_minutes": int(minutes), "dest_dir": d, "work_dir": d})
            title = re.sub(r'[\\/:*?"<>|\x00-\x1f]', " ", res.get("title") or "").strip()[:80] or "YouTube"
            dst = os.path.join(d, title + ".wav")
            os.replace(res["outputs"][0], dst)
            return {"path": dst, "title": res.get("title"), "seconds": res.get("duration")}
        return self.jobs.submit("download", "YouTube", run, lane="online").id

    def op_youtube_update(self):
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        return self.jobs.submit("install", "yt-dlp", self.runtime.update_ytdlp, lane="install").id

    # ------------------------------------------------------------ plugins
    def op_plugins_list(self):
        return self.plugins.view()

    def _plugins_changed(self):
        self.emit("plugins", self.plugins.view())

    def op_plugins_install(self, path):
        pid = self.plugins.install(path)
        self._plugins_changed()
        return pid

    def op_plugins_trust(self, id, on, network=False):
        self.plugins.trust(id, bool(on), bool(network))
        self._plugins_changed()

    def op_plugins_delete(self, id):
        trash(self.plugins.path(id))
        trash(os.path.join(support(), "plugins-data", str(id)))
        self.plugins.trust(id, False, False)
        self.plugins.forget(str(id))
        self._plugins_changed()

    def op_plugins_example(self):
        return os.path.join(os.path.dirname(SOURCES), "docs", "examples", "plugin-gain")

    def op_plugins_included(self):
        return self.plugins.shelf()

    def op_plugins_add(self, id, network=False):
        self.plugins.add(id, bool(network))
        self.emit("settings", self.settings.data)
        self._plugins_changed()

    def op_plugins_save_all(self, files, folder):
        """Copies results into a folder of the user's, keeping the subfolders a plugin made; nothing is written over."""
        folder = os.path.realpath(str(folder))
        if not os.path.isdir(folder):
            raise ValueError("The files are not there any more.")
        for path, name in files:
            parts = str(name).split("/")
            if any(x in ("", ".", "..") or "\\" in x or ":" in x for x in parts):
                raise ValueError("This file could not be read.")
            src, dst = self.own_file(path), os.path.join(folder, *parts)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            if not os.path.realpath(os.path.dirname(dst)).startswith(os.path.join(folder, "")[:-1]):
                raise ValueError("This file could not be read.")
            stem, ext = os.path.splitext(dst)
            n = 1
            while os.path.lexists(dst):
                n += 1
                dst = "%s %d%s" % (stem, n, ext)
            shutil.copyfile(src, dst)
        return folder

    def op_plugins_run(self, id, action, inputs):
        if not self.runtime.ready():
            raise ValueError("Install the engine on the Setup page first.")
        start = self.plugins.prepare(id, action, inputs, self.settings["offline"])
        return self.jobs.submit("plugin", start["title"], lambda job: self.plugins.run(job, start), lane="plugin").id

    # ------------------------------------------------------------ bridge
    def op_bridge_view(self):
        return self.bridge.view()

    def op_bridge_start(self, consent=False):
        if self.settings["offline"]:
            raise ValueError("Offline mode is on.")
        if consent is not True and not self.settings["bridgeConsent"]:
            raise ValueError("Allow Bridge first: the traffic goes through Cloudflare.")
        self.settings.update({"bridgeConsent": True})
        self.bridge.start()

    def op_bridge_stop(self):
        self.bridge.stop()

    def op_bridge_pair(self, id, ok):
        self.bridge.decide(id, bool(ok))

    def op_bridge_revoke(self, id):
        self.bridge.revoke(id)


class Realtime:
    """The live session: one process that holds the microphone, the model and the output."""

    def __init__(self, app):
        self.app, self.proc = app, None
        self.state, self.status, self.error, self.model = "idle", "", None, None
        self.lock = threading.Lock()

    def view(self):
        return {"state": self.state, "status": self.status, "error": self.error, "model": self.model}

    def changed(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self.app.emit("realtime", self.view())

    def start(self, model, req):
        import subprocess
        if self.state != "idle":
            raise ValueError("Realtime is already running.")
        if any(j.kind == "train" for j in self.app.jobs.active()):
            raise ValueError("A voice is being trained. Wait until it is finished.")
        self.app._room(_Quiet, 3)
        work = self.app.work_dir("rt")
        self.changed(state="loading", status="Loading the voice model", error=None, model=model)
        p = self.proc = runtime.popen([runtime.python(), os.path.join(ENGINE, "realtime.py"), "run"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      text=True, encoding="utf-8", errors="replace", env=self.app.pro_env())
        self.send(dict(req, work_dir=work))
        threading.Thread(target=lambda: [self.app.log(x.rstrip()) for x in p.stderr], daemon=True).start()
        threading.Thread(target=self._read, args=(p, work), daemon=True).start()

    def send(self, msg):
        with self.lock:
            p = self.proc
            if p is None:
                return
            try:
                p.stdin.write(json.dumps(msg) + "\n")
                p.stdin.flush()
            except (OSError, ValueError):
                pass

    def _read(self, p, work):
        error = None
        for line in p.stdout:
            try:
                e = json.loads(line)
            except ValueError:
                continue
            k = e.pop("event", None)
            if k == "rt":
                self.app.emit("rt", e)
            elif k == "status":
                if e["msg"] == "ready":
                    self.changed(state="running", status="")
                elif self.state == "loading":
                    self.changed(status=e["msg"])
            elif k == "log":
                self.app.log(e.get("line"))
            elif k == "error":
                error = e.get("msg")
        code = p.wait()
        shutil.rmtree(work, ignore_errors=True)
        if error is None and code and self.state != "stopping":
            error = "The voice engine stopped. Press Start to run it again."
        self.proc = None
        self.changed(state="idle", status="", error=error)

    def stop(self):
        p = self.proc
        if p is None:
            return
        self.changed(state="stopping", status="")
        self.send({"cmd": "quit"})

        def late():
            try:
                p.wait(4)
            except Exception:
                runtime.kill(p)
        threading.Thread(target=late, daemon=True).start()


class _Quiet:
    log = staticmethod(lambda line: None)


assert cns_net   # imported for the engines' offline rule
