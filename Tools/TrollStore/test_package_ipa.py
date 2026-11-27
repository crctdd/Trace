"""Unit fixtures only: these tests do not build an iOS app or IPA."""
import importlib.util
import pathlib
import plistlib
import tempfile
import unittest

MODULE = pathlib.Path(__file__).with_name('package_ipa.py')


class EntitlementsTests(unittest.TestCase):
    def test_expands_real_templates_with_original_team(self):
        self.assertTrue(MODULE.exists(), 'packaging implementation is missing')
        spec = importlib.util.spec_from_file_location('package_ipa', MODULE)
        assert spec is not None and spec.loader is not None
        package = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(package)
        root = MODULE.parents[2]
        for bundle_id, template in package.TEMPLATES.items():
            with self.subTest(bundle_id=bundle_id):
                ent = package.make_entitlements(root / template, bundle_id)
                self.assertEqual(ent['application-identifier'], '5M6X766FSQ.' + bundle_id)
                self.assertEqual(ent['com.apple.developer.team-identifier'], '5M6X766FSQ')
                self.assertEqual(ent['com.apple.security.application-groups'], ['group.com.justin.trace'])
                self.assertNotIn('get-task-allow', ent)
                if 'keychain-access-groups' in ent:
                    self.assertEqual(ent['keychain-access-groups'], ['5M6X766FSQ.com.justin.trace'])
                self.assertNotIn('$(', str(ent))

    def test_rejects_privileged_template_entitlements(self):
        import package_ipa as package
        with tempfile.TemporaryDirectory(prefix='trace-unit-fixture-') as directory:
            template = pathlib.Path(directory) / 'test-only.plist'
            template.write_bytes(plistlib.dumps({'platform-application': True}))
            with self.assertRaisesRegex(ValueError, 'Unsupported entitlement'):
                package.make_entitlements(template, 'com.justin.trace')

    def test_rejects_unknown_variables(self):
        import package_ipa as package
        with tempfile.TemporaryDirectory(prefix='trace-unit-fixture-') as directory:
            template = pathlib.Path(directory) / 'test-only.plist'
            template.write_bytes(plistlib.dumps({'key': '$(UNKNOWN)'}))
            with self.assertRaisesRegex(ValueError, 'Unknown'):
                package.make_entitlements(template, 'com.justin.trace')

    def test_validates_test_fixture_bundles_and_rejects_bad_metadata(self):
        import package_ipa as package
        self.assertTrue(hasattr(package, 'validate_app'), 'bundle validation is missing')
        with tempfile.TemporaryDirectory(prefix='trace-unit-fixture-') as directory:
            app = pathlib.Path(directory) / 'TestOnly.app'
            for bundle_id, name in [('com.justin.trace', ''),
                                    ('com.justin.trace.vpn', 'PlugIns/TestVPN.appex'),
                                    ('com.justin.trace.tracewidget', 'PlugIns/TestWidget.appex')]:
                bundle = app / name
                bundle.mkdir(parents=True, exist_ok=True)
                (bundle / 'Info.plist').write_bytes(plistlib.dumps({
                    'CFBundleIdentifier': bundle_id, 'CFBundleExecutable': 'TestOnly',
                    'MinimumOSVersion': '16.0', 'AppGroupIdentifier': package.APP_GROUP}))
                (bundle / 'TestOnly').write_bytes(b'\xcf\xfa\xed\xfeTEST FIXTURE NOT AN IOS BUILD')
            self.assertEqual(set(package.validate_app(app)), set(package.TEMPLATES))
            vpn_info = app / 'PlugIns/TestVPN.appex/Info.plist'
            original = vpn_info.read_bytes()
            for key, value, message in [('MinimumOSVersion', '17.1', '17.0'),
                                        ('AppGroupIdentifier', '$(APP_GROUP_IDENTIFIER)', 'AppGroupIdentifier'),
                                        ('CFBundleIdentifier', 'wrong.vpn', 'bundle')]:
                info = plistlib.loads(original)
                info[key] = value
                vpn_info.write_bytes(plistlib.dumps(info))
                with self.subTest(key=key), self.assertRaisesRegex(ValueError, message):
                    package.validate_app(app)
            vpn_info.write_bytes(original)
            import shutil
            shutil.rmtree(vpn_info.parent)
            with self.assertRaisesRegex(ValueError, 'vpn'):
                package.validate_app(app)


