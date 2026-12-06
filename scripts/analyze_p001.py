"""Offline, exploratory single-listener analysis; never changes collected data.

python scripts/analyze_p001.py [--reuse-features]
See analysis/p001/研究说明.md for estimands, equations and limitations.
"""
import argparse
import csv
import hashlib
import importlib.metadata
import inspect
import json
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.stats import rankdata, spearmanr, kendalltau, t, false_discovery_control
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold, LeaveOneGroupOut, GridSearchCV
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from threadpoolctl import threadpool_limits

from timbre_features import Settings, read_audio, spectrum, harmonic_analysis

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / 'data/annotation_brightness_softness_thinness_v1'
OUT = ROOT / 'analysis/p001'
WORDS = ['brightness', 'softness', 'thinness']
SEED = 20261202
CONTROLS = ['pitch_midi', 'duration_s', 'rms_dbfs']
BASE = ['centroid_hz', 'centroid_iqr_hz', 'spread_hz', 'rolloff85_hz',
        'high_fraction', 'flatness', 'flux', 'zcr', 'crest_factor',
        'log_attack_s', 'temporal_centroid_s', 'energy_t50_s', 'energy_t90_s',
        'harmonic_residual', 'inharmonicity', 'low4_fraction']
CANDIDATES = ['relative_centroid', 'attack_hf_excess_db', 'body_hf_drop',
              'low_support_deficit', 'low_band_sustain_db']
FEATURES = BASE + CANDIDATES
TARGET_CANDIDATES = {
    'brightness': ['relative_centroid', 'body_hf_drop'],
    'softness': ['attack_hf_excess_db', 'body_hf_drop'],
    'thinness': ['low_support_deficit', 'low_band_sustain_db'],
}


def load(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def save(name, rows):
    if not rows:
        return
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with (OUT/name).open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: ('' if isinstance(v, (float, np.floating)) and not np.isfinite(v) else v)
                        for k, v in r.items()})


def dump(name, obj):
    (OUT/name).write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def corr(x, y):
    if len(x) < 4 or min(np.std(x), np.std(y)) < 1e-10:
        return np.nan
    return float(spearmanr(x, y).statistic)


def audit():
    manifest = load(PACK/'researcher/manifest.csv')
    lookup = {r['sample_id']: r for r in manifest}
    assert len(lookup) == len(manifest)
    trials, mismatches, hashes, backup_checks = [], [], {}, 0
    for file in sorted((PACK/'listener/P001').glob('*_ratings.csv')):
        backup_path = file.with_name(file.name.replace('_ratings.csv', '_backup.json'))
        backup = json.loads(backup_path.read_text(encoding='utf-8-sig'))
        hashes[str(file.relative_to(ROOT))] = sha(file)
        hashes[str(backup_path.relative_to(ROOT))] = sha(backup_path)
        schedule = {s['trial_id']: s for s in backup['schedule']}
        for r in load(file):
            m = lookup[r['sample_id']]
            assert r['rater_id'] == 'P001' and r['dataset_version'] == 'bst-v1-20261129'
            assert r['block'] == m['block'] == backup['block']
            b, s = backup['responses'][r['trial_id']], schedule[r['trial_id']]
            assert s['id'] == r['sample_id'] and s['repeat'] == (r['hidden_repeat'] == 'true')
            for k in WORDS + ['sample_id', 'invalid_reason', 'saved_at', 'comment', 'play_count']:
                if str(b[k]) != r[k]:
                    mismatches.append([file.name, r['trial_id'], k])
                backup_checks += 1
            valid = bool(r['saved_at']) and not r['invalid_reason']
            for k in WORDS:
                r[k] = float(r[k]) if r[k] else np.nan
                valid &= np.isfinite(r[k]) and 1 <= r[k] <= 7 and r[k].is_integer()
            r.update(valid=bool(valid), hidden_repeat=r['hidden_repeat'] == 'true',
                     duration_s=float(m['duration_s']), code=m['code'],
                     listened_fraction=min(float(r['played_seconds'])/float(m['duration_s']), 1.0))
            trials.append(r)
    assert not mismatches, mismatches
    keys = [(r['dataset_version'], r['rater_id'], r['block'], r['trial_id']) for r in trials]
    assert len(keys) == len(set(keys))
    for m in manifest:
        path = PACK/'listener'/m['audio_path']
        assert sha(path) == m['output_sha256'], m['sample_id']
    hashes['data/annotation_brightness_softness_thinness_v1/researcher/manifest.csv'] = sha(PACK/'researcher/manifest.csv')
    formal = [r for r in trials if r['block'] != 'pilot']
    first = [r for r in formal if not r['hidden_repeat'] and r['valid']]
    assert len(first) == len({r['sample_id'] for r in first}) == 184
    dump('data_audit.json', {
        'presentations': len(trials), 'formal_presentations': len(formal),
        'formal_unique': len(first), 'formal_hidden_repeats': sum(r['hidden_repeat'] for r in formal),
        'pilot_presentations': len(trials)-len(formal), 'valid_presentations': sum(r['valid'] for r in trials),
        'codes': len({r['code'] for r in first}),
        'condition_groups': len({lookup[r['sample_id']]['suggested_repeat_group'] for r in first}),
        'source_files': len({lookup[r['sample_id']]['source_id'] for r in first}),
        'csv_json_fields_checked': backup_checks, 'csv_json_mismatches': mismatches,
        'audio_hashes_verified': len(manifest),
        'human_review_status': dict(Counter(m['human_review_status'] for m in manifest)),
        'listened_fraction_below_80pct': sum(r['listened_fraction'] < .8 for r in formal),
        'listened_fraction_below_95pct': sum(r['listened_fraction'] < .95 for r in formal),
        'input_sha256': hashes,
        'rating_min_saved_at': min(r['saved_at'] for r in trials),
        'rating_max_saved_at': max(r['saved_at'] for r in trials),
        'notes': 'No exclusions based on score disagreement; review metadata pending is retained and disclosed.'})
    save('trials_audited.csv', trials)
    return manifest, trials


