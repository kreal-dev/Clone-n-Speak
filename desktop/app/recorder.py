"""Records the default microphone into memory (PortAudio through sounddevice), so the page needs no camera/mic permission
and it works the same in the app window and in a browser."""
import threading
import time


class Recorder:
    def __init__(self, limit, on_level):
        import media
        sd = media.sound()
        self.limit, self.on_level, self.parts, self.cut = limit, on_level, [], False
        self.frames, self.sent, self.full = 0, 0.0, threading.Event()
        try:
            self.sr = int(sd.query_devices(kind="input")["default_samplerate"])
            self.stream = sd.InputStream(samplerate=self.sr, channels=1, dtype="float32", callback=self._block)
            self.stream.start()
        except Exception as e:
            raise ValueError("Couldn’t start recording: no microphone, or the system does not let the app use it. (%s)" % str(e).split("\n")[0][:120])

    def _block(self, data, frames, when, status):
        if self.full.is_set():
            return
        self.parts.append(data[:, 0].copy())
        self.frames += frames
        t = self.frames / self.sr
        if t >= self.limit:
            self.full.set()
        if time.time() - self.sent > 0.06 or self.full.is_set():
            self.sent = time.time()
            self.on_level(round(float((data ** 2).mean() ** 0.5), 4), round(t, 2), self.full.is_set())

    def stop(self):
        """(wav, rate). A take that ran into the limit is cut back to its last pause, so no word ends in half."""
        import numpy as np
        import cns_core as core
        self.stream.stop()
        self.stream.close()
        wav = np.concatenate(self.parts) if self.parts else np.zeros(0, dtype=np.float32)
        if self.full.is_set() and len(wav) > 3 * self.sr:
            db = core.frames_db(wav, self.sr)
            quiet = db < max(np.percentile(db, 10) + 8, -55)
            run = 0
            for i in range(len(quiet) - 1, int(len(quiet) * 0.5), -1):
                run = run + 1 if quiet[i] else 0
                if run >= 5:  # 0.15 s of silence
                    wav, self.cut = wav[: int((i + 3) * 0.03 * self.sr)], True
                    break
        return wav, self.sr
