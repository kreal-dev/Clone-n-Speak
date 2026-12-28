// deps: OVStore.m OVNativeAccent.m OVVox.m OVUI.m OVDesign.m OVTheme.m OVPaths.m OVModels.m OVDownloader.m OVRuntime.m OVLocale.m OVMemory.m OVWorker.m OVNetwork.m OVJobs.m OVJobStore.m OVPrivacyCatalog.m
// V8b: samples ru/en/de x texts ru/en/de for both engines — the own language goes straight, another one through a narrator.
#import <Foundation/Foundation.h>
#import "OVStore.h"
#import "OVVox.h"
#import "OVNativeAccent.h"

static int gFailures = 0;
#define ASSERT(cond, ...) do { if (!(cond)) { gFailures++; \
    fprintf(stderr, "FAIL %s:%d  %s  -- %s\n", __FILE__, __LINE__, #cond, [[NSString stringWithFormat:@"" __VA_ARGS__] UTF8String]); } } while (0)

static void testRequests(void) {
    NSArray *langs = @[@"ru", @"en", @"de"];
    for (NSString *sample in langs) for (NSString *text in langs) {
        OVVoice *v = [OVVoice new];
        v.language = sample;
        v.refText = @"words";
        v.identifier = sample;
        v.name = sample;
        v.folder = [@(getenv("OV_DATA_DIR")) stringByAppendingPathComponent:sample];
        BOOL other = ![sample isEqualToString:text];
        NSMutableDictionary *omni = [@{@"cmd": @"synth", @"language": text, @"voice": [v workerSpecForLanguage:text]} mutableCopy];
        NSMutableDictionary *vox = [@{@"cmd": @"synth", @"language": text} mutableCopy];
        [OVVox fillRequest:vox voice:v mood:nil live:YES];
        for (NSMutableDictionary *req in @[omni, vox]) {
            [OVNativeAccent attach:req];
            ASSERT((req[@"voice"][@"adapt_prompt"] != nil) == other, "%@ -> %@: %@", sample, text, req);
            ASSERT((req[@"native"] != nil) == other, "%@ -> %@: %@", sample, text, req);
        }
        ASSERT([vox[@"vox"][@"live"] boolValue] == !other, "%@ -> %@", sample, text);
    }
}

/// S6c: a tag or an emotion in the person's own language gets Seed-VC for the emotion samples, and nothing else does.
static void testEmotionRequests(void) {
    OVVoice *v = [OVVoice new];
    v.language = @"ru";
    v.refText = @"words";
    v.identifier = @"ru";
    v.name = @"ru";
    v.folder = [@(getenv("OV_DATA_DIR")) stringByAppendingPathComponent:@"ru"];
    NSDictionary *own = [v workerSpecForLanguage:@"ru"];
    NSArray *cases = @[@[@"[angry] Hi", @{}, @YES], @[@"Hi [laughter] [pause 1]", @{}, @NO], @[@"Hi", @{@"emotion": @"angry"}, @YES],
                       @[@"[angry] Hi", @{@"engine": @"voxcpm2"}, @NO], @[@"Hi", @{}, @NO]];
    for (NSArray *c in cases) {
        NSMutableDictionary *req = [@{@"cmd": @"synth", @"language": @"ru", @"text": c[0], @"voice": own} mutableCopy];
        [req addEntriesFromDictionary:c[1]];
        [OVNativeAccent attach:req];
        ASSERT((req[@"native"] != nil) == [c[2] boolValue], "%@ %@", c[0], req);
        ASSERT(req[@"voice"][@"adapt_prompt"] == nil);
    }
}

static void testNewUser(void) {
    ASSERT(OVSetupIsNewUser(YES, NO, 0, 0));
    ASSERT(OVSetupIsNewUser(YES, YES, 0, 0));    // models already in the shared cache, no engine yet
    ASSERT(!OVSetupIsNewUser(YES, YES, 2, 5));   // reinstalling the engine
    ASSERT(!OVSetupIsNewUser(NO, NO, 0, 3));     // a deleted model
    ASSERT(!OVSetupIsNewUser(NO, YES, 0, 0));
}

static void testLine(void) {
    ASSERT(OVAccentLineFor(@"ru", @"ru", NO, NO, NO, YES, YES, NO) == OVAccentLineRecorded);
    ASSERT(OVAccentLineFor(@"ru", nil, NO, NO, NO, YES, YES, NO) == OVAccentLineRecorded);
    ASSERT(OVAccentLineFor(nil, @"en", NO, NO, NO, YES, YES, NO) == OVAccentLineRecorded);
    ASSERT(OVAccentLineFor(@"ru", @"en", NO, NO, YES, YES, YES, NO) == OVAccentLineInVoice);
    ASSERT(OVAccentLineFor(@"ru", @"en", NO, NO, NO, YES, YES, NO) == OVAccentLineDownload);
    ASSERT(OVAccentLineFor(@"ru", @"en", NO, NO, YES, NO, YES, NO) == OVAccentLineOff);
    ASSERT(OVAccentLineFor(@"ru", @"en", NO, YES, NO, NO, YES, NO) == OVAccentLineInVoice);   // trained: spoken from that sample
    ASSERT(OVAccentLineFor(@"ru", @"ja", NO, NO, NO, YES, NO, NO) == OVAccentLineInVoice);    // nothing a download would change
    ASSERT(OVAccentLineFor(@"ru", @"ru", YES, NO, NO, YES, YES, NO) == OVAccentLineDownload); // an accented sample
    ASSERT(OVAccentLineFor(@"ru", @"en", NO, NO, YES, YES, YES, YES) == OVAccentLineKeeps);    // a mood recording, the exact copy
    ASSERT(OVAccentLineFor(@"ru", @"ru", YES, NO, YES, NO, YES, NO) == OVAccentLineRecorded);
}

/// V12: the sliders of a mood never lie over the voice's own recording of it; other sliders stay.
static void testMoodRecording(void) {
    NSDictionary *cheerful = @{@"style": @{@"intonation": @0.6, @"energy": @0.5, @"pitch": @1.0, @"tone": @0.3, @"pauses": @0.9, @"volume": @2}};
    NSDictionary *calm = [OVSettings params:cheerful overRecordingOfMood:@"cheerful"][@"style"];
    ASSERT([calm[@"intonation"] doubleValue] == 0 && [calm[@"pitch"] doubleValue] == 0 && [calm[@"pauses"] doubleValue] == 1);
    ASSERT([calm[@"volume"] doubleValue] == 2);
    ASSERT([[OVSettings params:cheerful overRecordingOfMood:@"sad"] isEqual:cheerful]);
    ASSERT([[OVSettings params:cheerful overRecordingOfMood:nil] isEqual:cheerful]);
}

int main(void) {
    @autoreleasepool {
        [OVSettings registerDefaults];
        testMoodRecording();
        // an installed Seed-VC, as far as the app looks: the marker and its Python
        NSString *accent = [@(getenv("OV_DATA_DIR")) stringByAppendingPathComponent:@"accent"];
        NSString *bin = [accent stringByAppendingPathComponent:@".venv/bin"];
        NSFileManager *fm = NSFileManager.defaultManager;
        [fm createDirectoryAtPath:bin withIntermediateDirectories:YES attributes:nil error:nil];
        [fm createFileAtPath:[accent stringByAppendingPathComponent:@"ready"] contents:nil attributes:nil];
        [fm createFileAtPath:[bin stringByAppendingPathComponent:@"python"] contents:nil attributes:@{NSFilePosixPermissions: @0755}];
        ASSERT([OVNativeAccent shared].installed);
        testRequests();
        testLine();
        testEmotionRequests();
        testNewUser();
    }
    if (gFailures) { fprintf(stderr, "%d failure(s)\n", gFailures); return 1; }
    printf("accent_test: ok\n");
    return 0;
}
