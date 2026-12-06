"""Frozen P001 event feature implementation, unchanged equations."""
import numpy as np
from scipy.ndimage import uniform_filter1d
from .timbre_features import Settings, spectrum, harmonic_analysis

def event_features(audio, m, high_hz=3000.0, window=1024):
    fs, hop = 22050, 220
    original_rms = np.sqrt(np.mean(audio**2))
    x = (audio-audio.mean()) / max(original_rms, 1e-12)*.1
    power, f, rms = spectrum(x, fs, window, hop, 10000)
    # spectrum() pads symmetrically; frame centres start at t=0.
    time = np.arange(len(power))*hop/fs
    onset = float(m['onset_s'])-float(m['start_s'])
    age = time-onset
    active = (age >= 0) & (rms >= rms.max()*10**(-45/20))
    q = power/np.maximum(power.sum(1, keepdims=True), 1e-12)
    centroid = q@f
    hf = q[:, f >= high_hz].sum(1)
    flat = np.exp(np.mean(np.log(np.maximum(power, 1e-20)), axis=1))/np.maximum(power.mean(1), 1e-20)
    rolloff = f[np.argmax(np.cumsum(q, axis=1) >= .85, axis=1)]
    flux = np.r_[0, np.sqrt(np.sum(np.diff(np.sqrt(q), axis=0)**2, axis=1))]
    f0 = float(m['f0_hz_estimate'])
    out = {'duration_s': len(audio)/fs, 'rms_dbfs': float(20*np.log10(original_rms+1e-12)),
           'pitch_midi': float(69+12*np.log2(f0/440)),
           'centroid_hz': float(np.median(centroid[active])),
           'centroid_iqr_hz': float(np.ptp(np.percentile(centroid[active], [25, 75]))),
           'spread_hz': float(np.median(np.sqrt(np.sum(q*(f[None, :]-centroid[:, None])**2, axis=1))[active])),
           'rolloff85_hz': float(np.median(rolloff[active])),
           'high_fraction': float(np.median(hf[active])), 'flatness': float(np.median(flat[active])),
           'flux': float(np.median(flux[active])),
           'crest_factor': float(np.max(np.abs(x))/np.sqrt(np.mean(x*x)))}
    segment = x[max(0, round(onset*fs)):]
    out['zcr'] = float(np.mean(np.signbit(segment[1:]) != np.signbit(segment[:-1])))
    energy = segment**2
    cum = np.cumsum(energy)/energy.sum()
    out['temporal_centroid_s'] = float(np.arange(len(segment))@energy/fs/energy.sum())
    for label, frac in [('energy_t50_s', .5), ('energy_t90_s', .9)]:
        out[label] = float(np.searchsorted(cum, frac)/fs)
    env = np.sqrt(np.maximum(uniform_filter1d(x*x, size=round(.005*fs)), 0))
    start, end = max(0, round((onset-.02)*fs)), min(len(x), round((onset+.15)*fs))
    peak = start+int(np.argmax(env[start:end]))
    rise = env[start:peak+1]
    t10 = start+int(np.flatnonzero(rise >= .1*env[peak])[0])
    t90 = start+int(np.flatnonzero(rise >= .9*env[peak])[0])
    out['log_attack_s'] = float(np.log10(max((t90-t10)/fs, 1/fs)))
    early = active & (age < .05)
    body = active & (age >= .08) & (age < .20)
    late = active & (age >= .20) & (age < .50)
    def fraction(mask, band):
        return float(power[mask][:, band].sum()/max(power[mask].sum(), 1e-20)) if mask.sum() >= 2 else np.nan
    he, hb = fraction(early, f >= high_hz), fraction(body, f >= high_hz)
    out['relative_centroid'] = float(np.log2(out['centroid_hz']/f0))
    out['attack_hf_excess_db'] = float(10*np.log10((he+1e-8)/(hb+1e-8)))
    out['body_hf_drop'] = he-hb
    lowband = f <= min(4*f0, 10000)
    out['low_support_deficit'] = 1-fraction(body, lowband)
    if body.sum() >= 2 and late.sum() >= 2:
        lowpower = power[:, lowband].sum(1)
        out['low_band_sustain_db'] = float(10*np.log10((lowpower[late].mean()+1e-12)/(lowpower[body].mean()+1e-12)))
    else:
        out['low_band_sustain_db'] = np.nan
    _, confidence, residual, partials, inh = harmonic_analysis(x, Settings())
    valid = active & (age >= .08) & (confidence >= .5) & np.isfinite(residual)
    out['harmonic_residual'] = float(np.median(residual[valid])) if valid.sum() >= 5 else np.nan
    out['inharmonicity'] = float(np.nanmedian(inh[valid])) if valid.sum() >= 5 else np.nan
    valid12 = valid & np.all(np.isfinite(partials), axis=1) & (np.nansum(partials, axis=1) > 1e-12)
    out['low4_fraction'] = float(np.median(partials[valid12, :4].sum(1)/partials[valid12].sum(1))) if valid12.sum() >= 5 else np.nan
    out['harmonic_valid_fraction'] = float(valid.mean())
    return out
