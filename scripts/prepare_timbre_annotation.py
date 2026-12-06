"""Reproducible isolated-note proposal and anonymous offline annotation pack.

Automatic checks propose clips; they do not replace a listening/content audit.
Run with --scan, then --build. No subjective labels are generated.
"""
from pathlib import Path
import argparse
import csv
import hashlib
import json
import math
import random
import shutil
import sys
import zipfile
import warnings
from collections import Counter, defaultdict

import numpy as np
from scipy.io import wavfile
from scipy.signal import find_peaks, resample_poly
from scipy.ndimage import uniform_filter1d

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'data/ctis_plucked'
OUT = ROOT / 'data/annotation_brightness_softness_thinness_v1'
VERSION = 'bst-v1-20261129'
SEED = 20261129


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')


def jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('w', encoding='utf-8') as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + '\n')


def table(path, rows, fields=None):
    fields = fields or list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        for row in rows:
            w.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v
                        for k, v in row.items() if k in fields})


def load_audio(path, target=None):
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', wavfile.WavFileWarning)
        fs, a = wavfile.read(path)
    if np.issubdtype(a.dtype, np.integer):
        x = (a.astype(np.float64) - 128) / 128 if a.dtype == np.uint8 else a.astype(np.float64) / (np.iinfo(a.dtype).max + 1)
    else:
        x = a.astype(np.float64)
    mode = 'mono'
    if x.ndim > 1:
        mono = x.mean(axis=1)
        channel_energy = np.mean(x*x, axis=0)
        if np.mean(mono*mono) < .25 * np.max(channel_energy):
            ch = int(np.argmax(channel_energy))
            mono = x[:, ch]
            mode = f'channel_{ch+1}_cancellation_fallback'
        else:
            mode = 'channel_mean'
        x = mono
    if target and target != fs:
        g = math.gcd(int(fs), target)
        x = resample_poly(x, target//g, int(fs)//g)
        fs = target
    return fs, x, mode


def db(x):
    return float(20*np.log10(max(float(x), 1e-12)))


def pitch_summary(x, fs=22050):
    """Early-body autocorrelation estimate; diagnostic, not a pitch ground truth."""
    n = 4096
    vals, conf = [], []
    for t in (.06, .12, .20, .30):
        i = int(t*fs)
        a = x[i:i+n].copy()
        if len(a) < n:
            continue
        a -= a.mean()
        ac = np.fft.irfft(abs(np.fft.rfft(a, 2*n))**2, 2*n)[:n]
        ac /= max(ac[0], 1e-12)
        lo, hi = int(fs/1600), int(fs/45)
        peaks, _ = find_peaks(ac[lo:hi])
        peaks += lo
        if not len(peaks):
            continue
        best = float(ac[peaks].max())
        strong = peaks[ac[peaks] >= max(.55, best*.9)]
        if len(strong):
            vals.append(fs / strong[0])
            conf.append(best)
    if not vals:
        return {'f0_hz_estimate': None, 'periodicity': 0., 'pitch_spread_cents': None}
    cents = 1200*np.log2(vals)
    return {'f0_hz_estimate': round(float(np.median(vals)), 3),
            'periodicity': round(float(np.median(conf)), 4),
            'pitch_spread_cents': round(float(np.percentile(cents, 75)-np.percentile(cents, 25)), 2)}


def detect(x, fs):
    hop = int(.005*fs)
    step = hop/fs  # 110 samples at 22050 Hz is not exactly 5 milliseconds.
    env = np.sqrt(np.maximum(uniform_filter1d(x*x, size=int(.015*fs))[::hop], 0))
    reference = float(np.percentile(env, 99.5))
    noise = max(float(np.percentile(env, 10)), 1e-7)
    peaks, _ = find_peaks(env, prominence=max(reference*.025, noise*2), distance=int(.18/.005))
    events = []
    for p in peaks:
        local = env[max(0, p-24):p+1]
        k = max(0, p-24) + int(np.argmin(local))
        if env[p] < max(noise*6, reference*.035):
            continue
        if env[p] < max(env[k]*2.3, 1e-9):
            continue
        # Last crossing of 18% peak gives an attack boundary, not envelope maximum.
        below = np.flatnonzero(env[k:p+1] <= max(env[p]*.18, env[k]*1.4))
        onset = k + int(below[-1]) if len(below) else k
        if events and onset - events[-1]['onset_frame'] < 30:
            continue
        events.append({'onset_frame': int(onset), 'peak_frame': int(p), 'peak_rms': float(env[p])})
    rows = []
    for j, ev in enumerate(events):
        o, p, peak = ev['onset_frame'], ev['peak_frame'], ev['peak_rms']
        next_o = events[j+1]['onset_frame'] if j+1 < len(events) else len(env)-1
        stop = min(next_o-6, o+int(6/.005), len(env)-1)
        reasons = []
        if stop-o < int(.65/.005):
            reasons.append('next_attack_too_close')
        before = env[max(0,o-20):max(1,o-4)]
        pre = float(np.median(before)) if len(before) else 0.
        prior_db = db(pre/peak)
        if prior_db > -18:
            reasons.append('previous_sound_or_background')
        # Require 100ms below -32dB (or near measured background) after attack.
        threshold = max(peak*10**(-32/20), noise*2)
        tail_start = max(p+30, o+60)
        end = stop
        settled = False
        for k in range(tail_start, max(tail_start, stop-20)):
            if np.max(env[k:k+20]) < threshold:
                end = min(stop, k+20)
                settled = True
                break
        if not settled:
            last = env[max(p, stop-20):stop]
            if len(last) and float(np.median(last)) > peak*10**(-27/20):
                reasons.append('tail_not_decayed_before_boundary')
        start_s = max(0., o*step-.035)
        end_s = min(len(x)/fs,max(start_s+.1, end*step))
        clip = x[int(start_s*fs):int(end_s*fs)]
        if len(clip) == 0:
            continue
        clipped = float(np.mean(abs(clip)>=.999))
        if clipped > .0001:
            reasons.append('source_clipping')
        snr = db(peak/noise)
        if snr < 24:
            reasons.append('low_envelope_snr')
        row = {'event_index': j, 'onset_s': round(o*step, 6),
               'start_s': round(start_s, 6), 'end_s': round(end_s, 6),
               'duration_s': round(end_s-start_s, 6), 'peak_rms_dbfs': db(peak),
               'pre_to_peak_db': prior_db, 'envelope_snr_db': snr,
               'source_clipped_fraction': clipped, 'tail_settled': settled, 'reject_reasons': reasons}
        if not reasons:
            row.update(pitch_summary(clip, fs))
            if row['periodicity'] < .55:
                reasons.append('low_periodicity_or_unpitched')
            if row['pitch_spread_cents'] is not None and row['pitch_spread_cents'] > 100:
                reasons.append('pitch_instability_or_octave_ambiguity')
        rows.append(row)
    return rows


def scan():
    records = [json.loads(s) for s in (SOURCE/'manifest.jsonl').read_text(encoding='utf-8').splitlines()]
    pool = [r for r in records if r['subset']=='core_plucked' and r['has_decay_keyword']]
    rows = []
    for i, r in enumerate(pool):
        fs, x, mode = load_audio(SOURCE/r['relative_path'], 22050)
        for e in detect(x, fs):
            e.update({k:r.get(k) for k in ('id','code','cname','relative_path','sha256','suggested_repeat_group','dynamics_from_filename','source_revision','source_url')})
            e['source_id'] = e.pop('id')
            e['event_id'] = hashlib.sha256(f"{r['sha256']}:{e['start_s']}:{e['end_s']}".encode()).hexdigest()[:20]
            e['downmix_mode'] = mode
            if r['code']=='T0078':
                e['reject_reasons'].append('instrument_excitation_requires_content_review')
            rows.append(e)
        if (i+1)%20 == 0:
            print(f'scanned {i+1}/{len(pool)}; proposed {len(rows)} events', flush=True)
    jsonl(OUT/'researcher/candidates.jsonl', rows)
    summary = {'source_files':len(pool), 'proposed_events':len(rows),
               'eligible_events':sum(not r['reject_reasons'] for r in rows),
               'eligible_by_code':dict(Counter(r['code'] for r in rows if not r['reject_reasons'])),
               'rejection_counts':dict(Counter(v for r in rows for v in r['reject_reasons']))}
    dump(OUT/'researcher/scan_summary.json',summary)
    print(json.dumps(summary,ensure_ascii=False,indent=2))


def choose_diverse(rows, n):
    """Spread estimated pitch, filename dynamics and recording families; no timbre scores."""
    rows = sorted(rows, key=lambda r:(r.get('f0_hz_estimate') or 0,r['event_id']))
    for j, r in enumerate(rows):
        r['register_bin_within_code'] = min(2, j*3//max(1,len(rows)))
    chosen, family, strata = [], Counter(), Counter()
    remaining = rows.copy()
    while remaining and len(chosen)<n:
        r = min(remaining, key=lambda v:(
            family[v['suggested_repeat_group']],
            strata[(v['register_bin_within_code'],v['dynamics_from_filename'])],
            strata[('pitch',v['register_bin_within_code'])],
            # Deterministic tie break avoids selecting on subjective timbre proxies.
            hashlib.sha256((v['event_id']+str(SEED)).encode()).hexdigest()))
        chosen.append(r)
        family[r['suggested_repeat_group']]+=1
        strata[(r['register_bin_within_code'],r['dynamics_from_filename'])]+=1
        strata[('pitch',r['register_bin_within_code'])]+=1
        # Same note or nearby tail is never selected twice.
        remaining=[v for v in remaining if v['event_id']!=r['event_id'] and not
                   (v['source_id']==r['source_id'] and v['start_s']<r['end_s'] and v['end_s']>r['start_s'])]
    return chosen


def normalize(x, fs, target=-31.):
    import pyloudnorm as pyln
    meter=pyln.Meter(fs)
    before=float(meter.integrated_loudness(x))
    if not np.isfinite(before):
        raise ValueError('non-finite loudness')
    # Measure on a safely audible scalar reference: absolute gating on very quiet
    # originals otherwise changes which blocks are included when gain is applied.
    reference_gain=.5/max(float(np.max(abs(x))),1e-12)
    shape_loudness=float(meter.integrated_loudness(x*reference_gain))-db(reference_gain)
    wanted=target-shape_loudness
    oversampled=resample_poly(x,4,1)
    peak=float(np.max(abs(oversampled)))
    gain=min(wanted, -2.-db(peak))
    y=x*10**(gain/20)
    # Tiny terminal taper only, well after the measured decay boundary.
    n=min(int(.005*fs),len(y)//10)
    y[-n:]*=np.linspace(1,0,n)
    pcm=np.clip(np.rint(y*32768),-32768,32767).astype(np.int16)
    final=pcm.astype(float)/32768
    return pcm, {'lufs_before':round(before,4), 'lufs_after':round(float(meter.integrated_loudness(final)),4),
                 'gain_db':round(gain,4), 'target_lufs':target, 'peak_limited':gain<wanted-1e-6,
                 'oversampled_peak_after_dbfs':round(db(np.max(abs(resample_poly(final,4,1)))),4)}


def build():
    allrows=[json.loads(s) for s in (OUT/'researcher/candidates.jsonl').read_text(encoding='utf-8').splitlines()]
    bycode=defaultdict(list)
    for r in allrows:
        if not r['reject_reasons']:
            bycode[r['code']].append(r)
    selected=[]
    pilot_codes=[]
    pilot_pool=[c for c,rr in sorted(bycode.items()) if len(set(r['suggested_repeat_group'] for r in rr))>=3 and len(rr)>=12]
    preferred_pilot=set(random.Random(SEED).sample(pilot_pool,min(12,len(pilot_pool))))
    # At most one pilot family per code, completely held out from main families.
    for code, rows in sorted(bycode.items()):
        if len(rows)<8:
            continue  # Keep sparse codes in the candidate log, not an unbalanced main set.
        groups=defaultdict(list)
        for r in rows:
            groups[r['suggested_repeat_group']].append(r)
        hold=[]
        if code in preferred_pilot:
            group=min(groups,key=lambda g:(-min(len(groups[g]),2),g))
            hold=choose_diverse(groups[group],2)
            if len(hold)==2 and len(rows)-len(groups[group])>=8:
                pilot_codes.append(code)
                rows=[r for r in rows if r['suggested_repeat_group']!=group]
            else:
                hold=[]
        main=choose_diverse(rows,8)
        for j,r in enumerate(main):
            r['block']='ABCD'[j%4]
            selected.append(r)
        for r in hold:
            r['block']='pilot'
            selected.append(r)
    rng=random.Random(SEED)
    rng.shuffle(selected)
    audio_dir=OUT/'listener/audio'
    audio_dir.mkdir(parents=True,exist_ok=True)
    audio_cache={}
    for j,r in enumerate(selected):
        r['sample_id']=f'S{j+1:04d}'
        key=r['relative_path']
        if key not in audio_cache:
            audio_cache.clear()
            audio_cache[key]=load_audio(SOURCE/key)
        fs,x,mode=audio_cache[key]
        a,b=round(r['start_s']*fs),round(r['end_s']*fs)
        clip=x[a:b]
        if fs!=44100:
            g=math.gcd(fs,44100)
            clip=resample_poly(clip,44100//g,fs//g)
        pcm,levels=normalize(clip,44100)
        path=audio_dir/f"{r['sample_id']}.wav"
        wavfile.write(path,44100,pcm)
        r.update(levels)
        r.update({'source_start_sample':a,'source_end_sample_exclusive':b,'source_rate_hz':fs,
                  'output_rate_hz':44100,'output_channels':1,'output_bits':16,
                  'audio_path':f"audio/{r['sample_id']}.wav",'output_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                  'human_review_status':'pending','human_review_comment':''})
    ids={r['sample_id'] for r in selected}
    for path in audio_dir.glob('*.wav'):
        if path.stem not in ids:
            path.unlink()
    jsonl(OUT/'researcher/manifest.jsonl',selected)
    table(OUT/'researcher/manifest.csv',selected)
    public={'version':VERSION,'samples':[{'id':r['sample_id'],'file':r['audio_path'],'block':r['block'],
                                         'duration':round((r['source_end_sample_exclusive']-r['source_start_sample'])/r['source_rate_hz'],3)} for r in selected]}
    (OUT/'listener/data.js').write_text('window.DATA = '+json.dumps(public,ensure_ascii=False)+';\n',encoding='utf-8')
    (OUT/'researcher/review-data.js').write_text('window.REVIEW = '+json.dumps(selected,ensure_ascii=False)+';\n',encoding='utf-8')
    for filename in ('index.html','app.js','style.css'):
        shutil.copyfile(ROOT/'scripts/annotation_ui'/filename,OUT/'listener'/filename)
    shutil.copyfile(ROOT/'scripts/annotation_ui/review.html',OUT/'researcher/review.html')
    counts=Counter(r['block'] for r in selected)
    report={'version':VERSION,'seed':SEED,'automatic_only':True,
            'unique_samples':len(selected),'instrument_codes':len(set(r['code'] for r in selected)),'unique_per_block':dict(counts),
            'hidden_repeats_per_block':{k:max(2,round(v*.1)) for k,v in counts.items()},
            'by_instrument':[{ 'code':c,'cname':rows[0]['cname'],
                'eligible':len(rows),'main':sum(r['code']==c and r['block']!='pilot' for r in selected),
                'pilot':sum(r['code']==c and r['block']=='pilot' for r in selected)} for c,rows in sorted(bycode.items())],
            'lufs_after_range':[min(r['lufs_after'] for r in selected),max(r['lufs_after'] for r in selected)],
            'peak_limited_count':sum(r['peak_limited'] for r in selected),
            'selection_variables':['instrument_code','estimated_pitch_tertile','filename_dynamics','source_repeat_group'],
            'not_selection_variables':['brightness','softness','thinness','candidate_timbre_indices'],
            'source_family_note':'filename-derived repeated-condition groups, not performer/session identities'}
    dump(OUT/'researcher/selection_report.json',report)
    rows=[{'sample_id':r['sample_id'],'block':r['block'],'brightness':'','softness':'','thinness':'','invalid_reason':'','comment':''} for r in selected]
    table(OUT/'researcher/blank_ratings.csv',rows)
    print(json.dumps(report,ensure_ascii=False,indent=2))


def listener_package_files(listener):
    """Only public UI assets and stimuli; never participant response folders."""
    names = ('index.html', 'app.js', 'style.css', 'data.js', '使用说明.txt', '来源及署名.txt')
    files = [listener/name for name in names]
    if not all(f.is_file() for f in files):
        raise ValueError('Listener UI assets are incomplete')
    return files + sorted((listener/'audio').rglob('*.wav'))


def pack():
    path=OUT/'anonymous_listener_pack.zip'
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for f in listener_package_files(OUT/'listener'):
            z.write(f,f.relative_to(OUT/'listener'))
    dump(OUT/'researcher/package_integrity.json',{'zip_sha256':hashlib.sha256(path.read_bytes()).hexdigest(), 'zip_bytes':path.stat().st_size})
    print(path)


def release(review_path):
    review=json.loads(Path(review_path).read_text(encoding='utf-8-sig'))
    if review['version']!=VERSION:
        raise ValueError('Review dataset version mismatch')
    decisions={r['sample_id']:r for r in review['reviews']}
    rows=[json.loads(s) for s in (OUT/'researcher/manifest.jsonl').read_text(encoding='utf-8').splitlines()]
    accepted=[]
    for r in rows:
        v=decisions.get(r['sample_id'],{})
        if v.get('verdict') not in ('accept','reject'):
            raise ValueError(f"Unreviewed sample {r['sample_id']}")
        if v.get('event_id')!=r['event_id'] or v.get('output_sha256')!=r['output_sha256']:
            raise ValueError(f"Stale review for {r['sample_id']}")
        if v['verdict']=='accept': accepted.append(r)
    if not accepted: raise ValueError('No accepted samples')
    suffix=hashlib.sha256(Path(review_path).read_bytes()).hexdigest()[:8]
    dest=OUT/f'released_listener_{suffix}'
    dest.mkdir(exist_ok=True)
    for f in ('index.html','app.js','style.css','使用说明.txt','来源及署名.txt'):
        shutil.copyfile(OUT/'listener'/f,dest/f)
    public={'version':VERSION+'-reviewed-'+suffix,'samples':[{'id':r['sample_id'],'file':r['audio_path'],'block':r['block'],'duration':r['duration_s']} for r in accepted]}
    if min(Counter(r['block'] for r in accepted).values())<18 or len(set(r['block'] for r in accepted))<5:
        raise ValueError('Review leaves too few stimuli for current five-block schedule; replace/rebalance first')
    (dest/'audio').mkdir(exist_ok=True)
    for r in accepted: shutil.copyfile(OUT/'listener'/r['audio_path'],dest/r['audio_path'])
    (dest/'data.js').write_text('window.DATA = '+json.dumps(public,ensure_ascii=False)+';\n',encoding='utf-8')
    dump(OUT/'researcher'/f'release_{suffix}.json',review)
    with zipfile.ZipFile(OUT/f'reviewed_listener_{suffix}.zip','w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(dest.rglob('*')):
            if f.is_file():z.write(f,f.relative_to(dest))
    print(dest)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--scan',action='store_true')
    p.add_argument('--build',action='store_true')
    p.add_argument('--pack',action='store_true')
    p.add_argument('--release-review',type=Path)
    args=p.parse_args()
    if args.scan: scan()
    if args.build: build()
    if args.pack: pack()
    if args.release_review: release(args.release_review)
