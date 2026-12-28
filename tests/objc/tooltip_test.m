// deps: OVDesign.m OVUI.m OVTheme.m OVLocale.m OVPlayerBar.m OVWaveformView.m OVTrim.m
// Tooltips of our own controls: refreshing the hover area must leave the areas the system keeps its tooltips in.
#import <Cocoa/Cocoa.h>
#import "OVDesign.h"

@interface OVSettings : NSObject
@end
@implementation OVSettings   // OVDesign.m reads the RAM size from it; a button never does
+ (double)physicalMemoryGB { return 16; }
@end

static NSUInteger Foreign(NSView *v) {
    NSUInteger n = 0;
    for (NSTrackingArea *a in v.trackingAreas) if (a.owner != v) n++;
    return n;
}

int main(void) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        NSWindow *w = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 300, 100) styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:NO];
        NSButton *b = OVGhostButton(@"", @"list.bullet.rectangle", nil, NULL);
        b.toolTip = @"What this button does";
        b.frame = NSMakeRect(20, 20, 60, 36);
        [w.contentView addSubview:b];
        for (int i = 0; i < 3; i++) [b updateTrackingAreas];   // scrolling and resizing do this
        NSUInteger own = b.trackingAreas.count - Foreign(b);
        printf("own %lu, system %lu\n", (unsigned long)own, (unsigned long)Foreign(b));
        if (own != 1) { printf("FAIL: the hover area is not kept to one\n"); return 1; }
        NSTrackingArea *tip = [[NSTrackingArea alloc] initWithRect:b.bounds options:NSTrackingMouseEnteredAndExited | NSTrackingActiveAlways owner:w userInfo:nil];
        [b addTrackingArea:tip];
        [b updateTrackingAreas];
        if (![b.trackingAreas containsObject:tip]) { printf("FAIL: an area of the system was removed\n"); return 1; }
        printf("tooltip: ok\n");
    }
    return 0;
}
