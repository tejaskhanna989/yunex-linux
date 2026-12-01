"""A single standard-library generic with a known Intel layout: a 32-byte
native array storage header and tail of retained ObjC references. Never infer
a layout from arbitrary relative offsets, context descriptors or generic code.
"""

import re, struct
from libs import system, C
from macho import need


class Storage:
    def __init__(self, swift):
        self.swift = swift
        self.o = o = swift.o
        self.c = c = o.c
        self.classes = {}
        self.stats = {}
        self.descriptor = c.alloc(64)
        name = c.txt("_ContiguousArrayStorage")
        c.wr(
            self.descriptor,
            struct.pack(
                "<III", 16 | 0x80, 0, (name - self.descriptor - 8) & 0xFFFFFFFF
            ),
        )

    def hit(self, k):
        self.stats[k] = self.stats.get(k, 0) + 1

    def lookup(self, addr, raw):
        m = re.fullmatch(
            rb"\x02(.{4})ySo(\d{1,3})([A-Za-z_][A-Za-z_0-9]*)CG", raw, re.S
        )
        if not m or int(m[2]) != len(m[3]):
            return 0
        rel = addr + 1 + int.from_bytes(m[1], "little", signed=True)
        # A symbolic reference is relative to the displacement word and to
        # this image, NOT a guest-provided arbitrary pointer to dereference.
        owner = next(
            (
                i
                for i in self.o.g.mods.values()
                if any(
                    pm & 1 and a <= addr and addr + len(raw) <= a + s
                    for a, s, _, _, pm, _ in i.seg
                )
            ),
            None,
        )
        if (
            not owner
            or not any(
                pm & 1 and a <= rel and rel + 8 <= a + s
                for a, s, _, _, pm, _ in owner.seg
            )
            or self.c.q(rel) != self.descriptor
        ):
            return 0
        n = m[3].decode()
        r = self.o.classes.get(self.o.names.get(n))
        if not r or not r.realized:
            return 0
        if n not in self.classes:
            need(len(self.classes) < 64, "Swift array specialization limit")
            label = "_ContiguousArrayStorage<" + n + ">"
            o = self.o
            c = self.c
            o.define(label, self.swift.root_name, 32, prefixed=True)
            md = o.names[label]
            tmp = self.swift.values.build(label.encode(), 8, 3)
            c.pq(md - 8, c.q(tmp - 8))
            buf = C.create_string_buffer(48)
            element = self.swift.metadata(r.addr)
            need(
                system.yx_swift_storage_suffix(buf, 48, self.descriptor, element),
                "Array metadata suffix",
            )
            c.wr(md + 40, buf.raw)
            self.classes[n] = md
        self.hit("specialization lookups")
        return self.classes[n]

    def allocate(self, md, n, mask, *_):
        if md not in self.classes.values():
            return self.swift.opaque.allocate(md, n, mask)
        need(
            mask == 7 and system.yx_swift_tail_count(n, 0),
            "Invalid Swift array allocation layout",
        )
        o = self.o
        c = self.c
        k = o.g.abi
        need(len(o.obj) < 60000, "Swift heap object limit")
        p = k.sys__malloc(n)
        need(p, "Swift allocation limit")
        c.wr(p, bytes(n))
        c.wr(p, struct.pack("<QQ", md, 3))
        o.obj[p] = {"class": md, "refs": 1, "swift_tail_size": n}
        self.hit("allocations")
        return p

    def disposing(self, p, d):
        size = d.get("swift_tail_size")
        if size is None:
            return False
        count = self.c.q(p + 16)
        need(
            system.yx_swift_tail_count(size, count),
            "Swift initialized count exceeds owned storage",
        )
        for off in range(count):
            self.o.o__objc_release(self.c.q(p + 32 + 8 * off))
        self.o.g.abi.sys__free(p)
        self.hit("released arrays")
        return True
