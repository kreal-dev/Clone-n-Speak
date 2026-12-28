#import "OVCLI.h"
#import "OVLocale.h"
#import <signal.h>

NSString *OVCLILinkPath(NSString *home) { return [home stringByAppendingPathComponent:@".local/bin/cns"]; }

/// A link some copy of the app made (the app was moved or renamed since): safe to point elsewhere.
static BOOL IsOurs(NSString *target) { return [target hasSuffix:@".app/Contents/Resources/cns"] && [target containsString:@"Clone'n'Speak"]; }

OVCLIState OVCLIStateAt(NSString *source, NSString *home) {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *link = OVCLILinkPath(home);
    NSDictionary *a = [fm attributesOfItemAtPath:link error:nil];     // does not follow the link
    if (!a) return OVCLIAbsent;
    if (![a.fileType isEqualToString:NSFileTypeSymbolicLink]) return OVCLIForeign;
    NSString *target = [fm destinationOfSymbolicLinkAtPath:link error:nil] ?: @"";
    if ([target isEqualToString:source]) return OVCLIInstalled;
    return IsOurs(target) ? OVCLIAbsent : OVCLIForeign;
}

static BOOL Fail(NSString **error, NSString *why) {
    if (error) *error = why;
    return NO;
}

BOOL OVCLIInstall(NSString *source, NSString *home, NSString **error) {
    NSFileManager *fm = NSFileManager.defaultManager;
    if ([source containsString:@"/AppTranslocation/"] || [source hasPrefix:@"/Volumes/"])
        return Fail(error, L(@"Move Clone'n'Speak to Applications first: the command would stop working."));
    if (![fm fileExistsAtPath:source]) return Fail(error, L(@"The command is missing from the app. Reinstall Clone'n'Speak."));
    OVCLIState state = OVCLIStateAt(source, home);
    NSString *link = OVCLILinkPath(home);
    if (state == OVCLIInstalled) return YES;
    if (state == OVCLIForeign)
        return Fail(error, [NSString stringWithFormat:L(@"%@ already exists and is not from Clone'n'Speak. It was left as it is."), link]);
    NSError *e = nil;
    [fm createDirectoryAtPath:link.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:&e];
    if ([fm destinationOfSymbolicLinkAtPath:link error:nil]) [fm removeItemAtPath:link error:nil];   // our own old link
    if (![fm createSymbolicLinkAtPath:link withDestinationPath:source error:&e])                      // fails if a file appeared meanwhile
        return Fail(error, [NSString stringWithFormat:L(@"The command could not be installed: %@"), e.localizedDescription]);
    return YES;
}

BOOL OVCLIPathHasBin(NSString *path, NSString *home) {
    NSString *bin = OVCLILinkPath(home).stringByDeletingLastPathComponent;
    for (NSString *p in [path componentsSeparatedByString:@":"])
        if ([p.stringByExpandingTildeInPath.stringByStandardizingPath isEqualToString:bin.stringByStandardizingPath]) return YES;
    return NO;
}

NSString *OVCLIShellPath(NSString *shell) {
    if (![NSFileManager.defaultManager isExecutableFileAtPath:shell]) return nil;
    NSTask *t = [NSTask new];
    t.executableURL = [NSURL fileURLWithPath:shell];
    t.arguments = @[@"-ilc", @"printf '\\ncns-path:%s\\n' \"$PATH\""];
    // a file, not a pipe: something the rc files leave running would hold a pipe open for ever
    NSString *tmp = [NSTemporaryDirectory() stringByAppendingPathComponent:[@"cns-path-" stringByAppendingString:NSUUID.UUID.UUIDString]];
    if (![NSFileManager.defaultManager createFileAtPath:tmp contents:nil attributes:@{NSFilePosixPermissions: @0600}]) return nil;
    t.standardOutput = [NSFileHandle fileHandleForWritingAtPath:tmp];
    t.standardInput = NSFileHandle.fileHandleWithNullDevice;
    t.standardError = NSFileHandle.fileHandleWithNullDevice;
    dispatch_semaphore_t done = dispatch_semaphore_create(0);
    t.terminationHandler = ^(NSTask *x) { dispatch_semaphore_signal(done); };
    BOOL answered = [t launchAndReturnError:nil];
    if (answered && dispatch_semaphore_wait(done, dispatch_time(DISPATCH_TIME_NOW, 3 * NSEC_PER_SEC))) {
        kill(t.processIdentifier, SIGKILL);       // an interactive shell ignores SIGTERM
        answered = NO;
    }
    NSData *d = answered ? [NSData dataWithContentsOfFile:tmp] : nil;
    [NSFileManager.defaultManager removeItemAtPath:tmp error:nil];
    if (!d) return nil;
    NSString *text = [[NSString alloc] initWithData:d encoding:NSUTF8StringEncoding];
    for (NSString *line in [text componentsSeparatedByString:@"\n"])
        if ([line hasPrefix:@"cns-path:"]) return [line substringFromIndex:@"cns-path:".length];
    return nil;
}
