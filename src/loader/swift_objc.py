"""Narrow Swift↔ObjC class bridge for static Intel Darwin metadata. This
is not a Swift value-witness, generics, ARC or resilient metadata runtime."""

from macho import need

LIBS = (
    "/usr/lib/swift/libswiftCore.dylib",
    "@rpath/libswiftCore.dylib",
    "/usr/lib/libswiftCore.dylib",
)
ROOT = "_TtCs12_SwiftObject"
BASE_CLASSES = (
    "NSObject",
    "NSResponder",
    "NSView",
    "NSWindow",
    "NSWindowController",
    "NSDocument",
    "NSMenu",
    "NSMenuItem",
    "NSApplication",
)


class SwiftObjC:
    root_name = ROOT

    def __init__(self, o):
        self.o = o
        from swift_values import Values

        self.values = Values(o)
        from swift_storage import Storage

        self.storage = Storage(self)
        from guarded_heap import OpaqueHeap

        self.opaque = OpaqueHeap(self)
        self.edges = []
        self.tagged = set()
        self.gets = 0
        self.once_pending = set()
        self.onces = 0
        # SwiftObject is a separate ObjC root class, not a typedef for NSObject.
        # The static Swift heap header on LP64 is two machine words.
        o.define(ROOT, None, 16)
        o.define("_EmptyArrayStorage", ROOT, 32)
        empty = o.create(o.names["_EmptyArrayStorage"], immortal=True)
        o.c.pq(empty + 8, 0x80000004FFFFFFFF)
        o.c.pq(empty + 24, 1)
        o.define("_EmptySetStorage", ROOT, 64)
        self.empty_set = o.create(o.names["_EmptySetStorage"], immortal=True)
        # GlobalObjects.{h,cpp}: 64-bit header, count/capacity zero, scale
        # zero, one unoccupied bucket. rawElements is never dereferenced.
        o.c.pq(self.empty_set + 8, 0x80000004FFFFFFFF)
        o.c.pq(self.empty_set + 48, 1)
        o.c.pq(self.empty_set + 56, 0xFFFFFFFFFFFFFFFE)
        self.empty_set_bytes = o.c.rd(self.empty_set, 64)
        from set_storage import Sets

        self.sets = Sets(self)
        self.bases = {n: o.names[n] for n in BASE_CLASSES}
        mask = o.c.alloc(8)
        o.c.pq(mask, 0xFFFFFFFFFFFFFFF8)  # raw, aligned class pointers in this runtime
        for lib in LIBS:
            k = o.g.abi
            self.sets.bind(k, lib)
            r = o.classes[o.names[ROOT]]
            k.globals[lib, "__swiftEmptySetSingleton"] = self.empty_set
            k.globals[lib, "__swiftEmptyArrayStorage"] = empty
            k.globals[lib, "_$ss23_ContiguousArrayStorageCMn"] = self.storage.descriptor
            k.functions[lib, "_swift_allocObject"] = self.storage.allocate
            k.functions[lib, "_swift_retain"] = o.o__objc_retain
            k.functions[lib, "_swift_release"] = o.o__objc_release
            k.globals[lib, "_swift_isaMask"] = mask
            k.globals[lib, "_OBJC_CLASS_$_" + ROOT] = r.addr
            k.globals[lib, "_OBJC_METACLASS_$_" + ROOT] = r.meta
            for fn in (
                "swift_getTypeByMangledNameInContext",
                "swift_getTypeByMangledNameInContext2",
            ):
                k.functions[lib, "_" + fn] = self.values.lookup
            k.functions[lib, "_swift_getInitializedObjCClass"] = self.initialized
            k.functions[lib, "_swift_getObjCClassFromMetadata"] = self.from_metadata
            k.functions[lib, "_swift_once"] = self.once
            k.functions[lib, "_swift_slowAlloc"] = self.slow_alloc
            k.functions[lib, "_swift_slowDealloc"] = self.slow_free
            k.functions[lib, "_swift_getExistentialTypeMetadata"] = (
                self.opaque.protocol_type
            )
            k.functions[lib, "_swift_getObjCClassMetadata"] = self.metadata

    def slow_alloc(self, n, mask, *_):
        need(
            mask in (0, 1, 3, 7, 15, (1 << 64) - 1) and n <= 1 << 20,
            "Swift raw allocation bounds",
        )
        k = self.o.g.abi
        p = k.sys__malloc(n)
        need(p, "Swift raw allocation failed")
        k.opaque["swift_raw", p] = n
        self.opaque.stats["raw allocations"] += 1
        return p

    def slow_free(self, p, n, mask, *_):
        if not p:
            return
        k = self.o.g.abi
        need(("swift_raw", p) in k.opaque, "Swift raw deallocation ownership")
        del k.opaque["swift_raw", p]
        k.sys__free(p)

    def once(self, token, fn, arg, *_):
        c = self.o.c
        c.check(token, 8, 3)
        state = c.q(token)
        if state == 0xFFFFFFFFFFFFFFFF:
            return
        need(
            not state
            and token not in self.once_pending
            and any(m.in_text(fn) for m in self.o.g.mods.values()),
            "Invalid or reentrant Swift once",
        )
        self.once_pending.add(token)
        try:
            self.o.g.abi._invoke(fn, arg)
            c.pq(token, 0xFFFFFFFFFFFFFFFF)
            self.onces += 1
        finally:
            self.once_pending.remove(token)

    def metadata(self, p, *_):
        # Static ObjC-interoperable classes only. Do not invent a Swift
        # metadata vector or a value witness for unknown/resilient types.
        if self.opaque.absent(p):
            self.opaque.stats["missing class lookups"] += 1
            return self.opaque.identity(("incomplete class", p))
        r = self.o.classes.get(p)
        if not r or not r.realized or self.o.c.q(p) != r.meta:
            return 0
        return p if p in self.tagged else self.values.foreign(r)

    def from_metadata(self, p, *_):
        return self.values.unwrap.get(
            p, p if p in self.tagged or p in self.opaque.owned else 0
        )

    def initialized(self, p, *_):
        o = self.o
        r = o.classes.get(p)
        if not p or p in o.unavailable:
            return 0
        if not r or not r.realized or o.c.q(p) != r.meta:
            return 0
        o.initialize(r)
        self.gets += 1
        return p

    def edge(self, r, m, section, slot):
        o = self.o
        base = o.classes.get(r.parent)
        # Check the relocated guest *words*, not just class names in Python.
        need(
            o.c.q(slot) == r.addr
            and o.c.q(r.addr) == r.meta
            and base
            and base.realized
            and o.c.q(r.addr + 8) == base.addr
            and o.c.q(r.meta + 8) == base.meta
            and o.c.q(r.meta) == o.c.q(base.meta),
            "Unresolved Swift/ObjC class or metaclass parent of " + r.name,
        )
        self.tagged.add(r.addr)
        if len(self.edges) < 256:
            self.edges.append(
                dict(
                    image=m.path,
                    name=r.name,
                    segment=next(
                        seg
                        for (seg, key), (a, n, _) in m.sections.items()
                        if key == section and a <= slot < a + n
                    ),
                    section=section,
                    list_slot=hex(slot),
                    cls=hex(r.addr),
                    meta=hex(r.meta),
                    meta_isa=hex(o.c.q(r.meta)),
                    instance_start=r.start,
                    instance_size=r.size,
                    superclass=base.name,
                    super_slot=hex(r.addr + 8),
                    super_ptr=hex(base.addr),
                    meta_super_ptr=hex(base.meta),
                )
            )

    def report(self):
        return dict(
            preregistered={n: hex(v) for n, v in self.bases.items()},
            swift_root=hex(self.o.names[ROOT]),
            swift_root_meta=hex(self.o.classes[self.o.names[ROOT]].meta),
            verified_edges=self.edges,
            initialized_calls=self.gets,
            once_initializers=self.onces,
            array_storage=self.storage.stats,
            set_storage=self.sets.report(),
            incomplete_heap=dict(
                counts=self.opaque.stats,
                live_bytes=self.opaque.total,
                samples=self.opaque.samples,
            ),
            foreign_wrappers=len(self.values.wrappers),
            value_witnesses=self.values.stats,
            rejected_manglings=self.values.rejected,
        )
