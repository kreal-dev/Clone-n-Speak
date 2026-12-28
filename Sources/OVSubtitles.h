#import <Cocoa/Cocoa.h>
#import "OVStore.h"

NS_ASSUME_NONNULL_BEGIN

/// Subtitles of a take with the time of every word (cns_subtitles.py): <take>.srt, .vtt and .words.json next to the recording.
@interface OVSubtitles : NSObject
/// Shows them; makes them first when there are none (a job, Whisper is downloaded when it is missing).
/// `status` gets one-line messages; it is called on the main queue.
+ (void)showForTake:(OVGeneration *)take window:(nullable NSWindow *)window status:(void (^)(NSString *text))status;
@end

NS_ASSUME_NONNULL_END
