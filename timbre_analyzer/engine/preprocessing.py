"""Frozen pitch and scalar loudness normalization from stimulus preparation."""
import numpy as np
from scipy.signal import find_peaks, resample_poly

def db(x):
    return float(20*np.log10(max(float(x), 1e-12)))

def pitch_summary(x, fs=22050):
    """Early-body autocorrelation estimate; diagnostic, not a pitch ground truth."""
    n = 4096
    vals, conf = [], []
    for t in (.06, .12, .20, .30):
        i = int(t*fs)
        a = x[i:i+n].copy()
        if len(a) < n:
            continue
        a -= a.mean()
        ac = np.fft.irfft(abs(np.fft.rfft(a, 2*n))**2, 2*n)[:n]
        ac /= max(ac[0], 1e-12)
        lo, hi = int(fs/1600), int(fs/45)
        peaks, _ = find_peaks(ac[lo:hi])
        peaks += lo
        if not len(peaks):
            continue
        best = float(ac[peaks].max())
        strong = peaks[ac[peaks] >= max(.55, best*.9)]
        if len(strong):
            vals.append(fs / strong[0])
            conf.append(best)
    if not vals:
        return {'f0_hz_estimate': None, 'periodicity': 0., 'pitch_spread_cents': None}
    cents = 1200*np.log2(vals)
    return {'f0_hz_estimate': round(float(np.median(vals)), 3),
            'periodicity': round(float(np.median(conf)), 4),
            'pitch_spread_cents': round(float(np.percentile(cents, 75)-np.percentile(cents, 25)), 2)}

def normalize(x, fs, target=-31.):
    import pyloudnorm as pyln
    meter=pyln.Meter(fs)
    before=float(meter.integrated_loudness(x))
    if not np.isfinite(before):
        raise ValueError('non-finite loudness')
    # Measure on a safely audible scalar reference: absolute gating on very quiet
    # originals otherwise changes which blocks are included when gain is applied.
    reference_gain=.5/max(float(np.max(abs(x))),1e-12)
    shape_loudness=float(meter.integrated_loudness(x*reference_gain))-db(reference_gain)
    wanted=target-shape_loudness
    oversampled=resample_poly(x,4,1)
    peak=float(np.max(abs(oversampled)))
    gain=min(wanted, -2.-db(peak))
    y=x*10**(gain/20)
    # Tiny terminal taper only, well after the measured decay boundary.
    n=min(int(.005*fs),len(y)//10)
    y[-n:]*=np.linspace(1,0,n)
    pcm=np.clip(np.rint(y*32768),-32768,32767).astype(np.int16)
    final=pcm.astype(float)/32768
    return pcm, {'lufs_before':round(before,4), 'lufs_after':round(float(meter.integrated_loudness(final)),4),
                 'gain_db':round(gain,4), 'target_lufs':target, 'peak_limited':gain<wanted-1e-6,
                 'oversampled_peak_after_dbfs':round(db(np.max(abs(resample_poly(final,4,1)))),4)}
