"""Intel fallback VWTs. A heap-class *value* is a reference, not a copy of
its instance. A private zero-storage placeholder has no user payload. An
unresolved protocol identity is not a license to copy an existential box.
"""

import bisect, struct
from cpu import HEAP, HS
from macho import need

OPS = (
    "bufferCopy",
    "destroy",
    "initCopy",
    "assignCopy",
    "initTake",
    "assignTake",
    "getTag",
    "storeTag",
)


class Witnesses:
    def __init__(self, heap):
        self.h = heap
        self.c = heap.c
        self.o = heap.o
        self.k = self.o.g.abi
        self.kinds = {}
        self.tables = {}

    def attach(self, md, kind):
        self.kinds[md] = kind
        if kind not in self.tables:
            gates = []
            for op in OPS:
                n = "fallback Swift " + kind + ":" + op
                self.k.binds[n] = lambda *v, op=op, kind=kind: self.act(kind, op, *v)
                gates.append(self.c.gate(n))
            isref = kind in ("reference", "set-storage")
            width = {
                "reference": 8,
                "set-storage": 8,
                "empty-existential": 32,
                "empty-class-existential": 8,
                "empty-token": 0,
            }[kind]
            flags = (
                0x10007
                if isref
                else 0x400000 | (0x30007 if width > 24 else 0x10007 if width else 0)
            )
            table = self.c.alloc(88)
            self.tables[kind] = table
            self.c.wr(
                table,
                struct.pack(
                    "<10QII", *gates, width, max(1, width), flags, 1 if isref else 0
                ),
            )
        self.c.pq(md - 8, self.tables[kind])

    def span(self, p, n, pm):
        c = self.c
        need(p and not (n >= 8 and p & 7), "Invalid fallback witness value address")
        if HEAP <= p < HEAP + HS:
            i = bisect.bisect_right(c.alloc_starts, p) - 1
            need(i >= 0, "Missing witness allocation")
            base = c.alloc_starts[i]
            size = c.alloc_sizes[base]
            need(size and p + n <= base + size, "Witness crosses allocation extent")
            if base in self.o.obj:
                need(p >= base + 16, "Witness overlaps an object header")
        c.check(p, max(1, n), pm)

    def ref(self, md, v):
        if not v:
            return 0
        d = self.o.obj.get(v, {})
        if self.kinds[md] == "set-storage":
            self.h.s.sets.verify(v, self.h.s.sets.value_keys.get(md))
        else:
            need(
                d.get("class") == md
                and "swift_opaque_size" in d
                and not d.get("deallocating"),
                "Foreign or expired fallback heap reference",
            )
        return v

    def act(self, kind, op, d, s, t, f, *_):
        md = s if op == "destroy" else f if op == "storeTag" else t
        need(self.kinds.get(md) == kind, "Wrong fallback value metadata")
        if kind in ("empty-existential", "empty-class-existential"):
            # This *synthetic* metadata describes zero modeled protocols and
            # zero witness tables. The boxed layout has three buffer words and
            # a dynamic type; the class-bound layout has one reference. Only
            # carry the all-zero empty value. Never run an unknown destructor,
            # drop an owning pointer or memcpy an indirect value buffer.
            w = 32 if kind == "empty-existential" else 8
            need(
                op not in ("getTag", "storeTag")
                and not (op == "bufferCopy" and w > 24),
                "Unknown enum or indirect existential buffer",
            )
            assign = op.startswith("assign")
            self.span(d, w, 3 if assign or op == "destroy" else 2)
            if assign or op == "destroy":
                need(
                    not any(self.c.rd(d, w)),
                    "Nonempty unresolved existential destination",
                )
            if op != "destroy":
                self.span(s, w, 1)
                need(not any(self.c.rd(s, w)), "Nonempty unresolved existential source")
                self.c.wr(d, bytes(w))
            self.h.stats[kind + ":" + op] += 1
            return 0 if op == "destroy" else d
        unit = kind == "empty-token"
        w = 0 if unit else 8
        c = self.c
        o = self.o
        self.h.stats[kind + ":" + op] += 1
        if op in ("getTag", "storeTag"):
            # One extra inhabitant (nil) of the modeled reference. No arbitrary
            # multi-payload enum layout or existential conformance is asserted.
            need(
                not unit and (s if op == "getTag" else t) == 1,
                "Unmodeled enum tag layout",
            )
            self.span(d, w, 1 if op == "getTag" else 3)
            if op == "getTag":
                return int(not self.ref(md, c.q(d)))
            need(s in (0, 1), "Invalid single-payload enum tag")
            if s:
                c.pq(d, 0)
            else:
                self.ref(md, c.q(d))
            return 0
        self.span(d, w, 3 if op == "destroy" or op.startswith("assign") else 2)
        if op == "destroy":
            if w:
                old = self.ref(md, c.q(d))
                c.pq(d, 0)
                o.o__objc_release(old)
            return 0
        take = op.endswith("Take")
        assign = op.startswith("assign")
        self.span(s, w, 3 if take else 1)
        if not w:
            return d  # private, zero-storage token; do not read a guest word
        new = self.ref(md, c.q(s))
        if kind == "set-storage":
            need(new, "Uninitialized Swift Set source is not the empty singleton")
        old = self.ref(md, c.q(d)) if assign else 0
        if d == s:
            return d
        # Check all spans/values before changing a count or a byte. Taking
        # transfers ownership and invalidates the source; assignment disposes
        # the old destination only *after* securing the incoming value.
        if not take:
            o.o__objc_retain(new)
        else:
            c.pq(s, 0)
        c.pq(d, new)
        if assign:
            o.o__objc_release(old)
        return d
