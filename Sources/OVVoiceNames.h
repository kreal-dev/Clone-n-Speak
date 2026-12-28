#import <Foundation/Foundation.h>

/// How a voice folder is named and which id it keeps. The same rules as desktop/app/store.py (folder_base, folder_name, folder_ok).
/// Lengths are counted in code points, the name is NFC, and two names that differ only in case are one name.

static const NSUInteger OVVoiceFolderLimit = 60;

static inline NSUInteger OVCodePoints(NSString *s) { return [s lengthOfBytesUsingEncoding:NSUTF32LittleEndianStringEncoding] / 4; }

static inline NSString *OVCodePointPrefix(NSString *s, NSUInteger count) {
    NSUInteger i = 0;
    for (NSUInteger n = 0; i < s.length && n < count; n++) i += CFStringIsSurrogateHighCharacter([s characterAtIndex:i]) && i + 1 < s.length ? 2 : 1;
    return [s substringToIndex:i];
}

static inline NSString *OVTrimTail(NSString *s) {
    while ([s hasSuffix:@" "] || [s hasSuffix:@"."]) s = [s substringToIndex:s.length - 1];
    return s;
}

/// The folder name a voice called `name` asks for.
static inline NSString *OVVoiceFolderBase(NSString *name) {
    NSMutableString *s = [(name ?: @"").precomposedStringWithCanonicalMapping mutableCopy];
    for (NSUInteger i = 0; i < s.length; i++) {
        unichar c = [s characterAtIndex:i];
        if (c < 32 || c == 127 || (c < 128 && strchr("<>:\"/\\|?*", (char)c))) [s replaceCharactersInRange:NSMakeRange(i, 1) withString:@"_"];
    }
    while ([s hasPrefix:@" "] || [s hasPrefix:@"."]) [s deleteCharactersInRange:NSMakeRange(0, 1)];
    NSString *r = OVTrimTail(OVCodePointPrefix(s, OVVoiceFolderLimit));
    if (!r.length) return @"Voice";
    NSRange dot = [r rangeOfString:@"." options:NSLiteralSearch];
    NSString *stem = dot.location == NSNotFound ? r : [r substringToIndex:dot.location];
    while ([stem hasSuffix:@" "]) stem = [stem substringToIndex:stem.length - 1];
    NSString *up = stem.uppercaseString;
    BOOL device = [@[@"CON", @"PRN", @"AUX", @"NUL", @"CONIN$", @"CONOUT$"] containsObject:up]
        || (up.length == 4 && ([up hasPrefix:@"COM"] || [up hasPrefix:@"LPT"]) && [@"0123456789¹²³" rangeOfString:[up substringFromIndex:3]].location != NSNotFound);
    if (device) r = OVTrimTail(OVCodePointPrefix([NSString stringWithFormat:@"%@_%@", stem, [r substringFromIndex:stem.length]], OVVoiceFolderLimit));
    return r;
}

static inline NSString *OVVoiceFolderNumbered(NSString *base, NSUInteger n) {
    NSString *suffix = [NSString stringWithFormat:@" %lu", (unsigned long)n];
    return [OVTrimTail(OVCodePointPrefix(base, OVVoiceFolderLimit - suffix.length)) stringByAppendingString:suffix];
}

static inline NSString *OVVoiceFolderKey(NSString *name) { return name.precomposedStringWithCanonicalMapping.lowercaseString; }

/// `taken`: OVVoiceFolderKey of everything else in the voices folder.
static inline NSString *OVVoiceFolderName(NSString *name, NSSet<NSString *> *taken) {
    NSString *base = OVVoiceFolderBase(name), *r = base;
    for (NSUInteger n = 2; [taken containsObject:OVVoiceFolderKey(r)]; n++) r = OVVoiceFolderNumbered(base, n);
    return r;
}

/// Whether `current` may stay: it is the name itself, or a numbered one while the name itself is taken.
static inline BOOL OVVoiceFolderOK(NSString *current, NSString *name, NSSet<NSString *> *taken) {
    NSString *base = OVVoiceFolderBase(name);
    if ([current isEqualToString:base]) return YES;   // literal: a decomposed (NFD) name is not the same
    NSInteger n = [current componentsSeparatedByString:@" "].lastObject.integerValue;
    return n >= 2 && [current isEqualToString:OVVoiceFolderNumbered(base, (NSUInteger)n)] && [taken containsObject:OVVoiceFolderKey(base)];
}

static inline BOOL OVVoiceIdValid(id s) {
    if (![s isKindOfClass:NSString.class]) return NO;
    NSRange r = [s rangeOfString:@"[A-Za-z0-9-]{8,64}" options:NSRegularExpressionSearch];
    return r.location == 0 && r.length == [s length];
}

/// A folder of an earlier version: named by the id itself, no "id" in meta.plist.
static inline BOOL OVVoiceFolderIsOldId(NSString *folder) { return [[NSUUID alloc] initWithUUIDString:folder] != nil; }
