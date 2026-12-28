#import "OVVoiceSample.h"

static NSString *In(OVVoice *v, NSString *name) { return [v.folder stringByAppendingPathComponent:name]; }

BOOL OVKeepSample(OVVoice *v, NSString *wav, BOOL fresh, BOOL omniVoice, NSError **error) {
    NSFileManager *fm = NSFileManager.defaultManager;
    // a new sample still waiting for "Clone voice" wins over reference.wav, so a newer take must replace that one
    BOOL held = v.ready || [fm fileExistsAtPath:In(v, @"reference.new.wav")] || (!omniVoice && [fm fileExistsAtPath:v.referencePath]);
    NSString *dst = held ? In(v, @"reference.new.wav") : v.referencePath;
    [fm removeItemAtPath:dst error:nil];
    // The kept original belonged to the sample being replaced; a stale one would later be "restored" instead of this
    // sample. While the old sample is still there (no OmniVoice), its original is only set aside.
    if (fresh) {
        NSString *orig = In(v, @"reference.orig.wav"), *aside = In(v, @"reference.prev.orig.wav");
        if (!omniVoice && held && ![fm fileExistsAtPath:aside]) [fm moveItemAtPath:orig toPath:aside error:nil];
        else [fm removeItemAtPath:orig error:nil];
    }
    if (![fm copyItemAtPath:wav toPath:dst error:error]) return NO;
    if (fresh) v.design = nil;   // the voice now speaks from a recording, not from a description
    if (!held) v.seconds = OVAudioDuration(dst);
    return YES;
}

void OVAdoptSample(OVVoice *v, NSString *audio, NSString *pending, NSString *trimmed) {
    NSFileManager *fm = NSFileManager.defaultManager;
    if (trimmed.length && [fm fileExistsAtPath:trimmed]) {
        NSString *orig = In(v, @"reference.orig.wav");
        if (![fm fileExistsAtPath:orig]) [fm moveItemAtPath:audio toPath:orig error:nil];
        [fm removeItemAtPath:audio error:nil];
        [fm moveItemAtPath:trimmed toPath:audio error:nil];
    } else trimmed = nil;
    if (pending) {
        [fm removeItemAtPath:v.referencePath error:nil];
        [fm moveItemAtPath:pending toPath:v.referencePath error:nil];
        [fm removeItemAtPath:In(v, @"reference.prev.orig.wav") error:nil];
    }
    if (pending || trimmed) {   // a profile made from another sample no longer fits
        [fm removeItemAtPath:v.promptPath error:nil];
        [fm removeItemAtPath:In(v, @"prompt.pt") error:nil];
        v.accented = NO;
    }
}
