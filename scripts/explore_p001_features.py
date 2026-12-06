"""Round-two exploratory feature search with fold-contained selection.

python scripts/explore_p001_features.py [--features-only | --reuse-features]
Outputs are separate from round one. No labels, audio or first-round files change.
"""
import argparse
import hashlib
import importlib.metadata
import json
from pathlib import Path
from collections import Counter
import numpy as np
from scipy.stats import rankdata, false_discovery_control
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold, LeaveOneGroupOut, GridSearchCV
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from threadpoolctl import threadpool_limits
import analyze_p001 as previous
from extended_timbre_features import extract_extended, DICTIONARY
from timbre_features import read_audio

ROOT, PACK = previous.ROOT, previous.PACK
OUT = ROOT/'analysis/p001_extended'
WORDS = previous.WORDS
SEED = 20261205
NEW = list(DICTIONARY)
ALL = previous.FEATURES+NEW


def save(name, rows):
    target = previous.OUT
    try:
        previous.OUT = OUT
        previous.save(name, rows)
    finally:
        previous.OUT = target


def dump(name, obj):
    (OUT/name).write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def number(value):
    return float(value) if value != '' else np.nan


def inputs():
    old_audit = json.loads((ROOT/'analysis/p001/data_audit.json').read_text(encoding='utf-8'))
    for path, expected in old_audit['input_sha256'].items():
        assert previous.sha(ROOT/path) == expected, f'Inputs changed since round one: {path}'
    manifest = previous.load(PACK/'researcher/manifest.csv')
    for r in manifest:
        assert previous.sha(PACK/'listener'/r['audio_path']) == r['output_sha256']
    meta = {r['sample_id']: r for r in manifest}
    old_features = {r['sample_id']: {k: number(v) for k, v in r.items() if k != 'sample_id'}
                    for r in previous.load(ROOT/'analysis/p001/features.csv')}
    first, repeats = [], {}
    for path in sorted((PACK/'listener/P001').glob('*_ratings.csv')):
        for r in previous.load(path):
            if not r['saved_at'] or r['invalid_reason']:
                continue
            values = {w: number(r[w]) for w in WORDS}
            assert all(np.isfinite(v) and 1 <= v <= 7 for v in values.values())
            repeats.setdefault(r['sample_id'], []).append(values)
            if r['hidden_repeat'] == 'false':
                first.append({**meta[r['sample_id']], **r, **old_features[r['sample_id']], **values})
    assert len(first) == len({r['sample_id'] for r in first}) == 208
    assert sum(r['block'] != 'pilot' for r in first) == 184
    return manifest, first, repeats, old_audit


def protocol():
    return {'date': '2026-12-05', 'seed': SEED, 'new_features': NEW, 'old_features': previous.FEATURES,
            'feature_families': dict(Counter(d['family'] for d in DICTIONARY.values())),
            'status': 'Data-informed round two after seeing round-one P001 results; exploratory, no independent test set.',
            'feature_module_sha256': previous.sha(ROOT/'scripts/extended_timbre_features.py'),
            'audio_reader_sha256': previous.sha(ROOT/'scripts/timbre_features.py'),
            'round_one_features_sha256': previous.sha(ROOT/'analysis/p001/features.csv'),
            'windows': {'early_s': [0, .05], 'body_s': [.08, .20], 'late_s': [.20, .50]},
            'alternative': 'body 100-250ms; harmonic/evolution/roughness body changes as applicable',
            'min_association_n': 148, 'fdr': 'one BH/BY family: all old+new raw and adjusted, plus new incremental tests',
            'cv_schemes': ['condition_group_5fold', 'leave_code_out'],
            'selection': 'Rank residual association controlling pitch rank, pitch rank squared, duration rank, RMS rank; fit inside every inner training fold.',
            'alpha_grid': [.1, 1, 10, 100, 1000], 'sparse_k_grid': [1, 3, 6, 12], 'inner_folds': 4}


def features(manifest, reuse=False):
    spec = protocol()
    save('feature_dictionary.csv', list(DICTIONARY.values()))
    if reuse and (OUT/'features.csv').exists():
        cached = json.loads((OUT/'cache_metadata.json').read_text(encoding='utf-8'))
        for key in ['feature_module_sha256', 'audio_reader_sha256', 'round_one_features_sha256']:
            assert cached[key] == spec[key], f'Stale cache: {key}'
        data = previous.load(OUT/'features.csv')
        alt = previous.load(OUT/'alternative_features.csv')
        for rr in [data, alt]:
            for r in rr:
                for k in NEW:
                    r[k] = number(r[k])
        return data, alt
    data, alt = [], []
    for i, m in enumerate(manifest):
        x, _ = read_audio(PACK/'listener'/m['audio_path'])
        data.append({'sample_id': m['sample_id'], **extract_extended(x, m)})
        alt.append({'sample_id': m['sample_id'], **extract_extended(x, m, body_start=.10, body_end=.25)})
        if (i+1) % 20 == 0:
            print(f'extended features {i+1}/{len(manifest)}', flush=True)
    save('features.csv', data)
    save('alternative_features.csv', alt)
    dump('cache_metadata.json', spec)
    return data, alt


