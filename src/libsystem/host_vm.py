"""Host VMA leases for accounting ONLY. Never expose a host address to the
Intel task. No guest-selected addr/fd, executable protection, MAP_FIXED,
MAP_POPULATE or backing store. Linux decides RLIMIT_AS and commit charges.
"""

import ctypes as C
import errno, mmap, resource
from pathlib import Path

lib = C.CDLL(None, use_errno=True)
lib.mmap.argtypes = [C.c_void_p, C.c_size_t, C.c_int, C.c_int, C.c_int, C.c_long]
lib.mmap.restype = C.c_void_p
lib.munmap.argtypes = [C.c_void_p, C.c_size_t]
lib.mprotect.argtypes = [C.c_void_p, C.c_size_t, C.c_int]
FAILED = C.c_void_p(-1).value


class VMError(OSError):
    pass


def check(ok, err, why):
    if not ok:
        raise VMError(err, why)


def reserve(n, prot, noreserve):
    check(
        n > 0 and not n % 4096 and prot in (0, 1, 3),
        errno.EINVAL,
        "Invalid reservation",
    )
    flags = (
        mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS | (0x4000 if noreserve else 0)
    )  # Linux MAP_NORESERVE
    h = lib.mmap(None, n, prot, flags, -1, 0)
    if h == FAILED:
        raise VMError(C.get_errno(), "host mmap refused")
    return h


def protect(h, n, p):
    assert p in (0, 1, 3)
    if lib.mprotect(h, n, p):
        raise VMError(C.get_errno(), "host mprotect refused")


def release(h, n):
    if lib.munmap(h, n):
        raise VMError(C.get_errno(), "host munmap refused")


def policy():
    try:
        overcommit = int(Path("/proc/sys/vm/overcommit_memory").read_text())
    except (ValueError, OSError):
        overcommit = None
    return dict(
        rlimit_as_soft=resource.getrlimit(resource.RLIMIT_AS)[0],
        overcommit_memory=overcommit,
    )


def size_kib():
    try:
        with open("/proc/self/statm") as f:
            v, r, *_ = map(int, f.read().split())
        return v * 4, r * 4  # YunX requires 4096-byte pages on Intel Linux
    except (ValueError, OSError):
        return None
