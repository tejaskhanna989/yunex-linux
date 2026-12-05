"""Address points and checked value witnesses, not an unrestricted Swift runtime.
Only recognized Intel layouts can ever allocate or copy a value. Unknown or
context-dependent manglings return nil. Guest-written witness arguments are
validated against the metadata identity and current memory permissions.
"""

import re, struct
from libs import system, C
from macho import need, Unsupported


class Values:
    def __init__(self, o):
        self.o = o
        self.c = o.c
        self.types = {}
        self.wrappers = {}
        self.unwrap = {}
        self.stats = {}
        self.rejected = []

    def lookup(self, name, n, context, args, *_):
        c = self.c
        if not 0 < n <= 512 or not any(
            pm & 1 and a <= name and name + n <= e for a, e, pm in c.regions
        ):
            return 0
        b = c.rd(name, n)
        lay = (C.c_uint32 * 2)()
        if not system.yx_swift_layout(b, n, lay):
            if b.startswith(b"\x02") and (
                storage := self.o.swift.storage.lookup(name, b)
                or self.o.swift.sets.lookup(name, b)
            ):
                return storage
            m = re.fullmatch(rb"So([0-9]{1,3})([A-Za-z_][A-Za-z_0-9]*)C", b)
            if m and int(m[1]) == len(m[2]):
                p = self.o.names.get(m[2].decode(), 0)
                r = self.o.classes.get(p)
                if r and r.realized:
                    return self.o.swift.metadata(p)
            if opaque := self.o.swift.opaque.generic(name, b, context, args):
                return opaque
            if len(self.rejected) < 16:
                self.rejected.append(b[:64].hex())
            return 0
        if b not in self.types:
            self.types[b] = self.build(b, *lay)
        self.hit(b.decode() + ":lookup")
        return self.types[b]

    def foreign(self, r):
        if r.addr not in self.wrappers:
            need(len(self.wrappers) < 1024, "Swift class wrapper budget")
            p = self.build(("objc:" + r.name).encode(), 8, 3)
            self.c.pq(p, 0x305)
            self.c.pq(p + 8, r.addr)
            self.wrappers[r.addr] = p
            self.unwrap[p] = r.addr
        return self.wrappers[r.addr]

    def hit(self, n):
        self.stats[n] = self.stats.get(n, 0) + 1

    def build(self, b, size, kind):
        c = self.c
        key = b.decode()
        k = self.o.g.abi
        table = c.alloc(120)
        md = c.alloc(40) + 8
        c.pq(md - 8, table)
        # A nominal type context with a relative UTF-8 name. No metadata
        # accessor, field reflection, or generic instantiation is advertised.
        desc = c.alloc(32)
        txt = c.txt(key)
        c.wr(
            desc,
            struct.pack(
                "<III", 17 if kind == 1 else 18, 0, (txt - desc - 8) & 0xFFFFFFFF
            ),
        )
        c.pq(md, 0x200 if kind == 1 else 0x202)
        c.pq(md + 8, desc)
        labels = (
            "bufferCopy",
            "destroy",
            "initCopy",
            "assignCopy",
            "initTake",
            "assignTake",
            "getTag",
            "storeTag",
        )
        gates = (C.c_uint64 * 8)()
        for ix, op in enumerate(labels):
            gate = "swift witness " + key + ":" + op

            def witness(dst, src, meta, *args, op=op):
                self.hit(key + ":" + op)
                if op == "destroy":
                    need(src == md, "Wrong destroy type")
                    a = c.rd(dst, size)
                    need(
                        system.yx_swift_copyable(kind, a, len(a)),
                        "Destroy of nonempty existential unsupported",
                    )
                    if kind == 3:
                        self.o.o__objc_release(int.from_bytes(a, "little"))
                    return 0
                if op not in ("initCopy", "assignCopy", "initTake", "assignTake"):
                    raise Unsupported("Unsupported Swift witness " + key + ":" + op)
                need(meta == md, "Wrong value witness type")
                a = c.rd(src, size)
                if kind == 2:
                    need(
                        system.yx_swift_copyable(kind, a, len(a)),
                        "Nonempty Any payload requires its own value witnesses",
                    )
                    if op.startswith("assign"):
                        need(
                            not any(c.rd(dst + 24, 8)),
                            "Cannot destroy nonempty Any destination",
                        )
                if kind == 3:
                    c.check(dst, 8, 2)
                    if op.endswith("Copy"):
                        self.o.o__objc_retain(int.from_bytes(a, "little"))
                    if op.startswith("assign"):
                        self.o.o__objc_release(c.q(dst))
                c.wr(dst, a)
                return dst

            k.binds[gate] = witness
            gates[ix] = c.gate(gate)
        raw = C.create_string_buffer(88)
        need(system.yx_swift_table(size, kind, gates, raw), "Invalid value layout")
        c.wr(table, raw.raw)
        return md
