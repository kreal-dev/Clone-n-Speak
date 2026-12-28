#import "OVStore.h"

NS_ASSUME_NONNULL_BEGIN

/// The sample files of a voice: what a new recording may replace, and when the old one goes.

/// Writes `wav` as the sample of `v`. A sample the voice already holds stays until "Clone voice": the new one is kept
/// beside it (reference.new.wav). Without OmniVoice any saved sample is held, whatever the text field says.
/// `fresh`: a new recording or import, not the improved or restored version of the current one.
BOOL OVKeepSample(OVVoice *v, NSString *wav, BOOL fresh, BOOL omniVoice, NSError *_Nullable *_Nullable error);

/// "Clone voice" without OmniVoice: `audio` (cut to `trimmed` when it was long, the full recording then stays as the
/// original) becomes the voice's sample. `pending`: the new sample beside the old one, or nil.
void OVAdoptSample(OVVoice *v, NSString *audio, NSString *_Nullable pending, NSString *_Nullable trimmed);

NS_ASSUME_NONNULL_END
