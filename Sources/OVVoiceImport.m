#import "OVVoiceImport.h"
#import "OVStore.h"
#import "OVPaths.h"
#import "OVLocale.h"
#import "OVVoiceNames.h"
#import <sys/stat.h>

/// Every symlink resolved; nil when the path leads nowhere.
static NSString *RealPath(NSString *path) {
    char buf[PATH_MAX];
    if (!path.length || !realpath(path.fileSystemRepresentation, buf)) return nil;
    return [NSFileManager.defaultManager stringWithFileSystemRepresentation:buf length:strlen(buf)];
}

/// The real path of `path` when it stays inside the (already resolved) folder `root` and is a regular file or a folder.
static NSString *Inside(NSString *path, NSString *root, BOOL folder) {
    NSString *real = RealPath(path);
    struct stat st;
    if (!real || ![real hasPrefix:[root stringByAppendingString:@"/"]] || stat(real.fileSystemRepresentation, &st) != 0) return nil;
    return (folder ? S_ISDIR(st.st_mode) : S_ISREG(st.st_mode)) ? real : nil;
}

static BOOL Matches(NSString *s, NSString *pattern) {
    NSRange r = [s rangeOfString:pattern options:NSRegularExpressionSearch];
    return r.location == 0 && r.length == s.length;
}

/// The files a voice consists of (see OVStore.m); anything else in the folder stays behind.
static BOOL IsVoiceFile(NSString *name) {
    return Matches(name, @"meta\\.plist|reference(\\.orig|\\.new)?\\.wav|preview\\.wav|prompt\\.(npz|pt)|(reference\\.)?studio\\.(json|wav|npz)|adapted-[A-Za-z0-9_.-]+\\.(npz|wav|json)");
}

@implementation OVVoiceImport

/// Copies one voice folder to `dst`, which must not exist yet; `meta` is written as its meta.plist.
+ (BOOL)copyVoice:(NSString *)src to:(NSString *)dst meta:(NSDictionary *)meta error:(NSError **)error {
    NSFileManager *fm = NSFileManager.defaultManager;
    // built next to the voices folder and moved in whole: a half-copied voice never shows up in the list
    NSString *tmp = [dst.stringByDeletingLastPathComponent.stringByDeletingLastPathComponent
                     stringByAppendingPathComponent:[@"voice-import-" stringByAppendingString:NSUUID.UUID.UUIDString]];
    if (![fm createDirectoryAtPath:tmp withIntermediateDirectories:YES attributes:nil error:error]) return NO;
    BOOL ok = YES;
    for (NSString *name in [fm contentsOfDirectoryAtPath:src error:nil]) {
        NSString *real = IsVoiceFile(name) ? Inside([src stringByAppendingPathComponent:name], src, NO) : nil;
        if (ok && real) ok = [fm copyItemAtPath:real toPath:[tmp stringByAppendingPathComponent:name] error:error];
    }
    NSString *moods = Inside([src stringByAppendingPathComponent:@"moods"], src, YES);
    for (NSString *name in moods ? [fm contentsOfDirectoryAtPath:moods error:nil] : @[]) {
        NSString *real = Matches(name, @"[A-Za-z0-9_-]+(\\.(orig|studio))?\\.(wav|npz|json)") ? Inside([moods stringByAppendingPathComponent:name], src, NO) : nil;
        if (!ok || !real) continue;
        NSString *into = [tmp stringByAppendingPathComponent:@"moods"];
        ok = [fm createDirectoryAtPath:into withIntermediateDirectories:YES attributes:nil error:error]
            && [fm copyItemAtPath:real toPath:[into stringByAppendingPathComponent:name] error:error];
    }
    if (ok) ok = [meta writeToFile:[tmp stringByAppendingPathComponent:@"meta.plist"] atomically:YES];
    // RENAME_EXCL refuses to replace an existing folder; the name goes in composed (NFC), as Windows and Linux read it
    if (ok) {
        NSString *to = [NSString stringWithFormat:@"%@/%@", dst.stringByDeletingLastPathComponent, dst.lastPathComponent];
        ok = renamex_np(tmp.fileSystemRepresentation, to.UTF8String, RENAME_EXCL) == 0;
        if (!ok && error) *error = [NSError errorWithDomain:NSPOSIXErrorDomain code:errno userInfo:nil];
    }
    if (!ok) [fm removeItemAtPath:tmp error:nil];
    return ok;
}

