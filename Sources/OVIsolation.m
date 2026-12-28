#import "OVIsolation.h"
#import <objc/runtime.h>

static NSMutableDictionary<NSString *, id> *gWritten;   // NSNull: removed in this run

@interface OVMemoryDefaults : NSUserDefaults   // no ivars: the shared object changes its class to this one
@end

@implementation OVMemoryDefaults

/// What this run wrote, unless a launch argument holds the key (arguments win over writes, as they always do).
- (id)written:(NSString *)key {
    @synchronized (gWritten) {
        id v = gWritten[key];
        if (v && v != NSNull.null && [self volatileDomainForName:NSArgumentDomain][key]) return nil;
        return v;
    }
}

- (void)setObject:(id)value forKey:(NSString *)key {
    [self willChangeValueForKey:key];
    @synchronized (gWritten) { gWritten[key] = value ? [value copy] : NSNull.null; }
    [self didChangeValueForKey:key];
    [NSNotificationCenter.defaultCenter postNotificationName:NSUserDefaultsDidChangeNotification object:self];
}
- (void)removeObjectForKey:(NSString *)key { [self setObject:nil forKey:key]; }
- (void)setInteger:(NSInteger)v forKey:(NSString *)key { [self setObject:@(v) forKey:key]; }
- (void)setFloat:(float)v forKey:(NSString *)key { [self setObject:@(v) forKey:key]; }
- (void)setDouble:(double)v forKey:(NSString *)key { [self setObject:@(v) forKey:key]; }
- (void)setBool:(BOOL)v forKey:(NSString *)key { [self setObject:@(v) forKey:key]; }
- (void)setURL:(NSURL *)v forKey:(NSString *)key { [self setObject:v.absoluteString forKey:key]; }

- (id)objectForKey:(NSString *)key {
    id v = [self written:key];
    return v ? (v == NSNull.null ? nil : v) : [super objectForKey:key];
}
- (NSString *)stringForKey:(NSString *)key {
    if (![self written:key]) return [super stringForKey:key];
    id v = [self objectForKey:key];
    return [v isKindOfClass:NSString.class] ? v : [v isKindOfClass:NSNumber.class] ? [v stringValue] : nil;
}
- (NSArray *)arrayForKey:(NSString *)key {
    if (![self written:key]) return [super arrayForKey:key];
    id v = [self objectForKey:key];
    return [v isKindOfClass:NSArray.class] ? v : nil;
}
- (NSArray<NSString *> *)stringArrayForKey:(NSString *)key {
    return [self written:key] ? [self arrayForKey:key] : [super stringArrayForKey:key];
}
- (NSDictionary *)dictionaryForKey:(NSString *)key {
    if (![self written:key]) return [super dictionaryForKey:key];
    id v = [self objectForKey:key];
    return [v isKindOfClass:NSDictionary.class] ? v : nil;
}
- (NSData *)dataForKey:(NSString *)key {
    if (![self written:key]) return [super dataForKey:key];
    id v = [self objectForKey:key];
    return [v isKindOfClass:NSData.class] ? v : nil;
}
- (NSURL *)URLForKey:(NSString *)key {
    if (![self written:key]) return [super URLForKey:key];
    NSString *s = [self stringForKey:key];
    return s ? [NSURL URLWithString:s] : nil;
}
- (NSInteger)integerForKey:(NSString *)key { return [self written:key] ? [[self objectForKey:key] integerValue] : [super integerForKey:key]; }
- (float)floatForKey:(NSString *)key { return [self written:key] ? [[self objectForKey:key] floatValue] : [super floatForKey:key]; }
- (double)doubleForKey:(NSString *)key { return [self written:key] ? [[self objectForKey:key] doubleValue] : [super doubleForKey:key]; }
- (BOOL)boolForKey:(NSString *)key { return [self written:key] ? [[self objectForKey:key] boolValue] : [super boolForKey:key]; }

@end

void OVIsolateDefaultsIfNeeded(void) {
    NSDictionary *env = NSProcessInfo.processInfo.environment;
    if (![env[@"OV_DATA_DIR"] length] && ![env[@"OV_SNAPSHOT_DIR"] length]) return;
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        gWritten = [NSMutableDictionary new];
        object_setClass(NSUserDefaults.standardUserDefaults, OVMemoryDefaults.class);
    });
}
