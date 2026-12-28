#import "OVSubtitles.h"
#import "OVDesign.h"
#import "OVJobs.h"
#import "OVLocale.h"
#import "OVModels.h"

/// The sheet's buttons need a target that lives as long as the sheet.
@interface OVSubtitlesSheet : NSObject
@property NSWindow *panel;
@property (copy) NSString *base, *text;   // base: the path without an extension
@end

static OVSubtitlesSheet *sOpen;

@implementation OVSubtitlesSheet

- (void)showIn:(NSWindow *)window {
    NSScrollView *scroll = [NSTextView scrollableTextView];
    NSView *area = OVTextArea(scroll, 300);
    NSTextView *tv = scroll.documentView;
    tv.font = [NSFont monospacedSystemFontOfSize:12 weight:NSFontWeightRegular];
    tv.richText = NO;
    tv.editable = NO;
    tv.string = self.text;
    tv.accessibilityLabel = L(@"Subtitles");
    NSMutableArray *saves = [NSMutableArray array];
    for (NSArray *f in @[@[@"SRT…", @"srt"], @[@"VTT…", @"vtt"], @[@"JSON…", @"words.json"]]) {
        NSButton *b = OVButtonHeight(OVGhostButton(f[0], @"square.and.arrow.down", self, @selector(save:)), 32);
        b.identifier = f[1];
        [saves addObject:b];
    }
    NSButton *copy = OVButtonHeight(OVGhostButton(L(@"Copy"), @"doc.on.doc", self, @selector(copyText:)), 32);
    NSButton *close = OVButtonHeight(OVPrimaryButton(L(@"Close"), self, @selector(close:)), 32);
    close.keyEquivalent = @"\e";
    NSStackView *buttons = OVHStack([[@[copy] arrayByAddingObjectsFromArray:saves] arrayByAddingObjectsFromArray:@[OVSpacer(), close]], 8);
    NSStackView *box = OVFillStack(@[OVLabel(L(@"Subtitles"), 18, NSFontWeightBold, nil), area,
        OVWrapLabel(L(@"SRT and VTT are for video editors and players; JSON holds the time of every word."), 13, OVColor(OVRoleMuted)), buttons], 12);
    NSView *content = [[NSView alloc] initWithFrame:NSMakeRect(0, 0, 600, 460)];
    [content addSubview:box];
    OVPin(box, content, NSEdgeInsetsMake(20, 20, 20, 20));
    self.panel = [[NSWindow alloc] initWithContentRect:content.frame styleMask:NSWindowStyleMaskTitled backing:NSBackingStoreBuffered defer:YES];
    self.panel.releasedWhenClosed = NO;
    self.panel.contentView = content;
    self.panel.backgroundColor = OVWindowColor();
    sOpen = self;
    [window beginSheet:self.panel completionHandler:^(NSModalResponse r) { sOpen = nil; }];
}

- (void)close:(id)sender { [self.panel.sheetParent endSheet:self.panel]; }

- (void)copyText:(id)sender {
    [NSPasteboard.generalPasteboard clearContents];
    [NSPasteboard.generalPasteboard setString:self.text forType:NSPasteboardTypeString];
}

- (void)save:(NSButton *)b {
    NSString *src = [self.base stringByAppendingPathExtension:b.identifier ?: @"srt"];
    NSSavePanel *p = [NSSavePanel savePanel];
    p.nameFieldStringValue = src.lastPathComponent;
    [p beginSheetModalForWindow:self.panel completionHandler:^(NSModalResponse r) {
        NSString *dst = p.URL.path;
        if (r != NSModalResponseOK || !dst.length || [dst.stringByResolvingSymlinksInPath isEqualToString:src.stringByResolvingSymlinksInPath]) return;
        NSData *data = [NSData dataWithContentsOfFile:src];   // the panel already asked about overwriting
        if (![data writeToFile:dst atomically:YES]) NSBeep();
    }];
}
@end

@implementation OVSubtitles

+ (void)showForTake:(OVGeneration *)take window:(NSWindow *)window status:(void (^)(NSString *))status {
    NSString *base = take.path.stringByDeletingPathExtension;
    if (take.subtitlesPath) { [self open:base window:window]; return; }
    OVModel *asr = OVModels.shared.asrModel;
    if (!asr) {
        status(L(@"Downloading Whisper — the subtitles will be made by themselves…"));
        [OVModels.shared whenASRReady:^(OVModel *m, NSString *error) {
            if (error) status(error);
            else [self showForTake:take window:window status:status];
        }];
        return;
    }
    NSMutableDictionary *req = [@{@"cmd": @"subtitles", @"audio": take.path, @"text": take.text ?: @"", @"asr_path": asr.localPath, @"out": base} mutableCopy];
    if (take.language.length) req[@"language"] = take.language;
    NSString *error = nil;
    status(L(@"Listening for the subtitles…"));
    OVJob *job = [OVJobs.shared submitKind:@"subtitles" request:req origin:@"app" onFinish:^(OVJob *j) {
        if (j.state != OVJobSucceeded) { status(j.state == OVJobStopped ? L(@"Stopped") : j.error ?: L(@"The task failed.")); return; }
        status(L(@"Subtitles are ready"));
        [OVHistory.shared reload];
        [self open:base window:window];
    } error:&error];
    if (!job) status(error ?: L(@"The task could not be started."));
}

+ (void)open:(NSString *)base window:(NSWindow *)window {
    NSString *text = [NSString stringWithContentsOfFile:[base stringByAppendingPathExtension:@"srt"] encoding:NSUTF8StringEncoding error:nil];
    if (!text || !window || window.attachedSheet) return;   // another sheet is open: the button shows them later
    OVSubtitlesSheet *s = [OVSubtitlesSheet new];
    s.base = base;
    s.text = text;
    [s showIn:window];
}
@end
