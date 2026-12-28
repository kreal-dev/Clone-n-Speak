"""Voice folders are named after the voices (V10): one rule on the Mac and in desktop/, the id stays in meta.plist.

The Mac side is the real Sources/OVStore.m and OVVoiceImport.m on a made-up set of voices in a temporary OV_DATA_DIR;
the desktop side is desktop/app/store.py on the very same folder. No model, no window.
"""
import json
import os
import pathlib
import plistlib
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
for p in (ROOT / "Sources", ROOT / "desktop" / "app"):
    sys.path.insert(0, str(p))
import store  # noqa: E402

MOODS = ["neutral", "cheerful", "sad", "calm", "serious"]
NAMES = ["Кирилл", "Кирилл", "А/Б: тест?", "Анна Йовович", "CON", "Narrator."]
FOLDERS = ["Кирилл", "Кирилл 2", "А_Б_ тест_", "Анна Йовович", "CON_", "Narrator"]
VECTORS = [  # name, taken, folder
    ("Кирилл", [], "Кирилл"), ("Кирилл", ["кирилл"], "Кирилл 2"), ("КИРИЛЛ", ["кирилл", "кирилл 2"], "КИРИЛЛ 3"),
    ("А/Б: тест?", [], "А_Б_ тест_"), ('<>:"/\\|?*', [], "_________"), ("tab\there\x7f", [], "tab_here_"),
    ("  .hidden. . ", [], "hidden"), ("...", [], "Voice"), ("", [], "Voice"), ("con", [], "con_"), ("Nul.backup", [], "Nul_.backup"),
    ("COM7", [], "COM7_"), ("lpt¹", [], "lpt¹_"), ("COM10", [], "COM10"), ("CONSOLE", [], "CONSOLE"), ("aux .x", [], "aux_ .x"),
    (unicodedata.normalize("NFD", "Йожик"), [], "Йожик"), ("я" * 80, [], "я" * 60), ("я" * 80, ["я" * 60], "я" * 58 + " 2"),
    ("😀" * 70, [], "😀" * 60), ("a" * 59 + " b", [], "a" * 59), ("Zoë", ["zoë"], "Zoë 2"),
]
IS_OK = [  # current folder, name, taken, stays
    ("Кирилл", "Кирилл", [], True), ("Кирилл 2", "Кирилл", ["кирилл"], True), ("Кирилл 2", "Кирилл", [], False),
    ("Кирилл 1", "Кирилл", ["кирилл"], False), ("кирилл", "Кирилл", [], False), (unicodedata.normalize("NFD", "Йожик"), "Йожик", [], False),
    ("Анна 2", "Анна 2", [], True),
]

