""""File loudness": brings a finished take to a target in LUFS (ITU-R BS.1770-4) with true peaks under -1 dBTP.

params["loudness"] of a request is the target (-16 or -23); without it the sound is left exactly as it was.
numpy and scipy only, imported inside the functions.
"""
import math

TARGETS = (-16.0, -23.0)
CEILING_DB = -1.2  # a meter with another oversampling filter reads a little differently: stay under -1 dBTP


def _k_filter(sr):
    """The two K-weighting biquads (head shelf, RLB high pass) for any rate; at 48 kHz they are the table of BS.1770-4."""
    k, q, gain = math.tan(math.pi * 1681.974450955533 / sr), 0.7071752369554196, 3.999843853973347
    vh = 10 ** (gain / 20)
    vb = vh ** 0.4996667741545416
    a0 = 1 + k / q + k * k
    shelf = [(vh + vb * k / q + k * k) / a0, 2 * (k * k - vh) / a0, (vh - vb * k / q + k * k) / a0,
             1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]
    k, q = math.tan(math.pi * 38.13547087602444 / sr), 0.5003270373238773
    a0 = 1 + k / q + k * k
    return [shelf, [1.0, -2.0, 1.0, 1.0, 2 * (k * k - 1) / a0, (1 - k / q + k * k) / a0]]


def integrated(wav, sr):
    """Integrated loudness of a mono signal in LUFS: 400 ms blocks every 100 ms, gated at -70 LUFS and then 10 LU under
    the mean of what is left. -inf for silence."""
    import numpy as np
    from scipy.signal import sosfilt
    y = sosfilt(np.array(_k_filter(sr)), np.asarray(wav, dtype=np.float64))
    total = np.concatenate([[0.0], np.cumsum(y * y)])
    block, step = int(round(0.4 * sr)), int(round(0.1 * sr))
    if len(y) <= block:
        z = np.array([total[-1] / max(1, len(y))])
    else:
        starts = np.arange(0, len(y) - block + 1, step)
        z = (total[starts + block] - total[starts]) / block
    z = z[z > 10 ** ((-70 + 0.691) / 10)]
    if not len(z):
        return float("-inf")
    z = z[z > z.mean() * 0.1]
    return -0.691 + 10 * math.log10(z.mean())


def _peaks(wav):
    """The true peak around every sample: the largest of it at four times the rate."""
    import numpy as np
    from scipy.signal import resample_poly
    up = np.abs(resample_poly(wav, 4, 1))[: 4 * len(wav)].reshape(-1, 4).max(axis=1)
    return np.maximum(up, np.abs(wav))


def true_peak(wav):
    """dBTP."""
    return 20 * math.log10(float(_peaks(wav).max()) + 1e-12) if len(wav) else float("-inf")


def _limit(wav, sr, ceiling):
    """Look-ahead limiter: the gain is already down when a peak arrives (5 ms) and comes back over about 80 ms."""
    import numpy as np
    from scipy.ndimage import minimum_filter1d, uniform_filter1d
    peaks = _peaks(wav)
    if peaks.max() <= ceiling:
        return wav
    need = np.minimum(1.0, ceiling / np.maximum(peaks, 1e-12))
    hop = max(1, sr // 1000)  # the release is followed in 1 ms steps
    low = np.minimum.reduceat(need, np.arange(0, len(need), hop))
    back, held, out = 1 - math.exp(-1 / 80.0), 1.0, []
    for g in low.tolist():
        held = g if g < held else min(g, held + (1 - held) * back)
        out.append(held)
    gain = np.minimum(need, np.repeat(out, hop)[: len(need)])
    look = 2 * int(0.005 * sr) + 1
    # the minimum over a wider window than the smoothing one keeps the gain at or under what every sample needs
    gain = uniform_filter1d(minimum_filter1d(gain, look), look // 2)
    return wav * gain


def normalize(wav, sr, target):
    """The take at `target` LUFS. The limiter takes some loudness away, so the gain is corrected a few times."""
    import numpy as np
    wav = np.asarray(wav, dtype=np.float32)
    have = integrated(wav, sr) if len(wav) else float("-inf")
    if not math.isfinite(have):
        return wav
    x, ceiling = wav.astype(np.float64), 10 ** (CEILING_DB / 20)
    gain = target - have
    for _ in range(6):
        y = _limit(x * 10 ** (gain / 20), sr, ceiling)
        miss = target - integrated(y, sr)
        if abs(miss) < 0.1:
            break
        gain += miss
    over = true_peak(y) - CEILING_DB
    if over > 0:
        y = y * 10 ** (-over / 20)
    return y.astype(np.float32)


def apply(wav, sr, req):
    """The last step of a take: nothing at all unless the request asks for a loudness."""
    target = (req.get("params") or {}).get("loudness")
    if target is None or float(target) not in TARGETS:
        return wav
    return normalize(wav, sr, float(target))
