import sys
import json
import hashlib
from pathlib import Path
import numpy as np
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from threadpoolctl import threadpool_limits

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from analyze_p001 import OUT, WORDS, BASE, CONTROLS, load, sha

rows = load(OUT/'analysis_samples.csv')
audit = json.loads((OUT/'data_audit.json').read_text(encoding='utf-8'))
for path, expected in audit['input_sha256'].items():
    assert sha(ROOT/path) == expected, path
assert len(rows) == len({r['sample_id'] for r in rows}) == 184
assert set(r['block'] for r in rows) == set('ABCD')
oof = load(OUT/'out_of_fold_predictions.csv')
metrics = load(OUT/'model_comparison.csv')
max_metric_error = 0
for word in WORDS:
    for scheme in ['condition_group_5fold', 'leave_code_out']:
        for model in ['controls', 'traditional', 'target_candidates', 'traditional_plus_candidates']:
            pp = [r for r in oof if r['word'] == word and r['scheme'] == scheme and r['model'] == model]
            assert len(pp) == len({r['sample_id'] for r in pp}) == 184
            delta = np.array([float(r['observed'])-float(r['predicted']) for r in pp])
            metric = next(r for r in metrics if r['word'] == word and r['scheme'] == scheme and r['model'] == model)
            for observed, name in [(np.mean(abs(delta)), 'mae'), (np.sqrt(np.mean(delta**2)), 'rmse')]:
                max_metric_error = max(max_metric_error, abs(observed-float(metric[name])))
assert max_metric_error < 1e-12

equations = load(OUT/'full_data_equations.csv')
keys = CONTROLS+BASE
x = np.array([[float(r[k]) if r[k] else np.nan for k in keys] for r in rows])
max_equation_error = 0
for word in WORDS:
    params = [r for r in equations if r['word'] == word]
    assert len(params) == 20
    alpha = float(params[0]['alpha'])
    model = make_pipeline(SimpleImputer(strategy='median', keep_empty_features=True, add_indicator=True),
                          StandardScaler(), Ridge(alpha=alpha))
    with threadpool_limits(limits=1):
        model.fit(x, np.array([float(r[word]) for r in rows]))
        reference = np.clip(model.predict(x), 1, 7)
    columns = []
    for p in params:
        feature = p['feature']
        if feature.startswith('missingindicator_'):
            values = np.array([not bool(r[feature.removeprefix('missingindicator_')]) for r in rows], dtype=float)
        else:
            values = np.array([float(r[feature]) if r[feature] else float(p['imputation_median']) for r in rows])
        columns.append((values-float(p['training_mean']))/float(p['training_scale'])*float(p['standardized_beta']))
    estimate = np.clip(float(params[0]['intercept'])+np.sum(columns, axis=0), 1, 7)
    max_equation_error = max(max_equation_error, float(np.max(abs(reference-estimate))))
assert max_equation_error < 1e-10
spec = json.loads((OUT/'feature_specification.json').read_text(encoding='utf-8'))
assert spec['analysis_source_sha256'] == sha(ROOT/'scripts/analyze_p001.py')
result = {'passed': True, 'original_input_hashes_unchanged': True, 'formal_unique': 184,
          'oof_rows_checked': len(oof), 'max_metric_error': max_metric_error,
          'full_model_equation_max_error': max_equation_error,
          'analysis_source_hash_matches': True}
(OUT/'verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result))
