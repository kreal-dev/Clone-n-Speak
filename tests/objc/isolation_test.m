// deps: OVIsolation.m
// A test run keeps its settings in memory: nothing reaches the saved preferences (S6).
#import "OVIsolation.h"

static int fails;
#define CHECK(c) do { if (!(c)) { fails++; fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #c); } } while (0)

int main(void) {
    @autoreleasepool {
        setenv("OV_DATA_DIR", "/tmp/ov-isolation", 0);
        OVIsolateDefaultsIfNeeded();
        NSUserDefaults *d = NSUserDefaults.standardUserDefaults;
        [d registerDefaults:@{@"rate": @1.0}];
        CHECK([d doubleForKey:@"rate"] == 1.0);
        [d setObject:@"[angry] test" forKey:@"draftText"];
        [d setBool:YES forKey:@"flag"];
        [d setInteger:3 forKey:@"n"];
        [d setDouble:1.5 forKey:@"speed"];
        [d setValue:@"calm" forKey:@"styleMood"];
        [d synchronize];
        CHECK([[d stringForKey:@"draftText"] isEqualToString:@"[angry] test"]);
        CHECK([d boolForKey:@"flag"] && [d integerForKey:@"n"] == 3 && [d doubleForKey:@"speed"] == 1.5);
        CHECK([[d objectForKey:@"styleMood"] isEqualToString:@"calm"]);
        [d removeObjectForKey:@"flag"];
        CHECK([d objectForKey:@"flag"] == nil && ![d boolForKey:@"flag"]);
        CFPreferencesAppSynchronize(kCFPreferencesCurrentApplication);
        for (NSString *key in @[@"draftText", @"flag", @"n", @"speed", @"styleMood"])
            { id saved = CFBridgingRelease(CFPreferencesCopyAppValue((__bridge CFStringRef)key, kCFPreferencesCurrentApplication)); if (saved) NSLog(@"saved %@ = %@", key, saved); CHECK(!saved); }
    }
    return fails ? 1 : 0;
}
