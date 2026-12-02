"""One virtual CoreGraphics display backed by the selected X11 screen."""
import struct


class Display:
    def __init__(self, cpu, available):
        self.c, self.available = cpu, available

    def main(self, *_):
        return 1 if self.available() else 0

    def online(self, limit, displays, count, *_):
        limit &= 0xffffffff
        if not count or (limit and not displays):
            return 1001  # kCGErrorIllegalArgument
        self.c.check(count, 4, 2)
        if limit and displays:
            self.c.check(displays, 4, 2)
        present = bool(self.available())
        # With zero capacity, return the number available; otherwise return
        # the number actually written into the supplied guest buffer.
        n = int(present) if not limit else int(present and bool(displays))
        if limit and n:
            self.c.wr(displays, struct.pack("<I", 1))
        self.c.wr(count, struct.pack("<I", n))
        return 0


def check():
    class Memory:
        def __init__(self): self.mem = bytearray(32)
        def check(self, p, n, flags):
            assert 0 < p and p + n <= len(self.mem) and flags == 2
        def wr(self, p, data): self.mem[p:p+len(data)] = data
    c = Memory()
    active = [True]
    d = Display(c, lambda: active[0])
    assert d.main() == 1 and d.online(0, 0, 4) == 0
    assert struct.unpack_from("<I", c.mem, 4)[0] == 1
    assert d.online(1, 8, 4) == 0 and struct.unpack_from("<II", c.mem, 4) == (1, 1)
    assert d.online(1, 0, 4) == 1001 and d.online(0, 0, 0) == 1001
    active[0] = False
    assert d.main() == 0 and d.online(1, 8, 4) == 0
    assert struct.unpack_from("<I", c.mem, 4)[0] == 0
