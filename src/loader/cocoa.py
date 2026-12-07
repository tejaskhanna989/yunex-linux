"""Bounded multi-image macOS x86-64 Objective-C ABI. Guest method implementations are addresses in guest code; bounded ABI defaults are journaled separately from implemented behavior."""

import struct, collections
from dataclasses import dataclass, field
from macho import need, Unsupported
from cpu import IP, DI, SI, DX, SP, AX, X0

OB = "/usr/lib/libobjc.A.dylib"
FD = "/System/Library/Frameworks/Foundation.framework/Versions/C/Foundation"
AK = "/System/Library/Frameworks/AppKit.framework/Versions/C/AppKit"
JUMP = object()
# Identities and explicit superclass relationships for the modeled object graph. Identity alone supplies no AppKit drawing, media, authentication or other methods.
BASES = {
    "NSObject": None,
    "NSString": "NSObject",
    "NSMutableString": "NSString",
    "NSConstantString": "NSString",
    "NSArray": "NSObject",
    "NSMutableArray": "NSArray",
    "NSConstantArray": "NSArray",
    "NSDictionary": "NSObject",
    "NSMutableDictionary": "NSDictionary",
    "NSConstantDictionary": "NSDictionary",
    "NSNumber": "NSObject",
    "NSValue": "NSObject",
    "NSData": "NSObject",
    "NSMutableData": "NSData",
    "NSBundle": "NSObject",
    "NSURL": "NSObject",
    "NSProcessInfo": "NSObject",
    "NSAutoreleasePool": "NSObject",
    "NSUserDefaults": "NSObject",
    "NSController": "NSObject",
    "NSUserDefaultsController": "NSController",
    "NSError": "NSObject",
    "NSException": "NSObject",
    "NSNull": "NSObject",
    "NSResponder": "NSObject",
    "NSApplication": "NSResponder",
    "NSWindow": "NSResponder",
    "CATransaction": "NSObject",
    "NSLocale": "NSObject",
    "NSScreen": "NSObject",
    "NSRunningApplication": "NSObject",
    "NSWorkspace": "NSObject",
    "NSAlert": "NSObject",
    "NSAppearance": "NSObject",
    "NSPanel": "NSWindow",
    "NSSavePanel": "NSPanel",
    "NSOpenPanel": "NSSavePanel",
    "NSView": "NSResponder",
    "NSControl": "NSView",
    "NSImageView": "NSControl",
    "NSTextField": "NSControl",
    "NSPasteboard": "NSObject",
    "NSButton": "NSControl",
    "NSPopUpButton": "NSButton",
    "NSDocument": "NSObject",
    "NSDocumentController": "NSObject",
    "NSWindowController": "NSResponder",
    "NSText": "NSView",
    "NSTextView": "NSText",
    "NSScrollView": "NSView",
    "NSClipView": "NSView",
    "CALayer": "NSObject",
    "CABackdropLayer": "CALayer",
    "CAMetalLayer": "CALayer",
    "NSCell": "NSObject",
    "NSTextFieldCell": "NSCell",
    "NSBezierPath": "NSObject",
    "NSTimer": "NSObject",
    "NSVisualEffectView": "NSView",
    "NSViewController": "NSResponder",
    "NSTitlebarAccessoryViewController": "NSViewController",
    "NSMenu": "NSObject",
    "NSMenuItem": "NSObject",
    "NSCursor": "NSObject",
    "NSTouchBar": "NSObject",
    "AVCaptureSession": "NSObject",
    "ASAuthorizationController": "NSObject",
    "ASWebAuthenticationSessionWebBrowserSessionManager": "NSObject",
    "NSFont": "NSObject",
    "NSFontManager": "NSObject",
    "NSColor": "NSObject",
    "NSImage": "NSObject",
    "NSAttributedString": "NSObject",
    "NSMutableAttributedString": "NSAttributedString",
    "NSFileManager": "NSObject",
    "NSNotificationCenter": "NSObject",
    "NSDistributedNotificationCenter": "NSNotificationCenter",
    "NSSet": "NSObject",
    "NSMutableSet": "NSSet",
    "NSThread": "NSObject",
    "NSLock": "NSObject",
    "NSRunLoop": "NSObject",
    "NSSortDescriptor": "NSObject",
    "NSGraphicsContext": "NSObject",
    "NSEvent": "NSObject",
    "NSNotification": "NSObject",
    # Declared ancestry, not implementations of private framework ivars.
    "NSTypesetter": "NSObject",
    "NSATSTypesetter": "NSTypesetter",
    "NSActionCell": "NSCell",
    "NSButtonCell": "NSActionCell",
    "NSBox": "NSView",
    "NSStackView": "NSView",
    "NSSearchField": "NSTextField",
    "NSSlider": "NSControl",
    "NSSegmentedControl": "NSControl",
    "NSPathControl": "NSControl",
    "NSMatrix": "NSControl",
    "NSTabViewItem": "NSObject",
    "NSTableColumn": "NSObject",
    "NSComboBox": "NSTextField",
    "NSImageCell": "NSCell",
    "NSScroller": "NSControl",
    "NSSecureTextField": "NSTextField",
    "NSSegmentedCell": "NSActionCell",
    "NSLayoutManager": "NSObject",
    "NSFormatter": "NSObject",
    "NSNumberFormatter": "NSFormatter",
    "NSProgressIndicator": "NSView",
    "NSRulerView": "NSView",
    "NSSplitView": "NSView",
    "NSTabView": "NSView",
    "NSTextStorage": "NSMutableAttributedString",
    "NSToolbar": "NSObject",
    "NSToolbarItem": "NSObject",
    "NSValueTransformer": "NSObject",
    "NSEnumerator": "NSObject",
    "NSTableView": "NSControl",
    "NSOutlineView": "NSTableView",
}


