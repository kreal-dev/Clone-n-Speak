#import "OVPages.h"
#import "OVPauseTag.h"
#import "OVDesign.h"
#import "OVTrainSheet.h"
#import "OVRuntime.h"
#import "OVModels.h"
#import "OVWorker.h"
#import "OVJobs.h"
#import "OVStore.h"
#import "OVPaths.h"
#import "OVLocale.h"
#import "OVMemory.h"
#import "OVExport.h"
#import "OVPresets.h"
#import "OVEffectsView.h"
#import "OVPlayerBar.h"
#import "OVDragOut.h"
#import "OVBatchSheet.h"
#import "OVEdgeTTS.h"
#import "OVVox.h"
#import "OVNativeAccent.h"
#import "OVNetwork.h"
#import "OVSubtitles.h"
#import "OVVoiceCatalog.h"
#import <UniformTypeIdentifiers/UniformTypeIdentifiers.h>

static NSString *const kAutoVoice = @"__auto__";
static const CGFloat kTakeRowHeight = 56;
static const NSUInteger kTakeRowsVisible = 8;

#pragma mark - Editor

@interface OVTextEditor : NSTextView
@property (copy) NSString *placeholder;
@end
@implementation OVTextEditor
- (void)drawRect:(NSRect)r {
    [super drawRect:r];
    if (self.string.length || !self.placeholder) return;
    NSDictionary *a = @{NSFontAttributeName: self.font, NSForegroundColorAttributeName: OVColor(OVRoleMuted)};
    [self.placeholder drawInRect:NSInsetRect(self.bounds, self.textContainerInset.width + 5, self.textContainerInset.height) withAttributes:a];
}
// Ctrl+C/V/X/A/Z (Windows habits) in addition to the standard Cmd shortcuts.
- (BOOL)performKeyEquivalent:(NSEvent *)e {
    NSEventModifierFlags f = e.modifierFlags & NSEventModifierFlagDeviceIndependentFlagsMask;
    if (f == NSEventModifierFlagControl && self.window.firstResponder == self) {
        NSString *k = e.charactersIgnoringModifiers.lowercaseString;
        if ([k isEqualToString:@"c"]) { [self copy:nil]; return YES; }
        if ([k isEqualToString:@"v"]) { [self paste:nil]; return YES; }
        if ([k isEqualToString:@"x"]) { [self cut:nil]; return YES; }
        if ([k isEqualToString:@"a"]) { [self selectAll:nil]; return YES; }
        if ([k isEqualToString:@"z"]) { [self.undoManager undo]; return YES; }
        if ([k isEqualToString:@"y"]) { [self.undoManager redo]; return YES; }
    }
    return [super performKeyEquivalent:e];
}
@end

#pragma mark - Private helpers

/// SF Symbol of each mood preset (the pictographs of OVSettings moods are not used on screen).
static NSString *MoodSymbol(NSString *moodId) {
    static NSDictionary *symbols;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        symbols = @{@"neutral": @"face.dashed", @"calm": @"leaf", @"cheerful": @"sun.max", @"energetic": @"bolt",
                    @"serious": @"eyeglasses", @"warm": @"heart", @"sad": @"cloud.rain", @"storyteller": @"book",
                    @"angry": @"flame", @"scared": @"exclamationmark.triangle", @"sarcastic": @"theatermasks"};
    });
    return symbols[moodId] ?: @"circle";
}

/// Lets a control shrink instead of forcing its column wider (long voice names).
static void ShrinkOnly(NSView *v) {
    [v setContentCompressionResistancePriority:NSLayoutPriorityDefaultLow forOrientation:NSLayoutConstraintOrientationHorizontal];
}

static void Squeezable(NSView *v) {
    ShrinkOnly(v);
    [v setContentHuggingPriority:NSLayoutPriorityDefaultLow forOrientation:NSLayoutConstraintOrientationHorizontal];
}

/// A muted status line that takes no room while it is empty.
static BOOL MoreSelected(void) { return [[NSUserDefaults.standardUserDefaults stringForKey:@"speechEngine"] isEqualToString:@"more"]; }

/// A model of "What should speak it?": name and size, what it is good at, its emotions.
static NSAttributedString *ModelMenuTitle(NSDictionary *entry, BOOL downloaded) {
    NSMutableString *head = [NSMutableString stringWithFormat:@"%@ · %@", entry[@"title"], OVFormatBytes((long long)([entry[@"mac"][@"gb"] doubleValue] * 1e9))];
    if (downloaded) [head appendFormat:@" · %@", L(@"downloaded")];
    NSString *emotion = [entry[@"emotion"] length] ? [NSString stringWithFormat:L(@"Emotions: %@"), L(entry[@"emotion"])] : L(@"No emotion control");
    NSMutableString *body = [NSMutableString string];
    for (NSString *text in @[L(entry[@"strong"]), emotion]) {   // a menu does not wrap by itself
        NSUInteger line = 0;
        [body appendString:@"\n"];
        for (NSString *word in [text componentsSeparatedByString:@" "]) {
            if (line && line + word.length > 64) { [body appendString:@"\n"]; line = 0; }
            else if (line) [body appendString:@" "];
            [body appendString:word];
            line += word.length + 1;
        }
    }
    NSMutableAttributedString *a = [[NSMutableAttributedString alloc] initWithString:head attributes:@{NSFontAttributeName: [NSFont menuFontOfSize:13]}];
    [a appendAttributedString:[[NSAttributedString alloc] initWithString:body attributes:
        @{NSFontAttributeName: [NSFont menuFontOfSize:11], NSForegroundColorAttributeName: NSColor.secondaryLabelColor}]];
    return a;
}

@interface OVStatusLabel : NSTextField
@end
@implementation OVStatusLabel
- (void)setStringValue:(NSString *)v { [super setStringValue:v]; self.hidden = v.length == 0; }
@end

/// A modal one-line text question. nil when cancelled or empty.
static NSString *AskName(NSString *title, NSString *button, NSString *initial, NSString *label) {
    NSAlert *a = [NSAlert new];
    a.messageText = title;
    [a addButtonWithTitle:button];
    [a addButtonWithTitle:L(@"Cancel")];
    NSTextField *f = OVField(label);
    f.stringValue = initial ?: @"";
    f.accessibilityLabel = label;
    f.frame = NSMakeRect(0, 0, 300, 34);
    a.accessoryView = f;
    a.window.initialFirstResponder = f;
    if ([a runModal] != NSAlertFirstButtonReturn) return nil;
    NSString *n = [f.stringValue stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    return n.length ? n : nil;
}

/// Fills a popup with the export formats (the ffmpeg lookup can block, so it runs off the main thread); formats this Mac cannot write
/// are grey with the reason as the tooltip. The selected item follows `selectedId`.
static void FillFormatPopup(OVPopup *popup, NSString *selectedId) {
    popup.autoenablesItems = NO;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        [OVExport resetFFmpegCache];
        NSArray<NSDictionary *> *formats = [OVExport formats];
        dispatch_async(dispatch_get_main_queue(), ^{
            [popup removeAllItems];
            for (NSDictionary *f in formats) {
                [popup addItemWithTitle:f[@"title"]];
                popup.lastItem.representedObject = f[@"id"];
                BOOL ok = [f[@"available"] boolValue];
                popup.lastItem.enabled = ok;
                popup.lastItem.toolTip = ok ? nil : f[@"reason"];
            }
            NSInteger i = [popup indexOfItemWithRepresentedObject:selectedId];
            if (i >= 0 && !popup.itemArray[i].enabled) {   // saved format that cannot be made now (no ffmpeg): WAV
                [NSUserDefaults.standardUserDefaults setObject:@"wav" forKey:@"exportFormat"];
                [NSUserDefaults.standardUserDefaults setInteger:-1 forKey:@"exportQuality"];
                popup.toolTip = [NSString stringWithFormat:L(@"%@ isn’t available now (ffmpeg is missing), so WAV is used."), [selectedId uppercaseString]];
                i = [popup indexOfItemWithRepresentedObject:@"wav"];
            }
            [popup selectItemAtIndex:MAX(0, i)];
        });
    });
}

#pragma mark - History cell

@interface OVHistoryCell : NSTableCellView
@property NSButton *play, *improve, *subtitles, *more, *reveal, *trash;
@property NSTextField *text, *meta;
@property NSStackView *metaRow;
@property NSView *badge, *formatBadge;
- (void)setLikeness:(double)likeness;   // < 0 = not measured: no badge
- (void)setFormat:(NSString *)formatId effects:(BOOL)effects;   // a badge for a non-WAV copy and for a take with effects
@end

@implementation OVHistoryCell
- (instancetype)initWithTarget:(id)t {
    if ((self = [super initWithFrame:NSZeroRect])) {
        self.play = OVPlayButton(t, @selector(playRow:));
        self.play.toolTip = L(@"Listen");
        self.play.accessibilityLabel = L(@"Listen");
        self.text = OVLabel(@"", 14, NSFontWeightRegular, nil);
        self.text.maximumNumberOfLines = 1;
        self.meta = OVLabel(@"", 12, NSFontWeightRegular, OVColor(OVRoleMuted));
        self.meta.maximumNumberOfLines = 1;
        self.improve = OVIconButton(@"sparkles", L(@"Re-speak with auto-improve"), t, @selector(improveRow:));
        self.reveal = OVIconButton(@"folder", L(@"Show in Finder"), t, @selector(revealRow:));
        self.trash = OVIconButton(@"trash", L(@"Delete"), t, @selector(deleteRow:));
        self.subtitles = OVIconButton(@"captions.bubble", L(@"Subtitles with the time of every word"), t, @selector(subtitlesRow:));
        self.more = OVIconButton(@"ellipsis.circle", L(@"More"), t, @selector(moreRow:));
        for (NSButton *b in @[self.improve, self.subtitles, self.more, self.reveal, self.trash]) b.accessibilityLabel = b.toolTip;
        self.metaRow = OVHStack(@[self.meta, OVSpacer()], 8);
        NSStackView *texts = OVFillStack(@[self.text, self.metaRow], 3);
        ShrinkOnly(texts);
        NSStackView *row = OVHStack(@[self.play, texts, self.improve, self.subtitles, self.more, self.reveal, self.trash], 10);
        [self addSubview:row];
        OVPin(row, self, NSEdgeInsetsMake(8, 12, 8, 12));
    }
    return self;
}
- (void)setLikeness:(double)l {
    [self.badge removeFromSuperview];
    self.badge = nil;
    if (l < 0) return;
    OVRole tone = l >= 0.8 ? OVRoleOK : l >= 0.6 ? OVRoleWarn : OVRoleErr;
    self.badge = OVBadge([NSString stringWithFormat:L(@"voice %.0f%%"), l * 100], tone);
    [self.metaRow insertArrangedSubview:self.badge atIndex:1];
}
- (void)setFormat:(NSString *)formatId effects:(BOOL)effects {
    [self.formatBadge removeFromSuperview];
    self.formatBadge = nil;
    NSMutableArray *parts = [NSMutableArray array];
    if (![formatId isEqualToString:@"wav"]) [parts addObject:formatId.uppercaseString];
    if (effects) [parts addObject:L(@"FX")];
    if (!parts.count) return;
    self.formatBadge = OVCompactBadge([parts componentsJoinedByString:@" · "], OVRoleMuted);
    [self.metaRow insertArrangedSubview:self.formatBadge atIndex:1];
}
@end

#pragma mark - Page

@interface OVSynthPage () <NSTableViewDataSource, NSTableViewDelegate, NSTextViewDelegate>
@property OVAvatar *avatar;
@property OVPopup *voicePopup, *langPopup, *loraPopup;
@property NSButton *sampleButton, *tuneButton, *adaptCheck, *pronButton, *accentDownload;
@property OVSegmented *quality, *moodPicker;
@property NSTextField *counter, *status, *banner, *voiceHint, *detectedHint, *memoryLabel, *pronLabel, *pronDetail, *moodName;
@property NSView *pronRow, *designRow, *voiceHeader;
@property NSArray<OVSliderRow *> *styleSliders;
@property OVSliderRow *speedRow;
@property OVSliderRow *moreSpeed, *moreEmotion;   // the controls of engine "more"
@property NSView *moreControls;
@property NSView *modelRow;                       // "Text in Russian. What should speak it?"
@property NSTextField *modelText;
@property NSButton *modelButton;
@property OVSwitch *improveSwitch;
@property NSTextField *improveHint;
@property OVTextEditor *editor;
@property NSButton *synthButton, *stopButton;
@property NSProgressIndicator *progress;
@property NSTableView *table;
@property NSLayoutConstraint *tableHeight;
@property NSView *bannerCard, *playerBar, *emptyHistory, *omniBlock, *improveBox;
@property OVEdgeTTS *edge;
@property OVVoxPanel *vox;             // the settings of the second engine
@property NSView *moodBlock;
@property NSTextField *engineHint;
@property (copy) NSString *shownEngine;
@property BOOL heardLive;               // the take was played while it was being spoken: the file is not played again
@property NSTextField *historyTitle, *playerTitle;
@property OVPlayerBar *abBar;
@property OVPopup *presetPopup, *formatPopup, *loudnessPopup;
@property (strong) OVJob *job;   // the running or queued synth job of this page (nil when none)
@property BOOL exporting;   // a copy in the chosen format is being written: no new synth until it is done
@property NSMenuItem *presetRename, *presetDelete;
@property NSButton *saveAsButton, *keepVoiceButton, *batchButton;
@property OVEffectsView *effects;
@property (copy) NSString *presetId, *lastResultPath;
@property NSPopover *tunePopover;
@property NSTimer *timer;
@property CFAbsoluteTime started;
@property (copy) NSString *lastHow;
@end

@implementation OVSynthPage

