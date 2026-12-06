"""Check every delivered WAV and create a reproducible visual QC montage."""
import hashlib
import json
import sys
from collections import defaultdict,Counter
from pathlib import Path
import numpy as np
from scipy.io import wavfile
from prepare_timbre_annotation import ROOT,OUT,SOURCE,dump,table


def main():
    rows=[json.loads(s) for s in (OUT/'researcher/manifest.jsonl').read_text(encoding='utf-8').splitlines()]
    original={json.loads(s)['id']:json.loads(s) for s in (SOURCE/'manifest.jsonl').read_text(encoding='utf-8').splitlines()}
    groups=defaultdict(list)
    for r in rows: groups[r['code']].append(r)
    verified=set()
    for r in rows:
        source=original[r['source_id']]
        if r['source_id'] not in verified:
            assert hashlib.sha256((SOURCE/r['relative_path']).read_bytes()).hexdigest()==source['sha256']
            verified.add(r['source_id'])
        assert r['sha256']==source['sha256']
        assert r['source_start_sample']>=0 and r['source_end_sample_exclusive']<=source['frames']
        assert r['source_rate_hz']==source['sample_rate_hz']
        assert r['oversampled_peak_after_dbfs']<=-1.99
    roster=[]
    for code, rr in sorted(groups.items()):
        mainrows=[r for r in rr if r['block']!='pilot']
        pitch=[r['f0_hz_estimate'] for r in mainrows]
        roster.append({'code':code,'cname':rr[0]['cname'],'main_unique':len(mainrows),
          'pilot_unique':len(rr)-len(mainrows),'main_f0_estimate_min_hz':min(pitch),'main_f0_estimate_max_hz':max(pitch),
          'main_filename_dynamics':dict(Counter(r['dynamics_from_filename'] or 'unspecified' for r in mainrows)),
          'main_filename_condition_groups':len(set(r['suggested_repeat_group'] for r in mainrows)),
          'main_duration_min_s':min(r['duration_s'] for r in mainrows),'main_duration_max_s':max(r['duration_s'] for r in mainrows)})
    table(OUT/'researcher/instrument_roster.csv',roster)
    dump(OUT/'researcher/audio_validation.json',{'passed':True,'wav_count':len(rows),
          'verified_original_sources':len(verified),'unique_output_sha256':len(set(r['output_sha256'] for r in rows)),
          'sample_rate_hz':44100,'format':'mono PCM16','lufs_min':min(r['lufs_after'] for r in rows),
          'lufs_max':max(r['lufs_after'] for r in rows),'oversampled_peak_max_dbfs':max(r['oversampled_peak_after_dbfs'] for r in rows),
          'duration_min_s':min(r['duration_s'] for r in rows),'duration_max_s':max(r['duration_s'] for r in rows),
          'single_play_total_seconds':round(sum(r['duration_s'] for r in rows),3),
          'pending_human_listening':len(rows),'note':'An automated audit is not a content or perceptual-equal-loudness audit.'})
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    examples=[min(rr,key=lambda r:r['sample_id']) for _,rr in sorted(groups.items())]
    examples.append(max(rows,key=lambda r:r['gain_db']))
    fig,axes=plt.subplots(8,3,figsize=(18,20))
    for ax,r in zip(axes.flat,examples):
        fs,x=wavfile.read(OUT/'listener'/r['audio_path']);x=x.astype(float)/32768
        ax.plot(np.arange(0,len(x),32)/fs,x[::32],lw=.4,color='#236a66')
        ax.axvline(r['onset_s']-r['start_s'],color='#b67b33',lw=.8)
        ax.set_title(f"{r['sample_id']} | {r['code']} | {r['f0_hz_estimate']:.0f} Hz | gain {r['gain_db']:.1f}dB",fontsize=9)
        ax.set_xlabel('seconds',fontsize=8);ax.tick_params(labelsize=7)
        ax.set_xlim(0,len(x)/fs)
    fig.suptitle('Automatic waveform QC examples: one per code + highest gain (not a listening audit)',fontsize=15)
    fig.tight_layout(rect=(0,0,1,.98))
    fig.savefig(OUT/'researcher/qa_waveforms.png',dpi=125)
    print(f'PASS: {len(rows)} WAVs, {len(verified)} source hashes, lineage and peak checks; roster and montage saved')


if __name__=='__main__':main()
