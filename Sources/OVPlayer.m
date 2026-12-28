// The one audio player of the app, and what it tells macOS: Now Playing and the media keys.
#import "OVPages.h"
#import <AVFAudio/AVFAudio.h>
#import <MediaPlayer/MediaPlayer.h>

NSNotificationName const OVPlayerDidChangeNotification = @"OVPlayerDidChange";

NSString *OVNameWithoutDate(NSString *path) {
    NSString *name = path.lastPathComponent.stringByDeletingPathExtension;
    NSString *rest = [name stringByReplacingOccurrencesOfString:@"^\\d{4}-\\d{2}-\\d{2} \\d{2}\\.\\d{2}\\.\\d{2} *"
                                                     withString:@"" options:NSRegularExpressionSearch range:NSMakeRange(0, name.length)];
    return rest.length ? rest : name;
}

#pragma mark - The system side

@interface OVSystemNowPlaying : NSObject <OVNowPlaying>
@end

@implementation OVSystemNowPlaying
- (void)takeCommandsFor:(OVPlayer *)player {
    MPRemoteCommandCenter *c = MPRemoteCommandCenter.sharedCommandCenter;
    __weak OVPlayer *w = player;
    [c.playCommand addTargetWithHandler:^MPRemoteCommandHandlerStatus(MPRemoteCommandEvent *e) {
        dispatch_async(dispatch_get_main_queue(), ^{ [w remotePlay]; });
        return MPRemoteCommandHandlerStatusSuccess;
    }];
    [c.pauseCommand addTargetWithHandler:^MPRemoteCommandHandlerStatus(MPRemoteCommandEvent *e) {
        dispatch_async(dispatch_get_main_queue(), ^{ [w remotePause]; });
        return MPRemoteCommandHandlerStatusSuccess;
    }];
    [c.togglePlayPauseCommand addTargetWithHandler:^MPRemoteCommandHandlerStatus(MPRemoteCommandEvent *e) {
        dispatch_async(dispatch_get_main_queue(), ^{ [w remoteToggle]; });
        return MPRemoteCommandHandlerStatusSuccess;
    }];
    [c.changePlaybackPositionCommand addTargetWithHandler:^MPRemoteCommandHandlerStatus(MPRemoteCommandEvent *e) {
        NSTimeInterval t = ((MPChangePlaybackPositionCommandEvent *)e).positionTime;
        dispatch_async(dispatch_get_main_queue(), ^{ [w seek:t]; });
        return MPRemoteCommandHandlerStatusSuccess;
    }];
}
- (void)showInfo:(NSDictionary *)info state:(NSInteger)state {
    MPNowPlayingInfoCenter *center = MPNowPlayingInfoCenter.defaultCenter;
    center.nowPlayingInfo = info ? @{MPMediaItemPropertyTitle: info[@"title"], MPMediaItemPropertyArtist: info[@"artist"],
                                     MPMediaItemPropertyPlaybackDuration: info[@"duration"],
                                     MPNowPlayingInfoPropertyElapsedPlaybackTime: info[@"elapsed"],
                                     MPNowPlayingInfoPropertyPlaybackRate: info[@"rate"]} : nil;
    center.playbackState = state == OVPlayPlaying ? MPNowPlayingPlaybackStatePlaying
                         : state == OVPlayPaused ? MPNowPlayingPlaybackStatePaused : MPNowPlayingPlaybackStateStopped;
}
@end

#pragma mark - Player

@interface OVPlayer () <AVAudioPlayerDelegate>
@property (nullable) AVAudioPlayer *player;
@property (readwrite, nullable) NSString *currentPath;
@property (nullable, copy) NSString *lastPath;
@property (nullable, copy) NSDictionary *about;   // title and artist of the loaded file
@property BOOL took;                              // the media commands are ours from the first playback on
@end

@implementation OVPlayer
+ (instancetype)shared {
    static OVPlayer *s;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ s = [OVPlayer new]; s.nowPlaying = [OVSystemNowPlaying new]; });
    return s;
}
- (void)changed {
    if (self.took) {
        NSDictionary *info = nil;
        if (self.currentPath) info = @{@"title": self.about[@"title"] ?: OVNameWithoutDate(self.currentPath), @"artist": self.about[@"artist"] ?: @"",
                                       @"duration": @(self.duration), @"elapsed": @(self.currentTime), @"rate": @(self.playing ? 1.0 : 0.0)};
        [self.nowPlaying showInfo:info state:!info ? OVPlayStopped : self.playing ? OVPlayPlaying : OVPlayPaused];
    }
    [NSNotificationCenter.defaultCenter postNotificationName:OVPlayerDidChangeNotification object:self];
}
- (void)toggle:(NSString *)path {
    if ([self.currentPath isEqualToString:path]) [self pauseOrResume];
    else [self play:path];
}
- (BOOL)playing { return self.player.playing; }
- (NSTimeInterval)currentTime { return self.player.currentTime; }
- (NSTimeInterval)duration { return self.player.duration; }
- (void)pauseOrResume {
    if (!self.player) return;
    if (self.player.playing) [self.player pause]; else [self.player play];
    [self changed];
}
- (void)remotePlay {
    if (self.player) { if (!self.player.playing) [self pauseOrResume]; }
    else if (self.lastPath && [NSFileManager.defaultManager fileExistsAtPath:self.lastPath]) [self play:self.lastPath];
}
- (BOOL)canToggle { return self.player != nil || (self.lastPath && [NSFileManager.defaultManager fileExistsAtPath:self.lastPath]); }
- (void)remotePause { if (self.player.playing) [self pauseOrResume]; }
- (void)remoteToggle { if (self.player.playing) [self remotePause]; else [self remotePlay]; }
- (void)seek:(NSTimeInterval)t {
    self.player.currentTime = MAX(0, MIN(t, self.player.duration));
    [self changed];
}
- (void)play:(NSString *)path {
    [self.player stop];
    self.player = [[AVAudioPlayer alloc] initWithContentsOfURL:[NSURL fileURLWithPath:path] error:nil];
    self.player.delegate = self;
    self.currentPath = [self.player play] ? path : nil;
    if (self.currentPath) {
        self.lastPath = path;
        self.about = self.describe ? self.describe(path) : nil;
        if (!self.took && self.nowPlaying) { self.took = YES; [self.nowPlaying takeCommandsFor:self]; }
    }
    [self changed];
}
- (void)forgetLast { self.lastPath = nil; }
- (void)stop {
    [self.player stop];
    self.player = nil;
    self.currentPath = nil;
    [self changed];
}
- (void)audioPlayerDidFinishPlaying:(AVAudioPlayer *)p successfully:(BOOL)ok {
    if (p != self.player) return;
    self.player = nil;
    self.currentPath = nil;
    [self changed];
}
@end
