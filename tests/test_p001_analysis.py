import sys
import unittest
from pathlib import Path

import numpy as np
from scipy.stats import t

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from analyze_p001 import event_features, rank_fit, predict_nested, BASE, CANDIDATES


class P001Tests(unittest.TestCase):
    def test_event_descriptors_gain_invariance(self):
        fs = 22050
        time = np.arange(fs)/fs
        age = np.maximum(time-.035, 0)
        envelope = (time >= .035)*(1-np.exp(-age/.004))*np.exp(-age/.18)
        x = envelope*sum(np.sin(2*np.pi*220*k*age)/k for k in range(1, 13))
        meta = {'onset_s': '.035', 'start_s': '0', 'f0_hz_estimate': '220'}
        a, b = event_features(x, meta), event_features(x*.1, meta)
        for key in BASE+CANDIDATES:
            self.assertTrue(np.isfinite(a[key]), key)
            self.assertAlmostEqual(a[key], b[key], places=8, msg=key)
        self.assertAlmostEqual(b['rms_dbfs']-a['rms_dbfs'], -20, places=8)
        self.assertLess(a['energy_t50_s'], a['energy_t90_s'])

    def test_cluster_sandwich_matches_full_design(self):
        from scipy.stats import rankdata
        rng = np.random.default_rng(31)
        groups = np.repeat(np.arange(12), 8)
        x = rng.normal(size=96)
        y = .5*x+np.repeat(rng.normal(size=12), 8)+rng.normal(size=96)
        z = np.column_stack([np.ones(96), rng.normal(size=96)])
        _, actual = rank_fit(x, y, z, groups)
        d = np.column_stack([z, rankdata(x)])
        beta = np.linalg.lstsq(d, rankdata(y), rcond=None)[0]
        e = rankdata(y)-d@beta
        bread = np.linalg.inv(d.T@d)
        meat = sum(np.outer(d[groups == g].T@e[groups == g], d[groups == g].T@e[groups == g]) for g in range(12))
        covariance = bread@meat@bread*(12/11)*(95/93)
        expected = 2*t.sf(abs(beta[-1]/np.sqrt(covariance[-1, -1])), 11)
        self.assertAlmostEqual(actual, expected, places=10)

    def test_group_held_out_labels_cannot_change_prediction(self):
        from threadpoolctl import threadpool_limits
        rng = np.random.default_rng(6)
        x = rng.normal(size=(40, 3))
        y = np.clip(4+x[:, 0]+rng.normal(size=40), 1, 7)
        groups = np.repeat(np.arange(10), 4)
        altered = y.copy()
        altered[:4] = 1000
        with threadpool_limits(limits=1):
            a, *_ = predict_nested(x, y, groups, logo=True)
            b, *_ = predict_nested(x, altered, groups, logo=True)
        np.testing.assert_allclose(a[:4], b[:4])


if __name__ == '__main__':
    unittest.main()
