#import "OVVoxTraining.h"
#import "OVDesign.h"
#import "OVJobs.h"
#import "OVLocale.h"
#import "OVModels.h"
#import "OVPages.h"
#import "OVPaths.h"
#import "OVStore.h"
#import "OVTrainingModel.h"
#import "OVVox.h"
#import "OVWorker.h"
#import "OVYouTubeSheet.h"

static NSString *const kJobKind = @"voxtrain";

/// What a running training has said so far (job id → {"curve": [[step, loss]], "last": the train event, "dataset": {...},
/// "note": what stays on the page until the run ends}).
/// Kept outside the page: it is rebuilt when the user comes back.
static NSMutableDictionary<NSString *, NSMutableDictionary *> *Notes(void) {
    static NSMutableDictionary *d;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ d = [NSMutableDictionary dictionary]; });
    return d;
}

static NSString *RunFolder(NSString *slug) { return [[OVPaths voxTraining] stringByAppendingPathComponent:slug]; }

/// The newest saved step still in a run's folder, 0 when none is left. Read from disk each time: a step may have been deleted
/// on the Models page or in the Finder. A run can go on while it has one; the optimizer state alone is nothing.
static NSInteger LastSavedStep(NSString *folder) {
    NSFileManager *fm = NSFileManager.defaultManager;
    NSInteger last = 0;
    for (NSString *name in [fm contentsOfDirectoryAtPath:folder error:nil])
        if ([name hasPrefix:@"step-"] && [fm fileExistsAtPath:[[folder stringByAppendingPathComponent:name] stringByAppendingPathComponent:@"lora_weights.safetensors"]])
            last = MAX(last, [name substringFromIndex:5].integerValue);
    return last;
}

/// info.json of a run: title, created, phrases, seconds, language, step, loss (the same file on every system).
static NSMutableDictionary *ReadInfo(NSString *folder) {
    NSData *d = [NSData dataWithContentsOfFile:[folder stringByAppendingPathComponent:@"info.json"]];
    id o = d ? [NSJSONSerialization JSONObjectWithData:d options:NSJSONReadingMutableContainers error:nil] : nil;
    return [o isKindOfClass:NSMutableDictionary.class] ? o : nil;
}

static void WriteInfo(NSDictionary *info, NSString *folder) {
    NSData *d = [NSJSONSerialization dataWithJSONObject:info options:NSJSONWritingPrettyPrinted error:nil];
    [d writeToFile:[folder stringByAppendingPathComponent:@"info.json"] atomically:YES];
}

#pragma mark - The job

@interface OVVoxTrainRunner : NSObject <OVJobRunner>
@end

@implementation OVVoxTrainRunner {
    OVJobContext *_ctx;
    NSDictionary *_req;
    NSString *_id, *_folder;
    id _busy, _events;
    BOOL _started, _training, _ended;
}

- (void)start:(OVJob *)job context:(OVJobContext *)ctx {
    _ctx = ctx;
    _req = job.runnerRequest;
    _id = job.identifier;
    _folder = RunFolder(_req[@"name"]);
    Notes()[_id] = [@{@"curve": [NSMutableArray array]} mutableCopy];
    __weak typeof(self) w = self;
    NSNotificationCenter *nc = NSNotificationCenter.defaultCenter;
    _events = [nc addObserverForName:OVWorkerEventNotification object:nil queue:NSOperationQueue.mainQueue
                          usingBlock:^(NSNotification *n) { [w event:n.userInfo]; }];
    if (OVWorker.shared.busy) {   // a page talks to the engine directly
        [ctx setStatus:L(@"Waiting for the engine…")];
        _busy = [nc addObserverForName:OVWorkerDidChangeNotification object:nil queue:NSOperationQueue.mainQueue
                            usingBlock:^(NSNotification *n) { [w begin]; }];
        return;
    }
    [self begin];
}

- (void)begin {
    if (_started || _ended || OVWorker.shared.busy) return;
    _started = YES;
    if (_busy) [NSNotificationCenter.defaultCenter removeObserver:_busy];
    _busy = nil;
    [NSFileManager.defaultManager createDirectoryAtPath:_folder withIntermediateDirectories:YES attributes:nil error:nil];
    if ([_req[@"resume"] boolValue]) { [self train]; return; }
    NSMutableDictionary *r = [@{@"cmd": @"prepare_dataset", @"audios": _req[@"audios"] ?: @[], @"out_dir": _folder,
                                @"asr_path": _req[@"asr_path"] ?: @""} mutableCopy];
    if ([_req[@"language"] length]) r[@"language"] = _req[@"language"];
    OVJobContext *ctx = _ctx;
    [OVWorker.shared request:r status:^(NSString *m) { [ctx setStatus:m]; } progress:^(double v) { [ctx setProgress:0.15 * v]; }
                        done:^(NSDictionary *data, NSString *error) {
        if (self->_ended) return;
        if (error || ctx.stopRequested) { [self fail:error ?: @"Stopped"]; return; }
        NSMutableDictionary *info = [@{@"title": self->_req[@"title"] ?: self->_req[@"name"], @"created": @(NSDate.date.timeIntervalSince1970)} mutableCopy];
        for (NSString *k in @[@"phrases", @"seconds", @"language", @"examples"]) if (data[k]) info[k] = data[k];
        WriteInfo(info, self->_folder);
        Notes()[self->_id][@"dataset"] = data;
        [self train];
    }];
}

