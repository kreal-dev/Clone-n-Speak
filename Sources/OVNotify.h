#import <Cocoa/Cocoa.h>
#import "OVJobs.h"

NS_ASSUME_NONNULL_BEGIN

/// Posted by OVModels. object: the model's title (nil for a part another model brings along); userInfo: @"repo",
/// @"event" = @"start" | @"done" | @"failed" | @"cancelled", @"error" for failed.
#define OVModelDownloadNotification @"OVModelDownload"
/// The kind a model download is judged as (downloads are not tasks).
#define OVWorkModelDownload @"model_download"

/// Who is told about what: @{@"title", @"body", @"page"} or nil for silence. `name` says which work it was.
NSDictionary<NSString *, NSString *> *_Nullable OVNoticeFor(NSString *kind, OVJobState state, NSTimeInterval seconds, BOOL appActive,
                                                            NSString *name, NSString *_Nullable error);

@protocol OVNoticeCenter <NSObject>
- (void)askPermission;
- (void)post:(NSDictionary<NSString *, NSString *> *)notice;
@end

/// Watches long work and tells macOS about its end while the app is in the background.
@interface OVNotify : NSObject
- (instancetype)initWithJobs:(OVJobs *)jobs center:(id<OVNoticeCenter>)center;
@property (nonatomic, copy) BOOL (^appActive)(void);
@property (nonatomic) NSTimeInterval longSpeech;   // 30 s
@end

/// UNUserNotificationCenter; nil in a process without a bundle id, where it would crash. `open` runs on a click.
@interface OVSystemNotices : NSObject <OVNoticeCenter>
- (nullable instancetype)initWithOpen:(void (^)(NSString *page))open;
@end

NS_ASSUME_NONNULL_END
