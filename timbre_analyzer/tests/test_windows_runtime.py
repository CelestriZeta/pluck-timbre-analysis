import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from windows_runtime import check_runtime, RUNTIME_KEY


class RuntimeTests(unittest.TestCase):
    def probe(self, version=None, release=0, user_only=False):
        def read(hive, key, name, view):
            if key == RUNTIME_KEY:
                return version if not user_only or hive == 'HKEY_CURRENT_USER' else None
            return release
        with patch('windows_runtime._registry_value', side_effect=read):
            return check_runtime()

    def test_missing_both_components(self):
        result = self.probe()
        self.assertFalse(result['ready'])
        self.assertEqual(len(result['missing']), 2)

    def test_supported_components(self):
        self.assertTrue(self.probe('149.0.4022.80', 528040)['ready'])

    def test_per_user_install_is_accepted(self):
        self.assertTrue(self.probe('100.0.1.0', 533320, user_only=True)['ready'])

    def test_invalid_versions_are_not_installed(self):
        for version in (None, '', '0.0.0.0', 'not a version', '149.0', '-1.2.3.4'):
            with self.subTest(version=version):
                result = self.probe(version, 528040)
                self.assertFalse(result['ready'])
                self.assertIn('Microsoft Edge WebView2 Runtime', result['missing'])

    def test_outdated_webview_is_rejected(self):
        for version in ('85.0.999.0', '99.0.9999.0'):
            self.assertFalse(self.probe(version, 528040)['ready'])

    def test_dotnet_baseline_is_enforced(self):
        result = self.probe('149.0.4022.80', 528039)
        self.assertFalse(result['ready'])
        self.assertEqual(result['missing'], ['Microsoft .NET Framework 4.8'])