- (void)train {
    // a mark left by an earlier run is removed here, not by the script: Stop pressed while the engine starts must count
    [NSFileManager.defaultManager removeItemAtPath:[_folder stringByAppendingPathComponent:@"stop"] error:nil];
    _training = YES;
    OVJobContext *ctx = _ctx;
    NSDictionary *r = @{@"cmd": @"train_lora", @"model": _req[@"model"] ?: @"", @"manifest": [_folder stringByAppendingPathComponent:@"train.jsonl"],
                        @"out_dir": _folder, @"steps": _req[@"steps"] ?: @600, @"rank": _req[@"rank"] ?: @32, @"lr": _req[@"lr"] ?: @1e-4,
                        @"resume": @([_req[@"resume"] boolValue])};
    [OVWorker.shared request:r status:^(NSString *m) { [ctx setStatus:m]; } progress:^(double v) { [ctx setProgress:0.15 + 0.85 * v]; }
                        done:^(NSDictionary *data, NSString *error) {
        if (self->_ended) return;
        NSString *lora = [data[@"lora"] isKindOfClass:NSString.class] ? data[@"lora"] : nil;
        if (error || !lora) { [self fail:error ?: L(@"The task failed.")]; return; }
        NSMutableDictionary *info = ReadInfo(self->_folder) ?: [NSMutableDictionary dictionary];
        info[@"step"] = data[@"step"] ?: @0;
        info[@"loss"] = data[@"loss"] ?: @0;
        WriteInfo(info, self->_folder);
        [self end];
        [NSUserDefaults.standardUserDefaults setObject:lora forKey:@"voxLoraModel"];   // switched on for the Speech page
        [OVModels.shared rescan];
        // gives the training's memory back; after this turn, when what waited for the engine has been served
        dispatch_async(dispatch_get_main_queue(), ^{ if (!OVWorker.shared.busy) [OVWorker.shared shutdown]; });
        [ctx succeedWithResult:data outputs:@[]];
    }];
}

- (void)event:(NSDictionary *)e {
    BOOL note = [e[@"event"] isEqual:@"note"];
    if (!_training || !(note || [e[@"event"] isEqual:@"train"])) return;
    NSMutableDictionary *n = Notes()[_id];
    if (note) n[@"note"] = e[@"msg"];
    else {
        n[@"last"] = e;
        if (e[@"step"] && e[@"loss"]) [n[@"curve"] addObject:@[e[@"step"], e[@"loss"]]];
    }
    [NSNotificationCenter.defaultCenter postNotificationName:OVJobsDidChangeNotification object:[OVJobs.shared jobWithId:_id]];
}

- (void)end {
    _ended = YES;
    for (id o in @[_busy ?: NSNull.null, _events ?: NSNull.null]) if (o != NSNull.null) [NSNotificationCenter.defaultCenter removeObserver:o];
    _busy = _events = nil;
}

- (void)fail:(NSString *)message {
    if (_ended) return;
    [self end];
    [_ctx failWithError:message];
}

- (void)stop:(OVJob *)job {
    if (!_started) { [self fail:@"Stopped"]; return; }
    if (!_training) { [OVWorker.shared stop]; return; }   // its done block answers "Stopped"
    [_ctx setStatus:L(@"Saving the voice…")];
    [[NSData data] writeToFile:[_folder stringByAppendingPathComponent:@"stop"] atomically:YES];   // the trainer looks for it after every step
}

- (void)kill:(OVJob *)job { [OVWorker.shared stop]; }
@end

#pragma mark - Loss chart

@interface OVVoxCurve : NSView
@property (nonatomic, copy) NSArray<NSArray<NSNumber *> *> *points;   // [step, loss], oldest first
@end