def quadratic_kappa(a, b):
    counts = np.zeros((7, 7))
    for x, y in zip(a, b):
        counts[int(x)-1, int(y)-1] += 1
    w = (np.arange(7)[:, None]-np.arange(7)[None, :])**2/36
    expected = np.outer(counts.sum(1), counts.sum(0))/counts.sum()
    den = np.sum(w*expected)
    return float(1-np.sum(w*counts)/den) if den else np.nan


def reliability(trials):
    first = {r['sample_id']: r for r in trials if not r['hidden_repeat'] and r['valid']}
    pairs, summaries = [], []
    for r in trials:
        if r['hidden_repeat'] and r['valid'] and r['sample_id'] in first:
            a = first[r['sample_id']]
            for word in WORDS:
                pairs.append({'phase': 'pilot' if r['block'] == 'pilot' else 'formal',
                              'block': r['block'], 'sample_id': r['sample_id'], 'code': r['code'],
                              'word': word, 'first': a[word], 'repeat': r[word], 'difference': r[word]-a[word]})
    for phase in ['formal', 'pilot']:
        for word in WORDS:
            rr = [r for r in pairs if r['phase'] == phase and r['word'] == word]
            a, b = np.array([[r['first'], r['repeat']] for r in rr]).T
            d = b-a
            summaries.append({'phase': phase, 'word': word, 'pairs': len(a),
                              'mae': float(np.abs(d).mean()), 'rmse': float(np.sqrt(np.mean(d*d))),
                              'exact_fraction': float(np.mean(d == 0)), 'within_one_fraction': float(np.mean(np.abs(d) <= 1)),
                              'mean_repeat_minus_first': float(d.mean()),
                              'spearman': corr(a, b), 'quadratic_weighted_kappa': quadratic_kappa(a, b)})
    save('repeat_pairs.csv', pairs)
    save('reliability.csv', summaries)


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


def design_controls(rows, include_code=True):
    pitch = rankdata([r['pitch_midi'] for r in rows])
    pitch = (pitch-pitch.mean())/max(pitch.std(), 1e-12)
    columns = [np.ones(len(rows)), pitch, pitch*pitch]
    for key in ['duration_s', 'rms_dbfs']:
        columns.append(rankdata([r[key] for r in rows])/len(rows))
    for key in (['code'] if include_code else []) + ['block', 'dynamics_from_filename']:
        values = [r[key] for r in rows]
        columns += [np.array(values) == v for v in sorted(set(values))[1:]]
    return np.column_stack(columns).astype(float)


def rank_fit(x, y, z, groups):
    """FWL rank residual correlation and CR1 cluster-robust slope t test."""
    x, y = rankdata(x), rankdata(y)
    rx = x-z@np.linalg.lstsq(z, x, rcond=None)[0]
    ry = y-z@np.linalg.lstsq(z, y, rcond=None)[0]
    if min(np.std(rx), np.std(ry)) < 1e-9:
        return np.nan, np.nan
    beta = rx@ry/(rx@rx)
    error = ry-beta*rx
    unique = sorted(set(groups))
    scores = np.array([np.sum((rx*error)[np.asarray(groups) == g]) for g in unique])
    n, k, g = len(x), np.linalg.matrix_rank(np.column_stack([z, x])), len(unique)
    se = np.sqrt(g/(g-1)*(n-1)/(n-k)*np.sum(scores*scores))/(rx@rx)
    p = float(2*t.sf(abs(beta/se), g-1)) if se > 0 else np.nan
    return float(np.corrcoef(rx, ry)[0, 1]), p


