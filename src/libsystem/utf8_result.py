"""Return storage for the narrow, normal -UTF8String fallback. No receiver
bytes are read to manufacture a string or an Objective-C class."""

from cpu import SP
from fault_trace import peek


class EmptyUTF8:
    def __init__(self, c):
        self.c = c
        self.pointer = 0
        self.count = 0
        self.samples = []

    def get(self, p, kind, trace):
        c = self.c
        if not self.pointer:
            # Separate from the two leaf pages. Zero-filled and never writable
            # from the guest; repeated calls allocate nothing.
            addr = 0x510002000
            c.map(addr, 4096, 1)
            self.pointer = addr
        self.count += 1
        if len(self.samples) < 32:
            ra = int.from_bytes(peek(c, c.r(SP), 8), "little")
            self.samples.append(
                dict(
                    receiver=hex(p),
                    kind=kind,
                    result=hex(self.pointer),
                    return_site=trace.locate(ra),
                )
            )
        return self.pointer
