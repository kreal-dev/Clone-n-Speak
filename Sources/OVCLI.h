// The `cns` command: a link in ~/.local/bin to the script inside the app (Foundation only, testable on its own).
// Nothing of the user's is replaced or edited: a file that is not our link stays, shell files are never written.
#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

typedef NS_ENUM(NSInteger, OVCLIState) {
    OVCLIAbsent,          // nothing there, or a link to another copy of the app: Install may write it
    OVCLIInstalled,       // the link points at this app
    OVCLIForeign,         // somebody else's file or link: left alone
};

/// <home>/.local/bin/cns
NSString *OVCLILinkPath(NSString *home);
OVCLIState OVCLIStateAt(NSString *source, NSString *home);
/// NO with *error when the link cannot be made, or the name is taken by something else.
BOOL OVCLIInstall(NSString *source, NSString *home, NSString *_Nullable *_Nullable error);
/// Is <home>/.local/bin one of the folders of this PATH value?
BOOL OVCLIPathHasBin(NSString *path, NSString *home);
/// The PATH a new Terminal window gets: the login shell is asked (nil when it does not answer in 3 s). Not on the main thread.
NSString *_Nullable OVCLIShellPath(NSString *shell);

NS_ASSUME_NONNULL_END
