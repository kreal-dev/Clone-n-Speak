#import "OVVoiceCatalog.h"

@implementation OVVoiceCatalog

+ (NSArray<NSDictionary *> *)entries {
    static NSArray *all;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        NSString *path = [NSBundle.mainBundle pathForResource:@"voice-models" ofType:@"json" inDirectory:@"py"];
        all = path ? [self readModelsAtPath:path] : @[];
    });
    return all;
}

+ (NSArray<NSDictionary *> *)readModelsAtPath:(NSString *)path {
    NSData *d = [NSData dataWithContentsOfFile:path];
    id json = d ? [NSJSONSerialization JSONObjectWithData:d options:0 error:nil] : nil;
    NSArray *list = [json isKindOfClass:NSDictionary.class] ? json[@"models"] : nil;
    NSMutableArray *out = [NSMutableArray array];
    for (NSDictionary *m in [list isKindOfClass:NSArray.class] ? list : @[])
        if ([m isKindOfClass:NSDictionary.class] && [m[@"mac"] isKindOfClass:NSDictionary.class]) [out addObject:m];
    return out;
}

+ (NSDictionary *)modelWithId:(NSString *)identifier {
    for (NSDictionary *m in [self entries]) if ([m[@"id"] isEqual:identifier]) return m;
    return nil;
}

+ (BOOL)model:(NSDictionary *)model knows:(NSString *)language {
    NSString *code = [language componentsSeparatedByString:@"-"].firstObject.lowercaseString;
    if (!code.length) return NO;
    NSArray *known = model[@"languages"];
    if ([known containsObject:code]) return YES;
    // macOS tells the two written Norwegians apart, most models only know "no"
    return ([code isEqualToString:@"nb"] || [code isEqualToString:@"nn"]) && [known containsObject:@"no"];
}

+ (NSArray<NSDictionary *> *)modelsForLanguage:(NSString *)language installed:(NSSet<NSString *> *)installed
                                        memory:(double)gigabytes models:(NSArray<NSDictionary *> *)models {
    NSMutableArray *fit = [NSMutableArray array];
    for (NSDictionary *m in models) if ([self model:m knows:language]) [fit addObject:m];
    NSArray *(^rank)(NSDictionary *) = ^NSArray *(NSDictionary *m) {
        return @[@(![installed containsObject:m[@"id"]]), @(![m[@"checked"] isEqual:@YES]),
                 @([m[@"ram"] doubleValue] > gigabytes), @([m[@"commercial"] isEqual:@NO]), @([m[@"rank"] integerValue]), @([m[@"mac"][@"gb"] doubleValue])];
    };
    [fit sortWithOptions:NSSortStable usingComparator:^NSComparisonResult(NSDictionary *a, NSDictionary *b) {
        NSArray *x = rank(a), *y = rank(b);
        for (NSUInteger i = 0; i < x.count; i++) {
            NSComparisonResult r = [x[i] compare:y[i]];
            if (r != NSOrderedSame) return r;
        }
        return NSOrderedSame;
    }];
    return fit;
}

+ (NSArray<NSString *> *)languageNamesOf:(NSDictionary *)model textLanguage:(NSString *)language nameOf:(NSString *(^)(NSString *))name {
    NSMutableArray *names = [NSMutableArray array];
    for (NSString *code in model[@"languages"]) [names addObject:name(code)];
    [names sortUsingSelector:@selector(localizedStandardCompare:)];
    if (language.length && [self model:model knows:language]) {
        NSString *top = [language componentsSeparatedByString:@"-"].firstObject.lowercaseString;
        if (![model[@"languages"] containsObject:top]) top = @"no";
        NSString *first = name(top);
        [names removeObject:first];
        [names insertObject:first atIndex:0];
    }
    return names;
}
@end
