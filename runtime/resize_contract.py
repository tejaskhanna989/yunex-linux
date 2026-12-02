"""Host-side backing-store resize checks, not a publisher interaction test."""
from types import SimpleNamespace
from viewtree import Tree
from macho import Unsupported


def check():
    class Draw:
        def __init__(self): self.released = []
        def make(self, w, h): return (w, h)
        def CGContextRelease(self, cg): self.released.append(cg)
    class Widget:
        def config(self, **kw): self.configured = kw
        def geometry(self, size): self.size = size
    w, canvas, draw = Widget(), Widget(), Draw()
    obj = {1: {"frame": (4, 5, 80, 60), "view": 2},
           2: {"frame": (0, 0, 80, 60)}, 3: {"cg": "old"}}
    discarded = []
    v = SimpleNamespace(o=SimpleNamespace(obj=obj, draw=draw), windows={1: [w, canvas, 3, None]},
                        dirty=set(), desktop=SimpleNamespace(metal=SimpleNamespace(wsi=SimpleNamespace(discard=discarded.append))))
    tree = Tree.__new__(Tree)
    tree.v, tree.o = v, v.o
    assert tree.resize_to(1, 120, 90, geometry=False)
    assert obj[1]["frame"] == (4, 5, 120, 90) and obj[2]["frame"] == (0, 0, 120, 90)
    assert obj[3]["cg"] == (120, 90) and draw.released == ["old"] and discarded == [1]
    assert not hasattr(w, "size") and not tree.resize_to(1, 120, 90, geometry=False)
    assert tree.resize_to(1, 100, 70, geometry=True) and w.size == "100x70"
    try:
        tree.resize_to(1, 2049, 1, geometry=False)
    except Unsupported:
        pass
    else:
        raise AssertionError("unbounded resize accepted")

    class GuestMemory:
        def __init__(self): self.values = {}
        def check(self, p, n, mode): assert p in (8, 16) and n == 8 and mode == 2
        def pq(self, p, value): self.values[p] = value
    tree.c = memory = GuestMemory()
    tree.draw_stack = []
    tree.get_draw_rects(2, 8, 16)
    assert memory.values == {8: 0, 16: 0}
    tree.draw_stack.append((2, 0x1230))
    tree.get_draw_rects(2, 8, 16)
    assert memory.values == {8: 0x1230, 16: 1}
    tree.get_draw_rects(1, 8, 16)
    assert memory.values == {8: 0, 16: 0}