@implementation OVVoxCurve
- (NSSize)intrinsicContentSize { return NSMakeSize(NSViewNoIntrinsicMetric, 130); }
- (void)setPoints:(NSArray *)p { _points = [p copy]; self.needsDisplay = YES; }
- (void)drawRect:(NSRect)dirty {
    NSRect box = NSInsetRect(self.bounds, 0.5, 0.5);
    NSBezierPath *frame = [NSBezierPath bezierPathWithRoundedRect:box xRadius:10 yRadius:10];
    [OVColor(OVRoleField) setFill];
    [frame fill];
    [OVColor(OVRoleBorder) setStroke];
    [frame stroke];
    NSUInteger n = self.points.count;
    if (n < 2) {
        NSDictionary *a = @{NSFontAttributeName: [NSFont systemFontOfSize:12], NSForegroundColorAttributeName: OVColor(OVRoleMuted)};
        NSString *t = L(@"The graph appears after the first steps.");
        NSSize sz = [t sizeWithAttributes:a];
        [t drawAtPoint:NSMakePoint(NSMidX(box) - sz.width / 2, NSMidY(box) - sz.height / 2) withAttributes:a];
        return;
    }
    double lo = INFINITY, hi = -INFINITY;
    for (NSArray<NSNumber *> *p in self.points) { lo = MIN(lo, p[1].doubleValue); hi = MAX(hi, p[1].doubleValue); }
    double x0 = self.points[0][0].doubleValue, x1 = self.points[n - 1][0].doubleValue;
    NSRect plot = NSInsetRect(box, 12, 14);
    NSBezierPath *line = [NSBezierPath bezierPath];
    line.lineWidth = 2;
    line.lineJoinStyle = NSLineJoinStyleRound;
    for (NSUInteger i = 0; i < n; i++) {
        NSPoint q = NSMakePoint(NSMinX(plot) + NSWidth(plot) * (self.points[i][0].doubleValue - x0) / MAX(1, x1 - x0),
                                NSMinY(plot) + NSHeight(plot) * (self.points[i][1].doubleValue - lo) / MAX(1e-6, hi - lo));
        if (i == 0) [line moveToPoint:q]; else [line lineToPoint:q];
    }
    [OVColor(OVRoleAccent) setStroke];
    [line stroke];
}
@end

#pragma mark - The page

@interface OVVoxTraining () <NSTextFieldDelegate>
@property (readwrite) NSView *view;
@property NSMutableArray<NSString *> *files;
@property NSTextField *nameField, *status, *checkText, *progressText, *facts, *note;
@property NSStackView *fileList, *checkList, *runList;
@property NSView *missing, *progressCard;
@property OVSliderRow *steps;
@property OVPopup *language, *rate;
@property OVSegmented *rank;
@property NSButton *start, *stop, *clear, *check;
@property NSProgressIndicator *bar;
@property OVVoxCurve *curve;
@property BOOL checking, runsBusy;   // runsBusy: the list of runs was drawn while a training ran
@end

@implementation OVVoxTraining

+ (void)registerJobKind {
    [OVJobs.shared registerKind:kJobKind lane:OVJobLaneCompute retryable:NO title:^NSString *(NSDictionary *r) {
        return [NSString stringWithFormat:L(@"Training: %@"), [r[@"title"] isKindOfClass:NSString.class] ? r[@"title"] : @""];
    } factory:^id<OVJobRunner>(OVJob *job) { return [OVVoxTrainRunner new]; } onSuccess:nil];
}

+ (BOOL)isTraining:(NSString *)slug { return [OVJobs.shared hasActiveJobOfKind:kJobKind name:slug]; }

+ (NSString *)slugForName:(NSString *)name {
    NSMutableString *s = [NSMutableString string];
    NSMutableCharacterSet *ok = [NSCharacterSet.alphanumericCharacterSet mutableCopy];
    [ok addCharactersInString:@"-_"];
    [name enumerateSubstringsInRange:NSMakeRange(0, name.length) options:NSStringEnumerationByComposedCharacterSequences
                          usingBlock:^(NSString *c, NSRange r, NSRange e, BOOL *halt) {
        BOOL good = [c rangeOfCharacterFromSet:ok.invertedSet].location == NSNotFound;
        if (good) [s appendString:c];
        else if (![s hasSuffix:@"_"]) [s appendString:@"_"];
        *halt = s.length >= 40;
    }];
    NSString *t = [s stringByTrimmingCharactersInSet:[NSCharacterSet characterSetWithCharactersInString:@"_"]];
    return t.length ? t : nil;
}

