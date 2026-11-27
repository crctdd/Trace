#!/usr/bin/env python3
"""Package an existing unsigned Trace iOS app for TrollStore (not an app builder)."""
import argparse
import hashlib
import os
import plistlib
import subprocess
import tempfile
import re
from pathlib import Path

TEAM = '5M6X766FSQ'
APP_GROUP = 'group.com.justin.trace'
TEMPLATES = {
    'com.justin.trace': 'Trace/Trace.entitlements',
    'com.justin.trace.vpn': 'TraceVPN/TraceVPN.entitlements',
    'com.justin.trace.tracewidget': 'TraceWidget/TraceWidget.entitlements',
}


def make_entitlements(template, bundle_id):
    values = {'APP_GROUP_IDENTIFIER': APP_GROUP, 'AppIdentifierPrefix': TEAM + '.'}

    def expand(value):
        if isinstance(value, str):
            def replace(match):
                name = match.group(1)
                if name not in values:
                    raise ValueError('Unknown entitlement variable: ' + name)
                return values[name]
            value = re.sub(r'\$\(([^)]+)\)', replace, value)
            if '$' in value:
                raise ValueError('Unresolved entitlement variable: ' + value)
            return value
        if isinstance(value, list):
            return [expand(item) for item in value]
        if isinstance(value, dict):
            return {key: expand(item) for key, item in value.items()}
        return value

    entitlements = expand(plistlib.loads(Path(template).read_bytes()))
    if not isinstance(entitlements, dict):
        raise ValueError('Entitlements template must be a dictionary')
    allowed = {'com.apple.developer.networking.networkextension',
               'com.apple.security.application-groups', 'keychain-access-groups',
               'get-task-allow', 'application-identifier', 'com.apple.developer.team-identifier'}
    unsupported = set(entitlements) - allowed
    if unsupported:
        raise ValueError('Unsupported entitlement: ' + ', '.join(sorted(unsupported)))
    entitlements.pop('get-task-allow', None)
    entitlements['application-identifier'] = TEAM + '.' + bundle_id
    entitlements['com.apple.developer.team-identifier'] = TEAM
    return entitlements


MACHO_MAGICS = {bytes.fromhex(value) for value in (
    'feedface', 'cefaedfe', 'feedfacf', 'cffaedfe',
    'cafebabe', 'bebafeca', 'cafebabf', 'bfbafeca')}


def is_macho(path):
    if not path.is_file():
        return False
    with path.open('rb') as stream:
        return stream.read(4) in MACHO_MAGICS


def read_info(bundle):
    return plistlib.loads((bundle / 'Info.plist').read_bytes())


def validate_app(app):
    app = Path(app)
    bundles = [app] + sorted((app / 'PlugIns').glob('*.appex'))
    found = {}
    for bundle in bundles:
        info = read_info(bundle)
        bundle_id = info.get('CFBundleIdentifier')
        if bundle_id not in TEMPLATES or bundle_id in found:
            raise ValueError(f'Unexpected or duplicate bundle identifier: {bundle_id}')
        if (bundle == app) != (bundle_id == 'com.justin.trace'):
            raise ValueError(f'Invalid main/extension bundle: {bundle_id}')
        version = info.get('MinimumOSVersion', '')
        if not isinstance(version, str) or not re.fullmatch(r'\d+(\.\d+){0,2}', version):
            raise ValueError(f'Missing/invalid MinimumOSVersion: {bundle}')
        parts = tuple(map(int, version.split('.')))
        if (parts + (0, 0))[:3] > (17, 0, 0):
            raise ValueError(f'MinimumOSVersion exceeds 17.0: {bundle}: {version}')
        if info.get('AppGroupIdentifier') != APP_GROUP:
            raise ValueError(f'AppGroupIdentifier must be {APP_GROUP}: {bundle}')
        executable = info.get('CFBundleExecutable', '')
        if not executable or Path(executable).name != executable or not is_macho(bundle / executable):
            raise ValueError(f'Missing/invalid Mach-O bundle executable: {bundle}')
        found[bundle_id] = bundle
    missing = set(TEMPLATES) - set(found)
    if missing:
        raise ValueError('Missing required embedded bundles: ' + ', '.join(sorted(missing)))
    return found


def validate_signed_entitlements(data, expected):
    actual = plistlib.loads(data)
    if actual != expected:
        raise ValueError(f'Signed entitlements differ from expected: {actual!r}')


def package_app(app, output, root):
    """Sign a staging copy; never mutate the build product. Return SHA-256."""
    app, output, root = Path(app).resolve(), Path(output).resolve(), Path(root).resolve()
    validate_app(app)
    if output == app or app in output.parents:
        raise ValueError('Output must not be inside the input app')
    if output.suffix.lower() != '.ipa':
        raise ValueError('Output must have an .ipa extension')
    expected = {bid: make_entitlements(root / template, bid)
                for bid, template in TEMPLATES.items()}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.trace-package-', dir=output.parent) as temporary:
        stage = Path(temporary)
        payload = stage / 'Payload'
        payload.mkdir()
        staged_app = payload / app.name
        subprocess.run(['ditto', '--rsrc', str(app), str(staged_app)], check=True)
        bundles = validate_app(staged_app)
        executables = {(bundle / read_info(bundle)['CFBundleExecutable']).resolve()
                       for bundle in bundles.values()}
        signed_paths = set()
        # Deepest nested code first. Test magic, not executable bits or suffixes.
        for path in sorted(staged_app.rglob('*'), key=lambda p: (-len(p.parts), str(p))):
            if path.is_symlink() or not is_macho(path):
                continue
            real = path.resolve()
            if real in executables or real in signed_paths:
                continue
            subprocess.run(['codesign', '-f', '-s', '-', str(path)], check=True)
            signed_paths.add(real)
        ordered = sorted(bundles.items(), key=lambda item: (-len(item[1].parts), item[0]))
        for bundle_id, bundle in ordered:
            entitlement_path = stage / (bundle_id + '.entitlements.plist')
            entitlement_path.write_bytes(plistlib.dumps(expected[bundle_id]))
            subprocess.run(['codesign', '-f', '-s', '-', '--generate-entitlement-der',
                            '--entitlements', str(entitlement_path), str(bundle)], check=True)
            readback = subprocess.run(['codesign', '-d', '--entitlements', ':-', str(bundle)],
                                      check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            validate_signed_entitlements(readback.stdout, expected[bundle_id])
        subprocess.run(['codesign', '--verify', '--deep', '--strict', str(staged_app)], check=True)
        archive = stage / 'archive.ipa'
        subprocess.run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent',
                        str(payload), str(archive)], check=True)
        digest = hashlib.sha256()
        with archive.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
        checksum = digest.hexdigest()
        os.replace(archive, output)
        output.with_suffix(output.suffix + '.sha256').write_text(checksum + '  ' + output.name + '\n')
    return checksum


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app', type=Path, required=True, help='Existing iOS .app build product')
    parser.add_argument('--output', type=Path, required=True, help='Destination .ipa')
    parser.add_argument('--root', type=Path, default=Path.cwd(), help='Trace repository (default: cwd)')
    args = parser.parse_args()
    try:
        checksum = package_app(args.app, args.output, args.root)
    except (OSError, ValueError, subprocess.CalledProcessError, plistlib.InvalidFileException) as error:
        parser.exit(1, f'Packaging failed: {error}\n')
    print(f'IPA: {args.output.resolve()}\nSHA256: {checksum}')


if __name__ == '__main__':
    main()
