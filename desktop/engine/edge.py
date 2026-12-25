"""Sources/cns_edge.py (Microsoft's online voices) with ffmpeg in place of macOS afconvert. Same commands and events."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.environ.get("CNS_SOURCES") or os.path.join(os.path.dirname(os.path.dirname(HERE)), "Sources"), HERE]
import cns_edge  # noqa: E402
import media  # noqa: E402


class _Run:
    """Stands in for the subprocess module inside cns_edge: its only call is `afconvert … in.mp3 out.wav`."""
    TimeoutExpired = subprocess.TimeoutExpired

    @staticmethod
    def run(cmd, **kw):
        exe = media.ffmpeg()
        if not exe:
            raise OSError("ffmpeg is missing")
        return subprocess.run([exe, "-v", "error", "-nostdin", "-y", "-i", cmd[-2], "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", cmd[-1]],
                              **dict(kw, **media.NO_WINDOW))


cns_edge.subprocess = _Run

if __name__ == "__main__":
    sys.exit(cns_edge.main())
