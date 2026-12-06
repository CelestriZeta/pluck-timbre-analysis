import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from timbre_features import (Settings, CANDIDATES, extract_features, harmonic_analysis,
                             exploratory_low_harmonic_persistence)
from analyze_ccmusic import nested_predict, bh_adjust


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = Settings()
        cls.time = np.arange(3*cls.cfg.sample_rate) / cls.cfg.sample_rate
        cls.tone = sum(np.sin(2*np.pi*220*k*cls.time)/k for k in range(1, 13))

    def test_period_estimate_on_known_harmonic_signal(self):
        f0, *_ = harmonic_analysis(self.tone, self.cfg)
        self.assertLess(abs(np.nanmedian(f0)-220), 1)

    def test_candidate_gain_invariance(self):
        a, b = extract_features(self.tone), extract_features(self.tone*.03125)
        for names in CANDIDATES.values():
            for key in names:
                self.assertTrue(np.isfinite(a[key]), key)
                self.assertAlmostEqual(a[key], b[key], places=8, msg=key)
        self.assertAlmostEqual(b["rms_dbfs"]-a["rms_dbfs"], 20*np.log10(.03125), places=8)

    def test_operational_residual_increases_with_added_noise(self):
        noise = np.random.default_rng(42).normal(size=len(self.tone))
        clean = extract_features(self.tone)
        noisy = extract_features(self.tone + .4*noise)
        self.assertGreater(noisy["residual_median"], clean["residual_median"])
        self.assertLess(noisy["pure_persistent_harmonicity"], clean["pure_persistent_harmonicity"])

    def test_unvoiced_noise_is_not_claimed_to_have_a_reliable_harmonic_index(self):
        noise = np.random.default_rng(9).normal(size=len(self.tone))
        f = extract_features(noise)
        self.assertLess(f["voiced_fraction"], .1)
        self.assertTrue(np.isnan(f["pure_persistent_harmonicity"]))

    def test_invalid_audio_rejected(self):
        for signal in [np.zeros(22050), np.full(22050, np.nan), np.ones(20)]:
            with self.assertRaises(ValueError):
                extract_features(signal)

    def test_outer_prediction_does_not_use_held_out_label(self):
        x = np.arange(20, dtype=float).reshape(10, 2)
        x[2, 0] = np.nan
        y = np.arange(10, dtype=float)
        a, *_ = nested_predict(x, y, ["one"]*10, "leave_stimulus_out")
        altered = y.copy()
        altered[0] = 1000
        b, *_ = nested_predict(x, altered, ["one"]*10, "leave_stimulus_out")
        self.assertAlmostEqual(a[0], b[0], places=10)

    def test_fdr_adjustment(self):
        actual = bh_adjust([.01, .04, .03, np.nan])
        np.testing.assert_allclose(actual[:3], [.03, .04, .04])
        self.assertTrue(np.isnan(actual[3]))

    def test_persistence_index_gain_invariance_and_bounds(self):
        a = exploratory_low_harmonic_persistence(self.tone)
        b = exploratory_low_harmonic_persistence(self.tone*.1)
        key = "soft_low_harmonic_persistence_exploratory"
        self.assertAlmostEqual(a[key], b[key], places=9)
        self.assertGreaterEqual(a[key], 0)
        self.assertLessEqual(a[key], 1)


if __name__ == "__main__":
    unittest.main()
