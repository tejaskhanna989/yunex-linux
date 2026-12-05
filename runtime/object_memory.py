"""Object-valued compiler accessors; refuse offsets outside the registered
layout. Weak slots do not own objects and are cleared before address reuse."""

from cocoa import OB
from macho import need


class ObjectMemory:
    def __init__(self, o):
        self.o = o
        self.slots = {}
        self.weak = {}
        f = o.g.abi.functions
        for s, call in {
            "objc_getProperty": self.get,
            "objc_setProperty": self.set,
            "objc_setProperty_atomic": self.store,
            "objc_setProperty_nonatomic": self.store,
            "objc_setProperty_atomic_copy": self.copy,
            "objc_setProperty_nonatomic_copy": self.copy,
            "objc_initWeak": self.weak_store,
            "objc_storeWeak": self.weak_store,
            "objc_destroyWeak": lambda a, *_: self.weak_store(a, 0),
            "objc_loadWeakRetained": lambda a, *_: o.o__objc_retain(self.weak_read(a)),
            "objc_loadWeak": lambda a, *_: o.autorel(
                o.o__objc_retain(self.weak_read(a))
            ),
            "objc_copyWeak": lambda dst, src, *_: self.weak_store(
                dst, self.weak_read(src)
            ),
        }.items():
            f[OB, "_" + s] = call

    def slot(self, p, n):
        o = self.o
        need(
            p in o.obj and 8 <= n <= o.classof(p).size - 8 and n % 8 == 0,
            "Invalid object property slot",
        )
        return p + n

    def get(self, p, sel, n, atomic, *_):
        if not p:
            return 0
        q = self.o.c.q(self.slot(p, n))
        return self.o.autorel(self.o.o__objc_retain(q)) if atomic & 255 else q

    def set(self, p, sel, n, q, atomic, copy):
        return self.store(p, sel, q, n, copy=bool(copy & 255))

    def copy(self, p, sel, q, n, *_):
        return self.store(p, sel, q, n, copy=True)

    def store(self, p, sel, q, n, *_, copy=False):
        if not p:
            return
        o = self.o
        addr = self.slot(p, n)
        old = o.c.q(addr)
        if q == old:
            return
        if copy and q:
            q = o.foundation.copy_owned(q)
        else:
            o.o__objc_retain(q)
        o.c.pq(addr, q)
        o.o__objc_release(old)

    def weak_read(self, a):
        q = self.o.c.q(a)
        return (
            q
            if q in self.o.obj
            or q in self.o.cf
            or q in self.o.classes
            or self.o.blocks.recognize(q)
            else 0
        )

    def weak_store(self, a, q, *_):
        o = self.o
        if q:
            o.classof(q)
        need(a in self.slots or len(self.slots) < 65536, "Weak reference limit")
        old = self.slots.pop(a, 0)
        if old:
            slots = self.weak[old]
            slots.discard(a)
            if not slots:
                del self.weak[old]
        if q:
            self.slots[a] = q
            self.weak.setdefault(q, set()).add(a)
        o.c.pq(a, q)
        return q

    def clear(self, p):
        for a in self.weak.pop(p, ()):
            self.slots.pop(a, None)
            if self.o.c.q(a) == p:
                self.o.c.pq(a, 0)