- (void)loadView {
    // 2.1 layout, after 1.0: the voice on top, the text with Speak right under it and the result in the same card,
    // every setting below. Nothing the 2.0 page could do is gone, it only moved.
    // ── the "something is missing" banner
    self.banner = OVLabel(@"", 14, NSFontWeightMedium, nil);
    NSButton *fix = OVButtonHeight(OVGhostButton(L(@"Open setup"), nil, self, @selector(openSetup:)), 28);
    NSStackView *bannerRow = OVHStack(@[OVSymbol(@"exclamationmark.triangle", 16, OVColor(OVRoleWarn)), self.banner, OVSpacer(), fix], 10);
    OVBoxView *banner = [OVBoxView boxWithFill:OVColorAlpha(OVRoleWarn, 0.08) border:OVColor(OVRoleWarn) radius:10];
    [banner addSubview:bannerRow];
    OVPin(bannerRow, banner, NSEdgeInsetsMake(10, 14, 10, 14));
    self.bannerCard = banner;

    // ── 1 · Text
    NSScrollView *scroll = [OVTextEditor scrollableTextView];
    self.editor = [[OVTextEditor alloc] initWithFrame:scroll.contentView.bounds];
    self.editor.autoresizingMask = NSViewWidthSizable;
    self.editor.verticallyResizable = YES;
    self.editor.textContainer.widthTracksTextView = YES;
    scroll.documentView = self.editor;
    self.editor.font = [NSFont systemFontOfSize:16];
    self.editor.richText = NO;
    self.editor.allowsUndo = YES;
    self.editor.automaticQuoteSubstitutionEnabled = NO;
    self.editor.automaticDashSubstitutionEnabled = NO;
    self.editor.automaticTextReplacementEnabled = NO;
    self.editor.automaticSpellingCorrectionEnabled = NO;
    self.editor.delegate = self;
    self.editor.placeholder = L(@"Type or paste text to speak…");
    NSView *textArea = OVTextArea(scroll, 150);
    [textArea setContentHuggingPriority:NSLayoutPriorityRequired forOrientation:NSLayoutConstraintOrientationVertical];
    self.editor.string = [NSUserDefaults.standardUserDefaults stringForKey:@"draftText"] ?: @"";   // after the area: it sets text colors

    self.counter = OVLabel(@"", 13, NSFontWeightRegular, OVColor(OVRoleMuted));
    NSButton *stress = OVButtonHeight(OVGhostButton(L(@"Stress ´"), nil, self, @selector(toggleStress:)), 28);
    stress.toolTip = L(@"Mark the stress on the selected vowel (or the one before the cursor): виши́вка. Press again to remove it. Shortcut ⌘'. The mark steers Auto-improve: of the takes of that phrase, the one that stresses this syllable wins. It is not sent to the model — marks make Ukrainian sound Russian.");
    NSButton *sounds = OVButtonHeight(OVGhostButton(L(@"Sound"), @"face.smiling", self, @selector(showSounds:)), 28);
    sounds.toolTip = L(@"Insert a sound: laughter, sigh, surprise…");
    NSButton *pause = OVButtonHeight(OVGhostButton(L(@"Pause"), @"pause.circle", self, @selector(showPauses:)), 28);
    pause.toolTip = L(@"Insert a silence: [pause 1.5] is one and a half seconds, from 0.1 to 10.");
    NSStackView *tools = OVHStack(@[stress, sounds, pause, OVSpacer(), self.counter], 8);

    // ── voice (top of the page)
    self.avatar = [OVAvatar avatarWithSize:44];
    self.voicePopup = [OVPopup popup];
    self.voicePopup.target = self;
    self.voicePopup.action = @selector(voicePicked:);
    self.voicePopup.autoenablesItems = NO;
    self.voicePopup.accessibilityLabel = L(@"Voice");
    Squeezable(self.voicePopup);
    [self.voicePopup.widthAnchor constraintGreaterThanOrEqualToConstant:260].active = YES;
    [self.voicePopup.widthAnchor constraintLessThanOrEqualToConstant:440].active = YES;
    self.voiceHint = OVWrapLabel(@"", 13, OVColor(OVRoleMuted));
    self.accentDownload = OVButtonHeight(OVGhostButton(L(@"Download (2.7 GB)"), @"arrow.down.circle", self, @selector(downloadAccent:)), 28);
    self.accentDownload.hidden = YES;
    self.adaptCheck = OVCheckbox(L(@"Remove accent"), @"adaptAccent");
    self.adaptCheck.toolTip = L(@"On: a native speaker reads the text and your voice is put on the reading. Off: your voice speaks the text itself, closer to you, with your accent.");
    self.adaptCheck.hidden = YES;
    NSStackView *voiceTexts = OVVStack(@[OVLabel(L(@"Voice"), 12, NSFontWeightMedium, OVColor(OVRoleMuted)), self.voicePopup, self.voiceHint, self.adaptCheck, self.accentDownload], 4);
    voiceTexts.alignment = NSLayoutAttributeLeading;
    [voiceTexts setContentHuggingPriority:NSLayoutPriorityDefaultLow forOrientation:NSLayoutConstraintOrientationHorizontal];

    self.langPopup = [OVPopup popup];
    self.langPopup.target = self;
    self.langPopup.action = @selector(languagePicked:);
    self.langPopup.toolTip = L(@"Speech language. Auto-detect recognizes it from the text.");
    Squeezable(self.langPopup);
    self.langPopup.accessibilityLabel = L(@"Language");
    [self.langPopup.widthAnchor constraintGreaterThanOrEqualToConstant:150].active = YES;
    [self.langPopup.widthAnchor constraintLessThanOrEqualToConstant:200].active = YES;
    self.detectedHint = OVLabel(@"", 13, NSFontWeightRegular, OVColor(OVRoleMuted));   // shown as the language's tooltip
    [self buildLanguageMenu];

    self.sampleButton = OVButtonHeight(OVGhostButton(L(@"Voice sample"), @"waveform", self, @selector(playSample:)), 28);
    self.tuneButton = OVButtonHeight(OVGhostButton(L(@"LoRA"), @"slider.horizontal.3", self, @selector(showTune:)), 28);
    self.tuneButton.toolTip = L(@"LoRA and accent removal");
    NSView *voiceButtons = OVHStack(@[self.sampleButton, self.tuneButton], 8);
    NSStackView *voiceHeader = OVHStack(@[self.avatar, voiceTexts, OVSpacer(), voiceButtons], 14);
    voiceHeader.alignment = NSLayoutAttributeCenterY;
    self.voiceHeader = voiceHeader;

    // pronunciation of the selected voice in the language of the text, and its training
    self.pronLabel = OVLabel(@"", 14, NSFontWeightSemibold, nil);
    self.pronDetail = OVLabel(@"", 13, NSFontWeightRegular, OVColor(OVRoleMuted));
    self.pronButton = OVButtonHeight(OVGhostButton(L(@"Train…"), nil, self, @selector(showTraining:)), 28);
    self.pronButton.toolTip = L(@"Speech already works by itself. Train only if you want to improve it.");
    NSStackView *pronTexts = OVVStack(@[self.pronLabel, self.pronDetail], 1);
    ShrinkOnly(pronTexts);
    [pronTexts setContentHuggingPriority:NSLayoutPriorityDefaultHigh forOrientation:NSLayoutConstraintOrientationHorizontal];   // beats the spacer
    NSStackView *pron = OVHStack(@[OVSymbol(@"graduationcap", 17, OVColor(OVRoleAccent)), pronTexts, OVSpacer(), self.pronButton], 12);
    OVBoxView *pronBox = [OVBoxView boxWithFill:OVColor(OVRoleField) border:OVColor(OVRoleBorder) radius:10];
    [pronBox addSubview:pron];
    OVPin(pron, pronBox, NSEdgeInsetsMake(12, 12, 12, 12));
    self.pronRow = pronBox;

    // moods: one icon per preset, the name of the chosen one next to them
    NSArray<NSDictionary *> *moods = [OVSettings moods];
    NSMutableArray *moodItems = [NSMutableArray array];
    for (NSDictionary *m in moods) [moodItems addObject:@[@"", MoodSymbol(m[@"id"]), m[@"title"]]];
    [moodItems addObject:@[@"", @"text.bubble", L(@"In your own words…")]];
    self.moodPicker = [OVSegmented segmentedWithItems:moodItems];
    self.moodPicker.target = self;
    self.moodPicker.action = @selector(moodPicked:);
    self.moodName = OVLabel(@"", 13, NSFontWeightSemibold, OVColor(OVRoleAccent));
    NSStackView *moodControl = OVHStack(@[self.moodPicker, self.moodName, OVSpacer()], 12);
    moodControl.toolTip = L(@"A preset of the controls below. OmniVoice has no emotion switch: a cloned voice takes its feeling from the sample, so record the sample in the mood you need — the presets shape what can be shaped afterwards.");
    NSView *moodBlock = OVFieldBlock(L(@"Mood"), nil, moodControl);
    self.moodBlock = moodBlock;

    self.quality = [OVSegmented segmentedWithItems:@[@[L(@"Fast"), @""], @[L(@"Standard"), @""], @[L(@"Maximum"), @""]]];
    self.quality.target = self;
    self.quality.action = @selector(qualityPicked:);
    self.quality.toolTip = L(@"Decoding steps: 16 / 32 / 64");
    NSView *qualityBlock = OVFieldBlock(L(@"Quality"), nil, self.quality);

    __weak typeof(self) w = self;
    void (^retime)(void) = ^{ [w textDidChange:[NSNotification notificationWithName:NSTextDidChangeNotification object:nil]]; };
    void (^custom)(void) = ^{ // a hand-moved slider leaves the preset
        [NSUserDefaults.standardUserDefaults setObject:@"custom" forKey:@"styleMood"];
        [w refreshMood];
        retime();
    };
    NSString *(^percent)(double) = ^(double v) { return fabs(v) < 0.005 ? @"0" : [NSString stringWithFormat:@"%+.0f%%", v * 100]; };
    OVSliderRow *(^slider)(NSString *, NSString *, NSString *, double, double, double, NSString *(^)(double), void (^)(void)) =
        ^OVSliderRow *(NSString *title, NSString *tip, NSString *key, double min, double max, double step, NSString *(^fmt)(double), void (^moved)(void)) {
            OVSliderRow *r = [OVSliderRow rowWithTitle:title hint:nil key:key min:min max:max format:@"%.2f" integer:NO];
            r.compact = YES;
            r.step = step;
            r.valueFormatter = fmt;
            r.onChange = moved;
            r.toolTip = tip;
            [r refresh];
            return r;
        };
    self.speedRow = slider(L(@"Speed"), L(@"1.0 is the natural pace as judged by the model."), @"speed", 0.5, 2.0, 0.05,
                           ^(double v) { return [NSString stringWithFormat:@"%.2f×", v]; }, retime);
    // the slider lines up with the Quality control: it sits below the height of a field label
    NSStackView *speedColumn = OVVStack(@[self.speedRow], 0);
    speedColumn.edgeInsets = NSEdgeInsetsMake(21, 0, 0, 0);   // label (13 pt) + 5 pt: level with the Quality control
    OVFillWidth(@[self.speedRow], speedColumn);
    NSView *qualitySpeed = OVColumns(@[qualityBlock, speedColumn], 16);

    OVSliderRow *intonation = slider(L(@"Intonation"), L(@"Flat ↔ lively: narrows or widens the pitch melody of the voice."), @"styleIntonation", -1, 1, 0.05, percent, custom);
    OVSliderRow *energy = slider(L(@"Energy"), L(@"Relaxed ↔ energetic: pace, pauses, melody, presence and dynamics together."), @"styleEnergy", -1, 1, 0.05, percent, custom);
    OVSliderRow *pitch = slider(L(@"Pitch"), L(@"Deeper ↔ higher voice, in semitones. The timbre moves with it: lower is bigger and darker, higher is lighter."), @"stylePitch", -6, 6, 0.5,
                                ^(double v) { return fabs(v) < 0.05 ? @"0" : [NSString stringWithFormat:L(@"%+.1f st"), v]; }, custom);
    OVSliderRow *tone = slider(L(@"Tone"), L(@"Warm ↔ bright: more body or more clarity in the timbre."), @"styleTone", -1, 1, 0.05, percent, custom);
    OVSliderRow *pauses = slider(L(@"Pauses"), L(@"Pauses between sentences and paragraphs."), @"stylePauses", 0.3, 3.0, 0.05,
                                 ^(double v) { return [NSString stringWithFormat:@"%.2f×", v]; }, custom);
    OVSliderRow *volume = slider(L(@"Volume"), L(@"Loudness of the finished recording."), @"styleVolume", -12, 12, 1,
                                 ^(double v) { return fabs(v) < 0.5 ? @"0" : [NSString stringWithFormat:L(@"%+.0f dB"), v]; }, nil);
    self.styleSliders = @[self.speedRow, intonation, energy, pitch, tone, pauses, volume];
    NSView *sliderColumns = OVColumns(@[OVFillStack(@[intonation, energy, pitch], 14), OVFillStack(@[tone, pauses, volume], 14)], 24);

    // voice design: only the model's own voice listens to these tags, a clone follows its sample
    OVPopup *gender = OVDefaultsPopup(@[@[L(@"Any gender"), @""], @[L(@"Male"), @"male"], @[L(@"Female"), @"female"]], @"designGender", nil, nil);
    OVPopup *age = OVDefaultsPopup(@[@[L(@"Any age"), @""], @[L(@"Child"), @"child"], @[L(@"Teenager"), @"teenager"], @[L(@"Young adult"), @"young adult"],
                                     @[L(@"Middle-aged"), @"middle-aged"], @[L(@"Elderly"), @"elderly"]], @"designAge", nil, nil);
    OVPopup *level = OVDefaultsPopup(@[@[L(@"Any pitch"), @""], @[L(@"Very low"), @"very low pitch"], @[L(@"Low"), @"low pitch"], @[L(@"Medium"), @"moderate pitch"],
                                       @[L(@"High"), @"high pitch"], @[L(@"Very high"), @"very high pitch"]], @"designPitch", nil, nil);
    NSMutableArray *accents = [@[@[L(@"No accent"), @""]] mutableCopy];
    for (NSArray *a in @[@[L(@"American"), @"american"], @[L(@"British"), @"british"], @[L(@"Australian"), @"australian"],
                         @[L(@"Canadian"), @"canadian"], @[L(@"Indian"), @"indian"], @[L(@"Chinese"), @"chinese"],
                         @[L(@"Korean"), @"korean"], @[L(@"Japanese"), @"japanese"], @[L(@"Portuguese"), @"portuguese"],
                         @[L(@"Russian"), @"russian"]])
        [accents addObject:@[a[0], [a[1] stringByAppendingString:@" accent"]]];
    OVPopup *accent = OVDefaultsPopup(accents, @"designAccent", nil, nil);
    accent.toolTip = L(@"Accent of the model’s own voice — for English text only.");
    for (OVPopup *p in @[gender, age, level, accent]) Squeezable(p);
    NSButton *whisper = OVCheckbox(L(@"Whisper"), @"designWhisper");
    NSStackView *designTitle = OVHStack(@[OVLabel(L(@"Model’s voice"), 14, NSFontWeightSemibold, nil), OVSpacer(), whisper], 8);
    NSStackView *design = OVFillStack(@[designTitle, OVColumns(@[OVFillPopup(gender), OVFillPopup(age)], 12), OVColumns(@[OVFillPopup(level), OVFillPopup(accent)], 12)], 10);
    design.toolTip = L(@"What the model’s own voice sounds like (voice design). Cloned voices follow their sample instead.");
    self.designRow = design;

    NSButton *reset = OVButtonHeight(OVGhostButton(L(@"Reset"), nil, self, @selector(resetStyle:)), 28);
    reset.toolTip = L(@"Reset the voice style");
    NSStackView *resetRow = OVHStack(@[OVSpacer(), reset], 8);
    // presets: style + format + effects chain + formants
    self.presetPopup = [OVPopup popup];
    self.presetPopup.target = self;
    self.presetPopup.action = @selector(presetPicked:);
    self.presetPopup.accessibilityLabel = L(@"Preset");
    self.presetPopup.autoenablesItems = NO;
    Squeezable(self.presetPopup);
    // the five preset actions live in one "…" pull-down next to the popup
    NSMenu *presetMenu = [[NSMenu alloc] initWithTitle:L(@"Preset actions")];
    NSMenuItem *(^item)(NSString *, SEL) = ^NSMenuItem *(NSString *title, SEL action) {
        NSMenuItem *it = [presetMenu addItemWithTitle:title action:action keyEquivalent:@""];
        it.target = self;
        return it;
    };
    item(L(@"Save current as preset…"), @selector(presetSave:));
    self.presetRename = item(L(@"Rename…"), @selector(presetRename:));
    self.presetDelete = item(L(@"Delete…"), @selector(presetDelete:));
    [presetMenu addItem:NSMenuItem.separatorItem];
    item(L(@"Import…"), @selector(presetImport:));
    item(L(@"Export…"), @selector(presetExport:));
    NSButton *presetMore = OVMenuButton(OVButtonHeight(OVGhostButton(@"", @"ellipsis.circle", nil, nil), 36), presetMenu, nil);
    presetMore.accessibilityLabel = L(@"Preset actions");
    presetMore.toolTip = L(@"Save, rename, delete, import or export presets");
    [self.presetPopup setContentHuggingPriority:1 forOrientation:NSLayoutConstraintOrientationHorizontal];
    NSStackView *presetRow = OVHStack(@[self.presetPopup, presetMore], 8);
    presetRow.alignment = NSLayoutAttributeCenterY;
    NSView *presetBlock = OVFieldBlock(L(@"Preset"), L(@"Keeps the voice style, the file format and the effects chain."), presetRow);
    // the sliders are always in sight, as in 1.0 (2.0 hid them behind "Voice style")
    NSStackView *styleContent = OVFillStack(@[sliderColumns, resetRow, presetBlock, design], 16);

    self.effects = [OVEffectsView new];
    NSArray *savedChain = [NSUserDefaults.standardUserDefaults arrayForKey:@"effectsChain"];
    if (savedChain) self.effects.chain = savedChain;
    self.effects.onChange = ^{ [NSUserDefaults.standardUserDefaults setObject:w.effects.chain forKey:@"effectsChain"]; };

    // the engine choice: OmniVoice (the controls below), VoxCPM2 (its own words on top of them) or Edge TTS (replaces them)
    self.edge = [OVEdgeTTS new];
    self.vox = [OVVoxPanel new];
    self.vox.onChange = ^{ [w refreshVoiceHint]; };
    self.vox.onCreate = ^{ [w createVoices]; };
    self.vox.onPlay = ^(NSString *path) { [[OVPlayer shared] toggle:path]; };
    self.vox.onSave = ^(NSDictionary *card) {
        [w keepSound:card[@"audio"] text:card[@"text"] language:card[@"language"] design:card[@"description"] took:YES];
    };
    self.engineHint = OVWrapLabel(@"", 13, OVColor(OVRoleMuted));
    self.omniBlock = OVFillStack(@[moodBlock, styleContent, qualitySpeed, self.pronRow], 18);

    // ── 3 · Result
    self.improveSwitch = [OVSwitch new];
    self.improveSwitch.target = self;
    self.improveSwitch.action = @selector(improveToggled:);
    self.improveSwitch.on = [NSUserDefaults.standardUserDefaults boolForKey:@"improve"];
    self.improveSwitch.accessibilityLabel = L(@"Auto-improve");
    self.improveHint = OVLabel(@"", 13, NSFontWeightRegular, OVColor(OVRoleMuted));
    NSTextField *improveTitle = OVLabel(L(@"Auto-improve"), 14, NSFontWeightSemibold, nil);
    NSStackView *improveTexts = OVVStack(@[improveTitle, self.improveHint], 0);
    ShrinkOnly(improveTexts);
    [improveTexts setContentHuggingPriority:NSLayoutPriorityDefaultHigh forOrientation:NSLayoutConstraintOrientationHorizontal];   // beats the spacer
    NSStackView *improveBox = OVHStack(@[self.improveSwitch, OVSymbol(@"sparkles", 16, OVColor(OVRoleAccent)), improveTexts], 10);
    self.improveBox = improveBox;
    improveBox.toolTip = L(@"Text is prepared for reading aloud (abbreviations, numbers, years), each phrase is spoken several times and the take that is clearest, sounds most native and most like the voice, with the dictionary stress, is kept. Slower, but the best result.");

    self.synthButton = OVPrimaryButton(L(@"Speak"), self, @selector(synthesize:));
    self.synthButton.image = [NSImage imageWithSystemSymbolName:@"play.fill" accessibilityDescription:nil];
    self.synthButton.keyEquivalent = @"\r";
    self.synthButton.keyEquivalentModifierMask = NSEventModifierFlagCommand;
    self.synthButton.toolTip = @"⌘↩";
    [self.synthButton.widthAnchor constraintGreaterThanOrEqualToConstant:118].active = YES;
    self.stopButton = OVGhostButton(L(@"Stop"), nil, self, @selector(stop:));
    self.stopButton.hidden = YES;
    self.stopButton.toolTip = @"⌘.";
    self.batchButton = OVButtonHeight(OVGhostButton(@"", @"list.bullet.rectangle", self, @selector(showBatch:)), 36);   // icon only: Speak keeps the room
    self.batchButton.accessibilityLabel = L(@"Batch…");
    self.batchButton.toolTip = [NSString stringWithFormat:@"%@ — %@", L(@"Batch…"), L(@"Speak many texts from a file or a list, with one voice and preset")];
    OVButtonHeight(self.synthButton, 38);
    [self.synthButton.widthAnchor constraintGreaterThanOrEqualToConstant:150].active = YES;
    NSStackView *actionRow = OVHStack(@[self.langPopup, improveBox, OVSpacer(), self.stopButton, self.batchButton, self.synthButton], 14);
    actionRow.alignment = NSLayoutAttributeCenterY;

    self.progress = OVProgressBar();
    self.progress.hidden = YES;
    OVStatusLabel *status = [OVStatusLabel labelWithString:@""];
    status.font = [NSFont systemFontOfSize:13];
    status.textColor = OVColor(OVRoleMuted);
    status.hidden = YES;
    ShrinkOnly(status);
    self.status = status;
    self.status.lineBreakMode = NSLineBreakByTruncatingTail;

    // player: play / scrubber / time, and Original | Result when the take went through the effects chain
    self.playerTitle = OVLabel(@"", 14, NSFontWeightMedium, nil);
    self.playerTitle.maximumNumberOfLines = 1;
    self.playerTitle.lineBreakMode = NSLineBreakByTruncatingTail;
    ShrinkOnly(self.playerTitle);
    self.abBar = [OVPlayerBar new];
    self.saveAsButton = OVButtonHeight(OVGhostButton(L(@"Save as…"), @"square.and.arrow.down", self, @selector(saveAs:)), 28);
    self.saveAsButton.toolTip = [L(@"Save the last recording in this format wherever you like. New recordings are also saved next to the WAV in this format.") stringByAppendingString:@" ⌘S"];
    // a voice VoxCPM2 invented exists only in this take: keeping it is one click away
    self.keepVoiceButton = OVButtonHeight(OVGhostButton(L(@"Save as voice…"), @"person.crop.circle.badge.plus", self, @selector(keepShownVoice:)), 28);
    self.keepVoiceButton.toolTip = L(@"VoxCPM2 made this voice from your description. Save it, and it will speak any text.");
    self.keepVoiceButton.hidden = YES;
    NSStackView *playerHead = OVHStack(@[self.playerTitle, OVSpacer(), self.keepVoiceButton, self.saveAsButton], 10);
    // the take under Speak can be dragged out by its title or the player's line
    OVDragOutView *dragOut = [OVDragOutView new];
    NSView *playerRows = OVFillStack(@[playerHead, self.abBar], 6);
    [dragOut addSubview:playerRows];
    playerRows.translatesAutoresizingMaskIntoConstraints = dragOut.translatesAutoresizingMaskIntoConstraints = NO;
    [NSLayoutConstraint activateConstraints:@[
        [playerRows.leadingAnchor constraintEqualToAnchor:dragOut.leadingAnchor], [playerRows.trailingAnchor constraintEqualToAnchor:dragOut.trailingAnchor],
        [playerRows.topAnchor constraintEqualToAnchor:dragOut.topAnchor], [playerRows.bottomAnchor constraintEqualToAnchor:dragOut.bottomAnchor]]];
    __weak OVSynthPage *me = self;
    dragOut.item = ^OVDragOut *{ return [me dragOfShownTake]; };
    self.playerTitle.toolTip = L(@"Drag to Finder or another app");
    self.playerBar = dragOut;
    self.playerBar.hidden = YES;

    // the file format of new recordings, and a copy to any place
    self.formatPopup = [OVPopup popup];
    self.formatPopup.target = self;
    self.formatPopup.action = @selector(formatPicked:);
    self.formatPopup.accessibilityLabel = L(@"File format");
    FillFormatPopup(self.formatPopup, [OVSettings exportFormatId]);
    self.loudnessPopup = [OVPopup popup];
    self.loudnessPopup.target = self;
    self.loudnessPopup.action = @selector(loudnessPicked:);
    self.loudnessPopup.accessibilityLabel = L(@"File loudness");
    for (NSArray *it in @[@[L(@"As is"), @0], @[L(@"Videos and podcasts (−16 LUFS)"), @-16], @[L(@"Broadcast (−23 LUFS)"), @-23]]) {
        [self.loudnessPopup addItemWithTitle:it[0]];
        self.loudnessPopup.lastItem.representedObject = it[1];
    }
    [self.loudnessPopup selectItemAtIndex:MAX(0, [self.loudnessPopup indexOfItemWithRepresentedObject:@([OVSettings fileLoudness])])];
    self.loudnessPopup.toolTip = L(@"Brings every finished file to the same loudness, with peaks under −1 dB. As is leaves the sound untouched.");
    NSStackView *exportRow = OVHStack(@[OVLabel(L(@"Format"), 13, NSFontWeightRegular, OVColor(OVRoleMuted)), self.formatPopup,
                                        OVLabel(L(@"File loudness"), 13, NSFontWeightRegular, OVColor(OVRoleMuted)), self.loudnessPopup, OVSpacer()], 10);

    self.memoryLabel = OVLabel(@"", 12, NSFontWeightMedium, OVColor(OVRoleMuted));
    self.memoryLabel.font = [NSFont monospacedDigitSystemFontOfSize:12 weight:NSFontWeightMedium];
    self.memoryLabel.toolTip = L(@"Memory used by the speech engine and memory still free on this Mac");
    [self.memoryLabel setContentCompressionResistancePriority:NSLayoutPriorityRequired forOrientation:NSLayoutConstraintOrientationHorizontal];
    NSStackView *memoryRow = OVHStack(@[OVSpacer(), OVSymbol(@"memorychip", 12, OVColor(OVRoleMuted)), self.memoryLabel], 6);
    // engine "more": speed, and how strong the emotion is for the models that have it
    [NSUserDefaults.standardUserDefaults registerDefaults:@{@"moreEmotion": @0.5}];
    self.moreSpeed = [OVSliderRow rowWithTitle:L(@"Speed") hint:nil key:@"speed" min:0.5 max:2.0 format:@"%.2f×" integer:NO];
    self.moreEmotion = [OVSliderRow rowWithTitle:L(@"Emotion") hint:nil key:@"moreEmotion" min:0 max:1 format:@"%.2f" integer:NO];
    for (OVSliderRow *r in @[self.moreSpeed, self.moreEmotion]) { r.compact = YES; r.step = 0.05; [r refresh]; }
    self.moreEmotion.toolTip = L(@"How strongly the feeling is played: calm on the left, dramatic on the right.");
    self.moreControls = OVFillStack(@[self.moreSpeed, self.moreEmotion], 12);
    self.moreControls.hidden = YES;

    // ── the main card: text, Speak, result
    NSBox *rule = [NSBox new];
    rule.boxType = NSBoxSeparator;
    self.modelText = OVWrapLabel(@"", 13, OVColor(OVRoleWarn));
    [self.modelText setContentCompressionResistancePriority:NSLayoutPriorityDefaultLow forOrientation:NSLayoutConstraintOrientationHorizontal];
    [self.modelText setContentHuggingPriority:1 forOrientation:NSLayoutConstraintOrientationHorizontal];
    __weak typeof(self) weakPage = self;
    self.modelButton = OVMenuButton(OVSmallPill(OVGhostButton(L(@"Choose a model"), nil, nil, nil)), [NSMenu new], ^(NSMenu *menu) { [weakPage fillModelMenu:menu]; });
    [self.modelButton setContentCompressionResistancePriority:NSLayoutPriorityRequired forOrientation:NSLayoutConstraintOrientationHorizontal];
    self.modelRow = OVHStack(@[self.modelText, self.modelButton], 10);
    self.modelRow.hidden = YES;
    NSView *mainCard = OVCard(OVFillStack(@[textArea, self.modelRow, tools, rule, actionRow, self.progress, self.status, self.playerBar], 12), 20);

    // ── settings: everything that shapes the take, below the work
    NSView *settingsCard = OVStepCard(0, @"slider.horizontal.3", L(@"Settings"), nil,
        OVFillStack(@[self.edge.engineBlock, self.engineHint, self.edge.view, self.vox.view, self.moreControls, self.omniBlock, self.effects, exportRow, memoryRow], 18));

    // ── recent takes
    NSButton *openFolder = OVButtonHeight(OVGhostButton(L(@"Open folder"), @"folder", self, @selector(openOutputs:)), 28);
    NSStackView *takesHeader = (NSStackView *)OVCardHeader(0, @"clock.arrow.circlepath", L(@"Recent takes"), openFolder);
    for (NSView *v in takesHeader.arrangedSubviews)
        if ([v isKindOfClass:NSTextField.class]) self.historyTitle = (NSTextField *)v;

    self.table = [NSTableView new];
    [self.table addTableColumn:[[NSTableColumn alloc] initWithIdentifier:@"g"]];
    self.table.headerView = nil;
    self.table.rowHeight = kTakeRowHeight;
    self.table.style = NSTableViewStylePlain;
    self.table.intercellSpacing = NSZeroSize;
    self.table.backgroundColor = NSColor.clearColor;
    self.table.dataSource = self;
    self.table.delegate = self;
    [self.table setDraggingSourceOperationMask:NSDragOperationCopy forLocal:NO];
    self.table.doubleAction = @selector(playRow:);
    self.table.target = self;
    self.table.accessibilityLabel = L(@"Recent takes");
    NSScrollView *tscroll = [NSScrollView new];
    tscroll.documentView = self.table;
    tscroll.hasVerticalScroller = YES;
    tscroll.autohidesScrollers = YES;
    tscroll.drawsBackground = NO;
    self.tableHeight = [tscroll.heightAnchor constraintEqualToConstant:kTakeRowHeight];
    self.tableHeight.active = YES;
    self.emptyHistory = OVEmptyState(@"waveform", L(@"No recordings yet"),
        [NSString stringWithFormat:L(@"Finished recordings appear here. WAV files are saved to Music → %@."), OVAppName], @[]);
    NSStackView *takesBox = OVVStack(@[tscroll, self.emptyHistory], 0);
    takesBox.alignment = NSLayoutAttributeCenterX;
    OVFillWidth(@[tscroll], takesBox);
    NSStackView *takesBlock = OVFillStack(@[takesHeader, OVCard(takesBox, 8)], 12);

    self.view = OVPageScroll(@[voiceHeader, self.bannerCard, mainCard, settingsCard, takesBlock]);

    NSNotificationCenter *nc = NSNotificationCenter.defaultCenter;
    [nc addObserver:self selector:@selector(openText:) name:OVOpenTextNotification object:nil];
    [nc addObserver:self selector:@selector(reloadVoices) name:OVVoicesDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(reloadHistory) name:OVHistoryDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(playerChanged) name:OVPlayerDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(refreshState) name:OVRuntimeDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(refreshState) name:OVModelsDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(reloadLoRAs) name:OVModelsDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(refreshState) name:OVWorkerDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(jobChanged:) name:OVJobsDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(refreshMemory) name:OVWorkerMemoryDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(syncControls) name:NSUserDefaultsDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(themeChanged) name:OVThemeDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(reloadPresets) name:OVPresetsDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(refreshVoiceHint) name:OVNativeAccentDidChangeNotification object:nil];
    [nc addObserver:self selector:@selector(refreshVoiceHint) name:OVNetworkModeDidChangeNotification object:nil];

    self.edge.onChange = ^{ [w edgeChanged]; };
    self.edge.onFinished = ^(NSString *path) { [w edgeFinished:path]; };
    [self buildTunePopover];
    [self reloadPresets];
    [self reloadVoices];
    [self reloadLoRAs];
    [self reloadHistory];
    [self syncControls];
    [self textDidChange:[NSNotification notificationWithName:NSTextDidChangeNotification object:nil]];
    [self refreshState];
}

