#import "OVStore.h"
#import "OVVoiceNames.h"
#import <sys/stat.h>
#import "OVPauseTag.h"
#import "OVPaths.h"
#import "OVModels.h"
#import "OVLocale.h"
#import "OVMemory.h"
#import "OVWorker.h"
#import "OVJobs.h"
#import <AVFAudio/AVFAudio.h>

NSNotificationName const OVVoicesDidChangeNotification = @"OVVoicesDidChange";
NSNotificationName const OVHistoryDidChangeNotification = @"OVHistoryDidChange";

#pragma mark - Voices

/// id -> folder as the voices folder stands now (main thread): an OVVoice kept by a page still finds its files after a rename.
static NSMutableDictionary<NSString *, NSString *> *OVVoiceFolders(void) {
    static NSMutableDictionary *m;
    if (!m) m = [NSMutableDictionary dictionary];
    return m;
}

@implementation OVVoice
- (NSString *)folder { return (self.identifier ? OVVoiceFolders()[self.identifier] : nil) ?: _folder; }
- (NSString *)referencePath { return [self.folder stringByAppendingPathComponent:@"reference.wav"]; }
- (NSString *)promptPath { return [self.folder stringByAppendingPathComponent:@"prompt.npz"]; }
/// Voices cloned by the PyTorch versions have prompt.pt; the MLX engine re-encodes them from the sample.
- (BOOL)ready {
    NSFileManager *fm = NSFileManager.defaultManager;
    if ([fm fileExistsAtPath:self.promptPath]) return YES;
    return [fm fileExistsAtPath:[self.folder stringByAppendingPathComponent:@"prompt.pt"]] &&
           [fm fileExistsAtPath:self.referencePath] && self.refText.length > 0;
}
- (NSDictionary *)studio {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSData *data = [NSData dataWithContentsOfFile:[self.folder stringByAppendingPathComponent:@"studio.json"]];
    id mark = data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
    if (![mark isKindOfClass:NSDictionary.class] || ![mark[@"report"] isKindOfClass:NSDictionary.class]) return nil;
    BOOL inPlace = [mark[@"inplace"] boolValue];
    // made from another recording than the one there now: says nothing about it
    if ([[fm attributesOfItemAtPath:self.referencePath error:nil] fileSize] != [mark[@"size"] unsignedLongLongValue]) return nil;
    NSString *before = inPlace ? [self.folder stringByAppendingPathComponent:@"reference.orig.wav"] : self.referencePath;
    NSString *after = inPlace ? self.referencePath : [self.folder stringByAppendingPathComponent:@"studio.wav"];
    NSMutableArray *what = [NSMutableArray array];
    for (NSString *key in @[@"noise", @"hum", @"silence", @"volume", @"tone"])
        if ([mark[@"report"][key] boolValue]) [what addObject:key];
    if (!what.count || ![fm fileExistsAtPath:before] || ![fm fileExistsAtPath:after]) return nil;
    return @{@"done": what, @"before": before, @"after": after};
}
- (NSDictionary *)workerSpec {
    return @{@"prompt": self.promptPath, @"audio": self.referencePath, @"ref_text": self.refText ?: @""};
}
- (NSString *)adaptedPath:(NSString *)language ext:(NSString *)ext {
    return [self.folder stringByAppendingPathComponent:[NSString stringWithFormat:@"adapted-%@.%@", language, ext]];
}
- (NSString *)adaptedSamplePath:(NSString *)language { return [self adaptedPath:language ext:@"wav"]; }
- (BOOL)adaptsToLanguage:(NSString *)language {
    // a trained language is always spoken from its trained sample
    if (language.length && [NSFileManager.defaultManager fileExistsAtPath:[self adaptedPath:language ext:@"npz"]] && [self trainingInfo:language][@"trained"])
        return YES;
    return [OVSettings adaptAccent] && language.length && self.language.length && (![language isEqualToString:self.language] || self.accented);
}
- (NSString *)trainingBase:(NSString *)language {
    return [self.folder stringByAppendingPathComponent:[@"adapted-" stringByAppendingString:language]];
}
- (NSDictionary *)trainingInfo:(NSString *)language {
    NSData *d = [NSData dataWithContentsOfFile:[[self trainingBase:language] stringByAppendingPathExtension:@"json"]];
    id info = d ? [NSJSONSerialization JSONObjectWithData:d options:0 error:nil] : nil;
    return [info isKindOfClass:NSDictionary.class] ? info : nil;
}
- (BOOL)useTrainingRound:(NSInteger)round language:(NSString *)language {
    NSString *base = [self trainingBase:language];
    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *npz = [NSString stringWithFormat:@"%@.r%ld.npz", base, (long)round], *wav = [NSString stringWithFormat:@"%@.r%ld.wav", base, (long)round];
    if (![fm fileExistsAtPath:npz]) return NO;
    for (NSArray *p in @[@[npz, [base stringByAppendingPathExtension:@"npz"]], @[wav, [base stringByAppendingPathExtension:@"wav"]]]) {
        [fm removeItemAtPath:p[1] error:nil];
        [fm copyItemAtPath:p[0] toPath:p[1] error:nil];
    }
    NSMutableDictionary *info = [[self trainingInfo:language] mutableCopy] ?: [NSMutableDictionary dictionary];
    for (NSDictionary *h in info[@"history"])
        if ([h[@"round"] integerValue] == round)
            info[@"trained"] = @{@"pronunciation": h[@"pronunciation"], @"likeness": h[@"likeness"], @"round": @(round)};
    [[NSJSONSerialization dataWithJSONObject:info options:NSJSONWritingPrettyPrinted error:nil]
        writeToFile:[base stringByAppendingPathExtension:@"json"] atomically:YES];
    [[OVVoices shared] reload];
    return YES;
}
- (void)forgetTraining:(NSString *)language {
    NSString *base = [self trainingBase:language];
    NSFileManager *fm = NSFileManager.defaultManager;
    for (NSString *ext in @[@"npz", @"wav"]) [fm removeItemAtPath:[base stringByAppendingPathExtension:ext] error:nil];
    NSMutableDictionary *info = [[self trainingInfo:language] mutableCopy];
    if (info) {
        [info removeObjectForKey:@"trained"];
        [[NSJSONSerialization dataWithJSONObject:info options:NSJSONWritingPrettyPrinted error:nil]
            writeToFile:[base stringByAppendingPathExtension:@"json"] atomically:YES];
    }
    [[OVVoices shared] reload];
}
- (NSDictionary *)workerSpecForLanguage:(NSString *)language {
    if (![self adaptsToLanguage:language]) return self.workerSpec;
    NSMutableDictionary *spec = [self.workerSpec mutableCopy];
    spec[@"adapt_prompt"] = [self adaptedPath:language ext:@"npz"];
    spec[@"adapt_name"] = [OVLocale nameForLanguage:language];
    return spec;
}
- (NSArray<NSString *> *)adaptedLanguages {
    NSMutableArray *out = [NSMutableArray array];
    for (NSString *f in [NSFileManager.defaultManager contentsOfDirectoryAtPath:self.folder error:nil])
        if ([f hasPrefix:@"adapted-"] && [f.pathExtension isEqualToString:@"npz"])
            [out addObject:[f.stringByDeletingPathExtension substringFromIndex:@"adapted-".length]];
    return [out sortedArrayUsingSelector:@selector(compare:)];
}
- (void)forgetAdaptations {
    for (NSString *f in [NSFileManager.defaultManager contentsOfDirectoryAtPath:self.folder error:nil])
        if ([f hasPrefix:@"adapted-"]) [NSFileManager.defaultManager removeItemAtPath:[self.folder stringByAppendingPathComponent:f] error:nil];
}
- (NSString *)moodPath:(NSString *)mood ext:(NSString *)ext {
    return [[self.folder stringByAppendingPathComponent:@"moods"] stringByAppendingPathComponent:[mood stringByAppendingPathExtension:ext]];
}
- (NSString *)moodReferencePath:(NSString *)mood { return [self moodPath:mood ext:@"wav"]; }
- (NSString *)moodPromptPath:(NSString *)mood { return [self moodPath:mood ext:@"npz"]; }
- (BOOL)hasMood:(NSString *)mood { return mood.length && [NSFileManager.defaultManager fileExistsAtPath:[self moodReferencePath:mood]]; }
- (BOOL)moodReady:(NSString *)mood { return [self hasMood:mood] && [NSFileManager.defaultManager fileExistsAtPath:[self moodPromptPath:mood]]; }
- (NSDictionary *)workerSpecForMood:(NSString *)mood {
    if (![self hasMood:mood]) return nil;
    NSString *text = self.moods[mood][@"refText"] ?: @"";
    if (![self moodReady:mood] && !text.length) return nil;   // not cloned yet and no text to clone it from
    return @{@"prompt": [self moodPromptPath:mood], @"audio": [self moodReferencePath:mood], @"ref_text": text};
}
- (NSDictionary *)workerSpecForMood:(NSString *)mood language:(NSString *)language {
    NSDictionary *own = [self workerSpecForMood:mood];
    if (!own || ![self adaptsToLanguage:language]) return own;
    NSMutableDictionary *spec = [own mutableCopy];
    [spec addEntriesFromDictionary:@{@"adapt_prompt": [self adaptedPath:language ext:@"npz"], @"adapt_name": [OVLocale nameForLanguage:language],
                                     @"mood": mood, @"base_audio": self.referencePath}];
    return spec;
}
- (BOOL)setMoodSample:(NSString *)path mood:(NSString *)mood {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *dst = [self moodReferencePath:mood];
    [fm createDirectoryAtPath:dst.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
    NSString *tmp = [dst stringByAppendingString:@".part.wav"];
    [fm removeItemAtPath:tmp error:nil];
    if (![fm copyItemAtPath:path toPath:tmp error:nil]) return NO;
    [fm removeItemAtPath:dst error:nil];
    if (![fm moveItemAtPath:tmp toPath:dst error:nil]) return NO;
    // the original and the cleaned copy belonged to the recording replaced just now
    for (NSString *ext in @[@"orig.wav", @"studio.json", @"studio.wav", @"studio.npz"])
        [fm removeItemAtPath:[self moodPath:mood ext:ext] error:nil];
    [fm removeItemAtPath:[self moodPromptPath:mood] error:nil];
    NSMutableDictionary *m = [self.moods mutableCopy] ?: [NSMutableDictionary dictionary];
    m[mood] = @{@"refText": @"", @"seconds": @(OVAudioDuration(dst))};
    self.moods = m;
    return YES;
}
- (void)removeMood:(NSString *)mood {
    for (NSString *p in @[[self moodReferencePath:mood], [self moodPromptPath:mood]]) [NSFileManager.defaultManager removeItemAtPath:p error:nil];
    NSMutableDictionary *m = [self.moods mutableCopy];
    [m removeObjectForKey:mood];
    self.moods = m ?: @{};
}
- (void)save {
    if (![NSFileManager.defaultManager fileExistsAtPath:self.folder]) [[OVVoices shared] reload];   // renamed in Finder meanwhile
    [NSFileManager.defaultManager createDirectoryAtPath:self.folder withIntermediateDirectories:YES attributes:nil error:nil];
    NSMutableDictionary *d = [@{@"name": self.name ?: @"", @"refText": self.refText ?: @"",
                                @"created": self.created ?: NSDate.date, @"seconds": @(self.seconds)} mutableCopy];
    if (self.identifier) d[@"id"] = self.identifier;
    if (self.language.length) d[@"language"] = self.language;
    d[@"languageAuto"] = @(self.languageAuto);
    if (self.accented) d[@"accented"] = @YES;
    if (self.design.length) d[@"design"] = self.design;
    if (self.moods.count) d[@"moods"] = self.moods;
    [d writeToFile:[self.folder stringByAppendingPathComponent:@"meta.plist"] atomically:YES];
    // refresh the list first so observers already find this voice in it (reload posts the change notification)
    [[OVVoices shared] reload];
}
@end

@interface OVVoices ()
@property (readwrite) NSArray<OVVoice *> *all;
@end

@implementation OVVoices
+ (instancetype)shared {
    static OVVoices *s;
    static dispatch_once_t once;
    static BOOL loaded;
    dispatch_once(&once, ^{ s = [OVVoices new]; });
    if (!loaded) { loaded = YES; [s reload]; }
    return s;
}

/// Voice folders with their meta.plist, and the id of each: meta.plist "id"; a folder of an earlier version is named by it.
/// A folder with no id, or with the id another folder holds, gets a new one, written into its meta.plist.
- (NSArray<NSArray *> *)scan {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *root = [OVPaths voices];
    NSMutableDictionary<NSString *, NSString *> *known = OVVoiceFolders();
    NSMutableArray<NSString *> *names = [NSMutableArray array];
    NSMutableDictionary<NSString *, NSMutableDictionary *> *metas = [NSMutableDictionary dictionary];
    for (NSString *name in [[fm contentsOfDirectoryAtPath:root error:nil] sortedArrayUsingSelector:@selector(compare:)]) {
        if ([name hasPrefix:@"."]) continue;
        NSString *file = [[root stringByAppendingPathComponent:name] stringByAppendingPathComponent:@"meta.plist"];
        NSDictionary *meta = [NSDictionary dictionaryWithContentsOfFile:file];
        if (!meta) continue;
        [names addObject:name];
        metas[name] = [meta mutableCopy];
    }
    NSMutableDictionary<NSString *, NSString *> *ids = [NSMutableDictionary dictionary];   // folder name -> id
    NSMutableSet<NSString *> *taken = [NSMutableSet set];
    for (int pass = 0; pass < 2; pass++)   // first the folder that held the id until now, then the rest
        for (NSString *name in names) {
            NSString *ident = metas[name][@"id"];
            if (ids[name] || !OVVoiceIdValid(ident) || [taken containsObject:ident]) continue;
            if (pass == 0 && ![known[ident].lastPathComponent isEqualToString:name]) continue;
            ids[name] = ident;
            [taken addObject:ident];
        }
    for (NSString *name in names) {
        if (ids[name]) continue;
        NSString *ident = !metas[name][@"id"] && OVVoiceFolderIsOldId(name) && ![taken containsObject:name] ? name : NSUUID.UUID.UUIDString;
        ids[name] = ident;
        [taken addObject:ident];
    }
    NSMutableArray *out = [NSMutableArray array];
    for (NSString *name in names) {
        NSString *ident = ids[name], *dir = [root stringByAppendingPathComponent:name];
        if (![metas[name][@"id"] isEqual:ident]) {   // before any rename: a folder found half-way still knows its id
            metas[name][@"id"] = ident;
            [metas[name] writeToFile:[dir stringByAppendingPathComponent:@"meta.plist"] atomically:YES];
        }
        [out addObject:@[ident, dir, metas[name]]];
    }
    [known removeAllObjects];
    for (NSArray *e in out) known[e[0]] = e[1];
    return out;
}

- (void)reload {
    NSMutableArray *list = [NSMutableArray array];
    for (NSArray *entry in [self scan]) {
        NSString *dir = entry[1], *name = dir.lastPathComponent;
        NSDictionary *meta = entry[2];
        OVVoice *v = [OVVoice new];
        v.identifier = entry[0];
        v.folder = dir;
        v.name = meta[@"name"] ?: name;
        v.refText = meta[@"refText"] ?: @"";
        v.created = meta[@"created"] ?: NSDate.distantPast;
        v.seconds = [meta[@"seconds"] doubleValue];
        v.language = meta[@"language"];
        // voices made before 1.0.1 had their language picked by hand
        v.languageAuto = meta[@"languageAuto"] ? [meta[@"languageAuto"] boolValue] : v.language == nil;
        v.accented = [meta[@"accented"] boolValue];
        v.design = [meta[@"design"] isKindOfClass:NSString.class] && [meta[@"design"] length] ? meta[@"design"] : nil;
        v.moods = [meta[@"moods"] isKindOfClass:NSDictionary.class] ? meta[@"moods"] : @{};
        [list addObject:v];
    }
    [list sortUsingComparator:^NSComparisonResult(OVVoice *a, OVVoice *b) { return [b.created compare:a.created]; }];
    self.all = list;
    [NSNotificationCenter.defaultCenter postNotificationName:OVVoicesDidChangeNotification object:self];
}

/// Everything in the voices folder but `except`, as names compare.
- (NSSet<NSString *> *)takenNamesExcept:(NSString *)except {
    NSMutableSet *out = [NSMutableSet set];
    for (NSString *n in [NSFileManager.defaultManager contentsOfDirectoryAtPath:[OVPaths voices] error:nil])
        if (![n isEqualToString:except]) [out addObject:OVVoiceFolderKey(n)];
    return out;
}

/// The path of `name` in the voices folder byte for byte: NSFileManager would write it decomposed, which Windows reads as another name.
static NSData *OVVoicePathBytes(NSString *name) {
    NSMutableData *d = [NSMutableData data];
    const char *root = [OVPaths voices].fileSystemRepresentation, *leaf = name.UTF8String;
    [d appendBytes:root length:strlen(root)];
    [d appendBytes:"/" length:1];
    [d appendBytes:leaf length:strlen(leaf) + 1];
    return d;
}

- (OVVoice *)createNamed:(NSString *)name {
    OVVoice *v = [OVVoice new];
    v.identifier = NSUUID.UUID.UUIDString;
    [NSFileManager.defaultManager createDirectoryAtPath:[OVPaths voices] withIntermediateDirectories:YES attributes:nil error:nil];
    NSString *leaf = OVVoiceFolderName(name, [self takenNamesExcept:@""]);
    if (mkdir(OVVoicePathBytes(leaf).bytes, 0755) != 0) {
        leaf = v.identifier;
        mkdir(OVVoicePathBytes(leaf).bytes, 0755);
    }
    v.folder = [[OVPaths voices] stringByAppendingPathComponent:leaf];
    OVVoiceFolders()[v.identifier] = v.folder;
    v.name = name;
    v.refText = @"";
    v.created = NSDate.date;
    v.languageAuto = YES;
    return v;
}

/// The voices whose folder is not named after them.
- (NSArray<OVVoice *> *)misnamed {
    NSMutableArray *out = [NSMutableArray array];
    for (OVVoice *v in self.all.reverseObjectEnumerator) {   // oldest first: it gets the name without a number
        NSString *now = v.folder.lastPathComponent;
        if (!v.name.length) continue;
        if (!OVVoiceFolderOK(now, v.name, [self takenNamesExcept:now])) [out addObject:v];
    }
    return out;
}

- (BOOL)needsTidy { return self.misnamed.count > 0; }

- (void)tidy {
    if (self.busy && self.busy()) return;   // a task reads these paths: after it
    BOOL moved = NO;
    for (OVVoice *v in self.misnamed) {
        NSString *now = v.folder.lastPathComponent, *leaf = OVVoiceFolderName(v.name, [self takenNamesExcept:now]);
        if ([leaf isEqualToString:now]) continue;
        // an id that is not on disk would be lost with the old folder name
        if (![[NSDictionary dictionaryWithContentsOfFile:[v.folder stringByAppendingPathComponent:@"meta.plist"]][@"id"] isEqual:v.identifier]) continue;
        const char *from = v.folder.fileSystemRepresentation;
        NSData *to = OVVoicePathBytes(leaf);
        struct stat a, b;
        BOOL same = stat(from, &a) == 0 && stat(to.bytes, &b) == 0 && a.st_ino == b.st_ino;   // only the case or the Unicode form differs
        // never over something that exists; if it cannot be done now, the voice works from where it is
        if ((same ? rename(from, to.bytes) : renamex_np(from, to.bytes, RENAME_EXCL)) != 0) continue;
        OVVoiceFolders()[v.identifier] = v.folder = [[OVPaths voices] stringByAppendingPathComponent:leaf];
        moved = YES;
    }
    if (moved) [self reload];
}

- (NSDictionary *)relocate:(NSDictionary *)request {
    NSString *root = [[OVPaths voices] stringByAppendingString:@"/"];
    // pairs, not keys: a voice named "token" or "password" must not look like a secret to the task store
    NSMutableDictionary *before = [NSMutableDictionary dictionary];
    for (NSArray *pair in [request[@"_voiceFolders"] isKindOfClass:NSArray.class] ? request[@"_voiceFolders"] : @[]) before[pair.firstObject] = pair.lastObject;
    NSMutableDictionary *after = [NSMutableDictionary dictionary];
    __block id (^walk)(id);
    id (^step)(id) = ^id(id value) {
        if ([value isKindOfClass:NSDictionary.class]) {
            NSMutableDictionary *m = [NSMutableDictionary dictionary];
            for (id k in value) m[k] = [k isEqual:@"_voiceFolders"] ? value[k] : walk(value[k]);
            return m;
        }
        if ([value isKindOfClass:NSArray.class]) {
            NSMutableArray *a = [NSMutableArray array];
            for (id x in value) [a addObject:walk(x)];
            return a;
        }
        if (![value isKindOfClass:NSString.class] || ![value hasPrefix:root]) return value;
        NSString *rest = [value substringFromIndex:root.length], *leaf = rest.pathComponents.firstObject ?: @"";
        // a task saved by an earlier version: its folder was named by the id
        NSString *ident = before[leaf] ?: (OVVoiceFolders()[leaf] ? leaf : nil), *dir = ident ? OVVoiceFolders()[ident] : nil;
        if (dir) value = [dir stringByAppendingString:[rest substringFromIndex:leaf.length]];
        else for (OVVoice *v in self.all) if ([v.folder.lastPathComponent isEqualToString:leaf]) ident = v.identifier;
        if (ident) after[dir ? dir.lastPathComponent : leaf] = ident;
        return value;
    };
    walk = step;
    NSMutableDictionary *out = step(request);
    walk = nil;
    if (after.count) {
        NSMutableArray *pairs = [NSMutableArray array];
        for (NSString *leaf in after) [pairs addObject:@[leaf, after[leaf]]];
        out[@"_voiceFolders"] = pairs;
    }
    return out;
}

- (void)remove:(OVVoice *)v {
    [NSFileManager.defaultManager trashItemAtURL:[NSURL fileURLWithPath:v.folder] resultingItemURL:nil error:nil];
    [self reload];
}

- (OVVoice *)voiceWithId:(NSString *)identifier {
    for (OVVoice *v in self.all) if ([v.identifier isEqualToString:identifier]) return v;
    return nil;
}
@end

#pragma mark - History

@implementation OVGeneration
- (NSString *)formatId { return _formatId.length ? _formatId : @"wav"; }
- (NSString *)deliveryPath { return self.exportedPath ?: self.path; }
@end

NSString *OVDryPathForOutput(NSString *out) {
    return [[out stringByDeletingPathExtension] stringByAppendingString:@".dry.wav"];
}

void OVSynthApplyChain(NSMutableDictionary *req, NSArray<NSDictionary *> *chain, NSString *out) {
    if (!chain.count) return;
    req[@"chain"] = chain;
    req[@"dry_out"] = OVDryPathForOutput(out);
}

@interface OVHistory ()
@property (readwrite) NSArray<OVGeneration *> *all;
@end

@implementation OVHistory
+ (instancetype)shared {
    static OVHistory *s;
    static dispatch_once_t once;
    static BOOL loaded;
    dispatch_once(&once, ^{ s = [OVHistory new]; });
    if (!loaded) { loaded = YES; [s reload]; }
    return s;
}

- (void)reload {
    NSString *root = [OVPaths outputs];
    NSMutableArray *list = [NSMutableArray array];
    for (NSString *f in [NSFileManager.defaultManager contentsOfDirectoryAtPath:root error:nil]) {
        if (![f.pathExtension.lowercaseString isEqualToString:@"wav"] || [f.lowercaseString hasSuffix:@".dry.wav"]) continue;
        NSString *path = [root stringByAppendingPathComponent:f];
        NSDictionary *meta = [NSDictionary dictionaryWithContentsOfFile:[path.stringByDeletingPathExtension stringByAppendingPathExtension:@"plist"]];
        OVGeneration *g = [OVGeneration new];
        g.path = path;
        g.text = meta[@"text"] ?: f.stringByDeletingPathExtension;
        g.voiceName = meta[@"voice"] ?: @"";
        g.date = meta[@"date"] ?: [[NSFileManager.defaultManager attributesOfItemAtPath:path error:nil] fileModificationDate] ?: NSDate.date;
        g.seconds = meta[@"seconds"] ? [meta[@"seconds"] doubleValue] : OVAudioDuration(path);
        g.elapsed = [meta[@"elapsed"] doubleValue];
        g.voiceId = meta[@"voiceId"];
        g.clarity = meta[@"clarity"] ? [meta[@"clarity"] doubleValue] : -1;
        g.likeness = meta[@"likeness"] ? [meta[@"likeness"] doubleValue] : -1;
        g.problems = meta[@"problems"] ?: @[];
        g.engine = [meta[@"engine"] isKindOfClass:NSString.class] ? meta[@"engine"] : nil;
        g.language = [meta[@"language"] isKindOfClass:NSString.class] ? meta[@"language"] : nil;
        g.instruction = [meta[@"instruction"] isKindOfClass:NSString.class] && [meta[@"instruction"] length] ? meta[@"instruction"] : nil;
        NSString *srt = [path.stringByDeletingPathExtension stringByAppendingPathExtension:@"srt"];
        g.subtitlesPath = [NSFileManager.defaultManager fileExistsAtPath:srt] ? srt : nil;
        // the files of a take that was deleted in Finder are not offered
        NSString *dry = meta[@"originalPath"], *exp = meta[@"exportedPath"];
        g.originalPath = [dry isKindOfClass:NSString.class] && [NSFileManager.defaultManager fileExistsAtPath:dry] ? dry : nil;
        g.exportedPath = [exp isKindOfClass:NSString.class] && [NSFileManager.defaultManager fileExistsAtPath:exp] ? exp : nil;
        g.formatId = g.exportedPath && [meta[@"formatId"] isKindOfClass:NSString.class] ? meta[@"formatId"] : @"wav";
        [list addObject:g];
    }
    [list sortUsingComparator:^NSComparisonResult(OVGeneration *a, OVGeneration *b) { return [b.date compare:a.date]; }];
    self.all = list;
    [NSNotificationCenter.defaultCenter postNotificationName:OVHistoryDidChangeNotification object:self];
}

- (NSString *)newOutputPathForText:(NSString *)text {
    [OVPaths ensure];
    NSDateFormatter *df = [NSDateFormatter new];
    df.dateFormat = @"yyyy-MM-dd HH.mm.ss";
    // a few words of the text make the file recognisable in Finder
    NSCharacterSet *bad = [NSCharacterSet characterSetWithCharactersInString:@"/\\:?*\"<>|\n\r\t"];
    NSString *words = [[OVStripPauses(text) componentsSeparatedByCharactersInSet:bad] componentsJoinedByString:@" "];
    words = [words stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    if (words.length > 40) words = [[words substringToIndex:40] stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    NSString *base = [NSString stringWithFormat:@"%@ %@", [df stringFromDate:NSDate.date], words];
    NSString *path = [[OVPaths outputs] stringByAppendingPathComponent:[base stringByAppendingPathExtension:@"wav"]];
    for (int i = 2; [NSFileManager.defaultManager fileExistsAtPath:path]; i++)
        path = [[OVPaths outputs] stringByAppendingPathComponent:[NSString stringWithFormat:@"%@ (%d).wav", base, i]];
    return path;
}

- (void)record:(NSString *)path text:(NSString *)text voice:(OVVoice *)voice result:(NSDictionary *)r {
    NSMutableDictionary *meta = [@{@"text": text, @"voice": voice.name ?: L(@"Model’s own voice"), @"date": NSDate.date,
                                   @"seconds": r[@"seconds"] ?: @0, @"elapsed": r[@"elapsed"] ?: @0} mutableCopy];
    if (voice.identifier) meta[@"voiceId"] = voice.identifier;
    if (r[@"clarity"]) meta[@"clarity"] = r[@"clarity"];
    if (r[@"likeness"]) meta[@"likeness"] = r[@"likeness"];
    if ([r[@"problems"] count]) meta[@"problems"] = r[@"problems"];
    for (NSString *k in @[@"engine", @"mode", @"instruction", @"seed", @"language"])   // the same keys as on Windows and Linux
        if ([r[k] isKindOfClass:NSString.class] ? [r[k] length] > 0 : r[k] != nil && r[k] != (id)NSNull.null) meta[k] = r[k];
    if ([r[@"dry_path"] isKindOfClass:NSString.class] && [r[@"dry_path"] length]) meta[@"originalPath"] = r[@"dry_path"];
    if ([r[@"exported_path"] isKindOfClass:NSString.class] && [r[@"exported_path"] length]) {
        meta[@"exportedPath"] = r[@"exported_path"];
        if ([r[@"format"] isKindOfClass:NSString.class]) meta[@"formatId"] = r[@"format"];
    }
    [meta writeToFile:[path.stringByDeletingPathExtension stringByAppendingPathExtension:@"plist"] atomically:YES];
    [self reload];
}

- (void)recordJob:(OVJob *)job {
    NSString *path = [job.result[@"path"] isKindOfClass:NSString.class] ? job.result[@"path"] : job.outputs.firstObject;
    NSString *text = [job.request[@"text"] isKindOfClass:NSString.class] ? job.request[@"text"] : nil;
    if (!path.length || !text) return;
    NSString *vid = [job.request[@"_voiceId"] isKindOfClass:NSString.class] ? job.request[@"_voiceId"] : nil;
    NSMutableDictionary *r = [job.result ?: @{} mutableCopy];
    NSString *dry = [job.request[@"dry_out"] isKindOfClass:NSString.class] ? job.request[@"dry_out"] : nil;   // the unprocessed take of an effects chain run
    if (dry.length && [NSFileManager.defaultManager fileExistsAtPath:dry]) r[@"dry_path"] = dry;
    if (!r[@"language"] && [job.request[@"language"] isKindOfClass:NSString.class]) r[@"language"] = job.request[@"language"];
    [self record:path text:text voice:vid ? [[OVVoices shared] voiceWithId:vid] : nil result:r];
}

- (void)attachExport:(NSString *)exported format:(NSString *)formatId toPath:(NSString *)path {
    NSString *plist = [path.stringByDeletingPathExtension stringByAppendingPathExtension:@"plist"];
    NSMutableDictionary *meta = [NSMutableDictionary dictionaryWithContentsOfFile:plist];
    if (!exported.length) return;
    if (!meta) {   // the entry was deleted while the export ran: the finished copy would stay behind with nothing pointing at it
        if (![exported isEqualToString:path]) [NSFileManager.defaultManager removeItemAtPath:exported error:nil];
        return;
    }
    meta[@"exportedPath"] = exported;
    if (formatId.length) meta[@"formatId"] = formatId;
    [meta writeToFile:plist atomically:YES];
    [self reload];
}

- (void)remove:(OVGeneration *)g {
    [NSFileManager.defaultManager trashItemAtURL:[NSURL fileURLWithPath:g.path] resultingItemURL:nil error:nil];
    for (NSString *extra in @[g.originalPath ?: @"", g.exportedPath ?: @""])
        if (extra.length) [NSFileManager.defaultManager trashItemAtURL:[NSURL fileURLWithPath:extra] resultingItemURL:nil error:nil];
    for (NSString *ext in @[@"srt", @"vtt", @"words.json"]) {   // subtitles; in a folder the user chose they may be his own
        NSString *extra = [g.path.stringByDeletingPathExtension stringByAppendingPathExtension:ext];
        if ([NSFileManager.defaultManager fileExistsAtPath:extra]) [NSFileManager.defaultManager trashItemAtURL:[NSURL fileURLWithPath:extra] resultingItemURL:nil error:nil];
    }
    [NSFileManager.defaultManager removeItemAtPath:[g.path.stringByDeletingPathExtension stringByAppendingPathExtension:@"plist"] error:nil];
    [self reload];
}
@end

#pragma mark - Audio

double OVAudioDuration(NSString *path) {
    AVAudioFile *f = [[AVAudioFile alloc] initForReading:[NSURL fileURLWithPath:path] error:nil];
    if (!f || f.processingFormat.sampleRate <= 0) return 0;
    return (double)f.length / f.processingFormat.sampleRate;
}

BOOL OVConvertToWav(NSString *src, NSString *dst, double *seconds, NSError **error) {
    AVAudioFile *in = [[AVAudioFile alloc] initForReading:[NSURL fileURLWithPath:src] error:error];
    if (!in) return NO;
    AVAudioFormat *inFmt = in.processingFormat;
    AVAudioFormat *outFmt = [[AVAudioFormat alloc] initWithCommonFormat:AVAudioPCMFormatFloat32 sampleRate:24000 channels:1 interleaved:NO];
    AVAudioConverter *conv = [[AVAudioConverter alloc] initFromFormat:inFmt toFormat:outFmt];
    if (!conv) {
        if (error) *error = [NSError errorWithDomain:@"OV" code:1 userInfo:@{NSLocalizedDescriptionKey: L(@"Unsupported audio format")}];
        return NO;
    }
    if (inFmt.channelCount > 1) {
        // stereo → mono: take the first channel (reference clips are voice, channels are near-identical)
        conv.channelMap = @[@0];
    }
    NSString *tmp = [dst stringByAppendingString:@".tmp.wav"];
    [NSFileManager.defaultManager removeItemAtPath:tmp error:nil];
    NSDictionary *settings = @{AVFormatIDKey: @(kAudioFormatLinearPCM), AVSampleRateKey: @24000, AVNumberOfChannelsKey: @1,
                               AVLinearPCMBitDepthKey: @16, AVLinearPCMIsFloatKey: @NO, AVLinearPCMIsBigEndianKey: @NO};
    AVAudioFile *out = [[AVAudioFile alloc] initForWriting:[NSURL fileURLWithPath:tmp] settings:settings
                                              commonFormat:AVAudioPCMFormatFloat32 interleaved:NO error:error];
    if (!out) return NO;
    AVAudioFrameCount chunk = 16384;
    AVAudioPCMBuffer *inBuf = [[AVAudioPCMBuffer alloc] initWithPCMFormat:inFmt frameCapacity:chunk];
    AVAudioPCMBuffer *outBuf = [[AVAudioPCMBuffer alloc] initWithPCMFormat:outFmt
                                                              frameCapacity:(AVAudioFrameCount)(chunk * 24000.0 / inFmt.sampleRate) + 1024];
    __block BOOL eof = NO;
    long long written = 0;
    while (YES) {
        NSError *cerr = nil;
        AVAudioConverterOutputStatus st = [conv convertToBuffer:outBuf error:&cerr withInputFromBlock:
            ^AVAudioBuffer *(AVAudioPacketCount n, AVAudioConverterInputStatus *status) {
                if (eof) { *status = AVAudioConverterInputStatus_EndOfStream; return nil; }
                inBuf.frameLength = 0;
                if (![in readIntoBuffer:inBuf frameCount:MIN(n, chunk) error:nil] || inBuf.frameLength == 0) {
                    eof = YES;
                    *status = AVAudioConverterInputStatus_EndOfStream;
                    return nil;
                }
                *status = AVAudioConverterInputStatus_HaveData;
                return inBuf;
            }];
        if (st == AVAudioConverterOutputStatus_Error) { if (error) *error = cerr; return NO; }
        if (outBuf.frameLength > 0) {
            if (![out writeFromBuffer:outBuf error:error]) return NO;
            written += outBuf.frameLength;
        }
        if (st == AVAudioConverterOutputStatus_EndOfStream || (eof && outBuf.frameLength == 0)) break;
    }
    out = nil; // close file
    [NSFileManager.defaultManager removeItemAtPath:dst error:nil];
    if (![NSFileManager.defaultManager moveItemAtPath:tmp toPath:dst error:error]) return NO;
    if (seconds) *seconds = written / 24000.0;
    return YES;
}

#pragma mark - Settings

@implementation OVSettings
+ (void)registerDefaults {
    [NSUserDefaults.standardUserDefaults registerDefaults:@{
        @"language": @"auto",
        @"voxMode": @"clone", @"voxInstruction": @"", @"voxDesign": @"", @"voxCfg": @2.0, @"voxSteps": @10, @"voxRetry": @YES, @"voxLive": @YES,  // VoxCPM2 (OVVox)
        @"exportFormat": @"wav",
        @"recordLimit": @"60",   // seconds a voice recording may run (Voices page)
        @"exportQuality": @-1,
        @"fileLoudness": @0,   // 0 = as is; else the target in LUFS (cns_loudness)
        @"numStep": @32,
        @"guidance": @2.0,
        @"speed": @1.0,
        @"tShift": @0.1,
        @"classTemp": @0.0,
        @"posTemp": @5.0,
        @"layerPenalty": @5.0,
        @"normalizeText": @YES,
        @"seed": @-1,
        // voice style (Speech page): 0 = as the model speaks
        @"styleMood": @"neutral",
        @"styleIntonation": @0.0,
        @"styleEnergy": @0.0,
        @"stylePitch": @0.0,
        @"styleTone": @0.0,
        @"stylePauses": @1.0,
        @"styleVolume": @0.0,
        @"stylePanel": @YES,
        @"adaptAccent": @YES,
        @"studioSound": @YES,
        @"setupAccent": @YES,
        @"precision": @0,   // 0 = automatic: best precision that fits into free memory
        @"lowMemory": @([OVSettings physicalMemoryGB] <= 12),
        @"idleUnloadMinutes": @([OVSettings physicalMemoryGB] <= 12 ? 3 : 10),
        @"prepareText": @YES,
        @"improve": @NO,
        @"improveAttempts": @3,
        @"improveThreshold": @0.08,
    }];
}

/// 0 in settings = automatic: the best precision for which ONE model fits on this Mac. Whisper and the voice
/// model take turns in memory, so an 8 GB Mac runs both in 16-bit — one set of weights, no extra copies.
+ (NSInteger)autoBits { return [self physicalMemoryGB] >= 7.5 ? 16 : 8; }
+ (NSInteger)ttsBits {
    NSInteger fixed = [NSUserDefaults.standardUserDefaults integerForKey:@"precision"];
    return fixed > 0 ? fixed : [self autoBits];
}
+ (NSInteger)asrBits {
    NSInteger fixed = [NSUserDefaults.standardUserDefaults integerForKey:@"asrPrecision"];
    return fixed > 0 ? fixed : [self autoBits];
}

+ (double)physicalMemoryGB { return NSProcessInfo.processInfo.physicalMemory / 1073741824.0; }
+ (BOOL)lowMemory { return [NSUserDefaults.standardUserDefaults boolForKey:@"lowMemory"]; }

+ (NSDictionary *)improveParams {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    return @{@"attempts": @([d integerForKey:@"improveAttempts"]), @"threshold": @([d doubleForKey:@"improveThreshold"])};
}

+ (NSString *)language { return [OVLocale speechLanguageSetting]; }

+ (NSDictionary *)modelSpec {
    OVModel *m = [OVModels shared].ttsModel;
    if (!m.localPath) return nil;
    NSMutableDictionary *spec = [@{@"path": m.localPath, @"bits": @([self ttsBits])} mutableCopy];
    OVModel *lora = [OVModels shared].loraModel;
    if (lora.localPath) spec[@"lora"] = lora.localPath;
    return spec;
}

+ (BOOL)adaptAccent { return [NSUserDefaults.standardUserDefaults boolForKey:@"adaptAccent"]; }

+ (NSArray<NSDictionary *> *)moods {
    // intonation / energy / tone: −1…1, pitch: semitones, pauses: multiplier
    return @[
        @{@"id": @"neutral", @"emoji": @"😐", @"title": L(@"Neutral"), @"styleIntonation": @0.0, @"styleEnergy": @0.0, @"stylePitch": @0.0, @"styleTone": @0.0, @"stylePauses": @1.0},
        @{@"id": @"calm", @"emoji": @"😌", @"title": L(@"Calm"), @"styleIntonation": @-0.3, @"styleEnergy": @-0.5, @"stylePitch": @-0.5, @"styleTone": @-0.3, @"stylePauses": @1.3},
        @{@"id": @"cheerful", @"emoji": @"😊", @"title": L(@"Cheerful"), @"styleIntonation": @0.6, @"styleEnergy": @0.5, @"stylePitch": @1.0, @"styleTone": @0.3, @"stylePauses": @0.9},
        @{@"id": @"energetic", @"emoji": @"⚡️", @"title": L(@"Energetic"), @"styleIntonation": @0.4, @"styleEnergy": @0.9, @"stylePitch": @0.5, @"styleTone": @0.4, @"stylePauses": @0.8},
        @{@"id": @"serious", @"emoji": @"🧐", @"title": L(@"Serious"), @"styleIntonation": @-0.5, @"styleEnergy": @0.1, @"stylePitch": @-1.0, @"styleTone": @0.0, @"stylePauses": @1.1},
        @{@"id": @"warm", @"emoji": @"🤗", @"title": L(@"Warm"), @"styleIntonation": @0.2, @"styleEnergy": @-0.2, @"stylePitch": @-0.5, @"styleTone": @-0.6, @"stylePauses": @1.15},
        @{@"id": @"sad", @"emoji": @"😔", @"title": L(@"Sad"), @"styleIntonation": @-0.6, @"styleEnergy": @-0.8, @"stylePitch": @-1.0, @"styleTone": @-0.4, @"stylePauses": @1.5},
        // said to VoxCPM2 in words, taken by OmniVoice from a sample: no slider imitates these
        @{@"id": @"angry", @"emoji": @"😠", @"title": L(@"Anger"), @"styleIntonation": @0.0, @"styleEnergy": @0.0, @"stylePitch": @0.0, @"styleTone": @0.0, @"stylePauses": @1.0},
        @{@"id": @"scared", @"emoji": @"😨", @"title": L(@"Fear"), @"styleIntonation": @0.0, @"styleEnergy": @0.0, @"stylePitch": @0.0, @"styleTone": @0.0, @"stylePauses": @1.0},
        @{@"id": @"sarcastic", @"emoji": @"😏", @"title": L(@"Sarcasm"), @"styleIntonation": @0.0, @"styleEnergy": @0.0, @"stylePitch": @0.0, @"styleTone": @0.0, @"stylePauses": @1.0},
        @{@"id": @"storyteller", @"emoji": @"📖", @"title": L(@"Storyteller"), @"styleIntonation": @0.7, @"styleEnergy": @-0.1, @"stylePitch": @0.0, @"styleTone": @-0.2, @"stylePauses": @1.4},
    ];
}

+ (NSDictionary *)params:(NSDictionary *)params overRecordingOfMood:(NSString *)mood {
    NSDictionary *preset = nil, *style = params[@"style"];
    for (NSDictionary *m in [self moods]) if ([m[@"id"] isEqualToString:mood ?: @""]) preset = m;
    if (!preset || !style) return params;
    NSDictionary *keys = @{@"intonation": @"styleIntonation", @"energy": @"styleEnergy", @"pitch": @"stylePitch", @"tone": @"styleTone", @"pauses": @"stylePauses"};
    for (NSString *k in keys) if (fabs([style[k] doubleValue] - [preset[keys[k]] doubleValue]) > 0.001) return params;
    NSMutableDictionary *p = [params mutableCopy], *calm = [style mutableCopy];
    [calm addEntriesFromDictionary:@{@"intonation": @0, @"energy": @0, @"pitch": @0, @"tone": @0, @"pauses": @1}];
    p[@"style"] = calm;
    return p;
}

+ (void)addEmotion:(NSMutableDictionary *)req mood:(NSString *)mood {
    if ([@[@"angry", @"scared", @"sarcastic"] containsObject:mood ?: @""]) req[@"emotion"] = mood;
    NSString *words = [NSUserDefaults.standardUserDefaults stringForKey:@"moodWords"];
    if ([mood isEqualToString:@"words"] && words.length) { req[@"emotion"] = @"words"; req[@"emotion_words"] = words; }
}

+ (void)applyMood:(NSString *)identifier {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    for (NSDictionary *m in [self moods]) {
        if (![m[@"id"] isEqualToString:identifier]) continue;
        for (NSString *k in m) if ([k hasPrefix:@"style"]) [d setObject:m[k] forKey:k];
        [d setObject:identifier forKey:@"styleMood"];
    }
}

+ (BOOL)styleIsNeutral {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    for (NSString *k in @[@"styleIntonation", @"styleEnergy", @"stylePitch", @"styleTone", @"styleVolume"])
        if (fabs([d doubleForKey:k]) > 0.005) return NO;
    return fabs([d doubleForKey:@"stylePauses"] - 1.0) < 0.005;
}

/// Voice design tags for the model's own voice ("female, low pitch, whisper"); ignored for cloned voices.
+ (NSString *)designInstruct {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    NSMutableArray *tags = [NSMutableArray array];
    for (NSString *k in @[@"designGender", @"designAge", @"designPitch", @"designAccent"])
        if ([d stringForKey:k].length) [tags addObject:[d stringForKey:k]];
    if ([d boolForKey:@"designWhisper"]) [tags addObject:@"whisper"];
    return [tags componentsJoinedByString:@", "];
}

+ (NSString *)exportFormatId { return [NSUserDefaults.standardUserDefaults stringForKey:@"exportFormat"] ?: @"wav"; }

+ (NSInteger)exportQuality {
    id v = [NSUserDefaults.standardUserDefaults objectForKey:@"exportQuality"];
    return [v respondsToSelector:@selector(integerValue)] ? [v integerValue] : -1;
}

+ (NSDictionary *)currentStyle {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    return @{@"intonation": @([d doubleForKey:@"styleIntonation"]), @"energy": @([d doubleForKey:@"styleEnergy"]),
             @"pitch": @([d doubleForKey:@"stylePitch"]), @"tone": @([d doubleForKey:@"styleTone"]),
             @"pauses": @([d doubleForKey:@"stylePauses"]), @"volume": @([d doubleForKey:@"styleVolume"])};
}

+ (void)applyStyle:(NSDictionary *)style {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    for (NSString *k in @[@"intonation", @"energy", @"pitch", @"tone", @"pauses", @"volume"]) {
        id v = style[k];
        if ([v isKindOfClass:NSNumber.class]) [d setObject:v forKey:[@"style" stringByAppendingString:k.capitalizedString]];
    }
    [d setObject:@"custom" forKey:@"styleMood"];
}

+ (NSInteger)fileLoudness { return [NSUserDefaults.standardUserDefaults integerForKey:@"fileLoudness"]; }

+ (NSDictionary *)generationParams {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    NSMutableDictionary *p = [@{
        @"style": [self currentStyle],
        @"instruct": [self designInstruct],
        @"num_step": @([d integerForKey:@"numStep"]),
        @"guidance_scale": @([d doubleForKey:@"guidance"]),
        @"speed": @([d doubleForKey:@"speed"]),
        @"t_shift": @([d doubleForKey:@"tShift"]),
        @"class_temperature": @([d doubleForKey:@"classTemp"]),
        @"position_temperature": @([d doubleForKey:@"posTemp"]),
        @"layer_penalty_factor": @([d doubleForKey:@"layerPenalty"]),
        @"normalize_text": @([d boolForKey:@"normalizeText"]),
        @"prepare_text": @([d boolForKey:@"prepareText"]),
        @"seed": @([d integerForKey:@"seed"]),
    } mutableCopy];
    if ([self fileLoudness]) p[@"loudness"] = @([self fileLoudness]);   // no key at all for "as is"
    return p;
}
@end
