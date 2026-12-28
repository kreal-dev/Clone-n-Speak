// deps: OVCLI.m OVLocale.m
// The `cns` link: made in a throwaway home, never over somebody else's file.
#import <Foundation/Foundation.h>
#import "OVCLI.h"

static int gFailures = 0;
#define ASSERT(cond, ...) do { if (!(cond)) { gFailures++; fprintf(stderr, "FAIL %s:%d  %s  ", __func__, __LINE__, #cond); \
    fprintf(stderr, "" __VA_ARGS__); fprintf(stderr, "\n"); } } while (0)

int main(void) {
    @autoreleasepool {
        NSFileManager *fm = NSFileManager.defaultManager;
        NSString *root = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        NSString *home = [root stringByAppendingPathComponent:@"home"];
        NSString *source = [root stringByAppendingPathComponent:@"Clone'n'Speak.app/Contents/Resources/cns"];
        [fm createDirectoryAtPath:source.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
        [fm createDirectoryAtPath:home withIntermediateDirectories:YES attributes:nil error:nil];
        [@"#!/bin/sh\n" writeToFile:source atomically:YES encoding:NSUTF8StringEncoding error:nil];
        NSString *link = OVCLILinkPath(home), *err = nil;
        ASSERT([link isEqualToString:[home stringByAppendingPathComponent:@".local/bin/cns"]], "where");
        ASSERT(OVCLIStateAt(source, home) == OVCLIAbsent, "nothing yet");
        ASSERT(OVCLIInstall(source, home, &err), "%s", err.UTF8String);
        ASSERT([[fm destinationOfSymbolicLinkAtPath:link error:nil] isEqualToString:source], "link");
        ASSERT(OVCLIStateAt(source, home) == OVCLIInstalled && OVCLIInstall(source, home, &err), "again is fine");

        // the app was moved: the old link is ours and is pointed at the new place
        [fm removeItemAtPath:link error:nil];
        [fm createSymbolicLinkAtPath:link withDestinationPath:@"/gone/Clone'n'Speak.app/Contents/Resources/cns" error:nil];
        ASSERT(OVCLIStateAt(source, home) == OVCLIAbsent && OVCLIInstall(source, home, &err), "our old link");
        ASSERT([[fm destinationOfSymbolicLinkAtPath:link error:nil] isEqualToString:source], "moved");

        // somebody else's file and somebody else's link stay
        [fm removeItemAtPath:link error:nil];
        [@"mine" writeToFile:link atomically:YES encoding:NSUTF8StringEncoding error:nil];
        err = nil;
        ASSERT(OVCLIStateAt(source, home) == OVCLIForeign && !OVCLIInstall(source, home, &err) && err.length, "file");
        ASSERT([[NSString stringWithContentsOfFile:link encoding:NSUTF8StringEncoding error:nil] isEqualToString:@"mine"], "untouched");
        [fm removeItemAtPath:link error:nil];
        [fm createSymbolicLinkAtPath:link withDestinationPath:@"/usr/bin/true" error:nil];
        ASSERT(!OVCLIInstall(source, home, &err), "foreign link");
        ASSERT([[fm destinationOfSymbolicLinkAtPath:link error:nil] isEqualToString:@"/usr/bin/true"], "untouched link");

        ASSERT(!OVCLIInstall(@"/Volumes/x/Clone'n'Speak.app/Contents/Resources/cns", home, &err), "disk image");
        NSString *bin = [home stringByAppendingPathComponent:@".local/bin"];
        ASSERT(OVCLIPathHasBin([NSString stringWithFormat:@"/usr/bin:%@/:/bin", bin], home), "in PATH");
        ASSERT(!OVCLIPathHasBin(@"/usr/bin:/bin", home) && !OVCLIPathHasBin(@"", home), "not in PATH");
        ASSERT([OVCLIShellPath(@"/bin/sh") containsString:@"/bin"], "the shell answers");
        ASSERT(OVCLIShellPath(@"/no/such/shell") == nil, "no shell");
        // an rc file that leaves something running in the background must not keep us waiting for it
        NSString *shell = [root stringByAppendingPathComponent:@"shell"];
        [@"#!/bin/sh\nsleep 20 &\nprintf '\\ncns-path:/x\\n'\n" writeToFile:shell atomically:YES encoding:NSUTF8StringEncoding error:nil];
        [fm setAttributes:@{NSFilePosixPermissions: @0755} ofItemAtPath:shell error:nil];
        NSDate *t0 = NSDate.date;
        ASSERT([OVCLIShellPath(shell) isEqualToString:@"/x"] && -t0.timeIntervalSinceNow < 5, "background child");
        [fm removeItemAtPath:root error:nil];
    }
    return gFailures ? 1 : 0;
}
