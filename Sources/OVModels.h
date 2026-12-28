#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

extern NSNotificationName const OVModelsDidChangeNotification;

/// The numbers are kept in custom-models.plist: new kinds go to the end. OVModelVox is VoxCPM2, the second speech engine,
/// OVModelVoxLoRA an adapter for it (lora_weights.safetensors), OVModelLoRA one for OmniVoice (PEFT), OVModelMore a model of
/// the catalog's family "more" (engine "more").
typedef NS_ENUM(NSInteger, OVModelKind) { OVModelTTS, OVModelASR, OVModelLoRA, OVModelVox, OVModelVoxLoRA, OVModelMore };

@interface OVModel : NSObject
@property (copy) NSString *repo;            // HuggingFace repo id
@property (copy) NSString *title;
@property (copy) NSString *details;
@property OVModelKind kind;
@property long long approxBytes;
@property BOOL recommended, custom;
@property BOOL catalog;                     // discovered on Hugging Face, not added yet
@property BOOL hidden;                      // dependency, not listed (audio tokenizer)
@property BOOL trained;                     // made on the Training page: listed while its folder is there
@property (copy) NSArray<NSString *> *languages;
@property NSInteger downloads;
@property (readonly) BOOL ukrainian;

// installation
@property (nullable, copy) NSString *localPath;     // snapshot folder usable by from_pretrained
@property (readonly) BOOL installed;
@property (nullable, copy) NSString *catalogId;     // its entry in voice-models.json
@property (copy) NSArray<NSString *> *needs;        // repositories downloaded together with it
@property (nullable, copy) NSString *downloadFolder; // "Download to another folder…"
@property (nullable, copy) NSString *missingVolume; // it was found on this disk, which is not connected now

// download
@property BOOL downloading;
@property double progress;
@property long long received, total;
@property (nullable, copy) NSString *downloadStatus, *error;
@end

/// Models live in the standard Hugging Face hub cache (~/.cache/huggingface/hub),
/// in the same layout huggingface_hub / VoiceStudio use, so downloads are shared.
@interface OVModels : NSObject
+ (instancetype)shared;
+ (NSString *)hubCache;
/// The folder the user chose in Settings (defaults key hfCacheDir), or nil for the default one.
+ (nullable NSString *)hubCacheOverride;
/// Chooses the model folder (nil = back to the default), stops the engine so it restarts with the new HF_HUB_CACHE,
/// rescans and posts OVModelsDidChangeNotification.
+ (void)setHubCacheOverride:(nullable NSString *)path;
/// Pure form of +hubCache: override (already tilde-expanded or not) → HF_HUB_CACHE → HF_HOME/hub → <home>/.cache/huggingface/hub.
+ (NSString *)hubCacheWithOverride:(nullable NSString *)override environment:(NSDictionary<NSString *, NSString *> *)env home:(NSString *)home;
/// The name of the external volume a folder lives on when that volume is not connected (/Volumes/<name>/… and no
/// /Volumes/<name>), else nil. `volumesRoot` is "/Volumes" (a parameter for tests).
+ (nullable NSString *)disconnectedVolumeForFolder:(NSString *)path volumesRoot:(NSString *)volumesRoot;
/// The warning of Settings and Setup for the current model folder, or nil when its volume is there.
+ (nullable NSString *)hubCacheWarning;
/// Free bytes on the volume that holds `path` (the nearest existing parent is asked); -1 when unknown.
+ (long long)freeBytesForFolder:(NSString *)path;
/// Where models are looked for: the chosen folder, the Hugging Face default cache, the folders of defaults key modelFolders.
+ (NSArray<NSString *> *)searchFolders;
/// The snapshot of `repo` in the first of `folders` that holds a complete one.
+ (nullable NSString *)snapshotOfRepo:(NSString *)repo inFolders:(NSArray<NSString *> *)folders complete:(BOOL (^)(NSString *dir))complete;
/// The disconnected disk `repo` was last found on (`locations`: repo → folder), else nil.
+ (nullable NSString *)disconnectedVolumeForRepo:(NSString *)repo locations:(NSDictionary<NSString *, NSString *> *)locations
                                     volumesRoot:(NSString *)volumesRoot;
/// "https://…" only. A plain http endpoint, a missing scheme or a missing host is refused.
+ (BOOL)endpointIsSecure:(NSString *)endpoint;

@property (readonly) NSArray<OVModel *> *all;
- (NSArray<OVModel *> *)modelsOfKind:(OVModelKind)kind;         // listed (non-catalog, non-hidden)
- (NSArray<OVModel *> *)catalogOfKind:(OVModelKind)kind;        // discovered on HF
@property (readonly) BOOL catalogLoading;
@property (readonly, nullable) NSString *catalogError;
- (void)refreshCatalog;

/// Selected models (TTS/ASR fall back to the first installed one; LoRA may be none).
@property (nullable, readonly) OVModel *ttsModel, *asrModel, *loraModel;
@property (nullable, readonly) OVModel *voxModel, *voxLoRA;   // the same for VoxCPM2
/// Selected LoRA even while it is still downloading.
@property (nullable, readonly) OVModel *loraSelection;
- (nullable OVModel *)loraSelectionOfKind:(OVModelKind)kind;   // OVModelLoRA or OVModelVoxLoRA
- (void)clearLoRAOfKind:(OVModelKind)kind;
- (void)select:(OVModel *)m;
- (void)selectLoRA:(nullable OVModel *)m;   // downloads it automatically if needed

- (void)rescan;
- (void)download:(OVModel *)m;
/// Downloads into `folder` (laid out like the Hugging Face cache) and remembers the folder.
- (void)download:(OVModel *)m toFolder:(NSString *)folder;
/// The model engine "more" speaks with (defaults key moreModel = catalog id); nil while the chosen one is downloading.
@property (nullable, readonly) OVModel *moreModel;
/// The chosen one, installed or not.
@property (nullable, readonly) OVModel *moreSelection;
- (nullable OVModel *)modelForCatalogId:(NSString *)identifier;   // the installed one first
/// {path, id} of moreModel; nil while there is none.
- (nullable NSDictionary *)moreSpec;
/// Makes a "synth" request one for engine "more".
- (void)fillMoreRequest:(NSMutableDictionary *)request;
- (void)cancelDownload:(OVModel *)m;
- (BOOL)remove:(OVModel *)m error:(NSError **)error;
- (nullable OVModel *)addCustomRepo:(NSString *)repo kind:(OVModelKind)kind;
- (void)removeCustom:(OVModel *)m;
- (nullable OVModel *)modelForRepo:(NSString *)repo;

/// "owner/repo" from owner/repo, huggingface.co or hf.co links (also /tree/…, /blob/…, /resolve/…); nil for anything else.
+ (nullable NSString *)repoFromHuggingFaceString:(NSString *)s;
/// Checks on Hugging Face that the repository holds a PEFT adapter, then adds it as a LoRA (a repeat does not duplicate).
/// Completion runs on the main queue: the model, or a plain error that says what to do.
- (void)addLoRAFromString:(NSString *)s completion:(void (^)(OVModel *_Nullable model, NSString *_Nullable error))completion;
/// Replaceable JSON GET used by addLoRAFromString (tests run offline); nil means the real one.
@property (nullable, copy) void (^jsonFetcher)(NSURL *url, NSDictionary *_Nullable headers, void (^done)(id _Nullable json, NSError *_Nullable error));

/// Calls `ready` once a Whisper model is installed, downloading the recommended one if needed.
- (void)whenASRReady:(void (^)(OVModel *_Nullable asr, NSString *_Nullable error))ready;
@end

NS_ASSUME_NONNULL_END
