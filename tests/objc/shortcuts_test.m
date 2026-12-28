// deps: OVShortcuts.m
// P5: space stays with texts and controls, ⌘F finds the visible search field.
#import <Cocoa/Cocoa.h>
#import "OVShortcuts.h"

@interface KeyView : NSView @end
@implementation KeyView
- (void)keyDown:(NSEvent *)e { [super keyDown:e]; }
@end

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "failed: %s (line %d)\n", #x, __LINE__); return 1; } } while (0)

int main(void) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        CHECK(OVSpaceIsForPlayer(nil));
        CHECK(OVSpaceIsForPlayer([NSView new]));
        CHECK(!OVSpaceIsForPlayer([NSTextView new]));
        CHECK(!OVSpaceIsForPlayer([NSTextField new]));
        CHECK(!OVSpaceIsForPlayer([NSButton new]));
        CHECK(!OVSpaceIsForPlayer([NSSlider new]));
        CHECK(!OVSpaceIsForPlayer([KeyView new]));
        NSView *root = [NSView new], *box = [NSView new];
        NSTextField *search = [NSTextField new];
        search.identifier = @"search";
        [root addSubview:box];
        [box addSubview:search];
        CHECK(OVSearchFieldIn(root) == search);
        box.hidden = YES;
        CHECK(OVSearchFieldIn(root) == nil);
    }
    return 0;
}
