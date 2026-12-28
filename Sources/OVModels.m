#import "OVModels.h"
#import "OVPaths.h"
#import "OVDownloader.h"
#import "OVRuntime.h"
#import "OVLocale.h"
#import "OVNetwork.h"
#import "OVWorker.h"
#import "OVNotify.h"
#import "OVVoiceCatalog.h"

NSNotificationName const OVModelsDidChangeNotification = @"OVModelsDidChange";

static NSString *const kAudioTokenizerRepo = @"eustlb/higgs-audio-v2-tokenizer";
static NSString *const kBaseRepo = @"k2-fsa/OmniVoice";

@implementation OVModel
- (BOOL)installed { return self.localPath != nil; }
- (BOOL)ukrainian { return [self.languages containsObject:@"uk"]; }
@end

@interface OVModels ()
@property (readwrite) NSArray<OVModel *> *all;
@property NSMutableDictionary<NSString *, OVDownloader *> *active;
@property NSMutableSet<NSString *> *cancelled;
@property NSMutableArray *asrWaiters;
@property NSMutableSet<NSString *> *migrationTried;
@property (readwrite) BOOL catalogLoading;
@property (readwrite, nullable) NSString *catalogError;
@end

@implementation OVModels

+ (instancetype)shared {
    static OVModels *s;
    static dispatch_once_t once;
    static BOOL scanned;
    dispatch_once(&once, ^{ s = [OVModels new]; });
    // first scan outside dispatch_once: observers of the change notification call +shared again
    if (!scanned) { scanned = YES; [s rescan]; }
    return s;
}

/// Settings override → $HF_HUB_CACHE → $HF_HOME/hub → ~/.cache/huggingface/hub
+ (NSString *)hubCache {
    return [self hubCacheWithOverride:[self hubCacheOverride] environment:NSProcessInfo.processInfo.environment home:NSHomeDirectory()];
}

+ (NSString *)hubCacheWithOverride:(NSString *)override environment:(NSDictionary<NSString *, NSString *> *)env home:(NSString *)home {
    NSString *custom = [override stringByExpandingTildeInPath];
    if (custom.length) return custom;
    if ([env[@"HF_HUB_CACHE"] length]) return [env[@"HF_HUB_CACHE"] stringByExpandingTildeInPath];
    if ([env[@"HF_HOME"] length]) return [[env[@"HF_HOME"] stringByExpandingTildeInPath] stringByAppendingPathComponent:@"hub"];
    return [home stringByAppendingPathComponent:@".cache/huggingface/hub"];
}

+ (NSString *)hubCacheOverride {
    NSString *c = [NSUserDefaults.standardUserDefaults stringForKey:@"hfCacheDir"];
    return c.length ? c : nil;
}

+ (void)setHubCacheOverride:(NSString *)path {
    if (path.length) [NSUserDefaults.standardUserDefaults setObject:path forKey:@"hfCacheDir"];
    else [NSUserDefaults.standardUserDefaults removeObjectForKey:@"hfCacheDir"];
    [[OVWorker shared] stop];   // the engine reads HF_HUB_CACHE when it starts
    [[OVModels shared] rescan];
}

+ (NSString *)disconnectedVolumeForFolder:(NSString *)path volumesRoot:(NSString *)volumesRoot {
    NSArray<NSString *> *p = path.stringByStandardizingPath.pathComponents;
    NSArray<NSString *> *v = volumesRoot.pathComponents;
    if (p.count <= v.count || ![[p subarrayWithRange:NSMakeRange(0, v.count)] isEqualToArray:v]) return nil;
    NSString *name = p[v.count];
    NSString *mount = [volumesRoot stringByAppendingPathComponent:name];
    return [NSFileManager.defaultManager fileExistsAtPath:mount] ? nil : name;
}

+ (NSString *)hubCacheWarning {
    NSString *vol = [self disconnectedVolumeForFolder:[self hubCache] volumesRoot:@"/Volumes"];
    if (!vol) return nil;
    return [NSString stringWithFormat:L(@"The model folder is on %@, which isn’t connected — connect it or choose another folder"), vol];
}

+ (long long)freeBytesForFolder:(NSString *)path {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *p = path.stringByStandardizingPath;
    while (p.length > 1 && ![fm fileExistsAtPath:p]) p = p.stringByDeletingLastPathComponent;
    if (![fm fileExistsAtPath:p]) return -1;
    NSDictionary *a = [fm attributesOfFileSystemForPath:p error:nil];
    return a[NSFileSystemFreeSize] ? [a[NSFileSystemFreeSize] longLongValue] : -1;
}

+ (BOOL)endpointIsSecure:(NSString *)endpoint {
    NSURLComponents *c = [NSURLComponents componentsWithString:[endpoint stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]];
    return c && [c.scheme.lowercaseString isEqualToString:@"https"] && c.host.length > 0;
}

+ (NSArray<NSString *> *)searchFolders {
    NSMutableArray *a = [NSMutableArray arrayWithObject:[self hubCache]];
    NSString *usual = [self hubCacheWithOverride:nil environment:NSProcessInfo.processInfo.environment home:NSHomeDirectory()];
    NSArray *more = [NSUserDefaults.standardUserDefaults arrayForKey:@"modelFolders"] ?: @[];
    for (id f in [@[usual] arrayByAddingObjectsFromArray:more])
        if ([f isKindOfClass:NSString.class] && [f length] && ![a containsObject:f]) [a addObject:f];
    return a;
}

static NSString *RepoFolderName(NSString *repo) {
    return [@"models--" stringByAppendingString:[repo stringByReplacingOccurrencesOfString:@"/" withString:@"--"]];
}

