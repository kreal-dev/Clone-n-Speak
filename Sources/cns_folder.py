"""A model folder as the loaders expect it.

On a disk that is not a Mac's own (exFAT, NTFS, a network share) macOS keeps a "._name" file beside every file, and a loader
that takes every *.safetensors reads "._model.safetensors" as weights and fails. Such a folder is read through a mirror:
links to the real files, without the "._" ones. Nothing on the disk is changed.
"""
import hashlib
import os
import shutil
import tempfile


def _junk(name):
    return name.startswith("._") or name == ".DS_Store"


def clean(path, root=None):
    """`path` itself when nothing is in the way, else the mirror of it."""
    path = os.path.abspath(path)
    if not os.path.isdir(path) or not any(_junk(n) for _, dirs, files in os.walk(path) for n in files + dirs):
        return path
    root = root or os.path.join(tempfile.gettempdir(), "clonenspeak-models")
    mirror = os.path.join(root, hashlib.sha1(path.encode("utf-8")).hexdigest()[:16], os.path.basename(path))
    shutil.rmtree(mirror, ignore_errors=True)
    for folder, dirs, files in os.walk(path):
        dirs[:] = [d for d in dirs if not _junk(d)]
        here = os.path.join(mirror, os.path.relpath(folder, path))
        os.makedirs(here, exist_ok=True)
        for name in files:
            if not _junk(name):
                os.symlink(os.path.realpath(os.path.join(folder, name)), os.path.join(here, name))
    return mirror
