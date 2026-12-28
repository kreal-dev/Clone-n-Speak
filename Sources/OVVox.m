#import "OVVox.h"
#import "OVDesign.h"
#import "OVModels.h"
#import "OVLocale.h"
#import "OVWorker.h"
#import "OVPaths.h"
#import <AVFAudio/AVFAudio.h>

@implementation OVVox

+ (BOOL)selected { return [[NSUserDefaults.standardUserDefaults stringForKey:@"speechEngine"] isEqualToString:@"voxcpm2"]; }

+ (NSArray<NSString *> *)languages {   // the same list as LANGUAGES in cns_vox.py
    static NSArray *all;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        all = [@"ar my zh da nl en fi fr de el he hi id it ja km ko lo ms no pl pt ru es sw sv tl th tr vi" componentsSeparatedByString:@" "];
    });
    return all;
}

+ (NSDictionary *)modelSpec {
    OVModel *m = OVModels.shared.voxModel, *lora = OVModels.shared.voxLoRA;
    if (!m.localPath) return nil;
    NSMutableDictionary *spec = [@{@"path": m.localPath} mutableCopy];
    if (lora.localPath) spec[@"lora"] = lora.localPath;
    return spec;
}

+ (NSString *)designedFolder { return [[OVPaths support] stringByAppendingPathComponent:@"designed"]; }

+ (NSArray<NSDictionary *> *)designedCards {   // the same rule as cards() in cns_vox.py
    NSString *folder = [self designedFolder];
    NSMutableArray<NSDictionary *> *all = [NSMutableArray array];
    for (NSString *name in [NSFileManager.defaultManager contentsOfDirectoryAtPath:folder error:nil]) {
        NSString *stem = name.stringByDeletingPathExtension;
        if (![name.pathExtension isEqualToString:@"json"] || [stem rangeOfString:@"^d[0-9]{1,24}$" options:NSRegularExpressionSearch].location == NSNotFound) continue;
        NSData *data = [NSData dataWithContentsOfFile:[folder stringByAppendingPathComponent:name]];
        NSDictionary *meta = data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
        NSString *audio = [folder stringByAppendingPathComponent:[stem stringByAppendingPathExtension:@"wav"]];
        if (![meta isKindOfClass:NSDictionary.class] || ![NSFileManager.defaultManager fileExistsAtPath:audio]) continue;
        NSMutableDictionary *card = [meta mutableCopy];
        card[@"id"] = stem;
        card[@"audio"] = audio;
        [all addObject:card];
    }
    [all sortUsingComparator:^NSComparisonResult(NSDictionary *a, NSDictionary *b) { return [a[@"id"] compare:b[@"id"] options:NSNumericSearch]; }];
    return all;
}

+ (NSString *)designDescription {
    NSString *s = [NSUserDefaults.standardUserDefaults stringForKey:@"voxDesign"] ?: @"";
    NSMutableArray *words = [NSMutableArray array];
    for (NSString *w in [s componentsSeparatedByCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]) if (w.length) [words addObject:w];
    return [words componentsJoinedByString:@" "];
}

+ (NSDictionary *)chosenCard {
    NSString *chosen = [NSUserDefaults.standardUserDefaults stringForKey:@"designedId"], *now = [self designDescription];
    NSDictionary *same = nil;
    for (NSDictionary *c in [self designedCards]) {
        if ([c[@"id"] isEqual:chosen]) return c;
        if ([c[@"description"] isEqual:now]) same = c;
    }
    return same;
}

+ (void)chooseCard:(NSString *)identifier { [NSUserDefaults.standardUserDefaults setObject:identifier forKey:@"designedId"]; }

+ (NSDictionary *)design {
    return @{@"dir": [self designedFolder], @"description": [self designDescription], @"id": [self chosenCard][@"id"] ?: @""};
}

+ (BOOL)canUse:(OVVoice *)voice {
    return voice && [NSFileManager.defaultManager fileExistsAtPath:voice.referencePath];
}

