"""In-memory analysis adapter around the frozen research implementations."""
from io import BytesIO
from pathlib import Path
import hashlib
import json
import math
import warnings
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly, find_peaks
from scipy.ndimage import uniform_filter1d
from .legacy_features import event_features
from .extended_features import extract_extended
from .preprocessing import normalize, pitch_summary
from .timbre_features import spectrum

APP = Path(__file__).resolve().parents[1]
REFERENCE = json.loads((APP/'research/reference.json').read_text(encoding='utf-8'))
MODELS = json.loads((APP/'research/models.json').read_text(encoding='utf-8'))
IDENTITIES = json.loads((APP/'research/sample_identity.json').read_text(encoding='utf-8'))


def finite_json(value):
    if isinstance(value, dict):
        return {str(k): finite_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, np.ndarray)):
        return [finite_json(v) for v in value]
    if isinstance(value, (float, np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return value


def decode_wav(payload):
    if len(payload) > 48*1024**2:
        raise ValueError('文件超过48 MB，请先选择较短音频。')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', wavfile.WavFileWarning)
            fs, raw = wavfile.read(BytesIO(payload))
    except (ValueError, EOFError, OSError) as exc:
        raise ValueError('无法读取WAV。请使用未压缩PCM或浮点WAV，或在页面中重新选择音频。') from exc
    if not 8000 <= fs <= 192000:
        raise ValueError('支持8–192 kHz采样率的音频。')
    if raw.ndim not in (1, 2) or (raw.ndim == 2 and raw.shape[1] > 8):
        raise ValueError('支持单声道或不超过8个声道的音频。')
    if len(raw) == 0 or len(raw)/fs > 120:
        raise ValueError('请选择不超过120秒的音频，再截取单次发声。')
    channels = 1 if raw.ndim == 1 else raw.shape[1]
    if np.issubdtype(raw.dtype, np.integer):
        x = (raw.astype(float)-128)/128 if raw.dtype == np.uint8 else raw.astype(float)/(np.iinfo(raw.dtype).max+1)
    else:
        x = raw.astype(float)
    if not np.all(np.isfinite(x)):
        raise ValueError('音频包含无效数值，无法分析。')
    clipped = float(np.mean(np.abs(x) >= .999))
    downmix = '单声道' if channels == 1 else '声道平均'
    if channels > 1:
        mean = x.mean(axis=1)
        energies = np.mean(x*x, axis=0)
        if np.mean(mean*mean) < .25*np.max(energies):
            channel = int(np.argmax(energies))
            x = x[:, channel]
            downmix = f'使用第{channel+1}声道（避免声道相消）'
        else:
            x = mean
    return int(fs), x, channels, downmix, clipped


def auto_onset(x, fs):
    env = np.sqrt(np.maximum(uniform_filter1d(x*x, max(3, round(.005*fs))), 0))
    peak = float(env.max())
    floor = float(np.percentile(env, 10))
    threshold = max(peak*.18, min(floor*3, peak*.5), 1e-9)
    crossed = np.flatnonzero(env >= threshold)
    return float(crossed[0]/fs) if len(crossed) else 0.0


def strong_attacks(x, fs):
    hop = max(1, round(.005*fs))
    env = np.sqrt(np.maximum(uniform_filter1d(x*x, max(3, round(.015*fs)))[::hop], 0))
    peaks, _ = find_peaks(env, prominence=max(env.max()*.24, 1e-10), distance=max(1, round(.14*fs/hop)))
    accepted = []
    for p in peaks:
        low = float(np.min(env[max(0, p-round(.12*fs/hop)):p+1]))
        if env[p] >= env.max()*.3 and env[p] > max(low*2.5, 1e-10):
            accepted.append(float(p*hop/fs))
    return accepted


def score_features(features):
    scores = {}
    for attribute, model in MODELS.items():
        estimate = model['parameters'][0]['intercept']
        imputed = []
        for p in model['parameters']:
            name = p['feature']
            if name.startswith('missingindicator_'):
                raw = features.get(name.removeprefix('missingindicator_'), np.nan)
                value = float(not np.isfinite(raw))
            else:
                value = features.get(name, np.nan)
                if not np.isfinite(value):
                    imputed.append(name)
                    value = p['imputation_median']
            z = (value-p['training_mean'])/p['training_scale']
            estimate += p['standardized_beta']*z
        scores[attribute] = {'value': float(np.clip(estimate, 1, 7)), 'mae': model['mae'], 'imputed': imputed}
    return scores


def wave_peaks(x, bins=1000):
    edges = np.linspace(0, len(x), min(bins, len(x))+1, dtype=int)
    return [[float(x[a:b].min()), float(x[a:b].max())] for a, b in zip(edges[:-1], edges[1:]) if b > a]


def chart_data(x, fs, onset):
    power, freq, rms = spectrum(x, fs, 1024, 220, 10000)
    time = np.arange(len(power))*220/fs
    age = time-onset
    active = (age >= 0) & (rms >= rms.max()*10**(-45/20))
    logf = np.geomspace(max(30, freq[0]), freq[-1], 150)
    indices = np.unique(np.linspace(0, len(power)-1, min(400, len(power)), dtype=int))
    db = 10*np.log10(np.maximum(power[indices], 1e-18))
    db -= db.max()
    heat = np.array([np.interp(logf, freq, row) for row in db]).T
    curves = {}
    for name, mask in [('all', active), ('early', active & (age < .05)),
                       ('body', active & (age >= .08) & (age < .20))]:
        if mask.sum() >= 2:
            p = power[mask].sum(axis=0)
            p /= max(p.sum(), 1e-15)
            curves[name] = 10*np.log10(np.maximum(np.interp(logf, freq, p), 1e-12))
        else:
            curves[name] = None
    return {'spectrogram': {'times': time[indices], 'frequencies': logf, 'db': np.clip(heat, -80, 0)},
            'spectrum': {'frequencies': logf, 'curves': curves},
            'envelope': {'times': time, 'db': 20*np.log10(np.maximum(rms/rms.max(), 1e-5))}}


def analyze_audio(payload, start=0.0, end=None, manual_onset=None):
    fs, original, channels, downmix, clipped_full = decode_wav(payload)
    full_duration = len(original)/fs
    end = full_duration if end is None else float(end)
    start = float(start)
    if not np.isfinite([start, end]).all() or start < 0 or end > full_duration+.002 or end <= start:
        raise ValueError('片段起止时间无效，请在音频时长内选择。')
    begin, finish = round(start*fs), min(len(original), round(end*fs))
    raw = original[begin:finish].copy()
    duration = len(raw)/fs
    if not .35 <= duration <= 12:
        raise ValueError('请选择0.35–12秒的片段；研究参考评分适用于约0.5–6秒的单次拨弦。')
    if np.sqrt(np.mean(raw*raw)) < 1e-7 or np.std(raw) < 1e-9:
        raise ValueError('片段近似静音，请选择包含清晰声音的区域。')
    digest = hashlib.sha256(payload).hexdigest()
    identity = IDENTITIES.get(digest) if begin == 0 and finish == len(original) else None
    if manual_onset is not None:
        onset = float(manual_onset)
        alignment = '手动定位'
    elif identity:
        onset = identity['onset_s']
        alignment = '研究样本原始映射'
    else:
        onset = auto_onset(raw, fs)
        alignment = '自动估计'
    if not np.isfinite(onset) or not 0 <= onset <= duration-.15:
        raise ValueError('起音位置太靠近片段结尾，请扩大结束时间或调整起音。')
    divisor = math.gcd(fs, 22050)
    signal = resample_poly(raw, 22050//divisor, fs//divisor) if fs != 22050 else raw.copy()
    raw_signal = signal.copy()
    pitch = pitch_summary(signal[max(0, round((onset-.035)*22050)):], 22050)
    f0 = identity['f0_hz'] if identity else pitch['f0_hz_estimate']
    pitch_reliable = f0 is not None and (bool(identity) or pitch['periodicity'] >= .5)
    messages, blockers = [], []
    if not pitch_reliable:
        blockers.append('没有检测到足够稳定的基频，谐波参数与参考评分暂不显示。')
    clipped = float(np.mean(np.abs(raw) >= .999))
    if clipped > .0001:
        blockers.append('片段存在明显削波，建议使用未失真的录音。')
    attacks = strong_attacks(raw, fs)
    if len(attacks) > 1 and not identity:
        blockers.append('检测到多次明显发声，请缩小片段至一次拨弦后重新分析。')
    domain = REFERENCE['domains']
    if not domain['duration_s']['min']-.02 <= duration <= domain['duration_s']['max']+.02:
        blockers.append('片段时长超出研究参考范围；可以查看图像和参数，评分暂不显示。')
    if fs < 22050:
        blockers.append('原采样率低于22.05 kHz，高频信息不足，评分暂不显示。')
    if onset > .15:
        blockers.append('起音前留白较长，请把片段起点移至起音前约35毫秒。')
    if identity:
        normalization = {'lufs_after': identity['lufs'], 'gain_db': 0.0, 'already_research_stimulus': True}
    else:
        try:
            pcm, normalization = normalize(raw.copy(), fs)
            normalized = pcm.astype(float)/32768
            signal = resample_poly(normalized, 22050//divisor, fs//divisor) if fs != 22050 else normalized
        except (ValueError, OverflowError) as exc:
            normalization = {'lufs_after': None, 'gain_db': None}
            blockers.append('片段过短或响度测量不稳定，保留参数分析，评分暂不显示。')
    if f0:
        midi = 69+12*np.log2(f0/440)
        if not domain['pitch_midi']['min'] <= midi <= domain['pitch_midi']['max']:
            blockers.append('估计音高超出研究样本范围，评分暂不显示。')
    meta = {'onset_s': onset, 'start_s': 0, 'f0_hz_estimate': f0 or 220.0}
    values = {**event_features(signal, meta), **extract_extended(signal, meta)}
    if not pitch_reliable:
        for key in list(values):
            if key.startswith('harmonic_') or key in ['pitch_midi', 'relative_centroid', 'low_support_deficit', 'low_band_sustain_db', 'low4_fraction', 'subfundamental_fraction']:
                values[key] = np.nan
    if onset <= .005 and not identity:
        messages.append('起音接近片段开头，请确认没有截掉最初的瞬态。')
    scores = score_features(values) if not blockers else {key: {'value': None, 'mae': model['mae'], 'imputed': []} for key, model in MODELS.items()}
    parameters = []
    for description in REFERENCE['features']:
        value = values.get(description['key'], np.nan)
        reference = description['reference']
        percentile = 100*np.searchsorted(reference, value, side='right')/len(reference) if np.isfinite(value) else None
        parameters.append({**{k: v for k, v in description.items() if k != 'reference'}, 'value': value, 'percentile': percentile})
    response = {'version': REFERENCE['version'], 'audio_sha256': digest,
                'audio': {'duration_s': full_duration, 'selected_duration_s': duration, 'start_s': start, 'end_s': finish/fs,
                          'sample_rate': fs, 'channels': channels, 'downmix': downmix,
                          'original_rms_dbfs': float(20*np.log10(np.sqrt(np.mean(raw*raw)))),
                          'clipped_fraction': clipped, 'f0_hz': f0 if pitch_reliable else None,
                          'periodicity': pitch['periodicity'], 'onset_s': onset, 'alignment': alignment,
                          'normalization': normalization, 'research_sample': identity['sample_id'] if identity else None},
                'quality': {'score_available': not blockers, 'messages': messages, 'blockers': blockers, 'attack_count': len(attacks)},
                'scores': scores, 'parameters': parameters,
                'waveform': {'peaks': wave_peaks(raw_signal), 'duration_s': duration},
                'charts': chart_data(signal, 22050, onset),
                'features': values,
                'research': {'listener': 'P001', 'sounds': 184, 'codes': 23,
                             'model': '传统Ridge综合模型；并非仅用界面展示参数计算。',
                             'caveat': '个人模型的内部留组误差不是当前声音的置信区间；单薄度为探索性参考。'}}
    return finite_json(response)
