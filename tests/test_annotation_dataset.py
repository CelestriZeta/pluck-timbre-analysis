"""Checks that protect stimulus provenance and avoid test/train family leakage."""
import hashlib
import json
import sys
import unittest
from collections import Counter
from pathlib import Path
import numpy as np
from scipy.io import wavfile
import tempfile
import zipfile
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from prepare_timbre_annotation import detect,normalize,OUT,pack


class PackagingTests(unittest.TestCase):
    def test_anonymous_package_excludes_collected_ratings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            listener = root/'listener'
            (listener/'audio').mkdir(parents=True)
            (listener/'P001').mkdir()
            (root/'researcher').mkdir()
            for name in ('index.html', 'app.js', 'style.css', 'data.js', '使用说明.txt', '来源及署名.txt'):
                (listener/name).write_text('public', encoding='utf-8')
            (listener/'audio/S0001.wav').write_bytes(b'public stimulus')
            (listener/'P001/P001_A_ratings.csv').write_text('private scores', encoding='utf-8')
            with patch('prepare_timbre_annotation.OUT', root):
                pack()
            with zipfile.ZipFile(root/'anonymous_listener_pack.zip') as archive:
                self.assertIn('audio/S0001.wav', archive.namelist())
                self.assertEqual(len(archive.namelist()), 7)
                self.assertFalse(any('P001' in name or 'ratings' in name for name in archive.namelist()))


class SegmentationTests(unittest.TestCase):
    def test_separated_plucks_keep_attack_and_reject_reexcitation(self):
        fs=22050
        t=np.arange(int(fs*5))/fs
        x=np.zeros_like(t)
        for onset,amp in ((.5,.5),(2.,.4),(2.25,.4),(3.8,.5)):
            age=t-onset
            x+=amp*np.sin(2*np.pi*220*np.maximum(age,0))*np.exp(-np.maximum(age,0)/.12)*(age>=0)
        events=detect(x,fs)
        accepted=[r for r in events if not r['reject_reasons']]
        self.assertGreaterEqual(len(accepted),2)
        self.assertTrue(any(r['start_s']<=.5<r['end_s'] for r in accepted))
        self.assertTrue(any('next_attack_too_close' in r['reject_reasons'] for r in events))

    def test_scalar_gain_preserves_envelope_and_reaches_level(self):
        fs=44100
        t=np.arange(fs*2)/fs
        x=.2*np.sin(2*np.pi*220*t)*np.exp(-t/0.4)
        y,meta=normalize(x,fs)
        self.assertAlmostEqual(meta['lufs_after'],-31,places=2)
        # Ignore the explicitly documented last 5ms fade and PCM quantisation.
        yf=y.astype(float)/32768
        a=x[:fs];b=yf[:fs]
        self.assertGreater(np.corrcoef(a,b)[0,1],.99999)
        self.assertLessEqual(meta['oversampled_peak_after_dbfs'],-1.99)

    def test_late_recording_onset_has_no_hop_rounding_drift(self):
        fs=22050
        t=np.arange(fs*45)/fs
        age=t-43.
        x=.4*np.sin(2*np.pi*220*np.maximum(age,0))*np.exp(-np.maximum(age,0)/.12)*(age>=0)
        events=[r for r in detect(x,fs) if not r['reject_reasons']]
        self.assertTrue(any(r['start_s']<=43.<r['end_s'] and abs(r['onset_s']-43.)<.03 for r in events))


@unittest.skipUnless((OUT/'researcher/manifest.jsonl').exists(),'Build annotation dataset first')
class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=[json.loads(s) for s in (OUT/'researcher/manifest.jsonl').read_text(encoding='utf-8').splitlines()]

    def test_family_separation_and_balance(self):
        pilot={r['suggested_repeat_group'] for r in self.rows if r['block']=='pilot'}
        main={r['suggested_repeat_group'] for r in self.rows if r['block']!='pilot'}
        self.assertFalse(pilot&main)
        self.assertEqual(set(Counter(r['code'] for r in self.rows if r['block']!='pilot').values()),{8})
        self.assertEqual(set(Counter(r['block'] for r in self.rows if r['block']!='pilot').values()),{46})

    def test_audio_integrity_and_blank_labels(self):
        digests=[]
        for r in self.rows:
            self.assertFalse(r['reject_reasons'])
            self.assertEqual(r['human_review_status'],'pending')
            p=OUT/'listener'/r['audio_path']
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),r['output_sha256'])
            fs,x=wavfile.read(p)
            self.assertEqual((fs,x.ndim,x.dtype),(44100,1,np.dtype('int16')))
            self.assertGreater(len(x)/fs,.35)
            self.assertLessEqual(len(x)/fs,6.1)
            self.assertLess(abs(r['lufs_after']+31),.03)
            digests.append(r['output_sha256'])
        self.assertEqual(len(digests),len(set(digests)))
        import csv
        with (OUT/'researcher/blank_ratings.csv').open(encoding='utf-8-sig') as f:
            for r in csv.DictReader(f):
                self.assertTrue(all(r[k]=='' for k in ('brightness','softness','thinness')))

    def test_source_intervals_do_not_overlap(self):
        for i,r in enumerate(self.rows):
            for s in self.rows[i+1:]:
                if s['source_id']==r['source_id']:
                    self.assertTrue(r['end_s']<=s['start_s'] or s['end_s']<=r['start_s'])


if __name__=='__main__':unittest.main()
