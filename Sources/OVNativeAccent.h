#import <Foundation/Foundation.h>

NS_ASSUME_NONNULL_BEGIN

extern NSNotificationName const OVNativeAccentDidChangeNotification;

/// What the line under the voice says about a text and the chosen voice.
typedef NS_ENUM(NSInteger, OVAccentLine) {
    OVAccentLineRecorded,   // only the language of the recording: the text is in the same one (or unknown)
    OVAccentLineInVoice,    // spoken in the text's language in this voice
    OVAccentLineOff,        // the person switched it off: the original accent stays
    OVAccentLineKeeps,      // a mood's own recording or VoxCPM2's exact copy: spoken straight from the sample
    OVAccentLineDownload,   // Seed-VC is missing: the original accent stays until it is downloaded
};
/// `recorded` / `spoken`: languages of the sample and of the text (nil: unknown). `narrated`: the chosen engine has a
/// narrator for `spoken`, so the download would change something; `direct`: no narrator, whatever is installed.
/// `trained`: the engine speaks from a sample trained for `spoken`.
OVAccentLine OVAccentLineFor(NSString *_Nullable recorded, NSString *_Nullable spoken, BOOL accented, BOOL trained,
                             BOOL installed, BOOL enabled, BOOL narrated, BOOL direct);
/// Seed-VC comes with the setup only for someone who has nothing yet: not set up, no voice, no recording.
BOOL OVSetupIsNewUser(BOOL engineMissing, BOOL hasSpeechModel, NSUInteger voices, NSUInteger takes);

/// The native narrator of pronunciation training, an optional download (~2.7 GB): a native speaker's reading is given
/// the voice of the sample by Seed-VC (GPL-3.0, its own PyTorch environment, run as a separate program).
@interface OVNativeAccent : NSObject
+ (instancetype)shared;
@property (readonly) BOOL installed, installing;
@property (readonly) double progress;
@property (readonly, copy) NSString *step;
@property (readonly, nullable, copy) NSString *error;
/// What training sends as "native" (Seed-VC's Python and folder); nil until installed.
- (nullable NSDictionary *)workerSpec;
/// Adds what accent removal needs to a finished synth request: Seed-VC, when installed, and Whisper, when downloaded.
/// Nothing changes for a request whose voice is not being cleaned (no "adapt_prompt").
+ (void)attach:(NSMutableDictionary *)request;
- (void)install;
- (BOOL)remove:(NSError **)error;
@end

NS_ASSUME_NONNULL_END