- (void)viewDidAppear {
    [super viewDidAppear];
    [self refreshState];   // another page may have changed the engine or the model
    [self.edge refresh];
    [self.view.window makeFirstResponder:self.editor];
}

- (void)dealloc {
    [NSNotificationCenter.defaultCenter removeObserver:self];
    [self.timer invalidate];
}

- (void)themeChanged {
    [self highlightPauses];
    [self refreshMood];
    [self refreshState];
    [self refreshVoiceHint];
}

#pragma mark Voice style

/// The mood picker follows the "styleMood" setting; a slider moved by hand leaves no preset selected ("Custom").
- (void)refreshMood {
    NSString *mood = [NSUserDefaults.standardUserDefaults stringForKey:@"styleMood"] ?: @"neutral";
    NSArray<NSDictionary *> *moods = [OVSettings moods];
    NSUInteger idx = [[moods valueForKey:@"id"] indexOfObject:mood];
    if ([mood isEqualToString:@"words"]) {
        self.moodPicker.selectedIndex = moods.count;
        self.moodName.stringValue = [NSUserDefaults.standardUserDefaults stringForKey:@"moodWords"] ?: @"";
    } else if (idx == NSNotFound) {
        self.moodPicker.selectedIndex = -1;
        self.moodName.stringValue = L(@"Custom");
    } else {
        self.moodPicker.selectedIndex = idx;
        // the voice has its own recording of this mood: the take is spoken from it, not shaped by the sliders
        BOOL own = [[self selectedVoice] workerSpecForMood:mood] != nil;
        self.moodName.stringValue = own ? [NSString stringWithFormat:L(@"%@ · own sample"), moods[idx][@"title"]] : moods[idx][@"title"];
    }
    self.moodName.textColor = OVColor(OVRoleAccent);
}

