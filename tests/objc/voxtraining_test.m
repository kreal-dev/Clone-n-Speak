// deps: OVAPI.m OVAPICore.m OVAPIPage.m OVAnalyzerView.m OVAudioDevices.m OVAudioIO.m OVBatch.m OVBatchEnv.m OVBatchSheet.m OVBlenderPage.m OVBridge.m OVCLI.m OVConvertPage.m OVDesign.m OVDownloader.m OVEdgeTTS.m OVEffectsView.m OVEngines.m OVExport.m OVGalleryPage.m OVJobStore.m OVJobs.m OVJobsPage.m OVJobsWorker.m OVKeychain.m OVLocale.m OVLogPage.m OVMemory.m OVMineSheet.m OVModels.m OVModelsPage.m OVMoodsCard.m OVNativeAccent.m OVNetwork.m OVPageRegistry.m OVPaths.m OVPlaceholderPage.m OVPlayerBar.m OVPlugins.m OVPluginsPage.m OVPresets.m OVPrivacyCatalog.m OVPrivacyPage.m OVProKit.m OVProModelsCards.m OVProRunPlan.m OVRealtimeIO.m OVRealtimePage.m OVRtRing.m OVRuntime.m OVRvcSearch.m OVRvcStore.m OVSeparatorModel.m OVSeparatorPage.m OVSettingsPage.m OVSetupPage.m OVStemsCard.m OVStore.m OVSubtitles.m OVSynthPage.m OVTheme.m OVToolsModel.m OVToolsPage.m OVTrainSheet.m OVTrainingModel.m OVTrainingPage.m OVTrim.m OVUI.m OVVoiceCheck.m OVVoiceImport.m OVVoiceSample.m OVVoicesPage.m OVVox.m OVVoxTraining.m OVWaveformView.m OVWorker.m OVYouTubeSheet.m OVPlayer.m OVDragOut.m
// The VoxCPM2 part of the Training page as a user reads it. The page is the real one (so is every source it stands on);
// the data folder is a temporary one. Exit status 1 on a failure.
#import <Cocoa/Cocoa.h>
#import <objc/runtime.h>
#import "OVJobs.h"
#import "OVModels.h"
#import "OVPaths.h"
#import "OVVoxTraining.h"
#import "OVWorker.h"

static int gFailures = 0;
#define ASSERT(cond) do { if (!(cond)) { gFailures++; fprintf(stderr, "FAIL %s:%d  %s\n", __func__, __LINE__, #cond); } } while (0)

/// Every line of text the view shows (hidden parts left out).
static void Collect(NSView *v, NSMutableString *into) {
    if (v.hidden) return;
    if ([v isKindOfClass:NSTextField.class]) [into appendFormat:@"%@\n", ((NSTextField *)v).stringValue];
    for (NSView *s in v.subviews) Collect(s, into);
}
static NSString *Text(NSView *v) { NSMutableString *s = [NSMutableString string]; Collect(v, s); return s; }

static void Step(NSString *run, int step) {
    NSString *d = [run stringByAppendingPathComponent:[NSString stringWithFormat:@"step-%05d", step]];
    [NSFileManager.defaultManager createDirectoryAtPath:d withIntermediateDirectories:YES attributes:nil error:nil];
    [NSData.data writeToFile:[d stringByAppendingPathComponent:@"lora_weights.safetensors"] atomically:YES];
}

// M10: the number of steps is the last saved one on disk, however the newer one went (the Models page or the Finder)
static void testStepsAreTheOnesOnDisk(void) {
    NSString *run = [[OVPaths voxTraining] stringByAppendingPathComponent:@"anna"];
    Step(run, 10);
    Step(run, 25);
    [@"{\"title\": \"Anna\", \"step\": 25, \"phrases\": 22, \"seconds\": 64}" writeToFile:[run stringByAppendingPathComponent:@"info.json"]
                                                                          atomically:YES encoding:NSUTF8StringEncoding error:nil];
    [OVModels.shared rescan];
    OVVoxTraining *page = [OVVoxTraining new];
    ASSERT([Text(page.view) containsString:@"25 steps · 22 phrases"]);
    [NSFileManager.defaultManager removeItemAtPath:[run stringByAppendingPathComponent:@"step-00025"] error:nil];
    [page refresh];
    ASSERT([Text(page.view) containsString:@"10 steps · 22 phrases"]);
    ASSERT(![Text(page.view) containsString:@"25 steps"]);
    [NSFileManager.defaultManager removeItemAtPath:[run stringByAppendingPathComponent:@"step-00010"] error:nil];
    [page refresh];
    ASSERT([Text(page.view) containsString:@"22 phrases"]);
    ASSERT(![Text(page.view) containsString:@"steps · "]);   // nothing saved: no number at all
}

// The engine is not started: the page's request is kept here and the test speaks for the engine.
static OVWorkerStatus gStatus;
static void Request(id self, SEL _cmd, NSDictionary *req, OVWorkerStatus status, OVWorkerProgress progress, OVWorkerResult done) { gStatus = [status copy]; }

static void Turn(void) { [NSRunLoop.currentRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:1]]; }

static void Say(NSDictionary *event) {
    [NSNotificationCenter.defaultCenter postNotificationName:OVWorkerEventNotification object:OVWorker.shared userInfo:event];
}

// M9: what the engine says about going on from an earlier step stays for the whole run, beside the ordinary statuses
static void testTheNoteAboutTheLostStepStays(void) {
    method_setImplementation(class_getInstanceMethod(OVWorker.class, @selector(request:status:progress:done:)), (IMP)Request);
    [OVVoxTraining registerJobKind];
    OVVoxTraining *page = [OVVoxTraining new];
    NSString *error = nil;
    OVJob *job = [OVJobs.shared submitKind:@"voxtrain" request:@{@"name": @"boris", @"resume": @YES} origin:@"app" onFinish:nil error:&error];
    ASSERT(job);
    for (int i = 0; i < 20 && !gStatus; i++) Turn();
    ASSERT(gStatus);
    if (!gStatus) return;
    NSString *note = @"The last saved step is gone: continuing from step 10.";
    gStatus(@"Loading VoxCPM2…");
    gStatus(note);
    Say(@{@"event": @"note", @"msg": note});
    for (NSString *later in @[@"Reading the phrases…", @"Training…"]) {
        gStatus(later);
        Turn();
        ASSERT([Text(page.view) containsString:later]);
        ASSERT([Text(page.view) containsString:note]);
    }
    Say(@{@"event": @"train", @"step": @11, @"total": @14, @"loss": @0.5});
    Turn();
    ASSERT([Text(page.view) containsString:@"step 11 of 14"]);
    ASSERT([Text(page.view) containsString:note]);
    ASSERT([Text([OVVoxTraining new].view) containsString:note]);   // the page rebuilt: the user came back to it
}

int main(void) {
    @autoreleasepool {
        char tmp[] = "/tmp/cns-voxpage-XXXXXX";
        if (!mkdtemp(tmp)) return 1;
        setenv("OV_DATA_DIR", tmp, 1);
        setenv("OV_KEYCHAIN_IN_MEMORY", "1", 1);
        setenv("HF_HUB_CACHE", tmp, 1);
        if (![[OVPaths voxTraining] hasPrefix:@(tmp)]) { fprintf(stderr, "the data folder is not the temporary one\n"); return 1; }
        [NSApplication sharedApplication];
        testStepsAreTheOnesOnDisk();
        testTheNoteAboutTheLostStepStays();
        [NSFileManager.defaultManager removeItemAtPath:@(tmp) error:nil];
        if (gFailures) return 1;
        puts("ok");
    }
    return 0;
}
