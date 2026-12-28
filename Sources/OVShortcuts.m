#import "OVShortcuts.h"

BOOL OVSpaceIsForPlayer(NSResponder *focus) {
    if (!focus || [focus isKindOfClass:NSWindow.class]) return YES;
    if (![focus isKindOfClass:NSView.class] || [focus isKindOfClass:NSControl.class] || [focus isKindOfClass:NSText.class]) return NO;
    return [focus.class instanceMethodForSelector:@selector(keyDown:)] == [NSView instanceMethodForSelector:@selector(keyDown:)];
}

NSView *OVSearchFieldIn(NSView *root) {
    if (!root || root.hidden) return nil;
    if ([root.identifier isEqualToString:@"search"]) return root;
    for (NSView *v in root.subviews) {
        NSView *found = OVSearchFieldIn(v);
        if (found) return found;
    }
    return nil;
}
