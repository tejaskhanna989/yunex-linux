"""Host-side ownership checks; separate Intel guest coverage is still needed."""
from types import SimpleNamespace
from cocoa import Cocoa
from macho import Unsupported


def check():
    class CPU:
        u = SimpleNamespace(starts=[], maps={})
        def r(self, reg): return 0
        def check(self, p, n, perm):
            if not (0x1000 <= p < 0x2000 and n == 1 and perm == 1):
                raise Unsupported("invalid guest pointer")

    o = Cocoa.__new__(Cocoa)
    o.g = SimpleNamespace(abi=SimpleNamespace(dispatch_handles=SimpleNamespace(own=lambda p, op: False)),
                          trace=SimpleNamespace(locate=lambda pc: {"address": hex(pc)}))
    o.c = CPU()
    o.classes, o.metas, o.obj = {}, {}, {}
    o.cf = set()
    o.blocks = SimpleNamespace(slots={})
    o.mapped_arc = {"retain": 0, "release": 0, "samples": []}
    assert o.o__objc_retain(0) == 0 and o.o__objc_release(0) == 0
    assert o.o__objc_retain(0x1000) == 0x1000
    assert o.o__objc_release(0x1000) == 0
    assert o.mapped_arc["retain"] == o.mapped_arc["release"] == 1
    assert not o.obj
    for fn in (o.o__objc_retain, o.o__objc_release):
        try:
            fn(0x3000)
        except Unsupported:
            pass
        else:
            raise AssertionError("unmapped pointer accepted")
