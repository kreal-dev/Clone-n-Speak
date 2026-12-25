"""Runs an Applio training script on Windows with its output kept whole.

Applio's workers are started by multiprocessing, which on Windows does not hand them the parent's output pipe reliably: now and
then one starts without it and dies at its first print. Applio has a cure for its own interface (rvc/lib/terminal.py): every
process writes to one log file and the parent repeats it. This uses the same.

    python applio_run.py <script> <arguments…>      (the working directory is Applio's folder)
"""
import os
import subprocess
import sys

if __name__ == "__main__":
    sys.path.insert(0, os.getcwd())
    from rvc.lib.terminal import start_capture
    log = start_capture()
    code = subprocess.run([sys.executable] + sys.argv[1:], stdin=subprocess.DEVNULL).returncode
    log.close()
    sys.exit(code)
