#import "OVNotify.h"
#import "OVLocale.h"
#import <UserNotifications/UserNotifications.h>

static const NSTimeInterval kLongSpeech = 30;

static BOOL IsSpeech(NSString *kind) { return [kind isEqualToString:@"synth"] || [kind isEqualToString:@"edge_tts"]; }
static BOOL IsTraining(NSString *kind) { return [@[@"train", @"voxtrain", @"rvc_train"] containsObject:kind]; }

static NSDictionary *Judge(NSString *kind, OVJobState state, NSTimeInterval seconds, BOOL appActive, NSString *name, NSString *error, NSTimeInterval longSpeech) {
    if (appActive || (state != OVJobSucceeded && state != OVJobFailed)) return nil;
    BOOL ok = state == OVJobSucceeded;
    NSString *title, *page;
    if (IsSpeech(kind)) {
        if (seconds <= longSpeech) return nil;
        title = ok ? L(@"Speech is ready") : L(@"Speech failed");
        page = @"synth";
    } else if ([kind isEqualToString:@"batch"]) {
        title = ok ? L(@"Batch is ready") : L(@"Batch failed");
        page = @"jobs";
    } else if (IsTraining(kind)) {
        title = ok ? L(@"Training is finished") : L(@"Training failed");
        page = [kind isEqualToString:@"train"] ? @"voices" : @"training";   // "train" teaches a voice its language, on Voices
    } else if ([kind isEqualToString:OVWorkModelDownload]) {
        title = ok ? L(@"Model downloaded") : L(@"Model download failed");
        page = @"models";
    } else return nil;
    return @{@"title": title, @"body": !ok && error.length ? [NSString stringWithFormat:@"%@: %@", name, error] : name, @"page": page};
}

NSDictionary *OVNoticeFor(NSString *kind, OVJobState state, NSTimeInterval seconds, BOOL appActive, NSString *name, NSString *error) {
    return Judge(kind, state, seconds, appActive, name, error, kLongSpeech);
}

@implementation OVNotify {
    OVJobs *_jobs;
    id<OVNoticeCenter> _center;
    NSMutableDictionary<NSString *, NSNumber *> *_watched;   // job id → permission already asked for it
    NSMutableSet<NSString *> *_parts;                         // repos on their way that another model brought along
    NSString *_held;                                          // the model waiting for its part
}

- (instancetype)initWithJobs:(OVJobs *)jobs center:(id<OVNoticeCenter>)center {
    if ((self = [super init])) {
        _jobs = jobs;
        _center = center;
        _watched = [NSMutableDictionary dictionary];
        _parts = [NSMutableSet set];
        _longSpeech = kLongSpeech;
        _appActive = ^{ return (BOOL)NSApp.isActive; };
        [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(jobsChanged) name:OVJobsDidChangeNotification object:nil];
        [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(download:) name:OVModelDownloadNotification object:nil];
    }
    return self;
}
- (void)dealloc { [NSNotificationCenter.defaultCenter removeObserver:self]; }

- (void)say:(NSString *)kind state:(OVJobState)state seconds:(NSTimeInterval)s name:(NSString *)name error:(NSString *)error {
    NSDictionary *n = Judge(kind, state, s, self.appActive(), name, error, self.longSpeech);
    if (n) [_center post:n];
}

/// Changes may arrive merged, so every look goes over the whole list: new work is noted, ended work is reported once.
- (void)jobsChanged {
    for (OVJob *j in _jobs.all) {
        NSString *ident = j.identifier;
        BOOL speech = IsSpeech(j.kind);
        if (![j.origin isEqualToString:@"app"] || !(speech || [j.kind isEqualToString:@"batch"] || IsTraining(j.kind))) continue;
        if (j.active) {
            if (j.state != OVJobRunning || _watched[ident].boolValue) { if (!_watched[ident]) _watched[ident] = @NO; continue; }
            _watched[ident] = @YES;
            if (!speech) [_center askPermission];
            else {   // speech is long only once it has run that long
                __weak OVNotify *w = self;
                dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(self.longSpeech * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{ [w stillSpeaking:j]; });
            }
        } else if (_watched[ident]) {
            [_watched removeObjectForKey:ident];
            NSTimeInterval s = j.started && j.finished ? [j.finished timeIntervalSinceDate:j.started] : 0;
            [self say:j.kind state:j.state seconds:s name:j.title error:j.error];
        }
    }
}
- (void)stillSpeaking:(OVJob *)j { if (j.active) [_center askPermission]; }

- (void)download:(NSNotification *)n {
    NSString *event = n.userInfo[@"event"], *repo = n.userInfo[@"repo"] ?: @"", *error = n.userInfo[@"error"], *name = n.object;
    if ([event isEqualToString:@"start"]) { if (!name) [_parts addObject:repo]; [_center askPermission]; return; }
    [_parts removeObject:repo];
    BOOL ok = [event isEqualToString:@"done"];
    if (!name) {   // a part: it ends what its model waited for
        name = _held;
        if (!_parts.count) _held = nil;
        if (!name || _parts.count) return;
    }
    if ([event isEqualToString:@"failed"]) { [self say:OVWorkModelDownload state:OVJobFailed seconds:0 name:name error:error]; return; }
    if (!ok) return;
    // a model may start its second file set right after it is done: look once that had its chance
    dispatch_async(dispatch_get_main_queue(), ^{
        if (self->_parts.count) self->_held = name;
        else [self say:OVWorkModelDownload state:OVJobSucceeded seconds:0 name:name error:nil];
    });
}
@end

@interface OVSystemNotices () <UNUserNotificationCenterDelegate>
@end

@implementation OVSystemNotices {
    void (^_open)(NSString *);
}
- (instancetype)initWithOpen:(void (^)(NSString *))open {
    if (!NSBundle.mainBundle.bundleIdentifier) return nil;
    if ((self = [super init])) {
        _open = [open copy];
        UNUserNotificationCenter.currentNotificationCenter.delegate = self;   // asks nothing; a click can start the app
    }
    return self;
}
- (void)askPermission {   // the system asks the person once; a refusal is fine, posting then does nothing
    [UNUserNotificationCenter.currentNotificationCenter requestAuthorizationWithOptions:UNAuthorizationOptionAlert | UNAuthorizationOptionSound
                                                                    completionHandler:^(BOOL granted, NSError *e) {}];
}
- (void)post:(NSDictionary *)notice {
    UNMutableNotificationContent *c = [UNMutableNotificationContent new];
    c.title = notice[@"title"];
    c.body = notice[@"body"];
    c.sound = UNNotificationSound.defaultSound;
    c.userInfo = @{@"page": notice[@"page"]};
    [UNUserNotificationCenter.currentNotificationCenter addNotificationRequest:[UNNotificationRequest requestWithIdentifier:NSUUID.UUID.UUIDString content:c trigger:nil]
                                                        withCompletionHandler:nil];
}
- (void)userNotificationCenter:(UNUserNotificationCenter *)center willPresentNotification:(UNNotification *)n
         withCompletionHandler:(void (^)(UNNotificationPresentationOptions))done {
    done(0);   // asked only while the app is in front: then the window itself says it
}
- (void)userNotificationCenter:(UNUserNotificationCenter *)center didReceiveNotificationResponse:(UNNotificationResponse *)response
         withCompletionHandler:(void (^)(void))done {
    NSString *page = response.notification.request.content.userInfo[@"page"];
    BOOL clicked = [response.actionIdentifier isEqualToString:UNNotificationDefaultActionIdentifier];
    dispatch_async(dispatch_get_main_queue(), ^{
        if (clicked && page) self->_open(page);
        done();
    });
}
@end