- (instancetype)init {
    if (!(self = [super init])) return nil;
    self.files = [NSMutableArray array];
    __weak typeof(self) w = self;
    NSTextField *intro = OVWrapLabel(L(@"Teach VoxCPM2 a voice from your own recordings: a LoRA that keeps its timbre and manner in any text."), 14, OVColor(OVRoleMuted));
    NSButton *models = OVButtonHeight(OVPrimaryButton(L(@"Open Models"), self, @selector(openModels:)), 32);
    self.missing = OVStepCard(0, @"info.circle", [NSString stringWithFormat:L(@"Training needs its engine · %@ download"), @"5 GB"], nil,
                              OVHStack(@[models, OVSpacer()], 8));

    // dataset
    OVDropZone *zone = [OVDropZone zoneWithTitle:L(@"Drop recordings here, or click to choose files")
        hint:L(@"The more clean speech of one person, the better the voice. Files are copied, the originals stay where they are.")
        types:[OVTrainingModel datasetExtensions] onFiles:^(NSArray<NSURL *> *urls) { [w addURLs:urls]; }];
    NSButton *folder = OVSmallPill(OVGhostButton(L(@"Folder"), @"folder", self, @selector(chooseFolder:)));
    NSButton *youtube = OVSmallPill(OVGhostButton(L(@"From YouTube…"), @"arrow.down.circle", self, @selector(fromYouTube:)));
    self.clear = OVSmallPill(OVGhostButton(L(@"Clear list"), @"xmark", self, @selector(clearFiles:)));
    self.nameField = OVField(@"my-voice");
    self.nameField.accessibilityLabel = L(@"Voice name");
    self.fileList = OVFillStack(@[], 4);
    NSView *data = OVStepCard(0, @"waveform.badge.plus", L(@"Dataset"), nil, OVFillStack(@[zone, OVHStack(@[folder, youtube, self.clear, OVSpacer()], 8),
        OVFieldBlock(L(@"Voice name"), L(@"Letters, numbers, - and _ only. Spaces become _."), self.nameField), self.fileList], 12));

    // check
    self.check = OVSmallPill(OVGhostButton(L(@"Check dataset"), @"checklist", self, @selector(checkFiles:)));
    self.checkText = OVWrapLabel(L(@"Looks for noise, clipping, low level and too little speech."), 13, OVColor(OVRoleMuted));
    self.checkList = OVFillStack(@[], 4);
    NSView *checkCard = OVStepCardWithAccessory(0, @"checklist", L(@"Dataset check"), self.check, OVFillStack(@[self.checkText, self.checkList], 8));

    // training
    self.steps = [OVSliderRow rowWithTitle:L(@"Steps") hint:L(@"About 600 steps for 10 minutes of speech. More steps copy the voice closer but can spoil its freedom.")
                                     value:600 min:100 max:3000 format:@"%.0f" integer:YES];
    self.steps.step = 50;
    self.language = [OVPopup popup];
    [self.language addItemWithTitle:L(@"Auto-detect")];
    self.language.lastItem.representedObject = @"";
    for (NSString *c in [[OVVox languages] sortedArrayUsingComparator:^NSComparisonResult(NSString *a, NSString *b) {
        return [[OVLocale nameForLanguage:a] localizedCompare:[OVLocale nameForLanguage:b]]; }]) {
        [self.language addItemWithTitle:[OVLocale nameForLanguage:c]];
        self.language.lastItem.representedObject = c;
    }
    self.language.accessibilityLabel = L(@"Language");
    self.rank = [OVSegmented segmentedWithItems:@[@[@"16", @""], @[@"32", @""], @[@"64", @""]]];
    self.rank.selectedIndex = 1;
    self.rank.accessibilityLabel = L(@"Detail (rank)");
    self.rate = [OVPopup popup];
    for (NSArray *r in @[@[L(@"Careful"), @"0.00005"], @[L(@"Standard"), @"0.0001"], @[L(@"Fast"), @"0.0002"]]) {
        [self.rate addItemWithTitle:[NSString stringWithFormat:@"%@ · %@", r[0], r[1]]];
        self.rate.lastItem.representedObject = r[1];
    }
    [self.rate selectItemAtIndex:1];
    self.rate.accessibilityLabel = L(@"Learning rate");
    self.start = OVPrimaryButton(L(@"Start training"), self, @selector(startTraining:));
    self.status = OVWrapLabel(@"", 13, OVColor(OVRoleMuted));
    self.status.hidden = YES;
    NSView *train = OVStepCard(0, @"slider.horizontal.3", L(@"Training"), nil, OVFillStack(@[self.steps,
        OVColumns(@[OVFieldBlock(L(@"Language"), nil, OVFillPopup(self.language)), OVFieldBlock(L(@"Learning rate"), nil, OVFillPopup(self.rate))], 16),
        OVFieldBlock(L(@"Detail (rank)"), L(@"32 suits most voices. More needs more recordings."), self.rank),
        OVWrapLabel(L(@"Needs 16 GB of memory; close other large programs. The app’s speech waits until the training ends."), 13, OVColor(OVRoleMuted)),
        OVHStack(@[self.start, OVSpacer()], 8), self.status], 14));

    // progress
    self.bar = OVProgressBar();
    self.progressText = OVLabel(@"", 13, NSFontWeightMedium, nil);
    self.stop = OVSmallPill(OVGhostButton(L(@"Stop"), @"stop.fill", self, @selector(stopTraining:)));
    self.curve = [OVVoxCurve new];
    self.curve.accessibilityLabel = L(@"Training progress");
    self.facts = OVWrapLabel(@"", 13, OVColor(OVRoleMuted));
    self.note = OVWrapLabel(@"", 13, OVColor(OVRoleWarn));
    self.note.hidden = YES;
    self.progressCard = OVStepCard(0, @"chart.xyaxis.line", L(@"Training progress"), nil, OVFillStack(@[
        OVHStack(@[self.progressText, OVSpacer(), self.stop], 8), self.note, self.bar, self.curve, self.facts,
        OVWrapLabel(L(@"Stop saves the voice as it is now; it can be continued later."), 13, OVColor(OVRoleMuted))], 10));

    self.runList = OVFillStack(@[], 8);
    NSView *result = OVStepCard(0, @"checkmark.seal", L(@"Result"), nil, self.runList);
    self.view = OVFillStack(@[intro, self.missing, data, checkCard, train, self.progressCard, result], 16);
    NSNotificationCenter *nc = NSNotificationCenter.defaultCenter;
    [nc addObserver:self selector:@selector(jobChanged:) name:OVJobsDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(modelsChanged:) name:OVModelsDidChangeNotification object:nil];
    [self refresh];
    return self;
}

