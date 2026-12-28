// deps: OVPlayer.m
// The player and Now Playing, with a fake system side: no media keys are taken and the sound is silence.
#import "OVPages.h"

static int failures;
#define CHECK(x) do { if (!(x)) { failures++; fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #x); } } while (0)

@interface Fake : NSObject <OVNowPlaying>
@property int taken;
@property NSMutableArray *states;
@property NSDictionary *info;
@end
@implementation Fake
- (void)takeCommandsFor:(OVPlayer *)p { self.taken++; }
- (void)showInfo:(NSDictionary *)info state:(NSInteger)state { self.info = info; [self.states addObject:@(state)]; }
@end

static void writeSilence(NSString *path, double seconds) {
    uint32_t rate = 8000, n = (uint32_t)(rate * seconds) * 2, riff = 36 + n, fmt = 16, br = rate * 2;
    uint16_t pcm = 1, ch = 1, align = 2, bits = 16;
    NSMutableData *d = [NSMutableData data];
#define PUT(v) [d appendBytes:&v length:sizeof v]
    [d appendBytes:"RIFF" length:4]; PUT(riff); [d appendBytes:"WAVEfmt " length:8];
    PUT(fmt); PUT(pcm); PUT(ch); PUT(rate); PUT(br); PUT(align); PUT(bits);
    [d appendBytes:"data" length:4]; PUT(n);
    [d increaseLengthBy:n];
    [d writeToFile:path atomically:YES];
}
static void spin(double s) { [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:s]]; }

int main(void) {
    @autoreleasepool {
        CHECK([OVNameWithoutDate(@"/a/2026-12-27 10.00.00 Hello there.wav") isEqualToString:@"Hello there"]);
        CHECK([OVNameWithoutDate(@"/a/plain name.m4a") isEqualToString:@"plain name"]);

        NSString *dir = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        [NSFileManager.defaultManager createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:nil];
        NSString *a = [dir stringByAppendingPathComponent:@"2026-12-27 10.00.00 First.wav"];
        NSString *b = [dir stringByAppendingPathComponent:@"2026-12-27 10.00.01 Second.wav"];
        writeSilence(a, 5); writeSilence(b, 0.3);

        OVPlayer *p = [OVPlayer new];
        Fake *f = [Fake new];
        f.states = [NSMutableArray array];
        p.nowPlaying = f;
        p.describe = ^NSDictionary *(NSString *path) { return [path isEqualToString:a] ? @{@"title": @"Text start", @"artist": @"Anna"} : nil; };

        // nothing has played: the media keys are not ours and nothing is published
        [p stop]; [p remoteToggle]; [p remotePlay];
        CHECK(f.taken == 0 && f.states.count == 0 && !p.currentPath);

        [p play:a];
        if (!p.currentPath) { printf("no audio output, playback checks skipped\n"); return failures ? 1 : 0; }
        CHECK(f.taken == 1 && [f.states.lastObject isEqual:@(OVPlayPlaying)]);
        CHECK([f.info[@"title"] isEqual:@"Text start"] && [f.info[@"artist"] isEqual:@"Anna"]);
        [p remotePause];
        CHECK(!p.playing && [f.states.lastObject isEqual:@(OVPlayPaused)] && [f.info[@"rate"] isEqual:@0.0]);
        [p remotePause];
        CHECK(!p.playing);
        [p remotePlay];
        CHECK(p.playing && [f.states.lastObject isEqual:@(OVPlayPlaying)]);
        [p remoteToggle];
        CHECK(!p.playing && [f.states.lastObject isEqual:@(OVPlayPaused)]);
        [p remoteToggle];
        CHECK(p.playing);
        [p seek:2];
        CHECK([f.info[@"elapsed"] doubleValue] > 1.9);
        [p stop];
        CHECK([f.states.lastObject isEqual:@(OVPlayStopped)] && !f.info);

        // the end of a file, then "play" starts it again; the file name stands in for an unknown text
        [p play:b];
        CHECK([f.info[@"title"] isEqual:@"Second"] && f.taken == 1);
        for (int i = 0; i < 60 && p.currentPath; i++) spin(0.1);
        CHECK(!p.currentPath && [f.states.lastObject isEqual:@(OVPlayStopped)] && !f.info);
        [p remotePlay];
        CHECK([p.currentPath isEqualToString:b]);
        [p stop];
        [p forgetLast];
        [p remotePlay];
        CHECK(!p.currentPath);
        [p play:b]; [p stop];
        [NSFileManager.defaultManager removeItemAtPath:b error:nil];
        [p remoteToggle];
        CHECK(!p.currentPath);
        [NSFileManager.defaultManager removeItemAtPath:dir error:nil];
    }
    if (!failures) printf("nowplaying ok\n");
    return failures ? 1 : 0;
}
