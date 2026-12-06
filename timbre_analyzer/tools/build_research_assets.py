"""Freeze research kernels, reference distributions and fitted models into the app.

Run from the original repository only. The resulting app runs independently.
"""
import ast
import csv
import hashlib
import json
from pathlib import Path
import shutil
import numpy as np

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
EXAMPLE_IDS = [
    'S0015', 'S0167', 'S0188', 'S0140', 'S0106', 'S0045', 'S0073', 'S0206',
    'S0122', 'S0186', 'S0107', 'S0059', 'S0091', 'S0162', 'S0201', 'S0065',
    'S0193', 'S0028', 'S0161', 'S0134', 'S0174', 'S0178', 'S0025', 'S0041',
    'S0142', 'S0056', 'S0019', 'S0177', 'S0180', 'S0007', 'S0098', 'S0032',
]


def read(path):
    return list(csv.DictReader(path.open(encoding='utf-8-sig', newline='')))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def functions(path, names):
    source = path.read_text(encoding='utf-8')
    return '\n\n'.join(ast.get_source_segment(source, node) for node in ast.parse(source).body
                        if isinstance(node, ast.FunctionDef) and node.name in names)


def build_examples(manifest):
    (APP/'research/examples').mkdir(parents=True, exist_ok=True)
    catalog = []
    for sample_id in EXAMPLE_IDS:
        row = next(r for r in manifest if r['sample_id'] == sample_id)
        relative = 'example.wav' if sample_id == 'S0015' else f'examples/{sample_id}.wav'
        destination = APP/'research'/relative
        shutil.copyfile(ROOT/'data/annotation_brightness_softness_thinness_v1/listener'/row['audio_path'], destination)
        catalog.append({'sample_id': sample_id, 'name': row['cname'], 'code': row['code'],
                        'file': relative, 'sha256': digest(destination)})
    (APP/'research/examples.json').write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    for directory in ['engine', 'research', 'static', 'tests']:
        (APP/directory).mkdir(parents=True, exist_ok=True)
    (APP/'engine/__init__.py').write_text('', encoding='utf-8')
    shutil.copyfile(ROOT/'scripts/timbre_features.py', APP/'engine/timbre_features.py')
    extended = (ROOT/'scripts/extended_timbre_features.py').read_text(encoding='utf-8')
    (APP/'engine/extended_features.py').write_text(extended.replace('from timbre_features import', 'from .timbre_features import'), encoding='utf-8')
    legacy = '"""Frozen P001 event feature implementation, unchanged equations."""\nimport numpy as np\nfrom scipy.ndimage import uniform_filter1d\nfrom .timbre_features import Settings, spectrum, harmonic_analysis\n\n'
    legacy += functions(ROOT/'scripts/analyze_p001.py', {'event_features'})+'\n'
    (APP/'engine/legacy_features.py').write_text(legacy, encoding='utf-8')
    preprocessing = '"""Frozen pitch and scalar loudness normalization from stimulus preparation."""\nimport numpy as np\nfrom scipy.signal import find_peaks, resample_poly\n\n'
    preprocessing += functions(ROOT/'scripts/prepare_timbre_annotation.py', {'db', 'pitch_summary', 'normalize'})+'\n'
    (APP/'engine/preprocessing.py').write_text(preprocessing, encoding='utf-8')

    definitions = [
        ('brightness', 'body_hf_drop', '起音高频变化', '百分点', 100, 1, '起音的高频相对音体越突出，研究中的明亮评分倾向越高。', '起音0–50 ms的≥3 kHz功率占比，减去音体80–200 ms的占比。'),
        ('brightness', 'band_clr_1000_2000', '1–2 kHz相对能量', 'dB', 1, 1, '这一频带相对其他频带更突出，与更明亮的判断有关。', '八个频带的中心化对数能量比；不是该频带的绝对声压级。'),
        ('brightness', 'zcr', '过零率', '%', 100, 1, '表示波形符号变化的频繁程度，作为明亮度的辅助参数。', '起音后的相邻采样点符号变化比例，分析采样率22.05 kHz。'),
        ('softness', 'low_support_deficit', '低频支撑缺失量', '%', 100, -1, '数值较低表示音体低频支撑更充足，研究中通常更柔和。', '1减去音体中低于4倍基频的频带功率占比；不是四条谐波之和。'),
        ('softness', 'early_body_js', '起音到音体谱形差异', 'nat', 1, -1, '数值越小，两个阶段的频谱分布越接近，研究中倾向更柔和。', '起音与音体归一化功率谱的JS散度，使用自然对数，范围0至ln 2。'),
        ('softness', 'envelope_kurtosis', '波形能量集中度', '', 1, -1, '数值较低通常表示能量尖峰较弱，与柔和评分有关。', '起音后mean(x⁴)/mean(x²)²；同时受波形细结构和衰减影响。'),
        ('thinness', 'harmonic_slope_db_oct', '谐波下降斜率', 'dB/倍频程', 1, 1, '较大的数值表示谐波下降较平缓；目前只是单薄度候选线索。', '前八条谐波功率dB对log₂谐波序号的回归斜率；需可靠基频。'),
        ('thinness', 'low_band_sustain_db', '低频支撑持续量', 'dB', 1, -1, '数值越低，后期低频相对音体衰减越多；当前证据较弱。', '200–500 ms与80–200 ms两个阶段低于4倍基频的平均帧功率对数比。'),
        ('thinness', 'band_clr_1000_2000', '1–2 kHz相对能量', 'dB', 1, 1, '与明亮度共享的频带线索，尚不能作为单薄度的独立依据。', '同明亮度的频带参数；主分析未通过保守的多重比较阈值。'),
    ]
    rows = read(ROOT/'analysis/p001_extended/analysis_samples.csv')
    association = {(r['word'], r['feature']): r for r in read(ROOT/'analysis/p001_extended/associations.csv')}
    feature_info = []
    for attribute, key, label, unit, scale, direction, explanation, formula in definitions:
        values = sorted(float(r[key]) for r in rows if r[key] and np.isfinite(float(r[key])))
        a = association[attribute, key]
        feature_info.append(dict(attribute=attribute, key=key, label=label, unit=unit, scale=scale,
                                 direction=direction, explanation=explanation, formula=formula,
                                 r=float(a['partial_rank_r']), q=float(a['partial_by_q']), n=int(a['n']),
                                 reference=values, p05=float(np.percentile(values, 5)),
                                 p50=float(np.percentile(values, 50)), p95=float(np.percentile(values, 95))))
    equations = read(ROOT/'analysis/p001/full_data_equations.csv')
    models = {}
    for attribute in ['brightness', 'softness', 'thinness']:
        parameters = [{k: (r[k] if k == 'feature' else float(r[k])) for k in r if k != 'word'}
                      for r in equations if r['word'] == attribute]
        models[attribute] = {'parameters': parameters, 'mae': {'brightness': .8107533196746013,
                                                             'softness': 1.1261877413537476,
                                                             'thinness': .8443872814292481}[attribute]}
    manifest = read(ROOT/'data/annotation_brightness_softness_thinness_v1/researcher/manifest.csv')
    identity = {r['output_sha256']: {'sample_id': r['sample_id'], 'onset_s': float(r['onset_s'])-float(r['start_s']),
                                    'f0_hz': float(r['f0_hz_estimate']), 'lufs': float(r['lufs_after'])} for r in manifest}
    domains = {key: {'min': min(float(r[key]) for r in rows), 'max': max(float(r[key]) for r in rows)}
               for key in ['pitch_midi', 'duration_s', 'rms_dbfs']}
    reference = dict(version='P001-20261205', listener='P001', sounds=184, instrument_codes=23,
                     features=feature_info, domains=domains,
                     score_note='已保存的传统综合模型，19项声学与控制输入，另含缺失指示。展示参数不是临时评分权重。',
                     study_note='一位听者的探索性研究；单薄度的调整后单项关联未通过保守校正。')
    (APP/'research/reference.json').write_text(json.dumps(reference, ensure_ascii=False, indent=2), encoding='utf-8')
    (APP/'research/models.json').write_text(json.dumps(models, ensure_ascii=False, indent=2), encoding='utf-8')
    (APP/'research/sample_identity.json').write_text(json.dumps(identity, ensure_ascii=False, indent=2), encoding='utf-8')
    build_examples(manifest)
    expected_row = next(r for r in rows if r['sample_id'] == 'S0015')
    expected_features = {k: float(expected_row[k]) for k in set([d[1] for d in definitions]) |
                         {p['feature'] for model in models.values() for p in model['parameters']
                          if not p['feature'].startswith('missingindicator_')}}
    (APP/'research/example_expected.json').write_text(json.dumps(expected_features, indent=2), encoding='utf-8')
    paths = ['scripts/timbre_features.py', 'scripts/extended_timbre_features.py', 'scripts/analyze_p001.py',
             'scripts/prepare_timbre_annotation.py', 'analysis/p001/full_data_equations.csv',
             'analysis/p001_extended/analysis_samples.csv', 'analysis/p001_extended/associations.csv']
    provenance = {'sources': {p: digest(ROOT/p) for p in paths}, 'research_date': '2026-12-05',
                  'example_id': 'S0015', 'example_ids': EXAMPLE_IDS, 'model': 'P001 traditional Ridge, 19 inputs plus missing indicator',
                  'kernel_note': 'Equations frozen from the research; imports made package-relative. No refitting.',
                  'source_license': 'Example audio remains subject to CTIS upstream attribution and license.'}
    (APP/'research/provenance.json').write_text(json.dumps(provenance, ensure_ascii=False, indent=2), encoding='utf-8')
    shutil.copyfile(ROOT/'data/ctis_plucked/sources/README.md', APP/'research/CTIS_SOURCE_README.md')
    print(f'Research snapshot ready: {APP}')


if __name__ == '__main__':
    main()
