// deps: OVDesign.m OVUI.m OVTheme.m OVLocale.m OVPlayerBar.m OVWaveformView.m OVTrim.m
// The window takes any width: controls that are told to fill a column must not hold it narrow, and the player's line grows.
#import <Cocoa/Cocoa.h>
#import "OVDesign.h"
#import "OVUI.h"
#import "OVPlayerBar.h"

@interface OVSettings : NSObject
@end
@implementation OVSettings   // OVDesign.m reads the RAM size from it
+ (double)physicalMemoryGB { return 16; }
@end

static NSView *Find(NSView *v, NSString *cls) {
    if ([v.className isEqualToString:cls]) return v;
    for (NSView *s in v.subviews) { NSView *f = Find(s, cls); if (f) return f; }
    return nil;
}

int main(void) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        NSArray *views = @[[OVSegmented segmentedWithItems:@[@[@"One", @""], @[@"Two", @""]]], [OVPlayerBar new]];
        NSViewController *c = [NSViewController new];
        c.view = OVPageScroll(views);
        NSWindow *w = [NSWindow windowWithContentViewController:c];
        w.styleMask |= NSWindowStyleMaskResizable;
        int bad = 0;
        for (NSNumber *n in @[@500, @1200, @640]) {
            [w setFrame:NSMakeRect(0, 0, n.doubleValue, 400) display:NO];
            [w layoutIfNeeded];
            CGFloat line = Find(w.contentView, @"OVScrubber").frame.size.width;
            printf("asked %.0f, window %.0f, player line %.0f\n", n.doubleValue, w.frame.size.width, line);
            if (fabs(w.frame.size.width - n.doubleValue) > 1 || line < n.doubleValue - 220) bad++;
        }
        if (bad) { printf("FAIL: the window or the player does not follow\n"); return 1; }
        printf("resize: ok\n");
    }
    return 0;
}
