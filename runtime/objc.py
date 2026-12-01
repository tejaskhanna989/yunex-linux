"""Selector-based dispatch; class names, ivar offsets and method PCs come from ordinary ObjC2 metadata."""

import struct
from image import demand, Unsupported
from cpu import DI, SI, DX, AX

BASES = {
    "NSObject": None,
    "NSApplication": "NSObject",
    "NSResponder": "NSObject",
    "NSWindow": "NSResponder",
    "NSView": "NSResponder",
    "NSControl": "NSView",
    "NSButton": "NSControl",
    "NSTextField": "NSControl",
    "NSPopUpButton": "NSButton",
    "NSMenu": "NSObject",
    "NSMenuItem": "NSObject",
    "NSBundle": "NSObject",
    "NSString": "NSObject",
    "NSNumber": "NSObject",
    "NSDictionary": "NSObject",
    "NSArray": "NSObject",
    "NSUndoManager": "NSObject",
    "NSImage": "NSObject",
    "NSPasteboard": "NSObject",
    "NSScanner": "NSObject",
    "NSURL": "NSObject",
    "NSWorkspace": "NSObject",
    "NSColor": "NSObject",
    "NSFont": "NSObject",
    "NSConstantString": "NSString",
}


class Objects:
    def __init__(self, cpu):
        self.c = cpu
        self.byname = {}
        self.cl = {}
        self.obj = {}
        self.metas = {}
        self.strings = {}
        self.data = {}
        self.selections = {}
        self.trace = {}
        self.cf = set()
        for n, base in BASES.items():
            p = cpu.alloc(40)
            m = cpu.alloc(40)
            self.byname[n] = p
            self.metas[n] = m
            self.cl[p] = {
                "name": n,
                "size": 32,
                "parent": self.byname.get(base, 0),
                "methods": {},
                "static": {},
                "ivars": {},
            }
            cpu.pq(p, m)

    def globalptr(self, n):
        c = self.c
        if n.startswith("_OBJC_CLASS_$_") or n.startswith("_OBJC_METACLASS_$_"):
            val = (self.metas if "METACLASS" in n else self.byname).get(
                n.split("$_", 1)[1]
            )
            demand(val is not None, "Missing framework class: " + n)
            return val
        if n == "___CFConstantStringClassReference":
            return self.byname["NSConstantString"]
        if n not in self.data:
            p = self.data[n] = c.alloc(16)
            if n == "___stack_chk_guard":
                c.pq(p, 0xDD90EA5B23719004)
            if n == "_NSStringPboardType":
                c.pq(p, self.string("NSStringPboardType"))
        return self.data[n]

    def load(self):
        c = self.c

        def methods(ro):
            p = c.q(ro + 32)
            d = {}
            if not p:
                return d
            sz, n = struct.unpack("<II", c.rd(p, 8))
            demand(
                sz == 24 and n <= 8192, "Unsupported Objective-C method list encoding"
            )
            for j in range(n):
                s, t, imp = struct.unpack("<3Q", c.rd(p + 8 + j * sz, 24))
                c.check(imp, 1, 4)
                d[c.string(s, 1024)] = imp
            return d

        for a, z in c.im.sections("__objc_classlist"):
            demand(z % 8 == 0 and z <= 4096 * 8, "Invalid class list")
            for i in range(a, a + z, 8):
                p = c.q(i)
                meta, base, _, _, ro = struct.unpack("<5Q", c.rd(p, 40))
                ro &= ~7
                name = c.string(c.q(ro + 24), 256)
                size = c.i32(ro + 8)
                demand(
                    8 <= size <= 65536 and name not in self.byname,
                    "Unsupported or duplicate class",
                )
                iv = {}
                li = c.q(ro + 48)
                if li:
                    sz, k = struct.unpack("<II", c.rd(li, 8))
                    demand(sz == 32 and k <= 1024, "Unsupported ivar list")
                    for j in range(k):
                        addr, n, t, al, s = struct.unpack(
                            "<3Q2I", c.rd(li + 8 + sz * j, 32)
                        )
                        offset = c.i32(addr)
                        demand(offset + s <= size, "Invalid ivar extent")
                        iv[c.string(n, 256)] = (offset, s, c.string(t, 256))
                self.metas[name] = meta
                self.byname[name] = p
                self.cl[p] = {
                    "name": name,
                    "parent": base,
                    "size": size,
                    "methods": methods(ro),
                    "static": methods(c.q(meta + 32) & ~7),
                    "ivars": iv,
                }
        for a, z in c.im.sections("__cfstring"):
            demand(z % 32 == 0 and z <= 32 * 16384, "Invalid constant strings")
            self.cf.update(range(a, a + z, 32))

    def cls(self, p):
        if p in self.cl:
            return p
        if p in self.cf:
            return self.byname["NSConstantString"]
        demand(p in self.obj, "Unrecognized Objective-C receiver")
        return self.obj[p]["isa"]

    def chain(self, p):
        seen = set()
        while p:
            demand(
                p in self.cl and p not in seen and len(seen) < 64,
                "Invalid Objective-C class hierarchy",
            )
            seen.add(p)
            yield self.cl[p]
            p = self.cl[p]["parent"]

    def isa(self, p, n):
        return bool(p) and any(k["name"] == n for k in self.chain(self.cls(p)))

    def new(self, cl, **attrs):
        if isinstance(cl, str):
            cl = self.byname.get(cl, 0)
        demand(
            cl in self.cl and len(self.obj) < 120000,
            "Unknown class or object limit reached",
        )
        p = self.c.alloc(self.cl[cl]["size"])
        self.c.wr(p, bytes(self.cl[cl]["size"]))
        self.c.pq(p, cl)
        self.obj[p] = {"isa": cl, **attrs}
        return p

    def string(self, s):
        demand(
            isinstance(s, str) and len(s.encode()) <= 65536, "String exceeds profile"
        )
        if s not in self.strings:
            self.strings[s] = self.new("NSString", value=s)
        return self.strings[s]

    def text(self, p):
        if p in self.cf:
            c = self.c
            flags = c.i32(p + 8)
            a = c.q(p + 16)
            n = c.q(p + 24)
            demand(n <= 65536, "Constant string too large")
            return (
                c.rd(a, n * 2).decode("utf-16-le")
                if flags & 16
                else c.rd(a, n).decode("utf8")
            )
        demand(self.isa(p, "NSString"), "Expected NSString")
        return self.obj[p].get("value", "")

    def sel(self, n):
        if n not in self.selections:
            self.selections[n] = self.c.txt(n)
        return self.selections[n]

    def method(self, p, n, base=None):
        for k in self.chain(self.cls(p) if base is None else base):
            pc = k["static" if p in self.cl else "methods"].get(n)
            if pc:
                return pc, k["name"]
        return None, None

    def isclass(self, n, base):
        return any(c["name"] == base for c in self.chain(self.byname[n]))

    def action_name(self, s):
        return s

    def outlet(self, p, key, v):
        sel = "set" + key[:1].upper() + key[1:] + ":"
        if self.method(p, sel)[0]:
            self.call(p, sel, v)
            return
        for k in self.chain(self.cls(p)):
            for n in (key, "_" + key):
                if n in k["ivars"]:
                    offset, size, t = k["ivars"][n]
                    if size != 8 or not t.startswith("@"):
                        return False
                    self.c.pq(p + offset, v)
                    return
        if key != "delegate" or p not in self.obj:
            return False
        self.obj[p][key] = v

    def trace_method(self, cl, n, pc):
        k = f"{cl} {n} @ {pc:#x}"
        self.trace[k] = self.trace.get(k, 0) + 1

    def call(self, p, n, *args):
        pc, cl = self.method(p, n)
        demand(pc, "Guest action is not implemented: " + n)
        self.trace_method(cl, n, pc)
        return self.c.invoke(pc, (p, self.sel(n), *args), self.service)