- (void)dealloc { [NSNotificationCenter.defaultCenter removeObserver:self]; }

- (OVJob *)running {
    for (OVJob *j in OVJobs.shared.all) if (j.active && [j.kind isEqualToString:kJobKind]) return j;
    return nil;
}

- (void)refresh {
    self.missing.hidden = OVModels.shared.voxModel != nil;
    [self refreshFiles];
    [self refreshRuns];
    [self refreshProgress];
}

- (void)modelsChanged:(NSNotification *)n {
    self.missing.hidden = OVModels.shared.voxModel != nil;
    [self refreshRuns];
}

- (void)jobChanged:(NSNotification *)n {
    OVJob *j = n.object;
    if (j && ![j.kind isEqualToString:kJobKind]) return;
    [self refreshProgress];
    if (([self running] != nil) != self.runsBusy) [self refreshRuns];   // Continue and Delete are for a quiet moment only
}

#pragma mark Files

- (void)addURLs:(NSArray<NSURL *> *)urls {
    for (NSURL *u in urls) {
        NSNumber *dir = nil;
        [u getResourceValue:&dir forKey:NSURLIsDirectoryKey error:nil];
        NSArray<NSURL *> *found = dir.boolValue ? [OVTrainingModel audioFilesInFolder:u limit:2000]
            : [[OVTrainingModel datasetExtensions] containsObject:u.pathExtension.lowercaseString] ? @[u] : @[];
        for (NSURL *f in found) if (f.path && ![self.files containsObject:f.path] && self.files.count < 2000) [self.files addObject:f.path];
    }
    [self filesChanged];
}

- (void)filesChanged {
    [self clearCheck];
    [self refreshFiles];
}

- (void)clearCheck {
    for (NSView *v in self.checkList.arrangedSubviews.copy) [v removeFromSuperview];
    self.checkText.stringValue = L(@"Looks for noise, clipping, low level and too little speech.");
    self.checkText.textColor = OVColor(OVRoleMuted);
}

- (void)refreshFiles {
    for (NSView *v in self.fileList.arrangedSubviews.copy) [v removeFromSuperview];
    NSUInteger shown = MIN(self.files.count, (NSUInteger)8);
    for (NSUInteger i = 0; i < shown; i++) {
        NSString *title = self.files[i].lastPathComponent;
        NSTextField *name = OVLabel(title, 13, NSFontWeightRegular, nil);
        name.lineBreakMode = NSLineBreakByTruncatingMiddle;
        [name setContentCompressionResistancePriority:NSLayoutPriorityDefaultLow forOrientation:NSLayoutConstraintOrientationHorizontal];
        NSButton *rm = OVIconButton(@"xmark", [NSString stringWithFormat:L(@"Remove %@"), title], self, @selector(removeFile:));
        rm.identifier = self.files[i];
        NSStackView *row = OVHStack(@[name, OVSpacer(), rm], 10);
        [self.fileList addArrangedSubview:row];
        OVFillWidth(@[row], self.fileList);
    }
    NSString *note = !self.files.count ? L(@"No recordings yet.")
        : self.files.count > shown ? [NSString stringWithFormat:L(@"and %ld more files"), (long)(self.files.count - shown)] : nil;
    if (note) [self.fileList addArrangedSubview:OVLabel(note, 13, NSFontWeightRegular, OVColor(OVRoleMuted))];
    self.clear.hidden = !self.files.count;
}

- (void)removeFile:(NSButton *)b { [self.files removeObject:b.identifier ?: @""]; [self filesChanged]; }
- (void)clearFiles:(id)s { [self.files removeAllObjects]; [self filesChanged]; }

- (void)chooseFolder:(id)s {
    NSOpenPanel *p = [NSOpenPanel openPanel];
    p.canChooseDirectories = YES;
    p.canChooseFiles = NO;
    if ([p runModal] == NSModalResponseOK && p.URL) [self addURLs:@[p.URL]];
}

