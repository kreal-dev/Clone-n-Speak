// The keyboard shortcuts of the main menu that need a decision of their own (P5).
#import <Cocoa/Cocoa.h>

NS_ASSUME_NONNULL_BEGIN

/// Space is the player's only while nothing that would use it has the focus: not a text, not a control,
/// not a view with its own keys.
BOOL OVSpaceIsForPlayer(NSResponder *_Nullable focus);

/// The visible search field of a page (identifier "search"), or nil: ⌘F goes there.
NSView *_Nullable OVSearchFieldIn(NSView *_Nullable root);

NS_ASSUME_NONNULL_END
