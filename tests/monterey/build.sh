#!/usr/bin/env bash
# Uses open-source LLVM's cross-target backend and hand-declared system ABI. No SDK.
set -euo pipefail
out=${1:?output .app};c=${CC_MAC:-clang};ld=${LD_MAC:-ld64.lld};here=$(dirname "$(realpath "$0")");mkdir -p "$out/Contents/MacOS";bin=$(realpath "$out/Contents/MacOS");work=$(mktemp -d);trap 'rm -rf "$work"' EXIT;cd "$work"
for f in value front main;do "$c" -target x86_64-apple-macos12 -O1 -fno-stack-protector -fPIC -nostdinc -c "$here/$f.c" -o "$f.o";done
cat > System.tbd <<'YAML'
--- !tapi-tbd-v3
archs: [ x86_64 ]
platform: macosx
install-name: /usr/lib/libSystem.B.dylib
exports:
  - archs: [ x86_64 ]
    symbols: [ _write, dyld_stub_binder ]
...
YAML
common=(-arch x86_64 -platform_version macos 12.0 12.0 -fixup_chains -no_uuid)
"$ld" "${common[@]}" -dylib -install_name '@rpath/libValue.dylib' value.o -o "$bin/libValue.dylib"
"$ld" "${common[@]}" -dylib -install_name '@rpath/libFront.dylib' -reexport_library "$bin/libValue.dylib" front.o -o "$bin/libFront.dylib"
"$ld" "${common[@]}" -rpath @executable_path -L"$bin" main.o "$bin/libFront.dylib" System.tbd -o "$bin/Compute"
python3 - "$bin/../Info.plist" <<'PY'
import sys,plistlib
with open(sys.argv[1],'wb') as f:plistlib.dump(dict(CFBundleExecutable='Compute',CFBundlePackageType='APPL',CFBundleIdentifier='org.yunx.test.chains',LSMinimumSystemVersion='12.0',NSHighResolutionCapable=False),f,fmt=plistlib.FMT_BINARY)
PY
