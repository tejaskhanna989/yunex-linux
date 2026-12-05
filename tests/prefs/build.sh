#!/usr/bin/env bash
set -euo pipefail
src=$(dirname "$(realpath "$0")");out=${1:?output .app};mkdir -p "$out/Contents/MacOS";bin=$(realpath "$out/Contents/MacOS");t=$(mktemp -d);trap 'rm -rf "$t"' EXIT;cd "$t"
python3 - <<'PY'
from pathlib import Path
for f,n,s in [('cf','/System/Library/Frameworks/CoreFoundation.framework/Versions/A/CoreFoundation','_CFStringCreateWithCString _CFStringGetCString _CFRelease _CFPreferencesCopyAppValue _CFPreferencesSetAppValue _CFPreferencesAppSynchronize _kCFPreferencesCurrentApplication'),('system','/usr/lib/libSystem.B.dylib','dyld_stub_binder _notify_post _write')]:Path(f+'.tbd').write_text(f'--- !tapi-tbd-v3\narchs: [ x86_64 ]\nplatform: macosx\ninstall-name: {n}\nexports:\n  - archs: [ x86_64 ]\n    symbols: [ '+', '.join(s.split())+' ]\n...\n')
PY
"${CC_MAC:-clang}" -target x86_64-apple-macos12 -ffreestanding -nostdinc -O1 -fno-stack-protector -c "$src/main.c" -o t.o
"${LD_MAC:-ld64.lld}" -arch x86_64 -platform_version macos 12.0 12.0 -no_uuid -fixup_chains t.o cf.tbd system.tbd -o "$bin/Prefs"
python3 - "$bin/../Info.plist" <<'PY'
import plistlib,sys
with open(sys.argv[1],'wb') as f:plistlib.dump(dict(CFBundleExecutable='Prefs',CFBundleIdentifier='org.yunx.prefs'),f)
PY
