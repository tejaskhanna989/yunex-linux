"""Copy/ownership of pointer-sized Intel Darwin global block literals. Global
blocks have static lifetime; a stack block is NOT a safe identity copy."""

import struct
from collections import Counter
from macho import SYS, need
from cpu import SP
from fault_trace import peek


class GlobalBlocks:
    def __init__(self, o):
        self.o = o
        self.c = o.c
        self.slots = {}
        self.stats = Counter()
        self.samples = []
        # The data import is the block's isa, not a pointer-to-pointer.
        o.define("NSGlobalBlock", "NSObject", 32)
        self.md = o.names["NSGlobalBlock"]
        for lib in (SYS, "/usr/lib/system/libsystem_blocks.dylib"):
            o.g.abi.globals[lib, "__NSConcreteGlobalBlock"] = self.md

    def slot(self, m, a):
        need(len(self.slots) < 65536, "Global block literal slot budget")
        self.slots[a] = m

    def valid(self, p):
        m = self.slots.get(p)
        if not m:
            return False
        within = lambda a, n: any(
            seg in ("__DATA", "__DATA_CONST", "__TEXT")
            and sec in ("__const", "__data", "__const_coal")
            and b <= a <= a + n <= b + s
            for (seg, sec), (b, s, _) in m.sections.items()
        )
        if p & 7 or not within(p, 32):
            return False
        isa, flags, res, imp, desc = struct.unpack("<QIIQQ", self.c.rd(p, 32))
        if (
            isa != self.md
            or flags & 0x10000000 == 0
            or flags & ~0xF0000000
            or res
            or not m.in_text(imp)
            or desc & 7
            or not within(desc, 16)
        ):
            return False
        return struct.unpack("<QQ", self.c.rd(desc, 16)) == (0, 32)

    def recognize(self, p):
        if p not in self.slots:
            return False
        need(self.valid(p), "Invalid image global block header, descriptor or invoke")
        return True

    def copy(self, p, *_):
        need(self.recognize(p), "Cannot copy unverified block storage")
        self.stats["global block copy"] += 1
        if len(self.samples) < 16:
            m = self.slots[p]
            r = int.from_bytes(peek(self.c, self.c.r(SP), 8), "little")
            self.samples.append(
                dict(
                    receiver=hex(p),
                    source_module=m.path,
                    offset=hex(p - m.text),
                    flags=hex(self.c.i32(p + 8)),
                    descriptor=hex(self.c.q(p + 24)),
                    invoke=hex(self.c.q(p + 16)),
                    result=hex(p),
                    return_site=self.o.g.trace.locate(r),
                )
            )
        return p
