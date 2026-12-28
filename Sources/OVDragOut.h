#import <Cocoa/Cocoa.h>
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>

NS_ASSUME_NONNULL_BEGIN

/// The name a dragged take arrives with: the beginning of its text (no date) and the extension of `path`.
NSString *OVDragName(NSString *_Nullable text, NSString *path);

/// A take on its way out of the app. Finder gets a file promise; apps that only read public.file-url (messengers,
/// video editors) get a copy with the same name. The file in the output folder is never renamed or moved.
@interface OVDragOut : NSFilePromiseProvider <NSFilePromiseProviderDelegate>
+ (instancetype)dragOutFile:(NSString *)path text:(nullable NSString *)text;
/// Where the copies live. A video editor keeps using the file it was given, so they stay after the app quits.
+ (void)setFolder:(NSString *)folder;
/// Removes the copies of takes that are gone (on start and whenever the history changes).
+ (void)cleanUp;
@end

/// Its content can be dragged out as a file; controls inside keep their own mouse handling.
@interface OVDragOutView : NSView <NSDraggingSource>
/// The take under the view now: its file and text; nil = nothing to drag.
@property (nonatomic, copy, nullable) OVDragOut * _Nullable (^item)(void);
@end

NS_ASSUME_NONNULL_END
