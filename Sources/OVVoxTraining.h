#import <Cocoa/Cocoa.h>

NS_ASSUME_NONNULL_BEGIN

/// Teaching VoxCPM2 a voice from the user's recordings (a LoRA): the second half of the Training page. The work is one job of
/// kind "voxtrain": the recordings are cut into phrases with their texts (prepare_dataset), then trained (train_lora) in the
/// speech engine. Stop during training saves the voice as it is; it can be continued later.
@interface OVVoxTraining : NSObject
+ (void)registerJobKind;
/// The run of this folder name is queued or training now: none of its files may be deleted.
+ (BOOL)isTraining:(NSString *)slug;
@property (readonly) NSView *view;
- (void)refresh;
/// Letters, digits, - and _ of a name, spaces as _, at most 40; nil when nothing is left.
+ (nullable NSString *)slugForName:(NSString *)name;
@end

NS_ASSUME_NONNULL_END
