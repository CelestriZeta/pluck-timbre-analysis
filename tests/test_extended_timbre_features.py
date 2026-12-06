import sys
import unittest
from pathlib import Path
import numpy as np
from threadpoolctl import threadpool_limits

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
from extended_timbre_features import extract_extended, peak_roughness, DICTIONARY, FS
from explore_p001_features import nested_model, PartialRankSelector


class ExtendedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        time = np.arange(FS)/FS
        age = np.maximum(time-.035, 0)
        cls.envelope = (time >= .035)*(1-np.exp(-age/.004))*np.exp(-age/.3)
        cls.tone = cls.envelope*sum(np.sin(2*np.pi*220*k*age)/k for k in range(1, 9))
        cls.meta = {'onset_s': '.035', 'start_s': '0', 'f0_hz_estimate': '220'}
        with threadpool_limits(limits=1):
            cls.features = extract_extended(cls.tone, cls.meta)

    def test_schema_bounds_and_gain_invariance(self):
        with threadpool_limits(limits=1):
            b = extract_extended(self.tone*.03125, self.meta)
        self.assertEqual(set(b), set(DICTIONARY))
        for key, value in self.features.items():
            if np.isfinite(value):
                self.assertAlmostEqual(value, b[key], places=7, msg=key)
            else:
                self.assertFalse(np.isfinite(b[key]), key)
        for key in ['spectral_entropy', 'erb_entropy', 'harmonic_entropy8', 'harmonic_even_fraction']:
            self.assertGreaterEqual(b[key], 0, key)
            self.assertLessEqual(b[key], 1, key)

    def test_roughness_proxy_separated_vs_beating_pair(self):
        beating = peak_roughness(np.array([1000., 1070.]), np.array([1., 1.]))
        separated = peak_roughness(np.array([1000., 1500.]), np.array([1., 1.]))
        self.assertGreater(beating, separated*5)
        self.assertAlmostEqual(beating, peak_roughness(np.array([1000., 1070.]), np.array([.1, .1])))

    def test_known_exponential_energy_decay(self):
        time = np.arange(FS)/FS
        age = np.maximum(time-.035, 0)
        x = (time >= .035)*np.exp(-age/.3)*np.sin(2*np.pi*220*age)
        with threadpool_limits(limits=1):
            f = extract_extended(x, self.meta)
        self.assertAlmostEqual(f['decay_full_db_s'], -20/(.3*np.log(10)), delta=.4)
        self.assertLess(f['energy_t25_s'], f['energy_t75_s'])

    def test_selector_preserves_controls_and_rejects_constant_column(self):
        rng = np.random.default_rng(4)
        x = rng.normal(size=(80, 6))
        x[:, 4] = 0
        y = x[:, 5]+rng.normal(size=80)*.01
        selector = PartialRankSelector(k=1).fit(x, y)
        np.testing.assert_array_equal(selector.selected_, [0, 1, 2, 5])

    def test_selection_and_tuning_do_not_see_held_out_group_labels(self):
        rng = np.random.default_rng(12)
        rows = []
        for i in range(24):
            row = dict(zip(['pitch_midi', 'duration_s', 'rms_dbfs', 'f1', 'f2'], rng.normal(size=5)))
            row.update(sample_id=str(i), code=str(i//3), brightness=float(np.clip(4+row['f1'], 1, 7)))
            rows.append(row)
        keys = ['pitch_midi', 'duration_s', 'rms_dbfs', 'f1', 'f2']
        changed = [{**r, 'brightness': 1000 if i < 3 else r['brightness']} for i, r in enumerate(rows)]
        with threadpool_limits(limits=1):
            a, _ = nested_model(rows, 'brightness', keys, [r['code'] for r in rows], 'leave_code_out', single=True)
            b, _ = nested_model(changed, 'brightness', keys, [r['code'] for r in rows], 'leave_code_out', single=True)
        aa = {r['sample_id']: r['predicted'] for r in a}
        bb = {r['sample_id']: r['predicted'] for r in b}
        for i in range(3):
            self.assertAlmostEqual(aa[str(i)], bb[str(i)], places=10)


if __name__ == '__main__':
    unittest.main()
