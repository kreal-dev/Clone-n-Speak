#import "OVDragOut.h"
#import "OVPages.h"
#import "OVPauseTag.h"

NSString *OVDragName(NSString *text, NSString *path) {
    NSCharacterSet *bad = [NSCharacterSet characterSetWithCharactersInString:@"/\\:?*\"<>|\n\r\t"];
    NSString *words = [[OVStripPauses(text) componentsSeparatedByCharactersInSet:bad] componentsJoinedByString:@" "];
    words = [words stringByReplacingOccurrencesOfString:@" {2,}" withString:@" " options:NSRegularExpressionSearch range:NSMakeRange(0, words.length)];
    NSMutableCharacterSet *edge = [NSMutableCharacterSet whitespaceCharacterSet];
    [edge addCharactersInString:@"."];   // a leading dot would hide the file
    words = [words stringByTrimmingCharactersInSet:edge];
    if (words.length > 40) {
        words = [words substringToIndex:[words rangeOfComposedCharacterSequenceAtIndex:40].location];
        words = [words stringByTrimmingCharactersInSet:edge];
    }
    if (!words.length) words = OVNameWithoutDate(path);
    return [words stringByAppendingPathExtension:path.pathExtension] ?: path.lastPathComponent;
}

static NSString *gFolder;
static NSString *DragRoot(void) { return gFolder ?: [NSTemporaryDirectory() stringByAppendingPathComponent:@"clonenspeak-dragged"]; }
/// A disk that is not connected is not a deleted take.
static BOOL OnMissingDisk(NSString *path) {
    NSArray *c = path.pathComponents;
    return c.count > 3 && [c[1] isEqualToString:@"Volumes"] && ![NSFileManager.defaultManager fileExistsAtPath:[@"/Volumes" stringByAppendingPathComponent:c[2]]];
}
static NSString *const kSourceFile = @".source";   // beside each copy: the path of the take it was made from

@interface OVDragOut ()
@property (copy) NSString *source, *name;
@property (copy, nullable) NSString *copied;
@end

@implementation OVDragOut
+ (instancetype)dragOutFile:(NSString *)path text:(NSString *)text {
    UTType *type = [UTType typeWithFilenameExtension:path.pathExtension] ?: UTTypeAudio;
    OVDragOut *d = [[OVDragOut alloc] init];
    d.fileType = type.identifier;
    d.delegate = d;
    d.source = path;
    d.name = OVDragName(text, path);
    return d;
}

+ (void)setFolder:(NSString *)folder { gFolder = [folder copy]; }
+ (void)cleanUp {
    NSFileManager *fm = NSFileManager.defaultManager;
    for (NSString *name in [fm contentsOfDirectoryAtPath:DragRoot() error:nil]) {
        NSString *dir = [DragRoot() stringByAppendingPathComponent:name];
        NSString *source = [NSString stringWithContentsOfFile:[dir stringByAppendingPathComponent:kSourceFile] encoding:NSUTF8StringEncoding error:nil];
        if (source.length && ([fm fileExistsAtPath:source] || OnMissingDisk(source))) continue;
        [fm removeItemAtPath:dir error:nil];
    }
}

/// A copy (an APFS clone, so it costs nothing) under the name the receiver should see.
- (nullable NSURL *)copyURL {
    if (!self.copied || ![NSFileManager.defaultManager fileExistsAtPath:self.copied]) {
        NSString *dir = [DragRoot() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        [NSFileManager.defaultManager createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:nil];
        NSString *to = [dir stringByAppendingPathComponent:self.name];
        self.copied = [NSFileManager.defaultManager copyItemAtPath:self.source toPath:to error:nil] ? to : nil;
        [self.source writeToFile:[dir stringByAppendingPathComponent:kSourceFile] atomically:YES encoding:NSUTF8StringEncoding error:nil];
    }
    return self.copied ? [NSURL fileURLWithPath:self.copied] : nil;
}

- (NSArray<NSPasteboardType> *)writableTypesForPasteboard:(NSPasteboard *)pb {
    return [[super writableTypesForPasteboard:pb] arrayByAddingObject:NSPasteboardTypeFileURL];
}
- (NSPasteboardWritingOptions)writingOptionsForType:(NSPasteboardType)type pasteboard:(NSPasteboard *)pb {
    return [type isEqualToString:NSPasteboardTypeFileURL] ? 0 : [super writingOptionsForType:type pasteboard:pb];
}
- (id)pasteboardPropertyListForType:(NSPasteboardType)type {
    if (![type isEqualToString:NSPasteboardTypeFileURL]) return [super pasteboardPropertyListForType:type];
    return [[self copyURL] pasteboardPropertyListForType:type];
}

- (NSString *)filePromiseProvider:(NSFilePromiseProvider *)p fileNameForType:(NSString *)type { return self.name; }
- (void)filePromiseProvider:(NSFilePromiseProvider *)p writePromiseToURL:(NSURL *)url completionHandler:(void (^)(NSError *))done {
    NSError *e = nil;
    [NSFileManager.defaultManager copyItemAtURL:[NSURL fileURLWithPath:self.source] toURL:url error:&e];
    done(e);
}
@end

@implementation OVDragOutView {
    NSEvent *_down;
    OVDragOut *_dragging;   // the pasteboard keeps only a weak hold on the promise's delegate
}
- (BOOL)mouseDownCanMoveWindow { return NO; }
- (void)mouseDown:(NSEvent *)e { _down = e; }
- (void)mouseDragged:(NSEvent *)e {
    if (!_down || hypot(e.locationInWindow.x - _down.locationInWindow.x, e.locationInWindow.y - _down.locationInWindow.y) < 4) return;
    OVDragOut *d = self.item ? self.item() : nil;
    NSEvent *down = _down;
    _down = nil;
    if (!d) return;
    _dragging = d;
    NSDraggingItem *item = [[NSDraggingItem alloc] initWithPasteboardWriter:d];
    NSImage *icon = [NSWorkspace.sharedWorkspace iconForContentType:[UTType typeWithIdentifier:d.fileType] ?: UTTypeAudio];
    NSPoint at = [self convertPoint:down.locationInWindow fromView:nil];
    [item setDraggingFrame:NSMakeRect(at.x - 16, at.y - 16, 32, 32) contents:icon];
    [self beginDraggingSessionWithItems:@[item] event:down source:self];
}
- (NSDragOperation)draggingSession:(NSDraggingSession *)s sourceOperationMaskForDraggingContext:(NSDraggingContext)c {
    return NSDragOperationCopy;
}
@end
