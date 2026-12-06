"""Round-two operational audio descriptors, not calibrated psychoacoustic units.

Definitions are independent of P001 ratings; choice of feature families follows
round-one observations. See feature_dictionary.csv and the round-two report.
"""
import numpy as np
from scipy.fft import dct
from scipy.signal import find_peaks
from .timbre_features import spectrum, harmonic_analysis, Settings

EPS = 1e-15
FS, HOP = 22050, 220
DICTIONARY = {}


def register(name, family, label, formula):
    DICTIONARY[name] = {'feature': name, 'family': family, 'label_zh': label, 'definition': formula}


for name, label, formula in [
    ('spectral_entropy', '频谱熵', '-sum(q log q)/log(number of bins)'),
    ('spectral_skewness', '频谱偏斜度', 'third standardized power-weighted frequency moment'),
    ('spectral_kurtosis', '频谱峰度', 'fourth standardized power-weighted frequency moment'),
    ('spectral_crest', '频谱峰均比', 'max(q) * number of bins'),
    ('spectral_hoyer', '频谱稀疏度', '(sqrt(N)-sum(sqrt(q)))/(sqrt(N)-1)'),
    ('spectral_slope_db_oct', '频谱对数斜率', 'OLS of 10log10(q) on log2(f), 200-8000Hz'),
    ('spectral_decrease', '频谱下降量', 'sum((a[k]-a[0])/k)/sum(a[1:]), a=sqrt(P)')]:
    register(name, 'spectral_shape', label, formula+'; median over active frames')

BAND_EDGES = [30, 125, 250, 500, 1000, 2000, 4000, 8000, 10000]
for lo, hi in zip(BAND_EDGES[:-1], BAND_EDGES[1:]):
    register(f'band_clr_{lo}_{hi}', 'auditory_bands', f'{lo}至{hi}Hz频带相对能量',
             f'median(10log10(band fraction+1e-10) - mean over eight bands of 10log10(fraction+1e-10))')
for name, label, formula in [
    ('warmth_db', '温暖频带比例', '10log10(E125-500/E500-2000)'),
    ('brilliance_db', '明亮频带比例', '10log10(E2000-8000/E125-2000)'),
    ('subfundamental_fraction', '基频以下能量比例', 'sum(q at f<0.8*f0)'),
    ('erb_centroid', 'ERB坐标谱重心', 'sum(q*21.4log10(1+0.00437f))'),
    ('erb_spread', 'ERB坐标谱扩展', 'sqrt(sum(q*(ERB(f)-ERB_centroid)^2))'),
    ('erb_entropy', '等ERB频带熵', 'normalized entropy of 24 equal-ERB triangular-band energies'),
    ('erb_compressed_centroid', '压缩频带ERB重心', '24 equal-ERB band centroid, weights=band_power^0.3')]:
    register(name, 'auditory_bands', label, formula+'; median over active frames')

HARMONIC_LABELS = {
    'harmonic_fundamental_fraction': '基音占前八谐波比例', 'harmonic_first2_fraction': '前二谐波比例',
    'harmonic_3_4_fraction': '第三四谐波比例', 'harmonic_5_8_fraction': '第五至八谐波比例',
    'harmonic_even_fraction': '偶次谐波比例', 'harmonic_odd_even_db': '奇偶谐波对数比',
    'harmonic_h2_h1_db': '第二谐波对基音比', 'harmonic_entropy8': '前八谐波熵',
    'harmonic_centroid8': '谐波序号重心', 'harmonic_slope_db_oct': '谐波幅度下降斜率',
    'harmonic_h1_iqr': '基音占比变化范围', 'harmonic_shape_movement': '谐波形状帧间变化'}
for name, label in HARMONIC_LABELS.items():
    register(name, 'harmonic_structure', label,
             'first eight harmonic-mask powers normalized to sum 1; f0 autocorrelation confidence>=0.5, '
             'f0 within 1 semitone of manifest estimate, 8*f0<=10kHz, age>=80ms; at least five frames')

for percentile in [10, 25, 75, 95]:
    register(f'energy_t{percentile}_s', 'temporal_envelope', f'{percentile}%累计能量时间',
             f'time after onset at cumulative waveform energy {percentile}%')
for name, label, formula in [
    ('early50_energy_fraction', '首50毫秒能量比例', 'waveform energy 0-50ms / total post-onset energy'),
    ('early100_energy_fraction', '首100毫秒能量比例', 'waveform energy 0-100ms / total post-onset energy'),
    ('envelope_kurtosis', '包络能量峰度比', 'mean(x^4)/mean(x^2)^2, post-onset'),
    ('decay_curvature_db', '衰减曲率', 'broadband dB/s slope 200-500ms minus slope 50-200ms')]:
    register(name, 'temporal_envelope', label, formula)
