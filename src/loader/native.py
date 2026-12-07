"""A private native x86-64 worker; no CPU emulation, no external PID access.
Mapped bytes are shared. Only the worker has RX views, and its Linux system
calls are filtered. A fresh worker is started when the virtual map changes.
The supervisor checks all guest pointers used by hosted services.
"""

import time, os, struct, signal, socket, subprocess as sp, stat, sys, atexit, bisect, weakref, fcntl
from pathlib import Path

R, W, X = 1, 2, 4
AX, CX, DX, SI, DI, SP, IP, X0 = 0, 2, 3, 4, 5, 7, 16, 18


class NativeError(ValueError):
    pass


# Linux-only loader protocol: 416 legacy FP/XMM bytes, 8 byte vector
# presence mask, YMMH, K0..7, ZMM0..15 high halves, ZMM16..31.
FP_BYTES = 416 + 8 + 1856
RUN = struct.Struct(f"<18Q{FP_BYTES}s")
WIRE = struct.Struct(f"<3Q18Q{FP_BYTES}s")
M = struct.Struct("<5Q")
live = weakref.WeakSet()


@atexit.register
def cleanup():
    for s in list(live):
        s.close()


class Space:
    def __init__(self):
        self.reg = [0] * 18
        self.reg[17] = 0x202
        self.fx = bytearray(FP_BYTES)
        self.vector_restarts = 0
        self.vector_samples = []
        struct.pack_into("<H", self.fx, 0, 0x37F)
        struct.pack_into("<I", self.fx, 24, 0x1F80)
        self.fd = os.memfd_create("yunx-guest-pages", os.MFD_CLOEXEC)
        self.end = 0
        self.maps = {}
        self.shared = {}  # guest mapping start -> owned sealed memfd
        self.starts = []
        self.p = None
        self.sock = None
        self.trips = 0
        self.restarts = 0
        self.faults = 0
        self.onfault = self.onsyscall = None
        live.add(self)

    def drop(self):
        if self.p:
            self.sock.close()
            try:
                self.p.wait(timeout=0.25)
            except sp.TimeoutExpired:
                self.p.kill()
                self.p.wait()
            self.p = None
            self.sock = None

    def close(self):
        self.drop()
        for fd in self.shared.values():
            os.close(fd)
        self.shared.clear()
        if self.fd >= 0:
            os.close(self.fd)
            self.fd = -1

    def mem_map(self, a, n, pm):
        if not (
            0x10000 <= a < a + n <= 1 << 47
            and (a | n) % 4096 == 0
            and pm in (0, 1, 3, 4, 5)
            and self.end + n <= 768 << 20
            and (not self.shared or sum(v[0] for v in self.maps.values()) + n <= 768 << 20)
        ):
            raise NativeError("Invalid native map")
        i = bisect.bisect_left(self.starts, a)
        if (i < len(self.starts) and self.starts[i] < a + n) or (
            i and self.starts[i - 1] + self.maps[self.starts[i - 1]][0] > a
        ):
            raise NativeError("Native map overlap")
        self.drop()
        off = self.end
        self.end += n
        os.ftruncate(self.fd, self.end)
        self.maps[a] = (n, off, pm)
        self.starts.insert(i, a)

    def mem_map_shared(self, a, n, pm, fd, off=0):
        # Internal primitive: fixed-size sealed memfds only; shared guest
        # mappings are non-executable and never import arbitrary host files.
        if not (0x10000 <= a < a + n <= 1 << 47 and
                n <= 64 << 20 and (a | n | off) % 4096 == 0 and
                pm in (0, 1, 3) and len(self.shared) < 64 and
                sum(v[0] for v in self.maps.values()) + n <= 768 << 20):
            raise NativeError("Invalid shared native map")
        try:
            st = os.fstat(fd)
            seals = fcntl.fcntl(fd, fcntl.F_GET_SEALS)
            mode = fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE
        except OSError as e:
            raise NativeError("Invalid shared backing") from e
        if (not stat.S_ISREG(st.st_mode) or st.st_size > 64 << 20 or
            mode != os.O_RDWR or seals & fcntl.F_SEAL_WRITE or
            off + n > st.st_size or seals & (fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK) != (fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK)):
            raise NativeError("Unsealed or oversized shared backing")
        i = bisect.bisect_left(self.starts, a)
        if (i < len(self.starts) and self.starts[i] < a + n) or (
            i and self.starts[i-1] + self.maps[self.starts[i-1]][0] > a
        ):
            raise NativeError("Native map overlap")
        owned = os.dup(fd)
        try:
            self.drop()
            self.maps[a] = (n, off, pm)
            self.shared[a] = owned
            self.starts.insert(i, a)
        except BaseException:
            os.close(owned)
            raise

    def mem_protect(self, a, n, pm):
        if a not in self.maps or self.maps[a][0] != n or pm not in (0, 1, 3, 4, 5) or (a in self.shared and pm & 4):
            raise NativeError("Unsupported protection change")
        self.drop()
        self.maps[a] = (n, self.maps[a][1], pm)

    def mem_unmap(self, a, n):
        if self.maps[a][0] != n:
            raise NativeError("Unsupported partial unmap")
        self.drop()
        del self.maps[a]
        self.starts.remove(a)
        if a in self.shared:
            os.close(self.shared.pop(a))

    def chunks(self, a, n):
        if not 0 <= n <= 64 << 20:
            raise NativeError("Native transfer limit")
        while n:
            i = bisect.bisect_right(self.starts, a) - 1
            if i < 0:
                raise NativeError(f"Unmapped service address {a:#x}")
            s = self.starts[i]
            size, off, pm = self.maps[s]
            j = a - s
            l = min(n, size - j)
            if l <= 0:
                raise NativeError(f"Unmapped service address {a:#x}")
            yield self.shared.get(s, self.fd), off + j, l
            n -= l
            a += l

    def mem_write(self, a, b):
        i = 0
        v = memoryview(b)
        for fd, off, l in self.chunks(a, len(b)):
            if os.pwrite(fd, v[i : i + l], off) != l:
                raise NativeError("Short native memory write")
            i += l

    def mem_read(self, a, n):
        return b"".join(os.pread(fd, l, off) for fd, off, l in self.chunks(a, n))

    def reg_read(self, i):
        return (
            self.reg[i]
            if i < 18
            else int.from_bytes(
                self.fx[160 + (i - 18) * 16 : 176 + (i - 18) * 16], "little"
            )
        )

    def reg_write(self, i, v):
        if i < 18:
            self.reg[i] = v & 0xFFFFFFFFFFFFFFFF
        elif i < 34:
            self.fx[160 + (i - 18) * 16 : 176 + (i - 18) * 16] = (
                v % 2**128
            ).to_bytes(16, "little")
        else:
            raise NativeError("Unknown register")

    def context_save(self):
        return (self.reg[:], self.fx[:])

    def context_restore(self, ctx):
        self.reg, self.fx = ctx[0][:], ctx[1][:]

    def spawn(self):
        fd = os.memfd_create("yunx-guest-layout", os.MFD_CLOEXEC)
        s, t = socket.socketpair(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        s.settimeout(3)
        try:
            extra = [self.shared[a] for a in self.starts if a in self.shared]
            indices = {f: i + 1 for i, f in enumerate(extra)}
            data = b"".join(
                M.pack(a, n, o, p, indices.get(self.shared.get(a), 0))
                for a in self.starts for n, o, p in (self.maps[a],)
            )
            assert os.write(fd, data) == len(data)
            exe = Path(os.environ["YUNX_BINDIR"]) / "yunx-loader"
            self.p = sp.Popen(
                [str(exe), "--cpu", str(t.fileno()), str(self.fd), str(fd), *map(str, extra)],
                pass_fds=(t.fileno(), fd, self.fd, *extra),
                stdin=sp.DEVNULL,
                stdout=sp.DEVNULL,
                stderr=sp.PIPE,
                env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
            )
            self.sock = s
            self.restarts += 1
        finally:
            os.close(fd)
            t.close()
        try:
            h = s.recv(WIRE.size + 1)
        except (OSError, TimeoutError):
            h = b""
        if len(h) != WIRE.size or WIRE.unpack(h)[0]:
            # Preserve the worker's exit status before drop() closes the
            # control socket and reaps it. A bad or absent startup frame is
            # still a hard failure, not a reason to trust a replacement.
            try:
                code = self.p.wait(timeout=0.25)
            except sp.TimeoutExpired:
                code = None
            process = self.p
            self.drop()
            detail = process.stderr.read(1024).decode("ascii", errors="replace").strip()
            process.stderr.close()
            raise NativeError(
                "Native worker did not initialize (check seccomp and guest map; "
                + ("still running" if code is None else f"exit {code}") + ")"
                + (": " + detail if detail else "")
            )
        # The worker closes stderr before its initial frame and cannot write to
        # it once sandboxed. Do not retain a pipe for the lifetime of the guest.
        self.p.stderr.close()

    def step(self):
        ordinary = guarded = 0
        start = time.monotonic()
        while ordinary < 1024:
            ordinary += 1
            if not self.p:
                self.spawn()
                live = struct.unpack_from("<Q", self.fx, 416)[0]
                if live:
                    self.vector_restarts += 1
                    if len(self.vector_samples) < 16:
                        self.vector_samples.append(
                            {"pc": hex(self.reg[IP]), "live": hex(live)}
                        )
            try:
                self.sock.sendall(RUN.pack(*self.reg, bytes(self.fx)))
                b = self.sock.recv(WIRE.size + 1)
            except TimeoutError:
                self.drop()
                raise NativeError("Native instruction slice exceeded wall budget")
            if len(b) != WIRE.size:
                raise NativeError("Native worker exited without a return frame")
            sig, at, err, *vals = WIRE.unpack(b)
            self.reg = vals[:-1]
            self.fx = bytearray(vals[-1])
            self.trips += 1
            if sig == signal.SIGTRAP:
                self.reg[IP] -= 1
                before = getattr(self, "before_indirect", None)
                if before and before(self.reg[IP]):
                    ordinary -= 1
                    guarded += 1
                    if guarded > 32768 or (
                        guarded % 128 == 0 and time.monotonic() - start > 3
                    ):
                        raise NativeError("Guest indirect-call slice budget")
                    continue
                return self.reg[IP]
            if sig in (signal.SIGBUS, signal.SIGSEGV):
                kind = X if err & 16 else W if err & 2 else R
                self.faults += 1
                handled = False
                try:
                    handled = bool(
                        self.onfault and self.onfault(None, kind, at, 1, 0, None)
                    )
                finally:
                    if (
                        not handled
                        and kind == W
                        and (log := getattr(self, "blocked_write", None))
                    ):
                        log(at)
                if handled:
                    continue
                raise NativeError(
                    f'Native guest {"execute" if kind==X else "write" if kind==W else "read"} fault at {at:#x}'
                )
            if sig == signal.SIGSYS:
                pc = self.reg[IP]
                i = bisect.bisect_right(self.starts, pc - 2) - 1
                if (
                    self.onsyscall
                    and err >> 24 in (1, 2)
                    and i >= 0
                    and self.maps[self.starts[i]][2] & X
                    and pc <= self.starts[i] + self.maps[self.starts[i]][0]
                    and self.mem_read(pc - 2, 2) == b"\x0f\x05"
                ):
                    self.onsyscall(err)
                    continue
                raise NativeError(
                    f"Untranslated system call {err:#x} blocked in native worker"
                )
            if callback := getattr(self, "onsignal", None):
                callback(sig, at)
            raise NativeError(f"Native guest signal {sig} at {at:#x}")
        raise NativeError("Native demand-fault budget")
