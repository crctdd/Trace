"""Static contract tests for the cloud build entry point (not an iOS build)."""
import pathlib
import subprocess
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]

class BuildContractTests(unittest.TestCase):
    def test_build_entry_point_has_safe_device_build_and_packaging(self):
        path = ROOT / 'Tools/TrollStore/build.sh'
        self.assertTrue(path.is_file(), 'cloud build entry point is missing')
        text = path.read_text()
        for required in ('set -euo pipefail', 'generic/platform=iOS', 'CODE_SIGNING_ALLOWED=NO',
                         'CODE_SIGNING_REQUIRED=NO', 'ARCHS=arm64', 'package_ipa.py',
                         'verify_quiche_symbols.sh', 'PIPESTATUS'):
            self.assertIn(required, text)
        subprocess.run(['bash', '-n', str(path)], check=True)

if __name__ == '__main__':
    unittest.main()
