#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

/// "Bring voices from another computer…": a voice folder (meta.plist inside), or a folder that holds several.
/// The same rules as desktop/app/store.py import_folder.
@interface OVVoiceImport : NSObject
/// Copies the voices into `voicesRoot`, each into a folder named after it, and returns how many were added. A voice that is
/// there already (same sample and name) is skipped; an id another voice holds is replaced. Blocking; call off the main thread.
+ (NSInteger)importFolder:(NSString *)src into:(NSString *)voicesRoot failed:(NSString *_Nullable *_Nullable)failed;
/// The same into the app's voices off the main thread, then the store is reloaded and `done` runs on main.
+ (void)importFolder:(NSString *)src completion:(void (^)(NSInteger added, NSString *_Nullable error))done;
@end

NS_ASSUME_NONNULL_END