- (void)moodPicked:(OVSegmented *)c {
    if (c.selectedIndex < 0) return;
    NSArray<NSDictionary *> *moods = [OVSettings moods];
    if (c.selectedIndex >= (NSInteger)moods.count) {   // the last one: an emotion described in words
        NSString *words = AskName(L(@"How should it sound?"), L(@"Use"), [NSUserDefaults.standardUserDefaults stringForKey:@"moodWords"], L(@"In English: proud and solemn, slow"));
        if (words) {
            [OVSettings applyMood:@"neutral"];
            [NSUserDefaults.standardUserDefaults setObject:words forKey:@"moodWords"];
            [NSUserDefaults.standardUserDefaults setObject:@"words" forKey:@"styleMood"];
        }
        [self syncControls];
        [self refreshMood];
        return;
    }
    NSString *mood = moods[c.selectedIndex][@"id"];
    if ([[self selectedVoice] workerSpecForMood:mood]) {
        // the feeling comes from the voice's own recording of it: the sliders stay neutral so they don't add a second layer
        [OVSettings applyMood:@"neutral"];
        [NSUserDefaults.standardUserDefaults setObject:mood forKey:@"styleMood"];
    } else {
        [OVSettings applyMood:mood];
    }
    [self syncControls];
    [self textDidChange:[NSNotification notificationWithName:NSTextDidChangeNotification object:nil]];
}

- (void)resetStyle:(id)s {
    [OVSettings applyMood:@"neutral"];
    for (NSString *k in @[@"speed", @"styleVolume", @"voxCfg"]) [NSUserDefaults.standardUserDefaults removeObjectForKey:k];
    [self syncControls];
    [self textDidChange:[NSNotification notificationWithName:NSTextDidChangeNotification object:nil]];
}

#pragma mark Sounds between words

- (void)showSounds:(NSButton *)b {
    NSMenu *menu = [NSMenu new];
    NSArray *items = @[@[L(@"Laughter"), @"laughter"], @[L(@"Sigh"), @"sigh"], @[],
                       @[L(@"Surprise: “Ah!”"), @"surprise-ah"], @[L(@"Surprise: “Oh!”"), @"surprise-oh"],
                       @[L(@"Surprise: “Wow!”"), @"surprise-wa"], @[L(@"Surprise: “Yo!”"), @"surprise-yo"], @[],
                       @[L(@"Question: “Ah?”"), @"question-ah"], @[L(@"Question: “Oh?”"), @"question-oh"],
                       @[L(@"Question: “Eh?”"), @"question-ei"], @[L(@"Question: “Yi?”"), @"question-yi"],
                       @[L(@"Question: “Huh?” (English)"), @"question-en"], @[],
                       @[L(@"Agreement: “Uh-huh” (English)"), @"confirmation-en"], @[L(@"Displeasure: “Hmm…”"), @"dissatisfaction-hnn"]];
    // emotions hold until the next one; the word put into the text is in the language of the interface
    NSArray<NSArray<NSString *> *> *emotions = @[
        @[L(@"Anger"), L(@"angry")], @[L(@"Joy"), L(@"happy")], @[L(@"Sadness"), L(@"sad")], @[L(@"Fear"), L(@"scared")],
        @[L(@"Surprise"), L(@"surprised")], @[L(@"Sarcasm"), L(@"sarcastic")], @[L(@"Tenderness"), L(@"tender")],
        @[L(@"Delight"), L(@"excited")], @[L(@"Irritation"), L(@"irritated")], @[L(@"Seriousness"), L(@"serious")],
        @[L(@"Tiredness"), L(@"tired")], @[L(@"Whisper"), L(@"whisper")], @[L(@"As usual"), L(@"neutral")]];
    NSMenu *feel = [NSMenu new];
    for (NSArray<NSString *> *e in emotions) {
        NSMenuItem *mi = [feel addItemWithTitle:e[0] action:@selector(insertSound:) keyEquivalent:@""];
        mi.target = self;
        mi.representedObject = e[1];
    }
    [menu addItemWithTitle:L(@"Emotion of what follows") action:nil keyEquivalent:@""].submenu = feel;
    [menu addItem:NSMenuItem.separatorItem];
    for (NSArray *it in items) {
        if (!it.count) { [menu addItem:NSMenuItem.separatorItem]; continue; }
        NSMenuItem *mi = [menu addItemWithTitle:it[0] action:@selector(insertSound:) keyEquivalent:@""];
        mi.target = self;
        mi.representedObject = it[1];
    }
    [menu popUpMenuPositioningItem:nil atLocation:NSMakePoint(0, NSHeight(b.bounds) + 4) inView:b];
}

/// Puts a tag like [laughter] at the cursor: the model voices it as a sound.
- (void)insertSound:(NSMenuItem *)it {
    NSTextView *tv = self.editor;
    NSRange sel = tv.selectedRange;
    NSString *str = tv.string;
    BOOL spaceBefore = sel.location > 0 && ![NSCharacterSet.whitespaceAndNewlineCharacterSet characterIsMember:[str characterAtIndex:sel.location - 1]];
    NSString *tag = [NSString stringWithFormat:@"%@[%@] ", spaceBefore ? @" " : @"", it.representedObject];
    [tv insertText:tag replacementRange:sel];
    [self.view.window makeFirstResponder:tv];
}

#pragma mark Pauses

- (void)showPauses:(NSButton *)b {
    NSMenu *menu = [NSMenu new];
    for (NSNumber *s in @[@0.3, @0.5, @1, @1.5, @2, @3, @5]) {
        NSMenuItem *mi = [menu addItemWithTitle:[NSString stringWithFormat:L(@"%@ s of silence"), [NSNumberFormatter localizedStringFromNumber:s numberStyle:NSNumberFormatterDecimalStyle]]
                                         action:@selector(insertSound:) keyEquivalent:@""];
        mi.target = self;
        mi.representedObject = [NSString stringWithFormat:@"pause %@", s];
    }
    [menu popUpMenuPositioningItem:nil atLocation:NSMakePoint(0, NSHeight(b.bounds) + 4) inView:b];
}

/// The pause tags stand out in the text: they are instructions, not words.
- (void)highlightPauses {
    NSLayoutManager *lm = self.editor.layoutManager;
    NSString *t = self.editor.string;
    NSRange all = NSMakeRange(0, t.length);
    [lm removeTemporaryAttribute:NSForegroundColorAttributeName forCharacterRange:all];
    for (NSRegularExpression *tags in @[OVPauseRegex(), OVEmotionRegex()])
        for (NSTextCheckingResult *m in [tags matchesInString:t options:0 range:all])
            [lm addTemporaryAttribute:NSForegroundColorAttributeName value:OVColor(OVRoleAccent) forCharacterRange:m.range];
}

#pragma mark Tune popover (LoRA)

- (void)buildTunePopover {
    self.loraPopup = [OVPopup popup];
    self.loraPopup.target = self;
    self.loraPopup.action = @selector(loraPicked:);
    self.loraPopup.autoenablesItems = NO;
    self.loraPopup.toolTip = L(@"LoRA adapter on top of the model. The chosen adapter is downloaded automatically.");
    [self.loraPopup.widthAnchor constraintGreaterThanOrEqualToConstant:220].active = YES;
    NSButton *more = OVButtonHeight(OVGhostButton(L(@"All settings…"), nil, self, @selector(openSettings:)), 28);
    NSGridView *g = [NSGridView gridViewWithViews:@[
        @[OVLabel(L(@"LoRA"), 13, NSFontWeightSemibold, nil), self.loraPopup],
        @[[NSGridCell emptyContentView], more],
    ]];
    g.rowSpacing = 12;
    g.columnSpacing = 12;
    [g columnAtIndex:0].xPlacement = NSGridCellPlacementTrailing;
    NSViewController *vc = [NSViewController new];
    NSView *box = [NSView new];
    [box addSubview:g];
    OVPin(g, box, NSEdgeInsetsMake(16, 16, 14, 16));
    vc.view = box;
    self.tunePopover = [NSPopover new];
    self.tunePopover.contentViewController = vc;
    self.tunePopover.behavior = NSPopoverBehaviorTransient;
}

- (void)showTune:(NSButton *)b {
    if (self.tunePopover.shown) { [self.tunePopover close]; return; }
    [self.tunePopover showRelativeToRect:b.bounds ofView:b preferredEdge:NSRectEdgeMaxY];
}

- (void)openSettings:(id)s { [self.tunePopover close]; OVNavigate(@"settings"); }

#pragma mark State

- (void)syncControls {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    BOOL vox = [OVVox selected];
    NSInteger steps = [d integerForKey:vox ? @"voxSteps" : @"numStep"];
    self.quality.selectedIndex = vox ? (steps < 9 ? 0 : steps < 16 ? 1 : 2) : steps <= 20 ? 0 : steps <= 40 ? 1 : 2;
    self.quality.toolTip = vox ? L(@"Decoding steps: 6 / 10 / 20") : L(@"Decoding steps: 16 / 32 / 64");
    self.adaptCheck.state = [OVSettings adaptAccent] ? NSControlStateValueOn : NSControlStateValueOff;
    for (OVSliderRow *s in self.styleSliders) [s refresh];
    NSInteger fi = [self.formatPopup indexOfItemWithRepresentedObject:[OVSettings exportFormatId]];
    if (fi >= 0 && fi != self.formatPopup.indexOfSelectedItem) [self.formatPopup selectItemAtIndex:fi];
    [self refreshMood];
    NSString *how = [NSString stringWithFormat:@"%d %@ %@", [OVSettings adaptAccent], [d stringForKey:@"styleMood"], [d stringForKey:@"voxMode"]];
    if (![how isEqualToString:self.lastHow]) {   // the accent checkbox, the mood or VoxCPM2's mode: the voice hint depends on them
        self.lastHow = how;
        [self refreshVoiceHint];
    }
}

- (void)refreshState {
    OVRuntime *rt = [OVRuntime shared];
    OVModels *mm = [OVModels shared];
    BOOL vox = [OVVox selected];
    NSString *problem = nil;
    if (rt.state == OVRuntimeChecking || rt.state == OVRuntimeUnknown) problem = L(@"Looking for the OmniVoice engine…");
    else if (rt.state == OVRuntimeInstalling) problem = [NSString stringWithFormat:L(@"Installing the engine: %@"), rt.stepTitle];
    else if (rt.state != OVRuntimeReady) problem = L(@"The OmniVoice engine isn’t installed.");
    else if (MoreSelected()) problem = [self moreProblem];
    else if ([self missingDiskOfKind:vox ? OVModelVox : OVModelTTS]) problem = [self missingDiskOfKind:vox ? OVModelVox : OVModelTTS];
    else if (vox && !mm.voxModel) problem = L(@"VoxCPM2 is not downloaded yet (5 GB).");
    else if (!vox && !mm.ttsModel) problem = L(@"The OmniVoice model isn’t downloaded.");
    OVModel *lora = MoreSelected() ? nil : [mm loraSelectionOfKind:vox ? OVModelVoxLoRA : OVModelLoRA];
    if (!problem && lora && !lora.installed)
        problem = lora.downloading ? [NSString stringWithFormat:L(@"Downloading LoRA “%@” — %.0f%%"), lora.title, lora.progress * 100]
                                   : (lora.error ? [NSString stringWithFormat:L(@"LoRA “%@” isn’t downloaded: %@"), lora.title, lora.error] : [NSString stringWithFormat:L(@"LoRA “%@” isn’t downloaded"), lora.title]);
    BOOL edge = self.edge.selected;
    if (edge) problem = self.edge.problem;   // Edge has its own reasons (engine, Offline mode, voice list)
    self.bannerCard.hidden = problem == nil || edge;
    self.banner.stringValue = problem ?: @"";
    self.banner.toolTip = problem;
    BOOL busy = edge ? self.edge.busy : self.job.active;   // a busy engine only queues the next take, so it does not disable the button
    self.synthButton.enabled = !busy && !self.exporting && problem == nil;
    self.batchButton.enabled = self.synthButton.enabled;
    self.stopButton.hidden = !busy && !OVLivePlayer.shared.playing;   // the end of a live take sounds after its task is over
    self.progress.hidden = !busy && self.progress.doubleValue <= 0;
    // a ghost pill cannot be tinted, so an active adapter is shown by name
    self.tuneButton.title = lora ? [NSString stringWithFormat:L(@"LoRA · %@"), lora.title.length > 16 ? [[lora.title substringToIndex:15] stringByAppendingString:@"…"] : lora.title] : L(@"LoRA");
    self.tuneButton.toolTip = lora ? [NSString stringWithFormat:L(@"LoRA “%@” is on. LoRA and accent removal"), lora.title] : L(@"LoRA and accent removal");
    [self refreshMemory];
    [self refreshEdgeLayout:problem];
    [self refreshEngine];

    OVModel *asrDl = nil;
    for (OVModel *m in [mm modelsOfKind:OVModelASR]) if (m.downloading) asrDl = m;
    BOOL on = self.improveSwitch.on;
    self.improveHint.stringValue = !on ? L(@"checks every phrase") :
        asrDl ? [NSString stringWithFormat:L(@"downloading Whisper — %.0f%%"), asrDl.progress * 100] :
        mm.asrModel ? [NSString stringWithFormat:L(@"%ld takes per phrase, best kept"), (long)[NSUserDefaults.standardUserDefaults integerForKey:@"improveAttempts"]] :
                      L(@"downloads Whisper when needed");
    [self refreshVoiceHint];
    [self refreshModelHint];
}

/// The disk of the model, when none of this kind is here and one was last seen on a disk that is away.
- (nullable NSString *)missingDiskOfKind:(OVModelKind)kind {
    OVModels *mm = [OVModels shared];
    if (kind == OVModelVox ? mm.voxModel != nil : mm.ttsModel != nil) return nil;
    for (OVModel *m in [mm modelsOfKind:kind])
        if (m.missingVolume) return [NSString stringWithFormat:L(@"The model is on disk %@, which isn’t connected"), m.missingVolume];
    return nil;
}