for band, label in [('full', '全频'), ('low', '低频30至500Hz'), ('mid', '中频500至2000Hz'), ('high', '高频2000至10000Hz')]:
    register(f'decay_{band}_db_s', 'temporal_envelope', label+'衰减斜率', 'OLS slope of 10log10(frame band power) against seconds, 80-500ms, >=8 active frames')
    register(f'time_centroid_{band}_s', 'temporal_envelope', label+'半秒能量重心', 'energy-weighted mean frame age, 0-500ms active frames')
register('high_low_decay_difference', 'temporal_envelope', '高低频衰减斜率差', 'decay_high_db_s - decay_low_db_s')
register('high_low_time_difference', 'temporal_envelope', '高低频能量重心差', 'time_centroid_high_s - time_centroid_low_s')

for pair in ['early_body', 'body_late']:
    for name, label in [('js', '频谱JS散度'), ('cosine_distance', '频谱余弦距离'), ('centroid_change_oct', '谱重心变化倍频程')]:
        register(f'{pair}_{name}', 'spectral_evolution', ('起音到音体' if pair == 'early_body' else '音体到尾部')+label,
                 'power spectra normalized within phase; E=0-50ms, B=80-200ms, L=200-500ms; each >=2 active frames')

for i in range(1, 14):
    for suffix, label in [('median', '中位数'), ('iqr', '四分位距')]:
        register(f'mfcc{i:02d}_{suffix}', 'cepstral', f'第{i}倒谱系数{label}',
                 '32 triangular mel filters 30-10000Hz; natural-log band power; orthonormal DCT-II; c0 omitted; active frames')

for name, label in [('roughness_proxy_body', '音体峰对粗糙度代理'), ('roughness_proxy_early', '起音峰对粗糙度代理'),
                    ('roughness_proxy_change', '峰对粗糙度变化')]:
    register(name, 'roughness_proxy', label,
             'Vassilakis pair formula on top <=32 separated FFT peaks within 50dB; '
             'amplitudes normalized to sum 1 per frame; 4096 Hann/20ms hop; no SPL or masking calibration')


def peak_roughness(freq, amp):
    """Gain invariant, Vassilakis-shaped operational proxy; not asper units."""
    amp = np.asarray(amp, dtype=float)
    amp = amp/max(amp.sum(), EPS)
    i, j = np.triu_indices(len(amp), 1)
    if not len(i):
        return 0.0
    minimum, maximum = np.minimum(amp[i], amp[j]), np.maximum(amp[i], amp[j])
    s = .24/(.0207*np.minimum(freq[i], freq[j])+18.96)
    d = s*np.abs(freq[i]-freq[j])
    value = (minimum*maximum)**.1*.5*(2*minimum/np.maximum(minimum+maximum, EPS))**3.11
    return float(np.sum(value*(np.exp(-3.5*d)-np.exp(-5.75*d))))


def slope(time, values, mask, minimum=8):
    if mask.sum() < minimum:
        return np.nan
    a, b = time[mask], values[mask]
    return float(np.sum((a-a.mean())*(b-b.mean()))/np.sum((a-a.mean())**2))