- (void)fromYouTube:(id)s {
    __weak typeof(self) w = self;
    NSString *dir = [[OVPaths outputs] stringByAppendingPathComponent:@"YouTube"];
    [OVYouTubeSheet presentOnWindow:self.view.window destinationDirectory:dir completion:^(NSURL *file) { if (file) [w addURLs:@[file]]; }];
}

#pragma mark Check

- (void)checkFiles:(id)s {
    if (!self.files.count) { [self say:L(@"Add recordings first.") bad:YES]; return; }
    if (self.checking) return;
    self.checking = YES;
    self.check.enabled = NO;
    [self clearCheck];
    self.checkText.stringValue = L(@"Checking the recordings…");
    NSArray *asked = [self.files copy];
    __weak typeof(self) w = self;
    [OVWorker.shared request:@{@"cmd": @"check_dataset", @"audios": asked} status:nil progress:nil done:^(NSDictionary *data, NSString *error) {
        typeof(self) me = w;
        if (!me) return;
        me.checking = NO;
        me.check.enabled = YES;
        if (![asked isEqualToArray:me.files]) { [me clearCheck]; return; }   // the list changed meanwhile
        if (error) { me.checkText.stringValue = error; me.checkText.textColor = OVColor(OVRoleErr); return; }
        [me showCheck:data];
    }];
}

- (void)showCheck:(NSDictionary *)data {
    double speech = [data[@"speech"] doubleValue];
    NSArray<NSDictionary *> *files = [data[@"files"] isKindOfClass:NSArray.class] ? data[@"files"] : @[];
    NSString *grade = speech >= 600 ? L(@"Good dataset") : speech >= 120 ? L(@"Usable, with notes") : L(@"Weak dataset");
    NSMutableString *text = [NSMutableString stringWithFormat:@"%@ — ", grade];
    [text appendFormat:L(@"%ld files · %@ of speech"), (long)files.count, [OVTrainingModel clockLabel:speech]];
    if (speech < 600) [text appendFormat:@"\n%@", L(@"10–30 minutes of clean speech give the best voice; a minute is the least.")];
    NSDictionary *names = @{@"clipping": L(@"clipped"), @"noisy": L(@"noisy"), @"quiet": L(@"quiet")};
    NSUInteger bad = 0;
    for (NSDictionary *f in files) {
        NSArray *issues = f[@"issues"];
        if (!issues.count || bad++ >= 12) continue;
        NSMutableArray *views = [NSMutableArray arrayWithObject:OVLabel(f[@"name"] ?: @"", 13, NSFontWeightRegular, nil)];
        [views addObject:OVSpacer()];
        for (NSString *i in issues) [views addObject:OVCompactBadge(names[i] ?: i, OVRoleWarn)];
        NSStackView *row = OVHStack(views, 8);
        [self.checkList addArrangedSubview:row];
        OVFillWidth(@[row], self.checkList);
    }
    if (!bad) [text appendFormat:@"\n%@", L(@"Nothing to fix. The recordings are ready for training.")];
    self.checkText.stringValue = text;
    self.checkText.textColor = OVColor(speech >= 600 ? OVRoleOK : speech >= 120 ? OVRoleWarn : OVRoleErr);
    if ([data[@"suggested"] integerValue] > 0) self.steps.value = [data[@"suggested"] doubleValue];
}

#pragma mark Training

- (void)say:(NSString *)text bad:(BOOL)bad {
    self.status.stringValue = text;
    self.status.hidden = !text.length;
    self.status.textColor = OVColor(bad ? OVRoleErr : OVRoleMuted);
}

