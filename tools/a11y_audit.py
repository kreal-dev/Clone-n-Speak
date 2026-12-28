#!/usr/bin/env python3
"""Button names for VoiceOver on every page of the running app (story M1).

The app must be running, preferably with OV_DATA_DIR set to a temporary folder. The script opens each page of the
sidebar through agent-desktop and reports buttons without a name, buttons named after their SF Symbol and,
when the app runs in Russian, names left in English.

  python3 tools/a11y_audit.py [--lang ru|en] [--names]

Exit code: 0 all pages walked and clean, 1 bad names, 2 the audit could not be done
(no window, several windows, a page not opened).
"""
import argparse
import json
import pathlib
import re
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = "Clone'n'Speak"
# names macOS gives a symbol by itself; words that are also real button titles (Download, Search, Folder) are not here:
# in a Russian run they are caught as untranslated
ICON_NAMES = {"add", "trash", "play", "pause", "move", "right", "left", "edit", "more", "close", "share",
              "add people/follow", "go down", "go up", "action"}
WINDOW_BUTTONS = {"close button", "full screen button", "minimize button", "zoom button",
                  "close", "full screen", "minimize", "zoom"}
BUTTON_ROLES = {"button", "menubutton", "popupbutton"}


def stop(message):
    print("audit not done:", message, file=sys.stderr)
    sys.exit(2)


def agent(*args):
    try:
        out = subprocess.run(["agent-desktop", *args], capture_output=True, text=True, timeout=60).stdout
        return json.loads(out)
    except FileNotFoundError:
        stop("agent-desktop is not installed")
    except (ValueError, subprocess.TimeoutExpired):
        return {}


def russian_table():
    text = (ROOT / "Resources" / "ru.lproj" / "Localizable.strings").read_text(encoding="utf-8")
    return dict(re.findall(r'^"((?:[^"\\]|\\.)*)"\s*=\s*"((?:[^"\\]|\\.)*)";', text, re.M))


def page_titles():
    """English titles of the sidebar pages, from the registry the app builds the sidebar with."""
    text = (ROOT / "Sources" / "OVPageRegistry.m").read_text(encoding="utf-8")
    groups = text[text.index("*)groups {"):text.index("*)hiddenPages {")]
    return re.findall(r'P\(@"[^"]+",\s*L\(@"([^"]+)"\)', groups)


def walk(node, roles=()):
    yield node, roles
    for child in node.get("children", []):
        yield from walk(child, roles + (node.get("role", ""),))


def snapshot(window):
    reply = {}
    for _ in range(8):  # a busy Mac answers with an incomplete tree; give it time
        reply = agent("snapshot", "--app", APP, "--window-id", window, "--max-depth", "50", "--timeout-ms", "20000")
        if reply.get("data"):
            return reply["data"]["tree"]
        time.sleep(3)
    stop("the accessibility tree of the window could not be read: %s" % reply.get("error", {}).get("message", "no reply"))


def sidebar(tree):
    """{row name: (ref, selected)}; the name is the cell's, so a memory badge does not spoil it."""
    rows = {}
    for node, _ in walk(tree):
        if node.get("role") != "row" or not node.get("ref_id"):
            continue
        cells = [c for c in node.get("children", []) if c.get("role") == "cell"]
        name = (cells[0].get("name") if cells else "") or node.get("name", "")
        states = set(node.get("states") or [])
        for cell in cells:
            states |= set(cell.get("states") or [])
        rows[name] = (node["ref_id"], "selected" in states)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lang", choices=("ru", "en"), help="expected interface language (default: detected)")
    parser.add_argument("--names", action="store_true", help="print every button name")
    args = parser.parse_args()

    windows = agent("list-windows", "--app", APP).get("data") or []
    if not windows:
        stop("no %s window; start the app and wait until it is shown" % APP)
    if len(windows) > 1:
        stop("%d windows of %s; keep only the copy under test" % (len(windows), APP))
    window = windows[0]["id"]

    table = russian_table()
    english = page_titles()
    if len(english) < 15:
        stop("only %d pages read from OVPageRegistry.m" % len(english))
    titles = {"en": english, "ru": [table.get(t, t) for t in english]}
    rows = sidebar(snapshot(window))
    lang = args.lang or max(titles, key=lambda l: sum(t in rows for t in titles[l]))
    absent = [t for t in titles[lang] if t not in rows]
    if absent:
        stop("pages not found in the sidebar (%s): %s" % (lang, ", ".join(absent)))
    # terms that stay as they are in Russian ("LoRA" = "LoRA") are not untranslated names
    same = {k for k, v in table.items() if k == v}

    walked, bad = 0, 0
    for title in titles[lang]:
        ref = sidebar(snapshot(window)).get(title, ("", False))[0]
        if ref:
            agent("click", ref)
            time.sleep(1.5)
        tree = snapshot(window)
        if not sidebar(tree).get(title, ("", False))[1]:
            print("?", title, "— page not opened")
            continue
        walked += 1
        names, found = [], []
        for node, roles in walk(tree):
            if node.get("role") not in BUTTON_ROLES or "scrollbar" in roles:
                continue
            name = (node.get("name") or node.get("description") or "").strip()
            if roles == ("window",) and name.lower() in WINDOW_BUTTONS:  # the traffic lights; a page button "close" is a finding
                continue
            names.append(name)
            if not name:
                found.append("no name (inside %s)" % "/".join(roles[-3:]))
            elif name.lower() in ICON_NAMES:
                found.append("symbol name «%s»" % name)
            elif lang == "ru" and name not in same and re.search("[A-Za-z]", name) and not re.search("[А-Яа-яЁё]", name):
                found.append("not in Russian «%s»" % name)
        print("✗" if found else "✓", title, "— %d buttons" % len(names))
        for line in found:
            print("    ", line)
        if args.names:
            print("     names:", " | ".join(names))
        bad += len(found)

    print("%s: pages %d/%d, bad names %d" % (lang, walked, len(english), bad))
    sys.exit(2 if walked != len(english) else 1 if bad else 0)


if __name__ == "__main__":
    main()
