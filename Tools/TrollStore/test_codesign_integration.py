"""Real macOS codesign/ditto smoke test. Fixture binaries are NOT an iOS app."""
import pathlib
import plistlib
import subprocess
import tempfile
import unittest
import zipfile
from package_ipa import APP_GROUP, package_app

ROOT = pathlib.Path(__file__).resolve().parents[2]

class RealSigningTests(unittest.TestCase):
    def test_real_macos_fixture_signing_and_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            source = base / 'fixture.c'
            source.write_text('int main(void) { return 0; }\n')
            binary = base / 'fixture'
            subprocess.run(['xcrun', 'clang', str(source), '-o', str(binary)], check=True)
            app = base / 'Trace.app'
            for bundle, bid in [(app, 'com.justin.trace'),
                                (app / 'PlugIns/TraceVPN.appex', 'com.justin.trace.vpn'),
                                (app / 'PlugIns/TraceWidgetExtension.appex', 'com.justin.trace.tracewidget')]:
                bundle.mkdir(parents=True)
                executable = bundle / 'fixture'
                executable.write_bytes(binary.read_bytes())
                executable.chmod(0o755)
                (bundle / 'Info.plist').write_bytes(plistlib.dumps({
                    'CFBundleIdentifier': bid, 'CFBundleExecutable': 'fixture',
                    'CFBundlePackageType': 'APPL' if bundle == app else 'XPC!',
                    'MinimumOSVersion': '16.0', 'AppGroupIdentifier': APP_GROUP}))
            framework = app / 'Frameworks/Fixture.framework'
            framework.mkdir(parents=True)
            subprocess.run(['xcrun', 'clang', '-dynamiclib', str(source), '-o', str(framework / 'Fixture')], check=True)
            (framework / 'Info.plist').write_bytes(plistlib.dumps({
                'CFBundleIdentifier': 'test.fixture.framework', 'CFBundleExecutable': 'Fixture',
                'CFBundlePackageType': 'FMWK'}))
            output = base / 'out/fixture.ipa'
            digest = package_app(app, output, ROOT)
            self.assertTrue(output.is_file())
            self.assertIn(digest, output.with_suffix('.ipa.sha256').read_text())
            with zipfile.ZipFile(output) as archive:
                self.assertIn('Payload/Trace.app/PlugIns/TraceVPN.appex/fixture', archive.namelist())

if __name__ == '__main__':
    unittest.main()
