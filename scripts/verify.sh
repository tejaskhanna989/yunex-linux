#!/usr/bin/env bash
# Full ordered validation, in a fresh Xvfb/Openbox session. Run as your normal Arch user.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd);cd "$root"
if (( EUID == 0 ));then echo 'Run as an unprivileged user' >&2;exit 1;fi
umask 077;dest=${YUNX_EVIDENCE_DIR:-$PWD/proofs/$(date +%Y%m%d-%H%M%S)};mkdir -p "$(dirname "$dest")";mkdir "$dest";dest=$(cd "$dest" && pwd)
# Keep HFS scratch and extracted app files on disk, not inside a small tmpfs.
export YUNX_OUT="$dest" YUNX_WORK=$(mktemp -d "$root/.yunx-test-XXXXXX") YUNX_SURFACE="$root/tests/fixtures/Surface.app";trap 'rm -rf -- "$YUNX_WORK"' EXIT
if [[ $# != 0 && $# != 1 && $# != 3 && $# != 5 && $# != 7 ]];then echo 'usage: scripts/verify.sh [Firefox-161.0.dmg [Bean.app Hex-Fiend.dmg [Sloth.app Clipy.dmg [HandBrake.dmg Drawpile.dmg]]]]' >&2;exit 64;fi
if (( $# ));then YUNX_FIREFOX=$(realpath "$1");export YUNX_FIREFOX;fi
if [[ $# -ge 3 ]];then YUNX_UTILITY_A=$(realpath "$2");YUNX_UTILITY_B=$(realpath "$3");export YUNX_UTILITY_A YUNX_UTILITY_B YUNX_EXTRA_GUI=1 YUNX_BLOCKER_GATE=1;fi
if [[ $# -ge 5 ]];then YUNX_UTILITY_C=$(realpath "$4");YUNX_UTILITY_D=$(realpath "$5");export YUNX_UTILITY_C YUNX_UTILITY_D;fi
if [[ $# == 7 ]];then YUNX_UTILITY_E=$(realpath "$6");YUNX_UTILITY_F=$(realpath "$7");export YUNX_UTILITY_E YUNX_UTILITY_F;fi
export YUNX_CTEST_PROOFS="$dest"
(
  uname -srmo;id;cmake --version|head -1
  cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
  cmake --build build --parallel 1
  ctest --test-dir build --verbose --output-on-failure
  cmake --install build --prefix "$YUNX_WORK/install"
  export YUNX_BIN="$YUNX_WORK/install/bin"
  rc=0;bash tests/x11-session.sh || rc=$?
  for f in missing_symbols.log runtime.log write_faults.jsonl;do [[ ! -f "$YUNX_WORK/run/yunx/$f" ]] || cp "$YUNX_WORK/run/yunx/$f" "$dest/";done;exit "$rc"
) 2>&1 | tee "$dest/verification.log"
