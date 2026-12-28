"""A voice made by the Windows / Linux app (desktop/) is brought over by the Mac app's importer (M2).

The voice is made by desktop/app (op_voices_from_take), then read by the real Sources/OVVoiceImport.m.
No model and no window. CNS_VOICE_MOVE_OUT=<folder> keeps the voice there, for a check by hand in the app.
"""
import os
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
for p in (ROOT / "Sources", ROOT / "desktop" / "engine", ROOT / "desktop" / "app"):
    sys.path.insert(0, str(p))

try:
    import numpy as np
    import scipy  # noqa: F401
except ImportError:
    np = None

NAME, TEXT, DESIGN = "Desk voice", "A short neutral sentence for the test.", "a calm middle-aged woman, clear voice"

DRIVER = r"""
#import <Foundation/Foundation.h>
#import "OVVoiceImport.h"
#import "OVStore.h"
#import "OVPaths.h"
@implementation OVVoices
+ (instancetype)shared { return nil; }
- (void)reload {}
@end
@implementation OVPaths
+ (NSString *)voices { return nil; }
@end
NSString *L(NSString *key) { return key; }
int main(int argc, const char **argv) {
    @autoreleasepool {
        NSString *failed = nil;
        NSInteger n = [OVVoiceImport importFolder:@(argv[1]) into:@(argv[2]) failed:&failed];
        printf("%ld %s\n", (long)n, failed.UTF8String ?: "");
        return 0;
    }
}
"""


def make_desktop_voice(out, sample=None):
    """Returns the voices folder of a desktop/ app that holds one designed voice."""
    import cns_core as core
    import cns_dfn
    import store
    # desktop/ points cns_dfn at the build for Windows or Linux as it loads; the other tests of this run need the Mac's
    with mock.patch.multiple(cns_dfn, URL=cns_dfn.URL, SHA256=cns_dfn.SHA256, SIZE=cns_dfn.SIZE):
        import actions
    with mock.patch.dict(os.environ, {"CNS_HOME": os.path.join(out, "desk")}):
        voices = store.Voices()
        if sample is None:
            sample = os.path.join(out, "take.wav")
            t = np.arange(core.SR * 8) / core.SR
            core.write_audio(sample, (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), core.SR)
        app = types.SimpleNamespace(voices=voices, own_file=lambda p: p, _voices_changed=lambda: None,
                                    op_voices_clone=lambda *a, **k: None)
        actions.Actions.op_voices_from_take(app, sample, NAME, TEXT, "en", DESIGN)
        return voices.root


@unittest.skipIf(np is None, "numpy and scipy needed")
@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang"), "the Mac importer needs clang on a Mac")
class VoiceFromDesktopOnMac(unittest.TestCase):
    def test_name_sample_text_and_design_arrive(self):
        with tempfile.TemporaryDirectory(prefix="cns-move-") as tmp:
            tmp = os.path.realpath(tmp)
            src = make_desktop_voice(tmp)
            main, exe, dst = (os.path.join(tmp, n) for n in ("drive.m", "drive", "mac-voices"))
            with open(main, "w") as f:
                f.write(DRIVER)
            build = subprocess.run(["clang", "-fobjc-arc", "-framework", "Cocoa", "-framework", "AVFoundation", "-I",
                                    str(ROOT / "Sources"), str(ROOT / "Sources" / "OVVoiceImport.m"), main, "-o", exe],
                                   capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stderr)
            run = lambda: subprocess.run([exe, src, dst], capture_output=True, text=True, timeout=60).stdout.strip()
            self.assertEqual(run(), "1")
            self.assertEqual(run(), "0")   # never twice, never over an existing voice
            (vid,) = os.listdir(dst)
            self.assertEqual(os.listdir(src), [vid])
            with open(os.path.join(dst, vid, "meta.plist"), "rb") as f:
                meta = plistlib.load(f)
            self.assertEqual((meta["name"], meta["refText"], meta["design"]), (NAME, TEXT, DESIGN))
            self.assertAlmostEqual(meta["seconds"], 8.0, delta=0.05)
            with open(os.path.join(src, vid, "reference.wav"), "rb") as a, open(os.path.join(dst, vid, "reference.wav"), "rb") as b:
                self.assertEqual(a.read(), b.read())


if __name__ == "__main__":
    if os.environ.get("CNS_VOICE_MOVE_OUT"):
        print(make_desktop_voice(os.environ["CNS_VOICE_MOVE_OUT"], os.environ.get("CNS_VOICE_MOVE_SAMPLE")))
    else:
        unittest.main()
