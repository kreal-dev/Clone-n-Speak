// deps: OVDragOut.m OVPlayer.m
// Dragging a take out: names, the two forms on a private pasteboard, and the owner's file left as it was.
#import "OVDragOut.h"

static int failures;
#define CHECK(x) do { if (!(x)) { failures++; fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #x); } } while (0)

int main(void) {
    @autoreleasepool {
        NSString *old = @"/o/2026-12-27 10.00.00 Hello.wav";
        CHECK([OVDragName(@"Hello: how are\nyou?", old) isEqualToString:@"Hello how are you.wav"]);
        CHECK([OVDragName(@"  .hidden  ", old) isEqualToString:@"hidden.wav"]);
        CHECK([OVDragName(@"", old) isEqualToString:@"Hello.wav"] && [OVDragName(nil, old) isEqualToString:@"Hello.wav"]);
        NSString *lng = [@"" stringByPaddingToLength:100 withString:@"abcdefghi " startingAtIndex:0];
        CHECK(OVDragName(lng, old).stringByDeletingPathExtension.length <= 40);
        NSString *emoji = [[@"" stringByPaddingToLength:39 withString:@"a" startingAtIndex:0] stringByAppendingString:@"😀😀"];
        CHECK([OVDragName(emoji, old) UTF8String] != NULL);

        NSFileManager *fm = NSFileManager.defaultManager;
        NSString *dir = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        [fm createDirectoryAtPath:dir withIntermediateDirectories:YES attributes:nil error:nil];
        NSData *body = [@"sound" dataUsingEncoding:NSUTF8StringEncoding];
        NSString *copy = nil, *box = [dir stringByAppendingPathComponent:@"box"];
        [OVDragOut setFolder:box];
        for (NSString *ext in @[@"wav", @"m4a", @"flac"]) {
            NSString *src = [dir stringByAppendingPathComponent:[@"2026-12-27 10.00.00 Good morning." stringByAppendingString:ext]];
            [body writeToFile:src atomically:YES];
            OVDragOut *d = [OVDragOut dragOutFile:src text:@"Good morning"];
            NSString *want = [@"Good morning." stringByAppendingString:ext];
            NSPasteboard *pb = [NSPasteboard pasteboardWithUniqueName];
            CHECK([pb writeObjects:@[d]]);
            CHECK([pb.types containsObject:NSPasteboardTypeFileURL]);
            CHECK([NSFilePromiseReceiver.readableDraggedTypes firstObjectCommonWithArray:pb.types] != nil);   // Finder's way
            NSURL *url = [pb readObjectsForClasses:@[NSURL.class] options:nil].firstObject;                   // everyone else's
            CHECK([url.lastPathComponent isEqualToString:want] && ![url.path isEqualToString:src]);
            CHECK([[NSData dataWithContentsOfURL:url] isEqualToData:body]);
            copy = url.path;
            CHECK([[d.delegate filePromiseProvider:d fileNameForType:d.fileType] isEqualToString:want]);
            NSURL *to = [NSURL fileURLWithPath:[dir stringByAppendingPathComponent:want]];
            __block BOOL done = NO;
            [d.delegate filePromiseProvider:d writePromiseToURL:to completionHandler:^(NSError *e) { done = e == nil; }];
            CHECK(done && [[NSData dataWithContentsOfURL:to] isEqualToData:body]);
            CHECK([fm fileExistsAtPath:src]);
            [pb releaseGlobally];
        }
        // a press and a move on a label under the view reaches it; no drag session starts (the block returns nil)
        [NSApplication sharedApplication];
        OVDragOutView *v = [[OVDragOutView alloc] initWithFrame:NSMakeRect(0, 0, 300, 60)];
        NSTextField *title = [NSTextField labelWithString:@"A take"];
        NSStackView *row = [NSStackView stackViewWithViews:@[title]];
        row.frame = v.bounds;
        [v addSubview:row];
        __block int asked = 0;
        v.item = ^OVDragOut *{ asked++; return nil; };
        NSWindow *w = [[NSWindow alloc] initWithContentRect:v.frame styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
        w.releasedWhenClosed = NO;
        w.contentView = v;
        [w layoutIfNeeded];
        NSPoint at = [title convertPoint:NSMakePoint(5, 5) toView:nil];
        CHECK([v hitTest:at] == title);
        NSEvent *(^mouse)(NSEventType, CGFloat) = ^(NSEventType t, CGFloat dx) {
            return [NSEvent mouseEventWithType:t location:NSMakePoint(at.x + dx, at.y) modifierFlags:0 timestamp:0
                                  windowNumber:w.windowNumber context:nil eventNumber:0 clickCount:1 pressure:1];
        };
        [title mouseDown:mouse(NSEventTypeLeftMouseDown, 0)];
        [title mouseDragged:mouse(NSEventTypeLeftMouseDragged, 2)];
        CHECK(asked == 0);   // a click that trembles is not a drag
        [title mouseDragged:mouse(NSEventTypeLeftMouseDragged, 20)];
        CHECK(asked == 1);

        [OVDragOut cleanUp];   // the next start of the app: a video project still finds the file it was given
        CHECK(copy && [fm fileExistsAtPath:copy]);
        [fm removeItemAtPath:[dir stringByAppendingPathComponent:@"2026-12-27 10.00.00 Good morning.flac"] error:nil];
        [OVDragOut cleanUp];   // its take is gone, the other two are not
        CHECK(![fm fileExistsAtPath:copy]);
        CHECK([fm contentsOfDirectoryAtPath:box error:nil].count == 2);
        [@"/Volumes/no such disk/takes/a.wav" writeToFile:[[box stringByAppendingPathComponent:[fm contentsOfDirectoryAtPath:box error:nil].firstObject]
            stringByAppendingPathComponent:@".source"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
        [OVDragOut cleanUp];   // the disk is away, the take may still be on it
        CHECK([fm contentsOfDirectoryAtPath:box error:nil].count == 2);
        [fm removeItemAtPath:dir error:nil];
    }
    if (!failures) printf("dragout ok\n");
    return failures ? 1 : 0;
}
