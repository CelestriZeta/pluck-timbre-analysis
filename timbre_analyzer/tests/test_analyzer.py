import io
import hashlib
import json
import sys
import threading
import unittest
from unittest.mock import patch
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request
from urllib.error import HTTPError
from urllib.parse import unquote
import numpy as np
from scipy.io import wavfile

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from engine.analyzer import analyze_audio, decode_wav, score_features, MODELS
from server import Handler, ThreadingHTTPServer, EXAMPLES


def wav_bytes(signal, rate=44100):
    buf = io.BytesIO()
    wavfile.write(buf, rate, np.asarray(signal, dtype=np.float32))
    return buf.getvalue()


class AnalyzerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = (APP/'research/example.wav').read_bytes()
        cls.result = analyze_audio(cls.example)

    def test_research_example_feature_parity_and_scoring(self):
        expected = json.loads((APP/'research/example_expected.json').read_text(encoding='utf-8'))
        for key, value in expected.items():
            self.assertAlmostEqual(self.result['features'][key], value, places=7, msg=key)
        self.assertTrue(self.result['quality']['score_available'])
        self.assertEqual(self.result['audio']['research_sample'], 'S0015')
        self.assertEqual(set(self.result['scores']), {'brightness', 'softness', 'thinness'})
        self.assertNotIn('total', self.result)
        self.assertAlmostEqual(self.result['scores']['brightness']['value'], 2.4126809297716223, places=8)

    def test_json_finite_and_images_have_real_data(self):
        json.dumps(self.result, allow_nan=False)
        self.assertGreater(len(self.result['waveform']['peaks']), 100)
        heat = self.result['charts']['spectrogram']['db']
        self.assertEqual(len(heat), 150)
        self.assertGreater(np.ptp(heat), 30)
        self.assertEqual(len(self.result['parameters']), 9)

    def test_all_bundled_examples_are_identified_and_analyzable(self):
        self.assertEqual(len(EXAMPLES), 32)
        self.assertEqual(len({e['sample_id'] for e in EXAMPLES}), 32)
        self.assertEqual(len({e['code'] for e in EXAMPLES}), 23)
        for example in EXAMPLES:
            with self.subTest(sample_id=example['sample_id']):
                payload = (APP/'research'/example['file']).read_bytes()
                self.assertEqual(hashlib.sha256(payload).hexdigest(), example['sha256'])
                result = analyze_audio(payload)
                self.assertEqual(result['audio']['research_sample'], example['sample_id'])
                self.assertTrue(result['quality']['score_available'], result['quality']['blockers'])

    def test_noise_has_no_fabricated_pitch_scores(self):
        noise = np.random.default_rng(5).normal(0, .02, 44100)
        r = analyze_audio(wav_bytes(noise))
        self.assertFalse(r['quality']['score_available'])
        self.assertIsNone(r['audio']['f0_hz'])
        self.assertTrue(all(s['value'] is None for s in r['scores'].values()))
        parameters = {p['key']: p['value'] for p in r['parameters']}
        self.assertIsNone(parameters['low_support_deficit'])
        self.assertIsNotNone(parameters['early_body_js'])

    def test_silent_and_malformed_inputs_rejected(self):
        for payload in [b'not audio', wav_bytes(np.zeros(44100))]:
            with self.assertRaises(ValueError):
                analyze_audio(payload)
        with self.assertRaises(ValueError):
            analyze_audio(self.example, start=2, end=1)
        with self.assertRaises(ValueError):
            analyze_audio(self.example, start=float('nan'))

    def test_multiple_plucks_disable_scores(self):
        time = np.arange(44100*2)/44100
        x = np.zeros_like(time)
        for start in [.06, .8, 1.5]:
            age = np.maximum(time-start, 0)
            x += .15*(time >= start)*(1-np.exp(-age/.003))*np.exp(-age/.13)*np.sin(2*np.pi*220*age)
        r = analyze_audio(wav_bytes(x))
        self.assertGreater(r['quality']['attack_count'], 1)
        self.assertFalse(r['quality']['score_available'])

    def test_stereo_cancellation_uses_energy_channel(self):
        t = np.arange(44100)/44100
        x = .1*np.sin(2*np.pi*220*t)
        fs, mono, channels, mode, _ = decode_wav(wav_bytes(np.column_stack([x, -x])))
        self.assertEqual(channels, 2)
        self.assertGreater(np.std(mono), .05)
        self.assertIn('相消', mode)

    def test_manual_crop_and_onset_are_respected(self):
        r = analyze_audio(self.example, start=.02, end=1.5, manual_onset=.015)
        self.assertAlmostEqual(r['audio']['selected_duration_s'], 1.48, places=3)
        self.assertEqual(r['audio']['alignment'], '手动定位')
        self.assertAlmostEqual(r['audio']['onset_s'], .015)
        self.assertIsNone(r['audio']['research_sample'])

    def test_missing_feature_uses_saved_missing_indicator(self):
        values = dict(self.result['features']); values['low4_fraction'] = float('nan')
        for name, s in score_features(values).items():
            self.assertIn('low4_fraction', s['imputed'])
            self.assertTrue(1 <= s['value'] <= 7)


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f'http://127.0.0.1:{cls.server.server_port}'
        cls.opener = build_opener(ProxyHandler({}))

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.thread.join(3)

    def test_static_and_health_routes(self):
        for route in ['/', '/style.css', '/app.js', '/favicon.svg', '/api/health', '/api/example']:
            with self.opener.open(self.url+route, timeout=5) as response:
                self.assertEqual(response.status, 200)
                self.assertGreater(len(response.read()), 10)
        with self.assertRaises(HTTPError) as error:
            self.opener.open(self.url+'/../research/models.json')
        self.assertEqual(error.exception.code, 404)

    def test_local_upload_and_foreign_origin_rejection(self):
        payload = (APP/'research/example.wav').read_bytes()
        request = Request(self.url+'/api/analyze', data=payload, headers={'Content-Type':'audio/wav','Origin':self.url})
        with self.opener.open(request, timeout=20) as response:
            r = json.loads(response.read())
            self.assertTrue(r['quality']['score_available'])
        request = Request(self.url+'/api/analyze', data=payload, headers={'Origin':'https://unrelated.example'})
        with self.assertRaises(HTTPError) as error:
            self.opener.open(request)
        self.assertEqual(error.exception.code, 403)

    def test_random_example_metadata_and_previous_exclusion(self):
        # Fix the choice function, so exclusion is checked without a probabilistic assertion.
        with patch('server.random.choice', side_effect=lambda candidates: candidates[0]):
            with self.opener.open(self.url+'/api/example') as response:
                first = response.headers['X-Example-Id']
                self.assertEqual(first, EXAMPLES[0]['sample_id'])
                self.assertEqual(unquote(response.headers['X-Example-Name']), EXAMPLES[0]['name'])
                self.assertEqual(response.read(), (APP/'research'/EXAMPLES[0]['file']).read_bytes())
            with self.opener.open(self.url+'/api/example?exclude='+first) as response:
                self.assertNotEqual(response.headers['X-Example-Id'], first)
            with self.opener.open(self.url+'/api/example?exclude=../../not-a-file') as response:
                self.assertEqual(response.headers['X-Example-Id'], first)


if __name__ == '__main__':
    unittest.main()