+ (void)fillRequest:(NSMutableDictionary *)req voice:(OVVoice *)voice mood:(NSString *)mood live:(BOOL)live {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    req[@"engine"] = @"voxcpm2";
    req[@"model"] = [self modelSpec] ?: @{};
    NSString *language = [req[@"language"] isEqual:@"auto"] ? nil : req[@"language"];
    NSDictionary *own = [voice workerSpecForMood:mood language:language];
    if (voice) req[@"voice"] = own ?: [voice workerSpecForLanguage:language];   // the language tells whether to remove the accent
    else [req removeObjectForKey:@"voice"];
    if (!voice) req[@"design"] = [self design];
    NSMutableDictionary *vox = [@{@"mode": [d stringForKey:@"voxMode"] ?: @"clone",
                                  @"instruction": [d stringForKey:voice ? @"voxInstruction" : @"voxDesign"] ?: @"",
                                  @"cfg": @([d doubleForKey:@"voxCfg"]), @"steps": @([d integerForKey:@"voxSteps"]),
                                  @"retry": @([d boolForKey:@"voxRetry"]), @"live": @(live && [d boolForKey:@"voxLive"])} mutableCopy];
    BOOL preset = NO;
    for (NSDictionary *m in [OVSettings moods]) if ([m[@"id"] isEqualToString:mood ?: @""] && ![mood isEqualToString:@"neutral"]) preset = YES;
    if (preset) {   // said to the model in words; bending the melody on top would double it
        NSMutableDictionary *params = [req[@"params"] ?: @{} mutableCopy], *style = [params[@"style"] ?: @{} mutableCopy];
        [style addEntriesFromDictionary:@{@"intonation": @0, @"energy": @0, @"pitch": @0, @"tone": @0, @"pauses": @1}];
        params[@"style"] = style;
        req[@"params"] = params;
        if (!own) vox[@"mood"] = mood;
    }
    if ([mood isEqualToString:@"words"] && [d stringForKey:@"moodWords"].length) vox[@"words"] = [d stringForKey:@"moodWords"];
    req[@"vox"] = vox;
}
@end

#pragma mark - Panel

/// A one-line or a taller text field on a defaults key, with ready answers under it.
@interface OVVoxWords : NSObject <NSTextFieldDelegate>
@property NSTextField *field;
@property NSView *view;
@property (copy) NSString *key;
@property (copy) NSArray<NSString *> *examples;
@property (copy) void (^onChange)(void);
@end

@implementation OVVoxWords
- (instancetype)initWithKey:(NSString *)key title:(NSString *)title placeholder:(NSString *)placeholder hint:(NSString *)hint
                   examples:(NSArray<NSString *> *)examples {
    if ((self = [super init])) {
        _key = [key copy];
        _examples = [examples copy];
        _field = OVField(placeholder);
        _field.stringValue = [NSUserDefaults.standardUserDefaults stringForKey:key] ?: @"";
        _field.accessibilityLabel = title;
        _field.delegate = self;
        NSMutableArray *chips = [NSMutableArray array];
        for (NSUInteger i = 0; i < examples.count; i++) {
            NSButton *b = OVButtonHeight(OVGhostButton(L(examples[i]), nil, self, @selector(pick:)), 26);
            b.tag = (NSInteger)i;
            b.font = [NSFont systemFontOfSize:12];
            [chips addObject:b];
        }
        OVFlowRow *row = [OVFlowRow new];
        [row setItems:chips];
        _view = OVFillStack(@[_field, row, OVWrapLabel(hint, 13, OVColor(OVRoleMuted))], 8);
    }
    return self;
}
- (void)store {
    NSString *s = self.field.stringValue;
    if (s.length > 500) s = [s substringToIndex:500];
    [NSUserDefaults.standardUserDefaults setObject:s forKey:self.key];
    if (self.onChange) self.onChange();
}
- (void)controlTextDidChange:(NSNotification *)n { [self store]; }
/// The model reads English and Chinese, so the English words go into the field whatever the button says.
- (void)pick:(NSButton *)b {
    if (b.tag < 0 || (NSUInteger)b.tag >= self.examples.count) return;
    self.field.stringValue = self.examples[(NSUInteger)b.tag];
    [self store];
}
@end