+ (NSInteger)importFolder:(NSString *)src into:(NSString *)voicesRoot failed:(NSString **)failed {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *root = RealPath(src);
    NSMutableArray<NSArray<NSString *> *> *found = [NSMutableArray array];   // @[folder name, resolved folder]
    if (root && Inside([root stringByAppendingPathComponent:@"meta.plist"], root, NO)) {
        [found addObject:@[src.stringByStandardizingPath.lastPathComponent, root]];
    } else if (root) {
        for (NSString *name in [[fm contentsOfDirectoryAtPath:root error:nil] sortedArrayUsingSelector:@selector(compare:)]) {
            NSString *dir = Inside([root stringByAppendingPathComponent:name], root, YES);
            if (dir && Inside([dir stringByAppendingPathComponent:@"meta.plist"], dir, NO)) [found addObject:@[name, dir]];
        }
    }
    [fm createDirectoryAtPath:voicesRoot withIntermediateDirectories:YES attributes:nil error:nil];
    NSInteger added = 0;
    for (NSArray<NSString *> *item in found) {
        NSDictionary *meta = [NSDictionary dictionaryWithContentsOfFile:[item[1] stringByAppendingPathComponent:@"meta.plist"]];
        if (!meta) continue;
        NSString *own = OVVoiceIdValid(meta[@"id"]) ? meta[@"id"] : OVVoiceFolderIsOldId(item[0]) ? item[0] : nil;
        NSData *sample = [NSData dataWithContentsOfFile:[item[1] stringByAppendingPathComponent:@"reference.wav"]];
        NSString *name = [meta[@"name"] isKindOfClass:NSString.class] ? meta[@"name"] : item[0];
        // what is here already: the same sample under the same name (and the same id, when it has one)
        BOOL here = NO, idTaken = NO;
        NSMutableSet<NSString *> *taken = [NSMutableSet set];
        for (NSString *other in [fm contentsOfDirectoryAtPath:voicesRoot error:nil]) {
            [taken addObject:OVVoiceFolderKey(other)];
            NSString *dir = [voicesRoot stringByAppendingPathComponent:other];
            NSDictionary *m = [NSDictionary dictionaryWithContentsOfFile:[dir stringByAppendingPathComponent:@"meta.plist"]];
            if (!m) continue;
            NSString *ident = OVVoiceIdValid(m[@"id"]) ? m[@"id"] : other;
            if (own && [ident isEqualToString:own]) idTaken = YES;
            NSData *theirs = [NSData dataWithContentsOfFile:[dir stringByAppendingPathComponent:@"reference.wav"]];
            if ((!own || [ident isEqualToString:own]) && [m[@"name"] ?: other isEqual:name] && (sample == theirs || [sample isEqual:theirs])) here = YES;
        }
        if (here) continue;
        NSMutableDictionary *copy = [meta mutableCopy];
        copy[@"id"] = own && !idTaken ? own : NSUUID.UUID.UUIDString;
        NSString *dst = [voicesRoot stringByAppendingPathComponent:OVVoiceFolderName(name, taken)];
        NSError *err = nil;
        if ([self copyVoice:item[1] to:dst meta:copy error:&err]) added++;
        else if (failed) *failed = err.localizedDescription ?: item[0];
    }
    return added;
}

+ (void)importFolder:(NSString *)src completion:(void (^)(NSInteger, NSString *))done {
    NSString *voices = [OVPaths voices];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        BOOL dir = NO;
        NSString *failed = nil;
        NSInteger added = 0;
        if ([NSFileManager.defaultManager fileExistsAtPath:src isDirectory:&dir] && dir)
            added = [self importFolder:src into:voices failed:&failed];
        else
            failed = L(@"Choose a folder with voices.");
        dispatch_async(dispatch_get_main_queue(), ^{
            [[OVVoices shared] reload];
            done(added, failed);
        });
    });
}

@end
