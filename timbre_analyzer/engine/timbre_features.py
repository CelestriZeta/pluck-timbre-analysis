"""Gain-invariant timbre descriptors and six unvalidated, mechanism-led candidates.

All spectra use power. Harmonic residual means energy outside an operational
harmonic mask, not a physical separation of instrument noise. No affect labels.
"""
from dataclasses import dataclass, asdict
from math import gcd
import warnings
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly, find_peaks
from scipy.ndimage import minimum_filter1d
from scipy.fft import dct

EPS = 1e-12


@dataclass(frozen=True)
class Settings:
    sample_rate: int = 22050
    hop: int = 220
    spectral_window: int = 1024
    attack_window: int = 512
    harmonic_window: int = 4096
    min_f0: float = 45.0
    max_f0: float = 1400.0
    voiced_threshold: float = 0.50
    gate_db: float = -45.0
    high_band_hz: float = 3000.0
    upper_hz: float = 10000.0
    early_s: float = 0.05
    body_start_s: float = 0.08
    body_end_s: float = 0.20
    persistence_s: float = 0.10


CANDIDATES = {
    "soft": ["soft_attack_balance", "soft_spectral_transport"],
    "thin": ["thin_low_support_deficit", "thin_low_support_drop"],
    "pure": ["pure_persistent_harmonicity", "pure_shape_stability"],
}