/// One designed voice: listen, choose.
static NSView *DesignedCard(NSDictionary *card, NSUInteger number, BOOL chosen, BOOL old, id target) {
    NSButton *play = OVButtonHeight(OVGhostButton(@"", @"play.fill", target, @selector(playCard:)), 28);
    play.identifier = card[@"id"];
    play.accessibilityLabel = [NSString stringWithFormat:L(@"Play voice %lu"), (unsigned long)number];
    play.toolTip = L(@"Listen to this voice");
    NSString *name = [NSString stringWithFormat:L(@"Voice %lu"), (unsigned long)number];
    NSString *who = [card[@"gender"] isEqual:@"man"] ? L(@"Man") : [card[@"gender"] isEqual:@"woman"] ? L(@"Woman") : nil;
    NSTextField *title = OVLabel(name, 14, NSFontWeightSemibold, nil);
    NSMutableArray<NSView *> *rows = [NSMutableArray arrayWithObject:OVHStack(@[play, title, OVSpacer()], 8)];
    if (who) [rows addObject:OVLabel(who, 12, NSFontWeightRegular, OVColor(OVRoleMuted))];
    if (chosen) {
        NSTextField *will = OVWrapLabel(L(@"This voice will speak"), 12, OVColor(OVRoleAccent));
        will.font = [NSFont systemFontOfSize:12 weight:NSFontWeightSemibold];
        [rows addObject:will];
    } else {
        NSButton *pick = OVButtonHeight(OVGhostButton(L(@"Choose"), nil, target, @selector(chooseCard:)), 24);
        pick.identifier = card[@"id"];
        pick.font = [NSFont systemFontOfSize:12];
        [rows addObject:OVHStack(@[pick, OVSpacer()], 0)];
    }
    if (old) {
        NSTextField *was = OVLabel(card[@"description"] ?: @"", 11, NSFontWeightRegular, OVColor(OVRoleMuted));
        was.maximumNumberOfLines = 1;
        was.lineBreakMode = NSLineBreakByTruncatingTail;
        [was setContentCompressionResistancePriority:1 forOrientation:NSLayoutConstraintOrientationHorizontal];
        was.toolTip = card[@"description"];
        [rows addObject:was];
    }
    OVBoxView *box = [OVBoxView boxWithFill:OVColor(OVRoleSurface) border:OVColor(chosen ? OVRoleAccent : OVRoleBorder) radius:10];
    NSView *content = OVFillStack(rows, 6);
    [box addSubview:content];
    OVPin(content, box, NSEdgeInsetsMake(10, 10, 10, 10));
    [box.widthAnchor constraintEqualToConstant:176].active = YES;
    return box;
}

@interface OVVoxPanel ()
@property (readwrite) NSView *view;
@property OVSegmented *mode;
@property OVVoxWords *how, *who;
@property NSView *cloneBox, *exactHint;
@property OVSliderRow *closeness;
@property OVSwitch *live;
@property BOOL hasVoice;
@property OVFlowRow *cards;
@property NSButton *create, *save;
@property NSTextField *changedHint;
@property NSView *liveRow;
@end

@implementation OVVoxPanel

