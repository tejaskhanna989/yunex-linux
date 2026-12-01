"""First-use imports: addresses are stable at bind time, but no pages are
installed merely because a symbol appears in an image. Never load a Linux
library for a guest install name. No writable executable pages.
"""

import fcntl, json, os, stat
from pathlib import Path
from macho import need

BASE, STRIDE, MAX = 0x38000000000, 65536, 4096


def record(lib, sym):
    # Canonical JSON lines: an install name/symbol containing a tab, newline,
    # or non-ASCII bytes cannot inject an extra record. One record per session
    # directory, including concurrent independent supervisors and helpers.
    line = (
        json.dumps([lib, sym], ensure_ascii=True, separators=(",", ":")) + "\n"
    ).encode()
    directory = Path(os.environ["XDG_RUNTIME_DIR"]) / "yunx"
    fd = os.open(
        directory / "missing_symbols.log",
        os.O_APPEND
        | os.O_CREAT
        | os.O_RDWR
        | os.O_NONBLOCK
        | os.O_CLOEXEC
        | os.O_NOFOLLOW,
        0o600,
    )
    try:
        st = os.fstat(fd)
        need(
            stat.S_ISREG(st.st_mode)
            and st.st_uid == os.getuid()
            and not st.st_mode & 0o077
            and st.st_nlink == 1,
            "Unsafe missing-import log",
        )
        fcntl.flock(fd, fcntl.LOCK_EX)
        size = os.fstat(fd).st_size
        if size + len(line) > 16 << 20:
            return False
        if line[:-1] not in os.pread(fd, size, 0).splitlines():
            need(os.write(fd, line) == len(line), "Short missing-import record")
        return True
    finally:
        os.close(fd)


def permits_scalar(lib, sym):
    return not (
        (
            lib.endswith("/libswiftCore.dylib")
            and sym in ("_swift_getObjCClassMetadata", "_swift_getInitializedObjCClass")
        )
        or "Security.framework/" in lib
        or "LocalAuthentication.framework/" in lib
        or lib.endswith("libsystem_sandbox.dylib")
        or sym.startswith(
            (
                "_Sec",
                "_Authorization",
                "_sandbox_",
                "_xpc_",
                "___cxa_throw",
                "___cxa_rethrow",
                "__Unwind_",
                "___stack_chk_fail",
                "_abort",
                "_longjmp",
                "_execve",
                "_execv",
                "_execl",
                "_posix_spawn",
                "_vfork",
                "_fork",
            )
        )
    )


class Deferred:
    def __init__(self):
        self.by_name, self.by_addr, self.used = {}, {}, {}
        self.log_full = False

    def address(self, lib, sym):
        pair = lib, sym
        if pair not in self.by_name:
            need(len(self.by_name) < MAX, "Too many external imports")
            addr = BASE + len(self.by_name) * STRIDE
            self.by_name[pair] = addr
            self.by_addr[addr] = pair
        return self.by_name[pair]

    def fault(self, c, access, addr, abi=None):
        base = addr & -STRIDE
        pair = self.by_addr.get(base)
        if not pair:
            return False
        lib, sym = pair
        if base not in self.used:
            self.log_full |= not record(*pair)
            self.used[base] = {
                "library": lib,
                "symbol": sym,
                "first_access": {1: "read", 2: "write", 4: "call"}.get(access, "other"),
                "pc": hex(c.r(16)),
            }
        # A datum is not a function: only materialize a small read-only zero
        # cell, never execute its contents or guess the size of a writable global.
        if base in c.u.maps:
            return False
        if access == 1 and addr - base < 4096:
            c.map(base, 4096, 1)
            self.used[base]["result"] = "read-only zero storage"
            return True
        if access != 4 or addr != base:
            return False
        # No C prototypes in either dyld format. The public fallback convention
        # is scalar integer/pointer zero only; never touch RSI/RDI, errno,
        # flags, FP state, output pointers or a guessed hidden sret buffer.
        # Never infer successful authorization, non-returning control flow or
        # C++ unwinding from an unspecified scalar result.
        if not permits_scalar(lib, sym):
            self.used[base]["result"] = "no untyped fallback for this contract"
            return False
        c.map(base, 4096, 5)
        if abi is None:
            c.u.mem_write(base, b"\xb8\0\0\0\0\xc3" + b"\xcc" * 4090)
        else:
            # Same scalar-zero ABI, but observe every use, not just the first
            # page fault: a repeated missing query can precede a failed store.
            name = "deferred " + lib + "!" + sym
            c.calls[base] = name
            abi.binds[name] = lambda *_: 0
            c.u.mem_write(base, b"\xcc" * 4096)
        self.used[base]["result"] = "RAX=0"
        return True
