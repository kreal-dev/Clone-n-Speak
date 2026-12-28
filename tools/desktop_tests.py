"""The tests of the Windows and Linux app on a Mac, where unittest skips them: the app is told the system is Linux.

    python tools/desktop_tests.py [seconds]      (Python with desktop/requirements-app.txt; run by tools/check_build.sh)

Real windows, bubblewrap and the packed program need the system itself: see check_build.sh and the workflow.
"""
import faulthandler
import os
import sys
import unittest
# these look at sys.platform when they are loaded: they must see the real system
import asyncio, ctypes, multiprocessing, platform, shutil, ssl, subprocess, tempfile, uuid, webbrowser  # noqa: E401, F401
import numpy.testing, psutil, scipy.fft, scipy.io.wavfile, scipy.ndimage, scipy.signal, send2trash, sounddevice, soundfile  # noqa: E401, F401

os.chdir(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.getcwd())
faulthandler.dump_traceback_later(int(sys.argv[1]) if len(sys.argv) > 1 else 120, exit=True)   # a hang fails and says where
sys.platform = "linux"
unittest.main(module=None, argv=["desktop_tests", "tests.test_desktop", "tests.test_parity"])