- (nullable NSString *)moreProblem {
    OVModels *mm = [OVModels shared];
    if (mm.moreModel) return nil;
    OVModel *m = mm.moreSelection;
    if (m.downloading) return [NSString stringWithFormat:L(@"Downloading %@ — %.0f%%"), m.title, m.progress * 100];
    if (m.missingVolume) return [NSString stringWithFormat:L(@"The model is on disk %@, which isn’t connected"), m.missingVolume];
    if (m.error) return [NSString stringWithFormat:L(@"%@ isn’t downloaded: %@"), m.title, m.error];
    return L(@"No model for this engine is downloaded yet.");
}

/// The catalog entry of the chosen engine.
- (nullable NSDictionary *)engineEntry {
    OVModels *mm = [OVModels shared];
    NSString *identifier = MoreSelected() ? (mm.moreModel ?: mm.moreSelection).catalogId : [OVVox selected] ? @"voxcpm2" : @"omnivoice";
    return identifier ? [OVCatalog modelWithId:identifier] : nil;
}

- (NSSet<NSString *> *)downloadedIds {
    NSMutableSet *ids = [NSMutableSet set];
    for (OVModel *m in [OVModels shared].all) if (m.installed && m.catalogId) [ids addObject:m.catalogId];
    return ids;
}

- (NSArray<NSDictionary *> *)modelsForTextLanguage {
    NSString *language = [self textLanguage];
    if (!language) return @[];
    return [OVCatalog modelsForLanguage:language installed:[self downloadedIds]
                                 memory:NSProcessInfo.processInfo.physicalMemory / 1073741824.0 models:[OVCatalog entries]] ?: @[];
}