- (instancetype)init {
    if (!(self = [super init])) return nil;
    __weak typeof(self) w = self;
    void (^changed)(void) = ^{ typeof(self) me = w; if (me.onChange) me.onChange(); };
    self.how = [[OVVoxWords alloc] initWithKey:@"voxInstruction" title:L(@"How to say it") placeholder:L(@"For example: whispering, slowly, a little sad")
        hint:L(@"In English or Chinese, in your own words: the mood, the pace, the manner. The timbre stays yours.")
        examples:@[@"Whispering, very quietly", @"Slowly, with long pauses", @"Fast and excited", @"Laughing", @"Tired and sleepy", @"Angry, raised voice",
                   @"Like a news anchor", @"Like a fairy tale for children"]];
    self.who = [[OVVoxWords alloc] initWithKey:@"voxDesign" title:L(@"Describe the voice")
        placeholder:L(@"For example: an elderly man, deep hoarse voice, speaks slowly and ironically")
        hint:L(@"In English or Chinese: gender, age, timbre, mood, pace. Create voices, listen to them and choose one: it will say any text.")
        examples:@[@"A young woman, soft and gentle voice", @"An elderly man, deep hoarse voice, slow", @"A cheerful girl, bright high voice",
                   @"A confident male announcer, low velvety voice", @"A tired detective, dry ironic tone"]];
    self.how.onChange = changed;
    self.who.onChange = ^{ [w reloadCards]; changed(); };
    self.mode = [OVSegmented segmentedWithItems:@[@[L(@"In my words"), @"text.bubble"], @[L(@"Exact copy"), @"doc.on.doc"]]];
    self.mode.target = self;
    self.mode.action = @selector(modePicked:);
    self.mode.accessibilityLabel = L(@"How to say it");
    self.exactHint = OVWrapLabel(L(@"The model goes on from your sample as if the same person kept talking: the closest copy of the voice, its breath and manner. The mood is that of the sample."), 13, OVColor(OVRoleMuted));
    NSStackView *modeRow = OVHStack(@[self.mode, OVSpacer()], 8);
    self.cloneBox = OVFillStack(@[OVLabel(L(@"How to say it"), 14, NSFontWeightSemibold, nil), modeRow, self.how.view, self.exactHint], 8);
    self.create = OVButtonHeight(OVGhostButton(L(@"Create voices"), @"person.wave.2", self, @selector(createVoices:)), 32);
    self.save = OVButtonHeight(OVGhostButton(L(@"Save as voice…"), @"person.crop.circle.badge.plus", self, @selector(saveCard:)), 32);
    self.save.toolTip = L(@"The chosen voice goes to your list: it gets a name, moods and every language.");
    self.cards = [OVFlowRow new];
    self.changedHint = OVWrapLabel(L(@"The description has changed: create new voices"), 13, OVColor(OVRoleAccent));
    NSStackView *createRow = OVHStack(@[self.create, self.save, OVSpacer()], 8);
    NSView *designBox = OVFillStack(@[OVLabel(L(@"Describe the voice"), 14, NSFontWeightSemibold, nil), self.who.view, createRow, self.changedHint, self.cards], 8);
    [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(workerEvent:) name:OVWorkerEventNotification object:nil];
    self.who.view = designBox;

    self.closeness = [OVSliderRow rowWithTitle:L(@"Closeness") hint:nil key:@"voxCfg" min:1 max:4 format:@"%.1f" integer:NO];
    self.closeness.compact = YES;
    self.closeness.step = 0.1;
    self.closeness.toolTip = L(@"Higher keeps closer to the description and the sample, lower gives freer, more varied speech. 2 is standard.");
    [self.closeness refresh];
    self.live = [OVSwitch new];
    self.live.target = self;
    self.live.action = @selector(liveToggled:);
    self.live.accessibilityLabel = L(@"Play while it is still speaking");
    NSStackView *liveRow = OVHStack(@[self.live, OVLabel(L(@"Play while it is still speaking"), 14, NSFontWeightRegular, nil), OVSpacer()], 10);
    self.liveRow = liveRow;
    liveRow.toolTip = L(@"Playing starts as soon as there is enough sound not to stutter. The style sliders and effects are heard in the finished recording.");
    self.view = OVFillStack(@[self.cloneBox, designBox, self.closeness, liveRow], 16);
    [self refreshForVoice:nil];
    return self;
}

- (void)refreshForVoice:(OVVoice *)voice {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    BOOL exact = [[d stringForKey:@"voxMode"] isEqualToString:@"ultimate"];
    self.hasVoice = voice != nil;
    self.mode.selectedIndex = exact ? 1 : 0;
    self.cloneBox.hidden = !self.hasVoice;
    self.who.view.hidden = self.hasVoice;
    self.closeness.hidden = self.liveRow.hidden = NO;
    [self reloadCards];
    self.how.view.hidden = exact;
    self.exactHint.hidden = !exact;
    self.live.on = [d boolForKey:@"voxLive"];
    [self.closeness refresh];
}

