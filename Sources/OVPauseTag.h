// "[pause 1.5]" / "[пауза 1,5]" in a text (cns_pause.py): the app adds that silence itself, so the tag is not a word —
// it stays out of the character count, the file name and the language detection.
#import <Foundation/Foundation.h>

static inline NSRegularExpression *OVPauseRegex(void) {
    return [NSRegularExpression regularExpressionWithPattern:@"\\[\\s*(?:pause|пауза)(?:\\s+(\\d+(?:[.,]\\d*)?|[.,]\\d+))?\\s*\\]"
                                                     options:NSRegularExpressionCaseInsensitive error:nil];
}

/// "[angry]" / "[злость]" (cns_emotion.py): any one word in brackets that is not a sound the model voices or a pause.
/// Unknown ones count too: the engine drops them, so they are never read aloud.
static inline NSRegularExpression *OVEmotionRegex(void) {
    return [NSRegularExpression regularExpressionWithPattern:@"\\[\\s*(?!(?:laughter|sigh|confirmation-en|question-(?:en|ah|oh|ei|yi)|surprise-(?:ah|oh|wa|yo)|dissatisfaction-hnn|pause|пауза)\\s*\\])\\p{L}(?:\\p{L}|-){1,23}\\s*\\]"
                                                     options:NSRegularExpressionCaseInsensitive error:nil];
}

/// The text without its pause and emotion tags.
static inline NSString *OVStripPauses(NSString *text) {
    if (!text.length || [text rangeOfString:@"["].location == NSNotFound) return text ?: @"";
    NSString *s = [OVPauseRegex() stringByReplacingMatchesInString:text options:0 range:NSMakeRange(0, text.length) withTemplate:@" "];
    s = [OVEmotionRegex() stringByReplacingMatchesInString:s options:0 range:NSMakeRange(0, s.length) withTemplate:@" "];
    s = [s stringByReplacingOccurrencesOfString:@" +(?=[,.!?;:…])" withString:@"" options:NSRegularExpressionSearch range:NSMakeRange(0, s.length)];
    s = [s stringByReplacingOccurrencesOfString:@"[ \t]{2,}" withString:@" " options:NSRegularExpressionSearch range:NSMakeRange(0, s.length)];
    return [s stringByTrimmingCharactersInSet:NSCharacterSet.whitespaceAndNewlineCharacterSet];
}

/// Seconds of silence the tags of a text ask for (0.1…10 each, 1 without a number).
static inline double OVPauseSeconds(NSString *text) {
    double total = 0;
    for (NSTextCheckingResult *m in [OVPauseRegex() matchesInString:text ?: @"" options:0 range:NSMakeRange(0, text.length)]) {
        NSRange r = [m rangeAtIndex:1];
        double s = r.location == NSNotFound ? 1 : [[[text substringWithRange:r] stringByReplacingOccurrencesOfString:@"," withString:@"."] doubleValue];
        total += MIN(10, MAX(0.1, s));
    }
    return total;
}
