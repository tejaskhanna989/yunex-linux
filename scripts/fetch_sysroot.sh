#!/usr/bin/env bash
# User-space utility; never boots macOS or runs an Apple installer or scripts.
set -euo pipefail
exec /usr/bin/python3 -IB "$(dirname "$(realpath "$0")")/sysroot.py" "$@"