def cluster_ci(x, y, groups, n_boot=2000):
    rng = np.random.default_rng(SEED)
    ids = [np.flatnonzero(np.asarray(groups) == g) for g in sorted(set(groups))]
    values = []
    for draw in rng.integers(0, len(ids), (n_boot, len(ids))):
        idx = np.concatenate([ids[j] for j in draw])
        values.append(corr(x[idx], y[idx]))
    return np.nanpercentile(values, [2.5, 97.5])


def associations(rows, ci=True):
    output = []
    for word in WORDS:
        for feature in FEATURES:
            rr = [r for r in rows if np.isfinite(r[feature])]
            x, y = np.array([r[feature] for r in rr]), np.array([r[word] for r in rr])
            groups = [r['code'] for r in rr]
            raw, rawp = rank_fit(x, y, np.ones((len(x), 1)), groups)
            adjusted, p = rank_fit(x, y, design_controls(rr), groups)
            lo, hi = cluster_ci(x, y, groups) if ci else [np.nan, np.nan]
            leave = []
            for code in sorted(set(groups)):
                ss = [r for r in rr if r['code'] != code]
                leave.append(rank_fit(np.array([r[feature] for r in ss]), np.array([r[word] for r in ss]),
                                      design_controls(ss), [r['code'] for r in ss])[0])
            output.append({'word': word, 'feature': feature, 'kind': 'candidate' if feature in CANDIDATES else 'traditional',
                           'n': len(rr), 'codes': len(set(groups)), 'spearman': raw,
                           'cluster_ci_low': float(lo), 'cluster_ci_high': float(hi),
                           'raw_cluster_p': rawp, 'partial_rank_r': adjusted, 'partial_cluster_p': p,
                           'leave_code_partial_min': float(np.nanmin(leave)),
                           'leave_code_partial_max': float(np.nanmax(leave)),
                           'leave_code_same_sign_fraction': float(np.mean(np.sign(leave) == np.sign(adjusted))),
                           'kendall_tau_b': float(kendalltau(x, y).statistic)})
    # One family includes ALL attributes, features and both adjustment levels.
    pvals = np.array([r[k] for r in output for k in ['raw_cluster_p', 'partial_cluster_p']])
    ok = np.isfinite(pvals)
    bh, by = np.full(len(pvals), np.nan), np.full(len(pvals), np.nan)
    bh[ok] = false_discovery_control(pvals[ok], method='bh')
    by[ok] = false_discovery_control(pvals[ok], method='by')
    for i, r in enumerate(output):
        r.update(raw_bh_q=bh[2*i], partial_bh_q=bh[2*i+1], raw_by_q=by[2*i], partial_by_q=by[2*i+1])
    return output


def predict_nested(x, y, groups, logo=False):
    groups = np.asarray(groups)
    outer = LeaveOneGroupOut() if logo else GroupKFold(5)
    pred, naive, alpha = np.zeros(len(y)), np.zeros(len(y)), np.zeros(len(y))
    for train, test in outer.split(x, y, groups):
        inner = list(GroupKFold(4).split(x[train], y[train], groups[train]))
        pipe = make_pipeline(SimpleImputer(strategy='median', add_indicator=True, keep_empty_features=True),
                             StandardScaler(), Ridge())
        search = GridSearchCV(pipe, {'ridge__alpha': [.1, 1, 10, 100, 1000]},
                              scoring='neg_mean_absolute_error', cv=inner, n_jobs=1)
        search.fit(x[train], y[train])
        pred[test] = np.clip(search.predict(x[test]), 1, 7)
        naive[test] = np.median(y[train])
        alpha[test] = search.best_params_['ridge__alpha']
    return pred, naive, alpha