class PartialRankSelector(BaseEstimator, TransformerMixin):
    """Always retain first three controls. Select audio columns in training only."""
    def __init__(self, k='all'):
        self.k = k

    def fit(self, x, y):
        x = np.asarray(x, dtype=float)
        self.n_features_in_ = x.shape[1]
        if self.k == 'all':
            self.selected_ = np.arange(x.shape[1])
            return self
        ranks = rankdata(x, axis=0)
        cp = ranks[:, :3]/len(x)
        z = np.column_stack([np.ones(len(x)), cp, cp[:, 0]**2])
        residual_x = ranks[:, 3:]-z@np.linalg.lstsq(z, ranks[:, 3:], rcond=None)[0]
        target = rankdata(y)
        residual_y = target-z@np.linalg.lstsq(z, target, rcond=None)[0]
        norms = np.linalg.norm(residual_x, axis=0)*np.linalg.norm(residual_y)
        scores = np.divide(np.abs(residual_x.T@residual_y), norms, out=np.zeros_like(norms), where=norms > 1e-10)
        order = np.argsort(-scores, kind='stable')[:min(int(self.k), len(scores))]+3
        self.selected_ = np.r_[np.arange(3), order]
        return self

    def transform(self, x):
        return np.asarray(x)[:, self.selected_]


def model_pipeline():
    return Pipeline([('impute', SimpleImputer(strategy='median', keep_empty_features=True, add_indicator=True)),
                     ('select', PartialRankSelector()), ('scale', StandardScaler()), ('ridge', Ridge())])


def nested_model(rows, word, keys, groups, scheme, sparse=False, single=False):
    x = np.array([[r[k] for k in keys] for r in rows])
    y = np.array([r[word] for r in rows])
    groups = np.asarray(groups)
    outer = LeaveOneGroupOut() if scheme == 'leave_code_out' else GroupKFold(5)
    predictions, choices = [], []
    for fold, (train, test) in enumerate(outer.split(x, y, groups)):
        inner = list(GroupKFold(4).split(x[train], y[train], groups[train]))
        grid = {'ridge__alpha': [.1, 1, 10, 100, 1000],
                'select__k': [1] if single else ([1, 3, 6, 12] if sparse else ['all'])}
        search = GridSearchCV(model_pipeline(), grid, scoring='neg_mean_absolute_error', cv=inner, n_jobs=1)
        search.fit(x[train], y[train])
        pred = np.clip(search.predict(x[test]), 1, 7)
        for index, estimate in zip(test, pred):
            predictions.append({'word': word, 'scheme': scheme, 'sample_id': rows[index]['sample_id'],
                                'code': rows[index]['code'], 'group': str(groups[index]), 'fold': fold,
                                'observed': y[index], 'predicted': float(estimate),
                                'training_median': float(np.median(y[train]))})
        pipe = search.best_estimator_
        names = pipe['impute'].get_feature_names_out(keys)
        selected = pipe['select'].selected_
        betas = pipe['ridge'].coef_
        for j, beta in zip(selected, betas):
            choices.append({'word': word, 'scheme': scheme, 'fold': fold, 'feature': str(names[j]),
                            'standardized_beta': float(beta), 'alpha': search.best_params_['ridge__alpha'],
                            'k': search.best_params_['select__k']})
    return predictions, choices