@dataclass
class Class:
    name: str
    addr: int
    meta: int
    parent: int
    size: int
    guest: bool
    instance: dict = field(default_factory=dict)
    static: dict = field(default_factory=dict)
    ivars: dict = field(default_factory=dict)
    protos: set = field(default_factory=set)
    load_imp: int = 0
    realized: bool = False
    ready: int = 0
    declared: int = 0
    start: int = 0
    ivlist: list = field(default_factory=list)


class AbsentRecord(Unsupported):
    pass


class Cocoa:
    def __init__(self, g):
        self.g = g
        self.c = c = g.c
        from objc_returns import Defaults

        self.defaults = Defaults()
        self.optional = []
        self.unavailable = set()
        self.proto_types = {}
        self.external_classes = set()
        self.names = {}
        self.classes = {}
        self.metas = {}
        self.selectors = {}
        self.obj = {}
        self.cf = set()
        self.static_headers = {}  # dyld class bindings in bounded static object storage
        self.protocols = {}
        self.protocol_names = {}
        self.handlers = {}
        self.counts = collections.Counter()
        self.loads = []
        self.cats = []
        self.strs = {}
        self.single = {}
        self.pool = []
        self.pool_tokens = []
        self.available_objects = {}
        self.exception = 0
        self.zcache = c.alloc(32)
        self.stat = {}
        self.load_order = {}
        for name, parent in BASES.items():
            self.define(name, parent)
        from swift_objc import SwiftObjC

        self.swift = SwiftObjC(self)
        self.dispatch_stats = collections.Counter()
        self.mapped_arc = {"retain": 0, "release": 0, "samples": []}
        from image_blocks import GlobalBlocks

        self.blocks = GlobalBlocks(self)
        from foundation import Foundation

        self.foundation = Foundation(self)
        from notifications import Notifications

        self.notifications = Notifications(self)
        from distributed import Distributed

        self.distributed = Distributed(self)
        from cfservices import CFServices

        self.core = CFServices(self)
        from xpc_sync import Sync

        self.xpc = Sync(self)
        from platform_cf import PlatformCF

        self.platform = PlatformCF(self)
        self.handlers["NSError", False, "code"] = lambda p, *_: self.obj[p]["code"]
        self.handlers["NSError", False, "domain"] = lambda p, *_: self.string(
            self.obj[p]["domain"]
        )
        from drawing import Drawing
        from viewkit import Views

        self.draw = Drawing(self)
        self.views = Views(self)
        from kvo import KVO

        self.kvo = KVO(self)
        from object_memory import ObjectMemory
        from bundle_objects import Bundles

        self.memory = ObjectMemory(self)
        self.bundles = Bundles(self)
        from string_format import install as formats

        formats(self)
        from appearance import Appearance

        self.appearance = Appearance(self)
        self.obj_api = {
            n[2:]: getattr(self, n) for n in dir(self) if n.startswith("o_")
        }
        self.ns_api = {
            "_NSTemporaryDirectory": lambda *_: self.string("/private/tmp/"),
            "_NSSetUncaughtExceptionHandler": self.sethandler,
            "_NSGetUncaughtExceptionHandler": lambda *_: self.exception,
            "_NSClassFromString": lambda p, *_: self.names.get(self.text(p), 0),
            "_NSStringFromClass": lambda p, *_: self.string(self.classes[p].name),
            "_NSSelectorFromString": lambda p, *_: self.sel(self.text(p)),
        }

    def define(
        self, name, parent, size=8, *, opaque=False, prefixed=False, metadata_words=None
    ):
        c = self.c
        if metadata_words:
            neg, pos = metadata_words
            need(1 <= neg <= 64 and 10 <= pos <= 512, "Metadata record extent")
            raw = c.alloc((neg + pos) * 8)
            c.wr(raw, bytes((neg + pos) * 8))
            p = raw + neg * 8
        else:
            p = c.alloc(104) + 16 if prefixed else c.alloc(40)
        meta = c.alloc(40)
        base = self.names[parent] if parent else 0
        size = max(size, self.classes[base].size if base else 0)
        r = Class(name, p, meta, base, size, False, ready=2, realized=not opaque)
        self.register(r)
        nm = c.txt(name)
        ro = c.alloc(72)
        mr = c.alloc(72)
        root = meta if not base else c.q(self.classes[base].meta)
        mp = self.classes[base].meta if base else p
        if opaque:
            root = mp = 0  # an identity, not a fabricated root hierarchy
        c.wr(p, struct.pack("<5Q", meta, base, self.zcache, 0, ro))
        c.wr(meta, struct.pack("<5Q", root, mp, self.zcache, 0, mr))
        c.wr(
            ro,
            struct.pack(
                "<4IQQ",
                2 if not base and not opaque else 0,
                self.classes[base].size if base else 0,
                size,
                0,
                0,
                nm,
            ),
        )
        c.wr(
            mr,
            struct.pack("<4IQQ", 3 if not base and not opaque else 1, 40, 40, 0, 0, nm),
        )

    def register(self, r):
        need(
            r.name not in self.names
            and r.addr not in self.classes
            and r.meta not in self.metas
            and len(self.names) < 8192,
            "Duplicate or excessive Objective-C class",
        )
        self.names[r.name] = r.addr
        self.classes[r.addr] = r
        self.metas[r.meta] = r

    def sethandler(self, f, *_):
        need(
            not f or any(m.in_text(f) for m in self.g.mods.values()),
            "Invalid exception handler PC",
        )
        self.exception = f

    def symbol(self, lib, n, weak=False):
        if lib == OB and n in ("__objc_empty_cache", "__objc_empty_vtable"):
            return self.zcache
        if n == "___CFConstantStringClassReference" and lib.split("/")[-1] in (
            "CoreFoundation",
            "Foundation",
        ):
            return self.names["NSConstantString"]
        if n.startswith(("_OBJC_CLASS_$_", "_OBJC_METACLASS_$_")):
            name = n.split("$_", 1)[-1]
            if (
                not weak
                and name not in self.names
                and name.isidentifier()
                and len(name) < 256
                and lib.startswith("/System/Library/Frameworks/")
            ):
                # An opaque external Class identity can participate in linking
                # and class lookup; do not synthesize arbitrary methods/ivars.
                self.define(name, None, 8, opaque=True)
                self.external_classes.add(name)
            r = self.classes.get(self.names.get(name))
            if (
                r
                and name != self.swift.root_name
                and lib.startswith(("/System/Library/Frameworks/", "/usr/lib/libobjc."))
            ):
                return r.meta if "METACLASS" in n else r.addr
        f = (
            self.obj_api.get(n)
            if lib == OB
            else self.ns_api.get(n) if lib == FD else None
        )
        if f is not None:
            self.g.abi.functions[lib, n] = f
        return self.foundation.constant(lib, n)

    def sel(self, s, hint=0):
        need(
            isinstance(s, str)
            and 0 < len(s.encode()) <= 2048
            and len(self.selectors) < 40000,
            "Invalid selector",
        )
        if s not in self.selectors:
            self.selectors[s] = hint or self.c.txt(s)
        return self.selectors[s]

    def ptrlist(self, m, k):
        a, s, _ = m.sec.get(k, (0, 0, 0))
        need(s % 8 == 0 and s <= 256 << 10, "Invalid runtime pointer list")
        return [v[0] for v in struct.iter_unpack("<Q", self.c.rd(a, s))] if s else []

    def imageptr(self, m, a, n):
        from libs import system

        if not any(
            pm & 1 and system.yx_image_extent(x, vm, a, n)
            for x, vm, _, _, pm, _ in m.seg
        ):
            raise AbsentRecord(
                f"{m.path}: Objective-C record outside owning image at {a:#x} +{n}"
            )

    def methods(self, m, li):
        c = self.c
        out = {}
        if li:
            self.imageptr(m, li, 8)
            flags, count = struct.unpack("<II", c.rd(li, 8))
            rel = bool(flags & 0x80000000)
            sz = flags & 0xFFFC
            need(
                sz == (12 if rel else 24) and count <= 8192,
                "Unsupported ObjC method list",
            )
            self.imageptr(m, li + 8, count * sz)
            for j in range(count):
                p = li + 8 + j * sz
                if rel:
                    a, t, i = struct.unpack("<iii", c.rd(p, 12))
                    s = p + a
                    if not flags & 0x40000000:
                        self.imageptr(m, s, 8)
                        s = c.q(s)
                    t = p + 4 + t
                    i = p + 8 + i
                else:
                    s, t, i = struct.unpack("<QQQ", c.rd(p, 24))
                self.imageptr(m, s, 1)
                self.imageptr(m, t, 1)
                name = c.string(s, 2048)
                self.sel(name, s)
                need(m.in_text(i), "Invalid guest method")
                out[name] = (i, t)
        return out

    def proto(self, p):
        return self.protocol_names.get(p)

    def attach(self, group):
        c = self.c
        for m in group:
            for p in self.ptrlist(m, "__objc_protolist"):
                if not p:
                    continue
                try:
                    self.imageptr(m, p, 64)
                    self.imageptr(m, c.q(p + 8), 1)
                    s = c.string(c.q(p + 8), 512)
                    methods = []
                    # protocol_t required / optional instance and class lists.
                    for j in range(4):
                        li = c.q(p + 24 + 8 * j)
                        if not li:
                            continue
                        self.imageptr(m, li, 8)
                        flags, count = struct.unpack("<II", c.rd(li, 8))
                        sz = flags & 0xFFFC
                        if flags & 0x80000000 or sz != 24:
                            continue
                        need(count <= 8192, "Objective-C protocol method limit")
                        self.imageptr(m, li + 8, count * 24)
                        for h in range(count):
                            sel, ty = struct.unpack("<QQ", c.rd(li + 8 + 24 * h, 16))
                            if sel and ty:
                                self.imageptr(m, sel, 1)
                                self.imageptr(m, ty, 1)
                                methods.append(
                                    (
                                        (s, bool(j % 2), c.string(sel, 2048)),
                                        c.string(ty, 2048),
                                    )
                                )
                    self.protocols.setdefault(s, p)
                    self.protocol_names[p] = s
                    for key, ty in methods:
                        self.proto_types.setdefault(key, set()).add(ty)
                except AbsentRecord as e:
                    self.skipped("unmapped protocol metadata", str(e))
        fresh = []
        tagged = {}
        classstats = {}
        for m in group:
            # Some compiler support classes occur only in the nonlazy list.
            # Read both lists before any guest +load or image initializer.
            slots = {}
            for section in ("__objc_classlist", "__objc_nlclslist"):
                for i, p in enumerate(self.ptrlist(m, section)):
                    if p:
                        slots.setdefault(p, (section, m.sec[section][0] + 8 * i))
            cn = list(slots)
            cats = list(
                dict.fromkeys(
                    self.ptrlist(m, "__objc_catlist")
                    + self.ptrlist(m, "__objc_nlcatlist")
                )
            )
            nmethods = 0
            ni = 0
            for p in cn:
                try:
                    self.imageptr(m, p, 40)
                    meta, base, _, _, ro = struct.unpack("<5Q", c.rd(p, 40))
                    is_swift = bool(ro & 3)
                    ro &= ~7
                    self.imageptr(m, ro, 72)
                    self.imageptr(m, meta, 40)
                    mr = c.q(meta + 32) & ~7
                    self.imageptr(m, mr, 72)
                    self.imageptr(m, c.q(ro + 24), 1)
                    name = c.string(c.q(ro + 24), 512)
                    start, size = struct.unpack("<II", c.rd(ro + 4, 8))
                    need(0 <= start <= size <= 1 << 20, "Guest class size")
                    r = Class(
                        name, p, meta, base, size, True, start=start, declared=size
                    )
                    r.instance = self.methods(m, c.q(ro + 32))
                    r.static = self.methods(m, c.q(mr + 32))
                    r.load_imp = r.static.get("load", (0,))[0]
                    nmethods += len(r.instance) + len(r.static)
                    li = c.q(ro + 48)
                    if li:
                        self.imageptr(m, li, 8)
                        width, count = struct.unpack("<II", c.rd(li, 8))
                        need(width == 32 and count <= 4096, "Invalid ivar list")
                        self.imageptr(m, li + 8, 32 * count)
                        for i in range(count):
                            ofs, nm, ty, al, w = struct.unpack(
                                "<3Q2I", c.rd(li + 8 + 32 * i, 32)
                            )
                            self.imageptr(m, ofs, 4)
                            self.imageptr(m, nm, 1)
                            if ty:
                                self.imageptr(m, ty, 1)
                            o = c.i32(ofs)
                            need(
                                o + w <= size and al in (*range(16), 0xFFFFFFFF),
                                "Invalid ivar offset",
                            )
                            r.ivlist.append((ofs, o, al))
                            r.ivars[c.string(nm, 256)] = (
                                o,
                                w,
                                c.string(ty, 8192) if ty else "",
                            )
                            ni += 1
                    prot = c.q(ro + 40)
                    if prot:
                        self.imageptr(m, prot, 8)
                        nc = c.q(prot)
                        need(nc <= 2048, "Protocol list too long")
                        self.imageptr(m, prot + 8, 8 * nc)
                        r.protos.update(
                            self.proto(c.q(prot + 8 + 8 * i)) for i in range(nc)
                        )
                    if not base and not c.i32(ro) & 2:
                        self.unavailable.add(p)
                        self.skipped("absent superclass", name)
                except AbsentRecord as e:
                    self.skipped("unmapped class metadata", str(e))
                    self.unavailable.add(p)
                    continue
                self.register(r)
                fresh.append(r)
                if is_swift:
                    tagged[r.addr] = (m, *slots[p])
            classstats[m.path] = (cn, cats, nmethods, ni)
        # Register every image's classes before attaching any category. A
        # category or superclass can refer to a different image in this group.
        for m in group:
            cn, cats, nmethods, ni = classstats[m.path]
            for p in cats:
                if not p:
                    continue
                self.imageptr(m, p, 48)
                nm, cl, im, cm = struct.unpack("<4Q", c.rd(p, 32))
                name = c.string(nm, 512)
                r = self.classes.get(cl)
                if not cl or cl in self.unavailable:
                    self.skipped("category", name)
                    continue
                need(r is not None, "Category on unmodeled external class: " + name)
                i = self.methods(m, im)
                k = self.methods(m, cm)
                r.instance.update(i)
                r.static.update(k)
                self.cats.append(
                    {
                        "module": m.path,
                        "name": name,
                        "target": r.name,
                        "methods": len(i) + len(k),
                    }
                )
                nmethods += len(i) + len(k)
            for s in ("__objc_selrefs",):
                a, n, _ = m.sec.get(s, (0, 0, 0))
                ps = self.ptrlist(m, s)
                for j, q in enumerate(ps):
                    if q:
                        c.pq(a + j * 8, self.sel(c.string(q, 2048), q))
            a, n, _ = m.sec.get("__cfstring", (0, 0, 0))
            need(n % 32 == 0 and n <= 2 << 20, "Invalid literal strings")
            self.cf.update(range(a, a + n, 32))
            from literal_objects import attach as literals

            literals(self, m)
            self.stat[m.path] = {
                "classes": len(cn),
                "categories": len(cats),
                "guest_methods": nmethods,
                "ivars": ni,
                "constant_strings": n // 32,
                "protocols": len(self.ptrlist(m, "__objc_protolist")),
                "selector_references": len(self.ptrlist(m, "__objc_selrefs")),
            }
            self.load_order[m.path] = self.ptrlist(m, "__objc_nlclslist"), self.ptrlist(
                m, "__objc_nlcatlist"
            )
        checked = set()

        def finish(r, chain):
            if r.realized or r.addr in checked or r.addr in self.unavailable:
                return
            need(r.addr not in chain and len(chain) < 64, "Invalid class hierarchy")
            base = self.classes.get(r.parent)
            if r.parent in self.unavailable:
                self.unavailable.add(r.addr)
                self.skipped("quarantined superclass", r.name)
                return
            need(base or not r.parent, "Unprovided superclass of " + r.name)
            shift = 0
            if base:
                finish(base, chain | {r.addr}) if base.guest else None
                if base.addr in self.unavailable or not base.realized:
                    self.unavailable.add(r.addr)
                    self.skipped("unavailable parent " + base.name, r.name)
                    return
                alignment = max(
                    [8] + [1 << x if x != 0xFFFFFFFF else 8 for _, _, x in r.ivlist]
                )
                shift = (max(0, base.size - r.start) + alignment - 1) & -alignment
            if shift:
                for p, o, _ in r.ivlist:
                    c.wr(p, struct.pack("<I", o + shift))
                r.size += shift
                r.ivars = {s: (o + shift, n, t) for s, (o, n, t) in r.ivars.items()}
            if r.addr in tagged:
                self.swift.edge(r, *tagged[r.addr])
            r.realized = True
            checked.add(r.addr)

        for r in fresh:
            finish(r, set())
        for r in fresh:
            if r.addr in self.unavailable:
                self.names.pop(r.name, None)

    def skipped(self, kind, name):
        if len(self.optional) < 256:
            self.optional.append(dict(reason=kind, name=name))

    def run_load(self, m):
        group, cats = self.load_order[m.path]
        c = self.c
        done = set()

        def doit(p):
            if not p or p in self.unavailable or p in done:
                return
            r = self.classes[p]
            done.add(p)
            if r.parent in group:
                doit(r.parent)
            if r.load_imp:
                f = r.load_imp
                self.g.stop_site = r.name + " +load"
                self.g.abi._invoke(f, p, self.sel("load"))
                self.loads.append(
                    {"member": m.path, "class": r.name, "imp_offset": hex(f - m.text)}
                )

        for p in group:
            doit(p)
        for p in cats:
            if not p:
                continue
            cl = c.q(p + 8)
            if not cl or cl in self.unavailable:
                continue
            ms = self.methods(m, c.q(p + 24))
            if "load" in ms:
                self.g.abi._invoke(ms["load"][0], cl, self.sel("load"))
                self.loads.append({"member": m.path, "category": c.string(c.q(p), 512)})

    def chain(self, r):
        for _ in range(128):
            yield r
            if not r.parent:
                return
            r = self.classes[r.parent]
        raise Unsupported("Class depth limit")

    def classof(self, p):
        if p in self.classes:
            return self.classes[p]
        if p in self.metas:
            return self.metas[p]
        if p in self.cf:
            return self.classes[self.names["NSConstantString"]]
        if p in self.obj:
            return self.classes[self.obj[p]["class"]]
        if self.blocks.recognize(p):
            return self.classes[self.blocks.md]
        raise Unsupported("Unmodeled Objective-C receiver " + hex(p))

    def create(self, cl, **data):
        r = self.classes[cl]
        need(
            r.realized or r.name in self.external_classes,
            "Unknown instance layout of " + r.name,
        )
        need(len(self.obj) < 60000, "Object budget")
        size = max(16, (r.size + 15) & ~15)
        bucket = self.available_objects.setdefault(size, [])
        p = bucket.pop() if bucket else self.c.alloc(size)
        self.c.wr(p, bytes(size))
        self.c.pq(p, cl)
        self.obj[p] = {"class": cl, "refs": 1, **data}
        return p

    def string(self, s):
        if s not in self.strs:
            self.strs[s] = self.create(self.names["NSString"], value=s, immortal=True)
        return self.strs[s]

    def text(self, p):
        if p in self.cf:
            c = self.c
            f = c.i32(p + 8)
            a = c.q(p + 16)
            n = c.q(p + 24)
            need(n <= 1 << 18, "CFString length")
            return (
                c.rd(a, n * (2 if f & 16 else 1)).decode(
                    "utf-16-le" if f & 16 else "utf-8"
                )
                if n
                else ""
            )
        need(
            p in self.obj
            and "value" in self.obj[p]
            and isinstance(self.obj[p]["value"], str),
            "Expected NSString",
        )
        return self.obj[p]["value"]

    def lookup(self, r, s, k):
        for x in self.chain(r):
            ent = (x.static if k else x.instance).get(s)
            if ent:
                return ent
        return None

    def resolve_method(self, r, s, cls, stret=False):
        # Walk once, considering a guest override/category or the modeled
        # implementation at *each* level before looking at its parent.
        table = getattr(self, "struct_results", {}) if stret else self.handlers
        for t in self.chain(r):
            x = (t.static if cls else t.instance).get(s)
            if x:
                return x[0], None
            f = table.get((t.name, cls, s))
            if f:
                return None, f
        return None, None

    def initialize(self, r):
        if r.name in self.external_classes:
            return
        need(r.realized, "Unrealized Objective-C class " + r.name)
        if r.ready:
            return
        if r.parent:
            self.initialize(self.classes[r.parent])
        r.ready = 1
        x = self.lookup(r, "initialize", True)
        if x:
            self.g.abi._invoke(x[0], r.addr, self.sel("initialize"))
        r.ready = 2

    def missing_method(self, r, s, k, stret=False, fpret=False):
        from objc_returns import layout

        c = self.c
        policy = "RAX/RDX/XMM0/XMM1=0"
        out = 0
        size = None
        if stret:
            out = c.r(DI)
            types = {
                e
                for t in self.chain(r)
                for proto in t.protos
                for e in self.proto_types.get((proto, k, s), ())
            }
            sizes = {
                layout(e) if e.lstrip("rnNoORV").startswith(("{", "(", "[")) else None
                for e in types
            }
            size = next(iter(sizes)) if len(sizes) == 1 else None
            policy = (
                f"{size} zero result bytes"
                if size
                else "unknown aggregate extent; output untouched"
            )
        elif fpret:
            policy = "ST0=+0"
        self.defaults.note(
            OB, ("+" if k else "-") + "[" + r.name + " " + s + "]", policy
        )
        if stret:
            if size and out:
                c.wr(out, bytes(size))
            return out
        if fpret:
            c.x87zero()
            return 0
        return c.msgzero()

    def msg(self, p, sel, args, supermode=0, stret=False, fpret=False):
        c = self.c

        def nil():
            if stret:
                return c.r(DI)
            if fpret:
                c.x87zero()
                return 0
            return c.msgzero()

        if not p:
            # A nil receiver does not require a valid selector pointer. Only
            # sample an already mapped, bounded C string for diagnostics.
            self.g.trace.nil_selector(sel)
            return nil()
        s = c.string(sel, 2048)
        self.g.trace.selector(s)
        sel = self.sel(s, sel)
        c.w(DX if stret else SI, sel)
        start = None
        if supermode:
            p, base = struct.unpack("<QQ", c.rd(p, 16))
            if not p:
                return nil()
            need(base in self.classes or base in self.metas, "Invalid objc_super class")
            r = self.classof(base)
            start = self.classes.get(r.parent) if supermode == 2 else r
            c.w(SI if stret else DI, p)
        if p in self.g.abi.dispatch_handles.records and not (
            supermode or stret or fpret
        ):
            fn = {
                "retain": self.o__objc_retain,
                "release": self.o__objc_release,
                "autorelease": self.o__objc_autorelease,
            }.get(s)
            if fn:
                return fn(p)
        plain_utf8 = s == "UTF8String" and not (supermode or stret or fpret)
        if p in self.unavailable:
            return nil()
        ordinary_copy = s in ("copy", "copyWithZone:") and not (
            supermode or stret or fpret
        )
        if ordinary_copy and self.foundation.raw_receiver(p):
            return self.foundation.standin(p)
        # For an exact live allocation or registered static object with a known
        # layout, look up the real guest IMP first. Do not guess an isa from an
        # arbitrary readable address (stack/ivar/GOT/pointer into a string).
        raw = None
        if (
            plain_utf8
            and p not in self.obj
            and p not in self.classes
            and p not in self.metas
            and p not in self.cf
            and p not in self.blocks.slots
        ):
            if self.foundation.raw_receiver(p):
                raw = self.classes[c.q(p)]
            elif p in self.static_headers:
                addr, extent = self.static_headers[p]
                t = self.classes.get(addr)
                need(
                    t and t.realized and t.size <= extent and c.q(p) == addr,
                    "Invalid static receiver layout",
                )
                raw = t
            elif p in self.g.abi.dispatch_handles.records:
                return self.g.abi.empty_utf8.get(p, "dispatch queue", self.g.trace)
        r = raw or self.classof(p)
        if r.addr in self.unavailable:
            return nil()
        self.initialize(r)
        k = p in self.classes or p in self.metas
        self.counts[(r.name, s)] += 1
        imp, f = (
            self.resolve_method(start or r, s, k, stret)
            if start or not supermode
            else (None, None)
        )
        pair = (
            self.kvo.automatic(p, s)
            if (imp or f) and not (k or stret or fpret or supermode)
            else None
        )
        if imp:
            if pair:
                self.kvo.wrap_imp(pair)
            self.g.hooks.entry(imp)
            c.w(IP, imp)
            return JUMP
        if f and not fpret:
            if not stret:
                try:
                    return f(p, *args)
                finally:
                    if pair:
                        self.kvo.finish(pair)
            out = c.r(DI)
            c.wr(out, f(p, *args))
            return out
        if stret or fpret:
            return self.missing_method(r, s, k, stret, fpret)
        if plain_utf8 and not k:
            return self.g.abi.empty_utf8.get(p, r.name, self.g.trace)
        if ordinary_copy and not k:
            return self.foundation.copy_owned(p, args[0] if s == "copyWithZone:" else 0)
        if s in ("class", "self"):
            return p if k or s == "self" else r.addr
        if s == "new" and k:
            obj = self.create(p)
            e = self.lookup(r, "init", False)
            return self.g.abi._invoke(e[0], obj, self.sel("init")) if e else obj
        if s in ("alloc", "allocWithZone:") and p in self.classes:
            return self.create(p)
        if s == "dealloc" and not k and self.obj[p].get("deallocating"):
            return 0
        if not k and (s == "init" or s.startswith("initWith")):
            if s != "init":
                self.dispatch_stats["receiver_init_fallbacks"] += 1
            if r.name == "NSAutoreleasePool" and "pool" not in self.obj[p]:
                self.obj[p]["pool"] = self.o__objc_autoreleasePoolPush()
            return p
        if s == "retain":
            return self.o__objc_retain(p)
        if s == "release":
            return self.o__objc_release(p)
        if s == "autorelease":
            return self.autorel(p)
        if s == "superclass":
            return r.parent
        if s == "isKindOfClass:":
            return int(any(t.addr == args[0] for t in self.chain(r)))
        if s == "isMemberOfClass:":
            return int(r.addr == args[0])
        if s == "isEqual:":
            return int(p == args[0])
        if s == "instancesRespondToSelector:" and k:
            return int(self.responds(r, c.string(args[0], 2048), False))
        if s == "respondsToSelector:":
            return int(self.responds(r, c.string(args[0], 2048), k))
        if s == "conformsToProtocol:":
            name = self.proto(args[0])
            return int(bool(name) and any(name in t.protos for t in self.chain(r)))
        return self.missing_method(r, s, k)

    def responds(self, r, s, k):
        return bool(
            self.lookup(r, s, k)
            or s
            in (
                (
                    "alloc",
                    "allocWithZone:",
                    "new",
                    "class",
                    "self",
                    "superclass",
                    "respondsToSelector:",
                )
                if k
                else (
                    "class",
                    "init",
                    "self",
                    "retain",
                    "release",
                    "autorelease",
                    "isEqual:",
                    "isKindOfClass:",
                    "respondsToSelector:",
                )
            )
            or (not k and s.startswith("initWith"))
            or any((t.name, k, s) in self.handlers for t in self.chain(r))
        )

    def o__objc_msgSend(self, p, s, *args):
        return self.msg(p, s, args)

    def o__objc_msgSendSuper2(self, p, s, *args):
        return self.msg(p, s, args, 2)

    def o__objc_msgSendSuper(self, p, s, *args):
        return self.msg(p, s, args, 1)

    def o__objc_msgSend_stret(self, out, p, s, *args):
        return self.msg(p, s, args, stret=True)

    def o__objc_msgSendSuper_stret(self, out, p, s, *args):
        return self.msg(p, s, args, 1, True)

    def o__objc_msgSend_fpret(self, p, s, *args):
        return self.msg(p, s, args, fpret=True)

    def o__objc_msgSend_fpret_fixup(self, p, ref, *args):
        return self.msg(p, self.c.q(ref + 8), args, fpret=True)

    def fixup(self, receiver, ref, args, supermode=0, stret=False):
        # objc_message_ref is {IMP, SEL}. A polymorphic ref is never patched
        # to an individual receiver's IMP. In stret the hidden out pointer
        # occupies RDI, so self/_cmd arrive in RSI/RDX.
        _, sel = struct.unpack("<QQ", self.c.rd(ref, 16))
        self.dispatch_stats[
            "legacy_"
            + ("super2_" if supermode else "")
            + ("stret_" if stret else "")
            + "sends"
        ] += 1
        return self.msg(receiver, sel, args, supermode, stret)

    def o__objc_msgSend_fixup(self, p, ref, *args):
        return self.fixup(p, ref, args)

    def o__objc_msgSendSuper2_fixup(self, p, ref, *args):
        return self.fixup(p, ref, args, 2)

    def o__objc_msgSend_stret_fixup(self, out, p, ref, *args):
        return self.fixup(p, ref, args, stret=True)

    def o__objc_msgSendSuper2_stret_fixup(self, out, p, ref, *args):
        return self.fixup(p, ref, args, 2, True)

    def o__objc_msgSendSuper2_stret(self, out, p, s, *args):
        return self.msg(p, s, args, 2, True)

    def o__class_respondsToSelector(self, p, s, *_):
        r = self.classes.get(p) or self.metas.get(p)
        return int(
            bool(r and s and self.responds(r, self.c.string(s, 2048), p in self.metas))
        )

    def o__objc_getMetaClass(self, p, *_):
        r = self.classes.get(self.names.get(self.c.string(p, 512)))
        return r.meta if r else 0

    def o__class_getInstanceSize(self, p, *_):
        return self.classes[p].size if p in self.classes else 0

    def o__sel_registerName(self, p, *_):
        return self.sel(self.c.string(p, 2048))

    def o__sel_getName(self, s, *_):
        return s

    def o__objc_getClass(self, p, *_):
        if self.swift.opaque.absent(p):
            return 0
        return self.names.get(self.c.string(p, 512), 0)

    o__objc_lookUpClass = o__objc_getClass

    def o__object_getClass(self, p, *_):
        return (
            self.c.q(p)
            if p in self.classes or p in self.metas
            else self.classof(p).addr if p else 0
        )

    def o__class_getName(self, p, *_):
        return self.c.q((self.c.q(p + 32) & ~7) + 24) if p else self.c.txt("nil")

    def o__class_getSuperclass(self, p, *_):
        if not p:
            return 0
        r = self.classes.get(p) or self.metas.get(p)
        need(r and r.realized, "Superclass of unknown or opaque Class")
        return self.c.q(p + 8)

    def o__objc_getProtocol(self, p, *_):
        if self.swift.opaque.absent(p):
            return 0
        return self.protocols.get(self.c.string(p, 512), 0)

    def o__objc_alloc(self, p, *_):
        if not p:
            return 0
        r = self.classes.get(p)
        need(r, "objc_alloc expects a registered Class")
        self.initialize(r)
        custom = self.lookup(r, "alloc", True)
        if custom:
            return self.g.abi._invoke(custom[0], p, self.sel("alloc"))
        return self.create(p)

    def o__objc_allocWithZone(self, p, zone=0, *_):
        if not p:
            return 0
        r = self.classes.get(p)
        need(r, "objc_allocWithZone expects a registered Class")
        self.initialize(r)
        custom = self.lookup(r, "allocWithZone:", True)
        return (
            self.g.abi._invoke(custom[0], p, self.sel("allocWithZone:"), zone)
            if custom
            else self.create(p)
        )

    def o__objc_alloc_init(self, p, *_):
        if not p:
            return 0
        v = self.o__objc_alloc(p)
        if not v:
            return 0
        r = self.classof(v)
        if r.name == "NSAutoreleasePool":
            self.obj[v]["pool"] = self.o__objc_autoreleasePoolPush()
        f = self.lookup(r, "init", False)
        return self.g.abi._invoke(f[0], v, self.sel("init")) if f else v

    def opaque_ownership(self, p, operation):
        # Registered classes, constants and global blocks retain their existing
        # validation. Unregistered readable storage is *not* made an object.
        if p in self.classes or p in self.metas or p in self.cf or p in self.obj or p in self.blocks.slots:
            self.classof(p)
            return
        try:
            self.c.check(p, 1, 1)
        except Unsupported as error:
            raise Unsupported("Unmodeled Objective-C receiver " + hex(p)) from error
        self.mapped_arc[operation] += 1
        if len(self.mapped_arc["samples"]) < 64:
            from fault_trace import peek
            pc = int.from_bytes(peek(self.c, self.c.r(SP), 8), "little")
            site = self.g.trace.locate(pc)
            samples = self.mapped_arc["samples"]
            if not any(x["operation"] == operation and x["return_site"] == site for x in samples):
                samples.append({"operation": operation, "receiver": hex(p),
                                "result": hex(p) if operation == "retain" else "0x0",
                                "return_site": site})

    def o__objc_retain(self, p, *_):
        if self.g.abi.dispatch_handles.own(p, "retain"):
            return p
        if p in self.obj:
            self.obj[p]["refs"] += 1
            if any(
                k in self.obj[p]
                for k in ("swift_tail_size", "swift_opaque_size", "swift_set_size")
            ):
                self.c.pq(p + 8, 3 | ((self.obj[p]["refs"] - 1) << 33))
        elif p:
            self.opaque_ownership(p, "retain")
        return p

    def o__objc_release(self, p, *_):
        if self.g.abi.dispatch_handles.own(p, "release"):
            return 0
        if p in self.obj and not self.obj[p].get("immortal"):
            d = self.obj[p]
            need(d["refs"] > 0, "Release imbalance")
            d["refs"] -= 1
            if d["refs"] and any(
                k in d
                for k in ("swift_tail_size", "swift_opaque_size", "swift_set_size")
            ):
                self.c.pq(p + 8, 3 | ((d["refs"] - 1) << 33))
            if not d["refs"]:
                d["deallocating"] = True
                x = self.lookup(self.classof(p), "dealloc", False)
                if x:
                    self.g.abi._invoke(x[0], p, self.sel("dealloc"))
                if "pool" in d:
                    self.o__objc_autoreleasePoolPop(d.pop("pool"))
                for child in d.get("strong_fields", {}).values():
                    self.o__objc_release(child)
                self.memory.clear(p)
                self.kvo.released(p)
                self.notifications.released(p)
                self.distributed.released(p)
                self.xpc.api_connection_cancel(p)
                self.platform.released(p, d)
                self.views.desktop.metal.released(d)
                self.views.desktop.surfaces.released(d)
                if hasattr(self, "appkit_release"):
                    self.appkit_release(p, d)
                for child in d.get("items", []) if d.get("cfretain", True) else []:
                    self.o__objc_release(child)
                for child in (
                    d.get("values", {}).values() if d.get("cfretain", True) else []
                ):
                    self.o__objc_release(child)
                if not (
                    self.swift.opaque.dispose(p, d)
                    or self.swift.storage.disposing(p, d)
                    or self.swift.sets.dispose(p, d)
                ):
                    self.available_objects[
                        max(16, (self.classes[d["class"]].size + 15) & ~15)
                    ].append(p)
                del self.obj[p]
        elif p:
            self.opaque_ownership(p, "release")
        return 0

    def autorel(self, p):
        if (
            self.g.abi.dispatch_handles.own(p, "autorelease")
            and p == self.g.abi.dispatch_handles.main
        ):
            return p
        if self.pool:
            self.pool[-1][1].append(p)
        return p

    def o__objc_autorelease(self, p, *_):
        return self.autorel(p)

    def o__objc_autoreleasePoolPush(self, *_):
        p = self.pool_tokens.pop() if self.pool_tokens else self.c.alloc(16)
        self.pool.append((p, []))
        return p

    def o__objc_autoreleasePoolPop(self, p, *_):
        # The token is a boundary, not necessarily the innermost pool: objc4
        # releases all newer entries and nested boundaries down to that token.
        need(any(token == p for token, _ in self.pool), "Unbalanced autorelease pool")
        released = 0
        while True:
            need(self.pool, "Unbalanced autorelease pool")
            token, items = self.pool[-1]
            if items:
                # A release may itself autorelease or push another pool. Keep
                # the boundary live and re-read the top after each release.
                obj = items.pop()
                released += 1
                need(released <= 1000000, "Autorelease pool release budget")
                self.o__objc_release(obj)
                continue
            self.pool.pop()
            self.pool_tokens.append(token)
            if token == p:
                return

    def o__objc_storeStrong(self, p, v, *_):
        self.o__objc_retain(v)
        old = self.c.q(p)
        self.c.pq(p, v)
        self.o__objc_release(old)

    o__objc_retainAutoreleasedReturnValue = o__objc_retain
    o__objc_autoreleaseReturnValue = o__objc_autorelease
    o__objc_claimAutoreleasedReturnValue = o__objc_retain

    def o__objc_unsafeClaimAutoreleasedReturnValue(self, p, *_):
        return p

    def o__objc_retainAutoreleaseReturnValue(self, p, *_):
        return self.autorel(self.o__objc_retain(p))

    o__objc_retainAutorelease = o__objc_retainAutoreleaseReturnValue
