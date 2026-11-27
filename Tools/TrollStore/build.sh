#!/bin/bash
# Build an unsigned arm64 device app, then ad-hoc sign for TrollStore.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$ROOT"
mkdir -p dist
exec > >(tee -a "$ROOT/dist/build-driver.log") 2>&1
for tool in xcodebuild cargo rustup cmake python3; do
  command -v "$tool" >/dev/null || { printf 'Missing prerequisite: %s\n' "$tool"; exit 1; }
done
xcodebuild -version
python3 - <<'PY'
import re, subprocess
version = re.search(r'Xcode (\d+)\.(\d+)', subprocess.check_output(['xcodebuild', '-version'], text=True))
if not version or tuple(map(int, version.groups())) < (26, 2):
    raise SystemExit('Xcode >= 26.2 is required')
PY
# Recursive submodules must be initialized by checkout before entering this script.
test -f ThirdParty/quiche/Cargo.toml
test -f ThirdParty/hev-socks5-tunnel/src/core/include/hev-socks5.h || test -d ThirdParty/hev-socks5-tunnel/src/core/include
python3 -m unittest discover -s Tools/TrollStore -p 'test_*.py' -v
# Keep upstream's full device + simulator XCFramework generation path: Package.swift
# expects either the XCFramework or BOTH static archive variants during resolution.
if [[ ! -d build/quiche/quiche.xcframework ]]; then
  bash Tools/QUIC/build_quiche_apple.sh
fi
bash Tools/QUIC/verify_quiche_symbols.sh build/quiche/quiche.xcframework
set +e
xcodebuild -project Trace.xcodeproj -scheme Trace -configuration Release \
  -sdk iphoneos -destination 'generic/platform=iOS' \
  -derivedDataPath "$ROOT/DerivedData-TrollStore" \
  -resultBundlePath "$ROOT/dist/Build-${GITHUB_RUN_ID:-local}-${GITHUB_RUN_ATTEMPT:-1}.xcresult" \
  ARCHS=arm64 ONLY_ACTIVE_ARCH=NO \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY='' \
  DEVELOPMENT_TEAM='' ENABLE_USER_SCRIPT_SANDBOXING=NO \
  build 2>&1 | tee "$ROOT/dist/xcodebuild.log"
status=${PIPESTATUS[0]}
set -e
[[ "$status" -eq 0 ]] || exit "$status"
python3 Tools/TrollStore/package_ipa.py \
  --root "$ROOT" \
  --app "$ROOT/DerivedData-TrollStore/Build/Products/Release-iphoneos/Trace.app" \
  --output "$ROOT/dist/Trace-TrollStore.ipa"
git rev-parse HEAD > dist/source-commit.txt
xcodebuild -version > dist/xcode-version.txt