/// Shown when no downloaded model knows the language of the text, or the chosen one doesn't and another does.
- (void)refreshModelHint {
    NSString *text = [self.editor.string stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    NSString *language = text.length ? [self textLanguage] : nil;
    NSArray<NSDictionary *> *knowers = language && !self.edge.selected ? [self modelsForTextLanguage] : @[];
    NSSet *here = [self downloadedIds];
    BOOL downloaded = NO;
    for (NSDictionary *m in knowers) if ([here containsObject:m[@"id"]]) downloaded = YES;
    NSDictionary *current = [self engineEntry];
    BOOL knows = current && [OVCatalog model:current knows:language ?: @""];
    BOOL show = knowers.count && (!downloaded || !knows);
    self.modelRow.hidden = !show;
    if (!show) return;
    self.modelText.stringValue = [NSString stringWithFormat:L(@"Text in %@. What should speak it?"), [OVLocale spokenLanguage:language]];
    self.modelButton.title = downloaded ? L(@"Switch") : L(@"Choose a model");
}

- (void)fillModelMenu:(NSMenu *)menu {
    [menu removeAllItems];
    NSSet *here = [self downloadedIds];
    for (NSDictionary *entry in [self modelsForTextLanguage]) {
        if (menu.numberOfItems) [menu addItem:NSMenuItem.separatorItem];
        NSMenuItem *it = [menu addItemWithTitle:entry[@"title"] action:@selector(pickModel:) keyEquivalent:@""];
        it.target = self;
        it.representedObject = entry[@"id"];
        it.attributedTitle = ModelMenuTitle(entry, [here containsObject:entry[@"id"]]);
    }
}

/// Choosing = downloading it (when needed) and making it the engine.
- (void)pickModel:(NSMenuItem *)it {
    OVModels *mm = [OVModels shared];
    NSDictionary *entry = [OVCatalog modelWithId:it.representedObject];
    OVModel *m = [mm modelForCatalogId:it.representedObject];
    if (!entry || !m) return;
    if (!m.installed && m.missingVolume) {
        self.status.stringValue = [NSString stringWithFormat:L(@"The model is on disk %@, which isn’t connected"), m.missingVolume];
        return;
    }
    [NSUserDefaults.standardUserDefaults setObject:entry[@"family"] forKey:@"speechEngine"];
    if (!m.installed) [mm download:m];
    [mm select:m];
    [self.edge refresh];
    [self refreshState];
}

/// "Engine 1.3 GB · peak 2.1 · free 2.7 GB" — live while the engine runs.
- (void)refreshMemory {
    OVWorker *w = [OVWorker shared];
    unsigned long long avail = w.availableMemory ?: [OVMemory availableBytes];
    NSString *free = [NSString stringWithFormat:L(@"free %@"), [OVMemory format:avail]];
    if (w.engineFootprint > 50 * 1024 * 1024) {
        NSString *peak = w.busy && w.peakFootprint > w.engineFootprint ? [NSString stringWithFormat:L(@" · peak %@"), [OVMemory format:w.peakFootprint]] : @"";
        self.memoryLabel.stringValue = [NSString stringWithFormat:L(@"engine %@%@ · %@"), [OVMemory format:w.engineFootprint], peak, free];
    } else {
        self.memoryLabel.stringValue = [NSString stringWithFormat:L(@"engine idle · %@"), free];
    }
    self.memoryLabel.textColor = OVColor(avail < 1024ULL * 1024 * 1024 ? OVRoleWarn : OVRoleMuted);
}

- (void)improveToggled:(OVSwitch *)s {
    BOOL on = s.on;
    [NSUserDefaults.standardUserDefaults setBool:on forKey:@"improve"];
    if (on) [[OVModels shared] whenASRReady:^(OVModel *asr, NSString *err) { [self refreshState]; }]; // fetch Whisper right away
    [self refreshState];
}

- (void)reloadLoRAs {
    OVModels *mm = [OVModels shared];
    [self.loraPopup removeAllItems];
    NSMenu *menu = self.loraPopup.menu;
    [menu addItemWithTitle:L(@"No LoRA") action:nil keyEquivalent:@""].representedObject = @"";
    OVModelKind kind = [OVVox selected] ? OVModelVoxLoRA : OVModelLoRA;
    OVModel *chosen = [mm loraSelectionOfKind:kind];
    NSArray *loras = [mm modelsOfKind:kind];
    if (loras.count) [menu addItem:NSMenuItem.separatorItem];
    for (OVModel *m in loras) {
        NSString *title = m.installed ? m.title : m.downloading ? [NSString stringWithFormat:@"%@ (%.0f%%)", m.title, m.progress * 100]
                                                                : [NSString stringWithFormat:L(@"%@ (download)"), m.title];
        [menu addItemWithTitle:title action:nil keyEquivalent:@""].representedObject = m.repo;
    }
    [menu addItem:NSMenuItem.separatorItem];
    if (kind == OVModelVoxLoRA) [menu addItemWithTitle:L(@"Train a voice…") action:nil keyEquivalent:@""].representedObject = @"__train__";
    else [menu addItemWithTitle:L(@"Find LoRA on Hugging Face…") action:nil keyEquivalent:@""].representedObject = @"__find__";
    NSInteger idx = chosen ? [self.loraPopup indexOfItemWithRepresentedObject:chosen.repo] : 0;
    [self.loraPopup selectItemAtIndex:MAX(0, idx)];
}

- (void)loraPicked:(NSPopUpButton *)p {
    NSString *rep = p.selectedItem.representedObject;
    if ([rep isEqualToString:@"__find__"]) { [self reloadLoRAs]; [self.tunePopover close]; OVNavigate(@"models"); return; }
    if ([rep isEqualToString:@"__train__"]) { [self reloadLoRAs]; [self.tunePopover close]; OVNavigate(@"training"); return; }
    if (rep.length) [[OVModels shared] selectLoRA:[[OVModels shared] modelForRepo:rep]];
    else [[OVModels shared] clearLoRAOfKind:[OVVox selected] ? OVModelVoxLoRA : OVModelLoRA];
    if (![OVWorker shared].busy) [[OVWorker shared] stop]; // next synthesis loads the new combination
}

- (OVVoice *)selectedVoice {
    return [[OVVoices shared] voiceWithId:self.voicePopup.selectedItem.representedObject ?: @""];
}

- (void)reloadVoices {
    NSString *sel = [NSUserDefaults.standardUserDefaults stringForKey:@"voice"];
    [self.voicePopup removeAllItems];
    NSMenu *menu = self.voicePopup.menu;
    BOOL vox = [OVVox selected], more = MoreSelected();
    for (OVVoice *v in [OVVoices shared].all) {
        BOOL ready = v.ready || ((vox || more) && [OVVox canUse:v]);
        NSMenuItem *it = [menu addItemWithTitle:ready ? v.name : [NSString stringWithFormat:L(@"%@ (not ready)"), v.name] action:nil keyEquivalent:@""];
        it.representedObject = v.identifier;
        it.enabled = ready;
    }
    if (menu.numberOfItems) [menu addItem:NSMenuItem.separatorItem];
    if (!more)   // the other models only copy a voice
        [menu addItemWithTitle:vox ? L(@"New voice from a description") : L(@"No cloning (model’s own voice)") action:nil keyEquivalent:@""].representedObject = kAutoVoice;
    [menu addItem:NSMenuItem.separatorItem];
    NSMenuItem *add = [menu addItemWithTitle:L(@"Clone new voice…") action:nil keyEquivalent:@""];
    add.representedObject = @"__new__";
    add.image = [NSImage imageWithSystemSymbolName:@"plus" accessibilityDescription:nil];

    NSInteger idx = [self.voicePopup indexOfItemWithRepresentedObject:sel];
    if (idx < 0 || ![[self.voicePopup itemAtIndex:idx] isEnabled]) {
        idx = -1;
        for (NSInteger i = 0; i < self.voicePopup.numberOfItems; i++)
            if ([self.voicePopup itemAtIndex:i].isEnabled && [self.voicePopup itemAtIndex:i].representedObject) { idx = i; break; }
    }
    if (idx >= 0) [self.voicePopup selectItemAtIndex:idx];
    [self refreshVoiceHint];
    if (self.moodName) [self refreshMood];
}

/// The controls that differ between the two engines of this Mac.
- (void)refreshEngine {
    BOOL vox = [OVVox selected], edge = self.edge.selected, more = MoreSelected();
    NSString *engine = vox ? @"voxcpm2" : edge ? @"edge" : more ? @"more" : @"omnivoice";
    self.moreControls.hidden = !more;
    self.omniBlock.hidden = edge || more;
    self.improveBox.hidden = edge || more;
    self.tuneButton.hidden = more;
    NSDictionary *entry = more ? [self engineEntry] : nil;
    self.moreEmotion.hidden = ![entry[@"does"] containsObject:@"emotion"];
    if (more) { [self.moreSpeed refresh]; [self.moreEmotion refresh]; }
    self.vox.view.hidden = !vox;   // OmniVoice without cloning shows its description part too (refreshVoiceHint)
    self.engineHint.stringValue = vox ? L(@"Says it the way you describe, invents voices, 48 kHz. 30 languages, for Macs with 16 GB; the 8-bit model for 8 GB.")
        : edge ? L(@"Microsoft’s ready-made voices. The text goes to their servers.")
        : more ? (entry ? [NSString stringWithFormat:@"%@ %@", L(entry[@"strong"]), L(entry[@"weak"])] : @"") : L(@"Clones a voice and speaks 600+ languages.");
    if ([engine isEqualToString:self.shownEngine]) return;
    self.shownEngine = engine;
    if (!more && !edge) { [self.speedRow refresh]; }
    [OVLivePlayer.shared stop];
    [self reloadVoices];
    [self reloadLoRAs];
    [self syncControls];
}

/// VoxCPM2: the same line about the voice; no pronunciation training, and only its 30 languages.
- (void)refreshVoxHint:(OVVoice *)v {
    NSString *text = [self textLanguage];
    BOOL unknown = text && ![[OVVox languages] containsObject:text];
    if (unknown) [self showVoiceLine:[NSString stringWithFormat:L(@"VoxCPM2 was not taught %@: it will sound wrong. OmniVoice speaks it well."), [OVLocale nameForLanguage:text]] warn:YES download:NO];
    else if (!v) [self showVoiceLine:L(@"VoxCPM2 creates it from your words") warn:NO download:NO];
    else [self showLanguagesOfVoice:v narratorOnly:YES];
    self.voiceHint.toolTip = unknown ? self.voiceHint.stringValue : nil;
    self.designRow.hidden = YES;
    self.pronRow.hidden = YES;
    self.moodBlock.hidden = [self.vox hidesMoodForVoice:v];
    [self.vox refreshForVoice:v];
}

/// Avatar, sample button and what the voice will do with the text's language.
- (void)refreshVoiceHint {
    OVVoice *v = [self selectedVoice];
    [self.avatar setName:v.name];
    self.sampleButton.hidden = v == nil;
    if ([OVVox selected]) { [self refreshVoxHint:v]; return; }
    if (MoreSelected() && !self.edge.selected) {
        [self showVoiceLine:v ? L(@"The model copies this voice from its sample") : L(@"Clone a voice on the Voices page first") warn:v == nil download:NO];
        self.voiceHint.toolTip = nil;
        self.vox.view.hidden = YES;
        self.designRow.hidden = YES;
        self.pronRow.hidden = YES;
        return;
    }
    self.moodBlock.hidden = NO;
    self.voiceHint.toolTip = nil;
    if (v) [self showLanguagesOfVoice:v narratorOnly:NO];
    else [self showVoiceLine:L(@"Built-in voice of the model") warn:NO download:NO];
    BOOL described = !v && !self.edge.selected && [OVModels shared].voxModel != nil;
    self.vox.view.hidden = !described;
    if (described) [self.vox refreshDescribedOnly];
    // voice design tags only work for the model’s own voice
    self.designRow.hidden = v != nil || (described && [OVVox designDescription].length);
    [self refreshPronunciation];
}

/// "Voice recorded in Russian. This text will be spoken in English in your voice." — the same for both engines.
/// narratorOnly: VoxCPM2 speaks through a narrator only in the languages that ship one (OmniVoice also designs one).
- (void)showLanguagesOfVoice:(OVVoice *)v narratorOnly:(BOOL)narratorOnly {
    NSString *from = v.language, *to = [self textLanguage];   // the request goes by the same language (adaptsToLanguage:)
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    BOOL direct = narratorOnly && [[d stringForKey:@"voxMode"] isEqualToString:@"ultimate"];
    OVNativeAccent *seedvc = [OVNativeAccent shared];
    BOOL narrated = !narratorOnly || (to && [NSBundle.mainBundle pathForResource:[to stringByAppendingString:@"-m"] ofType:@"wav" inDirectory:@"py/narrators"]);
    OVAccentLine line = OVAccentLineFor(from, to, v.accented, !narratorOnly && to && [v trainingInfo:to][@"trained"], seedvc.installed, [OVSettings adaptAccent], narrated, direct);
    NSString *recorded = from ? [NSString stringWithFormat:L(@"Voice recorded in %@."), [OVLocale spokenLanguage:from]]
                              : [NSString stringWithFormat:L(@"%@ recording"), OVFormatDuration(v.seconds)];
    NSString *say = recorded;
    if (line == OVAccentLineInVoice)
        say = [NSString stringWithFormat:L(@"%@ This text will be spoken in %@ in your voice."), recorded, [OVLocale spokenLanguage:to]];
    else if (line == OVAccentLineOff)
        say = [NSString stringWithFormat:L(@"%@ This text will be spoken in %@ in your voice, with your accent."), recorded, [OVLocale spokenLanguage:to]];
    else if (line == OVAccentLineKeeps)
        say = [NSString stringWithFormat:L(@"%@ This text will be spoken in %@. The original accent stays in this mode."), recorded, [OVLocale spokenLanguage:to]];
    else if (line == OVAccentLineDownload) {
        say = [NSString stringWithFormat:L(@"%@ This text will be spoken in %@. Until then the original accent stays."), recorded, [OVLocale spokenLanguage:to]];
        if (seedvc.installing)
            say = [say stringByAppendingFormat:@"\n%@", [NSString stringWithFormat:L(@"Downloading: %.0f%% · %@"), seedvc.progress * 100, seedvc.step]];
        else if ([OVNetwork decisionFor:OVNetModelDownload] == OVNetBlockedOffline)
            say = [say stringByAppendingFormat:@"\n%@", L(@"Offline mode is on. Turn it off in Settings to download it.")];
        else if (seedvc.error)
            say = [say stringByAppendingFormat:@"\n%@", [NSString stringWithFormat:L(@"Couldn’t download: %@"), seedvc.error]];
        [self showVoiceLine:say warn:YES download:!seedvc.installing && [OVNetwork decisionFor:OVNetModelDownload] != OVNetBlockedOffline];
        return;
    }
    [self showVoiceLine:say warn:NO download:NO];
    // the switch stands where it changes something: another language (or an accented sample), not learned by training
    BOOL trained = !narratorOnly && to && [v trainingInfo:to][@"trained"];
    self.adaptCheck.hidden = !(from && to && (![from isEqualToString:to] || v.accented) && !direct && !trained && narrated && seedvc.installed);
}

- (void)showVoiceLine:(NSString *)text warn:(BOOL)warn download:(BOOL)download {
    self.voiceHint.stringValue = text;
    self.voiceHint.textColor = OVColor(warn ? OVRoleWarn : OVRoleMuted);
    self.accentDownload.hidden = !download;
    self.adaptCheck.hidden = YES;
}

- (void)downloadAccent:(id)s { [[OVNativeAccent shared] install]; }

/// "Pronunciation · English — 72% · likeness 66%": the last numbers measured for this voice and language.
- (void)refreshPronunciation {
    OVVoice *v = [self selectedVoice];
    NSString *lang = [self textLanguage] ?: v.language;
    self.pronRow.hidden = !v.ready || !lang.length;
    if (self.pronRow.hidden) return;
    NSDictionary *info = [v trainingInfo:lang];
    NSDictionary *now = info[@"trained"] ?: info[@"original"];
    self.pronLabel.stringValue = [NSString stringWithFormat:L(@"Pronunciation · %@"), [OVLocale nameForLanguage:lang]];
    self.pronDetail.stringValue = now ? [NSString stringWithFormat:L(@"%.0f%% · likeness %.0f%%%@"), [now[@"pronunciation"] doubleValue] * 100,
                                         [now[@"likeness"] doubleValue] * 100, info[@"trained"] ? L(@" · trained") : @""]
                                      : L(@"not trained yet");
    self.pronButton.title = info[@"trained"] ? L(@"Retrain…") : L(@"Train…");
}

- (void)showTraining:(id)s {
    OVVoice *v = [self selectedVoice];
    if (!v) return;
    [OVTrainSheet showForVoice:v language:[self textLanguage] ?: v.language text:self.editor.string window:self.view.window];
}

/// Language the text will be spoken in; nil while there is nothing to go by (empty editor, auto-detect).
- (nullable NSString *)textLanguage {
    NSString *text = [self.editor.string stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if (!text.length && [[OVLocale speechLanguageSetting] isEqualToString:@"auto"]) return nil;
    return [OVLocale speechLanguageForText:text];
}

- (void)voicePicked:(NSPopUpButton *)p {
    NSString *rep = p.selectedItem.representedObject;
    if ([rep isEqualToString:@"__new__"]) {
        [self reloadVoices];
        OVNavigate(@"voices");
        return;
    }
    [NSUserDefaults.standardUserDefaults setObject:rep forKey:@"voice"];
    [self refreshVoiceHint];
    [self refreshState];   // a new voice for the same text: Speak must be ready at once
    [self refreshMood];    // its own mood samples, if any
}

- (void)playSample:(id)s {
    OVVoice *v = [self selectedVoice];
    if (v) [[OVPlayer shared] toggle:v.referencePath];
}

- (void)qualityPicked:(OVSegmented *)s {
    if (s.selectedIndex < 0) return;
    BOOL vox = [OVVox selected];
    NSNumber *steps = (vox ? @[@6, @10, @20] : @[@16, @32, @64])[(NSUInteger)MIN(2, s.selectedIndex)];
    [NSUserDefaults.standardUserDefaults setObject:steps forKey:vox ? @"voxSteps" : @"numStep"];
}

- (void)buildLanguageMenu {
    [self.langPopup removeAllItems];
    NSMenu *menu = self.langPopup.menu;
    [menu addItemWithTitle:L(@"Auto-detect") action:nil keyEquivalent:@""].representedObject = @"auto";
    [menu addItem:NSMenuItem.separatorItem];
    NSArray *pinned = [OVLocale pinnedSpeechLanguages];
    for (NSString *c in pinned) [menu addItemWithTitle:[OVLocale nameForLanguage:c] action:nil keyEquivalent:@""].representedObject = c;
    [menu addItem:NSMenuItem.separatorItem];
    for (NSString *c in [OVLocale speechLanguages])
        if (![pinned containsObject:c]) [menu addItemWithTitle:[OVLocale nameForLanguage:c] action:nil keyEquivalent:@""].representedObject = c;
    NSInteger i = [self.langPopup indexOfItemWithRepresentedObject:[OVLocale speechLanguageSetting]];
    [self.langPopup selectItemAtIndex:MAX(0, i)];
    [self refreshDetectedLanguage];
}

- (void)languagePicked:(NSPopUpButton *)p {
    [NSUserDefaults.standardUserDefaults setObject:p.selectedItem.representedObject forKey:@"language"];
    [self refreshDetectedLanguage];
    [self refreshVoiceHint];
}

/// "Auto-detect" shows the language it currently hears in the text.
- (void)refreshDetectedLanguage {
    NSMenuItem *autoItem = [self.langPopup itemAtIndex:0];
    NSString *code = [OVLocale detectLanguage:self.editor.string ?: @""];
    autoItem.title = code ? [NSString stringWithFormat:L(@"Auto · %@"), [OVLocale nameForLanguage:code]] : L(@"Auto-detect");
    BOOL isAuto = [[OVLocale speechLanguageSetting] isEqualToString:@"auto"];
    self.detectedHint.stringValue = !isAuto ? L(@"Language chosen by hand")
        : code ? [NSString stringWithFormat:L(@"Detected in the text: %@"), [OVLocale nameForLanguage:code]] : L(@"Recognized from the text as you type");
    self.langPopup.toolTip = [NSString stringWithFormat:@"%@\n%@", self.detectedHint.stringValue, L(@"Speech language. Auto-detect recognizes it from the text.")];
    if (self.langPopup.indexOfSelectedItem == 0) [self.langPopup synchronizeTitleAndSelectedItem];
    [self refreshVoiceHint];
    [self refreshModelHint];
}

- (void)openText:(NSNotification *)n {
    [self.editor insertText:n.object replacementRange:NSMakeRange(0, self.editor.string.length)];
}

- (void)textDidChange:(NSNotification *)n {
    [NSObject cancelPreviousPerformRequestsWithTarget:self selector:@selector(refreshDetectedLanguage) object:nil];
    [self performSelector:@selector(refreshDetectedLanguage) withObject:nil afterDelay:0.4];
    NSString *t = self.editor.string;
    [NSUserDefaults.standardUserDefaults setObject:t forKey:@"draftText"];
    [self highlightPauses];
    NSUInteger chars = OVStripPauses([t stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet]).length;
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    double sec = chars / 14.0 / MAX(0.5, [d doubleForKey:@"speed"] * (1 + 0.1 * [d doubleForKey:@"styleEnergy"]));
    self.counter.stringValue = chars ? [NSString stringWithFormat:L(@"%lu chars · about %@ of speech"), (unsigned long)chars, OVFormatDuration(sec + OVPauseSeconds(t))] : @"";
}

#pragma mark Stress marks

static BOOL IsVowel(unichar c) {
    return [@"аеєиіїоуюяыэёАЕЄИІЇОУЮЯЫЭЁaeiouyAEIOUY" rangeOfString:[NSString stringWithCharacters:&c length:1]].location != NSNotFound;
}

/// Adds U+0301 after the selected vowel (or the vowel before the cursor); removes it if it is already there.
- (void)toggleStress:(id)sender {
    NSTextView *tv = self.editor;
    NSString *str = tv.string;
    NSRange sel = tv.selectedRange;
    NSInteger pos = sel.length ? (NSInteger)NSMaxRange(sel) - 1 : (NSInteger)sel.location - 1;
    if (pos >= 0 && pos < (NSInteger)str.length && [str characterAtIndex:pos] == 0x0301) pos--;  // cursor after the mark
    if (pos < 0 || pos >= (NSInteger)str.length || !IsVowel([str characterAtIndex:pos])) {
        self.status.stringValue = L(@"Select a vowel (or put the cursor right after it) to mark the stress");
        NSBeep();
        return;
    }
    NSUInteger after = pos + 1;
    BOOL has = after < str.length && [str characterAtIndex:after] == 0x0301;
    NSRange target = has ? NSMakeRange(after, 1) : NSMakeRange(after, 0);
    NSString *replacement = has ? @"" : @"\u0301";
    if (![tv shouldChangeTextInRange:target replacementString:replacement]) return;
    [tv.textStorage replaceCharactersInRange:target withString:replacement];
    [tv didChangeText];
    tv.selectedRange = NSMakeRange(after + replacement.length, 0);
    [self.view.window makeFirstResponder:tv];
    if (!has) {
        self.status.stringValue = self.improveSwitch.on
            ? L(@"Stress marked: of this phrase’s takes, the one that stresses it will be kept")
            : L(@"Stress marked. It counts only with Auto-improve on, which picks the take that stresses it — the model itself ignores marks");
    }
}

#pragma mark Presets

- (nullable OVPreset *)selectedPreset {
    for (OVPreset *p in [OVPresets shared].all) if ([p.identifier isEqualToString:self.presetId ?: @""]) return p;
    return nil;
}

- (void)reloadPresets {
    [self.presetPopup removeAllItems];
    [self.presetPopup addItemWithTitle:L(@"No preset")];
    for (OVPreset *p in [OVPresets shared].all) {
        [self.presetPopup addItemWithTitle:p.name];
        self.presetPopup.lastItem.representedObject = p.identifier;
    }
    NSInteger i = self.presetId ? [self.presetPopup indexOfItemWithRepresentedObject:self.presetId] : 0;
    if (i < 0) { i = 0; self.presetId = nil; }
    [self.presetPopup selectItemAtIndex:i];
    self.presetRename.enabled = self.presetDelete.enabled = i > 0;
}

/// Style, format (when the preset has one) and effects chain, the formants included.
- (void)applyPreset:(OVPreset *)p {
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    if (p.style.count) [OVSettings applyStyle:p.style];
    if (p.formatId.length) {
        [d setObject:p.formatId forKey:@"exportFormat"];
        [d setInteger:p.quality forKey:@"exportQuality"];
    }
    NSMutableArray *chain = [p.chain mutableCopy] ?: [NSMutableArray array];
    BOOL hasFormant = NO;
    for (NSDictionary *e in chain) if ([e[@"type"] isEqualToString:@"formant"]) hasFormant = YES;
    if (!hasFormant && fabs(p.formant - 1.0) > 0.001) [chain addObject:@{@"type": @"formant", @"on": @YES, @"params": @{@"ratio": @(p.formant)}}];
    self.effects.chain = chain;
    [d setObject:self.effects.chain forKey:@"effectsChain"];
    [self syncControls];
    [self textDidChange:[NSNotification notificationWithName:NSTextDidChangeNotification object:nil]];
}

- (void)presetPicked:(NSPopUpButton *)pop {
    self.presetId = pop.selectedItem.representedObject;
    self.presetRename.enabled = self.presetDelete.enabled = self.presetId != nil;
    OVPreset *p = [self selectedPreset];
    if (p) [self applyPreset:p];
}

- (void)presetSave:(id)s {
    NSString *name = AskName(L(@"Save the current settings as a preset"), L(@"Save"), nil, L(@"Name"));
    if (!name) return;
    OVPreset *p = [OVPreset new];
    p.name = name;
    p.style = [OVSettings currentStyle];
    p.formatId = [OVSettings exportFormatId];
    p.quality = [OVSettings exportQuality];
    p.chain = self.effects.activeChain;
    p.formant = 1.0;
    for (NSDictionary *e in p.chain)
        if ([e[@"type"] isEqualToString:@"formant"]) p.formant = [e[@"params"][@"ratio"] doubleValue] ?: 1.0;
    OVPreset *saved = [[OVPresets shared] add:p];
    if (!saved) return;
    self.presetId = saved.identifier;
    [self reloadPresets];
}

- (void)presetRename:(id)s {
    OVPreset *p = [self selectedPreset];
    if (!p) return;
    NSString *name = AskName(L(@"Rename the preset"), L(@"Rename"), p.name, L(@"Name"));
    if (name) [[OVPresets shared] rename:p to:name];
}

- (void)presetDelete:(id)s {
    OVPreset *p = [self selectedPreset];
    if (!p) return;
    NSAlert *a = [NSAlert new];
    a.messageText = [NSString stringWithFormat:L(@"Delete the preset “%@”?"), p.name];
    a.informativeText = L(@"The voice style and the effects stay as they are now.");
    [a addButtonWithTitle:L(@"Delete")];
    [a addButtonWithTitle:L(@"Cancel")];
    if ([a runModal] != NSAlertFirstButtonReturn) return;
    self.presetId = nil;
    [[OVPresets shared] remove:p];
}

- (void)presetImport:(id)s {
    NSOpenPanel *panel = [NSOpenPanel openPanel];
    panel.allowedContentTypes = @[UTTypeJSON];
    panel.message = L(@"Choose a preset exported from Clone’n’Speak");
    if ([panel runModal] != NSModalResponseOK || !panel.URL) return;
    NSData *data = [NSData dataWithContentsOfFile:panel.URL.path];
    __weak typeof(self) w = self;
    [[OVPresets shared] importData:data ?: [NSData data] completion:^(OVPreset *preset, NSArray<NSString *> *warnings, NSString *error) {
        if (!preset) { w.status.stringValue = error ?: L(@"This is not a preset file."); return; }
        OVPreset *saved = [[OVPresets shared] add:preset];
        if (!saved) return;
        w.presetId = saved.identifier;
        [w reloadPresets];
        w.status.stringValue = warnings.count ? [NSString stringWithFormat:L(@"Preset imported. %@"), [warnings componentsJoinedByString:@" "]]
                                              : L(@"Preset imported");
        [w applyPreset:saved];
    }];
}

- (void)presetExport:(id)s {
    OVPreset *p = [self selectedPreset];
    if (!p) { self.status.stringValue = L(@"Pick a preset to export"); return; }
    NSSavePanel *panel = [NSSavePanel savePanel];
    panel.allowedContentTypes = @[UTTypeJSON];
    NSString *safe = [[p.name componentsSeparatedByCharactersInSet:[NSCharacterSet characterSetWithCharactersInString:@"/:"]] componentsJoinedByString:@"-"];
    panel.nameFieldStringValue = [safe stringByAppendingPathExtension:@"json"];
    if ([panel runModal] != NSModalResponseOK || !panel.URL) return;
    NSError *err = nil;
    if (![[[OVPresets shared] exportData:p] writeToURL:panel.URL options:NSDataWritingAtomic error:&err])
        self.status.stringValue = err.localizedDescription ?: L(@"The preset could not be saved");
}

#pragma mark Export format

- (void)loudnessPicked:(NSPopUpButton *)pop {
    [NSUserDefaults.standardUserDefaults setObject:pop.selectedItem.representedObject forKey:@"fileLoudness"];
}

- (void)formatPicked:(NSPopUpButton *)pop {
    NSString *fid = pop.selectedItem.representedObject;
    if (!fid) return;
    [NSUserDefaults.standardUserDefaults setObject:fid forKey:@"exportFormat"];
    if (![fid isEqualToString:@"wav"]) [NSUserDefaults.standardUserDefaults setInteger:-1 forKey:@"exportQuality"];
}

/// A recording in the chosen format, wherever the user says: the last one here, any other from its "…" menu.
- (void)saveAs:(id)s {
    OVGeneration *g = [self shownTake];
    if (!g) { self.status.stringValue = L(@"Make a recording first"); return; }
    [self saveTake:g];
}

- (void)saveTake:(OVGeneration *)g {
    NSString *fid = self.formatPopup.selectedItem.representedObject ?: @"wav";
    OVExportFormat fmt = [OVExport formatForIdentifier:fid];
    NSSavePanel *panel = [NSSavePanel savePanel];
    NSString *ext = [fid isEqualToString:@"alac"] ? @"m4a" : fid;
    UTType *type = ext.length ? [UTType typeWithFilenameExtension:ext] : nil;
    if (type) panel.allowedContentTypes = @[type];
    panel.nameFieldStringValue = [g.path.lastPathComponent.stringByDeletingPathExtension stringByAppendingPathExtension:ext ?: @"wav"];
    panel.message = [NSString stringWithFormat:L(@"Save as %@"), fid.uppercaseString];
    if ([panel runModal] != NSModalResponseOK || !panel.URL) return;
    NSString *dst = panel.URL.path.stringByDeletingPathExtension, *src = g.path;
    // the panel already asked about overwriting; OVExport never overwrites ("name 2"), so the confirmed target goes to the Trash first
    if ([NSFileManager.defaultManager fileExistsAtPath:panel.URL.path]) [NSFileManager.defaultManager trashItemAtURL:panel.URL resultingItemURL:nil error:nil];
    NSInteger quality = [OVSettings exportQuality];
    self.status.stringValue = [NSString stringWithFormat:L(@"Saving as %@…"), fid.uppercaseString];
    __weak typeof(self) w = self;
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSError *err = nil;
        NSString *out = [OVExport exportFile:src to:dst format:fmt quality:quality error:&err];
        dispatch_async(dispatch_get_main_queue(), ^{
            if (!out) { w.status.stringValue = err.localizedDescription ?: L(@"unknown error"); return; }
            w.status.stringValue = [NSString stringWithFormat:L(@"Saved: %@"), out.lastPathComponent];
            [NSWorkspace.sharedWorkspace activateFileViewerSelectingURLs:@[[NSURL fileURLWithPath:out]]];
        });
    });
}

