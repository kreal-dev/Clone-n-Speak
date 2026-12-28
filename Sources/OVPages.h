#import <Cocoa/Cocoa.h>

NS_ASSUME_NONNULL_BEGIN

/// Post with object = page id (@"setup", @"synth", @"voices", @"models", @"settings", @"log").
extern NSNotificationName const OVNavigateNotification;
extern NSNotificationName const OVPlayerDidChangeNotification;

void OVNavigate(NSString *page);
/// Puts a text into the Speech page's field (undoable when the page is open) and shows the page.
extern NSNotificationName const OVOpenTextNotification;
void OVOpenInSpeech(NSString *text);
/// Whether the engine and a TTS model are both ready.
BOOL OVEverythingReady(void);

@class OVPlayer;

/// Where the player tells the system what it plays (Control Center, media keys); tests substitute their own.
@protocol OVNowPlaying <NSObject>
/// Called once, when something is played for the first time.
- (void)takeCommandsFor:(OVPlayer *)player;
/// info: @"title", @"artist", @"duration", @"elapsed", @"rate"; nil when nothing is loaded.
- (void)showInfo:(nullable NSDictionary *)info state:(NSInteger)state;
@end

typedef NS_ENUM(NSInteger, OVPlayState) { OVPlayStopped, OVPlayPlaying, OVPlayPaused };

/// "2026-12-27 10.00.00 Hello (2).wav" -> "Hello (2)".
NSString *OVNameWithoutDate(NSString *path);

/// Shared audio player for previews and generations.
@interface OVPlayer : NSObject
+ (instancetype)shared;
@property (nonatomic, nullable) id<OVNowPlaying> nowPlaying;   // shared: the system one
/// @"title" and @"artist" of a file the history knows; nil = the file name is shown.
@property (nonatomic, copy, nullable) NSDictionary * _Nullable (^describe)(NSString *path);
/// The play command of the keyboard and headphones: resumes, or starts the last file again after its end.
- (void)remotePlay;
- (void)remotePause;
- (void)remoteToggle;
@property (readonly) BOOL canToggle;   // something is loaded, or the last file can start again
@property (readonly, nullable) NSString *currentPath;   // loaded file (playing or paused)
@property (readonly) BOOL playing;
@property (readonly) NSTimeInterval currentTime, duration;
- (void)toggle:(NSString *)path;   // play ⇄ pause for the same file, switch otherwise
- (void)play:(NSString *)path;
- (void)pauseOrResume;
- (void)seek:(NSTimeInterval)t;
- (void)stop;
/// The play command no longer starts the last file again (a live take is about to sound).
- (void)forgetLast;
@end

@interface OVSetupPage : NSViewController @end
@interface OVSynthPage : NSViewController
- (void)synthesize:(nullable id)sender;
- (void)stop:(nullable id)sender;
- (void)saveAs:(nullable id)sender;
- (void)showSubtitles:(nullable id)sender;   // of the shown take, else of the newest one
- (void)playShownTake:(nullable id)sender;
/// Whether one of the actions above can do something now (menu items).
- (BOOL)allows:(SEL)action;
@end
@interface OVVoicesPage : NSViewController @end
@interface OVModelsPage : NSViewController @end
@interface OVSettingsPage : NSViewController @end
@interface OVLogPage : NSViewController @end
/// Stand-in for pages that are not built yet; the content container sets `pageId` after creating it.
@interface OVPlaceholderPage : NSViewController
@property (nonatomic, copy, nullable) NSString *pageId;
@end
/// Separation page: music removal now; the pro sub-plan adds the stem card.
extern NSNotificationName const OVSeparatorUseInToolsNotification;   // userInfo @"path": "Use in Audio Tools" hand-off
@interface OVSeparatorPage : NSViewController
/// The file "Use in Audio Tools" handed over (nil if none); Audio Tools may read it when it appears.
+ (nullable NSString *)pendingToolsInputPath;
@end
/// Audio Tools: analyzer, effects, formant / pitch, DeepFilterNet cleanup and conversion of any audio or video file.
@interface OVToolsPage : NSViewController @end
/// Pro-engine pages (16 GB tier); stubs until their own tasks land.
@interface OVConvertPage : NSViewController @end
@interface OVRealtimePage : NSViewController @end
@interface OVTrainingPage : NSViewController @end
@interface OVJobsPage : NSViewController @end
/// API & Bridge: the local API card here (8.6); the Bridge card is added by 8.7.
@interface OVAPIPage : NSViewController @end
@interface OVBlenderPage : NSViewController @end
/// Data & Privacy: what goes online, where files live, voice rights.
@interface OVPrivacyPage : NSViewController @end
@interface OVPluginsPage : NSViewController @end
/// Developer-only page with every OVDesign component (not in the sidebar; OVNavigate(@"gallery") or -OVStartPage gallery).
@interface OVGalleryPage : NSViewController @end

NS_ASSUME_NONNULL_END