+ (NSString *)snapshotOfRepo:(NSString *)repo inFolders:(NSArray<NSString *> *)folders complete:(BOOL (^)(NSString *))complete {
    NSFileManager *fm = NSFileManager.defaultManager;
    for (NSString *folder in folders) {
        NSString *root = [folder stringByAppendingPathComponent:RepoFolderName(repo)];
        NSString *snaps = [root stringByAppendingPathComponent:@"snapshots"];
        NSString *ref = [[NSString stringWithContentsOfFile:[root stringByAppendingPathComponent:@"refs/main"]
                                                   encoding:NSUTF8StringEncoding error:nil]
                         stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
        NSMutableArray *order = [NSMutableArray array];
        if (ref.length) [order addObject:ref];
        [order addObjectsFromArray:[fm contentsOfDirectoryAtPath:snaps error:nil] ?: @[]];
        for (NSString *snap in order) {
            NSString *dir = [snaps stringByAppendingPathComponent:snap];
            if (complete(dir)) return dir;
        }
    }
    return nil;
}

+ (NSString *)disconnectedVolumeForRepo:(NSString *)repo locations:(NSDictionary<NSString *, NSString *> *)locations
                            volumesRoot:(NSString *)volumesRoot {
    NSString *folder = locations[repo];
    return [folder isKindOfClass:NSString.class] ? [self disconnectedVolumeForFolder:folder volumesRoot:volumesRoot] : nil;
}

static double GB(void) { return NSProcessInfo.processInfo.physicalMemory / 1073741824.0; }

static OVModel *M(NSString *repo, NSString *title, NSString *details, OVModelKind kind, double gb, BOOL rec) {
    OVModel *m = [OVModel new];
    m.repo = repo; m.title = title; m.details = details; m.kind = kind;
    m.approxBytes = (long long)(gb * 1e9); m.recommended = rec;
    m.languages = @[];
    m.needs = @[];
    return m;
}

- (instancetype)init {
    if ((self = [super init])) {
        _active = [NSMutableDictionary dictionary];
        _cancelled = [NSMutableSet set];
        _asrWaiters = [NSMutableArray array];
        _migrationTried = [NSMutableSet set];
        NSMutableArray *list = [@[
            M(@"mlx-community/OmniVoice-bf16", @"OmniVoice · Apple MLX",
              @"Apple Silicon build of OmniVoice in full 16-bit quality, loaded straight from the download. About 3 GB of RAM while speaking; Whisper is unloaded meanwhile. 600+ languages.",
              OVModelTTS, 1.64, YES),
            M(kBaseRepo, @"OmniVoice · original",
              @"Original k2-fsa weights, converted for Apple Silicon on first use. No download if VoiceStudio already has it.",
              OVModelTTS, 3.27, NO),
            M(@"mlx-community/whisper-large-v3-turbo-asr-fp16", @"Whisper Large v3 Turbo · MLX",
              @"Speech recognition for sample transcripts and clarity checks, in full 16-bit quality (~1.9 GB of RAM). Runs only while needed.",
              OVModelASR, 1.62, YES),
            M(@"mlx-community/VoxCPM2-bf16", @"VoxCPM2 · Apple MLX",
              @"A second speech engine: invents a voice from a description, follows instructions such as “whispering, slowly”, 48 kHz. 30 languages, without Ukrainian. About 7 GB of RAM; for training a voice too.",
              OVModelVox, 4.96, GB() >= 15.5),
            M(@"mlx-community/VoxCPM2-8bit", @"VoxCPM2 · 8-bit",
              @"The same model in a smaller form for Macs with 8 GB: about 5 GB of RAM, almost the same sound.",
              OVModelVox, 3.23, GB() < 15.5),
        ] mutableCopy];
        OVModel *tok = M(kAudioTokenizerRepo, @"Higgs Audio v2 tokenizer", @"", OVModelTTS, 0.8, NO);
        tok.hidden = YES;
        [list addObject:tok];
        for (NSDictionary *c in [NSArray arrayWithContentsOfFile:[self customFile]] ?: @[]) {
            OVModel *m = M(c[@"repo"], c[@"title"] ?: c[@"repo"], c[@"details"] ?: @"Added manually", [c[@"kind"] integerValue], 0, NO);
            m.custom = YES;
            m.languages = c[@"languages"] ?: @[];
            // details saved by older versions were in Russian; details are now English and translated at display time
            if ([m.details rangeOfCharacterFromSet:[NSCharacterSet characterSetWithRange:NSMakeRange(0x0400, 0x100)]].location != NSNotFound)
                m.details = m.languages.count ? [@"Languages: " stringByAppendingString:[m.languages componentsJoinedByString:@", "]]
                          : [m.repo hasPrefix:@"/"] ? [@"Local folder: " stringByAppendingString:[m.repo stringByAbbreviatingWithTildeInPath]]
                          : @"Added manually";
            m.approxBytes = [c[@"bytes"] longLongValue];
            [list addObject:m];
        }
        [self addCatalog:list];
        _all = list;
    }
    return self;
}

/// The built-in OmniVoice and VoxCPM2 entries learn their languages from the catalog; family "more" comes from it.
- (void)addCatalog:(NSMutableArray<OVModel *> *)list {
    for (NSDictionary *c in [OVCatalog entries]) {
        NSString *family = c[@"family"], *identifier = c[@"id"], *repo = c[@"mac"][@"repo"];
        if (![family isEqualToString:@"more"]) {
            OVModelKind kind = [family isEqualToString:@"voxcpm2"] ? OVModelVox : OVModelTTS;
            for (OVModel *m in list)
                if (m.kind == kind && !m.custom && !m.hidden) { m.catalogId = identifier; m.languages = c[@"languages"] ?: @[]; }
            continue;
        }
        OVModel *m = M(repo, c[@"title"], c[@"strong"] ?: @"", OVModelMore, [c[@"mac"][@"gb"] doubleValue], NO);
        m.catalogId = identifier;
        m.languages = c[@"languages"] ?: @[];
        m.needs = c[@"needs"] ?: @[];
        [list addObject:m];
        for (NSString *need in m.needs) {
            if ([[list valueForKey:@"repo"] containsObject:need]) continue;
            OVModel *n = M(need, need, @"", OVModelMore, 0, NO);
            n.hidden = YES;
            [list addObject:n];
        }
    }
}

- (NSString *)customFile { return [[OVPaths support] stringByAppendingPathComponent:@"custom-models.plist"]; }

- (void)saveCustom {
    NSMutableArray *a = [NSMutableArray array];
    for (OVModel *m in self.all)
        if (m.custom) [a addObject:@{@"repo": m.repo, @"kind": @(m.kind), @"title": m.title, @"details": m.details ?: @"",
                                     @"languages": m.languages ?: @[], @"bytes": @(m.approxBytes)}];
    [a writeToFile:[self customFile] atomically:YES];
}

- (void)changed { [NSNotificationCenter.defaultCenter postNotificationName:OVModelsDidChangeNotification object:self]; }

- (NSArray<OVModel *> *)modelsOfKind:(OVModelKind)kind {
    return [self.all filteredArrayUsingPredicate:[NSPredicate predicateWithBlock:^BOOL(OVModel *m, id b) {
        return m.kind == kind && !m.catalog && !m.hidden;
    }]];
}

- (NSArray<OVModel *> *)catalogOfKind:(OVModelKind)kind {
    return [self.all filteredArrayUsingPredicate:[NSPredicate predicateWithBlock:^BOOL(OVModel *m, id b) {
        return m.kind == kind && m.catalog;
    }]];
}

- (OVModel *)modelForRepo:(NSString *)repo {
    for (OVModel *m in self.all) if ([m.repo caseInsensitiveCompare:repo ?: @""] == NSOrderedSame) return m;
    return nil;
}

#pragma mark - Selection

- (OVModel *)selectedOfKind:(OVModelKind)kind key:(NSString *)key {
    OVModel *m = [self modelForRepo:[NSUserDefaults.standardUserDefaults stringForKey:key] ?: @""];
    if (m.installed && m.kind == kind) return m;
    for (OVModel *x in [self modelsOfKind:kind]) if (x.installed) return x;
    return nil;
}
- (OVModel *)ttsModel { return [self selectedOfKind:OVModelTTS key:@"ttsModel"]; }
- (OVModel *)asrModel { return [self selectedOfKind:OVModelASR key:@"asrModel"]; }
- (OVModel *)voxModel { return [self selectedOfKind:OVModelVox key:@"voxModel"]; }
- (OVModel *)modelForCatalogId:(NSString *)identifier {
    OVModel *first = nil;
    for (OVModel *m in self.all) {
        if (![m.catalogId isEqualToString:identifier]) continue;
        if (m.installed) return m;
        if (!first || m.recommended) first = m;
    }
    return first;
}
- (OVModel *)moreSelection {
    NSString *identifier = [NSUserDefaults.standardUserDefaults stringForKey:@"moreModel"];
    for (OVModel *m in [self modelsOfKind:OVModelMore]) if ([m.catalogId isEqualToString:identifier]) return m;
    return nil;
}
- (OVModel *)moreModel {
    OVModel *m = self.moreSelection;
    if (m.installed) return m;
    if (m.downloading || m.missingVolume) return nil;
    for (OVModel *x in [self modelsOfKind:OVModelMore]) if (x.installed) return x;
    return nil;
}
- (NSDictionary *)moreSpec {
    OVModel *m = self.moreModel;
    return m ? @{@"path": m.localPath, @"id": m.catalogId} : nil;
}
- (void)fillMoreRequest:(NSMutableDictionary *)request {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    for (NSString *k in @[@"asr_path", @"improve", @"vox", @"vox_model", @"design"]) [request removeObjectForKey:k];
    double speed = [request[@"params"][@"speed"] doubleValue];
    if (speed <= 0) speed = [d doubleForKey:@"speed"] > 0 ? [d doubleForKey:@"speed"] : 1;
    id emotion = [d objectForKey:@"moreEmotion"];
    request[@"engine"] = @"more";
    if (self.moreSpec) request[@"model"] = self.moreSpec;
    request[@"params"] = @{@"speed": @(speed)};
    request[@"more"] = @{@"emotion": @(MIN(1, MAX(0, emotion ? [emotion doubleValue] : 0.5)))};
}
- (OVModel *)voxLoRA { OVModel *m = [self loraSelectionOfKind:OVModelVoxLoRA]; return m.installed ? m : nil; }
static NSString *LoRAKey(OVModelKind kind) { return kind == OVModelVoxLoRA ? @"voxLoraModel" : @"loraModel"; }
- (OVModel *)loraSelectionOfKind:(OVModelKind)kind {
    OVModel *m = [self modelForRepo:[NSUserDefaults.standardUserDefaults stringForKey:LoRAKey(kind)] ?: @""];
    return m.kind == kind ? m : nil;
}
- (OVModel *)loraSelection { return [self loraSelectionOfKind:OVModelLoRA]; }
- (void)clearLoRAOfKind:(OVModelKind)kind {
    [NSUserDefaults.standardUserDefaults removeObjectForKey:LoRAKey(kind)];
    [self changed];
}
- (OVModel *)loraModel { OVModel *m = self.loraSelection; return m.installed ? m : nil; }

- (void)select:(OVModel *)m {
    if (m.kind == OVModelLoRA || m.kind == OVModelVoxLoRA) { [self selectLoRA:m]; return; }
    if (m.kind == OVModelMore) {
        [NSUserDefaults.standardUserDefaults setObject:m.catalogId forKey:@"moreModel"];
        [self changed];
        return;
    }
    [NSUserDefaults.standardUserDefaults setObject:m.repo forKey:m.kind == OVModelTTS ? @"ttsModel" : m.kind == OVModelVox ? @"voxModel" : @"asrModel"];
    [self changed];
}

- (void)selectLoRA:(OVModel *)m {
    if (m) {
        if (m.catalog) [self adopt:m];
        [NSUserDefaults.standardUserDefaults setObject:m.repo forKey:LoRAKey(m.kind)];
        if (!m.installed && !m.downloading) [self download:m]; // auto-fetch the adapter
    } else {
        [NSUserDefaults.standardUserDefaults removeObjectForKey:@"loraModel"];
    }
    [self changed];
}

#pragma mark - Detection (HF cache layout)

/// Where `repo` is downloaded: the folder asked for, else the current one.
- (NSString *)repoDir:(NSString *)repo {
    NSString *folder = [self modelForRepo:repo].downloadFolder ?: [OVModels hubCache];
    return [folder stringByAppendingPathComponent:RepoFolderName(repo)];
}

- (NSString *)legacyDir:(NSString *)repo {
    return [[OVPaths models] stringByAppendingPathComponent:[repo stringByReplacingOccurrencesOfString:@"/" withString:@"__"]];
}

/// A VoxCPM2 checkpoint in the MLX form (the original one needs PyTorch to be read).
static BOOL IsVoxConfig(NSString *path) {
    NSData *d = [NSData dataWithContentsOfFile:path];
    NSDictionary *c = d ? [NSJSONSerialization JSONObjectWithData:d options:0 error:nil] : nil;
    if (![c isKindOfClass:NSDictionary.class]) return NO;
    return [c[@"model_type"] isEqual:@"voxcpm2"] || [c[@"architecture"] isEqual:@"voxcpm2"];
}

/// Voices taught on the Training page: <data>/training/<name>/step-N, newest first.
- (void)listTrained {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSMutableArray *list = [[self.all filteredArrayUsingPredicate:[NSPredicate predicateWithFormat:@"trained == NO"]] mutableCopy];
    NSUInteger before = self.all.count;
    NSMutableArray *found = [NSMutableArray array];
    NSString *root = [OVPaths voxTraining];
    for (NSString *name in [[fm contentsOfDirectoryAtPath:root error:nil] sortedArrayUsingSelector:@selector(localizedStandardCompare:)]) {
        NSString *dir = [root stringByAppendingPathComponent:name];
        NSArray *steps = [[fm contentsOfDirectoryAtPath:dir error:nil] sortedArrayUsingSelector:@selector(localizedStandardCompare:)];
        for (NSString *step in steps.reverseObjectEnumerator) {
            NSString *path = [dir stringByAppendingPathComponent:step];
            if (![step hasPrefix:@"step-"] || ![self folderLooksComplete:path kind:OVModelVoxLoRA]) continue;
            OVModel *m = [self modelForRepo:path] ?: M(path, [NSString stringWithFormat:@"%@ · %ld", name, (long)[step substringFromIndex:5].integerValue],
                                                       @"Trained on this Mac", OVModelVoxLoRA, 0, NO);
            m.trained = YES;
            [list removeObject:m];   // a folder the user added by hand before
            [found addObject:m];
        }
    }
    if (found.count || list.count != before) self.all = [list arrayByAddingObjectsFromArray:found];
}

- (BOOL)folderLooksComplete:(NSString *)dir kind:(OVModelKind)kind {
    NSFileManager *fm = NSFileManager.defaultManager;
    // fileExistsAtPath follows symlinks: dangling HF-cache links count as missing
    if (kind == OVModelVoxLoRA)
        return [fm fileExistsAtPath:[dir stringByAppendingPathComponent:@"lora_weights.safetensors"]];
    if (kind == OVModelLoRA)
        return [fm fileExistsAtPath:[dir stringByAppendingPathComponent:@"adapter_config.json"]] &&
               [fm fileExistsAtPath:[dir stringByAppendingPathComponent:@"adapter_model.safetensors"]];
    if (![fm fileExistsAtPath:[dir stringByAppendingPathComponent:@"config.json"]]) return NO;
    BOOL weights = NO;
    for (NSString *f in [fm contentsOfDirectoryAtPath:dir error:nil])
        if (([f hasSuffix:@".safetensors"] || [f isEqualToString:@"pytorch_model.bin"]) &&
            [fm fileExistsAtPath:[dir stringByAppendingPathComponent:f]]) weights = YES;
    if (!weights) return NO;
    BOOL vox = IsVoxConfig([dir stringByAppendingPathComponent:@"config.json"]);
    if (kind == OVModelVox) return vox && [fm fileExistsAtPath:[dir stringByAppendingPathComponent:@"tokenizer.json"]];
    if (kind == OVModelTTS && vox) return NO;   // OmniVoice cannot load it
    if (kind == OVModelTTS && ![dir containsString:@"higgs-audio"]) {
        if (![fm fileExistsAtPath:[dir stringByAppendingPathComponent:@"tokenizer.json"]]) return NO;
        NSString *at = [dir stringByAppendingPathComponent:@"audio_tokenizer"];
        if ([fm fileExistsAtPath:at]) return [fm fileExistsAtPath:[at stringByAppendingPathComponent:@"model.safetensors"]];
        // no bundled audio tokenizer: OmniVoice falls back to eustlb/higgs-audio-v2-tokenizer
        return [self modelForRepo:kAudioTokenizerRepo].installed;
    }
    return YES;
}

- (NSString *)snapshotFor:(OVModel *)m {
    if ([m.repo hasPrefix:@"/"]) // local folder (e.g. a LoRA trained by the user)
        return [self folderLooksComplete:m.repo kind:m.kind] ? m.repo : nil;
    for (NSString *need in m.needs) if (![self modelForRepo:need].installed) return nil;
    BOOL dependency = m.hidden && m.kind == OVModelMore;   // a "needs" repository: weights are enough
    return [OVModels snapshotOfRepo:m.repo inFolders:[OVModels searchFolders] complete:^BOOL(NSString *dir) {
        return dependency ? [self hasSafetensors:dir] : [self folderLooksComplete:dir kind:m.kind];
    }];
}

- (BOOL)hasSafetensors:(NSString *)dir {
    NSFileManager *fm = NSFileManager.defaultManager;
    for (NSString *f in [fm contentsOfDirectoryAtPath:dir error:nil])
        if ([f hasSuffix:@".safetensors"] && [fm fileExistsAtPath:[dir stringByAppendingPathComponent:f]]) return YES;
    return NO;
}

/// Remembers where each model was found, to say which disk it is on when that disk is away.
- (void)noteLocations {
    NSDictionary *old = [NSUserDefaults.standardUserDefaults dictionaryForKey:@"modelLocations"] ?: @{};
    NSMutableDictionary *now = [old mutableCopy];
    for (OVModel *m in self.all) {
        if (m.hidden || [m.repo hasPrefix:@"/"]) continue;
        m.missingVolume = nil;
        if (m.installed) now[m.repo] = m.localPath.stringByDeletingLastPathComponent.stringByDeletingLastPathComponent.stringByDeletingLastPathComponent;
        else if (!m.downloading) m.missingVolume = [OVModels disconnectedVolumeForRepo:m.repo locations:old volumesRoot:@"/Volumes"];
    }
    if (![now isEqualToDictionary:old]) [NSUserDefaults.standardUserDefaults setObject:now forKey:@"modelLocations"];
}

- (void)rescan {
    [self listTrained];
    // the audio tokenizer first: other TTS folders depend on it
    NSArray *ordered = [self.all sortedArrayUsingComparator:^NSComparisonResult(OVModel *a, OVModel *b) {
        return [@(!a.hidden) compare:@(!b.hidden)];
    }];
    for (OVModel *m in ordered) {
        if (m.downloading) continue;
        m.localPath = [self snapshotFor:m];
    }
    [self noteLocations];
    // models downloaded by earlier versions into our own folder → move into the HF cache (no re-download)
    NSFileManager *fm = NSFileManager.defaultManager;
    BOOL migrate = ![NSUserDefaults.standardUserDefaults boolForKey:@"disableLegacyMigration"];
    for (OVModel *m in self.all)
        if (migrate && m.installed && ![m.repo hasPrefix:@"/"] && [fm fileExistsAtPath:[self legacyDir:m.repo]])
            [fm removeItemAtPath:[self legacyDir:m.repo] error:nil]; // already in the cache: the old copy is redundant
    if (migrate) for (OVModel *m in self.all)
        if (!m.installed && !m.downloading && ![self.migrationTried containsObject:m.repo] &&
            [NSFileManager.defaultManager fileExistsAtPath:[self legacyDir:m.repo]]) {
            [self.migrationTried addObject:m.repo];
            [self download:m];
        }
    [self changed];
}

#pragma mark - Download into the HF cache

- (NSString *)endpoint {
    NSString *e = [[NSUserDefaults.standardUserDefaults stringForKey:@"hfEndpoint"]
                   stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceCharacterSet];
    if (!e.length) e = @"https://huggingface.co";
    while ([e hasSuffix:@"/"]) e = [e substringToIndex:e.length - 1];
    return e;
}

- (NSDictionary *)headers {
    NSString *tok = [[NSUserDefaults.standardUserDefaults stringForKey:@"hfToken"]
                     stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    return tok.length ? @{@"Authorization": [@"Bearer " stringByAppendingString:tok]} : @{};
}

static NSString *PercentPath(NSString *p) {
    return [p stringByAddingPercentEncodingWithAllowedCharacters:NSCharacterSet.URLPathAllowedCharacterSet];
}

/// Keep weights + configs; skip training state, docs and other frameworks' duplicates.
- (NSArray<NSDictionary *> *)filterFiles:(NSArray *)tree kind:(OVModelKind)kind {
    NSMutableSet *names = [NSMutableSet set];
    for (NSDictionary *f in tree) if ([f[@"type"] isEqualToString:@"file"]) [names addObject:f[@"path"]];
    BOOL hasSafetensors = NO;
    for (NSString *p in names) if ([p hasSuffix:@".safetensors"]) hasSafetensors = YES;
    BOOL adapter = [names containsObject:@"adapter_model.safetensors"];
    NSMutableArray *files = [NSMutableArray array];
    for (NSDictionary *f in tree) {
        if (![f[@"type"] isEqualToString:@"file"]) continue;
        NSString *p = f[@"path"], *lower = [f[@"path"] lowercaseString], *ext = lower.pathExtension, *name = lower.lastPathComponent;
        if (kind == OVModelMore && [ext isEqualToString:@"txt"]) { [files addObject:f]; continue; }   // vocabularies
        if ([@[@"md", @"msgpack", @"h5", @"onnx", @"ot", @"tflite", @"gguf", @"mlmodel", @"png", @"jpg", @"jpeg", @"gif", @"wav", @"mp3", @"ogg", @"flac", @"m4a",
               @"pkl", @"gitattributes", @"bak", @"orig_bak", @"txt"] containsObject:ext] && ![name isEqualToString:@"merges.txt"]) continue;
        if ([name isEqualToString:@"optimizer.bin"] || [name isEqualToString:@"scheduler.bin"] || [name hasPrefix:@"random_states"]) continue;
        if ([lower hasPrefix:@"onnx/"] || [lower hasPrefix:@"coreml/"] || [lower hasPrefix:@".git"] || [lower hasPrefix:@"samples/"]) continue;
        if ([lower containsString:@"checkpoint-"] || [lower hasPrefix:@"runs/"]) continue;
        if (hasSafetensors && ([ext isEqualToString:@"bin"] || [ext isEqualToString:@"pt"] || [ext isEqualToString:@"pth"] || [ext isEqualToString:@"ckpt"])) continue;
        // an adapter repo may also carry a full merged model: only the adapter is needed
        if (kind == OVModelLoRA && adapter && [p isEqualToString:@"model.safetensors"]) continue;
        [files addObject:f];
    }
    return files;
}

- (void)download:(OVModel *)m toFolder:(NSString *)folder {
    if (m.downloading) return;
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    NSArray *known = [d arrayForKey:@"modelFolders"] ?: @[];
    if (![known containsObject:folder]) [d setObject:[known arrayByAddingObject:folder] forKey:@"modelFolders"];
    m.downloadFolder = folder;
    [self download:m];
}

- (void)download:(OVModel *)m {
    if (m.downloading || [m.repo hasPrefix:@"/"]) return;
    for (NSString *need in m.needs) {
        OVModel *n = [self modelForRepo:need];
        if (!n || n.installed || n.downloading) continue;
        n.downloadFolder = m.downloadFolder;
        [self download:n];
    }
    if (m.catalog) [self adopt:m];
    m.downloading = YES;
    m.error = nil;
    m.progress = 0;
    m.received = 0;
    m.total = m.approxBytes;
    m.downloadStatus = L(@"Getting the file list…");
    [self.cancelled removeObject:m.repo];
    [NSNotificationCenter.defaultCenter postNotificationName:OVModelDownloadNotification object:m.hidden ? nil : m.title userInfo:@{@"repo": m.repo, @"event": @"start"}];
    [self changed];
    if (![OVModels endpointIsSecure:[self endpoint]]) {
        [self finish:m error:L(@"The Hugging Face address in the settings is not https, so nothing was downloaded. Fix it on the Models page.")];
        return;
    }
    NSString *away = m.downloadFolder ? [OVModels disconnectedVolumeForFolder:m.downloadFolder volumesRoot:@"/Volumes"] : nil;
    NSString *gone = away ? [NSString stringWithFormat:L(@"The model is on disk %@, which isn’t connected"), away]
                          : m.downloadFolder ? nil : [OVModels hubCacheWarning];
    if (gone) { [self finish:m error:gone]; return; }
    [[OVRuntime shared] log:[NSString stringWithFormat:L(@"Downloading %@ to the Hugging Face cache: %@"), m.repo, m.downloadFolder ?: [OVModels hubCache]]];

    NSString *rev = [NSString stringWithFormat:@"%@/api/models/%@/revision/main", [self endpoint], m.repo];
    OVFetchJSON([NSURL URLWithString:rev], [self headers], ^(id info, NSError *err) {
        NSString *sha = [info isKindOfClass:NSDictionary.class] ? info[@"sha"] : nil;
        if (err || !sha.length) { [self finish:m error:err.localizedDescription ?: L(@"Couldn’t get model information")]; return; }
        NSString *api = [NSString stringWithFormat:@"%@/api/models/%@/tree/%@?recursive=true", [self endpoint], m.repo, sha];
        OVFetchJSON([NSURL URLWithString:api], [self headers], ^(id json, NSError *err2) {
            if (err2 || ![json isKindOfClass:NSArray.class]) {
                [self finish:m error:err2.localizedDescription ?: L(@"Couldn’t get the file list")];
                return;
            }
            NSArray *files = [self filterFiles:json kind:m.kind];
            if (m.kind == OVModelLoRA && ![[files valueForKey:@"path"] containsObject:@"adapter_model.safetensors"]) {
                [self finish:m error:L(@"The repository has no adapter_model.safetensors — it isn’t a LoRA adapter")];
                return;
            }
            long long total = 0;
            for (NSDictionary *f in files) total += [f[@"size"] longLongValue];
            if (!files.count || total == 0) { [self finish:m error:L(@"The repository has no model files")]; return; }
            m.total = total;
            m.approxBytes = total;
            [self downloadFiles:files index:0 done:0 sha:sha model:m];
        });
    });
}

- (void)downloadFiles:(NSArray *)files index:(NSUInteger)i done:(long long)done sha:(NSString *)sha model:(OVModel *)m {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *root = [self repoDir:m.repo];
    if ([self.cancelled containsObject:m.repo]) { [self finish:m error:nil]; return; }
    if (i >= files.count) {
        [fm createDirectoryAtPath:[root stringByAppendingPathComponent:@"refs"] withIntermediateDirectories:YES attributes:nil error:nil];
        [sha writeToFile:[root stringByAppendingPathComponent:@"refs/main"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
        [fm removeItemAtPath:[self legacyDir:m.repo] error:nil];
        [self afterDownload:m files:files];
        return;
    }
    NSDictionary *f = files[i];
    NSString *path = f[@"path"];
    long long size = [f[@"size"] longLongValue];
    NSString *etag = [f[@"lfs"] isKindOfClass:NSDictionary.class] ? f[@"lfs"][@"oid"] : f[@"oid"];
    NSString *blobs = [root stringByAppendingPathComponent:@"blobs"];
    NSString *blob = [blobs stringByAppendingPathComponent:etag];
    NSString *link = [[[root stringByAppendingPathComponent:@"snapshots"] stringByAppendingPathComponent:sha] stringByAppendingPathComponent:path];
    [fm createDirectoryAtPath:blobs withIntermediateDirectories:YES attributes:nil error:nil];

    void (^linkAndNext)(void) = ^{
        // snapshots/<sha>/<path> → ../../blobs/<etag>  (one more ../ per sub-folder)
        [fm createDirectoryAtPath:link.stringByDeletingLastPathComponent withIntermediateDirectories:YES attributes:nil error:nil];
        NSMutableString *rel = [NSMutableString stringWithString:@"../../"];
        for (NSUInteger d = 1; d < path.pathComponents.count; d++) [rel appendString:@"../"];
        [rel appendFormat:@"blobs/%@", etag];
        [fm removeItemAtPath:link error:nil];
        [fm createSymbolicLinkAtPath:link withDestinationPath:rel error:nil];
        [self downloadFiles:files index:i + 1 done:done + size sha:sha model:m];
    };

    if ([[fm attributesOfItemAtPath:blob error:nil] fileSize] == (unsigned long long)size && [fm fileExistsAtPath:blob]) {
        linkAndNext();
        return;
    }
    // same file from our old models folder: move it instead of downloading again
    NSString *legacy = [[self legacyDir:m.repo] stringByAppendingPathComponent:path];
    if ([[fm attributesOfItemAtPath:legacy error:nil] fileSize] == (unsigned long long)size && size > 0) {
        [fm removeItemAtPath:blob error:nil];
        if ([fm moveItemAtPath:legacy toPath:blob error:nil]) {
            m.received = done + size;
            m.progress = m.total > 0 ? (double)m.received / m.total : 0;
            m.downloadStatus = [NSString stringWithFormat:L(@"Moving to cache: %@"), path.lastPathComponent];
            [self changed];
            linkAndNext();
            return;
        }
    }
    m.downloadStatus = [NSString stringWithFormat:L(@"File %lu of %lu · %@"), (unsigned long)i + 1, (unsigned long)files.count, path.lastPathComponent];
    [self changed];
    NSURL *url = [NSURL URLWithString:[NSString stringWithFormat:@"%@/%@/resolve/%@/%@", [self endpoint], m.repo, sha, PercentPath(path)]];
    __block CFAbsoluteTime lastUI = 0;
    self.active[m.repo] = [OVDownloader download:url to:blob part:[blob stringByAppendingString:@".incomplete"]
                                         headers:[self headers] progress:^(long long r, long long t) {
        m.received = done + r;
        m.progress = m.total > 0 ? (double)m.received / m.total : 0;
        CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
        if (now - lastUI > 0.25) { lastUI = now; [self changed]; }
    } completion:^(NSError *err) {
        [self.active removeObjectForKey:m.repo];
        if ([self.cancelled containsObject:m.repo]) { [self finish:m error:nil]; return; }
        if (err) { [self finish:m error:err.localizedDescription]; return; }
        linkAndNext();
    }];
}

/// A TTS finetune without its own audio tokenizer needs the shared one as well.
- (void)afterDownload:(OVModel *)m files:(NSArray *)files {
    OVModel *tok = [self modelForRepo:kAudioTokenizerRepo];
    BOOL needsTokenizer = m.kind == OVModelTTS && !m.hidden && !tok.installed &&
        ![[files valueForKey:@"path"] containsObject:@"audio_tokenizer/model.safetensors"];
    [self finish:m error:nil];
    if (needsTokenizer) [self download:tok];
}

- (void)finish:(OVModel *)m error:(NSString *)error {
    BOOL wasCancelled = [self.cancelled containsObject:m.repo];
    m.downloading = NO;
    m.downloadStatus = nil;
    m.error = wasCancelled ? nil : error;
    [[OVRuntime shared] log:error ? [NSString stringWithFormat:L(@"Download of %@ failed: %@"), m.repo, error]
                           : wasCancelled ? [NSString stringWithFormat:L(@"Download stopped: %@"), m.repo]
                                          : [NSString stringWithFormat:L(@"✔ Model is in the Hugging Face cache: %@"), m.repo]];
    [self rescan];
    [NSNotificationCenter.defaultCenter postNotificationName:OVModelDownloadNotification object:m.hidden ? nil : m.title userInfo:
        @{@"repo": m.repo, @"event": wasCancelled ? @"cancelled" : error ? @"failed" : @"done", @"error": error ?: @""}];
    if (m.kind == OVModelASR) [self flushASRWaiters:error ?: (wasCancelled ? L(@"Whisper download stopped") : nil)];
}

- (void)cancelDownload:(OVModel *)m {
    [self.cancelled addObject:m.repo];
    [self.active[m.repo] cancel];
}

- (BOOL)remove:(OVModel *)m error:(NSError **)error {
    if ([m.repo hasPrefix:@"/"]) return NO;
    // the copy that is in use: <folder>/models--x/snapshots/<sha>
    NSString *root = m.localPath ? m.localPath.stringByDeletingLastPathComponent.stringByDeletingLastPathComponent : [self repoDir:m.repo];
    BOOL ok = [NSFileManager.defaultManager trashItemAtURL:[NSURL fileURLWithPath:root] resultingItemURL:nil error:error];
    if (ok) {
        NSMutableDictionary *at = [[NSUserDefaults.standardUserDefaults dictionaryForKey:@"modelLocations"] ?: @{} mutableCopy];
        [at removeObjectForKey:m.repo];
        [NSUserDefaults.standardUserDefaults setObject:at forKey:@"modelLocations"];
        m.downloadFolder = nil;
    }
    [self rescan];
    return ok;
}

#pragma mark - Custom & catalog

- (void)adopt:(OVModel *)m {
    if (!m.catalog) return;
    m.catalog = NO;
    m.custom = YES;
    [self saveCustom];
}

- (OVModel *)addCustomRepo:(NSString *)repo kind:(OVModelKind)kind {
    repo = [repo stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if ([repo hasPrefix:@"~"] || [repo hasPrefix:@"/"]) { // local folder, e.g. an adapter trained on a rented GPU
        repo = repo.stringByExpandingTildeInPath.stringByStandardizingPath;
        BOOL dir = NO;
        if (![NSFileManager.defaultManager fileExistsAtPath:repo isDirectory:&dir] || !dir) return nil;
        if ([NSFileManager.defaultManager fileExistsAtPath:[repo stringByAppendingPathComponent:@"adapter_config.json"]]) kind = OVModelLoRA;
        else if ([NSFileManager.defaultManager fileExistsAtPath:[repo stringByAppendingPathComponent:@"lora_weights.safetensors"]]) kind = OVModelVoxLoRA;
        else if (IsVoxConfig([repo stringByAppendingPathComponent:@"config.json"])) kind = OVModelVox;
    } else {
        for (NSString *prefix in @[@"https://huggingface.co/", @"http://huggingface.co/", @"huggingface.co/"])
            if ([repo hasPrefix:prefix]) repo = [repo substringFromIndex:prefix.length];
        NSArray *parts = [repo componentsSeparatedByString:@"/"];
        if (parts.count < 2 || ![parts[0] length] || ![parts[1] length]) return nil;
        repo = [NSString stringWithFormat:@"%@/%@", parts[0], parts[1]];
    }
    OVModel *existing = [self modelForRepo:repo];
    if (existing) { [self adopt:existing]; return existing; }
    OVModel *m = M(repo, [repo hasPrefix:@"/"] ? repo.lastPathComponent : repo,
                   [repo hasPrefix:@"/"] ? [@"Local folder: " stringByAppendingString:[repo stringByAbbreviatingWithTildeInPath]] : @"Added manually",
                   kind, 0, NO);
    m.custom = YES;
    self.all = [self.all arrayByAddingObject:m];
    [self saveCustom];
    [self rescan];
    return m;
}

#pragma mark - LoRA by Hugging Face link

static BOOL ValidRepoPart(NSString *p) {
    if (!p.length || p.length > 96 || [p hasPrefix:@"."]) return NO;
    static NSCharacterSet *bad;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        bad = [[NSCharacterSet characterSetWithCharactersInString:
                @"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-"] invertedSet];
    });
    return [p rangeOfCharacterFromSet:bad].location == NSNotFound;
}

+ (NSString *)repoFromHuggingFaceString:(NSString *)s {
    s = [s stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if (!s.length || s.length > 200) return nil;
    NSRange q = [s rangeOfCharacterFromSet:[NSCharacterSet characterSetWithCharactersInString:@"?#"]];
    if (q.location != NSNotFound) s = [s substringToIndex:q.location];
    BOOL hasHost = NO;
    for (NSString *scheme in @[@"https://", @"http://"])
        if ([s.lowercaseString hasPrefix:scheme]) { s = [s substringFromIndex:scheme.length]; hasHost = YES; }
    NSMutableArray<NSString *> *parts = [[s componentsSeparatedByString:@"/"] mutableCopy];
    while (parts.count && !parts.lastObject.length) [parts removeLastObject];   // trailing slash
    if (!hasHost && parts.count > 2) {
        NSString *h = parts[0].lowercaseString;
        hasHost = [h isEqualToString:@"huggingface.co"] || [h isEqualToString:@"hf.co"] || [h isEqualToString:@"www.huggingface.co"];
        if (!hasHost) return nil;
    } else if (!hasHost && parts.count == 2) {
        NSString *h = parts[0].lowercaseString;   // "huggingface.co/owner" is not a repo
        if ([h isEqualToString:@"huggingface.co"] || [h isEqualToString:@"hf.co"]) return nil;
    }
    if (hasHost) {
        if (!parts.count) return nil;
        NSString *h = parts[0].lowercaseString;
        if (![h isEqualToString:@"huggingface.co"] && ![h isEqualToString:@"hf.co"] && ![h isEqualToString:@"www.huggingface.co"]) return nil;
        [parts removeObjectAtIndex:0];
    }
    if (parts.count < 2) return nil;
    if (parts.count > 2) {
        NSString *view = parts[2];
        if (!([view isEqualToString:@"tree"] || [view isEqualToString:@"blob"] || [view isEqualToString:@"resolve"])) return nil;
        if (parts.count == 3) return nil;
    }
    NSString *owner = parts[0], *name = parts[1];
    if (!ValidRepoPart(owner) || !ValidRepoPart(name)) return nil;
    if (hasHost && [@[@"datasets", @"spaces", @"docs", @"api", @"models", @"collections"] containsObject:owner]) return nil;
    return [NSString stringWithFormat:@"%@/%@", owner, name];
}

- (void)addLoRAFromString:(NSString *)s completion:(void (^)(OVModel *, NSString *))completion {
    NSString *repo = [OVModels repoFromHuggingFaceString:s];
    if (!repo) { completion(nil, L(@"Enter a LoRA as “author/name” or a huggingface.co link.")); return; }
    if (OVNetwork.offline) { completion(nil, L(@"Offline mode is on, so the repository can’t be checked. Turn it off in Settings to add a LoRA by link.")); return; }
    if (![[self endpoint].lowercaseString hasPrefix:@"https://"]) {
        completion(nil, L(@"The Hugging Face address in the settings is not https, so the repository isn’t checked (your token must not go over an unencrypted connection)."));
        return;
    }
    NSURL *url = [NSURL URLWithString:[NSString stringWithFormat:@"%@/api/models/%@", [self endpoint], repo]];
    void (^fetch)(NSURL *, NSDictionary *, void (^)(id, NSError *)) = self.jsonFetcher ?: ^(NSURL *u, NSDictionary *h, void (^d)(id, NSError *)) { OVFetchJSON(u, h, d); };
    fetch(url, [self headers], ^(id json, NSError *err) {
        dispatch_async(dispatch_get_main_queue(), ^{
            if (![json isKindOfClass:NSDictionary.class]) {
                BOOL notFound = !err || ([err.domain isEqualToString:@"OV"] && err.code == 404);
                completion(nil, notFound ? [NSString stringWithFormat:L(@"Repository “%@” was not found on Hugging Face. Check the link."), repo]
                                         : [NSString stringWithFormat:L(@"Couldn’t reach Hugging Face for “%@”: %@"), repo, err.localizedDescription]);
                return;
            }
            NSMutableSet *files = [NSMutableSet set];
            for (id sib in [json[@"siblings"] isKindOfClass:NSArray.class] ? json[@"siblings"] : @[])
                if ([sib isKindOfClass:NSDictionary.class] && [sib[@"rfilename"] isKindOfClass:NSString.class]) [files addObject:sib[@"rfilename"]];
            if ([files containsObject:@"adapter_config.json"] && [files containsObject:@"adapter_model.bin"] && ![files containsObject:@"adapter_model.safetensors"]) {
                completion(nil, L(@".bin adapters aren’t supported — the repository needs adapter_model.safetensors."));
                return;
            }
            BOOL vox = [files containsObject:@"lora_weights.safetensors"];
            if (!vox && (![files containsObject:@"adapter_config.json"] || ![files containsObject:@"adapter_model.safetensors"])) {
                completion(nil, L(@"This repository has no LoRA adapter files (adapter_config.json). Pick a repository made with PEFT."));
                return;
            }
            OVModelKind kind = vox ? OVModelVoxLoRA : OVModelLoRA;
            OVModel *m = [self addCustomRepo:repo kind:kind];
            if (m && m.kind != kind) m = nil;
            completion(m, m ? nil : L(@"This repository is already in the list as a different kind of model."));
        });
    });
}

- (void)removeCustom:(OVModel *)m {
    if (!m.custom || m.downloading) return;
    if ([self loraSelectionOfKind:m.kind] == m) [NSUserDefaults.standardUserDefaults removeObjectForKey:LoRAKey(m.kind)];
    NSMutableArray *a = [self.all mutableCopy];
    [a removeObject:m];
    self.all = a;
    [self saveCustom];
    [self changed];
}

/// Discovers OmniVoice adapters and finetunes on Hugging Face (tags base_model:adapter/finetune).
- (void)refreshCatalog {
    if (self.catalogLoading) return;
    self.catalogLoading = YES;
    self.catalogError = nil;
    [self changed];
    NSMutableArray *found = [NSMutableArray array];
    __block int pending = 2;
    for (NSString *rel in @[@"adapter", @"finetune"]) {
        NSString *url = [NSString stringWithFormat:@"%@/api/models?filter=base_model:%@:%@&full=true&sort=downloads&limit=200",
                         [self endpoint], rel, kBaseRepo];
        OVFetchJSON([NSURL URLWithString:url], [self headers], ^(id json, NSError *err) {
            if (err) self.catalogError = err.localizedDescription;
            if ([json isKindOfClass:NSArray.class]) [found addObjectsFromArray:json];
            if (--pending == 0) [self applyCatalog:found];
        });
    }
}

- (void)applyCatalog:(NSArray *)items {
    NSMutableArray *list = [[self.all filteredArrayUsingPredicate:[NSPredicate predicateWithFormat:@"catalog == NO"]] mutableCopy];
    NSMutableSet *seen = [NSMutableSet setWithArray:[list valueForKey:@"repo"]];
    for (NSDictionary *it in items) {
        NSString *repo = it[@"id"];
        if (!repo.length || [seen containsObject:repo]) continue;
        NSString *lower = repo.lowercaseString;
        if ([lower containsString:@"mlx"] || [lower containsString:@"onnx"] || [lower containsString:@"gguf"] ||
            [lower containsString:@"tiny-random"] || [lower containsString:@"coreml"]) continue;
        NSSet *files = [NSSet setWithArray:[it[@"siblings"] valueForKey:@"rfilename"] ?: @[]];
        OVModelKind kind;
        if ([files containsObject:@"adapter_model.safetensors"] && [files containsObject:@"adapter_config.json"]) kind = OVModelLoRA;
        else if ([files containsObject:@"config.json"] && [files containsObject:@"model.safetensors"] && [files containsObject:@"tokenizer.json"]) kind = OVModelTTS;
        else continue;
        NSMutableArray *langs = [NSMutableArray array];
        for (NSString *t in it[@"tags"] ?: @[])
            if (t.length == 2 && [t rangeOfCharacterFromSet:NSCharacterSet.uppercaseLetterCharacterSet].location == NSNotFound) [langs addObject:t];
        if (langs.count > 30) [langs setArray:@[@"uk", @"multi"]]; // copies of the multilingual base keep all 600+ tags
        NSString *details = langs.count ? [@"Languages: " stringByAppendingString:[langs componentsJoinedByString:@", "]] : @"Language not specified";
        id gated = it[@"gated"];
        if (gated && ![gated isEqual:@NO]) details = [details stringByAppendingString:@" · Gated on Hugging Face, token required"];
        OVModel *m = M(repo, repo, details, kind, 0, NO);
        m.catalog = YES;
        m.languages = langs;
        m.downloads = [it[@"downloads"] integerValue];
        [seen addObject:repo];
        [list addObject:m];
    }
    self.all = list;
    self.catalogLoading = NO;
    [self rescan];
}

#pragma mark - Whisper on demand

- (void)whenASRReady:(void (^)(OVModel *, NSString *))ready {
    if (self.asrModel) { ready(self.asrModel, nil); return; }
    [self.asrWaiters addObject:[ready copy]];
    for (OVModel *m in [self modelsOfKind:OVModelASR]) if (m.downloading) return;
    for (OVModel *m in [self modelsOfKind:OVModelASR]) if (m.recommended) { [self download:m]; return; }
}

- (void)flushASRWaiters:(NSString *)error {
    if (!self.asrModel && !error) return;
    NSArray *w = self.asrWaiters.copy;
    [self.asrWaiters removeAllObjects];
    for (void (^b)(OVModel *, NSString *) in w) b(self.asrModel, self.asrModel ? nil : (error ?: L(@"Whisper isn’t downloaded")));
}
@end