def all_models(rows):
    metrics, predictions, choices, increments = [], [], [], []
    definitions = {'controls': previous.CONTROLS, 'round1_traditional': previous.CONTROLS+previous.BASE,
                   'round1_all21': previous.CONTROLS+previous.FEATURES,
                   'expanded_ridge': previous.CONTROLS+ALL,
                   'expanded_sparse': previous.CONTROLS+ALL,
                   'new_single': previous.CONTROLS+NEW}
    for word in WORDS:
        for scheme, groupkey in [('condition_group_5fold', 'suggested_repeat_group'), ('leave_code_out', 'code')]:
            groups = [r[groupkey] for r in rows]
            for name, keys in definitions.items():
                pp, cc = nested_model(rows, word, keys, groups, scheme,
                                      sparse=name == 'expanded_sparse', single=name == 'new_single')
                for r in pp:
                    r['model'] = name
                for r in cc:
                    r['model'] = name
                predictions.extend(pp); choices.extend(cc)
                y = np.array([r['observed'] for r in pp])
                pred = np.array([r['predicted'] for r in pp])
                metrics.append({'word': word, 'scheme': scheme, 'model': name,
                                'mae': float(mean_absolute_error(y, pred)), 'rmse': float(np.sqrt(mean_squared_error(y, pred))),
                                'r2': float(r2_score(y, pred)), 'spearman': previous.corr(y, pred)})
                print(f'{word} {scheme} {name}: MAE={mean_absolute_error(y, pred):.4f}', flush=True)
            # Same outer folds; candidate comparisons never choose the reference by its test loss.
            for name in ['expanded_ridge', 'expanded_sparse', 'new_single']:
                ref = {r['sample_id']: r for r in predictions if r['word'] == word and r['scheme'] == scheme and r['model'] == 'round1_all21'}
                alternative = [r for r in predictions if r['word'] == word and r['scheme'] == scheme and r['model'] == name]
                per_code = {}
                for r in alternative:
                    b = ref[r['sample_id']]
                    d = abs(b['observed']-b['predicted'])-abs(r['observed']-r['predicted'])
                    per_code.setdefault(r['code'], []).append(d)
                values = np.array([np.mean(per_code[k]) for k in sorted(per_code)])
                rng = np.random.default_rng(SEED)
                boot = values[rng.integers(0, len(values), (5000, len(values)))].mean(1)
                increments.append({'word': word, 'scheme': scheme, 'model': name, 'reference': 'round1_all21',
                                   'delta_mae_positive_better': float(values.mean()),
                                   'conditional_ci_low': float(np.percentile(boot, 2.5)),
                                   'conditional_ci_high': float(np.percentile(boot, 97.5))})
    save('model_comparison.csv', metrics)
    save('out_of_fold_predictions.csv', predictions)
    save('fold_selections.csv', choices)
    save('incremental_value.csv', increments)
    frequencies = []
    for word in WORDS:
        for model in ['expanded_sparse', 'new_single']:
            rr = [r for r in choices if r['word'] == word and r['model'] == model and r['scheme'] == 'leave_code_out']
            for feature in sorted({r['feature'] for r in rr}):
                ss = [r for r in rr if r['feature'] == feature]
                frequencies.append({'word': word, 'model': model, 'feature': feature, 'selected_folds': len(ss),
                                    'outer_folds': 23, 'selection_fraction': len(ss)/23,
                                    'beta_sign_agreement': float(abs(np.mean([np.sign(r['standardized_beta']) for r in ss])))})
    save('selection_frequency.csv', frequencies)


def association_scan(rows):
    result = []
    for word in WORDS:
        for feature in ALL:
            rr = [r for r in rows if np.isfinite(r[feature])]
            record = {'word': word, 'feature': feature,
                      'family': DICTIONARY[feature]['family'] if feature in DICTIONARY else 'round1',
                      'n': len(rr), 'tested': len(rr) >= 148}
            if len(rr) < 148:
                record.update({k: np.nan for k in ['spearman', 'raw_p', 'partial_rank_r', 'partial_p', 'incremental_rank_r', 'incremental_p']})
                result.append(record); continue
            x, y = np.array([r[feature] for r in rr]), np.array([r[word] for r in rr])
            groups = [r['code'] for r in rr]
            z = previous.design_controls(rr)
            raw, rp = previous.rank_fit(x, y, np.ones((len(rr), 1)), groups)
            partial, pp = previous.rank_fit(x, y, z, groups)
            record.update(spearman=raw, raw_p=rp, partial_rank_r=partial, partial_p=pp)
            if feature in NEW:
                # Additional control for ALL 21 round-one descriptors. Imputation is
                # descriptive here, unrelated to the CV prediction pipelines.
                baseline = np.array([[r[k] for k in previous.FEATURES] for r in rr])
                baseline = SimpleImputer(strategy='median', keep_empty_features=True).fit_transform(baseline)
                extra = rankdata(baseline, axis=0)/len(rr)
                increment, ip = previous.rank_fit(x, y, np.column_stack([z, extra]), groups)
                record.update(incremental_rank_r=increment, incremental_p=ip)
            else:
                record.update(incremental_rank_r=np.nan, incremental_p=np.nan)
            result.append(record)
    # No reset of the old tests; a joint family includes old and new descriptors.
    entries = [(r, pkey) for r in result for pkey in ['raw_p', 'partial_p', 'incremental_p'] if np.isfinite(r[pkey])]
    bh = false_discovery_control([r[k] for r, k in entries], method='bh')
    by = false_discovery_control([r[k] for r, k in entries], method='by')
    for (r, key), qb, qy in zip(entries, bh, by):
        r[key.replace('_p', '_bh_q')] = float(qb)
        r[key.replace('_p', '_by_q')] = float(qy)
    return result, len(entries)


