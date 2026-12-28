// deps: OVVoiceCatalog.m OVNetwork.m OVPrivacyCatalog.m OVWorker.m OVRuntime.m OVPaths.m OVModels.m OVDownloader.m OVLocale.m OVStore.m OVMemory.m
#import <Foundation/Foundation.h>
#import "OVModels.h"
#import "OVVoiceCatalog.h"

static int gFailures = 0;
#define ASSERT(...) do { if (!(__VA_ARGS__)) { gFailures++; fprintf(stderr, "FAIL %s:%d  %s\n", __FILE__, __LINE__, #__VA_ARGS__); } } while (0)

static NSDictionary *Model(NSString *identifier, NSArray *languages, BOOL checked, double ram, id commercial, double gb) {
    return @{@"id": identifier, @"languages": languages, @"checked": @(checked), @"ram": @(ram), @"commercial": commercial,
             @"mac": @{@"repo": identifier, @"gb": @(gb)}};
}

int main(void) {
    @autoreleasepool {
        // the real catalog (the test runs from the repository root)
        NSArray *real = [OVVoiceCatalog readModelsAtPath:@"Sources/voice-models.json"];
        ASSERT(real.count > 0);
        for (NSDictionary *m in real) ASSERT([m[@"mac"] isKindOfClass:NSDictionary.class]);
        NSArray *uk = [OVVoiceCatalog modelsForLanguage:@"uk" installed:NSSet.set memory:16 models:real];
        ASSERT(uk.count > 0 && uk.count < real.count);
        for (NSDictionary *m in uk) ASSERT([m[@"languages"] containsObject:@"uk"]);

        // tried, fits the memory, not personal-only, smaller; downloaded ones first
        NSArray *list = @[
            Model(@"big", @[@"ru"], NO, 4, NSNull.null, 3), Model(@"personal", @[@"ru"], NO, 4, @NO, 1),
            Model(@"heavy", @[@"ru"], NO, 24, @YES, 0.5), Model(@"small", @[@"ru"], NO, 4, @YES, 2),
            Model(@"tried", @[@"ru"], YES, 4, @YES, 9), Model(@"other", @[@"en", @"no"], YES, 1, @YES, 0.1),
        ];
        NSArray *order = [[OVVoiceCatalog modelsForLanguage:@"ru" installed:NSSet.set memory:8 models:list] valueForKey:@"id"];
        ASSERT([order isEqual:(@[@"tried", @"small", @"big", @"personal", @"heavy"])]);
        order = [[OVVoiceCatalog modelsForLanguage:@"ru" installed:[NSSet setWithObject:@"personal"] memory:8 models:list] valueForKey:@"id"];
        ASSERT([order.firstObject isEqual:@"personal"]);
        ASSERT([OVVoiceCatalog modelsForLanguage:@"nb" installed:NSSet.set memory:8 models:list].count == 1);

        NSDictionary *names = @{@"en": @"English", @"de": @"German", @"ru": @"Russian", @"ar": @"Arabic"};
        NSString *(^name)(NSString *) = ^NSString *(NSString *code) { return names[code]; };
        NSDictionary *m = @{@"languages": @[@"ru", @"de", @"en", @"ar"]};
        ASSERT([[OVVoiceCatalog languageNamesOf:m textLanguage:@"ru" nameOf:name] isEqual:(@[@"Russian", @"Arabic", @"English", @"German"])]);
        ASSERT([[OVVoiceCatalog languageNamesOf:m textLanguage:@"uk" nameOf:name] isEqual:(@[@"Arabic", @"English", @"German", @"Russian"])]);

        // a model is found in the second folder
        NSFileManager *fm = NSFileManager.defaultManager;
        NSString *tmp = [NSTemporaryDirectory() stringByAppendingPathComponent:NSUUID.UUID.UUIDString];
        NSString *first = [tmp stringByAppendingPathComponent:@"first"], *second = [tmp stringByAppendingPathComponent:@"second"];
        NSString *snap = [second stringByAppendingPathComponent:@"models--a--b/snapshots/abc"];
        [fm createDirectoryAtPath:snap withIntermediateDirectories:YES attributes:nil error:nil];
        [fm createFileAtPath:[snap stringByAppendingPathComponent:@"config.json"] contents:NSData.data attributes:nil];
        BOOL (^complete)(NSString *) = ^BOOL(NSString *dir) { return [fm fileExistsAtPath:[dir stringByAppendingPathComponent:@"config.json"]]; };
        NSString *found = [OVModels snapshotOfRepo:@"a/b" inFolders:@[first, second] complete:complete];
        ASSERT([found.stringByStandardizingPath isEqual:snap.stringByStandardizingPath]);
        ASSERT([OVModels snapshotOfRepo:@"a/b" inFolders:@[first] complete:complete] == nil);

        // a disk that is not connected
        NSString *volumes = [tmp stringByAppendingPathComponent:@"Volumes"];
        NSDictionary *at = @{@"a/b": [volumes stringByAppendingPathComponent:@"Gone/models"]};
        ASSERT([[OVModels disconnectedVolumeForRepo:@"a/b" locations:at volumesRoot:volumes] isEqual:@"Gone"]);
        ASSERT([OVModels disconnectedVolumeForRepo:@"c/d" locations:at volumesRoot:volumes] == nil);
        [fm createDirectoryAtPath:at[@"a/b"] withIntermediateDirectories:YES attributes:nil error:nil];
        ASSERT([OVModels disconnectedVolumeForRepo:@"a/b" locations:at volumesRoot:volumes] == nil);
        [fm removeItemAtPath:tmp error:nil];
    }
    if (gFailures) return 1;
    puts("catalog_test OK");
    return 0;
}