- (void)startTraining:(id)s {
    NSString *title = [self.nameField.stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if (!title.length) { [self say:L(@"Name the voice first.") bad:YES]; return; }
    NSString *slug = [OVVoxTraining slugForName:title];
    if (!slug) { [self say:L(@"Use letters or numbers in the name.") bad:YES]; return; }
    if (!self.files.count) { [self say:L(@"Add recordings first.") bad:YES]; return; }
    // a run that failed before its first save, or whose saved steps were all deleted, has nothing to continue: its name is free
    if (ReadInfo(RunFolder(slug)) && LastSavedStep(RunFolder(slug))) {
        [self say:[NSString stringWithFormat:L(@"%@ already has training progress. Continue it from the list below, or pick another name."), slug] bad:YES];
        return;
    }
    [self submit:slug title:title resume:NO];
}

- (void)submit:(NSString *)slug title:(NSString *)title resume:(BOOL)resume {
    if ([self running]) return;   // a second click would train the same voice twice
    OVModel *model = OVModels.shared.voxModel, *asr = OVModels.shared.asrModel;
    if (!model || (!resume && !asr)) { [self say:L(@"Training needs VoxCPM2 and Whisper: download them on the Models page.") bad:YES]; return; }
    if (!OVConfirmProRun(self.view.window)) return;
    NSDictionary *req = @{@"name": slug, @"title": title, @"audios": resume ? @[] : [self.files copy], @"model": model.localPath,
                          @"asr_path": asr.localPath ?: @"", @"language": self.language.selectedItem.representedObject ?: @"",
                          @"steps": @((NSInteger)self.steps.value), @"rank": @[@16, @32, @64][(NSUInteger)MAX(0, MIN(2, self.rank.selectedIndex))],
                          @"lr": @([self.rate.selectedItem.representedObject doubleValue]), @"resume": @(resume)};
    NSString *error = nil;
    __weak typeof(self) w = self;
    OVJob *job = [OVJobs.shared submitKind:kJobKind request:req origin:@"app" onFinish:^(OVJob *j) { [w finished:j title:title]; } error:&error];
    [self say:job ? @"" : error ?: L(@"The task could not be started.") bad:!job];
    [self refreshProgress];
    [self refreshRuns];
}

- (void)finished:(OVJob *)j title:(NSString *)title {
    [Notes() removeObjectForKey:j.identifier];
    if (j.state == OVJobSucceeded) {
        [self say:[NSString stringWithFormat:@"%@. %@", [NSString stringWithFormat:L(@"%@ is ready"), title], L(@"It is switched on for VoxCPM2 on the Speech page.")] bad:NO];
        [self.files removeAllObjects];
        [self filesChanged];
    } else {
        [self say:j.state == OVJobStopped ? L(@"Stopped") : j.error ?: L(@"The task failed.") bad:j.state != OVJobStopped];
    }
    [self refresh];
}

- (void)stopTraining:(id)s { OVJob *j = [self running]; if (j) [OVJobs.shared stop:j]; }

- (void)refreshProgress {
    OVJob *j = [self running];
    self.progressCard.hidden = !j;
    self.start.enabled = !j;
    if (!j) return;
    NSDictionary *n = Notes()[j.identifier], *t = n[@"last"], *d = n[@"dataset"];
    self.progressText.stringValue = j.status.length ? j.status : L(@"Starting…");
    if (j.progress >= 0) self.bar.doubleValue = j.progress;
    self.curve.points = n[@"curve"] ?: @[];
    self.note.stringValue = n[@"note"] ?: @"";
    self.note.hidden = !n[@"note"];
    NSMutableArray *facts = [NSMutableArray array];
    if (d) [facts addObject:[NSString stringWithFormat:L(@"%ld phrases · %@"), (long)[d[@"phrases"] integerValue], [OVTrainingModel clockLabel:[d[@"seconds"] doubleValue]]]];
    if (t) [facts addObject:[NSString stringWithFormat:L(@"step %ld of %ld · loss %.3f · %@ left · memory %.1f GB"), (long)[t[@"step"] integerValue], (long)[t[@"total"] integerValue],
                             [t[@"loss"] doubleValue], [OVTrainingModel clockLabel:[t[@"seconds_left"] doubleValue]], [t[@"peak_gb"] doubleValue]]];
    self.facts.stringValue = [facts componentsJoinedByString:@"   "];
}

#pragma mark Runs

- (void)refreshRuns {
    for (NSView *v in self.runList.arrangedSubviews.copy) [v removeFromSuperview];
    NSFileManager *fm = NSFileManager.defaultManager;
    NSString *used = OVModels.shared.voxLoRA.repo;
    BOOL busy = [self running] != nil;
    self.runsBusy = busy;
    NSMutableArray<NSDictionary *> *runs = [NSMutableArray array];
    for (NSString *slug in [fm contentsOfDirectoryAtPath:[OVPaths voxTraining] error:nil]) {
        NSMutableDictionary *info = ReadInfo(RunFolder(slug));
        if (!info) continue;
        info[@"slug"] = slug;
        [runs addObject:info];
    }
    [runs sortUsingComparator:^NSComparisonResult(NSDictionary *a, NSDictionary *b) { return [@([b[@"created"] doubleValue]) compare:@([a[@"created"] doubleValue])]; }];
    for (NSDictionary *info in runs) {
        NSString *slug = info[@"slug"], *folder = RunFolder(slug), *title = [info[@"title"] isKindOfClass:NSString.class] ? info[@"title"] : slug;
        OVModel *newest = nil;   // the store lists the newest step of a run first
        for (OVModel *m in [OVModels.shared modelsOfKind:OVModelVoxLoRA])
            if ([m.repo hasPrefix:[folder stringByAppendingString:@"/"]]) { newest = m; break; }
        BOOL on = newest && [used isEqualToString:newest.repo];
        NSMutableArray *head = [NSMutableArray arrayWithObject:OVLabel(title, 14, NSFontWeightSemibold, nil)];
        if (on) [head addObject:OVCompactBadge(L(@"in use"), OVRoleOK)];
        if (!newest) [head addObject:OVCompactBadge(L(@"Unfinished"), OVRoleWarn)];
        NSMutableArray *facts = [NSMutableArray array];
        NSInteger step = LastSavedStep(folder);   // not info.json: that keeps the number of a step deleted since
        if (step > 0) [facts addObject:[NSString stringWithFormat:L(@"%ld steps"), (long)step]];
        if ([info[@"phrases"] integerValue] > 0) [facts addObject:[NSString stringWithFormat:L(@"%ld phrases · %@"), (long)[info[@"phrases"] integerValue],
                                                                   [OVTrainingModel clockLabel:[info[@"seconds"] doubleValue]]]];
        NSMutableArray *lines = [NSMutableArray arrayWithObjects:OVHStack(head, 8), OVLabel([facts componentsJoinedByString:@" · "], 13, NSFontWeightRegular, OVColor(OVRoleMuted)), nil];
        BOOL saved = step > 0;
        if (!saved && !busy && [fm fileExistsAtPath:[folder stringByAppendingPathComponent:@"optimizer.safetensors"]])
            [lines addObject:OVWrapLabel(L(@"No saved steps are left. Start again with the same name."), 13, OVColor(OVRoleWarn))];
        NSStackView *texts = OVVStack(lines, 2);
        NSMutableArray *views = [NSMutableArray arrayWithObjects:texts, OVSpacer(), nil];
        void (^add)(NSButton *) = ^(NSButton *b) { b.identifier = slug; [views addObject:b]; };
        if (newest) add(OVSmallPill(OVGhostButton(on ? L(@"Switch off") : L(@"Use"), nil, self, @selector(useRun:))));
        if (newest) add(OVSmallPill(OVGhostButton(L(@"Speak"), @"arrow.right", self, @selector(speakRun:))));
        if (!busy && saved)
            add(OVSmallPill(OVGhostButton(L(@"Continue training"), @"plus.circle", self, @selector(continueRun:))));
        add(OVIconButton(@"folder", L(@"Show in Finder"), self, @selector(revealRun:)));
        if (!busy) add(OVIconButton(@"trash", L(@"Delete"), self, @selector(deleteRun:)));
        NSStackView *row = OVHStack(views, 8);
        [self.runList addArrangedSubview:row];
        OVFillWidth(@[row], self.runList);
    }
    if (!runs.count) [self.runList addArrangedSubview:OVLabel(L(@"Trained voices and unfinished runs appear here."), 13, NSFontWeightRegular, OVColor(OVRoleMuted))];
}

- (OVModel *)newestOf:(NSButton *)b {
    NSString *prefix = [RunFolder(b.identifier ?: @"") stringByAppendingString:@"/"];
    for (OVModel *m in [OVModels.shared modelsOfKind:OVModelVoxLoRA]) if ([m.repo hasPrefix:prefix]) return m;
    return nil;
}

- (void)useRun:(NSButton *)b {
    OVModel *m = [self newestOf:b];
    if (!m) return;
    if (OVModels.shared.voxLoRA == m) [OVModels.shared clearLoRAOfKind:OVModelVoxLoRA];
    else [OVModels.shared selectLoRA:m];
}

- (void)speakRun:(NSButton *)b {
    OVModel *m = [self newestOf:b];
    if (!m) return;
    [OVModels.shared selectLoRA:m];
    [NSUserDefaults.standardUserDefaults setObject:@"voxcpm2" forKey:@"speechEngine"];
    OVNavigate(@"synth");
}

- (void)continueRun:(NSButton *)b {
    NSString *slug = b.identifier ?: @"";
    NSDictionary *info = ReadInfo(RunFolder(slug));
    if (info) [self submit:slug title:[info[@"title"] isKindOfClass:NSString.class] ? info[@"title"] : slug resume:YES];
}

- (void)revealRun:(NSButton *)b {
    [NSWorkspace.sharedWorkspace activateFileViewerSelectingURLs:@[[NSURL fileURLWithPath:RunFolder(b.identifier ?: @"")]]];
}

- (void)deleteRun:(NSButton *)b {
    NSString *slug = b.identifier;
    if (!slug.length || [self running]) return;
    NSAlert *a = [NSAlert new];
    a.messageText = [NSString stringWithFormat:L(@"Delete “%@”?"), slug];
    a.informativeText = L(@"The files will be moved to the Trash.");
    [a addButtonWithTitle:L(@"Delete")];
    [a addButtonWithTitle:L(@"Cancel")];
    a.buttons.firstObject.hasDestructiveAction = YES;
    if ([a runModal] != NSAlertFirstButtonReturn || [OVVoxTraining isTraining:slug]) return;   // it may have started while the question stood
    if ([OVModels.shared.voxLoRA.repo hasPrefix:[RunFolder(slug) stringByAppendingString:@"/"]]) [OVModels.shared clearLoRAOfKind:OVModelVoxLoRA];
    [NSFileManager.defaultManager trashItemAtURL:[NSURL fileURLWithPath:RunFolder(slug)] resultingItemURL:nil error:nil];
    [OVModels.shared rescan];
    [self refreshRuns];
}

- (void)openModels:(id)s { OVNavigate(@"models"); }
@end
