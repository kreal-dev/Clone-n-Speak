#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

/// The catalog of speech models (voice-models.json, shared with Windows and Linux): the entries that exist for the Mac.
/// Callers that are also built without it (tests with their own file lists) reach it through OVCatalog, so they link without it.
@interface OVVoiceCatalog : NSObject
/// The bundled catalog, without the entries whose "mac" is null; empty when the file is missing.
+ (NSArray<NSDictionary *> *)entries;
+ (NSArray<NSDictionary *> *)readModelsAtPath:(NSString *)path;
+ (nullable NSDictionary *)modelWithId:(NSString *)identifier;
+ (BOOL)model:(nullable NSDictionary *)model knows:(NSString *)language;
/// The models that know `language`: downloaded first, then tried by us, fitting `gigabytes` of memory, not
/// limited to personal use, smaller.
+ (NSArray<NSDictionary *> *)modelsForLanguage:(NSString *)language installed:(NSSet<NSString *> *)installed
                                        memory:(double)gigabytes models:(NSArray<NSDictionary *> *)models;
/// Names of the model's languages, alphabetically; the language of the text (when the model knows it) on top.
+ (NSArray<NSString *> *)languageNamesOf:(NSDictionary *)model textLanguage:(nullable NSString *)language
                                  nameOf:(NSString *(^)(NSString *code))name;
@end

/// nil (every message answers nil) in a binary built without OVVoiceCatalog.m.
#define OVCatalog ((Class)NSClassFromString(@"OVVoiceCatalog"))

NS_ASSUME_NONNULL_END