- (void)refreshDescribedOnly {
    self.hasVoice = NO;
    self.cloneBox.hidden = self.closeness.hidden = self.liveRow.hidden = YES;
    self.who.view.hidden = NO;
    [self reloadCards];
}

- (void)setBusy:(BOOL)busy {
    _busy = busy;
    self.create.enabled = !busy;
}

- (void)reloadCards {
    NSArray<NSDictionary *> *all = [OVVox designedCards];
    NSString *now = [OVVox designDescription], *chosen = [OVVox chosenCard][@"id"];
    NSMutableArray<NSView *> *views = [NSMutableArray array];
    BOOL current = NO;
    for (NSUInteger i = 0; i < all.count; i++) {
        BOOL old = ![all[i][@"description"] isEqual:now];
        current |= !old;
        [views addObject:DesignedCard(all[i], i + 1, [all[i][@"id"] isEqual:chosen], old, self)];
    }
    [self.cards setItems:views];
    self.cards.hidden = !views.count;
    self.changedHint.hidden = !views.count || current || !now.length;
    self.create.title = current ? L(@"More voices") : L(@"Create voices");
    self.create.enabled = !self.busy;
    self.save.hidden = !chosen;
}

/// A new card is ready: it takes over only when nothing of this description is chosen.
- (void)workerEvent:(NSNotification *)n {
    if (![n.userInfo[@"event"] isEqual:@"design"]) return;
    NSString *now = [OVVox designDescription], *chosen = [NSUserDefaults.standardUserDefaults stringForKey:@"designedId"];
    NSDictionary *fresh = nil, *held = nil;
    for (NSDictionary *c in [OVVox designedCards]) {
        if ([c[@"id"] isEqual:n.userInfo[@"card"]]) fresh = c;
        if ([c[@"id"] isEqual:chosen]) held = c;
    }
    // only a voice of the words in the field: one the API asked for leaves the page's choice alone
    if ([fresh[@"description"] isEqual:now] && ![held[@"description"] isEqual:now]) [OVVox chooseCard:fresh[@"id"]];
    [self reloadCards];
}

- (void)createVoices:(id)s { if (self.onCreate) self.onCreate(); }

- (void)playCard:(NSButton *)b {
    for (NSDictionary *c in [OVVox designedCards]) if ([c[@"id"] isEqual:b.identifier] && self.onPlay) self.onPlay(c[@"audio"]);
}

- (void)chooseCard:(NSButton *)b {
    [OVVox chooseCard:b.identifier];
    [self reloadCards];
}

- (void)saveCard:(id)s {
    NSDictionary *c = [OVVox chosenCard];
    if (c && self.onSave) self.onSave(c);
}

- (BOOL)hidesMoodForVoice:(OVVoice *)voice {
    return voice && !voice.moods.count && [[NSUserDefaults.standardUserDefaults stringForKey:@"voxMode"] isEqualToString:@"ultimate"];
}

- (void)modePicked:(OVSegmented *)s {
    [NSUserDefaults.standardUserDefaults setObject:s.selectedIndex == 1 ? @"ultimate" : @"clone" forKey:@"voxMode"];
    if (self.onChange) self.onChange();
}

- (void)liveToggled:(OVSwitch *)s { [NSUserDefaults.standardUserDefaults setBool:s.on forKey:@"voxLive"]; }
@end

#pragma mark - Live playback

@implementation OVLivePlayer {
    AVAudioEngine *_engine;
    AVAudioPlayerNode *_node;
    NSMutableArray<AVAudioPCMBuffer *> *_waiting;
    double _got, _expected, _rate;
    CFAbsoluteTime _begun, _ends;   // when the scheduled sound runs out
    BOOL _open, _heard;
}

+ (instancetype)shared {
    static OVLivePlayer *s;
    static dispatch_once_t once;
    dispatch_once(&once, ^{ s = [OVLivePlayer new]; });
    return s;
}

- (instancetype)init {
    if ((self = [super init])) {
        _waiting = [NSMutableArray array];
        [NSNotificationCenter.defaultCenter addObserver:self selector:@selector(event:) name:OVWorkerEventNotification object:nil];
    }
    return self;
}