def top_stability(rows, assoc):
    result = []
    for word in WORDS:
        top = sorted([r for r in assoc if r['word'] == word and r['feature'] in NEW and r['tested']],
                     key=lambda r: -abs(r['partial_rank_r']))[:5]
        for r in top:
            feature = r['feature']
            rr = [s for s in rows if np.isfinite(s[feature])]
            groups = sorted({s['code'] for s in rr})
            indices = [np.flatnonzero(np.array([s['code'] for s in rr]) == g) for g in groups]
            rng = np.random.default_rng(SEED)
            rawboot, partialboot = [], []
            for draw in rng.integers(0, len(groups), (1000, len(groups))):
                sample = [rr[i] for i in np.concatenate([indices[g] for g in draw])]
                x, y = np.array([s[feature] for s in sample]), np.array([s[word] for s in sample])
                rawboot.append(previous.corr(x, y))
                # Refit controls and ranks in every cluster bootstrap replicate.
                z = previous.design_controls(sample)
                rx = rankdata(x)-z@np.linalg.lstsq(z, rankdata(x), rcond=None)[0]
                ry = rankdata(y)-z@np.linalg.lstsq(z, rankdata(y), rcond=None)[0]
                partialboot.append(float(np.corrcoef(rx, ry)[0, 1]))
            leave = []
            for code in groups:
                sample = [s for s in rr if s['code'] != code]
                leave.append(previous.rank_fit(np.array([s[feature] for s in sample]), np.array([s[word] for s in sample]),
                                               previous.design_controls(sample), [s['code'] for s in sample])[0])
            result.append({**r, 'raw_cluster_ci_low': float(np.nanpercentile(rawboot, 2.5)),
                           'raw_cluster_ci_high': float(np.nanpercentile(rawboot, 97.5)),
                           'partial_cluster_ci_low': float(np.nanpercentile(partialboot, 2.5)),
                           'partial_cluster_ci_high': float(np.nanpercentile(partialboot, 97.5)),
                           'leave_code_min': float(np.nanmin(leave)), 'leave_code_max': float(np.nanmax(leave)),
                           'leave_code_same_sign_fraction': float(np.mean(np.sign(leave) == np.sign(r['partial_rank_r'])))})
            print(f'cluster stability {word} {feature}', flush=True)
    return result


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--features-only', action='store_true')
    p.add_argument('--reuse-features', action='store_true')
    args = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest, first, repeats, old_audit = inputs()
    dump('protocol.json', protocol())
    data, alternative = features(manifest, args.reuse_features)
    if args.features_only:
        print(f'Features ready: {len(NEW)} new, {len(ALL)} total', flush=True)
        return
    lookup = {r['sample_id']: r for r in data}
    allrows = [{**r, **lookup[r['sample_id']]} for r in first]
    rows = sorted([r for r in allrows if r['block'] != 'pilot'], key=lambda r: r['sample_id'])
    save('analysis_samples.csv', rows)
    save('feature_missingness.csv', [{'feature': k, 'valid_n': sum(np.isfinite(r[k]) for r in rows),
                                      'missing_n': sum(not np.isfinite(r[k]) for r in rows),
                                      'distinct_finite_values': len({r[k] for r in rows if np.isfinite(r[k])})} for k in ALL])
    print('Scanning old and new associations jointly', flush=True)
    assoc, tests = association_scan(rows)
    save('associations.csv', assoc)
    print(f'Joint multiple-testing family: {tests}', flush=True)
    top = top_stability(rows, assoc)
    save('top_feature_stability.csv', top)
    selected = {(r['word'], r['feature']) for r in top}
    variants = {'repeat_average': [{**r, **{w: float(np.mean([s[w] for s in repeats[r['sample_id']]])) for w in WORDS}} for r in rows],
                'formal_plus_pilot': allrows,
                'shifted_body_window': [{**r, **next(a for a in alternative if a['sample_id'] == r['sample_id'])} for r in rows]}
    sens = []
    for label, rr in variants.items():
        aa, _ = association_scan(rr)
        sens.extend([{'setting': label, **r} for r in aa if (r['word'], r['feature']) in selected])
        print(f'sensitivity {label}', flush=True)
    save('sensitivity.csv', sens)
    all_models(rows)
    dump('run_metadata.json', {'date': '2026-12-05', 'seed': SEED, 'formal_unique': len(rows),
                              'new_feature_count': len(NEW), 'total_feature_count': len(ALL),
                              'joint_association_tests': tests, 'top_feature_bootstrap_draws': 1000,
                              'script_sha256': previous.sha(Path(__file__)),
                              'original_input_sha256': old_audit['input_sha256'],
                              'packages': {k: importlib.metadata.version(k) for k in ['numpy', 'scipy', 'scikit-learn', 'matplotlib']}})
    print('Done: analysis/p001_extended', flush=True)


if __name__ == '__main__':
    with threadpool_limits(limits=1):
        main()
