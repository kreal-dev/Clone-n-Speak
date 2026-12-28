// deps: OVNotify.m OVJobStore.m OVJobs.m OVPaths.m OVLocale.m
// Who is told about finished work: the rule, then real jobs and download events with a fake notification center.
#import "OVNotify.h"

static int failures;
#define CHECK(x) do { if (!(x)) { failures++; fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #x); } } while (0)

@interface Center : NSObject <OVNoticeCenter>
@property int asked;
@property NSMutableArray<NSDictionary *> *posted;
@end
@implementation Center
- (void)askPermission { self.asked++; }
- (void)post:(NSDictionary *)n { [self.posted addObject:n]; }
@end

@interface Runner : NSObject <OVJobRunner>
@property OVJobContext *ctx;
@end
static Runner *current;
@implementation Runner
- (void)start:(OVJob *)job context:(OVJobContext *)ctx { self.ctx = ctx; current = self; }
- (void)stop:(OVJob *)job { [self.ctx failWithError:@"stopped"]; }
@end

static void spin(double s) { [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:s]]; }
static void download(NSString *event, NSString *repo, NSString *title) {
    [NSNotificationCenter.defaultCenter postNotificationName:OVModelDownloadNotification object:title
                                                    userInfo:@{@"event": event, @"repo": repo, @"error": @"no network"}];
}

int main(void) {
    @autoreleasepool {
        // the rule
        CHECK(!OVNoticeFor(@"synth", OVJobSucceeded, 30, NO, @"t", nil));
        CHECK([OVNoticeFor(@"synth", OVJobSucceeded, 31, NO, @"t", nil)[@"page"] isEqual:@"synth"]);
        CHECK(!OVNoticeFor(@"synth", OVJobSucceeded, 90, YES, @"t", nil));
        for (NSString *k in @[@"batch", @"train", @"voxtrain", @"rvc_train", OVWorkModelDownload]) {
            NSDictionary *ok = OVNoticeFor(k, OVJobSucceeded, 1, NO, @"n", nil), *bad = OVNoticeFor(k, OVJobFailed, 1, NO, @"n", @"why");
            CHECK(ok && bad && ![ok[@"title"] isEqual:bad[@"title"]] && [bad[@"body"] containsString:@"why"]);
            CHECK(!OVNoticeFor(k, OVJobSucceeded, 1, YES, @"n", nil));
            CHECK(!OVNoticeFor(k, OVJobStopped, 100, NO, @"n", nil));
            CHECK(!OVNoticeFor(k, OVJobInterrupted, 100, NO, @"n", nil));
        }
        CHECK([OVNoticeFor(@"rvc_train", OVJobSucceeded, 1, NO, @"n", nil)[@"page"] isEqual:@"training"]);
        CHECK([OVNoticeFor(OVWorkModelDownload, OVJobSucceeded, 1, NO, @"n", nil)[@"page"] isEqual:@"models"]);
        CHECK(!OVNoticeFor(@"convert", OVJobSucceeded, 100, NO, @"n", nil));
        // a process without a bundle id never reaches the system center
        CHECK(![[OVSystemNotices alloc] initWithOpen:^(NSString *p) {}]);

        NSString *root = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        OVJobs *jobs = [OVJobs jobsWithRoot:root];
        for (NSString *k in @[@"synth", @"batch"])
            [jobs registerKind:k lane:OVJobLaneCompute retryable:NO title:^NSString *(NSDictionary *r) { return k; }
                       factory:^id<OVJobRunner>(OVJob *j) { return [Runner new]; } onSuccess:nil];
        Center *c = [Center new];
        c.posted = [NSMutableArray array];
        OVNotify *n = [[OVNotify alloc] initWithJobs:jobs center:c];
        __block BOOL active = NO;
        n.appActive = ^{ return active; };
        n.longSpeech = 0.3;
        CHECK(c.asked == 0);   // nothing at launch

        // short speech: neither asked nor told
        [jobs submitKind:@"synth" request:@{} origin:@"app" onFinish:nil error:nil]; spin(0.1);
        [current.ctx succeedWithResult:nil outputs:@[]]; spin(0.5);
        CHECK(c.asked == 0 && c.posted.count == 0);
        // long speech
        [jobs submitKind:@"synth" request:@{} origin:@"app" onFinish:nil error:nil]; spin(0.6);
        CHECK(c.asked == 1);
        [current.ctx succeedWithResult:nil outputs:@[]]; spin(0.3);
        CHECK(c.posted.count == 1 && [c.posted.lastObject[@"page"] isEqual:@"synth"]);
        // a batch: asked at its start, told once about its failure; silent when in front, when stopped, when not ours
        [jobs submitKind:@"batch" request:@{} origin:@"app" onFinish:nil error:nil]; spin(0.3);
        CHECK(c.asked == 2);
        [current.ctx failWithError:@"disk full"]; spin(0.5);
        CHECK(c.posted.count == 2 && [c.posted.lastObject[@"body"] containsString:@"disk full"]);
        active = YES;
        [jobs submitKind:@"batch" request:@{} origin:@"app" onFinish:nil error:nil]; spin(0.3);
        [current.ctx succeedWithResult:nil outputs:@[]]; spin(0.5);
        active = NO;
        OVJob *j = [jobs submitKind:@"batch" request:@{} origin:@"app" onFinish:nil error:nil]; spin(0.3);
        [jobs stop:j]; spin(0.5);
        [jobs submitKind:@"batch" request:@{} origin:@"api" onFinish:nil error:nil]; spin(0.3);
        [current.ctx succeedWithResult:nil outputs:@[]]; spin(0.5);
        CHECK(c.posted.count == 2);

        // a model that brings a second file set: one notice, with the model's name
        download(@"start", @"a/model", @"Speech model");
        download(@"done", @"a/model", @"Speech model");
        download(@"start", @"a/tokenizer", nil);
        spin(0.2);
        CHECK(c.posted.count == 2);
        download(@"done", @"a/tokenizer", nil);
        spin(0.2);
        CHECK(c.posted.count == 3 && [c.posted.lastObject[@"body"] isEqual:@"Speech model"]);
        download(@"start", @"a", @"A"); download(@"start", @"b", @"B");   // two models side by side: each is told
        download(@"done", @"a", @"A"); spin(0.2);
        download(@"cancelled", @"b", @"B"); spin(0.2);
        CHECK(c.posted.count == 4 && [c.posted.lastObject[@"body"] isEqual:@"A"]);
        [c.posted removeLastObject];
        CHECK([OVNoticeFor(@"edge_tts", OVJobSucceeded, 31, NO, @"t", nil)[@"page"] isEqual:@"synth"]);
        download(@"start", @"b", @"Other"); download(@"cancelled", @"b", @"Other"); spin(0.2);
        CHECK(c.posted.count == 3);
        download(@"start", @"b", @"Other"); download(@"failed", @"b", @"Other"); spin(0.2);
        CHECK(c.posted.count == 4 && [c.posted.lastObject[@"body"] containsString:@"no network"]);
        [NSFileManager.defaultManager removeItemAtPath:root error:nil];
    }
    if (!failures) printf("notify ok\n");
    return failures ? 1 : 0;
}
