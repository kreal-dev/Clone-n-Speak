// deps: OVVoiceSample.m OVStore.m OVPaths.m OVModels.m OVDownloader.m OVRuntime.m OVLocale.m OVMemory.m OVWorker.m OVNetwork.m OVJobs.m OVJobStore.m OVPrivacyCatalog.m
#import <Foundation/Foundation.h>
#import "OVVoiceSample.h"

static int gFailures = 0;
#define ASSERT(cond) do { if (!(cond)) { gFailures++; fprintf(stderr, "FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond); } } while (0)

static NSFileManager *FM(void) { return NSFileManager.defaultManager; }
static NSString *In(OVVoice *v, NSString *n) { return [v.folder stringByAppendingPathComponent:n]; }
static void Put(NSString *path, NSString *text) { [text writeToFile:path atomically:YES encoding:NSUTF8StringEncoding error:nil]; }
static NSString *Read(NSString *path) { return [NSString stringWithContentsOfFile:path encoding:NSUTF8StringEncoding error:nil]; }

/// A voice with a saved sample "old" and no voice profile: what "Clone voice" without OmniVoice leaves.
static OVVoice *Voice(NSString *text) {
    OVVoice *v = [OVVoice new];
    v.folder = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
    [FM() createDirectoryAtPath:v.folder withIntermediateDirectories:YES attributes:nil error:nil];
    v.refText = text;
    Put(v.referencePath, @"old");
    return v;
}

static NSString *Take(NSString *text) {
    NSString *p = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
    Put(p, text);
    return p;
}

static void testErasedTextKeepsBothSamples(void) {
    OVVoice *v = Voice(@"");
    Put(In(v, @"reference.orig.wav"), @"full old");
    ASSERT(OVKeepSample(v, Take(@"take1"), YES, NO, nil));
    ASSERT([Read(v.referencePath) isEqualToString:@"old"]);
    ASSERT([Read(In(v, @"reference.new.wav")) isEqualToString:@"take1"]);
    ASSERT([Read(In(v, @"reference.prev.orig.wav")) isEqualToString:@"full old"]);
    ASSERT(OVKeepSample(v, Take(@"take2"), YES, NO, nil));
    OVAdoptSample(v, In(v, @"reference.new.wav"), In(v, @"reference.new.wav"), nil);
    ASSERT([Read(v.referencePath) isEqualToString:@"take2"]);
    ASSERT(![FM() fileExistsAtPath:In(v, @"reference.new.wav")]);
    ASSERT(![FM() fileExistsAtPath:In(v, @"reference.prev.orig.wav")]);
}

static void testNewRecordingDropsDesign(void) {
    OVVoice *v = Voice(@"text");
    v.design = @"a calm voice";
    ASSERT(OVKeepSample(v, Take(@"better"), NO, NO, nil));   // the improved version of the same sample
    ASSERT([v.design isEqualToString:@"a calm voice"]);
    ASSERT(OVKeepSample(v, Take(@"mine"), YES, NO, nil));
    ASSERT(v.design == nil);
}

/// As before with OmniVoice: a sample that was never cloned into a profile is simply replaced.
static void testWithOmniVoice(void) {
    OVVoice *v = Voice(@"text");
    Put(In(v, @"reference.orig.wav"), @"full old");
    ASSERT(OVKeepSample(v, Take(@"take"), YES, YES, nil));
    ASSERT([Read(v.referencePath) isEqualToString:@"take"]);
    ASSERT(![FM() fileExistsAtPath:In(v, @"reference.new.wav")]);
    ASSERT(![FM() fileExistsAtPath:In(v, @"reference.orig.wav")]);
    Put(v.promptPath, @"profile");
    ASSERT(OVKeepSample(v, Take(@"next"), YES, YES, nil));
    ASSERT([Read(v.referencePath) isEqualToString:@"take"]);
    ASSERT([Read(In(v, @"reference.new.wav")) isEqualToString:@"next"]);
}

/// A take recorded without OmniVoice waits beside the sample; OmniVoice is downloaded; the next take replaces it.
static void testPendingTakeThenOmniVoice(void) {
    OVVoice *v = Voice(@"text");
    ASSERT(OVKeepSample(v, Take(@"take2"), YES, NO, nil));
    ASSERT(OVKeepSample(v, Take(@"take3"), YES, YES, nil));
    ASSERT([Read(In(v, @"reference.new.wav")) isEqualToString:@"take3"]);
    ASSERT([Read(v.referencePath) isEqualToString:@"old"]);
}

static void testLongSampleKeepsOriginal(void) {
    OVVoice *v = Voice(@"");
    Put(v.promptPath, @"profile of another sample");
    NSString *cut = In(v, @"reference.trimmed.wav");
    Put(cut, @"best part");
    OVAdoptSample(v, v.referencePath, nil, cut);
    ASSERT([Read(v.referencePath) isEqualToString:@"best part"]);
    ASSERT([Read(In(v, @"reference.orig.wav")) isEqualToString:@"old"]);
    ASSERT(![FM() fileExistsAtPath:v.promptPath]);
}

int main(void) {
    @autoreleasepool {
        testErasedTextKeepsBothSamples();
        testNewRecordingDropsDesign();
        testWithOmniVoice();
        testPendingTakeThenOmniVoice();
        testLongSampleKeepsOriginal();
    }
    if (gFailures) { fprintf(stderr, "%d failure(s)\n", gFailures); return 1; }
    printf("voicesample_test: ok\n");
    return 0;
}