def read_audio(path, target_fs=22050):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", wavfile.WavFileWarning)
        fs, x = wavfile.read(path)
    dtype = str(x.dtype)
    if np.issubdtype(x.dtype, np.integer):
        if x.dtype == np.uint8:
            x = (x.astype(float) - 128) / 128
        else:
            x = x.astype(float) / (np.iinfo(x.dtype).max + 1)
    else:
        x = x.astype(float)
    channels = 1 if x.ndim == 1 else x.shape[1]
    if channels > 1:
        x = x.mean(axis=1)
    metadata = {"source_rate_hz": int(fs), "source_channels": channels,
                "source_dtype": dtype, "original_duration_s": len(x) / fs,
                "original_rms_dbfs": float(20*np.log10(np.sqrt(np.mean(x*x)) + EPS)),
                "peak_abs": float(np.max(np.abs(x)))}
    if fs != target_fs:
        g = gcd(int(fs), int(target_fs))
        x = resample_poly(x, target_fs // g, int(fs) // g)
    return x, metadata


def frames(x, n, hop):
    x = np.pad(x, (n//2, n//2), mode="reflect" if len(x) > 1 else "constant")
    return np.lib.stride_tricks.sliding_window_view(x, n)[::hop].copy()


def spectrum(x, fs, n, hop, upper):
    a = frames(x, n, hop)
    power = np.abs(np.fft.rfft(a*np.hanning(n), axis=1))**2
    f = np.fft.rfftfreq(n, 1/fs)
    keep = (f >= 30) & (f <= upper)
    return power[:, keep], f[keep], np.sqrt(np.mean(a*a, axis=1))


def harmonic_analysis(x, cfg):
    a = frames(x, cfg.harmonic_window, cfg.hop)
    a -= a.mean(axis=1, keepdims=True)
    # Raw autocorrelation for periodicity; long windows keep low fundamentals resolvable.
    ac = np.fft.irfft(np.abs(np.fft.rfft(a, n=2*cfg.harmonic_window, axis=1))**2,
                      n=2*cfg.harmonic_window, axis=1)[:, :cfg.harmonic_window]
    ac /= np.maximum(ac[:, :1], EPS)
    lo, hi = int(cfg.sample_rate/cfg.max_f0), int(cfg.sample_rate/cfg.min_f0)
    f0 = np.full(len(a), np.nan)
    confidence = np.zeros(len(a))
    for i, curve in enumerate(ac):
        peaks, _ = find_peaks(curve[lo:hi+1])
        peaks += lo
        if not len(peaks):
            continue
        best = curve[peaks].max()
        if best < cfg.voiced_threshold:
            continue
        # Shortest strong period reduces octave-down errors, without assuming an instrument pitch.
        lag = int(peaks[np.flatnonzero(curve[peaks] >= .90*best)[0]])
        confidence[i] = curve[lag]
        if confidence[i] < cfg.voiced_threshold:
            continue
        den = curve[lag-1] - 2*curve[lag] + curve[lag+1]
        shift = .5*(curve[lag-1]-curve[lag+1])/den if abs(den) > EPS else 0
        f0[i] = cfg.sample_rate/(lag + np.clip(shift, -.5, .5))
    power = np.abs(np.fft.rfft(a*np.hanning(cfg.harmonic_window), axis=1))**2
    freq = np.fft.rfftfreq(cfg.harmonic_window, 1/cfg.sample_rate)
    keep = (freq >= 30) & (freq <= cfg.upper_hz)
    power, freq = power[:, keep], freq[keep]
    residual = np.full(len(a), np.nan)
    partials = np.full((len(a), 12), np.nan)
    inharmonicity = np.full(len(a), np.nan)
    for i in np.flatnonzero(np.isfinite(f0)):
        fundamental = f0[i]
        k = np.rint(freq/fundamental).astype(int)
        # 2 bins for leakage, capped to prevent a low-F0 mask occupying the whole spectrum.
        width = np.minimum(np.maximum(2*cfg.sample_rate/cfg.harmonic_window,
                                      .015*freq), .30*fundamental)
        harmonic = (k >= 1) & (np.abs(freq - k*fundamental) <= width)
        residual[i] = 1 - power[i, harmonic].sum()/max(power[i].sum(), EPS)
        for h in range(1, 13):
            partials[i, h-1] = power[i, harmonic & (k == h)].sum()
        if 12*fundamental > cfg.upper_hz:
            # A fixed 12-partial support measure is not comparable beyond the analysis bandwidth.
            partials[i] = np.nan
        if power[i, harmonic].sum() > EPS:
            inharmonicity[i] = np.sum(power[i, harmonic]*np.abs(freq[harmonic]-k[harmonic]*fundamental)) / (power[i, harmonic].sum()*fundamental)
    return f0, confidence, residual, partials, inharmonicity


def _summary(out, name, values, active):
    v = np.asarray(values)[active]
    v = v[np.isfinite(v)]
    out[name + "_median"] = float(np.median(v)) if len(v) else np.nan
    out[name + "_iqr"] = float(np.subtract(*np.percentile(v, [75, 25]))) if len(v) else np.nan


def extract_features(audio, cfg=Settings()):
    x = np.asarray(audio, dtype=float)
    if len(x) < cfg.sample_rate//5 or not np.all(np.isfinite(x)):
        raise ValueError("Need at least 0.2 s of finite audio")
    original_rms = np.sqrt(np.mean(x*x))
    if original_rms < EPS:
        raise ValueError("Silent stimulus")
    # One scalar only: no compression, equalization, denoising, time stretching or added reverb.
    x = (x - x.mean()) / original_rms * .1
    p, f, rms = spectrum(x, cfg.sample_rate, cfg.spectral_window, cfg.hop, cfg.upper_hz)
    time = np.arange(len(p))*cfg.hop/cfg.sample_rate
    active = rms >= rms.max()*10**(cfg.gate_db/20)
    q = p / np.maximum(p.sum(axis=1, keepdims=True), EPS)
    centroid = q @ f
    spread = np.sqrt(np.sum(q*(f[None, :]-centroid[:, None])**2, axis=1))
    flatness = np.exp(np.mean(np.log(np.maximum(p, EPS)), axis=1)) / np.maximum(p.mean(axis=1), EPS)
    cdf = np.cumsum(q, axis=1)
    rolloff = f[np.argmax(cdf >= .85, axis=1)]
    flux = np.r_[0, np.sqrt(np.sum(np.diff(np.sqrt(q), axis=0)**2, axis=1))]
    high = q[:, f >= cfg.high_band_hz].sum(axis=1)
    out = {"duration_s": len(x)/cfg.sample_rate,
           "rms_dbfs": float(20*np.log10(original_rms + EPS)),
           "active_fraction": float(active.mean())}
    for name, values in [("centroid", centroid), ("spread", spread), ("flatness", flatness),
                         ("rolloff", rolloff), ("flux", flux), ("high_fraction", high)]:
        _summary(out, name, values, active)
    out["temporal_centroid"] = float(np.sum(time*rms*rms)/max(np.sum(rms*rms), EPS))
    out["crest_factor"] = float(np.max(np.abs(x))/np.sqrt(np.mean(x*x)))

    # MFCC baseline excludes c0 (overall energy), with robust level and temporal-change statistics.
    mel = lambda hz: 2595*np.log10(1+hz/700)
    invmel = lambda m: 700*(10**(m/2595)-1)
    edges = invmel(np.linspace(mel(30), mel(cfg.upper_hz), 34))
    bank = np.array([np.maximum(0, np.minimum((f-edges[i])/(edges[i+1]-edges[i]),
                                             (edges[i+2]-f)/(edges[i+2]-edges[i+1]))) for i in range(32)])
    cepstra = dct(np.log(np.maximum(p @ bank.T, EPS)), type=2, norm="ortho", axis=1)[:, 1:14]
    for i in range(13):
        _summary(out, f"mfcc{i+1:02d}", cepstra[:, i], active)
        out[f"mfcc{i+1:02d}_delta_abs"] = float(np.median(np.abs(np.diff(cepstra[:, i]))))

    # Local onsets describe repeated phrase articulation, not one global envelope attack.
    novelty = np.convolve(flux, np.ones(3)/3, mode="same")
    peaks, _ = find_peaks(novelty, prominence=max(float(novelty.max())*.12, .01),
                          distance=max(1, round(.12*cfg.sample_rate/cfg.hop)))
    first = int(np.flatnonzero(active)[0])
    onsets = np.unique(np.r_[first, peaks[peaks > first+3]])
    onsets = onsets[active[onsets]]
    onset_times = time[onsets]
    out["onset_rate"] = float(len(onsets)/out["duration_s"])
    ages = time - onset_times[np.maximum(0, np.searchsorted(onset_times, time, side="right")-1)]
    body = active & (ages >= cfg.body_start_s)
    attack_times = []
    for a, b in zip(onsets, np.r_[onsets[1:], len(time)]):
        env = rms[a:b]
        if len(env) < 3:
            continue
        peak = int(np.argmax(env[:max(2, round(.15*cfg.sample_rate/cfg.hop))]))
        early = np.flatnonzero(env[:peak+1] >= .1*env[peak])
        attack_times.append(max((peak-int(early[0]))*cfg.hop/cfg.sample_rate, cfg.hop/cfg.sample_rate))
    out["log_attack_time"] = float(np.log10(np.median(attack_times))) if attack_times else np.nan

    f0, conf, residual, partials, inh = harmonic_analysis(x, cfg)
    voiced = active & np.isfinite(f0)
    harmonic_body = body & voiced
    out["voiced_fraction"] = float(voiced.sum()/max(active.sum(), 1))
    out["harmonic_body_fraction"] = float(harmonic_body.sum()/max(active.sum(), 1))
    out["onset_count"] = int(len(onsets))
    pitch = 69 + 12*np.log2(f0/440)
    for name, values in [("pitch", pitch), ("residual", residual), ("inharmonicity", inh)]:
        _summary(out, name, values, voiced)
    hq = partials / np.maximum(np.nansum(partials, axis=1, keepdims=True), EPS)
    valid = harmonic_body & np.all(np.isfinite(hq), axis=1) & (np.nansum(partials, axis=1) > EPS)
    low = np.nansum(hq[:, :4], axis=1)
    lowq = partials[:, :4] / np.maximum(np.nansum(partials[:, :4], axis=1, keepdims=True), EPS)
    occupancy = np.exp(-np.nansum(lowq*np.log(np.maximum(lowq, EPS)), axis=1))/4
    support = low * occupancy
    for name, values in [("low_harmonic_fraction", low), ("low_harmonic_occupancy", occupancy),
                         ("tristimulus1", hq[:, 0]), ("tristimulus2", np.nansum(hq[:, 1:4], axis=1))]:
        _summary(out, name, values, valid)

    # Candidate softness: high-frequency temporal concentration and directional spectral transport.
    ap, af, _ = spectrum(x, cfg.sample_rate, cfg.attack_window, cfg.hop, cfg.upper_hz)
    aq = ap/np.maximum(ap.sum(axis=1, keepdims=True), EPS)
    balance, transport, support_drop = [], [], []
    for j, start in enumerate(onset_times):
        end = onset_times[j+1] if j+1 < len(onset_times) else out["duration_s"]
        e = (time >= start) & (time < start+cfg.early_s) & (time < end) & active
        b = (time >= start+cfg.body_start_s) & (time < start+cfg.body_end_s) & (time < end) & active
        if e.sum() < 2 or b.sum() < 3:
            continue
        earlyp, bodyp = ap[e].sum(axis=0), ap[b].sum(axis=0)
        hfe = earlyp[af >= cfg.high_band_hz].sum()
        hfb = bodyp[af >= cfg.high_band_hz].sum()
        concentration = (hfe+EPS)/(hfe+hfb+EPS) / ((earlyp.sum()+EPS)/(earlyp.sum()+bodyp.sum()+EPS))
        balance.append(-np.log10(max(concentration, EPS)))
        ec = np.cumsum(earlyp/max(earlyp.sum(), EPS))
        bc = np.cumsum(bodyp/max(bodyp.sum(), EPS))
        transport.append(-float(np.sum(np.maximum(bc-ec, 0)*np.gradient(af))/cfg.upper_hz))
        # Fixed within-note windows prevent ordinary melodic F0 shifts becoming "support loss".
        h_early = (time >= start+.04) & (time < start+.10) & (time < end) & valid
        h_late = (time >= start+.12) & (time < start+.30) & (time < end) & valid
        if h_early.sum() >= 2 and h_late.sum() >= 3:
            cents = abs(np.nanmedian(pitch[h_early])-np.nanmedian(pitch[h_late]))*100
            if cents <= 50:
                support_drop.append(float(np.median(support[h_early])-np.median(support[h_late])))
    out["soft_attack_balance"] = float(np.median(balance)) if balance else np.nan
    out["soft_spectral_transport"] = float(np.median(transport)) if transport else np.nan
    out["thin_low_support_deficit"] = float(1-np.median(support[valid])) if valid.sum() >= 5 else np.nan
    out["thin_low_support_drop"] = float(np.median(support_drop)) if support_drop else np.nan

    # Persistent residual: local minimum requires residual energy to survive for a whole 100-ms span.
    width = max(3, round(cfg.persistence_s*cfg.sample_rate/cfg.hop))
    if width % 2 == 0:
        width += 1
    residual_floor = minimum_filter1d(np.where(harmonic_body, residual, -1), size=width, mode="constant", cval=-1)
    good_floor = (residual_floor >= 0) & harmonic_body
    out["pure_persistent_harmonicity"] = float(1-np.mean(residual_floor[good_floor])) if good_floor.sum() >= 5 else np.nan
    # Pitch-aligned harmonic shapes compared only inside voiced, post-onset, near-constant-pitch pairs.
    pair = valid[1:] & valid[:-1] & (np.abs(np.diff(pitch)) <= .5)
    pair &= np.diff(ages) > 0  # never compare across a detected re-excitation
    movement = .5*np.sum(np.abs(np.diff(hq, axis=0)), axis=1)
    out["pure_shape_stability"] = float(1-np.median(movement[pair])) if pair.sum() >= 5 else np.nan
    out["candidate_onset_pairs"] = int(len(balance))
    out["candidate_support_pairs"] = int(len(support_drop))
    out["candidate_harmonic_frames"] = int(valid.sum())
    out["candidate_persistence_frames"] = int(good_floor.sum())
    return out


def exploratory_low_harmonic_persistence(audio, cfg=Settings()):
    """Round-2, data-informed candidate: NOT an independently validated discovery.

    Keep low-order energy dominance only when it survives a full local 100-ms
    interval. Unlike low-order entropy, this does not penalize a strong fundamental.
    """
    x = np.asarray(audio, dtype=float)
    x = (x-x.mean()) / max(np.sqrt(np.mean(x*x)), EPS) * .1
    f0, _, _, partials, _ = harmonic_analysis(x, cfg)
    _, _, rms = spectrum(x, cfg.sample_rate, cfg.spectral_window, cfg.hop, cfg.upper_hz)
    valid = (rms >= rms.max()*10**(cfg.gate_db/20)) & np.isfinite(f0)
    valid &= np.all(np.isfinite(partials), axis=1) & (np.nansum(partials, axis=1) > EPS)
    fraction = np.nansum(partials[:, :4], axis=1)/np.maximum(np.nansum(partials, axis=1), EPS)
    size = max(3, round(cfg.persistence_s*cfg.sample_rate/cfg.hop))
    if size % 2 == 0:
        size += 1
    floor = minimum_filter1d(np.where(valid, fraction, -1), size=size, mode="constant", cval=-1)
    available = floor >= 0
    return {"soft_low_harmonic_persistence_exploratory": float(np.mean(floor[available])) if available.sum() >= 5 else np.nan,
            "persistence_valid_fraction": float(available.mean())}


def configuration():
    return {"settings": asdict(Settings()), "candidate_groups": CANDIDATES,
            "status": "Exploratory candidates; novelty and perceptual validity are not established."}