- (nullable OVGeneration *)shownTake {
    return (self.lastResultPath ? [self generationForPath:self.lastResultPath] : nil) ?: [OVHistory shared].all.firstObject;
}

- (BOOL)allows:(SEL)action {
    if (action == @selector(synthesize:))
        return self.synthButton.enabled && [self.editor.string stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet].length;
    if (action == @selector(stop:)) return !self.stopButton.hidden;
    if (action == @selector(playShownTake:) && !self.stopButton.hidden) return NO;   // an older take must not cut a live one
    return [self shownTake] != nil;
}

- (void)showSubtitles:(id)s {
    OVGeneration *g = [self shownTake];
    __weak typeof(self) w = self;
    if (g) [OVSubtitles showForTake:g window:self.view.window status:^(NSString *t) { w.status.stringValue = t; }];
}

- (void)playShownTake:(id)s { OVGeneration *g = [self shownTake]; if (g) [[OVPlayer shared] play:g.path]; }

- (void)showBatch:(id)s {
    if (self.view.window) [OVBatchSheet showInWindow:self.view.window];
}

#pragma mark Actions

- (void)openSetup:(id)s { OVNavigate(@"setup"); }
- (void)openOutputs:(id)s { [NSWorkspace.sharedWorkspace openURL:[NSURL fileURLWithPath:[OVPaths outputs]]]; }

- (void)synthesize:(id)sender {
    NSString *text = [self.editor.string stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    if (!text.length) { self.status.stringValue = L(@"Enter text to speak"); return; }
    if (self.edge.selected) {
        if (text.length > 20000) { self.status.stringValue = [NSString stringWithFormat:L(@"Edge takes up to 20,000 characters; this text has %lu."), (unsigned long)text.length]; return; }
        [self.edge speak:text window:self.view.window];
        return;
    }
    NSString *voiceId = self.voicePopup.selectedItem.representedObject;
    OVVoice *voice = [[OVVoices shared] voiceWithId:voiceId ?: @""];
    if (!voice && (![voiceId isEqualToString:kAutoVoice] || MoreSelected())) {
        self.status.stringValue = L(@"Clone a voice on the Voices page first");
        return;
    }
    [self synthesizeText:text voice:voice improve:self.improveSwitch.on];
}

- (void)synthesizeText:(NSString *)text voice:(OVVoice *)voice improve:(BOOL)improve {
    if (!self.synthButton.enabled) return;
    BOOL vox = [OVVox selected], more = MoreSelected();
    NSDictionary *spec = more ? [[OVModels shared] moreSpec] : vox ? [OVVox modelSpec] : [OVSettings modelSpec];
    if (!spec) { OVNavigate(vox || more ? @"models" : @"setup"); return; }
    if (more && !voice) { self.status.stringValue = L(@"Clone a voice on the Voices page first"); return; }
    if (more) improve = NO;
    if (vox && !voice && ![OVVox designDescription].length && ![OVVox chosenCard]) {
        self.status.stringValue = L(@"Describe the voice first: VoxCPM2 creates it from your words.");
        return;
    }
    if (improve && ![OVModels shared].asrModel) {
        // Whisper is needed to check clarity: fetch it, then continue by itself
        self.status.stringValue = L(@"Downloading Whisper to check clarity — speech will start by itself…");
        self.synthButton.enabled = NO;
        __weak typeof(self) w = self;
        [[OVModels shared] whenASRReady:^(OVModel *asr, NSString *err) {
            [w refreshState];
            if (err) { w.status.stringValue = err; return; }
            [w synthesizeText:text voice:voice improve:YES];
        }];
        return;
    }
    NSString *out = [[OVHistory shared] newOutputPathForText:text];
    NSString *language = [OVLocale speechLanguageForText:text];
    NSMutableDictionary *req = [@{@"cmd": @"synth", @"model": spec, @"text": text, @"out": out,
                                  @"language": language, @"params": [OVSettings generationParams]} mutableCopy];
    OVSynthApplyChain(req, self.effects.activeChain, out);
    if (voice) { req[@"voice"] = [voice workerSpecForLanguage:language]; req[@"_voiceId"] = voice.identifier; }   // _voiceId: a note for the history entry, not sent to the engine
    // the chosen mood has its own recording in this voice: speak from that sample (2.1)
    NSDictionary *moodSpec = voice ? [voice workerSpecForMood:[NSUserDefaults.standardUserDefaults stringForKey:@"styleMood"] language:language] : nil;
    if (!vox) [OVSettings addEmotion:req mood:[NSUserDefaults.standardUserDefaults stringForKey:@"styleMood"]];
    if (moodSpec) {   // the mood may have been picked while a voice without the recording was selected: its sliders still stand
        req[@"voice"] = moodSpec;
        req[@"params"] = [OVSettings params:req[@"params"] overRecordingOfMood:[NSUserDefaults.standardUserDefaults stringForKey:@"styleMood"]];
    }
    if (more) {   // none of the other engines' extras: model, voice, text, language, speed, emotion
        req[@"voice"] = voice.workerSpec;
        [[OVModels shared] fillMoreRequest:req];
    }
    // accent removal picks its best take with Whisper when it is there (it works without, too)
    if (vox) [OVVox fillRequest:req voice:voice mood:[NSUserDefaults.standardUserDefaults stringForKey:@"styleMood"]
                           live:!improve && [NSUserDefaults.standardUserDefaults boolForKey:@"autoPlay"]];
    else if (!more && [voice adaptsToLanguage:language] && [OVModels shared].asrModel) req[@"asr_path"] = [OVModels shared].asrModel.localPath;
    if (!vox && !more && !voice && [OVModels shared].voxModel && [OVVox designDescription].length) {   // the described voice, spoken by OmniVoice
        req[@"design"] = [OVVox design];
        req[@"vox_model"] = [OVVox modelSpec];
    }
    if (improve) {
        NSMutableDictionary *imp = [[OVSettings improveParams] mutableCopy];
        imp[@"asr_path"] = [OVModels shared].asrModel.localPath;
        req[@"improve"] = imp;
    }

    if (!more) [OVNativeAccent attach:req];
    [[OVPlayer shared] stop];
    NSString *submitError = nil;
    __weak typeof(self) w = self;
    OVJob *job = [OVJobs.shared submitKind:OVJobKindSynth request:req origin:@"app" onFinish:^(OVJob *j) { [w jobFinished:j]; } error:&submitError];
    if (!job) { self.status.stringValue = submitError ?: L(@"The task could not be started."); return; }
    if ([req[@"vox"][@"live"] boolValue]) [[OVPlayer shared] forgetLast];
    if ([req[@"vox"][@"live"] boolValue]) [OVLivePlayer.shared beginExpecting:text.length / 13.0];
    else [OVLivePlayer.shared stop];
    [self watchJob:job];
}

/// Three new people from the description; each appears as soon as it can be listened to.
- (void)createVoices {
    if (self.job.active) return;
    if (![OVVox designDescription].length) { self.status.stringValue = L(@"Describe the voice first: VoxCPM2 creates it from your words."); return; }
    if (![OVVox modelSpec]) { OVNavigate(@"models"); return; }
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    NSString *text = [self.editor.string stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
    NSDictionary *req = @{@"cmd": @"design", @"model": [OVVox modelSpec], @"count": @3, @"design": [OVVox design],
                          // without a text the voices speak the language of the interface
                          @"language": text.length || ![[OVLocale speechLanguageSetting] isEqualToString:@"auto"] ? [OVLocale speechLanguageForText:text] : [OVLocale uiLanguage],
                          @"vox": @{@"cfg": @([d doubleForKey:@"voxCfg"]), @"steps": @([d integerForKey:@"voxSteps"])}};
    [[OVPlayer shared] stop];
    [OVLivePlayer.shared stop];
    NSString *error = nil;
    __weak typeof(self) w = self;
    OVJob *job = [OVJobs.shared submitKind:@"design" request:req origin:@"app" onFinish:^(OVJob *j) { [w jobFinished:j]; } error:&error];
    if (!job) { self.status.stringValue = error ?: L(@"The task could not be started."); return; }
    [self watchJob:job];
}

/// The page follows its job: progress, the status line with the time, Stop.
- (void)watchJob:(OVJob *)job {
    self.job = job;
    self.progress.doubleValue = 0;
    self.progress.hidden = NO;
    self.started = CFAbsoluteTimeGetCurrent();
    self.status.stringValue = job.status.length ? job.status : L(@"Starting…");
    self.status.toolTip = nil;
    [self.timer invalidate];
    __weak typeof(self) w = self;
    self.timer = [NSTimer scheduledTimerWithTimeInterval:0.5 repeats:YES block:^(NSTimer *t) {
        OVJob *j = w.job;
        if (!j.active) return;
        w.status.stringValue = [NSString stringWithFormat:@"%@  %@", j.status.length ? j.status : L(@"Starting…"), OVFormatDuration(CFAbsoluteTimeGetCurrent() - w.started)];
    }];
    [self refreshState];
}

/// Status and progress of this page's job come from the job manager, so they survive leaving the page.
- (void)jobChanged:(NSNotification *)n {
    OVJob *j = n.object;
    if (j && j == self.job) {
        if (j.active && j.progress >= 0) self.progress.doubleValue = j.progress;
        [self refreshState];   // also when it ends: the last state the button saw was "busy"
    }
}

/// Runs after the synth kind has written the history entry (OVHistory recordJob:).
- (void)jobFinished:(OVJob *)j {
    if (j != self.job) return;
    NSString *designed = j.state == OVJobSucceeded ? j.result[@"designedId"] : nil;
    if ([designed isKindOfClass:NSString.class]) [OVVox chooseCard:designed];
    [self.vox reloadCards];
    self.job = nil;
    [self.timer invalidate];
    self.progress.doubleValue = 0;
    self.progress.hidden = YES;
    if (j.state != OVJobSucceeded) {
        [OVLivePlayer.shared stop];
        self.status.stringValue = j.state == OVJobStopped ? L(@"Stopped") : (j.error ?: L(@"Speech failed."));
        [self refreshState];
        return;
    }
    if ([j.kind isEqualToString:@"design"]) {
        self.status.stringValue = L(@"Listen to the voices and choose one, then press Speak.");
        [self refreshState];
        return;
    }
    self.heardLive = [OVLivePlayer.shared finish];
    [self finishSynth:[j.result mutableCopy] ?: [NSMutableDictionary dictionary]];
    if (self.heardLive) [self watchLiveTail];
}

/// Hides Stop when the end of a live take has sounded (or was stopped).
- (void)watchLiveTail {
    if (OVLivePlayer.shared.playing) {
        __weak typeof(self) w = self;
        dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.3 * NSEC_PER_SEC)), dispatch_get_main_queue(), ^{ [w watchLiveTail]; });
        return;
    }
    [self refreshState];
}

/// Writes the copy in the chosen format next to the WAV master (and adds it to the history entry) and shows the result.
- (void)finishSynth:(NSMutableDictionary *)rec {
    NSString *master = rec[@"path"], *formatId = [OVSettings exportFormatId];
    OVExportFormat fmt = [OVExport formatForIdentifier:formatId];
    __weak typeof(self) w = self;
    void (^finish)(NSString *, NSString *) = ^(NSString *exported, NSString *exportError) {
        if (exported) { rec[@"exported_path"] = exported; rec[@"format"] = formatId; }
        if (exported) [[OVHistory shared] attachExport:exported format:formatId toPath:master];
        [w showResult:rec];
        if (exportError) w.status.stringValue = [w.status.stringValue stringByAppendingFormat:L(@" · not saved as %@: %@"), formatId.uppercaseString, exportError];
        w.lastResultPath = master;
        [w refreshVoiceHint];  // the voice may have just learned a language
        [w showBarForPath:master];
        if ([NSUserDefaults.standardUserDefaults boolForKey:@"autoPlay"] && !w.heardLive) [[OVPlayer shared] play:master];
        [w.table scrollRowToVisible:0];
        [w refreshState];   // the job (and the export) are over: Speak is enabled again (2.0 left it grey until some other event)
    };
    if (fmt == OVExportWAV) { finish(nil, nil); return; }
    self.exporting = YES;
    [self refreshState];
    self.status.stringValue = [NSString stringWithFormat:L(@"Saving as %@…"), formatId.uppercaseString];
    NSInteger quality = [OVSettings exportQuality];
    dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
        NSError *err = nil;
        NSString *out = [OVExport exportFile:master to:master.stringByDeletingPathExtension format:fmt quality:quality error:&err];
        dispatch_async(dispatch_get_main_queue(), ^{ w.exporting = NO; finish(out, out ? nil : (err.localizedDescription ?: L(@"unknown error"))); });
    });
}

- (void)showResult:(NSDictionary *)data {
    double secs = [data[@"seconds"] doubleValue], el = [data[@"elapsed"] doubleValue];
    NSMutableString *st = [NSMutableString stringWithFormat:L(@"Done: %@ of audio in %.0f s"), OVFormatDuration(secs), el];
    OVWorker *w = [OVWorker shared];
    if (w.peakFootprint > 0) [st appendFormat:L(@" · peak memory %.1f GB"), w.peakFootprint / 1073741824.0];
    NSArray *problems = data[@"problems"];
    if (data[@"likeness"]) [st appendFormat:L(@" · voice likeness %.0f%%"), [data[@"likeness"] doubleValue] * 100];
    if (data[@"clarity"]) [st appendFormat:L(@" · clarity %.0f%%"), [data[@"clarity"] doubleValue] * 100];
    if (problems.count) {
        [st appendFormat:L(@" · unclear phrases: %lu — hover to see them"), (unsigned long)problems.count];
        NSMutableString *tip = [NSMutableString stringWithString:L(@"The model never pronounced these phrases clearly. Rewriting them more simply, expanding abbreviations or adding commas helps:\n")];
        for (NSDictionary *p in problems) [tip appendFormat:L(@"\n• “%@”\n  heard: “%@”"), p[@"text"], p[@"heard"]];
        self.status.toolTip = tip;
    }
    if ([data[@"emotionHint"] length]) [st appendFormat:@" · %@", data[@"emotionHint"]];
    self.status.stringValue = st;
}

