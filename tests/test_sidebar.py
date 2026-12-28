"""The sidebar is one and the same on macOS (OVPageRegistry.m) and on Windows / Linux (desktop/ui/app.js)."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def mac():
    text = (ROOT / "Sources" / "OVPageRegistry.m").read_text(encoding="utf-8")
    text = text[text.index("groups {"): text.index("hiddenPages {")]
    return [(m[1], re.findall(r'P\(@"(\w+)", L\(@"([^"]+)"\)', part))
            for part in text.split('@{@"title": ')[1:] for m in [re.match(r'L\(@"([^"]+)"\)', part)]]


def desktop():
    text = (ROOT / "desktop" / "ui" / "app.js").read_text(encoding="utf-8")
    text = text[text.index("const GROUPS = ["): text.index("const ORDER")]
    return [(m[1], re.findall(r"\['(\w+)', '([^']+)', '[\w-]+', \w+\]", m[2]))
            for m in re.finditer(r"\n  \['([^']+)', \[(.*?\])\]\],?(?=\n)", text, re.S)]


class Sidebar(unittest.TestCase):
    def test_same_groups_pages_and_order(self):
        self.assertEqual(mac(), desktop())

    def test_nothing_was_lost(self):
        self.assertEqual(sorted(i for _, pages in mac() for i, _ in pages),
                         sorted("synth voices realtime convert separator tools models training blender jobs settings privacy api plugins setup".split()))
