"""Audio tools that need the engine's environment (onnxruntime): one JSON request on stdin, events on stdout.

    python tool.py separate      cns_separate.sep_vocals
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.environ.get("CNS_SOURCES") or os.path.join(os.path.dirname(os.path.dirname(HERE)), "Sources")):
    sys.path.insert(0, _p)
import cns_proto as proto  # noqa: E402

if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    proto.install_stdout_guard()
    try:
        import cns_core as core
        import cns_separate
        import media
        core._read_other = media.read_any
        core.bind(emit=lambda event, **d: proto.emit(event, **d), status=proto.status, free=lambda: None)
        req = proto.read_request()
        if sys.argv[1:] != ["separate"]:
            raise ValueError("Unknown tool")
        proto.result(**cns_separate.sep_vocals(req))
    except Exception as e:
        import traceback
        traceback.print_exc()
        proto.fail(str(e) or type(e).__name__)
        sys.exit(1)