/// Edge: the Edge block replaces the OmniVoice controls; its status and progress go to the Result card.
- (void)refreshEdgeLayout:(nullable NSString *)problem {
    BOOL edge = self.edge.selected;
    self.omniBlock.hidden = edge || MoreSelected();
    self.improveBox.hidden = edge || MoreSelected();
    self.batchButton.hidden = edge;
    self.voiceHeader.hidden = edge;   // the cloned voice on top of the page: Edge picks its voice in Settings
    self.langPopup.hidden = edge;
    self.edge.view.hidden = !edge;
    if (!edge) return;
    BOOL busy = self.edge.busy;
    self.progress.hidden = !busy;
    if (self.edge.progress >= 0) self.progress.doubleValue = self.edge.progress;
    self.status.stringValue = busy ? self.edge.statusLine : (problem ?: self.edge.statusLine);
}

- (void)edgeChanged { [self refreshState]; }

/// A take of Edge (or of Edge and the voice change) is in the history: show it like an OmniVoice take.
- (void)edgeFinished:(NSString *)path {
    self.lastResultPath = path;
    [self showBarForPath:path];
    if ([NSUserDefaults.standardUserDefaults boolForKey:@"autoPlay"]) [[OVPlayer shared] play:path];
    [self.table scrollRowToVisible:0];
}

- (void)stop:(id)s {
    BOOL tail = OVLivePlayer.shared.playing && !self.job.active && !(self.edge.selected && self.edge.busy);
    [OVLivePlayer.shared stop];
    if (tail) { [self refreshState]; return; }   // the take is made: only its sound is cut
    if (self.edge.selected && self.edge.busy) { [self.edge stop]; return; }
    if (self.job) [OVJobs.shared stop:self.job];
    self.status.stringValue = L(@"Stopped");
}

#pragma mark Player bar

- (nullable OVGeneration *)generationForPath:(NSString *)path {
    for (OVGeneration *g in [OVHistory shared].all)
        if ([g.path isEqualToString:path] || [g.exportedPath isEqualToString:path] || [g.originalPath isEqualToString:path]) return g;
    return nil;
}

/// Points the bar at a take (master as B, the dry file as A when the take has effects) or at any other file.
- (void)showBarForPath:(NSString *)path {
    OVGeneration *g = [self generationForPath:path];
    NSString *result = g ? g.path : path, *original = g.originalPath;
    if (![self.abBar.path isEqualToString:result]) self.abBar.path = result;
    if (self.abBar.originalPath != original && ![self.abBar.originalPath isEqualToString:original]) self.abBar.originalPath = original;
    self.playerTitle.stringValue = g ? [[g.text componentsSeparatedByCharactersInSet:NSCharacterSet.newlineCharacterSet] componentsJoinedByString:@" "]
                                     : L(@"Voice sample");
    self.keepVoiceButton.hidden = !(g && !g.voiceId && [g.engine isEqualToString:@"voxcpm2"]);
    self.playerBar.hidden = NO;
}

- (void)playerChanged {
    OVPlayer *p = [OVPlayer shared];
    if (p.playing) [OVLivePlayer.shared stop];   // something else is being listened to
    self.sampleButton.title = [p.currentPath isEqualToString:[self selectedVoice].referencePath] && p.playing ? L(@"Stop") : L(@"Voice sample");
    if (p.currentPath) [self showBarForPath:p.currentPath];
    else self.playerBar.hidden = self.lastResultPath == nil;
    [self.table reloadData];
}

#pragma mark History table

- (void)reloadHistory {
    [self.table reloadData];
    NSUInteger n = [OVHistory shared].all.count;
    self.emptyHistory.hidden = n > 0;
    self.table.enclosingScrollView.hidden = n == 0;
    self.tableHeight.constant = MAX(1, MIN(n, kTakeRowsVisible)) * kTakeRowHeight;   // more rows scroll inside the list
    if (self.lastResultPath && ![self generationForPath:self.lastResultPath]) {
        self.lastResultPath = nil;
        if (![OVPlayer shared].currentPath) self.playerBar.hidden = YES;
    }
    self.historyTitle.stringValue = n ? [NSString stringWithFormat:L(@"Recent takes · %lu"), (unsigned long)n] : L(@"Recent takes");
}

- (NSInteger)numberOfRowsInTableView:(NSTableView *)t { return [OVHistory shared].all.count; }

- (NSTableRowView *)tableView:(NSTableView *)t rowViewForRow:(NSInteger)row { return [OVTableRowView new]; }

- (NSView *)tableView:(NSTableView *)t viewForTableColumn:(NSTableColumn *)c row:(NSInteger)row {
    OVHistoryCell *cell = [t makeViewWithIdentifier:@"hist" owner:self];
    if (!cell) { cell = [[OVHistoryCell alloc] initWithTarget:self]; cell.identifier = @"hist"; }
    OVGeneration *g = [OVHistory shared].all[row];
    cell.text.stringValue = [[g.text componentsSeparatedByCharactersInSet:NSCharacterSet.newlineCharacterSet] componentsJoinedByString:@" "];
    cell.text.toolTip = g.text;
    NSString *when = [NSDateFormatter localizedStringFromDate:g.date dateStyle:NSDateFormatterShortStyle timeStyle:NSDateFormatterShortStyle];
    NSString *clarity = g.clarity >= 0 ? [NSString stringWithFormat:L(@" · clarity %.0f%%"), g.clarity * 100] : @"";
    cell.meta.stringValue = [NSString stringWithFormat:@"%@ · %@ · %@%@", [self voiceTitleOf:g], OVFormatDuration(g.seconds), when, clarity];
    cell.meta.toolTip = g.problems.count ? [NSString stringWithFormat:L(@"Unclear: %@"), [[g.problems valueForKey:@"text"] componentsJoinedByString:@" / "]] : nil;
    [cell setLikeness:g.likeness];
    [cell setFormat:g.formatId effects:g.originalPath != nil];
    cell.improve.enabled = self.synthButton.enabled;
    cell.subtitles.contentTintColor = OVColor(g.subtitlesPath ? OVRoleAccent : OVRoleMuted);
    cell.subtitles.toolTip = [g.subtitlesPath ? L(@"Subtitles are ready") : L(@"Subtitles with the time of every word") stringByAppendingString:row ? @"" : @" ⌘E"];
    OVPlayer *p = [OVPlayer shared];
    BOOL playing = ([p.currentPath isEqualToString:g.path] || (g.originalPath && [p.currentPath isEqualToString:g.originalPath])) && p.playing;
    cell.play.image = [NSImage imageWithSystemSymbolName:playing ? @"pause.fill" : @"play.fill" accessibilityDescription:nil];
    cell.play.accessibilityLabel = playing ? L(@"Pause") : L(@"Listen");
    return cell;
}

- (NSString *)voiceTitleOf:(OVGeneration *)g {
    BOOL vox = [g.engine isEqualToString:@"voxcpm2"];
    if (vox && !g.voiceId) return [L(@"Described voice") stringByAppendingString:@" · VoxCPM2"];
    NSString *name = g.voiceName.length ? g.voiceName : @"—";
    return vox ? [name stringByAppendingString:@" · VoxCPM2"] : name;
}

- (OVGeneration *)genFor:(id)sender {
    NSInteger row = [sender isKindOfClass:NSTableView.class] ? self.table.clickedRow : [self.table rowForView:sender];
    if (row < 0 || row >= (NSInteger)[OVHistory shared].all.count) return nil;
    return [OVHistory shared].all[row];
}

- (void)playRow:(id)s { OVGeneration *g = [self genFor:s]; if (g) [[OVPlayer shared] toggle:g.path]; }
- (void)improveRow:(id)s {
    OVGeneration *g = [self genFor:s];
    if (!g) return;
    OVVoice *v = g.voiceId ? [[OVVoices shared] voiceWithId:g.voiceId] : nil;
    if (g.voiceId && !v.ready && !(([OVVox selected] || MoreSelected()) && [OVVox canUse:v])) { self.status.stringValue = L(@"This recording’s voice was deleted or isn’t ready"); return; }
    [self synthesizeText:g.text voice:v improve:YES];
}
- (void)subtitlesRow:(id)s {
    OVGeneration *g = [self genFor:s];
    __weak typeof(self) w = self;
    if (g) [OVSubtitles showForTake:g window:self.view.window status:^(NSString *t) { w.status.stringValue = t; }];
}

- (void)moreRow:(NSButton *)b {
    OVGeneration *g = [self genFor:b];
    if (!g) return;
    NSMenu *menu = [NSMenu new];
    void (^item)(NSString *, SEL) = ^(NSString *title, SEL action) {
        NSMenuItem *it = [menu addItemWithTitle:title action:action keyEquivalent:@""];
        it.target = self;
        it.representedObject = g;
    };
    item(L(@"Save as…"), @selector(saveTakeItem:));
    item(L(@"Save as voice…"), @selector(keepVoiceItem:));
    item(L(@"Put the text back"), @selector(restoreTextItem:));
    [menu popUpMenuPositioningItem:nil atLocation:NSMakePoint(0, NSHeight(b.bounds) + 4) inView:b];
}

- (void)saveTakeItem:(NSMenuItem *)it { [self saveTake:it.representedObject]; }

- (void)restoreTextItem:(NSMenuItem *)it {
    OVGeneration *g = it.representedObject;
    NSRange all = NSMakeRange(0, self.editor.string.length);
    if (![self.editor shouldChangeTextInRange:all replacementString:g.text]) return;   // through the editor: ⌘Z brings the old text back
    [self.editor.textStorage replaceCharactersInRange:all withString:g.text];
    [self.editor didChangeText];
    [self.view.window makeFirstResponder:self.editor];
}

/// Any take becomes a voice of its own: a voice VoxCPM2 invented keeps speaking only this way.
- (void)keepVoiceItem:(NSMenuItem *)it { [self keepVoiceOf:it.representedObject]; }

- (void)keepShownVoice:(id)s {
    OVGeneration *g = self.abBar.path ? [self generationForPath:self.abBar.path] : nil;
    if (g) [self keepVoiceOf:g];
}

- (void)keepVoiceOf:(OVGeneration *)g {
    NSString *language = g.language.length && ![g.language isEqualToString:@"auto"] ? g.language : [OVLocale detectLanguage:g.text];
    BOOL designed = !g.voiceId && [g.engine isEqualToString:@"voxcpm2"];
    [self keepSound:g.path text:g.text language:language design:designed ? g.instruction : nil took:NO];
}

/// A recording and its words become a voice of the list; `design`: the description it was made from stays with it.
- (void)keepSound:(NSString *)path text:(NSString *)text language:(NSString *)language design:(NSString *)design took:(BOOL)card {
    NSString *name = AskName(L(@"Name of the new voice"), L(@"Save"), nil, L(@"Name"));
    if (!name) return;
    OVVoice *v = [[OVVoices shared] createNamed:name];
    double seconds = 0;
    NSError *err = nil;
    if (!OVConvertToWav(path, v.referencePath, &seconds, &err)) {
        [NSFileManager.defaultManager removeItemAtPath:v.folder error:nil];
        self.status.stringValue = err.localizedDescription ?: L(@"unknown error");
        return;
    }
    v.refText = text;
    v.seconds = seconds;
    v.language = language;
    if (design.length) v.design = design;
    [v save];
    NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
    [d setObject:v.identifier forKey:@"voice"];
    [d setObject:@"clone" forKey:@"voxMode"];
    [self reloadVoices];
    self.status.stringValue = [NSString stringWithFormat:L(@"The voice “%@” is saved: it now speaks any text."), name];
    [self makeProfileOf:v longText:!card && seconds > 20];
}

/// The voice profile OmniVoice speaks from. VoxCPM2 does without, so nothing waits for it.
- (void)makeProfileOf:(OVVoice *)voice longText:(BOOL)longText {
    NSDictionary *spec = [OVSettings modelSpec];
    OVModel *asr = [OVModels shared].asrModel;
    if (!spec || (longText && !asr)) return;
    NSString *vid = voice.identifier, *audio = voice.referencePath;
    NSMutableDictionary *req = [@{@"cmd": @"clone", @"model": spec, @"audio": audio, @"ref_text": longText ? @"" : voice.refText,
                                  @"out": voice.promptPath, @"language": voice.language ?: @"auto", @"check_text": @NO} mutableCopy];
    if (asr) req[@"asr_path"] = asr.localPath;
    __weak typeof(self) w = self;
    NSString *error = nil;
    [OVJobs.shared submitKind:@"clone" request:req origin:@"app" onFinish:^(OVJob *j) {
        OVVoice *v = [[OVVoices shared] voiceWithId:vid];
        if (j.state != OVJobSucceeded || !v) { if (j.error.length) w.status.stringValue = j.error; return; }
        NSString *trimmed = [j.result[@"trimmed"] isKindOfClass:NSString.class] ? j.result[@"trimmed"] : nil;
        NSFileManager *fm = NSFileManager.defaultManager;
        if (trimmed.length && [fm removeItemAtPath:audio error:nil]) [fm moveItemAtPath:trimmed toPath:audio error:nil];   // its best seconds are the sample
        if ([j.result[@"ref_text"] isKindOfClass:NSString.class]) v.refText = j.result[@"ref_text"];
        if ([j.result[@"seconds"] doubleValue] > 0) v.seconds = [j.result[@"seconds"] doubleValue];
        [v save];
    } error:&error];
    if (error) self.status.stringValue = error;
}

- (void)revealRow:(id)s {
    OVGeneration *g = [self genFor:s];
    if (g) [NSWorkspace.sharedWorkspace activateFileViewerSelectingURLs:@[[NSURL fileURLWithPath:g.deliveryPath]]];
}
/// Dragging a row out hands over the file in the chosen format.
- (id<NSPasteboardWriting>)tableView:(NSTableView *)t pasteboardWriterForRow:(NSInteger)row {
    NSArray<OVGeneration *> *all = [OVHistory shared].all;
    return row >= 0 && row < (NSInteger)all.count ? [self dragOfTake:all[row]] : nil;
}
/// The file in the chosen format, under the name of its text.
- (OVDragOut *)dragOfTake:(OVGeneration *)g {
    NSString *path = [NSFileManager.defaultManager fileExistsAtPath:g.deliveryPath] ? g.deliveryPath : g.path;
    return [OVDragOut dragOutFile:path text:g.text];
}
/// What the player under Speak shows: the result, or the dry take while "Original" is chosen. Nil for a voice sample.
- (nullable OVDragOut *)dragOfShownTake {
    OVGeneration *g = self.abBar.path ? [self generationForPath:self.abBar.path] : nil;
    if (!g) return nil;
    return self.abBar.originalSelected ? [OVDragOut dragOutFile:self.abBar.originalPath text:g.text] : [self dragOfTake:g];
}
- (void)deleteRow:(id)s {
    OVGeneration *g = [self genFor:s];
    if (!g) return;
    if ([[OVPlayer shared].currentPath isEqualToString:g.path]) [[OVPlayer shared] stop];
    [[OVHistory shared] remove:g];
}
@end
