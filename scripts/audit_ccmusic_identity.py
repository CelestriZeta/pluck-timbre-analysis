"""Optional cross-source stimulus identity audit; run from the project root."""
import json, math
from pathlib import Path
import numpy as np
from scipy.io import wavfile
from scipy.signal import resample_poly, fftconvolve

def read(path):
    fs, x = wavfile.read(path)
    if np.issubdtype(x.dtype, np.integer):
        x = x.astype(float) / (np.iinfo(x.dtype).max + 1)
    else:
        x = x.astype(float)
    if x.ndim > 1:
        x = x.mean(axis=1)
    g = math.gcd(int(fs), 4000)
    return resample_poly(x, 4000 // g, fs // g)

qs = {i: read(f'data/evaluation/instrument_timbre/audio/{i}.wav') for i in [34, 35]}
manifest = [json.loads(s) for s in Path('data/ctis_plucked/manifest.jsonl').read_text(encoding='utf-8').splitlines()]
results = {i: [] for i in qs}
for r in manifest:
    if r['code'] not in ['T0111', 'T0289', 'T0254']:
        continue
    x = read(Path('data/ctis_plucked') / r['relative_path'])
    for i,q in qs.items():
        if len(x) < len(q):
            continue
        q = q - q.mean()
        energy = np.r_[0, np.cumsum(x*x)]
        sums = np.r_[0, np.cumsum(x)]
        local_var = energy[len(q):] - energy[:-len(q)] - (sums[len(q):] - sums[:-len(q)])**2 / len(q)
        corr = fftconvolve(x, q[::-1], mode='valid') / np.sqrt(np.maximum(local_var * np.dot(q,q), 1e-20))
        j = int(np.argmax(np.abs(corr)))
        results[i].append({'correlation': float(corr[j]), 'offset_s': j/4000,
                           'relative_path': r['relative_path'], 'code': r['code']})
for i in results:
    results[i] = sorted(results[i], key=lambda r: abs(r['correlation']), reverse=True)[:5]
print(json.dumps(results, ensure_ascii=False, indent=2))
output = Path('analysis/ccmusic/provenance/stimulus_identity_matches.json')
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding='utf-8')
