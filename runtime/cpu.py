from image import demand, Unsupported, u32, u64
import math, struct, time
from native import Space, NativeError, AX, DI, SI, DX, CX, SP, IP, X0

R8, R9 = 8, 9

HEAP = 0x400000000
HS = 96 << 20
GATE = 0x500000000
GS = 65536
STACK = 0x600000000
SS = 1 << 20
TOP = STACK + SS - 256
ARGS = (DI, SI, DX, CX, R8, R9)
MASK = (1 << 64) - 1


class GuestLongJump(Exception):
    """Unwind hosted callbacks to the loop containing the saved guest frame."""
    def __init__(self, frame, context, value):
        self.frame, self.context, self.value = frame, context, value


class CPU:
    def __init__(self, im):
        self.im = im
        self.u = Space()
        u = self.u
        self.r = u.reg_read
        self.w = u.reg_write
        self.regions = []
        self.hp = HEAP
        self.alloc_starts = []
        self.alloc_sizes = {}
        self.calls = {}
        self.gates = {}
        self.counts = {}
        self.blocks = 0
        self.reason = None
        self.loop_frames = []
        for a, v, o, s, p, n in im.seg:
            if n == "__PAGEZERO":
                continue
            self.map(a, (v + 4095) & ~4095, p)
            u.mem_write(a, im.b[o : o + s])
        self.map(HEAP, HS, 3)
        self.map(STACK, SS, 3)
        self.map(GATE, GS, 5)
        u.mem_write(GATE, b"\xcc" * GS)
        self.ret = self.gate("<return>")
        from commpage import attach

        self.commpage = attach(self)

    def native_step(self):
        pc = self.u.step()
        self.blocks += 1  # count native dispatch returns, NOT basic blocks
        return self.calls.get(pc, "<unknown guest breakpoint>")

    def map(self, a, n, p):
        self.u.mem_map(a, n, p)
        self.regions.append((a, a + n, p))

    def check(self, a, n, p):
        demand(
            0 <= n <= 16 << 20
            and any(s <= a and a + n <= e and pm & p == p for s, e, pm in self.regions),
            "Invalid guest memory access",
        )

    def rd(self, a, n):
        self.check(a, n, 1)
        return bytes(self.u.mem_read(a, n))

    def wr(self, a, b):
        self.check(a, len(b), 2)
        self.u.mem_write(a, b)

    def q(self, a):
        return u64(self.rd(a, 8))

    def pq(self, a, n):
        self.wr(a, struct.pack("<Q", n & MASK))

    def i32(self, a):
        return u32(self.rd(a, 4))

    def string(self, a, cap=4096):
        for s, e, p in self.regions:
            if s <= a < e and p & 1:
                b = bytes(self.u.mem_read(a, min(cap, e - a)))
                i = b.find(0)
                demand(i >= 0, "Guest string too long")
                return b[:i].decode("utf8", "strict")
        raise Unsupported("Invalid string address")

    def alloc(self, n, limit=16 << 20):
        size = n
        n = max(16, (n + 15) & ~15)
        p = self.hp
        demand(
            n <= limit and p + n <= HEAP + HS,
            "Guest object arena exhausted; reopen the app",
        )
        self.hp += n
        self.alloc_starts.append(p)
        self.alloc_sizes[p] = size
        return p

    def txt(self, s):
        b = s.encode() + b"\0"
        p = self.alloc(len(b))
        self.wr(p, b)
        return p

    def gate(self, n):
        if n not in self.gates:
            p = GATE + len(self.gates) * 16
            demand(p < GATE + GS, "Too many imported APIs")
            self.calls[p] = n
            self.gates[n] = p
        return self.gates[n]

    def fp(self, i=0):
        return struct.unpack("<d", (self.r(X0 + i) & MASK).to_bytes(8, "little"))[0]

    def fpret(self, x):
        self.w(X0, int.from_bytes(struct.pack("<d", x), "little"))

    def x87zero(self):
        # FXSAVE stores logical ST(i) slots but a physical abridged tag byte.
        # Push an extended-precision +0, preserving the previous live stack.
        fx = self.u.fx
        sw = struct.unpack_from("<H", fx, 2)[0]
        top = ((sw >> 11) - 1) & 7
        fx[48:160] = fx[32:144]
        fx[32:48] = bytes(16)
        fx[4] |= 1 << top
        struct.pack_into("<H", fx, 2, (sw & ~0x3A00) | (top << 11))

    def msgzero(self):
        self.w(DX, 0)
        self.w(X0, 0)
        self.w(X0 + 1, 0)
        return 0

    def arg(self, i):
        return self.r(ARGS[i]) if i < 6 else self.q(self.r(SP) + 8 + 8 * (i - 6))

    def popret(self):
        p = self.r(SP)
        a = self.q(p)
        self.w(SP, p + 8)
        self.w(IP, a)

    def loop(self, a, handler):
        frame = object()
        self.loop_frames.append(frame)
        try:
            while True:
                try:
                    return self._loop(a, handler)
                except GuestLongJump as jump:
                    if jump.frame is not frame:
                        raise
                    self.u.context_restore(jump.context)
                    self.w(AX, jump.value)
                    a = self.r(IP)
        finally:
            self.loop_frames.pop()

    def _loop(self, a, handler):
        deadline = time.monotonic() + 3
        old = self.blocks
        self.w(IP, a)
        for _ in range(4096):
            demand(
                time.monotonic() < deadline and self.blocks - old < 100000,
                "App exhausted the per-event execution budget",
            )
            self.reason = None
            try:
                self.reason = self.native_step()
            except NativeError as e:
                raise Unsupported(f"Guest stopped at {self.r(IP):#x}: {e}") from e
            n = self.reason
            demand(n is not None, "App instruction budget exceeded")
            if n == "<return>":
                return self.r(AX)
            demand(not n.startswith("<"), "Not permitted in this profile: " + n)
            self.counts[n] = self.counts.get(n, 0) + 1
            result = handler(n)
            if result == "suspend":
                return result
            if result != "jump":
                self.popret()
        raise Unsupported("Framework call budget exceeded")

    def enter(self, handler, name):
        arg = self.txt(name)
        p = TOP - 128
        self.wr(p, struct.pack("<6Q", 1, arg, 0, 0, 0, 0))
        if self.im.main:
            self.w(DI, 1)
            self.w(SI, p + 8)
            self.w(DX, p + 24)
            self.w(CX, p + 32)
            p -= 8
            self.pq(p, self.ret)
        self.w(SP, p)
        return self.loop(self.im.entry, handler)

    def invoke(self, pc, args, handler):
        for i, r in enumerate(ARGS):
            self.w(r, args[i] if i < len(args) else 0)
        p = TOP - 0x10008
        self.pq(p, self.ret)
        self.w(SP, p)
        return self.loop(pc, handler)