DRIVER = r"""
#import <Foundation/Foundation.h>
#import "OVStore.h"
#import "OVPaths.h"
#import "OVVoiceImport.h"
#import "OVVoiceNames.h"

static void Out(id o) { fwrite([NSJSONSerialization dataWithJSONObject:o options:0 error:nil].bytes, 1, [NSJSONSerialization dataWithJSONObject:o options:0 error:nil].length, stdout); }
static void Dump(void) {
    NSMutableArray *a = [NSMutableArray array];
    for (OVVoice *v in OVVoices.shared.all) {
        NSMutableDictionary *moods = [NSMutableDictionary dictionary];
        for (NSString *m in v.moods) moods[m] = [v workerSpecForMood:m][@"audio"] ?: @"";
        [a addObject:@{@"id": v.identifier, @"name": v.name, @"folder": v.folder.lastPathComponent, @"audio": v.workerSpec[@"audio"], @"moods": moods}];
    }
    Out(a);
}
int main(int argc, const char **argv) {
    @autoreleasepool {
        NSString *cmd = @(argv[1]);
        OVVoices *voices = OVVoices.shared;
        NSFileManager *fm = NSFileManager.defaultManager;
        if ([cmd isEqual:@"rules"]) {
            NSDictionary *q = [NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:@(argv[2])] options:0 error:nil];
            NSSet *(^set)(NSArray *) = ^(NSArray *a) { NSMutableSet *s = [NSMutableSet set]; for (NSString *x in a) [s addObject:OVVoiceFolderKey(x)]; return (NSSet *)s; };
            NSMutableArray *names = [NSMutableArray array], *ok = [NSMutableArray array];
            for (NSArray *v in q[@"names"]) [names addObject:OVVoiceFolderName(v[0], set(v[1]))];
            for (NSArray *v in q[@"ok"]) [ok addObject:@(OVVoiceFolderOK(v[0], v[1], set(v[2])))];
            Out(@{@"names": names, @"ok": ok});
        } else if ([cmd isEqual:@"make"]) {
            NSArray *names = [NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:@(argv[2])] options:0 error:nil];
            for (NSUInteger i = 0; i < names.count; i++) {
                OVVoice *v = [voices createNamed:names[i]];
                v.created = [NSDate dateWithTimeIntervalSince1970:1700000000 + i];
                [[NSString stringWithFormat:@"sample %lu", i] writeToFile:v.referencePath atomically:YES encoding:NSUTF8StringEncoding error:nil];
                for (NSString *m in @[@"neutral", @"cheerful", @"sad", @"calm", @"serious"]) {
                    NSString *tmp = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
                    [m writeToFile:tmp atomically:YES encoding:NSUTF8StringEncoding error:nil];
                    [v setMoodSample:tmp mood:m];
                    NSMutableDictionary *all = [v.moods mutableCopy];
                    all[m] = @{@"refText": m, @"seconds": @1};
                    v.moods = all;
                    [fm removeItemAtPath:tmp error:nil];
                }
                [v save];
            }
            Dump();
        } else if ([cmd isEqual:@"tidy"]) {
            [voices tidy];
            Dump();
        } else if ([cmd isEqual:@"busy"]) {   // a rename waits for the task; a request made before it follows the folder
            OVVoice *v = [voices voiceWithId:@(argv[2])];
            NSDictionary *req = [voices relocate:@{@"voice": v.workerSpec, @"cmd": @"synth"}];
            v.name = @"Renamed";
            [v save];
            voices.busy = ^BOOL { return YES; };
            [voices tidy];
            NSString *held = v.folder.lastPathComponent;
            voices.busy = nil;
            [voices tidy];
            Out(@{@"held": held, @"folder": v.folder.lastPathComponent, @"audio": [voices relocate:req][@"voice"][@"audio"]});
        } else if ([cmd isEqual:@"retry"]) {   // a task saved by the version that named folders by the id
            NSString *old = [[OVPaths.voices stringByAppendingPathComponent:@(argv[2])] stringByAppendingPathComponent:@"reference.wav"];
            Out(@{@"audio": [voices relocate:@{@"audio": old}][@"audio"]});
        } else if ([cmd isEqual:@"import"]) {
            NSString *failed = nil;
            Out(@{@"added": @([OVVoiceImport importFolder:@(argv[2]) into:OVPaths.voices failed:&failed]), @"failed": failed ?: @""});
        }
        return 0;
    }
}
"""
DEPS = (ROOT / "tests" / "objc" / "historymeta_test.m").read_text(encoding="utf-8").splitlines()[0].split(":", 1)[1].split()
FRAMEWORKS = ["Foundation", "Cocoa", "AVFoundation", "AVFAudio", "CoreMedia", "CoreVideo", "AudioToolbox", "CoreAudio",
              "UniformTypeIdentifiers", "NaturalLanguage", "QuartzCore", "Security", "MediaPlayer", "UserNotifications"]


def keys(names):
    return {store.folder_key(n) for n in names}


def snapshot(root):
    """Every file below root with its bytes: what must not change on a second run."""
    return {os.path.relpath(os.path.join(d, f), root): pathlib.Path(d, f).read_bytes() for d, _, files in os.walk(root) for f in files}


def desktop(home):
    v = store.Voices.__new__(store.Voices)
    v.__init__()
    v.root = os.path.join(home, "voices")
    return v


