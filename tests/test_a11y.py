"""Story M1: every button has a name for VoiceOver. Static check of the sources and of tools/a11y_audit.py."""
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AUDIT = ROOT / "tools" / "a11y_audit.py"

# a button that gets no words from its creation: empty title, or an icon button with an empty tooltip
NAMELESS = re.compile(
    r'\b(?:OVGhostButton|OVPrimaryButton|OVButton|OVPillButtonMake|OVRadioButton)\(\s*(?:@""|nil)\s*,'
    r'|\bbuttonWithTitle:\s*@""'
    r'|\bbuttonWithImage:'
    r'|\bOVIconButton\(\s*[^,]+,\s*(?:@""|nil)\s*,')
ASSIGNED = re.compile(r'([A-Za-z_][\w.]*)\s*=(?!=)')
METHOD_END = re.compile(r'^\}', re.M)


def nameless_buttons(source):
    """Line numbers of buttons that stay without a title, an accessibility label and a tooltip."""
    bad = []
    for m in NAMELESS.finditer(source):
        start = source.rfind("\n", 0, m.start()) + 1
        line = source[start:source.find("\n", m.start())]
        var = ASSIGNED.search(line[:m.start() - start])
        if var:
            name = re.escape(var.group(1))
            end = METHOD_END.search(source, m.start())
            body = source[m.start():end.start() if end else len(source)]
            named = re.search(rf'(?<![\w.]){name}\.(?:accessibilityLabel|toolTip)\s*=(?!=)(?!\s*(?:nil\b|@""))', body)
            # a property may get its title later, in another method ("Stop and use best epoch (%ld)")
            titled = re.search(rf'(?<![\w.]){name}\.title\s*=(?!=)(?!\s*(?:nil\b|@""))',
                               source if var.group(1).startswith("self.") else body)
            if named or titled:
                continue
        bad.append(source.count("\n", 0, m.start()) + 1)
    return bad


class ButtonNameSources(unittest.TestCase):
    def test_no_button_without_a_name(self):
        files = sorted((ROOT / "Sources").glob("OV*.m"))
        self.assertGreater(len(files), 40)
        found = [f"{f.name}:{n}" for f in files for n in nameless_buttons(f.read_text())]
        self.assertEqual(found, [], "give these buttons an accessibilityLabel or a tooltip")

    def test_check_catches_a_removed_label(self):
        ok = ('- (void)build {\n    self.more = OVGhostButton(@"", @"ellipsis", self, @selector(a:));\n'
              '    self.more.accessibilityLabel = L(@"More");\n}\n')
        self.assertEqual(nameless_buttons(ok), [])
        self.assertEqual(nameless_buttons(ok.replace('    self.more.accessibilityLabel = L(@"More");\n', "")), [2])
        self.assertEqual(nameless_buttons(ok.replace('L(@"More")', "nil")), [2])
        self.assertEqual(nameless_buttons('    [row addObject:OVIconButton(@"trash", nil, self, @selector(a:))];\n'), [1])
        # a label given to another button does not count
        self.assertEqual(nameless_buttons(ok.replace("self.more.accessibility", "self.less.accessibility")), [2])

    def test_icon_helpers_name_their_buttons(self):
        ui = (ROOT / "Sources" / "OVUI.m").read_text()
        body = ui[ui.index("NSButton *OVIconButton("):]
        self.assertIn("b.accessibilityLabel = tooltip", body[:body.index("\n}")])


class AuditScript(unittest.TestCase):
    def test_no_window_is_a_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "agent-desktop"
            fake.write_text('#!/bin/sh\necho \'{"ok": true, "data": []}\'\n')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=tmp + os.pathsep + os.environ.get("PATH", ""))
            r = subprocess.run([sys.executable, str(AUDIT)], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn("no Clone'n'Speak window", r.stderr)
        self.assertNotIn("pages", r.stdout)


if __name__ == "__main__":
    unittest.main()