def extract_extended(audio, meta, spectral_window=1024, body_start=.08, body_end=.20):
    x = np.asarray(audio, dtype=float)
    if len(x) < FS*.2 or not np.all(np.isfinite(x)) or np.std(x) < 1e-12:
        raise ValueError('Need >=0.2s finite, non-silent audio')
    x = (x-x.mean())/np.sqrt(np.mean(x*x))*.1
    p, f, rms = spectrum(x, FS, spectral_window, HOP, 10000)
    q = p/np.maximum(p.sum(1, keepdims=True), EPS)
    age = np.arange(len(p))*HOP/FS-(float(meta['onset_s'])-float(meta['start_s']))
    active = (age >= 0) & (rms >= rms.max()*10**(-45/20))
    masks = {'early': active & (age < .05), 'body': active & (age >= body_start) & (age < body_end),
             'late': active & (age >= .2) & (age < .5)}
    out = {}
    def median(name, values, mask=active):
        v = np.asarray(values)[mask]
        v = v[np.isfinite(v)]
        out[name] = float(np.median(v)) if len(v) >= 2 else np.nan
    c = q@f
    spread = np.sqrt(np.sum(q*(f-c[:, None])**2, axis=1))
    median('spectral_entropy', -np.sum(q*np.log(np.maximum(q, EPS)), axis=1)/np.log(len(f)))
    median('spectral_skewness', np.sum(q*(f-c[:, None])**3, axis=1)/np.maximum(spread**3, EPS))
    median('spectral_kurtosis', np.sum(q*(f-c[:, None])**4, axis=1)/np.maximum(spread**4, EPS))
    median('spectral_crest', q.max(1)*len(f))
    median('spectral_hoyer', (np.sqrt(len(f))-np.sqrt(q).sum(1))/(np.sqrt(len(f))-1))
    sel = (f >= 200) & (f <= 8000)
    logf = np.log2(f[sel]); logf -= logf.mean()
    median('spectral_slope_db_oct', (10*np.log10(np.maximum(q[:, sel], 1e-12)))@logf/(logf@logf))
    amp = np.sqrt(p)
    median('spectral_decrease', np.sum((amp[:, 1:]-amp[:, :1])/np.arange(1, len(f)), axis=1)/np.maximum(amp[:, 1:].sum(1), EPS))
    fractions = np.column_stack([q[:, (f >= lo) & (f < hi)].sum(1) for lo, hi in zip(BAND_EDGES[:-1], BAND_EDGES[1:])])
    clr = 10*np.log10(fractions+1e-10)
    clr -= clr.mean(1, keepdims=True)
    for j, (lo, hi) in enumerate(zip(BAND_EDGES[:-1], BAND_EDGES[1:])):
        median(f'band_clr_{lo}_{hi}', clr[:, j])
    def bandfrac(lo, hi):
        return q[:, (f >= lo) & (f < hi)].sum(1)
    median('warmth_db', 10*np.log10((bandfrac(125, 500)+1e-10)/(bandfrac(500, 2000)+1e-10)))
    median('brilliance_db', 10*np.log10((bandfrac(2000, 8000)+1e-10)/(bandfrac(125, 2000)+1e-10)))
    median('subfundamental_fraction', bandfrac(30, .8*float(meta['f0_hz_estimate'])))
    erb = lambda hz: 21.4*np.log10(1+.00437*hz)
    e = erb(f)
    ec = q@e
    median('erb_centroid', ec)
    median('erb_spread', np.sqrt(np.sum(q*(e-ec[:, None])**2, axis=1)))
    edges = np.linspace(erb(30), erb(10000), 26)
    bank = np.array([np.maximum(0, np.minimum((e-edges[j])/(edges[j+1]-edges[j]),
                                             (edges[j+2]-e)/(edges[j+2]-edges[j+1]))) for j in range(24)])
    ep = p@bank.T
    eq = ep/np.maximum(ep.sum(1, keepdims=True), EPS)
    median('erb_entropy', -np.sum(eq*np.log(np.maximum(eq, EPS)), axis=1)/np.log(24))
    compression = ep**.3
    median('erb_compressed_centroid', compression@edges[1:-1]/np.maximum(compression.sum(1), EPS))
    mel = lambda hz: 2595*np.log10(1+hz/700)
    invmel = lambda m: 700*(10**(m/2595)-1)
    medges = invmel(np.linspace(mel(30), mel(10000), 34))
    mbank = np.array([np.maximum(0, np.minimum((f-medges[j])/(medges[j+1]-medges[j]),
                                              (medges[j+2]-f)/(medges[j+2]-medges[j+1]))) for j in range(32)])
    ceps = dct(np.log(np.maximum(p@mbank.T, EPS)), type=2, norm='ortho', axis=1)[:, 1:14]
    for j in range(13):
        median(f'mfcc{j+1:02d}_median', ceps[:, j])
        out[f'mfcc{j+1:02d}_iqr'] = float(np.ptp(np.percentile(ceps[active, j], [25, 75])))
    start = max(0, round((float(meta['onset_s'])-float(meta['start_s']))*FS))
    energy = x[start:]**2
    cdf = np.cumsum(energy)/energy.sum()
    for percentile in [10, 25, 75, 95]:
        out[f'energy_t{percentile}_s'] = float(np.searchsorted(cdf, percentile/100)/FS)
    out['early50_energy_fraction'] = float(energy[:round(.05*FS)].sum()/energy.sum())
    out['early100_energy_fraction'] = float(energy[:round(.1*FS)].sum()/energy.sum())
    out['envelope_kurtosis'] = float(np.mean(energy**2)/np.mean(energy)**2)
    for name, lo, hi in [('full', 30, 10000), ('low', 30, 500), ('mid', 500, 2000), ('high', 2000, 10000)]:
        bp = p[:, (f >= lo) & (f < hi)].sum(1)
        db = 10*np.log10(np.maximum(bp, EPS))
        out[f'decay_{name}_db_s'] = slope(age, db, active & (age >= .08) & (age < .5))
        m = active & (age < .5)
        out[f'time_centroid_{name}_s'] = float(age[m]@bp[m]/max(bp[m].sum(), EPS))
        if name == 'full':
            out['decay_curvature_db'] = slope(age, db, masks['late'])-slope(age, db, active & (age >= .05) & (age < .2))
    out['high_low_decay_difference'] = out['decay_high_db_s']-out['decay_low_db_s']
    out['high_low_time_difference'] = out['time_centroid_high_s']-out['time_centroid_low_s']
    phase = {}
    for name, m in masks.items():
        value = p[m].sum(0)
        phase[name] = value/max(value.sum(), EPS) if m.sum() >= 2 else np.full(len(f), np.nan)
    for first, second in [('early', 'body'), ('body', 'late')]:
        aa, bb = phase[first], phase[second]
        middle = (aa+bb)/2
        out[f'{first}_{second}_js'] = float(.5*np.sum(aa*np.log(np.maximum(aa, EPS)/np.maximum(middle, EPS))) +
                                               .5*np.sum(bb*np.log(np.maximum(bb, EPS)/np.maximum(middle, EPS))))
        out[f'{first}_{second}_cosine_distance'] = float(1-aa@bb/max(np.linalg.norm(aa)*np.linalg.norm(bb), EPS))
        out[f'{first}_{second}_centroid_change_oct'] = float(np.log2((bb@f)/(aa@f)))

    hp, hf, hrms = spectrum(x, FS, 4096, HOP, 10000)
    track, confidence, *_ = harmonic_analysis(x, Settings())
    good = active & (age >= .08) & np.isfinite(track) & (confidence >= .5)
    good &= (np.abs(12*np.log2(track/float(meta['f0_hz_estimate']))) <= 1) & (8*track <= 10000)
    indices = np.flatnonzero(good)
    h = np.full((len(p), 8), np.nan)
    for j in indices:
        number = np.rint(hf/track[j]).astype(int)
        width = np.minimum(np.maximum(2*FS/4096, .015*hf), .30*track[j])
        mask = np.abs(hf-number*track[j]) <= width
        h[j] = [hp[j, mask & (number == k)].sum() for k in range(1, 9)]
    good &= np.nansum(h, axis=1) > EPS
    h = h/np.maximum(np.nansum(h, axis=1, keepdims=True), EPS)
    if good.sum() >= 5:
        v = h[good]
        out['harmonic_fundamental_fraction'] = float(np.median(v[:, 0]))
        out['harmonic_first2_fraction'] = float(np.median(v[:, :2].sum(1)))
        out['harmonic_3_4_fraction'] = float(np.median(v[:, 2:4].sum(1)))
        out['harmonic_5_8_fraction'] = float(np.median(v[:, 4:].sum(1)))
        out['harmonic_even_fraction'] = float(np.median(v[:, 1::2].sum(1)))
        out['harmonic_odd_even_db'] = float(np.median(10*np.log10((v[:, ::2].sum(1)+1e-10)/(v[:, 1::2].sum(1)+1e-10))))
        out['harmonic_h2_h1_db'] = float(np.median(10*np.log10((v[:, 1]+1e-10)/(v[:, 0]+1e-10))))
        out['harmonic_entropy8'] = float(np.median(-np.sum(v*np.log(np.maximum(v, EPS)), axis=1)/np.log(8)))
        out['harmonic_centroid8'] = float(np.median(v@np.arange(1, 9)))
        logh = np.log2(np.arange(1, 9)); logh -= logh.mean()
        out['harmonic_slope_db_oct'] = float(np.median(10*np.log10(np.maximum(v, 1e-10))@logh/(logh@logh)))
        out['harmonic_h1_iqr'] = float(np.ptp(np.percentile(v[:, 0], [25, 75])))
        pair = good[1:] & good[:-1]
        out['harmonic_shape_movement'] = float(np.median(.5*np.sum(np.abs(np.diff(h, axis=0)), axis=1)[pair])) if pair.sum() >= 3 else np.nan
    else:
        out.update({name: np.nan for name in HARMONIC_LABELS})
    rvals = np.full(len(p), np.nan)
    for j in np.flatnonzero(active & (age < .5))[::2]:
        peaks, _ = find_peaks(hp[j], distance=2)
        peaks = peaks[hp[j, peaks] >= hp[j].max()*1e-5]
        peaks = peaks[np.argsort(hp[j, peaks])[-32:]]
        rvals[j] = peak_roughness(hf[peaks], np.sqrt(hp[j, peaks]))
    median('roughness_proxy_body', rvals, masks['body'])
    median('roughness_proxy_early', rvals, masks['early'])
    out['roughness_proxy_change'] = out['roughness_proxy_body']-out['roughness_proxy_early']
    assert set(out) == set(DICTIONARY), (set(out)-set(DICTIONARY), set(DICTIONARY)-set(out))
    return out
