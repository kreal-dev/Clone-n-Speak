"""Every page of the packed Windows and Linux app, opened without a window: what `--selftest` does in the build, on a Mac.

    python tools/desktop_pages.py <packed program>      (needs playwright and $KREAL_BROWSER, a headless Chromium)

The web view of the system and its window are not checked here. Exit code 0: 14 pages or more, each with a title, no errors.
"""
import os
import re
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(root, "desktop", "app", "main.py"), encoding="utf-8") as f:
    script = re.search(r'SELFTEST = """\n(.*?)"""', f.read(), re.S).group(1)
script = re.sub(r"await fetch\('/api/call'.*?\}\);", "return { pages, errors };", script, flags=re.S)
assert "return { pages" in script, "the self-test in desktop/app/main.py has changed"
with tempfile.TemporaryDirectory(prefix="cns-pages-") as home:
    app = subprocess.Popen([sys.argv[1], "--server"], stdout=subprocess.PIPE, text=True, env=dict(os.environ, CNS_HOME=home))
    try:
        url = app.stdout.readline().strip()
        assert url.startswith("http://127.0.0.1"), "the server did not start: " + url
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ["KREAL_BROWSER"])
            page, broken = browser.new_page(viewport={"width": 1280, "height": 800}), []
            page.on("pageerror", lambda e: broken.append(str(e)))
            page.goto(url)
            got = page.evaluate(script)
            browser.close()
    finally:
        app.terminate()
        app.wait(10)
errors = got["errors"] + broken
print("%d pages: %s" % (len(got["pages"]), ", ".join(n for n, _ in got["pages"])))
print("\n".join("error: " + e for e in errors) or "OK")
sys.exit(0 if len(got["pages"]) >= 14 and all(t for _, t in got["pages"]) and not errors else 1)