def models(rows):
    metrics, predictions, contrasts, coeffs = [], [], [], []
    for word in WORDS:
        y = np.array([r[word] for r in rows])
        columns = {'controls': CONTROLS, 'traditional': CONTROLS+BASE,
                   'target_candidates': CONTROLS+TARGET_CANDIDATES[word],
                   'traditional_plus_candidates': CONTROLS+BASE+TARGET_CANDIDATES[word]}
        for scheme, groupkey in [('condition_group_5fold', 'suggested_repeat_group'), ('leave_code_out', 'code')]:
            groups = [r[groupkey] for r in rows]
            preds = {}
            for name, keys in columns.items():
                x = np.array([[r[k] for k in keys] for r in rows])
                with threadpool_limits(limits=1):
                    pred, naive, alpha = predict_nested(x, y, groups, logo=groupkey == 'code')
                preds[name] = pred
                for r, truth, estimate, a in zip(rows, y, pred, alpha):
                    predictions.append({'word': word, 'scheme': scheme, 'model': name,
                                        'sample_id': r['sample_id'], 'code': r['code'], 'group': r[groupkey],
                                        'observed': truth, 'predicted': estimate, 'alpha': a})
                print(f'{word} {scheme} {name} MAE={mean_absolute_error(y, pred):.4f}', flush=True)
            preds['training_median'] = naive
            for name, pred in preds.items():
                group_mae = [np.mean(np.abs(y[np.asarray(groups) == g]-pred[np.asarray(groups) == g])) for g in sorted(set(groups))]
                metrics.append({'word': word, 'scheme': scheme, 'model': name, 'n': len(y),
                                'mae': float(mean_absolute_error(y, pred)),
                                'macro_group_mae': float(np.mean(group_mae)),
                                'rmse': float(np.sqrt(mean_squared_error(y, pred))),
                                'r2': float(r2_score(y, pred)), 'spearman': corr(y, pred)})
            for comparison, alt, ref in [('candidate_increment', 'traditional_plus_candidates', 'traditional'),
                                          ('traditional_over_controls', 'traditional', 'controls')]:
                d = np.abs(y-preds[ref])-np.abs(y-preds[alt])
                codes = sorted({r['code'] for r in rows})
                means = np.array([np.mean(d[np.array([r['code'] for r in rows]) == code]) for code in codes])
                rng = np.random.default_rng(SEED)
                bootstrap = means[rng.integers(0, len(means), (5000, len(means)))].mean(1)
                contrasts.append({'word': word, 'scheme': scheme, 'comparison': comparison,
                                  'delta_mae_positive_better': float(d.mean()),
                                  'conditional_code_bootstrap_low': float(np.percentile(bootstrap, 2.5)),
                                  'conditional_code_bootstrap_high': float(np.percentile(bootstrap, 97.5)),
                                  'caveat': 'Fixed OOF predictions; no refitting; descriptive uncertainty only.'})
        # A documented full-data deployment equation; its coefficients are not inference.
        keys = CONTROLS+BASE
        x = np.array([[r[k] for k in keys] for r in rows])
        pipe = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True, add_indicator=True), StandardScaler(), Ridge())
        search = GridSearchCV(pipe, {'ridge__alpha': [.1, 1, 10, 100, 1000]},
                              scoring='neg_mean_absolute_error', cv=list(GroupKFold(5).split(x, y, [r['code'] for r in rows])))
        with threadpool_limits(limits=1):
            search.fit(x, y)
        imputer, scaler, ridge = search.best_estimator_.steps[0][1], search.best_estimator_.steps[1][1], search.best_estimator_.steps[2][1]
        transformed_keys = list(imputer.get_feature_names_out(keys))
        medians = list(imputer.statistics_) + [0.0]*len(imputer.indicator_.features_)
        for k, med, mean, scale, beta in zip(transformed_keys, medians, scaler.mean_, scaler.scale_, ridge.coef_):
            coeffs.append({'word': word, 'feature': k, 'imputation_median': med, 'training_mean': mean,
                           'training_scale': scale, 'standardized_beta': beta,
                           'intercept': float(ridge.intercept_), 'alpha': search.best_params_['ridge__alpha']})
    save('model_comparison.csv', metrics)
    save('out_of_fold_predictions.csv', predictions)
    save('incremental_value.csv', contrasts)
    save('full_data_equations.csv', coeffs)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--reuse-features', action='store_true')
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest, trials = audit()
    reliability(trials)
    specification = {'seed': SEED, 'baseline': BASE, 'candidate': CANDIDATES,
                     'target_candidates': TARGET_CANDIDATES, 'controls_prediction': CONTROLS,
                     'spectrum_settings': asdict(Settings()),
                     'status': 'Exploratory, fixed in code before computed P001 associations; not preregistered.',
                     'features_source_sha256': hashlib.sha256(inspect.getsource(event_features).encode('utf-8')).hexdigest(),
                     'analysis_source_sha256': sha(Path(__file__)),
                     'harmonic_source_sha256': sha(ROOT/'scripts/timbre_features.py')}
    dump('feature_specification.json', specification)
    if args.reuse_features and (OUT/'features.csv').exists():
        cache = json.loads((OUT/'feature_cache_metadata.json').read_text(encoding='utf-8'))
        assert cache['features_source_sha256'] == specification['features_source_sha256']
        assert cache['harmonic_source_sha256'] == specification['harmonic_source_sha256']
        feature_rows = [{k: v if k == 'sample_id' else (float(v) if v else np.nan) for k, v in r.items()} for r in load(OUT/'features.csv')]
        alternatives = [{k: v if k in ['sample_id', 'setting'] else (float(v) if v else np.nan) for k, v in r.items()} for r in load(OUT/'parameter_features.csv')]
    else:
        feature_rows, alternatives = [], []
        for i, m in enumerate(manifest):
            x, _ = read_audio(PACK/'listener'/m['audio_path'])
            f = event_features(x, m)
            feature_rows.append({'sample_id': m['sample_id'], **f})
            # Recompute all defined features at two fixed spectral alternatives.
            for label, hz, window in [('hf2500', 2500, 1024), ('window2048', 3000, 2048)]:
                alternatives.append({'sample_id': m['sample_id'], 'setting': label, **event_features(x, m, hz, window)})
            if (i+1) % 20 == 0:
                print(f'features {i+1}/{len(manifest)}', flush=True)
        save('features.csv', feature_rows)
        save('parameter_features.csv', alternatives)
        dump('feature_cache_metadata.json', {k: specification[k] for k in ['features_source_sha256', 'harmonic_source_sha256']})
    features = {r['sample_id']: r for r in feature_rows}
    meta = {r['sample_id']: r for r in manifest}
    all_first = [{**meta[r['sample_id']], **r, **features[r['sample_id']]} for r in trials if not r['hidden_repeat'] and r['valid']]
    rows = sorted([r for r in all_first if r['block'] != 'pilot'], key=lambda r: r['sample_id'])
    save('analysis_samples.csv', rows)
    save('feature_missingness.csv', [{'feature': k, 'valid_n': sum(np.isfinite(r[k]) for r in rows),
                                      'missing_n': sum(not np.isfinite(r[k]) for r in rows)} for k in FEATURES])
    print('Computing clustered associations', flush=True)
    assoc = associations(rows)
    save('associations.csv', assoc)
    # No statistical re-selection: same feature list for every sensitivity.
    sensitivity = []
    average = []
    for r in rows:
        repeats = [s for s in trials if s['sample_id'] == r['sample_id'] and s['valid']]
        average.append({**r, **{w: float(np.mean([s[w] for s in repeats])) for w in WORDS}})
    variants = {'repeat_average': average, 'formal_plus_pilot': all_first,
                'listened_at_least_80pct': [r for r in rows if r['listened_fraction'] >= .8]}
    for setting in ['hf2500', 'window2048']:
        alt = {r['sample_id']: r for r in alternatives if r['setting'] == setting}
        variants[setting] = [{**r, **alt[r['sample_id']]} for r in rows]
    for label, rr in variants.items():
        for a in associations(rr, ci=False):
            sensitivity.append({'setting': label, **a})
        print(f'sensitivity {label}', flush=True)
    save('sensitivity.csv', sensitivity)
    save('rating_summary.csv', [{'word': w, 'n': len(rows), 'mean': float(np.mean([r[w] for r in rows])),
                                 'sd': float(np.std([r[w] for r in rows], ddof=1)),
                                 **{f'n_score_{k}': sum(r[w] == k for r in rows) for k in range(1, 8)}} for w in WORDS])
    save('rating_correlations.csv', [{'word1': a, 'word2': b, 'spearman': corr([r[a] for r in rows], [r[b] for r in rows])}
                                    for a, b in [('brightness', 'softness'), ('brightness', 'thinness'), ('softness', 'thinness')]])
    models(rows)
    dump('run_metadata.json', {'analysis_date': '2026-12-02', 'seed': SEED,
                              'packages': {k: importlib.metadata.version(k) for k in ['numpy', 'scipy', 'scikit-learn', 'matplotlib']},
                              'bootstrap_cluster': 'instrument code', 'bootstrap_draws': 2000,
                              'association_multiple_tests': len(assoc)*2,
                              'p_method': 'CR1 cluster robust rank regression, t(df=G-1), approximate with 23 clusters',
                              'alpha_grid': [.1, 1, 10, 100, 1000], 'inner_folds': 4,
                              'limitations': ['single listener', 'not preregistered', 'metadata human review pending',
                                              'code is not an instrument-instance or performer ID', 'no independent external validation']})
    print('Done: analysis/p001', flush=True)


if __name__ == '__main__':
    # These matrices are small; BLAS thread startup dominates repeated rank fits.
    with threadpool_limits(limits=1):
        main()