+ (double)reserveForGot:(double)got spent:(double)spent expected:(double)expected {
    double left = MAX(0, expected - got), rate = got / MAX(0.05, spent);
    return 0.4 + (rate > 0 ? MAX(0, left / rate - left) * 1.15 : left);
}

- (BOOL)playing { return _heard && CFAbsoluteTimeGetCurrent() < _ends; }

- (void)beginExpecting:(double)seconds {
    [self stop];
    _open = YES;
    _expected = seconds;
}

- (void)event:(NSNotification *)n {
    NSDictionary *e = n.userInfo;
    if (!_open || ![e[@"event"] isEqual:@"chunk"] || ![e[@"pcm"] isKindOfClass:NSString.class]) return;
    NSData *pcm = [[NSData alloc] initWithBase64EncodedString:e[@"pcm"] options:0];
    double rate = [e[@"sr"] doubleValue];
    NSUInteger frames = pcm.length / 2;
    if (rate < 8000 || !frames || (_rate > 0 && rate != _rate)) return;
    if (!_got) _begun = CFAbsoluteTimeGetCurrent();   // from the first piece: loading the model says nothing about its speed
    _rate = rate;
    // two equal channels: AVAudioEngine takes about 3 dB off a mono source when it spreads it over two speakers
    AVAudioFormat *f = [[AVAudioFormat alloc] initStandardFormatWithSampleRate:rate channels:2];
    AVAudioPCMBuffer *b = [[AVAudioPCMBuffer alloc] initWithPCMFormat:f frameCapacity:(AVAudioFrameCount)frames];
    if (!b) return;
    b.frameLength = (AVAudioFrameCount)frames;
    const int16_t *src = pcm.bytes;
    float *dst = b.floatChannelData[0];
    float *other = b.floatChannelData[1];
    for (NSUInteger i = 0; i < frames; i++) dst[i] = other[i] = src[i] / 32768.0f;
    [_waiting addObject:b];
    double length = frames / rate, before = _got;
    _got += length;
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    double ahead = _heard ? MAX(0, _ends - now) : 0, ready = ahead;
    for (AVAudioPCMBuffer *w in _waiting) ready += w.frameLength / rate;
    // the first piece only starts the clock: the speed is known from the second one on
    if (ahead > 0.02 || (before > 0 && _got > 0.6 && ready >= [OVLivePlayer reserveForGot:before spent:now - _begun expected:_expected])) [self flush];
}

- (void)flush {
    if (!_waiting.count) return;
    if (!_engine) {
        _engine = [AVAudioEngine new];
        _node = [AVAudioPlayerNode new];
        [_engine attachNode:_node];
        [_engine connect:_node to:_engine.mainMixerNode format:_waiting.firstObject.format];
        NSError *err = nil;
        if (![_engine startAndReturnError:&err]) { [self stop]; return; }   // no output device: the finished file plays as usual
        [_node play];
    }
    CFAbsoluteTime now = CFAbsoluteTimeGetCurrent();
    if (!_heard || _ends < now) _ends = now + 0.05;
    _heard = YES;
    for (AVAudioPCMBuffer *b in _waiting) {
        [_node scheduleBuffer:b completionHandler:nil];
        _ends += b.frameLength / _rate;
    }
    [_waiting removeAllObjects];
}

- (BOOL)finish {
    BOOL heard = _open && _heard;
    if (heard) [self flush];
    _open = NO;
    if (!heard) { [self stop]; return NO; }
    // let the rest sound, then give the output device back
    AVAudioEngine *engine = _engine;
    double left = MAX(0, _ends - CFAbsoluteTimeGetCurrent()) + 0.3;
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(left * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{
        if (self->_engine == engine) [self stop];
    });
    return YES;
}

- (void)stop {
    [_node stop];
    [_engine stop];
    _node = nil;
    _engine = nil;
    [_waiting removeAllObjects];
    _open = _heard = NO;
    _got = _rate = _ends = 0;
}
@end