class DesktopFolders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="cns-names-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        os.mkdir(os.path.join(self.tmp, "voices"))
        self.v = desktop(self.tmp)

    def put(self, folder, **meta):
        d = os.path.join(self.v.root, folder)
        os.makedirs(d)
        with open(os.path.join(d, "meta.plist"), "wb") as f:
            plistlib.dump(meta, f)
        return d

    def folders(self):
        return sorted(os.listdir(self.v.root))

    def test_rule(self):
        for name, taken, want in VECTORS:
            self.assertEqual(store.folder_name(name, keys(taken)), want, repr(name))
        for current, name, taken, want in IS_OK:
            self.assertEqual(store.folder_ok(current, name, keys(taken)), want, repr(current))

    def test_old_folders_move_once_and_keep_their_ids(self):
        old = ["06E844F6-8E2C-4FD1-99A9-A4D7D4B0C81%d" % i for i in range(2)]
        for i, vid in enumerate(old):
            self.put(vid, name="Кирилл", created=__import__("datetime").datetime(2026, 1, i + 1))
        self.assertTrue(self.v.tidy())
        self.assertEqual(self.folders(), ["Кирилл", "Кирилл 2"])
        self.assertEqual(os.path.basename(self.v.path(old[0])), "Кирилл")
        self.assertEqual(self.v.meta(old[1])["id"], old[1])
        before = snapshot(self.v.root)
        self.assertFalse(desktop(self.tmp).tidy())
        self.assertEqual(snapshot(self.v.root), before)

    def test_dragged_in_copies_and_nameless_ids(self):
        vid = "06E844F6-8E2C-4FD1-99A9-A4D7D4B0C81D"
        self.put("Anna", name="Anna", id=vid)
        self.assertEqual([v["id"] for v in self.v.all()], [vid])
        self.put("Anna copy", name="Anna", id=vid)
        self.put("anything", name="Боб")
        ids = {v["folder"].rsplit(os.sep, 1)[1]: v["id"] for v in self.v.all()}
        self.assertEqual(ids["Anna"], vid)  # the one that had it keeps it
        self.assertEqual(len(set(ids.values())), 3)
        self.v.tidy()
        self.assertEqual(self.folders(), ["Anna", "Anna 2", "Боб"])

    def test_busy_waits_and_an_old_request_follows(self):
        vid = self.v.create("Before")
        open(self.v.path(vid, "reference.wav"), "wb").close()
        spec, then = self.v.spec(vid), self.v.snapshot()
        self.v.edit(vid, name="After")
        self.v.busy = lambda: True
        self.assertFalse(self.v.tidy())
        self.assertEqual(self.folders(), ["Before"])
        self.v.busy = lambda: False
        self.assertTrue(self.v.tidy())
        other = self.v.create("Before")  # the old name is taken again
        self.assertEqual(self.v.relocate(spec, then)["audio"], self.v.path(vid, "reference.wav"))
        self.assertEqual(self.v.relocate(self.v.spec(other), self.v.snapshot())["audio"], self.v.path(other, "reference.wav"))
        self.v.edit(other, name="Later")
        with self.v.held():  # an operation outside the task list
            self.assertFalse(self.v.tidy())
        self.assertTrue(self.v.tidy())

    def test_an_id_that_cannot_be_written_keeps_the_old_folder(self):
        vid = "06E844F6-8E2C-4FD1-99A9-A4D7D4B0C81D"
        self.put(vid, name="Full disk")
        from unittest import mock
        with mock.patch.object(store, "write_meta", side_effect=OSError("no space")):
            self.assertFalse(self.v.tidy())
        self.assertEqual(self.folders(), [vid])

    def test_a_folder_that_cannot_move_still_works(self):
        vid = "06E844F6-8E2C-4FD1-99A9-A4D7D4B0C81D"
        self.put(vid, name="Locked")
        from unittest import mock
        with mock.patch("os.rename", side_effect=PermissionError):
            self.assertFalse(self.v.tidy())
        self.assertEqual(self.v.view(vid)["name"], "Locked")
        self.assertEqual(self.folders(), [vid])


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang"), "the Mac store needs clang on a Mac")
class MacAndBack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build = tempfile.mkdtemp(prefix="cns-names-mac-")
        cls.addClassCleanup(shutil.rmtree, cls.build, True)
        main, cls.exe = os.path.join(cls.build, "drive.m"), os.path.join(cls.build, "drive")
        pathlib.Path(main).write_text(DRIVER, encoding="utf-8")
        cmd = ["clang", "-fobjc-arc", "-mmacosx-version-min=13.0", *[a for f in FRAMEWORKS for a in ("-framework", f)],
               "-I", str(ROOT / "Sources"), *[str(ROOT / "Sources" / d) for d in DEPS + ["OVVoiceImport.m"]], main, "-o", cls.exe]
        r = subprocess.run(cmd, capture_output=True, text=True)
        assert r.returncode == 0, r.stderr

    def setUp(self):
        self.home = os.path.realpath(tempfile.mkdtemp(prefix="cns-names-data-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.root = os.path.join(self.home, "voices")

    def mac(self, *args, home=None):
        r = subprocess.run([self.exe, *args], capture_output=True, text=True, timeout=120, env=dict(os.environ, OV_DATA_DIR=home or self.home))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def ask(self, name, value):
        p = os.path.join(self.home, name)
        pathlib.Path(p).write_text(json.dumps(value), encoding="utf-8")
        return p

    def check(self, voices):
        for v in voices:
            self.assertTrue(os.path.isfile(v["audio"]), v)
            self.assertEqual(sorted(v["moods"]), sorted(MOODS))
            self.assertTrue(all(os.path.isfile(p) for p in v["moods"].values()), v)

    def test_same_rule(self):
        got = self.mac("rules", self.ask("q.json", {"names": [v[:2] for v in VECTORS], "ok": [v[:3] for v in IS_OK]}))
        self.assertEqual(got["names"], [v[2] for v in VECTORS])
        self.assertEqual(got["ok"], [v[3] for v in IS_OK])

    def test_the_whole_set(self):
        made = self.mac("make", self.ask("names.json", NAMES))
        self.assertEqual(sorted(os.listdir(self.root)), sorted(FOLDERS))  # byte for byte: NFC
        ids = {v["id"]: v["folder"] for v in made}
        # the same set as the earlier version kept it: folders named by the id, no "id" in meta.plist
        for vid, folder in ids.items():
            p = os.path.join(self.root, folder, "meta.plist")
            with open(p, "rb") as f:
                meta = plistlib.load(f)
            del meta["id"]
            with open(p, "wb") as f:
                plistlib.dump(meta, f)
            os.rename(os.path.join(self.root, folder), os.path.join(self.root, vid))
        moved = self.mac("tidy")
        self.assertEqual({v["id"]: unicodedata.normalize("NFC", v["folder"]) for v in moved}, ids)
        self.assertEqual(sorted(os.listdir(self.root)), sorted(FOLDERS))
        self.check(moved)
        before = snapshot(self.root)
        self.mac("tidy")
        self.assertEqual(snapshot(self.root), before)
        # the Mac folder in desktop/: the same voices and moods, nothing to change
        d = desktop(self.home)
        self.assertFalse(d.tidy())
        self.assertEqual(snapshot(self.root), before)
        seen = d.all()
        self.assertEqual({v["id"]: os.path.basename(v["folder"]) for v in seen}, ids)
        for v in seen:
            self.assertEqual(sorted(v["moods"]), sorted(MOODS))
            self.assertEqual(d.mood_spec(v["id"], "sad")["audio"], os.path.join(v["folder"], "moods", "sad.wav"))
        # brought to "another machine" both ways, never twice
        there = os.path.join(self.home, "there")
        os.makedirs(os.path.join(there, "voices"))
        other = desktop(there)
        self.assertEqual((other.import_folder(self.root), other.import_folder(self.root)), (6, 0))
        self.assertEqual({v["id"]: os.path.basename(v["folder"]) for v in other.all()}.keys(), ids.keys())
        back = os.path.join(self.home, "back")
        self.assertEqual(self.mac("import", other.root, home=back), {"added": 6, "failed": ""})
        self.assertEqual(self.mac("import", other.root, home=back)["added"], 0)
        again = self.mac("tidy", home=back)
        self.assertEqual(sorted(v["id"] for v in again), sorted(ids))
        self.assertEqual(sorted(os.listdir(os.path.join(back, "voices"))), sorted(FOLDERS))
        self.check(again)

    def test_a_rename_waits_for_the_task(self):
        vid = self.mac("make", self.ask("names.json", ["Before"]))[0]["id"]
        got = self.mac("busy", vid)
        self.assertEqual((got["held"], got["folder"]), ("Before", "Renamed"))
        self.assertEqual(got["audio"], os.path.join(self.root, "Renamed", "reference.wav"))
        self.assertEqual(self.mac("retry", vid)["audio"], got["audio"])


if __name__ == "__main__":
    unittest.main()
