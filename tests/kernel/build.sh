#!/usr/bin/env bash
set -euo pipefail
src=$(dirname "$(realpath "$0")");out=${1:?output .app};mkdir -p "$out/Contents/MacOS";bin=$(realpath "$out/Contents/MacOS");t=$(mktemp -d);trap 'rm -rf "$t"' EXIT;cd "$t"
cat > sys.tbd <<'YAML'
--- !tapi-tbd-v3
archs: [ x86_64 ]
platform: macosx
install-name: /usr/lib/libSystem.B.dylib
exports:
  - archs: [ x86_64 ]
    symbols: [ _pthread_key_create, _pthread_key_delete, _pthread_setspecific, _pthread_getspecific, _os_unfair_lock_lock, _os_unfair_lock_unlock, _open, _dup, _lseek, _mmap, _madvise, _munmap, _os_log_create, __os_log_impl, _sandbox_init, ___error, _read, _write, _pipe, _close, _getpid, _pthread_create, _pthread_join, _sched_yield, _mach_absolute_time, _kqueue, _kevent, _kevent64, _kevent_qos, ___ulock_wait, ___ulock_wake, dyld_stub_binder ]
...
YAML
"${CC_MAC:-clang}" -target x86_64-apple-macos12 -O1 -nostdinc -ffreestanding -fno-builtin -fno-stack-protector -c "$src/probe.c" -o probe.o
"${LD_MAC:-ld64.lld}" -arch x86_64 -platform_version macos 12.0 12.0 -no_uuid -fixup_chains probe.o sys.tbd -o "$bin/Probe"
python3 - "$bin/../Info.plist" <<'PY'
import plistlib,sys
with open(sys.argv[1],'wb') as f:plistlib.dump(dict(CFBundlePackageType='APPL',CFBundleExecutable='Probe',CFBundleIdentifier='org.yunx.probe',LSMinimumSystemVersion='12.0'),f)
PY