class PackagingCommandTests(unittest.TestCase):
    def test_signing_order_entitlement_readback_and_archive_contract(self):
        """Mock OS commands only; NOT a real IPA build or signing result."""
        import package_ipa as package
        from unittest.mock import patch
        import shutil
        import subprocess
        self.assertTrue(hasattr(package, 'package_app'), 'packaging orchestration is missing')
        with tempfile.TemporaryDirectory(prefix='trace-unit-fixture-') as directory:
            base = pathlib.Path(directory)
            app = base / 'TestOnly.app'
            for bundle_id, relative in [('com.justin.trace', ''),
                    ('com.justin.trace.vpn', 'PlugIns/VPN.appex'),
                    ('com.justin.trace.tracewidget', 'PlugIns/Widget.appex')]:
                bundle = app / relative
                bundle.mkdir(parents=True, exist_ok=True)
                (bundle / 'Info.plist').write_bytes(plistlib.dumps({
                    'CFBundleIdentifier': bundle_id, 'CFBundleExecutable': 'TestOnly',
                    'MinimumOSVersion': '17.0', 'AppGroupIdentifier': package.APP_GROUP}))
                (bundle / 'TestOnly').write_bytes(b'\xcf\xfa\xed\xfeTEST ONLY')
            framework = app / 'Frameworks/Test.framework'
            framework.mkdir(parents=True)
            (framework / 'Test').write_bytes(b'\xcf\xfa\xed\xfeTEST ONLY')
            (framework / 'resource.txt').write_text('not Mach-O')
            (framework / 'Alias').symlink_to('Test')
            calls = []
            signed = {}
            def run(command, **kwargs):
                calls.append(command)
                if command[:2] == ['ditto', '--rsrc']:
                    shutil.copytree(command[-2], command[-1], symlinks=True)
                elif command[:2] == ['codesign', '-f'] and '--entitlements' in command:
                    signed[command[-1]] = pathlib.Path(command[command.index('--entitlements') + 1]).read_bytes()
                elif command[:2] == ['codesign', '-d']:
                    return subprocess.CompletedProcess(command, 0, stdout=signed[command[-1]], stderr=b'')
                elif command[:4] == ['ditto', '-c', '-k', '--sequesterRsrc']:
                    self.assertTrue((pathlib.Path(command[-2]) / 'TestOnly.app/Frameworks/Test.framework/Alias').is_symlink())
                    pathlib.Path(command[-1]).write_bytes(b'UNIT TEST ARCHIVE PLACEHOLDER NOT IPA')
                return subprocess.CompletedProcess(command, 0, stdout=b'', stderr=b'')
            with patch.object(package.subprocess, 'run', side_effect=run):
                result = package.package_app(app, base / 'test-only.ipa', MODULE.parents[2])
            signing = [c for c in calls if c[:2] == ['codesign', '-f']]
            self.assertEqual(len(signing), 4)
            self.assertTrue(signing[0][-1].endswith('Test.framework/Test'))
            self.assertTrue(signing[-1][-1].endswith('TestOnly.app'))
            for command in signing:
                self.assertNotIn('--deep', command)
                self.assertEqual(command[2:4], ['-s', '-'])
            self.assertIn(['codesign', '--verify', '--deep', '--strict', signing[-1][-1]], calls)
            self.assertEqual(len([c for c in calls if c[:2] == ['codesign', '-d']]), 3)
            archive = [c for c in calls if c[:2] == ['ditto', '-c']][0]
            self.assertIn('--keepParent', archive)
            self.assertEqual(pathlib.Path(archive[-2]).name, 'Payload')
            self.assertEqual(len(result), 64)
            self.assertTrue((base / 'test-only.ipa.sha256').exists())

    def test_signed_entitlements_must_match_exactly(self):
        import package_ipa as package
        self.assertTrue(hasattr(package, 'validate_signed_entitlements'))
        expected = {'application-identifier': '5M6X766FSQ.com.justin.trace'}
        package.validate_signed_entitlements(plistlib.dumps(expected), expected)
        for invalid in [{}, dict(expected, **{'get-task-allow': True}),
                        dict(expected, **{'platform-application': True})]:
            with self.assertRaisesRegex(ValueError, 'entitlements'):
                package.validate_signed_entitlements(plistlib.dumps(invalid), expected)


if __name__ == '__main__':
    unittest.main()
