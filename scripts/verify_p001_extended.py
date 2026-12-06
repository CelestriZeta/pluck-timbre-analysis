import sys
import json
from pathlib import Path
import numpy as np
from scipy.stats import rankdata
from sklearn.model_selection import GroupKFold, LeaveOneGroupOut

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from explore_p001_features import OUT, ALL, NEW, WORDS, previous

meta = json.loads((OUT/'run_metadata.json').read_text(encoding='utf-8'))
spec = json.loads((OUT/'protocol.json').read_text(encoding='utf-8'))
for path, expected in meta['original_input_sha256'].items():
    assert previous.sha(ROOT/path) == expected
assert meta['script_sha256'] == previous.sha(ROOT/'scripts/explore_p001_features.py')
assert spec['feature_module_sha256'] == previous.sha(ROOT/'scripts/extended_timbre_features.py')
rows = previous.load(OUT/'analysis_samples.csv')
assert len(rows) == len({r['sample_id'] for r in rows}) == 184
assert len(NEW) == 87 and len(ALL) == 108
for key in ['code', 'suggested_repeat_group']:
    groups = np.array([r[key] for r in rows])
    splitter = LeaveOneGroupOut() if key == 'code' else GroupKFold(5)
    for train, test in splitter.split(np.zeros((184, 1)), groups=groups):
        assert not set(groups[train]) & set(groups[test])
        for a, b in GroupKFold(4).split(np.zeros((len(train), 1)), groups=groups[train]):
            assert not set(groups[train][a]) & set(groups[train][b])
oof = previous.load(OUT/'out_of_fold_predictions.csv')
metrics = previous.load(OUT/'model_comparison.csv')
assert len(oof) == 6624
max_error = 0.0
for r in metrics:
    pp = [p for p in oof if all(p[k] == r[k] for k in ['word', 'scheme', 'model'])]
    assert len(pp) == len({p['sample_id'] for p in pp}) == 184
    delta = np.array([float(p['observed'])-float(p['predicted']) for p in pp])
    for name, value in [('mae', np.mean(abs(delta))), ('rmse', np.sqrt(np.mean(delta**2)))]:
        max_error = max(max_error, abs(value-float(r[name])))
assert max_error < 1e-12
old_metrics = previous.load(ROOT/'analysis/p001/model_comparison.csv')
for r in metrics:
    if r['model'] in ['controls', 'round1_traditional']:
        old_name = 'controls' if r['model'] == 'controls' else 'traditional'
        old = next(p for p in old_metrics if p['word'] == r['word'] and p['scheme'] == r['scheme'] and p['model'] == old_name)
        assert abs(float(old['mae'])-float(r['mae'])) < 1e-12
assoc = previous.load(OUT/'associations.csv')
assert len(assoc) == 324
tests = sum(bool(r[k]) for r in assoc for k in ['raw_p', 'partial_p', 'incremental_p'])
assert tests == 909
ss = next(r for r in assoc if r['word'] == 'softness' and r['feature'] == 'early_body_js')
z = previous.design_controls([{**r, **{k: float(r[k]) for k in previous.CONTROLS}} for r in rows])
x, y = rankdata([float(r['early_body_js']) for r in rows]), rankdata([float(r['softness']) for r in rows])
resx, resy = x-z@np.linalg.pinv(z)@x, y-z@np.linalg.pinv(z)@y
assert abs(float(np.corrcoef(resx, resy)[0, 1])-float(ss['partial_rank_r'])) < 1e-10
for r in assoc:
    for k in ['raw_by_q', 'partial_by_q', 'incremental_by_q']:
        if r.get(k):
            assert 0 <= float(r[k]) <= 1
report = (OUT/'扩展特征研究说明.md').read_text(encoding='utf-8')
for name in ['extended_associations.png', 'extended_prediction.png', 'control_increment.csv']:
    assert name in report and (OUT/name).exists()
result = {'passed': True, 'new_features': 87, 'all_features': 108,
          'formal_samples': 184, 'association_rows': 324, 'joint_tests': 909,
          'oof_rows_checked': 6624, 'max_metric_serialization_error': max_error,
          'group_isolation_verified': True, 'original_hashes_unchanged': True,
          'old_baseline_metrics_reproduced': True,
          'report_source_sha256': previous.sha(ROOT/'scripts/report_p001_extended.py')}
(OUT/'verification.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result))
