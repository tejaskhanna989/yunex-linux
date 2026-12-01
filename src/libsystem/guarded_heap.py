"""Opaque Swift heap storage: identity and a two-word reference header only.
Private reference witnesses validate identity and allocation spans. Verified
field offsets never imply arbitrary conformance or guest destructors. Separate from the
verified reference-array specialization and quarantined image records.
"""

from collections import Counter
import struct
from macho import need, Unsupported


class OpaqueHeap:
    def __init__(self, swift):
        self.s = swift
        self.o = swift.o
        self.c = self.o.c
        self.types = {}
        self.protocol_records = {}
        from fallback_witness import Witnesses

        self.vwt = Witnesses(self)
        self.incomplete_value = 0
        self.layouts = {}
        self.field_types = {}
        self.minimum = {}
        self.owned = set()
        self.stats = Counter()
        self.samples = []
        self.total = 0

    def absent(self, p):
        if not p or p in self.o.unavailable:
            return True
        # Distinguish an absent address from an unrelated *mapped* value.
        return not any(a <= p < e for a, e, _ in self.c.regions) and not any(
            pm and a <= p < a + n
            for m in self.o.g.mods.values()
            for a, n, _, _, pm, _ in m.seg
        )

    def protocol_type(self, constraint, superclass, count, table, *_):
        # Reflection on a missing protocol cannot establish conformance.
        # Return an incomplete identity only on the missing-input path.
        if constraint not in (0, 1) or not 0 < count <= 16:
            return 0
        if self.absent(table):
            missing = ("table", table, count)
        else:
            words = struct.unpack("<" + "Q" * count, self.c.rd(table, 8 * count))
            if not any(self.absent(p & ~1) for p in words):
                return 0
            missing = ("descriptors", words)
        self.stats["missing protocol lists"] += 1
        key = (constraint, superclass, missing)
        if key not in self.protocol_records:
            need(len(self.protocol_records) < 96, "Incomplete protocol record budget")
            self.make_witness()
            md = self.c.alloc(48) + 8
            boxed = bool(constraint and not superclass)
            self.vwt.attach(
                md, "empty-existential" if boxed else "empty-class-existential"
            )
            self.c.pq(
                md + 8, (1 << 31) if boxed else 0
            )  # no conformance slots advertised
            self.c.pq(md, 0x300)
            self.protocol_records[key] = md
        return self.protocol_records[key]

    def make_witness(self):
        if not self.incomplete_value:
            self.incomplete_value = self.c.alloc(48) + 8
            self.c.pq(self.incomplete_value, 0x200)
            self.vwt.attach(self.incomplete_value, "empty-token")

    def identity(
        self,
        key,
        *,
        extent=(2, 16),
        descriptor=0,
        generic_slot=0,
        fields=None,
        offsets=0,
    ):
        if key not in self.types:
            need(len(self.types) < 96, "Opaque type budget")
            label = "YXIncompleteSwiftType" + str(len(self.types))
            instance = fields[2] if fields else 16
            self.o.define(label, self.s.root_name, instance, metadata_words=extent)
            md = self.o.names[label]
            self.make_witness()
            self.vwt.attach(md, "reference")
            self.c.wr(
                md + 48,
                struct.pack("<IHHII", instance, 7, 0, 8 * sum(extent), extent[0] * 8),
            )
            if descriptor:
                self.c.pq(md + 64, descriptor)
            if generic_slot:
                arg = self.incomplete_value
                if fields:
                    arg, slots, minimum = fields
                    if isinstance(arg, tuple) and arg[0] == "Set":
                        _, set_key = arg
                        arg = self.c.alloc(48) + 8
                        self.c.pq(arg, 0x200)
                        self.vwt.attach(arg, "set-storage")
                        self.s.sets.value_keys[arg] = set_key
                    self.field_types[md] = arg
                    self.layouts[md] = tuple(slots)
                    self.minimum[md] = minimum
                    for j, (off, k) in enumerate(slots):
                        self.c.pq(md + 8 * (offsets + j), off)
                    self.stats["verified field offsets"] += len(slots)
                self.c.pq(md + 8 * generic_slot, arg)
                self.stats["bounded generic argument slots"] += 1
            self.types[key] = md
            self.owned.add(md)
        return self.types[key]

    def generic(self, addr, raw, ctx, args):
        # Accept only a static image spelling with an indirect symbolic
        # reference to a bound nominal type, followed by generic arguments.
        if not (
            len(raw) >= 8 and raw[0] == 2 and raw[5:6] == b"y" and raw[-1:] == b"G"
        ):
            return 0
        m = next(
            (
                m
                for m in self.o.g.mods.values()
                if any(
                    pm & 1 and a <= addr and addr + len(raw) <= a + n
                    for a, n, _, _, pm, _ in m.seg
                )
            ),
            None,
        )
        if not m:
            return 0
        slot = addr + 1 + int.from_bytes(raw[1:5], "little", signed=True)
        if not any(
            pm & 1 and a <= slot and slot + 8 <= a + n for a, n, _, _, pm, _ in m.seg
        ):
            return 0
        self.stats["generic identities"] += 1
        key = ("generic", addr, ctx, args)
        target = self.c.q(slot)
        if any(
            pm & 1 and a <= target and target + 60 <= a + n
            for im in self.o.g.mods.values()
            for a, n, _, _, pm, _ in im.seg
        ):
            # Fixed-size, non-resilient, one-key-argument class descriptor.
            # ImmediateMembers occupy the tail of the positive address point.
            d = self.c.rd(target, 60)
            flags = struct.unpack_from("<I", d)[0]
            neg, pos, immediate, fields, offsets = struct.unpack_from("<5I", d, 24)
            params, reqs, keys, extra = struct.unpack_from("<4H", d, 52)
            start = pos - immediate
            if (
                flags & 0x9F == 0x90
                and not flags & 0x20000000
                and 1 <= neg <= 64
                and 10 <= start < pos <= 512
                and (params, reqs, keys, extra) == (1, 0, 1, 0)
                and (not fields or start < offsets <= pos - fields)
            ):
                from swift_fields import fields as verify

                owner = next(
                    im
                    for im in self.o.g.mods.values()
                    if any(
                        pm & 1 and a <= target and target + 60 <= a + n
                        for a, n, _, _, pm, _ in im.seg
                    )
                )
                layout = verify(self, owner, target, fields, raw, addr + 6)
                if fields and not layout:
                    # Keep an allocation identity, but don't publish *zero*
                    # offsets for unverified stored properties.
                    return self.identity(key)
                return self.identity(
                    key,
                    extent=(neg, pos),
                    descriptor=target,
                    generic_slot=start,
                    fields=layout,
                    offsets=offsets,
                )
        return self.identity(key)

    def allocate(self, md, n, mask):
        need(
            16 <= n <= 1 << 20
            and mask in (0, 1, 3, 7, 15)
            and self.total + n <= 4 << 20,
            "Invalid incomplete Swift heap allocation",
        )
        if md not in self.owned:
            need(self.absent(md), f"Not allocation metadata: {md:#x}")
            md = self.identity(("absent allocation", md))
        need(
            n >= self.minimum.get(md, 16),
            "Incomplete allocation smaller than verified fields",
        )
        k = self.o.g.abi
        need(len(self.o.obj) < 60000, "Object budget")
        p = k.sys__malloc(n)
        need(p and not p & mask, "Incomplete object allocation failed")
        self.c.wr(p, struct.pack("<QQ", md, 3) + bytes(n - 16))
        self.o.obj[p] = dict(refs=1, **{"class": md}, swift_opaque_size=n)
        self.total += n
        self.stats["allocations"] += 1
        if len(self.samples) < 16:
            self.samples.append({"metadata": hex(md), "bytes": n, "align_mask": mask})
        return p

    def dispose(self, p, d):
        size = d.get("swift_opaque_size")
        if size is None:
            return False
        for off, field in self.layouts.get(d["class"], ()):
            if field == "set-storage":
                v = self.c.q(p + off)
                if v:
                    arg = self.field_types[d["class"]]
                    self.s.sets.verify(v, self.s.sets.value_keys[arg])
                self.o.o__objc_release(v)
        self.total -= size
        self.stats["releases"] += 1
        self.o.g.abi.sys__free(p)
        return True
