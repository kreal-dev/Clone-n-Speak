#import <Cocoa/Cocoa.h>
#import "OVStore.h"

NS_ASSUME_NONNULL_BEGIN

/// VoxCPM2, the second speech engine: the settings of the Speech page as an engine request. Defaults keys: speechEngine
/// ("omnivoice" | "voxcpm2" | "edge"), voxMode ("clone" | "ultimate"), voxInstruction, voxDesign, voxCfg, voxSteps, voxRetry, voxLive.
@interface OVVox : NSObject
+ (BOOL)selected;                                 // chosen on the Speech page
+ (NSArray<NSString *> *)languages;               // the 30 it was taught
+ (nullable NSDictionary *)modelSpec;             // {path, lora}; nil while the model is not downloaded
/// Makes a "synth" request one for VoxCPM2: model, engine, voice (nil = a new voice from the description) and its own settings.
/// `mood` is an id of +[OVSettings moods]: the voice's own recording of it is used, else the mood is said to the model in words.
/// `live`: send the take in pieces while it is being spoken.
+ (void)fillRequest:(NSMutableDictionary *)req voice:(nullable OVVoice *)voice mood:(nullable NSString *)mood live:(BOOL)live;
/// Voices made from a description ("designed/" of the app's folder, written by the engine): {id, description, language, text, audio}.
+ (NSString *)designedFolder;
+ (NSArray<NSDictionary *> *)designedCards;
+ (NSString *)designDescription;                  // the words in the field now
+ (nullable NSDictionary *)chosenCard;            // the one that speaks; defaults key "designedId"
+ (void)chooseCard:(NSString *)identifier;
/// The "design" part of a request without a voice: the chosen card, else the engine makes one and keeps to it.
+ (NSDictionary *)design;
/// A voice VoxCPM2 can speak with: it reads the sample itself, a voice profile is not needed.
+ (BOOL)canUse:(nullable OVVoice *)voice;
@end

/// The VoxCPM2 part of the Settings card: how to say it / the description of a new voice, closeness, playback while speaking.
@interface OVVoxPanel : NSObject
@property (readonly) NSView *view;
@property (copy, nullable) void (^onChange)(void);
@property (copy, nullable) void (^onCreate)(void);                    // "Create voices"
@property (copy, nullable) void (^onPlay)(NSString *path);            // ▶ of a card
@property (copy, nullable) void (^onSave)(NSDictionary *card);        // "Save as voice…" of the chosen card
/// While voices are being made (or anything else runs) the button waits.
@property (nonatomic) BOOL busy;
- (void)reloadCards;
- (void)refreshForVoice:(nullable OVVoice *)voice;
/// OmniVoice without cloning: only the description and the cards.
- (void)refreshDescribedOnly;
/// The mood presets do nothing in an exact copy, unless the voice has its own recordings of them.
- (BOOL)hidesMoodForVoice:(nullable OVVoice *)voice;
@end

/// Plays a take while VoxCPM2 is still speaking it. The model can be slower than speech, so playing starts only when what is
/// already here outlasts the wait for the rest (its length is guessed from the text), and pauses when it runs dry.
@interface OVLivePlayer : NSObject
+ (instancetype)shared;
@property (readonly) BOOL playing;
- (void)beginExpecting:(double)seconds;           // a new take; also stops the previous one
/// The take is finished. YES when it is being heard already, so the file need not play.
- (BOOL)finish;
- (void)stop;
/// Seconds of sound to have before playing: what is left takes longer to make than to hear when the model is slow.
+ (double)reserveForGot:(double)got spent:(double)spent expected:(double)expected;
@end

NS_ASSUME_NONNULL_END
